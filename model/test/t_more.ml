(* More directed tests: traps with stall terms, INIT hold corner cases, T_CFG writes, warnings, build
   constants, side-set timing, export markers, and the UART transmit reference program of isa 4.22. *)
open Protoemu_model
open H

let nop = 0x2500
let park = 0x6500
let ldi_x n = 0x8000 lor n
let ldi_y n = 0x8800 lor n
let ldi_tr n = 0x9000 lor n
let c0 s = core s 0

let pcs s h l =
  List.iter (fun (k, p) -> goto s (h + k); eq (Printf.sprintf "core0.pc at h+%d" k) (c0 s).M.pc p) l

let run1 ?build ?ops ?(cfg = []) prog =
  let s = setup ?build ~progs:[ (0, prog) ]
      ~ops:(List.map (fun (a, d) -> wcfg 0 a d) cfg @ (match ops with None -> [] | Some o -> o)) () in
  let h = start_core s 0 in
  (s, h)

let contains s sub =
  let n = String.length s and m = String.length sub in
  let rec go i = i + m <= n && (String.sub s i m = sub || go (i + 1)) in
  go 0

let warned s sub = List.exists (fun (_, w) -> contains w sub) s.M.warnings

let field s name =
  match List.assoc_opt name (M.export s) with
  | Some f -> f
  | None -> raise (Check ("export has no field " ^ name))

(* run-length segments of a bit sequence *)
let segments l =
  let rec go acc = function
    | [] -> List.rev acc
    | b :: tl -> (match acc with (v, n) :: r when v = b -> go ((v, n + 1) :: r) tl | _ -> go ((b, 1) :: acc) tl)
  in
  go [] l

