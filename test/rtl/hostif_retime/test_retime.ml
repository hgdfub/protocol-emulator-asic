(* W6-T1 (role 甲, 2026-12-01): hw/README.md 23.7 (a), the cycle-by-cycle equivalence of the retimed host_if with the
   combinational one. One Cyclesim circuit holds two host_if instances on the same inputs: the variant under test
   (good = the product host_if) and Host_if.Variant.Comb_ref (the OP bus and the strobes computed in their own cycle,
   as before W6-T1). Every output of both (every port of hw/README.md 17.2 and 22.4) is compared in every cycle; a cycle
   in which any output differs is one failed assertion naming the outputs and both values. The inputs are driven by the
   test: the pads (any timing the synchronisers pass, the shortest half-period of one cycle included), every core and
   recorder input, and rst_sync_n. Expected values come from the reference instance only; nothing is computed from the
   instance under test.

   usage: test_retime.exe GROUP [good|op_registered|op_early]
     GROUP directed  fixed seed: every OP type and the pop, every host_if-local action accepted and refused, READ, RDBOOT,
                     NOP and illegal bytes, at A.2.2 timing (half-period 4) and at half-period 1, back-to-back frames
                     (CS_n high one cycle), CS_n rising at every bit position of a word and of a header, a pop
                     committed just before CS_n rises, reset at every cycle of a frame (the action point and the cycle
                     before it included) and in the middle of commands
     GROUP random    seeds 1..5, 240000 cycles each: random frames (commands biased to legal, random arguments and
                     data, random half-periods 1-6 with jitter, random aborts, random MOSI in some frames), stretches of
                     random pads, random core and recorder inputs, random resets
   Every loop has a fixed cycle count. Coverage lines must be non-zero. Prints "RESULT retime/<group>/<variant>:
   checks=N failures=M PASS|FAIL"; exit 0 iff M = 0, 1 otherwise, 2 on a usage error. op_registered and op_early are
   planted defects (23.6) and must FAIL. *)
open Hardcaml
module Host_if = Protoemu_rtl.Host_if

(* ---- checks (the output format of test/rtl/check.ml; this directory is its own dune scope) ---- *)
let failures = ref 0
let checks = ref 0
let test_name = ref "?"

let check cond fmt =
  incr checks;
  if cond
  then Printf.ikfprintf (fun () -> ()) () fmt
  else
    Printf.ksprintf
      (fun msg ->
        incr failures;
        if !failures <= 25 then Printf.printf "ASSERT FAIL: %s\n%!" msg)
      fmt
;;

let covered name count =
  check (count > 0) "coverage: %s never happened (stimulus too weak)" name;
  Printf.printf "   cover %-60s %d\n%!" name count
;;

let finish () =
  Printf.printf
    "RESULT %s: checks=%d failures=%d %s\n%!"
    !test_name
    !checks
    !failures
    (if !failures = 0 then "PASS" else "FAIL");
  exit (if !failures = 0 then 0 else 1)
;;

exception Too_many

(* ---- the bench circuit ---- *)
let bench variant =
  let i = Host_if.I.map2 Host_if.I.port_names Host_if.I.port_widths ~f:Signal.input in
  let outs tag v =
    let o = Host_if.create ?variant:v (Scope.create ~flatten_design:true ()) i in
    Host_if.O.to_list (Host_if.O.map2 Host_if.O.port_names o ~f:(fun n s -> Signal.output (tag ^ n) s))
  in
  Circuit.create_exn ~name:"retime_bench" (outs "dut_" variant @ outs "ref_" (Some Host_if.Variant.Comb_ref))
;;

(* ---- the environment of host_if (core and recorder inputs) ---- *)
type env =
  { mutable busy : int
  ; mutable halted : int
  ; mutable ran : int
  ; mutable ill : int
  ; mutable op_rej : int
  ; mutable attn : int
  ; tx : int array (* 4 bits per core *)
  ; rx : int array
  ; head : int array (* 16 bits per core *)
  ; rmap : int array (* 64 words *)
  ; mutable rmap_dirty : bool
  ; mutable rec_state : int
  ; mutable rec_ovf : int
  ; mutable chain_empty : int
  ; mutable rec_wcnt : int
  ; mutable rec_dout : int
  ; mutable rst_n : int
  }

