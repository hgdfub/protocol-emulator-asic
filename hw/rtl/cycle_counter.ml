(* The chip-wide 32-bit cycle counter (W4-G step G1; hw/README.md section 16.2.4; isa.md at tag s13-w4a §2.1, §2.17
   "The cycle counter is 0 in that [reset-release] cycle", §3.1 n = k - R mod 2^32, §3.13; tape.md §2.1).
   Register chip_cycle, 32 bits, R+C, reset 0; CNT(c+1) = CNT(c) + 1 mod 2^32 in every cycle, so CNT(R+k) = k mod 2^32.
   [Variant] values other than [Good] are planted defects for test/rtl/test_boundary.ml only (section 16.7). *)

open! Base
open Hardcaml
open Signal

module Variant = struct
  type t =
    | Good
    | Async_only (* no synchronous clear: Cyclesim keeps counting while rst_sync_n is low *)
    | Wrap_31 (* a 31-bit count *)
  [@@deriving sexp_of]

  let planted = [ "async_only", Async_only; "wrap_31", Wrap_31 ]
end

let width = 32

let create ?(variant = Variant.Good) scope ~clock ~rst_sync_n =
  let ( -- ) = Scope.naming scope in
  let spec =
    match variant with
    | Variant.Async_only -> Rst.spec ~style:Rst.Style.Async_only ~clock ~rst_sync_n ()
    | Variant.Good | Variant.Wrap_31 -> Rst.spec ~clock ~rst_sync_n ()
  in
  let w =
    match variant with
    | Variant.Wrap_31 -> 31
    | Variant.Good | Variant.Async_only -> width
  in
  let cnt = wire w in
  let q = reg spec (cnt +:. 1) -- "chip_cycle" in
  cnt <== q;
  uresize q width
;;

let circuit ?variant () =
  let scope = Scope.create ~flatten_design:true () in
  let q = create ?variant scope ~clock:(Signal.input "clock" 1) ~rst_sync_n:(Signal.input "rst_sync_n" 1) in
  Circuit.create_exn ~name:"cycle_counter_test" [ Signal.output "cycle" q ]
;;
