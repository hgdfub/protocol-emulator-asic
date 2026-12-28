"""N9: the harness's own consistency checks on the stimuli it computes (W3 WP8b sub-plan 4.1 N9; author-check;
calibrated with channel 2's peer-i2c and peer-spi cases in B6). Every function returns a list of findings (empty =
pass); a finding is a string naming the place.

(a) stim_uart_findings(rows, frames, n, parity, bit_ns): the open-loop UART stimulus, decoded by sigrok on the
    judge view's uart_rx (sigrok_uart_rows), shows what was sent. Per frame of `frames` (the C7 list plus a "kind"
    per frame, uartstim kinds): good -> one rx-data row with the data and no rx-parity-err, rx-warnings or rx-break
    row inside the frame; parity_error -> an rx-parity-err row; frame_error -> an rx-warnings "Frame error" row;
    break -> rx-warnings "Frame error" and an rx-break row (isa:6748-6751; plus PE for odd parity is allowed, not
    required); short_low -> rx-warnings "Frame error" and no rx-break row (isa:6752-6754, the EX2 divergence). A
    row belongs to the latest frame that started at or before the row's start (frame_rows).
    EX2 (W4; owner ruling 2026-11-19, batch W4-1 item 2; contract docs/plans/w4-ex2/pregate/CONTRACT.md): a frame
    with "ex2" true (selected by the EX2 predicate, test/proto_model/ex2.py) is judged by the entry's replacement
    rule clause (b) instead of its kind's rule: ex2_clause_b_findings(rows, t0, sigrok) - exactly one rx-data row of
    value 0, exactly one rx-warnings "Frame error" at sigrok's first stop-bit sample (pd.py's putg range around it),
    rx-parity-err iff the parity is odd, no rx-break. A selected frame written as another kind than short_low is a
    finding too. uart_options() gives the options of the sigrok call sigrok_uart_rows makes; pd_break_min() and
    pd_stop_sample() are pd.py 0.5.3's formulas (L223, L232-233, L432-435, L515-520).
(b) the fixed-point convergence: fp.py (FPResult.converged; a non-converged replay is a failure).
(c) peer_i2c_findings(view, mode) and peer_spi_findings(view, spi, clk_ns): the peer rules of the WP8b-A brief
    (BRIEF-CH2-WP8B-A.txt "Peer cases") with the rulings PI-1, PS-1, PS-2 (wp8b-a-rulings.txt):
    peer-i2c (chip = master, peer = slave): a peer SDA change is a bus SDA edge while the chip does not hold
      SDA low; an SDA edge in the same ns as a chip drive change on SDA is the chip's (PI-1). Each peer change
      happens while bus SCL is low, at or after the SCL fall, and at least tSU;DAT (250 / 100 ns) before the next
      SCL rise. If the peer stretches (bus SCL low while the chip has released SCL, ending in an SCL rise the
      chip did not make), its last SDA change before that rise comes at least 1250 / 400 ns before it.
    peer-spi: for every bit of every CS-low interval (closed, ruling N4-2), spi_miso carries the bit from at most
      (h - 2) cycles after the bit's launching SCK edge until the next launching edge and the complement before;
      launching edge: CPHA 0 the trailing edge before the bit (the CS fall for the first bit of the interval;
      PS-1 for later words), CPHA 1 the bit's leading edge. The bit is the MISO level just before the next
      launching edge; for the last bit of an interval, just before its sampling edge (CPHA 0 leading, CPHA 1
      trailing), and MISO is not judged after it (PS-2).
(d) outer_side_findings(pad_wave, view, pins): the judge view's outer side is the test-bench stimulus: every
    line the chip does not drive at a time equals the pad's uio_in / ui_in level there (not v_*, V-13), and no
    v_* wire is in the view.
"""
import math
import re
import subprocess

import pm

