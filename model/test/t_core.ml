(* Core state machine and instruction-class tests, cycle-exact from isa chapters 2-4 and 7.
   Cycle names: h = the START OP cycle; h+1 = refetch; h+2 = first issue (isa 3.14.2). *)
open Protoemu_model
open H

let nop = 0x2500
let park = 0x6500
let ldi_x n = 0x8000 lor n
let ldi_y n = 0x8800 lor n
let ldi_tr n = 0x9000 lor n
let ldi_osr n = 0x9800 lor n
let jmp t = 0x0500 lor t
let c0 s = core s 0

let pcs s h l =
  List.iter (fun (k, p) -> goto s (h + k); eq (Printf.sprintf "core0.pc at h+%d" k) (c0 s).M.pc p) l

let run1 ?ops ?(cfg = []) prog =
  let s = setup ~progs:[ (0, prog) ] ~ops:(List.map (fun (a, d) -> wcfg 0 a d) cfg @ (match ops with None -> [] | Some o -> o)) () in
  let h = start_core s 0 in
  (s, h)

let expect_not_modelled what f =
  match f () with
  | () -> raise (Check (what ^ ": expected Not_modelled"))
  | exception Model.Not_modelled _ -> ()

let run () =
  (* ---- reset, scrub, run control ---- *)
  test "run.reset_release_counter0" (fun () ->
      let s = fresh () in
      eq "counter in R" s.M.counter 0;
      ok "busy in R" (Model.busy s);
      eqs "core0 run" (ru (c0 s).M.run) "HALTED");
  test "run.scrub_zeroes_memory_in_order" (fun () ->
      let s = setup ~progs:[ (0, [ 0x1234; 0x5678 ]) ] () in
      ignore (M.step s ~rst:true ());
      eq "counter R" s.M.counter 0;
      ignore (step s);  (* cycle R writes address 0 *)
      eq "mem[0] after R" s.M.mem.(0).(0) 0;
      eq "mem[1] after R" s.M.mem.(0).(1) 0x5678;
      goto s 256;
      ok "busy cleared at R+256" (not (Model.busy s));
      eq "mem[1]" s.M.mem.(0).(1) 0);
  test "run.op_gate_during_scrub" (fun () ->
      let s = fresh () in
      goto s 10;
      ignore (step s ~op:{ M.typ = 7; addr = 0; data = 0 });
      ignore (step s ~op:(start 0));
      goto s 20;
      eqb "op_rej" s.M.op_rej false;
      eqs "core0 still halted" (ru (c0 s).M.run) "HALTED");
  test "run.start_on_scrubbed_memory_traps" (fun () ->
      let s = fresh () in
      goto s 256;
      ignore (step s ~op:(start 0));  (* R+256 *)
      goto s 257; eqs "refetch" (ru (c0 s).M.run) "FETCH";
      goto s 259;
      eqs "halted after trap" (ru (c0 s).M.run) "HALTED";
      eqb "ILL" (c0 s).M.ill true;
      eq "pc" (c0 s).M.pc 0);
  test "run.start_timing" (fun () ->
      let s, h = run1 [ nop; nop; nop ] in
      goto s (h + 1); eqs "h+1 run" (ru (c0 s).M.run) "FETCH"; eqb "RAN" (c0 s).M.ran true;
      eq "h+1 pc" (c0 s).M.pc 0;
      goto s (h + 2); eqs "h+2 run" (ru (c0 s).M.run) "RUN"; eq "h+2 pc" (c0 s).M.pc 0;
      goto s (h + 3); eq "h+3 pc" (c0 s).M.pc 1);
  test "run.start_rejected_when_running" (fun () ->
      let s, h = run1 [ park ] in
      goto s (h + 3);
      ignore (step s ~op:(start 0));
      eqb "op_rej" s.M.op_rej true);
  test "run.step_one_instruction" (fun () ->
      let s = setup ~progs:[ (0, [ ldi_x 1; ldi_y 2 ]) ] () in
      let h = s.M.counter in
      ignore (step s ~op:(stepop 0));
      goto s (h + 1); eqb "STEP h+1" (c0 s).M.step true; eqs "FETCH" (ru (c0 s).M.run) "FETCH";
      goto s (h + 2); eqb "STEP h+2" (c0 s).M.step true;
      goto s (h + 3); eqs "halted h+3" (ru (c0 s).M.run) "HALTED"; eqb "STEP h+3" (c0 s).M.step false;
      eq "pc" (c0 s).M.pc 1; eq "x" (c0 s).M.x 1; eq "y" (c0 s).M.y 0);
  test "run.stop_in_stall_abandons" (fun () ->
      let s, h = run1 [ 0xC620 (* PULL X *); ldi_y 1 ] in
      goto s (h + 5);
      ignore (step s ~op:(stop 0));
      eqs "halted" (ru (c0 s).M.run) "HALTED"; eq "pc stays" (c0 s).M.pc 0;
      ignore (step s ~op:(push 0 0x4321));
      let h2 = start_core s 0 in
      goto s (h2 + 3); eq "x after resume" (c0 s).M.x 0x4321;
      goto s (h2 + 4); eq "y" (c0 s).M.y 1);
  test "run.stop_in_retire_commits" (fun () ->
      let s, h = run1 [ ldi_x 7; ldi_y 8; ldi_x 9 ] in
      goto s (h + 3);
      ignore (step s ~op:(stop 0));  (* LDI Y retires in h+3 *)
      eq "y committed" (c0 s).M.y 8; eq "pc = successor" (c0 s).M.pc 2;
      eqs "halted" (ru (c0 s).M.run) "HALTED");
  test "run.per_core_reset_keeps_config_and_ran" (fun () ->
      let s, h = run1 ~cfg:[ (0x00, 0x0123) ] [ ldi_x 5; ldi_y 6; park ] in
      goto s (h + 6);
      ignore (step s ~op:(creset 0));
      let c = c0 s in
      eqs "halted" (ru c.M.run) "HALTED"; eq "x" c.M.x 0; eq "y" c.M.y 0; eq "pc" c.M.pc 0;
      eq "SHIFT_CTL kept" c.M.cfg.(0) 0x0123; eqb "RAN kept" c.M.ran true;
      ok "DOUT held in a stall cycle (PARK)" (c.M.dout = Some park));
  test "run.per_core_reset_in_retire_cycle_discards_and_fetches" (fun () ->
      let s, h = run1 [ ldi_x 5; ldi_y 6; ldi_x 0x77 ] in
      goto s (h + 3);
      ignore (step s ~op:(creset 0));  (* LDI Y retires in h+3: discarded *)
      eq "y discarded" (c0 s).M.y 0;
      ok "DOUT = mem[NA] (row 371 (a))" ((c0 s).M.dout = Some (ldi_x 0x77)));
  test "run.wreg_pc_only_halted" (fun () ->
      let s = setup ~progs:[ (0, [ nop; nop; nop; ldi_x 3 ]) ] () in
      ignore (step s ~op:(wreg 0 3 0x0003));
      eq "pc written" (c0 s).M.pc 3;
      let h = start_core s 0 in
      goto s (h + 3); eq "x" (c0 s).M.x 3;
      ignore (step s ~op:(wreg 0 3 0));
      eqb "op_rej (running)" s.M.op_rej true);
  test "run.chip_reset_mid_run" (fun () ->
      let s, h = run1 [ ldi_x 5; park ] in
      goto s (h + 4);
      eq "x before the reset" (c0 s).M.x 5;
      ignore (M.step s ~rst:true ());
      eq "counter" s.M.counter 0; eqs "halted" (ru (c0 s).M.run) "HALTED"; eq "x" (c0 s).M.x 0;
      eqb "ran cleared" (c0 s).M.ran false);

  (* ---- JMP, DJNZ, LDI, ALU ---- *)
  test "cls.jmp_taken_and_not" (fun () ->
      let s, h = run1 [ ldi_x 3; jmp 5; nop; nop; nop; ldi_y 7; 0x2502 (* JMP !ALWAYS,2 *); ldi_x 9 ] in
      pcs s h [ (2, 0); (3, 1); (4, 5); (5, 6) ];
      eq "y" (c0 s).M.y 7; eq "x" (c0 s).M.x 3;
      pcs s h [ (6, 7) ];
      goto s (h + 7); eq "x after not-taken" (c0 s).M.x 9);
  test "cls.djnz_loop" (fun () ->
      let s, h = run1 [ ldi_x 3; 0xC001 (* DJNZ X,1 *); ldi_y 1 ] in
      pcs s h [ (3, 1); (4, 1); (5, 1); (6, 2) ];
      goto s (h + 6); eq "x" (c0 s).M.x 0;
      goto s (h + 7); eq "y" (c0 s).M.y 1);
  test "cls.djnz_x0_wraps_taken" (fun () ->
      let s, h = run1 [ 0xC005; nop; nop; nop; nop; park ] in
      pcs s h [ (3, 5) ];
      eq "x" (c0 s).M.x 0xFFFF);
  test "cls.ldi_all_destinations" (fun () ->
      let s, h = run1 [ ldi_x 0x7FF; ldi_y 0; ldi_tr 125; ldi_osr 0x1FE ] in
      goto s (h + 6);
      let c = c0 s in
      eq "x" c.M.x 0x7FF; eq "y" c.M.y 0; eq "tr" c.M.tr 125; eq "osr" c.M.osr 0x1FE;
      eq "osr_cnt = THR 16" c.M.osr_cnt 16);
  test "cls.alu_ops_and_wrap" (fun () ->
      let s, h =
        run1 [ ldi_x 0x7FF; 0xB380 (* AND X,#-128 *); 0xBBFF (* NOT X *); 0xA1FF (* ADD X,#511 *);
               ldi_y 0; 0xAC01 (* SUB Y,#1 *); 0xBC69 (* XOR Y,#0x069 *) ] in
      goto s (h + 9);
      eq "x" (c0 s).M.x 0xFA7E; eq "y" (c0 s).M.y 0xFF96);

  (* ---- worked example isa 3.3.7 ---- *)
  test "cls.worked_example_3_3_7" (fun () ->
      let s, h = run1 [ ldi_x 3; jmp 4; nop; nop; 0xC600 (* PULL OSR *); 0xC400 (* OUTB vp0 *); park ] in
      let c = h + 2 in
      pcs s h [ (2, 0); (3, 1); (4, 4); (5, 4) ];
      goto s (c + 3);
      ignore (step s ~op:(push 0 0x0001));
      goto s (c + 4); eq "pc c+4" (c0 s).M.pc 4; eq "tx count c+4" (List.length (c0 s).M.txf) 1;
      goto s (c + 5); eq "pc c+5" (c0 s).M.pc 5; eq "osr" (c0 s).M.osr 1; eq "osr_cnt" (c0 s).M.osr_cnt 16;
      eq "out before" (c0 s).M.out 0;
      goto s (c + 6); eq "vp0 out at c+6" ((c0 s).M.out land 1) 1; eq "osr_cnt" (c0 s).M.osr_cnt 15);

  (* ---- WAIT ---- *)
  test "wait.m00_met_at_issue_1_cycle" (fun () ->
      let s, h = run1 [ 0x4500; ldi_x 1 ] in
      pcs s h [ (3, 1) ]);
  test "wait.m00_pin_stall" (fun () ->
      let s, h = run1 [ 0x4900 (* WAIT P0 *); ldi_x 1 ] in
      vfun := (fun n -> if n >= h + 5 then 1 else 0);
      pcs s h [ (4, 0); (5, 0); (6, 1) ];
      goto s (h + 7); eq "x" (c0 s).M.x 1);
  test "wait.park_until_stop" (fun () ->
      let s, h = run1 [ park; ldi_x 1 ] in
      goto s (h + 50); eq "pc" (c0 s).M.pc 0; eqs "still running" (ru (c0 s).M.run) "RUN";
      ignore (step s ~op:(stop 0)); eqs "halted" (ru (c0 s).M.run) "HALTED");
  test "wait.m01_timeout_worked_example_3_5_3" (fun () ->
      let s, h = run1 [ ldi_tr 3; 0x6520 (* DELAY *); jmp 7; nop; nop; nop; nop; ldi_x 1 ] in
      let e = h + 3 in
      pcs s h [ (3, 1); (4, 1); (5, 1) ];
      eqb "TOUT before expiry" (c0 s).M.tout false;
      pcs s h [ (6, 2) ];
      eqb "TOUT from e+3" (c0 s).M.tout true; eq "e+3 = h+6" (e + 3) (h + 6);
      pcs s h [ (7, 7) ];
      goto s (e + 5); eq "x" (c0 s).M.x 1);
  test "wait.m01_met_skips_slot" (fun () ->
      let s, h = run1 [ ldi_tr 3; 0x4920 (* WAIT P0,TR *); jmp 7; ldi_y 2 ] in
      vfun := (fun n -> if n >= h + 4 then 1 else 0);
      pcs s h [ (3, 1); (4, 1); (5, 3) ];
      eqb "TOUT" (c0 s).M.tout false;
      goto s (h + 6); eq "y" (c0 s).M.y 2);
  test "wait.poll_unmet_and_met" (fun () ->
      let s, h = run1 [ 0x4140 (* WAIT TXNE,POLL *); jmp 7; ldi_x 1 ] in
      pcs s h [ (3, 1); (4, 7) ];
      eqb "TOUT unmet" (c0 s).M.tout true;
      let s, h = run1 ~ops:[ push 0 0x1111 ] [ 0x4140; jmp 7; ldi_x 1 ] in
      pcs s h [ (3, 2) ];
      eqb "TOUT met" (c0 s).M.tout false);
  test "wait.tr0_is_poll" (fun () ->
      let s, h = run1 [ 0x6520; ldi_x 1; ldi_y 1 ] in
      pcs s h [ (3, 1) ];
      eqb "TOUT" (c0 s).M.tout true; eq "T untouched" (c0 s).M.t 0);
  test "wait.clock_units_kT2" (fun () ->
      let s, h = run1 ~cfg:[ (0x01, 2) ] [ ldi_tr 2; 0x6520; nop; ldi_x 1 ] in
      pcs s h [ (10, 1); (11, 2) ]);
  test "wait.tick_units" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x0400); (0x01, 0x10) ] [ ldi_tr 2; 0x6520; nop; ldi_x 1 ] in
      pcs s h [ (8, 1); (9, 1); (10, 2) ];
      eqb "TOUT" (c0 s).M.tout true);
  test "wait.edge_rise_and_chg" (fun () ->
      let s, h = run1 [ 0x4302 (* WAIT EDGE vp0,RISE *); 0x4401 (* WAIT CHG vp0 *); ldi_x 1 ] in
      vfun := (fun n -> if n >= h + 5 && n < h + 9 then 1 else 0);
      pcs s h [ (5, 0); (6, 1); (9, 1); (10, 2) ]);
  test "wait.edge_before_issue_not_remembered" (fun () ->
      let s, h = run1 [ nop; nop; nop; 0x4302; ldi_x 1 ] in
      vfun := (fun n -> if n >= h + 3 then 1 else 0);
      pcs s h [ (5, 3); (20, 3) ]);

  (* ---- sticky tick, NCO ---- *)
  test "tick.wait_tick_outb_loop_3_8_3" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x0400) ]
          [ ldi_osr 5; ldi_x 2; 0x4000 (* WAIT TICK *); 0xC400 (* OUTB vp0 *); 0xC002 (* DJNZ X,2 *); park ] in
      pcs s h [ (4, 2); (5, 2) ];
      eqb "TICKP h+5" (c0 s).M.tickp true;
      pcs s h [ (6, 3) ];
      eqb "TICKP h+6" (c0 s).M.tickp false;
      pcs s h [ (7, 4) ];
      eq "vp0 after first OUTB" ((c0 s).M.out land 1) 1;
      pcs s h [ (8, 2); (9, 2); (10, 3) ];
      goto s (h + 11); eq "vp0 after second OUTB" ((c0 s).M.out land 1) 0;
      pcs s h [ (12, 5) ]);
  test "tick.outb_then_wait_case_B" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x0400) ] [ nop; nop; 0xC400; 0x4000; ldi_x 1 ] in
      pcs s h [ (4, 2); (5, 3); (6, 4) ]);
  test "tick.outb_then_wait_case_C" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x0400) ] [ nop; nop; nop; 0xC400; 0x4000; ldi_x 1 ] in
      pcs s h [ (5, 3); (6, 4); (8, 4); (9, 4); (10, 5) ]);
  test "tick.anchor_H0_tick_at_d_plus_1" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x0400) ] [ 0x4510; 0x4000; ldi_x 1 ] in
      goto s (h + 3); eqb "TICKP cleared by anchor" (c0 s).M.tickp false;
      pcs s h [ (3, 1); (4, 1); (5, 2) ]);
  test "tick.anchor_H3_tick_at_d_plus_3" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x0400); (0x04, 0x0300) ] [ 0x4510; 0x4000; ldi_x 1 ] in
      pcs s h [ (5, 1); (6, 1); (7, 2) ]);
  test "tick.restart_by_cfgw" (fun () ->
      let s, h = run1 [ 0x8400 (* LDI X,#0x400 *); 0xD002 (* CFGW NCO_PER_L,X *); 0x4000; ldi_y 1 ] in
      goto s (h + 4); eqb "TICKP after restart" (c0 s).M.tickp false;
      pcs s h [ (7, 2); (8, 2); (9, 3) ]);
  test "tick.halt_freezes_nco" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x0400) ] [ park ] in
      goto s (h + 3);
      ignore (step s ~op:(stop 0));
      let acc = (c0 s).M.acc in
      eq "ACC after 3 running cycles (h+1..h+3)" acc 768;
      idle s 20;
      eq "acc frozen" (c0 s).M.acc acc);

  (* ---- ISR / OSR / FIFOs ---- *)
  test "shift.inb_autopush_thr2" (fun () ->
      vfun := (fun _ -> 1);
      let s, h = run1 ~cfg:[ (0x00, 0x0820) ] [ 0xC500; 0xC500; park ] in
      vfun := (fun _ -> 1);
      goto s (h + 4);
      let c = c0 s in
      ok "rx fifo = [3]" (c.M.rxf = [ 3 ]); eq "isr" c.M.isr 0; eq "isr_cnt" c.M.isr_cnt 0; eqb "BITC" c.M.bitc true);
  test "shift.autopush_full_stalls_until_pop" (fun () ->
      let pushes = List.init 8 (fun _ -> 0xC6A0) in
      let s, h = run1 ~cfg:[ (0x00, 0x0820) ] (pushes @ [ 0xC500; 0xC500; ldi_y 1 ]) in
      vfun := (fun _ -> 1);
      pcs s h [ (11, 9); (14, 9) ];
      ignore (step s ~op:(pop 0));  (* pop in h+14 *)
      pcs s h [ (15, 9); (16, 10) ];
      eq "rx count" (List.length (c0 s).M.rxf) 8);
  test "shift.autopush_nostall_drop" (fun () ->
      let pushes = List.init 8 (fun _ -> 0xC6A0) in
      let s, h = run1 ~cfg:[ (0x00, 0x1820) ] (pushes @ [ 0xC500; 0xC500; ldi_y 1 ]) in
      vfun := (fun _ -> 1);
      pcs s h [ (12, 10) ];
      let c = c0 s in
      eqb "OVERRUN" c.M.overrun true; eq "isr_cnt" c.M.isr_cnt 0; eqb "BITC" c.M.bitc true;
      eq "rx count" (List.length c.M.rxf) 8);
  test "shift.pull_push_registers" (fun () ->
      let s, h = run1 ~ops:[ push 0 0x1234; push 0 0xABCD ] [ 0xC620; 0xC660; 0xC6A0; 0xC6C0; park ] in
      goto s (h + 7);
      let c = c0 s in
      eq "x" c.M.x 0x1234; eq "tr" c.M.tr 0xABCD; ok "rx = [0x1234; 0]" (c.M.rxf = [ 0x1234; 0 ]));
  test "shift.push_isr_zext_thr" (fun () ->
      let s, h = run1 ~cfg:[ (0x00, 0x0040) ] [ ldi_x 0x7F5; 0xCF10 (* MOV ISR,X *); 0xC680; park ] in
      goto s (h + 5);
      ok "rx = [5]" ((c0 s).M.rxf = [ 5 ]); eq "isr" (c0 s).M.isr 0);
  test "shift.outb_msb_first_thr9" (fun () ->
      let s, h = run1 ~cfg:[ (0x00, 0x0109) ] [ ldi_osr 0x0FE; 0xC400; 0xC400; park ] in
      goto s (h + 4); eq "first bit" ((c0 s).M.out land 1) 0;
      goto s (h + 5); eq "second bit" ((c0 s).M.out land 1) 1; eq "osr_cnt" (c0 s).M.osr_cnt 7);
  test "shift.autopull" (fun () ->
      let s, h = run1 ~cfg:[ (0x00, 0x0400) ] ~ops:[ push 0 0x0002 ] [ 0xC400; 0xC400; park ] in
      goto s (h + 3); eq "first bit" ((c0 s).M.out land 1) 0; eq "osr_cnt" (c0 s).M.osr_cnt 15;
      eq "tx empty" (List.length (c0 s).M.txf) 0;
      goto s (h + 4); eq "second bit" ((c0 s).M.out land 1) 1);
  test "shift.autopull_stall_until_push" (fun () ->
      let s, h = run1 ~cfg:[ (0x00, 0x0400) ] [ 0xC400; ldi_x 1 ] in
      pcs s h [ (5, 0) ];
      ignore (step s ~op:(push 0 1));
      pcs s h [ (6, 0); (7, 1) ]);
  test "shift.nostall_underrun_tx_idle" (fun () ->
      let s, h = run1 ~cfg:[ (0x00, 0x3400) ] [ 0xC400; park ] in
      goto s (h + 3);
      eqb "UNDERRUN" (c0 s).M.underrun true; eq "TX_IDLE on vp0" ((c0 s).M.out land 1) 1);
  test "shift.ext_and_mov" (fun () ->
      let s, h = run1 [ 0x87BC; 0xCF10; 0xCE13 (* EXT Y,4 *); 0xCF18 (* MOV OSR,X *); 0xCF04 (* MOV X,TR *) ] in
      goto s (h + 7);
      let c = c0 s in
      eq "y" c.M.y 0xC; eq "isr" c.M.isr 0x7BC; eq "isr_cnt" c.M.isr_cnt 0; eq "osr" c.M.osr 0x7BC;
      eq "osr_cnt" c.M.osr_cnt 16; eq "x" c.M.x 0);
  test "fifo.host_push_full_with_same_cycle_pull" (fun () ->
      let s, h = run1 ~ops:(List.init 8 (fun i -> push 0 i)) [ 0xC620; park ] in
      goto s (h + 2);
      ignore (step s ~op:(push 0 0x99));
      eqb "op_rej" s.M.op_rej true; eq "tx count" (List.length (c0 s).M.txf) 7; eq "x" (c0 s).M.x 0);

  (* ---- events ---- *)
  test "evt.set_clear_firmware" (fun () ->
      let s, h = run1 [ 0xCC05; 0xCD01; park ] in
      goto s (h + 3); eq "evt" s.M.evt 5;
      goto s (h + 4); eq "evt" s.M.evt 4);
  test "evt.set_beats_clear_two_cores" (fun () ->
      let s = setup ~progs:[ (0, [ nop; 0xCC01; park ]); (1, [ 0xCD01; park ]) ] () in
      let h = start_core s 0 in
      ignore (step s ~op:(start 1));
      goto s (h + 4); eq "evt" s.M.evt 1);
  test "evt.evtw_released_by_host" (fun () ->
      let s, h = run1 [ 0xC702; ldi_x 1 ] in
      goto s (h + 5);
      ignore (step s ~op:(wevt ~set:2 ~clr:0));
      pcs s h [ (6, 0); (7, 1) ]);

  (* ---- divergence latch: ASSERT and traps ---- *)
  test "lat.fail_latches_fw_entry" (fun () ->
      let s, h = run1 [ 0x45C0; 0x65C5; nop; nop ] in
      goto s (h + 4);
      let l = s.M.latch in
      eq "kind FW" l.M.kind 3; eq "core" l.M.lcore 0; eq "pc" l.M.lpc 1; eq "code" l.M.code 5;
      eq "cycle" l.M.lcycle (h + 3); eq "counter" s.M.divcnt 1; ok "ATTN" (Model.attn s);
      ok "TRIG h+4" (Model.trig s);
      goto s (h + 5); ok "TRIG h+5" (Model.trig s);
      goto s (h + 6); ok "TRIG low h+6" (not (Model.trig s)));
  test "lat.halt_on_div_assert" (fun () ->
      let s, h = run1 ~cfg:[ (0x15, 1) ] [ 0x65C1; ldi_x 1 ] in
      goto s (h + 3);
      eqs "halted" (ru (c0 s).M.run) "HALTED"; eq "pc = n1" (c0 s).M.pc 1; eq "x" (c0 s).M.x 0);
  test "lat.second_fail_counted_not_latched" (fun () ->
      let s, h = run1 [ 0x65C1; 0x65C2; park ] in
      goto s (h + 5);
      eq "code" s.M.latch.M.code 1; eq "counter" s.M.divcnt 2);
  test "lat.clear_op" (fun () ->
      let s, h = run1 [ 0x65C1; park ] in
      goto s (h + 5);
      eq "latched before the clear" s.M.latch.M.kind 3;
      ignore (step s ~op:clear_latch);
      eq "kind" s.M.latch.M.kind 0; eq "counter" s.M.divcnt 0; ok "ATTN low" (not (Model.attn s)));
  test "trap.illegal_word" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x0400) ] [ nop; 0x0000; ldi_x 1 ] in
      goto s (h + 4);
      let c = c0 s in
      eqs "halted" (ru c.M.run) "HALTED"; eq "pc" c.M.pc 1; eqb "ILL" c.M.ill true;
      eq "latch code" s.M.latch.M.code 0x40; eq "latch kind" s.M.latch.M.kind 3; eq "counter" s.M.divcnt 1;
      ok "DOUT = mem[n1] (row 366, TICKP 0 so selT 0)" (c.M.dout = Some (ldi_x 1));
      eq "x unchanged" c.M.x 0);
  test "trap.selT_loads_target" (fun () ->
      (* default NCO_PER: a tick every running cycle, so TICKP = 1 and the illegal JMP c=0 selects its target *)
      let s, h = run1 [ nop; 0x0005; nop; nop; nop; ldi_y 3 ] in
      goto s (h + 4);
      ok "DOUT = mem[5]" ((c0 s).M.dout = Some (ldi_y 3)); eq "pc" (c0 s).M.pc 1);
  test "trap.resume_traps_again" (fun () ->
      let s, h = run1 [ 0xFFFF ] in
      goto s (h + 3);
      let h2 = start_core s 0 in
      goto s (h2 + 3);
      eqs "halted" (ru (c0 s).M.run) "HALTED"; eq "counter" s.M.divcnt 2);
  test "trap.with_stop_same_cycle" (fun () ->
      let s, h = run1 [ 0xFFFF ] in
      goto s (h + 2);
      ignore (step s ~op:(stop 0));
      eqb "ILL" (c0 s).M.ill true; eq "latch" s.M.latch.M.code 0x40);

  (* ---- SET, CFGW, CTL, MOV ---- *)
  test "cls.set_kinds" (fun () ->
      let s, h = run1 [ 0xC833 (* SETV vp0=1,vp1=1 *); 0xC922 (* SETD vp1=1 *); 0xCA44 (* SETX vp2=1 *);
                        0xC910 (* SETD vp0=0 *); park ] in
      goto s (h + 3); eq "out after SETV" (c0 s).M.out 3; eq "oe" (c0 s).M.oe 0;
      goto s (h + 4); eq "oe after SETD" (c0 s).M.oe 2; eq "out unchanged by SETD" (c0 s).M.out 3;
      goto s (h + 5); eq "out after SETX" (c0 s).M.out 7; eq "oe after SETX" (c0 s).M.oe 6;
      goto s (h + 6); eq "oe after SETD vp0=0" (c0 s).M.oe 6);
  test "cls.cfgw_writes_next_cycle" (fun () ->
      let s, h = run1 [ ldi_x 0x0123; 0xD000 (* CFGW SHIFT_CTL,X *); park ] in
      goto s (h + 3); eq "before" (c0 s).M.cfg.(0) 0;
      goto s (h + 4); eq "after" (c0 s).M.cfg.(0) 0x0123);
  test "cls.cfgw_not_fw_traps" (fun () ->
      let s, h = run1 [ 0xD007 ] in
      goto s (h + 3); eqb "ILL" (c0 s).M.ill true);
  test "cls.ctl_bank0_clears" (fun () ->
      let s, h = run1 [ ldi_x 5; 0xCF10; 0xD104 (* CLR_ISR *); ldi_osr 3; 0xD108 (* CLR_OSR *); park ] in
      goto s (h + 4); eq "isr before CLR_ISR" (c0 s).M.isr 5;
      goto s (h + 5); eq "isr" (c0 s).M.isr 0;
      goto s (h + 6); eq "osr before CLR_OSR" (c0 s).M.osr 3;
      goto s (h + 7); eq "osr" (c0 s).M.osr 0; eq "osr_cnt" (c0 s).M.osr_cnt 0);
  (* part 2b1: the two stub tests of part 2a are replaced; bank-1 and OUTCRC requests are applied at ticks *)
  test "engine.ctl_bank1_applied_at_tick" (fun () ->
      let s, h = run1 [ 0xD181 (* CTL CRC_INIT *); nop; nop ] in
      goto s (h + 5); ok "request consumed at the tick of h+3" (not (c0 s).M.rq_crc_init));
  test "engine.outcrc_latched_at_tick" (fun () ->
      let s, h = run1 [ 0xD207; nop; nop ] in
      goto s (h + 5); ok "request latched at the tick of h+3" ((c0 s).M.rq_outcrc = None));

  (* ---- INIT ---- *)
  test "init.drive_is_noop" (fun () ->
      let s, h = run1 [ 0xD304; ldi_x 5 ] in
      goto s (h + 4); eq "x" (c0 s).M.x 5);
  test "init.shadow_hold_until_edge" (fun () ->
      let s, h = run1 ~ops:[ mode_shadow 0 ] [ 0xD304 (* INIT vp0,HIGH *); ldi_x 5; park ] in
      vfun := (fun n -> if n >= h + 6 then 1 else 0);
      goto s (h + 3); ok "INIT_HOLD" (c0 s).M.ih.M.active;
      goto s (h + 7); eq "pc" (c0 s).M.pc 1; eq "x not yet" (c0 s).M.x 0;
      goto s (h + 8); eq "x" (c0 s).M.x 5);
  test "init.tr_timeout" (fun () ->
      let s, h = run1 ~ops:[ mode_shadow 0 ] [ ldi_tr 3; 0xD30C (* INIT vp0,HIGH,TR *); ldi_x 5; park ] in
      goto s (h + 4); eq "T(c+1) = TR" (c0 s).M.t 3;
      goto s (h + 7); eqb "TOUT" (c0 s).M.tout true; eq "x" (c0 s).M.x 0;
      goto s (h + 8); eq "x" (c0 s).M.x 5);
  test "init.anchor_offset_H_minus_3" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x0400); (0x04, 0x0400) ] ~ops:[ mode_shadow 0 ]
          [ 0xD304; 0x4000 (* WAIT TICK *); ldi_x 1 ] in
      let d = h + 6 in
      vfun := (fun n -> if n >= d then 1 else 0);
      goto s (d + 1); eqb "TICKP cleared" (c0 s).M.tickp false;
      pcs s h [ (7, 1); (8, 1); (9, 2) ]);

  (* ---- wrap ---- *)
  test "wrap.loop" (fun () ->
      let s, h = run1 ~cfg:[ (0x10, 0x0301) ] [ ldi_x 0; 0xA001; nop; nop; ldi_y 1 ] in
      pcs s h [ (3, 1); (4, 2); (5, 3); (6, 1); (7, 2) ];
      eq "x" (c0 s).M.x 2);
  test "wrap.poll_at_we_minus_1_skips_to_ws" (fun () ->
      let s, h = run1 ~cfg:[ (0x10, 0x0100) ] [ 0x4540 (* WAIT ALWAYS,POLL *); ldi_x 1 ] in
      pcs s h [ (3, 0); (4, 0) ];
      eq "x" (c0 s).M.x 0; eqb "TOUT (met)" (c0 s).M.tout false; eqs "running" (ru (c0 s).M.run) "RUN");

  (* ---- host OPs: rejections ---- *)
  let rej name o =
    test ("op.reject." ^ name) (fun () ->
        let s = setup () in
        ignore (step s ~op:o);
        eqb "op_rej" s.M.op_rej true;
        ignore (step s ~op:(wreg 3 0 1));
        eqb "cleared by ERR_CLR" s.M.op_rej false)
  in
  rej "type7" { M.typ = 7; addr = 0; data = 0 };
  rej "ctrl_sub0" (ctrl 0 0);
  rej "ctrl_chip_sub2" (ctrl 3 2);
  rej "ctrl_data_nonzero" { M.typ = 2; addr = 1; data = 1 };
  rej "core3_prog" (wprog 3 0 0);
  rej "cfg_addr76" { M.typ = 1; addr = 0x40; data = 0 };
  rej "pop_empty" (pop 0);
  rej "wevt_zero" (wevt ~set:0 ~clr:0);
  rej "vpin_in_code13" (wcfg 0 0x11 0x000D);
  rej "osel_uo_code20" (wcfg 3 0x00 20);
  rej "osel_uio_code15" (wcfg 3 0x03 0x000F);
  rej "unused_core_addr" (wcfg 0 0x07 0);
  rej "unused_chip_addr" (wcfg 3 0x06 0);
  rej "shadow_on_core1" (wcfg 1 0x18 1);
  rej "wreg_index5" (wreg 0 5 0);
  rej "mode_unit3" (ctrl 3 5);
  rej "ctrl_addr_7_4" { M.typ = 2; addr = 0x011; data = 0 };
  rej "push_addr_nonzero" { M.typ = 3; addr = 0x001; data = 0 };
  rej "pop_data_nonzero" { M.typ = 4; addr = 0; data = 1 };
  rej "wevt_addr_nonzero" { M.typ = 5; addr = 1; data = 1 };
  test "op.reject.osel_uo_selects_od_vpin" (fun () ->
      let s = setup ~ops:[ wcfg 0 0x12 1 ] () in
      ignore (step s ~op:(wcfg 3 0x00 1));
      eqb "op_rej" s.M.op_rej true; eq "OSEL_UO unchanged" s.M.osel_uo.(0) 0);
  test "op.reject_push_full" (fun () ->
      let s = setup ~ops:(List.init 8 (fun i -> push 0 i)) () in
      ignore (step s ~op:(push 0 9));
      eqb "op_rej" s.M.op_rej true; eq "count" (List.length (c0 s).M.txf) 8);
  test "op.reject_prog_to_running_core" (fun () ->
      let s, h = run1 [ park ] in
      goto s (h + 4);
      ignore (step s ~op:(wprog 0 5 0x1234));
      eqb "op_rej" s.M.op_rej true; eq "mem unchanged" s.M.mem.(0).(5) 0);
  test "op.reject_mode_switch_running" (fun () ->
      let s, h = run1 [ park ] in
      goto s (h + 4);
      ignore (step s ~op:(mode_shadow 0));
      eqb "op_rej" s.M.op_rej true; eqb "mode" (c0 s).M.shadow false);
  test "op.host_reg_write_beats_firmware" (fun () ->
      let s, h = run1 [ ldi_x 1; park ] in
      goto s (h + 2);
      ignore (step s ~op:(wreg 0 0 0x55));
      eq "x" (c0 s).M.x 0x55);
  test "op.flag_clr" (fun () ->
      let s, h = run1 ~cfg:[ (0x00, 0x3400) ] [ 0xC400; park ] in
      goto s (h + 5);
      eqb "UNDERRUN before the clear" (c0 s).M.underrun true;
      ignore (step s ~op:(wreg 0 4 1));
      eqb "UNDERRUN cleared" (c0 s).M.underrun false);

  (* ---- pads, crossbar, LISTEN, readback ---- *)
  test "pin.setx_drives_uio" (fun () ->
      let s, h = run1 ~ops:[ wcfg 3 0x03 0x0001; wcfg 3 0x05 0 ] [ 0xCA11 (* SETX vp0=1 *); park ] in
      goto s (h + 3);
      let o = step s in
      eq "uio_oe0" (o.M.uio_oe land 1) 1; eq "uio_out0" (o.M.uio_out land 1) 1);
  test "pin.listen_gates_uio" (fun () ->
      let s, h = run1 ~ops:[ wcfg 3 0x03 0x0001 ] [ 0xCA11; park ] in
      vfun := (fun _ -> 0x10);
      goto s (h + 4);
      let o = step s in
      eq "uio_oe0 under LISTEN" (o.M.uio_oe land 1) 0;
      vfun := (fun _ -> 0);
      let o = step s in
      eq "uio_oe0 without LISTEN" (o.M.uio_oe land 1) 1);
  test "pin.readback_lambda3" (fun () ->
      let s, h = run1 ~ops:[ wcfg 3 0x03 0x0001; wcfg 3 0x05 0; wcfg 0 0x11 0x0005 ]
          [ 0xCA11; 0x0907 (* JMP P0,7 *); 0x0907; 0x0907; park; park; park; ldi_x 1 ] in
      pcs s h [ (3, 1); (4, 2); (5, 3); (6, 7) ]);
  test "pin.shadow_core_mute" (fun () ->
      let s = setup ~progs:[ (1, [ 0xCA11; park ]) ] ~ops:[ wcfg 3 0x03 0x0005; wcfg 3 0x05 0; mode_shadow 1 ] () in
      let h = start_core s 1 in
      goto s (h + 4);
      let o = step s in
      eq "uio_oe0" (o.M.uio_oe land 1) 0; eq "latch still set" ((core s 1).M.oe land 1) 1);
  test "pin.open_drain" (fun () ->
      let s, h = run1 ~ops:[ wcfg 3 0x03 0x0001; wcfg 3 0x05 0; wcfg 0 0x12 1 ] [ 0xCA10 (* SETX vp0=0 *); 0xC811; park ] in
      goto s (h + 3);
      let o = step s in
      eq "pull low: oe" (o.M.uio_oe land 1) 1; eq "pull low: out" (o.M.uio_out land 1) 0;
      let o = step s in
      eq "released" (o.M.uio_oe land 1) 0);
  test "pin.uo_out_vpin_and_attn" (fun () ->
      let s, h = run1 ~ops:[ wcfg 3 0x00 (1 lor (13 lsl 5)); wcfg 3 0x05 0 ] [ 0xCA11; 0x65C1; park ] in
      goto s (h + 4);
      let o = step s in
      eq "uo_out0 = vp0" (o.M.uo_out land 1) 1; eq "uo_out1 = ATTN" ((o.M.uo_out lsr 1) land 1) 1);
  test "pin.reject_od_on_uo_selected" (fun () ->
      let s = setup ~ops:[ wcfg 3 0x00 1 ] () in
      ignore (step s ~op:(wcfg 0 0x12 1));
      eqb "op_rej" s.M.op_rej true; eq "VPIN_OD unchanged" (c0 s).M.cfg.(0x12) 0);

  (* ---- stubs and host errors ---- *)
  (* part 2b2: the shadow unit is modelled; this replaces the part 2a stub test that expected Not_modelled *)
  test "shd.check_runs_in_shadow" (fun () ->
      let s, h = run1 ~ops:[ mode_shadow 0; wcfg 0 0x18 1 ] [ park ] in
      goto s (h + 3);
      ok "per-pin state exported, vp0 released: NONE" (List.assoc "core0.SHD.0.K" (M.export s) = M.V 0));
  test "hosterr.pkt_mode_change_with_outcrc_pending" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x1000) ] [ 0xD207; park ] in
      goto s (h + 3);
      ignore (step s ~op:(wcfg 0 0x13 0x20));
      let o = step s in
      eqb "outputs invalid after host error" o.M.valid false;
      ok "stopped" (s.M.stopped <> None);
      ignore (M.step s ~rst:true ());
      let o = step s in
      eqb "valid after chip reset" o.M.valid true)
