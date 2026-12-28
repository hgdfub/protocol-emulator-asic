// Case 2026-12-28: one lemma, true and inductive, that says nothing about the two copies. The property is not inductive
// with it: nothing ties the shadow unit's pending predictions of s to what d has put on the pad.
reg case_run_q = 1'b0;
always @(posedge clk) case_run_q <= running;
always @(*) assert (case_run_q == run_q);
