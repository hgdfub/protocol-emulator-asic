(** The Cyclesim RTL side (tools/lockstep/README.md section H.6). *)
open Hardcaml

(** any circuit whose ports and names follow [mapping]; Cyclesim.Config.trace_all; power-up: every memory and
    register whose name ends in "_standin_mem" / "_standin_dout" filled from [seed] (default 1).
    [async_reset_emulation] (default true): Cyclesim.reset before the first row of every reset block (H.4);
    false only for the negative control of the harness tests. [dout_preset] D (README H.2, H.6; W4 checker fixes 2,
    ruling 38): every "_standin_dout" register holds D at power-up instead of a seeded value; the memories are filled
    from [seed] as without it. *)
val of_circuit :
  ?seed:int -> ?async_reset_emulation:bool -> ?dout_preset:int -> mapping:Lockstep.Mapping.t -> Circuit.t -> Lockstep.Rtl.t

(** stand-in variants of hw/rtl: "good", "comb_read", "ren_no_hold", "no_write_through" *)
val standins : string list

(** --rtl cyclesim (since 2026-11-21): the product chip boundary of hw/README.md 16.3 as W4-G G2 builds it,
    [Protoemu_rtl.Boundary.circuit] (flattened, name protoemu_boundary), with the stand-in variant [standin] (default
    "good") as its storage; ports clock, rst_sync_n, ext, op_valid, op_type, op_addr, op_data / uo_out_lo, uio_out,
    uio_oe and the exports of 16.9.5 *)
val boundary_circuit :
  ?standin:string -> ?core_variants:Protoemu_rtl.Core_units.Variants.t -> ?boundary_variant:Protoemu_rtl.Boundary.Variant.t ->
  unit -> Circuit.t

val boundary :
  ?seed:int -> ?standin:string -> ?core_variants:Protoemu_rtl.Core_units.Variants.t ->
  ?boundary_variant:Protoemu_rtl.Boundary.Variant.t -> ?dout_preset:int -> mapping:Lockstep.Mapping.t -> unit ->
  Lockstep.Rtl.t

(** --boundary-variant V (README H.11, W4-J): "good" or a name of [Protoemu_rtl.Boundary.Variant.planted] (hw/README.md
    16.9.5); Error carries the refusal text *)
val boundary_variant_of_string : string -> (Protoemu_rtl.Boundary.Variant.t, string) result

(** --core-variant V (README H.6, W4-REG1 2026-11-22; hw/README.md 19.1): "good", "core=<name>" (a planted
    Core.Variant of hw/README.md 15.8 and 15.9.6 under test/rtl's names) or "wiring=<name>" (Core_units.Wiring.planted),
    as Core_units.Variants.good with that one field replaced; Error carries the refusal text of README H.6 *)
val core_variants_of_string : string -> (Protoemu_rtl.Core_units.Variants.t, string) result

(** every accepted V, "good" first *)
val core_variant_names : string list

(** --rtl cyclesim-g1: the deprecated G1 compatibility wrapper [Protoemu_rtl.Stubs.Boundary] (hw/README.md 16.9.5:
    every OP input an unfoldable 0), the circuit of --rtl cyclesim until 2026-11-21; ports clock, rst_sync_n, ext,
    trace, frame / uo_out_lo, uio_out, uio_oe *)
val boundary_g1_circuit : ?standin:string -> unit -> Circuit.t

val boundary_g1 : ?seed:int -> ?standin:string -> ?dout_preset:int -> mapping:Lockstep.Mapping.t -> unit -> Lockstep.Rtl.t
