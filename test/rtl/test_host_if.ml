(* W4-H: V1 Cyclesim tests of host_if (hw/rtl/host_if.ml), the recorder stub and the W4-H top level (hw/README.md
   section 17.12), written from the contract of section 17 and docs/specs/isa.md at tag s13-w4a Appendix A (A.2.2,
   A.3, A.4, A.5, A.6.1-A.6.14, A.7, A.8, A.9, A.10), §9.3, §9.14; tape.md §9.3, §9.5; rd RD-50 … RD-69.

   Expected values come from [ref_*] functions and the per-cycle reference [Ref] written here from that text (Contract
   P of docs/plans/2026-11-19-w4-understand-spec/06s-appA-host-if.md §2.3), or are literal values; no expected value is
   computed by an RTL module. The pads are driven like an A.2.2 host (D_spi ≥ 8, t_CSS ≥ 8, t_CSH ≥ 4, t_CSW ≥ 8,
   MOSI changed when SCK falls, SCK low whenever CS_n changes). Every loop runs a fixed number of cycles or frames.

   usage: test_host_if.exe GROUP [good|VARIANT]
     GROUP   = cmds xfer regs frame o7 random rdbce (Host_if.circuit), chip3 chiprdb (Chip.circuit Chip.Config.sim)
     VARIANT = a planted defect of Host_if.Variant.planted (must FAIL); chip3 and chiprdb take none
   rdbce and chiprdb: W7-R2, RDBOOT accepted only with REC_STAT.STATE = 3 and CHAIN_EMPTY = 1 (hw/README.md section 25) *)

open Hardcaml
module R = Protoemu_rtl
module Params = R.Params
module Chip = R.Chip
module Host_if = R.Host_if

let mask w = if w >= 62 then -1 else (1 lsl w) - 1
let bit v k = (v lsr k) land 1 = 1
let b2i b = if b then 1 else 0
let p0 = Params.w4_w5
let prog_depth = Params.prog_depth
let test_id = 0xA5C31E69

(* ------------------------------------------------------------------------------------------------ *)
(* simulation helpers (as in test_boundary_g2.ml)                                                    *)

type sim =
  { sim : Cyclesim.t_port_list
  ; ins : (string, Bits.t ref) Hashtbl.t
  ; outs : (string * Bits.t ref) list
  ; tag : string
  }

let make ~tag ~inputs circuit =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circuit in
  let ins = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim)) in
  let miss = List.filter (fun n -> not (Hashtbl.mem ins n)) inputs in
  Check.check (miss = []) "%s: inputs missing from the circuit: %s" tag (String.concat " " miss);
  { sim; ins; outs = Cyclesim.out_ports ~clock_edge:Before sim; tag }
;;

let set_bits s name b =
  match Hashtbl.find_opt s.ins name with
  | Some r -> r := b
  | None -> ()
;;

let set s name w v = set_bits s name (Bits.of_int ~width:w (v land mask w))

let out_ref s name =
  match List.assoc_opt name s.outs with
  | Some r -> r
  | None ->
    Check.check false "%s: no output %s" s.tag name;
    ref (Bits.of_int ~width:1 0)
;;

let get s name = Bits.to_int !(out_ref s name)

let before s =
  Cyclesim.cycle_check s.sim;
  Cyclesim.cycle_before_clock_edge s.sim
;;

let edge s =
  Cyclesim.cycle_at_clock_edge s.sim;
  Cyclesim.cycle_after_clock_edge s.sim
;;

let node s name = Lookup.value s.sim name

let node_v s name =
  match node s name with
  | Some v -> v
  | None ->
    Check.check false "%s: no unique signal %s" s.tag name;
    -1
;;

(* ------------------------------------------------------------------------------------------------ *)
(* spec transcriptions                                                                               *)

(* A.5: the 39 legal command bytes *)
let ref_legal c =
  (c >= 0x01 && c <= 0x08)
  || (c >= 0x10 && c <= 0x12)
  || (c >= 0x20 && c <= 0x23)
  || (c >= 0x30 && c <= 0x33)
  || c = 0x40
  || (c >= 0x50 && c <= 0x53)
  || (c land 0xC3 = 0x80 && c <> 0xBC)
;;

let is_xfer c = c land 0xC3 = 0x80 && c <> 0xBC

(* A.10.2: CRC-16/IBM-3740, MSB first *)
let crc_byte crc b =
  let c = ref (crc lxor (b lsl 8)) in
  for _ = 1 to 8 do
    c := if !c land 0x8000 <> 0 then ((!c lsl 1) lxor 0x1021) land 0xFFFF else (!c lsl 1) land 0xFFFF
  done;
  !c
;;

let crc_word crc core pc w = List.fold_left crc_byte crc [ core; pc; (w lsr 8) land 0xFF; w land 0xFF ]

(* the environment of host_if: boundary and recorder inputs (test-driven) and the record memory *)
type env =
  { mutable busy : int
  ; mutable halted : int
  ; mutable ran : int
  ; mutable ill : int
  ; mutable op_rej : int
  ; mutable attn : int
  ; tx : int array
  ; rx : int array
  ; head : int array
  ; rmap : int array
  ; mutable state : int
  ; mutable ovf : int
  ; mutable cempty : int
  ; mutable wcnt : int
  ; mem : int array
  ; mutable dirty : bool
  }

let new_env () =
  { busy = 0; halted = 7; ran = 0; ill = 0; op_rej = 0; attn = 0; tx = Array.make 3 0; rx = Array.make 3 0
  ; head = Array.make 3 0; rmap = Array.make 64 0; state = 0; ovf = 0; cempty = 0; wcnt = 0; mem = Array.make 512 0
  ; dirty = true }
;;

(* A.9 with RD-67: the read map *)
let ref_read_map ~id ~err ~crc ~cfg0 ~cfg1 (e : env) ra =
  if ra < 0x40
  then (
    let lo = ra land 0xF
    and hi = ra lsr 4 in
    if (hi <= 2 && lo <= 0xA) || (hi = 3 && lo <= 6) || ra = 0x3A || ra = 0x3B
    then e.rmap.(ra)
    else if ra = 0x38
    then (id lsr 16) land 0xFFFF
    else if ra = 0x39
    then id land 0xFFFF
    else 0)
  else (
    match ra with
    | 0x40 -> err
    | 0x41 -> crc
    | 0x42 -> (e.cempty lsl 3) lor (e.ovf lsl 2) lor e.state
    | 0x43 -> e.wcnt
    | 0x44 -> cfg0
    | 0x45 -> cfg1
    | _ -> 0)
;;

(* A.4: the status byte *)
let ref_status ~err (e : env) =
  0x80
  lor (e.busy lsl 6)
  lor (e.attn lsl 5)
  lor (b2i (err <> 0 || e.op_rej = 1 || e.ill <> 0) lsl 4)
  lor (b2i (e.state >= 2) lsl 3)
  lor (b2i (e.rx.(2) <> 0) lsl 2)
  lor (b2i (e.rx.(1) <> 0) lsl 1)
  lor b2i (e.rx.(0) <> 0)
;;

(* events of one cycle *)
type ev =
  { mutable op : (int * int * int) option
  ; mutable arm : bool
  ; mutable recclose : bool
  ; mutable mark : int option
  ; mutable reccfg : bool
  ; mutable hifclr : int option
  }

let no_ev () = { op = None; arm = false; recclose = false; mark = None; reccfg = false; hifclr = None }

(* The per-cycle reference (Contract P): the synchronisers and edge detection of A.3.1 / u06s §1.2, the frame of A.3,
   the byte semantics of A.5-A.6 with the readings of hw/README.md 17.5 (RD-52, RD-53, RD-55, RD-58, RD-61, RD-62,
   RD-68, RD-69), MISO by RD-65, O7 by §9.14 (C) and RD-66. *)
module Ref = struct
  type t =
    { id : int
    ; depth : int
    ; mutable cs1 : int
    ; mutable cs_s : int
    ; mutable cs_p : int
    ; mutable sck1 : int
    ; mutable sck_s : int
    ; mutable sck_p : int
    ; mutable mosi1 : int
    ; mutable mosi_s : int
    ; mutable mosi_p : int
    ; mutable nb : int
    ; mutable cur : int
    ; mutable k : int
    ; mutable obyte : int
    ; mutable out : int
    ; mutable busyf : bool
    ; mutable cmd : int
    ; mutable ign : bool
    ; mutable refd : bool
    ; mutable a : int
    ; mutable r0 : int
    ; mutable hi : int
    ; mutable hold : int
    ; mutable snap : int
    ; mutable rxl : int
    ; mutable txl : int
    ; mutable pop_at : int
    ; mutable pop_core : int
    ; mutable err : int
    ; mutable crc : int
    ; mutable cfg0 : int
    ; mutable cfg1 : int
    ; mutable idx : int
    ; mutable o7 : int
    }

  let clear_frame m =
    m.nb <- 0;
    m.cur <- 0;
    m.k <- 0;
    m.obyte <- 0;
    m.busyf <- false;
    m.cmd <- 0;
    m.ign <- false;
    m.refd <- false;
    m.a <- 0;
    m.r0 <- 0;
    m.hi <- 0;
    m.hold <- 0;
    m.snap <- 0;
    m.rxl <- 0;
    m.txl <- 0
  ;;

  let reset m =
    m.cs1 <- 1;
    m.cs_s <- 1;
    m.cs_p <- 1;
    m.sck1 <- 0;
    m.sck_s <- 0;
    m.sck_p <- 0;
    m.mosi1 <- 0;
    m.mosi_s <- 0;
    m.mosi_p <- 0;
    clear_frame m;
    m.out <- 0;
    m.pop_at <- -1;
    m.pop_core <- 0;
    m.err <- 0;
    m.crc <- 0xFFFF;
    m.cfg0 <- 0x0F14;
    m.cfg1 <- 0;
    m.idx <- 0;
    m.o7 <- 0
  ;;

  let create ~id ~depth =
    let m =
      { id; depth; cs1 = 1; cs_s = 1; cs_p = 1; sck1 = 0; sck_s = 0; sck_p = 0; mosi1 = 0; mosi_s = 0; mosi_p = 0
      ; nb = 0; cur = 0; k = 0; obyte = 0; out = 0; busyf = false; cmd = 0; ign = false; refd = false; a = 0; r0 = 0
      ; hi = 0; hold = 0; snap = 0; rxl = 0; txl = 0; pop_at = -1; pop_core = 0; err = 0; crc = 0xFFFF; cfg0 = 0x0F14
      ; cfg1 = 0; idx = 0; o7 = 0 }
    in
    m
  ;;

  let set_bit m b = m.err <- m.err lor (1 lsl b)

  (* the RDBOOT read is allowed now (H3: only an accepted RDBOOT reads the record SRAM, never at or past REC_WCNT) *)
  let rdboot_reading m = m.cs_s = 0 && m.cmd = 0x03 && m.k >= 3 && (not m.refd) && not m.ign

  (* byte k = m.k completes with value b in [cycle]: the MISO byte k+1 *)
  let byte_done m (e : env) (ev : ev) ~cycle b =
    let k = m.k in
    if k = 0
    then (
      m.cmd <- b;
      if not (ref_legal b)
      then (
        m.ign <- true;
        0xFF)
      else (
        let st = e.state in
        let busy = m.busyf in
        let refused =
          match b with
          | 0x01 | 0x02 | 0x04 | 0x05 -> false
          | 0x03 -> st <> 3 || e.cempty = 0 (* A.6.14 as amended by design v1 §13 S82 (80bdd340) *)
          | 0x06 -> busy || e.ran <> 0 || st < 2 || e.cempty = 0
          | 0x07 | 0x08 -> st > 1
          | c when c >= 0x10 && c <= 0x12 -> busy || not (bit e.halted (c land 3))
          | _ -> busy
        in
        m.refd <- refused;
        if b = 0x06 then if refused then set_bit m (if busy then 1 else 2) else ev.arm <- true;
        if b = 0x08 then if refused then set_bit m 4 else ev.recclose <- true;
        if is_xfer b
        then (
          let tt = (b lsr 4) land 3
          and rr = (b lsr 2) land 3 in
          let rx_avail = if rr = 3 then 0 else e.rx.(rr) in
          let tx_free = if tt = 3 then 0 else m.depth - e.tx.(tt) in
          m.snap <- (if refused then 0 else ((rx_avail lsl 4) lor tx_free) land 0xFF));
        if refused then 0x00 else if is_xfer b then m.snap else lnot b land 0xFF))
    else if m.ign
    then 0xFF
    else (
      let c = m.cmd in
      let ok = if m.refd then 0x00 else 0x5A in
      let illegal () =
        m.ign <- true;
        0xFF
      in
      let read_map ra = ref_read_map ~id:m.id ~err:m.err ~crc:m.crc ~cfg0:m.cfg0 ~cfg1:m.cfg1 e ra in
      match c with
      | 0x01 -> 0x5A
      | 0x02 ->
        if k = 1
        then (
          m.a <- b;
          0x5A)
        else if k mod 2 = 0
        then (
          let w = read_map m.a in
          m.a <- (m.a + 1) land 0xFF;
          m.hold <- w land 0xFF;
          (w lsr 8) land 0xFF)
        else m.hold
      | 0x03 ->
        if k = 1
        then (
          m.a <- b lsl 8;
          ok)
        else if k = 2
        then (
          m.a <- m.a lor b;
          ok)
        else if m.refd
        then 0x00
        else if k mod 2 = 1
        then (
          (* RD-55, RD-69: A + j is not wrapped; a word at or past REC_WCNT in the launch cycle is 0 *)
          let w = if m.a < e.wcnt then e.mem.(m.a) land 0xFFFF else 0 in
          m.a <- m.a + 1;
          m.hold <- w land 0xFF;
          w lsr 8)
        else m.hold
      | 0x04 ->
        if k = 1
        then
          if b = 0 || b land 0x60 <> 0
          then illegal ()
          else (
            ev.hifclr <- Some b;
            m.err <- m.err land lnot (b land 0x1F);
            if b land 0x80 <> 0 then m.crc <- 0xFFFF;
            0x5A)
        else 0x5A
      | 0x05 ->
        (match k with
         | 1 ->
           if b land 0xF0 <> 0
           then illegal ()
           else (
             m.r0 <- b lsl 8;
             0x5A)
         | 2 ->
           if (b lsr 1) land 3 = 3
           then illegal ()
           else (
             m.r0 <- m.r0 lor b;
             0x5A)
         | 3 ->
           if b land 0xFE <> 0
           then illegal ()
           else (
             m.hi <- b;
             0x5A)
         | 4 ->
           let r1 = (m.hi lsl 8) lor b in
           let pa = (r1 lsr 1) land 15
           and pb = (r1 lsr 5) land 15 in
           if r1 land 1 = 1 && (pa > 12 || pb > 12 || pa = pb)
           then illegal ()
           else (
             ev.reccfg <- true;
             m.cfg0 <- m.r0;
             m.cfg1 <- r1;
             0x5A)
         | _ -> 0x5A)
      | 0x06 | 0x08 -> ok
      | 0x07 ->
        if k = 1
        then (
          m.hi <- b;
          ok)
        else if k = 2
        then (
          (if (not m.refd) && e.state <= 1 then ev.mark <- Some ((m.hi lsl 8) lor b) else set_bit m 3);
          ok)
        else ok
      | c when c >= 0x10 && c <= 0x12 ->
        let n = c land 3 in
        if k = 1
        then
          if b >= prog_depth
          then illegal ()
          else (
            if m.refd then set_bit m (if m.busyf then 1 else 0);
            m.a <- b;
            ok)
        else if k mod 2 = 0
        then (
          m.hi <- b;
          ok)
        else (
          if not m.refd
          then (
            let w = (m.hi lsl 8) lor b in
            ev.op <- Some (0, (n lsl 8) lor m.a, w);
            m.crc <- crc_word m.crc n m.a w;
            m.a <- (m.a + 1) mod prog_depth);
          ok)
      | c when c >= 0x20 && c <= 0x23 ->
        let u = c land 3 in
        if k = 1
        then
          if b > 0x3F
          then illegal ()
          else (
            if m.refd then set_bit m 1;
            m.a <- b;
            ok)
        else if k mod 2 = 0
        then (
          m.hi <- b;
          ok)
        else (
          if not m.refd
          then (
            ev.op <- Some (1, (u lsl 8) lor m.a, (m.hi lsl 8) lor b);
            m.a <- (m.a + 1) land 63);
          ok)
      | c when c >= 0x30 && c <= 0x33 ->
        let u = c land 3 in
        if k = 1
        then
          if not ((u <= 2 && b >= 1 && b <= 6) || (u = 3 && b = 1))
          then illegal ()
          else (
            if m.refd then set_bit m 1 else ev.op <- Some (2, (u lsl 8) lor b, 0);
            ok)
        else ok
      | 0x40 ->
        if k = 1
        then (
          m.hi <- b;
          ok)
        else if k = 2
        then
          if m.hi = 0 && b = 0
          then illegal ()
          else (
            if m.refd then set_bit m 1 else ev.op <- Some (5, 0, (b lsl 8) lor m.hi);
            ok)
        else ok
      | c when c >= 0x50 && c <= 0x53 ->
        let u = c land 3 in
        if k = 1
        then (
          m.a <- b;
          ok)
        else if k = 2
        then (
          m.hi <- b;
          ok)
        else if k = 3
        then (
          if m.refd then set_bit m 1 else ev.op <- Some (6, (u lsl 8) lor m.a, (m.hi lsl 8) lor b);
          ok)
        else ok
      | c ->
        (* XFER (A.6.8) *)
        let tt = (c lsr 4) land 3
        and rr = (c lsr 2) land 3 in
        let launch () =
          if m.rxl > 0
          then (
            let w = e.head.(rr) land 0xFFFF in
            m.rxl <- m.rxl - 1;
            m.pop_at <- cycle + 4;
            m.pop_core <- rr;
            m.hold <- w land 0xFF;
            w lsr 8)
          else (
            m.hold <- 0;
            0)
        in
        if k = 1
        then
          if m.refd
          then (
            set_bit m 1;
            m.hold <- 0;
            0)
          else (
            m.rxl <- min (b lsr 4) (m.snap lsr 4);
            m.txl <- min (b land 15) (m.snap land 15);
            launch ())
        else if k mod 2 = 0
        then (
          m.hi <- b;
          m.hold)
        else (
          if m.txl > 0
          then (
            ev.op <- Some (3, tt lsl 8, (m.hi lsl 8) lor b);
            m.txl <- m.txl - 1);
          launch ()))
  ;;

  type out =
    { miso : int
    ; ev : ev
    ; err : int
    ; crc : int
    ; cfg0 : int
    ; cfg1 : int
    }

  (* one cycle: [rst] = rst_sync asserted in this cycle; pads as applied in this cycle *)
  let step m (e : env) ~cycle ~rst ~sck ~cs ~mosi =
    let o = { miso = m.out lor m.o7; ev = no_ev (); err = m.err; crc = m.crc; cfg0 = m.cfg0; cfg1 = m.cfg1 } in
    if rst
    then (
      reset m;
      o)
    else (
      if m.pop_at = cycle
      then (
        o.ev.op <- Some (4, m.pop_core lsl 8, 0);
        m.pop_at <- -1);
      let cs_fall = m.cs_p = 1 && m.cs_s = 0 in
      let rise = m.cs_s = 0 && m.sck_p = 0 && m.sck_s = 1 && not cs_fall in
      let next_out = ref m.out in
      if m.cs_s = 1
      then (
        clear_frame m;
        next_out := 0)
      else if cs_fall
      then (
        m.obyte <- ref_status ~err:m.err e;
        m.busyf <- e.busy = 1;
        next_out := (m.obyte lsr 7) land 1)
      else if rise
      then
        if m.nb < 7
        then (
          m.cur <- (m.cur lsl 1) lor m.mosi_s;
          m.nb <- m.nb + 1;
          next_out := (m.obyte lsr (7 - m.nb)) land 1)
        else (
          let b = ((m.cur lsl 1) lor m.mosi_s) land 0xFF in
          let nxt = byte_done m e o.ev ~cycle b in
          m.k <- m.k + 1;
          m.nb <- 0;
          m.cur <- 0;
          m.obyte <- nxt;
          next_out := (nxt lsr 7) land 1);
      let st = m.cs_s = 1 && m.sck_s = 1
      and st_prev = m.cs_p = 1 && m.sck_p = 1 in
      let o7n = if st then (m.id lsr (31 - m.idx)) land 1 else 0 in
      if st && not st_prev
      then m.idx <- 0
      else if st && m.mosi_s = 1 && m.mosi_p = 0
      then m.idx <- (m.idx + 1) land 31;
      m.o7 <- o7n;
      m.out <- !next_out;
      m.cs_p <- m.cs_s;
      m.cs_s <- m.cs1;
      m.cs1 <- cs;
      m.sck_p <- m.sck_s;
      m.sck_s <- m.sck1;
      m.sck1 <- sck;
      m.mosi_p <- m.mosi_s;
      m.mosi_s <- m.mosi1;
      m.mosi1 <- mosi;
      o)
  ;;
