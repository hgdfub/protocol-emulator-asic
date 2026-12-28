(* Multiplexers built only from 2:1 [mux2] (hw/README.md section 15.7). Hardcaml v0.17.1 writes a [mux]
   with more than two inputs as "always @* case ... <=", which the product lint rejects (COMBDLY); a
   [mux2] is written as "assign x = s ? a : b". [mux sel items] selects item k when sel = k; the list must
   have exactly 2^(width sel) items (no implicit "last item" rule). *)

open! Base
open Hardcaml
open Signal

let rec mux sel items =
  let w = width sel in
  let n = List.length items in
  if w < 1 || n <> 1 lsl w
  then
    Stdlib.invalid_arg
      (Printf.sprintf "Mux_tree.mux: %d items for a %d-bit select (need %d)" n w (1 lsl w));
  match items with
  | [ a; b ] -> mux2 sel b a
  | _ ->
    let half = n / 2 in
    let low = sel_bottom sel (w - 1) in
    mux2 (msb sel) (mux low (List.drop items half)) (mux low (List.take items half))
;;
