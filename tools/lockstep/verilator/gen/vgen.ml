(* vgen.exe (W4-J, role 乙, 2026-11-22; docs/plans/w4-j/README.md 2): writes the Verilog of the chip boundary the
   Verilator side simulates: Protoemu_rtl.Boundary.circuit with the product storage (the IHP macros,
   Sram.Impl.Macro Sram.Ties.product, as Chip.Config.synth) and, for planted-defect builds, a --core-variant
   (Cs_side.core_variants_of_string, README H.6) or a --boundary-variant (Boundary.Variant.planted), written as
   hw/gen/gen.ml writes the product file (Rtl.output ~output_mode:(To_file f) Verilog).
     usage: vgen.exe boundary OUT.v [--core-variant V] [--boundary-variant V]
   Last line "VGEN OK OUT.v core-variant=V boundary-variant=B" (exit 0); "vgen: ..." and exit 2 on a bad argument. *)
open Hardcaml

let fail fmt = Printf.ksprintf (fun m -> print_endline ("vgen: " ^ m); exit 2) fmt

let () =
  match List.tl (Array.to_list Sys.argv) with
  | "boundary" :: out :: rest ->
    let cv = ref "good" and bv = ref "good" in
    let rec go = function
      | [] -> ()
      | "--core-variant" :: v :: r -> cv := v; go r
      | "--boundary-variant" :: v :: r -> bv := v; go r
      | x :: _ -> fail "unknown argument %s" x
    in
    go rest;
    let core_variants =
      match Lockstep_cyclesim.Cs_side.core_variants_of_string !cv with Ok v -> v | Error m -> fail "%s" m
    in
    let variant =
      if !bv = "good" then Protoemu_rtl.Boundary.Variant.Good
      else
        match List.assoc_opt !bv Protoemu_rtl.Boundary.Variant.planted with
        | Some v -> v
        | None ->
          fail "unknown --boundary-variant %s (good, %s)" !bv
            (String.concat ", " (List.map fst Protoemu_rtl.Boundary.Variant.planted))
    in
    let circuit =
      Protoemu_rtl.Boundary.circuit ~variant ~core_variants
        ~storage:(Protoemu_rtl.Sram.Impl.Macro Protoemu_rtl.Sram.Ties.product) ()
    in
    Rtl.output ~output_mode:(To_file out) Verilog circuit;
    Printf.printf "VGEN OK %s core-variant=%s boundary-variant=%s\n" out !cv !bv
  | _ ->
    print_endline "usage: vgen.exe boundary OUT.v [--core-variant V] [--boundary-variant V]";
    exit 2
