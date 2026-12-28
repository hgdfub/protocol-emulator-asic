(* Batch b19-shd: SIM bins of area SHD (W6-D2, role 己, 2026-12-02; contract tools/coverage/pred/README.md P.3-P.6,
   brief docs/plans/w6-d2/DISPATCH.md item 1). Written from isa (w6 HEAD, s13-w4a + W4-2 text) 8.2.2 (MODE switch,
   L7065-L7078), 8.4 (model drive state md, model events, the reference cycle t, L7113-L7174), 8.5 (windows,
   L7175-L7293), 8.6 (the per-cycle algorithm, report fields, start of checking, L7294-L7453), 8.9 (latch, L7492-L7601),
   8.10 (LEARN, L7602-L7708) and 8.11.3 (INIT claims, L7735-L7835), without the model's code: the predicates read the
   exported per-pin state core0.SHD.<p>.K|Y|A (isa 8.6.1; MAPPING.md), the divergence events of the row
   (outputs.events, latch priority order) and the ACCEPTs (outputs.accepts).
   This module also holds the helpers and the batch stimuli shared with b20_lrn.ml, b21_lat.ml and the U3 bins of
   b03_run.ml, b09_cls.ml, b14_shift.ml and b15_init.ml (docs/plans/w6-d2/README.md lists every bin).
   Not predicated here (docs/plans/w6-d2/README.md, section "not done / unreachable"): SHD-029, 030, 031, 033 (properties of
   a self-fed pair of runs: one predicate sees one run, README P.3), SHD-028 (the engine OE-release part: the only
   engine OE writer is a packet-mode transmit, isa 6.10.3 L5189-L5190, 8.4.2 L7155; no batch stimulus, round 2 stopped
   it, docs/plans/w6-d2/README.md section 7), SHD-048 and SHD-049 (kind VARIANT, offline shadow, isa 8.17: no batch predicate; OPEN, closed
   on the model alone, model/bins.txt L46-L50; round 1 wrote UNREACHABLE, corrected in round 2, review
   docs/plans/w6-d2-review/review.md section 2). Round 2 status of SHD-028, 032, 040: docs/plans/w6-d2/README.md
   section 7. *)
open Modelrun_model
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

(* test first (README P.6, DISPATCH item 1): the red run r1 registered every new or changed predicate of W6-D2 as a stub
   (no hit; 115 WRONG got=never as predicted, docs/plans/w6-d2/raw/r1-20261202031803.txt); real from then on *)
let real = true (* D2-SWITCH *)
let sw (l : P.pred list) = if real then l else stub l

(* round 2 (review docs/plans/w6-d2-review/review.md, ruling W6-46): the red step of the changed predicates. With
   [r2] false every predicate changed in round 2 is its round-1 form and every predicate new in round 2 is a stub
   (sw2); docs/plans/w6-d2/red/r2.txt states the WRONG lines of that run. The round-1 forms also stay as plants named
   for their defect *)
let r2 = true (* D2R2-SWITCH *)
let sw2 (l : P.pred list) = if r2 then l else stub l

(* ------------------------------------------------------------------ per-pin shadow state (isa 8.6.1) *)
let pins = [ 0; 1; 2; 3 ]
let k_none = 0
let k_start = 1
let k_edge = 2
let k_level = 3
let k_rel = 4
let k_lrn = 5
let k_claim = 6
let k_iclaim = 7
let sn p f = sp "SHD.%d.%s" p f
let kb v p = cb v 0 (sn p "K")
let ka v p = ca v 0 (sn p "K")
let yb v p = cb v 0 (sn p "Y")
let ya v p = ca v 0 (sn p "Y")
let ab v p = cb v 0 (sn p "A")
let aa v p = ca v 0 (sn p "A")
let kis f v p k = f v p = Some k
let pending k = k = Some k_edge || k = Some k_level || k = Some k_rel || k = Some k_lrn
let claimk k = k = Some k_claim || k = Some k_iclaim
let ge o n = match o with Some x -> x >= n | None -> false
let lt o n = match o with Some x -> x < n | None -> false
let le o n = match o with Some x -> x <= n | None -> false

(* MODE (isa 2.14: 0 DRIVE, 1 SHADOW), SHADOW_A (CHECK[3:0], LEARN bit 4), SHADOW_EL (E bits 7:0, L bits 15:8), all as
   held in the cycle; the windows of isa 8.5 / 8.6.3: lambda = 3, W0 = 3 - E, W1 = 3 + L, WC = max(E - 3, 0) *)
let shadow v = cb v 0 "MODE" = Some 1
let check v p = cfg_bit v 0 0x18 p
let learn v = cfg_bit v 0 0x18 4
let e_of v = Option.map (fun x -> x land 0xFF) (cfg v 0 0x19)
let l_of v = Option.map (fun x -> (x lsr 8) land 0xFF) (cfg v 0 0x19)
let w0 e = 3 - e
let w1 l = 3 + l
let wc e = max (e - 3) 0
let el v f = match e_of v, l_of v with Some e, Some l -> f e l | _ -> false
let el55 v = e_of v = Some 5 && l_of v = Some 5

(* a processed cycle of core0 (isa 8.6.2, 8.6.5): SHADOW, core0 running (FETCH or RUN as held; a HALTED row, the START
   row included, is not processed, L7406), not the cycle of a per-core RESET OP of core0 (L7430-L7436) *)
let proc v = live v && shadow v && (run_b v 0 = Some 1 || run_b v 0 = Some 2) && not (reset_op v 0)

(* s(c) = VIS[INSEL[p]](c) (isa 8.6.2) and the change against VIS_PREV *)
let s_of v p = vin v 0 p
let chg v p = match vin v 0 p, vin_prev v 0 p with Some a, Some b -> a <> b | _ -> false

(* model drive state md (isa 8.4.1): push-pull oe ? out : Z, open-drain (VPIN_OD[p]) oe & !out ? 0 : Z; Z is 2 *)
let z = 2
let md od oe out = if od then (if oe && not out then 0 else z) else if oe then (if out then 1 else 0) else z
let md_of v p ~od (o, e) = match o, e with Some o, Some e -> Some (md od (bit e p) (bit o p)) | _ -> None
let od v p = cfg_bit v 0 0x12 p
let mdb v p = md_of v p ~od:(od v p) (cb v 0 "OUT", cb v 0 "OE")

(* the learn sample of an LRN slot (isa 8.6.3 step 1: K = LRN and A >= W1) *)
let sample v p = proc v && kb v p = Some k_lrn && (match ab v p, l_of v with Some a, Some l -> a >= w1 l | _ -> false)

(* model events (isa 8.4.2): md(c) -> md(c+1) with OD as held in c: Z -> y LEVEL(y), x -> y EDGE(y), x -> Z REL(x);
   the learned-level write of a sample row (isa 8.10.2) is not a model event and is skipped *)
type mev = Mnone | Mlevel of int | Medge of int | Mrel of int
let mda v p = md_of v p ~od:(od v p) (ca v 0 "OUT", ca v 0 "OE")
let mev v p =
  if sample v p then Mnone
  else match mdb v p, mda v p with
    | Some x, Some y when x <> y -> if x = z then Mlevel y else if y = z then Mrel x else Medge y
    | _ -> Mnone
let event v p = mev v p <> Mnone

(* divergence events of core0's pin p in this row (kind 1 LATE, 2 EXTRA, 3 with code 0x41) and the ACCEPTs *)
let pin_ev (e : Model.latch) = e.Model.lcore = 0 && (e.Model.kind = 1 || e.Model.kind = 2 || (e.Model.kind = 3 && e.Model.code = 0x41))
let pevs v p = List.filter (fun (e : Model.latch) -> pin_ev e && e.Model.lvpin = p) (events v)
let core0_pevs v = List.filter pin_ev (events v)
let e9 x = x land 0x1FF
let has_ev v p k err = List.exists (fun (e : Model.latch) -> e.Model.kind = k && e9 e.Model.err = e9 err) (pevs v p)
let has_kind v p k = List.exists (fun (e : Model.latch) -> e.Model.kind = k) (pevs v p)
let fw41s v p = List.filter (fun (e : Model.latch) -> e.Model.kind = 3) (pevs v p)
let has_fw41 v p err = List.exists (fun (e : Model.latch) -> e9 e.Model.err = e9 err) (fw41s v p)
let les v p = List.filter (fun (e : Model.latch) -> e.Model.kind = 1 || e.Model.kind = 2) (pevs v p)
let accs v p = if v.P.rst then [] else List.filter_map (fun (c, q, e) -> if c = 0 && q = p then Some e else None) v.P.outputs.Model.accepts
let acc v p err = List.exists (fun x -> e9 x = e9 err) (accs v p)
let quiet v p = pevs v p = [] && accs v p = []
let late_err l = min (l + 1) 255
let early_err e = - (min (e + 1) 256)

(* the divergence latch (isa 8.9.2; exports LATCH.*, DIVCNT, TP0, TP1); ATTN is "latch not empty" as held *)
let lb v n = bv v ("LATCH." ^ n)
let la v n = av v ("LATCH." ^ n)
let latch_names = [ "KIND"; "CYCLE"; "CORE"; "PC"; "VPIN"; "EXPECTED"; "OBSERVED"; "ERR"; "CODE" ]
let unchanged_latch v = List.for_all (fun n -> lb v n <> None && lb v n = la v n) latch_names
let attn v = match lb v "KIND" with Some k -> k <> 0 | None -> false
let clear_op v = ctrl v = Some (3, 1)
let written v = events v <> [] && (lb v "KIND" = Some 0 || clear_op v)
let trig v = bv v "TP0" = Some 1 || bv v "TP1" = Some 1

(* LEARN (isa 8.10): the generic single-ended engine learn condition of 8.10.3 (L7649-L7651) and the direct learn
   OUTB of 8.10.1 (L7609-L7624): OUTB to a CHECK vpin p with LEARN in SHADOW, except OUTB to VP_A with TX_EN *)
let vpa v = vp_a v 0
let pkt v = cfg_bit v 0 0x13 5
let diff v = cfg_bit v 0 0x13 4
let tx_en v = cfg_bit v 0 0x08 0
let rx_en v = cfg_bit v 0 0x08 1
let eng_learn v = shadow v && learn v && (not (pkt v)) && (not (diff v)) && tx_en v && (match vpa v with Some a -> check v a | None -> false)
let outb_vp w = (w lsr 5) land 3
let outb_ret v = match wret v 0 with Some w when is_outb w -> Some w | _ -> None
let learn_outb v =
  match outb_ret v with
  | Some w when shadow v && learn v ->
    let p = outb_vp w in
    if check v p && not (tx_en v && vpa v = Some p) then Some p else None
  | _ -> None
(* side-set of an OUTB/INB word: bit 4 enable, bits 3:2 vpin, bit 1 (0 OUT, 1 OE), bit 0 value *)
let ss w = if bit w 4 then Some ((w lsr 2) land 3, bit w 1, w land 1) else None
(* a learn slot started in this row on pin p (installed: K = LRN, A = 1 after) *)
let lrn_start v p = proc v && ka v p = Some k_lrn && aa v p = Some 1
let lrn_any v = List.exists (fun p -> lrn_start v p) pins
let gb v n = cb v 0 n
let ga v n = ca v 0 n
let same v n = gb v n <> None && gb v n = ga v n

(* ------------------------------------------------------------------ predicate helpers *)
(* every pin evaluated (side effects in f), hit if any *)
let pins_any f = List.fold_left (fun acc p -> f p || acc) false pins

(* a Single bin with several parts (ruling 38: all parts in one run): f returns the parts seen in this row; the bin is
   hit in a row that shows a part once every part has been seen *)
let parts n (f : P.view -> int list) () =
  let seen = Array.make n false in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill seen 0 n false; [])
    else
      let l = f v in
      List.iter (fun i -> if i >= 0 && i < n then seen.(i) <- true) l;
      hit (l <> [] && Array.for_all (fun b -> b) seen)
