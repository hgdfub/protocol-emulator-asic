#!/usr/bin/env python3
"""sigrok on the judge view (matrix U-01..U-04: "sigrok usb_packet"; design v1 G1 model-side judge).

How sigrok reads it (sigrok-cli 0.7.2, libsigrok 0.5.2 in protoemu-judge:w3): the VCD input module (-I vcd,
default options: skip to the first timestamp, no downsampling) takes each $var as a logic channel named by the
VCD name, at samplerate = 1 / timescale (the judge VCD of vcd1.to_vcd_text has 1 ns, so 1 GHz and one sample
per ns; checked per file with --show). Low speed is selected with the decoder option signalling=low-speed on
usb_signalling (J = D- high) and on usb_packet; channels dp=usb_dp, dm=usb_dm.

sigrok-cli prints an annotation as "<ss>-<es> <decoder>-1: <text>" (--protocol-decoder-samplenum) without its
class, so the decoders run once per annotation class (-A <decoder>=<class>) and every line is tagged with the
class it was asked for. The result is the C4 table of test/judges/annot.py: start_ns end_ns decoder class text;
for class data the text is the hex byte (usb_packet prints 'Databyte: %02X').

stim_findings(rows, host, bit_ns) -> findings: the harness self-check that sigrok decodes every scripted host
packet as scripted (see the function).

judge(view, rows, expected) -> findings:
  device packets = usb_packet packet-* rows that start while the chip drives (usb_dp__oe or usb_dm__oe = 1);
  - their PID sequence must equal the expected device packets of the case;
  - every chip-driven interval must hold exactly one decoded packet;
  - annot.compare_text on the rows that start in chip-driven intervals: the data bytes equal the expected
    payload bytes (all expected DATA packets in order) and no warning row (sync-err, crc5-err, crc16-err,
    usb_signalling error); packet-invalid / packet-err / packet-reserved rows there are findings too.
"""
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "judges"))
import annot  # noqa: E402

PD = "usb_signalling:signalling=low-speed:dp=usb_dp:dm=usb_dm,usb_packet:signalling=low-speed"
PACKET_CLASSES = ["sync-ok", "sync-err", "pid", "framenum", "addr", "ep", "crc5-ok", "crc5-err", "data",
                  "crc16-ok", "crc16-err", "packet-out", "packet-in", "packet-sof", "packet-setup",
                  "packet-data0", "packet-data1", "packet-data2", "packet-mdata", "packet-ack", "packet-nak",
                  "packet-stall", "packet-nyet", "packet-pre", "packet-err", "packet-split", "packet-ping",
                  "packet-reserved", "packet-invalid"]
SIGNAL_CLASSES = ["error", "stuffbit", "keep-alive", "reset"]
LINE = re.compile(r"^(\d+)-(\d+) (usb_packet|usb_signalling)-1: (.*)$")


def _cli(args):
    r = subprocess.run(["sigrok-cli"] + args, capture_output=True, text=True)
    if r.returncode != 0 or r.stderr.strip():
        raise RuntimeError(f"sigrok-cli {' '.join(args)}: rc={r.returncode} {r.stderr.strip()}")
    return r.stdout


def samplerate(vcd):
    m = re.search(r"^Samplerate: (\d+)$", _cli(["-I", "vcd", "-i", str(vcd), "--show"]), re.M)
    if not m:
        raise RuntimeError(f"sigrok-cli --show gave no samplerate for {vcd}")
    return int(m.group(1))


def rows(vcd):
    """[(start_ns, end_ns, decoder, class, text)] sorted by start."""
    rate = samplerate(vcd)
    out = []
    for dec, classes in (("usb_packet", PACKET_CLASSES), ("usb_signalling", SIGNAL_CLASSES)):
        for cls in classes:
            text = _cli(["-I", "vcd", "-i", str(vcd), "-P", PD, "-A", f"{dec}={cls}",
                         "--protocol-decoder-samplenum"])
            for line in text.splitlines():
                m = LINE.match(line)
                if not m or m.group(3) != dec:
                    raise RuntimeError(f"unexpected sigrok-cli line for {dec}={cls}: {line!r}")
                s, e, t = int(m.group(1)), int(m.group(2)), m.group(4)
                if cls == "data":
                    if not t.startswith("Databyte: "):
                        raise RuntimeError(f"data annotation {t!r}")
                    t = t[len("Databyte: "):]
                out.append((round(s * 1e9 / rate), round(e * 1e9 / rate), dec, cls, t))
    return sorted(out, key=lambda r: (r[0], r[2], r[3]))


