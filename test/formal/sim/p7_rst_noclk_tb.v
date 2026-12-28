// P7 (RST) RTL simulation repro (W7-F2, role 壬; DISPATCH step 1): rst_n low from time 0, no clock edge, the chip
// Verilog tt/src/protoemu_chip.v with the IHP SRAM behavioural models. Three ways of holding rst_n low from time 0:
//   RSTMODE 0: rst_n declared with initial value 0 (no event on rst_n at all)
//   RSTMODE 1: rst_n assigned 0 by an initial block at time 0 (an x -> 0 event at time 0)
//   RSTMODE 2: rst_n 1 at time 0, then 0 at 1 ns (a 1 -> 0 event)
// Select the mode with -DRSTMODE0, -DRSTMODE1 or -DRSTMODE2. clk stays 0 throughout. Prints "P7SIM t=<ps> ..." samples and "P7SIM RESULT uio_oe=<bits> ... ZERO|NOT-ZERO" at 5 ns.
`timescale 1ns/1ps
module p7_rst_noclk_tb;
  reg clk = 1'b0;
`ifdef RSTMODE0
  reg rst_n = 1'b0;
`else
  reg rst_n;
`endif
  reg [7:0] ui_in = 8'h40;   // CS_n high, SCK low
  reg [7:0] uio_in = 8'h00;
  wire [7:0] uo_out, uio_out, uio_oe;
  protoemu_chip dut (.uio_in(uio_in), .rst_n(rst_n), .clk(clk), .ui_in(ui_in), .uo_out(uo_out), .uio_out(uio_out),
                     .uio_oe(uio_oe));
  initial begin
`ifdef RSTMODE1
    rst_n = 1'b0;
`endif
`ifdef RSTMODE2
    rst_n = 1'b1;
    #1 rst_n = 1'b0;
`endif
  end
  initial begin
    #0 $display("P7SIM t=%0t rst_n=%b uio_oe=%b uio_out=%b uo_out=%b rs_sync=%b (time 0)", $time, rst_n, uio_oe,
                uio_out, uo_out, dut.\u_reset_sync$rs_sync );
    #0.5 $display("P7SIM t=%0t rst_n=%b uio_oe=%b uio_out=%b uo_out=%b rs_sync=%b", $time, rst_n, uio_oe, uio_out,
                  uo_out, dut.\u_reset_sync$rs_sync );
    #4.5 $display("P7SIM t=%0t rst_n=%b uio_oe=%b uio_out=%b uo_out=%b rs_sync=%b", $time, rst_n, uio_oe, uio_out,
                  uo_out, dut.\u_reset_sync$rs_sync );
    if (uio_oe === 8'h00) $display("P7SIM RESULT uio_oe=%b at %0t with rst_n=%b and no clock edge: ZERO", uio_oe, $time, rst_n);
    else $display("P7SIM RESULT uio_oe=%b at %0t with rst_n=%b and no clock edge: NOT-ZERO", uio_oe, $time, rst_n);
    $finish;
  end
endmodule
