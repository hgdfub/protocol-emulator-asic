// lint.sh fixture: a real warning (WIDTHTRUNC, on by default): 5-bit sum into a 4-bit output (expected FAIL)
module width (
  input  wire [3:0] d,
  output wire [3:0] q
);
  assign q = d + 5'd1;
endmodule
