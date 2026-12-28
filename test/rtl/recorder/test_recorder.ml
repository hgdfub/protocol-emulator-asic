(* W6-A1 (role 甲, 2026-12-01): V1 Cyclesim tests of the recorder core (hw/rtl/recorder.ml), written from
   docs/specs/tape.md (sha256 prefix cc8eacd6c777028a; line numbers below are its lines) §4-§9 and the contract of
   hw/README.md section 20, before the implementation existed (red run: the stated bad implementation
   docs/plans/w6-a1/bad-impl/recorder.ml). Readings: RD-108 (a RECCFG in cycle a acts from a+1; the PAIR decision
   of a uses the value being written), RD-109 (closing words enter the FF queue from e on, as many per cycle as the
   queue has free entries at the start of the cycle).

   Expected values come from three places written here from the text, never from an RTL module:
   - [Ref], a per-cycle transcription of tape §4.3-§4.4, §5.1-§5.7, §6.1-§6.3, §8.1-§8.5, §9.2-§9.3 (the queue,
     the SRAM FIFO and the closing sequence as lists; the last timed record as an absolute cycle);
   - [Dec], the decoding procedure of tape §5.9 with the canonical-form rules C1-C9 of §5.8 (L686-696), which
     rebuilds M, OP, MARK, PAIR and the checkpoints from the words the DUT wrote into the record SRAM; the bench
     compares them with the stimulus and every checkpoint's MISR with a separate fold of the Q stimulus (§6.2-§6.3);
   - literal words from the layouts of §5.2-§5.7 and the worked example of §5.10 (L736-744).
   Every cycle compares REC_STAT.STATE, OVF, CHAIN_EMPTY, REC_WCNT, the take strobe, DOUT, the FF-queue occupancy
   rec_q and the record-macro port (MEN, WEN, REN, and ADDR / DIN where the port table L1159-1165 fixes them) with
   [Ref]; a monitor checks L6 (no read of an unwritten word, no overwrite of an unread one) on the DUT's own port.
   Every loop runs a fixed number of cycles or stops at a stated cycle bound (a bound reached is a failure).

   usage: test_recorder.exe GROUP [good|VARIANT]
     GROUP   = records canon bundle interval sched misr states close overflow accept chain port boot reset random
     VARIANT = a planted defect of Recorder.Variant.planted (hw/README.md 20.7; must FAIL in its group) *)

open Hardcaml
module R = Protoemu_rtl
module Rec = R.Recorder
module Params = R.Params

let m32 = 0xFFFFFFFF
let b2i b = if b then 1 else 0

let popcount x =
  let rec go x n = if x = 0 then n else go (x land (x - 1)) (n + 1) in
  go x 0

let index_of_bit x =
  let rec go k = if (x lsr k) land 1 = 1 then k else go (k + 1) in
  go 0

let test_id = 0x1234ABCD (* the design ID of the worked example, tape L727 *)

(* ------------------------------------------------------------------------------------------------ *)
(* spec transcriptions                                                                               *)

(* isa A.10.3 L10767: REC_CFG1 [0] PAIR_EN, [4:1] PAIR_A, [8:5] PAIR_B. tape §5.4 L610-616 and §5.7 L670-671: the
   pair setting = the §5.7 payload [9] PEN, [8] 0, [7:4] a, [3:0] b; PEN = 0 => a = b = 0 *)
let pair_setting cfg1 =
  if cfg1 land 1 = 1 then (1 lsl 9) lor (((cfg1 lsr 1) land 15) lsl 4) lor ((cfg1 lsr 5) land 15) else 0

let setting_bits s = (1 lsl ((s lsr 4) land 15)) lor (1 lsl (s land 15))
let cfg1_of ~a ~b = 1 lor (a lsl 1) lor (b lsl 5)

(* tape §6.3 L821-822: Galois MISR, x^32 + x^26 + ... + 1 = 0x04C11DB7 *)
let misr_step m u = ((m lsl 1) land m32) lxor (if m land 0x80000000 <> 0 then 0x04C11DB7 else 0) lxor u

(* tape §6.2 L800-811: Q[6:0] = uo_out[6:0], bit j forced to 0 while pad j selects TRACE[0-3] or FRAME (codes
   15-19); Q[14:7] = uio_out; Q[22:15] = uio_oe; Q[46:23] = PC of cores 0, 1, 2; u = Q[31:0] xor Q[46:32] *)
let fold_u ~uo ~uio_out ~uio_oe ~pc ~osel =
  let lo = ref 0 in
  for j = 0 to 6 do
    let sel = (osel lsr (5 * j)) land 31 in
    if (uo lsr j) land 1 = 1 && not (sel >= 15 && sel <= 19) then lo := !lo lor (1 lsl j)
  done;
  let q = !lo lor (uio_out lsl 7) lor (uio_oe lsl 15) lor (pc lsl 23) in
  (q land m32) lxor (q lsr 32)

(* the inputs of one cycle, as host_if, the boundary and the trace port present them *)
type inp =
  { m : int
  ; op : (int * int * int) option
  ; mark : int option
  ; reccfg : int option (* the REC_CFG1[8:0] this RECCFG writes *)
  ; arm : bool
  ; recclose : bool
  ; p_stream : int (* REC_CFG0[8:6] held *)
  ; p_boot : int (* REC_CFG0[11:9] held *)
  ; pair_cfg : int (* REC_CFG1[8:0] held *)
  ; rdb : int option
  ; may_consume : bool
  ; ser_ready : bool
  ; ser_idle : bool
  ; cnt : int
  ; uo : int
  ; uio_out : int
  ; uio_oe : int
  ; pc : int
  ; osel : int
  }

let u_of (i : inp) = fold_u ~uo:i.uo ~uio_out:i.uio_out ~uio_oe:i.uio_oe ~pc:i.pc ~osel:i.osel

(* what [Ref] expects in a cycle *)
type rout =
  { st : int
  ; ovf : bool
  ; ce : bool
  ; wcnt : int
  ; take : bool
  ; read : bool
  ; write : bool
  ; rdb : bool
  ; addr : int
  ; din : int
  ; q : int
  ; n : int
  ; bun : bool
  ; origin : bool
  ; accepted : bool
  ; overflow : bool
  ; end_ : bool
  ; o : int
  ; r : bool
  ; cap : int
  ; sched : bool
  ; host : bool
  ; pin : bool
  }

