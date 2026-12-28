// Case 2026-12-28: made from a lemma file that was a module of its own; the head was taken off, the last line was not.
// Whatever the runner writes after this fragment is then outside the module.
reg case_run_q = 1'b0;
always @(posedge clk) case_run_q <= running;
always @(*) assert (case_run_q == run_q);
endmodule
