(* The NCO of one core (W4-E step E1; hw/README.md section 15.11; isa.md at tag s13-w4a: §7.2-§7.7 L6229-6665,
   §6.11 L5178-5277, Timing contract §3.8.1-3.8.2 L1981-2014; rd RD-08, RD-10, RD-11, RD-13, RD-15, RD-30, RD-39,
   RD-89; W4 plan 定3, 定4, 定5 ⑤).

   Registers (R+C, reset 0): core<n>_acc (ACC, 25 bits two's complement: the ACC form of isa §7.3.3; the reasons
   are in section 15.11.1) and core<n>_tickp (TICKP). Per cycle c, with p = max(NCO_PER, 0x100) and
   h = max(H, 0x100) as held in c (the first matching row wins):

     s = sext26(ACC) + 256 (26 bits: the carry is kept); t5 = s >= p; ACC* = t5 ? s - p : s       (case 5)
     anchor = a WAIT with a = 1 retiring on its met path (any m, a met POLL too)                  (§7.5.1, RD-13)
     cons   = a retiring WAIT TICK (c = 0, i = 0) on its met path, OUTB, INB or INBC              (§7.4.1, RD-13)
     rph    = rephase in a running cycle without restart, anchor or FOLLOW                         (§7.5.8)
     tick_u = running, no restart, no anchor, t5          tick = Suppress ? tick_u & ~rph : tick_u
     tick_d = tick & ~engine_owned
     ACC'   = 0 (op_reset | restart) / ACC (halted) / p - h_a (anchor) /
              min(max(ACC* - 256 err, min(ACC*, 0)), max(ACC*, p - 1)) (follow) /
              min(floor(p/2) + 256*CLKREC_ADV, p - 256) (rph) / ACC*
     TICKP' = 0 (op_reset | restart | anchor) / TICKP (halted) / tick_d | (TICKP & ~cons)

   W4-E step E2 (hw/README.md section 15.12.3; isa §7.5.6 L6574-6600, §8.11.3 L7682-7781, §8.11.4 L7782-7804):
     anchor also = init_anchor (Mode_init: the INIT peer edge, only in a running cycle; on a core with INIT), and then
       h_a = max((H - 0x300) mod 2^24, 0x100) with H as held in d; otherwise h_a = h
     follow = follow_en & mode & accept (the ACCEPT hook with its 9-bit signed err), generated only on a core with
       FOLLOW (FOLLOW_RTL and SHD_PRESENT[n]; none in the W4-W5 build, plan 定3): FOLLOW beats a re-phase (rph has
       ~follow) and its cycle's tick is case 5's; an ACCEPT with err = 0 is a FOLLOW too (the Q72 reading).

   [Variant] values other than [Good] are the planted defects of section 15.11.3 (test/rtl/test_nco.ml and the
   nco group of test/rtl/test_core_units.ml). *)

open! Base
open Hardcaml
open Signal
module E = Protoemu_isa.Encoding
module G = E.Gates (Signal)

