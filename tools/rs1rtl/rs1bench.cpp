// tools/rs1rtl/rs1bench.cpp (W7-A6, role 乙, 2026-12-06): the Verilator bench of the RS-1 RTL runner. Contract:
// docs/plans/w7-a6/README.md §design D.1, D.2, D.4. Built by tools/rs1rtl/build.sh with the flat module
// protoemu_boundary (tools/rs1rtl/gen/rs1vgen.exe) and the IHP macro models (-DFUNCTIONAL).
//
//   rs1bench --names            resolve every name the bench reads; "NAME width W" or "NAME MISSING" per name, last
//                               line "RS1BENCH NAMES OK <n>" (exit 0) or "RS1BENCH NAMES MISSING <k>" (exit 1)
//   rs1bench JOBS               run every job of JOBS (or standard input with "-"), results on standard output
//
// The model is built once and settled at power-up (every variable 0); each job runs in a forked child of that
// state, so no state passes between jobs. JOBS, one record per line ('#' comments):
//   job ID N [pads] [ext] [watch] [autoclear]   start a job of N cycles (cycle 0 = R, after three reset rows);
//                                   autoclear: a clear-latch OP (type 2, addr 0x301) in every cycle without an op
//                                   record in which chip_latch_kind != 0 before the edge (README D.4 pass 2)
//   op C T A D                      an OP in cycle C: type T, addr A, data D (decimal)
//   free C BITS                     the free pad levels from cycle C on (13 bits, bit i = external input i)
//   vp PAD A B OP                   V-domain perturbation of input PAD on cycles A..B (OP 0 set0, 1 set1, 2 inv)
//   pp PAD A B OP                   the same on the PAD LEVEL of cycles A..B (pad domain; planted runners only)
//   end                             run the job
// Per cycle c: V(c) = 0 for c < 2, else padS(c-2); vp applied to V(c); M(c) = V(c) AND NOT (mask << 5) on `ext`;
// the OP of c on op_*; settle; pre-edge reads; padS(c) = uio_oe ? uio_out : free on uio, free on ui_in[4:0], pp
// applied; clock 1, settle, post-edge reads; clock 0, settle.
// Output per job (changes only, every record cycle-stamped):
//   @job ID
//   lat C OUT OE OD        core0_out, core0_oe, core0_cfg_0x12 as held in cycle C (at C = 0 and at every change)
//   h C B                  core0_halted (P1 monitor) in cycle C
//   pad C BITS             (pads) padS(C)
//   ext C BITS             (ext) the M applied on `ext` in cycle C
//   oe C BITS              uio_oe in cycle C
//   d C N                  N divergence events in cycle C (chip_divcnt after edge C minus before it; after it when
//                          an OP of class 9 is in C); "d C sat" once, in the first cycle with the counter at 255
//                          before or after the edge without a clear (no d record without a clear after it)
//   lw C KIND VPIN EXP OBS ERR CODE LCYC   the latch after edge C when chip_tp0 = 1 after that edge
//   w C NAME VALUE         (watch) an observation-path register (isa 8.16.2 item 2) as held in cycle C
//   hop C T A D            (watch) the OP on the boundary's OP inputs in cycle C (op_valid = 1; op_type, op_addr,
//                          op_data), read from those inputs after every OP source of the bench (script, autoclear,
//                          planted writes) has set them and before the edge (W7-A6b; README D.2)
//   x NAME VALUE           final values (after the last edge)
//   mopend N C             (W7-A6d) printed by the simulation itself, not by this code: the OP monitor's closing record
//                          (tools/rs1rtl/opmon.v), from the model's final step, which the bench runs after the x records
//   @end ID   |   @error ID MESSAGE
// Planted bench defects (tests only, environment RS1BENCH_BAD): no-perturb (vp ignored), v-lag (V(c) = padS(c-3)),
// no-mask (M = V), d-zero (no d records), no-autoclear (the autoclear flag ignored), item2-write (in watch jobs a
// host write of core0's VPIN_IN 40 cycles after core0 first runs: a program run that breaks isa 8.16.2 item 2),
// el-chg / el-same (W7-A6b; role 丁's plants R10a / R10b of docs/plans/w7-e2: in watch jobs a host write of core0's
// SHADOW_EL, address 0x019, 40 cycles after core0 first runs, with bit 0 inverted / with the value it holds),
// no-hop (W7-A6b: no hop records), hop-forge (W7-A6c; role 丁's W7-E3 plant B-forge: el-same's write of SHADOW_EL with
// the value it holds, 40 cycles after core0 first runs, and no hop record for that OP; every other record as usual).
// W7-A6d (role 丁's W7-E3 round 3; docs/plans/w7-a6d/README.md): mop-hide-last (role 丁's M-hide: in watch jobs a
// held-value write of SHADOW_EL in the job's last cycle (when the script has no OP there), no hop record, and the OP
// monitor's record of that OP dropped from the output: the forged OP is the last monitor record, so the numbering
// keeps no gap), hop-dup (role 丁's M-hdup: in watch jobs the first scripted OP's hop record printed twice), no-final
// (the simulation's closing step is not run, so the OP monitor prints no closing record).
#include <fcntl.h>
#include <sys/wait.h>
#include <unistd.h>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <memory>
#include <string>
#include <vector>

