(* Batch b14-shift: SIM bins of area SHIFT (W4-N role 己, batch 2, 2026-11-22; contract tools/coverage/pred/README.md
   P.3-P.5): SHIFT-001 to 012, 020 to 024, 026 (18 predicates). Not in this batch: SHIFT-013 to 015, 019, 025 (packet-
   engine collisions: not done), SHIFT-016 to 018 (LEARN inserts: SHADOW with CHECK <> 0, unreachable in W4-W5, plan
   定3; W6-D2, 2026-12-02, after 定3 was lifted: SHIFT-016 and 017 predicated below (preds_d2), SHIFT-018 has no batch
   stimulus, reason at preds_d2 and in docs/plans/w6-d2/README.md). Written from isa 2.4 (ISR, OSR, trigger, autopush, autopull, precedence), 2.15 (SHIFT_CTL 0x00: [3:0] OSR_THR,
   [7:4] ISR_THR (0 = 16), [8] OSR_DIR, [9] ISR_DIR, [10] AUTOPULL, [11] AUTOPUSH, [12] NOSTALL, [13] TX_IDLE; next
   cycle) and the CTL table of 4.x (bank-0 clears from c+1), without the model's code. SHIFT_CTL is read as held in
   the row (the before export). An INB on a vpin other than the engine's receive vpin inserts VIS of that vpin in its
   cycle (Pv.vin); the stimuli keep RX_EN and TX_EN 0 and V constant. Readings: an LSB-first insert at ISR_CNT < 16
   replaces bit ISR_CNT by b ("writes b at position ISR_CNT"); SHIFT-008 checks the RX FIFO count, not the pushed
   word (the FIFO entries are not read here); SHIFT-002 is the per-insert MSB-first rule (the right-aligned field
   follows from it). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

let sctl v i = cfg v i 0x00
let b2i b = if b then 1 else 0
let thr_f f = if f = 0 then 16 else f
let gv v i n = Option.value ~default:(-1) (cb v i n)
let gva v i n = Option.value ~default:(-1) (ca v i n)

(* ---- ISR ---- *)
type ins = { b : int; isr : int; cnt : int; dir : bool; thr : int; thrf : int; ap : bool; ns : bool; trig : bool }

let ins_rule ~dir ~cnt ~isr ~b =
  if dir then ((((isr lsl 1) land 0xFFFF) lor b), min (cnt + 1) 16)
  else if cnt >= 16 then (isr, 16)
  else ((isr land lnot (1 lsl cnt)) lor (b lsl cnt), cnt + 1)

let mk_ins v i w =
  match vin v i (fld w 6 5), cb v i "ISR", cb v i "ISR_CNT", sctl v i with
  | Some b, Some isr, Some cnt, Some s ->
    let thrf = fld s 7 4 in
    let thr = thr_f thrf in
    Some { b; isr; cnt; dir = bit s 9; thr; thrf; ap = bit s 11; ns = bit s 12; trig = cnt < 16 && cnt + 1 = thr }
  | _ -> None

(* an INB of core i retiring in this row *)
let inb v i = match wret v i with Some w when is_inb w && not (reset_op v i) -> mk_ins v i w | _ -> None

(* the after state of an insert matches isa 2.4 *)
let ins_ok v i x =
  let isr1, cnt1 = ins_rule ~dir:x.dir ~cnt:x.cnt ~isr:x.isr ~b:x.b in
  if x.ap && x.trig then
    let rc = gv v i "RXF.COUNT" in
    let full = rc = depth v in
    ca v i "ISR" = Some 0 && ca v i "ISR_CNT" = Some 0 && ca v i "BITC" = Some 1
    && (if full then x.ns && ca v i "OVERRUN" = Some 1 && gva v i "RXF.COUNT" = rc else gva v i "RXF.COUNT" = rc + 1)
  else ca v i "ISR" = Some isr1 && ca v i "ISR_CNT" = Some cnt1 && ca v i "BITC" = Some (if x.trig then 1 else 0)

let ins_hit f () v = uniq (List.concat_map (fun i -> match inb v i with Some x when ins_ok v i x -> f v i x | _ -> []) cores)

(* SHIFT-001 (label: the position ISR_CNT before); [msb] (plant): the MSB-first rule for an LSB-first insert *)
let sh001 ~msb () v =
  uniq
    (List.concat_map
       (fun i ->
          match inb v i with
          (* fix 4 (review 3.27, ruling 69): b differs from the bit it replaces, so that the position is shown *)
          | Some x when (not x.dir) && x.thr = 16 && x.cnt < 16 && (not x.ap) && (x.isr lsr x.cnt) land 1 <> x.b ->
            if msb then (if ins_ok v i { x with dir = true } then [ P.dec x.cnt ] else []) else if ins_ok v i x then [ P.dec x.cnt ] else []
          | _ -> [])
       cores)

let sh002 = ins_hit (fun _ _ x -> if x.dir && x.cnt >= 1 && x.cnt < 16 then P.one else [])
let sh003 = ins_hit (fun v i x -> if x.trig && (not x.ap) && List.mem x.thrf [ 0; 1; 8; 9; 15 ] && ca v i "BITC" = Some 1 then [ P.dec x.thrf ] else [])
let sh005 = ins_hit (fun _ _ x -> if x.cnt = 16 then [ (if x.dir then "MSB" else "LSB") ] else [])
(* SHIFT-008 (fix 3, review 3.28: the batch-2 reading "the count only" is withdrawn): the pushed word, entry COUNT of
   the RX FIFO after, is zext(ISR[THR-1:0]) of the ISR after the insert, and that ISR has a bit set above THR - 1 *)
let sh008 =
  ins_hit (fun v i x ->
      let isr1, _ = ins_rule ~dir:x.dir ~cnt:x.cnt ~isr:x.isr ~b:x.b in
      let c = gv v i "RXF.COUNT" in
      if x.ap && x.trig && c >= 0 && c < depth v && ca v i (sp "RXF.%d" c) = Some (isr1 land mask x.thr) && isr1 land lnot (mask x.thr) land 0xFFFF <> 0
      then P.one else [])
let sh010 = ins_hit (fun v i x -> if x.ap && x.trig && x.ns && gv v i "RXF.COUNT" = depth v then P.one else [])

(* SHIFT-009: an INB stalled by autopush into a full RX FIFO (NOSTALL 0): ISR, ISR_CNT, BITC and the count unchanged.
   Fix 3 (review 3.29): also ISR_THR >= 2, a side-set (e = 1) whose target latch differs from its level before, OUT
   and OE unchanged (the side-set waits), and TICKP 1 before and after in a row without a delivered tick (the stall
   consumes nothing) *)
let ss_pending v i w =
  bit w 4
  && (match cb v i (if bit w 1 then "OE" else "OUT") with Some l -> bit l (fld w 3 2) <> bit w 0 | None -> false)
  && ca v i "OUT" = cb v i "OUT" && ca v i "OE" = cb v i "OE"

(* [old] (plant, fix 3): the batch-2 predicate, without the side-set, THR and TICKP conditions *)
let sh009 ~old () v =
  hit
    (any (fun i ->
         stall_x v i
         && (old || ((not (tick_d v i)) && cb v i "TICKP" = Some 1 && ca v i "TICKP" = Some 1))
         && (match word_x v i with
             | Some w when is_inb w ->
               (old || ss_pending v i w) && (match mk_ins v i w with Some x -> x.ap && x.trig && (old || x.thr >= 2) && not x.ns | None -> false)
             | _ -> false)
         && gv v i "RXF.COUNT" = depth v
         && List.for_all (fun n -> ca v i n = cb v i n) [ "ISR"; "ISR_CNT"; "BITC"; "RXF.COUNT" ]))

(* per-core word trackers: [seen] a triggering insert with AUTOPUSH 0 in this word; [low] a CFGW SHIFT_CTL lowered
   ISR_THR below ISR_CNT in this word; [ldir] the ISR_DIR of the last insert of this word. A word ends when ISR_CNT
   after is 0. *)
let word_trk f () =
  let seen = per_core false and low = per_core false and ldir = per_core None in
  fun v ->
    on_rst v seen false;
    on_rst v low false;
    on_rst v ldir None;
    uniq
      (List.concat_map
         (fun i ->
            let r = match inb v i with Some x when ins_ok v i x -> f x seen.(i) low.(i) ldir.(i) | _ -> [] in
            (match inb v i with
             | Some x when ins_ok v i x -> (if x.trig && not x.ap then seen.(i) <- true); ldir.(i) <- Some x.dir
             | _ -> ());
            (match cfgw_ret v i with
             | Some (0, s) -> (match ca v i "ISR_CNT" with Some c when thr_f (fld s 7 4) < c -> low.(i) <- true | _ -> ())
             | _ -> ());
            if ca v i "ISR_CNT" = Some 0 || reset_op v i then (seen.(i) <- false; low.(i) <- false; ldir.(i) <- None);
            r)
         cores)

let sh004 = word_trk (fun x seen _ _ -> if seen && x.cnt >= x.thr && x.cnt < 16 && not x.trig then P.one else [])
let sh006 = word_trk (fun x _ low _ -> if low && x.cnt >= x.thr && x.cnt < 16 && not x.trig then P.one else [])
let sh007 = word_trk (fun x _ _ ld -> match ld with Some d when x.cnt > 0 && d <> x.dir -> P.one | _ -> [])

let ctl0 w = is_ctl w && not (bit w 7)

let sh011 () v =
  uniq
    (List.concat_map
       (fun i ->
          if cb v i "BITC" = Some 1 && ca v i "BITC" = Some 0 then (
            match wret v i with
            | Some w when is_inb w -> (match inb v i with Some x when (not x.trig) && ins_ok v i x -> [ "insert" ] | _ -> [])
            | Some w when is_mov w && fld w 5 3 = 2 -> [ "MOV_ISR" ]
            | Some w when is_push w && fld w 6 5 = 0 -> [ "PUSH_ISR" ]
            | Some w when ctl0 w && bit w 2 && ca v i "ISR" = Some 0 && ca v i "ISR_CNT" = Some 0 -> [ "CLR_ISR" ]
            | _ -> [])
          else [])
       cores)

let sh012 () v =
  uniq
    (List.concat_map
       (fun i ->
          match wret v i with
          | Some w when ctl0 w ->
            let nz a b = gv v i a > 0 || gv v i b > 0 and z a b = ca v i a = Some 0 && ca v i b = Some 0 in
            (if bit w 2 && nz "ISR" "ISR_CNT" && z "ISR" "ISR_CNT" && ca v i "BITC" = Some 0 then [ "CLR_ISR" ] else [])
            @ if bit w 3 && nz "OSR" "OSR_CNT" && z "OSR" "OSR_CNT" then [ "CLR_OSR" ] else []
          | _ -> [])
       cores)

(* ---- OSR ---- *)
type ob = { vp : int; osr : int; ocnt : int; odir : bool; othr : int; apl : bool; ons : bool; idle : int }

let outb v i =
  match wret v i with
  | Some w when is_outb w && not (reset_op v i) -> (
      match cb v i "OSR", cb v i "OSR_CNT", sctl v i with
      | Some osr, Some ocnt, Some s ->
        Some { vp = fld w 6 5; osr; ocnt; odir = bit s 8; othr = thr_f (fld s 3 0); apl = bit s 10; ons = bit s 12; idle = b2i (bit s 13) }
      | _ -> None)
  | _ -> None

let shift_out ~dir ~thr o = ((if dir then (o lsr (thr - 1)) land 1 else o land 1), if dir then (o lsl 1) land 0xFFFF else o lsr 1)
let out_a v i vp = Option.map (fun x -> (x lsr vp) land 1) (ca v i "OUT")

(* the plain path (no autopull load): output-end bit, shift, OSR_CNT <- max(OSR_CNT - 1, 0) *)
let plain_ok v i x =
  (not (x.apl && x.ocnt = 0))
  &&
  let bo, o' = shift_out ~dir:x.odir ~thr:x.othr x.osr in
  ca v i "OSR" = Some o' && ca v i "OSR_CNT" = Some (max (x.ocnt - 1) 0) && out_a v i x.vp = Some bo

let sh020 () v =
  uniq
    (List.concat_map
       (fun i ->
          match outb v i with
          | Some x when x.ocnt >= 1 && (x.othr = 16 || x.othr = 9) && plain_ok v i x -> [ sp "%s-%d" (if x.odir then "MSB" else "LSB") x.othr ]
          (* fix 4 (review 3.30, ruling 69): the saturation case: an OUTB at OSR_CNT 0 without an autopull load (the
             plain path: output and shift as the rule says) leaves OSR_CNT 0 *)
          | Some x when x.ocnt = 0 && plain_ok v i x -> [ "sat" ]
          | _ -> [])
       cores)

let sh021 () v =
  uniq
    (List.concat_map
       (fun i ->
          match outb v i with
          | Some x when x.ocnt = 0 && (not x.apl) && plain_ok v i x ->
            let bo, _ = shift_out ~dir:x.odir ~thr:x.othr x.osr in
            if x.odir && bo = 0 then [ "MSB" ] else if (not x.odir) && x.othr < 16 && bo = 1 then [ "LSB" ] else []
          | _ -> [])
       cores)

(* the TX FIFO words of core i as pushed by the host, valid while their number equals TXF.COUNT *)
let txq_step q v i =
  if v.P.rst || reset_op v i || cb v i "TXF.COUNT" = Some 0 then q.(i) <- Some [];
  let head = match q.(i) with Some (h :: _ as l) when Some (List.length l) = cb v i "TXF.COUNT" -> Some h | _ -> None in
  let pushed = match host_push v i, op v with Some true, Some o -> [ data o land 0xFFFF ] | _ -> [] in
  (match q.(i), cb v i "TXF.COUNT", ca v i "TXF.COUNT" with
   | Some l, Some c0, Some c1 ->
     let l = l @ pushed in
     q.(i) <- (match c0 + List.length pushed - c1 with 0 -> Some l | 1 -> (match l with _ :: t -> Some t | [] -> None) | _ -> None)
   | _ -> q.(i) <- None);
  head

let sh022 () =
  let q = per_core (Some []) in
  fun v ->
    uniq
      (List.concat_map
         (fun i ->
            let head = txq_step q v i in
            match outb v i, head with
            | Some x, Some h when x.apl && x.ocnt = 0 && gv v i "TXF.COUNT" >= 1 && host_push v i = None ->
              let bo, o' = shift_out ~dir:x.odir ~thr:x.othr h in
              if ca v i "OSR" = Some o' && ca v i "OSR_CNT" = Some (x.othr - 1) && out_a v i x.vp = Some bo && gva v i "TXF.COUNT" = gv v i "TXF.COUNT" - 1
              then P.one else []
            | _ -> [])
         cores)

let sh023 () v =
  uniq
    (List.concat_map
       (fun i ->
          match outb v i with
          (* fix 3 (review 3.31): UNDERRUN rising, OSR <> 0 (so "OSR kept" is shown) and the output bit before <> TX_IDLE *)
          | Some x
            when x.apl && x.ons && x.ocnt = 0 && gv v i "TXF.COUNT" = 0 && host_push v i = None && cb v i "UNDERRUN" = Some 0 && x.osr <> 0
                 && (match cb v i "OUT" with Some o -> (o lsr x.vp) land 1 <> x.idle | None -> false) ->
            if ca v i "UNDERRUN" = Some 1 && ca v i "OSR" = Some x.osr && ca v i "OSR_CNT" = Some 0 && out_a v i x.vp = Some x.idle then [ P.dec x.idle ] else []
          | _ -> [])
       cores)

(* SHIFT-024: after a CFGW SHIFT_CTL that changes OSR_THR with OSR_CNT > 0 after it, the next OUTB (MSB-first)
   outputs bit (new THR - 1), which differs from bit (old THR - 1) *)
let sh024 () =
  let pend = per_core None in
  fun v ->
    on_rst v pend None;
    uniq
      (List.concat_map
         (fun i ->
            let r =
              match pend.(i), outb v i with
              | Some old, Some x ->
                pend.(i) <- None;
                if x.odir && x.othr <> old && x.ocnt >= 1 && plain_ok v i x && (x.osr lsr (x.othr - 1)) land 1 <> (x.osr lsr (old - 1)) land 1 then P.one else []
              | _ -> []
            in
            (match cfgw_ret v i, sctl v i with
             | Some (0, s), Some s0 when fld s 3 0 <> fld s0 3 0 && gva v i "OSR_CNT" > 0 -> pend.(i) <- Some (thr_f (fld s0 3 0))
             | _ -> ());
            if reset_op v i then pend.(i) <- None;
            r)
         cores)

(* SHIFT-026: a load of OSR (PULL OSR, MOV OSR, LDI OSR) with OSR_THR 16, then 8 OUTBs whose outputs are the word's
   [7:0] LSB-first or [15:8] MSB-first: hit at the 8th *)
let is_load w = (is_pull w && fld w 6 5 = 0) || (is_mov w && fld w 5 3 = 3) || (is_ldi w && fld w 12 11 = 3)

let sh026 () =
  let st = per_core None in
  fun v ->
    on_rst v st None;
    uniq
      (List.concat_map
         (fun i ->
            let r =
              match outb v i, st.(i) with
              | Some x, Some (w, j, d) ->
                let e = if d then (w lsr (15 - j)) land 1 else (w lsr j) land 1 in
                if x.odir = d && x.othr = 16 && out_a v i x.vp = Some e && ca v i "OSR_CNT" = Some (15 - j) then
                  if j = 7 then (st.(i) <- None; [ (if d then "MSB" else "LSB") ]) else (st.(i) <- Some (w, j + 1, d); [])
                else (st.(i) <- None; [])
              | Some _, None -> []
              | None, _ ->
                (match wret v i with
                 | Some w when is_load w -> st.(i) <- None
                 | _ -> if ca v i "OSR" <> cb v i "OSR" || ca v i "OSR_CNT" <> cb v i "OSR_CNT" then st.(i) <- None);
                []
            in
            (match wret v i, sctl v i, ca v i "OSR" with
             | Some w, Some s, Some o when is_load w && thr_f (fld s 3 0) = 16 && ca v i "OSR_CNT" = Some 16 -> st.(i) <- Some (o, 0, bit s 8)
             | _ -> ());
            if reset_op v i then st.(i) <- None;
            r)
         cores)


(* W6-D2 (2026-12-02, plan 定3 lifted, ruling W6-25): the LEARN-insert collisions of isa 2.4 (rows 5 and 6, L789-L790)
   with a LEARN insert (d2_learned below: a direct learn sample of 8.10.2, L7636-L7648, or an engine-learn tick that
   consumes a level, 8.10.3) in the row in which
   SHIFT-016: an INB or INBC that inserts retires: one bit inserted (ISR_CNT + 1), the bit at the old ISR_CNT position
     (LSB-first) is the instruction's (INB: s of its vpin; INBC: its condition value) and not the learned level, OVERRUN 1;
   SHIFT-017: a PUSH retires: one RX word more, the learned bit not inserted (PUSH ISR: ISR_CNT 0 after; any other
     source: ISR_CNT unchanged), OVERRUN 1.
   SHIFT-018 (with a packet-engine action) has no stimulus: its V2 case (lrn/trav-lrn-r7-ins) needs packet receive
   from a USB host peer, which a batch stimulus does not build (docs/plans/w6-d2/README.md). *)
(* the learned bit of a LEARN insert in this row (isa 2.4 L792: a direct learn sample, 8.10.2; or the engine-learn tick
   that consumes a level, 8.10.3 L7656-L7663: LEARN.VALID 1 -> 0, the level LEARN.LVL as held), if any *)
let d2_learned v =
  match List.find_opt (fun p -> B19_shd.sample v p) B19_shd.pins with
  | Some p -> B19_shd.s_of v p
  | None ->
    if tick v 0 && B19_shd.eng_learn v && cb v 0 "LEARN.VALID" = Some 1 && ca v 0 "LEARN.VALID" = Some 0 then cb v 0 "LEARN.LVL" else None
let sh016 () v =
  hit
    (match d2_learned v, wret v 0, cb v 0 "ISR_CNT", ca v 0 "ISR_CNT", ca v 0 "ISR" with
     | Some lv, Some w, Some c0, Some c1, Some isr when (is_inb w || is_inbc w) && c1 = c0 + 1 && c0 < 16 && ca v 0 "OVERRUN" = Some 1 ->
       let ib = if is_inb w then vin v 0 ((w lsr 5) land 3) else Option.map (fun b -> if b then 1 else 0) (cval v 0 w) in
       let got = match sctl v 0 with Some s when bit s 9 -> isr land 1 | _ -> (isr lsr c0) land 1 in
       ib = Some got && Some lv <> ib
     | _ -> false)
let sh017 () v =
  hit
    (match d2_learned v, wret v 0, cb v 0 "RXF.COUNT", ca v 0 "RXF.COUNT" with
     | Some _, Some w, Some n0, Some n1 when is_push w && n1 = n0 + 1 && ca v 0 "OVERRUN" = Some 1 ->
       if (w lsr 5) land 3 = 0 then ca v 0 "ISR_CNT" = Some 0 else ca v 0 "ISR_CNT" = cb v 0 "ISR_CNT"
     | _ -> false)
let preds_d2 = B19_shd.sw [ { P.id = "SHIFT-016"; cases = P.Single; make = sh016 }; { P.id = "SHIFT-017"; cases = P.Single; make = sh017 } ]

let ls l = P.Labels l

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  let l id c f = { P.id; cases = ls c; make = f } in
  [ { P.id = "SHIFT-001"; cases = P.Dec (0, 15); make = sh001 ~msb:false }; s "SHIFT-002" sh002;
    l "SHIFT-003" [ "0"; "1"; "8"; "9"; "15" ] sh003; s "SHIFT-004" sh004; l "SHIFT-005" [ "LSB"; "MSB" ] sh005; s "SHIFT-006" sh006;
    s "SHIFT-007" sh007; s "SHIFT-008" sh008; s "SHIFT-009" (sh009 ~old:false); s "SHIFT-010" sh010;
    l "SHIFT-011" [ "insert"; "MOV_ISR"; "PUSH_ISR"; "CLR_ISR" ] sh011; l "SHIFT-012" [ "CLR_ISR"; "CLR_OSR" ] sh012;
    (* fix 4 (ruling 69): the case "sat" (OSR_CNT decrements saturating at 0) declared; review 3.30 *)
    l "SHIFT-020" [ "MSB-16"; "MSB-9"; "LSB-16"; "LSB-9"; "sat" ] sh020; l "SHIFT-021" [ "LSB"; "MSB" ] sh021; s "SHIFT-022" sh022;
    l "SHIFT-023" [ "0"; "1" ] sh023; s "SHIFT-024" sh024; l "SHIFT-026" [ "LSB"; "MSB" ] sh026 ]
  @ preds_d2

(* ---- stimulus shift-a (core0, ISR; Pv.row c = c + 3) ----
   V bit 0 = 1 from counter 2 (V is 0 in the two cycles after the reset block) and bit 1 = 0, VPIN_IN 0x3210: INB vp0 (0xC500) inserts 1, INB vp1 (0xC520) inserts 0;
   a run of n INBs uses the pattern 1, 1, 0, 1, 1, 0, ... Each block starts after a host STOP (the core parked),
   SHIFT_CTL by host WCFG and WREG PC while HALTED; START s: refetch s+1, the block's first PC at s+2, one PC per cycle.
   A (sA 370, SHIFT_CTL 0): PC 0-15 16 INBs (positions 0..15: SHIFT-001 at sA+2+k; the 16th triggers, field 0: +17);
     16 INB at ISR_CNT 16 (LSB discarded, BITC 1 -> 0: +18); 17 PARK.
   B (sB 400, 0x0010: ISR_THR 1): 18 PUSH ISR (BITC 0); 19 INB (trigger, field 1: +3); 20 PUSH ISR (BITC 1 -> 0: +4);
     21 INB; 22 MOV ISR,X (+6); 23 INB; 24 CTL CLR_ISR (ISR_CNT 1 -> 0, BITC 1 -> 0: +8); 25 PARK. RX FIFO: 2 words.
   C (sC 420, 0x0080: ISR_THR 8): 26-33 8 INBs (trigger, field 8: +9); 34 INB at ISR_CNT 8 (no trigger: +10); 35 CTL
     CLR_ISR; 36 LDI X,#0x90; 37 CFGW SHIFT_CTL,X (THR 9); 38-46 9 INBs (field 9: +22); 47 CLR_ISR; 48 LDI X,#0xF0; 49
     CFGW; 50-64 15 INBs (field 15: +40); 65 CLR_ISR; 66 LDI X,#0x200; 67 CFGW (MSB-first, THR 16); 68-84 17 INBs (the
     2nd MSB insert +45; the 17th at ISR_CNT 16: +60); 85 CLR_ISR; 86-89 4 INBs; 90 LDI X,#0x220; 91 CFGW (THR 2 below
     ISR_CNT 4); 92 INB (no trigger: +68); 93 LDI X,#0; 94 CFGW (LSB-first); 95 INB (direction changed mid-word: +71);
     96 CLR_ISR; 97 PARK.
   D (sD 505, 0x0810: AUTOPUSH, THR 1): 98-103 6 INBs (autopush with room, the first +2; the RX FIFO fills to 8); 104
     INB stalls (full, NOSTALL 0) from +8; STOP sD+20; host SHIFT_CTL 0x1810 (NOSTALL 1); START sE 530: 104 again
     at sE+2 (dropped, OVERRUN); 105 PARK. *)
