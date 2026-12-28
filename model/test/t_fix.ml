(* Delivery 1 (part 2b2), first half: the fixes M01-M10 of model/takeover-read.txt, the two review points of
   the delivery message, and the model changes of SPEC-CHANGE-1 (s13-w3a) outside the shadow unit: Q46,
   Q48-Q53, Q55 and isa 3.14.7 (no report for activity a per-core RESET discards). Test names carry the bin. *)
open Protoemu_model
open H
module E = T_engine

let nop = 0x2500
let park = 0x6500
let ldi_x n = 0x8000 lor n
let ldi_tr n = 0x9000 lor n
let ldi_osr n = 0x9800 lor n
let c0 s = core s 0
let pr = Printf.sprintf
let field = E.field
let contains = E.contains
let run1 = E.run1

let count_warn s sub = List.length (List.filter (fun (_, w) -> contains w sub) s.M.warnings)
let warns_in_order s = List.rev_map snd s.M.warnings

let eqn what got want = if got <> want then raise (Check (pr "%s: got %d reports, want %d" what got want))

let run () =
  (* ---- M01: ERR_CLR is write-1-to-clear (isa 2.15.5) ---- *)
  test "op.cfg011_err_clr_data_bit0" (fun () ->
      let s = setup () in
      let bad = { M.typ = 7; addr = 0; data = 0 } in
      ignore (step s ~op:bad); eqb "OP_REJ set" s.M.op_rej true;
      ignore (step s ~op:(wreg 3 0 0x0000)); eqb "data 0x0000 leaves OP_REJ" s.M.op_rej true;
      ignore (step s ~op:(wreg 3 0 0xFFFE)); eqb "data 0xFFFE leaves OP_REJ" s.M.op_rej true;
      ignore (step s ~op:(wreg 3 0 0x0001)); eqb "data 0x0001 clears" s.M.op_rej false;
      ignore (step s ~op:bad); ignore (step s ~op:(wreg 3 0 0xFFFF)); eqb "data 0xFFFF clears" s.M.op_rej false);

  (* ---- M02: DOUT undetermined after every chip reset up to the first refetch (isa 1.1) ---- *)
  test "export.run032_dout_x_after_chip_reset" (fun () ->
      let s, h = run1 [ ldi_x 1; park ] in
      goto s (h + 4);
      ignore (M.step s ~rst:true ());
      ok "DOUT X right after the chip reset" (List.assoc "core0.DOUT" (M.export s) = M.X);
      goto s 100; ok "DOUT X during the scrub" (List.assoc "core0.DOUT" (M.export s) = M.X);
      goto s 256;
      ignore (step s ~op:(wprog 0 0 (ldi_x 7)));
      let h2 = start_core s 0 in
      goto s (h2 + 1); ok "DOUT X in the refetch cycle" (List.assoc "core0.DOUT" (M.export s) = M.X);
      goto s (h2 + 2); ok "DOUT determined after the refetch" (List.assoc "core0.DOUT" (M.export s) = M.V (ldi_x 7));
      ok "core1 DOUT still X (never refetched)" (List.assoc "core1.DOUT" (M.export s) = M.X));

  (* ---- M03 / Q49 / Q50: per-word warnings and the JMP in a timeout slot (isa 5.10.6) ---- *)
  test "diag.diag019_every_inbc" (fun () ->
      (* LDI X 2; loop: INBC; DJNZ (twice); INBC; PARK: three executions of an INBC, three reports *)
      let s, h = run1 [ ldi_x 2; 0x4580; 0xC001 (* DJNZ 1 *); 0x4580; park ] in
      goto s (h + 20);
      eqn "INBC reports" (count_warn s "INBC") 3);
  test "diag.diag034_035_036_inverted_tick_edge_chg" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400) ] [ 0x6000 (* WAIT !TICK *); 0x6302 (* WAIT !EDGE vp0,HIGH *); 0x6401 (* WAIT !CHG vp0 *);
                        0x4000 (* WAIT TICK: not reported *); park ] in
      goto s (h + 12);
      eqn "inverted TICK" (count_warn s "WAIT on inverted TICK") 1;
      eqn "inverted EDGE" (count_warn s "WAIT on inverted EDGE") 1;
      eqn "inverted CHG" (count_warn s "WAIT on inverted CHG") 1);
  test "diag.diag037_wait_always_plain_only" (fun () ->
      let s, h = run1 [ 0x4500; 0x4510; ldi_tr 1; 0x4520; 0x4540; 0x4500; park ] in
      goto s (h + 12);
      eqn "WAIT ALWAYS without timeout or anchor" (count_warn s "WAIT ALWAYS without timeout or anchor") 2);
  test "diag.diag038_assert_always_not_fail" (fun () ->
      let s, h = run1 [ 0x45C1 (* ASSERT ALWAYS,#1 *); 0x65C3 (* FAIL #3 *); park ] in
      goto s (h + 8);
      eqn "ASSERT ALWAYS" (count_warn s "ASSERT ALWAYS") 1;
      eq "FAIL #3 still latched" s.M.latch.M.code 3);
  test "diag.diag039_jmp_in_timeout_slot_on_the_timeout_path" (fun () ->
      (* a plain NOP (a JMP, not in a slot): none; WAIT EVT0,TR times out -> slot NOP issues: report; POLL times
         out -> slot JMP: report; WAIT ALWAYS,TR met -> slot skipped, the JMP at n2 issues: none; POLL times
         out -> slot LDI (not a JMP): none *)
      let s, h = run1 [ ldi_tr 2; nop; 0x5820; nop; 0x5840; 0x0506 (* JMP 6 *); 0x4520; nop; nop; 0x5840; ldi_x 1; park ] in
      goto s (h + 20);
      eqn "JMP in a timeout slot" (count_warn s "JMP in a timeout slot") 2;
      ok "the report names J" (contains (List.find (fun w -> contains w "JMP in a timeout slot") (warns_in_order s)) "J = 1");
      eq "x" (c0 s).M.x 1);

  (* ---- M04 / Q48: toggle limit at run time (isa 5.10.6, 10.10) ---- *)
  let toggles prog = let s, h = run1 prog in goto s (h + 12); count_warn s "toggle" in
  test "diag.diag005_toggle_calibration" (fun () ->
      eqn "SETV v=1; SETV v=0" (toggles [ 0xC811; 0xC810; park ]) 1;
      eqn "SETV v=1; NOP; SETV v=0" (toggles [ 0xC811; nop; 0xC810; park ]) 0;
      eqn "same value twice" (toggles [ 0xC811; 0xC811; park ]) 0;
      eqn "OE latch SETD 1; SETD 0" (toggles [ 0xC911; 0xC910; park ]) 1;
      eqn "SETX writes both latches, then SETV other value" (toggles [ 0xCA11; 0xC810; park ]) 1;
      eqn "side-set of an OUTB, then SETV" (toggles [ 0xC431 (* OUTB vp1, side-set vp0 out 1 *); 0xC810; park ]) 1;
      eqn "different vpins" (toggles [ 0xC811; 0xC820; park ]) 0);

  (* ---- M05 / Q51: DIFF = 1 with VP_A = VP_B, once each time the condition is entered (isa 6.2.3) ---- *)
  test "diag.diag033_diff_vpa_eq_vpb_each_entry" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x13, 0x10) ] [ park ] in
      goto s (h + 20);
      eqn "first entry" (count_warn s "VP_A = VP_B") 1;
      ignore (step s ~op:(wcfg 0 0x13 0x14));
      goto s (h + 40);
      ignore (step s ~op:(wcfg 0 0x13 0x10));
      goto s (h + 60);
      eqn "entered twice" (count_warn s "VP_A = VP_B") 2);
  test "diag.diag012_config_report_each_entry" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x03) ] [ park ] in
      goto s (h + 20);
      ignore (step s ~op:(wcfg 0 0x08 0x01));
      goto s (h + 40);
      ignore (step s ~op:(wcfg 0 0x08 0x03));
      goto s (h + 60);
      eqn "generic TX_EN = RX_EN = 1 entered twice" (count_warn s "TX_EN = RX_EN = 1") 2);
  test "diag.diag030_packet_rx_en_0_each_entry" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x13, 0x34); (0x08, 0x01) ] [ park ] in
      goto s (h + 20);
      ignore (step s ~op:(wcfg 0 0x08 0x03));
      goto s (h + 40);
      ignore (step s ~op:(wcfg 0 0x08 0x01));
      goto s (h + 60);
      eqn "packet mode RX_EN = 0 entered twice" (count_warn s "RX_EN = 0") 2);

  (* ---- M07: TX_EN cleared during a generic CRC phase, once per suspension (isa 6.5.4) ---- *)
  test "diag.beg084_crc_phase_suspended_each_time" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x01); (0x0D, 15 lsl 6) ] [ 0xD20F; park ] in
      goto s (h + 10); ignore (step s ~op:(wcfg 0 0x08 0x00));
      goto s (h + 14); ignore (step s ~op:(wcfg 0 0x08 0x01));
      goto s (h + 18); ignore (step s ~op:(wcfg 0 0x08 0x00));
      goto s (h + 30);
      eq "still in the CRC phase" (field s "core0.TX_PH") 3;
      eqn "two suspensions" (count_warn s "CRC phase") 2);

  (* ---- M06 / Q52: RX_EN write judged by RX_PH in the cycle it takes effect (isa 6.2.3) ---- *)
  test "diag.diag020_rx_en_write_judged_in_effect_cycle" (fun () ->
      let states = E.U.packet_states (E.U.data 0xC3 [ 1; 2 ]) in
      let mk () =
        let s, h = run1 ~cfg:(E.pkt_cfg ~be_ctl:0x03 ()) [ park ] in
        let t0 = h + 40 in
        vfun := E.U.v_of_states ~t0 ~p:E.p_usb states;
        (s, E.U.end_cycle ~t0 ~p:E.p_usb states)
      in
      (* find the SYNC-detecting tick x (RX_PH HUNT -> PID) and the close cycle e (RX_PH -> HUNT) *)
      let s, fin = mk () in
      let x = ref (-1) and e = ref (-1) in
      while s.M.counter < fin + 20 do
        let c = s.M.counter in
        let before = field s "core0.RX_PH" in
        ignore (step s);
        let after = field s "core0.RX_PH" in
        if before = 0 && after = 1 && !x < 0 then x := c;
        if before <> 0 && after = 0 && !e < 0 then e := c
      done;
      ok "found x and e" (!x > 0 && !e > !x);
      (* a write in x changes RX_EN and takes effect with RX_PH = PID: reported *)
      let s, _ = mk () in
      goto s !x; ignore (step s ~op:(wcfg 0 0x08 0x01));
      eqn "write in the SYNC tick's cycle" (count_warn s "RX_EN written") 1;
      (* a write in the close cycle takes effect with RX_PH = HUNT: not reported *)
      let s, _ = mk () in
      goto s !e; ignore (step s ~op:(wcfg 0 0x08 0x01));
      eqn "write in the close cycle" (count_warn s "RX_EN written") 0;
      (* a BE_CTL write that leaves RX_EN unchanged: not reported *)
      let s, _ = mk () in
      goto s (!x + 3); ignore (step s ~op:(wcfg 0 0x08 0x07));
      eqn "write leaving RX_EN unchanged" (count_warn s "RX_EN written") 0);

  (* ---- Q46: an applied PKT_TX_START sets SYNC_Z <- 0 (isa 6.12.1, 6.13.3) ---- *)
  test "eng.pktx027_pkt_tx_start_clears_sync_z" (fun () ->
      let states = [ E.U.K; E.U.J; E.U.J; E.U.J; E.U.J ] in
      let prog = [ 0x5800 (* WAIT EVT0 *); 0xD184 (* CTL PKT_TX_START *); park ] in
      let mk () =
        let s, h = run1 ~cfg:(E.pkt_cfg ~be_ctl:0x03 ()) prog in
        vfun := E.U.v_of_states ~t0:(h + 40) ~p:E.p_usb states;
        s
      in
      let s = mk () in
      let x1 = ref (-1) and x2 = ref (-1) in
      while s.M.counter < 400 && !x2 < 0 do
        let c = s.M.counter in
        let o = step s in
        if !x1 < 0 && field s "core0.SYNC_Z" = 2 then x1 := c
        else if !x1 >= 0 && o.M.mons.(0).M.tick then x2 := c
      done;
      ok "partial SYNC count seen" (!x1 > 0 && !x2 > !x1 + 4);
      let s = mk () in
      goto s (!x1 + 1); ignore (step s ~op:(wevt ~set:1 ~clr:0));
      goto s (!x2 + 1);
      eq "TX_PH SYNC from s0" (field s "core0.TX_PH") 1;
      eq "RX_PH HUNT" (field s "core0.RX_PH") 0;
      eq "SYNC_Z cleared at s0" (field s "core0.SYNC_Z") 0);

  (* ---- Q53: the state export is X after a host error (isa 1.1) ---- *)
  test "hosterr.diag040_export_invalid_until_chip_reset" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x1000) ] [ 0xD207; park ] in
      goto s (h + 3);
      ignore (step s ~op:(wcfg 0 0x13 0x20));
      ok "stopped" (s.M.stopped <> None);
      let ex = M.export s in
      ok "every item X" (List.for_all (fun (_, f) -> f = M.X) ex);
      ok "PC is X too" (List.assoc "core0.PC" ex = M.X);
      ignore (step s ~op:(creset 0));
      ok "per-core reset ignored: still X" (List.for_all (fun (_, f) -> f = M.X) (M.export s));
      ignore (M.step s ~rst:true ());
      ok "determined after the chip reset" (List.assoc "core0.PC" (M.export s) = M.V 0));

  (* ---- Q55: INIT anchor lag k at every INIT issue (isa 8.11.3) ---- *)
  test "diag.diag018_init_k_report" (fun () ->
      let s, h = run1 [ 0xD304; 0x4510; 0xD304; 0x4510; nop; 0xD304; 0x4510; 0x8C00 (* LDI Y 0 *); park ] in
      goto s (h + 12);
      let ks = List.filter (fun w -> contains w "INIT anchor lag") (warns_in_order s) in
      eqn "three INIT issues" (List.length ks) 3;
      ok "first: no anchor (last phase event is the reset)" (contains (List.nth ks 0) "no anchor");
      ok "idiom WAIT ALWAYS,ANC; INIT gives k = 2" (contains (List.nth ks 1) "k = 2");
      ok "one instruction between gives k = 3" (contains (List.nth ks 2) "k = 3"));
  test "diag.diag018_init_k_after_restart" (fun () ->
      (* CFGW NCO_PER_L (an NCO restart) after the anchor: the last phase event is the restart *)
      let s, h = run1 [ 0x4510; 0xD002 (* CFGW X -> 0x02 *); 0xD304; park ] in
      goto s (h + 8);
      ok "no anchor after a restart" (List.exists (fun w -> contains w "INIT anchor lag" && contains w "no anchor") (warns_in_order s)));

  (* ---- isa 3.14.7: no report for activity that a per-core RESET discards ---- *)
  test "diag.reset_cycle_activity_not_reported" (fun () ->
      let s, h = run1 [ nop; 0x4580 (* INBC *); park ] in
      goto s (h + 3);
      ignore (step s ~op:(creset 0));   (* the INBC issues in h+3 *)
      goto s (h + 10);
      eqn "INBC of the reset cycle" (count_warn s "INBC") 0;
      let s, h = run1 [ nop; 0x4580; park ] in
      goto s (h + 10);
      eqn "control: reported without the reset" (count_warn s "INBC") 1);

  (* ---- M08: PARAM and PARAM2 read back the build constants (isa 1.10, A.9) ---- *)
  test "build.cfg037_038_param_readback" (fun () ->
      let s = fresh () in
      eq "PARAM default" (field s "PARAM") 0x3988;
      eq "PARAM2 default" (field s "PARAM2") 0x29;
      let b = { M.default_build with fifo_depth = 6; init_rtl = false; follow_rtl = false; shd_present = 0;
                                     latch_present = false; rec_depth_log2 = 8 } in
      let s = fresh ~build:b () in
      eq "PARAM step 4/5 build" (field s "PARAM") 0x2086;
      eq "PARAM2 256x16 record macro" (field s "PARAM2") 0x28;
      let s = fresh ~build:{ M.default_build with shd_present = 7 } () in
      eq "PARAM SHD_PRESENT 0b111" (field s "PARAM") 0x3F88);

  (* ---- M10: LATCH_PRESENT = 0 only with SHD_PRESENT = 0b000 (isa 1.10) ---- *)
  test "build.cfg033_latch_absent_requires_shd0" (fun () ->
      (match M.create ~build:{ M.default_build with latch_present = false } () with
       | _ -> raise (Check "LATCH_PRESENT = 0 with SHD_PRESENT = 0b001 must be refused")
       | exception Invalid_argument _ -> ());
      let s = fresh ~build:{ M.default_build with latch_present = false; shd_present = 0 } () in
      goto s 260; eqb "the step-5 build runs" (M.busy s) false);

  (* ---- review point (i): isa 6.2.2, OUTB to VP_B in pair mode with VP_A = VP_B and TX_EN = 0 ---- *)
  test "diag.outb_vp_b_pair_vpa_eq_vpb_tx_en_0" (fun () ->
      let s, h = run1 ~cfg:[ (0x13, 0x10); (0x08, 0x00) ] [ ldi_osr 1; 0xC400; park ] in
      goto s (h + 6);
      eq "direct write" ((c0 s).M.out land 1) 1;
      ok "reported" (E.warned s "OUTB to VP_B");
      let s, h = run1 ~cfg:[ (0x13, 0x10); (0x08, 0x01); (0x02, 0x400) ] [ ldi_osr 1; 0xC400; park ] in
      goto s (h + 6);
      ok "TX_EN = 1: the engine takes it, not reported" (not (E.warned s "OUTB to VP_B")));

  (* ---- review point (ii): isa 5.10.6 / 4.18, OUTCRC width differs, PKT_MODE = 1 ---- *)
  test "diag.outcrc_width_reported_in_packet_mode" (fun () ->
      let s, h = run1 ~cfg:[ (0x13, 0x34); (0x08, 0x03); (0x02, 0x400) ] [ 0xD20F; park ] in
      goto s (h + 8);
      ok "width reported" (E.warned s "OUTCRC width 16 differs");
      ok "discard reported" (E.warned s "OUTCRC with PKT_MODE = 1"));

  (* ---- interface: VCD names of the synchronized inputs ---- *)
  test "vcd.input_names_v_and_m" (fun () ->
      let s = fresh () in
      let names inputs =
        let vcd = Vcd.create ~inputs () in
        Vcd.sample vcd ~v:0 (step s);
        Vcd.contents vcd
      in
      let tv = names `V and tm = names `M in
      ok "v_ui_in_0" (contains tv " v_ui_in_0 $end"); ok "v_uio_in_7" (contains tv " v_uio_in_7 $end");
      ok "no pad name for an input" (not (contains tv " ui_in_0 $end"));
      ok "m_ui_in_4" (contains tm " m_ui_in_4 $end"); ok "m_uio_in_0" (contains tm " m_uio_in_0 $end");
      ok "outputs keep the pad names" (contains tv " uo_out_0 $end" && contains tv " uio_oe_7 $end"))
