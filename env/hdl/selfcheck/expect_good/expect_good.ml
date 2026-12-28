(* ppx_expect smoke test (regression-style only; design v1 section 6.3: promote is not a red). *)
open! Base
open! Hardcaml

let run_counter () =
  let module Sim = Cyclesim.With_interface (Counter4.I) (Counter4.O) in
  let sim = Sim.create (Counter4.create Counter4.Good) in
  let i = Cyclesim.inputs sim in
  let o = Cyclesim.outputs sim in
  i.Counter4.I.rst_n := Bits.vdd;
  i.Counter4.I.clear := Bits.gnd;
  i.Counter4.I.enable := Bits.vdd;
  let seen = ref [] in
  for _ = 1 to 5 do
    Cyclesim.cycle sim;
    seen := Bits.to_int !(o.Counter4.O.count) :: !seen
  done;
  List.rev !seen
;;

let%expect_test "counter counts while enabled" =
  Stdio.print_s [%sexp (run_counter () : int list)];
  [%expect {| (1 2 3 4 5) |}]
;;
