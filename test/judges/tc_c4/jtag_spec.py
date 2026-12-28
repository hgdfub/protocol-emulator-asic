#!/usr/bin/env python3
"""W11-JUDGE-C4 JTAG TAP: rows and expected outcomes from the specification (docs/plans/w11/judge-c4/PROFILE.md §2).

spec_ref (line numbers of the excerpts in docs/plans/w11/judge-c4/raw/): TI SSYA002C pp. 3-5 to 3-14 (TMS and TDI
sampled on the rising TCK edge, TDO changes on the falling edge, SSYA L11-L14; instruction register status 01 in the
two least-significant bits, L121-L124; BYPASS all ones, L195-L196; identification register 32 bits with bit 0 = 1,
L160-L170); TI SN74LVTH18502A SCBS668C (Figure 1, the 16-state diagram, LVTH L290-L308; powers up in
Test-Logic-Reset with IDCODE, L42-L50; TDO active from the first fall after the entry into Shift, high impedance
from the first fall after the entry into Exit1, L74-L84; bypass captures 0, L142; other codes = BYPASS, L175; TDI
setup 3.5 ns, L258). The sigrok 0.5.3 jtag decoder's collection rule (raw/sigrok-jtag-swd-0.5.3.txt, jtag L183-L184).

parse_row(line) -> row: key, plan, line, tck_ns, ab, want, cyc = the TCK cycles [{tms, tdi, lo, hi}] (lo / hi: ns
  added to the low phase before / the high phase after the cycle's rise).
timeline(row) -> [(t_set, t_rise, t_fall)] per cycle, ns from peer time 0 (PROFILE §2.6).
Tap: the TAP of PROFILE §2.3-§2.4 at bit level: rise(tms, tdi) -> what happened; drive() -> the TDO level from the
  next TCK fall (None = released).
expect(row) -> cyc [{before, after, shift, tdo, oe}] (tdo: the bit the line must show at a shifting rise; oe: TDO
  enabled at this rise), scans [{reg, tdo, tdi}] (every scan that reaches Update), rx (the instruction register at
  each Update-IR), and what sigrok jtag 0.5.3 prints for the run: sig_states, sig_tdi, sig_tdo.
usage: jtag_spec.py --explain 'ROW LINE'   (prints the expectations of a row)"""
import sys

IDCODE = 0xA5C39001              # PROFILE §2.1
IR_LEN = 4
IR_CAPTURE = 0b0001
INS_BYPASS = 0xF
INS_IDCODE = 0xE
SETUP_MIN = 4                    # ns before the next TCK rise (T7; Q-C4-1 reading (a))
TCK_MIN = 300                    # ns: 3.33 MHz, the documented edge of the chip (LIMITS L1)
PULL = 1                         # the bench's pull level on the released TDO pad
TLR, RTI = "TEST-LOGIC-RESET", "RUN-TEST/IDLE"

# SN74LVTH18502A Figure 1: state -> (next for TMS = 0, next for TMS = 1)
NEXT = {TLR: (RTI, TLR), RTI: (RTI, "SELECT-DR-SCAN"),
        "SELECT-DR-SCAN": ("CAPTURE-DR", "SELECT-IR-SCAN"), "SELECT-IR-SCAN": ("CAPTURE-IR", TLR)}
for _x in ("DR", "IR"):
    NEXT.update({f"CAPTURE-{_x}": (f"SHIFT-{_x}", f"EXIT1-{_x}"), f"SHIFT-{_x}": (f"SHIFT-{_x}", f"EXIT1-{_x}"),
                 f"EXIT1-{_x}": (f"PAUSE-{_x}", f"UPDATE-{_x}"), f"PAUSE-{_x}": (f"PAUSE-{_x}", f"EXIT2-{_x}"),
                 f"EXIT2-{_x}": (f"SHIFT-{_x}", f"UPDATE-{_x}"), f"UPDATE-{_x}": (RTI, "SELECT-DR-SCAN")})


