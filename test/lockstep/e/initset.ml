(* test/lockstep/e/initset.ml: INIT's V2 directed run set (plan row W4-E; core bench round 2, role 乙, 2026-11-21;
   main-session ruling 25). Contract: docs/plans/w4-d-v2/README.md 8.14. Spec citations: docs/specs/isa.md at tag
   s13-w4a, chiefly 8.11.3 L7682-7781 (INIT), 8.2.1-8.2.2 (MODE), 7.5.6 (h'), 7.8.3 (T, the prescaler), 3.14 (run
   control); the case list of docs/plans/w4-e/STATUS.txt ("What INIT's V2 directed run set needs") and the INIT bins of
   model/bins.tsv (INIT-001..015, 021, 022, 030..033; FLAG-006).

   The set needs MODE OPs (switch-MODE, chapter 8), INIT words and V edges, so it is not a scope-D set (rules D1, D2,
   D4 of test/lockstep/d) and does not run on the core bench: it runs on --rtl model (README H.6) now and on the full
   chip after W4-G. CHECK (CFG 0x18) stays 0 in every stimulus: no INIT claim, no shadow-unit report (the claim bins
   INIT-016..020, 023..029 need the shadow unit, W6).

   usage (from the root of the tree; OCaml runs only on the build machine):
     initset.exe gen OUTDIR
         writes OUTDIR/<name>.stim for every case and OUTDIR/sets.txt (columns: set name cores kind seed rows md5
         min_retire bins); checks every case's stated end of hold on the model's run of the generated stimulus
         (one "INITGEN <name> ..." line each: c, d, d - c, how the hold ended, TOUT after it); last line
         "IGEN OK <n> stimuli" (exit 0) or "IGEN ERROR: <why>" (exit 2)
     initset.exe bad
         the checks' own red test: planted cases (a real case with a wrong expectation or a corner that does not
         hold) must each fail its check; "IBAD <planted> FAILS-AS-WANTED: <why>" or "IBAD <planted> WRONG: ...";
         last line "IBAD OK <n> planted cases fail" (exit 0) or "IBAD WRONG ..." (exit 1) *)
open Modelrun_model
module B = Lockstep.Conv.Builder
module S = Lockstep.Stim

let sp = Printf.sprintf

(* ------------------------------------------------------------------ words (isa 4.1.4) and OPs (isa A.8) *)
let nop = 0x2500
let park = 0x6500
let ldi r n = 0x8000 lor (r lsl 11) lor (n land 0x7FF)
let ldi_x n = ldi 0 n
let ldi_y n = ldi 1 n
let delay = 0x6520 (* WAIT !ALWAYS, m = 01: a TR timeout *)
let illegal = 0xFFFF

(* INIT vpN, p [, TR]: 0xD300 | o << 3 | p << 2 | v (isa 4.1.4, model/src/decode.ml row 0x13) *)
let init ~o ~p v = 0xD300 lor ((if o then 1 else 0) lsl 3) lor ((p land 1) lsl 2) lor (v land 3)

let start n = B.ctrl n 1
let stop n = B.ctrl n 2
let stepop n = B.ctrl n 3
let creset n = B.ctrl n 4
let to_drive n = B.ctrl n 5
let to_shadow n = B.ctrl n 6

(* ------------------------------------------------------------------ cases *)

type expect =
  | Noop  (* INIT retires as a 1-cycle no-op: no hold, TOUT unchanged *)
  | Edge of { refetch : bool }  (* the hold ends on the peer edge (from V and INSEL); [refetch]: in a refetch cycle *)
  | Timeout of { len : int option; refetch : bool }  (* the hold ends by the TR timeout, TOUT 1; d - c = len *)
  | Edge_wins of int  (* peer edge and timeout in the same cycle d = c + n: the edge wins, TOUT 0 *)
  | Cleared  (* INIT_HOLD cleared by a per-core RESET or a switch-MODE OP of the core *)

