// v1:260 load comparison (W7-M1 item 3; test/formal/README.md sections 2.1, 2.5): the product chip Verilog with the
// unmodified IHP behavioural SRAM models (not the M1 stand-in), loaded from reset through SPI by the same scripted host
// (fdrv.v, the file the formal job used to build its after-load start). Four-state Icarus simulation; the VCD is
// compared with the formal job's trace by compare_vcd.py. NCYC (define) = cycles to simulate.
// Since W7-M1c the words of the four SRAM models are dumped too (the gate's state includes the SRAM contents; the
// main $dumpvars does not dump arrays). The word dumps run at #0, after the main $dumpfile/$dumpvars of time 0.
`timescale 1ns/1ps
`default_nettype none
module tb;
  reg clk = 1'b0;
  always #5 clk = ~clk;
  wire on, rst_n;
  wire [7:0] ui_in, uio_in, uo_out, uio_out, uio_oe;
  fdrv drv (.clk(clk), .on(on), .rst_n(rst_n), .ui_in(ui_in), .uio_in(uio_in));
  protoemu_chip chip (.clk(clk), .rst_n(rst_n), .ui_in(ui_in), .uio_in(uio_in), .uo_out(uo_out), .uio_out(uio_out),
                      .uio_oe(uio_oe));
  genvar gi;
  generate
    for (gi = 0; gi < 256; gi = gi + 1) begin : dp
      initial #0 begin
        $dumpvars(0, tb.chip.prog_sram_0.i_SRAM_1P_behavioral_bm_bist.memory[gi]);
        $dumpvars(0, tb.chip.prog_sram_1.i_SRAM_1P_behavioral_bm_bist.memory[gi]);
        $dumpvars(0, tb.chip.prog_sram_2.i_SRAM_1P_behavioral_bm_bist.memory[gi]);
      end
    end
    for (gi = 0; gi < 512; gi = gi + 1) begin : dr
      initial #0 $dumpvars(0, tb.chip.rec_sram.i_SRAM_1P_behavioral_bm_bist.memory[gi]);
    end
  endgenerate
  initial begin
    $dumpfile("load.vcd");
    $dumpvars(0, tb);
    #(`NCYC * 10 + 7);
    $finish;
  end
endmodule
`default_nettype wire
