"""Third-party decode of the SSI judge view (column `sig`; docs/plans/w11/judge-ssi/PROFILE.md §6): sigrok spi
0.5.3 (libsigrokdecode 0.5.3, sigrok-cli 0.7.2 in protoemu-judge:w3) with CLK = ssi_clk, MISO = ssi_data, no CS,
cpol 1, cpha 0 (mode 2: samples at every falling edge), msb-first, wordsize 25. Without CS the decoder takes
every falling edge and cuts words by bit count only, so a frame of 25 falls gives one word (1 << 24) | position
(the first bit is DATA's idle level at F1) and a frame with a missing clock gives no word or a shifted one.
sigrok-cli prints "<ss>-<es> spi-1: <text>" (--protocol-decoder-samplenum) without the class, so it runs once per
class (miso-data, warnings). rows() -> [(start_ns, end_ns, "spi", class, text)], class "warnings" renamed
"warning" (annot contract C8); judge(rows, expected_words) -> findings (annot.compare_text: the miso-data words
equal the expected words one by one, no warning row)."""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import annot  # noqa: E402  (W3, unchanged)
import ssiprofile as P  # noqa: E402

PD = (f"spi:clk={P.VIEW_CLK}:miso={P.VIEW_DATA}:cpol={P.SIGROK['cpol']}:cpha={P.SIGROK['cpha']}"
      f":bitorder={P.SIGROK['bitorder']}:wordsize={P.SIGROK['wordsize']}")
CLASSES = (("miso-data", "miso-data"), ("warnings", "warning"))
LINE = re.compile(r"(\d+)-(\d+) spi-1: (.*)")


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
    rate = samplerate(vcd)
    out = []
    for cls, name in CLASSES:
        text = _cli(["-I", "vcd", "-i", str(vcd), "-P", PD, "-A", f"spi={cls}", "--protocol-decoder-samplenum"])
        for line in text.splitlines():
            m = LINE.fullmatch(line.strip())
            if not m:
                raise RuntimeError(f"unexpected sigrok-cli line for spi={cls}: {line!r}")
            out.append((round(int(m.group(1)) * 1e9 / rate), round(int(m.group(2)) * 1e9 / rate), "spi", name,
                        m.group(3)))
    return sorted(out, key=lambda r: (r[0], r[3]))


def tsv(rs):
    return "start_ns\tend_ns\tdecoder\tclass\ttext\n" + "".join(f"{a}\t{b}\t{d}\t{c}\t{t}\n" for a, b, d, c, t in rs)


def words(rs):
    return [int(r[4], 16) for r in rs if r[3] == "miso-data"]


def judge(rs, expected):
    return annot.compare_text(tsv(rs), list(expected), {"miso-data"})
