(** The per-row coverage hook for W4-N (README H.8). No predicates here. *)
open Modelrun_model

type verdict = Pass | Mismatch | Model_only | Invalid of string | Error of string

type row_info = {
  row : int;
  cycle : int option;  (** the counter of the state before the row; None in reset rows *)
  rst : Stim.rst;
  v : int;
  m : int;
  op : Model.op option;
  before : (string * Model.field) list Lazy.t;  (** Model.export of state c *)
  after : (string * Model.field) list Lazy.t;  (** Model.export of state c+1 *)
  outputs : Model.outputs;
  compared : bool;
  valid : bool;
  mismatched : bool;  (** the row was compared and some compared item differed (README H.8.1) *)
  stopped : bool;  (** after the step the model is stopped by a host error (README H.8.1) *)
}

type hook = { name : string; on_row : row_info -> unit; on_end : verdict -> unit }

(** a hook that records the rows it saw and the verdict (tests of the interface) *)
val recorder : unit -> hook * (unit -> int list * verdict option)

val verdict_to_string : verdict -> string