class Tap:
    """PROFILE §2.4 T1-T6. fault (calibration only): bypass_one (bypass captures 1), no_ir_update (Update-IR
    leaves the instruction as it was)"""

    def __init__(self, fault=None):
        self.state, self.ins, self.sh, self.n = TLR, INS_IDCODE, 0, 1
        self.f = fault or {}

    def rise(self, tms, tdi):
        before = self.state
        ev = {"before": before, "shift": False, "tdo": None, "update_ir": None}
        if before == "CAPTURE-IR":                                  # T2
            self.sh, self.n = IR_CAPTURE, IR_LEN
        elif before == "CAPTURE-DR":
            if self.ins == INS_IDCODE:
                self.sh, self.n = IDCODE, 32
            else:
                self.sh, self.n = (1 if self.f.get("bypass_one") else 0), 1
        elif before in ("SHIFT-IR", "SHIFT-DR"):                    # T3
            ev["shift"], ev["tdo"] = True, self.sh & 1
            self.sh = (self.sh >> 1) | ((tdi & 1) << (self.n - 1))
        self.state = ev["after"] = NEXT[before][1 if tms else 0]    # T1
        if self.state == "UPDATE-IR":                               # T6
            ev["update_ir"] = self.sh & 15
            if not self.f.get("no_ir_update"):
                self.ins = self.sh & 15
        elif self.state == TLR:
            self.ins = INS_IDCODE
        return ev

    def drive(self):
        """T4: enabled while in Shift, from the fall after the entry to the fall after the entry into Exit1"""
        return (self.sh & 1) if self.state in ("SHIFT-IR", "SHIFT-DR") else None


def _int(s, what, lo=None):
    if not s.isdigit() or (lo is not None and int(s) < lo):
        raise ValueError(f"{what}: {s!r}")
    return int(s)


def _c(tms, tdi=0):
    return {"tms": tms, "tdi": tdi, "lo": 0, "hi": 0}


def _scan(tok, p, state):
    kind = p[0]
    if len(p) < 2 or "=" not in p[1]:
        raise ValueError(f"step {tok!r}: {kind}:N=HEX")
    ns, hx = p[1].split("=", 1)
    n = _int(ns, f"step {tok!r}: length", 1)
    try:
        val = int(hx, 16)
    except ValueError:
        raise ValueError(f"step {tok!r}: not hex: {hx!r}") from None
    if n > 64 or val >> n:
        raise ValueError(f"step {tok!r}: {hx} does not fit {n} bits (1-64)")
    pk = pm = pe = None
    esel = False
    stops = {}
    for q in p[2:]:
        if q == "e=sel":
            esel = True
        elif q.startswith("p=") and "," in q and pk is None:
            a, b = q[2:].split(",", 1)
            pk, pm = _int(a, f"step {tok!r}: {q}", 1), _int(b, f"step {tok!r}: {q}", 1)
            if pk >= n:
                raise ValueError(f"step {tok!r}: p=K needs K < N (a pause after the last bit is pe=M)")
        elif q.startswith("pe=") and pe is None:
            pe = _int(q[3:], f"step {tok!r}: {q}", 1)
        elif q[:3] in ("sl=", "sh=") and "," in q:
            a, b = q[3:].split(",", 1)
            k, ns_ = _int(a, f"step {tok!r}: {q}", 1), _int(b, f"step {tok!r}: {q}", 1)
            if k > n:
                raise ValueError(f"step {tok!r}: {q}: bit {k} of {n}")
            stops[(q[:2], k)] = ns_
        else:
            raise ValueError(f"step {tok!r}: modifier {q!r}")
    if state == RTI:
        pre = [1, 0, 0] if kind == "dr" else [1, 1, 0, 0]
    elif state == "SELECT-DR-SCAN":
        pre = [0, 0] if kind == "dr" else [1, 0, 0]
    else:
        raise ValueError(f"step {tok!r}: a scan starts in Run-Test/Idle (or after e=sel), not in {state}")
    out = [_c(t) for t in pre]
    for k in range(1, n + 1):
        c = _c(1 if k in (n, pk) else 0, (val >> (k - 1)) & 1)
        c["lo"], c["hi"] = stops.get(("sl", k), 0), stops.get(("sh", k), 0)
        out.append(c)
        if k == pk:
            out += [_c(0)] * pm + [_c(1), _c(0)]
    if pe is not None:
        out += [_c(0)] * pe + [_c(1)]
    out += [_c(1), _c(1 if esel else 0)]
    return [dict(c) for c in out]


