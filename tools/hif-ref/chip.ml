(* Contract P: cycle-level reference model of host_if (isa.md Appendix A; brief 06 §2.3).
   Readings: docs/plans/2026-11-19-w4-readings.md at 95019e5, section D and RD-72/73; own choices in
   docs/plans/w4-i/questions.txt. See README.md for the conventions. *)

open Types

type event =
  | Frame_start of { frame : int; status_byte : int; busy : bool }
  | Byte_done of { frame : int; pos : int; mosi : int; miso_next : int }
  | Action of { frame : int; pos : int; action : action }
  | Refused of { frame : int; pos : int; cmd : int; err_bit : int option; at_ap : bool }
  | Illegal of { frame : int; pos : int }
  | Frame_end of { frame : int; bits : int }
  | Dropped of { frame : int; pos : int; action : action }

(* Frame state: the closed list of A.3.1 (H1 clears it). *)
type frame = {
  mutable active : bool;
  mutable index : int;              (* annotation only: frame number since reset *)
  mutable nbits : int;              (* bit counter (byte counter = nbits / 8) *)
  mutable sh_in : int;              (* MOSI shift register *)
  mutable miso_byte : int;          (* MISO shift register (byte being shifted out) *)
  mutable s : int;                  (* captured status byte *)
  mutable busy : bool;              (* BUSY sampled at the CS_n fall *)
  mutable cmd : Proto.cmd option;   (* command register and decode *)
  hdr : int array;                  (* command and header argument registers *)
  mutable ignore : bool;            (* IGNORE flag *)
  mutable refused : bool;           (* refusal flag *)
  mutable ref_bit : int option;     (* HIF_ERR bit of the refusal *)
  mutable rx_avail : int;           (* XFER count snapshot *)
  mutable tx_free : int;
  mutable eff_rx : int;             (* effective counts *)
  mutable eff_tx : int;
  mutable wh : int;                 (* word assembly: high byte *)
  mutable hold : int;               (* READ/RDBOOT/XFER holding register *)
}

type pop = { timer : int; core : int; pframe : int; ppos : int }

type t = {
  build : build;
  (* pin-only registers: 2-stage synchronizers and edge-detect previous values *)
  mutable s1_sck : bool; mutable s2_sck : bool; mutable prev_sck : bool;
  mutable s1_cs : bool; mutable s2_cs : bool; mutable prev_cs : bool;
  mutable s1_mosi : bool; mutable s2_mosi : bool; mutable prev_mosi : bool;
  (* O7 self-test registers (§9.14 (C)) *)
  mutable idx : int; mutable prev_st : bool; mutable o7_out : bool;
  (* frame state *)
  fr : frame;
  mutable spi_out : bool;           (* MISO register of the frame (MSB of the MISO shift register) *)
  (* outside the frame state *)
  mutable pops : pop list;          (* XFER pop commit *)
  mutable hif_err : int;
  mutable crc : int;
  mutable cfg0 : int;
  mutable cfg1 : int;
  (* annotation *)
  mutable nframes : int;
  mutable evs : event list;
  mutable op_out : op option;
  mutable local_out : local option;
}

let idle_frame fr =
  fr.active <- false; fr.nbits <- 0; fr.sh_in <- 0; fr.miso_byte <- 0; fr.s <- 0; fr.busy <- false;
  fr.cmd <- None; Array.fill fr.hdr 0 5 0; fr.ignore <- false; fr.refused <- false; fr.ref_bit <- None;
  fr.rx_avail <- 0; fr.tx_free <- 0; fr.eff_rx <- 0; fr.eff_tx <- 0; fr.wh <- 0; fr.hold <- 0

let reset t =
  (* §2.17 / A.3.1: CS_n synchronizer and previous value reset to 1, SCK and MOSI to 0 *)
  t.s1_sck <- false; t.s2_sck <- false; t.prev_sck <- false;
  t.s1_cs <- true; t.s2_cs <- true; t.prev_cs <- true;
  t.s1_mosi <- false; t.s2_mosi <- false; t.prev_mosi <- false;
  t.idx <- 0; t.prev_st <- false; t.o7_out <- false;
  idle_frame t.fr; t.fr.index <- 0; t.spi_out <- false;
  t.pops <- []; t.hif_err <- 0; t.crc <- crc_reset; t.cfg0 <- rec_cfg0_reset; t.cfg1 <- rec_cfg1_reset;
  t.nframes <- 0

