// V-CORE environment of the bound core (W7-F1, role 壬; test/formal/README.md section 1.2). Included before the
// property file in every V-CORE job; @N@ = the job's core index. The view's inputs are free; these assumes restate what
// the boundary guarantees to a core by the specs (each with its cover, README section 6 pairing rule), only for the
// bound core n (the other cores' inputs stay free: a weaker environment than the chip's). Each can be dropped by a
// define for the assume audit (W定5 (d)).
//   @ASSUME-RESET     the trace starts in the chip reset (isa §2.17); dropped by init="FREE"
//   @ASSUME-ONE_OP    at most one OP per cycle (isa:417, isa:2228): among core n's OP inputs (write config wcfg,
//                     core control op_start/op_stop/op_step/op_reset, switch MODE op_mode, push TX, pop RX, write
//                     register op_wr) and the write-events OP (host_evt_set/clr not zero), at most one; the program
//                     write (vcore_top, outside this module) is left out, so the environment is weaker there
//   @ASSUME-OP_HALTED start, step and switch MODE reach core n only while it is HALTED (isa:421-423 rows 3-4: otherwise
//                     OP_REJ); the program write is gated in vcore_top already (row 1)
//   @ASSUME-HOST_FIFO no host push into a full TX FIFO and no host pop from an empty RX FIFO (isa:424-425 rows 5-6;
//                     A.8 rows 9-10), FIFO_DEPTH 8 (Params.w4_w5)
`ifdef FORMAL
wire [3:0] vc_ops = {3'd0, env@N@_wcfg} + {3'd0, env@N@_op_start} + {3'd0, env@N@_op_stop}
                  + {3'd0, env@N@_op_step} + {3'd0, env@N@_op_reset} + {3'd0, env@N@_op_mode} + {3'd0, env@N@_push_tx}
                  + {3'd0, env@N@_pop_rx} + {3'd0, env@N@_op_wr} + {3'd0, (host_evt_set != 0 || host_evt_clr != 0)};
`ifdef INIT_RESET
always @(*) if ($initstate) assume (!rst_sync_n);  // @ASSUME-RESET
`endif
`ifndef VC_NO_ONE_OP
always @(*) assume (vc_ops <= 4'd1);  // @ASSUME-ONE_OP
`endif
`ifndef VC_NO_OP_HALTED
always @(*) assume (u@N@_halted || !(env@N@_op_start || env@N@_op_step || env@N@_op_mode));  // @ASSUME-OP_HALTED
`endif
`ifndef VC_NO_HOST_FIFO
always @(*) assume (!(env@N@_push_tx && u@N@_fifo_tx_count == 4'd8) && !(env@N@_pop_rx && u@N@_fifo_rx_count == 4'd0));  // @ASSUME-HOST_FIFO
`endif
`ifdef COVER_JOB
`ifdef INIT_RESET
always @(*) cover (!$initstate && rst_sync_n);  // @COVER-RESET
`endif
always @(*) cover (rst_sync_n && vc_ops == 4'd1);  // @COVER-ONE_OP
always @(*) cover (rst_sync_n && u@N@_halted && env@N@_op_start);  // @COVER-OP_HALTED
always @(*) cover (rst_sync_n && env@N@_push_tx && u@N@_fifo_tx_count == 4'd7);  // @COVER-HOST_FIFO
`endif
`endif