let run () =
  (* ---- traps ---- *)
  test "trap.stall_term_keeps_illegal_word" (fun () ->
      (* EVTW with m = 0 is illegal; its stall term (EVT & 0) = 0 gives REN = 0 in the trap cycle *)
      let s, h = run1 [ nop; 0xC700; ldi_x 1 ] in
      goto s (h + 4);
      let c = c0 s in
      ok "DOUT keeps the illegal word" (c.M.dout = Some 0xC700); eqb "ILL" c.M.ill true; eq "pc" c.M.pc 1;
      eqs "halted" (ru c.M.run) "HALTED");
  test "trap.per_core_reset_in_trap_cycle" (fun () ->
      let s, h = run1 [ nop; 0xFFFF; ldi_x 1 ] in
      goto s (h + 3);
      ignore (step s ~op:(creset 0));
      let c = c0 s in
      eqb "ILL discarded" c.M.ill false; eq "counter" s.M.divcnt 0; eq "latch" s.M.latch.M.kind 0;
      eq "pc" c.M.pc 0; eqs "halted" (ru c.M.run) "HALTED";
      ok "DOUT = mem[n1] loaded anyway" (c.M.dout = Some (ldi_x 1)));
  test "trap.after_init_hold_in_d_plus_1" (fun () ->
      let s, h = run1 ~ops:[ mode_shadow 0 ] [ 0xD304; 0xFFFF ] in
      vfun := (fun n -> if n >= h + 6 then 1 else 0);
      goto s (h + 7); eqb "no trap during the hold" (c0 s).M.ill false; eqs "running" (ru (c0 s).M.run) "RUN";
      goto s (h + 8); eqb "trap in d+1" (c0 s).M.ill true; eq "pc" (c0 s).M.pc 1);

  (* ---- INIT corner cases ---- *)
  test "init.step_tr0_expires_in_refetch_q31" (fun () ->
      let s = setup ~progs:[ (0, [ 0xD308 (* INIT vp0,LOW,TR *); ldi_x 5 ]) ] ~ops:[ mode_shadow 0 ] () in
      let h = s.M.counter in
      ignore (step s ~op:(stepop 0));
      goto s (h + 3);
      eqs "halted after the INIT step" (ru (c0 s).M.run) "HALTED"; ok "INIT_HOLD" (c0 s).M.ih.M.active;
      eq "pc" (c0 s).M.pc 1;
      let h2 = s.M.counter in
      ignore (step s ~op:(stepop 0));
      goto s (h2 + 2);
      ok "hold ended in the refetch cycle" (not (c0 s).M.ih.M.active); eqb "TOUT" (c0 s).M.tout true;
      eq "x not yet" (c0 s).M.x 0;
      goto s (h2 + 3); eq "x" (c0 s).M.x 5; eqs "halted" (ru (c0 s).M.run) "HALTED");
  test "init.mode_switch_clears_hold" (fun () ->
      let s, h = run1 ~ops:[ mode_shadow 0 ] [ 0xD304; ldi_x 5; park ] in
      goto s (h + 5);
      ignore (step s ~op:(stop 0));
      ignore (step s ~op:(mode_drive 0));
      ok "INIT_HOLD cleared" (not (c0 s).M.ih.M.active);
      let h2 = start_core s 0 in
      goto s (h2 + 3); eq "x" (c0 s).M.x 5);
  test "init.hold_survives_stop_and_resume" (fun () ->
      let s, h = run1 ~ops:[ mode_shadow 0 ] [ 0xD304; ldi_x 5; park ] in
      goto s (h + 5);
      ignore (step s ~op:(stop 0));
      let h2 = start_core s 0 in
      vfun := (fun n -> if n >= h2 + 3 then 1 else 0);
      goto s (h2 + 4); eq "x not yet" (c0 s).M.x 0; eq "pc" (c0 s).M.pc 1;
      goto s (h2 + 5); eq "x" (c0 s).M.x 5);

  (* ---- T_CFG write during a timeout WAIT (isa 7.8.3) ---- *)
  test "wait.kT1_baseline" (fun () ->
      let s, h = run1 ~cfg:[ (0x01, 1) ] [ ldi_tr 3; 0x6520; nop; ldi_x 1 ] in
      pcs s h [ (8, 1); (9, 2) ]);
  test "wait.tcfg_write_restarts_prescaler" (fun () ->
      let s, h = run1 ~cfg:[ (0x01, 1) ] [ ldi_tr 3; 0x6520; nop; ldi_x 1 ] in
      goto s (h + 5);
      ignore (step s ~op:(wcfg 0 0x01 1));
      pcs s h [ (8, 1); (9, 1); (10, 2) ]);

  (* ---- model warnings ---- *)
  test "warn.tick_overrun_reported_when_consumed" (fun () ->
      let s, h = run1 [ nop; nop; 0x4000; park ] in
      goto s (h + 6);
      ok "tick overrun warning" (warned s "tick overrun"));
  test "warn.tick_overrun_discarded_by_anchor" (fun () ->
      let s, h = run1 [ nop; nop; 0x4510; 0x4000; park ] in
      goto s (h + 8);
      eq "WAIT TICK retired (anchor h+4, tick h+5, released h+6)" (c0 s).M.pc 4;
      ok "no tick overrun warning" (not (warned s "tick overrun")));
  test "warn.sideset_beats_own_outb_bit" (fun () ->
      let s, h = run1 [ 0xC411 (* OUTB vp0, ss vp0.OUT=1 *); park ] in
      goto s (h + 3);
      eq "side-set wins" ((c0 s).M.out land 1) 1; ok "warning" (warned s "side-set"));

  (* ---- flags, latch ---- *)
  test "flag.event_beats_host_clear" (fun () ->
      let s, h = run1 ~cfg:[ (0x00, 0x3400) ] [ 0xC400; park ] in
      goto s (h + 2);
      ignore (step s ~op:(wreg 0 4 1));
      eqb "UNDERRUN" (c0 s).M.underrun true);
  test "lat.clear_with_same_cycle_event" (fun () ->
      let s, h = run1 [ 0x65C1; 0x65C2; park ] in
      goto s (h + 3);
      ignore (step s ~op:clear_latch);
      eq "code" s.M.latch.M.code 2; eq "counter" s.M.divcnt 1;
      List.iter (fun (k, v) -> goto s (h + k); eqb (Printf.sprintf "TRIG at h+%d" k) (Model.trig s) v)
        [ (4, true); (5, true); (6, false) ]);
  test "lat.halt_only_if_latched" (fun () ->
      let s = setup ~progs:[ (0, [ 0x65C1; park ]); (1, [ nop; 0x65C2; ldi_x 1; park ]) ]
          ~ops:[ wcfg 1 0x15 1 ] () in
      let h = start_core s 0 in
      ignore (step s ~op:(start 1));
      goto s (h + 6);
      eq "latch keeps core0's entry" s.M.latch.M.lcore 0; eq "counter" s.M.divcnt 2;
      eqs "core1 still running" (ru (core s 1).M.run) "RUN"; eq "core1 x" (core s 1).M.x 1);
  test "lat.same_cycle_lower_core_wins" (fun () ->
      let s = setup ~progs:[ (0, [ nop; 0x65C1; park ]); (1, [ 0x65C2; park ]) ] () in
      let h = start_core s 0 in
      ignore (step s ~op:(start 1));
      goto s (h + 4);
      eq "core" s.M.latch.M.lcore 0; eq "code" s.M.latch.M.code 1; eq "counter" s.M.divcnt 2);

  (* ---- ISR details ---- *)
  test "shift.isr_msb_first_thr2" (fun () ->
      let s, h = run1 ~cfg:[ (0x00, 0x0220) ] [ 0xC500; 0xC500; 0xC500; 0xC680; park ] in
      vfun := (fun n -> if n = h + 2 || n = h + 4 then 1 else 0);
      goto s (h + 4); eqb "BITC after the 2nd insert" (c0 s).M.bitc true; eq "isr" (c0 s).M.isr 2;
      goto s (h + 5); eqb "BITC after the 3rd" (c0 s).M.bitc false; eq "isr" (c0 s).M.isr 5;
      eq "isr_cnt" (c0 s).M.isr_cnt 3;
      goto s (h + 6); ok "rx = [1]" ((c0 s).M.rxf = [ 1 ]); eq "isr" (c0 s).M.isr 0);
  test "shift.lsb_insert_writes_not_ors" (fun () ->
      let s, h = run1 ~ops:[ wreg 0 0 0xFFFF ] [ 0xCF10; 0x6580 (* INBC !ALWAYS *); park ] in
      goto s (h + 4);
      eq "isr" (c0 s).M.isr 0xFFFE; eq "isr_cnt" (c0 s).M.isr_cnt 1);
  test "cls.inbc_sideset" (fun () ->
      let s, h = run1 [ 0x4591 (* INBC ALWAYS, ss vp0.OUT=1 *); 0x6580; park ] in
      goto s (h + 3); eq "vp0" ((c0 s).M.out land 1) 1; eq "isr" (c0 s).M.isr 1;
      goto s (h + 4); eq "isr" (c0 s).M.isr 1; eq "isr_cnt" (c0 s).M.isr_cnt 2);
  test "sideset.pull_applies_only_at_retire" (fun () ->
      let s, h = run1 [ 0xC611 (* PULL OSR, ss vp0.OUT=1 *); park ] in
      goto s (h + 5);
      ignore (step s ~op:(push 0 7));
      eq "not yet" ((c0 s).M.out land 1) 0;
      goto s (h + 7); eq "after retire" ((c0 s).M.out land 1) 1; eq "osr" (c0 s).M.osr 7);
  test "run.step_stalling_instruction" (fun () ->
      let s = setup ~progs:[ (0, [ 0xC620; ldi_y 1 ]) ] () in
      let h = s.M.counter in
      ignore (step s ~op:(stepop 0));
      goto s (h + 4);
      ignore (step s ~op:(push 0 0x77));
      goto s (h + 6);
      eqs "halted" (ru (c0 s).M.run) "HALTED"; eqb "STEP" (c0 s).M.step false; eq "x" (c0 s).M.x 0x77;
      eq "pc" (c0 s).M.pc 1);
  test "op.wprog_keeps_dout" (fun () ->
      let s, h = run1 [ ldi_x 1; park ] in
      goto s (h + 5);
      ignore (step s ~op:(stop 0));
      ignore (step s ~op:(wprog 0 1 0x1234));
      ok "DOUT unchanged" ((c0 s).M.dout = Some park); eq "mem" s.M.mem.(0).(1) 0x1234);
  test "wait.j_and_se0" (fun () ->
      let s, h = run1 ~ops:[ wcfg 0 0x13 0x0004; wcfg 0 0x11 0x0010 ] [ 0x4E00; 0x5000; ldi_x 1 ] in
      vfun := (fun n -> if n >= h + 8 then 0 else if n >= h + 4 then 2 else 3);
      pcs s h [ (4, 0); (5, 1); (8, 1); (9, 2) ]);

  (* ---- build constants ---- *)
  test "build.fifo_depth_6" (fun () ->
      let s = setup ~build:{ M.default_build with fifo_depth = 6 } ~ops:(List.init 6 (fun i -> push 0 i)) () in
      ignore (step s ~op:(push 0 9));
      eqb "op_rej" s.M.op_rej true; eq "count" (List.length (c0 s).M.txf) 6);
  test "build.shd_present_0" (fun () ->
      let b = { M.default_build with shd_present = 0 } in
      let s = setup ~build:b () in
      ignore (step s ~op:(wcfg 0 0x18 1));
      eqb "SHADOW_A rejected" s.M.op_rej true;
      let s, h = run1 ~build:b ~ops:[ mode_shadow 0 ] [ 0xD304; ldi_x 5 ] in
      goto s (h + 4); eq "INIT is a no-op" (c0 s).M.x 5);
  test "build.latch_absent" (fun () ->
      let b = { M.default_build with latch_present = false; shd_present = 0 } in
      let s, h = run1 ~build:b [ 0x65C1; 0xFFFF ] in
      goto s (h + 4);
      eq "latch" s.M.latch.M.kind 0; eq "counter" s.M.divcnt 0; ok "no ATTN" (not (Model.attn s));
      eqb "ILL" (c0 s).M.ill true; eqs "halted" (ru (c0 s).M.run) "HALTED");
  test "build.pkt_hw_core0_only" (fun () ->
      let s = setup ~build:{ M.default_build with pkt_hw = 1 } () in
      ignore (step s ~op:(wcfg 1 0x13 0x20));
      eqb "core1 PKT_MODE rejected" s.M.op_rej true;
      ignore (step s ~op:(wreg 3 0 1));
      ignore (step s ~op:(wcfg 0 0x13 0x20));
      eqb "core0 accepted" s.M.op_rej false);
  test "build.follow_en_storage" (fun () ->
      let s = setup ~ops:[ wcfg 0 0x06 3; wcfg 1 0x06 3 ] () in
      eq "core0 NCO_CTL" (c0 s).M.cfg.(6) 3; eq "core1 NCO_CTL (no FOLLOW)" (core s 1).M.cfg.(6) 1;
      let s = setup ~build:{ M.default_build with follow_rtl = false } ~ops:[ wcfg 0 0x06 3 ] () in
      eq "FOLLOW_RTL = 0" (c0 s).M.cfg.(6) 1);
  test "cfg.reserved_bits_ignored" (fun () ->
      let s = setup ~ops:[ wcfg 0 0x00 0xFFFF; wcfg 3 0x02 0xFFE0 ] () in
      eq "SHIFT_CTL" (c0 s).M.cfg.(0) 0x3FFF; eqb "op_rej" s.M.op_rej false; eq "uo_out[6] select" s.M.osel_uo.(6) 0);

  (* ---- pads ---- *)
  test "pin.p7_scrub_outputs_zero" (fun () ->
      let s = fresh () in
      vfun := (fun _ -> 0x1FFF);
      for _ = 1 to 20 do
        let o = step s in
        eq "uo_out" o.M.uo_out 0; eq "uio_out" o.M.uio_out 0; eq "uio_oe" o.M.uio_oe 0
      done);
  test "pin.uo_out_trace_frame_codes_are_zero" (fun () ->
      let s, h = run1 ~ops:[ wcfg 3 0x00 (15 lor (16 lsl 5) lor (13 lsl 10)) ] [ 0x65C1; park ] in
      goto s (h + 4);
      let o = step s in
      eq "uo_out[1:0]" (o.M.uo_out land 3) 0; eq "uo_out[2] = ATTN" ((o.M.uo_out lsr 2) land 1) 1);

  (* ---- export markers ---- *)
  test "export.dout_x_until_first_refetch" (fun () ->
      let s = setup ~progs:[ (0, [ ldi_x 1; park ]) ] () in
      ok "DOUT is X" (field s "core0.DOUT" = M.X);
      let h = start_core s 0 in
      goto s (h + 1); ok "DOUT still X in the refetch cycle" (field s "core0.DOUT" = M.X);
      goto s (h + 2); ok "DOUT determined" (field s "core0.DOUT" = M.V (ldi_x 1)));
  (* part 2b2: the shadow unit is modelled; this replaces the part 2b1 test that expected it marked NM *)
  test "export.no_field_marked_not_modelled" (fun () ->
      let s = fresh () in
      ok "no NM field" (List.for_all (fun (_, f) -> f <> M.NM) (M.export s));
      ok "per-pin state compares as a value" (M.compare_field "core0.SHD.0.K" (field s "core0.SHD.0.K") 0);
      match M.compare_field "x" M.NM 0 with
      | _ -> raise (Check "comparing a not-modelled field must raise")
      | exception Model.Not_modelled _ -> ());

  (* ---- the UART transmit reference program (isa 4.22), P = 8, H = P - 1 ---- *)
  test "prog.uart_tx_4_22_bit_lengths" (fun () ->
      let prog = [ 0xC600; 0x4510; 0xC810; 0x8008; 0x4000; 0xC400; 0xC004; 0x4000; 0xC811; 0x4000;
                   0xCA11 (* preamble at 10: SETX vp0=1 *); 0x0500 (* JMP 0 *) ] in
      let s, h = run1 ~cfg:[ (0x02, 0x0800); (0x04, 0x0700); (0x10, 0x0900) ]
          ~ops:[ wcfg 3 0x00 1; push 0 0x55; push 0 0xA3; wreg 0 3 10 ] prog in
      let bits = List.init 170 (fun _ -> (step s).M.uo_out land 1) in
      let segs = segments bits in
      let want = [ (0, 2); (1, 4); (0, 8); (1, 8); (0, 8); (1, 8); (0, 8); (1, 8); (0, 8); (1, 8); (0, 8);
                   (1, 10); (0, 8); (1, 16); (0, 24); (1, 8); (0, 8) ] in
      List.iteri (fun i (v, n) ->
          match List.nth_opt segs i with
          | Some (v', n') ->
            if v <> v' || n <> n' then
              raise (Check (Printf.sprintf "segment %d (from h+%d): got %d x %d, want %d x %d" i
                              (1 + List.fold_left (+) 0 (List.map snd (List.filteri (fun j _ -> j < i) segs)))
                              v' n' v n))
          | None -> raise (Check (Printf.sprintf "segment %d missing" i)))
        want;
      ignore h)

