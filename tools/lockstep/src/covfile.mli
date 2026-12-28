(** The writer of the coverage files of lockstep and model-only runs (W4-N, 2026-11-21; contract
    tools/lockstep/README.md H.8.3-H.8.6; format tools/coverage/README.md C.3 "protoemu-coverage 1"). *)

(** the C.3 header values a run does not know by itself (H.8.6 gives the CLI defaults) *)
type header = { run : string; test : string; seed : string; model : string; design : string; stimulus : string option }

(** C.3 SEG *)
type seg = Cmp | Unc | Herr

(** "cmp", "unc", "herr" *)
val seg_to_string : seg -> string

(** H.8.5: the problems of a predicate list, [] = none; [meta] (default true): META-001 is required *)
val check_preds : ?meta:bool -> Pred.pred list -> string list

(** H.8.6 item 6: None if every value is a C.3 word (0x21-0x7E) and the run id matches [A-Za-z0-9._:+-]+, else
    "<key> <value> is not a C.3 word" or "run <value> is not a C.3 run id"; [design] only when [lockstep] *)
val check_header : lockstep:bool -> header -> string option

(** H.8.3: the writer hook (name "coverage") of one lockstep run of [stim]; writes [path] at [on_end]. Raises
    [Invalid_argument msg] if [check_preds preds] or [check_header ~lockstep:true header] fails. [side] (default "-")
    is the RTL side's name, written in a comment line. *)
val hook :
  ?side:string -> ?pred_shas:(string * string) list -> preds:Pred.pred list -> header:header -> stim:Stim.t -> path:string -> unit ->
  Cover.hook
(** [pred_shas] (W6-C3 round 2, tools/coverage/README.md C.3 [pred]; default []): ("pred/<name>", sha256) of each
    predicate source file the writer was built from, written as one [pred] line each after the stimulus line. *)

(** the result of a model-only run (H.8.4) *)
type mo = {
  rows_run : int;  (** rows stepped *)
  error : string option;  (** why the run stopped early (a predicate or the model raised), None if it completed *)
  windows : (int * int option) list;  (** host-error windows: FROM, Some TO, or None for [end] *)
  hits : (string * string * seg * int * int) list;  (** id, label, segment, COUNT, FIRST, in the order of the file *)
  hit_rows : ((string * string) * int list) list;  (** (id, label) -> every row with a hit of it, ascending *)
}

(** H.8.4: a model-only run of [stim] with [preds]; with [out] = (path, header) the C.3 model-only file is written.
    [meta] as in [check_preds]. Raises [Invalid_argument msg] if the checks fail. *)
val model_only : ?meta:bool -> ?pred_shas:(string * string) list -> preds:Pred.pred list -> ?out:string * header -> Stim.t -> mo

(** H.8.6: the coverage set-up of [lockstep.exe run]. [opts]: the [--coverage] and [--cov-*] options as given, keys
    without the leading "--" ("coverage", "cov-model", "cov-run", "cov-test", "cov-seed", "cov-design",
    "cov-stimulus"); [preds]: None when lockstep.exe was built without tools/coverage/pred; [md5]: the hex of the
    LOCKSTEP line; [faults]: some [--fault] was given. [Ok None] when no such option is given, [Ok (Some hook)], or
    [Error message] by the checks 1-8 of H.8.6, in that order. *)
val cli_hook :
  preds:Pred.pred list option ->
  pred_shas:(string * string) list ->
  opts:(string * string) list ->
  rtl:string ->
  stim_path:string ->
  md5:string ->
  stim:Stim.t ->
  faults:bool ->
  (Cover.hook option, string) result
