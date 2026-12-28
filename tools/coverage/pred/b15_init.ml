(* Batch b15-init: SIM bins of area INIT (W4-N role 己, batch 3, 2026-11-22; contract tools/coverage/pred/README.md
   P.3-P.5): INIT-001 to 009, 011 to 015, 019, 021, 022, 030 to 033 (21 predicates). Not in this batch: INIT-010 (H <
   3.0: tick 0 65,533 cycles after d, a long run), INIT-024 (a clock-recovery re-phase in d: not done), INIT-016 to
   018, 020, 023, 025 to 029 (claims, ACCEPT, LATE / EXTRA, FOLLOW and EDGE windows need SHADOW with CHECK <> 0 or
   FOLLOW: unreachable in W4-W5, plan 定3; W6-D2, 2026-12-02, after 定3 was lifted: INIT-016 to 020, 025, 027 to 029
   predicated in preds_d2 below; INIT-023 OPEN with the note "FOLLOW 不进产品（裁定 93 (2)）" (W6 plan section 1.2:
   FOLLOW_RTL 0 in the product; model/bins.txt L216-L221; round 1 wrote UNREACHABLE, corrected in round 2), INIT-026:
   docs/plans/w6-d2/README.md section 7). Written from isa 4.19 and 8.11.3 (INIT), 7.5.6 (h' = max((H - 0x300) mod
   2^24, 0x100), ACC(d+1) = p - h'), 7.6 (restart), 7.8.3 (T, the prescaler), 3.1.2 (hold cycles), 3.14 (STOP, START,
   STEP, resume) and 2.14 (MODE), without the model's code. INIT is 0xD300 | o << 3 | p << 2 | v; it holds only on
   core0 in SHADOW (MODE 1). The tracker below follows one INIT of core0 from its retire row c (INIT_HOLD 0 before, 1
   after) through the rows with INIT_HOLD 1 before (the hold logic runs: hold cycles, HALTED rows and the refetch row
   after a resume) to the row d in which INIT_HOLD falls (the hold ends there: by the peer edge, VIS[INSEL[v]] = p in
   d and <> p in d-1, else by the TR timeout), or to a switch-MODE OP / per-core RESET of core0 that clears it. *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

let b2i b = if b then 1 else 0
let g v n = Option.value ~default:(-1) (cb v 0 n)
let ga v n = Option.value ~default:(-1) (ca v 0 n)

