(* The chip-wide divergence latch, its counter, TP0/TP1, ATTN, TRIG_OUT and the per-core [latched] (W4-G step G2;
   hw/README.md section 16.9.3; isa.md at tag s13-w4a §8.9.2 fields, §8.9.3 priority, §8.9.4 counter, §8.9.5 ATTN and
   TRIG_OUT, §8.9.6 halt, §8.9.7 clear, §3.14.7 per-core reset; 07s-ch8-tape-hooks.md §2.6).

   Events of cycle c, in priority order: core 0, 1, 2; within a core its pin events (the W6 slot Shadow_hook.Pin_events,
   only on a core with a shadow unit, dropped in a cycle with a RESET OP of the core), then its instruction event
   (Divergence fw_event, which the core already drops under its RESET). Entry fields: cycle = CNT(c), core = n, pc =
   PC_n(c); an instruction event has kind 11, code fw_code and vpin = expected = observed = err = 0.
     empty = kind = 0 OR clear; written = empty AND some event
     latch(c+1) = written ? head : clear ? 0 (every field) : latch
     divcnt(c+1) = min(255, (clear ? 0 : divcnt) + number of events)
     TP0(c+1) = written; TP1(c+1) = TP0; ATTN = kind <> 0; TRIG_OUT = TP0 OR TP1
     latched[n] = written AND head core = n
   With LATCH_PRESENT = 0 there is no register: every output 0.

   [Variant] values other than [Good] are planted defects for test/rtl/test_boundary_g2.ml only. *)

open! Base
open Hardcaml
open Signal

module Variant = struct
  type t =
    | Good
    | High_core_first (* core 2 before core 1 before core 0 *)
    | Instr_before_pins (* a core's instruction event before its pin events *)
    | Clear_drops_event (* an event in the cycle of a clear is not latched *)
    | Counter_wraps (* the counter wraps instead of saturating *)
    | Trig_tp0_only (* TRIG_OUT = TP0 *)
    | Overwrite (* a later event overwrites a non-empty latch *)
    | Clear_clears_tp (* the clear also clears TP0 and TP1 *)
    | Latched_any (* latched[n] = written, whatever the head core *)
    | Reset_keeps_pins (* pin events of a core under its RESET OP are kept *)
    | Cycle_plus_1 (* cycle = CNT(c) + 1 *)
    | Count_one (* the counter adds at most 1 per cycle *)
  [@@deriving sexp_of]

  let planted =
    [ "high_core_first", High_core_first
    ; "instr_before_pins", Instr_before_pins
    ; "clear_drops_event", Clear_drops_event
    ; "counter_wraps", Counter_wraps
    ; "trig_tp0_only", Trig_tp0_only
    ; "overwrite", Overwrite
    ; "clear_clears_tp", Clear_clears_tp
    ; "latched_any", Latched_any
    ; "reset_keeps_pins", Reset_keeps_pins
    ; "cycle_plus_1", Cycle_plus_1
    ; "count_one", Count_one
    ]
  ;;
end

module O = struct
  type 'a t =
    { attn : 'a
    ; trig_out : 'a
    ; latched : 'a [@bits 3] (* bit n: the latch takes core n's entry at this edge *)
    ; kind : 'a [@bits 2]
    ; cycle : 'a [@bits 32]
    ; core : 'a [@bits 2]
    ; pc : 'a [@bits 8]
    ; vpin : 'a [@bits 2]
    ; expected : 'a
    ; observed : 'a
    ; err : 'a [@bits 9]
    ; code : 'a [@bits 8]
    ; divcnt : 'a [@bits 8]
    ; tp0 : 'a
    ; tp1 : 'a
    }
  [@@deriving hardcaml]
end

(* the fields of one entry, in the order of the registers *)
type entry =
  { e_kind : Signal.t
  ; e_cycle : Signal.t
  ; e_core : Signal.t
  ; e_pc : Signal.t
  ; e_vpin : Signal.t
  ; e_expected : Signal.t
  ; e_observed : Signal.t
  ; e_err : Signal.t
  ; e_code : Signal.t
  }

