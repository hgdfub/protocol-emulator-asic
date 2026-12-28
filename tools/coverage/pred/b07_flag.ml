(* Batch b07-flag: the 7 SIM bins of area FLAG (W4-N role 己, 2026-11-21; contract tools/coverage/pred/README.md
   P.3-P.5). Flags as exported (core<n>.UNDERRUN, OVERRUN, ILL, TOUT, BITC, CRC_OK, STUFF_ERR, PKT_EOP, BARE_EOP;
   chip EVT, OP_REJ). A flag event in cycle c shows in the after export of c; a clear in c too, unless an event of
   c wins (isa 3.7.3, 2.9). CTL bank 0 (row 30 of isa 5.2, D[7] = 0): s0 CLR_UNDERRUN, s1 CLR_OVERRUN, s4 CLR_PKT.
   Host FLAG_CLR: write register, core unit, index 4 (isa 2.15.5). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv

let hit b = if b then P.one else []
let any f = List.exists f cores

let ctl0 w = row_of w = Some 30 && not (bit w 7)
let is_pull w = row_of w = Some 17 && not (bit w 7)
let is_outb w = row_of w = Some 13
let tx_empty v i = cb v i "TXF.COUNT" = Some 0

(* a retiring word of core i whose effects apply: not under a per-core RESET of the same row (isa 3.14.7) *)
let rword v i = if retire v i && not (reset_op v i) then word v i else None

(* a NOSTALL underrun of core i in this row: PULL from an empty TX FIFO, or OUTB autopull with OSR_CNT = 0 and the
   TX FIFO empty (isa 2.12, 4.9) *)
let fw_underrun v i =
  nostall v i && tx_empty v i
  && match rword v i with
  | Some w when is_pull w -> true
  | Some w when is_outb w -> autopull v i && cb v i "OSR_CNT" = Some 0
  | _ -> false

(* FLAG-001: a CTL with strobe [sbit] (s0) retires while UNDERRUN = 1 that a NOSTALL PULL / autopull set (not a
   packet abort) and clears it (0 after: D-F001, ruling 38; FLAG-002 the same for OVERRUN); [sbit] = 1 is the plant *)
let flag001 ~sbit () =
  let src = Array.make 3 false in
  fun v ->
    if v.P.rst then (Array.fill src 0 3 false; [])
    else
      let r =
        any (fun i -> src.(i) && flag_b v i "UNDERRUN" && ca v i "UNDERRUN" = Some 0 && match rword v i with Some w -> ctl0 w && bit w sbit | None -> false)
      in
      List.iter (fun i -> if fw_underrun v i then src.(i) <- true else if ca v i "UNDERRUN" <> Some 1 then src.(i) <- false) cores;
      hit r

let pkt_flags = [ "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP" ]

(* FLAG-004 (R-8a, ruling 38): per core and FLAG_CLR bit, both parts of the bin seen: a clear (bit written, the flag 1
   before and 0 after) and an event that wins (bit written, the flag 1 after); the label is hit in a row of either part
   once both have been seen. [clear_only] (plant): a clear alone hits *)
let flag004 ~clear_only () =
  let seen = Hashtbl.create 8 in
  fun v ->
    if v.P.rst then (Hashtbl.reset seen; [])
    else
      match wreg v with
      | Some (i, 4, d) when i <= 2 ->
        List.filter_map
          (fun (k, n) ->
             if not (bit d k) then None
             else begin
               let clr = flag_b v i n && ca v i n = Some 0 and win = flag_a v i n in
               if clr then Hashtbl.replace seen (i, n, `Clr) ();
               if win then Hashtbl.replace seen (i, n, `Win) ();
               if (clr || win) && Hashtbl.mem seen (i, n, `Clr) && (clear_only || Hashtbl.mem seen (i, n, `Win)) then Some n else None
             end)
          [ (0, "UNDERRUN"); (1, "OVERRUN"); (2, "ILL") ]
      | _ -> []

(* FLAG-005 (R-8b, ruling 38): one case per packet flag; per core, a CTL CLR_PKT retiring (not under a per-core RESET)
   that clears the flag (1 before, 0 after) and one under which a same-cycle set wins (the flag 1 after); the case is hit
   in a row of either part once both have been seen. [clear_only] (plant): a clear alone hits *)
