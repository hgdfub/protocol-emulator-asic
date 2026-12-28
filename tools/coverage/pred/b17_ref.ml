(* Batch b17-ref: SIM bins of area REF (W4-N role 己, batch 4, 2026-11-22; contract tools/coverage/pred/README.md
   P.3-P.5): REF-001 to 010 (10 predicates). Written from isa 4.22 (the UART transmit and I2C master listings and their
   preconditions), 7.5.4 (H = P - 1 for the transmitter; the I2C high time [ceil(H)+4, ceil(H)+5) from the SCL
   threshold crossing, low time floor(P) or ceil(P)), 7.9 (the RX word layout: [0] PE, [n:1] data LSB at 1, [n+1] the
   received parity bit, [13:n+2] 0, [14] FE, [15] BRK), 10.6.1, 10.6.5 and 10.6.6 (the reference receive firmware,
   its host configuration, the tick gaps 5, 3, 7, r = 2, CTL CRC_INIT applied at tick 1, the frame-error path, the
   format change), 2.4 (ISR inserts: LSB first at ISR_CNT, MSB first shift left), 2.12 (NOSTALL: a PUSH into a full RX
   FIFO is dropped, OVERRUN, no stall), 2.15.3 and 2.15.5 (host configuration and register writes), without the
   model's code. The receive predicates follow the firmware at its listing addresses (PC as held in a retire row is
   the address of the retiring word) and decode the RX line themselves: the start edge t0 is the first row with the
   line (VIS[INSEL[1]]) 0 after 1, bit k of the frame (k = 0 start) is the line in row t0 + kN + (N-1)/2 with N =
   P/256 (the peers of these stimuli send N = P = 8 cycles per bit exactly); the format (m = TR = n + p, parity none
   if BE_CTL.CRC_EN = 0, else odd if CRC_RESID[0] = 1, else even), H and P are those held in the anchor row. *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

let b2i b = if b then 1 else 0
let ceil256 x = (x + 255) / 256
let popc x = let rec go x a = if x = 0 then a else go (x lsr 1) (a + (x land 1)) in go x 0
let hit_l b l = if b then [ l ] else []
let par_of v i = if not (cfg_bit v i 0x08 4) then 0 else if cfg_bit v i 0x0C 0 then 1 else 2

(* ---- the reference receive firmware of isa 10.6.6, per core ---- *)
type rxs = {
  line : (int, int) Hashtbl.t;  (* VIS[INSEL[1]] by row: the RX line as the firmware's direct samples read it *)
  mutable fall : int;  (* the last row r with line(r) = 0 and line(r-1) = 1 *)
  mutable iss : int;  (* the issue row of the instruction in execution *)
  mutable d : int;  (* the anchor row of the current frame (the start WAIT, PC 1, met with ANC); -1 none *)
  mutable t0 : int;  (* its start edge: the last falling edge at the anchor *)
  mutable log : (int * int * int) list;  (* retires since the anchor, newest first: row, PC, issue row *)
  mutable ticks : int list;  (* NCO tick rows since the anchor *)
  mutable rqf : int list;  (* rows since the anchor in which REQ.CRC_INIT fell (1 before, 0 after) *)
  mutable fm : int * int * int * int;  (* m = TR, parity (0 none, 1 odd, 2 even), H raw, P (clamped) as held at the anchor *)
  mutable pw : int option;  (* the word this frame pushed (RXF entry after the push) *)
}

type ev = Anchor  (* a start WAIT met with ANC in this row; the record is still that of the previous frame *) | Push of int * int option * bool  (* PC, pushed word, FIFO full *)

let rx0 () = { line = Hashtbl.create 1024; fall = -1; iss = -1; d = -1; t0 = -1; log = []; ticks = []; rqf = []; fm = (0, 0, 0, 0); pw = None }

let fmt_of v i =
  (Option.value ~default:(-1) (cb v i "TR"), par_of v i, Option.value ~default:0 (nco_h_raw v i), Option.value ~default:0 (nco_p v i))

(* [rx_track f ()]: the per-core records; f v i s ev is called at the events and returns the labels of the row *)
let rx_track (f : P.view -> int -> rxs -> ev -> string list) () =
  let st = Array.init 3 (fun _ -> rx0 ()) in
  fun (v : P.view) ->
    if v.P.rst then (Array.iteri (fun i _ -> st.(i) <- rx0 ()) st; [])
    else
      uniq
        (List.concat_map
           (fun i ->
              let s = st.(i) and r = v.P.row in
              (match vin v i 1, vin_prev v i 1 with
               | Some a, Some b -> Hashtbl.replace s.line r a; if a = 0 && b = 1 then s.fall <- r
               | Some a, None -> Hashtbl.replace s.line r a
               | _ -> ());
              if issue_x v i then s.iss <- r;
              if tick v i then s.ticks <- r :: s.ticks;
              if cb v i "REQ.CRC_INIT" = Some 1 && ca v i "REQ.CRC_INIT" = Some 0 then s.rqf <- r :: s.rqf;
              if not (retire_x v i) then []
              else
                match cb v i "PC", cb v i "DOUT" with
                | Some 1, Some 0x6A10 when anchor v i ->
                  let out = f v i s Anchor in
                  s.d <- r; s.t0 <- s.fall; s.log <- [ (r, 1, s.iss) ]; s.ticks <- []; s.rqf <- []; s.fm <- fmt_of v i; s.pw <- None;
                  out
                | Some pc, Some w ->
                  s.log <- (r, pc, s.iss) :: s.log;
                  if w = 0xC680 && (pc = 0x10 || pc = 0x1C) then begin
                    let n = Option.value ~default:(-1) (cb v i "RXF.COUNT") in
                    let full = n >= depth v in
                    let word = if n >= 0 && not full then ca v i (sp "RXF.%d" n) else None in
                    s.pw <- word;
                    f v i s (Push (pc, word, full))
                  end
                  else []
                | _ -> [])
           cores)

(* bit k of the decoded frame (k = 0 start), -1 if the row is not recorded *)
let dbit s nc k = Option.value ~default:(-1) (Hashtbl.find_opt s.line (s.t0 + (nc * k) + ((nc - 1) / 2)))

(* the isa 7.9 word of the decoded frame in format (m, par, _, p): Some (n, data, parity bit, first stop bit, word) *)
let exp_word s (m, par, _, p) =
  let nc = p / 256 in
  let pb = if par = 0 then 0 else 1 in
  let n = m - pb in
  if s.t0 < 0 || nc < 1 || n < 1 || n > 12 then None
  else
    let bits = List.init (m + 2) (dbit s nc) in
    if List.exists (fun x -> x < 0) bits then None
    else
      let b k = List.nth bits k in
      let data = List.fold_left (fun a j -> a lor (b (1 + j) lsl j)) 0 (List.init n Fun.id) in
      let parbit = if pb = 1 then b (1 + n) else 0 in
      let stop = b (1 + m) in
      let ones = popc data + parbit in
      let pe = match par with 1 -> b2i (ones land 1 = 0) | 2 -> b2i (ones land 1 = 1) | _ -> 0 in
      let fe = 1 - stop in
      let brk = b2i (fe = 1 && data = 0 && parbit = 0) in
      Some (n, data, parbit, stop, pe lor (data lsl 1) lor (parbit lsl (n + 1)) lor (fe lsl 14) lor (brk lsl 15))

(* REF-002's claims on one frame record (isa 10.6.5, 10.6.6): the normal path PC 1, 2, 3, 4, 5, 6, (7, 8, 9) m times,
   0xA .. 0x10; anchored exactly (d = t0); every sample (the JMP P1 at 3, the INBs at 8, the JMP !P1 at 0xF) inside
   its bit; tick gaps (issue of the next WAIT TICK - retire of the previous) g0 = 5, 3 .. 3, 7; every WAIT TICK (2, 7,
   0xE) stalls and is released by a tick in the row before its retire; the INBC !CRCOK (0xD) retires before the tick
   that releases 0xE; CTL CRC_INIT (5) retires after tick 0 and before tick 1, and REQ.CRC_INIT falls in tick 1's row *)
let frame_good ?(g0 = 5) (s : rxs) =
  let m, _, _, p = s.fm in
  let nc = p / 256 in
  let lg = List.rev s.log in
  let pcs = List.map (fun (_, pc, _) -> pc) lg in
  let want = [ 1; 2; 3; 4; 5; 6 ] @ List.concat (List.init (max m 0) (fun _ -> [ 7; 8; 9 ])) @ [ 0xA; 0xB; 0xC; 0xD; 0xE; 0xF; 0x10 ] in
  m >= 1 && nc >= 1 && s.d >= 0 && s.d = s.t0 && pcs = want
  &&
  let a = Array.of_list lg in
  let rw k = (fun (r, _, _) -> r) a.(k) and is k = (fun (_, _, x) -> x) a.(k) in
  let inbit r k = r >= s.t0 + (nc * k) && r < s.t0 + (nc * (k + 1)) in
  let w7 j = 6 + (3 * j) and i8 j = 7 + (3 * j) in
  let ia = 6 + (3 * m) in
  let id = ia + 3 and ie = ia + 4 and i_f = ia + 5 in
  let tick_before r = List.mem (r - 1) s.ticks in
  let waits = 1 :: ie :: List.init m w7 in
  inbit (rw 2) 0
  && List.for_all (fun j -> inbit (rw (i8 j)) (j + 1)) (List.init m Fun.id)
  && inbit (rw i_f) (m + 1)
  && is (w7 0) - rw 1 = g0
  && List.for_all (fun j -> is (w7 (j + 1)) - rw (w7 j) = 3) (List.init (m - 1) Fun.id)
  && is ie - rw (w7 (m - 1)) = 7
  && List.for_all (fun k -> is k < rw k && tick_before (rw k)) waits
  && rw id < rw ie - 1
  && rw 4 > rw 1 - 1
  && rw 4 < rw (w7 0) - 1
  && List.mem (rw (w7 0) - 1) s.rqf

(* REF-002 (cases H = 1.0, 4.0): at the anchor d' of the next frame: the previous frame was an 8N1 frame (TR 8, parity
   none, P = 8.0) that met frame_good, and d' is its next start edge t0 + 10N anchored exactly (R2 with back-to-back
   frames); label by H as held at the previous anchor *)
