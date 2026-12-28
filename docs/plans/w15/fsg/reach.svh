  // ---- reach (SPEC.md section 5): a run from reset that meets every precondition and in which shadow mode works:
  // s in SHADOW with pin 0 checked (E = 1), a predicted edge seen in its window, then a second one ----
  wire s_mode;      // @B s.u_boundary$core0_mode
  wire [2:0] s_k0;  // @B s.u_boundary$core0_shd_0_k
  reg [2:0] k_q = 3'd0;
  reg [1:0] seen = 2'd0;
  always @(posedge clk) begin
    k_q <= s_k0;
    if (k_q == 3'd2 && s_k0 == 3'd0 && seen != 2'd3) seen <= seen + 2'd1;
  end
  always @(*) cover (seen == 2'd2 && s_mode && running && chk[0] && E == 8'd1);  // @REACH