module Ref = struct
  type t =
    { s : int (* S_rec *)
    ; id : int
    ; mutable state : int
    ; mutable ovf : bool
    ; mutable started : bool (* false only in R *)
    ; mutable prev_m : int
    ; mutable hist2 : int
    ; mutable last_timed : int
    ; mutable p_this : int (* the exponent scheduling the next checkpoint, 8..15 *)
    ; mutable arm_cycle : int option
    ; mutable closing : int list (* closing words not yet in the FF queue *)
    ; mutable q : int list (* the FF queue, head first *)
    ; mutable wp : int
    ; mutable rp : int
    ; mutable count : int
    ; mutable wcnt : int
    ; mutable nwv : bool
    ; mutable misr : int
    ; mem : int option array (* what this model wrote into the record SRAM (§9.4: not reset) *)
    ; mutable dout : int option
    ; mutable log : (int * [ `Origin | `Close | `Overflow ]) list
    }

  let create ~s ~id =
    { s; id; state = 0; ovf = false; started = false; prev_m = 0; hist2 = 0; last_timed = 0; p_this = 12
    ; arm_cycle = None; closing = []; q = []; wp = 0; rp = 0; count = 0; wcnt = 0; nwv = false; misr = 0
    ; mem = Array.make s None; dout = None; log = [] }

  (* §9.6 L1231-1236: chain empty, NWV 0, MISR 0, previous M and history 0, state 0; REC_CFG (host_if's) to
     P_STREAM = 12; the macro's contents and DOUT are not reset (§9.4 L1206) *)
  let reset t =
    t.state <- 0;
    t.ovf <- false;
    t.started <- false;
    t.prev_m <- 0;
    t.hist2 <- 0;
    t.last_timed <- 0;
    t.p_this <- 12;
    t.arm_cycle <- None;
    t.closing <- [];
    t.q <- [];
    t.wp <- 0;
    t.rp <- 0;
    t.count <- 0;
    t.wcnt <- 0;
    t.nwv <- false;
    t.misr <- 0;
    t.log <- []

  let stream t = t.state = 0 || t.state = 2 (* §9.3 L1145 *)
  let recording t = t.state <= 1 (* §8.1 *)
  let occ t = List.length t.q + if stream t then t.count else t.wcnt (* §9.2 L1090-1092 *)
  let cap t = if stream t then 12 + t.s else t.s (* §9.2 L1089 *)

  (* §9.3 L1144-1149: read priority 1, write of the queue head priority 2 *)
  let read_h t ~may_consume =
    let read = stream t && may_consume && (not t.nwv) && t.count > 0 in
    let full = if stream t then t.count = t.s else t.wcnt = t.s in
    let h = t.q <> [] && (not full) && not read in
    read, h

  (* §9.2 L1102: would a non-origin bundle of n words be accepted in the coming cycle *)
  let accepts t ~may_consume ~n =
    let read, h = read_h t ~may_consume in
    let q = List.length t.q in
    n = 0 || (n <= 12 - q + b2i h && occ t - b2i read + n <= cap t - 7)

  let rec split k l =
    if k = 0
    then [], l
    else (
      match l with
      | x :: r ->
        let a, b = split (k - 1) r in
        x :: a, b
      | [] -> [], [])

  let step t ~c (i : inp) =
    let recording = recording t
    and stream = stream t in
    (* §8.2 L890, §8.5 L976: the origin cycles R and b *)
    let origin_r = recording && not t.started in
    let origin_b = i.arm in
    let origin = origin_r || origin_b in
    let iv = c - t.last_timed in
    (* §5.4 L593-598: the pin record, with the pair held in c (L615-616) *)
    let delta = i.m lxor t.prev_m in
    let pin =
      if origin || delta = 0
      then []
      else if popcount delta = 1 && iv <= 2047
      then [ (index_of_bit delta lsl 11) lor iv ]
      else if i.pair_cfg land 1 = 1 && delta = setting_bits (pair_setting i.pair_cfg) && iv <= 2047
      then [ (13 lsl 11) lor iv ]
      else [ 0x8000 lor i.m; iv ]
    in
    (* §5.7 L662-663, L672-675: RESET + LONG_PIN(M(R), 0); ARM + LONG_PIN of M(b-2), M(b-1), M(b) *)
    let origin_words =
      if origin_b
      then
        [ 0xE400 lor pair_setting i.pair_cfg; i.cnt lsr 16; i.cnt land 0xFFFF; 0x8000 lor t.hist2; 0
        ; 0x8000 lor t.prev_m; 0; 0x8000 lor i.m; 0 ]
      else if origin_r
      then [ 0xE001; t.id lsr 16; t.id land 0xFFFF; 0x8000 lor i.m; 0 ]
      else []
    in
    (* §5.5 L625-630, §5.7 L664, L667, §5.4 L613-614: the host record; interval 0 iff after a pin record *)
    let j = if pin <> [] then 0 else iv in
    let host =
      if origin
      then []
      else (
        match i.op, i.mark, i.reccfg with
        | Some (ty, a, d), _, _ -> [ 0xA000 lor (ty lsl 10) lor a; d; j ]
        | None, Some tag, _ -> [ 0xE800; tag; j ]
        | None, None, Some nc when pair_setting nc <> pair_setting i.pair_cfg -> [ 0xF400 lor pair_setting nc; j ]
        | _ -> [])
    in
    (* §6.1 L752-760: scheduled at CNT = 0 mod 2^P outside the window R; b ... b+4. §5.6 L645-647: header.
       L777-779, RD-108: P_next is the held value of the running mode. §6.3 L828: the snapshot is m(c+1) *)
    let in_window =
      origin
      ||
      (match t.arm_cycle with
       | Some b -> c >= b + 1 && c <= b + 4
       | None -> false)
    in
    let p = t.p_this in
    let sched = i.cnt land ((1 lsl p) - 1) = 0 && not in_window in
    let p_next = (if t.state = 1 then i.p_boot else i.p_stream) + 8 in
    let m_next = misr_step t.misr (u_of i) in
    let cp =
      if sched
      then
        [ 0xC000 lor ((p - 8) lsl 9) lor ((p_next - 8) lsl 6) lor ((i.cnt lsr p) land 63); m_next lsr 16
        ; m_next land 0xFFFF ]
      else []
    in
    (* §4.4 L509-514: the bundle order *)
    let bundle = origin_words @ pin @ host @ cp in
    let n = List.length bundle in
    (* §8.3 L915: no bundle in the RECCLOSE cycle *)
    let bun = origin_b || (recording && not i.recclose) in
    let q = List.length t.q in
    let read, h = read_h t ~may_consume:i.may_consume in
    let o = occ t in
    let cap = cap t in
    (* §9.2 L1098-1108 *)
    let accepted = n = 0 || origin || (n <= 12 - q + b2i h && o - b2i read + n <= cap - 7) in
    let overflow = bun && (not origin) && n > 0 && not accepted in
    let end_ = (recording && i.recclose) || overflow in
    let wbun = bun && n > 0 && not overflow in
    (* §8.3 L910-911, §5.7 L665-666: the closing sequence, fixed at e (L920); RD-109: as many words per cycle as
       the queue has free entries at the start of the cycle *)
    let closing0 =
      if end_
      then
        if overflow
        then [ 0xEC00; iv; 0xD000; t.misr lsr 16; t.misr land 0xFFFF; 0xF001; 0 ]
        else [ 0xD000; t.misr lsr 16; t.misr land 0xFFFF; 0xF000; iv ]
      else t.closing
    in
    let cl_in, cl_rest = split (min (12 - q) (List.length closing0)) closing0 in
    (* §9.3: the port; RDBOOT word reads (state 3) outside the order (L1151) *)
    let rdb =
      match i.rdb with
      | Some _ -> (not h) && not read
      | None -> false
    in
    let waddr = if stream then t.wp else t.wcnt in
    let addr =
      if read
      then t.rp
      else if h
      then waddr
      else (
        match i.rdb with
        | Some a -> a
        | None -> -1)
    in
    let din =
      match t.q with
      | x :: _ -> x
      | [] -> -1
    in
    (* §9.3 L1181-1184: the take *)
    let take = stream && i.may_consume && t.nwv && i.ser_ready in
    (* §9.2 L1093-1097 *)
    let ce =
      if stream
      then t.closing = [] && q = 0 && t.count = 0 && (not t.nwv) && i.ser_idle
      else t.state = 3 && t.closing = [] && q = 0
    in
    let out : rout =
      { st = t.state; ovf = t.ovf; ce; wcnt = t.wcnt; take; read; write = h; rdb; addr; din; q; n; bun; origin
      ; accepted; overflow; end_; o; r = read; cap; sched; host = host <> []; pin = pin <> [] }
    in
    (* the edge c+1 *)
    if read
    then (
      t.dout <- t.mem.(t.rp);
      t.rp <- (t.rp + 1) mod t.s;
      t.count <- t.count - 1)
    else if h
    then (
      t.mem.(waddr) <- Some din;
      if stream
      then (
        t.wp <- (t.wp + 1) mod t.s;
        t.count <- t.count + 1)
      else t.wcnt <- t.wcnt + 1)
    else if rdb
    then (
      match i.rdb with
      | Some a -> t.dout <- t.mem.(a)
      | None -> ());
    if read then t.nwv <- true else if take then t.nwv <- false;
    t.q <- (if h then List.tl t.q else t.q) @ (if wbun then bundle else []) @ cl_in;
    t.closing <- cl_rest;
    if i.arm
    then (
      (* §8.5 L976-981, §6.3 L825-826, §6.1 L779 *)
      t.state <- 1;
      t.ovf <- false;
      t.wcnt <- 0;
      t.misr <- misr_step 0 (u_of i);
      t.p_this <- i.p_boot + 8;
      t.arm_cycle <- Some c;
      t.last_timed <- c;
      t.log <- (c, `Origin) :: t.log)
    else (
      if origin_r then t.log <- (c, `Origin) :: t.log;
      if end_
      then (
        t.state <- (if t.state = 0 then 2 else 3);
        t.log <- (c, if overflow then `Overflow else `Close) :: t.log);
      if overflow then t.ovf <- true;
      (* §6.3 L827, §8.3 L920: MISR and interval freeze at e *)
      if recording && not end_
      then (
        t.misr <- m_next;
        if wbun then t.last_timed <- c);
      if sched && wbun then t.p_this <- p_next);
    t.started <- true;
    t.hist2 <- t.prev_m;
    t.prev_m <- i.m;
    out
end

(* ------------------------------------------------------------------------------------------------ *)
(* the decoder of tape §5.9 with the checks C1-C9 of §5.8                                              *)

module Dec = struct
  exception Bad of string

  type tape =
    { boot : bool
    ; origin : int (* cycle since R *)
    ; cnt0 : int
    ; hist2 : int
    ; hist1 : int
    ; arm_pair : int
    ; mutable ms : (int * int) list (* (cycle, M from that cycle), latest first *)
    ; mutable ops : (int * (int * int * int)) list
    ; mutable marks : (int * int) list
    ; mutable pairs : (int * int) list
    ; mutable cps : (int * int * int * int) list (* cycle, P_this, P_next, MISR *)
    ; mutable forced : int option
    ; mutable e : int option
    ; mutable reason : int option
    ; mutable c_o : int option
    ; mutable last : int
    ; mutable complete : bool
    }

  let valid_setting s =
    s land 0x100 = 0
    &&
    (if s land 0x200 = 0
     then s = 0
     else (
       let a = (s lsr 4) land 15
       and b = s land 15 in
       a <> b && a <= 12 && b <= 12))

  (* [words]: every word written into the record SRAM since reset release, in order; [cnt_r] = CNT(R);
     [p_boots]: the P_BOOT of each BOOT tape's container (§13.1, C5), in order. A tape cut off by the end of the
     words is returned with [complete = false] (its rest is still in the chain or the run was reset). *)
  let decode ~cnt_r ~id ~p_boots (w : int array) : tape list * string option =
    let n = Array.length w in
    let tapes = ref [] in
    let pos = ref 0 in
    let pb = ref p_boots in
    let cnt_of c = (cnt_r + c) land m32 in
    let fail k fmt =
      Printf.ksprintf
        (fun s ->
          raise
            (Bad
               (Printf.sprintf "word %d%s: %s" k (if k < n then Printf.sprintf " (0x%04X)" w.(k) else "") s)))
        fmt
    in
    let get k = if k >= n then raise Exit else w.(k) in
    (* the smallest c >= from with CNT(c) = 0 mod 2^p *)
    let first_mult ~from p =
      let md = 1 lsl p in
      from + ((md - (cnt_of from land (md - 1))) land (md - 1))
    in
    let res =
      try
        while !pos < n do
          let k0 = !pos in
          let w0 = get k0 in
          let tp : tape =
            if w0 = 0xE001
            then (
              (* C1; §5.7 L662, L672 *)
              if !tapes <> [] then fail k0 "C1/C7: RESET after the first tape of a run";
              let idw = (get (k0 + 1) lsl 16) lor get (k0 + 2) in
              if idw <> id then fail (k0 + 1) "RESET design ID 0x%08X, expected 0x%08X" idw id;
              let v = get (k0 + 3)
              and iv = get (k0 + 4) in
              if v lsr 13 <> 4 then fail (k0 + 3) "C1: RESET not followed by LONG_PIN";
              if iv <> 0 then fail (k0 + 4) "C4: the LONG_PIN of RESET has interval %d" iv;
              pos := k0 + 5;
              { boot = false; origin = 0; cnt0 = cnt_r; hist2 = 0; hist1 = 0; arm_pair = 0
              ; ms = [ 0, v land 0x1FFF ]; ops = []; marks = []; pairs = []; cps = []; forced = None; e = None
              ; reason = None; c_o = None; last = 0; complete = false })
            else if w0 lsr 10 = 0x39
            then (
              (* ARM: §5.7 L663, L674-675 *)
              let s = w0 land 0x3FF in
              if not (valid_setting s) then fail k0 "C2: ARM pair setting 0x%03X" s;
              let cb = (get (k0 + 1) lsl 16) lor get (k0 + 2) in
              let lp j =
                let v = get (k0 + 3 + (2 * j))
                and iv = get (k0 + 4 + (2 * j)) in
                if v lsr 13 <> 4 then fail (k0 + 3 + (2 * j)) "C1: ARM not followed by 3 LONG_PIN";
                if iv <> 0 then fail (k0 + 4 + (2 * j)) "C4: a LONG_PIN of ARM has interval %d" iv;
                v land 0x1FFF
              in
              let h2 = lp 0 in
              let h1 = lp 1 in
              let mb = lp 2 in
              pos := k0 + 9;
              let b = (cb - cnt_r) land m32 in
              { boot = true; origin = b; cnt0 = cb; hist2 = h2; hist1 = h1; arm_pair = s; ms = [ b, mb ]; ops = []
              ; marks = []; pairs = []; cps = []; forced = None; e = None; reason = None; c_o = None; last = b
              ; complete = false })
            else fail k0 "C1/C7: a tape must start with RESET or ARM"
          in
          tapes := tp :: !tapes;
          let pair = ref (if tp.boot then tp.arm_pair else 0) in
          let m = ref (snd (List.hd tp.ms)) in
          let p_this =
            ref
              (if tp.boot
               then (
                 match !pb with
                 | p :: r ->
                   pb := r;
                   p
                 | [] -> fail k0 "no container P_BOOT for this BOOT tape")
               else 12)
          in
          (* C5, §6.1: the window is R, or b ... b+4 *)
          let wend = if tp.boot then tp.origin + 4 else tp.origin in
          let next_cp = ref (first_mult ~from:(wend + 1) !p_this) in
          let last_host = ref (tp.origin - 1000) in
          let prev = ref `Origin in
          let fin = ref false in
          let timed k x =
            if x > !next_cp then fail k "C5: a record at cycle %d, beyond the scheduled checkpoint cycle %d" x !next_cp;
            tp.last <- x
          in
          let host k iv =
            let x =
              if iv = 0
              then (
                if !prev <> `Pin then fail k "C4/C8: a host record with interval 0 not directly after a pin record";
                tp.last)
              else tp.last + iv
            in
            if x - !last_host < 4 then fail k "C4: a host record %d cycles after the previous one" (x - !last_host);
            timed k x;
            last_host := x;
            prev := `Host;
            x
          in
          while not !fin do
            let k = !pos in
            let w0 = get k in
            if !prev = `Ovf && w0 lsr 12 <> 0xD then fail k "C6: OVERFLOW not followed by a forced CHECKPOINT";
            match w0 lsr 13 with
            | 0 | 1 | 2 | 3 ->
              (* SHORT_PIN, §5.2 *)
              let code = (w0 lsr 11) land 15
              and iv = w0 land 0x7FF in
              if code >= 14 then fail k "C2: SHORT_PIN code %d" code;
              if code = 13 && !pair land 0x200 = 0 then fail k "C2: SHORT_PIN code 13 with no pair configured";
              if iv = 0 then fail k "C2: SHORT_PIN interval 0";
              let x = tp.last + iv in
              timed k x;
              m := !m lxor (if code = 13 then setting_bits !pair else 1 lsl code);
              tp.ms <- (x, !m) :: tp.ms;
              prev := `Pin;
              pos := k + 1
            | 4 ->
              (* LONG_PIN, §5.3; C3 *)
              let v = w0 land 0x1FFF
              and iv = get (k + 1) in
              if iv = 0 then fail k "C4: LONG_PIN interval 0 outside an origin";
              let d = v lxor !m in
              if d = 0 then fail k "C3: LONG_PIN without a change";
              if iv <= 2047 && (popcount d = 1 || (!pair land 0x200 <> 0 && d = setting_bits !pair))
              then fail k "C3: LONG_PIN where SHORT_PIN applies (delta 0x%04X, interval %d)" d iv;
              let x = tp.last + iv in
              timed k x;
              m := v;
              tp.ms <- (x, v) :: tp.ms;
              prev := `Pin;
              pos := k + 2
            | 5 ->
              (* HOST_OP, §5.5 *)
              let d = get (k + 1)
              and iv = get (k + 2) in
              let x = host k iv in
              tp.ops <- (x, ((w0 lsr 10) land 7, w0 land 0x3FF, d)) :: tp.ops;
              pos := k + 3
            | 6 ->
              if w0 land 0x1000 = 0
              then (
                (* scheduled CHECKPOINT, §5.6, §5.9 L714-718, C5 *)
                let pt = ((w0 lsr 9) land 7) + 8
                and pn = ((w0 lsr 6) land 7) + 8
                and seq = w0 land 63 in
                let mi = (get (k + 1) lsl 16) lor get (k + 2) in
                if pt <> !p_this then fail k "C5: P_this %d, expected %d" pt !p_this;
                let c0 = first_mult ~from:(if !prev = `Cp then tp.last + 1 else tp.last) pt in
                let rec skip c = if c <= wend then skip (c + (1 lsl pt)) else c in
                let c = skip c0 in
                if c <> !next_cp then fail k "C5: checkpoint cycle %d by §5.9, scheduled cycle %d" c !next_cp;
                let want = (cnt_of c lsr pt) land 63 in
                if seq <> want then fail k "C5: sequence field %d, expected %d" seq want;
                tp.cps <- (c, pt, pn, mi) :: tp.cps;
                tp.last <- c;
                p_this := pn;
                next_cp := first_mult ~from:(c + 1) pn;
                prev := `Cp;
                pos := k + 3)
              else (
                (* forced CHECKPOINT + TAPE_END, §5.6 L649, §5.7 L666, C6 *)
                if w0 land 0xFFF <> 0 then fail k "C2: forced CHECKPOINT payload 0x%03X" (w0 land 0xFFF);
                let mi = (get (k + 1) lsl 16) lor get (k + 2) in
                let te = get (k + 3)
                and iv = get (k + 4) in
                if te lsr 10 <> 0x3C then fail (k + 3) "C6: a forced CHECKPOINT not followed by TAPE_END";
                if te land 0x3FC <> 0 then fail (k + 3) "C2: TAPE_END must-be-zero bits set";
                let reason = te land 3 in
                if reason > 1 then fail (k + 3) "C2: TAPE_END reason %d" reason;
                if reason = 1 && !prev <> `Ovf then fail (k + 3) "C6: TAPE_END reason 01 without OVERFLOW";
                if reason = 0 && !prev = `Ovf then fail (k + 3) "C6: TAPE_END after OVERFLOW with reason 00";
                if reason = 1 && iv <> 0 then fail (k + 4) "C6: TAPE_END after OVERFLOW with interval %d" iv;
                if reason = 0 && iv = 0 then fail (k + 4) "TAPE_END interval 0 without OVERFLOW";
                let e = tp.last + iv in
                if e > !next_cp then fail (k + 3) "C5: TAPE_END at %d beyond the scheduled checkpoint %d" e !next_cp;
                tp.forced <- Some mi;
                tp.e <- Some e;
                tp.reason <- Some reason;
                tp.complete <- true;
                tp.last <- e;
                pos := k + 5;
                fin := true)
            | _ ->
              (* CONTROL, §5.7 *)
              let sub = (w0 lsr 10) land 7
              and pay = w0 land 0x3FF in
              (match sub with
               | 0 | 1 -> fail k "C7: an origin record inside a tape"
               | 2 ->
                 if pay <> 0 then fail k "C2: MARK payload 0x%03X" pay;
                 let tag = get (k + 1)
                 and iv = get (k + 2) in
                 let x = host k iv in
                 tp.marks <- (x, tag) :: tp.marks;
                 pos := k + 3
               | 3 ->
                 if pay <> 0 then fail k "C2: OVERFLOW payload 0x%03X" pay;
                 let iv = get (k + 1) in
                 if iv = 0 then fail k "OVERFLOW interval 0";
                 let x = tp.last + iv in
                 timed k x;
                 tp.c_o <- Some x;
                 prev := `Ovf;
                 pos := k + 2
               | 4 -> fail k "C6: TAPE_END not preceded by a forced CHECKPOINT"
               | 5 ->
                 if not (valid_setting pay) then fail k "C2: PAIR setting 0x%03X" pay;
                 if pay = !pair then fail k "C9: PAIR record that does not change the setting 0x%03X" pay;
                 let iv = get (k + 1) in
                 let x = host k iv in
                 pair := pay;
                 tp.pairs <- (x, pay) :: tp.pairs;
                 pos := k + 2
               | _ -> fail k "C2: reserved CONTROL subtype %d" sub)
          done
        done;
        None
      with
      | Bad s -> Some s
      | Exit -> None
    in
    List.rev !tapes, res
end

(* ------------------------------------------------------------------------------------------------ *)
(* the bench                                                                                         *)

exception Too_many

(* the trace serializer as the core sees it (tape §9.3 L1181-1191): a word taken in t occupies t+1 ... t+L,
   L = 16/W * 2^k_trace with W and k_trace held at the take; idle from the cycle after the last beat *)
type ser =
  { mutable busy_until : int
  ; mutable sw : int
  ; mutable sk : int
  ; mutable may : bool
  }

type hrec =
  { hm : int
  ; hop : (int * int * int) option
  ; hmark : int option
  ; hpair : int option (* the new setting, if this cycle's RECCFG changes it *)
  ; hset : int (* the pair setting held *)
  ; hu : int
  ; hcnt : int
  ; hclose : bool
  ; hps : int
  ; hpb : int
  }

type bench =
  { tag : string
  ; sim : Cyclesim.t_port_list
  ; ins : (string, Bits.t ref) Hashtbl.t
  ; outs : (string * Bits.t ref) list
  ; sigs : (string, Cyclesim.Traced.internal_signal) Hashtbl.t
  ; s : int
  ; rf : Ref.t
  ; ser : ser
  ; rng : Random.State.t
  ; mutable c : int
  ; mutable cnt : int
  ; mutable cnt_r : int
  ; mutable p_stream : int
  ; mutable p_boot : int
  ; mutable cfg1 : int
  ; mutable m : int
  ; mutable op : (int * int * int) option
  ; mutable mark : int option
  ; mutable reccfg : (int * int * int) option (* P_STREAM-8, P_BOOT-8, REC_CFG1 written *)
  ; mutable arm : bool
  ; mutable recclose : bool
  ; mutable rdb : int option
  ; mutable q_rand : bool
  ; mutable uo : int
  ; mutable uio_out : int
  ; mutable uio_oe : int
  ; mutable pc : int
  ; mutable osel : int
  ; hist : (int, hrec) Hashtbl.t
  ; mutable written : int list (* DUT's SRAM writes since R, latest first *)
  ; mutable waddrs : int list
  ; mutable taken : int list
  ; mutable p_boots : int list
  ; mutable last_host : int
  ; wr : bool array
  ; unread : bool array
  ; mutable mism : int
  ; mutable fin : bool (* this run's words already decoded *)
  }

let covers : (string, int ref) Hashtbl.t = Hashtbl.create 64

let cover name =
  match Hashtbl.find_opt covers name with
  | Some r -> incr r
  | None -> Hashtbl.add covers name (ref 1)

let cover_count name =
  match Hashtbl.find_opt covers name with
  | Some r -> !r
  | None -> 0

let fail b fmt =
  Printf.ksprintf
    (fun msg ->
      b.mism <- b.mism + 1;
      Chk.check false "%s cycle %d: %s" b.tag b.c msg;
      if b.mism > 300 then raise Too_many)
    fmt

let inputs =
  [ "clock"; "rst_sync_n"; "m"; "op_valid"; "op_type"; "op_addr"; "op_data"; "uo_out_lo"; "uio_out"; "uio_oe"; "pc"
  ; "cnt"; "osel_uo"; "arm"; "recclose"; "mark"; "mark_tag"; "reccfg"; "reccfg_pair"; "p_stream"; "p_boot"
  ; "pair_cfg"; "rdb_req"; "rdb_addr"; "may_consume"; "ser_ready"; "ser_idle" ]

let outputs = [ "rec_state"; "rec_ovf"; "chain_empty"; "rec_wcnt"; "rec_dout"; "take" ]
let internals = [ "rec_men"; "rec_wen"; "rec_ren"; "rec_addr"; "rec_din"; "rec_q" ]

let set b name w v =
  match Hashtbl.find_opt b.ins name with
  | Some r -> r := Bits.of_int ~width:w (v land ((1 lsl w) - 1))
  | None -> ()

let out b name =
  match List.assoc_opt name b.outs with
  | Some r -> Bits.to_int !r
  | None -> -1

let read_sig sim (s : Cyclesim.Traced.internal_signal) =
  match Cyclesim.lookup_node sim s with
  | Some n -> Cyclesim.Node.to_int n
  | None ->
    (match Cyclesim.lookup_reg sim s with
     | Some r -> Cyclesim.Reg.to_int r
     | None -> -1)

let inode b name =
  match Hashtbl.find_opt b.sigs name with
  | Some s -> read_sig b.sim s
  | None -> -1

(* w random bits, in chunks of at most 24 (Random.State.int needs a bound below 2^30) *)
let rnd b w =
  let rec go w =
    if w <= 0
    then 0
    else (
      let k = min w 24 in
      Random.State.int b.rng (1 lsl k) lor (go (w - k) lsl k))
  in
  go w

let randomize_q b =
  b.uo <- rnd b 7;
  b.uio_out <- rnd b 8;
  b.uio_oe <- rnd b 8;
  b.pc <- rnd b 24;
  b.osel <- rnd b 35

(* the OP bus, tag, new pair and RDBOOT address carry garbage when not valid: the core must not look at them *)
let drive b (i : inp) ~rst =
  set b "rst_sync_n" 1 (if rst then 0 else 1);
  set b "m" 13 i.m;
  (match i.op with
   | Some (t, a, d) ->
     set b "op_valid" 1 1;
     set b "op_type" 3 t;
     set b "op_addr" 10 a;
     set b "op_data" 16 d
   | None ->
     set b "op_valid" 1 0;
     set b "op_type" 3 (rnd b 3);
     set b "op_addr" 10 (rnd b 10);
     set b "op_data" 16 (rnd b 16));
  set b "uo_out_lo" 7 i.uo;
  set b "uio_out" 8 i.uio_out;
  set b "uio_oe" 8 i.uio_oe;
  set b "pc" 24 i.pc;
  set b "cnt" 32 i.cnt;
  set b "osel_uo" 35 i.osel;
  set b "arm" 1 (b2i i.arm);
  set b "recclose" 1 (b2i i.recclose);
  set b "mark" 1 (b2i (i.mark <> None));
  set b "mark_tag" 16
    (match i.mark with
     | Some t -> t
     | None -> rnd b 16);
  set b "reccfg" 1 (b2i (i.reccfg <> None));
  set b "reccfg_pair" 9
    (match i.reccfg with
     | Some c -> c
     | None -> rnd b 9);
  set b "p_stream" 3 i.p_stream;
  set b "p_boot" 3 i.p_boot;
  set b "pair_cfg" 9 i.pair_cfg;
  set b "rdb_req" 1 (b2i (i.rdb <> None));
  set b "rdb_addr" 9
    (match i.rdb with
     | Some a -> a
     | None -> rnd b 9);
  set b "may_consume" 1 (b2i i.may_consume);
  set b "ser_ready" 1 (b2i i.ser_ready);
  set b "ser_idle" 1 (b2i i.ser_idle)

let before b =
  Cyclesim.cycle_check b.sim;
  Cyclesim.cycle_before_clock_edge b.sim

let edge b =
  Cyclesim.cycle_at_clock_edge b.sim;
  Cyclesim.cycle_after_clock_edge b.sim

let ser_idle b = b.c > b.ser.busy_until
let ser_ready b = ser_idle b || b.c = b.ser.busy_until

let ce_now b =
  let t = b.rf in
  if Ref.stream t
  then t.closing = [] && t.q = [] && t.count = 0 && (not t.nwv) && ser_idle b
  else t.state = 3 && t.closing = [] && t.q = []

let cur_inp b : inp =
  { m = b.m; op = b.op; mark = b.mark
  ; reccfg =
      (match b.reccfg with
       | Some (_, _, c1) -> Some c1
       | None -> None)
  ; arm = b.arm; recclose = b.recclose; p_stream = b.p_stream; p_boot = b.p_boot; pair_cfg = b.cfg1; rdb = b.rdb
  ; may_consume = b.ser.may; ser_ready = ser_ready b; ser_idle = ser_idle b; cnt = b.cnt; uo = b.uo
  ; uio_out = b.uio_out; uio_oe = b.uio_oe; pc = b.pc; osel = b.osel }

let chk b name got want = if got <> want then fail b "%s = %d (0x%X), expected %d (0x%X)" name got got want want

(* one cycle: drive, compare with [Ref], record, clock edge *)
let cycle b =
  let i = cur_inp b in
  let acts = b2i (i.op <> None) + b2i (i.mark <> None) + b2i (i.reccfg <> None) + b2i i.arm + b2i i.recclose in
  if acts > 0
  then (
    (* tape L451 (L1): the stimulus keeps host actions 4 cycles apart, one per cycle *)
    Chk.check (acts = 1 && b.c - b.last_host >= 4) "%s cycle %d: stimulus breaks L1" b.tag b.c;
    b.last_host <- b.c);
  if i.arm
  then
    (* the recorder's side of ARM: host_if accepts it only in state 2 or 3 with CHAIN_EMPTY = 1 (§8.5 L955-957) *)
    Chk.check (b.rf.state >= 2 && ce_now b) "%s cycle %d: stimulus ARM while host_if would refuse it" b.tag b.c;
  drive b i ~rst:false;
  before b;
  let want_dout = b.rf.dout in
  let o = Ref.step b.rf ~c:b.c i in
  chk b "rec_state" (out b "rec_state") o.st;
  chk b "rec_ovf" (out b "rec_ovf") (b2i o.ovf);
  chk b "chain_empty" (out b "chain_empty") (b2i o.ce);
  chk b "rec_wcnt" (out b "rec_wcnt") o.wcnt;
  chk b "take" (out b "take") (b2i o.take);
  chk b "rec_q" (inode b "rec_q") o.q;
  let men = inode b "rec_men"
  and wen = inode b "rec_wen"
  and ren = inode b "rec_ren"
  and addr = inode b "rec_addr"
  and din = inode b "rec_din" in
  (* §9.3 port table L1159-1165 *)
  chk b "MEN" men 1;
  chk b "WEN" wen (b2i o.write);
  chk b "REN" ren (b2i (o.read || o.rdb));
  if o.read || o.write || o.rdb then chk b "ADDR" addr o.addr;
  if o.write then chk b "DIN" din o.din;
  if wen = 1 && ren = 1 then fail b "WEN = 1 with REN = 1 (tape L1167)";
  (match want_dout with
   | Some v -> chk b "rec_dout" (out b "rec_dout") v
   | None -> ());
  (* L6 (tape L456, L1194) on the DUT's own port *)
  let stream = o.st = 0 || o.st = 2 in
  if men = 1 && (wen = 1 || ren = 1)
  then
    if addr < 0 || addr >= b.s
    then fail b "ADDR %d outside the macro" addr
    else if wen = 1
    then (
      if stream && b.unread.(addr) then fail b "write of address %d overwrites an unread word (L6)" addr;
      b.wr.(addr) <- true;
      if stream then b.unread.(addr) <- true;
      b.written <- din :: b.written;
      b.waddrs <- addr :: b.waddrs)
    else (
      if not b.wr.(addr) then fail b "read of address %d, never written since reset (L6)" addr;
      if stream then b.unread.(addr) <- false);
  if out b "take" = 1 then b.taken <- out b "rec_dout" :: b.taken;
  (* covers *)
  if o.bun && o.accepted && o.n > 0 then cover (Printf.sprintf "bundle of %d words accepted" o.n);
  if o.read && o.q > 0 then cover "read cycle with a non-empty FF queue (write deferred)";
  if o.write then cover "write of the FF-queue head";
  if o.rdb then cover "RDBOOT word read";
  if o.take then cover "take";
  if o.bun && (not o.origin) && o.n > 0 && o.accepted && o.o - b2i o.r + o.n = o.cap - 7
  then cover "bundle accepted with o - r + n = CAP - 7";
  if o.overflow && o.o - b2i o.r + o.n = o.cap - 6 then cover "bundle refused with o - r + n = CAP - 6";
  if o.overflow && o.n > 12 - o.q + b2i o.write then cover "bundle refused by the FF-queue term";
  if o.bun && (not o.origin) && o.n > 0 && o.accepted && o.n = 12 - o.q + b2i o.write
  then cover "bundle accepted with n = 12 - q + h";
  if o.bun && o.accepted && o.n > 0 && o.r then cover "bundle accepted in a read cycle";
  if o.bun && o.n = 0 && o.q = 12 then cover "empty bundle with q = 12";
  if o.origin && o.o + o.n > o.cap - 7 then cover "origin bundle accepted with o + n > CAP - 7";
  if o.sched && o.bun && o.accepted && o.host && o.pin then cover "pin + host + checkpoint in one cycle";
  if o.overflow then cover (if o.st = 0 then "overflow in STREAM" else "overflow in BOOT");
  if o.end_ && not o.overflow then cover (if o.st = 0 then "RECCLOSE in STREAM" else "RECCLOSE in BOOT");
  if o.st >= 2 && b.rf.state >= 2 && b.rf.closing <> [] then cover "closing words pending after e";
  Hashtbl.replace b.hist b.c
    { hm = i.m; hop = i.op; hmark = i.mark
    ; hpair =
        (match i.reccfg with
         | Some nc when pair_setting nc <> pair_setting b.cfg1 -> Some (pair_setting nc)
         | _ -> None)
    ; hset = pair_setting b.cfg1; hu = u_of i; hcnt = i.cnt; hclose = i.recclose; hps = b.p_stream
    ; hpb = b.p_boot };
  if o.take then b.ser.busy_until <- b.c + (16 / b.ser.sw * (1 lsl b.ser.sk));
  edge b;
  (match b.reccfg with
   | Some (ps, pb, c1) ->
     b.p_stream <- ps;
     b.p_boot <- pb;
     b.cfg1 <- c1
   | None -> ());
  b.op <- None;
  b.mark <- None;
  b.reccfg <- None;
  b.arm <- false;
  b.recclose <- false;
  b.rdb <- None;
  b.c <- b.c + 1;
  b.cnt <- (b.cnt + 1) land m32;
  if b.q_rand then randomize_q b

let run b k =
  for _ = 1 to k do
    cycle b
  done

let run_to b c =
  if c < b.c then fail b "scenario: run_to %d from cycle %d" c b.c;
  while b.c < c do
    cycle b
  done

let run_until b ~limit what pred =
  let k = ref 0 in
  while (not (pred ())) && !k < limit do
    cycle b;
    incr k
  done;
  if not (pred ()) then fail b "cycle bound %d reached waiting for %s" limit what

let trace b ~on ?(w = 4) ?(k = 0) () =
  b.ser.may <- on;
  b.ser.sw <- w;
  b.ser.sk <- k

let reccfg b ?ps ?pb ?cfg1 () =
  let d x v =
    match x with
    | Some x -> x
    | None -> v
  in
  b.reccfg <- Some (d ps b.p_stream, d pb b.p_boot, d cfg1 b.cfg1)

let arm b =
  b.p_boots <- (b.p_boot + 8) :: b.p_boots;
  b.arm <- true

(* wait until the chain is empty in a stopped state (host procedure §8.5 L963-967), the trace port on *)
let drain b =
  trace b ~on:true ~w:4 ~k:0 ();
  run_until b ~limit:(4 * (b.s + 40) + 200) "CHAIN_EMPTY = 1 in a stopped state" (fun () ->
    b.rf.state >= 2 && ce_now b)

(* RECCLOSE, then wait until the tape is closed and its chain empty *)
let close_drain b =
  run_until b ~limit:8 "host spacing" (fun () -> b.c - b.last_host >= 4);
  b.recclose <- true;
  cycle b;
  drain b

let arm_now b =
  run_until b ~limit:8 "host spacing" (fun () -> b.c - b.last_host >= 4);
  arm b;
  cycle b

(* ------------------------------------------------------------------------------------------------ *)
(* the end of a run: decode the words written and compare with the stimulus                         *)

let compare_tape b (tp : Dec.tape) =
  let h c = Hashtbl.find_opt b.hist c in
  let last =
    match tp.e with
    | Some e -> e - 1
    | None -> tp.last
  in
  let kind = if tp.boot then "BOOT" else "STREAM" in
  cover (Printf.sprintf "%s tape decoded%s" kind (if tp.complete then " (complete)" else " (truncated)"));
  if tp.boot
  then (
    match h tp.origin with
    | Some r ->
      if r.hcnt <> tp.cnt0 then fail b "ARM CNT(b) 0x%08X, stimulus 0x%08X" tp.cnt0 r.hcnt;
      if r.hset <> tp.arm_pair then fail b "ARM pair setting 0x%03X, held 0x%03X" tp.arm_pair r.hset;
      (match h (tp.origin - 2), h (tp.origin - 1) with
       | Some r2, Some r1 ->
         if r2.hm <> tp.hist2 || r1.hm <> tp.hist1
         then
           fail b "ARM history M(b-2) 0x%04X M(b-1) 0x%04X, stimulus 0x%04X 0x%04X" tp.hist2 tp.hist1 r2.hm r1.hm
       | _ -> ())
    | None -> fail b "decoded BOOT origin %d has no stimulus" tp.origin);
  (* M in every covered cycle (T1 with T7) *)
  let cur = ref (List.rev tp.ms)
  and mv = ref 0
  and bad = ref false in
  for c = tp.origin to last do
    (match !cur with
     | (x, v) :: r when x = c ->
       mv := v;
       cur := r
     | _ -> ());
    match h c with
    | Some r ->
      if r.hm <> !mv && not !bad
      then (
        bad := true;
        fail b "%s tape from %d: decoded M(%d) = 0x%04X, stimulus 0x%04X" kind tp.origin c !mv r.hm)
    | None -> ()
  done;
  (* OP, MARK, PAIR in every covered cycle (T2) *)
  let tbl l =
    let t = Hashtbl.create 16 in
    List.iter (fun (c, v) -> Hashtbl.replace t c v) l;
    t
  in
  let ops = tbl tp.ops
  and marks = tbl tp.marks
  and pairs = tbl tp.pairs in
  for c = tp.origin to last do
    match h c with
    | Some r ->
      if Hashtbl.find_opt ops c <> r.hop then fail b "%s tape: decoded OP of cycle %d differs from the stimulus" kind c;
      if Hashtbl.find_opt marks c <> r.hmark then fail b "%s tape: decoded MARK of cycle %d differs" kind c;
      if Hashtbl.find_opt pairs c <> r.hpair then fail b "%s tape: decoded PAIR of cycle %d differs" kind c
    | None -> ()
  done;
  (* the MISR, folded here from the Q stimulus (§6.2-§6.3): m(origin) = 0 *)
  let mis = Hashtbl.create 1024 in
  let m = ref 0 in
  for c = tp.origin to last do
    Hashtbl.replace mis c !m;
    match h c with
    | Some r -> m := misr_step !m r.hu
    | None -> ()
  done;
  Hashtbl.replace mis (last + 1) !m;
  List.iter
    (fun (c, _pt, pn, mi) ->
      cover "scheduled checkpoint decoded";
      (match Hashtbl.find_opt mis (c + 1) with
       | Some want -> if mi <> want then fail b "checkpoint of cycle %d carries 0x%08X, m(c+1) = 0x%08X" c mi want
       | None -> fail b "checkpoint of cycle %d outside the tape" c);
      match h c with
      | Some r ->
        let p = (if tp.boot then r.hpb else r.hps) + 8 in
        if pn <> p then fail b "checkpoint of cycle %d reports P_next %d, held %d (§6.1, RD-108)" c pn p
      | None -> ())
    tp.cps;
  (match tp.forced, tp.e with
   | Some mi, Some e ->
     (match Hashtbl.find_opt mis e with
      | Some want -> if mi <> want then fail b "forced checkpoint carries 0x%08X, m(e) = 0x%08X (e = %d)" mi want e
      | None -> ());
     let kinds = List.filter (fun (c, _) -> c = e) b.rf.log in
     (match tp.reason with
      | Some 0 ->
        (match h e with
         | Some r -> if not r.hclose then fail b "TAPE_END reason 00 at e = %d, no RECCLOSE there" e
         | None -> fail b "TAPE_END at e = %d outside the stimulus" e);
        if not (List.exists (fun (_, k) -> k = `Close) kinds) then fail b "the model ended no tape by RECCLOSE in %d" e
      | _ ->
        (* §8.4 L933, §5.7 L676-677: OVERFLOW marks c_o = e, TAPE_END 0 after it *)
        (match tp.c_o with
         | Some co -> if co <> e then fail b "OVERFLOW decoded at c_o = %d, TAPE_END at e = %d" co e
         | None -> fail b "TAPE_END reason 01 without a decoded OVERFLOW");
        if not (List.exists (fun (_, k) -> k = `Overflow) kinds) then fail b "the model saw no overflow in c_o = %d" e)
   | _ -> ())

let finish_run b =
  if b.c > 0 && not b.fin
  then (
    b.fin <- true;
    let words = Array.of_list (List.rev b.written) in
    let tapes, err = Dec.decode ~cnt_r:b.cnt_r ~id:test_id ~p_boots:(List.rev b.p_boots) words in
    (match err with
     | Some e -> fail b "tape decode (tape §5.8-§5.9): %s" e
     | None -> ());
    List.iter (compare_tape b) tapes;
    (* T4 in STREAM (tape L401-403): the words taken are, in order, a prefix of the words written *)
    let rec prefix a w =
      match a, w with
      | [], _ -> true
      | x :: a', y :: w' -> x = y && prefix a' w'
      | _ :: _, [] -> false
    in
    if not (prefix (List.rev b.taken) (List.rev b.written))
    then fail b "the words taken by the serializer are not a prefix of the words written"
    else if b.taken <> [] then cover "words taken = a prefix of the words written")

(* reset release after [cycles] cycles with rst_sync_n = 0 (the next cycle is R) *)
let reset b ~cycles =
  finish_run b;
  b.m <- 0;
  for _ = 1 to cycles do
    drive b (cur_inp b) ~rst:true;
    before b;
    (* §9.3 L1161: rst_sync asserted: MEN = WEN = REN = 0 *)
    chk b "MEN in reset" (inode b "rec_men") 0;
    chk b "WEN in reset" (inode b "rec_wen") 0;
    chk b "REN in reset" (inode b "rec_ren") 0;
    edge b
  done;
  Ref.reset b.rf;
  b.fin <- false;
  b.c <- 0;
  b.cnt <- b.cnt_r;
  b.p_stream <- 4;
  b.p_boot <- 7;
  b.cfg1 <- 0;
  b.ser.busy_until <- -1;
  b.ser.may <- false;
  b.ser.sw <- 4;
  b.ser.sk <- 2;
  b.op <- None;
  b.mark <- None;
  b.reccfg <- None;
  b.arm <- false;
  b.recclose <- false;
  b.rdb <- None;
  Hashtbl.reset b.hist;
  b.written <- [];
  b.waddrs <- [];
  b.taken <- [];
  b.p_boots <- [];
  b.last_host <- -100;
  Array.fill b.wr 0 b.s false;
  Array.fill b.unread 0 b.s false

let new_bench ?variant ?(depth = 9) ~seed ~tag () =
  let params = { Params.w4_w5 with Params.rec_depth_log2 = depth } in
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all (Rec.circuit ?variant ~params ~design_id:test_id ()) in
  let ins = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim)) in
  let outs = Cyclesim.out_ports ~clock_edge:Before sim in
  let miss = List.filter (fun n -> not (Hashtbl.mem ins n)) inputs in
  Chk.check (miss = []) "%s: inputs missing from the circuit: %s" tag (String.concat " " miss);
  let omiss = List.filter (fun n -> not (List.mem_assoc n outs)) outputs in
  Chk.check (omiss = []) "%s: outputs missing from the circuit: %s" tag (String.concat " " omiss);
  let sigs = Hashtbl.create 8 in
  List.iter
    (fun n ->
      match Chk.find sim n with
      | [ s ] -> Hashtbl.replace sigs n s
      | l -> Chk.check false "%s: %d signals named %s, expected 1" tag (List.length l) n)
    internals;
  let nm, nr = Chk.powerup_fill sim ~seed in
  Chk.check (nm = 1 && nr = 1) "%s: power-up fill found %d memories and %d DOUT registers, expected 1 and 1" tag nm nr;
  let s = 1 lsl depth in
  let b =
    { tag; sim; ins; outs; sigs; s; rf = Ref.create ~s ~id:test_id
    ; ser = { busy_until = -1; sw = 4; sk = 2; may = false }; rng = Random.State.make [| seed; 77 |]; c = 0
    ; cnt = 0; cnt_r = 0; p_stream = 4; p_boot = 7; cfg1 = 0; m = 0; op = None; mark = None; reccfg = None
    ; arm = false; recclose = false; rdb = None; q_rand = true; uo = 0; uio_out = 0; uio_oe = 0; pc = 0; osel = 0
    ; hist = Hashtbl.create 4096; written = []; waddrs = []; taken = []; p_boots = []; last_host = -100
    ; wr = Array.make s false; unread = Array.make s false; mism = 0; fin = false }
  in
  randomize_q b;
  reset b ~cycles:2;
  b

(* [pat] (None = any word) occurs as consecutive words of the run's written words *)
let contains_pat b pat =
  let w = Array.of_list (List.rev b.written) in
  let p = Array.of_list pat in
  let n = Array.length w
  and k = Array.length p in
  let at i =
    let ok = ref true in
    for j = 0 to k - 1 do
      match p.(j) with
      | Some v -> if w.(i + j) <> v then ok := false
      | None -> ()
    done;
    !ok
  in
  let found = ref false in
  for i = 0 to n - k do
    if (not !found) && at i then found := true
  done;
  !found

let expect_pat b what pat =
  if not (contains_pat b pat)
  then
    fail b "%s: the words %s were not written" what
      (String.concat " "
         (List.map
            (function
              | Some v -> Printf.sprintf "%04X" v
              | None -> "xxxx")
            pat))

let lit l = List.map (fun v -> Some v) l

(* random activity of the canon / port / random groups: pins, OPs, MARKs and RECCFGs as host_if could issue them *)
let activity b ~cycles ~p_pin ~gap =
  for _ = 1 to cycles do
    if Random.State.float b.rng 1.0 < p_pin
    then (
      let k = 1 + Random.State.int b.rng 3 in
      for _ = 1 to k do
        b.m <- b.m lxor (1 lsl Random.State.int b.rng 13)
      done);
    if b.c - b.last_host >= gap && Random.State.int b.rng gap = 0
    then (
      match Random.State.int b.rng 10 with
      | 0 | 1 | 2 | 3 | 4 | 5 -> b.op <- Some (Random.State.int b.rng 7, rnd b 10, rnd b 16)
      | 6 | 7 -> if Ref.recording b.rf then b.mark <- Some (rnd b 16)
      | _ ->
        let cfg1 =
          match Random.State.int b.rng 4 with
          | 0 -> b.cfg1
          | 1 -> (rnd b 4 lsl 1) lor (rnd b 4 lsl 5) (* PEN = 0, A and B changed *)
          | _ ->
            let a = Random.State.int b.rng 13 in
            let bb = (a + 1 + Random.State.int b.rng 12) mod 13 in
            cfg1_of ~a ~b:bb
        in
        reccfg b ~ps:(Random.State.int b.rng 8) ~pb:(Random.State.int b.rng 8) ~cfg1 ());
    cycle b
  done

(* ------------------------------------------------------------------------------------------------ *)
(* the groups                                                                                        *)

let seeds = [ 1; 2 ]

(* records: every record type and layout (tape §5.1-§5.7), the worked example §5.10 *)
let g_records variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "records/%d" seed) () in
      (* §5.10 L727-744: ui_in[3] toggles in R+300, write config (unit 3, a 0x05, data 0) in R+1300, the checkpoint
         at CNT = 4096, RECCLOSE in R+5000 *)
      run_to b 300;
      b.m <- 0x8;
      run_to b 1300;
      b.op <- Some (1, 0x305, 0);
      run_to b 5000;
      b.recclose <- true;
      run b 40;
      let w = Array.of_list (List.rev b.written) in
      let want =
        [| Some 0xE001; Some 0x1234; Some 0xABCD; Some 0x8000; Some 0; Some 0x192C; Some 0xA705; Some 0; Some 0x03E8
         ; Some 0xC901; None; None; Some 0xD000; None; None; Some 0xF000; Some 0x0388 |]
      in
      if Array.length w <> Array.length want
      then fail b "§5.10: %d words written, the worked example has %d" (Array.length w) (Array.length want)
      else (
        Array.iteri
          (fun k v ->
            match v with
            | Some x -> if w.(k) <> x then fail b "§5.10 word %d = %04X, expected %04X" k w.(k) x
            | None -> ())
          want;
        cover "worked example §5.10 literal");
      reset b ~cycles:2;
      (* §5.2: SHORT_PIN codes 0-12 *)
      for p = 0 to 12 do
        run_to b (100 + (10 * p));
        b.m <- b.m lxor (1 lsl p)
      done;
      (* cycle 300: a pair change (a 5, b 9) and both pins: the pin record uses the old setting (L615-616): LONG_PIN
         (interval 80), then PAIR (interval 0) *)
      run_to b 300;
      b.m <- b.m lxor 0x220;
      reccfg b ~cfg1:(cfg1_of ~a:5 ~b:9) ();
      run_to b 310;
      b.m <- b.m lxor 0x220 (* SHORT_PIN 13, interval 10 *);
      run_to b 320;
      b.m <- b.m lxor 0xE (* three pins: LONG_PIN *);
      run_to b (320 + 2047);
      b.m <- b.m lxor 1 (* interval 2047: SHORT_PIN *);
      run_to b (4096 + 2048);
      b.m <- b.m lxor 2 (* interval 2048 after the checkpoint at 4096: LONG_PIN (L505) *);
      run_to b 8192;
      b.m <- b.m lxor 0x220 (* the pair after 2048 cycles, in a checkpoint cycle: LONG_PIN + CHECKPOINT *);
      for t = 0 to 7 do
        run_to b (8300 + (10 * t));
        b.op <- Some (t, rnd b 10, rnd b 16)
      done;
      run_to b 8400;
      b.mark <- Some 0xBEEF;
      run_to b 8410;
      reccfg b ~cfg1:(cfg1_of ~a:0 ~b:12) ();
      run_to b 8420;
      reccfg b ~cfg1:0 ();
      run_to b 8430;
      reccfg b ~cfg1:(3 lsl 1) () (* PEN 0, PAIR_A 3: the setting does not change, no record (C9) *);
      run_to b 8440;
      b.recclose <- true;
      run b 10;
      drain b;
      expect_pat b "SHORT_PIN pin 0, interval 100" (lit [ 0x0064 ]);
      for p = 1 to 12 do
        expect_pat b (Printf.sprintf "SHORT_PIN pin %d, interval 10" p) (lit [ (p lsl 11) lor 10 ])
      done;
      expect_pat b "LONG_PIN + PAIR in the RECCFG cycle" (lit [ 0x9DDF; 0x0050; 0xF659; 0x0000 ]);
      expect_pat b "SHORT_PIN 13" (lit [ 0x680A ]);
      expect_pat b "LONG_PIN of three pins" (lit [ 0x9FF1; 0x000A ]);
      expect_pat b "SHORT_PIN after 2047 cycles" (lit [ 0x07FF ]);
      expect_pat b "LONG_PIN after 2048 cycles" (lit [ 0x9FF2; 0x0800 ]);
      expect_pat b "LONG_PIN + CHECKPOINT at 8192" (lit [ 0x9DD2; 0x0800; 0xC902 ]);
      expect_pat b "MARK" (lit [ 0xE800; 0xBEEF; 0x001E ]);
      expect_pat b "PAIR (0, 12)" (lit [ 0xF60C; 0x000A ]);
      expect_pat b "PAIR none" (lit [ 0xF400; 0x000A ]);
      expect_pat b "forced CHECKPOINT + TAPE_END 00" [ Some 0xD000; None; None; Some 0xF000; Some 0x0014 ];
      (* §8.5 L976-979: ARM + LONG_PIN of M(b-2), M(b-1), M(b) *)
      let bb = b.c + 10 in
      run_to b (bb - 2);
      b.m <- 0x1111;
      run b 1;
      b.m <- 0x0AAA;
      run b 1;
      b.m <- 0x1555;
      arm b;
      run b 1;
      run b 20;
      b.m <- b.m lxor 0x10;
      run b 20;
      b.recclose <- true;
      run b 30;
      let cb = (bb + b.cnt_r) land m32 in
      expect_pat b "ARM + 3 LONG_PIN"
        (lit [ 0xE400; cb lsr 16; cb land 0xFFFF; 0x9111; 0; 0x8AAA; 0; 0x9555; 0 ]);
      finish_run b)
    seeds;
  [ "worked example §5.10 literal"; "STREAM tape decoded (complete)"; "BOOT tape decoded (complete)"
  ; "RECCLOSE in BOOT" ]

(* the decoder of this test is a judge: it must reject one illegal sequence per rule C1-C9 (§5.8) *)
let decoder_selftest () =
  let ex = [ 0xE001; 0x1234; 0xABCD; 0x8000; 0; 0x192C; 0xA705; 0; 0x03E8; 0xC901; 0x5A5A; 0x0F0F; 0xD000; 0x1357; 0x2468; 0xF000; 0x0388 ] in
  let run name words =
    let tapes, err = Dec.decode ~cnt_r:0 ~id:0x1234ABCD ~p_boots:[ 15 ] (Array.of_list words) in
    tapes, err, name
  in
  let tapes, err, _ = run "§5.10" ex in
  Chk.check (err = None) "decoder self-test: the worked example §5.10 is rejected: %s"
    (match err with
     | Some e -> e
     | None -> "");
  (match tapes with
   | [ t ] -> Chk.check (t.complete && t.e = Some 5000 && t.cps <> []) "decoder self-test: §5.10 decoded wrongly"
   | _ -> Chk.check false "decoder self-test: §5.10 gives %d tapes" (List.length tapes));
  let replace k v l = List.mapi (fun i x -> if i = k then v else x) l in
  let insert k vs l = List.filteri (fun i _ -> i < k) l @ vs @ List.filteri (fun i _ -> i >= k) l in
  let bad =
    [ "C1", "C1", List.tl ex
    ; "C2 code 14", "C2", replace 5 0x712C ex
    ; "C2 interval 0", "C2", replace 5 0x1800 ex
    ; "C2 code 13 without pair", "C2", replace 5 0x692C ex
    ; "C2 reserved subtype", "C2", insert 5 [ 0xF800; 0x0001 ] ex
    ; "C2 MARK payload", "C2", insert 9 [ 0xE801; 0x0000; 0x0010 ] ex
    ; "C2 PAIR setting", "C2", insert 9 [ 0xF6DD; 0x0010 ] ex
    ; "C3 LONG_PIN for one pin", "C3", replace 5 0x8008 (insert 6 [ 300 ] ex)
    ; "C4 host interval 0 after origin", "C4", insert 5 [ 0xA705; 0; 0 ] ex
    ; "C4 host spacing", "C4", insert 9 [ 0xE800; 0x0001; 0x0002 ] ex
    ; "C5 sequence", "C5", replace 9 0xC902 ex
    ; "C5 P_this", "C5", replace 9 0xCB01 ex
    ; "C5 beyond the scheduled cycle", "C5", replace 8 4000 ex
    ; "C6 TAPE_END alone", "C6", List.filteri (fun i _ -> i < 12) ex @ [ 0xF000; 0x0388 ]
    ; "C6 forced checkpoint not followed by TAPE_END", "C6", replace 15 0x192C ex
    ; "C7 after TAPE_END", "C1/C7", ex @ [ 0x0800 ]
    ; "C8 two host records in a cycle", "C4/C8", insert 9 [ 0xE800; 0x0001; 0x0000 ] ex
    ; "C9 PAIR without change", "C9", insert 9 [ 0xF400; 0x0010 ] ex
    ]
  in
  List.iter
    (fun (name, rule, words) ->
      let _, err, _ = run name words in
      match err with
      | Some e ->
        let has =
          let lr = String.length rule
          and le = String.length e in
          let f = ref false in
          for i = 0 to le - lr do
            if String.sub e i lr = rule then f := true
          done;
          !f
        in
        Chk.check has "decoder self-test %s: rejected for another rule: %s" name e;
        if has then cover "decoder self-test: illegal sequence rejected"
      | None -> Chk.check false "decoder self-test %s: the illegal sequence was accepted" name)
    bad

(* canon: C1-C9 on tapes of random stimulus; RECCFGs that leave the pair setting unchanged (C9, §5.4 L613-615) *)
let g_canon variant =
  decoder_selftest ();
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "canon/%d" seed) () in
      run_to b 50;
      reccfg b ~cfg1:(3 lsl 1) () (* PEN 0, PAIR_A 3: unchanged setting *);
      run_to b 60;
      reccfg b ~cfg1:(cfg1_of ~a:4 ~b:7) ();
      run_to b 70;
      reccfg b ~ps:5 ~cfg1:(cfg1_of ~a:4 ~b:7) () (* only P_STREAM changes: no PAIR *);
      run_to b 80;
      reccfg b ~ps:4 ~cfg1:(cfg1_of ~a:7 ~b:4) () (* a and b swapped: a new setting *);
      run_to b 90;
      trace b ~on:true ~w:4 ~k:0 ();
      activity b ~cycles:20000 ~p_pin:0.03 ~gap:20;
      if Ref.recording b.rf then close_drain b else drain b;
      arm_now b;
      activity b ~cycles:5000 ~p_pin:0.02 ~gap:30;
      if Ref.recording b.rf
      then (
        run_until b ~limit:8 "host spacing" (fun () -> b.c - b.last_host >= 4);
        b.recclose <- true;
        run b 40);
      finish_run b)
    seeds;
  [ "decoder self-test: illegal sequence rejected"; "STREAM tape decoded (complete)"; "BOOT tape decoded (complete)"
  ; "scheduled checkpoint decoded" ]

(* bundle: the order pin, host, checkpoint (§4.4 L509-514); 8 words in one cycle, 9 in b, 5 in R *)
let g_bundle variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "bundle/%d" seed) () in
      run_to b 100;
      b.m <- b.m lxor 3;
      b.op <- Some (6, 0x2AB, 0x1234);
      run_to b 4096;
      b.m <- b.m lxor 3;
      b.op <- Some (0, 0x0FF, 0xBEEF) (* LONG_PIN + HOST_OP + CHECKPOINT: 8 words *);
      run_to b 8192;
      b.m <- b.m lxor 3;
      b.mark <- Some 0x0042 (* LONG_PIN + MARK + CHECKPOINT: 8 words *);
      run_to b 10000;
      reccfg b ~cfg1:(cfg1_of ~a:2 ~b:7) ();
      run_to b 12288;
      b.m <- b.m lxor 3;
      reccfg b ~cfg1:(cfg1_of ~a:3 ~b:8) () (* LONG_PIN + PAIR + CHECKPOINT: 7 words *);
      run_to b 12300;
      b.recclose <- true;
      run b 10;
      drain b;
      arm_now b (* 9 words *);
      run b 50;
      b.recclose <- true;
      run b 30;
      expect_pat b "LONG_PIN + HOST_OP + CHECKPOINT at 4096"
        [ Some 0x8000; Some 3996; Some 0xA0FF; Some 0xBEEF; Some 0; Some 0xC901; None; None ];
      expect_pat b "LONG_PIN + MARK + CHECKPOINT at 8192"
        [ Some 0x8003; Some 4096; Some 0xE800; Some 0x0042; Some 0; Some 0xC902; None; None ];
      expect_pat b "LONG_PIN + PAIR + CHECKPOINT at 12288"
        [ Some 0x8000; Some 2288; Some (0xF400 lor 0x238); Some 0; Some 0xC903; None; None ];
      finish_run b)
    seeds;
  [ "bundle of 8 words accepted"; "bundle of 9 words accepted"; "bundle of 5 words accepted"
  ; "bundle of 7 words accepted"; "pin + host + checkpoint in one cycle" ]

