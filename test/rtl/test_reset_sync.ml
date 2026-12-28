(* Reset synchroniser (hw/rtl/reset_sync.ml) against isa §2.17 / §3.13.2, written from the spec:
   rst_sync_n = 0 while rst_n = 0, without a clock edge (asynchronous assertion; rst_n = 0 is modelled
   as Cyclesim.reset + cycle_after_clock_edge, because Cyclesim v0.17.1 does not evaluate asynchronous
   reset ports per cycle); after the last cycle s with rst_n = 0, rst_sync_n stays 0 through the first
   clock edge and is 1 from the second on: the reset-release cycle is R = s+3.
   usage: test_reset_sync.exe [good|one_stage]   (one_stage = planted defect, must FAIL) *)
open! Base
open Hardcaml
open Protoemu_rtl
module Sim = Cyclesim.With_interface (Reset_sync.I) (Reset_sync.O)

let () =
  let variant, tag =
    match Check.variant_arg ~known:[ "one_stage" ] with
    | None -> Reset_sync.Variant.Good, "good"
    | Some _ -> Reset_sync.Variant.One_stage, "one_stage"
  in
  Check.start ("reset_sync/" ^ tag);
  let sim = Sim.create (Reset_sync.create ~variant (Scope.create ~flatten_design:true ())) in
  let i = Cyclesim.inputs sim in
  let o = Cyclesim.outputs sim in
  let out () = Bits.to_int !(o.Reset_sync.O.rst_sync_n) in
  let hold_reset tag n =
    i.Reset_sync.I.rst_n := Bits.gnd;
    for k = 1 to n do
      Cyclesim.reset sim;
      Cyclesim.cycle_after_clock_edge sim;
      Check.check (out () = 0) "%s: reset held %d: rst_sync_n=%d, expected 0" tag k (out ())
    done
  in
  (* after k clock edges with rst_n = 1 the simulation is in cycle s+1+k; R = s+3 is k = 2 *)
  let release tag =
    i.Reset_sync.I.rst_n := Bits.vdd;
    for k = 1 to 6 do
      Cyclesim.cycle sim;
      let e = if 1 + k >= 3 then 1 else 0 in
      Check.check (out () = e) "%s: cycle s+%d: rst_sync_n=%d, expected %d" tag (1 + k) (out ()) e
    done
  in
  hold_reset "power-on" 3;
  release "power-on";
  hold_reset "one-cycle pulse" 1;
  release "one-cycle pulse";
  hold_reset "long reset" 7;
  release "long reset";
  (* assertion in the middle of a cycle, no clock edge: rst_sync_n falls at once *)
  for _ = 1 to 3 do
    Cyclesim.cycle sim
  done;
  Check.check (out () = 1) "before the mid-cycle assertion rst_sync_n=%d, expected 1" (out ());
  i.Reset_sync.I.rst_n := Bits.gnd;
  Cyclesim.reset sim;
  Cyclesim.cycle_after_clock_edge sim;
  Check.check (out () = 0) "asynchronous assertion: rst_sync_n=%d right after rst_n fell, expected 0" (out ());
  release "after the mid-cycle assertion";
  Check.finish ()
;;