#include "Vprotoemu_boundary.h"
#include "verilated.h"
#include "verilated_vpi.h"

static VerilatedContext* ctx;
static Vprotoemu_boundary* top;
static std::string bad;

struct H {
  const char* name;
  vpiHandle h;
  int width;
};

static const char* kLat[] = {"core0_out", "core0_oe", "core0_cfg_0x12"};
static const char* kMisc[] = {"core0_halted", "chip_divcnt", "chip_tp0", "core0_mode"};
static const char* kLatch[] = {"chip_latch_kind", "chip_latch_vpin", "chip_latch_expected", "chip_latch_observed",
                               "chip_latch_err", "chip_latch_code", "chip_latch_cycle"};
static const char* kWatch[] = {"core0_cfg_0x06", "core0_cfg_0x11", "core0_cfg_0x18", "core0_cfg_0x19",
                               "chip_osel_uio_0", "chip_osel_uio_1", "chip_osel_uio_2", "chip_osel_uio_3",
                               "chip_osel_uio_4", "chip_osel_uio_5", "chip_osel_uio_6", "chip_osel_uio_7",
                               "chip_osel_uo_0", "chip_osel_uo_1", "chip_osel_uo_2", "chip_osel_uo_3",
                               "chip_osel_uo_4", "chip_osel_uo_5", "chip_osel_uo_6", "chip_listen_en"};

static std::vector<H> lat, misc, latch, watch;

static void settle() {
  top->eval();
  for (int g = 0; g < 1000 && top->eventsPending() && top->nextTimeSlot() <= ctx->time(); ++g) top->eval();
  if (ctx->gotFinish()) {
    std::fprintf(stderr, "RS1BENCH ERROR the model called $finish\n");
    std::exit(3);
  }
  ctx->timeInc(1);
}

static uint64_t get(const H& x) {
  s_vpi_value v;
  v.format = vpiVectorVal;
  vpi_get_value(x.h, &v);
  uint64_t r = (uint64_t)(uint32_t)v.value.vector[0].aval;
  if (x.width > 32) r |= ((uint64_t)(uint32_t)v.value.vector[1].aval) << 32;
  if (x.width < 64) r &= (((uint64_t)1) << x.width) - 1;
  return r;
}

