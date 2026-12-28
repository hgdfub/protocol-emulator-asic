// tools/lockstep/verilator/bench/bench.cpp (W4-J, role 乙, 2026-11-22): the bench of the Verilator side of the lockstep
// harness. Contract: tools/lockstep/README.md H.11, docs/plans/w4-j/README.md 1 and 4. Built by
// tools/lockstep/verilator/build.sh with a flat module protoemu_boundary (ports clock, rst_sync_n, ext, op_valid,
// op_type, op_addr, op_data) and the IHP models.
//
// Protocol (lockstep.exe's Lockstep_verilator.Vl_side is the only client): requests on standard input, one per line;
// every reply is one line on the protocol channel (the original standard output; the process's standard output is
// redirected to standard error at start, so that the models' $display text never mixes into replies).
//   (start)              -> READY
//   N NAME               -> W WIDTH | W -           register a scalar slot (VPI TOP.protoemu_boundary.NAME)
//   Y NAME               -> W WIDTH SIZE | W -      register a memory slot (an unpacked array; SIZE words)
//   A FIRST K=V K=V ...  -> P v0 v1 ...             FIRST 1: rst_sync_n 1 then 0 with the clock low (a settle
//                                                   after each); then the inputs K = V (decimal), settle; the value
//                                                   of every slot in slot order (hex, "-" for a memory slot)
//   C                    -> Q v0 v1 ...             clock 1, settle, the values; then clock 0 and settle
//   G SLOT               -> V HEX                   the current value of a scalar slot
//   M SLOT ADDR          -> V HEX | V -             one word of a memory slot
//   F SLOT ADDR VALUE    -> K                       write a memory word (VPI)
//   S SLOT VALUE         -> K                       write a scalar (VPI)
//   T                    -> K                       settle (after writes)
//   X                    -> (exit 0)                also on end of input
// Any malformed request: "E <why>" and exit 2. A model's $finish: "E ..." and exit 3; $stop ends the process as
// Verilator does.
// Values: the low 63 bits (OCaml int). Settle: eval, then the pending timed events of the current time (--timing),
// then time + 1.
// Replay (throughput, docs/plans/w4-j/README.md 9): sim --replay FILE R runs the A and C lines of FILE R times with no
// value read and prints "VL-REPLAY rows=<A lines> repeat=R cycles=<rows*R> wall_s=<s> cycles_per_s=<r>".
// Planted defects of the bench (its tests' red cases only, environment VL_BENCH_BAD): post-early (C replies with the
// values before the clock edge), no-reset (no rst_sync_n pulse), drop-op (op_* inputs ignored), die-at-5 (exit 4 at
// the sixth A request, without a reply).
// hang-at-5 (W4-J fix round, 2026-11-22, docs/plans/w4-j/README.md 13.1: the sixth A request gets no reply; the bench
// sleeps 3600 s, then exits 9).
// Power-up report (docs/plans/w4-j/README.md 13.3, the x-initial measurement): with VL_BENCH_POWERUP=NAME,NAME,... the
// bench prints on standard error "VL-BENCH POWERUP before top.clock=<v> top.rst_sync_n=<v> NAME=<hex> ..." (top.*: the
// model's top-level input variables; NAME: by VPI in TOP.protoemu_boundary) after the model is
// constructed and before it first drives an input or evaluates the model, and the same line with "ready" after its
// first drive and settle (just before READY); a NAME that VPI does not find prints NAME=?.
#include <unistd.h>

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

#include "Vprotoemu_boundary.h"
#include "verilated.h"
#include "verilated_vpi.h"

static VerilatedContext* ctx;
static Vprotoemu_boundary* top;
static FILE* po = nullptr;
static std::string bad;
static long n_apply = 0;

struct Slot {
  std::string name;
  vpiHandle h;
  int width;
  bool mem;
  int size;
};
static std::vector<Slot> slots;

