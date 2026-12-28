(* test/lockstep/shd/shdset.ml: the directed V2 run set of core0's shadow unit (plan W6 row W6-C1, decision W定2; role
   乙, 2026-12-01). Contract: docs/plans/w6-c1/README.md section 3.2, written before this code. Spec citations: isa =
   docs/specs/isa.md at tag s13-w5a (82b793c7), chiefly section 8 (8.1 L7019-L7031 processed cycle, checked pin, s, chg,
   windows; 8.2 L7033-L7078 registers, CHECK writes, MODE switch; 8.4 L7113-L7162 MD and model events; 8.6 L7294-L7452
   the per-pin algorithm, report fields, start of checking; 8.9 L7492-L7600 latch, counter, TP0/TP1, HALT_ON_DIV,
   clear; 8.11.3 L7735-L7835 INIT and its claim). Expectations are written from those lines by hand; the model is only
   run to check them (gen) and to mutate them (bad), never read.

   Every case: core0 in SHADOW with CHECK <> 0 and LEARN = 0 (LEARN = 1 is W6-B2's and is not compared against the B1
   RTL, ruling W6-15). Layout: reset, scrub to cycle 256, core0 INSEL (0x11) = 0x3210 (vpin v reads V bit v, isa
   L7024), SHADOW_EL (0x19) = L << 8 | E, the case's config writes, SHADOW_A (0x18) = CHECK, the switch-MODE OP to
   SHADOW while halted (START for each checked pin, isa L7069), the programs, setup OPs, then from offset 0 (START OP of
   core0 unless the case says otherwise): V per offset and OPs at offsets. Refetch at offset 1, word i of a
   straight-line program retires at offset 2 + i (isa 3.4). "After offset k" = the export after that row, that is the
   state as held in the next cycle (A is then c + 1 - t, isa L7302, L7391).

   usage (from the root of the tree; OCaml runs only on the build machine):
     shdset.exe gen OUTDIR
         writes OUTDIR/<name>.stim for every case and OUTDIR/sets.txt (columns: set name cores kind seed rows md5
         min_retire isa); checks every case's expectations and guards on the model's run of the generated stimulus:
         one "SHDGEN <name> ... OK|WRONG <n>" line per case, one "SHDGEN-WRONG <case>: <expectation>: <what>" line per
         failed expectation, and the case's trace ("SHDTRACE <case> ...", the rows where a pin state, the counter, the
         latch kind, RUN, MODE or OP_REJ changes; at most 90 lines a case); last line "SGEN OK <n> stimuli" (exit 0) or
         "SGEN ERROR: ..." (exit 2; the stimuli and sets.txt are written all the same)
     shdset.exe bad
         the checks' own red test: every expectation of every case mutated (pin state K, Y and A each, every field
         value + 1, the latch cycle + 1, a retire one row later) must fail on the model's run of its case, and four
         whole-case plants (a latch where none is expected, CHECK = 0, LEARN = 1, a case without activity) must fail
         their check; "SBAD <plant> FAILS-AS-WANTED" or "SBAD <plant> WRONG: the check passed"; last line "SBAD OK
         <n> planted cases fail" (exit 0) or "SBAD WRONG ..." (exit 1) *)
open Modelrun_model
module B = Lockstep.Conv.Builder
module S = Lockstep.Stim

let sp = Printf.sprintf

(* ------------------------------------------------------------------ words (isa 4.1.4, 4.2, 4.3, 4.13 L2662) and OPs (isa A.8) *)
let nop = 0x2500
let park = 0x6500 (* WAIT !ALWAYS: never retires (isa L2762); the core keeps running, so its cycles are processed *)