T_SU_DAT = {"Sm": 250, "Fm": 100}
T_SU_STRETCH = {"Sm": 1250, "Fm": 400}
N9_CLASSES = ("rx-data", "rx-parity-err", "rx-warnings", "rx-break")
SIGROK_STOP_BITS = 1.0           # pd.py L107-108: the default; sigrok_uart_rows does not pass stop_bits
SIGROK_PARITIES = ("none", "odd", "even")    # the chip's (isa:6770); pd.py's zero, one, ignore are not used here


# ---------------------------------------------------------------- (a)

def uart_options(baud, n, parity):
    """The options of the sigrok call sigrok_uart_rows(vcd, baud, n, parity) makes (stop_bits: the default it
    leaves). EX2's predicate and clause (b) take exactly these."""
    return {"baudrate": int(round(baud)), "data_bits": n, "parity": parity, "stop_bits": SIGROK_STOP_BITS}


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def check_sigrok_options(o):
    """-> (baudrate, data_bits, parity, stop_bits) of a sigrok option dict; ValueError when one is missing or not
    usable (EX2 contract, "Common inputs"). stop_bits defaults to 1.0."""
    if not isinstance(o, dict):
        raise ValueError(f"sigrok options {o!r}: want a dict")
    b, n, p, sb = o.get("baudrate"), o.get("data_bits"), o.get("parity"), o.get("stop_bits", SIGROK_STOP_BITS)
    if not _is_int(b) or b <= 0:
        raise ValueError(f"sigrok baudrate {b!r}: want a positive whole number")
    if not _is_int(n) or not 5 <= n <= 9:
        raise ValueError(f"sigrok data_bits {n!r}: want 5..9")
    if p not in SIGROK_PARITIES:
        raise ValueError(f"sigrok parity {p!r}: want one of {SIGROK_PARITIES}")
    if isinstance(sb, bool) or not isinstance(sb, (int, float)):
        raise ValueError(f"sigrok stop_bits {sb!r}: want a number")
    return b, n, p, float(sb)


def pd_break_min(sigrok, samplerate=10**9):
    """break_min_sample_count of pd.py 0.5.3 (L223 bit_width, L515-520), the same float operations in the same
    order: a low of at least this many samples is a Break."""
    b, n, p, sb = check_sigrok_options(sigrok)
    bit_width = float(samplerate) / float(b)
    frame_samples = 1
    frame_samples += n
    frame_samples += 0 if p == "none" else 1
    frame_samples += sb
    frame_samples *= bit_width
    return math.ceil(frame_samples)


def pd_stop_sample(t0, sigrok, samplerate=10**9):
    """The sample at which pd.py 0.5.3 reads the first stop bit of a frame starting (frame_start) at sample t0:
    ceil(t0 + (bit_width - 1) / 2 + bitnum bit_width), bitnum = 1 + data_bits (+ 1 with parity) (L232-233,
    L432-435)."""
    b, n, p, _ = check_sigrok_options(sigrok)
    bit_width = float(samplerate) / float(b)
    bitnum = 1 + n + (0 if p == "none" else 1)
    bitpos = t0 + (bit_width - 1) / 2.0
    bitpos += bitnum * bit_width
    return math.ceil(bitpos)


def _hex_value(text):
    try:
        return int(text, 16)
    except ValueError:
        return None


