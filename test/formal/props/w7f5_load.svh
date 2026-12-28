// W7-F5 (role 壬; README section 15): covers for the v1:260 load comparison of the F-SELF-a starts. Each two-copy start
// of jobs_w7f5.py (POSTLOAD_F5, POSTLOAD_F5KB) is the pair of single-chip starts <name>_D (D's script, MODE frame DRIVE)
// and <name>_S (S's script, MODE frame SHADOW) with the same frame timing. That each copy's start state equals its
// single-chip start (the uio level in the two-copy view is D's output where D drives the pad, the host's 0 elsewhere)
// is checked on the two start simulations by docs/plans/w7-f5/raw/files/startcmp.py, not assumed. Included into the
// chip view like every property file; no assertion. The cover jobs give the traces that test/formal/load_compare/run_load_compare.sh compares with an Icarus
// load of the product chip with the IHP SRAM models.
`ifdef FORMAL
// no property here reads the recorder, so prep would remove the recorder SRAM before the start simulation and the load
// comparison's start-sim case would find its words missing (run w7f5-d8; as props/wrap.svh, W7-F2 round 2): a keep wire
// on the macro's read data (A_DOUT of rec_sram, net _7720 on pin 4d5de8f5, chip sha256 6853e64e...) keeps it; no
// assume, no assertion
(* keep *) wire [15:0] w7f5_rec_keep = _7720[15:0];
`ifdef COVER_JOB
always @(*) cover ($initstate && \u_reset_sync$rs_sync );  // @COVER-POSTLOAD_F5_D
always @(*) cover ($initstate && \u_reset_sync$rs_sync );  // @COVER-POSTLOAD_F5_S
always @(*) cover ($initstate && \u_reset_sync$rs_sync );  // @COVER-POSTLOAD_F5KB_D
always @(*) cover ($initstate && \u_reset_sync$rs_sync );  // @COVER-POSTLOAD_F5KB_S
always @(*) cover (\u_boundary$core0_run == 2'd2 && \u_boundary$core0_oe [0]);  // @COVER-F5_LOAD_RUN (core0 runs its program: SETX done)
`endif
`endif
