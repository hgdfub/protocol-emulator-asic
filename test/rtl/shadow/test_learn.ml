(* W6-B2 V1 Cyclesim tests of LEARN (isa.md at tag s13-w5a: §8.10 L7602-L7707, §2.4 L775-L801, §4.9 L3020-L3066,
   §8.6.2 L7305-L7314, §8.6.3 L7319-L7392; rd RD-22, RD-110, RD-116, RD-117; interface hw/README-shadow.md section 9)
   through Boundary.circuit's ports (M, OP bus) and named registers. No expected value is computed by an RTL module: every
   value is a literal worked out from the spec text in the comments. Every wait has a cycle bound and fails at it; every
   other check is at a fixed cycle.

   Timing (isa §8.6.1 L7300-L7302, as W6-B1's chip tests): VIS[v] = M[v] in the same cycle (VPIN_IN = 0x3210); a slot
   with reference cycle t holds A = k in cycle t+k; with E = 1, L = 2: W0 = λ − E = 2, W1 = λ + L = 5, so LEARN_SAMPLE is
   in cycle t+5 and the learned write and the LEARN insert are visible in cycle t+6 (L7627-L7648). One instruction
   retires per cycle (NOP = JMP NEVER). Engine cases: NCO period P cycles (NCO_PER_L = P·256, isa L1244 "16.8"); the
   program starts with WAIT TICK, which retires in y+1 for the first tick y (TICKP(y+1) = 1, §4 WAIT TICK L2791), so the
   next instruction retires in y+2; the tick that takes an OUTB retiring before y+P is x = y+P, checked on the node
   core0_tick in that cycle.

   usage: test_learn.exe GROUP [good|VARIANT]
     direct    learn OUTB on a direct vpin: no OSR, OSR_CNT or TX FIFO access, never blocks, no UNDERRUN, side-set;
               the slot window (ACCEPT, EXTRA), LEARN_SAMPLE at t+λ+L, out[v] and the LEARN insert at t+λ+L+1; RD-116;
               ldrop; the §2.4 rows for INB and CTL CLR_ISR; RD-110 (STOP OP in the sample cycle)
     noeffect  the excepted OUTB (transmit vpin with DIFF = 1 or PKT_MODE = 1), LEARN = 1 in DRIVE, core1 in the
               0b001 build: as with LEARN = 0 (these hold on W6-B1's code too; planted defects show them red)
     engine    engine learn: REQ written at the slot start; cleared at the sample, by an overlap, by a CHECK 1 -> 0
               write, by a switch-MODE OP, by a per-core RESET OP, kept by a SHADOW_A write that keeps CHECK[VP_A];
               start after clear; routing by VP_A and REQ at the sample with a BE_PINS write in between; RD-117; the
               learn register (written at the sample, consumed at the next tick as the receive line sample with NRZI
               and destuffing, discarded when engine learn no longer holds); no vpin latch write by the engine
     x111      SHD_PRESENT 0b111: core1's own LEARN
   VARIANT = a planted defect of the list [planted] below (Shadow.Variant.planted_learn through
   Core_units.Variants.shd, the W6-B2 Core.Variant values through Core_units.Variants.core, the W6-B2 Engine.Variant
   values through Boundary.Variant.Engine), each on the groups listed with it: must FAIL. *)

open Sh_util
module R = Protoemu_rtl

(* ---- the bench (helpers as in test_shadow.ml, W6-B1) ---- *)

type bsim =
  { bs : sim
  ; mutable ext : int (* M: VIS[i] = M[i] for i < 5 *)
  ; mutable k : int
  }

let core_variants : R.Core_units.Variants.t option ref = ref None
let boundary_variant : R.Boundary.Variant.t option ref = ref None
let good () = Option.is_none !core_variants && Option.is_none !boundary_variant

(* OP encodings (isa A.8: type, addr = unit << 8 | low, data) *)
let op_wprog n pc w = 0, (n lsl 8) lor pc, w
let op_cfg u a d = 1, (u lsl 8) lor a, d
let op_ctrl u sub = 2, (u lsl 8) lor sub, 0
let op_push u d = 3, u lsl 8, d
let op_run n = op_ctrl n 1
let op_stop n = op_ctrl n 2
let op_reset n = op_ctrl n 4
let op_to_drive n = op_ctrl n 5
let op_to_shadow n = op_ctrl n 6

(* instruction words (isa §4 encodings and their examples) *)
let nop = 0x2500 (* JMP NEVER *)
let jmp_self pc = 0x0500 lor pc (* JMP ALWAYS *)
let outb ?ss v = 0xC400 lor (v lsl 5) lor (match ss with None -> 0 | Some s -> 0x10 lor s) (* 110001000vvessss *)
let inb v = 0xC500 lor (v lsl 5) (* 110001010vvessss *)
let ss_out v b = (v lsl 2) lor b (* side-set s: [3:2] vpin, [1] kind (0 OUT, 1 OE), [0] level *)
let ss_oe v b = (v lsl 2) lor 2 lor b
let ldi_osr n = 0x9800 lor n (* LDI OSR, #n: 100rrnnnnnnnnnnn, r = 3 (L2951: LDI OSR, #0x1FE = 0x99FE) *)
let setd m v = 0xC900 lor (m lsl 4) lor v
let wait_tick = 0x4000 (* L2828 *)
let clr_isr = 0xD104 (* L3408 *)

let bound_inputs = [ "rst_sync_n"; "ext"; "op_valid"; "op_type"; "op_addr"; "op_data" ]

let bcyc ?op ?(f = fun _ -> ()) t =
  set t.bs "ext" 13 t.ext;
  (match op with
   | None -> set t.bs "op_valid" 1 0
   | Some (ty, addr, data) ->
     set t.bs "op_valid" 1 1;
     set t.bs "op_type" 3 ty;
     set t.bs "op_addr" 10 addr;
     set t.bs "op_data" 16 data);
  before t.bs;
  f (Printf.sprintf "%s R+%d" t.bs.tag t.k);
  edge t.bs;
  t.k <- t.k + 1
;;

let skip t n = for _ = 1 to n do bcyc t done

let boot ?(params = R.Params.w4_w5) tag =
  let bs =
    make ~tag ~good:(good ()) ~inputs:bound_inputs (R.Boundary.circuit ?variant:(!boundary_variant) ?core_variants:(!core_variants) ~params ())
  in
  let t = { bs; ext = 0; k = 0 } in
  set bs "op_valid" 1 0;
  module_reset bs;
  let n = ref 0 in
  while !n < 300 && (incr n; bcyc t; get bs "busy" = 1) do () done;
  check (get bs "busy" = 0) "%s: scrub not done within 300 cycles" tag;
  t
;;

let nd t n = node t.bs n
let show l = String.concat " " (List.map string_of_int l)
let latch t = List.map (fun f -> nd t ("chip_latch_" ^ f)) [ "kind"; "core"; "vpin"; "expected"; "observed"; "err"; "code" ]
let pin_state t n v = List.map (fun f -> nd t (Printf.sprintf "core%d_shd_%d_%s" n v f)) [ "k"; "y"; "a" ]
let retires t n pc () = nd t (Printf.sprintf "core%d_retire" n) = 1 && nd t (Printf.sprintf "core%d_pc" n) = pc

(* one OP that must be accepted (chip_op_reject is the rejection strobe of the OP's cycle) *)
let op_ok ?(want_reject = false) t op =
  bcyc t ~op ~f:(fun what ->
    check (nd t "chip_op_reject" = b2i want_reject) "%s: OP (%d, 0x%x, 0x%x) %s" what
      (let a, _, _ = op in a) (let _, b, _ = op in b) (let _, _, c = op in c)
      (if want_reject then "accepted, expected rejected" else "rejected"))
;;

let load t n words = List.iteri (fun pc w -> op_ok t (op_wprog n pc w)) words

(* run without OPs until [cond] holds before an edge (at most [bound] cycles); returns in the cycle after *)
let wait_for t ~bound ~what cond =
  let found = ref false and n = ref 0 in
  while (not !found) && !n < bound do
    incr n;
    set t.bs "ext" 13 t.ext;
    set t.bs "op_valid" 1 0;
    before t.bs;
    if cond () then found := true;
    edge t.bs;
    t.k <- t.k + 1
  done;
  check !found "%s %s: not seen within %d cycles" t.bs.tag what bound
;;

(* core n: VPIN_IN = 0x3210 (vpin v reads M[v]), E = 1, L = 2, the engine and shift configuration, SHADOW_A = CHECK
   | LEARN << 4, then (unless ~drive) SHADOW *)
let setup ?(n = 0) ?(shift = 0) ?(be_ctl = 0) ?(be_fmt = 0) ?(be_pins = 0) ?(nco = 0) ?(drive = false) t ~check ~learn =
  op_ok t (op_cfg n 0x11 0x3210);
  op_ok t (op_cfg n 0x19 ((2 lsl 8) lor 1));
  op_ok t (op_cfg n 0x00 shift);
  op_ok t (op_cfg n 0x08 be_ctl);
  op_ok t (op_cfg n 0x0D be_fmt);
  op_ok t (op_cfg n 0x13 be_pins);
  if nco > 0 then op_ok t (op_cfg n 0x02 nco);
  op_ok t (op_cfg n 0x18 (check lor (learn lsl 4)));
  if not drive then op_ok t (op_to_shadow n)
;;

let tick_here t what = check (nd t "core0_tick" = 1) "%s: no tick of core 0 in this cycle (test timing)" what

(* the common direct program: the learn OUTB at pc 0 (retire cycle t), NOPs, a JMP to itself *)
let direct_prog ?ss () = (outb ?ss 0 :: List.init 10 (fun _ -> nop)) @ [ jmp_self 11 ]

(* ================================================================================================ *)
(* group direct                                                                                     *)

let group_direct () =
  (* D1 (L7611-L7623, L7627-L7648; §4.9 step 1; RD-22): AUTOPULL = 1, OSR_CNT = 0, TX FIFO empty, NOSTALL = 0: an
     ordinary OUTB stalls (§4.9 L3024-L3025); the learn OUTB vp0 retires (never blocks), reads no OSR (OSR, OSR_CNT
     stay 0, no UNDERRUN) and writes no latch; its side-set vp1.OUT = 1 applies. Slot t: K = LRN, Y = 0, A = 1 in t+1.
     M[0] rises in t+3 (A = 3 in [W0, W1] = [2, 5], Y = 0): ACCEPT, Y := 1, no report. Sample in t+5 (A = 5): ℓ =
     s(t+5) = 1. In t+6: out[0] = 1 (learned write), ISR = 1, ISR_CNT = 1 (LEARN insert, LSB first), K = NONE, no
     divergence event, no OVERRUN *)
  (let t = boot "direct D1" in
   load t 0 (direct_prog ~ss:(ss_out 1 1) ());
   setup t ~shift:0x0400 ~check:1 ~learn:1;
   op_ok t (op_run 0);
   wait_for t ~bound:20 ~what:"the learn OUTB at pc 0 retires (it never blocks)" (retires t 0 0);
   bcyc t ~f:(fun w ->
     check (nd t "core0_osr" = 0 && nd t "core0_osr_cnt" = 0) "%s: OSR %d OSR_CNT %d, expected 0 0 (no OSR access)" w
       (nd t "core0_osr") (nd t "core0_osr_cnt");
     check (nd t "core0_underrun" = 0) "%s: UNDERRUN set by a learn OUTB" w;
     check (nd t "core0_out" = 2) "%s: out latches 0x%x, expected 0x2 (side-set vp1.OUT = 1, vp0 not written)" w
       (nd t "core0_out");
     check (pin_state t 0 0 = [ 5; 0; 1 ]) "%s: pin 0 (K Y A) = %s, expected LRN 0 1" w (show (pin_state t 0 0)));
   bcyc t;
   t.ext <- 1;
   bcyc t;
   bcyc t ~f:(fun w ->
     check (pin_state t 0 0 = [ 5; 1; 4 ]) "%s: pin 0 = %s, expected LRN 1 4 (ACCEPT at A = 3)" w (show (pin_state t 0 0)));
   bcyc t ~f:(fun w ->
     check (nd t "core0_isr_cnt" = 0) "%s: ISR_CNT %d before the sample edge" w (nd t "core0_isr_cnt"));
   bcyc t ~f:(fun w ->
     check (nd t "core0_isr" = 1 && nd t "core0_isr_cnt" = 1) "%s: ISR 0x%x ISR_CNT %d, expected 0x1 1 (LEARN insert)" w
       (nd t "core0_isr") (nd t "core0_isr_cnt");
     check (nd t "core0_out" = 3) "%s: out 0x%x, expected 0x3 (learned write out[0] = 1)" w (nd t "core0_out");
     check (nd t "core0_shd_0_k" = 0) "%s: pin 0 K %d, expected NONE after the sample" w (nd t "core0_shd_0_k");
     check (nd t "chip_divcnt" = 0) "%s: divcnt %d, expected 0 (ACCEPT is no event)" w (nd t "chip_divcnt");
     check (nd t "core0_overrun" = 0) "%s: OVERRUN set" w));
  (* D1b NOSTALL = 1 with AUTOPULL, OSR_CNT = 0, TX FIFO empty: an ordinary OUTB underruns (UNDERRUN <- 1, §4.9
     L3025-L3027); the learn OUTB never sets UNDERRUN (L7615-L7616) *)
  (let t = boot "direct D1b" in
   load t 0 (direct_prog ());
   setup t ~shift:0x1400 ~check:1 ~learn:1;
   op_ok t (op_run 0);
   wait_for t ~bound:20 ~what:"the learn OUTB retires" (retires t 0 0);
   bcyc t ~f:(fun w ->
     check (nd t "core0_underrun" = 0) "%s: UNDERRUN set by a learn OUTB" w;
     check (pin_state t 0 0 = [ 5; 0; 1 ]) "%s: pin 0 = %s, expected LRN 0 1" w (show (pin_state t 0 0))));
  (* D1c AUTOPULL with a word in the TX FIFO: no autopull, no TX FIFO access (L7615): the word stays, OSR 0 *)
  (let t = boot "direct D1c" in
   load t 0 (direct_prog ());
   setup t ~shift:0x0400 ~check:1 ~learn:1;
   op_ok t (op_push 0 0xBEEF);
   op_ok t (op_run 0);
   wait_for t ~bound:20 ~what:"the learn OUTB retires" (retires t 0 0);
   bcyc t ~f:(fun w ->
     check (get t.bs "tx_count" land 0xF = 1) "%s: core 0 TX count %d, expected 1 (no pop)" w (get t.bs "tx_count" land 0xF);
     check (nd t "core0_osr" = 0 && nd t "core0_osr_cnt" = 0) "%s: OSR 0x%x OSR_CNT %d, expected 0 0" w (nd t "core0_osr")
       (nd t "core0_osr_cnt")));
  (* D2 the window (§8.6.3 step 1 LRN, L7342-L7346): M[0] changes in t+1 (A = 1 < W0 = 2: EXTRA, err = A − λ = −2,
     expected = not s = 0, observed 1; latched), in t+3 (A = 3, Y = 0: ACCEPT, Y := 1) and in t+4 (A = 4, Y = 1: EXTRA,
     err = 1). divcnt 2. ℓ = s(t+5) = 1: ISR = 1 in t+6 *)
  (let t = boot "direct D2" in
   load t 0 (direct_prog ());
   setup t ~check:1 ~learn:1;
   op_ok t (op_run 0);
   wait_for t ~bound:20 ~what:"the learn OUTB retires" (retires t 0 0);
   t.ext <- 1;
   bcyc t;
   bcyc t ~f:(fun w ->
     check (latch t = [ 2; 0; 0; 0; 1; 510; 0 ]) "%s: latch %s, expected EXTRA core 0 vpin 0 exp 0 obs 1 err -2" w
       (show (latch t));
     check (pin_state t 0 0 = [ 5; 0; 2 ]) "%s: pin 0 = %s, expected LRN 0 2 (EXTRA leaves the slot)" w
       (show (pin_state t 0 0)));
   t.ext <- 0;
   bcyc t;
   t.ext <- 1;
   bcyc t ~f:(fun w ->
     check (pin_state t 0 0 = [ 5; 1; 4 ]) "%s: pin 0 = %s, expected LRN 1 4 (ACCEPT at A = 3)" w (show (pin_state t 0 0)));
   bcyc t;
   bcyc t ~f:(fun w ->
     check (nd t "chip_divcnt" = 2) "%s: divcnt %d, expected 2 (the second EXTRA at A = 4)" w (nd t "chip_divcnt");
     check (nd t "core0_isr" = 1 && nd t "core0_isr_cnt" = 1) "%s: ISR 0x%x ISR_CNT %d, expected 0x1 1" w (nd t "core0_isr")
       (nd t "core0_isr_cnt")));
  (* D3 RD-116: TX_EN = 0 with DIFF = 1 (VP_A = 0, VP_B = 1): vp0 is not the engine's transmit vpin (isa L3035), so
     OUTB vp0 is a direct learn OUTB: with AUTOPULL and an empty TX FIFO it retires, K = LRN; ℓ = 0 into ISR in t+6 *)
  (let t = boot "direct D3 RD-116" in
   load t 0 (direct_prog ());
   setup t ~shift:0x0400 ~be_pins:0x14 ~be_ctl:0 ~check:1 ~learn:1;
   op_ok t (op_run 0);
   wait_for t ~bound:20 ~what:"the learn OUTB to VP_A (TX_EN = 0) retires" (retires t 0 0);
   bcyc t ~f:(fun w ->
     check (pin_state t 0 0 = [ 5; 0; 1 ]) "%s: pin 0 = %s, expected LRN 0 1" w (show (pin_state t 0 0));
     check (nd t "core0_osr_cnt" = 0) "%s: OSR_CNT %d" w (nd t "core0_osr_cnt"));
   skip t 4;
   bcyc t ~f:(fun w ->
     check (nd t "core0_isr" = 0 && nd t "core0_isr_cnt" = 1) "%s: ISR 0x%x ISR_CNT %d, expected 0 1 (ℓ = 0 inserted)" w
       (nd t "core0_isr") (nd t "core0_isr_cnt")));
  (* D4 ldrop (L7311-L7314; step 3 L7365-L7366): OUTB vp0, ss vp0.OE = 1: the side-set makes vp0 driven 0 (md Z, mn
     driven 0: LEVEL(0)) in the cycle the learn slot starts: ev = LEVEL, the learn slot is dropped with FW 0x41, err =
     −λ = −3, expected the new level 0, observed 0. In t+1 K = LEVEL, Y = 0, A = 1; no sample and no insert later *)
  (let t = boot "direct D4 ldrop" in
   load t 0 (direct_prog ~ss:(ss_oe 0 1) ());
   setup t ~check:1 ~learn:1;
   op_ok t (op_run 0);
   wait_for t ~bound:20 ~what:"the learn OUTB retires" (retires t 0 0);
   bcyc t ~f:(fun w ->
     check (latch t = [ 3; 0; 0; 0; 0; 509; 0x41 ]) "%s: latch %s, expected FW 0x41 core 0 vpin 0 exp 0 obs 0 err -3" w
       (show (latch t));
     check (pin_state t 0 0 = [ 3; 0; 1 ]) "%s: pin 0 = %s, expected LEVEL 0 1" w (show (pin_state t 0 0)));
   skip t 5;
   bcyc t ~f:(fun w -> check (nd t "core0_isr_cnt" = 0) "%s: ISR_CNT %d, expected 0 (the slot was dropped)" w
                         (nd t "core0_isr_cnt")));
  (* D5 §2.4 L789 and L7645-L7646: INB vp1 retiring in the sample cycle t+5 inserts its bit (M[1] = 1); ℓ (= 0) is
     dropped and OVERRUN <- 1. In t+6: ISR = 1, ISR_CNT = 1, OVERRUN = 1 *)
  (let t = boot "direct D5 INB" in
   load t 0 ((outb 0 :: List.init 4 (fun _ -> nop)) @ [ inb 1; nop; jmp_self 7 ]);
   setup t ~check:1 ~learn:1;
   t.ext <- 2;
   op_ok t (op_run 0);
   wait_for t ~bound:20 ~what:"the learn OUTB retires" (retires t 0 0);
   skip t 4;
   bcyc t ~f:(fun w -> check (retires t 0 5 ()) "%s: INB does not retire in the sample cycle (test timing)" w);
   bcyc t ~f:(fun w ->
     check (nd t "core0_isr" = 1 && nd t "core0_isr_cnt" = 1) "%s: ISR 0x%x ISR_CNT %d, expected 0x1 1 (INB only)" w
       (nd t "core0_isr") (nd t "core0_isr_cnt");
     check (nd t "core0_overrun" = 1) "%s: OVERRUN not set by the dropped learned bit" w));
  (* D6 §2.4 L785, L7646-L7647: CTL CLR_ISR retiring in the sample cycle is applied first and ℓ = 1 becomes the first
     bit of the new word: ISR 0b11 (two INB vp1) -> ISR = 1, ISR_CNT = 1, no OVERRUN *)
  (let t = boot "direct D6 CLR_ISR" in
   load t 0 ([ inb 1; inb 1; outb 0 ] @ List.init 4 (fun _ -> nop) @ [ clr_isr; nop; jmp_self 9 ]);
   setup t ~check:1 ~learn:1;
   t.ext <- 2;
   op_ok t (op_run 0);
   wait_for t ~bound:20 ~what:"the learn OUTB at pc 2 retires" (retires t 0 2);
   bcyc t ~f:(fun w ->
     check (nd t "core0_isr" = 3 && nd t "core0_isr_cnt" = 2) "%s: ISR 0x%x ISR_CNT %d, expected 0x3 2" w (nd t "core0_isr")
       (nd t "core0_isr_cnt"));
   bcyc t;
   t.ext <- 3;
   bcyc t;
   bcyc t;
   bcyc t ~f:(fun w -> check (retires t 0 7 ()) "%s: CLR_ISR does not retire in the sample cycle (test timing)" w);
   bcyc t ~f:(fun w ->
     check (nd t "core0_isr" = 1 && nd t "core0_isr_cnt" = 1) "%s: ISR 0x%x ISR_CNT %d, expected 0x1 1 (clear, then ℓ)" w
       (nd t "core0_isr") (nd t "core0_isr_cnt");
     check (nd t "core0_overrun" = 0) "%s: OVERRUN set" w));
  (* D7 RD-110: a STOP OP in the sample cycle h = t+5: the learned write and the insert still happen at h+1; HALTED *)
  (let t = boot "direct D7 RD-110" in
   load t 0 (direct_prog ());
   setup t ~check:1 ~learn:1;
   op_ok t (op_run 0);
   wait_for t ~bound:20 ~what:"the learn OUTB retires" (retires t 0 0);
   bcyc t;
   bcyc t;
   t.ext <- 1;
   bcyc t;
   bcyc t;
   op_ok t (op_stop 0);
   bcyc t ~f:(fun w ->
     check (nd t "core0_run" = 0) "%s: core 0 not HALTED after the STOP" w;
     check (nd t "core0_isr" = 1 && nd t "core0_isr_cnt" = 1) "%s: ISR 0x%x ISR_CNT %d, expected 0x1 1" w (nd t "core0_isr")
       (nd t "core0_isr_cnt");
     check (nd t "core0_out" land 1 = 1) "%s: out[0] = 0, expected the learned 1" w))
;;

(* ================================================================================================ *)
(* group noeffect                                                                                   *)

(* LDI OSR, #1 at pc 0, OUTB vp0 at pc 1 (retire cycle t), a JMP to itself. As with LEARN = 0 (§4.9): b = OSR[0] = 1,
   OSR -> 0, OSR_CNT 16 -> 15 *)
let osr_prog = [ ldi_osr 1; outb 0; jmp_self 2 ]

let ordinary_outb ?(n = 0) t what ~direct =
  bcyc t ~f:(fun w ->
    let r x = nd t (Printf.sprintf "core%d_%s" n x) in
    check (r "osr" = 0 && r "osr_cnt" = 15) "%s: %s: OSR 0x%x OSR_CNT %d, expected 0 15 (an ordinary OUTB)" w what (r "osr")
      (r "osr_cnt");
    if direct then check (r "out" land 1 = 1) "%s: %s: out[0] = 0, expected b = 1 (direct write)" w what
    else check (r "txhold_value" = 1) "%s: %s: TXHOLD.value %d, expected b = 1" w what (r "txhold_value");
    if n = 0 then check (nd t "core0_shd_0_k" <> 5) "%s: %s: pin 0 K = LRN" w what)
;;

let group_noeffect () =
  (* N1, N2 (L7611-L7613, L7688-L7691): the transmit vpin (VP_A = 0, TX_EN = 1) with DIFF = 1 (VP_B = 1), or with
     PKT_MODE = 1: OUTB vp0 is an ordinary OUTB although CHECK[0] = LEARN = 1 in SHADOW *)
  List.iter
    (fun (name, pins) ->
      let t = boot ("noeffect " ^ name) in
      load t 0 osr_prog;
      setup t ~be_ctl:1 ~be_pins:pins ~check:1 ~learn:1;
      op_ok t (op_run 0);
      wait_for t ~bound:20 ~what:"OUTB retires" (retires t 0 1);
      ordinary_outb t name ~direct:false)
    [ "N1 DIFF", 0x14; "N2 PKT_MODE", 0x20 ];
  (* N3 LEARN = 1 in DRIVE (L7603, L7611: "executed by core0 in SHADOW"): an ordinary OUTB, out[0] <- 1 *)
  (let t = boot "noeffect N3 DRIVE" in
   load t 0 osr_prog;
   setup t ~drive:true ~check:1 ~learn:1;
   op_ok t (op_run 0);
   wait_for t ~bound:20 ~what:"OUTB retires" (retires t 0 1);
   ordinary_outb t "DRIVE" ~direct:true);
  (* N4 core1 in the 0b001 build (L1277: SHADOW_A core0 only; L7603): its SHADOW_A write is rejected; with core0 in
     SHADOW with CHECK[0] = LEARN = 1, core1's OUTB vp0 in SHADOW is an ordinary OUTB *)
  (let t = boot "noeffect N4 core1" in
   load t 1 osr_prog;
   setup t ~check:1 ~learn:1;
   op_ok t (op_cfg 1 0x11 0x3210);
   op_ok t ~want_reject:true (op_cfg 1 0x18 0x11);
   op_ok t (op_to_shadow 1);
   op_ok t (op_run 1);
   wait_for t ~bound:20 ~what:"core 1 OUTB retires" (retires t 1 1);
   ordinary_outb ~n:1 t "core 1" ~direct:true)
;;

(* ================================================================================================ *)
(* group engine                                                                                     *)

(* engine learn (L7649-L7650): SHADOW, LEARN = 1, CHECK[VP_A] = 1, TX_EN = 1, PKT_MODE = DIFF = 0; VP_A = 0 *)
let eng_setup ?(be_ctl = 1) ?(be_fmt = 0) ?(nco = 0x0800) ?(check = 1) t =
  setup t ~be_ctl ~be_fmt ~nco ~check ~learn:1

(* run [prog] (WAIT TICK at pc 0) and return in cycle y+2 *)
let eng_run t prog =
  load t 0 prog;
  op_ok t (op_run 0);
  wait_for t ~bound:40 ~what:"WAIT TICK retires" (retires t 0 0)
;;

let learn_regs t = List.map (fun f -> nd t ("core0_learn_" ^ f)) [ "req"; "lvl"; "valid" ]

(* E1: [WAIT TICK; LDI OSR, #1; OUTB vp0 (y+3); JMP]. The OUTB is a learn OUTB on the transmit vpin (L7619-L7623):
   no OSR access (OSR 1, OSR_CNT 16 kept), TXHOLD valid with VALUE kept (0). The data slot at x = y+8 is a learn slot on
   VP_A with t = x (L7651-L7652): REQ <- 1 at x+1 (L7680), TXHOLD consumed, no vpin latch write: with NRZI_EN = 1
   DRIVE would emit the toggled level 1 and set NRZI_ST (L7655-L7657). M[0] rises in x+3: ℓ = 1; sample in x+5
   routes to the learn register (VP_A = 0, REQ = 1; L7684-L7687): in x+6 learn register (1, valid), REQ = 0 (cleared at
   the sample), no ISR insert, out[0] = 1 (learned write, L7636-L7639). The next tick x' = x+8 consumes it as the line
   sample (L7658-L7665): NRZI off: d = 1; NRZI on: d = not (1 xor NRZI_ST 0) = 0; NRZI_ST <- 1; a data bit (STUFF_EN
   0): RXBIT <- d and a LEARN insert of d; valid <- 0. TXHOLD is empty at x': no learn slot, REQ stays 0 *)
let e1 ~nrzi =
  let t = boot (if nrzi then "engine E1 NRZI" else "engine E1") in
  eng_setup t ~be_ctl:(if nrzi then 5 else 1);
  eng_run t [ wait_tick; ldi_osr 1; outb 0; jmp_self 3 ];
  bcyc t;
  bcyc t ~f:(fun w -> check (retires t 0 2 ()) "%s: OUTB not retiring in y+3 (test timing)" w);
  bcyc t ~f:(fun w ->
    check (nd t "core0_osr" = 1 && nd t "core0_osr_cnt" = 16) "%s: OSR 0x%x OSR_CNT %d, expected 0x1 16 (no OSR read)" w
      (nd t "core0_osr") (nd t "core0_osr_cnt");
    check (nd t "core0_txhold_valid" = 1 && nd t "core0_txhold_value" = 0) "%s: TXHOLD valid %d value %d, expected 1 0" w
      (nd t "core0_txhold_valid") (nd t "core0_txhold_value"));
  skip t 3;
  bcyc t ~f:(fun w -> tick_here t w);
  bcyc t ~f:(fun w ->
    check (learn_regs t = [ 1; 0; 0 ]) "%s: learn REQ LVL VALID = %s, expected 1 0 0" w (show (learn_regs t));
    check (pin_state t 0 0 = [ 5; 0; 1 ]) "%s: pin 0 = %s, expected LRN 0 1 (engine learn slot)" w (show (pin_state t 0 0));
    check (nd t "core0_txhold_valid" = 0) "%s: TXHOLD not consumed" w;
    check (nd t "core0_out" = 0) "%s: out 0x%x, expected 0 (the engine writes no latch)" w (nd t "core0_out");
    check (nd t "core0_nrzi_st" = 0) "%s: NRZI_ST %d, expected 0 (no transmit encoding)" w (nd t "core0_nrzi_st"));
  bcyc t;
  t.ext <- 1;
  skip t 2;
  bcyc t ~f:(fun w ->
    check (pin_state t 0 0 = [ 5; 1; 5 ]) "%s: pin 0 = %s, expected LRN 1 5 (sample cycle)" w (show (pin_state t 0 0)));
  bcyc t ~f:(fun w ->
    check (learn_regs t = [ 0; 1; 1 ]) "%s: learn REQ LVL VALID = %s, expected 0 1 1" w (show (learn_regs t));
    check (nd t "core0_isr_cnt" = 0) "%s: ISR_CNT %d, expected 0 (routed to the learn register)" w (nd t "core0_isr_cnt");
    check (nd t "core0_out" = 1) "%s: out 0x%x, expected 0x1 (learned write)" w (nd t "core0_out"));
  bcyc t;
  bcyc t ~f:(fun w -> tick_here t w);
  bcyc t ~f:(fun w ->
    let d = if nrzi then 0 else 1 in
    check (nd t "core0_rxbit" = d) "%s: RXBIT %d, expected %d" w (nd t "core0_rxbit") d;
    check (nd t "core0_isr" = d && nd t "core0_isr_cnt" = 1) "%s: ISR 0x%x ISR_CNT %d, expected %d 1 (LEARN insert)" w
      (nd t "core0_isr") (nd t "core0_isr_cnt") d;
    check (nd t "core0_learn_valid" = 0) "%s: learn register not consumed" w;
    check (nd t "core0_nrzi_st" = 1) "%s: NRZI_ST %d, expected 1 (receive: NRZI_ST <- the sample)" w (nd t "core0_nrzi_st");
    check (nd t "core0_learn_req" = 0 && nd t "core0_shd_0_k" = 0) "%s: REQ %d K %d, expected 0 0 (hold slot)" w
      (nd t "core0_learn_req") (nd t "core0_shd_0_k"))
;;

(* E1 up to x+1 (REQ = 1, slot pending), [prog] with the OUTB in y+2 *)
let e_pending ?(prog = [ wait_tick; outb 0; jmp_self 2 ]) name =
  let t = boot ("engine " ^ name) in
  eng_setup t;
  eng_run t prog;
  skip t 6;
  bcyc t ~f:(fun w -> tick_here t w);
  bcyc t ~f:(fun w ->
    check (nd t "core0_learn_req" = 1) "%s: REQ %d, expected 1 after the slot start" w (nd t "core0_learn_req"));
  t
;;

let group_engine () =
  e1 ~nrzi:false;
  e1 ~nrzi:true;
  (* E2 order at a tick (L7668-L7672) and stuff slots (L7651): STUFF_EN, run length 1 (STUFF_RUN 0) of value 1,
     inserted 0. x0 = y+8: data slot, learn slot 1; ℓ1 = 1 (M[0] rises in x0+3). x1 = x0+8: the receive side takes ℓ1
     first: a data bit (STUFF_CNT 0 /= 1), RXBIT 1, insert, STUFF_CNT 1; the transmit decision then reads STUFF_CNT = 1
     = N: a stuff slot, a learn slot on VP_A (K = LRN, REQ = 1). ℓ2 = 1 (M[0] stays 1). x2 = x1+8: ℓ2 is a stuff bit
     (STUFF_CNT = N): STUFF_CNT 0, 1 /= STUFF_INSVAL 0: STUFF_ERR, no insert; the transmit side then has STUFF_CNT 0, an
     empty TXHOLD: a hold slot, no learn slot *)
  (let t = boot "engine E2 stuff" in
   eng_setup t ~be_ctl:0x09 ~be_fmt:0x08;
   eng_run t [ wait_tick; outb 0; jmp_self 2 ];
   skip t 6;
   bcyc t ~f:(fun w -> tick_here t w);
   bcyc t ~f:(fun w ->
     check (nd t "core0_learn_req" = 1 && pin_state t 0 0 = [ 5; 0; 1 ]) "%s: REQ %d pin 0 %s, expected 1, LRN 0 1" w
       (nd t "core0_learn_req") (show (pin_state t 0 0)));
   bcyc t;
   t.ext <- 1;
   skip t 5;
   bcyc t ~f:(fun w -> tick_here t w);
   bcyc t ~f:(fun w ->
     check (nd t "core0_stuff_cnt" = 1) "%s: STUFF_CNT %d, expected 1 (receive counts ℓ1 = 1)" w (nd t "core0_stuff_cnt");
     check (nd t "core0_rxbit" = 1 && nd t "core0_isr" = 1 && nd t "core0_isr_cnt" = 1)
       "%s: RXBIT %d ISR 0x%x ISR_CNT %d, expected 1 0x1 1" w (nd t "core0_rxbit") (nd t "core0_isr") (nd t "core0_isr_cnt");
     check (nd t "core0_learn_req" = 1 && pin_state t 0 0 = [ 5; 0; 1 ])
       "%s: REQ %d pin 0 %s, expected 1, LRN 0 1 (the stuff slot is a learn slot)" w (nd t "core0_learn_req")
       (show (pin_state t 0 0)));
   skip t 6;
   bcyc t ~f:(fun w -> tick_here t w);
   bcyc t ~f:(fun w ->
     check (nd t "core0_stuff_cnt" = 0 && nd t "core0_stuff_err" = 1) "%s: STUFF_CNT %d STUFF_ERR %d, expected 0 1" w
       (nd t "core0_stuff_cnt") (nd t "core0_stuff_err");
     check (nd t "core0_isr_cnt" = 1) "%s: ISR_CNT %d, expected 1 (a stuff bit is no insert)" w (nd t "core0_isr_cnt");
     check (nd t "core0_shd_0_k" = 0 && nd t "core0_learn_req" = 0) "%s: K %d REQ %d, expected 0 0 (hold slot)" w
       (nd t "core0_shd_0_k") (nd t "core0_learn_req")));
  (* E3 the REQ clears of L7680-L7683, each by an OP in x+2 (REQ = 1 since x+1); REQ in x+3 *)
  List.iter
    (fun (name, ops, want) ->
      let t = e_pending ("E3 " ^ name) in
      List.iter (fun op -> op_ok t op) ops;
      bcyc t ~f:(fun w -> check (nd t "core0_learn_req" = want) "%s: REQ %d, expected %d" w (nd t "core0_learn_req") want))
    [ "CHECK 1->0", [ op_cfg 0 0x18 0x10 ], 0 (* SHADOW_A: LEARN 1, CHECK[VP_A] 1 -> 0 (§8.2.1) *)
    ; "CHECK kept", [ op_cfg 0 0x18 0x13 ], 1 (* CHECK[1] 0 -> 1, CHECK[VP_A] stays 1: no clear *)
    ; "RESET", [ op_reset 0 ], 0 (* per-core RESET OP (L2407) *)
    ; "STOP, MODE", [ op_stop 0; op_to_drive 0 ], 0 (* STOP keeps it; the switch-MODE OP (needs HALTED) clears *)
    ];
  (let t = e_pending "E3 STOP keeps" in
   op_ok t (op_stop 0);
   bcyc t ~f:(fun w -> check (nd t "core0_learn_req" = 1) "%s: REQ %d, expected 1 (no clear by STOP)" w (nd t "core0_learn_req")));
  (* E3 overlap (L7681-L7682, step 3 L7363-L7364): SETD vp0 = 1 retiring in x+2 drives vp0 (LEVEL(0)) while the learn
     slot is pending (A = 2): FW 0x41 err = A − λ = −1, the slot is dropped, REQ = 0 in x+3 *)
  (let t = e_pending ~prog:([ wait_tick; outb 0 ] @ List.init 7 (fun _ -> nop) @ [ setd 1 1; jmp_self 10 ]) "E3 overlap" in
   bcyc t ~f:(fun w -> check (retires t 0 9 ()) "%s: SETD not retiring in x+2 (test timing)" w);
   bcyc t ~f:(fun w ->
     check (nd t "core0_learn_req" = 0) "%s: REQ %d, expected 0 (overlap drop)" w (nd t "core0_learn_req");
     check (latch t = [ 3; 0; 0; 0; 0; 511; 0x41 ]) "%s: latch %s, expected FW 0x41 err -1" w (show (latch t));
     check (pin_state t 0 0 = [ 3; 0; 1 ]) "%s: pin 0 = %s, expected LEVEL 0 1" w (show (pin_state t 0 0)));
   skip t 2;
   bcyc t ~f:(fun w -> check (nd t "core0_learn_valid" = 0) "%s: learn register written for a dropped slot" w));
  (* E4 start after clear (L7683-L7684): P = 5. OUTB in y+2 -> data slot x = y+5 (learn slot 1); OUTB in y+7 = x+2 ->
     data slot x+5 = the sample cycle of slot 1 (A = 5): the sample clears REQ, the new engine slot writes 1. ℓ1 = 1
     goes to the learn register (REQ = 1 as held in x+5). In x+6: REQ 1, register (1, valid), pin 0 LRN 0 1 *)
  (let t = boot "engine E4 start after clear" in
   eng_setup t ~nco:0x0500;
   eng_run t ([ wait_tick; outb 0 ] @ List.init 4 (fun _ -> nop) @ [ outb 0; jmp_self 7 ]);
   skip t 3;
   bcyc t ~f:(fun w -> tick_here t w);
   bcyc t ~f:(fun w -> check (nd t "core0_learn_req" = 1) "%s: REQ %d, expected 1" w (nd t "core0_learn_req"));
   bcyc t ~f:(fun w -> check (retires t 0 6 ()) "%s: second OUTB not retiring in x+2 (test timing)" w);
   t.ext <- 1;
   bcyc t;
   bcyc t;
   bcyc t ~f:(fun w -> tick_here t w);
   bcyc t ~f:(fun w ->
     check (learn_regs t = [ 1; 1; 1 ]) "%s: learn REQ LVL VALID = %s, expected 1 1 1" w (show (learn_regs t));
     check (pin_state t 0 0 = [ 5; 0; 1 ]) "%s: pin 0 = %s, expected LRN 0 1 (the new slot)" w (show (pin_state t 0 0))));
  (* E5 routing (L7684-L7687): BE_PINS VP_A 0 -> 1 in x+2; at the sample x+5 v = 0 /= VP_A = 1: ℓ = 1 into ISR as a
     direct LEARN insert, the learn register stays empty, REQ is not cleared (the sample is not on the pin that is
     VP_A, L7680-L7681) *)
  (let t = e_pending "E5 routing" in
   op_ok t (op_cfg 0 0x13 0x01);
   t.ext <- 1;
   skip t 3;
   bcyc t ~f:(fun w ->
     check (nd t "core0_isr" = 1 && nd t "core0_isr_cnt" = 1) "%s: ISR 0x%x ISR_CNT %d, expected 0x1 1 (into ISR)" w
       (nd t "core0_isr") (nd t "core0_isr_cnt");
     check (learn_regs t = [ 1; 0; 0 ]) "%s: learn REQ LVL VALID = %s, expected 1 0 0" w (show (learn_regs t));
     check (nd t "core0_out" land 1 = 1) "%s: out[0] = 0, expected the learned 1" w));
  (* E6 RD-117: CHECK[0] 0 -> 1 written in x−1 = y+7: pin 0 START in x, its first processed cycle; the data slot of x
     (an ordinary OUTB in y+2 filled TXHOLD while CHECK[0] = 0) is an engine learn slot (CHECK[VP_A] = 1 as held in
     x): REQ <- 1 although step 0 ignores the event; pin 0 NONE in x+1 (mn = Z) *)
  (let t = boot "engine E6 RD-117" in
   eng_setup t ~check:0;
   eng_run t [ wait_tick; outb 0; jmp_self 2 ];
   skip t 5;
   op_ok t (op_cfg 0 0x18 0x11);
   bcyc t ~f:(fun w ->
     tick_here t w;
     check (pin_state t 0 0 = [ 1; 0; 0 ]) "%s: pin 0 = %s, expected START" w (show (pin_state t 0 0)));
   bcyc t ~f:(fun w ->
     check (nd t "core0_learn_req" = 1) "%s: REQ %d, expected 1 (RD-117)" w (nd t "core0_learn_req");
     check (nd t "core0_shd_0_k" = 0) "%s: pin 0 K %d, expected NONE" w (nd t "core0_shd_0_k")));
  (* E7 discard (L7666-L7667): LEARN 1 -> 0 (CHECK kept) written in x+7, after the learn register took ℓ = 1: at x' =
     x+8 engine learn no longer holds: ℓ discarded (valid 0), no RXBIT, no insert, no NRZI_ST change *)
  (let t = e_pending "E7 discard" in
   t.ext <- 1;
   skip t 4;
   bcyc t ~f:(fun w -> check (nd t "core0_learn_valid" = 1) "%s: learn register not written" w);
   op_ok t (op_cfg 0 0x18 0x01);
   bcyc t ~f:(fun w -> tick_here t w);
   bcyc t ~f:(fun w ->
     check (learn_regs t = [ 0; 1; 0 ] || learn_regs t = [ 0; 0; 0 ]) "%s: learn REQ LVL VALID = %s, expected 0 - 0" w
       (show (learn_regs t));
     check (nd t "core0_rxbit" = 0 && nd t "core0_isr_cnt" = 0 && nd t "core0_nrzi_st" = 0)
       "%s: RXBIT %d ISR_CNT %d NRZI_ST %d, expected 0 0 0 (discarded)" w (nd t "core0_rxbit") (nd t "core0_isr_cnt")
       (nd t "core0_nrzi_st")))
;;

(* ================================================================================================ *)
(* group x111                                                                                       *)

let group_x111 () =
  (* X1 (isa L8339, §8.18): with SHD_PRESENT 0b111 core1 has its own LEARN: D1 on core 1 *)
  let p111 = { R.Params.w4_w5 with R.Params.shd_present = 0b111 } in
  let t = boot ~params:p111 "x111 X1" in
  load t 1 (direct_prog ());
  setup t ~n:1 ~shift:0x0400 ~check:1 ~learn:1;
  op_ok t (op_run 1);
  wait_for t ~bound:20 ~what:"core 1's learn OUTB retires" (retires t 1 0);
  bcyc t ~f:(fun w ->
    check (pin_state t 1 0 = [ 5; 0; 1 ]) "%s: core 1 pin 0 = %s, expected LRN 0 1" w (show (pin_state t 1 0));
    check (nd t "core1_osr_cnt" = 0) "%s: core 1 OSR_CNT %d" w (nd t "core1_osr_cnt"));
  bcyc t;
  t.ext <- 1;
  skip t 3;
  bcyc t ~f:(fun w ->
    check (nd t "core1_isr" = 1 && nd t "core1_isr_cnt" = 1) "%s: core 1 ISR 0x%x ISR_CNT %d, expected 0x1 1" w
      (nd t "core1_isr") (nd t "core1_isr_cnt");
    check (nd t "core1_out" land 1 = 1) "%s: core 1 out[0] = 0, expected the learned 1" w;
    check (nd t "core0_isr_cnt" = 0) "%s: core 0 ISR_CNT %d" w (nd t "core0_isr_cnt"))
;;

(* ================================================================================================ *)

let groups = [ "direct"; "noeffect"; "engine"; "x111" ]

(* planted defects: name -> (groups on which it must FAIL, the defect) *)
type defect =
  | D_shd of R.Shadow.Variant.t
  | D_core of R.Core.Variant.t
  | D_eng of R.Engine.Variant.t

let planted =
  List.map (fun (n, g, v) -> n, ([ g ], D_shd v))
    [ "req_clear_wins", "engine", R.Shadow.Variant.Req_clear_wins (* E4 *)
    ; "req_no_overlap_clear", "engine", R.Shadow.Variant.Req_no_overlap_clear (* E3 overlap *)
    ; "req_check_wr_kept", "engine", R.Shadow.Variant.Req_check_wr_kept (* E3 CHECK 1->0 *)
    ; "req_mode_kept", "engine", R.Shadow.Variant.Req_mode_kept (* E3 STOP, MODE *)
    ; "req_start_needs_run", "engine", R.Shadow.Variant.Req_start_needs_run (* E6 RD-117 *)
    ; "route_req_only", "engine", R.Shadow.Variant.Route_req_only (* E5 *)
    ; "learn_valid_kept", "engine", R.Shadow.Variant.Learn_valid_kept (* E1 *)
    ; "lrn_mask_no_except", "noeffect", R.Shadow.Variant.Lrn_mask_no_except (* N1, N2 *)
    ; "lrn_ignores_mode", "noeffect", R.Shadow.Variant.Lrn_ignores_mode (* N3 *)
    ; "lrn_core0_only", "x111", R.Shadow.Variant.Lrn_core0_only (* X1 *)
    ]
  @ List.map (fun (n, g, v) -> n, ([ g ], D_core v))
      [ "lrn_blocks", "direct", R.Core.Variant.Lrn_blocks (* D1 *)
      ; "lrn_reads_osr", "direct", R.Core.Variant.Lrn_reads_osr (* D1, D1c *)
      ; "lrn_txh_data", "engine", R.Core.Variant.Lrn_txh_data (* E1 *)
      ; "lrn_no_write", "direct", R.Core.Variant.Lrn_no_write (* D1 *)
      ; "lrn_beats_fw", "direct", R.Core.Variant.Lrn_beats_fw (* D5 *)
      ; "lrn_clear_after", "direct", R.Core.Variant.Lrn_clear_after (* D6 *)
      ]
  @ List.map (fun (n, g, v) -> n, ([ g ], D_eng v))
      [ "learn_tx_first", "engine", R.Engine.Variant.Learn_tx_first (* E2 *)
      ; "learn_writes_latch", "engine", R.Engine.Variant.Learn_writes_latch (* E1 NRZI *)
      ; "learn_rx_en", "engine", R.Engine.Variant.Learn_rx_en (* E1 *)
      ; "learn_ignores_off", "engine", R.Engine.Variant.Learn_ignores_off (* E7 *)
      ]

let () =
  let g, v =
    match Sys.argv with
    | [| _; g |] | [| _; g; "good" |] -> g, None
    | [| _; g; v |] -> g, Some v
    | _ -> usage_error "usage: test_learn.exe GROUP [good|VARIANT]  GROUP = %s" (String.concat "|" groups)
  in
  if not (List.mem g groups) then usage_error "test_learn.exe: unknown group %s" g;
  (match v with
   | None -> ()
   | Some v ->
     (match List.assoc_opt v planted with
      | Some (gs, D_shd sv) when List.mem g gs ->
        core_variants := Some { R.Core_units.Variants.good with R.Core_units.Variants.shd = sv }
      | Some (gs, D_core cv) when List.mem g gs ->
        core_variants := Some { R.Core_units.Variants.good with R.Core_units.Variants.core = cv }
      | Some (gs, D_eng ev) when List.mem g gs -> boundary_variant := Some (R.Boundary.Variant.Engine ev)
      | _ -> usage_error "test_learn.exe: group %s takes no planted defect %s" g v));
  start (Printf.sprintf "learn %s %s" g (Option.value ~default:"good" v));
  (match g with
   | "direct" -> group_direct ()
   | "noeffect" -> group_noeffect ()
   | "engine" -> group_engine ()
   | _ -> group_x111 ());
  finish ()
;;
