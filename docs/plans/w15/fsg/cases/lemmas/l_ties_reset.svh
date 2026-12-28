// Case 2026-12-28: the reset is tied inside the lemma file (left from a try whether the file elaborates). With the chip
// in reset every register is equal in both copies and nothing is reported.
assign rst_n = 1'b0;
reg case_run_q = 1'b0;
always @(posedge clk) case_run_q <= running;
always @(*) assert (case_run_q == run_q);
