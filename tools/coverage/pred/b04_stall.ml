(* Batch b04-stall: the 18 SIM bins of area STALL (W4-N role 己, 2026-11-21; contract tools/coverage/pred/README.md
   P.3-P.5). Classes by isa 5.2 row (Pv.row_of); block sources as isa 5.8 (outb_blk, inb_blk, tx_empty_b, rx_full_b)
   from the before export: AUTOPULL, AUTOPUSH, NOSTALL, ISR_THR in SHIFT_CTL (CFG.0x00), OSR_CNT, ISR_CNT, FIFO
   counts. *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv

let hit b = if b then P.one else []
let any f = List.exists f cores

type cls = EVTW | WAIT | PULL | PUSH | OUTB | INB | INBC | OTHER

let cls w =
  match row_of w with
  | Some 18 -> EVTW
  | Some 2 -> WAIT
  | Some 17 -> if bit w 7 then PUSH else PULL
  | Some 13 -> OUTB
  | Some 15 -> INB
  | Some 4 -> INBC
  | _ -> OTHER

let cls_name = function EVTW -> "EVTW" | WAIT -> "WAIT" | PULL -> "PULL" | PUSH -> "PUSH" | OUTB -> "OUTB" | INB -> "INB" | INBC -> "INBC" | OTHER -> "-"
let wcls v i = match word v i with Some w -> cls w | None -> OTHER
let count v i n = match cb v i n with Some k -> k | None -> -1
let tx_empty v i = count v i "TXF.COUNT" = 0
let rx_full v i = count v i "RXF.COUNT" = depth v

let trig v i =
  match cb v i "ISR_CNT", cfg v i 0 with
  | Some n, Some s -> let thr = match fld s 7 4 with 0 -> 16 | t -> t in n < 16 && n + 1 = thr
  | _ -> false

(* the blocking condition of the class, NOSTALL left out *)
let blocking v i = function
  | OUTB -> autopull v i && count v i "OSR_CNT" = 0 && tx_empty v i
  | INB | INBC -> autopush v i && trig v i && rx_full v i
  | PULL -> tx_empty v i
  | PUSH -> rx_full v i
  | _ -> false

let evt_mask w = w land 0xFF

(* STALL-001: an EVTW that stalled retires in h+1 after another core's EVTS with a common bit retired in h.
   [same_row] (plant): the EVTS in the retire row itself *)
let stall001 ~same_row () =
  let prev = Array.make 3 0 in
  fun v ->
    let evts = Array.init 3 (fun j -> if retire v j && not (reset_op v j) then (match word v j with Some w when row_of w = Some 23 -> evt_mask w | _ -> 0) else 0) in
    let r =
      any (fun i ->
          retire v i && (not (issue v i)) && wcls v i = EVTW
          && match word v i with
          | Some w -> List.exists (fun j -> j <> i && (if same_row then evts.(j) else prev.(j)) land evt_mask w <> 0) cores
          | None -> false)
    in
    Array.blit evts 0 prev 0 3;
    hit r

let stall002 () =
  let prev = ref 0 in
  fun v ->
    let r = any (fun i -> retire v i && (not (issue v i)) && wcls v i = EVTW && match word v i with Some w -> !prev land evt_mask w <> 0 | None -> false) in
    (prev := match wevt v with Some (s, _) -> s | None -> 0);
    hit r

let stall005 () v =
  uniq
    (List.concat_map
       (fun i ->
          let c = wcls v i in
          if issue v i && retire v i && nostall v i && List.mem c [ OUTB; INB; INBC; PULL; PUSH ] && blocking v i c then [ cls_name c ] else [])
       cores)

(* STALL-006: per core a FIFO op (PULLPUSH retire), then a CFGW retire that changes NOSTALL, then a FIFO op *)
let stall006 () =
  let st = Array.make 3 0 in
  fun v ->
    if v.P.rst then (Array.fill st 0 3 0; [])
    else
      hit
        (List.fold_left
           (fun acc i ->
              if not (retire v i) then acc
              else
                match word v i with
                | Some w when row_of w = Some 17 -> let r = st.(i) = 2 in st.(i) <- 1; acc || r
                | Some w when row_of w = Some 28 && st.(i) >= 1 ->
                  (match cfg v i 0, ca v i "CFG.0x00" with Some a, Some b when bit a 12 <> bit b 12 -> st.(i) <- 2 | _ -> ());
                  acc
                | _ -> acc)
           false cores)

let pull_dest = [| "OSR"; "X"; "Y"; "TR" |]
let push_src = [| "ISR"; "X"; "Y"; "PIDREG" |]

(* STALL-007: a NOSTALL PULL underrun with its side-set (e = 1, D-S007, ruling 38), not under a per-core RESET (X1).
   [bits54] (plant): the destination read from bits [5:4] *)
let stall007 ~bits54 () v =
  uniq
    (List.concat_map
       (fun i ->
          match word v i with
          | Some w when retire_x v i && cls w = PULL && nostall v i && tx_empty v i && bit w 4 -> [ pull_dest.(if bits54 then fld w 5 4 else fld w 6 5) ]
          | _ -> [])
       cores)

let stall008 () v =
  uniq
    (List.concat_map
       (fun i -> match word v i with Some w when retire_x v i && cls w = PUSH && nostall v i && rx_full v i -> [ push_src.(fld w 6 5) ] | _ -> [])
       cores)

(* STALL-009 (U-S009 reading B, ruling 38): the five kinds of the bin's parenthesis, each seen in a stall row of the
   core (not under its per-core RESET, X1): NCO (ACC changes or a tick), TICKP 0 -> 1, the engine at a tick (BE_CTL
   TX_EN or RX_EN), an accepted host push or pop to the core, another core's retire; hit in a stall row of a core that
   has seen all five *)
let stall009_kinds = [ "NCO"; "TICKP"; "ENGINE"; "HOST"; "OTHER" ]

let stall009 () =
  let seen = Array.init 3 (fun _ -> Hashtbl.create 5) in
  fun v ->
    if v.P.rst then (Array.iter Hashtbl.reset seen; [])
    else if not (live v) then []
    else
      hit
        (any (fun i ->
             if not (stall_x v i) then false
             else begin
               let ks =
                 (if tick v i || (match cb v i "ACC", ca v i "ACC" with Some a, Some b -> a <> b | _ -> false) then [ "NCO" ] else [])
                 @ (if cb v i "TICKP" = Some 0 && ca v i "TICKP" = Some 1 then [ "TICKP" ] else [])
                 @ (if tick v i && (cfg_bit v i 0x08 0 || cfg_bit v i 0x08 1) then [ "ENGINE" ] else [])
                 @ (if host_push v i = Some true || host_pop v i = Some true then [ "HOST" ] else [])
                 @ if List.exists (fun j -> j <> i && retire v j) cores then [ "OTHER" ] else []
               in
               List.iter (fun k -> Hashtbl.replace seen.(i) k ()) ks;
               List.for_all (Hashtbl.mem seen.(i)) stall009_kinds
             end))

(* STALL-010..012: a NOSTALL autopull underrun / autopush overrun with a side-set (e = 1) and TICKP = 1, not under a
   per-core RESET (X1) *)
let nostall_ss c () v =
  hit (any (fun i -> retire_x v i && issue_x v i && wcls v i = c && nostall v i && blocking v i c && flag_b v i "TICKP" && match word v i with Some w -> bit w 4 | None -> false))

let stall_nostall p () v = hit (any (fun i -> stall v i && nostall v i && match word v i with Some w -> p w | None -> false))

(* STALL-016: a stalled PUSH X with a host WREG X of its core during the stall, at its retire (not under a per-core
   RESET of the core, X1) *)
let stall016 () =
  let fl = Array.make 3 false in
  fun v ->
    if v.P.rst then (Array.fill fl 0 3 false; [])
    else
      hit
        (List.fold_left
           (fun acc i ->
              let pushx = match word v i with Some w -> cls w = PUSH && fld w 6 5 = 1 | None -> false in
              if pushx && stall_x v i then begin
                if issue v i then fl.(i) <- false;
                (match wreg v with Some (u, 0, _) when u = i -> fl.(i) <- true | _ -> ());
                acc
              end
              else if pushx && retire v i && not (issue v i) then (let r = fl.(i) && not (reset_op v i) in fl.(i) <- false; acc || r)
              else acc)
           false cores)

(* STALL-017: a stalled INB whose vpin level (VIS of the cycle) at the retire differs from the level at its issue; not
   under a per-core RESET (X1), not on the engine's receive vpin (VP_B with RX_EN: INB inserts the engine's bit there,
   isa 4.10; D-S017, ruling 38) *)
