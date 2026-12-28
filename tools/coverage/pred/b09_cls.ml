(* Batch b09-cls: the 31 SIM bins of area CLS (W4-N role 己, batch 2, 2026-11-22; contract tools/coverage/pred/README.md
   P.3-P.5). Each predicate is written from the bin's description and how-reached text and isa 4.2-4.19 (semantics,
   encodings) and 3.5 (WAIT); the "A and B" and case-list rules of rulings 38 / 47 apply: every listed item is its own
   case. The effects are read in the export after the step (the edge ending the retire cycle); an instruction under a
   per-core RESET of its core in the same row is no retire (Pv.retire_x). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Modelrun_model
open Pv
open Pv2

let v16 x = x land 0xFFFF
let eqa v i n x = ca v i n = Some (v16 x)

(* the wrap window [WS, WE] as held (isa 3.3.2); a target inside it *)
let in_win v i t =
  match wrap v i with
  | Some (ws, we) -> if ws <= we then t >= ws && t <= we else t >= ws || t <= we
  | None -> false

(* a 1-cycle taken JMP of core i (PC after = target) *)
let jmp_taken v i = match w1 v i with Some w when is_jmp w && cval v i w = Some true && ca v i "PC" = Some (w land 0xFF) -> Some w | _ -> None

(* CLS-001 (fix 3, review 3.1: the batch-2 reading "a target outside the wrap window" is withdrawn): the wrap changes
   the next address only at PC = WE (next = WS) or for the address WE + 1 (isa 3.3.2: next(p) = WS if p = WE); a taken
   1-cycle JMP shows "wrap not applied to the target" when it is at PC = WE with a target <> WS, or when its target is
   WE + 1 with WS <> WE + 1 (WRAP and PC as held) *)
let cls001 () v =
  hit
    (any (fun i ->
         match jmp_taken v i, wrap v i, cb v i "PC" with
         | Some w, Some (ws, we), Some pc ->
           let t = w land 0xFF and we1 = (we + 1) land 0xFF in
           (pc = we && t <> ws) || (t = we1 && ws <> we1)
         | _ -> false))

let cls002 () v =
  hit (any (fun i -> match w1 v i with Some w -> is_jmp w && cval v i w = Some false && ca v i "PC" = n1 v i | None -> false))

(* CLS-003: two cases; "into-wrap": the JMP at a PC outside the window, the target inside it *)
let cls003 () v =
  uniq
    (List.concat_map
       (fun i ->
          match jmp_taken v i, cb v i "PC" with
          | Some w, Some pc ->
            sel [ ("self", w land 0xFF = pc); ("into-wrap", (not (in_win v i pc)) && in_win v i (w land 0xFF)) ]
          | _ -> [])
       cores)

let djnz v i = match w1 v i with Some w when is_djnz w -> Some w | _ -> None
let cls004 () v = hit (any (fun i -> djnz v i <> None && cb v i "X" = Some 1 && ca v i "X" = Some 0 && ca v i "PC" = n1 v i))

(* fix 4 (review Y2, ruling 69): "taken" needs a target <> n1, so that the jump is told from the fall-through *)
let tgt_not_n1 v i w = match n1 v i with Some a -> w land 0xFF <> a | None -> false

let cls005 () v =
  hit
    (any (fun i ->
         match djnz v i with
         | Some w -> cb v i "X" = Some 0 && ca v i "X" = Some 0xFFFF && ca v i "PC" = Some (w land 0xFF) && tgt_not_n1 v i w
         | None -> false))

(* CLS-006: X >= 2, taken, decremented, and core i retired an instruction that writes X in the previous row (LDI X,
   ALU X, MOV X, PULL X, EXT X, DJNZ); [prev] false is the plant (the back-to-back clause dropped) *)
let writes_x w =
  (is_ldi w && fld w 12 11 = 0) || (is_alu w && not (bit w 10)) || (is_mov w && fld w 5 3 = 0) || (is_pull w && fld w 6 5 = 1)
  || (is_ext w && not (bit w 4)) || is_djnz w

(* fix 4 (review Y1, Y2, ruling 69): the target <> n1, and the X writer of the previous row changed X (X after <> X
   before there), so that the DJNZ is shown to use the new value without a bubble *)
let cls006 ~prev () =
  let xw = per_core false in
  fun v ->
    on_rst v xw false;
    let r =
      any (fun i ->
          (xw.(i) || not prev)
          && (match djnz v i, cb v i "X" with
              | Some w, Some x -> x >= 2 && ca v i "X" = Some (x - 1) && ca v i "PC" = Some (w land 0xFF) && tgt_not_n1 v i w
              | _ -> false))
    in
    List.iter (fun i -> xw.(i) <- (match wret v i with Some w -> writes_x w && ca v i "X" <> cb v i "X" | None -> false)) cores;
    hit r

let cls007 () v =
  uniq
    (List.concat_map
       (fun i ->
          match w1 v i with
          | Some w when is_ldi w ->
            let n = w land 0x7FF and r = fld w 12 11 in
            (* fix 4 (review 3.2, ruling 69): the register before differs from the immediate *)
            if (n = 0 || n = 2047) && eqa v i (ldi_name r) n && cb v i (ldi_name r) <> Some n then [ sp "%s-%d" (ldi_name r) n ] else []
          | _ -> [])
       cores)

let cls008 () v =
  uniq
    (List.concat_map
       (fun i ->
          match w1 v i, cfg v i 0 with
          | Some w, Some s when is_ldi w && fld w 12 11 = 3 ->
            let f = fld s 3 0 in
            (* fix 4 (review Y1, ruling 69): OSR_CNT before <> THR, so that setting it is shown *)
            if List.mem f [ 0; 1; 9; 15 ] && ca v i "OSR_CNT" = Some (thr4 f) && cb v i "OSR_CNT" <> Some (thr4 f) && eqa v i "OSR" (w land 0x7FF)
            then [ string_of_int f ] else []
          | _ -> [])
       cores)

let alu_op = [| "ADD"; "SUB"; "AND"; "XOR" |]

(* the ALU result as an unbounded integer and its value mod 2^16 *)
let alu_res w r =
  let n = sext10 (w land 0x3FF) in
  match fld w 12 11 with 0 -> r + n | 1 -> r - n | 2 -> r land v16 n | _ -> r lxor v16 n

let alu_ok v i =
  match w1 v i with
  | Some w when is_alu w ->
    let g = if bit w 10 then "Y" else "X" in
    (match cb v i g with Some r when eqa v i g (alu_res w r) -> Some (w, g, r) | _ -> None)
  | _ -> None

let cls009 () v = uniq (List.concat_map (fun i -> match alu_ok v i with Some (w, g, _) -> [ alu_op.(fld w 12 11) ^ "-" ^ g ] | None -> []) cores)

let cls010 () v =
  uniq
    (List.concat_map
       (fun i ->
          match alu_ok v i with
          | Some (w, _, r) ->
            let n = sext10 (w land 0x3FF) and p = fld w 12 11 in
            sel [ ("imm-512", n = -512); ("imm+511", n = 511); ("imm-1", n = -1); ("add-carry", p = 0 && r + n > 0xFFFF); ("sub-borrow", p = 1 && r - n < 0) ]
          | None -> [])
       cores)

let mov v i = match w1 v i with Some w when is_mov w && fld w 5 3 <= 4 && fld w 2 0 <= 5 -> Some (fld w 5 3, fld w 2 0) | _ -> None
let mov_ok v i = match mov v i with Some (d, s) -> (match cb v i (mov_name s) with Some x when eqa v i (mov_name d) x -> Some (d, s, x) | _ -> None) | None -> None
let cls011 () v = uniq (List.concat_map (fun i -> match mov_ok v i with Some (d, s, _) -> [ mov_name d ^ "-" ^ mov_name s ] | None -> []) cores)

(* CLS-012 (fix 3, review 3.3): both cases need ISR_CNT > 0 and BITC 1 before, so that clearing both is shown;
   "isr-isr" also ISR <> 0 before and unchanged after (the data kept, isa 4.15) *)
let cls012 () v =
  uniq
    (List.concat_map
       (fun i ->
          match mov_ok v i with
          | Some (2, s, _)
            when (match cb v i "ISR_CNT" with Some n -> n > 0 | None -> false)
                 && cb v i "BITC" = Some 1 && ca v i "ISR_CNT" = Some 0 && ca v i "BITC" = Some 0 ->
            if s = 2 then (if cb v i "ISR" <> Some 0 && ca v i "ISR" = cb v i "ISR" then [ "isr-isr" ] else []) else [ "mov-isr" ]
          | _ -> [])
       cores)

