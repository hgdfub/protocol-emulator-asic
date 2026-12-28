// lint.sh fixture: clean under verilator --lint-only -Wall (expected PASS)
module clean (
  input  wire       clk,
  input  wire       rst_n,
  input  wire [3:0] d,
  output reg  [3:0] q
);
  always @(posedge clk or negedge rst_n)
    if (!rst_n) q <= 4'd0;
    else q <= d;
endmodule
