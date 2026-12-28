#!/usr/bin/env python3
"""W11-JUDGE-C4 SWD target: rows and expected outcomes from the specification (docs/plans/w11/judge-c4/PROFILE.md §3).

spec_ref (line numbers of docs/plans/w11/judge-c4/raw/arm-ihi0031g-excerpt.txt; Arm IHI 0031G): B4.2 request Start,
APnDP, RnW, A[2:3], Parity, Stop, Park (ARM L352-L373); ACK OK 1 0 0, WAIT 0 1 0, FAULT 0 0 1 on the wire
(L381-L390); even parity over APnDP, RnW, A and over the 32 data bits (L305-L311); turnaround one cycle
(L286-L294); B4.2.5 no answer on a wrong parity, Stop or Park (L531-L548), answering again after a line reset
(L574); B4.3.3 line reset = at least 50 cycles high and at least 2 idle cycles (L777-L779), registers kept
(L793-L795); B2.2 DPIDR, ABORT.WDERRCLR, CTRL/STAT (L70-L243), power-up acknowledge tied to request (L245-L252);
Tables B4-2 / B4-3: always OK for DPIDR and CTRL/STAT reads and ABORT writes, FAULT for other writes while a
sticky flag is set (L500-L503, L613-L668); WDATAERR set by a write with a wrong data parity, that write discarded
(L318-L323, L741-L744). The sigrok 0.5.3 swd decoder's texts (raw/sigrok-jtag-swd-0.5.3.txt).

Cycles (PROFILE §3.4): cycle n is low, rises and falls; the host sets or releases SWDIO at the fall that ends cycle
n-1 for cycle n and the target samples it at the rise of cycle n; the target changes its drive at a rise and its bit
of cycle n is read at the fall of cycle n.
parse_row(line) -> row: key, plan, line, steps, swclk_ns, ab, want.
Dp: the debug port's registers (§3.3). DpWire: the target at bit level: rise(level) -> its drive from this rise
  (None = released); .writes = the accepted writes [(A[3:2], data)].
expect(row) -> cyc [{host, chip, what}] (host / chip: the bit each side drives in the cycle, None = released),
  steps, answers (per step: None, or (ack, read data) with ack 'OK' / 'FAULT' / None = no answer), rx [(A, data)],
  sig (the plain request list in the words of sigrok swd 0.5.3: what the decoder prints for the correct wire of
  every row of the lists, checked by the calibration; since repair 3 not the expectation of the judge's column
  sig, which is the decoder's own output on the correct wire of the row, swd_judge.ref_wire).
usage: swd_spec.py --explain 'ROW LINE'"""
import sys

DPIDR = 0x5A311001               # PROFILE §3.3
REGS = {"DPIDR": 0, "ABORT": 0, "CTRLSTAT": 1, "SELECT": 2}
READ, WRITE = ("DPIDR", "CTRLSTAT"), ("ABORT", "CTRLSTAT", "SELECT")
CS_REQ = 0x50000000              # CSYSPWRUPREQ (30), CDBGPWRUPREQ (28): the stored bits; 31 and 29 mirror them
WDATAERR = 0x00000080
WDERRCLR = 0x00000008
WMASK = {"ABORT": 0xFFFFFFFC, "CTRLSTAT": CS_REQ, "SELECT": 0xFFFFFFF0}     # bits a row may write with 1
LR, LR_IDLE, LR_MIN, LR_IDLE_MIN = 56, 8, 50, 2
IDLE, END_IDLE, IDLE_MIN = 8, 8, 8
SWCLK_MIN = 300
ERR_WAIT = 37                    # cycles the host does not drive after a request that gets no answer
PULL = 1
SIG_NAME = {(1, 0): "IDCODE", (1, 1): "R CTRL/STAT", (0, 0): "W ABORT", (0, 1): "W CTRL/STAT", (0, 2): "W SELECT"}


def parity32(v):
    return bin(v & 0xFFFFFFFF).count("1") & 1


def req_bits(apndp, rnw, a, par=False, stop=False, park=False):
    b = [apndp & 1, rnw & 1, a & 1, (a >> 1) & 1]
    return [1] + b + [(sum(b) & 1) ^ (1 if par else 0), 1 if stop else 0, 0 if park else 1]


