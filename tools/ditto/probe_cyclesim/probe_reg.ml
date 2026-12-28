(* WP8a optional probe for tape.md 16 item 8 / 13.4 step 3 ("Direct register writes in Cyclesim of hardcaml
   v0.17.1 are UNVERIFIED"): can the replay bring a 32-bit cycle counter to CNT(b) - 2 by writing the register,
   instead of stepping? A minimal circuit, not the boundary: a 32-bit counter register "cnt" with a synchronous
   clear (the clear half of R+C), +1 per cycle, output q. Built with Cyclesim.Config.trace_all so that internal
   names are kept. After a clear and 5 cycles the register is looked up by name and written with 0xFFFFFFFD;
   then cycle_after_clock_edge (refresh, no clock edge) and three cycles. Prints every value and a RESULT line;
   exit 0 iff q shows the written value and then counts on from it through the 2^32 wrap. *)
open! Base
open Hardcaml
open Signal

let () =
  let clock = input "clock" 1 and clear = input "clear" 1 in
  let spec = Reg_spec.create ~clock ~clear () in
  let cnt = reg_fb spec ~width:32 ~f:(fun d -> d +:. 1) -- "cnt" in
  let circ = Circuit.create_exn ~name:"probe" [ output "q" cnt ] in
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circ in
  let q () = Bits.to_int !(Cyclesim.out_port sim "q") in
  let clr = Cyclesim.in_port sim "clear" in
  let ok = ref true in
  let expect what got want =
    Stdio.printf "%-58s q = 0x%08X (want 0x%08X) %s\n" what got want (if got = want then "ok" else "MISMATCH");
    if got <> want then ok := false
  in
  clr := Bits.vdd;
  Cyclesim.cycle sim;
  clr := Bits.gnd;
  expect "after one cycle with clear" (q ()) 0;
  for _ = 1 to 5 do Cyclesim.cycle sim done;
  expect "after 5 counting cycles" (q ()) 5;
  (match Cyclesim.lookup_reg_by_name sim "cnt" with
   | None ->
     Stdio.printf "Cyclesim.lookup_reg_by_name sim \"cnt\" = None\n";
     ok := false
   | Some r ->
     Stdio.printf "Cyclesim.lookup_reg_by_name sim \"cnt\" = Some _; Reg.to_int before the write = 0x%08X\n"
       (Cyclesim.Reg.to_int r);
     Cyclesim.Reg.of_int r 0xFFFF_FFFD;
     Stdio.printf "Cyclesim.Reg.of_int r 0xFFFFFFFD; Reg.to_int = 0x%08X\n" (Cyclesim.Reg.to_int r);
     Cyclesim.cycle_after_clock_edge sim;
     expect "after cycle_after_clock_edge (no clock edge)" (q ()) 0xFFFF_FFFD;
     Cyclesim.cycle sim;
     expect "1 cycle later" (q ()) 0xFFFF_FFFE;
     Cyclesim.cycle sim;
     expect "2 cycles later" (q ()) 0xFFFF_FFFF;
     Cyclesim.cycle sim;
     expect "3 cycles later (the 2^32 wrap)" (q ()) 0);
  Stdio.printf "RESULT %s\n"
    (if !ok then "direct register write works: written value visible after cycle_after_clock_edge, counting continues"
     else "direct register write NOT shown");
  Stdlib.exit (if !ok then 0 else 1)