static void reply(const std::string& s) {
  std::fputs(s.c_str(), po);
  std::fputc('\n', po);
  std::fflush(po);
}

[[noreturn]] static void die(int code, const std::string& why) {
  if (po) reply("E " + why);
  std::fprintf(stderr, "VL-BENCH ERROR %s\n", why.c_str());
  std::fflush(stderr);
  std::exit(code);
}

static void settle() {
  top->eval();
  for (int g = 0; g < 1000 && top->eventsPending() && top->nextTimeSlot() <= ctx->time(); ++g) top->eval();
  if (ctx->gotFinish()) die(3, "the model called $finish");
  ctx->timeInc(1);
}

static uint64_t get_value(vpiHandle h, int width) {
  s_vpi_value v;
  v.format = vpiVectorVal;
  vpi_get_value(h, &v);
  uint64_t x = (uint64_t)(uint32_t)v.value.vector[0].aval;
  if (width > 32) x |= ((uint64_t)(uint32_t)v.value.vector[1].aval) << 32;
  if (width > 0 && width < 64) x &= (((uint64_t)1) << width) - 1;
  return x & 0x7FFFFFFFFFFFFFFFULL;
}

static void put_value(vpiHandle h, uint64_t x) {
  s_vpi_value v;
  v.format = vpiIntVal;
  v.value.integer = (PLI_INT32)(uint32_t)x;
  vpi_put_value(h, &v, nullptr, vpiNoDelay);
}

static vpiHandle lookup(const std::string& name) {
  std::string full = "TOP.protoemu_boundary." + name;
  return vpi_handle_by_name(const_cast<PLI_BYTE8*>(full.c_str()), nullptr);
}

static bool set_input(const std::string& k, uint64_t v) {
  if (k == "rst_sync_n") top->rst_sync_n = v;
  else if (k == "ext") top->ext = v;
  else if (k == "op_valid" || k == "op_type" || k == "op_addr" || k == "op_data") {
    if (bad == "drop-op") return true;
    if (k == "op_valid") top->op_valid = v;
    else if (k == "op_type") top->op_type = v;
    else if (k == "op_addr") top->op_addr = v;
    else top->op_data = v;
  } else if (k == "clock") top->clock = v;
  else return false;
  return true;
}

static std::string dump(char tag) {
  std::string s(1, tag);
  char b[32];
  for (const Slot& sl : slots) {
    if (sl.mem) {
      s += " -";
    } else {
      std::snprintf(b, sizeof b, " %llx", (unsigned long long)get_value(sl.h, sl.width));
      s += b;
    }
  }
  return s;
}

static std::vector<std::string> words(const char* line) {
  std::vector<std::string> w;
  std::string cur;
  for (const char* p = line; *p; ++p) {
    if (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') {
      if (!cur.empty()) w.push_back(cur);
      cur.clear();
    } else cur += *p;
  }
  if (!cur.empty()) w.push_back(cur);
  return w;
}

static long num(const std::string& s) {
  char* e = nullptr;
  long x = std::strtol(s.c_str(), &e, 10);
  if (s.empty() || *e) die(2, "not a number: " + s);
  return x;
}

static const Slot& slot(const std::string& s) {
  long i = num(s);
  if (i < 0 || i >= (long)slots.size()) die(2, "no slot " + s);
  return slots[(size_t)i];
}

// A FIRST K=V ...: returns false on a malformed request
static void apply(const std::vector<std::string>& w) {
  if (w.size() < 2) die(2, "A needs FIRST");
  ++n_apply;
  if (bad == "hang-at-5" && n_apply == 6) {
    std::fprintf(stderr, "VL-BENCH planted defect hang-at-5: no reply to A request 6, sleeping 3600 s\n");
    std::fflush(stderr);
    sleep(3600);
    std::exit(9);
  }
  if (bad == "die-at-5" && n_apply == 6) {
    std::fprintf(stderr, "VL-BENCH planted defect die-at-5: exit 4 at A request 6\n");
    std::exit(4);
  }
  top->clock = 0;
  if (num(w[1]) == 1 && bad != "no-reset") {
    top->rst_sync_n = 1;
    settle();
    top->rst_sync_n = 0;
    settle();
  }
  for (size_t i = 2; i < w.size(); ++i) {
    size_t eq = w[i].find('=');
    if (eq == std::string::npos) die(2, "A: not K=V: " + w[i]);
    std::string k = w[i].substr(0, eq);
    long v = num(w[i].substr(eq + 1));
    if (!set_input(k, (uint64_t)v)) die(2, "A: no input port " + k);
  }
  settle();
}

