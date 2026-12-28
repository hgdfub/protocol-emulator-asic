(* The per-row coverage hook for W4-N (README H.8). No predicates here. *)
open Modelrun_model

type verdict = Pass | Mismatch | Model_only | Invalid of string | Error of string

type row_info = {
  row : int;
  cycle : int option;
  rst : Stim.rst;
  v : int;
  m : int;
  op : Model.op option;
  before : (string * Model.field) list Lazy.t;
  after : (string * Model.field) list Lazy.t;
  outputs : Model.outputs;
  compared : bool;
  valid : bool;
  mismatched : bool;
  stopped : bool;
}

type hook = { name : string; on_row : row_info -> unit; on_end : verdict -> unit }

let recorder () =
  let rows = ref [] and v = ref None in
  ({ name = "recorder"; on_row = (fun r -> rows := r.row :: !rows); on_end = (fun x -> v := Some x) },
   fun () -> (List.rev !rows, !v))

let verdict_to_string = function
  | Pass -> "PASS"
  | Mismatch -> "MISMATCH"
  | Model_only -> "MODEL-ONLY"
  | Invalid m -> "INVALID: " ^ m
  | Error m -> "ERROR: " ^ m
