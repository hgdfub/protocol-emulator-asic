// W4-A2 Verilator smoke, C++ testbench for `verilator --cc --exe --build` (the shape the lockstep
// harness's Verilator side will have: C++ drives the ports cycle by cycle and checks).
// EXPECT_WRAP (default 9) is the expected wrap value; -DEXPECT_WRAP=8 is the wrong-expectation control.
// Exit 0 and "SELFCHECK PASS checks=N" only if every check held; exit 1 on the first mismatch.
#include <cstdio>
#include <memory>

#include "Vcounter.h"
#include "verilated.h"

#ifndef EXPECT_WRAP
#define EXPECT_WRAP 9
#endif

int main(int argc, char** argv) {
  auto ctx = std::make_unique<VerilatedContext>();
  ctx->commandArgs(argc, argv);
  auto top = std::make_unique<Vcounter>(ctx.get());
  // reset pulse: rst_n 1 -> 0 (asynchronous assert) -> 1, clock low throughout
  top->clk = 0;
  top->en = 0;
  top->rst_n = 1;
  top->eval();
  top->rst_n = 0;
  top->eval();
  if (top->q != 0) {
    std::printf("MISMATCH in reset: q=%d expected 0\n", top->q);
    return 1;
  }
  top->rst_n = 1;
  top->en = 1;
  top->eval();
  int expq = 0;
  int checks = 0;
  for (int i = 0; i < 40; ++i) {
    top->clk = 1;
    top->eval();
    expq = (expq == EXPECT_WRAP) ? 0 : expq + 1;
    ++checks;
    if (top->q != expq) {
      std::printf("MISMATCH cycle %d: q=%d expected %d\n", i, top->q, expq);
      top->final();
      return 1;
    }
    top->clk = 0;
    top->eval();
  }
  top->final();
  std::printf("SELFCHECK PASS checks=%d\n", checks);
  return 0;
}
