(* Batch b03-run: 46 of the 47 SIM bins of area RUN (W4-N role 己, 2026-11-21; contract tools/coverage/pred/README.md
   P.3-P.5). RUN-032 uses the view's dout_preset (README H.2, added after the review, N-1, ruling 38). No predicate
   (NEEDS-SIGNAL, docs/plans/w4-n-pred1/STATUS.txt): RUN-038 (two runs compared by
   a script; a predicate sees one run). RUN-026 declares its three cases; its SHADOW case needs a signal too (the
   reset discards the report, so outputs.events never shows it). Run states: before RUN 0 HALTED, 1 FETCH, 2 RUN.
   W6-D2 (2026-12-02, plan 定3 lifted): the SHADOW case of RUN-026 is judged from the exported per-pin shadow state
   (run026x), and RUN-040 is reachable (run040); stimuli s1-core-reset and u3-run040 of B19_shd. *)
open Modelrun_model
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv

let any f = List.exists f cores
let hit b = if b then P.one else []
let all_b n k v = List.for_all (fun i -> cb v i n = Some k) cores
let all_a n k v = List.for_all (fun i -> ca v i n = Some k) cores
let step_b v i = cb v i "STEP" = Some 1
let scrub_b v = bv v "SCRUB.ACTIVE" = Some 1

(* RUN-001: the first row after a reset block *)
let run001 () =
  let prev = ref false in
  fun (v : P.view) -> let r = (not v.P.rst) && !prev in prev := v.P.rst; hit r

(* RUN-002: the end of a scrub (its last cycle) that follows a chip reset before which nonzero program words had been
   written into all three macros (accepted WPROG of a nonzero word to every core; U-R002 reading B, ruling 38) *)
let run002 () =
  let pre = Array.make 3 false and armed = ref false in
  fun (v : P.view) ->
    if v.P.rst then begin armed := !armed || Array.for_all Fun.id pre; Array.fill pre 0 3 false; [] end
    else begin
      (match wprog_ok v with Some (i, _, w) when w <> 0 -> pre.(i) <- true | _ -> ());
      if !armed && scrub_b v && av v "SCRUB.ACTIVE" = Some 0 then (armed := false; P.one) else []
    end

(* RUN-003 (U-R003 reading B, ruling 38): within one scrub, rows with V <> 0 under both LISTEN input levels (V bit 4) *)
let run003 () =
  let s0 = ref false and s1 = ref false in
  fun (v : P.view) ->
    if v.P.rst then (s0 := false; s1 := false; [])
    else if live v && scrub_b v && v.P.v <> 0 then begin
      if bit v.P.v 4 then s1 := true else s0 := true;
      hit (!s0 && !s1)
    end
    else []

(* RUN-006: the first reset row after a row in which some core was not HALTED *)
let run006 () =
  let running = ref false and prev_rst = ref true in
  fun (v : P.view) ->
    let r = v.P.rst && (not !prev_rst) && !running in
    if not v.P.rst then running := any (fun i -> (match run_b v i with Some k -> k <> 0 | None -> false) || (match ca v i "RUN" with Some k -> k <> 0 | None -> false));
    prev_rst := v.P.rst;
    hit r

(* RUN-041: a reset row whose previous row was a scrub cycle R+k-1: the reset is at R+k *)
let run041 () =
  let last = ref None in
  fun (v : P.view) ->
    if v.P.rst then begin
      let r = match !last with Some k when List.mem k [ 1; 128; 255 ] -> [ P.dec k ] | _ -> [] in
      last := None;
      r
    end
    else begin
      (last := match bv v "CYCLE" with Some c when scrub_b v -> Some (c + 1) | _ -> None);
      []
    end

(* RUN-049: the reset row that follows a host-error window (rows with outputs.valid = false) *)
let run049 () =
  let herr = ref false in
  fun (v : P.view) ->
    if v.P.rst then (let r = !herr in herr := false; hit r)
    else begin if not v.P.outputs.Model.valid then herr := true; [] end

(* RUN-008 *)
let run008 () v =
  uniq
    (List.concat_map
       (fun i ->
          match ctrl v with
          | Some (u, s) when u = i && (s = 1 || s = 3) ->
            let o = if s = 1 then "START" else "STEP" in
            (match run_b v i with
             | Some 1 -> [ o ^ ".FETCH" ]
             | Some 2 -> [ o ^ (if step_b v i then ".STEP" else ".RUN") ]
             | _ -> [])
          | _ -> [])
       cores)

(* RUN-010 (U-R010 reading B, ruling 38): STOP in a cycle in which a 1-cycle instruction retires, the PC after being
   its successor of each kind: plain (n1), taken jump (Pv.taken), n2 skip (a met timeout WAIT); hit once all three
   kinds have been seen in the run. After the second review (docs/plans/w4-n-pred1-review2/review.md 2.3): the jump
   kind needs a target (D[7:0]) other than n1 and the PC after equal to it; a taken jump to n1 is no kind.
   [next_row] (plant): the retire looked for in the row after the STOP *)
let run010 ~next_row () =
  let prev = Array.make 3 false and seen = Hashtbl.create 3 in
  fun v ->
    let ks =
      List.filter_map
        (fun i ->
           if (if next_row then prev.(i) else stop_op v i) && issue v i && retire v i then
             match cb v i "DOUT" with
             | Some w when taken v i w -> (
                 match ca v i "PC", n1 v i with
                 | Some pa, Some b1 when pa = w land 0xFF && w land 0xFF <> b1 -> Some "jump"
                 | _ -> None)
             | Some _ -> (
                 match ca v i "PC", n1 v i, n2 v i with
                 | Some pa, Some b1, Some b2 when pa = b2 && b2 <> b1 -> Some "n2"
                 | Some pa, Some b1, _ when pa = b1 -> Some "plain"
                 | _ -> None)
             | None -> None
           else None)
        cores
    in
    List.iter (fun k -> Hashtbl.replace seen k ()) ks;
    List.iter (fun i -> prev.(i) <- stop_op v i) cores;
    hit (ks <> [] && List.for_all (Hashtbl.mem seen) [ "plain"; "jump"; "n2" ])

(* RUN-021: a trap (not under a per-core RESET, X1) at the pc and word of the core's previous trap, as the first
   execute cycle after a refetch (D-R021, ruling 38: the resume re-fetches the illegal word) *)
let run021 () =
  let last = Array.make 3 None in
  let test, update = first_after_refetch () in
  fun v ->
    if v.P.rst then (Array.fill last 0 3 None; update v; [])
    else begin
      let r =
        List.fold_left
          (fun acc i ->
             if trap_x v i then begin
               let cur = match cb v i "PC", word v i with Some p, Some w -> Some (p, w) | _ -> None in
               let r = test i && cur <> None && cur = last.(i) in
               last.(i) <- cur;
               acc || r
             end
             else acc)
          false cores
      in
      update v;
      hit r
    end

let run022 () v =
  uniq
    (List.concat_map
       (fun i ->
          if not (trap v i) then []
          else
            match word v i with
            | Some 0xC700 -> [ "EVTW0" ]
            | Some w when w lsr 8 = 0xC4 && (not (bit w 7)) && (not (bit w 4)) && w land 0xF <> 0 ->
              hit (autopull v i && cb v i "OSR_CNT" = Some 0 && cb v i "TXF.COUNT" = Some 0 && not (nostall v i)) |> List.map (fun _ -> "OUTB")
            | Some w when w lsr 8 = 0xC6 && (not (bit w 7)) && (not (bit w 4)) && w land 0xF <> 0 ->
              hit (cb v i "TXF.COUNT" = Some 0 && not (nostall v i)) |> List.map (fun _ -> "PULL")
            | _ -> [])
       cores)

(* RUN-023: the run state of a core in the row of its per-core RESET; HALTED only for a core with a DOUT value (X5,
   ruling 38: a never-started core shows nothing kept) *)
let run023 () v =
  uniq
    (List.concat_map
       (fun i ->
          if not (reset_op v i) then []
          else
            match run_b v i with
            | Some 0 -> if cb v i "DOUT" <> None then [ "HALTED" ] else []
            | Some 1 -> [ "FETCH" ]
            | Some 2 -> [ (if step_b v i then "STEP" else "RUN") ]
            | _ -> [])
       cores)

(* RUN-024: the class of a word retiring under a per-core RESET; FIFO only with a FIFO effect to discard (D-R024,
   ruling 38: a PULL with a word in the TX FIFO, a PUSH with room in the RX FIFO) *)
