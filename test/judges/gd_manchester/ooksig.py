"""sigrok ook on the chip's TX line: the third-party cross-check of the line code (W11-J, role 辰).

sigrok-cli 0.7.2 with libsigrokdecode 0.5.3 (protoemu-judge:w3; test/ledger.yaml entry sigrok-decoders) has no plain
Manchester decoder; ook (On-off keying, decodeas=Manchester) is the general one. Options fixed by PROFILE.md r1 §6:
preamble=1010 (the frame's preamble alternates, so its pulses are one bit long), preamlen=6 (the six one-bit pulses
of bits 1-7 lock it before the preamble's closing 1 1, whose half-bit pulses would reset its reference width at
the default 7), invert=yes (ook labels a bit by the level of its first half, pd.py:327-341; inverted, that is the
IEEE 802.3 value). ook is heuristic and tolerates up to 4 errors by itself (pd.py:39-42): the judge never uses that
gate; it compares every reported bit (mcheck.ook_findings).

Call pattern as test/usb_model/sigrokrun.py: the VCD input at samplerate 1 / timescale (1 ns -> 1 GHz, read back
with --show), one sigrok-cli run per annotation class (1010 bits, frame marks T/R, info), every line
"<ss>-<es> ook-1: <text>" (--protocol-decoder-samplenum); a non-zero exit or any stderr text is an error. Rows are
the C4 table of test/judges/annot.py: (start_ns, end_ns, "ook", class, text)."""
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import vcd1  # noqa: E402

PD = "ook:data=tx:decodeas=Manchester:preamble=1010:preamlen=6:invert=yes"
CLASSES = ("1010", "frame", "info")
LINE = re.compile(r"^(\d+)-(\d+) ook-1: (.*)$")
TIMEOUT_S = 600


def _cli(args):
    r = subprocess.run(["sigrok-cli"] + args, capture_output=True, text=True, timeout=TIMEOUT_S)
    if r.returncode != 0 or r.stderr.strip():
        raise RuntimeError(f"sigrok-cli {' '.join(args)}: rc={r.returncode} {r.stderr.strip()[:500]}")
    return r.stdout


def write_tx_vcd(changes, end_ns, path):
    """a VCD of the TX line alone (channel tx), 1 ns timescale, ending at end_ns"""
    text = vcd1.to_vcd_text(vcd1.Wave({"tx": list(changes)}, end_ns), module="judge")
    if not text.rstrip().endswith(f"#{end_ns}"):
        text += f"#{end_ns}\n"
    pathlib.Path(path).write_text(text)
    back = vcd1.parse_file(str(path))
    if back.end_time != end_ns or back.changes("tx") != list(changes):
        raise RuntimeError(f"{path}: written VCD does not read back as the TX line")


def samplerate(vcd):
    m = re.search(r"^Samplerate: (\d+)$", _cli(["-I", "vcd", "-i", str(vcd), "--show"]), re.M)
    if not m:
        raise RuntimeError(f"sigrok-cli --show gave no samplerate for {vcd}")
    return int(m.group(1))


def rows(vcd):
    rate = samplerate(vcd)
    out = []
    for cls in CLASSES:
        text = _cli(["-I", "vcd", "-i", str(vcd), "-P", PD, "-A", f"ook={cls}", "--protocol-decoder-samplenum"])
        for line in text.splitlines():
            m = LINE.match(line)
            if not m:
                raise RuntimeError(f"unexpected sigrok-cli line for ook={cls}: {line!r}")
            out.append((round(int(m.group(1)) * 1e9 / rate), round(int(m.group(2)) * 1e9 / rate), "ook", cls,
                        m.group(3)))
    return sorted(out, key=lambda r: (r[0], r[3]))


def tsv(rs):
    return "start_ns\tend_ns\tdecoder\tclass\ttext\n" + "".join(f"{a}\t{b}\t{d}\t{c}\t{t}\n" for a, b, d, c, t in rs)
