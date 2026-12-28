(** RUN-038: the two-run check (role 乙, 2026-11-21; contract tools/coverage/pred/README.md P.7). Bin RUN-038 (SIM):
    "Paired runs: the same halted OP sequence under two different V streams gives equal state outside the H-FREEZE
    exempt set in every cycle"; "Two lockstep runs, states compared by script". *)
open Modelrun_model

(** {1 Inputs: a run = (stimulus file, its lockstep coverage file)} *)

(** the header facts of a C.3 coverage file that the check needs (P.7.2 item 1) *)
type cov = {
  path : string;
  run : string;
  stimulus : string;       (** the [stimulus] header word *)
  source : string;
  model : string;
  design : string;
  cycles : int;
  compared : int;
  mismatches : int;
  verdict : string;
  herr : int;              (** number of [herr] lines *)
  meta_declared : bool;    (** a [declare META-001 ...] line *)
  meta_hits : int;         (** [hit META-001 ...] lines *)
}

(** reads the header facts; [Error] names the file and the problem (line 1, a missing or malformed key) *)
val read_cov : string -> (cov, string) result

type run = { stim_path : string; stim : Lockstep.Stim.t; md5 : string; cov : cov }

(** [load ~stim ~cov]: parses both and checks that [cov]'s [stimulus] ends in "@md5:" ^ the MD5 of the stimulus file
    (Digest.file, hex) and that [cycles] = the stimulus's row count *)
val load : stim:string -> cov:string -> (run, string) result

(** {1 The decision (P.7.2)} *)

(** the exempt items of isa 2.18.3 that are exempt in every row; TP0 and TP1 are exempt in a row where either side's
    value is not [V 0] *)
val exempt : string list

type plant = { item : string; row : int }

(** "ITEM@ROW" *)
val parse_plant : string -> (plant, string) result

type outcome = Hit | Miss of string | Fail of string | Err of string

type report = {
  outcome : outcome;
  premises : (string * bool * string) list;    (** passing, same-build, same-ops, v-differ, halted: name, holds, detail *)
  diffs : (int * string * string * string) list;  (** the first differing row: row, item, A value, B value (at most 20) *)
  rows : int;
  v_rows_differ : int;
  items_compared : int;
  exempt_differ : int;                         (** rows in which some exempt item differs *)
}

(** [decide ~model a b]: inputs (model of both = [model], equal designs, different run ids, source lockstep, a
    plant naming an export item and a row), the five premises, then the comparison *)
val decide : ?plant:plant -> model:string -> run -> run -> report

val string_of_field : Model.field -> string
val outcome_to_string : outcome -> string

(** the pair file of P.7.3 for a HIT (the text; the caller writes it) *)
val pair_file : run -> run -> string

(** {1 The generator (P.7.4)} *)

(** one L row, two 1 rows, then [rows] rows; OPs from [ops_seed] alone (filtered on the model with V = 0 and V =
    0x1FFF), V from [v_seed] *)
val gen : ops_seed:int -> v_seed:int -> rows:int -> Lockstep.Stim.t
