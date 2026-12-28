// W4-A2 task 3: C++ testbench for sram_top (the unmodified IHP 256x16 behavioural model) under Verilator.
// Modes (our own arguments; +verilator+... arguments go to Verilator's runtime):
//   (none)        functional self-check: write, read, hold (REN=0), no access (MEN=0), write-through,
//                 masked write (BM), masked write-through. Exit 0 and "SRAM SELFCHECK PASS checks=N", or exit 1
//                 with "MISMATCH ..." on the first wrong value.
//   --wrong       the same, but the first read expects a wrong value (negative control of the self-check).
//   --dly0        A_DLY tied to 0 from time 0 (the model's simulation-only check should stop the run).
//   --dly-drop N  A_DLY 1, then 0 from cycle N (the model's always @(A_DLY) check should stop the run).
//   --xprobe      no checks: print DOUT at power-up and the reads of two never-written words, as
//                 "XPROBE powerup=0x.... unwritten33=0x.... unwritten34=0x....", then a line "XPROBE8 a=v ..."
//                 with the reads of eight more never-written words (are power-up words independent?).
//   --fill SEED   (build with -DUSE_VPI --vpi --public-flat-rw only) write every memory word and the output
//                 register through VPI by name with an LCG sequence from SEED, then read four words through
//                 the port and check them ("FILL PASS" / "MISMATCH"): the harness's way to give each word its
//                 own power-up value if Verilator's --x-initial does not.
// Time: one time unit per half clock period; after every eval, events due at the current time (the
// model's `initial #0`, when built with --timing) are run before time advances.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>

#include "Vsram_top.h"
#include "verilated.h"
#ifdef USE_VPI
#include "verilated_vpi.h"
#endif

static VerilatedContext* ctx;
static Vsram_top* top;

static void settle() {
  top->eval();
  for (int guard = 0; guard < 1000 && top->eventsPending() && top->nextTimeSlot() <= ctx->time(); ++guard)
    top->eval();
  if (ctx->gotFinish()) {
    std::printf("SIM FINISHED early at time %llu (gotFinish)\n", (unsigned long long)ctx->time());
    std::fflush(stdout);
    std::exit(3);
  }
  ctx->timeInc(1);
}

// one clock cycle with the given inputs; returns DOUT after the rising edge
static unsigned cycle(int men, int wen, int ren, unsigned addr, unsigned din, unsigned bm) {
  top->men = men;
  top->wen = wen;
  top->ren = ren;
  top->addr = addr;
  top->din = din;
  top->bm = bm;
  settle();
  top->clk = 1;
  settle();
  unsigned d = top->dout;
  top->clk = 0;
  settle();
  return d;
}

