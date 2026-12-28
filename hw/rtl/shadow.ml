(* The shadow unit of one core (W6-B1; interface hw/README-shadow.md; isa.md at tag s13-w5a §8.6): the per-pin state
   (K, Y, A) of vpins 0..3, the per-cycle algorithm of §8.6.3 (steps 0-4 and AGE, L7319-L7392, the LRN branches
   included), the OP effects of §8.6.5 (L7426-L7440), the report fields of §8.6.4 (L7414-L7424) and the core's pin-event
   slot for the divergence latch (count and highest-priority event, §8.9.3 L7531-L7539).

   Built by Core_units.unit_ on every core with Cfg_table.has_shadow. Inputs: Shadow_hook.To_shadow (cycle c);
   outputs: Shadow_hook.From_shadow. Registers core<n>_shd_<v>_k (3 bits: NONE 0, START 1, EDGE 2, LEVEL 3, REL 4,
   LRN 5, CLAIM 6, ICLAIM 7), core<n>_shd_<v>_y (1) and core<n>_shd_<v>_a (9, saturating at 511), R+C, reset 0
   (L7063). In a flattened scope (the product and every test circuit) the block adds no hierarchy level; in an
   unflattened scope (the route-A measure view) it is the module protoemu_shadow<n>, instance u_shadow<n>.

   Readings (hw/README-shadow.md section 7):
   - the algorithm runs for pin v only in a processed cycle with MODE = SHADOW and CHECK[v] = 1 (L7019-L7023): run =
     processed & mode & check[v]; otherwise the state is held (H-FREEZE, L7406) and there is no report;
   - md and mn from the latches and VPIN_OD as held in c (L7121-L7123, L7308-L7310); ev: LEVEL(mn) for Z -> driven,
     EDGE(mn) for driven -> other driven level, REL(md) for driven -> Z, else LRN if a learn slot starts, else NONE
     (L7153-L7157); ldrop = a learn slot together with a latch event (L7312-L7314); iend[v] = init_anchor & init_v = v
     (L7315);
   - window bounds by >= or <= with W0 = 3 - E, W1 = 3 + L, WC = max(E - 3, 0) (L7026), computed without negative
     numbers: A >= W0 <=> A + E >= 3, A <= W0 - 1 <=> A + E <= 2, A >= WC <=> A + 3 >= E, a <= E - λ <=> a + 3 <= E;
   - err in 9 bits, two's complement, no saturation (L7418-L7424): A - 3; -a - 3; -min(E+1, 256) = not E; min(L+1,
     255); -3;
   - the OP effects at edge c+1 replace the algorithm's next state (whether or not c is processed, L7437-L7439): a
     per-core RESET OP: START if mode & check[v], else NONE (L7430-L7432); a switch-MODE OP: START if mode_new &
     check[v] (L7069); a SHADOW_A write with check_new[v] /= check[v]: START if check_new[v] & mode (L7057-L7060); each
     with Y = A = 0;
   - order of one pin's reports: steps 1-2 LATE/EXTRA, steps 3-4 LATE/EXTRA, FW 0x41; pins 0..3 (L7398-L7400,
     L7535-L7536); count = the sum, at most 12.

   LEARN (W6-B2; hw/README-shadow.md section 9; isa §8.10 L7602-L7707): the learn-OUTB mask, engine learn, the
   registers core<n>_learn_req (REQ), core<n>_learn_lvl and core<n>_learn_valid (the learn register; R+C, reset 0;
   rd RD-107) and the routing of each LEARN_SAMPLE (to the learn register or a direct LEARN insert).

   [Variant] values other than [Good] are planted defects for test/rtl/shadow/test_shadow.ml only (one line each);
   Mn_is_md and Shd_everywhere act in Core_units.unit_. The W6-B2 values (after Shd_everywhere, list [planted_learn])
   are for test/rtl/shadow/test_learn.ml. *)

open! Base
open Hardcaml
open Signal
module To_shadow = Shadow_hook.To_shadow
module From_shadow = Shadow_hook.From_shadow
module Pin_events = Shadow_hook.Pin_events