let cls013 () v =
  uniq
    (List.concat_map
       (fun i ->
          match mov_ok v i, osr_thr v i, cb v i "OSR_CNT" with
          (* fix 3 (review 3.4): OSR_CNT before < THR for both cases, so that setting it is shown *)
          | Some (3, s, _), Some t, Some n when ca v i "OSR_CNT" = Some t && n < t -> [ (if s = 3 then "osr-osr" else "mov-osr") ]
          | _ -> [])
       cores)

(* CLS-014: per core the last timeout-WAIT event: "expired" (a timeout WAIT retiring on its timeout path: PC after =
   n1, TOUT after 1) or "abandoned" (a timeout WAIT stalled in a row with a STOP OP of its core); the next MOV d,TR
   that retires with T <> TR (both as held) and the destination after = TR hits with that label; a timeout WAIT issuing
   forgets it *)
let cls014 () =
  let last = per_core None in
  fun v ->
    on_rst v last None;
    let r =
      List.concat_map
        (fun i ->
           match mov_ok v i, last.(i), cb v i "T", cb v i "TR" with
           | Some (_, 4, _), Some l, Some t, Some tr when t <> tr -> [ l ]
           | _ -> [])
        cores
    in
    List.iter
      (fun i ->
         if reset_op v i then last.(i) <- None
         else
           match cb v i "DOUT" with
           | Some w when tmo_wait v i w ->
             if stall_x v i && stop_op v i then last.(i) <- Some "abandoned"
             else if retire_x v i && ca v i "PC" = n1 v i && ca v i "TOUT" = Some 1 && cval v i w <> Some true then last.(i) <- Some "expired"
             else if issue_x v i then last.(i) <- None
           | _ -> ())
      cores;
    uniq r

