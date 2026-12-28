(* W4-A2 task 4 (plan 险5): a small design whose registers are named with [Scope.naming] ( -- ) and use the
   register pattern of probe/hardcaml-spike/src/rst.ml (asynchronous reset on rst_n, falling edge, plus a
   synchronous clear on the same net, reset value = clear value). Not product RTL.

   Registers (all 8 bits unless noted), updated on the rising clock edge:
     cnt   reset 0x00; when en: cnt + 1
     acc   reset 0xA5 (non-zero); when en: acc + d          (variant Bad_acc_reset: reset 0xA4)
     flag  1 bit, reset 1; every cycle: (cnt = 3), from the old cnt
     sreg  in the submodule probe_names_sub, instance u_sub; reset 0x3C; when en: sreg xor d
   Output: o = xor of all bits of (cnt xor acc xor sreg), xor flag. No register is a port of the top. *)
open! Base
open! Hardcaml
open! Signal

(* the spec of probe/hardcaml-spike/src/rst.ml (style Async_and_sync_clear) and its [with_value] *)
let spec ~clock ~rst_n () =
  let base = Reg_spec.create ~clock ~reset:rst_n () in
  let base = Reg_spec.override base ~clear:~:rst_n in
  Reg_spec.override base ~reset_edge:Edge.Falling
;;

let with_value spec ~width v =
  let c = of_int ~width v in
  Reg_spec.override spec ~reset_to:c ~clear_to:c
;;

module Sub = struct
  module I = struct
    type 'a t =
      { clock : 'a
      ; rst_n : 'a
      ; en : 'a
      ; d : 'a [@bits 8]
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t = { s : 'a [@bits 8] } [@@deriving hardcaml]
  end

  let create (scope : Scope.t) (i : Signal.t I.t) : Signal.t O.t =
    let ( -- ) = Scope.naming scope in
    let sp = with_value (spec ~clock:i.clock ~rst_n:i.rst_n ()) ~width:8 0x3C in
    let sreg = reg_fb sp ~enable:i.en ~width:8 ~f:(fun q -> q ^: i.d) -- "sreg" in
    { O.s = sreg }
  ;;

  let hierarchical scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"probe_names_sub" ~instance:"u_sub" create i
  ;;
end

module I = Sub.I

module O = struct
  type 'a t = { o : 'a } [@@deriving hardcaml]
end

type variant =
  | Good
  | Bad_acc_reset

let create ?(variant = Good) (scope : Scope.t) (i : Signal.t I.t) : Signal.t O.t =
  let ( -- ) = Scope.naming scope in
  let sp = spec ~clock:i.clock ~rst_n:i.rst_n () in
  let cnt = reg_fb sp ~enable:i.en ~width:8 ~f:(fun q -> q +:. 1) -- "cnt" in
  let acc_reset =
    match variant with
    | Good -> 0xA5
    | Bad_acc_reset -> 0xA4
  in
  let acc = reg_fb (with_value sp ~width:8 acc_reset) ~enable:i.en ~width:8 ~f:(fun q -> q +: i.d) -- "acc" in
  let flag = reg (with_value sp ~width:1 1) (cnt ==:. 3) -- "flag" in
  let sub = Sub.hierarchical scope i in
  let x = cnt ^: acc ^: sub.s in
  { O.o = reduce ~f:( ^: ) (bits_msb x) ^: flag }
;;

let circuit ?variant ~flatten () =
  let scope = Scope.create ~flatten_design:flatten () in
  let module C = Circuit.With_interface (I) (O) in
  C.create_exn ~name:"probe_names" (create ?variant scope), scope
;;
