(* Delivery 10 (W6-M1, specification tag s13-w5a, commit 82b793c7): the engine learn request REQ of isa 8.10.3
   (L7678-L7687) in the two situations of the readings register docs/plans/2026-11-19-w4-readings.md (rd) that the
   model did not follow, and guards for the neighbouring rules. Line numbers are those of docs/specs/isa.md at
   s13-w5a.
   - REQ is written when a learn slot starts on VP_A, in its reference cycle t: 1 for an engine learn slot, 0 for any
     other learn slot on VP_A (L7678-L7680). It is cleared in the sample cycle t+lambda+L of a learn slot on the pin
     that is VP_A in that cycle, when an overlap drops a learn slot on that pin, by a CHECK[VP_A] 1 -> 0 write, by a
     switch-MODE OP and by reset (L7680-L7683); a learn slot that starts on VP_A in the cycle of such a sample or
     overlap drop still writes REQ, after the clear (L7683-L7684). VP_A and REQ as held in the sample cycle decide
     where the learned level goes: the learn register if v = VP_A and REQ = 1, otherwise ISR (L7684-L7687).
   - rd RD-117: a learn slot whose start cycle is the first processed cycle u of its pin with K = START (step 0,
     "nothing else is processed for v", L7322-L7325) still writes REQ; the slot has no sample cycle, and REQ keeps
     the written value until the next write or clear.
   - rd RD-123: an engine learn slot dropped by ldrop (it coincides with a latch event on VP_A in its tick cycle,
     L7311-L7314) still writes REQ <- 1 (L7683-L7684).
   - rd RD-119 (the model already follows it): the OP clears (CHECK[VP_A] 1 -> 0, switch-MODE, per-core reset) and a
     learn slot start on VP_A in the same cycle: the clear wins, REQ = 0.
   Conventions (T_shadow): core0 in SHADOW, vpN observes ui_in[N], h = the START OP cycle, the instruction at index i
   (all 1-cycle) retires in h+2+i; "in c" is the state held in cycle c (after the edge that ends c-1), read after
   S.go s c. Engine learn configuration [el_cfg]: NCO period P = 8 (ticks at h+8k), BE_CTL.TX_EN = 1, PKT_MODE =
   DIFF = 0, VP_A = vp0; lambda = 3, so with E = 1, L = 2 a learn slot with reference t has the window [t+2, t+5]
   and samples in t+5 (L7627, L7633). *)
open H
module S = T_shadow

let el_cfg = [ (0x02, 0x800); (0x08, 0x01) ]
let el ?(e = 1) ?(l = 2) ?(check = 1) prog = S.shd ~e ~l ~check ~learn:true ~cfg:el_cfg prog
let c0 s = core s 0
let req s = S.field s "core0.LEARN.REQ"
let valid s = S.field s "core0.LEARN.VALID"
let lvlr s = S.field s "core0.LEARN.LVL"
let shadow_a = 0x18
let be_ctl = 0x08
let be_pins = 0x13