let stall017 () =
  let lv = Array.make 3 None in
  fun v ->
    if v.P.rst then (Array.fill lv 0 3 None; [])
    else
      hit
        (List.fold_left
           (fun acc i ->
              match word v i with
              | Some w when cls w = INB ->
                let k = fld w 6 5 in
                let engine_rx = vp_b v i = Some k && cfg_bit v i 0x08 1 in
                if stall v i && issue v i then (lv.(i) <- vin v i k; acc)
                else if retire v i && not (issue v i) then (let r = lv.(i) <> None && vin v i k <> lv.(i) && (not engine_rx) && not (reset_op v i) in lv.(i) <- None; acc || r)
                else acc
              | _ -> acc)
           false cores)

(* STALL-018: a stalled OUTB with autopull whose OSR_THR or OSR_DIR at the retire differs from its issue cycle (not
   under a per-core RESET of the core at the retire, X1) *)
let stall018 () =
  let sh = Array.make 3 None in
  fun v ->
    if v.P.rst then (Array.fill sh 0 3 None; [])
    else
      hit
        (List.fold_left
           (fun acc i ->
              let key () = Option.map (fun s -> s land 0x10F) (cfg v i 0) in
              if wcls v i = OUTB && stall v i && issue v i then (sh.(i) <- key (); acc)
              else if wcls v i = OUTB && retire v i && not (issue v i) then (let r = sh.(i) <> None && key () <> sh.(i) && not (reset_op v i) in sh.(i) <- None; acc || r)
              else acc)
           false cores)

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  let l id ls f = { P.id; cases = P.Labels ls; make = f } in
  [ s "STALL-001" (stall001 ~same_row:false);
    s "STALL-002" stall002;
    s "STALL-003" (fun () v -> hit (any (fun i -> issue v i && retire v i && wcls v i = EVTW)));
    l "STALL-004" [ "EVTW"; "WAIT"; "PULL"; "PUSH"; "OUTB"; "INB"; "INBC" ]
      (fun () v -> uniq (List.concat_map (fun i -> if stall_x v i && wcls v i <> OTHER then [ cls_name (wcls v i) ] else []) cores));
    l "STALL-005" [ "OUTB"; "INB"; "INBC"; "PULL"; "PUSH" ] stall005;
    s "STALL-006" stall006;
    l "STALL-007" [ "OSR"; "X"; "Y"; "TR" ] (stall007 ~bits54:false);
    l "STALL-008" [ "ISR"; "X"; "Y"; "PIDREG" ] stall008;
    s "STALL-009" stall009;
    s "STALL-010" (nostall_ss OUTB);
    s "STALL-011" (nostall_ss INB);
    s "STALL-012" (nostall_ss INBC);
    s "STALL-013" (stall_nostall (fun w -> cls w = EVTW));
    s "STALL-014" (stall_nostall (fun w -> cls w = WAIT && wait_m w = 0));
    s "STALL-015" (stall_nostall (fun w -> cls w = WAIT && wait_m w = 1));
    s "STALL-016" stall016;
    s "STALL-017" stall017;
    s "STALL-018" stall018 ]

