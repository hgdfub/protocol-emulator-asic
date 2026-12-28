// FIXTURE (test/rtl/wrapper/tests): port-only stand-in for the Hardcaml-generated core, in the
// format Hardcaml v0.17.1 writes (port list, then one input/output declaration per port; the
// order is not the interface order). Used by the unit tests of check_wrapper.py's core port
// check; the real generated core is tt/src/protoemu_chip.v.
module protoemu_chip (
    uio_in,
    ui_in,
    rst_n,
    clk,
    uio_oe,
    uio_out,
    uo_out
);

    input [7:0] uio_in;
    input [7:0] ui_in;
    input rst_n;
    input clk;
    output [7:0] uio_oe;
    output [7:0] uio_out;
    output [7:0] uo_out;

endmodule
