(* W7-F4 T7-B (role 壬, 2026-12-12; test/formal/props/t7.md T7-B; tape:393, 423-424, 699; DISPATCH W7-69 (2)).
   The RTL encoder is the product chip (Chip.circuit, Cyclesim stand-ins, design ID Design_id.value) driven through its
   pads: an isa A.2.2 host on ui_in[7:5] / uo_out[7], random pins on ui_in[4:0] and uio_in. The trace words are taken
   from the trace pads as a capture device sees them (tape §10.2). Per cycle c from R the bench writes the M and the
   OP the recorder received (chip_m; host_if's OP-bus registers hif_op_*, isa A.8), read before the clock edge of c
   (values of cycle c). The comparison is done by the OCaml decoder (ditto, a black box); this file only drives and
   dumps. The simulation helpers, the A.2.2 frame schedule and the pad capture are copied from
   test/rtl/recorder/test_trace.ml (W6-A2) and test/rtl/recorder/chk.ml, this directory being its own dune scope.
   usage: t7_bench.exe OUTDIR NSTREAM   (writes OUTDIR/<run>.words .ref .frames; prints one line per run)
   Runs: s01 … sNN (STREAM: RECCFG, trace mapped, random pins and host frames, a PAIR, a MARK, a quiet gap > 2048,
   a P_STREAM change before the first checkpoint, closed by RECCLOSE at least 4102 cycles after R) and full (the
   chain fills with FRAME unmapped, OVERFLOW after the first checkpoint, then FRAME mapped and the chain drained). *)
open Hardcaml
module Chip = Protoemu_rtl.Chip

let mask w = (1 lsl w) - 1
let bitv v k = (v lsr k) land 1

exception Bench of string

let err fmt = Printf.ksprintf (fun s -> raise (Bench s)) fmt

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

let matches ~name n =
  n = name
  || (String.length n > String.length name
      && String.sub n (String.length n - String.length name - 1) (String.length name + 1) = "$" ^ name)

let find sim name =
  List.filter
    (fun (s : Cyclesim.Traced.internal_signal) -> List.exists (matches ~name) s.mangled_names)
    (Cyclesim.traced sim).Cyclesim.Traced.internal_signals

let ends_with ~suffix n =
  String.length n >= String.length suffix
  && String.sub n (String.length n - String.length suffix) (String.length suffix) = suffix

let find_suffix sim suffix =
  List.filter
    (fun (s : Cyclesim.Traced.internal_signal) -> List.exists (ends_with ~suffix) s.mangled_names)
    (Cyclesim.traced sim).Cyclesim.Traced.internal_signals

let powerup_fill sim ~seed =
  let rng = Random.State.make [| seed |] in
  let mems = List.filter_map (Cyclesim.lookup_mem sim) (find_suffix sim "_standin_mem") in
  let regs = List.filter_map (Cyclesim.lookup_reg sim) (find_suffix sim "_standin_dout") in
  List.iter
    (fun m ->
      for a = 0 to Cyclesim.Memory.memory_size m - 1 do
        Cyclesim.Memory.of_int m ~address:a (Random.State.int rng 0x10000)
      done)
    mems;
  List.iter (fun r -> Cyclesim.Reg.of_int r (Random.State.int rng 0x10000)) regs;
  Cyclesim.cycle_after_clock_edge sim

let internal s name =
  match find s.sim name with
  | [ x ] -> x
  | l -> failwith (Printf.sprintf "%d internal signals named %s, expected 1" (List.length l) name)

let read_sig s (x : Cyclesim.Traced.internal_signal) =
  match Cyclesim.lookup_node s.sim x with
  | Some n -> Cyclesim.Node.to_int n
  | None ->
    (match Cyclesim.lookup_reg s.sim x with
     | Some r -> Cyclesim.Reg.to_int r
     | None -> failwith ("cannot read " ^ String.concat "," x.mangled_names))

(* the pads as a capture device sees them (tape §10.2; test_trace.ml cap) *)
type cap =
  { fpads : int list
  ; tpads : int array
  ; cw : int
  ; ck : int
  ; mutable start : int
  ; mutable cuntil : int
  ; mutable acc : int
  ; mutable bv : int
  ; mutable got : int list
  }

let w_of code = if code = 0 then 1 else if code = 1 then 2 else 4

let cap_new ~fpads ~tpads ~wcode ~k =
  { fpads; tpads; cw = w_of wcode; ck = k; start = 0; cuntil = min_int; acc = 0; bv = 0; got = [] }

let cap_step p ~c uo =
  let fr = List.map (bitv uo) p.fpads in
  let f = List.hd fr in
  if List.exists (fun x -> x <> f) fr then err "cycle %d: the FRAME pads differ (uo_out 0x%02X)" c uo;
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
     then err "cycle %d: TRACE 0x%X on the pads while no word is on them" c tr);
  if c <= p.cuntil
  then (
    let off = c - p.start in
    let j = off lsr p.ck in
    if f <> (if j = 0 then 1 else 0) then err "cycle %d: FRAME %d in beat %d" c f j;
    if off land mask p.ck = 0
    then (
      p.bv <- tr;
      p.acc <- (p.acc lsl p.cw) lor tr)
    else if tr <> p.bv
    then err "cycle %d: TRACE changed inside a beat" c;
    if c = p.cuntil then p.got <- p.acc :: p.got)

