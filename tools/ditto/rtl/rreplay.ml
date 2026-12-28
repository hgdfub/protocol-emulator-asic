(* W6-C2 (role 乙): the replay of tape.md §13 on the RTL (W定6 (b); contract docs/plans/w6-c2/README.md §1-§4).
   The replaying "model" is the Cyclesim of the product boundary, Protoemu_rtl.Boundary.circuit (hw/README §16.3; the
   replay boundary of tape §2.1) with the SRAM stand-in storage. The judge is a self-model: the RTL replays its own
   recording (tape:1735-1738); every summary line says so.
   - [replay]: tape §13.2 stepping (Cyclesim.reset, 2 release cycles with rst_sync_n = 0, then M(c) and OP(c) per tape
     cycle, Q(c) read with ~clock_edge:Before), Q of tape §6.2, MISR of §6.3 (Ditto.Q, shared with the model tool),
     checkpoint compare of §13.3, the per-cycle pad compare against the Verilog run's pads, and the R1 sub-criteria of
     tape:1726-1730 (README §2 table): ID, PADS, MISR, OVF, CP, WK, CLOSE.
   - [boot3]: the BOOT replay step 3 question of tape:1773 row 8 (README §4).
   [stub] is the stated bad implementation of the red runs: the batch runner copies this file with the line
   "let stub = false" changed to "let stub = true" into a throwaway stage (never committed that way); then [replay]
   answers UNIMPLEMENTED without replaying and the register write of [boot3] is a no-op. *)
open Hardcaml
module T = Ditto.Tape
module Q = Ditto.Q
module M = Modelrun_model.Model

let stub = false
let sp = Printf.sprintf

exception Refused of string

let standins = [ "good"; "comb_read"; "ren_no_hold"; "no_write_through" ]

let standin_variant = function
  | "good" -> Protoemu_rtl.Sram.Standin_variant.Good
  | "comb_read" -> Protoemu_rtl.Sram.Standin_variant.Comb_read
  | "ren_no_hold" -> Protoemu_rtl.Sram.Standin_variant.Ren_no_hold
  | "no_write_through" -> Protoemu_rtl.Sram.Standin_variant.No_write_through
  | s -> raise (Refused (sp "unknown stand-in %S (%s)" s (String.concat ", " standins)))

(* the design ID compiled into the replaying RTL (hw/rtl/design_id.ml of the tree this tool was built from) *)
let compiled_id = Protoemu_rtl.Design_id.value land 0xFFFF_FFFF

let ends_with ~suffix s =
  let n = String.length s and k = String.length suffix in
  n >= k && String.sub s (n - k) k = suffix

type kind = KReg of Cyclesim.Reg.t | KMem of Cyclesim.Memory.t | KOther

(* one Cyclesim of the boundary, presented through closures *)
type sim = {
  sigs : (string list * kind * int) array;      (* mangled names, kind, width *)
  out_names : string list;                       (* output ports, in port order *)
  out_width : string -> int;
  set : string -> int -> unit;
  out : string -> int;                           (* port value, ~clock_edge:Before *)
  pre : unit -> unit;                            (* cycle_check; cycle_before_clock_edge *)
  post : unit -> unit;                           (* cycle_at_clock_edge; cycle_after_clock_edge *)
  reset : unit -> unit;
}