let flag005 ~clear_only () =
  let seen = Hashtbl.create 8 in
  fun v ->
    if v.P.rst then (Hashtbl.reset seen; [])
    else
      uniq
        (List.concat_map
           (fun i ->
              match rword v i with
              | Some w when ctl0 w && bit w 4 ->
                List.filter_map
                  (fun n ->
                     let clr = flag_b v i n && ca v i n = Some 0 and win = flag_a v i n in
                     if clr then Hashtbl.replace seen (i, n, `Clr) ();
                     if win then Hashtbl.replace seen (i, n, `Win) ();
                     if (clr || win) && Hashtbl.mem seen (i, n, `Clr) && (clear_only || Hashtbl.mem seen (i, n, `Win)) then Some n
                     else None)
                  pkt_flags
              | _ -> [])
           cores)

(* FLAG-006 (R-1, ruling 38): per core, the three TOUT writers of the bin: a WAIT m = 01/10 retiring with TOUT 1 after
   (timeout), one with TOUT 0 after (met), and INIT o = 1 at its hold end (INIT_HOLD 1 -> 0 with INIT_HOLD.O = 1 on a
   running core, not by a per-core RESET or a MODE OP of that row); hit at a writer row once all three have been seen *)
let flag006 () =
  let seen = Array.make 3 (false, false, false) in
  fun v ->
    if v.P.rst then (Array.fill seen 0 3 (false, false, false); [])
    else
      hit
        (List.fold_left
           (fun acc i ->
              if reset_op v i then (seen.(i) <- (false, false, false); acc)
              else
                let wait_w = match rword v i with Some w -> is_wait w && (wait_m w = 1 || wait_m w = 2) | None -> false in
                let mode_op = match ctrl v with Some (u, (5 | 6)) -> u = i | _ -> false in
                let init_end =
                  live v && (not mode_op) && flag_b v i "INIT_HOLD" && flag_b v i "INIT_HOLD.O" && ca v i "INIT_HOLD" = Some 0
                  && run_b v i <> Some 0
                in
                let s1, s0, si = seen.(i) in
                let s1, s0 =
                  if wait_w then (match ca v i "TOUT" with Some 1 -> (true, s0) | Some _ -> (s1, true) | None -> (s1, s0)) else (s1, s0)
                in
                let si = si || init_end in
                seen.(i) <- (s1, s0, si);
                acc || ((wait_w || init_end) && s1 && s0 && si))
           false cores)

let core_flags = [ "UNDERRUN"; "OVERRUN"; "ILL"; "TOUT"; "BITC"; "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP" ]
let core_set v i get = List.exists (fun n -> get v i n = Some 1) core_flags

(* FLAG-007 (R-4, ruling 38: no order between the two parts): a per-core RESET of a core with a per-core flag set, and
   a chip reset that met a flag set (the after export of the last running row before it; EVT and OP_REJ included); hit
   at a per-core RESET with a flag set once such a chip reset has been seen, and in the first row after such a chip
   reset once such a RESET has been seen. [chip] = false is the plant: the chip-reset part left out *)
let flag007 ~chip () =
  let last = ref false and seen_chip = ref false and seen_core = ref false and pend = ref false in
  fun v ->
    if v.P.rst then (if !last then (seen_chip := true; pend := true); last := false; [])
    else begin
      let core_hit = any (fun i -> reset_op v i && core_set v i cb) in
      if core_hit then seen_core := true;
      let r = if chip then (core_hit && !seen_chip) || (!pend && !seen_core) else core_hit in
      pend := false;
      if live v then
        last :=
          any (fun i -> core_set v i ca)
          || (match av v "EVT" with Some e -> e <> 0 | None -> false)
          || av v "OP_REJ" = Some 1;
      hit r
    end

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  [ s "FLAG-001" (flag001 ~sbit:0);
    s "FLAG-002" (fun () v -> hit (any (fun i -> flag_b v i "OVERRUN" && ca v i "OVERRUN" = Some 0 && match rword v i with Some w -> ctl0 w && bit w 1 | None -> false)));
    s "FLAG-003"
      (fun () v ->
         hit
           (any (fun i ->
                match rword v i with
                | Some w when ctl0 w -> (bit w 0 && flag_a v i "UNDERRUN") || (bit w 1 && flag_a v i "OVERRUN")
                | _ -> false)));
    { P.id = "FLAG-004"; cases = P.Labels [ "UNDERRUN"; "OVERRUN"; "ILL" ]; make = flag004 ~clear_only:false };
    { P.id = "FLAG-005"; cases = P.Labels pkt_flags; make = flag005 ~clear_only:false };
    s "FLAG-006" flag006;
    s "FLAG-007" (flag007 ~chip:true) ]

