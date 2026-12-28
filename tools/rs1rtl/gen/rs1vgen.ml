(* rs1vgen.exe (W7-A6, role 乙, 2026-12-06; docs/plans/w7-a6/README.md §design D.1): writes the Verilog of the chip
   boundary for the RS-1 RTL bench: Protoemu_rtl.Boundary.circuit with the product storage (the IHP macros,
   Sram.Impl.Macro Sram.Ties.product, as Chip.Config.synth), written as tools/lockstep/verilator/gen/vgen.ml writes it.
   With --shadow-variant V (a name of Protoemu_rtl.Shadow.Variant.planted) the shadow unit carries that planted defect:
   calibration builds of the runner only (README §tests T-RTL), never an RS-1 run.
     usage: rs1vgen.exe boundary OUT.v [--shadow-variant V]
   Last line "RS1VGEN OK OUT.v shadow-variant=V" (exit 0); "rs1vgen: ..." and exit 2 on a bad argument. *)
open Hardcaml

let fail fmt = Printf.ksprintf (fun m -> print_endline ("rs1vgen: " ^ m); exit 2) fmt

let () =
  match List.tl (Array.to_list Sys.argv) with
  | "boundary" :: out :: rest ->
    let sv = ref "good" in
    let rec go = function
      | [] -> ()
      | "--shadow-variant" :: v :: r -> sv := v; go r
      | x :: _ -> fail "unknown argument %s" x
    in
    go rest;
    let module CU = Protoemu_rtl.Core_units in
    let core_variants =
      if !sv = "good" then CU.Variants.good
      else
        match List.assoc_opt !sv Protoemu_rtl.Shadow.Variant.planted with
        | Some v -> { CU.Variants.good with CU.Variants.shd = v }
        | None ->
          fail "unknown --shadow-variant %s (good, %s)" !sv
            (String.concat ", " (List.map fst Protoemu_rtl.Shadow.Variant.planted))
    in
    let circuit =
      Protoemu_rtl.Boundary.circuit ~core_variants ~storage:(Protoemu_rtl.Sram.Impl.Macro Protoemu_rtl.Sram.Ties.product) ()
    in
    Rtl.output ~output_mode:(To_file out) Verilog circuit;
    Printf.printf "RS1VGEN OK %s shadow-variant=%s\n" out !sv
  | _ ->
    print_endline "usage: rs1vgen.exe boundary OUT.v [--shadow-variant V]";
    exit 2