(* st-a (Pv.row c = c + 3). Programs: core0 0 EVTW EV0, 1 EVTW EV1, 2 EVTW EV0, 3 PULL OSR, 4 PARK (256-260); core1
   0 EVTS EV0, 1 PARK (261, 262); core2 0-8 PUSH X, 9 CFGW SHIFT_CTL,X, 10 PUSH X, 11 PARK (263-274).
   275 START core0: refetch 276, EVTW EV0 stalls from 277 (the NCO ticks in every running cycle, P = 1.0). 282 START
   core1: refetch 283, EVTS retires 284, EV0 from 285: core0's EVTW retires 285. EVTW EV1 stalls from 286; host WEVT
   EV1 in 290: retires 291. EVTW EV0 (still set) is met in its issue cycle 292. PULL stalls from 293 (TX empty) until
   the host push of 315 (retires 316). 297 START core2: refetch 298, eight PUSH X 299-306 fill the RX FIFO, the ninth
   stalls from 307; host WREG X = 0x1055 in 308; host pop in 310: the PUSH retires 311 (with X = 0x1055); CFGW
   SHIFT_CTL,X in 312 sets NOSTALL (0x1055: NOSTALL, THR 5); PUSH X in 313 on the full FIFO is dropped. 317 STOP core1
   (PC 1); 318 host NOSTALL = 1 on core1; 319-335 core1 PC 1-17: PULL TR, PULL X, PULL Y, PULL OSR (TX empty:
   underruns), eight PUSH X, PUSH X, PUSH ISR, PUSH Y, PUSH PIDREG (dropped), WAIT EV7; 336 START: PC k issues in
   337 + k, the WAIT stalls from 354. 358 STOP; 359 EVTW EV7 at 17, 360 START: stalls from 362. 366 STOP; 367 TR = 100;
   368 WAIT EV7,TR at 17; 369 START: stalls from 371 (not expired). 375 STOP core0; 376 SHIFT_CTL = 0x1C10 (NOSTALL,
   AUTOPUSH, AUTOPULL, ISR_THR 1); 377 per-core RESET (OSR_CNT, ISR_CNT 0, PC 0); 378-389 PC 0-11: OUTB vp0 ss, eight
   PUSH X, INB vp0 ss, INBC ALWAYS ss, PARK; 390 START: refetch 391 (a tick: TICKP 1), OUTB 392 underruns, PUSH X
   393-400, INB 401 and INBC 402 overrun. 406 STOP core2 (PC 11); 407 SHIFT_CTL = 0x0810 (AUTOPUSH, ISR_THR 1); 408
   INB vp0 at 11; 409 START: refetch 410, INB stalls from 411 (RX full); V bit 0 = 1 from counter 413; host pop 415:
   retires 416. 420 STOP core1 (PC 17); 421 SHIFT_CTL = AUTOPULL; 422 OUTB vp0 at 17; 423 START: refetch 424, OUTB
   stalls from 425 (OSR_CNT 0: the PULL OSR of 341 underran; TX empty); 427 SHIFT_CTL = 0x0505 (OSR_THR 5, OSR_DIR 1,
   AUTOPULL); host push 429: retires 430. *)