static bool resolve(const char* const* names, size_t n, std::vector<H>& out, bool print) {
  bool ok = true;
  for (size_t i = 0; i < n; ++i) {
    std::string full = std::string("TOP.protoemu_boundary.") + names[i];
    vpiHandle h = vpi_handle_by_name(const_cast<PLI_BYTE8*>(full.c_str()), nullptr);
    int w = h ? vpi_get(vpiSize, h) : 0;
    if (print) {
      if (h) std::printf("%s width %d\n", names[i], w);
      else std::printf("%s MISSING\n", names[i]);
    }
    if (!h) ok = false;
    out.push_back({names[i], h, w});
  }
  return ok;
}

struct Pert {
  int pad, a, b, op;
};

struct Job {
  std::string id;
  long n = 0;
  bool pads = false, ext = false, watch = false, autoclear = false;
  std::map<long, std::vector<long>> ops;   // cycle -> {type, addr, data}
  std::vector<std::pair<long, uint32_t>> free;  // (cycle, bits)
  std::vector<Pert> vp, pp;
};

static uint32_t apply_pert(const std::vector<Pert>& ps, long c, uint32_t x) {
  for (const Pert& p : ps) {
    if (c < p.a || c > p.b) continue;
    uint32_t bit = 1u << p.pad;
    if (p.op == 0) x &= ~bit;
    else if (p.op == 1) x |= bit;
    else x ^= bit;
  }
  return x;
}

