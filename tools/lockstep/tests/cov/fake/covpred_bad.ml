(* FAKE registry with a surviving plant (tools/lockstep/tests/cov/run-cov-tests.sh): predcheck.exe must FAIL, exit 1. *)
let batches : Lockstep.Pred.batch list = [ Fake_batch.batch_bad ]