(* interval: tape §4.3 L493-505, §5.5 L630, C4 *)
let g_interval variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "interval/%d" seed) () in
      run_to b 100;
      b.m <- b.m lxor 1;
      b.op <- Some (2, 0x101, 0) (* SHORT_PIN interval 100, HOST_OP interval 0 *);
      run_to b 200;
      b.op <- Some (3, 0x200, 0x1234) (* interval 100 *);
      run_to b 4090;
      b.m <- b.m lxor 2 (* interval 3890: LONG_PIN *);
      run_to b 4100;
      b.m <- b.m lxor 4;
      b.mark <- Some 0x5555 (* interval 4 after the checkpoint at 4096; MARK interval 0 *);
      run_to b 4110;
      b.m <- b.m lxor 8;
      reccfg b ~cfg1:(cfg1_of ~a:1 ~b:2) () (* SHORT_PIN interval 10, PAIR interval 0 *);
      run_to b 4200;
      b.recclose <- true (* TAPE_END interval 90 *);
      run b 30;
      expect_pat b "SHORT_PIN 0 + HOST_OP interval 0" (lit [ 0x0064; 0xA901; 0x0000; 0x0000 ]);
      expect_pat b "HOST_OP interval 100" (lit [ 0xAE00; 0x1234; 0x0064 ]);
      expect_pat b "LONG_PIN interval 3890" (lit [ 0x8003; 3890 ]);
      expect_pat b "SHORT_PIN interval 4 after a checkpoint, MARK interval 0" (lit [ 0x1004; 0xE800; 0x5555; 0x0000 ]);
      expect_pat b "SHORT_PIN + PAIR interval 0" (lit [ 0x180A; 0xF612; 0x0000 ]);
      expect_pat b "TAPE_END interval 90" [ Some 0xD000; None; None; Some 0xF000; Some 90 ];
      cover "interval literals";
      finish_run b)
    seeds;
  [ "interval literals"; "STREAM tape decoded (complete)" ]

