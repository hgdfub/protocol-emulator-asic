#!/usr/bin/env python3
"""W11-JUDGE-D3 SWIM device: the judge (docs/plans/w11/judge-d3/PROFILE.md §2.11). Reads a run directory (dump.fst
or dump.vcd, result.json, plan.json), follows the exchange in the dump with the specification model
(d3swim_spec.Dev: what the chip must do, element by element), and gives the columns

  sig   third-party decode: sigrok `swim` on the resolved line, against the same decoder on the reference wire
  seq   spec-derived: every element the chip must send, with the model's value (§2.4)
  tim   spec-derived: T1, T0, PER, SYNC and the beginnings of W6, W9 (§2.3)
  drv   spec-derived: the drive permission of §2.5; never high; the other pads quiet
  rx    project rule: the RX words and the memory service (§2.6)
  hyg   project rule: flags, the fixed values of §1.3
  rc    bench check: the run completed, the peer's record equals the dump, the plan is valid, the decoder ran

Written from UM0470 rev 4 and the PROFILE, blind to any firmware. Usage:
  d3swim_judge.py --dir RUN --row 'KEY PLAN step ...' [--want pass|red:COL] [--hostcal] [--no-sigrok]"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
for _d in ("test/judges", "test/host", "test/proto_model"):
    sys.path.insert(1, os.path.join(REPO, _d))
import d3util as cu  # noqa: E402
import d3swim_spec as sp  # noqa: E402

PROTO = "swim"
COLS = ("rc", "sig", "seq", "tim", "drv", "rx", "hyg")
NAME, PAD = "swim", 3
QUIET_OE = [j for j in range(8) if j != PAD]
RST_SEEN = 8000                          # a low of the debug host over 64 periods is a communication reset (W12)
ALLOW = {"off": (), "sync-due": (), "sync": ("sync",), "idle": ("hdr",), "host-frame": ("hdr",), "ack-due": (),
         "ack": ("ack",), "dev-frame": ("hdr", "bit"), "host-ack": (), "reset": ("hdr",), "end": ()}
LINE = re.compile(r"(\d+)-(\d+) swim-1:(?: (.*))?")
BITNAME = ["the header"] + [f"b{7 - i}" for i in range(8)] + ["pb"]
CAP = 6


class Lost(Exception):
    pass


def view(pw):
    oe, out, ext = (cu.norm(pw.changes(f"uio_{k}_{PAD}")) for k in ("oe", "out", "in"))
    v = {"end": pw.end_time}
    v["chip"] = cu.combine([oe, out], lambda a, b: 1 if (a and not b) else 0)
    v["high"] = cu.combine([oe, out], lambda a, b: 1 if (a and b) else 0)
    v["host"] = cu.combine([ext], lambda e: 1 - e)
    v["line"] = cu.combine([v["chip"], v["host"]], lambda a, b: 0 if (a or b) else 1)
    return v


class Walk:
    """the exchange, element by element: the debug host's pulls H and the chip's pulls C from the dump"""

    def __init__(self, v, row):
        self.H = cu.intervals(v["host"], v["end"])
        self.C = cu.intervals(v["chip"], v["end"])
        self.end, self.row = v["end"], row
        self.hi = self.ci = 0
        self.f = {"seq": [], "tim": [], "drv": []}
        self.claims = {}                       # index of a chip pull -> (kind, the model's value)
        self.ph = [(0, "off")]
        self.dev = sp.Dev(row["mem"])
        self.m, self.lost, self.rc = {}, None, []
        self.last_ack = 0
        self.n = {"frames": 0, "refused": 0, "data": 0, "sync": 0, "arb": 0}

    # -------------------------------------------------------- small things
    def add(self, col, msg):
        if len(self.f[col]) < CAP:
            self.f[col].append(msg)

    def meas(self, name, x):
        a = self.m.setdefault(name, [x, x])
        a[0], a[1] = min(a[0], x), max(a[1], x)

    def phase(self, t, name):
        self.ph.append((max(t, self.ph[-1][0]), name))

    def h(self):
        return self.H[self.hi] if self.hi < len(self.H) else None

    def c(self):
        return self.C[self.ci] if self.ci < len(self.C) else None

    def claim(self, kind, val):
        self.claims[self.ci] = (kind, val)
        self.ci += 1

    def stray(self):
        c = self.C[self.ci]
        self.add("drv", f"the chip pulls SWIM from {c[0]} ns for {c[1] - c[0]} ns in the phase `{self.ph[-1][1]}`, "
                        f"where nothing of §2.4 is due (PROFILE §2.5, W13)")
        self.ci += 1

    def bound(self, what, d, lo, hi, t):
        if not lo <= d <= hi:
            self.add("tim", f"{what} at {t} ns: {d} ns, allowed {lo} to {hi} (PROFILE §2.3)")

    def bit_time(self, c, what):
        d = c[1] - c[0]
        v = 1 if d < sp.ONE_MAX else 0
        self.meas("T1" if v else "T0", d)
        if v:
            self.bound(f"T1, the low of the 1 that is {what}", d, sp.T1_MIN, sp.T1_MAX, c[0])
        else:
            self.bound(f"T0, the low of the 0 that is {what}", d, sp.T0_MIN, sp.T0_MAX, c[0])
        return v

    # -------------------------------------------------------- the walk
    def run(self):
        try:
            self._run()
        except Lost as e:
            self.lost = str(e)
            self.add("seq", str(e))
        return self

    def _run(self):
        n_off, act = 0, False
        for st in self.row["steps"]:
            if st["op"] == "ent":
                n_off += 1 + len(sp.ENTRY[st["v"]])
                if st["v"] == "ok":
                    act = True
                    break
            elif st["op"] != "idle":
                n_off += 5 if st["op"] == "srst" else 1
        if not act or len(self.H) < n_off:
            while self.c() is not None:        # OFF to the end (or the debug host did not get through its entry)
                self.stray()
            if act:
                raise Lost(f"the dump has {len(self.H)} pulls of the debug host, the script's entry alone has "
                           f"{n_off}: the row did not run")
            return
        t_act = self.H[n_off - 1][1]
        self.hi = n_off
        while self.c() is not None and self.c()[0] < t_act:
            self.stray()
        self.sync(t_act, "the entry sequence (W2)")
        while True:
            h, c = self.h(), self.c()
            if h is None and c is None:
                break
            rd = self.dev.read is not None
            if c is not None and (h is None or c[0] < h[0]):
                if not rd:
                    self.stray()
                    continue
                if h is None or h[0] - c[0] > sp.ARB_WIN:
                    self.dev_frame()
                    continue
                self.arb(c)
            elif rd and c is not None and c[0] - h[0] <= sp.ARB_WIN:
                self.arb(c)
            self.host()
        r = self.dev.read
        if r is not None:
            self.add("seq", f"the read of {r['n']} bytes at 0x{r['addr']:06X}: {r['k']} acknowledged, then no data "
                            f"frame within the bench's {sp.P_DATA // 1000} us (W9)")
        else:
            self.phase(max([x[1] for x in self.H + self.C] or [0]), "end")

    def sync(self, t, what):
        self.phase(t, "sync-due")
        c = self.c()
        if c is None or c[0] - t > sp.P_SYNC:
            raise Lost(f"no synchronisation frame within {sp.P_SYNC // 1000} us after {what}")
        self.phase(c[0], "sync")
        d = c[1] - c[0]
        self.meas("SYNC", d)
        self.bound("SYNC, the synchronisation frame", d, sp.SYNC_MIN, sp.SYNC_MAX, c[0])
        self.claim("sync", None)
        self.phase(c[1], "idle")
        self.n["sync"] += 1

    def arb(self, c):
        """the chip's header against a fall of the debug host within 250 ns (W11)"""
        d = c[1] - c[0]
        if d > sp.T1_MAX:
            self.add("tim", f"arbitration at {c[0]} ns: the chip pulls for {d} ns while the debug host begins its "
                            f"frame; at most T1 = {sp.T1_MAX} ns (W11)")
        # the header of a frame that ends in arbitration is still the begin of a data frame: W9's earliest begin
        g = c[0] - self.last_ack
        self.meas("START", g)
        if 2 * g < sp.GAP2_DATA:
            self.add("tim", f"the data frame at {c[0]} ns (its header only: the debug host began a frame, W11) "
                            f"begins {g} ns after the fall of the acknowledge bit before it; W9: at least 2,612.5 ns")
        self.claim("hdr", 1)
        self.n["arb"] += 1

    def reset(self, h):
        self.phase(h[0], "reset")
        self.dev.reset()
        self.hi += 1
        while self.c() is not None and self.c()[0] < h[1]:
            self.stray()
        self.sync(h[1], "the communication reset (W12)")

    def host(self):
        h = self.h()
        if h[1] - h[0] > RST_SEEN:
            return self.reset(h)
        dev = self.dev
        if dev.read is not None:
            dev.end_read()                     # W10: a command cancels the pending read
        kind = dev.frame_kind()
        n = 5 if kind == "cmd" else 10
        self.phase(h[0], "host-frame")
        bits, pb = [], h
        for _ in range(n):
            pb = self.h()
            if pb is None:
                raise Lost(f"the debug host's {kind} frame at {h[0]} ns has {len(bits)} bits in the dump")
            if pb[1] - pb[0] > RST_SEEN:
                return self.reset(pb)          # the frame was broken off by a communication reset
            bits.append(1 if pb[1] - pb[0] < sp.ONE_MAX else 0)
            self.hi += 1
        while self.c() is not None and self.c()[0] < pb[0]:
            self.stray()
        val = sum(b << (n - 3 - i) for i, b in enumerate(bits[1:n - 1]))
        what = f"the {kind} frame 0x{val:02X} at {h[0]} ns"
        self.phase(pb[1], "ack-due")
        c, hn = self.c(), self.h()
        if c is None or (hn is not None and hn[0] <= c[0]) or c[0] - pb[0] > sp.P_ACK:
            raise Lost(f"no acknowledge bit within {sp.P_ACK // 1000} us after {what} (W5)")
        if c[0] < pb[1]:
            self.add("tim", f"the acknowledge bit after {what} begins at {c[0]} ns, {pb[1] - c[0]} ns before the "
                            f"rise of the pb bit (W6: after it)")
        self.phase(c[0], "ack")
        a = self.bit_time(c, "the acknowledge bit")
        self.claim("ack", a)
        self.phase(c[1], "idle")
        self.last_ack = c[0]
        self.n["frames"] += 1
        if sp.parity(bits[1:]):
            if a:
                raise Lost(f"{what} has a parity error and the chip acknowledged it (W5: negative acknowledge)")
        elif a:
            dev.take(kind, val)
        else:
            self.n["refused"] += 1

    def dev_frame(self):
        dev, C = self.dev, self.C
        r = dev.read
        k, addr = r["k"], (r["addr"] + r["k"]) & 0xFFFFFF
        dev.data_begun()
        exp = sp.data_bits(dev.data_byte())
        h = self.h()
        first = self.ci
        idx = [first]
        while (len(idx) < 10 and idx[-1] + 1 < len(C) and C[idx[-1] + 1][0] - C[idx[-1]][0] <= sp.P_BIT
               and (h is None or C[idx[-1] + 1][0] < h[0])):
            idx.append(idx[-1] + 1)
        c0 = C[first]
        self.phase(c0[0], "dev-frame")
        d = c0[0] - self.last_ack
        self.meas("START", d)
        if 2 * d < sp.GAP2_DATA:
            self.add("tim", f"the data frame at {c0[0]} ns begins {d} ns after the fall of the acknowledge bit "
                            f"before it; W9: at least 2,612.5 ns")
        what = f"data byte {k} (address 0x{addr:06X}, memory 0x{dev.data_byte():02X})"
        for j, i in enumerate(idx):
            c = C[i]
            v = self.bit_time(c, f"{BITNAME[j]} of {what}")
            if j:
                p = c[0] - C[i - 1][0]
                self.meas("PER", p)
                if not sp.PER2_MIN <= 2 * p <= sp.PER2_MAX:
                    self.add("tim", f"PER, fall to fall before {BITNAME[j]} of {what} at {c[0]} ns: {p} ns, "
                                    f"allowed 2,612.5 to 2,887.5 (PROFILE §2.3)")
            if v != exp[j]:
                self.add("seq", f"{what}: {BITNAME[j]} is {v} at {c[0]} ns, the model has {exp[j]} (W9)")
            self.claim("hdr" if j == 0 else "bit", exp[j])
        if len(idx) < 10:
            raise Lost(f"{what}: the frame has {len(idx)} bits, 10 are due (W9)")
        pb = C[idx[-1]]
        self.phase(pb[1], "host-ack")
        h = self.h()
        if h is None:
            raise Lost(f"{what}: no acknowledge bit of the debug host follows in the dump (the peer had ended)")
        while self.c() is not None and self.c()[0] < h[1]:
            self.stray()
        self.hi += 1
        self.last_ack = h[0]
        self.phase(h[1], "idle")
        self.n["data"] += 1
        if h[1] - h[0] < sp.ONE_MAX:
            dev.data_acked()

    # -------------------------------------------------------- after the walk
    def perm(self):
        """§2.5 as a table: every pull the walk gave a meaning begins in a phase that allows its kind"""
        names = [p[1] for p in self.ph]
        if set(names) - sp.PHASE_NAMES or set(names) - set(ALLOW) or self.ph[0] != (0, "off") \
                or any(a[0] > b[0] for a, b in zip(self.ph, self.ph[1:])):
            self.rc.append(f"the phases of the walk are not those of PROFILE §2.5: {names[:12]}")
            return
        ts = [p[0] for p in self.ph]
        for i, (kind, _) in sorted(self.claims.items()):
            c = self.C[i]
            j = max(x for x, t in enumerate(ts) if t <= c[0])
            if kind not in ALLOW[names[j]] and not (names[j] in ("ack-due", "sync-due", "idle", "host-frame")
                                                    and j + 1 < len(ts) and ts[j + 1] == c[0]):
                self.add("drv", f"the chip's pull at {c[0]} ns ({kind}) begins in the phase `{names[j]}` "
                                f"(PROFILE §2.5)")

    def reference(self, v):
        """the reference wire of column sig: the debug host's pulls as in the dump, the model's pull in the place
        of every pull of the chip -> change list of the line, or None when the exchange was lost"""
        if self.lost is not None:
            return None
        pulls = []
        for i, (kind, val) in sorted(self.claims.items()):
            c = self.C[i]
            d = c[1] - c[0]
            if kind == "sync":
                d = d if sp.SYNC_MIN <= d <= sp.SYNC_MAX else sp.NOM["sync"]
            elif val:
                d = d if sp.T1_MIN <= d <= sp.T1_MAX else sp.NOM["t1"]
            else:
                d = d if sp.T0_MIN <= d <= sp.T0_MAX else sp.NOM["t0"]
            pulls.append((c[0], c[0] + d))
        ev = sorted([(a, 1) for a, _ in pulls] + [(b, -1) for _, b in pulls])
        ch, n = [(0, 0)], 0
        for t, dn in ev:
            n += dn
            ch.append((t, 1 if n else 0))
        ch = cu.norm([x for i, x in enumerate(ch) if i + 1 == len(ch) or ch[i + 1][0] != x[0]])
        return cu.combine([ch, v["host"]], lambda a, b: 0 if (a or b) else 1)


