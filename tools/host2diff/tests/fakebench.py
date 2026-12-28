"""W7-D part 1 (role 乙): an offline stand-in for the cocotb bench (tools/host2diff/diff_tests.py), for the offline
tests only. A pin-level fake chip, one call per host step: it decodes CS_n / SCK / MOSI, answers MISO from a small
byte-level model of Appendix A (status byte, ACK / 00 / FF, 5A filler, READ words of a few registers, XFER counts of
empty FIFOs), and writes the same probe.txt lines as tb_diff.v (F, R, B, O, S, M; the O lines are the A.6/A.8 images
that the comparator computes, written at the frame's end with the A.8 issue cycles: the pad SCK edge of the action bit
+ 2, pops + 6; M lines: MISO 0 at every CS_n rise and reset release). The run record has the bench's run.json layout,
and the bench's rule that a scenario whose cycle budget passed is "abort" whatever the host returns (W7-D part 5).
With a SCENARIOS-min.md list the host gets the min objects (meta.scenario_list "min"). It is NOT a model of the
chip: it only lets the host code, the record format and the comparator run without a simulator. Cycle = host step
(one step per cycle)."""
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import host2diff  # noqa: E402
import scen  # noqa: E402

REGS = {0x38: 0x1234, 0x39: 0x5678, 0x3A: 0x2088, 0x3B: 0x0029, 0x41: 0xFFFF, 0x42: 0x000A, 0x43: 0x0003, 0x44: 0x0F14}


class Abort(Exception):
    pass