def ex2_clause_b_findings(rows, t0, sigrok, samplerate=10**9):
    """EX2 replacement rule, clause (b) (docs/plans/w4-ex2/README.md section 6; contract
    docs/plans/w4-ex2/pregate/CONTRACT.md "B"): sigrok still judges the selected frame, except for the Break class.
    rows: the frame's sigrok rows (start, end, class, text) in samples; rows of classes N9 does not read and rows
    starting before t0 are ignored. t0: the frame's start edge (sigrok's frame_start). -> findings (empty = pass)."""
    check_sigrok_options(sigrok)
    if not _is_int(t0):
        raise ValueError(f"t0 {t0!r}: want a whole sample number")
    mine = []
    for r in rows:
        if not isinstance(r, (list, tuple)) or len(r) != 4:
            raise ValueError(f"sigrok row {r!r}: want (start, end, class, text)")
        a, e, c, txt = r
        if not (_is_int(a) and _is_int(e) and a <= e and isinstance(c, str) and isinstance(txt, str)):
            raise ValueError(f"sigrok row {r!r}: want whole start <= end, class and text strings")
        if a >= t0 and c in N9_CLASSES:
            mine.append((a, e, c, txt))
    out = []
    data = [r for r in mine if r[2] == "rx-data"]
    if len(data) != 1 or _hex_value(data[0][3]) != 0:
        out.append(f"rx-data {[r[3] for r in data]}: want exactly one, of value 0")
    s = pd_stop_sample(t0, sigrok, samplerate)
    bw = float(samplerate) / float(sigrok["baudrate"])
    want = (s - math.floor(bw / 2.0), s + math.ceil(bw / 2.0))            # pd.py putg, L175-177
    warn = [r for r in mine if r[2] == "rx-warnings"]
    if not (len(warn) == 1 and warn[0][3] == "Frame error" and (warn[0][0], warn[0][1]) == want):
        out.append(f"rx-warnings {[(r[0], r[1], r[3]) for r in warn]}: want exactly one 'Frame error' at sigrok's "
                   f"first stop-bit sample {s}, i.e. {want[0]}-{want[1]}")
    pe = [r for r in mine if r[2] == "rx-parity-err"]
    want_pe = 1 if sigrok["parity"] == "odd" else 0
    if len(pe) != want_pe:
        out.append(f"rx-parity-err rows {[(r[0], r[1]) for r in pe]}: want {want_pe} (parity {sigrok['parity']}, "
                   f"all-0 data and parity bit 0)")
    brk = [r for r in mine if r[2] == "rx-break"]
    if brk:
        out.append(f"rx-break rows {[(r[0], r[1]) for r in brk]}: want none for an EX2-selected frame")
    return out


def frame_rows(rows, frames):
    """rows -> per frame: each row belongs to the latest frame that started at or before the row's start."""
    starts = [f["start_ns"] for f in frames]
    per = [[] for _ in frames]
    for r in rows:
        i = max((k for k, s in enumerate(starts) if s <= r[0]), default=None)
        if i is not None:
            per[i].append(r)
    return per


def sigrok_uart_rows(vcd_path, baud, n, parity):
    """sigrok-cli uart on the line uart_rx of a judge-view VCD: [(start_ns, end_ns, class, text)] for the
    classes N9 (a) reads. The VCD's timescale must be 1 ns (vcd1.to_vcd_text): samplenum = ns."""
    rows = []
    o = uart_options(baud, n, parity)
    pd = f"uart:rx=uart_rx:baudrate={o['baudrate']}:data_bits={n}:parity={parity}"
    for cls in N9_CLASSES:
        p = subprocess.run(["sigrok-cli", "-I", "vcd", "-i", str(vcd_path), "-P", pd, "-A", f"uart={cls}",
                            "--protocol-decoder-samplenum"], capture_output=True, text=True)
        if p.returncode != 0 or p.stderr.strip():
            raise RuntimeError(f"sigrok-cli {cls}: rc={p.returncode} {p.stderr.strip()}")
        for line in p.stdout.splitlines():
            m = re.fullmatch(r"(\d+)-(\d+) uart-1: (.*)", line.strip())
            if not m:
                raise RuntimeError(f"unexpected sigrok line {line!r}")
            rows.append((int(m.group(1)), int(m.group(2)), cls, m.group(3)))
    return sorted(rows)


