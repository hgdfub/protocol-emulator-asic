"""W9-GD Q4 calibration fixtures: the pure planning part (no cocotb, no simulator; tests: test_calplan.py).

CALIBRATION FIXTURE, NOT A PROTOCOL. These helpers build the A/B runs that calibrate the autonomy check of the
G-D gate (docs/plans/w9/gd/DRAFT.md §3.5) on real recordings: the A/B perturbations of the existing I2C slave and
USB device runs, and the level schedules of the two protocol-neutral firmwares player.s (dumb level player) and
relay.s (host relay) in this directory.

Conventions
- Pin log: the W6-C5 format that tools/gd/autonomy.py reads ('n UI UIO UO UIOO UIOE RSTN', hex, change-only,
  'end N'); '#' lines are comments; a '# cal: key=int ...' line carries run facts (off = origin-relative cycle of
  sample 0, i.e. cycle c of the run = sample n + off).
- Nibble of one tick for the player and the relay: bit i = vpin i (OUTB vp0..vp3 in that order take OSR bits 0..3
  with OSR LSB first; INB vp0..vp3 insert ISR bits 0..3 with ISR LSB first). I2C pins: vp0 = SCL, vp1 = SDA (open
  drain: 1 releases, 0 pulls); vp2, vp3 are not on a pad (kept 1).
"""
import copy

RELEASE = 0xF


def flip_address(steps):
    """the I2C master's steps with the 7-bit address of its one addressed step changed in bit 0"""
    out = copy.deepcopy(steps)
    idx = [k for k, s in enumerate(out) if s.get("op") in ("write", "read")]
    if len(idx) != 1:
        raise ValueError(f"{len(idx)} addressed steps in {steps!r}; the A/B flip needs exactly one")
    out[idx[0]]["addr"] ^= 1
    return out


def flip_last_bit(bits):
    """the bit string with its last bit inverted (the USB B run: the last CRC16 bit of DATA0, before NRZI)"""
    if not bits or set(bits) - {"0", "1"}:
        raise ValueError(f"not a non-empty bit string: {bits!r}")
    return bits[:-1] + ("1" if bits[-1] == "0" else "0")


def i2c_nibble(sda):
    """one tick's levels: SCL released, SDA = sda, vp2 vp3 = 1"""
    return 0x1 | ((sda & 1) << 1) | 0xC


def pack_levels(nibbles):
    """TX FIFO words, four ticks per word, tick 0 in bits 3:0; the last word padded with released ticks"""
    out = []
    for k in range(0, len(nibbles), 4):
        chunk = list(nibbles[k:k + 4]) + [RELEASE] * (4 - len(nibbles[k:k + 4]))
        out.append(sum((v & 0xF) << (4 * j) for j, v in enumerate(chunk)))
    return out


def unpack_nibbles(words):
    return [(w >> (4 * j)) & 0xF for w in words for j in range(4)]


def value_at(changes, t):
    """value of a piecewise-constant signal [(t, v)] (sorted, first at or before t) at time t"""
    if not changes or t < changes[0][0]:
        raise ValueError(f"time {t} before the first value")
    v = changes[0][1]
    for tc, vc in changes:
        if tc > t:
            break
        v = vc
    return v


def levels_from_pull(pull, ticks):
    """the player's nibble at each tick time: SDA pulled where the reference slave pulled it (pull: [(t, 0|1)])"""
    return [i2c_nibble(0 if value_at(pull, t) == 1 else 1) for t in ticks]


def tick_fit(times):
    """(t0, period) of evenly spaced tick times; an error unless every step is the same"""
    if len(times) < 2:
        raise ValueError("fewer than two tick times")
    steps = {b - a for a, b in zip(times, times[1:])}
    if len(steps) != 1:
        raise ValueError(f"tick steps are not constant: {sorted(steps)}")
    return times[0], steps.pop()


