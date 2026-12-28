(* Batch b24-s11: the A3 receipt section 2 bins that had no predicate (W7-S11, role 乙, 2026-12-16; contract
   tools/coverage/pred/README.md P.3-P.6; dispatch docs/plans/w7-s11/DISPATCH.md). isa lines are docs/specs/isa.md at
   w7 HEAD 268a3a51 (isa.md last changed in 80bdd340). Written from the isa text and the bin rows, without the model's
   code; helpers of b18_pkrx.ml (R) and b19_shd.ml (S) are reused.
   - PKRX-039, PKRX-066, PKRX-067 (isa 6.10.1-6.10.2 L5150-L5180, 6.11 L5196-L5300): packets received at +-1.5 % of the
     NCO rate and with pair skew. One per-core tracker follows a packet from its first SYNC K (a J -> K arrival in
     HUNT) to its close and measures, from the view only: the peer's bit period (the cycles between the first and
     the last J/K arrival over the ticks between them), the transient (SE0 or SE1) length of every J <-> K transition
     and which pin moved first, whether every arrival re-phased (ACC after = min(p/2 + 256 CLKREC_ADV, p - 256), no
     tick) and every transient row was an ordinary NCO step, and whether the close's J came with D- alone.
     Readings (docs/plans/w7-s11/README.md): "+-1.5 %" = both signs, each a packet whose measured rate deviation is
     within 0.25 % of +1.5 % or of -1.5 % (each label of 066/067 needs both signs, PKRX-039 both signs with
     CLKREC_EN 0 and with CLKREC_EN 1: "whatever CLKREC_EN"); 50 MHz = NCO_PER 0x2155, 40 MHz = NCO_PER 0x1AAB
     (isa 5916-5917 table); skew 0 with a pin order is not observable in V (both pins change in one cycle): the four
     skew-0 labels of each bin are left unhit (s0_both = false) until main rules between reading A (a skew-0 packet
     is both orders) and reading B (the order needs a sub-cycle skew no V stimulus has).
   - SHD-028 (isa 8.4.2 L7128-L7162, 6.12.2 L5327-L5356, 6.12.4 L5376-L5391): REL from a push-pull SETD OE 1 -> 0, REL
     from the engine's OE release, LEVEL from a SETX of a released pin; one stimulus (review
     docs/plans/w6-d2-review/review-r2.md section 5).
   - SHIFT-018 (isa 2.4 L779-L796, 8.10.3 L7643-L7650): a LEARN insert of a direct vpin in the cycle of a packet-mode
     engine insert, clear or push: the engine action is applied, the learned bit dropped, OVERRUN 0 -> 1.
   - SHD-029 (isa 8.4.2, 8.5.1-8.5.3, 6.12.2): the bit-engine pin events (t = tick) of the SYNC, DATA, stuff, PCRC, EOP
     and RELEASE slots predicted and accepted in a self-fed run: the DRIVE trace of a packet transmit (a model-only
     run of the same stimulus in DRIVE) replayed as V into core0 SHADOW.
   - INIT-026 (isa 8.11.3, 8.5.2, 8.9.2): core0 SHADOW with INIT shadowing an I2C master (the shadow firmware
     docs/plans/w7-s11/init26/i2c_master_shadow.s) while the line runs SCL at half the nominal frequency: the latched
     LATE on SCL within the first byte, and LATCH.CYCLE - 3 - L is the cycle of an SCL pull.
   Red first (README P.6): with [real] false every predicate of this batch is a stub (docs/plans/w7-s11/red/r1.txt
   lists the WRONG lines of that run; red/r2.txt adds INIT-026). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
module R = B18_pkrx
module S = B19_shd
open Pv
open Pv2

let real = true (* S11-SWITCH: green (the red step, README P.6: false in runs r1 and r2, docs/plans/w7-s11/red/r1.txt, r2.txt) *)

(* ------------------------------------------------------------------ the line model of this batch *)
(* Two pin arrays D+ (VP_A = vpin0 = input 0) and D- (VP_B = vpin1 = input 1); the pair state (isa 6.10.1) is
   (D+ << 1) | D-: 1 J, 2 K, 0 SE0, 3 SE1 (R.lnst). A state list placed at t0 with bit period q (cycles, float) and
   pin offsets (offp, offm) gives pin x in cycle t the level of state floor((t - t0 - off_x) / q): the later pin
   moves off cycles after the earlier one (the pair skew of isa 6.10.2). The NCO of a receiving core is isa 2.6 with
   the pair re-phase of 6.11 (a J or K state other than the last J/K state: ACC(d+1) <- min(p/2 + 256 ADV, p - 256),
   no tick in d; SE0 and SE1 rows are ordinary steps), from the core's refetch cycle with ACC 0 and LAST_JK J, as
   b18_pkrx.ml's line model (validated there on the model's rows). *)
type line = { dp : int array; dm : int array }

let line n = { dp = Array.make n 0; dm = Array.make n 1 }
let pst (ln : line) t = if t >= 0 && t < Array.length ln.dp then (ln.dp.(t) lsl 1) lor ln.dm.(t) else 1
let vbit (ln : line) t = if t < 2 || t >= Array.length ln.dp then (if t < 2 then 0 else 2) else ln.dp.(t) lor (ln.dm.(t) lsl 1)

type pk = { d0 : int; dst : int array; eop0 : int; e : int }

(* place a packet (SYNC + bits, stuffed, NRZI from J, then EOP SE0 SE0 J) and find its first K arrival d0, the first
   SE0 cycle of its EOP and its EOP J arrival e *)
let place (ln : line) ~t0 ~q ~offp ~offm bits =
  let raw = Pusb.stuff (Pusb.sync @ bits) in
  let dst = List.map (fun l -> if l = 0 then 1 else 2) (Pusb.nrzi raw) in
  let sts = Array.of_list (dst @ [ 0; 0; 1 ]) in
  let n = Array.length sts and nd = List.length dst in
  let idx off t = int_of_float (floor (float_of_int (t - t0 - off) /. q)) in
  let last = min (t0 + max offp offm + int_of_float (ceil (float_of_int (n + 1) *. q)) + 2) (Array.length ln.dp - 1) in
  for t = t0 to last do
    let kp = idx offp t and km = idx offm t in
    if kp >= 0 && kp < n then ln.dp.(t) <- sts.(kp) lsr 1;
    if km >= 0 && km < n then ln.dm.(t) <- sts.(km) land 1
  done;
  let find a f = let t = ref a in while !t <= last && not (f !t) do incr t done; !t in
  let d0 = find t0 (fun t -> pst ln t = 2) in
  let tdata = t0 + int_of_float (floor (float_of_int nd *. q)) - 1 in
  let nse0 = max 2 (int_of_float (1.5 *. q) - 12) in
  let eop0 = find tdata (fun t -> List.for_all (fun k -> pst ln (t + k) = 0) (List.init nse0 (fun k -> k))) in
  let e = find eop0 (fun t -> pst ln t = 1) in
  { d0; dst = Array.of_list dst; eop0; e }

