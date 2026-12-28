(* Register specs of the product (isa §2.17, §3.13.1; design v1 §3.9): R+C. Every flip-flop of the
   boundary, and of the set T6' covers outside it (RD-73), takes the synchronised reset rst_sync_n
   (active low, from Reset_sync) on its asynchronous RESET_B input AND as a synchronous clear on the
   same net.

   Why the clear (copied from the P0-3 spike, probe/hardcaml-spike/src/rst.ml): Hardcaml v0.17.1
   Cyclesim does not evaluate a register's asynchronous reset input per cycle (lessons W1 #2); it is
   applied only by [Cyclesim.reset]. The synchronous clear holds every register at its reset value
   while rst_sync_n is low, so the release cycles replay exactly; in silicon the clear is redundant
   (the asynchronous branch dominates while rst_sync_n = 0). [Async_only] exists for the area
   comparison (W4-K) and for the Cyclesim canary test only.

   Reset values are 0 on every flip-flop (isa L1202: every boundary flip-flop is a RESET_B type).
   A field whose reset value is not 0 is stored complemented (isa L1202-1203; RD-41: explicitly in the
   RTL, not left to synthesis): [reg_init] keeps d xor init in a flip-flop that resets to 0 and reads
   it back as q xor init. [Init_storage.Direct] (a flip-flop with a non-zero reset value) is a planted
   defect for the negative control of test/rtl/test_rst.ml only. *)

open! Base
open! Hardcaml
open! Signal

module Style = struct
  type t =
    | Async_and_sync_clear
    | Async_only
  [@@deriving sexp_of]
end

module Init_storage = struct
  type t =
    | Complemented
    | Direct
  [@@deriving sexp_of]
end

let spec ?(style = Style.Async_and_sync_clear) ~clock ~rst_sync_n () =
  let base = Reg_spec.create ~clock ~reset:rst_sync_n () in
  let base =
    match style with
    | Async_and_sync_clear -> Reg_spec.override base ~clear:~:rst_sync_n
    | Async_only -> base
  in
  Reg_spec.override base ~reset_edge:Edge.Falling
;;

(* A register whose logical reset value is [init]. The flip-flop is named [name ^ "_cpl"] and holds
   d xor init (reset 0); the returned value, named [name], is that flip-flop xor init. With init = 0
   this is a plain register named [name]. *)
let reg_init ?(storage = Init_storage.Complemented) ?enable scope spec ~name ~init d =
  let ( -- ) = Scope.naming scope in
  let w = width d in
  if init = 0
  then reg spec ?enable d -- name
  else (
    let c = of_int ~width:w init in
    match storage with
    | Complemented ->
      let stored = reg spec ?enable (d ^: c) -- (name ^ "_cpl") in
      (stored ^: c) -- name
    | Direct ->
      let stored = reg (Reg_spec.override spec ~reset_to:c ~clear_to:c) ?enable d -- (name ^ "_cpl") in
      stored -- name)
;;
