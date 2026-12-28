(* W6-A2 (role 甲, 2026-12-01): V1 Cyclesim tests of the trace port, the mapping interlock and the recorder in the
   chip (hw/README.md section 22.8), written from docs/specs/tape.md (sha256 prefix cc8eacd6c777028a; L = its lines)
   §2.1, §5, §8.6, §9.2-§9.3, §9.6, §10.1-§10.4 and docs/specs/isa.md A.2.2, A.6, A.9, A.10.3, §9.5 (codes 15-19,
   rule 1), before the implementation (red run: the stated bad implementation of hw/rtl/recorder_trace.ml and
   hw/rtl/recorder_port.ml at the step-2 commit of docs/plans/w6-a2/).

   Expected values come from the text, never from an RTL module:
   - [Ser], the beat formula of tape L1187-1188, L1279-1283: a word taken in cycle t occupies beats j = 0 … 16/W − 1
     at t+1+j·2^k … t+(j+1)·2^k; TRACE[W−1:0] = word bits [15 − jW : 16 − (j+1)W]; TRACE[m] = 0 for m ≥ W (RD-38)
     and when idle; FRAME = 1 in beat 0 only; ser_ready = the last cycle of the last beat (L1187) or an idle cycle
     that ends a beat of the grid the last word leaves (L1283, hw/README.md 26.1; W7-R3, up to cd8edb4b every idle
     cycle);
   - [interlock], tape §10.4 L1303-1306: TRACE_EN, and FRAME and each of TRACE[0 … W−1] selected on some pad;
   - [legs], isa §9.5 codes 15-19 and rule 1: uo_out[k] = the boundary's uo_out[k] OR FRAME / TRACE[s − 16];
   - [Tapedec] (tapedec.ml), the decoder of tape §5.9 with C1-C9, on the words captured from the pads (STREAM) or
     read back with RDBOOT (BOOT); its M is compared with the pads driven two cycles earlier (isa §9.4 P3; tape §9.6,
     TA11: CNT(R) = 0, M(R) = M(R+1) = 0), its OPs, MARK, PAIR, ARM and TAPE_END with the frames the bench sent
     (isa A.6: the action point lies inside the frame), and CHAIN_EMPTY with tape L1093-1096, L1171-1177.
   Every loop runs a fixed number of cycles or stops at a stated cycle bound (a bound reached is a failure).

   usage: test_trace.exe GROUP [good|VARIANT]
     GROUP   = framing change interlock beat (Recorder_trace.circuit), chain (Recorder_port.circuit), stream boot
               full beatchip (Chip.circuit_with_id, design ID 0x1234ABCD, Cyclesim stand-ins); beat and beatchip:
               W7-R3, the beat grid of tape L1268, L1281-1283 (section "W7-R3" below)
     VARIANT = a planted defect of Recorder_trace.Variant.planted or Recorder_port.Variant.planted (hw/README.md
               22.7; must FAIL in its group); a Recorder_port defect given to framing, change or interlock is a usage
               error
   exit 0 = PASS, 1 = FAIL, 2 = usage *)

open Hardcaml
module R = Protoemu_rtl
module Trc = R.Recorder_trace
module Port = R.Recorder_port
module Chip = R.Chip
module D = Tapedec

let b2i b = if b then 1 else 0
let mask w = (1 lsl w) - 1
let bitv v k = (v lsr k) land 1
let test_id = 0x1234ABCD (* the design ID of the worked example, tape L727 *)

exception Too_many
exception Bound of string

let covers : (string, int ref) Hashtbl.t = Hashtbl.create 64

let cover name =
  match Hashtbl.find_opt covers name with
  | Some r -> incr r
  | None -> Hashtbl.add covers name (ref 1)

let cover_count name =
  match Hashtbl.find_opt covers name with
  | Some r -> !r
  | None -> 0

(* where a failure is reported: the bench and the cycle since R *)
let where = ref "?"
let cyc = ref 0
let mism = ref 0

let fail fmt =
  Printf.ksprintf
    (fun msg ->
      incr mism;
      Chk.check false "%s cycle %d: %s" !where !cyc msg;
      if !mism > 300 then raise Too_many)
    fmt

let expect what got want =
  if got = want then Chk.check true "" else fail "%s = %d (0x%X), expected %d (0x%X)" what got got want want

let opt = function
  | Some x -> x
  | None -> -1

(* ------------------------------------------------------------------------------------------------ *)
(* simulation                                                                                        *)

type sim =
  { sim : Cyclesim.t_port_list
  ; ins : (string, Bits.t ref) Hashtbl.t
  ; outs : (string * Bits.t ref) list
  }

let make circuit =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circuit in
  { sim; ins = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim)); outs = Cyclesim.out_ports ~clock_edge:Before sim }

let set s name w v =
  match Hashtbl.find_opt s.ins name with
  | Some r -> r := Bits.of_int ~width:w (v land mask w)
  | None -> failwith ("no input port " ^ name)

let get s name =
  match List.assoc_opt name s.outs with
  | Some r -> Bits.to_int !r
  | None -> failwith ("no output port " ^ name)

let before s =
  Cyclesim.cycle_check s.sim;
  Cyclesim.cycle_before_clock_edge s.sim

let edge s =
  Cyclesim.cycle_at_clock_edge s.sim;
  Cyclesim.cycle_after_clock_edge s.sim

let internal s name =
  match Chk.find s.sim name with
  | [ x ] -> x
  | l -> failwith (Printf.sprintf "%d internal signals named %s, expected 1" (List.length l) name)

let read_sig s (x : Cyclesim.Traced.internal_signal) =
  match Cyclesim.lookup_node s.sim x with
  | Some n -> Cyclesim.Node.to_int n
  | None ->
    (match Cyclesim.lookup_reg s.sim x with
     | Some r -> Cyclesim.Reg.to_int r
     | None -> failwith ("cannot read " ^ Chk.name_of x))

(* ------------------------------------------------------------------------------------------------ *)
(* spec transcriptions                                                                               *)

(* isa A.10.3: TRACE_W 0, 1, 2 = 1, 2, 4 lines (3 is illegal and never held; read as 4, hw/README.md 22.2) *)
let w_of code =
  match code with
  | 0 -> 1
  | 1 -> 2
  | _ -> 4

let nb_of code = 16 / w_of code

(* isa §2.15.4 L1294-1296: OSEL_UO_A/B/C, the select of uo_out[k] at [5k+4:5k] of the 35-bit concatenation *)
let sel_of osel k = (osel lsr (5 * k)) land 31
let has osel s = List.exists (fun k -> sel_of osel k = s) [ 0; 1; 2; 3; 4; 5; 6 ]

(* tape §10.4 L1303-1306 *)
let interlock ~en ~wcode ~osel =
  let w = w_of wcode in
  en && has osel 15 && has osel 16 && (w < 2 || has osel 17) && (w < 4 || (has osel 18 && has osel 19))

(* isa §9.5: code 15 = FRAME, 16-19 = TRACE[0-3], every other code no leg *)
let legs ~osel ~trace ~frame =
  let v = ref 0 in
  for k = 0 to 6 do
    let s = sel_of osel k in
    let l = if s = 15 then b2i frame else if s >= 16 && s <= 19 then bitv trace (s - 16) else 0 in
    v := !v lor (l lsl k)
  done;
  !v