type t =
  { sim : Cyclesim.t_port_list
  ; ins : (string, Bits.t ref) Hashtbl.t
  ; pairs : (string * Bits.t ref * Bits.t ref) list
  ; r_op_valid : Bits.t ref
  ; r_op_type : Bits.t ref
  ; r_arm : Bits.t ref
  ; r_recclose : Bits.t ref
  ; r_mark : Bits.t ref
  ; r_reccfg : Bits.t ref
  ; r_hifclr : Bits.t ref
  ; r_rdb_req : Bits.t ref
  ; env : env
  ; group : string
  ; mutable seed : int
  ; mutable rng : Random.State.t
  ; mutable cyc : int
  ; mutable mism : int
  ; mutable first_mism : int
  (* stimulus state, for coverage *)
  ; mutable cs_pad : int
  ; mutable h1 : bool (* the current frame runs at half-period 1 *)
  ; mutable b2b : bool (* the current frame follows the previous one after one cycle of CS_n high *)
  ; mutable random_env : bool
  ; cov : (string, int ref) Hashtbl.t
  }

let bump t name =
  match Hashtbl.find_opt t.cov name with
  | Some r -> incr r
  | None -> Hashtbl.replace t.cov name (ref 1)
;;

let count t name =
  match Hashtbl.find_opt t.cov name with
  | Some r -> !r
  | None -> 0
;;

let new_env () =
  { busy = 0
  ; halted = 7
  ; ran = 0
  ; ill = 0
  ; op_rej = 0
  ; attn = 0
  ; tx = [| 0; 0; 0 |]
  ; rx = [| 0; 0; 0 |]
  ; head = [| 0; 0; 0 |]
  ; rmap = Array.make 64 0
  ; rmap_dirty = true
  ; rec_state = 0
  ; rec_ovf = 0
  ; chain_empty = 1
  ; rec_wcnt = 0
  ; rec_dout = 0
  ; rst_n = 1
  }
;;

let make group variant =
  let sim = Cyclesim.create (bench variant) in
  let ins = Hashtbl.create 32 in
  List.iter (fun (n, r) -> Hashtbl.replace ins n r) (Cyclesim.in_ports sim);
  List.iter
    (fun n -> if n <> "clock" then check (Hashtbl.mem ins n) "bench: input %s missing from the circuit" n)
    (Host_if.I.to_list Host_if.I.port_names);
  let outs = Cyclesim.out_ports ~clock_edge:Before sim in
  let find n =
    match List.assoc_opt n outs with
    | Some r -> r
    | None -> failwith ("bench: no output " ^ n)
  in
  let names = Host_if.O.to_list Host_if.O.port_names in
  { sim
  ; ins
  ; pairs = List.map (fun n -> n, find ("dut_" ^ n), find ("ref_" ^ n)) names
  ; r_op_valid = find "ref_op_valid"
  ; r_op_type = find "ref_op_type"
  ; r_arm = find "ref_arm"
  ; r_recclose = find "ref_recclose"
  ; r_mark = find "ref_mark"
  ; r_reccfg = find "ref_reccfg"
  ; r_hifclr = find "ref_hifclr"
  ; r_rdb_req = find "ref_rdb_req"
  ; env = new_env ()
  ; group
  ; seed = 0
  ; rng = Random.State.make [| 0 |]
  ; cyc = 0
  ; mism = 0
  ; first_mism = -1
  ; cs_pad = 1
  ; h1 = false
  ; b2b = false
  ; random_env = false
  ; cov = Hashtbl.create 64
  }
;;

let set t name w v =
  match Hashtbl.find_opt t.ins name with
  | Some r -> r := Bits.of_int ~width:w v
  | None -> ()
;;

