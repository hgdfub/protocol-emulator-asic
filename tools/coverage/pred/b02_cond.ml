(* Batch b02-cond: the 12 SIM bins of area COND (W4-N role 己, 2026-11-21; contract tools/coverage/pred/README.md
   P.3-P.5). Conditions are evaluated with Pv.cond (isa 5.4, 5.8: registered sources from the before export, VIS of
   the cycle = after.VIS_PREV, VIS of the previous cycle = before.VIS_PREV). An instruction "reads" condition idx in
   an execute cycle of a JMP, WAIT, INBC or ASSERT word with D[12:8] = idx. *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv

let tri ex1 ex2 a b =
  List.concat_map
    (fun c ->
       List.concat_map
         (fun i -> List.filter_map (fun x -> let l = sp "%di%d%s" c i x in if l = ex1 || l = ex2 then None else Some l) [ a; b ])
         [ 0; 1 ])
    (List.init 27 (fun k -> k + 5))

let c1_labels = tri "5i0N" "5i1T" "T" "N"
let c2_labels = tri "5i0s0" "5i1s0" "s0" "s1"
let c3_labels = tri "5i0F" "5i1P" "P" "F"

(* f v i w for every core retiring word w (DOUT) in this row *)
let on_retire f () v =
  uniq (List.concat_map (fun i -> if retire v i then (match cb v i "DOUT" with Some w -> f v i w | None -> []) else []) cores)

(* the same, not under a per-core RESET of the core (X1, ruling 38: the INBC insert and the ASSERT report of that row
   are discarded, isa 3.14.7); COND-001 keeps [on_retire] (its next address shows in the DOUT load) *)
let on_retire_x f () v =
  uniq (List.concat_map (fun i -> if retire_x v i then (match cb v i "DOUT" with Some w -> f v i w | None -> []) else []) cores)

(* f v i w idx for every core executing a condition-reading word w with index idx in this row *)
let reads f v =
  List.concat_map
    (fun i -> match word v i with Some w when reads_cond w -> f v i w (cidx w) | _ -> [])
    cores

let lab w s = sp "%di%d%s" (cidx w) (cinv w) s

let cond001 () v =
  uniq (on_retire (fun v i w -> if is_jmp w then (match cval v i w with Some t -> [ lab w (if t then "T" else "N") ] | None -> []) else []) () v)

let cond002 () v =
  on_retire_x (fun v i w -> if is_inbc w then (match cond v i (cidx w) (w land 0xF) with Some s -> [ lab w (if s then "s1" else "s0") ] | None -> []) else []) () v

let cond003 () v =
  on_retire_x (fun v i w -> if is_assert w then (match cval v i w with Some p -> [ lab w (if p then "P" else "F") ] | None -> []) else []) () v

(* COND-004 sources: registered, visible to an instruction in t+1 *)
let reg_sources =
  [ ("TICK", 0); ("BITC", 13); ("CRCOK", 17); ("STUFFERR", 18); ("PKTEOP", 19); ("BAREEOP", 20); ("UNDERRUN", 21);
    ("OVERRUN", 22); ("TOUT", 23) ]
  @ List.init 8 (fun k -> (sp "EV%d" k, 24 + k))

let src_name idx = match List.find_opt (fun (_, k) -> k = idx) reg_sources with Some (n, _) -> Some n | None -> None

(* COND-004: an instruction in row r reads a registered source that is 1 in r, and the same core read the same source
   in r-1 and saw 0 (D-C004, ruling 38: the event of r-1 is shown to an instruction in r-1 as not yet visible, as a
   WAIT stalled on the source does). [late] (plant): the event row itself, the source 0 before and 1 after the step of
   r *)
let cond004 ~late () =
  let prev = Array.make_matrix 3 32 None in
  fun v ->
    let r =
      if not (live v) then []
      else
        reads
          (fun v i _w idx ->
             match src_name idx with
             | None -> []
             | Some n ->
               let now = cond v i idx 0 in
               if late then (
                 let aft =
                   match idx with
                   | k when k >= 24 -> Option.map (fun e -> bit e (k - 24)) (av v "EVT")
                   | _ -> None
                 in
                 if now = Some false && aft = Some true then [ n ] else [])
               else if now = Some true && prev.(i).(idx) = Some false then [ n ]
               else [])
          v
    in
    (* what each core read in this row: the value of the source its word reads, None for every other source *)
    List.iter
      (fun i ->
         Array.fill prev.(i) 0 32 None;
         if live v then
           match word v i with
           | Some w when reads_cond w && src_name (cidx w) <> None -> prev.(i).(cidx w) <- cond v i (cidx w) 0
           | _ -> ())
      cores;
    uniq r

(* COND-005: register-derived sources whose value changed at the edge before r, read in r *)
let reg_derived = [ ("TXNE", 1); ("RXNF", 2); ("XZ", 6); ("YZ", 7); ("XNEY", 8) ]

let cond005 () =
  let prev = Array.make_matrix 3 32 None in
  fun v ->
    let r =
      if not (live v) then []
      else
        reads
          (fun v i _ idx ->
             match List.find_opt (fun (_, k) -> k = idx) reg_derived with
             | Some (n, _) -> (
                 match cond v i idx 0, prev.(i).(idx) with Some a, Some b when a <> b -> [ n ] | _ -> [])
             | None -> [])
          v
    in
    List.iter (fun i -> List.iter (fun (_, idx) -> prev.(i).(idx) <- (if live v then cond v i idx 0 else None)) reg_derived) cores;
    uniq r

let pair_prev v i =
  let* a = vp_a v i in
  let* b = vp_b v i in
  let* x = vin_prev v i a in
  let* y = vin_prev v i b in
  Some ((x lsl 1) lor y)

(* COND-006: a VIS-based source read in the cycle in which its value changed with its VIS input (the instruction sees
   the pad value of VIS(t), not VIS(t-1)); EDGE and CHG when true (they are change detectors). [late] (plant): VIS(t-1) against
   VIS(t-2) *)
let cond006 ~late () =
  let pv = Array.make_matrix 3 4 None in
  fun v ->
    let r =
      if not (live v) then []
      else
        reads
          (fun v i w idx ->
             match idx with
             | 9 | 10 | 11 | 12 ->
               let k = idx - 9 in
               let a, b = if late then (vin_prev v i k, pv.(i).(k)) else (vin v i k, vin_prev v i k) in
               (match a, b with Some x, Some y when x <> y -> [ sp "P%d" k ] | _ -> [])
             | 14 | 15 | 16 -> (
                 if late then []
                 else
                   (* D-C006 (ruling 38): only if the condition itself differs between VIS(t) and VIS(t-1) (the
                      pair state codes: J 1, K 2, SE0 0) *)
                   let code = List.nth [ 1; 2; 0 ] (idx - 14) in
                   match pair v i, pair_prev v i with
                   | Some x, Some y when (x = code) <> (y = code) -> [ List.nth [ "J"; "K"; "SE0" ] (idx - 14) ]
                   | _ -> [])
             | 3 -> if late then [] else if cond v i 3 (w land 0xF) = Some true then [ "EDGE" ] else []
             | 4 -> if late then [] else if cond v i 4 (w land 0xF) = Some true then [ "CHG" ] else []
             | _ -> [])
          v
    in
    List.iter (fun i -> for k = 0 to 3 do pv.(i).(k) <- (if live v then vin_prev v i k else None) done) cores;
    uniq r

let pair_name = function 0 -> "SE0" | 1 -> "J" | 2 -> "K" | _ -> "SE1"

(* BE_PINS as held, per core, with the value of the previous live row: Some (previous, current) *)
let bp_tracker () =
  let prev = Array.make 3 None in
  fun v ->
    let cur = List.map (fun i -> if live v then cfg v i 0x13 else None) cores in
    let r = List.mapi (fun i c -> match prev.(i), c with Some p, Some c -> Some (p, c) | _ -> None) cur in
    List.iteri (fun i c -> prev.(i) <- c) cur;
    r

(* COND-008 (U-C008, stricter reading, ruling 38): a J, K or SE0 condition read with the pair in state s, labelled
   by s; a label is hit once its state has been read under all four (DIFF, PKT_MODE) values (BE_PINS bits 4, 5 as
   held in the cycle), on any core, and in every later such read *)
let cond008 () =
  let seen = Hashtbl.create 16 in
  fun v ->
    uniq
      (reads
         (fun v i _ idx ->
            if idx >= 14 && idx <= 16 then
              match pair v i, cfg v i 0x13 with
              | Some s, Some p ->
                let l = pair_name s in
                Hashtbl.replace seen (l, (p lsr 4) land 3) ();
                if List.for_all (fun m -> Hashtbl.mem seen (l, m)) [ 0; 1; 2; 3 ] then [ l ] else []
              | _ -> []
            else [])
         v)

(* a VP_A/VP_B swap from BE_PINS o to n: new VP_A = old VP_B, new VP_B = old VP_A, the two vpins different *)
let swap o n = let a = o land 3 and b = (o lsr 2) land 3 in a <> b && n land 3 = b && (n lsr 2) land 3 = a

(* the pair state of core i in this cycle under BE_PINS value p *)
let pair_pins v i p = let* x = vin v i (p land 3) in let* y = vin v i ((p lsr 2) land 3) in Some ((x lsl 1) lor y)

(* COND-010 (D-C010, ruling 38): BE_PINS changed at the edge before r (written in r-1) by a VP_A/VP_B swap, and in r
   an anchored WAIT (a = 1: the conditions and the anchor) reads J, K or SE0 whose value under the new pair differs
   from its value under the old pins. [write_cycle] (plant): the change taken from the write row itself (before
   against after) *)
let cond010 ~write_cycle () =
  let tr = bp_tracker () in
  fun v ->
    let ch = tr v in
    if not (live v) then []
    else
      uniq
        (reads
           (fun v i w idx ->
              let pins =
                if write_cycle then (match cfg v i 0x13, ca v i "CFG.0x13" with Some a, Some b -> Some (a, b) | _ -> None)
                else List.nth ch i
              in
              match pins with
              | Some (o, n) when swap o n && is_wait w && bit w 4 && idx >= 14 && idx <= 16 -> (
                  let code = List.nth [ 1; 2; 0 ] (idx - 14) in
                  match pair_pins v i n, pair_pins v i o with
                  | Some x, Some y when (x = code) <> (y = code) -> P.one
                  | _ -> [])
              | _ -> [])
           v)

(* receive not masked by a transmit (isa 6.13.7): the mask runs from s0, the tick that applies PKT_TX_START, to the
   release slot's tick; TX_PH = IDLE as held in the cycle and no PKT_TX_START request pending (a pending request
   applied at a tick of this cycle would make it s0) *)
