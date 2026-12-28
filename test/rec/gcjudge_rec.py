#!/usr/bin/env python3
"""W7-A3: the G-C judge of a row recorded on the merged bench (role 乙; docs/plans/w7-a3/README.md §2 "S21 toggle
exemption"; ruling W7-112 (3)).

  gcjudge_rec.py --dir RUNDIR --want pass|red:J --k-trace K

Runs docs/plans/w7-a2/gc/gc_judge.py (frozen, unchanged) on the run folder, with one change in this process only:
when K = 0 (the spi-fast family, (W, k_trace) = (4, 0), tape §12.7 :1550) the toggle check c6
(test/judges/pads.toggle_violations, called by gc_judge.py and gci2c.py) does not see the five trace-port pads of the
map, uo_out[0] (FRAME) and uo_out[1], [2], [3], [5] (TRACE[0-3]): v1:460 and tape §10.1 :1271 exempt the trace port
from the pad-toggle limit (S21); at k_trace = 0 a trace pad may change every cycle. Every other pad, uo_out[4] and
every uio pad included, is checked as before, and at K >= 1 nothing is removed (a trace pad changes at most every
2^K cycles, within the limit).
Before gc_judge.py reads the run folder, RUNDIR/pins.vcd is cut at result.json gc_end_ps (gc_rec.py: the simulation
time when gc_tests.run_case returned, where W7-N2's dump ended; README §9): the record epilogue after it (RECCLOSE,
the REC_STAT polls) is not part of the G-C case, and the judge view's end (gc_judge.py:97, the UART transmit segment)
must move by the row's shift only (batch 1, W-02.9E1.3M.p25). The uncut dump is kept as pins-full.vcd; one line
'GCJUDGEREC cut pins.vcd at <ps> ps ...'. No gc_end_ps, a cut after the dump's end or off the timescale grid: exit 2,
gc_judge.py not run. Exit status and output are otherwise gc_judge.py's."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..")))
for _d in ("docs/plans/w7-a2/gc", "test/host", "test/judges", "test/proto_model", "fw/host"):
    _p = os.path.join(REPO, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)
import pads  # noqa: E402
import vcd1  # noqa: E402

TRACE_PADS = ("uo_out_0", "uo_out_1", "uo_out_2", "uo_out_3", "uo_out_5")


def s21_wave(wave, k_trace):
    """the pad view c6 sees: without the trace pads when k_trace = 0, else the view itself."""
    if k_trace != 0:
        return wave
    keep = {n: wave.changes(n) for n in wave.names() if n not in TRACE_PADS}
    return vcd1.Wave(keep, wave.end_time, getattr(wave, "timescale_ps", 1000))


def install(k_trace):
    """replace pads.toggle_violations in this process by the S21 view of it; returns the original."""
    orig = pads.toggle_violations

    def toggle_violations(wave, clk_ns, events, rst_low):
        return orig(s21_wave(wave, k_trace), clk_ns, events, rst_low)
    pads.toggle_violations = toggle_violations
    return orig


UNITS_PS = {"ps": 1, "ns": 1000, "us": 10 ** 6, "ms": 10 ** 9, "s": 10 ** 12}


def cut_vcd(text, cut_ps):
    """(text cut at cut_ps, number of body lines dropped): every line up to and including the changes at the last
    time stamp <= the cut, then '#<cut>' when no stamp is at the cut. ValueError when the cut is not a whole number of
    timescale units or lies after the dump's last stamp."""
    m = re.search(r"\$timescale\s+(\d+)\s*([a-z]+)\s+\$end", text)
    if not m or m.group(2) not in UNITS_PS:
        raise ValueError("no $timescale in ps..s")
    ts = int(m.group(1)) * UNITS_PS[m.group(2)]
    if cut_ps % ts:
        raise ValueError(f"cut {cut_ps} ps is not a whole number of timescale units ({ts} ps)")
    cut = cut_ps // ts
    head, sep, body = text.partition("$enddefinitions")
    if not sep:
        raise ValueError("no $enddefinitions")
    lines = body.split("\n")
    last = max((int(x[1:]) for x in lines if x.startswith("#") and x[1:].isdigit()), default=None)
    if last is None or cut > last:
        raise ValueError(f"cut {cut_ps} ps after the dump's last stamp ({None if last is None else last * ts} ps)")
    keep = []
    for i, x in enumerate(lines):
        if x.startswith("#") and x[1:].isdigit() and int(x[1:]) > cut:
            dropped = sum(1 for y in lines[i:] if y.strip())
            stamp = [y for y in keep if y.startswith("#") and y[1:].isdigit()]
            if not stamp or int(stamp[-1][1:]) != cut:
                keep.append(f"#{cut}")
            return head + sep + "\n".join(keep) + "\n", dropped
        keep.append(x)
    return text, 0


def prepare(rundir):
    """(ok, message): RUNDIR/pins.vcd cut at result.json gc_end_ps, the original kept as pins-full.vcd."""
    try:
        res = json.load(open(os.path.join(rundir, "result.json")))
        end = res.get("gc_end_ps")
        if not isinstance(end, int) or isinstance(end, bool):
            return False, f"GCJUDGEREC REFUSE result.json gc_end_ps is {end!r}, not an integer"
        vp = os.path.join(rundir, "pins.vcd")
        text = open(vp).read()
        out, n = cut_vcd(text, end)
    except (OSError, ValueError) as e:
        return False, f"GCJUDGEREC REFUSE {type(e).__name__}: {e}"
    os.replace(vp, os.path.join(rundir, "pins-full.vcd"))
    with open(vp, "w") as f:
        f.write(out)
    return True, f"GCJUDGEREC cut pins.vcd at {end} ps (result.json gc_end_ps), dropped {n} lines after it"


def main(argv):
    if "--k-trace" not in argv:
        print("usage: gcjudge_rec.py --dir RUNDIR --want pass|red:J --k-trace K", file=sys.stderr)
        return 2
    i = argv.index("--k-trace")
    k = int(argv[i + 1])
    rest = argv[:i] + argv[i + 2:]
    d = rest[rest.index("--dir") + 1] if "--dir" in rest else None
    ok, msg = prepare(d) if d else (False, "GCJUDGEREC REFUSE no --dir")
    print(msg, flush=True)
    if not ok:
        return 2
    install(k)
    import gc_judge
    return gc_judge.main(rest)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