let at b i = if b then [ i ] else []
let st f () v = hit (f v)
let cyc v = bv v "CYCLE"

(* ------------------------------------------------------------------ batch stimuli *)
(* layout (as test/lockstep/shd/shdset.ml and lrn/lrnset.ml lay): reset, idle to counter 256 (scrub), core0 INSEL
   0x3210 (vpin p reads V bit p), SHADOW_EL = L << 8 | E, the config writes, SHADOW_A = check, the switch-MODE OP of
   core0 to SHADOW while halted (left out with ~shadow:false), WPROG of core0, core1, core2 from address 0, setup OPs,
   then offsets k = 0 .. rows-1 with V = v k and the OP of ops at k. t0 is the counter of offset 0; offset k is row
   t0 + k + 3 (Pv.row). Words execute: START at 0, refetch 1, word i retires in 2 + i when nothing stalls. *)
type lay = { lname : string; st : Lockstep.Stim.t Lazy.t; t0 : int }
let start0 = B.ctrl 0 1
let stop0 = B.ctrl 0 2
let step0 = B.ctrl 0 3
let creset0 = B.ctrl 0 4
let to_drive0 = B.ctrl 0 5
let to_shadow0 = B.ctrl 0 6

let lay ?(cfg = []) ?(prog1 = []) ?(prog2 = []) ?(setup = []) ?(ops = [ (0, start0) ]) ?(v = fun _ -> 0) ?(shadow = true) ~rows ~e ~l ~check
    lname prog =
  let t0 = 256 + 2 + List.length cfg + 1 + (if shadow then 1 else 0) + List.length prog + List.length prog1 + List.length prog2 + List.length setup in
  let st =
    lazy
      (let b =
         B.create
           ~sources:
             [ sp "W6-D2 batch stimulus %s (tools/coverage/pred/b19_shd.ml lay): reset, scrub to 256, core0 INSEL 0x3210, SHADOW_EL, config, SHADOW_A, switch-MODE of core0 to SHADOW%s, programs, setup OPs; offset 0 at counter %d"
                 lname (if shadow then "" else " (left out)") t0 ]
           ()
       in
       B.reset b;
       B.goto b 256;
       List.iter (fun (a, d) -> B.cycle ~op:(B.wcfg 0 a d) b) ([ (0x11, 0x3210); (0x19, (l lsl 8) lor e) ] @ cfg @ [ (0x18, check) ]);
       if shadow then B.cycle ~op:to_shadow0 b;
       List.iteri (fun i w -> B.cycle ~op:(B.wprog 0 i w) b) prog;
       List.iteri (fun i w -> B.cycle ~op:(B.wprog 1 i w) b) prog1;
       List.iteri (fun i w -> B.cycle ~op:(B.wprog 2 i w) b) prog2;
       List.iter (fun op -> B.cycle ~op b) setup;
       (match B.counter b with Some c when c = t0 -> () | _ -> invalid_arg (sp "b19 lay %s: offset 0 is not at counter %d" lname t0));
       for k = 0 to rows - 1 do
         B.cycle ~v:(v k) ?op:(List.assoc_opt k ops) b
       done;
       B.to_stim b)
  in
  { lname; st; t0 }

let rk (x : lay) k = row (x.t0 + k)
let fk x k = P.First (rk x k)
let pair (x : lay) = (x.lname, x.st)

(* raw words (encodings as test/lockstep/shd/shdset.ml; the assembler lines of lrnset.ml are checked against
   tools/asm by docs/plans/w6-d2/quick, table asm_lines below) *)
let nop = 0x2500
let park = 0x6500 (* WAIT !ALWAYS: never retires *)
let nops n = List.init n (fun _ -> nop)
let setv m x = 0xC800 lor ((m land 0xF) lsl 4) lor (x land 0xF)
let setd m x = 0xC900 lor ((m land 0xF) lsl 4) lor (x land 0xF)
let setx m x = 0xCA00 lor ((m land 0xF) lsl 4) lor (x land 0xF)
let fail k = 0x65C0 + k
let jmp t = 0x0500 lor (t land 0xFF)
let init_high p = 0xD304 lor (p land 3)
let init_high_tr p = 0xD30C lor (p land 3)
let outb p = 0xC400 lor ((p land 3) lsl 5)
let inb p = 0xC500 lor ((p land 3) lsl 5)
let inbc_always = 0x4580
let inbc_never = 0x6580
let push_isr = 0xC680
let push_y = 0xC6C0
let pull_x = 0xC620
let mov_isr_y = 0xCF11
let illegal = 0xCF28 (* MOV with d = 5 traps (DEC-022) *)
let clr_isr = 0xD104
let clr_pkt = 0xD110
let outcrc1 = 0xD200
let wait_tick = 0x4000
let assert_crcok1 = 0x51C1
let ldi_osr n = 0x9800 lor n
let asm_lines =
  [ ("NOP", nop); ("PARK", park); ("OUTB vp0", outb 0); ("OUTB vp1", outb 1); ("OUTB vp2", outb 2); ("OUTB vp0, ss vp1.OUT=1", 0xC415);
    ("OUTB vp0, ss vp0.OE=1", 0xC413); ("OUTB vp0, ss vp0.OUT=0", 0xC410); ("INB vp1", inb 1); ("INBC ALWAYS", inbc_always);
    ("INBC !ALWAYS", inbc_never); ("PUSH ISR", push_isr); ("PUSH Y", push_y); ("PULL X", pull_x); ("MOV ISR, Y", mov_isr_y);
    ("CTL CLR_ISR", clr_isr); ("CTL CLR_PKT", clr_pkt); ("OUTCRC 1", outcrc1); ("INIT vp0, HIGH", init_high 0); ("INIT vp1, HIGH", init_high 1);
    ("INIT vp3, HIGH", init_high 3); ("INIT vp0, HIGH, TR", init_high_tr 0); ("SETX vp0=1", setx 1 1); ("SETX vp0=0", setx 1 0);
    ("SETV vp0=1", setv 1 1); ("SETV vp0=0", setv 1 0); ("SETD vp0=0", setd 1 0); ("SETD vp0=1", setd 1 1); ("WAIT TICK", wait_tick);
    ("ASSERT CRCOK, #1", assert_crcok1); ("LDI OSR, #1", ldi_osr 1); ("LDI OSR, #7", ldi_osr 7); ("FAIL #5", fail 5) ]

let nco10 = [ (0x03, 0x0000); (0x02, 0x0A00) ] (* NCO_PER = 10.0 *)
let nco_default = nco10 @ [ (0x05, 0x0000); (0x04, 0x0700) ] (* and H = 7.0 (INIT) *)
let eng = nco10 @ [ (0x08, 0x0001) ] (* BE_CTL TX_EN; BE_PINS 0: VP_A vp0, PKT_MODE 0, DIFF 0 *)
let from a k = if k >= a then 1 else 0
let within a b k = if k >= a && k <= b then 1 else 0

