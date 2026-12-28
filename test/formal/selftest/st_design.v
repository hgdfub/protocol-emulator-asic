// Self-test design of test/formal/run_formal.py (W7-P2 step 2): a mod-10 counter with tagged properties. Each job of
// jobs.py group "selftest" selects properties with defines; the jobs whose declared outcome is wrong must come out
// WRONG (selftest/test_runner.sh).
`default_nettype none
module st_top (input wire clk, input wire rst_n, input wire en);
  reg [3:0] c;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) c <= 4'd0;
    else if (en) c <= (c == 4'd9) ? 4'd0 : c + 4'd1;
`ifdef FORMAL
  always @(*) if ($initstate) assume (!rst_n);       // @ASSUME-RESET
`ifndef ST_NORANGE
  always @(*) assert (c <= 4'd9);                    // @ST-RANGE (true, 1-inductive)
`endif
`ifdef ST_NOT12
  always @(*) assert (c != 4'd12);                   // @ST-NOT12 (true, not k-inductive alone: c may stay at 11)
`endif
`ifdef ST_BAD
  always @(*) assert (c != 4'd5);                    // @ST-BAD (false: reachable in step 6)
`endif
`ifdef ST_BADOTHER
  always @(*) assert (c != 4'd6);                    // @ST-OTHER (false, other tag)
`endif
`ifdef ST_UNPAIRED
  always @(*) assume (en);                           // @ASSUME-ENV (no paired cover anywhere)
`endif
`ifdef COVER_JOB
  always @(*) cover (rst_n);                         // @COVER-RESET
  always @(*) cover (c == 4'd3);                     // @COVER-THREE
`endif
`ifdef ST_COVER_UNREACH
  always @(*) cover (c == 4'd12);                    // @COVER-TWELVE (unreachable)
`endif
`endif
endmodule
`default_nettype wire
