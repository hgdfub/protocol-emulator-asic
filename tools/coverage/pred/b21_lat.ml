(* Batch b21-lat: SIM bins of area LAT (W6-D2, role 己, 2026-12-02; contract tools/coverage/pred/README.md P.3-P.6).
   Written from isa 8.9 (divergence latch, counter, ATTN, TRIG_OUT, halt, clear; L7492-L7601), 8.6.4 (report fields,
   L7410-L7425), 8.8 (ASSERT and FW divergences, L7469-L7491), 4.21 / 3.14 (trap, STOP) and 8.10.2 (ldrop), without the
   model's code. Exports: LATCH.KIND|CYCLE|CORE|PC|VPIN|EXPECTED|OBSERVED|ERR|CODE, DIVCNT, TP0, TP1 (MAPPING.md); the
   events of the row (outputs.events). ATTN is "latch not empty" (L1154, L7546-L7556); TRIG_OUT = TP0 | TP1 as held.
   LAT-022 (n(c) after the 32-bit counter wrapped: 2^32 cycles) has no predicate: it is FORMAL (model/bins-reclass.tsv
   row LAT-022, owner 2026-11-28, ruling 93 (6); tools/coverage/README.md C.14), closed by a proof receipt; round 1
   wrote UNREACHABLE, corrected in round 2 (review docs/plans/w6-d2-review/review.md section 2;
   docs/plans/w6-d2/README.md). *)
open Modelrun_model
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2
open B19_shd

let lget v n = la v n
let ev_kind (e : Model.latch) = e.Model.kind
let is_fwa (e : Model.latch) = e.Model.kind = 3 && e.Model.code < 0x40
let is_trap (e : Model.latch) = e.Model.kind = 3 && e.Model.code = 0x40

(* the latch priority of isa 8.9.3 (L7529-L7540), written independently of the model's event order (a stable sort:
   equal keys keep the model's order, e.g. steps 1-2 before steps 3-4 on one pin): lower core first; within core0 the
   pin events before the instruction event, by vpin, LATE/EXTRA before 0x41 *)
let key (e : Model.latch) = (e.Model.lcore, (if pin_ev e then 0 else 1), (if pin_ev e then e.Model.lvpin else 0), if e.Model.kind = 3 then 1 else 0)
let by_prio v = List.stable_sort (fun a b -> compare (key a) (key b)) (events v)
let first v = match by_prio v with e :: _ -> Some e | [] -> None
(* the latch after this row holds event e (kind, core, vpin, code, err) *)
let holds v (e : Model.latch) =
  lget v "KIND" = Some e.Model.kind && lget v "CORE" = Some e.Model.lcore && lget v "VPIN" = Some e.Model.lvpin && lget v "CODE" = Some e.Model.code
  && (match lget v "ERR" with Some x -> e9 x = e9 e.Model.err | None -> false)
let divcnt v = (bv v "DIVCNT", av v "DIVCNT")
let counts v n = match divcnt v with Some a, Some b -> b = min 255 (a + n) | _ -> false
let ne = List.length

(* LAT-001 (isa 8.9.2 L7499-L7528, 8.6.4): the latch written with a LATE of core0 pin p: kind 1, core 0, cycle n(c) =
   CYCLE as held, PC as held, vpin p, expected Y, observed s, err min(L + 1, 255), code 0 *)
let lat001 =
  st (fun v ->
      live v && written v
      && match first v, l_of v with
      | Some e, Some l when e.Model.kind = 1 && e.Model.lcore = 0 ->
        let p = e.Model.lvpin in
        lget v "KIND" = Some 1 && lget v "CORE" = Some 0 && lget v "CYCLE" = bv v "CYCLE" && lget v "PC" = cb v 0 "PC" && lget v "VPIN" = Some p
        && lget v "EXPECTED" = yb v p && lget v "OBSERVED" = s_of v p && (match lget v "ERR" with Some x -> e9 x = late_err l | None -> false) && lget v "CODE" = Some 0
      | _ -> false)
