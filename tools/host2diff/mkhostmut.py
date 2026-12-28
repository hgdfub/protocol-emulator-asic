"""W7-D part 1 (role 乙): build copies of host 1 for the calibration of the differential bench.

    python3 -I mkhostmut.py REPO OUTDIR [NAME ...]

OUTDIR/<name>/host1.py with its own hostif.py (fw/host/hostif.py) and delays.py (test/host/delays.py), so that a copy
runs entirely from its own files (host1.py loads them from its directory). `host1copy` is the unchanged copy; every
other name has exactly one planted change (it must apply exactly once, else this script exits 1). The `start-*`
cases are hosts that are shorter, empty or do not start. Prints one line per copy: `HOSTMUT <name> <file> <why>`.

Mutants adapted from the 13 RTL mutants of u06 §2.7 (docs/plans/2026-11-19-w4-understand/06-appA-host-if.md:696-706)
where a host has the same fault; the others of that list have no host analogue and are run as bad RTL
(docs/plans/w4-i/diff/mutants/u-*.patch on hw/rtl, docs/plans/w7-d/job.sh). Plus the host faults of A.2 / A.2.4."""
import os
import shutil
import sys

LIST = [
    # name, file, old, new, why
    ("hm-ack-not-inverted", "hostif.py", "if miso[1] != (~out[0]) & 0xFF:", "if miso[1] != out[0]:",
     "u06 2.7 'ACK not inverted': the host expects ACK = C (A.3.2)"),
    ("hm-push-word-late", "hostif.py",
     "_words(list(tx_words) + [0] * (n - n_tx))", "_words(([0] + list(tx_words))[:n_tx] + [0] * (n - n_tx))",
     "u06 2.7 'push one word late': each TX word is clocked one word late (A.6.8)"),
    ("hm-eff-from-request", "hostif.py",
     "eff_rx, eff_tx = min(n_rx, rx_avail), min(n_tx, tx_free)", "eff_rx, eff_tx = n_rx, min(n_tx, tx_free)",
     "u06 2.7 'snapshot taken at byte 1' (host side: effective RX count not from the CNT snapshot, A.6.8)"),
    ("hm-crc-swapped", "hostif.py",
     "crc = crc16([c & 3, (mosi[1] + j) % prog_depth, mosi[2 + 2 * j], mosi[3 + 2 * j]], crc)",
     "crc = crc16([c & 3, (mosi[1] + j) % prog_depth, mosi[3 + 2 * j], mosi[2 + 2 * j]], crc)",
     "u06 2.7 'CRC byte order swapped': the write-log CRC over WL before WH (A.10.2)"),
    ("hm-read-byte-order", "hostif.py",
     "return [(miso[3 + 2 * j] << 8) | miso[4 + 2 * j] for j in range(n)]",
     "return [(miso[4 + 2 * j] << 8) | miso[3 + 2 * j] for j in range(n)]",
     "u06 2.7 'READ copying both bytes separately' (host side: a READ word assembled from the wrong bytes, A.6.2)"),
    ("hm-cs-kept-on-cut", "host1.py", "CUT_RELEASES_CS = True", "CUT_RELEASES_CS = False",
     "u06 2.7 'frame state not reset at CS_n high (H1)' (host side: CS_n not released after a cut frame, A.3.1)"),
    ("hm-no-refusal", "hostif.py",
     '        if miso[1] == 0x00:\n            raise Refused("command 0x%02X refused (status %s)" % (out[0], self.last_status))\n',
     "", "u06 2.7 'halted check removed' / 'refusal bit' (host side: ACK 00 not taken as a refusal, A.7)"),
    ("hm-sample-early", "host1.py", "SAMPLE_SHIFT = 0", "SAMPLE_SHIFT = -6",
     "A.2.4 bad early sampler: each bit sampled 2 T after the preceding rising SCK edge"),
    ("hm-dspi-9", "delays.py", "D_SPI = 8", "D_SPI = 9",
     "A.2.2-legal but not the HOST-API schedule: SCK period 9 T"),
    ("hm-lsb-first", "host1.py", "bits = [(out[r // 8] >> (7 - r % 8)) & 1 for r in range(nbits)]",
     "bits = [(out[r // 8] >> (r % 8)) & 1 for r in range(nbits)]", "A.2.1: bits LSB first"),
    ("hm-skip-postread", "hostif.py",
     "        e = self.read(RA_HIF_ERR, 1)[0]\n        if e & MARK_REF:\n",
     "        e = 0\n        if e & MARK_REF:\n", "A.6.12: MARK without the HIF_ERR read after it"),
]
START = {
    "start-empty": ("def run(scenario, link):\n    return {'frames': [], 'steps': []}\n",
                    "returns at once with an empty report"),
    "start-half": (None, "runs only the first half of the steps of each scenario"),
    "start-import-error": ("raise ImportError('planted: this host does not load')\n", "does not load"),
    "start-catch-abort": ("def run(scenario, link):\n    if scenario['id'].startswith('s01'):\n        try:\n"
                          "            while True:\n                link.tick(1, 0, 0)\n        except link.Abort:\n"
                          "            pass\n    return {'frames': [], 'steps': []}\n",
                          "W7-D part 5 (blind case hb-catch-abort): in s01 ticks past the cycle budget, catches "
                          "link.Abort and returns; the bench must still record status abort"),
    "start-raise": ("def run(scenario, link):\n    raise RuntimeError('planted: the host stops at once')\n",
                    "raises before any frame"),
}


