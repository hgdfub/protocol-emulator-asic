// lint.sh fixture: one unused input bit, waived by waivers_ok.vlt (expected PASS with that file, FAIL without)
module waived (
  input  wire [3:0] d,
  output wire [2:0] q
);
  assign q = d[2:0];
endmodule