let ref002 ?g0 () =
  rx_track
    (fun v _ s e ->
       match e with
       | Anchor ->
         let m, par, h, p = s.fm in
         if s.d >= 0 && v.P.row = s.fall && s.fall = s.t0 + (p / 256 * (m + 2)) && p = 0x800 && m = 8 && par = 0 && frame_good ?g0 s then
           (match h with 0x100 -> [ "1.0" ] | 0x400 -> [ "4.0" ] | _ -> [])
         else []
       | Push _ -> [])
    ()

(* REF-004: at an anchor d' of the start WAIT: the record before it holds exactly the anchor (PC 1), the tick-0 WAIT
   (PC 2) and the JMP P1 (PC 3) with the line high in the JMP's row, so the JMP was taken and the start WAIT re-issued;
   d' is a start edge, anchored exactly. [via_p1] (plant): the re-arm through the WAIT P1 at 0. Fix 5 (review
   docs/plans/w4-n-pred4-review/review.md 3.3, ruling 80): the record's own anchor is exact (d = t0) and the JMP's row
   lies inside the start bit of that edge, t0 <= r3 < t0 + N (N = P/256 as held at that anchor), so the line was high
   again at the start-bit centre, not a later bit of a real frame *)
(* fix 6 (2026-11-23, ruling 87 (d)): [exact] false is the plant ref004-late-anchor (the record's own anchor not
   required to be exact, d = t0 dropped); the predicate passes true *)
let ref004_w ~via_p1 ~exact () =
  rx_track
    (fun v _ s e ->
       match e with
       | Anchor ->
         let pcs = List.rev_map (fun (_, pc, _) -> pc) s.log in
         let r3 = match s.log with (r, 3, _) :: _ -> r | _ -> -1 in
         let _, _, _, p = s.fm in
         let nc = p / 256 in
         hit
           (s.d >= 0 && pcs = (if via_p1 then [ 1; 2; 3; 0 ] else [ 1; 2; 3 ]) && r3 >= 0 && Hashtbl.find_opt s.line r3 = Some 1 && v.P.row = s.fall
            && ((not exact) || s.d = s.t0) && r3 >= s.t0 && r3 < s.t0 + nc)
       | Push _ -> [])
    ()

let ref004 ?(via_p1 = false) () = ref004_w ~via_p1 ~exact:true ()

(* REF-005: a push on the frame-error path (PC 0x1C) of a frame whose decoded first stop bit is 0 and whose data are
   not all 0: the pushed word is the isa 7.9 word of the decoded frame, with FE 1 and BRK [brk] (0; plant 1) *)
let ref005 ?(brk = 0) () =
  rx_track
    (fun _ _ s e ->
       match e with
       | Push (0x1C, Some w, false) -> (
           match exp_word s s.fm with
           | Some (_, data, _, stop, x) -> hit (stop = 0 && data <> 0 && w = x && fld w 14 14 = 1 && fld w 15 15 = brk)
           | None -> [])
       | _ -> [])
    ()

(* REF-006 (cases odd, even): a push on the normal path (PC 0x10) of a frame whose decoded first stop bit is 1 and
   whose parity bit is wrong: the pushed word is the isa 7.9 word with PE 1; label by the parity mode at the anchor.
   [swap] (plant): the parity sense of the reference swapped *)
