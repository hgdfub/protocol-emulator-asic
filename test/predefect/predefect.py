"""W3-P: the pre-registered defect on the reference model (W3 plan row W3-P; design v1:288, G-G; isa 8.16.5).
The expectation is docs/plans/w3-predefect-tdd/preregistration.txt (committed before any run); this module is its
code form plus the helpers of run_predefect.py. Standard library only.

shadow_source(src): fw/i2c/i2c_master.s with one line `INIT vp1, LOW` before the START's SETV vp1=0 (isa 8.11.2:
  the peer master decides when the exchange starts); the source must hold that START line exactly once.
CONFIG[clk]: the host configuration of README-B9 section 6 (Fm 1.5/1.0 us) and the shadow window E, L.
expected_cycle / expected_latch / init_lag: section 2 and 4 of the pre-registration.
start_time, first_scl_rise_after_start, scl_fall_after_start: from the bus change lists (ns) of a stimulus.
pad_events: bus change lists -> tools/modelrun pad events (uio_in_2 = SCL, uio_in_3 = SDA), shifted.
compare_latch / compare_empty: the latch export (strings "0x..") against the expectation.
"""
import math

LAMBDA = 3
START_LINE = "        SETV vp1=0                  ; START: SDA falls while SCL is high"
INIT_LINE = ("        INIT vp1, LOW               ; W3-P SHADOW build: wait for the peer's START (isa 8.11.3), "
             "the only added line")
SCL_PAD, SDA_PAD = "uio_in_2", "uio_in_3"
PC_BIT_WAIT, PC_INB_SS, PC_INIT = 0x14, 0x1C, 0x0E

CONFIG = {
    20: {"nco_per": 0x1900, "nco_h": 0x2E00, "P": 25, "H": 46, "E": 26, "L": 1, "tr": 46875},
    25: {"nco_per": 0x1400, "nco_h": 0x2400, "P": 20, "H": 36, "E": 20, "L": 1, "tr": 37500},
}


def shadow_source(src):
    lines = src.splitlines()
    idx = [i for i, l in enumerate(lines) if l == START_LINE]
    if len(idx) != 1:
        raise ValueError(f"the START line must occur once in the master source (found {len(idx)})")
    i = idx[0]
    return "\n".join(lines[:i] + [INIT_LINE] + lines[i:]) + ("\n" if src.endswith("\n") else "")


def expected_cycle(t_rise_ns, clk):
    c = CONFIG[clk]
    a = t_rise_ns // clk + 2
    return a + math.ceil(c["H"]) + 2 + LAMBDA + c["L"]


def expected_latch(clk, t_rise_ns):
    c = CONFIG[clk]
    return {"LATCH.KIND": 1, "LATCH.CORE": 0, "LATCH.VPIN": 0, "LATCH.EXPECTED": 0, "LATCH.OBSERVED": 1,
            "LATCH.ERR": min(c["L"] + 1, 255), "LATCH.CODE": 0, "LATCH.PC": PC_BIT_WAIT,
            "LATCH.CYCLE": expected_cycle(t_rise_ns, clk)}


def init_lag(clk):
    return math.ceil(CONFIG[clk]["H"]) + 3


def _level(ch, t):
    v = ch[0][1]
    for tc, vc in ch:
        if tc <= t:
            v = vc
        else:
            break
    return v


def start_time(scl, sda):
    """The first START: SDA falls while SCL is high."""
    for i in range(1, len(sda)):
        t, v = sda[i]
        if v == 0 and sda[i - 1][1] == 1 and _level(scl, t) == 1:
            return t
    return None


def first_scl_rise_after_start(scl, sda):
    t0 = start_time(scl, sda)
    if t0 is None:
        return None
    for i in range(1, len(scl)):
        t, v = scl[i]
        if t > t0 and v == 1 and scl[i - 1][1] == 0:
            return t
    return None


def scl_fall_after_start(scl, sda, n):
    """The n-th SCL fall after the first START (n = 1: the fall that ends the START's hold)."""
    t0 = start_time(scl, sda)
    if t0 is None:
        return None
    falls = [t for i, (t, v) in enumerate(scl) if i > 0 and t > t0 and v == 0 and scl[i - 1][1] == 1]
    return falls[n - 1] if len(falls) >= n else None


def pad_events(scl, sda, offset_ns):
    ev = []
    for ch, pad in ((scl, SCL_PAD), (sda, SDA_PAD)):
        for i, (t, v) in enumerate(ch):
            ev.append((0 if i == 0 else int(t) + offset_ns, pad, int(v)))
    return ev


def _val(x):
    return int(x, 16) if isinstance(x, str) else int(x)


def compare_latch(got, exp):
    out = []
    for k, v in exp.items():
        g = got.get(k)
        if g is None or _val(g) != v:
            out.append(f"{k}: got {g}, pre-registered {v} (0x{v:X})")
    return out


def compare_empty(export):
    out = []
    if _val(export.get("LATCH.KIND", "0x0")) != 0:
        out.append(f"LATCH.KIND {export.get('LATCH.KIND')}: the latch is not empty")
    if _val(export.get("DIVCNT", "0x0")) != 0:
        out.append(f"DIVCNT {export.get('DIVCNT')}: divergences were counted")
    return out