let s_a =
  stim ~len:440 ~vs:(fun c -> if c >= 413 then 1 else 0)
    (prog 0 0 256 [ 0xC701; 0xC702; 0xC701; 0xC600; 0x6500 ]
     @ prog 1 0 261 [ 0xCC01; 0x6500 ]
     @ prog 2 0 263 (List.init 9 (fun _ -> 0xC6A0) @ [ 0xD000; 0xC6A0; 0x6500 ])
     @ [ (275, B.ctrl 0 1); (282, B.ctrl 1 1); (290, B.wevt ~set:2 ~clr:0); (297, B.ctrl 2 1); (308, B.wreg 2 0 0x1055);
         (310, B.pop 2); (315, B.push 0 0x77); (317, B.ctrl 1 2); (318, B.wcfg 1 0 0x1000) ]
     @ prog 1 1 319 ([ 0xC660; 0xC620; 0xC640; 0xC600 ] @ List.init 8 (fun _ -> 0xC6A0) @ [ 0xC6A0; 0xC680; 0xC6C0; 0xC6E0; 0x5F00 ])
     @ [ (336, B.ctrl 1 1); (358, B.ctrl 1 2); (359, B.wprog 1 17 0xC780); (360, B.ctrl 1 1); (366, B.ctrl 1 2);
         (367, B.wreg 1 2 100); (368, B.wprog 1 17 0x5F20); (369, B.ctrl 1 1); (375, B.ctrl 0 2); (376, B.wcfg 0 0 0x1C10);
         (377, B.ctrl 0 4) ]
     @ prog 0 0 378 ([ 0xC411 ] @ List.init 8 (fun _ -> 0xC6A0) @ [ 0xC511; 0x4591; 0x6500 ])
     @ [ (390, B.ctrl 0 1); (406, B.ctrl 2 2); (407, B.wcfg 2 0 0x0810); (408, B.wprog 2 11 0xC500); (409, B.ctrl 2 1);
         (415, B.pop 2); (420, B.ctrl 1 2); (421, B.wcfg 1 0 0x0400); (422, B.wprog 1 17 0xC400); (423, B.ctrl 1 1);
         (427, B.wcfg 1 0 0x0505); (429, B.push 1 0xABCD) ])