end

(* ------------------------------------------------------------------------------------------------ *)
(* the host_if bench                                                                                 *)

type logged =
  | Op of int * int * int
  | Arm
  | Recclose
  | Mark of int
  | Reccfg
  | Hifclr of int

type bench =
  { s : sim
  ; m : Ref.t
  ; e : env
  ; mutable cycle : int
  ; mutable rst : bool
  ; mutable rst_cycles : int
  ; mutable sck : int
  ; mutable cs : int
  ; mutable mosi : int
  ; mutable dout : int
  ; mutable log : (int * logged) list (* newest first *)
  ; mutable acts : int list (* action cycles, newest first, for the spacing monitor *)
  ; mutable fifo : bool (* emulate the boundary FIFOs from the OP bus *)
  ; mutable recstub : bool (* emulate the recorder stub's state from the strobes *)
  ; rxq : int Queue.t array (* the RX FIFO words behind head *)
  ; mutable at : (int * (unit -> unit)) list (* env changes at absolute cycles *)
  ; mutable mism : int
  ; mutable rdb_n : int (* cycles with rdb_req = 1 outside reset (W7-R2 group rdbce) *)
  ; miso_r : Bits.t ref
  ; opv_r : Bits.t ref
  ; opt_r : Bits.t ref
  ; opa_r : Bits.t ref
  ; opd_r : Bits.t ref
  ; arm_r : Bits.t ref
  ; recclose_r : Bits.t ref
  ; mark_r : Bits.t ref
  ; tag_r : Bits.t ref
  ; reccfg_r : Bits.t ref
  ; hifclr_r : Bits.t ref
  ; hm_r : Bits.t ref
  ; cfg0_r : Bits.t ref
  ; cfg1_r : Bits.t ref
  ; err_r : Bits.t ref
  ; crc_r : Bits.t ref
  ; rdbr_r : Bits.t ref
  ; rdba_r : Bits.t ref
  }

let host_inputs =
  [ "clock"; "rst_sync_n"; "sck"; "cs_n"; "mosi"; "busy"; "halted"; "ran"; "ill"; "op_rej"; "attn"; "tx_count"
  ; "rx_count"; "rx_head"; "rmap"; "rec_state"; "rec_ovf"; "chain_empty"; "rec_wcnt"; "rec_dout" ]
;;

let new_bench ?variant ?(id = test_id) ~tag () =
  let s = make ~tag ~inputs:host_inputs (Host_if.circuit ?variant ~design_id:id ()) in
  let r = out_ref s in
  let b =
    { s; m = Ref.create ~id ~depth:p0.Params.fifo_depth; e = new_env (); cycle = 0; rst = false; rst_cycles = 0
    ; sck = 0; cs = 1; mosi = 0; dout = 0x5A5A; log = []; acts = []; fifo = false; recstub = false
    ; rxq = Array.init 3 (fun _ -> Queue.create ()); at = []; mism = 0; rdb_n = 0; miso_r = r "miso"; opv_r = r "op_valid"
    ; opt_r = r "op_type"; opa_r = r "op_addr"; opd_r = r "op_data"; arm_r = r "arm"; recclose_r = r "recclose"
    ; mark_r = r "mark"; tag_r = r "mark_tag"; reccfg_r = r "reccfg"; hifclr_r = r "hifclr"; hm_r = r "hifclr_m"
    ; cfg0_r = r "rec_cfg0"; cfg1_r = r "rec_cfg1"; err_r = r "err"; crc_r = r "crc"; rdbr_r = r "rdb_req"
    ; rdba_r = r "rdb_addr" }
  in
  b
;;

let drive_env b =
  let e = b.e in
  let s = b.s in
  set s "busy" 1 e.busy;
  set s "halted" 3 e.halted;
  set s "ran" 3 e.ran;
  set s "ill" 3 e.ill;
  set s "op_rej" 1 e.op_rej;
  set s "attn" 1 e.attn;
  let pack4 a = a.(0) lor (a.(1) lsl 4) lor (a.(2) lsl 8) in
  set s "tx_count" 12 (pack4 e.tx);
  set s "rx_count" 12 (pack4 e.rx);
  set s "rx_head" 48 ((e.head.(0) land 0xFFFF) lor ((e.head.(1) land 0xFFFF) lsl 16) lor ((e.head.(2) land 0xFFFF) lsl 32));
  set_bits s "rmap" (Bits.concat_lsb (Array.to_list (Array.map (fun w -> Bits.of_int ~width:16 (w land 0xFFFF)) e.rmap)));
  set s "rec_state" 2 e.state;
  set s "rec_ovf" 1 e.ovf;
  set s "chain_empty" 1 e.cempty;
  set s "rec_wcnt" 10 e.wcnt;
  e.dirty <- false
;;

let gi r = Bits.to_int !r

let fail b fmt =
  Printf.ksprintf
    (fun msg ->
      b.mism <- b.mism + 1;
      Check.check false "%s cycle %d: %s" b.s.tag b.cycle msg)
    fmt
;;

(* one cycle with the given pads; returns the DUT's MISO of this cycle *)
let tick b =
  (match List.partition (fun (c, _) -> c = b.cycle) b.at with
   | [], _ -> ()
   | now, later ->
     b.at <- later;
     List.iter (fun (_, f) -> f ()) now;
     b.e.dirty <- true);
  if b.e.dirty then drive_env b;
  let s = b.s in
  set s "rst_sync_n" 1 (if b.rst then 0 else 1);
  set s "sck" 1 b.sck;
  set s "cs_n" 1 b.cs;
  set s "mosi" 1 b.mosi;
  set s "rec_dout" 16 b.dout;
  before s;
  let miso = gi b.miso_r in
  let opv = gi b.opv_r = 1 in
  let dut_op = if opv then Some (gi b.opt_r, gi b.opa_r, gi b.opd_r) else None in
  let arm = gi b.arm_r = 1
  and recclose = gi b.recclose_r = 1
  and mark = gi b.mark_r = 1
  and reccfg = gi b.reccfg_r = 1
  and hifclr = gi b.hifclr_r = 1 in
  let tag = gi b.tag_r
  and hm = gi b.hm_r in
  let rdb = gi b.rdbr_r = 1
  and rdba = gi b.rdba_r in
  if rdb && not b.rst then b.rdb_n <- b.rdb_n + 1;
  (* H3 and L6: the record macro is read only inside an accepted RDBOOT and never at or past REC_WCNT *)
  if rdb && not b.rst
  then (
    if not (Ref.rdboot_reading b.m) then fail b "rdb_req = 1 outside an accepted RDBOOT frame";
    if rdba >= b.e.wcnt then fail b "rdb_req = 1 at address %d >= REC_WCNT %d" rdba b.e.wcnt);
  let first_rst = b.rst && b.rst_cycles = 0 in
  let o = Ref.step b.m b.e ~cycle:b.cycle ~rst:b.rst ~sck:b.sck ~cs:b.cs ~mosi:b.mosi in
  if not first_rst
  then (
    if miso <> o.miso then fail b "miso = %d, expected %d" miso o.miso;
    let show = function
      | None -> "none"
      | Some (t, a, d) -> Printf.sprintf "(type %d, addr 0x%03x, data 0x%04x)" t a d
    in
    if dut_op <> o.ev.op then fail b "OP %s, expected %s" (show dut_op) (show o.ev.op);
    if arm <> o.ev.arm then fail b "arm = %b, expected %b" arm o.ev.arm;
    if recclose <> o.ev.recclose then fail b "recclose = %b, expected %b" recclose o.ev.recclose;
    (match o.ev.mark with
     | Some t -> if not (mark && tag = t) then fail b "mark = %b tag 0x%04x, expected the MARK tag 0x%04x" mark tag t
     | None -> if mark || tag <> 0 then fail b "mark = %b tag 0x%04x, expected none" mark tag);
    if reccfg <> o.ev.reccfg then fail b "reccfg = %b, expected %b" reccfg o.ev.reccfg;
    (match o.ev.hifclr with
     | Some mm -> if not (hifclr && hm = mm) then fail b "hifclr = %b m 0x%02x, expected HIFCLR 0x%02x" hifclr hm mm
     | None -> if hifclr || hm <> 0 then fail b "hifclr = %b m 0x%02x, expected none" hifclr hm);
    let eqr name got want = if got <> want then fail b "%s = 0x%04x, expected 0x%04x" name got want in
    eqr "err" (gi b.err_r) o.err;
    eqr "crc" (gi b.crc_r) o.crc;
    eqr "rec_cfg0" (gi b.cfg0_r) o.cfg0;
    eqr "rec_cfg1" (gi b.cfg1_r) o.cfg1);
  (* the DUT's events, the spacing monitor, the FIFO and recorder-stub emulation (effect from the next cycle) *)
  let evs =
    (match dut_op with
     | Some (t, a, d) -> [ Op (t, a, d) ]
     | None -> [])
    @ (if arm then [ Arm ] else [])
    @ (if recclose then [ Recclose ] else [])
    @ (if mark then [ Mark tag ] else [])
    @ (if reccfg then [ Reccfg ] else [])
    @ if hifclr then [ Hifclr hm ] else []
  in
  if evs <> [] && not b.rst
  then (
    if List.length evs > 1 then fail b "%d host actions in one cycle" (List.length evs);
    (match b.acts with
     | last :: _ when b.cycle - last < 4 -> fail b "host actions %d cycles apart (A.3.3: >= 4)" (b.cycle - last)
     | _ -> ());
    b.acts <- b.cycle :: List.filter (fun c -> b.cycle - c < 64) b.acts;
    if List.length b.acts > 2 then fail b "%d host actions in 64 cycles (A.3.3: <= 2)" (List.length b.acts));
  List.iter (fun ev -> b.log <- (b.cycle, ev) :: b.log) evs;
  if b.fifo
  then
    List.iter
      (function
        | Op (3, a, _) ->
          let n = a lsr 8 in
          if n < 3 then b.e.tx.(n) <- b.e.tx.(n) + 1;
          b.e.dirty <- true
        | Op (4, a, _) ->
          let n = a lsr 8 in
          if n < 3
          then (
            if b.e.rx.(n) > 0 then b.e.rx.(n) <- b.e.rx.(n) - 1;
            b.e.head.(n) <- (if Queue.is_empty b.rxq.(n) then 0 else Queue.pop b.rxq.(n)));
          b.e.dirty <- true
        | _ -> ())
      evs;
  if b.recstub
  then
    List.iter
      (function
        | Arm ->
          b.e.state <- 1;
          b.e.dirty <- true
        | Recclose ->
          b.e.state <- (if b.e.state = 0 then 2 else if b.e.state = 1 then 3 else b.e.state);
          b.e.dirty <- true
        | _ -> ())
      evs;
  (* the record macro: DOUT <- mem[ADDR] at the edge of a read cycle, held otherwise *)
  if rdb then b.dout <- b.e.mem.(rdba land 511) land 0xFFFF;
  edge s;
  if b.rst then b.rst_cycles <- b.rst_cycles + 1 else b.rst_cycles <- 0;
  b.cycle <- b.cycle + 1;
  miso
;;

let idle b n =
  b.sck <- 0;
  b.cs <- 1;
  b.mosi <- 0;
  for _ = 1 to n do
    ignore (tick b : int)
  done
;;

let reset b n =
  b.rst <- true;
  idle b n;
  b.rst <- false
;;

(* the RX FIFO of core n holds [words] (head first): count and head as the boundary shows them *)
let load_rx b n words =
  Queue.clear b.rxq.(n);
  (match words with
   | [] -> b.e.head.(n) <- 0
   | h :: rest ->
     b.e.head.(n) <- h;
     List.iter (fun w -> Queue.push w b.rxq.(n)) rest);
  b.e.rx.(n) <- List.length words;
  b.e.dirty <- true
;;

(* ------------------------------------------------------------------------------------------------ *)
(* the A.2.2 host                                                                                    *)

type timing =
  { d : int (* SCK period, >= 8 *)
  ; hi : int (* SCK high time, 2 .. d-2 *)
  ; css : int (* CS_n fall to the first rising SCK, >= 8 *)
  ; csh : int (* last rising SCK to CS_n rise, >= 4 (and SCK low) *)
  ; csw : int (* CS_n high after the frame, >= 8 *)
  }

let t8 = { d = 8; hi = 4; css = 8; csh = 4; csw = 8 }

(* the pads of one frame, relative cycle x = 0 … len-1 (CS_n low from x = 0); [nbits] rising SCK edges carrying the
   bits of [bytes] MSB first; samples at the rising edges *)
type sched =
  { len : int
  ; s_cs : int array
  ; s_sck : int array
  ; s_mosi : int array
  ; rises : int array
  }

let schedule tm ~nbits bytes =
  let bits = Array.init nbits (fun r -> (List.nth bytes (r / 8) lsr (7 - (r mod 8))) land 1) in
  let rises = Array.init nbits (fun r -> tm.css + (r * tm.d)) in
  let cs_up = if nbits = 0 then tm.css else rises.(nbits - 1) + max tm.csh (tm.hi + 1) in
  let len = cs_up + tm.csw in
  let s_cs = Array.init len (fun x -> if x < cs_up then 0 else 1) in
  let s_sck = Array.make len 0 in
  Array.iter
    (fun r ->
      for x = r to r + tm.hi - 1 do
        s_sck.(x) <- 1
      done)
    rises;
  let s_mosi = Array.make len 0 in
  for x = 0 to cs_up - 1 do
    (* MOSI changes when SCK falls (d - hi cycles before the next rise) *)
    let r = ref 0 in
    for q = 0 to nbits - 1 do
      if rises.(q) - (tm.d - tm.hi) <= x then r := q
    done;
    if nbits > 0 then s_mosi.(x) <- bits.(!r)
  done;
  { len; s_cs; s_sck; s_mosi; rises }
;;

let bytes_of_bits ~nbits samples =
  List.init (nbits / 8) (fun k ->
    let v = ref 0 in
    for i = 0 to 7 do
      v := (!v lsl 1) lor samples.((8 * k) + i)
    done;
    !v)
;;

(* a frame on the host_if bench; returns (f0, the complete MISO bytes) where f0 is the cycle CS_n goes low *)
let frame ?(tm = t8) ?nbits ?(at = []) b bytes =
  let nbits = Option.value nbits ~default:(8 * List.length bytes) in
  let sc = schedule tm ~nbits bytes in
  let f0 = b.cycle in
  b.at <- b.at @ List.map (fun (x, f) -> f0 + x, f) at;
  let samples = Array.make nbits 0 in
  let ri = ref 0 in
  for x = 0 to sc.len - 1 do
    b.cs <- sc.s_cs.(x);
    b.sck <- sc.s_sck.(x);
    b.mosi <- sc.s_mosi.(x);
    let miso = tick b in
    if !ri < nbits && sc.rises.(!ri) = x
    then (
      samples.(!ri) <- miso;
      incr ri)
  done;
  f0, bytes_of_bits ~nbits samples
;;

(* events logged in cycles [from, upto] (oldest first) *)
let events_since b from = List.rev (List.filter (fun (c, _) -> c >= from) b.log)

let show_ev = function
  | Op (t, a, d) -> Printf.sprintf "OP(%d,0x%03x,0x%04x)" t a d
  | Arm -> "ARM"
  | Recclose -> "RECCLOSE"
  | Mark t -> Printf.sprintf "MARK(0x%04x)" t
  | Reccfg -> "RECCFG"
  | Hifclr m -> Printf.sprintf "HIFCLR(0x%02x)" m
;;

let show_evs l = String.concat " " (List.map (fun (c, e) -> Printf.sprintf "%d:%s" c (show_ev e)) l)
let show_bytes l = String.concat " " (List.map (Printf.sprintf "%02x") l)

(* literal checks *)
let expect_bytes b ~what got want =
  Check.check (got = want) "%s %s: MISO bytes [%s], expected [%s]" b.s.tag what (show_bytes got) (show_bytes want)
;;

(* the events of a frame begun at f0, relative to f0 *)
let expect_events b ~what f0 want =
  let got = List.map (fun (c, e) -> c - f0, e) (events_since b f0) in
  Check.check (got = want) "%s %s: events [%s], expected [%s]" b.s.tag what (show_evs got) (show_evs want)
;;

(* byte k of a frame with the default timing completes in f0 + 66 + 64k (u06s §1.2 worked timeline) *)
let done_at k = 66 + (64 * k)

let read_words b ra n =
  let _, got = frame b ([ 0x02; ra; 0 ] @ List.init (2 * n) (fun _ -> 0)) in
  List.init n (fun j -> (List.nth got (3 + (2 * j)) lsl 8) lor List.nth got (4 + (2 * j)))
;;

let read1 b ra = List.hd (read_words b ra 1)

let fresh ?variant ?id ~tag () =
  let b = new_bench ?variant ?id ~tag () in
  reset b 3;
  idle b 4;
  b
;;

let hifclr_all b = ignore (frame b [ 0x04; 0x9F ] : int * int list)

(* ------------------------------------------------------------------------------------------------ *)
(* group cmds                                                                                        *)

let group_cmds variant =
  let b = fresh ?variant ~tag:"cmds" () in
  let e = b.e in
  for ra = 0 to 63 do
    e.rmap.(ra) <- (ra * 0x0101) lxor 0x3C00
  done;
  e.dirty <- true;
  (* NOP: S and ACK 0xFE, then 0x5A (RD-58) *)
  let f0, got = frame b [ 0x01; 0x00; 0x00 ] in
  expect_bytes b ~what:"NOP" got [ 0x80; 0xFE; 0x5A ];
  expect_events b ~what:"NOP" f0 [];
  (* every command byte as a 2-byte frame: byte 1 (halted 7, not BUSY, STATE 0, CHAIN_EMPTY 0, FIFOs empty) *)
  for c = 0 to 255 do
    let f0, got = frame b [ c; 0x00 ] in
    let want =
      if not (ref_legal c)
      then 0xFF
      else if c = 0x03 || c = 0x06
      then 0x00
      else if is_xfer c
      then if (c lsr 4) land 3 = 3 then 0x00 else 0x08
      else lnot c land 0xFF
    in
    Check.check
      (List.nth got 1 = want)
      "cmds command byte 0x%02x: MISO byte 1 0x%02x, expected 0x%02x" c (List.nth got 1) want;
    let evs = List.map snd (events_since b f0) in
    let want_evs = if c = 0x08 then [ Recclose ] else [] in
    Check.check
      (evs = want_evs || (c >= 0x30 && c <= 0x33))
      "cmds command byte 0x%02x: events [%s]" c (show_evs (events_since b f0));
    hifclr_all b
  done;
  (* READ: RA, turnaround, words R[RA], R[RA+1] … (mod 256, A.6.2) *)
  let rm ra = ref_read_map ~id:test_id ~err:0 ~crc:0xFFFF ~cfg0:0x0F14 ~cfg1:0 e ra in
  let words = read_words b 0x09 4 in
  Check.check
    (words = List.map rm [ 0x09; 0x0A; 0x0B; 0x0C ])
    "cmds READ 0x09: words [%s]" (String.concat " " (List.map (Printf.sprintf "%04x") words));
  let words = read_words b 0xFE 3 in
  Check.check (words = [ 0; 0; e.rmap.(0) ]) "cmds READ 0xFE wraps to 0x00: words [%s]"
    (String.concat " " (List.map (Printf.sprintf "%04x") words));
  let words = read_words b 0x38 2 in
  Check.check (words = [ test_id lsr 16; test_id land 0xFFFF ]) "cmds READ 0x38, 0x39 = design ID: [%s]"
    (String.concat " " (List.map (Printf.sprintf "%04x") words));
  (* WPROG core 1 PC 0x10: OP 0 at the last bit of each word (A.6.3), CRC 0x90A8 (A.10.2) *)
  let f0, got = frame b [ 0x11; 0x10; 0xC6; 0x00; 0x45; 0x10; 0x12 ] in
  expect_bytes b ~what:"WPROG core 1" got [ 0x80; 0xEE; 0x5A; 0x5A; 0x5A; 0x5A; 0x5A ];
  expect_events b ~what:"WPROG core 1" f0 [ done_at 3, Op (0, 0x110, 0xC600); done_at 5, Op (0, 0x111, 0x4510) ];
  Check.check (read1 b 0x41 = 0x90A8) "cmds HIF_CRC after core 1 pc 0x10 0xC600, 0x11 0x4510: 0x%04x, expected 0x90a8"
    (read1 b 0x41);
  (* WPROG wraps at PROG_DEPTH: PC 0xFF then 0x00 *)
  let f0, _ = frame b [ 0x12; 0xFF; 0x11; 0x22; 0x33; 0x44 ] in
  expect_events b ~what:"WPROG core 2 PC 0xFF" f0 [ done_at 3, Op (0, 0x2FF, 0x1122); done_at 5, Op (0, 0x200, 0x3344) ];
  (* P5: core 0 not HALTED -> refused, ACK 0x00, MISO 0x00, no OP, PROG_REF at header completion *)
  hifclr_all b;
  e.halted <- 6;
  e.dirty <- true;
  let crc_before = read1 b 0x41 in
  let f0, got = frame b [ 0x10; 0x00; 0x25; 0x00 ] in
  expect_bytes b ~what:"WPROG core 0 not HALTED" got [ 0x80; 0x00; 0x00; 0x00 ];
  expect_events b ~what:"WPROG core 0 not HALTED" f0 [];
  Check.check (read1 b 0x40 = 0x01) "cmds HIF_ERR after a refused WPROG: 0x%02x, expected 0x01 (PROG_REF)" (read1 b 0x40);
  Check.check (read1 b 0x41 = crc_before) "cmds HIF_CRC changed by a refused WPROG";
  hifclr_all b;
  e.halted <- 7;
  e.dirty <- true;
  (* BUSY: OP commands refused with BUSY_REF; an illegal header sets nothing (A.3.3) *)
  e.busy <- 1;
  e.dirty <- true;
  let f0, got = frame b [ 0x21; 0x40; 0x00; 0x00 ] in
  expect_bytes b ~what:"WCFG a = 0x40 while BUSY" got [ 0xC0; 0x00; 0xFF; 0xFF ];
  expect_events b ~what:"WCFG a = 0x40 while BUSY" f0 [];
  Check.check (read1 b 0x40 = 0x00) "cmds HIF_ERR after an illegal refused WCFG: 0x%02x, expected 0" (read1 b 0x40);
  let _, got = frame b [ 0x30; 0x01; 0x00 ] in
  expect_bytes b ~what:"CTRL START while BUSY" got [ 0xC0; 0x00; 0x00 ];
  Check.check (read1 b 0x40 = 0x02) "cmds HIF_ERR after CTRL while BUSY: 0x%02x, expected 0x02" (read1 b 0x40);
  let _, got = frame b [ 0x11; 0x00; 0x00; 0x00 ] in
  expect_bytes b ~what:"WPROG while BUSY" got [ 0xD0; 0x00; 0x00; 0x00 ];
  e.busy <- 0;
  e.dirty <- true;
  hifclr_all b;
  (* WCFG unit 2 a 0x3E: (a + j) mod 64 *)
  let f0, _ = frame b [ 0x22; 0x3E; 0x01; 0x02; 0x03; 0x04; 0x05; 0x06 ] in
  expect_events b ~what:"WCFG unit 2 a 0x3E" f0
    [ done_at 3, Op (1, 0x23E, 0x0102); done_at 5, Op (1, 0x23F, 0x0304); done_at 7, Op (1, 0x200, 0x0506) ];
  (* CTRL: every legal (u, SUB); illegal SUB values (RD-61) give 0xFF from byte 2 and nothing *)
  List.iter
    (fun (u, sub) ->
      let f0, got = frame b [ 0x30 + u; sub; 0x00 ] in
      expect_bytes b ~what:(Printf.sprintf "CTRL %d 0x%02x" u sub) got [ 0x80; lnot (0x30 + u) land 0xFF; 0x5A ];
      expect_events b ~what:(Printf.sprintf "CTRL %d 0x%02x" u sub) f0 [ done_at 1, Op (2, (u lsl 8) lor sub, 0) ])
    ([ 3, 1 ] @ List.concat_map (fun u -> List.init 6 (fun s -> u, s + 1)) [ 0; 1; 2 ]);
  List.iter
    (fun (u, sub) ->
      let f0, got = frame b [ 0x30 + u; sub; 0x00 ] in
      expect_bytes b ~what:(Printf.sprintf "CTRL %d 0x%02x (illegal)" u sub) got [ 0x80; lnot (0x30 + u) land 0xFF; 0xFF ];
      expect_events b ~what:(Printf.sprintf "CTRL %d 0x%02x (illegal)" u sub) f0 [])
    [ 0, 0; 0, 7; 1, 0x11; 2, 0x81; 3, 2; 3, 0; 3, 0x41 ];
  (* WEVT: data {CLR, SET}; SET = CLR = 0 illegal *)
  let f0, got = frame b [ 0x40; 0x81; 0x18; 0x00 ] in
  expect_bytes b ~what:"WEVT" got [ 0x80; 0xBF; 0x5A; 0x5A ];
  expect_events b ~what:"WEVT" f0 [ done_at 2, Op (5, 0, 0x1881) ];
  let f0, got = frame b [ 0x40; 0x00; 0x00; 0x00 ] in
  expect_bytes b ~what:"WEVT 0 0" got [ 0x80; 0xBF; 0x5A; 0xFF ];
  expect_events b ~what:"WEVT 0 0" f0 [];
  (* WREG unit 1 IDX 3 value 0x1234 at DL's last bit; unit 3 *)
  let f0, got = frame b [ 0x51; 0x03; 0x12; 0x34; 0x00 ] in
  expect_bytes b ~what:"WREG" got [ 0x80; 0xAE; 0x5A; 0x5A; 0x5A ];
  expect_events b ~what:"WREG" f0 [ done_at 3, Op (6, 0x103, 0x1234) ];
  let f0, _ = frame b [ 0x53; 0x00; 0x00; 0x01 ] in
  expect_events b ~what:"WREG unit 3" f0 [ done_at 3, Op (6, 0x300, 0x0001) ];
  (* HIFCLR: M = 0 and M[6:5] <> 0 illegal *)
  List.iter
    (fun mm ->
      let f0, got = frame b [ 0x04; mm; 0x00 ] in
      expect_bytes b ~what:(Printf.sprintf "HIFCLR 0x%02x" mm) got [ 0x80; 0xFB; 0xFF ];
      expect_events b ~what:(Printf.sprintf "HIFCLR 0x%02x" mm) f0 [])
    [ 0x00; 0x20; 0x40; 0xE0 ];
  let f0, got = frame b [ 0x04; 0x81; 0x00 ] in
  expect_bytes b ~what:"HIFCLR 0x81" got [ 0x80; 0xFB; 0x5A ];
  expect_events b ~what:"HIFCLR 0x81" f0 [ done_at 1, Hifclr 0x81 ];
  (* ARM (A.6.11): accepted only with STATE 2 or 3, CHAIN_EMPTY 1, RAN 0, not BUSY *)
  List.iter
    (fun (st, ce, ran, busy, want_ack, want_err) ->
      hifclr_all b;
      e.state <- st;
      e.cempty <- ce;
      e.ran <- ran;
      e.busy <- busy;
      e.dirty <- true;
      let f0, got = frame b [ 0x06; 0x00 ] in
      let what = Printf.sprintf "ARM state %d cempty %d ran %d busy %d" st ce ran busy in
      Check.check (List.nth got 1 = want_ack) "cmds %s: ACK 0x%02x, expected 0x%02x" what (List.nth got 1) want_ack;
      expect_events b ~what f0 (if want_ack = 0xF9 then [ done_at 0, Arm ] else []);
      e.busy <- 0;
      e.dirty <- true;
      Check.check (read1 b 0x40 = want_err) "cmds %s: HIF_ERR 0x%02x, expected 0x%02x" what (read1 b 0x40) want_err)
    [ 2, 1, 0, 0, 0xF9, 0; 3, 1, 0, 0, 0xF9, 0; 1, 1, 0, 0, 0x00, 4; 0, 1, 0, 0, 0x00, 4; 2, 0, 0, 0, 0x00, 4
    ; 2, 1, 2, 0, 0x00, 4; 2, 1, 0, 1, 0x00, 2 ];
  (* RECCLOSE: accepted in STATE 0, 1; BOOT_REF otherwise *)
  List.iter
    (fun (st, want_ack, want_err) ->
      hifclr_all b;
      e.state <- st;
      e.dirty <- true;
      let f0, got = frame b [ 0x08; 0x00 ] in
      let what = Printf.sprintf "RECCLOSE state %d" st in
      expect_bytes b ~what got [ ref_status ~err:0 e; want_ack ];
      expect_events b ~what f0 (if want_ack = 0xF7 then [ done_at 0, Recclose ] else []);
      Check.check (read1 b 0x40 = want_err) "cmds %s: HIF_ERR 0x%02x, expected 0x%02x" what (read1 b 0x40) want_err)
    [ 0, 0xF7, 0; 1, 0xF7, 0; 2, 0x00, 0x10; 3, 0x00, 0x10 ];
  (* RDBOOT (A.6.14): STATE 3 only, no bit when refused; word j = mem[A+j] iff A+j < REC_WCNT, no wrap (RD-55) *)
  hifclr_all b;
  for a = 0 to 511 do
    e.mem.(a) <- (a * 0x0F1) lxor 0x8001
  done;
  e.state <- 3;
  e.wcnt <- 5;
  e.dirty <- true;
  let rd a n = frame b ([ 0x03; a lsr 8; a land 0xFF; 0 ] @ List.init (2 * n) (fun _ -> 0)) in
  let words got n = List.init n (fun j -> (List.nth got (4 + (2 * j)) lsl 8) lor List.nth got (5 + (2 * j))) in
  let f0, got = rd 3 3 in
  expect_bytes b ~what:"RDBOOT header" (List.filteri (fun i _ -> i < 4) got) [ 0x88; 0xFC; 0x5A; 0x5A ];
  Check.check (words got 3 = [ e.mem.(3); e.mem.(4); 0 ]) "cmds RDBOOT A = 3, REC_WCNT 5: [%s]"
    (String.concat " " (List.map (Printf.sprintf "%04x") (words got 3)));
  expect_events b ~what:"RDBOOT" f0 [];
  let _, got = rd 0xFFFE 4 in
  Check.check (words got 4 = [ 0; 0; 0; 0 ]) "cmds RDBOOT A = 0xFFFE (no wrap into the written range): [%s]"
    (String.concat " " (List.map (Printf.sprintf "%04x") (words got 4)));
  e.state <- 2;
  e.dirty <- true;
  let _, got = rd 0 2 in
  expect_bytes b ~what:"RDBOOT refused" got [ 0x88; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00 ];
  Check.check (read1 b 0x40 = 0) "cmds HIF_ERR after a refused RDBOOT: 0x%02x, expected 0" (read1 b 0x40);
  e.state <- 0;
  e.dirty <- true;
  (* MARK (A.6.12) *)
  let f0, got = frame b [ 0x07; 0xBE; 0xEF; 0x00 ] in
  expect_bytes b ~what:"MARK" got [ 0x80; 0xF8; 0x5A; 0x5A ];
  expect_events b ~what:"MARK" f0 [ done_at 2, Mark 0xBEEF ];
  e.state <- 2;
  e.dirty <- true;
  let f0, got = frame b [ 0x07; 0x01; 0x02; 0x00 ] in
  expect_bytes b ~what:"MARK not recording" got [ 0x88; 0x00; 0x00; 0x00 ];
  expect_events b ~what:"MARK not recording" f0 [];
  Check.check (read1 b 0x40 = 0x08) "cmds HIF_ERR after MARK in state 2: 0x%02x, expected 0x08" (read1 b 0x40);
  e.state <- 0;
  e.dirty <- true;
  idle b 20;
  Check.covered "cmds: cycles compared with Ref" b.cycle
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group xfer                                                                                        *)

let words_of got ~from n = List.init n (fun j -> (List.nth got (from + (2 * j)) lsl 8) lor List.nth got (from + 1 + (2 * j)))
let show_words l = String.concat " " (List.map (Printf.sprintf "%04x") l)

let group_xfer variant =
  let b = fresh ?variant ~tag:"xfer" () in
  let e = b.e in
  b.fifo <- true;
  (* worked frame #9 (A.14, u06s §1.7): tt = 0, rr = 1 (C = 0x84), rx_avail 5, tx_free 3, N = 0x84 (n_rx 8, n_tx 4);
     the RX count grows after the snapshot (another word arrives), which must not change eff_rx *)
  let rxw = [ 0x1001; 0x1002; 0x1003; 0x1004; 0x1005 ] in
  load_rx b 1 rxw;
  e.tx.(0) <- 5;
  e.dirty <- true;
  let tx = [ 0xA0A1; 0xA2A3; 0xA4A5; 0xA6A7; 0xA8A9 ] in
  let bytes = [ 0x84; 0x84 ] @ List.concat_map (fun w -> [ w lsr 8; w land 0xFF ]) tx in
  let grow () =
    e.rx.(1) <- e.rx.(1) + 1;
    Queue.push 0x1006 b.rxq.(1)
  in
  let f0, got = frame b ~at:[ 100, grow ] bytes in
  expect_bytes b ~what:"frame #9 S, CNT" (List.filteri (fun i _ -> i < 2) got) [ 0x82; 0x53 ];
  Check.check (words_of got ~from:2 5 = rxw) "xfer frame #9 RX words [%s], expected [%s]" (show_words (words_of got ~from:2 5))
    (show_words rxw);
  expect_events b ~what:"frame #9" f0
    [ 134, Op (4, 0x100, 0); 258, Op (3, 0x000, 0xA0A1); 262, Op (4, 0x100, 0); 386, Op (3, 0x000, 0xA2A3)
    ; 390, Op (4, 0x100, 0); 514, Op (3, 0x000, 0xA4A5); 518, Op (4, 0x100, 0); 646, Op (4, 0x100, 0) ];
  (* BUSY: CNT 0x00, words 0, nothing, BUSY_REF *)
  load_rx b 2 [ 0x2001; 0x2002 ];
  e.busy <- 1;
  e.tx.(2) <- 0;
  e.dirty <- true;
  let s_busy = ref_status ~err:0 e in
  let f0, got = frame b [ 0xA8; 0x22; 0x11; 0x22; 0x33; 0x44 ] in
  expect_bytes b ~what:"XFER while BUSY" got [ s_busy; 0x00; 0x00; 0x00; 0x00; 0x00 ];
  expect_events b ~what:"XFER while BUSY" f0 [];
  e.busy <- 0;
  e.dirty <- true;
  Check.check (read1 b 0x40 = 0x02) "xfer HIF_ERR after XFER while BUSY: 0x%02x, expected 0x02" (read1 b 0x40);
  hifclr_all b;
  (* n_rx = n_tx = 15 with 8 words available and 8 free: 8 words each, then 0x0000 and nothing (the counters never
     wrap); rr = tt = core 2 *)
  let rx8 = List.init 8 (fun j -> 0x3000 + j) in
  load_rx b 2 rx8;
  e.tx.(2) <- 0;
  e.dirty <- true;
  let txw = List.init 11 (fun j -> 0x4000 + j) in
  let f0, got = frame b ([ 0xA8; 0xFF ] @ List.concat_map (fun w -> [ w lsr 8; w land 0xFF ]) txw) in
  Check.check (List.nth got 1 = 0x88) "xfer CNT 0x%02x, expected 0x88" (List.nth got 1);
  Check.check
    (words_of got ~from:2 11 = rx8 @ [ 0; 0; 0 ])
    "xfer n 15/15: RX words [%s]" (show_words (words_of got ~from:2 11));
  let evs = List.map snd (events_since b f0) in
  let pushes = List.filter (function Op (3, _, _) -> true | _ -> false) evs in
  let pops = List.filter (function Op (4, _, _) -> true | _ -> false) evs in
  Check.check
    (pushes = List.init 8 (fun j -> Op (3, 0x200, 0x4000 + j)))
    "xfer n 15/15: pushes [%s]" (String.concat " " (List.map show_ev pushes));
  Check.check (List.length pops = 8) "xfer n 15/15: %d pops, expected 8" (List.length pops);
  (* rr = 3 (no RX) and tt = 3 (no TX) *)
  load_rx b 0 [ 0x5001 ];
  e.tx.(0) <- 1;
  e.dirty <- true;
  let s_now = ref_status ~err:0 e in
  let f0, got = frame b [ 0x8C; 0x11; 0x12; 0x34 ] in
  expect_bytes b ~what:"XFER rr = 3" got [ s_now; 0x07; 0x00; 0x00 ];
  expect_events b ~what:"XFER rr = 3" f0 [ done_at 3, Op (3, 0x000, 0x1234) ];
  let s_now = ref_status ~err:0 e in
  let f0, got = frame b [ 0xB0; 0x11; 0x12; 0x34 ] in
  expect_bytes b ~what:"XFER tt = 3" got [ s_now; 0x10; 0x50; 0x01 ];
  expect_events b ~what:"XFER tt = 3" f0 [ done_at 1 + 4, Op (4, 0x000, 0) ];
  (* a committed pop is issued after CS_n is seen high (A.6.8): a designated A.2.2 violation (t_CSH 3) lets CS_n rise
     2 cycles after the launch of word 1, so its pop (launch + 4) comes after the first cycle with cs_s = 1 *)
  load_rx b 1 [ 0x6001; 0x6002 ];
  e.tx.(0) <- 8;
  e.dirty <- true;
  let f0, _ = frame b ~tm:{ t8 with hi = 2; csh = 1 } [ 0x84; 0x20; 0x00; 0x00 ] in
  expect_events b ~what:"pop after CS_n rises" f0 [ done_at 1 + 4, Op (4, 0x100, 0); done_at 3 + 4, Op (4, 0x100, 0) ];
  idle b 20;
  Check.covered "xfer: cycles compared with Ref" b.cycle
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group regs                                                                                        *)

let group_regs variant =
  let b = fresh ?variant ~tag:"regs" () in
  let e = b.e in
  let rng = Random.State.make [| 31 |] in
  (* reset values (A.10) on the outputs and through READ *)
  Check.check (gi b.cfg0_r = 0x0F14 && gi b.cfg1_r = 0 && gi b.crc_r = 0xFFFF && gi b.err_r = 0)
    "regs reset values: cfg0 0x%04x cfg1 0x%04x crc 0x%04x err 0x%02x" (gi b.cfg0_r) (gi b.cfg1_r) (gi b.crc_r) (gi b.err_r);
  let w = read_words b 0x40 6 in
  Check.check (w = [ 0; 0xFFFF; 0; 0; 0x0F14; 0 ]) "regs READ 0x40-0x45 after reset: [%s]" (show_words w);
  (* "123456789" -> 0x29B1: the CRC transcription itself *)
  let chk = List.fold_left crc_byte 0xFFFF (List.init 9 (fun i -> Char.code "123456789".[i])) in
  Check.check (chk = 0x29B1) "regs crc_byte check value 0x%04x" chk;
  (* the A.10.2 vectors *)
  let wprog core pc words =
    ignore (frame b ([ 0x10 + core; pc ] @ List.concat_map (fun w -> [ w lsr 8; w land 0xFF ]) words) : int * int list)
  in
  wprog 0 0x00 [ 0x2500 ];
  Check.check (read1 b 0x41 = 0x7DD3) "regs HIF_CRC core 0 pc 0 0x2500: 0x%04x, expected 0x7dd3" (read1 b 0x41);
  ignore (frame b [ 0x04; 0x80 ] : int * int list);
  Check.check (read1 b 0x41 = 0xFFFF) "regs HIF_CRC after HIFCLR 0x80: 0x%04x" (read1 b 0x41);
  wprog 1 0x10 [ 0xC600 ];
  wprog 1 0x11 [ 0x4510 ];
  Check.check (read1 b 0x41 = 0x90A8) "regs HIF_CRC 0x90a8 vector: 0x%04x" (read1 b 0x41);
  ignore (frame b [ 0x04; 0x80 ] : int * int list);
  wprog 0 0x00 [ 0xC600; 0x4510; 0xC810; 0x8008; 0x4000; 0xC400; 0xC004; 0x4000; 0xC811; 0x4000 ];
  Check.check (read1 b 0x41 = 0x2FC5) "regs HIF_CRC UART TX loop: 0x%04x, expected 0x2fc5" (read1 b 0x41);
  (* a partial word does not count *)
  let _ = frame b ~nbits:(8 * 4 - 3) [ 0x10; 0x20; 0x12; 0x34 ] in
  Check.check (read1 b 0x41 = 0x2FC5) "regs HIF_CRC after a partial word: 0x%04x" (read1 b 0x41);
  (* HIF_ERR bits and HIFCLR write-1-to-clear; reads never clear (H3) *)
  e.halted <- 0;
  e.dirty <- true;
  ignore (frame b [ 0x10; 0x00 ] : int * int list);
  e.halted <- 7;
  e.state <- 2;
  e.dirty <- true;
  ignore (frame b [ 0x06 ] : int * int list);
  ignore (frame b [ 0x07; 0; 0 ] : int * int list);
  ignore (frame b [ 0x08 ] : int * int list);
  e.busy <- 1;
  e.dirty <- true;
  ignore (frame b [ 0x31; 0x01 ] : int * int list);
  e.busy <- 0;
  e.state <- 0;
  e.dirty <- true;
  Check.check (read1 b 0x40 = 0x1F) "regs HIF_ERR after one refusal of each kind: 0x%02x, expected 0x1f" (read1 b 0x40);
  Check.check (read1 b 0x40 = 0x1F) "regs HIF_ERR read twice: 0x%02x (reads never clear)" (read1 b 0x40);
  ignore (frame b [ 0x04; 0x05 ] : int * int list);
  Check.check (read1 b 0x40 = 0x1A) "regs HIF_ERR after HIFCLR 0x05: 0x%02x, expected 0x1a" (read1 b 0x40);
  hifclr_all b;
  (* RECCFG: legal writes; each illegal position (RD-53) gives 0xFF from byte k+1 and writes nothing (H2) *)
  let reccfg r0 r1 = frame b [ 0x05; r0 lsr 8; r0 land 0xFF; r1 lsr 8; r1 land 0xFF; 0x00 ] in
  (* R1 = 0x018B: PAIR_EN 1, PAIR_A 5, PAIR_B 12 (legal) *)
  let f0, got = reccfg 0x0ABC 0x018B in
  expect_bytes b ~what:"RECCFG legal" got [ 0x80; 0xFA; 0x5A; 0x5A; 0x5A; 0x5A ];
  expect_events b ~what:"RECCFG legal" f0 [ done_at 4, Reccfg ];
  let w = read_words b 0x44 2 in
  Check.check (w = [ 0x0ABC; 0x018B ]) "regs REC_CFG0/1 after RECCFG: [%s]" (show_words w);
  List.iter
    (fun (r0, r1, k, what) ->
      let f0, got = reccfg r0 r1 in
      let want = [ 0x80; 0xFA ] @ List.init 4 (fun i -> if i + 2 > k then 0xFF else 0x5A) in
      expect_bytes b ~what:("RECCFG " ^ what) got want;
      expect_events b ~what:("RECCFG " ^ what) f0 [];
      let w = read_words b 0x44 2 in
      Check.check (w = [ 0x0ABC; 0x018B ]) "regs REC_CFG0/1 after an illegal RECCFG (%s): [%s]" what (show_words w))
    [ 0x1000, 0, 1, "R0[15:12]"; 0x0006, 0, 2, "TRACE_W 3"; 0x0F14, 0x0200, 3, "R1[15:9]"
    ; 0x0F14, 0x001B, 4, "PAIR_A 13"; 0x0F14, 0x01A1, 4, "PAIR_B 13"; 0x0F14, 0x0067, 4, "PAIR_A = PAIR_B" ];
  (* PAIR_EN = 0 with large indices is legal and stored *)
  let _ = reccfg 0x0001 0x01FE in
  let w = read_words b 0x44 2 in
  Check.check (w = [ 0x0001; 0x01FE ]) "regs REC_CFG with PAIR_EN 0: [%s]" (show_words w);
  (* the read map for all 256 RA with random boundary words (RD-67) *)
  for ra = 0 to 63 do
    e.rmap.(ra) <- Random.State.int rng 0x10000
  done;
  e.state <- 1;
  e.ovf <- 1;
  e.cempty <- 1;
  e.wcnt <- 0x1A5;
  e.dirty <- true;
  let all = read_words b 0x00 256 in
  (* the host_if registers as held (Ref compares them every cycle) *)
  let cfg0 = gi b.cfg0_r
  and cfg1 = gi b.cfg1_r
  and err = gi b.err_r
  and crc = gi b.crc_r in
  List.iteri
    (fun ra got ->
      let want = ref_read_map ~id:test_id ~err ~crc ~cfg0 ~cfg1 e ra in
      Check.check (got = want) "regs READ R[0x%02x] = 0x%04x, expected 0x%04x" ra got want)
    all;
  (* RD-69: a READ word is copied whole in its launch cycle: the boundary word changes 3 cycles after the launch *)
  e.rmap.(0x05) <- 0x1111;
  e.dirty <- true;
  let chg () = e.rmap.(0x05) <- 0x2222 in
  let _, got = frame b ~at:[ done_at 2 + 3, chg ] [ 0x02; 0x05; 0x00; 0x00; 0x00 ] in
  Check.check (words_of got ~from:3 1 = [ 0x1111 ]) "regs READ word torn: 0x%04x, expected 0x1111" (List.hd (words_of got ~from:3 1));
  idle b 20;
  Check.covered "regs: cycles compared with Ref" b.cycle
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group frame                                                                                       *)

let group_frame variant =
  let b = fresh ?variant ~tag:"frame" () in
  let e = b.e in
  (* H1: CS_n up after 4 bits of SUB: no OP; the next frame is aligned *)
  let f0, _ = frame b ~nbits:12 [ 0x30; 0x01 ] in
  expect_events b ~what:"CTRL cut in SUB" f0 [];
  let f0, got = frame b [ 0x01; 0x00 ] in
  expect_bytes b ~what:"NOP after a cut frame" got [ 0x80; 0xFE ];
  expect_events b ~what:"NOP after a cut frame" f0 [];
  (* cut inside a WPROG word: no OP and no CRC update; cut after 3 bits of byte 0 *)
  let f0, _ = frame b ~nbits:(8 * 3 + 5) [ 0x10; 0x00; 0x25; 0x00 ] in
  expect_events b ~what:"WPROG cut in WL" f0 [];
  let _ = frame b ~nbits:3 [ 0x30 ] in
  let f0, got = frame b [ 0x31; 0x02; 0x00 ] in
  expect_bytes b ~what:"CTRL after a 3-bit frame" got [ 0x80; 0xCE; 0x5A ];
  expect_events b ~what:"CTRL after a 3-bit frame" f0 [ done_at 1, Op (2, 0x102, 0) ];
  (* a frame with no SCK edge *)
  let _ = frame b ~nbits:0 [] in
  (* BUSY is sampled at the CS_n fall: BUSY at the fall, scrub over before byte 0 completes -> refused *)
  e.busy <- 1;
  e.dirty <- true;
  let f0, got = frame b ~at:[ 20, fun () -> e.busy <- 0 ] [ 0x21; 0x00; 0x00; 0x00 ] in
  expect_bytes b ~what:"WCFG begun BUSY" got [ 0xC0; 0x00; 0x00; 0x00 ];
  expect_events b ~what:"WCFG begun BUSY" f0 [];
  Check.check (read1 b 0x40 = 0x02) "frame HIF_ERR after a frame begun BUSY: 0x%02x" (read1 b 0x40);
  hifclr_all b;
  let f0, got = frame b ~at:[ 20, fun () -> e.busy <- 1 ] [ 0x21; 0x00; 0x12; 0x34 ] in
  e.busy <- 0;
  e.dirty <- true;
  expect_bytes b ~what:"WCFG begun not BUSY" got [ 0x80; 0xDE; 0x5A; 0x5A ];
  expect_events b ~what:"WCFG begun not BUSY" f0 [ done_at 3, Op (1, 0x100, 0x1234) ];
  (* the status byte bits (A.4) *)
  let s_of ~what f want =
    f ();
    e.dirty <- true;
    let _, got = frame b [ 0x01 ] in
    expect_bytes b ~what:("S with " ^ what) got [ want ];
    e.busy <- 0;
    e.attn <- 0;
    e.op_rej <- 0;
    e.ill <- 0;
    e.state <- 0;
    Array.fill e.rx 0 3 0;
    e.dirty <- true
  in
  s_of ~what:"BUSY" (fun () -> e.busy <- 1) 0xC0;
  s_of ~what:"ATTN" (fun () -> e.attn <- 1) 0xA0;
  s_of ~what:"OP_REJ" (fun () -> e.op_rej <- 1) 0x90;
  s_of ~what:"ILL core 2" (fun () -> e.ill <- 4) 0x90;
  s_of ~what:"STATE 2" (fun () -> e.state <- 2) 0x88;
  s_of ~what:"STATE 3" (fun () -> e.state <- 3) 0x88;
  s_of ~what:"STATE 1" (fun () -> e.state <- 1) 0x80;
  s_of ~what:"RX core 0" (fun () -> e.rx.(0) <- 1) 0x81;
  s_of ~what:"RX core 1" (fun () -> e.rx.(1) <- 3) 0x82;
  s_of ~what:"RX core 2" (fun () -> e.rx.(2) <- 8) 0x84;
  e.halted <- 0;
  e.dirty <- true;
  ignore (frame b [ 0x10; 0x00 ] : int * int list);
  e.halted <- 7;
  e.dirty <- true;
  s_of ~what:"HIF_ERR PROG_REF" (fun () -> ()) 0x90;
  hifclr_all b;
  (* MARK refused at its action point (the recorder stops during the header): ACK 0xF8, 0x5A (RD-52), MARK_REF *)
  let f0, got = frame b ~at:[ done_at 1, fun () -> e.state <- 2 ] [ 0x07; 0x12; 0x34; 0x00 ] in
  expect_bytes b ~what:"MARK, recorder stops during the header" got [ 0x80; 0xF8; 0x5A; 0x5A ];
  expect_events b ~what:"MARK, recorder stops during the header" f0 [];
  e.state <- 0;
  e.dirty <- true;
  Check.check (read1 b 0x40 = 0x08) "frame HIF_ERR after MARK refused at its action point: 0x%02x" (read1 b 0x40);
  hifclr_all b;
  (* RD-65: MISO = S[7] from f0+3, and 0 from e+3 after CS_n rises in e: a NOP cut after 11 bits leaves bit 3 of the
     ACK 0xFE (1) on MISO *)
  let sc = schedule t8 ~nbits:11 [ 0x01; 0x00 ] in
  let misos = Array.make sc.len 0 in
  for x = 0 to sc.len - 1 do
    b.cs <- sc.s_cs.(x);
    b.sck <- sc.s_sck.(x);
    b.mosi <- sc.s_mosi.(x);
    misos.(x) <- tick b
  done;
  let cs_up = ref 0 in
  Array.iteri (fun x v -> if v = 1 && !cs_up = 0 then cs_up := x) sc.s_cs;
  Check.check (misos.(2) = 0 && misos.(3) = 1) "frame MISO in f0+2, f0+3: %d %d, expected 0 1 (S[7] from f0+3)" misos.(2)
    misos.(3);
  Check.check
    (misos.(!cs_up + 2) = 1 && misos.(!cs_up + 3) = 0)
    "frame MISO in e+2, e+3 after CS_n rises in e: %d %d, expected 1 0" misos.(!cs_up + 2) misos.(!cs_up + 3);
  (* reset inside a frame: the frame is lost, no OP, registers at reset values *)
  let sc = schedule t8 ~nbits:32 [ 0x51; 0x00; 0x12; 0x34 ] in
  let f0 = b.cycle in
  for x = 0 to (done_at 3 - 10) do
    b.cs <- sc.s_cs.(x);
    b.sck <- sc.s_sck.(x);
    b.mosi <- sc.s_mosi.(x);
    ignore (tick b : int)
  done;
  b.rst <- true;
  for x = done_at 3 - 9 to done_at 3 + 2 do
    b.cs <- sc.s_cs.(x);
    b.sck <- sc.s_sck.(x);
    b.mosi <- sc.s_mosi.(x);
    ignore (tick b : int)
  done;
  b.rst <- false;
  idle b 10;
  expect_events b ~what:"WREG with a reset before DL" f0 [];
  let _, got = frame b [ 0x01; 0x00 ] in
  expect_bytes b ~what:"NOP after a reset inside a frame" got [ 0x80; 0xFE ];
  (* P7 MISO clause: CS_n pad high and SCK pad low for 4 cycles -> MISO 0, in every idle cycle here *)
  let p7 = ref 0 in
  for _ = 1 to 40 do
    if tick b <> 0 then Check.check false "frame MISO <> 0 with CS_n high and SCK low" else incr p7
  done;
  Check.covered "frame: P7 idle cycles with MISO 0" !p7;
  idle b 20;
  Check.covered "frame: cycles compared with Ref" b.cycle
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group o7                                                                                          *)