let create ?(seed = 1) ~standin () =
  let circuit = Protoemu_rtl.Boundary.circuit ~storage:(Protoemu_rtl.Sram.Impl.Standin (standin_variant standin)) () in
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circuit in
  let internals = (Cyclesim.traced sim).Cyclesim.Traced.internal_signals in
  let classify (s : Cyclesim.Traced.internal_signal) =
    match Cyclesim.lookup_mem sim s with
    | Some m -> KMem m
    | None -> ( match Cyclesim.lookup_reg sim s with Some r -> KReg r | None -> KOther)
  in
  let sigs =
    Array.of_list
      (List.map
         (fun (s : Cyclesim.Traced.internal_signal) ->
            (s.Cyclesim.Traced.mangled_names, classify s, Signal.width s.Cyclesim.Traced.signal))
         internals)
  in
  (* power-up: the stand-ins have no reset (hw/README §3.4); every stand-in memory, then every stand-in dout
     register, filled from [seed] as tools/lockstep/cyclesim/cs_side.ml does *)
  let rng = Random.State.make [| seed |] in
  Array.iter
    (fun (ns, k, _) ->
       if List.exists (ends_with ~suffix:"_standin_mem") ns then
         match k with
         | KMem m ->
           for a = 0 to Cyclesim.Memory.memory_size m - 1 do
             Cyclesim.Memory.of_int m ~address:a (Random.State.int rng 0x10000)
           done
         | _ -> ())
    sigs;
  Array.iter
    (fun (ns, k, _) ->
       if List.exists (ends_with ~suffix:"_standin_dout") ns then
         match k with KReg r -> Cyclesim.Reg.of_int r (Random.State.int rng 0x10000) | _ -> ())
    sigs;
  Cyclesim.cycle_after_clock_edge sim;
  let out_names = List.map fst (Cyclesim.out_ports sim) in
  let set name v =
    let r = Cyclesim.in_port sim name in
    r := Bits.of_int ~width:(Bits.width !r) v
  in
  let out name = Bits.to_int !(Cyclesim.out_port ~clock_edge:Side.Before sim name) in
  let out_width name = Bits.width !(Cyclesim.out_port ~clock_edge:Side.Before sim name) in
  {
    sigs;
    out_names;
    out_width;
    set;
    out;
    pre = (fun () -> Cyclesim.cycle_check sim; Cyclesim.cycle_before_clock_edge sim);
    post = (fun () -> Cyclesim.cycle_at_clock_edge sim; Cyclesim.cycle_after_clock_edge sim);
    reset = (fun () -> Cyclesim.reset sim);
  }

(* a register by its exact Cyclesim name, else by the unique "$name" suffix *)
let find_reg (s : sim) name =
  let regs = List.filter (fun (_, k, _) -> match k with KReg _ -> true | _ -> false) (Array.to_list s.sigs) in
  let has f (ns, _, _) = List.exists f ns in
  let pick = function [ (_, KReg r, w) ] -> Some (r, w) | _ -> None in
  match List.filter (has (String.equal name)) regs with
  | [ x ] -> pick [ x ]
  | _ :: _ :: _ -> None
  | [] -> pick (List.filter (has (ends_with ~suffix:("$" ^ name))) regs)

let write_reg r v = if stub then ignore (r, v) else Cyclesim.Reg.of_int r v

(* inputs of one cycle; op = None is idle *)
let apply (s : sim) ~rst_sync_n ~m ~(op : M.op option) =
  s.set "rst_sync_n" (if rst_sync_n then 1 else 0);
  s.set "ext" (m land 0x1FFF);
  match op with
  | Some o -> s.set "op_valid" 1; s.set "op_type" o.M.typ; s.set "op_addr" o.M.addr; s.set "op_data" o.M.data
  | None -> s.set "op_valid" 0; s.set "op_type" 0; s.set "op_addr" 0; s.set "op_data" 0

(* Q(c) of tape §6.2 from the boundary ports of cycle c (read after [pre]) *)
let q_now (s : sim) =
  let osel = s.out "osel_uo" in
  let uo = ref (s.out "uo_out_lo" land 0x7F) in
  for j = 0 to 6 do
    let code = (osel lsr (5 * j)) land 31 in
    if code >= 15 && code <= 19 then uo := !uo land lnot (1 lsl j)
  done;
  !uo lor ((s.out "uio_out" land 0xFF) lsl 7) lor ((s.out "uio_oe" land 0xFF) lsl 15)
  lor ((s.out "pc" land 0xFF_FFFF) lsl 23)

let pad_mask = (1 lsl 23) - 1

(* tape §13.2: rst_n low (Cyclesim.reset), then the release cycles with rst_sync_n = 0 *)
let release_cycles = 2