def _step(tok, state):
    p = tok.split(":")
    if p[0] in ("ir", "dr"):
        return _scan(tok, p, state)
    # rst, rti, w: the stops sl=K,NS / sh=K,NS count the cycles of the step (K from 1; fix 1, PROFILE §2.8)
    stops = [q for q in p[1:] if q[:3] in ("sl=", "sh=") and "," in q]
    p = [q for q in p if q not in stops]
    if p[0] == "rst" and len(p) <= 2:
        out = [_c(1) for _ in range(_int(p[1], f"step {tok!r}", 1) if len(p) == 2 else 5)]
    elif p[0] == "rti" and len(p) == 2:
        out = [_c(0) for _ in range(_int(p[1], f"step {tok!r}", 1))]
    elif p[0] == "w" and len(p) == 2:
        tms, _, tdi = p[1].partition("/")
        tdi = tdi or "0" * len(tms)
        if not tms or set(tms + tdi) - {"0", "1"} or len(tdi) != len(tms):
            raise ValueError(f"step {tok!r}: w:TMSBITS[/TDIBITS], the same number of 0/1 characters")
        out = [_c(int(a), int(b)) for a, b in zip(tms, tdi)]
    else:
        raise ValueError(f"step {tok!r}")
    for q in stops:
        a, b = q[3:].split(",", 1)
        k, ns_ = _int(a, f"step {tok!r}: {q}", 1), _int(b, f"step {tok!r}: {q}", 1)
        if k > len(out):
            raise ValueError(f"step {tok!r}: {q}: cycle {k} of {len(out)}")
        out[k - 1]["lo" if q[:2] == "sl" else "hi"] = ns_
    return out


def parse_row(line):
    t = line.split("#", 1)[0].split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN STEP... expected")
    row = {"key": t[0], "plan": t[1], "line": " ".join(t), "steps": [], "tck_ns": 1000, "ab": None, "want": "pass"}
    i = 2
    while i < len(t):
        a = t[i]
        if a in ("--tck", "--ab", "--want"):
            if i + 1 >= len(t):
                raise ValueError(f"row {row['key']}: {a} needs a value")
            v = t[i + 1]
            if a == "--tck":
                row["tck_ns"] = _int(v, "--tck")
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
            row["steps"].append(a)
            i += 1
    if row["tck_ns"] < TCK_MIN or row["tck_ns"] % 2:
        raise ValueError(f"row {row['key']}: --tck {row['tck_ns']} (even, >= {TCK_MIN} ns)")
    if not row["steps"]:
        raise ValueError(f"row {row['key']}: no steps")
    cyc, state = [], TLR
    for n, tok in enumerate(row["steps"]):
        if state == "SELECT-DR-SCAN" and cyc and tok.split(":")[0] not in ("ir", "dr"):
            raise ValueError(f"row {row['key']}: step {tok!r} begins in Select-DR-Scan: only a scan step (ir, dr) "
                             f"may begin there (PROFILE §2.8)")
        for c in _step(tok, state):
            c["step"] = n
            cyc.append(c)
            state = NEXT[state][c["tms"]]
    if state == "SELECT-DR-SCAN":
        raise ValueError(f"row {row['key']}: the row ends in Select-DR-Scan")
    row["cyc"] = cyc
    return row