(* SETV/SETD/SETX #mask, #value: 110010kk mmmm vvvv, v within m (isa 4.13 L2662) *)
let setv m v = 0xC800 lor ((m land 0xF) lsl 4) lor (v land 0xF)
let setd m v = 0xC900 lor ((m land 0xF) lsl 4) lor (v land 0xF)
let setx m v = 0xCA00 lor ((m land 0xF) lsl 4) lor (v land 0xF)
let fail_k k = 0x65C0 + k (* FAIL #k = ASSERT !ALWAYS, #k (isa L4217) *)
let jmp t = 0x0500 lor (t land 0xFF) (* JMP ALWAYS, t (isa L2678, L2723) *)

(* INIT vpV, HIGH without timeout: 0xD300 | o << 3 | p << 2 | v (o = 0, p = 1) *)
let init_high v = 0xD300 lor (1 lsl 2) lor (v land 3)

let start n = B.ctrl n 1
let stop n = B.ctrl n 2
let creset n = B.ctrl n 4
let to_drive n = B.ctrl n 5
let to_shadow n = B.ctrl n 6
let nops n = List.init n (fun _ -> nop)

(* latch kinds (isa L7508: 01 LATE, 10 EXTRA, 11 FW) *)
let late = 1
let extra = 2
let fw = 3

(* NCO_PER = 10.0 cycles, H = 7.0 cycles (INIT needs H >= 4.0, isa 8.11.3), as test/lockstep/e/initset.ml *)
let nco_default = [ (0x03, 0x0000); (0x02, 0x0A00); (0x05, 0x0000); (0x04, 0x0700) ]

(* ------------------------------------------------------------------ cases *)

type ex =
  | Shd of int * int * (int * int * int)  (* after offset k: core0.SHD.<v>.K, .Y, .A *)
  | Fld of int * string * int  (* after offset k: an export item's value *)
  | Nz of int * string  (* after offset k: an export item is not 0 *)
  | Cyc of int * int  (* after offset k: LATCH.CYCLE = the cycle counter of offset d (isa L7501) *)
  | Ret of int * int * int  (* core n retires word w in the row of offset k *)
  | Nolatch  (* LATCH.KIND = 0 and DIVCNT = 0 after every row from offset 0 *)

type case = {
  id : string;
  feat : string;
  isa : string;
  e : int;
  l : int;
  check : int;  (* SHADOW_A (0x18): CHECK [3:0], LEARN [4] *)
  cfg : (int * int) list;  (* further core0 config writes, before SHADOW_A *)
  prog : int list;  (* core0 *)
  prog1 : int list;  (* core1 *)
  setup : Model.op list;  (* one per row, after the programs *)
  ops : (int * Model.op) list;  (* at offsets *)
  v : int -> int;  (* V at offset k *)
  rows : int;
  exps : ex list;
}

and row_info = {
  off : int option;
  g0 : string -> int option;  (* the export before the row *)
  g1 : string -> int option;  (* after it *)
  mons : Model.mon array;
  op : Model.op option;
  vv : int;
}

and trace = row_info array

let case ?(cfg = []) ?(prog1 = []) ?(setup = []) ?(ops = [ (0, start 0) ]) ?(v = fun _ -> 0) ~rows ~e ~l ~check id feat isa prog exps =
  { id; feat; isa; e; l; check; cfg; prog; prog1; setup; ops; v; rows; exps }

let latch k ~det ~kind ~vpin ~exp ~obs ~err ?(code = 0) ~pc ?(core = 0) () =
  [ Fld (k, "LATCH.KIND", kind); Cyc (k, det); Fld (k, "LATCH.CORE", core); Fld (k, "LATCH.PC", pc); Fld (k, "LATCH.VPIN", vpin);
    Fld (k, "LATCH.EXPECTED", exp); Fld (k, "LATCH.OBSERVED", obs); Fld (k, "LATCH.ERR", err land 0x1FF); Fld (k, "LATCH.CODE", code) ]

let all_pins k st = List.init 4 (fun v -> Shd (k, v, st))

let cases () =
  [ (* E = L = 2: W0 = 1, W1 = 5, WC = 0 *)
    case "met" "START -> NONE on the four pins in the refetch cycle (no drive); LEVEL(1) met at A = W1; EDGE(0) accepted at A = 3 (err 0) and EDGE(1) at A = 5 (err +2); no report"
      "L7323-L7325 L7327-L7340 L7426-L7436 8.5.1-8.5.2" ~e:2 ~l:2 ~check:0xF ~rows:28
      ~v:(fun k -> if (k >= 4 && k <= 10) || k >= 20 then 1 else 0)
      ([ setx 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 6 @ [ setv 1 1; park ])
      (all_pins 0 (1, 0, 0) @ all_pins 1 (0, 0, 0)
       @ [ Ret (0, 2, setx 1 1); Shd (2, 0, (3, 1, 1)); Shd (6, 0, (3, 1, 5)); Shd (7, 0, (0, 1, 5)); Ret (0, 8, setv 1 0); Shd (8, 0, (2, 0, 1));
           Shd (10, 0, (2, 0, 3)); Shd (11, 0, (0, 0, 3)); Ret (0, 15, setv 1 1); Shd (15, 0, (2, 1, 1)); Shd (19, 0, (2, 1, 5)); Shd (20, 0, (0, 1, 5)) ]
       @ List.map (fun v -> Shd (27, v, (0, 0, 0))) [ 1; 2; 3 ] @ [ Nolatch ]);
    (* E = L = 5: W0 = -2, W1 = 8, WC = 2 *)
    case "claim-accept" "line changes 2 cycles before the SETV: CLAIM (age 2 = E - 3) accepted by the EDGE; a change at t + 8 accepted (err +5); no report"
      "L7352-L7359 L7365-L7372 L7442-L7449" ~e:5 ~l:5 ~check:0x1 ~rows:40
      ~v:(fun k -> if k >= 13 && k <= 33 then 1 else 0)
      ([ setx 1 0 ] @ nops 12 @ [ setv 1 1 ] @ nops 10 @ [ setv 1 0; park ])
      [ Ret (0, 2, setx 1 0); Shd (2, 0, (3, 0, 1)); Shd (9, 0, (3, 0, 8)); Shd (10, 0, (0, 0, 8)); Shd (13, 0, (6, 0, 1)); Shd (14, 0, (6, 0, 2));
        Ret (0, 15, setv 1 1); Shd (15, 0, (0, 0, 2)); Ret (0, 26, setv 1 0); Shd (26, 0, (2, 0, 1)); Shd (33, 0, (2, 0, 8)); Shd (34, 0, (0, 0, 8)); Nolatch ];
    case "claim-expire" "change 3 cycles before the SETV: the CLAIM expires at age WC = 2, EXTRA err -6 latched (TP0, TP1 pulse); the EDGE(1) then goes LATE at t + 8 (err 6): counted, not latched"
      "L7387-L7389 L7414-L7416 L7449 L7531-L7545 L7556-L7557" ~e:5 ~l:5 ~check:0x1 ~rows:30
      ~v:(fun k -> if k >= 12 then 1 else 0)
      ([ setx 1 0 ] @ nops 12 @ [ setv 1 1; park ])
      ([ Shd (10, 0, (0, 0, 8)); Shd (12, 0, (6, 0, 1)); Shd (13, 0, (6, 0, 2)); Fld (13, "DIVCNT", 0); Fld (13, "TP0", 0) ]
       @ latch 14 ~det:14 ~kind:extra ~vpin:0 ~exp:0 ~obs:1 ~err:(-6) ~pc:12 ()
       @ [ Fld (14, "DIVCNT", 1); Shd (14, 0, (0, 0, 2)); Fld (14, "TP0", 1); Fld (14, "TP1", 0); Fld (15, "TP0", 0); Fld (15, "TP1", 1);
           Fld (16, "TP0", 0); Fld (16, "TP1", 0); Ret (0, 15, setv 1 1); Shd (15, 0, (2, 1, 1)); Shd (22, 0, (2, 1, 8)); Shd (23, 0, (0, 1, 8));
           Fld (23, "DIVCNT", 2); Fld (23, "LATCH.KIND", extra); Cyc (23, 14); Fld (23, "TP0", 0) ]);
    case "late-edge" "EDGE(0) never seen on the line: LATE at t + 5 (err L + 1 = 3, expected Y = 0, observed 1, PC of the detection cycle)"
      "L7333-L7334 L7414 L7499-L7514" ~e:2 ~l:2 ~check:0x1 ~rows:22
      ~v:(fun k -> if k >= 4 then 1 else 0)
      ([ setx 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 8 @ [ park ])
      ([ Shd (7, 0, (0, 1, 5)); Ret (0, 8, setv 1 0); Shd (8, 0, (2, 0, 1)); Shd (12, 0, (2, 0, 5)); Fld (12, "DIVCNT", 0); Shd (13, 0, (0, 0, 5)) ]
       @ latch 13 ~det:13 ~kind:late ~vpin:0 ~exp:0 ~obs:1 ~err:3 ~pc:11 ()
       @ [ Fld (13, "DIVCNT", 1); Fld (21, "DIVCNT", 1) ]);
    (* E = L = 1: W0 = 2, W1 = 4; REL installed (W0 - 1 = 1) *)
    case "late-level" "LEVEL(1) on vpin 1 with the line low: LATE at t + 4 (err 2, expected 1, observed 0); SETD vp1 = 0: REL(1) installed and released at A = W0 - 1"
      "L7335-L7338 L7341-L7344 L7380-L7382" ~e:1 ~l:1 ~check:0x2 ~rows:18
      ([ setx 2 2 ] @ nops 8 @ [ setd 2 0; park ])
      ([ Ret (0, 2, setx 2 2); Shd (2, 1, (3, 1, 1)); Shd (2, 0, (0, 0, 0)); Shd (5, 1, (3, 1, 4)); Shd (6, 1, (0, 1, 4)) ]
       @ latch 6 ~det:6 ~kind:late ~vpin:1 ~exp:1 ~obs:0 ~err:2 ~pc:4 ()
       @ [ Ret (0, 11, setd 2 0); Shd (11, 1, (4, 1, 1)); Shd (12, 1, (0, 1, 1)); Fld (17, "DIVCNT", 1); Shd (17, 0, (0, 0, 0)) ]);
    case "extra-early" "EDGE(0) and the line falls at A = 1 < W0 = 2: EXTRA err -2 (expected 1, observed 0)" "L7329-L7332 L7414-L7416"
      ~e:1 ~l:1 ~check:0x1 ~rows:18
      ~v:(fun k -> if k >= 3 && k <= 10 then 1 else 0)
      ([ setx 1 1 ] @ nops 7 @ [ setv 1 0; nop; park ])
      ([ Shd (6, 0, (0, 1, 4)); Ret (0, 10, setv 1 0); Shd (10, 0, (2, 0, 1)); Shd (11, 0, (0, 0, 1)) ]
       @ latch 11 ~det:11 ~kind:extra ~vpin:0 ~exp:1 ~obs:0 ~err:(-2) ~pc:9 ()
       @ [ Fld (17, "DIVCNT", 1) ]);
    case "extra-clear" "unexplained change on a steady driven pin with WC = 0: EXTRA err -3 at once; clear-latch OP (latch and counter 0, pin state kept); the line then moves away from Y while EDGE(1) is pending: EXTRA err 0, latched again"
      "L7330-L7332 L7357-L7359 L7387-L7389 L7585-L7594" ~e:2 ~l:2 ~check:0x1 ~rows:22
      ~v:(fun k -> if k >= 9 && k <= 12 then 1 else 0)
      ~ops:[ (0, start 0); (12, B.clear_latch) ]
      ([ setx 1 0 ] @ nops 7 @ [ setv 1 1 ] @ nops 6 @ [ park ])
      ([ Shd (7, 0, (0, 0, 5)); Shd (9, 0, (0, 0, 0)) ]
       @ latch 9 ~det:9 ~kind:extra ~vpin:0 ~exp:0 ~obs:1 ~err:(-3) ~pc:7 ()
       @ [ Fld (9, "DIVCNT", 1); Ret (0, 10, setv 1 1); Shd (10, 0, (2, 1, 1)); Fld (11, "LATCH.KIND", extra); Fld (12, "LATCH.KIND", 0);
           Fld (12, "DIVCNT", 0); Fld (12, "LATCH.CYCLE", 0); Fld (12, "LATCH.PC", 0); Shd (12, 0, (2, 1, 3)); Shd (13, 0, (0, 1, 3)) ]
       @ latch 13 ~det:13 ~kind:extra ~vpin:0 ~exp:1 ~obs:0 ~err:0 ~pc:11 ()
       @ [ Fld (13, "DIVCNT", 1); Fld (13, "TP0", 1) ]);
    (* E = L = 0: W0 = W1 = 3, WC = 0; REL installed (W0 - 1 = 2) *)
    case "rel" "SETD vp0 = 0: REL(1), the line falls at A = 1 <= W0 - 1: EXTRA err -2; REL on vpin 1 released at A = 2, its later fall on the released pin is not checked"
      "L7341-L7344 L7353-L7354 L7380-L7382 L7416" ~e:0 ~l:0 ~check:0x3 ~rows:20
      ~v:(fun k -> (if k >= 5 && k <= 8 then 1 else 0) lor (if k >= 6 && k <= 12 then 2 else 0))
      ([ setx 1 1; setx 2 2 ] @ nops 4 @ [ setd 1 0; nop; setd 2 0 ] @ nops 2 @ [ park ])
      ([ Shd (2, 0, (3, 1, 1)); Shd (3, 1, (3, 1, 1)); Shd (5, 0, (0, 1, 3)); Shd (6, 1, (0, 1, 3)); Ret (0, 8, setd 1 0); Shd (8, 0, (4, 1, 1));
         Shd (9, 0, (0, 1, 1)) ]
       @ latch 9 ~det:9 ~kind:extra ~vpin:0 ~exp:1 ~obs:0 ~err:(-2) ~pc:7 ()
       @ [ Ret (0, 10, setd 2 0); Shd (10, 1, (4, 1, 1)); Shd (11, 1, (4, 1, 2)); Shd (12, 1, (0, 1, 2)); Shd (13, 1, (0, 1, 2)); Fld (19, "DIVCNT", 1) ]);
    (* E = 0, L = 2: W0 = 3, W1 = 5 *)
    case "overlap" "EDGE(0) on vpin 2 while LEVEL(1) is pending at A = 4: FW 0x41 err 1 (expected the new level 0, observed 1); the new EDGE accepted at A = 3"
      "L7361-L7364 L7416 L7533-L7536" ~e:0 ~l:2 ~check:0x4 ~rows:16
      ~v:(fun k -> if k >= 5 && k <= 8 then 4 else 0)
      ([ setx 4 4 ] @ nops 3 @ [ setv 4 0 ] @ nops 6 @ [ park ])
      ([ Shd (2, 2, (3, 1, 1)); Shd (5, 2, (3, 1, 4)); Ret (0, 6, setv 4 0) ]
       @ latch 6 ~det:6 ~kind:fw ~vpin:2 ~exp:0 ~obs:1 ~err:1 ~code:0x41 ~pc:4 ()
       @ [ Shd (6, 2, (2, 0, 1)); Shd (9, 2, (0, 0, 3)); Fld (15, "DIVCNT", 1) ]);
    case "priority" "one cycle with LATE on vpins 0-3, core0 FAIL #7 and core1 FAIL #9: the counter rises by 6, the latch takes core0's vpin 0 LATE"
      "L7531-L7540 L7543 L7499-L7514" ~e:0 ~l:0 ~check:0xF ~rows:12
      ~ops:[ (0, start 0); (1, start 1) ]
      ~prog1:[ nop; nop; fail_k 9; park ]
      [ setx 15 15; nop; nop; fail_k 7; park ]
      (all_pins 4 (3, 1, 3) @ all_pins 5 (0, 1, 3)
       @ [ Ret (0, 5, fail_k 7); Ret (1, 5, fail_k 9); Fld (4, "DIVCNT", 0); Fld (5, "DIVCNT", 6) ]
       @ latch 5 ~det:5 ~kind:late ~vpin:0 ~exp:1 ~obs:0 ~err:1 ~pc:3 ());
    case "counter-sat" "FW 0x41 every 2 cycles (EDGE over a pending EDGE): the counter saturates at 255 (row 511 on), the latch keeps the first entry"
      "L7361-L7364 L7541-L7545 L7531-L7534" ~e:0 ~l:0 ~check:0x1 ~rows:530
      [ setx 1 0; setv 1 1; nop; setv 1 0; jmp 1 ]
      ([ Ret (0, 3, setv 1 1); Ret (0, 5, setv 1 0); Ret (0, 7, setv 1 1) ]
       @ latch 3 ~det:3 ~kind:fw ~vpin:0 ~exp:1 ~obs:0 ~err:(-2) ~code:0x41 ~pc:1 ()
       @ [ Fld (3, "DIVCNT", 1); Fld (4, "DIVCNT", 1); Fld (5, "DIVCNT", 2); Fld (7, "DIVCNT", 3); Fld (509, "DIVCNT", 254); Fld (510, "DIVCNT", 254);
           Fld (511, "DIVCNT", 255); Fld (513, "DIVCNT", 255); Fld (529, "DIVCNT", 255); Cyc (529, 3); Fld (529, "LATCH.ERR", (-2) land 0x1FF) ]);
    case "halt-on-div" "HALT_ON_DIV = 1: the latched LATE halts core0 like a STOP in the detection cycle (PC = next word); after START a second LATE is counted, not latched, and does not halt"
      "L7571-L7584 L7531-L7534" ~e:2 ~l:2 ~check:0x1 ~rows:32 ~cfg:[ (0x15, 1) ]
      ~v:(fun k -> if k >= 4 then 1 else 0)
      ~ops:[ (0, start 0); (20, start 0) ]
      ([ setx 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 5 @ [ setv 1 1; park ])
      (latch 13 ~det:13 ~kind:late ~vpin:0 ~exp:0 ~obs:1 ~err:3 ~pc:11 ()
       @ [ Nz (12, "core0.RUN"); Fld (13, "core0.RUN", 0); Fld (13, "core0.PC", 12); Fld (19, "core0.RUN", 0); Shd (19, 0, (0, 0, 5));
           Ret (0, 22, setv 1 1); Shd (22, 0, (2, 1, 1)); Shd (27, 0, (0, 1, 5)); Fld (27, "DIVCNT", 2); Cyc (27, 13); Nz (28, "core0.RUN") ]);
    case "core-reset" "per-core RESET OP of core0 in the cycle its LATE is due: no report, the pin -> START with Y = A = 0; after START: NONE (latches cleared), then checked again"
      "L7430-L7436 L7437-L7440 L1350" ~e:2 ~l:2 ~check:0x1 ~rows:34
      ~v:(fun k -> if k >= 4 && k <= 26 then 1 else 0)
      ~ops:[ (0, start 0); (13, creset 0); (16, start 0) ]
      ([ setx 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 3 @ [ park ])
      [ Shd (12, 0, (2, 0, 5)); Shd (13, 0, (1, 0, 0)); Fld (13, "core0.RUN", 0); Shd (16, 0, (1, 0, 0)); Shd (17, 0, (0, 0, 0));
        Ret (0, 18, setx 1 1); Shd (18, 0, (3, 1, 1)); Shd (23, 0, (0, 1, 5)); Ret (0, 24, setv 1 0); Shd (24, 0, (2, 0, 1)); Shd (27, 0, (0, 0, 3)); Nolatch ];
    case "mode-switch" "switch-MODE OP while running rejected (OP_REJ, MODE and pin state kept); to DRIVE while halted: NONE, Y = A = 0; to SHADOW: START; after START step 0 installs LEVEL(md = 0)"
      "L7065-L7072 L7426-L7428 L7323-L7325 L7437-L7440" ~e:2 ~l:2 ~check:0x1 ~rows:28
      ~ops:[ (0, start 0); (5, to_drive 0); (9, stop 0); (11, to_drive 0); (13, to_shadow 0); (16, start 0) ]
      [ setx 1 0; park ]
      [ Shd (2, 0, (3, 0, 1)); Fld (4, "OP_REJ", 0); Fld (5, "OP_REJ", 1); Fld (5, "core0.MODE", 1); Shd (5, 0, (3, 0, 4)); Shd (7, 0, (0, 0, 5));
        Fld (9, "core0.RUN", 0); Fld (11, "core0.MODE", 0); Shd (11, 0, (0, 0, 0)); Fld (13, "core0.MODE", 1); Shd (13, 0, (1, 0, 0)); Shd (16, 0, (1, 0, 0));
        Shd (17, 0, (3, 0, 1)); Shd (21, 0, (3, 0, 5)); Shd (22, 0, (0, 0, 5)); Nolatch ];
    case "check-write" "SHADOW_A 0x1 -> 0x3 while running: vpin 1 START, then LEVEL(1) from the latches; 0x3 -> 0x2 in the cycle vpin 0's LATE is due: the LATE stands, vpin 0 -> NONE with Y = A = 0"
      "L7051-L7062 L7437-L7440 L7323-L7325" ~e:2 ~l:2 ~check:0x1 ~rows:24
      ~v:(fun k -> (if k >= 4 then 1 else 0) lor (if k >= 4 && k <= 17 then 2 else 0))
      ~ops:[ (0, start 0); (9, B.wcfg 0 0x18 0x3); (17, B.wcfg 0 0x18 0x2) ]
      ([ setx 3 3 ] @ nops 9 @ [ setv 1 0 ] @ nops 2 @ [ setv 2 0 ] @ nops 3 @ [ park ])
      ([ Shd (2, 0, (3, 1, 1)); Shd (2, 1, (0, 0, 0)); Shd (7, 0, (0, 1, 5)); Shd (8, 1, (0, 0, 0)); Fld (9, "core0.CFG.0x18", 3); Shd (9, 1, (1, 0, 0));
         Shd (10, 1, (3, 1, 1)); Shd (14, 1, (3, 1, 5)); Ret (0, 12, setv 1 0); Shd (12, 0, (2, 0, 1)); Shd (16, 0, (2, 0, 5)); Ret (0, 15, setv 2 0);
         Shd (15, 1, (2, 0, 1)); Shd (17, 1, (2, 0, 3)); Shd (18, 1, (0, 0, 3)) ]
       @ latch 17 ~det:17 ~kind:late ~vpin:0 ~exp:0 ~obs:1 ~err:3 ~pc:15 ()
       @ [ Shd (17, 0, (0, 0, 0)); Fld (17, "core0.CFG.0x18", 2); Fld (23, "DIVCNT", 1) ]);
    case "el-write" "SHADOW_EL written to L = 0 while EDGE(0) is pending at A = 4: resolved in the first cycle with the write in effect (A = 5 >= W1 = 3), LATE err L + 1 = 1"
      "L7051-L7056 L7402-L7405 L7414" ~e:5 ~l:5 ~check:0x1 ~rows:24
      ~v:(fun k -> if k >= 4 then 1 else 0)
      ~ops:[ (0, start 0); (16, B.wcfg 0 0x19 0x0005) ]
      ([ setx 1 1 ] @ nops 9 @ [ setv 1 0 ] @ nops 6 @ [ park ])
      ([ Shd (10, 0, (0, 1, 8)); Ret (0, 12, setv 1 0); Shd (12, 0, (2, 0, 1)); Shd (16, 0, (2, 0, 5)); Fld (16, "core0.CFG.0x19", 5); Fld (16, "DIVCNT", 0) ]
       @ latch 17 ~det:17 ~kind:late ~vpin:0 ~exp:0 ~obs:1 ~err:1 ~pc:15 ()
       @ [ Shd (17, 0, (0, 0, 5)) ]);
    case "od" "VPIN_OD = 1: SETD vp0 = 1 pulls low, LEVEL(0) met; SETV vp0 = 1 releases (REL(0) not installed with E = 2), the line's rise on the released pin is not checked; SETV vp0 = 0 with the line high: LATE"
      "L7115-L7123 L7130-L7134 L7353-L7354 L7380-L7382" ~e:2 ~l:2 ~check:0x1 ~rows:26 ~cfg:[ (0x12, 0x1) ]
      ~v:(fun k -> if k >= 4 && k <= 8 then 0 else 1)
      ([ setd 1 1 ] @ nops 5 @ [ setv 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 7 @ [ park ])
      ([ Ret (0, 2, setd 1 1); Shd (2, 0, (3, 0, 1)); Shd (7, 0, (0, 0, 5)); Ret (0, 8, setv 1 1); Shd (8, 0, (0, 0, 5)); Shd (9, 0, (0, 0, 5));
         Fld (13, "DIVCNT", 0); Ret (0, 14, setv 1 0); Shd (14, 0, (3, 0, 1)); Shd (19, 0, (0, 0, 5)) ]
       @ latch 19 ~det:19 ~kind:late ~vpin:0 ~exp:0 ~obs:1 ~err:3 ~pc:17 ());
    case "init-claim" "INIT vp0, HIGH: the peer edge on the undriven pin ends the hold and becomes an ICLAIM, absorbed by the LEVEL(1) of the held SETX; later, on the driven pin, an ICLAIM matched silently by the EDGE(1) of the held SETV"
      "L7315 L7353-L7359 L7365-L7372 L7759-L7771 L7786-L7790" ~e:2 ~l:2 ~check:0x1 ~rows:28 ~cfg:nco_default
      ~v:(fun k -> if (k >= 6 && k <= 15) || k >= 21 then 1 else 0)
      ([ init_high 0; setx 1 1 ] @ nops 5 @ [ setv 1 0 ] @ nops 3 @ [ init_high 0; setv 1 1; park ])
      [ Ret (0, 2, init_high 0); Fld (2, "core0.INIT_HOLD", 1); Shd (5, 0, (0, 0, 0)); Fld (6, "core0.INIT_HOLD", 0); Shd (6, 0, (7, 0, 1));
        Ret (0, 7, setx 1 1); Shd (7, 0, (3, 1, 1)); Shd (12, 0, (0, 1, 5)); Ret (0, 13, setv 1 0); Shd (13, 0, (2, 0, 1)); Shd (16, 0, (0, 0, 3));
        Ret (0, 17, init_high 0); Shd (20, 0, (0, 0, 3)); Fld (20, "core0.INIT_HOLD", 1); Shd (21, 0, (7, 0, 1)); Ret (0, 22, setv 1 1); Shd (22, 0, (0, 0, 1)); Nolatch ];
    case "halted-freeze" "STOP with LEVEL(1) pending: A frozen while core0 is HALTED (the START cycle included), counts again from the refetch cycle, met at A = 5"
      "L7019-L7022 L7406 L7437-L7438" ~e:2 ~l:2 ~check:0x1 ~rows:18
      ~v:(fun k -> if k >= 4 then 1 else 0)
      ~ops:[ (0, start 0); (4, stop 0); (10, start 0) ]
      [ setx 1 1; nop; nop; park ]
      [ Shd (2, 0, (3, 1, 1)); Shd (3, 0, (3, 1, 2)); Shd (4, 0, (3, 1, 3)); Fld (5, "core0.RUN", 0); Shd (9, 0, (3, 1, 3)); Shd (10, 0, (3, 1, 3));
        Shd (11, 0, (3, 1, 4)); Shd (12, 0, (3, 1, 5)); Shd (13, 0, (0, 1, 5)); Nolatch ];
    case "core1-mute" "core1 in SHADOW runs SETX/SETV/SETD; its SHADOW_A write is rejected (OP_REJ); core1 has no shadow state and no report; core0 (halted, SHADOW, CHECK = 1) keeps START"
      "L7049-L7050 L7079-L7090 L7496" ~e:0 ~l:0 ~check:0x1 ~rows:16
      ~setup:[ to_shadow 1; B.wcfg 1 0x18 0x1 ]
      ~ops:[ (0, start 1) ]
      ~prog1:[ setx 1 1; setv 1 0; setv 1 1; setd 1 0; park ]
      []
      [ Fld (0, "OP_REJ", 1); Fld (0, "core1.MODE", 1); Fld (0, "core1.CFG.0x18", 0); Ret (1, 2, setx 1 1); Ret (1, 5, setd 1 0);
        Fld (5, "core1.SHD.0.K", 0); Fld (5, "core1.SHD.0.A", 0); Fld (15, "core1.SHD.0.K", 0); Shd (15, 0, (1, 0, 0)); Fld (15, "core0.RUN", 0); Nolatch ] ]

(* ------------------------------------------------------------------ layout, the model's run, the checks *)

let lay (x : case) =
  let b =
    B.create
      ~sources:
        [ sp "shdset %s (core0 shadow-unit V2 directed set, test/lockstep/shd; docs/plans/w6-c1/README.md 3.2)" x.id; sp "features: %s" x.feat;
          sp "isa (s13-w5a): %s" x.isa;
          "layout: reset, scrub to cycle 256, core0 INSEL 0x3210, SHADOW_EL, the case's config writes, SHADOW_A = CHECK (LEARN 0), switch-MODE OP of core0 to SHADOW while halted, programs, setup OPs, then from offset 0: OPs at offsets and V per offset" ]
      ()
  in
  B.reset b;
  B.goto b 256;
  List.iter (fun (a, d) -> B.cycle ~op:(B.wcfg 0 a d) b) ([ (0x11, 0x3210); (0x19, (x.l lsl 8) lor x.e) ] @ x.cfg @ [ (0x18, x.check) ]);
  B.cycle ~op:(to_shadow 0) b;
  List.iteri (fun i w -> B.cycle ~op:(B.wprog 0 i w) b) x.prog;
  List.iteri (fun i w -> B.cycle ~op:(B.wprog 1 i w) b) x.prog1;
  List.iter (fun op -> B.cycle ~op b) x.setup;
  let t0 = match B.counter b with Some c -> c | None -> invalid_arg "counter" in
  for k = 0 to x.rows - 1 do
    B.cycle ~v:(x.v k) ?op:(List.assoc_opt k x.ops) b
  done;
  (b, t0)

(* the model's run of a stimulus, row by row (as test/lockstep/e/initset.ml); [t0]: the counter of offset 0 *)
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
       { off = (if (not is_reset) && cnt >= t0 then Some (cnt - t0) else None); g0 = get ex0; g1 = get ex1; mons = o.Model.mons; op = r.S.op;
         vv = r.S.v land 0x1F })
    t.S.rows

let index (tr : trace) =
  let h = Hashtbl.create 64 in
  Array.iteri (fun i r -> match r.off with Some k when not (Hashtbl.mem h k) -> Hashtbl.add h k i | _ -> ()) tr;
  h

let show = function Some v -> sp "0x%X" v | None -> "none"

let ex_to_string = function
  | Shd (k, v, (kk, y, a)) -> sp "after offset %d: core0.SHD.%d (K, Y, A) = (%d, %d, %d)" k v kk y a
  | Fld (k, nm, w) -> sp "after offset %d: %s = 0x%X" k nm w
  | Nz (k, nm) -> sp "after offset %d: %s <> 0" k nm
  | Cyc (k, d) -> sp "after offset %d: LATCH.CYCLE = the counter of offset %d" k d
  | Ret (n, k, w) -> sp "offset %d: core%d retires 0x%04X" k n w
  | Nolatch -> "LATCH.KIND = 0 and DIVCNT = 0 after every row from offset 0"

exception Wrong of string

(* the failures of one expectation on the trace (empty: it holds) *)
let check_ex (tr : trace) idx t0 e =
  let row k = match Hashtbl.find_opt idx k with Some i -> i | None -> raise (Wrong (sp "no row at offset %d" k)) in
  let fld k nm want = let got = tr.(row k).g1 nm in if got = Some want then [] else [ sp "%s = %s, want 0x%X" nm (show got) want ] in
  try
    match e with
    | Shd (k, v, (kk, y, a)) -> fld k (sp "core0.SHD.%d.K" v) kk @ fld k (sp "core0.SHD.%d.Y" v) y @ fld k (sp "core0.SHD.%d.A" v) a
    | Fld (k, nm, w) -> fld k nm w
    | Nz (k, nm) -> (match tr.(row k).g1 nm with Some x when x <> 0 -> [] | got -> [ sp "%s = %s, want non-zero" nm (show got) ])
    | Cyc (k, d) -> fld k "LATCH.CYCLE" ((t0 + d) land 0xFFFFFFFF)
    | Ret (n, k, w) ->
      let r = tr.(row k) in
      let dout = r.g0 (sp "core%d.DOUT" n) in
      if r.mons.(n).Model.retire && dout = Some w then [] else [ sp "retire=%b DOUT=%s" r.mons.(n).Model.retire (show dout) ]
    | Nolatch -> (
        match List.find_opt (fun r -> r.off <> None && (r.g1 "LATCH.KIND" <> Some 0 || r.g1 "DIVCNT" <> Some 0)) (Array.to_list tr) with
        | None -> []
        | Some r ->
          [ sp "after offset %d: LATCH.KIND = %s, DIVCNT = %s" (match r.off with Some k -> k | None -> -1) (show (r.g1 "LATCH.KIND")) (show (r.g1 "DIVCNT")) ])
  with Wrong m -> [ m ]

(* the guards of every case: core0 in SHADOW with CHECK <> 0 in some row from offset 0 (the point of the set), and no
   row with LEARN = 1 (ruling W6-15: LEARN is W6-B2's) *)
let guards (tr : trace) =
  let rows = Array.to_list tr in
  let cfg r = r.g1 "core0.CFG.0x18" in
  let shadow_check = List.exists (fun r -> r.off <> None && r.g1 "core0.MODE" = Some 1 && (match cfg r with Some c -> c land 0xF <> 0 | None -> false)) rows in
  let learn = List.exists (fun r -> match cfg r with Some c -> c land 0x10 <> 0 | None -> false) rows in
  (if shadow_check then [] else [ "guard: no row from offset 0 with core0.MODE = 1 and CHECK <> 0" ])
  @ (if learn then [ "guard: a row with LEARN = core0.CFG.0x18[4] = 1 (W6-B2's, ruling W6-15)" ] else [])

(* a case states some shadow activity: a pin state other than NONE after offset 1 or more, or a latch entry *)
let active (x : case) = List.exists (function Shd (k, _, (kk, _, _)) -> k >= 1 && kk <> 0 | Fld (_, "LATCH.KIND", w) -> w <> 0 | _ -> false) x.exps

let check_case (x : case) tr idx t0 =
  List.concat_map (fun e -> List.map (fun m -> ex_to_string e ^ ": " ^ m) (check_ex tr idx t0 e)) x.exps
  @ guards tr
  @ (if active x then [] else [ "guard: no expectation with a pin state other than NONE or a latch entry" ])

let print_trace id t0 (tr : trace) =
  let n = ref 0 in
  let g f nm = match f nm with Some v -> string_of_int v | None -> "X" in
  let gx f nm = match f nm with Some v -> sp "%X" v | None -> "X" in
  let pins f = String.concat " " (List.init 4 (fun v -> sp "%s/%s/%s" (g f (sp "core0.SHD.%d.K" v)) (g f (sp "core0.SHD.%d.Y" v)) (g f (sp "core0.SHD.%d.A" v)))) in
  let watch f = String.concat " " [ pins f; g f "DIVCNT"; g f "LATCH.KIND"; g f "core0.RUN"; g f "core0.MODE"; g f "OP_REJ" ] in
  Array.iter
    (fun r ->
       match r.off with
       | Some k when !n < 90 && (k = 0 || watch r.g1 <> watch r.g0) ->
         incr n;
         print_endline
           (sp "SHDTRACE %s off=%d V=%X retire0=%b DOUT0=%s after: pins(K/Y/A)=%s DIVCNT=%s KIND=%s RUN0=%s MODE0=%s OP_REJ=%s" id k r.vv
              r.mons.(0).Model.retire (gx r.g0 "core0.DOUT") (pins r.g1) (g r.g1 "DIVCNT") (g r.g1 "LATCH.KIND") (g r.g1 "core0.RUN") (g r.g1 "core0.MODE")
              (g r.g1 "OP_REJ"));
         if r.g1 "LATCH.KIND" <> r.g0 "LATCH.KIND" || r.g1 "LATCH.CYCLE" <> r.g0 "LATCH.CYCLE" then
           print_endline
             (sp "SHDTRACE %s off=%d LATCH kind=%s vpin=%s exp=%s obs=%s err=%s code=%s pc=%s core=%s cycle-t0=%s TP0=%s TP1=%s" id k (g r.g1 "LATCH.KIND")
                (g r.g1 "LATCH.VPIN") (g r.g1 "LATCH.EXPECTED") (g r.g1 "LATCH.OBSERVED") (gx r.g1 "LATCH.ERR") (gx r.g1 "LATCH.CODE") (g r.g1 "LATCH.PC")
                (g r.g1 "LATCH.CORE") (match r.g1 "LATCH.CYCLE" with Some c -> string_of_int (c - t0) | None -> "X") (g r.g1 "TP0") (g r.g1 "TP1"))
       | _ -> ())
    tr

(* ------------------------------------------------------------------ gen *)

let cmd_gen dir =
  (try Sys.mkdir dir 0o755 with Sys_error _ -> ());
  let buf = Buffer.create 4096 in
  Buffer.add_string buf
    "# core0 shadow-unit V2 directed run set, written by test/lockstep/shd/shdset.exe gen (docs/plans/w6-c1/README.md 3.2).\n\
     # Columns: set name cores kind seed rows md5 min_retire isa. md5 = OCaml Digest of the .stim file.\n";
  let cs = cases () in
  let nbad = ref 0 in
  List.iter
    (fun (x : case) ->
       let b, t0 = lay x in
       let t = B.to_stim b in
       let tr = trace_of t t0 in
       let fails = check_case x tr (index tr) t0 in
       let name = "s1-" ^ x.id in
       let f = Filename.concat dir (name ^ ".stim") in
       S.write f t;
       let md5 = Digest.to_hex (Digest.file f) in
       let rows = Array.length t.S.rows in
       let cores = if x.prog1 = [] then 1 else 2 in
       Buffer.add_string buf (sp "shd1 %s %d dir - %d %s 0 %s\n" name cores rows md5 (String.map (fun ch -> if ch = ' ' then '_' else ch) x.isa));
       print_endline
         (sp "SHDGEN %s rows=%d t0=%d expectations=%d %s" name rows t0 (List.length x.exps) (if fails = [] then "OK" else sp "WRONG %d" (List.length fails)));
       if fails <> [] then begin
         incr nbad;
         List.iter (fun m -> print_endline (sp "SHDGEN-WRONG %s: %s" x.id m)) fails
       end;
       print_trace x.id t0 tr)
    cs;
  Out_channel.with_open_bin (Filename.concat dir "sets.txt") (fun oc -> Out_channel.output_string oc (Buffer.contents buf));
  if !nbad = 0 then print_endline (sp "SGEN OK %d stimuli" (List.length cs))
  else begin
    print_endline (sp "SGEN ERROR: %d of %d cases with a failed expectation or guard" !nbad (List.length cs));
    exit 2
  end

(* ------------------------------------------------------------------ bad: the checks' own red test *)

let mutate = function
  | Shd (k, v, (kk, y, a)) -> [ Shd (k, v, ((kk + 1) land 7, y, a)); Shd (k, v, (kk, y lxor 1, a)); Shd (k, v, (kk, y, a + 1)) ]
  | Fld (k, nm, w) -> [ Fld (k, nm, w + 1) ]
  | Nz (k, nm) -> [ Fld (k, nm, 0) ]
  | Cyc (k, d) -> [ Cyc (k, d + 1) ]
  | Ret (n, k, w) -> [ Ret (n, k + 1, w) ]
  | Nolatch -> []

let cmd_bad () =
  let cs = cases () in
  let n = ref 0 and wrong = ref 0 in
  let planted nm holds =
    incr n;
    if holds then begin incr wrong; print_endline (sp "SBAD %s WRONG: the check passed" nm) end else print_endline (sp "SBAD %s FAILS-AS-WANTED" nm)
  in
  let run x = let b, t0 = lay x in let tr = trace_of (B.to_stim b) t0 in (tr, index tr, t0) in
  List.iter
    (fun (x : case) ->
       let tr, idx, t0 = run x in
       List.iteri
         (fun i e -> List.iteri (fun j e' -> planted (sp "%s/%d.%d %s" x.id i j (ex_to_string e')) (check_ex tr idx t0 e' = [])) (mutate e))
         x.exps)
    cs;
  let get id = match List.find_opt (fun (x : case) -> x.id = id) cs with Some x -> x | None -> failwith ("no case " ^ id) in
  (let tr, idx, t0 = run (get "late-edge") in
   planted "late-edge/want-no-latch" (check_ex tr idx t0 Nolatch = []));
  (let tr, _, _ = run { (get "met") with check = 0 } in
   planted "met/check-0 (shadow guard)" (guards tr = []));
  (let tr, _, _ = run { (get "met") with check = 0x1F } in
   planted "met/learn-1 (learn guard)" (guards tr = []));
  planted "met/no-activity (activity guard)" (active { (get "met") with exps = [ Nolatch ] });
  if !wrong = 0 then print_endline (sp "SBAD OK %d planted cases fail" !n)
  else begin
    print_endline (sp "SBAD WRONG %d of %d planted cases pass" !wrong !n);
    exit 1
  end

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (try cmd_gen dir with e -> print_endline ("SGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad" ] -> (try cmd_bad () with e -> print_endline ("SBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | _ -> print_endline "usage: shdset.exe gen OUTDIR | bad"; exit 2
