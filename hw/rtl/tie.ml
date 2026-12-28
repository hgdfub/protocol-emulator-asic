(* The unfoldable 0 of the stubs (hw/README.md section 4; moved here from stubs.ml in W4-G step G2 so that both
   Stubs and Boundary use it). [tie0 scope ~name ~sink_from] = (xor of every bit of [sink_from]) AND 0, named
   <name>_sink and <name>_tie0, built with [Signal.Unoptimized] (no constant folding): the constant 0 in every
   simulator, and every signal of [sink_from] stays in the netlist. *)

open! Base
open! Hardcaml
open! Signal

let tie0 scope ~name ~sink_from =
  let ( -- ) = Scope.naming scope in
  let sink = reduce ~f:( ^: ) (bits_lsb (concat_msb sink_from)) -- (name ^ "_sink") in
  Signal.Unoptimized.( &: ) sink gnd -- (name ^ "_tie0")
;;

let replicate z w = concat_msb (List.init w ~f:(fun _ -> z))
