"""Rows of the tier-B judge-b1 lists (docs/plans/w11/judge-b1/lists/rows.json, PROFILE.md 2.6, 3.5, 4.5): load and
validate, the SPI master's schedule (PROFILE 2.3, cocotbext-spi 67857d0c spi.py:191-258, 459-486), the expected
payloads and host results, and the host data chunks of policy H (PROFILE 1.2). Times in ns after edge 0 once the
start mark S (s_ns) is added; otherwise after S. Standard library only."""
import json

import b1prof as P

COMMON = {"proto", "what", "kind", "gl", "end_ns"}
KEYS = {"spi": COMMON | {"mode", "sck_hz", "transfers", "poll", "underrun", "overrun"},
        "i2s": COMMON | {"fs_hz", "nco_per", "samples", "underrun"},
        "dmx": COMMON | {"packets"}}
KINDS = {"nominal", "edge", "limit", "host-underrun", "bad-input"}


def _int(x, what, lo=None, hi=None):
    if isinstance(x, bool) or not isinstance(x, int):
        raise ValueError(f"{what}: {x!r} is not an integer")
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise ValueError(f"{what}: {x} outside [{lo}, {hi}]")
    return x


def _hexes(lst, what, bits):
    if not isinstance(lst, list):
        raise ValueError(f"{what}: not a list")
    out = []
    for h in lst:
        if not isinstance(h, str) or len(h) != bits // 4:
            raise ValueError(f"{what}: {h!r} is not {bits // 4} hex digits")
        out.append(int(h, 16))
    return out


def spi_period_ns(sck_hz):
    """the master's SCK period as cocotbext-spi rounds it (ps, round half even of 1e12 / f), in whole even ns"""
    ps = round(1e12 / sck_hz)
    if ps % 2000:
        raise ValueError(f"SCK {sck_hz} Hz: period {ps} ps is not an even number of ns")
    return ps // 1000


def _byte_time(mode, P_ns):
    """master time per byte (write to next write, burst): 10.5 P (mode 3); mode 0 sends one byte per transfer"""
    return 10 * P_ns + P_ns // 2 if mode == 3 else 10 * P_ns


