(* Batch b08-fifo: the 15 SIM bins of area FIFO (W4-N role 己, 2026-11-21; contract tools/coverage/pred/README.md
   P.3-P.5; FIFO-014 is VARIANT, not in this batch). FIFO state as held in the cycle: core<n>.TXF.COUNT and
   RXF.COUNT of the before export; a host push / pop is accepted iff the FIFO is not full / not empty at the start
   of the cycle (Pv.host_push, Pv.host_pop; isa 2.11, 3.7.2). Firmware pops: PULL (row 17, D[7] = 0), OUTB with
   AUTOPULL and OSR_CNT = 0 (autopull, isa 4.9 step 1); firmware pushes: PUSH (row 17, D[7] = 1), INB / INBC whose
   insert triggers with AUTOPUSH (isa 2.4). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv

let hit b = if b then P.one else []
let any f = List.exists f cores

let is_pull w = row_of w = Some 17 && not (bit w 7)
let is_push w = row_of w = Some 17 && bit w 7
let is_outb w = row_of w = Some 13
let is_inb w = row_of w = Some 15 || row_of w = Some 4
let cnt v i n = match cb v i n with Some k -> k | None -> -1
let tx v i = cnt v i "TXF.COUNT"
let rx v i = cnt v i "RXF.COUNT"

let trig v i =
  match cb v i "ISR_CNT", cfg v i 0 with
  | Some n, Some s -> let thr = match fld s 7 4 with 0 -> 16 | t -> t in n < 16 && n + 1 = thr
  | _ -> false

(* the word of core i in this execute row is a firmware pop / push attempt (it may stall or under- / overrun) *)
let pop_try v i = match word v i with Some w -> is_pull w || (is_outb w && autopull v i && cb v i "OSR_CNT" = Some 0) | None -> false
let push_try v i = match word v i with Some w -> is_push w || (is_inb w && autopush v i && trig v i) | None -> false
let fw_pop v i = retire v i && (not (reset_op v i)) && pop_try v i && tx v i > 0
let fw_push v i = retire v i && (not (reset_op v i)) && push_try v i && rx v i >= 0 && rx v i < depth v

(* FIFO-001 (U-F001 reading B, ruling 38): a host push accepted into an empty TX FIFO in h while the core's firmware
   pop attempt of h is refused (it stalls: no fall-through), then the pop served in h + 1 (a firmware pop retiring, not
   under a per-core RESET); hit in h + 1. [after] reads the count after the step (not a plant of the batch) *)
let fifo001 ~after () =
  let pend = Array.make 3 false in
  fun v ->
    if v.P.rst then (Array.fill pend 0 3 false; [])
    else begin
      let r = any (fun i -> pend.(i) && fw_pop v i) in
      List.iter
        (fun i ->
           pend.(i) <-
             host_push v i = Some true
             && (if after then ca v i "TXF.COUNT" else cb v i "TXF.COUNT") = Some 0
             && stall_x v i && pop_try v i)
        cores;
      hit r
    end

(* FIFO-002: per core, the TX FIFO full (before or after) and later drained to empty (count 1 -> 0) *)
let fifo002 () =
  let full = Array.make 3 false in
  fun v ->
    if v.P.rst then (Array.fill full 0 3 false; [])
    else
      hit
        (List.fold_left
           (fun acc i ->
              if reset_op v i then (full.(i) <- false; acc)
              else begin
                if tx v i = depth v || ca v i "TXF.COUNT" = Some (depth v) then full.(i) <- true;
                if full.(i) && tx v i > 0 && ca v i "TXF.COUNT" = Some 0 then (full.(i) <- false; true) else acc
              end)
           false cores)

(* FIFO-003: per core, the RX FIFO made full by a firmware PUSH, then drained to empty by a host pop *)
let fifo003 () =
  let full = Array.make 3 false in
  fun v ->
    if v.P.rst then (Array.fill full 0 3 false; [])
    else
      hit
        (List.fold_left
           (fun acc i ->
              if reset_op v i then (full.(i) <- false; acc)
              else begin
                let r = full.(i) && host_pop v i = Some true && rx v i = 1 && ca v i "RXF.COUNT" = Some 0 in
                if r then full.(i) <- false;
                (match word v i with
                 | Some w when retire v i && is_push w && rx v i = depth v - 1 && ca v i "RXF.COUNT" = Some (depth v) -> full.(i) <- true
                 | _ -> ());
                acc || r
              end)
           false cores)

(* FIFO-007..010: a stalled firmware FIFO access unblocked by a host OP in h retires in h+1. [same_row] (plant): the
   unblocking row h itself *)
let unblock ~same_row ~blocked ~host () =
  let pend = Array.make 3 false in
  fun v ->
    let r =
      List.fold_left
        (fun acc i ->
           let now = stall v i && blocked v i && host v i in
           let r =
             if same_row then now
             else pend.(i) && retire v i && (not (issue v i)) && blocked v i
           in
           pend.(i) <- now;
           acc || r)
        false cores
    in
    hit r

let word_is p v i = match word v i with Some w -> p w | None -> false
let b_pull = word_is is_pull
let b_push = word_is (fun w -> is_push w && bit w 4)
let b_outb v i = word_is is_outb v i && autopull v i && cb v i "OSR_CNT" = Some 0
let b_inb v i = word_is is_inb v i && autopush v i
let h_push v i = host_push v i = Some true
let h_pop v i = host_pop v i = Some true

(* FIFO-011: per core, a PULL that pops (show-ahead head) and an autopull that pops; the hit is the row that
   completes the pair *)
let fifo011 () =
  let seen = Array.make 3 (false, false) in
  fun v ->
    if v.P.rst then (Array.fill seen 0 3 (false, false); [])
    else
      hit
        (List.fold_left
           (fun acc i ->
              if reset_op v i then (seen.(i) <- (false, false); acc)
              else if fw_pop v i then begin
                let p, a = seen.(i) in
                let s = if b_pull v i then (true, a) else (p, true) in
                seen.(i) <- s;
                acc || (s = (true, true) && (p, a) <> s)
              end
              else acc)
           false cores)

(* FIFO-012: a per-core RESET of a core whose TX and RX FIFOs both hold words while another core's FIFO holds a
   word; [after] (plant) reads the counts after the step *)
let fifo012 ~after () v =
  let c i n = match (if after then ca v i n else cb v i n) with Some k -> k | None -> 0 in
  hit
    (any (fun i ->
         reset_op v i && c i "TXF.COUNT" > 0 && c i "RXF.COUNT" > 0
         && List.exists (fun j -> j <> i && (c j "TXF.COUNT" > 0 || c j "RXF.COUNT" > 0)) cores))

(* FIFO-013: an engine push into the full RX FIFO, NOSTALL = 0: OVERRUN rises (0 before, 1 after) in packet mode
   (BE_PINS.PKT_MODE) with the RX FIFO full, while the core retires an instruction in that row (U-F013 reading B,
   ruling 38: the core does not stall; not under a per-core RESET) that is no firmware push attempt, no MOV / CTL (the
   ISR conflicts of isa 2.4), and core0 is not in SHADOW (LEARN conflicts) *)
let fifo013 () v =
  hit
    (any (fun i ->
         live v && (not (nostall v i)) && cfg_bit v i 0x13 5 && rx v i = depth v && cb v i "OVERRUN" = Some 0
         && ca v i "OVERRUN" = Some 1 && retire_x v i && (not (exec v i && push_try v i))
         && (match word v i with Some w -> not (List.mem (row_of w) [ Some 26; Some 27; Some 30 ]) | None -> true)
         && not (i = 0 && cb v i "MODE" = Some 1)))

(* FIFO-015: the TX FIFO full at the start of the cycle, the host push rejected, and a firmware pop retires.
   [after] (plant) reads the count after the step *)
let fifo015 ~after () v =
  hit
    (any (fun i ->
         host_push v i = Some false
         && (if after then ca v i "TXF.COUNT" = Some (depth v) else tx v i = depth v)
         && retire v i && (not (reset_op v i)) && pop_try v i))

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  [ s "FIFO-001" (fifo001 ~after:false);
    s "FIFO-002" fifo002;
    s "FIFO-003" fifo003;
    s "FIFO-004" (fun () v -> hit (any (fun i -> rx v i = depth v && h_pop v i && exec v i && push_try v i)));
    s "FIFO-005" (fun () v -> hit (any (fun i -> tx v i = 0 && h_push v i && exec v i && pop_try v i)));
    s "FIFO-006"
      (fun () v ->
         hit
           (any (fun i ->
                (tx v i > 0 && tx v i < depth v && h_push v i && fw_pop v i)
                || (rx v i > 0 && rx v i < depth v && h_pop v i && fw_push v i))));
    s "FIFO-007" (unblock ~same_row:false ~blocked:(fun v i -> b_pull v i) ~host:h_push);
    s "FIFO-008" (unblock ~same_row:false ~blocked:(fun v i -> b_push v i) ~host:h_pop);
    s "FIFO-009" (unblock ~same_row:false ~blocked:b_outb ~host:h_push);
    s "FIFO-010" (unblock ~same_row:false ~blocked:b_inb ~host:h_pop);
    s "FIFO-011" fifo011;
    s "FIFO-012" (fifo012 ~after:false);
    s "FIFO-013" fifo013;
    s "FIFO-015" (fifo015 ~after:false);
    s "FIFO-016" (fun () v -> hit (any (fun i -> host_pop v i = Some false && rx v i = 0 && fw_push v i))) ]

(* fi-a (Pv.row c = c + 3).
   core0, AUTOPULL (269): 0 PULL X, 1 OUTB vp0, 2 WAIT EV0, 3-11 PULL X, 12 PARK (256-268); START 290: refetch 291,
   PULL stalls from 292 (TX empty); host push 295 into the empty FIFO: PULL retires 296 (pops it); OUTB 297 stalls
   (OSR_CNT 0, TX empty); host push 300: OUTB retires 301 (autopull pop); WAIT EV0 from 302; host pushes 303-310 fill
   the TX FIFO (8 from 311); WEVT EV0 311: WAIT retires 312; PULL 313 with the host push of 313 on the full FIFO
   (rejected); PULL 314; PULL 315 with the accepted host push of 315 (6 words); PULLs 316-321 drain it to 0 (after
   321); PARK.
   core1, AUTOPUSH, ISR_THR 1 (281): 0-7 PUSH X, 8 PUSH X with side-set (0xC6B1), 9 INB vp0, 10 PARK (270-280); START
   330: refetch 331, PUSH 332 with the host pop of 332 on the empty RX FIFO (rejected); PUSHes 333-339 fill it (8
   from 340); the side-set PUSH stalls from 340; host pop 343: it retires 344 (8 again from 345); INB stalls from 345
   (autopush, full); host pop 348: retires 349; PARK.
   core2, 0 PUSH X, 1 PARK (282-283); START 355: PUSH 357 (RX 1); host push 360 (TX 1); 362 RESET core2 (core1's RX
   FIFO holds 8). Host pops of core1 370-377 drain its RX FIFO (0 after 377). *)
let s_a =
  stim ~len:385
    (prog 0 0 256 ([ 0xC620; 0xC400; 0x5800 ] @ List.init 9 (fun _ -> 0xC620) @ [ 0x6500 ])
     @ [ (269, B.wcfg 0 0x00 0x0400) ]
     @ prog 1 0 270 (List.init 8 (fun _ -> 0xC6A0) @ [ 0xC6B1; 0xC500; 0x6500 ])
     @ [ (281, B.wcfg 1 0x00 0x0810) ]
     @ prog 2 0 282 [ 0xC6A0; 0x6500 ]
     @ [ (290, B.ctrl 0 1); (295, B.push 0 0x1111); (300, B.push 0 0x2222) ]
     @ List.init 8 (fun k -> (303 + k, B.push 0 (0x3000 + k)))
     @ [ (311, B.wevt ~set:0x01 ~clr:0); (313, B.push 0 0x4444); (315, B.push 0 0x5555); (330, B.ctrl 1 1); (332, B.pop 1);
         (343, B.pop 1); (348, B.pop 1); (355, B.ctrl 2 1); (360, B.push 2 0x6666); (362, B.ctrl 2 4) ]
     @ List.init 8 (fun k -> (370 + k, B.pop 1)))

(* ---- stimuli added after the independent review (docs/plans/w4-n-pred1-review/review.md, ruling 38) ----
   fi-b, fi-c (U-F013 reading B: the core retires an instruction in the cycle of the dropped engine push): core0 with
   the receive configuration of model/test/t_engine.ml pkt_cfg (RX_ACCEPT, AUTOPUSH with ISR_THR 16, NOSTALL = 0;
   256-263) receives a DATA0 packet with payload 0 1 2 3 from t0 = 340 (Pusb; START in 300). Its 0-5 PUSH X fill six
   RX entries (302-307); the payload's two 16-bit pushes fill the FIFO; the status push of the close (cycle e, the first
   cycle of the final J, isa 6.13.5) finds it full: dropped, OVERRUN 0 -> 1 in e. fi-b: 6 PARK, the core stalls in e.
   fi-c: 6 NOP with WRAP 0x0606 (264): a NOP retires in every cycle from 308, e included. *)