let create build =
  let fr = {
    active = false; index = 0; nbits = 0; sh_in = 0; miso_byte = 0; s = 0; busy = false; cmd = None;
    hdr = Array.make 5 0; ignore = false; refused = false; ref_bit = None; rx_avail = 0; tx_free = 0;
    eff_rx = 0; eff_tx = 0; wh = 0; hold = 0 } in
  let t = {
    build; s1_sck = false; s2_sck = false; prev_sck = false; s1_cs = true; s2_cs = true; prev_cs = true;
    s1_mosi = false; s2_mosi = false; prev_mosi = false; idx = 0; prev_st = false; o7_out = false; fr;
    spi_out = false; pops = []; hif_err = 0; crc = crc_reset; cfg0 = rec_cfg0_reset;
    cfg1 = rec_cfg1_reset; nframes = 0; evs = []; op_out = None; local_out = None } in
  reset t; t

let events t = List.rev t.evs
let frames t = t.nframes
let ev t e = t.evs <- e :: t.evs

(* At most one host action per cycle (A.3.3). Under A.2.2-conforming pins two never coincide; if
   they do (non-conforming pins), the first one stays and the other is reported as Dropped. *)
let act t ~frame ~pos a =
  let free = t.op_out = None && t.local_out = None in
  if not free then ev t (Dropped { frame; pos; action = a })
  else begin
    (match a with Op o -> t.op_out <- Some o | Local l -> t.local_out <- Some l);
    ev t (Action { frame; pos; action = a })
  end

let status_byte t (st : status) =
  0x80
  lor (if st.busy then 0x40 else 0)
  lor (if st.attn then 0x20 else 0)
  lor (if t.hif_err <> 0 || st.op_rej || Array.exists Fun.id st.ill then 0x10 else 0)
  lor (if st.rec_state >= 2 then 0x08 else 0)
  lor (if st.rx_cnt.(2) > 0 then 0x04 else 0)
  lor (if st.rx_cnt.(1) > 0 then 0x02 else 0)
  lor (if st.rx_cnt.(0) > 0 then 0x01 else 0)

let param b =
  (b.fifo_depth land 0xF) lor ((b.pcw land 0xF) lsl 4) lor ((b.shd_present land 7) lsl 8)
  lor ((if b.init_rtl then 1 else 0) lsl 11) lor ((if b.follow_rtl then 1 else 0) lsl 12) lor (1 lsl 13)

let param2 b = (b.rec_depth_log2 land 0xF) lor (2 lsl 4)

(* Read map (A.9) as seen in the current cycle. *)
let read_reg t (st : status) ra =
  let hi = ra lsr 4 and lo = ra land 0xF in
  if hi <= 2 && lo <= 0x0A then st.rmap ra land 0xFFFF
  else
    match ra with
    | 0x30 | 0x31 | 0x32 | 0x33 | 0x34 | 0x35 | 0x36 -> st.rmap ra land 0xFFFF
    | 0x38 -> (t.build.design_id lsr 16) land 0xFFFF
    | 0x39 -> t.build.design_id land 0xFFFF
    | 0x3A -> param t.build
    | 0x3B -> param2 t.build
    | 0x40 -> t.hif_err
    | 0x41 -> t.crc
    | 0x42 ->
      (st.rec_state land 3) lor (if st.rec_ovf then 4 else 0) lor (if st.chain_empty then 8 else 0)
    | 0x43 -> st.rec_wcnt land 0xFFFF
    | 0x44 -> t.cfg0
    | 0x45 -> t.cfg1
    | _ -> 0

let recording (st : status) = st.rec_state = 0 || st.rec_state = 1

(* Byte 0 completed: decode, refusal (A.3.3: conditions in this cycle, BUSY from the CS_n fall),
   XFER count snapshot (A.6.8). *)
