// Spy views of the two IHP SRAM macros for the generated-chip check (test/rtl/netlist, hw/README.md
// section 8): same module names and ports as the IHP models (test/models, port lists of the model L22-58);
// they record what the generated chip connects to each instance and print one line per instance at
// time SPY_AT: "SPY path=<hierarchical instance path> type=<geometry> <pin>=<value> ... clk_edges=<rising
// edges seen on A_CLK> changes=<value changes of any tie input (BM, DLY, BIST_*) after time 0>". Since W4-G
// step G2 (hw/README.md 16.13) they also print, at every rising edge of A_CLK, the port values of the cycle that
// the edge ends: "SPYE path=<path> t=<time> MEN=<b> WEN=<b> REN=<b> ADDR=<hex> DIN=<hex>". A_DOUT = 0.
`timescale 1ns / 1ps
`ifndef SPY_AT
`define SPY_AT 9200
`endif
module RM_IHPSG13_1P_256x16_c2_bm_bist (
    A_CLK, A_MEN, A_WEN, A_REN, A_ADDR, A_DIN, A_DLY, A_DOUT, A_BM,
    A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN, A_BIST_ADDR, A_BIST_DIN, A_BIST_BM
);
  input A_CLK; input A_MEN; input A_WEN; input A_REN; input [7:0] A_ADDR; input [15:0] A_DIN;
  input A_DLY; output [15:0] A_DOUT; input [15:0] A_BM;
  input A_BIST_CLK; input A_BIST_EN; input A_BIST_MEN; input A_BIST_WEN; input A_BIST_REN;
  input [7:0] A_BIST_ADDR; input [15:0] A_BIST_DIN; input [15:0] A_BIST_BM;
  assign A_DOUT = 16'h0000;
  integer edges = 0, changes = 0;
  always @(posedge A_CLK) begin
    edges = edges + 1;
    $display("SPYE path=%m t=%0t MEN=%b WEN=%b REN=%b ADDR=%h DIN=%h", $time, A_MEN, A_WEN, A_REN, A_ADDR, A_DIN);
  end
  always @(A_BM or A_DLY or A_BIST_CLK or A_BIST_EN or A_BIST_MEN or A_BIST_WEN or A_BIST_REN or A_BIST_ADDR
           or A_BIST_DIN or A_BIST_BM)
    if ($time > 0) changes = changes + 1;
  initial begin
    #(`SPY_AT);
    $display("SPY path=%m type=256x16 BM=%h DLY=%b BIST_CLK=%b BIST_EN=%b BIST_MEN=%b BIST_WEN=%b BIST_REN=%b BIST_ADDR=%h BIST_DIN=%h BIST_BM=%h MEN=%b WEN=%b REN=%b ADDR=%h DIN=%h clk_edges=%0d changes=%0d",
             A_BM, A_DLY, A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN, A_BIST_ADDR, A_BIST_DIN, A_BIST_BM,
             A_MEN, A_WEN, A_REN, A_ADDR, A_DIN, edges, changes);
  end
endmodule

module RM_IHPSG13_1P_512x16_c2_bm_bist (
    A_CLK, A_MEN, A_WEN, A_REN, A_ADDR, A_DIN, A_DLY, A_DOUT, A_BM,
    A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN, A_BIST_ADDR, A_BIST_DIN, A_BIST_BM
);
  input A_CLK; input A_MEN; input A_WEN; input A_REN; input [8:0] A_ADDR; input [15:0] A_DIN;
  input A_DLY; output [15:0] A_DOUT; input [15:0] A_BM;
  input A_BIST_CLK; input A_BIST_EN; input A_BIST_MEN; input A_BIST_WEN; input A_BIST_REN;
  input [8:0] A_BIST_ADDR; input [15:0] A_BIST_DIN; input [15:0] A_BIST_BM;
  assign A_DOUT = 16'h0000;
  integer edges = 0, changes = 0;
  always @(posedge A_CLK) begin
    edges = edges + 1;
    $display("SPYE path=%m t=%0t MEN=%b WEN=%b REN=%b ADDR=%h DIN=%h", $time, A_MEN, A_WEN, A_REN, A_ADDR, A_DIN);
  end
  always @(A_BM or A_DLY or A_BIST_CLK or A_BIST_EN or A_BIST_MEN or A_BIST_WEN or A_BIST_REN or A_BIST_ADDR
           or A_BIST_DIN or A_BIST_BM)
    if ($time > 0) changes = changes + 1;
  initial begin
    #(`SPY_AT);
    $display("SPY path=%m type=512x16 BM=%h DLY=%b BIST_CLK=%b BIST_EN=%b BIST_MEN=%b BIST_WEN=%b BIST_REN=%b BIST_ADDR=%h BIST_DIN=%h BIST_BM=%h MEN=%b WEN=%b REN=%b ADDR=%h DIN=%h clk_edges=%0d changes=%0d",
             A_BM, A_DLY, A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN, A_BIST_ADDR, A_BIST_DIN, A_BIST_BM,
             A_MEN, A_WEN, A_REN, A_ADDR, A_DIN, edges, changes);
  end
endmodule
