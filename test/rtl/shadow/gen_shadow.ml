(* W6-B1 measure-only Verilog views of the chip at other SHD_PRESENT values (hw/README-shadow.md section 6; rd
   RD-111). Never product files: tt/src/protoemu_chip.v comes from hw/gen gen.exe only; these files go into a run's
   output directory, never into tt/src or measure/.
   usage: gen_shadow.exe DIR   writes
     DIR/x000/protoemu_chip.v        Chip.Config.synth with SHD_PRESENT 0b000, LATCH_PRESENT 0 (flat, for the lint)
     DIR/x111/protoemu_chip.v        Chip.Config.synth with SHD_PRESENT 0b111 (flat, for the lint)
     DIR/hier001/protoemu_chip_hier.v   Chip.Config.synth (0b001) without flattening (Scope ~flatten_design:false):
                                       the shadow unit is the module protoemu_shadow0 (route-A per-block numbers)
     DIR/hier111/protoemu_chip_hier.v   the same at 0b111: modules protoemu_shadow0, 1, 2
   exit 0 = written; 2 = usage. *)
open Hardcaml
module R = Protoemu_rtl

let rec mkdir_p d =
  if not (Sys.file_exists d)
  then (
    mkdir_p (Filename.dirname d);
    Sys.mkdir d 0o755)

let flat file cfg =
  mkdir_p (Filename.dirname file);
  Rtl.output ~output_mode:(To_file file) Verilog (R.Chip.circuit cfg);
  Printf.printf "wrote %s\n" file

let hier file cfg =
  mkdir_p (Filename.dirname file);
  let scope = Scope.create ~flatten_design:false () in
  let module C = Circuit.With_interface (R.Chip.I) (R.Chip.O) in
  let c = C.create_exn ~name:R.Chip.name (R.Chip.create cfg scope) in
  Rtl.output ~database:(Scope.circuit_database scope) ~output_mode:(To_file file) Verilog c;
  Printf.printf "wrote %s (hierarchical)\n" file

let () =
  match Sys.argv with
  | [| _; d |] ->
    let synth = R.Chip.Config.synth in
    let with_p f = { synth with params = f synth.params } in
    let p000 = with_p (fun p -> { p with R.Params.shd_present = 0; latch_present = false }) in
    let p111 = with_p (fun p -> { p with R.Params.shd_present = 0b111 }) in
    let f rel = Filename.concat d rel in
    flat (f "x000/protoemu_chip.v") p000;
    flat (f "x111/protoemu_chip.v") p111;
    hier (f "hier001/protoemu_chip_hier.v") synth;
    hier (f "hier111/protoemu_chip_hier.v") p111
  | _ ->
    prerr_endline "usage: gen_shadow.exe DIR";
    exit 2
