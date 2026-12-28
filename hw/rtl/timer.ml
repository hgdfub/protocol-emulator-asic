(* T, its prescaler PS, the timeout bookkeeping of WAIT and the TOUT flag of one core (W4-D step D2;
   hw/README.md section 15.9.3; isa.md at tag s13-w4a: §2.5 L825-850, §4.3 L2717-2805, §3.5.3-3.5.5 L1843-1881,
   §7.8.1-7.8.3 L6667-6730, §3.14.7 L2393-2400, RD-12).

   Registers (R+C, reset 0): core<n>_t (16 bits), core<n>_ps (15 bits), core<n>_tout. In cycle c, with the
   T_CFG fields k_T, T_SRC as held in c and mask = 2^k_T - 1:
     issue cycle (issue = 1):  T_eff = TR, PS_eff = 0          other cycles: T_eff = T, PS_eff = PS
     texp (the §5.8 source) = issue ? TR == 0 | (~T_SRC & TR == 1 & k_T == 0)
                                    : T_SRC ? T == 0 : T == 0 | (T == 1 & PS == mask)
       (the §7.8.3 expire(c); TR = 0 in the issue cycle is the POLL case of §4.3: a 1-cycle timeout)
     a stall cycle of a WAIT with m = 01 (and only such a cycle) writes T and PS:
       clock units: PS_eff == mask ? (PS <- 0, T <- T_eff - 1) : (PS <- PS_eff + 1, T <- T_eff)
       tick units:  PS <- PS_eff; T <- tick_d ? T_eff - 1 : T_eff
     every T_CFG write in c (tcfg_wr: write-config OP or CFGW) clears PS at edge c+1, overriding the above;
     T is still computed with the old k_T and T_SRC
     TOUT <- ~met at the retire of a WAIT with m = 01 or 10 (1 on the timeout path, 0 on the met path)
     the per-core RESET OP clears T, PS and TOUT (and kills the WAIT's retire).
   The stall cycle in which a STOP OP (or a divergence halt) arrives still writes T and PS (RD-12): [stall] is the
   core's, which the OP does not change. INIT with o = 1 (SHADOW) also loads and counts T and PS and writes TOUT
   (§2.5 L838-843, §8.11.3; W4-E step E2, hw/README.md section 15.12.2): from Mode_init, init_load (INIT's retire
   cycle with o = 1, TR >= 1) gives T <- TR, PS <- 0; init_count (a hold cycle with O = 1, TR0 = 0, before d) counts
   as a WAIT m = 01 stall cycle (issue = 0 there: T_eff = T, PS_eff = PS); init_tout_wr gives TOUT <- init_tout.

   [Variant] values other than [Good] are for test/rtl/test_core_unit.ml only: [Stub] gives the D1 tie values,
   [Ps_not_restarted] counts the issue cycle from PS instead of 0, [Tout_on_m00] also writes TOUT at the retire
   of a WAIT with m = 00. *)

open! Base
open Hardcaml
open Signal
module E = Protoemu_isa.Encoding
module G = E.Gates (Signal)

module Variant = struct
  type t =
    | Good
    | Stub
    | Ps_not_restarted
    | Tout_on_m00
  [@@deriving sexp_of]
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; op_reset : 'a
    ; issue : 'a
    ; stall : 'a
    ; retire : 'a
    ; exec : 'a
    ; dout : 'a [@bits 16]
    ; tr : 'a [@bits 16]
    ; met : 'a (* the core's condition result (Core.O.met) *)
    ; k_t : 'a [@bits 4] (* T_CFG[3:0] *)
    ; t_src : 'a (* T_CFG[4] *)
    ; tcfg_wr : 'a (* a write to T_CFG in this cycle (Cfg_table) *)
    ; tick_d : 'a (* the delivered tick of this cycle (W4-E; 0 until then) *)
    ; init_load : 'a (* W4-E step E2, Mode_init: T <- TR, PS <- 0 *)
    ; init_count : 'a (* Mode_init: count T and PS as a WAIT m = 01 stall cycle *)
    ; init_tout_wr : 'a (* Mode_init: TOUT <- init_tout *)
    ; init_tout : 'a
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { texp : 'a
    ; tout : 'a
    ; t : 'a [@bits 16]
    ; ps : 'a [@bits 15]
    }
  [@@deriving hardcaml]
end

let ps_bits = 15

let create ?(variant = Variant.Good) ~index scope (i : Signal.t I.t) : Signal.t O.t =
  if Poly.equal variant Variant.Stub
  then { O.texp = gnd; tout = gnd; t = zero 16; ps = zero ps_bits }
  else (
    let is v = Poly.equal variant v in
    let ( -- ) = Scope.naming scope in
    let nm s = Printf.sprintf "core%d_%s" index s in
    let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
    let t = wire 16
    and ps = wire ps_bits
    and tout = wire 1 in
    let wait_row = E.row ~tw:Params.tw "WAIT" in
    let is_wait = G.fixed wait_row i.dout in
    let m = G.field wait_row 'm' i.dout in
    let wait01 = is_wait &: (m ==:. 1) in
    let tout_wr =
      i.retire &: is_wait &: (if is Variant.Tout_on_m00 then vdd else m ==:. 1 |: (m ==:. 2))
    in
    let mask =
      Mux_tree.mux i.k_t (List.init 16 ~f:(fun k -> of_int ~width:ps_bits ((1 lsl k) - 1)))
    in
    let t_eff = mux2 i.issue i.tr t in
    let ps_eff = if is Variant.Ps_not_restarted then ps else mux2 i.issue (zero ps_bits) ps in
    let texp =
      mux2
        i.issue
        (i.tr ==:. 0 |: (~:(i.t_src) &: (i.tr ==:. 1) &: (i.k_t ==:. 0)))
        (mux2 i.t_src (t ==:. 0) (t ==:. 0 |: ((t ==:. 1) &: (ps ==: mask))))
    in
    let ps_max = ps_eff ==: mask in
    let t_dec = t_eff -:. 1 in
    let t_stall = mux2 i.t_src (mux2 i.tick_d t_dec t_eff) (mux2 ps_max t_dec t_eff) in
    let ps_stall = mux2 i.t_src ps_eff (mux2 ps_max (zero ps_bits) (ps_eff +:. 1)) in
    let book = (i.stall &: wait01) |: i.init_count in
    let t_next = mux2 i.op_reset (zero 16) (mux2 i.init_load i.tr (mux2 book t_stall t)) in
    let ps_next =
      mux2 (i.op_reset |: i.tcfg_wr |: i.init_load) (zero ps_bits) (mux2 book ps_stall ps)
    in
    let tout_next =
      mux2 i.op_reset gnd (mux2 tout_wr ~:(i.met) (mux2 i.init_tout_wr i.init_tout tout))
    in
    t <== reg spec t_next -- nm "t";
    ps <== reg spec ps_next -- nm "ps";
    tout <== reg spec tout_next -- nm "tout";
    let texp_w = wire 1 -- nm "texp" in
    texp_w <== texp;
    { O.texp = texp_w; tout; t; ps })
;;
