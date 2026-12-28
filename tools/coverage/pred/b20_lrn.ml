(* Batch b20-lrn: SIM bins of area LRN (W6-D2, role 己, 2026-12-02; contract tools/coverage/pred/README.md P.3-P.6).
   Written from isa 8.10 (LEARN, L7602-L7708: learn OUTB 8.10.1, learn slot 8.10.2, delivery 8.10.3), 8.6.3 (the LRN
   rows of the algorithm, L7317-L7409), 2.4 (ISR insert collisions, L756-L796), 6.2.3 (direction, L4496-L4520) and
   6.11 (clock recovery, L5196-L5240), without the model's code. Helpers and the shared stimuli are those of
   b19_shd.ml (B19_shd). RD-117 and RD-123 (core0.LEARN.REQ at a slot start in a START cycle and at an ldrop; W6-M1
   pending): no expectation below reads REQ in those two situations (docs/plans/w6-d2/README.md). *)
open Modelrun_model
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2
open B19_shd

let isr_thr0 v = isr_thr v 0
let rxc v = gb v "RXF.COUNT"
let rxa v = ga v "RXF.COUNT"
let tick0 v = tick v 0
(* the level sampled by a learn slot on p in this row (isa 8.10.2: l = s(t + 3 + L)) *)
let ell v p = if sample v p then s_of v p else None

(* LRN-001 (isa 8.10.1 L7611-L7623): a direct learn OUTB on pin p retires: OSR, OSR_CNT, TXF.COUNT unchanged, no stall,
   UNDERRUN unchanged, TICKP 1 before and 0 after, its side-set applied, OUT[p] unchanged by it (plant ~tickp:false
   drops the TICKP clause; never used).
   Round 2 (review docs/plans/w6-d2-review/review.md section 1, LRN-001 row; ruling W6-46 (4)): "never stalls" is
   judged as "retires in its first issue row" (Pv2.ret1: the issue and the retire monitor in one row, no stall row of
   that word before; not (stall) in the retire row is always true), and "writes no latch" also for OE: OUT[p] and
   OE[p] unchanged except the latch its side-set writes. [r1] true: the round-1 form (the plant
   lrn001-stall-in-retire-row; red case d2-l001-stall) *)
let lrn001_w ~r1 =
  st (fun v ->
      proc v
      && match learn_outb v, outb_ret v with
      | Some p, Some w ->
        let kept n = (match ss w with Some (q, oe, _) when (not r1) && q = p && oe = (n = "OE") -> true | _ -> false) || (match ga v n, gb v n with Some a, Some b -> bit a p = bit b p | _ -> false) in
        same v "OSR" && same v "OSR_CNT" && same v "TXF.COUNT" && (if r1 then not (stall v 0) else ret1 v 0) && same v "UNDERRUN"
        && gb v "TICKP" = Some 1 && ga v "TICKP" = Some 0
        && kept "OUT" && (r1 || kept "OE")
        && (match ss w with
            | Some (q, oe, x) -> (match ga v (if oe then "OE" else "OUT") with Some r -> (r lsr q) land 1 = x | None -> false)
            | None -> false)
      | _ -> false)
let lrn001 = lrn001_w ~r1:(not r2)

(* LRN-002 (isa 8.10.2 L7625-L7640): a learn slot that saw exactly one change, accepted, reaches its sample: the
   learned level is s of the sample row and OUT[p] after it is that level (the latch write at t + 3 + L + 1); the bin's
   "either level": slots with level 1 and level 0 both seen *)
let lrn002 () =
  let n = Array.make 4 0 and got = Array.make 2 false in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill n 0 4 0; Array.fill got 0 2 false; [])
    else if not (proc v) then []
    else
      hit
        (pins_any (fun p ->
             let r =
               if sample v p then begin
                 let ok =
                   n.(p) = 1 && yb v p = Some 1
                   && match s_of v p, ga v "OUT" with
                   | Some l, Some o when (o lsr p) land 1 = l -> got.(l) <- true; got.(0) && got.(1)
                   | _ -> false
                 in
                 n.(p) <- 0; ok
               end
               else false
             in
             if lrn_start v p then n.(p) <- (if ya v p = Some 1 then 1 else 0)
             else if kb v p = Some k_lrn && ka v p = Some k_lrn && chg v p then n.(p) <- n.(p) + (if accs v p <> [] then 1 else 2);
             r))

(* LRN-003 (isa 8.10.2 L7636-L7640, 2.4): at a direct learn sample (no other insert in the row): (0) ISR_CNT + 1 and
   the new bit at position ISR_CNT = the learned level; (1) the insert reaching ISR_THR with AUTOPUSH: one RX word
   more, ISR_CNT 0, BITC 1 *)
let direct_sample v = List.find_opt (fun p -> sample v p && not (eng_learn v && vpa v = Some p)) pins
let lrn003 =
  parts 2 (fun v ->
      match direct_sample v, gb v "ISR_CNT", ga v "ISR_CNT", isr_thr0 v with
      | Some p, Some c0, Some c1, Some thr when (match wret v 0 with Some w -> not (is_inb w || is_inbc w || is_push w || is_mov w || is_ctl w) | None -> true) ->
        let l = s_of v p in
        at (c1 = c0 + 1 && (match ga v "ISR" with Some x -> Some ((x lsr c0) land 1) = l | None -> false)) 0
        @ at (c0 + 1 = thr && autopush v 0 && c1 = 0 && (match rxc v, rxa v with Some a, Some b -> b = a + 1 | _ -> false) && ga v "BITC" = Some 1) 1
      | _ -> [])

(* LRN-004 (isa 8.6.3 step 1 LRN): (0) a change with A < W0: EXTRA err A - 3, LRN continues; (1) a change after the
   accepted one (Y = 1) with A <= W1: EXTRA err A - 3, LRN continues *)
let lrn004 =
  parts 2 (fun v ->
      if not (proc v) then []
      else
        List.concat_map
          (fun p ->
             match kb v p, ab v p, e_of v, l_of v with
             | Some k, Some a, Some e, Some l when k = k_lrn && chg v p && has_ev v p 2 (a - 3) && ka v p = Some k_lrn ->
               at (a < w0 e) 0 @ at (yb v p = Some 1 && a >= w0 e && a <= w1 l) 1
             | _ -> [])
          pins)
