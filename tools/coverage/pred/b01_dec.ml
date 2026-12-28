(* Batch b01-dec: META-001 and the 37 SIM bins of area DEC (W4-N role 己, 2026-11-21; contract
   tools/coverage/pred/README.md P.3-P.5; bins model/bins.tsv). "Traps" is the monitor trap of the row (isa 3.14.8)
   with the word in DOUT (isa 5.8 D); the word classes are Pv.row_of (isa 5.2, 5.7). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv

let h4 n = P.hex ~width:4 n

(* labels [f w] of every core that traps in this row on word w; a trap under a per-core RESET of the same core is
   discarded and not counted (X1, ruling 38) *)
let on_trap f () v =
  uniq (List.concat_map (fun i -> if trap_x v i then (match word v i with Some w -> f w | None -> []) else []) cores)

let trap_if p = on_trap (fun w -> if p w then P.one else [])
let q01 w = w lsr 14 = 1
let hb w = w lsr 8

(* DEC-001: the word of core0's first execute cycle right after a refetch of a START (STEP = 0; "refetch, then
   issue"); not under a per-core RESET (X1) *)
let dec001 ~after () =
  let pre = ref false in
  fun v ->
    let r =
      if !pre && first_exec_x v 0 && cb v 0 "STEP" = Some 0 then
        (match (if after then ca v 0 "DOUT" else cb v 0 "DOUT") with Some w -> [ h4 w ] | None -> [])
      else []
    in
    pre := refetch v 0;
    r

(* DEC-002: the isa 5.2 row of a word in its first execute cycle, not the first word after a refetch (D-002: hold
   rows between the refetch and the issue do not make it mid-program, Pv.first_after_refetch), not under a per-core
   RESET (X1). [any] (plant): the first word after a refetch counted too *)
let dec002 ~any () =
  let test, update = first_after_refetch () in
  fun v ->
    let r =
      List.concat_map
        (fun i ->
           if first_exec_x v i && (any || not (test i)) then
             (match cb v i "DOUT" with Some w -> (match row_of w with Some k -> [ P.dec k ] | None -> []) | None -> [])
           else [])
        cores
    in
    update v;
    uniq r

let ci_labels = List.concat_map (fun c -> List.map (fun i -> sp "c%di%d" c i) [ 0; 1 ]) [ 0; 1; 2; 3; 4 ]

let dec025_words =
  List.concat_map (fun g -> List.map (fun a -> 0xD000 lor (g lsl 6) lor a) (7 :: List.init 49 (fun k -> 0x0F + k))) [ 0; 1 ]

let set_mask_val w = (fld w 7 4, fld w 3 0)
let is_set w = hb w >= 0xC8 && hb w <= 0xCA

(* isa chapter 4 example tables, the listings of 4.22 and 10.6.6 (with its variant word 0xC540): 102 words *)
let dec037_words =
  [ 0x0500; 0x0501; 0x0510; 0x0570; 0x0571; 0x0572; 0x0674; 0x0676; 0x0800; 0x0A01; 0x1FFF; 0x2500; 0x260C; 0x261C;
    0x2703; 0x2A11; 0x3100; 0x3720; 0x4000; 0x4140; 0x4240; 0x4310; 0x431A; 0x4403; 0x4510; 0x4580; 0x48C1; 0x4930;
    0x4A00; 0x4E10; 0x5300; 0x6500; 0x6520; 0x6580; 0x65C5; 0x6A10; 0x6A80; 0x7020; 0x7180; 0x8008; 0x8009; 0x8FFF;
    0x907D; 0x99FE; 0x99FF; 0xA001; 0xA00E; 0xAA00; 0xAC01; 0xB380; 0xB3FE; 0xB869; 0xB880; 0xB888; 0xB8CC; 0xBBFF;
    0xC004; 0xC007; 0xC015; 0xC400; 0xC420; 0xC431; 0xC520; 0xC530; 0xC540; 0xC560; 0xC600; 0xC611; 0xC660; 0xC680;
    0xC6A0; 0xC6E0; 0xC703; 0xC810; 0xC811; 0xC933; 0xCA44; 0xCC80; 0xCD80; 0xCE0A; 0xCE0F; 0xCE1F; 0xCF01; 0xCF04;
    0xCF05; 0xCF10; 0xCF21; 0xD000; 0xD040; 0xD042; 0xD103; 0xD104; 0xD110; 0xD181; 0xD183; 0xD184; 0xD188; 0xD200;
    0xD204; 0xD20F; 0xD301; 0xD30C ]

let alias w =
  match w with
  | 0x4510 -> [ "ANCHOR" ] | 0x6520 -> [ "DELAY" ] | 0x6500 -> [ "PARK" ]
  | 0xBBFF -> [ "NOT.X" ] | 0xBFFF -> [ "NOT.Y" ] | 0xA001 -> [ "INC.X" ] | 0xA401 -> [ "INC.Y" ]
  | 0xA801 -> [ "DEC.X" ] | 0xAC01 -> [ "DEC.Y" ]
  | w when w land 0xFFC0 = 0x65C0 -> [ "FAIL" ]
  | _ -> []

(* labels [f i w] of every core in the first execute cycle of word w, not under a per-core RESET (X1) *)
let on_issue f () v =
  uniq (List.concat_map (fun i -> if first_exec_x v i then (match cb v i "DOUT" with Some w -> f v i w | None -> []) else []) cores)

let on_retire f () v =
  uniq (List.concat_map (fun i -> if retire v i then (match cb v i "DOUT" with Some w -> f v i w | None -> []) else []) cores)

(* X3 (ruling 38): a rule bin counts a word only if the word breaks no other rule of isa 5.7 (as DEC-010 does) *)
let wait_operand_ok w =
  let c = cidx w and o = fld w 3 0 in
  (c = 3 && o land 1 = 0) || (c = 4 && o <> 0) || (c <> 3 && c <> 4 && o = 0)

let es_ok w = bit w 4 || fld w 3 0 = 0

(* DEC-019: value bits outside a nonzero mask (X3: mask 0 is DEC-018's rule). [wrong] (plant): value bits inside *)
let dec019 ~wrong = trap_if (fun w -> is_set w && let m, x = set_mask_val w in m <> 0 && if wrong then x land m <> 0 else x land lnot m <> 0)

(* DEC-033 (X1; D-033, ruling 38): core i STARTed with RAN = 0 (its first START since the chip reset) while no WPROG
   to its address 0 has been accepted since the chip reset; its next execute cycle traps on 0x0000 at PC 0. Its next
   execute cycle or a per-core RESET ends the wait *)
let dec033 () =
  let wrote0 = Array.make 3 false and armed = Array.make 3 false in
  fun v ->
    if v.P.rst then (Array.fill wrote0 0 3 false; Array.fill armed 0 3 false; [])
    else begin
      let r = List.exists (fun i -> armed.(i) && trap_x v i && word v i = Some 0 && cb v i "PC" = Some 0) cores in
      List.iter
        (fun i ->
           if reset_op v i || exec v i then armed.(i) <- false;
           if start_ok v i && cb v i "RAN" = Some 0 && not wrote0.(i) then armed.(i) <- true;
           match wprog_ok v with Some (c, 0, _) when c = i -> wrote0.(i) <- true | _ -> ())
        cores;
      if r then P.one else []
    end

(* DEC-034 (U-034, stricter reading B, ruling 38): both parts in the run, any core, not under a per-core RESET:
   A, NOP 0x2500 retiring in its issue cycle with n1 <> 0 and PC after = n1 (target 0 not taken); B, a JMP !ALWAYS
   0x25tt with tt <> 0 and tt <> n1 retiring in its issue cycle with PC after = n1. Hit in each row of either part
   once both have been seen *)
let dec034 () =
  let sa = ref false and sb = ref false in
  fun v ->
    let a = ref false and b = ref false in
    List.iter
      (fun i ->
         if issue_x v i && retire_x v i then
           match cb v i "DOUT", n1 v i, ca v i "PC" with
           | Some w, Some n, Some pa when w land 0xFF00 = 0x2500 && pa = n ->
             let t = w land 0xFF in
             if t = 0 && n <> 0 then a := true else if t <> 0 && t <> n then b := true
           | _ -> ())
      cores;
    if !a then sa := true;
    if !b then sb := true;
    if (!a || !b) && !sa && !sb then P.one else []

(* DEC-037 (D-037 and its UNCLEAR words, stricter reading, ruling 38): the words of [dec037_words] and, appended,
   0x5330 (the 4.22 text example WAIT PKTEOP,TR,ANC) and the chapter-4 hex words with a stated class 0x0000, 0xC300,
   0xFFFF (illegal: counted in their trap cycle, which is their issue cycle) and 0x65C0 (FAIL #0) *)
let dec037_all = dec037_words @ [ 0x5330; 0x0000; 0xC300; 0xFFFF; 0x65C0 ]

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  let l id ls f = { P.id; cases = P.Labels ls; make = f } in
  [ s "META-001" (fun () v ->
        if List.exists (fun i -> cb v i "ISR_CNT" = Some 17 || ca v i "ISR_CNT" = Some 17) cores then P.one else []);
    { P.id = "DEC-001"; cases = P.Hex (0, 0xFFFF, 4); make = dec001 ~after:false };
    { P.id = "DEC-002"; cases = P.Dec (1, 34); make = dec002 ~any:false };
    l "DEC-003" ci_labels (on_trap (fun w -> if w lsr 14 = 0 && cidx w < 5 then [ sp "c%di%d" (cidx w) (cinv w) ] else []));
    { P.id = "DEC-004"; cases = P.Dec (0, 4);
      make = on_trap (fun w -> if q01 w && bit w 7 && fld w 6 5 = 0 && cidx w < 5 && es_ok w then [ P.dec (cidx w) ] else []) };
    { P.id = "DEC-005"; cases = P.Dec (0, 4);
      make = on_trap (fun w -> if q01 w && fld w 7 6 = 3 && cidx w < 5 then [ P.dec (cidx w) ] else []) };
    s "DEC-006" (trap_if (fun w -> q01 w && (not (bit w 7)) && fld w 6 5 = 3 && wait_operand_ok w));
    s "DEC-007" (trap_if (fun w -> q01 w && (not (bit w 7)) && fld w 6 5 <> 3 && cidx w <> 3 && cidx w <> 4 && fld w 3 0 <> 0));
    s "DEC-008" (trap_if (fun w -> q01 w && (not (bit w 7)) && fld w 6 5 <> 3 && cidx w = 3 && bit w 0));
    s "DEC-009" (trap_if (fun w -> q01 w && (not (bit w 7)) && fld w 6 5 <> 3 && cidx w = 4 && fld w 3 0 = 0));
    l "DEC-010" [ "INBC"; "OUTB"; "INB"; "PULLPUSH" ]
      (on_trap (fun w ->
           if bit w 4 || fld w 3 0 = 0 then []
           else if q01 w && bit w 7 && fld w 6 5 = 0 && cidx w >= 5 then [ "INBC" ]
           else
             match hb w with
             | 0xC4 when not (bit w 7) -> [ "OUTB" ]
             | 0xC5 when not (bit w 7) -> [ "INB" ]
             | 0xC6 -> [ "PULLPUSH" ]
             | _ -> []));
    s "DEC-011" (trap_if (fun w -> q01 w && bit w 7 && fld w 6 5 = 1));
    s "DEC-012" (trap_if (fun w -> hb w = 0xC1));
    s "DEC-013" (trap_if (fun w -> hb w = 0xC2));
    s "DEC-014" (trap_if (fun w -> w = 0xC300));
    s "DEC-015" (trap_if (fun w -> w >= 0xC480 && w <= 0xC4FF));
    s "DEC-016" (trap_if (fun w -> w >= 0xC580 && w <= 0xC5FF));
    l "DEC-017" [ "EVTW"; "EVTS"; "EVTC" ]
      (on_trap (fun w -> match w with 0xC700 -> [ "EVTW" ] | 0xCC00 -> [ "EVTS" ] | 0xCD00 -> [ "EVTC" ] | _ -> []));
    l "DEC-018" [ "SETV"; "SETD"; "SETX" ]
      (on_trap (fun w -> if is_set w && fld w 7 4 = 0 && fld w 3 0 = 0 then [ List.nth [ "SETV"; "SETD"; "SETX" ] (hb w - 0xC8) ] else []));
    s "DEC-019" (dec019 ~wrong:false);
    s "DEC-020" (trap_if (fun w -> hb w = 0xCB));
    s "DEC-021" (trap_if (fun w -> hb w = 0xCE && fld w 7 5 <> 0));
    { P.id = "DEC-022"; cases = P.Dec (5, 7); make = on_trap (fun w -> if hb w = 0xCF && fld w 7 6 = 0 && fld w 5 3 >= 5 && fld w 2 0 <= 5 then [ P.dec (fld w 5 3) ] else []) };
    { P.id = "DEC-023"; cases = P.Dec (6, 7);
      make = on_trap (fun w -> if hb w = 0xCF && fld w 7 6 = 0 && fld w 5 3 <= 4 && fld w 2 0 >= 6 then [ P.dec (fld w 2 0) ] else []) };
    s "DEC-024" (trap_if (fun w -> hb w = 0xCF && fld w 7 6 <> 0 && fld w 5 3 <= 4 && fld w 2 0 <= 5));
    l "DEC-025" (List.map h4 dec025_words) (on_trap (fun w -> if List.mem w dec025_words then [ h4 w ] else []));
    s "DEC-026" (trap_if (fun w -> hb w = 0xD0 && bit w 7));
    l "DEC-027" [ "b0"; "b1" ] (on_trap (fun w -> match w with 0xD100 -> [ "b0" ] | 0xD180 -> [ "b1" ] | _ -> []));
    s "DEC-028" (trap_if (fun w -> hb w = 0xD1 && fld w 6 5 <> 0 && w land 0x1F <> 0 && not (bit w 7 && bit w 4)));
    s "DEC-029" (trap_if (fun w -> w land 0xFFF0 = 0xD190));
    s "DEC-030" (trap_if (fun w -> hb w = 0xD2 && fld w 7 4 <> 0));
    s "DEC-031" (trap_if (fun w -> hb w = 0xD3 && fld w 7 4 <> 0));
    s "DEC-032" (trap_if (fun w -> w >= 0xD400));
    s "DEC-033" dec033;
    s "DEC-034" dec034;
    (* taken: c of isa 5.8 for JMP, X != 1 (registered X) for DJNZ; target bit 7 set (TW = 8) *)
    l "DEC-035" [ "JMP"; "DJNZ" ]
      (on_retire (fun v i w ->
           if is_jmp w && w land 0x80 <> 0 && cval v i w = Some true then [ "JMP" ]
           else if hb w = 0xC0 && w land 0x80 <> 0 && (match cb v i "X" with Some x -> x <> 1 | None -> false) then [ "DJNZ" ]
           else []));
    l "DEC-036" [ "ANCHOR"; "DELAY"; "PARK"; "FAIL"; "NOT.X"; "NOT.Y"; "INC.X"; "INC.Y"; "DEC.X"; "DEC.Y" ] (on_issue (fun _ _ w -> alias w));
    l "DEC-037" (List.map h4 dec037_all) (on_issue (fun _ _ w -> if List.mem w dec037_all then [ h4 w ] else [])) ]

(* ---- stimuli (rows: Pv.row c = c + 3 after the one reset; the scrub covers counters 0-255, isa 3.14.2) ---- *)

(* dec-trap: core0 runs one illegal word per 4 counters. Word j >= 1 is written at PC 0 by WPROG at k = 256 + 4j,
   START at k+1, the refetch is k+2 and the trap k+3 (isa 3.14.4 START: refetch in h+1, issue in h+2), i.e. row
   k+6 = 262 + 4j; the trap halts the core from k+4 with PC unchanged (isa 4.21), so the next WPROG is accepted.
   Word 0 is the scrubbed 0x0000 (no WPROG: DEC-033's "START without WPROG"). The words are the directed words of
   the how-reached column of DEC-003 .. DEC-032. *)
let trap_words =
  [ 0x0000; 0x0100; 0x2400; 0x2000; 0x4080; 0x6480; 0x40C0; 0x64FF; 0x4060; 0x7F7F; 0x4001; 0x4508; 0x4301; 0x4400;
    0x4581; 0xC401; 0xC501; 0xC601; 0x45A0; 0xC100; 0xC1FF; 0xC200; 0xC300; 0xC480; 0xC580; 0xC700; 0xCC00; 0xCD00;
    0xC800; 0xC905; 0xC812; 0xCB00; 0xCE20; 0xCF28; 0xCF38; 0xCF06; 0xCF27; 0xCF40; 0xD007; 0xD010; 0xD053; 0xD058;
    0xD080; 0xD100; 0xD180; 0xD121; 0xD190; 0xD210; 0xD310; 0xD400; 0xFFFF; 0xC900 ]

let trap_row w = 262 + (4 * index w trap_words)

let s_trap =
  stim ~len:(256 + (4 * List.length trap_words) + 8)
    (List.concat
       (List.mapi (fun j w -> let k = 256 + (4 * j) in (if j = 0 then [] else [ (k, B.wprog 0 0 w) ]) @ [ (k + 1, B.ctrl 0 1) ]) trap_words))

(* dec-run: one word of each isa 5.2 row (row j+1 at index j) in the middle of a running program on core0. Counter
   256 writes NOP 0x2500 at PC 0, 257 PARK 0x6500 at PC 2. Word j: k = 258 + 8j: WPROG at PC 1 (k), WREG PC = 0
   (k+1), START (k+2), refetch (k+3), the NOP at PC 0 issues (k+4, the first word after the refetch), word j issues
   in k+5 = row 266 + 8j; a legal word that falls through or jumps to 2 reaches PARK in k+6, which stalls; STOP in
   k+7 halts the core (a trapped core is already HALTED; STOP has no effect there, isa 3.14.5). *)
let run_words =
  [ 0x0502; 0x4500; 0x4060; 0x4580; 0x45A0; 0x45C0; 0x8008; 0xA001; 0xC002; 0xC100; 0xC200; 0xC300; 0xC400; 0xC480;
    0xC500; 0xC580; 0xC6A0; 0xC701; 0xC810; 0xC910; 0xCA10; 0xCB00; 0xCC01; 0xCD01; 0xCE00; 0xCF00; 0xCF06; 0xD040;
    0xD080; 0xD110; 0xD190; 0xD200; 0xD300; 0xD310 ]

let run_row j = 266 + (8 * j)

let s_run =
  stim ~len:(258 + (8 * List.length run_words) + 8)
    ([ (256, B.wprog 0 0 0x2500); (257, B.wprog 0 2 0x6500) ]
     @ List.concat
       (List.mapi
          (fun j w -> let k = 258 + (8 * j) in [ (k, B.wprog 0 1 w); (k + 1, B.wreg 0 3 0); (k + 2, B.ctrl 0 1); (k + 7, B.ctrl 0 2) ])
          run_words))

(* dec-alias: core0 runs the alias words from PC 0, START at counter 300: refetch 301, then one word per cycle from
   302 = row 305: ANCHOR (WAIT ALWAYS, ANC: met, 1 cycle), DELAY (WAIT !ALWAYS, TR with TR = 0: timeout in the issue
   cycle, isa 3.5.3, so its slot NOP runs next), NOP, NOT X, NOT Y, INC X, INC Y, DEC X, DEC Y, FAIL 1 (ASSERT
   !ALWAYS fails; HALT_ON_DIV = 0, the core goes on), PARK (row 315). Core1: JMP ALWAYS 0x90, at 0x90 DJNZ X,0xA0
   (X = 0, X != 1: taken), at 0xA0 PARK; START at 301: refetch 302, JMP 303 (row 306), DJNZ 304 (row 307). *)
let alias_prog = [ 0x4510; 0x6520; 0x2500; 0xBBFF; 0xBFFF; 0xA001; 0xA401; 0xA801; 0xAC01; 0x65C1; 0x6500 ]

let s_alias =
  stim ~len:330
    (prog 0 0 256 alias_prog
     @ [ (267, B.wprog 1 0 0x0590); (268, B.wprog 1 0x90 0xC0A0); (269, B.wprog 1 0xA0 0x6500); (300, B.ctrl 0 1); (301, B.ctrl 1 1) ])

(* ---- stimuli added after the independent review (docs/plans/w4-n-pred1-review/review.md, main-session ruling 38),
   each written to be red on the predicate before the fix and green after it ---- *)

(* the dec-trap layout for any word list (word j: WPROG at PC 0 in k = 256 + 4j, START k+1, refetch k+2, trap k+3 =
   row 262 + 4j; a leading 0x0000 is the scrubbed word, not written). [reset]: a per-core RESET of core0 in every trap
   counter k+3, so every trap is discarded (finding X1; isa 3.14.7: the OP discards the core's own activity of the
   cycle except the DOUT load) *)
let trap_stim ?(reset = false) words =
  stim ~len:(256 + (4 * List.length words) + 8)
    (List.concat
       (List.mapi
          (fun j w ->
             let k = 256 + (4 * j) in
             (if j = 0 && w = 0x0000 then [] else [ (k, B.wprog 0 0 w) ])
             @ [ (k + 1, B.ctrl 0 1) ]
             @ if reset then [ (k + 3, B.ctrl 0 4) ] else [])
          words))

(* dec-trapr: dec-trap with the RESET in every trap counter (X1): no trap bin may count these traps *)
let s_trapr = trap_stim ~reset:true trap_words

(* dec-x3: illegal words with two independent trap reasons (finding X3), one rule bin each: 0x4081 INBC c = 0 with
   e = 0, s = 1 (also the side-set rule, DEC-010); 0x7F7F WAIT m = 11 with c = 31, o = 0xF (also the operand rule,
   DEC-007); 0xC905 SETD mask 0 with v = 5 (a value bit outside the mask too); 0xCF2E MOV d = 5 with s = 6 (DEC-023
   too); 0xCF68 MOV bits [7:6] = 01 with d = 5; 0xD120 CTL bits [6:5] = 01 with s = 0 (DEC-027 too); 0xD1B0 CTL bits
   [6:5] = 01 with b = 1, s4 = 1 (the reserved row 31 too). Rows as dec-trap: word j traps in row 262 + 4j. *)
let x3_words = [ 0x4081; 0x7F7F; 0xC905; 0xCF2E; 0xCF68; 0xD120; 0xD1B0 ]
let s_x3 = trap_stim x3_words

(* dec-hold (finding D-002): core0 in SHADOW (switch-MODE OP while HALTED, CHECK = 0 as rule 定3 allows), NCO_PER =
   10.0 and H = 7.0 (isa 8.11.3: firmware using INIT sets H >= 4.0), program 0 INIT vp0, HIGH (0xD304, o = 0, no
   timeout), 1 LDI X,#1 (0x8001, isa 5.2 row 7), 2 PARK. START 264: refetch 265, INIT retires 266, LDI held from 267
   (INIT_HOLD); STOP 270 in the hold (HALTED from 271; INIT_HOLD survives the halt, isa 3.14.4); START 274: refetch
   275, hold 276-277; V0 rises in 278 (the peer edge): the hold ends in 278 and the LDI issues in 279 (row 282), the
   first word after the refetch of 275, so DEC-002 must not count it (row 7). PARK from 280. *)
let s_hold =
  stim ~len:300 ~vs:(fun c -> if c >= 278 then 1 else 0)
    [ (256, B.wcfg 0 0x03 0x0000); (257, B.wcfg 0 0x02 0x0A00); (258, B.wcfg 0 0x05 0x0000); (259, B.wcfg 0 0x04 0x0700);
      (260, B.ctrl 0 6); (261, B.wprog 0 0 0xD304); (262, B.wprog 0 1 0x8001); (263, B.wprog 0 2 0x6500); (264, B.ctrl 0 1);
      (270, B.ctrl 0 2); (274, B.ctrl 0 1) ]

(* dec-misc: (D-033) 256 WPROG 0x0000 at PC 0 (an explicit write, not scrubbed memory), START 257: refetch 258, trap
   259 (row 262). (U-034, D-037) program 0 NOP 0x2500 (n1 = 1), 1 JMP !ALWAYS,7 (0x2507: target 7 <> n1 = 2), 2 WAIT
   PKTEOP,TR,ANC (0x5330, isa 4.22; TR = 0: like POLL, isa 3.5.3; PKT_EOP = 0: not met, the slot n1 = 3 runs), 3 NOP
   (the slot), 4 FAIL #0 (0x65C0, ASSERT !ALWAYS: fails, HALT_ON_DIV = 0), 5 PARK (260-265); START 266: refetch 267,
   then PC k issues in 268 + k = row 271 + k. *)
let s_misc =
  stim ~len:290
    ([ (256, B.wprog 0 0 0x0000); (257, B.ctrl 0 1) ] @ prog 0 0 260 [ 0x2500; 0x2507; 0x5330; 0x2500; 0x65C0; 0x6500 ] @ [ (266, B.ctrl 0 1) ])

(* dec-aliasr (X1): dec-alias with a per-core RESET of core0 in 303, the issue cycle of DELAY (PC 1, the second word
   after the refetch): DELAY is discarded; core0 is HALTED from 304. Core1 runs as in dec-alias: its PARK at 0xA0
   issues in 305 (row 308), mid-program. *)
let s_aliasr =
  stim ~len:330
    (prog 0 0 256 alias_prog
     @ [ (267, B.wprog 1 0 0x0590); (268, B.wprog 1 0x90 0xC0A0); (269, B.wprog 1 0xA0 0x6500); (300, B.ctrl 0 1); (301, B.ctrl 1 1);
         (303, B.ctrl 0 4) ])

let rec expects0 () : P.expect list =
  let t = ex "dec-trap" and r = ex "dec-run" and a = ex "dec-alias" in
  let tf bin label w = t bin label (P.First (trap_row w)) in
  let f k = P.First k in
  [ t "META-001" "-" P.Never; r "META-001" "-" P.Never; a "META-001" "-" P.Never;
    tf "DEC-001" "0x0000" 0x0000; tf "DEC-001" "0x0100" 0x0100; tf "DEC-001" "0xFFFF" 0xFFFF; t "DEC-001" "0x2500" P.Never;
    r "DEC-001" "0x2500" (f 265); a "DEC-001" "0x4510" (f 305); a "DEC-001" "0x6520" P.Never;
    r "DEC-002" "1" (f (run_row 0)); r "DEC-002" "2" (f 267) (* PARK after word 0 (JMP 2), before word 1 *);
    r "DEC-002" "3" (f (run_row 2)); r "DEC-002" "17" (f (run_row 16)); r "DEC-002" "29" (f (run_row 28));
    r "DEC-002" "34" (f (run_row 33)); a "DEC-002" "2" (f 306); a "DEC-002" "9" (f 307);
    tf "DEC-003" "c0i0" 0x0000; tf "DEC-003" "c1i0" 0x0100; tf "DEC-003" "c4i1" 0x2400; tf "DEC-003" "c0i1" 0x2000;
    t "DEC-003" "c2i0" P.Never;
    tf "DEC-004" "0" 0x4080; tf "DEC-004" "4" 0x6480; t "DEC-004" "2" P.Never;
    tf "DEC-005" "0" 0x40C0; tf "DEC-005" "4" 0x64FF;
    tf "DEC-006" "-" 0x4060; tf "DEC-007" "-" 0x4001; tf "DEC-008" "-" 0x4301; tf "DEC-009" "-" 0x4400;
    tf "DEC-010" "INBC" 0x4581; tf "DEC-010" "OUTB" 0xC401; tf "DEC-010" "INB" 0xC501; tf "DEC-010" "PULLPUSH" 0xC601;
    tf "DEC-011" "-" 0x45A0; tf "DEC-012" "-" 0xC100; tf "DEC-013" "-" 0xC200; tf "DEC-014" "-" 0xC300;
    tf "DEC-015" "-" 0xC480; tf "DEC-016" "-" 0xC580;
    tf "DEC-017" "EVTW" 0xC700; tf "DEC-017" "EVTS" 0xCC00; tf "DEC-017" "EVTC" 0xCD00;
    tf "DEC-018" "SETV" 0xC800; t "DEC-018" "SETX" P.Never;
    tf "DEC-018" "SETD" 0xC900 (* corrected after the review (X3, ruling 38): 0xC905 has two trap reasons (mask 0 and value
                                  bits outside the mask), so it counts for neither rule bin; 0xC900 is SETD alone *);
    tf "DEC-019" "-" 0xC812 (* corrected after the review (X3): 0xC905 also has mask 0 (DEC-018); 0xC812 has only value
                               bits outside a nonzero mask *);
    tf "DEC-020" "-" 0xCB00; tf "DEC-021" "-" 0xCE20;
    tf "DEC-022" "5" 0xCF28; tf "DEC-022" "7" 0xCF38; t "DEC-022" "6" P.Never;
    tf "DEC-023" "6" 0xCF06; tf "DEC-023" "7" 0xCF27; tf "DEC-024" "-" 0xCF40;
    tf "DEC-025" "0xD007" 0xD007; tf "DEC-025" "0xD010" 0xD010; tf "DEC-025" "0xD053" 0xD053; tf "DEC-025" "0xD058" 0xD058;
    t "DEC-025" "0xD03F" P.Never;
    tf "DEC-026" "-" 0xD080; tf "DEC-027" "b0" 0xD100; tf "DEC-027" "b1" 0xD180; tf "DEC-028" "-" 0xD121;
    tf "DEC-029" "-" 0xD190; tf "DEC-030" "-" 0xD210; tf "DEC-031" "-" 0xD310; tf "DEC-032" "-" 0xD400;
    t "DEC-033" "-" (P.Rows [ trap_row 0x0000 ]); r "DEC-033" "-" P.Never;
    r "DEC-034" "-" P.Never; a "DEC-034" "-" P.Never (* both corrected after the review (U-034, stricter reading, ruling 38):
                                                           the bin needs 0x2500 with n1 <> 0 and a never-taken JMP
                                                           0x25tt with tt <> 0 and <> n1; dec-run and dec-alias have no
                                                           0x25tt with tt <> 0 *); t "DEC-034" "-" P.Never;
    a "DEC-035" "JMP" (f 306); a "DEC-035" "DJNZ" (f 307); r "DEC-035" "JMP" P.Never;
    a "DEC-036" "ANCHOR" (f 305); a "DEC-036" "DELAY" (f 306); a "DEC-036" "NOT.X" (f 308); a "DEC-036" "NOT.Y" (f 309);
    a "DEC-036" "INC.X" (f 310); a "DEC-036" "INC.Y" (f 311); a "DEC-036" "DEC.X" (f 312); a "DEC-036" "DEC.Y" (f 313);
    a "DEC-036" "FAIL" (f 314);
    a "DEC-036" "PARK" (f 308) (* core1's PARK at 0xA0 issues in counter 305, before core0's (row 315); expectation
                                  corrected after run c1, where 315 was written without core1, see STATUS.txt *); r "DEC-036" "PARK" (f 267); r "DEC-036" "INC.X" (f (run_row 7));
    r "DEC-037" "0x2500" (f 265); r "DEC-037" "0x6500" (f 267); r "DEC-037" "0x8008" (f (run_row 6));
    a "DEC-037" "0x4510" (f 305); a "DEC-037" "0xAC01" (f 313); t "DEC-037" "0x2500" P.Never ]
  @ new_expects ()

(* the expectations of the stimuli added after the review (each red on the predicate before the fix) *)
and new_expects () : P.expect list =
  let tr = ex "dec-trapr" and x = ex "dec-x3" and h = ex "dec-hold" and m = ex "dec-misc" and ar = ex "dec-aliasr" in
  let t = ex "dec-trap" in
  let f k = P.First k in
  let nv e bin label = e bin label P.Never in
  (* X1: no trap of dec-trapr counts *)
  List.map (fun (b, l) -> nv tr b l)
    [ ("DEC-001", "0x0000"); ("DEC-001", "0x0100"); ("DEC-001", "0xFFFF"); ("DEC-003", "c0i0"); ("DEC-003", "c4i1");
      ("DEC-004", "0"); ("DEC-005", "0"); ("DEC-006", "-"); ("DEC-007", "-"); ("DEC-008", "-"); ("DEC-009", "-");
      ("DEC-010", "INBC"); ("DEC-010", "OUTB"); ("DEC-010", "INB"); ("DEC-010", "PULLPUSH"); ("DEC-011", "-");
      ("DEC-012", "-"); ("DEC-013", "-"); ("DEC-014", "-"); ("DEC-015", "-"); ("DEC-016", "-"); ("DEC-017", "EVTW");
      ("DEC-017", "EVTS"); ("DEC-017", "EVTC"); ("DEC-018", "SETV"); ("DEC-019", "-"); ("DEC-020", "-"); ("DEC-021", "-");
      ("DEC-022", "5"); ("DEC-023", "6"); ("DEC-024", "-"); ("DEC-025", "0xD007"); ("DEC-026", "-"); ("DEC-027", "b0");
      ("DEC-028", "-"); ("DEC-029", "-"); ("DEC-030", "-"); ("DEC-031", "-"); ("DEC-032", "-"); ("DEC-033", "-") ]
  @ [ (* X3: the words with two trap reasons count for neither rule bin *)
      nv x "DEC-004" "0"; nv x "DEC-006" "-"; nv x "DEC-018" "SETD"; nv x "DEC-019" "-"; nv x "DEC-022" "5"; nv x "DEC-024" "-";
      nv x "DEC-028" "-";
      (* D-002: the LDI after the refetch-hold-issue sequence is not mid-program *)
      nv h "DEC-002" "7";
      (* D-033: an explicitly written 0x0000 is not scrubbed memory *)
      nv m "DEC-033" "-";
      (* U-034 (stricter reading): 0x2500 with n1 <> 0 (row 271) and JMP !ALWAYS with a target <> 0 and <> n1 (row 272) *)
      m "DEC-034" "-" (f 272);
      (* D-037 and its UNCLEAR words (stricter reading: every chapter-4 hex word with a stated class) *)
      m "DEC-037" "0x5330" (f 273); m "DEC-037" "0x65C0" (f 275); m "DEC-037" "0x0000" (f 262); m "DEC-037" "0x2500" (f 271);
      t "DEC-037" "0x0000" (P.First (trap_row 0x0000)); t "DEC-037" "0xC300" (P.First (trap_row 0xC300));
      t "DEC-037" "0xFFFF" (P.First (trap_row 0xFFFF));
      (* X1 for the issue-based bins: DELAY of core0 under the RESET; core1's PARK (row 2) at 308 *)
      ar "DEC-002" "2" (f 308); nv ar "DEC-036" "DELAY"; nv ar "DEC-037" "0x6520"; ar "DEC-036" "ANCHOR" (f 305) ]

let expects = expects0 ()

(* planted wrong predicates (plan 定19), with their stated effect in [predict] *)
let plants : P.plant list =
  [ { P.plant = "dec001-after-dout"; target = "DEC-001"; wrong = dec001 ~after:true };
    { P.plant = "dec002-counts-first-after-refetch"; target = "DEC-002"; wrong = dec002 ~any:true };
    { P.plant = "dec019-value-inside-mask"; target = "DEC-019"; wrong = dec019 ~wrong:true } ]

(* dec001-after-dout reads the word fetched in the issue cycle (after.DOUT = mem[ADDR]): at the trap of 0x0100 (JMP
   TXNE, not taken: ADDR = n1 = 1, scrubbed 0x0000) it gives 0x0000, and at ANCHOR's issue it gives the word at PC 1,
   0x6520. dec002 without the refetch rule counts the NOP at PC 0 (row 1, JMP !ALWAYS) one row before word 0.
   dec019 testing v AND m misses 0xC812 (m = 1, v = 2): never (0xC905, m = 0, no longer counts after the review, X3). *)
let predict =
  [ pr "dec001-after-dout" "dec-trap" "DEC-001" "0x0100" (Some (trap_row 0x0100)) None;
    pr "dec001-after-dout" "dec-trap" "DEC-001" "0x0000" (Some 262) (Some 262);
    pr "dec001-after-dout" "dec-alias" "DEC-001" "0x6520" None (Some 305);
    pr "dec002-counts-first-after-refetch" "dec-run" "DEC-002" "1" (Some 266) (Some 265);
    pr "dec019-value-inside-mask" "dec-trap" "DEC-019" "-" (Some (trap_row 0xC812)) None ]

let batch : P.batch =
  { P.batch = "b01-dec"; preds; stims =
      [ ("dec-trap", s_trap); ("dec-run", s_run); ("dec-alias", s_alias); ("dec-trapr", s_trapr); ("dec-x3", s_x3); ("dec-hold", s_hold);
        ("dec-misc", s_misc); ("dec-aliasr", s_aliasr) ];
    expects; plants }
