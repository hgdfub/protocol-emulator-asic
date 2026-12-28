// W4-A2 negative control: does not parse (missing semicolon). A build that fails is INVALID, never a pass
// and never a kill (docs/lessons.md L55-57).
module counter (
  input  logic       clk,
  input  logic       rst_n,
  input  logic       en,
  output logic [3:0] q
);
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) q <= 4'd0
    else if (en) q <= (q == 4'd9) ? 4'd0 : q + 4'd1;
endmodule
