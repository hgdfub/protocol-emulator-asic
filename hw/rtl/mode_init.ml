(* MODE and INIT of one core (W4-E step E2; hw/README.md section 15.12.1; isa.md at tag s13-w4a: §4.19 L3446-3514,
   §8.2.1-8.2.3 L6981-7040, §8.11.3 L7682-7781, §3.14.6 L2368, §7.8.3 L6703).

   Registers (R+C, reset 0): core<n>_mode on every core (DRIVE = 0, SHADOW = 1; written only by an accepted
   switch-MODE OP, kept by the per-core reset); on a core with INIT (INIT_RTL and SHD_PRESENT[n]): core<n>_init_hold
   and the operand registers core<n>_init_hold_o, _p, _v (2 bits), _tr0. Per cycle c:

     ini   = retire & INIT(dout) & MODE          runs = INIT_HOLD & ~halted (hold cycles and the refetch cycle)
     edge  = runs & VIS[V] = P & VIS_PREV[V] <> P
     tmo   = runs & O & (TR0 | texp)             fin = edge | tmo (the hold ends in this cycle, d)
     INIT_HOLD' = (op_reset | op_mode) ? 0 : ini ? 1 : fin ? 0 : INIT_HOLD
     O, P, V, TR0' = (op_reset | op_mode) ? 0 : ini ? (o, p, v, o & TR = 0) : fin ? 0 : unchanged
     init_anchor = edge; t_load = ini & o & TR <> 0; t_count = runs & O & ~TR0 & ~fin; tout_wr = fin & O;
     tout_val = ~edge

   The operand registers are cleared with INIT_HOLD at the hold end (edge d+1): isa §8.2.1 L6994 "INIT, at its
   retire edge; cleared with INIT_HOLD", §8.11.3 L7717 "INIT_HOLD is cleared ... at edge d+1" (V2 fix round 1,
   2026-11-21, docs/plans/w4-g/STATUS.txt; until then they were kept, now the planted defect Hold_end_keeps).

   On a core without INIT every INIT output is 0. [Variant] values other than [Good] are the planted defects of
   section 15.12.4. *)

open! Base
open Hardcaml
open Signal
module E = Protoemu_isa.Encoding
module G = E.Gates (Signal)

module Variant = struct
  type t =
    | Good
    | Init_in_drive (* ini without MODE *)
    | Edge_is_level (* edge = VIS[V] = P *)
    | Timeout_beats_edge (* both in d: TOUT <- 1 and no anchor *)
    | Runs_while_halted (* runs = INIT_HOLD *)
    | No_refetch_run (* runs also needs ~refetch *)
    | Tr0_live (* TR0 read as TR = 0 in every cycle *)
    | Mode_switch_keeps (* op_mode does not clear *)
    | Reset_keeps (* op_reset does not clear INIT_HOLD and the operands *)
    | Count_in_d (* t_count without ~fin *)
    | Tout_without_o (* tout_wr = fin *)
    | Load_on_tr0 (* t_load = ini & o *)
    | Anchor_on_timeout (* init_anchor = fin *)
    | Hold_end_keeps (* the hold end does not clear O, P, V, TR0 (the E2 implementation; V2 fix round 1) *)
  [@@deriving sexp_of]

  let planted =
    [ "init_in_drive", Init_in_drive
    ; "edge_is_level", Edge_is_level
    ; "timeout_beats_edge", Timeout_beats_edge
    ; "runs_while_halted", Runs_while_halted
    ; "no_refetch_run", No_refetch_run
    ; "tr0_live", Tr0_live
    ; "mode_switch_keeps", Mode_switch_keeps
    ; "reset_keeps", Reset_keeps
    ; "count_in_d", Count_in_d
    ; "tout_without_o", Tout_without_o
    ; "load_on_tr0", Load_on_tr0
    ; "anchor_on_timeout", Anchor_on_timeout
    ; "hold_end_keeps", Hold_end_keeps
    ]
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; op_reset : 'a
    ; op_mode : 'a (* an accepted switch-MODE OP for this core (W4-G: only while HALTED) *)
    ; op_mode_val : 'a (* its new MODE, 1 = SHADOW *)
    ; halted : 'a (* Core.O.halted *)
    ; refetch : 'a (* Core.O.refetch: read only by the planted defect No_refetch_run *)
    ; retire : 'a (* Core.O.retire *)
    ; tr : 'a [@bits 16] (* Core.O.tr *)
    ; dout : 'a [@bits 16]
    ; vis : 'a [@bits 4]
    ; vis_prev : 'a [@bits 4]
    ; texp : 'a (* Timer.O.texp *)
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { mode : 'a
    ; init_hold : 'a
    ; init_o : 'a
    ; init_p : 'a
    ; init_v : 'a [@bits 2]
    ; init_tr0 : 'a
    ; init_anchor : 'a (* the peer edge: the NCO's INIT anchor, W6's iend *)
    ; t_load : 'a (* T <- TR, PS <- 0 at the next edge *)
    ; t_count : 'a (* count T and PS as in a WAIT m = 01 stall cycle *)
    ; tout_wr : 'a (* TOUT <- tout_val at the next edge *)
    ; tout_val : 'a
    }
  [@@deriving hardcaml]
