(* Delivery 8 (W4, specification tag s13-w4a): rule (a) of C3, owner ruling 2026-11-19 (design v1 §13 change
   record S59). Line numbers are those of docs/specs/isa.md at s13-w4a (sha256 a478ebce...2212).
   - A clock-recovery re-phase in cycle d suppresses the tick that isa 7.3.1 would give in d without it (the
     unsuppressed tick): no bit-engine update, TICKP not set, not counted in T, tick-aligned requests not applied at
     it; a pending TICKP is not cleared (isa 6.11 l.5194-5198; 7.3.1 case 4 l.6267-6272; 7.3.4 l.6338-6343;
     3.9.4 l.2107; 7.5.7 l.6603-6606).
   - The receive mask of d is taken with the unsuppressed tick: a pending PKT_TX_START applied at it makes d the
     cycle s0, so receive is masked, no re-phase occurs and the tick is not suppressed (isa 6.11 l.5217-5221;
     6.13.7 l.5601-5605).
   - A FOLLOW correction in d wins: no re-phase, nothing suppressed (isa 6.11 l.5205-5208; 7.3.1 l.6267-6270;
     7.5.8 l.6610-6616; 8.11.4 l.7800-7801).
   - A restart and an anchor still beat the re-phase and clear TICKP (isa 6.11 l.5223-5224; 7.3.1 cases 1 and 3
     l.6262-6266; 7.4.1 l.6370; 7.5.8 l.6613-6616).
   - End to end: an isolated SE0 at one K -> J transition of a USB ACK whose J is detected in a cycle with a due
     tick; under the earlier rule that bit was decoded twice (isa 6.11 l.5198-5200), now once (l.5201-5202).
   Conventions: h = the START OP cycle; the instruction at index i retires in h+2+i unless it waits; "after c" is
   the core state at the edge that ends cycle c. *)
open H
module E = T_engine
module S = T_shadow
module U = Usb

let pr = Printf.sprintf
let nop = 0x2500
let park = 0x6500
let wtick = 0x4000
let anchor = 0x4510   (* WAIT ALWAYS,ANC *)
let c0 s = core s 0