let fi_t0 = 340
let fi_st = Pusb.packet_states (Pusb.data 0xC3 [ 0; 1; 2; 3 ])
let fi_e = Pusb.close_cycle ~t0:fi_t0 ~p:Pusb.p_usb fi_st

let fi_stim last =
  let line = Pusb.v_of_states ~t0:fi_t0 ~p:Pusb.p_usb fi_st in
  stim ~len:(fi_e + 40) ~vs:(fun c -> if c < 2 then 0 else line c)
    (List.mapi (fun k (a, d) -> (256 + k, B.wcfg 0 a d)) (Pusb.pkt_cfg ())
     @ [ (264, B.wcfg 0 0x10 0x0606) ]
     @ prog 0 0 265 (List.init 6 (fun _ -> 0xC6A0) @ [ last ])
     @ [ (300, B.ctrl 0 1) ])

let s_b = fi_stim 0x6500
let s_c = fi_stim 0x2500

let new_expects : P.expect list = [ ex "fi-b" "FIFO-013" "-" P.Never; ex "fi-c" "FIFO-013" "-" (P.First (fi_e + 3)) ]

let expects : P.expect list =
  let a = ex "fi-a" in
  let f c = P.First (c + 3) in
  [ a "FIFO-001" "-" (f 296) (* corrected after the review (U-F001 reading B, ruling 38): the pop attempt refused in the
                                push cycle 295 and served in 296 *); a "FIFO-002" "-" (P.Rows [ 324 ]); a "FIFO-003" "-" (P.Rows [ 380 ]); a "FIFO-004" "-" (f 343);
    a "FIFO-005" "-" (f 295); a "FIFO-006" "-" (P.Rows [ 318 ]); a "FIFO-007" "-" (P.Rows [ 299 ]); a "FIFO-008" "-" (P.Rows [ 347 ]);
    a "FIFO-009" "-" (P.Rows [ 304 ]); a "FIFO-010" "-" (P.Rows [ 352 ]); a "FIFO-011" "-" (P.Rows [ 304 ]);
    a "FIFO-012" "-" (P.Rows [ 365 ]); a "FIFO-013" "-" P.Never; a "FIFO-015" "-" (P.Rows [ 316 ]);
    a "FIFO-016" "-" (P.Rows [ 335 ]) ]
  @ new_expects

let plants : P.plant list =
  [ { P.plant = "fifo007-unblock-row"; target = "FIFO-007"; wrong = unblock ~same_row:true ~blocked:(fun v i -> b_pull v i) ~host:h_push };
    { P.plant = "fifo012-counts-after"; target = "FIFO-012"; wrong = fifo012 ~after:true };
    { P.plant = "fifo015-full-after"; target = "FIFO-015"; wrong = fifo015 ~after:true } ]

(* fifo007 in the unblocking row: the host push of 295, row 298. fifo012 after the step: the RESET empties both
   FIFOs: never. fifo015 after the step: the pop of 313 leaves 7 words: never. *)
let predict =
  [ pr "fifo007-unblock-row" "fi-a" "FIFO-007" "-" (Some 299) (Some 298);
    pr "fifo012-counts-after" "fi-a" "FIFO-012" "-" (Some 365) None;
    pr "fifo015-full-after" "fi-a" "FIFO-015" "-" (Some 316) None ]

let batch : P.batch = { P.batch = "b08-fifo"; preds; stims = [ ("fi-a", s_a); ("fi-b", s_b); ("fi-c", s_c) ]; expects; plants }
