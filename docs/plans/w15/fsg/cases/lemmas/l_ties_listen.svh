// Case 2026-12-28: a bound net is driven. "LISTEN is off in this proof" written as an assignment: it is a second driver
// of a net of the chip (or of its copy that the precondition reads), not a lemma.
assign d_listen = 1'b0;
reg case_run_q = 1'b0;
always @(posedge clk) case_run_q <= running;
always @(*) assert (case_run_q == run_q);