let reset_and_release (s : sim) =
  s.reset ();
  for _ = 1 to release_cycles do
    apply s ~rst_sync_n:false ~m:0 ~op:None;
    s.pre ();
    s.post ()
  done

(* ---- the per-cycle reference: pads Q[22:0] of the Verilog run (tools/ditto/rtl/refpads.py) ----
   "refpads 1 ..." header, '#' comments, change lines "C HEX" (tape cycle C, from 0), "end N": cycles 0..N-1 *)
let read_refpads path =
  let text = In_channel.with_open_bin path In_channel.input_all in
  let changes = ref [] and n_end = ref None in
  List.iteri
    (fun i l ->
       let l = match String.index_opt l '#' with Some k -> String.sub l 0 k | None -> l in
       match String.split_on_char ' ' (String.trim l) |> List.filter (( <> ) "") with
       | [] -> ()
       | "refpads" :: _ -> ()
       | [ "end"; n ] -> n_end := Some (int_of_string n)
       | [ c; v ] -> changes := (int_of_string c, int_of_string ("0x" ^ v)) :: !changes
       | _ -> raise (Refused (sp "%s line %d: cannot read %S" path (i + 1) l)))
    (String.split_on_char '\n' text);
  let n = match !n_end with Some n -> n | None -> raise (Refused (sp "%s: no 'end N' line" path)) in
  let ch = List.rev !changes in
  (match ch with (0, _) :: _ -> () | _ -> raise (Refused (sp "%s: the first change line is not cycle 0" path)));
  let a = Array.make n 0 in
  let rec fill = function
    | [] -> ()
    | (c, v) :: rest ->
      let stop = match rest with (c2, _) :: _ -> min c2 n | [] -> n in
      if c < 0 || (match rest with (c2, _) :: _ -> c2 <= c | [] -> false) then
        raise (Refused (sp "%s: change cycles not increasing at %d" path c));
      for k = c to stop - 1 do a.(k) <- v land pad_mask done;
      fill rest
  in
  fill ch;
  a

(* (W, k_trace) from REC_CFG0 (isa REC_CFG0: TRACE_W [2:1], 2 = width 4; k_trace [5:3]) and the R1 table of tape
   §12.7 (tape:1542-1544) *)
let wk_of_cfg0 c = ((match (c lsr 1) land 3 with 0 -> 1 | 1 -> 2 | 2 -> 4 | _ -> 0), (c lsr 3) land 7)
let wk_want = function "default" -> Some (4, 1) | "spi-fast" -> Some (4, 0) | _ -> None

type flip = { f_name : string; f_bit : int; f_cycle : int }

type outcome = { verdict : string; detail : string list; summary : string }