(* ---- program-macro port (isa 3.3.3) and the P1 monitor signals (isa 3.14.8) per cycle ---- *)
let run_ports () =
  test "port.scrub_and_program_write" (fun () ->
      let s = fresh () in
      let o = step s in
      let p = o.M.ports.(0) in
      ok "scrub R: MEN WEN, REN 0, ADDR 0, DIN 0"
        (p.M.men && p.M.wen && (not p.M.ren) && p.M.paddr = Some 0 && p.M.din = 0);
      let o = step s in
      ok "scrub R+1: ADDR 1" (o.M.ports.(2).M.paddr = Some 1);
      goto s 256;
      let o = step s ~op:(wprog 1 0x21 0xBEEF) in
      let p = o.M.ports.(1) in
      ok "program write: MEN WEN, REN 0, ADDR, DIN" (p.M.men && p.M.wen && (not p.M.ren) && p.M.paddr = Some 0x21 && p.M.din = 0xBEEF);
      let p0 = o.M.ports.(0) in
      ok "other core halted: MEN 1, WEN 0, REN 0" (p0.M.men && (not p0.M.wen) && not p0.M.ren));
  test "mon.refetch_issue_stall_retire" (fun () ->
      let s = setup ~progs:[ (0, [ 0xC620 (* PULL X *); 0xFFFF ]) ] () in
      let h = start_core s 0 in
      ignore h;
      let o = step s in
      let m = o.M.mons.(0) and p = o.M.ports.(0) in
      ok "h+1 refetch, REN 1 at PC" (m.M.refetch && p.M.ren && p.M.paddr = Some 0);
      let o = step s in
      let m = o.M.mons.(0) and p = o.M.ports.(0) in
      ok "h+2 issue and stall, REN 0" (m.M.issue && m.M.stall && (not m.M.retire) && not p.M.ren);
      let o = step s ~op:(push 0 5) in
      let m = o.M.mons.(0) in
      ok "h+3 stall, not an issue cycle" ((not m.M.issue) && m.M.stall);
      let o = step s in
      let m = o.M.mons.(0) and p = o.M.ports.(0) in
      ok "h+4 retire, REN 1, ADDR n1" (m.M.retire && (not m.M.stall) && p.M.ren && p.M.paddr = Some 1);
      let o = step s in
      let m = o.M.mons.(0) and p = o.M.ports.(0) in
      ok "h+5 trap: issue, no stall, REN 1, ADDR n1" (m.M.trap && m.M.issue && (not m.M.stall) && p.M.ren && p.M.paddr = Some 2);
      let o = step s in
      ok "h+6 halted" o.M.mons.(0).M.halted_c);
  test "mon.hold_cycles" (fun () ->
      let s = setup ~progs:[ (0, [ 0xD304; 0x8005 ]) ] ~ops:[ mode_shadow 0 ] () in
      let h = start_core s 0 in
      vfun := (fun n -> if n >= h + 5 then 1 else 0);
      ignore (step s); ignore (step s);
      let o = step s in
      ok "h+3 hold, REN 0" (o.M.mons.(0).M.hold && not o.M.ports.(0).M.ren);
      ignore (step s);
      let o = step s in
      ok "h+5 last hold cycle (d)" o.M.mons.(0).M.hold;
      let o = step s in
      ok "h+6 issue of I1" (o.M.mons.(0).M.issue && o.M.mons.(0).M.retire && not o.M.mons.(0).M.hold))