(* CLS-015 (reading: "after a packet receive": PIDREG <> 0 as held). Fix 4 (review DISAGREE low, ruling 69): the
   zero extension is shown: PIDREG[7] = 1 or the destination's [15:8] <> 0 before *)
let cls015 () v =
  uniq
    (List.concat_map
       (fun i ->
          match mov_ok v i with
          | Some (d, 5, x) when x <> 0 && d <= 1 && (x land 0x80 <> 0 || match cb v i (mov_name d) with Some y -> y land 0xFF00 <> 0 | None -> false) ->
            [ mov_name d ]
          | _ -> [])
       cores)

let cls016 () v =
  uniq
    (List.concat_map
       (fun i ->
          match w1 v i, cb v i "ISR" with
          | Some w, Some isr when is_ext w ->
            let g = if bit w 4 then "Y" else "X" and n = fld w 3 0 + 1 in
            if eqa v i g (isr land mask n) && ca v i "ISR" = Some isr && ca v i "ISR_CNT" = cb v i "ISR_CNT" && ca v i "BITC" = cb v i "BITC"
            then [ sp "%s-%d" g n ]
            else []
          | _ -> [])
       cores)

(* SETV / SETD / SETX of core i retiring with its effect (isa 4.13): (kind V|D|X, mask, values, OUT before, OE before) *)
let set_ok v i =
  match w1 v i, cb v i "OUT", cb v i "OE", ca v i "OUT", ca v i "OE" with
  | Some w, Some ob, Some eb, Some oa, Some ea when is_setv w || is_setd w || is_setx w ->
    let m = fld w 7 4 and x = fld w 3 0 in
    let put old = (old land lnot m land 0xF) lor (x land m) in
    let k, ok =
      if is_setv w then ("V", oa = put ob && ea = eb)
      else if is_setd w then ("D", ea = put eb && oa = ob)
      else ("X", oa = put ob && ea = eb lor m)
    in
    if ok then Some (k, m, x, ob, eb) else None
  | _ -> None

let popc m = List.length (List.filter (fun k -> bit m k) [ 0; 1; 2; 3 ])

(* fix 4 (review 3.5, ruling 69): a masked vpin counts only if its latch changes (V: OUT bit, D: OE bit, X: OUT or OE) *)
let chg v i n =
  let d a = match cb v i a, ca v i a with Some x, Some y -> bit (x lxor y) n | _ -> false in
  (d "OUT", d "OE")

let cls017 () v =
  uniq
    (List.concat_map
       (fun i ->
          match set_ok v i with
          | Some (k, m, _, _, _) ->
            List.filter_map
              (fun n ->
                 let o, e = chg v i n in
                 let c = match k with "V" -> o | "D" -> e | _ -> o || e in
                 if bit m n && c then Some (sp "%s-%s%d" k (if popc m = 1 then "s" else "m") n) else None)
              [ 0; 1; 2; 3 ]
          | None -> [])
       cores)

(* fix 4 (review DISAGREE low CLS-018, ruling 69): out and oe = 1 written at the same edge: some masked vpin has OE
   0 -> 1 and its OUT changes *)
let cls018 () v =
  hit
    (any (fun i ->
         match set_ok v i with
         | Some ("X", m, _, _, eb) -> List.exists (fun n -> bit m n && (not (bit eb n)) && fst (chg v i n)) [ 0; 1; 2; 3 ]
         | _ -> false))

let cls019 () v =
  hit
    (any (fun i ->
         ev_of v i = []
         && (match set_ok v i with
             | Some ("V", m, x, ob, _) -> ob land m = x land m
             | Some ("D", m, x, _, eb) -> eb land m = x land m
             | Some (_, m, x, ob, eb) -> ob land m = x land m && eb land m = m
             | None -> false)))


(* CLS-019 (W6-D2, 2026-12-02; plan 定3 lifted, ruling W6-25): the "no shadow event" part, now visible: core0 in SHADOW,
   a SET of core0 writing the values its latches hold on a CHECK pin p (isa 4.x SET; 8.4.2: no md change, no model
   event): no divergence event of core0, no report or ACCEPT on p, and a NONE pin stays NONE (no prediction installed).
   The W4 predicate cls019 (any core, any mode) is the plant cls019-any-mode *)
let cls019_d2 () v =
  hit
    (live v && B19_shd.shadow v && ev_of v 0 = []
     && match set_ok v 0 with
     | Some (k, m, x, ob, eb) ->
       (match k with "V" -> ob land m = x land m | "D" -> eb land m = x land m | _ -> ob land m = x land m && eb land m = m)
       && List.exists
         (fun p ->
            bit m p && B19_shd.check v p && B19_shd.quiet v p && B19_shd.kb v p <> Some B19_shd.k_start && B19_shd.kb v p <> None
            && (B19_shd.kb v p <> Some B19_shd.k_none || B19_shd.ka v p = Some B19_shd.k_none))
         B19_shd.pins
     | None -> false)

let cls020 () v =
  uniq
    (List.concat_map
       (fun i ->
          match w1 v i, av v "EVT" with
          | Some w, Some e when is_evts w || is_evtc w ->
            let m = w land 0xFF in
            let s = is_evts w in
            if (s && e land m = m) || ((not s) && e land m = 0) then
              List.filter_map (fun n -> if bit m n then Some (sp "%s-%s%d" (if s then "S" else "C") (if m land (m - 1) = 0 then "s" else "m") n) else None)
                [ 0; 1; 2; 3; 4; 5; 6; 7 ]
            else []
          | _ -> [])
       cores)

let fw_addrs = [ 0x00; 0x01; 0x02; 0x03; 0x04; 0x05; 0x06; 0x08; 0x09; 0x0A; 0x0B; 0x0C; 0x0D; 0x0E ]

(* the bits a firmware-writable register stores (isa 2.15.3); NCO_CTL.FOLLOW_EN reads 0 unless FOLLOW is in RTL *)
let stored a x =
  match a with
  | 0x00 -> [ x land 0x3FFF ]
  | 0x01 -> [ x land 0x1F ]
  | 0x03 | 0x05 -> [ x land 0xFF ]
  | 0x06 -> [ x land 0xF1; x land 0xF3 ]
  | 0x08 -> [ x land 0x1F ]
  | 0x0D -> [ x land 0x3FF ]
  | 0x0E -> [ x land 1 ]
  | _ -> [ x land 0xFFFF ]

let cfgw_ok v i =
  match w1 v i with
  | Some w when is_cfgw w ->
    let a = w land 0x3F and g = if bit w 6 then "Y" else "X" in
    (match cb v i g, ca v i (sp "CFG.0x%02X" a) with
     | Some x, Some y when host_wcfg_core v i <> Some a && List.mem y (stored a x) -> Some (g, a, x)
     | _ -> None)
  | _ -> None

let cls021 () v = uniq (List.concat_map (fun i -> match cfgw_ok v i with Some (g, a, _) -> [ sp "%s-0x%02X" g a ] | None -> []) cores)

let cls022 () v =
  uniq
    (List.concat_map
       (fun i -> match cfgw_ok v i with Some (_, 0, x) when x land 0xC000 <> 0 -> [ "SHIFT_CTL" ] | Some (_, 0x0D, x) when bit x 10 -> [ "BE_FMT" ] | _ -> [])
       cores)

let ctl v i b = match w1 v i with Some w when is_ctl w && bit w 7 = b -> Some (w land 0x1F) | _ -> None
let zero_a v i l = List.for_all (fun n -> ca v i n = Some 0) l

let cls023 () v =
  uniq
    (List.concat_map
       (fun i ->
          match ctl v i false with
          | Some s ->
            let tg = [| [ "UNDERRUN" ]; [ "OVERRUN" ]; [ "ISR"; "ISR_CNT"; "BITC" ]; [ "OSR"; "OSR_CNT" ]; [ "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP" ] |] in
            (* fix 4 (review DISAGREE low CLS-023, ruling 69): each strobe's target has a nonzero value before *)
            let nz l = List.exists (fun n -> match cb v i n with Some x -> x <> 0 | None -> false) l in
            let eff = List.for_all (fun k -> (not (bit s k)) || (zero_a v i tg.(k) && nz tg.(k))) [ 0; 1; 2; 3; 4 ] in
            if not eff then []
            else (match s with 1 -> [ "s0" ] | 2 -> [ "s1" ] | 4 -> [ "s2" ] | 8 -> [ "s3" ] | 16 -> [ "s4" ] | 31 -> [ "all" ] | _ -> [])
          | None -> [])
       cores)

let req_names = [| "REQ.CRC_INIT"; "REQ.BE_RESET"; "REQ.PKT_TX_START"; "REQ.PKT_TX_END" |]

let cls024 () v =
  uniq
    (List.concat_map
       (fun i ->
          match ctl v i true with
          | Some s when List.for_all (fun k -> (not (bit s k)) || ca v i req_names.(k) = Some 1) [ 0; 1; 2; 3 ] ->
            (match s with 1 -> [ "s0" ] | 2 -> [ "s1" ] | 4 -> [ "s2" ] | 8 -> [ "s3" ] | 3 -> [ "s01" ] | 15 -> [ "all" ] | _ -> [])
          | _ -> [])
       cores)

(* CLS-025 (fix 3, review 3.7: the CRC phase must run): an OUTCRC of width n retiring in its issue cycle with
   BE_FMT.CRC_W = 14, PKT_MODE 0, TX_EN 1 and STUFF_EN 0 as held; from the next row on, the engine-owned tick events
   (its CRC slots, isa 6.4.1, 6.5.4) are counted up to the first delivered tick; hit n in that row when exactly n were
   counted (the phase had n slots: n < W, n = W, n > W act). A per-core RESET drops it *)
let cls025 () =
  let st = per_core None in
  fun v ->
    on_rst v st None;
    let r =
      List.concat_map
        (fun i ->
           match st.(i) with
           | Some (n, k) ->
             if reset_op v i then (st.(i) <- None; [])
             else if tick v i && tick_d v i then (st.(i) <- None; if k = n then [ P.dec n ] else [])
             else if tick v i then (st.(i) <- Some (n, k + 1); [])
             else []
           | None -> [])
        cores
    in
    List.iter
      (fun i ->
         match w1 v i, cfg v i 0x0D, cfg v i 0x13, cfg v i 0x08 with
         | Some w, Some f, Some p, Some b when is_outcrc w && fld f 9 6 = 14 && (not (bit p 5)) && bit b 0 && not (bit b 3) ->
           st.(i) <- Some (fld w 3 0 + 1, 0)
         | _ -> ())
      cores;
    uniq r

(* ASSERT (row 6) of core i retiring: (word, failed, FW event of the core with code k in the row) *)
let assert_ret v i =
  match w1 v i with
  | Some w when is_assert w ->
    let k = w land 0x3F in
    let fw = List.exists (fun (e : Model.latch) -> e.Model.code = k) (ev_of v i) in
    (match cval v i w with Some c -> Some (w, not c, fw) | None -> None)
  | _ -> None

let cls026 () v =
  uniq
    (List.concat_map
       (fun i ->
          match assert_ret v i with
          | Some (_, false, _) when ev_of v i = [] -> [ "pass" ]
          | Some (w, true, true) -> sel [ ("fail-00", w land 0x3F = 0); ("fail-3F", w land 0x3F = 0x3F) ]
          | _ -> [])
       cores)

let cls027 () v =
  uniq
    (List.concat_map
       (fun i ->
          match assert_ret v i with
          | Some (w, false, _) when cidx w = 5 && not (bit w 13) && ev_of v i = [] -> [ "always" ]
          | Some (w, true, true) when cidx w = 5 && bit w 13 -> [ "fail" ]
          | _ -> [])
       cores)

(* CLS-028: one case per (core, word); core0 only in DRIVE (MODE 0 as held); a 1-cycle no-op: PC after = n1, TOUT and
   T unchanged, no hold after *)
let cls028 () v =
  uniq
    (List.concat_map
       (fun i ->
          match w1 v i with
          | Some w when is_init w && (i > 0 || cb v i "MODE" = Some 0) && ca v i "PC" = n1 v i && ca v i "TOUT" = cb v i "TOUT"
                        && ca v i "T" = cb v i "T" && ca v i "INIT_HOLD" = Some 0 ->
            [ sp "c%d-%d" i (w land 0xF) ]
          | _ -> [])
       cores)

let cls029 () v =
  uniq
    (List.concat_map
       (fun i ->
          match w1 v i, cb v i "TXF.COUNT", cb v i "TXF.0" with
          | Some w, Some n, Some hd when is_pull w && n > 0 ->
            let r = fld w 6 5 in
            let d = pull_name r in
            (* fix 4 (review DISAGREE low CLS-029, ruling 69): OSR_CNT before <> THR for OSR, and the destination
               before <> the head word (Y1), so that the load is shown *)
            if eqa v i d hd && ca v i "TXF.COUNT" = Some (n - 1 + (match host_push v i with Some true -> 1 | _ -> 0))
               && (r <> 0 || (ca v i "OSR_CNT" = osr_thr v i && cb v i "OSR_CNT" <> osr_thr v i)) && cb v i d <> Some hd
            then [ d ] else []
          | _ -> [])
       cores)

let cls030 () v =
  uniq
    (List.concat_map
       (fun i ->
          match w1 v i, cb v i "RXF.COUNT" with
          | Some w, Some n when is_push w && n < depth v && host_pop v i <> Some true ->
            let r = fld w 6 5 in
            let value = match r with 0 -> Option.bind (isr_thr v i) (fun t -> Option.map (fun x -> x land mask t) (cb v i "ISR")) | _ -> cb v i (push_name r) in
            (match value with
             (* fix 4 (review DISAGREE low CLS-030, ruling 69): the pushed word <> 0, and ISR-5 shows the masking:
                ISR before has a bit above THR - 1 *)
             | Some x when x <> 0 && ca v i "RXF.COUNT" = Some (n + 1) && ca v i (sp "RXF.%d" n) = Some x ->
               if r = 0 then
                 (* fix 5 (review w4-n-pred3-review 2.1, ruling 80): BITC 1 and ISR_CNT > 0 before, so that the clear of
                    both is shown (isa 2.4: BITC is 1 only after a triggering insert) *)
                 if zero_a v i [ "ISR"; "ISR_CNT"; "BITC" ] && cb v i "BITC" = Some 1 && (match cb v i "ISR_CNT" with Some k -> k > 0 | None -> false) then
                   (match isr_thr v i, cb v i "ISR" with
                    | Some 5, Some y when y land lnot 0x1F <> 0 -> [ "ISR-5" ]
                    | Some 16, _ -> [ "ISR-16" ]
                    | _ -> [])
                 else []
               else [ push_name r ]
             | _ -> [])
          | _ -> [])
       cores)

(* CLS-031: the class of a 1-cycle instruction and its next address by its semantics (isa 4.2-4.19) *)
let cls_na ~swap v i w =
  let* n1 = n1 v i in
  let* n2 = n2 v i in
  match rw w with
  | Some 1 -> (match cval v i w with Some true -> Some ("JMP-taken", w land 0xFF) | Some false -> Some ("JMP-not-taken", n1) | None -> None)
  | Some 9 -> (match cb v i "X" with Some 1 -> Some ("DJNZ-not-taken", n1) | Some _ -> Some ("DJNZ-taken", w land 0xFF) | None -> None)
  | Some 2 ->
    let poll = wait_m w = 2 || (wait_m w = 1 && cb v i "TR" = Some 0) in
    let* c = cval v i w in
    if poll then Some ("POLL", if c then n2 else n1)
    else if c then Some ("WAIT-met-at-issue", if wait_m w = 0 then n1 else n2)
    else None
  | Some 18 -> Some ("EVTW-met", n1)
  | Some r ->
    let name =
      match r with
      | 4 -> "INBC" | 6 -> "ASSERT" | 7 -> "LDI" | 8 -> "ALU" | 13 -> "OUTB" | 15 -> "INB" | 17 -> if bit w 7 <> swap then "PUSH" else "PULL"
      | 19 -> "SETV" | 20 -> "SETD" | 21 -> "SETX" | 23 -> "EVTS" | 24 -> "EVTC" | 25 -> "EXT" | 26 -> "MOV" | 28 -> "CFGW"
      | 30 -> "CTL" | 32 -> "OUTCRC" | 33 -> "INIT" | _ -> ""
    in
    if name = "" then None else Some (name, n1)
  | None -> None

let cls031_labels =
  [ "JMP-taken"; "JMP-not-taken"; "DJNZ-taken"; "DJNZ-not-taken"; "WAIT-met-at-issue"; "POLL"; "INBC"; "ASSERT"; "LDI"; "ALU"; "OUTB";
    "INB"; "PULL"; "PUSH"; "EVTW-met"; "SETV"; "SETD"; "SETX"; "EVTS"; "EVTC"; "EXT"; "MOV"; "CFGW"; "CTL"; "OUTCRC"; "INIT" ]

(* hit in the next row, when the core issues there at the next address; [swap] true is the plant (PULL and PUSH
   exchanged) *)
let cls031 ~swap () =
  let pend = per_core None in
  fun v ->
    on_rst v pend None;
    let r =
      List.concat_map
        (fun i -> match pend.(i) with Some (l, a) when issue_x v i && (not (refetch v i)) && cb v i "PC" = Some a -> [ l ] | _ -> [])
        cores
    in
    List.iter (fun i -> pend.(i) <- (match w1 v i with Some w when legal w -> cls_na ~swap v i w | _ -> None)) cores;
    uniq r

let ls l = P.Labels l
let regs4 = [ "X"; "Y"; "TR"; "OSR" ]
let mov_labels = List.concat_map (fun d -> List.map (fun s -> mov_name d ^ "-" ^ mov_name s) [ 0; 1; 2; 3; 4; 5 ]) [ 0; 1; 2; 3; 4 ]
let set_labels = List.concat_map (fun k -> List.concat_map (fun t -> List.map (fun n -> sp "%s-%s%d" k t n) [ 0; 1; 2; 3 ]) [ "s"; "m" ]) [ "V"; "D"; "X" ]
let evt_labels = List.concat_map (fun k -> List.concat_map (fun t -> List.init 8 (fun n -> sp "%s-%s%d" k t n)) [ "s"; "m" ]) [ "S"; "C" ]

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  let l id c f = { P.id; cases = c; make = f } in
  [ s "CLS-001" cls001; s "CLS-002" cls002; l "CLS-003" (ls [ "self"; "into-wrap" ]) cls003; s "CLS-004" cls004; s "CLS-005" cls005;
    s "CLS-006" (cls006 ~prev:true);
    l "CLS-007" (ls (List.concat_map (fun r -> [ r ^ "-0"; r ^ "-2047" ]) regs4)) cls007;
    l "CLS-008" (ls [ "0"; "1"; "9"; "15" ]) cls008;
    l "CLS-009" (ls (List.concat_map (fun o -> [ o ^ "-X"; o ^ "-Y" ]) (Array.to_list alu_op))) cls009;
    l "CLS-010" (ls [ "imm-512"; "imm+511"; "imm-1"; "add-carry"; "sub-borrow" ]) cls010;
    l "CLS-011" (ls mov_labels) cls011;
    l "CLS-012" (ls [ "mov-isr"; "isr-isr" ]) cls012;
    l "CLS-013" (ls [ "mov-osr"; "osr-osr" ]) cls013;
    l "CLS-014" (ls [ "expired"; "abandoned" ]) cls014;
    l "CLS-015" (ls [ "X"; "Y" ]) cls015;
    l "CLS-016" (ls (List.concat_map (fun g -> List.init 16 (fun n -> sp "%s-%d" g (n + 1))) [ "X"; "Y" ])) cls016;
    l "CLS-017" (ls set_labels) cls017; s "CLS-018" cls018;
    (* CLS-019 (review 3.6, UNCLEAR, taken by the stricter reading of ruling 38): the predicate was kept; its "no shadow
       event" part could not be shown in W4-W5 (plan 定3: no SHADOW with CHECK <> 0) and was listed as unreachable;
       W6-D2 (2026-12-02, 定3 lifted): cls019_d2 with that part (a stub in the red run) *)
    s "CLS-019" (if B19_shd.real then cls019_d2 else fun () _ -> []);
    l "CLS-020" (ls evt_labels) cls020;
    l "CLS-021" (ls (List.concat_map (fun g -> List.map (fun a -> sp "%s-0x%02X" g a) fw_addrs) [ "X"; "Y" ])) cls021;
    l "CLS-022" (ls [ "SHIFT_CTL"; "BE_FMT" ]) cls022;
    l "CLS-023" (ls [ "s0"; "s1"; "s2"; "s3"; "s4"; "all" ]) cls023;
    l "CLS-024" (ls [ "s0"; "s1"; "s2"; "s3"; "s01"; "all" ]) cls024;
    l "CLS-025" (P.Dec (1, 16)) cls025;
    l "CLS-026" (ls [ "pass"; "fail-00"; "fail-3F" ]) cls026;
    l "CLS-027" (ls [ "always"; "fail" ]) cls027;
    l "CLS-028" (ls (List.concat_map (fun i -> List.init 16 (fun n -> sp "c%d-%d" i n)) cores)) cls028;
    l "CLS-029" (ls [ "OSR"; "X"; "Y"; "TR" ]) cls029;
    l "CLS-030" (ls [ "ISR-5"; "ISR-16"; "X"; "Y"; "PIDREG" ]) cls030;
    l "CLS-031" (ls cls031_labels) (cls031 ~swap:false) ]

(* ---- stimulus cls-a (Pv.row c = c + 3) ----
   core0 program A (PC: word), all 1-cycle, START 600: refetch 601, PC p issues in 602 + p - (skipped PCs below p;
   skipped: 22, 25, 28, 30). 0-7 LDI X/Y/TR/OSR #0 and #2047; 8-15 ALU ADD/SUB/AND/XOR on X and Y (imm +511, -1, -512,
   ...); 16 ADD X,#511 with X = 0xFF01 (carry); 17 LDI Y,#5; 18 SUB Y,#6 (borrow); 19 LDI X,#1; 20 DJNZ (X 1: not
   taken); 21 DJNZ 23 (X 0: taken, 0xFFFF); 23 NOP; 24 DJNZ 26 (X 0xFFFF after a NOP: taken, the CLS-006 plant's
   hit); 26 LDI X,#3; 27 DJNZ 29 (X 3 right after the LDI X: CLS-006); 29 JMP 31; 31 NOP (JMP not taken); 32-61 the
   30 MOV d,s (d major); 62 INB; 63 MOV ISR,X (ISR_CNT 1 -> 0); 64 INB; 65 MOV ISR,ISR; 66 MOV OSR,X; 67 OUTB; 68 MOV
   OSR,OSR (OSR_CNT 15 -> 16); 69 LDI X,#0; 70 SUB X,#1; 71 MOV ISR,X (ISR 0xFFFF); 72-103 EXT X/Y counts 1-16;
   104-108 SETX vp0..vp3 single, then all four; 109-113 SETV; 114-118 SETD (118 writes what is held); 119-126 EVTS
   single; 127 EVTC 0xFF; 128 EVTS 0xFF; 129-136 EVTC single; 137-142 CTL bank 0 (each strobe, all five); 143-148 CTL
   bank 1 (each, CRC_INIT|BE_RESET, all four); 149 ASSERT ALWAYS #0; 150 ASSERT !XZ #5 (passes); 151 FAIL #0; 152 FAIL
   #0x3F; 153-168 INIT 0xD300-0xD30F (DRIVE); 169 INBC ALWAYS; 170-173 PULL OSR/X/Y/TR (4 host words pushed before
   START); 174-176 PUSH X/Y/PIDREG; 177 PUSH ISR (ISR_THR 16); 178 EVTS EV0; 179 EVTW EV0 (met); 180 WAIT ALWAYS (met
   at issue); 181 WAIT TXNE,POLL (not met); 182 NOP; 183 OUTCRC 16 (BE_FMT CRC_W 14 by the host); 184 LDI X,#0x55;
   185 LDI Y,#0x2AA; 186-199 CFGW X to the 14 firmware addresses; 200-213 CFGW Y; 214 LDI X,#0; 215 SUB X,#1; 216
   CFGW SHIFT_CTL,X (bits 15:14 set); 217 CFGW BE_FMT,X (bit 10 set); 218 PARK.
   core1 program B, WRAP 0x1410 (WS 0x10, WE 0x14), START 610: PC0 JMP 0x12 (612: from outside into the window);
   0x12, 0x13 NOP; 0x14 JMP 0x30 (615: target outside the window); 0x30 JMP !EV1,0x30 (self loop from 616; host WEVT
   EV1 in 640: falls through in 641); 0x31-0x40 INIT 0xD300-0xD30F (642-657); 0x41 LDI TR,#3; 0x42 DELAY (659-661,
   timeout); 0x43 MOV X,TR (662: T 1, TR 3); 0x44 LDI X,#1; 0x45 CFGW SHIFT_CTL,X; 0x46 LDI OSR,#2047 (665, OSR_THR 1);
   0x47-0x49 the same with 9 (668); 0x4A-0x4C with 15 (671); 0x4D LDI X,#0x50; 0x4E CFGW SHIFT_CTL,X (ISR_THR 5); 0x4F,
   0x50 INB; 0x51 PUSH ISR (676); 0x52 LDI TR,#100; 0x53 DELAY (issue 678, stalls); STOP 720; WREG PC 0x54 in 723;
   START 726: refetch 727, 0x54 MOV Y,TR (728: T partial); 0x55 PARK.
   core2 program C, BE_FMT CRC_W 14, START 620: 0-15 INIT 0xD300-0xD30F (622-637); 16 LDI TR,#20; then for k = 0..15:
   OUTCRC k+1 (639 + 22k), DELAY (20 cycles), NOP; 65 WAIT PKTEOP (from 991); 66 MOV X,PIDREG; 67 MOV Y,PIDREG; 68 PARK.
   A per-core RESET of core2 in 995 (after g1: the OUTCRC requests of the loop leave CRC_P set, and a PKT_MODE change
   with CRC_P set is the host error of isa 6.2.3), then the host writes core2's packet receive configuration
   (Pusb.pkt_cfg) in 1000-1007, WREG PC = 65 (1008), START 1009 (WAIT PKTEOP from 1011); a DATA0 packet (payload 1 2 3)
   from t0 = 1100 on V bits 1:0 (J idle from counter 2); in its close cycle e PKT_EOP is set, visible in e+1: WAIT
   PKTEOP retires e+1, MOV X,PIDREG e+2, MOV Y,PIDREG e+3. *)