let rx_unmasked v i = cb v i "TX_PH" = Some 0 && cb v i "REQ.PKT_TX_START" = Some 0

(* COND-011: a BE_PINS change of the pins (bits 3:0, D-C011, ruling 38) with PKT_MODE = 1 and RX_EN = 1 on a running
   core; after the second review (docs/plans/w4-n-pred1-review2/review.md 2.1): in the first row of the new value
   the pair decoded from the new pins differs from the pair the old pins give in the same cycle, and receive is not
   masked *)
let cond011 () =
  let tr = bp_tracker () in
  fun v ->
    let ch = tr v in
    if not (live v) then []
    else
      uniq
        (List.concat_map
           (fun i ->
              match List.nth ch i with
              | Some (p, c)
                when p land 0xF <> c land 0xF && bit c 5 && cfg_bit v i 0x08 1 && run_b v i <> Some 0 && run_b v i <> None
                     && rx_unmasked v i -> (
                  match pair_pins v i c, pair_pins v i p with Some x, Some y when x <> y -> P.one | _ -> [])
              | _ -> [])
           cores)

let cond012 () =
  let tr = bp_tracker () in
  let pend = Array.make 3 false in
  fun v ->
    let ch = tr v in
    if not (live v) then (Array.fill pend 0 3 false; [])
    else
      uniq
        (List.concat_map
           (fun i ->
              (match List.nth ch i with
               | Some (p, c) when p land 0x1F <> c land 0x1F ->
                 if cb v i "TX_PH" = Some 0 && cb v i "RX_PH" = Some 0 && cb v i "REQ.OUTCRC" = Some 0 && cb v i "CRC_P" = Some 0
                 then pend.(i) <- true
               | _ -> ());
              if pend.(i) && tick v i then (pend.(i) <- false; P.one) else [])
           cores)