class Dp:
    """PROFILE §3.3. fault (calibration only): no_store (CTRL/STAT bits not stored), no_sticky (WDATAERR never set)"""

    def __init__(self, fault=None):
        self.req, self.wderr, self.f = 0, 0, fault or {}

    def ack(self, rnw, a):
        if (rnw and a in (0, 1)) or (not rnw and a == 0):
            return "OK"
        if not rnw and a in (1, 2):
            return "FAULT" if self.wderr else "OK"
        raise ValueError(f"DP {'read' if rnw else 'write'} with A[3:2] = {a} is not in the rows (PROFILE §3.3)")

    def read(self, a):
        return DPIDR if a == 0 else (self.req | (self.req << 1) | (WDATAERR if self.wderr else 0))

    def write(self, a, data, parity_ok):
        """an OK-acknowledged write after its data phase -> True if accepted"""
        if not parity_ok:
            if not self.f.get("no_sticky"):
                self.wderr = 1
            return False
        if a == 0 and data & WDERRCLR:
            self.wderr = 0
        elif a == 1 and not self.f.get("no_store"):
            self.req = data & CS_REQ
        return True


class DpWire:
    """The target at bit level (the bench's reference device and the synthetic ideal target). fault (calibration
    only): answer_errors (requests with a wrong parity, Stop or Park are answered), no_recover (a line reset does
    not end the protocol-error state), plus Dp's."""

    def __init__(self, fault=None):
        self.f = fault or {}
        self.dp = Dp(self.f)
        self.writes = []
        self.state, self.err, self.ones = "idle", False, 0
        self.req, self.out, self.rnw, self.a, self.after, self.skip = [], [], 0, 0, "idle", 0

    def rise(self, level):
        if self.state == "out":                      # the target drives: the line is its own
            self.ones = 0
            if self.out:
                return self.out.pop(0)
            self.state, self.skip = "skip", 1        # release at this rise; the next cycle is the turnaround
            return None
        if level:
            self.ones += 1
        else:
            if self.ones >= LR_MIN:                  # line reset (the idle cycles follow)
                if not self.f.get("no_recover"):
                    self.err = False
                self.state, self.req = "idle", []
            self.ones = 0
        if self.state == "skip":
            self.skip -= 1
            if self.skip <= 0:
                self.state, self.req = self.after, []
            return None
        if self.state == "wdata":
            self.req.append(level)
            if len(self.req) == 33:
                data = sum(b << k for k, b in enumerate(self.req[:32]))
                if self.dp.write(self.a, data, self.req[32] == parity32(data)):
                    self.writes.append((self.a, data))
                self.state, self.req = "idle", []
            return None
        if self.err:
            return None
        if self.state == "idle":
            if level:
                self.state, self.req = "req", [1]
            return None
        self.req.append(level)                       # state 'req'
        if len(self.req) < 8:
            return None
        _, apndp, rnw, a2, a3, par, stop, park = self.req
        ok = par == ((apndp + rnw + a2 + a3) & 1) and stop == 0 and park == 1
        self.state, self.req = "idle", []
        if not (ok or self.f.get("answer_errors")) or apndp:
            self.err = True                          # no answer; nothing driven (B4.2.5)
            return None
        self.rnw, self.a = rnw, a2 | (a3 << 1)
        try:
            ack = self.dp.ack(rnw, self.a)
        except ValueError:
            self.err = True
            return None
        self.after = "idle"
        if ack == "FAULT":
            self.out = [0, 0, 1]
        elif rnw:
            v = self.dp.read(self.a)
            self.out = [1, 0, 0] + [(v >> k) & 1 for k in range(32)] + [parity32(v)]
        else:
            self.out, self.after = [1, 0, 0], "wdata"
        self.state = "out"
        return None


def _int(s, what, lo=0):
    if not s.isdigit() or int(s) < lo:
        raise ValueError(f"{what}: {s!r}")
    return int(s)


