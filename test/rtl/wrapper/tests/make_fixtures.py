# SPDX-License-Identifier: Apache-2.0
"""Writes the wrapper-checker fixtures (tests/fixtures/*.v) from the product wrapper tt/src/tt_um_hgdfub_protoemu.v,
one stated edit per fixture (every edit's anchor must occur exactly once, else this script stops).
The fixtures are committed; rerun this script only when the wrapper changes, and review the diff.
usage: python3 test/rtl/wrapper/tests/make_fixtures.py
The bad cases follow the spike's list (probe/hardcaml-spike/tools/tests/fixtures/, author: the P0-3
spike and its reviewer) translated to the product contract (isa 9.2: full ui_in and uio_in to the core),
plus product cases (old spike contract, core and top names, positional ports, parameter override,
unsized constant, ena in a concatenation, an extra assignment onto an output bit)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
WRAPPER = os.path.join(REPO, "tt", "src", "tt_um_hgdfub_protoemu.v")
OUT = os.path.join(HERE, "fixtures")

INST_UI = "      .ui_in  (ui_in),\n"
INST_UIO = "      .uio_in (uio_in),\n"
INST_RST = "      .rst_n  (rst_n),\n"
INST_CLK = "      .clk    (clk),\n"
INST_UO = "      .uo_out (uo_out),\n"
INST_UIOOUT = "      .uio_out(uio_out),\n"
INST_OE_LAST = "      .uio_out(uio_out),\n      .uio_oe (uio_oe)\n"
UNUSED = "  wire _unused;\n  assign _unused = ena;\n"
END = "\nendmodule\n"
PORT_ENA = "    input  wire       ena,\n"
PORT_RST_LAST = "    input  wire       rst_n\n);"
MODULE = "module tt_um_hgdfub_protoemu ("
INSTANCE = "  protoemu_chip core ("
HEADER_END = "`default_nettype none\n"
INST_OE_END = "      .uio_oe (uio_oe)\n  );\n"
SECOND_CORE = ("\n  protoemu_chip core2 (\n      .clk    (clk),\n      .rst_n  (rst_n),\n      .ui_in  (ui_in),\n"
               "      .uio_in (uio_in),\n      .uo_out (uo_out),\n      .uio_out(uio_out),\n      .uio_oe (uio_oe)\n  );\n")

# name -> (what, [(anchor, replacement), ...])
FIXTURES = {
    # grammar
    "bad_always.v": ("a reg and an always block added", [(END, "\n  reg r;\n  always @(posedge clk) r <= ui_in[0];\n" + END)]),
    "bad_always_only.v": ("an empty always block added", [(END, "\n  always @(posedge clk) begin end\n" + END)]),
    "bad_reg.v": ("a reg declaration added", [(END, "\n  reg r;\n" + END)]),
    "bad_initial.v": ("an initial block added", [(END, "\n  initial begin end\n" + END)]),
    "bad_operator.v": ("an & in a port connection", [(INST_UI, "      .ui_in  (ui_in & 8'hFF),\n")]),
    "bad_ternary.v": ("a ?: in a port connection", [(INST_RST, "      .rst_n  (ena ? 1'b0 : rst_n),\n")]),
    "bad_prefix_not.v": ("a prefix ~ in a port connection", [(INST_UI, "      .ui_in  (~ui_in),\n")]),
    "bad_prefix_lnot.v": ("a prefix ! in the ena absorption", [(UNUSED, "  wire _unused;\n  assign _unused = !ena;\n")]),
    "bad_define.v": ("a `define", [(HEADER_END, HEADER_END + "`define PROTOEMU_X 1\n")]),
    "bad_ifdef.v": ("an `ifdef around the ena absorption", [(UNUSED, "`ifdef SIM\n" + UNUSED + "`endif\n")]),
    "bad_two_modules.v": ("a second module", [("`default_nettype wire", "module extra_mod;\nendmodule\n\n`default_nettype wire")]),
    "bad_gate.v": ("a gate primitive", [(END, "\n  and g1 (_unused, ena, ena);\n" + END)]),
    "bad_second_instance.v": ("a second instance", [(END, "\n  some_logic u2 (.a(ena));\n" + END)]),
    "bad_extra_port.v": ("an extra output port", [(PORT_RST_LAST, "    input  wire       rst_n,\n    output wire       extra\n);"),
                                                   (END, "\n  assign extra = 1'b0;\n" + END)]),
    "bad_inout_port.v": ("ena declared inout", [(PORT_ENA, "    inout  wire       ena,\n")]),
    "bad_wire_init.v": ("a wire declaration with an initialiser", [(UNUSED, "  wire _unused = ena;\n")]),
    "bad_generate.v": ("a genvar", [(END, "\n  genvar i;\n" + END)]),
    "bad_positional.v": ("positional port connections", [(INSTANCE + "\n", INSTANCE + "\n      clk, rst_n, ui_in, uio_in, uo_out, uio_out, uio_oe\n  );\n  /*\n"),
                                                         ("      .uio_oe (uio_oe)\n  );\n", "      .uio_oe (uio_oe)\n  );\n  */\n")]),
    "bad_param_override.v": ("a parameter override on the instance", [(INSTANCE, "  protoemu_chip #(.X(1)) core (")]),
    "bad_unsized_const.v": ("an unsized constant", [(UNUSED, "  wire _unused;\n  assign _unused = 'b0;\n")]),
    "bad_core_name.v": ("instance of the spike core", [(INSTANCE, "  protoemu_spike_core core (")]),
    "bad_top_name.v": ("top module name without the user name", [(MODULE, "module tt_um_protoemu (")]),
    # connectivity
    "bad_ena_reset.v": ("ena into the core reset", [(INST_RST, "      .rst_n  (ena),\n")]),
    "bad_ena_alias_reset.v": ("ena through an alias wire into the core reset", [(INST_RST, "      .rst_n  (rst_core),\n"),
                                                                                 (UNUSED, UNUSED + "  wire rst_core;\n  assign rst_core = ena;\n")]),
    "bad_ena_via_unused.v": ("ena through _unused into the core reset", [(INST_RST, "      .rst_n  (_unused),\n")]),
    "bad_ena_concat.v": ("ena in a concatenation into ui_in", [(INST_UI, "      .ui_in  ({ena, ui_in[6:0]}),\n")]),
    "bad_const_oe.v": ("uio_oe from a constant, core uio_oe open", [(INST_OE_LAST, "      .uio_out(uio_out),\n      .uio_oe ()\n"),
                                                                   (UNUSED, UNUSED + "  assign uio_oe = 8'h00;\n")]),
    "bad_rotated_data.v": ("ui_in bits rotated", [(INST_UI, "      .ui_in  ({ui_in[6:0], ui_in[7]}),\n")]),
    "bad_uio_slice.v": ("uio_in shifted, a constant into bit 0", [(INST_UIO, "      .uio_in ({uio_in[6:0], 1'b0}),\n")]),
    "bad_spike_contract.v": ("the spike's uio_in_hi = uio_in[7:3] contract", [(INST_UIO, "      .uio_in_hi(uio_in[7:3]),\n")]),
    "bad_output_from_input.v": ("uo_out from ui_in, core uo_out to a dead wire", [(INST_UO, "      .uo_out (dead),\n"),
                                                                                 (UNUSED, UNUSED + "  wire [7:0] dead;\n  assign uo_out = ui_in;\n")]),
    "bad_double_driver.v": ("an extra assignment onto uo_out[0]", [(UNUSED, UNUSED + "  assign uo_out[0] = ui_in[0];\n")]),
    "bad_missing_core_port.v": ("core uio_oe not connected (port left out)", [(INST_OE_LAST, "      .uio_out(uio_out)\n")]),
    "bad_undeclared_net.v": ("an undeclared net into the core reset", [(INST_RST, "      .rst_n  (nosuch),\n")]),
    "bad_drive_input.v": ("an assign onto a TT input bit", [(UNUSED, UNUSED + "  assign ui_in[0] = 1'b0;\n")]),
    "bad_width.v": ("ui_in connected with 7 bits", [(INST_UI, "      .ui_in  (ui_in[6:0]),\n")]),
    "bad_unknown_core_port.v": ("an unknown core port", [(INST_CLK, INST_CLK + "      .spare  (1'b0),\n")]),
    "bad_output_undriven.v": ("core uio_out to a dead wire, uio_out undriven", [(INST_UIOOUT, "      .uio_out(dead),\n"),
                                                                                (UNUSED, UNUSED + "  wire [7:0] dead;\n")]),
    "bad_clk_from_data.v": ("the core clock from ui_in[0]", [(INST_CLK, "      .clk    (ui_in[0]),\n")]),
    # W4-A fix (2026-11-19; hw/README.md 6.2, 6.4; calibration W-R15, W-R23, W-R24, W-R68, gap G2)
    "bad_output_read.v": ("an output port bit read into the ena sink", [(UNUSED, "  wire _unused;\n  assign _unused = uo_out[0];\n")]),
    "bad_output_read_conn.v": ("an output port bit read into a core input", [(INST_UI, "      .ui_in  ({ui_in[7:1], uio_oe[0]}),\n")]),
    "bad_instance_name.v": ("the core instance not named core", [(INSTANCE, "  protoemu_chip u_core (")]),
    "bad_output_reg.v": ("an output port declared reg", [("    output wire [7:0] uo_out,\n", "    output reg  [7:0] uo_out,\n")]),
    "bad_signed_wire.v": ("a signed wire", [(UNUSED, UNUSED + "  wire signed [7:0] s8;\n  assign s8 = ui_in;\n")]),
    "bad_keyword_name.v": ("a dead wire named with a SystemVerilog keyword", [(UNUSED, UNUSED + "  wire logic;\n  assign logic = ui_in[0];\n")]),
    "bad_second_core_instance.v": ("a second core instance with the same connections", [(INST_OE_END, INST_OE_END + SECOND_CORE)]),
    # accepted variants
    "good_comments.v": ("forbidden words inside comments", [(UNUSED, "  // always @(posedge clk) reg r; assign x = a & b;\n  /* initial begin end\n     `define X */\n" + UNUSED)]),
    "good_timescale.v": ("a `timescale line", [(HEADER_END, "`timescale 1ns / 1ps\n" + HEADER_END)]),
    "good_alias.v": ("alias wires for ui_in and uo_out", [(INST_UI, "      .ui_in  (d),\n"), (INST_UO, "      .uo_out (o),\n"),
                                                           (UNUSED, "  wire [7:0] d;\n  wire [7:0] o;\n  assign d = ui_in;\n  assign uo_out = o;\n\n" + UNUSED)]),
    "good_ena_unconnected.v": ("ena left unconnected (no _unused net)", [(UNUSED, "")]),
}


def main():
    base = open(WRAPPER).read()
    os.makedirs(OUT, exist_ok=True)
    for name, (what, edits) in FIXTURES.items():
        text = base
        for anchor, new in edits:
            n = text.count(anchor)
            if n != 1:
                sys.exit(f"{name}: anchor {anchor!r} found {n} times")
            text = text.replace(anchor, new)
        text = f"// FIXTURE {name} (test/rtl/wrapper/tests, make_fixtures.py): {what}.\n" + text
        with open(os.path.join(OUT, name), "w") as fh:
            fh.write(text)
    print(f"wrote {len(FIXTURES)} fixtures into {OUT}")


if __name__ == "__main__":
    main()