(* fl-a (Pv.row c = c + 3 before the chip reset at index 420, c + 6 from it; the counter restarts there, so OPs are
   accepted again from index 676).
   core0, NOSTALL (271), 0 PULL X, 1 CTL CLR_UNDERRUN, 2-10 PUSH X, 11 CTL CLR_OVERRUN, 12 PULL X, 13 PUSH X, 14 PARK
   (256-270); START 290: refetch 291, PC k in 292+k. PULL X on the empty TX FIFO 292 (UNDERRUN from 293); CTL 293
   clears it; eight PUSH X 294-301 fill the RX FIFO, the ninth (302) is dropped (OVERRUN from 303); CTL 303 clears
   it; PULL X 304, PUSH X 305 set both again; host FLAG_CLR 0x3 in 310 clears both.
   core1, 0 an illegal word (272); START 320: refetch 321, trap 322 with host FLAG_CLR ILL in 322 (the event wins:
   ILL from 323); FLAG_CLR ILL again 325 clears it. Then 0 CTL CRC_INIT, 1 NOP, 2 CTL CLR_PKT, 3 CTL CRC_INIT, 4 CTL
   CLR_PKT, 5 PARK (330-335); START 340: refetch 341, CRC_INIT retires 342 and applies at the tick of 343 (generic
   mode, no-direction slot: CRC_R <- 0, CRC_OK <- (0 = CRC_RESID 0) = 1, isa 6.9.2) - CRC_OK from 344; CLR_PKT 344
   clears it; CRC_INIT 345 applies at the tick of 346, where CLR_PKT retires: the set wins (CRC_OK 1 after 346).
   core2, TX_EN (273), BE_PINS 0x34 (VP_A vp0, VP_B vp1, DIFF, PKT_MODE; 274); 0 CTL PKT_TX_START, 1-8 NOP, 9-10 CTL
   CLR_UNDERRUN, 11 PARK (275-286); START 360: refetch 361, PKT_TX_START retires 362; s0 = 363 (a tick in every
   running cycle at the reset NCO period); SYNC s0-s7 = 363-370; s8 = 371 is the first DATA slot and finds TXHOLD
   empty with no END_P: underrun abort, UNDERRUN <- 1 (isa 6.12.4); CTL CLR_UNDERRUN retires in 371 (the event
   wins) and again in 372 (cleared). STOP 390 (PC 11); PC 0x20 (392); 0x20 DELAY, 0x21 WAIT ALWAYS,TR, 0x22-0x23
   PARK (393-396); START 400: refetch 401, DELAY (TR = 0) times out in 402 (TOUT 1), the WAIT is met in 403 (TOUT 0).
   410 RESET core1 (CRC_OK = 1). 415 WEVT set EV7. Chip reset before index 420 (EVT = 0x80 in the last running row).
   676 core0 0 an illegal word; START 677: refetch 678, trap 679 (ILL from 680); 682 RESET core0. *)
let s_a =
  stim ~len:690 ~resets:[ 420 ]
    (prog 0 0 256 ([ 0xC620; 0xD101 ] @ List.init 9 (fun _ -> 0xC6A0) @ [ 0xD102; 0xC620; 0xC6A0; 0x6500 ])
     @ [ (271, B.wcfg 0 0x00 0x1000); (272, B.wprog 1 0 0xFFFF); (273, B.wcfg 2 0x08 0x0001); (274, B.wcfg 2 0x13 0x0034) ]
     @ prog 2 0 275 ([ 0xD184 ] @ List.init 8 (fun _ -> 0x2500) @ [ 0xD101; 0xD101; 0x6500 ])
     @ [ (290, B.ctrl 0 1); (310, B.wreg 0 4 3); (320, B.ctrl 1 1); (322, B.wreg 1 4 4); (325, B.wreg 1 4 4) ]
     @ prog 1 0 330 [ 0xD181; 0x2500; 0xD110; 0xD181; 0xD110; 0x6500 ]
     @ [ (340, B.ctrl 1 1); (360, B.ctrl 2 1); (390, B.ctrl 2 2); (392, B.wreg 2 3 0x20) ]
     @ prog 2 0x20 393 [ 0x6520; 0x4520; 0x6500; 0x6500 ]
     @ [ (400, B.ctrl 2 1); (410, B.ctrl 1 4); (415, B.wevt ~set:0x80 ~clr:0); (676, B.wprog 0 0 0xFFFF); (677, B.ctrl 0 1);
         (682, B.ctrl 0 4) ])

