// lint.sh fixture: does not parse (expected FAIL, a %Error)
module syntax (
  input  wire [3:0] d,
  output wire [3:0] q
);
  assign q = d
endmodule
