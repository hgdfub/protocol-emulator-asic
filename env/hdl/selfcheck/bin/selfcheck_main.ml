(* Image self-check driver.
     selfcheck_main verilog (good|mutant) <out.v>   write Hardcaml-generated Verilog
     selfcheck_main sim (good|mutant)               Cyclesim vs a spec-derived model
     selfcheck_main sim good-portreset              canary: drive rst_n only through the port
   Hardcaml v0.17.1 Cyclesim does not evaluate a register's asynchronous reset input per cycle
   (cyclesim_compile.ml: the per-cycle update uses clear/enable only; the reset value is applied
   only by [Cyclesim.reset]). So the harness models rst_n = 0 as [Cyclesim.reset] followed by
   [Cyclesim.cycle_after_clock_edge] (which refreshes the outputs). The canary asserts that driving
   the port alone does NOT reset: if a future Hardcaml models async reset per cycle, it goes red.
   [sim] exits 0 only when every cycle matches the model AND the stimulus exercised
   wrap-around, clear and reset (so a green run cannot come from a weak stimulus); it
   exits 1 on a mismatch (the assertion) and 3 when the stimulus was too weak. The shell
   harness requires good -> exit 0 and mutant -> exit 1 with mismatches > 0. *)

open Hardcaml
module I = Counter4.I
module O = Counter4.O
module Sim = Cyclesim.With_interface (I) (O)

let variant_of_string = function
  | "good" -> Counter4.Good
  | "mutant" -> Counter4.Mutant
  | s -> failwith ("unknown variant: " ^ s)
;;

let write_verilog variant file =
  Rtl.output
    ~output_mode:(Rtl.Output_mode.To_file file)
    Rtl.Language.Verilog
    (Counter4.circuit variant)
;;

let cycles = 2000

let simulate ?(reset_by_port = false) name variant =
  let sim = Sim.create (Counter4.create variant) in
  let waves, sim = Hardcaml_waveterm.Waveform.create sim in
  let i = Cyclesim.inputs sim in
  let o = Cyclesim.outputs sim in
  (* fixed LCG so the stimulus does not depend on the OCaml Random implementation *)
  let seed = ref 12345 in
  let next () =
    seed := ((!seed * 1103515245) + 12345) land 0x7fffffff;
    !seed lsr 16
  in
  let model = ref 0 in
  let mismatches = ref 0 in
  let first = ref None in
  let wraps = ref 0 in
  let clears = ref 0 in
  let resets = ref 0 in
  for cyc = 0 to cycles - 1 do
    let r = next () in
    let rst_n = if cyc = 0 || r land 127 = 0 then 0 else 1 in
    let clear = if (r lsr 7) land 63 = 0 then 1 else 0 in
    let enable = (r lsr 13) land 1 in
    i.I.rst_n := Bits.of_int ~width:1 rst_n;
    i.I.clear := Bits.of_int ~width:1 clear;
    i.I.enable := Bits.of_int ~width:1 enable;
    if rst_n = 0 && not reset_by_port
    then (
      Cyclesim.reset sim;
      Cyclesim.cycle_after_clock_edge sim)
    else Cyclesim.cycle sim;
    (* specification: async active-low reset > sync clear > enable > hold *)
    let expected =
      if rst_n = 0
      then (
        incr resets;
        0)
      else if clear = 1
      then (
        incr clears;
        0)
      else if enable = 1
      then (
        if !model = 15 then incr wraps;
        (!model + 1) land 15)
      else !model
    in
    model := expected;
    let got = Bits.to_int !(o.O.count) in
    if got <> expected
    then (
      incr mismatches;
      if Option.is_none !first then first := Some (cyc, got, expected))
  done;
  let first_s =
    match !first with
    | None -> "none"
    | Some (c, g, e) -> Printf.sprintf "cycle %d got %d expected %d" c g e
  in
  Printf.printf
    "SIM %s: cycles=%d mismatches=%d first=%s wraps=%d clears=%d resets=%d\n"
    name
    cycles
    !mismatches
    first_s
    !wraps
    !clears
    !resets;
  (* hardcaml_waveterm must link and render; print the first cycles for the log *)
  let rendered = Hardcaml_waveterm.Waveform.to_string ~display_width:100 ~display_height:16 waves in
  Printf.printf "WAVE %s: rendered %d bytes\n%s\n" name (String.length rendered) rendered;
  if !mismatches > 0
  then exit 1
  else if !wraps < 1 || !clears < 1 || !resets < 2 || String.length rendered = 0
  then (
    print_endline "SIM: stimulus too weak or waveform empty";
    exit 3)
  else exit 0
;;

let () =
  match Array.to_list Sys.argv |> List.tl with
  | [ "verilog"; v; out ] -> write_verilog (variant_of_string v) out
  | [ "sim"; "good-portreset" ] -> simulate ~reset_by_port:true "good-portreset" Counter4.Good
  | [ "sim"; v ] -> simulate v (variant_of_string v)
  | _ ->
    prerr_endline "usage: selfcheck_main verilog (good|mutant) OUT.v | sim (good|mutant|good-portreset)";
    exit 2
;;
