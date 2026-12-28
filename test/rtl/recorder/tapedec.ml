(* W6-A2 (role 甲, 2026-12-01): the tape decoder of docs/specs/tape.md §5.9 with the canonical-form checks C1-C9 of
   §5.8, for test_trace.ml (hw/README.md 22.8). The body below is module Dec of test_recorder.ml (W6-A1, written from
   the tape text, lines 373-634 at commit bf0dd9b0), copied with its indentation removed and nothing else changed, so
   that the committed W6-A1 test file stays as it is; m32, popcount and setting_bits are copied from the same file.
   decode ~cnt_r ~id ~p_boots words: every word written since reset release, in order -> (tapes, error) *)

let m32 = 0xFFFFFFFF

let popcount x =
  let rec go x n = if x = 0 then n else go (x land (x - 1)) (n + 1) in
  go x 0

let setting_bits s = (1 lsl ((s lsr 4) land 15)) lor (1 lsl (s land 15))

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
