// M1 gate, means (b) (design v1 3.10, 6.4): bounded equivalence miter (SymbiYosys BMC) between the
// SRAM stand-in (m1_standin) and the synthesis view (m1_macro -> RM_IHPSG13_1P_<256|512>x16_c2_bm_bist
// -> the unmodified IHP behavioural model, read with -DFUNCTIONAL -DSYNTHESIS). Product copy of
// probe/hardcaml-spike/m1/m1_miter.sv with the address width as a parameter AW (8 or 9; the job script
// sets it with chparam). Inputs are free every step. Power-up: both arrays and both DOUT registers start
// arbitrary and independent; the miter therefore compares only where the contract defines DOUT:
// written[a] records words written in this trace, dout_known whether DOUT holds a defined value (read
// of a written word, or write-through). This is the one-way ("X may be anything") reading; the
// four-state differential simulation (tb_m1_diff.v) checks the other direction (stand-in X exactly
// where the model is X). A_DLY is not modelled under -DSYNTHESIS; its negative control is in (a).
`default_nettype none
module m1_miter #(parameter AW = 8) (
    input wire          clock,
    input wire          men,
    input wire          wen,
    input wire          ren,
    input wire [AW-1:0] addr,
    input wire [15:0]   din
);
  wire [15:0] dout_s, dout_m;
  m1_standin s (.clock(clock), .men(men), .wen(wen), .ren(ren), .addr(addr), .din(din), .dout(dout_s));
  m1_macro   m (.clock(clock), .men(men), .wen(wen), .ren(ren), .addr(addr), .din(din), .dout(dout_m));

  reg [(1<<AW)-1:0] written = {(1<<AW){1'b0}};
  reg               dout_known = 1'b0;
  always @(posedge clock) begin
    if (men && wen) written[addr] <= 1'b1;
    if (men && ren) dout_known <= wen ? 1'b1 : written[addr];
  end

  always @(*) if (dout_known) assert (dout_s == dout_m);  // @M1-EQ

`ifdef M1_COVER
  // the interesting situations are reachable within the depth
  reg prev_known = 1'b0, prev_rd = 1'b0;
  always @(posedge clock) begin
    prev_known <= dout_known;
    prev_rd <= men && ren && !wen;
  end
  always @(*) begin
    cover (dout_known && prev_rd);                            // read of a written word
    cover (dout_known && men && wen && ren);                  // write-through while known
    cover (prev_known && dout_known && men && !ren);          // REN = 0 hold with MEN = 1
    cover (prev_known && dout_known && men && wen && !ren);   // write without REN, DOUT holds
  end
`endif
endmodule
`default_nettype wire
