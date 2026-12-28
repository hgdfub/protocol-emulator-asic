(* The tape decoder (forerunner of T7): the decoding procedure of tape.md 5.9 with the canonical-form rules C1-C9
   of 5.8, for STREAM tapes (CNT(c) = c, origin R = cycle 0, first checkpoint P = 12). A BOOT tape (ARM) needs
   the container of 13.1 and is refused.

   [decode words] returns the tapes of the word sequence in order (a new tape starts at each RESET), or raises
   [Bad (i, reason)] at the first non-canonical word i; reason starts with the rule ("C1".."C9", "ARM").
   Readings (docs/plans/w3-wp8a-tdd/questions.txt):
   - C1: the LONG_PIN of RESET carries M(R) = 0 (5.7: "the synchronizers are reset, so M(R) is 0"); an encoder
     cannot produce another value, so another value is refused (Q1).
   - C6: TAPE_END reason 01 only after OVERFLOW, reason 00 only without it; reasons 10, 11 are illegal values
     (C2); a RECCLOSE TAPE_END and an OVERFLOW have interval >= 1, since records of cycles >= e (c_o) are not
     written (8.3, 8.4) (Q2).
   - a RESET inside a tape ends that tape as truncated (a chip reset, 8.3) and starts the next one (Q3).
   - a word sequence that ends inside a record, or before TAPE_END, is a truncated tape; the words of an
     incomplete last record are counted in [partial] and not decoded (Q3).
   Interval 0 of a host record after a non-pin record is refused under C4 (it also covers C8: at most one host
   record per cycle, after the pin record). *)
open Modelrun_model
module M = Model

exception Bad of int * string

type cp = { cyc : int; misr : int; forced : bool; widx : int }

(* Closed e: RECCLOSE, cycles [0, e) covered; Overflow c_o: cycles [0, c_o) covered; Truncated x: no TAPE_END,
   last record in cycle x *)
type ending = Closed of int | Overflow of int | Truncated of int

type recinfo = { r_widx : int; r_len : int; r_kind : string; r_cycle : int }

type tape = {
  design_id : int;
  format : int;
  first_word : int;
  n_words : int;
  pins : (int * int) list;                      (* (cycle, new M), first (0, M(R)) *)
  ops : (int * M.op) list;                      (* (cycle, OP) *)
  marks : (int * int) list;                     (* (cycle, host tag) *)
  pairs : (int * (int * int) option) list;      (* (cycle of the PAIR record, new setting); effective next cycle *)
  cps : cp list;                                (* scheduled ones, then the forced one *)
  ending : ending;
  partial : int;
  recs : recinfo list;
}

let tape_format = 0x001
let p_stream_reset = 12
let sp = Printf.sprintf
let bad i fmt = Printf.ksprintf (fun m -> raise (Bad (i, m))) fmt
let cnt c = c land 0xFFFF_FFFF

let popcount x =
  let rec go x n = if x = 0 then n else go (x land (x - 1)) (n + 1) in
  go x 0

(* the pair-setting payload of 5.7: [9] PEN, [8] 0, [7:4] a, [3:0] b *)
let pair_of_payload wi p =
  let pen = (p lsr 9) land 1 and z = (p lsr 8) land 1 and a = (p lsr 4) land 0xF and b = p land 0xF in
  if z <> 0 then bad wi "C2: pair-setting payload bit 8 is must-be-zero";
  if pen = 0 then begin
    if a <> 0 || b <> 0 then bad wi "C2: pair setting with PEN = 0 needs a = b = 0 (a = %d, b = %d)" a b;
    None
  end
  else begin
    if a = b || a > 12 || b > 12 then bad wi "C2: pair setting a = %d, b = %d (needs a <> b and a, b <= 12)" a b;
    Some (a, b)
  end

type kind = KOrigin | KPin | KHost | KCp | KOverflow
type phase = Open | After_overflow of int | After_forced of int * int * int option  (* misr, widx, c_o *)

let is_reset w0 = w0 lsr 13 = 7 && (w0 lsr 10) land 7 = 0