type hold = {
  c : int;  (* INIT's retire row *)
  o : bool;
  p : int;
  vp : int;
  tr : int;  (* TR as held in c *)
  kt : int;  (* k_T as held in c *)
  ts : bool;  (* T_SRC as held in c *)
  t_c : int;  (* T, PS, TOUT as held in c *)
  ps_c : int;
  tout_c : int;
  t_1 : int;  (* T, PS after c *)
  ps_1 : int;
  tick_c : bool;  (* a delivered tick in c *)
  edge_c : bool;  (* the peer edge in c *)
  halt_c : bool;  (* the core halts at edge c+1 (RUN HALTED after c) *)
  step_c : bool;  (* STEP 1 as held in c (fix 5) *)
  mutable rows : int;  (* rows c+1 .. now with INIT_HOLD 1 before *)
  mutable run : int;  (* of those, the running rows (RUN not HALTED as held) *)
  mutable halted : bool;
  mutable frozen : bool;  (* T and PS unchanged in every HALTED row *)
  mutable holdok : bool;  (* every running non-refetch row: mons.hold, REN 0, no issue, no retire, no trap, PC held *)
  mutable trap_in : bool;
  mutable ticks : int;  (* delivered ticks in c+1 .. now *)
  mutable xrow : int option;  (* the row of the TR-th of them *)
  mutable stopped : bool;  (* a STOP OP of core0 in a row of the hold *)
  mutable stepped : bool;  (* a STEP OP of core0 in a row of the hold *)
  mutable refetch_row : int option;  (* the last refetch row in the hold *)
  mutable end_refetch : bool;  (* d is a refetch row *)
}

type trk = {
  mutable cur : hold option;
  mutable started : hold option;  (* INIT retired in this row *)
  mutable ended : (hold * bool) option;  (* the hold ends in this row (d); true: the peer edge *)
  mutable post : (hold * bool) option;  (* this row is d+1 *)
  mutable cleared : (hold * string) option;  (* "MODE" or "reset" cleared the hold in this row *)
}

let new_trk () = { cur = None; started = None; ended = None; post = None; cleared = None }
let edge v vp p = vin v 0 vp = Some p && vin_prev v 0 vp <> Some p

let mk (v : P.view) w =
  let vp = w land 3 and p = b2i (bit w 2) in
  { c = v.P.row; o = bit w 3; p; vp; tr = g v "TR"; kt = Option.value ~default:0 (k_t v 0); ts = tsrc v 0; t_c = g v "T"; ps_c = g v "PS";
    tout_c = g v "TOUT"; t_1 = ga v "T"; ps_1 = ga v "PS"; tick_c = tick_d v 0; edge_c = edge v vp p; halt_c = halted_a v 0; step_c = cb v 0 "STEP" = Some 1; rows = 0; run = 0;
    halted = false; frozen = true; holdok = true; trap_in = false; ticks = 0; xrow = None; stopped = false; stepped = false; refetch_row = None;
    end_refetch = false }

let update h (v : P.view) =
  h.rows <- h.rows + 1;
  if halted_b v 0 then begin
    h.halted <- true;
    if ca v 0 "T" <> cb v 0 "T" || ca v 0 "PS" <> cb v 0 "PS" then h.frozen <- false
  end
  else begin
    h.run <- h.run + 1;
    if refetch v 0 then h.refetch_row <- Some v.P.row
    else if not
        (hold v 0 && (not (issue v 0)) && (not (retire v 0)) && ca v 0 "PC" = cb v 0 "PC"
         && match port v 0 with Some pt -> not pt.Modelrun_model.Model.ren | None -> false)
    then h.holdok <- false
  end;
  if trap v 0 then h.trap_in <- true;
  if tick_d v 0 then (h.ticks <- h.ticks + 1; if h.ticks = h.tr && h.xrow = None then h.xrow <- Some v.P.row);
  if stop_op v 0 then h.stopped <- true;
  if step_ok v 0 then h.stepped <- true

let step t (v : P.view) =
  let prev = t.ended in
  t.started <- None;
  t.ended <- None;
  t.post <- None;
  t.cleared <- None;
  if v.P.rst then t.cur <- None
  else begin
    t.post <- prev;
    (match t.cur with
     | Some h ->
       let clr = if reset_op v 0 then Some "reset" else match ctrl v with Some (0, (5 | 6)) when halted_b v 0 -> Some "MODE" | _ -> None in
       if cb v 0 "INIT_HOLD" <> Some 1 then t.cur <- None
       else (
         match clr with
         | Some l -> if ca v 0 "INIT_HOLD" = Some 0 then t.cleared <- Some (h, l); t.cur <- None
         | None ->
           update h v;
           if ca v 0 "INIT_HOLD" = Some 0 then begin
             h.end_refetch <- refetch v 0;
             t.ended <- Some (h, edge v h.vp h.p);
             t.cur <- None
           end)
     | None -> ());
    match w1 v 0 with
    | Some w when is_init w && cb v 0 "MODE" = Some 1 && cb v 0 "INIT_HOLD" = Some 0 && ca v 0 "INIT_HOLD" = Some 1 ->
      let h = mk v w in
      t.started <- Some h;
      t.cur <- Some h
    | _ -> ()
  end

(* a predicate over the tracker: [f t v] after the step of the row *)
let on f () =
  let t = new_trk () in
  fun v ->
    step t v;
    uniq (f t v)

let on_end f = on (fun t v -> match t.ended with Some (h, e) -> f v h e | None -> [])
let on_post f = on (fun t v -> match t.post with Some (h, e) -> f v h e | None -> [])

(* isa 7.5.6: INIT's anchor offset from H as held *)
let hprime hr = max ((hr - 0x300) land 0xFFFFFF) 0x100

(* the INIT anchor's effect in d: the tick of d suppressed, TICKP 0 and ACC = p - h' after ([plant_h]: ACC = p - H) *)
let anchor_ok ?(plant_h = false) v =
  (not (tick v 0)) && ca v 0 "TICKP" = Some 0
  && match nco_p v 0, nco_h_raw v 0, ca v 0 "ACC" with Some p, Some hr, Some a -> a = p - (if plant_h then max hr 0x100 else hprime hr) | _ -> false

let clock h = (not h.ts) && h.tr >= 1
let dur h = h.tr lsl h.kt
let ceil256 x = (x + 255) / 256

(* INIT-001: I1 issues in d+1 at the PC it was held at, after a hold without HALTED rows in which every row was a
   hold cycle (mons.hold, REN 0, no issue, retire or trap, PC held) *)
let i001 = on_post (fun v h _ -> hit (issue v 0 && h.holdok && (not h.halted) && (not h.trap_in) && h.rows >= 1))

(* INIT-002: the hold ends on the peer edge (labels HIGH / LOW by p and vp0-vp3 by v); "missed": the peer edge was
   in c and the first hold row does not end the hold (no timeout of TR 0 there) *)
let i002 =
  on (fun t v ->
      (* fix 5 (review w4-n-pred3-review 2.8, ruling 80): o = 0 only (with o = 1 the TR timeout may expire in the same d,
         and the hold would end there without the edge) *)
      (match t.ended with Some (h, true) when not h.o -> [ (if h.p = 1 then "HIGH" else "LOW"); sp "vp%d" h.vp ] | _ -> [])
      @
      match t.cur with
      | Some h when h.rows = 1 && h.edge_c && (not (h.o && h.tr = 0)) && ca v 0 "INIT_HOLD" = Some 1 -> [ "missed" ]
      | _ -> [])

(* INIT-003: o = 0 with TR >= 1 in clock units: the hold outlasts TR * 2^k_T and ends on the edge; TOUT 1 in c and
   after d (untouched) *)
let i003 = on_end (fun v h e -> hit (e && (not h.o) && clock h && (not h.halted) && h.rows > dur h && h.tout_c = 1 && ca v 0 "TOUT" = Some 1))

(* INIT-004: o = 1, TR >= 1, clock units: T = TR and PS = 0 after c, the timeout ends the hold in d = c + TR * 2^k_T
   (no HALTED row), TOUT 0 -> 1, no anchor (case 5 of isa 7.3.1 in d). [from_c] (plant): d = c + D - 1 *)
let i004 ~from_c =
  on_end (fun v h e ->
      hit
        ((not e) && h.o && clock h && (not h.halted) && h.rows = dur h - (if from_c then 1 else 0) && h.t_1 = h.tr && h.ps_1 = 0
         && cb v 0 "TOUT" = Some 0 && ca v 0 "TOUT" = Some 1 && B11_wait.no_anchor v 0))

(* INIT-005: o = 1, tick units: a delivered tick in c, which does not count; the hold ends in x+1, x the row of the
   TR-th delivered tick in c+1 .. ; TOUT 1 after *)
let i005 =
  on_end (fun v h e -> hit ((not e) && h.o && h.ts && h.tr >= 1 && h.tick_c && h.xrow = Some (v.P.row - 1) && ca v 0 "TOUT" = Some 1))

(* INIT-006: o = 1, TR = 0: the hold ends in c+1 by the timeout; T and PS untouched (equal to c, not both 0) *)
let i006 =
  on_end (fun v h e ->
      hit
        ((not e) && h.o && h.tr = 0 && h.rows = 1 && (h.t_c <> 0 || h.ps_c <> 0) && ca v 0 "T" = Some h.t_c && ca v 0 "PS" = Some h.ps_c
         && ca v 0 "TOUT" = Some 1))

(* INIT-007: the peer edge in the row in which the clock-unit timeout expires (d = c + TR * 2^k_T): the edge wins,
   anchor, TOUT 1 -> 0 *)
let i007 =
  on_end (fun v h e ->
      hit (e && h.o && clock h && (not h.halted) && h.rows = dur h && cb v 0 "TOUT" = Some 1 && ca v 0 "TOUT" = Some 0 && anchor_ok v))

(* the next tick event after an anchor in d: [pend] (d, wanted distance), dropped by a restart, an anchor, a RESET or
   a HALTED row *)
let next_tick f () =
  let t = new_trk () and pend = ref None in
  fun v ->
    step t v;
    let r =
      match !pend with
      | Some (d, k) ->
        if restart v 0 || anchor v 0 || reset_op v 0 || halted_b v 0 then (pend := None; [])
        else if tick v 0 then (pend := None; hit (v.P.row - d = k))
        else []
      | None -> []
    in
    (match t.ended with Some (h, e) -> (match f v h e with Some k -> pend := Some (v.P.row, k) | None -> ()) | None -> ());
    r

(* INIT-008: H >= 4.0: h' = H - 3.0, ACC = p - h' after d, tick 0 in d + ceil(h'); [plant_h]: h' = H *)
let i008 ~plant_h =
  next_tick (fun v _ e ->
      match nco_h_raw v 0 with
      | Some hr when e && hr >= 0x400 && anchor_ok ~plant_h v -> Some (ceil256 (if plant_h then hr else hprime hr))
      | _ -> None)

(* INIT-009: 3.0 <= H < 4.0: h' clamped to 1.0 (ACC = p - 1.0 after d), tick 0 in d+1 *)
let i009 = next_tick (fun v _ e -> match nco_h_raw v 0 with Some hr when e && hr >= 0x300 && hr < 0x400 && anchor_ok v -> Some 1 | _ -> None)

(* INIT-011: the illegal I1 traps in d+1, and no trap in the hold *)
let i011 = on_post (fun v h _ -> hit (trap v 0 && (not h.trap_in) && not h.halted))

(* INIT-012: I1 is a clock-unit timeout WAIT issuing in d+1 = e; it times out in e + D - 1 (D = TR(e) * 2^k_T), and
   the hold lasted at least D rows (a count started in the hold would have expired) *)
let i012 () =
  let t = new_trk () and pend = ref None in
  fun v ->
    step t v;
    let r =
      match !pend with
      | Some (e, d) when retire_x v 0 -> pend := None; hit (v.P.row = e + d - 1 && ca v 0 "TOUT" = Some 1)
      | _ -> []
    in
    (match t.post, word_x v 0 with
     | Some (h, _), Some w when issue_x v 0 && tmo_wait v 0 w && not (tsrc v 0) ->
       let d = g v "TR" lsl Option.value ~default:0 (k_t v 0) in
       if h.rows >= d && not h.halted then pend := Some (v.P.row, d)
     | _ -> ());
    r

(* INIT-013: a STOP in the hold; while HALTED INIT_HOLD stays 1 and T, PS are frozen; after the START the row after
   the refetch is again a hold cycle (I1 refetched into its hold) *)
(* fix 6 (2026-11-23, ruling 87 (d)): [clock_u] false is the plant init013-tick-units (the hold in tick units counted
   too: TR >= 1 kept, "clock units" dropped); the predicate passes true. "TR >= 1" alone gets no red case: an o = 1
   hold with TR 0 expires in the first running cycle after c (isa 4.19), which after a STOP and START is the refetch
   row, so no hold row follows a refetch row and the bin's other conditions already exclude it *)
let i013_w ~clock_u =
  on (fun t v ->
      match t.cur with
      (* fix 5 (review w4-n-pred3-review 2.9, ruling 80): o = 1, clock units, TR >= 1 at c (T and PS count in every running
         hold row, so "frozen while HALTED" is shown) *)
      | Some h
        when h.o && (if clock_u then clock h else h.tr >= 1) && h.stopped && h.frozen && h.halted && h.refetch_row = Some (v.P.row - 1) && hold v 0 && (not (issue v 0))
             && ca v 0 "INIT_HOLD" = Some 1 ->
        P.one
      | _ -> [])

let i013 = i013_w ~clock_u:true

(* INIT-014: INIT executed as a step (the core halts after c), the hold kept while HALTED, a STEP OP, and I1 issues
   after the hold and halts after it *)
(* fix 5 (review w4-n-pred3-review 2.10, ruling 80): STEP 1 as held in c (INIT executed as a step; a STOP in c halts at
   c+1 as well) *)
let i014 = on_post (fun v h _ -> hit (h.step_c && h.halt_c && h.stepped && issue v 0 && halted_a v 0))

(* INIT-015: a switch-MODE OP (labels MODE) or a per-core RESET of core0 (reset) clears INIT_HOLD and the operand
   registers (one of them nonzero before) *)
let i015 =
  on (fun t v ->
      match t.cleared with
      | Some (_, l) ->
        let ops = [ "INIT_HOLD.O"; "INIT_HOLD.P"; "INIT_HOLD.V"; "INIT_HOLD.TR0" ] in
        if List.for_all (fun n -> ca v 0 n = Some 0) ops && List.exists (fun n -> match cb v 0 n with Some x -> x <> 0 | None -> false) ops then [ l ]
        else []
      | None -> [])

(* INIT-019: the peer edge on a vpin without CHECK (SHADOW_A.CHECK[v] 0 as held): the anchor (tick of d suppressed,
   TICKP 0, ACC = p - h').
   The bin's "no claim" part (a wrong claim on a vpin without CHECK) is listed U3, unreachable in W4-W5 (plan 定3: CHECK
   is 0 everywhere and the claim state core0.SHD.k.* is const0 in MAPPING, so a claim on a non-CHECK vpin has no visible
   effect), the way CLS-019's "no shadow event" part is listed (b09_cls.ml); the predicate judges the anchor part only.
   Listing: docs/plans/w4-n-pred5/STATUS.txt (fix 5); this comment added in fix 6 (2026-11-23, review
   docs/plans/w4-n-pred5-review/review.md, INIT-019 row). W6-D2 (2026-12-02, 定3 lifted): the registered INIT-019 is
   i019_d2 below (with the no-claim part); i019 stayed as the plant init019-anchor-only. Round 2 (ruling W6-46 (2)):
   the registered INIT-019 is i019_w ~anchor:true below (the bin as written); i019 is no longer registered or planted *)
let i019 = on_end (fun v h e -> hit (e && (not (cfg_bit v 0 0x18 h.vp)) && anchor_ok v))

(* INIT-021: the peer-edge anchor with TICKP 1 and a case-5 tick due in d: no tick in d, TICKP 0 after *)
let i021 = on_end (fun v _ e -> hit (e && cb v 0 "TICKP" = Some 1 && raw_tick v 0 && (not (tick v 0)) && ca v 0 "TICKP" = Some 0))

(* INIT-022: the peer edge and a host NCO_PER write in d: the restart wins (no tick, ACC 0, TICKP 0 after, where the
   anchor would give p - h' <> 0), tick 0 in d + ceil(P) with P as written *)
let i022 =
  next_tick (fun v _ e ->
      let pa = match ca v 0 (cfgn 0x02), ca v 0 (cfgn 0x03) with Some l, Some h -> Some (max 0x100 ((h lsl 16) lor l)) | _ -> None in
      match pa, nco_p v 0, nco_h_raw v 0 with
      | Some pn, Some p, Some hr
        when e && wcfg v <> None && restart v 0 && (not (tick v 0)) && ca v 0 "ACC" = Some 0 && ca v 0 "TICKP" = Some 0 && p - hprime hr <> 0 ->
        Some (ceil256 pn)
      | _ -> None)

(* INIT-030: o = 1, clock units, HALTED rows in the hold: the timeout ends it after TR * 2^k_T running rows (the
   refetch row counts), T frozen while HALTED; TOUT 1 after *)
let i030 = on_end (fun v h e -> hit ((not e) && h.o && clock h && h.halted && h.frozen && h.run = dur h && ca v 0 "TOUT" = Some 1))

(* INIT-031: a host T_CFG write in a hold row w (o = 1, clock units, TR >= 1) that changes k_T: in w T counts by the
   old k_T; PS 0 before w+1 and T in w+1 counts by the new one (isa 7.8.3); each differs from the other k_T *)
let i031 () =
  let t = new_trk () and pend = ref None in
  fun v ->
    let in_hold = match t.cur with Some h -> h.o && clock h | None -> false in
    step t v;
    let still = in_hold && t.cur <> None in
    let pred k = match cb v 0 "T", cb v 0 "PS" with Some tt, Some ps -> Some (if ps = (1 lsl k) - 1 then tt - 1 else tt) | _ -> None in
    let r =
      match !pend with
      | Some (ko, kn) when still ->
        pend := None;
        hit (cb v 0 "PS" = Some 0 && pred kn = ca v 0 "T" && pred kn <> pred ko)
      | _ -> pend := None; []
    in
    (match wcfg_to v 0 0x01, cfg v 0 0x01 with
     | Some x, Some old when still && (not (bit x 4)) && not (bit old 4) ->
       let ko = old land 0xF and kn = x land 0xF in
       if pred ko = ca v 0 "T" && pred ko <> pred kn then pend := Some (ko, kn)
     | _ -> ());
    r

(* INIT-032: o = 1, TR = 0, the core halted at edge c+1 (a STOP in c): every row up to d HALTED but d, the refetch
   row after the START, where the 1-cycle timeout expires; TOUT 1 after *)
let i032 = on_end (fun v h e -> hit ((not e) && h.o && h.tr = 0 && h.halt_c && h.run = 1 && h.end_refetch && ca v 0 "TOUT" = Some 1))

(* INIT-033: the peer edge first visible in the refetch row after a resume ends the hold there; I1 issues in the next
   row *)
let i033 = on_post (fun v h e -> hit (e && h.end_refetch && h.halted && issue v 0))


(* W6-D2 (2026-12-02; plan 定3 lifted, ruling W6-25; docs/plans/w6-d2/README.md): the U3 bins of INIT with the shadow
   unit, from isa 8.11.3 (L7735-L7835: the peer edge of an INIT on a CHECK vpin is a claim, ICLAIM, L7759-L7790) and
   8.6.3 (steps 2-3, L7317-L7409), on the per-pin state core0.SHD.<p>.K|Y|A and the helpers of B19_shd. INIT-023 (a
   FOLLOW correction in d) has no predicate: OPEN with the note "FOLLOW 不进产品（裁定 93 (2)）" (W6 plan section 1.2;
   FOLLOW_RTL 0 in the product, isa 2.15.3: FOLLOW_EN reads 0; model/bins.txt L216-L221; round 2, was UNREACHABLE).
   INIT-026 (an I2C master at half frequency) has no batch stimulus (docs/plans/w6-d2/README.md). *)
module S = B19_shd
let driven v p = match S.mdb v p with Some m -> m <> S.z | None -> false
let peer v = match cb v 0 "INIT_HOLD.V", cb v 0 "INIT_HOLD.P" with Some vp, Some p when init_end v 0 && edge v vp p -> Some vp | _ -> None
(* an ICLAIM installed on a released pin (md Z) *)
let rel_iclaim () =
  let r = Array.make 4 false in
  fun (v : P.view) f ->
    if v.P.rst then (Array.fill r 0 4 false; false)
    else
      S.pins_any (fun p ->
          let h = r.(p) && S.kb v p = Some S.k_iclaim && f v p in
          if S.ka v p = Some S.k_iclaim && S.kb v p <> Some S.k_iclaim then r.(p) <- S.mdb v p = Some S.z
          else if S.ka v p <> Some S.k_iclaim then r.(p) <- false;
          h)
(* INIT-016: an ICLAIM on a released CHECK vpin, the next event a LEVEL: absorbed (no report), LEVEL installed *)
let i016 () =
  let t = rel_iclaim () in
  fun v -> hit (t v (fun v p -> S.proc v && (match S.mev v p with S.Mlevel _ -> true | _ -> false) && S.quiet v p && S.ka v p = Some S.k_level))
(* INIT-017: an ICLAIM on a released CHECK vpin, then a learn slot start on it: the claim is the slot's change (LRN with
   Y = 1), no ACCEPT, no report *)
let i017 () =
  let t = rel_iclaim () in
  fun v -> hit (t v (fun v p -> S.proc v && S.learn_outb v = Some p && S.ka v p = Some S.k_lrn && S.ya v p = Some 1 && S.quiet v p))
(* INIT-018: the INIT peer edge on a driven CHECK pin with a CLAIM pending: EXTRA err -min(E + 1, 256), NONE (no
   ICLAIM kept) *)
let i018 () v =
  hit
    (S.proc v
     && match peer v, S.e_of v with
     | Some vp, Some e -> S.check v vp && driven v vp && S.kb v vp = Some S.k_claim && S.chg v vp && S.has_ev v vp 2 (S.early_err e) && S.ka v vp = Some S.k_none
     | _ -> false)
(* INIT-019, round 1 (W6-D2): the anchor of a peer edge on a vpin without CHECK while core0's shadow unit checks another
   pin (CHECK <> 0): no claim state and no report on that vpin. The CHECK <> 0 condition is not in the bin and not in
   isa 8.11.3 L7786 / 8.6.2 L7306 (review docs/plans/w6-d2-review/review.md, section 4 R-D2-8; ruling W6-46 (2));
   round 2 keeps it as the plant init019-check-elsewhere and as the red step's predicate (B19_shd.r2 false) *)
let i019_d2 =
  on_end (fun v h e ->
      hit
        (e && (not (cfg_bit v 0 0x18 h.vp)) && anchor_ok v && S.shadow v && (match cfg v 0 0x18 with Some c -> c land 0xF <> 0 | None -> false)
         && (not (S.claimk (S.ka v h.vp))) && S.pevs v h.vp = []))
(* INIT-019, round 2 (ruling W6-46 (2), the bin as written): "INIT on a vpin without CHECK: anchor only, no claim". The
   hold ends by the peer edge on vpin N with CHECK[N] = 0 as held in d (isa 8.11.3 L7786: only CHECK[N] = 1 makes the
   edge an INIT claim; 8.6.2 L7306: the algorithm runs for checked pins only); the anchor applied in d (anchor_ok: tick
   of d suppressed, TICKP 0, ACC = p - h', isa 7.5.6) and no claim and no divergence event on N (K of N not CLAIM or
   ICLAIM after d, no LATE / EXTRA / FW 0x41 of N in d). No condition on the other CHECK bits. [anchor] false: the
   plant init019-anchor-not-judged (the anchor part left out). Limit (W6-46 (2)): the no-claim part cannot be killed
   by a plant on a correct model (a vpin without CHECK never claims there) *)
let i019_w ~anchor =
  on_end (fun v h e ->
      hit (e && (not (cfg_bit v 0 0x18 h.vp)) && ((not anchor) || anchor_ok v) && (not (S.claimk (S.ka v h.vp))) && S.pevs v h.vp = []))
let i019_r2 = if S.r2 then i019_w ~anchor:true else i019_d2
(* INIT-020 (isa 8.9.6, 8.11.3): (0) in an INIT hold (INIT_HOLD 1) a core0 LATE/EXTRA is latched with HALT_ON_DIV: core0
   HALTED, INIT_HOLD still 1; (1) after it the hold ends by its peer edge (hit) *)
let i020 () =
  let d0 = ref false in
  fun (v : P.view) ->
    if v.P.rst then (d0 := false; [])
    else begin
      let r = !d0 && peer v <> None in
      if r then d0 := false;
      (if live v && cb v 0 "INIT_HOLD" = Some 1 && S.written v && halt_on_div v 0 && ca v 0 "RUN" = Some 0 && ca v 0 "INIT_HOLD" = Some 1 then
         match av v "LATCH.KIND", av v "LATCH.CORE" with Some k, Some 0 when k = 1 || k = 2 -> d0 := true | _ -> ());
      hit r
    end
(* INIT-025: the peer edge on a CHECK vpin with an EDGE pending (the change consumed by its window: an ACCEPT, K NONE after, no
   ICLAIM), the anchor (tick of d suppressed, ACC = p - h') and TOUT 0 after *)
let i025 () v =
  hit
    (S.proc v
     && match peer v with
     | Some vp -> S.check v vp && S.kb v vp = Some S.k_edge && S.chg v vp && S.accs v vp <> [] && S.ka v vp = Some S.k_none && anchor_ok v && ca v 0 "TOUT" = Some 0
     | None -> false)
(* INIT-027 / 028 / 029: an ICLAIM pending on a driven CHECK pin and the next event: an EDGE to the claimed level
   (accepted silently: no ACCEPT, no report, NONE); an EDGE to the other level (EXTRA err -min(E + 1, 256), EDGE
   installed); a REL (absorbed: no report, NONE) *)
let ic v p = S.proc v && S.kb v p = Some S.k_iclaim && driven v p
let i027 = S.st (fun v -> List.exists (fun p -> ic v p && (match S.mev v p with S.Medge y -> S.s_of v p = Some y | _ -> false) && S.quiet v p && S.ka v p = Some S.k_none) S.pins)
let i028 =
  S.st (fun v ->
      List.exists
        (fun p ->
           ic v p
           && match S.mev v p, S.e_of v with
           | S.Medge y, Some e -> S.s_of v p <> Some y && S.s_of v p <> None && S.has_ev v p 2 (S.early_err e) && S.ka v p = Some S.k_edge && S.ya v p = Some y
           | _ -> false)
        S.pins)
let i029 = S.st (fun v -> List.exists (fun p -> ic v p && (match S.mev v p with S.Mrel _ -> true | _ -> false) && S.quiet v p && S.ka v p = Some S.k_none) S.pins)
let preds_d2 =
  let s id f = { P.id; cases = P.Single; make = f } in
  S.sw [ s "INIT-016" i016; s "INIT-017" i017; s "INIT-018" i018; s "INIT-019" i019_r2; s "INIT-020" i020; s "INIT-025" i025; s "INIT-027" i027; s "INIT-028" i028; s "INIT-029" i029 ]

let preds_real : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } and l id ls f = { P.id; cases = P.Labels ls; make = f } in
  [ s "INIT-001" i001; l "INIT-002" [ "HIGH"; "LOW"; "vp0"; "vp1"; "vp2"; "vp3"; "missed" ] i002; s "INIT-003" i003; s "INIT-004" (i004 ~from_c:false);
    s "INIT-005" i005; s "INIT-006" i006; s "INIT-007" i007; s "INIT-008" (i008 ~plant_h:false); s "INIT-009" i009; s "INIT-011" i011;
    s "INIT-012" i012; s "INIT-013" i013; s "INIT-014" i014; l "INIT-015" [ "MODE"; "reset" ] i015; s "INIT-021" i021;
    s "INIT-022" i022; s "INIT-030" i030; s "INIT-031" i031; s "INIT-032" i032; s "INIT-033" i033 ]

(* batch 3 (test first): Pv2.stub preds_real in the red run r2 (commit 417d531), the real predicates from then on *)
let preds = preds_real @ preds_d2

(* ---- stimuli: core0 only; the program from counter 256, then the configuration writes and the switch-MODE OP to
   SHADOW while HALTED, one per counter; START at [s] (unless [go] false). V by bit ranges [vf]. Default NCO: none
   written (P = 1.0, H = 0); [nco10]: P = 10.0, H = 7.0 (h' = 4.0, ACC = 0x600 after an anchor, tick 0 in d + 4).
   START in s: refetch s+1, PC k issues in s+2+k while all are 1-cycle. ---- *)
let vf l c = List.fold_left (fun a (b, f, u) -> if c >= f && c < u then a lor (1 lsl b) else a) 0 l
let inf = 1_000_000
let nco10 = [ B.wcfg 0 0x02 0x0A00; B.wcfg 0 0x04 0x0700 ]

let ist ?(vs = []) ?(len = 360) ?(s = 300) ?(cfg = []) ?(go = true) ws extra =
  stim ~len ~vs:(vf vs) (prog 0 0 256 ws @ seq (256 + List.length ws) (cfg @ [ B.ctrl 0 6 ]) @ (if go then [ (s, B.ctrl 0 1) ] else []) @ extra)

let nop = 0x2500
let park = 0x6500
let delay = 0x6520

(* init-a: INIT vp0 HIGH (c 302, V0 rises 310: d 310), INIT vp1 LOW (c 311, V1 falls 320), INIT vp2 HIGH (c 321, V2
   rises 330), INIT vp3 LOW (c 331, V3 falls 340), NOP 341; VPIN_IN 0x3210; tick 0 of the first anchor in 314 *)
let s_a =
  ist ~cfg:(nco10 @ [ B.wcfg 0 0x11 0x3210 ]) ~vs:[ (0, 310, inf); (1, 2, 320); (2, 330, inf); (3, 2, 340) ] [ 0xD304; 0xD301; 0xD306; 0xD303; nop; park ] []

(* init-m: INIT vp0 HIGH in c 302 with V0 rising in 302 (the edge in c): the hold continues in 303; V0 falls 310,
   rises 315 *)
let s_m = ist ~cfg:nco10 ~vs:[ (0, 302, 310); (0, 315, inf) ] [ 0xD304; nop; park ] []

(* init-b: LDI TR,#2; DELAY (e 303, timeout 304: TOUT 1); INIT vp0 HIGH, o = 0 (c 305); V0 rises 315: d 315 *)
let s_b = ist ~cfg:nco10 ~vs:[ (0, 315, inf) ] [ 0x9002; delay; 0xD304; nop; park ] []

(* init-c: k_T 1; LDI TR,#5; INIT vp0 HIGH, TR (c 303); no edge: d = 303 + 10 = 313, TOUT 1; ticks 310, 320 *)
let s_c = ist ~cfg:(nco10 @ [ B.wcfg 0 0x01 0x0001 ]) [ 0x9005; 0xD30C; nop; park ] []

(* init-d: T_SRC 1, k_T 0, P = 1.0 (a delivered tick in every running row); LDI TR,#3; INIT vp0 HIGH, TR (c 303, a
   tick in c); ticks 304, 305, 306 = x: d 307 *)
let s_d = ist ~cfg:[ B.wcfg 0 0x01 0x0010 ] [ 0x9003; 0xD30C; nop; park ] []

(* init-e: k_T 2; LDI TR,#1; DELAY (e 303, D 4, timeout 306: T 1, PS 3 kept); LDI TR,#0 (307); INIT vp0 HIGH, TR (c
   308): d 309, T and PS untouched *)
let s_e = ist ~cfg:[ B.wcfg 0 0x01 0x0002 ] [ 0x9001; delay; 0x9000; 0xD30C; nop; park ] []

(* init-f: LDI TR,#2; DELAY (timeout 304: TOUT 1); LDI TR,#4 (305); INIT vp0 HIGH, TR (c 306): the timeout and V0
   rising both in 310 *)
let s_f = ist ~cfg:nco10 ~vs:[ (0, 310, inf) ] [ 0x9002; delay; 0x9004; 0xD30C; nop; park ] []

(* init-g: P = 10.0, H = 3.5; INIT vp0 HIGH (c 302), V0 rises 306: ACC = 0x900 after, tick 0 in 307 *)
let s_g = ist ~cfg:[ B.wcfg 0 0x02 0x0A00; B.wcfg 0 0x04 0x0380 ] ~vs:[ (0, 306, inf) ] [ 0xD304; nop; park ] []

(* init-h: INIT vp0 HIGH (c 302), I1 = 0xFFFF; V0 rises 306: the trap in 307 *)
let s_h = ist ~cfg:nco10 ~vs:[ (0, 306, inf) ] [ 0xD304; 0xFFFF ] []

(* init-i: LDI TR,#3; INIT vp0 HIGH (c 303); V0 rises 308 (d); I1 = DELAY issues 309, times out 311 *)
let s_i = ist ~cfg:nco10 ~vs:[ (0, 308, inf) ] [ 0x9003; 0xD304; delay; nop; park ] []

(* init-j: LDI TR,#20; INIT vp0 HIGH, TR (c 303); STOP 308, START 315: refetch 316, 317 a hold row again; V0 rises 320 *)
let s_j = ist ~cfg:nco10 ~vs:[ (0, 320, inf) ] [ 0x9014; 0xD30C; nop; park ] [ (308, B.ctrl 0 2); (315, B.ctrl 0 1) ]

(* init-k: LDI TR,#10; INIT vp0 HIGH, TR (c 303); STOP 306, START 312: running rows 304-306, 313-319: d 319 *)
let s_k = ist ~cfg:nco10 [ 0x900A; 0xD30C; nop; park ] [ (306, B.ctrl 0 2); (312, B.ctrl 0 1) ]

(* init-l: LDI TR,#0; INIT vp0 HIGH, TR (c 303) with a STOP in 303; START 310: refetch 311 = d, I1 312 *)
let s_l = ist ~cfg:nco10 [ 0x9000; 0xD30C; nop; park ] [ (303, B.ctrl 0 2); (310, B.ctrl 0 1) ]

(* init-r2: INIT vp0 HIGH (c 302); STOP 305, START 310; V0 rises 311 (the refetch row): d 311, I1 312 *)
let s_r2 = ist ~cfg:nco10 ~vs:[ (0, 311, inf) ] [ 0xD304; nop; park ] [ (305, B.ctrl 0 2); (310, B.ctrl 0 1) ]

(* init-n: STEP 300 (INIT vp0 HIGH retires 302, halts after); STEP 310 (refetch 311); V0 rises 315: d 315, I1 316 *)
let s_n = ist ~go:false ~cfg:nco10 ~vs:[ (0, 315, inf) ] [ 0xD304; nop; park ] [ (300, B.ctrl 0 3); (310, B.ctrl 0 3) ]

(* init-o: LDI TR,#9; INIT vp0 HIGH, TR (c 303); STOP 306; switch-MODE OP to DRIVE 309 *)
let s_o = ist ~cfg:nco10 [ 0x9009; 0xD30C; nop; park ] [ (306, B.ctrl 0 2); (309, B.ctrl 0 5) ]

(* init-p: the same program; per-core RESET of core0 in 306 (a hold row) *)
let s_p = ist ~cfg:nco10 [ 0x9009; 0xD30C; nop; park ] [ (306, B.ctrl 0 4) ]

(* init-q: P = 4.0, H = 7.0; INIT vp0 HIGH (c 302); ticks 304, 308 (TICKP 1), V0 rises 312, where a tick is due *)
let s_q = ist ~cfg:[ B.wcfg 0 0x02 0x0400; B.wcfg 0 0x04 0x0700 ] ~vs:[ (0, 312, inf) ] [ 0xD304; nop; park ] []

(* init-r: INIT vp0 HIGH (c 302); V0 rises 306 and a host NCO_PER_L 0x0A00 in 306: tick 0 in 316 *)
let s_r = ist ~cfg:nco10 ~vs:[ (0, 306, inf) ] [ 0xD304; nop; park ] [ (306, B.wcfg 0 0x02 0x0A00) ]

(* init-s: k_T 2; LDI TR,#10; INIT vp0 HIGH, TR (c 303): T 10, PS 0 after; PS 1, 2, 3 after 304-306, PS 0 and T 9
   after 307; host T_CFG 0 in 308 (PS 0 before: k_T 2 keeps T 9, k_T 0 would give 8); 309: PS 0, T 8 *)
let s_s = ist ~cfg:(nco10 @ [ B.wcfg 0 0x01 0x0002 ]) [ 0x900A; 0xD30C; nop; park ] [ (308, B.wcfg 0 0x01 0x0000) ]

(* fix 5 (2026-11-23; review docs/plans/w4-n-pred3-review/review.md 2.9, 2.10, ruling 80), the review's situations:
   init-t (INIT-013 with o = 0): init-j with INIT vp0 HIGH (0xD304, o = 0) in place of 0xD30C: T and PS do not count in
   an o = 0 hold, so "frozen while HALTED" holds trivially; the old reading counted 317.
   init-u (INIT-014 with a STOP in c): init-l with a STEP in 310 in place of the START: INIT (c 303) halts by the STOP of
   303, not as a step; the hold ends in the refetch row 311 (TR 0), I1 issues in 312 and halts after it (the STEP); the
   old reading counted 312 *)
let s_t = ist ~cfg:nco10 ~vs:[ (0, 320, inf) ] [ 0x9014; 0xD304; nop; park ] [ (308, B.ctrl 0 2); (315, B.ctrl 0 1) ]
let s_u = ist ~cfg:nco10 [ 0x9000; 0xD30C; nop; park ] [ (303, B.ctrl 0 2); (310, B.ctrl 0 3) ]

(* fix 6 (2026-11-23, ruling 87 (d)): init-v (INIT-013 "clock units"): init-j in tick units: T_CFG 0x0010 (T_SRC 1, k_T
   0) and P = 100.0 (NCO_PER_L 0x6400; no tick before counter 400, so T and PS do not change); LDI TR,#20; INIT vp0
   HIGH, TR (c 303); STOP 308, START 315: refetch 316, 317 a hold row again; V0 rises 320. Every condition of the bin
   holds but clock units, so the predicate does not count it; the plant init013-tick-units counts 317 *)
let s_v = ist ~cfg:[ B.wcfg 0 0x02 0x6400; B.wcfg 0 0x01 0x0010 ] ~vs:[ (0, 320, inf) ] [ 0x9014; 0xD30C; nop; park ] [ (308, B.ctrl 0 2); (315, B.ctrl 0 1) ]

let stims =
  [ ("init-a", s_a); ("init-m", s_m); ("init-b", s_b); ("init-c", s_c); ("init-d", s_d); ("init-e", s_e); ("init-f", s_f); ("init-g", s_g);
    ("init-h", s_h); ("init-i", s_i); ("init-j", s_j); ("init-k", s_k); ("init-l", s_l); ("init-r2", s_r2); ("init-n", s_n); ("init-o", s_o);
    ("init-p", s_p); ("init-q", s_q); ("init-r", s_r); ("init-s", s_s); ("init-t", s_t); ("init-u", s_u); ("init-v", s_v) ]
  (* W6-D2 (2026-12-02): the shadow stimuli of test/lockstep/shd and lrn (sets shd, u3), built in B19_shd *)
  @ List.map S.pair [ S.s1_init_claim; S.u3_init017; S.u3_init018; S.u3_init019; S.u3_init020; S.u3_init025; S.u3_init028; S.u3_init029 ]

(* every row below is written from the isa and the stimulus comments above, before any run *)
let expects : P.expect list =
  let f c = P.First (row c) in
  [ ex "init-a" "INIT-001" "-" (f 311); ex "init-a" "INIT-002" "HIGH" (f 310); ex "init-a" "INIT-002" "LOW" (f 320); ex "init-a" "INIT-002" "vp0" (f 310);
    ex "init-a" "INIT-002" "vp1" (f 320); ex "init-a" "INIT-002" "vp2" (f 330); ex "init-a" "INIT-002" "vp3" (f 340); ex "init-a" "INIT-008" "-" (f 314);
    ex "init-a" "INIT-019" "-" (f 310) (* W6-D2 round 2 (ruling W6-46 (2)): restored to the W4 row. init-a's INIT vp0 has
      CHECK[0] = 0, its peer edge in d = 310 is anchored (INIT-008 f 314: tick 0 at d + 4) and a vpin without CHECK
      forms no claim (isa 8.11.3 L7786 "if CHECK[N] = 1 ... it becomes an INIT claim"; 8.6.2 L7306 runs the algorithm
      for checked pins only): the bin "anchor only, no claim" holds in 310 whatever the other CHECK bits are. Measured:
      run r3cd PLANT-DIFF (raw/r3cd-20261202085052.txt L2066), the anchor-only reading hits init-a first in row 313 = row
      310. Round 1's Never followed reading R-D2-8 (some CHECK bit set), withdrawn by W6-46 (2) *); ex "init-m" "INIT-002" "missed" (f 303); ex "init-b" "INIT-003" "-" (f 315); ex "init-c" "INIT-004" "-" (f 313);
    ex "init-d" "INIT-005" "-" (f 307); ex "init-e" "INIT-006" "-" (f 309); ex "init-f" "INIT-007" "-" (f 310); ex "init-g" "INIT-009" "-" (f 307);
    ex "init-h" "INIT-011" "-" (f 307); ex "init-i" "INIT-012" "-" (f 311); ex "init-j" "INIT-013" "-" (f 317); ex "init-k" "INIT-030" "-" (f 319);
    ex "init-l" "INIT-032" "-" (f 311); ex "init-r2" "INIT-033" "-" (f 312); ex "init-n" "INIT-014" "-" (f 316); ex "init-o" "INIT-015" "MODE" (f 309);
    ex "init-p" "INIT-015" "reset" (f 306); ex "init-q" "INIT-021" "-" (f 312); ex "init-r" "INIT-022" "-" (f 316); ex "init-s" "INIT-031" "-" (f 309);
    (* fix 5 (2026-11-23; review 2.8-2.10, ruling 80), written before the predicates were changed (red on the old ones:
       INIT-002 HIGH and vp0 first in 310 of init-f, an o = 1 hold whose TR timeout expires in the edge row; INIT-013
       first in 317 of init-t; INIT-014 first in 312 of init-u) *)
    ex "init-f" "INIT-002" "HIGH" P.Never; ex "init-f" "INIT-002" "vp0" P.Never; ex "init-t" "INIT-013" "-" P.Never; ex "init-u" "INIT-014" "-" P.Never;
    (* fix 6 (2026-11-23, ruling 87 (d)): init-v, the red case of INIT-013 "clock units" (green on the predicate, red on
       the plant init013-tick-units, prediction below) *)
    ex "init-v" "INIT-013" "-" P.Never;
    (* W6-D2 round 2 (ruling W6-46 (2)), written before the run: init-r's peer edge in d = 306 (INIT vp0, CHECK 0) comes
       with a host NCO_PER_L write in 306, the restart wins (isa 7.6; INIT-022 f 316): ACC 0 after, not p - h' = 0x600,
       so the anchor is not applied and INIT-019 ("anchor only") is not hit; the red case of the plant
       init019-anchor-not-judged *)
    ex "init-r" "INIT-019" "-" P.Never ]
  (* W6-D2 (2026-12-02), written before the run from the case comments of test/lockstep/shd/shdset.ml (init-claim) and
     lrn/lrnset.ml (u3): offsets of B19_shd's layout; s1-init-claim: ICLAIM at 6 absorbed by the LEVEL of SETX at 7, and
     the ICLAIM of 21 (driven pin) matched by SETV vp0=1 at 22 *)
  @ (let e x bin k = ex x.S.lname bin "-" (S.fk x k) in
     [ e S.s1_init_claim "INIT-016" 7; e S.u3_init017 "INIT-017" 6; e S.u3_init018 "INIT-018" 14; e S.u3_init019 "INIT-019" 5; e S.u3_init020 "INIT-020" 16;
       e S.u3_init025 "INIT-025" 11; e S.s1_init_claim "INIT-027" 22; e S.u3_init028 "INIT-028" 12; e S.u3_init029 "INIT-029" 12;
       ex S.u3_init029.S.lname "INIT-028" "-" P.Never; ex S.u3_init028.S.lname "INIT-029" "-" P.Never ])

let plants : P.plant list =
  [ { P.plant = "init004-timeout-from-c"; target = "INIT-004"; wrong = i004 ~from_c:true };
    { P.plant = "init008-h-not-subtracted"; target = "INIT-008"; wrong = i008 ~plant_h:true };
    (* fix 6 (ruling 87 (d)): INIT-013 without "clock units" (tick units counted too); killed by init-v *)
    { P.plant = "init013-tick-units"; target = "INIT-013"; wrong = i013_w ~clock_u:false };
    (* W6-D2 round 2 (ruling W6-46 (2)): the round-1 plant init019-anchor-only (the W4 predicate i019, without the
       no-claim part) is replaced by the two plants below. Against the round-2 predicate it differs only where a vpin
       without CHECK claims or reports, which a correct model never does (isa 8.6.2 L7306), so no expectation can kill
       it; W6-46 (2) records the no-claim part as a limit. In round 1 it died by the added CHECK <> 0 condition, not by
       the clause it was named for (review section 1, INIT-019 row). init019-check-elsewhere: the round-1 predicate
       (CHECK <> 0 elsewhere required), killed by init-a f 310 (CHECK 0 everywhere). init019-anchor-not-judged: the
       anchor part left out, killed by init-r Never (restart wins, no anchor) *)
    { P.plant = "init019-check-elsewhere"; target = "INIT-019"; wrong = i019_d2 };
    { P.plant = "init019-anchor-not-judged"; target = "INIT-019"; wrong = i019_w ~anchor:false } ]

(* stated before the run (plan 定19): with the timeout counted from c the plant waits for d = c + D - 1 = 312 and
   never hits; with h' = H the ACC check (0xA00 - 0x700) fails, never a hit *)
let predict =
  [ pr "init004-timeout-from-c" "init-c" "INIT-004" "-" (Some (row 313)) None; pr "init008-h-not-subtracted" "init-a" "INIT-008" "-" (Some (row 314)) None;
    (* fix 6, stated before the run: in init-v the plant counts the row after the refetch, 317, as in init-j *)
    pr "init013-tick-units" "init-v" "INIT-013" "-" None (Some (row 317));
    (* W6-D2 round 2, stated before the run: the round-1 predicate needs some CHECK bit set and misses init-a's anchor in
       310 (CHECK 0 everywhere); without the anchor part the plant hits init-r's peer edge in 306, where the restart wins *)
    pr "init019-check-elsewhere" "init-a" "INIT-019" "-" (Some (row 310)) None;
    pr "init019-anchor-not-judged" "init-r" "INIT-019" "-" None (Some (row 306)) ]

let batch : P.batch = { P.batch = "b15-init"; preds; stims; expects; plants }