let run () =
  (* ================= rd RD-117: a learn slot starting in the step-0 cycle of its pin ================= *)
  test "lrn.rd117_engine_slot_in_the_start_cycle_writes_req" (fun () ->
      (* CHECK = 0, LEARN = 1 at START. The OUTB to vp0 in h+3 has CHECK[vp0] = 0: an ordinary OUTB (isa L7611-L7613)
         that fills TXHOLD. CHECK[vp0] 0 -> 1 written in h+7: vp0 is START at edge h+8 (L7057-L7059, L7428-L7429), so
         u = h+8 is vp0's first processed cycle with K = START. Engine learn holds in h+8 (L7649-L7650), so the data
         slot at the tick of h+8 is an engine learn slot on VP_A with t = h+8 (L7651-L7653). Variant "setd": SETD vp0 1
         retires in h+8, a latch event on VP_A in the slot's tick cycle (ldrop, L7311-L7314) *)
      List.iter (fun (name, last, k_after) ->
          let s = el ~check:0 ([ S.ldi_osr 1; S.outb 0 ] @ S.nops 4 @ [ last; S.park ]) in
          let h = S.begin_ s (fun _ -> S.lvl []) in
          S.op_at s (h + 7) (wcfg 0 shadow_a 0x11);
          eq (name ^ ": precondition: vp0 START in u = h+8 (isa L7428-L7429)") (S.kk s 0) S.k_start;
          eq (name ^ ": precondition: TXHOLD valid at the tick of h+8 (isa L7618-L7623)") (S.field s "core0.TXHOLD.VALID") 1;
          eq (name ^ ": precondition: REQ 0 in h+8") (req s) 0;
          S.go s (h + 9);
          eq (name ^ ": REQ <- 1 in u = h+8: the engine learn slot starting on VP_A writes REQ although step 0 processes nothing else for v (isa L7678-L7680, L7322-L7325; rd RD-117)") (req s) 1;
          eq (name ^ ": step 0 installs no LRN state: the slot has no sample cycle (isa L7322-L7325; rd RD-117)") (S.kk s 0) k_after;
          S.no_events (name ^ ": no report in u, no FW 0x41 for the slot (step 0, isa L7325; rd RD-117)");
          S.go s (h + 20);
          eq (name ^ ": REQ keeps the written value: no sample, no write, no clear up to h+19 (rd RD-117)") (req s) 1;
          eq (name ^ ": no learned level in the learn register") (valid s) 0;
          eq (name ^ ": nothing inserted into ISR") (c0 s).M.isr_cnt 0;
          S.no_events (name ^ ": no report"))
        [ ("plain", S.nop, S.k_none); ("setd", S.setd 0 1, S.k_level) ]);
  test "lrn.rd117_left_req_routes_a_sample_on_the_new_vp_a" (fun () ->
      (* CHECK = vp1 at START (vp0 unchecked); the OUTB to vp0 in h+3 is ordinary and fills TXHOLD; CHECK = vp0|vp1
         written in h+7: the engine learn slot of h+8 starts in vp0's START cycle and writes REQ <- 1 (rd RD-117). A learn
         OUTB to vp1 in h+18: vp1 is not VP_A, a direct learn slot with t = h+18 (isa L7618-L7619), window [h+20, h+23],
         sample in h+23; it writes no REQ (L7679). BE_PINS.VP_A <- vp1 written in h+20 (effect h+21). In h+23, VP_A =
         vp1 and REQ = 1 as held: the learned level goes to the learn register (L7684-L7687), and the sample clears REQ
         (L7680-L7681). Engine learn holds on vp1 from h+21, so the level is consumed at the tick of h+24 (L7658-L7662).
         vp1's line changes 0 -> 1 in h+21 (accepted, err 3 - 3 = 0). *)
      let s = el ~check:2 ([ S.ldi_osr 1; S.outb 0 ] @ S.nops 14 @ [ S.outb 1; S.park ]) in
      let h = S.begin_ s (fun h c -> S.lvl [ (h + 21, 1) ] c lsl 1) in
      S.op_at s (h + 7) (wcfg 0 shadow_a 0x13);
      S.go s (h + 9);
      eq "REQ <- 1 by the engine learn slot of vp0's START cycle h+8 (isa L7678-L7680; rd RD-117)" (req s) 1;
      S.go s (h + 19);
      eq "precondition: vp1's direct learn slot pending (LRN) in h+19" (S.kk s 1) S.k_lrn;
      eq "REQ kept: a learn slot on a vpin other than VP_A does not write it (isa L7679)" (req s) 1;
      S.op_at s (h + 20) (wcfg 0 be_pins 0x01);
      S.go s (h + 23);
      eq "precondition: vp1's slot still pending in its sample cycle h+23" (S.kk s 1) S.k_lrn;
      eq "precondition: REQ 1 as held in h+23" (req s) 1;
      S.go s (h + 24);
      eq "learn register valid: v = VP_A and REQ = 1 as held in the sample cycle route the level there (isa L7684-L7687; rd RD-117)" (valid s) 1;
      eq "learn register level = the learned level 1 (isa L7633, L7658)" (lvlr s) 1;
      eq "not inserted into ISR at the sample (isa L7686)" (c0 s).M.isr_cnt 0;
      eq "REQ cleared in the sample cycle of a learn slot on the pin that is VP_A (isa L7680-L7681)" (req s) 0;
      eq "vp1's out latch takes the learned level (isa L7636)" (((c0 s).M.out lsr 1) land 1) 1;
      S.go s (h + 25);
      eq "consumed at the tick of h+24 and inserted into ISR as a LEARN insert (isa L7658-L7663)" (c0 s).M.isr_cnt 1;
      eq "ISR bit 0 = the learned level" ((c0 s).M.isr land 1) 1;
      eq "RXBIT = the decoded bit (isa L7662)" (c0 s).M.rxbit 1;
      eq "learn register consumed (isa L7658)" (valid s) 0;
      S.no_events "no report";
      S.accepts_are "vp1's change accepted with err 0" [ (h + 21, 1, 0) ]);
  test "lrn.rd117_direct_slot_in_the_start_cycle_writes_req_0" (fun () ->
      (* TX_EN = 0 (default configuration): vp0 = VP_A is a direct vpin (isa L3035; rd RD-116). CHECK[vp0] 0 -> 1
         written in h+5: START at h+6; the learn OUTB to vp0 retiring in u = h+6 starts a direct learn slot on VP_A in
         vp0's step-0 cycle *)
      let s = S.shd ~check:0 ~learn:true (S.nops 4 @ [ S.outb 0; S.park ]) in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.op_at s (h + 5) (wcfg 0 shadow_a 0x11);
      eq "precondition: vp0 START in h+6 (isa L7428-L7429)" (S.kk s 0) S.k_start;
      S.go s (h + 7);
      eq "REQ = 0: a learn slot on VP_A that is not an engine learn slot writes 0 (isa L7680; rd RD-117)" (req s) 0;
      eq "no LRN state (isa L7322-L7325)" (S.kk s 0) S.k_none);
  test "lrn.rd117_direct_slot_in_the_start_cycle_rewrites_a_left_req_to_0" (fun () ->
      (* REQ = 1 left by the ldrop of h+8 (as in lrn.rd123_engine_slot_dropped_by_ldrop_writes_req). Then BE_CTL.TX_EN
         <- 0 (written in h+12), BE_PINS.VP_A <- vp1 (h+14) and CHECK <- vp0|vp1 with LEARN kept (h+21): vp1 is START at
         edge h+22 (L7428-L7429) and is VP_A, a direct vpin (L3035; rd RD-116). None of these writes clears REQ (the
         clears are those of L7680-L7683; this CHECK write changes CHECK[VP_A] 0 -> 1). The learn OUTB to vp1 retiring
         in u = h+22 starts a direct learn slot on VP_A in vp1's step-0 cycle. *)
      let s = el ([ S.outb 0 ] @ S.nops 5 @ [ S.setd 0 1 ] @ S.nops 13 @ [ S.outb 1; S.park ]) in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.go s (h + 9);
      eq "precondition: REQ 1 left by the ldrop of h+8 (isa L7683-L7684; rd RD-123)" (req s) 1;
      S.op_at s (h + 12) (wcfg 0 be_ctl 0x00);
      S.op_at s (h + 14) (wcfg 0 be_pins 0x01);
      S.op_at s (h + 21) (wcfg 0 shadow_a 0x13);
      eq "precondition: REQ still 1 in h+22" (req s) 1;
      eq "precondition: vp1 START in h+22" (S.kk s 1) S.k_start;
      S.go s (h + 23);
      eq "REQ <- 0: the direct learn slot starting on VP_A in vp1's step-0 cycle writes 0 (isa L7679-L7680, L7322-L7325; rd RD-117)" (req s) 0;
      eq "no LRN state (isa L7322-L7325)" (S.kk s 1) S.k_none);

  (* ================= rd RD-123: an engine learn slot dropped by ldrop ================= *)
  test "lrn.rd123_engine_slot_dropped_by_ldrop_writes_req" (fun () ->
      (* learn OUTB to VP_A = vp0 in h+2: TXHOLD valid without data (isa L7618-L7623); its data slot at the tick of h+8
         is an engine learn slot with t = h+8. SETD vp0 1 retires in h+8: a latch event (LEVEL(0)) on vp0 in the slot's
         tick cycle, so ev is the latch event and ldrop = 1 (L7311-L7314): FW 0x41 with err -lambda = -3
         (L7365-L7366), expected = the latch event's level 0 (L7416). This is the rd's distinguishing stimulus. *)
      let s = el ([ S.outb 0 ] @ S.nops 5 @ [ S.setd 0 1; S.park ]) in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.go s (h + 8);
      eq "precondition: REQ 0 in h+8" (req s) 0;
      S.go s (h + 9);
      S.events_are "precondition: the learn slot dropped by ldrop (isa L7311-L7314, L7365-L7366)" [ (h + 8, S.fw, 0, -3) ];
      S.ev_fields "FW 0x41" (List.hd (S.events ())) ~cycle:(h + 8) ~kind:S.fw ~vpin:0 ~exp:0 ~obs:0 ~err:(-3) ~code:0x41;
      eq "precondition: the latch event's LEVEL installed (isa L7370)" (S.kk s 0) S.k_level;
      eq "REQ <- 1 in h+8: the engine learn slot dropped by ldrop still writes REQ, after the clear (isa L7683-L7684; rd RD-123)" (req s) 1;
      S.go s (h + 20);
      eq "REQ kept: the dropped slot has no sample, nothing writes or clears REQ up to h+19 (isa L7678-L7684)" (req s) 1;
      eq "no learned level in the learn register" (valid s) 0;
      eq "nothing inserted into ISR" (c0 s).M.isr_cnt 0;
      S.events_are "no further report" [ (h + 8, S.fw, 0, -3) ]);
  test "lrn.rd123_left_req_rewritten_0_by_a_direct_learn_slot_on_vp_a" (fun () ->
      (* REQ = 1 left by the ldrop of h+8 (as above). BE_CTL.TX_EN <- 0 written in h+18 (effect h+19): vp0 is then a
         direct vpin (isa L3035; rd RD-116), and a learn OUTB to vp0 in h+22 starts a direct learn slot on VP_A with
         t = h+22 (L7611-L7619). Variant "ldrop": the same learn OUTB with a side-set vp0 out 1, a latch event (EDGE(1))
         in the slot's start cycle, so the direct slot is dropped by ldrop (L7311-L7314). vp0 is driven 0 since the
         SETD of h+8 and its line stays 0. *)
      List.iter (fun (name, ob, k_after) ->
          let s = el ([ S.outb 0 ] @ S.nops 5 @ [ S.setd 0 1 ] @ S.nops 13 @ [ ob; S.park ]) in
          let h = S.begin_ s (fun _ -> S.lvl []) in
          S.go s (h + 9);
          eq (name ^ ": precondition: REQ 1 left by the ldrop of h+8 (isa L7683-L7684; rd RD-123)") (req s) 1;
          S.op_at s (h + 18) (wcfg 0 be_ctl 0x00);
          S.go s (h + 22);
          eq (name ^ ": precondition: REQ still 1 in h+22") (req s) 1;
          S.go s (h + 23);
          eq (name ^ ": REQ <- 0: a learn slot on VP_A that is not an engine learn slot writes 0 (isa L7679-L7680; rd RD-123: the left REQ is rewritten at the next VP_A slot start)") (req s) 0;
          eq (name ^ ": vp0's state after h+22") (S.kk s 0) k_after;
          if name = "plain" then begin
            S.go s (h + 28);
            eq (name ^ ": sample in h+27 with v = VP_A and REQ = 0: into ISR (isa L7684-L7686)") (c0 s).M.isr_cnt 1;
            eq (name ^ ": ISR bit 0 = the learned level 0") ((c0 s).M.isr land 1) 0;
            eq (name ^ ": not in the learn register") (valid s) 0
          end)
        [ ("plain", S.outb 0, S.k_lrn); ("ldrop", S.outb ~e:true ~ss:1 0, S.k_edge) ]);
  test "lrn.rd123_engine_slot_ldrop_with_an_overlap_drop_writes_req" (fun () ->
      (* E = 1, L = 6: window [t+2, t+9], so the engine learn slot of h+8 is still pending (A = 8 < W1 = 9) at the next
         tick h+16. Learn OUTBs to vp0 in h+2 and h+10 fill TXHOLD for the ticks of h+8 and h+16. SETD vp0 1 retires in
         h+16: ev is the latch event; the pending slot is dropped by the overlap (FW 0x41, err A - lambda = 5,
         L7363-L7364), which clears REQ (L7681-L7682); the slot of h+16 is dropped by ldrop, one FW 0x41 event with the
         overlap's err (L7398-L7400). *)
      let s = el ~l:6 ([ S.outb 0 ] @ S.nops 7 @ [ S.outb 0 ] @ S.nops 5 @ [ S.setd 0 1; S.park ]) in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.go s (h + 16);
      eq "precondition: the slot of h+8 pending in h+16" (S.kk s 0) S.k_lrn;
      eq "precondition: REQ 1 in h+16 (written in h+8)" (req s) 1;
      S.go s (h + 17);
      S.events_are "precondition: one FW 0x41 with the overlap's err (isa L7363-L7364, L7398-L7400)" [ (h + 16, S.fw, 0, 5) ];
      eq "precondition: counter +1" s.M.divcnt 1;
      eq "precondition: the latch event's LEVEL installed" (S.kk s 0) S.k_level;
      eq "REQ <- 1 in h+16: the engine learn slot starting there writes REQ after the overlap's clear, also when ldrop drops it (isa L7681-L7684; rd RD-123)" (req s) 1;
      S.go s (h + 30);
      eq "REQ kept: neither slot samples" (req s) 1;
      eq "no learned level in the learn register" (valid s) 0;
      eq "nothing inserted into ISR" (c0 s).M.isr_cnt 0;
      S.events_are "no further report" [ (h + 16, S.fw, 0, 5) ]);

  (* ================= guards: the clears, their order with a slot start, the routing ================= *)
  test "lrn.req_sample_clear_and_same_cycle_slot_write" (fun () ->
      (* engine learn slot at the tick of h+8 (learn OUTB in h+2), sample in h+13 *)
      let s = el [ S.outb 0; S.park ] in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.go s (h + 13);
      eq "REQ 1 as held in the sample cycle h+13 (isa L7679-L7680)" (req s) 1;
      S.go s (h + 14);
      eq "the sample of h+13 routed to the learn register (isa L7685-L7686)" (valid s) 1;
      eq "REQ cleared in the sample cycle of a learn slot on VP_A (isa L7680-L7681)" (req s) 0;
      (* E = 1, L = 5: window [t+2, t+8]: the slot of h+8 samples in h+16, the tick of the next engine learn slot (learn
         OUTB in h+10) *)
      let s = el ~l:5 ([ S.outb 0 ] @ S.nops 7 @ [ S.outb 0; S.park ]) in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.go s (h + 16);
      eq "precondition: the slot of h+8 pending in its sample cycle h+16" (S.kk s 0) S.k_lrn;
      S.go s (h + 17);
      eq "the sample of h+16 routed to the learn register (isa L7685-L7686)" (valid s) 1;
      eq "the slot of h+16 pending (isa L7382-L7385)" (S.kk s 0) S.k_lrn;
      eq "REQ 1: the slot starting in the sample cycle writes REQ after the sample's clear (isa L7683-L7684)" (req s) 1;
      S.no_events "no report");
  test "lrn.req_cleared_by_an_overlap_drop_on_vp_a" (fun () ->
      (* engine learn slot of h+8 pending; SETD vp0 1 retires in h+10 (no tick): the latch event drops the slot by
         overlap (FW 0x41, err A - lambda = 2 - 3 = -1, isa L7363-L7364); no learn slot starts in h+10 *)
      let s = el ([ S.outb 0 ] @ S.nops 7 @ [ S.setd 0 1; S.park ]) in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.go s (h + 10);
      eq "precondition: REQ 1 in h+10" (req s) 1;
      eq "precondition: LRN in h+10" (S.kk s 0) S.k_lrn;
      S.go s (h + 11);
      S.events_are "precondition: the overlap drop" [ (h + 10, S.fw, 0, -1) ];
      eq "REQ cleared when an overlap drops a learn slot on VP_A (isa L7681-L7682)" (req s) 0;
      S.go s (h + 20);
      eq "no learned level (the slot never samples)" (valid s) 0;
      eq "REQ stays 0" (req s) 0);
  test "lrn.rd119_check_write_in_the_tick_cycle" (fun () ->
      (* engine learn slot at the tick of h+8 (learn OUTB in h+2); a SHADOW_A write in h+8 (effect at edge h+9) *)
      List.iter (fun (name, w, want_req, want_k) ->
          let s = el [ S.outb 0; S.park ] in
          let h = S.begin_ s (fun _ -> S.lvl []) in
          S.go s (h + 8);
          eq (name ^ ": precondition: REQ 0 in h+8") (req s) 0;
          S.op_at s (h + 8) (wcfg 0 shadow_a w);
          eq (name ^ ": REQ in h+9") (req s) want_req;
          eq (name ^ ": vp0's state in h+9") (S.kk s 0) want_k)
        [ ("CHECK[VP_A] 1 -> 0: the clear beats the write of the slot starting in the same cycle (isa L7057-L7058, L7682; rd RD-119)",
           0x10, 0, S.k_none);
          ("CHECK[vp1] 0 -> 1, CHECK[VP_A] unchanged: no clear, the slot's write stands (isa L7060-L7061, L7679-L7680)",
           0x13, 1, S.k_lrn) ]);
  test "lrn.rd119_reset_and_mode_clear_req" (fun () ->
      let s = el [ S.outb 0; S.park ] in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.op_at s (h + 8) (creset 0);
      eq "per-core reset in the tick cycle of an engine learn slot: REQ 0 in h+9, the clear wins (isa L7683, L7430-L7432; rd RD-119)" (req s) 0;
      let s = el [ S.outb 0; S.park ] in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.go s (h + 10);
      eq "precondition: REQ 1 in h+10" (req s) 1;
      ignore (M.step s ~rst:true ());
      eq "chip reset clears REQ (isa L7683)" (req s) 0;
      (* a switch-MODE OP is accepted only while the core is HALTED (L7067-L7068), so no learn slot starts in its cycle *)
      let s = el [ S.outb 0; S.park ] in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.op_at s (h + 9) (stop 0);
      eq "precondition: REQ 1 in h+10, core0 HALTED" (req s) 1;
      S.op_at s (h + 10) (mode_shadow 0);
      eq "switch-MODE OP clears REQ at its edge (isa L7069-L7071, L7683)" (req s) 0);
  test "lrn.req_sample_on_another_vpin_goes_to_isr_and_keeps_req" (fun () ->
      (* CHECK = vp0|vp1. Engine learn slot on VP_A = vp0 at the tick of h+8 (learn OUTB in h+2), sample in h+13; a
         direct learn slot on vp1 from the learn OUTB of h+6 (window [h+8, h+11], sample in h+11; vp1's line changes
         0 -> 1 in h+9). In h+11 REQ = 1, but vp1 is not VP_A *)
      let s = el ~check:3 ([ S.outb 0 ] @ S.nops 3 @ [ S.outb 1; S.park ]) in
      let h = S.begin_ s (fun h c -> S.lvl [ (h + 9, 1) ] c lsl 1) in
      S.go s (h + 11);
      eq "precondition: REQ 1 in h+11" (req s) 1;
      S.go s (h + 12);
      eq "vp1's level inserted into ISR: v is not VP_A (isa L7684-L7686)" (c0 s).M.isr_cnt 1;
      eq "ISR bit 0 = vp1's learned level 1" ((c0 s).M.isr land 1) 1;
      eq "not in the learn register" (valid s) 0;
      eq "REQ kept: only the sample of a learn slot on the pin that is VP_A clears it (isa L7680-L7681)" (req s) 1;
      S.go s (h + 14);
      eq "vp0's sample of h+13 goes to the learn register (isa L7685-L7686)" (valid s) 1;
      eq "and clears REQ (isa L7680-L7681)" (req s) 0;
      S.no_events "no report")
