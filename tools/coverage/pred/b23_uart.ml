(* Batch b23-uart: the 33 SIM bins of area UART (W7-C1, role 己, 2026-12-06; contract tools/coverage/pred/README.md
   P.3-P.6). Written from isa 7.5.2-7.5.4, 7.9, 10.3, 10.5 and 10.6 (cited at w7 HEAD bdc18af7; docs/specs/isa.md last
   changed at da886fa2) and model/bins.tsv, without the model's code. Readings (README docs/plans/w7-c1/README.md,
   section "Readings"; the open ones are in for_main):
   - UART-001 to 032 are Single (their descriptions list no cases; the 1/64-cycle phase sweep is the how-reached
     family: one run per phase, and a predicate sees one run; the sub-cycle phase is not visible in V).
   - "The model's best H" is computed here from the normative definition of isa 10.6.1 (L9214-L9224): on the 1/256
     grid from 1.0, the H that maximises the minimum R1 margin over every k, both deviation signs and the phase sweep
     (t_e = ceil(t_e) - j/64, j = 0..63), among the H with r <= r_max(H) (R2, faster peer); ties to the smallest H.
     Engine samples of the parity-enabled loop (k = 1..10) at S_k - 2 (L9209-L9213). The predicate requires NCO_H =
     that value (reading R-U1 for main: the model's DIAG-024 report is the normative value; a difference is a finding).
   - "Every sample inside its bit": the predicate decodes bit k of a frame from V at row m_k = e + floor((k + 1/2) N_p)
     (e = the V row of the frame's start edge; isa 7.5.2: 1 <= d - t_e < 2, so m_k lies inside bit k for every t_e
     V allows) and requires every sample to read that level: the direct samples (the start check at 0x03, the INBs,
     the stop JMP) and the engine samples of ticks 1..10 (RXBIT, isa 6.6, the parity verdict's samples). Where two
     neighbouring bits differ (every bit of the batch stimuli's frames) that is "inside its bit" exactly; where they
     are equal a sample in the neighbouring bit reads the same level, which V cannot show (reading R-U2).
   - "16 back-to-back frames at the peer deviation": 16 consecutive frames, each anchored on its start edge itself
     (V 1 in the row before the anchor, 0 in it: isa 10.6.1 R2 "every frame is anchored exactly"), whose start edges
     lie at e_0 + 12 f N_p (f = 1..15) within the V quantisation (floor or ceil): this identifies the deviation (the
     four N_p of a clock are apart by >= 7 cycles over 15 frames).
   - "Received correctly": the word PUSH ISR pushes is the isa 7.9 layout of the decoded frame (data bits [9:1],
     parity bit [10], PE [0] = NOT CRC_OK of the parity CRC over the decoded bits 1..10, FE = BRK = 0).
   - UART-033: frames anchored exactly at first, then later (lateness l_f = d_f - e_f non-decreasing, l >= 1 at the
     failure), with the observed re-arm r (start WAIT issue row - stop JMP retire row) = r_max(H) + 1 for the faster
     peer at the configured clock (spacing as above), until a frame fails: the start check taken (false start), the
     stop JMP taken (frame error) or a pushed word with PE = 1. Hit at that row. "Each frame anchored later than the
     one before" is read as non-decreasing in whole cycles (reading R-U3: the drift is ~0.4 cycle per frame).
   Round 2 (W7-C2a, role 己, 2026-12-07; review docs/plans/w7-c1-review/review.md at 23c3c240, R-U2): a frame counts in
   a streak of UART-001..032 only if the levels V shows at the middles of bits -1 .. 12 (m_k = e + floor((k + 1/2) N_p);
   bit -1 the bit before the start edge, bit 12 the bit after the stop bit) alternate: every bit k = 0..11 differs from
   both neighbours, so a sample taken one bit early or late reads the other level and fails the frame (the bin text,
   "every sample inside its bit", R1 of isa L9195-L9198). The verdict waits for row m_12. The margin stimuli send 17 frames, so that bit 12 of
   the 16th frame is the 17th frame's start bit. ~alt:false is round 1's rule (plant uart001-level-only). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

(* ---- integer arithmetic ---- *)
let fdiv a b = if a >= 0 then a / b else -((-a + b - 1) / b)
let cdiv a b = -fdiv (-a) b
let c256 x = cdiv x 256

(* ---- the bins ---- *)
type clk = C50 | C40
type dev = Pp225 | Pm225 | Pp200 | Pm200
type loop = Direct | Parity

let nco_per_of = function C50 -> 0x10AB | C40 -> 0x0D55  (* isa 10.3 table, UART 3 Mbaud *)

(* the peer's bit time N_p = a / b cycles (isa 10.5 integer-ns at +-2.25 %, isa 10.6.4 N/(1 +- 0.02) at +-2.00 %) *)
let np clk dev =
  match (clk, dev) with
  | C50, Pp225 -> (163, 10)
  | C50, Pm225 -> (341, 20)
  | C50, Pp200 -> (2500, 153)
  | C50, Pm200 -> (2500, 147)
  | C40, Pp225 -> (326, 25)
  | C40, Pm225 -> (341, 25)
  | C40, Pp200 -> (2000, 153)
  | C40, Pm200 -> (2000, 147)

let fast = function Pp225 | Pm225 -> Pp225 | _ -> Pp200
let slow = function Pp225 | Pm225 -> Pm225 | _ -> Pm200
let devs = [ Pp225; Pm225; Pp200; Pm200 ]

(* bin UART-nnn: clock, deviation, r, loop (bins.tsv order) *)
let bin_of n =
  let k = n - 1 in
  let clk = if k < 16 then C50 else C40 in
  let dev = List.nth devs ((k / 4) mod 4) in
  let r = if (k / 2) mod 2 = 0 then 2 else 1 in
  let loop = if k mod 2 = 0 then Direct else Parity in
  (clk, dev, r, loop)

let id_of n = sp "UART-%03d" n

(* ---- best H (isa 10.6.1, normative definition) ---- *)
(* the minimum R1 margin over k = 0..11, both signs and j = 0..63, as a fraction (num, den) of a cycle *)
let min_margin clk dev r loop h =
  ignore r;
  let p = nco_per_of clk in
  List.fold_left
    (fun acc d ->
       let a, b = np clk d in
       let rec ks k acc =
         if k > 11 then acc
         else begin
           let c = c256 (h + (k * p)) in
           let off = if loop = Parity && k >= 1 && k <= 10 then 0 else 2 in
           (* x = j/64 + off + c - k a / b, in units of 1 / (64 b) *)
           let x0 = ((off + c) * 64 * b) - (64 * k * a) in
           let x63 = x0 + (63 * b) in
           let m = min x0 ((64 * a) - x63) in
           let n, dd = acc in
           (* keep the smaller of n/dd and m/(64 b) *)
           ks (k + 1) (if dd = 0 || m * dd < n * 64 * b then (m, 64 * b) else acc)
         end
       in
       ks 0 acc)
    (0, 0) [ fast dev; slow dev ]

let r_max clk dev h =
  let a, b = np clk (fast dev) in
  fdiv (12 * a) b - 2 - c256 (h + (11 * nco_per_of clk))

let best_h clk dev r loop =
  let best = ref (-1) and bm = ref (0, 0) in
  for h = 256 to 256 * 20 do
    if r <= r_max clk dev h then begin
      let n, d = min_margin clk dev r loop h in
      let bn, bd = !bm in
      if !best < 0 || n * bd > bn * d then begin
        best := h;
        bm := (n, d)
      end
    end
  done;
  (!best, !bm)

let bh_tab = Hashtbl.create 16

let bh clk dev r loop =
  let key = (clk, fast dev, r, loop) in
  match Hashtbl.find_opt bh_tab key with
  | Some x -> x
  | None ->
    let x = best_h clk (fast dev) r loop in
    Hashtbl.add bh_tab key x;
    x

(* ---- the reference receive firmware (isa 10.6.6) and its variants ---- *)
let listing =
  [| 0x4A00; 0x6A10; 0x4000; 0x0A01; 0xD040; 0xD181; 0xCF04; 0x4000; 0xC520; 0xC007; 0xCF01; 0xAA00; 0xD000; 0x7180;
     0x4000; 0x2A11; 0xC680; 0xD040; 0xCF04; 0xBBFF; 0xA00E; 0x6580; 0xC015; 0xCE0F; 0xB3FE; 0x4580; 0x261C; 0x4580;
     0xC680; 0x4A00; 0x0501 |]

let words_of r loop =
  let w = Array.copy listing in
  if loop = Parity then w.(0x08) <- 0xC540;
  if r = 1 then begin
    w.(0x0E) <- 0xC680; w.(0x0F) <- 0x4000; w.(0x10) <- 0x2A11
  end;
  w

(* UART-033: the listing (direct, r = 2) with three NOPs (0x2500, isa 5.10.3) after PUSH ISR, WRAP_END 0x13, the
   frame-error block moved to 0x14 *)
let words_033 =
  Array.concat
    [ Array.sub listing 0 0x0F; [| 0x2A14; 0xC680; 0x2500; 0x2500; 0x2500 |];
      [| 0xD040; 0xCF04; 0xBBFF; 0xA00E; 0x6580; 0xC018; 0xCE0F; 0xB3FE; 0x4580; 0x261F; 0x4580; 0xC680; 0x4A00; 0x0501 |] ]

(* the source lines of the words above for the assembler check of docs/plans/w7-c1/quick (isa 10.6.6, 5.10.3) *)
let asm_lines =
  [ ("WAIT P1", 0x4A00); ("WAIT !P1, ANC", 0x6A10); ("WAIT TICK", 0x4000); ("JMP P1, 0x01", 0x0A01);
    ("CFGW SHIFT_CTL, Y", 0xD040); ("CTL CRC_INIT", 0xD181); ("MOV X, TR", 0xCF04); ("INB vp1", 0xC520);
    ("INB vp2", 0xC540); ("DJNZ X, 0x07", 0xC007); ("MOV X, Y", 0xCF01); ("SUB X, #-512", 0xAA00);
    ("CFGW SHIFT_CTL, X", 0xD000); ("INBC !CRCOK", 0x7180); ("JMP !P1, 0x11", 0x2A11); ("JMP !P1, 0x14", 0x2A14);
    ("PUSH ISR", 0xC680); ("NOT X", 0xBBFF); ("ADD X, #14", 0xA00E); ("INBC !ALWAYS", 0x6580); ("DJNZ X, 0x15", 0xC015);
    ("DJNZ X, 0x18", 0xC018); ("EXT X, 16", 0xCE0F); ("AND X, #-2", 0xB3FE); ("INBC ALWAYS", 0x4580);
    ("JMP !XZ, 0x1C", 0x261C); ("JMP !XZ, 0x1F", 0x261F); ("JMP 0x01", 0x0501); ("NOP", 0x2500) ]

(* ---- view helpers ---- *)
let pfx = [| "core0."; "core1."; "core2." |]
let gb v i n = match bv v (pfx.(i) ^ n) with Some x -> x | None -> -1
let ga v i n = match av v (pfx.(i) ^ n) with Some x -> x | None -> -1
let cfgv v i a = match cfg v i a with Some x -> x | None -> -1
let running v i = live v && (match run_b v i with Some r -> r <> 0 | None -> false)
let is_jmp_p1 w = w = 0x0A01
let is_stop w = w land 0xFF00 = 0x2A00
let is_inb1 w = w = 0xC520
let is_inb2 w = w = 0xC540
let is_push_isr w = w = 0xC680
let nm (a, b) k = fdiv (((2 * k) + 1) * a) (2 * b)  (* floor((k + 1/2) a / b) *)

(* ---- per-core frame tracking ---- *)
type fr = {
  e : int;  (* the V row of the start edge (the latest row <= d with V 1 before and 0 in it), -1 if none *)
  d : int;  (* the anchor row *)
  mutable ds : (int * int) list;  (* direct samples (k, level) *)
  mutable es : (int * int) list;  (* engine samples (k, RXBIT) *)
  mutable nd : int;  (* direct INB samples so far *)
  mutable ne : int;  (* INB vp2 so far *)
  mutable tk : int;  (* ticks since the anchor *)
  mutable word : int;  (* ISR as pushed, -1 none *)
  mutable stop : int;  (* row of the stop JMP retire, -1 *)
  mutable fail : int;  (* row of a failure (false start, frame error), -1 *)
  mutable comp : int;  (* completion row, -1 *)
  mutable pe : int;  (* PE of the pushed word *)
}

type cst = {
  ring : int array;  (* VIS of vpin 1 by row mod 1024 *)
  mutable cur : fr option;
  mutable pend : fr list;
  mutable streak : int;
  mutable e0 : int;
  mutable lst : int;  (* lateness of the last frame of the streak *)
  mutable rs : int list;  (* observed re-arm r since the streak start *)
  mutable last_stop : int;
}

let cst0 () =
  { ring = Array.make 1024 (-1); cur = None; pend = []; streak = 0; e0 = 0; lst = 0; rs = [];
    last_stop = -1 }

let rg s row = if row < 0 then -1 else s.ring.(row land 1023)

(* the start edge of a frame anchored in row d: the latest row c <= d (within 64) with V(c-1) = 1, V(c) = 0 *)
let edge_of s d =
  let rec go c = if c < d - 64 || c < 1 then -1 else if rg s (c - 1) = 1 && rg s c = 0 then c else go (c - 1) in
  go d

(* one row of core i: update the tracker; returns the frames completed in this row *)
let step s (v : P.view) i =
  let row = v.P.row in
  let vis = match vin v i 1 with Some x -> x | None -> -1 in
  s.ring.(row land 1023) <- vis;
  let w = wret v i in
  (* the start WAIT's issue: observed r *)
  (match word_x v i with
   | Some 0x6A10 when first_exec_x v i && s.last_stop >= 0 -> s.rs <- (row - s.last_stop) :: s.rs; s.last_stop <- -1
   | _ -> ());
  (* ticks of the current frame (after its anchor row): engine samples of ticks 1..10 *)
  (match s.cur with
   | Some f when tick v i && row > f.d ->
     if f.tk >= 1 && f.tk <= 10 then f.es <- (f.tk, ga v i "RXBIT") :: f.es;
     f.tk <- f.tk + 1
   | _ -> ());
  (match w with
   | Some 0x6A10 when anchor v i ->
     (match s.cur with Some f when f.comp < 0 -> s.streak <- 0 | _ -> ());
     s.cur <- Some { e = edge_of s row; d = row; ds = []; es = []; nd = 0; ne = 0; tk = 0; word = -1; stop = -1; fail = -1; comp = -1; pe = 0 }
   | Some w -> (
       match s.cur with
       | Some f when f.comp < 0 ->
         if is_jmp_p1 w then begin
           f.ds <- (0, vis) :: f.ds;
           if taken v i w then begin f.fail <- row; f.comp <- row end
         end
         else if is_inb1 w then begin f.nd <- f.nd + 1; f.ds <- (f.nd, vis) :: f.ds end
         else if is_inb2 w then f.ne <- f.ne + 1
         else if is_push_isr w then begin
           f.word <- gb v i "ISR";
           f.pe <- f.word land 1
         end
         else if is_stop w then begin
           f.ds <- (11, vis) :: f.ds;
           f.stop <- row;
           s.last_stop <- row;
           if taken v i w then f.fail <- row
         end;
         if f.comp < 0 && f.stop >= 0 && (f.word >= 0 || f.fail >= 0) then f.comp <- row
       | _ -> ())
   | None -> ());
  match s.cur with
  | Some f when f.comp >= 0 ->
    s.cur <- None;
    s.pend <- s.pend @ [ f ];
    ()
  | _ -> ()

(* the frame's verdict, decoded with N_p = (a, b): Some true (received correctly with every sample at its bit's level),
   Some false, None (not decidable yet: row m_12 not reached; m_11 with ~alt:false) *)
let verdict ~alt s v i (a, b) f row =
  let m k = f.e + nm (a, b) k in
  if f.e < 0 then Some false
  else if row < m (if alt then 12 else 11) then None
  else begin
    let bits = Array.init 12 (fun k -> rg s (m k)) in
    (* round 2 (R-U2): bits -1 .. 12 alternate *)
    let nb = Array.init 14 (fun j -> rg s (m (j - 1))) in
    let alt_ok =
      (not alt)
      || (Array.for_all (fun x -> x = 0 || x = 1) nb && List.for_all (fun j -> nb.(j) <> nb.(j + 1)) (List.init 13 (fun j -> j)))
    in
    let ok_d = List.for_all (fun (k, x) -> k >= 0 && k < 12 && bits.(k) = x) f.ds in
    let ok_e = List.for_all (fun (k, x) -> bits.(k) = x) f.es && List.length f.es = 10 in
    let resid = cfgv v i 0x0C land 1 and crcen = cfg_bit v i 0x08 4 in
    let r = if crcen then List.fold_left (fun acc k -> acc lxor bits.(k)) (cfgv v i 0x0A land 1) [ 1; 2; 3; 4; 5; 6; 7; 8; 9; 10 ] else cfgv v i 0x0A land 1 in
    let pe = if r = resid then 0 else 1 in
    let want = List.fold_left (fun acc k -> acc lor (bits.(k) lsl k)) pe [ 1; 2; 3; 4; 5; 6; 7; 8; 9; 10 ] in
    Some
      (alt_ok && f.fail < 0 && ok_d && ok_e && bits.(0) = 0 && bits.(11) = 1 && f.word = want
       && (f.nd = 10 || f.ne = 10) && List.length f.ds = (if f.nd = 10 then 12 else 2))
  end

(* spacing: e_f - e_0 within floor/ceil of 12 f N_p *)
let spaced (a, b) e0 f e =
  let lo = fdiv (12 * f * a) b and hi = cdiv (12 * f * a) b in
  e - e0 >= lo && e - e0 <= hi

(* the variant's configuration as held: NCO_PER of the clock, NCO_H = the best H of the bin, INSEL1 = INSEL2 (vp2 is
   the same pad, isa 10.6.6), VP_B = vp2, single-ended, PKT_MODE 0 *)
let config_ok clk dev r loop v i =
  let per = match nco_p_raw v i with Some x -> x | None -> -1 in
  let h = match nco_h_raw v i with Some x -> x | None -> -1 in
  let ins = cfgv v i 0x11 and pins = cfgv v i 0x13 in
  per = nco_per_of clk && h = fst (bh clk dev r loop)
  && (ins lsr 4) land 15 = (ins lsr 8) land 15 && (pins lsr 2) land 3 = 2 && pins land 0x30 = 0

(* the loop of a frame: ten INB vp1 (direct) or ten INB vp2 (engine samples), not both *)
let loop_ok lp f = if lp = Direct then f.nd = 10 && f.ne = 0 else f.ne = 10 && f.nd = 0

(* UART-001..032: [n] the bin; [frames] 16; [np_of] the N_p used, [loop_of] the loop required (plants). The re-arm r of
   the bin is the observed one (the start WAIT issues r cycles after the stop sample retires) between the frames *)
let p_margin ?(frames = 16) ?np_of ?(loop_of = fun l -> l) ?(alt = true) n () =
  let clk, dev, r, loop = bin_of n in
  let npv = match np_of with Some x -> x | None -> np clk dev in
  let lp = loop_of loop in
  let ss = Array.init 3 (fun _ -> cst0 ()) in
  fun (v : P.view) ->
    if v.P.rst then begin
      for k = 0 to 2 do ss.(k) <- cst0 () done;
      []
    end
    else
      hit
        (List.exists
           (fun i ->
              let s = ss.(i) in
              if not (running v i) then false
              else begin
                step s v i;
                let h = ref false in
                let rec go () =
                  match s.pend with
                  | f :: rest -> (
                      match verdict ~alt s v i npv f v.P.row with
                      | None -> ()
                      | Some ok ->
                        s.pend <- rest;
                        let ok = ok && loop_ok lp f in
                        let exact = f.e >= 0 && f.e = f.d in
                        if ok && exact && s.streak > 0 && spaced npv s.e0 s.streak f.e then s.streak <- s.streak + 1
                        else if ok && exact then begin s.streak <- 1; s.e0 <- f.e; s.rs <- [] end
                        else s.streak <- 0;
                        if s.streak >= frames && s.rs <> [] && List.for_all (fun x -> x = r) s.rs
                           && config_ok clk dev r loop v i
                        then h := true;
                        go ())
                  | [] -> ()
                in
                go ();
                !h
              end)
           cores)

(* UART-033 *)
let p033_with ?(at_late = false) () =
  let ss = Array.init 3 (fun _ -> cst0 ()) in
  fun (v : P.view) ->
    if v.P.rst then begin
      for k = 0 to 2 do ss.(k) <- cst0 () done;
      []
    end
    else
      hit
        (List.exists
           (fun i ->
              let s = ss.(i) in
              if not (running v i) then false
              else begin
                step s v i;
                let clk = match nco_p_raw v i with Some 0x10AB -> Some C50 | Some 0x0D55 -> Some C40 | _ -> None in
                let hv = match nco_h_raw v i with Some x -> x | None -> -1 in
                let h = ref false in
                let rec go () =
                  match s.pend with
                  | f :: rest ->
                    s.pend <- rest;
                    let late = if f.e >= 0 then f.d - f.e else -1 in
                    let failed = f.fail >= 0 || f.pe = 1 in
                    let fails_row = if f.fail >= 0 then f.fail else f.comp in
                    (match clk with
                     | None -> s.streak <- 0
                     | Some c ->
                       let fits d = spaced (np c d) s.e0 s.streak f.e in
                       let peer = List.filter fits [ Pp225; Pp200 ] in
                       let r_ok d = match s.rs with [] -> false | l -> List.for_all (fun r -> r = r_max c d hv + 1) l in
                       if s.streak = 0 then begin
                         if (not failed) && late = 0 then begin s.streak <- 1; s.e0 <- f.e; s.lst <- 0; s.rs <- [] end
                       end
                       else if late < s.lst || peer = [] then begin
                         s.streak <- 0; s.rs <- []
                       end
                       else if failed then begin
                         if late >= 1 && List.exists r_ok peer && not at_late then h := true;
                         s.streak <- 0; s.rs <- []
                       end
                       else begin
                         if at_late && late >= 1 && s.lst = 0 && List.exists r_ok peer then h := true;
                         s.streak <- s.streak + 1; s.lst <- late
                       end);
                    ignore fails_row;
                    go ()
                  | [] -> ()
                in
                go ();
                !h
              end)
           cores)

let p033 = p033_with ~at_late:false

let pd id cases make = { P.id; cases; make }

let preds_real : P.pred list =
  List.init 32 (fun k -> pd (id_of (k + 1)) P.Single (p_margin (k + 1))) @ [ pd "UART-033" P.Single p033 ]

(* ---- the batch stimuli (README P.5) ----
   One reset block, then counters 0..len-1 in rows c + 3. Core0 runs the firmware: WPROG 0x00.. from counter 256,
   then the host configuration of isa 10.6.6 (VPIN_IN 0x0330: INSEL1 = INSEL2 = input 3; SHIFT_CTL 0x1000; BE_PINS
   0x0008; BE_CTL 0x0012 (RX_EN, CRC_EN: odd parity); BE_FMT 0x0020; CRC_POLY 1; CRC_INIT 0; CRC_RESID 1; NCO_CTL 0;
   NCO_PER; NCO_H = best H; WRAP 0x1001 (0x1301 for UART-033)), Y = 0x1000, TR = 10 (9 data bits and parity: L = 12),
   START. The peer: idle high on input 3 (V bit 3) from counter 2 (V = 0 in counters 0 and 1, tools/lockstep/README.md
   S4), frames of start, 9 data bits, odd parity, stop back to back from pad time t_0 = 400 - j/64, every bit
   different from its neighbours (0 1 0 1 ... 1: data 0x155, parity 0). V(c) is the pad level at edge c - 1 (isa
   1.5: "a pad level captured by the first stage at edge c-1 is V in cycle c"); a boundary at pad time tau belongs to
   the new bit from the first edge >= tau. *)
let t0c = 400
let fbit k = k land 1

(* round 2: bit n of the sent sequence (frame n / 12, bit n mod 12); frame [swap] has its bits 4 and 5 exchanged (data
   0x14D instead of 0x155: the same number of 1s, parity 0 still odd parity) *)
let sbit swap n = let k = n mod 12 in if n / 12 = swap && (k = 4 || k = 5) then 1 - fbit k else fbit k

let level ?(swap = -1) (a, b) j frames c =
  let el = ((c - 1 - t0c) * 64) + j in
  if el < 0 then 1
  else
    let n = fdiv (el * b) (64 * a) in
    if n >= 12 * frames then 1 else sbit swap n

let vfun ?swap npv j frames c = if c < 2 then 0 else level ?swap npv j frames c lsl 3

let cfg_list clk h wrap =
  [ (0x11, 0x0330); (0x00, 0x1000); (0x13, 0x0008); (0x08, 0x0012); (0x0D, 0x0020); (0x09, 0x0001); (0x0A, 0x0000);
    (0x0C, 0x0001); (0x06, 0x0000); (0x02, nco_per_of clk); (0x03, 0x0000); (0x04, h land 0xFFFF); (0x05, h lsr 16);
    (0x10, wrap) ]

let start_c = 330

let stim_of ?swap ~words ~clk ~h ~wrap ~npv ~j ~frames ~len () =
  let ws = Array.to_list words in
  let nw = List.length ws in
  let cf = cfg_list clk h wrap in
  stim ~len ~vs:(vfun ?swap npv j frames)
    (prog 0 0 256 ws @ cfgs 0 (256 + nw) cf
     @ [ (256 + nw + List.length cf, B.wreg 0 1 0x1000); (257 + nw + List.length cf, B.wreg 0 2 10); (start_c, B.ctrl 0 1) ])

let phase n = (17 * n) mod 64
let frames_m = 16

(* round 2: 17 frames sent (bit 12 of the 16th frame is the 17th frame's start bit), so the stimuli are longer *)
let frames_s = 17
let len_m = 4300

(* ---- expected rows, from isa 7.5.3-7.5.4 and 10.6.6 and the stimulus (not from a run) ----
   Frame f: start edge at pad time t_f = t_0 + 12 f N_p; V shows it from row e_f = ceil(t_f) + 1. The start WAIT
   (0x01) issues r cycles after the previous stop JMP retires (frame 0: at START + 3, after WAIT P1 at START + 2 on
   the idle line), and anchors in d_f, the first row >= its issue with V = 0. Ticks x_k = d_f + ceil((H + k p)/256)
   (H >= 1.0). Samples: start check at x_0 + 2, INB vp1 at x_k + 2 (k = 1..10), the engine at x_k (k = 1..10), stop
   at x_11 + 2; PUSH ISR at x_11 + 3 (r = 2) or x_10 + 8 (r = 1). A sample is right iff the level it reads (pad at
   edge s - 1) is that of its bit. The verdict row is max(completion, e_f + floor(12.5 N_p)) (round 2; round 1's rule,
   ~vk:11, e_f + floor(11.5 N_p)). *)
type frx = { fe : int; fd : int; fok : bool; fverd : int; fcomp : int; ffail : int; flate : int }

let frames_exp ?(swap = -1) ?(vk = 12) ~npv ~j ~frames ~clk ~h ~r ~loop ~nf () =
  let p = nco_per_of clk in
  let a, b = npv in
  let lv = level ~swap npv j frames in
  let tf f = (* ceil of t_f = t0 - j/64 + 12 f a / b, as an integer *)
    cdiv (((t0c * 64) - j) * b + (12 * f * a * 64)) (64 * b)
  in
  let issue = ref (start_c + 1 + 2) in
  let out = ref [] in
  let stop_now = ref false in
  for f = 0 to nf - 1 do
    if not !stop_now then begin
      let e = tf f + 1 in
      let d = ref !issue in
      while lv !d <> 0 && !d < !issue + 4000 do incr d done;
      if lv !d <> 0 then stop_now := true;
      let d = !d in
      let x k = d + c256 (h + (k * p)) in
      let right k s = lv s = sbit swap ((12 * f) + k) in
      let start_ok = right 0 (x 0 + 2) in
      let data_ok = List.for_all (fun k -> right k (x k + 2) || loop = Parity) [ 1; 2; 3; 4; 5; 6; 7; 8; 9; 10 ] in
      let eng_ok = List.for_all (fun k -> right k (x k)) [ 1; 2; 3; 4; 5; 6; 7; 8; 9; 10 ] in
      let stop_ok = right 11 (x 11 + 2) in
      let comp = if r = 1 then x 11 + 2 else x 11 + 3 in
      let verd = max comp (e + nm npv vk) in
      let ffail = if not start_ok then x 0 + 2 else if not stop_ok then x 11 + 2 else if not eng_ok then comp else -1 in
      out := { fe = e; fd = d; fok = start_ok && data_ok && eng_ok && stop_ok; fverd = verd; fcomp = comp; ffail; flate = d - e } :: !out;
      if not start_ok then stop_now := true;
      issue := x 11 + 2 + r
    end
  done;
  List.rev !out

(* the expectation of a margin bin on its own stimulus: the verdict row of the 16th frame if each of the first 16
   frames is right (round 2: of the 17 sent; every frame's bits alternate) *)
let fs_margin ?(swap = -1) ?(vk = 12) n =
  let clk, dev, r, loop = bin_of n in
  let h = fst (bh clk dev r loop) in
  frames_exp ~swap ~vk ~npv:(np clk dev) ~j:(phase n) ~frames:frames_s ~clk ~h ~r ~loop ~nf:frames_s ()

let first16 fs = List.filteri (fun k _ -> k < frames_m) fs

let exp_margin n =
  let fs = fs_margin n in
  if List.length fs >= frames_m && List.for_all (fun x -> x.fok && x.fd = x.fe) (first16 fs) then
    P.First (row (List.nth fs (frames_m - 1)).fverd)
  else P.Never

let stim_margin ?swap n =
  let clk, dev, r, loop = bin_of n in
  let h = fst (bh clk dev r loop) in
  stim_of ?swap ~words:(words_of r loop) ~clk ~h ~wrap:0x1001 ~npv:(np clk dev) ~j:(phase n) ~frames:frames_s ~len:len_m ()

(* round 2, u001-na: the u001 stimulus with frame 8's bits 4 and 5 exchanged (data bits 3, 4: 1, 0; the frame reads
   start 0, 1 0 1 1 0 0 1 0 1, parity 0, stop 1: bits 3, 4 equal and 5, 6 equal). A sample of bit 4 taken in bit 3, or
   of bit 5 taken in bit 6, reads the level of its own bit, so V cannot show such an off-bit sample on this frame
   (reading R-U2). Round 2's rule does not count frame 8: frames 0..7 and 9..16 give streaks of 8, UART-001 Never.
   Round 1's rule counts it (the frame is received correctly: same parity) and hits at the 16th frame's verdict, row
   max(completion, e_15 + floor(11.5 N_p)) (plant uart001-level-only) *)
let na_frame = 8
let s_u001na = stim_margin ~swap:na_frame 1
let old_na_row =
  let fs = fs_margin ~swap:na_frame ~vk:11 1 in
  if List.length fs >= frames_m && List.for_all (fun x -> x.fok && x.fd = x.fe) (first16 fs) then
    Some (row (List.nth fs (frames_m - 1)).fverd)
  else None

(* UART-033: 50 MHz, +2.25 %, H = the best H of the direct loop at r = 2 (r_max 4 by the author script), the listing
   with three NOPs (r = 5), 30 frames *)
let frames_33 = 30
let h33 = fst (bh C50 Pp225 2 Direct)
let s33 = stim_of ~words:words_033 ~clk:C50 ~h:h33 ~wrap:0x1301 ~npv:(np C50 Pp225) ~j:5 ~frames:frames_33 ~len:6500 ()

(* the frames of u033 up to the first failure (a false start, a frame error or a parity error: the verdicts the
   firmware shows; a wrong data sample of the direct loop is not flagged by it) *)
let fs33 () = frames_exp ~npv:(np C50 Pp225) ~j:5 ~frames:frames_33 ~clk:C50 ~h:h33 ~r:5 ~loop:Direct ~nf:frames_33 ()

(* the stimulus is the bin's only if its re-arm 5 is r_max + 1 at h33 (isa 10.6.1 R2) *)
let r33_ok = r_max C50 Pp225 h33 + 1 = 5

let exp_33 () =
  (* the first frame that fails, after frames with non-decreasing lateness from 0 *)
  let rec go prev = function
    | [] -> P.Never
    | x :: rest ->
      if x.flate < prev then P.Never
      else if x.ffail >= 0 then (if x.flate >= 1 then P.First (row x.ffail) else P.Never)
      else go x.flate rest
  in
  match fs33 () with x :: rest when r33_ok && x.flate = 0 && x.ffail < 0 -> go 0 rest | _ -> P.Never

(* the plant's row: the completion of the first late frame of the chain *)
let late_33 () =
  let rec go prev = function
    | [] -> None
    | x :: rest ->
      if x.flate < prev || x.ffail >= 0 then None else if x.flate >= 1 then Some (row x.fcomp) else go x.flate rest
  in
  match fs33 () with x :: rest when r33_ok && x.flate = 0 && x.ffail < 0 -> go 0 rest | _ -> None

let sname n = sp "u%03d" n
let stims = List.init 32 (fun k -> (sname (k + 1), stim_margin (k + 1))) @ [ ("u033", s33); ("u001-na", s_u001na) ]

(* expectations: each margin bin on its own stimulus; on the same stimulus the three bins that differ only in the
   deviation never hit (the spacing tells them apart), nor the bin of the other loop (the word at 0x08), nor UART-033;
   UART-033 on its stimulus, and no margin bin there *)
let expects : P.expect list =
  List.concat
    (List.init 32 (fun k ->
         let n = k + 1 in
         let s = sname n in
         let sib = List.filter (fun m -> m <> n && (m - 1) / 16 = k / 16 && (m - 1) mod 4 = k mod 4) (List.init 32 (fun x -> x + 1)) in
         let other_loop = if k mod 2 = 0 then n + 1 else n - 1 in
         (ex s (id_of n) "-" (exp_margin n) :: List.map (fun m -> ex s (id_of m) "-" P.Never) (other_loop :: sib))
         @ [ ex s "UART-033" "-" P.Never ]))
  @ [ ex "u033" "UART-033" "-" (exp_33 ()); ex "u033" "UART-001" "-" P.Never; ex "u033" "UART-005" "-" P.Never;
      ex "u001-na" "UART-001" "-" P.Never ]

(* ---- plants (README P.6) ---- *)
let plants : P.plant list =
  [ { P.plant = "uart001-slow-np"; target = "UART-001"; wrong = p_margin ~np_of:(np C50 Pm225) 1 };
    { P.plant = "uart002-direct-word"; target = "UART-002"; wrong = p_margin ~loop_of:(fun _ -> Direct) 2 };
    { P.plant = "uart009-15-frames"; target = "UART-009"; wrong = p_margin ~frames:15 9 };
    { P.plant = "uart033-at-first-late"; target = "UART-033"; wrong = p033_with ~at_late:true };
    { P.plant = "uart001-level-only"; target = "UART-001"; wrong = p_margin ~alt:false 1 } ]

let first_of = function P.First k -> Some k | _ -> None

let predict =
  let r15 n = match List.nth_opt (fs_margin n) 14 with Some x -> Some (row x.fverd) | None -> None in
  [ pr "uart001-slow-np" "u001" "UART-001" "-" (first_of (exp_margin 1)) None;
    pr "uart002-direct-word" "u002" "UART-002" "-" (first_of (exp_margin 2)) None;
    pr "uart009-15-frames" "u009" "UART-009" "-" (first_of (exp_margin 9)) (r15 9);
    pr "uart033-at-first-late" "u033" "UART-033" "-" (first_of (exp_33 ())) (late_33 ());
    pr "uart001-level-only" "u001-na" "UART-001" "-" None old_na_row ]

(* W7-C2a green: the real predicates (red step: run w7c2a-r2 on ef182d3c, docs/plans/w7-c2a/bm-runs.txt) *)
let preds = preds_real
let batch : P.batch = { P.batch = "b23-uart"; preds; stims; expects; plants }
