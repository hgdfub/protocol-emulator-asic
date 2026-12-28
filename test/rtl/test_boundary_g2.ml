(* W4-G step G2: V1 Cyclesim tests of the OP decode, the scrub and program port, the divergence latch, the boundary
   and the chip (hw/README.md section 16.13), written from the contract of sections 16.9-16.12 and docs/specs/isa.md at
   tag s13-w4a: A.6.5, A.6.6, A.6.7, A.7, A.8 (OP bus, Totality), A.9 (read map), §2.15.5, §3.3.3, §3.13.3, §3.14.7,
   §8.9.2-8.9.7, §9.6; rd RD-05, RD-09, RD-71, RD-72, RD-83. Expected values are transcriptions of that text written
   here (the functions ref_...) or literal values; no expected value is computed by an RTL module. Every loop runs a
   fixed number of cycles or vectors; every wait for a condition has a cycle bound and fails at it.

   usage: test_boundary_g2.exe GROUP [good|VARIANT]
     GROUP   = opdec (Op_decode.circuit), scrub (Scrub.circuit), latch (Div_latch.circuit), bound (Boundary.circuit),
               chip2 reset2 (Chip.circuit Chip.Config.sim), corevar (Boundary.circuit ~core_variants) and
               corevar_chip (the Verilog of Chip.circuit ~core_variants) since 2026-11-22 (hw/README.md 19.1)
     VARIANT = a planted defect of the group's module (Op_decode.Variant.planted, Scrub.Variant.planted,
               Div_latch.Variant.planted, Boundary.Variant.planted; corevar: jk_swapped = Core.Variant.Jk_swapped
               passed through ~core_variants): must FAIL; chip2, reset2 and corevar_chip take none *)

open Hardcaml
module R = Protoemu_rtl
module Params = R.Params
module Chip = R.Chip
module Op_decode = R.Op_decode
module Scrub = R.Scrub
module Div_latch = R.Div_latch
module Boundary = R.Boundary

let bit v k = (v lsr k) land 1 = 1
let b2i b = if b then 1 else 0
let mask w = if w >= 62 then -1 else (1 lsl w) - 1
let p0 = Params.w4_w5

(* ------------------------------------------------------------------------------------------------ *)
(* simulation helpers (as in test_boundary.ml)                                                       *)

type sim =
  { sim : Cyclesim.t_port_list
  ; ins : (string, Bits.t ref) Hashtbl.t
  ; outs : (string * Bits.t ref) list
  ; tag : string
  }

let make ~tag ~good ~inputs circuit =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circuit in
  let ins = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim)) in
  let miss = List.filter (fun n -> not (Hashtbl.mem ins n)) inputs in
  if miss <> [] then Printf.printf "   note: inputs not read by this circuit: %s\n%!" (String.concat " " miss);
  if good then Check.check (miss = []) "%s: inputs missing from the good circuit: %s" tag (String.concat " " miss);
  { sim; ins; outs = Cyclesim.out_ports ~clock_edge:Before sim; tag }
;;

let set s name w v =
  match Hashtbl.find_opt s.ins name with
  | Some r -> r := Bits.of_int ~width:w (v land mask w)
  | None -> ()
;;

let out_bits s name =
  match List.assoc_opt name s.outs with
  | Some r -> Some !r
  | None ->
    Check.check false "%s: no output %s" s.tag name;
    None
;;

let get s name =
  match out_bits s name with
  | Some b -> Bits.to_int b
  | None -> 0
;;

(* bits [lo + w - 1 : lo] of a wide output *)
let get_slice s name ~lo ~w =
  match out_bits s name with
  | Some b when Bits.width b >= lo + w -> Bits.to_int (Bits.select b (lo + w - 1) lo)
  | Some _ ->
    Check.check false "%s: output %s narrower than %d bits" s.tag name (lo + w);
    0
  | None -> 0
;;

let before s =
  Cyclesim.cycle_check s.sim;
  Cyclesim.cycle_before_clock_edge s.sim
;;

let edge s =
  Cyclesim.cycle_at_clock_edge s.sim;
  Cyclesim.cycle_after_clock_edge s.sim
;;

let node s name = Lookup.value s.sim name

let node_v s name =
  match node s name with
  | Some v -> v
  | None ->
    Check.check false "%s: no unique signal %s" s.tag name;
    -1
;;

let poke s name v =
  match Lookup.find s.sim name with
  | [ t ] ->
    (match Cyclesim.lookup_reg s.sim t with
     | Some r ->
       Cyclesim.Reg.of_int r (v land mask (Signal.width t.Cyclesim.Traced.signal));
       true
     | None ->
       Check.check false "%s: %s is not a register" s.tag name;
       false)
  | l ->
    Check.check false "%s: %d registers named %s, expected 1" s.tag (List.length l) name;
    false
;;

let module_reset s =
  set s "rst_sync_n" 1 0;
  Cyclesim.reset s.sim;
  for _ = 1 to 2 do
    before s;
    edge s
  done;
  set s "rst_sync_n" 1 1
;;

let eq s ~what name got want = Check.check (got = want) "%s %s: %s = 0x%x, expected 0x%x" s.tag what name got want

(* ------------------------------------------------------------------------------------------------ *)
(* opdec: the OP decode against a transcription of A.6.5, A.6.7, A.7, A.8 and §2.15.5                *)

(* isa §2.15.3: addresses of the per-core map; 0x18, 0x19 only on a core with a shadow unit (as in test_boundary.ml) *)
let ref_core_used (p : Params.t) n a =
  match a with
  | 0x00 | 0x01 | 0x02 | 0x03 | 0x04 | 0x05 | 0x06 | 0x08 | 0x09 | 0x0A | 0x0B | 0x0C | 0x0D | 0x0E | 0x10 | 0x11
  | 0x12 | 0x13 | 0x14 | 0x15 -> true
  | 0x18 | 0x19 -> bit p.shd_present n
  | _ -> false
;;

let exists n f = List.exists f (List.init n Fun.id)

(* the write-config judge of hw/README.md 16.2.2 (as in test_boundary.ml) *)
let ref_reject (p : Params.t) ~unit ~a ~data ~uo ~od =
  let bad_uo c = c >= 20 || (c >= 1 && c <= 12 && bit od (c - 1)) in
  let f lo w = (data lsr lo) land mask w in
  if unit = 3
  then (
    match a with
    | 0 | 1 -> exists 3 (fun q -> bad_uo (f (5 * q) 5))
    | 2 -> bad_uo (f 0 5)
    | 3 | 4 -> exists 4 (fun q -> f (4 * q) 4 = 15)
    | 5 -> false
    | _ -> true)
  else (
    let n = unit in
    (not (ref_core_used p n a))
    || (a = 0x11 && exists 4 (fun v -> f (4 * v) 4 >= 13))
    || (a = 0x12 && exists 4 (fun i -> bit data i && Array.exists (fun c -> c = 1 + (4 * n) + i) uo))
    || (a = 0x13 && bit data 5 && not (bit p.pkt_hw n)))
;;

type dstate =
  { halted : int (* bit n: core n HALTED *)
  ; tx : int array
  ; rx : int array
  ; uo : int array (* the 7 uo_out selects *)
  ; od : int (* bit 4n+i *)
  ; scrub : bool
  }

type dop =
  { valid : bool
  ; ty : int
  ; addr : int
  ; data : int
  }

type dexp =
  { start : int
  ; stop : int
  ; step : int
  ; reset : int
  ; mode : int
  ; mode_val : bool
  ; wr : int
  ; wcfg : int
  ; chip_wr : bool
  ; push : int
  ; pop : int
  ; wprog : int
  ; host_set : int
  ; host_clr : int
  ; clear_latch : bool
  ; err_clr : bool
  ; reject : bool
  }

let nothing =
  { start = 0; stop = 0; step = 0; reset = 0; mode = 0; mode_val = false; wr = 0; wcfg = 0; chip_wr = false; push = 0
  ; pop = 0; wprog = 0; host_set = 0; host_clr = 0; clear_latch = false; err_clr = false; reject = false }
;;

(* the decode of one OP in state st (hw/README.md 16.9.1 from A.6.5, A.6.7, A.7, A.8) *)
let ref_decode (p : Params.t) st op =
  if (not op.valid) || st.scrub
  then nothing
  else (
    let u = (op.addr lsr 8) land 3
    and low8 = op.addr land 0xFF
    and sub = op.addr land 0xF in
    let core = u < 3 in
    let halted_u = core && bit st.halted u in
    let one = if core then 1 lsl u else 0 in
    let rej = { nothing with reject = true } in
    match op.ty with
    | 0 -> if core && halted_u then { nothing with wprog = one } else rej
    | 1 ->
      if (op.addr lsr 6) land 3 = 0
         && not (ref_reject p ~unit:u ~a:(op.addr land 0x3F) ~data:op.data ~uo:st.uo ~od:st.od)
      then if core then { nothing with wcfg = one } else { nothing with chip_wr = true }
      else rej
    | 2 ->
      if (op.addr lsr 4) land 0xF <> 0 || op.data <> 0
      then rej
      else if core
      then (
        match sub with
        | 1 -> if halted_u then { nothing with start = one } else rej
        | 2 -> { nothing with stop = one }
        | 3 -> if halted_u then { nothing with step = one } else rej
        | 4 -> { nothing with reset = one }
        | 5 | 6 -> if halted_u then { nothing with mode = one; mode_val = sub = 6 } else rej
        | _ -> rej)
      else if sub = 1
      then { nothing with clear_latch = true }
      else rej
    | 3 -> if core && low8 = 0 && st.tx.(u) < p.fifo_depth then { nothing with push = one } else rej
    | 4 -> if core && low8 = 0 && op.data = 0 && st.rx.(u) > 0 then { nothing with pop = one } else rej
    | 5 ->
      if op.addr = 0 && op.data <> 0 then { nothing with host_set = op.data land 0xFF; host_clr = op.data lsr 8 } else rej
    | 6 ->
      if core
      then if low8 <= 4 && (low8 <> 3 || halted_u) then { nothing with wr = one } else rej
      else if low8 = 0
      then { nothing with err_clr = true }
      else rej
    | _ -> rej)
