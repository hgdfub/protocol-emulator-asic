(* Isolation view of the product's shadow unit for F-SELF-b (W7-F5, role 壬; test/formal/README.md section 15;
   props/fself_b.md; W7 plan W定3).

   usage: gen_shadow.exe DIR [VARIANT]
            writes DIR/protoemu_shadow.v: the shadow unit of core 0 alone, Shadow.circuit ~index:0 (hw/rtl/shadow.ml, the
            block that Core_units.unit_ builds on core 0 with Shadow.create ~index:0; inputs clock, rst_sync_n and the
            Shadow_hook.To_shadow fields, outputs the Shadow_hook.From_shadow fields). VARIANT is one name of
            Shadow.Variant.planted or planted_learn (a planted hw variant for a minimum example).
   exit 0 = written, 2 = usage. hw/ is instantiated read-only. *)
open! Base
open Hardcaml
module R = Protoemu_rtl

let usage () =
  Stdio.eprintf "usage: gen_shadow.exe DIR [VARIANT]\n";
  Stdlib.exit 2
;;

let () =
  let argv = Stdlib.Sys.argv in
  let dir, variant =
    match argv with
    | [| _; dir |] -> dir, R.Shadow.Variant.Good
    | [| _; dir; name |] ->
      (match
         List.Assoc.find (R.Shadow.Variant.planted @ R.Shadow.Variant.planted_learn) ~equal:String.equal name
       with
       | Some v -> dir, v
       | None ->
         Stdio.eprintf "gen_shadow.exe: unknown variant %s\n" name;
         Stdlib.exit 2)
    | _ -> usage ()
  in
  let file = Stdlib.Filename.concat dir "protoemu_shadow.v" in
  Rtl.output ~output_mode:(To_file file) Verilog (R.Shadow.circuit ~variant ~index:0 ());
  Stdio.printf "wrote %s\n" file
;;