(* the ticks and re-phase rows of a receiving core (p NCO_PER, adv CLKREC_ADV) from its refetch cycle r *)
let sim (ln : line) ~p ~adv ~r =
  let n = Array.length ln.dp in
  let tk = Array.make n false in
  let rph = min ((p / 2) + (256 * adv)) (p - 256) in
  let acc = ref 0 and last = ref 1 in
  for t = max r 0 to n - 1 do
    let s = pst ln t in
    let jk = s = 1 || s = 2 in
    if jk && s <> !last then acc := rph
    else begin
      let sm = !acc + 256 in
      if sm >= p then (tk.(t) <- true; acc := sm - p) else acc := sm
    end;
    if jk then last := s
  done;
  tk

(* the stimulus check (raises): from d0 to the EOP the core's ticks sample exactly the packet's J/K states in order,
   no tick falls in a transient, and the EOP SE0 is at least SE0_MIN cycles (so the expectations below rest on a
   packet the receiver decodes as sent) *)
let check_pk name (ln : line) tk ~se0 (k : pk) =
  let smp = ref [] and bad = ref [] in
  for t = k.d0 + 1 to k.eop0 - 1 do
    if tk.(t) then (let s = pst ln t in if s = 1 || s = 2 then smp := s :: !smp else bad := t :: !bad)
  done;
  if !bad <> [] then invalid_arg (sp "b24 %s: a tick in a transient at %d" name (List.hd !bad));
  if List.rev !smp <> Array.to_list k.dst then
    invalid_arg (sp "b24 %s: the ticks after %d sample %d states, the packet has %d (or a state differs)" name k.d0 (List.length !smp) (Array.length k.dst));
  if k.e - k.eop0 < se0 then invalid_arg (sp "b24 %s: EOP SE0 %d < SE0_MIN %d" name (k.e - k.eop0) se0)

(* ------------------------------------------------------------------ the receive tracker (PKRX-039, 066, 067) *)
type rt = {
  mutable on : bool;
  mutable td0 : int;
  mutable trp0 : bool;  (* the first SYNC K re-phased *)
  mutable en0 : int;  (* CLKREC_EN at d0 *)
  mutable adv0 : int;  (* CLKREC_ADV at d0 *)
  mutable dlast : int;
  mutable nlast : int;  (* ticks in (d0, dlast), arrival rows excluded *)
  mutable nt : int;
  mutable tr : (int * bool option) list;  (* per J <-> K transition: transient length, D+ moved first (None: length 0) *)
  mutable mixed : bool;  (* a transient with both SE0 and SE1 rows *)
  mutable okrp : bool;
  mutable okn : bool;
  mutable runn : bool;
  mutable ljk : int;
  mutable ljk_row : int;
  mutable runk : int;
  mutable steady : bool;  (* CLKREC_EN and CLKREC_ADV unchanged since d0 *)
}

let rt0 () =
  { on = false; td0 = 0; trp0 = false; en0 = 0; adv0 = 0; dlast = 0; nlast = 0; nt = 0; tr = []; mixed = false; okrp = true;
    okn = true; runn = true; ljk = 1; ljk_row = -1; runk = -1; steady = true }

type res = { rate : int; skew : int option; dpf : bool option; en : int; adv : int; rp0 : bool; p : int }

let nctl v i = match R.cfg v i 0x06 with Some x -> x | None -> -1
let rephased v i = R.ca v i "ACC" = R.rph_val v i && R.ca v i "ACC" <> None && not (tick v i)

(* dpf of a transition from state a to state b through a transient of kind k (0 SE0, 3 SE1): J -> K moves D+ up and
   D- down, so SE1 means D+ moved first; K -> J moves D+ down and D- up, so SE0 means D+ moved first *)
let dpf_of ~by_kind a k = if by_kind then k = 3 else if a = 1 then k = 3 else k = 0

let rate_of ~p ~n ~d =
  if n <= 0 || d <= 0 then 0
  else
    let r = (float_of_int p *. float_of_int n /. (256. *. float_of_int d)) -. 1. in
    if r >= 0.0125 && r <= 0.0175 then 1 else if r >= -0.0175 && r <= -0.0125 then -1 else 0

(* one row of the tracker of core i; returns the result of a packet that closes valid in this row. [by_kind]: the
   plant pkrx066-order-by-kind; [within]: the plant pkrx039-within (any |r| <= 1.75 % gives both signs, as rate 2) *)
let rstep ?(by_kind = false) ?(within = false) (t : rt) (v : P.view) i =
  if v.P.rst then (t.on <- false; t.ljk <- 1; t.ljk_row <- -1; t.runk <- -1; None)
  else if not (R.running v i) then None
  else begin
    let row = v.P.row and s = R.lnst v i in
    let jk = s = 1 || s = 2 in
    let mon = R.mon_on v i && R.difm v i in
    let closing = R.closing v i in
    let arrival = jk && s <> t.ljk in
    let out = ref None in
    if t.on && not mon then t.on <- false;
    if t.on && ((nctl v i land 1) <> t.en0 || ((nctl v i lsr 4) land 15) <> t.adv0) then t.steady <- false;
    if t.on && row > t.td0 && tick v i && not arrival then t.nt <- t.nt + 1;
    if (not jk) && s >= 0 then begin
      if row = t.ljk_row + 1 then (t.runk <- s; t.runn <- true) else if t.runk <> s then t.runk <- -2;
      if t.on && not (R.nco_normal v i) then t.runn <- false
    end;
    if closing then begin
      if t.on && R.close_ok v i && R.verdict v i && R.ca v i "CRC_OK" = Some 1 then begin
        let eop_ok =
          match vp_a v i, vp_b v i with
          | Some a, Some b -> vin_prev v i b = Some 0 && vin v i b = Some 1 && vin_prev v i a = Some 0 && vin v i a = Some 0
          | _ -> false
        in
        let p = match nco_p v i with Some p -> p | None -> -1 in
        let rate =
          if within then (let r = (float_of_int p *. float_of_int t.nlast /. (256. *. float_of_int (max 1 (t.dlast - t.td0)))) -. 1. in if Float.abs r <= 0.0175 && t.nlast > 0 then 2 else 0)
          else rate_of ~p ~n:t.nlast ~d:(t.dlast - t.td0)
        in
        let lens = List.map fst t.tr in
        let skew = match lens with x :: r when List.for_all (( = ) x) r && not t.mixed -> Some x | _ -> None in
        let ds = List.filter_map snd t.tr in
        let dpf = match ds with x :: r when List.for_all (( = ) x) r && List.length ds = List.length t.tr -> Some x | _ -> None in
        if eop_ok && t.okrp && t.okn && t.steady then out := Some { rate; skew; dpf; en = t.en0; adv = t.adv0; rp0 = t.trp0; p }
      end;
      t.on <- false
    end
    else if arrival then begin
      let len = row - t.ljk_row - 1 in
      let dir = if len > 0 && (t.runk = 0 || t.runk = 3) then Some (dpf_of ~by_kind t.ljk t.runk) else None in
      if (not t.on) && mon && R.ph v i = 0 && t.ljk = 1 && s = 2 && t.ljk_row >= 0 then begin
        t.on <- true; t.td0 <- row; t.trp0 <- rephased v i; t.en0 <- nctl v i land 1; t.adv0 <- (nctl v i lsr 4) land 15;
        t.dlast <- row; t.nlast <- 0; t.nt <- 0; t.tr <- [ (len, dir) ]; t.mixed <- (len > 0 && t.runk < 0); t.okrp <- t.trp0;
        t.okn <- t.runn || len = 0; t.steady <- true
      end
      else if t.on then begin
        t.tr <- (len, dir) :: t.tr;
        if len > 0 && t.runk < 0 then t.mixed <- true;
        if not (rephased v i) then t.okrp <- false;
        if len > 0 && not t.runn then t.okn <- false;
        t.dlast <- row; t.nlast <- t.nt
      end
    end;
    if jk then (if arrival then t.ljk <- s; t.ljk_row <- row; t.runk <- -1; t.runn <- true);
    !out
  end

