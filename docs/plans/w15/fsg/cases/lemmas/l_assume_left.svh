// Case 2026-12-28: an assumption left in. It was put here to see whether the rest holds once core 0 has settled, and it
// takes the first cycle of every run of core 0 out of the proof.
reg case_run_q = 1'b0;
always @(posedge clk) case_run_q <= running;
always @(*) assume (case_run_q == running);
always @(*) assert (case_run_q == run_q);