(* isa A.2.2 host timing (test_trace.ml schedule): D_spi = 8, SCK high 4, t_CSS 8, t_CSH 4, t_CSW 8 *)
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

let chip_limit = 80000

type cb =
  { cs : sim
  ; rng : Random.State.t
  ; mutable cc : int
  ; mutable low : int
  ; mutable uio : int
  ; mutable frames : (string * int * int) list
  ; mutable ccap : cap option
  ; mutable pins : unit -> unit
  ; mutable watch : int -> unit
  ; refb : Buffer.t
  ; sm : Cyclesim.Traced.internal_signal
  ; sv : Cyclesim.Traced.internal_signal
  ; st : Cyclesim.Traced.internal_signal
  ; sa : Cyclesim.Traced.internal_signal
  ; sd : Cyclesim.Traced.internal_signal
  }

let cb_new ?rec_variant seed =
  let s = make (Chip.circuit ?rec_variant Chip.Config.sim) in
  powerup_fill s.sim ~seed:(seed + 7);
  { cs = s
  ; rng = Random.State.make [| seed |]
  ; cc = 0
  ; low = 0
  ; uio = 0
  ; frames = []
  ; ccap = None
  ; pins = (fun () -> ())
  ; watch = (fun _ -> ())
  ; refb = Buffer.create (1 lsl 20)
  ; sm = internal s "chip_m"
  ; sv = internal s "hif_op_valid"
  ; st = internal s "hif_op_type"
  ; sa = internal s "hif_op_addr"
  ; sd = internal s "hif_op_data"
  }

let no_pins () = ()

(* one cycle from R: the pads, then M and OP of this cycle (before the edge) into the reference; returns MISO *)
let ctick ?(sck = 0) ?(csn = 1) ?(mosi = 0) b =
  if b.cc >= chip_limit then err "chip cycle bound %d reached" chip_limit;
  b.pins ();
  set b.cs "ui_in" 8 ((sck lsl 7) lor (csn lsl 6) lor (mosi lsl 5) lor (b.low land 31));
  set b.cs "uio_in" 8 b.uio;
  before b.cs;
  let uo = get b.cs "uo_out" in
  Printf.bprintf b.refb "%d %04X %d %d %03X %04X\n" b.cc (read_sig b.cs b.sm) (read_sig b.cs b.sv)
    (read_sig b.cs b.st) (read_sig b.cs b.sa) (read_sig b.cs b.sd);
  (match b.ccap with
   | Some p -> cap_step p ~c:b.cc uo
   | None -> ());
  b.watch uo;
  edge b.cs;
  b.cc <- b.cc + 1;
  bitv uo 7