module Variant = struct
  type t =
    | Good
    | Short_adder (* s = ACC + 256 in 25 bits: the carry is lost *)
    | No_per_clamp (* p = NCO_PER *)
    | No_h_clamp (* h = H *)
    | Counts_while_halted (* no case 2 *)
    | Late_freeze (* case 2 from the registered halted: counts in the first halted cycle *)
    | Anchor_keeps_tick (* the anchor does not suppress tick(d) *)
    | Anchor_keeps_tickp (* the anchor does not clear TICKP *)
    | Restart_keeps_tickp (* the restart does not clear TICKP (the P0 spike) *)
    | Halt_beats_restart (* no restart while halted *)
    | Unmet_anchor (* a WAIT with a = 1 also anchors on its timeout path *)
    | Reset_keeps_acc (* the per-core RESET OP leaves ACC *)
    | Same_cycle_consume (* TICKP' = (TICKP | tick_d) & ~cons: m5 broken *)
    | Stalled_consumes (* cons without retire *)
    | Inbc_keeps (* INBC does not consume *)
    | Engine_owned_delivered (* tick_d = tick *)
    | Rephase_clears_tickp
    | Rephase_beats_anchor
    | Rephase_while_halted
    | Rephase_no_min (* ACC' = floor(p/2) + 256*CLKREC_ADV without the min with p - 256 *)
    | Mask_tick_suppressed (* tick_u = tick *)
    (* W4-E step E2 (section 15.12.4) *)
    | Init_uses_h (* h_a = h on the INIT anchor *)
    | Init_saturates (* H - 0x300 floors at 0 instead of wrapping mod 2^24 *)
    | Init_no_clamp (* h' without the max with 0x100 *)
    | Init_clamp_first (* h' = max(H, 0x100) - 0x300 *)
    | Init_keeps_tickp
    | Init_keeps_tick
    | Follow_beats_anchor
    | Rephase_beats_follow (* rph without ~follow, and the re-phase row above the FOLLOW row *)
    | Follow_while_halted (* the FOLLOW row above the halt row *)
    | Follow_suppresses_tick
    | Follow_no_lo_clamp
    | Follow_no_hi_clamp
    | Follow_hi_p (* upper bound max(ACC*, p) *)
    | Follow_err_sign (* ACC* + 256 err *)
    | Follow_unsigned_err
    | Follow_on_acc (* the correction from ACC, not ACC* *)
    | Follow_ignores_en
    | Follow_ignores_mode
    | Follow_needs_err (* no FOLLOW when err = 0 *)
    | Follow_without_rtl (* the FOLLOW logic built also when FOLLOW_RTL = 0 *)
  [@@deriving sexp_of]

  let planted =
    [ "short_adder", Short_adder
    ; "no_per_clamp", No_per_clamp
    ; "no_h_clamp", No_h_clamp
    ; "counts_while_halted", Counts_while_halted
    ; "late_freeze", Late_freeze
    ; "anchor_keeps_tick", Anchor_keeps_tick
    ; "anchor_keeps_tickp", Anchor_keeps_tickp
    ; "restart_keeps_tickp", Restart_keeps_tickp
    ; "halt_beats_restart", Halt_beats_restart
    ; "unmet_anchor", Unmet_anchor
    ; "reset_keeps_acc", Reset_keeps_acc
    ; "same_cycle_consume", Same_cycle_consume
    ; "stalled_consumes", Stalled_consumes
    ; "inbc_keeps", Inbc_keeps
    ; "engine_owned_delivered", Engine_owned_delivered
    ; "rephase_clears_tickp", Rephase_clears_tickp
    ; "rephase_beats_anchor", Rephase_beats_anchor
    ; "rephase_while_halted", Rephase_while_halted
    ; "rephase_no_min", Rephase_no_min
    ; "mask_tick_suppressed", Mask_tick_suppressed
    ; "init_uses_h", Init_uses_h
    ; "init_saturates", Init_saturates
    ; "init_no_clamp", Init_no_clamp
    ; "init_clamp_first", Init_clamp_first
    ; "init_keeps_tickp", Init_keeps_tickp
    ; "init_keeps_tick", Init_keeps_tick
    ; "follow_beats_anchor", Follow_beats_anchor
    ; "rephase_beats_follow", Rephase_beats_follow
    ; "follow_while_halted", Follow_while_halted
    ; "follow_suppresses_tick", Follow_suppresses_tick
    ; "follow_no_lo_clamp", Follow_no_lo_clamp
    ; "follow_no_hi_clamp", Follow_no_hi_clamp
    ; "follow_hi_p", Follow_hi_p
    ; "follow_err_sign", Follow_err_sign
    ; "follow_unsigned_err", Follow_unsigned_err
    ; "follow_on_acc", Follow_on_acc
    ; "follow_ignores_en", Follow_ignores_en
    ; "follow_ignores_mode", Follow_ignores_mode
    ; "follow_needs_err", Follow_needs_err
    ; "follow_without_rtl", Follow_without_rtl
    ]
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; op_reset : 'a (* per-core RESET OP *)
    ; halted : 'a (* Core.O.halted *)
    ; retire : 'a (* Core.O.retire *)
    ; dout : 'a [@bits 16] (* the core's DOUT *)
    ; met : 'a (* Core.O.met *)
    ; nco_restart : 'a (* Cfg_table: a write to 0x02 or 0x03 in this cycle *)
    ; nco_per : 'a [@bits 24]
    ; nco_h : 'a [@bits 24]
    ; clkrec_adv : 'a [@bits 4]
    ; rephase : 'a (* W4-F: the clock-recovery trigger with its enables and mask, from tick_u *)
    ; engine_owned : 'a (* W4-F: an engine-owned slot *)
    ; init_anchor : 'a (* W4-E step E2, Mode_init: the INIT peer edge (a running cycle) *)
    ; follow_en : 'a (* Cfg_table nco_ctl[1]; read only on a core with FOLLOW *)
    ; mode : 'a (* Mode_init: MODE (1 = SHADOW); read only on a core with FOLLOW *)
    ; accept : 'a (* the ACCEPT hook (W6's shadow unit); read only on a core with FOLLOW *)
    ; accept_err : 'a [@bits 9] (* its err, two's complement *)
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { tickp : 'a
    ; tick : 'a
    ; tick_u : 'a
    ; tick_d : 'a
    ; acc : 'a [@bits 25]
    }
  [@@deriving hardcaml]