let push_env t =
  let e = t.env in
  set t "rst_sync_n" 1 e.rst_n;
  set t "busy" 1 e.busy;
  set t "halted" 3 e.halted;
  set t "ran" 3 e.ran;
  set t "ill" 3 e.ill;
  set t "op_rej" 1 e.op_rej;
  set t "attn" 1 e.attn;
  set t "tx_count" 12 (e.tx.(0) lor (e.tx.(1) lsl 4) lor (e.tx.(2) lsl 8));
  set t "rx_count" 12 (e.rx.(0) lor (e.rx.(1) lsl 4) lor (e.rx.(2) lsl 8));
  set t "rx_head" 48 (e.head.(0) lor (e.head.(1) lsl 16) lor (e.head.(2) lsl 32));
  set t "rec_state" 2 e.rec_state;
  set t "rec_ovf" 1 e.rec_ovf;
  set t "chain_empty" 1 e.chain_empty;
  set t "rec_wcnt" 10 e.rec_wcnt;
  set t "rec_dout" 16 e.rec_dout;
  if e.rmap_dirty
  then (
    (match Hashtbl.find_opt t.ins "rmap" with
     | Some r -> r := Bits.concat_lsb (Array.to_list (Array.map (fun w -> Bits.of_int ~width:16 w) e.rmap))
     | None -> ());
    e.rmap_dirty <- false)
;;

let rint t n = Random.State.int t.rng n
let chance t k = rint t k = 0

(* random drift of the core and recorder inputs (random group; directed frames hold them) *)
let drift t =
  let e = t.env in
  if chance t 16
  then (
    match rint t 12 with
    | 0 -> e.busy <- (if chance t 8 then 1 else 0)
    | 1 -> e.halted <- (if chance t 4 then rint t 8 else 7)
    | 2 -> e.ran <- (if chance t 4 then rint t 8 else 0)
    | 3 ->
      e.ill <- (if chance t 8 then rint t 8 else 0);
      e.op_rej <- (if chance t 8 then 1 else 0);
      e.attn <- rint t 2
    | 4 -> e.tx.(rint t 3) <- (if chance t 8 then rint t 16 else rint t 9)
    | 5 -> e.rx.(rint t 3) <- (if chance t 8 then rint t 16 else rint t 9)
    | 6 -> e.head.(rint t 3) <- rint t 0x10000
    | 7 -> e.rec_state <- rint t 4
    | 8 ->
      e.chain_empty <- (if chance t 4 then 0 else 1);
      e.rec_ovf <- rint t 2
    | 9 -> e.rec_wcnt <- rint t 1024
    | 10 -> e.rec_dout <- rint t 0x10000
    | _ ->
      e.rmap.(rint t 64) <- rint t 0x10000;
      e.rmap_dirty <- true)
;;

(* one cycle: inputs of this cycle, outputs compared before the edge, coverage from the reference, then the edge *)
let cycle t =
  push_env t;
  Cyclesim.cycle_check t.sim;
  Cyclesim.cycle_before_clock_edge t.sim;
  let bad = List.filter (fun (_, d, r) -> Bits.to_int !d <> Bits.to_int !r) t.pairs in
  if bad <> []
  then (
    t.mism <- t.mism + 1;
    if t.first_mism < 0 then t.first_mism <- t.cyc);
  check
    (bad = [])
    "%s seed %d cycle %d: outputs differ: %s"
    t.group
    t.seed
    t.cyc
    (String.concat
       "; "
       (List.map (fun (n, d, r) -> Printf.sprintf "%s dut=0x%x ref=0x%x" n (Bits.to_int !d) (Bits.to_int !r)) bad));
  let on r = Bits.to_int !r = 1 in
  if on t.r_op_valid
  then (
    let ty = Bits.to_int !(t.r_op_type) in
    bump t (Printf.sprintf "OP type %d" ty);
    if t.h1 then bump t "OP at half-period 1";
    if t.b2b then bump t "OP in a frame one cycle after the previous frame";
    if ty = 4 && t.cs_pad = 1 then bump t "pop issued while the CS_n pad is high";
    if t.env.rst_n = 0 then bump t "OP in a cycle with rst_sync_n = 0");
  List.iter
    (fun (nm, r) ->
      if on r
      then (
        bump t ("strobe " ^ nm);
        if t.h1 then bump t "strobe at half-period 1";
        if t.env.rst_n = 0 then bump t "strobe in a cycle with rst_sync_n = 0"))
    [ "arm", t.r_arm
    ; "recclose", t.r_recclose
    ; "mark", t.r_mark
    ; "reccfg", t.r_reccfg
    ; "hifclr", t.r_hifclr
    ; "rdb_req", t.r_rdb_req
    ];
  if t.env.rst_n = 0 && t.cs_pad = 0 then bump t "reset cycle with the CS_n pad low (inside a frame)";
  Cyclesim.cycle_at_clock_edge t.sim;
  Cyclesim.cycle_after_clock_edge t.sim;
  t.cyc <- t.cyc + 1;
  (* a run on a bad implementation stops early (bounded anyway by the fixed cycle counts) *)
  if t.mism > 200 then raise Too_many
