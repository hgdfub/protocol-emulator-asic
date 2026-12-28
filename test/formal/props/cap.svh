// Capacity probes of W7-M1 (role 壬; README section 10; W7 plan W定4, W定8, W定9). No assertion (isa:11602, D.1 row
// 13 (b): "feasibility looked at only with a capacity probe that carries no assertion"); covers only, so a run measures
// wall time and memory of the whole chip with the full-size SRAM stand-ins and decides nothing. No depth is drawn from
// these runs (W定8). Included into the flat module protoemu_chip like the property files (README S2); with two copies
// (F-SELF-a shape) each copy carries these covers.
//   \u_host_if$hif_op_valid, \u_host_if$hif_pop_now   the OP bus valid bit is pop_now | op_valid (hw/README.md 23.4)
//   \u_boundary$core0_pc                               core0's program counter (isa §3.14.8 core0 names; hw/README.md)
//   \u_reset_sync$rs_sync                              rst_sync_n

`ifdef FORMAL
`ifdef INIT_RESET
always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
always @(*) cover (!$initstate && \u_reset_sync$rs_sync );  // @COVER-RESET
`endif
`ifdef CAP_T4
// T4 shape (tape §3.2, §3.5: one chip from reset, recorder and record SRAM live from R): the first OP on the bus. No OP
// is issued in R ... R+SCRUB_CYCLES-1 (isa §3.13.3), so each step below about 300 is an unsatisfiable query that the
// solver has to answer on the whole chip.
always @(*) cover (\u_host_if$hif_pop_now | \u_host_if$hif_op_valid );  // @COVER-CAP_OP
`endif
`ifdef INIT_POSTLOAD_FSA
always @(*) cover ($initstate && \u_reset_sync$rs_sync );  // @COVER-POSTLOAD_FSA
`endif
`ifdef CAP_FSELFA
// F-SELF-a shape (isa §8.15.2: two copies from the same post-load state): core0's PC leaves the loaded 3-word program
// (PC = 0xFF). The program loops on its last word and the host cannot stop, rewrite and restart core0 within the probe
// depths, so each step is a query over the fetch path and both copies' program arrays.
always @(*) cover (\u_boundary$core0_pc == 8'hFF);  // @COVER-CAP_PC
`endif
`endif
`endif
