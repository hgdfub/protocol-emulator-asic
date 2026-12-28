(* R+C register spec (hw/rtl/rst.ml) against isa §2.17, §3.13 and RD-41, written from the spec, on a test
   circuit: rst_n -> Reset_sync -> rst_sync_n -> R+C registers
     count   8-bit free-running counter (reset 0)       -> 0 in the reset-release cycle R (isa §2.17:
                                                             "The cycle counter is 0 in that cycle")
     held    8-bit register with enable (reset 0)
     inited  8-bit register with enable, reset value 0xA5, stored complemented (RD-41): its flip-flop
             inited_cpl holds d xor 0xA5 and is 0 in reset
   While rst_n = 0 (Cyclesim.reset + cycle_after_clock_edge) and through the release cycles s+1, s+2,
   every register holds its reset value although its enable is 1 and data changes; in R = s+3 count = 0,
   then count = k in R+k; held and inited capture d on enable. The run is repeated after a one-cycle
   reset pulse in the middle of activity. Four outputs are observed (isa §3.13.1: the reset-release test
   observes several outputs).
   Canary (tape §13.2): the same circuit with Async_only registers must let count run during the
   release cycles in Cyclesim (count = 2 in R). If a later Hardcaml models asynchronous reset per cycle,
   the canary turns red and the R+C convention has to be revisited.
   usage: test_rst.exe [good|async_only|direct_init]   (planted defects, must FAIL:
     async_only = no synchronous clear; direct_init = inited stored with a non-zero reset value) *)
open! Base
open Hardcaml
open Protoemu_rtl

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_n : 'a
    ; en : 'a
    ; d : 'a [@bits 8]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { rst_sync_n : 'a
    ; count : 'a [@bits 8]
    ; held : 'a [@bits 8]
    ; inited : 'a [@bits 8]
    }
  [@@deriving hardcaml]
end

module Sim = Cyclesim.With_interface (I) (O)

let init = 0xA5

let create ~style ~storage scope (i : Signal.t I.t) : Signal.t O.t =
  let open Signal in
  let { Reset_sync.O.rst_sync_n } =
    Reset_sync.hierarchical scope { Reset_sync.I.clock = i.clock; rst_n = i.rst_n }
  in
  let spec = Rst.spec ~style ~clock:i.clock ~rst_sync_n () in
  let count = wire 8 in
  count <== reg spec (count +:. 1);
  let held = reg spec ~enable:i.en i.d in
  let inited = Rst.reg_init ~storage ~enable:i.en scope spec ~name:"inited" ~init i.d in
  { O.rst_sync_n; count; held; inited }
;;

type t =
  { sim : Sim.t
  ; i : Bits.t ref I.t
  ; o : Bits.t ref O.t
  ; rng : Random.State.t
  ; tag : string
  }

let make ~style ~storage tag =
  let sim =
    Sim.create ~config:Cyclesim.Config.trace_all (create ~style ~storage (Scope.create ~flatten_design:true ()))
  in
  { sim; i = Cyclesim.inputs sim; o = Cyclesim.outputs sim; rng = Random.State.make [| 19; 11 |]; tag }
;;

let get r = Bits.to_int !r
let stored t = Lookup.value t.sim "inited_cpl"

let drive_random t =
  t.i.I.en := Bits.vdd;
  t.i.I.d := Bits.of_int ~width:8 (Random.State.int t.rng 256)
;;

(* every observed value is the reset value *)
let expect_reset t where ~sync =
  Check.check (get t.o.O.rst_sync_n = sync) "%s %s: rst_sync_n=%d, expected %d" t.tag where (get t.o.O.rst_sync_n) sync;
  Check.check (get t.o.O.count = 0) "%s %s: count=%d, expected 0" t.tag where (get t.o.O.count);
  Check.check (get t.o.O.held = 0) "%s %s: held=%02x, expected 0" t.tag where (get t.o.O.held);
  Check.check (get t.o.O.inited = init) "%s %s: inited=%02x, expected %02x" t.tag where (get t.o.O.inited) init;
  Check.check
    (Option.equal Int.equal (stored t) (Some 0))
    "%s %s: flip-flop inited_cpl=%s, expected 0 (non-zero reset value stored complemented)"
    t.tag
    where
    (Option.value_map (stored t) ~default:"not found" ~f:(Printf.sprintf "%02x"))