;;

let pads t ~cs ~sck ~mosi =
  t.cs_pad <- cs;
  set t "cs_n" 1 cs;
  set t "sck" 1 sck;
  set t "mosi" 1 mosi
;;

(* one cycle with the given pads; in the random group the environment drifts and resets come at random *)
let tick t ~cs ~sck ~mosi =
  pads t ~cs ~sck ~mosi;
  if t.random_env
  then (
    drift t;
    if t.env.rst_n = 0
    then (if chance t 2 then t.env.rst_n <- 1)
    else if chance t (if cs = 0 then 2500 else 6000)
    then t.env.rst_n <- 0);
  cycle t
;;

(* ---- frames ---- *)
type timing =
  { css : int (* cycles of CS_n low before the first SCK rise of the pads *)
  ; lo : int (* SCK low cycles per bit (with jitter: 1 .. lo) *)
  ; hi : int (* SCK high cycles per bit (with jitter: 1 .. hi) *)
  ; jitter : bool
  ; csh : int (* cycles of SCK low after the last bit, CS_n still low *)
  ; gap : int (* cycles of CS_n high after the frame *)
  ; wild_mosi : bool (* MOSI random in every cycle *)
  ; abort_at : int option (* CS_n rises at this cycle of the bit part (mid-byte) *)
  ; reset_at : int option (* rst_sync_n = 0 in this cycle of the frame, counted from the CS_n fall *)
  ; reset_len : int
  }

let a22 = { css = 8; lo = 4; hi = 4; jitter = false; csh = 4; gap = 8; wild_mosi = false; abort_at = None; reset_at = None; reset_len = 1 }
let fast = { a22 with css = 1; lo = 1; hi = 1; csh = 1; gap = 1 }

(* the number of cycles of the bit part of [bytes] under [tm] without jitter *)
let bit_cycles tm bytes = 8 * List.length bytes * (tm.lo + tm.hi)

let frame ?(on_bit = fun _ -> ()) t tm bytes =
  t.h1 <- tm.lo = 1 && tm.hi = 1;
  let fi = ref 0 in
  let emit ~cs ~sck ~mosi =
    (match tm.reset_at with
     | Some r when !fi >= r && !fi < r + tm.reset_len -> t.env.rst_n <- 0
     | Some r when !fi = r + tm.reset_len -> t.env.rst_n <- 1
     | _ -> ());
    tick t ~cs ~sck ~mosi;
    incr fi
  in
  let rb () = rint t 2 in
  for _ = 1 to tm.css do
    emit ~cs:0 ~sck:0 ~mosi:(rb ())
  done;
  let n = ref 0 in
  let aborted =
    try
      List.iteri
        (fun j byte ->
          for k = 7 downto 0 do
            let bv = (byte lsr k) land 1 in
            let mo () = if tm.wild_mosi then rb () else bv in
            on_bit ((8 * j) + 7 - k);
            let lo = if tm.jitter then 1 + rint t tm.lo else tm.lo
            and hi = if tm.jitter then 1 + rint t tm.hi else tm.hi in
            for _ = 1 to lo do
              if tm.abort_at = Some !n then raise Exit;
              emit ~cs:0 ~sck:0 ~mosi:(mo ());
              incr n
            done;
            for _ = 1 to hi do
              if tm.abort_at = Some !n then raise Exit;
              emit ~cs:0 ~sck:1 ~mosi:(mo ());
              incr n
            done
          done)
        bytes;
      false
    with
    | Exit -> true
  in
  if aborted
  then bump t "frame aborted mid-byte (CS_n rises)"
  else
    for _ = 1 to tm.csh do
      emit ~cs:0 ~sck:0 ~mosi:(rb ())
    done;
  for _ = 1 to tm.gap do
    emit ~cs:1 ~sck:(if aborted then rb () else 0) ~mosi:(rb ())
  done;
  if tm.reset_at <> None then t.env.rst_n <- 1;
  t.h1 <- false;
  t.b2b <- tm.gap <= 1