(* sched: tape §6.1 L752-781, C5, RD-108; the BOOT window b ... b+4; the counter wrap (L459, L761) *)
let g_sched variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "sched/%d" seed) () in
      run_to b 5000;
      reccfg b ~ps:0 () (* P_STREAM 8 between checkpoints: the checkpoint at 8192 reports it, the schedule stays *);
      run_to b 8704;
      reccfg b ~ps:1 () (* in a checkpoint cycle (CNT = 34 * 256): that checkpoint still reports 8 (RD-108) *);
      run_to b 9300;
      reccfg b ~pb:0 () (* P_BOOT 8 *);
      run_to b 9400;
      b.recclose <- true;
      run b 10;
      expect_pat b "checkpoint at 4096 (P 12/12, sequence 1)" [ Some 0xC901; None; None ];
      expect_pat b "checkpoint at 8192 (P_this 12, P_next 8)" [ Some 0xC802; None; None ];
      expect_pat b "checkpoint at 8448 (P 8/8, sequence 33)" [ Some 0xC021; None; None ];
      expect_pat b "checkpoint at 8704 (P 8/8: the RECCFG of that cycle is not yet in effect)" [ Some 0xC022; None; None ];
      expect_pat b "checkpoint at 8960 (P_this 8, P_next 9)" [ Some 0xC063; None; None ];
      expect_pat b "checkpoint at 9216 (P 9/9, sequence 18)" [ Some 0xC252; None; None ];
      drain b;
      (* a BOOT tape for each k = 0 ... 5 with CNT(b + k) = 0 mod 2^P_BOOT: no checkpoint for k <= 4 *)
      for k = 0 to 5 do
        run_until b ~limit:600 "an ARM cycle" (fun () -> (b.cnt + k) land 255 = 0 && b.c - b.last_host >= 4);
        arm b;
        run b 600;
        b.recclose <- true;
        run_until b ~limit:100 "BOOT CHAIN_EMPTY" (fun () -> b.rf.state = 3 && ce_now b);
        cover (Printf.sprintf "BOOT tape with CNT(b+%d) = 0 mod 2^P_BOOT" k)
      done;
      finish_run b;
      (* the counter wrap in STREAM: CNT(R) = 2^32 - 3000, the checkpoint at CNT = 0 is in R+3000 *)
      b.cnt_r <- (1 lsl 32) - 3000;
      reset b ~cycles:2;
      run_to b 100;
      reccfg b ~ps:0 ~pb:0 ();
      run_to b 3600;
      b.recclose <- true;
      run b 10;
      expect_pat b "checkpoint at the wrap (CNT 0, P 12/8, sequence 0)" [ Some 0xC800; None; None ];
      cover "checkpoint at the counter wrap in STREAM";
      drain b;
      finish_run b;
      (* the counter wrap in BOOT: CNT(R) = 2^32 - 1500 *)
      b.cnt_r <- (1 lsl 32) - 1500;
      reset b ~cycles:2;
      run_to b 100;
      reccfg b ~pb:0 ();
      run_to b 200;
      b.recclose <- true;
      run b 5;
      drain b;
      arm_now b;
      run_to b 2000;
      b.recclose <- true;
      run b 30;
      expect_pat b "BOOT checkpoint at the wrap (CNT 0, P 8/8, sequence 0)" [ Some 0xC000; None; None ];
      cover "checkpoint at the counter wrap in BOOT";
      finish_run b)
    seeds;
  List.init 6 (fun k -> Printf.sprintf "BOOT tape with CNT(b+%d) = 0 mod 2^P_BOOT" k)
  @ [ "checkpoint at the counter wrap in STREAM"; "checkpoint at the counter wrap in BOOT"; "scheduled checkpoint decoded" ]

