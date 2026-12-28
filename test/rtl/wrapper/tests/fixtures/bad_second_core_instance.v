// FIXTURE bad_second_core_instance.v (test/rtl/wrapper/tests, make_fixtures.py): a second core instance with the same connections.
/*
 * protoemu: thin Tiny Tapeout wrapper (design v1 3.7; isa 9.2). Port wiring only: no logic, no
 * flip-flops (checked by test/rtl/wrapper/check_wrapper.py: wire, assign and one named-port
 * instance). The core protoemu_chip is Hardcaml-generated (protoemu_chip.v, do not edit;
 * regenerate with hw/gen). ena is absorbed here, reaches no core port and is NOT merged into
 * the reset (isa 9.2, 3.13.1).
 * The instance name "core" is load-bearing: the config.json MACROS keys are core.prog_sram_0,
 * core.prog_sram_1, core.prog_sram_2 and core.rec_sram.
 * SPDX-License-Identifier: Apache-2.0
 */
`default_nettype none

module tt_um_hgdfub_protoemu (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  protoemu_chip core (
      .clk    (clk),
      .rst_n  (rst_n),
      .ui_in  (ui_in),
      .uio_in (uio_in),
      .uo_out (uo_out),
      .uio_out(uio_out),
      .uio_oe (uio_oe)
  );

  protoemu_chip core2 (
      .clk    (clk),
      .rst_n  (rst_n),
      .ui_in  (ui_in),
      .uio_in (uio_in),
      .uo_out (uo_out),
      .uio_out(uio_out),
      .uio_oe (uio_oe)
  );

  // ena: present as the template requires, unused by design (isa 9.2)
  wire _unused;
  assign _unused = ena;

endmodule

`default_nettype wire
