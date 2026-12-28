"""1-bit scalar VCD reader and judge-view builder (W3 plan WP5b-0 item 1). Standard library only.

Contract (docs/plans/w3-cal-ch2/BRIEF-CH2.txt C1-C2; design v1 Appendix B "sigrok 通用"):
- a $timescale is required; times are converted to whole nanoseconds (a time that is not a whole ns is an error);
- only scalar wires (`$var wire 1 ...`); values 0 and 1 only (x and z are errors: sigrok 0.5.2 reads them as 0);
- $enddefinitions is required; times never go back; every value change names a declared id;
- every wire has a value at time 0 (in $dumpvars or at #0).
Errors raise VcdError with the line number. Nothing is guessed or repaired.

judge_view() builds the judge view from the pad view: for each judged line mapped to a pad uio_<j>,
  push-pull:  line = uio_out_j if uio_oe_j else uio_in_j
  open-drain: line = 0 if (uio_oe_j and not uio_out_j) else uio_in_j      (the chip only pulls low)
and keeps <line>__oe, <line>__out (the chip's own drive). uio_in_j is what the outside drives, pull-ups included.
"""
import bisect
import re

_UNITS_PS = {"s": 10**12, "ms": 10**9, "us": 10**6, "ns": 10**3, "ps": 1, "fs": None}


class VcdError(Exception):
    pass


class Wave:
    def __init__(self, changes, end_time, timescale_ps=1000):
        self._ch = changes  # name -> [(time_ns, value)], first at 0, no repeated values
        self.end_time = end_time
        self.timescale_ps = timescale_ps

    def names(self):
        return list(self._ch)

    def changes(self, name):
        if name not in self._ch:
            raise VcdError(f"no wire named {name!r}")
        return list(self._ch[name])

    def value_at(self, name, t):
        ch = self._ch[name]
        i = bisect.bisect_right([c[0] for c in ch], t) - 1
        if i < 0:
            raise VcdError(f"{name}: no value at time {t}")
        return ch[i][1]


def _timescale_ps(text, lineno):
    m = re.fullmatch(r"\s*(1|10|100)\s*(s|ms|us|ns|ps|fs)\s*", text)
    if not m or _UNITS_PS[m.group(2)] is None:
        raise VcdError(f"line {lineno}: unsupported timescale {text.strip()!r}")
    return int(m.group(1)) * _UNITS_PS[m.group(2)]