;;

let opdec_inputs =
  [ "rst_sync_n"; "op_valid"; "op_type"; "op_addr"; "op_data"; "scrub"; "halted"; "tx_count"; "rx_count"; "osel_uo"
  ; "vpin_od" ]
;;

let drive_dec s st op =
  set s "op_valid" 1 (b2i op.valid);
  set s "op_type" 3 op.ty;
  set s "op_addr" 10 op.addr;
  set s "op_data" 16 op.data;
  set s "scrub" 1 (b2i st.scrub);
  set s "halted" 3 st.halted;
  set s "tx_count" 12 (st.tx.(0) lor (st.tx.(1) lsl 4) lor (st.tx.(2) lsl 8));
  set s "rx_count" 12 (st.rx.(0) lor (st.rx.(1) lsl 4) lor (st.rx.(2) lsl 8));
  set s "osel_uo" 35 (Array.fold_left (fun (k, acc) c -> k + 1, acc lor (c lsl (5 * k))) (0, 0) st.uo |> snd);
  set s "vpin_od" 12 st.od
;;

(* one cycle: compare every output with the reference; returns the next OP_REJ of the reference *)
let dec_cycle s ~what st op ~rej =
  drive_dec s st op;
  before s;
  let e = ref_decode p0 st op in
  let chk name want = eq s ~what name (get s name) want in
  chk "start" e.start;
  chk "stop" e.stop;
  chk "step" e.step;
  chk "reset" e.reset;
  chk "mode" e.mode;
  if e.mode <> 0 then chk "mode_val" (b2i e.mode_val);
  chk "wr" e.wr;
  chk "wcfg" e.wcfg;
  chk "chip_wr" (b2i e.chip_wr);
  chk "push" e.push;
  chk "pop" e.pop;
  chk "wprog" e.wprog;
  chk "host_set" e.host_set;
  chk "host_clr" e.host_clr;
  chk "clear_latch" (b2i e.clear_latch);
  chk "err_clr" (b2i e.err_clr);
  chk "reject" (b2i e.reject);
  chk "op_rej" (b2i rej);
  if e.wr <> 0
  then (
    chk "wr_idx" (op.addr land 7);
    chk "wr_data" op.data);
  if e.wcfg <> 0 || e.chip_wr
  then (
    chk "wcfg_addr" (op.addr land 0x3F);
    chk "wcfg_data" op.data);
  if e.push <> 0 then chk "push_data" op.data;
  if e.wprog <> 0
  then (
    chk "prog_addr" (op.addr land 0xFF);
    chk "prog_data" op.data);
  edge s;
  if e.reject then true else if e.err_clr && bit op.data 0 then false else rej
;;

let st_idle () = { halted = 7; tx = [| 0; 0; 0 |]; rx = [| 0; 0; 0 |]; uo = Array.make 7 0; od = 0; scrub = false }

let rand_state rng =
  let pick l = List.nth l (Random.State.int rng (List.length l)) in
  { halted = Random.State.int rng 8
  ; tx = Array.init 3 (fun _ -> pick [ 0; 0; 1; 4; 7; 8; 8 ])
  ; rx = Array.init 3 (fun _ -> pick [ 0; 0; 1; 3; 8 ])
  ; uo = Array.init 7 (fun _ -> if Random.State.int rng 3 = 0 then Random.State.int rng 32 else pick [ 0; 1; 2; 5; 13; 14 ])
  ; od = (if Random.State.bool rng then 0 else Random.State.int rng 4096)
  ; scrub = Random.State.int rng 10 = 0
  }
;;

let rand_op rng =
  let r = Random.State.int rng in
  let ty = r 8 in
  let u = if r 5 = 0 then 3 else r 3 in
  let rare_nz w = if r 8 = 0 then 1 + r (mask w) else 0 in
  let addr, data =
    match ty with
    | 0 -> (u lsl 8) lor r 256, r 65536
    | 1 ->
      let a = if r 3 = 0 then r 64 else List.nth [ 0; 1; 2; 3; 4; 5; 0x11; 0x12; 0x13; 0x15; 0x18; 0x19 ] (r 12) in
      (u lsl 8) lor (rare_nz 2 lsl 6) lor a, (if r 2 = 0 then r 65536 else r 64)
    | 2 -> (u lsl 8) lor (rare_nz 4 lsl 4) lor (if r 4 = 0 then r 16 else 1 + r 6), rare_nz 16
    | 3 -> (u lsl 8) lor rare_nz 8, r 65536
    | 4 -> (u lsl 8) lor rare_nz 8, rare_nz 16
    | 5 -> (if r 6 = 0 then r 1024 else 0), (if r 8 = 0 then 0 else r 65536)
    | 6 -> (u lsl 8) lor (if r 6 = 0 then r 256 else r 6), r 65536
    | _ -> r 1024, r 65536
  in
  { valid = r 8 <> 0; ty; addr; data }
;;

let group_opdec ~variant =
  let s = make ~tag:"opdec" ~good:(variant = Op_decode.Variant.Good) ~inputs:opdec_inputs (Op_decode.circuit ~variant ()) in
  set s "op_valid" 1 0;
  module_reset s;
  let rej = ref false in
  let cyc what st op = rej := dec_cycle s ~what st op ~rej:!rej in
  let hal = st_idle () in
  let run_ = { hal with halted = 0 } in
  (* directed: each Totality row (A.8) with its accepted neighbour; the expectation is also stated literally *)
  let directed =
    [ "row 1 type 7", hal, { valid = true; ty = 7; addr = 0; data = 0 }, true
    ; "row 2 unassigned (0, 7)", hal, { valid = true; ty = 2; addr = 0x007; data = 0 }, true
    ; "row 2 unassigned (3, 2)", hal, { valid = true; ty = 2; addr = 0x302; data = 0 }, true
    ; "row 2 addr[7:4]", hal, { valid = true; ty = 2; addr = 0x011; data = 0 }, true
    ; "row 2 data", hal, { valid = true; ty = 2; addr = 0x001; data = 1 }, true
    ; "START halted core 0", hal, { valid = true; ty = 2; addr = 0x001; data = 0 }, false
    ; "clear latch (3, 1)", hal, { valid = true; ty = 2; addr = 0x301; data = 0 }, false
    ; "row 3 write program core 3", hal, { valid = true; ty = 0; addr = 0x305; data = 0x1234 }, true
    ; "row 3 push core 3", hal, { valid = true; ty = 3; addr = 0x300; data = 1 }, true
    ; "row 3 pop core 3", { hal with rx = [| 1; 1; 1 |] }, { valid = true; ty = 4; addr = 0x300; data = 0 }, true
    ; "write program core 2", hal, { valid = true; ty = 0; addr = 0x2FF; data = 0xBEEF }, false
    ; "row 5 write config addr[7:6]", hal, { valid = true; ty = 1; addr = 0x040; data = 0 }, true
    ; "write config core 1 0x00", hal, { valid = true; ty = 1; addr = 0x100; data = 7 }, false
    ; "row 6 push addr[7:0]", hal, { valid = true; ty = 3; addr = 0x001; data = 1 }, true
    ; "row 6 pop addr[7:0]", { hal with rx = [| 1; 1; 1 |] }, { valid = true; ty = 4; addr = 0x101; data = 0 }, true
    ; "row 6 pop data", { hal with rx = [| 1; 1; 1 |] }, { valid = true; ty = 4; addr = 0x100; data = 1 }, true
    ; "row 7 write events addr", hal, { valid = true; ty = 5; addr = 0x001; data = 0x0101 }, true
    ; "row 7 write events data 0", hal, { valid = true; ty = 5; addr = 0; data = 0 }, true
    ; "write events 0x0101", hal, { valid = true; ty = 5; addr = 0; data = 0x0101 }, false
    ; "row 8 write program to a running core", run_, { valid = true; ty = 0; addr = 0x010; data = 1 }, true
    ; "row 9 push into a full TX FIFO", { hal with tx = [| 8; 0; 0 |] }, { valid = true; ty = 3; addr = 0x000; data = 1 }, true
    ; "push with TX count 7", { hal with tx = [| 7; 0; 0 |] }, { valid = true; ty = 3; addr = 0x000; data = 1 }, false
    ; "row 10 pop from an empty RX FIFO", hal, { valid = true; ty = 4; addr = 0x200; data = 0 }, true
    ; "pop with RX count 1", { hal with rx = [| 0; 0; 1 |] }, { valid = true; ty = 4; addr = 0x200; data = 0 }, false
    ; "A.7 START running", run_, { valid = true; ty = 2; addr = 0x101; data = 0 }, true
    ; "A.7 STEP running", run_, { valid = true; ty = 2; addr = 0x103; data = 0 }, true
    ; "A.7 MODE DRIVE running", run_, { valid = true; ty = 2; addr = 0x105; data = 0 }, true
    ; "A.7 MODE SHADOW running", run_, { valid = true; ty = 2; addr = 0x206; data = 0 }, true
    ; "MODE SHADOW halted", hal, { valid = true; ty = 2; addr = 0x206; data = 0 }, false
    ; "STOP running", run_, { valid = true; ty = 2; addr = 0x002; data = 0 }, false
    ; "STOP halted (no effect, not rejected)", hal, { valid = true; ty = 2; addr = 0x002; data = 0 }, false
    ; "RESET running", run_, { valid = true; ty = 2; addr = 0x004; data = 0 }, false
    ; "A.7 PC write running", run_, { valid = true; ty = 6; addr = 0x003; data = 5 }, true
    ; "PC write halted", hal, { valid = true; ty = 6; addr = 0x003; data = 5 }, false
    ; "X write running", run_, { valid = true; ty = 6; addr = 0x000; data = 5 }, false
    ; "FLAG_CLR write", run_, { valid = true; ty = 6; addr = 0x104; data = 0xFFFF }, false
    ; "A.7 register index 5", hal, { valid = true; ty = 6; addr = 0x005; data = 0 }, true
    ; "A.7 chip register index 1", hal, { valid = true; ty = 6; addr = 0x301; data = 1 }, true
    ; "A.7 config unused address 0x07", hal, { valid = true; ty = 1; addr = 0x007; data = 0 }, true
    ; "A.7 shadow field on core 1", hal, { valid = true; ty = 1; addr = 0x118; data = 1 }, true
    ; "shadow field on core 0", hal, { valid = true; ty = 1; addr = 0x018; data = 1 }, false
    ]
  in
  List.iter
    (fun (what, st, op, want_rej) ->
      let e = ref_decode p0 st op in
      Check.check (e.reject = want_rej) "opdec %s: the transcription says reject=%b, the row says %b" what e.reject want_rej;
      cyc what st op;
      (* a cycle without an OP: OP_REJ is sticky *)
      cyc (what ^ ", next cycle") st { op with valid = false };
      (* ERR_CLR with data[0] = 1 clears it; with data[0] = 0 it does not *)
      cyc (what ^ ", ERR_CLR data 0") st { valid = true; ty = 6; addr = 0x300; data = 0xFFFE };
      cyc (what ^ ", ERR_CLR data 1") st { valid = true; ty = 6; addr = 0x300; data = 1 })
    directed;
  (* the scrub gate: every OP class during the scrub has no output and leaves OP_REJ *)
  cyc "a rejected OP before the scrub test" hal { valid = true; ty = 7; addr = 0; data = 0 };
  List.iter
    (fun (what, _, op, _) -> cyc ("scrub: " ^ what) { hal with scrub = true } op)
    directed;
  cyc "ERR_CLR after the scrub test" hal { valid = true; ty = 6; addr = 0x300; data = 1 };
  List.iter (fun (what, _, op, _) -> cyc ("scrub, OP_REJ 0: " ^ what) { hal with scrub = true } op) directed;
  (* random *)
  let rng = Random.State.make [| 2; 7 |] in
  for k = 1 to 60000 do
    cyc (Printf.sprintf "random %d" k) (rand_state rng) (rand_op rng)
  done;
  (* a mid-run reset clears OP_REJ *)
  cyc "reject before reset" hal { valid = true; ty = 7; addr = 0; data = 0 };
  set s "op_valid" 1 0;
  module_reset s;
  rej := false;
  cyc "after reset" hal { valid = false; ty = 0; addr = 0; data = 0 }
