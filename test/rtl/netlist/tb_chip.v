// Generated-chip test bench (test/rtl/netlist, hw/README.md section 8): the TT wrapper tt/src/tt_um_hgdfub_protoemu.v
// with the generated core, run either with the macro spies (spy_macros.v) or with the IHP models
// (test/models, -DFUNCTIONAL). rst_n is low until the 4th falling edge, again for two cycles from
// cycle 80; ui_in and uio_in are random every cycle; ena = 1; 450 cycles (since W4-G step G2, so that the scrub after
// the second release completes, hw/README.md 16.13). Skeleton contract (W4-A): uo_out,
// uio_out and uio_oe are 0 (four-state !==, so X fails) before the first clock edge and after every
// edge. Since W4-H (hw/README.md 17.12) uo_out[7] is MISO, which answers host frames and O7: uo_out[6:0], uio_out and
// uio_oe stay 0 at every check; uo_out[7] is 0 before the first edge, while rst_n = 0 and at every check whose last 4
// applied ui_in had CS_n = 1 and SCK = 0 (the P7 MISO clause), and 0 or 1 (never X or Z) at every other check; in the
// last 50 cycles CS_n = 1 and SCK = 0 are held (MOSI and the other pins random).
// Prints "CHIPTB checks=N bad=M" and "CHIPTB PASS" (bad = 0, checks > 0) or "CHIPTB FAIL".
`timescale 1ns / 1ps
`default_nettype none
module tb_chip;
  reg clk = 1'b0, rst_n = 1'b0, ena = 1'b1;
  reg [7:0] ui_in = 8'h40, uio_in = 8'h00;
  wire [7:0] uo_out, uio_out, uio_oe;

  tt_um_hgdfub_protoemu dut (
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(ena), .clk(clk), .rst_n(rst_n));

  always #10 clk = ~clk;

  integer bad = 0, checks = 0, p7_checks = 0, seed = 1, k, edges = 0;
  // ui_in[7:6] of the last 4 applied values (h0 newest)
  reg [1:0] h0 = 2'b01, h1 = 2'b01, h2 = 2'b01, h3 = 2'b01;
  wire p7 = (h0 == 2'b01) && (h1 == 2'b01) && (h2 == 2'b01) && (h3 == 2'b01);
  always @(posedge clk) edges = edges + 1;
  task check(input [8*24-1:0] where);
    begin
      checks = checks + 1;
      if (uo_out[6:0] !== 7'h00 || uio_out !== 8'h00 || uio_oe !== 8'h00
          || ((edges == 0 || rst_n == 1'b0 || p7) && uo_out[7] !== 1'b0)
          || (uo_out[7] !== 1'b0 && uo_out[7] !== 1'b1)) begin
        bad = bad + 1;
        if (bad <= 10)
          $display("CHIPTB BAD t=%0t %0s rst_n=%b p7=%b uo_out=%b uio_out=%b uio_oe=%b", $time, where, rst_n, p7, uo_out, uio_out, uio_oe);
      end
      if (p7) p7_checks = p7_checks + 1;
    end
  endtask

  initial begin
    #1 check("before the first edge");
    for (k = 0; k < 450; k = k + 1) begin
      @(negedge clk);
      if (k == 3) rst_n = 1'b1;
      if (k == 80) rst_n = 1'b0;
      if (k == 82) rst_n = 1'b1;
      ui_in = $random(seed);
      uio_in = $random(seed);
      if (k >= 400) ui_in[7:6] = 2'b01;
      h3 = h2; h2 = h1; h1 = h0; h0 = ui_in[7:6];
      #1 check("after the falling edge");
      @(posedge clk);
      #1 check("after the rising edge");
    end
    #300;
    $display("CHIPTB checks=%0d bad=%0d p7_checks=%0d", checks, bad, p7_checks);
    if (bad == 0 && checks > 0 && p7_checks > 0) $display("CHIPTB PASS"); else $display("CHIPTB FAIL");
    $finish;
  end
endmodule
`default_nettype wire