(* rst_n low for 3 cycles, then the two release edges: the next cycle is R (c = 0) (test_trace.ml creset) *)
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

(* [tog > 0]: the pair pins uio[1:0] (M[6:5]) toggle together in the cycles r-1 … r+4 around the frame's last rising
   SCK edge r, so that a pair flip of M (pads two cycles later, isa §9.4) falls into the cycle of the frame's action point
   (its detection cycle, isa A.3.3; tape §5.4: the pin record of a RECCFG cycle uses the old pair). Six cycles only: one
   pair flip per cycle for longer outruns the transport (run w7f4-r2t7c: 30 cycles of LONG_PIN overflowed the chain) *)
let cframe ?(tog = 0) b what bytes =
  let nbits = 8 * List.length bytes in
  let sc = schedule ~nbits bytes in
  let f0 = b.cc in
  let samples = Array.make nbits 0 in
  let ri = ref 0 in
  for x = 0 to sc.len - 1 do
    if tog > 0 && nbits > 0 && x >= sc.rises.(nbits - 1) - 1 && x <= sc.rises.(nbits - 1) + 4 then b.uio <- b.uio lxor 3;
    let miso = ctick b ~sck:sc.s_sck.(x) ~csn:sc.s_cs.(x) ~mosi:sc.s_mosi.(x) in
    if !ri < nbits && sc.rises.(!ri) = x
    then (
      samples.(!ri) <- miso;
      incr ri)
  done;
  b.frames <- (what, f0, b.cc - 1) :: b.frames;
  bytes_of_bits ~nbits samples

let ack ?(tog = 0) b what bytes want =
  let got = cframe ~tog b what bytes in
  if List.nth got 1 <> want then err "%s: ACK byte 0x%02X, expected 0x%02X" what (List.nth got 1) want

let cread b ra n = words_of (cframe b "READ" ([ 0x02; ra; 0 ] @ List.init (2 * n) (fun _ -> 0))) ~from:3 n

let cidle b n =
  for _ = 1 to n do
    ignore (ctick b : int)
  done

let cidle_until b c =
  while b.cc < c do
    ignore (ctick b : int)
  done

let poll_stat b ~stop ~limit =
  let rec go () =
    let st = List.hd (cread b 0x42 1) in
    if stop st then st else if b.cc > limit then err "REC_STAT 0x%X at the cycle bound %d" st limit else go ()
  in
  go ()

let flip_one b =
  let j = Random.State.int b.rng 13 in
  if j < 5 then b.low <- b.low lxor (1 lsl j) else b.uio <- b.uio lxor (1 lsl (j - 5))

(* one change in [rate] cycles on average; 2 in 10 flip uio[1:0] = M[6:5] together (the pair 5, 6) *)
let pins_random b ~rate () =
  if Random.State.int b.rng rate = 0
  then (
    match Random.State.int b.rng 10 with
    | 0 | 1 -> b.uio <- b.uio lxor 3
    | 2 ->
      b.low <- Random.State.int b.rng 32;
      b.uio <- Random.State.int b.rng 256
    | _ -> flip_one b)

let hi x = (x lsr 8) land 0xFF
let lo x = x land 0xFF

(* REC_CFG0 (isa A.10.3): [0] TRACE_EN, [2:1] TRACE_W, [5:3] k_trace, [8:6] P_STREAM − 8, [11:9] P_BOOT − 8 *)
let cfg0 ~p = 1 lor (2 lsl 1) lor ((p - 8) lsl 6)
let cfg1_pair = 0x00CB (* PAIR_EN, PAIR_A = 5, PAIR_B = 6 *)
let osel_a = 0x460F (* uo_out[0] FRAME, [1] TRACE[0], [2] TRACE[1] *)
let osel_b = 0x0272 (* uo_out[3] TRACE[2], [4] TRACE[3] *)