;;

let idle t n =
  for _ = 1 to n do
    tick t ~cs:1 ~sck:0 ~mosi:0
  done
;;

(* random pads: every pad toggles at random (any sequence the synchronisers pass) *)
let wild t n =
  let cs = ref (rint t 2)
  and sck = ref 0
  and mosi = ref 0 in
  for _ = 1 to n do
    if chance t 12 then cs := 1 - !cs;
    if chance t 2 then sck := 1 - !sck;
    if chance t 3 then mosi := 1 - !mosi;
    tick t ~cs:!cs ~sck:!sck ~mosi:!mosi
  done;
  bump t "stretch of random pads"
;;

(* ---- commands (isa A.5, A.6) ---- *)
let rand_bytes t n = List.init n (fun _ -> rint t 256)
let nop t = [ 0x01 ] @ rand_bytes t 2
let read t ra n = [ 0x02; ra; rint t 256 ] @ rand_bytes t (2 * n)
let rdboot t a n = [ 0x03; a lsr 8; a land 0xFF; rint t 256 ] @ rand_bytes t (2 * n)
let hifclr m = [ 0x04; m ]
let reccfg r0 r1 = [ 0x05; (r0 lsr 8) land 0xFF; r0 land 0xFF; (r1 lsr 8) land 0xFF; r1 land 0xFF ]
let arm = [ 0x06 ]
let mark th tl = [ 0x07; th; tl ]
let recclose = [ 0x08 ]
let wprog n pc words = [ 0x10 + n; pc ] @ List.concat_map (fun w -> [ w lsr 8; w land 0xFF ]) words
let wcfg u a words = [ 0x20 + u; a ] @ List.concat_map (fun w -> [ w lsr 8; w land 0xFF ]) words
let ctrl u sub = [ 0x30 + u; sub ]
let wevt set clr = [ 0x40; set; clr ]
let wreg u idx v = [ 0x50 + u; idx; v lsr 8; v land 0xFF ]
let xfer tt rr n words = [ 0x80 lor (tt lsl 4) lor (rr lsl 2); n ] @ List.concat_map (fun w -> [ w lsr 8; w land 0xFF ]) words

(* every input allowing every command: not BUSY, every core HALTED, RAN 0, the given recorder state, FIFOs half full *)
let permissive t ~state =
  let e = t.env in
  e.busy <- 0;
  e.halted <- 7;
  e.ran <- 0;
  e.ill <- 0;
  e.op_rej <- 0;
  e.attn <- 0;
  Array.iteri (fun k _ -> e.tx.(k) <- 2 + k) e.tx;
  Array.iteri (fun k _ -> e.rx.(k) <- 3 + k) e.rx;
  Array.iteri (fun k _ -> e.head.(k) <- 0x1234 + (0x1111 * k)) e.head;
  e.rec_state <- state;
  e.rec_ovf <- 0;
  e.chain_empty <- 1;
  e.rec_wcnt <- 300;
  e.rec_dout <- 0xBEEF
;;

let legal_reccfg t =
  (* R0 = {0000, P_BOOT, P_STREAM, k, W, EN}; R1 = {B, A, PAIR_EN} with A, B <= 12, A <> B *)
  let r0 = (rint t 0x1000) land lnot 0x6 lor (rint t 3 lsl 1) in
  let a = rint t 13 in
  let b = (a + 1 + rint t 12) mod 13 in
  r0, (b lsl 5) lor (a lsl 1) lor rint t 2
;;