(* the serializer of tape L1187-1188, L1279-1283 *)
module Ser = struct
  type t =
    { mutable t0 : int
    ; mutable word : int
    ; mutable w : int
    ; mutable k : int
    ; mutable until : int (* the last cycle of the current word; min_int after reset *)
    }

  let create () = { t0 = 0; word = 0; w = 1; k = 0; until = min_int }
  (* after reset no word has set a grid: k = 0, every idle cycle ends a (one-cycle) beat (hw/README.md 26.1) *)
  let clear s =
    s.until <- min_int;
    s.k <- 0

  let busy s c = c <= s.until
  let idle s c = not (busy s c)
  let last s c = busy s c && c = s.until

  (* W7-R3 (tape L1283 "each TRACE and FRAME pad changes at most once per beat", hw/README.md 26.1): a word starts
     only on a beat boundary; idle beats continue the 2^k grid of the last word, so an idle cycle is ready iff it is
     a multiple of 2^k cycles after the last cycle of the last word (k of that word) *)
  let ready s c = c = s.until || (idle s c && (c - s.until) land mask s.k = 0)
  let beat s c = (c - s.t0 - 1) lsr s.k

  let trace s c =
    if busy s c
    then (
      let j = beat s c in
      let v = ref 0 in
      for m = 0 to s.w - 1 do
        v := !v lor (bitv s.word (16 - ((j + 1) * s.w) + m) lsl m)
      done;
      !v)
    else 0

  let frame s c = busy s c && beat s c = 0

  let take s c ~word ~wcode ~k =
    s.t0 <- c;
    s.word <- word;
    s.w <- w_of wcode;
    s.k <- k;
    s.until <- c + (nb_of wcode lsl k)
end