let preds : P.pred list =
  let l id ls f = { P.id; cases = P.Labels ls; make = f } in
  [ l "COND-001" c1_labels cond001;
    l "COND-002" c2_labels cond002;
    l "COND-003" c3_labels cond003;
    l "COND-004" (List.map fst reg_sources) (cond004 ~late:false);
    l "COND-005" (List.map fst reg_derived) cond005;
    l "COND-006" [ "P0"; "P1"; "P2"; "P3"; "EDGE"; "CHG"; "J"; "K"; "SE0" ] (cond006 ~late:false);
    { P.id = "COND-007"; cases = P.Single;
      make = (fun () v -> uniq (reads (fun v i _ idx -> if idx >= 9 && idx <= 12 && vp_b v i = Some (idx - 9) && cfg_bit v i 0x08 1 then P.one else []) v)) };
    l "COND-008" [ "J"; "K"; "SE0"; "SE1" ] cond008;
    l "COND-009" [ "XNEY.eq"; "XNEY.ne"; "XZ.0"; "XZ.FFFF"; "YZ.0"; "YZ.FFFF" ]
      (fun () v ->
         uniq
           (reads
              (fun v i _ idx ->
                 let r n = match cb v i n with Some 0 -> [ "0" ] | Some 0xFFFF -> [ "FFFF" ] | _ -> [] in
                 match idx with
                 | 8 -> (match cond v i 8 0 with Some true -> [ "XNEY.ne" ] | Some false -> [ "XNEY.eq" ] | None -> [])
                 | 6 -> List.map (fun s -> "XZ." ^ s) (r "X")
                 | 7 -> List.map (fun s -> "YZ." ^ s) (r "Y")
                 | _ -> [])
              v));
    { P.id = "COND-010"; cases = P.Single; make = cond010 ~write_cycle:false };
    { P.id = "COND-011"; cases = P.Single; make = cond011 };
    { P.id = "COND-012"; cases = P.Single; make = cond012 } ]

