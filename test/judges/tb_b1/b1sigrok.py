"""Third-party decode of the judge-b1 views (column `sig`; docs/plans/w11/judge-b1/PROFILE.md 2.5, 3.4, 4.4): sigrok
decoders spi, i2s, dmx512 of libsigrokdecode 0.5.3 through sigrok-cli 0.7.2 (protoemu-judge:w3). sigrok-cli prints
"<ss>-<es> <dec>-1: <text>" (--protocol-decoder-samplenum) without the class, so it runs once per class.
rows(proto, vcd) -> [(start_ns, end_ns, decoder, class, text)] in (start, class) order; judges:
  spi_judge(rows, mosi, miso)   mosi-data = mosi, miso-data = miso (hex bytes), no "warnings" row
  i2s_judge(rows, expected)     left/right annotations in time order: first left, channels alternate, values =
                                expected then 0 (PROFILE 3.3), at least len(expected) words; no "warnings" row
  dmx_judge(rows, slots)        one file per packet: one "break", one "startcode", data = slots, no "error" row
Every sigrok-cli call has a timeout (SIGROK_TIMEOUT_S, default 600 s). The image's decoder files are compared with
the pinned sha256 by run-b1.sh (CHECK decoders)."""
import os
import re
import subprocess

import b1prof as P

TIMEOUT_S = int(os.environ.get("SIGROK_TIMEOUT_S", "600"))
PD = {"spi": "spi:clk=spi_sck:mosi=spi_mosi:miso=spi_miso:cs=spi_cs:cpol={cpol}:cpha={cpha}:bitorder=msb-first"
             ":wordsize=8",
      "i2s": "i2s:sck=i2s_sck:ws=i2s_ws:sd=i2s_sd",
      "dmx": "dmx512:dmx=dmx"}
DEC = {"spi": "spi", "i2s": "i2s", "dmx": "dmx512"}
CLASSES = {"spi": ("mosi-data", "miso-data", "warnings"), "i2s": ("left", "right", "warnings"),
           "dmx": ("break", "startcode", "data", "error")}
INPUT = {"spi": "vcd", "i2s": "vcd", "dmx": f"vcd:downsample={P.DMX_SIGROK_DOWNSAMPLE}"}
SHA256 = {"spi": "57d988e806614821d8aff561eca2f723f8a789e3b334755e8e97471e47bb212d",
          "i2s": "c49f3d2090c3359fcbf8d6d72f9aaef0497de471bd8db585b148bb3b717b1de6",
          "dmx512": "58dc674602e84d80f67ff80c821831245e5dfcbedbdb9dc0a9bef0e43d395364"}


def _cli(args):
    r = subprocess.run(["sigrok-cli"] + args, capture_output=True, text=True, timeout=TIMEOUT_S)
    if r.returncode != 0 or r.stderr.strip():
        raise RuntimeError(f"sigrok-cli {' '.join(args)}: rc={r.returncode} {r.stderr.strip()[:500]}")
    return r.stdout


def samplerate(vcd, inp="vcd"):
    m = re.search(r"^Samplerate: (\d+)$", _cli(["-I", inp, "-i", str(vcd), "--show"]), re.M)
    if not m:
        raise RuntimeError(f"sigrok-cli --show gave no samplerate for {vcd}")
    return int(m.group(1))


def rows(proto, vcd, mode=0):
    inp = INPUT[proto]
    rate = samplerate(vcd, inp)
    cp = 1 if mode == 3 else 0
    pd = PD[proto].format(cpol=cp, cpha=cp)
    dec = DEC[proto]
    line = re.compile(r"(\d+)-(\d+) " + re.escape(dec) + r"-1: (.*)")
    out = []
    for cls in CLASSES[proto]:
        text = _cli(["-I", inp, "-i", str(vcd), "-P", pd, "-A", f"{dec}={cls}", "--protocol-decoder-samplenum"])
        for ln in text.splitlines():
            m = line.fullmatch(ln.strip())
            if not m:
                raise RuntimeError(f"unexpected sigrok-cli line for {dec}={cls}: {ln!r}")
            out.append((round(int(m.group(1)) * 1e9 / rate), round(int(m.group(2)) * 1e9 / rate), dec, cls,
                        m.group(3)))
    return sorted(out, key=lambda r: (r[0], r[3]))


