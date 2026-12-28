// W4-A2 task 3: thin top around the unmodified IHP behavioural model (probe/sram/test/models/), in the shape of
// the Hardcaml-generated instance (sram_store.ml; tt/src/protoemu_spike_core.v L807-825): BIST tied off, A_BM and
// A_DLY from top-level inputs so that the C++ testbench can drive the masked write and the A_DLY controls.
// Deliberately without `timescale, like Hardcaml output (u09 4.4: the model has `timescale 1ns/10ps).
module sram_top (
  input  wire        clk,
  input  wire        men,
  input  wire        wen,
  input  wire        ren,
  input  wire [7:0]  addr,
  input  wire [15:0] din,
  input  wire [15:0] bm,
  input  wire        dly,
  output wire [15:0] dout
);
  RM_IHPSG13_1P_256x16_c2_bm_bist u_sram (
    .A_CLK(clk), .A_MEN(men), .A_WEN(wen), .A_REN(ren), .A_ADDR(addr), .A_DIN(din), .A_DLY(dly),
    .A_DOUT(dout), .A_BM(bm),
    .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
    .A_BIST_ADDR(8'd0), .A_BIST_DIN(16'd0), .A_BIST_BM(16'd0)
  );
endmodule
