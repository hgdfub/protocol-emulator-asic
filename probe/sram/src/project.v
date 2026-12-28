/*
 * protoemu P0-2 SRAM probe: thin Tiny Tapeout wrapper around protoemu_probe_core.
 * Placeholder logic for measuring the SRAM macros, not the product.
 * SPDX-License-Identifier: Apache-2.0
 *
 * Pins: ui_in[7:0] command byte; uio_in[0] STB (byte strobe), uio_in[1] GO,
 * uio_in[3:2] output select (0 rdata[7:0], 1 rdata[15:8], 2 status, 3 fill signature);
 * uo_out[7:0] selected output. All uio are inputs (uio_oe = 0).
 *
 * The instance name "core" is load-bearing: the MACROS keys in src/config.json are
 * core.<macro instance> (checked by tools/geom_check.py G5).
 *
 * PROBE_FILL_W (default 0) sets the P2-C density load (variants/p2c-fill.json passes it
 * through VERILOG_DEFINES; test/Makefile through PROBE_DEFINES).
 */
`default_nettype none

`ifndef PROBE_FILL_W
`define PROBE_FILL_W 0
`endif

module tt_um_hgdfub_protoemu (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
  assign uio_out = 8'h00;
  assign uio_oe  = 8'h00;

  protoemu_probe_core #(.FILL_W(`PROBE_FILL_W)) core (
      .clk   (clk),
      .rst_n (rst_n),
      .ui_in (ui_in),
      .uio_in(uio_in[3:0]),
      .uo_out(uo_out)
  );

  wire _unused = &{ena, uio_in[7:4], 1'b0};
endmodule

`default_nettype wire
