/*
 * Port-only view of the IHP RM_IHPSG13_1P_256x16_c2_bm_bist SRAM macro, product-lint copy.
 * SPDX-License-Identifier: Apache-2.0
 *
 * Copy of probe/sram/src/RM_IHPSG13_1P_256x16_c2_bm_bist.v (protoemu, 2026-09-28: derived from IHP-Open-PDK
 * 2bbec755 ihp-sg13g2/libs.ref/sg13g2_sram/verilog/RM_IHPSG13_1P_256x16_c2_bm_bist.v, Copyright 2025 IHP
 * PDK Authors, Apache-2.0; behaviour removed, ports only; stub layout after
 * thomasgilbert481/tt_um_loom@38321793, Apache-2.0). Made 2026-11-19 by the W4-A fix for the product lint
 * step (hw/README.md section 9.1): the module text below is byte-identical to the probe view's (checked by
 * the lint step, check 7); the probe's inline lint_off/lint_on pragmas are left out, because
 * tools/lockstep/lint.sh rejects inline tool directives; the two warnings of a body-less view are waived
 * with reasons in tools/lockstep/lint-waivers.vlt. The probe file is a P0 receipt and is not edited.
 * Do not add a body: LibreLane would synthesise it.
 */

`default_nettype none

module RM_IHPSG13_1P_256x16_c2_bm_bist (
    input  wire        A_CLK,
    input  wire        A_MEN,
    input  wire        A_WEN,
    input  wire        A_REN,
    input  wire [7:0]  A_ADDR,
    input  wire [15:0] A_DIN,
    input  wire        A_DLY,
    output wire [15:0] A_DOUT,
    input  wire [15:0] A_BM,
    input  wire        A_BIST_CLK,
    input  wire        A_BIST_EN,
    input  wire        A_BIST_MEN,
    input  wire        A_BIST_WEN,
    input  wire        A_BIST_REN,
    input  wire [7:0]  A_BIST_ADDR,
    input  wire [15:0] A_BIST_DIN,
    input  wire [15:0] A_BIST_BM
);
endmodule

`default_nettype wire