def validate_row(rid, row):
    if not isinstance(row, dict) or row.get("proto") not in P.PROTOS:
        raise ValueError(f"row {rid}: proto must be one of {P.PROTOS}")
    pr = row["proto"]
    if set(row) != KEYS[pr]:
        raise ValueError(f"row {rid}: keys {sorted(row)}, expected {sorted(KEYS[pr])}")
    if row["kind"] not in KINDS or not isinstance(row["gl"], bool) or not isinstance(row["what"], str):
        raise ValueError(f"row {rid}: kind {row['kind']!r} / gl / what")
    end = _int(row["end_ns"], f"row {rid} end_ns", 1)
    if end % P.CLK_NS:
        raise ValueError(f"row {rid}: end_ns {end} is not a multiple of {P.CLK_NS}")
    if row["gl"] and (P.S_BUDGET_NS + end) > P.GL_MAX_CYCLES * P.CLK_NS:
        raise ValueError(f"row {rid}: gl row longer than {P.GL_MAX_CYCLES} cycles")
    if pr == "spi":
        if row["mode"] not in (0, 3):
            raise ValueError(f"row {rid}: mode {row['mode']!r} (0 or 3)")
        f = row["sck_hz"]
        if not isinstance(f, int) or isinstance(f, bool) or not 0 < f <= P.SPI_SCK_MAX_HZ:
            raise ValueError(f"row {rid}: sck_hz {f!r} above f_clk/12 or not an integer")
        Pn = spi_period_ns(f)
        tr = row["transfers"]
        if not isinstance(tr, list) or not tr:
            raise ValueError(f"row {rid}: transfers must be a non-empty list")
        last_r = None
        for j, x in enumerate(tr):
            if not isinstance(x, dict) or set(x) != {"at_ns", "mosi", "miso"}:
                raise ValueError(f"row {rid} transfer {j}: keys at_ns, mosi, miso")
            at = _int(x["at_ns"], f"row {rid} transfer {j} at_ns", P.SPI_FIRST_MIN_NS)
            if at % P.CLK_NS:
                raise ValueError(f"row {rid} transfer {j}: at_ns not a multiple of {P.CLK_NS}")
            mo, mi = _hexes(x["mosi"], f"row {rid} transfer {j} mosi", 8), _hexes(x["miso"], f"row {rid} miso", 8)
            if not mo or len(mi) > len(mo) or len(mi) > 8:
                raise ValueError(f"row {rid} transfer {j}: 1+ MOSI bytes, at most as many (and <= 8) MISO bytes")
            if row["mode"] == 0 and len(mo) != 1:
                raise ValueError(f"row {rid} transfer {j}: mode 0 sends one byte per CS_n assertion (PROFILE S2)")
            if last_r is not None and at - last_r < P.SPI_GAP_MIN_NS:
                raise ValueError(f"row {rid} transfer {j}: CS_n high for less than {P.SPI_GAP_MIN_NS} ns before it")
            last_r = at + len(mo) * _byte_time(row["mode"], Pn)
        if end < last_r + P.SPI_END_MARGIN_NS:
            raise ValueError(f"row {rid}: end_ns {end} before the last CS_n rise {last_r} + {P.SPI_END_MARGIN_NS}")
        if not isinstance(row["poll"], bool) or row["underrun"] not in (0, 1) or row["overrun"] not in (0, 1):
            raise ValueError(f"row {rid}: poll / underrun / overrun")
        if row["overrun"] and (row["poll"] or len(tr) != 1):
            raise ValueError(f"row {rid}: an overrun row has one transfer and no polling")
    elif pr == "i2s":
        _int(row["fs_hz"], f"row {rid} fs_hz", 1)
        _int(row["nco_per"], f"row {rid} nco_per", P.I2S_NCO_MIN, 0xFFFFFF)
        s = _hexes(row["samples"], f"row {rid} samples", 16)
        if not s:
            raise ValueError(f"row {rid}: no samples")
        if row["underrun"] not in (None, 1):
            raise ValueError(f"row {rid}: underrun null or 1")
        if row["underrun"] == 1 and len(s) % 2 == 0:
            raise ValueError(f"row {rid}: an underrun row has an odd number of samples")
        if row["underrun"] is None and len(s) % 2:
            raise ValueError(f"row {rid}: an even number of samples (left, right) unless underrun")
        bclk = P.F_CLK * 256 / (2 * row["nco_per"])
        if abs(bclk / (row["fs_hz"] * 32) - 1) > P.I2S_RATE_TOL:
            raise ValueError(f"row {rid}: NCO_PER 0x{row['nco_per']:06X} gives BCLK {bclk:.0f} Hz, not 32 fs")
        need = (len(s) + 4) * 1e9 / (2 * row["fs_hz"]) + 100_000
        if end < need:
            raise ValueError(f"row {rid}: end_ns {end} below the samples' time + 2 frames + 100 us ({need:.0f} ns)")
    else:
        pk = row["packets"]
        if not isinstance(pk, list) or not pk:
            raise ValueError(f"row {rid}: packets must be a non-empty list")
        prev = 0
        last = 0
        for j, x in enumerate(pk):
            if not isinstance(x, dict) or set(x) != {"slots", "at_ns", "split"}:
                raise ValueError(f"row {rid} packet {j}: keys slots, at_ns, split")
            sl = _hexes(x["slots"], f"row {rid} packet {j} slots", 8)
            if not 1 <= len(sl) <= 513:
                raise ValueError(f"row {rid} packet {j}: 1 to 513 slots")
            at = x["at_ns"]
            if j == 0 and at is not None:
                raise ValueError(f"row {rid}: the first packet goes before START (at_ns null)")
            if j > 0:
                at = _int(at, f"row {rid} packet {j} at_ns", prev + P.DMX_B2B_MIN + 50_000)
                prev = at
            sp = x["split"]
            if sp is not None:
                if not (isinstance(sp, list) and len(sp) == 2):
                    raise ValueError(f"row {rid} packet {j}: split [k, at_ns]")
                _int(sp[0], f"row {rid} packet {j} split k", 1, len(sl))
                _int(sp[1], f"row {rid} packet {j} split at_ns", (at or 0) + 1)
            last = max(at or 0, sp[1] if sp else 0) + P.DMX_BREAK_MIN + 24_000 + 44_000 * len(sl) + 100_000
        if end < last:
            raise ValueError(f"row {rid}: end_ns {end} before the last packet's end + 100 us ({last} ns)")


def load(path):
    with open(path) as f:
        d = json.load(f)
    if d.get("format") != "tb-b1-rows/1" or not isinstance(d.get("rows"), dict):
        raise ValueError(f"{path}: not a tb-b1-rows/1 file")
    out = {}
    for rid, row in d["rows"].items():
        validate_row(rid, row)
        r = dict(row)
        if row["proto"] == "spi":
            r["transfers"] = [{"at_ns": x["at_ns"], "mosi": [int(h, 16) for h in x["mosi"]],
                               "miso": [int(h, 16) for h in x["miso"]]} for x in row["transfers"]]
        elif row["proto"] == "i2s":
            r["samples"] = [int(h, 16) for h in row["samples"]]
        else:
            r["packets"] = [{"slots": [int(h, 16) for h in x["slots"]], "at_ns": x["at_ns"], "split": x["split"]}
                            for x in row["packets"]]
        out[rid] = r
    return out