static void run_job(const Job& j) {
  std::printf("@job %s\n", j.id.c_str());
  // reset rows: rst_sync_n 1 -> 0 with the clock low (the asynchronous reset), then three rows held in reset
  top->clock = 0;
  top->rst_sync_n = 1;
  settle();
  top->rst_sync_n = 0;
  settle();
  for (int r = 0; r < 3; ++r) {
    top->ext = 0;
    top->op_valid = 0;
    top->op_type = 0;
    top->op_addr = 0;
    top->op_data = 0;
    settle();
    top->clock = 1;
    settle();
    top->clock = 0;
    settle();
  }
  top->rst_sync_n = 1;
  std::vector<uint32_t> padS((size_t)j.n, 0);
  size_t fi = 0;
  uint32_t freelvl = 0;
  int64_t l_lat[3] = {-1, -1, -1}, l_h = -1, l_pad = -1, l_ext = -1, l_oe = -1;
  std::vector<int64_t> l_w(watch.size(), -1);
  bool sat = false, noauto = bad == "no-autoclear", item2 = bad == "item2-write";
  bool elchg = bad == "el-chg", elsame = bad == "el-same", nohop = bad == "no-hop", hopforge = bad == "hop-forge";
  bool hidelast = bad == "mop-hide-last", hopdup = bad == "hop-dup", hopduped = false;
  long run0 = -1;
  bool vlag = bad == "v-lag", nomask = bad == "no-mask", noperturb = bad == "no-perturb", dzero = bad == "d-zero";
  for (long c = 0; c < j.n; ++c) {
    while (fi < j.free.size() && j.free[fi].first <= c) freelvl = j.free[fi++].second & 0x1FFF;
    long back = vlag ? 3 : 2;
    uint32_t v = c < back ? 0 : padS[(size_t)(c - back)];
    if (!noperturb) v = apply_pert(j.vp, c, v);
    uint32_t mask = top->mask & 0xFF;
    uint32_t m = nomask ? v : (v & ~(mask << 5)) & 0x1FFF;
    top->ext = m;
    auto it = j.ops.find(c);
    bool clear = false, forged = false, mute = false;
    if (it != j.ops.end()) {
      top->op_valid = 1;
      top->op_type = (uint32_t)it->second[0];
      top->op_addr = (uint32_t)it->second[1];
      top->op_data = (uint32_t)it->second[2];
      clear = it->second[0] == 2 && it->second[1] == 0x301;
    } else if (item2 && j.watch && run0 >= 0 && c == run0 + 40) {
      // planted (tests only): a host write of core0's VPIN_IN (0x11) while core0 runs, which isa 8.16.2 item 2
      // forbids; INSEL0 moved to another legal code (0 <-> 1)
      uint32_t vin = (uint32_t)get(watch[1]) & 0xFFFF;
      top->op_valid = 1;
      top->op_type = 1;
      top->op_addr = 0x011;
      top->op_data = (vin & ~0xFu) | ((vin & 0xFu) == 0 ? 1u : 0u);
    } else if ((elchg || elsame || hopforge) && j.watch && run0 >= 0 && c == run0 + 40) {
      // planted (tests only, W7-A6b): a host write of core0's SHADOW_EL (0x019) while core0 runs, which isa 8.16.2
      // item 2 forbids whatever the value; el-chg writes bit 0 inverted, el-same the value the register holds
      uint32_t el = (uint32_t)get(watch[3]) & 0xFFFF;
      top->op_valid = 1;
      top->op_type = 1;
      top->op_addr = 0x019;
      top->op_data = elchg ? (el ^ 1u) : el;
      forged = hopforge;  // planted (tests only, W7-A6c): this OP is applied and not recorded
    } else if (hidelast && j.watch && c == j.n - 1) {
      // planted (tests only, W7-A6d; role 丁's M-hide): a held-value write of SHADOW_EL in the last cycle, not
      // recorded, and the OP monitor's record of it dropped (standard output muted at that rising edge)
      uint32_t el = (uint32_t)get(watch[3]) & 0xFFFF;
      top->op_valid = 1;
      top->op_type = 1;
      top->op_addr = 0x019;
      top->op_data = el;
      forged = true;
      mute = true;
    } else if (j.autoclear && !noauto && get(latch[0]) != 0) {
      // autoclear (pass 2, README D.4): a clear-latch OP in every cycle without a scripted OP in which the latch
      // holds a report, so the highest-priority report of every report cycle is latched and the counter restarts
      top->op_valid = 1;
      top->op_type = 2;
      top->op_addr = 0x301;
      top->op_data = 0;
      clear = true;
    } else {
      top->op_valid = 0;
      top->op_type = 0;
      top->op_addr = 0;
      top->op_data = 0;
    }
    if (j.watch && !nohop && !forged && top->op_valid) {
      std::printf("hop %ld %u %u %u\n", c, (unsigned)top->op_type, (unsigned)top->op_addr, (unsigned)top->op_data);
      if (hopdup && !hopduped && it != j.ops.end()) {
        // planted (tests only, W7-A6d; role 丁's M-hdup): the first scripted OP's record printed twice
        std::printf("hop %ld %u %u %u\n", c, (unsigned)top->op_type, (unsigned)top->op_addr, (unsigned)top->op_data);
        hopduped = true;
      }
    }
    settle();
    for (int k = 0; k < 3; ++k) {
      int64_t x = (int64_t)get(lat[(size_t)k]);
      if (x != l_lat[k]) {
        std::printf("lat %ld %lld %lld %lld\n", c, (long long)get(lat[0]), (long long)get(lat[1]), (long long)get(lat[2]));
        for (int q = 0; q < 3; ++q) l_lat[q] = (int64_t)get(lat[(size_t)q]);
        break;
      }
    }
    int64_t hv = (int64_t)get(misc[0]);
    if (hv != l_h) { std::printf("h %ld %lld\n", c, (long long)hv); l_h = hv; }
    if (hv == 0 && run0 < 0) run0 = c;
    if (j.watch)
      for (size_t k = 0; k < watch.size(); ++k) {
        int64_t x = (int64_t)get(watch[k]);
        if (x != l_w[k]) { std::printf("w %ld %s %lld\n", c, watch[k].name, (long long)x); l_w[k] = x; }
      }
    uint32_t oe = top->uio_oe & 0xFF, out = top->uio_out & 0xFF;
    if ((int64_t)oe != l_oe) { std::printf("oe %ld %u\n", c, oe); l_oe = oe; }
    if (j.ext && (int64_t)m != l_ext) { std::printf("ext %ld %u\n", c, m); l_ext = m; }
    uint32_t uio_free = (freelvl >> 5) & 0xFF;
    uint32_t uio = ((oe & out) | (~oe & uio_free)) & 0xFF;
    uint32_t p = (freelvl & 0x1F) | (uio << 5);
    p = apply_pert(j.pp, c, p);
    padS[(size_t)c] = p;
    if (j.pads && (int64_t)p != l_pad) { std::printf("pad %ld %u\n", c, p); l_pad = p; }
    uint64_t d0 = get(misc[1]);
    int saved = -1;
    if (mute) {
      // planted (mop-hide-last): what the simulation prints at this rising edge goes to /dev/null
      std::fflush(stdout);
      saved = dup(1);
      int dn = open("/dev/null", O_WRONLY);
      if (saved < 0 || dn < 0 || dup2(dn, 1) < 0) _exit(4);
      close(dn);
    }
    top->clock = 1;
    settle();
    if (saved >= 0) {
      std::fflush(stdout);
      dup2(saved, 1);
      close(saved);
    }
    uint64_t d1 = get(misc[1]);
    if (!dzero) {
      if (clear) {
        if (d1) std::printf("d %ld %llu\n", c, (unsigned long long)d1);
      } else if (d0 == 255 || d1 == 255 || sat) {
        // the counter is saturated (at 255 before or after the edge: the count of this cycle and of every later
        // cycle of this pass is not observable); one record, then none
        if (!sat) std::printf("d %ld sat\n", c);
        sat = true;
      } else if (d1 != d0) {
        std::printf("d %ld %lld\n", c, (long long)d1 - (long long)d0);
      }
    }
    if (get(misc[2]))
      std::printf("lw %ld %llu %llu %llu %llu %llu %llu %llu\n", c, (unsigned long long)get(latch[0]),
                  (unsigned long long)get(latch[1]), (unsigned long long)get(latch[2]), (unsigned long long)get(latch[3]),
                  (unsigned long long)get(latch[4]), (unsigned long long)get(latch[5]), (unsigned long long)get(latch[6]));
    top->clock = 0;
    settle();
  }
  for (const H& x : latch) std::printf("x %s %llu\n", x.name, (unsigned long long)get(x));
  std::printf("x chip_divcnt %llu\n", (unsigned long long)get(misc[1]));
  std::printf("x core0_mode %llu\n", (unsigned long long)get(misc[3]));
  // the simulation's closing step (W7-A6d): runs the design's final blocks, so the OP monitor prints its closing
  // record; the job's process ends after this job
  if (bad != "no-final") top->final();
  std::printf("@end %s\n", j.id.c_str());
}