let group_o7 variant =
  let b = fresh ?variant ~tag:"o7" () in
  (* the host procedure of §9.14: CS_n 1, SCK 0, MOSI 0; SCK 1; wait 8, read; 31 x (MOSI 1, wait 8, read; MOSI 0,
     wait 4); SCK 0 *)
  let walk () =
    b.cs <- 1;
    b.sck <- 0;
    b.mosi <- 0;
    for _ = 1 to 4 do
      ignore (tick b : int)
    done;
    b.sck <- 1;
    let bits = ref [] in
    let wait n =
      let v = ref 0 in
      for _ = 1 to n do
        v := tick b
      done;
      !v
    in
    bits := [ wait 8 ];
    for _ = 1 to 31 do
      b.mosi <- 1;
      bits := wait 8 :: !bits;
      b.mosi <- 0;
      ignore (wait 4 : int)
    done;
    b.sck <- 0;
    let after = wait 4 in
    List.fold_left (fun acc v -> (acc lsl 1) lor v) 0 (List.rev !bits), after
  in
  let id, after = walk () in
  Check.check (id = test_id) "o7 walk: 0x%08x, expected the design ID 0x%08x" id test_id;
  Check.check (after = 0) "o7 MISO 4 cycles after SCK falls: %d, expected 0" after;
  (* a partial walk, then a new ST: IDX starts at 0 again (first-ST rule) *)
  b.sck <- 1;
  for _ = 1 to 8 do
    ignore (tick b : int)
  done;
  for _ = 1 to 5 do
    b.mosi <- 1;
    for _ = 1 to 6 do
      ignore (tick b : int)
    done;
    b.mosi <- 0;
    for _ = 1 to 4 do
      ignore (tick b : int)
    done
  done;
  b.sck <- 0;
  for _ = 1 to 6 do
    ignore (tick b : int)
  done;
  let id2, _ = walk () in
  Check.check (id2 = test_id) "o7 second walk after a partial one: 0x%08x, expected 0x%08x" id2 test_id;
  (* latency: a MOSI rise applied in e gives the new bit at e+4 (§9.14); ID bits 31, 30 = 1, 0 *)
  b.sck <- 1;
  for _ = 1 to 8 do
    ignore (tick b : int)
  done;
  b.mosi <- 1;
  let seen = Array.init 6 (fun _ -> tick b) in
  Check.check
    (seen = [| 1; 1; 1; 1; 0; 0 |])
    "o7 MISO in e … e+5 after a MOSI rise in e: %s, expected 1 1 1 1 0 0"
    (String.concat " " (Array.to_list (Array.map string_of_int seen)));
  b.sck <- 0;
  b.mosi <- 0;
  idle b 20;
  (* a frame still works after O7 *)
  let _, got = frame b [ 0x01; 0x00 ] in
  expect_bytes b ~what:"NOP after O7" got [ 0x80; 0xFE ];
  Check.covered "o7: cycles compared with Ref" b.cycle
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group random                                                                                      *)

