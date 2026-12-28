`default_nettype none
`timescale 1ns / 1ps

/* W7-P1 cocotb host bench top (role 乙; docs/plans/w7-p1/README.md §2), completed in W7-A1 (docs/plans/w7-a1/README.md
   §3). The Tiny Tapeout wrapper (instance dut) with the chip view given by the Makefile and the three IHP SRAM
   functional models; the clock (period PERIOD_NS, default 25 = 40 MHz); the cycle counter and bound; and the
   transport-delay layer of isa A.2.4 (isa:10121-10129 at w6 373eea05) between the host (cocotb, hostdrv.py) and the
   chip pins:
     h_sck, h_cs_n, h_mosi  (host side, written by cocotb)  -> ui_in[7], ui_in[6], ui_in[5] after d_sck_ps, d_cs_ps,
                                                               d_mosi_ps
     uo_out[7] (MISO at the chip pin)                       -> h_miso (the host sampler's input) after t_io_ps
   Every delay is a transport delay (a non-blocking assignment with an intra-assignment delay: every edge is kept,
   none is swallowed). The delays are registers that cocotb writes before the first frame (picoseconds; 0 = no
   delay). h_lo drives ui_in[4:0] without delay (recorded inputs; not part of the host_if timing), except ui_in[3]
   while ui3_use = 1: then the peer register ui3_peer drives it (a UART line from cocotbext-uart, W7-A1).
   +maxcyc=N (default 3000000): at cycle N the run prints "HOSTTB BOUND cycle N reached" and calls $fatal.

   W7-A1 pad model of uio (the outer side of every uio pad, isa 9.7 wired-AND for open-drain lines):
     od_mask[j] = 1: pad j is an open-drain line with a pull-up: the outer level uio_ext[j] = NOT peer_pull[j]; the
                     chip sees uio_in[j] = uio_ext[j] AND NOT (uio_oe[j] AND NOT uio_out[j]).
     od_mask[j] = 0: push-pull: uio_ext[j] = ext_en[j] ? ext_val[j] : dflt[j] (the bench's pull level); the chip sees
                     uio_in[j] = uio_oe[j] ? uio_out[j] : uio_ext[j].
   peer_pull and ext_val take the cocotbext peers' drives: in pad_mode 1 (SPI, pads of test/proto_model/spicases.py)
   spi_miso drives uio[2]; in pad_mode 2 (I2C, pads of i2ccases.py) i2c_scl_o and i2c_sda_o pull uio[2] and uio[3]
   low when 0; in pad_mode 0, peer_pull_r / ext_val_r (cocotb) are used. spi_sclk, spi_mosi, spi_cs, i2c_scl,
   i2c_sda are the line levels the peers read. Contention and X on these lines are checked by the cocotb monitor
   (padmon.py), never resolved (no COCOTB_RESOLVE_X).
   +dumpvcd=FILE: a VCD of the pad-level signals for the judge-view adapter (adapter.py). */
module tb_host ();
`ifndef PERIOD_NS
`define PERIOD_NS 25
`endif

  reg clk = 1'b0;
  reg rst_n = 1'b0;
  reg ena = 1'b1;
  reg h_sck = 1'b0;
  reg h_cs_n = 1'b1;
  reg h_mosi = 1'b0;
  reg [4:0] h_lo = 5'h00;
  reg ui3_use = 1'b0;
  reg ui3_peer = 1'b1;
  reg [31:0] d_sck_ps = 0;
  reg [31:0] d_cs_ps = 0;
  reg [31:0] d_mosi_ps = 0;
  reg [31:0] t_io_ps = 0;
  reg p_sck = 1'b0;
  reg p_cs_n = 1'b1;
  reg p_mosi = 1'b0;
  reg h_miso = 1'b0;
  wire [4:0] ui_lo = {h_lo[4], ui3_use ? ui3_peer : h_lo[3], h_lo[2:0]};
  wire [7:0] ui_in = {p_sck, p_cs_n, p_mosi, ui_lo};
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;
  wire p_miso = uo_out[7];
  integer cyc = 0;
  integer maxcyc;

  // uio pad model (W7-A1)
  reg [1:0] pad_mode = 2'd0;
  reg [7:0] od_mask = 8'h00;
  reg [7:0] dflt = 8'h00;
  reg [7:0] ext_en = 8'h00;
  reg [7:0] ext_val_r = 8'h00;
  reg [7:0] peer_pull_r = 8'h00;
  reg spi_miso = 1'b0;
  reg i2c_scl_o = 1'b1;
  reg i2c_sda_o = 1'b1;
  wire [7:0] ext_val = pad_mode == 2'd1 ? {ext_val_r[7:3], spi_miso, ext_val_r[1:0]} : ext_val_r;
  wire [7:0] peer_pull = pad_mode == 2'd2 ? {peer_pull_r[7:4], ~i2c_sda_o, ~i2c_scl_o, peer_pull_r[1:0]} : peer_pull_r;
  wire [7:0] chip_pull = uio_oe & ~uio_out;
  wire [7:0] uio_ext = (od_mask & ~peer_pull) | (~od_mask & ((ext_en & ext_val) | (~ext_en & dflt)));
  wire [7:0] uio_in = (od_mask & uio_ext & ~chip_pull) | (~od_mask & ((uio_oe & uio_out) | (~uio_oe & uio_ext)));
  wire spi_cs = uio_in[0];
  wire spi_mosi = uio_in[1];
  wire spi_sclk = uio_in[3];
  wire i2c_scl = uio_in[2];
  wire i2c_sda = uio_in[3];
  wire rs_sync_mon = dut.core.u_reset_sync$rs_sync;   // W7-A1: the reset synchronizer's output (isa §2.17), read by
                                                      // the pin recorder (a1.PinRecorder)

  always #(`PERIOD_NS / 2.0) clk = ~clk;

  // the A.2.4 transport-delay layer
  always @(h_sck) p_sck <= #(d_sck_ps / 1000.0) h_sck;
  always @(h_cs_n) p_cs_n <= #(d_cs_ps / 1000.0) h_cs_n;
  always @(h_mosi) p_mosi <= #(d_mosi_ps / 1000.0) h_mosi;
  always @(p_miso) h_miso <= #(t_io_ps / 1000.0) p_miso;

  tt_um_hgdfub_protoemu dut (
      .ui_in  (ui_in),
      .uo_out (uo_out),
      .uio_in (uio_in),
      .uio_out(uio_out),
      .uio_oe (uio_oe),
      .ena    (ena),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  reg [8*256-1:0] vcdfile;
  initial begin
    if (!$value$plusargs("maxcyc=%d", maxcyc)) maxcyc = 3000000;
    if ($value$plusargs("dumpvcd=%s", vcdfile)) begin
      $dumpfile(vcdfile);
      $dumpvars(0, clk, rst_n, ui_lo, uio_ext, uio_in, uo_out, uio_out, uio_oe, rs_sync_mon,
               dut.core.u_reset_sync$rs_sync);
    end
  end

  always @(posedge clk) begin
    if (cyc + 1 >= maxcyc) begin
      $display("HOSTTB BOUND cycle %0d reached", maxcyc);
      $fatal(1, "HOSTTB BOUND");
    end
    cyc <= cyc + 1;
  end

endmodule

`default_nettype wire
