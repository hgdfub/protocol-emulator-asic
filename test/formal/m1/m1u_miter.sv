// M1 unbounded (W7-M1 item 1; W定4; docs/plans/w7-m1/M1-EFFORT.txt; test/formal/README.md section 9). Copy of
// test/rtl/m1/m1_miter.sv (the bounded M1 miter, not changed) with the same assertion @M1-EQ, adapted for k-induction and
// PDR: the strengthening S1 (M1-EFFORT.txt) and two planted differences.
// The stand-in (m1_standin, generated) and the synthesis view of the macro (m1_macro -> RM_IHPSG13_1P_<256|512>x16_c2_bm_bist
// -> the unmodified IHP behavioural model, read with -DFUNCTIONAL -DSYNTHESIS) on free inputs; both arrays and both DOUT
// registers start arbitrary and independent; DOUT is compared only where the contract defines it (dout_known).
// Defines:
//   M1_COVER              the four covers of the bounded M1 (cover jobs)
//   M1_STRENGTHEN_DIRECT  S1 as hierarchical references to the two arrays' words (s.m1_sram_standin_mem[a],
//                         m.m1_sram.i_SRAM_1P_behavioral_bm_bist.memory[a])
//   M1_STRENGTHEN_MAP     S1 on the words after memory_map: m1u_inv.vh (written by run_formal.py for AW) declares one
//                         16-bit wire per word under its flattened name and asserts the agreement
//   M1_PLANT_DOUT_BIT0    planted difference: bit 0 of the stand-in's DOUT inverted (miter-side wrapper)
//   M1_NO_EQ              @M1-EQ left out: binding checks of S1, where @M1-INV must be the only assertion (run w7m1a:
//                         with the BM = 0 macro @M1-EQ also fails in step 1 and SBY named it first)
//   M1_STRENGTHEN_DIRECT is not supported by yosys 0.69 (run w7m1a: 'Don't know how to detect sign and width for
//                         AST_AUTOWIRE node'); its jobs are in NOT_RUN_JOBS (jobs.py)
`default_nettype none
module m1_miter #(parameter AW = 8) (
    input wire          clock,
    input wire          men,
    input wire          wen,
    input wire          ren,
    input wire [AW-1:0] addr,
    input wire [15:0]   din
);
  wire [15:0] dout_s_raw, dout_m;
  m1_standin s (.clock(clock), .men(men), .wen(wen), .ren(ren), .addr(addr), .din(din), .dout(dout_s_raw));
  m1_macro   m (.clock(clock), .men(men), .wen(wen), .ren(ren), .addr(addr), .din(din), .dout(dout_m));
`ifdef M1_PLANT_DOUT_BIT0
  wire [15:0] dout_s = dout_s_raw ^ 16'h0001;  // PLANT: one bit of DOUT differs
`else
  wire [15:0] dout_s = dout_s_raw;
`endif

  reg [(1<<AW)-1:0] written = {(1<<AW){1'b0}};
  reg               dout_known = 1'b0;
  always @(posedge clock) begin
    if (men && wen) written[addr] <= 1'b1;
    if (men && ren) dout_known <= wen ? 1'b1 : written[addr];
  end

`ifndef M1_NO_EQ
  always @(*) if (dout_known) assert (dout_s == dout_m);  // @M1-EQ
`endif

`ifdef M1_STRENGTHEN_DIRECT
  genvar a;
  generate for (a = 0; a < (1 << AW); a = a + 1) begin : inv_g
    always @(*) if (written[a]) assert (s.m1_sram_standin_mem[a] == m.m1_sram.i_SRAM_1P_behavioral_bm_bist.memory[a]);  // @M1-INV
  end endgenerate
`endif
`ifdef M1_STRENGTHEN_MAP
`include "m1u_inv.vh"
`endif

`ifdef M1_COVER
  // the interesting situations are reachable within the depth
  reg prev_known = 1'b0, prev_rd = 1'b0;
  always @(posedge clock) begin
    prev_known <= dout_known;
    prev_rd <= men && ren && !wen;
  end
  always @(*) begin
    cover (dout_known && prev_rd);                            // @COVER-M1_READ read of a written word
    cover (dout_known && men && wen && ren);                  // @COVER-M1_WT write-through while known
    cover (prev_known && dout_known && men && !ren);          // @COVER-M1_HOLD REN = 0 hold with MEN = 1
    cover (prev_known && dout_known && men && wen && !ren);   // @COVER-M1_WHOLD write without REN, DOUT holds
  end
`endif
endmodule
`default_nettype wire
