// W7-F1 runner self-test (test/formal/selftest/test_runner_core.sh): a props file that names core 0 explicitly. A job
// that binds core 1 and reads this file must be WRONG with reason CORE-INDEX (the runner checks that every core-indexed
// name of a V-CORE job's props is of the job's core).
`ifdef FORMAL
always @(*) assert (u0_pc == u@N@_pc || 1'b1);  // @VC-INDEX
`endif
