`default_nettype none
`timescale 1ns / 1ps

/* W7-A3 merged bench top (role 乙; docs/plans/w7-a3/README.md §2, W定11): the W6-C5 record bench top (the old
   test/rec/tb_rec.v, docs/plans/w6-c5/README.md §2-§3) and the W7-P1/A1 cocotb host bench top (test/host/tb_host.v,
   unchanged and still used by test/host) in one module, named tb_host because the G-C judge-view adapter
   (test/host/adapter.py) reads the wires of scope tb_host. The Tiny Tapeout wrapper (instance dut, chip instance
   dut.core) with the chip view given by the Makefile and the three IHP SRAM functional models.

   Two drives of the input pads, chosen by drv_direct (cocotb writes it before the first cycle that matters):
     drv_direct = 1  the W6-C5 host-frame driver (rec_driver.py): ui_in = d_ui, uio_in = d_uio, registers the driver
                     writes at falling clock edges, as the old tb_rec.v's ui_in/uio_in registers (the v1 tests' pins)
     drv_direct = 0  the cocotb host of test/host (hostdrv.py, the G-C module test/rec/gc_rec.py): exactly
                     test/host/tb_host.v - the isa A.2.4 transport-delay layer between the host's h_sck, h_cs_n,
                     h_mosi and ui_in[7:5], uo_out[7] -> h_miso after t_io_ps; ui_in[4:0] = h_lo (ui_in[3] from
                     ui3_peer while ui3_use = 1); the uio pad model (od_mask, dflt, ext_en, ext_val, peer_pull,
                     pad_mode 1 SPI / 2 I2C peers) - see test/host/tb_host.v for the model's text
   Logs (both drives; the old tb_rec.v's formats, unchanged): cycle n is the time between rising edge n-1 and rising
   edge n (cycle 0 from time 0); at rising edge n the pin log (+pins=FILE, default pins.txt: change-only lines
   'n ui uio uo uioo uioe rstn', last line 'end N') and the probe log (+probe=FILE, default probe.txt; bench-internal,
   never a tape source) write the values of cycle n (read before that edge's non-blocking updates), then cyc becomes
   n+1. The pads logged are the chip's pads (ui_in, uio_in as the chip sees them), so with the A.2.4 layer the log
   shows each host edge in the cycle whose rising edge samples it. cocotb sets fin = 1 to end the logs.
   +dumpvcd=FILE: the VCD of the pad-level signals for the adapter (as test/host/tb_host.v).
   +maxcyc=N (default 400000): at cycle N the run prints "RECTB BOUND cycle N reached" and "HOSTTB BOUND cycle N
   reached" and calls $fatal (a failed run). */