(* ported from test/lockstep/shd/shdset.ml (set shd, W6-C1), same layout and words; name s1-<case> *)
let s1_claim_accept = lay "s1-claim-accept" ~e:5 ~l:5 ~check:0x1 ~rows:40 ~v:(within 13 33) ([ setx 1 0 ] @ nops 12 @ [ setv 1 1 ] @ nops 10 @ [ setv 1 0; park ])
let s1_claim_expire = lay "s1-claim-expire" ~e:5 ~l:5 ~check:0x1 ~rows:30 ~v:(from 12) ([ setx 1 0 ] @ nops 12 @ [ setv 1 1; park ])
let s1_late_edge = lay "s1-late-edge" ~e:2 ~l:2 ~check:0x1 ~rows:22 ~v:(from 4) ([ setx 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 8 @ [ park ])
let s1_extra_early = lay "s1-extra-early" ~e:1 ~l:1 ~check:0x1 ~rows:18 ~v:(within 3 10) ([ setx 1 1 ] @ nops 7 @ [ setv 1 0; nop; park ])
let s1_extra_clear =
  lay "s1-extra-clear" ~e:2 ~l:2 ~check:0x1 ~rows:22 ~v:(within 9 12) ~ops:[ (0, start0); (12, B.clear_latch) ] ([ setx 1 0 ] @ nops 7 @ [ setv 1 1 ] @ nops 6 @ [ park ])
let s1_rel =
  lay "s1-rel" ~e:0 ~l:0 ~check:0x3 ~rows:20 ~v:(fun k -> within 5 8 k lor (within 6 12 k lsl 1))
    ([ setx 1 1; setx 2 2 ] @ nops 4 @ [ setd 1 0; nop; setd 2 0 ] @ nops 2 @ [ park ])
let s1_overlap = lay "s1-overlap" ~e:0 ~l:2 ~check:0x4 ~rows:16 ~v:(fun k -> within 5 8 k lsl 2) ([ setx 4 4 ] @ nops 3 @ [ setv 4 0 ] @ nops 6 @ [ park ])
let s1_priority =
  lay "s1-priority" ~e:0 ~l:0 ~check:0xF ~rows:12 ~ops:[ (0, start0); (1, B.ctrl 1 1) ] ~prog1:[ nop; nop; fail 9; park ] [ setx 15 15; nop; nop; fail 7; park ]
let s1_counter_sat = lay "s1-counter-sat" ~e:0 ~l:0 ~check:0x1 ~rows:530 [ setx 1 0; setv 1 1; nop; setv 1 0; jmp 1 ]
let s1_core_reset =
  lay "s1-core-reset" ~e:2 ~l:2 ~check:0x1 ~rows:34 ~v:(within 4 26) ~ops:[ (0, start0); (13, creset0); (16, start0) ] ([ setx 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 3 @ [ park ])
let s1_mode_switch =
  lay "s1-mode-switch" ~e:2 ~l:2 ~check:0x1 ~rows:28 ~ops:[ (0, start0); (5, to_drive0); (9, stop0); (11, to_drive0); (13, to_shadow0); (16, start0) ] [ setx 1 0; park ]
let s1_check_write =
  lay "s1-check-write" ~e:2 ~l:2 ~check:0x1 ~rows:24 ~v:(fun k -> from 4 k lor (within 4 17 k lsl 1))
    ~ops:[ (0, start0); (9, B.wcfg 0 0x18 0x3); (17, B.wcfg 0 0x18 0x2) ] ([ setx 3 3 ] @ nops 9 @ [ setv 1 0 ] @ nops 2 @ [ setv 2 0 ] @ nops 3 @ [ park ])
let s1_el_write =
  lay "s1-el-write" ~e:5 ~l:5 ~check:0x1 ~rows:24 ~v:(from 4) ~ops:[ (0, start0); (16, B.wcfg 0 0x19 0x0005) ] ([ setx 1 1 ] @ nops 9 @ [ setv 1 0 ] @ nops 6 @ [ park ])
let s1_od =
  lay "s1-od" ~e:2 ~l:2 ~check:0x1 ~rows:26 ~cfg:[ (0x12, 0x1) ] ~v:(fun k -> 1 - within 4 8 k) ([ setd 1 1 ] @ nops 5 @ [ setv 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 7 @ [ park ])
let s1_init_claim =
  lay "s1-init-claim" ~e:2 ~l:2 ~check:0x1 ~rows:28 ~cfg:nco_default ~v:(fun k -> within 6 15 k lor from 21 k)
    ([ init_high 0; setx 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 3 @ [ init_high 0; setv 1 1; park ])
(* round 2 (review docs/plans/w6-d2-review/review.md section 1.1; RD-124): a plain CLAIM absorbed by a LEVEL. E = L = 8
   (W1 = 11, WC = 5), CHECK vp0, push-pull. SETX vp0=1 retires 2: LEVEL(1), met from 3, resolved at A = 11 (offset 13)
   with s = 1, NONE. The line falls at 16 on the driven pin with nothing pending: CLAIM, A 0 (step 2); STOP at 16 (the
   nop retiring in 16 completes, isa 3.14.4), HALTED 17-20 (not processed, A frozen at 1); VPIN_OD <- 1 written at 18
   (md Z from 19 without an event, isa 8.4.1-8.4.2); START 20, refetch 21 (A 1 -> 2), SETV vp0=0 retires 22: md Z -> 0,
   LEVEL(0): step 3 absorbs the CLAIM (A 2 < WC), LEVEL(0) installed, no report; met at 33 (s = 0) *)
let d2_claim_level =
  lay "d2-claim-level" ~e:8 ~l:8 ~check:0x1 ~rows:40 ~v:(within 3 15) ~ops:[ (0, start0); (16, stop0); (18, B.wcfg 0 0x12 0x1); (20, start0) ]
    ([ setx 1 1 ] @ nops 14 @ [ setv 1 0; park ])
let s1_halted_freeze = lay "s1-halted-freeze" ~e:2 ~l:2 ~check:0x1 ~rows:18 ~v:(from 4) ~ops:[ (0, start0); (4, stop0); (10, start0) ] [ setx 1 1; nop; nop; park ]

(* ported from test/lockstep/lrn/lrnset.ml (sets lrn1, u3, W6-C4); name l1-<case> / u3-<case> *)
let l1_d_ldrop = lay "l1-d-ldrop" ~e:2 ~l:2 ~check:0x11 ~rows:14 [ 0xC413; park ]
let l1_e_data =
  lay "l1-e-data" ~e:1 ~l:1 ~check:0x11 ~rows:50 ~cfg:eng ~v:(fun k -> within 13 22 k lor from 33 k) [ outb 0; wait_tick; outb 0; wait_tick; outb 0; park ]
let stuff_crc_cfg = nco10 @ [ (0x08, 0x19); (0x0D, 0x08); (0x09, 0x01) ]
let l1_e_stuff_crc =
  lay "l1-e-stuff-crc" ~e:1 ~l:1 ~check:0x11 ~rows:66 ~cfg:stuff_crc_cfg ~v:(fun k -> within 13 22 k lor within 43 52 k) [ outb 0; wait_tick; outb 0; outcrc1; park ]
let l1_e_discard = lay "l1-e-discard" ~e:1 ~l:1 ~check:0x11 ~rows:26 ~cfg:eng ~v:(from 13) ~ops:[ (0, start0); (16, B.wcfg 0 0x18 0x01) ] [ outb 0; park ]
let l1_e_overwrite =
  lay "l1-e-overwrite" ~e:1 ~l:7 ~check:0x11 ~rows:36 ~cfg:eng ~v:(within 15 21) ~ops:[ (0, start0); (21, B.wcfg 0 0x19 0x0001) ] [ outb 0; wait_tick; outb 0; park ]
let l1_e_req_ovl = lay "l1-e-req-ovl" ~e:1 ~l:1 ~check:0x11 ~rows:20 ~cfg:eng ([ outb 0 ] @ nops 9 @ [ setd 1 1; park ])
let l1_rd121 = lay "l1-rd121" ~e:1 ~l:1 ~check:0x11 ~rows:16 ~cfg:(nco10 @ [ (0x08, 0x11) ]) [ clr_pkt; outb 0; park ]
let l1_c_r5_inb = lay "l1-c-r5-inb" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1) ([ outb 0 ] @ nops 2 @ [ inb 1; park ])
let l1_c_r5_inbc = lay "l1-c-r5-inbc" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1) ([ outb 0 ] @ nops 2 @ [ inbc_never; park ])
let l1_c_r6_push = lay "l1-c-r6-push" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1) ~setup:[ B.wreg 0 1 0x1234 ] ([ outb 0 ] @ nops 2 @ [ push_y; park ])
let l1_c_r6_pushisr = lay "l1-c-r6-pushisr" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1) ([ inbc_always; outb 0 ] @ nops 2 @ [ push_isr; park ])
let u3_init017 = lay "u3-init017" ~e:2 ~l:2 ~check:0x11 ~rows:16 ~cfg:nco_default ~v:(from 5) [ init_high 0; outb 0; park ]
let u3_init018 =
  lay "u3-init018" ~e:5 ~l:5 ~check:0x1 ~rows:22 ~cfg:nco_default ~v:(fun k -> if k >= 3 && k <> 13 then 1 else 0) ([ setx 1 1 ] @ nops 7 @ [ init_high 0; nop; park ])
let u3_init019 = lay "u3-init019" ~e:2 ~l:2 ~check:0x1 ~rows:16 ~cfg:nco_default ~v:(fun k -> if k >= 5 then 3 else 1) [ init_high 1; setx 1 1; park ]
let u3_init020 =
  lay "u3-init020" ~e:2 ~l:2 ~check:0x1 ~rows:22 ~cfg:(nco_default @ [ (0x15, 1) ]) ~v:(fun k -> from 16 k lsl 1) ~ops:[ (0, start0); (12, start0) ]
    [ setx 1 1; init_high 1; nop; park ]
let u3_init025 =
  lay "u3-init025" ~e:0 ~l:0 ~check:0x1 ~rows:18 ~cfg:nco_default ~setup:[ B.wreg 0 2 50 ] ~v:(from 11) ([ setx 1 0 ] @ nops 5 @ [ setv 1 1; init_high_tr 0; nop; park ])
let u3_init028 =
  lay "u3-init028" ~e:2 ~l:2 ~check:0x1 ~rows:18 ~cfg:nco_default ~v:(from 11) ~ops:[ (0, start0); (9, B.clear_latch) ] ([ setx 1 1 ] @ nops 5 @ [ init_high 0; setv 1 0; park ])
let u3_init029 = lay "u3-init029" ~e:2 ~l:2 ~check:0x1 ~rows:18 ~cfg:nco_default ~v:(from 11) ([ setx 1 0 ] @ nops 5 @ [ init_high 0; setd 1 0; park ])
let u3_run040 = lay "u3-run040" ~e:2 ~l:2 ~check:0x1 ~rows:16 ~cfg:[ (0x15, 1) ] ~ops:[ (0, step0); (4, step0) ] [ setx 1 1; pull_x; park ]
let u3_cls019 = lay "u3-cls019" ~e:2 ~l:2 ~check:0x1 ~rows:14 ~v:(from 3) ([ setx 1 1 ] @ nops 5 @ [ setv 1 1; park ])

(* new stimuli of this batch (d2-...): each comment gives the words' retire offsets and the outcome read from isa
   8.6.3 (L7317-L7409) before any run; E/L/W0/W1/WC as above *)
(* E = L = 5 (W0 -2, W1 8, WC 2): SETX vp0=0 at 2 (LEVEL(0) met at 10); SETV vp0=1 at 12: EDGE(1); line rises at 15
   (A = 3): ACCEPT err 0 *)
let d2_on_time = lay "d2-on-time" ~e:5 ~l:5 ~check:0x1 ~rows:20 ~v:(from 15) ([ setx 1 0 ] @ nops 9 @ [ setv 1 1; park ])
(* E = L = 5: SETX vp0=1 at 2, the line high from 3 (LEVEL met at 10, NONE); falls at 14 (CLAIM), rises at 16 (second
   unexplained change while the CLAIM is pending): EXTRA err -6 *)
let d2_glitch = lay "d2-glitch" ~e:5 ~l:5 ~check:0x1 ~rows:20 ~v:(fun k -> if k >= 3 && k <> 14 && k <> 15 then 1 else 0) [ setx 1 1; park ]
(* E = L = 5, VPIN_OD vp0: SETD vp0=1 at 2 pulls low: LEVEL(0) with the line low; high in 3-4, low from 5; resolved
   at A = 8 (offset 10) with s = 0: no report *)
let d2_od_ack0 = lay "d2-od-ack0" ~e:5 ~l:5 ~check:0x1 ~rows:14 ~cfg:[ (0x12, 0x1) ] ~v:(within 3 4) [ setd 1 1; park ]
(* E = 1, L = 2 (W0 2, W1 5, WC 0): SETX vp0=0 at 2; SETV vp0=1 at 8, the line rises at 11 (A = 3): ACCEPT 0; SETV
   vp0=0 at 14, the line falls at 15 (A = 1 < W0): EXTRA -2; rises at 18 on the steady pin: EXTRA -2 at once; SETV vp0=1
   at 20 (line already 1: EDGE(1) installed); falls at 22 (A = 2, away from Y): EXTRA -1 *)