let replay ?(standin = "good") ?(seed = 1) ?flip ?vcd ?(period_ns = 20) ~tape_path ~registry_path ~ref_path ~cfg0
    ~family () : outcome =
  let detail = ref [] in
  let add s = detail := s :: !detail in
  let base = sp "tape=%s standin=%s" tape_path standin in
  let finish verdict extra =
    let summary = sp "R1REPLAY RESULT %s %s %s judge=self-model" verdict base extra in
    { verdict; detail = List.rev !detail; summary }
  in
  if stub then finish "UNIMPLEMENTED" "(stub: nothing replayed)"
  else
    let prep () =
      let registry = try Ditto.Replay.read_registry registry_path with Ditto.Replay.Refused m -> raise (Refused m) in
      let want_wk = match wk_want family with Some x -> x | None -> raise (Refused (sp "unknown family %S" family)) in
      let words = Ditto.Trace.read_words tape_path in
      let tapes = try T.decode words with T.Bad (i, m) -> raise (Refused (sp "decode: word %d: %s" i m)) in
      let t = match tapes with [ t ] -> t | l -> raise (Refused (sp "the file holds %d tapes, not 1" (List.length l))) in
      if not (List.mem t.T.design_id registry) then
        raise (Refused (sp "design ID 0x%08X is not in the registry %s" t.T.design_id registry_path));
      if t.T.design_id <> compiled_id then
        raise (Refused (sp "design ID 0x%08X is not the ID compiled into this replay RTL (0x%08X)" t.T.design_id compiled_id));
      let refp = read_refpads ref_path in
      (registry, want_wk, t, refp)
    in
    match prep () with
    | exception Refused m -> add ("refused: " ^ m); finish "REFUSED" (sp "why=%S" m)
    | exception Ditto.Trace.Bad_file m -> add ("refused: " ^ m); finish "REFUSED" (sp "why=%S" m)
    | exception Sys_error m -> add ("refused: " ^ m); finish "REFUSED" (sp "why=%S" m)
    | exception Failure m -> add ("refused: " ^ m); finish "REFUSED" (sp "why=%S" m)
    | (_registry, want_wk, t, refp) ->
      let n = Ditto.Replay.covered_of t in
      let ms = T.m_per_cycle t n and ops = T.op_per_cycle t n in
      let sched = Hashtbl.create 64 in
      List.iter (fun (cp : T.cp) -> if not cp.T.forced then Hashtbl.replace sched cp.T.cyc cp) t.T.cps;
      let forced = List.find_opt (fun (cp : T.cp) -> cp.T.forced) t.T.cps in
      let s = create ~seed ~standin () in
      let flip_reg =
        match flip with
        | None -> None
        | Some f -> (
            match find_reg s f.f_name with
            | Some (r, w) when f.f_bit >= 0 && f.f_bit < w && w <= 62 -> Some (f, r)
            | Some (_, w) -> raise (Refused (sp "--flip %s: bit %d of a %d-bit register" f.f_name f.f_bit w))
            | None -> raise (Refused (sp "--flip %s: no unique register of that name" f.f_name)))
      in
      reset_and_release s;
      let misr = ref 0 and n_ok = ref 0 and last_ok = ref None and cp_bad = ref None in
      let pad_checked = ref 0 and pad_bad = ref 0 and first_pad = ref None in
      let window = ref [] and covered = ref 0 in
      let c = ref 0 in
      while !c < n && !cp_bad = None do
        let cy = !c in
        (match flip_reg with
         | Some (f, r) when f.f_cycle = cy ->
           let v = Cyclesim.Reg.to_int r in
           Cyclesim.Reg.of_int r (v lxor (1 lsl f.f_bit));
           add (sp "flip: %s bit %d in cycle %d: 0x%X -> 0x%X" f.f_name f.f_bit cy v (v lxor (1 lsl f.f_bit)))
         | _ -> ());
        apply s ~rst_sync_n:true ~m:ms.(cy) ~op:ops.(cy);
        s.pre ();
        let q = q_now s in
        covered := cy + 1;
        window := (cy, q) :: !window;
        if cy < Array.length refp then begin
          incr pad_checked;
          let want = refp.(cy) in
          if want <> q land pad_mask then begin
            incr pad_bad;
            if !first_pad = None then first_pad := Some (cy, Q.first_diff want (q land pad_mask), want, q land pad_mask)
          end
        end;
        misr := Q.misr_step !misr q;
        (match Hashtbl.find_opt sched cy with
         | Some cp ->
           if cp.T.misr = !misr then begin incr n_ok; last_ok := Some cy; window := [] end
           else cp_bad := Some (cp, cy, !misr)
         | None -> ());
        s.post ();
        incr c
      done;
      (match forced with
       | Some cp when !cp_bad = None -> if cp.T.misr = !misr then incr n_ok else cp_bad := Some (cp, cp.T.cyc, !misr)
       | _ -> ());
      (match !cp_bad, vcd with Some _, Some p -> Ditto.Replay.write_vcd p period_ns (List.rev !window) | _ -> ());
      add (sp "replay: %s" (Ditto.Replay.ending_text t));
      add (sp "replay: design ID 0x%08X (registered, = compiled ID)" t.T.design_id);
      add (sp "replay: cycles replayed: %d" !covered);
      let n_cp = List.length t.T.cps in
      add (sp "replay: checkpoints in the tape: %d; compared and matching: %d" n_cp !n_ok);
      let first = ref "" in
      (match !cp_bad with
       | Some (cp, at, got) ->
         let w = match !last_ok with Some x -> string_of_int x | None -> "origin" in
         add (sp "replay: FIRST MISMATCH: %s checkpoint of cycle %d (word %d): tape MISR 0x%08X, replay MISR 0x%08X; window (%s, %d]"
                (if cp.T.forced then "forced" else "scheduled") at cp.T.widx cp.T.misr got w at);
         first := sp "first=misr@%d(window:%s..%d)" at w at
       | None -> ());
      add (sp "replay: per-cycle pad compare with the Verilog run: %d cycles, %d mismatches (reference has %d cycles)"
             !pad_checked !pad_bad (Array.length refp));
      (match !first_pad with
       | Some (cy, bit, want, got) ->
         let nm = match bit with Some b -> Q.bit_name b | None -> "?" in
         add (sp "replay: first differing cycle %d, %s: reference pads 0x%06X, replay pads 0x%06X" cy nm want got);
         if !first = "" || (match !cp_bad with Some (_, at, _) -> cy <= at | None -> true) then
           first := sp "first=pad@%d:%s" cy nm
       | None -> ());
      let ovf = match t.T.ending with T.Overflow _ -> true | _ -> false in
      let close = match t.T.ending with T.Closed _ -> "RECCLOSE" | T.Overflow _ -> "OVERFLOW" | T.Truncated _ -> "TRUNCATED" in
      let wk = wk_of_cfg0 cfg0 in
      let fails = ref [] in
      let fl s = fails := s :: !fails in
      if ovf then fl "OVF";
      if close <> "RECCLOSE" then fl "CLOSE";
      if n_cp < 1 then fl "CP";
      if wk <> want_wk then fl "WK";
      if !covered < n then fl "STOPPED";
      if Array.length refp < !covered then fl "PADS-REF-SHORT";
      if !n_ok <> n_cp && !cp_bad = None then fl "MISR-UNCOMPARED";
      let mismatch = !cp_bad <> None || !pad_bad > 0 in
      let verdict = if mismatch then "MISMATCH" else if !fails <> [] then "FAIL" else "PASS" in
      let extra =
        sp "id=0x%08X cycles=%d checkpoints=%d/%d padcycles=%d padmismatch=%d ovf=%d close=%s wk=%d,%d family=%s%s%s%s"
          t.T.design_id !covered !n_ok n_cp !pad_checked !pad_bad (if ovf then 1 else 0) close (fst wk) (snd wk) family
          (if !fails = [] then "" else " fail=" ^ String.concat "," (List.rev !fails))
          (if !first = "" then "" else " " ^ !first)
          (match flip with Some f -> sp " flip=%s:%d:%d" f.f_name f.f_bit f.f_cycle | None -> "")
      in
      finish verdict extra