def choose_delay(t0, period, fall0, low, min_delay):
    """the master's start delay d (cycles after START, >= min_delay) that puts ticks t0 + k period (cycles after
    START) at the middle of the reference SCL low phase: t0 = d + fall0 + low // 2 (mod period); fall0 = the
    first SCL fall after the master's start, low = the SCL low time (both in cycles)"""
    d = (t0 - fall0 - low // 2) % period
    while d < min_delay:
        d += period
    return d


def relay_bits(nibbles):
    """the bits the relay's samples show: SDA at each tick whose SCL is 1 after a tick with SCL 0"""
    out = []
    for prev, cur in zip(nibbles, nibbles[1:]):
        if (prev & 1) == 0 and (cur & 1) == 1:
            out.append((cur >> 1) & 1)
    return out


def address_byte(bits):
    if len(bits) < 8:
        raise ValueError(f"{len(bits)} bits, an address byte needs 8")
    return sum(b << (7 - j) for j, b in enumerate(bits[:8]))


def _field(v, width=2):
    return "x" if v is None else f"{v:0{width}x}"


def pin_line(n, ui, uio, uo, uioo, uioe, rstn):
    return f"{n} {_field(ui)} {_field(uio)} {_field(uo)} {_field(uioo)} {_field(uioe)} {_field(rstn, 1)}"


FIELDS = ("ui", "uio", "uo", "uioo", "uioe", "rstn")


PINLOG_HEADER = "# n ui uio uo uioo uioe rstn (change-only; W9-GD calibration record, tools/gd/tests/cal)"


def pinlog_text(lines, n, off, s_r):
    """The pins.txt text: header, '# cal: off=K s_r=S', the change lines of samples < n, r4 (DRAFT §3.1) the bench
    start mark 'start N' with N = s_r - off (the sample of origin-relative cycle s_r) when s_r is known, 'end n'."""
    k = 0 if off is None else off
    out = [PINLOG_HEADER, f"# cal: off={k} s_r={s_r if s_r is not None else -1}"]
    out += [ln for ln in lines if int(ln.split()[0]) < n]
    if s_r is not None:
        if s_r - k < 0:
            raise ValueError(f"start mark: cycle {s_r} is before sample 0 (off {k})")
        out.append(f"start {s_r - k}")
    out.append(f"end {n}")
    return "\n".join(out) + "\n"


def host_mode(cal):
    """How the calibration host drives a fw run: 'prefill' (probe: prefill the levels, nothing else; player and relay
    alike), 'scheduled' or 'stream' (player), 'relay' (relay with its step times)."""
    kind, mode = cal.get("kind"), cal.get("mode")
    if mode == "prefill-only":
        return "prefill"
    if kind == "player" and mode in ("scheduled", "stream"):
        return mode
    if kind == "relay" and mode == "relay":
        if not cal.get("step_at"):
            raise ValueError("relay run without step times")
        return "relay"
    raise ValueError(f"cal kind {kind!r} mode {mode!r}")


def read_pinlog(path):
    rows, end, meta, start = [], None, {}, None
    with open(path) as f:
        for line in f:
            t = line.split()
            if not t:
                continue
            if t[0] == "#":
                if len(t) > 1 and t[1] == "cal:":
                    for kv in t[2:]:
                        k, v = kv.split("=", 1)
                        meta[k] = int(v)
                continue
            if t[0].startswith("#"):
                continue
            if t[0] == "end":
                end = int(t[1])
                break
            if t[0] == "start":
                start = int(t[1])
                continue
            vals = []
            for x in t[1:7]:
                try:
                    vals.append(int(x, 16))
                except ValueError:
                    vals.append(None)
            rows.append((int(t[0]), vals))
    if end is None:
        raise ValueError(f"{path}: no end line")
    return {"rows": rows, "end": end, "meta": meta, "start": start}


def bit_changes(log, field, bit):
    """[(n, 0|1|None)] of one bit of one field, change-only from the first sample"""
    j = FIELDS.index(field)
    out = []
    for n, vals in log["rows"]:
        v = vals[j]
        b = None if v is None else (v >> bit) & 1
        if not out or out[-1][1] != b:
            out.append((n, b))
    return out


def pull_changes(log, k):
    """[(n, 1 pulled | 0 released)] of open-drain pad uio[k] (the pad's OE is the chip's pull)"""
    out = []
    for n, b in bit_changes(log, "uioe", k):
        v = 1 if b == 1 else 0
        if not out or out[-1][1] != v:
            out.append((n, v))
    return out