;;

(* ------------------------------------------------------------------------------------------------ *)
(* scrub: the controller and the program-port multiplexer (isa §3.3.3, §3.13.3; RD-71)              *)

let group_scrub ~variant =
  let s =
    make
      ~tag:"scrub"
      ~good:(variant = Scrub.Variant.Good)
      ~inputs:[ "rst_sync_n"; "wprog"; "wprog_addr"; "wprog_data"; "core_ren"; "core_addr" ]
      (Scrub.circuit ~variant ())
  in
  let rng = Random.State.make [| 3; 11 |] in
  let r = Random.State.int rng in
  let port ~what (men, wen, ren, addr, din) =
    eq s ~what "port_men" (get s "port_men") men;
    eq s ~what "port_wen" (get s "port_wen") wen;
    eq s ~what "port_ren" (get s "port_ren") ren;
    eq s ~what "port_addr" (get s "port_addr") addr;
    eq s ~what "port_din" (get s "port_din") din
  in
  (* one cycle R+k with random inputs; the expected row of §3.3.3 *)
  let cycle ~tag k =
    let wprog = r 3 = 0
    and waddr = r 256
    and wdata = 1 + r 65535
    and ren = r 2
    and caddr = r 256 in
    set s "wprog" 1 (b2i wprog);
    set s "wprog_addr" 8 waddr;
    set s "wprog_data" 16 wdata;
    set s "core_ren" 1 ren;
    set s "core_addr" 8 caddr;
    before s;
    let what = Printf.sprintf "%s R+%d" tag k in
    let active = k < 256 in
    eq s ~what "scrub_addr" (get s "scrub_addr") (min k 256);
    eq s ~what "active" (get s "active") (b2i active);
    if active
    then port ~what (1, 1, 0, k, 0)
    else if wprog
    then port ~what (1, 1, 0, waddr, wdata)
    else port ~what (1, 0, ren, caddr, 0);
    edge s
  in
  module_reset s;
  for k = 0 to 600 do
    cycle ~tag:"power-on" k
  done;
  (* a reset in mid-scrub: rst_sync_n low for 2 cycles (no Cyclesim.reset: the synchronous clear), then release *)
  module_reset s;
  for k = 0 to 99 do
    cycle ~tag:"second" k
  done;
  set s "rst_sync_n" 1 0;
  for j = 1 to 2 do
    set s "wprog" 1 1;
    set s "core_ren" 1 1;
    before s;
    let what = Printf.sprintf "rst_sync_n low %d" j in
    eq s ~what "port_men" (get s "port_men") 0;
    eq s ~what "port_wen" (get s "port_wen") 0;
    eq s ~what "port_ren" (get s "port_ren") 0;
    edge s
  done;
  set s "rst_sync_n" 1 1;
  for k = 0 to 300 do
    cycle ~tag:"after a mid-scrub reset" k
  done
;;

(* ------------------------------------------------------------------------------------------------ *)
(* latch: the divergence latch against a transcription of §8.9.2-8.9.7 and §3.14.7                  *)

type entry =
  { kind : int
  ; cycle : int
  ; core : int
  ; pc : int
  ; vpin : int
  ; expected : int
  ; observed : int
  ; err : int
  ; code : int
  }

let empty_e = { kind = 0; cycle = 0; core = 0; pc = 0; vpin = 0; expected = 0; observed = 0; err = 0; code = 0 }

type lst =
  { mutable l : entry
  ; mutable divcnt : int
  ; mutable tp0 : bool
  ; mutable tp1 : bool
  }