int main(int argc, char** argv) {
  auto ctxp = std::make_unique<VerilatedContext>();
  ctx = ctxp.get();
  ctx->commandArgs(argc, argv);
  bool wrong = false, dly0 = false, xprobe = false;
  int drop = -1;
  long fill = -1;
  for (int i = 1; i < argc; ++i) {
    if (!std::strcmp(argv[i], "--wrong")) wrong = true;
    else if (!std::strcmp(argv[i], "--dly0")) dly0 = true;
    else if (!std::strcmp(argv[i], "--xprobe")) xprobe = true;
    else if (!std::strcmp(argv[i], "--dly-drop") && i + 1 < argc) drop = std::atoi(argv[++i]);
    else if (!std::strcmp(argv[i], "--fill") && i + 1 < argc) fill = std::atol(argv[++i]);
  }
  auto topp = std::make_unique<Vsram_top>(ctx);
  top = topp.get();
  top->clk = 0;
  top->men = 0;
  top->wen = 0;
  top->ren = 0;
  top->addr = 0;
  top->din = 0;
  top->bm = 0xFFFF;
  top->dly = dly0 ? 0 : 1;
  settle();
  unsigned powerup = top->dout;

  if (xprobe) {
    unsigned u33 = cycle(1, 0, 1, 0x33, 0, 0xFFFF);
    unsigned u34 = cycle(1, 0, 1, 0x34, 0, 0xFFFF);
    std::printf("XPROBE powerup=0x%04x unwritten33=0x%04x unwritten34=0x%04x\n", powerup, u33, u34);
    const unsigned more[8] = {0x00, 0x01, 0x02, 0x10, 0x7F, 0x80, 0xFE, 0xFF};
    std::printf("XPROBE8");
    for (unsigned a : more) std::printf(" %02x=0x%04x", a, cycle(1, 0, 1, a, 0, 0xFFFF));
    std::printf("\n");
    top->final();
    return 0;
  }

  if (fill >= 0) {
#ifdef USE_VPI
    const char* mname = "TOP.sram_top.u_sram.i_SRAM_1P_behavioral_bm_bist.memory";
    const char* rname = "TOP.sram_top.u_sram.i_SRAM_1P_behavioral_bm_bist.dr_r";
    vpiHandle mem = vpi_handle_by_name(const_cast<PLI_BYTE8*>(mname), nullptr);
    vpiHandle dr = vpi_handle_by_name(const_cast<PLI_BYTE8*>(rname), nullptr);
    std::printf("LOOKUP vpi_handle_by_name(\"%s\") -> %s\n", mname, mem ? "handle" : "NULL");
    std::printf("LOOKUP vpi_handle_by_name(\"%s\") -> %s\n", rname, dr ? "handle" : "NULL");
    if (!mem || !dr) return 4;
    unsigned long x = static_cast<unsigned long>(fill);
    unsigned want[256];
    int put = 0;
    for (int a = 0; a < 256; ++a) {
      x = (x * 1103515245UL + 12345UL) & 0x7FFFFFFFUL;
      want[a] = (x >> 8) & 0xFFFF;
      vpiHandle w = vpi_handle_by_index(mem, a);
      if (!w) continue;
      s_vpi_value v;
      v.format = vpiIntVal;
      v.value.integer = static_cast<PLI_INT32>(want[a]);
      vpi_put_value(w, &v, nullptr, vpiNoDelay);
      ++put;
    }
    s_vpi_value v;
    v.format = vpiIntVal;
    v.value.integer = 0x5A5A;
    vpi_put_value(dr, &v, nullptr, vpiNoDelay);
    top->eval();
    std::printf("FILL wrote %d words through vpi_handle_by_index; DOUT after writing dr_r = 0x%04x (want 0x5a5a)\n", put,
                static_cast<unsigned>(top->dout));
    int bad = (top->dout != 0x5A5A) || put != 256;
    const unsigned probe[4] = {0x00, 0x33, 0x80, 0xFF};
    for (unsigned a : probe) {
      unsigned got = cycle(1, 0, 1, a, 0, 0xFFFF);
      std::printf("FILL read %02x = 0x%04x (want 0x%04x)\n", a, got, want[a]);
      if (got != want[a]) {
        std::printf("MISMATCH fill word %02x\n", a);
        bad = 1;
      }
    }
    std::printf(bad ? "FILL FAIL\n" : "FILL PASS\n");
    top->final();
    return bad ? 1 : 0;
#else
    std::printf("--fill needs a build with -DUSE_VPI --vpi --public-flat-rw\n");
    return 2;
#endif
  }

  struct Step { int men, wen, ren; unsigned addr, din, bm, expect; const char* what; };
  const Step steps[] = {
      {1, 1, 0, 0x05, 0x1234, 0xFFFF, powerup, "write 5 (REN=0): DOUT holds the power-up value"},
      {1, 0, 1, 0x05, 0x0000, 0xFFFF, wrong ? 0x1235u : 0x1234u, "read 5"},
      {1, 0, 0, 0x05, 0x0000, 0xFFFF, 0x1234, "MEN=1, WEN=REN=0: DOUT holds"},
      {0, 0, 1, 0x06, 0x0000, 0xFFFF, 0x1234, "MEN=0, REN=1: no access, DOUT holds"},
      {1, 1, 1, 0x06, 0xBEEF, 0xFFFF, 0xBEEF, "write-through 6"},
      {1, 1, 0, 0x05, 0xABCD, 0x00FF, 0xBEEF, "masked write 5 (BM=00FF), REN=0: DOUT holds"},
      {1, 0, 1, 0x05, 0x0000, 0xFFFF, 0x12CD, "read 5 after the masked write"},
      {1, 0, 1, 0x06, 0x0000, 0xFFFF, 0xBEEF, "read 6"},
      {1, 1, 1, 0x06, 0x1111, 0xFF00, 0x11EF, "masked write-through 6 (BM=FF00)"},
      {1, 0, 1, 0x06, 0x0000, 0xFFFF, 0x11EF, "read 6 after the masked write-through"},
  };
  int checks = 0, i = 0;
  for (const Step& s : steps) {
    if (drop >= 0 && i == drop) {
      top->dly = 0;
      std::printf("A_DLY set to 0 before cycle %d\n", i);
    }
    unsigned got = cycle(s.men, s.wen, s.ren, s.addr, s.din, s.bm);
    ++checks;
    if (got != s.expect) {
      std::printf("MISMATCH cycle %d (%s): DOUT=0x%04x expected 0x%04x\n", i, s.what, got, s.expect);
      top->final();
      return 1;
    }
    ++i;
  }
  top->final();
  std::printf("SRAM SELFCHECK PASS checks=%d\n", checks);
  return 0;
}