let d2_edge =
  lay "d2-edge" ~e:1 ~l:2 ~check:0x1 ~rows:26 ~v:(fun k -> within 11 14 k lor within 18 21 k)
    ([ setx 1 0 ] @ nops 5 @ [ setv 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 5 @ [ setv 1 1; park ])
(* E = L = 1 (W0 2, REL installed: W0 - 1 = 1): SETX vp0=1 at 2 (met at 6); SETD vp0=0 at 8: REL(1); the line falls
   at 9 (A = 1): EXTRA -2; SETX vp0=1 at 12 (LEVEL(1), the line rises at 14, met at 16); SETD vp0=0 at 18: REL(1),
   released at 19 (A = 1 = W0 - 1); the fall at 22 on the released pin: nothing *)
let d2_rel_e1 =
  lay "d2-rel-e1" ~e:1 ~l:1 ~check:0x1 ~rows:26 ~v:(fun k -> within 3 8 k lor within 14 21 k)
    ([ setx 1 1 ] @ nops 5 @ [ setd 1 0 ] @ nops 3 @ [ setx 1 1 ] @ nops 5 @ [ setd 1 0; park ])
(* E = L = 5 (W0 - 1 = -3: REL never installed): SETX vp0=1 at 2 (met at 10); the line falls at 13 (CLAIM, A 1);
   SETD vp0=0 at 14: REL event with the claim ok (a = 1 <= E - 3): no report; SETX vp0=1 at 18 (line rises at 20, met
   at 26); SETD vp0=0 at 28: released at once; SETX vp0=1 at 30 (met at 38); SHADOW_EL <- E 2, L 5 at 41 and the line
   falls at 41 (CLAIM); SETD vp0=0 at 42 with E = 2: the claim not ok (a = 1 > -1): EXTRA err -4 *)
let d2_rel_e5 =
  lay "d2-rel-e5" ~e:5 ~l:5 ~check:0x1 ~rows:48 ~v:(fun k -> within 3 12 k lor within 20 40 k) ~ops:[ (0, start0); (41, B.wcfg 0 0x19 0x0502) ]
    ([ setx 1 1 ] @ nops 11 @ [ setd 1 0 ] @ nops 3 @ [ setx 1 1 ] @ nops 9 @ [ setd 1 0; nop; setx 1 1 ] @ nops 11 @ [ setd 1 0; park ])
(* E = L = 5: SETX vp0=1 at 2 with the line low: LATE at 10 (A = 8 = W1, err 6); the line rises at 13 on the driven
   steady pin: CLAIM; SETV vp0=0 at 14 (EDGE to the other level, claim pending): EXTRA err -6, EDGE(0) installed; the
   line falls at 17 (A = 3): ACCEPT 0 *)
let d2_level_late = lay "d2-level-late" ~e:5 ~l:5 ~check:0x1 ~rows:24 ~v:(within 13 16) ([ setx 1 1 ] @ nops 11 @ [ setv 1 0; park ])
(* E = 3, L = 2 (WC 0, E - 3 = 0): SETX vp0=0 at 2 (met at 7); SETV vp0=1 at 10 with the line change in 10: claim of
   age 0 matched: ACCEPT err -3; the line falls at 14 with no event: EXTRA err -4 in 14 *)
let d2_e3 = lay "d2-e3" ~e:3 ~l:2 ~check:0x1 ~rows:24 ~v:(within 10 13) ([ setx 1 0 ] @ nops 7 @ [ setv 1 1 ] @ nops 4 @ [ setv 1 0; park ])
(* E = L = 0 (W0 = W1 = 3, REL installed): SETX vp0=1 at 2 (met at 5); SETD vp0=0 at 8: REL(1); SETX vp0=1 at 9 while
   the REL is pending (A = 1): FW 0x41 err -2, LEVEL(1); SETV vp0=0 at 12, the LEVEL resolving in 12 (A = 3 = W1): no
   0x41, EDGE(0) installed; the line falls at 15: ACCEPT 0 *)
let d2_rel_overlap =
  lay "d2-rel-overlap" ~e:0 ~l:0 ~check:0x1 ~rows:20 ~v:(within 3 14) ([ setx 1 1 ] @ nops 5 @ [ setd 1 0; setx 1 1; nop; nop; setv 1 0; park ])
(* E = L = 2: SETX vp0=1 at 2 (LEVEL(1), the line high from 3); VPIN_OD <- 1 at 4 (in effect from 5: md Z): no event,
   LEVEL kept (met at 7); the line falls at 10 on the now released pin: nothing *)
let d2_od_write = lay "d2-od-write" ~e:2 ~l:2 ~check:0x1 ~rows:14 ~v:(within 3 9) ~ops:[ (0, start0); (4, B.wcfg 0 0x12 0x1) ] [ setx 1 1; park ]
(* round 2, the red case of SHD-026's write row: E = L = 2, VPIN_OD <- 1 written at 4 in the row in which SETX vp0=1
   retires (LEVEL(1) in the write row h = 4: an event, K NONE -> LEVEL); OD in effect from 5 (md Z: no event, LEVEL
   kept); the line high 5-11, LEVEL met at 9; the line falls at 12 on the released pin: nothing. The write row shows an
   event, so SHD-026 is not hit (never); the round-1 predicate hits 12 *)
(* round 2, SHD-032: E = L = 2, core0 CHECK vp0 with INSEL[0] = 5 (uio[0]); uio[0] selects core1 vp0 (OSEL_UIO_A = 5,
   a setup OP); core1 (DRIVE) and core0 run the same program, core1 STARTed at 0, core0 at 1: SETX vp0=0 (core1 at 2,
   core0 at 3: LEVEL(0), met at 8), SETV vp0=1 (core1 at 8: the pad from 9, VIS = rbv2 from 11; core0 at 9: EDGE(1),
   the change at A = 2 >= W0 = 1: ACCEPT err -1 at 11), SETV vp0=0 (core1 14, core0 15: ACCEPT at 17). Hit 11 *)
let shd032_prog = [ setx 1 0 ] @ nops 5 @ [ setv 1 1 ] @ nops 5 @ [ setv 1 0; park ]
let d2_shd032 =
  lay "d2-shd032" ~e:2 ~l:2 ~check:0x1 ~rows:24 ~cfg:[ (0x11, 0x3215) ] ~prog1:shd032_prog ~setup:[ B.wcfg 3 0x03 0x0005 ]
    ~ops:[ (0, B.ctrl 1 1); (1, start0) ] shd032_prog
(* round 2, SHD-040: E = L = 2, CHECK vp0 = VP_A, LEARN 0, generic engine TX_EN, NCO 10.0 (ticks at 10, 20 from START):
   SETX vp0=0 at 2 (LEVEL(0), met at 7); LDI OSR, #1 at 3; OUTB vp0 at 4 (TXHOLD: bit 1); STOP at 9 (HALTED from 10, the
   NCO frozen with ACC 0x900, isa 7.3.1 case 2), switch-MODE SHADOW -> SHADOW at 11 (vp0 START, 8.2.2), START at 13,
   refetch u = 14: the NCO's tick falls in u and emits the bit (OUT[0] 0 -> 1: EDGE(1) as a model event); step 0 with
   K = START installs LEVEL(1) (mn = 1), no report. Hit 14; the line follows from 17 (met at 19) *)
let d2_shd040 =
  lay "d2-shd040" ~e:2 ~l:2 ~check:0x1 ~rows:24 ~cfg:eng ~v:(from 17) ~ops:[ (0, start0); (9, stop0); (11, to_shadow0); (13, start0) ]
    [ setx 1 0; ldi_osr 1; outb 0; park ]
let d2_od_write_ev =
  lay "d2-od-write-ev" ~e:2 ~l:2 ~check:0x1 ~rows:16 ~v:(within 5 11) ~ops:[ (0, start0); (4, B.wcfg 0 0x12 0x1) ] [ nop; nop; setx 1 1; park ]
(* E = L = 255 (W1 258, WC 252): SETX vp0=1 at 2, the line low: LATE err 255 at 260; STOP 262, WPROG word 1 <- SETV
   vp0=0 at 263, START 264: SETV at 266 (EDGE(0), line low); the line rises at 524 (A = 258): EXTRA err 255; falls at
   530 (CLAIM), rises at 532: EXTRA err -256 *)
let d2_err_ext =
  lay "d2-err-ext" ~e:255 ~l:255 ~check:0x1 ~rows:540 ~v:(fun k -> within 524 529 k lor from 532 k)
    ~ops:[ (0, start0); (262, stop0); (263, B.wprog 0 1 (setv 1 0)); (264, start0) ] [ setx 1 1; park; park ]
(* E = L = 2, H = 7.0: INIT vp0 HIGH at 2 on the released pin; the peer edge at 6: ICLAIM (A 1 after 6); it never
   expires: A = 511 before and after offset 517 *)
