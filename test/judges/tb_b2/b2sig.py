"""Third-party decode of the tier-B B2 judges (column `sig`; docs/plans/w11/judge-b2/PROFILE.md §1-§4): sigrok-cli 0.7.2
with libsigrokdecode 0.5.3 (protoemu-judge:w3) decoders ir_nec, wiegand, graycode on judge views written from the pad
view (adapter.pad_wave). sigrok-cli prints "<ss>-<es> <pd>-1: <text>" (--protocol-decoder-samplenum) without the
annotation class; the texts of the classes used differ ("Leader code", "Address: 0x..", "Address#: 0x..",
"Command: 0x..", "Command#: 0x..", "Repeat code", "<Field> error: 0x...." for ir_nec; "<n> bits <b...>" and
"invalid" for wiegand's state; the count value for graycode's count).
parse() and the *_judge functions are pure; run() and the view functions need sigrok-cli (in the image)."""
import os
import re
import subprocess

import b2prof as P
import b2rows

NEC_ANN = "ir_nec=leader-code:addr:addr-inv:cmd:cmd-inv:repeat-code:warnings"
TIMEOUT_S = 900


def parse(lines, decoder, rate):
    """sigrok-cli output lines -> [(ss_ns, es_ns, text)]"""
    rx = re.compile(r"(\d+)-(\d+) " + re.escape(decoder) + r"-1: (.*)")
    out = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        m = rx.fullmatch(line)
        if not m:
            raise RuntimeError(f"unexpected sigrok-cli line for {decoder}: {line!r}")
        out.append((round(int(m.group(1)) * 1e9 / rate), round(int(m.group(2)) * 1e9 / rate), m.group(3)))
    return out


# ---------------------------------------------------------------- ir_nec
FIELD = re.compile(r"(Address|Address#|Command|Command#): 0x([0-9A-F]{2})")


def nec_tx_list(rs):
    """the transmissions in the decoder's fields: ("F", word0, word1) for Leader + Address, Address#, Command,
    Command# (word = byte | inverse byte << 8, PROFILE N6), ("R",) per Repeat code, ("?", fields seen) for a frame the
    decoder did not finish"""
    out, cur = [], None
    for _, _, text in rs:
        if text == "Leader code":
            if cur is not None:
                out.append(("?",) + tuple(cur))
            cur = []
        elif text == "Repeat code":
            if cur is not None:
                out.append(("?",) + tuple(cur))
                cur = None
            out.append(("R",))
        else:
            m = FIELD.fullmatch(text)
            if m and cur is not None:
                cur.append(int(m.group(2), 16))
                if len(cur) == 4:
                    out.append(("F", cur[0] | cur[1] << 8, cur[2] | cur[3] << 8))
                    cur = None
    if cur is not None:
        out.append(("?",) + tuple(cur))
    return out


def _fmt(tx):
    return ",".join(t[0] + ("" if len(t) == 1 else ":" + "/".join(f"{x:04X}" for x in t[1:])) for t in tx) or "-"


def nec_judge(rs, expected):
    fs = [f"ir_nec warning at {a} ns: {t}" for a, _, t in rs if "error" in t]
    got = nec_tx_list(rs)
    if got != list(expected):
        fs.append(f"ir_nec decodes {_fmt(got)}, expected {_fmt(expected)}")
    return fs


def nec_bad_judge(rs):
    """a bad transmission: the decoder must not find a complete frame or a repeat code in it"""
    got = nec_tx_list(rs)
    if any(t[0] in ("F", "R") for t in got):
        return [f"ir_nec decodes the bad transmission as {_fmt(got)}"]
    return []


# ---------------------------------------------------------------- wiegand
WG = re.compile(r"(\d+) bits ([01]*)")


def wg_frames(rs):
    out = []
    for _, _, text in rs:
        m = WG.fullmatch(text)
        if m and int(m.group(1)) == len(m.group(2)):
            out.append(m.group(2))
        else:
            out.append(text)
    return out


def wg_judge(rs, expected):
    got = wg_frames(rs)
    if got != list(expected):
        return [f"wiegand decodes {got}, expected {list(expected)}"]
    return []


# ---------------------------------------------------------------- graycode
def gray_count_at(rs, times):
    out = []
    for t in times:
        v = None
        for a, b, text in rs:
            if a <= t < b:
                v = int(text)
                break
        out.append(v)
    return out


# ---------------------------------------------------------------- views and sigrok-cli
def view_text(chans, end_ns, res_ns):
    """a VCD of 1-bit channels {name: [(t_ns, v)]} (first entry at 0) at resolution res_ns (1, 100 or 1000)"""
    unit = {1: "1 ns", 10: "10 ns", 100: "100 ns", 1000: "1 us"}[res_ns]
    names = list(chans)
    ids = {n: chr(33 + k) for k, n in enumerate(names)}
    lines = [f"$timescale {unit} $end", "$scope module judge $end"]
    lines += [f"$var wire 1 {ids[n]} {n} $end" for n in names]
    lines += ["$upscope $end", "$enddefinitions $end"]
    ev = {}
    for n in names:
        last = None
        for t, v in chans[n]:
            q = int(round(t / res_ns))
            if last is not None and q <= last[0]:
                raise ValueError(f"view {n}: changes at {t} ns collapse at resolution {res_ns} ns")
            ev.setdefault(q, []).append(f"{v}{ids[n]}")
            last = (q, v)
    q_end = int(round(end_ns / res_ns))
    for q in sorted(ev):
        lines.append(f"#{q}")
        if q == 0:
            lines += ["$dumpvars"] + ev[q] + ["$end"]
        else:
            lines += ev[q]
    if not ev or q_end > max(ev):
        lines.append(f"#{q_end}")
    return "\n".join(lines) + "\n"