def _step(tok):
    p = tok.split(":")
    if p[0] == "lr" and len(p) in (1, 3):
        n, z = (LR, LR_IDLE) if len(p) == 1 else (_int(p[1], tok), _int(p[2], tok))
        if n < LR_MIN or z < LR_IDLE_MIN:
            raise ValueError(f"step {tok!r}: a line reset is at least {LR_MIN} cycles high and {LR_IDLE_MIN} low")
        return {"k": "lr", "n": n, "z": z, "tok": tok}
    if p[0] == "idle" and len(p) == 2:
        return {"k": "idle", "n": _int(p[1], tok, 1), "tok": tok}
    if p[0] not in ("rd", "wr") or len(p) < 2:
        raise ValueError(f"step {tok!r}")
    st = {"k": p[0], "tok": tok, "data": None, "par": False, "stop": False, "park": False, "dpar": False, "i": IDLE}
    reg = p[1]
    if p[0] == "wr":
        if "=" not in reg:
            raise ValueError(f"step {tok!r}: wr:REG=HHHHHHHH")
        reg, hx = reg.split("=", 1)
        if len(hx) != 8 or set(hx.upper()) - set("0123456789ABCDEF"):
            raise ValueError(f"step {tok!r}: the data is 8 hex digits")
        st["data"] = int(hx, 16)
    if reg not in (WRITE if p[0] == "wr" else READ):
        raise ValueError(f"step {tok!r}: register {reg!r} ({'ABORT, CTRLSTAT, SELECT' if p[0] == 'wr' else 'DPIDR, CTRLSTAT'})")
    st["reg"], st["a"] = reg, REGS[reg]
    if p[0] == "wr" and st["data"] & ~WMASK[reg]:
        raise ValueError(f"step {tok!r}: the rows write only bits 0x{WMASK[reg]:08X} of {reg} with 1 (PROFILE §3.3)")
    for q in p[2:]:
        if q in ("par", "stop", "park") or (q == "dpar" and p[0] == "wr"):
            st[q] = True
        elif q.startswith("i="):
            st["i"] = _int(q[2:], tok)
            if 0 < st["i"] < IDLE_MIN:
                raise ValueError(f"step {tok!r}: idle counts are 0 or at least {IDLE_MIN} (PROFILE §3.8)")
        else:
            raise ValueError(f"step {tok!r}: switch {q!r}")
    return st


def parse_row(line):
    t = line.split("#", 1)[0].split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN STEP... expected")
    row = {"key": t[0], "plan": t[1], "line": " ".join(t), "steps": [], "swclk_ns": 1000, "ab": None, "want": "pass"}
    i = 2
    while i < len(t):
        a = t[i]
        if a in ("--swclk", "--ab", "--want"):
            if i + 1 >= len(t):
                raise ValueError(f"row {row['key']}: {a} needs a value")
            v = t[i + 1]
            if a == "--swclk":
                row["swclk_ns"] = _int(v, "--swclk")
            elif a == "--ab":
                if v not in ("A", "B"):
                    raise ValueError(f"--ab {v}")
                row["ab"] = v
            else:
                row["want"] = v
            i += 2
        elif a.startswith("--"):
            raise ValueError(f"row {row['key']}: unknown option {a}")
        else:
            row["steps"].append(_step(a))
            i += 1
    if row["swclk_ns"] < SWCLK_MIN or row["swclk_ns"] % 2:
        raise ValueError(f"row {row['key']}: --swclk {row['swclk_ns']} (even, >= {SWCLK_MIN} ns)")
    if not row["steps"] or row["steps"][0]["k"] != "lr":
        raise ValueError(f"row {row['key']}: the first step is a line reset (ARM B4.3.3)")
    expect(row)
    return row