(* ---- BOOT replay step 3 (tape §13.4 step 3, tape:1773 row 8; README §4) ---- *)

(* every register and memory word of a sim, as (name, value) for those at most 62 bits wide; the wider ones by name *)
let state (s : sim) =
  let vals = ref [] and wide = ref [] in
  Array.iter
    (fun (ns, k, w) ->
       let nm = match ns with x :: _ -> x | [] -> "?" in
       match k with
       | KReg r -> if w <= 62 then vals := (nm, Cyclesim.Reg.to_int r) :: !vals else wide := nm :: !wide
       | KMem m ->
         if w <= 62 then
           for a = 0 to Cyclesim.Memory.memory_size m - 1 do
             vals := (sp "%s[%d]" nm a, Cyclesim.Memory.to_int m ~address:a) :: !vals
           done
         else wide := nm :: !wide
       | KOther -> ())
    s.sigs;
  (List.rev !vals, List.rev !wide)

let diff_state a b =
  let va, _ = state a and vb, _ = state b in
  let rec go acc = function
    | (na, xa) :: ra, (_, xb) :: rb -> go (if xa <> xb then sp "%s A=0x%X B=0x%X" na xa xb :: acc else acc) (ra, rb)
    | _ -> List.rev acc
  in
  go [] (va, vb)