(* misr: tape §6.2-§6.3: the fold (codes 15-19 forced, 14 and 20 not), m(c+1) snapshot, m(e), BOOT restart *)
let g_misr variant =
  (* the test's own recurrence against the CRC-32 generator: 1, then 32 shifts, gives 0x04C11DB7 *)
  let m = ref (misr_step 0 1) in
  for _ = 1 to 32 do
    m := misr_step !m 0
  done;
  Chk.check (!m = 0x04C11DB7) "misr_step self-test: 0x%08X" !m;
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "misr/%d" seed) () in
      run_to b 200;
      (* pads 0-6 select 15, 16, 17, 18, 19, 14, 20 and drive 1: Q[4:0] = 0, Q[6:5] = 1 *)
      b.q_rand <- false;
      b.uo <- 0x7F;
      b.osel <- List.fold_left (fun acc (j, s) -> acc lor (s lsl (5 * j))) 0
                  (List.mapi (fun j s -> j, s) [ 15; 16; 17; 18; 19; 14; 20 ]);
      b.uio_out <- 0xA5;
      b.uio_oe <- 0x3C;
      b.pc <- 0x123456;
      run_to b 4100;
      b.q_rand <- true;
      run_to b 5000;
      b.recclose <- true;
      run b 10;
      drain b;
      (* BOOT: the MISR restarts from 0 in b; with u(b) = 1 and Q = 0 after, m(b+33) = 0x04C11DB7 *)
      run_until b ~limit:20 "host spacing" (fun () -> b.c - b.last_host >= 4);
      b.q_rand <- false;
      b.uo <- 1;
      b.osel <- 0;
      b.uio_out <- 0;
      b.uio_oe <- 0;
      b.pc <- 0;
      arm b;
      cycle b;
      b.uo <- 0;
      run b 32;
      b.recclose <- true;
      run b 30;
      expect_pat b "forced checkpoint m(b+33) = 0x04C11DB7" (lit [ 0xD000; 0x04C1; 0x1DB7; 0xF000; 33 ]);
      cover "BOOT MISR literal";
      b.q_rand <- true;
      finish_run b)
    seeds;
  [ "BOOT MISR literal"; "scheduled checkpoint decoded"; "STREAM tape decoded (complete)" ]

