(* test/lockstep/d/dv2.ml: the W4-D V2 run sets "D-dir" (directed) and "D-rnd" (random) and the scope-D rule
   checker (role 乙, written 2026-11-19 while the W4-D RTL is being written). Contract:
   docs/plans/w4-d-v2/README.md sections 2-5. Spec citations: docs/specs/isa.md at tag s13-w4a.

   usage (from the root of the tree; OCaml runs only on the build machine):
     dv2.exe gen OUTDIR
         writes OUTDIR/<name>.stim ("lockstep stimulus 1") for every stimulus of the sets dir1, dir3, rnd1, rnd3
         and the manifest OUTDIR/sets.txt (one line per stimulus: set name cores kind seed rows md5 min_retire
         source); last line "DGEN OK <n> stimuli" (exit 0) or "DGEN ERROR: <why>" (exit 2)
     dv2.exe check STIM --cores 1|3 [--min-retire N]
         the scope-D rules D1-D6 (README section 3) on the model's run of STIM; last line
         "DSCOPE PASS <stim> rows=<n> retire=a,b,c trap=a,b,c issued=CLASS:k,..." (exit 0),
         "DSCOPE FAIL <stim>: <rule> row <k>: <detail>" (exit 1) or "DSCOPE ERROR: <why>" (exit 2)
     dv2.exe bad OUTDIR
         writes the planted stimuli of the rule cases (README section 5.2) and OUTDIR/bad.txt (one line per case:
         name cores min_retire expected, expected = the rule that must fail or PASS); last line "DBAD OK <n> cases"
     dv2.exe selftest
         check_stim on in-process stimuli with stated D6 verdicts (W4 checker fixes, ruling 21); last lines
         "DV2-SELFTEST SUMMARY cases=N ok=A wrong=W" and "DV2-SELFTEST RESULT PASS|FAIL" (exit 0 only on PASS) *)
open Modelrun_model
module B = Lockstep.Conv.Builder
module S = Lockstep.Stim

let sp = Printf.sprintf

(* ------------------------------------------------------------------ instruction words (isa 4.1.4 patterns) *)

let nop = 0x2500 (* JMP !ALWAYS: never taken *)
let park = 0x6500 (* WAIT !ALWAYS, m = 00 *)
let ldi r n = 0x8000 lor (r lsl 11) lor (n land 0x7FF)
let ldi_x n = ldi 0 n
let ldi_y n = ldi 1 n
let ldi_tr n = ldi 2 n
let ldi_osr n = ldi 3 n
let jmp ?(inv = false) c t = (if inv then 0x2000 else 0) lor (c lsl 8) lor (t land 0xFF)
let wait ?(inv = false) c m o = 0x4000 lor (if inv then 0x2000 else 0) lor (c lsl 8) lor (m lsl 5) lor o
let assert_ ?(inv = false) c k = 0x40C0 lor (if inv then 0x2000 else 0) lor (c lsl 8) lor (k land 0x3F)
let alu p g n = 0xA000 lor (p lsl 11) lor (g lsl 10) lor (n land 0x3FF)
let djnz t = 0xC000 lor (t land 0xFF)
let pullpush ~push r ss = 0xC600 lor (if push then 0x80 else 0) lor (r lsl 5) lor (match ss with None -> 0 | Some s -> 0x10 lor (s land 0xF))
let evtw m = 0xC700 lor m
let evts m = 0xCC00 lor m
let evtc m = 0xCD00 lor m
let set k m v = 0xC800 lor (k lsl 8) lor (m lsl 4) lor v
let ext g n = 0xCE00 lor (g lsl 4) lor n
let mov d s = 0xCF00 lor (d lsl 3) lor s
let cfgw g a = 0xD000 lor (g lsl 6) lor a

(* ------------------------------------------------------------------ OPs (isa A.8; encodings of model/test/h.ml) *)

let start n = B.ctrl n 1
let stop n = B.ctrl n 2
let stepop n = B.ctrl n 3
let creset n = B.ctrl n 4

(* scope rule D4 (README 3): NCO_PER = 0xFFFFFF, so the model's NCO does not tick within 65 535 running cycles
   and TICKP stays 0, the value the W4-E stub gives the core *)
let slow_nco n = [ B.wcfg n 0x03 0x00FF; B.wcfg n 0x02 0xFFFF ]

let cnt b = match B.counter b with Some c -> c | None -> invalid_arg "counter before the first reset"

(* ------------------------------------------------------------------ directed scenarios (D-dir) *)

(* one scenario of one core n: program loads, setup OPs (one per cycle, before the first timed OP), timed OPs at
   offsets from T (the cycle of the first timed OP), then [tail] idle cycles *)
type sc = {
  id : string;
  test : string;  (* the model test it is converted from, or "new" *)
  src : string;  (* file:line of that test *)
  feat : string;
  isa : string;
  progs : (int * int list) list;  (* (first pc, words) *)
  setup : (int -> Model.op) list;
  timed : (int * (int -> Model.op)) list;
  tail : int;
}

let sc ?(setup = []) ?(timed = [ (0, start) ]) ?(tail = 10) ?(progs = []) id test src feat isa prog =
  { id; test; src; feat; isa; progs = (if prog = [] then progs else (0, prog) :: progs); setup; timed; tail }

let tc l = sp "model/test/t_core.ml:%d" l
let tm l = sp "model/test/t_more.ml:%d" l

