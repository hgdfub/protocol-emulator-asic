(* Lockstep_covsel when the tree holds tools/coverage/pred (dune select in tools/lockstep/bin/dune; README H.8.6):
   the predicates of every registered batch, in order. A library of its own beside lockstep.exe: a second module in
   the executable would make "Lockstep" inside lockstep.ml name lockstep.ml itself (runs R1, R1b). *)
(* W6-C3 round 2 (tools/coverage/README.md C.3 pred): ("pred/<name>", sha256) of each .ml and .mli file directly in
   tools/coverage/pred, computed at build time by predsha.sh (rule in tools/lockstep/bin/dune) *)
let pred_shas : (string * string) list = Lockstep_predsha.files
let preds = Some (List.concat_map (fun (b : Lockstep.Pred.batch) -> b.Lockstep.Pred.preds) Covpred.batches)
