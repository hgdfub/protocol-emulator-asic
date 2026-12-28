// Reachability checks from reset. The first cycle is forced into reset so the start
// state is the reset state, not an arbitrary one (otherwise the false claim below
// would "fail" at step 0 without the counter ever counting).
//   reach_neg_top   : false claim "count never reaches 11"; neg.sby must FAIL with a trace
//   reach_cover_top : cover "count reaches 15"; cover.sby must PASS
module reach_neg_top (
    input clock,
    input rst_n,
    input clear,
    input enable
);
  wire [3:0] count;
  counter4 dut (
      .clock(clock),
      .rst_n(rst_n),
      .clear(clear),
      .enable(enable),
      .count(count)
  );
  reg init = 1'b1;
  always @(posedge clock) init <= 1'b0;
  always @(*) if (init) assume (!rst_n);
  always @(posedge clock) if (!init) assert (count != 4'd11);
endmodule

module reach_cover_top (
    input clock,
    input rst_n,
    input clear,
    input enable
);
  wire [3:0] count;
  counter4 dut (
      .clock(clock),
      .rst_n(rst_n),
      .clear(clear),
      .enable(enable),
      .count(count)
  );
  reg init = 1'b1;
  always @(posedge clock) init <= 1'b0;
  always @(*) if (init) assume (!rst_n);
  always @(posedge clock) if (!init) cover (count == 4'd15);
endmodule
