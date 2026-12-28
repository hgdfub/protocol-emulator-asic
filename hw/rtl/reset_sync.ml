(* Reset synchroniser (isa §2.17, §3.13; design v1 §3.9), copied from the P0-3 spike
   (probe/hardcaml-spike/src/reset_sync.ml). Two flip-flops rs_meta and rs_sync, asynchronously
   cleared by rst_n (active low), D of the first = 1, D of the second = Q of the first; they carry no
   synchronous clear (rst_n is the asynchronous pad; the netlist rule R2 wants D = 1 and D = stage 1).
   rst_sync_n falls together with rst_n, without a clock; after rst_n rises it stays low through the
   first clock edge r (the first stage captures 1) and rises at edge r+1: the reset-release cycle
   R = r+1 is the first cycle with rst_sync deasserted (isa §3.13.2; R = s+3 where s is the last
   cycle with rst_n low).
   [One_stage] is a planted defect for the negative controls only; its single flip-flop also carries
   the name rs_sync, so that a test observing rs_sync sees the wrong timing rather than a missing name. *)

open! Base
open! Hardcaml
open! Signal

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_n : 'a
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t = { rst_sync_n : 'a } [@@deriving hardcaml]
end

module Variant = struct
  type t =
    | Good
    | One_stage
  [@@deriving sexp_of]
end

let create ?(variant = Variant.Good) (scope : Scope.t) (i : Signal.t I.t) : Signal.t O.t =
  let ( -- ) = Scope.naming scope in
  let spec =
    Reg_spec.override (Reg_spec.create ~clock:i.clock ~reset:i.rst_n ()) ~reset_edge:Edge.Falling
  in
  let meta = reg spec vdd -- "rs_meta" in
  let out =
    match variant with
    | Good -> reg spec meta -- "rs_sync"
    | One_stage -> meta -- "rs_sync"
  in
  { O.rst_sync_n = out }
;;

let hierarchical ?variant scope i =
  let module H = Hierarchy.In_scope (I) (O) in
  H.hierarchical ~scope ~name:"protoemu_reset_sync" ~instance:"u_reset_sync" (create ?variant) i
;;