let legal_cmds =
  [ 0x01; 0x02; 0x03; 0x04; 0x05; 0x06; 0x07; 0x08; 0x10; 0x11; 0x12; 0x20; 0x21; 0x22; 0x23; 0x30; 0x31; 0x32; 0x33
  ; 0x40; 0x50; 0x51; 0x52; 0x53 ]
  @ List.filter is_xfer (List.init 64 (fun i -> 0x80 + (4 * i)))
;;

let random_frame rng =
  let pick l = List.nth l (Random.State.int rng (List.length l)) in
  let byte () = Random.State.int rng 256 in
  let c = if Random.State.int rng 10 = 0 then byte () else pick legal_cmds in
  let arg () =
    match c with
    | 0x04 -> pick [ 0x80; 0x9F; 0x01; 0x10; 0x00; 0x20; byte () ]
    | c when c >= 0x30 && c <= 0x33 -> if Random.State.bool rng then 1 + Random.State.int rng 6 else byte ()
    | 0x05 -> if Random.State.bool rng then Random.State.int rng 16 else byte ()
    | c when c >= 0x20 && c <= 0x23 -> if Random.State.int rng 4 = 0 then byte () else Random.State.int rng 64
    | c when is_xfer c -> Random.State.int rng 256
    | _ -> byte ()
  in
  let n = 1 + Random.State.int rng 8 in
  let bytes = c :: List.init n (fun _ -> arg ()) in
  let nbits = if Random.State.int rng 6 = 0 then Random.State.int rng (8 * List.length bytes) else 8 * List.length bytes in
  let d = 8 + Random.State.int rng 5 in
  let hi = 2 + Random.State.int rng (d - 3) in
  let tm = { d; hi; css = 8 + Random.State.int rng 5; csh = 4 + Random.State.int rng 4; csw = 8 + Random.State.int rng 12 } in
  bytes, nbits, tm