(* ---- stimuli added after the independent review (docs/plans/w4-n-pred1-review/review.md, ruling 38) ---- *)

(* fl-b: three line packets on V bits 1:0 (Pusb, D+ bit 0, D- bit 1, J idle from counter 2): a DATA0 packet with
   payload 0 1 2 3 from t0 = 440 (its close, the first cycle of the final J, in e1); a bare EOP (SE0 SE0 J) from
   e1 + 100 (close e2); a DATA0 PID with 0xFF 0xFF 0x00 sent without bit stuffing (a stuff error) from e2 + 100 (close
   e3). isa 6.13.2, 6.13.5: the status push, OVERRUN of an overflowing push and the packet flags of a close all happen
   in its close cycle (model test eng.pkrx043: the close wins over a CLR_PKT of the same cycle).
   core0 (D-F001 for FLAG-002): the receive configuration with RX_ACCEPT (256-263); 0-7 PUSH X, 8 DELAY, 9 NOP (the
   slot), 10 CTL CLR_OVERRUN (0xD102), 11 PARK (264-275); TR = e1 - 411 (276). START 400: refetch 401, the PUSHes fill
   the RX FIFO in 402-409, DELAY issues in 410 and retires on its timeout in 410 + TR - 1 (isa 3.5.3), the slot runs
   in 410 + TR, the CTL retires in 411 + TR = e1. The two payload pushes of the packet overflow (OVERRUN = 1 before
   e1); in e1 the status push overflows again: the CTL meets an OVERRUN event of its own cycle, OVERRUN stays 1,
   nothing is cleared.
   core2 (D-F001 for FLAG-001): TX_EN (277), BE_PINS 0x34 (278), NOSTALL (279); 0 PULL X, 1 CTL PKT_TX_START, 2-9 NOP,
   10 CTL CLR_UNDERRUN, 11 PARK (280-291). START 360: refetch 361, PULL X underruns in 362 (a NOSTALL firmware
   underrun, UNDERRUN from 363), PKT_TX_START retires 363, SYNC slots s0-s7 = 364-371, s8 = 372 finds TXHOLD empty:
   underrun abort, UNDERRUN <- 1 in 372 (isa 6.12.4), the cycle in which the CTL retires (PC 10): UNDERRUN stays 1.
   core1 (R-8a, FLAG-004): NOSTALL (292); 0-1 PULL X, 2-10 PUSH X, 11 PARK (293-304). START 320: refetch 321, PULL X
   underruns 322 (UNDERRUN from 323), PULL X underruns again in 323 with a host FLAG_CLR UNDERRUN in 323 (the event
   wins: UNDERRUN 1 after 323); PUSH X 324-331 fill the RX FIFO, the ninth (332) is dropped with a host FLAG_CLR
   OVERRUN in 332 (the event wins); host FLAG_CLR both in 340: both cleared (1 before, 0 after). STOP 345.
   core1 (R-8b, FLAG-005): the receive configuration without RX_ACCEPT (346-353), WRAP 0x0000 (354), 0 CTL CLR_PKT
   (0xD110, 355), PC 0 (356); START 358: refetch 359, CLR_PKT retires in every cycle from 360 (the self-loop of
   eng.pkrx043). In e1 the close sets PKT_EOP and CRC_OK (good CRC16) against the CLR_PKT (the set wins), in e1 + 1 the
   CLR_PKT clears both; the same for BARE_EOP in e2 / e2 + 1 and STUFF_ERR in e3 / e3 + 1. *)
