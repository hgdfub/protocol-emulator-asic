// M1 gate, means (a) (design v1 3.10, 6.4): random differential simulation of the SRAM stand-in
// (Hardcaml-generated module m1_standin, hw/rtl/sram.ml) against the synthesis view (Hardcaml-generated
// module m1_macro = an instance of RM_IHPSG13_1P_<256|512>x16_c2_bm_bist) running the unmodified IHP
// behavioural model (test/models, compiled with -DFUNCTIONAL). Four-state comparison (!==) every cycle,
// power-up X included: the stand-in must be X exactly where the model is X, and equal elsewhere; DOUT is also
// compared before the first edge and cycle 0 has MEN = 0 (W4-A fix, hw/README.md 7.1).
// Product copy of probe/hardcaml-spike/m1/tb_m1_diff.v with the address width as a parameter.
// Parameter AW (8 = 256x16, 9 = 512x16; iverilog -Ptb_m1_diff.AW=9).
// Plusargs: +seed=<int> (default 1) +n=<cycles> (default 100000) +min_combo=<int> (default 200)
// Prints "M1DIFF PASS" only when there were 0 mismatches, every MEN/WEN/REN combination occurred at
// least min_combo times, and both X and known values were compared; otherwise "M1DIFF FAIL ...".
`timescale 1ns / 1ps
`default_nettype none
module tb_m1_diff;
  parameter AW = 8;
  reg clock = 1'b0;
  reg men = 1'b0, wen = 1'b0, ren = 1'b0;
  reg [AW-1:0] addr = {AW{1'b0}};
  reg [15:0] din = 16'd0;
  wire [15:0] dout_s, dout_m;

  m1_standin s (.clock(clock), .men(men), .wen(wen), .ren(ren), .addr(addr), .din(din), .dout(dout_s));
  m1_macro   m (.clock(clock), .men(men), .wen(wen), .ren(ren), .addr(addr), .din(din), .dout(dout_m));

  always #10 clock = ~clock;

  integer seed, seed0, n, min_combo, i, k, mism, known, xs, bad_combo, r;
  integer combo[0:7];
  initial begin
    if (!$value$plusargs("seed=%d", seed)) seed = 1;
    seed0 = seed;
    if (!$value$plusargs("n=%d", n)) n = 100000;
    if (!$value$plusargs("min_combo=%d", min_combo)) min_combo = 200;
    mism = 0; known = 0; xs = 0;
    for (k = 0; k < 8; k = k + 1) combo[k] = 0;
    // power-up (W4-A fix, hw/README.md 7.1): DOUT has no reset and powers up X (design v1 L153). It is compared
    // once before the first clock edge, and cycle 0 never enables the macro (MEN = 0 after its random draws, so
    // the later stimulus of a seed is unchanged): both DOUTs hold their power-up value through the first edges
    // and are compared again after cycle 0. A stand-in whose DOUT powers up known mismatches for every seed.
    #1;
    if (dout_s !== dout_m) begin
      mism = mism + 1;
      $display("M1DIFF MISMATCH power-up (before the first edge) men=%b wen=%b ren=%b standin=%h model=%h",
               men, wen, ren, dout_s, dout_m);
    end
    if (^dout_m === 1'bx) xs = xs + 1; else known = known + 1;
    for (i = 0; i < n; i = i + 1) begin
      @(negedge clock);
      r = $random(seed);
      men = (r & 255) < 218;                 // ~85 %
      wen = ((r >> 8) & 255) < 102;          // ~40 %
      ren = ((r >> 16) & 255) < 141;         // ~55 %
      r = $random(seed);
      addr = (r & 1) ? ((r >> 1) & 7) : (r >> 4);
      din = $random(seed);
      if (i == 0) men = 1'b0;                  // power-up: cycle 0 never enables the macro (W4-A fix)
      combo[{men, wen, ren}] = combo[{men, wen, ren}] + 1;
      @(posedge clock);
      #1;
      if (dout_s !== dout_m) begin
        mism = mism + 1;
        if (mism <= 10)
          $display("M1DIFF MISMATCH cycle %0d men=%b wen=%b ren=%b addr=%h din=%h standin=%h model=%h",
                   i, men, wen, ren, addr, din, dout_s, dout_m);
      end
      if (^dout_m === 1'bx) xs = xs + 1; else known = known + 1;
    end
    bad_combo = 0;
    for (k = 0; k < 8; k = k + 1) if (combo[k] < min_combo) bad_combo = bad_combo + 1;
    $display("M1DIFF AW=%0d seed=%0d cycles=%0d mismatches=%0d known=%0d x=%0d combos(MEN WEN REN=000..111)=%0d %0d %0d %0d %0d %0d %0d %0d",
             AW, seed0, n, mism, known, xs, combo[0], combo[1], combo[2], combo[3], combo[4], combo[5], combo[6], combo[7]);
    if (mism == 0 && bad_combo == 0 && known > 0 && xs > 0) $display("M1DIFF PASS");
    else $display("M1DIFF FAIL (mismatches=%0d, combos below %0d: %0d, known=%0d, x=%0d)", mism, min_combo, bad_combo, known, xs);
    $finish;
  end
endmodule
`default_nettype wire