class FakeChip:
    """chip options (W7-D part 11, all off by default, so the default chip is the one of the earlier parts):
    regs = {ra: value} over REGS; seq = {ra: [v0, v1, ...]}: successive READs of that RA return the next value (the
    last one repeats); dyn_busy: CHIP_STAT (RA 0x31) bit 1 is BUSY in the cycle its word is served (isa:10295-10297,
    10679); tape = [words]: RDBOOT is accepted (FC 5A 5A) and returns these SRAM words (0 past the end).
    W7-D part 13: with dyn_busy the other CHIP_STAT bits come from regs / seq (before: always 0, the same when neither
    names RA 0x31); xfer_cnt = (rx_avail, tx_free): the CNT of an XFER frame outside BUSY (rx_avail 0 when rr = 3,
    tx_free 0 when tt = 3), and MISO word j < eff_rx = 0x1100 + j (before, and by default: CNT 08 or 00, words 0)"""
    def __init__(self, probe, regs=None, seq=None, dyn_busy=False, tape=None, xfer_cnt=None):
        self.probe = probe
        self.cyc = 0
        self.cs, self.sck = 1, 0
        self.release = 0
        self.fr = None
        self.regs = dict(REGS)
        self.regs.update(regs or {})
        self.seq = {k: list(v) for k, v in (seq or {}).items()}
        self.dyn_busy = dyn_busy
        self.tape = tape
        self.xfer_cnt = xfer_cnt

    def _reg(self, ra):
        if ra in self.seq:
            q = self.seq[ra]
            v = q.pop(0) if len(q) > 1 else q[0]
        else:
            v = self.regs.get(ra, 0)
        if ra == 0x31 and self.dyn_busy:
            return v | 0x0002 if self.cyc - self.release < 256 else v & ~0x0002
        return v

    def log(self, s):
        self.probe.append(s)

    def reset(self):
        self.log(f"S {self.cyc} 0")
        self.cyc += 12
        self.release = self.cyc
        self.log(f"S {self.cyc} 1")
        self.log(f"M {self.cyc} 0")
        self.cs, self.sck = 1, 0
        self.fr = None

    def _status(self):
        return 0xC0 if self.cyc - self.release < 256 else 0x80

    def _next_byte(self, mo):
        """MISO byte k = len(mo) from MOSI bytes 0..k-1 (A.3.2 dependency rule)"""
        k = len(mo)
        c = mo[0]
        p = host2diff.illegal_pos(mo, 256)
        if p is not None and k >= p + 1 and not (c == 0x05 and k < 5):
            return 0xFF
        if host2diff.xfer_form(c):
            tt, rr = (c >> 4) & 3, (c >> 2) & 3
            if k == 1:
                if self.fr["s"] & 0x40:
                    return 0x00
                if self.xfer_cnt is None:
                    return 0x08 if tt != 3 else 0x00
                return ((self.xfer_cnt[0] if rr != 3 else 0) << 4) | (self.xfer_cnt[1] if tt != 3 else 0)
            if self.xfer_cnt is None:
                return 0x00
            cnt = self.fr["miso"][1]
            eff_rx = min(mo[1] >> 4, cnt >> 4)
            j = (k - 2) // 2
            if j >= eff_rx:
                return 0x00
            return 0x11 if (k - 2) % 2 == 0 else j & 0xFF
        if c == 0x03 and self.tape is not None:     # RDBOOT of the option tape: FC 5A 5A, then words
            if k == 1:
                return 0xFC
            if k < 4:
                return 0x5A
            if (k - 4) % 2 == 0:
                a = ((mo[1] << 8) | mo[2]) + (k - 4) // 2
                self.fr["w"] = self.tape[a] if a < len(self.tape) else 0
                return self.fr["w"] >> 8
            return self.fr["w"] & 0xFF
        if k == 1 and c == 0x03:
            self.fr["refused"] = True             # RDBOOT: no BOOT tape in the stand-in (refused, A.6.14)
            return 0x00
        if k == 1:
            if self.fr["s"] & 0x40 and (0x10 <= c <= 0x53 or c == 0x06):
                self.fr["refused"] = True
                return 0x00
            return (~c) & 0xFF
        if self.fr.get("refused"):
            return 0x00
        if c == 0x02 and k >= 3:
            if (k - 3) % 2 == 0:
                self.fr["w"] = self._reg((mo[1] + (k - 3) // 2) & 0xFF)
                return self.fr["w"] >> 8
            return self.fr["w"] & 0xFF
        return 0x5A

    def tick(self, cs, sck, mosi):
        out = 0
        if self.cs == 1 and cs == 0:
            self.log(f"F {self.cyc}")
            self.fr = {"s": self._status(), "mo": [], "bits": [], "miso": [], "pos": 0, "cyc0": self.cyc, "edges": []}
            self.fr["cur"] = self.fr["s"]
        if self.fr is not None and cs == 0 and self.sck == 0 and sck == 1:
            f = self.fr
            r = f["pos"]
            bit = (f["cur"] >> (7 - r % 8)) & 1
            self.log(f"B {self.cyc} {mosi} {bit}")
            f["bits"].append(mosi)
            f["edges"].append(self.cyc)
            f["pos"] += 1
            out = bit
            if f["pos"] % 8 == 0:
                f["mo"].append(int("".join(map(str, f["bits"][-8:])), 2))
                f["miso"].append(f["cur"])
                f["cur"] = self._next_byte(f["mo"])
        if self.cs == 0 and cs == 1 and self.fr is not None:
            f = self.fr
            ops = host2diff.timed_ops(f["mo"], f["pos"], f["miso"], 256) or []
            for t, a, d, bit, extra in ops:
                self.log(f"O {f['edges'][bit] + host2diff.L_DETECT + extra} {t} {a:03x} {d:04x}")
            self.log(f"R {self.cyc}")
            self.log(f"M {self.cyc} 0")
            self.fr = None
        self.cs, self.sck = cs, sck
        self.cyc += 1
        return out


class Link:
    Abort = Abort

    def __init__(self, chip, limit):
        self.chip = chip
        self.t_ps = 25000
        self.d_spi = 8
        self.limit = limit
        self.ticks = 0
        self.dead = None

    def tick(self, cs_n, sck, mosi):
        if self.dead:
            raise Abort(self.dead)
        if self.chip.cyc > self.limit:
            self.dead = f"cycle budget passed at cycle {self.chip.cyc}"
            raise Abort(self.dead)
        self.ticks += 1
        return self.chip.tick(cs_n, sck, mosi)

    def reset(self):
        self.chip.reset()


def _frame(link, out):
    """the bench's own READ: the delays.py schedule played through the fake chip"""
    sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "test", "host"))
    import delays
    nbits = 8 * len(out)
    bits = [(out[r // 8] >> (7 - r % 8)) & 1 for r in range(nbits)]
    ev = delays.frame_events(nbits, "edge", 0)
    T = delays.T_PS
    at = {}
    end = 0
    for t, kind, v, b in ev:
        if kind == "end":
            end = t // T
        else:
            at.setdefault(t // T, []).append((kind, v, b))
    cs, sck, mosi = 1, 0, 0
    got = []
    for k in range(end):
        smp = False
        for kind, v, b in at.get(k, ()):
            if kind == "cs":
                cs = v
            elif kind == "sck":
                sck = v
            elif kind == "mosi":
                mosi = bits[b]
            elif kind == "sample":
                smp = True
        m = link.chip.tick(cs, sck, mosi)
        if smp:
            got.append(m)
    return bytes(int("".join(map(str, got[j:j + 8])), 2) for j in range(0, len(got), 8))


def run(host_path, md, out, only=None, budget=400000, meta_extra=None, chip_opts=None):
    os.makedirs(out, exist_ok=True)
    scens, lst = scen.load_any(md)
    if only:
        scens = [s for s in scens if s["id"] in only]
    import hashlib
    probe = []
    chip = FakeChip(probe, **(chip_opts or {}))
    hdir = os.path.dirname(os.path.abspath(host_path))
    meta = {"label": "fake", "host": host_path, "seed": 1, "params": {}, "clk_ps": 25000, "dump": [0, 0x46],
            "reset_cycles": 10, "settle_steps": 16, "native": False, "scenario_list": lst,
            "host_files": {f: hashlib.sha256(open(os.path.join(hdir, f), "rb").read()).hexdigest()
                           for f in sorted(os.listdir(hdir)) if f.endswith(".py")} if os.path.isdir(hdir) else {},
            "chip": "fakechip", "chip_sha256": "fakechip",
            "scenarios_md_sha256": hashlib.sha256(open(md, "rb").read()).hexdigest()}
    meta.update(meta_extra or {})
    rec = {"meta": meta, "complete": False, "scenarios": []}
    mod, err = None, None
    try:
        spec = importlib.util.spec_from_file_location("fake_host_" + str(abs(hash(host_path))), host_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if not callable(getattr(mod, "run", None)):
            raise RuntimeError(f"{host_path} defines no run(scenario, link)")
    except Exception as e:  # noqa: BLE001
        mod, err = None, f"{type(e).__name__}: {e}"
    for sc in scens:
        r = {"id": sc["id"], "sha": scen.sha(sc), "status": None, "why": None, "start_cyc": chip.cyc}
        chip.reset()
        r["release_cyc"] = chip.release
        link = Link(chip, chip.release + budget)
        rep = None
        if mod is None:
            r["status"], r["why"] = "no-host", err
        else:
            try:
                rep = mod.run(json.loads(json.dumps(sc)), link)
                r["status"] = "done"
            except Abort as e:
                r["status"], r["why"] = "abort", str(e)
            except Exception as e:  # noqa: BLE001
                r["status"], r["why"] = "host-error", f"{type(e).__name__}: {e}"
            if link.dead and r["status"] != "abort":
                r["status"], r["why"] = "abort", f"{link.dead}; the host returned anyway (status was {r['status']})"
        r["report"] = rep
        r["host_end_cyc"] = chip.cyc
        r["ticks"] = link.ticks
        for _ in range(16):
            chip.tick(1, 0, 0)
        r["dump_cyc"] = chip.cyc
        ob = bytes([0x02, 0x00, 0x00] + [0] * 0x8C)
        m = _frame(link, ob)
        regs = [(m[3 + 2 * j] << 8) | m[4 + 2 * j] for j in range(0x46)] if len(m) == len(ob) and m[1] == 0xFD else None
        r["dump"] = {"mosi": ob.hex(), "miso": m.hex(), "regs": regs}
        r["end_cyc"] = chip.cyc
        rec["scenarios"].append(r)
    rec["complete"] = True
    with open(os.path.join(out, "run.json"), "w") as f:
        json.dump(rec, f, indent=1)
    with open(os.path.join(out, "probe.txt"), "w") as f:
        f.write("\n".join(probe) + "\n")
    return rec


def form_problems(rec, md):
    """-> [(scenario id, problem)]: the report form of every scenario of the run, against the list it was given
    (HOST-API.md 5 for SCENARIOS.md, HOST-API-min.md 5 for SCENARIOS-min.md)"""
    scens, lst = scen.load_any(md)
    scs = {s["id"]: s for s in scens}
    out = []
    if [r["id"] for r in rec["scenarios"]] != [s["id"] for s in scens]:
        out.append(("-", f"the run holds {len(rec['scenarios'])} scenarios, the list {len(scens)}"))
    for r in rec["scenarios"]:
        p = None if r["status"] == "done" else f"status {r['status']}: {r['why']}"
        if p is None and r["id"] in scs:
            p = (host2diff.check_report_min if lst == "min" else host2diff.check_report)(r["report"], scs[r["id"]])
        if p is None:
            try:
                json.dumps(r["report"], allow_nan=False)
            except (TypeError, ValueError) as e:
                p = f"report is not plain JSON: {e}"
        if p:
            out.append((r["id"], p))
    return out


def main(argv):
    """fakebench.py HOST.py OUTDIR [SCENARIOS.md | SCENARIOS-min.md]: the report-form smoke check (HOST-API section 1;
    with SCENARIOS-min.md the host gets the min objects and its report is checked against HOST-API-min section 5)"""
    if len(argv) not in (3, 4):
        print("usage: fakebench.py HOST.py OUTDIR [SCENARIOS.md | SCENARIOS-min.md]")
        return 2
    md = argv[3] if len(argv) == 4 else os.path.join(HERE, "..", "..", "..", "docs", "plans", "w7-d", "SCENARIOS.md")
    rec = run(os.path.abspath(argv[1]), md, argv[2])
    bad = form_problems(rec, md)
    for sid, p in bad:
        print(f"FAKEBENCH scenario={sid} form=bad {p[:300]}")
    print(f"FAKEBENCH scenarios={len(rec['scenarios'])} bad={len(bad)} form={'ok' if not bad else 'bad'}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