def tsv(rs):
    return "start_ns\tend_ns\tdecoder\tclass\ttext\n" + "".join(f"{a}\t{b}\t{d}\t{c}\t{t}\n" for a, b, d, c, t in rs)


def device_intervals(view):
    times = sorted({t for n in ("usb_dp__oe", "usb_dm__oe") for t, _ in view.changes(n)})
    ivs, start = [], None
    for t in times:
        on = view.value_at("usb_dp__oe", t) or view.value_at("usb_dm__oe", t)
        if on and start is None:
            start = t
        elif not on and start is not None:
            ivs.append((start, t))
            start = None
    if start is not None:
        ivs.append((start, view.end_time))
    return ivs


ERR_CLASS = {"crc5-err": ("usb_packet", "crc5-err"), "crc16-err": ("usb_packet", "crc16-err"),
             "stuff-err": ("usb_signalling", "error")}


def stim_findings(rs, host, bit_ns):
    """Harness self-check: sigrok must decode every scripted host packet as scripted. host: the run's host
    packets (meta: pid, planted, t0, eop_end). A packet: exactly one packet-* row starting within 1 bit of t0,
    of class packet-<pid>; with a planted error, a row of its class (crc5-err, crc16-err, usb_signalling error)
    between t0 and the EOP, without one, no error row there. A keep-alive: a usb_signalling keep-alive row
    starting within 2 bits of the packet."""
    f = []
    for h in host:
        lo, hi = h["t0"] - bit_ns, h["eop_end"] + bit_ns
        if h["pid"] == "keep-alive":
            if not any(r[3] == "keep-alive" and h["t0"] - 2 * bit_ns <= r[0] <= hi for r in rs):
                f.append(f"host keep-alive at {h['t0']} ns: no sigrok keep-alive annotation")
            continue
        pk = [r for r in rs if r[2] == "usb_packet" and r[3].startswith("packet-") and abs(r[0] - h["t0"]) <= bit_ns]
        if [r[3] for r in pk] != [f"packet-{h['pid'].lower()}"]:
            f.append(f"host {h['name']} at {h['t0']} ns: sigrok packets {[r[3] for r in pk]}")
        errs = [(r[2], r[3]) for r in rs if lo <= r[0] <= hi and
                (r[3] in ("sync-err", "crc5-err", "crc16-err", "packet-invalid") or r[3] == "error")]
        want = {ERR_CLASS[h["planted"]]} if h.get("planted") else set()
        # at a bit-stuff error usb_signalling returns to idle, so usb_packet checks the CRC16 of a cut packet
        allowed = want | ({("usb_packet", "crc16-err")} if h.get("planted") == "stuff-err" else set())
        if not (want <= set(errs) <= allowed):
            f.append(f"host {h['name']} at {h['t0']} ns: sigrok error rows {sorted(set(errs))}, "
                     f"expected {sorted(want)}")
    return f


def judge(view, rs, expected):
    """expected: [(pid_name, payload)] of the device packets in order."""
    ivs = device_intervals(view)
    inside = lambda t: any(a <= t < b for a, b in ivs)  # noqa: E731
    dev_rows = [r for r in rs if inside(r[0])]
    pk = [r for r in dev_rows if r[2] == "usb_packet" and r[3].startswith("packet-")]
    f = []
    got = [r[3][len("packet-"):].upper() for r in pk]
    want = [n for n, _ in expected]
    if got != want:
        f.append(f"sigrok device packets {got}, expected {want}")
    for a, b in ivs:
        n = sum(1 for r in pk if a <= r[0] < b)
        if n != 1:
            f.append(f"chip-driven interval {a}..{b} ns holds {n} decoded packets (1 expected)")
    for r in pk:
        if r[3] in ("packet-invalid", "packet-err", "packet-reserved"):
            f.append(f"sigrok {r[3]} at {r[0]} ns: {r[4]}")
    exp_bytes = [b for n, pl in expected if n.startswith("DATA") for b in pl]
    f += annot.compare_text(tsv(dev_rows), exp_bytes, {"data"})
    return f
