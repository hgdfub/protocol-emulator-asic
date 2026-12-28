// lint.sh fixture: an unused input bit (UNUSEDSIGNAL, a -Wall style warning) (expected FAIL)
module unused (
  input  wire [3:0] d,
  output wire [2:0] q
);
  assign q = d[2:0];
endmodule