def tsv(rs):
    return "start_ns\tend_ns\tdecoder\tclass\ttext\n" + "".join(f"{a}\t{b}\t{d}\t{c}\t{t}\n" for a, b, d, c, t in rs)


def _seq(got, want, what):
    f = []
    for i in range(max(len(got), len(want))):
        if i >= len(got):
            f.append(f"{what} {i}: missing, expected 0x{want[i]:02X}")
        elif i >= len(want):
            f.append(f"{what} {i}: extra 0x{got[i]:02X}")
        elif got[i] != want[i]:
            f.append(f"{what} {i}: 0x{got[i]:02X}, expected 0x{want[i]:02X}")
    return f


def spi_judge(rs, mosi, miso):
    f = [f"warning row at {r[0]} ns: {r[4]}" for r in rs if r[3] == "warnings"]
    f += _seq([int(r[4], 16) for r in rs if r[3] == "mosi-data"], list(mosi), "mosi byte")
    f += _seq([int(r[4], 16) for r in rs if r[3] == "miso-data"], list(miso), "miso byte")
    return f


def i2s_words(rs):
    out = []
    for r in rs:
        if r[3] in ("left", "right"):
            m = re.fullmatch(r"(Left|Right) channel: ([0-9a-f]{8})", r[4])
            if not m:
                raise RuntimeError(f"unexpected i2s annotation {r[4]!r}")
            out.append((0 if m.group(1) == "Left" else 1, int(m.group(2), 16)))
    return out


def i2s_judge(rs, expected):
    f = [f"warning row at {r[0]} ns: {r[4]}" for r in rs if r[3] == "warnings"]
    got = i2s_words(rs)
    if len(got) < len(expected):
        f.append(f"{len(got)} words decoded, expected at least {len(expected)}")
    for i, (ch, v) in enumerate(got):
        want = expected[i] if i < len(expected) else 0
        if ch != i % 2:
            f.append(f"word {i}: channel {'right' if ch else 'left'}, expected {'right' if i % 2 else 'left'}")
            break
        if v != want:
            f.append(f"word {i}: 0x{v:08X}, expected 0x{want:08X}")
    return f


def dmx_cut(view, breaks, j, end, pre=20_000):
    """the view of packet j for the dmx512 decoder: from pre ns before its BREAK's fall to the next BREAK's fall (or
    end), times shifted to start at 0 -> (offset_ns, {"dmx": changes}, length_ns) (PROFILE 4.4)"""
    a = max(0, breaks[j] - pre)
    z = breaks[j + 1] if j + 1 < len(breaks) else end
    v0 = [v for t, v in view if t <= a][-1]
    return a, {"dmx": [(0, v0)] + [(t - a, v) for t, v in view[1:] if a < t < z]}, z - a


def dmx_values(rs):
    out = []
    for r in rs:
        if r[3] == "data":
            m = re.fullmatch(r"(\d+) / 0x([0-9a-f]+)", r[4])
            if not m or int(m.group(1)) != int(m.group(2), 16):
                raise RuntimeError(f"unexpected dmx512 data annotation {r[4]!r}")
            out.append(int(m.group(1)))
    return out


def dmx_judge(rs, slots):
    f = [f"error row at {r[0]} ns: {r[4]}" for r in rs if r[3] == "error"]
    nb = sum(1 for r in rs if r[3] == "break")
    ns = sum(1 for r in rs if r[3] == "startcode")
    if nb != 1 or ns != 1:
        f.append(f"{nb} break and {ns} start code annotations, expected 1 and 1")
    f += _seq(dmx_values(rs), list(slots), "slot")
    return f