# ---------------------------------------------------------------- SPI master schedule (PROFILE 2.3)
def spi_master(row, s_ns):
    """{"P", "sck", "mosi", "cs" (change lists), "transfers": [{"W", "f", "r", "bytes": [{"samples": [8],
    "shifts": [8 shift edges before each sample, None for mode 0 bit 1]}]}]}"""
    mode, Pn = row["mode"], spi_period_ns(row["sck_hz"])
    H = Pn // 2
    cpol = 1 if mode == 3 else 0
    sck, mosi, cs = [(0, cpol)], [(0, 1)], [(0, 1)]
    trs = []

    def put(ch, t, v):
        if ch[-1][1] != v:
            if t <= ch[-1][0]:
                raise ValueError(f"schedule change at {t} ns not after {ch[-1][0]} ns")
            ch.append((t, v))
    for x in row["transfers"]:
        W = s_ns + x["at_ns"]
        tr = {"W": W, "f": W, "bytes": []}
        put(cs, W, 0)
        if mode == 0:
            b = x["mosi"][0]
            put(mosi, W, (b >> 7) & 1)
            samples = [W + k * Pn + H for k in range(1, 9)]
            falls = [W + (k + 1) * Pn for k in range(1, 9)]
            for k in range(8):
                put(sck, samples[k], 1)
                put(sck, falls[k], 0)
                if k < 7:
                    put(mosi, falls[k], (b >> (6 - k)) & 1)
            tr["bytes"].append({"samples": samples, "shifts": [None] + falls[:7]})
            tr["r"] = W + 10 * Pn
            put(mosi, tr["r"], 1)
        else:
            for i, b in enumerate(x["mosi"]):
                Wb = W + i * _byte_time(3, Pn)
                shifts = [Wb + k * Pn + H for k in range(1, 9)]
                samples = [Wb + (k + 1) * Pn for k in range(1, 9)]
                for k in range(8):
                    put(sck, shifts[k], 0)
                    put(mosi, shifts[k], (b >> (7 - k)) & 1)
                    put(sck, samples[k], 1)
                put(mosi, Wb + _byte_time(3, Pn), 1)
                tr["bytes"].append({"samples": samples, "shifts": shifts})
            tr["r"] = W + len(x["mosi"]) * _byte_time(3, Pn)
        put(cs, tr["r"], 1)
        trs.append(tr)
    return {"P": Pn, "sck": sck, "mosi": mosi, "cs": cs, "transfers": trs}


def spi_expected(row, depth):
    """{"miso": [[bytes per transfer]], "rx": [RX words in order]} (PROFILE 2.4)"""
    miso, rx = [], []
    for x in row["transfers"]:
        miso.append(list(x["miso"]) + [0xFF] * (len(x["mosi"]) - len(x["miso"])))
        rx += list(x["mosi"]) + [P.FIFO_MARKER]
    if row["overrun"]:
        rx = rx[:depth]
    return {"miso": miso, "rx": rx}


# ---------------------------------------------------------------- I2S and DMX expectations
def i2s_expected(row):
    return list(row["samples"])


def dmx_packets(row):
    return [list(p["slots"]) for p in row["packets"]]


# ---------------------------------------------------------------- host data chunks (PROFILE 1.2)
def host_chunks(row, room=8):
    """{"pre": words before START (at most room), "timed": [[at_ns, words], ...] ascending, "marker": [[k, words]]}:
    the words of a pre chunk beyond room go at S + 0"""
    pre, timed, marker = [], [], []
    pr = row["proto"]
    if pr == "spi":
        tr = row["transfers"]
        pre = list(tr[0]["miso"])
        marker = [[j, list(x["miso"])] for j, x in enumerate(tr[1:], 1) if x["miso"]]
    elif pr == "i2s":
        pre = list(row["samples"])
    else:
        for j, p in enumerate(row["packets"]):
            w = [len(p["slots"])] + list(p["slots"])
            k = p["split"][0] if p["split"] else len(w)
            if p["at_ns"] is None:
                pre += w[:k]
            else:
                timed.append([p["at_ns"], w[:k]])
            if p["split"]:
                timed.append([p["split"][1], w[k:]])
    if len(pre) > room:
        timed.insert(0, [0, pre[room:]])
        pre = pre[:room]
    timed.sort(key=lambda c: c[0])
    return {"pre": pre, "timed": timed, "marker": marker}
