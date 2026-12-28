// Case 2026-12-28: the file declares a register of its own for "core 0 ran in the cycle before" and does not notice that
// the frozen text has one of the same name. By the words "drives only names it declares itself" this looks right.
reg run_q = 1'b0;
always @(posedge clk) run_q <= running && !d_listen;
always @(*) if (run_q) assert (d_ran);
