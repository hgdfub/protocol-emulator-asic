// Planted defect for M1 (a) (hw/README.md section 7.1, W4-A fix 2026-11-19; case prog_pwr0 of
// test/rtl/m1/run_m1_diff.sh): a hand-written stand-in with the section 3.4 contract (MEN & WEN writes
// mem[addr] <- din; MEN & REN & ~WEN gives dout <- mem[addr] at the edge; MEN & WEN & REN gives dout <- din;
// otherwise dout holds; no reset) except that DOUT powers up to 16'h0000. The macro's DOUT has no reset and
// powers up X (design v1 L153), so the differential bench must report a power-up mismatch for every seed.
`default_nettype none
module m1_standin (
    input  wire        clock,
    input  wire        men,
    input  wire        wen,
    input  wire        ren,
    input  wire [7:0]  addr,
    input  wire [15:0] din,
    output wire [15:0] dout
);
  reg [15:0] mem [0:255];
  reg [15:0] dout_r;
  initial dout_r = 16'h0000;   // the planted defect: a known power-up value
  always @(posedge clock) begin
    if (men && wen) mem[addr] <= din;
    if (men && ren) dout_r <= wen ? din : mem[addr];
  end
  assign dout = dout_r;
endmodule
`default_nettype wire