let prog_a =
  [ 0x8000; 0x87FF; 0x8800; 0x8FFF; 0x9000; 0x97FF; 0x9800; 0x9FFF; 0xA1FF; 0xA7FF; 0xAA00; 0xAC01; 0xB0FF; 0xB780; 0xBBFF; 0xBD55;
    0xA1FF; 0x8805; 0xAC06; 0x8001; 0xC040; 0xC017; 0x6500; 0x2500; 0xC01A; 0x6500; 0x8003; 0xC01D; 0x6500; 0x051F; 0x6500; 0x2500 ]
  @ List.concat_map (fun d -> List.init 6 (fun s -> 0xCF00 lor (d lsl 3) lor s)) [ 0; 1; 2; 3; 4 ]
  @ [ 0xC500; 0xCF10; 0xC500; 0xCF12; 0xCF18; 0xC400; 0xCF1B; 0x8000; 0xA801; 0xCF10 ]
  @ List.concat_map (fun g -> List.init 16 (fun n -> 0xCE00 lor (g lsl 4) lor n)) [ 0; 1 ]
  @ [ 0xCA11; 0xCA20; 0xCA44; 0xCA80; 0xCAF5; 0xC810; 0xC822; 0xC840; 0xC888; 0xC8FA; 0xC910; 0xC920; 0xC940; 0xC980; 0xC9F0 ]
  @ List.init 8 (fun n -> 0xCC00 lor (1 lsl n)) @ [ 0xCDFF; 0xCCFF ] @ List.init 8 (fun n -> 0xCD00 lor (1 lsl n))
  @ [ 0xD101; 0xD102; 0xD104; 0xD108; 0xD110; 0xD11F; 0xD181; 0xD182; 0xD184; 0xD188; 0xD183; 0xD18F ]
  @ [ 0x45C0; 0x66C5; 0x65C0; 0x65FF ] @ List.init 16 (fun n -> 0xD300 lor n)
  @ [ 0x4580; 0xC600; 0xC620; 0xC640; 0xC660; 0xC6A0; 0xC6C0; 0xC6E0; 0xC680; 0xCC01; 0xC701; 0x4500; 0x4140; 0x2500; 0xD20F; 0x8055; 0x8AAA ]
  @ List.map (fun a -> 0xD000 lor a) fw_addrs @ List.map (fun a -> 0xD040 lor a) fw_addrs
  @ [ 0x8000; 0xA801; 0xD000; 0xD00D; 0x6500 ]

