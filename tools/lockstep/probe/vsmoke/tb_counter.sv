// W4-A2 Verilator smoke, SystemVerilog testbench for `verilator --binary` (timing on).
// The expected wrap value is EXPECT_WRAP (default 9, the specification of counter.sv); building with
// -DEXPECT_WRAP=8 is the "self-check expects a wrong value" negative control.
// Any mismatch calls $fatal; a pass prints "SELFCHECK PASS checks=N" and calls $finish.
`ifndef EXPECT_WRAP
`define EXPECT_WRAP 9
`endif
module tb;
  logic clk = 1'b0;
  logic rst_n = 1'b0;
  logic en = 1'b0;
  logic [3:0] q;
  int expq = 0;
  int checks = 0;

  counter dut (.clk(clk), .rst_n(rst_n), .en(en), .q(q));

  always #5 clk = ~clk;

  initial begin
    #12;
    if (q !== 4'd0) $fatal(1, "MISMATCH in reset: q=%0d expected 0", q);
    rst_n = 1'b1;
    en = 1'b1;
    for (int i = 0; i < 40; i++) begin
      @(posedge clk);
      #1;
      expq = (expq == `EXPECT_WRAP) ? 0 : expq + 1;
      checks++;
      if (q !== 4'(expq)) $fatal(1, "MISMATCH cycle %0d: q=%0d expected %0d", i, q, expq);
    end
    $display("SELFCHECK PASS checks=%0d", checks);
    $finish;
  end
endmodule
