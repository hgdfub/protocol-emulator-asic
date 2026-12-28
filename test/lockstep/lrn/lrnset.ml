(* test/lockstep/lrn/lrnset.ml: the directed LEARN V2 run set of core0 (set lrn1) and the U3-bin stimuli (set u3)
   (plan W6 row W6-C4, ruling W6-27; role 乙, 2026-12-01). Contract: docs/plans/w6-c4/README.md sections 3 and 5,
   written before this code. Spec citations: isa = docs/specs/isa.md at tag s13-w5a (82b793c7): §2.4 L775-L801 (the
   same-cycle ISR table: row 1 L785 ... row 8 L792, Q73 L793, the stall note L795), §8.10 L7602-L7707 (LEARN: 8.10.1
   L7609-L7623 learn OUTB, 8.10.2 L7625-L7639 learn slot, 8.10.3 L7641-L7698 delivery, engine learn, REQ), §8.6
   L7294-L7452 (the per-pin algorithm), §8.9 L7492-L7600 (latch, HALT_ON_DIV), §8.11.3 L7735-L7835 (INIT and its
   claim). Readings: docs/plans/2026-11-19-w4-readings.md RD-116, RD-117, RD-119 - RD-123. Expectations are written
   from those lines by hand; the model is only run to check them (gen) and to mutate them (bad), never read.

   Layout (as test/lockstep/shd/shdset.ml): reset, scrub to cycle 256, core0 INSEL (0x11) = 0x3210 (vpin v reads V
   bit v), SHADOW_EL (0x19) = L << 8 | E, the case's config writes, SHADOW_A (0x18) = CHECK | LEARN << 4, the
   switch-MODE OP of core0 to SHADOW while halted, the program, setup OPs, then from offset 0 (START of core0 unless the
   case says otherwise): V per offset and OPs at offsets. Refetch at offset 1, word i of a straight-line program
   retires at offset 2 + i. "After offset k" = the export after that row. λ = 3: W0 = 3 - E, W1 = 3 + L; a learn slot
   with reference t samples at A = W1, in cycle t + 3 + L. Engine cases: NCO_PER = 10.0 written before START, so
   core0's ticks fall at offsets 10, 20, 30, ... (Tick expectations), VP_A = vp0, TX_EN = 1.

   usage (from the root of the tree; OCaml runs only on the build machine):
     lrnset.exe gen OUTDIR
         writes OUTDIR/<name>.stim for every case and OUTDIR/sets.txt (columns: set name cores kind seed rows md5
         min_retire isa); checks every case's expectations and guards on the model's run of the generated stimulus:
         "LRNGEN <name> ... OK|WRONG <n>" per case, "LRNGEN-WRONG <name>: <expectation>: <what>" per failed
         expectation, "LRNGEN-RD <rd> <name> HOLDS: ..." or "LRNGEN-RD <rd> <name> CONTRADICTED: ..." per reading
         expectation (a contradicted reading is a finding about the model, not a failure), the case's trace
         ("LRNTRACE <name> ...", at most 120 lines a case); last line "LGEN OK <n> stimuli rd_hold=<h>
         rd_contradicted=<c>" (exit 0) or "LGEN ERROR: ..." (exit 2; the stimuli and sets.txt are written all the same)
     lrnset.exe bad
         the checks' own red test: every expectation of every case mutated (as shdset; Tick: delivered flipped and
         one row later; Warn one row later; Acc emptied or every err + 1; Stl flipped; Rd like its inner expectation
         when that holds) must fail on the model's run of its case, plus whole-case plants (LEARN = 0 for a lrn1
         case, CHECK = 0 for a u3 case, a case without activity, a latch where none is expected); "LBAD <plant>
         FAILS-AS-WANTED" or "LBAD <plant> WRONG: the check passed"; last line "LBAD OK <n> planted cases fail" (exit
         0) or "LBAD WRONG ..." (exit 1) *)
open Modelrun_model
module B = Lockstep.Conv.Builder
module S = Lockstep.Stim
module A = Protoemu_asm.Asm

let sp = Printf.sprintf

exception Gen of string

let gerr fmt = Printf.ksprintf (fun m -> raise (Gen m)) fmt

(* ------------------------------------------------------------------ programs and OPs *)
(* a program word: one assembler line (tools/asm, isa 5.10), or a raw word *)
type pw = I of string | W of int

let assemble name (p : pw list) =
  List.map
    (function
      | W w -> w
      | I line -> (
          match A.assemble ~opts:A.default_options ~file:(name ^ ".s") ("        " ^ line ^ "\n") with
          | Error ds -> gerr "assembling %s, line '%s': %s" name line (String.concat " | " (List.map A.format_diag ds))
          | Ok pr -> (
              match pr.A.words with
              | [ w ] -> w.A.value
              | l -> gerr "assembling %s, line '%s': %d words" name line (List.length l))))
    p

let park = I "PARK" (* WAIT !ALWAYS: never retires (isa L2762); the core keeps running, so its cycles are processed *)
let nops n = List.init n (fun _ -> I "NOP")
let start n = B.ctrl n 1
let stop n = B.ctrl n 2
let step n = B.ctrl n 3
let creset n = B.ctrl n 4
let to_shadow n = B.ctrl n 6

(* latch kinds (isa L7508: 01 LATE, 10 EXTRA, 11 FW) *)
let late = 1
let extra = 2
let fw = 3

let nco10 = [ (0x03, 0x0000); (0x02, 0x0A00) ] (* NCO_PER = 10.0 cycles *)
let nco_default = [ (0x03, 0x0000); (0x02, 0x0A00); (0x05, 0x0000); (0x04, 0x0700) ] (* and H = 7.0: INIT needs H >= 4.0 *)
let eng = nco10 @ [ (0x08, 0x0001) ] (* BE_CTL TX_EN; BE_PINS 0: VP_A = vp0, PKT_MODE 0, DIFF 0 *)

(* ------------------------------------------------------------------ cases *)

