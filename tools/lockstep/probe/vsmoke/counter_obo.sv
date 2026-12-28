// W4-A2 negative control: the decade counter with a deliberate off-by-one (wraps after 10, not 9).
module counter (
  input  logic       clk,
  input  logic       rst_n,
  input  logic       en,
  output logic [3:0] q
);
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) q <= 4'd0;
    else if (en) q <= (q == 4'd10) ? 4'd0 : q + 4'd1;
endmodule