(* ---- stimuli (Pv.row c = c + 3) ---- *)

(* cond-a: core0 runs a table of 1-cycle words from PC 0 (written at counters 256-271), START at 300: refetch 301,
   PC k issues in 302 + k = row 305 + k. X = Y = 0 and EVT = 0 throughout (nothing writes them). Each JMP targets
   the next address, so the flow is linear. 0 JMP ALWAYS (T), 1 JMP !ALWAYS (N), 2 JMP XZ (T), 3 JMP !XZ (N),
   4 JMP XNEY (N), 5 JMP !XNEY (T), 6 JMP EV0 (N), 7 JMP !EV0 (T), 8 INBC ALWAYS (source 1), 9 INBC !ALWAYS (source 1),
   10 INBC XNEY (source 0), 11 INBC !EV0 (source 0), 12 ASSERT ALWAYS (pass), 13 ASSERT !EV0 (pass), 14 ASSERT EV0
   (fails; HALT_ON_DIV = 0), 15 PARK. *)
let cond_a_prog =
  [ 0x0501; 0x2502; 0x0603; 0x2604; 0x0805; 0x2806; 0x1807; 0x3808; 0x4580; 0x6580; 0x4880; 0x7880; 0x45C0; 0x78C0;
    0x58C0; 0x6500 ]