let prog_b =
  [ (0x00, 0x0512); (0x12, 0x2500); (0x13, 0x2500); (0x14, 0x0530); (0x30, 0x3930) ]
  @ List.init 16 (fun n -> (0x31 + n, 0xD300 lor n))
  @ List.mapi (fun k w -> (0x41 + k, w))
      [ 0x9003; 0x6520; 0xCF04; 0x8001; 0xD000; 0x9FFF; 0x8009; 0xD000; 0x9FFF; 0x800F; 0xD000; 0x9FFF; 0x8050; 0xD000; 0xC500; 0xC500;
        0xC680; 0x9064; 0x6520; 0xCF0C; 0x6500 ]

let prog_c =
  List.init 16 (fun n -> 0xD300 lor n) @ [ 0x9014 ] @ List.concat (List.init 16 (fun k -> [ 0xD200 lor k; 0x6520; 0x2500 ]))
  @ [ 0x5300; 0xCF05; 0xCF0D; 0x6500 ]

let cls_t0 = 1100
let cls_st = Pusb.packet_states (Pusb.data 0xC3 [ 1; 2; 3 ])
let cls_e = Pusb.close_cycle ~t0:cls_t0 ~p:Pusb.p_usb cls_st

let s_a =
  let line = Pusb.v_of_states ~t0:cls_t0 ~p:Pusb.p_usb cls_st in
  let nb = List.length prog_b and na = List.length prog_a in
  stim ~len:(cls_e + 40) ~vs:(fun c -> if c < 2 then 0 else line c)
    (prog 0 0 256 prog_a
     @ List.mapi (fun k (pc, w) -> (256 + na + k, B.wprog 1 pc w)) prog_b
     @ prog 2 0 (256 + na + nb) prog_c
     @ [ (586, B.wcfg 1 0x10 0x1410); (587, B.wcfg 0 0x0D 0x0380); (588, B.wcfg 2 0x0D 0x0380); (589, B.push 0 0x1234); (590, B.push 0 0x5678);
         (591, B.push 0 0x9ABC); (592, B.push 0 0x0DEF); (600, B.ctrl 0 1); (610, B.ctrl 1 1); (620, B.ctrl 2 1); (640, B.wevt ~set:0x02 ~clr:0);
         (720, B.ctrl 1 2); (723, B.wreg 1 3 0x54); (726, B.ctrl 1 1) ]
     @ [ (995, B.ctrl 2 4) ] @ cfgs 2 1000 (Pusb.pkt_cfg ()) @ [ (1008, B.wreg 2 3 65); (1009, B.ctrl 2 1) ])

(* the issue counter of PC p of program A *)
let a_c p = 602 + p - List.length (List.filter (fun s -> s < p) [ 22; 25; 28; 30 ])

(* ---- stimulus cls-b (fix 3, 2026-11-22; review docs/plans/w4-n-pred2-review/review.md 3.1, 3.3, 3.4, 3.7) ----
   core0 (SHIFT_CTL 0x0010: ISR_THR 1, LSB-first; VPIN_IN 0x3210 and V bit 0 = 1: INB vp0 inserts 1; START 340: PC p
   in 342 + p): 0 LDI X,#0x55; 1 INB (ISR_CNT 0 -> 1, triggers: BITC 1); 2 INB (1 -> 2, no trigger: BITC 0); 3 MOV
   ISR,X (345: ISR_CNT 2 and BITC 0 before: an old CLS-012 hit, not a new one); 4 INB (BITC 1); 5 MOV ISR,X (347:
   ISR_CNT 1, BITC 1 before: mov-isr); 6 INB; 7 INB (BITC 0); 8 MOV ISR,ISR (350: BITC 0 before); 9 INB (BITC 1); 10
   MOV ISR,ISR (352: ISR 0x57 kept, ISR_CNT 1 -> 0, BITC 1 -> 0: isr-isr); 11 LDI OSR,#1 (OSR_CNT 16 = THR); 12 MOV
   OSR,X (354: OSR_CNT 16 before: an old CLS-013 hit only); 13 OUTB vp2 (OSR_CNT 15); 14 MOV OSR,X (356: 15 -> 16:
   mov-osr); 15 PARK.
   core1 (BE_CTL 0x0001: TX_EN; BE_FMT 0x0380: CRC_W 14, W = 15; NCO_PER at reset: P = 1.0, a tick in every running
   cycle; START 350): 0 LDI TR,#20; for k = 0..15: OUTCRC k+1 (issue 353 + 22k), DELAY (20 cycles), NOP; then PARK.
   OUTCRC n retiring in c is latched at the tick of c+1 (TX_PH 0, TXHOLD empty) and its CRC phase is n engine-owned
   CRC slots, c+1 .. c+n (isa 6.4.1, 6.5.2 row 4, 6.5.4); the tick of c+n+1 is a delivered hold slot: CLS-025 n in
   354 + 22(n-1) + n = 23n + 332 (the old predicate hits in c).
   core2 (WRAP 0x1410: WS 0x10, WE 0x14; START 345): 0x00 JMP 0x40 (347: target outside the window, PC <> WE: an old
   CLS-001 hit only); 0x40 JMP 0x12 (348); 0x12, 0x13 NOP; 0x14 JMP 0x12 (351: PC = WE and target <> WS, where the wrap
   would give 0x10: CLS-001); then the loop 0x12 .. 0x14. *)