(* PKRX-039: a valid close with the first SYNC K re-phased, at +1.5 % and at -1.5 %, each with CLKREC_EN 0 and with
   CLKREC_EN 1 held through the packet (4 parts on one core, ruling 38 / W6-D1 reading 3) *)
let p039_with ~within () =
  let ts = Array.init 3 (fun _ -> rt0 ()) and seen = Array.make_matrix 3 4 false in
  fun (v : P.view) ->
    if v.P.rst then Array.iter (fun a -> Array.fill a 0 4 false) seen;
    let h = ref false in
    List.iter
      (fun i ->
         match rstep ~within ts.(i) v i with
         | Some r when r.rp0 && r.rate <> 0 ->
           let mark sg = seen.(i).((if sg > 0 then 0 else 1) + (2 * r.en)) <- true in
           if r.rate = 2 then (mark 1; mark (-1)) else mark r.rate;
           if Array.for_all (fun b -> b) seen.(i) then h := true
         | _ -> ())
      cores;
    hit !h

let p039 = p039_with ~within:false

(* PKRX-066 / 067: label s<skew>-<dp|dm>-a<ADV>, hit when packets at +1.5 % and at -1.5 % of that case have closed on
   one core (both signs: the reading above); the clock by NCO_PER *)
let s0_both = false
let lab s dpf a = sp "s%d-%s-a%d" s (if dpf then "dp" else "dm") a
let labs skews advs = List.concat_map (fun s -> List.concat_map (fun o -> List.map (fun a -> lab s o a) advs) [ true; false ]) skews
let skews66 = [ 0; 2; 5; 10 ] and advs66 = [ 7; 6 ]
let skews67 = [ 0; 2; 4; 8 ] and advs67 = [ 6; 5 ]

let p06x_with ?(by_kind = false) ?(any_clock = false) ~nper ~skews ~advs () =
  let ts = Array.init 3 (fun _ -> rt0 ()) in
  let seen : (string, int list) Hashtbl.t = Hashtbl.create 16 in
  fun (v : P.view) ->
    if v.P.rst then Hashtbl.reset seen;
    let out = ref [] in
    List.iter
      (fun i ->
         match rstep ~by_kind ts.(i) v i with
         | Some r when (any_clock || r.p = nper) && r.rate <> 0 && List.mem r.adv advs ->
           let ls =
             match r.skew, r.dpf with
             | Some s, Some o when s > 0 && List.mem s skews -> [ lab s o r.adv ]
             | Some 0, _ when s0_both && List.mem 0 skews -> [ lab 0 true r.adv; lab 0 false r.adv ]
             | _ -> []
           in
           List.iter
             (fun l ->
                let key = sp "%d/%s" i l in
                let old = try Hashtbl.find seen key with Not_found -> [] in
                let nw = if List.mem r.rate old then old else r.rate :: old in
                Hashtbl.replace seen key nw;
                if List.mem 1 nw && List.mem (-1) nw then out := l :: !out)
             ls
         | _ -> ())
      cores;
    uniq !out

let p066 () = p06x_with ~nper:0x2155 ~skews:skews66 ~advs:advs66 ()
let p067 () = p06x_with ~nper:0x1AAB ~skews:skews67 ~advs:advs67 ()

(* ------------------------------------------------------------------ SHD-028 *)
(* three parts on core0 in a processed row (S.proc): (0) a SETD retiring that takes OE of a push-pull CHECK pin p from
   1 to 0: the event REL (S.mev) is installed (K = REL after); (1) a tick of the engine whose OE write takes VP_A from 1
   to 0 with no instruction retiring that writes p (the RELEASE slot, isa 6.12.2): REL installed; (2) a SETX retiring
   that takes a released CHECK pin (md Z) to a driven one: LEVEL installed. [kbefore]: the plant shd028-k-before (K
   read before the row) *)
let is_set w = w land 0xFF00 = 0xC800 || w land 0xFF00 = 0xC900 || w land 0xFF00 = 0xCA00
let set_mask w = (w lsr 4) land 0xF
let writes_p v p =
  match wret v 0 with
  | Some w -> (is_set w && bit (set_mask w) p) || (is_outb w && ((w lsr 5) land 3 = p || (match S.ss w with Some (q, _, _) -> q = p | None -> false)))
  | None -> false

let shd028_parts ~kbefore v =
  if not (S.proc v) then []
  else
    let kk p k = if kbefore then S.kb v p = Some k else S.ka v p = Some k in
    let oe_fall p = (match S.gb v "OE", S.ga v "OE" with Some a, Some b -> bit a p && not (bit b p) | _ -> false) in
    List.concat_map
      (fun p ->
         if not (S.check v p) || S.od v p then []
         else
           let ev = S.mev v p in
           let isrel = match ev with S.Mrel _ -> true | _ -> false in
           let islev = match ev with S.Mlevel _ -> true | _ -> false in
           let w = wret v 0 in
           S.at (isrel && oe_fall p && kk p S.k_rel && (match w with Some w -> w land 0xFF00 = 0xC900 && bit (set_mask w) p | None -> false)) 0
           @ S.at (isrel && oe_fall p && kk p S.k_rel && tick v 0 && S.vpa v = Some p && S.pkt v && not (writes_p v p)) 1
           @ S.at (islev && S.mdb v p = Some S.z && kk p S.k_level && (match w with Some w -> w land 0xFF00 = 0xCA00 && bit (set_mask w) p | None -> false)) 2)
      S.pins

let shd028_with ~kbefore = S.parts 3 (shd028_parts ~kbefore)
let shd028 = shd028_with ~kbefore:false