let s_a = stim ~len:340 (prog 0 0 256 cond_a_prog @ [ (300, B.ctrl 0 1) ])

(* cond-b: core1: 0 WAIT EV0, 1 WAIT !XZ, 2 WAIT P1, 3 WAIT J, 4 JMP YZ,5, 5 PARK (counters 256-261); BE_CTL RX_EN = 1
   (262), BE_PINS VP_A = 0, VP_B = 1 (263), VPIN_IN INSEL1 = 1 (264; INSEL0 = 0), START 265: refetch 266 (a running
   cycle: the NCO ticks, isa 7.3.1 case 5 with P = 1.0, so COND-012's pending BE_PINS change of 263 is used there, row
   269), WAIT EV0 stalls from 267. Host WEVT set EV0 in 280: the WAIT sees EV0 in 281 and retires (row 284). WAIT !XZ
   stalls from 282; host WREG X = 5 in 285: met in 286 (row 289). WAIT P1 (vp1 = VP_B, RX_EN = 1) issues in 287 (row
   290) and stalls; V bit 1 = 1 from counter 290 (VIS bit 1 = vp1): met in 290 (row 293). WAIT J in 291: pair
   VP_A = VIS0 = 0, VP_B = VIS1 = 1 = J, met (row 294). JMP YZ in 292 (row 295), Y = 0: taken. PARK from 293.
   Core2: WAIT K at 0, PARK at 1 (294, 295), INSEL1 = 1 (296), BE_PINS VP_A = 0, VP_B = 1 (297), START 298: refetch
   299, WAIT K stalls from 300 (pair J); host BE_PINS VP_A = 1, VP_B = 0 in 305: from 306 the pair is VIS1 = 1, VIS0 =
   0 = K and the WAIT is met in 306 (row 309). *)
let s_b =
  stim ~len:340 ~vs:(fun c -> if c >= 290 then 2 else 0)
    (prog 1 0 256 [ 0x5800; 0x6600; 0x4A00; 0x4E00; 0x0705; 0x6500 ]
     @ [ (262, B.wcfg 1 0x08 0x2); (263, B.wcfg 1 0x13 0x04); (264, B.wcfg 1 0x11 0x0010); (265, B.ctrl 1 1);
         (280, B.wevt ~set:1 ~clr:0); (285, B.wreg 1 0 5) ]
     @ prog 2 0 294 [ 0x4F00; 0x6500 ]
     @ [ (296, B.wcfg 2 0x11 0x0010); (297, B.wcfg 2 0x13 0x04); (298, B.ctrl 2 1); (305, B.wcfg 2 0x13 0x01) ])

(* ---- stimuli added after the independent review (docs/plans/w4-n-pred1-review/review.md, ruling 38) ---- *)

(* cond-ar (X1): cond-a with a per-core RESET of core0 in 310, the cycle of INBC ALWAYS (PC 8); WREG PC = 12 in 311,
   START 312: refetch 313, ASSERT ALWAYS (PC 12) in 314 with a second RESET of core0 there. Both are discarded (isa
   3.14.7): no INBC insert, no ASSERT. *)
let s_ar = stim ~len:340 (prog 0 0 256 cond_a_prog @ [ (300, B.ctrl 0 1); (310, B.ctrl 0 4); (311, B.wreg 0 3 12); (312, B.ctrl 0 1); (314, B.ctrl 0 4) ])