type ex =
  | Shd of int * int * (int * int * int)  (* after offset k: core0.SHD.<v>.K, .Y, .A *)
  | Fld of int * string * int  (* after offset k: an export item's value *)
  | Cyc of int * int  (* after offset k: LATCH.CYCLE = the cycle counter of offset d *)
  | Ret of int * int  (* core0 retires word i of its program in the row of offset k *)
  | Stl of int * bool  (* core0 stalls (true) or does not stall (false) in the row of offset k *)
  | Nolatch  (* LATCH.KIND = 0 and DIVCNT = 0 after every row from offset 0 *)
  | Tick of int * bool  (* core0 has a tick event in the row of offset k; delivered (true) or engine-owned *)
  | Warn of int * string  (* a model warning of the row of offset k contains the text *)
  | Acc of int * (int * int) list  (* core0's ACCEPTs (vpin, err) of the row of offset k, in any order *)
  | Rd of string * ex  (* a reading of docs/plans/2026-11-19-w4-readings.md: reported HOLDS or CONTRADICTED *)

type case = {
  set : string;  (* lrn1 or u3 *)
  id : string;
  feat : string;
  isa : string;
  e : int;
  l : int;
  check : int;  (* SHADOW_A (0x18): CHECK [3:0], LEARN [4] *)
  cfg : (int * int) list;  (* further core0 config writes, before SHADOW_A *)
  prog : pw list;  (* core0 *)
  setup : Model.op list;  (* one per row, after the program *)
  ops : (int * Model.op) list;  (* at offsets *)
  v : int -> int;  (* V at offset k *)
  rows : int;
  exps : ex list;
}

type row_info = {
  off : int option;
  g0 : string -> int option;  (* the export before the row *)
  g1 : string -> int option;  (* after it *)
  mons : Model.mon array;
  vv : int;
  warns : string list;
  acc : (int * int) list;  (* core0's ACCEPTs (vpin, err) *)
}

type trace = row_info array

let case ?(cfg = []) ?(setup = []) ?(ops = [ (0, start 0) ]) ?(v = fun _ -> 0) ~set ~rows ~e ~l ~check id feat isa prog exps =
  { set; id; feat; isa; e; l; check; cfg; prog; setup; ops; v; rows; exps }

let name_of (x : case) = (if x.set = "lrn1" then "l1-" else "u3-") ^ x.id

let f k nm w = Fld (k, "core0." ^ nm, w)
let req k w = f k "LEARN.REQ" w
let vld k w = f k "LEARN.VALID" w
let lvl k w = f k "LEARN.LVL" w

let latch k ~det ~kind ~vpin ~exp ~obs ~err ?(code = 0) ?pc () =
  [ Fld (k, "LATCH.KIND", kind); Cyc (k, det); Fld (k, "LATCH.CORE", 0); Fld (k, "LATCH.VPIN", vpin); Fld (k, "LATCH.EXPECTED", exp);
    Fld (k, "LATCH.OBSERVED", obs); Fld (k, "LATCH.ERR", err land 0x1FF); Fld (k, "LATCH.CODE", code) ]
  @ (match pc with Some p -> [ Fld (k, "LATCH.PC", p) ] | None -> [])

let from a k = if k >= a then 1 else 0
let within a b k = if k >= a && k <= b then 1 else 0

let lrn1_direct () =
  [ (* E = L = 2: W0 = 1, W1 = 5 *)
    case ~set:"lrn1" "d-basic"
      "learn OUTB vp0 with a side-set vp1.OUT=1, AUTOPULL 1 and one word in the TX FIFO: a learn slot (no OSR, OSR_CNT, autopull or TX FIFO access, no UNDERRUN; the side-set applied); the change at A = 3 accepted (Y = 1); at t + 3 + L the learned level 1: OUT[0] <- 1 and a LEARN insert (ISR = 1, ISR_CNT = 1); REQ 0"
      "L7611-L7623 L7627-L7639 L7643-L7644 L7678-L7680" ~e:2 ~l:2 ~check:0x11 ~rows:16 ~cfg:[ (0x00, 0x0400) ] ~setup:[ B.push 0 0xA5A5 ]
      ~v:(from 5)
      [ I "OUTB vp0, ss vp1.OUT=1"; park ]
      [ Ret (2, 0); Shd (2, 0, (5, 0, 1)); f 2 "TXF.COUNT" 1; f 2 "OSR_CNT" 0; f 2 "UNDERRUN" 0; f 2 "OUT" 2; req 2 0; Acc (5, [ (0, 0) ]);
        Shd (5, 0, (5, 1, 4)); Shd (6, 0, (5, 1, 5)); f 6 "ISR_CNT" 0; Shd (7, 0, (0, 1, 5)); f 7 "ISR" 1; f 7 "ISR_CNT" 1; f 7 "OUT" 3; req 7 0;
        vld 7 0; f 7 "TXF.COUNT" 1; f 15 "UNDERRUN" 0; f 15 "OSR_CNT" 0; Nolatch ];
    case ~set:"lrn1" "d-extra-second"
      "learn slot on vp0: a change at A = 1 accepted (err -2), a second change at A = 3 EXTRA err 0 while the slot goes on; the learned level s(t + 5) = 0 inserted"
      "L7627-L7633 L7444-L7445 L7643-L7644" ~e:2 ~l:2 ~check:0x11 ~rows:14 ~v:(within 3 4)
      [ I "OUTB vp0"; park ]
      ([ Ret (2, 0); Shd (2, 0, (5, 0, 1)); Acc (3, [ (0, -2) ]); Shd (3, 0, (5, 1, 2)) ]
       @ latch 5 ~det:5 ~kind:extra ~vpin:0 ~exp:1 ~obs:0 ~err:0 ~pc:1 ()
       @ [ Shd (5, 0, (5, 1, 4)); Shd (7, 0, (0, 1, 5)); f 7 "ISR" 0; f 7 "ISR_CNT" 1; f 7 "OUT" 0; Fld (13, "DIVCNT", 1) ]);
    (* E = 1, L = 3: W0 = 2, W1 = 6 *)
    case ~set:"lrn1" "d-extra-early"
      "learn slot on vp0, a change at A = 1 < W0 = 2: EXTRA err -2, the slot goes on; the learned level s(t + 6) = 1 inserted"
      "L7627-L7628 L7633 L7643-L7644" ~e:1 ~l:3 ~check:0x11 ~rows:14 ~v:(from 3)
      [ I "OUTB vp0"; park ]
      (latch 3 ~det:3 ~kind:extra ~vpin:0 ~exp:0 ~obs:1 ~err:(-2) ~pc:1 ()
       @ [ Shd (3, 0, (5, 0, 2)); Shd (7, 0, (5, 0, 6)); f 7 "ISR_CNT" 0; Shd (8, 0, (0, 0, 6)); f 8 "ISR" 1; f 8 "ISR_CNT" 1; f 8 "OUT" 1 ]);
    (* E = L = 2 *)
    case ~set:"lrn1" "d-ldrop"
      "OUTB vp0, ss vp0.OE=1: a learn slot and the LEVEL(0) of the side-set in one cycle: overlap drop FW 0x41 err -3, LEVEL(0) installed, no LEARN insert"
      "L7311-L7314 L7356 L7361-L7364 L7617-L7618" ~e:2 ~l:2 ~check:0x11 ~rows:14
      [ I "OUTB vp0, ss vp0.OE=1"; park ]
      (latch 2 ~det:2 ~kind:fw ~vpin:0 ~exp:0 ~obs:0 ~err:(-3) ~code:0x41 ~pc:0 ()
       @ [ Ret (2, 0); Shd (2, 0, (3, 0, 1)); f 2 "OE" 1; Shd (7, 0, (0, 0, 5)); f 8 "ISR_CNT" 0; f 13 "ISR_CNT" 0; Fld (13, "DIVCNT", 1); req 13 0 ]) ]

(* E = L = 0: W0 = W1 = 3, a learn slot with reference t samples in cycle h = t + 3; the line levels are constant from
   offset 0, so the slot sees no change *)
let lrn1_coll () =
  [ case ~set:"lrn1" "c-r1-clr"
      "isa 2.4 row 1 (L785): CTL CLR_ISR in the sample cycle h of a learn slot on vp0 (two INBC ALWAYS before it): the clear first, the learned bit 1 the first bit: ISR = 1, ISR_CNT = 1, OVERRUN 0"
      "L785 L7645-L7648" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1)
      ([ I "INBC ALWAYS"; I "INBC ALWAYS"; I "OUTB vp0" ] @ nops 2 @ [ I "CTL CLR_ISR"; park ])
      [ f 3 "ISR" 3; f 3 "ISR_CNT" 2; Ret (4, 2); Shd (4, 0, (5, 0, 1)); Shd (6, 0, (5, 0, 3)); Ret (7, 5); Shd (7, 0, (0, 0, 3)); f 7 "ISR" 1;
        f 7 "ISR_CNT" 1; f 7 "OVERRUN" 0; f 7 "OUT" 1; f 11 "OVERRUN" 0 ];
    case ~set:"lrn1" "c-r1-mov"
      "isa 2.4 row 1 (L785): MOV ISR, Y (Y = 0x00F0) in the sample cycle h: ISR = Y with bit 0 <- the learned 1 (LSB first): 0x00F1, ISR_CNT = 1, OVERRUN 0"
      "L756-L757 L785 L7645-L7648" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1) ~setup:[ B.wreg 0 1 0x00F0 ]
      ([ I "INBC ALWAYS"; I "INBC ALWAYS"; I "OUTB vp0" ] @ nops 2 @ [ I "MOV ISR, Y"; park ])
      [ f 3 "ISR_CNT" 2; Shd (4, 0, (5, 0, 1)); Ret (7, 5); f 7 "ISR" 0x00F1; f 7 "ISR_CNT" 1; f 7 "OVERRUN" 0 ];
    case ~set:"lrn1" "c-r1-clr-bitc"
      "isa 2.4 row 1 with ISR_THR = 1, AUTOPUSH 0: INBC !ALWAYS (ISR_CNT 1, BITC 1), then CTL CLR_ISR in h: the learned bit is the first bit and triggers: ISR = 1, ISR_CNT = 1, BITC 1, OVERRUN 0"
      "L756-L768 L785 L7645-L7648" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1) ~cfg:[ (0x00, 0x0010) ]
      ([ I "INBC !ALWAYS"; I "OUTB vp0" ] @ nops 2 @ [ I "CTL CLR_ISR"; park ])
      [ f 2 "ISR" 0; f 2 "ISR_CNT" 1; f 2 "BITC" 1; Shd (3, 0, (5, 0, 1)); Ret (6, 4); Shd (6, 0, (0, 0, 3)); f 6 "ISR" 1; f 6 "ISR_CNT" 1; f 6 "BITC" 1; f 6 "OVERRUN" 0 ];
    case ~set:"lrn1" "c-r1-clr-ap"
      "isa 2.4 row 1 with ISR_THR = 1, AUTOPUSH 1: CTL CLR_ISR in h: the learned bit triggers autopush: RXF.COUNT 1, RXF.0 = 1, ISR = ISR_CNT = 0, BITC 1, OVERRUN 0"
      "L756-L768 L785 L7643-L7648" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1) ~cfg:[ (0x00, 0x0810) ]
      ([ I "OUTB vp0" ] @ nops 2 @ [ I "CTL CLR_ISR"; park ])
      [ Shd (2, 0, (5, 0, 1)); Ret (5, 3); Shd (5, 0, (0, 0, 3)); f 4 "RXF.COUNT" 0; f 5 "RXF.COUNT" 1; f 5 "RXF.0" 1; f 5 "ISR" 0; f 5 "ISR_CNT" 0; f 5 "BITC" 1;
        f 5 "OVERRUN" 0 ];
    case ~set:"lrn1" "c-r5-inb"
      "isa 2.4 row 5 (L789): INB vp1 (line 0) in h of a learn slot on vp0 (line 1): the instruction's bit inserted, the learned bit dropped, OVERRUN 1; OUT[0] <- 1 still"
      "L789 L7636-L7637 L7645-L7647" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1)
      ([ I "OUTB vp0" ] @ nops 2 @ [ I "INB vp1"; park ])
      [ Shd (2, 0, (5, 0, 1)); Ret (5, 3); f 4 "OVERRUN" 0; Shd (5, 0, (0, 0, 3)); f 5 "ISR" 0; f 5 "ISR_CNT" 1; f 5 "OVERRUN" 1; f 5 "OUT" 1 ];
    case ~set:"lrn1" "c-r5-inbc"
      "isa 2.4 row 5 (L789): INBC !ALWAYS (bit 0) in h: the instruction's bit inserted, the learned 1 dropped, OVERRUN 1"
      "L789 L7645-L7647" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1)
      ([ I "OUTB vp0" ] @ nops 2 @ [ I "INBC !ALWAYS"; park ])
      [ Shd (2, 0, (5, 0, 1)); Ret (5, 3); f 4 "OVERRUN" 0; f 5 "ISR" 0; f 5 "ISR_CNT" 1; f 5 "OVERRUN" 1; f 5 "OUT" 1 ];
    case ~set:"lrn1" "c-r6-push"
      "isa 2.4 row 6 (L790): PUSH Y (Y = 0x1234) in h: the PUSH performed (RXF.0 = 0x1234), the learned bit dropped (ISR_CNT 0), OVERRUN 1"
      "L790 L7645-L7647" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1) ~setup:[ B.wreg 0 1 0x1234 ]
      ([ I "OUTB vp0" ] @ nops 2 @ [ I "PUSH Y"; park ])
      [ Shd (2, 0, (5, 0, 1)); Ret (5, 3); f 4 "OVERRUN" 0; f 5 "RXF.COUNT" 1; f 5 "RXF.0" 0x1234; f 5 "ISR_CNT" 0; f 5 "OVERRUN" 1 ];
    case ~set:"lrn1" "c-r6-pushisr"
      "isa 2.4 row 6 (L790): PUSH ISR in h (INBC ALWAYS before: ISR = 1): one RX word 1, ISR = ISR_CNT = 0, the learned bit dropped, OVERRUN 1"
      "L790 L7645-L7647" ~e:0 ~l:0 ~check:0x11 ~rows:12 ~v:(fun _ -> 1)
      ([ I "INBC ALWAYS"; I "OUTB vp0" ] @ nops 2 @ [ I "PUSH ISR"; park ])
      [ f 2 "ISR_CNT" 1; Shd (3, 0, (5, 0, 1)); Ret (6, 4); f 5 "OVERRUN" 0; f 6 "RXF.COUNT" 1; f 6 "RXF.0" 1; f 6 "ISR" 0; f 6 "ISR_CNT" 0; f 6 "OVERRUN" 1 ];
    (* E = 0, L = 10 (W1 = 13), then SHADOW_EL <- 0 at offset 6: W1 = 3 from offset 7, when A = 5, 4, 3 *)
    case ~set:"lrn1" "c-r8-three"
      "isa 2.4 row 8 (L792, Q63): learn slots on vp0, vp1, vp2 (lines 0, 1, 1) all sampling at offset 7 (SHADOW_EL written to L = 0 at offset 6, resolved in the first cycle with the write in effect): the lowest vpin's bit (0) inserted, OVERRUN 1; OUT[2:0] = 0b110"
      "L792 L7444-L7448 L7636-L7637 L7645-L7647" ~e:0 ~l:10 ~check:0x17 ~rows:14 ~v:(fun _ -> 6) ~ops:[ (0, start 0); (6, B.wcfg 0 0x19 0) ]
      [ I "OUTB vp0"; I "OUTB vp1"; I "OUTB vp2"; park ]
      [ Ret (2, 0); Ret (3, 1); Ret (4, 2); Shd (6, 0, (5, 0, 5)); Shd (6, 1, (5, 0, 4)); Shd (6, 2, (5, 0, 3)); f 6 "ISR_CNT" 0; f 6 "OVERRUN" 0;
        f 6 "CFG.0x19" 0; Shd (7, 0, (0, 0, 5)); Shd (7, 1, (0, 0, 4)); Shd (7, 2, (0, 0, 3)); f 7 "ISR" 0; f 7 "ISR_CNT" 1; f 7 "OVERRUN" 1;
        f 7 "OUT" 6 ];
    case ~set:"lrn1" "c-stall"
      "isa 2.4 stall note (L795): 8 PUSH Y fill the RX FIFO; a PUSH Y stalled in h of a learn slot on vp0 acts on nothing: the learned 1 inserted alone (ISR = 1, ISR_CNT 1), OVERRUN 0"
      "L795-L796 L7648" ~e:0 ~l:0 ~check:0x11 ~rows:18 ~v:(fun _ -> 1) ~setup:[ B.wreg 0 1 0x0042 ]
      (List.init 8 (fun _ -> I "PUSH Y") @ [ I "OUTB vp0" ] @ nops 2 @ [ I "PUSH Y"; park ])
      [ f 9 "RXF.COUNT" 8; Ret (10, 8); Shd (10, 0, (5, 0, 1)); Stl (13, true); f 13 "ISR" 1; f 13 "ISR_CNT" 1; f 13 "OVERRUN" 0; f 13 "RXF.COUNT" 8; Stl (17, true);
        f 17 "OVERRUN" 0 ] ]

