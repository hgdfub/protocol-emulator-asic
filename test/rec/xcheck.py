"""Cross-checks of a recorded STREAM tape (docs/plans/w6-c5/README.md §7). tools/ditto/encode.py is used here only to
compare, word by word, never as a tape source.

X1: encode.py on the chip's own per-cycle M (probe chip_m), Q (tape §6.2 L800-807 formed from the pin log and the
    probe: uo_out[6:0] with bit j forced to 0 while uo_out[j] selects code 15-19, uio_out, uio_oe, core PCs) and the
    tape's own OPs, MARKs and PAIR settings, closed at the tape's e.
X2: the reference model (tools/modelrun script run by 'ditto record --gap 1') on the same pins (V) and the same OPs,
    then encode.py: the model's tape of the same run.
compare: equal, or the first differing word with its record and cycle (from the recorded tape's decode)."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools", "ditto"))
import encode as enc  # noqa: E402

PAD_NAMES = [f"ui_in_{i}" for i in range(5)] + [f"uio_in_{i}" for i in range(8)]


def _rec_of(tape, i):
    best = None
    for r in (tape.recs if tape is not None else []):
        if r[0] <= i:
            best = r
        else:
            break
    return best


def compare(a, b, tape):
    """a: the recorded tape's words; b: the cross-check's words; tape: a's decode (for record and cycle)."""
    n = min(len(a), len(b))
    for i in range(n):
        if a[i] != b[i]:
            r = _rec_of(tape, i)
            where = f"record {r[2]} at word {r[0]}, cycle {r[1]}" if r else "no record"
            return False, f"word {i}: recorded 0x{a[i]:04X}, cross-check 0x{b[i]:04X} ({where})"
    if len(a) != len(b):
        return False, f"length {len(a)} recorded vs {len(b)} cross-check (equal through word {n - 1})"
    return True, f"{len(a)} words equal"


def q_of(uo, uioo, uioe, osel_codes, pcs):
    v = uo & 0x7F
    for j in range(7):
        if 15 <= osel_codes[j] <= 19:
            v &= ~(1 << j)
    return v | ((uioo & 0xFF) << 7) | ((uioe & 0xFF) << 15) | ((pcs[0] & 0xFF) << 23) | ((pcs[1] & 0xFF) << 31) \
        | ((pcs[2] & 0xFF) << 39)


def host_events(tape):
    """pairs, marks and pstream changes for encode.encode from the recorded tape."""
    pairs = []
    for c, p in tape.pairs:
        pairs.append((c, ((p >> 4) & 15, p & 15) if (p >> 9) & 1 else None))
    marks = list(tape.marks)
    pst, cur = [], 12
    for c, pt, pn, seq, misr in tape.cps:
        if pn != cur:
            pst.append((c - 1, pn))
            cur = pn
    return pairs, marks, pst


def x1_words(tape, r, m_col, pins, osel_cols, pc_cols):
    """encode.py words from the chip's per-cycle M (m_col, sim cycles), Q and the tape's OPs; c = sim cycle - r."""
    e = tape.e
    ops = dict(tape.ops)
    rows = []
    for c in range(e):
        n = r + c
        q = q_of(pins.uo[n], pins.uioo[n], pins.uioe[n], [col[n] for col in osel_cols], [col[n] for col in pc_cols])
        rows.append(enc.Row(m_col[n], m_col[n], ops.get(c), q))
    pairs, marks, pst = host_events(tape)
    return enc.encode(rows, tape.design_id, close=e, pairs=pairs, marks=marks, pstream=pst).words


def x2_script(pins, r, tape, e, period):
    out = [f"# W6-C5 X2: the recorded run's pins (V) and OPs on the reference model; R = sim cycle {r}",
           f"period {period}", f"run {e}"]
    for c, (t, a, d) in sorted(tape.ops):
        out.append(f"op {c} raw {t} 0x{a:03X} 0x{d:04X}")
    for p in range(e):
        n = r + p
        for b in range(13):
            cur = (pins.ui[n] >> b) & 1 if b < 5 else (pins.uio[n] >> (b - 5)) & 1
            if p == 0:
                prev = 0
            else:
                pn = n - 1
                prev = (pins.ui[pn] >> b) & 1 if b < 5 else (pins.uio[pn] >> (b - 5)) & 1
            if cur != prev:
                out.append(f"pad {p * period} {PAD_NAMES[b]} {cur}")
    return "\n".join(out) + "\n"


def x2_words(script_path, trace_path, ditto_exe, tape):
    """run the model (ditto record --gap 1), then encode.py on its trace; (words, log)."""
    p = subprocess.run([ditto_exe, "record", script_path, trace_path, "--gap", "1"], capture_output=True, text=True,
                       timeout=3600)
    log = (p.stdout + p.stderr).strip()
    if p.returncode != 0:
        return None, f"ditto record rc {p.returncode}: {log[-500:]}"
    _, rows = enc.read_trace(trace_path)
    pairs, marks, pst = host_events(tape)
    return enc.encode(rows, tape.design_id, close=tape.e, pairs=pairs, marks=marks, pstream=pst).words, log
