(* W6-A1: gen_recorder.exe DIR writes DIR/protoemu_recorder.v, the recorder core alone with the record macro
   instantiated under the product tie-offs (Recorder.circuit ~storage:(Macro Sram.Ties.product), hw/README.md
   20.1), for the lint step of test/rtl/in-image.sh and the route-A synthesis of docs/plans/w6-a1/. Never committed.
   exit 0 = written; 2 = usage. *)
open Hardcaml
module R = Protoemu_rtl

let rec mkdir_p d =
  if not (Sys.file_exists d)
  then (
    mkdir_p (Filename.dirname d);
    Sys.mkdir d 0o755)

let () =
  match Sys.argv with
  | [| _; d |] ->
    mkdir_p d;
    let file = Filename.concat d "protoemu_recorder.v" in
    Rtl.output ~output_mode:(To_file file) Verilog
      (R.Recorder.circuit ~storage:(R.Sram.Impl.Macro R.Sram.Ties.product) ());
    Printf.printf "wrote %s\n" file
  | _ ->
    prerr_endline "usage: gen_recorder.exe DIR";
    exit 2