let run024 () v =
  uniq
    (List.concat_map
       (fun i ->
          if reset_op v i && retire v i then
            match word v i with
            | Some w -> (
                match row_of w with
                | Some (7 | 8 | 9 | 26) -> [ "REG" ]
                | Some 28 -> [ "CFGW" ]
                | Some 17 ->
                  let n k = match cb v i k with Some x -> x | None -> -1 in
                  if (not (bit w 7)) && n "TXF.COUNT" > 0 then [ "FIFO" ]
                  else if bit w 7 && n "RXF.COUNT" >= 0 && n "RXF.COUNT" < depth v then [ "FIFO" ]
                  else []
                | _ -> [])
            | None -> []
          else [])
       cores)

let run026 () v =
  uniq
    (List.concat_map
       (fun i ->
          if not (reset_op v i) then []
          else if trap v i then [ "TRAP" ]
          else
            match word v i with
            | Some w when retire v i && is_assert w && cval v i w = Some false -> [ "ASSERT" ]
            | _ -> [])
       cores)

(* W6-D2 (2026-12-02; plan 定3 lifted, ruling W6-25): the SHADOW case of RUN-026. The reset discards the report, so
   outputs.events cannot show it; the exported per-pin state (core0.SHD.<p>.K|Y|A, isa 8.6.1) shows that one was due:
   a CHECK pin whose EDGE or LEVEL would report in h (isa 8.6.3 step 1: EDGE with A >= W1 and no change, or with a
   change and A <= W1 that is not to Y or comes before W0; LEVEL with A >= W1 and s <> Y). In h: no event of core0, and
   with no event of another core the latch and DIVCNT unchanged (isa 3.14.7 L2410, 8.6.5 L7430-L7436) *)
module D2 = B19_shd
let shd_due v p =
  match D2.kb v p, D2.ab v p, D2.e_of v, D2.l_of v with
  | Some k, Some a, Some e, Some l ->
    let c = D2.chg v p and to_y = D2.s_of v p = D2.yb v p in
    (k = D2.k_edge && ((a >= D2.w1 l && not c) || (c && a <= D2.w1 l && ((not to_y) || a < D2.w0 e)))) || (k = D2.k_level && a >= D2.w1 l && not to_y)
  | _ -> false
let run026_shd v =
  D2.real && live v && reset_op v 0 && D2.shadow v
  && List.exists (fun p -> D2.check v p && shd_due v p) D2.pins
  && List.for_all (fun (e : Model.latch) -> e.Model.lcore <> 0) (events v)
  && (events v <> [] || (D2.unchanged_latch v && bv v "DIVCNT" <> None && bv v "DIVCNT" = av v "DIVCNT"))
let run026x () = let f = run026 () in fun v -> uniq (f v @ (if run026_shd v then [ "SHADOW" ] else []))

(* RUN-040 (W6-D2: reachable now, U3): the outcome added: core0 HALTED and STEP 0 after, PC unchanged (the stalled
   instruction abandoned, isa 8.9.6 L7571-L7584, 3.14) *)
let run040 () v =
  hit
    (live v && step_b v 0 && stall v 0 && halt_on_div v 0 && av v "LATCH.CORE" = Some 0 && av v "LATCH.CYCLE" = bv v "CYCLE"
     && (av v "LATCH.KIND" = Some 1 || av v "LATCH.KIND" = Some 2)
     && ca v 0 "RUN" = Some 0 && ca v 0 "STEP" = Some 0 && cb v 0 "PC" <> None && ca v 0 "PC" = cb v 0 "PC")

(* RUN-028 (D-R028, ruling 38): one case per frozen structure of the bin: a HALTED core (before and after) that has
   run (RAN 1), its pins driven (OUT or OE nonzero), and the structure busy (nonzero) and unchanged by the step.
   (label, busy fields, frozen fields) *)
let run028_structs =
  [ ("PC", [ "PC" ], [ "PC" ]); ("X", [ "X" ], [ "X" ]); ("Y", [ "Y" ], [ "Y" ]); ("ISR", [ "ISR_CNT" ], [ "ISR"; "ISR_CNT" ]);
    ("OSR", [ "OSR_CNT" ], [ "OSR"; "OSR_CNT" ]); ("T", [ "T" ], [ "T"; "PS" ]); ("TICKP", [ "TICKP" ], [ "TICKP"; "ACC" ]);
    ("ENGINE", [ "TX_PH"; "RX_PH" ], [ "TX_PH"; "RX_PH"; "SLOT_CNT"; "RX_BITS" ]);
    ("TXHOLD", [ "TXHOLD.VALID" ], [ "TXHOLD.VALID"; "TXHOLD.VALUE" ]);
    ("REQ", [ "REQ.CRC_INIT"; "REQ.BE_RESET"; "REQ.PKT_TX_START"; "REQ.PKT_TX_END"; "REQ.OUTCRC" ],
     [ "REQ.CRC_INIT"; "REQ.BE_RESET"; "REQ.PKT_TX_START"; "REQ.PKT_TX_END"; "REQ.OUTCRC" ]) ]

let run028 () v =
  if not (live v) then []
  else
    uniq
      (List.concat_map
         (fun i ->
            if
              halted_b v i && halted_a v i && cb v i "RAN" = Some 1
              && match cb v i "OUT", cb v i "OE" with Some o, Some e -> o lor e <> 0 | _ -> false
            then
              List.filter_map
                (fun (l, busy, frozen) ->
                   if
                     List.exists (fun n -> match cb v i n with Some k -> k <> 0 | None -> false) busy
                     && List.for_all (fun n -> cb v i n <> None && cb v i n = ca v i n) frozen
                   then Some l
                   else None)
                run028_structs
            else [])
         cores)

(* RUN-030 (X5 and the resume part, ruling 38): a WPROG to a HALTED core at its PC, with DOUT a value different from
   the word and unchanged by the write, is pending; the next refetch of that core at that PC loads the word *)
let run030 () =
  let pend = Array.make 3 None in
  fun v ->
    if v.P.rst then (Array.fill pend 0 3 None; [])
    else begin
      let r =
        any (fun i ->
            match pend.(i) with
            | Some (p, w) when refetch v i -> cb v i "PC" = Some p && ca v i "DOUT" = Some w
            | _ -> false)
      in
      List.iter (fun i -> if refetch v i || reset_op v i then pend.(i) <- None) cores;
      (match wprog_ok v with
       | Some (i, pc, w) when cb v i "PC" = Some pc -> (
           match cb v i "DOUT" with Some d when d <> w && ca v i "DOUT" = Some d -> pend.(i) <- Some (pc, w) | _ -> ())
       | _ -> ());
      hit r
    end

(* RUN-031 (U-R031 reading B, ruling 38): host WREG PC with data above 0xFF to a HALTED core, then the refetch of
   the next START at PC = data mod 256 (a STEP first ends it) *)
let run031 () =
  let pend = Array.make 3 None and started = Array.make 3 false in
  fun v ->
    if v.P.rst then (Array.fill pend 0 3 None; Array.fill started 0 3 false; [])
    else begin
      let r = any (fun i -> match pend.(i) with Some p when started.(i) && refetch v i -> cb v i "PC" = Some p | _ -> false) in
      List.iter (fun i -> if refetch v i || reset_op v i then (pend.(i) <- None; started.(i) <- false)) cores;
      (match wreg v with
       | Some (i, 3, d) when i <= 2 && halted_b v i && d > 0xFF -> pend.(i) <- Some (d land 0xFF); started.(i) <- false
       | _ -> ());
      List.iter (fun i -> if start_ok v i then started.(i) <- true; if step_ok v i then pend.(i) <- None) cores;
      hit r
    end

(* RUN-032 (N-1, ruling 38: the view's dout_preset): one case per DOUT preset of the how-reached column (X6: the
   stricter list); the first row of a core with a DOUT value since power-up (the cycle after its first refetch, from
   which DOUT is compared) in a run whose stimulus presets DOUT to that value. A second chip reset ends power-up *)
let run032_presets = [ 0xFFFF; 0xC701; 0x0500 ]

let run032 () =
  let pu = ref true and seen_live = ref false and was_x = Array.make 3 false and fin = Array.make 3 false in
  fun (v : P.view) ->
    if v.P.rst then (if !seen_live then pu := false; [])
    else if not (live v) then []
    else begin
      seen_live := true;
      match v.P.dout_preset with
      | Some d when !pu && List.mem d run032_presets ->
        uniq
          (List.concat_map
             (fun i ->
                if fin.(i) then []
                else if cb v i "DOUT" = None then (was_x.(i) <- true; [])
                else if was_x.(i) then (fin.(i) <- true; [ P.hex ~width:4 d ])
                else [])
             cores)
      | _ -> []
    end