def _cli(args):
    r = subprocess.run(["sigrok-cli"] + args, capture_output=True, text=True, timeout=TIMEOUT_S)
    if r.returncode != 0 or r.stderr.strip():
        raise RuntimeError(f"sigrok-cli {' '.join(args)}: rc={r.returncode} {r.stderr.strip()[:500]}")
    return r.stdout


def run(vcd, pd, ann, decoder, rate):
    m = re.search(r"^Samplerate: (\d+)$", _cli(["-I", "vcd", "-i", str(vcd), "--show"]), re.M)
    if not m or int(m.group(1)) != rate:
        raise RuntimeError(f"sigrok-cli --show: samplerate {m.group(1) if m else None}, the view is written at {rate}")
    text = _cli(["-I", "vcd", "-i", str(vcd), "-P", pd, "-A", ann, "--protocol-decoder-samplenum"])
    return parse(text.splitlines(), decoder, rate)


def tsv(parts):
    """parts = [(view name, rows)]"""
    out = "view\tstart_ns\tend_ns\ttext\n"
    for name, rs in parts:
        out += "".join(f"{name}\t{a}\t{b}\t{t}\n" for a, b, t in rs)
    return out


def _window(ch, lo, hi, init):
    """the changes of ch in [lo, hi) shifted to lo = 0, with the level at lo first"""
    v = init
    out = []
    for t, x in ch:
        if t < lo:
            v = x
        elif t < hi:
            out.append((t - lo, x))
    return [(0, v)] + [(t, x) for t, x in out if t > 0] if not out or out[0][0] > 0 else out


def judge(w, row, s_ns, outdir, read_mids=None):
    """sigrok on the row's judge views -> (findings, tsv text, views written, info); quad: read_mids = the time (ns after
    edge 0) of every X read, where graycode's count must equal the stimulus's x4 count (b2rows.quad_plan)"""
    p = row["proto"]
    fs, parts, views = [], [], []

    def go(name, chans, end, res, pd, ann, dec):
        path = os.path.join(outdir, f"view-{name}.vcd")
        with open(path, "w") as f:
            f.write(view_text(chans, end, res))
        views.append(path)
        rs = run(path, pd, ann, dec, int(1e9 // res))
        parts.append((name, rs))
        return rs
    if p == "nec_tx":
        import b2check
        led = b2check.led(w)
        rs = go("led", {"ir": led}, w.end_time, 100, "ir_nec:ir=ir:polarity=active-high:cd_freq=38000", NEC_ANN,
                "ir_nec")
        fs += nec_judge(rs, b2rows.nec_tx_expected(row))
    elif p == "nec_rx":
        ch = w.changes("ui_in_0")
        evs = row["events"]
        for j, ev in enumerate(evs):
            lo = s_ns + ev["at_ns"] - 500000
            hi = s_ns + evs[j + 1]["at_ns"] - 500000 if j + 1 < len(evs) else w.end_time
            k = ev["scale"]
            part = _window(ch, lo, hi, 1)
            # PROFILE §2: the event's own time axis divided by its scale k; the event starts 1 ms into the view
            view = [(0, part[0][1])] + [(int(round(500000 + (t - 500000) / k)) + 500000, x) for t, x in part[1:]]
            end = int(round(500000 + (hi - lo - 500000) / k)) + 500000
            rs = go(f"ev{j}", {"ir": view}, end, 1000, "ir_nec:ir=ir", NEC_ANN, "ir_nec")
            if ev["kind"] == "bad":
                fs += [f"event {j}: {x}" for x in nec_bad_judge(rs)]
            else:
                exp = [("R",)] if ev["kind"] == "repeat" else [("F",) + tuple(b2rows._cmd_words(ev, "event"))]
                fs += [f"event {j}: {x}" for x in nec_judge(rs, exp)]
    elif p == "wiegand":
        d0, d1 = w.changes("ui_in_0"), w.changes("ui_in_1")
        bw = row["bitwidth_ms"]
        last = max([t for t, v in d0 + d1 if v == 0] or [0])
        end = max(w.end_time, last + bw * 1000000 + 2000000)
        rs = go("wg", {"d0": d0, "d1": d1}, end, 1000, f"wiegand:d0=d0:d1=d1:bitwidth_ms={bw}", "wiegand=state",
                "wiegand")
        fs += wg_judge(rs, [b2rows.wg_bits(fr) for fr in row["frames"]])
    elif p == "quad":
        a, b = w.changes("ui_in_0"), w.changes("ui_in_1")
        # one closing single step 1 us after the end, so that graycode emits the last count (PROFILE §4)
        a = a + [(w.end_time + 1000, 1 - a[-1][1])]
        rs = go("ab", {"a": a, "b": b}, w.end_time + 2000, 1, "graycode:d0=a:d1=b", "graycode=count", "graycode")
        want_c = [r["count"] for r in b2rows.quad_plan(row)["reads"]]
        got_c = gray_count_at(rs, read_mids or [])
        if got_c != want_c:
            fs.append(f"graycode count at the reads {got_c}, the stimulus's x4 count {want_c}")
        return fs, tsv(parts), views, {"graycode": got_c}
    return fs, tsv(parts), views, {}
