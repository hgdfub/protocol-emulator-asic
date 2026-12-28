"""Readers and writers of the W6-C5 bench's logs (test/rec/README in docs/plans/w6-c5/README.md §3).

Pin log (the capture, written by tb_rec.v): '#' comment lines, then change-only lines
    n UI UIO UO UIOO UIOE RSTN        (n decimal; the rest hex; an X/Z field reads as -1)
for every sim cycle n in which a field differs from cycle n-1 (the first cycle always), and a last line 'end N'
(N = number of cycles logged). Probe log (bench-internal, tb_rec.v): change-only lines 'n name=value ...' and
'K n chip_cycle' every 1024 cycles; values hex, X/Z as -1.

spi_frames: the host frames read back from the pins alone: CS_n = ui_in[6], SCK = ui_in[7], MOSI = ui_in[5],
MISO = uo_out[7]; a frame is a run of cycles with CS_n = 0; each rising SCK (SCK 1 after 0) samples MOSI and MISO in
its cycle (isa A.2.2)."""
import gzip

FIELDS = ("ui", "uio", "uo", "uioo", "uioe", "rstn")


class Pins:
    def __init__(self, n, ui, uio, uo, uioo, uioe, rstn):
        self.n = n
        self.ui, self.uio, self.uo, self.uioo, self.uioe, self.rstn = ui, uio, uo, uioo, uioe, rstn


def _open(path, mode="r"):
    return gzip.open(path, mode + "t") if path.endswith(".gz") else open(path, mode)


def _hex(s):
    try:
        return int(s, 16)
    except ValueError:
        return -1


def write_pins(path, cols):
    n = len(cols["ui"])
    with _open(path, "w") as f:
        f.write("# n ui uio uo uioo uioe rstn (change-only)\n")
        prev = None
        for c in range(n):
            v = tuple(cols[k][c] for k in FIELDS)
            if v != prev:
                f.write(f"{c} {v[0]:02x} {v[1]:02x} {v[2]:02x} {v[3]:02x} {v[4]:02x} {v[5]:x}\n")
                prev = v
        f.write(f"end {n}\n")


def read_pins(path):
    rows, n = [], None
    with _open(path) as f:
        for line in f:
            t = line.split()
            if not t or t[0].startswith("#"):
                continue
            if t[0] == "end":
                n = int(t[1])
                break
            if len(t) != 7:
                raise ValueError(f"{path}: bad pin-log line {line.strip()!r}")
            rows.append((int(t[0]),) + tuple(_hex(x) for x in t[1:]))
    if n is None:
        raise ValueError(f"{path}: no 'end' line (the run did not finish its log)")
    cols = {k: [0] * n for k in FIELDS}
    for i, r in enumerate(rows):
        c0 = r[0]
        c1 = rows[i + 1][0] if i + 1 < len(rows) else n
        if i == 0 and c0 != 0:
            raise ValueError(f"{path}: the first line is cycle {c0}, not 0")
        if c1 <= c0:
            raise ValueError(f"{path}: cycles not increasing at {c0}")
        for j, k in enumerate(FIELDS):
            col = cols[k]
            v = r[1 + j]
            for c in range(c0, min(c1, n)):
                col[c] = v
    return Pins(n, *(cols[k] for k in FIELDS))


def read_probe(path):
    """{name: [(cycle, value)]} change lists, and K = [(n, chip_cycle)]; 'end N' gives n_end."""
    ch, ks, n_end = {}, [], None
    with _open(path) as f:
        for line in f:
            t = line.split()
            if not t or t[0].startswith("#"):
                continue
            if t[0] == "K":
                ks.append((int(t[1]), _hex(t[2])))
                continue
            if t[0] == "end":
                n_end = int(t[1])
                continue
            c = int(t[0])
            for kv in t[1:]:
                k, v = kv.split("=", 1)
                ch.setdefault(k, []).append((c, _hex(v)))
    return ch, ks, n_end


def expand(changes, n, default=-1):
    """per-cycle list 0..n-1 from a change list [(cycle, value)]."""
    out = [default] * n
    for i, (c, v) in enumerate(changes):
        c1 = changes[i + 1][0] if i + 1 < len(changes) else n
        for x in range(max(c, 0), min(c1, n)):
            out[x] = v
    return out


def spi_frames(ui, uo):
    frames, cur = [], None
    prev_sck = 0
    for c in range(len(ui)):
        u = ui[c]
        if u < 0:
            prev_sck = 0
            continue
        cs, sck, mosi = (u >> 6) & 1, (u >> 7) & 1, (u >> 5) & 1
        if cur is None and cs == 0:
            cur = {"first": c, "bits_mosi": [], "bits_miso": [], "rises": []}
        if cur is not None:
            if cs == 1:
                cur["last"] = c - 1
                frames.append(cur)
                cur = None
            elif sck == 1 and prev_sck == 0:
                cur["rises"].append(c)
                cur["bits_mosi"].append(mosi)
                cur["bits_miso"].append((uo[c] >> 7) & 1 if uo[c] >= 0 else 0)
        prev_sck = sck
    if cur is not None:
        cur["last"] = len(ui) - 1
        cur["open"] = True
        frames.append(cur)
    for f in frames:
        f["mosi"] = _bytes(f.pop("bits_mosi"))
        f["miso"] = _bytes(f.pop("bits_miso"))
    return frames


def _bytes(bits):
    return [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) - len(bits) % 8, 8)]