(* ---- the directed group ---- *)
let directed t =
  t.seed <- 1;
  t.rng <- Random.State.make [| 1 |];
  for k = 0 to 63 do
    t.env.rmap.(k) <- (k * 0x0101) lxor 0x5A5A
  done;
  t.env.rmap_dirty <- true;
  idle t 20;
  let accepted =
    [ "WPROG", 0, wprog 1 0x21 [ 0x1234; 0xABCD; 0x0F0F ]
    ; "WCFG", 0, wcfg 2 0x05 [ 0x00FF; 0x1100 ]
    ; "CTRL", 0, ctrl 0 1
    ; "CTRL chip", 0, ctrl 3 1
    ; "WEVT", 0, wevt 0x81 0x42
    ; "WREG", 0, wreg 1 0x02 0x5AA5
    ; "XFER", 0, xfer 0 1 0x33 [ 0x1111; 0x2222; 0x3333; 0x4444 ]
    ; "XFER tt=rr", 0, xfer 2 2 0x22 [ 0x5555; 0x6666 ]
    ; "HIFCLR", 0, hifclr 0x9F
    ; "RECCFG", 0, reccfg 0x0F15 0x0083
    ; "MARK", 0, mark 0x12 0x34
    ; "RECCLOSE", 0, recclose
    ; "ARM", 2, arm
    ; "ARM state 3", 3, arm
    ; "READ", 0, read t 0x40 3
    ; "RDBOOT", 3, rdboot t 0x0005 3
    ; "NOP", 0, nop t
    ]
  in
  List.iter
    (fun tm ->
      List.iter
        (fun (_, st, bytes) ->
          permissive t ~state:st;
          frame t tm bytes)
        accepted)
    [ a22; fast ];
  (* refused and illegal: BUSY at the fall, a core not HALTED, ARM refusals, MARK/RECCLOSE/RDBOOT in the wrong state,
     illegal arguments, illegal command bytes *)
  let refused =
    [ (fun () -> t.env.busy <- 1), wprog 0 0 [ 1 ]
    ; (fun () -> t.env.halted <- 6), wprog 0 0 [ 1 ]
    ; (fun () -> t.env.busy <- 1), ctrl 1 2
    ; (fun () -> t.env.busy <- 1), arm
    ; (fun () -> t.env.ran <- 2), arm
    ; (fun () -> t.env.chain_empty <- 0), arm
    ; (fun () -> t.env.rec_state <- 0), arm
    ; (fun () -> t.env.rec_state <- 2), mark 1 2
    ; (fun () -> t.env.rec_state <- 3), recclose
    ; (fun () -> t.env.rec_state <- 1), rdboot t 0 2
    ; (fun () -> ()), wcfg 0 0x40 [ 1 ]
    ; (fun () -> ()), ctrl 0 7
    ; (fun () -> ()), wevt 0 0
    ; (fun () -> ()), hifclr 0x60
    ; (fun () -> ()), reccfg 0x1000 0
    ; (fun () -> ()), reccfg 0x0006 0
    ; (fun () -> ()), reccfg 0 0x0201
    ; (fun () -> ()), reccfg 0 0x0043
    ; (fun () -> ()), [ 0xBC; 1; 2; 3 ]
    ; (fun () -> ()), [ 0x00; 1; 2 ]
    ; (fun () -> ()), [ 0x09; 1; 2 ]
    ]
  in
  List.iter
    (fun tm ->
      List.iter
        (fun (setup, bytes) ->
          permissive t ~state:(if bytes = arm then 2 else 0);
          setup ();
          frame t tm bytes;
          bump t "refused or illegal frame")
        refused)
    [ a22; fast ];
  (* MARK refused at its action point: recording when byte 0 completes, not recording at the last bit of TL *)
  List.iter
    (fun tm ->
      permissive t ~state:0;
      frame t tm (mark 0x55 0x66) ~on_bit:(fun bi -> if bi = 20 then t.env.rec_state <- 2);
      bump t "MARK refused at its action point")
    [ a22; fast ];
  (* back to back: CS_n high for one cycle between frames, at half-period 1 and 4 *)
  List.iter
    (fun tm ->
      permissive t ~state:0;
      List.iter
        (fun bytes -> frame t { tm with gap = 1 } bytes)
        [ ctrl 0 1; wevt 1 2; wprog 2 7 [ 0x0102 ]; hifclr 0x01; xfer 1 0 0x11 [ 0x7777 ]; wreg 0 1 2; reccfg 0x0F14 0; mark 1 2; recclose ];
      permissive t ~state:2;
      frame t { tm with gap = 1 } arm;
      frame t { tm with gap = 1 } arm)
    [ a22; fast; { fast with css = 0; csh = 0 } ];
  (* CS_n rising at every cycle of the bit part of a 2-word WPROG, a CTRL, a RECCFG and an XFER *)
  List.iter
    (fun bytes ->
      let tm = { fast with lo = 1; hi = 2 } in
      for a = 0 to bit_cycles tm bytes - 1 do
        permissive t ~state:0;
        frame t { tm with abort_at = Some a } bytes
      done)
    [ wprog 0 3 [ 0x1111; 0x2222 ]; ctrl 2 4; reccfg 0x0F15 0x0083; xfer 0 2 0x22 [ 0x1212; 0x3434 ] ];
  (* a pop committed just before CS_n rises: XFER with CS_n up right after byte 1 and after byte 3 *)
  List.iter
    (fun nb ->
      List.iter
        (fun csh ->
          permissive t ~state:0;
          frame t { fast with csh; gap = 10 } (List.filteri (fun k _ -> k < nb) (xfer 0 0 0x33 [ 0xAAAA; 0xBBBB ])))
        [ 0; 1; 2; 3 ])
    [ 2; 4 ];
  (* reset at every cycle of a frame (the action point and the cycle before it included), one and three cycles long *)
  List.iter
    (fun (st, bytes) ->
      let tm = { fast with css = 2; csh = 2; gap = 3 } in
      let len = tm.css + bit_cycles tm bytes + tm.csh + 2 in
      List.iter
        (fun rl ->
          for r = 0 to len do
            permissive t ~state:st;
            frame t { tm with reset_at = Some r; reset_len = rl } bytes
          done)
        [ 1; 3 ])
    [ 0, ctrl 1 3; 0, wevt 2 0; 0, hifclr 0x81; 0, mark 9 9; 2, arm; 0, recclose; 0, xfer 1 1 0x13 [ 0xCAFE ]; 0, wprog 1 0 [ 0x00FF ]; 0, reccfg 0x0F15 0x0083 ];
  (* reset in the middle of commands at A.2.2 timing *)
  List.iter
    (fun bytes ->
      permissive t ~state:0;
      frame t { a22 with reset_at = Some 70; reset_len = 2 } bytes;
      frame t a22 bytes)
    [ wprog 0 0 [ 1; 2; 3 ]; wcfg 1 1 [ 4; 5 ]; xfer 1 2 0x44 [ 6; 7; 8 ]; reccfg 0x0F15 0x0083 ];
  (* wild pads with a permissive environment *)
  permissive t ~state:0;
  wild t 20000;
  idle t 50
