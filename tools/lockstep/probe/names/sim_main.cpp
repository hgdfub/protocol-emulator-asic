// W4-A2 task 4 (b): read the named registers of the Hardcaml-generated probe_names.v from C++ every cycle.
// Build-time choice of the access path:
//   -DUSE_ROOTP  direct members of the Verilated model's root (needs --public-flat-rw, or a .vlt public_flat_rw)
//   -DUSE_VPI    VPI by hierarchical name at run time (vpi_handle_by_name; needs --vpi and public signals)
// Same stimulus and the same "D k ..." line format as bin/cyc.ml, so the dumps compare with diff.
// If a register cannot be found by name, prints "NAMES UNAVAILABLE ..." and dumps only the output o, exit 4.
#include <cstdio>
#include <cstdint>
#include <memory>
#include <string>

#include "Vprobe_names.h"
#include "verilated.h"
#ifdef USE_ROOTP
#include "Vprobe_names___024root.h"
#endif
#ifdef USE_VPI
#include "verilated_vpi.h"
#endif

int main(int argc, char** argv) {
  auto ctx = std::make_unique<VerilatedContext>();
  ctx->commandArgs(argc, argv);
  auto top = std::make_unique<Vprobe_names>(ctx.get());
  bool names_ok = true;

#ifdef USE_VPI
  const char* names[4] = {"cnt", "acc", "flag", "u_sub.sreg"};
  vpiHandle h[4];
  for (int i = 0; i < 4; ++i) {
    h[i] = nullptr;
    const std::string tries[2] = {std::string("probe_names.") + names[i], std::string("TOP.probe_names.") + names[i]};
    for (const std::string& t : tries) {
      vpiHandle x = vpi_handle_by_name(const_cast<PLI_BYTE8*>(t.c_str()), nullptr);
      std::printf("LOOKUP vpi_handle_by_name(\"%s\") -> %s\n", t.c_str(), x ? "handle" : "NULL");
      if (x && !h[i]) h[i] = x;
    }
    if (!h[i]) names_ok = false;
  }
  auto rd = [&](int i) -> unsigned {
    s_vpi_value v;
    v.format = vpiIntVal;
    vpi_get_value(h[i], &v);
    return static_cast<unsigned>(v.value.integer);
  };
#define R_CNT rd(0)
#define R_ACC rd(1)
#define R_FLAG rd(2)
#define R_SREG rd(3)
#elif defined(USE_ROOTP)
#define R_CNT static_cast<unsigned>(top->rootp->probe_names__DOT__cnt)
#define R_ACC static_cast<unsigned>(top->rootp->probe_names__DOT__acc)
#define R_FLAG static_cast<unsigned>(top->rootp->probe_names__DOT__flag)
#define R_SREG static_cast<unsigned>(top->rootp->probe_names__DOT__u_sub__DOT__sreg)
  std::printf("LOOKUP rootp members probe_names__DOT__{cnt,acc,flag} and probe_names__DOT__u_sub__DOT__sreg\n");
#else
#error "define USE_ROOTP or USE_VPI"
#endif
  if (!names_ok) std::printf("NAMES UNAVAILABLE (at least one register not found by name)\n");

  uint64_t x = 12345;
  top->clock = 0;
  top->rst_n = 1;
  top->en = 0;
  top->d = 0;
  top->eval();
  top->rst_n = 0;  // falling edge: the asynchronous reset (Cyclesim.reset on the other side)
  top->eval();
  for (int k = 0; k < 64; ++k) {
    x = (x * 1103515245ULL + 12345ULL) & 0x7FFFFFFFULL;
    const unsigned r = (k == 0 || k == 1 || k == 20 || k == 21) ? 0 : 1;
    const unsigned e = ((x >> 16) & 3) != 0 ? 1 : 0;
    const unsigned dv = (x >> 8) & 0xFF;
    top->rst_n = r;
    top->en = e;
    top->d = dv;
    top->eval();
    top->clock = 1;
    top->eval();
    if (names_ok)
      std::printf("D %d rst_n=%u en=%u d=%02x cnt=%02x acc=%02x flag=%u sreg=%02x o=%u\n", k, r, e, dv, R_CNT, R_ACC,
                  R_FLAG, R_SREG, static_cast<unsigned>(top->o));
    else
      std::printf("O %d o=%u\n", k, static_cast<unsigned>(top->o));
    top->clock = 0;
    top->eval();
  }
  top->final();
  return names_ok ? 0 : 4;
}