static std::vector<std::string> words(const std::string& line) {
  std::vector<std::string> w;
  std::string cur;
  for (char ch : line) {
    if (ch == '#') break;
    if (ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n') {
      if (!cur.empty()) w.push_back(cur);
      cur.clear();
    } else cur += ch;
  }
  if (!cur.empty()) w.push_back(cur);
  return w;
}

static long num(const std::string& s, bool* ok) {
  char* e = nullptr;
  long x = std::strtol(s.c_str(), &e, 10);
  if (s.empty() || *e) *ok = false;
  return x;
}

int main(int argc, char** argv) {
  if (const char* b = std::getenv("RS1BENCH_BAD")) bad = b;
  if (argc != 2) {
    std::fprintf(stderr, "usage: rs1bench --names | rs1bench JOBS|-\n");
    return 2;
  }
  auto ctxp = std::make_unique<VerilatedContext>();
  ctx = ctxp.get();
  ctx->randReset(0);
  const char* vargs[] = {"rs1bench", "+verilator+rand+reset+0"};
  ctx->commandArgs(2, vargs);
  auto topp = std::make_unique<Vprotoemu_boundary>(ctx);
  top = topp.get();
  top->clock = 0;
  top->rst_sync_n = 0;
  top->ext = 0;
  top->op_valid = 0;
  top->op_type = 0;
  top->op_addr = 0;
  top->op_data = 0;
  settle();
  bool names = !std::strcmp(argv[1], "--names");
  bool ok = resolve(kLat, 3, lat, names);
  ok = resolve(kMisc, 4, misc, names) && ok;
  ok = resolve(kLatch, 7, latch, names) && ok;
  ok = resolve(kWatch, sizeof kWatch / sizeof kWatch[0], watch, names) && ok;
  if (names) {
    size_t n = lat.size() + misc.size() + latch.size() + watch.size(), k = 0;
    for (auto* v : {&lat, &misc, &latch, &watch})
      for (const H& x : *v) k += x.h == nullptr;
    if (k) { std::printf("RS1BENCH NAMES MISSING %zu\n", k); return 1; }
    std::printf("RS1BENCH NAMES OK %zu\n", n);
    return 0;
  }
  if (!ok) {
    std::fprintf(stderr, "RS1BENCH ERROR a name does not resolve (run --names)\n");
    return 2;
  }
  FILE* in = !std::strcmp(argv[1], "-") ? stdin : std::fopen(argv[1], "r");
  if (!in) {
    std::fprintf(stderr, "RS1BENCH ERROR cannot read %s\n", argv[1]);
    return 2;
  }
  char buf[4096];
  Job j;
  bool injob = false;
  long lineno = 0;
  while (std::fgets(buf, sizeof buf, in)) {
    ++lineno;
    std::vector<std::string> w = words(buf);
    if (w.empty()) continue;
    bool ok2 = true;
    if (w[0] == "job" && w.size() >= 3 && !injob) {
      j = Job();
      j.id = w[1];
      j.n = num(w[2], &ok2);
      for (size_t i = 3; i < w.size(); ++i) {
        if (w[i] == "pads") j.pads = true;
        else if (w[i] == "ext") j.ext = true;
        else if (w[i] == "watch") j.watch = true;
        else if (w[i] == "autoclear") j.autoclear = true;
        else ok2 = false;
      }
      injob = true;
    } else if (w[0] == "op" && w.size() == 5 && injob) {
      long c = num(w[1], &ok2);
      if (j.ops.count(c)) ok2 = false;
      j.ops[c] = {num(w[2], &ok2), num(w[3], &ok2), num(w[4], &ok2)};
    } else if (w[0] == "free" && w.size() == 3 && injob) {
      j.free.push_back({num(w[1], &ok2), (uint32_t)num(w[2], &ok2)});
    } else if ((w[0] == "vp" || w[0] == "pp") && w.size() == 5 && injob) {
      Pert p{(int)num(w[1], &ok2), (int)num(w[2], &ok2), (int)num(w[3], &ok2), (int)num(w[4], &ok2)};
      if (p.pad < 0 || p.pad > 12 || p.op < 0 || p.op > 2 || p.a > p.b) ok2 = false;
      (w[0] == "vp" ? j.vp : j.pp).push_back(p);
    } else if (w[0] == "end" && injob) {
      injob = false;
      std::fflush(stdout);
      pid_t pid = fork();
      if (pid < 0) {
        std::printf("@error %s fork failed\n", j.id.c_str());
        continue;
      }
      if (pid == 0) {
        run_job(j);
        std::fflush(stdout);
        _exit(0);
      }
      int st = 0;
      waitpid(pid, &st, 0);
      if (!WIFEXITED(st) || WEXITSTATUS(st) != 0) {
        std::printf("\n@error %s the job's process ended with status %d\n", j.id.c_str(), st);
        std::fflush(stdout);
      }
    } else {
      ok2 = false;
    }
    if (!ok2) {
      std::fprintf(stderr, "RS1BENCH ERROR line %ld: cannot read %s", lineno, buf);
      return 2;
    }
  }
  if (injob) {
    std::fprintf(stderr, "RS1BENCH ERROR a job without end\n");
    return 2;
  }
  return 0;
}
