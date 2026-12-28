(* Batch b18-pkrx: SIM and DIAG bins of area PKRX (W6-D1, role 己, 2026-12-01; contract tools/coverage/pred/README.md
   P.3-P.6): PKRX-001 to 038, 040 to 065, 068 to 080, 082 (78 predicates; PKRX-074 to 077 added in round 2 with the
   firmware fw/usb/usb_device.s as "the test firmware written from isa 6.14.3", ruling W6-22 (6)). Not in this batch:
   PKRX-039, 066, 067 (not-done: received packets at +-1.5 % and with pair skew need rate and skew generators; the
   rate is measurable from the pair states of the view, review 3.8), and PKRX-081.
   PKRX-081 is UNREACHABLE (ruling W6-22 (3), review 3.1; listed in docs/plans/w6-d1/STATUS.txt, section
   UNREACHABLE, the way RUN-040 and the U3 bins of the W4 batches are listed; model/bins.tsv is frozen and keeps the
   bin): a token PID has PID[0] = 1 and PID[1] = 0, so the run of 1s restarts at the second PID bit and STUFF_CNT is
   at most 5 after the 7th; the first stuff slot can only follow the 8th PID bit, and the PID completion moves RX_PH
   to PAYLOAD (isa 5493-5494, 5497-5501, 5508-5509 at w6 HEAD 07853acb, the isa last changed at da886fa2; the stuff
   rule 5021-5024): a stuff error inside the PID of a token cannot occur. No predicate is registered for it.
   Round 2 (2026-12-01, review docs/plans/w6-d1-review/review.md, ruling W6-22): PKRX-010, 012, 017, 034, 035, 036,
   042, 043, 047, 063, 064, 065, 070, 080 changed (each first red on the round-1 predicate, preds_r1 below; README
   docs/plans/w6-d1/README.md section "Round 2").
   Written from isa 6.6-6.8, 6.11 and 6.13 (cited at w6 HEAD, the isa last changed at da886fa2) and the 4.22 USB
   token listing, without the model's code. Names: the line monitor is on in a running cycle with PKT_MODE, RX_EN
   (as held) and TX_PH = IDLE before and after (no mask); the pair state is Pv.pair (1 J, 2 K, 0 SE0, 3 SE1); the
   EOP cycle e is a cycle with the monitor on, EOPQ = 1 and SE0_CNT >= 1 held and a non-SE0 pair state (the first
   non-SE0 cycle after a qualified SE0, isa 6.13.2); a close is an EOP cycle with RX_PH = PID or PAYLOAD held. The
   verdict is the table of isa 6.13.5 on the values held in e. A per-core tracker follows the open packet from its
   SYNC detection (payload data bits, words pushed, ISR at the detection, stuff-error and RX_ACCEPT facts); it is
   updated after the predicate has read it. Readings (README docs/plans/w6-d1/README.md; for main): PKRX-007, 017,
   035 and 079 are single bins with two parts each (hit when both parts were seen on one core, 079 within one
   packet); 018, 030 list their directed cases in "how reached", so they are single; "2.5 us" of PKRX-037/038 is an
   SE0 run of more than 3.75 bit times (run * 1024 > 15 * NCO_PER, 125 cycles at NCO_PER 0x2155); "invalid" of
   PKRX-033 is a status word with bit 14 = 0 and bit 15 = 0; PKRX-046 counts from the first cycle with PKTEOP
   visible (cycle 1) to the retiring decision jump. *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

(* ---- view helpers ---- *)
(* the export names of core i without a Printf per lookup (the same names as Pv.cn; these predicates run on every
   row of long packet stimuli): cb, ca, cfg and cfg_bit as in Pv *)
let pfx = [| "core0."; "core1."; "core2." |]
let cb v i n = bv v (pfx.(i) ^ n)
let ca v i n = av v (pfx.(i) ^ n)
let cfgnm = Array.init 3 (fun i -> Array.init 32 (fun a -> sp "core%d.CFG.0x%02X" i a))
let cfg v i a = bv v cfgnm.(i).(a)
let cfg_bit v i a k = match cfg v i a with Some x -> (x lsr k) land 1 = 1 | None -> false
let gb v i n = match cb v i n with Some x -> x | None -> -1
let ga v i n = match ca v i n with Some x -> x | None -> -1
let is_b v i n x = cb v i n = Some x
let is_a v i n x = ca v i n = Some x
let kept v i n = match cb v i n, ca v i n with Some a, Some b -> a = b | _ -> false
let b2i b = if b then 1 else 0
let running v i = live v && (match run_b v i with Some r -> r <> 0 | None -> false)
let pktm v i = cfg_bit v i 0x13 5
let difm v i = cfg_bit v i 0x13 4
let rxen v i = cfg_bit v i 0x08 1
let txen v i = cfg_bit v i 0x08 0
let unmasked v i = is_b v i "TX_PH" 0 && is_a v i "TX_PH" 0
let mon_on v i = running v i && pktm v i && rxen v i && unmasked v i
(* the pair state as Pv.pair: (VIS[INSEL[VP_A]] << 1) | VIS[INSEL[VP_B]] with BE_PINS and VPIN_IN as held; -1 if X *)
let lnst v i =
  match cfg v i 0x13, cfg v i 0x11, vis_now v with
  | Some p, Some ins, Some x ->
    let sa = (ins lsr (4 * (p land 3))) land 15 and sb = (ins lsr (4 * ((p lsr 2) land 3))) land 15 in
    (((x lsr sa) land 1) lsl 1) lor ((x lsr sb) land 1)
  | _ -> -1

let jkst v i = let s = lnst v i in s = 1 || s = 2
let eop v i = is_b v i "EOPQ" 1 && gb v i "SE0_CNT" >= 1 && lnst v i >= 1 && mon_on v i
let ph v i = gb v i "RX_PH"
let closing v i = eop v i && (ph v i = 1 || ph v i = 2)
let nbytes v i = (gb v i "RX_BITS" lsr 3) land 15
let tbits v i = gb v i "RX_BITS" land 7
let pidr v i = gb v i "PIDREG"
let cls v i = pidr v i land 3
let pid_ok p = p land 0xF = (lnot (p lsr 4)) land 0xF
let se0min v i = match cfg v i 0x14 with Some x -> x land 0x3F | None -> -1

(* the class length / CRC rule of the verdict table (isa 6.13.5), on the values held in e *)
let len_ok v i =
  let nb = nbytes v i and bb = is_b v i "CRC_BB" 1 in
  match cls v i with 1 -> nb = 2 && bb | 3 -> nb >= 2 && nb <= 10 && bb | _ -> nb = 0

let verdict v i = ph v i = 2 && pid_ok (pidr v i) && is_b v i "STF_STK" 0 && lnst v i = 1 && len_ok v i

(* a close with the flags of isa 6.13.5: PKT_EOP 1, CRC_OK = verdict, STUFF_ERR = STF_STK, RX_PH HUNT *)
let close_ok v i =
  closing v i && is_a v i "PKT_EOP" 1 && ca v i "CRC_OK" = Some (b2i (verdict v i)) && is_a v i "RX_PH" 0
  && ca v i "STUFF_ERR" = cb v i "STF_STK"

let st_push v i = ph v i = 2 && cls v i = 3 && is_b v i "ACC_L" 1

(* the word pushed into the RX FIFO in this row (COUNT up by one) *)
let pushed v i =
  match cb v i "RXF.COUNT", ca v i "RXF.COUNT" with
  | Some n, Some m when m = n + 1 -> ca v i (sp "RXF.%d" n)
  | _ -> None

(* the status word of isa 6.13.5 from the values held in e, after the dribble removal of isa 6.13.4 *)
let status_exp_n nf v i =
  let ok = verdict v i and t = tbits v i in
  let n = nf (nbytes v i) in
  let cnt = max (gb v i "ISR_CNT" - t) 0 in
  let lo = if ok && n land 1 = 1 then gb v i "ISR" land mask cnt land 0xFF else 0 in
  lo lor (n lsl 8) lor (((pidr v i lsr 2) land 3) lsl 12) lor (b2i ok lsl 14) lor (gb v i "STF_STK" lsl 15)

let status_exp = status_exp_n (fun nb -> max (nb - 2) 0)
let isr_clear v i = is_a v i "ISR" 0 && is_a v i "ISR_CNT" 0 && is_a v i "BITC" 0
let status_ok_with sx v i = close_ok v i && st_push v i && pushed v i = Some (sx v i) && isr_clear v i
let status_ok = status_ok_with status_exp

(* receive events (isa 6.13.3, 6.13.4, 6.6) *)
let det v i = tick v i && ph v i = 0 && is_a v i "RX_PH" 1
let pidc v i = tick v i && ph v i = 1 && is_a v i "RX_PH" 2
let dslot v i = tick_d v i && ph v i = 2 && is_a v i "RX_PH" 2 && mon_on v i
let completion v i = dslot v i && tbits v i = 7

let stuff_slot v i =
  tick v i && (not (tick_d v i)) && is_b v i "STUFF_CNT" 6 && is_a v i "STUFF_CNT" 0 && kept v i "RX_BITS" && jkst v i
  && (not (eop v i)) && mon_on v i

(* a receive data slot in phase HUNT on a J or K sample *)
let hslot v i = tick v i && ph v i = 0 && jkst v i && (not (eop v i)) && mon_on v i

(* a write of PKT_CTL.RX_ACCEPT in this row (host WCFG or CFGW): the written bit *)
let acc_write v i =
  match wcfg_to v i 0x0E with
  | Some d -> Some (d land 1)
  | None -> (match cfgw_ret v i with Some (0x0E, x) -> Some (x land 1) | _ -> None)

(* the host write of configuration address a of core i that stops the model in this row (isa 6.2.3, B row 372; the
   after export is X): the written data *)
let herr_w v i a =
  match v.P.op with
  | Some o
    when (not v.P.rst) && typ o = 1 && unit_ o = i && low o = a && bv v "CYCLE" <> None && bv v "SCRUB.ACTIVE" = Some 0
         && av v "CYCLE" = None ->
    Some (data o)
  | _ -> None

(* the re-phase value of isa 6.11 from NCO_PER and CLKREC_ADV as held *)
let rph_val v i =
  match nco_p v i, cfg v i 0x06 with
  | Some p, Some c -> Some (min ((p / 2) + (256 * ((c lsr 4) land 15))) (p - 256))
  | _ -> None

(* round 2, X1 (review section 2): WAIT PKTEOP in every legal encoding `01iccccc0mmaoooo` with i = 0, c = 19
   (PKTEOP), m = 00, 01 or 10 (11 reserved), a = 0 or 1, o = 0000 (isa 2740, 2748-2751; 3973: condition 19 PKTEOP,
   o = 0000): 0x5300, 0x5310, 0x5320, 0x5330, 0x5340, 0x5350 *)
let is_pkteop_wait w = w land 0xFF8F = 0x5300 && (w lsr 5) land 3 <> 3

(* CTL CLR_PKT alone or with other bank-0 strobes: `11010001b00sssss` with b = 0 and s4 = 1 (isa 3363, 3375, 3379:
   "Several strobes of one bank may be combined"): 0xD110-0xD11F *)
let is_clr_pkt w = w land 0xFFF0 = 0xD110

(* round 2, PKRX-035 (reading B, ruling W6-22 (2)): a bank-1 request pending in this row and applied by its tick,
   with its effect (isa 4941-4954, 6.5.5: BE_RESET sets STUFF_CNT 0, CRC_INIT sets CRC_R to CRC_INIT masked to
   BE_FMT.CRC_W + 1 bits; "Both act at the tick event that applies them whatever its slot, a no-bit slot included") *)
let req_applied v i =
  (is_b v i "REQ.BE_RESET" 1 && is_a v i "REQ.BE_RESET" 0 && is_a v i "STUFF_CNT" 0)
  || is_b v i "REQ.CRC_INIT" 1 && is_a v i "REQ.CRC_INIT" 0
     && (match cfg v i 0x0A, cfg v i 0x0D with
         | Some x, Some fm -> ca v i "CRC_R" = Some (x land mask (((fm lsr 6) land 15) + 1))
         | _ -> false)

(* round 2, X3 (isa 4539-4544: the host error is judged on c+1, where the after export is X): RX_PH(c+1) =
   RX_PH(c) when no tick can act in c (ACC + 256 < p, isa 7.3.1: a tick needs ACC + 256 >= p in every case) and c is
   no EOP cycle (EOPQ held 0, isa 6.13.2); RX_PH changes only at a tick (SYNC detection, PID completion, the
   abandon at s0 of isa 6.13.7) or at a close in an EOP cycle *)
let steady v i = (match cb v i "ACC", nco_p v i with Some a, Some p -> a + 256 < p | _ -> false) && is_b v i "EOPQ" 0

(* round 2, PKRX-042: the two pads a core receives on, INSEL[VP_A] and INSEL[VP_B] as held (isa 6.18.3) *)
let pads v i =
  match cfg v i 0x13, cfg v i 0x11 with
  | Some p, Some ins -> Some ((ins lsr (4 * (p land 3))) land 15, (ins lsr (4 * ((p lsr 2) land 3))) land 15)
  | _ -> None

(* event flag k of the chip (EVT) as held *)
let evb v k = match bv v "EVT" with Some x -> (x lsr k) land 1 | None -> -1

(* an ordinary NCO step in this row (no re-phase, restart or anchor acted): isa 2.6 *)
let nco_normal v i =
  match cb v i "ACC", ca v i "ACC", nco_p v i with
  | Some a, Some a', Some p ->
    let s = a + 256 in
    if s >= p then tick v i && a' = s - p else (not (tick v i)) && a' = s
  | _ -> false

(* ---- per-core tracker of the open packet ---- *)
type tr = {
  mutable bits : int list;  (* payload data bits since the PID, newest first *)
  mutable nbits : int;
  mutable words : int list;  (* RX FIFO pushes of the open packet before its close, newest first *)
  mutable i0 : int;
  mutable c0 : int;
  mutable bc0 : int;  (* ISR, ISR_CNT, BITC as held at the SYNC detection *)
  mutable ins_stk : bool;  (* an ISR change at a payload data slot with STF_STK = 1 held *)
  mutable stk_n : int;  (* payload data slots after the 16th with STF_STK = 1 held (data, ACC_L = 1) *)
  mutable lost : bool;
      (* round 2 (review 3.6): an SE0 run ended unqualified while the packet was open and the pair then stayed J for
         7 ticks of the open packet (the sender stopped: a running packet shows a K within 7 bit times, isa 6.8) *)
  mutable lost0 : bool;  (* round 1: an SE0 run ended unqualified while the packet was open *)
  mutable lostj : int;  (* ticks on J since that SE0 end, -1 if none is being counted *)
  mutable run : int;  (* consecutive SE0 cycles with the monitor on, up to the previous row *)
  mutable zr : int;  (* decoded 0s at delivered HUNT slots since the last 1 *)
  mutable pidstk : bool;  (* STF_PEND moved into STF_STK at the PID completion *)
  mutable accw : bool;  (* RX_ACCEPT written in PAYLOAD of a data packet with a value other than ACC_L *)
  mutable acc_pid : int;  (* ACC_L after the PID completion *)
  mutable offm : bool;  (* round 2 (review, PKRX-064): a running cycle in PAYLOAD with RX_EN 0 and RX_PH held *)
  mutable offm0 : bool;  (* round 1: the same in PID or PAYLOAD *)
}

let tr0 () =
  { bits = []; nbits = 0; words = []; i0 = 0; c0 = 0; bc0 = 0; ins_stk = false; stk_n = 0; lost = false; lost0 = false;
    lostj = -1; run = 0; zr = 0; pidstk = false; accw = false; acc_pid = -1; offm = false; offm0 = false }

let upd v i t =
  if running v i then begin
    let p = ph v i in
    let opn = p = 1 || p = 2 in
    if det v i then begin
      t.bits <- []; t.nbits <- 0; t.words <- []; t.i0 <- gb v i "ISR"; t.c0 <- gb v i "ISR_CNT"; t.bc0 <- gb v i "BITC";
      t.ins_stk <- false; t.stk_n <- 0; t.lost <- false; t.lost0 <- false; t.lostj <- -1; t.pidstk <- false;
      t.accw <- false; t.acc_pid <- -1; t.offm <- false; t.offm0 <- false
    end;
    if pidc v i then begin
      if is_b v i "STF_PEND" 1 && is_a v i "STF_STK" 1 then t.pidstk <- true;
      t.acc_pid <- ga v i "ACC_L"
    end;
    if opn then begin
      if dslot v i then begin
        if t.nbits >= 16 && cls v i = 3 && is_b v i "ACC_L" 1 && is_b v i "STF_STK" 1 then begin
          t.stk_n <- t.stk_n + 1;
          if not (kept v i "ISR" && kept v i "ISR_CNT") then t.ins_stk <- true
        end;
        t.bits <- ga v i "RXBIT" :: t.bits;
        t.nbits <- t.nbits + 1
      end;
      if not (closing v i) then (match pushed v i with Some w -> t.words <- w :: t.words | None -> ());
      if p = 2 && cls v i = 3 then (match acc_write v i with Some x when x <> t.acc_pid -> t.accw <- true | _ -> ());
      if pktm v i && (not (rxen v i)) && kept v i "RX_PH" then begin
        t.offm0 <- true;
        if p = 2 then t.offm <- true
      end
    end;
    let s = lnst v i in
    if opn && s > 0 && is_b v i "EOPQ" 0 && gb v i "SE0_CNT" > 0 && mon_on v i then begin
      t.lost0 <- true;
      t.lostj <- (if s = 1 then 0 else -1)
    end
    else if t.lostj >= 0 then begin
      if not (opn && s = 1 && mon_on v i) then t.lostj <- -1
      else if tick v i then begin
        t.lostj <- t.lostj + 1;
        if t.lostj >= 7 then begin
          t.lost <- true;
          t.lostj <- -1
        end
      end
    end;
    t.run <- (if s = 0 && mon_on v i then t.run + 1 else 0);
    if hslot v i && tick_d v i then (if is_a v i "RXBIT" 1 then t.zr <- 0 else t.zr <- t.zr + 1)
  end
  else t.run <- 0

(* a predicate f t v i per core; with trk the tracker t is updated after it (evt), else t stays empty (ev); reset by a
   chip reset row *)
let ev_ trk f () =
  let ts = Array.init 3 (fun _ -> tr0 ()) in
  fun (v : P.view) ->
    if v.P.rst then begin
      for k = 0 to 2 do ts.(k) <- tr0 () done;
      []
    end
    else begin
      let r = List.concat_map (fun i -> f ts.(i) v i) cores in
      if trk then List.iter (fun i -> upd v i ts.(i)) cores;
      uniq r
    end

let ev f = ev_ false f
let evt f = ev_ true f

(* a single bin with n parts: f gives the parts that hold in this row on core i; the bin is hit in a row with a part
   once every part has been seen on that core (partst: with the tracker) *)
let parts_ trk n f () =
  let ts = Array.init 3 (fun _ -> tr0 ()) in
  let seen = Array.init 3 (fun _ -> Array.make n false) in
  fun (v : P.view) ->
    if v.P.rst then begin
      for k = 0 to 2 do ts.(k) <- tr0 (); seen.(k) <- Array.make n false done;
      []
    end
    else begin
      let r =
        List.map
          (fun i ->
             let ks = f ts.(i) v i in
             List.iter (fun k -> seen.(i).(k) <- true) ks;
             ks <> [] && Array.for_all (fun b -> b) seen.(i))
          cores
      in
      if trk then List.iter (fun i -> upd v i ts.(i)) cores;
      hit (List.exists (fun b -> b) r)
    end

let parts n f = parts_ false n f
let partst n f = parts_ true n f

let first_bits t n =
  let rec go k acc = function b :: r when k < n -> go (k + 1) (acc lor (b lsl k)) r | _ -> acc in
  go 0 0 (List.rev t.bits)

let bytes_of t n =
  let a = Array.of_list (List.rev t.bits) in
  List.init n (fun j ->
      let x = ref 0 in
      for k = 0 to 7 do if (8 * j) + k < Array.length a then x := !x lor (a.((8 * j) + k) lsl k) done;
      !x)

let words_exp t n =
  let b = Array.of_list (bytes_of t n) in
  List.init (n / 2) (fun k -> b.(2 * k) lor (b.((2 * k) + 1) lsl 8))

let isr_is0 t v i = ca v i "ISR" = Some t.i0 && ca v i "ISR_CNT" = Some t.c0 && ca v i "BITC" = Some t.bc0
let longse0 t v i = match nco_p v i with Some p -> t.run * 1024 > 15 * p | None -> false

(* ---- the predicates ---- *)

(* PKRX-001: monitor on (an SE0 cycle counts) and off (SE0_CNT, EOPQ held 0) *)
let p001 =
  parts 2 (fun _ v i ->
      if lnst v i = 0 then
        (if mon_on v i && ca v i "SE0_CNT" = Some (min (gb v i "SE0_CNT" + 1) 63) then [ 0 ] else [])
        @ (if running v i && pktm v i && (not (rxen v i && unmasked v i)) && is_a v i "SE0_CNT" 0 && is_a v i "EOPQ" 0
           then [ 1 ]
           else [])
      else [])

(* PKRX-002 to 006: the first non-SE0 cycle after an SE0 run of w cycles at SE0_MIN m, qualified (EOPQ held 1) or
   not *)
let se0w ~w ~m ~q v i =
  is_b v i "SE0_CNT" w && lnst v i >= 1 && mon_on v i && se0min v i = m && is_b v i "EOPQ" q && is_a v i "SE0_CNT" 0

let p_w ~w ~m ~q = ev (fun _ v i -> hit (se0w ~w ~m ~q v i))

let p006 =
  ev (fun _ v i ->
      sel
        [ ("10", se0w ~w:10 ~m:18 ~q:0 v i); ("17", se0w ~w:17 ~m:18 ~q:0 v i); ("18", se0w ~w:18 ~m:18 ~q:1 v i);
          ("25", se0w ~w:25 ~m:18 ~q:1 v i) ])

(* PKRX-007: SE0_MIN 0 qualifies a 1-cycle SE0; SE0_MIN 63 qualifies at 63 *)
let p007 =
  parts 2 (fun _ v i ->
      if is_b v i "EOPQ" 1 && lnst v i >= 1 && mon_on v i then
        (if se0min v i = 0 && is_b v i "SE0_CNT" 1 then [ 0 ] else [])
        @ (if se0min v i = 63 && is_b v i "SE0_CNT" 63 then [ 1 ] else [])
      else [])

(* PKRX-008: valid (J) and invalid (K, SE1) EOP after a qualified SE0, each with its action *)
let p008 =
  parts 2 (fun _ v i ->
      if not (eop v i) then []
      else
        let s = lnst v i and p = ph v i in
        if s = 1 then
          if (p = 0 && is_a v i "BARE_EOP" 1) || ((p = 1 || p = 2) && is_a v i "PKT_EOP" 1 && is_a v i "RX_PH" 0) then [ 0 ]
          else []
        else if (p = 0 && kept v i "BARE_EOP" && kept v i "PKT_EOP")
             || ((p = 1 || p = 2) && is_a v i "PKT_EOP" 1 && is_a v i "CRC_OK" 0 && is_a v i "RX_PH" 0)
        then [ 1 ]
        else [])

(* PKRX-009: in HUNT a valid EOP sets BARE_EOP and not PKT_EOP; an invalid one sets nothing *)
let p009 =
  parts 2 (fun _ v i ->
      if eop v i && ph v i = 0 then
        if lnst v i = 1 then
          if is_a v i "BARE_EOP" 1 && is_b v i "PKT_EOP" 0 && is_a v i "PKT_EOP" 0 then [ 0 ] else []
        else if is_b v i "BARE_EOP" 0 && is_a v i "BARE_EOP" 0 && kept v i "PKT_EOP" then [ 1 ]
        else []
      else [])

(* PKRX-010: WAIT PKTEOP still waiting while BARE_EOP is set and PKT_EOP is not; round 2 (X1): any legal WAIT
   PKTEOP encoding (is_pkteop_wait), round 1 only 0x5300 *)
let p010_with isw =
  ev (fun _ v i ->
      hit (stall_x v i && (match word_x v i with Some w -> isw w | None -> false) && is_b v i "BARE_EOP" 1
           && is_b v i "PKT_EOP" 0))

let p010 = p010_with is_pkteop_wait

(* PKRX-011: at a decoded 1 in HUNT, the number of decoded 0s before it *)
let p011_lab t v i =
  if hslot v i && is_a v i "RXBIT" 1 then
    if is_a v i "RX_PH" 1 then
      (match t.zr with 7 -> [ "full" ] | 6 -> [ "lost1" ] | 5 -> [ "lost2" ] | 4 -> [ "lost3" ] | 3 -> [ "lost4" ] | _ -> [])
    else if t.zr = 2 && is_b v i "SYNC_Z" 2 && is_a v i "SYNC_Z" 0 && is_a v i "RX_PH" 0 then [ "two-zeros" ]
    else []
  else []

let p011 = evt p011_lab

(* PKRX-012: the state after the SYNC detection *)
let det_clear =
  [ ("RX_BITS", 0); ("SYNC_Z", 0); ("PIDREG", 0); ("STUFF_CNT", 1); ("STF_PEND", 0); ("STF_STK", 0); ("CRC_OK", 0);
    ("STUFF_ERR", 0); ("PKT_EOP", 0); ("BARE_EOP", 0) ]

(* round 2 (X4 low note): one of the four flags is 1 before, so the clear is visible (round 1: ~flag:false) *)
let p012_with ~flag =
  ev (fun _ v i ->
      hit (det v i && List.for_all (fun (n, x) -> is_a v i n x) det_clear
           && ((not flag) || List.exists (fun n -> is_b v i n 1) [ "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP" ])))

let p012 = p012_with ~flag:true

(* PKRX-013: the 8th PID bit: shift into PIDREG[7] with a right shift, class effects; label = the PID *)
let pid_names =
  [ ("OUT", 0xE1); ("IN", 0x69); ("SOF", 0xA5); ("SETUP", 0x2D); ("DATA0", 0xC3); ("DATA1", 0x4B); ("ACK", 0xD2);
    ("NAK", 0x5A); ("STALL", 0x1E); ("PRE", 0x3C) ]

let pid_eff shift v i =
  pidc v i
  &&
  let b = pidr v i and a = ga v i "PIDREG" and r = ga v i "RXBIT" in
  a = shift b r && is_a v i "RX_BITS" 0
  &&
  match a land 3 with
  | 1 -> is_a v i "CRC_R" 0x1F
  | 3 -> is_a v i "CRC_R" 0xFFFF && ca v i "ACC_L" = Some (b2i (cfg_bit v i 0x0E 0))
  | _ -> kept v i "CRC_R"

let p013_with shift =
  ev (fun _ v i ->
      if pid_eff shift v i then List.filter_map (fun (n, p) -> if ga v i "PIDREG" = p then Some n else None) pid_names else [])

let p013 = p013_with (fun b r -> (b lsr 1) lor (r lsl 7))

(* PKRX-014: PID check failure, everything else valid: CRC_OK 0 *)
let p014 =
  ev (fun _ v i ->
      hit (closing v i && ph v i = 2 && (not (pid_ok (pidr v i))) && is_b v i "STF_STK" 0 && lnst v i = 1 && len_ok v i
           && is_a v i "CRC_OK" 0 && is_a v i "PKT_EOP" 1))

(* PKRX-015: close in phase PID *)
let p015 =
  ev (fun _ v i ->
      hit (closing v i && ph v i = 1 && is_a v i "CRC_OK" 0 && is_a v i "PKT_EOP" 1 && is_a v i "RX_PH" 0
           && kept v i "RXF.COUNT" && kept v i "PIDREG"))

(* PKRX-016: a valid token close, ISR holding the first 11 payload bits LSB first *)
let p016 =
  evt (fun t v i ->
      hit (close_ok v i && ph v i = 2 && cls v i = 1 && is_a v i "CRC_OK" 1 && is_b v i "ISR_CNT" 11 && t.nbits >= 11
           && gb v i "ISR" land 0x7FF = first_bits t 11 && kept v i "ISR"))

(* PKRX-017: token with a CRC5 error (nbytes 2, CRC_BB 0) and token with nbytes <> 2: CRC_OK 0. Round 2 (X2, review
   3.9): each part has its one cause, every other term of the token row of the verdict table valid (isa 6.13.5:
   pid_ok, STF_STK 0, J; part 0 nbytes 2, part 1 CRC_BB 1); round 1 (~iso:false) had neither *)
let p017_with ~iso =
  parts 2 (fun _ v i ->
      if closing v i && ph v i = 2 && cls v i = 1 && is_a v i "CRC_OK" 0 && is_a v i "PKT_EOP" 1
         && ((not iso) || (pid_ok (pidr v i) && is_b v i "STF_STK" 0 && lnst v i = 1))
      then
        (if nbytes v i = 2 && is_b v i "CRC_BB" 0 then [ 0 ] else [])
        @ (if nbytes v i <> 2 && ((not iso) || is_b v i "CRC_BB" 1) then [ 1 ] else [])
      else [])

let p017 = p017_with ~iso:true

(* PKRX-018: a valid data packet with ACC_L 1 and n >= 2: the words pushed before the close are the payload bytes
   in pairs (no CRC), then the status word *)
let p018 =
  evt (fun t v i ->
      let n = max (nbytes v i - 2) 0 in
      hit (status_ok v i && verdict v i && n >= 2 && List.rev t.words = words_exp t n))

(* PKRX-019: a valid data packet with ACC_L 0: nothing pushed or inserted *)
let p019 =
  evt (fun t v i ->
      hit (close_ok v i && ph v i = 2 && cls v i = 3 && is_b v i "ACC_L" 0 && is_a v i "CRC_OK" 1 && t.words = []
           && kept v i "RXF.COUNT" && isr_is0 t v i))

(* PKRX-020: RX_ACCEPT written in PAYLOAD with another value: ACC_L kept to the close, status push per ACC_L *)
let p020 =
  evt (fun t v i ->
      hit (t.accw && closing v i && ph v i = 2 && cls v i = 3 && is_a v i "PKT_EOP" 1 && gb v i "ACC_L" = t.acc_pid
           && if t.acc_pid = 1 then pushed v i <> None else kept v i "RXF.COUNT"))

(* PKRX-021: data, nbytes 11, otherwise valid: CRC_OK 0 *)
let p021 =
  ev (fun _ v i ->
      hit (closing v i && ph v i = 2 && cls v i = 3 && nbytes v i = 11 && is_b v i "CRC_BB" 1 && pid_ok (pidr v i)
           && is_b v i "STF_STK" 0 && lnst v i = 1 && is_a v i "CRC_OK" 0 && is_a v i "PKT_EOP" 1))

(* PKRX-022 to 029: a valid close with t = k dropped bits *)
let drib k = ev (fun _ v i -> hit (close_ok v i && ph v i = 2 && tbits v i = k && is_a v i "CRC_OK" 1))

(* PKRX-030: dribble removal at a data close with ACC_L 1 and t >= 1 (the status word as isa 6.13.4-6.13.5) *)
let p030 = ev (fun _ v i -> hit (status_ok v i && tbits v i >= 1))

(* PKRX-031: stuff error in a payload byte: STUFF_ERR 1, CRC_OK 0, no insert after it *)
let p031 =
  evt (fun t v i ->
      hit (closing v i && ph v i = 2 && is_b v i "STF_STK" 1 && is_a v i "STUFF_ERR" 1 && is_a v i "CRC_OK" 0 && t.stk_n >= 1
           && (not t.ins_stk) && not t.pidstk))

(* PKRX-032: a stuff error only in the dropped tail *)
let p032 =
  ev (fun _ v i ->
      hit (closing v i && ph v i = 2 && tbits v i >= 1 && is_b v i "STF_PEND" 1 && is_b v i "STF_STK" 0
           && is_a v i "STUFF_ERR" 0 && is_a v i "CRC_OK" 1))

(* PKRX-033: the status word fields *)
let p033_mk sx () =
  let n0 = Array.make 3 false and n8 = Array.make 3 false in
  fun (v : P.view) ->
    if v.P.rst then begin
      Array.fill n0 0 3 false; Array.fill n8 0 3 false; []
    end
    else
      uniq
        (List.concat_map
           (fun i ->
              if status_ok_with sx v i then begin
                let ok = verdict v i and n = max (nbytes v i - 2) 0 and pb = (pidr v i lsr 2) land 3 in
                if n = 0 then n0.(i) <- true;
                if n = 8 then n8.(i) <- true;
                sel
                  [ ("valid-odd", ok && n land 1 = 1); ("valid-even", ok && n land 1 = 0);
                    ("invalid", (not ok) && is_b v i "STF_STK" 0); ("stuff-error", is_b v i "STF_STK" 1); ("DATA0", pb = 0);
                    ("DATA1", pb = 2); ("DATA2", pb = 1); ("MDATA", pb = 3); ("n0-n8", n0.(i) && n8.(i) && (n = 0 || n = 8)) ]
              end
              else [])
           cores)

let p033 = p033_mk status_exp

(* PKRX-034: RX FIFO full at a payload autopush and at the status push: dropped, OVERRUN; ISR cleared. Round 2 (X4,
   review 3.9): at the status push OVERRUN is 0 before (round 1, ~ov0:false, only 1 after) *)
let p034_with ~ov0 =
  parts 2 (fun _ v i ->
      let full = gb v i "RXF.COUNT" = depth v && kept v i "RXF.COUNT" in
      (if dslot v i && cls v i = 3 && is_b v i "ACC_L" 1 && is_b v i "ISR_CNT" 15 && full && is_b v i "OVERRUN" 0
          && is_a v i "OVERRUN" 1
       then [ 0 ]
       else [])
      @
      if closing v i && st_push v i && full && ((not ov0) || is_b v i "OVERRUN" 0) && is_a v i "OVERRUN" 1 && isr_clear v i
         && is_a v i "PKT_EOP" 1
      then [ 1 ]
      else [])

let p034 = p034_with ~ov0:true

(* PKRX-035: a tick in the close cycle e is an engine-owned no-bit slot, with t = 0 and t = 7. Round 2 (UNCLEAR,
   reading B, ruling W6-22 (2)): "(requests still apply)" is part of the situation: a bank-1 request pending at e's
   tick is applied there (req_applied; isa 4954, 4963-4965: "the requests of §6.4.2 step 2 still apply"); round 1
   ~req:false *)
let p035_with ~deliv ~req =
  parts 2 (fun _ v i ->
      if tick v i && tick_d v i = deliv && close_ok v i && kept v i "RXBIT" && ((not req) || req_applied v i) then
        (if tbits v i = 0 then [ 0 ] else []) @ (if tbits v i = 7 then [ 1 ] else [])
      else [])

let p035 = p035_with ~deliv:false ~req:true

(* PKRX-036: a packet whose SE0 ended unqualified is closed invalid by a later EOP. Round 2 (review 3.6, isa
   5546-5548 "A packet whose EOP is lost stays open until the next EOP on the bus"): the EOP is lost only if the
   line stays J after the short SE0 for 7 ticks (t.lost); round 1 (~glitch:true) also counted a glitch SE0 inside a
   running packet (t.lost0) *)
let p036_with ~glitch =
  evt (fun t v i -> hit ((if glitch then t.lost0 else t.lost) && closing v i && is_a v i "CRC_OK" 0 && is_a v i "PKT_EOP" 1))

let p036 = p036_with ~glitch:false

(* PKRX-037: a bus reset on an idle bus: BARE_EOP at its end; the idle loop's WAIT !SE0,TR (k_T 2) times out in SE0 *)
let p037 =
  partst 2 (fun t v i ->
      (if eop v i && ph v i = 0 && lnst v i = 1 && is_a v i "BARE_EOP" 1 && longse0 t v i then [ 0 ] else [])
      @ if wret v i = Some 0x7020 && is_a v i "TOUT" 1 && k_t v i = Some 2 && lnst v i = 0 then [ 1 ] else [])

(* PKRX-038: a bus reset while a packet is open closes it invalid *)
let p038 =
  evt (fun t v i -> hit (closing v i && lnst v i = 1 && longse0 t v i && is_a v i "CRC_OK" 0 && is_a v i "PKT_EOP" 1))

(* PKRX-040: packet mode with RX_EN 0: a delivered tick on K or SE0 in HUNT changes no receive register *)
let p040 =
  ev (fun _ v i ->
      hit (tick_d v i && ph v i = 0 && lnst v i <> 1 && pktm v i && (not (rxen v i)) && running v i && unmasked v i
           && List.for_all (kept v i) [ "RX_PH"; "SYNC_Z"; "RXBIT"; "STUFF_CNT"; "NRZI_ST"; "CRC_R"; "RX_BITS"; "PIDREG" ]
           && is_a v i "SE0_CNT" 0 && is_a v i "EOPQ" 0))

(* PKRX-041: DIFF 0: receive data slots decode VIS[VP_B] (isa 6.7), and the pair monitor still closes *)
let p041 =
  parts 2 (fun _ v i ->
      if pktm v i && (not (difm v i)) && rxen v i && running v i && unmasked v i then
        (if tick_d v i && (ph v i = 1 || ph v i = 2) && gb v i "STUFF_CNT" <> 6
            && (match vp_b v i with
                | Some b -> (
                    match vin v i b with
                    | Some s -> ca v i "RXBIT" = Some (b2i (s = gb v i "NRZI_ST")) && is_a v i "NRZI_ST" s
                    | None -> false)
                | None -> false)
         then [ 0 ]
         else [])
        @ (if eop v i && (ph v i = 1 || ph v i = 2) && is_a v i "PKT_EOP" 1 && is_a v i "RX_PH" 0 then [ 1 ] else [])
      else [])

(* PKRX-042: a receive-only core (TX_EN 0) and a TX_EN 1, RX_EN 1 core close in one row with the same CRC_OK and
   PIDREG *)
let p042_with ~same =
  ev (fun _ v i ->
      hit (closing v i && (not (txen v i))
           && List.exists
             (fun j ->
                j <> i && closing v j && txen v j && rxen v j && ca v j "CRC_OK" = ca v i "CRC_OK"
                && ca v j "PIDREG" = ca v i "PIDREG" && ca v i "PIDREG" <> None
                && ((not same) || (pads v i <> None && pads v j = pads v i)))
             cores))

(* round 2 (review row PKRX-042, isa 6.18.3 6028-6029 "both cores select them as inputs"): the same two pads;
   round 1 ~same:false *)
let p042 = p042_with ~same:true

(* PKRX-043: CTL CLR_PKT retiring in a close row: the close's flags win; round 2 (X1): any CTL with CLR_PKT
   (is_clr_pkt), round 1 only 0xD110 *)
let p043_with isc = ev (fun _ v i -> hit (close_ok v i && (match wret v i with Some w -> isc w | None -> false) && is_a v i "PKT_EOP" 1))
let p043 = p043_with is_clr_pkt

(* PKRX-044: a firmware PUSH X (X = 0) in a row of an engine insert: not performed, OVERRUN *)
let p044 =
  ev (fun _ v i ->
      hit (exec_x v i && word_x v i = Some 0xC6A0 && is_b v i "X" 0 && is_b v i "OVERRUN" 0 && is_a v i "OVERRUN" 1
           && kept v i "RXF.COUNT" && dslot v i && cls v i = 3 && is_b v i "ACC_L" 1 && gb v i "ISR_CNT" < 15
           && ca v i "ISR_CNT" = Some (gb v i "ISR_CNT" + 1)))

(* PKRX-045: the 4.22 listing rejects an IN token for endpoint 1 of another address at its JMP XNEY (address 08) *)
let p045 =
  ev (fun _ v i ->
      hit (wret v i = Some 0x0800 && is_b v i "PC" 8 && is_a v i "PC" 0 && is_b v i "PIDREG" 0x69 && is_b v i "CRC_OK" 1
           && (match cb v i "X", cb v i "Y" with Some x, Some y -> x <> y | _ -> false)
           && (gb v i "ISR" lsr 7) land 0xF = 1
           && gb v i "ISR" land 0x7F <> gb v i "Y" land 0x7F))

(* PKRX-046: the 4.22 listing decides IN in cycle 10 and SETUP in cycle 9, cycle 1 = the first with PKTEOP held *)
let p046_with ~from_close () =
  let pv = Array.make 3 (-1) and seen = Array.init 3 (fun _ -> Array.make 2 false) in
  fun (v : P.view) ->
    if v.P.rst then begin
      Array.fill pv 0 3 (-1);
      Array.iter (fun a -> Array.fill a 0 2 false) seen;
      []
    end
    else
      let r =
        List.map
          (fun i ->
             let n = v.P.row - pv.(i) + 1 in
             let ks =
               match wret v i, cb v i "PC" with
               | Some (0x0571 | 0x0572), Some (0x0A | 0x0B) when n = 10 && pv.(i) >= 0 -> [ 0 ]
               | Some 0x0676, Some 0x0F when n = 9 && pv.(i) >= 0 && is_a v i "PC" 0x76 -> [ 1 ]
               | _ -> []
             in
             List.iter (fun k -> seen.(i).(k) <- true) ks;
             if is_b v i "PKT_EOP" 0 && is_a v i "PKT_EOP" 1 then pv.(i) <- (if from_close then v.P.row else v.P.row + 1);
             ks <> [] && seen.(i).(0) && seen.(i).(1))
          cores
      in
      hit (List.exists (fun b -> b) r)

let p046 = p046_with ~from_close:false

(* PKRX-047: the four flags hold from a close up to the next SYNC detection, PKT_TX_START or CLR_PKT *)
let flags4 = [ "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP" ]

let p047_with isc () =
  let hold = Array.make 3 None in
  fun (v : P.view) ->
    if v.P.rst then begin
      Array.fill hold 0 3 None; []
    end
    else
      let r =
        List.map
          (fun i ->
             let clr = det v i || (match wret v i with Some w -> isc w | None -> false) || (is_b v i "TX_PH" 0 && ga v i "TX_PH" > 0) in
             let h = match hold.(i) with Some f -> f = List.map (cb v i) flags4 | None -> false in
             if closing v i then hold.(i) <- Some (List.map (ca v i) flags4)
             else if clr || not h then hold.(i) <- None;
             h && clr)
          cores
      in
      hit (List.exists (fun b -> b) r)

(* round 2 (X1): the CLR_PKT end in any encoding (is_clr_pkt); round 1 only 0xD110 *)
let p047 = p047_with is_clr_pkt

(* PKRX-048: data, nothing after the PID: CRC_OK 0, status n = 0 *)
let p048 =
  ev (fun _ v i ->
      hit (closing v i && ph v i = 2 && cls v i = 3 && is_b v i "RX_BITS" 0 && is_a v i "CRC_OK" 0 && is_a v i "PKT_EOP" 1
           && status_ok v i))

(* PKRX-049 and 051: data / handshake with nbytes 1, otherwise valid: CRC_OK 0 *)
let p_nb1 c =
  ev (fun _ v i ->
      hit (closing v i && ph v i = 2 && cls v i = c && nbytes v i = 1 && pid_ok (pidr v i) && is_b v i "STF_STK" 0
           && lnst v i = 1 && is_a v i "CRC_OK" 0 && is_a v i "PKT_EOP" 1))

(* PKRX-050: data with ACC_L 1, nbytes 0, t > 0 and ISR_CNT < t: the removal saturates at 0 *)
let p050 = ev (fun _ v i -> hit (status_ok v i && nbytes v i = 0 && tbits v i > 0 && gb v i "ISR_CNT" < tbits v i))

(* PKRX-052: a stuff slot (stuffed 0) in phase PID within the first 6 PID bits *)
let p052 = ev (fun _ v i -> hit (stuff_slot v i && ph v i = 1 && tbits v i < 6 && kept v i "STF_PEND" && kept v i "PIDREG"))

(* PKRX-053: a stuff slot (stuffed 0) in phase PAYLOAD within the first 6 payload bits *)
let p053 = evt (fun t v i -> hit (stuff_slot v i && ph v i = 2 && t.nbits < 6 && kept v i "STF_PEND"))

(* PKRX-054: a stuff error in the PID of a handshake: STF_STK at the PID completion, STUFF_ERR 1, CRC_OK 0 *)
let p054 =
  evt (fun t v i -> hit (t.pidstk && closing v i && ph v i = 2 && cls v i = 2 && is_a v i "STUFF_ERR" 1 && is_a v i "CRC_OK" 0))

(* PKRX-055: a stuff error in the PID of a data packet with ACC_L 1: no insert, CRC_OK 0 *)
let p055 =
  evt (fun t v i ->
      hit (t.pidstk && closing v i && ph v i = 2 && cls v i = 3 && is_b v i "ACC_L" 1 && t.stk_n >= 1 && (not t.ins_stk)
           && is_a v i "CRC_OK" 0 && is_a v i "STUFF_ERR" 1))

(* PKRX-056 / 057: firmware bits in ISR before an ACK / a data packet with ACC_L 0 are left as they were *)
let p056 = evt (fun t v i -> hit (closing v i && ph v i = 2 && is_b v i "PIDREG" 0xD2 && t.c0 > 0 && isr_is0 t v i))

let p057 = evt (fun t v i -> hit (closing v i && ph v i = 2 && cls v i = 3 && is_b v i "ACC_L" 0 && t.c0 > 0 && isr_is0 t v i))

(* PKRX-058: firmware bits cleared at the 8th PID bit of a token and of a data packet with ACC_L 1 *)
let p058 =
  ev (fun _ v i ->
      if pidc v i && gb v i "ISR_CNT" > 0 && isr_clear v i then
        sel [ ("token", ga v i "PIDREG" land 3 = 1); ("data", ga v i "PIDREG" land 3 = 3 && is_a v i "ACC_L" 1) ]
      else [])

(* PKRX-059: ISR_DIR 1, ISR_THR 8, AUTOPUSH 0: the status word with the literal removal, t >= 1 *)
let p059 =
  ev (fun _ v i ->
      hit (status_ok v i && tbits v i >= 1 && match cfg v i 0 with Some s -> s land 0x0AF0 = 0x0280 | None -> false))

(* PKRX-060: an unqualified SE0 holding a payload tick (no-bit slot); at its end no close *)
let p060 () =
  let mk_ = Array.make 3 false in
  fun (v : P.view) ->
    if v.P.rst then begin
      Array.fill mk_ 0 3 false; []
    end
    else
      let r =
        List.map
          (fun i ->
             let s = lnst v i in
             let h =
               mk_.(i) && s > 0 && gb v i "SE0_CNT" > 0 && is_b v i "EOPQ" 0 && ph v i = 2 && is_a v i "RX_PH" 2 && mon_on v i
             in
             if tick v i && (not (tick_d v i)) && s = 0 && ph v i = 2 && kept v i "RX_BITS" && mon_on v i then mk_.(i) <- true
             else if s <> 0 then mk_.(i) <- false;
             h)
          cores
      in
      hit (List.exists (fun b -> b) r)

(* PKRX-061: SE1 at a payload tick: no-bit slot *)
let p061 =
  ev (fun _ v i ->
      hit (tick v i && (not (tick_d v i)) && lnst v i = 3 && ph v i = 2 && mon_on v i && kept v i "RX_BITS" && kept v i "RXBIT"
           && is_a v i "RX_PH" 2))

(* PKRX-062: a data packet valid up to its EOP, closed by K: PKT_EOP 1, CRC_OK 0 *)
let p062 =
  ev (fun _ v i ->
      hit (closing v i && ph v i = 2 && cls v i = 3 && lnst v i = 2 && is_b v i "CRC_BB" 1 && nbytes v i >= 2
           && nbytes v i <= 10 && pid_ok (pidr v i) && is_b v i "STF_STK" 0 && is_a v i "PKT_EOP" 1 && is_a v i "CRC_OK" 0))

(* PKRX-063: a tick in the EOP cycle of a keep-alive (HUNT): no-bit slot, BARE_EOP. Round 2 (X4 low note): BARE_EOP
   0 before, so the set is visible (round 1 ~bare0:false) *)
let p063_with ~bare0 =
  ev (fun _ v i ->
      hit (tick v i && (not (tick_d v i)) && eop v i && ph v i = 0 && lnst v i = 1 && ((not bare0) || is_b v i "BARE_EOP" 0)
           && is_a v i "BARE_EOP" 1 && kept v i "SYNC_Z" && kept v i "RXBIT"))

let p063 = p063_with ~bare0:true

(* PKRX-064: RX_EN 0 mid-payload with RX_PH held, then the packet's next EOP closes it. Round 2 (review row
   PKRX-064): PAYLOAD only (t.offm); round 1 (~pid:true) also RX_EN 0 in phase PID (t.offm0) *)
let p064_with ~pid = evt (fun t v i -> hit ((if pid then t.offm0 else t.offm) && closing v i && is_a v i "PKT_EOP" 1 && is_a v i "RX_PH" 0))
let p064 = p064_with ~pid:false

(* PKRX-065 (DIAG): PKT_MODE written 1 -> 0 while RX_PH <> HUNT stops the model; label = RX_PH. Round 2 (X3): the
   error is judged on c+1 (isa 4539-4544), so the write row must be steady (RX_PH(c+1) = RX_PH(c)); round 1
   (~st:false) labelled by RX_PH held in c *)
let p065_with ~st =
  ev (fun _ v i ->
      match herr_w v i 0x13 with
      | Some d when cfg_bit v i 0x13 5 && d land 0x20 = 0 && ((not st) || steady v i) ->
        sel [ ("PID", is_b v i "RX_PH" 1); ("PAYLOAD", is_b v i "RX_PH" 2) ]
      | _ -> [])

let p065 = p065_with ~st:true

(* PKRX-068: RX_EN 0 in packet mode: a pair transition (J/K <> LAST_JK) is an ordinary NCO step *)
let p068 =
  ev (fun _ v i ->
      hit (jkst v i && pktm v i && (not (rxen v i)) && running v i
           && (match cb v i "LAST_JK" with Some l -> l <> lnst v i - 1 | None -> false)
           && (not (restart v i)) && (not (anchor v i)) && nco_normal v i))

(* PKRX-069: DIFF 0: re-phase (ACC <- the re-phase value, tick of d suppressed) on a change of VIS[INSEL[VP_B]] with
   INSEL as held in d *)
let se_trig v i =
  match vp_b v i with
  | Some b -> (match vin v i b, vin_prev v i b with Some x, Some y -> x <> y | _ -> false)
  | None -> false

let p069_with trig =
  ev (fun _ v i ->
      hit (pktm v i && (not (difm v i)) && rxen v i && running v i && unmasked v i && trig v i && (not (restart v i))
           && (not (anchor v i))
           && (match rph_val v i with Some r -> ca v i "ACC" = Some r | None -> false)
           && not (tick v i)))

let p069 = p069_with se_trig

(* PKRX-070: a valid close on a core with the generic configuration of PKTX-039 (NRZI_EN 0, STUFF_EN 1, CRC_EN 1,
   CRC_POLY 0x07, STUFF_RUN 2, CRC_W 7) *)
let p070_with ~crc =
  ev (fun _ v i ->
      hit (close_ok v i && verdict v i && is_a v i "CRC_OK" 1 && ((not crc) || cls v i = 1 || cls v i = 3)
           && (match cfg v i 0x08, cfg v i 0x09, cfg v i 0x0D with
               | Some b, Some p, Some f -> b land 0x1C = 0x18 && p = 0x07 && f land 0x3C7 = 0x1C2
               | _ -> false)
           && ((not (st_push v i)) || status_ok v i)))

(* round 2 (UNCLEAR, reading B, ruling W6-22 (2)): "still exactly USB" includes the CRC, so the close is of a token
   or data packet (class 01 or 11), where the generic CRC_POLY and CRC_W could act (isa 5013, 5023); round 1
   ~crc:false also counted a handshake *)
let p070 = p070_with ~crc:true

(* PKRX-071: SE0_MIN written in an SE0 run (count already >= the new value, not qualified in the write cycle): EOPQ
   rises in the next cycle, the new value held there *)
let p071_with ~same () =
  let pend = Array.make 3 (-1) in
  fun (v : P.view) ->
    if v.P.rst then begin
      Array.fill pend 0 3 (-1); []
    end
    else
      let r =
        List.map
          (fun i ->
             let s0 = lnst v i = 0 && mon_on v i in
             let h =
               if same then begin
                 match wcfg_to v i 0x14 with
                 | Some m ->
                   s0 && is_b v i "EOPQ" 0 && is_a v i "EOPQ" 1 && gb v i "SE0_CNT" + 1 >= max (m land 0x3F) 1
                   && gb v i "SE0_CNT" + 1 < max (se0min v i) 1
                 | None -> false
               end
               else pend.(i) >= 0 && s0 && se0min v i = pend.(i) && is_b v i "EOPQ" 0 && is_a v i "EOPQ" 1
             in
             (pend.(i) <-
                match wcfg_to v i 0x14 with
                | Some m when s0 && is_a v i "EOPQ" 0 && ga v i "SE0_CNT" >= max (m land 0x3F) 1 -> m land 0x3F
                | _ -> -1);
             h)
          cores
      in
      hit (List.exists (fun b -> b) r)

let p071 = p071_with ~same:false

(* PKRX-072 / 073: RX_ACCEPT written in the row before / in the row of the data PID completion: ACC_L = the new /
   the old value *)
let p07x ~before () =
  let last = Array.make 3 None in
  fun (v : P.view) ->
    if v.P.rst then begin
      Array.fill last 0 3 None; []
    end
    else
      let r =
        List.map
          (fun i ->
             let w = acc_write v i and held = b2i (cfg_bit v i 0x0E 0) in
             let h =
               pidc v i && ga v i "PIDREG" land 3 = 3
               &&
               if before then (match last.(i) with Some (x, old) -> x <> old && ga v i "ACC_L" = x | None -> false)
               else (match w with Some x -> x <> held && ga v i "ACC_L" = held | None -> false)
             in
             last.(i) <- (match w with Some x -> Some (x, held) | None -> None);
             h)
          cores
      in
      hit (List.exists (fun b -> b) r)

let p072 = p07x ~before:true
let p073 = p07x ~before:false

(* PKRX-078: a data packet of exactly 15 bytes (120 payload data bits): nbytes 15, invalid *)
let p078 =
  evt (fun t v i -> hit (close_ok v i && ph v i = 2 && cls v i = 3 && nbytes v i = 15 && t.nbits = 120 && is_a v i "CRC_OK" 0))

(* PKRX-079: in one data packet, byte completions with nbytes 15 held update CRC_BB (0 -> 1 at the residual) and
   STF_STK (from STF_PEND) *)
let p079 () =
  let seen = Array.init 3 (fun _ -> Array.make 2 false) in
  fun (v : P.view) ->
    if v.P.rst then begin
      Array.iter (fun a -> Array.fill a 0 2 false) seen; []
    end
    else
      let r =
        List.map
          (fun i ->
             if det v i then Array.fill seen.(i) 0 2 false;
             let ks =
               if completion v i && nbytes v i = 15 && cls v i = 3 then
                 (if is_b v i "CRC_BB" 0 && is_a v i "CRC_BB" 1 && is_a v i "CRC_R" 0x800D then [ 0 ] else [])
                 @ (if is_b v i "STF_PEND" 1 && is_b v i "STF_STK" 0 && is_a v i "STF_STK" 1 then [ 1 ] else [])
               else []
             in
             List.iter (fun k -> seen.(i).(k) <- true) ks;
             ks <> [] && seen.(i).(0) && seen.(i).(1))
          cores
      in
      hit (List.exists (fun b -> b) r)

(* PKRX-080 (DIAG): DIFF changed while RX_PH <> HUNT; round 2 (X3): on c+1 (steady), round 1 ~st:false *)
let p080_with ~st =
  ev (fun _ v i ->
      match herr_w v i 0x13 with
      | Some d when (d lsr 4) land 1 <> b2i (cfg_bit v i 0x13 4) && gb v i "RX_PH" <> 0 && ((not st) || steady v i) -> P.one
      | _ -> [])

let p080 = p080_with ~st:true

(* PKRX-082: a stuff error in the PID, then a close in phase PID: STUFF_ERR 0, CRC_OK 0 *)
let p082 =
  ev (fun _ v i ->
      hit (closing v i && ph v i = 1 && is_b v i "STF_PEND" 1 && is_b v i "STF_STK" 0 && is_a v i "STUFF_ERR" 0
           && is_a v i "CRC_OK" 0 && is_a v i "PKT_EOP" 1))

(* ---- PKRX-074 to 077 (round 2): transactions of the firmware fw/usb/usb_device.s on one core (ruling W6-22 (6):
   it counts as "the test firmware written from isa 6.14.3"), judged by their effects in the view, not by the
   firmware's addresses ---- *)

(* the packet a core sends (isa 6.12.1-6.12.2, 5310-5336): from PKT_TX_START applied (TX_PH IDLE -> SYNC) the DATA
   slots are the delivered ticks with TX_PH = DATA held, each emitting TXHOLD.VALUE (TXHOLD.VALID 1); the packet
   ends at the release slot (TX_PH RELEASE (6) -> IDLE); an abort (TX_PH -> ABORT (5)) spoils it. tx_step gives, in
   the release row of a packet with exactly 8 DATA bits (a handshake), its PID (sent LSB first), else None *)
type txt = { mutable on : bool; mutable tb : int list; mutable ab : bool }

let txt0 () = { on = false; tb = []; ab = false }

let tx_step x v i =
  let r =
    if x.on && is_b v i "TX_PH" 6 && is_a v i "TX_PH" 0 then begin
      x.on <- false;
      if (not x.ab) && List.length x.tb = 8 then Some (List.fold_left (fun a b -> (a lsl 1) lor b) 0 x.tb) else None
    end
    else None
  in
  if is_b v i "TX_PH" 0 && ga v i "TX_PH" > 0 then begin
    x.on <- true; x.tb <- []; x.ab <- false
  end;
  if x.on && is_b v i "TX_PH" 2 && tick_d v i && is_b v i "TXHOLD.VALID" 1 then x.tb <- gb v i "TXHOLD.VALUE" :: x.tb;
  if x.on && is_a v i "TX_PH" 5 then x.ab <- true;
  r

let tx_idle v i = is_b v i "TX_PH" 0 && is_a v i "TX_PH" 0
let evb_a v k = match av v "EVT" with Some x -> (x lsr k) land 1 | None -> -1
let tok_close v i pid = close_ok v i && ph v i = 2 && is_b v i "PIDREG" pid && is_a v i "CRC_OK" 1

(* a valid data close whose payload words and status word were pushed (as PKRX-018, n >= 0) *)
let data_stored t v i = status_ok v i && verdict v i && List.rev t.words = words_exp t (max (nbytes v i - 2) 0)

(* a per-core stage machine f t x st v i -> (new stage, hit) with the packet tracker t (updated after it) and the
   transmit tracker x; [sent] = tx_step of this row *)
let stages f () =
  let ts = Array.init 3 (fun _ -> tr0 ()) and xs = Array.init 3 (fun _ -> txt0 ()) and st = Array.make 3 0 in
  fun (v : P.view) ->
    if v.P.rst then begin
      for k = 0 to 2 do
        ts.(k) <- tr0 (); xs.(k) <- txt0 (); st.(k) <- 0
      done;
      []
    end
    else begin
      let r =
        List.map
          (fun i ->
             let sent = tx_step xs.(i) v i in
             let s', h = f ts.(i) sent st.(i) v i in
             st.(i) <- s';
             upd v i ts.(i);
             h)
          cores
      in
      hit (List.exists (fun b -> b) r)
    end

(* PKRX-074: OUT accepted: a valid OUT token close; the marker 0x00E1 pushed; RX_ACCEPT written 0 -> 1; the next
   close a valid data packet with ACC_L 1 whose payload words and status word are pushed; then the core sends ACK
   0xD2 (isa 6.14.3, usb_device.s labels out, acc, ack). [early] (plant): hit at the data close *)
let p074_with ~early =
  stages (fun t sent s v i ->
      match s with
      | 0 -> ((if tok_close v i 0xE1 then 1 else 0), false)
      | 1 -> ((if pushed v i = Some 0xE1 then 2 else if closing v i then 0 else 1), false)
      | 2 ->
        let w01 = cfg v i 0x0E <> None && (not (cfg_bit v i 0x0E 0)) && (match ca v i "CFG.0x0E" with Some x -> x land 1 = 1 | None -> false) in
        ((if w01 then 3 else if closing v i then 0 else 2), false)
      | 3 -> if closing v i then (if data_stored t v i then (4, early) else (0, false)) else (3, false)
      | _ -> (match sent with Some 0xD2 -> (0, not early) | Some _ -> (0, false) | None -> ((if det v i then 0 else 4), false)))

let p074 = p074_with ~early:false

(* PKRX-075: SETUP: a valid SETUP token close with words in the TX FIFO and EV5 = EV7 = 1; with no transmit in
   between, the marker 0x002D is pushed with the TX FIFO empty and EV5 = EV7 = 0 (flushed and cleared before the
   marker); the next close a valid data packet stored; then ACK 0xD2 (usb_device.s labels sflush, sdone, acc) *)
let p075_with ~early =
  stages (fun t sent s v i ->
      match s with
      | 0 -> ((if tok_close v i 0x2D && gb v i "TXF.COUNT" >= 1 && evb v 5 = 1 && evb v 7 = 1 then 1 else 0), false)
      | 1 ->
        if not (tx_idle v i) then (0, false)
        else (
          match pushed v i with
          | Some 0x2D -> ((if is_b v i "TXF.COUNT" 0 && evb v 5 = 0 && evb v 7 = 0 then 2 else 0), false)
          | Some _ -> (0, false)
          | None -> ((if closing v i then 0 else 1), false))
      | 2 -> if closing v i then (if data_stored t v i then (3, early) else (0, false)) else (2, false)
      | _ -> (match sent with Some 0xD2 -> (0, not early) | Some _ -> (0, false) | None -> ((if det v i then 0 else 3), false)))

let p075 = p075_with ~early:false

(* PKRX-076: OUT with EV4 clear (EV0 = EV7 = 0, so EV4 is the one cause, X2): nothing pushed and RX_ACCEPT not
   written 1; the next close a valid DATA0/DATA1 with ACC_L 0 (nothing stored); then NAK 0x5A (usb_device.s labels
   out, onak, nak) *)
let p076_with ~early =
  stages (fun _ sent s v i ->
      match s with
      | 0 -> ((if tok_close v i 0xE1 && evb v 4 = 0 && evb v 0 = 0 && evb v 7 = 0 then 1 else 0), false)
      | 1 ->
        if pushed v i <> None || acc_write v i = Some 1 then (0, false)
        else if closing v i then
          if close_ok v i && verdict v i && is_a v i "CRC_OK" 1 && (is_b v i "PIDREG" 0xC3 || is_b v i "PIDREG" 0x4B)
             && is_b v i "ACC_L" 0 && kept v i "RXF.COUNT"
          then (2, early)
          else (0, false)
        else (1, false)
      | _ -> (match sent with Some 0x5A -> (0, not early) | Some _ -> (0, false) | None -> ((if det v i then 0 else 2), false)))

let p076 = p076_with ~early:false

(* PKRX-077: the end of a bus reset (an SE0 longer than 2.5 us, read as for PKRX-037: run * 1024 > 15 * NCO_PER),
   EV3 0 at its start and 1 at its end (set during it), words in the TX FIFO and EV5 = 1 at its end; with no
   transmit, the row where EV5 goes 1 -> 0 with the TX FIFO empty (usb_device.s labels busrst, flush, rstend) *)
let p077_with ~early () =
  let ts = Array.init 3 (fun _ -> tr0 ()) and st = Array.make 3 0 and e3 = Array.make 3 (-1) in
  fun (v : P.view) ->
    if v.P.rst then begin
      for k = 0 to 2 do
        ts.(k) <- tr0 (); st.(k) <- 0; e3.(k) <- -1
      done;
      []
    end
    else begin
      let r =
        List.map
          (fun i ->
             let t = ts.(i) in
             if lnst v i = 0 && mon_on v i && t.run = 0 then e3.(i) <- evb v 3;
             let h =
               if st.(i) = 0 then begin
                 if eop v i && ph v i = 0 && longse0 t v i && e3.(i) = 0 && evb v 3 = 1 && gb v i "TXF.COUNT" >= 1 && evb v 5 = 1 then begin
                   st.(i) <- 1; early
                 end
                 else false
               end
               else if (not (tx_idle v i)) || det v i then begin
                 st.(i) <- 0; false
               end
               else if evb v 5 = 1 && evb_a v 5 = 0 && is_b v i "TXF.COUNT" 0 then begin
                 st.(i) <- 0; not early
               end
               else false
             in
             upd v i t;
             h)
          cores
      in
      hit (List.exists (fun b -> b) r)
    end

let p077 = p077_with ~early:false

let pd id cases make = { P.id; cases; make }
let one_ id make = pd id P.Single make

let preds_real : P.pred list =
  [ one_ "PKRX-001" p001; one_ "PKRX-002" (p_w ~w:12 ~m:22 ~q:0); one_ "PKRX-003" (p_w ~w:21 ~m:22 ~q:0);
    one_ "PKRX-004" (p_w ~w:22 ~m:22 ~q:1); one_ "PKRX-005" (p_w ~w:32 ~m:22 ~q:1);
    pd "PKRX-006" (P.Labels [ "10"; "17"; "18"; "25" ]) p006; one_ "PKRX-007" p007; one_ "PKRX-008" p008;
    one_ "PKRX-009" p009; one_ "PKRX-010" p010;
    pd "PKRX-011" (P.Labels [ "full"; "lost1"; "lost2"; "lost3"; "lost4"; "two-zeros" ]) p011; one_ "PKRX-012" p012;
    pd "PKRX-013" (P.Labels (List.map fst pid_names)) p013; one_ "PKRX-014" p014; one_ "PKRX-015" p015;
    one_ "PKRX-016" p016; one_ "PKRX-017" p017; one_ "PKRX-018" p018; one_ "PKRX-019" p019; one_ "PKRX-020" p020;
    one_ "PKRX-021" p021; one_ "PKRX-022" (drib 0); one_ "PKRX-023" (drib 1); one_ "PKRX-024" (drib 2);
    one_ "PKRX-025" (drib 3); one_ "PKRX-026" (drib 4); one_ "PKRX-027" (drib 5); one_ "PKRX-028" (drib 6);
    one_ "PKRX-029" (drib 7); one_ "PKRX-030" p030; one_ "PKRX-031" p031; one_ "PKRX-032" p032;
    pd "PKRX-033"
      (P.Labels [ "valid-odd"; "valid-even"; "invalid"; "stuff-error"; "DATA0"; "DATA1"; "DATA2"; "MDATA"; "n0-n8" ])
      p033;
    one_ "PKRX-034" p034; one_ "PKRX-035" p035; one_ "PKRX-036" p036; one_ "PKRX-037" p037; one_ "PKRX-038" p038;
    one_ "PKRX-040" p040; one_ "PKRX-041" p041; one_ "PKRX-042" p042; one_ "PKRX-043" p043; one_ "PKRX-044" p044;
    one_ "PKRX-045" p045; one_ "PKRX-046" p046; one_ "PKRX-047" p047; one_ "PKRX-048" p048; one_ "PKRX-049" (p_nb1 3);
    one_ "PKRX-050" p050; one_ "PKRX-051" (p_nb1 2); one_ "PKRX-052" p052; one_ "PKRX-053" p053; one_ "PKRX-054" p054;
    one_ "PKRX-055" p055; one_ "PKRX-056" p056; one_ "PKRX-057" p057; pd "PKRX-058" (P.Labels [ "token"; "data" ]) p058;
    one_ "PKRX-059" p059; one_ "PKRX-060" p060; one_ "PKRX-061" p061; one_ "PKRX-062" p062; one_ "PKRX-063" p063;
    one_ "PKRX-064" p064; pd "PKRX-065" (P.Labels [ "PID"; "PAYLOAD" ]) p065; one_ "PKRX-068" p068; one_ "PKRX-069" p069;
    one_ "PKRX-070" p070; one_ "PKRX-071" p071; one_ "PKRX-072" p072; one_ "PKRX-073" p073; one_ "PKRX-074" p074;
    one_ "PKRX-075" p075; one_ "PKRX-076" p076; one_ "PKRX-077" p077; one_ "PKRX-078" p078; one_ "PKRX-079" p079;
    one_ "PKRX-080" p080; one_ "PKRX-082" p082 ]

(* the round-1 predicates of the bins changed in round 2 (commit 549f8efc; the red step of round 2 registers them),
   and stubs for PKRX-074 to 077 (no round-1 predicate) *)
let r1_makes =
  [ ("PKRX-010", p010_with (fun w -> w = 0x5300)); ("PKRX-012", p012_with ~flag:false); ("PKRX-017", p017_with ~iso:false);
    ("PKRX-034", p034_with ~ov0:false); ("PKRX-035", p035_with ~deliv:false ~req:false); ("PKRX-036", p036_with ~glitch:true);
    ("PKRX-042", p042_with ~same:false); ("PKRX-043", p043_with (fun w -> w = 0xD110));
    ("PKRX-047", p047_with (fun w -> w = 0xD110)); ("PKRX-063", p063_with ~bare0:false); ("PKRX-064", p064_with ~pid:true);
    ("PKRX-065", p065_with ~st:false); ("PKRX-070", p070_with ~crc:false); ("PKRX-080", p080_with ~st:false) ]

let preds_r1 =
  List.map
    (fun (p : P.pred) ->
       match List.assoc_opt p.P.id r1_makes with
       | Some m -> { p with P.make = m }
       | None -> if List.mem p.P.id [ "PKRX-074"; "PKRX-075"; "PKRX-076"; "PKRX-077" ] then { p with P.make = (fun () _ -> []) } else p)
    preds_real

(* ---- the line model of the batch stimuli (isa 6.7, 6.8, 6.10, 6.11; Pusb for CRC, stuffing and NRZI) ----
   Line states per cycle: J, K, Z (SE0), O (SE1); D+ on V bit 0, D- on V bit 1 (Pusb.pkt_cfg: VP_A = vpin0 = input
   0, VP_B = vpin1 = input 1). A state list placed at t0 shows state k in the cycles t with floor((t - t0) / p_usb) =
   k (Pusb.state_at). The ticks of a receiving core are computed with the NCO rule of isa 2.6 (sum = ACC + 256, tick
   iff sum >= p, ACC <- sum - p) and the pair re-phase of isa 6.11 (a J or K state other than the last J/K state,
   with RX_EN as held: ACC(d+1) <- min(p/2 + 256 * CLKREC_ADV, p - 256), no tick in d), from the core's refetch cycle
   with ACC 0 (the NCO_PER write while halted restarts it) and LAST_JK = J. A tick in state k samples state k; the
   receiver's destuffing starts with STUFF_CNT 1 at the SYNC's last bit (isa 6.13.3) and makes every 7th bit of a run
   of six 1s a stuff slot (isa 6.8). Rows: row c = c + 3 (one reset block). V = 0 at c = 0, 1 (tools/lockstep/README.md S4,
   RD-74: both synchronizer stages are reset); the cores start at 300 or later. *)
type ls = J | K | Z | O

let vbits = function J -> 2 | K -> 1 | Z -> 0 | O -> 3
let pf = Pusb.p_usb
let kof t0 t = int_of_float (floor (float_of_int (t - t0) /. pf))

let sstart t0 k =
  let t = ref (t0 + int_of_float (float_of_int k *. pf) - 2) in
  while !t < t0 || kof t0 !t < k do incr t done;
  !t

let la (ln : ls array) t = if t >= 0 && t < Array.length ln then ln.(t) else J
let ai (a : int array) k = if k >= 0 && k < Array.length a then a.(k) else -1000

let fill (ln : ls array) a b s =
  for t = max a 0 to min b (Array.length ln) - 1 do ln.(t) <- s done

let put (ln : ls array) t0 sts =
  let a = Array.of_list sts in
  let n = Array.length a in
  let t = ref (max t0 0) in
  while !t < Array.length ln && kof t0 !t < n do
    ln.(!t) <- a.(kof t0 !t);
    incr t
  done

type pk = {
  t0 : int;
  det_k : int;  (* the state of the SYNC's last bit *)
  dpos : int array;  (* data bit index after the SYNC (destuffed) -> its state *)
  spos : (int * bool) list;  (* stuff slots after the SYNC: state, error *)
  dend : int;  (* the first cycle after the data states *)
  e : int;  (* the EOP cycle (first non-SE0 state of the EOP list), -1 without one *)
}

let mk ?(sync = Pusb.sync) ?(stuffed = true) ?(tail = []) ?(eop = [ Z; Z; J ]) (ln : ls array) t0 bits =
  let raw = (if stuffed then Pusb.stuff (sync @ bits) else sync @ bits) @ tail in
  let dst = List.map (fun l -> if l = 0 then J else K) (Pusb.nrzi raw) in
  put ln t0 (dst @ eop);
  let ra = Array.of_list raw and ns = List.length sync in
  let dp = ref [] and sl = ref [] and cnt = ref 1 in
  for k = ns to Array.length ra - 1 do
    if !cnt = 6 then begin
      sl := (k, ra.(k) = 1) :: !sl;
      cnt := 0
    end
    else begin
      dp := k :: !dp;
      cnt := if ra.(k) = 1 then min (!cnt + 1) 15 else 0
    end
  done;
  let nd = List.length dst in
  let rec nz j = function Z :: r -> nz (j + 1) r | _ -> j in
  { t0; det_k = ns - 1; dpos = Array.of_list (List.rev !dp); spos = List.rev !sl; dend = sstart t0 nd;
    e = (if eop = [] then -1 else sstart t0 (nd + nz 0 eop)) }

let nper = 0x2155
let rphase = min ((nper / 2) + (256 * 7)) (nper - 256)

let ticks ?(rx = (fun (_ : int) -> true)) (ln : ls array) r =
  let n = Array.length ln in
  let tk = Array.make n false in
  let acc = ref 0 and last = ref J in
  for t = max r 0 to n - 1 do
    let s = ln.(t) in
    let jk = s = J || s = K in
    if rx t && jk && s <> !last then acc := rphase
    else begin
      let sm = !acc + 256 in
      if sm >= nper then begin
        tk.(t) <- true;
        acc := sm - nper
      end
      else acc := sm
    end;
    if jk then last := s
  done;
  tk

(* the tick in state k of a list placed at t0, -1000 if none *)
let tin (tk : bool array) t0 k =
  if k < 0 then -1000
  else begin
    let a = sstart t0 k and b = sstart t0 (k + 1) in
    let r = ref (-1000) in
    for t = b - 1 downto a do if t >= 0 && t < Array.length tk && tk.(t) then r := t done;
    !r
  end

let next_tick (tk : bool array) t =
  let n = Array.length tk in
  let rec go t = if t >= n then -1000 else if tk.(t) then t else go (t + 1) in
  go (max t 0)

let det_of tk p = tin tk p.t0 p.det_k
let pidc_of tk p = tin tk p.t0 (ai p.dpos 7)
let stf_of tk p = match p.spos with (k, _) :: _ -> tin tk p.t0 k | [] -> -1000

(* packet contents (USB 2.0 §8.3, §8.4; isa 6.13.3-6.13.4); CRC5 x^5 + x^2 + 1, init 0x1F, inverted, sent MSB first *)
let crc5 f = Pusb.crc_out ~w:5 ~poly:0x05 ~init:0x1F ~xorout:0x1F f
let tok pid addr endp = let f = Pusb.lsb_bits 7 addr @ Pusb.lsb_bits 4 endp in Pusb.byte_bits pid @ f @ crc5 f
let sof fr = let f = Pusb.lsb_bits 11 fr in Pusb.byte_bits 0xA5 @ f @ crc5 f
let hs pid = Pusb.byte_bits pid
let dat pid l = Pusb.data pid l
let tl k = List.init k (fun j -> j land 1)
let lostk k = List.init (7 - k) (fun _ -> 0) @ [ 1 ]
let flip_last l = let n = List.length l in List.mapi (fun k b -> if k = n - 1 then 1 - b else b) l
let last_lv raw = match List.rev (Pusb.nrzi raw) with l :: _ -> l | [] -> 0

let rxc ?(acc = 1) ?(se0 = 22) ?(be = 0x02) ?(pins = 0x34) ?(sh = 0x0800) ?(ins = 0x0010) () =
  [ (0x11, ins); (0x13, pins); (0x08, be); (0x02, 0x2155); (0x06, 0x70); (0x14, se0); (0x00, sh); (0x0E, acc) ]

let vs_of (ln : ls array) c = if c < 2 then 0 else vbits (la ln c)
let f c = P.First (row c)

(* pk-a (monitor, SE0 filter, keep-alive, bus reset, RX_EN 0): core0 receives (SE0_MIN 22, RX_ACCEPT 1; 256-263),
   PARK (264), START 300; core1 receives with SE0_MIN 18 (266-273), T_CFG k_T 2 (274), the idle loop of isa 6.13.9 at
   0 (275-281: 0 WAIT !J, 1 JMP !SE0,5, 2 WAIT !SE0,TR, 3 JMP 6, 4 JMP 0, 5 JMP 0, 6 PARK), TR 32 (282), START 302;
   core2 in packet mode with BE_CTL 0 (284-291), PARK (292), START 304. Line (J between events): a DATA0 [5A] from
   400 (core2: RX_EN 0, ticks are packet-idle slots, no re-phase); a keep-alive SE0 30 ending in a tick cycle of
   core0 (a_x63); core2 RX_EN 1 (a_w1), SE0_MIN 0 (a_w1 + 1); SE0 26 then K 20 (a_qi), SE0 26 then SE1 3 (a_qs);
   SE0 pulses of 1, 10, 12, 17, 18, 21, 22, 25, 32 cycles 100 apart (a_q0); core2 SE0_MIN 63 (a_w2), SE0 63 (a_s63);
   SE0 40 (a_s71) with core2 SE0_MIN 10 written in its 31st cycle; a bus reset SE0 200 on the idle bus (a_b0); a
   packet cut after one payload byte, then SE0 200 (a_p38); a DATA0 [01 02] whose EOP is an SE0 of 12 (lost), a
   keep-alive SE0 30 400 cycles later (a_k36); a DATA0 [01 02 03 04] with core0 BE_CTL 0 written at its payload bit
   4 and 2 at its payload bit 20 (a_p64). *)
let a_ln = Array.make 12000 J
let a_d0 = mk a_ln 400 (dat 0xC3 [ 0x5A ])
let a_e1 = a_d0.e
let a_x63 = next_tick (ticks a_ln 301) (a_e1 + 130)
let () = fill a_ln (a_x63 - 30) a_x63 Z
let a_w1 = a_x63 + 50
let a_qi = a_w1 + 100
let () = begin fill a_ln a_qi (a_qi + 26) Z; fill a_ln (a_qi + 26) (a_qi + 46) K end
let a_qs = a_qi + 150
let () = begin fill a_ln a_qs (a_qs + 26) Z; fill a_ln (a_qs + 26) (a_qs + 29) O end
let a_q0 = a_qs + 150
let a_widths = [ 1; 10; 12; 17; 18; 21; 22; 25; 32 ]
let a_pe w = a_q0 + (100 * index w a_widths) + w
let () = List.iteri (fun k w -> fill a_ln (a_q0 + (100 * k)) (a_q0 + (100 * k) + w) Z) a_widths
let a_w2 = a_q0 + 950
let a_s63 = a_w2 + 50
let a_e63 = a_s63 + 63
let () = fill a_ln a_s63 a_e63 Z
let a_s71 = a_e63 + 100
let () = fill a_ln a_s71 (a_s71 + 40) Z
let a_b0 = a_s71 + 240
let a_e37 = a_b0 + 200
let () = fill a_ln a_b0 a_e37 Z
let a_p38 = mk ~eop:[] a_ln (a_e37 + 150) (Pusb.byte_bits 0xC3 @ Pusb.byte_bits 0x11)
let a_e38 = a_p38.dend + 200
let () = fill a_ln a_p38.dend a_e38 Z
let a_p36 = mk ~eop:[] a_ln (a_e38 + 150) (dat 0xC3 [ 0x01; 0x02 ])
let () = fill a_ln a_p36.dend (a_p36.dend + 12) Z
let a_k36 = a_p36.dend + 12 + 400
let a_e36 = a_k36 + 30
let () = fill a_ln a_k36 a_e36 Z
let a_p64 = mk a_ln (a_e36 + 150) (dat 0xC3 [ 0x01; 0x02; 0x03; 0x04 ])
let a_e64 = a_p64.e
let a_off = sstart a_p64.t0 (ai a_p64.dpos 12)
let a_on = sstart a_p64.t0 (ai a_p64.dpos 28)
let a_len = a_e64 + 100
let a_tk2 = ticks ~rx:(fun t -> t > a_w1) a_ln 305

let a_x40 =
  let rec go t = if t >= a_len || t >= Array.length a_tk2 then -1000 else if a_tk2.(t) && la a_ln t <> J then t else go (t + 1) in
  go 400

let s_a =
  stim ~len:a_len ~vs:(vs_of a_ln)
    (cfgs 0 256 (rxc ()) @ prog 0 0 264 [ 0x6500 ] @ cfgs 1 266 (rxc ~se0:18 ()) @ [ (274, B.wcfg 1 0x01 2) ]
     @ prog 1 0 275 [ 0x6E00; 0x3005; 0x7020; 0x0506; 0x0500; 0x0500; 0x6500 ]
     @ [ (282, B.wreg 1 2 32) ] @ cfgs 2 284 (rxc ~be:0 ()) @ prog 2 0 292 [ 0x6500 ]
     @ [ (300, B.ctrl 0 1); (302, B.ctrl 1 1); (304, B.ctrl 2 1); (a_w1, B.wcfg 2 0x08 0x02); (a_w1 + 1, B.wcfg 2 0x14 0);
         (a_w2, B.wcfg 2 0x14 63); (a_s71 + 30, B.wcfg 2 0x14 10); (a_off, B.wcfg 0 0x08 0); (a_on, B.wcfg 0 0x08 0x02) ])

(* pk-b (packets): core0 receives with RX_ACCEPT 1 (256-263), firmware 0 DELAY (TR 60, 269), 1-3 INB vp1 (its
   receive vpin: RXBIT 1 of the idle line), 4 PARK (264-268), START 300: ISR_CNT 3 from 365; core1 receives with
   RX_ACCEPT 0 and TX_EN 1 (BE_CTL 0x03; 270-277), the same firmware (278-282, TR 283), START 302; core2 receives with
   RX_ACCEPT 0 and the generic configuration of PKTX-039 (BE_CTL 0x1A, CRC_POLY 0x07, BE_FMT 0x1C2; 284-293), PARK
   (294), START 304. Packets from 400, each 150 cycles after the previous EOP; after each, 8 host pops of core0's RX
   FIFO from e + 20 (none after b12, so b13 meets a full FIFO). core1 RX_ACCEPT 1 at payload bit 4 of b07, 0 at
   e(b07) + 40. *)
let b_ln = Array.make 60000 J
let b_at = ref 400
let b_pops = ref []

let bpk ?sync ?stuffed ?tail ?eop ?(pop = true) bits =
  let p = mk ?sync ?stuffed ?tail ?eop b_ln !b_at bits in
  let e = if p.e > 0 then p.e else p.dend in
  if pop then b_pops := List.init 8 (fun k -> (e + 20 + k, B.pop 0)) @ !b_pops;
  b_at := e + 150;
  p

let b01 = bpk ~tail:(tl 1) (hs 0xD2)
let b02 = bpk (dat 0xC3 [ 0x0F ])
let b03 = bpk (tok 0xE1 0x3A 5)
let b04 = bpk ~tail:(tl 2) (tok 0x69 0x15 1)
let b05 = bpk (sof 0x2A5)
let b06 = bpk ~tail:(tl 3) (tok 0x2D 0x15 0)
let b07 = bpk ~tail:(tl 4) (dat 0x4B [ 0x12; 0x34 ])
let b08 = bpk ~sync:(lostk 1) ~tail:(tl 5) (hs 0x5A)
let b09 = bpk ~sync:(lostk 2) ~tail:(tl 6) (hs 0x1E)
let b10 = bpk ~sync:(lostk 3) ~tail:(tl 7) (hs 0x3C)
let b11 = bpk ~sync:(lostk 4) (hs 0xD2 @ Pusb.byte_bits 0x00)
let bgl = bpk ~sync:[ 0; 0; 1 ] ~eop:[] ~pop:false []
let b12 = bpk ~pop:false (dat 0x87 [ 1; 2; 3; 4; 5; 6; 7; 8 ])
let b13 = bpk (dat 0xC3 [ 0x11; 0x22; 0x33; 0x44; 0x55; 0x66; 0x77; 0x88 ])
let b14 = bpk (dat 0x0F [])
let b15 = bpk (flip_last (dat 0x4B [ 0x55; 0xAA ]))
let b16 = bpk ~stuffed:false (Pusb.byte_bits 0xC3 @ Pusb.bytes_bits [ 0xFF; 0xFF; 0x00 ])
let b17 = bpk (dat 0xC3 [ 1; 2; 3; 4; 5; 6; 7; 8; 9 ])
let b18 = bpk (Pusb.byte_bits 0xC3 @ Pusb.byte_bits 0x5A)
let b19 = bpk (Pusb.byte_bits 0xC3)
let b20 = bpk ~tail:(tl 3) (Pusb.byte_bits 0xC3)
let b21 = bpk (hs 0xDA)
let b22 = bpk [ 1; 1; 0; 0 ]
let b23 = bpk (flip_last (tok 0xE1 0x3A 5))
let b24 = bpk (Pusb.byte_bits 0x69 @ Pusb.byte_bits 0x15)
let b25 = bpk ~tail:[ 1; 1; 1; 1; 1; 1 ] (hs 0xD2)
let b26 = bpk ~eop:[ Z; Z; K; K ] (dat 0xC3 [ 0x21; 0x43 ])
let b27 = bpk (dat 0x3F [ 0x00 ])
let b28 = bpk ~stuffed:false [ 0; 1; 1; 1; 1; 1; 1; 1; 0 ]
let b29 = bpk ~stuffed:false ([ 1; 1; 1; 1; 1; 1; 0; 0; 0 ] @ Pusb.bytes_bits [ 0; 0; 0 ])
let b30 = bpk ~stuffed:false [ 1; 1; 1; 1; 1; 1; 0 ]

(* round 2 (review 3.9): b31 IN + one byte 0x11 (nbytes 1; CRC5 over 0x11 leaves the residual 0x0C, so CRC_BB 1:
   nbytes is the one cause of PKRX-017 part 1); b32 DATA0 [01..08] and b33 DATA0 [21 43] with no pops (5 + 2 = 7 =
   depth - 1 words in core0's RX FIFO), core0's OVERRUN (set at b13) cleared by the host FLAG_CLR (write-register
   index 4, bit 1, isa 1328) at e(b33) + 20, then b34 DATA0 [65 87]: its payload word fills the FIFO and the status
   push meets a full FIFO with OVERRUN 0 (PKRX-034 part 1) *)
let b31 = bpk (Pusb.byte_bits 0x69 @ Pusb.byte_bits 0x11)
let b32 = bpk ~pop:false (dat 0xC3 [ 1; 2; 3; 4; 5; 6; 7; 8 ])
let b33 = bpk ~pop:false (dat 0xC3 [ 0x21; 0x43 ])
let b34 = bpk (dat 0xC3 [ 0x65; 0x87 ])
let b_len = !b_at
let b_tk = ticks b_ln 301
let fwp = [ 0x6520; 0xC520; 0xC520; 0xC520; 0x6500 ]
let b_w7 = sstart b07.t0 (ai b07.dpos 12)

let s_b =
  stim ~len:b_len ~vs:(vs_of b_ln)
    (cfgs 0 256 (rxc ()) @ prog 0 0 264 fwp @ [ (269, B.wreg 0 2 60) ] @ cfgs 1 270 (rxc ~acc:0 ~be:0x03 ())
     @ prog 1 0 278 fwp @ [ (283, B.wreg 1 2 60) ] @ cfgs 2 284 (rxc ~acc:0 ~be:0x1A ())
     @ [ (292, B.wcfg 2 0x09 0x07); (293, B.wcfg 2 0x0D 0x1C2) ] @ prog 2 0 294 [ 0x6500 ]
     @ [ (300, B.ctrl 0 1); (302, B.ctrl 1 1); (304, B.ctrl 2 1); (b_w7, B.wcfg 1 0x0E 1); (b07.e + 40, B.wcfg 1 0x0E 0);
         (b33.e + 20, B.wreg 0 4 2) ]
     @ !b_pops)

(* pk-h (round 2, PKRX-042, isa 6.18.3): the pk-b line on inputs 0, 1 and again on inputs 2, 3; core0 receives with
   RX_ACCEPT 1 on inputs 0, 1 (VPIN_IN 0x0010; 256-263), PARK (264), START 300; core1 with RX_ACCEPT 0 and TX_EN 1 on
   inputs 2, 3 (VPIN_IN 0x0032; 266-273), PARK (274), START 302. Both close b01 in one row with the same verdict and
   PIDREG, on different pads *)
let s_h =
  stim ~len:(b01.e + 50) ~vs:(fun c -> vs_of b_ln c lor (vs_of b_ln c lsl 2))
    (cfgs 0 256 (rxc ()) @ prog 0 0 264 [ 0x6500 ] @ cfgs 1 266 (rxc ~acc:0 ~be:0x03 ~ins:0x0032 ()) @ prog 1 0 274 [ 0x6500 ]
     @ [ (300, B.ctrl 0 1); (302, B.ctrl 1 1) ])

(* pk-c (the isa 4.22 USB token listing): core0 receives with RX_ACCEPT 0 (256-263), the 17 words at 0x00-0x10
   (264-280), JMP 0 at 0x71, 0x72, 0x74, 0x76 (281-284), Y = 5 (285), START 310 (CTL CLR_PKT 312, WAIT PKTEOP from
   313); core1 receives with RX_ACCEPT 1 (286-293), 0 DELAY, 1 PUSH X, 2 PARK (294-296), TR (297) so that the PUSH X
   executes in core1's tick of payload data bit 17 of the DATA0 (an engine insert), START c_s1; core2 in packet mode
   with DIFF 0 (BE_PINS 0x24; 298-305), WRAP 0x0000 (306), 0 CTL CLR_PKT (307: retires in every cycle), START 314.
   Line: SE0 400-459 (a keep-alive, e = 460; for core2 a change of D- in 400), IN addr 9 endp 1 from 600, IN addr 5
   endp 1, SETUP addr 5 endp 0, DATA0 [12 34 56], each 300 cycles after the previous EOP. *)
let c_ln = Array.make 12000 J
let () = fill c_ln 400 460 Z
let c_in1 = mk c_ln 600 (tok 0x69 9 1)
let c_in2 = mk c_ln (c_in1.e + 300) (tok 0x69 5 1)
let c_set = mk c_ln (c_in2.e + 300) (tok 0x2D 5 0)
let c_t4 = c_set.e + 300
let c_d = mk c_ln c_t4 (dat 0xC3 [ 0x12; 0x34; 0x56 ])
let c_len = c_d.e + 100
let c_s1 = c_t4 - 100
let c_x44 = tin (ticks c_ln (c_s1 + 1)) c_t4 (ai c_d.dpos 25)

let usb_tok =
  [ 0xD110; 0x5300; 0x3100; 0xCF05; 0xB869; 0x260C; 0xCE0A; 0xB880; 0x0800; 0x4140; 0x0571; 0x0572; 0xB888; 0x0674; 0xB8CC;
    0x0676; 0x0500 ]

let s_c =
  stim ~len:c_len ~vs:(vs_of c_ln)
    (cfgs 0 256 (rxc ~acc:0 ()) @ prog 0 0 264 usb_tok
     @ [ (281, B.wprog 0 0x71 0x0500); (282, B.wprog 0 0x72 0x0500); (283, B.wprog 0 0x74 0x0500); (284, B.wprog 0 0x76 0x0500);
         (285, B.wreg 0 1 5) ]
     @ cfgs 1 286 (rxc ()) @ prog 1 0 294 [ 0x6520; 0xC6A0; 0x6500 ] @ [ (297, B.wreg 1 2 (c_x44 - (c_s1 + 2))) ]
     @ cfgs 2 298 (rxc ~acc:0 ~pins:0x24 ()) @ [ (306, B.wcfg 2 0x10 0x0000); (307, B.wprog 2 0 0xD110) ]
     @ [ (310, B.ctrl 0 1); (314, B.ctrl 2 1); (c_s1, B.ctrl 1 1) ])

(* pk-j (round 2, X1): the pk-c line up to e(IN addr 9) + 100. core0 receives with RX_ACCEPT 0 (256-263), 0 WAIT
   PKTEOP,TR (0x5320), 1-2 PARK (264-266), TR 0xFFFF (267), START 310: the WAIT is issued in 312 and still waits when
   the keep-alive's EOP cycle 460 sets BARE_EOP (PKRX-010 in 461); core1 receives with RX_ACCEPT 1 (270-277), WRAP
   0x0000 (278), 0 CTL CLR_PKT|CLR_OVERRUN (0xD112, 279: it retires in every running cycle), START 312: the IN close
   e (PKRX-043) and the CLR_PKT in e + 1 that ends the held flags (PKRX-047) *)
let s_j =
  stim ~len:(c_in1.e + 100) ~vs:(vs_of c_ln)
    (cfgs 0 256 (rxc ~acc:0 ()) @ prog 0 0 264 [ 0x5320; 0x6500; 0x6500 ] @ [ (267, B.wreg 0 2 0xFFFF) ] @ cfgs 1 270 (rxc ())
     @ [ (278, B.wcfg 1 0x10 0x0000); (279, B.wprog 1 0 0xD112); (310, B.ctrl 0 1); (312, B.ctrl 1 1) ])

(* pk-d (ticks at the close, writes at the PID, glitches, long packets): core0 receives with RX_ACCEPT 0 (256-263),
   PARK (264), START 300; core1 with RX_ACCEPT 1 (266-273), PARK (274), START 302; core2 with RX_ACCEPT 1 and
   SHIFT_CTL 0x0280 (ISR_DIR 1, ISR_THR 8, AUTOPUSH 0; 276-283), PARK (284), START 304, SHIFT_CTL 0x0800 again at
   e4 + 50. Packets: d1 DATA0 [01] (core1 RX_ACCEPT 0 written one row before its PID completion tick), d2 DATA0 [02]
   (RX_ACCEPT 1 written in the row of its PID completion tick), d3 DATA0 [b] ending at J with t = 0 and d4 DATA0 [5C]
   with 7 dribble bits ending at J, each closed by an SE0 that ends in a tick cycle (>= 30 cycles), d5 DATA0 [00 00]
   with SE0 over cycles x - 5 .. x + 6 around the tick x of its payload bit 4, d6 the same with SE1 over x - 1 .. x
   + 1, d7 DATA0 of 13 bytes, d8 DATA0 of 14 bytes and then 12 raw 1s (a stuff error and a 17th byte). After each of
   d1-d7, 8 host pops of core1 from e + 20 and of core2 from e + 30. *)
let d_ln = Array.make 26000 J
let d_p1 = mk d_ln 400 (dat 0xC3 [ 0x01 ])
let d_p2 = mk d_ln (d_p1.e + 250) (dat 0xC3 [ 0x02 ])

let d3_b =
  let rec go b = if b > 255 then 0 else if last_lv (Pusb.stuff (Pusb.sync @ dat 0xC3 [ b ])) = 0 then b else go (b + 1) in
  go 0x40

let d_p3 = mk ~eop:[] d_ln (d_p2.e + 250) (dat 0xC3 [ d3_b ])
let d_e3 = next_tick (ticks d_ln 301) (d_p3.dend + 30)
let () = fill d_ln d_p3.dend d_e3 Z
let d4_raw = Pusb.stuff (Pusb.sync @ dat 0xC3 [ 0x5C ])
let d4_tail = if last_lv d4_raw = 0 then [ 0; 1; 0; 1; 0; 1; 0 ] else [ 0; 1; 0; 1; 0; 1; 1 ]
let d_p4 = mk ~eop:[] ~tail:d4_tail d_ln (d_e3 + 250) (dat 0xC3 [ 0x5C ])
let d_e4 = next_tick (ticks d_ln 301) (d_p4.dend + 30)
let () = fill d_ln d_p4.dend d_e4 Z
let d_p5 = mk d_ln (d_e4 + 250) (dat 0xC3 [ 0x00; 0x00 ])
let d_x5 = tin (ticks d_ln 301) d_p5.t0 (ai d_p5.dpos 12)
let () = fill d_ln (d_x5 - 5) (d_x5 + 7) Z
let d_p6 = mk d_ln (d_p5.e + 250) (dat 0xC3 [ 0x00; 0x00 ])
let d_x6 = tin (ticks d_ln 301) d_p6.t0 (ai d_p6.dpos 12)
let () = fill d_ln (d_x6 - 1) (d_x6 + 2) O
let d_p7 = mk d_ln (d_p6.e + 250) (dat 0xC3 (List.init 13 (fun k -> k + 1)))
let d_p8 = mk ~tail:(List.init 12 (fun _ -> 1)) d_ln (d_p7.e + 400) (dat 0xC3 (List.init 14 (fun k -> 0x10 + k)))
let d_len = d_p8.e + 100
let d_tk = ticks d_ln 301
let d_x1 = pidc_of d_tk d_p1
let d_x2 = pidc_of d_tk d_p2
let d_pop_at = [ d_p1.e; d_p2.e; d_e3; d_e4; d_p5.e; d_p6.e; d_p7.e ]

(* round 2 (PKRX-035, reading B): core0 runs 0 DELAY, 1 CTL BE_RESET (0xD182), 2 DELAY, 3 CTL BE_RESET, 4 PARK
   (264, 265, 285-287) with TR e3 - 303 (288) and e4 - 1 - e3 (350, read by the second DELAY at its issue e3): the
   first issue is 302 (START 300, refetch 301), a DELAY issued in e retires in e + TR - 1 (isa 7.8.5), so the CTLs
   retire in e3 - 1 and e4 - 1 and their requests (held from c+1, applied at the first tick >= c+1, isa 3379-3385)
   are applied by the ticks of e3 and e4. pk-d0 is pk-d up to e4 + 100 with core0 PARK (round 1): no request at e *)
let d_core0 ~req =
  if req then
    prog 0 0 264 [ 0x6520; 0xD182 ] @ prog 0 2 285 [ 0x6520; 0xD182; 0x6500 ]
    @ [ (288, B.wreg 0 2 (d_e3 - 303)); (350, B.wreg 0 2 (d_e4 - 1 - d_e3)) ]
  else prog 0 0 264 [ 0x6500 ]

let s_d_with ~req ~len =
  stim ~len ~vs:(vs_of d_ln)
    (cfgs 0 256 (rxc ~acc:0 ()) @ d_core0 ~req @ cfgs 1 266 (rxc ()) @ prog 1 0 274 [ 0x6500 ]
     @ cfgs 2 276 (rxc ~sh:0x0280 ()) @ prog 2 0 284 [ 0x6500 ]
     @ [ (300, B.ctrl 0 1); (302, B.ctrl 1 1); (304, B.ctrl 2 1); (d_x1 - 1, B.wcfg 1 0x0E 0); (d_x2, B.wcfg 1 0x0E 1);
         (d_e4 + 50, B.wcfg 2 0x00 0x0800) ]
     @ List.concat_map (fun e -> List.init 8 (fun k -> (e + 20 + k, B.pop 1)) @ List.init 8 (fun k -> (e + 30 + k, B.pop 2))) d_pop_at)

let s_d = s_d_with ~req:true ~len:d_len
let s_d0 = s_d_with ~req:false ~len:(d_e4 + 100)

(* pk-e1, pk-e2, pk-e3 (DIAG, model-only from the error on): core0 receives (256-263), PARK (264), START 300; DATA0
   [12 34] from 400; a host write of BE_PINS in PID (5 cycles into the state of PID bit 3: 0x14, PKT_MODE 0) or in
   PAYLOAD (5 cycles into the state of payload bit 3: 0x14, or 0x24 = DIFF 0) *)
let e_ln = Array.make 2300 J
let e_p = mk e_ln 400 (dat 0xC3 [ 0x12; 0x34 ])
let e_w1 = sstart e_p.t0 (ai e_p.dpos 3) + 5
let e_w2 = sstart e_p.t0 (ai e_p.dpos 11) + 5

let s_e w d =
  stim ~len:(w + 30) ~vs:(vs_of e_ln) (cfgs 0 256 (rxc ()) @ prog 0 0 264 [ 0x6500 ] @ [ (300, B.ctrl 0 1); (w, B.wcfg 0 0x13 d) ])

let s_e1 = s_e e_w1 0x14
let s_e2 = s_e e_w2 0x14
let s_e3 = s_e e_w2 0x24

(* round 2 (X3, review section 2): pk-e4 as pk-e1 with the write in the row of the PID completion tick (RX_PH PID
   in c, PAYLOAD in c+1: not steady); pk-e6 / pk-e7: the line q (as pk-d's d3: DATA0 [b] ending at J with t = 0,
   closed by an SE0 that ends in a tick cycle q3e of core0), core0 receives with RX_ACCEPT 0 and TX_EN 1 (256-263),
   0 DELAY, 1 CTL PKT_TX_START (0xD184), 2 PARK (264-266), TR q3e - 303 (267), START 300: the CTL retires in q3e - 1
   and PKT_TX_START applies at q3e's tick (s0 = q3e: TX_PH(c+1) = SYNC, and the open packet is abandoned without a
   close, RX_PH(c+1) = HUNT, isa 6.13.7); the host writes BE_PINS 0x24 (DIFF 0, pk-e6) or 0x14 (PKT_MODE 0, pk-e7)
   in q3e: a host error by TX_PH, while RX_PH(c+1) = HUNT *)
let e_w4 = pidc_of (ticks e_ln 301) e_p
let s_e4 = s_e e_w4 0x14
let q_ln = Array.make 2000 J
let q3 = mk ~eop:[] q_ln 400 (dat 0xC3 [ d3_b ])
let q3e = next_tick (ticks q_ln 301) (q3.dend + 30)
let () = fill q_ln q3.dend q3e Z

let s_eq d =
  stim ~len:(q3e + 30) ~vs:(vs_of q_ln)
    (cfgs 0 256 (rxc ~acc:0 ~be:0x03 ()) @ prog 0 0 264 [ 0x6520; 0xD184; 0x6500 ]
     @ [ (267, B.wreg 0 2 (q3e - 303)); (300, B.ctrl 0 1); (q3e, B.wcfg 0 0x13 d) ])

let s_e6 = s_eq 0x24
let s_e7 = s_eq 0x14

(* pk-i (round 2, PKRX-064): the e line (DATA0 [12 34]) up to its EOP + 100; core0 receives (256-263), PARK (264),
   START 300; RX_EN 0 written 5 cycles into the state of PID bit 2, 1 again 5 cycles into PID bit 5: RX_EN 0 in
   phase PID, not mid-payload *)
let i_off = sstart e_p.t0 (ai e_p.dpos 2) + 5
let i_on = sstart e_p.t0 (ai e_p.dpos 5) + 5

let s_i =
  stim ~len:(e_p.e + 100) ~vs:(vs_of e_ln)
    (cfgs 0 256 (rxc ()) @ prog 0 0 264 [ 0x6500 ] @ [ (300, B.ctrl 0 1); (i_off, B.wcfg 0 0x08 0); (i_on, B.wcfg 0 0x08 0x02) ])

(* pk-k (round 2, PKRX-063): core0 receives (256-263), PARK (264), START 300; a keep-alive SE0 of 30 cycles whose EOP
   cycle k1 is 5 cycles after a tick of core0 (BARE_EOP set, no tick in k1), then one of 30 ending in a tick cycle k2
   (BARE_EOP already 1) *)
let k_ln = Array.make 1400 J
let k1 = next_tick (ticks k_ln 301) 500 + 5
let () = fill k_ln (k1 - 30) k1 Z
let k2 = next_tick (ticks k_ln 301) (k1 + 300)
let () = fill k_ln (k2 - 30) k2 Z
let s_k = stim ~len:(k2 + 100) ~vs:(vs_of k_ln) (cfgs 0 256 (rxc ()) @ prog 0 0 264 [ 0x6500 ] @ [ (300, B.ctrl 0 1) ])

(* pk-f (PKRX-069): core2 in packet mode with DIFF 0 (256-263), PARK (264), START 300; V = J (D- = 1 on input 1)
   with input 2 = 0 up to 400 and 1 from 401; VPIN_IN 0x0020 (vpin1 = VP_B from input 2) written in 400, held from
   401: VIS[INSEL[VP_B]] changes in 401 (0 in 400 through the new INSEL) *)
let s_f =
  stim ~len:450 ~vs:(fun c -> if c < 2 then 0 else if c > 400 then 6 else 2)
    (cfgs 2 256 (rxc ~pins:0x24 ()) @ prog 2 0 264 [ 0x6500 ] @ [ (300, B.ctrl 2 1); (400, B.wcfg 2 0x11 0x0020) ])

(* pk-u (round 2, PKRX-074 to 077; ruling W6-22 (6)): core0 runs the firmware fw/usb/usb_device.s (the 106 words of
   its assembled listing docs/plans/w3g-runs/run3/usb/fetched/out/count/c/c1_usb_device.lst, whose source lines equal
   the firmware file at w6 HEAD) with its .config records and the host protocol of its header: WPROG 0x00-0x69
   (256-361), VPIN_IN 0x0065 (D+ on input 5, D- on input 6), BE_PINS 0x34, BE_CTL 7, SHIFT_CTL 0x1C00, T_CFG 2,
   NCO_PER 0x2155, NCO_H 0x5FFF, NCO_CTL 0x10, PKT_CFG 22, PKT_CTL 0 (362-373), Y = 5 (374), START 380. The line (J
   between events) is on V bits 5 and 6. Transactions, each 900 cycles after the previous data packet's EOP:
   T1 OUT: EV4 set by the host (390); OUT addr 5 endp 0 from 600, DATA0 [12 34] 67 cycles after its EOP; the device
   pushes the marker, sets RX_ACCEPT, stores the packet and sends ACK; the host pops the 3 words (e + 800..802) and
   clears EV0 and EV4 (e + 803).
   T2 OUT with EV4 clear (EV0 = EV7 = 0): OUT, DATA0 [56 78]: NAK.
   T3 SETUP: the host pushes 3 words into core0's TX FIFO (e + 800..802) and sets EV5 and EV7 (e + 803); SETUP addr 5
   endp 0, DATA0 [80 06 00 01 00 00 08 00]: the device flushes the TX FIFO, clears EV7 and EV5, pushes the marker,
   stores the packet and sends ACK; the host pops the 6 words (e + 800..805) and clears EV0 (e + 806).
   T4 bus reset: the host pushes 3 words (e + 810..812) and sets EV5 (e + 813); SE0 for 300 cycles from e + 900: the
   device sets EV3 during it (TR_RESET 32 x 4 = 128 cycles) and at its end flushes the TX FIFO and clears EV5.
   A handshake reply's release slot is the 20th tick from the anchor d = e + 1 of the data packet's close (x_19 =
   d + ceil((NCO_H + 19 * NCO_PER) / 256) = d + 730, isa 7.3.2 and 6.14.2; the PKT_TX_START of the reply retires
   before x_0 = d + 96, isa 6.12.1). The end of T4: WAIT !SE0 met in the first J cycle r, then 3 x (WAIT TXNE,POLL;
   PULL X; JMP flush) and WAIT TXNE,POLL (empty), JMP rstend, EVTC EV5 in r + 12 *)
let fw_usb =
  [ 0xCD20; 0x9020; 0x6E00; 0x300D; 0x7020; 0x0507; 0x0502; 0xCC08; 0x7000; 0x4140; 0x0500; 0xC620; 0x0509; 0x94B0;
    0xD110; 0x5330; 0x0501; 0x3101; 0xCE0A; 0x0801; 0xCF05; 0xB869; 0x0654; 0xB888; 0x063A; 0xB8CC; 0x2601; 0xCD80;
    0x4140; 0x0520; 0xC620; 0x051C; 0xCD20; 0xC6E0; 0x8001; 0xD00E; 0x94B0; 0xD110; 0x5330; 0x0535; 0x8000; 0xD00E;
    0xCF05; 0xB003; 0xB803; 0x2635; 0xCC01; 0x3101; 0xCF05; 0xB004; 0x2601; 0x98D2; 0x0549; 0x8000; 0xD00E; 0xC6A0;
    0xCC01; 0x0511; 0x1F3E; 0x183E; 0x3C3E; 0x0521; 0x94B0; 0xD110; 0x5330; 0x0501; 0xCF05; 0xB007; 0xB803; 0x2611;
    0x3101; 0x1F52; 0x985A; 0xD184; 0x8008; 0xC400; 0x4000; 0xC04B; 0xD188; 0xD108; 0x4000; 0x0501; 0x981E; 0x0549;
    0x1F52; 0x3D48; 0xC620; 0xCD20; 0xD184; 0xC400; 0x4000; 0xC059; 0xD188; 0xD108; 0x4000; 0x914E; 0x5330; 0x0568;
    0x3168; 0xCF05; 0xB8D2; 0x2668; 0xCC02; 0x0501; 0xCC04; 0x0511 ]

let u_ln = Array.make 14500 J
let u_t1 = mk u_ln 600 (tok 0xE1 5 0)
let u_d1 = mk u_ln (u_t1.e + 67) (dat 0xC3 [ 0x12; 0x34 ])
let u_t2 = mk u_ln (u_d1.e + 900) (tok 0xE1 5 0)
let u_d2 = mk u_ln (u_t2.e + 67) (dat 0xC3 [ 0x56; 0x78 ])
let u_t3 = mk u_ln (u_d2.e + 900) (tok 0x2D 5 0)
let u_d3 = mk u_ln (u_t3.e + 67) (dat 0xC3 [ 0x80; 0x06; 0x00; 0x01; 0x00; 0x00; 0x08; 0x00 ])
let u_s4 = u_d3.e + 900
let u_r4 = u_s4 + 300
let () = fill u_ln u_s4 u_r4 Z
let u_cfg =
  [ (0x11, 0x0065); (0x13, 0x0034); (0x08, 0x0007); (0x00, 0x1C00); (0x01, 0x0002); (0x02, 0x2155); (0x03, 0x0000);
    (0x04, 0x5FFF); (0x05, 0x0000); (0x06, 0x0010); (0x14, 22); (0x0E, 0x0000) ]

let s_u =
  stim ~len:(u_r4 + 200) ~vs:(fun c -> vs_of u_ln c lsl 5)
    (prog 0 0 256 fw_usb @ cfgs 0 362 u_cfg
     @ [ (374, B.wreg 0 1 5); (380, B.ctrl 0 1); (390, B.wevt ~set:0x10 ~clr:0) ]
     @ List.init 3 (fun k -> (u_d1.e + 800 + k, B.pop 0)) @ [ (u_d1.e + 803, B.wevt ~set:0 ~clr:0x11) ]
     @ List.init 3 (fun k -> (u_d2.e + 800 + k, B.push 0 (0x0018 + k))) @ [ (u_d2.e + 803, B.wevt ~set:0xA0 ~clr:0) ]
     @ List.init 6 (fun k -> (u_d3.e + 800 + k, B.pop 0)) @ [ (u_d3.e + 806, B.wevt ~set:0 ~clr:0x01) ]
     @ List.init 3 (fun k -> (u_d3.e + 810 + k, B.push 0 (0x0018 + k))) @ [ (u_d3.e + 813, B.wevt ~set:0x20 ~clr:0) ])

let stims =
  [ ("pk-a", s_a); ("pk-b", s_b); ("pk-c", s_c); ("pk-d", s_d); ("pk-e1", s_e1); ("pk-e2", s_e2); ("pk-e3", s_e3);
    ("pk-f", s_f); ("pk-d0", s_d0); ("pk-e4", s_e4); ("pk-e6", s_e6); ("pk-e7", s_e7); ("pk-h", s_h); ("pk-i", s_i);
    ("pk-j", s_j); ("pk-k", s_k); ("pk-u", s_u) ]

(* expectations (README P.5): rows from the stimulus and the spec; e = an EOP cycle of the line, det / pidc / stuff
   slot = the tick of that state *)
let expects : P.expect list =
  let a = ex "pk-a" and b = ex "pk-b" and c = ex "pk-c" and d = ex "pk-d" in
  let bd = det_of b_tk and bp = pidc_of b_tk in
  [ a "PKRX-001" "-" (f a_qi);
    a "PKRX-002" "-" (f (a_pe 12));
    a "PKRX-003" "-" (f (a_pe 21));
    a "PKRX-004" "-" (f (a_pe 22));
    a "PKRX-005" "-" (f (a_pe 32));
    a "PKRX-006" "10" (f (a_pe 10));
    a "PKRX-006" "17" (f (a_pe 17));
    a "PKRX-006" "18" (f (a_pe 18));
    a "PKRX-006" "25" (f (a_pe 25));
    a "PKRX-007" "-" (f a_e63);
    a "PKRX-008" "-" (f (a_qi + 26));
    a "PKRX-009" "-" (f (a_pe 1));
    a "PKRX-036" "-" (f a_e36);
    a "PKRX-037" "-" (f a_e37);
    a "PKRX-038" "-" (f a_e38);
    a "PKRX-040" "-" (f a_x40);
    a "PKRX-063" "-" (f a_x63);
    a "PKRX-064" "-" (f a_e64);
    a "PKRX-068" "-" (f 400);
    a "PKRX-071" "-" (f (a_s71 + 31));
    a "PKRX-010" "-" P.Never;
    b "PKRX-011" "full" (f (bd b01));
    b "PKRX-011" "lost1" (f (bd b08));
    b "PKRX-011" "lost2" (f (bd b09));
    b "PKRX-011" "lost3" (f (bd b10));
    b "PKRX-011" "lost4" (f (bd b11));
    b "PKRX-011" "two-zeros" (f (tin b_tk bgl.t0 2));
    b "PKRX-012" "-" (f (bd b02)); (* round 2: was bd b01 (review X4 note; a flag 1 before) *)
    b "PKRX-013" "ACK" (f (bp b01));
    b "PKRX-013" "DATA0" (f (bp b02));
    b "PKRX-013" "OUT" (f (bp b03));
    b "PKRX-013" "IN" (f (bp b04));
    b "PKRX-013" "SOF" (f (bp b05));
    b "PKRX-013" "SETUP" (f (bp b06));
    b "PKRX-013" "DATA1" (f (bp b07));
    b "PKRX-013" "NAK" (f (bp b08));
    b "PKRX-013" "STALL" (f (bp b09));
    b "PKRX-013" "PRE" (f (bp b10));
    b "PKRX-014" "-" (f b21.e);
    b "PKRX-015" "-" (f b22.e);
    b "PKRX-016" "-" (f b03.e);
    b "PKRX-017" "-" (f b31.e); (* round 2: was b24.e (review X2, 3.9) *)
    b "PKRX-018" "-" (f b07.e);
    b "PKRX-019" "-" (f b02.e);
    b "PKRX-020" "-" (f b07.e);
    b "PKRX-021" "-" (f b17.e);
    b "PKRX-022" "-" (f b02.e);
    b "PKRX-023" "-" (f b01.e);
    b "PKRX-024" "-" (f b04.e);
    b "PKRX-025" "-" (f b06.e);
    b "PKRX-026" "-" (f b07.e);
    b "PKRX-027" "-" (f b08.e);
    b "PKRX-028" "-" (f b09.e);
    b "PKRX-029" "-" (f b10.e);
    b "PKRX-030" "-" (f b07.e);
    b "PKRX-031" "-" (f b16.e);
    b "PKRX-032" "-" (f b25.e);
    b "PKRX-033" "valid-odd" (f b02.e);
    b "PKRX-033" "valid-even" (f b07.e);
    b "PKRX-033" "invalid" (f b15.e);
    b "PKRX-033" "stuff-error" (f b16.e);
    b "PKRX-033" "DATA0" (f b02.e);
    b "PKRX-033" "DATA1" (f b07.e);
    b "PKRX-033" "DATA2" (f b12.e);
    b "PKRX-033" "MDATA" (f b14.e);
    b "PKRX-033" "n0-n8" (f b14.e);
    b "PKRX-034" "-" (f b34.e); (* round 2: was b13.e (review X4, 3.9) *)
    b "PKRX-042" "-" (f b01.e);
    b "PKRX-047" "-" (f (bd b02));
    b "PKRX-048" "-" (f b19.e);
    b "PKRX-049" "-" (f b18.e);
    b "PKRX-050" "-" (f b20.e);
    b "PKRX-051" "-" (f b11.e);
    b "PKRX-052" "-" (f (stf_of b_tk b27));
    b "PKRX-053" "-" (f (stf_of b_tk b02));
    b "PKRX-054" "-" (f b28.e);
    b "PKRX-055" "-" (f b29.e);
    b "PKRX-056" "-" (f b01.e);
    b "PKRX-057" "-" (f b02.e);
    b "PKRX-058" "token" (f (bp b03));
    b "PKRX-058" "data" (f (bp b02));
    b "PKRX-062" "-" (f b26.e);
    b "PKRX-070" "-" (f b02.e); (* round 2: was b01.e (review 3.9, reading B) *)
    b "PKRX-082" "-" (f b30.e);
    b "PKRX-065" "PID" P.Never;
    c "PKRX-010" "-" (f 461);
    c "PKRX-041" "-" (f c_in1.e);
    c "PKRX-043" "-" (f c_in1.e);
    c "PKRX-044" "-" (f c_x44);
    c "PKRX-045" "-" (f (c_in1.e + 8));
    c "PKRX-046" "-" (f (c_set.e + 9));
    c "PKRX-069" "-" (f 400);
    d "PKRX-035" "-" (f d_e4);
    d "PKRX-059" "-" (f d_e4);
    d "PKRX-060" "-" (f (d_x5 + 7));
    d "PKRX-061" "-" (f d_x6);
    d "PKRX-072" "-" (f d_x1);
    d "PKRX-073" "-" (f d_x2);
    d "PKRX-078" "-" (f d_p7.e);
    d "PKRX-079" "-" (f (tin d_tk d_p8.t0 (ai d_p8.dpos 143)));
    ex "pk-e1" "PKRX-065" "PID" (f e_w1);
    ex "pk-e1" "PKRX-065" "PAYLOAD" P.Never;
    ex "pk-e1" "PKRX-080" "-" P.Never;
    ex "pk-e2" "PKRX-065" "PAYLOAD" (f e_w2);
    ex "pk-e2" "PKRX-065" "PID" P.Never;
    ex "pk-e2" "PKRX-080" "-" P.Never;
    ex "pk-e3" "PKRX-080" "-" (f e_w2);
    ex "pk-e3" "PKRX-065" "PID" P.Never;
    ex "pk-e3" "PKRX-065" "PAYLOAD" P.Never;
    ex "pk-f" "PKRX-069" "-" (f 401) ]
  (* round 2 (2026-12-01; review docs/plans/w6-d1-review/review.md, ruling W6-22), written before the predicates were
     changed (red on the round-1 predicates, preds_r1: docs/plans/w6-d1/red/r6.txt) *)
  @ (let d = ex "pk-d" and u = ex "pk-u" in
     [ d "PKRX-036" "-" P.Never;
       ex "pk-d0" "PKRX-035" "-" P.Never;
       ex "pk-h" "PKRX-042" "-" P.Never;
       ex "pk-i" "PKRX-064" "-" P.Never;
       ex "pk-j" "PKRX-010" "-" (f 461);
       ex "pk-j" "PKRX-043" "-" (f c_in1.e);
       ex "pk-j" "PKRX-047" "-" (f (c_in1.e + 1));
       ex "pk-k" "PKRX-063" "-" P.Never;
       ex "pk-e4" "PKRX-065" "PID" P.Never;
       ex "pk-e4" "PKRX-065" "PAYLOAD" P.Never;
       ex "pk-e6" "PKRX-080" "-" P.Never;
       ex "pk-e7" "PKRX-065" "PAYLOAD" P.Never;
       ex "pk-e7" "PKRX-065" "PID" P.Never;
       u "PKRX-074" "-" (f (u_d1.e + 731));
       u "PKRX-075" "-" (f (u_d3.e + 731));
       u "PKRX-076" "-" (f (u_d2.e + 731));
       u "PKRX-077" "-" (f (u_r4 + 12)) ])

(* ---- plants (README P.6): plausible misreadings ---- *)
let pl012 = ev (fun _ v i -> hit (det v i && List.for_all (fun (n, x) -> is_b v i n x) det_clear))

let pl011 =
  evt (fun t v i ->
      if hslot v i && is_a v i "RXBIT" 1 && is_a v i "RX_PH" 1 && is_b v i "SYNC_Z" 3 then [ "lost4" ] else p011_lab t v i)

let pl069_pair v i = jkst v i && match cb v i "LAST_JK" with Some l -> l <> lnst v i - 1 | None -> false

let pl069_insel () =
  let prev = Array.make 3 None in
  fun (v : P.view) ->
    if v.P.rst then begin
      Array.fill prev 0 3 None; []
    end
    else begin
      let r =
        List.map
          (fun i ->
             pktm v i && (not (difm v i)) && rxen v i && running v i && unmasked v i && (not (restart v i)) && (not (anchor v i))
             && (match prev.(i), vp_b v i, vis_prev v with
                 | Some ins, Some b, Some x -> (
                     match vin v i b with Some s -> (x lsr ((ins lsr (4 * b)) land 15)) land 1 <> s | None -> false)
                 | _ -> false)
             && (match rph_val v i with Some r -> ca v i "ACC" = Some r | None -> false)
             && not (tick v i))
          cores
      in
      List.iter (fun i -> prev.(i) <- cfg v i 0x11) cores;
      hit (List.exists (fun b -> b) r)
    end

let pl072 () (v : P.view) =
  hit
    (List.exists
       (fun i ->
          pidc v i && ga v i "PIDREG" land 3 = 3
          && match acc_write v i with Some x -> x <> b2i (cfg_bit v i 0x0E 0) && ga v i "ACC_L" = x | None -> false)
       cores)

let plants : P.plant list =
  [ { P.plant = "pkrx004-width23"; target = "PKRX-004"; wrong = p_w ~w:23 ~m:22 ~q:1 };
    { P.plant = "pkrx012-before"; target = "PKRX-012"; wrong = pl012 };
    { P.plant = "pkrx013-shift-left"; target = "PKRX-013"; wrong = p013_with (fun b r -> ((b lsl 1) land 0xFF) lor r) };
    { P.plant = "pkrx033-n-is-nbytes"; target = "PKRX-033"; wrong = p033_mk (status_exp_n (fun nb -> nb)) };
    { P.plant = "pkrx035-tick-delivered"; target = "PKRX-035"; wrong = p035_with ~deliv:true ~req:true };
    { P.plant = "pkrx069-pair-trigger"; target = "PKRX-069"; wrong = p069_with pl069_pair };
    { P.plant = "pkrx069-insel-prev"; target = "PKRX-069"; wrong = pl069_insel };
    { P.plant = "pkrx071-same-cycle"; target = "PKRX-071"; wrong = p071_with ~same:true };
    { P.plant = "pkrx072-write-at-tick"; target = "PKRX-072"; wrong = pl072 };
    { P.plant = "pkrx046-count-from-close"; target = "PKRX-046"; wrong = p046_with ~from_close:true };
    { P.plant = "pkrx011-sync-z-label"; target = "PKRX-011"; wrong = pl011 };
    (* round 2: each restores one round-1 reading (the readings the review found wrong), or drops the last stage of a
       firmware transaction *)
    { P.plant = "pkrx010-word-5300"; target = "PKRX-010"; wrong = p010_with (fun w -> w = 0x5300) };
    { P.plant = "pkrx012-flags-unseen"; target = "PKRX-012"; wrong = p012_with ~flag:false };
    { P.plant = "pkrx017-cause-mixed"; target = "PKRX-017"; wrong = p017_with ~iso:false };
    { P.plant = "pkrx034-overrun-held"; target = "PKRX-034"; wrong = p034_with ~ov0:false };
    { P.plant = "pkrx035-no-request"; target = "PKRX-035"; wrong = p035_with ~deliv:false ~req:false };
    { P.plant = "pkrx036-glitch-counted"; target = "PKRX-036"; wrong = p036_with ~glitch:true };
    { P.plant = "pkrx042-pads-unchecked"; target = "PKRX-042"; wrong = p042_with ~same:false };
    { P.plant = "pkrx043-word-d110"; target = "PKRX-043"; wrong = p043_with (fun w -> w = 0xD110) };
    { P.plant = "pkrx047-word-d110"; target = "PKRX-047"; wrong = p047_with (fun w -> w = 0xD110) };
    { P.plant = "pkrx063-bare-set"; target = "PKRX-063"; wrong = p063_with ~bare0:false };
    { P.plant = "pkrx064-pid-counted"; target = "PKRX-064"; wrong = p064_with ~pid:true };
    { P.plant = "pkrx065-held-phase"; target = "PKRX-065"; wrong = p065_with ~st:false };
    { P.plant = "pkrx070-any-class"; target = "PKRX-070"; wrong = p070_with ~crc:false };
    { P.plant = "pkrx080-held-phase"; target = "PKRX-080"; wrong = p080_with ~st:false };
    { P.plant = "pkrx074-ack-unchecked"; target = "PKRX-074"; wrong = p074_with ~early:true };
    { P.plant = "pkrx075-ack-unchecked"; target = "PKRX-075"; wrong = p075_with ~early:true };
    { P.plant = "pkrx076-nak-unchecked"; target = "PKRX-076"; wrong = p076_with ~early:true };
    { P.plant = "pkrx077-clear-unchecked"; target = "PKRX-077"; wrong = p077_with ~early:true } ]

(* the stated plant predictions (plan 定19), rows as above *)
let predict =
  [ pr "pkrx004-width23" "pk-a" "PKRX-004" "-" (Some (row (a_pe 22))) None;
    pr "pkrx012-before" "pk-b" "PKRX-012" "-" (Some (row (det_of b_tk b02))) None; (* round 2: was b01 *)
    pr "pkrx013-shift-left" "pk-b" "PKRX-013" "ACK" (Some (row (pidc_of b_tk b01))) None;
    pr "pkrx033-n-is-nbytes" "pk-b" "PKRX-033" "valid-odd" (Some (row b02.e)) None;
    pr "pkrx035-tick-delivered" "pk-d" "PKRX-035" "-" (Some (row d_e4)) None;
    pr "pkrx069-pair-trigger" "pk-c" "PKRX-069" "-" (Some (row 400)) (Some (row c_in1.t0));
    pr "pkrx069-insel-prev" "pk-f" "PKRX-069" "-" (Some (row 401)) None;
    pr "pkrx071-same-cycle" "pk-a" "PKRX-071" "-" (Some (row (a_s71 + 31))) None;
    pr "pkrx072-write-at-tick" "pk-d" "PKRX-072" "-" (Some (row d_x1)) None;
    pr "pkrx046-count-from-close" "pk-c" "PKRX-046" "-" (Some (row (c_set.e + 9))) None;
    pr "pkrx011-sync-z-label" "pk-b" "PKRX-011" "lost4" (Some (row (det_of b_tk b11))) (Some (row (det_of b_tk b01)));
    (* round 2 (rows as in the expectations; the plant gives the round-1 first row) *)
    pr "pkrx010-word-5300" "pk-j" "PKRX-010" "-" (Some (row 461)) None;
    pr "pkrx012-flags-unseen" "pk-b" "PKRX-012" "-" (Some (row (det_of b_tk b02))) (Some (row (det_of b_tk b01)));
    pr "pkrx017-cause-mixed" "pk-b" "PKRX-017" "-" (Some (row b31.e)) (Some (row b24.e));
    pr "pkrx034-overrun-held" "pk-b" "PKRX-034" "-" (Some (row b34.e)) (Some (row b13.e));
    pr "pkrx035-no-request" "pk-d0" "PKRX-035" "-" None (Some (row d_e4));
    pr "pkrx036-glitch-counted" "pk-d" "PKRX-036" "-" None (Some (row d_p5.e));
    pr "pkrx042-pads-unchecked" "pk-h" "PKRX-042" "-" None (Some (row b01.e));
    pr "pkrx043-word-d110" "pk-j" "PKRX-043" "-" (Some (row c_in1.e)) None;
    pr "pkrx047-word-d110" "pk-j" "PKRX-047" "-" (Some (row (c_in1.e + 1))) None;
    pr "pkrx063-bare-set" "pk-k" "PKRX-063" "-" None (Some (row k2));
    pr "pkrx064-pid-counted" "pk-i" "PKRX-064" "-" None (Some (row e_p.e));
    pr "pkrx065-held-phase" "pk-e4" "PKRX-065" "PID" None (Some (row e_w4));
    pr "pkrx065-held-phase" "pk-e7" "PKRX-065" "PAYLOAD" None (Some (row q3e));
    pr "pkrx070-any-class" "pk-b" "PKRX-070" "-" (Some (row b02.e)) (Some (row b01.e));
    pr "pkrx080-held-phase" "pk-e6" "PKRX-080" "-" None (Some (row q3e));
    pr "pkrx074-ack-unchecked" "pk-u" "PKRX-074" "-" (Some (row (u_d1.e + 731))) (Some (row u_d1.e));
    pr "pkrx075-ack-unchecked" "pk-u" "PKRX-075" "-" (Some (row (u_d3.e + 731))) (Some (row u_d3.e));
    pr "pkrx076-nak-unchecked" "pk-u" "PKRX-076" "-" (Some (row (u_d2.e + 731))) (Some (row u_d2.e));
    pr "pkrx077-clear-unchecked" "pk-u" "PKRX-077" "-" (Some (row (u_r4 + 12))) (Some (row u_r4)) ]

(* the real predicates; the red step (runs r3, r4) registered Pv2.stub preds_real; the round-2 red step (run r6)
   registered preds_r1 (round-1 readings; runs r6, r6b: red/r6b.txt) *)
let preds = preds_real
let batch : P.batch = { P.batch = "b18-pkrx"; preds; stims; expects; plants }