def parse_text(text):
    tokens = []  # (lineno, token)
    for n, line in enumerate(text.splitlines(), 1):
        tokens.extend((n, tok) for tok in line.split())
    i, scale_ps, ids = 0, None, {}
    names = set()
    scopes = 0
    # header
    while True:
        if i >= len(tokens):
            raise VcdError("no $enddefinitions")
        n, tok = tokens[i]
        if tok == "$enddefinitions":
            i += 1
            if i >= len(tokens) or tokens[i][1] != "$end":
                raise VcdError(f"line {n}: $enddefinitions without $end")
            i += 1
            break
        if tok.startswith("$"):
            j = i + 1
            while j < len(tokens) and tokens[j][1] != "$end":
                j += 1
            if j >= len(tokens):
                raise VcdError(f"line {n}: {tok} without $end")
            body = [t for _, t in tokens[i + 1:j]]
            if tok == "$scope":
                scopes += 1
                if scopes > 1:
                    raise VcdError(f"line {n}: more than one $scope (contract C1: one scope)")
            if tok == "$timescale":
                scale_ps = _timescale_ps(" ".join(body), n)
            elif tok == "$var":
                if len(body) != 4:
                    raise VcdError(f"line {n}: $var must be '<type> 1 <id> <name>' (got {' '.join(body)!r})")
                vtype, width, vid, name = body
                if width != "1":
                    raise VcdError(f"line {n}: {name} has width {width}; only scalar 1-bit wires are accepted")
                if vid in ids:
                    raise VcdError(f"line {n}: id {vid!r} declared twice")
                if name in names:
                    raise VcdError(f"line {n}: name {name!r} declared twice")
                ids[vid] = name
                names.add(name)
            i = j + 1
            continue
        raise VcdError(f"line {n}: unexpected {tok!r} before $enddefinitions")
    if scale_ps is None:
        raise VcdError("no $timescale")
    # value changes
    ch = {name: [] for name in ids.values()}
    t_ns, seen_time = None, False
    seen_at = {}
    for n, tok in tokens[i:]:
        if tok in ("$dumpvars", "$end", "$dumpall", "$dumpon", "$dumpoff"):
            if tok in ("$dumpall", "$dumpon", "$dumpoff"):
                raise VcdError(f"line {n}: {tok} is not accepted")
            continue
        if tok.startswith("#"):
            try:
                raw = int(tok[1:])
            except ValueError:
                raise VcdError(f"line {n}: bad time {tok!r}") from None
            ps = raw * scale_ps
            if ps % 1000:
                raise VcdError(f"line {n}: time {tok} is not a whole number of ns")
            new = ps // 1000
            if t_ns is not None and new < t_ns:
                raise VcdError(f"line {n}: time goes back from {t_ns} to {new} ns")
            t_ns, seen_time = new, True
            continue
        if not seen_time:
            raise VcdError(f"line {n}: value change before the first time stamp")
        v, vid = tok[0], tok[1:]
        if v in "xXzZ":
            raise VcdError(f"line {n}: value {v!r} on {ids.get(vid, vid)}; only 0 and 1 are accepted")
        if v in "bBrR":
            raise VcdError(f"line {n}: vector or real value {tok!r}")
        if v not in "01":
            raise VcdError(f"line {n}: bad value change {tok!r}")
        if vid not in ids:
            raise VcdError(f"line {n}: undeclared id {vid!r}")
        lst = ch[ids[vid]]
        key = (ids[vid], t_ns)
        if key in seen_at and seen_at[key] != int(v):
            raise VcdError(f"line {n}: {ids[vid]} takes two values at {t_ns} ns (a zero-width pulse is lost)")
        seen_at[key] = int(v)
        if not lst or lst[-1][1] != int(v):
            lst.append((t_ns, int(v)))
    for name, lst in ch.items():
        if not lst or lst[0][0] != 0:
            raise VcdError(f"wire {name} has no value at time 0")
    return Wave(ch, t_ns if t_ns is not None else 0, scale_ps)


PAD_NAMES = ([f"ui_in_{k}" for k in range(5)] + [f"uio_in_{j}" for j in range(8)] + [f"uo_out_{k}" for k in range(7)]
             + [f"uio_out_{j}" for j in range(8)] + [f"uio_oe_{j}" for j in range(8)])
DRIVABLE = ("usb_dp", "usb_dm", "uart_tx", "i2c_scl", "i2c_sda",
            # W3 WP8b B5 (contract C6): the four SPI lines sit on uio pads the chip could drive, so all carry a pair
            "spi_sck", "spi_mosi", "spi_cs_n", "spi_miso")
# The lines of each protocol's judge view (BRIEF-CH2.txt C2b; BRIEF-CH2-WP8B-A.txt C6).
PROTOCOL_LINES = {"usb": ("usb_dp", "usb_dm"), "uart": ("uart_tx", "uart_rx"), "i2c": ("i2c_scl", "i2c_sda"),
                  "spi": ("spi_sck", "spi_mosi", "spi_cs_n", "spi_miso")}