;;

let hold_reset t n =
  t.i.I.rst_n := Bits.gnd;
  for k = 1 to n do
    drive_random t;
    Cyclesim.reset t.sim;
    Cyclesim.cycle_after_clock_edge t.sim;
    expect_reset t (Printf.sprintf "rst_n low %d" k) ~sync:0
  done;
  t.i.I.rst_n := Bits.vdd
;;

(* release: cycles s+1 and s+2 with rst_sync asserted, then R = s+3 *)
let release t =
  for k = 1 to 2 do
    drive_random t;
    Cyclesim.cycle t.sim;
    if k = 1
    then expect_reset t "cycle s+2" ~sync:0
    else expect_reset t "cycle R = s+3" ~sync:1
  done
;;

(* after release: count = k in R+k; held / inited capture d when en *)
let run t n =
  let held = ref 0 in
  let inited = ref init in
  let captures = ref 0 in
  for k = 1 to n do
    let en = Random.State.bool t.rng in
    let d = Random.State.int t.rng 256 in
    t.i.I.en := Bits.of_bool en;
    t.i.I.d := Bits.of_int ~width:8 d;
    Cyclesim.cycle t.sim;
    if en
    then (
      held := d;
      inited := d;
      Int.incr captures);
    Check.check (get t.o.O.count = k land 0xFF) "%s R+%d: count=%d, expected %d" t.tag k (get t.o.O.count) (k land 0xFF);
    Check.check (get t.o.O.held = !held) "%s R+%d: held=%02x, expected %02x" t.tag k (get t.o.O.held) !held;
    Check.check (get t.o.O.inited = !inited) "%s R+%d: inited=%02x, expected %02x" t.tag k (get t.o.O.inited) !inited;
    Check.check
      (Option.equal Int.equal (stored t) (Some (!inited lxor init)))
      "%s R+%d: inited_cpl=%s, expected %02x" t.tag k
      (Option.value_map (stored t) ~default:"not found" ~f:(Printf.sprintf "%02x"))
      (!inited lxor init);
    Check.check (get t.o.O.rst_sync_n = 1) "%s R+%d: rst_sync_n=%d, expected 1" t.tag k (get t.o.O.rst_sync_n)
  done;
  !captures
;;

let () =
  let style, storage, tag =
    match Check.variant_arg ~known:[ "async_only"; "direct_init" ] with
    | None -> Rst.Style.Async_and_sync_clear, Rst.Init_storage.Complemented, "good"
    | Some "async_only" -> Rst.Style.Async_only, Rst.Init_storage.Complemented, "async_only"
    | Some _ -> Rst.Style.Async_and_sync_clear, Rst.Init_storage.Direct, "direct_init"
  in
  Check.start ("rst/" ^ tag);
  let t = make ~style ~storage "power-on" in
  hold_reset t 3;
  release t;
  let c1 = run t 300 in
  let t = { t with tag = "one-cycle pulse" } in
  hold_reset t 1;
  release t;
  let c2 = run t 300 in
  Check.covered "captures with enable after power-on release" c1;
  Check.covered "captures with enable after a mid-run pulse" c2;
  (* canary: Async_only registers are NOT held through the release cycles by Cyclesim *)
  let c = make ~style:Rst.Style.Async_only ~storage:Rst.Init_storage.Complemented "canary" in
  hold_reset c 3;
  for _ = 1 to 2 do
    drive_random c;
    Cyclesim.cycle c.sim
  done;
  Check.check
    (get c.o.O.count = 2)
    "canary: Async_only count in R = %d; Cyclesim did not count through the release cycles (expected 2) - does it now model asynchronous reset per cycle?"
    (get c.o.O.count);
  Check.finish ()
;;