let inb1 = 0xC500
let inb0 = 0xC520
let pat n = List.init n (fun k -> if k mod 3 = 2 then inb0 else inb1)
let park = 0x6500
let clr_isr = 0xD104
let cfgw_s = 0xD000

let prog_sa =
  pat 16 @ [ inb1; park ]
  @ [ 0xC680; inb1; 0xC680; inb1; 0xCF10; inb1; clr_isr; park ]
  @ pat 8 @ [ inb1; clr_isr; 0x8090; cfgw_s ] @ pat 9 @ [ clr_isr; 0x80F0; cfgw_s ] @ pat 15 @ [ clr_isr; 0x8200; cfgw_s ] @ pat 17
  @ [ clr_isr ] @ pat 4 @ [ 0x8220; cfgw_s; inb1; 0x8000; cfgw_s; inb1; clr_isr; park ]
  @ pat 6 @ [ inb1; park ]

let sa = 370
let sb = 400
let sc = 420
let sd = 505
let se = 530

let blk u s pc cfgv = [ (s - 5, B.ctrl u 2); (s - 3, B.wcfg u 0x00 cfgv); (s - 2, B.wreg u 3 pc); (s, B.ctrl u 1) ]

let s_a =
  stim ~len:560 ~vs:(fun c -> b2i (c >= 2))
    (prog 0 0 256 prog_sa
     @ [ (362, B.wcfg 0 0x11 0x3210); (sa, B.ctrl 0 1) ]
     @ blk 0 sb 18 0x0010 @ blk 0 sc 26 0x0080 @ blk 0 sd 98 0x0810
     @ [ (sd + 20, B.ctrl 0 2); (sd + 23, B.wcfg 0 0x00 0x1810); (se, B.ctrl 0 1) ])