(* ---- records: (cycle, outputs, cores after the cycle's edge) ---- *)
let at r c =
  match List.find_opt (fun (c', _, _) -> c' = c) r with
  | Some x -> x
  | None -> raise (Check (pr "no record of cycle %d" c))

let after r c = let _, _, cs = at r c in cs.(0)
let mon r c = let _, o, _ = at r c in o.M.mons.(0)
let tick_list ?(from = 0) h r =
  List.filter_map (fun (c, o, _) -> if o.M.mons.(0).M.tick && c - h >= from then Some (c - h) else None) r

let ints l = String.concat "; " (List.map string_of_int l)
let eq_list what got want =
  if got <> want then raise (Check (pr "%s: got [%s], want [%s]" what (ints got) (ints want)))

(* ---- generic receive, single-ended clock recovery on VP_B = vp1 (ui_in[1]) ----
   NCO_PER 0x800 (p = 2048, P = 8: ticks at h + 8k after the START), CLKREC_EN 1, CLKREC_ADV 2: a re-phase loads
   min(p/2 + 512, p - 256) = 1536 and the first tick after it falls 2 cycles later (isa 6.11 l.5188, l.5190-5191);
   T counts ticks (T_CFG 0x10); CRC_INIT loads 0x15 into a 5-bit CRC_R. *)
let gcfg =
  [ (0x02, 0x800); (0x08, 0x02); (0x13, 0x04); (0x11, 0x0010); (0x06, 0x21); (0x01, 0x10); (0x0A, 0x15);
    (0x0D, 4 lsl 6) ]

(* WAIT TICK takes the tick of h+8 (retires in h+9), CTL CRC_INIT retires in h+10 (request pending from h+11),
   LDI TR,#5 in h+11, the 5-tick DELAY issues in h+12 (T = 5) and is still waiting in d *)
let gprog = [ wtick; 0xD181; 0x9005; 0x6520; park ]
let d_rel = 16      (* d = h+16, a tick of the unchanged schedule *)
let r_rephase = 1536

(* with ~edge, VIS[vp1] goes 0 -> 1 first in h+16: the re-phase trigger falls in d; 40 cycles h+1 .. h+40 *)
let gen ?(edge = true) ?(prog = gprog) ?(cfg = []) () =
  let s, h = E.run1 ~cfg:(gcfg @ cfg) prog in
  vfun := (fun n -> if edge && n >= h + d_rel then 2 else 0);
  let r = E.record s 40 in
  (h, r)

(* the same line, one step in d (optionally with a host OP), then 30 cycles d+1 .. d+30 *)
let gen_step ?(cfg = []) ?op prog =
  let s, h = E.run1 ~cfg:(gcfg @ cfg) prog in
  vfun := (fun n -> if n >= h + d_rel then 2 else 0);
  goto s (h + d_rel);
  let before = M.copy_core (c0 s) in
  let o = step ?op s in
  let k = M.copy_core (c0 s) in
  let r = E.record s 30 in
  (h, before, o.M.mons.(0), k, r)

(* ---- packet mode, transmit and receive enabled (T_engine.tx_cfg_ext: P = 4, ticks at h + 4k; CLKREC_ADV 0, so a
   re-phase loads p/2 = 512 and the next tick falls 2 cycles later). J (V = 2) until h+3, K (V = 1) from h+4: a
   J -> K transition against LAST_JK = J in h+4, a tick cycle. *)
let pkt ~start =
  let s, h = E.run1 ~cfg:E.tx_cfg_ext (if start then [ 0xD184 (* CTL PKT_TX_START *); park ] else [ park ]) in
  vfun := (fun n -> if n >= h + 4 then 1 else 2);
  let r = E.record s 12 in
  (h, r)

(* ---- shadow: core0 in SHADOW, CHECK vp0, E = L = 5, FOLLOW_EN as given, generic receive with clock recovery on
   vp1 (CLKREC_ADV 0). SETX vp0=1 in h+2, the anchor in h+12 (H = 4.0, P = 8: ticks h+16, h+24, ...). *)
let fcfg fl = [ (0x02, 0x800); (0x04, 0x0400); (0x06, if fl then 0x03 else 0x01); (0x08, 0x02); (0x13, 0x04) ]

let fol_run ~fl prog =
  (* the peer's vp0 edge and the vp1 change both in h+16 *)
  let line h n = S.lvl [ (h + 5, 1); (h + 16, 0) ] n lor (S.lvl [ (h + 16, 1) ] n lsl 1) in
  let s = S.shd ~cfg:(fcfg fl) prog in
  let h = S.begin_ s line in
  let r = List.init 40 (fun _ -> let c = s.M.counter in let o = S.st s in (c, o, Array.map M.copy_core s.M.cores)) in
  (h, r)

let run () =
  (* ================= the tick of the re-phase cycle is suppressed (isa 6.11 l.5194-5198) ================= *)
  test "c3.beg040_tick_of_the_rephase_cycle_suppressed" (fun () ->
      let h0, r0 = gen ~edge:false () in
      eq_list "line constant: the unsuppressed schedule (case 5), relative to h" (tick_list h0 r0) [ 8; 16; 24; 32; 40 ];
      let h, r = gen () in
      let d = h + d_rel in
      ok "the case-5 tick is due in d: ACC(d) + 256 >= p" ((after r (d - 1)).M.acc + 256 >= 2048);
      eqb "tick(d) = 0: the re-phase suppresses the unsuppressed tick (isa 6.11 l.5194-5197; 7.3.1 case 4 l.6270-6271)"
        (mon r d).M.tick false;
      eqb "tick_d(d) = 0" (mon r d).M.tick_d false;
      eq "ACC(d+1) = min(p/2 + 256*2, p - 256) (isa 6.11 l.5188)" (after r d).M.acc r_rephase;
      eq_list "ticks: none in d, the first after d in d + 2 (isa 6.11 l.5190-5191)" (tick_list h r) [ 8; 18; 26; 34 ]);
  test "c3.beg040_no_engine_update_at_the_suppressed_tick" (fun () ->
      let h, r = gen () in
      let d = h + d_rel in
      eq "RXBIT before d" (after r (d - 1)).M.rxbit 0;
      eq "RXBIT(d+1): the suppressed tick updates no B1 register (isa 6.11 l.5196, l.5198; 7.3.4 l.6339-6340)"
        (after r d).M.rxbit 0;
      eq "NRZI_ST(d+1)" (after r d).M.nrzi_st 0;
      eq "RXBIT after the re-phased tick d+2: the new level sampled there" (after r (d + 2)).M.rxbit 1;
      eq "NRZI_ST after d+2" (after r (d + 2)).M.nrzi_st 1);
  test "c3.beg040_tickp_not_set_by_the_suppressed_tick" (fun () ->
      let h, r = gen () in
      let d = h + d_rel in
      eqb "TICKP(d) = 0 (the tick of h+8 was taken by WAIT TICK in h+9)" (after r (d - 1)).M.tickp false;
      eqb "TICKP(d+1) = 0: the suppressed tick does not set TICKP (isa 6.11 l.5196-5197; 7.3.4 l.6340)"
        (after r d).M.tickp false;
      eqb "TICKP after the tick of d+2" (after r (d + 2)).M.tickp true);
  test "c3.beg040_suppressed_tick_not_counted_in_t" (fun () ->
      let h, r = gen () in
      let d = h + d_rel in
      eq "T(d) = 5 (DELAY of 5 ticks issued in h+12)" (after r (d - 1)).M.t 5;
      eq "T(d+1) = 5: not counted in T (isa 6.11 l.5196; 7.3.4 l.6340)" (after r d).M.t 5;
      eq "T after the tick of d+2" (after r (d + 2)).M.t 4);
  test "c3.beg040_requests_not_applied_at_the_suppressed_tick" (fun () ->
      let h, r = gen () in
      let d = h + d_rel in
      eqb "CRC_INIT pending in d" (after r (d - 1)).M.rq_crc_init true;
      eqb "CRC_INIT still pending after d (isa 6.11 l.5197; 3.9.4 l.2107; 7.3.4 l.6340-6341)" (after r d).M.rq_crc_init true;
      eq "CRC_R not loaded in d" (after r d).M.crc_r 0;
      eqb "applied at the tick of d+2" (after r (d + 2)).M.rq_crc_init false;
      eq "CRC_R loaded at d+2" (after r (d + 2)).M.crc_r 0x15);

  (* ================= priorities: restart > anchor > re-phase (isa 6.11 l.5223-5224, 7.5.8) ================= *)
  test "c3.tick027_restart_beats_rephase_in_a_tick_cycle" (fun () ->
      let h, before, m, k, r = gen_step ~op:(wcfg 0 0x02 0x800) [ park ] in
      eqb "TICKP pending in d (the tick of h+8)" before.M.tickp true;
      eqb "restart in d: tick(d) = 0 (isa 7.3.1 case 1 l.6262)" m.M.tick false;
      eq "the restart beats the re-phase: ACC(d+1) = 0 (isa 6.11 l.5223; 7.3.1 l.6262; 7.5.8 l.6613-6616)" k.M.acc 0;
      eqb "restart: TICKP(d+1) = 0 (isa 7.3.1 l.6263; 7.4.1 l.6370)" k.M.tickp false;
      eq_list "restart: ticks at d + 8k (isa 7.6)" (tick_list h r) [ 24; 32; 40 ];
      let h, before, m, k, r = gen_step [ park ] in
      eqb "TICKP pending in d" before.M.tickp true;
      eqb "the re-phase alone: tick(d) = 0 (isa 6.11 l.5194-5197)" m.M.tick false;
      eq "the re-phase alone: ACC(d+1) = 1536" k.M.acc r_rephase;
      eqb "the re-phase alone: TICKP(d+1) = 1, a pending tick is not cleared (isa 6.11 l.5197-5198; 7.3.4 l.6341-6342)"
        k.M.tickp true;
      eq_list "the re-phase alone: ticks" (tick_list h r) [ 18; 26; 34; 42 ]);
  test "c3.tick026_anchor_beats_rephase_in_a_tick_cycle" (fun () ->
      (* WAIT ALWAYS,ANC at index 14 is met in d = h+16; H = 4.0, so the anchor puts the next tick in d + 4 *)
      let cfg = [ (0x04, 0x0400) ] in
      let h, before, m, k, r = gen_step ~cfg (List.init 14 (fun _ -> nop) @ [ anchor; park ]) in
      eqb "TICKP pending in d" before.M.tickp true;
      eqb "anchor in d: tick(d) = 0 (isa 7.3.1 case 3 l.6265)" m.M.tick false;
      eq "the anchor beats the re-phase: ACC(d+1) = p - h = 1024 (isa 6.11 l.5223-5224; 7.3.1 l.6265)" k.M.acc 1024;
      eqb "anchor: TICKP(d+1) = 0 (isa 7.3.1 l.6265; 7.4.1 l.6370)" k.M.tickp false;
      eq_list "anchor: ticks at d + 4 + 8k" (tick_list h r) [ 20; 28; 36; 44 ];
      let h, before, m, k, r = gen_step ~cfg [ park ] in
      eqb "TICKP pending in d" before.M.tickp true;
      eqb "the re-phase alone: tick(d) = 0" m.M.tick false;
      eq "the re-phase alone: ACC(d+1) = 1536" k.M.acc r_rephase;
      eqb "the re-phase alone: TICKP(d+1) = 1 (isa 7.3.4 l.6341-6342)" k.M.tickp true;
      eq_list "the re-phase alone: ticks" (tick_list h r) [ 18; 26; 34; 42 ]);

  (* ================= the receive mask uses the unsuppressed tick (isa 6.11 l.5217-5221) ================= *)
  test "c3.pkrx_mask_taken_with_the_unsuppressed_tick" (fun () ->
      let h, r = pkt ~start:true in
      let d = h + 4 in
      eqb "PKT_TX_START applied at the unsuppressed tick of d: tick(d) = 1, not suppressed (isa 6.11 l.5218-5220)"
        (mon r d).M.tick true;
      eq "TX_PH(d+1) = SYNC: d is s0 (isa 6.13.7 l.5594)" (after r d).M.tx_ph 1;
      eq "receive masked in s0, no re-phase: ACC(d+1) = the case-5 value 0 (isa 6.13.7 l.5601-5603)" (after r d).M.acc 0;
      eq_list "ticks: the first SYNC slot keeps its NCO length" (tick_list h r) [ 4; 8; 12 ];
      let h, r = pkt ~start:false in
      let d = h + 4 in
      eqb "no request: receive not masked, the re-phase suppresses tick(d) (isa 6.11 l.5194-5197)" (mon r d).M.tick false;
      eq "ACC(d+1) = p/2 = 512" (after r d).M.acc 512;
      eq "TX_PH(d+1) = IDLE" (after r d).M.tx_ph 0;
      eq "NRZI_ST(d+1) = 0: no receive slot in d" (after r d).M.nrzi_st 0;
      eq_list "ticks" (tick_list h r) [ 6; 10 ]);

  (* ================= FOLLOW and a re-phase in one cycle with a due tick (isa 6.11 l.5205-5208) ================= *)
  test "c3.fol007_follow_beats_rephase_in_a_tick_cycle" (fun () ->
      (* SETV vp0=0 retires in h+14 (model event t = h+14); the peer's vp0 edge in h+16 is an ACCEPT with
         err = 2 - λ = -1; vp1 changes in h+16, a re-phase trigger; h+16 is a tick of the anchored schedule *)
      let prog = [ S.setx 0 1 ] @ S.nops 9 @ [ anchor; nop; S.setv 0 0; park ] in
      let h, r = fol_run ~fl:true prog in
      let d = h + 16 in
      S.accepts_are "the ACCEPT" [ (d, 0, -1) ];
      eqb "FOLLOW wins: no re-phase, tick(d) not suppressed (isa 6.11 l.5205-5208; 7.3.1 l.6269-6270)" (mon r d).M.tick true;
      eq "ACC(d+1) = the FOLLOW value ACC* + 256 = 256 (isa 8.11.4 l.7790), not the re-phase value" (after r d).M.acc 256;
      eqb "TICKP(d+1) = 1: the tick of d is delivered" (after r d).M.tickp true;
      eq_list "FOLLOW: ticks from h+13" (tick_list ~from:13 h r) [ 16; 23; 31; 39 ];
      let h, r = fol_run ~fl:false prog in
      let d = h + 16 in
      S.accepts_are "the ACCEPT (FOLLOW_EN = 0)" [ (d, 0, -1) ];
      eqb "FOLLOW_EN = 0: the re-phase acts and suppresses tick(d) (isa 6.11 l.5194-5197)" (mon r d).M.tick false;
      eq "ACC(d+1) = p/2 = 1024" (after r d).M.acc 1024;
      eqb "TICKP(d+1) = 0" (after r d).M.tickp false;
      eq_list "the re-phase alone: ticks from h+13" (tick_list ~from:13 h r) [ 20; 28; 36 ]);
  test "c3.fol007_follow_err0_beats_rephase_in_a_tick_cycle" (fun () ->
      (* as above with SETV in h+13: err = 3 - λ = 0. An ACCEPT with err = 0 is a FOLLOW correction (isa 8.11.4
         l.7786-7788, l.7795: it leaves ACC* unchanged), so it wins over the re-phase and nothing is suppressed
         (model/questions.txt Q72, reading A) *)
      let prog = [ S.setx 0 1 ] @ S.nops 9 @ [ anchor; S.setv 0 0; park ] in
      let h, r = fol_run ~fl:true prog in
      let d = h + 16 in
      S.accepts_are "the ACCEPT" [ (d, 0, 0) ];
      eqb "FOLLOW (err 0) wins: tick(d) not suppressed" (mon r d).M.tick true;
      eq "ACC(d+1) = ACC* = 0" (after r d).M.acc 0;
      eq_list "ticks from h+13: the anchored schedule unchanged" (tick_list ~from:13 h r) [ 16; 24; 32; 40 ];
      let h, r = fol_run ~fl:false prog in
      let d = h + 16 in
      eqb "FOLLOW_EN = 0: tick(d) suppressed by the re-phase" (mon r d).M.tick false;
      eq_list "the re-phase alone: ticks from h+13" (tick_list ~from:13 h r) [ 20; 28; 36 ]);

  (* ================= end to end: one bit of a USB ACK decoded once (isa 6.11 l.5198-5202) ================= *)
  test "c3.usb_isolated_se0_bit_decoded_once" (fun () ->
      (* ACK (PID 0xD2) at 50 MHz, P = 33.333 cycles, CLKREC_ADV 1 (A2; m = 16, isa 6.11 table). Line states: SYNC
         K J K J K J K K, PID J J K J J K K K, EOP. An isolated SE0 of 16 cycles (320 ns; the U-02 case of the C3
         measurement) at the K -> J transition into state 11 (PID bit 3 = 0): D+ falls on time, D- rises 16 cycles
         late, so J is detected in nk + 16, where the case-5 tick of the schedule set by the re-phase at state 10 is
         due. Under the earlier rule that tick sampled J and the re-phased tick nk + 32 sampled the same J again,
         one bit decoded twice (isa 6.11 l.5198-5200; U4 receipt 7.1); PIDREG became 0xB2. Under rule (a) the tick
         of nk + 16 is suppressed and the bit is sampled once, by the re-phased tick nk + 32 (l.5201-5202). *)
      let states = U.packet_states (U.pid_packet 0xD2) in
      let s, h = E.run1 ~cfg:(E.pkt_cfg () @ [ (0x06, 0x10) ]) [ park ] in
      let t0 = h + 40 in
      let base = U.v_of_states ~t0 ~p:E.p_usb states in
      let st n = U.st_of_pins (base n land 1) ((base n lsr 1) land 1) in
      let nk = t0 + int_of_float (ceil (11. *. E.p_usb)) in
      ok "state 11 (J) starts in nk after K" (st nk = U.J && st (nk - 1) = U.K);
      let w = 16 in
      vfun := (fun n -> if n >= nk && n < nk + w then 0 else base n);
      goto s (nk + w);
      ok "the case-5 tick is due in the detection cycle nk + 16: ACC + 256 >= p" ((c0 s).M.acc + 256 >= 0x2155);
      let r = E.record s 20 in
      goto s (U.end_cycle ~t0 ~p:E.p_usb states + 60);
      let c = c0 s in
      eq "PIDREG: the ACK decoded, every bit once" c.M.pidreg 0xD2;
      eqb "PKT_EOP" c.M.pkt_eop true;
      eqb "CRC_OK (valid handshake)" c.M.crc_ok true;
      eqb "STUFF_ERR" c.M.stuff_err false;
      eqb "no tick in the detection cycle nk + 16 (suppressed)" (mon r (nk + w)).M.tick false;
      eqb "the re-phased tick in nk + 32 (m = 16)" (mon r (nk + w + 16)).M.tick true;
      eq_list "ticks in nk + 16 .. nk + 35, relative to nk" (tick_list nk r) [ 32 ])
