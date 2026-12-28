(* W6-A2 (role 甲, 2026-12-01): the hierarchy-kept synthesis view of the chip for the route-A measure (hw/README.md
   22.1, 22.10). Chip.create with Chip.Config.synth (macros instantiated) in an unflattened scope, so that every
   hierarchical block is its own Verilog module (protoemu_recorder, protoemu_trace, protoemu_host_if,
   protoemu_boundary, ...). Measure only: never copied to tt/src (the product is the flat gen.exe product, RD-76;
   rd RD-111).
   usage: gen_hier.exe DIR   writes DIR/protoemu_chip_hier.v; exit 0 = written, 2 = usage *)
open Hardcaml
module R = Protoemu_rtl

let () =
  match Sys.argv with
  | [| _; dir |] ->
    if not (Sys.file_exists dir) then Sys.mkdir dir 0o755;
    let scope = Scope.create ~flatten_design:false () in
    let module C = Circuit.With_interface (R.Chip.I) (R.Chip.O) in
    let circuit = C.create_exn ~name:R.Chip.name (R.Chip.create R.Chip.Config.synth scope) in
    let file = Filename.concat dir "protoemu_chip_hier.v" in
    Rtl.output ~database:(Scope.circuit_database scope) ~output_mode:(Rtl.Output_mode.To_file file) Verilog circuit;
    Printf.printf "wrote %s\n" file
  | _ ->
    prerr_endline "usage: gen_hier.exe DIR";
    exit 2
;;
