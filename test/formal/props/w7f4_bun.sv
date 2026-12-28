// W7-F4 bundle observer (role 壬; terms props/rec_terms.md, statements t1.md, t2.md). One instance per copy. At clock
// t it reports on cycle c = t-1: the bundle B(c) as it entered the FF queue at edge c+1 (rec_terms R-4; tape:1084-1088:
// a bundle's words go to consecutive tail positions in bundle order). Inputs are the copy's bound recorder names:
//   q     u_recorder$rec_q          FF-queue fill (words), tape §9.2 q
//   wen   u_recorder$rec_wen        h: the queue head is written to the record SRAM in this cycle (tape:1146-1148)
//   st    u_recorder$rec_state_q    REC_STAT.STATE (tape §8.1)
//   rs    u_reset_sync$rs_sync      rst_sync_n (1 = chip out of reset; R = the first such cycle)
//   ffq   u_recorder$rec_ffq_11 ... _0 (queue position k = ffq[16k+15:16k], head = position 0)
// At t: obs = c and t are both out of reset (a cycle followed by a chip reset has no recorded bundle: the reset ends the
// tape, rec_terms "Tape"); intape = obs and STATE(t)[1] = 0, i.e. c is a tape cycle (an ARM in c gives STATE(t) = 1,
// RECCLOSE or overflow in c gives STATE(t) in {2,3}: e is not a tape cycle, tape:914). The bundle is the queue
// positions base = q(c) - h(c) ... q(t) - 1. Records are parsed from word 0 by the prefix code of tape §5.1 and the
// CONTROL subtypes of §5.7: pin part (rec_terms R-2) kind 0 none, 1 SHORT_PIN, 2 LONG_PIN, 3 RESET origin (its
// LONG_PIN), 4 ARM origin (its 3 LONG_PIN); then the host record; HOST_OP = prefix 101 (tape §5.5).
module w7f4_bun (input clk, input rs, input [3:0] q, input wen, input [1:0] st, input [191:0] ffq,
                 output obs, output intape, output [3:0] nw, output [2:0] kind, output [95:0] pin,
                 output hop, output [47:0] hopw, output [143:0] words, output [1:0] hlen, output cp,
                 output [15:0] cpw0);
  reg [3:0] q_p = 4'd0;
  reg       wen_p = 1'b0, rs_p = 1'b0, seen = 1'b0;
  always @(posedge clk) begin
    q_p <= q; wen_p <= wen; rs_p <= rs; seen <= 1'b1;
  end
  assign obs = seen && rs_p && rs;
  assign intape = obs && !st[1];
  wire [3:0] base = q_p - {3'd0, wen_p};
  assign nw = q - base;
  wire [191:0] sh = ffq >> {base, 4'd0};
  assign words = sh[143:0];
  wire [15:0] w0 = sh[15:0], w1 = sh[31:16], w2 = sh[47:32], w3 = sh[63:48], w4 = sh[79:64], w5 = sh[95:80],
              w6 = sh[111:96], w7 = sh[127:112], w8 = sh[143:128];
  wire ne = nw != 4'd0;
  assign kind = !ne ? 3'd0 : w0[15:10] == 6'b111000 ? 3'd3 : w0[15:10] == 6'b111001 ? 3'd4 :
                !w0[15] ? 3'd1 : w0[15:13] == 3'b100 ? 3'd2 : 3'd0;
  assign pin = kind == 3'd1 ? {80'd0, w0} : kind == 3'd2 ? {64'd0, w1, w0} : kind == 3'd3 ? {64'd0, w4, w3} :
               kind == 3'd4 ? {w8, w7, w6, w5, w4, w3} : 96'd0;
  wire [3:0] hoff = kind == 3'd1 ? 4'd1 : kind == 3'd2 ? 4'd2 : 4'd0;
  wire [143:0] hsh = words >> {hoff, 4'd0};
  assign hop = ne && kind < 3'd3 && nw >= hoff + 4'd3 && hsh[15:13] == 3'b101;
  assign hopw = hop ? hsh[47:0] : 48'd0;
  // host record of any kind at hoff (HOST_OP 3 words, MARK 3: CONTROL 010, PAIR 2: CONTROL 101; tape:511-512), then the
  // scheduled CHECKPOINT (prefix 110, F = 0; tape §5.6) at cpoff = hoff + hlen (bundle order, tape:509-516)
  wire hmark = hsh[15:10] == 6'b111010, hpair = hsh[15:10] == 6'b111101;
  assign hlen = !(ne && kind < 3'd3 && nw > hoff) ? 2'd0 : hop || (hmark && nw >= hoff + 4'd3) ? 2'd3 :
                (hpair && nw >= hoff + 4'd2) ? 2'd2 : 2'd0;
  wire [3:0] cpoff = hoff + {2'd0, hlen};
  wire [143:0] csh = words >> {cpoff, 4'd0};
  assign cp = ne && kind < 3'd3 && nw >= cpoff + 4'd3 && csh[15:12] == 4'b1100;
  assign cpw0 = csh[15:0];
endmodule