(* a burst of LONG_PIN records, one per cycle, with the trace port off: the FF queue grows by one word a cycle *)
let burst b k =
  for _ = 1 to k do
    b.m <- b.m lxor 3;
    cycle b
  done

(* toggle one pin a cycle until the recorder stops (overflow), within [limit] cycles *)
let fill_until_stop b ~limit =
  let k = ref 0 in
  while Ref.recording b.rf && !k < limit do
    b.m <- b.m lxor 1;
    cycle b;
    incr k
  done;
  if Ref.recording b.rf then fail b "cycle bound %d reached filling the chain" limit

(* states: tape §8.1 L874-886 *)
let g_states variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "states/%d" seed) () in
      run_to b 100;
      burst b 9;
      b.recclose <- true (* the queue holds about 9 words: the closing sequence takes several cycles *);
      run b 20;
      drain b;
      arm_now b;
      run b 100;
      b.recclose <- true;
      run_until b ~limit:100 "BOOT closed" (fun () -> ce_now b);
      arm_now b (* re-ARM from state 3 *);
      run b 20;
      fill_until_stop b ~limit:(2 * b.s + 100) (* BOOT overflow: SRAM full *);
      run_until b ~limit:100 "BOOT closed" (fun () -> ce_now b);
      cover (if b.rf.ovf then "OVF after a BOOT overflow" else "no OVF after a BOOT overflow?");
      arm_now b (* OVF clears at b+1 *);
      run b 50;
      b.recclose <- true;
      run b 20;
      reset b ~cycles:2;
      fill_until_stop b ~limit:(2 * b.s + 100) (* STREAM overflow -> 2 *);
      run b 20;
      drain b;
      arm_now b;
      run b 20;
      b.recclose <- true;
      run b 20;
      finish_run b)
    seeds;
  [ "RECCLOSE in STREAM"; "RECCLOSE in BOOT"; "overflow in STREAM"; "overflow in BOOT"; "OVF after a BOOT overflow"
  ; "closing words pending after e" ]