(* LAT-002: an EXTRA (kind 2): expected = not s, observed s, cycle, PC, vpin, code 0, err as the event's *)
let lat002 =
  st (fun v ->
      live v && written v
      && match first v with
      | Some e when e.Model.kind = 2 && e.Model.lcore = 0 ->
        let p = e.Model.lvpin in
        holds v e && lget v "CYCLE" = bv v "CYCLE" && lget v "PC" = cb v 0 "PC" && lget v "OBSERVED" = s_of v p
        && lget v "EXPECTED" = Option.map (fun s -> 1 - s) (s_of v p) && lget v "CODE" = Some 0
      | _ -> false)
(* LAT-003, cases core0..core2 (isa 8.8, 8.9.2): an FW ASSERT entry of core i: kind 3, code {00, k} with k the ASSERT's
   #k (word bits 5:0), PC of the ASSERT, vpin 0, err 0 *)
let lat003 () v =
  if not (live v && written v) then []
  else
    match first v with
    | Some e when is_fwa e ->
      let i = e.Model.lcore in
      (match word v i with
       | Some w when is_assert w && lget v "CODE" = Some (w land 0x3F) && lget v "CORE" = Some i && lget v "KIND" = Some 3 && lget v "PC" = cb v i "PC" && lget v "VPIN" = Some 0
                     && lget v "ERR" = Some 0 && lget v "CYCLE" = bv v "CYCLE" -> [ sp "core%d" i ]
       | _ -> [])
    | _ -> []
(* LAT-004, cases core0..core2 (isa 4.21, 8.9.2): an FW 0x40 trap entry of core i: code 0x40, PC = the illegal word's
   address (PC as held in the trap row) *)
let lat004 () v =
  if not (live v && written v) then []
  else
    match first v with
    | Some e when is_trap e ->
      let i = e.Model.lcore in
      if trap v i && lget v "CODE" = Some 0x40 && lget v "CORE" = Some i && lget v "KIND" = Some 3 && lget v "PC" = cb v i "PC" && lget v "CYCLE" = bv v "CYCLE" then [ sp "core%d" i ] else []
    | _ -> []
(* LAT-005 (isa 8.6.4): an FW 0x41 entry of pin p: expected = the new predicted level (EDGE(y)/LEVEL(y): y; REL or a
   learn slot: 0), observed s, vpin p, PC, cycle *)
let lat005 =
  st (fun v ->
      live v && written v
      && match first v with
      | Some e when e.Model.kind = 3 && e.Model.code = 0x41 && e.Model.lcore = 0 ->
        let p = e.Model.lvpin in
        let exp = match mev v p with Medge y | Mlevel y -> Some y | Mrel _ -> Some 0 | Mnone -> if learn_outb v = Some p || lrn_start v p then Some 0 else None in
        exp <> None && lget v "EXPECTED" = exp && lget v "OBSERVED" = s_of v p && lget v "VPIN" = Some p && lget v "PC" = cb v 0 "PC" && lget v "CYCLE" = bv v "CYCLE"
      | _ -> false)
(* LAT-006 (isa 8.9.3): a latch write in a row with events of two or more cores: the lowest core's event (plant
   ~highest: the highest core's) *)
let lat006 ?(highest = false) () =
  st (fun v ->
      live v && written v
      && let cs = uniq (List.map (fun (e : Model.latch) -> e.Model.lcore) (events v)) in
      ne cs >= 2 && lget v "CORE" = Some (if highest then List.fold_left max 0 cs else List.fold_left min 3 cs)) ()
(* LAT-007 (isa 8.9.3): latch writes taking the first event of the priority above, in rows with (0) pin events of core0
   on two vpins, (1) a LATE/EXTRA and a 0x41 on one vpin, (2) a core0 pin event and a core0 instruction event *)
let lat007 =
  parts 3 (fun v ->
      if not (live v && written v) then []
      else
        match first v with
        | Some e when holds v e ->
          let pe = core0_pevs v in
          let vps = uniq (List.map (fun (x : Model.latch) -> x.Model.lvpin) pe) in
          at (ne vps >= 2) 0
          @ at (List.exists (fun p -> les v p <> [] && fw41s v p <> []) pins) 1
          @ at (pe <> [] && List.exists (fun (x : Model.latch) -> x.Model.lcore = 0 && not (pin_ev x)) (events v)) 2
        | _ -> [])
(* LAT-008 (isa 8.9.3-8.9.4): a non-empty latch, no clear OP, events in the row: latch unchanged, counter + n
   (saturating) (plant ~extra: counter + n + 1) *)
let lat008 ?(extra = 0) () =
  st (fun v -> live v && attn v && (not (clear_op v)) && events v <> [] && unchanged_latch v && counts v (ne (events v) + extra)) ()
(* LAT-009 (isa 8.9.4): (0) a row with two or more events: counter + n; (1) a row whose events take the counter past
   255: 255 *)
let lat009 =
  parts 2 (fun v ->
      let n = ne (events v) in
      if not (live v && n >= 1 && not (clear_op v)) then []
      else
        match divcnt v with
        | Some a, Some b -> at (n >= 2 && b = a + n && a + n <= 255) 0 @ at (a + n > 255 && b = 255) 1
        | _ -> [])
(* LAT-010 (isa 8.9.7 L7585-L7594): a clear OP in h with the latch full and no event in h: latch and counter empty after *)
let lat010 = st (fun v -> live v && clear_op v && attn v && events v = [] && lget v "KIND" = Some 0 && av v "DIVCNT" = Some 0)
(* LAT-011: a clear OP in h with events in h: the latch takes the first event by priority, counter = n *)
let lat011 = st (fun v -> live v && clear_op v && events v <> [] && (match first v with Some e -> holds v e | None -> false) && av v "DIVCNT" = Some (min 255 (ne (events v))))
(* LAT-012 (L7552-L7556): a clear in h (ATTN high in h), an event in h + 1: ATTN low in h + 1 (latch empty as held) and
   high again after it *)
let lat012 () =
  let prev = ref false in
  fun (v : P.view) ->
    if v.P.rst then (prev := false; [])
    else begin
      let r = !prev && live v && (not (attn v)) && events v <> [] && (match lget v "KIND" with Some k -> k <> 0 | None -> false) in
      prev := live v && clear_op v && attn v;
      hit r
    end
(* LAT-013 to LAT-015 (isa 8.9.5 L7546-L7566): w(c) = a latch write in c, g(c) = TRIG_OUT as held in c *)
let trig_hist f () =
  let h = ref [] in
  fun (v : P.view) ->
    if v.P.rst then (h := []; [])
    else if not (live v) then []
    else begin
      h := (written v, trig v, clear_op v) :: !h;
      if List.length !h > 6 then h := List.filteri (fun i _ -> i < 6) !h;
      hit (f (List.rev !h))
    end
let rec last n l = if List.length l <= n then l else last n (List.tl l)
(* LAT-013: a write in c, none in c+1, c+2: TRIG_OUT low in c, high in c+1 and c+2, low in c+3 (hit in c+3) *)
let lat013 = trig_hist (fun l -> match last 4 l with [ (true, false, _); (false, true, _); (false, true, _); (_, false, _) ] -> true | _ -> false)
(* LAT-014: writes in c and c+3, none between: high c+1, c+2, low c+3, high c+4 (hit in c+4) *)
let lat014 = trig_hist (fun l -> match last 5 l with [ (true, _, _); (false, true, _); (false, true, _); (true, false, _); (_, true, _) ] -> true | _ -> false)
(* LAT-015: a write in c, a clear and a write in c+1, none in c+2, c+3: low in c, high c+1 .. c+3, low c+4 (hit in
   c+4) *)
let lat015 =
  trig_hist (fun l -> match last 5 l with [ (true, false, _); (true, true, true); (false, true, _); (false, true, _); (_, false, _) ] -> true | _ -> false)
(* LAT-016 (isa 8.9.6 L7571-L7584): a failing ASSERT of core i with HALT_ON_DIV[i], its entry latched: retired, HALTED
   after, PC = n1 *)
let fwa_of v i = List.exists (fun (e : Model.latch) -> is_fwa e && e.Model.lcore = i) (events v)
let assert_ret v i = match wret v i with Some w -> is_assert w && fwa_of v i | None -> false
let lat016 =
  st (fun v ->
      live v && written v
      && List.exists
        (fun i -> assert_ret v i && halt_on_div v i && (match first v with Some e -> is_fwa e && e.Model.lcore = i && holds v e | None -> false) && ca v i "RUN" = Some 0 && ca v i "PC" = n1 v i)
        cores)
(* LAT-017: HALT_ON_DIV[0], a core0 pin event latched: (0) a word retiring in d completes: HALTED, PC = n1; (1) a
   stalled word is abandoned: HALTED, PC kept *)
let lat017 =
  parts 2 (fun v ->
      if not (live v && written v && halt_on_div v 0) then []
      else
        match first v with
        | Some e when pin_ev e && holds v e && ca v 0 "RUN" = Some 0 ->
          at (retire_x v 0 && ca v 0 "PC" = n1 v 0) 0 @ at (stall v 0 && (not (retire v 0)) && ca v 0 "PC" = cb v 0 "PC" && cb v 0 "PC" <> None) 1
        | _ -> [])
(* LAT-018: a failing ASSERT of core i with HALT_ON_DIV[i] while the latch is full (no clear): counted, not latched,
   no halt *)
let lat018 =
  st (fun v -> live v && attn v && (not (clear_op v)) && unchanged_latch v && List.exists (fun i -> assert_ret v i && halt_on_div v i && ca v i "RUN" <> Some 0 && ca v i "RUN" <> None) cores && counts v (ne (events v)))
(* LAT-019: HALT_ON_DIV only on another core: the failing ASSERT of core i latched, core i not halted *)
let lat019 =
  st (fun v ->
      live v && written v
      && List.exists
        (fun i ->
           assert_ret v i && (not (halt_on_div v i)) && List.exists (fun j -> j <> i && halt_on_div v j) cores
           && (match first v with Some e -> is_fwa e && e.Model.lcore = i && holds v e | None -> false) && ca v i "RUN" <> Some 0 && ca v i "RUN" <> None)
        cores)
(* LAT-020: a trap of core0 and a core0 pin event in one row, HALT_ON_DIV[0], latch empty: both counted, the latch
   takes the pin event, core0 HALTED *)
let lat020 =
  st (fun v ->
      live v && lget v "KIND" <> None && lb v "KIND" = Some 0 && halt_on_div v 0 && trap v 0
      && List.exists (fun (e : Model.latch) -> is_trap e && e.Model.lcore = 0) (events v)
      && core0_pevs v <> [] && counts v (ne (events v)) && ne (events v) >= 2
      && (match first v with Some e -> pin_ev e && holds v e | None -> false) && ca v 0 "RUN" = Some 0)
(* LAT-021 (isa 8.9.7): a clear OP with no event: per-pin K and Y kept (a pending pin among them), ILL of every core,
   OP_REJ kept; TP1 after = TP0 before and TP0 after 0 (a write-free row); before it some ILL 1, OP_REJ 1 and TP0 or TP1
   1 *)
let lat021 =
  st (fun v ->
      live v && clear_op v && events v = []
      && List.for_all (fun p -> ka v p = kb v p && ya v p = yb v p) pins && List.exists (fun p -> pending (kb v p) || claimk (kb v p)) pins
      && List.for_all (fun i -> cb v i "ILL" <> None && cb v i "ILL" = ca v i "ILL") cores && List.exists (fun i -> cb v i "ILL" = Some 1) cores
      && bv v "OP_REJ" = Some 1 && av v "OP_REJ" = Some 1 && av v "TP1" = bv v "TP0" && av v "TP0" = Some 0 && trig v)
(* LAT-023 (isa 8.10.2, 8.6.3 ldrop): a learn slot start and a model event on pin p, nothing pending, the latch
   written with the 0x41: expected = the level of the event taken (REL: 0), observed s, err -3, vpin p *)
let lat023 =
  st (fun v ->
      proc v && written v
      && List.exists
        (fun p ->
           learn_outb v = Some p && kb v p = Some k_none
           && (match mev v p with
               | Medge y | Mlevel y -> lget v "EXPECTED" = Some y
               | Mrel _ -> lget v "EXPECTED" = Some 0
               | Mnone -> false)
           && lget v "KIND" = Some 3 && lget v "CODE" = Some 0x41 && lget v "VPIN" = Some p && lget v "OBSERVED" = s_of v p
           && match lget v "ERR" with Some x -> e9 x = e9 (-3) | None -> false)
        pins)

let preds_real : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } and l id ls f = { P.id; cases = P.Labels ls; make = f } in
  let cl = [ "core0"; "core1"; "core2" ] in
  [ s "LAT-001" lat001; s "LAT-002" lat002; l "LAT-003" cl lat003; l "LAT-004" cl lat004; s "LAT-005" lat005; s "LAT-006" (lat006 ~highest:false);
    s "LAT-007" lat007; s "LAT-008" (lat008 ~extra:0); s "LAT-009" lat009; s "LAT-010" lat010; s "LAT-011" lat011; s "LAT-012" lat012;
    s "LAT-013" lat013; s "LAT-014" lat014; s "LAT-015" lat015; s "LAT-016" lat016; s "LAT-017" lat017; s "LAT-018" lat018; s "LAT-019" lat019;
    s "LAT-020" lat020; s "LAT-021" lat021; s "LAT-023" lat023 ]
let preds = sw preds_real

(* new stimuli (layout of b19_shd.ml) *)
(* DRIVE; core k (k = 0, 1, 2) runs FAIL #(k+1), NOP, NOP, an illegal word: START core0 at 0 (FAIL at 2, trap at 5),
   core1 at 8 (10, 13), core2 at 16 (18, 21); clear-latch OPs at 3, 7, 11, 15, 19 *)
let d2_fw_cores =
  let pg k = [ fail (k + 1); nop; nop; illegal ] in
  lay "d2-fw-cores" ~shadow:false ~e:0 ~l:0 ~check:0x0 ~rows:26 ~prog1:(pg 1) ~prog2:(pg 2)
    ~ops:[ (0, start0); (3, B.clear_latch); (7, B.clear_latch); (8, B.ctrl 1 1); (11, B.clear_latch); (15, B.clear_latch); (16, B.ctrl 2 1); (19, B.clear_latch) ] (pg 0)
(* DRIVE: FAIL #1 at 2, clear at 3, FAIL #2 at 5, clear and FAIL #3 at 6: writes 2, 5, 6; TRIG_OUT 3-4, low 5, 6-8 *)
let d2_trig = lay "d2-trig" ~shadow:false ~e:0 ~l:0 ~check:0x0 ~rows:14 ~ops:[ (0, start0); (3, B.clear_latch); (6, B.clear_latch) ] [ fail 1; nop; nop; fail 2; fail 3; park ]
(* E = L = 0, CHECK vp0 vp1: SETX vp0,vp1=0 at 2; a loop SETV both 1 / NOP / SETV both 0 / JMP: two 0x41 every second
   row from 3 (counter 2, 4, ...): 254 before 257, 255 after *)
let d2_sat = lay "d2-sat" ~e:0 ~l:0 ~check:0x3 ~rows:262 [ setx 3 0; setv 3 3; nop; setv 3 0; jmp 1 ]
(* DRIVE, HALT_ON_DIV core0: core1 START at 0, its FAIL #2 at 2 latched (no halt: HALT_ON_DIV on core0 only); core0
   START at 1, FAIL #1 at 4 (latch full: counted, no halt); clear at 6; FAIL #3 at 8 latched: HALTED, PC = 6 *)
let d2_halt_fw =
  lay "d2-halt-fw" ~shadow:false ~e:0 ~l:0 ~check:0x0 ~rows:14 ~cfg:[ (0x15, 1) ] ~prog1:[ fail 2; park ] ~ops:[ (0, B.ctrl 1 1); (1, start0); (6, B.clear_latch) ]
    [ nop; fail 1; nop; nop; nop; fail 3; nop; park ]
(* E = L = 2, HALT_ON_DIV: SETX vp0=1 at 2 (line low): LATE at 7 while the NOP retires: HALTED, PC 6; clear 9, START 10:
   SETV vp0=0 at 12 (EDGE(0), no change), PULL X stalls from 13; LATE at 17: HALTED, PC 7 *)
let d2_halt_pin = lay "d2-halt-pin" ~e:2 ~l:2 ~check:0x1 ~rows:22 ~cfg:[ (0x15, 1) ] ~ops:[ (0, start0); (9, B.clear_latch); (10, start0) ] ([ setx 1 1 ] @ nops 5 @ [ setv 1 0; pull_x; park ])
(* E = L = 2, HALT_ON_DIV: SETX vp0=1 at 2 (line low): LATE at 7 and the illegal word traps at 7 *)
let d2_trap_div = lay "d2-trap-div" ~e:2 ~l:2 ~check:0x1 ~rows:12 ~cfg:[ (0x15, 1) ] ([ setx 1 1 ] @ nops 4 @ [ illegal; park ])
(* E = L = 5, core1 in SHADOW (setup): SETX vp0=1 at 2 (LEVEL(1) pending); core1 START at 1, its illegal word traps at 3
   (ILL, latch, TP0 1 in 4); core1's SHADOW_A write at 2 rejected (OP_REJ); clear at 4 *)
let d2_clear_keep =
  lay "d2-clear-keep" ~e:5 ~l:5 ~check:0x1 ~rows:12 ~setup:[ B.ctrl 1 6 ] ~prog1:[ illegal ] ~v:(from 5)
    ~ops:[ (0, start0); (1, B.ctrl 1 1); (2, B.wcfg 1 0x18 0x1); (4, B.clear_latch) ] [ setx 1 1; park ]

let my_stims =
  [ s1_late_edge; s1_extra_early; d2_fw_cores; s1_overlap; s1_priority; d2_two_pins; s1_claim_expire; d2_sat; s1_extra_clear; d2_trig; d2_halt_fw; d2_halt_pin;
    d2_trap_div; d2_clear_keep; l1_d_ldrop ]
let stims = List.map pair my_stims

let expects : P.expect list =
  let e x bin lab k = ex x.lname bin lab (fk x k) and n x bin lab = ex x.lname bin lab P.Never in
  [ e s1_late_edge "LAT-001" "-" 13; e s1_extra_early "LAT-002" "-" 11; e d2_fw_cores "LAT-003" "core0" 2; e d2_fw_cores "LAT-003" "core1" 10;
    e d2_fw_cores "LAT-003" "core2" 18; e d2_fw_cores "LAT-004" "core0" 5; e d2_fw_cores "LAT-004" "core1" 13; e d2_fw_cores "LAT-004" "core2" 21;
    e s1_overlap "LAT-005" "-" 6; e s1_priority "LAT-006" "-" 5; e d2_two_pins "LAT-007" "-" 18; e s1_claim_expire "LAT-008" "-" 23; e d2_sat "LAT-009" "-" 257;
    e s1_extra_clear "LAT-010" "-" 12; e d2_two_pins "LAT-011" "-" 18; e s1_extra_clear "LAT-012" "-" 13; e d2_trig "LAT-013" "-" 5;
    e s1_claim_expire "LAT-013" "-" 17; e d2_trig "LAT-014" "-" 6; e d2_trig "LAT-015" "-" 9; e d2_halt_fw "LAT-016" "-" 8; e d2_halt_pin "LAT-017" "-" 17;
    e d2_halt_fw "LAT-018" "-" 4; e d2_halt_fw "LAT-019" "-" 2; e d2_trap_div "LAT-020" "-" 7; e d2_clear_keep "LAT-021" "-" 4; e l1_d_ldrop "LAT-023" "-" 2;
    (* Never rows: no ASSERT in s1-late-edge; d2-trig never writes in consecutive rows before 5 *)
    n s1_late_edge "LAT-003" "core0"; n s1_extra_clear "LAT-015" "-" ]

let plants : P.plant list =
  [ { P.plant = "lat006-highest-core"; target = "LAT-006"; wrong = lat006 ~highest:true };
    { P.plant = "lat008-counter-plus-1"; target = "LAT-008"; wrong = lat008 ~extra:1 } ]

(* stated before the run: s1-priority's latch holds core0's entry, never core1's; the counter adds exactly the events
   (never n + 1 in s1-claim-expire, whose counter is far from 255) *)
let predict =
  [ pr "lat006-highest-core" s1_priority.lname "LAT-006" "-" (Some (rk s1_priority 5)) None;
    pr "lat008-counter-plus-1" s1_claim_expire.lname "LAT-008" "-" (Some (rk s1_claim_expire 23)) None ]

let batch : P.batch = { P.batch = "b21-lat"; preds; stims; expects; plants }