module Variant = struct
  type t =
    | Good
    | W1_wide (* step 1: EDGE and LEVEL resolve at A >= W1 + 1 *)
    | W0_ignored (* step 1 EDGE: a change with s = Y is accepted whatever A *)
    | Late_err_unsat (* LATE err = L + 1, without the min with 255 *)
    | Wc_strict (* step 4: a claim expires at A > WC *)
    | Level_no_absorb (* step 1 LEVEL: a change inside the window is not used *)
    | Rel_always (* step 3: REL installed even when W0 - 1 < 1 *)
    | Fw_err_no_lambda (* step 3 overlap: FW err = A *)
    | Ldrop_ignored (* a learn slot dropped by a latch event gives no FW *)
    | Iclaim_expires (* step 4 also expires an INIT claim *)
    | Iend_any_vpin (* iend[v] = init_anchor, whatever init_v *)
    | Age_wraps (* A wraps at 512 *)
    | Start_always_level (* step 0: LEVEL(out) even when mn = Z *)
    | Op_none (* the OP effects give NONE where START is due *)
    | Check_wr_all (* a SHADOW_A write resets every pin, changed or not *)
    | Unprocessed_runs (* the algorithm also runs in non-processed cycles *)
    | Fw_first (* on one pin the FW is reported before the LATE/EXTRA *)
    | Count_pins (* count = the number of pins with an event *)
    | Od_ignored (* md and mn ignore VPIN_OD *)
    | Extra_exp_y (* EXTRA expected = Y instead of not s *)
    | Op_keeps_ya (* the OP effects keep Y and A *)
    | Lrn_second_ok (* LRN: a second change is accepted *)
    | Mn_is_md (* Core_units wiring: To_shadow.vout_mn, voe_mn = the latches as held *)
    | Shd_everywhere (* Core_units: a shadow unit on every core, whatever SHD_PRESENT, with its own CHECK copy *)
    (* W6-B2 *)
    | Req_clear_wins (* a sample or overlap-drop clear of REQ beats a learn slot starting on VP_A in that cycle *)
    | Req_no_overlap_clear (* an overlap drop on VP_A does not clear REQ *)
    | Req_check_wr_kept (* a SHADOW_A write with CHECK[VP_A] 1 -> 0 does not clear REQ *)
    | Req_mode_kept (* a switch-MODE OP does not clear REQ *)
    | Req_start_needs_run (* REQ is written only by a start that the pin's algorithm processes (not in START) *)
    | Route_req_only (* routing at the sample by REQ alone, whatever VP_A *)
    | Learn_valid_kept (* a tick does not consume the learn register *)
    | Lrn_mask_no_except (* the learn-OUTB mask ignores the PKT_MODE/DIFF exception *)
    | Lrn_ignores_mode (* the learn-OUTB mask ignores MODE *)
    | Lrn_core0_only (* the learn-OUTB mask is 0 in every unit but core 0's (SHD_PRESENT 0b111) *)
  [@@deriving sexp_of]

  let planted =
    [ "w1_wide", W1_wide
    ; "w0_ignored", W0_ignored
    ; "late_err_unsat", Late_err_unsat
    ; "wc_strict", Wc_strict
    ; "level_no_absorb", Level_no_absorb
    ; "rel_always", Rel_always
    ; "fw_err_no_lambda", Fw_err_no_lambda
    ; "ldrop_ignored", Ldrop_ignored
    ; "iclaim_expires", Iclaim_expires
    ; "iend_any_vpin", Iend_any_vpin
    ; "age_wraps", Age_wraps
    ; "start_always_level", Start_always_level
    ; "op_none", Op_none
    ; "check_wr_all", Check_wr_all
    ; "unprocessed_runs", Unprocessed_runs
    ; "fw_first", Fw_first
    ; "count_pins", Count_pins
    ; "od_ignored", Od_ignored
    ; "extra_exp_y", Extra_exp_y
    ; "op_keeps_ya", Op_keeps_ya
    ; "lrn_second_ok", Lrn_second_ok
    ; "mn_is_md", Mn_is_md
    ; "shd_everywhere", Shd_everywhere
    ]
  ;;

  let planted_learn =
    [ "req_clear_wins", Req_clear_wins
    ; "req_no_overlap_clear", Req_no_overlap_clear
    ; "req_check_wr_kept", Req_check_wr_kept
    ; "req_mode_kept", Req_mode_kept
    ; "req_start_needs_run", Req_start_needs_run
    ; "route_req_only", Route_req_only
    ; "learn_valid_kept", Learn_valid_kept
    ; "lrn_mask_no_except", Lrn_mask_no_except
    ; "lrn_ignores_mode", Lrn_ignores_mode
    ; "lrn_core0_only", Lrn_core0_only
    ]
  ;;
end

(* K codes (isa L7300) *)
let k_none = 0
let k_start = 1
let k_edge = 2
let k_level = 3
let k_rel = 4
let k_lrn = 5
let k_claim = 6
let k_iclaim = 7
let lambda = 3

(* the inputs of the block as a circuit or a hierarchy level: clock, reset and every To_shadow field *)
module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; sh : 'a To_shadow.t
    }
  [@@deriving hardcaml]
end

(* one report of one pin: valid, kind (01 LATE, 10 EXTRA, 11 FW), expected, err (9 bits), code *)
type rep =
  { valid : Signal.t
  ; kind : Signal.t
  ; expected : Signal.t
  ; err : Signal.t
  ; code : Signal.t
  }

let mux_rep c a b =
  { valid = mux2 c a.valid b.valid
  ; kind = mux2 c a.kind b.kind
  ; expected = mux2 c a.expected b.expected
  ; err = mux2 c a.err b.err
  ; code = mux2 c a.code b.code
  }
;;

let no_rep = { valid = gnd; kind = zero 2; expected = gnd; err = zero 9; code = zero 8 }

(* the pin state (K, Y, A) *)
type st =
  { k : Signal.t
  ; y : Signal.t
  ; a : Signal.t
  }

let mux_st c a b = { k = mux2 c a.k b.k; y = mux2 c a.y b.y; a = mux2 c a.a b.a }
let kc v = of_int ~width:3 v

(* the algorithm of §8.6.3 for pin v in cycle c: the next state before the OP effects, the three report slots and
   LEARN_SAMPLE; [run] gates the state change and the reports *)
let pin (variant : Variant.t) ~v (i : Signal.t To_shadow.t) (q : st) =
  let is x = Poly.equal variant x in
  let b x = bit x v in
  let s = b i.vis in
  let chg = s ^: b i.vis_prev in
  (* MD (L7121-L7123): open drain: driven 0 when oe & ~out, else Z; push-pull: driven out when oe *)
  let od = if is Variant.Od_ignored then gnd else b i.od in
  let md_of ~out ~oe = mux2 od (oe &: ~:out) oe, mux2 od gnd out in
  let md_drv, md_lvl = md_of ~out:(b i.vout) ~oe:(b i.voe) in
  let mn_drv, mn_lvl = md_of ~out:(b i.vout_mn) ~oe:(b i.voe_mn) in
  (* the model event (L7153-L7157; edge-only: no change of MD, no latch event) *)
  let ev_level = ~:md_drv &: mn_drv in
  let ev_edge = md_drv &: mn_drv &: (md_lvl ^: mn_lvl) in
  let ev_rel = md_drv &: ~:mn_drv in
  let lat = ev_level |: ev_edge |: ev_rel in
  let lst = b i.lrn_start in
  let ev_lrn = ~:lat &: lst in
  let ldrop = if is Variant.Ldrop_ignored then gnd else lat &: lst in
  let iend = i.init_anchor &: if is Variant.Iend_any_vpin then vdd else i.init_v ==:. v in
  (* window comparisons in 10 bits (A 9 bits, E and L 8 bits) *)
  let w10 x = uresize x 10 in
  let ae a = w10 a +: w10 i.e in
  let w1 = w10 i.l +:. lambda in
  let le_w1 a = w10 a <=: w1 in
  let ge_w1 a = w10 a >=: w1 in
  let ge_w1_el a = if is Variant.W1_wide then w10 a >: w1 else ge_w1 a in
  let ge_w0 a = ae a >=:. lambda in
  let lt_w0 a = ae a <:. lambda in
  let le_w0m1 a = ae a <=:. lambda - 1 in
  let ge_w0m1 a = ae a >=:. lambda - 1 in
  let ge_wc a = if is Variant.Wc_strict then w10 a +:. lambda >: w10 i.e else w10 a +:. lambda >=: w10 i.e in
  let a_ok a = w10 a +:. lambda <=: w10 i.e in
  (* err values (L7418-L7424) *)
  let late_err =
    if is Variant.Late_err_unsat then uresize i.l 9 +:. 1 else mux2 (i.l ==:. 255) (of_int ~width:9 255) (uresize i.l 9 +:. 1)
  in
  let extra_e = ~:(uresize i.e 9) (* -min(E+1, 256) = -(E+1) = not E in 9 bits *) in
  let a_minus a = a -:. lambda in
  let minus_a a = zero 9 -: a -:. lambda in
  let is_k k c = k ==:. c in
  let late_rep ~y = { valid = vdd; kind = of_int ~width:2 1; expected = y; err = late_err; code = zero 8 } in
  let extra_rep ~y ~err =
    { valid = vdd; kind = of_int ~width:2 2; expected = (if is Variant.Extra_exp_y then y else ~:s); err; code = zero 8 }
  in
  let k0 = q.k
  and y0 = q.y
  and a0 = q.a in
  (* step 0 (L7322-L7325) *)
  let start = is_k k0 k_start in
  let st0 =
    if is Variant.Start_always_level
    then { k = kc k_level; y = mn_lvl; a = zero 9 }
    else { k = mux2 mn_drv (kc k_level) (kc k_none); y = mux2 mn_drv mn_lvl y0; a = mux2 mn_drv (zero 9) a0 }
  in
  (* step 1: the pending prediction or learn slot (L7327-L7350) *)
  let is_edge = is_k k0 k_edge
  and is_level = is_k k0 k_level
  and is_rel = is_k k0 k_rel
  and is_lrn = is_k k0 k_lrn in
  let edge_chg = is_edge &: chg &: le_w1 a0 in
  let edge_acc = (s ==: y0) &: if is Variant.W0_ignored then vdd else ge_w0 a0 in
  let edge_extra = edge_chg &: ~:edge_acc in
  let edge_late = is_edge &: ~:edge_chg &: ge_w1_el a0 in
  let level_res = is_level &: ge_w1_el a0 in
  let level_late = level_res &: (s <>: y0) in
  let level_used = if is Variant.Level_no_absorb then gnd else is_level &: chg in
  let rel_chg = is_rel &: chg &: le_w0m1 a0 in
  let rel_end = is_rel &: ~:rel_chg &: ge_w0m1 a0 in
  let lrn_chg = is_lrn &: chg &: le_w1 a0 in
  let lrn_bad = lt_w0 a0 |: if is Variant.Lrn_second_ok then gnd else y0 in
  let lrn_extra = lrn_chg &: lrn_bad in
  let lrn_acc = lrn_chg &: ~:lrn_bad in
  let sample = is_lrn &: ge_w1 a0 in
  let used = edge_chg |: level_used |: rel_chg |: lrn_chg in
  let k1 = mux2 (edge_chg |: edge_late |: level_res |: rel_chg |: rel_end |: sample) (kc k_none) k0 in
  let y1 = y0 |: lrn_acc in
  let step1_late = edge_late |: level_late in
  let step1_extra = edge_extra |: rel_chg |: lrn_extra in
  (* step 2: an unexplained change (L7352-L7360) *)
  let unexpl = chg &: ~:used in
  let claim1 = is_k k1 k_claim |: is_k k1 k_iclaim in
  let s2_iclaim_z = unexpl &: ~:md_drv &: iend in
  let s2_extra = unexpl &: md_drv &: claim1 in
  let s2_claim = unexpl &: md_drv &: ~:claim1 in
  let k2 =
    mux2 s2_iclaim_z (kc k_iclaim)
      (mux2 s2_extra (kc k_none) (mux2 s2_claim (mux2 iend (kc k_iclaim) (kc k_claim)) k1))
  in
  let a2 = mux2 (s2_iclaim_z |: s2_claim) (zero 9) a0 in
  let y2 = y1 in
  let r12 =
    mux_rep step1_late (late_rep ~y:y0)
      (mux_rep step1_extra (extra_rep ~y:y0 ~err:(a_minus a0))
         (mux_rep s2_extra (extra_rep ~y:y1 ~err:extra_e) no_rep))
  in
  (* step 3: a new model event (L7362-L7388) *)
  let ev = lat |: ev_lrn in
  let pend = is_k k2 k_edge |: is_k k2 k_level |: is_k k2 k_rel |: is_k k2 k_lrn in
  let fw_ov = ev &: pend in
  let fw_ld = ev &: ~:pend &: ldrop in
  let new_level = (ev_level |: ev_edge) &: mn_lvl in
  let fw_err = mux2 fw_ov (if is Variant.Fw_err_no_lambda then a2 else a_minus a2) (of_int ~width:9 (-lambda)) in
  let fw = { valid = fw_ov |: fw_ld; kind = of_int ~width:2 3; expected = new_level; err = fw_err; code = of_int ~width:8 0x41 } in
  let k3a = mux2 fw_ov (kc k_none) k2 in
  let claim = is_k k3a k_claim |: is_k k3a k_iclaim in
  let ic = is_k k3a k_iclaim in
  let ok = claim &: (ic |: a_ok a2) in
  let edge_match = ev_edge &: claim &: (s ==: mn_lvl) in
  let edge_install = ev_edge &: ~:edge_match in
  let rel_install = ev_rel &: ~:claim &: if is Variant.Rel_always then vdd else i.e <=:. 1 in
  let s3_extra_a = (edge_match |: ev_rel |: ev_lrn) &: claim &: ~:ok in
  let s3_extra_e = edge_install &: claim in
  let k3 =
    mux2 ev_level (kc k_level)
      (mux2 edge_match (kc k_none)
         (mux2 edge_install (kc k_edge)
            (mux2 ev_rel (mux2 rel_install (kc k_rel) (kc k_none)) (mux2 ev_lrn (kc k_lrn) k3a))))
  in
  let y3 =
    mux2 (ev_level |: edge_install) mn_lvl (mux2 rel_install md_lvl (mux2 ev_lrn (claim &: ok) y2))
  in
  let a3 = mux2 (ev_level |: edge_install |: rel_install |: ev_lrn) (zero 9) a2 in
  (* step 4: claim expiry (L7389-L7391) *)
  let expiring = if is Variant.Iclaim_expires then is_k k3 k_claim |: is_k k3 k_iclaim else is_k k3 k_claim in
  let s4_extra = expiring &: ge_wc a3 in
  let k4 = mux2 s4_extra (kc k_none) k3 in
  let r34 =
    mux_rep s3_extra_a (extra_rep ~y:y2 ~err:(minus_a a2))
      (mux_rep s3_extra_e (extra_rep ~y:y2 ~err:extra_e) (mux_rep s4_extra (extra_rep ~y:y3 ~err:extra_e) no_rep))
  in
  (* steps 0-4 and AGE (L7392): A advances while K /= NONE, saturating at 511 *)
  let sel = mux_st start st0 { k = k4; y = y3; a = a3 } in
  let aged = if is Variant.Age_wraps then sel.a +:. 1 else mux2 (sel.a ==:. 511) sel.a (sel.a +:. 1) in
  let alg = { sel with a = mux2 (is_k sel.k k_none) sel.a aged } in
  let gate r = { r with valid = r.valid &: ~:start } in
  (* W6-B2: step 3 drops a pending learn slot as an overlap (FW 0x41; isa L7681-L7682) *)
  let ov_lrn = fw_ov &: is_k k2 k_lrn &: ~:start in
  alg, gate r12, gate r34, gate fw, sample &: ~:start, s, ov_lrn, start
;;

let body ?(variant = Variant.Good) ~index scope (i : Signal.t I.t) : Signal.t From_shadow.t =
  let ( -- ) = Scope.naming scope in
  let is x = Poly.equal variant x in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let t = i.sh in
  let pins =
    List.init 4 ~f:(fun v ->
      let nm f = Printf.sprintf "core%d_shd_%d_%s" index v f in
      let qk = wire 3
      and qy = wire 1
      and qa = wire 9 in
      let q = { k = qk; y = qy; a = qa } in
      let alg, r12, r34, fw, sample, s, ov_lrn, start = pin variant ~v t q in
      let chk = bit t.check v in
      let run = (if is Variant.Unprocessed_runs then vdd else t.processed) &: t.mode &: chk in
      let next = mux_st run alg q in
      (* OP effects at the edge (L7426-L7440): one OP per cycle *)
      let wr_changes = t.shadow_a_wr &: if is Variant.Check_wr_all then vdd else bit t.check_new v ^: chk in
      let op_any = t.core_reset |: t.mode_switch |: wr_changes in
      let op_start =
        mux2 t.core_reset (t.mode &: chk) (mux2 t.mode_switch (t.mode_new &: chk) (bit t.check_new v &: t.mode))
      in
      let op_st =
        { k = (if is Variant.Op_none then kc k_none else mux2 op_start (kc k_start) (kc k_none))
        ; y = (if is Variant.Op_keeps_ya then next.y else gnd)
        ; a = (if is Variant.Op_keeps_ya then next.a else zero 9)
        }
      in
      let d = mux_st op_any op_st next in
      (* W6-B2 step 4: K keeps isa §8.6.1's 3-bit code in synthesis (yosys fsm_detect skips a register whose wire
         carries fsm_encoding "none"; without it route A re-encoded K one-hot and kept the 3-bit K too) *)
      qk
      <== (Signal.add_attribute
             (reg spec d.k)
             (Rtl_attribute.create ~value:(Rtl_attribute.Value.String "none") "fsm_encoding")
           -- nm "k");
      qy <== (reg spec d.y -- nm "y");
      qa <== (reg spec d.a -- nm "a");
      let g r = { r with valid = r.valid &: run } in
      let order = if is Variant.Fw_first then [ g fw; g r12; g r34 ] else [ g r12; g r34; g fw ] in
      order, sample &: run, s, ov_lrn &: run, start)
  in
  (* the core's pin-event slot: the count and the first report in the order pins 0..3, each pin in its own order *)
  let count =
    if is Variant.Count_pins
    then
      List.fold pins ~init:(zero 4) ~f:(fun acc (reps, _, _, _, _) ->
        acc +: uresize (reduce ~f:( |: ) (List.map reps ~f:(fun r -> r.valid))) 4)
    else
      List.fold pins ~init:(zero 4) ~f:(fun acc (reps, _, _, _, _) ->
        List.fold reps ~init:acc ~f:(fun acc r -> acc +: uresize r.valid 4))
  in
  let none = no_rep, zero 2, gnd in
  let head, hvpin, hobs =
    List.fold_right
      (List.concat_mapi pins ~f:(fun v (reps, _, s, _, _) -> List.map reps ~f:(fun r -> r, of_int ~width:2 v, s)))
      ~init:none
      ~f:(fun (r, vp, s) (hr, hv, hs) -> mux_rep r.valid r hr, mux2 r.valid vp hv, mux2 r.valid s hs)
  in
  (* LEARN (W6-B2; hw/README-shadow.md 9.1, 9.4; isa L7611-L7613, L7649-L7650, L7658-L7687) *)
  let field4 f = concat_lsb (List.map pins ~f) in
  let samples = field4 (fun (_, smp, _, _, _) -> smp)
  and ovls = field4 (fun (_, _, _, ov, _) -> ov)
  and starts = field4 (fun (_, _, _, _, st) -> st) in
  let at_a x = Mux_tree.mux t.vp_a (bits_lsb x) (* 2:1 tree (hw/README.md 15.7: no COMBDLY) *) in
  let lrn_mask =
    if is Variant.Lrn_core0_only && index <> 0
    then zero 4
    else
    concat_lsb
      (List.init 4 ~f:(fun v ->
         let excepted = (t.vp_a ==:. v) &: t.tx_en &: (t.pkt_mode |: t.diff) in
         (if is Variant.Lrn_ignores_mode then vdd else t.mode)
         &: t.learn
         &: bit t.check v
         &: if is Variant.Lrn_mask_no_except then vdd else ~:excepted))
  in
  let eng_learn = t.mode &: t.learn &: t.tx_en &: ~:(t.pkt_mode) &: ~:(t.diff) &: at_a t.check in
  let nmr f = Printf.sprintf "core%d_learn_%s" index f in
  let req = wire 1
  and lvl = wire 1
  and valid = wire 1 in
  (* REQ: OP clears (reset, MODE switch, CHECK[VP_A] 1 -> 0) win; then a start on VP_A in its reference cycle writes
     lrn_eng after a sample or overlap-drop clear on VP_A in that cycle (start after clear, L7683-L7684; RD-117: also
     in the pin's START cycle) *)
  let clr_mr = t.core_reset |: t.mode_switch in
  let clr_op =
    (if is Variant.Req_mode_kept then t.core_reset else clr_mr) |: if is Variant.Req_check_wr_kept then gnd else t.shadow_a_wr &: at_a t.check &: ~:(at_a t.check_new)
  in
  let clr_alg = at_a samples |: if is Variant.Req_no_overlap_clear then gnd else at_a ovls in
  let st = at_a t.lrn_start in
  let st = if is Variant.Req_clear_wins then st &: ~:clr_alg else st in
  let st = if is Variant.Req_start_needs_run then st &: ~:(at_a starts) else st in
  let req_next = mux2 clr_op gnd (mux2 st t.lrn_eng (mux2 clr_alg gnd req)) in
  (* routing at the sample with VP_A and REQ as held (L7684-L7687) *)
  let to_reg v = (if is Variant.Route_req_only then vdd else t.vp_a ==:. v) &: req in
  let lrn_ins = concat_lsb (List.init 4 ~f:(fun v -> bit samples v &: ~:(to_reg v))) in
  let wr_v = List.init 4 ~f:(fun v -> bit samples v &: to_reg v) in
  let wr = reduce ~f:( |: ) wr_v in
  let wr_lvl = reduce ~f:( |: ) (List.mapi wr_v ~f:(fun v w -> w &: bit t.vis v)) in
  (* the learn register: written at the sample (a new ℓ overwrites an unconsumed one), consumed at every tick event of
     the core (processed by the engine if engine learn holds there, else discarded; L7658-L7667); LVL kept on
     consumption (README-shadow 9.8 (b)) *)
  let tick_clr = if is Variant.Learn_valid_kept then gnd else t.tick in
  let valid_next = mux2 clr_mr gnd (mux2 wr vdd (mux2 tick_clr gnd valid)) in
  let lvl_next = mux2 clr_mr gnd (mux2 wr wr_lvl lvl) in
  req <== (reg spec req_next -- nmr "req");
  lvl <== (reg spec lvl_next -- nmr "lvl");
  valid <== (reg spec valid_next -- nmr "valid");
  { From_shadow.pins =
      { Pin_events.count
      ; kind = head.kind
      ; vpin = hvpin
      ; expected = head.expected
      ; observed = hobs
      ; err = head.err
      ; code = head.code
      }
  ; lrn_sample = samples
  ; lrn_mask
  ; lrn_ins
  ; eng_learn
  ; learn_lvl = lvl
  ; learn_valid = valid
  }
;;

(* the block in [scope]: inline in a flattened scope, the module protoemu_shadow<index> otherwise *)
let create ?variant ~index scope ~clock ~rst_sync_n (sh : Signal.t To_shadow.t) : Signal.t From_shadow.t =
  let i = { I.clock; rst_sync_n; sh } in
  if Scope.flatten_design scope
  then body ?variant ~index scope i
  else (
    let module H = Hierarchy.In_scope (I) (From_shadow) in
    H.hierarchical
      ~scope
      ~name:(Printf.sprintf "protoemu_shadow%d" index)
      ~instance:(Printf.sprintf "u_shadow%d" index)
      (body ?variant ~index)
      i)
;;

(* the block alone (the step-2 tests): inputs clock, rst_sync_n and every To_shadow field; outputs pins_<field>,
   lrn_sample and (since W6-B2) the LEARN fields *)
let circuit ?variant ~index () =
  let scope = Scope.create ~flatten_design:true () in
  let i = I.map2 I.port_names I.port_widths ~f:Signal.input in
  let o = body ?variant ~index scope i in
  Circuit.create_exn ~name:"protoemu_shadow" (From_shadow.to_list (From_shadow.map2 From_shadow.port_names o ~f:Signal.output))
;;