def rx_findings(result, plan, w):
    fmt = plan.get("rx_format")
    f = sp.check_rx_format(fmt) + sp.check_tx_format(plan.get("tx_format"))
    if f:
        return f, None
    pops = list(result.get("pops") or [])
    svc = sp.Service(fmt, plan["tx_format"], w.row["mem"])
    for x in pops:
        svc.word(x)
    f = []
    if w.lost is None:
        f += sp.rx_findings(pops, w.dev.rx, fmt)
        left = (result.get("finish") or {}).get("tx_left")
        if not isinstance(left, int):
            f.append("the result has no record of the TX FIFO level at the end (finish.tx_left)")
        elif left > w.dev.stale:
            f.append(f"{left} TX words are left at the end of the run; {w.dev.stale} can be: only the answers to "
                     f"`need` words of cancelled reads after the chip's last data frame (PROFILE §2.6)")
    if w.lost is not None:
        bad = next((i for i, x in enumerate(pops) if sp.classify(x, fmt) is None), None)
        if bad is not None:
            f.append(f"RX word {bad} = 0x{pops[bad]:04X} is of no class of the plan's rx_format, or of two "
                     f"(PROFILE §2.6)")
    f += [f"memory service: {e}" for e in svc.errors[:3]]
    unp = unpushed(result)
    if unp:
        f.append(f"{len(unp)} answers of the memory service could not be pushed: the TX FIFO was full, or the "
                 f"`need` word came after the last poll of the run (PROFILE §2.6)")
    return f, list(svc.pushes)