def stim_uart_findings(rows, frames, n, parity, bit_ns):
    """rows -> frames: each row belongs to the latest frame that started at or before the row's start. A frame with
    "ex2" true is judged by EX2 clause (b) (ex2_clause_b_findings, sigrok options uart_options(1e9 / bit_ns, n,
    parity) = the call sigrok_uart_rows makes for this segment)."""
    out = []
    per = frame_rows(rows, frames)
    for i, f in enumerate(frames):
        mine = per[i]
        cls = [r[2] for r in mine]
        kind = f.get("kind", "good")
        where = f"frame {i} at {f['start_ns']} ns ({kind})"
        if f.get("ex2"):
            out += [f"{where}: EX2 clause (b): {x}" for x in
                    ex2_clause_b_findings(mine, f["start_ns"], uart_options(1e9 / bit_ns, n, parity))]
            if kind != "short_low":
                out.append(f"{where}: selected by the EX2 predicate but written as kind {kind!r}")
            continue
        if kind == "good":
            data = [r for r in mine if r[2] == "rx-data"]
            if len(data) != 1 or int(data[0][3], 16) != int(f["data"], 16):
                out.append(f"{where}: rx-data {[r[3] for r in data]}, sent {f['data']}")
            for bad in ("rx-parity-err", "rx-warnings", "rx-break"):
                if bad in cls:
                    out.append(f"{where}: unexpected {bad}")
        elif kind == "parity_error":
            if "rx-parity-err" not in cls:
                out.append(f"{where}: no rx-parity-err")
            for bad in ("rx-warnings", "rx-break"):
                if bad in cls:
                    out.append(f"{where}: unexpected {bad}")
        elif kind in ("frame_error", "break", "short_low"):
            if not any(r[2] == "rx-warnings" and "Frame error" in r[3] for r in mine):
                out.append(f"{where}: no Frame error")
            if kind == "break" and "rx-break" not in cls:
                out.append(f"{where}: no rx-break")
            if kind in ("frame_error", "short_low") and "rx-break" in cls:
                out.append(f"{where}: unexpected rx-break")
        else:
            out.append(f"{where}: unknown kind {kind!r}")
    return out


def split_glitch_rows(rows, glitch_starts, frame_starts):
    """W3 WP8b ruling Q14 (W-06b): sigrok's rows for an author-written glitch (uartstim kind glitch, not a C7 frame)
    are recorded, not judged. A row belongs to a glitch when it starts at or after the glitch and before the first
    C7 frame start after the glitch. -> (rows kept for stim_uart_findings, glitch rows), both in the input order."""
    spans = []
    for g in glitch_starts:
        nxt = [f for f in frame_starts if f > g]
        spans.append((g, min(nxt) if nxt else float("inf")))
    kept, gl = [], []
    for r in rows:
        (gl if any(a <= r[0] < b for a, b in spans) else kept).append(r)
    return kept, gl


# ---------------------------------------------------------------- (c)

def _times(ch):
    return [t for t, _ in ch[1:]]


def peer_i2c_findings(view, mode):
    scl, sda = view.changes("i2c_scl"), view.changes("i2c_sda")
    soe, sout = view.changes("i2c_sda__oe"), view.changes("i2c_sda__out")
    coe, cout = view.changes("i2c_scl__oe"), view.changes("i2c_scl__out")
    chip_sda_changes = {t for t, _ in soe[1:]} | {t for t, _ in sout[1:]}
    chip_scl_changes = {t for t, _ in coe[1:]} | {t for t, _ in cout[1:]}
    out = []
    peer_sda = []
    for t, v in sda[1:]:
        if t in chip_sda_changes:
            continue                                     # PI-1: the chip's
        held = pm.value_at(soe, t) == 1 and pm.value_at(sout, t) == 0
        if held:
            continue
        peer_sda.append(t)
        if pm.value_at(scl, t) != 0:
            out.append(f"peer SDA change at {t} ns while SCL is high")
            continue
        falls = [tf for tf, vf in scl[1:] if vf == 0 and tf <= t]
        rises = [tr for tr, vr in scl[1:] if vr == 1 and tr > t]
        if not falls:
            out.append(f"peer SDA change at {t} ns before any SCL fall")
        if rises and rises[0] - t < T_SU_DAT[mode]:
            out.append(f"peer SDA change at {t} ns only {rises[0] - t} ns before the SCL rise at {rises[0]} "
                       f"(tSU;DAT {T_SU_DAT[mode]} ns)")
    # stretches: an SCL rise the chip did not make while it had released SCL before
    for tr, vr in scl[1:]:
        if vr != 1 or tr in chip_scl_changes:
            continue
        released = pm.value_at(coe, tr - 1) == 0 or pm.value_at(cout, tr - 1) == 1
        if not released:
            continue
        lo = max([tf for tf, vf in scl[1:] if vf == 0 and tf < tr], default=0)
        before = [t for t in peer_sda if lo <= t < tr]
        if before and tr - before[-1] < T_SU_STRETCH[mode]:
            out.append(f"stretch released at {tr} ns: last peer SDA change at {before[-1]} ns, {tr - before[-1]} ns "
                       f"before (needs {T_SU_STRETCH[mode]} ns)")
    return out