(* ---- stimulus shift-b (core1, OSR; OUTB vp1 = 0xC420 to the direct latch out[1]) ----
   The host pushes W1 0x5AC3, W2 0x3C96, W3 0xFE55, W4 0x0155, W5 0x0108, W6 0x1234 before START.
   P (sP 330, SHIFT_CTL 0: LSB, THR 16): 0 PULL OSR (W1); 1-8 8 OUTBs (the first +3; the 8th +10: [7:0] LSB-first);
     9 CTL CLR_OSR (+11); 10 PARK.
   Q (sQ 355, 0x0100: MSB, THR 16): 11 PULL OSR (W2); 12-19 8 OUTBs (+3, +10); 20 CLR_OSR; 21 PARK.
   R (sR 380, 0x0009: LSB, THR 9): 22 PULL OSR (W3); 23-31 9 OUTBs (+3); 32 OUTB at OSR_CNT 0 (bit 9 of W3 = 1: +12);
     33 CLR_OSR; 34 PARK.
   S (sS 405, 0x0109: MSB, THR 9): 35 PULL OSR (W4); 36-44 9 OUTBs (+3); 45 OUTB at OSR_CNT 0 (outputs 0: +12); 46 PULL
     OSR (W5); 47 OUTB; 48 LDI X,#0x105; 49 CFGW SHIFT_CTL,X (OSR_THR 5, OSR_CNT 8); 50 OUTB (bit 4 = 1, bit 8 = 0:
     +17); 51 CLR_OSR; 52 PARK.
   T (sT 435, 0x0400: AUTOPULL): 53 OUTB at OSR_CNT 0 (loads W6: +2); 54 PARK.
   U (sU 450, 0x1400: AUTOPULL, NOSTALL, TX_IDLE 0): 55 CLR_OSR; 56 OUTB, TX FIFO empty (+3); 57 PARK.
   V (sV 465, 0x3400: TX_IDLE 1): 58 OUTB (+2); 59 PARK. *)
