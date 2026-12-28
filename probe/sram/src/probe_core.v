/*
 * protoemu P0-2 SRAM probe core: 3x RM_IHPSG13_1P_256x16_c2_bm_bist + 1x
 * RM_IHPSG13_1P_512x16_c2_bm_bist, driven from the TT pins. Placeholder logic for measuring
 * the macros (placement, PDN, timing, hold repair, gate-level simulation), not the product.
 * SPDX-License-Identifier: Apache-2.0
 *
 * Starting point: plan docs/plans/2026-09-28-p0-sram-probe-plan.md section 6 (draft, never
 * compiled). Changes against the draft: the self-test compare accumulates through an
 * X-propagating expression (the draft's `if (v2 && q != pat) fail <= 1` silently skips an X
 * read, so a write that never lands, e.g. A_BM = 0, passed the self-test); self-test with
 * wt = 1 is verify-only (no write phase), so a test can corrupt one word and see the fail bit
 * (the mutation check showed nothing exercised the compare otherwise); address registers of
 * the 256x16 macros are 8 bits; unused command bits are marked for lint.
 *
 * Interface: see test/test_probe.py. Macro pins follow v1 3.10: A_BM = 16'hFFFF,
 * A_BIST_EN = 0 and all other BIST pins 0, A_DLY = 1; every macro input is driven straight
 * from a flip-flop (worst-case hold) except A_ADDR, which in pointer-chase mode comes from the
 * same macro's A_DOUT through an XOR and a mux (stand-in for v1 path B, fetch -> next PC ->
 * SRAM ADDR). Instance names are explicit (no generate arrays): src/config.json MACROS keys
 * are core.prog_sram_0/1/2 and core.rec_sram.
 */
`default_nettype none

module protoemu_probe_core #(
    parameter integer FILL_W = 0             // P2-C density load: number of 32-bit LFSR words
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [7:0] ui_in,                 // command byte
    input  wire [3:0] uio_in,                // [0] STB, [1] GO, [3:2] output select
    output reg  [7:0] uo_out
);
`ifdef PROBE_MUT_BM0                         // negative control: v1 says BM = 0 drops writes
  localparam [15:0] BM = 16'h0000;