module tb_host ();
`ifndef PERIOD_NS
`define PERIOD_NS 20
`endif

  reg clk = 1'b0;
  reg rst_n = 1'b0;
  reg ena = 1'b1;
  // the drive of the input pads
  reg drv_direct = 1'b0;
  reg [7:0] d_ui = 8'h40;
  reg [7:0] d_uio = 8'h00;
  // the A.2.4 host side (test/host/tb_host.v)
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
  wire [7:0] ui_in = drv_direct ? d_ui : {p_sck, p_cs_n, p_mosi, ui_lo};
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;
  wire p_miso = uo_out[7];
  reg fin = 1'b0;
  integer cyc = 0;

  // uio pad model (test/host/tb_host.v, W7-A1)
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
  wire [7:0] uio_pad = (od_mask & uio_ext & ~chip_pull) | (~od_mask & ((uio_oe & uio_out) | (~uio_oe & uio_ext)));
  wire [7:0] uio_in = drv_direct ? d_uio : uio_pad;
  wire spi_cs = uio_in[0];
  wire spi_mosi = uio_in[1];
  wire spi_sclk = uio_in[3];
  wire i2c_scl = uio_in[2];
  wire i2c_sda = uio_in[3];
  wire rs_sync_mon = dut.core.u_reset_sync$rs_sync;

  always #(`PERIOD_NS / 2.0) clk = ~clk;

  // the A.2.4 transport-delay layer (test/host/tb_host.v)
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

  // probes (protoemu_chip.v names, hw/README.md §22); never a tape source
  wire        p_rs = dut.core.u_reset_sync$rs_sync;
  wire [12:0] p_m = dut.core.chip_m;
  wire [12:0] p_v = dut.core.chip_sync2;
  wire [31:0] p_cnt = dut.core.u_boundary$chip_cycle;
  wire [7:0]  p_pc0 = dut.core.u_boundary$core0_pc;
  wire [7:0]  p_pc1 = dut.core.u_boundary$core1_pc;
  wire [7:0]  p_pc2 = dut.core.u_boundary$core2_pc;
  wire [4:0]  p_o0 = dut.core.u_boundary$chip_osel_uo_0;
  wire [4:0]  p_o1 = dut.core.u_boundary$chip_osel_uo_1;
  wire [4:0]  p_o2 = dut.core.u_boundary$chip_osel_uo_2;
  wire [4:0]  p_o3 = dut.core.u_boundary$chip_osel_uo_3;
  wire [4:0]  p_o4 = dut.core.u_boundary$chip_osel_uo_4;
  wire [4:0]  p_o5 = dut.core.u_boundary$chip_osel_uo_5;
  wire [4:0]  p_o6 = dut.core.u_boundary$chip_osel_uo_6;
  wire [1:0]  p_st = dut.core.u_recorder$rec_state_q;
  wire [3:0]  p_q = dut.core.u_recorder$rec_q;
  wire [9:0]  p_fc = dut.core.u_recorder$rec_count;
  wire        p_nwv = dut.core.u_recorder$rec_nwv;
  wire [9:0]  p_wc = dut.core.u_recorder$rec_wcnt_q;
  wire [15:0] p_tw = dut.core.u_trace$trc_word;
  wire [4:0]  p_tl = dut.core.u_trace$trc_left;
  wire [11:0] p_cfg0 = dut.core.u_host_if$hif_rec_cfg0;

  integer fp, fq, maxcyc;
  reg [8*480-1:0] pins_name, probe_name;   // up to 480 characters
  reg [8*480-1:0] vcdfile;
  reg logging = 1'b1;
  reg [40:0] pin_prev;
  reg [12:0] m_prev, v_prev;
  reg [23:0] pc_prev;
  reg [34:0] o_prev;
  reg [15:0] tw_prev;
  reg [4:0] tl_prev;
  reg [1:0] st_prev;
  reg [3:0] q_prev;
  reg [9:0] fc_prev, wc_prev;
  reg nwv_prev, rs_prev;
  reg [11:0] cfg0_prev;
  wire [40:0] pin_now = {ui_in, uio_in, uo_out, uio_out, uio_oe, rst_n};
  wire [34:0] o_now = {p_o6, p_o5, p_o4, p_o3, p_o2, p_o1, p_o0};
  wire [23:0] pc_now = {p_pc2, p_pc1, p_pc0};

  initial begin
    if (!$value$plusargs("pins=%s", pins_name)) pins_name = "pins.txt";
    if (!$value$plusargs("probe=%s", probe_name)) probe_name = "probe.txt";
    if (!$value$plusargs("maxcyc=%d", maxcyc)) maxcyc = 400000;
    fp = $fopen(pins_name, "w");
    fq = $fopen(probe_name, "w");
    if (fp == 0 || fq == 0) $fatal(1, "RECTB cannot open the log files");
    $fwrite(fp, "# W6-C5 pin log: n ui uio uo uioo uioe rstn (hex), change-only; period %0d ns\n", `PERIOD_NS);
    $fwrite(fq, "# W6-C5 probe log: n name=value (hex) change-only; K n chip_cycle every 1024 cycles\n");
    if ($value$plusargs("dumpvcd=%s", vcdfile)) begin
      $dumpfile(vcdfile);
      $dumpvars(0, clk, rst_n, ui_lo, uio_ext, uio_in, uo_out, uio_out, uio_oe, rs_sync_mon,
               dut.core.u_reset_sync$rs_sync);
    end
  end

  always @(posedge clk) begin
    if (logging) begin
      if (cyc == 0 || pin_now !== pin_prev)
        $fwrite(fp, "%0d %h %h %h %h %h %h\n", cyc, ui_in, uio_in, uo_out, uio_out, uio_oe, rst_n);
      pin_prev <= pin_now;
      if (cyc == 0 || p_rs !== rs_prev) $fwrite(fq, "%0d rs=%h\n", cyc, p_rs);
      if (cyc == 0 || p_m !== m_prev) $fwrite(fq, "%0d m=%h\n", cyc, p_m);
      if (cyc == 0 || p_v !== v_prev) $fwrite(fq, "%0d v=%h\n", cyc, p_v);
      if (cyc == 0 || pc_now !== pc_prev) $fwrite(fq, "%0d p0=%h p1=%h p2=%h\n", cyc, p_pc0, p_pc1, p_pc2);
      if (cyc == 0 || o_now !== o_prev)
        $fwrite(fq, "%0d o0=%h o1=%h o2=%h o3=%h o4=%h o5=%h o6=%h\n", cyc, p_o0, p_o1, p_o2, p_o3, p_o4, p_o5, p_o6);
      if (cyc == 0 || p_st !== st_prev) $fwrite(fq, "%0d st=%h\n", cyc, p_st);
      if (cyc == 0 || p_q !== q_prev) $fwrite(fq, "%0d q=%h\n", cyc, p_q);
      if (cyc == 0 || p_fc !== fc_prev) $fwrite(fq, "%0d fc=%h\n", cyc, p_fc);
      if (cyc == 0 || p_nwv !== nwv_prev) $fwrite(fq, "%0d nwv=%h\n", cyc, p_nwv);
      if (cyc == 0 || p_wc !== wc_prev) $fwrite(fq, "%0d wc=%h\n", cyc, p_wc);
      if (cyc == 0 || p_tw !== tw_prev) $fwrite(fq, "%0d tw=%h\n", cyc, p_tw);
      if (cyc == 0 || p_tl !== tl_prev) $fwrite(fq, "%0d tl=%h\n", cyc, p_tl);
      if (cyc == 0 || p_cfg0 !== cfg0_prev) $fwrite(fq, "%0d cfg0=%h\n", cyc, p_cfg0);
      if (cyc % 1024 == 0) $fwrite(fq, "K %0d %h\n", cyc, p_cnt);
      rs_prev <= p_rs; m_prev <= p_m; v_prev <= p_v; pc_prev <= pc_now; o_prev <= o_now; st_prev <= p_st;
      q_prev <= p_q; fc_prev <= p_fc; nwv_prev <= p_nwv; wc_prev <= p_wc; tw_prev <= p_tw; tl_prev <= p_tl;
      cfg0_prev <= p_cfg0;
      if (fin) begin
        $fwrite(fp, "end %0d\n", cyc + 1);
        $fwrite(fq, "K %0d %h\nend %0d\n", cyc, p_cnt, cyc + 1);
        $fclose(fp);
        $fclose(fq);
        logging <= 1'b0;
      end
    end
    if (cyc + 1 >= maxcyc) begin
      $display("RECTB BOUND cycle %0d reached", maxcyc);
      $display("HOSTTB BOUND cycle %0d reached", maxcyc);
      if (logging) begin
        $fwrite(fp, "# RECTB BOUND cycle %0d reached\n", maxcyc);
        $fclose(fp);
        $fclose(fq);
      end
      $fatal(1, "RECTB BOUND");
    end
    cyc <= cyc + 1;
  end

endmodule

`default_nettype wire