def _cs_intervals(cs, end):
    iv, t0 = [], None
    for t, v in cs:
        if v == 0 and t0 is None:
            t0 = t
        elif v == 1 and t0 is not None:
            iv.append((t0, t))
            t0 = None
    if t0 is not None:
        iv.append((t0, end))
    return iv


def peer_spi_findings(view, spi, clk_ns):
    sck, cs, miso = view.changes("spi_sck"), view.changes("spi_cs_n"), view.changes("spi_miso")
    h, cpha = spi["half_period_cycles"], spi["cpha"]
    w = (h - 2) * clk_ns
    out = []
    for t0, t1 in _cs_intervals(cs, view.end_time):
        edges = [t for t in _times(sck) if t0 <= t <= t1]
        nbits = len(edges) // 2
        launches = [(t0 if k == 0 else edges[2 * k - 1]) if cpha == 0 else edges[2 * k] for k in range(nbits)]
        for k, tl in enumerate(launches):
            if k + 1 < len(launches):
                t_end = launches[k + 1]
            else:
                t_end = edges[2 * k] if cpha == 0 else edges[2 * k + 1]
            bit = pm.value_at(miso, t_end - 1)
            changes = [(t, v) for t, v in miso[1:] if tl < t < t_end]
            # MISO after the launch: complement, then the bit from at most launch + w on, no other change
            seq = [pm.value_at(miso, tl)] + [v for _, v in changes]
            ok = seq in ([bit], [1 - bit, bit])
            start = tl if seq == [bit] else (changes[0][0] if changes else None)
            if not ok:
                out.append(f"CS interval at {t0} ns, bit {k}: MISO {seq} between {tl} and {t_end} ns (bit {bit})")
            elif start is not None and start - tl > w:
                out.append(f"CS interval at {t0} ns, bit {k}: MISO carries the bit only from {start} ns, "
                           f"{start - tl} ns after its launching edge (window {w} ns = (h - 2) cycles)")
    return out


# ---------------------------------------------------------------- (d)

def outer_side_findings(pad_wave, view, pins):
    out = [f"the view holds {n}" for n in view.names() if n.startswith("v_")]
    for line, spec in pins.items():
        kind, n = spec.split("_")
        if kind == "uo":
            continue
        stim = pad_wave.changes(f"ui_in_{n}" if kind == "ui" else f"uio_in_{n}")
        lc = view.changes(line)
        oe = view.changes(line + "__oe") if line + "__oe" in view.names() else [(0, 0)]
        times = sorted({t for t, _ in lc} | {t for t, _ in stim})
        for t in times:
            if pm.value_at(oe, t) == 1:
                continue
            if pm.value_at(lc, t) != pm.value_at(stim, t):
                out.append(f"{line} at {t} ns: view {pm.value_at(lc, t)}, test-bench pad {pm.value_at(stim, t)}")
                break
    return out