(* engine learn: VP_A = vp0, TX_EN, CHECK 0x1, LEARN; E = L = 1 (W0 = 2, W1 = 4) unless stated; ticks at 10, 20, ... *)
let lrn1_engine () =
  [ case ~set:"lrn1" "e-data"
      "three data slots (ticks 10, 20, 30) are learn slots on VP_A: REQ 1 at each; sample at x + 4: LVL, VALID 1, REQ 0, OUT[0] <- the level; consumed at the next tick: VALID 0, RXBIT, a LEARN insert into ISR, LVL kept (RD-120); tick 40 a hold slot: no learn slot"
      "L7618-L7623 L7649-L7663 L7668-L7676 L7678-L7680" ~e:1 ~l:1 ~check:0x11 ~rows:50 ~cfg:eng
      ~v:(fun k -> if (k >= 13 && k <= 22) || k >= 33 then 1 else 0)
      [ I "OUTB vp0"; I "WAIT TICK"; I "OUTB vp0"; I "WAIT TICK"; I "OUTB vp0"; park ]
      [ Ret (2, 0); f 2 "TXHOLD.VALID" 1; req 9 0; Tick (10, true); Shd (10, 0, (5, 0, 1)); req 10 1; vld 10 0; Acc (13, [ (0, 0) ]);
        Shd (13, 0, (5, 1, 4)); Shd (14, 0, (0, 1, 4)); lvl 14 1; vld 14 1; req 14 0; f 14 "OUT" 1; f 14 "ISR_CNT" 0; Tick (20, true); vld 20 0;
        f 20 "RXBIT" 1; f 20 "ISR" 1; f 20 "ISR_CNT" 1; lvl 20 1; req 20 1; Shd (20, 0, (5, 0, 1)); Acc (23, [ (0, 0) ]); lvl 24 0; vld 24 1;
        req 24 0; f 24 "OUT" 0; Tick (30, true); f 30 "RXBIT" 0; f 30 "ISR" 1; f 30 "ISR_CNT" 2; vld 30 0; req 30 1; lvl 34 1; vld 34 1;
        Tick (40, true); f 40 "ISR" 5; f 40 "ISR_CNT" 3; f 40 "RXBIT" 1; vld 40 0; req 40 0; Rd ("RD-120", lvl 40 1); Shd (40, 0, (0, 1, 4));
        Shd (49, 0, (0, 1, 4)); req 49 0; Nolatch ];
    case ~set:"lrn1" "e-stuff-crc"
      "STUFF_EN, CRC_EN, BE_FMT 0x08 (N = 1, run value 1, insert 0, W = 1), POLY 1: tick 20 a stuff slot (the receive side first: STUFF_CNT 1, CRC_R 1; then the decision), engine-owned, a learn slot; tick 30 the stuff bit dropped (no STUFF_ERR), the F data slot; tick 40 the CRC slot (engine-owned, learn); tick 50 the check bit: CRC_R 0, CRC_OK 1, then a stuff slot; tick 60 its stuff bit dropped"
      "L7651-L7652 L7661-L7664 L7668-L7673 L5088" ~e:1 ~l:1 ~check:0x11 ~rows:66 ~cfg:(nco10 @ [ (0x08, 0x19); (0x0D, 0x08); (0x09, 0x01) ])
      ~v:(fun k -> if (k >= 13 && k <= 22) || (k >= 43 && k <= 52) then 1 else 0)
      [ I "OUTB vp0"; I "WAIT TICK"; I "OUTB vp0"; I "OUTCRC 1"; park ]
      [ Tick (10, true); Shd (10, 0, (5, 0, 1)); req 10 1; lvl 14 1; vld 14 1; Tick (20, false); f 20 "STUFF_CNT" 1; f 20 "CRC_R" 1; f 20 "ISR_CNT" 1;
        f 20 "RXBIT" 1; req 20 1; Shd (20, 0, (5, 0, 1)); lvl 24 0; vld 24 1; Tick (30, true); f 30 "STUFF_CNT" 0; f 30 "ISR_CNT" 1; f 30 "STUFF_ERR" 0;
        vld 30 0; req 30 1; lvl 34 0; Tick (40, false); f 40 "ISR_CNT" 2; f 40 "CRC_R" 1; f 40 "CRC_OK" 0; req 40 1; Shd (40, 0, (5, 0, 1)); lvl 44 1;
        Tick (50, false); f 50 "CRC_R" 0; f 50 "CRC_OK" 1; f 50 "ISR" 5; f 50 "ISR_CNT" 3; f 50 "STUFF_CNT" 1; req 50 1; lvl 54 0; vld 54 1;
        f 60 "STUFF_CNT" 0; f 60 "ISR_CNT" 3; f 60 "STUFF_ERR" 0; f 60 "CRC_OK" 1; vld 60 0; req 60 0; Nolatch ];
    case ~set:"lrn1" "e-idle"
      "AUTOPULL, NOSTALL, TX_IDLE 1, CHECK 0 (LEARN 1): the underrun OUTB leaves an IDLE entry; CHECK <- 1 at 5; tick 10 an idle slot: no learn slot, no latch write (OUT[0] stays 0, not TX_IDLE), REQ 0; FLAG_CLR UNDERRUN at 8; the OUTB at 12 a learn OUTB (no UNDERRUN); tick 20 a learn slot"
      "L7615-L7616 L7651-L7655" ~e:1 ~l:1 ~check:0x10 ~rows:30 ~cfg:(eng @ [ (0x00, 0x3400) ])
      ~ops:[ (0, start 0); (5, B.wcfg 0 0x18 0x11); (8, B.wreg 0 4 1) ]
      ([ I "OUTB vp0" ] @ nops 9 @ [ I "OUTB vp0"; park ])
      [ Ret (2, 0); f 2 "UNDERRUN" 1; f 2 "TXHOLD.VALID" 1; f 2 "TXHOLD.IDLE" 1; f 5 "CFG.0x18" 0x11; f 8 "UNDERRUN" 0; Tick (10, true);
        f 10 "OUT" 0; req 10 0; Shd (10, 0, (0, 0, 0)); Ret (12, 10); f 12 "UNDERRUN" 0; f 12 "TXHOLD.VALID" 1; f 12 "TXHOLD.IDLE" 0;
        Tick (20, true); Shd (20, 0, (5, 0, 1)); req 20 1; lvl 24 0; vld 24 1; req 24 0; f 29 "UNDERRUN" 0 ];
    case ~set:"lrn1" "e-discard"
      "one engine learn slot (tick 10, the level 1 sampled at 14); LEARN <- 0 at offset 16: at tick 20 engine learn no longer holds: VALID 0, the level discarded (no insert, RXBIT 0), LVL kept"
      "L7658 L7666-L7667" ~e:1 ~l:1 ~check:0x11 ~rows:26 ~cfg:eng ~v:(from 13) ~ops:[ (0, start 0); (16, B.wcfg 0 0x18 0x01) ]
      [ I "OUTB vp0"; park ]
      [ req 10 1; lvl 14 1; vld 14 1; f 16 "CFG.0x18" 1; vld 19 1; Tick (20, true); vld 20 0; lvl 20 1; f 20 "RXBIT" 0; f 20 "ISR_CNT" 0; f 25 "ISR_CNT" 0 ];
    (* E = 1, L = 7: W0 = 2, W1 = 10; SHADOW_EL <- 0x0001 (L = 0) at 21: W1 = 3 from 22 *)
    case ~set:"lrn1" "e-overwrite"
      "slot 1 (tick 10) samples at 20, the tick of slot 2 (VALID 1, LVL 1, and REQ 1 again: the start's write after the sample's clear); L <- 0 at 21: slot 2 samples at 23 and overwrites the unconsumed level (model warning); tick 30 inserts the second level only"
      "L7658 L7665-L7666 L7683-L7684" ~e:1 ~l:7 ~check:0x11 ~rows:36 ~cfg:eng ~v:(within 15 21) ~ops:[ (0, start 0); (21, B.wcfg 0 0x19 0x0001) ]
      [ I "OUTB vp0"; I "WAIT TICK"; I "OUTB vp0"; park ]
      [ req 10 1; Acc (15, [ (0, 2) ]); Tick (20, true); vld 20 1; lvl 20 1; req 20 1; Shd (20, 0, (5, 0, 1)); f 20 "ISR_CNT" 0; Acc (22, [ (0, -1) ]);
        lvl 23 0; vld 23 1; req 23 0; Warn (23, "overwrites an unconsumed"); Tick (30, true); vld 30 0; f 30 "ISR" 0; f 30 "ISR_CNT" 1;
        f 30 "RXBIT" 0; f 35 "ISR_CNT" 1 ];
    case ~set:"lrn1" "e-req-route"
      "slot at tick 10 (REQ 1); BE_PINS VP_A <- vp1 at offset 12: at the sample (14) pin 0 <> VP_A: the level goes into ISR as a direct LEARN insert, VALID stays 0, REQ stays 1; CHECK <- 0x3 at 30 (CHECK[VP_A] 0 -> 1), CHECK <- 0x1 at 32 (CHECK[VP_A] 1 -> 0): REQ 0"
      "L7681-L7687 L7682-L7683 (Q71)" ~e:1 ~l:1 ~check:0x11 ~rows:36 ~cfg:eng ~v:(from 13)
      ~ops:[ (0, start 0); (12, B.wcfg 0 0x13 0x0001); (30, B.wcfg 0 0x18 0x13); (32, B.wcfg 0 0x18 0x11) ]
      [ I "OUTB vp0"; park ]
      [ req 10 1; f 12 "CFG.0x13" 1; Shd (14, 0, (0, 1, 4)); f 14 "ISR" 1; f 14 "ISR_CNT" 1; vld 14 0; req 14 1; f 14 "OUT" 1; req 29 1;
        f 30 "CFG.0x18" 0x13; req 30 1; f 32 "CFG.0x18" 0x11; req 32 0; f 35 "ISR_CNT" 1 ];
    case ~set:"lrn1" "e-req-ovl"
      "slot at tick 10 (REQ 1); SETD vp0=1 retiring at 12 (A = 2): overlap drop FW 0x41 err -1, REQ 0, LEVEL(0) installed"
      "L7361-L7364 L7682" ~e:1 ~l:1 ~check:0x11 ~rows:20 ~cfg:eng
      ([ I "OUTB vp0" ] @ nops 9 @ [ I "SETD vp0=1"; park ])
      ([ req 10 1; Shd (10, 0, (5, 0, 1)); Ret (12, 10); req 12 0; Shd (12, 0, (3, 0, 1)) ]
       @ latch 12 ~det:12 ~kind:fw ~vpin:0 ~exp:0 ~obs:0 ~err:(-1) ~code:0x41 ~pc:10 ()
       @ [ req 19 0 ]);
    case ~set:"lrn1" "e-clr-mode"
      "slot at tick 10 (REQ 1); STOP at 11, switch-MODE OP to SHADOW at 12: REQ 0, the pins START"
      "L7065-L7072 L7683" ~e:1 ~l:1 ~check:0x11 ~rows:16 ~cfg:eng ~ops:[ (0, start 0); (11, stop 0); (12, to_shadow 0) ]
      [ I "OUTB vp0"; park ]
      [ req 10 1; req 11 1; Fld (12, "OP_REJ", 0); f 12 "MODE" 1; req 12 0; Shd (12, 0, (1, 0, 0)); req 15 0 ];
    (* E = 1, L = 7 as e-overwrite: after 20 VALID, LVL and REQ are all 1 *)
    case ~set:"lrn1" "e-clr-reset"
      "VALID 1, LVL 1 and REQ 1 after 20 (as e-overwrite); the per-core RESET OP of core0 at 21: LVL, VALID, REQ 0"
      "L2407 L7683" ~e:1 ~l:7 ~check:0x11 ~rows:26 ~cfg:eng ~v:(from 15) ~ops:[ (0, start 0); (21, creset 0) ]
      [ I "OUTB vp0"; I "WAIT TICK"; I "OUTB vp0"; park ]
      [ vld 20 1; lvl 20 1; req 20 1; lvl 21 0; vld 21 0; req 21 0; f 21 "RUN" 0; lvl 25 0; req 25 0 ];
    case ~set:"lrn1" "e-r8-eng"
      "isa 2.4 row 8 (L792, Q63): CHECK 0x5: the engine's learned 0 (vp0) consumed at tick 20 and a direct learn slot on vp2 (line 1) sampled at 20: the engine's bit inserted (ISR 0, ISR_CNT 1), OVERRUN 1, OUT[2] <- 1"
      "L792 L7662-L7663 L7636-L7637" ~e:1 ~l:1 ~check:0x15 ~rows:26 ~cfg:eng ~v:(fun _ -> 4)
      ([ I "OUTB vp0" ] @ nops 13 @ [ I "OUTB vp2"; park ])
      [ req 10 1; lvl 14 0; vld 14 1; Ret (16, 14); Shd (16, 2, (5, 0, 1)); f 19 "OVERRUN" 0; Tick (20, true); f 20 "ISR" 0; f 20 "ISR_CNT" 1;
        f 20 "OVERRUN" 1; f 20 "OUT" 4; vld 20 0; Shd (20, 2, (0, 0, 4)) ] ]