let d2_age_sat = lay "d2-age-sat" ~e:2 ~l:2 ~check:0x1 ~rows:525 ~cfg:nco_default ~v:(from 6) [ init_high 0; park ]
(* E = 1, L = 3 (W0 2, W1 6, WC 0), CHECK vp0 vp1, LEARN: learn OUTB vp0 at 2 (LRN); SETX vp0=1 at 3 with the line
   rising in 3: EXTRA err -2 (step 1) and FW 0x41 err -2 (step 3) on vp0; SETX vp0=0,vp1=1 at 12: EDGE(0) on vp0 (line
   1), LEVEL(1) on vp1 (line 0); both LATE at 18 together with core0's FAIL #5 and a clear-latch OP in 18 *)
let d2_two_pins =
  lay "d2-two-pins" ~e:1 ~l:3 ~check:0x13 ~rows:24 ~v:(from 3) ~ops:[ (0, start0); (18, B.clear_latch) ]
    ([ outb 0; setx 1 1 ] @ nops 8 @ [ setx 3 2 ] @ nops 5 @ [ fail 5; park ])
(* E = L = 2, CHECK vp0: SETX vp1=1 at 2 (vp1 unchecked); SHADOW_A <- 0x3 at 9: vp1 START in 10, where SETV vp1=0
   retires: absorbed into LEVEL(0), no event *)
let d2_start_setv = lay "d2-start-setv" ~e:2 ~l:2 ~check:0x1 ~rows:16 ~ops:[ (0, start0); (9, B.wcfg 0 0x18 0x3) ] ([ setx 2 2 ] @ nops 7 @ [ setv 2 0; park ])
(* E = L = 2, LEARN only; SHADOW_A <- 0x11 at 8: vp0 START in 9, where a learn OUTB vp0 retires: no slot, no insert
   through 9 + 3 + L = 14 *)
let d2_start_learn = lay "d2-start-learn" ~e:2 ~l:2 ~check:0x10 ~rows:20 ~ops:[ (0, start0); (8, B.wcfg 0 0x18 0x11) ] (nops 7 @ [ outb 0; park ])
(* isa 8.5.6 example (E = L = 5): SETX vp0=0 at 2 (met at 10); EDGE(1) at t = 12, EDGE(0) at 20; the line rises at 15
   (accepted, err 0) and falls at 19 (claim of age 1, accepted at 20 with err -4): no report *)
let d2_attrib = lay "d2-attrib" ~e:5 ~l:5 ~check:0x1 ~rows:30 ~v:(within 15 18) ([ setx 1 0 ] @ nops 9 @ [ setv 1 1 ] @ nops 7 @ [ setv 1 0; park ])
(* E = 0, then E = 1 from 10 and E = 2 from 13 (L 0): SETV with the line change in the same cycle at 8 (to 1), 11 (to
   0), 14 (to 1): each EXTRA err -3, nothing installed *)
let d2_e012_edge =
  lay "d2-e012-edge" ~e:0 ~l:0 ~check:0x1 ~rows:20 ~v:(fun k -> within 8 10 k lor from 14 k) ~ops:[ (0, start0); (9, B.wcfg 0 0x19 1); (12, B.wcfg 0 0x19 2) ]
    ([ setx 1 0 ] @ nops 5 @ [ setv 1 1 ] @ nops 2 @ [ setv 1 0 ] @ nops 2 @ [ setv 1 1; park ])
(* E = 0, then E = 1 from 10 (L 0): SETD vp0=0 (REL) with the line falling in the same cycle at 8 and 16: EXTRA err -3,
   no REL installed *)
let d2_e01_rel =
  lay "d2-e01-rel" ~e:0 ~l:0 ~check:0x1 ~rows:22 ~v:(fun k -> within 3 7 k lor within 12 15 k) ~ops:[ (0, start0); (9, B.wcfg 0 0x19 1) ]
    ([ setx 1 1 ] @ nops 5 @ [ setd 1 0 ] @ nops 2 @ [ setx 1 1 ] @ nops 4 @ [ setd 1 0; park ])
(* E = L = 2, LEARN: SETX vp0=0 at 2 (met at 7); learn OUTB vp0 at 10 with the line rising in 10: EXTRA err -3, LRN
   with Y = 0 *)
let d2_learn_chg = lay "d2-learn-chg" ~e:2 ~l:2 ~check:0x11 ~rows:20 ~v:(from 10) ([ setx 1 0 ] @ nops 7 @ [ outb 0; park ])
(* E = 6, L = 5 (WC 3): SETX vp0=0 at 2 (met at 10); the line rises at 13: CLAIM; SHADOW_EL <- E 4 at 14 (from 15: E -
   3 = 1); SETV vp0=1 at 15, claim age 2: EXTRA err -5 *)
let d2_e_decrease =
  lay "d2-e-decrease" ~e:6 ~l:5 ~check:0x1 ~rows:24 ~v:(from 13) ~ops:[ (0, start0); (14, B.wcfg 0 0x19 0x0504) ] ([ setx 1 0 ] @ nops 12 @ [ setv 1 1; park ])
(* E = 2, L = 5: SETX vp0=0 at 2; SETV vp0=1 at 12 (EDGE(1)); SHADOW_EL <- L 0 at 15; the line rises at 16 with A = 4 >
   W1 = 3: LATE err 1 (step 1), then the change is a claim expiring at once: EXTRA err -3 (step 4); counter +2, the
   latch takes the LATE *)
let d2_l_decrease =
  lay "d2-l-decrease" ~e:2 ~l:5 ~check:0x1 ~rows:24 ~v:(from 16) ~ops:[ (0, start0); (15, B.wcfg 0 0x19 0x0002) ] ([ setx 1 0 ] @ nops 9 @ [ setv 1 1; park ])
(* E = 1, L = 5, CHECK vp0 vp1 vp2, LEARN, TX_EN (engine learn on vp0), H = 7.0: SETX vp2=0 at 2; OUTB vp0 at 3 (engine
   OUTB); INIT vp1 HIGH at 4, its peer edge at 6: ICLAIM on vp1; SETV vp2=1 at 11 (EDGE(1), line low); INIT vp3 HIGH
   at 12 (holds); the engine learn slot on vp0 at the first tick (REQ 1); STOP at 13, switch-MODE to SHADOW at 14: all
   checked pins START, INIT_HOLD and the LEARN interface 0 *)
let d2_shadow_shadow =
  lay "d2-shadow-shadow" ~e:1 ~l:5 ~check:0x17 ~rows:20 ~cfg:(nco_default @ [ (0x08, 0x0001) ]) ~v:(fun k -> from 6 k lsl 1)
    ~ops:[ (0, start0); (13, stop0); (14, to_shadow0) ] ([ setx 4 0; outb 0; init_high 1 ] @ nops 4 @ [ setv 4 4; init_high 3; park ])
(* core0 in DRIVE (no switch in the layout): switch-MODE OP to DRIVE at 0: no effect *)
let d2_drive_drive = lay "d2-drive-drive" ~shadow:false ~e:0 ~l:0 ~check:0x0 ~rows:4 ~ops:[ (0, to_drive0) ] [ park ]
(* E = L = 2, CHECK vp0 vp1: START at 0, refetch 1 (nothing driven: NONE; vp1's line rises in 1, ignored); SETX vp0=1 at
   2; STOP 9, switch-MODE to SHADOW at 10 (START), START at 11: refetch 12 installs LEVEL(1) on vp0 (driven), NONE on
   vp1 whose line falls in 12 (ignored) *)
let d2_start_shadow =
  lay "d2-start-shadow" ~e:2 ~l:2 ~check:0x3 ~rows:20 ~v:(fun k -> (within 1 11 k lsl 1) lor from 3 k)
    ~ops:[ (0, start0); (9, stop0); (10, to_shadow0); (11, start0) ] [ setx 1 1; park ]

(* ------------------------------------------------------------------ SHD predicates *)
(* SHD-001 (isa 8.2.2 L7065-L7072, 8.6.5 L7426-L7440): four parts: (0) an accepted switch-MODE OP to SHADOW (core0
   halted, MODE 1 after) leaves every CHECK pin START; in a processed row with K = START (step 0): (1) md(u+1) driven:
   LEVEL(md) installed, (2) md(u+1) = Z: NONE, (3) a change of s in u: no event and no ACCEPT *)
let shd001 =
  parts 4 (fun v ->
      let sw_ok = ctrl v = Some (0, 6) && halted_b v 0 && ca v 0 "MODE" = Some 1 in
      List.concat_map
        (fun p ->
           if not (check v p) then []
           else
             at (sw_ok && ka v p = Some k_start) 0
             @
             if proc v && kb v p = Some k_start then
               (match mda v p with
                | Some m when m <> z -> at (ka v p = Some k_level && ya v p = Some m) 1
                | Some _ -> at (ka v p = Some k_none) 2
                | None -> [])
               @ at (chg v p && quiet v p) 3
             else [])
        pins)

(* SHD-002 (isa 8.2.1 L7051-L7062): a SHADOW_A write in SHADOW (host OP or CFGW), per pin: (0) CHECK 0 -> 1: START;
   (1) 1 -> 0: NONE; (2) unchanged 1 with a state other than START: state K and Y kept *)
let shd002 =
  parts 3 (fun v ->
      if not (live v && shadow v && cfg_written v 0 0x18) then []
      else
        match cfg v 0 0x18, ca v 0 (cfgn 0x18) with
        | Some o, Some n ->
          List.concat_map
            (fun p ->
               let ob = bit o p and nb = bit n p in
               if (not ob) && nb then at (ka v p = Some k_start) 0
               else if ob && not nb then at (ka v p = Some k_none) 1
               else if ob && nb then at (kb v p <> Some k_start && kb v p <> None && ka v p = kb v p && ya v p = yb v p) 2
               else [])
            pins
        | _ -> [])

(* SHD-003 (isa 8.6.5 L7430-L7436, 3.14.7 L2406-L2411): a per-core RESET OP of core0 in SHADOW in h, a CHECK pin driven
   (OE 1 before, 0 after: the latches cleared): no pin event of core0 in h, that pin START after *)
let shd003 =
  st (fun v ->
      live v && shadow v && reset_op v 0 && core0_pevs v = []
      && List.exists (fun p -> check v p && (match cb v 0 "OE", ca v 0 "OE" with Some a, Some b -> bit a p && not (bit b p) | _ -> false) && ka v p = Some k_start) pins)

(* worked examples of isa 8.6.6 (L7442-L7453, E = L = 5) *)
(* SHD-004: EDGE(y) with A = 3 and the change to y in this row: ACCEPT err 0 (plant ~d: err d) *)
let shd004 ?(d = 0) () =
  st (fun v -> proc v && el55 v && List.exists (fun p -> check v p && kb v p = Some k_edge && ab v p = Some 3 && chg v p && s_of v p = yb v p && acc v p d) pins) ()
(* SHD-005: the change at A = 8 (t + 8): ACCEPT err +5 *)
let shd005 = st (fun v -> proc v && el55 v && List.exists (fun p -> kb v p = Some k_edge && ab v p = Some 8 && chg v p && s_of v p = yb v p && acc v p 5) pins)
(* SHD-006: no change by A = 8 = W1: LATE err min(L + 1, 255) = 6 *)
let shd006 =
  st (fun v -> proc v && el55 v && List.exists (fun p -> kb v p = Some k_edge && ab v p = Some 8 && (not (chg v p)) && has_ev v p 1 6 && ka v p = Some k_none) pins)
(* SHD-007: a CLAIM of age 2 when the EDGE to the claimed level arrives: ACCEPT err -5 *)
let shd007 =
  st (fun v ->
      proc v && el55 v
      && List.exists (fun p -> kb v p = Some k_claim && ab v p = Some 2 && (match mev v p with Medge y -> s_of v p = Some y | _ -> false) && acc v p (-5)) pins)
(* SHD-008: (0) a CLAIM expiring at A >= WC = 2: EXTRA err -6, NONE; (1) then, on that pin, a LATE *)
let shd008 () =
  let ex = Array.make 4 false in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill ex 0 4 false; [])
    else
      hit
        (proc v && el55 v
         && pins_any (fun p ->
             let r = ex.(p) && has_kind v p 1 in
             if kb v p = Some k_claim && ge (ab v p) 2 && has_ev v p 2 (-6) && ka v p = Some k_none then ex.(p) <- true;
             r))
(* SHD-009: a second change on a driven steady pin while its CLAIM is pending: EXTRA err -6, NONE *)
let shd009 =
  st (fun v ->
      proc v && el55 v
      && List.exists (fun p -> kb v p = Some k_claim && chg v p && (match mdb v p with Some m -> m <> z | None -> false) && has_ev v p 2 (-6) && ka v p = Some k_none) pins)

(* SHD-010 / SHD-011: an open-drain LEVEL(0) (VPIN_OD[p], isa 8.4.1 L7115-L7123), installed with the line low (010) or
   high (011); 010 also needs a high line between the install and the resolution; resolved (K LEVEL -> other) with s = 0
   and no report *)
let od_level ~low_first ~ww () =
  let ins = Array.make 4 None in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill ins 0 4 None; [])
    else
      hit
        (proc v && ww v
         && pins_any (fun p ->
             let r =
               match ins.(p) with
               | Some (low0, high) when kb v p = Some k_level && ka v p <> Some k_level ->
                 ins.(p) <- None;
                 low0 = low_first && ((not low_first) || high) && s_of v p = Some 0 && quiet v p
               | Some (low0, _) when kb v p = Some k_level -> if s_of v p = Some 1 then ins.(p) <- Some (low0, true); false
               | _ -> false
             in
             if od v p && kb v p <> Some k_level && ka v p = Some k_level && ya v p = Some 0 then ins.(p) <- Some (s_of v p = Some 0, false);
             r))
let shd010 = od_level ~low_first:true ~ww:el55
let shd011 = od_level ~low_first:false ~ww:(fun _ -> true)

(* SHD-012 (isa 8.5.1 L7180-L7190, 8.6.3 step 1): EDGE(y): (0) change to y with W0 <= A <= W1: ACCEPT err A - 3;
   (1) change to y with 1 <= A < W0: EXTRA err A - 3; (2) change away from y with A <= W1: EXTRA err A - 3 *)
let shd012 =
  parts 3 (fun v ->
      if not (proc v) then []
      else
        List.concat_map
          (fun p ->
             match kb v p, ab v p, e_of v, l_of v with
             | Some k, Some a, Some e, Some l when k = k_edge && chg v p && check v p ->
               let to_y = s_of v p = yb v p in
               at (to_y && a >= w0 e && a <= w1 l && acc v p (a - 3) && ka v p = Some k_none) 0
               @ at (to_y && a >= 1 && a < w0 e && has_ev v p 2 (a - 3) && ka v p = Some k_none) 1
               @ at ((not to_y) && a <= w1 l && has_ev v p 2 (a - 3)) 2
             | _ -> [])
          pins)

(* SHD-013 (isa 8.5.2, 8.5.4): (0) LEVEL with A >= W1 and s <> Y: LATE err min(L + 1, 255), NONE; (1) later on that
   pin, driven and NONE, a change: a CLAIM (or, with WC = 0, an EXTRA at once) *)
let shd013 () =
  let done0 = Array.make 4 false in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill done0 0 4 false; [])
    else
      hit
        (proc v
         && pins_any (fun p ->
             let r =
               done0.(p) && kb v p = Some k_none && chg v p && (match mdb v p with Some m -> m <> z | None -> false)
               && (ka v p = Some k_claim || (match e_of v with Some e -> has_ev v p 2 (early_err e) | None -> false))
             in
             (match kb v p, ab v p, l_of v with
              | Some k, Some a, Some l when k = k_level && a >= w1 l && s_of v p <> yb v p && has_ev v p 1 (late_err l) && ka v p = Some k_none -> done0.(p) <- true
              | _ -> ());
             r))

(* SHD-014, cases E = 0 and E = 1 (README reading R-D2-1): with E <= 1 a REL is installed; (0) REL pending and a change
   with A <= W0 - 1: EXTRA err A - 3, NONE; (1) a later change on a pin whose REL has resolved and that is still
   released (md Z, NONE): nothing. Label E<e> when both parts were seen with that E *)