;;

(* ---- the random group ---- *)
let random_frame t =
  let e = t.env in
  let pick l = List.nth l (rint t (List.length l)) in
  let words n = List.init n (fun _ -> rint t 0x10000) in
  let nw () = rint t 4 in
  let bytes =
    match rint t 20 with
    | 0 | 1 -> wprog (if chance t 8 then 3 else rint t 3) (rint t 256) (words (nw ()))
    | 2 | 3 -> wcfg (rint t 4) (if chance t 6 then rint t 256 else rint t 64) (words (nw ()))
    | 4 -> ctrl (rint t 4) (if chance t 6 then rint t 256 else 1 + rint t 6)
    | 5 -> wevt (rint t 256) (rint t 256)
    | 6 -> wreg (rint t 4) (rint t 256) (rint t 0x10000)
    | 7 | 8 | 9 -> xfer (rint t 4) (rint t 4) (rint t 256) (words (nw () + 1))
    | 10 -> hifclr (if chance t 4 then rint t 256 else 1 + rint t 31 lor (rint t 2 lsl 7))
    | 11 ->
      let r0, r1 = legal_reccfg t in
      if chance t 4 then reccfg (rint t 0x10000) (rint t 0x10000) else reccfg r0 r1
    | 12 -> arm
    | 13 -> mark (rint t 256) (rint t 256)
    | 14 -> recclose
    | 15 -> read t (pick [ 0x40; 0x41; 0x42; 0x43; 0x44; 0x45; 0x38; 0x00; rint t 256 ]) (nw ())
    | 16 -> rdboot t (rint t 600) (nw ())
    | 17 -> nop t
    | 18 -> (if chance t 2 then [ rint t 256 ] else [ 0xBC ]) @ rand_bytes t (rint t 4)
    | _ -> [ pick [ 0x06; 0x07; 0x08; 0x04; 0x05 ] ] @ rand_bytes t (rint t 5)
  in
  (* bias the environment toward acceptance in most frames *)
  if not (chance t 3)
  then (
    e.busy <- 0;
    if chance t 2 then e.halted <- 7;
    if chance t 2 then e.ran <- 0;
    if List.hd bytes = 0x06 then (e.rec_state <- 2 + rint t 2; e.chain_empty <- 1)
    else if List.hd bytes = 0x03 then e.rec_state <- 3
    else if List.hd bytes = 0x07 || List.hd bytes = 0x08 then e.rec_state <- rint t 2);
  let h () = if chance t 3 then 1 else 1 + rint t 6 in
  let lo = h ()
  and hi = h () in
  let tm =
    { css = rint t 10
    ; lo
    ; hi
    ; jitter = chance t 3
    ; csh = rint t 6
    ; gap = (if chance t 4 then 1 else 1 + rint t 12)
    ; wild_mosi = chance t 10
    ; abort_at = (if chance t 6 then Some (rint t (max 1 (bit_cycles { a22 with lo; hi } bytes))) else None)
    ; reset_at = None
    ; reset_len = 1
    }
  in
  frame t tm bytes
