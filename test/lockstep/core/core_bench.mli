(** The W4-D V2 core bench (role 乙, 2026-11-20): an RTL side of the lockstep harness (tools/lockstep/README.md H.6)
    made of the D3 core units (hw/README.md 15.10) under Cyclesim, the program-macro stand-ins and an environment that
    does what W4-G will do, from the stimulus row and the model's state before the row. Contract:
    docs/plans/w4-d-v2/README.md section 8. Runs only with [--scope D] (README H.10). *)
open Modelrun_model

(** the environment met something the bench cannot pass on (README 8.3): the run ends with a bench error *)
exception Out_of_scope of string

(** [port_node n f]: the macro-port node of item port.<n>.<F> in the bench, "prog<n>_<f>" (README 8.4) *)
val port_node : int -> string -> string

(** the bench mapping (README 8.4): Lockstep.Mapping.default with the 15 port rows on [port_node] *)
val mapping : Lockstep.Mapping.t

(** the names of the RTL planted defects (README 8.6): Core.Variant and Core_units.Wiring values *)
val core_variant_names : string list

val wiring_variant_names : string list

(** "good", "core=<name>", "wiring=<name>"; raises [Failure] for anything else *)
val variant_of_string : string -> Protoemu_rtl.Core_units.Variants.t

(** environment faults (README 8.7) *)
type env_fault = Wprog_dropped | Op_core_swap | Latch_never

val env_fault_names : string list

(** raises [Failure] *)
val env_fault_of_string : string -> env_fault

(** the environment of one row (README 8.3) *)
type env = {
  core : (string * int) list array;  (** per core: the Env fields with a non-zero value (op_start, op_wr_idx, ...) *)
  host_set : int;
  host_clr : int;
  wr : (int * int) option array;  (** per core: a program-port write (address, data) *)
  latch_full : bool;
}

(** [environment s ~rst ~m ~op]: the environment of a row from the model state [s] before the row ([s] is not
    changed); raises [Out_of_scope] *)
val environment : ?env_fault:env_fault -> Model.t -> rst:bool -> m:int -> op:Model.op option -> env

(** the input port of Env field [f] of unit n: "env<n>_<f>" *)
val env_port : int -> string -> string

(** the Env fields the environment drives from the OP of the row (README 8.3) *)
val op_fields : string list

(** the Env fields the bench ties to 0 (README 8.3): at the pin every one of them is a field of Core_units.Env, and
    every Env field other than dout and latched is in [op_fields] or here (round 2, 2026-11-21, README 8.13) *)
val zero_fields : string list

(** the bench circuit (README 8.2) *)
val circuit : ?variants:Protoemu_rtl.Core_units.Variants.t -> unit -> Hardcaml.Circuit.t

(** the RTL side "bench" (README 8.5); [build] must be the W4-W5 build *)
val side :
  ?seed:int ->
  ?variants:Protoemu_rtl.Core_units.Variants.t ->
  ?env_fault:env_fault ->
  build:Model.build ->
  mapping:Lockstep.Mapping.t ->
  unit ->
  Lockstep.Rtl.t
