// W4-A2 Verilator smoke (u09 1.1, plan 定11): a decade counter (0..9, then 0) with an asynchronous
// active-low reset. This is the "good" design; counter_obo.sv is the planted off-by-one, counter_syntax.sv
// does not parse. Not product RTL.
module counter (
  input  logic       clk,
  input  logic       rst_n,
  input  logic       en,
  output logic [3:0] q
);
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) q <= 4'd0;
    else if (en) q <= (q == 4'd9) ? 4'd0 : q + 4'd1;
endmodule