(* one case per reading (docs/plans/2026-11-19-w4-readings.md; ruling W6-27): Rd expectations *)
let lrn1_rd () =
  [ case ~set:"lrn1" "rd116"
      "RD-116: TX_EN = 0, VP_A = vp0, CHECK 0x1: OUTB vp0 is a direct learn OUTB: a learn slot, the level into ISR, TXHOLD not written"
      "L7611-L7619 L7643 L7649-L7650" ~e:0 ~l:0 ~check:0x11 ~rows:10 ~v:(fun _ -> 1)
      [ I "OUTB vp0"; park ]
      [ Ret (2, 0); Rd ("RD-116", f 2 "TXHOLD.VALID" 0); Rd ("RD-116", Shd (2, 0, (5, 0, 1))); Rd ("RD-116", f 5 "ISR_CNT" 1);
        Rd ("RD-116", f 5 "ISR" 1); req 5 0; vld 5 0 ];
    case ~set:"lrn1" "rd117"
      "RD-117: engine on, CHECK 0 (LEARN 1): an ordinary OUTB vp0 at 3 fills TXHOLD; CHECK <- 1 at offset 9: tick 10 is an engine learn slot in the cycle in which pin 0 has K = START: REQ = 1 after 10 (the start writes REQ whatever K is); K NONE"
      "L7069-L7071 L7323-L7325 L7679-L7680" ~e:1 ~l:1 ~check:0x10 ~rows:20 ~cfg:eng ~ops:[ (0, start 0); (9, B.wcfg 0 0x18 0x11) ]
      [ I "LDI OSR, #1"; I "OUTB vp0"; park ]
      [ Ret (3, 1); f 3 "TXHOLD.VALID" 1; Shd (9, 0, (1, 0, 0)); Tick (10, true); Shd (10, 0, (0, 0, 0)); Rd ("RD-117", req 10 1); f 10 "TXHOLD.VALID" 0 ];
    case ~set:"lrn1" "rd119"
      "RD-119: engine learn (CHECK 0x3; a direct learn slot on vp1 at 3); SHADOW_A <- LEARN only (CHECK[VP_A] 1 -> 0) in the row of the data-slot tick 10: REQ = 0 after 10"
      "L7057 L7682-L7683" ~e:1 ~l:1 ~check:0x13 ~rows:20 ~cfg:eng ~ops:[ (0, start 0); (10, B.wcfg 0 0x18 0x10) ]
      [ I "OUTB vp0"; I "OUTB vp1"; park ]
      [ Ret (3, 1); Shd (3, 1, (5, 0, 1)); req 3 0; req 9 0; Tick (10, true); f 10 "CFG.0x18" 0x10; Rd ("RD-119", req 10 0); Shd (10, 0, (0, 0, 0)) ];
    case ~set:"lrn1" "rd120"
      "RD-120: one engine learn slot (tick 10, the level 1); the tick 20 consumes it: VALID 0, LVL = 1 kept"
      "L7656-L7660 L7666" ~e:1 ~l:1 ~check:0x11 ~rows:26 ~cfg:eng ~v:(from 13)
      [ I "OUTB vp0"; park ]
      [ req 10 1; lvl 14 1; vld 14 1; Tick (20, true); vld 20 0; f 20 "ISR_CNT" 1; Rd ("RD-120", lvl 20 1); Rd ("RD-120", lvl 25 1) ];
    case ~set:"lrn1" "rd121"
      "RD-121: engine learn, CRC_EN, CRC_R = CRC_RESID = 0, CTL CLR_PKT; the first data slot (tick 10, no valid learned level): CRC_OK = 0 after 10"
      "L5088 L7664-L7665" ~e:1 ~l:1 ~check:0x11 ~rows:16 ~cfg:(nco10 @ [ (0x08, 0x11) ])
      [ I "CTL CLR_PKT"; I "OUTB vp0"; park ]
      [ Ret (2, 0); f 2 "CRC_OK" 0; Tick (10, true); req 10 1; f 10 "CRC_R" 0; Rd ("RD-121", f 10 "CRC_OK" 0); Rd ("RD-121", f 15 "CRC_OK" 0) ];
    case ~set:"lrn1" "rd122"
      "RD-122: VP_A vp0, VP_B vp1, DIFF 1, TX_EN 1, CHECK 0x3: MOV OSR, X (X = 0x5555), OUTB vp1: a learn OUTB (vp1 is not the engine's transmit vpin): OSR stays 0x5555, OUT[1] stays 0, a learn slot on vp1"
      "L7611-L7613 L7688-L7692" ~e:0 ~l:0 ~check:0x13 ~rows:12 ~cfg:(nco10 @ [ (0x13, 0x0014); (0x08, 0x0001) ]) ~setup:[ B.wreg 0 0 0x5555 ]
      [ I "MOV OSR, X"; I "OUTB vp1"; park ]
      [ Ret (3, 1); f 2 "OSR" 0x5555; Rd ("RD-122", f 3 "OSR" 0x5555); Rd ("RD-122", f 3 "OUT" 0); Rd ("RD-122", Shd (3, 1, (5, 0, 1))) ];
    case ~set:"lrn1" "rd123"
      "RD-123: engine learn; SETD vp0=1 retiring at the data-slot tick 10: the engine learn slot is dropped by the LEVEL (FW 0x41 err -3); REQ = 1 after 10 (written at the slot's start, ldrop included)"
      "L7311-L7314 L7356 L7679-L7684" ~e:1 ~l:1 ~check:0x11 ~rows:16 ~cfg:eng
      ([ I "OUTB vp0" ] @ nops 7 @ [ I "SETD vp0=1"; park ])
      ([ Ret (10, 8); Tick (10, true); Shd (10, 0, (3, 0, 1)) ]
       @ latch 10 ~det:10 ~kind:fw ~vpin:0 ~exp:0 ~obs:0 ~err:(-3) ~code:0x41 ~pc:8 ()
       @ [ Rd ("RD-123", req 10 1) ]) ]

