#!/usr/bin/env python3
"""W11-JUDGE-D3 AM2302 sensor: the judge (docs/plans/w11/judge-d3/PROFILE.md §3.9). Reads a run directory (dump,
result.json, plan.json), follows the reading host's start signals and the chip's pulls in the dump with the
specification model (d3am_spec), and gives the columns

  sig   third-party decode: sigrok `am230x` on the resolved line, against the same decoder on the reference wire
  seq   spec-derived: a response where A2 demands one, none where A3 forbids it, 42 pulls, the 40 bits (A5, A6)
  tim   spec-derived: Tgo, Trel, Treh, TLOW, TH0 / TH1, Ten of every answer (Table 6)
  drv   spec-derived: A1 and A7 over the whole run; never high; the other pads quiet
  rx    project rule: A8
  hyg   project rule; rc bench check: as the SWIM judge

Written from the AM2302 manual and the PROFILE, blind to any firmware. Usage:
  d3am_judge.py --dir RUN --row 'KEY PLAN step ...' [--want pass|red:COL] [--hostcal] [--no-sigrok]"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
for _d in ("test/judges", "test/host", "test/proto_model"):
    sys.path.insert(1, os.path.join(REPO, _d))
import d3am_spec as sp  # noqa: E402
import d3util as cu  # noqa: E402

PROTO = "am230x"
COLS = ("rc", "sig", "seq", "tim", "drv", "rx", "hyg")
NAME, PAD = "sda", 4
QUIET_OE = [j for j in range(8) if j != PAD]
LINE = re.compile(r"(\d+)-(\d+) am230x-1:(?: (.*))?")
CAP = 6


def view(pw):
    oe, out, ext = (cu.norm(pw.changes(f"uio_{k}_{PAD}")) for k in ("oe", "out", "in"))
    v = {"end": pw.end_time}
    v["chip"] = cu.combine([oe, out], lambda a, b: 1 if (a and not b) else 0)
    v["high"] = cu.combine([oe, out], lambda a, b: 1 if (a and b) else 0)
    v["host"] = cu.combine([ext], lambda e: 1 - e)
    v["line"] = cu.combine([v["chip"], v["host"]], lambda a, b: 0 if (a or b) else 1)
    return v


class Walk:
    def __init__(self, v, row):
        self.H = cu.intervals(v["host"], v["end"])
        self.C = cu.intervals(v["chip"], v["end"])
        self.end, self.row = v["end"], row
        self.f = {"seq": [], "tim": [], "drv": []}
        self.m, self.lost, self.ref = {}, None, []
        self.ph = [(0, "idle")]
        self.n = {"answers": 0, "short": 0}

    def add(self, col, msg):
        if len(self.f[col]) < CAP:
            self.f[col].append(msg)

    def stray(self, c, phase, rule):
        self.add("drv", f"the chip pulls SDA from {c[0]} ns for {c[1] - c[0]} ns in the phase `{phase}`, where "
                        f"it must pull nothing ({rule})")

    def bound(self, name, d, t, what):
        lo, _, hi = sp.TABLE[name]
        a = self.m.setdefault(name, [d, d])
        a[0], a[1] = min(a[0], d), max(a[1], d)
        if not lo <= d <= hi:
            self.add("tim", f"{name} of {what} at {t} ns: {d} ns, Table 6 allows {lo} to {hi}")
        return d if lo <= d <= hi else sp.TABLE[name][1]

    def run(self):
        H, C = self.H, self.C
        steps = [s for s in self.row["steps"] if s["op"] != "idle"]
        ci = 0
        while ci < len(C) and (not H or C[ci][0] < H[0][0]):
            self.stray(C[ci], "idle", "A1")
            ci += 1
        for i, h in enumerate(H):
            if i >= len(steps):
                self.lost = "the dump has more start signals than the row"
                self.add("seq", self.lost)
                return self
            st, nxt = steps[i], (H[i + 1][0] if i + 1 < len(H) else self.end + 1)
            self.ph.append((h[0], "start"))
            while ci < len(C) and C[ci][0] < h[1]:
                self.stray(C[ci], "start", "A1: not during a start signal")
                ci += 1
            win = []
            while ci < len(C) and C[ci][0] < nxt:
                win.append(C[ci])
                ci += 1
            what = f"start signal {i} ({(h[1] - h[0]) // sp.US} us)"
            if st["op"] == "short":
                self.ph.append((h[1], "short"))
                self.n["short"] += 1
                if win:
                    self.add("seq", f"the chip answers {what}, which is too short (A3: no response)")
                for c in win:
                    self.stray(c, "short", "A3")
                continue
            self.ph.append((h[1], "go"))
            if not win or win[0][0] - h[1] > sp.NO_RESP:
                self.lost = f"no response within {sp.NO_RESP // sp.US} us after {what} (A2, A4)"
                self.add("seq", self.lost)
                for c in win:
                    self.stray(c, "go", "A4")
                return self
            ans = [win[0]]
            for c in win[1:]:
                if len(ans) == sp.PULLS or c[0] - ans[-1][1] > sp.END_HIGH:
                    break
                ans.append(c)
            self.ph.append((ans[0][0], "answer"))
            self.ph.append((ans[-1][1], "idle"))
            extra = win[len(ans):]
            self.n["answers"] += 1
            exp = sp.bits40(st["h"], st["t"])
            rd = f"the answer to {what}"
            t0 = ans[0][0]
            self.bound("Tgo", t0 - h[1], t0, rd)
            ref = [(t0, t0 + self.bound("Trel", ans[0][1] - ans[0][0], t0, rd))]
            if len(ans) > 1:
                gap = self.bound("Treh", ans[1][0] - ans[0][1], ans[0][1], rd)
            wrong = []
            for j in range(40):
                if j + 2 >= len(ans):
                    break
                lo, nx = ans[j + 1], ans[j + 2]
                hi_ns = nx[0] - lo[1]
                b = 0 if hi_ns < sp.H_SPLIT else 1
                tb = ref[-1][1] + gap
                ref.append((tb, tb + self.bound("TLOW", lo[1] - lo[0], lo[0], f"{sp.bit_name(j)} of {rd}")))
                self.bound("TH1" if b else "TH0", hi_ns, lo[1], f"{sp.bit_name(j)} of {rd}")
                name = "TH1" if exp[j] else "TH0"
                gap = hi_ns if sp.TABLE[name][0] <= hi_ns <= sp.TABLE[name][2] else sp.TABLE[name][1]
                if b != exp[j]:
                    wrong.append(f"{sp.bit_name(j)} is {b} at {lo[0]} ns, the model has {exp[j]}")
            if wrong:
                self.add("seq", f"{rd} (humidity 0x{st['h']:04X}, temperature 0x{st['t']:04X}, checksum "
                                f"0x{sp.checksum(st['h'], st['t']):02X}): {'; '.join(wrong[:3])}"
                                + (f" and {len(wrong) - 3} more bits" if len(wrong) > 3 else "") + " (A5, A6)")
            if len(ans) != sp.PULLS or extra and extra[0][0] - ans[-1][1] <= sp.END_HIGH:
                more = sum(1 for c in extra if c[0] - ans[-1][1] <= 2 * sp.END_HIGH)
                self.lost = (f"{rd} has {len(ans) + (more if len(ans) == sp.PULLS else 0)} pulls; 42 are due: the "
                             f"response, 40 bits, the end pull (A4, A5, A7)")
                self.add("seq", self.lost)
            else:
                tb = ref[-1][1] + gap
                ref.append((tb, tb + self.bound("Ten", ans[-1][1] - ans[-1][0], ans[-1][0], rd)))
                self.ref += ref
            for c in extra:
                self.stray(c, "idle", "A1, A7: nothing after the end pull until the next valid start")
            if self.lost:
                return self
        return self

    def reference(self, v):
        if self.lost is not None:
            return None
        ch = [(0, 0)]
        for a, b in self.ref:
            ch += [(a, 1), (b, 0)]
        return cu.combine([cu.norm(ch), v["host"]], lambda a, b: 0 if (a or b) else 1)


def rc_findings(pw, result):
    f = []
    if result.get("complete") is not True or result.get("error"):
        f.append(f"host run not complete: {result.get('error')}")
    peer = result.get("peer") or {}
    if peer.get("error") or (peer.get("t_end") is None and not result.get("over_budget")):
        f.append(f"the peer did not end or failed: {peer.get('error')}")    # a run cut at its budget has no end
    f += list(result.get("anchor") or [])
    a, b = cu.bench_level(result.get("drives") or [], NAME, "od"), cu.norm(pw.changes(f"uio_in_{PAD}"))
    if a != b:
        k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        f.append(f"the bench's record of its pulls differs from the outer level of the dump at change {k}: record "
                 f"{a[k] if k < len(a) else None}, dump {b[k] if k < len(b) else None}")
    return f


def sig_decode(line, end, d, tag, runner=None):
    runner = runner or cu.sigrok_lines
    p = os.path.join(d, f"sig-am-{tag}.vcd")
    with open(p, "w") as f:
        f.write(cu.vcd_text({"sda": line}, end))
    try:
        out = []
        for ln in runner(p, "am230x:sda=sda", None):
            m = LINE.fullmatch(ln.strip())
            if not m:
                raise RuntimeError(f"sigrok line {ln!r}")
            out.append(m.group(3) or "")
        return {"all": out}
    finally:
        os.remove(p)


def sig_findings(got, ref, n_answers):
    f = []
    a, b = got["all"], ref["all"]
    if n_answers and not a:
        f.append("sigrok am230x decoded nothing on the line")
    if a != b:
        k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        f.append(f"sigrok am230x, annotation {k}: the line gives {a[k] if k < len(a) else 'nothing'!r}, the reference "
                 f"wire {b[k] if k < len(b) else 'nothing'!r} ({len(a)} annotations, {len(b)} on the reference wire)")
    return f


def judge(pw, row, result, plan, sig):
    v = view(pw)
    cols = {c: [] for c in COLS}
    w = Walk(v, row).run()
    peer = result.get("peer") or {}
    cols["seq"] = list(w.f["seq"])
    n_start = sum(1 for s in row["steps"] if s["op"] != "idle")
    if peer.get("done") is not True:
        cols["seq"].append(f"the reading host ended the row before the end of its script: {peer.get('gave_up')}")
    elif len(w.H) != n_start:
        cols["rc"].append(f"the dump has {len(w.H)} start signals, the row {n_start}")
    if result.get("over_budget"):
        cols["seq"].append(f"not finished inside the row's budget ({result.get('budget')} cycles after START)")
    cols["tim"] = list(w.f["tim"])
    cols["drv"] = list(w.f["drv"]) + cu.quiet_findings(pw, QUIET_OE)
    hi = cu.intervals(v["high"], v["end"])
    if hi:
        cols["drv"].append(f"the chip drives SDA high from {hi[0][0]} ns ({len(hi)} times): the line is open drain "
                           f"(PROFILE §1)")
    cols["rx"] = sp.rx_findings(result.get("pops") or [], row, (result.get("finish") or {}).get("tx_left"))
    cols["rc"] += rc_findings(pw, result)
    if set(p[1] for p in w.ph) - sp.PHASE_NAMES:
        cols["rc"].append("the phases of the walk are not those of d3am_spec.PHASES")
    cols["hyg"] = cu.hyg_findings(result, plan)
    info = {"times_ns": dict(sorted(w.m.items())), "counts": dict(w.n), "lost": w.lost}
    if sig is not None:
        ref = w.reference(v)
        try:
            got = sig(v["line"], v["end"], "line")
            info["sig"] = got
            if ref is None:
                cols["sig"] = ["no reference wire: the exchange could not be followed to its end (see seq)"]
            else:
                cols["sig"] = sig_findings(got, got if ref == v["line"] else sig(ref, v["end"], "ref"),
                                           w.n["answers"])
                info["sig_same_wire"] = ref == v["line"]
        except Exception as e:  # noqa: BLE001 - a decoder that cannot run is a FAIL of its column and of rc
            cols["sig"] = [f"sigrok am230x did not run: {type(e).__name__}: {str(e)[:300]}"]
            cols["rc"].append("the third-party decoder did not run")
    return cu.cols_out(cols, COLS), info


def hostcal_view(pw, result):
    """the peer calibration: the reference sensor's recorded pulls in the chip's place"""
    ch = {n: pw.changes(n) for n in pw.names()}
    pull = {"ref": [(0, 0)], "peer": [(0, 0)]}
    for t, src, ln, val in result.get("drives") or []:
        if ln == NAME and src in pull:
            pull[src].append((t, 1 if val else 0))
    ch[f"uio_oe_{PAD}"], ch[f"uio_out_{PAD}"] = cu.norm(pull["ref"]), [(0, 0)]
    ch[f"uio_in_{PAD}"] = cu.norm([(t, 1 - x) for t, x in pull["peer"]])
    ref = result.get("ref") or {}
    res2 = dict(result)
    res2["chip_pops"] = list(result.get("pops") or [])
    res2["pops"] = list(ref.get("words") or [])
    res2["finish"] = dict(result.get("finish") or {}, tx_left=ref.get("left"))
    res2["drives"] = [x for x in result.get("drives") or [] if x[1] == "peer"]
    res2["anchor"] = cu.anchor_findings(pw, result.get("drives") or [], {NAME: ("od", PAD, 1)})
    import vcd1
    return vcd1.Wave(ch, pw.end_time), res2, {"plan": "hostcal"}


def gc_extra(info):
    tm, n = info.get("times_ns") or {}, info.get("counts") or {}

    def mm(k):
        return f"{tm[k][0]}-{tm[k][1]}" if k in tm else "-"
    return (f"answers={n.get('answers')} short={n.get('short')} tgo_ns={mm('Tgo')} tlow_ns={mm('TLOW')} "
            f"th0_ns={mm('TH0')} th1_ns={mm('TH1')} ten_ns={mm('Ten')}")


if __name__ == "__main__":
    import d3judge
    sys.exit(d3judge.main(sys.argv[1:], sys.modules[__name__], sp))