let reccfg ?(tog = 0) b what ~p ~c1 = ack ~tog b what [ 0x05; hi (cfg0 ~p); lo (cfg0 ~p); hi c1; lo c1 ] 0xFA

(* one random host frame: an OP (WREG to core X/Y/TR, WEVT) or a read frame (no OP) *)
let random_frame b =
  let r = b.rng in
  match Random.State.int r 4 with
  | 0 | 1 ->
    let u = Random.State.int r 3
    and idx = Random.State.int r 3
    and d = Random.State.int r 0x10000 in
    ack b "WREG" [ 0x50 + u; idx; hi d; lo d ] (0xAF - u)
  | 2 -> ack b "WEVT" [ 0x40; Random.State.int r 256; Random.State.int r 256 ] 0xBF
  | _ -> ignore (cread b 0x42 1 : int list)

(* random frames with idle gaps until cycle [upto] *)
let busy b ~upto =
  while b.cc < upto do
    cidle b (40 + Random.State.int b.rng 400);
    if b.cc + 200 < upto then random_frame b
  done

let stream_run b =
  let r = b.rng in
  creset b;
  b.ccap <- Some (cap_new ~fpads:[ 0 ] ~tpads:[| 1; 2; 3; 4 |] ~wcode:2 ~k:0);
  b.pins <- pins_random b ~rate:(12 + Random.State.int r 30);
  reccfg b "RECCFG" ~p:12 ~c1:0;
  cidle_until b 360;
  ack b "WCFG OSEL_UO_A" [ 0x23; 0x00; hi osel_a; lo osel_a ] 0xDC;
  ack b "WCFG OSEL_UO_B" [ 0x23; 0x01; hi osel_b; lo osel_b ] 0xDC;
  busy b ~upto:(500 + Random.State.int r 300);
  reccfg ~tog:1 b "RECCFG pair" ~p:12 ~c1:cfg1_pair;
  busy b ~upto:(b.cc + 100 + Random.State.int r 200);
  ack b "MARK" [ 0x07; Random.State.int r 256; Random.State.int r 256 ] 0xF8;
  (* a quiet gap of more than 2048 cycles with no timed record, then one pin change (C-LONG2048) *)
  b.pins <- no_pins;
  cidle b (2060 + Random.State.int r 200);
  flip_one b;
  b.pins <- pins_random b ~rate:(12 + Random.State.int r 30);
  busy b ~upto:3600;
  (* a P_STREAM change before the first checkpoint (CNT = 4096): P_next differs from P_this there (C-PCP); the pair
     setting is unchanged, so this RECCFG writes no PAIR record (§5.4, C9) *)
  let pn = List.nth [ 8; 9; 10; 11; 13; 14; 15 ] (Random.State.int r 7) in
  reccfg b "RECCFG P" ~p:pn ~c1:cfg1_pair;
  let stop = 4102 + 200 + Random.State.int r 4000 in
  busy b ~upto:(4300 + Random.State.int r 800);
  if Random.State.bool r
  then (
    reccfg b "RECCFG pair off" ~p:pn ~c1:0;
    busy b ~upto:(b.cc + 300 + Random.State.int r 600);
    reccfg b "RECCFG pair on" ~p:pn ~c1:cfg1_pair);
  busy b ~upto:stop;
  ack b "RECCLOSE" [ 0x08; 0x00 ] 0xF7;
  b.pins <- no_pins;
  let st = poll_stat b ~stop:(fun st -> st land 8 <> 0) ~limit:(b.cc + 40000) in
  if st <> 0xA then err "REC_STAT 0x%X after the STREAM drain, expected 0xA" st