(* cond-c.
   core2 (U-C008, D-C010, D-C011): INSEL vpin0 <- input 2, vpin1 <- input 3 (CFG 0x11 = 0x0032), BE_PINS 0x04 (VP_A
   vp0, VP_B vp1, DIFF 0, PKT_MODE 0), BE_CTL RX_EN (0x0002), WRAP 0x0000 (WS = WE = 0), PC 0 JMP J,0 (0x0E00: reads J
   every cycle, stays at 0); V bits 3:2 = 10 from counter 2 (vp0 = 0, vp1 = 1: pair J). START 280: refetch 281, JMP J
   from 282. Host BE_PINS 0x14 (DIFF) in 284, 0x24 (PKT_MODE, DIFF 0) in 286, 0x34 (both) in 288, each held from the
   next cycle (isa 2.15 table: conditions next cycle): J read under (DIFF, PKT_MODE) = 00 in 282-284, 10 in 285-286, 01
   in 287-288, 11 from 289 (row 292). The pins (bits 3:0) never change; RX_PH stays HUNT (line J), so no write is a
   host error (isa 6.4 PKT_MODE/DIFF rule).
   core0 (D-C004): 0 LDI X,#0, 1 JMP EV0,2 (0x1802), 2 PARK; START 300: refetch 301, LDI 302, JMP 303; host WEVT set
   EV0 in 302: the JMP reads EV0 = 1 in 303, but no instruction read EV0 in 302.
   core1 (D-C006, D-C010): INSEL vpin1 <- input 1 (0x0010), BE_PINS 0x04; 0 WAIT J (0x4E00), 1 WAIT K,ANC (0x4F10,
   a = 1), 2 PARK. START 310: refetch 311, WAIT J stalls from 312. V bits 1:0: 00 (SE0) to 314, 01 (vp0 = 1: K) from
   315, 10 (J) from 320: in 315 the pair changes SE0 -> K but J is false on both; in 320 J becomes true: the WAIT is met
   (row 323). WAIT K,ANC from 321 stalls (pair J). Host BE_PINS 0x01 in 325 (VP_A vp1, VP_B vp0: the swap): from 326
   the pair is (VIS1, VIS0) = (1, 0) = K, K under the old pins is false: the anchored WAIT K is met in 326 (row 329). *)
let s_c =
  let v1 c = if c >= 320 then 2 else if c >= 315 then 1 else 0 in
  stim ~len:340 ~vs:(fun c -> if c < 2 then 0 else 8 lor v1 c)
    (prog 0 0 256 [ 0x8000; 0x1802; 0x6500 ]
     @ [ (259, B.wcfg 1 0x11 0x0010); (260, B.wcfg 1 0x13 0x0004) ]
     @ prog 1 0 261 [ 0x4E00; 0x4F10; 0x6500 ]
     @ [ (264, B.wcfg 2 0x11 0x0032); (265, B.wcfg 2 0x13 0x0004); (266, B.wcfg 2 0x08 0x0002); (267, B.wcfg 2 0x10 0x0000);
         (268, B.wprog 2 0 0x0E00); (280, B.ctrl 2 1); (284, B.wcfg 2 0x13 0x0014); (286, B.wcfg 2 0x13 0x0024);
         (288, B.wcfg 2 0x13 0x0034); (300, B.ctrl 0 1); (302, B.wevt ~set:1 ~clr:0); (310, B.ctrl 1 1); (325, B.wcfg 1 0x13 0x0001) ])

(* cond-d (D-C011, a hit for the fixed COND-011; added after run g1, before its run): core2 INSEL vpin0 <- input 2,
   vpin1 <- input 3, vpin2 <- input 2 (CFG 0x11 = 0x0232), BE_PINS 0x24 (VP_A vp0, VP_B vp1, PKT_MODE 1, DIFF 0; as
   cond-c core2), BE_CTL RX_EN, PC 0 PARK (256-259); V bit 3 = 1 from counter 2 (vp0 = vp2 = 0, vp1 = 1: pair J, RX_PH
   stays HUNT). START 260: refetch 261, PARK stalls from 262 (running). Host BE_PINS 0x26 in 270 (VP_A vp2: the pins
   change, the pair stays J, no phase: no host error), held from 271: the running core in packet mode with RX_EN sees
   the new pins from 271 (row 274). *)
let s_d =
  stim ~len:290 ~vs:(fun c -> if c < 2 then 0 else 8)
    [ (256, B.wcfg 2 0x11 0x0232); (257, B.wcfg 2 0x13 0x0024); (258, B.wcfg 2 0x08 0x0002); (259, B.wprog 2 0 0x6500);
      (260, B.ctrl 2 1); (270, B.wcfg 2 0x13 0x0026) ]