let byte0 t (st : status) c =
  let fr = t.fr in
  fr.hdr.(0) <- c;
  match Proto.decode c with
  | None -> fr.ignore <- true; ev t (Illegal { frame = fr.index; pos = 0 })
  | Some cmd ->
    fr.cmd <- Some cmd;
    let refuse bit = fr.refused <- true; fr.ref_bit <- bit in
    (match cmd with
     | Proto.Wprog n ->
       if fr.busy then refuse (Some e_busy_ref) else if not st.halted.(n) then refuse (Some e_prog_ref)
     | Wcfg _ | Ctrl _ | Wevt | Wreg _ | Xfer _ -> if fr.busy then refuse (Some e_busy_ref)
     | Arm ->
       if fr.busy then refuse (Some e_busy_ref)
       else if Array.exists Fun.id st.ran || st.rec_state < 2 || not st.chain_empty then
         refuse (Some e_arm_ref)
     | Mark -> if not (recording st) then refuse (Some e_mark_ref)
     | Recclose -> if not (recording st) then refuse (Some e_boot_ref)
     | Rdboot -> if st.rec_state <> 3 || not st.chain_empty then refuse None   (* A.6.14 as amended by S82 *)
     | Nop | Read | Hifclr | Reccfg -> ());
    match cmd with
    | Xfer { tt; rr } when not fr.refused ->
      fr.rx_avail <- (if rr = 3 then 0 else st.rx_cnt.(rr));
      fr.tx_free <- (if tt = 3 then 0 else t.build.fifo_depth - st.tx_cnt.(tt))
    | _ -> ()

(* Header completed (legal): refusal bits, header action points. *)
let header_done t (st : status) cmd pos =
  let fr = t.fr in
  let frame = fr.index and h = fr.hdr in
  if fr.refused then begin
    (match fr.ref_bit with Some b -> t.hif_err <- t.hif_err lor (1 lsl b) | None -> ());
    ev t (Refused { frame; pos; cmd = h.(0); err_bit = fr.ref_bit; at_ap = false })
  end
  else
    match cmd with
    | Proto.Arm -> act t ~frame ~pos (Local Arm)
    | Recclose -> act t ~frame ~pos (Local Recclose)
    | Hifclr ->
      let m = h.(1) in
      t.hif_err <- t.hif_err land lnot (m land 0x1F);
      if m land 0x80 <> 0 then t.crc <- crc_reset;
      act t ~frame ~pos (Local (Hifclr m))
    | Reccfg ->
      let r0 = (h.(1) lsl 8) lor h.(2) and r1 = (h.(3) lsl 8) lor h.(4) in
      t.cfg0 <- r0; t.cfg1 <- r1;
      act t ~frame ~pos (Local (Reccfg (r0, r1)))
    | Mark ->
      (* A.6.12: refused if the recorder is not recording at the action point *)
      if recording st then act t ~frame ~pos (Local (Mark ((h.(1) lsl 8) lor h.(2))))
      else begin
        t.hif_err <- t.hif_err lor (1 lsl e_mark_ref);
        ev t (Refused { frame; pos; cmd = h.(0); err_bit = Some e_mark_ref; at_ap = true })
      end
    | Ctrl u -> act t ~frame ~pos (Op { typ = t_ctrl; addr = (u lsl 8) lor h.(1); data = 0 })
    | Wevt -> act t ~frame ~pos (Op { typ = t_wevt; addr = 0; data = (h.(2) lsl 8) lor h.(1) })
    | Wreg u ->
      act t ~frame ~pos (Op { typ = t_wreg; addr = (u lsl 8) lor h.(1); data = (h.(2) lsl 8) lor h.(3) })
    | Xfer _ ->
      fr.eff_rx <- min (h.(1) lsr 4) fr.rx_avail;
      fr.eff_tx <- min (h.(1) land 0xF) fr.tx_free
    | Nop | Read | Rdboot | Wprog _ | Wcfg _ -> ()

(* Data byte at position pos >= header length (accepted, legal frames only). *)
let data_byte t cmd pos v =
  let fr = t.fr in
  let frame = fr.index in
  let q = pos - Proto.header_len cmd in
  match cmd with
  | Proto.Wprog _ | Wcfg _ | Xfer _ ->
    if q land 1 = 0 then fr.wh <- v
    else begin
      let j = q / 2 and w = (fr.wh lsl 8) lor v in
      match cmd with
      | Wprog n ->
        let pc = (fr.hdr.(1) + j) mod prog_depth t.build in
        t.crc <- Crc.program_word t.crc ~core:n ~pc ~word:w;
        act t ~frame ~pos (Op { typ = t_wprog; addr = (n lsl 8) lor pc; data = w })
      | Wcfg u -> act t ~frame ~pos (Op { typ = t_wcfg; addr = (u lsl 8) lor ((fr.hdr.(1) + j) land 63); data = w })
      | Xfer { tt; _ } ->
        if j < fr.eff_tx then act t ~frame ~pos (Op { typ = t_push; addr = tt lsl 8; data = w })
      | _ -> ()
    end
  | _ -> ()

