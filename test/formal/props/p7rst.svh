// P7 clause (RST) alone (W7-F2, role 壬): "rst_n low: uio_oe = 0, asynchronously, with no clock needed" (p7.md (RST),
// isa:2281). The same assertion as @P7-RST of p7.svh, in a file of its own for the FREE every-state check: run w7f2-b3
// showed that p7.svh with P7_RST_ONLY fails the runner's bound-name check (the runner checks every \u_ name of the file
// under any define, and \u_host_if$hif_cs_s, used only by the MISO clause, is not in the model when that clause is off).
// FREE at depth 1: step 0 of an arbitrary state has had no clock edge, so the check covers "rst_n low from any state,
// before any edge". Tags: @P7-RST; @COVER-P7_RSTLOW.
`ifdef FORMAL
always @(*) if (!rst_n) assert (uio_oe == 8'h00);  // @P7-RST
`ifdef COVER_JOB
always @(*) cover (!rst_n);  // @COVER-P7_RSTLOW
`endif
`endif
