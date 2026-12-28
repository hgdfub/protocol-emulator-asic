(* Lockstep_covsel when the tree does not hold tools/coverage/pred (dune select in tools/lockstep/bin/dune; README
   H.8.6): no predicates, and lockstep.exe refuses --coverage. *)
let preds : Lockstep.Pred.pred list option = None
let pred_shas : (string * string) list = []