def validate_view(wave, cfg):
    """Contract C2 checks on a parsed wave (raise VcdError):
    pad view: all 36 pads present; the timescale divides the clock period; every change on the clock grid;
    judge view: every chip-drivable line present has <line>__oe and <line>__out, and while the chip drives it the
    bus agrees (push-pull: line = __out; open-drain: line = 0 when __out = 0); spi_miso__oe must be 0 throughout
    (C6: the chip cannot drive MISO; a view in which it is ever 1 is invalid input; W3 WP8b B5)."""
    clk = cfg["clk_ns"]
    names = set(wave.names())
    if cfg["view"] == "pad":
        missing = [p for p in PAD_NAMES if p not in names]
        if missing:
            raise VcdError(f"pad view lacks {', '.join(missing)}")
        if (clk * 1000) % wave.timescale_ps:
            raise VcdError(f"timescale {wave.timescale_ps} ps cannot hold one sample per {clk} ns cycle")
        for n in names:
            for t, _ in wave.changes(n):
                if t % clk:
                    raise VcdError(f"{n}: change at {t} ns is off the {clk} ns sample grid")
        return
    od = set(cfg.get("open_drain", []))
    proto = cfg.get("protocol")
    if proto in PROTOCOL_LINES:
        # C6: "A judge view holds only the lines of its protocol and their pairs" (main session, B6; channel-2 case
        # 1s/s1_r07). Applied when the cfg names a protocol; views built without one are not judged on their line set.
        allowed = set(PROTOCOL_LINES[proto])
        allowed |= {line + suf for line in allowed if line in DRIVABLE for suf in ("__oe", "__out")}
        foreign = sorted(names - allowed)
        if foreign:
            raise VcdError(f"judge view has {', '.join(foreign)}: not a line of protocol {proto} or its pair (contract C6)")
    if "spi_miso__oe" in names:
        on = [t for t, v in wave.changes("spi_miso__oe") if v == 1]
        if on:
            raise VcdError(f"spi_miso__oe is 1 at {on[0]} ns: the chip must never drive MISO (contract C6)")
    for line in DRIVABLE:
        if line not in names:
            continue
        for suf in ("__oe", "__out"):
            if line + suf not in names:
                raise VcdError(f"judge view has {line} but not {line}{suf}")
        times = sorted({t for s in ("", "__oe", "__out") for t, _ in wave.changes(line + s)})
        for t in times:
            if wave.value_at(line + "__oe", t) != 1:
                continue
            o, v = wave.value_at(line + "__out", t), wave.value_at(line, t)
            bad = (o == 0 and v != 0) if line in od else (v != o)
            if bad:
                raise VcdError(f"{line} is {v} at {t} ns while the chip drives it (oe = 1, out = {o})")


def parse_file(path):
    with open(path, encoding="ascii") as fh:
        return parse_text(fh.read())


def _combine(times_sources, fn):
    """Evaluate fn(values...) at every change time of the sources; return a change list without repeats."""
    times = sorted({t for src in times_sources for t, _ in src})
    out = []
    for t in times:
        vals = []
        for src in times_sources:
            i = bisect.bisect_right([c[0] for c in src], t) - 1
            vals.append(src[i][1])
        v = fn(*vals)
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out


def judge_view(pad_wave, lines, open_drain):
    pad_names = set(pad_wave.names())
    out = {}
    for line, pad in lines.items():
        m = re.fullmatch(r"uio_(\d)", pad)
        if not m:
            raise VcdError(f"{line}: pad must be uio_<0-7> (got {pad!r})")
        j = m.group(1)
        need = [f"uio_in_{j}", f"uio_out_{j}", f"uio_oe_{j}"]
        missing = [p for p in need if p not in pad_names]
        if missing:
            raise VcdError(f"{line}: pad view lacks {', '.join(missing)}")
        cin, cout, coe = (pad_wave.changes(p) for p in need)
        if line in open_drain:
            out[line] = _combine([cin, cout, coe], lambda i, o, e: 0 if (e and not o) else i)
        else:
            out[line] = _combine([cin, cout, coe], lambda i, o, e: o if e else i)
        out[f"{line}__oe"] = list(coe)
        out[f"{line}__out"] = list(cout)
    return Wave(out, pad_wave.end_time)


def _ident(k):
    s = ""
    while True:
        s = chr(33 + k % 94) + s
        if k < 94:
            return s
        k = k // 94 - 1


def to_vcd_text(wave, module="judge"):
    names = wave.names()
    ids = {n: _ident(k) for k, n in enumerate(names)}
    lines = ["$timescale 1ns $end", f"$scope module {module} $end"]
    lines += [f"$var wire 1 {ids[n]} {n} $end" for n in names]
    lines += ["$upscope $end", "$enddefinitions $end"]
    events = {}
    for n in names:
        for t, v in wave.changes(n):
            events.setdefault(t, []).append(f"{v}{ids[n]}")
    for t in sorted(events):
        lines.append(f"#{t}")
        if t == 0:
            lines.append("$dumpvars")
            lines.extend(events[t])
            lines.append("$end")
        else:
            lines.extend(events[t])
    return "\n".join(lines) + "\n"