static void edge_up() {
  top->clock = 1;
  settle();
}

static void edge_down() {
  top->clock = 0;
  settle();
}

static int replay(const char* file, long rep) {
  FILE* f = std::fopen(file, "r");
  if (!f) {
    std::printf("VL-REPLAY ERROR cannot open %s\n", file);
    return 2;
  }
  std::vector<std::vector<std::string>> cmds;
  char buf[1 << 16];
  long rows = 0;
  while (std::fgets(buf, sizeof buf, f)) {
    std::vector<std::string> w = words(buf);
    if (w.empty()) continue;
    if (w[0] == "A") ++rows;
    else if (w[0] != "C") continue;
    cmds.push_back(w);
  }
  std::fclose(f);
  auto t0 = std::chrono::steady_clock::now();
  for (long r = 0; r < rep; ++r)
    for (const auto& w : cmds) {
      if (w[0] == "A") apply(w);
      else {
        edge_up();
        edge_down();
      }
    }
  double dt = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
  long cyc = rows * rep;
  std::printf("VL-REPLAY rows=%ld repeat=%ld cycles=%ld wall_s=%.3f cycles_per_s=%.0f\n", rows, rep, cyc, dt,
              dt > 0 ? (double)cyc / dt : 0.0);
  std::fflush(stdout);
  top->final();
  return 0;
}

// VL_BENCH_POWERUP (docs/plans/w4-j/README.md 13.3)
static void powerup(const char* stage, const std::string& names) {
  char b[96];
  std::snprintf(b, sizeof b, "VL-BENCH POWERUP %s top.clock=%u top.rst_sync_n=%u", stage, (unsigned)top->clock,
                (unsigned)top->rst_sync_n);
  std::string s = b;
  size_t p = 0;
  while (p <= names.size()) {
    size_t q = names.find(',', p);
    if (q == std::string::npos) q = names.size();
    std::string n = names.substr(p, q - p);
    if (!n.empty()) {
      vpiHandle h = lookup(n);
      if (!h) {
        s += " " + n + "=?";
      } else {
        std::snprintf(b, sizeof b, "=%llx", (unsigned long long)get_value(h, vpi_get(vpiSize, h)));
        s += " " + n + b;
      }
    }
    p = q + 1;
  }
  std::fprintf(stderr, "%s\n", s.c_str());
  std::fflush(stderr);
}