(* RUN-033 (U-R033 reading B, ruling 38): consecutive host OPs addressed to different cores, every core in RUN in
   both rows *)
let run033 () =
  let prev = ref None in
  fun v ->
    let cur =
      if live v && all_b "RUN" 2 v then
        match op v with Some o when typ o <> 5 && typ o <> 7 && unit_ o <= 2 -> Some (unit_ o) | _ -> None
      else None
    in
    let r = match !prev, cur with Some a, Some b -> a <> b | _ -> false in
    prev := cur;
    hit r

(* RUN-034 (D-R034, ruling 38): the three statements, each seen in the run: (a) a rejected START/STEP OP (OP_REJ) to a
   HALTED core with RAN 0 that leaves RAN 0; (b) a per-core RESET of a core with RAN 1 that keeps it; (c) the first
   row after a chip reset whose last running row had a core with RAN 1, every RAN 0 *)
let run034 () =
  let pa = ref false and pb = ref false and pc = ref false and last_ran = ref false and after_reset = ref false in
  fun (v : P.view) ->
    if v.P.rst then begin
      if !last_ran then after_reset := true;
      last_ran := false;
      []
    end
    else begin
      let a =
        ctrl v = None
        && any (fun i ->
            match op v with
            | Some o when typ o = 2 && unit_ o = i && i <= 2 && (low o land 0xF = 1 || low o land 0xF = 3) ->
              halted_b v i && cb v i "RAN" = Some 0 && ca v i "RAN" = Some 0 && av v "OP_REJ" = Some 1
            | _ -> false)
      in
      let b = any (fun i -> reset_op v i && cb v i "RAN" = Some 1 && ca v i "RAN" = Some 1) in
      let c = !after_reset && live v && all_b "RAN" 0 v in
      if live v then after_reset := false;
      if live v then last_ran := any (fun i -> ca v i "RAN" = Some 1);
      if a then pa := true;
      if b then pb := true;
      if c then pc := true;
      hit ((a || b || c) && !pa && !pb && !pc)
    end

(* RUN-037 (D-R037, ruling 38): with RAN = 0 on every core and V <> 0, each of the five named writes: chip OSEL_UIO
   selecting a vpin (code 1-12), a chip output select of ATTN (13) and of TRIG_OUT (14), LISTEN_CTL, a core's
   VPIN_OD; hit once all five have been seen *)
let osel_fields a d =
  match a with
  | 0 | 1 -> [ d land 0x1F; (d lsr 5) land 0x1F; (d lsr 10) land 0x1F ]
  | 2 -> [ d land 0x1F ]
  | 3 | 4 -> [ d land 0xF; (d lsr 4) land 0xF; (d lsr 8) land 0xF; (d lsr 12) land 0xF ]
  | _ -> []

let run037 () =
  let seen = Hashtbl.create 5 in
  fun v ->
    if not (live v && all_b "RAN" 0 v && v.P.v <> 0) then []
    else begin
      let ks =
        match wcfg v with
        | Some (3, a, d) when a <= 4 ->
          let f = osel_fields a d in
          (if a >= 3 && List.exists (fun x -> x >= 1 && x <= 12) f then [ "UIO" ] else [])
          @ (if List.mem 13 f then [ "ATTN" ] else [])
          @ if List.mem 14 f then [ "TRIG_OUT" ] else []
        | Some (3, 5, _) -> [ "LISTEN" ]
        | Some (u, 0x12, _) when u <= 2 -> [ "VPIN_OD" ]
        | _ -> []
      in
      List.iter (fun k -> Hashtbl.replace seen k ()) ks;
      hit (ks <> [] && List.for_all (Hashtbl.mem seen) [ "UIO"; "ATTN"; "TRIG_OUT"; "LISTEN"; "VPIN_OD" ])
    end