let outb1 = 0xC420
let clr_osr = 0xD108
let pull_osr = 0xC600
let outs n = List.init n (fun _ -> outb1)

let prog_sb =
  [ pull_osr ] @ outs 8 @ [ clr_osr; park ]
  @ [ pull_osr ] @ outs 8 @ [ clr_osr; park ]
  @ [ pull_osr ] @ outs 10 @ [ clr_osr; park ]
  @ [ pull_osr ] @ outs 10 @ [ pull_osr; outb1; 0x8105; cfgw_s; outb1; clr_osr; park ]
  @ [ outb1; park; clr_osr; outb1; park; outb1; park ]

let sp_ = 330
let sq = 355
let sr = 380
let ss = 405
let st_ = 435
let su = 450
let sv = 465

let s_b =
  stim ~len:490 ~vs:(fun c -> b2i (c >= 2))
    (prog 1 0 256 prog_sb
     @ List.mapi (fun k w -> (316 + k, B.push 1 w)) [ 0x5AC3; 0x3C96; 0xFE55; 0x0155; 0x0108; 0x1234 ]
     @ [ (sp_, B.ctrl 1 1) ]
     @ blk 1 sq 11 0x0100 @ blk 1 sr 22 0x0009 @ blk 1 ss 35 0x0109 @ blk 1 st_ 53 0x0400 @ blk 1 su 55 0x1400 @ blk 1 sv 58 0x3400)

