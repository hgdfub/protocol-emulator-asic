// Negative control for `verilator --lint-only`: a 5-bit sum assigned to a 4-bit output
// must raise a WIDTH (WIDTHTRUNC) warning, which Verilator treats as fatal by default.
module bad_width (
    input  [3:0] a,
    output [3:0] y
);
  assign y = a + 5'd1;
endmodule