type case = {
  id : string;
  bins : string;
  feat : string;
  isa : string;
  core : int;
  shadow : bool;  (* a switch-MODE OP to SHADOW while halted, before the program *)
  cfg : (int * int) list;  (* host config writes of the core after the NCO defaults (later writes win) *)
  prog : int list;
  setup : Model.op list;  (* after the program load, one per row *)
  ops : (int * Model.op) list;  (* at offsets from T (offset 0: START or STEP) *)
  v : int -> int;  (* V at offset k from T; 0 before T *)
  rows : int;  (* rows from T *)
  checks : (int * bool * expect) list;  (* INIT word, its o bit, expectation for its first retire *)
  post : (string * (trace -> c:int -> d:int -> bool)) list;  (* further corners on the first check's c and d *)
}

and row_info = {
  off : int option;  (* offset from T *)
  g0 : string -> int option;  (* the export before the row *)
  g1 : string -> int option;  (* after it *)
  mons : Model.mon array;
  op : Model.op option;
  vv : int;
  vprev : int;
}

and trace = row_info array

(* NCO_PER = 10.0 cycles, H = 7.0 cycles (H >= 4.0, isa 8.11.3 "Firmware using INIT must set H >= 4.0") *)
let nco_default = [ (0x03, 0x0000); (0x02, 0x0A00); (0x05, 0x0000); (0x04, 0x0700) ]

let case ?(core = 0) ?(shadow = true) ?(cfg = []) ?(setup = []) ?(ops = [ (0, start 0) ]) ?(v = fun _ -> 0) ?(rows = 40) ?(post = [])
    id bins feat isa prog checks =
  { id; bins; feat; isa; core; shadow; cfg; prog; setup; ops; v; rows; checks; post }

let after k x off = if off >= k then x else 0
let at_or_after k off = if off >= k then 1 else 0

let lay (x : case) =
  let n = x.core in
  let b =
    B.create
      ~sources:
        [ sp "initset %s on core %d (INIT V2 directed set, test/lockstep/e; docs/plans/w4-d-v2/README.md 8.14)" x.id n;
          sp "features: %s" x.feat; sp "bins: %s" x.bins; sp "isa (s13-w4a): %s" x.isa;
          "layout: reset, scrub to cycle 256, NCO_PER = 0x000A00 and H = 0x000700 unless the case writes others, the case's config writes, the switch-MODE OP to SHADOW (if any) while halted, program, setup OPs, then from T: OPs at offsets and V per offset" ]
      ()
  in
  B.reset b;
  B.goto b 256;
  List.iter (fun (a, v) -> B.cycle ~op:(B.wcfg n a v) b) (nco_default @ x.cfg);
  if x.shadow then B.cycle ~op:(to_shadow n) b;
  List.iteri (fun i w -> B.cycle ~op:(B.wprog n i w) b) x.prog;
  List.iter (fun op -> B.cycle ~op b) x.setup;
  let t0 = match B.counter b with Some c -> c | None -> invalid_arg "counter" in
  for k = 0 to x.rows - 1 do
    B.cycle ~v:(x.v k) ?op:(List.assoc_opt k x.ops) b
  done;
  (b, t0)

(* the model's run of a stimulus, row by row; [t0]: the counter of offset 0 *)
let trace_of (t : S.t) t0 : trace =
  let s = Model.create ~build:t.S.build () in
  let get ex n = match List.assoc_opt n ex with Some (Model.V x) -> Some x | _ -> None in
  let before = ref (Model.export s) and vprev = ref 0 in
  Array.map
    (fun (r : S.row) ->
       let is_reset = r.S.rst <> S.Run in
       let cnt = s.Model.counter in
       let ex0 = !before in
       let o = Model.step s ~rst:is_reset ~v:r.S.v ?op:r.S.op () in
       let ex1 = Model.export s in
       before := ex1;
       let vp = !vprev in
       vprev := (if is_reset then 0 else r.S.v land 0x1F);
       { off = (if (not is_reset) && cnt >= t0 then Some (cnt - t0) else None); g0 = get ex0; g1 = get ex1; mons = o.Model.mons;
         op = r.S.op; vv = r.S.v land 0x1F; vprev = vp })
    t.S.rows

let fail fmt = Printf.ksprintf failwith fmt

(* the vpin's VIS bit: INSEL[v] (CFG 0x11, isa 2.15.3) as the case writes it, else 0 *)
let insel (x : case) v = match List.assoc_opt 0x11 (List.rev x.cfg) with Some w -> (w lsr (4 * v)) land 0xF | None -> 0

(* check one INIT word of a case; returns (c, d) as row indexes (d = -1 when there is no hold) *)
let check_one (x : case) (tr : trace) (w, o, e) =
  let n = x.core in
  let pf nm = sp "core%d.%s" n nm in
  let len = Array.length tr in
  let rec find k = if k >= len then fail "%s: INIT 0x%04X never retires on core %d" x.id w n
    else if tr.(k).mons.(n).Model.retire && tr.(k).g0 (pf "DOUT") = Some w then k else find (k + 1) in
  let c = find 0 in
  let p = (w lsr 2) land 1 and vp = w land 3 in
  let bit = insel x vp in
  let edge_at k = (tr.(k).vv lsr bit) land 1 = p && (tr.(k).vprev lsr bit) land 1 <> p in
  let tout_before k = tr.(k).g0 (pf "TOUT") and tout_after k = tr.(k).g1 (pf "TOUT") in
  match e with
  | Noop ->
    for k = c to len - 1 do if tr.(k).g1 (pf "INIT_HOLD") <> Some 0 then fail "%s: INIT_HOLD = 1 after row %d (want a no-op)" x.id k done;
    if tout_after c <> tout_before c then fail "%s: TOUT written by the no-op INIT" x.id;
    print_endline (sp "INITGEN %s core=%d word=0x%04X c=%d end=noop" x.id n w c);
    (c, -1)
  | _ ->
    if tr.(c).g1 (pf "INIT_HOLD") <> Some 1 then fail "%s: INIT_HOLD not set at edge c+1 (c = row %d)" x.id c;
    let rec fend k = if k >= len then fail "%s: the hold from row %d never ends" x.id c
      else if tr.(k).g0 (pf "INIT_HOLD") = Some 1 && tr.(k).g1 (pf "INIT_HOLD") = Some 0 then k else fend (k + 1) in
    let d = fend (c + 1) in
    let is_refetch = tr.(d).mons.(n).Model.refetch in
    let how = if edge_at d then "edge" else if tout_after d = Some 1 then "timeout" else "cleared" in
    print_endline
      (sp "INITGEN %s core=%d word=0x%04X c=%d d=%d len=%d end=%s refetch=%b tout=%s" x.id n w c d (d - c) how is_refetch
         (match tout_after d with Some t -> string_of_int t | None -> "X"));
    let cleared_by_op =
      match tr.(d).op with
      | Some op -> op.Model.typ = 2 && (op.Model.addr lsr 8) land 3 = n && List.mem (op.Model.addr land 0xF) [ 4; 5; 6 ]
      | None -> false
    in
    (match e with
     | Noop -> ()
     | Edge { refetch } ->
       if not (edge_at d) then fail "%s: the hold ends in row %d without the peer edge" x.id d;
       if refetch <> is_refetch then fail "%s: hold end in a refetch cycle %b, want %b" x.id is_refetch refetch;
       let want = if o then Some 0 else tout_before d in
       if tout_after d <> want then fail "%s: TOUT after the edge is not as stated" x.id
     | Timeout { len = l; refetch } ->
       if edge_at d then fail "%s: the hold ends in row %d on an edge, want the timeout" x.id d;
       if tout_after d <> Some 1 then fail "%s: TOUT after the timeout is not 1" x.id;
       (match l with Some l when l <> d - c -> fail "%s: the timeout ends the hold %d cycles after c, want %d" x.id (d - c) l | _ -> ());
       if refetch <> is_refetch then fail "%s: hold end in a refetch cycle %b, want %b" x.id is_refetch refetch
     | Edge_wins l ->
       if not (edge_at d) then fail "%s: no peer edge in row %d" x.id d;
       if d - c <> l then fail "%s: the hold ends %d cycles after c, want %d (the timeout cycle)" x.id (d - c) l;
       if tout_after d <> Some 0 then fail "%s: TOUT after the edge-and-timeout cycle is not 0" x.id
     | Cleared -> if not cleared_by_op then fail "%s: the hold ends in row %d, not by a RESET or MODE OP of core %d" x.id d n);
    (c, d)

let check_case (x : case) (t : S.t) t0 =
  let tr = trace_of t t0 in
  match List.map (check_one x tr) x.checks with
  | [] -> fail "%s: no check" x.id
  | (c, d) :: _ -> List.iter (fun (what, f) -> if not (f tr ~c ~d) then fail "%s: corner \"%s\" not met (c = row %d, d = row %d)" x.id what c d) x.post

(* rows of the probe run with a tick of core 0 after T (for INIT-021: the peer edge in a cycle with a tick due) *)
let tick_offsets (x : case) =
  let b, t0 = lay x in
  let tr = trace_of (B.to_stim b) t0 in
  Array.to_list (Array.map (fun r -> match r.off with Some k when r.mons.(0).Model.tick && r.g0 "core0.TICKP" = Some 1 -> Some k | _ -> None) tr)
  |> List.filter_map (fun x -> x)

let g0_at (tr : trace) k nm = tr.(k).g0 nm
let g1_at (tr : trace) k nm = tr.(k).g1 nm

(* the cases; offsets: START (or STEP) at 0, refetch 1, the first word executes at 2 *)
let cases () =
  let i_h1 = init ~o:false ~p:1 0 and i_l1 = init ~o:false ~p:0 0 in
  let i_t = init ~o:true ~p:1 0 in
  let base =
    [ case "drive-noop" "INIT-001 (DRIVE: 8.11.3 first bullet); FLAG-006 (not written)" "DRIVE: INIT vp0, HIGH, TR (TR = 3) is a 1-cycle no-op, TOUT not written, I1 issues next; an edge on V0 has no effect"
        "8.11.3 L7686-7687" ~shadow:false ~setup:[ B.wreg 0 2 3 ] ~v:(at_or_after 5)
        [ i_t; ldi_x 1; park ] [ (i_t, true, Noop) ];
      case "edge-high" "INIT-001, INIT-002 (HIGH), INIT-003, INIT-008" "SHADOW: INIT vp0, HIGH (o = 0) retires in c, I1 held from c+1, V0 rises at T+9: the hold ends there (d), anchor h' = H - 3.0, I1 issues in d+1; TOUT untouched"
        "8.11.3 L7688-7735; 7.5.6" ~v:(at_or_after 9) [ i_h1; ldi_x 1; park ] [ (i_h1, false, Edge { refetch = false }) ]
        ~post:[ ("I1 issues in d+1", fun tr ~c:_ ~d -> tr.(d + 1).mons.(0).Model.issue && g0_at tr (d + 1) "core0.DOUT" = Some (ldi_x 1)) ];
      case "edge-low" "INIT-002 (LOW)" "SHADOW: V0 high from T, INIT vp0, LOW: V0 falls at T+9, the hold ends there"
        "8.11.3 L7712-7715" ~v:(fun k -> if k < 9 then 1 else 0) [ i_l1; ldi_x 1; park ] [ (i_l1, false, Edge { refetch = false }) ];
      case "edge-in-c-missed" "INIT-002 (edge already visible in c is missed)" "V0 rises in c (T+2): the hold logic runs from c+1 and misses it; V0 falls at T+8 (not p), rises at T+12: the hold ends at T+12"
        "8.11.3 L7712-7715" ~v:(fun k -> if k >= 12 then 1 else if k >= 2 && k < 8 then 1 else 0) [ i_h1; ldi_x 1; park ] [ (i_h1, false, Edge { refetch = false }) ]
        ~post:[ ("the hold ends at T+12", fun tr ~c:_ ~d -> tr.(d).off = Some 12) ];
      case "other-vpins" "INIT-002 (each vpin; another vpin's edge does not end the hold)" "VPIN_IN: vpin1 <- input 1, vpin3 <- input 2; INIT vp3, HIGH: input 0 rises at T+6, input 1 at T+8 (other vpins), input 2 at T+11 (vpin 3): the hold ends at T+11"
        "8.11.3 L7712-7715; 2.15.3 (VPIN_IN 0x11)" ~cfg:[ (0x11, 0x2010) ]
        ~v:(fun k -> (if k >= 6 then 1 else 0) lor (if k >= 8 then 2 else 0) lor (if k >= 11 then 4 else 0))
        [ init ~o:false ~p:1 3; ldi_x 1; park ] [ (init ~o:false ~p:1 3, false, Edge { refetch = false }) ]
        ~post:[ ("the hold ends at T+11", fun tr ~c:_ ~d -> tr.(d).off = Some 11) ];
      case "timeout-clock" "INIT-004, FLAG-006 (TOUT <- 1)" "INIT vp0, HIGH, TR with TR = 5, k_T = 0: T loaded at c+1, the timeout expires in c + 5, TOUT <- 1, no anchor"
        "8.11.3 L7689-7693, L7716-7727, L7737" ~setup:[ B.wreg 0 2 5 ] [ i_t; ldi_x 1; park ] [ (i_t, true, Timeout { len = Some 5; refetch = false }) ];
      case "timeout-kt2" "INIT-004 (k_T = 2)" "T_CFG k_T = 2, TR = 3: the timeout expires in c + 3 * 4" "8.11.3 L7721-7725; 7.8.3"
        ~cfg:[ (0x01, 0x0002) ] ~setup:[ B.wreg 0 2 3 ] [ i_t; ldi_x 1; park ] [ (i_t, true, Timeout { len = Some 12; refetch = false }) ];
      case "timeout-tick" "INIT-005" "T_CFG T_SRC = 1 (tick units), TR = 2, NCO_PER = 10.0: the timeout expires in x + 1, x the cycle of the 2nd delivered tick from c+1"
        "8.11.3 L7725-7727; 7.8.1" ~cfg:[ (0x01, 0x0010) ] ~setup:[ B.wreg 0 2 2 ] ~rows:50 [ i_t; ldi_x 1; park ] [ (i_t, true, Timeout { len = None; refetch = false }) ];
      case "tr0" "INIT-006" "TR = 0: TR0 = 1, a 1-cycle timeout, the hold ends in c+1, T untouched, TOUT <- 1" "8.11.3 L7689-7693, L7718-7720"
        ~setup:[ B.wreg 0 2 0 ] [ i_t; ldi_x 1; park ] [ (i_t, true, Timeout { len = Some 1; refetch = false }) ]
        ~post:[ ("T untouched", fun tr ~c ~d -> g0_at tr c "core0.T" = g1_at tr d "core0.T") ];
      case "edge-and-timeout" "INIT-007, FLAG-006 (TOUT <- 0)" "TR = 4, k_T = 0: V0 rises in c + 4, the timeout cycle: the edge wins (anchor, TOUT <- 0)" "8.11.3 L7728"
        ~setup:[ B.wreg 0 2 4 ] ~v:(at_or_after 6) [ i_t; ldi_x 1; park ] [ (i_t, true, Edge_wins 4) ];
      case "tout-both" "FLAG-006 (TOUT <- 1 and TOUT <- 0 on one core)" "INIT vp0, HIGH, TR (TR = 3) times out (TOUT <- 1); its I1 is INIT vp1, HIGH, TR, which ends on the edge of V0 at T+8 (TOUT <- 0)"
        "8.11.3 L7736-7737" ~setup:[ B.wreg 0 2 3 ] ~v:(at_or_after 8)
        [ i_t; init ~o:true ~p:1 1; ldi_x 1; park ] [ (i_t, true, Timeout { len = Some 3; refetch = false }); (init ~o:true ~p:1 1, true, Edge { refetch = false }) ];
      case "anchor-h4" "INIT-008 (H = 4.0: h' = 1.0)" "H = 0x000400: h' = max(H - 0x300, 0x100) = 0x100" "8.11.3 L7730-7735; 7.5.6"
        ~cfg:[ (0x04, 0x0400) ] ~v:(at_or_after 9) [ i_h1; ldi_x 1; park ] [ (i_h1, false, Edge { refetch = false }) ]
        ~post:[ ("ACC(d+1) = P - 0x100", fun tr ~c:_ ~d -> g1_at tr d "core0.ACC" = Some (0xA00 - 0x100)) ];
      case "anchor-h-gt-p" "INIT-008 (H > P: ACC negative)" "NCO_PER = 8.0, H = 16.0: h' = 13.0, ACC(d+1) = 8.0 - 13.0 < 0" "8.11.3 L7730-7735; 7.3.1"
        ~cfg:[ (0x02, 0x0800); (0x04, 0x1000) ] ~v:(at_or_after 9) [ i_h1; ldi_x 1; park ] [ (i_h1, false, Edge { refetch = false }) ]
        ~post:[ ("ACC(d+1) = 0x800 - 0xD00", fun tr ~c:_ ~d -> g1_at tr d "core0.ACC" = Some (0x800 - 0xD00)) ];
      case "anchor-h-clamp" "INIT-009 (3.0 <= H < 4.0: h' clamped to 1.0; the model reports a firmware error)" "H = 0x000380: h' = max(0x080, 0x100) = 0x100"
        "8.11.3 L7730-7735; 7.5.6" ~cfg:[ (0x04, 0x0380) ] ~v:(at_or_after 9) [ i_h1; ldi_x 1; park ] [ (i_h1, false, Edge { refetch = false }) ]
        ~post:[ ("ACC(d+1) = P - 0x100", fun tr ~c:_ ~d -> g1_at tr d "core0.ACC" = Some (0xA00 - 0x100)) ];
      case "illegal-i1" "INIT-011" "I1 is the illegal word 0xFFFF: it traps in d+1, not during the hold" "8.11.3 L7729-7731; 4.21 L3615"
        ~v:(at_or_after 9) [ i_h1; illegal; park ] [ (i_h1, false, Edge { refetch = false }) ]
        ~post:[ ("trap in d+1 only", fun tr ~c ~d -> tr.(d + 1).mons.(0).Model.trap && List.for_all (fun k -> not tr.(k).mons.(0).Model.trap) (List.init (d - c) (fun i -> c + 1 + i))) ];
      case "wait-i1" "INIT-012" "I1 is DELAY (WAIT !ALWAYS, TR; TR = 3): its T bookkeeping starts in d+1" "8.11.3 L7729-7731; 3.5.3"
        ~setup:[ B.wreg 0 2 3 ] ~v:(at_or_after 9) [ i_h1; delay; ldi_x 1; park ] [ (i_h1, false, Edge { refetch = false }) ]
        ~post:[ ("DELAY issues in d+1", fun tr ~c:_ ~d -> tr.(d + 1).mons.(0).Model.issue && g0_at tr (d + 1) "core0.DOUT" = Some delay) ];
      case "stop-in-hold" "INIT-013, INIT-030" "TR = 6, k_T = 0: STOP at T+4 (a hold cycle), V0 rises at T+7 while HALTED (ignored) and falls at T+9, START at T+10: T frozen while halted, the refetch cycle counts, the timeout expires 6 running cycles after c"
        "8.11.3 L7722-7724, L7738-7742; 3.14.6" ~setup:[ B.wreg 0 2 6 ] ~ops:[ (0, start 0); (4, stop 0); (10, start 0) ] ~v:(fun k -> if k >= 7 && k < 9 then 1 else 0)
        [ i_t; ldi_x 1; park ] [ (i_t, true, Timeout { len = Some 12; refetch = false }) ];
      case "edge-in-refetch" "INIT-033, INIT-013" "STOP at T+5 during the hold, START at T+9, V0 rises at T+10 (the refetch cycle): the hold ends in the refetch cycle, I1 issues in the next"
        "8.11.3 L7697-7700, L7738-7742" ~ops:[ (0, start 0); (5, stop 0); (9, start 0) ] ~v:(at_or_after 10) [ i_h1; ldi_x 1; park ]
        [ (i_h1, false, Edge { refetch = true }) ]
        ~post:[ ("I1 issues in d+1", fun tr ~c:_ ~d -> tr.(d + 1).mons.(0).Model.issue && g0_at tr (d + 1) "core0.DOUT" = Some (ldi_x 1)) ];
      case "edge-in-stop-cycle" "INIT-013 (hold end in a halting cycle)" "TR = 8: V0 rises at T+7 with a STOP OP in the same cycle: INIT's end-of-hold effects take place (INIT_HOLD cleared, TOUT <- 0, anchor), I1 is abandoned; after START it is refetched with INIT_HOLD = 0 and issues"
        "8.11.3 L7743-7748" ~setup:[ B.wreg 0 2 8 ] ~ops:[ (0, start 0); (7, stop 0); (11, start 0) ] ~v:(at_or_after 7) [ i_t; ldi_x 1; park ]
        [ (i_t, true, Edge { refetch = false }) ]
        ~post:[ ("I1 issues after the refetch", fun tr ~c:_ ~d -> Array.exists (fun r -> r.off = Some 13 && r.mons.(0).Model.issue && r.g0 "core0.DOUT" = Some (ldi_x 1)) tr) ];
      case "tr0-stop-in-c" "INIT-032" "TR = 0 with a STOP in c: core0 is HALTED from c+1, the 1-cycle timeout expires in the refetch cycle after START"
        "8.11.3 L7718-7720" ~setup:[ B.wreg 0 2 0 ] ~ops:[ (0, start 0); (2, stop 0); (6, start 0) ] [ i_t; ldi_x 1; park ]
        [ (i_t, true, Timeout { len = None; refetch = true }) ];
      case "step-tr0" "INIT-014" "STEP of INIT (TR = 0): halts after INIT; the next STEP: the 1-cycle timeout ends the hold in its refetch cycle, I1 issues and the step halts"
        "8.11.3 L7718-7720; 3.14.3" ~setup:[ B.wreg 0 2 0 ] ~ops:[ (0, stepop 0); (6, stepop 0) ] [ i_t; ldi_x 1; park ]
        [ (i_t, true, Timeout { len = None; refetch = true }) ]
        ~post:[ ("I1 retires in d+1 and the core halts", fun tr ~c:_ ~d -> tr.(d + 1).mons.(0).Model.retire && g1_at tr (d + 1) "core0.RUN" = Some 0) ];
      case "reset-in-hold" "INIT-015 (per-core reset)" "per-core RESET OP of core0 during the hold: INIT_HOLD and the operands cleared" "8.11.3 L7694-7697, L7741"
        ~ops:[ (0, start 0); (6, creset 0) ] [ i_h1; ldi_x 1; park ] [ (i_h1, false, Cleared) ]
        ~post:[ ("operands cleared", fun tr ~c:_ ~d -> List.for_all (fun nm -> g1_at tr d nm = Some 0) [ "core0.INIT_HOLD.P"; "core0.INIT_HOLD.O"; "core0.INIT_HOLD.V" ]) ];
      case "mode-in-hold" "INIT-015 (MODE switch)" "TR = 9: STOP during the hold, switch-MODE OP to DRIVE while HALTED: INIT_HOLD and the operands cleared; START: I1 refetched and issues (DRIVE)"
        "8.11.3 L7694-7697, L7741; 8.2.2" ~setup:[ B.wreg 0 2 9 ] ~ops:[ (0, start 0); (5, stop 0); (7, to_drive 0); (9, start 0) ] [ i_t; ldi_x 1; park ]
        [ (i_t, true, Cleared) ]
        ~post:[ ("operands cleared", fun tr ~c:_ ~d -> List.for_all (fun nm -> g1_at tr d nm = Some 0) [ "core0.INIT_HOLD.P"; "core0.INIT_HOLD.O"; "core0.INIT_HOLD.TR0"; "core0.MODE" ]) ];
      case "core1-shadow" "INIT-001 (a core without INIT: 8.11.3 first bullet)" "core 1 in SHADOW (switch-MODE OP while halted) runs INIT vp0, HIGH, TR (TR = 3): a 1-cycle no-op on a core without shadow hardware"
        "8.11.3 L7686-7687; 8.2.1" ~core:1 ~setup:[ B.wreg 1 2 3 ] ~ops:[ (0, start 1) ] ~v:(at_or_after 5) [ i_t; ldi_x 1; park ] [ (i_t, true, Noop) ];
      case "host-tr-in-hold" "8.11.3 (a host TR write during the hold does not change TR0)" "TR = 6: a host write TR := 0 at T+4 during the hold: TR0 stays 0, the timeout still expires in c + 6"
        "8.11.3 L7694-7697" ~setup:[ B.wreg 0 2 6 ] ~ops:[ (0, start 0); (4, B.wreg 0 2 0) ] [ i_t; ldi_x 1; park ] [ (i_t, true, Timeout { len = Some 6; refetch = false }) ]
        ~post:[ ("TR0 kept 0 after the host write", fun tr ~c ~d -> List.for_all (fun k -> g1_at tr k "core0.INIT_HOLD.TR0" = Some 0) (List.init (d - c) (fun i -> c + i))) ];
      case "host-tcfg-in-hold" "INIT-031" "TR = 4, k_T = 1: a host T_CFG write (k_T = 1) at T+5 during the hold clears the prescaler (isa 7.8.3)"
        "8.11.3 L7724-7725; 7.8.3" ~cfg:[ (0x01, 0x0001) ] ~setup:[ B.wreg 0 2 4 ] ~ops:[ (0, start 0); (5, B.wcfg 0 0x01 0x0001) ] [ i_t; ldi_x 1; park ]
        [ (i_t, true, Timeout { len = None; refetch = false }) ];
      case "anchor-restart" "INIT-022" "the peer edge at T+9 with a host NCO_PER write in the same cycle: the restart wins (ACC 0)" "8.11.3 L7730; 7.3.1; 7.6"
        ~ops:[ (0, start 0); (9, B.wcfg 0 0x02 0x0A00) ] ~v:(at_or_after 9) [ i_h1; ldi_x 1; park ] [ (i_h1, false, Edge { refetch = false }) ]
        ~post:[ ("ACC(d+1) = 0 (restart)", fun tr ~c:_ ~d -> g1_at tr d "core0.ACC" = Some 0) ] ]
  in
  (* INIT-021: the peer edge in a cycle with TICKP = 1 and a tick due; the offset comes from a probe run without the
     edge (the NCO does not read V here, so its ticks are the same up to the edge) *)
  let tickp_case k =
    case "anchor-tickp" "INIT-021" (sp "TICKP = 1 (an earlier tick, no consumer) and a tick due at T+%d: the peer edge there clears TICKP and suppresses the tick" k)
      "8.11.3 L7730-7732; 7.3.1; 7.5.1" ~rows:60 ~v:(at_or_after k) [ i_h1; ldi_x 1; park ] [ (i_h1, false, Edge { refetch = false }) ]
      ~post:
        [ ("TICKP = 1 before d, 0 after, no tick in d",
           fun tr ~c:_ ~d -> g0_at tr d "core0.TICKP" = Some 1 && g1_at tr d "core0.TICKP" = Some 0 && not tr.(d).mons.(0).Model.tick) ]
  in
  let probe = tickp_case 1000 in
  let k = match List.filter (fun k -> k >= 6) (tick_offsets probe) with k :: _ -> k | [] -> fail "anchor-tickp: no tick with TICKP = 1 in the probe run" in
  base @ [ tickp_case k ]

(* ------------------------------------------------------------------ gen *)

let cmd_gen dir =
  (try Sys.mkdir dir 0o755 with Sys_error _ -> ());
  let buf = Buffer.create 4096 in
  Buffer.add_string buf
    "# INIT V2 directed run set, written by test/lockstep/e/initset.exe gen (docs/plans/w4-d-v2/README.md 8.14).\n\
     # Columns: set name cores kind seed rows md5 min_retire bins. md5 = OCaml Digest of the .stim file.\n";
  let cs = cases () in
  List.iter
    (fun (x : case) ->
       let b, t0 = lay x in
       let t = B.to_stim b in
       check_case x t t0;
       let name = "i1-" ^ x.id in
       let f = Filename.concat dir (name ^ ".stim") in
       S.write f t;
       let md5 = Digest.to_hex (Digest.file f) in
       let rows = Array.length t.S.rows in
       let bins = String.map (fun ch -> if ch = ' ' then '_' else ch) x.bins in
       Buffer.add_string buf (sp "init1 %s 1 dir - %d %s 0 %s\n" name rows md5 bins))
    cs;
  Out_channel.with_open_bin (Filename.concat dir "sets.txt") (fun oc -> Out_channel.output_string oc (Buffer.contents buf));
  print_endline (sp "IGEN OK %d stimuli" (List.length cs))

(* ------------------------------------------------------------------ bad: the corner checks' own red test *)

(* every planted case is a real case of the set with a wrong expectation (or a corner that does not hold); the check
   of each must fail on the model's run, else the checks could pass anything *)
let planted () =
  let cs = cases () in
  let get id = match List.find_opt (fun (x : case) -> x.id = id) cs with Some x -> x | None -> fail "planted: no case %s" id in
  let with_checks id f = let x = get id in { x with checks = List.map f x.checks } in
  [ ("edge-high/want-timeout", with_checks "edge-high" (fun (w, o, _) -> (w, o, Timeout { len = None; refetch = false })));
    ("edge-high/want-refetch", with_checks "edge-high" (fun (w, o, _) -> (w, o, Edge { refetch = true })));
    ("edge-high/want-noop", with_checks "edge-high" (fun (w, o, _) -> (w, o, Noop)));
    ("drive-noop/want-edge", with_checks "drive-noop" (fun (w, o, _) -> (w, o, Edge { refetch = false })));
    ("core1-shadow/want-timeout", with_checks "core1-shadow" (fun (w, o, _) -> (w, o, Timeout { len = None; refetch = false })));
    ("timeout-clock/len-4", with_checks "timeout-clock" (fun (w, o, _) -> (w, o, Timeout { len = Some 4; refetch = false })));
    ("timeout-clock/want-edge", with_checks "timeout-clock" (fun (w, o, _) -> (w, o, Edge { refetch = false })));
    ("timeout-kt2/len-3", with_checks "timeout-kt2" (fun (w, o, _) -> (w, o, Timeout { len = Some 3; refetch = false })));
    ("stop-in-hold/len-6", with_checks "stop-in-hold" (fun (w, o, _) -> (w, o, Timeout { len = Some 6; refetch = false })));
    ("edge-and-timeout/want-timeout", with_checks "edge-and-timeout" (fun (w, o, _) -> (w, o, Timeout { len = Some 4; refetch = false })));
    ("edge-and-timeout/len-3", with_checks "edge-and-timeout" (fun (w, o, _) -> (w, o, Edge_wins 3)));
    ("edge-in-refetch/want-not-refetch", with_checks "edge-in-refetch" (fun (w, o, _) -> (w, o, Edge { refetch = false })));
    ("reset-in-hold/want-edge", with_checks "reset-in-hold" (fun (w, o, _) -> (w, o, Edge { refetch = false })));
    ("edge-high/want-cleared", with_checks "edge-high" (fun (w, o, _) -> (w, o, Cleared)));
    ("anchor-h4/acc-off-by-256", { (get "anchor-h4") with post = [ ("ACC(d+1) = P - 0x200", fun tr ~c:_ ~d -> g1_at tr d "core0.ACC" = Some (0xA00 - 0x200)) ] });
    ("edge-in-c-missed/ends-at-2", { (get "edge-in-c-missed") with post = [ ("the hold ends at T+3", fun tr ~c:_ ~d -> tr.(d).off = Some 3) ] });
    ("other-vpins/vpin1-edge", { (get "other-vpins") with post = [ ("the hold ends at T+8", fun tr ~c:_ ~d -> tr.(d).off = Some 8) ] }) ]

let cmd_bad () =
  let ps = planted () in
  let bad = ref 0 in
  List.iter
    (fun (nm, (x : case)) ->
       let b, t0 = lay x in
       match check_case x (B.to_stim b) t0 with
       | () -> incr bad; print_endline (sp "IBAD %s WRONG: the check passed" nm)
       | exception Failure m -> print_endline (sp "IBAD %s FAILS-AS-WANTED: %s" nm m))
    ps;
  if !bad = 0 then print_endline (sp "IBAD OK %d planted cases fail" (List.length ps))
  else begin print_endline (sp "IBAD WRONG %d of %d planted cases pass" !bad (List.length ps)); exit 1 end

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (try cmd_gen dir with e -> print_endline ("IGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad" ] -> (try cmd_bad () with e -> print_endline ("IBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | _ -> print_endline "usage: initset.exe gen OUTDIR | bad"; exit 2