(* RUN-035: the first instruction since the core's first START/STEP (RAN 0 before it) traps, or stalls and is stopped *)
let run035 () =
  let first = Array.make 3 false in
  fun v ->
    if v.P.rst then (Array.fill first 0 3 false; [])
    else
      uniq
        (List.concat_map
           (fun i ->
              if (start_ok v i || step_ok v i) && cb v i "RAN" = Some 0 then (first.(i) <- true; [])
              else if reset_op v i then (first.(i) <- false; [])
              else if first.(i) && trap v i then (first.(i) <- false; [ "trap" ])
              else if first.(i) && stall v i && stop_op v i then (first.(i) <- false; [ "stall-stop" ])
              else if first.(i) && retire v i then (first.(i) <- false; [])
              else [])
           cores)

(* RUN-042: after a trap at p, an accepted WPROG of a legal word at p, then a START whose refetch is at p (D-R042,
   ruling 38) and, in the next row, the first execute cycle of the new word at p (not under a per-core RESET, X1).
   After the second review (docs/plans/w4-n-pred1-review2/review.md 2.2): the refetch row's DOUT is the illegal word
   that trapped at p ("illegal word still in DOUT"; the trap's own fetch usually replaces it, isa 3.3.6) *)
let run042 () =
  let tp = Array.make 3 None and armed = Array.make 3 None and st = Array.make 3 false and rf = Array.make 3 false in
  fun v ->
    if v.P.rst then (Array.fill tp 0 3 None; Array.fill armed 0 3 None; Array.fill st 0 3 false; Array.fill rf 0 3 false; [])
    else begin
      let r =
        any (fun i ->
            match armed.(i) with
            | Some (p, _) when rf.(i) -> first_exec_x v i && cb v i "PC" = Some p && (match word v i with Some w -> legal w | None -> false)
            | _ -> false)
      in
      List.iter
        (fun i ->
           if rf.(i) then armed.(i) <- None;
           rf.(i) <- (match armed.(i) with Some (p, w0) -> st.(i) && refetch v i && cb v i "PC" = Some p && cb v i "DOUT" = Some w0 | None -> false);
           st.(i) <- start_ok v i;
           if trap_x v i then (tp.(i) <- (match cb v i "PC", cb v i "DOUT" with Some p, Some w -> Some (p, w) | _ -> None); armed.(i) <- None);
           if reset_op v i then (armed.(i) <- None; rf.(i) <- false))
        cores;
      (match wprog_ok v with
       | Some (i, pc, w) when (match tp.(i) with Some (p, _) -> p = pc | None -> false) && legal w -> armed.(i) <- tp.(i)
       | _ -> ());
      hit r
    end

(* RUN-043: the last running cycle (every core HALTED after it) retires (not under a per-core RESET, X1) a SETV whose
   mask names a vpin that a uio pad selects push-pull (OSEL_UIO code 1 + 4i + k, VPIN_OD bit k = 0) and whose OUT bit
   changes (D-R043, ruling 38) *)
let run043 () v =
  hit
    (live v && all_a "RUN" 0 v
     && any (fun i ->
         retire_x v i
         && match word v i, cb v i "OUT", ca v i "OUT" with
         | Some w, Some ob, Some oa when row_of w = Some 19 ->
           let m = fld w 7 4 in
           List.exists
             (fun k ->
                bit m k && bit ob k <> bit oa k && (not (cfg_bit v i 0x12 k))
                && List.exists (fun j -> bv v (sp "OSEL_UIO.%d" j) = Some (1 + (4 * i) + k)) [ 0; 1; 2; 3; 4; 5; 6; 7 ])
             [ 0; 1; 2; 3 ]
         | _ -> false))

(* RUN-044: a trap (not discarded by a per-core RESET) with an empty latch, every core HALTED after it. [no_reset_rule]
   (plant): the RESET condition left out *)
let run044 ~no_reset_rule () v =
  hit (live v && all_a "RUN" 0 v && bv v "LATCH.KIND" = Some 0 && any (fun i -> trap v i && (no_reset_rule || not (reset_op v i))))

(* RUN-045: the first HALTED cycle of a core whose NCO is mid-period (ACC <> 0, period above 1.0) *)
let run045 () =
  let prev = Array.make 3 None in
  fun v ->
    let r =
      live v
      && any (fun i ->
          halted_b v i
          && (match prev.(i) with Some k -> k <> 0 | None -> false)
          && (match cb v i "ACC" with Some a -> a <> 0 | None -> false)
          && match cfg v i 0x02, cfg v i 0x03 with Some l, Some h -> (h lsl 16) lor l > 0x100 | _ -> false)
    in
    List.iter (fun i -> prev.(i) <- (if live v then run_b v i else None)) cores;
    hit r

let run050 () v =
  uniq
    (List.concat_map
       (fun i ->
          match word v i, port v i with
          | Some w, Some p when trap v i && p.Model.ren ->
            let c = cval v i w = Some true in
            if w lsr 14 = 0 && c then [ "target" ]
            else if w lsr 14 = 1 && (not (bit w 7)) && (bit w 6 || bit w 5) && c then [ "n2" ]
            else [ "n1" ]
          | _ -> [])
       cores)

(* RUN-051: the cycle type of the core in the row of its per-core RESET OP (halted: with a DOUT value, X5). [other_core] (plant): the next core's *)
let run051 ~other_core () v =
  uniq
    (List.concat_map
       (fun i ->
          if not (reset_op v i) then []
          else
            let j = if other_core then (i + 1) mod 3 else i in
            if retire v j then [ "retire" ]
            else if stall v j then [ "stall" ]
            else if trap v j then [ "trap" ]
            else if refetch v j then [ "refetch" ]
            else if halted_b v j && cb v j "DOUT" <> None then [ "halted" ] (* X5, ruling 38 *)
            else [])
       cores)

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  let l id ls f = { P.id; cases = P.Labels ls; make = f } in
  let st f = fun () v -> hit (live v && f v) in
  [ s "RUN-001" run001;
    s "RUN-002" run002;
    s "RUN-003" run003;
    { P.id = "RUN-004"; cases = P.Dec (0, 7);
      make = (fun () v -> match v.P.op with Some o when live v && scrub_b v -> [ P.dec (o.Model.typ land 7) ] | _ -> []) };
    (* U-R005 reading B (ruling 38): a START accepted in R+256 *)
    s "RUN-005" (st (fun v -> bv v "SCRUB.ACTIVE" = Some 0 && bv v "CYCLE" = Some 256 && any (start_ok v)));
    s "RUN-006" run006;
    s "RUN-007" (st (fun v -> any (fun i -> start_ok v i && cb v i "RAN" = Some 0))) (* D-R007 *);
    l "RUN-008" [ "START.FETCH"; "START.RUN"; "START.STEP"; "STEP.FETCH"; "STEP.RUN"; "STEP.STEP" ] run008;
    s "RUN-009" (st (fun v -> any (fun i -> stop_op v i && halted_b v i)));
    s "RUN-010" (run010 ~next_row:false);
    s "RUN-011" (st (fun v -> any (fun i -> stop_op v i && stall v i)));
    s "RUN-012" (st (fun v -> any (fun i -> stop_op v i && refetch v i)));
    (* X1 (ruling 38): RUN-013, 014, 017, 018, 019 not under a per-core RESET of the core *)
    s "RUN-013" (st (fun v -> any (fun i -> step_b v i && issue_x v i && retire_x v i)));
    s "RUN-014" (st (fun v -> any (fun i -> step_b v i && retire_x v i && not (issue v i))));
    s "RUN-015" (st (fun v -> any (fun i -> step_b v i && stall v i && stop_op v i)));
    (* a timeout WAIT (m = 01 or 10) retiring on its timeout path: PC after = n1 *)
    s "RUN-016"
      (st (fun v ->
           any (fun i ->
               step_b v i && retire v i
               && match word v i with
               | Some w when is_wait w && (wait_m w = 1 || wait_m w = 2) -> n1 v i <> n2 v i && ca v i "PC" = n1 v i
               | _ -> false)));
    (* D-R017 (ruling 38): the tick has arrived (c of isa 5.8 true at the retire) *)
    s "RUN-017" (st (fun v -> any (fun i -> step_b v i && retire_x v i && (not (issue v i)) && match word v i with Some w -> is_wait w && cidx w = 0 && cinv w = 0 && cval v i w = Some true | None -> false)));
    s "RUN-018" (st (fun v -> any (fun i -> step_b v i && trap_x v i)));
    s "RUN-019" (st (fun v -> any (trap_x v)));
    s "RUN-020" (st (fun v -> any (fun i -> trap v i && stop_op v i)));
    s "RUN-021" run021;
    l "RUN-022" [ "EVTW0"; "OUTB"; "PULL" ] run022;
    l "RUN-023" [ "HALTED"; "FETCH"; "RUN"; "STEP" ] run023;
    l "RUN-024" [ "REG"; "CFGW"; "FIFO" ] run024;
    l "RUN-025" [ "stall"; "trap" ] (fun () v -> uniq (List.concat_map (fun i -> if reset_op v i then (if stall v i then [ "stall" ] else if trap v i then [ "trap" ] else []) else []) cores));
    l "RUN-026" [ "ASSERT"; "TRAP"; "SHADOW" ] run026x (* W6-D2: SHADOW case added *);
    (* U-R027 reading B (ruling 38): both other cores execute in the RESET cycle *)
    s "RUN-027" (st (fun v -> any (fun i -> reset_op v i && List.for_all (fun j -> j = i || exec v j) cores)));
    l "RUN-028" (List.map (fun (l, _, _) -> l) run028_structs) run028;
    s "RUN-029" (st (fun v -> all_b "RUN" 0 v && all_a "RUN" 0 v && bv v "SCRUB.ACTIVE" = Some 0 && v.P.op = None));
    s "RUN-030" run030;
    s "RUN-031" run031;
    l "RUN-032" (List.map (P.hex ~width:4) run032_presets) run032;
    s "RUN-033" run033;
    s "RUN-034" run034;
    l "RUN-035" [ "stall-stop"; "trap" ] run035;
    s "RUN-037" run037;
    s "RUN-039"
      (st (fun v ->
           any (fun i ->
               step_b v i && retire v i && halt_on_div v i && av v "LATCH.CORE" = Some i
               && av v "LATCH.KIND" = Some 3 && av v "LATCH.CYCLE" = bv v "CYCLE" (* D-R039: this event is latched *)
               && match word v i with Some w -> is_assert w && cval v i w = Some false | None -> false)));
    (* W6-D2 (2026-12-02): RUN-040 reachable (U3), its outcome added (run040 above); a stub in the red run *)
    s "RUN-040" (if D2.real then run040 else fun () _ -> []);
    { P.id = "RUN-041"; cases = P.Labels [ "1"; "128"; "255" ]; make = run041 };
    s "RUN-042" run042;
    s "RUN-043" run043;
    s "RUN-044" (run044 ~no_reset_rule:false);
    s "RUN-045" run045;
    s "RUN-049" run049;
    l "RUN-050" [ "n1"; "target"; "n2" ] run050;
    l "RUN-051" [ "retire"; "stall"; "trap"; "refetch"; "halted" ] (run051 ~other_core:false) ]

(* ---- stimuli (Pv.row c = c + 3; resets: Pv.stim) ---- *)

(* run-a, core0 (PC 0-2 NOP, 3 PULL OSR, 4 NOP, 5 scrubbed 0x0000): 256-260 WPROG (256 is the first accepted OP and
   writes the word at the halted PC 0), 261 START (refetch 262), 262 START rejected in FETCH, 263 NOP@0 and STEP
   rejected in RUN, 264 NOP@1 retires with STOP (PC 2), 265 STOP on HALTED, 266 START, 267 STOP in the refetch, 268 STEP:
   refetch 269, NOP@2 270 (STEP 1), HALTED 271; 271 STEP: refetch 272, PULL stalls from 273 (TX empty), 273 START
   rejected (RUN, STEP 1), 274 host PUSH, PULL retires 275 (isa 4.11: the cycle after the push), HALTED 276; 276 STEP:
   NOP@4 retires 278; 279 START: refetch 280, trap at PC 5 in 281 (latch empty, every core HALTED after); 282 START:
   the same trap in 284; 285 STEP: trap with STEP 1 in 287; 288 WPROG NOP at the trap PC 5, 289 START: refetch 290,
   NOP@5 issues 291, trap at PC 6 (0x0000) 292; 293 WPROG PULL at 6, 294 START, PULL stalls from 296, 297 STOP in the
   stall; 298 WPROG 0xFFFF at 6, 299 START, trap and STOP in 301. *)
let s_a =
  stim ~len:320
    (prog 0 0 256 [ 0x2500; 0x2500; 0x2500; 0xC600; 0x2500 ]
     @ [ (261, B.ctrl 0 1); (262, B.ctrl 0 1); (263, B.ctrl 0 3); (264, B.ctrl 0 2); (265, B.ctrl 0 2); (266, B.ctrl 0 1);
         (267, B.ctrl 0 2); (268, B.ctrl 0 3); (271, B.ctrl 0 3); (273, B.ctrl 0 1); (274, B.push 0 0x1234); (276, B.ctrl 0 3);
         (279, B.ctrl 0 1); (282, B.ctrl 0 1); (285, B.ctrl 0 3); (288, B.wprog 0 5 0x2500); (289, B.ctrl 0 1);
         (293, B.wprog 0 6 0xC600); (294, B.ctrl 0 1); (297, B.ctrl 0 2); (298, B.wprog 0 6 0xFFFF); (299, B.ctrl 0 1);
         (301, B.ctrl 0 2) ])

(* run-b: 256-257 idle (every core HALTED, no OP); core0 PC 0 LDI X,#7, PC 1 PULL OSR (258, 259); per-core RESET of
   core0 in 260 (HALTED), 262 (the refetch after START 261; RAN 1), 265 (LDI retires: refetch 264 after START 263),
   270 (PULL stalls: START 266, refetch 267, LDI 268, PULL from 269), 274 (trap of 0xFFFF written 271: START 272,
   refetch 273), 277 (trap with STEP 1: STEP 275, refetch 276), 281 (FAIL 1 written 278 fails: START 279, refetch
   280), 285 (CFGW SHIFT_CTL,Y written 282 retires: START 283, refetch 284), 289 (PUSH X written 286 retires: START
   287, refetch 288). Core1: PARK at 0 (290), START 291 (RAN 0), PARK stalls from 293; RESET of core0 in 293 (core1
   stalls); STOP core1 in 295 (its first instruction, stalled). Core2: START 294 (RAN 0) on the scrubbed word: trap in
   296 (latch empty: the earlier reports were discarded by the RESETs; every core HALTED after). 297 chip WCFG
   OSEL_UIO.0 = core0 vp0 (push-pull); 298 WPROG SETV vp0=1 at PC 0, 299 START, SETV retires with STOP in 301 (PC 1).
   302 NCO_PER = 4.0 (restart: ACC 0); 303-306 NOP at 1-3, PARK at 4; 307 START: refetch 308, ACC 256, 512, 768 after
   308-310, tick in 311 (ACC 0), 256 and 512 after 312, 313; STOP in 313: first HALTED cycle 314 with ACC 512. 314 host
   PUSH: TXF.COUNT 1 from 315 with OUT = 1 (the SETV), RAN 1, HALTED. *)
let s_b =
  stim ~len:330
    (prog 0 0 258 [ 0x8007; 0xC600 ]
     @ [ (260, B.ctrl 0 4); (261, B.ctrl 0 1); (262, B.ctrl 0 4); (263, B.ctrl 0 1); (265, B.ctrl 0 4); (266, B.ctrl 0 1);
         (270, B.ctrl 0 4); (271, B.wprog 0 0 0xFFFF); (272, B.ctrl 0 1); (274, B.ctrl 0 4); (275, B.ctrl 0 3);
         (277, B.ctrl 0 4); (278, B.wprog 0 0 0x65C1); (279, B.ctrl 0 1); (281, B.ctrl 0 4); (282, B.wprog 0 0 0xD040);
         (283, B.ctrl 0 1); (285, B.ctrl 0 4); (286, B.wprog 0 0 0xC6A0); (287, B.ctrl 0 1); (289, B.ctrl 0 4);
         (290, B.wprog 1 0 0x6500); (291, B.ctrl 1 1); (293, B.ctrl 0 4); (294, B.ctrl 2 1); (295, B.ctrl 1 2);
         (297, B.wcfg 3 0x03 0x0001); (298, B.wprog 0 0 0xC811); (299, B.ctrl 0 1); (301, B.ctrl 0 2);
         (302, B.wcfg 0 0x02 0x0400) ]
     @ prog 0 1 303 [ 0x2500; 0x2500; 0x2500; 0x6500 ]
     @ [ (307, B.ctrl 0 1); (313, B.ctrl 0 2); (314, B.push 0 0xBEEF) ])

(* run-c: V = 5 during the scrub from counter 2 (V is 0 in the first two cycles after a reset block, Stim rule S4,
   RD-74); one OP of each type 0-7 in counters 10-17 (rows 13-20; type 7 is no OP type). 256
   chip WCFG OSEL_UIO (every RAN 0). Core0 traps whose words match a stall term: 257 WPROG EVTW 0 (mask 0), 258 START,
   trap 260; 261 AUTOPULL = 1, 262 WPROG OUTB e=0 s=1, 263 START, trap 265 (OSR_CNT 0, TX empty, NOSTALL 0); 266 WPROG
   PULL e=0 s=1, 267 START, trap 269. Trap fetch: 270 WPROG JMP RXNF,5 (c = 2 < 5, RXNF true: selT), 271 START, trap
   273; 274 WPROG 0x4221 (WAIT RXNF m=01 o=1: operand MBZ fails; c true: selS), 275 START, trap 277; 278 WPROG 0xFFFF,
   279 START, trap 281 (ADDR n1). 282 WREG PC = 0x110 (HALTED: PC 0x10). 283, 284: DELAY at 0x10, WAIT TICK at 0x11;
   285 NCO_PER = 16.0 (restart, ACC 0); 286 STEP: refetch 287, DELAY (TR = 0) retires on its timeout path in 288 (PC
   0x11); 289 STEP: refetch 290, WAIT TICK stalls from 291; ACC 256 per running cycle from 287 (not in the HALTED 289),
   4096 reached in 303: tick, TICKP from 304, the WAIT retires in 304. 305 WPROG PULL at 0x12, 306 STEP: PULL stalls
   from 308, 310 STOP. 311 WPROG FAIL 1 at 0x12, 312 HALT_ON_DIV = 1, 313 clear the latch (full since the trap of
   260), 314 STEP: refetch 315, FAIL in 316 latched (KIND 3, core0). 317-319 PARK on core1 PC 0, core2 PC 0, core0 PC
   0x13; START 320, 321, 322: every core in RUN from 324; 324 WEVT. Chip reset before index 330 (rows 333-335; index
   c >= 330 in row c + 6); the scrub after it ends at its counter 255 = index 585 = row 591. *)
let s_c =
  let o7 = { Model.typ = 7; addr = 0; data = 0 } in
  stim ~len:600 ~resets:[ 330 ] ~vs:(fun c -> if c >= 2 && c < 256 then 5 else 0)
    ~ops_in_scrub:([ 0 ], "RUN-004: one host OP of each type 0-7 in counters 10-17, inside the scrub on purpose (each must have no effect, isa 3.13.3)")
    ([ (10, B.wprog 0 0 0x1234); (11, B.wcfg 0 0 1); (12, B.ctrl 0 1); (13, B.push 0 7); (14, B.pop 0); (15, B.wevt ~set:1 ~clr:0);
       (16, B.wreg 0 0 9); (17, o7); (256, B.wcfg 3 0x03 0x0001); (257, B.wprog 0 0 0xC700); (258, B.ctrl 0 1);
       (261, B.wcfg 0 0x00 0x0400); (262, B.wprog 0 0 0xC401); (263, B.ctrl 0 1); (266, B.wprog 0 0 0xC601); (267, B.ctrl 0 1);
       (270, B.wprog 0 0 0x0205); (271, B.ctrl 0 1); (274, B.wprog 0 0 0x4221); (275, B.ctrl 0 1); (278, B.wprog 0 0 0xFFFF);
       (279, B.ctrl 0 1); (282, B.wreg 0 3 0x0110); (283, B.wprog 0 0x10 0x6520); (284, B.wprog 0 0x11 0x4000);
       (285, B.wcfg 0 0x02 0x1000); (286, B.ctrl 0 3); (289, B.ctrl 0 3); (305, B.wprog 0 0x12 0xC600); (306, B.ctrl 0 3);
       (310, B.ctrl 0 2); (311, B.wprog 0 0x12 0x65C1); (312, B.wcfg 0 0x15 1); (313, B.clear_latch); (314, B.ctrl 0 3);
       (317, B.wprog 1 0 0x6500); (318, B.wprog 2 0 0x6500); (319, B.wprog 0 0x13 0x6500); (320, B.ctrl 0 1);
       (321, B.ctrl 1 1); (322, B.ctrl 2 1); (324, B.wevt ~set:2 ~clr:0) ])

(* run-d: chip resets inside the scrub: before index 1 (the reset is at R+1: the last row before it is counter 0),
   before index 129 (counter 127 at index 128, row 134: reset at R+128, row 135), before index 384 (counter 254 at
   index 383, row 392: reset at R+255, row 393). The resets in the scrub are on purpose (RUN-041 cases 1, 128, 255);
   run-d has no host OP, so it has no scrub opt-out (fix 6, ruling 87 (d), README P.5: the fix-5 opt-out here was
   vacuous, the guard checks host OPs only) *)
let s_d = stim ~len:400 ~resets:[ 1; 129; 384 ] []

(* ---- stimuli added after the independent review (docs/plans/w4-n-pred1-review/review.md, ruling 38) ---- *)

(* run-e: no core is ever STARTed with RAN = 0 (every first activation is a STEP). V = 1 in 256-260.
   256-260 (D-R037): with RAN = 0 on every core, chip OSEL_UIO_A uio0 <- core0 vp0 (code 1), OSEL_UO_A uo_out[0] <- ATTN
   (13), OSEL_UO_B uo_out[3] <- TRIG_OUT (14), LISTEN_CTL = 1, core0 VPIN_OD = 0 (isa 2.15.4 chip map, output codes).
   core1 0 LDI X,#5, 1 LDI Y,#3, 2 SETV vp0=1 (0xC811), 3 NOP, 4 JMP ALWAYS,6, 5 PARK, 6 WAIT ALWAYS,POLL (0x4540, met:
   n2 skip), 7 PARK, 8 NOP, 9 PARK (261-270). 271 (D-R034 part 1): STEP OP of core2 with data 1, rejected (isa A.8: type
   2 needs data 0); core2 HALTED with RAN 0, RAN stays 0. 272 STEP core1 (its first activation): refetch 273, LDI X 274,
   HALTED 275 (PC 1). 276 START core1 with RAN = 1 (D-R007): refetch 277, LDI Y 278, SETV 279, NOP 280 with STOP (plain
   successor, PC 4); 281 HALTED with X = 5, Y = 3, PC = 4, OUT bit 0 = 1 (D-R028: row 284). 282 START: refetch 283, JMP
   284 with STOP (taken jump, PC 6). 286 START: refetch 287, POLL met 288 with STOP (n2 skip, PC 8): the third STOP kind
   (U-R010, row 291). 290 WREG PC = 0x125 of HALTED core1 (U-R031: data above 0xFF, PC <- 0x25), 291 PARK at 0x25, 292
   START: refetch 293 at 0x25 (row 296), PARK from 294. 293-296 PARK at 0x40 of core0 and core2, PC = 0x40 of both;
   297 STEP core0, 298 STEP core2 (first activations): refetch 298 / 299, PARK stalls from 299 / 300; from 300 all
   three cores run. 300 host push to core0, 301 host push to core1 (U-R033: consecutive OPs to different cores, row
   304). 302 per-core RESET of core0 (RAN 1, kept: D-R034 part 2) while core1 and core2 stall in PARK (U-R027, row 305).
   303, 304 STOP core1, core2. 305 core2 HALT_ON_DIV = 1, 306 FAIL 1 (0x65C1) at core2 0x60, 307 PC = 0x60; 308 0xFFFF
   at core0 0x70, 309 PC = 0x70; 310 START core0: refetch 311, trap 312 (the latch takes it: FW 0x40). 313 STEP core2:
   refetch 314, FAIL 315 fails with HALT_ON_DIV while the latch is full, with the clear-latch OP in 315: the latch takes
   core2's event (D-R039, isa 8.9.3: empty = latch empty or cleared in that cycle; row 318). Chip reset before index 320
   (rows 323-325) with RAN = 1 on every core: RAN = 0 in the first row after it, index 320 = row 326 (D-R034 part 3). *)
let s_e =
  let rej = { Model.typ = 2; addr = (2 lsl 8) lor 3; data = 1 } in
  stim ~len:330 ~resets:[ 320 ] ~vs:(fun c -> if c >= 256 && c <= 260 then 1 else 0)
    ([ (256, B.wcfg 3 0x03 0x0001); (257, B.wcfg 3 0x00 0x000D); (258, B.wcfg 3 0x01 0x000E); (259, B.wcfg 3 0x05 0x0001);
       (260, B.wcfg 0 0x12 0x0000) ]
     @ prog 1 0 261 [ 0x8005; 0x8803; 0xC811; 0x2500; 0x0506; 0x6500; 0x4540; 0x6500; 0x2500; 0x6500 ]
     @ [ (271, rej); (272, B.ctrl 1 3); (276, B.ctrl 1 1); (280, B.ctrl 1 2); (282, B.ctrl 1 1); (284, B.ctrl 1 2); (286, B.ctrl 1 1);
         (288, B.ctrl 1 2); (290, B.wreg 1 3 0x125); (291, B.wprog 1 0x25 0x6500); (292, B.ctrl 1 1); (293, B.wprog 0 0x40 0x6500);
         (294, B.wprog 2 0x40 0x6500); (295, B.wreg 0 3 0x40); (296, B.wreg 2 3 0x40); (297, B.ctrl 0 3); (298, B.ctrl 2 3);
         (300, B.push 0 0x11); (301, B.push 1 0x22); (302, B.ctrl 0 4); (303, B.ctrl 1 2); (304, B.ctrl 2 2); (305, B.wcfg 2 0x15 0x0001);
         (306, B.wprog 2 0x60 0x65C1); (307, B.wreg 2 3 0x60); (308, B.wprog 0 0x70 0xFFFF); (309, B.wreg 0 3 0x70); (310, B.ctrl 0 1);
         (313, B.ctrl 2 3); (315, B.clear_latch) ])

(* run-f (U-R003, U-R005): V = 5 (LISTEN input bit 4 = 0) in the scrub counters 2-99 and V = 0x15 (bit 4 = 1) in
   100-255; START core0 in counter 256, the first accepted OP after the scrub: refetch 257 (row 260), trap 258. V
   changes in the scrub on purpose (RUN-003, RUN-005, RUN-007); the only host OP is at counter 256, so run-f has no
   scrub opt-out (fix 6, ruling 87 (d), README P.5: the fix-5 opt-out here was vacuous) *)
let s_f =
  stim ~len:270 ~vs:(fun c -> if c < 2 then 0 else if c < 100 then 5 else if c < 256 then 0x15 else 0) [ (256, B.ctrl 0 1) ]

(* run-x: only core0; every event of a bin below either sits in the row of a per-core RESET of core0 (X1: discarded,
   isa 3.14.7) or is one of the review's over-fire cases. 256 chip OSEL_UIO_A uio0 <- core0 vp0 (push-pull, VPIN_OD 0).
   Words (257-273): 0x10 NOP, 0x11 PARK; 0x20 EVTW EV0; 0x30 WAIT TICK; 0x40 0xFFFF; 0x48 0xFFFF; 0x50 NOP, 0x51 0xFFFF;
   0x60 0xFFFF; 0x67 NOP, 0x68 0xFFFF, 0x69 PARK; 0x70 SETV vp0=1; 0x78 SETV vp0=1, 0x79 SETV vp0=1, 0x7A PARK; 0x80 PULL X.
   RUN-013: PC 0x10, STEP 281: refetch 282, NOP 283 with RESET. RUN-014: PC 0x20, STEP 291: refetch 292, EVTW stalls
   293, WEVT EV0 294, EVTW retires 295 with RESET. RUN-017: NCO_PER 16.0 in 300 (restart: ACC 0, TICKP 0), PC 0x30, STEP
   302: refetch 303, WAIT TICK stalls from 304; the 16th running cycle 318 ticks; it retires 319 with RESET. 320 NCO_PER
   1.0. RUN-018: PC 0x40, STEP 323: refetch 324, trap 325 with RESET. RUN-021: PC 0x48, START 331: trap 333; START 335:
   refetch 336, the same trap 337 with RESET. D-R021: PC 0x51, START 341: trap 343; PC 0x50, START 346: refetch 347,
   NOP 348, the same trap at 0x51 in 349, reached by flow, not by the refetch. RUN-042: PC 0x60, START 356: trap 358;
   360 NOP written at 0x60; START 361: refetch 362 at 0x60, NOP 363 with RESET. D-R042: PC 0x68, START 371: trap 373;
   375 NOP written at 0x68, 376 PC = 0x67, START 377: refetch 378 at 0x67, NOP 379, NOP at 0x68 380, PARK; STOP 383.
   RUN-043: PC 0x70, START 386: refetch 387, SETV 388 (core0's last running cycle) with RESET. D-R043: PC 0x78, START
   391: refetch 392, SETV 393 (OUT bit 0 0 -> 1), SETV 394 with STOP (OUT bit 0 stays 1). D-R024: NOSTALL (400), PC
   0x80, START 402: refetch 403, PULL X on the empty TX FIFO 404 (an underrun: nothing popped) with RESET. Chip reset
   before index 410 (D-R002, U-R002: nonzero words in core0's macro only); its scrub ends at index 665 (row 671). *)
let s_x =
  stim ~len:680 ~resets:[ 410 ]
    ([ (256, B.wcfg 3 0x03 0x0001) ]
     @ List.mapi (fun k (a, w) -> (257 + k, B.wprog 0 a w))
       [ (0x10, 0x2500); (0x11, 0x6500); (0x20, 0xC701); (0x30, 0x4000); (0x40, 0xFFFF); (0x48, 0xFFFF); (0x50, 0x2500);
         (0x51, 0xFFFF); (0x60, 0xFFFF); (0x67, 0x2500); (0x68, 0xFFFF); (0x69, 0x6500); (0x70, 0xC811); (0x78, 0xC811);
         (0x79, 0xC811); (0x7A, 0x6500); (0x80, 0xC620) ]
     @ [ (280, B.wreg 0 3 0x10); (281, B.ctrl 0 3); (283, B.ctrl 0 4);
         (290, B.wreg 0 3 0x20); (291, B.ctrl 0 3); (294, B.wevt ~set:1 ~clr:0); (295, B.ctrl 0 4);
         (300, B.wcfg 0 0x02 0x1000); (301, B.wreg 0 3 0x30); (302, B.ctrl 0 3); (319, B.ctrl 0 4); (320, B.wcfg 0 0x02 0x0100);
         (322, B.wreg 0 3 0x40); (323, B.ctrl 0 3); (325, B.ctrl 0 4);
         (330, B.wreg 0 3 0x48); (331, B.ctrl 0 1); (335, B.ctrl 0 1); (337, B.ctrl 0 4);
         (340, B.wreg 0 3 0x51); (341, B.ctrl 0 1); (345, B.wreg 0 3 0x50); (346, B.ctrl 0 1);
         (355, B.wreg 0 3 0x60); (356, B.ctrl 0 1); (360, B.wprog 0 0x60 0x2500); (361, B.ctrl 0 1); (363, B.ctrl 0 4);
         (370, B.wreg 0 3 0x68); (371, B.ctrl 0 1); (375, B.wprog 0 0x68 0x2500); (376, B.wreg 0 3 0x67); (377, B.ctrl 0 1);
         (383, B.ctrl 0 2);
         (385, B.wreg 0 3 0x70); (386, B.ctrl 0 1); (388, B.ctrl 0 4);
         (390, B.wreg 0 3 0x78); (391, B.ctrl 0 1); (394, B.ctrl 0 2);
         (400, B.wcfg 0 0x00 0x1000); (401, B.wreg 0 3 0x80); (402, B.ctrl 0 1); (404, B.ctrl 0 4) ])

(* run-y (D-R017): NCO_PER 16.0 (256, restart), 0 WAIT TICK,TR (0x4020), 1-2 PARK, TR = 3 (260); STEP 261: refetch
   262, the WAIT issues 263 and retires on its timeout path in 265 (isa 3.5.3: D = 3) with no tick (the first tick is in
   the 16th running cycle, 277) *)
let s_y =
  stim ~len:290 [ (256, B.wcfg 0 0x02 0x1000); (257, B.wprog 0 0 0x4020); (258, B.wprog 0 1 0x6500); (259, B.wprog 0 2 0x6500);
                  (260, B.wreg 0 2 3); (261, B.ctrl 0 3) ]

(* run-p1, run-p2, run-p3 (RUN-032, N-1): the three DOUT presets of the bin's how-reached column (README H.2
   dout_preset); START core0 in 256: its first refetch is 257 (row 260; DOUT X before it in the model), DOUT is compared from
   258 (row 261, the first row whose DOUT is a value). *)
let s_p d = stim ~dout_preset:d ~len:270 [ (256, B.ctrl 0 1) ]

(* ---- stimuli added after the second review (docs/plans/w4-n-pred1-review2/review.md 2.2, 2.3; ruling 38 rules;
   2026-11-22, before the predicate change) ----
   run-g (RUN-010, review2 2.3): core0 0 NOP, 1 JMP ALWAYS,2 (0x0502: target 2 = n1), 2 WAIT ALWAYS,POLL (0x4540, met:
   n2 skip), 3 PARK, 4 NOP, 5 PARK (256-261). START 262: refetch 263, the NOP issues and retires 264 with a STOP (plain
   successor, PC 1); START 266: refetch 267, the JMP 268 with a STOP: taken, PC 2 = target = n1, the same PC as plain
   flow, so it is not the taken-jump kind; START 270: refetch 271, the POLL 272 with a STOP (n2 skip, PC 4). The
   taken-jump kind with a target other than n1 never occurs: no hit.
   run-h (RUN-042, review2 2.2): core0 PC 0 EVTW with mask 0 (0xC700, illegal: row 18 needs D[7:0] <> 0) written 256;
   START 257: refetch 258, the word traps in 259; it matches the EVTW stall term ((EVT & 0) = 0), so REN = 0 in the
   trap cycle and DOUT keeps 0xC700 (isa 3.3.6, 5.8). HALTED from 260; WPROG NOP (0x2500) at PC 0 in 261 (a program
   write drives REN = 0, DOUT unchanged, isa 3.3.3); START 262: refetch 263 at PC 0 with DOUT = 0xC700 (the illegal word
   still in DOUT; no trap in a refetch cycle), the NOP issues in 264 (row 267). *)
let s_g =
  stim ~len:290
    (prog 0 0 256 [ 0x2500; 0x0502; 0x4540; 0x6500; 0x2500; 0x6500 ]
     @ [ (262, B.ctrl 0 1); (264, B.ctrl 0 2); (266, B.ctrl 0 1); (268, B.ctrl 0 2); (270, B.ctrl 0 1); (272, B.ctrl 0 2) ])

let s_h = stim ~len:290 [ (256, B.wprog 0 0 0xC700); (257, B.ctrl 0 1); (261, B.wprog 0 0 0x2500); (262, B.ctrl 0 1) ]

let review2_expects : P.expect list = [ ex "run-g" "RUN-010" "-" P.Never; ex "run-h" "RUN-042" "-" (P.First 267) ]

let new_expects : P.expect list =
  let e = ex "run-e" and f = ex "run-f" and x = ex "run-x" and y = ex "run-y" in
  let fr k = P.First k in
  [ e "RUN-037" "-" (fr 263); e "RUN-007" "-" P.Never; e "RUN-010" "-" (fr 291); e "RUN-028" "X" (fr 284); e "RUN-028" "Y" (fr 284);
    e "RUN-028" "PC" (fr 284); e "RUN-031" "-" (fr 296); e "RUN-033" "-" (fr 304); e "RUN-027" "-" (fr 305); e "RUN-039" "-" (fr 318);
    e "RUN-034" "-" (fr 326);
    f "RUN-003" "-" (fr 103); f "RUN-005" "-" (fr 259); f "RUN-007" "-" (fr 259);
    x "RUN-013" "-" P.Never; x "RUN-014" "-" P.Never; x "RUN-017" "-" P.Never; x "RUN-018" "-" P.Never; x "RUN-021" "-" P.Never;
    x "RUN-042" "-" P.Never; x "RUN-043" "-" P.Never; x "RUN-024" "FIFO" P.Never; x "RUN-002" "-" P.Never;
    y "RUN-017" "-" P.Never;
    ex "run-p1" "RUN-032" "0xFFFF" (fr 261); ex "run-p2" "RUN-032" "0xC701" (fr 261); ex "run-p3" "RUN-032" "0x0500" (fr 261);
    ex "run-p1" "RUN-032" "0xC701" P.Never; ex "run-a" "RUN-032" "0xFFFF" P.Never;
    (* X1: run-b's only trap outside a RESET row is core2's in 296 *)
    ex "run-b" "RUN-019" "-" (fr 299) ]

let expects : P.expect list =
  let a = ex "run-a" and b = ex "run-b" and c = ex "run-c" and d = ex "run-d" in
  let f k = P.First k in
  [ a "RUN-001" "-" (f 3); d "RUN-001" "-" (f 3);
    c "RUN-002" "-" (f 591); a "RUN-002" "-" P.Never; d "RUN-002" "-" P.Never;
    c "RUN-003" "-" P.Never (* corrected after run c3 (row 5), then after the review (U-R003, stricter reading, ruling
                                  38): both LISTEN input levels (V bit 4) are needed; run-c has V = 5 (bit 4 = 0) only *);
    a "RUN-003" "-" P.Never;
    c "RUN-004" "0" (f 13); c "RUN-004" "3" (f 16); c "RUN-004" "7" (f 20); a "RUN-004" "0" P.Never;
    a "RUN-005" "-" P.Never; c "RUN-005" "-" P.Never (* both corrected after the review (U-R005, stricter reading,
                                                           ruling 38): the bin needs a START in R+256; the OP of counter
                                                           256 is a WPROG in run-a, a chip WCFG in run-c *); b "RUN-005" "-" P.Never;
    c "RUN-006" "-" (f 333); d "RUN-006" "-" P.Never;
    a "RUN-007" "-" (f 264);
    a "RUN-008" "START.FETCH" (f 265); a "RUN-008" "STEP.RUN" (f 266); a "RUN-008" "START.STEP" (f 276); a "RUN-008" "STEP.STEP" P.Never;
    a "RUN-009" "-" (f 268);
    a "RUN-010" "-" P.Never; b "RUN-010" "-" P.Never (* both corrected after the review (U-R010, stricter reading,
                                                           ruling 38): the three successor kinds (plain, taken jump, n2
                                                           skip) are needed; run-a and run-b stop only on plain words *);
    a "RUN-011" "-" (f 300); b "RUN-011" "-" (f 298);
    a "RUN-012" "-" (f 270);
    a "RUN-013" "-" (f 273);
    a "RUN-014" "-" (f 278);
    c "RUN-015" "-" (f 313); a "RUN-015" "-" P.Never;
    c "RUN-016" "-" (f 291); a "RUN-016" "-" P.Never;
    c "RUN-017" "-" (f 307); a "RUN-017" "-" P.Never;
    a "RUN-018" "-" (f 290); b "RUN-018" "-" P.Never (* corrected after the review (X1, ruling 38): the STEP trap of
                                                       counter 277 has a per-core RESET of core0 in its cycle *);
    a "RUN-019" "-" (f 284);
    a "RUN-020" "-" (f 304); b "RUN-020" "-" P.Never;
    a "RUN-021" "-" (f 287);
    c "RUN-022" "EVTW0" (f 263); c "RUN-022" "OUTB" (f 268); c "RUN-022" "PULL" (f 272); a "RUN-022" "PULL" P.Never;
    b "RUN-023" "HALTED" (f 296) (* corrected after the review (X5, ruling 38): the RESET of counter 260
                                       hits a core that never ran (DOUT X); the first RESET of a HALTED core0 with a DOUT
                                       value is the one of counter 293 *); b "RUN-023" "FETCH" (f 265); b "RUN-023" "RUN" (f 268); b "RUN-023" "STEP" (f 280);
    b "RUN-024" "REG" (f 268); b "RUN-024" "CFGW" (f 288); b "RUN-024" "FIFO" (f 292);
    b "RUN-025" "stall" (f 273); b "RUN-025" "trap" (f 277);
    b "RUN-026" "TRAP" (f 277); b "RUN-026" "ASSERT" (f 284); b "RUN-026" "SHADOW" P.Never;
    (* W6-D2 (2026-12-02), written before the run: s1-core-reset's per-core RESET at offset 13, where the EDGE(0) of
       offset 8 (A = 5 = W1, no change) would report LATE; u3-run040's LATE at offset 9 ends the STEP of the stalled PULL X *)
    ex "s1-core-reset" "RUN-026" "SHADOW" (B19_shd.fk B19_shd.s1_core_reset 13); ex "s1-core-reset" "RUN-026" "TRAP" P.Never;
    ex "u3-run040" "RUN-040" "-" (B19_shd.fk B19_shd.u3_run040 9);
    b "RUN-027" "-" P.Never (* corrected after the review (U-R027, stricter reading, ruling 38): both other
                                 cores must execute in the RESET cycle; in counter 293 core2 is HALTED *); a "RUN-027" "-" P.Never;
    b "RUN-028" "PC" (f 305); a "RUN-028" "PC" P.Never (* both corrected after the review (D-R028, ruling 38): the
                                                         cases are now the frozen structures of the bin; run-b counter
                                                         302 is the first HALTED row of core0 with RAN 1, OUT bit 0 = 1
                                                         (SETV) and PC 1; the FIFO counts are not frozen (isa 3.14.6) *);
    b "RUN-029" "-" (f 259);
    a "RUN-030" "-" (f 298) (* corrected after the review (X5, ruling 38): counter 256 writes before the first
                               refetch (DOUT X); at 288 the written NOP equals DOUT (the trap of 0x0000 at PC 5 is a JMP-group
                               trap with c = TICKP = 1: it fetched the word at its target 0); the WPROG of 293 (PULL over 0x0000 at the halted PC 6, DOUT
                               0x2500) is refetched by the START of 294 in 295 *);
    c "RUN-031" "-" P.Never (* corrected after the review (U-R031, stricter reading, ruling 38): the bin needs
                                 the next START to refetch the new PC; run-c resumes with a STEP *); a "RUN-031" "-" P.Never;
    c "RUN-033" "-" P.Never (* corrected after the review (U-R033, stricter reading, ruling 38): consecutive
                                 OPs to different cores while all three run; run-c has one OP (WEVT 324) then *);
    a "RUN-033" "-" P.Never;
    b "RUN-034" "-" P.Never (* corrected after the review (D-R034, ruling 38): the three statements (a rejected
                                 START/STEP leaves RAN 0, RESET keeps RAN 1, chip reset clears it) are needed; run-b has
                                 only the second *); a "RUN-034" "-" P.Never;
    b "RUN-035" "stall-stop" (f 298); b "RUN-035" "trap" (f 299); a "RUN-035" "trap" P.Never;
    c "RUN-037" "-" P.Never (* corrected after the review (D-R037, ruling 38): the five named OP kinds under
                                 V <> 0 with RAN 0 everywhere; run-c has one chip WCFG with V = 0 *); a "RUN-037" "-" P.Never;
    c "RUN-039" "-" (f 319); a "RUN-039" "-" P.Never;
    c "RUN-040" "-" P.Never; a "RUN-040" "-" P.Never;
    d "RUN-041" "1" (f 4); d "RUN-041" "128" (f 135); d "RUN-041" "255" (f 393); c "RUN-041" "1" P.Never;
    a "RUN-042" "-" P.Never
    (* corrected after the second review (docs/plans/w4-n-pred1-review2/review.md 2.2, ruling 38 rules): was First 294;
       the trap of 0x0000 at PC 5 is a JMP-group trap with c = TICKP = 1, so its fetch loaded mem[0] = 0x2500 into DOUT
       (isa 3.3.6): the refetch row 290 holds a legal word in DOUT, not the illegal word the bin's parenthesis needs
       (run-h is the hit) *);
    b "RUN-043" "-" (f 304); a "RUN-043" "-" P.Never;
    a "RUN-044" "-" (P.Rows [ 284 ]); b "RUN-044" "-" (f 299);
    b "RUN-045" "-" (f 317); a "RUN-045" "-" P.Never;
    a "RUN-049" "-" P.Never; c "RUN-049" "-" P.Never;
    c "RUN-050" "target" (f 276); c "RUN-050" "n2" (f 280); c "RUN-050" "n1" (f 284);
    b "RUN-051" "halted" (f 296) (* corrected after the review (X5, ruling 38): as RUN-023 HALTED *); b "RUN-051" "refetch" (f 265); b "RUN-051" "retire" (f 268); b "RUN-051" "stall" (f 273);
    b "RUN-051" "trap" (f 277) ]
  @ new_expects @ review2_expects

let plants : P.plant list =
  [ { P.plant = "run010-row-after-stop"; target = "RUN-010"; wrong = run010 ~next_row:true };
    { P.plant = "run044-reset-not-excluded"; target = "RUN-044"; wrong = run044 ~no_reset_rule:true };
    { P.plant = "run051-next-core"; target = "RUN-051"; wrong = run051 ~other_core:true } ]

(* run010 one row late: after each STOP the core is HALTED, so no retire follows: never (prediction moved to run-e
   after the review: the fixed RUN-010 needs the three successor kinds, which only run-e has: row 291). run044 without the
   RESET rule takes run-b's trap of 274 that the RESET discards: row 277. run051 on the next core: core1 is HALTED at
   every RESET of core0 before 293 and stalls in 293: "refetch" never, "stall" first in row 296. *)
let predict =
  [ pr "run010-row-after-stop" "run-e" "RUN-010" "-" (Some 291) None;
    pr "run044-reset-not-excluded" "run-b" "RUN-044" "-" (Some 299) (Some 277);
    pr "run051-next-core" "run-b" "RUN-051" "refetch" (Some 265) None;
    pr "run051-next-core" "run-b" "RUN-051" "stall" (Some 273) (Some 296) ]

let batch : P.batch =
  { P.batch = "b03-run"; preds; stims =
      [ ("run-a", s_a); ("run-b", s_b); ("run-c", s_c); ("run-d", s_d); ("run-e", s_e); ("run-f", s_f); ("run-x", s_x); ("run-y", s_y);
        ("run-p1", s_p 0xFFFF); ("run-p2", s_p 0xC701); ("run-p3", s_p 0x0500); ("run-g", s_g); ("run-h", s_h) ]
      @ List.map B19_shd.pair [ B19_shd.s1_core_reset; B19_shd.u3_run040 ];
    expects; plants }
