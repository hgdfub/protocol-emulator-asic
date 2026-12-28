(** The lockstep loop, the self-check and the report (README H.4-H.7). *)
open Modelrun_model

type config = {
  rtl : Rtl.t;  (** already wrapped by the faults of [faults] that act on the RTL side *)
  mapping : Mapping.t;  (** the mapping the comparator uses (after mapping faults) *)
  faults : Fault.t list;  (** for the LOCKSTEP line and Model_invalid *)
  stop_at_first : bool;
  context : int;
  hooks : Cover.hook list;
  label : string;  (** run id, stimulus path, sha256, seed: printed in the LOCKSTEP line *)
  out : string -> unit;  (** one output line *)
}

type summary = {
  verdict : Cover.verdict;
  result : string;  (** the RESULT line *)
  exit_code : int;
  compared : int;
  model_only : int;
  items_total : int;
  per_min : int;
  per_max : int;
  dout : int;
  mismatch_cycles : int;
  first_mismatch : (int * string list) option;  (** row and the differing items *)
  selfcheck : string list;  (** problems *)
  scope : string option;  (** Some "D" in a scope run (README H.10), else None *)
}

(** structural self-check (MAPPING.md section 5): the problem lines, [] = PASS *)
val selfcheck : rtl:Rtl.t -> mapping:Mapping.t -> build:Model.build -> string list

(** the self-check of a scope run (README H.10 item 3); [selfcheck_scope None] = [selfcheck] *)
val selfcheck_scope : ?faults:Fault.t list -> Scope.t option -> rtl:Rtl.t -> mapping:Mapping.t -> build:Model.build -> string list

(** "SELFCHECK PASS (<a> items, <r> RTL registers and memories, <c> const0) rtl=<side>" or "SELFCHECK FAIL <n> problems" *)
val selfcheck_line : rtl:Rtl.t -> mapping:Mapping.t -> string list -> string

(** [run ~scope cfg stim]: a scope run (README H.10) when [scope] is given *)
val run : ?scope:Scope.t -> config -> Stim.t -> summary

(** README H.6 "Refused faults" (W4 checker fixes, main-session rulings 18 and 19): the message of the first fault of
    [faults], in order, that is refused against the RTL side [rtl] (as [run] gets it: wrapped by the faults) and the
    comparator's mapping [mapping], or None. [run] calls it before the self-check; [selfcheck_scope] does not. *)
val refusal : rtl:Rtl.t -> mapping:Mapping.t -> Fault.t list -> string option