def copy_base(repo, d):
    os.makedirs(d, exist_ok=True)
    shutil.copy(os.path.join(repo, "tools/host2diff/host1.py"), os.path.join(d, "host1.py"))
    shutil.copy(os.path.join(repo, "fw/host/hostif.py"), os.path.join(d, "hostif.py"))
    shutil.copy(os.path.join(repo, "test/host/delays.py"), os.path.join(d, "delays.py"))


def main(argv):
    if len(argv) < 3:
        print("usage: mkhostmut.py REPO OUTDIR [NAME ...]")
        return 2
    repo, out = argv[1], argv[2]
    names = argv[3:] or (["host1copy"] + [m[0] for m in LIST] + sorted(START))
    known = {"host1copy"} | {m[0] for m in LIST} | set(START)
    bad = [n for n in names if n not in known]
    if bad:
        print(f"unknown names {bad}")
        return 2
    rc = 0
    for name in names:
        d = os.path.join(out, name)
        if os.path.exists(d):
            shutil.rmtree(d)
        if name in START:
            body, why = START[name]
            os.makedirs(d)
            if body is None:
                copy_base(repo, d)
                p = os.path.join(d, "host1.py")
                s = open(p).read()
                old = '    steps = [h.run_step(i, st) for i, st in enumerate(scenario["steps"])]'
                new = '    steps = [h.run_step(i, st) for i, st in enumerate(scenario["steps"][:len(scenario["steps"]) // 2])]'
                if s.count(old) != 1:
                    print(f"HOSTMUT {name} host1.py DOES-NOT-APPLY")
                    rc = 1
                    continue
                open(p, "w").write(s.replace(old, new))
            else:
                open(os.path.join(d, "host1.py"), "w").write(body)
            print(f"HOSTMUT {name} host1.py {why}")
            continue
        copy_base(repo, d)
        if name == "host1copy":
            print("HOSTMUT host1copy - unchanged copy of host1.py, hostif.py, delays.py")
            continue
        _, f, old, new, why = next(m for m in LIST if m[0] == name)
        p = os.path.join(d, f)
        s = open(p).read()
        if s.count(old) != 1:
            print(f"HOSTMUT {name} {f} DOES-NOT-APPLY ({s.count(old)} sites)")
            rc = 1
            continue
        open(p, "w").write(s.replace(old, new))
        print(f"HOSTMUT {name} {f} {why}")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
