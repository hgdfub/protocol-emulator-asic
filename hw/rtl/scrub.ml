(* The post-reset scrub and the program-port multiplexer (W4-G step G2; hw/README.md section 16.9.2; isa.md at tag
   s13-w4a §3.3.3 program-macro port use, §3.13.3 scrub; rd RD-71, RD-83).

   chip_scrub_addr (9 bits, R+C, reset 0): +1 per cycle while < SCRUB_CYCLES, then held, so a in R+a and 256 from
   R+256 on (RD-71). chip_scrub_active (a wire, no flip-flop) = addr < 256; BUSY = active.
   [port] is the multiplexer of one program macro: rst_sync asserted -> MEN = WEN = REN = 0; scrub cycle R+a -> MEN =
   WEN = 1, REN = 0, ADDR = a, DIN = 0; program write -> MEN = WEN = 1, REN = 0, ADDR = the write address, DIN = the
   word; otherwise MEN = 1, WEN = 0, REN = the core's request, ADDR = the core's request, DIN = 0.

   [Variant] values other than [Good] are planted defects for test/rtl/test_boundary_g2.ml only. *)

open! Base
open Hardcaml
open Signal

module Variant = struct
  type t =
    | Good
    | Holds_255 (* the scrub ends after 255 writes: address 255 is never written *)
    | Starts_at_1 (* ADDR = a + 1 in R+a *)
    | Ren_on_write (* REN = 1 in a program write *)
    | Men_in_reset (* MEN = 1 while rst_sync is asserted *)
    | Din_in_scrub (* DIN = the program word during the scrub *)
  [@@deriving sexp_of]

  let planted =
    [ "holds_255", Holds_255
    ; "starts_at_1", Starts_at_1
    ; "ren_on_write", Ren_on_write
    ; "men_in_reset", Men_in_reset
    ; "din_in_scrub", Din_in_scrub
    ]
  ;;
end

let addr_bits = 9

(* the controller: (active, address) *)
let controller ?(variant = Variant.Good) scope ~clock ~rst_sync_n =
  let ( -- ) = Scope.naming scope in
  let spec = Rst.spec ~clock ~rst_sync_n () in
  let last = if Poly.equal variant Variant.Holds_255 then Params.scrub_cycles - 1 else Params.scrub_cycles in
  let q = wire addr_bits in
  let active = (q <:. last) -- "chip_scrub_active" in
  let addr = reg spec (mux2 active (q +:. 1) q) -- "chip_scrub_addr" in
  q <== addr;
  active, addr
;;

module Port = struct
  type 'a t =
    { men : 'a
    ; wen : 'a
    ; ren : 'a
    ; addr : 'a [@bits 8]
    ; din : 'a [@bits 16]
    }
  [@@deriving hardcaml]
end

let port ?(variant = Variant.Good) ~rst_sync_n ~active ~scrub_addr ~wprog ~wprog_addr ~wprog_data ~core_ren ~core_addr () =
  let is v = Poly.equal variant v in
  let run = if is Variant.Men_in_reset then vdd else rst_sync_n in
  let a = sel_bottom scrub_addr 8 in
  let a = if is Variant.Starts_at_1 then a +:. 1 else a in
  let write = active |: wprog in
  { Port.men = run
  ; wen = rst_sync_n &: write
  ; ren = rst_sync_n &: if is Variant.Ren_on_write then mux2 active gnd (wprog |: core_ren) else ~:write &: core_ren
  ; addr = mux2 active a (mux2 wprog wprog_addr core_addr)
  ; din = (if is Variant.Din_in_scrub then mux2 write wprog_data (zero 16) else mux2 wprog (mux2 active (zero 16) wprog_data) (zero 16))
  }
;;

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; wprog : 'a
    ; wprog_addr : 'a [@bits 8]
    ; wprog_data : 'a [@bits 16]
    ; core_ren : 'a
    ; core_addr : 'a [@bits 8]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { active : 'a
    ; scrub_addr : 'a [@bits 9]
    ; port : 'a Port.t [@rtlprefix "port_"]
    }
  [@@deriving hardcaml]
end

(* the controller and one port, every input a port of the same name; outputs active, scrub_addr, port_<field> *)
let circuit ?variant () =
  let scope = Scope.create ~flatten_design:true () in
  let i = I.map2 I.port_names I.port_widths ~f:Signal.input in
  let active, scrub_addr = controller ?variant scope ~clock:i.clock ~rst_sync_n:i.rst_sync_n in
  let port =
    port
      ?variant
      ~rst_sync_n:i.rst_sync_n
      ~active
      ~scrub_addr
      ~wprog:i.wprog
      ~wprog_addr:i.wprog_addr
      ~wprog_data:i.wprog_data
      ~core_ren:i.core_ren
      ~core_addr:i.core_addr
      ()
  in
  let o = { O.active; scrub_addr; port } in
  Circuit.create_exn ~name:"scrub_test" (O.to_list (O.map2 O.port_names o ~f:Signal.output))
;;
