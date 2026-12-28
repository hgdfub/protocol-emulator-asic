/*
 * Port-only blackbox for the IHP RM_IHPSG13_1P_512x16_c2_bm_bist SRAM macro.
 * SPDX-License-Identifier: Apache-2.0
 *
 * Derived from IHP-Open-PDK 2bbec755 ihp-sg13g2/libs.ref/sg13g2_sram/verilog/
 * RM_IHPSG13_1P_512x16_c2_bm_bist.v (Copyright 2025 IHP PDK Authors,
 * Apache-2.0). Modified by protoemu (2026-09-28): behaviour removed, ports
 * only (names, directions and widths as in the model's L22-58). Layout of this
 * stub follows thomasgilbert481/tt_um_loom@38321793
 * src/RM_IHPSG13_1P_512x16_c2_bm_bist.v (Apache-2.0).
 *
 * This is the MACROS "nl" view in src/config.json: synthesis and lint read it
 * as the macro's interface. It is NOT in info.yaml source_files and NOT in
 * test/Makefile PROJECT_SOURCES (the simulation model in test/models defines
 * the same module). Do not add a body: LibreLane would synthesise it.
 */

`default_nettype none

/* verilator lint_off UNUSEDSIGNAL */
/* verilator lint_off UNDRIVEN */
module RM_IHPSG13_1P_512x16_c2_bm_bist (
    input  wire        A_CLK,
    input  wire        A_MEN,
    input  wire        A_WEN,
    input  wire        A_REN,
    input  wire [8:0]  A_ADDR,
    input  wire [15:0] A_DIN,
    input  wire        A_DLY,
    output wire [15:0] A_DOUT,
    input  wire [15:0] A_BM,
    input  wire        A_BIST_CLK,
    input  wire        A_BIST_EN,
    input  wire        A_BIST_MEN,
    input  wire        A_BIST_WEN,
    input  wire        A_BIST_REN,
    input  wire [8:0]  A_BIST_ADDR,
    input  wire [15:0] A_BIST_DIN,
    input  wire [15:0] A_BIST_BM
);
endmodule
/* verilator lint_on UNDRIVEN */
/* verilator lint_on UNUSEDSIGNAL */

`default_nettype wire