;;

let randomize_env rng b =
  let e = b.e in
  let r n = Random.State.int rng n in
  e.busy <- b2i (r 8 = 0);
  e.halted <- (if r 3 = 0 then r 8 else 7);
  e.ran <- (if r 3 = 0 then r 8 else 0);
  e.ill <- (if r 6 = 0 then r 8 else 0);
  e.op_rej <- b2i (r 6 = 0);
  e.attn <- b2i (r 6 = 0);
  for n = 0 to 2 do
    e.tx.(n) <- r 9;
    if r 2 = 0 then load_rx b n (List.init (r 9) (fun _ -> r 0x10000))
  done;
  e.state <- r 4;
  e.ovf <- r 2;
  e.cempty <- r 2;
  e.wcnt <- r 513;
  if r 4 = 0 then for ra = 0 to 63 do e.rmap.(ra) <- r 0x10000 done;
  e.dirty <- true
;;

let group_random variant =
  List.iter
    (fun seed ->
      let b = fresh ?variant ~tag:(Printf.sprintf "random seed %d" seed) () in
      let rng = Random.State.make [| seed; 7 |] in
      b.fifo <- true;
      b.recstub <- true;
      for a = 0 to 511 do
        b.e.mem.(a) <- Random.State.int rng 0x10000
      done;
      let n_ops = ref 0
      and n_loc = ref 0 in
      for f = 1 to 400 do
        if Random.State.int rng 3 = 0 then randomize_env rng b;
        if Random.State.int rng 40 = 0 then reset b (1 + Random.State.int rng 3);
        let bytes, nbits, tm = random_frame rng in
        (* sometimes a recorder or count change inside the frame *)
        let at =
          if Random.State.int rng 5 = 0
          then [ 10 + Random.State.int rng 200, fun () -> b.e.state <- Random.State.int rng 4 ]
          else []
        in
        let before = List.length b.log in
        ignore (frame b ~tm ~nbits ~at bytes : int * int list);
        let evs = List.filteri (fun i _ -> i < List.length b.log - before) b.log in
        List.iter
          (function
            | _, Op _ -> incr n_ops
            | _ -> incr n_loc)
          evs;
        ignore f
      done;
      idle b 20;
      Check.covered (Printf.sprintf "random seed %d: OPs issued" seed) !n_ops;
      Check.covered (Printf.sprintf "random seed %d: local actions" seed) !n_loc;
      Check.covered (Printf.sprintf "random seed %d: cycles compared with Ref" seed) b.cycle)
    [ 1; 2; 3 ]
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group chip3: the W4-H chip through its pads                                                       *)