def unpushed(result):
    """the bench's record of the answers it could not push (info.svc_unpushed) -> list"""
    info = result.get("info") if isinstance(result.get("info"), dict) else {}
    u = info.get("svc_unpushed")
    return list(u) if isinstance(u, list) else []


def rc_findings(pw, result, pushes):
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
    got = result.get("pushes")
    if pushes is not None and (not isinstance(got, list) or got + unpushed(result) != pushes):
        f.append(f"the memory service pushed {str(got)[:120]} (not pushed: {str(unpushed(result))[:60]}), the RX "
                 f"words imply {str(pushes)[:120]} (PROFILE §2.6)")
    return f


def sig_texts(lines):
    out = []
    for ln in lines:
        m = LINE.fullmatch(ln.strip())
        if not m:
            raise RuntimeError(f"sigrok line {ln!r}")
        out.append(m.group(3) or "")
    return out


def sig_decode(line, end, d, tag, runner=None):
    """sigrok `swim` on one wire -> {"all": texts of every class, "target": texts of the target's classes}"""
    runner = runner or cu.sigrok_lines
    p = os.path.join(d, f"sig-swim-{tag}.sr")    # a session file: the decoder reads the sample rate in start()
    cu.write_sr(p, "swim", line, end)
    try:
        return {"all": sig_texts(runner(p, "swim:swim=swim", None)),
                "target": sig_texts(runner(p, "swim:swim=swim", "swim=start-target:byte-read:data-read"))}
    finally:
        os.remove(p)