let shd014 () =
  let seen = Array.make_matrix 2 2 false and rel_done = Array.make 4 false in
  fun (v : P.view) ->
    if v.P.rst then (Array.iter (fun a -> Array.fill a 0 2 false) seen; Array.fill rel_done 0 4 false; [])
    else if not (proc v) then []
    else
      match e_of v with
      | Some e when e <= 1 ->
        let got = ref false in
        List.iter
          (fun p ->
             (match kb v p, ab v p with
              | Some k, Some a when k = k_rel && chg v p && a <= w0 e - 1 && has_ev v p 2 (a - 3) && ka v p = Some k_none -> seen.(e).(0) <- true; got := true
              | _ -> ());
             if rel_done.(p) && kb v p = Some k_none && mdb v p = Some z && chg v p && quiet v p then (seen.(e).(1) <- true; got := true);
             if kb v p = Some k_rel && ka v p <> Some k_rel then rel_done.(p) <- true;
             if mdb v p <> Some z then rel_done.(p) <- false)
          pins;
        if !got && seen.(e).(0) && seen.(e).(1) then [ sp "E%d" e ] else []
      | _ -> []

(* SHD-015 (isa 8.5.3 L7211-L7226, 8.6.3 step 3 REL): E >= 2, a REL event (md driven -> Z): (0) nothing pending:
   NONE at once, no report; (1) a CLAIM/ICLAIM pending and ok (ICLAIM, or age <= E - 3): no report, NONE; (2) a CLAIM
   pending and not ok: EXTRA err -a-3, NONE *)
let shd015 =
  parts 3 (fun v ->
      if not (proc v) then []
      else
        match e_of v with
        | Some e when e >= 2 ->
          List.concat_map
            (fun p ->
               match mev v p, kb v p, ab v p with
               | Mrel _, Some k, Some a when check v p ->
                 at (k = k_none && ka v p = Some k_none && quiet v p) 0
                 @ at ((k = k_iclaim || (k = k_claim && a <= e - 3)) && ka v p = Some k_none && quiet v p) 1
                 @ at (k = k_claim && a > e - 3 && has_ev v p 2 (-a - 3) && ka v p = Some k_none) 2
               | _ -> [])
            pins
        | _ -> [])

(* SHD-016 (isa 8.5.4 L7227-L7245, 8.6.3 step 3 EDGE): CLAIM of age a <= E - 3, EDGE to the claimed level (s = y):
   ACCEPT err -a-3, NONE *)
let shd016 =
  st (fun v ->
      proc v
      && List.exists
        (fun p ->
           match kb v p, ab v p, e_of v, mev v p with
           | Some k, Some a, Some e, Medge y when k = k_claim -> a <= e - 3 && s_of v p = Some y && acc v p (-a - 3) && ka v p = Some k_none
           | _ -> false)
        pins)
(* SHD-017: CLAIM/ICLAIM pending, EDGE to the other level (s <> y): EXTRA err -min(E + 1, 256), EDGE(y) installed *)
let claim_other ~kinds v =
  proc v
  && List.exists
    (fun p ->
       match kb v p, e_of v, mev v p with
       | Some k, Some e, Medge y when List.mem k kinds -> s_of v p <> Some y && s_of v p <> None && has_ev v p 2 (early_err e) && ka v p = Some k_edge && ya v p = Some y
       | _ -> false)
    pins
let shd017 = st (claim_other ~kinds:[ k_claim; k_iclaim ])
(* SHD-018: CLAIM/ICLAIM absorbed by a LEVEL event: no report, LEVEL installed. Reading R-D2-14 = RD-124 (ruling W6-46
   (3)): the bin's "Claim" is the isa's claim of 8.6.3 step 3, "claim := K in {CLAIM, ICLAIM}" (L7367), whose LEVEL
   branch says "a claim is absorbed" (L7370): both kinds hit. Round 2: the plain CLAIM case is in the batch
   (d2-claim-level, review section 1.1) with the plants shd018-iclaim-only and shd018-claim-kind-only *)
let claim_level ~kinds v =
  proc v && List.exists (fun p -> (match kb v p with Some k -> List.mem k kinds | None -> false) && (match mev v p with Mlevel _ -> true | _ -> false) && quiet v p && ka v p = Some k_level) pins
let shd018 = st (claim_level ~kinds:[ k_claim; k_iclaim ])
(* SHD-019 (isa 8.6.3 step 4, WC = 0): E <= 2, a change on a driven steady pin (NONE) with no event: EXTRA err -(E+1) in
   that row, NONE *)
let shd019 =
  st (fun v ->
      proc v
      && match e_of v with
      | Some e when e <= 2 ->
        List.exists (fun p -> kb v p = Some k_none && chg v p && (match mdb v p with Some m -> m <> z | None -> false) && mev v p = Mnone && has_ev v p 2 (early_err e) && ka v p = Some k_none) pins
      | _ -> false)
(* SHD-020: E = 3: (0) a change with an EDGE to that level in the same row (claim age 0): ACCEPT err -3; (1) a change
   with no event on a driven steady pin: EXTRA err -4 in that row *)
let shd020 =
  parts 2 (fun v ->
      if not (proc v && e_of v = Some 3) then []
      else
        List.concat_map
          (fun p ->
             if not (kb v p = Some k_none && chg v p) then []
             else
               (match mev v p with Medge y -> at (s_of v p = Some y && acc v p (-3) && ka v p = Some k_none) 0 | _ -> [])
               @ at (mev v p = Mnone && (match mdb v p with Some m -> m <> z | None -> false) && has_ev v p 2 (-4)) 1)
          pins)

(* SHD-021 (isa 8.5.5 L7246-L7256, 8.6.3 step 3): EDGE pending, not resolved in step 1, a new event: FW 0x41 err A - 3,
   the new event installed (EDGE(y)/LEVEL(y) with Y = y) (plant ~off: err A - 3 + off) *)
let shd021 ?(off = 0) () =
  st (fun v ->
      proc v
      && List.exists
        (fun p ->
           match kb v p, ab v p, l_of v with
           | Some k, Some a, Some l when k = k_edge && a < w1 l && not (chg v p) ->
             has_fw41 v p (a - 3 + off)
             && (match mev v p with
                 | Medge y -> ka v p = Some k_edge && ya v p = Some y
                 | Mlevel y -> ka v p = Some k_level && ya v p = Some y
                 | Mrel _ -> true
                 | Mnone -> false)
           | _ -> false)
        pins) ()
(* SHD-022, cases LEVEL, REL, LRN (pending kind): an event (model event or a learn slot start) while it is pending:
   FW 0x41 err A - 3 *)
let shd022 () v =
  if not (proc v) then []
  else
    uniq
      (List.concat_map
         (fun p ->
            match kb v p, ab v p with
            | Some k, Some a when (event v p || learn_outb v = Some p) && has_fw41 v p (a - 3) ->
              if k = k_level then [ "LEVEL" ] else if k = k_rel then [ "REL" ] else if k = k_lrn then [ "LRN" ] else []
            | _ -> [])
         pins)
(* SHD-023 (isa 8.6.3: step 1 resolves before step 3): EDGE/LEVEL with A >= W1, or REL with A >= W0 - 1, and a model
   event in that row: no FW 0x41, the new prediction installed *)
let shd023 =
  st (fun v ->
      proc v
      && List.exists
        (fun p ->
           match kb v p, ab v p, e_of v, l_of v with
           | Some k, Some a, Some e, Some l ->
             ((k = k_edge || k = k_level) && a >= w1 l || (k = k_rel && a >= w0 e - 1))
             && event v p && fw41s v p = []
             && (ka v p = Some k_edge || ka v p = Some k_level || ka v p = Some k_rel)
           | _ -> false)
        pins)

(* SHD-024 (isa 8.5.6 L7279-L7293 example): E = L = 5, an ACCEPT err 0 on pin p in cycle r, then a CLAIM started in r + 4
   accepted by an EDGE to the claimed level, no report on p between *)
let shd024 () =
  let acc0 = Array.make 4 None in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill acc0 0 4 None; [])
    else
      hit
        (proc v && el55 v
         && pins_any (fun p ->
             let r =
               match acc0.(p), cyc v, kb v p, ab v p, mev v p with
               | Some r0, Some c, Some k, Some a, Medge y when k = k_claim -> c - a = r0 + 4 && s_of v p = Some y && acc v p (-a - 3) && pevs v p = []
               | _ -> false
             in
             if pevs v p <> [] then acc0.(p) <- None;
             (match kb v p, ab v p, cyc v with Some k, Some 3, Some c when k = k_edge && acc v p 0 -> acc0.(p) <- Some c | _ -> ());
             r))

(* SHD-025 (isa 8.2.1 L7051-L7056, 8.6.3 L7402-L7405): the first processed row in which a new SHADOW_EL value is in
   effect, a pending EDGE/LEVEL with W1(new) <= A < W1(old): resolved in that row (NONE after) *)
let shd025 () =
  let prev = ref None in
  fun (v : P.view) ->
    if v.P.rst then (prev := None; [])
    else if not (proc v) then []
    else
      let cur = cfg v 0 0x19 in
      let r =
        match !prev, cur with
        | Some o, Some n when o <> n ->
          let lo = (o lsr 8) land 0xFF and ln = (n lsr 8) land 0xFF in
          List.exists (fun p -> (kb v p = Some k_edge || kb v p = Some k_level) && ge (ab v p) (w1 ln) && lt (ab v p) (w1 lo) && ka v p = Some k_none) pins
        | _ -> false
      in
      prev := cur;
      hit r

(* SHD-026 (isa 8.4.1 L7115-L7123, 8.4.2 L7133-L7137, 8.2.1): (0) the first processed row with a new VPIN_OD bit of a
   CHECK pin, md under the old and the new OD different: no event, K and Y kept; (1) later on that pin, NONE, released
   by the new OD (OE 1: push-pull it would be driven), a change: nothing.
   Round 2 (review docs/plans/w6-d2-review/review.md section 1, SHD-026 row; ruling W6-46 (4)): [write_row] also judges
   the row h of the VPIN_OD write (a host write OP or an instruction write to 0x12; d2-od-write offset 4), where
   MD(h+1) is still taken with the OD as held in h: no model event on p, no divergence event of p, K and Y kept (K not
   NONE as exported). Part 0 then needs the last write row before it to have shown that on p. Round 1 judged only the
   row h+1 ([write_row] false: the plant shd026-write-row-not-judged), which a run with an event in the write row also
   meets (d2-od-write-ev: LEVEL(1) of a SETX in the write row) *)
let shd026_w ~write_row () =
  let prev = ref None and done0 = Array.make 4 false and wr = Array.make 4 true in
  fun (v : P.view) ->
    if v.P.rst then (prev := None; Array.fill done0 0 4 false; Array.fill wr 0 4 true; [])
    else begin
      if write_row && live v && cfg_written v 0 0x12 then
        List.iter (fun p -> wr.(p) <- mev v p = Mnone && pevs v p = [] && kb v p <> None && ka v p = kb v p && ya v p = yb v p) pins;
      if not (proc v) then []
      else
      let cur = cfg v 0 0x12 in
      let r =
        pins_any (fun p ->
            let r1 =
              done0.(p) && kb v p = Some k_none && chg v p && od v p && mdb v p = Some z
              && md_of v p ~od:false (cb v 0 "OUT", cb v 0 "OE") <> Some z && quiet v p && ka v p = Some k_none
            in
            (match !prev, cur with
             | Some o, Some n when check v p && bit o p <> bit n p ->
               let old_md = md_of v p ~od:(bit o p) (cb v 0 "OUT", cb v 0 "OE") in
               if old_md <> mdb v p && pevs v p = [] && ka v p = kb v p && ya v p = yb v p && kb v p <> None && ((not write_row) || wr.(p)) then
                 done0.(p) <- true
             | _ -> ());
            r1)
      in
      prev := cur;
      hit r
    end
