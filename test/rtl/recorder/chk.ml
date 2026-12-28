(* Assertion and simulation helpers of the W6-A1 recorder tests (output format of test/rtl/check.ml; the signal
   lookup of test/rtl/lookup.ml and the power-up fill of test/rtl/powerup.ml, copied here because this directory
   is its own dune scope). *)
open Hardcaml

let failures = ref 0
let checks = ref 0
let test_name = ref "?"

let start name =
  test_name := name;
  Printf.printf "== %s\n%!" name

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

(* stimulus-strength check: a green run must have exercised the named situation *)
let covered name count =
  check (count > 0) "coverage: %s never happened (stimulus too weak)" name;
  Printf.printf "   cover %-56s %d\n%!" name count

let finish () =
  Printf.printf "RESULT %s: checks=%d failures=%d %s\n%!" !test_name !checks !failures
    (if !failures = 0 then "PASS" else "FAIL");
  exit (if !failures = 0 then 0 else 1)

(* run [f]; an exception is a failed assertion (so a crash is red, never green) *)
let guard what f =
  match f () with
  | () -> ()
  | exception e -> check false "%s: exception %s" what (Printexc.to_string e)

(* internal signals by name: a flattened scope names a signal "<path>$<name>" *)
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

let name_of (s : Cyclesim.Traced.internal_signal) = String.concat "," s.mangled_names

(* Power-up: every stand-in memory and DOUT register filled from [seed] (Cyclesim has no X; sram.ml "Power-up") *)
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
  Cyclesim.cycle_after_clock_edge sim;
  List.length mems, List.length regs