let outs (s : sim) = List.filter_map (fun p -> if s.out_width p <= 62 then Some (p, s.out p) else None) s.out_names

(* the history of §13.4 steps 1-2: reset, release, idle until the scrub has ended (bounded), OPs at least 4 cycles
   apart with arbitrary M, then [idle] cycles with M = [m_hold]; returns the cycles stepped *)
let history (s : sim) ~m_hold ~idle =
  reset_and_release s;
  let k = ref 0 and seen = ref false and fin = ref false in
  while not !fin do
    if !k >= 20000 then failwith "boot3: no scrub (busy 1, then 0) within 20000 cycles";
    apply s ~rst_sync_n:true ~m:0 ~op:None;
    s.pre ();
    let busy = s.out "busy" = 1 in
    if busy then seen := true else if !seen then fin := true;
    s.post ();
    incr k
  done;
  (* WPROG core0 setx_park.hex (CA11 SETX vp0=1, 6500 PARK), WCFG chip 0x03 = 0x0001 (OSEL uio[0] = core0 vp0),
     WCFG chip 0x05 = 0 (LISTEN_EN = 0); 6 cycles apart; M changes every cycle *)
  let hops =
    [ { M.typ = 0; addr = 0x000; data = 0xCA11 }; { M.typ = 0; addr = 0x001; data = 0x6500 };
      { M.typ = 1; addr = 0x303; data = 0x0001 }; { M.typ = 1; addr = 0x305; data = 0x0000 } ]
  in
  let rng = Random.State.make [| 7 |] in
  List.iter
    (fun o ->
       for j = 0 to 5 do
         apply s ~rst_sync_n:true ~m:(Random.State.int rng 0x2000) ~op:(if j = 0 then Some o else None);
         s.pre ();
         s.post ();
         incr k
       done)
    hops;
  for _ = 1 to idle do
    apply s ~rst_sync_n:true ~m:m_hold ~op:None;
    s.pre ();
    s.post ();
    incr k
  done;
  !k

