(** The bin-predicate interface of the V2 coverage (W4-N, 2026-11-21; contract tools/coverage/pred/README.md and
    tools/lockstep/README.md H.8.2). Predicates are role 己's, in tools/coverage/pred/ (library covpred); they see only
    the model and the inputs (bins.txt L237-241), never the RTL. *)
open Modelrun_model

(** what a predicate sees of one row *)
type view = {
  row : int;  (** K: 0-based stimulus row = the C.3 cycle number *)
  cycle : int option;  (** the model's counter c of the state before the row; None in a reset row *)
  rst : bool;  (** R is L or 1: the model was stepped with ~rst:true *)
  v : int;  (** V(c) *)
  m : int;  (** M = V AND NOT (RBE2 << 5), RBE2 of the state before the row (README H.3) *)
  op : Model.op option;
  before : (string * Model.field) list Lazy.t;  (** Model.export of the state before the step (state c) *)
  after : (string * Model.field) list Lazy.t;  (** Model.export after the step (state c+1) *)
  outputs : Model.outputs;
  get_before : string -> Model.field option;  (** lookup in [before] by export name *)
  get_after : string -> Model.field option;  (** lookup in [after] *)
  dout_preset : int option;
      (** the stimulus's DOUT preset (README H.2; W4 checker fixes 2, ruling 38, bin RUN-032); None without one *)
}

(** a declared case list (tools/coverage/README.md C.3) *)
type cases =
  | Single  (** "none": the single case "-" *)
  | Labels of string list  (** "list:L1,L2,...", declared order *)
  | Dec of int * int  (** "range:LO..HI", decimal labels *)
  | Hex of int * int * int  (** LO, HI, W: "range:0x..0x..", labels "0x" + W upper-case hex digits *)

(** [make ()] gives a fresh evaluator for one run; it is called once per row, in row order, and returns the labels
    of the cases of bin [id] hit in that row *)
type pred = { id : string; cases : cases; make : unit -> view -> string list }

(** what a model-only run of a batch stimulus must give for one case (README P.5) *)
type expectation =
  | First of int  (** the first row with a hit of the case is this row *)
  | Rows of int list  (** exactly these rows, ascending *)
  | Never  (** no hit *)

type expect = { stim : string; bin : string; label : string; want : expectation }

(** a planted wrong predicate: [wrong] replaces the evaluator of bin [target] *)
type plant = { plant : string; target : string; wrong : unit -> view -> string list }

type batch = {
  batch : string;
  preds : pred list;
  stims : (string * Stim.t Lazy.t) list;
  expects : expect list;
  plants : plant list;
}

(** ["-"]: the hit of a [Single] bin *)
val one : string list

(** the label of case n of a [Dec] list *)
val dec : int -> string

(** the label of case n of a [Hex (_, _, width)] list: "0x" and exactly [width] upper-case hex digits *)
val hex : width:int -> int -> string

(** the C.3 CASES field: "none", "list:A,B", "range:0..511", "range:0x0000..0x1FFF" *)
val cases_to_string : cases -> string

(** every label, in the declared order (ranges ascending) *)
val labels : cases -> string list

(** the number of cases *)
val count : cases -> int

(** [mem cases label]: label is a case of the list, in canonical form *)
val mem : cases -> string -> bool

(** the 0-based position of a case in the declared order (ranges: value - LO), None if not a case *)
val index : cases -> string -> int option

(** None if the list is valid (tools/lockstep/README.md H.8.5), else Some reason *)
val check_cases : cases -> string option

(** [Some n] iff the field is [V n] *)
val value_before : view -> string -> int option

val value_after : view -> string -> int option