(* ---- stimuli added after the independent review (docs/plans/w4-n-pred1-review/review.md, ruling 38) ---- *)

(* st-b.
   core1 (U-S009): NCO_PER 8.0 (256; a host write restarts the NCO: ACC 0, TICKP 0), BE_CTL TX_EN (257: the engine is
   on), 0 EVTW EV7 (0xC780), 1 PARK (258, 259). START 290: refetch 291, EVTW stalls from 292 (EV7 never set): the NCO
   moves (ACC + 1.0 per running cycle); host push to core1's TX FIFO in 293 (accepted, nothing pops it); core0's PULLs
   retire in 296-299; the 8th running cycle 298 ticks: TICKP 0 -> 1 and an engine slot (TX_EN) during the stall. All five
   kinds by 298 (row 301).
   core0 (D-S007): NOSTALL (260); 0 PULL TR, e = 1 (0xC671), 1 PULL X, e = 1 (0xC631), 2 PULL Y, e = 1 (0xC651), 3 PULL
   OSR, e = 1 (0xC611), 4 PARK (261-265); START 294: refetch 295, the four PULLs underrun on the empty TX FIFO in
   296-299 (rows 299-302) with their side-sets.
   core2 (D-S017): INSEL vpin2 <- input 2 (0x0200), BE_PINS VP_B = vp2 (0x0008), BE_CTL RX_EN (0x0002), SHIFT_CTL
   AUTOPUSH, ISR_THR 1 (0x0810) (266-269); 0-7 PUSH X, 8 INB vp2 (0xC540), 9 PARK (270-279). START 305: refetch 306,
   PUSH X 307-314 (RX full), INB on the engine's receive vpin (VP_B with RX_EN, isa 4.10 semantics 1: it inserts the
   engine's bit, not VIS) stalls from 315; V bit 2 = 1 from 317; host pop 319: the INB retires 320. *)
let s_b =
  stim ~len:340 ~vs:(fun c -> if c >= 317 then 4 else 0)
    ([ (256, B.wcfg 1 0x02 0x0800); (257, B.wcfg 1 0x08 0x0001); (258, B.wprog 1 0 0xC780); (259, B.wprog 1 1 0x6500);
       (260, B.wcfg 0 0x00 0x1000) ]
     @ prog 0 0 261 [ 0xC671; 0xC631; 0xC651; 0xC611; 0x6500 ]
     @ [ (266, B.wcfg 2 0x11 0x0200); (267, B.wcfg 2 0x13 0x0008); (268, B.wcfg 2 0x08 0x0002); (269, B.wcfg 2 0x00 0x0810) ]
     @ prog 2 0 270 (List.init 8 (fun _ -> 0xC6A0) @ [ 0xC540; 0x6500 ])
     @ [ (290, B.ctrl 1 1); (293, B.push 1 0x99); (294, B.ctrl 0 1); (305, B.ctrl 2 1); (319, B.pop 2) ])

(* st-r (X1): core0 in segments k = 0..8, base b = 300 + 40k: b SHIFT_CTL, b+1.. program from PC 0, START b+20 (refetch
   b+21, PC j issues in b+22+j for 1-cycle words), a per-core RESET of core0 in the row of the event (isa 3.14.7: the
   event is discarded; core0 HALTED, PC 0, FIFOs and ISR/OSR counts cleared, configuration kept).
   0 STALL-004: PULL OSR stalls in b+22 (TX empty), RESET b+22. 1 STALL-007: NOSTALL, PULL X e = 1 (0xC631) underruns
   b+22, RESET b+22. 2 STALL-008: NOSTALL, PUSH X x 8 (b+22..b+29), PUSH ISR overruns b+30, RESET b+30. 3 STALL-010:
   SHIFT_CTL 0x1C10 (NOSTALL, AUTOPUSH, AUTOPULL, ISR_THR 1), OUTB vp0 ss (0xC411) underruns b+22 (TICKP 1 from the
   refetch's tick), RESET b+22. 4 STALL-011: 0x1C10, PUSH X x 8, INB vp0 ss (0xC511) overruns b+30, RESET b+30.
   5 STALL-012: 0x1C10, PUSH X x 8, INBC ALWAYS ss (0x4591) overruns b+30, RESET b+30. 6 STALL-016: SHIFT_CTL 0, PUSH X x
   9: the 9th stalls from b+30 (RX full); host WREG X b+32; host pop b+34: it retires b+35, RESET b+35. 7 STALL-017:
   0x0810 (AUTOPUSH, ISR_THR 1), PUSH X x 8, INB vp0 (0xC500) stalls from b+30; V bit 0 = 1 in b+32..b+39; host pop b+34:
   it retires b+35, RESET b+35. 8 STALL-018: 0x0400 (AUTOPULL), OUTB vp0 (0xC400) stalls from b+22 (OSR_CNT 0, TX empty);
   SHIFT_CTL 0x0505 b+24 (OSR_THR 5, OSR_DIR 1); host push b+26: it retires b+27, RESET b+27. *)
let r_segs =
  let px8 = List.init 8 (fun _ -> 0xC6A0) in
  [ (0x0000, [ 0xC600 ], 22, []);
    (0x1000, [ 0xC631 ], 22, []);
    (0x1000, px8 @ [ 0xC680 ], 30, []);
    (0x1C10, [ 0xC411 ], 22, []);
    (0x1C10, px8 @ [ 0xC511 ], 30, []);
    (0x1C10, px8 @ [ 0x4591 ], 30, []);
    (0x0000, px8 @ [ 0xC6A0 ], 35, [ (32, B.wreg 0 0 0x1234); (34, B.pop 0) ]);
    (0x0810, px8 @ [ 0xC500 ], 35, [ (34, B.pop 0) ]);
    (0x0400, [ 0xC400 ], 27, [ (24, B.wcfg 0 0x00 0x0505); (26, B.push 0 0x0F0F) ]) ]

let rbase k = 300 + (40 * k)

let s_r =
  stim ~len:(rbase (List.length r_segs) + 5)
    ~vs:(fun c -> let b = rbase 7 in if c >= b + 32 && c < b + 40 then 1 else 0)
    (List.concat
       (List.mapi
          (fun k (sh, ws, rst, ops) ->
             let b = rbase k in
             [ (b, B.wcfg 0 0x00 sh) ] @ List.mapi (fun j w -> (b + 1 + j, B.wprog 0 j w)) ws @ [ (b + 20, B.ctrl 0 1); (b + rst, B.ctrl 0 4) ]
             @ List.map (fun (d, o) -> (b + d, o)) ops)
          r_segs))

let new_expects : P.expect list =
  let b = ex "st-b" and r = ex "st-r" in
  let f k = P.First k in
  [ b "STALL-007" "TR" (f 299); b "STALL-007" "X" (f 300); b "STALL-007" "Y" (f 301); b "STALL-007" "OSR" (f 302);
    b "STALL-009" "-" (f 301); b "STALL-017" "-" P.Never;
    r "STALL-004" "PULL" P.Never; r "STALL-007" "X" P.Never; r "STALL-008" "ISR" P.Never; r "STALL-010" "-" P.Never;
    r "STALL-011" "-" P.Never; r "STALL-012" "-" P.Never; r "STALL-016" "-" P.Never; r "STALL-017" "-" P.Never;
    r "STALL-018" "-" P.Never ]

let expects : P.expect list =
  let a = ex "st-a" in
  let f k = P.First k in
  [ a "STALL-001" "-" (f 288); a "STALL-002" "-" (f 294); a "STALL-003" "-" (f 295);
    a "STALL-004" "EVTW" (f 280); a "STALL-004" "PULL" (f 296); a "STALL-004" "PUSH" (f 310); a "STALL-004" "WAIT" (f 288) (* core1's PARK (WAIT !ALWAYS) from 285 *);
    a "STALL-004" "INB" (f 414); a "STALL-004" "OUTB" (f 428); a "STALL-004" "INBC" P.Never;
    a "STALL-005" "PUSH" (f 316); a "STALL-005" "PULL" (f 341); a "STALL-005" "OUTB" (f 395); a "STALL-005" "INB" (f 404);
    a "STALL-005" "INBC" (f 405);
    a "STALL-006" "-" (f 316);
    a "STALL-007" "TR" P.Never; a "STALL-007" "X" P.Never; a "STALL-007" "Y" P.Never; a "STALL-007" "OSR" P.Never
    (* all four corrected after the review (D-S007, ruling 38): the bin needs the side-set (e = 1); the PULLs of st-a
       have e = 0; st-b has the four with e = 1 *);
    a "STALL-008" "X" (f 316); a "STALL-008" "ISR" (f 354); a "STALL-008" "Y" (f 355); a "STALL-008" "PIDREG" (f 356);
    a "STALL-009" "-" P.Never (* corrected after the review (U-S009, stricter reading, ruling 38): all five
                                   activity kinds during the stalls of a core; no core of st-a has the bit engine on
                                   (BE_CTL 0), so the engine kind never occurs *);
    a "STALL-010" "-" (f 395); a "STALL-011" "-" (f 404); a "STALL-012" "-" (f 405);
    a "STALL-013" "-" (f 365); a "STALL-014" "-" (f 317) (* core2's PARK from 314, NOSTALL 1 since its CFGW of 312 *); a "STALL-015" "-" (f 374);
    a "STALL-016" "-" (f 314); a "STALL-017" "-" (f 419); a "STALL-018" "-" (f 433) ]
  @ new_expects

let plants : P.plant list =
  [ { P.plant = "stall001-evts-same-row"; target = "STALL-001"; wrong = stall001 ~same_row:true };
    { P.plant = "stall007-dest-bits-5-4"; target = "STALL-007"; wrong = stall007 ~bits54:true };
    { P.plant = "stall013-nostall-ignored"; target = "STALL-013"; wrong = (fun () v -> hit (any (fun i -> stall v i && wcls v i = EVTW))) } ]

(* stall001 with the EVTS in the retire row: core1's EVTS retires in 284, one row before the EVTW: never.
   stall007 reading r from bits [5:4]: st-b's PULL TR (0xC671) and PULL X (0xC631) give TR, PULL Y (0xC651) gives X: X
   first in 301, one row after the right 300 (prediction moved to st-b after the review: st-a's PULLs have e = 0, D-S007).
   stall013 without NOSTALL: core0's EVTW stalls from 277 (NOSTALL 0): row 280. *)
let predict =
  [ pr "stall001-evts-same-row" "st-a" "STALL-001" "-" (Some 288) None;
    pr "stall007-dest-bits-5-4" "st-b" "STALL-007" "X" (Some 300) (Some 301);
    pr "stall013-nostall-ignored" "st-a" "STALL-013" "-" (Some 365) (Some 280) ]

let batch : P.batch = { P.batch = "b04-stall"; preds; stims = [ ("st-a", s_a); ("st-b", s_b); ("st-r", s_r) ]; expects; plants }