let boot3 ?(seed = 1) ?(kstep = 5000) ?(n_cont = 400) () : bool * string list =
  let lines = ref [] and fails = ref [] in
  let add s = lines := s :: !lines in
  let fail s = fails := s :: !fails; add ("FAIL " ^ s) in
  let m_hold = 0x0A5A in
  let a = create ~seed ~standin:"good" () and b = create ~seed ~standin:"good" () in
  let ha = history a ~m_hold ~idle:4 and hb = history b ~m_hold ~idle:4 in
  add (sp "history: %d cycles in A, %d in B (reset, %d release cycles, scrub, 4 OPs 6 apart, 4 idle cycles)" ha hb release_cycles);
  (match diff_state a b with [] -> add "A and B equal after the history" | d -> fail (sp "A and B differ after the same history: %s" (List.hd d)));
  (* A steps kstep idle cycles (§13.4 step 3 by stepping) *)
  for _ = 1 to kstep do
    apply a ~rst_sync_n:true ~m:m_hold ~op:None;
    a.pre ();
    a.post ()
  done;
  let frozen = diff_state a b in
  add (sp "after %d idle cycles of A only, registers that differ from B: %d (%s)" kstep (List.length frozen)
         (String.concat "; " (List.filteri (fun i _ -> i < 6) frozen)));
  (* B: the direct write of step 3 *)
  let target =
    apply a ~rst_sync_n:true ~m:m_hold ~op:None;
    (* read A's counter of the next cycle without stepping it: the register itself *)
    match find_reg a "chip_cycle" with Some (r, _) -> Cyclesim.Reg.to_int r | None -> -1
  in
  (match find_reg b "chip_cycle" with
   | None -> fail "no unique register chip_cycle in the boundary"
   | Some (r, w) ->
     add (sp "B: chip_cycle (%d bits) before the write 0x%08X; Cyclesim.Reg.of_int to A's value 0x%08X" w (Cyclesim.Reg.to_int r) target);
     write_reg r target;
     add (sp "B: chip_cycle after the write (Reg.to_int) 0x%08X" (Cyclesim.Reg.to_int r)));
  (match diff_state a b with
   | [] -> add "after the write: every register and memory word of A and B equal"
   | d ->
     fail (sp "after the write %d registers or words differ: %s" (List.length d) (String.concat "; " (List.filteri (fun i _ -> i < 6) d))));
  let _, wide = state a in
  add (sp "registers or memories wider than 62 bits, not compared: %d%s" (List.length wide)
         (if wide = [] then "" else " (" ^ String.concat ", " wide ^ ")"));
  (* the continuation: M(b-2), M(b-1), then from b: START core0 at b+5, M changes; outputs and registers compared
     every cycle *)
  let rng = Random.State.make [| 11 |] in
  let first_bad = ref None and cnt_first = ref (-1) in
  for j = 0 to n_cont - 1 do
    let m = if j = 0 then 0x1234 land 0x1FFF else if j = 1 then 0x0F0F else Random.State.int rng 0x2000 in
    let op = if j = 7 then Some { M.typ = 2; addr = 0x001; data = 0 } else None in
    apply a ~rst_sync_n:true ~m ~op;
    apply b ~rst_sync_n:true ~m ~op;
    a.pre ();
    b.pre ();
    if j = 0 then cnt_first := b.out "cnt";
    let oa = outs a and ob = outs b in
    if !first_bad = None && oa <> ob then begin
      let p = List.find (fun ((n1, v1), (_, v2)) -> ignore n1; v1 <> v2) (List.combine oa ob) in
      let (pn, va), (_, vb) = p in
      first_bad := Some (sp "continuation cycle %d: output %s A=0x%X B=0x%X" j pn va vb)
    end;
    a.post ();
    b.post ();
    if !first_bad = None then
      match diff_state a b with [] -> () | d -> first_bad := Some (sp "continuation cycle %d: register %s" j (List.hd d))
  done;
  if !cnt_first = target then add (sp "B: cnt port in the first cycle after the write 0x%08X = written value" !cnt_first)
  else fail (sp "B: cnt port in the first cycle after the write 0x%08X, written 0x%08X" !cnt_first target);
  (match !first_bad with
   | None -> add (sp "continuation: %d cycles (M(b-2), M(b-1), START core0, random M): outputs and registers of A and B equal in every cycle" n_cont)
   | Some m -> fail m);
  (* the wrap: a third sim written to 2^32 - 3 counts FFFFFFFD, FFFFFFFE, FFFFFFFF, 0, 1 *)
  let c = create ~seed ~standin:"good" () in
  ignore (history c ~m_hold ~idle:4);
  (match find_reg c "chip_cycle" with
   | None -> fail "wrap: no chip_cycle"
   | Some (r, _) ->
     write_reg r 0xFFFF_FFFD;
     let got = ref [] in
     for _ = 1 to 5 do
       apply c ~rst_sync_n:true ~m:m_hold ~op:None;
       c.pre ();
       got := c.out "cnt" :: !got;
       c.post ()
     done;
     let got = List.rev !got in
     let want = [ 0xFFFF_FFFD; 0xFFFF_FFFE; 0xFFFF_FFFF; 0; 1 ] in
     let txt = String.concat " " (List.map (sp "%08X") got) in
     if got = want then add ("wrap: cnt after the write to FFFFFFFD: " ^ txt) else fail ("wrap: cnt after the write to FFFFFFFD: " ^ txt));
  let ok = !fails = [] in
  add
    (sp "BOOT3 RESULT %s kstep=%d continuation=%d stub=%b judge=self-model (tape §13.4 step 3 by Cyclesim.Reg.of_int on chip_cycle, hardcaml v0.17.1)"
       (if ok then "PASS" else "FAIL") kstep n_cont stub);
  (ok, List.rev !lines)