;;

let random_group t =
  t.random_env <- true;
  List.iter
    (fun seed ->
      t.seed <- seed;
      t.rng <- Random.State.make [| 0x7E71; seed |];
      for k = 0 to 63 do
        t.env.rmap.(k) <- rint t 0x10000
      done;
      t.env.rmap_dirty <- true;
      let stop = t.cyc + 240_000 in
      while t.cyc < stop do
        if chance t 25 then wild t (50 + rint t 400) else random_frame t
      done)
    [ 1; 2; 3; 4; 5 ];
  t.random_env <- false;
  t.env.rst_n <- 1;
  idle t 50
;;

let () =
  let usage () =
    prerr_endline "usage: test_retime.exe (directed|random) [good|op_registered|op_early]";
    exit 2
  in
  let g, v =
    match Sys.argv with
    | [| _; g |] -> g, "good"
    | [| _; g; v |] -> g, v
    | _ -> usage ()
  in
  if not (List.mem g [ "directed"; "random" ]) then usage ();
  let variant =
    match v with
    | "good" -> None
    | "op_registered" | "op_early" ->
      (match List.assoc_opt v Host_if.Variant.planted with
       | Some x -> Some x
       | None -> usage ())
    | _ -> usage ()
  in
  test_name := Printf.sprintf "retime/%s/%s" g v;
  Printf.printf "== %s\n%!" !test_name;
  let t = make g variant in
  (try if g = "directed" then directed t else random_group t with
   | Too_many -> check false "%s: stopped after more than 200 cycles with a difference" g
   | e -> check false "%s: exception %s" g (Printexc.to_string e));
  Printf.printf "   cycles %d, cycles with a difference %d, first at cycle %d\n%!" t.cyc t.mism t.first_mism;
  List.iter
    (fun n -> covered n (count t n))
    ([ "OP type 0"; "OP type 1"; "OP type 2"; "OP type 3"; "OP type 4"; "OP type 5"; "OP type 6" ]
     @ List.map (fun s -> "strobe " ^ s) [ "arm"; "recclose"; "mark"; "reccfg"; "hifclr"; "rdb_req" ]
     @ [ "OP at half-period 1"
       ; "strobe at half-period 1"
       ; "OP in a frame one cycle after the previous frame"
       ; "pop issued while the CS_n pad is high"
       ; "frame aborted mid-byte (CS_n rises)"
       ; "reset cycle with the CS_n pad low (inside a frame)"
       ; "OP in a cycle with rst_sync_n = 0"
       ; "stretch of random pads"
       ]
     @ (if g = "directed" then [ "refused or illegal frame"; "MARK refused at its action point" ] else []));
  finish ()
;;
