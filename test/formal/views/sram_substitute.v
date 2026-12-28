// Substitution S1 of the whole-chip formal view (test/formal/README.md section 1.1; W7 plan W定3).
// The two IHP SRAM macro modules, with the IHP models' names and ports (test/models/RM_IHPSG13_1P_*_c2_bm_bist.v),
// defined by the M1-proven stand-in: `gen.exe test` writes m1/standin_prog_good.v and m1/standin_rec_good.v (module
// m1_standin, ports clock men wen ren addr din dout; hw/README.md sections 3.4, 7); the runner reads each and renames
// its module to formal_standin_prog / formal_standin_rec. M1 proved the stand-in equal to the macro under the product
// ties only, so every instance asserts those ties (A_DLY = 1, A_BM = 0xFFFF, every A_BIST_* = 0; hw/README.md 3.4).
// M1 is bounded (depth 8): see the caveat in the README.
`default_nettype none
module RM_IHPSG13_1P_256x16_c2_bm_bist (
    input  wire        A_CLK, A_MEN, A_WEN, A_REN,
    input  wire [7:0]  A_ADDR,
    input  wire [15:0] A_DIN,
    input  wire        A_DLY,
    output wire [15:0] A_DOUT,
    input  wire [15:0] A_BM,
    input  wire        A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
    input  wire [7:0]  A_BIST_ADDR,
    input  wire [15:0] A_BIST_DIN,
    input  wire [15:0] A_BIST_BM
);
  formal_standin_prog s (.clock(A_CLK), .men(A_MEN), .wen(A_WEN), .ren(A_REN), .addr(A_ADDR), .din(A_DIN), .dout(A_DOUT));
`ifdef FORMAL
`ifndef CAP_PROBE  // a capacity probe carries no assertion (isa:11602; README section 10); the ties are those of the product
  always @(*) assert (A_DLY && A_BM == 16'hFFFF && !A_BIST_CLK && !A_BIST_EN && !A_BIST_MEN && !A_BIST_WEN && !A_BIST_REN
                      && A_BIST_ADDR == 8'd0 && A_BIST_DIN == 16'd0 && A_BIST_BM == 16'd0);  // @TIES
`endif
`endif
endmodule

module RM_IHPSG13_1P_512x16_c2_bm_bist (
    input  wire        A_CLK, A_MEN, A_WEN, A_REN,
    input  wire [8:0]  A_ADDR,
    input  wire [15:0] A_DIN,
    input  wire        A_DLY,
    output wire [15:0] A_DOUT,
    input  wire [15:0] A_BM,
    input  wire        A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
    input  wire [8:0]  A_BIST_ADDR,
    input  wire [15:0] A_BIST_DIN,
    input  wire [15:0] A_BIST_BM
);
  formal_standin_rec s (.clock(A_CLK), .men(A_MEN), .wen(A_WEN), .ren(A_REN), .addr(A_ADDR), .din(A_DIN), .dout(A_DOUT));
`ifdef FORMAL
`ifndef CAP_PROBE  // a capacity probe carries no assertion (isa:11602; README section 10); the ties are those of the product
  always @(*) assert (A_DLY && A_BM == 16'hFFFF && !A_BIST_CLK && !A_BIST_EN && !A_BIST_MEN && !A_BIST_WEN && !A_BIST_REN
                      && A_BIST_ADDR == 9'd0 && A_BIST_DIN == 16'd0 && A_BIST_BM == 16'd0);  // @TIES
`endif
`endif
endmodule
`default_nettype wire