(* ---- regression tests added after the implementation (no red run of their own) ---- *)
let run_regress () =
  test "regress.init_tick_units_timeout" (fun () ->
      (* P = 4: ticks at h+4 and h+8; INIT retires in c = h+3, the 2nd delivered tick among c+1, ... is h+8 *)
      let s, h = run1 ~cfg:[ (0x02, 0x0400); (0x01, 0x10) ] ~ops:[ mode_shadow 0 ]
          [ ldi_tr 2; 0xD30C (* INIT vp0,HIGH,TR *); ldi_x 5; park ] in
      goto s (h + 9); ok "hold still active in d = h+9" (c0 s).M.ih.M.active;
      goto s (h + 10); ok "hold ended" (not (c0 s).M.ih.M.active); eqb "TOUT" (c0 s).M.tout true;
      goto s (h + 11); eq "x" (c0 s).M.x 5);
  test "regress.init_small_h_reported" (fun () ->
      let s, h = run1 ~ops:[ mode_shadow 0 ] [ 0xD304; ldi_x 5; park ] in
      vfun := (fun n -> if n >= h + 4 then 1 else 0);
      goto s (h + 6);
      ok "firmware error reported" (warned s "H < 4.0"); eq "x" (c0 s).M.x 5);
  test "regress.wreg_pc_ignores_high_bits_q16" (fun () ->
      let s = setup ~ops:[ wreg 0 3 0x1203 ] () in
      eq "pc" (c0 s).M.pc 3; eqb "op_rej" s.M.op_rej false);
  test "regress.flag_clr_ill" (fun () ->
      let s, h = run1 [ 0xFFFF ] in
      goto s (h + 4);
      eqb "ILL" (c0 s).M.ill true;
      ignore (step s ~op:(wreg 0 4 4));
      eqb "ILL cleared" (c0 s).M.ill false);
  test "regress.second_outb_overwrite_warning" (fun () ->
      (* BE_CTL.TX_EN = 1, VP_A = vp0, P = 64: two OUTBs before the first tick *)
      let s, h = run1 ~cfg:[ (0x02, 0x4000); (0x08, 0x01) ] [ 0xC400; 0xC400; park ] in
      goto s (h + 4);
      ok "TXHOLD valid" (c0 s).M.txhold.M.tv; eq "out latch untouched" (c0 s).M.out 0;
      ok "overwrite warning" (warned s "second OUTB"));
  test "regress.wait_m01_met_at_issue_leaves_t_q34" (fun () ->
      let s, h = run1 [ ldi_tr 5; 0x4520 (* WAIT ALWAYS,TR *); nop; park ] in
      goto s (h + 4);
      eq "pc (slot skipped)" (c0 s).M.pc 3; eq "T untouched (reference implementation, Q34)" (c0 s).M.t 0)