let entry_fields e =
  [ "kind", e.e_kind; "cycle", e.e_cycle; "core", e.e_core; "pc", e.e_pc; "vpin", e.e_vpin
  ; "expected", e.e_expected; "observed", e.e_observed; "err", e.e_err; "code", e.e_code ]
;;

let entry_of_list l =
  match l with
  | [ e_kind; e_cycle; e_core; e_pc; e_vpin; e_expected; e_observed; e_err; e_code ] ->
    { e_kind; e_cycle; e_core; e_pc; e_vpin; e_expected; e_observed; e_err; e_code }
  | _ -> Stdlib.invalid_arg "Div_latch.entry_of_list"
;;

let mux_entry s a b = entry_of_list (List.map2_exn (entry_fields a) (entry_fields b) ~f:(fun (_, x) (_, y) -> mux2 s x y))

(* the largest number of events in one cycle: 12 pin events per shadow core, 1 instruction event per core *)
let max_events (p : Params.t) =
  List.sum (module Int) (List.init Params.n_cores ~f:Fn.id) ~f:(fun index ->
    1 + if Cfg_table.has_shadow p ~index then 12 else 0)
;;

(* [pins]: one element per core, Some slot on a core with a shadow unit *)
let create
  ?(variant = Variant.Good)
  ?(params = Params.w4_w5)
  scope
  ~clock
  ~rst_sync_n
  ~cnt
  ~pc
  ~op_reset
  ~fw_event
  ~fw_code
  ~(pins : Signal.t Shadow_hook.Pin_events.t option list)
  ~clear
  : Signal.t O.t
  =
  let n = Params.n_cores in
  if List.length pins <> n then Stdlib.invalid_arg "Div_latch.create: one pin slot per core";
  if not params.Params.latch_present
  then O.map O.port_widths ~f:zero
  else (
    let ( -- ) = Scope.naming scope in
    let is v = Poly.equal variant v in
    let spec = Rst.spec ~clock ~rst_sync_n () in
    let pcw = Params.pcw in
    let cycle = if is Variant.Cycle_plus_1 then cnt +:. 1 else cnt in
    let cw = Int.ceil_log2 (max_events params + 1) in
    let per_core =
      List.mapi pins ~f:(fun k slot ->
        let rst = bit op_reset k in
        let ins = bit fw_event k in
        let core_k = of_int ~width:2 k in
        let pc_k = uresize (select pc ((pcw * k) + pcw - 1) (pcw * k)) 8 in
        let ins_e =
          { e_kind = of_int ~width:2 3
          ; e_cycle = cycle
          ; e_core = core_k
          ; e_pc = pc_k
          ; e_vpin = zero 2
          ; e_expected = gnd
          ; e_observed = gnd
          ; e_err = zero 9
          ; e_code = select fw_code ((8 * k) + 7) (8 * k)
          }
        in
        match slot with
        | None -> ins, ins_e, uresize ins cw
        | Some (p : Signal.t Shadow_hook.Pin_events.t) ->
          let count = if is Variant.Reset_keeps_pins then p.count else mux2 rst (zero 4) p.count in
          let pin_any = count <>:. 0 in
          let pin_e =
            { e_kind = p.kind
            ; e_cycle = cycle
            ; e_core = core_k
            ; e_pc = pc_k
            ; e_vpin = p.vpin
            ; e_expected = p.expected
            ; e_observed = p.observed
            ; e_err = p.err
            ; e_code = p.code
            }
          in
          let e = if is Variant.Instr_before_pins then mux_entry ins ins_e pin_e else mux_entry pin_any pin_e ins_e in
          pin_any |: ins, e, uresize count cw +: uresize ins cw)
    in
    let order = if is Variant.High_core_first then List.rev per_core else per_core in
    let zero_e = entry_of_list (List.map (entry_fields (let _, e, _ = List.hd_exn per_core in e)) ~f:(fun (_, s) -> zero (width s))) in
    let head = List.fold_right order ~init:zero_e ~f:(fun (any_k, e_k, _) acc -> mux_entry any_k e_k acc) in
    let any = reduce ~f:( |: ) (List.map per_core ~f:(fun (a, _, _) -> a)) in
    let total = reduce ~f:( +: ) (List.map per_core ~f:(fun (_, _, c) -> c)) in
    (* the latch registers, fed back through wires *)
    let q = entry_of_list (List.map (entry_fields zero_e) ~f:(fun (_, s) -> wire (width s))) in
    let is_empty = q.e_kind ==:. 0 in
    let written =
      if is Variant.Overwrite
      then any
      else if is Variant.Clear_drops_event
      then is_empty &: ~:clear &: any
      else (is_empty |: clear) &: any
    in
    let next = mux_entry written head (mux_entry clear zero_e q) in
    let regs =
      entry_of_list
        (List.map2_exn (entry_fields next) (entry_fields q) ~f:(fun (name, d) (_, w) ->
           let r = reg spec d -- ("chip_latch_" ^ name) in
           w <== r;
           r))
    in
    let dq = wire 8 in
    let base = mux2 clear (zero 8) dq in
    let add = if is Variant.Count_one then uresize any 9 else uresize total 9 in
    let sum = uresize base 9 +: add in
    let divcnt_next = if is Variant.Counter_wraps then sel_bottom sum 8 else mux2 (sum >:. 255) (of_int ~width:8 255) (sel_bottom sum 8) in
    let divcnt = reg spec divcnt_next -- "chip_divcnt" in
    dq <== divcnt;
    let tp_clear x = if is Variant.Clear_clears_tp then x &: ~:clear else x in
    let tp0 = reg spec (tp_clear written) -- "chip_tp0" in
    let tp1 = reg spec (tp_clear tp0) -- "chip_tp1" in
    let latched =
      concat_lsb
        (List.init n ~f:(fun k -> if is Variant.Latched_any then written else written &: (head.e_core ==:. k)))
    in
    { O.attn = regs.e_kind <>:. 0
    ; trig_out = (if is Variant.Trig_tp0_only then tp0 else tp0 |: tp1)
    ; latched
    ; kind = regs.e_kind
    ; cycle = regs.e_cycle
    ; core = regs.e_core
    ; pc = regs.e_pc
    ; vpin = regs.e_vpin
    ; expected = regs.e_expected
    ; observed = regs.e_observed
    ; err = regs.e_err
    ; code = regs.e_code
    ; divcnt
    ; tp0
    ; tp1
    })