(* one cycle's inputs *)
type lin =
  { cnt : int
  ; pcs : int array
  ; op_reset : int
  ; fw : int (* bit n: instruction event of core n *)
  ; codes : int array
  ; pin_count : int (* core 0's pin events *)
  ; pin : entry (* their head: kind, vpin, expected, observed, err, code *)
  ; clear : bool
  }

let no_in cnt =
  { cnt; pcs = [| 0; 0; 0 |]; op_reset = 0; fw = 0; codes = [| 0; 0; 0 |]; pin_count = 0; pin = empty_e; clear = false }
;;

(* §8.9.3: the events of the cycle in priority order (core 0, 1, 2; pin events before the instruction event; core
   0's pin events dropped under its RESET, §3.14.7) and their number; returns (head option, number, latched mask) *)
let ref_events x =
  let evs = ref [] and n = ref 0 in
  for c = 2 downto 0 do
    if bit x.fw c
    then (
      incr n;
      evs := { empty_e with kind = 3; cycle = x.cnt; core = c; pc = x.pcs.(c); code = x.codes.(c) } :: !evs);
    if c = 0 && x.pin_count > 0 && not (bit x.op_reset 0)
    then (
      n := !n + x.pin_count;
      evs := { x.pin with cycle = x.cnt; core = 0; pc = x.pcs.(0) } :: !evs)
  done;
  (match !evs with
   | h :: _ -> Some h
   | [] -> None), !n
;;

(* the outputs of cycle c (before the edge) and the state at c+1 *)
let ref_latch st x =
  let head, n = ref_events x in
  let written = (st.l.kind = 0 || x.clear) && head <> None in
  let latched = if written then 1 lsl (Option.get head).core else 0 in
  let outs = st.l, st.divcnt, st.tp0, st.tp1, latched in
  let base = if x.clear then 0 else st.divcnt in
  st.l <- (if written then Option.get head else if x.clear then empty_e else st.l);
  st.divcnt <- min 255 (base + n);
  st.tp1 <- st.tp0;
  st.tp0 <- written;
  outs
;;

let drive_latch s x =
  set s "cnt" 32 x.cnt;
  set s "pcs" 24 (x.pcs.(0) lor (x.pcs.(1) lsl 8) lor (x.pcs.(2) lsl 16));
  set s "op_reset" 3 x.op_reset;
  set s "fw_event" 3 x.fw;
  set s "fw_code" 24 (x.codes.(0) lor (x.codes.(1) lsl 8) lor (x.codes.(2) lsl 16));
  set s "clear" 1 (b2i x.clear);
  set s "pin0_count" 4 x.pin_count;
  set s "pin0_kind" 2 x.pin.kind;
  set s "pin0_vpin" 2 x.pin.vpin;
  set s "pin0_expected" 1 x.pin.expected;
  set s "pin0_observed" 1 x.pin.observed;
  set s "pin0_err" 9 x.pin.err;
  set s "pin0_code" 8 x.pin.code
;;

let latch_cycle s st ~what x =
  drive_latch s x;
  before s;
  let l, divcnt, tp0, tp1, latched = ref_latch st x in
  let chk name want = eq s ~what name (get s name) want in
  chk "kind" l.kind;
  chk "cycle" l.cycle;
  chk "core" l.core;
  chk "pc" l.pc;
  chk "vpin" l.vpin;
  chk "expected" l.expected;
  chk "observed" l.observed;
  chk "err" l.err;
  chk "code" l.code;
  chk "divcnt" divcnt;
  chk "tp0" (b2i tp0);
  chk "tp1" (b2i tp1);
  chk "attn" (b2i (l.kind <> 0));
  chk "trig_out" (b2i (tp0 || tp1));
  chk "latched" latched;
  edge s
;;

let rand_lin rng ~cnt ~dense ~clears =
  let r = Random.State.int rng in
  let p k = r 1000 < k in
  let ev = if dense then 500 else 60 in
  { cnt
  ; pcs = Array.init 3 (fun _ -> r 256)
  ; op_reset = (if p 50 then 1 + r 7 else 0)
  ; fw = (b2i (p ev)) lor (b2i (p ev) lsl 1) lor (b2i (p ev) lsl 2)
  ; codes = Array.init 3 (fun _ -> if r 2 = 0 then 0x40 else r 64)
  ; pin_count = (if p ev then 1 + r 12 else 0)
  ; pin =
      { empty_e with
        kind = 1 + r 3
      ; vpin = r 4
      ; expected = r 2
      ; observed = r 2
      ; err = r 512
      ; code = (if r 2 = 0 then 0 else 0x41)
      }
  ; clear = clears && p 40
  }
;;

let group_latch ~variant =
  let s =
    make
      ~tag:"latch"
      ~good:(variant = Div_latch.Variant.Good)
      ~inputs:
        [ "rst_sync_n"; "cnt"; "pcs"; "op_reset"; "fw_event"; "fw_code"; "clear"; "pin0_count"; "pin0_kind"; "pin0_vpin"
        ; "pin0_expected"; "pin0_observed"; "pin0_err"; "pin0_code" ]
      (Div_latch.circuit ~variant ())
  in
  let fresh () = { l = empty_e; divcnt = 0; tp0 = false; tp1 = false } in
  let st = ref (fresh ()) in
  let reset () =
    drive_latch s (no_in 0);
    module_reset s;
    st := fresh ()
  in
  let cyc what x = latch_cycle s !st ~what x in
  (* directed (literal expectations, §8.9.3-8.9.7) *)
  reset ();
  let c0 = 1000 in
  let ev c = { (no_in c) with fw = 2; pcs = [| 0; 0x21; 0 |]; codes = [| 0; 7; 0 |] } in
  (* an event in c: ATTN from c+1, TRIG_OUT in c+1 and c+2 only *)
  cyc "no event" (no_in (c0 - 1));
  cyc "event in c (core 1, ASSERT #7)" (ev c0);
  List.iteri
    (fun d (attn, trig) ->
      drive_latch s (no_in (c0 + 1 + d));
      before s;
      let what = Printf.sprintf "c+%d" (d + 1) in
      eq s ~what "attn" (get s "attn") attn;
      eq s ~what "trig_out" (get s "trig_out") trig;
      edge s)
    [ 1, 1; 1, 1; 1, 0; 1, 0 ];
  st := { l = { empty_e with kind = 3; cycle = c0; core = 1; pc = 0x21; code = 7 }; divcnt = 1; tp0 = false; tp1 = false };
  cyc "the latch holds the entry of c" (no_in (c0 + 5));
  (* a later event does not change a non-empty latch; the counter counts it *)
  cyc "a later event of core 0" { (no_in (c0 + 6)) with fw = 1; codes = [| 0x40; 0; 0 |] };
  cyc "after it" (no_in (c0 + 7));
  (* clear in h with no event, event in h+1: ATTN low in h+1 only *)
  cyc "clear in h" { (no_in (c0 + 8)) with clear = true };
  drive_latch s (ev (c0 + 9));
  before s;
  eq s ~what:"h+1 (event)" "attn" (get s "attn") 0;
  eq s ~what:"h+1 (event)" "divcnt" (get s "divcnt") 0;
  ignore (ref_latch !st (ev (c0 + 9)) : entry * int * bool * bool * int);
  edge s;
  drive_latch s (no_in (c0 + 10));
  before s;
  eq s ~what:"h+2" "attn" (get s "attn") 1;
  ignore (ref_latch !st (no_in (c0 + 10)) : entry * int * bool * bool * int);
  edge s;
  for d = 11 to 13 do
    cyc (Printf.sprintf "c0+%d" d) (no_in (c0 + d))
  done;
  (* writes in c and c+1 (the second through a clear plus an event): TRIG_OUT high in c+1 .. c+3 *)
  reset ();
  let trig = ref [] in
  let step x =
    drive_latch s x;
    before s;
    trig := get s "trig_out" :: !trig;
    ignore (ref_latch !st x : entry * int * bool * bool * int);
    edge s
  in
  step (ev 10);
  step { (ev 11) with clear = true };
  List.iter (fun c -> step (no_in c)) [ 12; 13; 14; 15 ];
  Check.check (List.rev !trig = [ 0; 1; 1; 1; 0; 0 ]) "latch merged writes: TRIG_OUT in c..c+5 = %s, expected 0 1 1 1 0 0"
    (String.concat " " (List.map string_of_int (List.rev !trig)));
  (* priority: core 0's pin event, core 0's instruction event, core 1, core 2 *)
  let pin = { empty_e with kind = 2; vpin = 3; expected = 1; observed = 0; err = 0x1F5; code = 0 } in
  let all c = { (no_in c) with fw = 7; codes = [| 0x40; 9; 0x40 |]; pcs = [| 1; 2; 3 |]; pin_count = 2; pin } in
  List.iter
    (fun (what, x, want_core, want_kind) ->
      reset ();
      drive_latch s x;
      before s;
      ignore (ref_latch !st x : entry * int * bool * bool * int);
      edge s;
      drive_latch s (no_in 0);
      before s;
      eq s ~what "core" (get s "core") want_core;
      eq s ~what "kind" (get s "kind") want_kind;
      edge s)
    [ "every source", all 5, 0, 2
    ; "core 0 without pins", { (all 5) with pin_count = 0 }, 0, 3
    ; "core 0 pins under RESET of core 0", { (all 5) with op_reset = 1; fw = 6 }, 1, 3
    ; "cores 1 and 2", { (all 5) with pin_count = 0; fw = 6 }, 1, 3
    ; "core 2 only", { (all 5) with pin_count = 0; fw = 4 }, 2, 3
    ];
  (* saturation: 15 events per cycle for 20 cycles *)
  reset ();
  for k = 1 to 20 do
    cyc (Printf.sprintf "15 events, cycle %d" k) { (all k) with fw = 7; pin_count = 12 }
  done;
  cyc "after saturation" (no_in 21);
  (* random: 2 seeds; sparse with clears and resets, then dense without clears *)
  List.iter
    (fun seed ->
      reset ();
      let rng = Random.State.make [| seed; 5 |] in
      let cnt0 = Random.State.bits rng in
      for k = 1 to 20000 do
        let dense = k mod 5000 > 4500 in
        cyc
          (Printf.sprintf "seed %d cycle %d" seed k)
          (rand_lin rng ~cnt:((cnt0 + k) land 0xFFFFFFFF) ~dense ~clears:(not dense))
      done)
    [ 1; 2 ];
  (* a mid-run reset empties everything *)
  cyc "event before reset" (ev 3);
  reset ();
  cyc "after reset" (no_in 0)
;;

(* ------------------------------------------------------------------------------------------------ *)
(* bound: the boundary through its input ports only (M, OP, clk, rst_sync; RD-72)                    *)

let bound_inputs = [ "rst_sync_n"; "ext"; "op_valid"; "op_type"; "op_addr"; "op_data" ]

type bsim =
  { b : sim
  ; ext : int (* M, held constant *)
  ; mutable k : int (* cycles since R *)
  }

(* OP encodings of A.8 *)
let op_wprog n pc w = 0, (n lsl 8) lor pc, w
let op_cfg u a d = 1, (u lsl 8) lor a, d
let op_ctrl u sub = 2, (u lsl 8) lor sub, 0
let op_push n d = 3, n lsl 8, d
let op_pop n = 4, n lsl 8, 0
let op_wevt d = 5, 0, d
let op_wreg u idx d = 6, (u lsl 8) lor idx, d
let start n = op_ctrl n 1
let stop n = op_ctrl n 2
let core_reset n = op_ctrl n 4
let to_drive n = op_ctrl n 5
let to_shadow n = op_ctrl n 6
let clear_latch = op_ctrl 3 1
let err_clr = op_wreg 3 0 1
let jmp_always t = Core_ref.jmp 5 t

let b_ops t = function
  | None -> set t.b "op_valid" 1 0
  | Some (ty, addr, data) ->
    set t.b "op_valid" 1 1;
    set t.b "op_type" 3 ty;
    set t.b "op_addr" 10 addr;
    set t.b "op_data" 16 data
;;

let rmap_word t ra = get_slice t.b "rmap" ~lo:(16 * ra) ~w:16

(* the program-port row of a cycle without an OP after the scrub (§3.3.3): MEN 1, WEN 0, REN and ADDR the core's *)
let port_idle t ~what =
  for n = 0 to 2 do
    let p f = node_v t.b (Printf.sprintf "prog%d_%s" n f) in
    let c f = node_v t.b (Printf.sprintf "core%d_req_%s" n f) in
    eq t.b ~what (Printf.sprintf "prog%d_men" n) (p "men") 1;
    eq t.b ~what (Printf.sprintf "prog%d_wen" n) (p "wen") 0;
    eq t.b ~what (Printf.sprintf "prog%d_ren" n) (p "ren") (c "ren");
    eq t.b ~what (Printf.sprintf "prog%d_addr" n) (p "addr") (c "addr");
    eq t.b ~what (Printf.sprintf "prog%d_din" n) (p "din") 0
  done
;;

(* one cycle with an optional OP; [f] runs before the edge *)
let bcyc ?op ?(f = fun _ -> ()) t =
  set t.b "ext" 13 t.ext;
  b_ops t op;
  before t.b;
  let what = Printf.sprintf "R+%d" t.k in
  if op = None && t.k >= 256 then port_idle t ~what;
  f what;
  edge t.b;
  t.k <- t.k + 1
;;

(* wait at most [bound] cycles (no OP) for [cond] before the edge; then [f] in that cycle. false at the bound *)
let wait_for t ~bound ~what cond f =
  let found = ref false
  and n = ref 0 in
  while (not !found) && !n < bound do
    incr n;
    set t.b "ext" 13 t.ext;
    b_ops t None;
    before t.b;
    if cond ()
    then (
      found := true;
      f ());
    edge t.b;
    t.k <- t.k + 1
  done;
  Check.check !found "%s %s: not seen within %d cycles" t.b.tag what bound;
  !found
;;

(* a fresh boundary after reset, through the scrub: an OP of every class in every scrub cycle has no effect.
   [core_variants] and [ext] (M, held from the reset on; default 0) since 2026-11-22 for group corevar (19.1) *)
let boot ?core_variants ?(ext = 0) ~variant ~tag () =
  let b =
    make ~tag ~good:(variant = Boundary.Variant.Good) ~inputs:bound_inputs (Boundary.circuit ~variant ?core_variants ())
  in
  let t = { b; ext; k = 0 } in
  set b "op_valid" 1 0;
  module_reset b;
  let scrub_ops =
    [| start 0; op_wprog 1 5 0xFFFF; op_cfg 3 0 13; op_wevt 0x00FF; op_push 2 1; op_wreg 0 0 9; (7, 0, 0); to_shadow 0
     ; clear_latch; core_reset 1; op_ctrl 3 9 |]
  in
  for a = 0 to 255 do
    bcyc t ~op:scrub_ops.(a mod Array.length scrub_ops) ~f:(fun what ->
      eq b ~what "busy" (get b "busy") 1;
      eq b ~what "chip_scrub_addr" (node_v b "chip_scrub_addr") a;
      for n = 0 to 2 do
        List.iter
          (fun (fld, want) ->
            let nm = Printf.sprintf "prog%d_%s" n fld in
            eq b ~what nm (node_v b nm) want)
          [ "men", 1; "wen", 1; "ren", 0; "addr", a; "din", 0 ]
      done)
  done;
  bcyc t ~f:(fun what ->
    let what = what ^ " (scrub done)" in
    eq b ~what "busy" (get b "busy") 0;
    eq b ~what "CHIP_STAT" (rmap_word t 0x31) 0;
    eq b ~what "chip_scrub_addr" (node_v b "chip_scrub_addr") 256;
    eq b ~what "op_rej" (get b "op_rej") 0;
    eq b ~what "halted" (get b "halted") 7;
    eq b ~what "EVT" (rmap_word t 0x30) 0;
    eq b ~what "tx_count" (get b "tx_count") 0;
    eq b ~what "uo_out_lo" (get b "uo_out_lo") 0;
    eq b ~what "core0_mode" (node_v b "core0_mode") 0;
    eq b ~what "chip_osel_uo_0" (node_v b "chip_osel_uo_0") 0;
    eq b ~what "chip_latch_kind" (node_v b "chip_latch_kind") 0;
    eq b ~what "chip_divcnt" (node_v b "chip_divcnt") 0);
  t
;;

(* write a program through write-program OPs; each cycle drives macro n's port with the word *)
let load t n words =
  List.iteri
    (fun pc w ->
      bcyc t ~op:(op_wprog n pc w) ~f:(fun what ->
        let what = Printf.sprintf "%s write program core %d pc %d" what n pc in
        for m = 0 to 2 do
          let p f = node_v t.b (Printf.sprintf "prog%d_%s" m f) in
          eq t.b ~what (Printf.sprintf "prog%d_wen" m) (p "wen") (b2i (m = n));
          if m = n
          then (
            eq t.b ~what "men" (p "men") 1;
            eq t.b ~what "ren" (p "ren") 0;
            eq t.b ~what "addr" (p "addr") pc;
            eq t.b ~what "din" (p "din") w)
        done))
    words
;;

let expect_rej t ~what op =
  bcyc t ~op;
  bcyc t ~f:(fun w -> eq t.b ~what:(w ^ " " ^ what) "op_rej" (get t.b "op_rej") 1);
  bcyc t ~op:err_clr;
  bcyc t ~f:(fun w -> eq t.b ~what:(w ^ " ERR_CLR after " ^ what) "op_rej" (get t.b "op_rej") 0)
;;

let bound_main ~variant =
  let t = boot ~variant ~tag:"bound" () in
  let b = t.b in
  let nd = node_v b in
  load t 0 [ Core_ref.setk 2 0xF 0xF; jmp_always 1 ];
  load t 1 [ Core_ref.fail 7; jmp_always 1 ];
  load t 2 [ 0x0000 ];
  (* chip selects: uo0 = core 0 vpin 0 (code 1), uo1 = ATTN (13), uo2 = TRIG_OUT (14); uio0 = core 0 vpin 1 (2) *)
  bcyc t ~op:(op_cfg 3 0 (1 lor (13 lsl 5) lor (14 lsl 10)));
  bcyc t ~op:(op_cfg 3 3 2);
  bcyc t ~f:(fun what ->
    eq b ~what "chip_osel_uo_0" (nd "chip_osel_uo_0") 1;
    eq b ~what "chip_osel_uo_1" (nd "chip_osel_uo_1") 13;
    eq b ~what "chip_osel_uo_2" (nd "chip_osel_uo_2") 14;
    eq b ~what "chip_osel_uio_0" (nd "chip_osel_uio_0") 2;
    eq b ~what "osel_uo" (get b "osel_uo") (1 lor (13 lsl 5) lor (14 lsl 10));
    eq b ~what "op_rej" (get b "op_rej") 0);
  (* START core 0: SETX drives vpins 0..3 out 1, oe 1 *)
  bcyc t ~op:(start 0);
  bcyc t ~f:(fun what ->
    eq b ~what "halted after START" (get b "halted") 6;
    eq b ~what "ran" (get b "ran") 1);
  ignore
    (wait_for t ~bound:10 ~what:"core 0 vpin 0 on uo_out[0]" (fun () -> get b "uo_out_lo" land 1 = 1) (fun () ->
       eq b ~what:"vpin 1 on uio[0]" "uio_oe" (get b "uio_oe" land 1) 1;
       eq b ~what:"vpin 1 on uio[0]" "uio_out" (get b "uio_out" land 1) 1)
     : bool);
  for _ = 1 to 5 do
    bcyc t
  done;
  (* rejections while running: MODE switch, write program, PC write; the target keeps its value *)
  bcyc t ~op:(to_shadow 0) ~f:(fun what -> eq b ~what "chip_op_reject" (nd "chip_op_reject") 1);
  bcyc t ~f:(fun what ->
    eq b ~what "op_rej after MODE switch of a running core" (get b "op_rej") 1;
    eq b ~what "core0_mode" (nd "core0_mode") 0;
    eq b ~what "uo_out_lo[0]" (get b "uo_out_lo" land 1) 1;
    eq b ~what "CHIP_STAT" (rmap_word t 0x31 land 1) 1);
  bcyc t ~op:err_clr;
  bcyc t ~f:(fun what -> eq b ~what "op_rej after ERR_CLR" (get b "op_rej") 0);
  bcyc t ~op:(op_wprog 0 7 0x1111) ~f:(fun what ->
    eq b ~what "prog0_wen (write program to a running core)" (nd "prog0_wen") 0);
  bcyc t ~f:(fun what -> eq b ~what "op_rej after write program to a running core" (get b "op_rej") 1);
  bcyc t ~op:err_clr;
  expect_rej t ~what:"PC write to a running core" (op_wreg 0 3 0x10);
  (* STOP; a HALTED DRIVE core keeps driving (P8) *)
  bcyc t ~op:(stop 0);
  ignore (wait_for t ~bound:5 ~what:"core 0 HALTED" (fun () -> get b "halted" land 1 = 1) (fun () -> ()) : bool);
  bcyc t ~f:(fun what -> eq b ~what "uo_out_lo[0] (halted, DRIVE)" (get b "uo_out_lo" land 1) 1);
  (* MODE SHADOW while HALTED: accepted; F-PASSIVE (b): every vpin of the core gated *)
  bcyc t ~op:(to_shadow 0);
  bcyc t ~f:(fun what ->
    eq b ~what "op_rej (MODE switch while HALTED)" (get b "op_rej") 0;
    eq b ~what "core0_mode" (nd "core0_mode") 1;
    eq b ~what "uo_out_lo[0] (SHADOW)" (get b "uo_out_lo" land 1) 0;
    eq b ~what "uio_oe[0] (SHADOW)" (get b "uio_oe" land 1) 0;
    eq b ~what "CORE_STAT[4]" ((rmap_word t 0x00 lsr 4) land 1) 1);
  bcyc t ~op:(to_drive 0);
  bcyc t ~f:(fun what ->
    eq b ~what "core0_mode (DRIVE)" (nd "core0_mode") 0;
    eq b ~what "uo_out_lo[0] (DRIVE)" (get b "uo_out_lo" land 1) 1);
  (* core 1: ASSERT #7 fails in its retire cycle c *)
  bcyc t ~op:(start 1);
  let c = ref (-1) in
  let retires n pc () = nd (Printf.sprintf "core%d_retire" n) = 1 && nd (Printf.sprintf "core%d_pc" n) = pc in
  ignore (wait_for t ~bound:10 ~what:"core 1 retires the ASSERT" (retires 1 0) (fun () -> c := get b "cnt") : bool);
  List.iteri
    (fun d trig ->
      bcyc t ~f:(fun what ->
        let what = Printf.sprintf "%s (c+%d after the ASSERT)" what (d + 1) in
        eq b ~what "uo_out_lo[1] ATTN" ((get b "uo_out_lo" lsr 1) land 1) 1;
        eq b ~what "uo_out_lo[2] TRIG_OUT" ((get b "uo_out_lo" lsr 2) land 1) trig;
        eq b ~what "attn" (get b "attn") 1))
    [ 1; 1; 0 ];
  bcyc t ~f:(fun what ->
    eq b ~what "chip_latch_kind" (nd "chip_latch_kind") 3;
    eq b ~what "chip_latch_core" (nd "chip_latch_core") 1;
    eq b ~what "chip_latch_code" (nd "chip_latch_code") 7;
    eq b ~what "chip_latch_pc" (nd "chip_latch_pc") 0;
    eq b ~what "chip_latch_cycle" (nd "chip_latch_cycle") !c;
    eq b ~what "chip_divcnt" (nd "chip_divcnt") 1;
    eq b ~what "DIV_CYC_H" (rmap_word t 0x32) ((!c lsr 16) land 0xFFFF);
    eq b ~what "DIV_CYC_L" (rmap_word t 0x33) (!c land 0xFFFF);
    eq b ~what "DIV_A" (rmap_word t 0x34) ((3 lsl 14) lor (1 lsl 12));
    eq b ~what "DIV_B" (rmap_word t 0x35) 0;
    eq b ~what "DIV_C" (rmap_word t 0x36) ((1 lsl 8) lor 7);
    eq b ~what "CHIP_STAT ATTN" ((rmap_word t 0x31 lsr 3) land 1) 1;
    eq b ~what "halted (core 1 keeps running: HALT_ON_DIV 0)" (get b "halted" land 2) 0);
  (* clear latch: empty, counter 0, ATTN low *)
  bcyc t ~op:clear_latch;
  bcyc t ~f:(fun what ->
    eq b ~what "chip_latch_kind after clear" (nd "chip_latch_kind") 0;
    eq b ~what "chip_divcnt after clear" (nd "chip_divcnt") 0;
    eq b ~what "uo_out_lo[1] after clear" ((get b "uo_out_lo" lsr 1) land 1) 0;
    eq b ~what "op_rej (clear latch is never rejected)" (get b "op_rej") 0);
  (* core 2: a trap (word 0x0000): FW 0x40, ILL, HALTED *)
  bcyc t ~op:(start 2);
  ignore (wait_for t ~bound:10 ~what:"core 2 traps" (fun () -> nd "core2_trap" = 1) (fun () -> c := get b "cnt") : bool);
  bcyc t ~f:(fun what ->
    eq b ~what "chip_latch_core" (nd "chip_latch_core") 2;
    eq b ~what "chip_latch_code" (nd "chip_latch_code") 0x40;
    eq b ~what "chip_latch_cycle" (nd "chip_latch_cycle") !c;
    eq b ~what "ill" (get b "ill") 4;
    eq b ~what "FLAGS core 2 [4] ILL, [3] OVERRUN" ((rmap_word t 0x29 lsr 3) land 3) 2;
    eq b ~what "halted bit 2" (get b "halted" land 4) 4);
  bcyc t ~op:clear_latch;
  (* write events: set then clear (A.6.6) *)
  bcyc t ~op:(op_wevt 0x0003);
  bcyc t ~op:(op_wevt 0x0100) ~f:(fun what -> eq b ~what "EVT after 0x0003" (rmap_word t 0x30) 3);
  bcyc t ~f:(fun what -> eq b ~what "EVT after 0x0100" (rmap_word t 0x30) 2);
  (* write register: X, Y of the halted core 2; read map *)
  bcyc t ~op:(op_wreg 2 0 0x1234);
  bcyc t ~op:(op_wreg 2 1 0x5678);
  bcyc t ~f:(fun what ->
    eq b ~what "X of core 2 (RA 0x22)" (rmap_word t 0x22) 0x1234;
    eq b ~what "Y of core 2 (RA 0x23)" (rmap_word t 0x23) 0x5678;
    eq b ~what "PARAM" (rmap_word t 0x3A) 0x2988;
    eq b ~what "PARAM2" (rmap_word t 0x3B) 0x29;
    eq b ~what "chip_param" (nd "chip_param") 0x2988;
    eq b ~what "chip_param2" (nd "chip_param2") 0x29;
    eq b ~what "ID_H (not in the boundary)" (rmap_word t 0x38) 0;
    eq b ~what "CORE_STAT core 2 (HALTED, RAN)" (rmap_word t 0x20) 0x08);
  expect_rej t ~what:"register index 5" (op_wreg 2 5 0);
  (* FIFO rows: 8 pushes accepted, the 9th rejected (row 9); a pop from the empty RX FIFO rejected (row 10) *)
  for j = 1 to 8 do
    bcyc t ~op:(op_push 2 (0x100 + j))
  done;
  bcyc t ~f:(fun what ->
    eq b ~what "tx_count core 2" ((get b "tx_count" lsr 8) land 0xF) 8;
    eq b ~what "FIFO_CNT core 2" (rmap_word t 0x28) 0x08;
    eq b ~what "op_rej after 8 pushes" (get b "op_rej") 0);
  expect_rej t ~what:"push into a full TX FIFO" (op_push 2 0x109);
  expect_rej t ~what:"pop from an empty RX FIFO" (op_pop 2);
  (* HALT_ON_DIV of core 1: the latched ASSERT halts it, PC = n1 *)
  bcyc t ~op:(stop 1);
  ignore (wait_for t ~bound:5 ~what:"core 1 HALTED" (fun () -> get b "halted" land 2 = 2) (fun () -> ()) : bool);
  bcyc t ~op:(op_wreg 1 3 0);
  bcyc t ~op:(op_cfg 1 0x15 1);
  bcyc t ~op:clear_latch;
  bcyc t ~f:(fun what ->
    eq b ~what "core1_pc after the PC write" (nd "core1_pc") 0;
    eq b ~what "op_rej" (get b "op_rej") 0);
  bcyc t ~op:(start 1);
  ignore (wait_for t ~bound:10 ~what:"core 1 retires the ASSERT again" (retires 1 0) (fun () -> ()) : bool);
  bcyc t ~f:(fun what ->
    eq b ~what "core 1 HALTED by HALT_ON_DIV" (get b "halted" land 2) 2;
    eq b ~what "core1_pc = n1" (nd "core1_pc") 1;
    eq b ~what "chip_latch_core" (nd "chip_latch_core") 1);
  (* the pads and the outputs for the recorder after all this *)
  bcyc t ~f:(fun what ->
    eq b ~what "pc" (get b "pc") (nd "core0_pc" lor (nd "core1_pc" lsl 8) lor (nd "core2_pc" lsl 16));
    eq b ~what "cnt" (get b "cnt") (nd "chip_cycle");
    eq b ~what "mask" (get b "mask") (nd "chip_rbe2"))
;;

(* OP-21 (u02; isa §3.14.7): a RESET OP of core 0 in the cycle h of its EVTS, failing ASSERT or trap drops that
   effect; core 1's event of h is kept. Core 1 starts one cycle earlier and runs a NOP first, so its event is in h too. *)
let op21 ~variant ~name ~w0 ~w1 ~event ~post =
  let t = boot ~variant ~tag:("bound op21 " ^ name) () in
  let b = t.b in
  let nd = node_v b in
  bcyc t ~op:(op_wevt 0x0001);
  load t 0 [ w0; jmp_always 1 ];
  load t 1 [ Core_ref.nop; w1; jmp_always 2 ];
  bcyc t ~op:(start 1);
  bcyc t ~op:(start 0);
  let found = ref false in
  for _ = 1 to 12 do
    if not !found
    then (
      set b "ext" 13 0;
      b_ops t None;
      before b;
      if event b 0
      then (
        found := true;
        b_ops t (Some (core_reset 0));
        before b;
        Check.check (event b 1) "bound op21 %s: core 1's event is not in the cycle of core 0's (test setup)" name);
      edge b;
      t.k <- t.k + 1)
  done;
  Check.check !found "bound op21 %s: core 0's event not seen within 12 cycles" name;
  bcyc t ~f:(fun what -> post b nd (what ^ " (h+1)"));
  bcyc t ~f:(fun what -> eq b ~what:(what ^ " (h+2)") "core 0 HALTED" (get b "halted" land 1) 1)
;;

let group_bound ~variant =
  bound_main ~variant;
  let at n = if n = 0 then 0 else 1 in
  let retire b n = node_v b (Printf.sprintf "core%d_retire" n) = 1 && node_v b (Printf.sprintf "core%d_pc" n) = at n in
  let trap b n = node_v b (Printf.sprintf "core%d_trap" n) = 1 && node_v b (Printf.sprintf "core%d_pc" n) = at n in
  op21 ~variant ~name:"EVTS" ~w0:(Core_ref.evts 0x02) ~w1:(Core_ref.evts 0x10) ~event:retire ~post:(fun b nd what ->
    eq b ~what "chip_evt (bit 1 dropped, bit 4 kept, bit 0 from the host)" (nd "chip_evt") 0x11);
  op21 ~variant ~name:"EVTC" ~w0:(Core_ref.evtc 0x01) ~w1:(Core_ref.evts 0x10) ~event:retire ~post:(fun b nd what ->
    eq b ~what "chip_evt (the clear of bit 0 dropped, bit 4 kept)" (nd "chip_evt") 0x11);
  op21 ~variant ~name:"ASSERT" ~w0:(Core_ref.fail 5) ~w1:(Core_ref.fail 6) ~event:retire ~post:(fun b nd what ->
    eq b ~what "chip_latch_core (core 1's entry)" (nd "chip_latch_core") 1;
    eq b ~what "chip_latch_code" (nd "chip_latch_code") 6;
    eq b ~what "chip_divcnt (core 0's event not counted)" (nd "chip_divcnt") 1;
    eq b ~what "chip_tp0" (nd "chip_tp0") 1);
  op21 ~variant ~name:"trap" ~w0:0x0000 ~w1:0x0000 ~event:trap ~post:(fun b nd what ->
    eq b ~what "chip_latch_core (core 1's trap)" (nd "chip_latch_core") 1;
    eq b ~what "chip_latch_code" (nd "chip_latch_code") 0x40;
    eq b ~what "chip_divcnt" (nd "chip_divcnt") 1;
    eq b ~what "ill (core 0 reset, core 1 trapped)" (get b "ill") 2);
  op21 ~variant ~name:"ASSERT alone" ~w0:(Core_ref.fail 5) ~w1:Core_ref.nop ~event:retire ~post:(fun b nd what ->
    eq b ~what "chip_latch_kind (no write)" (nd "chip_latch_kind") 0;
    eq b ~what "chip_divcnt" (nd "chip_divcnt") 0;
    eq b ~what "chip_tp0 (the TRIG_OUT write dropped)" (nd "chip_tp0") 0)
;;

(* ------------------------------------------------------------------------------------------------ *)
(* corevar, corevar_chip: the core-variant passthrough of Boundary and Chip (hw/README.md 19.1; main-session ruling
   41). Expected values from isa §6.10.1 (a = VIS[VP_A], b = VIS[VP_B]: J = (0, 1), K = (1, 0)), §2.9.2 (J, K
   are condition indices 14, 15, decoded per cycle from VIS), §4.2 (JMP: PC <- t when the condition holds, else n1). *)

module Core_units = R.Core_units

let corevar_names = [ "good"; "jk_swapped" ]

let core_variants_of = function
  | "jk_swapped" -> { Core_units.Variants.good with Core_units.Variants.core = R.Core.Variant.Jk_swapped }
  | _ -> Core_units.Variants.good
;;

(* the program of 19.1 (the same on every core) and where it parks *)
let corevar_prog =
  [ 0x00, Core_ref.jmp 14 0x10 (* JMP J, 0x10 *)
  ; 0x01, Core_ref.jmp 15 0x20 (* JMP K, 0x20 *)
  ; 0x02, jmp_always 0x30
  ; 0x10, jmp_always 0x10
  ; 0x20, jmp_always 0x20
  ; 0x30, jmp_always 0x30
  ]
;;

let ref_park ~a ~b = if a = 0 && b = 1 then 0x10 else if a = 1 && b = 0 then 0x20 else 0x30

let corevar_case ~vname ~a ~b =
  let tag = Printf.sprintf "corevar %s a=%d b=%d" vname a b in
  (* M[1] = a, M[2] = b: VIS[1] = a, VIS[2] = b (VIS[i] = M[i] for i < 5, hw/README.md 16.2.3) *)
  let t =
    boot ~core_variants:(core_variants_of vname) ~ext:((a lsl 1) lor (b lsl 2)) ~variant:Boundary.Variant.Good ~tag ()
  in
  let s = t.b in
  let nd = node_v s in
  for n = 0 to 2 do
    bcyc t ~op:(op_cfg n 0x11 0x0021) (* VPIN_IN: INSEL0 = 1, INSEL1 = 2 *);
    bcyc t ~op:(op_cfg n 0x13 0x0004) (* BE_PINS: VP_A = vpin 0, VP_B = vpin 1 *);
    List.iter (fun (pc, w) -> bcyc t ~op:(op_wprog n pc w)) corevar_prog
  done;
  bcyc t ~f:(fun what ->
    eq s ~what "op_rej after the setup" (get s "op_rej") 0;
    eq s ~what "halted after the setup" (get s "halted") 7;
    for n = 0 to 2 do
      (* vpin 0 = VIS[INSEL0] = VIS[1] = a, vpin 1 = VIS[2] = b, vpins 2, 3 = VIS[0] = M[0] = 0 *)
      let nm = Printf.sprintf "core%d_vis" n in
      eq s ~what nm (nd nm) (a lor (b lsl 1))
    done);
  for n = 0 to 2 do
    bcyc t ~op:(start n)
  done;
  let pcs () = List.init 3 (fun n -> nd (Printf.sprintf "core%d_pc" n)) in
  let parked () = List.for_all (fun pc -> pc = 0x10 || pc = 0x20 || pc = 0x30) (pcs ()) in
  ignore (wait_for t ~bound:40 ~what:"every core parked at 0x10, 0x20 or 0x30" parked (fun () -> ()) : bool);
  for _ = 1 to 4 do
    bcyc t
  done;
  bcyc t ~f:(fun what ->
    let want = ref_park ~a ~b in
    eq s ~what "halted (all three running)" (get s "halted") 0;
    List.iteri
      (fun n pc -> eq s ~what:(Printf.sprintf "%s a=%d b=%d" what a b) (Printf.sprintf "core%d_pc" n) pc want)
      (pcs ());
    eq s ~what "pc output" (get s "pc") (want lor (want lsl 8) lor (want lsl 16)))
;;

let group_corevar ~vname =
  List.iter (fun (a, b) -> corevar_case ~vname ~a ~b) [ 0, 1; 1, 0; 0, 0; 1, 1 ]
;;

(* the Verilog text of a circuit (as hw/gen/gen.ml writes it) *)
let verilog_of circuit =
  let f = Filename.temp_file "corevar" ".v" in
  Rtl.output ~output_mode:(To_file f) Verilog circuit;
  let text = Stdlib.In_channel.with_open_bin f Stdlib.In_channel.input_all in
  Sys.remove f;
  text
;;

let group_corevar_chip () =
  let synth = Chip.Config.synth in
  let v1 = verilog_of (Chip.circuit synth) in
  let v2 = verilog_of (Chip.circuit synth) in
  Check.check (v1 = v2)
    "corevar_chip: Chip.circuit Chip.Config.synth generated twice in one process gives different Verilog (the comparisons below mean nothing)";
  let vg = verilog_of (Chip.circuit ~core_variants:Core_units.Variants.good synth) in
  Check.check (vg = v1) "corevar_chip: Chip.circuit ~core_variants:Core_units.Variants.good changes the chip Verilog";
  let vj = verilog_of (Chip.circuit ~core_variants:(core_variants_of "jk_swapped") synth) in
  Check.check (vj <> v1)
    "corevar_chip: Chip.circuit ~core_variants with Jk_swapped gives the default Verilog: the variant did not reach the cores";
  Printf.printf "   corevar_chip: default %d bytes, good %d bytes, jk_swapped %d bytes\n%!" (String.length v1)
    (String.length vg) (String.length vj)
;;

(* ------------------------------------------------------------------------------------------------ *)
(* the chip (Chip.circuit Chip.Config.sim)                                                           *)

type chip =
  { c : sim
  ; rng : Random.State.t
  ; mutable ui : int
  ; mutable uio_in : int
  }

(* W4-H (hw/README.md 17.12): ui_in[7:5] are the host SPI pads; MISO answers frames and O7 since host_if exists, so the
   tests that require uo_out = 0 hold CS_n = 1 and SCK = 0 (MOSI and ui_in[4:0] random): [spi_idle v] *)
let spi_idle v = (v land 0x3F) lor 0x40

let chip_sim ~tag =
  let c = make ~tag ~good:true ~inputs:[ "rst_n"; "ui_in"; "uio_in" ] (Chip.circuit Chip.Config.sim) in
  { c; rng = Random.State.make [| 22 |]; ui = 0x40; uio_in = 0 }
;;

let chip_drive t =
  set t.c "ui_in" 8 t.ui;
  set t.c "uio_in" 8 t.uio_in
;;

(* rst_n low for n cycles (Cyclesim.reset without an edge, as test/rtl/test_chip.ml), then the two release edges;
   afterwards the state is the reset-release cycle R *)
let chip_reset t n =
  set t.c "rst_n" 1 0;
  for _ = 1 to n do
    chip_drive t;
    Cyclesim.reset t.c.sim;
    Cyclesim.cycle_after_clock_edge t.c.sim
  done;
  set t.c "rst_n" 1 1;
  for _ = 1 to 2 do
    chip_drive t;
    before t.c;
    edge t.c
  done
;;

let g2_names =
  [ "chip_op_rej"; "chip_op_reject"; "chip_scrub_addr"; "chip_scrub_active"; "chip_latch_kind"; "chip_latch_cycle"
  ; "chip_latch_core"; "chip_latch_pc"; "chip_latch_vpin"; "chip_latch_expected"; "chip_latch_observed"
  ; "chip_latch_err"; "chip_latch_code"; "chip_divcnt"; "chip_tp0"; "chip_tp1"; "chip_param"; "chip_param2"; "chip_m"
  ]
  @ List.concat_map (fun n -> List.map (Printf.sprintf "prog%d_%s" n) [ "men"; "wen"; "ren"; "addr"; "din" ]) [ 0; 1; 2 ]
  @ List.concat_map (fun n -> List.map (Printf.sprintf "core%d_req_%s" n) [ "ren"; "addr" ]) [ 0; 1; 2 ]
;;

let pads_zero t ~what =
  eq t.c ~what "uo_out" (get t.c "uo_out") 0;
  eq t.c ~what "uio_out" (get t.c "uio_out") 0;
  eq t.c ~what "uio_oe" (get t.c "uio_oe") 0
;;

let group_chip2 () =
  let t = chip_sim ~tag:"chip2" in
  List.iter
    (fun nm ->
      let k = List.length (Lookup.find t.c.sim nm) in
      Check.check (k = 1) "chip2: %d signals named %s, expected exactly 1" k nm)
    g2_names;
  chip_reset t 3;
  let cyc ?(f = fun _ -> ()) what =
    chip_drive t;
    before t.c;
    f what;
    edge t.c
  in
  (* the prog ports follow the scrub; M = V outside the mask, V = the pads of two cycles before (the W4-H input
     synchronisers, reset 0: V(R) = V(R+1) = 0, tape §9.6) *)
  let pins = Array.make 300 0 in
  for k = 0 to 299 do
    t.ui <- spi_idle (Random.State.int t.rng 256);
    t.uio_in <- Random.State.int t.rng 256;
    pins.(k) <- (t.uio_in lsl 5) lor (t.ui land 0x1F);
    cyc (Printf.sprintf "R+%d" k) ~f:(fun what ->
      pads_zero t ~what;
      eq t.c ~what "chip_m" (node_v t.c "chip_m") (if k < 2 then 0 else pins.(k - 2));
      for n = 0 to 2 do
        let p f = node_v t.c (Printf.sprintf "prog%d_%s" n f) in
        if k < 256
        then (
          eq t.c ~what "men" (p "men") 1;
          eq t.c ~what "wen" (p "wen") 1;
          eq t.c ~what "ren" (p "ren") 0;
          eq t.c ~what "addr" (p "addr") k;
          eq t.c ~what "din" (p "din") 0)
        else (
          eq t.c ~what "men" (p "men") 1;
          eq t.c ~what "wen" (p "wen") 0;
          eq t.c ~what "ren" (p "ren") 0;
          eq t.c ~what "din" (p "din") 0)
      done)
  done;
  (* M = V AND NOT SD: uio[0] self-driven by core 0 vpin 0 (poked select and latches): masked two cycles later *)
  t.ui <- 0x4A;
  t.uio_in <- 0xFF;
  cyc "pins for the self-driven check, cycle t-2";
  cyc "pins for the self-driven check, cycle t-1";
  if List.for_all Fun.id [ poke t.c "chip_osel_uio_0" 1; poke t.c "core0_out" 1; poke t.c "core0_oe" 1 ]
  then (
    List.iteri
      (fun d want_mask ->
        cyc (Printf.sprintf "self-driven uio[0], cycle t+%d" d) ~f:(fun what ->
          eq t.c ~what "uio_oe[0]" (get t.c "uio_oe" land 1) 1;
          eq t.c ~what "mask[0] (chip_rbe2)" (node_v t.c "chip_rbe2" land 1) want_mask;
          eq t.c ~what "chip_m" (node_v t.c "chip_m") ((((0xFF land lnot want_mask) land 0xFF) lsl 5) lor 0x0A)))
      [ 0; 0; 1; 1 ]);
  (* the TRACE/FRAME leg: selects 15..19 on uo_out[k] give 0 (TRACE = FRAME = 0 in W4-W5, RD-38) *)
  for s = 15 to 19 do
    if List.for_all (fun k -> poke t.c (Printf.sprintf "chip_osel_uo_%d" k) s) [ 0; 1; 2; 3; 4; 5; 6 ]
    then cyc (Printf.sprintf "every uo select %d" s) ~f:(fun what -> eq t.c ~what "uo_out" (get t.c "uo_out") 0)
  done;
  (* ATTN on uo_out[3] from a poked latch entry (code 13), through the chip *)
  if poke t.c "chip_osel_uo_3" 13 && poke t.c "chip_latch_kind" 3
  then cyc "ATTN on uo_out[3]" ~f:(fun what -> eq t.c ~what "uo_out[3]" ((get t.c "uo_out" lsr 3) land 1) 1)
;;

(* the reset-release test (W4 plan row W4-G; isa §2.17, §3.13; RD-83): several outputs at once *)
let group_reset2 () =
  let t = chip_sim ~tag:"reset2" in
  chip_reset t 3;
  for _ = 1 to 300 do
    chip_drive t;
    before t.c;
    edge t.c
  done;
  let pokes =
    [ "chip_op_rej", 1; "chip_scrub_addr", 256; "chip_latch_kind", 3; "chip_latch_cycle", 0x12345678
    ; "chip_latch_core", 2; "chip_latch_pc", 0x55; "chip_latch_vpin", 1; "chip_latch_expected", 1
    ; "chip_latch_observed", 1; "chip_latch_err", 0x1FF; "chip_latch_code", 0x41; "chip_divcnt", 200; "chip_tp0", 1
    ; "chip_tp1", 1; "chip_osel_uo_1", 13; "chip_osel_uo_2", 14; "chip_cycle", 999 ]
  in
  let zeros =
    [ "chip_op_rej"; "chip_latch_kind"; "chip_latch_cycle"; "chip_latch_core"; "chip_latch_pc"; "chip_latch_vpin"
    ; "chip_latch_expected"; "chip_latch_observed"; "chip_latch_err"; "chip_latch_code"; "chip_divcnt"; "chip_tp0"
    ; "chip_tp1"; "chip_osel_uo_1"; "chip_osel_uo_2" ]
  in
  for k = 1 to 3 do
    if List.for_all (fun (nm, v) -> poke t.c nm v) pokes
    then (
      t.ui <- 0x40;
      t.uio_in <- 0;
      chip_drive t;
      before t.c;
      let what = Printf.sprintf "poked state before reset %d (setup)" k in
      eq t.c ~what "uo_out[1] ATTN" ((get t.c "uo_out" lsr 1) land 1) 1;
      eq t.c ~what "uo_out[2] TRIG_OUT" ((get t.c "uo_out" lsr 2) land 1) 1;
      eq t.c ~what "chip_scrub_active" (node_v t.c "chip_scrub_active") 0;
      edge t.c;
      t.ui <- spi_idle (Random.State.int t.rng 256);
      t.uio_in <- Random.State.int t.rng 256;
      chip_reset t k;
      for j = 0 to 40 do
        t.ui <- spi_idle (Random.State.int t.rng 256);
        t.uio_in <- Random.State.int t.rng 256;
        chip_drive t;
        before t.c;
        let what = Printf.sprintf "R+%d after a %d-cycle reset" j k in
        pads_zero t ~what;
        List.iter (fun nm -> eq t.c ~what nm (node_v t.c nm) 0) zeros;
        eq t.c ~what "chip_scrub_addr" (node_v t.c "chip_scrub_addr") j;
        eq t.c ~what "chip_scrub_active" (node_v t.c "chip_scrub_active") 1;
        eq t.c ~what "chip_cycle" (node_v t.c "chip_cycle") j;
        for n = 0 to 2 do
          let p f = node_v t.c (Printf.sprintf "prog%d_%s" n f) in
          eq t.c ~what "men" (p "men") 1;
          eq t.c ~what "wen" (p "wen") 1;
          eq t.c ~what "ren" (p "ren") 0;
          eq t.c ~what "addr" (p "addr") j;
          eq t.c ~what "din" (p "din") 0
        done;
        edge t.c
      done)
  done
;;

(* ------------------------------------------------------------------------------------------------ *)

let groups = [ "opdec"; "scrub"; "latch"; "bound"; "chip2"; "reset2"; "corevar"; "corevar_chip" ]

let usage () =
  Printf.eprintf
    "usage: %s GROUP [good|VARIANT]\n  GROUP: %s\n  VARIANT: opdec %s; scrub %s; latch %s; bound %s; corevar %s\n"
    Sys.argv.(0)
    (String.concat " " groups)
    (String.concat " " (List.map fst Op_decode.Variant.planted))
    (String.concat " " (List.map fst Scrub.Variant.planted))
    (String.concat " " (List.map fst Div_latch.Variant.planted))
    (String.concat " " (List.map fst Boundary.Variant.planted))
    (String.concat " " (List.filter (fun n -> n <> "good") corevar_names));
  exit 2
;;

let () =
  let group, vname =
    match Sys.argv with
    | [| _; g |] -> g, "good"
    | [| _; g; v |] -> g, v
    | _ -> usage ()
  in
  if not (List.mem group groups) then usage ();
  let pick planted good =
    if vname = "good"
    then good
    else (
      match List.assoc_opt vname planted with
      | Some v -> v
      | None -> usage ())
  in
  Check.start (Printf.sprintf "boundary_g2/%s/%s" group vname);
  (match group with
   | "opdec" -> group_opdec ~variant:(pick Op_decode.Variant.planted Op_decode.Variant.Good)
   | "scrub" -> group_scrub ~variant:(pick Scrub.Variant.planted Scrub.Variant.Good)
   | "latch" -> group_latch ~variant:(pick Div_latch.Variant.planted Div_latch.Variant.Good)
   | "bound" -> group_bound ~variant:(pick Boundary.Variant.planted Boundary.Variant.Good)
   | "corevar" ->
     if not (List.mem vname corevar_names) then usage ();
     group_corevar ~vname
   | "corevar_chip" ->
     if vname <> "good" then usage ();
     group_corevar_chip ()
   | _ ->
     if vname <> "good" then usage ();
     if group = "chip2" then group_chip2 () else group_reset2 ());
  Check.finish ()
;;