(* U3 bins (docs/plans/w6-c4/README.md section 5): LEARN 0 except u3-init017; INIT cases with H = 7.0 *)
let u3 () =
  [ case ~set:"u3" "init017"
      "INIT-017: INIT vp0 HIGH on the released CHECK pin; the peer edge at 5 ends the hold: ICLAIM; the learn OUTB at 6 starts a learn slot with the claim as its change: (LRN, Y = 1, A = 1), no ACCEPT; the level 1 inserted at 11"
      "L7315 L7350-L7351 L7627-L7628 L7759-L7771" ~e:2 ~l:2 ~check:0x11 ~rows:16 ~cfg:nco_default ~v:(from 5)
      [ I "INIT vp0, HIGH"; I "OUTB vp0"; park ]
      [ Ret (2, 0); f 2 "INIT_HOLD" 1; f 4 "INIT_HOLD" 1; f 5 "INIT_HOLD" 0; Shd (5, 0, (7, 0, 1)); Ret (6, 1); Shd (6, 0, (5, 1, 1)); Acc (6, []);
        Shd (11, 0, (0, 1, 5)); f 11 "ISR" 1; f 11 "ISR_CNT" 1; Nolatch ];
    (* E = L = 5: W0 = -2, W1 = 8, WC = 2 *)
    case ~set:"u3" "init018"
      "INIT-018: SETX vp0=1 (LEVEL met); INIT vp0 HIGH; the line falls at 13 on the driven pin: CLAIM; it rises at 14, the INIT peer edge: EXTRA err -min(E+1, 256) = -6, K NONE (the INIT edge not kept), the hold ends"
      "L7387-L7389 L7759-L7771 L7786-L7790" ~e:5 ~l:5 ~check:0x1 ~rows:22 ~cfg:nco_default ~v:(fun k -> if k >= 3 && k <> 13 then 1 else 0)
      ([ I "SETX vp0=1" ] @ nops 7 @ [ I "INIT vp0, HIGH"; I "NOP"; park ])
      ([ Ret (2, 0); Shd (2, 0, (3, 1, 1)); Shd (10, 0, (0, 1, 8)); Ret (10, 8); f 12 "INIT_HOLD" 1; Shd (13, 0, (6, 1, 1)); Fld (13, "DIVCNT", 0) ]
       @ latch 14 ~det:14 ~kind:extra ~vpin:0 ~exp:0 ~obs:1 ~err:(-6) ()
       @ [ Shd (14, 0, (0, 1, 1)); f 14 "INIT_HOLD" 0; Ret (15, 9) ]);
    case ~set:"u3" "init019"
      "INIT-019: INIT vp1 HIGH with CHECK[1] = 0 (CHECK 0x1): the hold ends by the peer edge at 5; SHD.1 stays NONE, no latch entry; then SETX vp0=1 (line 1): LEVEL(1) met"
      "L7759-L7771 L7051" ~e:2 ~l:2 ~check:0x1 ~rows:16 ~cfg:nco_default ~v:(fun k -> if k >= 5 then 3 else 1)
      [ I "INIT vp1, HIGH"; I "SETX vp0=1"; park ]
      [ Ret (2, 0); f 2 "INIT_HOLD" 1; f 4 "INIT_HOLD" 1; f 5 "INIT_HOLD" 0; Shd (5, 1, (0, 0, 0)); Ret (6, 1); Shd (6, 0, (3, 1, 1)); Shd (6, 1, (0, 0, 0));
        Shd (11, 0, (0, 1, 5)); Shd (15, 1, (0, 0, 0)); Nolatch ];
    case ~set:"u3" "init020"
      "INIT-020: HALT_ON_DIV; SETX vp0=1 with the line low; INIT vp1 HIGH at 3; the LATE at 7 latched during the hold: RUN 0, INIT_HOLD still 1; START at 12; the peer edge at 16 ends the hold; the NOP retires at 17"
      "L7571-L7584 L7759-L7771" ~e:2 ~l:2 ~check:0x1 ~rows:22 ~cfg:(nco_default @ [ (0x15, 1) ]) ~v:(fun k -> if k >= 16 then 2 else 0)
      ~ops:[ (0, start 0); (12, start 0) ]
      [ I "SETX vp0=1"; I "INIT vp1, HIGH"; I "NOP"; park ]
      ([ Ret (2, 0); Ret (3, 1); f 6 "INIT_HOLD" 1; Fld (6, "DIVCNT", 0) ]
       @ latch 7 ~det:7 ~kind:late ~vpin:0 ~exp:1 ~obs:0 ~err:3 ()
       @ [ f 7 "RUN" 0; f 7 "INIT_HOLD" 1; f 11 "INIT_HOLD" 1; f 11 "RUN" 0; f 15 "INIT_HOLD" 1; f 16 "INIT_HOLD" 0; Ret (17, 2) ]);
    (* E = L = 0: W0 = W1 = 3 *)
    case ~set:"u3" "init025"
      "INIT-025: SETX vp0=0, then SETV vp0=1 (EDGE(1)) at 8, INIT vp0 HIGH, TR (TR = 50) at 9; the line rises at 11: the EDGE accepted (err 0), no ICLAIM, the hold ends, TOUT 0"
      "L7327-L7334 L7759-L7771 L7786-L7790" ~e:0 ~l:0 ~check:0x1 ~rows:18 ~cfg:nco_default ~setup:[ B.wreg 0 2 50 ] ~v:(from 11)
      ([ I "SETX vp0=0" ] @ nops 5 @ [ I "SETV vp0=1"; I "INIT vp0, HIGH, TR"; I "NOP"; park ])
      [ Ret (8, 6); Shd (8, 0, (2, 1, 1)); Ret (9, 7); f 10 "INIT_HOLD" 1; Acc (11, [ (0, 0) ]); Shd (11, 0, (0, 1, 3)); f 11 "INIT_HOLD" 0;
        f 11 "TOUT" 0; Ret (12, 8); Shd (12, 0, (0, 1, 3)); Nolatch ];
    (* E = L = 2 *)
    case ~set:"u3" "init028"
      "INIT-028: SETX vp0=1 with the line low: LATE at 7; INIT vp0 HIGH at 8; clear-latch at 9; the peer edge at 11 on the driven pin: ICLAIM; SETV vp0=0 at 12 (EDGE to not-p): EXTRA err -min(E+1, 256) = -3, EDGE installed"
      "L7365-L7372 L7585-L7594 L7759-L7771 L7786-L7790" ~e:2 ~l:2 ~check:0x1 ~rows:18 ~cfg:nco_default ~v:(from 11)
      ~ops:[ (0, start 0); (9, B.clear_latch) ]
      ([ I "SETX vp0=1" ] @ nops 5 @ [ I "INIT vp0, HIGH"; I "SETV vp0=0"; park ])
      (latch 7 ~det:7 ~kind:late ~vpin:0 ~exp:1 ~obs:0 ~err:3 ~pc:5 ()
       @ [ Ret (8, 6); Fld (9, "LATCH.KIND", 0); Fld (9, "DIVCNT", 0); f 10 "INIT_HOLD" 1; Shd (11, 0, (7, 1, 1)); f 11 "INIT_HOLD" 0; Fld (11, "LATCH.KIND", 0); Ret (12, 7) ]
       @ latch 12 ~det:12 ~kind:extra ~vpin:0 ~exp:0 ~obs:1 ~err:(-3) ~pc:7 ()
       @ [ Shd (12, 0, (2, 0, 1)) ]);
    case ~set:"u3" "init029"
      "INIT-029: SETX vp0=0 (LEVEL met); INIT vp0 HIGH at 8; the peer edge at 11 on the driven pin: ICLAIM; SETD vp0=0 at 12 (REL): K NONE, no latch entry"
      "L7341-L7344 L7759-L7771 L7786-L7790" ~e:2 ~l:2 ~check:0x1 ~rows:18 ~cfg:nco_default ~v:(from 11)
      ([ I "SETX vp0=0" ] @ nops 5 @ [ I "INIT vp0, HIGH"; I "SETD vp0=0"; park ])
      [ Ret (2, 0); Shd (7, 0, (0, 0, 5)); Ret (8, 6); f 10 "INIT_HOLD" 1; Shd (11, 0, (7, 0, 1)); f 11 "INIT_HOLD" 0; Ret (12, 7); Shd (12, 0, (0, 0, 1));
        f 12 "OE" 0; Shd (17, 0, (0, 0, 1)); Nolatch ];
    (* E = L = 2: A frozen while halted, counted from the refetch cycle *)
    case ~set:"u3" "run040"
      "RUN-040: HALT_ON_DIV; STEP OP at 0: SETX vp0=1 (line low) retires at 2; STEP at 4: PULL X stalls on the empty TX FIFO from 6; the LATE at 9 (A = 5 counted in running cycles) halts core0: RUN 0, STEP 0, PC = the stalled word"
      "L7019-L7022 L7406 L7571-L7584" ~e:2 ~l:2 ~check:0x1 ~rows:16 ~cfg:[ (0x15, 1) ] ~ops:[ (0, step 0); (4, step 0) ]
      [ I "SETX vp0=1"; I "PULL X"; park ]
      ([ Ret (2, 0); Shd (2, 0, (3, 1, 1)); Stl (6, true); Stl (8, true); f 8 "STEP" 1; Fld (8, "DIVCNT", 0) ]
       @ latch 9 ~det:9 ~kind:late ~vpin:0 ~exp:1 ~obs:0 ~err:3 ()
       @ [ f 9 "RUN" 0; f 9 "STEP" 0; f 9 "PC" 1; f 15 "RUN" 0 ]);
    case ~set:"u3" "cls019"
      "CLS-019: SETX vp0=1 (line 1 from 3): LEVEL(1) met at 7; SETV vp0=1 at 8 writes the value the latch holds: no model event, SHD.0 unchanged, no latch entry"
      "L7113-L7123 L7327-L7340" ~e:2 ~l:2 ~check:0x1 ~rows:14 ~v:(from 3)
      ([ I "SETX vp0=1" ] @ nops 5 @ [ I "SETV vp0=1"; park ])
      [ Ret (2, 0); Shd (2, 0, (3, 1, 1)); Shd (7, 0, (0, 1, 5)); Ret (8, 6); Shd (8, 0, (0, 1, 5)); Shd (9, 0, (0, 1, 5)); Shd (13, 0, (0, 1, 5)); Nolatch ] ]

