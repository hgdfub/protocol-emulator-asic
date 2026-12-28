(** The batch check of the bin predicates (W4-N, 2026-11-21; contract tools/coverage/pred/README.md P.6; W4 plan
    定19: each batch is red first on a model-only run with a planted wrong predicate). *)

(** [run ~bins ~out ~model ~line batches] prints the PRED-CHECK lines of README P.6 through [line] and returns true
    iff it printed "PRED-CHECK RESULT PASS". [bins]: the bin list (default "model/bins.tsv"); [out]: an existing
    directory for the model-only coverage files of P.6 item 6; [model]: their model field (default "-"). *)
val run : ?bins:string -> ?out:string -> ?model:string -> line:(string -> unit) -> Pred.batch list -> bool