def timeline(row):
    half, t, out = row["tck_ns"] // 2, 0, []
    for c in row["cyc"]:
        r = t + half + c["lo"]
        f = r + half + c["hi"]
        out.append((t, r, f))
        t = f
    return out


def _sig(reg, what, col):
    b = "".join(str(x) for x in col[1:])            # SRD jtag: the newest collected sample is dropped
    return f"{reg} {what}: {b} (0x{int('0' + b, 2):x}), {len(b)} bits"


def expect(row, fault=None):
    tap = Tap(fault)
    dec = RTI                                        # the decoder's own start state (SRD jtag L096)
    cyc, scans, rx, st, s_tdi, s_tdo = [], [], [], [], [], []
    cur, c_tdi, c_tdo = None, [], []
    for i, c in enumerate(row["cyc"]):
        line = tap.drive()
        ev = tap.rise(c["tms"], c["tdi"])
        cyc.append({"before": ev["before"], "after": ev["after"], "shift": ev["shift"], "tdo": ev["tdo"],
                    "oe": 1 if ev["shift"] else 0, "step": c.get("step")})
        if ev["shift"]:
            cur = cur or {"reg": ev["before"][-2:], "tdo": [], "tdi": []}
            cur["tdo"].append(ev["tdo"])
            cur["tdi"].append(c["tdi"])
        if ev["after"].startswith("UPDATE-"):
            scans.append(cur or {"reg": ev["after"][-2:], "tdo": [], "tdi": []})
            cur = None
        if ev["update_ir"] is not None:
            rx.append(ev["update_ir"])
        # what sigrok jtag 0.5.3 makes of the same lines (its state walk starts in Run-Test/Idle; it collects TDI
        # and TDO at every rise whose old state is Shift or Exit1 and prints them, the newest dropped, at Update)
        dold, dec = dec, NEXT[dec][c["tms"]]
        if i > 0:
            st.append(dold)
        if dold.startswith(("SHIFT-", "EXIT1-")):
            c_tdi.insert(0, c["tdi"])
            c_tdo.insert(0, PULL if line is None else line)
        if dec.startswith("UPDATE-"):
            s_tdi.append(_sig(dec[-2:], "TDI", c_tdi))
            s_tdo.append(_sig(dec[-2:], "TDO", c_tdo))
            c_tdi, c_tdo = [], []
    return {"cyc": cyc, "scans": scans, "rx": rx, "sig_states": st, "sig_tdi": s_tdi, "sig_tdo": s_tdo}


def explain(line):
    row = parse_row(line)
    e = expect(row)
    tl = timeline(row)
    out = [f"row {row['key']}: {len(row['cyc'])} TCK cycles of {row['tck_ns']} ns; times from peer time 0",
           "cycle  step            rise_ns  TMS TDI  state after the rise  TDO at the rise"]
    for i, (c, x) in enumerate(zip(row["cyc"], e["cyc"])):
        tdo = str(x["tdo"]) if x["shift"] else "released"
        out.append(f"{i:5d}  {row['steps'][c['step']][:14]:<14}  {tl[i][1]:7d}   {c['tms']}   {c['tdi']}   "
                   f"{x['after']:<20}  {tdo}")
    for i, s in enumerate(e["scans"]):
        v = sum(b << k for k, b in enumerate(s["tdo"]))
        out.append(f"scan {i}: {s['reg']} {len(s['tdo'])} bits, TDO value 0x{v:X} (first bit = bit 0)")
    out.append("RX (IR records): " + (" ".join(f"{v:X}" for v in e["rx"]) or "(none)"))
    out += ["sigrok: " + t for t in e["sig_tdo"]]
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--explain":
        print(explain(sys.argv[2]))
    else:
        sys.exit("usage: jtag_spec.py --explain 'ROW LINE'")