let shd026 = shd026_w ~write_row:r2

(* SHD-027 (isa 8.6.2, L7406): rows of core0 HALTED in SHADOW (the START row included) with a pin pending (EDGE,
   LEVEL, REL, LRN, CLAIM, ICLAIM): K, Y, A unchanged and no report; the first processed row after them starts from
   the same state *)
let shd027 () =
  let fr = Array.make 4 None in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill fr 0 4 None; [])
    else if not (live v && shadow v) then []
    else if halted_b v 0 && not (reset_op v 0) then begin
      List.iter
        (fun p ->
           let s0 = (kb v p, yb v p, ab v p) in
           if (pending (kb v p) || claimk (kb v p)) && (ka v p, ya v p, aa v p) = s0 && pevs v p = [] then
             (match fr.(p) with Some (s, true) when s <> s0 -> fr.(p) <- Some (s, false) | Some _ -> () | None -> fr.(p) <- Some (s0, true))
           else fr.(p) <- Some (s0, false))
        pins;
      []
    end
    else if proc v then begin
      let r = pins_any (fun p -> match fr.(p) with Some (s, true) -> s = (kb v p, yb v p, ab v p) | _ -> false) in
      Array.fill fr 0 4 None;
      hit r
    end
    else []

(* SHD-034 (isa 8.6.4 L7410-L7425): (0) LATE with L = 255: err 255; (1) EXTRA -(E+1) with E = 255: err -256; (2) EDGE
   with A = 258 and a change away from Y: EXTRA err A - 3 = 255 *)
let shd034 =
  parts 3 (fun v ->
      if not (proc v) then []
      else
        List.concat_map
          (fun p ->
             at (l_of v = Some 255 && has_ev v p 1 255) 0
             @ at (e_of v = Some 255 && has_ev v p 2 (-256)) 1
             @ at (kb v p = Some k_edge && ab v p = Some 258 && chg v p && has_ev v p 2 255) 2)
          pins)
(* SHD-035 (isa 8.6.1: A saturates at 511): an ICLAIM with A = 511 before and after (plant ~sat: the bound) *)
let shd035 ?(sat = 511) () = st (fun v -> proc v && List.exists (fun p -> kb v p = Some k_iclaim && ab v p = Some sat && aa v p = Some sat) pins) ()
(* SHD-036 (isa 8.6.3 notes): (0) LATE/EXTRA on two CHECK pins in one row; (1) a LATE/EXTRA and an FW 0x41 on one pin
   in one row *)
let shd036 =
  parts 2 (fun v ->
      if not (proc v) then []
      else
        let lp = List.filter (fun p -> les v p <> []) pins in
        at (List.length lp >= 2) 0 @ at (List.exists (fun p -> les v p <> [] && fw41s v p <> []) pins) 1)
(* SHD-037 (isa 8.2.2 L7065-L7072): an accepted switch-MODE OP to DRIVE (core0 halted, MODE 1 -> 0): every pin NONE
   with Y = A = 0, some pin's state not that before *)
let shd037 =
  st (fun v ->
      live v && ctrl v = Some (0, 5) && halted_b v 0 && shadow v && ca v 0 "MODE" = Some 0
      && List.for_all (fun p -> ka v p = Some k_none && ya v p = Some 0 && aa v p = Some 0) pins
      && List.exists (fun p -> (kb v p, yb v p, ab v p) <> (Some 0, Some 0, Some 0)) pins)
(* SHD-038 (isa 8.6.3 step 0, L7323-L7325): K = START in a processed row in which a SETV retires with a model event on
   that pin: LEVEL(md(u+1)) installed, no report *)
let shd038 =
  st (fun v ->
      proc v
      && (match wret v 0 with Some w -> is_setv w | None -> false)
      && List.exists (fun p -> kb v p = Some k_start && event v p && (match mda v p with Some m -> m <> z && ka v p = Some k_level && ya v p = Some m | None -> false) && quiet v p) pins)
(* SHD-039 (isa 8.6.3 step 0, 8.10.2): K = START in a processed row u in which a learn OUTB to that pin retires: no LRN
   in u, and through u + 3 + L no LRN on that pin and ISR_CNT as before u; hit in u + 3 + L *)
let shd039 () =
  let tr = ref None in
  fun (v : P.view) ->
    if v.P.rst then (tr := None; [])
    else
      let r =
        match !tr, cyc v with
        | Some (p, u, n, isr), Some c when c > u && c <= u + 3 + n ->
          if kb v p = Some k_lrn || ka v p = Some k_lrn || ga v "ISR_CNT" <> Some isr then (tr := None; false)
          else if c = u + 3 + n then (tr := None; true)
          else false
        | _ -> false
      in
      (match learn_outb v, cyc v, l_of v, gb v "ISR_CNT" with
       | Some p, Some c, Some n, Some isr when proc v && kb v p = Some k_start && ka v p <> Some k_lrn && ga v "ISR_CNT" = Some isr -> tr := Some (p, c, n, isr)
       | _ -> ());
      hit r
(* SHD-041, cases E = 0, 1, 2 (isa 8.6.3 steps 2-3): a change with an EDGE to that level in the same row on a NONE pin:
   EXTRA err -3, nothing installed *)
let shd041 () v =
  if not (proc v) then []
  else
    match e_of v with
    | Some e when e <= 2 ->
      if List.exists (fun p -> kb v p = Some k_none && chg v p && (match mev v p with Medge y -> s_of v p = Some y | _ -> false) && has_ev v p 2 (-3) && ka v p = Some k_none) pins
      then [ sp "E%d" e ] else []
    | _ -> []
(* SHD-042, cases E = 0, 1: a change with a REL event in the same row: EXTRA err -3, NONE (no REL installed) *)
let shd042 () v =
  if not (proc v) then []
  else
    match e_of v with
    | Some e when e <= 1 ->
      if List.exists (fun p -> chg v p && (match mev v p with Mrel _ -> true | _ -> false) && has_ev v p 2 (-3) && ka v p = Some k_none) pins then [ sp "E%d" e ] else []
    | _ -> []
(* SHD-043: E <= 2, a change in the row of a learn slot start on a NONE pin: EXTRA err -3, LRN with Y = 0 *)
let shd043 =
  st (fun v ->
      proc v && le (e_of v) 2
      && List.exists (fun p -> learn_outb v = Some p && kb v p = Some k_none && chg v p && has_ev v p 2 (-3) && ka v p = Some k_lrn && ya v p = Some 0) pins)
(* SHD-044 (isa 8.6.3 step 3): a CLAIM installed under E0, E lowered to E1 < E0 while it is pending, its age a with
   E1 - 3 < a <= E0 - 3 when the next event arrives: EXTRA err -a-3 *)
let shd044 () =
  let e_at = Array.make 4 None in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill e_at 0 4 None; [])
    else if not (proc v) then []
    else
      hit
        (pins_any (fun p ->
             let r =
               match e_at.(p), e_of v, kb v p, ab v p with
               | Some e0, Some e1, Some k, Some a when k = k_claim && event v p -> e1 < e0 && a <= e0 - 3 && a > e1 - 3 && has_ev v p 2 (-a - 3)
               | _ -> false
             in
             if ka v p = Some k_claim && kb v p <> Some k_claim then e_at.(p) <- e_of v;
             if ka v p <> Some k_claim then e_at.(p) <- None;
             r))
(* SHD-045 (isa 8.6.3 notes, 8.9.3, 8.9.4): a prediction installed under L0, L lowered below L0 while pending; a row
   with two LATE/EXTRA of that pin: the counter adds every event of the row (saturating), and with the latch empty it
   takes the steps 1-2 event, here the LATE of the resolving EDGE/LEVEL (A >= W1) *)
let shd045 () =
  let l_at = Array.make 4 None in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill l_at 0 4 None; [])
    else if not (proc v) then []
    else
      hit
        (pins_any (fun p ->
             let r =
               match l_at.(p), l_of v, kb v p, ab v p, bv v "DIVCNT", av v "DIVCNT" with
               | Some l0, Some l1, Some k, Some a, Some d0, Some d1 when (k = k_edge || k = k_level) && List.length (les v p) = 2 ->
                 l1 < l0 && a >= w1 l1
                 && d1 = min 255 (d0 + List.length (events v))
                 && lb v "KIND" = Some 0 && la v "KIND" = Some 1 && la v "VPIN" = Some p
               | _ -> false
             in
             if pending (ka v p) && aa v p = Some 1 then l_at.(p) <- l_of v;
             r))
(* SHD-046 (isa 8.2.2 L7065-L7072): switch-MODE SHADOW -> SHADOW with core0 halted: every CHECK pin START with no
   report, INIT_HOLD 0 and LEARN.LVL/VALID/REQ 0 after; before it an EDGE and an ICLAIM pending on CHECK pins,
   INIT_HOLD 1 and LEARN.REQ or VALID 1 *)
let shd046 =
  st (fun v ->
      live v && ctrl v = Some (0, 6) && halted_b v 0 && shadow v && ca v 0 "MODE" = Some 1 && core0_pevs v = []
      && List.for_all (fun p -> (not (check v p)) || ka v p = Some k_start) pins
      && List.exists (fun p -> check v p && kb v p = Some k_edge) pins
      && List.exists (fun p -> check v p && kb v p = Some k_iclaim) pins
      && gb v "INIT_HOLD" = Some 1 && ga v "INIT_HOLD" = Some 0
      && (gb v "LEARN.REQ" = Some 1 || gb v "LEARN.VALID" = Some 1)
      && List.for_all (fun n -> ga v ("LEARN." ^ n) = Some 0) [ "LVL"; "VALID"; "REQ" ])
(* SHD-047: switch-MODE DRIVE -> DRIVE (core0 halted, MODE 0): MODE, the per-pin state, INIT_HOLD, the LEARN interface
   and OP_REJ unchanged *)
let shd047 =
  st (fun v ->
      live v && ctrl v = Some (0, 5) && halted_b v 0 && cb v 0 "MODE" = Some 0 && same v "MODE"
      && List.for_all (fun p -> same v (sn p "K") && same v (sn p "Y") && same v (sn p "A")) pins
      && same v "INIT_HOLD" && List.for_all (fun n -> same v ("LEARN." ^ n)) [ "LVL"; "VALID"; "REQ" ]
      && bv v "OP_REJ" <> None && bv v "OP_REJ" = av v "OP_REJ")

let preds_real : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } and l id ls f = { P.id; cases = P.Labels ls; make = f } in
  [ s "SHD-001" shd001; s "SHD-002" shd002; s "SHD-003" shd003; s "SHD-004" (shd004 ~d:0); s "SHD-005" shd005; s "SHD-006" shd006; s "SHD-007" shd007;
    s "SHD-008" shd008; s "SHD-009" shd009; s "SHD-010" shd010; s "SHD-011" shd011; s "SHD-012" shd012; s "SHD-013" shd013;
    l "SHD-014" [ "E0"; "E1" ] shd014; s "SHD-015" shd015; s "SHD-016" shd016; s "SHD-017" shd017; s "SHD-018" shd018; s "SHD-019" shd019;
    s "SHD-020" shd020; s "SHD-021" (shd021 ~off:0); l "SHD-022" [ "LEVEL"; "REL"; "LRN" ] shd022; s "SHD-023" shd023; s "SHD-024" shd024;
    s "SHD-025" shd025; s "SHD-026" shd026; s "SHD-027" shd027; s "SHD-034" shd034; s "SHD-035" (shd035 ~sat:511); s "SHD-036" shd036;
    s "SHD-037" shd037; s "SHD-038" shd038; s "SHD-039" shd039; l "SHD-041" [ "E0"; "E1"; "E2" ] shd041; l "SHD-042" [ "E0"; "E1" ] shd042;
    s "SHD-043" shd043; s "SHD-044" shd044; s "SHD-045" shd045; s "SHD-046" shd046; s "SHD-047" shd047 ]