(* MISO byte pos+1, launched in this cycle (dependency rule A.3.2). *)
let miso_next t (st : status) cmd pos =
  let fr = t.fr in
  if fr.ignore then 0xFF
  else if fr.refused then 0x00
  else
    let word_phase first =
      (* bytes first+2j (high) and first+2j+1 (low) carry word j; returns Some j at a launch *)
      let q = pos + 1 - first in
      if q < 0 then None else if q land 1 = 0 then Some (q / 2) else (Some (-1))
    in
    match cmd with
    | Proto.Xfer { rr; _ } ->
      if pos = 0 then ((fr.rx_avail land 0xF) lsl 4) lor (fr.tx_free land 0xF)
      else begin
        match word_phase 2 with
        | Some j when j >= 0 ->
          if j < fr.eff_rx then begin
            fr.hold <- st.rx_head.(rr) land 0xFFFF;
            t.pops <- t.pops @ [ { timer = 4; core = rr; pframe = fr.index; ppos = pos } ]
          end
          else fr.hold <- 0;
          (fr.hold lsr 8) land 0xFF
        | _ -> fr.hold land 0xFF
      end
    | _ when pos = 0 -> lnot fr.hdr.(0) land 0xFF
    | Read ->
      (match word_phase 3 with
       | Some j when j >= 0 -> fr.hold <- read_reg t st ((fr.hdr.(1) + j) land 0xFF); (fr.hold lsr 8) land 0xFF
       | Some _ -> fr.hold land 0xFF
       | None -> 0x5A)
    | Rdboot ->
      (match word_phase 4 with
       | Some j when j >= 0 ->
         let a = (fr.hdr.(1) lsl 8) lor fr.hdr.(2) + j in
         fr.hold <- (if a < st.rec_wcnt then st.rec_mem a land 0xFFFF else 0);
         (fr.hold lsr 8) land 0xFF
       | Some _ -> fr.hold land 0xFF
       | None -> 0x5A)
    | _ -> 0x5A

(* One MOSI byte completed at position pos with value v; returns MISO byte pos+1. *)
let on_byte t st pos v =
  let fr = t.fr in
  if pos = 0 then byte0 t st v
  else if not fr.ignore then begin
    match fr.cmd with
    | None -> ()
    | Some cmd ->
      let hl = Proto.header_len cmd in
      if pos < hl then begin
        fr.hdr.(pos) <- v;
        if not (Proto.arg_legal ~prog_depth:(prog_depth t.build) cmd fr.hdr pos) then begin
          fr.ignore <- true; ev t (Illegal { frame = fr.index; pos })
        end
      end
      else if not fr.refused then data_byte t cmd pos v
  end;
  (* header completion (for 1-byte headers at byte 0) *)
  (match fr.cmd with
   | Some cmd when (not fr.ignore) && pos = Proto.header_len cmd - 1 -> header_done t st cmd pos
   | _ -> ());
  match fr.cmd with
  | None -> 0xFF
  | Some cmd -> miso_next t st cmd pos