let ref006 ?(swap = false) () =
  rx_track
    (fun _ _ s e ->
       match e with
       | Push (0x10, Some w, false) -> (
           let m, par, h, p = s.fm in
           let par' = if swap && par > 0 then 3 - par else par in
           match exp_word s (m, par', h, p) with
           | Some (_, _, _, 1, x) when par > 0 && w = x && w land 1 = 1 -> [ (if par = 1 then "odd" else "even") ]
           | _ -> [])
       | _ -> [])
    ()

(* REF-007 (cases n = 5 .. 9 x parity none, odd, even: labels 5N .. 9E): a push on the normal path (PC 0x10) of a
   frame whose decoded first stop bit is 1 and whose data are neither all 0 nor all 1: the pushed word is the isa 7.9
   word of the decoded frame. [no_shift] (plant): the reference without the PE insert (data at [n-1:0], parity at n) *)
let ref007_labels = List.concat_map (fun n -> List.map (fun c -> sp "%d%c" n c) [ 'N'; 'O'; 'E' ]) [ 5; 6; 7; 8; 9 ]

(* fix 6 (2026-11-23, ruling 87 (d)): [par1] false is the plant ref007-parity-bit-any (the parity bit 1 not required in
   the parity formats); the predicate passes true *)
let ref007_w ~no_shift ~par1 () =
  rx_track
    (fun _ _ s e ->
       match e with
       | Push (0x10, Some w, false) -> (
           let _, par, _, _ = s.fm in
           match exp_word s s.fm with
           (* fix 5 (review docs/plans/w4-n-pred4-review/review.md 3.4, ruling 80): d(n-1) = 1 and, in the parity formats,
              the received parity bit 1, so that the field boundaries of the format carry a 1 (width and offset of the
              data field and the parity position are shown) *)
           | Some (n, data, parbit, 1, x)
             when data <> 0 && data <> mask n && n >= 5 && n <= 9 && (data lsr (n - 1)) land 1 = 1 && (par = 0 || parbit = 1 || not par1) ->
             let x = if no_shift then data lor (parbit lsl n) else x in
             hit_l (w = x) (sp "%d%c" n (match par with 1 -> 'O' | 2 -> 'E' | _ -> 'N'))
           | _ -> [])
       | _ -> [])
    ()

let ref007 ?(no_shift = false) () = ref007_w ~no_shift ~par1:true ()

(* REF-008: at the anchor d' of the next frame: the previous frame pushed (PC 0x10) the isa 7.9 word of its decoded
   line with first stop bit 1, its line holds a second stop bit 1 after the first, and d' = t0 + (m + 1 + stops)N,
   the start edge right after the second stop bit, anchored exactly. [stops] 2 (plant: 1) *)
let ref008 ?(stops = 2) () =
  rx_track
    (fun v _ s e ->
       match e with
       | Anchor -> (
           let m, _, _, p = s.fm in
           let nc = p / 256 in
           let pushed = match s.log with (_, 0x10, _) :: _ -> true | _ -> false in
           match exp_word s s.fm with
           | Some (_, _, _, 1, x) ->
             hit (s.d >= 0 && s.d = s.t0 && pushed && s.pw = Some x && dbit s nc (m + 2) = 1 && v.P.row = s.fall && s.fall = s.t0 + (nc * (m + 1 + stops)))
           | _ -> [])
       | Push _ -> [])
    ()

(* REF-009: a PUSH ISR of the firmware (PC 0x10) that finds the RX FIFO full (RXF.COUNT = depth as held): it retires
   in its issue row (no stall), the count and every entry stay, OVERRUN rises (0 before, 1 after). [stall] (plant):
   the reference with a stall. Fix 5 (review docs/plans/w4-n-pred4-review/review.md 3.1, ruling 80): the push closes a
   frame of the isa 10.6.6 receiver (rx_track: a record that starts at a PC-1 anchor by 0x6A10 and follows the normal
   path 1 .. 6, (7, 8, 9) m times, 0xA .. 0x10, the path of frame_good without its timing terms), not any PUSH ISR at
   PC 0x10 *)
let ref009 ?(stall = false) () =
  rx_track
    (fun v i s e ->
       match e with
       | Push (0x10, _, true) ->
         let m, _, _, _ = s.fm in
         let pcs = List.rev_map (fun (_, pc, _) -> pc) s.log in
         let want = [ 1; 2; 3; 4; 5; 6 ] @ List.concat (List.init (max m 0) (fun _ -> [ 7; 8; 9 ])) @ [ 0xA; 0xB; 0xC; 0xD; 0xE; 0xF; 0x10 ] in
         let dep = depth v in
         hit
           (s.d >= 0 && m >= 1 && pcs = want
            && cb v i "RXF.COUNT" = Some dep
            && issue_x v i <> stall
            && ca v i "RXF.COUNT" = Some dep
            && List.for_all (fun k -> ca v i (sp "RXF.%d" k) = cb v i (sp "RXF.%d" k)) (List.init dep Fun.id)
            && cb v i "OVERRUN" = Some 0
            && ca v i "OVERRUN" = Some 1)
       | _ -> [])
    ()

(* REF-010: per core, from a STOP of the running core: while it is halted, at least one host WCFG to it, WREG Y, WREG
   TR and WREG PC = 0, then START; the first push on the normal path (PC 0x10) after it carries the isa 7.9 word of its
   decoded frame in the new format (as held at that frame's anchor), with first stop bit 1, and the new (m, parity)
   differs from the one held at the STOP. [old] (plant): the reference in the format held at the STOP. Fix 5 (review
   docs/plans/w4-n-pred4-review/review.md 3.5, ruling 80): (a) a WCFG counts only if it lands: the register after holds
   the written data under its stored-bit mask (Pv2.stored_ok) and OP_REJ does not rise in the row; (b) the (m, parity)
   held in the START row equals the one held at the frame's anchor, so the new format comes from the halted rewrite *)
type chg = { mutable cw : bool; mutable wy : bool; mutable wt : bool; mutable wp : bool; ofm : int * int }

(* fix 6 (2026-11-23, ruling 87 (d)): [start_fmt] false is the plant ref010-start-format-any (part (b) dropped: the
   format held at the frame's anchor need not be the one held in the START row); the predicate passes true *)
let ref010_w ~old ~start_fmt () =
  let ch = Array.make 3 None and armed = Array.make 3 None in
  let inner =
    rx_track
      (fun _ i s e ->
         match e with
         | Push (0x10, Some w, false) -> (
             match armed.(i) with
             | Some ((om, op), sfm) -> (
                 armed.(i) <- None;
                 let m, par, h, p = s.fm in
                 let f = if old then (om, op, h, p) else s.fm in
                 match exp_word s f with Some (_, _, _, 1, x) -> hit ((m, par) <> (om, op) && ((not start_fmt) || (m, par) = sfm) && w = x) | _ -> [])
             | None -> [])
         | _ -> [])
      ()
  in
  fun v ->
    if v.P.rst then (Array.fill ch 0 3 None; Array.fill armed 0 3 None);
    List.iter
      (fun i ->
         if (not v.P.rst) && stop_op v i && run_b v i = Some 2 then
           ch.(i) <- Some { cw = false; wy = false; wt = false; wp = false; ofm = (Option.value ~default:(-1) (cb v i "TR"), par_of v i) }
         else
           match ch.(i) with
           | Some c when halted_b v i ->
             (match wcfg v with
              | Some (u, a, d) when u = i -> (match ca v i (cfgn a) with Some y when stored_ok a d y && not (rej_rise v) -> c.cw <- true | _ -> ())
              | _ -> ());
             (match wreg v with
              | Some (u, 1, _) when u = i -> c.wy <- true
              | Some (u, 2, _) when u = i -> c.wt <- true
              | Some (u, 3, 0) when u = i -> c.wp <- true
              | _ -> ());
             if start_ok v i then begin
               armed.(i) <- (if c.cw && c.wy && c.wt && c.wp then Some (c.ofm, (Option.value ~default:(-1) (cb v i "TR"), par_of v i)) else None);
               ch.(i) <- None
             end
           | _ -> ())
      cores;
    inner v

let ref010 ?(old = false) () = ref010_w ~old ~start_fmt:true ()

(* REF-001: per core, the vp0 out level after each row (OUT[0]) and its start edges (1 before, 0 after, in the row of
   the listing's start-bit SETV vp0=0, 0xC810; a data bit 0 after a 1 is not a start edge); at a start edge s': the
   previous start edge s has s' - s = 72 + stop (8 bits of 8 cycles and a stop bit of [stop] = 10 cycles;
   plant 9), level 0 over [s, s + 8), bit j of the character over [s + 8(j+1), s + 8(j+2)) (the boundaries ceil((k+1)P)
   at P = 8.0), 1 over [s + 72, s'); the character is the word of the last PULL OSR (PC 0) before s. Fix 5 (review
   docs/plans/w4-n-pred4-review/review.md 3.2, ruling 80): P = 0x000800 and H = 0x000700 as held in the anchor row of
   the measured character (the ANCHOR 0x4510 at PC 1 retiring in s - 1, which also ties s to the listing), and P
   0x000800 still held in s' (was: P and H as held in s', one character late) *)
type txs = {
  olv : (int, int) Hashtbl.t;
  mutable s : int;
  mutable ch : int;
  mutable chs : int;
  mutable arow : int;  (* the row of the last ANCHOR at PC 1 *)
  mutable aph : (int * int) option;  (* P and H (raw) as held there *)
  mutable sph : (int * int) option;  (* those of the anchor right before s (None if s had none in s - 1) *)
}

let ref001 ?(stop = 10) () =
  let z () = { olv = Hashtbl.create 512; s = -1; ch = -1; chs = -1; arow = -1; aph = None; sph = None } in
  let st = Array.init 3 (fun _ -> z ()) in
  fun (v : P.view) ->
    if v.P.rst then (Array.iteri (fun i _ -> st.(i) <- z ()) st; [])
    else
      hit
        (List.mem true @@ List.map
           (fun i ->
              let t = st.(i) and r = v.P.row in
              let o_a = Option.map (fun o -> o land 1) (ca v i "OUT") and o_b = Option.map (fun o -> o land 1) (cb v i "OUT") in
              (match o_a with Some o -> Hashtbl.replace t.olv r o | None -> ());
              (match wret v i, cb v i "PC" with
               | Some w, Some 0 when is_pull w && fld w 6 5 = 0 -> (match cb v i "TXF.0" with Some x -> t.ch <- x | None -> ())
               | Some 0x4510, Some 1 ->
                 t.arow <- r;
                 t.aph <- (match nco_p_raw v i, nco_h_raw v i with Some p, Some h -> Some (p, h) | _ -> None)
               | _ -> ());
              if not (o_a = Some 0 && o_b = Some 1 && wret v i = Some 0xC810) then false
              else begin
                let lv k = Hashtbl.find_opt t.olv k in
                let const a b x = List.for_all (fun k -> lv k = Some x) (List.init (max 0 (b - a)) (fun j -> a + j)) in
                let ok =
                  t.s >= 0 && t.chs >= 0 && t.sph = Some (0x800, 0x700) && nco_p_raw v i = Some 0x800 && r - t.s = 72 + stop
                  && const t.s (t.s + 8) 0
                  && List.for_all (fun j -> const (t.s + (8 * (j + 1))) (t.s + (8 * (j + 2))) ((t.chs lsr j) land 1)) (List.init 8 Fun.id)
                  && const (t.s + 72) r 1
                in
                t.s <- r;
                t.chs <- t.ch;
                t.sph <- (if t.arow = r - 1 then t.aph else None);
                ok
              end)
           cores)

(* REF-003: per core, a rise of VIS[INSEL[0]] (SCL) in row c_r, with OUT[0] = 1 as held (released) and an anchoring
   WAIT on P0 met in c_r; then the next fall of OUT[0] after a row (the side-set) in c_f and its next rise in c_u: hit
   in c_u if (c_f + 1) - (c_r - 1) = ceil(H) + k (the line is low from edge c_f + 1; the crossing's sub-cycle time lies
   in (c_r - 2, c_r - 1] because VIS(c) is the pad sampled at edge c - 1, so the high time is then in [ceil(H) + k,
   ceil(H) + k + 1)) with k = 4 (plant 3), and c_u - c_f is floor(P) or ceil(P); H and P as held in c_r *)
type i2s = { mutable cr : int; mutable hc : int; mutable pf : int; mutable pcl : int; mutable cf : int }

let ref003 ?(k = 4) () =
  let z () = { cr = -1; hc = 0; pf = 0; pcl = 0; cf = -1 } in
  let st = Array.init 3 (fun _ -> z ()) in
  fun (v : P.view) ->
    if v.P.rst then (Array.iteri (fun i _ -> st.(i) <- z ()) st; [])
    else
      hit
        (List.mem true @@ List.map
           (fun i ->
              let t = st.(i) and r = v.P.row in
              let o_b = Option.map (fun o -> o land 1) (cb v i "OUT") and o_a = Option.map (fun o -> o land 1) (ca v i "OUT") in
              let res = ref false in
              (if vin v i 0 = Some 1 && vin_prev v i 0 = Some 0 then
                 match wait_met_ret v i, nco_h v i, nco_p v i with
                 | Some w, Some h, Some p when anchor v i && cidx w = 9 && cinv w = 0 && o_b = Some 1 ->
                   t.cr <- r; t.hc <- ceil256 h; t.pf <- p / 256; t.pcl <- ceil256 p; t.cf <- -1
                 | _ -> t.cr <- -1);
              (if t.cr >= 0 && r > t.cr then
                 if t.cf < 0 then (if o_b = Some 1 && o_a = Some 0 then t.cf <- r)
                 else if o_b = Some 0 && o_a = Some 1 then begin
                   res := t.cf + 1 - (t.cr - 1) = t.hc + k && (r - t.cf = t.pf || r - t.cf = t.pcl);
                   t.cr <- -1
                 end);
              !res)
           cores)

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } and l id ls f = { P.id; cases = P.Labels ls; make = f } in
  [ s "REF-001" (ref001 ?stop:None); l "REF-002" [ "1.0"; "4.0" ] (ref002 ?g0:None); s "REF-003" (ref003 ?k:None);
    s "REF-004" (ref004 ?via_p1:None); s "REF-005" (ref005 ?brk:None); l "REF-006" [ "odd"; "even" ] (ref006 ?swap:None);
    l "REF-007" ref007_labels (ref007 ?no_shift:None); s "REF-008" (ref008 ?stops:None); s "REF-009" (ref009 ?stall:None);
    s "REF-010" (ref010 ?old:None) ]

(* ---- stimuli (core0) ---- *)

(* corrected after run r4cd (docs/plans/w4-n-pred4/raw/r4cd-20261122194926.txt lines 1072-1097: every REF expectation
   never, with the real predicates as with the stubs of r3): the first stimuli put their host OPs at counters 10-100,
   inside the post-reset scrub (SCRUB_CYCLES = 256 cycles from the reset release, isa 3.13, line 1359: start and step
   are refused while it runs, host operations are answered BUSY, no OP), so no program, configuration or START
   reached the core and no core ran. Every counter below (OPs, frames, line levels) is now offset by [sh] = 300, so
   every OP lies after the scrub; the hand counts in the comments are relative to sh, unchanged *)
let sh = 300
let shs evs = List.map (fun (c, o) -> (c + sh, o)) evs

(* isa 10.6.6, 31 words at 0x00 .. 0x1E *)
let rx_words =
  [ 0x4A00; 0x6A10; 0x4000; 0x0A01; 0xD040; 0xD181; 0xCF04; 0x4000; 0xC520; 0xC007; 0xCF01; 0xAA00; 0xD000; 0x7180; 0x4000; 0x2A11;
    0xC680; 0xD040; 0xCF04; 0xBBFF; 0xA00E; 0x6580; 0xC015; 0xCE0F; 0xB3FE; 0x4580; 0x261C; 0x4580; 0xC680; 0x4A00; 0x0501 ]

(* its host configuration (isa 10.6.6): VPIN_IN 0x0330 (vp1 = vp2 = input 3 = V bit 3), SHIFT_CTL 0x1000, BE_PINS
   0x0008, BE_CTL 0x0002 / 0x0012, BE_FMT 0x0020, CRC_POLY 1, CRC_INIT 0, CRC_RESID 1 for odd parity else 0, NCO_PER
   0x000800, NCO_H h, WRAP 0x1001; par 0 none, 1 odd, 2 even *)
let rx_cfg ~par ~h =
  [ (0x11, 0x0330); (0x00, 0x1000); (0x13, 0x0008); (0x08, if par = 0 then 0x0002 else 0x0012); (0x0D, 0x0020); (0x09, 0x0001);
    (0x0A, 0x0000); (0x0C, if par = 1 then 1 else 0); (0x02, 0x0800); (0x04, h); (0x10, 0x1001) ]

(* the bits of one frame, start first: 0, n data bits LSB first, the parity bit (wrong if [bad]), [stops] stop bits
   (the first 0 if [stop0]) *)
let fbits ?(bad = false) ?(stop0 = false) ?(stops = 1) ~n ~par data =
  let d = List.init n (fun j -> (data lsr j) land 1) in
  let ones = popc (data land mask n) in
  let pb = match par with 1 -> b2i (ones land 1 = 0) | 2 -> b2i (ones land 1 = 1) | _ -> -1 in
  let pb = if bad && pb >= 0 then 1 - pb else pb in
  [ 0 ] @ d @ (if pb >= 0 then [ pb ] else []) @ List.init stops (fun k -> if k = 0 && stop0 then 0 else 1)

(* the RX line on V bit 3: idle 1 from counter 2 (V is 0 in the two cycles after a reset block, Stim S4 / RD-74:
   corrected after run r2, whose stimuli stopped at row 3); frames (first counter, bits) at 8 counters per bit; [lows]
   further low ranges *)
let rx_vs ?(lows = []) frames =
  let tbl = Hashtbl.create 2048 in
  List.iter
    (fun (t0, bits) -> List.iteri (fun k b -> if b = 0 then for j = 0 to 7 do Hashtbl.replace tbl (sh + t0 + (8 * k) + j) () done) bits)
    frames;
  List.iter (fun (a, b) -> for c = a to b do Hashtbl.replace tbl (sh + c) () done) lows;
  fun c -> if c < 2 || Hashtbl.mem tbl c then 0 else 8

(* program 10..40, configuration 50..60, WREG Y 0x1000 (70) and TR m (71), START 100: RUN from 102, the WAIT P1 at 0
   met in 102 (line high), the start WAIT issued in 103 *)
let rx_stim ?lows ?(ext = []) ~len ~m ~par ~h frames =
  stim ~len:(len + sh) ~vs:(rx_vs ?lows frames)
    (shs (prog 0 0 10 rx_words @ cfgs 0 50 (rx_cfg ~par ~h) @ [ (70, B.wreg 0 1 0x1000); (71, B.wreg 0 2 m); (100, B.ctrl 0 1) ] @ ext))

let f8 = fbits ~n:8 ~par:0

(* hand counts (isa 7.5.4, 10.6.6; P = 8.0): an exact anchor d = t0, ACC(d+1) = p - max(H, 0x100), so tick 0 is in
   x0 = d + ceil(H) and tick k in x0 + 8k; a WAIT TICK retires in x + 1, its j = 1 sample in x + 2; the stop sample of
   an m-bit frame is in c = x0 + 8(m+1) + 2, the normal-path PUSH in c + 1, the start WAIT issues in c + 2 (r = 2); the
   frame-error path pushes in c + 35 - 2m (no break). *)

(* ref-h1 (REF-002 1.0): 8N1, H 1.0, three back-to-back frames at 200, 280, 360: the second anchor 280 *)
let s_h1 = rx_stim ~len:480 ~m:8 ~par:0 ~h:0x100 [ (200, f8 0x5A); (280, f8 0xC3); (360, f8 0x81) ]

(* ref-h4 (REF-002 4.0, REF-009): 8N1, H 4.0 (r = r_max = 2: the start WAIT issues in d + 80 = the next start edge),
   ten back-to-back frames from 200, no host pop: frames 1-8 fill the RX FIFO (depth 8), frame 9 (t0 840) pushes in
   840 + 4 + 72 + 3 = 919 into a full FIFO *)
let s_h4 =
  rx_stim ~len:1040 ~m:8 ~par:0 ~h:0x400
    (List.mapi (fun k d -> (200 + (80 * k), f8 d)) [ 0x5A; 0xC3; 0x81; 0x3C; 0x99; 0x66; 0xF0; 0x0F; 0xA5; 0x5A ])

(* ref-err (REF-005, REF-004): 8N1, H 2.0; frame 200 good; frame 280 (data 0x5A) with stop bit 0: stop sample in 356,
   frame-error push in 356 + 19 = 375, WAIT P1 met in 376 (line high from 360), start WAIT issued in 378; a low glitch
   in 420-422: anchor 420, tick 0 in 422, JMP P1 in 424 sees the line high, start WAIT re-issued in 425; frame 460:
   anchor 460 (REF-004) *)
let s_err = rx_stim ~len:600 ~m:8 ~par:0 ~h:0x200 ~lows:[ (420, 422) ] [ (200, f8 0x3C); (280, fbits ~stop0:true ~n:8 ~par:0 0x5A); (460, f8 0xA5) ]

(* ref-pe-o / ref-pe-e (REF-006): 8O1 / 8E1 (TR 9), H 2.0; frame 200 good, frame 288 with the parity bit wrong: its
   push in 288 + 2 + 80 + 3 = 373 *)
let s_pe par = rx_stim ~len:420 ~m:9 ~par ~h:0x200 [ (200, fbits ~n:8 ~par 0x5A); (288, fbits ~bad:true ~n:8 ~par 0x5A) ]

(* ref-2stop (REF-008): 8N2 from the peer (11 bits per frame), H 2.0, frames at 200, 288, 376: the second anchor 288 *)
let s_2stop = rx_stim ~len:500 ~m:8 ~par:0 ~h:0x200 (List.mapi (fun k d -> (200 + (88 * k), fbits ~stops:2 ~n:8 ~par:0 d)) [ 0x5A; 0xC3; 0x81 ])

(* ref-fmt (REF-007, REF-010): H 2.0; 15 blocks, one per format (n, parity) with one frame at ft k = 140 + 130k (data
   with both levels, d0 = d(n-1) = 1, and the parity bit 1 in the parity formats); block 0 by the initial
   configuration (5N), then before block k: STOP in ft(k-1) + 100 (the core waits at the start WAIT), WCFG SHIFT_CTL
   0x1000, BE_CTL, CRC_RESID, WREG Y 0x1000, TR m, PC 0, START in ft(k-1) + 107 (isa 10.6.6 "Format change"); the
   normal-path push of block k in ft k + 2 + 8(m+1) + 3 = ft k + 8m + 13 *)
let fmts =
  [ (5, 0, 0x13); (5, 1, 0x1B); (5, 2, 0x13); (6, 0, 0x25); (6, 1, 0x2D); (6, 2, 0x25); (7, 0, 0x4B); (7, 1, 0x4B); (7, 2, 0x5B); (8, 0, 0x97);
    (8, 1, 0x93); (8, 2, 0x97); (9, 0, 0x12D); (9, 1, 0x129); (9, 2, 0x12D) ]

let ft k = 140 + (130 * k)
let mfmt n par = n + if par = 0 then 0 else 1

(* corrected after run r5cd (stimulus error, no expectation changed): without host pops the RX FIFO (depth 8) was full
   after the pushes of blocks 0-7, and the normal-path PUSH of block 8 (7E) and of every later block found it full and
   dropped its word (NOSTALL), so REF-007 7E .. 9E were never (raw/r5cd-20261122212406.txt lines 1106-1112) while 5N ..
   7O were OK; a host POP of core0 in ft(k-1) + 108 (after the START of block k, before its frame) now empties the FIFO
   before every push *)
let s_fmt =
  let frames = List.mapi (fun k (n, par, d) -> (ft k, fbits ~n ~par d)) fmts in
  let chg =
    List.concat
      (List.mapi
         (fun k (n, par, _) ->
            if k = 0 then []
            else
              let b = ft (k - 1) + 100 in
              [ (b, B.ctrl 0 2); (b + 1, B.wcfg 0 0x00 0x1000); (b + 2, B.wcfg 0 0x08 (if par = 0 then 0x0002 else 0x0012));
                (b + 3, B.wcfg 0 0x0C (if par = 1 then 1 else 0)); (b + 4, B.wreg 0 1 0x1000); (b + 5, B.wreg 0 2 (mfmt n par));
                (b + 6, B.wreg 0 3 0); (b + 7, B.ctrl 0 1); (b + 8, B.pop 0) ])
         fmts)
  in
  rx_stim ~ext:chg ~len:2100 ~m:5 ~par:0 ~h:0x200 frames

(* ref-tx (REF-001): the isa 4.22 transmit listing at 0x00-0x09, WRAP 0x0900, SHIFT_CTL 0 (OSR LSB first, AUTOPULL 0,
   NOSTALL 0), NCO_PER 0x000800, NCO_H 0x000700; a preamble at 0x20: SETX vp0=1 (out 1, oe 1: idle high), JMP 0; PC
   0x20; characters 0x55, 0xA3, 0x0F pushed before START 100: SETX 102, JMP 103, PULL 104, ANCHOR 105 = d, SETV vp0=0
   in 106 = s; tick 0 in d + 7, so data bit j is output in s + 8(j+1), the stop bit in s + 72, the stop WAIT retires in
   d + 80, PULL d + 81, ANCHOR d + 82, the next start edge in s + 82 = 188 *)
let tx_stim ~h ext =
  stim ~len:(400 + sh)
    @@ shs (prog 0 0 10 [ 0xC600; 0x4510; 0xC810; 0x8008; 0x4000; 0xC400; 0xC004; 0x4000; 0xC811; 0x4000 ]
     @ prog 0 0x20 20 [ 0xCA11; 0x0500 ]
     @ cfgs 0 30 [ (0x00, 0x0000); (0x02, 0x0800); (0x04, h); (0x10, 0x0900) ]
     @ [ (40, B.wreg 0 3 0x20); (41, B.push 0 0x55); (42, B.push 0 0xA3); (43, B.push 0 0x0F); (100, B.ctrl 0 1) ] @ ext)

let s_tx = tx_stim ~h:0x0700 []

(* ---- stimuli of fix 5 (2026-11-23; review docs/plans/w4-n-pred4-review/review.md 3.1-3.5, ruling 80), the review's
   situations; written before the predicates were changed ----
   ref-tx-h (3.2, REF-001): ref-tx with NCO_H 0x0680 (6.5) in the configuration and a host NCO_H 0x0700 in 150 (no
   restart, isa 2.15.3). Character 0x55 is anchored in 105 with H = 6.5: x_k = 105 + ceil(6.5 + 8k) = 112 + 8k, the
   ticks of H = 7.0, so the line is that of ref-tx; the character measured at the next start edge 188 ran at H = 6.5,
   the one measured at 270 (0xA3, anchored in 187) at H = 7.0. The old reading took H as held in 188 *)
let s_txh = tx_stim ~h:0x0680 [ (150, B.wcfg 0 0x04 0x0700) ]

(* ref-rnd (3.1, REF-009): a program that is not the listing: 0x00-0x07 PUSH ISR, 0x08-0x0F LDI X,#0, 0x10 PUSH ISR,
   0x11 PARK; SHIFT_CTL 0x1000 (NOSTALL); START 50: PC 0 in 52, the eight pushes fill the RX FIFO in 52-59, the PUSH at
   PC 0x10 in 68 finds it full (dropped, OVERRUN 0 -> 1, no stall); the old reading counted 68 *)
let s_rnd =
  stim ~len:(400 + sh)
    (shs (prog 0 0 10 (List.init 8 (fun _ -> 0xC680) @ List.init 8 (fun _ -> 0x8000) @ [ 0xC680; 0x6500 ]) @ cfgs 0 40 [ (0x00, 0x1000) ] @ [ (50, B.ctrl 0 1) ]))

(* ref-h9 (3.3, REF-004): one 8N1 frame 0xA5 at 200 with H = 9.0: anchor 200 (exact), tick 0 in 209, the WAIT TICK
   retires 210, the JMP P1 retires 211 and reads bit 1 (rows 208-215, d0 = 1): taken, the start WAIT re-issued; d1 = 0
   makes the line fall in 216: anchor 216. The start bit was low over all of 200-207: a real frame sampled late, not a
   false start; the old reading counted 216 *)
let s_h9 = rx_stim ~len:300 ~m:8 ~par:0 ~h:0x0900 [ (200, f8 0xA5) ]

(* ref-fmt2 (3.5, REF-010): ref-fmt cut to blocks 0 (5N, 0x13 at 140) and 1 (6N, 0x25 at 270), block 1 by STOP 240, a
   host WCFG VPIN_IN 0x033D in 241 (INSEL0 = 13: rejected, isa 2.15.3, the register keeps 0x0330), WREG Y 0x1000 244,
   TR 6 245, PC 0 246, START 247, POP 248: only TR changed the format (5N -> 6N), and the one configuration write was
   refused; the push of block 1 in 270 + 8 * 6 + 13 = 331. The old reading counted any WCFG while halted *)
let s_fmt2 =
  rx_stim ~len:400 ~m:5 ~par:0 ~h:0x200
    ~ext:[ (240, B.ctrl 0 2); (241, B.wcfg 0 0x11 0x033D); (244, B.wreg 0 1 0x1000); (245, B.wreg 0 2 6); (246, B.wreg 0 3 0); (247, B.ctrl 0 1); (248, B.pop 0) ]
    [ (140, fbits ~n:5 ~par:0 0x13); (270, fbits ~n:6 ~par:0 0x25) ]

(* ref-i2c (REF-003): the isa 4.22 I2C master read listing at 0x00-0x0B and PARK at 0x0C; preamble at 0x20: SETX
   vp0=1, vp1=1, SETV vp0=0 (SCL low: the listing's entry state), JMP 0; SHIFT_CTL 0x0B99 (OSR and ISR MSB first, THR
   9, AUTOPUSH), NCO_PER 16.0, NCO_H 6.0, VPIN_IN 0x0021 (SCL = V bit 1, SDA = V bit 2), VPIN_OD 0x3, TR 0x0FFF, Y 0,
   PC 0x20, START 100. The slave stretches: V[1] (the bus SCL) rises in c_r = 140 + 36k (k = 0 .. 8), after the
   master's release, and falls 12 later (after the master pulls it low); SDA high. From c_r = d: tick 0 in d + 6, the
   side-set INB in d + 8 (c_f), tick 1 in d + 22, the SETV release in d + 24 (c_u); the next WAIT P0 issues in d + 25
   with the bus low: first hit c_u = 164 *)
let s_i2c =
  let scl c = c >= 140 && c < 140 + (36 * 9) && (c - 140) mod 36 < 12 in
  stim ~len:(500 + sh)
    ~vs:(fun c -> if c < 2 then 0 else (b2i (scl (c - sh)) lsl 1) lor 4) (* V 0 in counters 0, 1 (Stim S4, after run r2) *)
    @@ shs (prog 0 0 10 [ 0x99FE; 0x2703; 0x99FF; 0x8009; 0xC420; 0x4000; 0xC811; 0x4930; 0x0570; 0x4000; 0xC530; 0xC004; 0x6500 ]
     @ prog 0 0x20 30 [ 0xCA33; 0xC810; 0x0500 ]
     @ cfgs 0 40 [ (0x00, 0x0B99); (0x02, 0x1000); (0x04, 0x0600); (0x11, 0x0021); (0x12, 0x0003) ]
     @ [ (50, B.wreg 0 2 0x0FFF); (51, B.wreg 0 1 0); (52, B.wreg 0 3 0x20); (100, B.ctrl 0 1) ])

(* ---- stimuli of fix 6 (2026-11-23, ruling 87 (d); review docs/plans/w4-n-pred5-review/review.md section 6): one per
   fix-5 condition of REF-004, REF-007 and REF-010 that had no red case; each is green on the predicate (Never) and red
   on a plant that drops that one condition (predictions below). Hand counts as above (P = 8.0, H = 2.0) ----
   ref-late (REF-004 "d = t0"): 8N1 frames 0xA5 at 200 and 0x3C at 320; a low range 277-280. Frame 200: anchor 200
   (exact), stop sample 276, push 277, the start WAIT issues in 278 with the line low since 277: met at once, a late
   anchor d = 278 with t0 = 277 (the fall). Tick 0 in 278 + 2 = 280, the WAIT TICK retires 281, the JMP P1 in 282
   reads the line high (the low range ended in 280): taken, the start WAIT re-issued in 283; frame 320 falls in 320:
   anchor 320, exact. At 320 the record is PC 1, 2, 3 with the line high in the JMP's row 282, which lies inside the
   start bit of t0 = 277 (277 <= 282 < 285), but its anchor was late (278 <> 277): not counted; without d = t0 the
   plant counts 320 *)
let s_late = rx_stim ~len:420 ~m:8 ~par:0 ~h:0x200 ~lows:[ (277, 280) ] [ (200, f8 0xA5); (320, f8 0x3C) ]

(* ref-pe-e2 (REF-007 "parity bit 1"): 8E1 (TR 9), H 2.0, one frame 0x81 at 200: d0 = d7 = 1 (the data-width term
   holds), two ones, so the even parity bit is 0: not counted; the plant without "parity bit 1" counts its push in
   200 + 2 + 80 + 3 = 285 (the word is right) *)
let s_pe_e2 = rx_stim ~len:420 ~m:9 ~par:2 ~h:0x200 [ (200, fbits ~n:8 ~par:2 0x81) ]

(* ref-fmt3 (REF-010 part (b)): ref-fmt2 with a write that lands and the format change after the START: block 0 (5N,
   0x13 at 140); STOP 240; host WCFG VPIN_IN 0x0330 in 241 (the value it holds: accepted, it lands); WREG Y 0x1000 244,
   TR 5 245 (m unchanged), PC 0 246, START 247 (format 5N held in the START row), POP 248; then, with the core running
   (waiting at its start WAIT), host BE_CTL 0x0012 (parity on) in 255 and CRC_RESID 1 (odd) in 256: B1 registers whose
   change while running is legal (isa 6.2.3: only a PKT_MODE or DIFF change is a host error), applied at the next
   tick. Frame 5O (4 data bits 0x5, parity bit 1) at 270: anchor 270 with (m, parity) = (5, odd) <> (5, none) at the
   STOP, push in 270 + 8 * 5 + 13 = 323 with the right word; the format came from the running-core writes, not from
   the halted rewrite: not counted; the plant without part (b) counts 323 *)
let s_fmt3 =
  rx_stim ~len:400 ~m:5 ~par:0 ~h:0x200
    ~ext:[ (240, B.ctrl 0 2); (241, B.wcfg 0 0x11 0x0330); (244, B.wreg 0 1 0x1000); (245, B.wreg 0 2 5); (246, B.wreg 0 3 0); (247, B.ctrl 0 1); (248, B.pop 0);
           (255, B.wcfg 0 0x08 0x0012); (256, B.wcfg 0 0x0C 0x0001) ]
    [ (140, fbits ~n:5 ~par:0 0x13); (270, fbits ~n:4 ~par:1 0x5) ]

let expects : P.expect list =
  let f c = P.First (row (c + sh)) in
  [ ex "ref-tx" "REF-001" "-" (f 188); ex "ref-h1" "REF-002" "1.0" (f 280); ex "ref-h4" "REF-002" "4.0" (f 280); ex "ref-i2c" "REF-003" "-" (f 164);
    ex "ref-err" "REF-004" "-" (f 460); ex "ref-err" "REF-005" "-" (f 375); ex "ref-pe-o" "REF-006" "odd" (f 373); ex "ref-pe-e" "REF-006" "even" (f 373);
    ex "ref-2stop" "REF-008" "-" (f 288); ex "ref-h4" "REF-009" "-" (f 919); ex "ref-fmt" "REF-010" "-" (f (ft 1 + (8 * 6) + 13));
    (* fix 5 (2026-11-23; review 3.1-3.5, ruling 80), written before the predicates were changed (red on the old ones:
       REF-001 first in 188 of ref-tx-h, REF-009 first in 368 of ref-rnd, REF-004 first in 216 of ref-h9, REF-007 8E
       first in 285 of ref-pe-e (frame 200: d7 = 0, parity bit 0), REF-010 first in 331 of ref-fmt2) *)
    ex "ref-tx-h" "REF-001" "-" (f 270); ex "ref-rnd" "REF-009" "-" P.Never; ex "ref-h9" "REF-004" "-" P.Never; ex "ref-pe-e" "REF-007" "8E" P.Never;
    ex "ref-fmt2" "REF-010" "-" P.Never;
    (* fix 6 (2026-11-23, ruling 87 (d)): the red cases of REF-004 "d = t0", REF-007 "parity bit 1" and REF-010 part
       (b) (green on the predicates; red on the plants ref004-late-anchor, ref007-parity-bit-any, ref010-start-format-any) *)
    ex "ref-late" "REF-004" "-" P.Never; ex "ref-pe-e2" "REF-007" "8E" P.Never; ex "ref-fmt3" "REF-010" "-" P.Never ]
  @ List.mapi (fun k (n, par, _) -> ex "ref-fmt" "REF-007" (sp "%d%c" n (match par with 1 -> 'O' | 2 -> 'E' | _ -> 'N')) (f (ft k + (8 * mfmt n par) + 13))) fmts

let plants : P.plant list =
  [ { P.plant = "ref001-stop-9"; target = "REF-001"; wrong = ref001 ~stop:9 }; { P.plant = "ref002-gap-4"; target = "REF-002"; wrong = ref002 ~g0:4 };
    { P.plant = "ref003-high-h3"; target = "REF-003"; wrong = ref003 ~k:3 }; { P.plant = "ref004-via-wait-p1"; target = "REF-004"; wrong = ref004 ~via_p1:true };
    { P.plant = "ref005-brk1"; target = "REF-005"; wrong = ref005 ~brk:1 }; { P.plant = "ref006-parity-swapped"; target = "REF-006"; wrong = ref006 ~swap:true };
    { P.plant = "ref007-no-pe-shift"; target = "REF-007"; wrong = ref007 ~no_shift:true }; { P.plant = "ref008-one-stop"; target = "REF-008"; wrong = ref008 ~stops:1 };
    { P.plant = "ref009-stall"; target = "REF-009"; wrong = ref009 ~stall:true }; { P.plant = "ref010-old-format"; target = "REF-010"; wrong = ref010 ~old:true };
    (* fix 6 (ruling 87 (d)): one fix-5 condition dropped each; killed by ref-late, ref-pe-e2 and ref-fmt3 *)
    { P.plant = "ref004-late-anchor"; target = "REF-004"; wrong = ref004_w ~via_p1:false ~exact:false };
    { P.plant = "ref007-parity-bit-any"; target = "REF-007"; wrong = ref007_w ~no_shift:false ~par1:false };
    { P.plant = "ref010-start-format-any"; target = "REF-010"; wrong = ref010_w ~old:false ~start_fmt:false } ]

(* stated before the run (plan 定19): each plant's reference never matches on the stimulus of its first expectation *)
let predict =
  let row c = Pv.row (c + sh) in (* the counters of the stimuli are offset by sh (after run r4cd) *)
  [ pr "ref001-stop-9" "ref-tx" "REF-001" "-" (Some (row 188)) None; pr "ref002-gap-4" "ref-h1" "REF-002" "1.0" (Some (row 280)) None;
    pr "ref003-high-h3" "ref-i2c" "REF-003" "-" (Some (row 164)) None; pr "ref004-via-wait-p1" "ref-err" "REF-004" "-" (Some (row 460)) None;
    pr "ref005-brk1" "ref-err" "REF-005" "-" (Some (row 375)) None; pr "ref006-parity-swapped" "ref-pe-o" "REF-006" "odd" (Some (row 373)) None;
    pr "ref007-no-pe-shift" "ref-fmt" "REF-007" "5N" (Some (row (ft 0 + 40 + 13))) None; pr "ref008-one-stop" "ref-2stop" "REF-008" "-" (Some (row 288)) None;
    pr "ref009-stall" "ref-h4" "REF-009" "-" (Some (row 919)) None; pr "ref010-old-format" "ref-fmt" "REF-010" "-" (Some (row (ft 1 + 48 + 13))) (Some (row (ft 6 + 56 + 13)))
    (* planted corrected after run r5cd (was never; r5cd line 1476: plant 1292 = counter 989 = ft 6 + 69): block 6 (7N,
       m 7) follows block 5 (6E, m 7); the plant decodes the 7N frame in the old format (6 data bits, the 7th bit as an
       even parity bit) and gets the same word, data 0x4B << 1 = 0x96 with PE 0 (0x0B << 1 | 1 << 7, 4 ones, even): two
       formats with one m and PE 0 lay the bits out alike. The plant is KILLED by the 5O expectation (want 634) all
       the same *);
    (* fix 6, stated before the run: the anchor 320 of ref-late, the push 285 of ref-pe-e2 and the push 323 of ref-fmt3 *)
    pr "ref004-late-anchor" "ref-late" "REF-004" "-" None (Some (row 320)); pr "ref007-parity-bit-any" "ref-pe-e2" "REF-007" "8E" None (Some (row 285));
    pr "ref010-start-format-any" "ref-fmt3" "REF-010" "-" None (Some (row 323)) ]

(* batch 4 (test first): Pv2.stub preds in the red run r3 (commit 4aa437c; r2 had stimulus errors), the real predicates
   from then on *)
let batch : P.batch =
  { P.batch = "b17-ref"; preds;
    stims = [ ("ref-tx", s_tx); ("ref-h1", s_h1); ("ref-h4", s_h4); ("ref-i2c", s_i2c); ("ref-err", s_err); ("ref-pe-o", s_pe 1); ("ref-pe-e", s_pe 2);
              ("ref-2stop", s_2stop); ("ref-fmt", s_fmt); ("ref-tx-h", s_txh); ("ref-rnd", s_rnd); ("ref-h9", s_h9); ("ref-fmt2", s_fmt2);
              ("ref-late", s_late); ("ref-pe-e2", s_pe_e2); ("ref-fmt3", s_fmt3) ];
    expects; plants }