(* ---- round 2, review docs/plans/w6-d2-review/review.md section 6 (ruling W6-46 (5)): SHD-032 and SHD-040 *)
(* SHD-032 (isa 8.4.3 L7172-L7173, 3.11.1): core1 DRIVE checked by core0 SHADOW through the on-chip readback: in a
   processed row, a CHECK pin p of core0 whose INSEL[p] selects a uio pad j (VIS code 5 + j, V bit 5 + j: tools/lockstep
   README H.8 M = V AND NOT (RBE2 << 5)) whose output select (OSEL_UIO.j as held) is a vpin of core1 (codes 5-8, isa
   2.15.4: 1 + 4n + i), core1 in DRIVE (core1.MODE 0), the pad masked (RBE2 bit j as held: VIS is the readback rbv2,
   3.11.1 mask_u = sd_u(c - 2)), an ACCEPT on p and no LATE / EXTRA / FW 0x41 of p in the row. [core] is the core
   whose vpins the select must name (1; the plant shd032-own-core reads 0: core0 checking its own drive) *)
let shd032_w ~core =
  st (fun v ->
      proc v
      && List.exists
        (fun p ->
           check v p
           && match insel v 0 p with
           | Some c when c >= 5 && c <= 12 ->
             let j = c - 5 in
             (match bv v (sp "OSEL_UIO.%d" j) with Some o -> o >= 1 + (4 * core) && o <= 4 + (4 * core) | None -> false)
             && cb v core "MODE" = Some 0
             && (match bv v "RBE2" with Some m -> bit m j | None -> false)
             && accs v p <> [] && pevs v p = []
           | _ -> false)
        pins)
let shd032 = shd032_w ~core:1
(* SHD-040 (isa 8.6.5 L7437-L7442, 8.6.3 step 0 L7322-L7325, 7.3.1): the refetch row u after START (RUN FETCH as held:
   the first processed row) with a tick in it that emits a TXHOLD bit (TXHOLD.VALID 1 -> 0, no instruction retires in a
   refetch row, so the latch write is the engine's) on VP_A with K = START before: the write is a model event on VP_A
   and step 0 installs LEVEL(mn) when mn is driven, NONE when mn = Z; nothing else is processed (no FW 0x41, no
   report, no ACCEPT). [as_event] true: the plant shd040-event-processed (the event processed by step 3: EDGE
   installed) *)
let shd040_w ~as_event =
  st (fun v ->
      proc v && run_b v 0 = Some 1 && tick v 0 && gb v "TXHOLD.VALID" = Some 1 && ga v "TXHOLD.VALID" = Some 0
      && match vpa v with
      | Some a ->
        kb v a = Some k_start && event v a && quiet v a
        && (match mda v a, mev v a with
            | Some m, Medge y when as_event -> m <> z && ka v a = Some k_edge && ya v a = Some y
            | Some m, _ when not as_event -> if m <> z then ka v a = Some k_level && ya v a = Some m else ka v a = Some k_none
            | _ -> false)
      | None -> false)
let shd040 = shd040_w ~as_event:false
let preds_r2 : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  [ s "SHD-032" shd032; s "SHD-040" shd040 ]
let preds = sw preds_real @ sw2 preds_r2

let my_stims =
  [ s1_claim_accept; s1_claim_expire; s1_counter_sat; s1_core_reset; s1_mode_switch; s1_check_write; s1_el_write; s1_od; s1_init_claim; s1_halted_freeze;
    s1_extra_clear; s1_rel; s1_overlap; l1_e_req_ovl; u3_init028; d2_on_time; d2_glitch; d2_od_ack0; d2_edge; d2_rel_e1; d2_rel_e5; d2_level_late; d2_e3;
    d2_rel_overlap; d2_od_write; d2_err_ext; d2_age_sat; d2_two_pins; d2_start_setv; d2_start_learn; d2_attrib; d2_e012_edge; d2_e01_rel; d2_learn_chg;
    d2_e_decrease; d2_l_decrease; d2_shadow_shadow; d2_drive_drive; d2_start_shadow;
    (* round 2 *) d2_claim_level; d2_od_write_ev; d2_shd032; d2_shd040 ]
let stims = List.map pair my_stims

(* every row below is the offset named in the stimulus comments (isa 8.6.3 read before any run), row = t0 + k + 3 *)
let expects : P.expect list =
  let e x bin lab k = ex x.lname bin lab (fk x k) and n x bin lab = ex x.lname bin lab P.Never in
  [ e d2_start_shadow "SHD-001" "-" 12; e s1_check_write "SHD-002" "-" 17; e s1_core_reset "SHD-003" "-" 13; e d2_on_time "SHD-004" "-" 15;
    e s1_claim_accept "SHD-005" "-" 34; e s1_claim_expire "SHD-006" "-" 23; e s1_claim_accept "SHD-007" "-" 15; e s1_claim_expire "SHD-008" "-" 23;
    e d2_glitch "SHD-009" "-" 16; e d2_od_ack0 "SHD-010" "-" 10; e s1_od "SHD-011" "-" 7; e d2_edge "SHD-012" "-" 22; e d2_level_late "SHD-013" "-" 13;
    e s1_rel "SHD-014" "E0" 13; e d2_rel_e1 "SHD-014" "E1" 22; n s1_rel "SHD-014" "E1"; e d2_rel_e5 "SHD-015" "-" 42; e s1_claim_accept "SHD-016" "-" 15;
    e d2_level_late "SHD-017" "-" 14; e u3_init028 "SHD-017" "-" 12; e s1_init_claim "SHD-018" "-" 7; e s1_extra_clear "SHD-019" "-" 9;
    e d2_e3 "SHD-020" "-" 14; e s1_counter_sat "SHD-021" "-" 5; e s1_overlap "SHD-022" "LEVEL" 6; e d2_rel_overlap "SHD-022" "REL" 9;
    e l1_e_req_ovl "SHD-022" "LRN" 12; e d2_rel_overlap "SHD-023" "-" 12; e d2_attrib "SHD-024" "-" 20; e s1_el_write "SHD-025" "-" 17;
    e d2_od_write "SHD-026" "-" 10; e s1_halted_freeze "SHD-027" "-" 11; e d2_err_ext "SHD-034" "-" 532; e d2_age_sat "SHD-035" "-" 517;
    e d2_two_pins "SHD-036" "-" 18; e s1_mode_switch "SHD-037" "-" 11; e d2_start_setv "SHD-038" "-" 10; e d2_start_learn "SHD-039" "-" 14;
    e d2_e012_edge "SHD-041" "E0" 8; e d2_e012_edge "SHD-041" "E1" 11; e d2_e012_edge "SHD-041" "E2" 14; e d2_e01_rel "SHD-042" "E0" 8;
    e d2_e01_rel "SHD-042" "E1" 16; e d2_learn_chg "SHD-043" "-" 10; e d2_e_decrease "SHD-044" "-" 15; e d2_l_decrease "SHD-045" "-" 16;
    e d2_shadow_shadow "SHD-046" "-" 14; e d2_drive_drive "SHD-047" "-" 0;
    (* Never rows: the claim of s1-claim-accept is accepted, not expired; d2-rel-e5 has no change on the released pin *)
    n s1_claim_accept "SHD-008" "-"; n d2_rel_e5 "SHD-014" "E0";
    (* round 2, written before the run from the d2-claim-level comment: the CLAIM of 16 absorbed by LEVEL(0) at 22 *)
    e d2_claim_level "SHD-018" "-" 22;
    (* round 2, written before the run from the d2-od-write-ev comment: an event in the write row *)
    n d2_od_write_ev "SHD-026" "-";
    (* round 2, step 5, written before the run from the stimulus comments *)
    e d2_shd032 "SHD-032" "-" 11; e d2_shd040 "SHD-040" "-" 14 ]

let plants : P.plant list =
  [ { P.plant = "shd004-err-plus1"; target = "SHD-004"; wrong = shd004 ~d:1 };
    { P.plant = "shd021-err-a"; target = "SHD-021"; wrong = shd021 ~off:3 };
    { P.plant = "shd035-sat-510"; target = "SHD-035"; wrong = shd035 ~sat:510 };
    (* round 2 (RD-124): "Claim" read as one kind only; ICLAIM only is killed by d2-claim-level (a plain CLAIM), CLAIM
       only by s1-init-claim (its only absorbed claim is the ICLAIM of 6) *)
    { P.plant = "shd018-iclaim-only"; target = "SHD-018"; wrong = st (claim_level ~kinds:[ k_iclaim ]) };
    { P.plant = "shd018-claim-kind-only"; target = "SHD-018"; wrong = st (claim_level ~kinds:[ k_claim ]) };
    (* round 2: SHD-026 without the write row (the round-1 predicate); killed by d2-od-write-ev *)
    { P.plant = "shd026-write-row-not-judged"; target = "SHD-026"; wrong = shd026_w ~write_row:false };
    (* round 2, step 5: SHD-032 read as core0 checking its own drive (the select names a core0 vpin); SHD-040 with the
       START cycle's event processed by step 3 (EDGE installed) instead of absorbed by step 0 *)
    { P.plant = "shd032-own-core"; target = "SHD-032"; wrong = shd032_w ~core:0 };
    { P.plant = "shd040-event-processed"; target = "SHD-040"; wrong = shd040_w ~as_event:true } ]

(* stated before the run (plan 定19): SHD-004 with err 1 never hits d2-on-time (ACCEPT 0); SHD-021 with err A never hits
   s1-counter-sat (0x41 err A - 3); SHD-035 at A = 510 hits the row before (516: A 510 before, 511 after is not 510:
   never) *)
let predict =
  [ pr "shd004-err-plus1" d2_on_time.lname "SHD-004" "-" (Some (rk d2_on_time 15)) None;
    pr "shd021-err-a" s1_counter_sat.lname "SHD-021" "-" (Some (rk s1_counter_sat 5)) None;
    pr "shd035-sat-510" d2_age_sat.lname "SHD-035" "-" (Some (rk d2_age_sat 517)) None;
    (* round 2, stated before the run: d2-claim-level has no ICLAIM, s1-init-claim no plain CLAIM absorbed by a LEVEL
       (its SETV vp0=0 at 13 is an EDGE, met at 16) *)
    pr "shd018-iclaim-only" d2_claim_level.lname "SHD-018" "-" (Some (rk d2_claim_level 22)) None;
    pr "shd018-claim-kind-only" s1_init_claim.lname "SHD-018" "-" (Some (rk s1_init_claim 7)) None;
    (* round 2, stated before the run: without the write row the release at 12 of d2-od-write-ev completes the bin *)
    pr "shd026-write-row-not-judged" d2_od_write_ev.lname "SHD-026" "-" None (Some (rk d2_od_write_ev 12));
    (* round 2, step 5, stated before the run: d2-shd032's pad is core1's; d2-shd040's START cycle installs LEVEL *)
    pr "shd032-own-core" d2_shd032.lname "SHD-032" "-" (Some (rk d2_shd032 11)) None;
    pr "shd040-event-processed" d2_shd040.lname "SHD-040" "-" (Some (rk d2_shd040 14)) None ]

let batch : P.batch = { P.batch = "b19-shd"; preds; stims; expects; plants }
