(** Converters to "lockstep stimulus 1" (README H.3). *)
open Modelrun_model

(** a tools/modelrun script; raises [Stim.Bad] or [Modelrun.Script_error] *)
val of_modelrun : ?build:Model.build -> ?low:int -> string -> Stim.t

(** V(c) of every cycle as Modelrun.run ~on_cycle gives it (default build; the cross-check of the converter) *)
val modelrun_v : string -> int array

(** a ditto trace; [check_q] (default true) requires Ditto.Q.form of each cycle to equal the trace's Q *)
val of_ditto : ?build:Model.build -> ?low:int -> ?check_q:bool -> string -> Stim.t

(** OCaml tests: h.ml-style helpers *)
module Builder : sig
  type b

  (** [dout_preset]: the stimulus's DOUT preset (README H.2; W4 checker fixes 2) *)
  val create : ?period:int -> ?build:Model.build -> ?sources:string list -> ?dout_preset:int -> unit -> b

  (** [low] L rows (default 1) and two 1 rows *)
  val reset : ?low:int -> b -> unit

  (** one row with R = 0 *)
  val cycle : ?v:int -> ?op:Model.op -> b -> unit

  val idle : b -> int -> unit

  (** idle until the counter of the next row is c *)
  val goto : b -> int -> unit

  (** the counter of the next row (None before the first reset) *)
  val counter : b -> int option

  val wprog : int -> int -> int -> Model.op
  val wcfg : int -> int -> int -> Model.op
  val ctrl : int -> int -> Model.op
  val push : int -> int -> Model.op
  val pop : int -> Model.op
  val wevt : set:int -> clr:int -> Model.op
  val wreg : int -> int -> int -> Model.op
  val clear_latch : Model.op

  (** S1-S5 apply *)
  val to_stim : b -> Stim.t
end
