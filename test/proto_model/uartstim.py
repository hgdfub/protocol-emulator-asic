"""UART receive stimulus for the reference model (W3 WP8b step B4 ①; R2, W-04..W-08).

Two sources, one converter:
  - cocotbext-uart 0.1.4 UartSource in an iverilog-only harness (uart_cocotb.py, run in protoemu-judge:w3 by
    cocotb_job.py): good frames. It has no parity parameter, so a parity frame is sent as n+1 data bits whose top
    bit is the parity bit computed here (B1 premise P7: bits up to 10 work). It cuts the bit time to whole ns
    (P9), so a segment's baud is given as 1e9/(T + 0.5) for an integer bit time T. One UartSource per format
    (its property setters recurse, P9 note).
  - author_frame(): frames cocotbext cannot make (isa 7.9 "Judging": parity error, frame error, break, short
    low), written here from isa 7.9 and the brief's UART facts; ledger class author-check.
  Both give a 1-bit line as a change list [(t_ns, level)]; line_from_vcd() reads one from a VCD (the cocotb run's
  output), pad_events() turns it into tools/modelrun pad lines on the RX pad, offset to the run's time.
c7_frames(changes, n, parity, bit_ns) re-derives the C7 "frames" list from the line itself (the levels at the
centre of every bit cell, frame starts found as a receiver finds them), so the cfg describes what was sent, not
what was meant (N3 then compares the chip's RX words with it).
Frame kinds of author_frame (bit time T, frame of 1 + n + p + s bit cells):
  good          start 0, data LSB first, parity (if any), s stop bits 1
  parity_error  as good with the parity bit inverted (parity must not be none)
  frame_error   as good but the first stop bit 0, then the line high again after that cell (data must not be 0,
                so that it is not a break by the chip's criterion)
  break         low for the whole frame plus `margin_bits` (default 1) bit times, then high
  short_low     low from the start bit until 0.75 T after the first stop bit's cell begins (after the chip's
                stop sample at its centre, before the whole frame ends), then high: the chip reports BRK, sigrok
                only FE (isa 7.9, the EX2 divergence). low_ns (W4 EX2 pre-gate, owner ruling 2026-11-19): the low
                run's length instead, whole ns, after the frame's own stop-bit centre ((L - 1/2) T) and before its
                end; the frame length is unchanged (uartcases.w06_short_low_ns places W-06's short lows in EX2's window)
  glitch        (W3 WP8b ruling Q14, W-06b) not a frame: a low pulse of round(GLITCH_FRAC * T) ns (half up, whole ns)
                on the idle line; its length is the pulse, the frame's gap_after is the idle after it. A receiver
                that checks the start bit at its centre (isa 10.6.6 `JMP P1, start`) re-arms, so c7_frames skips it
c7_frames skips a false start (the line high again at the start bit's centre) without holding the receiver.
"""
import vcd1

GLITCH_FRAC = 0.3                # W-06b: "a low pulse of about 0.3 bit" (ruling Q14)


def parity_of(value, n, parity):
    ones = bin(value & ((1 << n) - 1)).count("1")
    if parity == "none":
        return None
    if parity == "even":
        return ones & 1
    if parity == "odd":
        return 1 - (ones & 1)
    raise ValueError(f"parity {parity!r}")


def frame_cells(value, n, parity, stop_bits):
    p = parity_of(value, n, parity)
    cells = [0] + [(value >> i) & 1 for i in range(n)] + ([] if p is None else [p]) + [1] * stop_bits
    return cells


def author_frame(value, n, parity, stop_bits, bit_ns, kind="good", margin_bits=1, low_ns=None):
    """-> (cells as [(level, duration_ns)], frame length ns until the line may start the next frame). low_ns: kind
    short_low only (module doc)."""
    if not isinstance(bit_ns, int) or bit_ns <= 0:
        raise ValueError("bit_ns must be a positive whole number of ns")
    if low_ns is not None and kind != "short_low":
        raise ValueError(f"low_ns is for kind short_low only, not {kind!r}")
    cells = frame_cells(value, n, parity, stop_bits)
    np_ = 0 if parity == "none" else 1
    total = len(cells) * bit_ns
    if kind == "good":
        seg = [(c, bit_ns) for c in cells]
    elif kind == "parity_error":
        if np_ == 0:
            raise ValueError("parity_error needs a parity")
        cells[1 + n] ^= 1
        seg = [(c, bit_ns) for c in cells]
    elif kind == "frame_error":
        if value & ((1 << n) - 1) == 0:
            raise ValueError("frame_error needs non-zero data (zero data with a 0 stop bit is a break)")
        cells[1 + n + np_] = 0
        seg = [(c, bit_ns) for c in cells]
    elif kind == "break":
        seg = [(0, total + margin_bits * bit_ns)]
        total += margin_bits * bit_ns
    elif kind == "short_low":
        low = (1 + n + np_) * bit_ns + (3 * bit_ns) // 4
        if low_ns is not None:
            if (isinstance(low_ns, bool) or not isinstance(low_ns, int)
                    or not (2 * (1 + n + np_) + 1) * bit_ns < 2 * low_ns < 2 * total):
                raise ValueError(f"short_low low_ns {low_ns!r}: want whole ns after the stop-bit centre "
                                 f"({(2 * (1 + n + np_) + 1) * bit_ns / 2} ns) and before the frame's end ({total} ns)")
            low = low_ns
        seg = [(0, low), (1, total - low)]
    elif kind == "glitch":
        w = (int(GLITCH_FRAC * 10) * bit_ns + 5) // 10           # round(0.3 T), half up, whole ns
        seg, total = [(0, w)], w
    else:
        raise ValueError(f"kind {kind!r}")
    return seg, total