`else
  localparam [15:0] BM = 16'hFFFF;
`endif

  // ---------------------------------------------------------------- reset (v1 3.9)
  // asynchronous assert, synchronous release; rn resets every other flip-flop
  reg [1:0] rs;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) rs <= 2'b00;
    else        rs <= {rs[0], 1'b1};
  wire rn = rs[1];

  // ---------------------------------------------------------------- input synchronisers
  reg [11:0] s1, s2;
  reg        stb_q, go_q;
  always @(posedge clk or negedge rn)
    if (!rn) begin
      s1 <= 12'd0; s2 <= 12'd0; stb_q <= 1'b0; go_q <= 1'b0;
    end else begin
      s1 <= {uio_in, ui_in}; s2 <= s1; stb_q <= s2[8]; go_q <= s2[9];
    end
  wire stb_rise = s2[8] & ~stb_q;
  wire go_rise  = s2[9] & ~go_q;

  // command register, 5 bytes shifted in MSB first: op, addr_hi, addr_lo, data_hi, data_lo
  reg [39:0] cmd;
  always @(posedge clk or negedge rn)
    if (!rn)           cmd <= 40'd0;
    else if (stb_rise) cmd <= {cmd[31:0], s2[7:0]};
  wire [1:0]  c_kind = cmd[39:38];           // 0 write, 1 read, 2 self-test, 3 pointer chase
  wire        c_wt   = cmd[37];              // write with REN = 1 (write-through)
  wire [2:0]  c_key  = cmd[36:34];           // chase key
  wire [1:0]  c_sel  = cmd[33:32];           // 0..2 program macros, 3 record macro
  wire [8:0]  c_addr = {cmd[24], cmd[23:16]};
  wire [15:0] c_data = cmd[15:0];
  wire        _unused_cmd = &{1'b0, cmd[31:25]};

  // ---------------------------------------------------------------- macros
  reg  [3:0]  men, wen, ren, chase;
  reg  [7:0]  ad0, ad1, ad2;
  reg  [8:0]  ad3, key;
  reg  [15:0] wd0, wd1, wd2, wd3;
  wire [15:0] q0, q1, q2, q3;
  wire [7:0]  a0 = chase[0] ? (q0[7:0] ^ key[7:0]) : ad0;   // path-B stand-in
  wire [7:0]  a1 = chase[1] ? (q1[7:0] ^ key[7:0]) : ad1;
  wire [7:0]  a2 = chase[2] ? (q2[7:0] ^ key[7:0]) : ad2;
  wire [8:0]  a3 = chase[3] ? (q3[8:0] ^ key)      : ad3;

  RM_IHPSG13_1P_256x16_c2_bm_bist prog_sram_0 (
      .A_CLK(clk), .A_MEN(men[0]), .A_WEN(wen[0]), .A_REN(ren[0]), .A_ADDR(a0), .A_DIN(wd0),
      .A_DLY(1'b1), .A_DOUT(q0), .A_BM(BM),
      .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0),
      .A_BIST_REN(1'b0), .A_BIST_ADDR(8'd0), .A_BIST_DIN(16'd0), .A_BIST_BM(16'd0));
  RM_IHPSG13_1P_256x16_c2_bm_bist prog_sram_1 (
      .A_CLK(clk), .A_MEN(men[1]), .A_WEN(wen[1]), .A_REN(ren[1]), .A_ADDR(a1), .A_DIN(wd1),
      .A_DLY(1'b1), .A_DOUT(q1), .A_BM(BM),
      .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0),
      .A_BIST_REN(1'b0), .A_BIST_ADDR(8'd0), .A_BIST_DIN(16'd0), .A_BIST_BM(16'd0));
  RM_IHPSG13_1P_256x16_c2_bm_bist prog_sram_2 (
      .A_CLK(clk), .A_MEN(men[2]), .A_WEN(wen[2]), .A_REN(ren[2]), .A_ADDR(a2), .A_DIN(wd2),
      .A_DLY(1'b1), .A_DOUT(q2), .A_BM(BM),
      .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0),
      .A_BIST_REN(1'b0), .A_BIST_ADDR(8'd0), .A_BIST_DIN(16'd0), .A_BIST_BM(16'd0));
  RM_IHPSG13_1P_512x16_c2_bm_bist rec_sram (
      .A_CLK(clk), .A_MEN(men[3]), .A_WEN(wen[3]), .A_REN(ren[3]), .A_ADDR(a3), .A_DIN(wd3),
      .A_DLY(1'b1), .A_DOUT(q3), .A_BM(BM),
      .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0),
      .A_BIST_REN(1'b0), .A_BIST_ADDR(9'd0), .A_BIST_DIN(16'd0), .A_BIST_BM(16'd0));

  // self-test data pattern: depends on macro index, address and seed
  function [15:0] pat(input [1:0] idx, input [8:0] ad, input [15:0] sd);
    pat = {ad[7:0] ^ sd[15:8] ^ {5'd0, ad[8], idx}, ~ad[7:0] ^ sd[7:0]};
  endfunction

  // ---------------------------------------------------------------- control
  localparam [3:0] S_SCRUB = 4'd0, S_IDLE = 4'd1, S_W1 = 4'd2, S_W2 = 4'd3, S_STW = 4'd4,
                   S_STR = 4'd5, S_DRAIN = 4'd6, S_CH0 = 4'd7, S_CH = 4'd8;
  reg [3:0]  st, fail, v1, v2;
  reg [8:0]  a, a1d, a2d;
  reg [15:0] seed, cnt, rdata;
  reg [1:0]  sel;
  reg        scrub_done, st_done, ch_done;

  // Self-test compare, two edges after the read was issued. Deliberately X-propagating:
  // a read of X (e.g. a write that never landed) makes fail X instead of being skipped.
  wire [3:0] miss = {v2[3] & (q3 != pat(2'd3, a2d, seed)),
                     v2[2] & (q2 != pat(2'd2, a2d, seed)),
                     v2[1] & (q1 != pat(2'd1, a2d, seed)),
                     v2[0] & (q0 != pat(2'd0, a2d, seed))};

  always @(posedge clk or negedge rn) begin
    if (!rn) begin
      st <= S_SCRUB; a <= 9'd0; men <= 4'd0; wen <= 4'd0; ren <= 4'd0; chase <= 4'd0;
      ad0 <= 8'd0; ad1 <= 8'd0; ad2 <= 8'd0; ad3 <= 9'd0; key <= 9'd0;
      wd0 <= 16'd0; wd1 <= 16'd0; wd2 <= 16'd0; wd3 <= 16'd0;
      seed <= 16'd0; cnt <= 16'd0; rdata <= 16'd0; sel <= 2'd0; fail <= 4'd0;
      v1 <= 4'd0; v2 <= 4'd0; a1d <= 9'd0; a2d <= 9'd0;
      scrub_done <= 1'b0; st_done <= 1'b0; ch_done <= 1'b0;
    end else begin
      men <= 4'd0; wen <= 4'd0; ren <= 4'd0;                 // default: no access
      // read pipeline: registers -> macro samples next edge -> DOUT compared one edge later
      v2 <= v1; a2d <= a1d; v1 <= 4'd0;
      fail <= fail | miss;
      case (st)
        S_SCRUB: begin                                        // zero the program macros (v1 3.9)
          men <= 4'b0111; wen <= 4'b0111;
          ad0 <= a[7:0]; ad1 <= a[7:0]; ad2 <= a[7:0];
          wd0 <= 16'd0; wd1 <= 16'd0; wd2 <= 16'd0;
          a <= a + 9'd1;
          if (a[7:0] == 8'hFF) begin a <= 9'd0; scrub_done <= 1'b1; st <= S_IDLE; end
        end
        S_IDLE: if (go_rise) begin
          sel <= c_sel;
          case (c_kind)
            2'd0, 2'd1: begin                                 // single write / read
              men[c_sel] <= 1'b1;
              wen[c_sel] <= (c_kind == 2'd0);
              ren[c_sel] <= (c_kind == 2'd1) | c_wt;
              case (c_sel)
                2'd0:    begin ad0 <= c_addr[7:0]; wd0 <= c_data; end
                2'd1:    begin ad1 <= c_addr[7:0]; wd1 <= c_data; end
                2'd2:    begin ad2 <= c_addr[7:0]; wd2 <= c_data; end
                default: begin ad3 <= c_addr;      wd3 <= c_data; end
              endcase
              st <= S_W1;
            end
            2'd2: begin                                       // self-test with seed c_data;
              seed <= c_data; fail <= 4'd0; st_done <= 1'b0; a <= 9'd0;  // wt: verify only
              st <= c_wt ? S_STR : S_STW;
            end
            default: begin                                    // pointer chase from c_addr
              men[c_sel] <= 1'b1; ren[c_sel] <= 1'b1;
              case (c_sel)
                2'd0:    ad0 <= c_addr[7:0];
                2'd1:    ad1 <= c_addr[7:0];
                2'd2:    ad2 <= c_addr[7:0];
                default: ad3 <= c_addr;
              endcase
              key <= {3{c_key}}; cnt <= c_data; ch_done <= 1'b0; st <= S_CH0;
            end
          endcase
        end
        S_W1: st <= S_W2;                                     // macro samples at this edge
        S_W2: begin                                           // DOUT valid
          case (sel)
            2'd0:    rdata <= q0;
            2'd1:    rdata <= q1;
            2'd2:    rdata <= q2;
            default: rdata <= q3;
          endcase
          st <= S_IDLE;
        end
        S_STW: begin                                          // self-test write, all macros
          men <= {1'b1, {3{~a[8]}}}; wen <= {1'b1, {3{~a[8]}}};
          ad0 <= a[7:0]; ad1 <= a[7:0]; ad2 <= a[7:0]; ad3 <= a;
          wd0 <= pat(2'd0, a, seed); wd1 <= pat(2'd1, a, seed);
          wd2 <= pat(2'd2, a, seed); wd3 <= pat(2'd3, a, seed);
          a <= a + 9'd1;
          if (a == 9'h1FF) begin a <= 9'd0; st <= S_STR; end
        end
        S_STR: begin                                          // self-test read
          men <= {1'b1, {3{~a[8]}}}; ren <= {1'b1, {3{~a[8]}}};
          ad0 <= a[7:0]; ad1 <= a[7:0]; ad2 <= a[7:0]; ad3 <= a;
          v1 <= {1'b1, {3{~a[8]}}}; a1d <= a;
          a <= a + 9'd1;
          if (a == 9'h1FF) begin a <= 9'd0; st <= S_DRAIN; end
        end
        S_DRAIN: begin                                        // let the last compares finish
          a <= a + 9'd1;
          if (a[1]) begin a <= 9'd0; st_done <= 1'b1; st <= S_IDLE; end
        end
        S_CH0: begin men[sel] <= 1'b1; ren[sel] <= 1'b1; chase[sel] <= 1'b1; st <= S_CH; end
        S_CH:
          if (cnt == 16'd0) begin chase <= 4'd0; ch_done <= 1'b1; st <= S_W2; end
          else begin men[sel] <= 1'b1; ren[sel] <= 1'b1; cnt <= cnt - 16'd1; end
        default: st <= S_IDLE;
      endcase
    end
  end

  // ---------------------------------------------------------------- optional density load
  // P2-C: FILL_W chained 32-bit LFSR words, all folded into uo_out (select 3) so synthesis
  // keeps every flip-flop. Only an area/routing load; its wiring is not representative.
  wire [7:0] fill_sig;
  generate
    if (FILL_W > 0) begin : g_fill
      reg [32*FILL_W-1:0] f;
      reg [31:0] x;
      integer i, j;
      always @(posedge clk or negedge rn)
        if (!rn) f <= {FILL_W{32'h0000_0001}};
        else begin
          f[31:0] <= {f[30:0], f[31] ^ f[21] ^ f[1] ^ f[0]} ^ {16'd0, rdata};
          for (i = 1; i < FILL_W; i = i + 1)
            f[32*i +: 32] <= {f[32*i +: 31], f[32*i+31] ^ f[32*i+21] ^ f[32*i+1] ^ f[32*i]} ^ f[32*(i-1) +: 32];
        end
      always @* begin
        x = 32'd0;
        for (j = 0; j < FILL_W; j = j + 1) x = x ^ f[32*j +: 32];
      end
      assign fill_sig = x[31:24] ^ x[23:16] ^ x[15:8] ^ x[7:0];
    end else begin : g_nofill
      assign fill_sig = 8'd0;
    end
  endgenerate

  // ---------------------------------------------------------------- output
  wire [7:0] status = {st != S_IDLE, st_done, fail, scrub_done, ch_done};
  always @(posedge clk or negedge rn)
    if (!rn) uo_out <= 8'd0;
    else case (s2[11:10])
      2'd0:    uo_out <= rdata[7:0];
      2'd1:    uo_out <= rdata[15:8];
      2'd2:    uo_out <= status;
      default: uo_out <= fill_sig;
    endcase
endmodule

`default_nettype wire