end

(* INIT on core [index]: INIT_RTL and SHD_PRESENT[index] (isa §8.11.3, §8.2.3) *)
let has_init (p : Params.t) ~index = p.init_rtl && Cfg_table.has_shadow p ~index

let create ?(variant = Variant.Good) ?(params = Params.w4_w5) ~index scope (i : Signal.t I.t) : Signal.t O.t =
  if index < 0 || index >= Params.n_cores
  then Stdlib.invalid_arg (Printf.sprintf "Mode_init.create: index %d" index);
  let is v = Poly.equal variant v in
  let ( -- ) = Scope.naming scope in
  let nm s = Printf.sprintf "core%d_%s" index s in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let mode = wire 1 in
  mode <== reg spec (mux2 i.op_mode i.op_mode_val mode) -- nm "mode";
  if not (has_init params ~index)
  then
    { O.mode
    ; init_hold = gnd
    ; init_o = gnd
    ; init_p = gnd
    ; init_v = zero 2
    ; init_tr0 = gnd
    ; init_anchor = gnd
    ; t_load = gnd
    ; t_count = gnd
    ; tout_wr = gnd
    ; tout_val = gnd
    }
  else (
    let init_row = E.row ~tw:Params.tw "INIT" in
    let hold = wire 1
    and o = wire 1
    and p = wire 1
    and v = wire 2
    and tr0 = wire 1 in
    let w_o = G.field init_row 'o' i.dout
    and w_p = G.field init_row 'p' i.dout
    and w_v = G.field init_row 'v' i.dout in
    let tr_zero = i.tr ==:. 0 in
    let ini =
      i.retire &: G.fixed init_row i.dout &: (if is Variant.Init_in_drive then vdd else mode)
    in
    let runs =
      if is Variant.Runs_while_halted
      then hold
      else if is Variant.No_refetch_run
      then hold &: ~:(i.halted) &: ~:(i.refetch)
      else hold &: ~:(i.halted)
    in
    let pick bits = Mux_tree.mux v (bits_lsb bits) in
    let vis_v = pick i.vis
    and prev_v = pick i.vis_prev in
    let edge =
      if is Variant.Edge_is_level then runs &: (vis_v ==: p) else runs &: (vis_v ==: p) &: (prev_v <>: p)
    in
    let tr0_now = if is Variant.Tr0_live then tr_zero else tr0 in
    let tmo = runs &: o &: (tr0_now |: i.texp) in
    let fin = edge |: tmo in
    let clear =
      (if is Variant.Reset_keeps then gnd else i.op_reset) |: (if is Variant.Mode_switch_keeps then gnd else i.op_mode)
    in
    hold <== reg spec (mux2 clear gnd (mux2 ini vdd (mux2 fin gnd hold))) -- nm "init_hold";
    (* cleared with INIT_HOLD: by the reset and the MODE switch, and at the hold end (isa §8.2.1 L6994, §8.11.3 L7717) *)
    let fin_clear = if is Variant.Hold_end_keeps then gnd else fin in
    let operand name q d =
      q <== reg spec (mux2 clear (zero (width q)) (mux2 ini d (mux2 fin_clear (zero (width q)) q))) -- nm name
    in
    operand "init_hold_o" o w_o;
    operand "init_hold_p" p w_p;
    operand "init_hold_v" v w_v;
    operand "init_hold_tr0" tr0 (w_o &: tr_zero);
    (* the edge wins over the timeout in d (isa §8.11.3) *)
    let edge_wins = if is Variant.Timeout_beats_edge then edge &: ~:tmo else edge in
    { O.mode
    ; init_hold = hold
    ; init_o = o
    ; init_p = p
    ; init_v = v
    ; init_tr0 = tr0
    ; init_anchor = (if is Variant.Anchor_on_timeout then fin else edge_wins)
    ; t_load = (if is Variant.Load_on_tr0 then ini &: w_o else ini &: w_o &: ~:tr_zero)
    ; t_count = (if is Variant.Count_in_d then runs &: o &: ~:tr0 else runs &: o &: ~:tr0 &: ~:fin)
    ; tout_wr = (if is Variant.Tout_without_o then fin else fin &: o)
    ; tout_val = ~:edge_wins
    })
;;