(* ------------------------------------------------------------------------------------------------ *)
(* the trace-port bench (Recorder_trace.circuit): the bench plays the recorder (a word in DOUT, take = NWV AND
   may_consume AND ser_ready, tape L1171-1177, with the model's may_consume and ser_ready)                     *)

type policy =
  | Always (* a word is waiting in every cycle: words back to back *)
  | After_idle of int (* a word arrives with probability 1/n in a cycle the port is idle *)
  | Never

type tb =
  { ts : sim
  ; ser : Ser.t
  ; trng : Random.State.t
  ; mutable c : int
  ; mutable en : bool
  ; mutable wcode : int
  ; mutable k : int
  ; mutable osel : int
  ; mutable lo : int
  ; mutable avail : bool
  ; mutable word : int
  ; mutable policy : policy
  ; mutable takes : int
  ; mutable en_prev : bool
  }

let tb_new ?variant ~seed () =
  { ts = make (Trc.circuit ?variant ())
  ; ser = Ser.create ()
  ; trng = Random.State.make [| seed |]
  ; c = 0
  ; en = false
  ; wcode = 0
  ; k = 0
  ; osel = 0
  ; lo = 0
  ; avail = false
  ; word = 0
  ; policy = Always
  ; takes = 0
  ; en_prev = false
  }

let tb_drive t ~rst ~take ~word =
  set t.ts "rst_sync_n" 1 (if rst then 0 else 1);
  set t.ts "trace_en" 1 (b2i t.en);
  set t.ts "trace_w" 2 t.wcode;
  set t.ts "k_trace" 3 t.k;
  set t.ts "osel_uo" 35 t.osel;
  set t.ts "uo_out_lo" 7 t.lo;
  set t.ts "take" 1 (b2i take);
  set t.ts "word" 16 word

(* rst_sync asserted for [n] edges; the next cycle is R (c = 0) and the port is idle (tape §9.6) *)
let tb_reset t n =
  for _ = 1 to n do
    tb_drive t ~rst:true ~take:false ~word:0;
    before t.ts;
    edge t.ts
  done;
  t.c <- 0;
  Ser.clear t.ser;
  t.avail <- false;
  t.en_prev <- false

let tb_step t =
  let c = t.c in
  cyc := c;
  (if not t.avail
   then (
     let arrive =
       match t.policy with
       | Always -> true
       | After_idle n -> Ser.idle t.ser c && Random.State.int t.trng n = 0
       | Never -> false
     in
     if arrive
     then (
       t.avail <- true;
       t.word <- Random.State.int t.trng 0x10000)));
  let mc = interlock ~en:t.en ~wcode:t.wcode ~osel:t.osel in
  let rdy = Ser.ready t.ser c in
  let take = t.avail && mc && rdy in
  tb_drive t ~rst:false ~take ~word:(if t.avail then t.word else Random.State.int t.trng 0x10000);
  before t.ts;
  let tr = Ser.trace t.ser c
  and fr = Ser.frame t.ser c in
  expect "may_consume" (get t.ts "may_consume") (b2i mc);
  expect "ser_ready" (get t.ts "ser_ready") (b2i rdy);
  expect "ser_idle" (get t.ts "ser_idle") (b2i (Ser.idle t.ser c));
  expect "trace" (get t.ts "trace") tr;
  expect "frame" (get t.ts "frame") (b2i fr);
  expect "uo_lo" (get t.ts "uo_lo") (t.lo lor legs ~osel:t.osel ~trace:tr ~frame:fr);
  if Ser.busy t.ser c && t.ser.Ser.w < 4 then cover "TRACE[m] for m >= W checked inside a word";
  if take
  then (
    if Ser.busy t.ser c then cover "take in a word's last cycle (back to back)" else cover "take while idle";
    if t.en && not t.en_prev then cover "take in the cycle TRACE_EN rises";
    cover (Printf.sprintf "word at W=%d" (w_of t.wcode));
    cover (Printf.sprintf "word at k=%d" t.k);
    Ser.take t.ser c ~word:t.word ~wcode:t.wcode ~k:t.k;
    t.avail <- false;
    t.takes <- t.takes + 1);
  t.en_prev <- t.en;
  edge t.ts;
  t.c <- c + 1

let tb_run_takes t n ~limit =
  let goal = t.takes + n in
  while t.takes < goal do
    if t.c > limit then raise (Bound (Printf.sprintf "%s: cycle bound %d reached before %d takes" !where limit n));
    tb_step t
  done

(* FRAME and TRACE[0-3] on pads 0-4 *)
let all_five = 15 lor (16 lsl 5) lor (17 lsl 10) lor (18 lsl 15) lor (19 lsl 20)

(* group framing: W = 1, 2, 4 x k_trace = 0 … 7, back to back and after gaps; reset inside a word *)
let g_framing variant =
  let t = tb_new ?variant ~seed:11 () in
  List.iter
    (fun wcode ->
      for k = 0 to 7 do
        where := Printf.sprintf "framing W=%d k=%d" (w_of wcode) k;
        tb_reset t 2;
        t.en <- true;
        t.wcode <- wcode;
        t.k <- k;
        t.osel <- all_five;
        t.lo <- 0;
        let len = nb_of wcode lsl k in
        let limit = (8 * len) + 400 in
        t.policy <- Always;
        tb_run_takes t 3 ~limit;
        t.policy <- After_idle 3;
        tb_run_takes t 3 ~limit;
        t.policy <- Never;
        while Ser.busy t.ser t.c do
          if t.c > limit then raise (Bound (Printf.sprintf "%s: cycle bound %d reached in the last word" !where limit));
          tb_step t
        done;
        for _ = 1 to 4 do
          tb_step t
        done
      done)
    [ 0; 1; 2 ];
  where := "framing reset inside a word";
  tb_reset t 2;
  t.en <- true;
  t.wcode <- 0;
  t.k <- 3;
  t.osel <- all_five;
  t.policy <- Always;
  tb_run_takes t 1 ~limit:50;
  t.policy <- Never;
  for _ = 1 to 20 do
    tb_step t
  done;
  if Ser.busy t.ser t.c then cover "reset inside a word";
  tb_reset t 1;
  for _ = 1 to 6 do
    tb_step t
  done;
  [ "word at W=1"; "word at W=2"; "word at W=4" ]
  @ List.init 8 (fun k -> Printf.sprintf "word at k=%d" k)
  @ [ "take in a word's last cycle (back to back)"; "take while idle"; "TRACE[m] for m >= W checked inside a word"
    ; "reset inside a word" ]

(* group change: TRACE_EN, TRACE_W and k_trace changed at random cycles, inside words and in their last cycle *)
let g_change variant =
  let t = tb_new ?variant ~seed:12 () in
  where := "change";
  tb_reset t 2;
  t.en <- true;
  t.wcode <- 2;
  t.k <- 1;
  t.osel <- all_five;
  t.policy <- Always;
  while t.c < 60000 do
    let c = t.c in
    let busy = Ser.busy t.ser c
    and last = Ser.last t.ser c in
    let inside = busy && not last in
    let r = Random.State.int t.trng 1000 in
    if r < 25 || (last && r < 333)
    then (
      match Random.State.int t.trng 5 with
      | 0 | 1 ->
        let w' = Random.State.int t.trng 3 in
        if w' <> t.wcode
        then (
          t.wcode <- w';
          if inside then cover "TRACE_W changed inside a word";
          if last then cover "TRACE_W changed in a word's last cycle")
      | 2 | 3 ->
        let k' = if Random.State.int t.trng 8 = 0 then 4 else Random.State.int t.trng 4 in
        if k' <> t.k
        then (
          t.k <- k';
          if inside then cover "k_trace changed inside a word";
          if last then cover "k_trace changed in a word's last cycle")
      | _ ->
        t.en <- not t.en;
        if (not t.en) && inside then cover "TRACE_EN dropped inside a word");
    if r >= 990 then t.policy <- (if t.policy = Always then After_idle 4 else Always);
    tb_step t
  done;
  [ "TRACE_W changed inside a word"; "TRACE_W changed in a word's last cycle"; "k_trace changed inside a word"
  ; "k_trace changed in a word's last cycle"; "TRACE_EN dropped inside a word"; "take in the cycle TRACE_EN rises"
  ; "take in a word's last cycle (back to back)"; "take while idle" ]

(* group interlock: random selects (biased to 15-19, sources on several pads, codes missing), TRACE_EN, TRACE_W *)
let random_osel t =
  let rnd n = Random.State.int t.trng n in
  let pads =
    Array.init 7 (fun _ ->
      let r = rnd 100 in
      if r < 40 then 15 + rnd 5 else if r < 88 then rnd 15 else 20 + rnd 12)
  in
  let req = 15 :: List.init (w_of t.wcode) (fun m -> 16 + m) in
  let place () =
    let order = Array.init 7 (fun k -> k) in
    for k = 6 downto 1 do
      let j = rnd (k + 1) in
      let x = order.(k) in
      order.(k) <- order.(j);
      order.(j) <- x
    done;
    List.iteri (fun i s -> pads.(order.(i)) <- s) req
  in
  (match rnd 3 with
   | 0 -> place ()
   | 1 ->
     place ();
     let miss = List.nth req (rnd (List.length req)) in
     Array.iteri (fun k s -> if s = miss then pads.(k) <- rnd 15) pads
   | _ -> ());
  let v = ref 0 in
  Array.iteri (fun k s -> v := !v lor (s lsl (5 * k))) pads;
  !v

let g_interlock variant =
  let t = tb_new ?variant ~seed:13 () in
  where := "interlock";
  tb_reset t 2;
  t.en <- true;
  t.wcode <- 2;
  t.k <- 0;
  t.policy <- Always;
  t.osel <- random_osel t;
  while t.c < 40000 do
    let rnd n = Random.State.int t.trng n in
    t.lo <- rnd 128;
    if rnd 50 = 0 then t.wcode <- rnd 3;
    if rnd 60 = 0 then t.en <- rnd 10 <> 0;
    if rnd 50 = 0 then t.k <- rnd 2;
    if rnd 8 = 0 then t.osel <- random_osel t;
    let w = w_of t.wcode in
    let mc = interlock ~en:t.en ~wcode:t.wcode ~osel:t.osel in
    let traces_ok = List.for_all (fun m -> has t.osel (16 + m)) (List.init w (fun m -> m)) in
    if mc then cover (Printf.sprintf "may_consume 1 at W=%d" w);
    if t.en && traces_ok && not (has t.osel 15) then cover "TRACE[0 … W-1] selected, FRAME not";
    if mc && not (has t.osel 18 && has t.osel 19) then cover "may_consume 1 without TRACE[2] and TRACE[3] both selected";
    if t.en && w >= 2 && has t.osel 15 && has t.osel 16 && not (has t.osel 17) then
      cover "W >= 2 with FRAME and TRACE[0] selected, TRACE[1] not";
    if (not t.en) && interlock ~en:true ~wcode:t.wcode ~osel:t.osel then cover "TRACE_EN 0 with the mapping complete";
    if Ser.busy t.ser t.c
       && List.exists
            (fun s -> List.length (List.filter (fun k -> sel_of t.osel k = s) [ 0; 1; 2; 3; 4; 5; 6 ]) >= 2)
            [ 15; 16; 17; 18; 19 ]
    then cover "one source on several pads inside a word";
    if List.exists (fun k -> sel_of t.osel k >= 20) [ 0; 1; 2; 3; 4; 5; 6 ] then cover "a pad select 20-31";
    tb_step t
  done;
  [ "may_consume 1 at W=1"; "may_consume 1 at W=2"; "may_consume 1 at W=4"; "TRACE[0 … W-1] selected, FRAME not"
  ; "may_consume 1 without TRACE[2] and TRACE[3] both selected"; "W >= 2 with FRAME and TRACE[0] selected, TRACE[1] not"
  ; "TRACE_EN 0 with the mapping complete"; "one source on several pads inside a word"; "a pad select 20-31" ]

(* ------------------------------------------------------------------------------------------------ *)
(* the pads as a capture device sees them (tape §10.2: FRAME = 1 in beat 0, beats of 2^k cycles, MSB chunk first) *)

type cap =
  { fpads : int list (* the pads with FRAME selected *)
  ; tpads : int array (* tpads.(m) = the pad with TRACE[m], m < W *)
  ; cw : int
  ; ck : int
  ; mutable start : int
  ; mutable cuntil : int
  ; mutable acc : int
  ; mutable bv : int
  ; mutable got : int list (* the words, newest first *)
  }

let cap_new ~fpads ~tpads ~wcode ~k =
  { fpads; tpads; cw = w_of wcode; ck = k; start = 0; cuntil = min_int; acc = 0; bv = 0; got = [] }

(* one cycle of the pads [uo]; true iff a word is on the pads in cycle c *)
let cap_step p ~c uo =
  let fr = List.map (bitv uo) p.fpads in
  let f = List.hd fr in
  if List.exists (fun x -> x <> f) fr then fail "the FRAME pads differ (uo_out 0x%02X)" uo;
  if List.length fr > 1 && f = 1 then cover "FRAME on two pads";
  let tr = ref 0 in
  Array.iteri (fun m pad -> tr := !tr lor (bitv uo pad lsl m)) p.tpads;
  let tr = !tr in
  (if c > p.cuntil
   then
     if f = 1
     then (
       p.start <- c;
       p.cuntil <- c + ((16 / p.cw) lsl p.ck) - 1;
       p.acc <- 0)
     else if tr <> 0
     then fail "TRACE 0x%X on the pads while no word is on them" tr);
  if c <= p.cuntil
  then (
    let off = c - p.start in
    let j = off lsr p.ck in
    if f <> b2i (j = 0) then fail "FRAME %d in beat %d of the word that started in cycle %d" f j p.start;
    if off land mask p.ck = 0
    then (
      p.bv <- tr;
      p.acc <- (p.acc lsl p.cw) lor tr)
    else if tr <> p.bv
    then fail "TRACE 0x%X changed to 0x%X inside beat %d" p.bv tr j;
    if c = p.cuntil
    then (
      p.got <- p.acc :: p.got;
      cover "word captured from the pads"));
  c <= p.cuntil

(* decoded M against [exp] in every cycle from .. upto-1 *)
let check_m ~what (tp : D.tape) ~from ~upto exp =
  let rest = ref (List.rev tp.D.ms)
  and cur = ref (-1)
  and bad = ref 0
  and n = ref 0 in
  for c = from to upto - 1 do
    let rec adv () =
      match !rest with
      | (x, v) :: r when x <= c ->
        cur := v;
        rest := r;
        adv ()
      | _ -> ()
    in
    adv ();
    incr n;
    let want = exp c in
    if !cur <> want
    then (
      incr bad;
      if !bad <= 5 then fail "%s: decoded M(%d) = 0x%04X, the stimulus gives 0x%04X" what c !cur want)
  done;
  Chk.check (!n > 100) "%s: only %d cycles of M compared" what !n;
  if !bad = 0 && !n > 100 then cover (what ^ ": M of every cycle equal")

let decode_one ~what ~p_boots words =
  let tapes, err = D.decode ~cnt_r:0 ~id:test_id ~p_boots (Array.of_list words) in
  (match err with
   | Some e -> fail "%s: decoder: %s" what e
   | None -> ());
  match tapes with
  | [ tp ] ->
    if not tp.D.complete then fail "%s: the tape is not complete (%d words)" what (List.length words);
    Some tp
  | l ->
    fail "%s: %d tapes decoded from %d words, expected 1" what (List.length l) (List.length words);
    None

(* ------------------------------------------------------------------------------------------------ *)
(* group chain: Recorder_port.circuit, trace on, CHAIN_EMPTY and the take timing (tape L1093-1096, L1171-1189)    *)

let g_chain (tv, pv) =
  let s = make (Port.circuit ?variant:pv ?trace_variant:tv ~design_id:test_id ()) in
  ignore (Chk.powerup_fill s.sim ~seed:5 : int * int);
  let sig_cl = internal s "rec_close_left"
  and sig_q = internal s "rec_q"
  and sig_count = internal s "rec_count"
  and sig_nwv = internal s "rec_nwv" in
  let rng = Random.State.make [| 14 |] in
  let limit = 40000 in
  let close_at = 1500 in
  List.iter
    (fun (wcode, k) ->
      where := Printf.sprintf "chain W=%d k=%d" (w_of wcode) k;
      let cfg0 = 1 lor (wcode lsl 1) lor (k lsl 3) lor (4 lsl 6) lor (7 lsl 9) in
      let drive ~rst ~m ~recclose ~c =
        set s "rst_sync_n" 1 (if rst then 0 else 1);
        set s "m" 13 m;
        set s "op_valid" 1 0;
        set s "op_type" 3 0;
        set s "op_addr" 10 0;
        set s "op_data" 16 0;
        set s "uo_out_lo" 7 0;
        set s "uio_out" 8 0;
        set s "uio_oe" 8 0;
        set s "pc" 24 0;
        set s "cnt" 32 c;
        set s "osel_uo" 35 all_five;
        set s "arm" 1 0;
        set s "recclose" 1 (b2i recclose);
        set s "mark" 1 0;
        set s "mark_tag" 16 0;
        set s "reccfg" 1 0;
        set s "reccfg_pair" 9 0;
        set s "rec_cfg0" 12 cfg0;
        set s "rec_cfg1" 9 0;
        set s "rdb_req" 1 0;
        set s "rdb_addr" 9 0
      in
      for _ = 1 to 2 do
        drive ~rst:true ~m:0 ~recclose:false ~c:0;
        before s;
        edge s
      done;
      let p = cap_new ~fpads:[ 0 ] ~tpads:(Array.init (w_of wcode) (fun m -> m + 1)) ~wcode ~k in
      let ms = Array.make limit 0 in
      let m = ref 0
      and nwv_prev = ref 0
      and expect_start = ref (-1)
      and drained = ref 0
      and c = ref 0 in
      while !drained < 8 do
        if !c >= limit then raise (Bound (Printf.sprintf "%s: cycle bound %d reached before the drain" !where limit));
        cyc := !c;
        (if !c >= 2 && !c < close_at
         then (
           let rate = if (!c / 300) mod 3 = 0 then 2 else 40 in
           if Random.State.int rng rate = 0
           then
             if Random.State.int rng 8 = 0
             then m := Random.State.int rng 0x2000
             else m := !m lxor (1 lsl Random.State.int rng 13)));
        ms.(!c) <- !m;
        drive ~rst:false ~m:!m ~recclose:(!c = close_at) ~c:!c;
        before s;
        let busy = cap_step p ~c:!c (get s "uo_lo") in
        let st = get s "rec_state"
        and ce = get s "chain_empty" in
        let cl = read_sig s sig_cl
        and q = read_sig s sig_q
        and count = read_sig s sig_count
        and nwv = read_sig s sig_nwv in
        let started = busy && p.start = !c in
        if !c >= 1 && started <> (!nwv_prev = 1 && nwv = 0)
        then
          fail "a word %s on the pads, NWV %d -> %d (a word's FRAME starts in the cycle after its take, tape L1187)"
            (if started then "starts" else "does not start")
            !nwv_prev nwv;
        if !expect_start = !c && not started
        then fail "no word starts in the cycle after a last beat cycle with NWV = 1 (back to back, tape L1187)";
        if busy && !c = p.cuntil && nwv = 1
        then (
          expect_start := !c + 1;
          cover "NWV 1 in a word's last cycle (back to back)");
        if st = 0 || st = 2
        then (
          let others = cl = 0 && q = 0 && count = 0 && nwv = 0 in
          expect "chain_empty" ce (b2i (others && not busy));
          if others && busy then cover "chain otherwise empty while a word is on the pads";
          if ce = 1 then cover "CHAIN_EMPTY 1")
        else fail "REC_STAT.STATE %d in a STREAM run" st;
        if !c > close_at && st = 2 && ce = 1 then incr drained else drained := 0;
        edge s;
        nwv_prev := nwv;
        incr c
      done;
      match decode_one ~what:!where ~p_boots:[] (List.rev p.got) with
      | Some tp ->
        expect "TAPE_END reason" (opt tp.D.reason) 0;
        check_m ~what:"chain tape" tp ~from:0 ~upto:(opt tp.D.e) (fun x -> ms.(x));
        cover "STREAM tape decoded (chain)"
      | None -> ())
    [ 0, 0; 0, 1; 0, 2; 1, 0; 1, 1; 1, 2; 2, 0; 2, 1; 2, 2 ];
  [ "NWV 1 in a word's last cycle (back to back)"; "chain otherwise empty while a word is on the pads"; "CHAIN_EMPTY 1"
  ; "word captured from the pads"; "STREAM tape decoded (chain)"; "chain tape: M of every cycle equal" ]

(* ------------------------------------------------------------------------------------------------ *)
(* the chip through its pads: an A.2.2 host on ui_in[7:5] / uo_out[7], pins on ui_in[4:0] and uio_in, the trace
   captured from uo_out[6:0] (groups stream, boot, full)                                                         *)

(* isa A.2.2 host timing (as test/rtl/test_host_if.ml): D_spi = 8, SCK high 4, t_CSS 8, t_CSH 4, t_CSW 8; MOSI changes
   when SCK falls; MISO sampled in the cycle SCK rises *)
type sched =
  { len : int
  ; s_cs : int array
  ; s_sck : int array
  ; s_mosi : int array
  ; rises : int array
  }

let schedule ~nbits bytes =
  let d = 8
  and hi = 4
  and css = 8
  and csh = 4
  and csw = 8 in
  let bits = Array.init nbits (fun r -> (List.nth bytes (r / 8) lsr (7 - (r mod 8))) land 1) in
  let rises = Array.init nbits (fun r -> css + (r * d)) in
  let cs_up = if nbits = 0 then css else rises.(nbits - 1) + max csh (hi + 1) in
  let len = cs_up + csw in
  let s_cs = Array.init len (fun x -> if x < cs_up then 0 else 1) in
  let s_sck = Array.make len 0 in
  Array.iter
    (fun r ->
      for x = r to r + hi - 1 do
        s_sck.(x) <- 1
      done)
    rises;
  let s_mosi = Array.make len 0 in
  for x = 0 to cs_up - 1 do
    let r = ref 0 in
    for q = 0 to nbits - 1 do
      if rises.(q) - (d - hi) <= x then r := q
    done;
    if nbits > 0 then s_mosi.(x) <- bits.(!r)
  done;
  { len; s_cs; s_sck; s_mosi; rises }

let bytes_of_bits ~nbits samples =
  List.init (nbits / 8) (fun k ->
    let v = ref 0 in
    for i = 0 to 7 do
      v := (!v lsl 1) lor samples.((8 * k) + i)
    done;
    !v)

let words_of got ~from n =
  List.init n (fun j -> (List.nth got (from + (2 * j)) lsl 8) lor List.nth got (from + 1 + (2 * j)))

let chip_limit = 120000

type cb =
  { cs : sim
  ; crng : Random.State.t
  ; mutable cc : int
  ; mutable low : int
  ; mutable uio : int
  ; pads : int array
  ; mutable frames : (string * int * int) list
  ; mutable ccap : cap option
  ; mutable pins : unit -> unit
  ; mutable watch : int -> unit
  }

let cb_new (tv, pv) =
  let s = make (Chip.circuit_with_id ?trace_variant:tv ?port_variant:pv ~design_id:test_id Chip.Config.sim) in
  ignore (Chk.powerup_fill s.sim ~seed:7 : int * int);
  { cs = s
  ; crng = Random.State.make [| 17 |]
  ; cc = 0
  ; low = 0
  ; uio = 0
  ; pads = Array.make chip_limit 0
  ; frames = []
  ; ccap = None
  ; pins = (fun () -> ())
  ; watch = (fun _ -> ())
  }

let no_pins () = ()
let no_watch (_ : int) = ()

(* one cycle; the pads of this cycle are recorded for M (pads(c) = {uio_in, ui_in[4:0]}); returns MISO *)
let ctick ?(sck = 0) ?(csn = 1) ?(mosi = 0) b =
  if b.cc >= chip_limit then raise (Bound (Printf.sprintf "%s: chip cycle bound %d reached" !where chip_limit));
  cyc := b.cc;
  b.pins ();
  b.pads.(b.cc) <- (b.uio lsl 5) lor b.low;
  set b.cs "ui_in" 8 ((sck lsl 7) lor (csn lsl 6) lor (mosi lsl 5) lor (b.low land 31));
  set b.cs "uio_in" 8 b.uio;
  before b.cs;
  let uo = get b.cs "uo_out" in
  (match b.ccap with
   | Some p -> ignore (cap_step p ~c:b.cc uo : bool)
   | None -> ());
  b.watch uo;
  edge b.cs;
  b.cc <- b.cc + 1;
  bitv uo 7

(* rst_n low for 3 cycles (as test_host_if.ml chip3), then the two release edges: the next cycle is R (c = 0) *)
let creset b =
  set b.cs "rst_n" 1 0;
  for _ = 1 to 3 do
    set b.cs "ui_in" 8 0x40;
    set b.cs "uio_in" 8 0;
    Cyclesim.reset b.cs.sim;
    Cyclesim.cycle_after_clock_edge b.cs.sim
  done;
  set b.cs "rst_n" 1 1;
  for _ = 1 to 2 do
    set b.cs "ui_in" 8 0x40;
    set b.cs "uio_in" 8 0;
    before b.cs;
    edge b.cs
  done;
  b.cc <- 0;
  b.low <- 0;
  b.uio <- 0

let m_exp b c = if c < 2 then 0 else b.pads.(c - 2)

(* a frame of [bytes]; recorded as (what, first cycle, last cycle); returns the MISO bytes *)
let cframe b what bytes =
  let nbits = 8 * List.length bytes in
  let sc = schedule ~nbits bytes in
  let f0 = b.cc in
  let samples = Array.make nbits 0 in
  let ri = ref 0 in
  for x = 0 to sc.len - 1 do
    let miso = ctick b ~sck:sc.s_sck.(x) ~csn:sc.s_cs.(x) ~mosi:sc.s_mosi.(x) in
    if !ri < nbits && sc.rises.(!ri) = x
    then (
      samples.(!ri) <- miso;
      incr ri)
  done;
  b.frames <- (what, f0, b.cc - 1) :: b.frames;
  bytes_of_bits ~nbits samples

let ack b what bytes want =
  let got = cframe b what bytes in
  expect (what ^ ": ACK byte") (List.nth got 1) want

let cread b ra n = words_of (cframe b "READ" ([ 0x02; ra; 0 ] @ List.init (2 * n) (fun _ -> 0))) ~from:3 n

let cidle b n =
  for _ = 1 to n do
    ignore (ctick b : int)
  done

let cidle_until b c =
  while b.cc < c do
    ignore (ctick b : int)
  done

let in_window b what x =
  match List.find_opt (fun (w, _, _) -> w = what) b.frames with
  | Some (_, f0, f1) ->
    if x < f0 || x > f1 then fail "%s: the record's cycle %d is outside the frame (cycles %d … %d)" what x f0 f1
    else cover "record inside its host frame"
  | None -> fail "no frame %s" what

(* READ REC_STAT (0x42) until [stop] or the cycle bound *)
let poll_stat b ~stop ~limit =
  let rec go () =
    let st = List.hd (cread b 0x42 1) in
    if stop st
    then st
    else if b.cc > limit
    then (
      fail "REC_STAT 0x%X when the cycle bound %d was reached" st limit;
      st)
    else go ()
  in
  go ()

let flip_one b =
  let j = Random.State.int b.crng 13 in
  if j < 5 then b.low <- b.low lxor (1 lsl j) else b.uio <- b.uio lxor (1 lsl (j - 5))

(* pin activity: on average one change in [rate] cycles; 2 in 10 flip uio[1:0] = M[6:5] together (the pair below) *)
let pins_random b ~rate () =
  if Random.State.int b.crng rate = 0
  then (
    match Random.State.int b.crng 10 with
    | 0 | 1 -> b.uio <- b.uio lxor 3
    | 2 ->
      b.low <- Random.State.int b.crng 32;
      b.uio <- Random.State.int b.crng 256
    | _ -> flip_one b)

let hi x = (x lsr 8) land 0xFF
let lo x = x land 0xFF

(* REC_CFG0 (isa A.10.3): [0] TRACE_EN, [2:1] TRACE_W, [5:3] k_trace, [8:6] P_STREAM − 8, [11:9] P_BOOT − 8 *)
let cfg0_stream = 0x010D (* TRACE_EN, W = 4, k_trace 1, P_STREAM 12, P_BOOT 8 *)
let cfg1_pair = 0x00CB (* REC_CFG1: PAIR_EN, PAIR_A = 5, PAIR_B = 6 *)
let pair_setting = 0x256 (* tape §5.7: [9] PEN, [7:4] a, [3:0] b *)
let osel_a = 0x460F (* uo_out[0] FRAME, [1] TRACE[0], [2] TRACE[1] *)
let osel_b = 0x0272 (* uo_out[3] TRACE[2], [4] TRACE[3], [5] 0 *)

let check_ops b (tp : D.tape) want =
  let ops = List.rev tp.D.ops in
  expect "number of HOST_OP records" (List.length ops) (List.length want);
  List.iteri
    (fun i (what, (t, a, d)) ->
      match List.nth_opt ops i with
      | Some (x, (t', a', d')) ->
        expect (what ^ ": HOST_OP type") t' t;
        expect (what ^ ": HOST_OP addr") a' a;
        expect (what ^ ": HOST_OP data") d' d;
        in_window b what x
      | None -> ())
    want

(* the STREAM tape of groups stream and boot *)
let stream_phase b =
  where := "stream";
  creset b;
  b.ccap <- Some (cap_new ~fpads:[ 0 ] ~tpads:[| 1; 2; 3; 4 |] ~wcode:2 ~k:1);
  b.pins <- pins_random b ~rate:24;
  ack b "RECCFG" [ 0x05; hi cfg0_stream; lo cfg0_stream; 0; 0 ] 0xFA;
  cidle_until b 360;
  ack b "WCFG OSEL_UO_A" [ 0x23; 0x00; hi osel_a; lo osel_a ] 0xDC;
  ack b "WCFG OSEL_UO_B" [ 0x23; 0x01; hi osel_b; lo osel_b ] 0xDC;
  cidle b 150;
  ack b "RECCFG pair" [ 0x05; hi cfg0_stream; lo cfg0_stream; hi cfg1_pair; lo cfg1_pair ] 0xFA;
  cidle b 150;
  ack b "MARK" [ 0x07; 0xBE; 0xEF ] 0xF8;
  b.pins <- no_pins;
  cidle b 2200;
  flip_one b;
  b.pins <- pins_random b ~rate:24;
  cidle_until b 4300;
  ack b "WCFG OSEL_UO_C" [ 0x23; 0x02; 0x00; 0x00 ] 0xDC;
  cidle b 100;
  ack b "RECCLOSE" [ 0x08; 0x00 ] 0xF7;
  b.pins <- no_pins;
  let st = poll_stat b ~stop:(fun st -> st land 8 <> 0) ~limit:20000 in
  expect "REC_STAT after the STREAM drain" st 0xA;
  (match cread b 0x38 2 with
   | [ h; l ] ->
     expect "READ 0x38 (design ID high)" h (test_id lsr 16);
     expect "READ 0x39 (design ID low)" l (test_id land 0xFFFF)
   | _ -> fail "READ 0x38: not 2 words");
  let words =
    match b.ccap with
    | Some p -> List.rev p.got
    | None -> []
  in
  match decode_one ~what:"STREAM tape" ~p_boots:[] words with
  | Some tp ->
    expect "STREAM tape: BOOT" (b2i tp.D.boot) 0;
    expect "STREAM tape: TAPE_END reason" (opt tp.D.reason) 0;
    if tp.D.forced = None then fail "STREAM tape: no forced CHECKPOINT";
    let e = opt tp.D.e in
    in_window b "RECCLOSE" e;
    check_m ~what:"STREAM tape" tp ~from:0 ~upto:e (m_exp b);
    check_ops b tp
      [ "WCFG OSEL_UO_A", (1, 0x300, osel_a); "WCFG OSEL_UO_B", (1, 0x301, osel_b); "WCFG OSEL_UO_C", (1, 0x302, 0) ];
    (match List.rev tp.D.marks with
     | [ (x, tag) ] ->
       expect "MARK tag" tag 0xBEEF;
       in_window b "MARK" x
     | l -> fail "STREAM tape: %d MARK records, expected 1" (List.length l));
    (match List.rev tp.D.pairs with
     | [ (x, setting) ] ->
       expect "PAIR setting" setting pair_setting;
       in_window b "RECCFG pair" x;
       for c = 3 to e - 1 do
         if m_exp b c lxor m_exp b (c - 1) = 0x60
         then cover (if c > x then "pair flip after the PAIR record (SHORT_PIN 13)" else "pair flip before the PAIR record")
       done
     | l -> fail "STREAM tape: %d PAIR records, expected 1" (List.length l));
    if tp.D.cps <> [] then cover "scheduled CHECKPOINT in the STREAM tape";
    let rec gaps = function
      | (x2, _) :: ((x1, _) :: _ as r) ->
        if x2 - x1 > 2047 then cover "pin record more than 2047 cycles after the previous one";
        gaps r
      | _ -> ()
    in
    gaps tp.D.ms;
    cover "STREAM tape decoded"
  | None -> ()

let stream_required =
  [ "STREAM tape decoded"; "STREAM tape: M of every cycle equal"; "scheduled CHECKPOINT in the STREAM tape"
  ; "pin record more than 2047 cycles after the previous one"; "pair flip after the PAIR record (SHORT_PIN 13)"
  ; "pair flip before the PAIR record"; "word captured from the pads"; "record inside its host frame" ]

let g_stream v =
  let b = cb_new v in
  stream_phase b;
  stream_required

(* group boot: after the drained STREAM tape, ARM, pins, RECCLOSE, REC_WCNT, RDBOOT from address 0 *)
let g_boot v =
  let b = cb_new v in
  stream_phase b;
  where := "boot";
  b.watch <-
    (fun uo ->
      if uo land 0x7F <> 0 then fail "uo_out[6:0] = 0x%02X from the ARM on (no word on the trace port outside STREAM)" (uo land 0x7F));
  ack b "ARM" [ 0x06; 0x00 ] 0xF9;
  b.pins <- pins_random b ~rate:32;
  cidle b 1200;
  ack b "RECCLOSE BOOT" [ 0x08; 0x00 ] 0xF7;
  b.pins <- no_pins;
  let st = poll_stat b ~stop:(fun st -> st land 8 <> 0) ~limit:(b.cc + 4000) in
  expect "REC_STAT after RECCLOSE in BOOT" st 0xB;
  let n = List.hd (cread b 0x43 1) in
  if n < 9 || n > 300
  then fail "REC_WCNT %d (a BOOT tape of this run has 9 … 300 words)" n
  else (
    let got = cframe b "RDBOOT" ([ 0x03; 0x00; 0x00; 0x00 ] @ List.init (2 * (n + 2)) (fun _ -> 0)) in
    expect "RDBOOT: ACK byte" (List.nth got 1) 0xFC;
    let ws = words_of got ~from:4 (n + 2) in
    expect "RDBOOT word REC_WCNT" (List.nth ws n) 0;
    expect "RDBOOT word REC_WCNT + 1" (List.nth ws (n + 1)) 0;
    let words = List.filteri (fun i _ -> i < n) ws in
    match decode_one ~what:"BOOT tape" ~p_boots:[ 8 ] words with
    | Some tp ->
      expect "BOOT tape: BOOT" (b2i tp.D.boot) 1;
      expect "BOOT tape: ARM pair setting" tp.D.arm_pair pair_setting;
      expect "BOOT tape: TAPE_END reason" (opt tp.D.reason) 0;
      if tp.D.forced = None then fail "BOOT tape: no forced CHECKPOINT";
      let bo = tp.D.origin
      and e = opt tp.D.e in
      in_window b "ARM" bo;
      in_window b "RECCLOSE BOOT" e;
      expect "BOOT tape: M(b-2)" tp.D.hist2 (m_exp b (bo - 2));
      expect "BOOT tape: M(b-1)" tp.D.hist1 (m_exp b (bo - 1));
      check_m ~what:"BOOT tape" tp ~from:bo ~upto:e (m_exp b);
      if tp.D.cps <> [] then cover "scheduled CHECKPOINT in the BOOT tape";
      cover "BOOT tape decoded"
    | None -> ());
  stream_required @ [ "BOOT tape decoded"; "BOOT tape: M of every cycle equal"; "scheduled CHECKPOINT in the BOOT tape" ]

(* group full: TRACE_EN = 1 with FRAME unmapped, the chain fills, OVERFLOW; FRAME mapped on two pads drains it *)
let cfg0_full = 0x0F01 (* TRACE_EN, W = 1, k_trace 0, P_STREAM 12, P_BOOT 15 *)
let osel_a_t0 = 0x0010 (* uo_out[0] TRACE[0], FRAME nowhere *)
let osel_a_remap = 0x3DF0 (* uo_out[0] TRACE[0], [1] FRAME, [2] FRAME *)

let g_full v =
  let b = cb_new v in
  where := "full";
  creset b;
  ack b "RECCFG" [ 0x05; hi cfg0_full; lo cfg0_full; 0; 0 ] 0xFA;
  cidle_until b 360;
  ack b "WCFG OSEL_UO_A" [ 0x23; 0x00; hi osel_a_t0; lo osel_a_t0 ] 0xDC;
  b.watch <-
    (fun uo ->
      if uo land 0x7F <> 0 then fail "uo_out[6:0] = 0x%02X with FRAME unmapped (the port must not consume, tape §10.4)" (uo land 0x7F));
  b.pins <- (fun () -> flip_one b);
  let fill0 = b.cc in
  let st = poll_stat b ~stop:(fun st -> st land 4 <> 0) ~limit:(fill0 + 6000) in
  expect "REC_STAT after the overflow" st 0x6;
  b.pins <- no_pins;
  b.watch <- no_watch;
  b.ccap <- Some (cap_new ~fpads:[ 1; 2 ] ~tpads:[| 0 |] ~wcode:0 ~k:0);
  ack b "WCFG OSEL_UO_A remap" [ 0x23; 0x00; hi osel_a_remap; lo osel_a_remap ] 0xDC;
  let st = poll_stat b ~stop:(fun st -> st land 8 <> 0) ~limit:(b.cc + 12000) in
  expect "REC_STAT after the drain" st 0xE;
  let words =
    match b.ccap with
    | Some p -> List.rev p.got
    | None -> []
  in
  (match decode_one ~what:"full STREAM tape" ~p_boots:[] words with
   | Some tp ->
     expect "full STREAM tape: TAPE_END reason" (opt tp.D.reason) 1;
     if tp.D.forced = None then fail "full STREAM tape: no forced CHECKPOINT";
     (match tp.D.c_o with
      | Some x ->
        if x <= fill0 then fail "OVERFLOW at cycle %d, before the pins started (%d)" x fill0;
        expect "TAPE_END cycle (interval 0 after OVERFLOW)" (opt tp.D.e) x;
        check_m ~what:"full STREAM tape" tp ~from:0 ~upto:x (m_exp b);
        cover "OVERFLOW decoded"
      | None -> fail "full STREAM tape: no OVERFLOW record");
     check_ops b tp [ "WCFG OSEL_UO_A", (1, 0x300, osel_a_t0) ]
   | None -> ());
  [ "OVERFLOW decoded"; "FRAME on two pads"; "full STREAM tape: M of every cycle equal"; "word captured from the pads" ]

(* ------------------------------------------------------------------------------------------------ *)
(* W7-R3 (role 甲, 2026-12-13): the beat grid of the trace port, written from tape §10.1 L1268 (one beat lasts
   2^k_trace cycles), §10.2 L1281-1283 (FRAME in beat 0; idle TRACE = FRAME = 0; "each TRACE and FRAME pad changes at
   most once per beat"), §9.3 L1189-1190 (back-to-back words follow with no idle cycle) and isa L485, L8934 (adjacent
   edges at least 2 cycles apart), before the fix of docs/plans/w7-r3/ (red on the pin cd8edb4b).
   Checks, at W = 1, 2, 4 and k_trace = 1, 2, 3 (silicon settings, L1269):
   [grid]    on every TRACE/FRAME pad two adjacent edges are a multiple of 2^k cycles apart (hence >= 2^k >= 2), and
             the same holds for adjacent edges of the five trace pads taken together (one beat grid for all lines);
   [frames]  the capture device of tape §10.2 (cap_step: FRAME = 1 in beat 0 only, TRACE stable inside a beat, TRACE 0
             while idle) gets every word, in order, none lost, none added; TRACE[m] for m >= W stays 0 (RD-38);
   [latency] a word waiting in the last cycle of the previous word starts in the next cycle (L1189-1190); a word
             that arrives while the port is idle starts at the latest 2^k cycles after its arrival cycle (the next
             beat boundary).                                                                                    *)

let edge_check ~what ~k ~last ~c v prev =
  if v <> prev
  then (
    (match !last with
     | Some e ->
       let d = c - e in
       if d < 1 lsl k || d land mask k <> 0
       then fail "%s: edge in cycle %d is %d cycles after the previous edge (cycle %d); beats are %d cycles (tape L1268, L1283)" what c d e (1 lsl k)
       else cover (Printf.sprintf "edge distance checked at k=%d" k)
     | None -> ());
    last := Some c)

(* the edge watch of the five trace pads 0-4 (FRAME on 0, TRACE[m] on m + 1) *)
type ew =
  { ek : int
  ; ew : int
  ; elast : int option ref array
  ; eany : int option ref
  ; mutable eprev : int
  }

let ew_new ~wcode ~k = { ek = k; ew = w_of wcode; elast = Array.init 5 (fun _ -> ref None); eany = ref None; eprev = 0 }

let ew_step e ~c uo =
  let uo = uo land 31 in
  for p = 0 to 4 do
    edge_check ~what:(Printf.sprintf "pad %d" p) ~k:e.ek ~last:e.elast.(p) ~c (bitv uo p) (bitv e.eprev p)
  done;
  edge_check ~what:"pads 0-4 together" ~k:e.ek ~last:e.eany ~c uo e.eprev;
  for m = e.ew to 3 do
    if bitv uo (m + 1) <> 0 then fail "TRACE[%d] = 1 at W = %d (RD-38)" m e.ew
  done;
  e.eprev <- uo

(* group beat: Recorder_trace.circuit; the bench plays the recorder (take = NWV AND may_consume AND ser_ready of the
   port, tape L1181-1183), words arrive at every phase relative to the end of the previous word *)
let g_beat variant =
  let ts = make (Trc.circuit ?variant ()) in
  let rng = Random.State.make [| 21 |] in
  List.iter
    (fun wcode ->
      List.iter
        (fun k ->
          where := Printf.sprintf "beat W=%d k=%d" (w_of wcode) k;
          let len = nb_of wcode lsl k in
          let drive ~rst ~take ~word =
            set ts "rst_sync_n" 1 (if rst then 0 else 1);
            set ts "trace_en" 1 1;
            set ts "trace_w" 2 wcode;
            set ts "k_trace" 3 k;
            set ts "osel_uo" 35 all_five;
            set ts "uo_out_lo" 7 0;
            set ts "take" 1 (b2i take);
            set ts "word" 16 word
          in
          for _ = 1 to 2 do
            drive ~rst:true ~take:false ~word:0;
            before ts;
            edge ts
          done;
          let p = cap_new ~fpads:[ 0 ] ~tpads:(Array.init (w_of wcode) (fun m -> m + 1)) ~wcode ~k in
          let e = ew_new ~wcode ~k in
          let waiting = Queue.create () (* (word, arrival cycle), not yet taken *)
          and started = Queue.create () (* arrival cycles of the words taken, not yet on the pads *)
          and sent = ref [] (* every word given to the port, newest first *)
          and prev_end = ref min_int
          and c = ref 0 in
          let limit = ref 0 in
          let arrive () =
            let w = Random.State.int rng 0x10000 in
            Queue.add (w, !c) waiting;
            sent := w :: !sent
          in
          let step () =
            if !c > !limit then raise (Bound (Printf.sprintf "%s: cycle bound %d reached" !where !limit));
            cyc := !c;
            let head = Queue.peek_opt waiting in
            let word = match head with Some (w, _) -> w | None -> Random.State.int rng 0x10000 in
            drive ~rst:false ~take:false ~word;
            before ts;
            let take = head <> None && get ts "may_consume" = 1 && get ts "ser_ready" = 1 in
            if take
            then (
              drive ~rst:false ~take:true ~word;
              before ts;
              let _, a = Queue.pop waiting in
              Queue.add a started);
            let uo = get ts "uo_lo" in
            let busy = cap_step p ~c:!c uo in
            ew_step e ~c:!c uo;
            if busy && p.start = !c
            then (
              match Queue.take_opt started with
              | None -> fail "a word starts on the pads with no word taken"
              | Some a ->
                if a <= !prev_end
                then (
                  if !c <> !prev_end + 1
                  then fail "a word waiting since cycle %d starts in cycle %d, not back to back after the word that ended in cycle %d (tape L1189-1190)" a !c !prev_end
                  else cover "back to back")
                else if !c > a + (1 lsl k)
                then fail "a word that arrived in cycle %d (port idle) starts only in cycle %d, more than one beat (%d cycles) later" a !c (1 lsl k)
                else (
                  cover "start after idle";
                  if a = !prev_end + 1 then cover "arrival in the first idle cycle";
                  if a = !prev_end + 2 then cover "arrival 1 cycle after the port went idle";
                  if a > !prev_end + 2 && a <= !prev_end + (1 lsl k) then cover "arrival later inside the first idle beat"));
            if busy && !c = p.cuntil then prev_end := !c;
            edge ts;
            incr c
          in
          let idle () = !c > p.cuntil && Queue.is_empty waiting && Queue.is_empty started in
          let run_until f =
            while not (f ()) do
              step ()
            done
          in
          (* phases: word A, then word B arriving in cycle e + d, e = A's last cycle, d = -2 … 2·2^k + 2 *)
          limit := 400 * len * (2 * (1 lsl k) + 6);
          for d = -2 to (2 lsl k) + 2 do
            run_until idle;
            for _ = 1 to Random.State.int rng (3 lsl k) do
              step ()
            done;
            arrive ();
            run_until (fun () -> Queue.is_empty waiting && Queue.is_empty started);
            let ea = p.cuntil in
            run_until (fun () -> !c >= ea + d);
            arrive ();
            if d = 1 then cover (Printf.sprintf "phase sweep at W=%d k=%d" (w_of wcode) k)
          done;
          (* random arrivals: single words after random gaps and bursts of 2-4 words *)
          for _ = 1 to 120 do
            run_until (fun () -> Queue.is_empty waiting);
            for _ = 1 to Random.State.int rng (2 * len) do
              step ()
            done;
            for _ = 1 to (if Random.State.int rng 4 = 0 then 2 + Random.State.int rng 3 else 1) do
              arrive ()
            done
          done;
          run_until idle;
          for _ = 1 to 2 * len do
            step ()
          done;
          let got = List.rev p.got
          and want = List.rev !sent in
          expect "number of words captured" (List.length got) (List.length want);
          List.iteri
            (fun i w ->
              match List.nth_opt got i with
              | Some g -> if g <> w then fail "word %d captured 0x%04X, sent 0x%04X" i g w
              | None -> ())
            want)
        [ 1; 2; 3 ])
    [ 0; 1; 2 ];
  [ "back to back"; "start after idle"; "arrival in the first idle cycle"; "arrival 1 cycle after the port went idle"
  ; "arrival later inside the first idle beat"; "word captured from the pads"; "edge distance checked at k=1"
  ; "edge distance checked at k=2"; "edge distance checked at k=3" ]
  @ List.concat_map
      (fun w -> List.map (fun k -> Printf.sprintf "phase sweep at W=%d k=%d" w k) [ 1; 2; 3 ])
      [ 1; 2; 4 ]

(* group beatchip: the chip through its pads (as group stream), W = 1, 2, 4 x k_trace = 1, 2, 3, pin activity in
   bursts (words back to back) and calm phases (the port goes idle and words arrive at random phases); [grid] and
   RD-38 on uo_out[4:0] in every cycle, the captured words decode to one STREAM tape with M of every cycle *)
let g_beatchip v =
  let b = cb_new v in
  let nwv = internal b.cs "rec_nwv" in
  List.iter
    (fun (wcode, k) ->
      where := Printf.sprintf "beatchip W=%d k=%d" (w_of wcode) k;
      creset b;
      b.frames <- [];
      let len = nb_of wcode lsl k in
      let cfg0 = 1 lor (wcode lsl 1) lor (k lsl 3) lor (4 lsl 6) in
      let p = cap_new ~fpads:[ 0 ] ~tpads:(Array.init (w_of wcode) (fun m -> m + 1)) ~wcode ~k in
      b.ccap <- Some p;
      let e = ew_new ~wcode ~k in
      let prev_end = ref min_int in
      b.watch <-
        (fun uo ->
          let c = b.cc in
          ew_step e ~c uo;
          if c > p.cuntil && c > !prev_end && c < !prev_end + (1 lsl k) && read_sig b.cs nwv = 1
          then cover "NWV 1 in an idle cycle less than one beat after a word ended (chip)";
          if c <= p.cuntil && c = p.start && c = !prev_end + 1 then cover "back to back (chip)";
          if c <= p.cuntil && c = p.start && c > !prev_end + 1 && !prev_end > 0 then cover "start after idle (chip)";
          if c = p.cuntil then prev_end := c);
      b.pins
      <- (fun () ->
           if (b.cc / (8 * len)) mod 3 = 0
           then pins_random b ~rate:(2 * len) ()
           else pins_random b ~rate:(16 * len) ());
      ack b "RECCFG" [ 0x05; hi cfg0; lo cfg0; 0; 0 ] 0xFA;
      cidle_until b 360;
      ack b "WCFG OSEL_UO_A" [ 0x23; 0x00; hi osel_a; lo osel_a ] 0xDC;
      ack b "WCFG OSEL_UO_B" [ 0x23; 0x01; hi osel_b; lo osel_b ] 0xDC;
      cidle_until b (max 3000 (40 * len));
      ack b "RECCLOSE" [ 0x08; 0x00 ] 0xF7;
      b.pins <- no_pins;
      let st = poll_stat b ~stop:(fun st -> st land 8 <> 0) ~limit:(b.cc + (600 * len) + 4000) in
      expect "REC_STAT after the STREAM drain" st 0xA;
      b.watch <- no_watch;
      b.ccap <- None;
      match decode_one ~what:!where ~p_boots:[] (List.rev p.got) with
      | Some tp ->
        expect "TAPE_END reason" (opt tp.D.reason) 0;
        check_m ~what:"beatchip tape" tp ~from:0 ~upto:(opt tp.D.e) (m_exp b);
        cover "STREAM tape decoded (beatchip)"
      | None -> ())
    [ 0, 1; 0, 2; 0, 3; 1, 1; 1, 2; 1, 3; 2, 1; 2, 2; 2, 3 ];
  [ "NWV 1 in an idle cycle less than one beat after a word ended (chip)"; "back to back (chip)"
  ; "start after idle (chip)"; "edge distance checked at k=1"; "edge distance checked at k=2"
  ; "edge distance checked at k=3"; "STREAM tape decoded (beatchip)"; "beatchip tape: M of every cycle equal" ]

(* ------------------------------------------------------------------------------------------------ *)

type variant =
  | Tv of Trc.Variant.t
  | Pv of Port.Variant.t

let planted =
  List.map (fun (n, x) -> n, Tv x) Trc.Variant.planted @ List.map (fun (n, x) -> n, Pv x) Port.Variant.planted

let trace_only g v =
  match v with
  | None -> g None
  | Some (Tv x) -> g (Some x)
  | Some (Pv _) -> invalid_arg "trace_only"

let both g v =
  match v with
  | None -> g (None, None)
  | Some (Tv x) -> g (Some x, None)
  | Some (Pv x) -> g (None, Some x)

(* name, trace-only, group *)
let groups =
  [ "framing", true, trace_only g_framing
  ; "change", true, trace_only g_change
  ; "interlock", true, trace_only g_interlock
  ; "chain", false, both g_chain
  ; "stream", false, both g_stream
  ; "boot", false, both g_boot
  ; "full", false, both g_full
  ; "beat", true, trace_only g_beat
  ; "beatchip", false, both g_beatchip ]

let () =
  let usage () =
    Printf.eprintf "usage: %s GROUP [good|VARIANT]\n  GROUP = %s\n  VARIANT = %s\n" Sys.argv.(0)
      (String.concat " " (List.map (fun (n, _, _) -> n) groups))
      (String.concat " " (List.map fst planted));
    exit 2
  in
  let g, v =
    match Sys.argv with
    | [| _; g |] | [| _; g; "good" |] -> g, None
    | [| _; g; v |] -> g, Some v
    | _ -> usage ()
  in
  let trace_only, f =
    match List.find_opt (fun (n, _, _) -> n = g) groups with
    | Some (_, t, f) -> t, f
    | None -> usage ()
  in
  let variant =
    match v with
    | None -> None
    | Some v ->
      (match List.assoc_opt v planted with
       | Some (Pv _) when trace_only -> usage ()
       | Some x -> Some x
       | None -> usage ())
  in
  Chk.start
    (Printf.sprintf "test_trace %s %s" g
       (match v with
        | Some v -> v
        | None -> "good"));
  let required = ref [] in
  Chk.guard g (fun () -> required := f variant);
  (* a group stopped by an exception (a failed assertion already) returns no coverage list *)
  List.iter (fun name -> Chk.covered name (cover_count name)) !required;
  Chk.finish ()