def sig_findings(got, ref):
    f = []
    if not got["all"]:
        f.append("sigrok swim decoded nothing on the line")
    for key in ("all", "target"):
        a, b = got[key], ref[key]
        if a != b:
            k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            f.append(f"sigrok swim ({key} classes), annotation {k}: the line gives "
                     f"{a[k] if k < len(a) else 'nothing'!r}, the reference wire {b[k] if k < len(b) else 'nothing'!r} "
                     f"({len(a)} annotations, {len(b)} on the reference wire); before it: {a[max(0, k - 4):k]}")
    return f


def judge(pw, row, result, plan, sig):
    """sig: None (not run) or a callable (line changes, end, tag) -> decoded texts"""
    v = view(pw)
    cols = {c: [] for c in COLS}
    w = Walk(v, row).run()
    w.perm()
    peer = result.get("peer") or {}
    cols["seq"] = list(w.f["seq"])
    if peer.get("done") is not True:
        cols["seq"].append(f"the debug host ended the row before the end of its script: {peer.get('gave_up')}")
    if result.get("over_budget"):
        cols["seq"].append(f"not finished inside the row's budget ({result.get('budget')} cycles after START)")
    cols["tim"] = list(w.f["tim"])
    cols["drv"] = list(w.f["drv"]) + cu.quiet_findings(pw, QUIET_OE)
    hi = cu.intervals(v["high"], v["end"])
    if hi:
        cols["drv"].append(f"the chip drives SWIM high from {hi[0][0]} ns ({len(hi)} times): the line is open "
                           f"drain (PROFILE §1)")
    cols["rx"], pushes = rx_findings(result, plan, w)
    cols["rc"] = rc_findings(pw, result, pushes) + w.rc
    cols["hyg"] = cu.hyg_findings(result, plan)
    info = {"times_ns": dict(sorted(w.m.items())), "counts": dict(w.n), "lost": w.lost,
            "phases": [[t, n] for t, n in w.ph][:400], "rx_expected": len(w.dev.rx)}
    if sig is not None:
        ref = w.reference(v)
        try:
            got = sig(v["line"], v["end"], "line")
            info["sig"] = got
            if ref is None:
                cols["sig"] = ["no reference wire: the exchange could not be followed to its end (see seq)"]
            else:
                cols["sig"] = sig_findings(got, got if ref == v["line"] else sig(ref, v["end"], "ref"))
                info["sig_same_wire"] = ref == v["line"]
        except Exception as e:  # noqa: BLE001 - a decoder that cannot run is a FAIL of its column and of rc
            cols["sig"] = [f"sigrok swim did not run: {type(e).__name__}: {str(e)[:300]}"]
            cols["rc"].append("the third-party decoder did not run")
    return cu.cols_out(cols, COLS), info