(* ---- added after mutant M3 survived (receipts/07-mutants.txt): the clamp H_e = max(H, 1.0) shows at tick 1 ---- *)
let run_mut_gap () =
  test "tick.anchor_H0_second_tick_at_d_plus_5" (fun () ->
      (* P = 4, H = 0 (acts as 1.0): ANCHOR met in d = h+2, ticks at d+1 = h+3 and d+5 = h+7 *)
      let s, h = run1 ~cfg:[ (0x02, 0x0400) ] [ 0x4510; 0x4000; 0x4000; ldi_x 1; park ] in
      pcs s h [ (3, 1); (4, 1); (5, 2); (7, 2); (8, 2); (9, 3) ])

(* ---- H-FREEZE (isa 2.18.3) over the exported state: all cores HALTED, scrub done, no OP ---- *)
let run_hfreeze () =
  test "prop.h_freeze_exported_state" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x0300); (0x01, 0x03); (0x00, 0x0040) ]
          ~ops:[ wcfg 3 0x03 0x0001; wcfg 3 0x05 0; push 0 0x1234 ]
          [ 0xCA11; ldi_x 0x155; ldi_tr 40; 0xC500; 0x6520; nop ] in
      goto s (h + 12);
      ignore (step s ~op:(stop 0));
      eqs "halted inside the DELAY" (ru (c0 s).M.run) "HALTED";
      let exempt = [ "CYCLE"; "VIS_PREV"; "RBV1"; "RBV2"; "RBE1"; "RBE2"; "TP0"; "TP1" ] in
      let snap () = List.filter (fun (n, _) -> not (List.mem n exempt)) (M.export s) in
      let before = snap () in
      let seed = ref 12345 in
      vfun := (fun _ -> seed := (!seed * 1103515245 + 12345) land 0x7FFFFFFF; (!seed lsr 8) land 0x1FFF);
      for _ = 1 to 40 do ignore (step s) done;
      let after = snap () in
      List.iter2 (fun (n, a) (_, b) -> if a <> b then raise (Check ("H-FREEZE: " ^ n ^ " changed"))) before after;
      ok "T was mid-count" ((c0 s).M.t > 0))