let step t (inp : inputs) =
  t.evs <- []; t.op_out <- None; t.local_out <- None;
  if inp.rst_sync then begin
    (* asynchronous reset plus synchronous clear: registers hold reset values during the cycle and
       after the edge ending it (questions Q1) *)
    reset t;
    { op = None; local = None; miso = false; hif_err = t.hif_err; hif_crc = t.crc;
      rec_cfg0 = t.cfg0; rec_cfg1 = t.cfg1 }
  end
  else begin
    let st = inp.status in
    let v_sck = t.s2_sck and v_cs = t.s2_cs and v_mosi = t.s2_mosi in
    let out_miso = t.spi_out || t.o7_out in
    let out_err = t.hif_err and out_crc = t.crc and out_cfg0 = t.cfg0 and out_cfg1 = t.cfg1 in
    (* committed XFER pops (outside the frame state) *)
    let due, waiting = List.partition (fun p -> p.timer = 1) t.pops in
    t.pops <- List.map (fun p -> { p with timer = p.timer - 1 }) waiting;
    List.iter
      (fun p -> act t ~frame:p.pframe ~pos:p.ppos (Op { typ = t_pop; addr = p.core lsl 8; data = 0 }))
      due;
    (* O7 (§9.14 (C)): ST(c) = CS_n_s(c) and SCK_s(c) *)
    let st_now = v_cs && v_sck in
    let idx' =
      if st_now && not t.prev_st then 0
      else if st_now && v_mosi && not t.prev_mosi then (t.idx + 1) land 31
      else t.idx
    in
    let o7' = st_now && (t.build.design_id lsr (31 - t.idx)) land 1 = 1 in
    (* frame logic *)
    let fr = t.fr in
    if v_cs then begin
      (* H1 *)
      if fr.active then ev t (Frame_end { frame = fr.index; bits = fr.nbits });
      let index = fr.index in
      idle_frame fr; fr.index <- index;
      t.spi_out <- false
    end
    else if t.prev_cs then begin
      (* detected falling edge of CS_n: frame start, status byte, first MISO bit *)
      idle_frame fr;
      fr.active <- true;
      fr.index <- t.nframes;
      t.nframes <- t.nframes + 1;
      fr.busy <- st.busy;
      fr.s <- status_byte t st;
      fr.miso_byte <- fr.s;
      t.spi_out <- fr.s land 0x80 <> 0;
      ev t (Frame_start { frame = fr.index; status_byte = fr.s; busy = fr.busy })
    end
    else if fr.active && v_sck && not t.prev_sck then begin
      (* detected rising SCK edge: sample MOSI, launch the next MISO bit *)
      fr.sh_in <- ((fr.sh_in lsl 1) lor (if v_mosi then 1 else 0)) land 0xFF;
      fr.nbits <- fr.nbits + 1;
      if fr.nbits land 7 = 0 then begin
        let pos = (fr.nbits / 8) - 1 and v = fr.sh_in in
        let m = on_byte t st pos v in
        ev t (Byte_done { frame = fr.index; pos; mosi = v; miso_next = m });
        fr.miso_byte <- m;
        t.spi_out <- m land 0x80 <> 0
      end
      else t.spi_out <- (fr.miso_byte lsr (7 - (fr.nbits land 7))) land 1 = 1
    end;
    (* pin-only registers and O7 registers *)
    t.idx <- idx'; t.prev_st <- st_now; t.o7_out <- o7';
    t.prev_sck <- v_sck; t.prev_cs <- v_cs; t.prev_mosi <- v_mosi;
    t.s2_sck <- t.s1_sck; t.s2_cs <- t.s1_cs; t.s2_mosi <- t.s1_mosi;
    t.s1_sck <- inp.pad_sck; t.s1_cs <- inp.pad_cs_n; t.s1_mosi <- inp.pad_mosi;
    { op = t.op_out; local = t.local_out; miso = out_miso; hif_err = out_err; hif_crc = out_crc;
      rec_cfg0 = out_cfg0; rec_cfg1 = out_cfg1 }
  end

let string_of_event = function
  | Frame_start { frame; status_byte; busy } ->
    Printf.sprintf "frame_start f=%d S=0x%02x busy=%b" frame status_byte busy
  | Byte_done { frame; pos; mosi; miso_next } ->
    Printf.sprintf "byte f=%d pos=%d mosi=0x%02x miso_next=0x%02x" frame pos mosi miso_next
  | Action { frame; pos; action } ->
    Printf.sprintf "action f=%d pos=%d %s" frame pos (string_of_action action)
  | Refused { frame; pos; cmd; err_bit; at_ap } ->
    Printf.sprintf "refused f=%d pos=%d C=0x%02x bit=%s at_ap=%b" frame pos cmd
      (match err_bit with None -> "-" | Some b -> string_of_int b) at_ap
  | Illegal { frame; pos } -> Printf.sprintf "illegal f=%d pos=%d" frame pos
  | Frame_end { frame; bits } -> Printf.sprintf "frame_end f=%d bits=%d" frame bits
  | Dropped { frame; pos; action } ->
    Printf.sprintf "DROPPED f=%d pos=%d %s" frame pos (string_of_action action)
