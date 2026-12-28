// tools/lockstep/verilator/chip/smoke.cpp (W4-J, role 乙, 2026-11-22; docs/plans/w4-j/README.md 2 (b)): the product
// file tt/src/protoemu_chip.v under its Tiny Tapeout wrapper and the IHP models (-DFUNCTIONAL, --timing): rst_n low
// for 4 cycles, then 3000 cycles with every input 0 and ena 1. PASS iff the run does not stop and the boundary cycle
// counter core.u_boundary$chip_cycle (VPI) grows by exactly STEP (1; --bad-step K for the red test) per cycle over the
// last 1000 cycles. Last line "CHIP-SMOKE PASS ..." (exit 0) or "CHIP-SMOKE FAIL ..." (exit 1).
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>

#include "Vtt_um_hgdfub_protoemu.h"
#include "verilated.h"
#include "verilated_vpi.h"

static VerilatedContext* ctx;
static Vtt_um_hgdfub_protoemu* top;

static void settle() {
  top->eval();
  for (int g = 0; g < 1000 && top->eventsPending() && top->nextTimeSlot() <= ctx->time(); ++g) top->eval();
  if (ctx->gotFinish()) {
    std::printf("CHIP-SMOKE FAIL the model called $finish at time %llu\n", (unsigned long long)ctx->time());
    std::exit(1);
  }
  ctx->timeInc(1);
}

static void cycle() {
  top->clk = 1;
  settle();
  top->clk = 0;
  settle();
}

// walk (when the lookup by name fails): every module scope VPI shows and, in each, the variables whose name contains
// "chip_cycle"; prints them (LOOKUP-WALK lines) and returns the only one whose scope is the wrapper's instance "core"
static vpiHandle walk(vpiHandle mod, int depth, int* nmods, vpiHandle* found, int* nfound) {
  vpiHandle it = vpi_iterate(vpiModule, mod);
  if (!it) return *found;
  while (vpiHandle m = vpi_scan(it)) {
    ++*nmods;
    const char* mn = vpi_get_str(vpiFullName, m);
    std::string ms = mn ? mn : "?";
    if (*nmods <= 40) std::printf("LOOKUP-WALK module %s\n", ms.c_str());
    for (int kind : {vpiReg, vpiNet}) {
      vpiHandle vi = vpi_iterate(kind, m);
      if (!vi) continue;
      while (vpiHandle v = vpi_scan(vi)) {
        const char* vn = vpi_get_str(vpiFullName, v);
        std::string vs = vn ? vn : "?";
        if (vs.find("chip_cycle") != std::string::npos) {
          std::printf("LOOKUP-WALK var %s\n", vs.c_str());
          size_t dot = vs.rfind('.');
          if (dot != std::string::npos && dot >= 5 && vs.compare(dot - 5, 5, ".core") == 0) { *found = v; ++*nfound; }
        }
      }
    }
    if (depth < 8) walk(m, depth + 1, nmods, found, nfound);
  }
  return *found;
}

static uint64_t rd(vpiHandle h) {
  s_vpi_value v;
  v.format = vpiVectorVal;
  vpi_get_value(h, &v);
  return (uint64_t)(uint32_t)v.value.vector[0].aval;
}

int main(int argc, char** argv) {
  long step = 1;
  for (int i = 1; i < argc; ++i)
    if (!std::strcmp(argv[i], "--bad-step") && i + 1 < argc) step = std::atol(argv[++i]);
  auto ctxp = std::make_unique<VerilatedContext>();
  ctx = ctxp.get();
  ctx->commandArgs(argc, argv);
  auto topp = std::make_unique<Vtt_um_hgdfub_protoemu>(ctx);
  top = topp.get();
  top->clk = 0;
  top->rst_n = 0;
  top->ena = 1;
  top->ui_in = 0;
  top->uio_in = 0;
  settle();
  const char* name = "TOP.tt_um_hgdfub_protoemu.core.u_boundary$chip_cycle";
  vpiHandle h = vpi_handle_by_name(const_cast<PLI_BYTE8*>(name), nullptr);
  std::printf("LOOKUP %s -> %s\n", name, h ? "handle" : "NULL");
  if (!h) {
    int nmods = 0, nfound = 0;
    vpiHandle f = nullptr;
    walk(nullptr, 0, &nmods, &f, &nfound);
    std::printf("LOOKUP-WALK %d module scopes, %d candidate(s) under a scope .core\n", nmods, nfound);
    if (nfound == 1) h = f;
  }
  if (!h) {
    std::printf("CHIP-SMOKE FAIL no VPI handle for %s\n", name);
    return 1;
  }
  for (int i = 0; i < 4; ++i) cycle();
  top->rst_n = 1;
  uint64_t first = 0, prev = 0;
  long bad = 0, n = 0;
  unsigned uo_or = 0;
  for (int c = 0; c < 3000; ++c) {
    cycle();
    uint64_t x = rd(h);
    uo_or |= top->uo_out;
    if (c == 2000) first = x;
    if (c > 2000) {
      ++n;
      if (x != ((prev + step) & 0xFFFFFFFFu)) {
        if (bad < 3) std::printf("STEP cycle %d: %llu after %llu (want +%ld)\n", c, (unsigned long long)x, (unsigned long long)prev, step);
        ++bad;
      }
    }
    prev = x;
  }
  std::printf("CHIP-SMOKE INFO chip_cycle at cycle 2000 = %llu, at 2999 = %llu; uo_out OR over the run = 0x%02x\n",
              (unsigned long long)first, (unsigned long long)prev, uo_or);
  top->final();
  if (bad == 0 && n == 999) {
    std::printf("CHIP-SMOKE PASS %ld cycles checked, step %ld\n", n, step);
    return 0;
  }
  std::printf("CHIP-SMOKE FAIL %ld of %ld cycles off step %ld\n", bad, n, step);
  return 1;
}
