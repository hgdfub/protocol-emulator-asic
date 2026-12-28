(* Verilog generator of the product RTL. Every file is written from scratch; two runs give the same
   bytes (V0, tape.md §7 L865: the regenerated Verilog is byte-identical to the committed one).
   usage:
     gen.exe product DIR   DIR/protoemu_chip.v, the synthesis view (macros instantiated), one flat
                           module (RD-76). The committed copy is tt/src/protoemu_chip.v. Every file this
                           mode writes is named protoemu_*.v; hand-written files in tt/src are not.
     gen.exe test DIR      files for the checks in test/rtl (never committed):
                           m1/standin_<prog|rec>_<variant>.v  module m1_standin (Cyclesim stand-in)
                           m1/macro_<prog|rec>_<ties>.v       module m1_macro (macro instance)
                           neg/protoemu_chip_<defect>.v       planted-defect chips (module protoemu_chip)
                           measure/protoemu_chip_follow1.v    the synthesis view with FOLLOW_RTL 1 (W4-E E2;
                                                              measure only, never in tt/src)
                           measure/protoemu_chip_id.v         the synthesis view with design ID 0xA5C31E69 (W4-H,
                                                              hw/README.md 17.12: the O7 walk of tb_p7.v on a
                                                              non-trivial ID; test only, never in tt/src)
   exit 0 = written; 2 = usage. *)
open! Base
open Hardcaml
open Protoemu_rtl

let rec mkdir_p d =
  if not (Stdlib.Sys.file_exists d)
  then (
    mkdir_p (Stdlib.Filename.dirname d);
    Stdlib.Sys.mkdir d 0o755)
;;

let write file circuit =
  mkdir_p (Stdlib.Filename.dirname file);
  Rtl.output ~output_mode:(To_file file) Verilog circuit;
  Stdio.printf "wrote %s\n" file
;;

let chip file cfg = write file (Chip.circuit cfg)

let m1_prog file ~name impl =
  let module C = Circuit.With_interface (Sram.Prog.I) (Sram.Prog.O) in
  write file (C.create_exn ~name (Sram.Prog.create impl ~instance:"m1_sram" (Scope.create ())))
;;

let m1_rec file ~name impl =
  let module C = Circuit.With_interface (Sram.Rec_512.I) (Sram.Rec_512.O) in
  write file (C.create_exn ~name (Sram.Rec_512.create impl ~instance:"m1_sram" (Scope.create ())))
;;

let product dir = chip (Stdlib.Filename.concat dir "protoemu_chip.v") Chip.Config.synth

let test dir =
  let f rel = Stdlib.Filename.concat dir rel in
  let product = Sram.Ties.product in
  let bm0 = { product with Sram.Ties.bm = 0 } in
  let dly0 = { product with Sram.Ties.dly = 0 } in
  let standins : (string * Sram.Standin_variant.t) list =
    [ "good", Sram.Standin_variant.Good
    ; "comb_read", Sram.Standin_variant.Comb_read
    ; "ren_no_hold", Sram.Standin_variant.Ren_no_hold
    ; "no_write_through", Sram.Standin_variant.No_write_through
    ]
  in
  List.iter standins ~f:(fun (tag, v) ->
    m1_prog (f ("m1/standin_prog_" ^ tag ^ ".v")) ~name:"m1_standin" (Sram.Impl.Standin v);
    m1_rec (f ("m1/standin_rec_" ^ tag ^ ".v")) ~name:"m1_standin" (Sram.Impl.Standin v));
  List.iter [ "good", product; "bm0", bm0; "dly0", dly0 ] ~f:(fun (tag, ties) ->
    m1_prog (f ("m1/macro_prog_" ^ tag ^ ".v")) ~name:"m1_macro" (Sram.Impl.Macro ties);
    m1_rec (f ("m1/macro_rec_" ^ tag ^ ".v")) ~name:"m1_macro" (Sram.Impl.Macro ties));
  let synth = Chip.Config.synth in
  chip (f "neg/protoemu_chip_bm0.v") { synth with Chip.Config.storage = Sram.Impl.Macro bm0 };
  chip (f "neg/protoemu_chip_dly0.v") { synth with Chip.Config.storage = Sram.Impl.Macro dly0 };
  chip (f "neg/protoemu_chip_rec256.v") { synth with Chip.Config.params = { synth.params with Params.rec_depth_log2 = 8 } };
  (* W6-A2 (hw/README.md 22.6): the recorder's planted write row with REN = 1, the negative control of the rec_sram rule *)
  write (f "neg/protoemu_chip_ren_on_write.v") (Chip.circuit ~rec_variant:Recorder.Variant.Ren_on_write synth);
  (* W4-E step E2 (hw/README.md section 15.12.5): the synthesis view with FOLLOW_RTL 1, a measure-only build *)
  chip (f "measure/protoemu_chip_follow1.v") { synth with Chip.Config.params = { synth.params with Params.follow_rtl = true } };
  (* W4-H (hw/README.md 17.12): a non-trivial design ID for the generated-Verilog O7 walk *)
  write (f "measure/protoemu_chip_id.v") (Chip.circuit_with_id ~design_id:0xA5C31E69 synth)
;;

let () =
  match Stdlib.Sys.argv with
  | [| _; "product"; d |] -> product d
  | [| _; "test"; d |] -> test d
  | _ ->
    Stdio.eprintf "usage: gen.exe (product|test) DIR\n";
    Stdlib.exit 2
;;