(* LRN-005 (isa 8.6.3 step 3 LRN): a CLAIM pending at a learn slot start, matchable (age a <= E - 3): ACCEPT err -a-3,
   LRN with Y = 1 *)
let lrn005 =
  st (fun v ->
      proc v
      && List.exists
        (fun p ->
           match kb v p, ab v p, e_of v with
           | Some k, Some a, Some e when k = k_claim && learn_outb v = Some p -> a <= e - 3 && acc v p (-a - 3) && ka v p = Some k_lrn && ya v p = Some 1
           | _ -> false)
        pins)
(* LRN-006 (isa 8.6.3 step 2: md = Z, no claim): (0) a change on a released NONE pin: nothing; (1) then, on that pin, a
   change in the row t of a learn slot start: LRN with Y = 0, no report *)
let lrn006 () =
  let d0 = Array.make 4 false in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill d0 0 4 false; [])
    else if not (proc v) then []
    else
      hit
        (pins_any (fun p ->
             let r = d0.(p) && learn_outb v = Some p && chg v p && mdb v p = Some z && ka v p = Some k_lrn && ya v p = Some 0 && quiet v p in
             if check v p && kb v p = Some k_none && learn_outb v <> Some p && chg v p && mdb v p = Some z && quiet v p && ka v p = Some k_none then d0.(p) <- true;
             r))