type chip =
  { c : sim
  ; mutable low : int (* ui_in[4:0] *)
  ; mutable uio_in : int
  ; mutable cyc : int
  }

let chip_drive t ~sck ~cs ~mosi =
  set t.c "ui_in" 8 ((sck lsl 7) lor (cs lsl 6) lor (mosi lsl 5) lor (t.low land 0x1F));
  set t.c "uio_in" 8 t.uio_in
;;

let chip_tick ?(sck = 0) ?(cs = 1) ?(mosi = 0) t =
  chip_drive t ~sck ~cs ~mosi;
  before t.c;
  let miso = (get t.c "uo_out" lsr 7) land 1 in
  edge t.c;
  t.cyc <- t.cyc + 1;
  miso
;;

(* rst_n low for n cycles (Cyclesim.reset, as test_chip.ml), then the two release edges: the next cycle is R *)
let chip_reset t n =
  set t.c "rst_n" 1 0;
  for _ = 1 to n do
    chip_drive t ~sck:0 ~cs:1 ~mosi:0;
    Cyclesim.reset t.c.sim;
    Cyclesim.cycle_after_clock_edge t.c.sim
  done;
  set t.c "rst_n" 1 1;
  for _ = 1 to 2 do
    ignore (chip_tick t : int)
  done;
  t.cyc <- 0
;;

let chip_frame t bytes =
  let nbits = 8 * List.length bytes in
  let sc = schedule t8 ~nbits bytes in
  let samples = Array.make nbits 0 in
  let ri = ref 0 in
  for x = 0 to sc.len - 1 do
    let miso = chip_tick t ~sck:sc.s_sck.(x) ~cs:sc.s_cs.(x) ~mosi:sc.s_mosi.(x) in
    if !ri < nbits && sc.rises.(!ri) = x
    then (
      samples.(!ri) <- miso;
      incr ri)
  done;
  bytes_of_bits ~nbits samples
;;

let chip_read t ra n =
  let got = chip_frame t ([ 0x02; ra; 0 ] @ List.init (2 * n) (fun _ -> 0)) in
  words_of got ~from:3 n
;;

let w4h_names =
  List.map
    (fun n -> "hif_" ^ n)
    [ "cs1"; "cs1_cpl"; "cs_s"; "cs_s_cpl"; "cs_p"; "cs_p_cpl"; "sck1"; "sck_s"; "sck_p"; "mosi1"; "mosi_s"; "mosi_p"
    ; "bitc"; "bytec"; "par"; "sh"; "misosh"; "busyf"; "cmd"; "ign"; "ref"; "addr"; "past"; "hi"; "hold"; "snap"; "rxl"
    ; "txl"; "pop_pend"; "pop_cnt"; "pop_core"; "err"; "crc"; "crc_cpl"; "rec_cfg0"; "rec_cfg0_cpl"; "rec_cfg1"
    ; "o7_idx"; "o7_out" ]
  @ [ "chip_sync1"; "chip_sync2"; "chip_m"; "rec_state_q"; "rec_ovf_q"; "rec_nwv"; "rec_wcnt_q"; "trc_word"; "trc_left" ]
;;