end

let acc_bits = 25

(* [first_of default rows]: the value of the first row whose condition is 1, else [default] *)
let first_of default rows = List.fold_right rows ~init:default ~f:(fun (c, v) acc -> mux2 c v acc)

(* max(v, 0x100) of a 24-bit 16.8 value (isa §7.2 Clamp): v < 0x100 iff v[23:8] = 0 *)
let clamp v = mux2 (select v 23 8 ==:. 0) (of_int ~width:24 0x100) v

let create ?(variant = Variant.Good) ?(params = Params.w4_w5) ~index scope (i : Signal.t I.t) : Signal.t O.t =
  if index < 0 || index >= Params.n_cores
  then Stdlib.invalid_arg (Printf.sprintf "Nco.create: index %d" index);
  let is v = Poly.equal variant v in
  let ( -- ) = Scope.naming scope in
  let nm s = Printf.sprintf "core%d_%s" index s in
  (* a combinational value under its own name: a fresh wire, so that no signal gets a second name *)
  let named s e =
    let w = wire (width e) -- nm s in
    w <== e;
    w
  in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let acc = wire acc_bits
  and tickp = wire 1 in
  (* p, h as held in c, clamped (isa §7.3.1) *)
  let p = if is Variant.No_per_clamp then i.nco_per else clamp i.nco_per in
  let h = if is Variant.No_h_clamp then i.nco_h else clamp i.nco_h in
  (* case 5: s = ACC + 256 in 26 bits (the carry is kept, §7.3.2 Interval); t5 = s >= p = the sign of s - p *)
  let s = if is Variant.Short_adder then sresize (acc +:. 256) 26 else sresize acc 26 +:. 256 in
  let s_minus_p = s -: uresize p 26 in
  let t5 = ~:(msb s_minus_p) in
  let acc_star = mux2 t5 (sel_bottom s_minus_p acc_bits) (sel_bottom s acc_bits) in
  (* the retiring word (fixed bits of the Encoding rows; a trapping word does not retire) *)
  let wait_row = E.row ~tw:Params.tw "WAIT" in
  let is_wait = G.fixed wait_row i.dout in
  let row name = G.fixed (E.row ~tw:Params.tw name) i.dout in
  (* anchor: a WAIT with a = 1 retiring on its met path, any m (a met POLL too; §7.5.1, RD-13) *)
  let wait_anchor =
    i.retire &: is_wait &: G.field wait_row 'a' i.dout &: (if is Variant.Unmet_anchor then vdd else i.met)
  in
  (* the INIT anchor (W4-E step E2): on a core with INIT only *)
  let init_anchor = if Mode_init.has_init params ~index then i.init_anchor else gnd in
  let anchor = wait_anchor |: init_anchor in
  (* cons: a retiring WAIT TICK (c = 0, i = 0) on its met path, OUTB, INB or INBC (§7.4.1, RD-13) *)
  let wait_tick = is_wait &: (G.field wait_row 'c' i.dout ==:. 0) &: ~:(G.field wait_row 'i' i.dout) in
  let consumer =
    (wait_tick &: i.met) |: row "OUTB" |: row "INB" |: (if is Variant.Inbc_keeps then gnd else row "INBC")
  in
  let cons = if is Variant.Stalled_consumes then consumer else i.retire &: consumer in
  (* the FOLLOW correction (W4-E step E2): generated only on a core with FOLLOW (FOLLOW_RTL 0 in the W4-W5 build) *)
  let with_follow = Cfg_table.has_follow params ~index || is Variant.Follow_without_rtl in
  let follow =
    if not with_follow
    then gnd
    else (
      let en = if is Variant.Follow_ignores_en then vdd else i.follow_en in
      let md = if is Variant.Follow_ignores_mode then vdd else i.mode in
      let f = en &: md &: i.accept in
      if is Variant.Follow_needs_err then f &: (i.accept_err <>:. 0) else f)
  in
  let restart = if is Variant.Halt_beats_restart then i.nco_restart &: ~:(i.halted) else i.nco_restart in
  let halted =
    if is Variant.Counts_while_halted
    then gnd
    else if is Variant.Late_freeze
    then reg spec i.halted
    else i.halted
  in
  (* a re-phase acts only if nothing earlier in §7.5.8 wins and the core runs (§6.11, §7.5.7) *)
  let rph =
    let base = i.rephase &: ~:restart &: (if is Variant.Rephase_beats_follow then vdd else ~:follow) in
    if is Variant.Rephase_while_halted
    then base &: ~:anchor
    else if is Variant.Rephase_beats_anchor
    then base &: ~:halted
    else base &: ~:halted &: ~:anchor
  in
  (* the unsuppressed tick (case 5's tick without restart, halt or anchor; the receive mask of §6.11) and the tick
     after the re-phase rule of params.clkrec_tick (hw/README.md section 2) *)
  let tick_unsup =
    let anc =
      if is Variant.Anchor_keeps_tick
      then vdd
      else if is Variant.Init_keeps_tick
      then ~:wait_anchor
      else ~:anchor
    in
    ~:halted &: ~:restart &: anc &: t5 &: (if is Variant.Follow_suppresses_tick then ~:follow else vdd)
  in
  let tick_u = wire 1 -- nm "tick_u" in
  let tick_src = if is Variant.Mask_tick_suppressed then tick_unsup else tick_u in
  let tick =
    named
      "tick"
      (match params.Params.clkrec_tick with
       | Params.Clkrec_tick.Suppress -> tick_src &: ~:rph
       | Params.Clkrec_tick.Frozen -> tick_src)
  in
  tick_u <== (if is Variant.Mask_tick_suppressed then tick else tick_unsup);
  let tick_d = named "tick_d" (if is Variant.Engine_owned_delivered then tick else tick &: ~:(i.engine_owned)) in
  (* ACC(c+1): the first matching row (hw/README.md 15.11.2) *)
  let rephase_value =
    let half = uresize (select p 23 1) 24 in
    let adv = uresize (i.clkrec_adv @: zero 8) 24 in
    let a = half +: adv in
    let b = p -:. 256 in
    if is Variant.Rephase_no_min then a else mux2 (a <: b) a b
  in
  (* the anchor offset: h' = max((H - 0x300) mod 2^24, 0x100) on the INIT anchor (isa §7.5.6, §8.11.3) *)
  let h_init =
    if is Variant.Init_uses_h
    then h
    else if is Variant.Init_saturates
    then clamp (mux2 (i.nco_h <:. 0x300) (zero 24) (i.nco_h -:. 0x300))
    else if is Variant.Init_no_clamp
    then i.nco_h -:. 0x300
    else if is Variant.Init_clamp_first
    then h -:. 0x300
    else clamp (i.nco_h -:. 0x300)
  in
  let h_a = mux2 init_anchor h_init h in
  (* the FOLLOW value, 27-bit two's complement (isa §8.11.4) *)
  let follow_value =
    let w = 27 in
    let a = sresize (if is Variant.Follow_on_acc then acc else acc_star) w in
    let e = (if is Variant.Follow_unsigned_err then uresize else sresize) i.accept_err (w - 8) @: zero 8 in
    let cand = if is Variant.Follow_err_sign then a +: e else a -: e in
    let z = zero w in
    let lo = mux2 (a <+ z) a z in
    let pm1 = if is Variant.Follow_hi_p then uresize p w else uresize p w -:. 1 in
    let hi = mux2 (a >+ pm1) a pm1 in
    let c1 = if is Variant.Follow_no_lo_clamp then cand else mux2 (cand <+ lo) lo cand in
    (* the last step in 25 bits: the result lies in [min(ACC*, 0), max(ACC*, p - 1)], so no bit is dropped from a
       wider wire (the product lint rejects unused bits, section 9.1) *)
    if is Variant.Follow_no_hi_clamp
    then sel_bottom c1 acc_bits
    else mux2 (c1 >+ hi) (sel_bottom hi acc_bits) (sel_bottom c1 acc_bits)
  in
  let r_clear = (if is Variant.Reset_keeps_acc then restart else i.op_reset |: restart), zero acc_bits
  and r_halt = halted, acc
  and r_anchor = anchor, uresize p acc_bits -: uresize h_a acc_bits
  and r_follow = follow, follow_value
  and r_rph = rph, uresize rephase_value acc_bits in
  let acc_rows =
    if is Variant.Rephase_while_halted
    then [ r_clear; r_rph; r_halt; r_anchor; r_follow ]
    else if is Variant.Rephase_beats_anchor
    then [ r_clear; r_halt; r_rph; r_anchor; r_follow ]
    else if is Variant.Follow_beats_anchor
    then [ r_clear; r_halt; r_follow; r_anchor; r_rph ]
    else if is Variant.Follow_while_halted
    then [ r_clear; r_follow; r_halt; r_anchor; r_rph ]
    else if is Variant.Rephase_beats_follow
    then [ r_clear; r_halt; r_anchor; r_rph; r_follow ]
    else [ r_clear; r_halt; r_anchor; r_follow; r_rph ]
  in
  acc <== reg spec (first_of acc_star acc_rows) -- nm "acc";
  (* TICKP(c+1) (§7.4.1; m5: a consumer in c sees TICKP(c) only) *)
  let tickp_clear =
    i.op_reset
    |: (if is Variant.Restart_keeps_tickp then gnd else restart)
    |: (if is Variant.Anchor_keeps_tickp then gnd else if is Variant.Init_keeps_tickp then wait_anchor else anchor)
  in
  let tickp_run =
    if is Variant.Same_cycle_consume
    then (tickp |: tick_d) &: ~:cons
    else if is Variant.Rephase_clears_tickp
    then mux2 rph gnd (tick_d |: (tickp &: ~:cons))
    else tick_d |: (tickp &: ~:cons)
  in
  tickp <== reg spec (first_of tickp_run [ tickp_clear, gnd; halted, tickp ]) -- nm "tickp";
  { O.tickp; tick; tick_u; tick_d; acc }
;;