(* LRN-007 (isa 8.6.3 step 3 ldrop, L7311-L7314): a learn slot start and a model event on that pin in one row, nothing
   pending: FW 0x41 err -3, the event's prediction installed (no LRN) *)
let lrn007 =
  st (fun v ->
      proc v
      && List.exists (fun p -> learn_outb v = Some p && event v p && kb v p = Some k_none &&has_fw41 v p (-3) && List.length (fw41s v p) = 1 && ka v p <> Some k_lrn) pins)
(* LRN-008: the same with a prediction pending (overlap): one FW 0x41 with the overlap's err A - 3 *)
let lrn008 =
  st (fun v ->
      proc v
      && List.exists
        (fun p -> learn_outb v = Some p && event v p && pending (kb v p) && (match ab v p with Some a -> has_fw41 v p (a - 3) | None -> false) && List.length (fw41s v p) = 1)
        pins)
(* LRN-009 (isa 8.10.2 L7636-L7637): a sample row in which an instruction writes OUT[p] (SETV/SETX with mask bit p) to
   the other level than the learned one: OUT[p] after = the instruction's value (plant ~learned_wins) *)
let lrn009 ?(learned_wins = false) () =
  st (fun v ->
      List.exists
        (fun p ->
           sample v p
           && match wret v 0, s_of v p, ga v "OUT" with
           | Some w, Some l, Some o when (is_setv w || is_setx w) && bit w (4 + p) ->
             let x = (w lsr p) land 1 in
             x <> l && (o lsr p) land 1 = (if learned_wins then l else x)
           | _ -> false)
        pins) ()
(* LRN-010 (isa 2.4, 8.10.2): a direct learn insert reaching ISR_THR with AUTOPUSH and the RX FIFO full: dropped
   (RXF.COUNT unchanged), OVERRUN 1 *)
let lrn010 =
  st (fun v ->
      match direct_sample v, gb v "ISR_CNT", isr_thr0 v, rxc v with
      | Some _, Some c0, Some thr, Some n -> c0 + 1 = thr && autopush v 0 && n = depth v && rxa v = Some n && ga v "OVERRUN" = Some 1
      | _ -> false)
(* LRN-011 (isa 2.4 row 1, L785): CTL CLR_ISR or MOV ISR, src retiring in a direct sample row: applied first, the
   learned bit the first bit: ISR_CNT 1, ISR bit 0 = the level (CLR_ISR: ISR = the level; MOV ISR, X|Y: the other
   bits from the source) *)
let lrn011 =
  st (fun v ->
      match direct_sample v, wret v 0 with
      | Some p, Some w ->
        let l = s_of v p in
        ga v "ISR_CNT" = Some 1
        && (if w = clr_isr then ga v "ISR" = l
            else if is_mov w && (w lsr 3) land 7 = 2 && w land 7 <= 1 then
              match gb v (if w land 7 = 0 then "X" else "Y"), ga v "ISR", l with
              | Some x, Some r, Some l -> r = (x land lnot 1) lor l
              | _ -> false
            else false)
      | _ -> false)

(* engine learn (isa 8.10.3 L7649-L7663): a learn slot start on VP_A at a tick *)
let eng_start v = tick0 v && eng_learn v && (match vpa v with Some a -> lrn_start v a | None -> false)
let pa v = match vpa v with Some a -> a | None -> -1
let outbit n v p = match ga v n, gb v n with Some a, Some b -> bit a p = bit b p | _ -> false
(* a slot of the generic CRC phase at this tick that is a CRC slot (isa 6.5.2 rows 1, 2 and 4 L4857-L4865; 6.5.4
   L4889-L4912; SLOT_CNT L4764-L4767; the requests of 6.4.2 step 2 L4688-L4695):
   - row 2: TX_PH = CRC as held, and not a stuff slot inside the phase (row 1): SLOT_CNT changes, or the phase ends at
     this slot (TX_PH 0 after); stuff slots do not change SLOT_CNT;
   - row 4, the phase's first slot: TX_PH NORMAL as held; CRC_P set, or the OUTCRC request pending (REQ.OUTCRC >= 16,
     latched in step 2 of this tick, acting in step 3); no F-marked bit pending (TXHOLD.VALID and F, row 3); and the
     phase started: TX_PH CRC after, or, for n = 1 (this slot is also the last), CRC_P 0 after (a stuff slot, row 1, and
     the F data slot, row 3, keep CRC_P set or latch it);
   - no BE_RESET applied at the tick (it ends a CRC phase and clears CRC_P, L4945).
   Shared by LRN-012, 014 and 015; written after run r2cd, where LRN-012 (then: CRC slot = TX_PH CRC as held) was never
   hit in l1-e-stuff-crc, whose one CRC slot (n = 1, tick 40) is a row-4 first slot with TX_PH NORMAL as held *)
let crc_slot v =
  gb v "REQ.BE_RESET" <> Some 1
  && ((gb v "TX_PH" = Some 3 && (ga v "TX_PH" = Some 0 || ga v "SLOT_CNT" <> gb v "SLOT_CNT"))
      || gb v "TX_PH" = Some 0
         && (gb v "CRC_P" = Some 1 || (match gb v "REQ.OUTCRC" with Some q -> q >= 16 | None -> false))
         && (not (gb v "TXHOLD.VALID" = Some 1 && gb v "TXHOLD.F" = Some 1))
         && (ga v "TX_PH" = Some 3 || ga v "CRC_P" = Some 0))
(* LRN-012: (0) a data learn slot (TXHOLD.VALID 1 -> 0, not a CRC slot) with no engine write of VP_A (OUT/OE bit
   unchanged); (1) a stuff learn slot (TXHOLD.VALID 1 kept, not a CRC slot); (2) a CRC learn slot (crc_slot above); (3)
   an engine slot's sample: OUT[VP_A] after = the learned level. Fixed after the unjudged preview of run r1 (LRN-012,
   018, 021 never): TXHOLD.F is the mark F (isa L2580, L3437), the full bit is TXHOLD.VALID (consuming clears it,
   L4787); the CRC slot then taken as TX_PH = CRC as held was corrected after run r2cd (crc_slot above). lrn012_parts is
   the per-row part list (also printed by docs/plans/w6-d2/diag) *)
let lrn012_parts_r1 v =
  (if eng_start v then
     let p = pa v in
     let nowr = outbit "OUT" v p && outbit "OE" v p in
     let crc = crc_slot v in
     at (nowr && gb v "TXHOLD.VALID" = Some 1 && ga v "TXHOLD.VALID" = Some 0 && not crc) 0
     @ at (nowr && (not crc) && gb v "TXHOLD.VALID" = Some 1 && ga v "TXHOLD.VALID" = Some 1) 1
     @ at (nowr && crc) 2
   else [])
  @ (match vpa v with
      | Some a when eng_learn v && sample v a -> at (match s_of v a, ga v "OUT" with Some l, Some o -> (o lsr a) land 1 = l | _ -> false) 3
      | _ -> [])
(* Round 2 (review section 1, LRN-012 row; ruling W6-46 (4)): (a) "no encode at the slot tick" judged, part 4: an
   engine slot start with LEARN.VALID 0 before (the receive side does nothing at that tick, isa 8.10.3 L7665) and
   NRZI_ST, STUFF_CNT, CRC_R unchanged and no engine write of VP_A (isa 8.10.3 L7656-L7657: "its transmit side does not
   encode ... no change to NRZI_ST, STUFF_CNT or CRC_R"); (b) part 1 (a stuff slot: TXHOLD.VALID 1 kept) excludes a
   tick row in which an OUTB to VP_A retires: such an OUTB refills TXHOLD after a data slot emitted the old entry (isa
   6.5.1: an entry emitted by a tick of the OUTB's cycle counts as empty), red case d2-l012-refill; (c) part 3 needs
   OUT[VP_A] before different from the learned level, so that the latch write is seen. The round-1 parts stay as the
   plant lrn012-refill-as-stuff (lrn012_parts_r1) *)
let lrn012_parts v =
  let outb_a = match outb_ret v, vpa v with Some w, Some a -> outb_vp w = a | _ -> false in
  (if eng_start v then
     let p = pa v in
     let nowr = outbit "OUT" v p && outbit "OE" v p in
     let crc = crc_slot v in
     at (nowr && gb v "TXHOLD.VALID" = Some 1 && ga v "TXHOLD.VALID" = Some 0 && not crc) 0
     @ at (nowr && (not crc) && (not outb_a) && gb v "TXHOLD.VALID" = Some 1 && ga v "TXHOLD.VALID" = Some 1) 1
     @ at (nowr && crc) 2
     @ at (nowr && gb v "LEARN.VALID" = Some 0 && same v "NRZI_ST" && same v "STUFF_CNT" && same v "CRC_R") 4
   else [])
  @ (match vpa v with
      | Some a when eng_learn v && sample v a ->
        at (match s_of v a, gb v "OUT", ga v "OUT" with Some l, Some o0, Some o -> (o0 lsr a) land 1 <> l && (o lsr a) land 1 = l | _ -> false) 3
      | _ -> [])
let lrn012 = if r2 then parts 5 lrn012_parts else parts 4 lrn012_parts_r1
(* LRN-013 (isa 8.10.3 L7656-L7663): a tick with engine learn, VALID 1 before, RX_EN 0, NRZI and stuffing off: VALID 0,
   RXBIT = LVL, one LEARN insert (ISR_CNT + 1) (plant ~rx: RX_EN 1 required) *)
let lrn013 ?(rx = false) () =
  st (fun v ->
      tick0 v && eng_learn v && gb v "LEARN.VALID" = Some 1 && rx_en v = rx && (not (cfg_bit v 0 0x08 2)) && (not (cfg_bit v 0 0x08 3))
      && ga v "LEARN.VALID" = Some 0 && gb v "LEARN.LVL" <> None && ga v "RXBIT" = gb v "LEARN.LVL"
      && match gb v "ISR_CNT", ga v "ISR_CNT" with Some a, Some b -> b = a + 1 | _ -> false) ()
(* LRN-014 (isa 8.10.3, 6.8): (0) a tick with engine learn that consumes a level (VALID 1 -> 0) raising STUFF_CNT and
   whose learn slot is a stuff slot (TXHOLD.VALID 1 kept, not a CRC slot: crc_slot, after run r2cd; before it TX_PH
   not CRC as held, which let a row-4 first CRC slot holding a later OUTB's bit pass); (1) a tick consuming a level
   with STUFF_ERR 0 -> 1 *)
let lrn014 =
  parts 2 (fun v ->
      if not (tick0 v && eng_learn v && gb v "LEARN.VALID" = Some 1 && ga v "LEARN.VALID" = Some 0) then []
      else
        at (eng_start v && (match gb v "STUFF_CNT", ga v "STUFF_CNT" with Some a, Some b -> b > a | _ -> false) && gb v "TXHOLD.VALID" = Some 1 && ga v "TXHOLD.VALID" = Some 1
            && not (crc_slot v)) 0
        @ at (gb v "STUFF_ERR" = Some 0 && ga v "STUFF_ERR" = Some 1) 1)
(* LRN-015 (isa 8.10.3 L7664-L7665): an ASSERT CRCOK of core0 retiring after an engine learn tick consumed a level of
   a CRC slot: FW ASSERT event iff CRC_OK as held is 0. The consumed level's slot: lcrc = crc_slot at the last engine
   learn slot start (one level in flight: latched at t+3+L+1, consumed at the next tick, before that tick's own slot
   start replaces lcrc). After run r2cd: before it, a consumption with TX_PH CRC or CRC_P 1 as held, which the
   consumption of the F data slot's level (CRC_P already latched) also met *)
let lrn015 () =
  let crc = ref false and lcrc = ref false in
  fun (v : P.view) ->
    if v.P.rst then (crc := false; lcrc := false; [])
    else begin
      let r =
        !crc
        && match wret v 0 with
        | Some w when is_assert w && cidx w = 17 ->
          let fwa = List.exists (fun (e : Model.latch) -> e.Model.lcore = 0 && e.Model.kind = 3 && e.Model.code < 0x40) (events v) in
          (match cval v 0 w with Some c -> fwa = not c | None -> false)
        | _ -> false
      in
      if tick0 v && eng_learn v && gb v "LEARN.VALID" = Some 1 && ga v "LEARN.VALID" = Some 0 && !lcrc then crc := true;
      if eng_start v then lcrc := crc_slot v;
      hit r
    end
(* LRN-016 (isa 8.10.3 L7665-L7666): an engine slot's sample (pin VP_A, REQ 1) with VALID 1 before: VALID 1 and
   LVL = the new level after (plant ~any_valid: VALID before not required) *)
let lrn016 ?(any_valid = false) () =
  st (fun v ->
      match vpa v with
      | Some a ->
        eng_learn v && sample v a && gb v "LEARN.REQ" = Some 1 && (any_valid || gb v "LEARN.VALID" = Some 1) && ga v "LEARN.VALID" = Some 1 && ga v "LEARN.LVL" = s_of v a
      | None -> false) ()
(* LRN-017 (isa 8.10.3 L7658, L7666-L7667): a tick with VALID 1 before and engine learn not holding: VALID 0, no insert
   (ISR_CNT kept), RXBIT kept *)
let lrn017 = st (fun v -> live v && tick0 v && (not (eng_learn v)) && gb v "LEARN.VALID" = Some 1 && ga v "LEARN.VALID" = Some 0 && same v "ISR_CNT" && same v "RXBIT")
(* LRN-018 (isa 8.10.3 L7688-L7692, 6.2.3): LEARN, CHECK[VP_A], TX_EN with PKT_MODE 1 or DIFF 1: (0) an OUTB to VP_A
   retires as an ordinary OUTB (no LRN, TXHOLD.VALID 1 after); (1) a later tick emitting it (TXHOLD.VALID 1 -> 0) starts no
   learn slot (K of VP_A not LRN after, REQ and VALID 0) *)
(* Round 2 (review section 1, LRN-018 row; ruling W6-46 (4)): part 1 also judges "predicted from the latches" and
   "receive mask unchanged" (isa 8.10.3 L7689-L7691: VP_A and VP_B "predicted from the latches like any CHECK pin",
   the engine "its receive mask ... included, behaves exactly as in SHADOW with LEARN = 0"): in the emitting tick row
   no instruction retires (so the latch write is the engine's), VP_A has nothing pending before (NONE), the engine's
   write gives a model event on VP_A (isa 8.4.2: EDGE or LEVEL from OUT/OE, generic mode writes only OUT, isa 6.10.3
   L5187, so OE must be 1) and the shadow unit installs it (K = EDGE or LEVEL with Y the new level), and the
   line-monitor state of the mask (RX_PH, SE0_CNT, EOPQ; isa 6.13.7, 6.4.3 row 4) is unchanged across the row (in
   generic DIFF mode the monitor is off, isa 6.13.2, so these hold; PKT_MODE is not run, a limit). [r1] true: the
   round-1 form (only "no learn slot"; the plant lrn018-no-slot-only) *)
let lrn018_w ~r1 =
  parts 2 (fun v ->
      match vpa v with
      | Some a when proc v && learn v && check v a && tx_en v && (pkt v || diff v) ->
        let predicted =
          r1
          || (kb v a = Some k_none && wret v 0 = None && List.for_all (same v) [ "RX_PH"; "SE0_CNT"; "EOPQ" ]
              && match mev v a with
              | Medge y -> ka v a = Some k_edge && ya v a = Some y
              | Mlevel y -> ka v a = Some k_level && ya v a = Some y
              | _ -> false)
        in
        at ((match outb_ret v with Some w -> outb_vp w = a | None -> false) && ka v a <> Some k_lrn && ga v "TXHOLD.VALID" = Some 1) 0
        @ at (tick0 v && gb v "TXHOLD.VALID" = Some 1 && ga v "TXHOLD.VALID" = Some 0 && ka v a <> Some k_lrn && ga v "LEARN.REQ" = Some 0 && ga v "LEARN.VALID" = Some 0
              && predicted) 1
      | _ -> [])
let lrn018 = lrn018_w ~r1:(not r2)
(* LRN-019 (isa 8.10.1): ordinary OUTB (OSR or OSR_CNT changes, no LRN) (0) with LEARN 1 in DRIVE; (1) with LEARN 1 in
   SHADOW to a vpin without CHECK *)
let lrn019 =
  parts 2 (fun v ->
      match outb_ret v with
      | Some w when live v && learn v ->
        let p = outb_vp w in
        let ord = (not (same v "OSR" && same v "OSR_CNT")) && ka v p <> Some k_lrn in
        at (ord && cb v 0 "MODE" = Some 0) 0 @ at (ord && shadow v && not (check v p)) 1
      | _ -> [])
(* LRN-020 (isa 8.10.3 L7683, 3.14.7): LEARN.LVL/VALID/REQ not all 0 before, all 0 after: (0) at an accepted
   switch-MODE OP (core0 halted); (1) at a per-core RESET of core0 *)
let lrn020 =
  parts 2 (fun v ->
      let ns = [ "LVL"; "VALID"; "REQ" ] in
      if not (live v && List.exists (fun n -> match gb v ("LEARN." ^ n) with Some x -> x <> 0 | None -> false) ns && List.for_all (fun n -> ga v ("LEARN." ^ n) = Some 0) ns) then []
      else at ((ctrl v = Some (0, 5) || ctrl v = Some (0, 6)) && halted_b v 0) 0 @ at (reset_op v 0) 1)
(* LRN-021 (isa 8.10.3 L7653-L7655): an OUTB to VP_A under engine learn retires while TXHOLD.VALID is 1: no stall, TXHOLD.VALID
   1 after, OSR and OSR_CNT unchanged *)
let lrn021 =
  st (fun v ->
      proc v && eng_learn v && (not (stall v 0))
      && (match outb_ret v, vpa v with Some w, Some a -> outb_vp w = a | _ -> false)
      && gb v "TXHOLD.VALID" = Some 1 && ga v "TXHOLD.VALID" = Some 1 && same v "OSR" && same v "OSR_CNT")
(* LRN-022 (isa 8.10.3 L7664-L7665, RD-121): a tick under engine learn with VALID 0 before: ISR_CNT, RXBIT, CRC_R,
   STUFF_CNT, STUFF_ERR and CRC_OK unchanged *)
let lrn022 =
  st (fun v ->
      tick0 v && eng_learn v && gb v "LEARN.VALID" = Some 0
      && List.for_all (same v) [ "ISR_CNT"; "RXBIT"; "CRC_R"; "STUFF_CNT"; "STUFF_ERR"; "CRC_OK" ])
(* LRN-023 (isa 6.11 L5231-L5240): engine learn with CLKREC_EN 1, a single-ended transition of VP_B in a running row:
   ACC follows the plain NCO step (s = ACC + 256; ACC <- s - p if s >= p, else s): no re-phase.
   Round 2 (review section 1, LRN-023 row; ruling W6-46 (4)): only a row in which a re-phase would give another ACC
   counts: a' <> min(floor(p / 2) + 256 * CLKREC_ADV, p - 256) (isa 6.11 L5206; CLKREC_ADV = NCO_CTL bits 7:4).
   [r1] true: the round-1 form (the plant lrn023-no-discrimination; d2-l023's transitions at 5 and 15 have ACC 0x400
   -> 0x500 = the re-phase value) *)
let lrn023_w ~r1 =
  st (fun v ->
      live v && eng_learn v && cfg_bit v 0 0x06 0 && (run_b v 0 = Some 1 || run_b v 0 = Some 2)
      && (match vp_b v 0 with Some b -> vin v 0 b <> vin_prev v 0 b && vin v 0 b <> None | None -> false)
      && match gb v "ACC", ga v "ACC", nco_p v 0, cfg v 0 0x06 with
      | Some a, Some a', Some p, Some c ->
        let s = a + 256 in
        let rephase = min ((p / 2) + (256 * ((c lsr 4) land 0xF))) (p - 256) in
        a' = (if s >= p then s - p else s) && (r1 || a' <> rephase)
      | _ -> false)
let lrn023 = lrn023_w ~r1:(not r2)

let preds_real : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  [ s "LRN-001" lrn001; s "LRN-002" lrn002; s "LRN-003" lrn003; s "LRN-004" lrn004; s "LRN-005" lrn005; s "LRN-006" lrn006; s "LRN-007" lrn007;
    s "LRN-008" lrn008; s "LRN-009" (lrn009 ~learned_wins:false); s "LRN-010" lrn010; s "LRN-011" lrn011; s "LRN-012" lrn012; s "LRN-013" (lrn013 ~rx:false);
    s "LRN-014" lrn014; s "LRN-015" lrn015; s "LRN-016" (lrn016 ~any_valid:false); s "LRN-017" lrn017; s "LRN-018" lrn018; s "LRN-019" lrn019;
    s "LRN-020" lrn020; s "LRN-021" lrn021; s "LRN-022" lrn022; s "LRN-023" lrn023 ]
let preds = sw preds_real

(* new stimuli (offsets as in b19_shd.ml; NCO_PER 10.0: ticks at 10, 20, ...) *)
(* E = L = 2, AUTOPULL, CHECK vp0 + LEARN: the tick at 10 sets TICKP; learn OUTB vp0 with the side-set vp1.OUT=1 at 12 *)
let d2_l001 = lay "d2-l001" ~e:2 ~l:2 ~check:0x11 ~rows:20 ~cfg:([ (0x00, 0x0400) ] @ nco10) ~v:(from 15) (nops 10 @ [ 0xC415; park ])
(* E = L = 0, CHECK vp0 vp1, ISR_THR 2, AUTOPUSH: learn OUTB vp0 at 2 and vp1 at 3 (lines 1): inserts at the samples 5
   (ISR_CNT 1) and 6 (the trigger: autopush) *)
let d2_l003 = lay "d2-l003" ~e:0 ~l:0 ~check:0x13 ~rows:12 ~cfg:[ (0x00, 0x0820) ] ~v:(fun _ -> 3) [ outb 0; outb 1; park ]
(* E = 1, L = 3 (W0 2, W1 6): learn OUTB vp0 at 2; changes at 3 (A 1 < W0: EXTRA -2), 5 (A 3: ACCEPT 0), 7 (A 5, Y 1:
   EXTRA 2) *)
let d2_l004 = lay "d2-l004" ~e:1 ~l:3 ~check:0x11 ~rows:14 ~v:(fun k -> within 3 4 k lor from 7 k) [ outb 0; park ]
(* E = L = 5: SETX vp0=1 at 2 (met at 10); the line falls at 13 (CLAIM); learn OUTB vp0 at 14: ACCEPT err -4, LRN Y 1 *)
let d2_l005 = lay "d2-l005" ~e:5 ~l:5 ~check:0x11 ~rows:24 ~v:(within 3 12) ([ setx 1 1 ] @ nops 11 @ [ outb 0; park ])
(* E = L = 2, VPIN_OD vp0 (released): the line rises at 4 (nothing) and falls at 6, the learn OUTB's row: LRN Y 0 *)
let d2_l006 = lay "d2-l006" ~e:2 ~l:2 ~check:0x11 ~rows:14 ~cfg:[ (0x12, 0x1) ] ~v:(within 4 5) (nops 4 @ [ outb 0; park ])
(* E = L = 2: SETX vp0=1 at 2 (LEVEL(1) pending); learn OUTB vp0 with the side-set vp0.OUT=0 at 3: EDGE(0), ldrop and
   overlap in one row: one FW 0x41 err -2 *)
let d2_l008 = lay "d2-l008" ~e:2 ~l:2 ~check:0x11 ~rows:12 [ setx 1 1; 0xC410; park ]
(* E = L = 0: learn OUTB vp0 at 2 (line 0), sample at 5 where SETV vp0=1 retires: OUT[0] 1 after *)
let d2_l009 = lay "d2-l009" ~e:0 ~l:0 ~check:0x11 ~rows:12 [ outb 0; nop; nop; setv 1 1; park ]
(* E = L = 0, ISR_THR 1, AUTOPUSH: eight PUSH Y fill the RX FIFO (2-9); learn OUTB vp0 at 10, sample at 13: dropped,
   OVERRUN *)
let d2_l010 = lay "d2-l010" ~e:0 ~l:0 ~check:0x11 ~rows:20 ~cfg:[ (0x00, 0x0810) ] ~v:(fun _ -> 1) (List.init 8 (fun _ -> push_y) @ [ outb 0; park ])
(* E = L = 0, Y = 0x00F0, CHECK vp0 vp1: INBC ALWAYS at 2; learn OUTB vp0 at 3, CTL CLR_ISR at its sample 6 (ISR 1,
   ISR_CNT 1); learn OUTB vp1 at 7, MOV ISR, Y at its sample 10 (ISR 0x00F1, ISR_CNT 1) *)
let d2_l011 =
  lay "d2-l011" ~e:0 ~l:0 ~check:0x13 ~rows:16 ~setup:[ B.wreg 0 1 0x00F0 ] ~v:(fun _ -> 3) [ inbc_always; outb 0; nop; nop; clr_isr; outb 1; nop; nop; mov_isr_y; park ]
(* as l1-e-stuff-crc with the line high 13-32: the level of the stuff slot of tick 20 (sampled at 24) is 1, not the
   stuff value 0: STUFF_ERR at the tick 30 that consumes it *)
let d2_l014 = lay "d2-l014" ~e:1 ~l:1 ~check:0x11 ~rows:50 ~cfg:stuff_crc_cfg ~v:(within 13 32) [ outb 0; wait_tick; outb 0; outcrc1; park ]
(* as l1-e-stuff-crc, then ASSERT CRCOK, #1 at 56 (WAIT TICK met at 11; after the CRC slot of tick 40 is consumed at 50) *)
let d2_l015 =
  lay "d2-l015" ~e:1 ~l:1 ~check:0x11 ~rows:66 ~cfg:stuff_crc_cfg ~v:(fun k -> within 13 22 k lor within 43 52 k) ([ outb 0; wait_tick; outb 0; outcrc1 ] @ nops 42 @ [ assert_crcok1; park ])
(* E = L = 0, CHECK vp0 vp1, DIFF 1 (VP_A vp0, VP_B vp1), TX_EN: LDI OSR, #1 at 2; OUTB vp0 at 3 (ordinary: TXHOLD);
   the tick at 10 emits it, no learn slot *)
let d2_l018 = lay "d2-l018" ~e:0 ~l:0 ~check:0x13 ~rows:16 ~cfg:(nco10 @ [ (0x13, 0x14); (0x08, 0x0001) ]) [ ldi_osr 1; outb 0; park ]
(* DRIVE (no switch), CHECK vp0 + LEARN: LDI OSR, #7 at 2, OUTB vp0 at 3 (ordinary); STOP 6, switch-MODE to SHADOW at
   7, WPROG word 2 <- OUTB vp1 at 8, START 9: OUTB vp1 (no CHECK) at 11, ordinary *)
let d2_l019 =
  lay "d2-l019" ~shadow:false ~e:0 ~l:0 ~check:0x11 ~rows:16 ~ops:[ (0, start0); (6, stop0); (7, to_shadow0); (8, B.wprog 0 2 (outb 1)); (9, start0) ]
    [ ldi_osr 7; outb 0; park; park ]
(* as l1-e-clr-reset (E 1, L 7, engine learn; LVL, VALID, REQ 1 after 20; per-core RESET at 21), then START 22: the
   next engine slot (REQ 1) is pending at the STOP 36 and the switch-MODE to SHADOW at 37 *)
let d2_l020 =
  lay "d2-l020" ~e:1 ~l:7 ~check:0x11 ~rows:40 ~cfg:eng ~v:(from 15) ~ops:[ (0, start0); (21, creset0); (22, start0); (36, stop0); (37, to_shadow0) ]
    [ outb 0; wait_tick; outb 0; park ]
(* engine learn, E = L = 1: OUTB vp0 at 2 and again at 3, before the tick 10 *)
let d2_l021 = lay "d2-l021" ~e:1 ~l:1 ~check:0x11 ~rows:14 ~cfg:eng [ outb 0; outb 0; park ]
(* engine learn with RX_EN 1, CLKREC_EN 1, VP_B vp1: vp1 rises at 5 and falls at 15 (the trigger of 6.11): no re-phase
   (plain NCO step at 5) *)
let d2_l023 =
  lay "d2-l023" ~e:1 ~l:1 ~check:0x11 ~rows:50 ~cfg:(nco10 @ [ (0x08, 0x0003); (0x06, 0x0001); (0x13, 0x0004) ])
    ~v:(fun k -> within 13 22 k lor from 33 k lor (within 5 14 k lsl 1)) [ outb 0; wait_tick; outb 0; wait_tick; outb 0; park ]

(* ---- round 2 (review docs/plans/w6-d2-review/review.md section 1; ruling W6-46 (4)): the red cases, each written
   before the run *)
(* LRN-001: E = L = 2, AUTOPULL, CHECK vp0, LEARN 0: the OUTB vp0 (side-set vp1.OUT=1) issues at 12 as an ordinary
   OUTB and stalls (OSR and TX FIFO empty) in 12-14; TICKP set by the tick at 10; SHADOW_A <- 0x11 (LEARN 1) written
   at 14, in effect from 15: the stalled OUTB is a learn OUTB in 15 (isa 8.10.1: never blocks) and retires there, not
   in its first issue row. Never; the round-1 form (no stall in the retire row) hits 15 *)
let d2_l001_stall =
  lay "d2-l001-stall" ~e:2 ~l:2 ~check:0x01 ~rows:22 ~cfg:([ (0x00, 0x0400) ] @ nco10) ~v:(from 15) ~ops:[ (0, start0); (14, B.wcfg 0 0x18 0x11) ]
    (nops 10 @ [ 0xC415; park ])
(* LRN-012: E = L = 1, engine learn, CRC_EN, no stuffing (BE_CTL 0x11, CRC_POLY 1): OUTB vp0 at 2 (TXHOLD, F 0); OUTB
   vp0 at 10, the tick row of the data slot that emits the first entry: TXHOLD refilled (VALID 1 kept, F 0; isa 6.5.1);
   OUTCRC #1 at 11 (TXHOLD valid: F 1); tick 20: OUTCRC latched, the F data slot (VALID 1 -> 0); tick 30: the first and
   only CRC slot (n = 1); samples at 14, 24, 34. No stuff slot in the run: never; the round-1 parts take the refilled
   data slot of 10 for a stuff slot and hit 30 *)
let d2_l012_refill =
  lay "d2-l012-refill" ~e:1 ~l:1 ~check:0x11 ~rows:40 ~cfg:(nco10 @ [ (0x08, 0x11); (0x09, 0x01) ]) ~v:(within 13 22)
    ([ outb 0 ] @ nops 7 @ [ outb 0; outcrc1; park ])
(* LRN-018: as d2-l018 with OE driven: E = L = 0, CHECK vp0 vp1, DIFF 1 (VP_A vp0, VP_B vp1), TX_EN; SETX vp0=0 vp1=1
   at 2 (J; LEVELs met at 5); LDI OSR, #1 at 3; OUTB vp0 at 4 (ordinary: TXHOLD); the tick at 10 emits 1 as K (VP_A <- 1,
   VP_B <- 0, isa 6.10.3 L5185): EDGE(1) on vp0 installed from the latches, no learn slot (hit 10); the lines follow
   at 13 *)
let d2_l018_oe =
  lay "d2-l018-oe" ~e:0 ~l:0 ~check:0x13 ~rows:18 ~cfg:(nco10 @ [ (0x13, 0x14); (0x08, 0x0001) ]) ~v:(fun k -> from 13 k lor (within 5 12 k lsl 1))
    [ setx 3 2; ldi_osr 1; outb 0; park ]
(* LRN-023: as d2-l023 with VP_B (vp1) high 7-16: transitions at 7 and 17, ACC 0x600 -> 0x700 (plain step), where a
   re-phase would give 0x500: hit 7 *)
let d2_l023_ph =
  lay "d2-l023-ph" ~e:1 ~l:1 ~check:0x11 ~rows:50 ~cfg:(nco10 @ [ (0x08, 0x0003); (0x06, 0x0001); (0x13, 0x0004) ])
    ~v:(fun k -> within 13 22 k lor from 33 k lor (within 7 16 k lsl 1)) [ outb 0; wait_tick; outb 0; wait_tick; outb 0; park ]
(* LRN-012 item 3 (c) red case (W7-S11, ruling W6-52; isa 8.10.2-8.10.3): as l1-e-stuff-crc with SETV vp0=1 first (OUT[0]
   1, OE 0: md Z kept, no model event) and the line high from 13, so every learn sample of the engine slots (14, 24, 34,
   44) has OUT[VP_A] before = the learned level 1: the latch write is not seen, part 3 never; parts 0, 1, 2, 4 as in
   l1-e-stuff-crc. lrn012_parts_noc is part 3 without "OUT before <> the learned level" (the plant lrn012-no-before) *)
let s11_l012_same =
  lay "s11-l012-same" ~e:1 ~l:1 ~check:0x11 ~rows:66 ~cfg:stuff_crc_cfg ~v:(from 13) [ setv 1 1; outb 0; wait_tick; outb 0; outcrc1; park ]
let lrn012_parts_noc v =
  List.filter (fun i -> i <> 3) (lrn012_parts v)
  @ (match vpa v with
      | Some a when eng_learn v && sample v a -> at (match s_of v a, ga v "OUT" with Some l, Some o -> (o lsr a) land 1 = l | _ -> false) 3
      | _ -> [])

let my_stims =
  [ d2_l001; l1_e_data; d2_l003; d2_l004; d2_l005; d2_l006; l1_d_ldrop; d2_l008; d2_l009; d2_l010; d2_l011; l1_e_stuff_crc; d2_l014; d2_l015; l1_e_overwrite;
    l1_e_discard; d2_l018; d2_l019; d2_l020; d2_l021; l1_rd121; d2_l023;
    (* round 2 *) d2_l001_stall; d2_l012_refill; d2_l018_oe; d2_l023_ph ;
    (* W7-S11 *) s11_l012_same ]
let stims = List.map pair my_stims

let expects : P.expect list =
  let e x bin k = ex x.lname bin "-" (fk x k) and n x bin = ex x.lname bin "-" P.Never in
  [ e d2_l001 "LRN-001" 12; e l1_e_data "LRN-002" 24; e d2_l003 "LRN-003" 6; e d2_l004 "LRN-004" 7; e d2_l005 "LRN-005" 14; e d2_l006 "LRN-006" 6;
    e l1_d_ldrop "LRN-007" 2; e d2_l008 "LRN-008" 3; e d2_l009 "LRN-009" 5; e d2_l010 "LRN-010" 13; e d2_l011 "LRN-011" 6; e l1_e_stuff_crc "LRN-012" 40;
    e l1_e_data "LRN-013" 20; e d2_l014 "LRN-014" 30; e d2_l015 "LRN-015" 56 (* corrected after the preview of run r1, measured first 372 = offset 56: WAIT TICK is met in the row after tick 10 (TICKP(c+1) = tick_d(c), isa 3.8), so OUTB at 12, OUTCRC at 13 and the ASSERT at 56, not 55 *); e l1_e_overwrite "LRN-016" 23; e l1_e_discard "LRN-017" 20; n d2_l018 "LRN-018" (* round 2 (ruling W6-46 (4)), was 10: d2-l018 never writes OE, so the tick 10 that emits the
      OUTB's bit (generic mode writes only OUT, isa 6.10.3 L5187) gives VP_A no model event (md Z before and after,
      isa 8.4.1-8.4.2): the bin's "predicted from the latches" is not shown there. Measured: run r3cd hit row 280 =
      offset 10 (raw/r3cd-20261202085052.txt L1601) is the tick row, where the round-1 predicate judged only "no learn
      slot"; d2-l018-oe (OE 1) is the hit case *);
    e d2_l019 "LRN-019" 11; e d2_l020 "LRN-020" 37; e d2_l021 "LRN-021" 3; e l1_rd121 "LRN-022" 10; n d2_l023 "LRN-023" (* round 2 (ruling W6-46 (4)), was 5: d2-l023's VP_B transitions are at offsets 5 and 15, both
      with ACC 0x400 before (ticks at 10, 20: measured, run r3cd, the hit row 279 = offset 5, L1606, and the engine
      tick rows 283, 293 of l1-e-stuff-crc's diag, L135-L137, same START-relative NCO 10.0), so the plain step gives
      0x500 = min(0xA00 / 2 + 0, 0x900), the re-phase value (isa 6.11 L5206): no row there tells "no re-phase"
      from a re-phase; d2-l023-ph (transitions at 7 and 17, ACC 0x700) is the hit case *);
    (* Never rows: the correct stuff value of l1-e-stuff-crc; no learn slot in d2-l018's DIFF set-up; the engine
       learn of l1-e-data never meets an instruction write in a sample row *)
    n l1_e_stuff_crc "LRN-014"; n d2_l018 "LRN-012"; n l1_e_data "LRN-009";
    (* round 2, written before the run from the stimulus comments *)
    n d2_l001_stall "LRN-001"; n d2_l012_refill "LRN-012"; e d2_l018_oe "LRN-018" 10; e d2_l023_ph "LRN-023" 7 ;
    (* W7-S11, written before the run: the 3 (c) red case *)
    n s11_l012_same "LRN-012" ]

let plants : P.plant list =
  [ { P.plant = "lrn009-learned-wins"; target = "LRN-009"; wrong = lrn009 ~learned_wins:true };
    { P.plant = "lrn013-rx-en-1"; target = "LRN-013"; wrong = lrn013 ~rx:true };
    { P.plant = "lrn016-valid-not-needed"; target = "LRN-016"; wrong = lrn016 ~any_valid:true };
    (* round 2: the round-1 forms, named for their defect *)
    { P.plant = "lrn001-stall-in-retire-row"; target = "LRN-001"; wrong = lrn001_w ~r1:true };
    { P.plant = "lrn012-refill-as-stuff"; target = "LRN-012"; wrong = parts 4 lrn012_parts_r1 };
    { P.plant = "lrn018-no-slot-only"; target = "LRN-018"; wrong = lrn018_w ~r1:true };
    { P.plant = "lrn023-no-discrimination"; target = "LRN-023"; wrong = lrn023_w ~r1:true } ;
    (* W7-S11 *)
    { P.plant = "lrn012-no-before"; target = "LRN-012"; wrong = parts 5 lrn012_parts_noc } ]

(* stated before the run: the learned level never beats SETV in d2-l009 (never); l1-e-data has RX_EN 0 (never);
   without the VALID clause l1-e-overwrite's first sample (slot of tick 10, sampled at 20, VALID 0 before) hits *)
let predict =
  [ pr "lrn009-learned-wins" d2_l009.lname "LRN-009" "-" (Some (rk d2_l009 5)) None;
    pr "lrn013-rx-en-1" l1_e_data.lname "LRN-013" "-" (Some (rk l1_e_data 20)) None;
    pr "lrn016-valid-not-needed" l1_e_overwrite.lname "LRN-016" "-" (Some (rk l1_e_overwrite 23)) (Some (rk l1_e_overwrite 20));
    (* round 2, stated before the run: the round-1 forms hit the red cases where the stimulus comments say *)
    pr "lrn001-stall-in-retire-row" d2_l001_stall.lname "LRN-001" "-" None (Some (rk d2_l001_stall 15));
    pr "lrn012-refill-as-stuff" d2_l012_refill.lname "LRN-012" "-" None (Some (rk d2_l012_refill 30));
    pr "lrn018-no-slot-only" d2_l018.lname "LRN-018" "-" None (Some (rk d2_l018 10));
    pr "lrn023-no-discrimination" d2_l023.lname "LRN-023" "-" None (Some (rk d2_l023 5)) ;
    (* W7-S11, stated before the run: without clause (c) s11-l012-same hits (part 3 at the sample 14). Stated as 40 (where
       l1-e-stuff-crc completes), measured 50 in the unjudged dev run d1 (docs/plans/w7-s11/raw/d1-20261216004500.txt,
       first=324 = row (t0 271 + 50): the SETV word moves the OUTB and OUTCRC1 one cycle later, so the CRC slot is the tick
       at 50), corrected before the red run *)
    pr "lrn012-no-before" s11_l012_same.lname "LRN-012" "-" None (Some (rk s11_l012_same 50)) ]

let batch : P.batch = { P.batch = "b20-lrn"; preds; stims; expects; plants }