let fl_b_h0 = 400
let fl_b_t1 = fl_b_h0 + 40
let fl_b_st1 = Pusb.packet_states (Pusb.data 0xC3 [ 0; 1; 2; 3 ])
let fl_b_e1 = Pusb.close_cycle ~t0:fl_b_t1 ~p:Pusb.p_usb fl_b_st1
let fl_b_t2 = fl_b_e1 + 100
let fl_b_st2 = Pusb.[ SE0; SE0; J ]
let fl_b_e2 = Pusb.close_cycle ~t0:fl_b_t2 ~p:Pusb.p_usb fl_b_st2
let fl_b_t3 = fl_b_e2 + 100
let fl_b_st3 = Pusb.raw_states (Pusb.byte_bits 0xC3 @ Pusb.bytes_bits [ 0xFF; 0xFF; 0x00 ])
let fl_b_e3 = Pusb.close_cycle ~t0:fl_b_t3 ~p:Pusb.p_usb fl_b_st3

let s_b =
  let l1 = Pusb.v_of_states ~t0:fl_b_t1 ~p:Pusb.p_usb fl_b_st1
  and l2 = Pusb.v_of_states ~t0:fl_b_t2 ~p:Pusb.p_usb fl_b_st2
  and l3 = Pusb.v_of_states ~t0:fl_b_t3 ~p:Pusb.p_usb fl_b_st3 in
  let vs c = if c < 2 then 0 else if c < fl_b_t2 then l1 c else if c < fl_b_t3 then l2 c else l3 c in
  let cfg i c0 l = List.mapi (fun k (a, d) -> (c0 + k, B.wcfg i a d)) l in
  stim ~len:(fl_b_e3 + 60) ~vs
    (cfg 0 256 (Pusb.pkt_cfg ())
     @ prog 0 0 264 (List.init 8 (fun _ -> 0xC6A0) @ [ 0x6520; 0x2500; 0xD102; 0x6500 ])
     @ [ (276, B.wreg 0 2 (fl_b_e1 - fl_b_h0 - 11)); (277, B.wcfg 2 0x08 0x0001); (278, B.wcfg 2 0x13 0x0034); (279, B.wcfg 2 0x00 0x1000) ]
     @ prog 2 0 280 ([ 0xC620; 0xD184 ] @ List.init 8 (fun _ -> 0x2500) @ [ 0xD101; 0x6500 ])
     @ [ (292, B.wcfg 1 0x00 0x1000) ]
     @ prog 1 0 293 ([ 0xC620; 0xC620 ] @ List.init 9 (fun _ -> 0xC6A0) @ [ 0x6500 ])
     @ [ (320, B.ctrl 1 1); (323, B.wreg 1 4 1); (332, B.wreg 1 4 2); (340, B.wreg 1 4 3); (345, B.ctrl 1 2) ]
     @ cfg 1 346 (Pusb.pkt_cfg ~acc:0 ())
     @ [ (354, B.wcfg 1 0x10 0x0000); (355, B.wprog 1 0 0xD110); (356, B.wreg 1 3 0); (358, B.ctrl 1 1); (360, B.ctrl 2 1);
         (fl_b_h0, B.ctrl 0 1) ])

(* fl-c (R-1, FLAG-006): core0 NCO defaults for INIT (NCO_PER 10.0, H 7.0; 256-259), SHADOW (switch-MODE OP while
   HALTED, CHECK = 0 as rule 定3 allows; 260); 0 DELAY (TR = 0: timeout in its issue cycle, TOUT <- 1), 1 NOP (the
   slot), 2 WAIT ALWAYS,TR (met: TOUT <- 0, skip to n2 = 4), 3 NOP (skipped), 4 INIT vp0,HIGH,o = 1 (0xD30C), 5 PARK
   (261-266). START 270: refetch 271, DELAY 272, NOP 273, WAIT 274, INIT 275 (INIT_HOLD from 276); with o = 1 and
   TR = 0 the hold ends in its first cycle 276 (isa 8.11.3: a 1-cycle timeout), TOUT written at edge 277: the third
   TOUT writer, row 279. *)
let s_c =
  stim ~len:290
    ([ (256, B.wcfg 0 0x03 0x0000); (257, B.wcfg 0 0x02 0x0A00); (258, B.wcfg 0 0x05 0x0000); (259, B.wcfg 0 0x04 0x0700); (260, B.ctrl 0 6) ]
     @ prog 0 0 261 [ 0x6520; 0x2500; 0x4520; 0x2500; 0xD30C; 0x6500 ]
     @ [ (270, B.ctrl 0 1) ])

