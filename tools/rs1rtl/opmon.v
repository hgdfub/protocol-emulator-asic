// tools/rs1rtl/opmon.v (W7-A6c, role 乙, 2026-12-08; role 丁's W7-E3 F2; docs/plans/w7-a6c/README.md §F2): the RTL-side
// OP monitor of the RS-1 RTL bench. tools/rs1rtl/build.sh instantiates it inside module protoemu_boundary (one line
// before that module's endmodule, in a copy of the design file), connected to the boundary's own input nets clock,
// rst_sync_n, op_valid, op_type, op_addr, op_data. At every rising edge of clock with rst_sync_n = 1 it counts the cycle
// (0 at the first edge after the reset rows, as the bench's cycle C) and, when op_valid = 1, prints from the simulation
// itself (not from the bench's code)
//   mop C T A D K
// C the cycle, T A D the OP's type, address and data as the RTL samples them at that edge (isa A.8: the OP of cycle C
// takes effect from C+1), K the number of OPs seen since the reset (1, 2, ...). The runner compares these records with
// the script and with the bench's hop records (tools/rs1rtl/rs1rtl.py op_violations).
// W7-A6d (2026-12-09; role 丁's W7-E3 round 3 F7): at the end of the simulation (its final step, which the bench runs
// at the end of every job) it prints the closing record
//   mopend N C
// N the number of OPs it saw since the reset, C the number of cycles it counted; the runner requires exactly one, with
// N equal to the number of mop records it read and C equal to the job's cycles, so a dropped record is seen even when
// it is the last one.
module rs1_opmon (
  input wire clock,
  input wire rst_sync_n,
  input wire op_valid,
  input wire [2:0] op_type,
  input wire [9:0] op_addr,
  input wire [15:0] op_data
);
  reg [31:0] cyc;
  reg [31:0] nop;
  always @(posedge clock) begin
    if (!rst_sync_n) begin
      cyc <= 32'd0;
      nop <= 32'd0;
    end else begin
      if (op_valid) begin
        $display("mop %0d %0d %0d %0d %0d", cyc, op_type, op_addr, op_data, nop + 32'd1);
        nop <= nop + 32'd1;
      end
      cyc <= cyc + 32'd1;
    end
  end
  final begin
    $display("mopend %0d %0d", nop, cyc);
  end
endmodule