let cases () = lrn1_direct () @ lrn1_coll () @ lrn1_engine () @ lrn1_rd () @ u3 ()

(* ------------------------------------------------------------------ layout, the model's run, the checks *)

let lay (x : case) =
  let words = assemble (name_of x) x.prog in
  let b =
    B.create
      ~sources:
        [ sp "lrnset %s (core0 LEARN and U3 V2 directed set %s, test/lockstep/lrn; docs/plans/w6-c4/README.md 3, 5)" (name_of x) x.set;
          sp "features: %s" x.feat; sp "isa (s13-w5a): %s" x.isa;
          "layout: reset, scrub to cycle 256, core0 INSEL 0x3210, SHADOW_EL, the case's config writes, SHADOW_A = CHECK | LEARN << 4, switch-MODE OP of core0 to SHADOW while halted, the program, setup OPs, then from offset 0: OPs at offsets and V per offset" ]
      ()
  in
  B.reset b;
  B.goto b 256;
  List.iter (fun (a, d) -> B.cycle ~op:(B.wcfg 0 a d) b) ([ (0x11, 0x3210); (0x19, (x.l lsl 8) lor x.e) ] @ x.cfg @ [ (0x18, x.check) ]);
  B.cycle ~op:(to_shadow 0) b;
  List.iteri (fun i w -> B.cycle ~op:(B.wprog 0 i w) b) words;
  List.iter (fun op -> B.cycle ~op b) x.setup;
  let t0 = match B.counter b with Some c -> c | None -> invalid_arg "counter" in
  for k = 0 to x.rows - 1 do
    B.cycle ~v:(x.v k) ?op:(List.assoc_opt k x.ops) b
  done;
  (b, t0, words)

(* the model's run of a stimulus, row by row (as shdset.ml); [t0]: the counter of offset 0 *)
let trace_of (t : S.t) t0 : trace =
  let s = Model.create ~build:t.S.build () in
  let get ex n = match List.assoc_opt n ex with Some (Model.V x) -> Some x | _ -> None in
  let before = ref (Model.export s) in
  Array.map
    (fun (r : S.row) ->
       let is_reset = r.S.rst <> S.Run in
       let cnt = s.Model.counter in
       let ex0 = !before in
       let o = Model.step s ~rst:is_reset ~v:r.S.v ?op:r.S.op () in
       let ex1 = Model.export s in
       before := ex1;
       { off = (if (not is_reset) && cnt >= t0 then Some (cnt - t0) else None); g0 = get ex0; g1 = get ex1; mons = o.Model.mons;
         vv = r.S.v land 0x1F; warns = o.Model.warn;
         acc = List.filter_map (fun (c, v, e) -> if c = 0 then Some (v, e) else None) o.Model.accepts })
    t.S.rows

let index (tr : trace) =
  let h = Hashtbl.create 64 in
  Array.iteri (fun i r -> match r.off with Some k when not (Hashtbl.mem h k) -> Hashtbl.add h k i | _ -> ()) tr;
  h

let show = function Some v -> sp "0x%X" v | None -> "none"
let acc_text l = String.concat "," (List.map (fun (v, e) -> sp "vp%d:%d" v e) l)

let contains s sub =
  let n = String.length s and m = String.length sub in
  let rec go i = i + m <= n && (String.sub s i m = sub || go (i + 1)) in
  m = 0 || go 0

let rec ex_to_string = function
  | Shd (k, v, (kk, y, a)) -> sp "after offset %d: core0.SHD.%d (K, Y, A) = (%d, %d, %d)" k v kk y a
  | Fld (k, nm, w) -> sp "after offset %d: %s = 0x%X" k nm w
  | Cyc (k, d) -> sp "after offset %d: LATCH.CYCLE = the counter of offset %d" k d
  | Ret (k, i) -> sp "offset %d: core0 retires word %d" k i
  | Stl (k, b) -> sp "offset %d: core0 %s" k (if b then "stalls" else "does not stall")
  | Nolatch -> "LATCH.KIND = 0 and DIVCNT = 0 after every row from offset 0"
  | Tick (k, d) -> sp "offset %d: core0 tick, %s" k (if d then "delivered" else "engine-owned")
  | Warn (k, t) -> sp "offset %d: a model warning contains '%s'" k t
  | Acc (k, l) -> sp "offset %d: core0 ACCEPTs [%s]" k (acc_text l)
  | Rd (rd, e) -> sp "%s reading: %s" rd (ex_to_string e)

exception Wrong of string

(* the failures of one expectation on the trace (empty: it holds) *)
let rec check_ex (tr : trace) idx t0 words e =
  let row k = match Hashtbl.find_opt idx k with Some i -> i | None -> raise (Wrong (sp "no row at offset %d" k)) in
  let fld k nm want = let got = tr.(row k).g1 nm in if got = Some want then [] else [ sp "%s = %s, want 0x%X" nm (show got) want ] in
  try
    match e with
    | Shd (k, v, (kk, y, a)) -> fld k (sp "core0.SHD.%d.K" v) kk @ fld k (sp "core0.SHD.%d.Y" v) y @ fld k (sp "core0.SHD.%d.A" v) a
    | Fld (k, nm, w) -> fld k nm w
    | Cyc (k, d) -> fld k "LATCH.CYCLE" ((t0 + d) land 0xFFFFFFFF)
    | Ret (k, i) ->
      let w = match List.nth_opt words i with Some w -> w | None -> raise (Wrong (sp "the program has no word %d" i)) in
      let r = tr.(row k) in
      let dout = r.g0 "core0.DOUT" in
      if r.mons.(0).Model.retire && dout = Some w then [] else [ sp "retire=%b DOUT=%s, want 0x%04X" r.mons.(0).Model.retire (show dout) w ]
    | Stl (k, b) -> let m = tr.(row k).mons.(0) in if m.Model.stall = b then [] else [ sp "stall=%b" m.Model.stall ]
    | Nolatch -> (
        match List.find_opt (fun r -> r.off <> None && (r.g1 "LATCH.KIND" <> Some 0 || r.g1 "DIVCNT" <> Some 0)) (Array.to_list tr) with
        | None -> []
        | Some r ->
          [ sp "after offset %d: LATCH.KIND = %s, DIVCNT = %s" (match r.off with Some k -> k | None -> -1) (show (r.g1 "LATCH.KIND")) (show (r.g1 "DIVCNT")) ])
    | Tick (k, d) ->
      let m = tr.(row k).mons.(0) in
      if m.Model.tick && m.Model.tick_d = d then [] else [ sp "tick=%b delivered=%b" m.Model.tick m.Model.tick_d ]
    | Warn (k, t) -> let r = tr.(row k) in if List.exists (fun w -> contains w t) r.warns then [] else [ sp "warnings [%s]" (String.concat "; " r.warns) ]
    | Acc (k, l) -> let r = tr.(row k) in if List.sort compare r.acc = List.sort compare l then [] else [ sp "ACCEPTs [%s]" (acc_text r.acc) ]
    | Rd (_, e') -> check_ex tr idx t0 words e'
  with Wrong m -> [ m ]

(* the guards: core0 in SHADOW with CHECK <> 0 (and, in set lrn1, LEARN = 1) in some row from offset 0 *)
let guards set (tr : trace) =
  let cfg r = match r.g1 "core0.CFG.0x18" with Some c -> c | None -> 0 in
  let ok =
    List.exists
      (fun r -> r.off <> None && r.g1 "core0.MODE" = Some 1 && cfg r land 0xF <> 0 && (set <> "lrn1" || cfg r land 0x10 <> 0))
      (Array.to_list tr)
  in
  if ok then []
  else if set = "lrn1" then [ "guard: no row from offset 0 with core0.MODE = 1, LEARN = 1 and CHECK <> 0" ]
  else [ "guard: no row from offset 0 with core0.MODE = 1 and CHECK <> 0" ]

(* a case states some activity: a pin state other than NONE after offset 1 or more, a latch entry, or a non-zero
   LEARN register *)
let rec active_ex = function
  | Shd (k, _, (kk, _, _)) -> k >= 1 && kk <> 0
  | Fld (_, nm, w) -> w <> 0 && (nm = "LATCH.KIND" || nm = "core0.LEARN.LVL" || nm = "core0.LEARN.VALID" || nm = "core0.LEARN.REQ")
  | Rd (_, e) -> active_ex e
  | _ -> false

let active (x : case) = List.exists active_ex x.exps

let check_case (x : case) tr idx t0 words =
  let plain = List.filter (function Rd _ -> false | _ -> true) x.exps in
  let fails =
    List.concat_map (fun e -> List.map (fun m -> ex_to_string e ^ ": " ^ m) (check_ex tr idx t0 words e)) plain
    @ guards x.set tr
    @ (if active x then [] else [ "guard: no expectation with a pin state other than NONE, a latch entry or a non-zero LEARN register" ])
  in
  let rds = List.filter_map (function Rd (rd, e) -> Some (rd, e, check_ex tr idx t0 words e) | _ -> None) x.exps in
  (fails, rds)

let trace_names =
  [ "core0.LEARN.LVL"; "core0.LEARN.VALID"; "core0.LEARN.REQ"; "core0.ISR"; "core0.ISR_CNT"; "core0.BITC"; "core0.OVERRUN"; "core0.RXF.COUNT";
    "core0.OUT"; "core0.OE"; "core0.RXBIT"; "core0.STUFF_CNT"; "core0.CRC_R"; "core0.CRC_OK"; "core0.TXHOLD.VALID"; "core0.INIT_HOLD"; "core0.RUN";
    "core0.STEP"; "core0.PC"; "LATCH.KIND"; "DIVCNT" ]

let print_trace name (tr : trace) =
  let n = ref 0 in
  let g fn nm = match fn nm with Some v -> sp "%X" v | None -> "X" in
  let pin fn v = sp "%s/%s/%s" (g fn (sp "core0.SHD.%d.K" v)) (g fn (sp "core0.SHD.%d.Y" v)) (g fn (sp "core0.SHD.%d.A" v)) in
  let pins fn = String.concat " " (List.init 4 (pin fn)) in
  let short nm = if String.length nm > 6 && String.sub nm 0 6 = "core0." then String.sub nm 6 (String.length nm - 6) else nm in
  let watch fn = pins fn ^ " " ^ String.concat " " (List.map (g fn) trace_names) in
  Array.iter
    (fun r ->
       match r.off with
       | Some k when !n < 120 && (k = 0 || watch r.g1 <> watch r.g0 || r.acc <> []) ->
         incr n;
         let m = r.mons.(0) in
         print_endline
           (sp "LRNTRACE %s off=%d V=%X ret=%b stall=%b tick=%b/%b DOUT=%s acc=[%s] after: pins(K/Y/A)=%s %s%s" name k r.vv m.Model.retire
              m.Model.stall m.Model.tick m.Model.tick_d (g r.g0 "core0.DOUT") (acc_text r.acc) (pins r.g1)
              (String.concat " " (List.map (fun nm -> short nm ^ "=" ^ g r.g1 nm) trace_names))
              (match List.filter (fun w -> not (contains w "every INBC")) r.warns with [] -> "" | l -> " warn=[" ^ String.concat "; " l ^ "]"))
       | _ -> ())
    tr

(* ------------------------------------------------------------------ gen *)

let cmd_gen dir =
  (try Sys.mkdir dir 0o755 with Sys_error _ -> ());
  let buf = Buffer.create 4096 in
  Buffer.add_string buf
    "# core0 LEARN (lrn1) and U3 (u3) V2 directed run sets, written by test/lockstep/lrn/lrnset.exe gen (docs/plans/w6-c4/README.md 3, 5).\n\
     # Columns: set name cores kind seed rows md5 min_retire isa. md5 = OCaml Digest of the .stim file.\n";
  let cs = cases () in
  let nbad = ref 0 and hold = ref 0 and contra = ref 0 in
  List.iter
    (fun (x : case) ->
       let b, t0, words = lay x in
       let t = B.to_stim b in
       let tr = trace_of t t0 in
       let fails, rds = check_case x tr (index tr) t0 words in
       let name = name_of x in
       let fl = Filename.concat dir (name ^ ".stim") in
       S.write fl t;
       let md5 = Digest.to_hex (Digest.file fl) in
       let rows = Array.length t.S.rows in
       Buffer.add_string buf (sp "%s %s 1 dir - %d %s 0 %s\n" x.set name rows md5 (String.map (fun ch -> if ch = ' ' then '_' else ch) x.isa));
       print_endline
         (sp "LRNGEN %s rows=%d t0=%d expectations=%d %s" name rows t0 (List.length x.exps) (if fails = [] then "OK" else sp "WRONG %d" (List.length fails)));
       if fails <> [] then begin
         incr nbad;
         List.iter (fun m -> print_endline (sp "LRNGEN-WRONG %s: %s" name m)) fails
       end;
       List.iter
         (fun (rd, e, ms) ->
            if ms = [] then begin
              incr hold;
              print_endline (sp "LRNGEN-RD %s %s HOLDS: %s" rd name (ex_to_string e))
            end
            else begin
              incr contra;
              print_endline (sp "LRNGEN-RD %s %s CONTRADICTED: %s: the model gives %s" rd name (ex_to_string e) (String.concat "; " ms))
            end)
         rds;
       print_trace name tr)
    cs;
  Out_channel.with_open_bin (Filename.concat dir "sets.txt") (fun oc -> Out_channel.output_string oc (Buffer.contents buf));
  if !nbad = 0 then print_endline (sp "LGEN OK %d stimuli rd_hold=%d rd_contradicted=%d" (List.length cs) !hold !contra)
  else begin
    print_endline (sp "LGEN ERROR: %d of %d cases with a failed expectation or guard (rd_hold=%d rd_contradicted=%d)" !nbad (List.length cs) !hold !contra);
    exit 2
  end

(* ------------------------------------------------------------------ bad: the checks' own red test *)

let rec mutate = function
  | Shd (k, v, (kk, y, a)) -> [ Shd (k, v, ((kk + 1) land 7, y, a)); Shd (k, v, (kk, y lxor 1, a)); Shd (k, v, (kk, y, a + 1)) ]
  | Fld (k, nm, w) -> [ Fld (k, nm, w + 1) ]
  | Cyc (k, d) -> [ Cyc (k, d + 1) ]
  | Ret (k, i) -> [ Ret (k + 1, i) ]
  | Stl (k, b) -> [ Stl (k, not b) ]
  | Nolatch -> []
  | Tick (k, d) -> [ Tick (k, not d); Tick (k + 1, d) ]
  | Warn (k, t) -> [ Warn (k + 1, t) ]
  | Acc (k, []) -> [ Acc (k, [ (0, 0) ]) ]
  | Acc (k, l) -> [ Acc (k, []); Acc (k, List.map (fun (v, e) -> (v, e + 1)) l) ]
  | Rd (rd, e) -> List.map (fun e' -> Rd (rd, e')) (mutate e)

let cmd_bad () =
  let cs = cases () in
  let n = ref 0 and wrong = ref 0 in
  let planted nm holds =
    incr n;
    if holds then begin
      incr wrong;
      print_endline (sp "LBAD %s WRONG: the check passed" nm)
    end
    else print_endline (sp "LBAD %s FAILS-AS-WANTED" nm)
  in
  let run x =
    let b, t0, words = lay x in
    let tr = trace_of (B.to_stim b) t0 in
    (tr, index tr, t0, words)
  in
  List.iter
    (fun (x : case) ->
       let tr, idx, t0, words = run x in
       List.iteri
         (fun i e ->
            (* a reading the model contradicts is reported by gen, not mutated here *)
            let base = match e with Rd (_, e0) -> check_ex tr idx t0 words e0 = [] | _ -> true in
            if base then
              List.iteri
                (fun j e' -> planted (sp "%s/%d.%d %s" (name_of x) i j (ex_to_string e')) (check_ex tr idx t0 words e' = []))
                (mutate e))
         x.exps)
    cs;
  let get id = match List.find_opt (fun (x : case) -> x.id = id) cs with Some x -> x | None -> failwith ("no case " ^ id) in
  (let tr, idx, t0, words = run (get "d-ldrop") in
   planted "l1-d-ldrop/want-no-latch" (check_ex tr idx t0 words Nolatch = []));
  (let tr, _, _, _ = run { (get "d-basic") with check = 0x01 } in
   planted "l1-d-basic/learn-0 (learn guard)" (guards "lrn1" tr = []));
  (let tr, _, _, _ = run { (get "e-data") with check = 0x01 } in
   planted "l1-e-data/learn-0 (learn guard)" (guards "lrn1" tr = []));
  (let tr, _, _, _ = run { (get "init018") with check = 0 } in
   planted "u3-init018/check-0 (shadow guard)" (guards "u3" tr = []));
  (let tr, _, _, _ = run { (get "cls019") with check = 0 } in
   planted "u3-cls019/check-0 (shadow guard)" (guards "u3" tr = []));
  planted "l1-d-basic/no-activity (activity guard)" (active { (get "d-basic") with exps = [ Nolatch ] });
  planted "u3-init019/no-activity (activity guard)" (active { (get "init019") with exps = [ Nolatch; Ret (2, 0) ] });
  if !wrong = 0 then print_endline (sp "LBAD OK %d planted cases fail" !n)
  else begin
    print_endline (sp "LBAD WRONG %d of %d planted cases pass" !wrong !n);
    exit 1
  end

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (try cmd_gen dir with e -> print_endline ("LGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad" ] -> (try cmd_bad () with e -> print_endline ("LBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | _ ->
    print_endline "usage: lrnset.exe gen OUTDIR | bad";
    exit 2