let group_chip3 () =
  let t =
    { c = make ~tag:"chip3" ~inputs:[ "rst_n"; "ui_in"; "uio_in" ] (Chip.circuit Chip.Config.sim); low = 0; uio_in = 0; cyc = 0 }
  in
  let rng = Random.State.make [| 23 |] in
  List.iter
    (fun nm ->
      let k = List.length (Lookup.find t.c.sim nm) in
      Check.check (k = 1) "chip3: %d signals named %s, expected exactly 1" k nm)
    w4h_names;
  chip_reset t 3;
  (* pad to chip_m in 2 cycles; V(R) = V(R+1) = 0 (tape §9.6); no mask while every select is 0 *)
  let hist = Array.make 40 0 in
  for k = 0 to 39 do
    t.low <- Random.State.int rng 32;
    t.uio_in <- Random.State.int rng 256;
    hist.(k) <- (t.uio_in lsl 5) lor t.low;
    chip_drive t ~sck:0 ~cs:1 ~mosi:(Random.State.int rng 2);
    before t.c;
    let want = if k < 2 then 0 else hist.(k - 2) in
    let got = node_v t.c "chip_m" in
    Check.check (got = want) "chip3 R+%d: chip_m 0x%04x, expected 0x%04x (the pads of R+%d)" k got want (k - 2);
    Check.check (get t.c "uo_out" = 0) "chip3 R+%d: uo_out 0x%02x with CS_n high, SCK low" k (get t.c "uo_out");
    edge t.c;
    t.cyc <- t.cyc + 1
  done;
  t.low <- 0;
  t.uio_in <- 0;
  (* the pads above change all 13 bits of M in every cycle: a pin record per cycle fills the 12-word FF queue faster
     than the one SRAM write per cycle empties it, the first refused bundle ends the STREAM tape with OVERFLOW (tape §8
     L878, L457 L7): STATE 2, OVF, S.RECSTOP (isa A.4 L10235) from the first NOP on; nothing drains (TRACE_EN = 0) *)
  (* S during the scrub (BUSY, RECSTOP) *)
  let got = chip_frame t [ 0x01; 0x00 ] in
  Check.check (got = [ 0xC8; 0xFE ]) "chip3 NOP during the scrub: [%s], expected [c8 fe]" (show_bytes got);
  while t.cyc < 300 do
    ignore (chip_tick t : int)
  done;
  let got = chip_frame t [ 0x01; 0x00 ] in
  Check.check (got = [ 0x88; 0xFE ]) "chip3 NOP after the scrub: [%s], expected [88 fe]" (show_bytes got);
  let w = chip_read t 0x38 4 in
  Check.check
    (w = [ (R.Design_id.value lsr 16) land 0xFFFF; R.Design_id.value land 0xFFFF; Params.param_word p0; Params.param2_word p0 ])
    "chip3 READ 0x38-0x3B: [%s]" (show_words w);
  let w = chip_read t 0x40 6 in
  Check.check (w = [ 0; 0xFFFF; 0x6; 0; 0x0F14; 0 ]) "chip3 READ 0x40-0x45 after reset: [%s]" (show_words w);
  (* the recorder (W6-A2, hw/README.md 20, 22): RECCLOSE refused with no tape recording (BOOT_REF, isa L10543,
     L10723); ARM refused while the chain holds words; the trace port enabled and mapped (RECCFG W = 2, k_trace 0;
     FRAME, TRACE[0], TRACE[1] on uo_out[0..2]) drains it (tape §16 item 4, A.13.1); ARM accepted (-> 1, OVF 0);
     RECCLOSE 1 -> 3 *)
  let got = chip_frame t [ 0x08; 0x00 ] in
  Check.check (got = [ 0x88; 0x00 ]) "chip3 RECCLOSE in state 2: [%s]" (show_bytes got);
  Check.check (chip_read t 0x42 1 = [ 0x6 ]) "chip3 REC_STAT after RECCLOSE: [%s]" (show_words (chip_read t 0x42 1));
  let got = chip_frame t [ 0x06; 0x00 ] in
  Check.check (got = [ 0x98; 0x00 ]) "chip3 ARM with CHAIN_EMPTY 0: [%s]" (show_bytes got);
  Check.check (chip_read t 0x40 1 = [ 0x14 ]) "chip3 HIF_ERR after ARM refused: [%s]" (show_words (chip_read t 0x40 1));
  ignore (chip_frame t [ 0x04; 0x14 ] : int list);
  ignore (chip_frame t [ 0x05; 0x0F; 0x03; 0x00; 0x00 ] : int list);
  ignore (chip_frame t [ 0x23; 0x00; 0x46; 0x0F ] : int list);
  let rec drain n =
    let st = List.hd (chip_read t 0x42 1) in
    if st land 8 <> 0 || n = 0 then st else drain (n - 1)
  in
  let st = drain 100 in
  Check.check (st = 0xE) "chip3 REC_STAT after the drain: 0x%x, expected 0xe (bound: 100 reads)" st;
  let got = chip_frame t [ 0x06; 0x00 ] in
  Check.check (got = [ 0x88; 0xF9 ]) "chip3 ARM with CHAIN_EMPTY 1: [%s]" (show_bytes got);
  Check.check (chip_read t 0x42 1 = [ 0x1 ]) "chip3 REC_STAT after ARM: [%s]" (show_words (chip_read t 0x42 1));
  ignore (chip_frame t [ 0x08 ] : int list);
  Check.check (chip_read t 0x42 1 = [ 0xB ]) "chip3 REC_STAT after RECCLOSE in BOOT: [%s]" (show_words (chip_read t 0x42 1));
  (* RDBOOT of the BOOT tape: word 0 is the ARM record's word 0, 0xE400 with no pair (tape §5.7); 0 from REC_WCNT on *)
  let n = List.hd (chip_read t 0x43 1) in
  Check.check (n >= 9 && n <= 512) "chip3 REC_WCNT %d after RECCLOSE in BOOT (9 start words at least)" n;
  let got = chip_frame t [ 0x03; 0x00; 0x00; 0x00; 0x00; 0x00 ] in
  Check.check (words_of got ~from:4 1 = [ 0xE400 ]) "chip3 RDBOOT A = 0: [%s]" (show_words (words_of got ~from:4 1));
  let got = chip_frame t ([ 0x03; (n lsr 8) land 0xFF; n land 0xFF; 0x00 ] @ List.init 4 (fun _ -> 0)) in
  Check.check
    (words_of got ~from:4 2 = [ 0; 0 ])
    "chip3 RDBOOT A = REC_WCNT %d: [%s]" n (show_words (words_of got ~from:4 2));
  (* WPROG + HIF_CRC; WREG X of core 0 read back; no OP rejected *)
  ignore (chip_frame t [ 0x10; 0x00; 0x25; 0x00 ] : int list);
  Check.check (chip_read t 0x41 1 = [ 0x7DD3 ]) "chip3 HIF_CRC after WPROG: [%s]" (show_words (chip_read t 0x41 1));
  ignore (chip_frame t [ 0x50; 0x00; 0x12; 0x34 ] : int list);
  Check.check (chip_read t 0x02 1 = [ 0x1234 ]) "chip3 core 0 X after WREG: [%s]" (show_words (chip_read t 0x02 1));
  (* WCFG of the chip unit: uio[0..3] select 13 (ATTN, OE = NOT LISTEN): uio_oe = 0x0f *)
  ignore (chip_frame t [ 0x23; 0x03; 0xDD; 0xDD ] : int list);
  for _ = 1 to 4 do
    ignore (chip_tick t : int)
  done;
  chip_drive t ~sck:0 ~cs:1 ~mosi:0;
  before t.c;
  Check.check (get t.c "uio_oe" = 0x0F) "chip3 uio_oe after WCFG uio selects 13: 0x%02x, expected 0x0f" (get t.c "uio_oe");
  edge t.c;
  (* XFER push into core 0's TX FIFO: FIFO_CNT TX = 1 *)
  ignore (chip_frame t [ 0x8C; 0x01; 0xBE; 0xEF ] : int list);
  Check.check (chip_read t 0x08 1 = [ 0x0001 ]) "chip3 core 0 FIFO_CNT after XFER: [%s]" (show_words (chip_read t 0x08 1));
  Check.check (chip_read t 0x31 1 = [ 0 ]) "chip3 CHIP_STAT (OP_REJ) after the writes: [%s]" (show_words (chip_read t 0x31 1));
  (* CTRL START core 0: RAN (CORE_STAT[3]) *)
  ignore (chip_frame t [ 0x30; 0x01 ] : int list);
  let w = List.hd (chip_read t 0x00 1) in
  Check.check (w land 0x8 <> 0) "chip3 CORE_STAT of core 0 after START: 0x%04x, RAN expected" w
;;

(* ------------------------------------------------------------------------------------------------ *)
(* W7-R2 (hw/README.md section 25): RDBOOT is accepted only while REC_STAT.STATE = 3 and CHAIN_EMPTY = 1 (isa A.6.14
   L10555-10556 as amended by design v1 §13 S82, L735; restated in A.5 L10255, A.7 L10570, A.11 H3 L10843, tape §8.5
   L995, §8.6 L1044, TA45 L1837). The refusal is evaluated in the cycle byte 0 completes, from the inputs of that
   cycle, and governs the whole frame (A.3.3 L10200-10201); a refused RDBOOT answers ACK 0x00 and MISO 0x00 to the end
   of the frame and sets no HIF_ERR bit (A.6.14, A.3.2, A.7); only an accepted RDBOOT reads the record SRAM (A.11 H3).
   CHAIN_EMPTY in BOOT (A.9 L10696, tape §9.2 L1093-1097): the tape is closed and every word of it is in the SRAM. The
   closing words are written after the end cycle e (tape §8.3 L908-918): OVERFLOW 2 + CHECKPOINT 3 + TAPE_END 2 after
   an overflow, CHECKPOINT 3 + TAPE_END 2 after RECCLOSE; TAPE_END word 0 = 0xF000 | reason (00 RECCLOSE, 01
   overflow), word 1 = its interval, 0 after OVERFLOW (tape §5 L666, L676, §8.3 L910-911). *)

(* group rdbce: host_if alone, the recorder inputs driven by the test. Cases (a)-(g) are listed in
   docs/plans/w7-r2/README.md with their expected values. *)
let group_rdbce variant =
  let b = fresh ?variant ~tag:"rdbce" () in
  let e = b.e in
  for a = 0 to 511 do
    e.mem.(a) <- (a * 0x0F1) lxor 0x8001
  done;
  e.wcnt <- 5;
  e.dirty <- true;
  let a0 = 1
  and n = 3 in
  let bytes = [ 0x03; a0 lsr 8; a0 land 0xFF; 0x00 ] @ List.init (2 * n) (fun _ -> 0) in
  (* byte 0 completes in f0 + 66 at this timing (done_at) *)
  let d = done_at 0 in
  let n_cases = ref 0 in
  let case ~what ~st ~ce ?(at = []) accept =
    hifclr_all b;
    e.state <- st;
    e.cempty <- ce;
    e.dirty <- true;
    let s = ref_status ~err:0 e in
    let want =
      if accept
      then
        [ s; 0xFC; 0x5A; 0x5A ]
        @ List.concat_map
            (fun j ->
              let w = e.mem.(a0 + j) in
              [ (w lsr 8) land 0xFF; w land 0xFF ])
            (List.init n Fun.id)
      else s :: List.init (List.length bytes - 1) (fun _ -> 0x00)
    in
    let r0 = b.rdb_n
    and m0 = b.mism in
    let f0, got = frame b ~at bytes in
    let what = Printf.sprintf "%s (STATE %d, CHAIN_EMPTY %d at the CS_n fall)" what st ce in
    expect_bytes b ~what got want;
    expect_events b ~what f0 [];
    (* the 4 + 2n byte frame launches words at bytes 3, 5, ..., 2n + 3 (n + 1 launches), all below REC_WCNT here *)
    let reads = b.rdb_n - r0
    and want_reads = if accept then n + 1 else 0 in
    Check.check (reads = want_reads) "rdbce %s: %d record-SRAM reads (rdb_req), expected %d" what reads want_reads;
    let err = read1 b 0x40 in
    Check.check (err = 0) "rdbce %s: HIF_ERR 0x%02x after the frame, expected 0" what err;
    Printf.printf "   rdbce %-110s literal %s, Ref mismatches in the frame %d\n%!" what
      (if got = want && reads = want_reads && err = 0 then "ok" else "WRONG")
      (b.mism - m0);
    incr n_cases
  in
  case ~what:"(a) closed tape, closing words not all in the SRAM: refused" ~st:3 ~ce:0 false;
  case ~what:"(b) closed tape, every word in the SRAM: accepted" ~st:3 ~ce:1 true;
  List.iter
    (fun st -> List.iter (fun ce -> case ~what:"(c) STATE not 3: refused" ~st ~ce false) [ 0; 1 ])
    [ 0; 1; 2 ];
  case ~what:"(d) CHAIN_EMPTY 0 -> 1 in the byte-0 cycle: accepted" ~st:3 ~ce:0
    ~at:[ (d, fun () -> e.cempty <- 1) ] true;
  case ~what:"(e) CHAIN_EMPTY 0 -> 1 one cycle after the byte-0 cycle: refused" ~st:3 ~ce:0
    ~at:[ (d + 1, fun () -> e.cempty <- 1) ] false;
  case ~what:"(f) CHAIN_EMPTY 1 -> 0 one cycle after the byte-0 cycle (the decision governs the frame): accepted"
    ~st:3 ~ce:1 ~at:[ (d + 1, fun () -> e.cempty <- 0) ] true;
  case ~what:"(g) CHAIN_EMPTY 1 -> 0 in the byte-0 cycle: refused" ~st:3 ~ce:1
    ~at:[ (d, fun () -> e.cempty <- 0) ] false;
  case ~what:"(h) STATE 3 -> 2 in the byte-0 cycle, CHAIN_EMPTY 1: refused" ~st:3 ~ce:1
    ~at:[ (d, fun () -> e.state <- 2) ] false;
  Check.covered "rdbce: RDBOOT frames with literal expectations" !n_cases;
  Check.covered "rdbce: cycles compared with Ref" b.cycle
;;

(* group chiprdb: the product chip (Chip.Config.sim, the recorder of hw/README.md 20 and 22) through its pads only. The
   expected acceptance of an RDBOOT whose byte 0 completes in cycle d is the rule above: accepted iff REC_STAT.STATE =
   3 in d and no word of the tape is still to be written into the SRAM from d on (rec_wen = 0 in every cycle >= d of
   the run, which ends at least 200 cycles after the last write). Stimulus per closing kind: ovq (all 13 pins of M
   change in every cycle from b+100: two LONG_PIN words a cycle fill the 12-word FF queue, the first refused bundle is
   the overflow, tape §8.4), full (one pin changes every 2 cycles from b+100: one SHORT_PIN word per 2 cycles until
   the SRAM is full, tape §8.5 L990-991), close (RECCLOSE of the BOOT tape with words in the FF queue). A probe run
   without the RDBOOT frame gives s3 (the first cycle with REC_STAT.STATE = 3) and L (the cycle the last closing word is
   written); the run with the RDBOOT frame must reproduce both. *)

let rd_max = 20000

type rrun =
  { t : chip
  ; mutable pins : int -> int (* absolute cycle -> M = {uio_in, ui_in[4:0]} *)
  ; sigs : Cyclesim.Traced.internal_signal array (* rec_wen rec_din rec_addr rec_ren rec_state_q hif_bdone *)
  ; tr : int array array (* tr.(k).(cycle) = value of sigs.(k) in that cycle *)
  }

let rd_names = [| "rec_wen"; "rec_din"; "rec_addr"; "rec_ren"; "rec_state_q"; "hif_bdone" |]
let k_wen = 0
and k_din = 1
and k_addr = 2
and k_ren = 3
and k_st = 4
and k_bd = 5

let rtick ?(sck = 0) ?(cs = 1) ?(mosi = 0) r =
  let m = r.pins r.t.cyc in
  r.t.low <- m land 0x1F;
  r.t.uio_in <- (m lsr 5) land 0xFF;
  chip_drive r.t ~sck ~cs ~mosi;
  before r.t.c;
  let c = r.t.cyc in
  if c >= rd_max then Check.check false "chiprdb: run longer than %d cycles (bound)" rd_max;
  if c < rd_max
  then
    Array.iteri
      (fun k s ->
        r.tr.(k).(c)
        <- (match Lookup.read_signal r.t.c.sim s with
            | Some v -> v
            | None -> -1))
      r.sigs;
  let miso = (get r.t.c "uo_out" lsr 7) land 1 in
  edge r.t.c;
  r.t.cyc <- c + 1;
  miso
;;

let ridle_until r c =
  while r.t.cyc < c do
    ignore (rtick r : int)
  done
;;

(* a frame from the current cycle; returns (f0, MISO bytes) *)
let rframe r bytes =
  let nbits = 8 * List.length bytes in
  let sc = schedule t8 ~nbits bytes in
  let samples = Array.make nbits 0 in
  let ri = ref 0 in
  let f0 = r.t.cyc in
  for x = 0 to sc.len - 1 do
    let miso = rtick r ~sck:sc.s_sck.(x) ~cs:sc.s_cs.(x) ~mosi:sc.s_mosi.(x) in
    if !ri < nbits && sc.rises.(!ri) = x
    then (
      samples.(!ri) <- miso;
      incr ri)
  done;
  f0, bytes_of_bits ~nbits samples
;;

let rread r ra n = words_of (snd (rframe r ([ 0x02; ra; 0 ] @ List.init (2 * n) (fun _ -> 0)))) ~from:3 n

(* reset, then the STREAM tape closed and drained with static pins (A.13.1 order of A.11 H3: RECCLOSE, RECCFG
   TRACE_EN W = 2 k_trace = 0, WCFG OSEL_UO_A, wait for CHAIN_EMPTY), then ARM; [checks] adds the case (c) frames:
   RDBOOT in STATE 0 / CHAIN_EMPTY 0, STATE 2 / CHAIN_EMPTY 0, STATE 2 / CHAIN_EMPTY 1, STATE 1 / CHAIN_EMPTY 0, each
   with REC_STAT read before and after. Returns b, the ARM action cycle. *)
let rprefix ?(checks = false) r =
  r.pins <- (fun _ -> 0);
  r.t.low <- 0;
  r.t.uio_in <- 0;
  Array.iter (fun a -> Array.fill a 0 rd_max 0) r.tr;
  chip_reset r.t 3;
  ridle_until r 300;
  let c_case ~what ~want_stat =
    let s0 = List.hd (rread r 0x42 1) in
    Check.check (s0 = want_stat) "chiprdb (c) %s: REC_STAT 0x%x before the RDBOOT, expected 0x%x" what s0 want_stat;
    let f0, got = rframe r [ 0x03; 0x00; 0x00; 0x00; 0x00; 0x00 ] in
    let f1 = r.t.cyc in
    Check.check (List.tl got = [ 0; 0; 0; 0; 0 ]) "chiprdb (c) %s: RDBOOT refused expected, MISO bytes [%s]" what
      (show_bytes got);
    let reads = ref 0 in
    for c = f0 to f1 - 1 do
      if r.tr.(k_ren).(c) = 1 then incr reads
    done;
    Check.check (!reads = 0) "chiprdb (c) %s: %d record-SRAM reads in the refused RDBOOT frame" what !reads;
    let s1 = List.hd (rread r 0x42 1) in
    Check.check (s1 = want_stat) "chiprdb (c) %s: REC_STAT 0x%x after the RDBOOT, expected 0x%x" what s1 want_stat
  in
  if checks then c_case ~what:"STATE 0, CHAIN_EMPTY 0 (STREAM recording, trace port off)" ~want_stat:0x0;
  let _, got = rframe r [ 0x08 ] in
  ignore got;
  if checks then c_case ~what:"STATE 2, CHAIN_EMPTY 0 (STREAM closed, not drained)" ~want_stat:0x2;
  ignore (rframe r [ 0x05; 0x0F; 0x03; 0x00; 0x00 ] : int * int list);
  ignore (rframe r [ 0x23; 0x00; 0x46; 0x0F ] : int * int list);
  let rec drain n =
    let st = List.hd (rread r 0x42 1) in
    if st land 8 <> 0 || n = 0 then st else drain (n - 1)
  in
  let st = drain 100 in
  Check.check (st = 0xA) "chiprdb: REC_STAT after the STREAM drain 0x%x, expected 0xa (bound: 100 reads)" st;
  if checks then c_case ~what:"STATE 2, CHAIN_EMPTY 1 (STREAM closed and drained)" ~want_stat:0xA;
  let f0, _ = rframe r [ 0x06 ] in
  let b = f0 + done_at 0 in
  Check.check (r.tr.(k_st).(b + 1) = 1) "chiprdb: STATE %d after the ARM of cycle %d, expected 1" r.tr.(k_st).(b + 1) b;
  if checks
  then (
    c_case ~what:"STATE 1, CHAIN_EMPTY 0 (BOOT recording)" ~want_stat:0x1;
    let err = List.hd (rread r 0x40 1) in
    Check.check (err = 0) "chiprdb (c): HIF_ERR 0x%x at the end, expected 0" err);
  b
;;

(* s3, L and the number of SRAM writes in [s3, L] of the trace up to cycle [upto] *)
let rclose_points r ~from ~upto =
  let s3 = ref (-1)
  and l = ref (-1) in
  for c = from to upto - 1 do
    if !s3 < 0 && r.tr.(k_st).(c) = 3 then s3 := c;
    if r.tr.(k_wen).(c) = 1 then l := c
  done;
  let nw = ref 0 in
  if !s3 >= 0 then
    for c = !s3 to max !s3 !l do
      if r.tr.(k_wen).(c) = 1 then incr nw
    done;
  !s3, !l, !nw
;;

let group_chiprdb () =
  let t =
    { c = make ~tag:"chiprdb" ~inputs:[ "rst_n"; "ui_in"; "uio_in" ] (Chip.circuit Chip.Config.sim)
    ; low = 0
    ; uio_in = 0
    ; cyc = 0 }
  in
  let sigs =
    Array.map
      (fun nm ->
        match Lookup.find t.c.sim nm with
        | [ s ] -> s
        | l ->
          Check.check false "chiprdb: %d signals named %s, expected exactly 1" (List.length l) nm;
          Check.finish ())
      rd_names
  in
  let r = { t; pins = (fun _ -> 0); sigs; tr = Array.map (fun _ -> Array.make rd_max 0) rd_names } in
  (* (c) at chip level *)
  ignore (rprefix ~checks:true r : int);
  (* the overflow kinds: probe, then RDBOOT with byte 0 completing at d around both ends of the window [s3, L] *)
  let overflow_kind ~name ~pins ~span ~wcnt_ok =
    let b = rprefix r in
    r.pins <- pins b;
    let fin = b + 100 + span in
    ridle_until r fin;
    let s3, l, nw = rclose_points r ~from:b ~upto:fin in
    if s3 < 0 || l < 0
    then (
      Check.check false "chiprdb %s probe: no STATE 3 or no SRAM write after the ARM of cycle %d" name b;
      Check.finish ());
    Check.check (s3 > b && l >= s3 && l + 200 <= fin) "chiprdb %s probe: s3 = %d, L = %d, run end %d (b = %d)" name s3 l
      fin b;
    let stat = List.hd (rread r 0x42 1)
    and wc = List.hd (rread r 0x43 1) in
    Check.check (stat = 0xF) "chiprdb %s probe: REC_STAT 0x%x after the overflow, expected 0xf" name stat;
    Check.check (wcnt_ok wc) "chiprdb %s probe: REC_WCNT %d (stimulus kind not reached)" name wc;
    Check.check (nw >= 7) "chiprdb %s probe: %d SRAM writes from s3 to L, expected >= 7 closing words" name nw;
    let prev_w = ref (-1) in
    for c = s3 to l - 1 do
      if r.tr.(k_wen).(c) = 1 then prev_w := c
    done;
    Check.check
      (!prev_w >= 0 && r.tr.(k_din).(!prev_w) = 0xF001 && r.tr.(k_din).(l) = 0 && r.tr.(k_addr).(l) = wc - 1)
      "chiprdb %s probe: the last two words written (cycles %d, %d) are 0x%04x 0x%04x at address %d, expected TAPE_END \
       0xF001 0x0000 at REC_WCNT - 1 = %d"
      name !prev_w l
      (if !prev_w >= 0 then r.tr.(k_din).(!prev_w) else -1)
      r.tr.(k_din).(l) r.tr.(k_addr).(l) (wc - 1);
    Printf.printf "   %s probe: b %d, s3 %d (b+%d), L %d (s3+%d), writes s3..L %d, REC_WCNT %d\n%!" name b s3 (s3 - b) l
      (l - s3) nw wc;
    let ds = List.sort_uniq compare [ s3 - 1; s3; s3 + 1; l - 1; l; l + 1; l + 2 ] in
    let n_acc = ref 0
    and n_ref3 = ref 0 in
    List.iter
      (fun d ->
        let b' = rprefix r in
        Check.check (b' = b) "chiprdb %s d = %d: ARM in cycle %d, probe %d (not deterministic)" name d b' b;
        r.pins <- pins b;
        ridle_until r (d - done_at 0);
        let a = wc - 2 in
        let f0, got = rframe r [ 0x03; a lsr 8; a land 0xFF; 0x00; 0; 0; 0; 0 ] in
        let f1 = r.t.cyc in
        ridle_until r fin;
        let s3', l', _ = rclose_points r ~from:b ~upto:fin in
        Check.check (s3' = s3 && l' = l) "chiprdb %s d = %d: s3 %d, L %d, probe %d, %d" name d s3' l' s3 l;
        Check.check (r.tr.(k_bd).(d) = 1 && f0 + done_at 0 = d) "chiprdb %s d = %d: byte 0 not completed in d (bench)"
          name d;
        let later_write = ref false in
        for c = d to fin - 1 do
          if r.tr.(k_wen).(c) = 1 then later_write := true
        done;
        let st_d = r.tr.(k_st).(d) in
        let accept = st_d = 3 && not !later_write in
        Check.check (accept = (d >= l + 1)) "chiprdb %s d = %d: rule and window disagree (bench)" name d;
        let reads = ref 0 in
        for c = f0 to f1 - 1 do
          if r.tr.(k_ren).(c) = 1 then incr reads
        done;
        let what =
          Printf.sprintf "%s d = %d (s3%+d, L%+d; STATE %d in d; %s)" name d (d - s3) (d - l) st_d
            (if accept then "accepted" else "refused")
        in
        if accept
        then (
          incr n_acc;
          Check.check (List.tl got = [ 0xFC; 0x5A; 0x5A; 0xF0; 0x01; 0x00; 0x00 ])
            "chiprdb %s: MISO bytes [%s], expected [.. fc 5a 5a f0 01 00 00]" what (show_bytes got);
          Check.check (!reads = 2) "chiprdb %s: %d record-SRAM reads, expected 2" what !reads)
        else (
          if st_d = 3 then incr n_ref3;
          Check.check (List.tl got = [ 0; 0; 0; 0; 0; 0; 0 ]) "chiprdb %s: MISO bytes [%s], expected [.. 00 00 00 00 00 00 00]"
            what (show_bytes got);
          Check.check (!reads = 0) "chiprdb %s: %d record-SRAM reads, expected 0" what !reads);
        let err = List.hd (rread r 0x40 1) in
        Check.check (err = 0) "chiprdb %s: HIF_ERR 0x%x after the frames, expected 0" what err)
      ds;
    Check.covered (Printf.sprintf "chiprdb %s: accepted RDBOOT just after L" name) !n_acc;
    Check.covered (Printf.sprintf "chiprdb %s: refused RDBOOT in STATE 3 with words to write" name) !n_ref3
  in
  overflow_kind ~name:"ovq"
    ~pins:(fun b c -> if c >= b + 100 && c land 1 = 0 then 0x1FFF else 0)
    ~span:400
    ~wcnt_ok:(fun wc -> wc < 200);
  overflow_kind ~name:"full"
    ~pins:(fun b c -> if c >= b + 100 && (c - b) / 2 land 1 = 1 then 1 else 0)
    ~span:2400
    ~wcnt_ok:(fun wc -> wc >= 500 && wc <= 512);
  (* close: M changes in all 13 pins in each of the 9 cycles before the RECCLOSE action cycle a (words in the FF queue
     at a), then the earliest RDBOOT an A.2.2 host can send (next frame right after the RECCLOSE frame, t_CSW = 8) *)
  let b = rprefix r in
  let f0c = b + 200 in
  let a = f0c + done_at 0 in
  r.pins <- (fun c -> if c >= a - 9 && c < a && c land 1 = 0 then 0x1FFF else 0);
  ridle_until r f0c;
  ignore (rframe r [ 0x08 ] : int * int list);
  let f0, got = rframe r [ 0x03; 0x00; 0x00; 0x00; 0; 0 ] in
  let f1 = r.t.cyc in
  let d = f0 + done_at 0 in
  let fin = f1 + 200 in
  ridle_until r fin;
  let s3, l, nw = rclose_points r ~from:b ~upto:fin in
  if s3 < 0 || l < 0
  then (
    Check.check false "chiprdb close: no STATE 3 or no SRAM write after the ARM of cycle %d" b;
    Check.finish ());
  let wc = List.hd (rread r 0x43 1) in
  let prev_w = ref (-1) in
  for c = max 0 s3 to l - 1 do
    if r.tr.(k_wen).(c) = 1 then prev_w := c
  done;
  Check.check (s3 > a - 1 && nw >= 5) "chiprdb close: s3 %d, a %d, %d writes from s3 to L %d (>= 5 closing words)" s3 a nw
    l;
  Check.check
    (!prev_w >= 0 && r.tr.(k_din).(!prev_w) = 0xF000 && r.tr.(k_addr).(l) = wc - 1)
    "chiprdb close: TAPE_END word 0 0x%04x (expected 0xF000), last address %d (expected REC_WCNT - 1 = %d)"
    (if !prev_w >= 0 then r.tr.(k_din).(!prev_w) else -1)
    r.tr.(k_addr).(l) (wc - 1);
  let later_write = ref false in
  for c = d to fin - 1 do
    if r.tr.(k_wen).(c) = 1 then later_write := true
  done;
  let accept = r.tr.(k_st).(d) = 3 && not !later_write in
  Printf.printf "   close: a %d, s3 %d, L %d (a+%d), earliest RDBOOT byte 0 d %d (L+%d), REC_WCNT %d, %s\n%!" a s3 l (l - a)
    d (d - l) wc (if accept then "accepted" else "refused");
  Check.check accept "chiprdb close: the earliest A.2.2 RDBOOT after RECCLOSE (d = %d, L = %d) expected accepted" d l;
  let reads = ref 0 in
  for c = f0 to f1 - 1 do
    if r.tr.(k_ren).(c) = 1 then incr reads
  done;
  (* the 6-byte frame launches words 0 and 1 (bytes 3 and 5), both below REC_WCNT: 2 reads *)
  Check.check (List.tl got = [ 0xFC; 0x5A; 0x5A; 0xE4; 0x00 ] && !reads = 2)
    "chiprdb close: RDBOOT A = 0 MISO bytes [%s] (expected [.. fc 5a 5a e4 00], the ARM record word 0), %d reads \
     (expected 2)"
    (show_bytes got) !reads
;;

(* ------------------------------------------------------------------------------------------------ *)

let () =
  let groups = [ "cmds"; "xfer"; "regs"; "frame"; "o7"; "random"; "chip3"; "rdbce"; "chiprdb" ] in
  let usage () =
    Printf.eprintf "usage: test_host_if.exe (%s) [good|VARIANT]\n" (String.concat "|" groups);
    exit 2
  in
  let g, v =
    match Sys.argv with
    | [| _; g |] -> g, None
    | [| _; g; "good" |] -> g, None
    | [| _; g; v |] -> g, Some v
    | _ -> usage ()
  in
  if not (List.mem g groups) then usage ();
  let variant =
    match v with
    | None -> None
    | Some _ when g = "chip3" || g = "chiprdb" -> usage ()
    | Some v ->
      (match List.assoc_opt v Host_if.Variant.planted with
       | Some x -> Some x
       | None -> usage ())
  in
  Check.start (Printf.sprintf "host_if/%s/%s" g (Option.value v ~default:"good"));
  (match g with
   | "cmds" -> group_cmds variant
   | "xfer" -> group_xfer variant
   | "regs" -> group_regs variant
   | "frame" -> group_frame variant
   | "o7" -> group_o7 variant
   | "random" -> group_random variant
   | "rdbce" -> group_rdbce variant
   | "chiprdb" -> group_chiprdb ()
   | _ -> group_chip3 ());
  Check.finish ()
;;