let new_expects : P.expect list =
  let b = ex "fl-b" and c = ex "fl-c" in
  let r c = P.First (c + 3) in
  [ b "FLAG-001" "-" P.Never; b "FLAG-002" "-" P.Never; b "FLAG-004" "UNDERRUN" (r 340); b "FLAG-004" "OVERRUN" (r 340);
    b "FLAG-005" "PKT_EOP" (r (fl_b_e1 + 1)); b "FLAG-005" "CRC_OK" (r (fl_b_e1 + 1)); b "FLAG-005" "BARE_EOP" (r (fl_b_e2 + 1));
    b "FLAG-005" "STUFF_ERR" (r (fl_b_e3 + 1));
    c "FLAG-006" "-" (r 276) ]

let expects : P.expect list =
  let a = ex "fl-a" in
  let f c = P.First (c + 3) in
  [ a "FLAG-001" "-" (f 293); a "FLAG-002" "-" (f 303); a "FLAG-003" "-" (P.Rows [ 374 ]);
    a "FLAG-004" "UNDERRUN" P.Never; a "FLAG-004" "OVERRUN" P.Never; a "FLAG-004" "ILL" (f 325)
    (* the three corrected after the review (R-8a, ruling 38): per bit a clear (1 before, 0 after) and an event that
       wins against the FLAG_CLR; fl-a has only the clear of 310 for UNDERRUN and OVERRUN; for ILL the event wins in 322
       and the FLAG_CLR of 325 clears *);
    a "FLAG-005" "CRC_OK" (f 346) (* corrected after the review (R-8b, ruling 38): the cases are the four packet flags;
                                     a clear (344) and a set that wins against CLR_PKT (346) *);
    a "FLAG-006" "-" P.Never (* corrected after the review (R-1, ruling 38): the INIT writer (o = 1 at hold end) is
                                required too; fl-a has no INIT *);
    a "FLAG-007" "-" (P.Rows [ 426; 688 ]) (* corrected after the review (R-4, ruling 38): no order between the two
                                               parts; the per-core RESET of 410 (CRC_OK 1) and the chip reset before
                                               index 420 (EVT 0x80) complete the bin in the first row after that chip
                                               reset, index 420 = row 426 *) ]
  @ new_expects

let plants : P.plant list =
  [ { P.plant = "flag001-clr-overrun-strobe"; target = "FLAG-001"; wrong = flag001 ~sbit:1 };
    { P.plant = "flag004-clear-only"; target = "FLAG-004"; wrong = flag004 ~clear_only:true };
    { P.plant = "flag005-clear-only"; target = "FLAG-005"; wrong = flag005 ~clear_only:true };
    { P.plant = "flag007-chip-reset-left-out"; target = "FLAG-007"; wrong = flag007 ~chip:false } ]

(* flag001 on strobe s1: core0's CTL CLR_OVERRUN (303) meets UNDERRUN = 0: never. The plants of FLAG-004 and FLAG-005
   were replaced after the review (their old forms, before-only and after-only, test parts the fixed predicates no
   longer have alone): flag004 clear-only takes core0's FLAG_CLR of 310, which clears UNDERRUN with no event-wins part
   in fl-a: row 313, where the right predicate never hits. flag005 clear-only takes the clear of CRC_OK in 344: row
   347, two rows before the right 349 (the set that wins in 346). flag007 without the chip reset: the RESET of core1 in
   410 (CRC_OK = 1): row 413, before the right 426. *)
let predict =
  [ pr "flag001-clr-overrun-strobe" "fl-a" "FLAG-001" "-" (Some 296) None;
    pr "flag004-clear-only" "fl-a" "FLAG-004" "UNDERRUN" None (Some 313);
    pr "flag005-clear-only" "fl-a" "FLAG-005" "CRC_OK" (Some 349) (Some 347);
    pr "flag007-chip-reset-left-out" "fl-a" "FLAG-007" "-" (Some 426) (Some 413) ]

let batch : P.batch = { P.batch = "b07-flag"; preds; stims = [ ("fl-a", s_a); ("fl-b", s_b); ("fl-c", s_c) ]; expects; plants }