def stream(frames, bit_ns, t0=0, idle_before_ns=0):
    """frames: [(value, n, parity, stop_bits, kind, gap_after_ns[, margin_bits[, low_ns]])] back to back (gap 0) or
    with idle gaps; margin_bits (default 1) is author_frame's break margin (W3 WP8b B7), low_ns its short_low length
    (W4 EX2 pre-gate; None = the default).
    -> (change list from 0 with the line high before t0, [frame start ns])."""
    ch = [(0, 1)]
    t = t0 + idle_before_ns
    starts = []
    for fr in frames:
        value, n, parity, stop_bits, kind, gap = fr[:6]
        seg, total = author_frame(value, n, parity, stop_bits, bit_ns, kind, *fr[6:8])
        starts.append(t)
        tt = t
        for lv, dur in seg:
            if ch[-1][1] != lv:
                if ch[-1][0] == tt:
                    ch[-1] = (tt, lv)
                else:
                    ch.append((tt, lv))
            tt += dur
        if ch[-1][1] != 1:
            ch.append((tt, 1))
        t += total + gap
    if ch[0][0] != 0:
        ch.insert(0, (0, 1))
    return _clean(ch), starts


def _clean(ch):
    out = []
    for t, v in ch:
        if out and out[-1][0] == t:
            out[-1] = (t, v)
            if len(out) > 1 and out[-2][1] == v:
                out.pop()
        elif not out or out[-1][1] != v:
            out.append((t, v))
    return out


def line_from_vcd(path, name):
    w = vcd1.parse_file(str(path))
    return list(w.changes(name)), w.end_time


def pad_events(changes, pad, offset_ns=0):
    """A line change list -> tools/modelrun pad events, shifted by offset_ns; the level before the offset is the
    line's first level (an event at 0)."""
    if not changes or changes[0][0] != 0:
        raise ValueError("the line must have a value at time 0")
    ev = [(0, pad, changes[0][1])]
    for t, v in changes[1:]:
        if t != int(t):
            raise ValueError(f"line change at {t} ns is not a whole ns")
        ev.append((int(t) + offset_ns, pad, v))
    return ev


def merge(*lines):
    """Concatenate line change lists that are each idle-high at their ends into one (time-ordered, no overlap)."""
    out = [(0, 1)]
    for ch in lines:
        for t, v in ch:
            if t < out[-1][0]:
                raise ValueError(f"segments overlap at {t} ns")
            out.append((t, v))
    return _clean(out)


def _level(ch, t):
    v = ch[0][1]
    for tc, vc in ch:
        if tc <= t:
            v = vc
        else:
            break
    return v


def c7_frames(changes, n, parity, bit_ns, t_from=0, t_to=None):
    """The C7 'frames' list: every start bit found as a receiver finds it (a fall from idle high after the
    previous frame's first stop bit centre), then the line levels at the centre of every bit cell."""
    np_ = 0 if parity == "none" else 1
    out = []
    t_ready = t_from
    for i in range(1, len(changes)):
        t, v = changes[i]
        if t_to is not None and t >= t_to:
            break
        if v != 0 or t < t_ready or changes[i - 1][1] != 1:
            continue
        centre = lambda k: t + (2 * k + 1) * bit_ns / 2  # noqa: E731
        if _level(changes, centre(0)) == 1:
            continue                     # false start: the line is high again at the start bit's centre; re-arm
        data = sum(_level(changes, centre(1 + k)) << k for k in range(n))
        pbit = _level(changes, centre(1 + n)) if np_ else None
        stop = _level(changes, centre(1 + n + np_))
        out.append({"start_ns": int(t), "data": f"0x{data:02X}", "parity_bit": pbit, "stop_bit": stop})
        t_ready = centre(1 + n + np_)
        if stop == 0:
            # a receiver waits for the line to return high (isa 7.9, after a break or frame error)
            later = [tc for tc, vc in changes[i:] if vc == 1 and tc >= t_ready]
            t_ready = later[0] if later else float("inf")
    return out


def cocotb_baud(bit_ns):
    """The UartSource baud that gives exactly bit_ns after its int() cut (P9: int(1e9/baud) = bit_ns)."""
    b = 1e9 / (bit_ns + 0.5)
    if int(1e9 / b) != bit_ns:
        raise ValueError(f"no float baud gives {bit_ns} ns")
    return b


def cocotb_values(values, n, parity):
    """Values and bit count for UartSource: n data bits, plus the parity bit as data bit n when parity is set."""
    if parity == "none":
        return [v & ((1 << n) - 1) for v in values], n
    return [(v & ((1 << n) - 1)) | (parity_of(v, n, parity) << n) for v in values], n + 1