(* ---- stimuli added after the second review (docs/plans/w4-n-pred1-review2/review.md 2.1, COND-011; ruling 38 rules;
   2026-11-22, before the predicate change) ----
   cond-e: cond-d with the BE_PINS write of 270 swapping the pins: 0x24 -> 0x21 (VP_A vp1, VP_B vp0; PKT_MODE 1, DIFF
   0 unchanged). With vp0 = 0 (input 2) and vp1 = 1 (input 3) the pair is J under the old pins and K under the new
   ones (isa 6.10: D+ = VP_A, D- = VP_B; K = D+ high). Held from 271 (isa 2.15 BE_PINS: monitor next cycle): the
   running core in packet mode with RX_EN, not transmitting, sees a different pair from 271 (row 274). Changing only
   VP_A/VP_B is not a host error (isa 6.2.3).
   cond-f: core2 as cond-d with BE_CTL TX_EN | RX_EN (0x0003), PC 0 CTL PKT_TX_START (0xD184), PC 1 PARK (256-260);
   START 261: refetch 262, the CTL retires 263, the request is held from 264 and applied at the first tick >= 264
   (NCO_PER 0 acts as 1.0: a tick in every running cycle, isa 7.3): s0 = 264, TX_PH = SYNC from 265 for the 8 SYNC
   slots (isa 6.12.1, 6.12.2); receive masked from s0 (isa 6.13.7). Host BE_PINS 0x21 (the swap of cond-e: pair J ->
   K) in 267, held from 268 while TX_PH = SYNC: receive is masked there, so the line monitor uses no pair: no hit. *)
let s_e =
  stim ~len:290 ~vs:(fun c -> if c < 2 then 0 else 8)
    [ (256, B.wcfg 2 0x11 0x0232); (257, B.wcfg 2 0x13 0x0024); (258, B.wcfg 2 0x08 0x0002); (259, B.wprog 2 0 0x6500);
      (260, B.ctrl 2 1); (270, B.wcfg 2 0x13 0x0021) ]

let s_f =
  stim ~len:290 ~vs:(fun c -> if c < 2 then 0 else 8)
    [ (256, B.wcfg 2 0x11 0x0232); (257, B.wcfg 2 0x13 0x0024); (258, B.wcfg 2 0x08 0x0003); (259, B.wprog 2 0 0xD184);
      (260, B.wprog 2 1 0x6500); (261, B.ctrl 2 1); (267, B.wcfg 2 0x13 0x0021) ]

let review2_expects : P.expect list = [ ex "cond-e" "COND-011" "-" (P.First 274); ex "cond-f" "COND-011" "-" P.Never ]

let new_expects : P.expect list =
  let ar = ex "cond-ar" and c = ex "cond-c" in
  [ ar "COND-002" "5i0s1" P.Never; ar "COND-003" "5i0P" P.Never; ar "COND-001" "5i0T" (P.First 305);
    c "COND-004" "EV0" P.Never; c "COND-006" "J" (P.First 323); c "COND-008" "J" (P.First 292); c "COND-010" "-" (P.First 329);
    c "COND-011" "-" P.Never; ex "cond-d" "COND-011" "-" P.Never
    (* corrected after the second review (docs/plans/w4-n-pred1-review2/review.md 2.1, ruling 38 rules): was First
       274; cond-d's write 0x24 -> 0x26 changes VP_A from vp0 to vp2, both at level 0, so the pair stays J: an RTL
       whose monitor kept the old pair would look the same, and the bin is not shown (cond-e is the hit) *) ]