let prog_b0 = [ 0x8055; 0xC500; 0xC500; 0xCF10; 0xC500; 0xCF10; 0xC500; 0xC500; 0xCF12; 0xC500; 0xCF12; 0x9801; 0xCF18; 0xC440; 0xCF18; 0x6500 ]
let prog_b1 = [ 0x9014 ] @ List.concat (List.init 16 (fun k -> [ 0xD200 lor k; 0x6520; 0x2500 ])) @ [ 0x6500 ]
let prog_b2 = [ (0x00, 0x0540); (0x40, 0x0512); (0x12, 0x2500); (0x13, 0x2500); (0x14, 0x0512) ]
let bs0 = 340
let bs1 = 350
let bs2 = 345

let s_b =
  let n0 = List.length prog_b0 and n1 = List.length prog_b1 in
  stim ~len:720 ~vs:(fun c -> if c < 2 then 0 else 1)
    (prog 0 0 256 prog_b0 @ prog 1 0 (256 + n0) prog_b1
     @ List.mapi (fun k (pc, w) -> (256 + n0 + n1 + k, B.wprog 2 pc w)) prog_b2
     @ seq 330 [ B.wcfg 0 0x00 0x0010; B.wcfg 0 0x11 0x3210; B.wcfg 1 0x08 0x0001; B.wcfg 1 0x0D 0x0380; B.wcfg 2 0x10 0x1410 ]
     @ [ (bs0, B.ctrl 0 1); (bs2, B.ctrl 2 1); (bs1, B.ctrl 1 1) ])

(* ---- stimulus cls-c (fix 4, 2026-11-22; review DISAGREE low CLS-005 to 030, ruling 69): each new case after a case
   that only the batch-2 reading accepts ----
   core0 (SHIFT_CTL 0x1C10: NOSTALL, AUTOPUSH, AUTOPULL, ISR_THR 1, OSR_THR 16; NCO P = 1.0 from reset, a tick in every
   running cycle; START 400: PC p in 402 + p - (skipped PCs below p: 39, 43, 46)): 0-5 CTL CLR_UNDERRUN, CLR_OVERRUN,
   CLR_ISR, CLR_OSR, CLR_PKT, all five, every target 0 (only the old CLS-023 hits); 6 OUTB vp3 (OSR_CNT 0, empty TX FIFO:
   UNDERRUN 1); 7 CTL CLR_UNDERRUN (409: s0); 8-15 PUSH X (RX FIFO full); 16 INB vp2 (autopush into the full FIFO
   under NOSTALL: OVERRUN 1); 17 CTL CLR_OVERRUN (419: s1); 18 LDI X,#0x55; 19 MOV ISR,X; 20 CTL CLR_ISR (422: s2); 21
   LDI OSR,#5; 22 CTL CLR_OSR (424: s3); 23 CTL CRC_INIT (applied at the tick of 426: CRC_OK 1, CRC_INIT 0 = CRC_RESID
   0); 24, 25 NOP; 26 CTL CLR_PKT (428: s4); 27 OUTB vp3 (UNDERRUN); 28 INB vp2 (OVERRUN); 29 MOV ISR,X; 30 LDI OSR,#5;
   31 CTL CRC_INIT; 32, 33 NOP; 34 CTL all (436: all); 35 LDI X,#0 (437: X 0x55 -> 0, CLS-007 X-0); 36 DJNZ 0x25 (X 0:
   taken to n1 = 37, the old CLS-005 only); 37 LDI X,#0; 38 DJNZ 40 (440: CLS-005); 39 (skipped); 40 LDI X,#3; 41 LDI
   X,#3 (X unchanged); 42 DJNZ 44 (443: the old CLS-006 only); 43 (skipped); 44 LDI X,#7 (X 2 -> 7); 45 DJNZ 47 (445:
   CLS-006); 46 (skipped); 47 SETX vp0=0 (446: OE 0 -> 1, OUT unchanged: the old CLS-018 only); 48 SETX vp1=1 (447: OUT
   and OE change: CLS-018); 49 SETX 0xF5 (448: every vpin changes: X-m0..m3); 50 SETX 0xF5 (no change); 51 SETV
   mask 3 = 0 (450: vp0 1 -> 0, vp1 stays 0: V-m0 only); 52 SETV mask 3 = 3 (451: V-m0, V-m1); 53 SETD mask 3 = 1 (452:
   vp1 OE 1 -> 0: D-m1 only); 54 SETD mask 3 = 2 (453: D-m0, D-m1); 55 PARK.
   core1 (SHIFT_CTL 0x0059: ISR_THR 5, OSR_THR 9; host words 0x0123, 0x0456; START 410: PC p in 412 + p): 0 MOV OSR,X
   (OSR_CNT 9); 1 LDI OSR,#0x11 (413: OSR_CNT 9 = THR before, the old CLS-008 9 only); 2 OUTB vp1 (OSR_CNT 8); 3 LDI
   OSR,#0x22 (415: CLS-008 9); 4 PULL OSR (416: OSR_CNT 9 before, the old CLS-029 OSR only); 5 OUTB vp1; 6 PULL OSR
   (418: CLS-029 OSR); 7 PUSH X (X 0: the old CLS-030 X only); 8 LDI X,#3; 9 MOV ISR,X; 10 PUSH ISR (422: pushes 3, no
   bit above THR - 1: the old ISR-5 only); 11 LDI X,#0x7F3; 12 MOV ISR,X; 13 PUSH ISR (425: pushes 0x13 of 0x7F3:
   ISR-5); 14 PUSH X (426: X); 15 LDI TR,#5; 16 LDI TR,#0 (428: TR-0); 17 LDI Y,#9; 18 LDI Y,#0 (430: Y-0); 19 LDI
   OSR,#0 (431: OSR 0x0456 -> 0, OSR-0); 20 PARK.
   core2 (packet receive configuration Pusb.pkt_cfg; START 420): 0 PUSH PIDREG (422: PIDREG 0, the old CLS-030 PIDREG
   only); 1 MOV X,PIDREG; 2 WAIT PKTEOP; a DATA1 packet (PID 0x4B: bit 7 = 0; payload 1 2 3) from t0 = 500 on V bits
   1:0; its close cycle e: WAIT PKTEOP retires e+1; 3 MOV X,PIDREG (e+2: X 0, PIDREG[7] 0: the old CLS-015 X only); 4
   LDI Y,#0; 5 SUB Y,#1; 6 MOV Y,PIDREG (e+5: Y 0xFFFF before: CLS-015 Y); 7 LDI X,#0; 8 SUB X,#1; 9 MOV X,PIDREG (e+8:
   CLS-015 X); 10 PUSH PIDREG (e+9: CLS-030 PIDREG); 11 PARK. *)
let prog_c0 =
  [ 0xD101; 0xD102; 0xD104; 0xD108; 0xD110; 0xD11F; 0xC460; 0xD101 ] @ List.init 8 (fun _ -> 0xC6A0)
  @ [ 0xC540; 0xD102; 0x8055; 0xCF10; 0xD104; 0x9805; 0xD108; 0xD181; 0x2500; 0x2500; 0xD110; 0xC460; 0xC540; 0xCF10; 0x9805; 0xD181;
      0x2500; 0x2500; 0xD11F; 0x8000; 0xC025; 0x8000; 0xC028; 0x6500; 0x8003; 0x8003; 0xC02C; 0x6500; 0x8007; 0xC02F; 0x6500;
      0xCA10; 0xCA22; 0xCAF5; 0xCAF5; 0xC830; 0xC833; 0xC931; 0xC932; 0x6500 ]

let prog_c1 =
  [ 0xCF18; 0x9811; 0xC420; 0x9822; 0xC600; 0xC420; 0xC600; 0xC6A0; 0x8003; 0xCF10; 0xC680; 0x87F3; 0xCF10; 0xC680; 0xC6A0; 0x9005;
    0x9000; 0x8809; 0x8800; 0x9800; 0x6500 ]