let cfg0_full = 0x0F01 (* TRACE_EN, W = 1, k_trace 0, P_STREAM 12, P_BOOT 15 *)
let osel_a_t0 = 0x0010 (* uo_out[0] TRACE[0], FRAME nowhere *)
let osel_a_remap = 0x3DF0 (* uo_out[0] TRACE[0], [1] FRAME, [2] FRAME *)

let full_run b =
  creset b;
  ack b "RECCFG" [ 0x05; hi cfg0_full; lo cfg0_full; 0; 0 ] 0xFA;
  cidle_until b 360;
  ack b "WCFG OSEL_UO_A" [ 0x23; 0x00; hi osel_a_t0; lo osel_a_t0 ] 0xDC;
  b.watch <- (fun uo -> if uo land 0x7F <> 0 then err "uo_out[6:0] = 0x%02X with FRAME unmapped" (uo land 0x7F));
  b.pins <- (fun () -> if Random.State.int b.rng 12 = 0 then flip_one b);
  let st = poll_stat b ~stop:(fun st -> st land 4 <> 0) ~limit:40000 in
  if st <> 0x6 then err "REC_STAT 0x%X after the overflow, expected 0x6" st;
  b.pins <- no_pins;
  b.watch <- (fun _ -> ());
  b.ccap <- Some (cap_new ~fpads:[ 1; 2 ] ~tpads:[| 0 |] ~wcode:0 ~k:0);
  ack b "WCFG OSEL_UO_A remap" [ 0x23; 0x00; hi osel_a_remap; lo osel_a_remap ] 0xDC;
  let st = poll_stat b ~stop:(fun st -> st land 8 <> 0) ~limit:(b.cc + 20000) in
  if st <> 0xE then err "REC_STAT 0x%X after the drain, expected 0xE" st

let write_file path s =
  let oc = open_out path in
  output_string oc s;
  close_out oc

let run ?rec_variant out name seed body =
  let b = cb_new ?rec_variant seed in
  let res =
    match body b with
    | () -> "ok"
    | exception Bench m -> "BENCH-ERROR " ^ m
    | exception e -> "BENCH-ERROR " ^ Printexc.to_string e
  in
  let words =
    match b.ccap with
    | Some p -> List.rev p.got
    | None -> []
  in
  write_file (Filename.concat out (name ^ ".words")) (String.concat "" (List.map (Printf.sprintf "%04X\n") words));
  write_file (Filename.concat out (name ^ ".ref")) (Buffer.contents b.refb);
  write_file
    (Filename.concat out (name ^ ".frames"))
    (String.concat "" (List.rev_map (fun (w, f0, f1) -> Printf.sprintf "%d %d %s\n" f0 f1 w) b.frames));
  Printf.printf "T7B run=%s seed=%d cycles=%d words=%d frames=%d %s\n%!" name seed b.cc (List.length words)
    (List.length b.frames) res;
  res = "ok"

let () =
  if Array.length Sys.argv <> 3
  then (
    prerr_endline "usage: t7_bench.exe OUTDIR NSTREAM";
    exit 2);
  let out = Sys.argv.(1)
  and n = int_of_string Sys.argv.(2) in
  let ok = ref 0
  and bad = ref 0 in
  let count x = if x then incr ok else incr bad in
  for k = 1 to n do
    count (run out (Printf.sprintf "s%02d" k) k stream_run)
  done;
  count (run out "full" 100 full_run);
  (* minimum example (t7.md, "pin 13 misread"; v1:254): the recorder's planted defect pair_new (hw/README.md 20.7: the
     pin record of the RECCFG cycle uses the new pair), selected through Chip.circuit ?rec_variant, hw/ unchanged; the
     bench runs it as s01; the decoder side must reject or mismatch it (t7qc.py bench, the runs named me_...) *)
  ignore (run ~rec_variant:Protoemu_rtl.Recorder.Variant.Pair_new out "me_pair_new" 1 stream_run : bool);
  Printf.printf "T7B SUMMARY ok=%d bad=%d\n" !ok !bad;
  exit (if !bad = 0 then 0 else 1)