(* single-core scenarios converted from the model's own tests (README section 4.1 lists them with the isa lines) *)
let singles =
  [ sc "run-start-scrubbed" "run.start_on_scrubbed_memory_traps" (tc 53) "START on scrubbed memory, refetch, trap on 0x0000 (illegal JMP c<5, TICKP 0), ILL, halt"
      "3.13.3 L2290-2297; 3.14.2 L2320; 3.14.5 L2354; 4.21 L3615" [] ~tail:12;
    sc "run-start-timing" "run.start_timing" (tc 62) "START, refetch h+1, first issue h+2, RAN, PC advance" "3.14.2 L2320-2331; 3.3.4 L1697" [ nop; nop; nop ] ~tail:10;
    sc "run-start-rejected" "run.start_rejected_when_running" (tc 68) "START while running is rejected (no strobe reaches the core); PARK" "3.14.1 L2301; 2.13.2 L1118"
      [ park ] ~timed:[ (0, start); (3, start) ] ~tail:6;
    sc "run-step-one" "run.step_one_instruction" (tc 73) "STEP OP: one instruction, STEP flag, halt after retire" "3.14.3 L2332-2340" [ ldi_x 1; ldi_y 2 ]
      ~timed:[ (0, stepop) ] ~tail:8;
    sc "run-stop-in-stall" "run.stop_in_stall_abandons" (tc 81) "PULL X stalls on empty TX FIFO, STOP in the stall abandons it, host PUSH, START resumes"
      "3.14.4 L2341-2353; 4.11 L3115; 3.7.1 L1934" [ pullpush ~push:false 1 None; ldi_y 1 ]
      ~timed:[ (0, start); (5, stop); (6, fun n -> B.push n 0x4321); (7, start) ] ~tail:10;
    sc "run-stop-in-retire" "run.stop_in_retire_commits" (tc 90) "STOP in a retire cycle commits the instruction, PC = successor" "3.14.4 L2341-2353"
      [ ldi_x 7; ldi_y 8; ldi_x 9 ] ~timed:[ (0, start); (3, stop) ] ~tail:6;
    sc "run-reset-keeps-config" "run.per_core_reset_keeps_config_and_ran" (tc 96) "per-core RESET: X, Y, PC cleared, SHIFT_CTL and RAN kept, DOUT held in PARK"
      "3.14.7 L2393-2400" [ ldi_x 5; ldi_y 6; park ] ~setup:[ (fun n -> B.wcfg n 0x00 0x0123) ] ~timed:[ (0, start); (6, creset) ] ~tail:8;
    sc "run-reset-in-retire" "run.per_core_reset_in_retire_cycle_discards_and_fetches" (tc 104) "per-core RESET in a retire cycle discards the write, DOUT = mem[NA]"
      "3.14.7 L2393-2400" [ ldi_x 5; ldi_y 6; ldi_x 0x77 ] ~timed:[ (0, start); (3, creset) ] ~tail:8;
    sc "run-wreg-pc" "run.wreg_pc_only_halted" (tc 110) "write-register PC while halted; rejected while running" "2.15.5 L1310-1324"
      [ nop; nop; nop; ldi_x 3 ] ~setup:[ (fun n -> B.wreg n 3 3) ] ~timed:[ (0, start); (3, fun n -> B.wreg n 3 0) ] ~tail:8;
    sc "cls-jmp" "cls.jmp_taken_and_not" (tc 127) "JMP ALWAYS taken (1 extra cycle), JMP !ALWAYS not taken" "4.2 L2662-2716; 3.3.8 L1736" [ ldi_x 3; jmp 5 5; nop; nop; nop; ldi_y 7; 0x2502; ldi_x 9 ]
      ~tail:12;
    sc "cls-djnz-loop" "cls.djnz_loop" (tc 133) "DJNZ loop, X decrement" "4.8 L2977-3001" [ ldi_x 3; djnz 1; ldi_y 1 ] ~tail:12;
    sc "cls-djnz-x0" "cls.djnz_x0_wraps_taken" (tc 138) "DJNZ with X = 0: taken, X wraps to 0xFFFF" "4.8 L2977-3001" [ djnz 5; nop; nop; nop; nop; park ] ~tail:8;
    sc "cls-ldi-all" "cls.ldi_all_destinations" (tc 142) "LDI X, Y, TR, OSR; OSR_CNT = THR (16)" "4.6 L2915-2942; 2.4 L732" [ ldi_x 0x7FF; ldi_y 0; ldi_tr 125; ldi_osr 0x1FE ] ~tail:10;
    sc "cls-alu" "cls.alu_ops_and_wrap" (tc 148) "ADD, SUB, AND, XOR with sign-extended immediates, 16-bit wrap" "4.7 L2943-2976; 2.3 L715"
      [ ldi_x 0x7FF; 0xB380; 0xBBFF; 0xA1FF; ldi_y 0; 0xAC01; 0xBC69 ] ~tail:12;
    sc "wait-m00-met" "wait.m00_met_at_issue_1_cycle" (tc 168) "WAIT ALWAYS (m = 00) met at issue: 1 cycle" "4.3 L2717; 3.5.1 L1824; 3.5.2 L1837" [ wait 5 0 0; ldi_x 1 ] ~tail:8;
    sc "wait-park-stop" "wait.park_until_stop" (tc 176) "PARK (WAIT !ALWAYS) stalls until STOP" "3.5.2 L1837; 3.5.6 L1883; 3.14.4 L2341" [ park; ldi_x 1 ]
      ~timed:[ (0, start); (50, stop) ] ~tail:6;
    sc "wait-m01-timeout" "wait.m01_timeout_worked_example_3_5_3" (tc 180) "DELAY (WAIT !ALWAYS, TR): TR timeout, T, TOUT, timeout slot" "3.5.3 L1843-1874; 3.5.5 L1879; 2.5 L825"
      [ ldi_tr 3; 0x6520; jmp 5 7; nop; nop; nop; nop; ldi_x 1 ] ~tail:14;
    sc "wait-poll-unmet" "wait.poll_unmet_and_met (first part)" (tc 195) "WAIT TXNE, POLL unmet: timeout slot, TOUT" "3.5.4 L1875; 3.5.5 L1879" [ 0x4140; jmp 5 7; ldi_x 1 ] ~tail:8;
    sc "wait-poll-met" "wait.poll_unmet_and_met (second part)" (tc 199) "WAIT TXNE, POLL met after a host PUSH: slot skipped" "3.5.4 L1875; 2.11 L1034" [ 0x4140; jmp 5 7; ldi_x 1 ]
      ~setup:[ (fun n -> B.push n 0x1111) ] ~tail:8;
    sc "wait-tr0-poll" "wait.tr0_is_poll" (tc 202) "DELAY with TR = 0 acts as POLL; T untouched" "3.5.3 L1843; 2.5 L825" [ 0x6520; ldi_x 1; ldi_y 1 ] ~tail:8;
    sc "wait-kt2" "wait.clock_units_kT2" (tc 206) "T_CFG k_T = 2: timeout in units of 4 cycles" "2.5 L825; 3.5.3 L1843; 2.15.3 L1220" [ ldi_tr 2; 0x6520; nop; ldi_x 1 ]
      ~setup:[ (fun n -> B.wcfg n 0x01 2) ] ~tail:16;
    sc "shift-pull-push" "shift.pull_push_registers" (tc 285) "PULL X, PULL TR from host pushes; PUSH X, PUSH Y into the RX FIFO" "4.11 L3115-3175; 2.11 L1034"
      [ 0xC620; 0xC660; 0xC6A0; 0xC6C0; park ] ~setup:[ (fun n -> B.push n 0x1234); (fun n -> B.push n 0xABCD) ] ~tail:10;
    sc "shift-push-isr" "shift.push_isr_zext_thr" (tc 290) "MOV ISR, X; PUSH ISR pushes zext(ISR[THR-1:0]) and clears ISR (ISR_THR 4)" "4.11 L3115-3175; 4.15 L3273; 2.4 L732"
      [ ldi_x 0x7F5; 0xCF10; 0xC680; park ] ~setup:[ (fun n -> B.wcfg n 0x00 0x0040) ] ~tail:8;
    sc "shift-ext-mov" "shift.ext_and_mov" (tc 312) "EXT Y, 4; MOV ISR, X; MOV OSR, X (OSR_CNT = THR); MOV X, TR" "4.14 L3253-3272; 4.15 L3273-3315"
      [ 0x87BC; 0xCF10; 0xCE13; 0xCF18; 0xCF04 ] ~tail:10;
    sc "fifo-push-full-pull" "fifo.host_push_full_with_same_cycle_pull" (tc 318) "host PUSH into a full TX FIFO in the cycle of a PULL: rejected, no fall-through"
      "3.7.2 L1952-1963; 2.11 L1034" [ 0xC620; park ] ~setup:(List.init 8 (fun i n -> B.push n i)) ~timed:[ (0, start); (2, fun n -> B.push n 0x99) ] ~tail:6;
    sc "evt-set-clear" "evt.set_clear_firmware" (tc 325) "EVTS, EVTC from firmware" "4.12 L3176-3207; 3.7.4 L1970" [ 0xCC05; 0xCD01; park ] ~tail:8;
    sc "evt-evtw-host" "evt.evtw_released_by_host" (tc 334) "EVTW stalls until a host write-event OP sets the flag" "4.12 L3176-3207; 3.7.4 L1970" [ 0xC702; ldi_x 1 ]
      ~timed:[ (0, start); (5, fun _ -> B.wevt ~set:2 ~clr:0) ] ~tail:8;
    sc "lat-fail" "lat.fail_latches_fw_entry" (tc 341) "ASSERT ALWAYS passes, FAIL 5 raises the FW event (latch: W4-G); the core continues" "4.5 L2867-2914; 2.13.3 L1138"
      [ 0x45C0; 0x65C5; nop; nop ] ~tail:10;
    sc "lat-halt-on-div" "lat.halt_on_div_assert" (tc 350) "HALT_ON_DIV: a failing ASSERT halts the core with PC = n1, its retire effects discarded" "4.5 L2867-2914; 3.14.5 L2354-2367; 2.15.3 L1220"
      [ 0x65C1; ldi_x 1 ] ~setup:[ (fun n -> B.wcfg n 0x15 1) ] ~tail:8;
    sc "lat-second-fail" "lat.second_fail_counted_not_latched" (tc 354) "two FAILs in a row (the second is counted, not latched: W4-G); the core continues" "4.5 L2867-2914"
      [ 0x65C1; 0x65C2; park ] ~tail:8;
    sc "trap-illegal" "trap.illegal_word" (tc 364) "illegal word traps: halt, PC kept, ILL, DOUT = mem[n1]" "2.13.1 L1096-1117; 3.14.5 L2354; 4.21 L3615-3643"
      [ nop; 0x0000; ldi_x 1 ] ~setup:[ (fun n -> B.wcfg n 0x02 0x0400) ] ~tail:8;
    sc "trap-resume" "trap.resume_traps_again" (tc 377) "resume on an illegal word traps again" "3.14.5 L2354; 4.21 L3615" [ 0xFFFF ] ~timed:[ (0, start); (3, start) ] ~tail:8;
    sc "trap-with-stop" "trap.with_stop_same_cycle" (tc 383) "trap and STOP in the same cycle: ILL set, halted" "3.14.5 L2354; 3.14.4 L2341" [ 0xFFFF ] ~timed:[ (0, start); (2, stop) ] ~tail:6;
    sc "cls-set-kinds" "cls.set_kinds" (tc 390) "SETV, SETD, SETX on the vpin latches" "4.13 L3208-3252; 2.8 L933" [ 0xC833; 0xC922; 0xCA44; 0xC910; park ] ~tail:8;
    sc "cls-cfgw-next" "cls.cfgw_writes_next_cycle" (tc 397) "CFGW SHIFT_CTL, X: held from the next cycle" "4.16 L3316-3348; 2.15.2 L1207" [ ldi_x 0x0123; 0xD000; park ] ~tail:8;
    sc "cls-cfgw-not-fw" "cls.cfgw_not_fw_traps" (tc 401) "CFGW to an address that is not firmware-writable traps" "4.16 L3316; 2.15.1 L1192; 4.21 L3615" [ 0xD007 ] ~tail:6;
    sc "wrap-loop" "wrap.loop" (tc 442) "WRAP_START/WRAP_END zero-overhead loop" "3.6 L1912-1931; 2.2.3 L702" [ ldi_x 0; 0xA001; nop; nop; ldi_y 1 ]
      ~setup:[ (fun n -> B.wcfg n 0x10 0x0301) ] ~tail:12;
    sc "wrap-poll" "wrap.poll_at_we_minus_1_skips_to_ws" (tc 446) "WAIT ALWAYS, POLL at WRAP_END - 1: the slot address wraps to WRAP_START" "3.6 L1912; 3.5.4 L1875"
      [ 0x4540; ldi_x 1 ] ~setup:[ (fun n -> B.wcfg n 0x10 0x0100) ] ~tail:10;
    sc "op-reject-push-full" "op.reject_push_full" (tc 484) "host PUSH into a full TX FIFO is rejected; count stays 8" "2.11 L1034; 2.13.2 L1118" []
      ~setup:(List.init 8 (fun i n -> B.push n i)) ~timed:[ (0, fun n -> B.push n 9) ] ~tail:4;
    sc "op-reject-prog-running" "op.reject_prog_to_running_core" (tc 488) "program write to a running core is rejected" "2.13.2 L1118; 3.3.3 L1680" [ park ]
      ~timed:[ (0, start); (4, fun n -> B.wprog n 5 0x1234) ] ~tail:6;
    sc "op-reject-core-ops" "op.reject.* (pop_empty, wreg_index5, unused_core_addr, vpin_in_code13, ctrl_sub0, ctrl_data_nonzero, cfg_addr76, wevt_zero, ctrl_addr_7_4, push_addr_nonzero, pop_data_nonzero, wevt_addr_nonzero)" (tc 452)
      "rejected OPs change no core state (left out: type7, the chip-unit and MODE cases, scope rule D2; the ERR_CLR step of the model test, chip unit)" "2.13.2 L1118; 2.15.1 L1192; 2.15.5 L1310" [ ldi_x 2; park ]
      ~timed:
        [ (0, start); (3, fun n -> B.pop n); (4, fun n -> B.wreg n 5 0); (5, fun n -> B.wcfg n 0x07 0); (6, fun n -> B.wcfg n 0x11 0x000D); (7, fun n -> B.ctrl n 0);
          (8, fun n -> { Model.typ = 2; addr = (n lsl 8) lor 1; data = 1 }); (9, fun n -> { Model.typ = 1; addr = (n lsl 8) lor 0x40; data = 0 });
          (10, fun _ -> B.wevt ~set:0 ~clr:0); (11, fun n -> { Model.typ = 2; addr = (n lsl 8) lor 0x11; data = 0 }); (12, fun n -> { Model.typ = 3; addr = (n lsl 8) lor 1; data = 0 });
          (13, fun n -> { Model.typ = 4; addr = n lsl 8; data = 1 }); (14, fun _ -> { Model.typ = 5; addr = 1; data = 1 }) ] ~tail:6;
    sc "op-host-reg-beats-fw" "op.host_reg_write_beats_firmware" (tc 498) "host write of X in the retire cycle of LDI X: the host value is stored (RD-02)" "2.15.5 L1310-1324"
      [ ldi_x 1; park ] ~timed:[ (0, start); (2, fun n -> B.wreg n 0 0x55) ] ~tail:6;
    sc "trap-stall-term" "trap.stall_term_keeps_illegal_word" (tm 44) "illegal EVTW m = 0: its stall term gives REN = 0 in the trap cycle, DOUT keeps the word" "4.21 L3615; 3.3.3 L1680; 5.8 L4090"
      [ nop; 0xC700; ldi_x 1 ] ~tail:8;
    sc "trap-reset-in-trap" "trap.per_core_reset_in_trap_cycle" (tm 51) "per-core RESET in a trap cycle: ILL discarded, DOUT = mem[n1]" "3.14.7 L2393; 3.14.5 L2354" [ nop; 0xFFFF; ldi_x 1 ]
      ~timed:[ (0, start); (3, creset) ] ~tail:6;
    sc "wait-kt1" "wait.kT1_baseline" (tm 97) "DELAY with k_T = 1" "2.5 L825; 3.5.3 L1843" [ ldi_tr 3; 0x6520; nop; ldi_x 1 ] ~setup:[ (fun n -> B.wcfg n 0x01 1) ] ~tail:14;
    sc "wait-tcfg-restart" "wait.tcfg_write_restarts_prescaler" (tm 100) "a T_CFG write during a timeout WAIT clears the prescaler" "2.5 L825-852; 3.5.3 L1843"
      [ ldi_tr 3; 0x6520; nop; ldi_x 1 ] ~setup:[ (fun n -> B.wcfg n 0x01 1) ] ~timed:[ (0, start); (5, fun n -> B.wcfg n 0x01 1) ] ~tail:14;
    sc "run-step-stalling" "run.step_stalling_instruction" (tm 171) "STEP of a stalling PULL: retires after the host PUSH, then halts" "3.14.3 L2332; 4.11 L3115" [ 0xC620; ldi_y 1 ]
      ~timed:[ (0, stepop); (4, fun n -> B.push n 0x77) ] ~tail:8;
    sc "op-wprog-keeps-dout" "op.wprog_keeps_dout" (tm 180) "a program write to a halted core leaves DOUT unchanged (REN = 0)" "3.3.3 L1680-1696" [ ldi_x 1; park ]
      ~timed:[ (0, start); (5, stop); (6, fun n -> B.wprog n 1 0x1234) ] ~tail:6;
    sc "export-dout-x" "export.dout_x_until_first_refetch" (tm 240) "DOUT X until the first refetch, determined after it (the window of README H.5 rule 2)" "1.1 L244-246; 2.2.1 L662"
      [ ldi_x 1; park ] ~tail:6;
    sc "mon-refetch-issue" "mon.refetch_issue_stall_retire" (tm 292) "P1 monitors: refetch, issue+stall, stall, retire, trap; REN/ADDR per cycle" "3.14.8 L2402-2416; 3.3.3 L1680; 3.1.2 L1557"
      [ 0xC620; 0xFFFF ] ~timed:[ (0, start); (3, fun n -> B.push n 5) ] ~tail:8;
    sc "regress-wreg-pc-high" "regress.wreg_pc_ignores_high_bits_q16" (tm 340) "a PC write stores data[7:0] (0x1203 -> 3); adapted: program and START added" "2.15.5 L1310-1324"
      [ nop; nop; nop; ldi_x 7 ] ~setup:[ (fun n -> B.wreg n 3 0x1203) ] ~tail:8;
    sc "regress-flag-clr-ill" "regress.flag_clr_ill" (tm 343) "FLAG_CLR[2] clears ILL" "2.15.5 L1310-1324; 2.13.1 L1096" [ 0xFFFF ] ~timed:[ (0, start); (4, fun n -> B.wreg n 4 4) ] ~tail:6;
    sc "regress-wait-m01-met" "regress.wait_m01_met_at_issue_leaves_t_q34" (tm 355) "WAIT ALWAYS, TR met at issue: slot skipped, T untouched" "2.5 L825-852; 3.5.3 L1843"
      [ ldi_tr 5; 0x4520; nop; park ] ~tail:8;
    (* new, not from a model test: the NOSTALL flags of PULL and PUSH (no model test reaches them without OUTB/INB) *)
    sc "new-nostall-flags" "new" "-" "NOSTALL: PULL on an empty TX FIFO sets UNDERRUN, the 9th PUSH into the RX FIFO sets OVERRUN; JMP on both; FLAG_CLR; host POP"
      "4.11 L3115-3175; 3.7.3 L1964-1969; 2.12 L1059; 2.15.5 L1310"
      [ 0xC620; jmp 21 3; park; ldi_x 5; 0xC6A0; 0xC6A0; 0xC6A0; 0xC6A0; 0xC6A0; 0xC6A0; 0xC6A0; 0xC6A0; 0xC6A0; jmp 22 15; park; 0xCC01; park ]
      ~setup:[ (fun n -> B.wcfg n 0x00 0x1000) ] ~timed:[ (0, start); (30, fun n -> B.wreg n 4 3); (32, fun n -> B.pop n); (33, fun n -> B.pop n) ] ~tail:10 ]

let sc_sources (x : sc) n =
  [ sp "dv2 D-dir %s on core %d: %s (%s)" x.id n x.test x.src; sp "features: %s" x.feat; sp "isa (s13-w4a): %s" x.isa;
    "layout: reset, scrub to cycle 256, NCO_PER = 0xFFFFFF on each core used (scope rule D4), program loads, setup OPs, timed OPs (docs/plans/w4-d-v2/README.md 4.1)" ]

let load b n progs = List.iter (fun (pc0, ws) -> List.iteri (fun i w -> B.cycle ~op:(B.wprog n (pc0 + i) w) b) ws) progs

let lay_single (x : sc) =
  let n = 0 in
  let b = B.create ~sources:(sc_sources x n) () in
  B.reset b;
  B.goto b 256;
  List.iter (fun op -> B.cycle ~op b) (slow_nco n);
  load b n x.progs;
  List.iter (fun f -> B.cycle ~op:(f n) b) x.setup;
  let t0 = cnt b in
  List.iter (fun (off, f) -> B.goto b (t0 + off); B.cycle ~op:(f n) b) x.timed;
  B.idle b x.tail;
  b

(* three scenarios at once, member k on core k; the timed OPs of member k are shifted by a stagger s_k chosen so
   that no two OPs fall in the same cycle (README 4.1) *)
let lay_triple name (xs : sc array) =
  let srcs =
    sp "dv2 D-dir %s: three scenarios at once, member k on core k" name
    :: List.concat (Array.to_list (Array.mapi (fun n x -> sc_sources x n) xs))
  in
  let b = B.create ~sources:srcs () in
  B.reset b;
  B.goto b 256;
  for n = 0 to 2 do List.iter (fun op -> B.cycle ~op b) (slow_nco n) done;
  Array.iteri (fun n (x : sc) -> load b n x.progs) xs;
  Array.iteri (fun n (x : sc) -> List.iter (fun f -> B.cycle ~op:(f n) b) x.setup) xs;
  let t0 = cnt b in
  let used = Hashtbl.create 16 in
  let stag = Array.make 3 0 in
  Array.iteri
    (fun n (x : sc) ->
       let fits s = List.for_all (fun (off, _) -> not (Hashtbl.mem used (s + off))) x.timed in
       let s = ref (if n = 0 then 0 else 1) in
       while not (fits !s) do incr s done;
       stag.(n) <- !s;
       List.iter (fun (off, _) -> Hashtbl.replace used (!s + off) ()) x.timed)
    xs;
  let evs = List.concat (Array.to_list (Array.mapi (fun n (x : sc) -> List.map (fun (off, f) -> (stag.(n) + off, f n)) x.timed) xs)) in
  let evs = List.stable_sort (fun (a, _) (c, _) -> compare a c) evs in
  List.iter (fun (t, op) -> B.goto b (t0 + t); B.cycle ~op b) evs;
  let last (x : sc) = match List.rev x.timed with (o, _) :: _ -> o | [] -> 0 in
  let fin = ref 0 in
  Array.iteri (fun n (x : sc) -> fin := max !fin (stag.(n) + last x + x.tail)) xs;
  B.goto b (t0 + !fin + 1);
  (b, stag)

(* run.chip_reset_mid_run (t_core.ml:118): a chip reset while core0 runs; the scrub runs again *)
let chip_reset_mid_run () =
  let x =
    sc "run-chip-reset" "run.chip_reset_mid_run" (tc 118) "chip reset while the core runs: every core register back to reset, RAN cleared, scrub restarts"
      "2.17 L1364-1402; 3.13.1 L2248; 3.13.3 L2290" [ ldi_x 5; park ]
  in
  let b = B.create ~sources:(sc_sources x 0 @ [ "a mid-run chip reset (rst_n low 2 cycles) at h+4, then 300 idle cycles (the scrub again)" ]) () in
  B.reset b;
  B.goto b 256;
  List.iter (fun op -> B.cycle ~op b) (slow_nco 0);
  load b 0 x.progs;
  let h = cnt b in
  B.cycle ~op:(start 0) b;
  B.goto b (h + 4);
  B.reset ~low:2 b;
  B.idle b 300;
  b

(* scenarios that use two cores by themselves (dir3) *)
let multi name test src feat isa progs setup timed tail =
  let b = B.create ~sources:[ sp "dv2 D-dir %s: %s (%s)" name test src; sp "features: %s" feat; sp "isa (s13-w4a): %s" isa ] () in
  B.reset b;
  B.goto b 256;
  List.iter (fun (n, _) -> List.iter (fun op -> B.cycle ~op b) (slow_nco n)) progs;
  List.iter (fun (n, ws) -> load b n [ (0, ws) ]) progs;
  List.iter (fun op -> B.cycle ~op b) setup;
  let t0 = cnt b in
  List.iter (fun (off, op) -> B.goto b (t0 + off); B.cycle ~op b) timed;
  B.idle b tail;
  b

let natives () =
  [ ( "d3-evt-two-cores", tc 329 ^ ":evt.set_beats_clear_two_cores",
      multi "d3-evt-two-cores" "evt.set_beats_clear_two_cores" (tc 329) "EVTS on core0 and EVTC on core1 in the same cycle: set wins" "4.12 L3176-3207; 3.7.4 L1970-1974"
        [ (0, [ nop; 0xCC01; park ]); (1, [ 0xCD01; park ]) ] [] [ (0, start 0); (1, start 1) ] 10 );
    ( "d3-lat-halt-only-latched", tm 134 ^ ":lat.halt_only_if_latched",
      multi "d3-lat-halt-only-latched" "lat.halt_only_if_latched" (tm 134) "HALT_ON_DIV on core1: core1's FAIL after core0's FAIL (latch held by core0) does not halt core1"
        "3.14.5 L2354-2367; 4.5 L2867; 2.13.3 L1138" [ (0, [ 0x65C1; park ]); (1, [ nop; 0x65C2; ldi_x 1; park ]) ] [ B.wcfg 1 0x15 1 ]
        [ (0, start 0); (1, start 1) ] 10 );
    ( "d3-lat-same-cycle", tm 142 ^ ":lat.same_cycle_lower_core_wins",
      multi "d3-lat-same-cycle" "lat.same_cycle_lower_core_wins" (tm 142) "FAIL on core0 and core1 in the same cycle" "4.5 L2867; 2.13.3 L1138"
        [ (0, [ nop; 0x65C1; park ]); (1, [ 0x65C2; park ]) ] [] [ (0, start 0); (1, start 1) ] 10 ) ]

(* ------------------------------------------------------------------ the scope-D rules (README section 3) *)

exception Fail of string * int * string

let excluded_classes = [ "OUTB"; "INB"; "INBC"; "CTL"; "OUTCRC"; "INIT" ]

type stats = { rows : int; retire : int array; trap : int array; issued : (string * int) list }

let check_stim ~cores ~min_retire (t : S.t) =
  let fail rule k fmt = Printf.ksprintf (fun d -> raise (Fail (rule, k, d))) fmt in
  (* D1, D2 and the OP part of D6: on the stimulus text. The OP part of D6 is reported at the row of the first OP
     to core 1 or 2 of a single-core stimulus, after D1 and D2 have seen the whole text (README section 3, W4 checker
     fixes, ruling 21) *)
  let units = Array.make 3 false in
  let first_other = ref None in
  Array.iteri
    (fun k (r : S.row) ->
       if r.S.v <> 0 then fail "D1" k "V = %04X (scope D: V = 0 in every row)" r.S.v;
       match r.S.op with
       | None -> ()
       | Some op ->
         let unit = (op.Model.addr lsr 8) land 3 and low = op.Model.addr land 0xFF in
         let txt = S.op_to_string r.S.op in
         if op.Model.typ land 7 = 7 then fail "D2" k "OP %s of type 7" txt;
         if unit = 3 then fail "D2" k "OP %s addresses the chip unit (W4-G)" txt;
         if op.Model.typ = 2 && (low land 0xF = 5 || low land 0xF = 6) then fail "D2" k "OP %s switches MODE (chapter 8, not W4-D)" txt;
         if op.Model.typ = 1 && low land 0x3F = 0x13 && op.Model.data land 0x30 <> 0 then fail "D2" k "OP %s sets DIFF or PKT_MODE (bit engine, W4-F)" txt;
         if op.Model.typ <> 5 then begin
           units.(unit) <- true;
           if cores = 1 && unit <> 0 && !first_other = None then first_other := Some (k, txt)
         end)
    t.S.rows;
  let nunits = Array.fold_left (fun a u -> if u then a + 1 else a) 0 units in
  (match !first_other with
   | Some (k, txt) -> fail "D6" k "an OP addresses core 1 or core 2 in a single-core stimulus (OP %s)" txt
   | None -> ());
  if cores = 3 && nunits < 2 then fail "D6" (-1) "OPs address %d core(s) in a three-core stimulus (at least 2)" nunits;
  (* D3, D4, D5: on the model's run *)
  let s = Model.create ~build:t.S.build () in
  let retire = Array.make 3 0 and trap = Array.make 3 0 in
  let issued = Hashtbl.create 32 in
  let get ex name = match List.assoc_opt name ex with Some (Model.V x) -> Some x | _ -> None in
  let before = ref (Model.export s) in
  Array.iteri
    (fun k (r : S.row) ->
       let is_reset = r.S.rst <> S.Run in
       let ex0 = !before in
       let o = Model.step s ~rst:is_reset ~v:r.S.v ?op:r.S.op () in
       if not o.Model.valid then fail "D5" k "the model's outputs are invalid (host error)";
       (match s.Model.stopped with Some m -> fail "D5" k "the model stopped (host error: %s)" m | None -> ());
       let ex1 = Model.export s in
       if not is_reset then
         for c = 0 to 2 do
           let m = o.Model.mons.(c) in
           if m.Model.issue || m.Model.stall || m.Model.trap then begin
             match get ex0 (sp "core%d.DOUT" c) with
             | None -> fail "D4" k "core%d executes with DOUT X" c
             | Some w ->
               let cls = Decode.class_name (Decode.decode w) in
               let cls = if String.length cls > 8 && String.sub cls 0 8 = "ILLEGAL:" then "ILLEGAL" else cls in
               if m.Model.issue then Hashtbl.replace issued cls (1 + Option.value ~default:0 (Hashtbl.find_opt issued cls));
               if List.mem cls excluded_classes then fail "D4" k "core%d executes 0x%04X of class %s (W4-E/W4-F)" c w cls;
               if cls = "WAIT" && w land 0x10 <> 0 then fail "D4" k "core%d executes 0x%04X, a WAIT with the anchor bit a = 1 (NCO phase: W4-E)" c w;
               if w land 0x8000 = 0 && (w lsr 8) land 0x1F = 0 && (get ex0 (sp "core%d.TICKP" c) <> Some 0 || m.Model.tick) then
                 fail "D4" k "core%d executes 0x%04X, whose condition field selects TICKP, with TICKP = 1 or an NCO tick in the row (NCO: W4-E)" c w
           end;
           if m.Model.retire then retire.(c) <- retire.(c) + 1;
           if m.Model.trap then trap.(c) <- trap.(c) + 1
         done;
       let zero name why =
         match get ex1 name with
         | Some 0 -> ()
         | Some x -> fail "D3" k "%s = 0x%X after the row (%s)" name x why
         | None -> fail "D3" k "%s is not a value after the row" name
       in
       List.iter (fun nm -> zero nm "VIS of the core is 0 only without readback (W4-G)") [ "VIS_PREV"; "RBE1"; "RBE2" ];
       for c = 0 to 2 do
         let p = sp "core%d." c in
         List.iter (fun nm -> zero (p ^ nm) "INIT, MODE: W4-E and chapter 8") [ "INIT_HOLD"; "MODE" ];
         List.iter (fun nm -> zero (p ^ nm) "bit-engine input of the core: W4-F") [ "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP"; "PIDREG" ];
         (match get ex1 (p ^ "CFG.0x01") with
          | Some x when x land 0x10 <> 0 -> fail "D3" k "%sCFG.0x01 has T_SRC = 1 (T counts NCO ticks: W4-E)" p
          | _ -> ());
         (match get ex1 (p ^ "CFG.0x08") with
          | Some x when x land 0x3 <> 0 -> fail "D3" k "%sCFG.0x08 has TX_EN or RX_EN (bit engine: W4-F)" p
          | _ -> ());
         match get ex1 (p ^ "CFG.0x00") with
         | Some x when x land 0xC00 <> 0 -> fail "D3" k "%sCFG.0x00 has AUTOPULL or AUTOPUSH (block sources of OUTB/INB: W4-F)" p
         | _ -> ()
       done;
       before := ex1)
    t.S.rows;
  (* used core (README section 3, ruling 21): a core that some OP (of a type other than 5) addresses; with
     --min-retire > 0 at least one *)
  let used = List.filter (fun c -> units.(c)) [ 0; 1; 2 ] in
  if min_retire > 0 && used = [] then fail "D6" (-1) "no OP addresses a core, so no core can retire the %d instructions required" min_retire;
  List.iter (fun c -> if retire.(c) < min_retire then fail "D6" (-1) "core%d retires %d instructions, fewer than %d" c retire.(c) min_retire)
    used;
  { rows = Array.length t.S.rows; retire; trap; issued = List.sort compare (Hashtbl.fold (fun k v a -> (k, v) :: a) issued []) }

let stats_text st =
  let a3 x = sp "%d,%d,%d" x.(0) x.(1) x.(2) in
  sp "rows=%d retire=%s trap=%s issued=%s" st.rows (a3 st.retire) (a3 st.trap)
    (if st.issued = [] then "-" else String.concat "," (List.map (fun (c, k) -> sp "%s:%d" c k) st.issued))

(* ------------------------------------------------------------------ random programs and host traffic (D-rnd) *)

type g = { b : B.b; s : Model.t; rng : Random.State.t; mutable nrows : int }

let g_cycle ?op g = B.cycle ?op g.b; ignore (Model.step g.s ~v:0 ?op ()); g.nrows <- g.nrows + 1

let g_reset g ~low =
  B.reset ~low g.b;
  for _ = 1 to low + 2 do ignore (Model.step g.s ~rst:true ()) done;
  g.nrows <- g.nrows + low + 2

let g_goto g c = while g.s.Model.counter < c do g_cycle g done
let rint g n = Random.State.int g.rng n
let chance g p = Random.State.float g.rng 1.0 < p
let pick g l = List.nth l (rint g (List.length l))

let wpick g l =
  let tot = List.fold_left (fun a (w, _) -> a +. w) 0. l in
  let r = Random.State.float g.rng tot in
  let rec go acc = function
    | [ (_, x) ] -> x
    | (w, x) :: tl -> if r < acc +. w then x else go (acc +. w) tl
    | [] -> invalid_arg "wpick"
  in
  go 0. l

type kind = K_ldi | K_alu | K_mov | K_ext | K_set | K_evt | K_evtw | K_jmp | K_djnz | K_wait0 | K_waitp | K_waitt | K_pull | K_push | K_cfgw | K_assert | K_fail | K_nop | K_ill | K_park

let size = function K_djnz | K_waitt -> 3 | K_waitp | K_cfgw -> 2 | _ -> 1

let kinds =
  [ (8., K_ldi); (10., K_alu); (6., K_mov); (3., K_ext); (5., K_set); (4., K_evt); (1., K_evtw); (8., K_jmp); (4., K_djnz); (2., K_wait0); (3., K_waitp);
    (4., K_waitt); (4., K_pull); (4., K_push); (4., K_cfgw); (3., K_assert); (0.7, K_fail); (2., K_nop); (0.8, K_ill); (0.5, K_park) ]

(* illegal words with D[15] = 1 (their next-address path never reads TICKP); checked against Decode below *)
let illegal_words = [ 0xFFFF; 0xC100; 0xC200; 0xC380; 0xC700; 0xCB00; 0xCC00; 0xCD00; 0xD007; 0xD080; 0xE000; 0xF5A5 ]

(* the firmware-writable configuration addresses used by CFGW (isa 2.15.3) without NCO_PER (0x02, 0x03: scope rule D4) *)
let fw_addrs = [ 0x00; 0x01; 0x04; 0x05; 0x06; 0x08; 0x09; 0x0A; 0x0B; 0x0C; 0x0D; 0x0E ]

(* the per-core addresses the host writes (isa 2.15.3), again without NCO_PER, and without CORE_OPT 0x15: whether
   HALT_ON_DIV halts depends on the chip divergence latch (isa 3.14.5 L2363), which is outside the W4-D blocks *)
let host_addrs = [ 0x00; 0x01; 0x04; 0x05; 0x06; 0x08; 0x09; 0x0A; 0x0B; 0x0C; 0x0D; 0x0E; 0x10; 0x11; 0x12; 0x13; 0x14; 0x18; 0x19 ]

(* values that keep the scope rules: SHIFT_CTL without AUTOPULL/AUTOPUSH, T_CFG with T_SRC = 0 and k_T <= 3, BE_CTL
   without TX_EN/RX_EN, BE_PINS without DIFF/PKT_MODE, SHADOW_A without LEARN *)
let cfg_value g ~len a =
  match a with
  | 0x00 -> rint g 0x10000 land lnot 0x0C00
  | 0x01 -> rint g 4
  | 0x06 -> rint g 0x100
  | 0x08 -> rint g 0x20 land 0x1C
  | 0x10 ->
    if chance g 0.4 then 0xFF00
    else
      let ws = rint g len in
      let we = ws + rint g (len - ws) in
      (we lsl 8) lor ws
  | 0x11 -> List.fold_left (fun acc k -> acc lor ((if chance g 0.05 then 13 else rint g 13) lsl (4 * k))) 0 [ 0; 1; 2; 3 ]
  | 0x12 | 0x13 | 0x18 -> rint g 16
  | 0x14 -> rint g 64
  | 0x15 -> rint g 2
  | _ -> rint g 0x10000

(* a one-word instruction without control flow; [keep_x]: does not write X (DJNZ bodies) *)
let simple_word g ~keep_x =
  match rint g 6 with
  | 0 -> ldi_y (rint g 0x800)
  | 1 -> alu (rint g 4) (if keep_x then 1 else rint g 2) (rint g 0x400)
  | 2 ->
    let m = 1 + rint g 15 in
    set (rint g 3) m (rint g 16 land m)
  | 3 -> evts (1 + rint g 255)
  | 4 -> mov ((if keep_x then 1 else 0) + rint g (if keep_x then 4 else 5)) (rint g 6)
  | _ -> nop

(* WAIT conditions without TICKP (c = 0): TXNE, RXNF, ALWAYS, XZ, YZ, XNEY, UNDERRUN, OVERRUN, TOUT, EV0-7, rarely
   EDGE, CHG and the pin conditions (VIS is 0 in scope D) *)
let wait_cond g =
  let c =
    wpick g
      [ (3., 1); (2., 2); (2., 5); (1., 6); (1., 7); (1., 8); (1., 21); (1., 22); (1., 23); (3., 24 + rint g 8); (0.5, 3); (0.5, 4); (0.5, 9 + rint g 8) ]
  in
  let o = if c = 3 then 2 * rint g 8 else if c = 4 then 1 + rint g 15 else 0 in
  (c, o)

let block_words g starts addr k =
  let tgt () = starts.(rint g (Array.length starts)) in
  let slot () = if chance g 0.3 then jmp 5 (tgt ()) else simple_word g ~keep_x:false in
  let ss () = if chance g 0.25 then Some (rint g 16) else None in
  match k with
  | K_ldi -> [ ldi (rint g 4) (rint g 0x800) ]
  | K_alu -> [ alu (rint g 4) (rint g 2) (rint g 0x400) ]
  | K_mov -> [ mov (rint g 5) (rint g 6) ]
  | K_ext -> [ ext (rint g 2) (rint g 16) ]
  | K_set ->
    let m = 1 + rint g 15 in
    [ set (rint g 3) m (rint g 16 land m) ]
  | K_evt -> [ (if chance g 0.5 then evts else evtc) (1 + rint g 255) ]
  | K_evtw -> [ evtw (1 + rint g 255) ]
  | K_jmp -> [ jmp ~inv:(chance g 0.4) (5 + rint g 27) (tgt ()) ]
  | K_djnz -> [ ldi_x (1 + rint g 5); simple_word g ~keep_x:true; djnz (addr + 1) ]
  | K_wait0 ->
    let c, o = wait_cond g in
    [ wait ~inv:(chance g 0.3) c 0 o ]
  | K_waitp ->
    let c, o = wait_cond g in
    [ wait ~inv:(chance g 0.3) c 2 o; slot () ]
  | K_waitt ->
    let c, o = wait_cond g in
    [ ldi_tr (rint g 13); wait ~inv:(chance g 0.3) c 1 o; slot () ]
  | K_pull -> [ pullpush ~push:false (rint g 4) (ss ()) ]
  | K_push -> [ pullpush ~push:true (rint g 4) (ss ()) ]
  | K_cfgw ->
    let a = pick g fw_addrs and gr = rint g 2 in
    [ ldi gr (cfg_value g ~len:1 a land 0x7FF); cfgw gr a ]
  | K_assert -> [ assert_ ~inv:(chance g 0.3) (5 + rint g 27) (rint g 64) ]
  | K_fail -> [ assert_ ~inv:true 5 (rint g 64) ]
  | K_nop -> [ nop ]
  | K_ill -> [ pick g illegal_words ]
  | K_park -> [ park ]

let allowed_classes = [ "JMP"; "WAIT"; "ASSERT"; "LDI"; "ALU"; "DJNZ"; "PULLPUSH"; "EVTW"; "EVTS"; "EVTC"; "SETV"; "SETD"; "SETX"; "EXT"; "MOV"; "CFGW" ]

(* the generator's own check of every word: a W4-D class, or illegal with D[15] = 1; no c = 0 (TICKP) *)
let check_word w =
  let d = Decode.decode w in
  let cls = Decode.class_name d in
  let ok = if Decode.is_legal w then List.mem cls allowed_classes && not (w land 0x8000 = 0 && (w lsr 8) land 0x1F = 0) else w land 0x8000 <> 0 in
  if not ok then failwith (sp "dv2 generator bug: word 0x%04X (%s) is outside the W4-D subset" w cls)

let gen_program g =
  let nblk = 25 + rint g 40 in
  let ks = Array.init nblk (fun i -> if i = nblk - 1 then K_jmp else wpick g kinds) in
  let starts = Array.make nblk 0 in
  let a = ref 0 in
  Array.iteri (fun i k -> starts.(i) <- !a; a := !a + (if i = nblk - 1 then 1 else size k)) ks;
  let words =
    List.concat
      (Array.to_list
         (Array.mapi
            (fun i k ->
               let ws = if i = nblk - 1 then [ jmp 5 0 ] else block_words g starts starts.(i) k in
               if List.length ws <> (if i = nblk - 1 then 1 else size k) then failwith "dv2 generator bug: block size";
               ws)
            ks))
  in
  List.iter check_word words;
  Array.of_list words

type hs = {
  progs : int array array; used : int list; halted_since : int array; delay : int array;
  stl : int array;  (* consecutive cycles in which the core has been stalling *)
  thr : int array;  (* after that many, the host unblocks it *)
}

let is_halted g n = g.s.Model.cores.(n).Model.run = Model.Halted
let rxn g n = List.length g.s.Model.cores.(n).Model.rxf
let txn g n = List.length g.s.Model.cores.(n).Model.txf

(* the host OP that releases a core stalled on the word w (PULL: a host PUSH; PUSH: a POP; EVTW and WAIT EVx: the
   event bits; WAIT TXNE / RXNF: a PUSH / POP); otherwise, or sometimes, STOP *)
let unblock g n w =
  let d = Decode.decode w in
  let depth = g.s.Model.b.Model.fifo_depth in
  if chance g 0.25 then stop n
  else
    match d with
    | Decode.Pull _ when txn g n = 0 -> B.push n (rint g 0x10000)
    | Decode.Push _ when rxn g n >= depth -> B.pop n
    | Decode.Evtw { m } -> B.wevt ~set:m ~clr:0
    | Decode.Wait { c; _ } when c >= 24 -> B.wevt ~set:(1 lsl (c - 24)) ~clr:0
    | Decode.Wait { c = 1; _ } when txn g n < depth -> B.push n (rint g 0x10000)
    | Decode.Wait { c = 2; _ } when rxn g n > 0 -> B.pop n
    | _ -> stop n

(* after a chip reset: scrub, slow NCO, programs, an optional SHIFT_CTL, START of every used core *)
let setup_chip g h =
  g_goto g 256;
  List.iter (fun n -> List.iter (fun op -> g_cycle ~op g) (slow_nco n)) h.used;
  List.iter (fun n -> Array.iteri (fun pc w -> g_cycle ~op:(B.wprog n pc w) g) h.progs.(n)) h.used;
  List.iter (fun n -> if chance g 0.5 then g_cycle ~op:(B.wcfg n 0x00 (cfg_value g ~len:1 0x00)) g) h.used;
  List.iter (fun n -> g_cycle ~op:(start n) g) h.used;
  Array.fill h.halted_since 0 3 (-1)

let host_op g h =
  let c = g.s.Model.counter in
  List.iter (fun n -> if is_halted g n then (if h.halted_since.(n) < 0 then h.halted_since.(n) <- c) else h.halted_since.(n) <- -1) h.used;
  List.iter (fun n -> if (not (is_halted g n)) && g.s.Model.cores.(n).Model.stalling then h.stl.(n) <- h.stl.(n) + 1 else h.stl.(n) <- 0) h.used;
  let stuck = List.filter (fun n -> h.stl.(n) >= h.thr.(n)) h.used in
  match List.filter (fun n -> h.halted_since.(n) >= 0 && c - h.halted_since.(n) >= h.delay.(n)) h.used with
  | n :: _ ->
    (* a halted core is restarted; first, sometimes, at another PC (a trapped core would trap again, isa 3.14.5) *)
    if chance g 0.3 then Some (B.wreg n 3 (rint g (Array.length h.progs.(n))))
    else begin
      h.delay.(n) <- 2 + rint g 40;
      h.halted_since.(n) <- -1;
      Some (if chance g 0.2 then stepop n else start n)
    end
  | [] when stuck <> [] ->
    let n = List.hd stuck in
    h.stl.(n) <- 0;
    h.thr.(n) <- 4 + rint g 40;
    Some (match g.s.Model.cores.(n).Model.dout with Some w -> unblock g n w | None -> stop n)
  | [] ->
    if not (chance g 0.12) then None
    else begin
      let n = pick g h.used in
      let running = not (is_halted g n) in
      let len = Array.length h.progs.(n) in
      let w b x = if b then x else 0. in
      let choices =
        [ (w running 1.0, `Stop); (0.15, `Reset); (2.0, `Wreg); (w (not running) 0.6, `Wpc); (0.8, `Flag); (2.5, `Push); ((if rxn g n > 0 then 2.0 else 0.2), `Pop);
          (1.5, `Wevt); (1.5, `Wcfg); (w (not running) 0.4, `Wprog); (w running 0.2, `Start_rej) ]
        |> List.filter (fun (x, _) -> x > 0.)
      in
      Some
        (match wpick g choices with
         | `Stop -> stop n
         | `Reset -> creset n
         | `Wreg -> B.wreg n (rint g 3) (if chance g 0.9 then rint g 40 else rint g 0x10000)
         | `Wpc -> B.wreg n 3 (rint g len)
         | `Flag -> B.wreg n 4 (rint g 8)
         | `Push -> B.push n (rint g 0x10000)
         | `Pop -> B.pop n
         | `Wevt ->
           let set = rint g 256 and clr = rint g 256 in
           B.wevt ~set:(if set lor clr = 0 then 1 else set) ~clr
         | `Wcfg ->
           let a = pick g host_addrs in
           B.wcfg n a (cfg_value g ~len a)
         | `Wprog -> B.wprog n (rint g len) (simple_word g ~keep_x:false)
         | `Start_rej -> start n)
    end

(* one random stimulus; [seed] and [attempt] fix every choice (OCaml 5.3 Random, image protoemu-hdl:w1-locked) *)
let gen_rnd ~set ~cores ~seed ~rows ~attempt =
  let used = if cores = 1 then [ 0 ] else [ 0; 1; 2 ] in
  let rng = Random.State.make [| seed; attempt; cores; 0x44563252 |] in
  let b =
    B.create
      ~sources:
        [ sp "dv2 D-rnd %s seed=%d attempt=%d cores=%d target_rows=%d (docs/plans/w4-d-v2/README.md 4.2)" set seed attempt cores rows;
          "random W4-D programs (isa 4.1.4 classes JMP WAIT ASSERT LDI ALU DJNZ PULLPUSH EVTW EVTS EVTC SET* EXT MOV CFGW, illegal words) and random host OPs; V = 0" ]
      ()
  in
  let g = { b; s = Model.create ~build:S.w4w5_build (); rng; nrows = 0 } in
  let progs = Array.init 3 (fun n -> if List.mem n used then gen_program g else [||]) in
  let h =
    { progs; used; halted_since = Array.make 3 (-1); delay = Array.init 3 (fun _ -> 2 + rint g 40); stl = Array.make 3 0;
      thr = Array.init 3 (fun _ -> 4 + rint g 40) }
  in
  let mid = if seed mod 2 = 0 then Some (rows * 55 / 100) else None in
  g_reset g ~low:1;
  setup_chip g h;
  let mid_done = ref false in
  while g.nrows < rows do
    match mid with
    | Some m when (not !mid_done) && g.nrows >= m ->
      mid_done := true;
      g_reset g ~low:(1 + rint g 2);
      setup_chip g h
    | _ -> g_cycle ?op:(host_op g h) g
  done;
  B.to_stim b

(* ------------------------------------------------------------------ D-dir gap stimuli (core bench round 2) *)

(* Added 2026-11-21 by the core bench round 2 (role 乙, main-session ruling 23; docs/plans/w4-d-v2/README.md 4.3):
   directed stimuli for the planted RTL defects that survived D-dir in round 1 (README 8.7). New files with new names
   at the end of the manifest; they are not members of [singles], so the stimuli of rounds 1 (dir1, the triples
   d3-tri-*, dir3, rnd1, rnd3) are byte-identical. Each scenario states the corner it is written for; dv2.exe gen
   checks every corner on the model's run of the generated stimulus (corner_check) and fails the generation when a
   corner is not met, so a timing slip cannot leave a stimulus that misses its corner.

   - pull_ignores_txne (hw/README.md 15.9.6 "PULL writes its destination also when the TX FIFO is empty"): with
     NOSTALL (SHIFT_CTL bit 12) a PULL on an empty TX FIFO retires with UNDERRUN and changes neither the destination
     nor OSR_CNT (isa 4.11 L3139-3160, 3.7.3 L1964-1969). The RTL's head word on an empty FIFO is the stale storage
     word mem[rd] (hw/README.md 15.9.2: show-ahead head mem[rd]; registers reset 0; a pop advances rd, entries keep
     their bits); each PULL here has a destination different from that word. Without NOSTALL the PULL stalls; the
     stall cycles of a PULL whose destination differs from the stale word are a further case.
   - reset_keeps_evt (hw/README.md 15.8 "EVTS/EVTC of the reset cycle not discarded"): a per-core RESET OP accepted in
     the retire cycle of EVTS (EVT bit 0 clear before) and of EVTC (bit 1 set before by a host write-event OP); the
     reset discards both (isa 3.14.7 L2393-2400), so EVT is unchanged.
   - stalling_on_trap (hw/README.md 15.8 "stalling set at the end of a trap cycle that matches a stall term"): a trap
     on EVTW m = 0 (illegal, its stall term set, isa 4.21 L3615, 5.8), PC written while halted, START: the core runs
     on from the refetch. Written to show the case; the defect has no effect that a run can see: a trap halts the
     core (hw/README.md 15.2 row 4), stalling holds while halted and the refetch clears it before the next execute
     row (15.2; MAPPING.md: "while a core is HALTED the bit holds its value unused (the refetch clears it)").
   - jk_swapped: no stimulus. J and K need VIS <> 0 (isa 2.9.2), VIS comes from V and VIS_PREV, and scope D has
     V = 0 in every row (rule D1) and VIS_PREV in L_D; left for the full-chip runs (README 8.7). *)

type corner = {
  cw : string;  (* what the corner is, for the error message *)
  ccore : int;
  cand : (string -> int option) -> Model.mon -> bool;  (* a candidate row, from the export before the row *)
  cok : (string -> int option) -> (string -> int option) -> Model.mon -> bool;  (* the corner holds in that row *)
}

(* at least one row of the model's run meets each corner *)
let corner_check name (t : S.t) corners =
  let s = Model.create ~build:t.S.build () in
  let met = Array.make (List.length corners) false in
  let get ex n = match List.assoc_opt n ex with Some (Model.V x) -> Some x | _ -> None in
  let before = ref (Model.export s) in
  Array.iter
    (fun (r : S.row) ->
       let is_reset = r.S.rst <> S.Run in
       let ex0 = !before in
       let o = Model.step s ~rst:is_reset ~v:r.S.v ?op:r.S.op () in
       let ex1 = Model.export s in
       if not is_reset then
         List.iteri
           (fun i c ->
              let m = o.Model.mons.(c.ccore) in
              if (not met.(i)) && c.cand (get ex0) m && c.cok (get ex0) (get ex1) m then met.(i) <- true)
           corners;
       before := ex1)
    t.S.rows;
  List.iteri (fun i c -> if not met.(i) then failwith (sp "%s: no row meets the corner \"%s\" (core %d)" name c.cw c.ccore)) corners

let dout_is c w get = get (sp "core%d.DOUT" c) = Some w
let pull_r r = pullpush ~push:false r None
let dest_name = function 0 -> "OSR" | 1 -> "X" | 2 -> "Y" | _ -> "TR"

(* a retiring NOSTALL PULL of register r on an empty TX FIFO whose destination differs from [stale] *)
let pull_empty_retire c r stale =
  { cw = sp "PULL %s retires on an empty TX FIFO (NOSTALL), %s <> stale word 0x%04X" (dest_name r) (dest_name r) stale; ccore = c;
    cand = (fun get m -> m.Model.issue && dout_is c (pull_r r) get);
    cok =
      (fun get get1 m ->
         m.Model.retire && get (sp "core%d.TXF.COUNT" c) = Some 0
         && (match get (sp "core%d.%s" c (dest_name r)) with Some d -> d <> stale | None -> false)
         && get1 (sp "core%d.%s" c (dest_name r)) = get (sp "core%d.%s" c (dest_name r))) }

(* a stall cycle of PULL r on an empty TX FIFO whose destination differs from [stale] *)
let pull_empty_stall c r stale =
  { cw = sp "PULL %s stalls on an empty TX FIFO, %s <> stale word 0x%04X" (dest_name r) (dest_name r) stale; ccore = c;
    cand = (fun get m -> m.Model.stall && dout_is c (pull_r r) get);
    cok =
      (fun get _ _ ->
         get (sp "core%d.TXF.COUNT" c) = Some 0
         && match get (sp "core%d.%s" c (dest_name r)) with Some d -> d <> stale | None -> false) }

(* the accepted per-core RESET of core c in the execute row of [w] (RUN, DOUT = w); [evt_ok] on EVT before *)
let reset_in_exec c w what evt_ok =
  { cw = sp "per-core RESET in the retire cycle of %s" what; ccore = c;
    cand = (fun get _ -> dout_is c w get && get (sp "core%d.RUN" c) = Some 2 && get (sp "core%d.INIT_HOLD" c) = Some 0);
    cok =
      (fun get get1 _ ->
         (* the reset row: PC 0 and RUN HALTED after it, EVT unchanged (discarded) *)
         get1 (sp "core%d.RUN" c) = Some 0 && get1 (sp "core%d.PC" c) = Some 0 && get "EVT" = get1 "EVT"
         && match get "EVT" with Some e -> evt_ok e | None -> false) }

let trap_on c w =
  { cw = sp "trap on 0x%04X" w; ccore = c; cand = (fun get m -> m.Model.trap && dout_is c w get); cok = (fun _ _ _ -> true) }

let retire_of c w what =
  { cw = sp "%s retires" what; ccore = c; cand = (fun get m -> m.Model.retire && dout_is c w get); cok = (fun _ _ _ -> true) }

let gap_stale = 0xA5A0 (* the first of the eight words of gap-pull-empty-stale; mem[0] after the eight pops *)

(* (scenario, corners on core c) *)
let gaps : (sc * (int -> corner list)) list =
  [ ( sc "gap-pull-empty-fresh" "new" "-"
        "NOSTALL: PULL X, Y, TR, OSR on an empty TX FIFO that was never written (stale head mem[0] = 0); each destination loaded non-zero by LDI first: all four keep their values, UNDERRUN"
        "4.11 L3139-3160; 3.7.3 L1964-1969; 4.6 L2915-2942; 2.12 L1059"
        [ ldi_x 0x555; ldi_y 0x2AA; ldi_tr 0x0F0; ldi_osr 0x1E1; pull_r 1; pull_r 2; pull_r 3; pull_r 0; park ]
        ~setup:[ (fun n -> B.wcfg n 0x00 0x1000) ] ~tail:10,
      fun c -> List.map (fun r -> pull_empty_retire c r 0) [ 1; 2; 3; 0 ] );
    ( sc "gap-pull-empty-stale" "new" "-"
        "NOSTALL: eight host pushes (0xA5A0..0xA5A7), eight PULL Y drain the TX FIFO (read pointer back at 0, stale head mem[0] = 0xA5A0), then PULL X, TR, OSR, Y on the empty FIFO: all keep their values, UNDERRUN"
        "4.11 L3139-3160; 3.7.3 L1964-1969; 2.11 L1034-1057"
        (List.init 8 (fun _ -> pull_r 2) @ [ pull_r 1; pull_r 3; pull_r 0; pull_r 2; park ])
        (* tail 16 (was 10, round 2): START in row T, refetch T+1, one instruction per row from T+2 (NOSTALL), so
           the twelfth PULL issues in T+13; with 10 idle rows the run ended in T+10 after PULL X, and the corners of
           PULL TR, OSR and Y were never reached (DGEN ERROR, W4 chip V2 round 1 runs a1-a3, main-session ruling 36) *)
        ~setup:((fun n -> B.wcfg n 0x00 0x1000) :: List.init 8 (fun i n -> B.push n (gap_stale + i))) ~tail:16,
      fun c -> List.map (fun r -> pull_empty_retire c r gap_stale) [ 1; 3; 0; 2 ] );
    ( sc "gap-pull-empty-stall" "new" "-"
        "PULL Y takes the one pushed word 0x3C3C (stale head mem[1] = 0), LDI X 0x555, PULL X stalls on the empty TX FIFO (X kept), STOP abandons it, host PUSH 0x5A5A, START: PULL X takes 0x5A5A"
        "4.11 L3115-3160; 3.14.4 L2341-2353; 3.7.1 L1934"
        [ pull_r 2; ldi_x 0x555; pull_r 1; ldi_y 1; park ]
        ~setup:[ (fun n -> B.push n 0x3C3C) ] ~timed:[ (0, start); (8, stop); (9, fun n -> B.push n 0x5A5A); (10, start) ] ~tail:8,
      fun c -> [ pull_empty_stall c 1 0; retire_of c (pull_r 1) "PULL X (after the restart)" ] );
    ( sc "gap-reset-evts" "new" "-" "per-core RESET OP in the retire cycle of EVTS #1 (EVT bit 0 clear): the reset discards the set, EVT stays 0"
        "3.14.7 L2393-2400; 4.12 L3176-3207" [ nop; evts 0x01; park ] ~timed:[ (0, start); (3, creset) ] ~tail:8,
      fun c -> [ reset_in_exec c (evts 0x01) "EVTS #1" (fun e -> e land 1 = 0) ] );
    ( sc "gap-reset-evtc" "new" "-"
        "host write-event OP sets EVT bit 1, then a per-core RESET OP in the retire cycle of EVTC #2: the reset discards the clear, EVT bit 1 stays 1"
        "3.14.7 L2393-2400; 4.12 L3176-3207; 3.7.4 L1970" [ nop; evtc 0x02; park ]
        ~setup:[ (fun _ -> B.wevt ~set:2 ~clr:0) ] ~timed:[ (0, start); (3, creset) ] ~tail:8,
      fun c -> [ reset_in_exec c (evtc 0x02) "EVTC #2" (fun e -> e land 2 <> 0) ] );
    ( sc "gap-trap-stall-restart" "new" "-"
        "trap on EVTW m = 0 (illegal, stall term set), PC := 2 while halted, START: refetch, LDI X and LDI Y retire (the stall register after the trap is never used)"
        "4.21 L3615-3643; 3.14.5 L2354; 2.15.5 L1310-1324; 3.14.2 L2320" [ nop; evtw 0; ldi_x 1; ldi_y 2; park ]
        ~timed:[ (0, start); (5, fun n -> B.wreg n 3 2); (6, start) ] ~tail:8,
      fun c -> [ trap_on c (evtw 0); retire_of c (ldi_x 1) "LDI X 1 after the restart" ] ) ]

(* the three-core gap stimulus: gap-reset-evts on core 0, gap-pull-empty-fresh on core 1, gap-reset-evtc on core 2 *)
let gap_tri_members () =
  let f id = match List.find_opt (fun ((x : sc), _) -> x.id = id) gaps with Some g -> g | None -> invalid_arg id in
  [| f "gap-reset-evts"; f "gap-pull-empty-fresh"; f "gap-reset-evtc" |]

(* ------------------------------------------------------------------ the sets and the manifest *)

type entry = { set : string; name : string; cores : int; kind : string; seed : string; min_retire : int; src : string; stim : S.t }

let rnd_rows = 10000
let rnd_seeds = [ 1; 2; 3; 4 ]
let rnd_min_retire = 200

let rnd_entry ~set ~cores ~seed =
  let rec go attempt =
    if attempt >= 20 then failwith (sp "%s seed %d: no attempt out of 20 meets the scope rules" set seed);
    let t = gen_rnd ~set ~cores ~seed ~rows:rnd_rows ~attempt in
    match check_stim ~cores ~min_retire:rnd_min_retire t with
    | _ -> (t, attempt)
    | exception Fail (rule, k, d) ->
      prerr_endline (sp "dv2: %s seed %d attempt %d rejected by %s row %d: %s" set seed attempt rule k d);
      go (attempt + 1)
  in
  let t, attempt = go 0 in
  { set; name = sp "%s-s%d" (if cores = 1 then "r1" else "r3") seed; cores; kind = "rnd"; seed = string_of_int seed; min_retire = rnd_min_retire;
    src = sp "dv2-rnd:attempt=%d" attempt; stim = t }

let rotate i (a : 'a array) = Array.init 3 (fun k -> a.((k + i) mod 3))

let all_entries () =
  let dir1 =
    List.map (fun (x : sc) -> { set = "dir1"; name = "d1-" ^ x.id; cores = 1; kind = "dir"; seed = "-"; min_retire = 0; src = x.src ^ ":" ^ x.test; stim = B.to_stim (lay_single x) }) singles
    @ [ { set = "dir1"; name = "d1-run-chip-reset"; cores = 1; kind = "dir"; seed = "-"; min_retire = 0; src = tc 118 ^ ":run.chip_reset_mid_run"; stim = B.to_stim (chip_reset_mid_run ()) };
        (let p = "tools/modelrun/test/fixtures/reject.txt" in
         { set = "dir1"; name = "d1-mr-reject"; cores = 1; kind = "dir"; seed = "-"; min_retire = 0; src = p; stim = Lockstep.Conv.of_modelrun ~build:S.w4w5_build p }) ]
  in
  let sa = Array.of_list singles in
  let ns = Array.length sa in
  let ntri = (ns + 2) / 3 in
  let tris =
    List.init ntri (fun i ->
        let mem = rotate i [| sa.((3 * i) mod ns); sa.((3 * i + 1) mod ns); sa.((3 * i + 2) mod ns) |] in
        let name = sp "d3-tri-%02d" (i + 1) in
        let b, stag = lay_triple name mem in
        { set = "dir3"; name; cores = 3; kind = "dir"; seed = "-"; min_retire = 0;
          src = sp "tri:%s@%d+%s@%d+%s@%d" mem.(0).id stag.(0) mem.(1).id stag.(1) mem.(2).id stag.(2); stim = B.to_stim b })
  in
  let dir3 =
    List.map (fun (name, src, b) -> { set = "dir3"; name; cores = 3; kind = "dir"; seed = "-"; min_retire = 0; src; stim = B.to_stim b }) (natives ())
    @ [ (let p = "tools/modelrun/test/fixtures/export.txt" in
         { set = "dir3"; name = "d3-mr-export"; cores = 3; kind = "dir"; seed = "-"; min_retire = 0; src = p; stim = Lockstep.Conv.of_modelrun ~build:S.w4w5_build p }) ]
    @ tris
  in
  let rnd1 = List.map (fun seed -> rnd_entry ~set:"rnd1" ~cores:1 ~seed) rnd_seeds in
  let rnd3 = List.map (fun seed -> rnd_entry ~set:"rnd3" ~cores:3 ~seed) rnd_seeds in
  (* round 2 (2026-11-21, README 4.3): the gap stimuli, after every stimulus of round 1, each checked for its corners *)
  let gap1 =
    List.map
      (fun ((x : sc), corners) ->
         let name = "d1-" ^ x.id in
         let stim = B.to_stim (lay_single x) in
         corner_check name stim (corners 0);
         { set = "dir1"; name; cores = 1; kind = "dir"; seed = "-"; min_retire = 0; src = "gap:" ^ x.id; stim })
      gaps
  in
  let gap3 =
    let mem = gap_tri_members () in
    let name = "d3-gap-tri-01" in
    let b, stag = lay_triple name (Array.map fst mem) in
    let stim = B.to_stim b in
    corner_check name stim (List.concat (List.init 3 (fun k -> (snd mem.(k)) k)));
    [ { set = "dir3"; name; cores = 3; kind = "dir"; seed = "-"; min_retire = 0;
        src = sp "gaptri:%s@%d+%s@%d+%s@%d" (fst mem.(0)).id stag.(0) (fst mem.(1)).id stag.(1) (fst mem.(2)).id stag.(2); stim } ]
  in
  dir1 @ dir3 @ rnd1 @ rnd3 @ gap1 @ gap3

let cmd_gen dir =
  (try Sys.mkdir dir 0o755 with Sys_error _ -> ());
  let es = all_entries () in
  let buf = Buffer.create 4096 in
  Buffer.add_string buf
    "# W4-D V2 run sets, written by test/lockstep/d/dv2.exe gen (docs/plans/w4-d-v2/README.md section 4).\n\
     # Columns: set name cores kind seed rows md5 min_retire source. md5 = OCaml Digest of the .stim file.\n";
  List.iter
    (fun e ->
       let f = Filename.concat dir (e.name ^ ".stim") in
       S.write f e.stim;
       let md5 = Digest.to_hex (Digest.file f) in
       let rows = Array.length e.stim.S.rows in
       Buffer.add_string buf (sp "%s %s %d %s %s %d %s %d %s\n" e.set e.name e.cores e.kind e.seed rows md5 e.min_retire e.src);
       print_endline (sp "DGEN %s set=%s rows=%d md5=%s" e.name e.set rows md5))
    es;
  Out_channel.with_open_bin (Filename.concat dir "sets.txt") (fun oc -> Out_channel.output_string oc (Buffer.contents buf));
  print_endline (sp "DGEN OK %d stimuli" (List.length es))

(* ------------------------------------------------------------------ planted out-of-scope stimuli (rule cases) *)

let bad_cases () =
  let mk ?(nco = true) ?(core = 0) prog ops =
    let b = B.create ~sources:[ "dv2 bad: a planted rule case (docs/plans/w4-d-v2/README.md 5.2)" ] () in
    B.reset b;
    B.goto b 256;
    if nco then List.iter (fun op -> B.cycle ~op b) (slow_nco core);
    load b core [ (0, prog) ];
    if prog <> [] then B.cycle ~op:(start core) b;
    List.iter (fun f -> f b) ops;
    B.idle b 12;
    B.to_stim b
  in
  let op o b = B.cycle ~op:o b and idle k b = B.idle b k and vrow v b = B.cycle ~v b in
  [ ("bad-d1-v", 1, 0, "D1", mk [ park ] [ idle 5; vrow 0x0001 ]);
    ("bad-d2-chip-op", 1, 0, "D2", mk [ park ] [ op (B.wcfg 3 0x03 0x0001) ]);
    ("bad-d2-mode", 1, 0, "D2", mk [] [ op (B.ctrl 0 6) ]);
    ("bad-d2-pkt-mode", 1, 0, "D2", mk [] [ op (B.wcfg 0 0x13 0x0020) ]);
    ("bad-d3-t-src", 1, 0, "D3", mk [ park ] [ op (B.wcfg 0 0x01 0x0010) ]);
    ("bad-d3-autopull", 1, 0, "D3", mk [ park ] [ op (B.wcfg 0 0x00 0x0400) ]);
    ("bad-d3-tx-en", 1, 0, "D3", mk [ park ] [ op (B.wcfg 0 0x08 0x0001) ]);
    ("bad-d4-outb", 1, 0, "D4", mk [ 0xC400; park ] []);
    ("bad-d4-ctl", 1, 0, "D4", mk [ 0xD104; park ] []);
    ("bad-d4-init", 1, 0, "D4", mk [ 0xD304; park ] []);
    ("bad-d4-anchor", 1, 0, "D4", mk [ nop; 0x4510; park ] []);
    ("bad-d4-wait-tick", 1, 0, "D4", mk ~nco:false [ nop; 0x4000; park ] []);
    ("bad-d4-trap-tickp", 1, 0, "D4", mk ~nco:false [] [ op (start 0) ]);
    ("good-d4-trap-slow-nco", 1, 0, "PASS", mk [] [ op (start 0) ]);
    ("bad-d6-core1-op", 1, 0, "D6", mk [ park ] [ op (B.push 1 0x0001) ]);
    ("bad-d6-retire", 1, 5, "D6", mk [ park ] []);
    ("bad-d6-one-core", 3, 0, "D6", mk [ ldi_x 1; park ] []);
    ("good-plain", 1, 2, "PASS", mk [ ldi_x 1; ldi_y 2; park ] []) ]

let cmd_bad dir =
  (try Sys.mkdir dir 0o755 with Sys_error _ -> ());
  let cs = bad_cases () in
  let buf = Buffer.create 1024 in
  Buffer.add_string buf "# name cores min_retire expected (dv2.exe bad)\n";
  List.iter
    (fun (name, cores, minr, exp, t) ->
       S.write (Filename.concat dir (name ^ ".stim")) t;
       Buffer.add_string buf (sp "%s %d %d %s\n" name cores minr exp))
    cs;
  Out_channel.with_open_bin (Filename.concat dir "bad.txt") (fun oc -> Out_channel.output_string oc (Buffer.contents buf));
  print_endline (sp "DBAD OK %d cases" (List.length cs))

(* ------------------------------------------------------------------ selftest of check_stim's D6 (W4 checker fixes)
   2026-11-21, main-session ruling 21 (docs/plans/2026-11-19-w4-progress.md), README section 3 as changed in fc7f99f;
   written before the change. In-process stimuli with stated verdicts: the OP part of D6 at the row of the first OP to
   core 1 or 2 (D1/D2 anywhere in the text first), "used core" = a core some OP addresses (type 5 aside), at least
   one used core when --min-retire > 0. The row of a placed OP is the builder's next row (counter + 3 after the one
   reset with low = 1), checked against the built stimulus. Prints "DV2-SELFTEST OK|WRONG <case>: ..." per case and
   "DV2-SELFTEST SUMMARY cases=N ok=A wrong=W", "DV2-SELFTEST RESULT PASS|FAIL"; exit 0 only on PASS. *)

type st_want = W_pass | W_fail of string * int * string (* rule, row, a substring of the detail *)

let selftest () =
  let ok = ref 0 and wrong = ref 0 in
  let placed = ref [] in
  let mkb () =
    placed := [];
    let b = B.create ~sources:[ "dv2 selftest (W4 checker fixes, ruling 21)" ] () in
    B.reset b; B.goto b 256; b
  in
  let prog b core words = List.iter (fun op -> B.cycle ~op b) (slow_nco core); load b core [ (0, words) ]; B.cycle ~op:(start core) b in
  let put b o = let k = cnt b + 3 in placed := (k, `Op o) :: !placed; B.cycle ~op:o b; k in
  let put_v b v = let k = cnt b + 3 in placed := (k, `V v) :: !placed; B.cycle ~v b; k in
  let fin b = B.idle b 12; B.to_stim b in
  let good = [ ldi_x 1; ldi_y 2; park ] in
  let want_text = function W_pass -> "PASS" | W_fail (r, k, d) -> sp "FAIL %s row %d (detail with %S)" r k d in
  let case name cores min_retire (t : S.t) want =
    let misplaced =
      List.filter
        (fun (k, w) ->
           k >= Array.length t.S.rows
           || (match w with `Op o -> t.S.rows.(k).S.op <> Some o | `V v -> t.S.rows.(k).S.v <> v))
        !placed
    in
    let got, good_ =
      if misplaced <> [] then (sp "setup: row %s does not hold the placed OP or V" (String.concat "," (List.map (fun (k, _) -> string_of_int k) misplaced)), false)
      else
        match check_stim ~cores ~min_retire t with
        | st -> (sp "PASS %s" (stats_text st), want = W_pass)
        | exception Fail (rule, k, d) ->
          ( sp "FAIL %s row %d: %s" rule k d,
            match want with
            | W_fail (r, k', sub) ->
              r = rule && k' = k
              && (sub = "" || (let n = String.length sub and m = String.length d in
                               let rec at i = i + n <= m && (String.sub d i n = sub || at (i + 1)) in at 0))
            | W_pass -> false )
        | exception e -> (sp "exception %s" (Printexc.to_string e), false)
    in
    if good_ then begin incr ok; print_endline (sp "DV2-SELFTEST OK %s: %s" name got) end
    else begin incr wrong; print_endline (sp "DV2-SELFTEST WRONG %s: expected %s; got %s" name (want_text want) got) end
  in
  (* each case: build the stimulus (the rows of the placed OPs are noted), then judge it against the expectation
     computed from those rows *)
  let rcase name cores min_retire (build : B.b -> int list) (want : int array -> st_want) =
    let b = mkb () in
    let ks = Array.of_list (build b) in
    let t = fin b in
    case name cores min_retire t (want ks)
  in
  (* ---- the OP part of D6: the row of the first OP to core 1 or 2 *)
  rcase "st-d6-1c-push-core1" 1 0 (fun b -> prog b 0 [ park ]; B.idle b 5; [ put b (B.push 1 0x0001) ]) (fun k -> W_fail ("D6", k.(0), "core 1 or core 2"));
  rcase "st-d6-1c-wcfg-core2-late" 1 0 (fun b -> prog b 0 good; B.idle b 40; [ put b (B.wcfg 2 0x02 0x0001) ]) (fun k -> W_fail ("D6", k.(0), "core 1 or core 2"));
  rcase "st-d6-1c-two-ops-first" 1 0
    (fun b -> prog b 0 [ park ]; let k1 = put b (B.wreg 2 0 0x0005) in B.idle b 7; let k2 = put b (B.push 1 0x0002) in [ k1; k2 ])
    (fun k -> W_fail ("D6", k.(0), "core 1 or core 2"));
  rcase "st-d6-1c-op-before-retire" 1 5 (fun b -> prog b 0 [ park ]; B.idle b 3; [ put b (B.pop 1) ]) (fun k -> W_fail ("D6", k.(0), "core 1 or core 2"));
  (* ---- D1 and D2 anywhere in the text come first *)
  rcase "st-d2-after-d6-op" 1 0
    (fun b -> prog b 0 [ park ]; let k1 = put b (B.push 1 0x0001) in B.idle b 5; let k2 = put b (B.wcfg 3 0x03 0x0001) in [ k1; k2 ])
    (fun k -> W_fail ("D2", k.(1), "chip unit"));
  rcase "st-d1-after-d6-op" 1 0
    (fun b -> prog b 0 [ park ]; let k1 = put b (B.push 2 0x0001) in B.idle b 3; let k2 = put_v b 0x0001 in [ k1; k2 ])
    (fun k -> W_fail ("D1", k.(1), "V = 0001"));
  rcase "st-d2-control" 1 0 (fun b -> prog b 0 [ park ]; [ put b (B.wcfg 3 0x03 0x0001) ]) (fun k -> W_fail ("D2", k.(0), "chip unit"));
  (* ---- used core = a core some OP addresses *)
  rcase "st-d6-3c-cores-1-2" 3 2 (fun b -> prog b 1 good; prog b 2 good; []) (fun _ -> W_pass);
  rcase "st-d6-3c-cores-0-2" 3 2 (fun b -> prog b 0 good; prog b 2 good; []) (fun _ -> W_pass);
  rcase "st-d6-3c-all-core2-short" 3 2 (fun b -> prog b 0 good; prog b 1 good; prog b 2 [ park ]; []) (fun _ -> W_fail ("D6", -1, "core2 retires"));
  rcase "st-d6-3c-cores-1-2-core1-short" 3 2 (fun b -> prog b 1 [ park ]; prog b 2 good; []) (fun _ -> W_fail ("D6", -1, "core1 retires"));
  rcase "st-d6-3c-one-core" 3 0 (fun b -> prog b 0 [ ldi_x 1; park ]; []) (fun _ -> W_fail ("D6", -1, "address 1 core"));
  rcase "st-d6-1c-good" 1 2 (fun b -> prog b 0 good; []) (fun _ -> W_pass);
  rcase "st-d6-1c-short" 1 5 (fun b -> prog b 0 good; []) (fun _ -> W_fail ("D6", -1, "core0 retires"));
  (* ---- no OP at all: with --min-retire > 0 at least one core must be used *)
  rcase "st-d6-1c-no-op-min1" 1 1 (fun b -> B.idle b 20; []) (fun _ -> W_fail ("D6", -1, "retire"));
  rcase "st-d6-3c-no-op-min1" 3 1 (fun b -> B.idle b 20; []) (fun _ -> W_fail ("D6", -1, "0 core(s)"));
  rcase "st-d6-1c-no-op-min0" 1 0 (fun b -> B.idle b 20; []) (fun _ -> W_pass);
  print_endline (sp "DV2-SELFTEST SUMMARY cases=%d ok=%d wrong=%d" (!ok + !wrong) !ok !wrong);
  print_endline (sp "DV2-SELFTEST RESULT %s" (if !wrong = 0 && !ok > 0 then "PASS" else "FAIL"));
  exit (if !wrong = 0 && !ok > 0 then 0 else 1)

let cmd_check path cores min_retire =
  match S.read path with
  | exception S.Bad m -> print_endline (sp "DSCOPE ERROR: %s: %s" path m); exit 2
  | exception Sys_error m -> print_endline (sp "DSCOPE ERROR: %s" m); exit 2
  | t -> (
      match check_stim ~cores ~min_retire t with
      | st -> print_endline (sp "DSCOPE PASS %s %s" path (stats_text st)); exit 0
      | exception Fail (rule, k, d) -> print_endline (sp "DSCOPE FAIL %s: %s row %d: %s" path rule k d); exit 1)

let () =
  let usage () =
    print_endline "usage: dv2.exe gen OUTDIR | check STIM --cores 1|3 [--min-retire N] | bad OUTDIR | selftest";
    exit 2
  in
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (try cmd_gen dir with e -> print_endline ("DGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad"; dir ] -> (try cmd_bad dir with e -> print_endline ("DBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "selftest" ] -> (try selftest () with Stdlib.Exit -> () | e -> print_endline ("DV2-SELFTEST RESULT FAIL: " ^ Printexc.to_string e); exit 2)
  | "check" :: path :: rest ->
    let rec opts c m = function
      | [] -> (c, m)
      | "--cores" :: x :: r -> opts (int_of_string_opt x) m r
      | "--min-retire" :: x :: r -> opts c (int_of_string_opt x) r
      | _ -> usage ()
    in
    (match opts None (Some 0) rest with
     | Some ((1 | 3) as c), Some m -> (try cmd_check path c m with Stdlib.Exit -> () | e -> print_endline ("DSCOPE ERROR: " ^ Printexc.to_string e); exit 2)
     | _ -> usage ())
  | _ -> usage ()