(* ---- stimulus shift-c (fix 3, 2026-11-22; review 3.28, 3.29, 3.31) ----
   core0 (SHIFT_CTL 0x0840: AUTOPUSH, ISR_THR 4, LSB-first; VPIN_IN 0x3210, V bit 0 = 1; NCO_PER 4.0: ticks in 304,
   308, ..., delivered (no direction); START 300: PC p in 302 + p): 0 LDI X,#0x7F0; 1 MOV ISR,X (ISR 0x7F0, ISR_CNT 0);
   2-5 INB vp0 (positions 0-3; the 4th triggers in 307 with ISR 0x7FF after the insert: RX FIFO <- zext(ISR[3:0]) =
   0x000F: SHIFT-008 in 307); 6-12 PUSH X (308-314: RX FIFO full, 8 words); 13, 14 NOP, host SHIFT_CTL 0x0820 in 316 (AUTOPUSH,
   ISR_THR 2 from 317; corrected after run r1: the stimulus had LDI X,#0x820 and CFGW, but 0x820 does not fit the
   11-bit LDI immediate, so 0x8820 is LDI Y,#0x20 and the CFGW wrote 0x7F0: no autopush, no stall); 15 INB vp0 (317: ISR_CNT 0 -> 1, consumes the tick of 316); 16 INB vp0, ss
   vp3.OUT=1 (its insert triggers into the full RX FIFO with NOSTALL 0: stalls from 318 on, TICKP 0 in 318, 319; the
   tick of 320 is delivered, TICKP 1 from 321): SHIFT-009 in 321 (TICKP 1 before and after, no delivered tick, OUT
   unchanged with out[3] = 0, not the side-set level 1).
   core1 (SHIFT_CTL 0x1409: NOSTALL, AUTOPULL, OSR_THR 9, LSB-first, TX_IDLE 0; one host word 0xFFFF; START 350): 0
   PULL OSR (352: OSR 0xFFFF, OSR_CNT 9, TX FIFO empty); 1-9 OUTB vp1 (353-361: out[1] 1, then OSR 0x7F, OSR_CNT 0);
   10 OUTB vp1 (362: autopull from the empty TX FIFO under NOSTALL: UNDERRUN 0 -> 1, OSR 0x7F kept, out[1] 1 -> TX_IDLE
   0: SHIFT-023 0); 11 CTL CLR_UNDERRUN (363), host SHIFT_CTL 0x3409 (TX_IDLE 1) in 363; 12 NOP; 13 OUTB vp1 (365:
   UNDERRUN 0 -> 1, OSR 0x7F kept, out[1] 0 -> 1: SHIFT-023 1); 14 PARK. *)
let s_c =
  stim ~len:380 ~vs:(fun c -> b2i (c >= 2))
    (prog 0 0 256 ([ 0x87F0; 0xCF10 ] @ List.init 4 (fun _ -> inb1) @ List.init 7 (fun _ -> 0xC6A0) @ [ 0x2500; 0x2500; inb1; 0xC51D ])
     @ prog 1 0 273 ([ pull_osr ] @ outs 10 @ [ 0xD101; 0x2500; outb1; park ])
     @ seq 288 [ B.wcfg 0 0x00 0x0840; B.wcfg 0 0x11 0x3210; B.wcfg 0 0x02 0x0400; B.wcfg 1 0x00 0x1409; B.push 1 0xFFFF ]
     @ [ (300, B.ctrl 0 1); (316, B.wcfg 0 0x00 0x0820); (350, B.ctrl 1 1); (363, B.wcfg 1 0x00 0x3409) ])

(* ---- stimulus shift-d (fix 4, 2026-11-22; review 3.27, ruling 69): core0 (SHIFT_CTL 0: LSB-first, THR 16; VPIN_IN
   0x3210, V bit 0 = 1, bit 1 = 0; one host word 0x4924, the complement of the pattern 1, 1, 0 over 16 bits; START
   300: PC p in 302 + p): 0 PULL X; 1 MOV ISR,X (ISR 0x4924, ISR_CNT 0); 2-17 16 INBs of the pattern 1, 1, 0, ...
   (positions 0..15 in 304 + k, each writes the complement of the bit it replaces: SHIFT-001 k); 18 PARK *)
let s_d = stim ~len:340 ~vs:(fun c -> b2i (c >= 2)) (prog 0 0 256 ([ 0xC620; 0xCF10 ] @ pat 16 @ [ park ]) @ seq 280 [ B.wcfg 0 0x11 0x3210; B.push 0 0x4924 ] @ [ (300, B.ctrl 0 1) ])

let expects : P.expect list =
  let a = ex "shift-a" and b = ex "shift-b" in
  let f c = P.First (row c) in
  (* fix 4, corrected (positions 2, 5, 8, 11, 14 were sa + 2 + k): review 3.27 / ruling 69, the insert must change
     the bit at the position (b differs from it); block A inserts b = 0 into a 0 bit at those positions. Position 5 is
     shown by the LSB-first insert of PC 95 (sc + 71: b = 1 into bit 5 = 0 of the MSB-first word 0x1B); 2, 8, 11, 14
     by shift-d *)
  List.init 16 (fun k -> a "SHIFT-001" (P.dec k) (if k = 5 then f (sc + 71) else if k mod 3 = 2 then P.Never else f (sa + 2 + k)))
  @ [ a "SHIFT-002" "-" (f (sc + 45)); a "SHIFT-003" "0" (f (sa + 17)); a "SHIFT-003" "1" (f (sb + 3)); a "SHIFT-003" "8" (f (sc + 9));
      a "SHIFT-003" "9" (f (sc + 22)); a "SHIFT-003" "15" (f (sc + 40)); a "SHIFT-004" "-" (f (sc + 10)); a "SHIFT-005" "LSB" (f (sa + 18));
      a "SHIFT-005" "MSB" (f (sc + 60)); a "SHIFT-006" "-" (f (sc + 68)); a "SHIFT-007" "-" (f (sc + 71)); a "SHIFT-008" "-" P.Never (* fix 3, corrected (was sd + 2): review 3.28, the pushed word must be zext(ISR[THR-1:0]) with ISR bits above THR - 1 set; block D inserts into an ISR of 0 *);
      a "SHIFT-009" "-" P.Never (* fix 3, corrected (was sd + 8): review 3.29, a side-set, THR >= 2 and a stall row with TICKP 1 and no delivered tick are required; the INB of block D has no side-set, THR 1 and P 1.0 *); a "SHIFT-010" "-" (f (se + 2)); a "SHIFT-011" "insert" (f (sa + 18)); a "SHIFT-011" "PUSH_ISR" (f (sb + 4));
      a "SHIFT-011" "MOV_ISR" (f (sb + 6)); a "SHIFT-011" "CLR_ISR" (f (sb + 8)); a "SHIFT-012" "CLR_ISR" (f (sb + 8));
      b "SHIFT-012" "CLR_OSR" (f (sp_ + 11)); b "SHIFT-020" "LSB-16" (f (sp_ + 3)); b "SHIFT-020" "MSB-16" (f (sq + 3));
      b "SHIFT-020" "LSB-9" (f (sr + 3)); b "SHIFT-020" "MSB-9" (f (ss + 3)); b "SHIFT-021" "LSB" (f (sr + 12)); b "SHIFT-021" "MSB" (f (ss + 12));
      b "SHIFT-022" "-" (f (st_ + 2)); b "SHIFT-023" "0" P.Never; b "SHIFT-023" "1" P.Never (* fix 3, corrected (were su + 3, sv + 2): review 3.31, a rising UNDERRUN, OSR <> 0 and out <> TX_IDLE before are required; OSR is 0 at su + 3 and UNDERRUN already 1 at sv + 2 *); b "SHIFT-024" "-" (f (ss + 17));
      b "SHIFT-026" "LSB" (f (sp_ + 10)); b "SHIFT-026" "MSB" (f (sq + 10)) ]
  (* fix 3 (2026-11-22): shift-c, written before the predicates were changed (red on the old SHIFT-009: first in 318,
     the first stall row) *)
  @ (let c = ex "shift-c" in [ c "SHIFT-008" "-" (f 307); c "SHIFT-009" "-" (f 321); c "SHIFT-023" "0" (f 362); c "SHIFT-023" "1" (f 365) ])
  (* fix 4 (2026-11-22): shift-d and the SHIFT-020 sat case of shift-b (the OUTB of PC 32 at OSR_CNT 0, no autopull:
     OSR_CNT stays 0), written before the predicates were changed (red on the old ones: SHIFT-020 has no sat hit) *)
  @ (let d = ex "shift-d" in List.init 16 (fun k -> d "SHIFT-001" (P.dec k) (f (304 + k))))
  @ [ b "SHIFT-020" "sat" (f (sr + 12)) ]
  (* W6-D2 (2026-12-02): the LEARN-insert collisions on the stimuli of test/lockstep/lrn (set lrn1, B19_shd); written
     before the run from their case comments: the sample of the learn slot of 2 (E = L = 0) is offset 5, where INB vp1,
     INBC !ALWAYS or PUSH Y retire; in l1-c-r6-pushisr the slot starts at 3, PUSH ISR at its sample 6 *)
  @ (let g x k = ex x.B19_shd.lname "SHIFT-016" "-" (B19_shd.fk x k) and h x k = ex x.B19_shd.lname "SHIFT-017" "-" (B19_shd.fk x k) in
     [ g B19_shd.l1_c_r5_inb 5; g B19_shd.l1_c_r5_inbc 5; h B19_shd.l1_c_r6_push 5; h B19_shd.l1_c_r6_pushisr 6;
       ex "l1-c-r6-push" "SHIFT-016" "-" P.Never; ex "l1-c-r5-inb" "SHIFT-017" "-" P.Never ])

let plants : P.plant list =
  [ { P.plant = "shift001-msb-rule"; target = "SHIFT-001"; wrong = sh001 ~msb:true };
    (* fix 3: the batch-2 SHIFT-009, so that the corrected shift-c expectation is shown red on it (run r1 could not:
       its shift-c had the LDI immediate error above) *)
    { P.plant = "sh009-batch2"; target = "SHIFT-009"; wrong = sh009 ~old:true } ]

(* stated before the run (plan 定19): the MSB-first rule agrees with the LSB-first one at positions 0 and 1 of the
   pattern 1, 1, 0 and differs from position 2 on; position 2 with THR 16 LSB-first occurs only in block A *)
let predict =
  [ (* fix 4, corrected (was shift-a, sa + 4): position 2 of shift-a is no SHIFT-001 case any more (b = 0 into a 0
       bit); in shift-d the MSB-first rule gives 0x924E for the insert at position 2, the LSB-first one 0x4923 *)
    pr "shift001-msb-rule" "shift-d" "SHIFT-001" "2" (Some (row 306)) None;
    (* fix 3: the old predicate hits in the first stall row 318; the right one in 321 (TICKP 0 in 318-320) *)
    pr "sh009-batch2" "shift-c" "SHIFT-009" "-" (Some (row 321)) (Some (row 318)) ]

let batch : P.batch =
  { P.batch = "b14-shift"; preds;
    stims = [ ("shift-a", s_a); ("shift-b", s_b); ("shift-c", s_c); ("shift-d", s_d) ]
            @ List.map B19_shd.pair [ B19_shd.l1_c_r5_inb; B19_shd.l1_c_r5_inbc; B19_shd.l1_c_r6_push; B19_shd.l1_c_r6_pushisr ];
    expects; plants }