let prog_c2 = [ 0xC6E0; 0xCF05; 0x5300; 0xCF05; 0x8800; 0xAC01; 0xCF0D; 0x8000; 0xA801; 0xCF05; 0xC6E0; 0x6500 ]
let clsc_t0 = 500
let clsc_st = Pusb.packet_states (Pusb.data 0x4B [ 1; 2; 3 ])
let clsc_e = Pusb.close_cycle ~t0:clsc_t0 ~p:Pusb.p_usb clsc_st

(* the issue counter of PC p of core0 in cls-c *)
let c_c p = 402 + p - List.length (List.filter (fun s -> s < p) [ 39; 43; 46 ])

let s_c =
  let line = Pusb.v_of_states ~t0:clsc_t0 ~p:Pusb.p_usb clsc_st in
  let n0 = List.length prog_c0 and n1 = List.length prog_c1 in
  stim ~len:(clsc_e + 30) ~vs:(fun c -> if c < 2 then 0 else line c)
    (prog 0 0 256 prog_c0 @ prog 1 0 (256 + n0) prog_c1 @ prog 2 0 (256 + n0 + n1) prog_c2
     @ seq 350 [ B.wcfg 0 0x00 0x1C10; B.wcfg 1 0x00 0x0059; B.push 1 0x0123; B.push 1 0x0456 ]
     @ cfgs 2 360 (Pusb.pkt_cfg ())
     @ [ (400, B.ctrl 0 1); (410, B.ctrl 1 1); (420, B.ctrl 2 1) ])

(* ---- stimulus cls-d (fix 5, 2026-11-23; review docs/plans/w4-n-pred3-review/review.md 2.1, ruling 80): CLS-030 ISR-5
   and ISR-16 with BITC 1 and ISR_CNT > 0 before the PUSH ISR (isa 2.4: an insert triggers iff ISR_CNT before < 16
   and ISR_CNT + 1 = THR, BITC <- 1 iff it triggers; PUSH ISR pushes zext(ISR[THR-1:0]) and clears ISR, ISR_CNT and
   BITC; MOV ISR clears ISR_CNT and BITC), each after a PUSH ISR that only the fix-4 reading accepts ----
   V bit 0 = 1 from counter 2; VPIN_IN 0x3210 (vp0 = V bit 0) on core1 and core2.
   core1 (SHIFT_CTL 0x0050: ISR_THR 5, LSB first, AUTOPUSH 0; START 300: PC p in 302 + p): 0 LDI X,#0x7E0; 1 MOV ISR,X
   (303: ISR 0x7E0, ISR_CNT 0, BITC 0); 2 INB vp0 (304: ISR 0x7E1, ISR_CNT 1, no trigger); 3 PUSH ISR (305: pushes 1,
   BITC 0 before: the fix-4 ISR-5 only); 4 MOV ISR,X (306); 5-9 INB vp0 (307-311: the fifth insert, ISR_CNT 4 -> 5 =
   THR, triggers: BITC 1, ISR 0x7FF); 10 PUSH ISR (312: pushes 0x1F, ISR 0x7FF -> 0, ISR_CNT 5 -> 0, BITC 1 -> 0:
   ISR-5); 11 PARK.
   core2 (SHIFT_CTL 0 from reset: ISR_THR 16; START 320: PC p in 322 + p): 0 LDI X,#0x7E0; 1 MOV ISR,X; 2 INB vp0; 3
   PUSH ISR (325: pushes 0x7E1, BITC 0 before: the fix-4 ISR-16 only); 4 MOV ISR,X (326); 5-20 INB vp0 (327-342: the
   16th insert triggers, BITC 1, ISR 0xFFFF); 21 PUSH ISR (343: ISR-16); 22 PARK. *)
let prog_d1 = [ 0x87E0; 0xCF10; 0xC500; 0xC680; 0xCF10 ] @ List.init 5 (fun _ -> 0xC500) @ [ 0xC680; 0x6500 ]
let prog_d2 = [ 0x87E0; 0xCF10; 0xC500; 0xC680; 0xCF10 ] @ List.init 16 (fun _ -> 0xC500) @ [ 0xC680; 0x6500 ]

let s_d =
  let n1 = List.length prog_d1 and n2 = List.length prog_d2 in
  stim ~len:360 ~vs:(fun c -> if c < 2 then 0 else 1)
    (prog 1 0 256 prog_d1 @ prog 2 0 (256 + n1) prog_d2
     @ seq (256 + n1 + n2) [ B.wcfg 1 0x00 0x0050; B.wcfg 1 0x11 0x3210; B.wcfg 2 0x11 0x3210 ]
     @ [ (300, B.ctrl 1 1); (320, B.ctrl 2 1) ])

