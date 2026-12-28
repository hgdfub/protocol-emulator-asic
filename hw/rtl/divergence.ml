(* ASSERT/FAIL, the FW event outlet of one core and its halt on divergence (W4-D step D2; hw/README.md section
   15.9.4; isa.md at tag s13-w4a: §4.5 L2867-2910, §8.8 L7417-7438, §8.9.6 L7519-7530, §3.14.5 L2354-2366,
   §3.14.7 L2400, RD-03).

   No state. In cycle c:
     assert_fail = an ASSERT (`01iccccc11kkkkkk`) retiring in c, not killed by the per-core RESET OP, with
                   met = 0 (cond[c] XOR i = 0)
     fw_event    = fw_trap | assert_fail      (fw_trap: the core's trap, already killed by the RESET OP)
     fw_code     = fw_trap ? 0x40 : {00, k}   (the FW divergence code; a trap and a retire never coincide)
     div_halt    = HALT_ON_DIV & latched      (latched: the chip-wide first-divergence latch (W4-G) writes this
                   core's entry in c; the core then halts from c+1 like a STOP in c: the retiring ASSERT
                   completes, PC = n1)
   The divergence latch, counter, ATTN and TRIG_OUT are W4-G's; they take fw_event and fw_code. Without a latch
   (LATCH_PRESENT = 0, area-ladder step 5) ASSERT is a 1-cycle no-op and a trap only halts and sets ILL:
   fw_event = 0. The LATE/EXTRA/0x41 reports of core0's shadow unit (W6) and HALT_ON_DIV for them also go
   through the latch's [latched].

   [Variant] values other than [Good] are for test/rtl/test_core_unit.ml only: [Stub] gives the D1 tie values,
   [Halt_without_latch] halts on any own FW event, latched or not. *)

open! Base
open Hardcaml
open Signal
module E = Protoemu_isa.Encoding
module G = E.Gates (Signal)

module Variant = struct
  type t =
    | Good
    | Stub
    | Halt_without_latch
  [@@deriving sexp_of]
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; op_reset : 'a
    ; fw_trap : 'a
    ; retire : 'a
    ; dout : 'a [@bits 16]
    ; met : 'a (* the core's condition result (Core.O.met) *)
    ; halt_on_div : 'a (* CORE_OPT[0] *)
    ; latched : 'a (* the divergence latch takes this core's entry in this cycle (W4-G) *)
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { div_halt : 'a
    ; fw_event : 'a
    ; fw_code : 'a [@bits 8]
    }
  [@@deriving hardcaml]
end

let trap_code = 0x40

let create ?(variant = Variant.Good) ?(params = Params.w4_w5) ~index scope (i : Signal.t I.t) : Signal.t O.t =
  if Poly.equal variant Variant.Stub
  then { O.div_halt = gnd; fw_event = gnd; fw_code = zero 8 }
  else (
    let ( -- ) = Scope.naming scope in
    let nm s = Printf.sprintf "core%d_%s" index s in
    let row = E.row ~tw:Params.tw "ASSERT" in
    (* without a latch the outlet is absent: no named wire that nothing reads (lint, hw/README.md 15.7) *)
    let fw_event =
      if params.Params.latch_present
      then (
        let assert_fail = wire 1 -- nm "assert_fail" in
        assert_fail <== (i.retire &: ~:(i.op_reset) &: G.fixed row i.dout &: ~:(i.met));
        i.fw_trap |: assert_fail)
      else gnd
    in
    let fw_code = mux2 i.fw_trap (of_int ~width:8 trap_code) (uresize (G.field row 'k' i.dout) 8) in
    let div_halt =
      match variant with
      | Variant.Halt_without_latch -> i.halt_on_div &: fw_event
      | _ -> i.halt_on_div &: i.latched
    in
    { O.div_halt; fw_event; fw_code })
;;
