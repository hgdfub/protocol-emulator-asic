`default_nettype none
`timescale 1ns / 1ps

/* W7-D part 1 (role 乙): bench top of the two-host differential test. It instantiates the W7-A1 bench top
   test/host/tb_host.v unchanged (instance tb: the Tiny Tapeout wrapper with the chip view, the clock, the cycle
   counter, the isa A.2.4 transport-delay layer and the uio pad model) and adds a probe that writes, to the file
   given by +probe=FILE, one line per event, all at the chip's pins (after the delay layer) or on the RTL's OP bus:
     F <cyc>                    CS_n pad falls
     R <cyc>                    CS_n pad rises
     B <cyc> <mosi> <miso>      a rising SCK pad edge while CS_n is low: the MOSI pad and the MISO pad (uo_out[7]) at
                                that instant (MISO bit r is valid there: launched >= 2 T after edge r-1 and held >= 2 T
                                after edge r, isa A.2.2; MOSI is set 4 T before the edge)
     O <cyc> <type> <addr> <data>  the OP bus at a rising clock edge where valid != 0 (the values of the cycle that
                                the edge ends; type decimal, addr and data hex; X shows as x)
     S <cyc> <rst_n>            rst_n changes
     M <cyc> <miso>             (W7-D part 5, review F4) the MISO pad: at every CS_n rise (after its R line), at every
                                rst_n change, and at every change while CS_n is high
     K <cyc>                    (W7-D part 5) a rising SCK pad edge while CS_n is high (A.2.1: the O7 entry)
   <cyc> is tb.cyc, the bench's cycle counter, read in the same time step (before its update at a clock edge).
   The OP bus has no named net in the generated chip (tt/src/protoemu_chip.v at 4d5de8f5: the bus is anonymous wires
   _NNNN). The probe therefore rebuilds it from host_if's named output registers by the combination of hw/README.md
   23.4 / hw/rtl/host_if.ml (W6-T1): valid = hif_pop_now | hif_op_valid; type = {hif_pop_now | hif_op_type[2],
   hif_op_type[1:0]}; addr = {(hif_pop_now ? hif_pop_core : 0) | hif_op_addr[9:8], hif_op_addr[7:0]}; data =
   hif_op_data (the non-pop registers are 0 while hif_pop_now is 1). Limit: a defect inside that 3-gate combination is
   not seen by the probe itself (only by its effects on the FIFOs, registers and MISO). The first smoke run (raw/
   smoke-20261215061606.txt) tapped hif_op_* alone and saw no pop OP at all: that is why. A chip view without these
   registers does not elaborate (no silent empty trace). */
module tb_diff ();
  tb_host tb ();

  integer fd = 0;
  reg [8*512-1:0] pfile;
  initial begin
    if ($value$plusargs("probe=%s", pfile)) fd = $fopen(pfile, "w");
  end

  always @(negedge tb.p_cs_n) if (fd) $fdisplay(fd, "F %0d", tb.cyc);
  always @(posedge tb.p_cs_n) if (fd) begin
    $fdisplay(fd, "R %0d", tb.cyc);
    $fdisplay(fd, "M %0d %b", tb.cyc, tb.p_miso);
    $fflush(fd);
  end
  always @(posedge tb.p_sck) if (fd && tb.p_cs_n !== 1'b1) $fdisplay(fd, "B %0d %b %b", tb.cyc, tb.p_mosi, tb.p_miso);
  always @(posedge tb.p_sck) if (fd && tb.p_cs_n === 1'b1) $fdisplay(fd, "K %0d", tb.cyc);
  always @(tb.p_miso) if (fd && tb.p_cs_n === 1'b1) $fdisplay(fd, "M %0d %b", tb.cyc, tb.p_miso);
  wire       pn = tb.dut.core.u_host_if$hif_pop_now;
  wire       op_v = pn | tb.dut.core.u_host_if$hif_op_valid;
  wire [2:0] op_t = {pn | tb.dut.core.u_host_if$hif_op_type[2], tb.dut.core.u_host_if$hif_op_type[1:0]};
  wire [9:0] op_a = {(pn ? tb.dut.core.u_host_if$hif_pop_core : 2'b00) | tb.dut.core.u_host_if$hif_op_addr[9:8],
                     tb.dut.core.u_host_if$hif_op_addr[7:0]};
  wire [15:0] op_d = tb.dut.core.u_host_if$hif_op_data;
  always @(posedge tb.clk)
    if (fd && op_v !== 1'b0) $fdisplay(fd, "O %0d %0d %h %h", tb.cyc, op_t, op_a, op_d);
  always @(tb.rst_n) if (fd) begin
    $fdisplay(fd, "S %0d %b", tb.cyc, tb.rst_n);
    $fdisplay(fd, "M %0d %b", tb.cyc, tb.p_miso);
  end

endmodule

`default_nettype wire
