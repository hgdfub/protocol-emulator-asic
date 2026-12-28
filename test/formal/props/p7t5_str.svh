// P7/T5 strengthening (W7-F2, role 壬; EFFORT.txt "strengthening ... only after a CTI", written after run w7f2-b2r:
// k-induction k=8 UNKNOWN). Included after props/p7.svh and props/t5.svh (it reads their counters); every line is an
// assertion (a lemma the k-induction must also prove), no assume. Tag @P7T5-L. Reset values from hw/README.md (selects,
// vpin latches, run state reset 0) and isa:2279-2287 (in the window OPs are ignored, cores HALTED, outputs 0).
`ifdef FORMAL
`ifdef P7T5_STRENGTHEN
wire [8:0] p7s_t5sat = t5_cnt > 9'd256 ? 9'd256 : t5_cnt;
always @(*) assert (t5_cnt <= 9'd257 && p7_cnt <= 9'd256);  // @P7T5-L counter ranges (added after the CTI of run w7f2-b6r: t5_cnt 511 wrapping to 0)
always @(*) assert (p7_seen == t5_seen && p7_cnt == p7s_t5sat);  // @P7T5-L counters agree
always @(*) if (p7_win) assert (\u_boundary$chip_scrub_addr == p7_cnt);  // @P7T5-L scrub address = window counter
always @(*) if (\u_reset_sync$rs_sync && p7_seen && p7_cnt == 9'd256) assert (\u_boundary$chip_scrub_addr == 9'd256);  // @P7T5-L
always @(*) if (p7_win) assert ({\u_boundary$chip_osel_uio_7 , \u_boundary$chip_osel_uio_6 , \u_boundary$chip_osel_uio_5 , \u_boundary$chip_osel_uio_4 , \u_boundary$chip_osel_uio_3 , \u_boundary$chip_osel_uio_2 , \u_boundary$chip_osel_uio_1 , \u_boundary$chip_osel_uio_0 } == 32'd0);  // @P7T5-L uio selects 0
always @(*) if (p7_win) assert ({\u_boundary$chip_osel_uo_6 , \u_boundary$chip_osel_uo_5 , \u_boundary$chip_osel_uo_4 , \u_boundary$chip_osel_uo_3 , \u_boundary$chip_osel_uo_2 , \u_boundary$chip_osel_uo_1 , \u_boundary$chip_osel_uo_0 } == 35'd0);  // @P7T5-L uo selects 0
always @(*) if (p7_win) assert (\u_boundary$core0_run == 2'd0 && \u_boundary$core1_run == 2'd0 && \u_boundary$core2_run == 2'd0);  // @P7T5-L run states 0
always @(*) if (p7_win) assert ({\u_boundary$core2_out , \u_boundary$core1_out , \u_boundary$core0_out , \u_boundary$core2_oe , \u_boundary$core1_oe , \u_boundary$core0_oe } == 24'd0);  // @P7T5-L vpin latches 0
genvar p7s_a;
generate for (p7s_a = 0; p7s_a < 256; p7s_a = p7s_a + 1) begin : p7s_z
  always @(*) if (t5_live && t5_cnt <= 9'd256) assert (t5_zero0[p7s_a] == (p7s_a < t5_cnt) && t5_zero1[p7s_a] == (p7s_a < t5_cnt) && t5_zero2[p7s_a] == (p7s_a < t5_cnt));  // @P7T5-L zero bits
end endgenerate
`endif
`endif