def hostcal_view(pw, result):
    """the peer calibration (PROFILE §4.3): the reference device's recorded pulls in the chip's place"""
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
    res2["pushes"] = [sp.tx_word(b, sp.REF_TX) for b in ref.get("answers") or []]
    res2["finish"] = dict(result.get("finish") or {}, tx_left=ref.get("left"))
    res2["drives"] = [x for x in result.get("drives") or [] if x[1] == "peer"]
    res2["anchor"] = cu.anchor_findings(pw, result.get("drives") or [], {NAME: ("od", PAD, 1)})
    import vcd1
    return vcd1.Wave(ch, pw.end_time), res2, {"plan": "hostcal", "rx_format": sp.REF_RX, "tx_format": sp.REF_TX}


def gc_extra(info):
    tm, n = info.get("times_ns") or {}, info.get("counts") or {}

    def mm(k):
        return f"{tm[k][0]}-{tm[k][1]}" if k in tm else "-"
    return (f"frames={n.get('frames')} data={n.get('data')} sync={n.get('sync')} t1_ns={mm('T1')} t0_ns={mm('T0')} "
            f"per_ns={mm('PER')} sync_ns={mm('SYNC')}")


if __name__ == "__main__":
    import d3judge
    sys.exit(d3judge.main(sys.argv[1:], sys.modules[__name__], sp))