let expects : P.expect list =
  let a = ex "cond-a" and b = ex "cond-b" in
  let f k = P.First k in
  [ a "COND-001" "5i0T" (f 305); a "COND-001" "5i1N" (f 306); a "COND-001" "6i0T" (f 307); a "COND-001" "6i1N" (f 308);
    a "COND-001" "8i0N" (f 309); a "COND-001" "8i1T" (f 310); a "COND-001" "24i0N" (f 311); a "COND-001" "24i1T" (f 312);
    a "COND-001" "6i0N" P.Never; b "COND-001" "7i0T" (f 295);
    a "COND-002" "5i0s1" (f 313); a "COND-002" "5i1s1" (f 314); a "COND-002" "8i0s0" (f 315); a "COND-002" "24i1s0" (f 316);
    a "COND-002" "8i0s1" P.Never; b "COND-002" "5i0s1" P.Never;
    a "COND-003" "5i0P" (f 317); a "COND-003" "24i1P" (f 318); a "COND-003" "24i0F" (f 319); a "COND-003" "24i0P" P.Never;
    b "COND-004" "EV0" (f 284); a "COND-004" "EV0" P.Never; b "COND-004" "TICK" P.Never;
    b "COND-005" "XZ" (f 289); a "COND-005" "XZ" P.Never; a "COND-005" "XNEY" P.Never;
    b "COND-006" "P1" (f 293); b "COND-006" "J" P.Never; b "COND-006" "K" P.Never; a "COND-006" "P1" P.Never;
    b "COND-007" "-" (f 290); a "COND-007" "-" P.Never;
    b "COND-008" "J" P.Never; b "COND-008" "K" P.Never (* both corrected after the review (U-C008, stricter reading, ruling 38): a
                                                         case needs reads under all four (DIFF, PKT_MODE) values; cond-b
                                                         reads J and K only with DIFF = PKT_MODE = 0 *); b "COND-008" "SE1" P.Never; a "COND-008" "J" P.Never;
    a "COND-009" "XNEY.eq" (f 309); a "COND-009" "XZ.0" (f 307); a "COND-009" "XNEY.ne" P.Never; b "COND-009" "XZ.0" (f 285);
    b "COND-009" "YZ.0" (f 295);
    b "COND-010" "-" P.Never (* corrected after the review (D-C010, ruling 38): the swap of 305 is read by a
                                  WAIT K without ANC; the bin needs the conditions and the anchors (an anchored WAIT) *); a "COND-010" "-" P.Never;
    b "COND-011" "-" P.Never; a "COND-011" "-" P.Never;
    b "COND-012" "-" (f 269); a "COND-012" "-" P.Never ]
  @ new_expects @ review2_expects

let plants : P.plant list =
  [ { P.plant = "cond004-event-cycle"; target = "COND-004"; wrong = cond004 ~late:true };
    { P.plant = "cond006-vis-one-cycle-late"; target = "COND-006"; wrong = cond006 ~late:true };
    { P.plant = "cond010-write-cycle"; target = "COND-010"; wrong = cond010 ~write_cycle:true } ]

(* cond004-event-cycle counts the WEVT cycle 280 itself (EV0 0 before, 1 after; the WAIT EV0 stalls there): row 283.
   cond006 with VIS one cycle late sees no P1 change while WAIT P1 executes (it retires in the change cycle 290):
   never. cond010 in the write cycle: cond-c's swap of 325 (the anchored WAIT K stalls there; K under the pins written
   is true, under the pins held false): row 328, one row before the right 329 (plant prediction moved to cond-c after the
   review: cond-b's WAIT K has no anchor, so the fixed COND-010 never hits there). *)
let predict =
  [ pr "cond004-event-cycle" "cond-b" "COND-004" "EV0" (Some 284) (Some 283);
    pr "cond006-vis-one-cycle-late" "cond-b" "COND-006" "P1" (Some 293) None;
    pr "cond010-write-cycle" "cond-c" "COND-010" "-" (Some 329) (Some 328) ]

let batch : P.batch = { P.batch = "b02-cond"; preds; stims = [ ("cond-a", s_a); ("cond-b", s_b); ("cond-ar", s_ar); ("cond-c", s_c); ("cond-d", s_d); ("cond-e", s_e); ("cond-f", s_f) ]; expects; plants }
