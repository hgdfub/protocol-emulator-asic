// W7-F4 prefix checker (role 壬; t4.md T4-P, t4l6.md). A word stream enters (e words per cycle, word i of the cycle at
// ew[16i+15:16i], in order) and leaves (d = 1: word dw leaves). Claim checked for one symbolic index K (anyconst, so for
// every K): the K-th word to leave was the K-th to enter, and no word leaves that has not entered (the delivered words
// are a prefix of the entered ones: not lost, not duplicated, not reordered). Indices count from the last restart:
// rst (chip in reset: counters 0) or org (an origin: the stream restarts with this cycle's words, tape:403-409).
// Counters are W bits, modular: sound while fewer than 2^W words are in flight, which @<TAG>-OCC asserts (occ <= OMAX).
module w7f4_pfx #(parameter W = 11, parameter OMAX = 525) (input clk, input rst, input org, input [3:0] e,
    input [191:0] ew, input d, input [15:0] dw, output [W-1:0] occ, output [W-1:0] dcount, output ok_gen,
    output ok_word, output ok_occ);
  (* anyconst *) wire [W-1:0] K;
  reg [W-1:0] gen = {W{1'b0}}, del = {W{1'b0}};
  reg [15:0]  shw = 16'd0;
  reg         shv = 1'b0;
  wire [W-1:0] g0 = org ? {W{1'b0}} : gen;
  wire [W-1:0] d0 = org ? {W{1'b0}} : del;
  wire [W-1:0] off = K - g0;
  wire cap = off < {{(W-4){1'b0}}, e};
  wire [191:0] csh = ew >> {off[3:0], 4'd0};
  wire [15:0] sh_now = cap ? csh[15:0] : shw;
  wire        shv_now = cap || (!org && shv);
  wire [W-1:0] g1 = g0 + {{(W-4){1'b0}}, e};
  assign occ = g1 - d0;
  assign dcount = d0;
  assign ok_gen = !d || occ != {W{1'b0}};
  assign ok_word = !(d && d0 == K) || (shv_now && dw == sh_now);
  assign ok_occ = occ <= OMAX;
  always @(posedge clk) begin
    if (rst) begin
      gen <= {W{1'b0}}; del <= {W{1'b0}}; shv <= 1'b0;
    end else begin
      gen <= g1; del <= d0 + {{(W-1){1'b0}}, d}; shw <= sh_now; shv <= shv_now;
    end
  end
endmodule
