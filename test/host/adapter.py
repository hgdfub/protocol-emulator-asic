#!/usr/bin/env python3
"""W7-A1 adapter: the cocotb host run's pin trace (the Icarus VCD of tb_host.v +dumpvcd) -> the W3 model's pad view
and the judge view the W3 judges read (role 乙; docs/plans/w7-a1/README.md §6, contract for role 丁 in
§contract-adapter). Standard library plus test/judges/vcd1.py and test/proto_model/views.py.

Input (tb_host.v $dumpvars): clk, rst_n, ui_lo[4:0] (ui_in[4:0] at the pad), uio_ext[7:0] (the outer level of every
uio pad: the test bench's drive, pull-ups included), uio_in[7:0], uo_out[7:0], uio_out[7:0], uio_oe[7:0] in scope
tb_host, and u_reset_sync$rs_sync of the chip view (the reset synchronizer's output, isa §2.17).

Output pad view (test/judges/vcd1.py contract C1-C2, the form tools/modelrun exports):
  time 0 = edge 0 = the rising clock edge at which rs_sync is released: cycle 0, the reset-release cycle, is the
           interval from edge 0 to edge 1 (isa:1391-1392, isa:489); cross-checked: edge 0 must be the second rising
           edge after the last rst_n rise (2-stage synchronizer, isa:1376), else AdapterError;
  outputs  uo_out_0..6, uio_out_j, uio_oe_j: the value in cycle c is shown from time c P (the RTL's registered outputs
           change at edge c);
  inputs   ui_in_0..4 = ui_lo, uio_in_j = uio_ext (the test-bench stimulus, never the chip-side uio_in);
  every time a whole ns after edge 0 (else AdapterError: nothing is rounded; a peer must drive on the ns grid of
  edge 0); values 0/1 only from edge 0 on (X or Z at or after edge 0 is an AdapterError; before edge 0 nothing is
  read); everything before edge 0 is dropped; uo_out[7] (MISO) is not a pad of the view.
judge_vcd(text, protocol, pins) = views.judge_view(pad view) as VCD text (views.view_text).
check(wave, info, record, dump) compares a view with the bench recorder's record (a1.PinRecorder: per cycle the outputs
after edge c; every input change after edge 0) and returns the differences (empty = agree); given the dump (the CLI
always gives it) it also refuses X or Z on a compared pad at or after edge 0, read from the dump itself, so an adapter
that reads X as 0 is red even where the X hides a real 0 (MAIN-NOTE-20261207 item 1); BAD holds the stated bad
adapters of README §contract-adapter (one cycle late, one bit wrong, a missing edge, inverted, wrong pin).

CLI: adapter.py VCD --pad OUT.vcd | --judge PROTOCOL PINS_JSON OUT.vcd [--check RECORD.json]
     prints "ADAPTER ok|wrong ..." and exits 1 on wrong."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.join(HERE, "..", ".."))
for _d in ("test/judges", "test/proto_model"):
    _p = os.path.abspath(os.path.join(REPO, _d))
    if _p not in sys.path:
        sys.path.insert(0, _p)
import vcd1  # noqa: E402

UNITS_PS = {"s": 10**12, "ms": 10**9, "us": 10**6, "ns": 10**3, "ps": 1}
WIRES = {"clk": 1, "rst_n": 1, "ui_lo": 5, "uio_ext": 8, "uo_out": 8, "uio_out": 8, "uio_oe": 8}
RS = "u_reset_sync$rs_sync"
RS_MON = "rs_sync_mon"          # tb_host.v: wire rs_sync_mon = dut.core.u_reset_sync$rs_sync
PAD_MAP = ([(f"ui_in_{k}", "ui_lo", k) for k in range(5)] + [(f"uio_in_{j}", "uio_ext", j) for j in range(8)]
           + [(f"uo_out_{k}", "uo_out", k) for k in range(7)] + [(f"uio_out_{j}", "uio_out", j) for j in range(8)]
           + [(f"uio_oe_{j}", "uio_oe", j) for j in range(8)])
OUT_PADS = [n for n, s, _ in PAD_MAP if s in ("uo_out", "uio_out", "uio_oe")]
IN_PADS = [n for n, s, _ in PAD_MAP if s in ("ui_lo", "uio_ext")]


class AdapterError(Exception):
    pass


def parse(text):
    """-> (timescale_ps, {name: [(t, bits MSB first)]}, last time) for the wires of WIRES (scope tb_host) and RS."""
    m = re.search(r"\$timescale\s+(\d+)\s*([a-z]+)\s+\$end", text)
    if not m or m.group(2) not in UNITS_PS:
        raise AdapterError("no $timescale in ps..s")
    ts = int(m.group(1)) * UNITS_PS[m.group(2)]
    head, sep, body = text.partition("$enddefinitions")
    if not sep:
        raise AdapterError("no $enddefinitions")
    ids = {}
    others = []
    scope = []
    for tok in re.finditer(r"\$scope\s+\w+\s+(\S+)\s+\$end|\$upscope\s+\$end|\$var\s+\w+\s+(\d+)\s+(\S+)\s+(\S+)[^$]*\$end",
                           head):
        if tok.group(1):
            scope.append(tok.group(1))
        elif tok.group(0).startswith("$upscope"):
            scope.pop()
        else:
            w, i, n = int(tok.group(2)), tok.group(3), tok.group(4)
            if scope == ["tb_host"] and n in WIRES:
                if w != WIRES[n]:
                    raise AdapterError(f"{n} has width {w}, {WIRES[n]} expected")
                ids.setdefault(i, []).append(n)
            elif w == 1 and (n.lstrip("\\") == RS or (scope == ["tb_host"] and n == RS_MON)):
                ids.setdefault(i, []).append(RS)     # the synchronizer's output, or tb_host's copy of it
            else:
                others.append(".".join(scope + [n]))
    names = {n for v in ids.values() for n in v}
    missing = sorted((set(WIRES) | {RS}) - names)
    if missing:
        raise AdapterError(f"the dump lacks {', '.join(missing)} (other variables: {', '.join(others[:12])})")
    width = dict(WIRES, **{RS: 1})
    ch = {n: [] for n in width}
    t = 0
    last = 0
    body = body.split("$end", 1)[1]                   # "$enddefinitions $end"
    body = re.sub(r"\$comment\b.*?\$end", " ", body, flags=re.S)   # Icarus: "$comment Show the parameter values. $end"
    pending = None
    for tok in body.split():
        if pending is not None:                        # the identifier of a vector value ('#' and '$' are legal ids)
            val, ident, pending = pending, tok, None
        elif tok.startswith("#"):
            nt = int(tok[1:])
            if nt < t:
                raise AdapterError(f"time goes back at #{nt}")
            t = last = nt
            continue
        elif tok.startswith("$"):
            continue                                   # $dumpvars / $end / $dumpall markers
        elif tok[0] in "bB":
            pending = tok[1:].lower()
            continue
        elif tok[0] in "01xXzZ" and len(tok) > 1:
            val, ident = tok[0].lower(), tok[1:]
        else:
            raise AdapterError(f"value-less token {tok!r} at #{t}")
        for n in ids.get(ident, ()):
            w = width[n]
            if len(val) < w:
                val = (val[0] if val[0] in "xz" else "0") * (w - len(val)) + val
            ch[n].append((t, val[-w:]))
    return ts, ch, last


def _value_before(chs, t, strict=False):
    v = None
    for tt, vv in chs:
        if tt < t or (tt == t and not strict):
            v = vv
        else:
            break
    return v


def origin(ts, ch):
    """edge 0 (ps): the last rise of rs_sync; checked against the second rising clock edge after the last rst_n rise"""
    rises = lambda n: [t for (t, v), (_, p) in zip(ch[n][1:], ch[n]) if v == "1" and p != "1"]  # noqa: E731
    rr = rises("rst_n")
    rs = rises(RS)
    if not rr or not rs:
        raise AdapterError("no rst_n release or no reset-synchronizer release in the dump")
    clk = [t for t in rises("clk") if t > rr[-1]]
    if len(clk) < 2:
        raise AdapterError("fewer than two rising clock edges after the last rst_n rise")
    if rs[-1] != clk[1]:
        raise AdapterError(f"rs_sync released at {rs[-1] * ts} ps, the second rising edge after rst_n rose "
                           f"({rr[-1] * ts} ps) is at {clk[1] * ts} ps (isa §2.17: 2-stage synchronizer)")
    return rs[-1] * ts, rr[-1] * ts


def pad_wave(text):
    ts, ch, last = parse(text)
    o_ps, rr_ps = origin(ts, ch)
    o = o_ps // ts
    out = {}
    for pad, src, bit in PAD_MAP:
        chs = ch[src]
        w = WIRES[src]
        v0 = _value_before(chs, o)
        if v0 is None:
            raise AdapterError(f"{src} has no value at edge 0")
        seq = [(o, v0)] + [(t, v) for t, v in chs if t > o]
        lst = []
        for t, v in seq:
            b = v[w - 1 - bit]
            if b not in "01":
                raise AdapterError(f"{pad} ({src}[{bit}]) is {b!r} at {t * ts} ps (at or after edge 0)")
            dps = (t - o) * ts
            if dps % 1000:
                raise AdapterError(f"{pad} changes at {dps} ps after edge 0: not a whole ns")
            if not lst or lst[-1][1] != int(b):
                lst.append((dps // 1000, int(b)))
        out[pad] = lst
    end = ((last - o) * ts) // 1000
    return vcd1.Wave(out, end), {"origin_ps": o_ps, "rst_rise_ps": rr_ps, "timescale_ps": ts, "end_ns": end}


def judge_vcd(text, protocol, pins):
    import views
    w, _ = pad_wave(text)
    return views.view_text(views.judge_view(w, protocol, pins))


def pad_vcd(text):
    w, _ = pad_wave(text)
    return vcd1.to_vcd_text(w, module="pad")


# ---------------------------------------------------------------- check against the bench recorder
# compared bits of the dump: the pads of the view (uo_out[7] = MISO is not one)
XZ_BITS = {"ui_lo": range(5), "uio_ext": range(8), "uo_out": range(7), "uio_out": range(8), "uio_oe": range(8)}


def dump_xz(text, origin_ps):
    """X or Z on a compared pad of the dump at or after edge 0 (origin_ps): its own reading of the VCD, not parse()
    (MAIN-NOTE-20261207 item 1: an adapter that reads X as 0 is red in the check even where the X hides a real 0)"""
    m = re.search(r"\$timescale\s+(\d+)\s*([a-z]+)\s+\$end", text)
    if not m or m.group(2) not in UNITS_PS:
        return ["dump: no $timescale"]
    ts = int(m.group(1)) * UNITS_PS[m.group(2)]
    head, _, body = text.partition("$enddefinitions")
    ids, scope = {}, []
    for tok in re.finditer(r"\$scope\s+\w+\s+(\S+)\s+\$end|\$upscope\s+\$end|\$var\s+\w+\s+(\d+)\s+(\S+)\s+(\S+)",
                           head):
        if tok.group(1):
            scope.append(tok.group(1))
        elif tok.group(0).startswith("$upscope"):
            scope = scope[:-1]
        elif scope == ["tb_host"] and tok.group(4) in XZ_BITS:
            ids.setdefault(tok.group(3), []).append((tok.group(4), int(tok.group(2))))
    body = re.sub(r"\$comment\b.*?\$end", " ", body.split("$end", 1)[-1], flags=re.S)
    cur, errs, t, at0, pending = {}, [], 0, False, None

    def bad(name, width, val, t_ps):
        val = val.lower()
        if len(val) < width:
            val = (val[0] if val[0] in "xz" else "0") * (width - len(val)) + val
        for b in XZ_BITS[name]:
            c = val[-1 - b] if b < len(val) else "0"
            if c in "xz":
                errs.append(f"dump: {name}[{b}] is {c!r} at {t_ps} ps (at or after edge 0 {origin_ps} ps): X/Z refused")
                return

    def look(t_ps):
        for ident, v in cur.items():
            for name, width in ids[ident]:
                bad(name, width, v, t_ps)
    for tok in body.split():
        if pending is not None:
            val, ident, pending = pending, tok, None
        elif tok.startswith("#"):
            nt = int(tok[1:]) * ts
            if not at0 and nt > origin_ps:
                look(origin_ps)
                at0 = True
            t = nt                       # the value at edge 0 includes the changes at edge 0 (as pad_wave)
            continue
        elif tok.startswith("$"):
            continue
        elif tok[0] in "bB":
            pending = tok[1:]
            continue
        elif tok[0] in "01xXzZ" and len(tok) > 1:
            val, ident = tok[0], tok[1:]
        else:
            continue
        if ident in ids:
            cur[ident] = val
            if t > origin_ps:
                for name, width in ids[ident]:
                    bad(name, width, val, t)
        if len(errs) > 20:
            break
    if not at0:
        look(origin_ps)
    return errs


def check(w, info, rec, text=None):
    """differences between the view w (pad_wave's, info) and the bench record rec; with text (the dump; the CLI
    always passes it) also every X or Z on a compared pad at or after edge 0 (dump_xz)"""
    errs = []
    if text is not None:
        errs += dump_xz(text, info["origin_ps"])
    if rec.get("origin_ps") != info["origin_ps"]:
        errs.append(f"origin: record {rec.get('origin_ps')} ps, view {info['origin_ps']} ps")
    pns = rec["period_ps"] // 1000
    names = set(w.names())
    for n in OUT_PADS + IN_PADS:
        if n not in names:
            errs.append(f"view lacks {n}")
    if errs:
        return errs
    n_full = w.end_time // pns
    cyc = rec["cycles"]
    if [c[0] for c in cyc] != list(range(len(cyc))) or len(cyc) not in (n_full, n_full + 1):
        errs.append(f"record has cycles {cyc[0][0] if cyc else None}..{cyc[-1][0] if cyc else None} "
                    f"({len(cyc)}), the view {n_full} whole cycles")
    for c, uo, uio, oe in cyc:
        t = c * pns
        if t > w.end_time:
            break
        for k in range(7):
            if w.value_at(f"uo_out_{k}", t) != (uo >> k) & 1:
                errs.append(f"cycle {c}: uo_out_{k} view {w.value_at(f'uo_out_{k}', t)}, record {(uo >> k) & 1}")
        for j in range(8):
            for nm, v in (("uio_out", uio), ("uio_oe", oe)):
                if w.value_at(f"{nm}_{j}", t) != (v >> j) & 1:
                    errs.append(f"cycle {c}: {nm}_{j} view {w.value_at(f'{nm}_{j}', t)}, record {(v >> j) & 1}")
        if len(errs) > 50:
            return errs
    for n in OUT_PADS:
        off = [t for t, _ in w.changes(n) if t % pns]
        if off:
            errs.append(f"{n} changes off the cycle grid at {off[0]} ns")
    for pre, src, nb in (("ui_in", "ui_lo", 5), ("uio_in", "uio_ext", 8)):
        for b in range(nb):
            n = f"{pre}_{b}"
            prev = w.value_at(n, 0)
            if "inputs0" in rec and (rec["inputs0"][src] >> b) & 1 != prev:
                errs.append(f"{n} at 0: view {prev}, record {(rec['inputs0'][src] >> b) & 1}")
            want = []
            for t_ps, s, v in rec["inputs"]:
                if s != src:
                    continue
                bv = (v >> b) & 1
                if bv != prev:
                    if t_ps % 1000:
                        errs.append(f"record: {src} change at {t_ps} ps not a whole ns")
                    want.append((t_ps // 1000, bv))
                    prev = bv
            got = [x for x in w.changes(n) if x[0] > 0]
            if got != want:
                errs.append(f"{n}: view changes {got[:4]}..., record {want[:4]}...")
    return errs


# ---------------------------------------------------------------- stated bad adapters (README §contract-adapter)
def _norm(lst):
    out = []
    for t, v in sorted(lst):
        if out and out[-1][0] == t:
            out[-1] = (t, v)
        elif not out or out[-1][1] != v:
            out.append((t, v))
    return out


def _copy(w):
    return {n: w.changes(n) for n in w.names()}


def _pads(ch):
    """the pads a stated bad adapter is planted on: the chip's output pads, or, in a run where no output pad moves
    after the origin (rx_uart: only the peer's RX pad moves, run w7a1-adapter2), the input pads"""
    return OUT_PADS if any(len(ch[n]) > 1 for n in OUT_PADS) else IN_PADS


def _active(ch, names=None):
    for n in names or _pads(ch):
        if len(ch[n]) > 1:
            return n
    raise AdapterError("no active pad to plant a bad adapter on")


def bad_late(w, p_ns=25):
    ch = _copy(w)
    for n in _pads(ch):
        ch[n] = [ch[n][0]] + [(t + p_ns, v) for t, v in ch[n][1:]]
    return vcd1.Wave(ch, w.end_time)


def bad_bit(w, p_ns=25):
    ch = _copy(w)
    n = _active(ch)
    t0 = ch[n][1][0] + p_ns                     # the cycle after the line's first change
    v = w.value_at(n, t0)
    after = w.value_at(n, t0 + p_ns)
    ch[n] = _norm([x for x in ch[n] if not t0 <= x[0] <= t0 + p_ns] + [(t0, 1 - v), (t0 + p_ns, after)])
    return vcd1.Wave(ch, w.end_time)


def bad_missing_edge(w, p_ns=25):
    ch = _copy(w)
    n = _active(ch)
    ch[n] = _norm(ch[n][:1] + ch[n][2:])
    return vcd1.Wave(ch, w.end_time)


def bad_inverted(w, p_ns=25):
    ch = _copy(w)
    n = _active(ch)
    ch[n] = [(t, 1 - v) for t, v in ch[n]]
    return vcd1.Wave(ch, w.end_time)


def bad_wrong_pin(w, p_ns=25):
    ch = _copy(w)
    n = _active(ch)
    for m in _pads(ch):
        if m != n and m.rsplit("_", 1)[0] == n.rsplit("_", 1)[0] and ch[m] != ch[n]:
            ch[n], ch[m] = ch[m], ch[n]
            return vcd1.Wave(ch, w.end_time)
    raise AdapterError(f"no pad of {n}'s group differs from it")


BAD = {"late": bad_late, "bit": bad_bit, "missing_edge": bad_missing_edge, "inverted": bad_inverted,
       "wrong_pin": bad_wrong_pin}


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    text = open(argv[0], encoding="ascii").read()
    try:
        if argv[1] == "--pad":
            out = pad_vcd(text)
            dst, rest = argv[2], argv[3:]
        elif argv[1] == "--judge":
            out = judge_vcd(text, argv[2], json.loads(argv[3]))
            dst, rest = argv[4], argv[5:]
        else:
            print(__doc__)
            return 2
        with open(dst, "w", encoding="ascii") as f:
            f.write(out)
        msg = f"view {dst} written"
        if rest[:1] == ["--check"]:
            rec = json.load(open(rest[1]))
            w, info = pad_wave(text)
            errs = check(w, info, rec, text)
            red = {k: bool(check(fn(w, rec["period_ps"] // 1000), info, rec)) for k, fn in BAD.items()}
            msg += f"; check vs record: {len(errs)} differences" + (f" first={errs[0]}" if errs else "")
            msg += "; stated bad adapters red: " + " ".join(f"{k}={'yes' if v else 'NO'}" for k, v in red.items())
            if errs or not all(red.values()):
                print(f"ADAPTER wrong {msg}")
                return 1
    except (AdapterError, vcd1.VcdError, ValueError, OSError) as e:
        print(f"ADAPTER wrong {type(e).__name__}: {e}")
        return 1
    print(f"ADAPTER ok {msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
