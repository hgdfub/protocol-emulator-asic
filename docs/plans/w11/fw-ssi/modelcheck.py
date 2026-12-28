#!/usr/bin/env python3
"""W11-F SSI firmware: author checks on the reference model (role 午, 2026-12-21).

AUTHOR CHECKS, written by the firmware author from docs/plans/w11/judge-ssi/PROFILE.md r2 §1 (P3-P15) and from the
firmware header's own claims (fw/ssi/ssi_encoder.s); not the judge (the judge is test/judges/gd_ssi, never read here).
Runs only in the build-machine HDL image (OCaml tools). Stage an explicit commit:
  git archive C dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa test/judges/vcd1.py \
      fw/ssi docs/plans/w11/fw-ssi docs/plans/w11/judge-ssi/lists/rows.json | tar -x -C DIR
  dune build tools/modelrun/modelrun_cli.exe tools/asm/pasm.exe
  python3 docs/plans/w11/fw-ssi/modelcheck.py --build _build/default --out OUT [--stub FILE.s] [--only CASE ...]
Steps: (1) assemble fw/ssi/ssi_encoder.s and compare with the committed image fw/ssi/ssi_encoder.hex/.cfg (the plan
provider ships the committed image); (2) every row of rows.json: the provider's plan.json (docs/plans/w11/fw-ssi/
plans/ssiplan.py, run as the bench runs it) executed on tools/modelrun as PROFILE §5 says (WPROG, cfg_bursts, chip_cfg,
regs, prefill, START), the master's schedule of PROFILE §3/§4 on ui_in_0, checks below; (3) cases X1-X4 for the
header's behaviour outside the rows (extra clocks, a sequence during tm, empty FIFO, a read cut short).
--stub FILE.s replaces the program words of every plan with FILE.s assembled (red run).
Start mark: S = the START OP's cycle + LAG (62 cycles, the RTL bench's measured lag, PROFILE §8 Q-J2), so the
model sees the master at the same distance from the chip's START as the RTL bench.
Output: "PASS|FAIL case: text" per check, "RUN" and "INFO" lines, last line "SUMMARY pass=N fail=M"; exit 1 on a FAIL.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "test" / "judges"))
sys.path.insert(0, str(ROOT / "docs" / "plans" / "w11" / "fw-ssi" / "plans"))
import vcd1  # noqa: E402
import ssiplan  # noqa: E402

SRC = ROOT / "fw" / "ssi" / "ssi_encoder.s"
PROVIDER = "docs/plans/w11/fw-ssi/plans/ssiplan.py"
ROWS = ROOT / "docs" / "plans" / "w11" / "judge-ssi" / "lists" / "rows.json"
PER = 25          # ns per chip cycle (40 MHz)
T = 2000          # ns, master clock period (PROFILE P4)
H = T // 2
LAG = 62          # cycles from the START OP to the bench's start mark S (PROFILE §8 Q-J2)
QJ2_MIN = 200     # cycles: no DATA change before START + 200 (main's ruling Q-J2 (b))
TM_LO, TM_HI = 15000, 25000  # ns, PROFILE P11
DATA = "uo_out_4"
QUIET = ["uo_out_0", "uo_out_1", "uo_out_2", "uo_out_3", "uo_out_5", "uo_out_6"] + [f"uio_oe_{k}" for k in range(8)]

RESULTS = []
BUILD = OUT = None


def rec(ok, case, text):
    RESULTS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {case}: {text}", flush=True)
    return ok


def info(case, text):
    print(f"INFO {case}: {text}", flush=True)


def src_define(name):
    m = re.search(rf"^\.define\s+{name}\s+(\d+)", SRC.read_text(), re.M)
    if not m:
        raise ValueError(f"{SRC}: no .define {name}")
    return int(m.group(1))


# ---------------------------------------------------------------- assembler

def assemble(src, tag):
    d = OUT / "asm" / tag
    d.mkdir(parents=True, exist_ok=True)
    s = d / pathlib.Path(src).name
    s.write_text(pathlib.Path(src).read_text())
    r = subprocess.run([str(BUILD / "tools/asm/pasm.exe"), "--tw", "8", "--prog-depth", "256", s.name],
                       cwd=d, capture_output=True, text=True, timeout=120)
    (d / "pasm.txt").write_text(r.stdout + r.stderr)
    if r.returncode != 0:
        raise RuntimeError(f"pasm {src} rc={r.returncode}:\n{r.stdout}{r.stderr}")
    base = d / s.stem
    words, bursts = ssiplan.image(base.with_suffix(".hex"), base.with_suffix(".cfg"))
    warn = [l for l in r.stderr.splitlines() if l.strip()]
    return {"hex": base.with_suffix(".hex"), "cfg": base.with_suffix(".cfg"), "words": words, "bursts": bursts,
            "warnings": warn}


# ---------------------------------------------------------------- model bench executing a plan

class Bench:
    def __init__(self, plan, case):
        self.case = case
        self.d = OUT / "runs" / case
        self.d.mkdir(parents=True, exist_ok=True)
        self.lines = [f"period {PER}"]
        self.used = set()
        c = 256
        hexf = self.d / "prog.hex"
        hexf.write_text("".join(f"{w:04X}\n" for w in plan["words"]))
        self.lines.append(f"load {c} 0 {hexf.resolve()}")
        c += len(plan["words"])
        ops = []
        for addr, vals in plan["cfg_bursts"]:
            ops += [f"wcfg 0 {addr + i:#x} {v:#x}" for i, v in enumerate(vals)]
        for addr, vals in plan["chip_cfg"]:
            ops += [f"wcfg 3 {addr + i:#x} {v:#x}" for i, v in enumerate(vals)]
        ops += [f"wreg 0 {i} {v:#x}" for i, v in plan["regs"]]
        ops += [f"push 0 {w:#x}" for w in plan["prefill"]]
        for o in ops:
            self.lines.append(f"op {c} {o}")
            c += 1
        self.start = c
        self.lines.append(f"op {c} start 0")
        self.S = (self.start + LAG) * PER
        for at, ws in plan["pushes"]:
            for k, w in enumerate(ws):
                self.lines.append(f"op {self.start + LAG + at + k} push 0 {w:#x}")
        self.pads = [(0, "ui_in_0", 1)]

    def clock(self, seqs):
        """seqs: list of (falls, rises) lists in ns; CLOCK is high from time 0 (PROFILE §2)."""
        for falls, rises in seqs:
            for t in falls:
                self.pads.append((t, "ui_in_0", 0))
            for t in rises:
                self.pads.append((t, "ui_in_0", 1))

    def run(self, end_ns, expect_notes=()):
        """expect_notes: regexes, one per model note the case must print (in order); none by default."""
        cycles = -(-end_ns // PER)
        sp = self.d / "script.txt"
        ev = sorted(self.pads)
        if len({(t, n) for t, n, _ in ev}) != len(ev):
            raise ValueError(f"{self.case}: two pad events at one time")
        sp.write_text("\n".join(self.lines + [f"pad {t} {n} {v}" for t, n, v in ev] + [f"run {cycles}"]) + "\n")
        t0 = time.time()
        r = subprocess.run([str(BUILD / "tools/modelrun/modelrun_cli.exe"), str(sp), str(self.d / "out.vcd"),
                            "--export", str(self.d / "state.txt")], capture_output=True, text=True, timeout=1800)
        (self.d / "stderr.txt").write_text(r.stderr)
        notes = [l for l in r.stderr.splitlines() if l.strip()]
        if r.returncode != 0:
            rec(False, self.case, f"modelrun rc={r.returncode}: {(r.stderr or r.stdout)[:400]}")
            return None, None
        wave = vcd1.parse_file(str(self.d / "out.vcd"))
        st = {}
        for line in (self.d / "state.txt").read_text().splitlines():
            f = line.split()
            if len(f) == 2:
                st[f[0]] = f[1]
        print(f"RUN {self.case}: cycles={cycles} wall={time.time() - t0:.1f}s start_op_cycle={self.start} "
              f"S={self.S} notes={len(notes)} UNDERRUN={st.get('core0.UNDERRUN')} OP_REJ={st.get('OP_REJ')}",
              flush=True)
        for n in notes[:5]:
            print(f"  note: {n}", flush=True)
        ill = [st.get(f"core{k}.ILL") for k in range(3)]
        rec(all(x is not None and int(x, 16) == 0 for x in ill) and int(st.get("OP_REJ", "0x1"), 16) == 0
            and len(notes) == len(expect_notes) and all(re.search(x, n) for x, n in zip(expect_notes, notes)),
            self.case, f"hygiene: ILL = 0 on every core {ill}, OP_REJ = {st.get('OP_REJ')}, "
            f"model notes = {len(notes)} (expected {len(expect_notes)}: {list(expect_notes)})")
        quiet = [n for n in QUIET if len(wave.changes(n)) != 1 or wave.changes(n)[0][1] != 0]
        rec(not quiet, self.case, f"pads: uo_out[0-3,5,6] and every uio_oe constant 0 (PROFILE §2){': ' + str(quiet) if quiet else ''}")
        return wave, st


def schedule(S, first_ns, n_frames, pause_ns, falls=25, offset=0):
    """Frames of the PROFILE §3 schedule: F_k = F1 + (k-1) T, R_k = F_k + T/2, next F1 = R_last + pause."""
    seqs, f1 = [], S + first_ns + offset
    for _ in range(n_frames):
        fl = [f1 + k * T for k in range(falls)]
        rs = [f + H for f in fl]
        seqs.append((fl, rs))
        f1 = rs[-1] + (pause_ns or 0)
    return seqs


def data_changes(wave):
    return wave.changes(DATA)[1:]


def bits_of(p):
    return [(p >> (24 - k)) & 1 for k in range(1, 25)]


def samples(wave, falls):
    return [wave.value_at(DATA, t) for t in falls]


def word_of(bits):
    w = 0
    for b in bits:
        w = (w << 1) | b
    return w


# ---------------------------------------------------------------- PROFILE §1 checks of a read

def check_power_up(case, wave, b, f1_first):
    ch0 = wave.changes(DATA)[0]
    pre = [c for c in data_changes(wave) if c[0] < f1_first]
    t_min = (b.start + QJ2_MIN) * PER
    ok = ch0 == (0, 0) and len(pre) == 1 and pre[0][1] == 1 and pre[0][0] >= t_min
    first = pre[0][0] if pre else None
    rec(ok, case, f"P15 + Q-J2: DATA 0 at edge 0, one change 0 -> 1 before the first F1, not before START + "
        f"{QJ2_MIN} cycles ({t_min} ns): changes {pre[:3]}"
        + (f" (START + {(first - b.start * PER) // PER} cycles, S + {first - b.S} ns)" if first is not None else ""))


def check_read(case, wave, falls, rises, p, nxt):
    """One read of 25 falls / 25 rises sending position p; nxt = the next F1 or the run end."""
    F, R = falls, rises
    ch = [c for c in data_changes(wave) if F[0] <= c[0] < nxt]
    bits = bits_of(p)
    rec(wave.value_at(DATA, F[0]) == 1 and not [c for c in ch if c[0] < R[0]], case,
        f"P7: DATA 1 at F1 and no change in [F1, R1)")
    inframe = [c for c in ch if R[0] <= c[0] < R[24] + H]
    per_k, outside = {}, []
    for t, v in inframe:
        k = [k for k in range(25) if R[k] <= t < R[k] + H]
        if k:
            per_k.setdefault(k[0], []).append((t, v))
        else:
            outside.append((t, v))
    early = [c for c in ch if c[0] < R[0]]
    rec(not outside and not early and all(len(v) <= 1 for v in per_k.values()), case,
        f"P8: every DATA change in some [R_k, R_k + T/2), at most one per window: outside {outside[:3]}, "
        f"windows with 2+ {[k + 1 for k, v in per_k.items() if len(v) > 1]}")
    got = [wave.value_at(DATA, F[k]) for k in range(1, 25)]
    pre = [wave.value_at(DATA, F[k] - 1) for k in range(1, 25)]
    rec(got == bits and pre == bits, case, f"P3/P9: DATA at F_(k+1) (and 1 ns before) = bit k of {p:06X}, MSB first: "
        f"got {word_of(got):06X}" + ("" if pre == bits else f", 1 ns before {word_of(pre):06X}"))
    if bits[0] == 0 and 0 in per_k:
        info(case, f"MSB change at R1 + {per_k[0][0][0] - R[0]} ns (T/2 = {H} ns)")
    w25 = per_k.get(24, [])
    lsb = bits[-1]
    rec(wave.value_at(DATA, R[24] + H) == 0 and len(w25) == lsb and all(v == 0 for _, v in w25), case,
        f"P10: DATA low after the LSB, {lsb} change(s) to 0 in (F25, R25 + T/2): {w25}"
        + (f" (R25 + {w25[0][0] - R[24]} ns)" if w25 else ""))
    post = [c for c in ch if c[0] >= R[24] + H]
    tm = post[0][0] - F[24] if post else None
    rec(len(post) == 1 and post[0][1] == 1 and TM_LO <= tm <= TM_HI, case,
        f"P11/P12: one rise after the LSB low, 15 us <= tm <= 25 us, then no change to the next F1 / run end: "
        f"changes {post[:3]}, tm = {tm} ns")
    word = word_of(samples(wave, F))
    rec(word == (1 << 24) | p, case, f"peer (author's sampler): 25 samples at the falls = {word:07X}, "
        f"expected {(1 << 24) | p:07X}")
    return tm


def row_case(name, plan, row, stub):
    b = Bench(plan, name)
    seqs = schedule(b.S, row["first_ns"], len(row["positions"]), row["pause_ns"])
    b.clock(seqs)
    end = b.S + row["end_ns"]
    wave, st = b.run(end)
    if wave is None:
        return
    rec(int(st["core0.UNDERRUN"], 16) == 0 and int(st["core0.OVERRUN"], 16) == 0, name,
        "UNDERRUN = 0 and OVERRUN = 0 (every position prefilled)")
    check_power_up(name, wave, b, seqs[0][0][0])
    tms = []
    for j, ((fl, rs), ph) in enumerate(zip(seqs, row["positions"])):
        nxt = seqs[j + 1][0][0] if j + 1 < len(seqs) else end
        tms.append(check_read(f"{name}.f{j + 1}", wave, fl, rs, int(ph, 16), nxt))
    info(name, f"starts (F1, ns after edge 0) {[s[0][0] for s in seqs]}, tm_ns {tms}")


# ---------------------------------------------------------------- X cases: behaviour stated in the firmware header

def x_plan(words, bursts, positions):
    p = ssiplan.plan("SSI-01", words, bursts)
    p["prefill"] = [w for q in positions for w in ssiplan.position_words(q)]
    p["row"] = "X"
    return p


def rise_after(wave, t0, t1):
    return [c for c in data_changes(wave) if t0 <= c[0] < t1]


def x_cases(words, bursts, tm_cyc):
    off = 7  # ns: CLOCK edges off the chip-clock grid
    lo_ns, hi_ns = tm_cyc * PER, (tm_cyc + 8) * PER
    # X1: two extra clocks (27 falls / 27 rises), then a normal read after 26 us
    p1, p2 = 0xA5A5A5, 0x3C3C3D
    b = Bench(x_plan(words, bursts, [p1, p2]), "X1-extra")
    a = schedule(b.S, 20000, 1, None, falls=27, offset=off)[0]
    f2 = a[1][-1] + 26000
    nb = ([f2 + k * T for k in range(25)], [f2 + k * T + H for k in range(25)])
    b.clock([a, nb])
    end = nb[1][-1] + 40000
    wave, st = b.run(end)
    if wave is not None:
        s = samples(wave, a[0])
        rec(word_of(s[:25]) == (1 << 24) | p1 and s[25:] == [0, 0], "X1-extra",
            f"25 samples = {(1 << 24) | p1:07X} and the 2 extra samples 0: got {word_of(s[:25]):07X} {s[25:]}")
        up = rise_after(wave, a[1][24] + H, nb[0][0])
        rec(len(up) == 1 and up[0][1] == 1 and lo_ns <= up[0][0] - a[1][-1] <= hi_ns, "X1-extra",
            f"DATA rises once, TM cycles after the last extra rise ({lo_ns}-{hi_ns} ns): {up}, "
            f"{up[0][0] - a[1][-1] if up else None} ns")
        rec(word_of(samples(wave, nb[0])) == (1 << 24) | p2, "X1-extra", f"next read = {(1 << 24) | p2:07X}: "
            f"{word_of(samples(wave, nb[0])):07X}")
    # X2: a 25-clock sequence 8 us after a read's R25 (DATA still low): 0 bits, no position taken
    p1, p2 = 0x5A5A5B, 0x123456
    b = Bench(x_plan(words, bursts, [p1, p2]), "X2-early")
    a = schedule(b.S, 20000, 1, None, offset=off)[0]
    f = a[1][-1] + 8000
    e = ([f + k * T for k in range(25)], [f + k * T + H for k in range(25)])
    f = e[1][-1] + 26000
    c = ([f + k * T for k in range(25)], [f + k * T + H for k in range(25)])
    b.clock([a, e, c])
    end = c[1][-1] + 40000
    wave, st = b.run(end)
    if wave is not None:
        rec(word_of(samples(wave, a[0])) == (1 << 24) | p1, "X2-early", "first read = p1")
        rec(samples(wave, e[0]) == [0] * 25 and not rise_after(wave, e[0][0], e[1][-1]), "X2-early",
            f"sequence during tm: 25 samples 0 and DATA unchanged through it: {word_of(samples(wave, e[0])):07X}")
        up = rise_after(wave, e[1][-1], c[0][0])
        rec(len(up) == 1 and up[0][1] == 1 and lo_ns <= up[0][0] - e[1][-1] <= hi_ns, "X2-early",
            f"DATA rises once, TM cycles after that sequence's last rise: {up}")
        rec(word_of(samples(wave, c[0])) == (1 << 24) | p2 and int(st["core0.UNDERRUN"], 16) == 0, "X2-early",
            f"next read = p2 (nothing taken by the early sequence): {word_of(samples(wave, c[0])):07X}, "
            f"UNDERRUN {st['core0.UNDERRUN']}")
    # X3: one position prefilled, two reads: the second repeats it, UNDERRUN = 1
    p1 = 0x800001
    b = Bench(x_plan(words, bursts, [p1]), "X3-empty")
    seqs = schedule(b.S, 20000, 2, 26000, offset=off)
    b.clock(seqs)
    wave, st = b.run(seqs[-1][1][-1] + 40000)
    if wave is not None:
        got = [word_of(samples(wave, s[0])) for s in seqs]
        rec(got == [(1 << 24) | p1] * 2 and int(st["core0.UNDERRUN"], 16) == 1, "X3-empty",
            f"both reads = {(1 << 24) | p1:07X} and UNDERRUN = 1: {[f'{g:07X}' for g in got]}, "
            f"UNDERRUN {st['core0.UNDERRUN']}")
    # X4: a read cut short after R10 (CLOCK stays high), then a normal read 30 us later
    p1, p2 = 0xA53A5A, 0x0F0F0F  # p1 bit 10 (p[14]) = 0, so DATA is low after R10 and the rise is visible
    b = Bench(x_plan(words, bursts, [p1, p2]), "X4-cut")
    fa = [b.S + 20000 + off + k * T for k in range(10)]
    ra = [f + H for f in fa]
    f = ra[-1] + 30000
    c = ([f + k * T for k in range(25)], [f + k * T + H for k in range(25)])
    b.clock([(fa, ra), c])
    # the cut is the WAIT's timeout path into its JMP slot: isa 5.10.6 reports that once (informational)
    wave, st = b.run(c[1][-1] + 40000, expect_notes=[r"JMP in a timeout slot"])
    if wave is not None:
        s = samples(wave, fa)
        rec(s == [1] + bits_of(p1)[:9], "X4-cut", f"first 10 samples = 1 then p1 bits 1-9: {s}")
        up = rise_after(wave, ra[-1] + H, c[0][0])
        rec(len(up) == 1 and up[0][1] == 1 and lo_ns <= up[0][0] - ra[-1] <= hi_ns, "X4-cut",
            f"DATA rises once, TM cycles after the last rise: {up}, {up[0][0] - ra[-1] if up else None} ns")
        rec(word_of(samples(wave, c[0])) == (1 << 24) | p2, "X4-cut",
            f"next read = p2: {word_of(samples(wave, c[0])):07X}")


# ---------------------------------------------------------------- main

def main():
    global BUILD, OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stub")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    BUILD, OUT = pathlib.Path(a.build).resolve(), pathlib.Path(a.out).resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    fresh = assemble(SRC, "fw")
    info("image", f"{SRC.relative_to(ROOT)}: {len(fresh['words'])} of 256 words; cfg {fresh['bursts']}; "
         f"assembler warnings {fresh['warnings']}")
    committed = (ROOT / "fw/ssi/ssi_encoder.hex", ROOT / "fw/ssi/ssi_encoder.cfg")
    same = all(c.exists() for c in committed) and committed[0].read_bytes() == fresh["hex"].read_bytes() \
        and committed[1].read_bytes() == fresh["cfg"].read_bytes()
    rec(same, "image", "committed fw/ssi/ssi_encoder.hex and .cfg = a fresh assembly of fw/ssi/ssi_encoder.s")
    words, bursts = fresh["words"], fresh["bursts"]
    if a.stub:
        words = assemble(a.stub, "stub")["words"]
        info("image", f"STUB {a.stub}: program words replaced by {[f'{w:04X}' for w in words]}")
    rows = json.loads(ROWS.read_text())["rows"]
    for name, row in rows.items():
        if a.only and name not in a.only:
            continue
        if same and not a.stub:
            pd = OUT / "plans" / name
            r = subprocess.run([sys.executable, PROVIDER, "--row", name, "--out", str(pd)], cwd=ROOT,
                               capture_output=True, text=True, timeout=60)
            ok = r.returncode == 0 and not r.stdout and (pd / "plan.json").exists()
            rec(ok, name, f"provider {PROVIDER} rc={r.returncode}, stdout {len(r.stdout)} bytes {r.stderr[:200]}")
            if not ok:
                continue
            plan = json.loads((pd / "plan.json").read_text())
        else:
            plan = ssiplan.plan(name, words, bursts)
            plan["words"] = words
        row_case(name, plan, row, a.stub)
    if not a.only or any(x.startswith("X") for x in a.only):
        x_cases(words, bursts, src_define("TM"))
    n_pass, n_fail = sum(RESULTS), len(RESULTS) - sum(RESULTS)
    print(f"SUMMARY pass={n_pass} fail={n_fail}", flush=True)
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
