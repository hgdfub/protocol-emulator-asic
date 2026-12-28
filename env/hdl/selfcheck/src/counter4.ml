(* ([@@deriving hardcaml] already includes sexp_of: ppx_hardcaml_zero.ml L972 in hardcaml v0.17.1.)
   Image self-check design: a 4-bit counter with an active-low asynchronous reset (the
   reset style chosen in design v1 section 3.9), a synchronous clear and an enable.
   [variant] exists only so the self-check can build a known-bad design (negative control)
   from the same source: every judge in selfcheck.sh must accept [Good] and reject [Mutant]. *)

open! Base
open! Hardcaml

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_n : 'a
    ; clear : 'a
    ; enable : 'a
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t = { count : 'a [@bits 4] } [@@deriving hardcaml]
end

type variant =
  | Good (* count <- count + 1 when enabled *)
  | Mutant (* count <- count + 2 when enabled: the planted bug *)

let increment_of = function
  | Good -> 1
  | Mutant -> 2
;;

let create variant (i : Signal.t I.t) : Signal.t O.t =
  let open Signal in
  let spec =
    Reg_spec.override
      (Reg_spec.create ~clock:i.clock ~reset:i.rst_n ~clear:i.clear ())
      ~reset_edge:Edge.Falling
  in
  let count = reg_fb spec ~enable:i.enable ~width:4 ~f:(fun d -> d +:. increment_of variant) in
  { O.count }
;;

let circuit variant =
  let module C = Circuit.With_interface (I) (O) in
  C.create_exn ~name:"counter4" (create variant)
;;
