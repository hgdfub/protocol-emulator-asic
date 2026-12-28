// Properties of the self-check counter (spec: async active-low reset > sync clear >
// enable > hold). prove.sby must PASS on the good Verilog and FAIL on the mutant (+2).
// SBY applies async2sync by default (multiclock off), the method design v1 3.9 names.
module formal_top (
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

  reg past_valid = 1'b0;
  always @(posedge clock) past_valid <= 1'b1;

  always @(posedge clock) begin
    if (past_valid && $past(rst_n) && rst_n) begin
      if ($past(clear)) assert (count == 4'd0);
      else if ($past(enable)) assert (count == $past(count) + 4'd1);
      else assert (count == $past(count));
    end
    if (!rst_n) assert (count == 4'd0);
  end
endmodule