int main(int argc, char** argv) {
  const char* rf = nullptr;
  long rep = 1;
  for (int i = 1; i < argc; ++i)
    if (!std::strcmp(argv[i], "--replay") && i + 2 < argc) {
      rf = argv[i + 1];
      rep = std::atol(argv[i + 2]);
    }
  if (const char* b = std::getenv("VL_BENCH_BAD")) bad = b;
  if (!rf) {
    int fd = dup(1);
    if (fd < 0 || dup2(2, 1) < 0) {
      std::fprintf(stderr, "VL-BENCH ERROR cannot set up the protocol channel\n");
      return 2;
    }
    po = fdopen(fd, "w");
    if (!po) return 2;
  }
  auto ctxp = std::make_unique<VerilatedContext>();
  ctx = ctxp.get();
  ctx->commandArgs(argc, argv);
  auto topp = std::make_unique<Vprotoemu_boundary>(ctx);
  top = topp.get();
  const char* pu = std::getenv("VL_BENCH_POWERUP");
  if (pu && !rf) powerup("before", pu);
  top->clock = 0;
  top->rst_sync_n = 0;
  top->ext = 0;
  top->op_valid = 0;
  top->op_type = 0;
  top->op_addr = 0;
  top->op_data = 0;
  settle();
  if (pu && !rf) powerup("ready", pu);
  if (rf) return replay(rf, rep);
  if (!bad.empty()) std::fprintf(stderr, "VL-BENCH planted defect %s\n", bad.c_str());
  reply("READY");
  static char buf[1 << 20];
  while (std::fgets(buf, sizeof buf, stdin)) {
    std::vector<std::string> w = words(buf);
    if (w.empty()) continue;
    const std::string& c = w[0];
    if (c == "N" || c == "Y") {
      if (w.size() != 2) die(2, c + " needs NAME");
      vpiHandle h = lookup(w[1]);
      if (!h) {
        reply("W -");
        continue;
      }
      Slot s{w[1], h, 0, c == "Y", 0};
      if (s.mem) {
        int k = 0;
        vpiHandle w0 = nullptr;
        for (; k < (1 << 16); ++k) {
          vpiHandle x = vpi_handle_by_index(h, k);
          if (!x) break;
          if (k == 0) w0 = x;
        }
        if (!w0) {
          reply("W -");
          continue;
        }
        s.width = vpi_get(vpiSize, w0);
        s.size = k;
        slots.push_back(s);
        reply("W " + std::to_string(s.width) + " " + std::to_string(s.size));
      } else {
        s.width = vpi_get(vpiSize, h);
        slots.push_back(s);
        reply("W " + std::to_string(s.width));
      }
    } else if (c == "A") {
      apply(w);
      reply(dump('P'));
    } else if (c == "C") {
      if (bad == "post-early") {
        std::string early = dump('Q');
        edge_up();
        edge_down();
        reply(early);
      } else {
        edge_up();
        std::string q = dump('Q');
        edge_down();
        reply(q);
      }
    } else if (c == "G") {
      if (w.size() != 2) die(2, "G needs SLOT");
      const Slot& s = slot(w[1]);
      if (s.mem) die(2, "G on a memory slot");
      char b[32];
      std::snprintf(b, sizeof b, "V %llx", (unsigned long long)get_value(s.h, s.width));
      reply(b);
    } else if (c == "M") {
      if (w.size() != 3) die(2, "M needs SLOT ADDR");
      const Slot& s = slot(w[1]);
      long a = num(w[2]);
      if (!s.mem || a < 0 || a >= s.size) {
        reply("V -");
        continue;
      }
      vpiHandle x = vpi_handle_by_index(s.h, (PLI_INT32)a);
      if (!x) {
        reply("V -");
        continue;
      }
      char b[32];
      std::snprintf(b, sizeof b, "V %llx", (unsigned long long)get_value(x, s.width));
      reply(b);
    } else if (c == "F") {
      if (w.size() != 4) die(2, "F needs SLOT ADDR VALUE");
      const Slot& s = slot(w[1]);
      long a = num(w[2]);
      if (!s.mem || a < 0 || a >= s.size) die(2, "F outside the memory");
      vpiHandle x = vpi_handle_by_index(s.h, (PLI_INT32)a);
      if (!x) die(2, "F: no word");
      put_value(x, (uint64_t)num(w[3]));
      reply("K");
    } else if (c == "S") {
      if (w.size() != 3) die(2, "S needs SLOT VALUE");
      const Slot& s = slot(w[1]);
      if (s.mem) die(2, "S on a memory slot");
      put_value(s.h, (uint64_t)num(w[2]));
      reply("K");
    } else if (c == "T") {
      settle();
      reply("K");
    } else if (c == "X") {
      break;
    } else {
      die(2, "unknown request " + c);
    }
  }
  top->final();
  return 0;
}
