(* W4-A2 task 4: Verilog of the probe design. Usage: gen.exe OUTDIR
   Writes OUTDIR/probe_names.v (variant Good) and OUTDIR/probe_names_bad.v (Bad_acc_reset), hierarchical
   (Scope ~flatten_design:false, every module in one file through the circuit database, as
   probe/hardcaml-spike/bin/gen.ml). *)
open! Base
open Hardcaml
open Lockstep_probe_names

let write file variant =
  let circuit, scope = Probe_names.circuit ~variant ~flatten:false () in
  Rtl.output ~output_mode:(To_file file) ~database:(Scope.circuit_database scope) Verilog circuit;
  Stdio.printf "wrote %s\n" file
;;

let () =
  match Stdlib.Sys.argv with
  | [| _; out |] ->
    write (Stdlib.Filename.concat out "probe_names.v") Probe_names.Good;
    write (Stdlib.Filename.concat out "probe_names_bad.v") Probe_names.Bad_acc_reset
  | _ ->
    Stdio.eprintf "usage: gen.exe OUTDIR\n";
    Stdlib.exit 2
;;
