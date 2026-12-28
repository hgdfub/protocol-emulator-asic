(* Power-up state of the SRAM stand-ins in Cyclesim (hw/rtl/sram.ml, "Power-up"): Cyclesim has no X,
   so "X at power-up" is represented by seeded random contents of every stand-in memory
   ("<..>_standin_mem") and dout register ("<..>_standin_dout"). Needs Cyclesim.Config.trace_all.
   Returns the number of memories and of registers filled (copied from the P0-3 spike's
   test/powerup.ml, generalised to any number of stand-ins). *)
open! Base
open Hardcaml

let fill sim ~seed =
  let rng = Random.State.make [| seed |] in
  let mems = List.filter_map (Lookup.find_suffix sim "_standin_mem") ~f:(Cyclesim.lookup_mem sim) in
  let regs = List.filter_map (Lookup.find_suffix sim "_standin_dout") ~f:(Cyclesim.lookup_reg sim) in
  List.iter mems ~f:(fun m ->
    for a = 0 to Cyclesim.Memory.memory_size m - 1 do
      Cyclesim.Memory.of_int m ~address:a (Random.State.int rng 0x10000)
    done);
  List.iter regs ~f:(fun r -> Cyclesim.Reg.of_int r (Random.State.int rng 0x10000));
  (* refresh combinational values from the new register contents, no clock edge *)
  Cyclesim.cycle_after_clock_edge sim;
  List.length mems, List.length regs
;;