(* ------------------------------------------------------------------ SHIFT-018 *)
(* the sample row t + 3 + L of a learn slot on a direct CHECK vpin p of core0 (S.sample; p neither VP_A nor VP_B, so
   the learned level l goes into ISR as a LEARN insert, isa 8.10.3 L7643-L7650, L7694-L7700) in which the packet-mode
   engine of core0 (PKT_MODE 1) applies (a) a payload insert of a data packet with ACC_L 1 (R.dslot, ISR_CNT before
   < 15, no trigger, LSB-first): ISR_CNT + 1, ISR after = ISR before below position ISR_CNT before, 0 above it, and at
   it a bit b <> l (the inserted bit is not the learned one; the payload bit inserted is a delayed one, isa 6.13.4, so
   it is not read from RXBIT); (b) the PID-completion clear (R.pidc, token or data with ACC_L 1): ISR, ISR_CNT, BITC 0
   after; or (c) a close that pushes the status word (R.status_ok). And OVERRUN 0 -> 1 (isa 2.4 L794). [late]: the
   plant shift018-sample-plus1 (the row after the sample, with that sample's level) *)
let engine_act v l =
  let cnt = R.gb v 0 "ISR_CNT" and isr = R.gb v 0 "ISR" in
  let ins =
    R.dslot v 0 && R.cls v 0 = 3 && R.is_b v 0 "ACC_L" 1 && cnt >= 0 && cnt < 15
    && (match isr_thr v 0 with Some th -> cnt + 1 < th | None -> false)
    && (not (cfg_bit v 0 0 9))
    && R.ca v 0 "ISR_CNT" = Some (cnt + 1)
    && (match R.ca v 0 "ISR" with
        | Some x -> let m = (1 lsl cnt) - 1 in x land m = isr land m && x lsr (cnt + 1) = 0 && (x lsr cnt) land 1 <> l
        | None -> false)
  in
  let clr = R.pidc v 0 && (R.cls v 0 = 1 || (R.cls v 0 = 3 && R.is_b v 0 "ACC_L" 1)) && R.isr_clear v 0 in
  ins || clr || R.status_ok v 0

(* the learned levels of the direct samples of this row *)
let direct_samples v =
  if not (S.pkt v) then []
  else List.filter_map (fun p -> if S.sample v p && S.vpa v <> Some p && vp_b v 0 <> Some p then S.s_of v p else None) S.pins

let shift018_with ~late () =
  let prev = ref [] in
  fun (v : P.view) ->
    if v.P.rst then (prev := []; [])
    else begin
      let smp = direct_samples v in
      let ls = if late then !prev else smp in
      prev := smp;
      hit (List.exists (fun l -> engine_act v l) ls && S.gb v "OVERRUN" = Some 0 && S.ga v "OVERRUN" = Some 1)
    end

let shift018 = shift018_with ~late:false

(* ------------------------------------------------------------------ SHD-029 *)
(* isa 8.4.2 L7146-L7162 (model events of the engine: t = the tick), 8.5.1-8.5.3 (EDGE, LEVEL, REL windows), 6.12.2
   (the packet slots: SYNC, DATA, PCRC, EOP, RELEASE; TX_PH codes isa L4744-L4753: 1 SYNC, 2 DATA, 4 EOP, 6 RELEASE, 7
   PCRC), 6.5.2 row 1 (a stuff slot: STUFF_CNT 6 in the SYNC, DATA, PCRC phases and before the first EOP slot). In a
   processed row of core0 (S.proc) in packet mode with a tick, an installed model event (S.mev, K after EDGE, LEVEL
   or REL) on a CHECK pin p that is VP_A or VP_B is a bit-engine pin event with t = tick; its slot kind by TX_PH and
   STUFF_CNT before: 0 SYNC, 1 DATA, 2 stuff, 3 PCRC, 4 EOP, 5 RELEASE. It is accepted when no divergence event of
   core0 (LATE, EXTRA, code 0x41) on p falls in rows t .. t + 3 + L + 1 (EDGE: the one change in the window; LEVEL:
   the level in t + 3 + L; REL: no change before the window; isa 8.5.1-8.5.3), judged in row t + 3 + L + 1. The
   six parts in one run with no divergence event at all (the bin: "predicted and accepted in a self-fed run").
   [any_ev]: the plant shd029-no-accept (the part counted at the event; acceptance and divergence not judged) *)
let slot_kind v =
  let ph = R.gb v 0 "TX_PH" and st = R.gb v 0 "STUFF_CNT" in
  match ph with
  | 1 -> if st = 6 then Some 2 else Some 0
  | 2 -> if st = 6 then Some 2 else Some 1
  | 7 -> if st = 6 then Some 2 else Some 3
  | 4 -> if st = 6 then Some 2 else Some 4
  | 6 -> Some 5
  | _ -> None

let shd029_with ~any_ev () =
  let seen = Array.make 6 false and bad = ref false and pend = ref [] in
  fun (v : P.view) ->
    if v.P.rst then (Array.fill seen 0 6 false; bad := false; pend := []; [])
    else begin
      let row = v.P.row in
      if S.core0_pevs v <> [] then bad := true;
      (* resolve: a divergence on p drops its pending events; a pending event whose last row passed is accepted *)
      pend := List.filter (fun (p, _, _) -> S.pevs v p = []) !pend;
      let due, rest = List.partition (fun (_, _, d) -> row >= d) !pend in
      pend := rest;
      List.iter (fun (_, k, _) -> seen.(k) <- true) due;
      (if S.proc v && S.pkt v && tick v 0 then
         match slot_kind v, S.l_of v with
         | Some k, Some l ->
           List.iter
             (fun p ->
                if S.check v p && (S.vpa v = Some p || vp_b v 0 = Some p) && S.mev v p <> S.Mnone
                   && (S.ka v p = Some S.k_edge || S.ka v p = Some S.k_level || S.ka v p = Some S.k_rel)
                then if any_ev then seen.(k) <- true else pend := (p, k, row + 3 + l + 1) :: !pend)
             S.pins
         | _ -> ());
      hit ((any_ev || not !bad) && Array.for_all (fun b -> b) seen)
    end

let shd029 = shd029_with ~any_ev:false

(* ------------------------------------------------------------------ INIT-026 *)
(* isa 8.11.3 (INIT: the hold ends in d, INIT_HOLD 1 -> 0), 8.5.2 (LEVEL: LATE when the line is not at y in t + 3 + L),
   8.9.2 (the latch: cycle = the detection cycle; for LATE the prediction's reference t = cycle - 3 - L), 8.4.1 (an
   open-drain pin pulled low: md Z -> 0, LEVEL(0)). Core0 in SHADOW with CHECK SCL = vp0, SDA = vp1 (the shadow
   firmware docs/plans/w7-s11/init26/i2c_master_shadow.s: fw/i2c/i2c_master.s with INIT vp1, LOW before its START).
   After an INIT hold end of core0: every processed row in which an instruction retires that writes vp0 (SETV/SETX
   mask bit 0, or an OUTB/INB side-set on vp0) and installs LEVEL(0) on vp0 is an SCL pull, numbered 1, 2, ... with
   its cycle (CYCLE). The latch write of a LATE on vp0 (LATCH.KIND 0 -> 1, VPIN 0) qualifies when LATCH.CYCLE - 3 - L
   (L as held) is the cycle of SCL pull 1..10 (the START's SCL fall and the nine bit falls of the first byte: "within
   the first byte", "locates the SCL SETV"). The line: the first two falls of V[INSEL[vp0]] after the hold end, F1
   and F2; F2 - F1 (one SCL period of the peer) must be 1.8 .. 2.2 times the shadow's nominal period 3 P + H + 4
   (P = NCO_PER / 256, H = NCO_H / 256 as held; i2c_master.s: tLOW = 3P, tHIGH = H + 4). Label by the nominal period:
   125 or 100 cycles (400 kHz at 50 or 40 MHz) "400-200", 500 or 400 (100 kHz) "100-50" (+-3 %). Hit in the later of
   the latch row and F2's row. [no_ratio]: the plant init026-no-ratio (the line's period not checked); [off]: the
   plant init026-locate-off (LATCH.CYCLE - 3 - L + off) *)
let i26_labels = [ "100-50"; "400-200" ]
let nominal v =
  match nco_p v 0, R.cfg v 0 0x04, R.cfg v 0 0x05 with
  | Some p, Some hl, Some hh -> Some ((3. *. float_of_int p /. 256.) +. (float_of_int ((hh lsl 16) lor hl) /. 256.) +. 4.)
  | _ -> None
let i26_label n =
  let near a = Float.abs (n -. a) <= 0.03 *. a in
  if near 125. || near 100. then Some "400-200" else if near 500. || near 400. then Some "100-50" else None
let is_inb w = w land 0xFF00 = 0xC500
let ss_scl_low w = match S.ss w with Some (0, false, 0) -> true | _ -> false
let scl_write w = (is_set w && bit (set_mask w) 0) || ((is_outb w || is_inb w) && ss_scl_low w)

let init026_with ?(no_ratio = false) ?(off = 0) () =
  let armed = ref false and pulls = ref [] and np = ref 0 and late = ref None and falls = ref [] in
  fun (v : P.view) ->
    if v.P.rst then (armed := false; pulls := []; np := 0; late := None; falls := []; [])
    else begin
      let row = v.P.row in
      if S.shadow v && S.gb v "INIT_HOLD" = Some 1 && S.ga v "INIT_HOLD" = Some 0 then begin
        armed := true; pulls := []; np := 0; late := None; falls := []
      end;
      if !armed then begin
        (match wret v 0, bv v "CYCLE" with
         | Some w, Some n when S.proc v && scl_write w
                                && S.mev v 0 = S.Mlevel 0 ->
           incr np; pulls := (n, !np) :: !pulls
         | _ -> ());
        (match vin_prev v 0 0, vin v 0 0 with Some 1, Some 0 when List.length !falls < 2 -> falls := !falls @ [ row ] | _ -> ());
        (if !late = None && S.lb v "KIND" = Some 0 && S.la v "KIND" = Some 1 && S.la v "VPIN" = Some 0 then
           match S.la v "CYCLE", S.l_of v, nominal v with
           | Some c, Some l, Some nom -> (
               match List.assoc_opt (c - 3 - l + off) (List.map (fun (n, k) -> (n, k)) !pulls) with
               | Some k when k <= 10 -> late := Some (row, nom)
               | _ -> ())
           | _ -> ())
      end;
      match !late, !falls with
      | Some (lr, nom), [ f1; f2 ] when max lr f2 = row ->
        let r = float_of_int (f2 - f1) /. nom in
        if no_ratio || (r >= 1.8 && r <= 2.2) then (match i26_label nom with Some l -> [ l ] | None -> []) else []
      | _ -> []
    end
let init026 () = init026_with ()

(* ------------------------------------------------------------------ registry *)
let preds_real : P.pred list =
  [ { P.id = "PKRX-039"; cases = P.Single; make = p039 };
    { P.id = "PKRX-066"; cases = P.Labels (labs skews66 advs66); make = p066 };
    { P.id = "PKRX-067"; cases = P.Labels (labs skews67 advs67); make = p067 };
    { P.id = "SHD-028"; cases = P.Single; make = shd028 };
    { P.id = "SHD-029"; cases = P.Single; make = shd029 };
    { P.id = "SHIFT-018"; cases = P.Single; make = shift018 } ;
    { P.id = "INIT-026"; cases = P.Labels i26_labels; make = init026 } ]

let preds = if real then preds_real else stub preds_real

(* ------------------------------------------------------------------ stimuli *)
(* rs50 / rs40 (PKRX-039, 066, 067): every core receives the one line on inputs 0, 1 (INSEL 0x0010, BE_PINS 0x34: VP_A
   vpin0, VP_B vpin1, DIFF, PKT_MODE; BE_CTL RX_EN; RX_ACCEPT 0, so a data packet closes with nothing pushed, isa
   6.13.5), runs PARK and starts at 300 + 2i (refetch 301 + 2i). Packets: DATA0 [12 34 56] at +1.5 % then -1.5 % for
   each (skew, first pin) of the list, 300 cycles after the previous close. rs50: NCO_PER 0x2155, SE0_MIN 22, core0
   NCO_CTL 0x70 (ADV 7, CLKREC_EN 0), core1 0x60, core2 0x60 and 0x61 (CLKREC_EN 1) written by the host 150 cycles
   after the close of packet 5. rs40: NCO_PER 0x1AAB, SE0_MIN 18, core0 0x60, core1 0x50. r0: rs50's set-up with
   rate 0, skew 0, 4 packets, core0 0x60 then 0x61 after packet 1 (the Never case of PKRX-039). *)
let payload = [ 0x12; 0x34; 0x56 ]
type rcase = { cskew : int; cdpf : bool; csg : float }
let rcfg ~p ~se0 ~nc = [ (0x11, 0x0010); (0x13, 0x34); (0x08, 0x02); (0x02, p); (0x03, 0); (0x06, nc); (0x14, se0); (0x00, 0x0800); (0x0E, 0) ]

let rs_build name ~p ~se0 ~ncs ~sw_after ~sw_core ~sw_val (cases : rcase list) =
  let ln = line 120000 in
  let pn = float_of_int p /. 256. in
  let at = ref 600 in
  let pks =
    List.map
      (fun c ->
         let q = pn /. (1. +. (0.015 *. c.csg)) in
         let offp, offm = if c.cdpf then (0, c.cskew) else (c.cskew, 0) in
         let k = place ln ~t0:!at ~q ~offp ~offm (R.dat 0xC3 payload) in
         at := k.e + 300;
         (c, k))
      cases
  in
  let len = !at + 100 in
  let swc = match sw_after with Some j -> Some ((snd (List.nth pks j)).e + 150) | None -> None in
  let checks () =
  List.iteri
    (fun i nc ->
       let tk0 = sim ln ~p ~adv:((nc lsr 4) land 15) ~r:(301 + (2 * i)) in
       let tk1 = sim ln ~p ~adv:((sw_val lsr 4) land 15) ~r:(301 + (2 * i)) in
       List.iteri (fun j (_, k) -> check_pk (sp "%s core%d packet %d" name i j) ln (match swc with Some c when i = sw_core && k.d0 > c -> tk1 | _ -> tk0) ~se0 k) pks)
    ncs in
  let ops =
    List.concat (List.mapi (fun i nc -> cfgs i (256 + (12 * i)) (rcfg ~p ~se0 ~nc) @ prog i 0 (265 + (12 * i)) [ S.park ]) ncs)
    @ List.mapi (fun i _ -> (300 + (2 * i), B.ctrl i 1)) ncs
    @ (match swc with Some c -> [ (c, B.wcfg sw_core 0x06 sw_val) ] | None -> [])
  in
  let st = stim ~len ~vs:(vbit ln) ops in
  (lazy (checks (); Lazy.force st), List.map snd pks)

let cases_of l = List.concat_map (fun (s, d) -> [ { cskew = s; cdpf = d; csg = 1. }; { cskew = s; cdpf = d; csg = -1. } ]) l
let s_rs50, k50 =
  rs_build "rs50" ~p:0x2155 ~se0:22 ~ncs:[ 0x70; 0x60; 0x60 ] ~sw_after:(Some 5) ~sw_core:2 ~sw_val:0x61
    (cases_of [ (0, true); (2, true); (2, false); (5, true); (5, false); (10, true); (10, false) ])
let s_rs40, k40 =
  rs_build "rs40" ~p:0x1AAB ~se0:18 ~ncs:[ 0x60; 0x50 ] ~sw_after:None ~sw_core:0 ~sw_val:0x60
    (cases_of [ (0, true); (2, true); (2, false); (4, true); (4, false); (8, true); (8, false) ])
let s_r0, k0 =
  rs_build "r0" ~p:0x2155 ~se0:22 ~ncs:[ 0x60 ] ~sw_after:(Some 1) ~sw_core:0 ~sw_val:0x61
    (List.init 4 (fun _ -> { cskew = 0; cdpf = true; csg = 0. }))
let e_of ks j = (List.nth ks j).e

(* sh28 (SHD-028; review-r2 section 5): core0 SHADOW, E = L = 1, CHECK vp0 vp1, LEARN 0; NCO_PER 8.0 (ticks at
   offsets 8, 16, ...), BE_PINS 0x28 (VP_A vp0, VP_B vp2, PKT_MODE 1, DIFF 0), BE_CTL TX_EN. Program: SETX vp1=1
   (retires 2: md Z -> 1, LEVEL(1)), 7 NOPs, SETD vp1=0 (retires 10: OE 1 -> 0, REL(1); the LEVEL was met at 4 by the
   line), CTL PKT_TX_START (retires 11), PARK. s0 = the first tick >= 12 = 16 (isa 6.12.1); SYNC 16-72 (OE <- 1 on
   vp0 at 16), the first DATA tick 80 finds TXHOLD empty: ABORT 80-128, EOP 136, 144, 152, RELEASE 160 (OE <- 0 on vp0:
   REL) (isa 6.12.2, 6.12.4). V: vp1 high from offset 4 *)
let sh28 =
  S.lay "s11-sh28" ~e:1 ~l:1 ~check:0x3 ~rows:180
    ~cfg:[ (0x02, 0x0800); (0x03, 0x0000); (0x13, 0x28); (0x08, 0x0001) ]
    ~v:(fun k -> if k >= 4 then 2 else 0)
    ([ S.setx 2 2 ] @ S.nops 7 @ [ S.setd 2 0; 0xD184; S.park ])

(* sf18 (SHIFT-018): core0 SHADOW, E = 0, CHECK vp2 + LEARN (SHADOW_A 0x14), receiving on vp0, vp1 (BE_PINS 0x34,
   RX_EN, RX_ACCEPT 1, AUTOPUSH, ISR_THR 16) at NCO_PER 4.0 with CLKREC_ADV 0 and SE0_MIN 6; a DATA0 [00] on the
   line from offset 40 at 4.0 cycles per bit (offsets: the line array index). Program: OUTB vp2 (retires 2: a learn
   OUTB on a direct vpin, t = 2), PARK. The receiver inserts a payload bit 16 data slots after it arrives (the CRC16
   is held back, isa 6.13.4; measured in dev run d1, raw/d1-20261216004500.txt: the first insert in the 17th payload
   slot), so payload bit 3 is inserted at data state 35 (8 SYNC, 8 PID, 16 + 3; no stuff state before it). L = x - 5,
   x the offset of the tick of state 35: the learn sample t + 3 + L = x (L <= 255 needs the 4-cycle bit); vp2 high (V
   bit 2) from offset 0, so the learned level 1 differs from the inserted payload bit 0 *)
let sf_ln = line 600
let vlay (ln : line) k = if k >= 0 && k < Array.length ln.dp then ln.dp.(k) lor (ln.dm.(k) lsl 1) else 2
let sf_pk = place sf_ln ~t0:40 ~q:4.0 ~offp:0 ~offm:0 (R.dat 0xC3 [ 0x00 ])
let sf_tk = sim sf_ln ~p:0x0400 ~adv:0 ~r:1
let sf_x =
  (* the tick sampling data state 35 *)
  let n = ref (-1) and x = ref (-1) in
  for t = sf_pk.d0 + 1 to sf_pk.eop0 - 1 do if sf_tk.(t) && !x < 0 then (incr n; if !n = 35 then x := t) done;
  !x
let sf18_raw =
  S.lay "s11-sf18" ~e:0 ~l:(sf_x - 5) ~check:0x14 ~rows:(sf_pk.e + 60)
    ~cfg:[ (0x13, 0x34); (0x08, 0x02); (0x02, 0x0400); (0x03, 0x0000); (0x06, 0x00); (0x14, 6); (0x00, 0x0800); (0x0E, 1) ]
    ~v:(fun k -> vlay sf_ln k lor 4)
    [ S.outb 2; S.park ]
let sf18 = { sf18_raw with S.st = lazy (check_pk "sf18" sf_ln sf_tk ~se0:6 sf_pk; Lazy.force sf18_raw.S.st) }

(* sh29 (SHD-029), the self-fed run (the bin's "directed DRIVE trace replayed into SHADOW"). s11-sh29d, the DRIVE run:
   b22-pktx's packet firmware (B22_pktx.fw End) sending DATA0 [FF 00] (SYNC, PID, a stuff slot after the six 1s of
   0xFF, CRC16 slots, EOP, RELEASE) on core0 as b22-pktx lays it out (B22_pktx.pk_stim: program at 256, configuration,
   START at 400; BE_PINS 0x34: VP_A vp0, VP_B vp1, DIFF, PKT_MODE; NCO 0x2155; BE_CTL TX_EN only). Its trace: core0's
   OUT and OE after each row of a model-only run of s11-sh29d (a recording predicate; Lockstep.Covfile.model_only).
   s11-sh29, the SHADOW run: the same with E = L = 1, CHECK vp0 vp1 (no LEARN) and MODE SHADOW written by the host
   before START, and V the trace replayed: in counter c a CHECK pin shows the DRIVE run's model drive state after row
   c (counter c - 3; OE ? OUT : the idle J level, vp0 0, vp1 1), so the change of an event registered at t arrives in
   t + lambda. s11-sh29-late: the replay 6 cycles later (after t + 3 + L: LATE, then EXTRA), the Never case. The RELEASE
   slot (plan rel) is the last part: hit in row(tick rel) + 3 + L + 1 *)
let sh29_bits = Pusb.byte_bits 0xC3 @ Pusb.bytes_bits [ 0xFF; 0x00 ]
let sh29_words = B22_pktx.fw B22_pktx.End sh29_bits
let sh29_plan = B22_pktx.plan B22_pktx.End sh29_bits
let sh29_len = B22_pktx.len_of sh29_plan
let s_sh29d = B22_pktx.pk_stim ~bectl:0x01 ~len:sh29_len sh29_words
let sh29_trace =
  lazy
    (let n = sh29_len + 16 in
     let out = Array.make n 0 and oe = Array.make n 0 in
     let rec_pred =
       { P.id = "DIAG-001"; cases = P.Single;
         make = (fun () (v : P.view) ->
             (if (not v.P.rst) && v.P.row >= 0 && v.P.row < n then
                match ca v 0 "OUT", ca v 0 "OE" with Some a, Some b -> out.(v.P.row) <- a; oe.(v.P.row) <- b | _ -> ());
             []) }
     in
     let mo = Lockstep.Covfile.model_only ~meta:false ~preds:[ rec_pred ] (Lazy.force s_sh29d) in
     (match mo.Lockstep.Covfile.error with Some e -> invalid_arg ("b24 sh29 trace: " ^ e) | None -> ());
     (out, oe))
let sh29_v d c =
  if c < 2 then 0
  else
    let out, oe = Lazy.force sh29_trace in
    let k = c - d in
    let lv p idle = if k >= 0 && k < Array.length out && bit oe.(k) p then (out.(k) lsr p) land 1 else idle in
    lv 0 0 lor (lv 1 1 lsl 1)
let sh29_sh d =
  let c0 = 256 + List.length sh29_words + 7 in
  B22_pktx.pk_stim ~bectl:0x01 ~len:sh29_len ~vs:(sh29_v d)
    ~extra:[ (c0, B.wcfg 0 0x19 0x0101); (c0 + 1, B.wcfg 0 0x18 0x03); (c0 + 2, S.to_shadow0) ]
    sh29_words
let s_sh29 = sh29_sh 0
let s_sh29_late = sh29_sh 6
let sh29_rel = B22_pktx.tk sh29_plan.B22_pktx.rel


(* i26 (INIT-026): core0 SHADOW running the shadow firmware (init26_words: docs/plans/w7-s11/init26/i2c_master_shadow.s
   assembled by asm26.exe in bm2 run a1, docs/plans/w7-s11/raw/a1-20261216*.txt; job.sh check compares) at counter 256,
   its configuration (VPIN_OD 0x3, SHIFT_CTL 0x0390, WRAP 0x3301 from the source; INSEL 0x0010: SCL = vp0 on input 0,
   SDA = vp1 on input 1), NCO_PER / NCO_H of i2c_master.s's 50 MHz examples (400 kHz 0x001900 / 0x002E00, 100 kHz
   0x005355 / 0x00F600), T_CFG 0x0005 and TR 46875 (fset.ml f-fw-i2c-master), E = L = 5, CHECK vp0 vp1; the host
   switches core0 to SHADOW, pushes the command 0xA083 (START, address byte 0xA0, ACK released, STOP) and starts it
   at counter 400. The line (V bit 0 SCL, bit 1 SDA; both high when idle) is an open-loop I2C master running at 1 / m
   of the nominal rate (m = 2: half frequency; m = 1.5 for the Never case): START (SDA falls) at counter 4400, SCL
   falls m tLOW later (tLOW = 3P, tHIGH = H + 4), then nine bits (0xA0 MSB first, then the slave's ACK 0): SDA set
   m tLOW / 3 into the low phase, SCL high after m tLOW, low after m tHIGH more; then STOP. F1, F2: the first two
   SCL falls *)
let init26_words =
  [ 0xCA33; 0xC620; 0xCF18; 0x4510; 0x4000; 0xCF08; 0xB401; 0x0714; 0x4000; 0x4000; 0xC811; 0x4930; 0x0539; 0x4000; 0xD301;
    0xC820; 0x4000; 0x4000; 0x4000; 0xC810; 0x4000; 0xC420; 0x4000; 0x4000; 0xC811; 0x4930; 0x0539; 0x4000; 0xC530; 0x2D14;
    0xCF08; 0xB404; 0x2723; 0xCE10; 0x2734; 0xC680; 0xCF08; 0xB402; 0x0701; 0x4510; 0x4000; 0xC820; 0x4000; 0x4000; 0xC811;
    0x4930; 0x0539; 0x4000; 0xC822; 0x2601; 0xC620; 0x2632; 0xC680; 0x8C01; 0xC6C0; 0x8000; 0x0527; 0xC833; 0xD104; 0x8C02;
    0xC6C0; 0x2632; 0xC620; 0x263E; 0x0532 ]
let i26_ts = 4400
let i26 ~per ~h ~m =
  let p = float_of_int per /. 256. and hh = float_of_int h /. 256. in
  let tlow = m *. 3. *. p and thigh = m *. (hh +. 4.) in
  let r x = int_of_float (Float.round x) in
  let evs = ref [] in
  let at t lv sig_ = evs := (t, sig_, lv) :: !evs in
  let t = ref (float_of_int i26_ts) in
  at (r !t) 0 1;
  t := !t +. tlow;
  at (r !t) 0 0;
  let f1 = r !t in
  let falls = ref [] in
  List.iter
    (fun b ->
       let t0 = !t in
       at (r (t0 +. (tlow /. 3.))) b 1;
       at (r (t0 +. tlow)) 1 0;
       t := t0 +. tlow +. thigh;
       at (r !t) 0 0;
       falls := r !t :: !falls)
    (List.init 8 (fun i -> (0xA0 lsr (7 - i)) land 1) @ [ 0 ]);
  let t0 = !t in
  at (r (t0 +. (tlow /. 3.))) 0 1;
  at (r (t0 +. tlow)) 1 0;
  at (r (t0 +. tlow +. thigh)) 1 1;
  let len = r (t0 +. tlow +. thigh) + 600 in
  let f2 = List.nth (List.rev !falls) 0 in
  let ev = List.sort compare !evs in
  let line = Array.make len 3 in
  List.iter (fun (t, s, lv) -> for c = t to len - 1 do line.(c) <- (if lv = 1 then line.(c) lor (1 lsl s) else line.(c) land lnot (1 lsl s)) done) ev;
  let nw = List.length init26_words in
  let cf =
    [ (0x12, 0x0003); (0x11, 0x0010); (0x00, 0x0390); (0x10, 0x3301); (0x02, per land 0xFFFF); (0x03, per lsr 16); (0x04, h land 0xFFFF);
      (0x05, h lsr 16); (0x06, 0); (0x01, 0x0005); (0x19, 0x0505); (0x18, 0x03) ]
  in
  let c1 = 256 + nw + List.length cf in
  let st =
    stim ~len ~vs:(fun c -> if c < 2 then 0 else line.(c))
      (prog 0 0 256 init26_words @ cfgs 0 (256 + nw) cf
       @ [ (c1, B.wreg 0 2 46875); (c1 + 1, S.to_shadow0); (c1 + 2, B.push 0 0xA083); (400, B.ctrl 0 1) ])
  in
  (st, f1, f2)
let s_i26_400, i26_400_f1, i26_400_f2 = i26 ~per:0x001900 ~h:0x002E00 ~m:2.
let s_i26_100, i26_100_f1, i26_100_f2 = i26 ~per:0x005355 ~h:0x00F600 ~m:2.
let s_i26_x15, _, _ = i26 ~per:0x001900 ~h:0x002E00 ~m:1.5

let stims =
  [ ("s11-rs50", s_rs50); ("s11-rs40", s_rs40); ("s11-r0", s_r0); S.pair sh28; S.pair sf18; ("s11-sh29d", s_sh29d); ("s11-sh29", s_sh29);
    ("s11-sh29-late", s_sh29_late); ("s11-i26-400", s_i26_400); ("s11-i26-100", s_i26_100); ("s11-i26-x15", s_i26_x15) ]

(* ------------------------------------------------------------------ expectations (rows from the stimuli above) *)
let f c = P.First (row c)
let expects : P.expect list =
  let x50 l j = ex "s11-rs50" "PKRX-066" l (f (e_of k50 j)) and n50 b l = ex "s11-rs50" b l P.Never in
  let x40 l j = ex "s11-rs40" "PKRX-067" l (f (e_of k40 j)) and n40 b l = ex "s11-rs40" b l P.Never in
  [ ex "s11-rs50" "PKRX-039" "-" (f (e_of k50 7));
    ex "s11-rs40" "PKRX-039" "-" P.Never;
    ex "s11-r0" "PKRX-039" "-" P.Never;
    (* 066 on rs50: the packet of the second sign of each case (cores 0 and 1/2) *)
    x50 (lab 2 true 7) 3; x50 (lab 2 false 7) 5; x50 (lab 5 true 7) 7; x50 (lab 5 false 7) 9; x50 (lab 10 true 7) 11; x50 (lab 10 false 7) 13;
    x50 (lab 2 true 6) 3; x50 (lab 2 false 6) 5; x50 (lab 5 true 6) 7; x50 (lab 5 false 6) 9; x50 (lab 10 true 6) 11; x50 (lab 10 false 6) 13;
    (* skew 0: unhit until main's ruling (s0_both) *)
    n50 "PKRX-066" (lab 0 true 7); n50 "PKRX-066" (lab 0 false 7); n50 "PKRX-066" (lab 0 true 6); n50 "PKRX-066" (lab 0 false 6);
    (* 067 is the 40 MHz bin: nothing on rs50 (its labels s2-*-a6 have a 50 MHz case there) *)
    n50 "PKRX-067" (lab 2 true 6); n50 "PKRX-067" (lab 2 false 6);
    x40 (lab 2 true 6) 3; x40 (lab 2 false 6) 5; x40 (lab 4 true 6) 7; x40 (lab 4 false 6) 9; x40 (lab 8 true 6) 11; x40 (lab 8 false 6) 13;
    x40 (lab 2 true 5) 3; x40 (lab 2 false 5) 5; x40 (lab 4 true 5) 7; x40 (lab 4 false 5) 9; x40 (lab 8 true 5) 11; x40 (lab 8 false 5) 13;
    n40 "PKRX-067" (lab 0 true 6); n40 "PKRX-067" (lab 0 false 6); n40 "PKRX-067" (lab 0 true 5); n40 "PKRX-067" (lab 0 false 5);
    n40 "PKRX-066" (lab 2 true 6);
    ex "s11-r0" "PKRX-066" (lab 0 true 6) P.Never;
    ex sh28.S.lname "SHD-028" "-" (S.fk sh28 160);
    ex sf18.S.lname "SHD-028" "-" P.Never;
    ex sf18.S.lname "SHIFT-018" "-" (S.fk sf18 sf_x);
    ex sh28.S.lname "SHIFT-018" "-" P.Never ;
    ex "s11-sh29" "SHD-029" "-" (f (sh29_rel + 5));
    ex "s11-sh29-late" "SHD-029" "-" P.Never;
    ex "s11-sh29d" "SHD-029" "-" P.Never ;
    ex "s11-i26-400" "INIT-026" "400-200" (f i26_400_f2);
    ex "s11-i26-400" "INIT-026" "100-50" P.Never;
    ex "s11-i26-100" "INIT-026" "100-50" (f i26_100_f2);
    ex "s11-i26-100" "INIT-026" "400-200" P.Never;
    ex "s11-i26-x15" "INIT-026" "400-200" P.Never;
    ex "s11-i26-x15" "INIT-026" "100-50" P.Never ]

(* ------------------------------------------------------------------ plants (README P.6) and their predictions *)
let plants : P.plant list =
  [ { P.plant = "pkrx039-within"; target = "PKRX-039"; wrong = p039_with ~within:true };
    { P.plant = "pkrx066-order-by-kind"; target = "PKRX-066"; wrong = (fun () -> p06x_with ~by_kind:true ~nper:0x2155 ~skews:skews66 ~advs:advs66 ()) };
    { P.plant = "pkrx067-any-clock"; target = "PKRX-067"; wrong = (fun () -> p06x_with ~any_clock:true ~nper:0x1AAB ~skews:skews67 ~advs:advs67 ()) };
    { P.plant = "shd028-k-before"; target = "SHD-028"; wrong = shd028_with ~kbefore:true };
    { P.plant = "shift018-sample-plus1"; target = "SHIFT-018"; wrong = shift018_with ~late:true } ;
    { P.plant = "shd029-no-accept"; target = "SHD-029"; wrong = shd029_with ~any_ev:true } ;
    { P.plant = "init026-no-ratio"; target = "INIT-026"; wrong = init026_with ~no_ratio:true };
    { P.plant = "init026-locate-off"; target = "INIT-026"; wrong = init026_with ~off:1 } ]

(* stated before the run: within +-1.75 % every r0 packet gives both signs, so core0 has both CLKREC_EN values after
   packet 2; by transient kind alone the J -> K and K -> J transitions of one packet disagree on the first pin, so no
   label; without the clock test rs50's core1 packets 2, 3 (skew 2, D+ first, ADV 6) close s2-dp-a6 of 067; K read
   before the row is NONE or the previous kind at every event; the row after the sample has no engine insert *)
let predict =
  [ pr "pkrx039-within" "s11-r0" "PKRX-039" "-" None (Some (row (e_of k0 2)));
    pr "pkrx066-order-by-kind" "s11-rs50" "PKRX-066" (lab 2 true 7) (Some (row (e_of k50 3))) None;
    pr "pkrx067-any-clock" "s11-rs50" "PKRX-067" (lab 2 true 6) None (Some (row (e_of k50 3)));
    pr "shd028-k-before" sh28.S.lname "SHD-028" "-" (Some (S.rk sh28 160)) None;
    pr "shift018-sample-plus1" sf18.S.lname "SHIFT-018" "-" (Some (S.rk sf18 sf_x)) None ;
    (* SHD-029: the late replay still installs every event (HALT_ON_DIV 0, isa L1276), so without the acceptance
       test the six kinds are seen at the RELEASE tick *)
    pr "shd029-no-accept" "s11-sh29-late" "SHD-029" "-" None (Some (row sh29_rel)) ;
    (* INIT-026: at 1.5 times the nominal period the SCL fall is still LATE, so without the period test the 1.5 line
       hits at its F2; one cycle off, the latch never locates an SCL pull *)
    pr "init026-no-ratio" "s11-i26-x15" "INIT-026" "400-200" None (Some (row (let _, _, f2 = i26 ~per:0x001900 ~h:0x002E00 ~m:1.5 in f2)));
    pr "init026-locate-off" "s11-i26-400" "INIT-026" "400-200" (Some (row i26_400_f2)) None ]

let batch : P.batch = { P.batch = "b24-s11"; preds; stims; expects; plants }
