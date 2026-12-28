(* The chip-wide event flags EVT[7:0] (isa §2.10 L1022-1033, §4.12 L3176-3206; hw/README.md section 15.5).
   One register chip_evt, R+C, reset 0. All writers of one cycle combine as
     EVT(t+1) = (EVT(t) AND NOT C) OR S,   C = OR of every clear mask, S = OR of every set mask
   so a set beats a clear. In step D1 the writers are the three cores' EVTS/EVTC masks; the write-events
   OP of the host (W4-G) adds one more pair. [Variant.Clear_wins] is a planted defect for the negative
   control of test/rtl/test_core.ml only. *)

open! Base
open Hardcaml
open Signal

module Variant = struct
  type t =
    | Good
    | Clear_wins
  [@@deriving sexp_of]
end

let width = 8

let create ?(variant = Variant.Good) scope ~clock ~rst_sync_n ~sets ~clrs =
  let ( -- ) = Scope.naming scope in
  let ored l =
    match l with
    | [] -> zero width
    | _ -> reduce ~f:( |: ) l
  in
  List.iter (sets @ clrs) ~f:(fun s ->
    if Signal.width s <> width then Stdlib.invalid_arg "Evt.create: masks must be 8 bits");
  let s = ored sets
  and c = ored clrs in
  let spec = Rst.spec ~clock ~rst_sync_n () in
  let evt = wire width in
  let next =
    match variant with
    | Variant.Good -> evt &: ~:c |: s
    | Variant.Clear_wins -> (evt |: s) &: ~:c
  in
  let q = reg spec next -- "chip_evt" in
  evt <== q;
  q
;;

(* W4-G step G1 (hw/README.md section 16.2.5; isa A.8 type 5, A.6.6): the host writer pair of an accepted
   write-events OP, data = {clear[7:0], set[7:0]}: (set, clr) = accepted ? (data[7:0], data[15:8]) : (0, 0). The OP
   decode of step G2 computes accepted (valid, type 5, addr 0, data <> 0, scrub not active) and passes the pair to
   Core_units.create ~host_evt_set ~host_evt_clr. [Host_variant] values other than [Good] are planted defects for
   test/rtl/test_boundary.ml only. *)
module Host_variant = struct
  type t =
    | Good
    | Pair_swapped (* set = data[15:8], clear = data[7:0] *)
    | Ignores_accepted (* the masks act whether or not the OP was accepted *)
  [@@deriving sexp_of]

  let planted = [ "pair_swapped", Pair_swapped; "ignores_accepted", Ignores_accepted ]
end

let host_pair ?(variant = Host_variant.Good) ~accepted ~data () =
  if Signal.width accepted <> 1 || Signal.width data <> 16 then Stdlib.invalid_arg "Evt.host_pair: port widths";
  let lo = sel_bottom data width
  and hi = select data 15 width in
  let set, clr =
    match variant with
    | Host_variant.Pair_swapped -> hi, lo
    | Host_variant.Good | Host_variant.Ignores_accepted -> lo, hi
  in
  let gate x =
    match variant with
    | Host_variant.Ignores_accepted -> x
    | Host_variant.Good | Host_variant.Pair_swapped -> mux2 accepted x (zero width)
  in
  gate set, gate clr
;;