let decode (w : int array) : tape list =
  let n = Array.length w in
  Array.iteri (fun i x -> if x < 0 || x > 0xFFFF then bad i "not a 16-bit word") w;
  let out = ref [] and i = ref 0 in
  while !i < n do
    let start = !i in
    let w0 = w.(start) in
    if w0 lsr 13 = 7 && (w0 lsr 10) land 7 = 1 then
      bad start "ARM: a BOOT tape needs the container of tape.md 13.1; this decoder reads STREAM tapes only";
    if not (is_reset w0) then begin
      if !out = [] then bad start "C1: a tape starts with RESET (0x%04X)" w0
      else bad start "C7: after TAPE_END only a new origin record may follow (0x%04X)" w0
    end;
    if start + 5 > n then bad start "the word sequence ends inside the origin record (RESET + LONG_PIN)";
    let fmt = w0 land 0x3FF in
    if fmt <> tape_format then bad start "C1: TAPE_FORMAT 0x%03X is not this decoder's 0x%03X" fmt tape_format;
    let design_id = (w.(start + 1) lsl 16) lor w.(start + 2) in
    let lp = w.(start + 3) in
    if lp lsr 13 <> 4 then bad (start + 3) "C1: RESET is followed by its LONG_PIN (0x%04X)" lp;
    if w.(start + 4) <> 0 then bad (start + 4) "C4: the LONG_PIN of RESET has interval 0 (%d)" w.(start + 4);
    if lp land 0x1FFF <> 0 then bad (start + 3) "C1: M(R) = 0x%04X; the synchronizers are reset, M(R) is 0" (lp land 0x1FFF);
    i := start + 5;
    let m = ref 0 and last_timed = ref 0 and last_kind = ref KOrigin and pair = ref None in
    let p_cur = ref p_stream_reset and next_cp = ref (1 lsl p_stream_reset) and last_host = ref None in
    let pins = ref [ (0, 0) ] and ops = ref [] and marks = ref [] and pairs = ref [] and cps = ref [] in
    let recs = ref [ { r_widx = start; r_len = 5; r_kind = "RESET"; r_cycle = 0 } ] in
    let ending = ref None and partial = ref 0 and phase = ref Open in
    let rec_ wi len kind c = recs := { r_widx = wi; r_len = len; r_kind = kind; r_cycle = c } :: !recs in
    (* the cycle of a timed record; C5: nothing beyond the next scheduled checkpoint before that checkpoint *)
    let timed wi interval =
      let c = !last_timed + interval in
      if c > !next_cp then
        bad wi "C5: a timed record in cycle %d, beyond the scheduled checkpoint of cycle %d before it" c !next_cp;
      c
    in
    let host wi interval what =
      if interval = 0 && !last_kind <> KPin then
        bad wi "C4: %s with interval 0 not directly after a pin record of its cycle (C8: one host record per cycle)" what;
      let c = timed wi interval in
      (match !last_host with
       | Some h when c - h < 4 -> bad wi "C4: %s in cycle %d, %d cycles after the previous host record (L1: >= 4)" what c (c - h)
       | _ -> ());
      last_host := Some c; last_timed := c; last_kind := KHost;
      c
    in
    (* true if [k] words are there; else the tape is truncated inside this record *)
    let have k = if !i + k <= n then true else begin partial := n - !i; i := n; false end in
    let truncated () =
      ending := Some (Truncated (match !phase with After_overflow co | After_forced (_, _, Some co) -> co - 1 | _ -> !last_timed))
    in
    while !ending = None && !i < n do
      let wi = !i in
      let w0 = w.(wi) in
      let top = w0 lsr 13 in
      match !phase with
      | After_overflow co ->
        if top = 6 && (w0 lsr 12) land 1 = 1 then begin
          if have 3 then begin
            if w0 land 0xFFF <> 0 then bad wi "C2: forced CHECKPOINT payload is must-be-zero (0x%03X)" (w0 land 0xFFF);
            phase := After_forced ((w.(wi + 1) lsl 16) lor w.(wi + 2), wi, Some co);
            rec_ wi 3 "FORCED_CP" co; i := wi + 3
          end
        end
        else bad wi "C6: OVERFLOW is followed directly by a forced CHECKPOINT (0x%04X)" w0
      | After_forced (misr, cwi, co) ->
        if top = 7 && (w0 lsr 10) land 7 = 4 then begin
          if have 2 then begin
            let p = w0 land 0x3FF and iv = w.(wi + 1) in
            if p lsr 2 <> 0 then bad wi "C2: TAPE_END payload bits [9:2] are must-be-zero (0x%03X)" p;
            let reason = p land 3 in
            if reason > 1 then bad wi "C2: TAPE_END reason %d is not 00 (RECCLOSE) or 01 (overflow)" reason;
            (match co with
             | Some co ->
               if reason <> 1 || iv <> 0 then
                 bad wi "C6: after OVERFLOW, TAPE_END has reason 01 and interval 0 (reason %d, interval %d)" reason iv;
               cps := { cyc = co; misr; forced = true; widx = cwi } :: !cps;
               rec_ wi 2 "TAPE_END" co;
               ending := Some (Overflow co)
             | None ->
               if reason <> 0 then bad wi "C6: TAPE_END reason 01 without OVERFLOW";
               if iv = 0 then bad wi "C6: TAPE_END of RECCLOSE with interval 0 (the end cycle is not covered)";
               let e = timed wi iv in
               cps := { cyc = e; misr; forced = true; widx = cwi } :: !cps;
               (* the forced checkpoint's record gets the end cycle *)
               recs := List.map (fun r -> if r.r_widx = cwi then { r with r_cycle = e } else r) !recs;
               rec_ wi 2 "TAPE_END" e;
               ending := Some (Closed e));
            i := wi + 2
          end
        end
        else bad wi "C6: a forced CHECKPOINT is followed directly by TAPE_END (0x%04X)" w0
      | Open ->
        if top < 4 then begin
          (* SHORT_PIN *)
          let code = (w0 lsr 11) land 0xF and iv = w0 land 0x7FF in
          if iv = 0 then bad wi "C2: SHORT_PIN with interval 0";
          if code >= 14 then bad wi "C2: SHORT_PIN pin code %d" code;
          let delta =
            if code = 13 then
              (match !pair with
               | Some (a, b) -> (1 lsl a) lor (1 lsl b)
               | None -> bad wi "C2: SHORT_PIN code 13 while no pair is configured")
            else 1 lsl code
          in
          let c = timed wi iv in
          m := !m lxor delta; pins := (c, !m) :: !pins; last_timed := c; last_kind := KPin;
          rec_ wi 1 "SHORT_PIN" c; i := wi + 1
        end
        else if top = 4 then begin
          (* LONG_PIN *)
          if have 2 then begin
            let v = w0 land 0x1FFF and iv = w.(wi + 1) in
            if iv = 0 then bad wi "C4: LONG_PIN with interval 0 outside RESET and ARM";
            let c = timed wi iv in
            let delta = v lxor !m in
            if delta = 0 then bad wi "C3: LONG_PIN without a change of M";
            if popcount delta = 1 && iv <= 2047 then bad wi "C3: LONG_PIN for a single-pin change after %d cycles (SHORT_PIN applies)" iv;
            (match !pair with
             | Some (a, b) when delta = (1 lsl a) lor (1 lsl b) && iv <= 2047 ->
               bad wi "C3: LONG_PIN for a same-cycle flip of the pair (SHORT_PIN code 13 applies)"
             | _ -> ());
            m := v; pins := (c, v) :: !pins; last_timed := c; last_kind := KPin;
            rec_ wi 2 "LONG_PIN" c; i := wi + 2
          end
        end
        else if top = 5 then begin
          (* HOST_OP *)
          if have 3 then begin
            let op = { M.typ = (w0 lsr 10) land 7; addr = w0 land 0x3FF; data = w.(wi + 1) } in
            let c = host wi w.(wi + 2) "HOST_OP" in
            ops := (c, op) :: !ops; rec_ wi 3 "HOST_OP" c; i := wi + 3
          end
        end
        else if top = 6 then begin
          if have 3 then begin
            let misr = (w.(wi + 1) lsl 16) lor w.(wi + 2) in
            if (w0 lsr 12) land 1 = 1 then begin
              if w0 land 0xFFF <> 0 then bad wi "C2: forced CHECKPOINT payload is must-be-zero (0x%03X)" (w0 land 0xFFF);
              phase := After_forced (misr, wi, None); rec_ wi 3 "FORCED_CP" (-1); i := wi + 3
            end
            else begin
              let pt = ((w0 lsr 9) land 7) + 8 and pn = ((w0 lsr 6) land 7) + 8 and seq = w0 land 63 in
              if pt <> !p_cur then bad wi "C5: CHECKPOINT P_this %d; the previous checkpoint's P_next (or the origin's P) is %d" pt !p_cur;
              let per = 1 lsl pt in
              let lo = if !last_kind = KCp then !last_timed + 1 else !last_timed in
              let c = (lo + per - 1) / per * per in
              let c = if c = 0 then per else c in   (* the checkpoint-free window of a STREAM tape: R *)
              if c <> !next_cp then bad wi "C5: CHECKPOINT decodes to cycle %d; the scheduled cycle is %d" c !next_cp;
              let want = (cnt c lsr pt) land 63 in
              if seq <> want then bad wi "C5: CHECKPOINT sequence %d; CNT(%d)[%d:%d] = %d" seq c (pt + 5) pt want;
              cps := { cyc = c; misr; forced = false; widx = wi } :: !cps;
              next_cp := ((c lsr pn) + 1) lsl pn; p_cur := pn; last_timed := c; last_kind := KCp;
              rec_ wi 3 "CHECKPOINT" c; i := wi + 3
            end
          end
        end
        else begin
          (* CONTROL *)
          let sub = (w0 lsr 10) land 7 and p = w0 land 0x3FF in
          match sub with
          | 0 -> truncated ()   (* a chip reset: the next tape starts here *)
          | 1 -> bad wi "ARM: a BOOT tape needs the container of tape.md 13.1; this decoder reads STREAM tapes only"
          | 2 ->
            if have 3 then begin
              if p <> 0 then bad wi "C2: MARK payload is must-be-zero (0x%03X)" p;
              let c = host wi w.(wi + 2) "MARK" in
              marks := (c, w.(wi + 1)) :: !marks; rec_ wi 3 "MARK" c; i := wi + 3
            end
          | 3 ->
            if have 2 then begin
              if p <> 0 then bad wi "C2: OVERFLOW payload is must-be-zero (0x%03X)" p;
              let iv = w.(wi + 1) in
              if iv = 0 then bad wi "C6: OVERFLOW with interval 0 (the refused cycle has no written record)";
              let co = timed wi iv in
              last_timed := co; last_kind := KOverflow; phase := After_overflow co;
              rec_ wi 2 "OVERFLOW" co; i := wi + 2
            end
          | 4 -> bad wi "C6: TAPE_END is preceded directly by a forced CHECKPOINT"
          | 5 ->
            if have 2 then begin
              let s = pair_of_payload wi p in
              if s = !pair then bad wi "C9: PAIR record without a change of the pair setting";
              let c = host wi w.(wi + 1) "PAIR" in
              pairs := (c, s) :: !pairs; pair := s; rec_ wi 2 "PAIR" c; i := wi + 2
            end
          | _ -> bad wi "C2: reserved CONTROL subtype %d" sub
        end
    done;
    if !ending = None then truncated ();
    let ending = match !ending with Some e -> e | None -> Truncated !last_timed in
    out :=
      { design_id; format = fmt; first_word = start; n_words = !i - start; pins = List.rev !pins; ops = List.rev !ops;
        marks = List.rev !marks; pairs = List.rev !pairs; cps = List.rev !cps; ending; partial = !partial;
        recs = List.rev !recs }
      :: !out
  done;
  List.rev !out

(* M in each cycle 0 .. n-1 (constant between pin records) and the OP of each cycle *)
let m_per_cycle (t : tape) (n : int) : int array =
  let a = Array.make n 0 in
  let rec fill = function
    | [] -> ()
    | (c, v) :: rest ->
      let stop = match rest with (c2, _) :: _ -> min c2 n | [] -> n in
      for k = max c 0 to stop - 1 do a.(k) <- v done;
      fill rest
  in
  fill t.pins;
  a

let op_per_cycle (t : tape) (n : int) : M.op option array =
  let a = Array.make n None in
  List.iter (fun (c, o) -> if c >= 0 && c < n then a.(c) <- Some o) t.ops;
  a