(* close: tape §8.3 L906-920; RD-109 *)
let g_close variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "close/%d" seed) () in
      run_to b 50;
      b.recclose <- true (* an empty queue: the 5 closing words enter at once *);
      run b 10;
      drain b;
      arm_now b;
      run b 20;
      burst b 9;
      b.recclose <- true (* BOOT: about 9 words in the queue and the head written in e *);
      run_until b ~limit:100 "BOOT closed" (fun () -> ce_now b);
      reset b ~cycles:2;
      (* RECCLOSE in a cycle whose bundle would be refused (§3.5 L462-463, §8.3 L915): reason 00 *)
      let k = ref 0 in
      while Ref.accepts b.rf ~may_consume:false ~n:1 && !k < 2 * b.s + 100 do
        b.m <- b.m lxor 1;
        cycle b;
        incr k
      done;
      if Ref.accepts b.rf ~may_consume:false ~n:1 then fail b "cycle bound reached filling the chain";
      b.m <- b.m lxor 1;
      b.recclose <- true;
      cycle b;
      cover "RECCLOSE in a cycle whose bundle would be refused";
      run b 20;
      drain b;
      finish_run b)
    seeds;
  [ "RECCLOSE in STREAM"; "RECCLOSE in BOOT"; "RECCLOSE in a cycle whose bundle would be refused"
  ; "closing words pending after e" ]

(* overflow: tape §8.4 L933-945, §9.2 L1098-1109; S_rec 512 and 256 *)
let g_overflow variant =
  List.iter
    (fun (seed, depth) ->
      let b = new_bench ?variant ~depth ~seed ~tag:(Printf.sprintf "overflow/%d/d%d" seed depth) () in
      fill_until_stop b ~limit:(2 * b.s + 100);
      (* nothing after the first refused bundle but its closing sequence (L7) *)
      for k = 1 to 60 do
        b.m <- b.m lxor 1;
        if k = 30 then b.op <- Some (4, 0x100, 0);
        cycle b
      done;
      drain b;
      let words = List.length b.written in
      if words = 12 + b.s
      then cover "STREAM tape of CAP = 12 + S_rec words"
      else fail b "the overflowed STREAM tape has %d words, CAP = %d" words (12 + b.s);
      arm_now b;
      fill_until_stop b ~limit:(2 * b.s + 100);
      run_until b ~limit:100 "BOOT closed" (fun () -> ce_now b);
      if b.rf.wcnt = b.s
      then cover "BOOT overflow with REC_WCNT = S_rec"
      else fail b "BOOT overflow: REC_WCNT %d, S_rec %d" b.rf.wcnt b.s;
      finish_run b)
    [ 1, 9; 2, 9; 1, 8 ];
  [ "bundle accepted with o - r + n = CAP - 7"; "bundle refused with o - r + n = CAP - 6"; "overflow in STREAM"
  ; "overflow in BOOT"; "STREAM tape of CAP = 12 + S_rec words"; "BOOT overflow with REC_WCNT = S_rec" ]

(* accept: the FF-queue term n <= 12 - q + h, empty and origin bundles (§9.2 L1102-1108) *)
let g_accept variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "accept/%d" seed) () in
      run_to b 100;
      let k = ref 0 in
      while List.length b.rf.q < 11 && !k < 40 do
        b.m <- b.m lxor 3;
        cycle b;
        incr k
      done;
      b.m <- b.m lxor 3;
      cycle b (* q = 11, n = 2 = 12 - q + h: accepted *);
      cycle b (* q = 12, an empty bundle *);
      b.m <- b.m lxor 3;
      cycle b (* q = 11 again: accepted *);
      b.m <- b.m lxor 3;
      cycle b (* q = 12, n = 2 > 1: refused by the FF-queue term *);
      run b 20;
      drain b;
      reset b ~cycles:2;
      (* the trace port on: reads take the port, h = 0 in those cycles. At W = 4, k = 0 the serializer takes a word
         every 4 cycles, so the reads recur every 4 cycles: M changes every 5th cycle so that bundles also fall into
         read cycles (every 4th cycle never did: run red3impl2, docs/plans/w6-a1/bm-runs.txt) *)
      trace b ~on:true ~w:4 ~k:0 ();
      for c = 1 to 400 do
        if c mod 5 = 0 then b.m <- b.m lxor 3;
        if c mod 16 = 0 then b.op <- Some (5, 0, rnd b 16);
        cycle b
      done;
      run_until b ~limit:8 "host spacing" (fun () -> b.c - b.last_host >= 4);
      if Ref.recording b.rf then b.recclose <- true;
      run b 10;
      drain b;
      (* the origin bundle is accepted with q = o = h = r = 0 (L1104), here after a full BOOT tape *)
      arm_now b;
      fill_until_stop b ~limit:(2 * b.s + 100);
      run_until b ~limit:100 "BOOT closed" (fun () -> ce_now b);
      arm_now b;
      run b 20;
      b.recclose <- true;
      run b 20;
      finish_run b)
    seeds;
  [ "bundle accepted with n = 12 - q + h"; "empty bundle with q = 12"; "bundle refused by the FF-queue term"
  ; "bundle accepted in a read cycle"; "origin bundle accepted with o + n > CAP - 7" ]