let expects : P.expect list =
  let a = ex "cls-a" in
  let f c = P.First (row c) in
  let pa p = f (a_c p) in
  [ a "CLS-001" "-" (f 615); a "CLS-002" "-" (f 613) (* corrected after g1 (was pa 23, core0's NOP): core1's NOP at 0x12 (JMP !ALWAYS) retires in 613 *); a "CLS-003" "self" (f 616); a "CLS-003" "into-wrap" (f 612);
    a "CLS-004" "-" (pa 20); a "CLS-005" "-" (pa 21); a "CLS-006" "-" (pa 27);
    a "CLS-007" "X-0" (pa 214); a "CLS-007" "Y-2047" (pa 3); a "CLS-007" "TR-0" P.Never; a "CLS-007" "OSR-2047" (pa 7)
    (* fix 4, corrected (X-0 was pa 0, TR-0 was pa 4): review 3.2 / ruling 69, the register before must differ from the
       immediate; X and TR are 0 after the reset at PC 0 and 4; the first LDI X,#0 with X <> 0 is PC 214 (X 0x55 from
       PC 184), and cls-a has no LDI TR,#0 with TR <> 0 (the case is in cls-c) *);
    a "CLS-008" "0" (pa 6); a "CLS-008" "1" (f 665); a "CLS-008" "9" (f 668); a "CLS-008" "15" (f 671);
    a "CLS-009" "ADD-X" (pa 8); a "CLS-009" "SUB-Y" (pa 11); a "CLS-009" "AND-Y" (pa 13); a "CLS-009" "XOR-X" (pa 14);
    a "CLS-010" "imm+511" (pa 8); a "CLS-010" "imm-1" (pa 9); a "CLS-010" "imm-512" (pa 10); a "CLS-010" "add-carry" (pa 16);
    a "CLS-010" "sub-borrow" (pa 18);
    a "CLS-011" "X-X" (pa 32); a "CLS-011" "ISR-OSR" (pa 47); a "CLS-011" "TR-PIDREG" (pa 61);
    a "CLS-012" "mov-isr" P.Never; a "CLS-012" "isr-isr" P.Never (* fix 3, corrected (were pa 63, pa 65): review 3.3, BITC 1 before is required; ISR_THR 16 and one insert: BITC is 0 before both MOVs, and no later MOV to ISR of cls-a has BITC 1 *);
    a "CLS-013" "mov-osr" P.Never (* fix 3, corrected (was pa 50): review 3.4, OSR_CNT before < THR is required; OSR_CNT is 16 = THR before every MOV OSR,s of cls-a except PC 68 (osr-osr) *); a "CLS-013" "osr-osr" (pa 68);
    a "CLS-014" "expired" (f 662); a "CLS-014" "abandoned" (f 728);
    a "CLS-015" "X" (f (cls_e + 2)); a "CLS-015" "Y" (f (cls_e + 3));
    a "CLS-016" "X-1" (pa 72); a "CLS-016" "X-16" (pa 87); a "CLS-016" "Y-16" (pa 103);
    a "CLS-017" "X-s0" (pa 104); a "CLS-017" "X-m3" P.Never; a "CLS-017" "V-s2" (pa 111); a "CLS-017" "D-s3" (pa 117); a "CLS-017" "D-m0" P.Never
    (* fix 4, corrected (were pa 108, pa 118): review 3.5 / ruling 69, a vpin counts only if its latch changes; SETX
       0xF5 at PC 108 and SETD 0xF0 at PC 118 write the values already held (the multi-mask cases are in cls-c) *);
    a "CLS-018" "-" (pa 104);
    a "CLS-019" "-" P.Never (* W6-D2, corrected (was pa 108) after the preview of run r1, measured never: the SET of PC 108
      runs with core0 in DRIVE, where the bin's "no shadow event" part cannot apply (README R-D2-9, isa 8.4.2); the plant
      cls019-any-mode (the W4 predicate) hits it *);
    a "CLS-020" "S-s0" (pa 119); a "CLS-020" "S-s7" (pa 126); a "CLS-020" "C-m3" (pa 127); a "CLS-020" "S-m5" (pa 128); a "CLS-020" "C-s7" (pa 136);
    a "CLS-021" "X-0x00" (f 664) (* corrected after g1 (was pa 186): core1's CFGW SHIFT_CTL,X at 0x45 retires in 664 *); a "CLS-021" "X-0x06" (pa 192); a "CLS-021" "Y-0x0E" (pa 213);
    a "CLS-022" "SHIFT_CTL" (pa 216); a "CLS-022" "BE_FMT" (pa 217);
    a "CLS-023" "s0" P.Never; a "CLS-023" "s4" P.Never; a "CLS-023" "all" P.Never
    (* fix 4, corrected (were pa 137, 141, 142): review DISAGREE-low CLS-023 / ruling 69, every strobe's target must be
       nonzero before; UNDERRUN, OVERRUN and CRC_OK / STUFF_ERR / PKT_EOP / BARE_EOP are 0 there (cases in cls-c) *);
    a "CLS-024" "s0" (pa 143); a "CLS-024" "s3" (pa 146); a "CLS-024" "s01" (pa 147); a "CLS-024" "all" (pa 148);
    a "CLS-025" "1" P.Never; a "CLS-025" "8" P.Never; a "CLS-025" "16" P.Never (* fix 3, corrected (were 639, 793, pa 183): review 3.7, the CRC phase must run; BE_CTL is 0 (TX_EN 0) on core2 and core0 of cls-a, so no CRC slot follows these OUTCRCs *);
    a "CLS-026" "pass" (pa 149); a "CLS-026" "fail-00" (pa 151); a "CLS-026" "fail-3F" (pa 152);
    a "CLS-027" "always" (pa 149); a "CLS-027" "fail" (pa 151);
    a "CLS-028" "c0-0" (pa 153); a "CLS-028" "c0-15" (pa 168); a "CLS-028" "c1-0" (f 642); a "CLS-028" "c2-0" (f 622); a "CLS-028" "c2-15" (f 637);
    a "CLS-029" "OSR" (pa 170); a "CLS-029" "TR" (pa 173);
    a "CLS-030" "X" (pa 174); a "CLS-030" "PIDREG" P.Never; a "CLS-030" "ISR-16" P.Never (* fix 5, corrected (was pa 177): review w4-n-pred3-review 2.1 / ruling 80, BITC 1 and ISR_CNT > 0 before are required; the only PUSH ISR of core0 (PC 177) follows one INBC insert at PC 169 under ISR_THR 16 (ISR_CNT 0 -> 1, no trigger: BITC 0, isa 2.4), and core1's PUSH ISR of 676 follows two inserts under ISR_THR 5 (no trigger); the case is in cls-d *); a "CLS-030" "ISR-5" P.Never
    (* fix 4, corrected (were pa 176, 676): review DISAGREE-low CLS-030 / ruling 69, the pushed word must be nonzero and
       ISR-5 must show the masking (ISR bits above THR - 1 set); PIDREG is 0 at PC 176 and core1's ISR holds 2 bits at
       676 (cases in cls-c) *);
    a "CLS-031" "LDI" (f 603); a "CLS-031" "INIT" (f 623); a "CLS-031" "JMP-taken" (f 613); a "CLS-031" "DJNZ-not-taken" (f (a_c 20 + 1));
    a "CLS-031" "WAIT-met-at-issue" (f (a_c 180 + 1)); a "CLS-031" "POLL" (f (a_c 181 + 1)); a "CLS-031" "EVTW-met" (f (a_c 179 + 1));
    a "CLS-031" "OUTCRC" (f 640); a "CLS-031" "PULL" (f (a_c 170 + 1)); a "CLS-031" "PUSH" (f 677) (* core1 PUSH ISR in 676 *); a "CLS-031" "CTL" (f (a_c 137 + 1)) ]
  (* fix 3 (2026-11-22): cls-b, written before the predicates were changed (red on the old ones: CLS-001 first in 347,
     CLS-012 in 345 and 350, CLS-013 in 354, CLS-025 n in the OUTCRC row 353 + 22(n-1)) *)
  @ (let b = ex "cls-b" in
     [ b "CLS-001" "-" (f 351); b "CLS-012" "mov-isr" (f 347); b "CLS-012" "isr-isr" (f 352); b "CLS-013" "mov-osr" (f 356) ]
     @ List.init 16 (fun k -> b "CLS-025" (P.dec (k + 1)) (f ((23 * (k + 1)) + 332))))
  (* fix 4 (2026-11-22): cls-c, written before the predicates were changed (red on the old ones: CLS-005 first in 438,
     CLS-006 in 443, CLS-008 9 in 413, CLS-015 X in e+2, CLS-017 V-m1 in 450 and D-m0 in 452, CLS-018 in 446, CLS-023
     every label in 402-407, CLS-029 OSR in 416, CLS-030 X in 410 (core0's PUSH X of X 0), ISR-5 and PIDREG in 422) *)
  @ (let c = ex "cls-c" in
     let e = clsc_e in
     [ c "CLS-005" "-" (f (c_c 38)); c "CLS-006" "-" (f (c_c 45)); c "CLS-007" "X-0" (f (c_c 35)); c "CLS-007" "TR-0" (f 428);
       c "CLS-007" "Y-0" (f 430); c "CLS-007" "OSR-0" (f 431); c "CLS-008" "9" (f 415); c "CLS-015" "X" (f (e + 8)); c "CLS-015" "Y" (f (e + 5));
       c "CLS-017" "X-m0" (f (c_c 49)); c "CLS-017" "X-m3" (f (c_c 49)); c "CLS-017" "V-m0" (f (c_c 51)); c "CLS-017" "V-m1" (f (c_c 52));
       c "CLS-017" "D-m1" (f (c_c 53)); c "CLS-017" "D-m0" (f (c_c 54)); c "CLS-018" "-" (f (c_c 48));
       c "CLS-023" "s0" (f (c_c 7)); c "CLS-023" "s1" (f (c_c 17)); c "CLS-023" "s2" (f (c_c 20)); c "CLS-023" "s3" (f (c_c 22));
       c "CLS-023" "s4" (f (c_c 26)); c "CLS-023" "all" (f (c_c 34)); c "CLS-029" "OSR" (f 418); c "CLS-030" "X" (f 426);
       c "CLS-030" "ISR-5" P.Never (* fix 5, corrected (was 425): review w4-n-pred3-review 2.1 / ruling 80, BITC 1 and ISR_CNT > 0 before are required; core1's MOV ISR,X of 424 clears ISR_CNT and BITC (isa 2.4), and core1 has no later PUSH ISR; the case is in cls-d *); c "CLS-030" "PIDREG" (f (e + 9)) ])
  (* fix 5 (2026-11-23): cls-d, written before the predicate was changed (red on the old one: ISR-5 first in 305,
     ISR-16 first in 325, the pushes with BITC 0 before) *)
  @ (let d = ex "cls-d" in
     [ d "CLS-030" "ISR-5" (f 312); d "CLS-030" "ISR-16" (f 343) ])
  (* W6-D2 (2026-12-02), written before the run from the u3-cls019 case comment (test/lockstep/lrn/lrnset.ml): SETX
     vp0=1 at offset 2, the line high from 3, LEVEL(1) met at 7 (NONE); SETV vp0=1 at 8 writes the held value *)
  @ [ ex B19_shd.u3_cls019.B19_shd.lname "CLS-019" "-" (B19_shd.fk B19_shd.u3_cls019 8) ]

let plants : P.plant list =
  [ { P.plant = "cls006-no-back-to-back"; target = "CLS-006"; wrong = cls006 ~prev:false };
    { P.plant = "cls031-pull-push-swapped"; target = "CLS-031"; wrong = cls031 ~swap:true };
    (* W6-D2: CLS-019 without its shadow part (the W4 predicate) *)
    { P.plant = "cls019-any-mode"; target = "CLS-019"; wrong = cls019 } ]

(* stated before the run (plan 定19): cls006 without the back-to-back clause first hits the DJNZ at PC 24 (after a
   NOP) instead of PC 27; cls031 with PULL and PUSH exchanged gives "PULL" first in 677, the row after core1's PUSH ISR,
   instead of the row after PC 170 *)
let predict =
  [ pr "cls006-no-back-to-back" "cls-a" "CLS-006" "-" (Some (row (a_c 27))) (Some (row (a_c 24)));
    pr "cls031-pull-push-swapped" "cls-a" "CLS-031" "PULL" (Some (row (a_c 170 + 1))) (Some (row 677));
    (* W6-D2, stated before the run: the W4 predicate hits cls-a's SET of PC 108 (core0 in DRIVE), the W6-D2 one never *)
    pr "cls019-any-mode" "cls-a" "CLS-019" "-" None (Some (row (a_c 108))) ]

let batch : P.batch =
  { P.batch = "b09-cls"; preds; stims = [ ("cls-a", s_a); ("cls-b", s_b); ("cls-c", s_c); ("cls-d", s_d); B19_shd.pair B19_shd.u3_cls019 ]; expects; plants }
