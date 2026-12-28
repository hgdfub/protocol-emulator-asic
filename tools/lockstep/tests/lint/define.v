// lint.sh fixture: clean unless BAD is defined, then an unused input bit (checks that -D reaches Verilator)
module define (
  input  wire [3:0] d,
  output wire [3:0] q
);
`ifdef BAD
  assign q = {1'b0, d[2:0]};
`else
  assign q = d;
`endif
endmodule