(* chain: CHAIN_EMPTY per mode (§9.2 L1093-1097), CAP *)
let g_chain variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "chain/%d" seed) () in
      run b 20 (* the RESET words in the SRAM FIFO, trace port off: CHAIN_EMPTY = 0 *);
      trace b ~on:true ~w:4 ~k:1 ();
      run_until b ~limit:400 "the RESET words sent" (fun () -> ce_now b);
      (* one word, read from the FIFO by an idle serializer: in DOUT (NWV = 1) while the port may not consume, it is
         the only word of the chain: CHAIN_EMPTY = 0 *)
      b.m <- b.m lxor 1;
      cycle b;
      run_until b ~limit:20 "NWV = 1 with the rest of the chain empty" (fun () ->
        b.rf.nwv && b.rf.count = 0 && b.rf.q = [] && ser_idle b);
      trace b ~on:false ~w:4 ~k:1 ();
      for _ = 1 to 10 do
        if b.rf.nwv && b.rf.count = 0 && b.rf.q = [] then cover "CHAIN_EMPTY 0 only because NWV = 1";
        cycle b
      done;
      trace b ~on:true ~w:4 ~k:1 ();
      run_until b ~limit:100 "serializer busy with an otherwise empty chain" (fun () ->
        (not b.rf.nwv) && b.rf.count = 0 && b.rf.q = [] && not (ser_idle b));
      for _ = 1 to 3 do
        if (not b.rf.nwv) && b.rf.count = 0 && b.rf.q = [] && not (ser_idle b)
        then cover "CHAIN_EMPTY 0 only because the serializer is busy";
        cycle b
      done;
      run_until b ~limit:100 "CHAIN_EMPTY in state 0" (fun () -> ce_now b);
      cover "CHAIN_EMPTY 1 in state 0";
      run b 5;
      trace b ~on:false ();
      burst b 9;
      b.recclose <- true;
      cycle b;
      if b.rf.closing <> [] then cover "CHAIN_EMPTY 0 with closing words pending (STREAM)";
      run b 20;
      drain b;
      arm_now b;
      run b 30;
      if b.rf.q = [] then cover "CHAIN_EMPTY 0 in state 1 with an empty queue";
      burst b 9;
      b.recclose <- true;
      cycle b;
      if b.rf.closing <> [] then cover "CHAIN_EMPTY 0 in state 3 with closing words pending";
      run_until b ~limit:100 "BOOT closed" (fun () -> ce_now b);
      cover "CHAIN_EMPTY 1 in state 3";
      finish_run b)
    seeds;
  [ "CHAIN_EMPTY 0 only because NWV = 1"; "CHAIN_EMPTY 0 only because the serializer is busy"; "CHAIN_EMPTY 1 in state 0"
  ; "CHAIN_EMPTY 0 with closing words pending (STREAM)"; "CHAIN_EMPTY 0 in state 1 with an empty queue"
  ; "CHAIN_EMPTY 0 in state 3 with closing words pending"; "CHAIN_EMPTY 1 in state 3" ]

(* RDBOOT reads of every word below REC_WCNT, one every 3 cycles; DOUT is checked against [Ref] each cycle and
   against the words the DUT wrote at those addresses *)
let rdboot_all b =
  let tbl = Hashtbl.create 64 in
  List.iter2 (fun a w -> if not (Hashtbl.mem tbl a) then Hashtbl.replace tbl a w) b.waddrs b.written;
  for a = 0 to b.rf.wcnt - 1 do
    b.rdb <- Some a;
    cycle b (* the read cycle *);
    cycle b (* DOUT shows the word: the outputs of this cycle *);
    (match Hashtbl.find_opt tbl a with
     | Some w -> chk b (Printf.sprintf "RDBOOT word %d" a) (out b "rec_dout") w
     | None -> fail b "RDBOOT address %d was never written" a);
    run b 1
  done

(* port: the priority read > write > idle and the port table (§9.3 L1144-1167) *)
let g_port variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "port/%d" seed) () in
      trace b ~on:true ~w:4 ~k:0 ();
      run_to b 50;
      burst b 6;
      activity b ~cycles:3000 ~p_pin:0.1 ~gap:20;
      if Ref.recording b.rf then close_drain b else drain b;
      arm_now b;
      activity b ~cycles:300 ~p_pin:0.1 ~gap:20;
      if Ref.recording b.rf
      then (
        run_until b ~limit:8 "host spacing" (fun () -> b.c - b.last_host >= 4);
        b.recclose <- true);
      run_until b ~limit:100 "BOOT closed" (fun () -> ce_now b);
      rdboot_all b;
      finish_run b)
    seeds;
  [ "read cycle with a non-empty FF queue (write deferred)"; "write of the FF-queue head"; "RDBOOT word read"; "take"
  ; "words taken = a prefix of the words written" ]

(* boot: the linear buffer from address 0, REC_WCNT, RDBOOT, re-ARM (§8.5 L976-996, §9.3 L1142-1143) *)
let g_boot variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "boot/%d" seed) () in
      run_to b 50;
      b.recclose <- true;
      run b 5;
      drain b;
      arm_now b;
      activity b ~cycles:1000 ~p_pin:0.05 ~gap:30;
      if Ref.recording b.rf then (run_until b ~limit:8 "host spacing" (fun () -> b.c - b.last_host >= 4); b.recclose <- true);
      run_until b ~limit:100 "BOOT closed" (fun () -> ce_now b);
      rdboot_all b;
      cover "first BOOT tape read back";
      arm_now b (* re-ARM: REC_WCNT and the write address restart at 0 *);
      activity b ~cycles:500 ~p_pin:0.05 ~gap:30;
      if Ref.recording b.rf then (run_until b ~limit:8 "host spacing" (fun () -> b.c - b.last_host >= 4); b.recclose <- true);
      run_until b ~limit:100 "BOOT closed" (fun () -> ce_now b);
      rdboot_all b;
      cover "re-ARM tape read back";
      arm_now b;
      fill_until_stop b ~limit:(2 * b.s + 100);
      run_until b ~limit:100 "BOOT closed" (fun () -> ce_now b);
      rdboot_all b;
      finish_run b)
    seeds;
  [ "first BOOT tape read back"; "re-ARM tape read back"; "RDBOOT word read"; "overflow in BOOT" ]

(* reset: every register of the core R+C (tape §9.6 L1231-1236, T6' L415-422, isa §2.17) *)
let required_regs =
  [ "rec_state_q"; "rec_ovf_q"; "rec_started"; "rec_prev_m"; "rec_hist2"; "rec_ivl"; "rec_p_sched_cpl"; "rec_arm_cnt"
  ; "rec_close_left"; "rec_q"; "rec_wp"; "rec_rp"; "rec_count"; "rec_wcnt_q"; "rec_nwv"; "rec_misr" ]
  @ List.init 12 (fun k -> Printf.sprintf "rec_ffq_%d" k)

let g_reset variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "reset/%d" seed) () in
      trace b ~on:true ~w:2 ~k:1 ();
      activity b ~cycles:600 ~p_pin:0.05 ~gap:20;
      (* a chip reset in the middle of a tape: the tape is truncated, the next starts with RESET (§8.3 L923-926) *)
      reset b ~cycles:1;
      activity b ~cycles:300 ~p_pin:0.05 ~gap:20;
      finish_run b;
      (* every register, found in the circuit (not from a list), poked to a non-zero value *)
      let regs =
        List.filter
          (fun (s : Cyclesim.Traced.internal_signal) ->
            Cyclesim.lookup_reg b.sim s <> None
            && not (List.exists (fun n -> Chk.ends_with ~suffix:"_standin_dout" n) s.mangled_names))
          (Cyclesim.traced b.sim).Cyclesim.Traced.internal_signals
      in
      List.iter
        (fun n ->
          match Chk.find b.sim n with
          | [ s ] -> if Cyclesim.lookup_reg b.sim s = None then fail b "%s is not a register" n
          | l -> fail b "%d registers named %s, expected 1 (hw/README.md 20.3)" (List.length l) n)
        required_regs;
      let ffs = List.fold_left (fun a (s : Cyclesim.Traced.internal_signal) -> a + Signal.width s.signal) 0 regs in
      Printf.printf "   %s: %d registers, %d flip-flops (README 20.3: 322 at depth 9)\n" b.tag (List.length regs) ffs;
      if ffs < 322 then fail b "%d flip-flops, fewer than the 322 of hw/README.md 20.3" ffs;
      List.iter
        (fun (s : Cyclesim.Traced.internal_signal) ->
          match Cyclesim.lookup_reg b.sim s with
          | Some r ->
            let w = Signal.width s.signal in
            Cyclesim.Reg.of_int r (1 + Random.State.int b.rng ((1 lsl min w 30) - 1))
          | None -> ())
        regs;
      b.m <- 0;
      drive b (cur_inp b) ~rst:true;
      before b;
      chk b "MEN in reset (poked state)" (inode b "rec_men") 0;
      chk b "WEN in reset (poked state)" (inode b "rec_wen") 0;
      chk b "REN in reset (poked state)" (inode b "rec_ren") 0;
      edge b;
      List.iter
        (fun (s : Cyclesim.Traced.internal_signal) ->
          match Cyclesim.lookup_reg b.sim s with
          | Some r ->
            let v = Cyclesim.Reg.to_int r in
            if v <> 0
            then fail b "register %s = 0x%X after a reset cycle, expected its reset value 0" (Chk.name_of s) v
            else cover "register cleared by one reset cycle"
          | None -> ())
        regs;
      (* one more reset cycle through the bench (the model restarts); the next cycle is R with the RESET bundle *)
      reset b ~cycles:1;
      run b 200;
      b.recclose <- true;
      run b 20;
      expect_pat b "RESET bundle in R" (lit [ 0xE001; 0x1234; 0xABCD; 0x8000; 0 ]);
      finish_run b)
    seeds;
  [ "register cleared by one reset cycle"; "STREAM tape decoded (truncated)"; "STREAM tape decoded (complete)" ]

(* random: seeded random stimulus of every kind *)
let g_random variant =
  List.iter
    (fun seed ->
      let b = new_bench ?variant ~seed ~tag:(Printf.sprintf "random/%d" seed) () in
      for _ = 1 to 40 do
        (match Random.State.int b.rng 4 with
         | 0 -> trace b ~on:(Random.State.bool b.rng) ~w:(List.nth [ 1; 2; 4 ] (Random.State.int b.rng 3)) ~k:(Random.State.int b.rng 3) ()
         | _ -> ());
        activity b ~cycles:(100 + Random.State.int b.rng 900) ~p_pin:(Random.State.float b.rng 0.1) ~gap:(4 + Random.State.int b.rng 40);
        if b.c - b.last_host >= 4
        then
          if Ref.recording b.rf && Random.State.int b.rng 4 = 0
          then b.recclose <- true
          else if b.rf.state >= 2 && ce_now b && Random.State.int b.rng 2 = 0
          then arm b
          else if b.rf.state = 3 && ce_now b && b.rf.wcnt > 0
          then b.rdb <- Some (Random.State.int b.rng b.rf.wcnt);
        cycle b;
        if b.rf.state >= 2 && Random.State.int b.rng 3 = 0 then drain b
      done;
      finish_run b)
    [ 1; 2; 3 ];
  [ "STREAM tape decoded (complete)"; "BOOT tape decoded (complete)"; "scheduled checkpoint decoded"; "take" ]

let groups =
  [ "records", g_records; "canon", g_canon; "bundle", g_bundle; "interval", g_interval; "sched", g_sched
  ; "misr", g_misr; "states", g_states; "close", g_close; "overflow", g_overflow; "accept", g_accept
  ; "chain", g_chain; "port", g_port; "boot", g_boot; "reset", g_reset; "random", g_random ]

let () =
  let usage () =
    Printf.eprintf "usage: %s GROUP [good|VARIANT]\n  GROUP = %s\n  VARIANT = %s\n" Sys.argv.(0)
      (String.concat " " (List.map fst groups))
      (String.concat " " (List.map fst Rec.Variant.planted));
    exit 2
  in
  let g, v =
    match Sys.argv with
    | [| _; g |] | [| _; g; "good" |] -> g, None
    | [| _; g; v |] -> g, Some v
    | _ -> usage ()
  in
  let f =
    match List.assoc_opt g groups with
    | Some f -> f
    | None -> usage ()
  in
  let variant =
    match v with
    | None -> None
    | Some v ->
      (match List.assoc_opt v Rec.Variant.planted with
       | Some x -> Some x
       | None -> usage ())
  in
  Chk.start
    (Printf.sprintf "test_recorder %s %s" g
       (match v with
        | Some v -> v
        | None -> "good"));
  let required = ref [] in
  Chk.guard g (fun () -> required := f variant);
  List.iter (fun name -> Chk.covered name (cover_count name)) !required;
  Chk.finish ()