def expect(row):
    dp = Dp()
    cyc, answers, rx, sig, steps = [], [], [], [], []
    err = False                 # a request got no answer: only a line reset may follow
    idle_run = None             # idle cycles since the last transaction (None: none pending)

    def put(host, chip, what, n=1):
        for _ in range(n):
            cyc.append({"host": host, "chip": chip, "what": what})

    def leave_idle(tok):
        if idle_run is not None and 0 < idle_run < IDLE_MIN:
            raise ValueError(f"row {row['key']}: {idle_run} idle cycles before {tok!r}: 0 or at least {IDLE_MIN} "
                             f"(PROFILE §3.8)")

    for n, st in enumerate(row["steps"]):
        s0 = len(cyc)
        if st["k"] == "idle":
            put(0, None, "idle", st["n"])
            idle_run = None if idle_run is None else idle_run + st["n"]
            answers.append(None)
            steps.append({"i": n, "k": "idle", "s": s0})
            continue
        leave_idle(st["tok"])
        idle_run = None
        if st["k"] == "lr":
            put(1, None, "line reset", st["n"])
            put(0, None, "line reset idle", st["z"])
            err = False
            answers.append(None)
            sig.append("LINERESET")
            steps.append({"i": n, "k": "lr", "s": s0})
            continue
        if err:
            raise ValueError(f"row {row['key']}: {st['tok']!r} after a request without an answer: a line reset "
                             f"comes first (PROFILE §3.9)")
        rnw = 1 if st["k"] == "rd" else 0
        name = f"{st['k']} {st['reg']}"
        for b in req_bits(0, rnw, st["a"], st["par"], st["stop"], st["park"]):
            put(b, None, f"{name} request")
        info = {"i": n, "k": st["k"], "s": s0, "reg": st["reg"], "ack": None, "data": None}
        if st["par"] or st["stop"] or st["park"]:
            put(None, None, f"{name}: no answer", ERR_WAIT)
            err = True
            answers.append((None, None))
            if not (st["stop"] or st["park"]):       # the decoder matches Stop 0 and Park 1 only (SRD swd L051)
                sig += [SIG_NAME[(rnw, st["a"])], "NOREPLY"]
        else:
            ack = dp.ack(rnw, st["a"])
            info["ack"] = ack
            for b in ([1, 0, 0] if ack == "OK" else [0, 0, 1]):
                put(None, b, f"{name} ACK")
            sig += [SIG_NAME[(rnw, st["a"])], ack]
            if ack == "FAULT":
                put(None, None, f"{name} turnaround", 2)
                answers.append(("FAULT", None))
            elif rnw:
                v = dp.read(st["a"])
                info["data"] = v
                for k in range(32):
                    put(None, (v >> k) & 1, f"{name} data bit {k}")
                put(None, parity32(v), f"{name} parity")
                put(None, None, f"{name} turnaround", 2)
                answers.append(("OK", v))
                sig.append(f"0x{v:08x}")
            else:
                v = st["data"]
                p = parity32(v) ^ (1 if st["dpar"] else 0)
                put(None, None, f"{name} turnaround", 2)
                for k in range(32):
                    put((v >> k) & 1, None, f"{name} data bit {k}")
                put(p, None, f"{name} data parity")
                if dp.write(st["a"], v, not st["dpar"]):
                    rx.append((st["a"], v))
                answers.append(("OK", None))
                sig.append(f"0x{v:08x}")
                if st["dpar"]:
                    sig.append(f"{parity32(v)}{p}")      # SRD swd L303: computed parity, then the bit read
        info["n"] = len(cyc) - s0
        steps.append(info)
        put(0, None, "idle", st["i"])
        idle_run = st["i"]
    leave_idle("the end of the row")
    put(0, None, "final idle", END_IDLE)
    return {"cyc": cyc, "steps": steps, "answers": answers, "rx": rx, "sig": sig}


def explain(line):
    row = parse_row(line)
    e = expect(row)
    t = row["swclk_ns"]
    out = [f"row {row['key']}: {len(e['cyc'])} SWCLK cycles of {t} ns; cycle n (from 1) rises at (n - 1) * {t} + "
           f"{t // 2} ns and falls at n * {t} ns after peer time 0",
           "cycles     host drives          target drives        what"]
    i = 0
    while i < len(e["cyc"]):
        j = i
        w = e["cyc"][i]["what"].rsplit(" data bit", 1)[0]
        while j + 1 < len(e["cyc"]) and e["cyc"][j + 1]["what"].rsplit(" data bit", 1)[0] == w:
            j += 1
        seg = e["cyc"][i:j + 1]

        def txt(key):
            b = [c[key] for c in seg]
            if all(x is None for x in b):
                return "-"
            s = "".join("-" if x is None else str(x) for x in b)
            return s if len(s) <= 16 else f"{s[:6]}..{s[-6:]} ({len(s)})"
        out.append(f"{i + 1:4d}-{j + 1:<4d}  {txt('host'):<19}  {txt('chip'):<19}  {w}")
        i = j + 1
    for st, a in zip(row["steps"], e["answers"]):
        if a is not None:
            out.append(f"{st['tok']}: " + ("no answer" if a[0] is None else a[0] + (f" 0x{a[1]:08X}" if a[1] is not None else "")))
    out.append("RX (write records): " + (", ".join(f"A={a} 0x{d:08X}" for a, d in e["rx"]) or "(none)"))
    out.append("sigrok: " + " | ".join(e["sig"]))
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--explain":
        print(explain(sys.argv[2]))
    else:
        sys.exit("usage: swd_spec.py --explain 'ROW LINE'")