;;

(* the latch alone: inputs clock, rst_sync_n, cnt 32, pc 24, op_reset 3, fw_event 3, fw_code 24, clear and, per core
   with a shadow unit, pin<n>_<field>; every O field an output *)
let circuit ?variant ?(params = Params.w4_w5) () =
  let scope = Scope.create ~flatten_design:true () in
  let inp = Signal.input in
  let pins =
    List.init Params.n_cores ~f:(fun index ->
      if Cfg_table.has_shadow params ~index
      then
        Some
          (Shadow_hook.Pin_events.map2 Shadow_hook.Pin_events.port_names Shadow_hook.Pin_events.port_widths
             ~f:(fun name w -> inp (Printf.sprintf "pin%d_%s" index name) w))
      else None)
  in
  let o =
    create
      ?variant
      ~params
      scope
      ~clock:(inp "clock" 1)
      ~rst_sync_n:(inp "rst_sync_n" 1)
      ~cnt:(inp "cnt" 32)
      ~pc:(inp "pcs" (Params.n_cores * Params.pcw)) (* "pc" is the output (latch PC) *)
      ~op_reset:(inp "op_reset" Params.n_cores)
      ~fw_event:(inp "fw_event" Params.n_cores)
      ~fw_code:(inp "fw_code" (8 * Params.n_cores))
      ~pins
      ~clear:(inp "clear" 1)
  in
  Circuit.create_exn ~name:"div_latch_test" (O.to_list (O.map2 O.port_names o ~f:Signal.output))
;;
