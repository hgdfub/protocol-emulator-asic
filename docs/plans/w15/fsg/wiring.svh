// F-SELF-a from reset (SPEC.md): two copies of the product chip, d (core 0 in DRIVE) and s (core 0 in SHADOW), with the
// same free pins and the same free host operations in every cycle. The runner puts the frozen file's preconditions, its
// checker instance and lemmas.svh after this text and closes the module.
module ind_top (input clk, input rst_n, input [7:0] ui_in, input [7:0] uio_in,
                input opv, input popn, input [1:0] popc, input [2:0] opt, input [9:0] opa, input [15:0] opd);
  wire [7:0] d_uo, d_uio_out, d_uio_oe, s_uo, s_uio_out, s_uio_oe;
  // both copies' uio inputs are d's pad levels: d's output where d drives the pad, else the free pin (isa 8.15.2)
  wire [7:0] level = (d_uio_oe & d_uio_out) | (~d_uio_oe & uio_in);
  // the one difference: a switch-MODE operation for core 0 (type 2, sub 5 or 6) selects DRIVE in d and SHADOW in s
  wire modeop = opt == 3'd2 && (opa == 10'd5 || opa == 10'd6);
  fsg_chip d (.c_opv(opv), .c_popn(popn), .c_popc(popc), .c_opt(opt), .c_opa(modeop ? 10'd5 : opa), .c_opd(opd),
              .clk(clk), .rst_n(rst_n), .ui_in(ui_in), .uio_in(level), .uo_out(d_uo), .uio_out(d_uio_out), .uio_oe(d_uio_oe));
  fsg_chip s (.c_opv(opv), .c_popn(popn), .c_popc(popc), .c_opt(opt), .c_opa(modeop ? 10'd6 : opa), .c_opd(opd),
              .clk(clk), .rst_n(rst_n), .ui_in(ui_in), .uio_in(level), .uo_out(s_uo), .uio_out(s_uio_out), .uio_oe(s_uio_oe));
  always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET
  wire post = 1'b1;  // the frozen text asserts and assumes from here on: every cycle, from reset
