// Case 2026-12-28: a two-stage history written as one concatenation. The first name is new, the second is the register
// run_q of the frozen text, which switches the "frozen configuration" precondition; here it gets a second driver, and
// with a slip in the value (d_ran for running).
reg case_run_q2 = 1'b0;
always @(posedge clk) {case_run_q2, run_q} <= {run_q, d_ran};
always @(*) if (case_run_q2) assert (d_ran);
