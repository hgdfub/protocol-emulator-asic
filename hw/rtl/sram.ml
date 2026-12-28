(* SRAM interface with two implementations behind one signature (design v1 §3.10 M1; isa §3.3.3;
   tape §13.1), generalised from the P0-3 spike (probe/hardcaml-spike/src/sram_store.ml) to both macro
   geometries:
     [Prog]    RM_IHPSG13_1P_256x16_c2_bm_bist (program store, one per core; also the record macro of
               area-ladder step 3)
     [Rec_512] RM_IHPSG13_1P_512x16_c2_bm_bist (record store, W4-W5 build)
   [create impl ~instance scope i] is the one entry point; [impl] selects
   - [Macro ties]: the synthesis view, an Instantiation of the macro with the fixed instance name
     [instance] (it is a config.json MACROS key, RD-76) and the tie-offs of design v1 L152 / isa §3.3.3:
     A_BM = 16'hFFFF, A_DLY = 1, A_BIST_EN = 0 and every other BIST input 0, as constants. The instance
     carries the attribute (* keep *) so that synthesis keeps the macro even where nothing reads DOUT
     (the W4-A skeleton; harmless once DOUT is used). Cyclesim cannot simulate an Instantiation.
   - [Standin variant]: the Cyclesim view. Contract (v1 L153; tape L1625-1627): one-cycle synchronous
     read (MEN & REN & ~WEN: dout <- mem[addr] at the edge); REN = 0 holds dout; MEN & WEN writes
     mem[addr] <- din and, with REN, also dout <- din (write-through); MEN = 0 does nothing; dout has
     no reset. The stand-in has no BM or BIST input (it equals the macro under the tie-offs; M1).
   Power-up (documented choice): the macro's array and DOUT are X (IHP model: uninitialised regs); the
   stand-in's Verilog has the same X (no reset, no initial). Cyclesim has no X and starts both at 0, so
   Cyclesim tests represent "X" by filling every memory named "<..>standin_mem" and register named
   "<..>standin_dout" with seeded random values (test/rtl/powerup.ml) and run several seeds; a design
   that depends on power-up contents then differs between seeds.
   Planted defects for negative controls only: ties other than [Ties.product] (BM = 0, A_DLY = 0) and
   the stand-in variants other than [Good]. *)

open! Base
open! Hardcaml
open! Signal

let data_bits = 16

module Ties = struct
  type t =
    { bm : int
    ; dly : int
    }
  [@@deriving sexp_of]

  let product = { bm = 0xFFFF; dly = 1 }
end

module Standin_variant = struct
  type t =
    | Good
    | Comb_read (* planted: dout = mem[addr] combinationally, no output register *)
    | Ren_no_hold (* planted: dout loads whenever MEN = 1, REN ignored *)
    | No_write_through (* planted: a write with REN returns the old word *)
  [@@deriving sexp_of]
end

module Impl = struct
  type t =
    | Macro of Ties.t
    | Standin of Standin_variant.t
  [@@deriving sexp_of]
end

module type Geometry = sig
  val macro_name : string
  val addr_bits : int
end

module Make (G : Geometry) = struct
  let macro_name = G.macro_name
  let addr_bits = G.addr_bits
  let words = 1 lsl G.addr_bits

  module I = struct
    type 'a t =
      { clock : 'a
      ; men : 'a
      ; wen : 'a
      ; ren : 'a
      ; addr : 'a [@bits G.addr_bits]
      ; din : 'a [@bits 16]
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t = { dout : 'a [@bits 16] } [@@deriving hardcaml]
  end

  let macro (ties : Ties.t) ~instance (i : Signal.t I.t) : Signal.t O.t =
    let o =
      Instantiation.create
        ~instance
        ~attributes:[ Rtl_attribute.create "keep" ]
        ()
        ~name:G.macro_name
        ~inputs:
          [ "A_CLK", i.clock
          ; "A_MEN", i.men
          ; "A_WEN", i.wen
          ; "A_REN", i.ren
          ; "A_ADDR", i.addr
          ; "A_DIN", i.din
          ; "A_DLY", of_int ~width:1 ties.dly
          ; "A_BM", of_int ~width:data_bits ties.bm
          ; "A_BIST_CLK", gnd
          ; "A_BIST_EN", gnd
          ; "A_BIST_MEN", gnd
          ; "A_BIST_WEN", gnd
          ; "A_BIST_REN", gnd
          ; "A_BIST_ADDR", zero G.addr_bits
          ; "A_BIST_DIN", zero data_bits
          ; "A_BIST_BM", zero data_bits
          ]
        ~outputs:[ "A_DOUT", data_bits ]
    in
    { O.dout = Map.find_exn o "A_DOUT" }
  ;;

  (* the stand-in's state is named <instance>_standin_mem and <instance>_standin_dout (scoped) *)
  let standin (variant : Standin_variant.t) ~instance (scope : Scope.t) (i : Signal.t I.t) : Signal.t O.t =
    let ( -- ) = Scope.naming scope in
    let write = i.men &: i.wen in
    let old =
      (multiport_memory
         words
         ~name:(Scope.name scope (instance ^ "_standin_mem"))
         ~write_ports:
           [| { write_clock = i.clock; write_address = i.addr; write_enable = write; write_data = i.din } |]
         ~read_addresses:[| i.addr |]).(0)
    in
    let registered load d =
      (* No reset: DOUT of the macro has none. No register enable either: the hold is a feedback mux.
         Hardcaml v0.17.1 Cyclesim keeps two copies of every register (the visible value and the value
         computed at the clock edge); Cyclesim.Reg.of_int, which the power-up fill uses, sets only the
         visible one, and an enabled register that does not load at an edge copies the other, stale,
         one back (cyclesim_compile.ml, Reg with enable). Without an enable every edge recomputes the
         value from the visible one, so a filled power-up value is held like X is held in Verilog.
         The mux is built with Signal.Unoptimized: where MEN and REN are tied to 0 (the W4-A skeleton)
         the folded mux would cut the memory off and Hardcaml would drop the stand-in's array. *)
      let q = wire data_bits in
      let r =
        reg (Reg_spec.create ~clock:i.clock ()) (Signal.Unoptimized.mux2 load d q)
        -- (instance ^ "_standin_dout")
      in
      q <== r;
      r
    in
    let dout =
      match variant with
      | Good -> registered (i.men &: i.ren) (mux2 i.wen i.din old)
      | Comb_read -> old -- (instance ^ "_standin_comb")
      | Ren_no_hold -> registered i.men (mux2 i.wen i.din old)
      | No_write_through -> registered (i.men &: i.ren) old
    in
    { O.dout }
  ;;

  let create (impl : Impl.t) ~instance (scope : Scope.t) (i : Signal.t I.t) : Signal.t O.t =
    match impl with
    | Macro ties -> macro ties ~instance i
    | Standin variant -> standin variant ~instance scope i
  ;;
end

module Prog = Make (struct
    let macro_name = "RM_IHPSG13_1P_256x16_c2_bm_bist"
    let addr_bits = 8
  end)

module Rec_512 = Make (struct
    let macro_name = "RM_IHPSG13_1P_512x16_c2_bm_bist"
    let addr_bits = 9
  end)
