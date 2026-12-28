#!/usr/bin/env python3
"""Mutants of tools/ditto (W3 WP8a): one exact single-point replacement each in the encoder, the decoder, the
replay, the driver or Q/MISR, applied in place in the stage, then the whole test entry (tools/ditto/test/
run_tests.sh: dune tests + Python tests), then the file is restored. Run from the stage root inside the image.
A mutant is KILLED when the run exits non-zero with both SUMMARY lines (the tests ran) and at least one FAIL line
of a test that passes in the unedited baseline (the baseline's own FAIL lines, if any, are printed and do not
count); a mutant that does not build counts as NOT KILLED and is reported. Baseline (no edit) first."""
import re
import subprocess
import sys

MUTANTS = [
    # encoder (encode.py)
    ("e1 SHORT_PIN only up to interval 1023 (field width 10)", "tools/ditto/encode.py",
     'if bin(delta).count("1") == 1 and interval <= 2047:', 'if bin(delta).count("1") == 1 and interval <= 1023:'),
    ("e2 MISR polynomial 0x04C11DB6", "tools/ditto/encode.py", "MISR_POLY = 0x04C11DB7", "MISR_POLY = 0x04C11DB6"),
    ("e3 snapshot rule: the checkpoint of c carries m(c), not m(c+1)", "tools/ditto/encode.py",
     "b += checkpoint(p_this, p_stream, ((c & M32) >> p_this) & 63, m_next)",
     "b += checkpoint(p_this, p_stream, ((c & M32) >> p_this) & 63, misr)"),
    ("e4 same-cycle merge off: only the lowest changed bit (tape.md 5.4 calibration mutant)", "tools/ditto/encode.py",
     "    return long_pin(m_new, interval)\n",
     "    return short_pin((delta & -delta).bit_length() - 1, interval) if interval <= 2047 else long_pin(m_new, interval)\n"),
    ("e5 host record after a pin record of its cycle gets a nonzero interval", "tools/ditto/encode.py",
     "iv = 0 if (b and c > 0) else c - last_timed", "iv = c - last_timed"),
    ("e6 checkpoint one cycle late", "tools/ditto/encode.py", "cp_here = c == next_cp", "cp_here = c == next_cp + 1"),
    ("e7 HOST_OP type field one bit lower", "tools/ditto/encode.py",
     "return [0xA000 | (typ << 10) | addr, data, interval]", "return [0xA000 | (typ << 9) | addr, data, interval]"),
    ("e8 checkpoint sequence field 5 bits", "tools/ditto/encode.py",
     "((c & M32) >> p_this) & 63, m_next)", "((c & M32) >> p_this) & 31, m_next)"),
    ("e9 TAPE_END interval off by one", "tools/ditto/encode.py",
     "tape_end_record(0, e - last_timed)", "tape_end_record(0, e - last_timed + 1)"),
    ("e10 fold of Q[46:31] instead of Q[46:32]", "tools/ditto/encode.py",
     "return (q & M32) ^ ((q >> 32) & M32)", "return (q & M32) ^ ((q >> 31) & M32)"),
    ("e11 a PAIR never takes effect", "tools/ditto/encode.py", "                new_pair = ev[1]\n", "                pass\n"),
    ("e12 chain: close reserve 5 instead of 7", "tools/ditto/encode.py", "CLOSE_RESERVE = 7", "CLOSE_RESERVE = 5"),
    ("e13 chain: the FF-queue head is written to the SRAM in a read cycle", "tools/ditto/encode.py",
     "self.h = 1 if (not self.r and self.q > 0", "self.h = 1 if (self.q > 0"),
    # decoder (tape.ml)
    ("d1 SHORT_PIN interval field 10 bits", "tools/ditto/tape.ml",
     "let code = (w0 lsr 11) land 0xF and iv = w0 land 0x7FF in", "let code = (w0 lsr 11) land 0xF and iv = w0 land 0x3FF in"),
    ("d2 pair code 13 flips only pin a", "tools/ditto/tape.ml",
     "| Some (a, b) -> (1 lsl a) lor (1 lsl b)\n", "| Some (a, b) -> ignore b; (1 lsl a)\n"),
    ("d3 LONG_PIN M field 12 bits", "tools/ditto/tape.ml",
     "let v = w0 land 0x1FFF and iv = w.(wi + 1) in", "let v = w0 land 0x0FFF and iv = w.(wi + 1) in"),
    ("d4 host records 3 cycles apart accepted", "tools/ditto/tape.ml", "Some h when c - h < 4 ->", "Some h when c - h < 3 ->"),
    ("d5 two checkpoints in one cycle allowed", "tools/ditto/tape.ml",
     "let lo = if !last_kind = KCp then !last_timed + 1 else !last_timed in", "let lo = !last_timed in"),
    ("d6 next checkpoint c + 2^P_next instead of the next multiple", "tools/ditto/tape.ml",
     "next_cp := ((c lsr pn) + 1) lsl pn;", "next_cp := c + (1 lsl pn);"),
    ("d7 HOST_OP type field one bit lower", "tools/ditto/tape.ml",
     "let op = { M.typ = (w0 lsr 10) land 7;", "let op = { M.typ = (w0 lsr 9) land 7;"),
    ("d8 TAPE_END cycle one early", "tools/ditto/tape.ml", "let e = timed wi iv in", "let e = timed wi iv - 1 in"),
    # replay (replay.ml)
    ("r1 M applied one cycle late", "tools/ditto/replay.ml",
     "M.step s ~v:ms.(cy) ?op:ops.(cy) ()", "M.step s ~v:(if cy > 0 then ms.(cy - 1) else 0) ?op:ops.(cy) ()"),
    ("r2 OP applied one cycle late", "tools/ditto/replay.ml",
     "M.step s ~v:ms.(cy) ?op:ops.(cy) ()", "M.step s ~v:ms.(cy) ?op:(if cy > 0 then ops.(cy - 1) else None) ()"),
    ("r3 forced checkpoint not compared", "tools/ditto/replay.ml",
     "if cp.Tape.misr = !misr then incr n_ok else mismatch cp cp.Tape.cyc !misr", "ignore cp; incr n_ok"),
    ("r4 window start not kept", "tools/ditto/replay.ml", "last_ok := Some cy;", "last_ok := None;"),
    # Q and MISR (q.ml, shared by the driver and the replay)
    ("q1 uio_out and uio_oe swapped in Q", "tools/ditto/q.ml",
     "  lor ((o.M.uio_out land 0xFF) lsl 7)\n  lor ((o.M.uio_oe land 0xFF) lsl 15)\n",
     "  lor ((o.M.uio_oe land 0xFF) lsl 7)\n  lor ((o.M.uio_out land 0xFF) lsl 15)\n"),
    ("q2 MISR polynomial 0x04C11DB6 (replay side)", "tools/ditto/q.ml", "let poly = 0x04C11DB7", "let poly = 0x04C11DB6"),
    # driver (drive.ml)
    ("v1 no self-drive mask: M = V", "tools/ditto/drive.ml",
     "let m = v land lnot (mask lsl 5) land 0x1FFF in", "let m = v land 0x1FFF in"),
    ("v2 V(R+1) not reset", "tools/ditto/drive.ml", "let v = if c < 2 then 0 else vs.(c) in",
     "let v = if c < 1 then 0 else vs.(c) in"),
    ("v3 respacing gap - 1", "tools/ditto/drive.ml", "max (o + prev_shift) (cyc.(j - 1) + gap)",
     "max (o + prev_shift) (cyc.(j - 1) + gap - 1)"),
]
NOISE = re.compile(r"Cache directories|disabling|^cache$|Hint: Make sure")


def run_tests():
    p = subprocess.run(["bash", "tools/ditto/test/run_tests.sh"], capture_output=True, text=True)
    lines = [l for l in (p.stdout + p.stderr).splitlines() if not NOISE.search(l)]
    return p.returncode, lines


BASE_FAILS = set()   # FAIL lines of the unedited baseline (known, reported failures; questions.txt Q14)


def run_one(name, path, old, new):
    orig = None
    if path is not None:
        orig = open(path).read()
        if orig.count(old) != 1:
            print(f"== {name}: EDIT DID NOT APPLY (found {orig.count(old)} times)")
            return False
        open(path, "w").write(orig.replace(old, new))
    try:
        rc, lines = run_tests()
    finally:
        if orig is not None:
            open(path, "w").write(orig)
    summ = [l for l in lines if l.startswith("SUMMARY:")]
    fails = [l for l in lines if l.startswith("FAIL ")]
    names = {l.split(":")[0] for l in fails}
    if path is None:
        BASE_FAILS.update(names)
        ok = len(summ) == 2
        print(f"== m0 baseline (no edit): rc={rc}, {' / '.join(summ) or 'no SUMMARY'} -> {'OK' if ok else 'BAD'}")
        for l in fails:
            print("     baseline " + (l if len(l) <= 160 else l[:157] + "..."))
        return ok
    new_fails = [l for l in fails if l.split(":")[0] not in BASE_FAILS]
    fails = new_fails
    if rc != 0 and fails and len(summ) == 2:
        print(f"== {name}: KILLED rc={rc}, {' / '.join(summ)}")
        for l in fails[:8]:
            print("     " + (l if len(l) <= 170 else l[:167] + "..."))
        if len(fails) > 8:
            print(f"     ... {len(fails) - 8} more FAIL lines")
        return True
    if len(summ) < 2:
        print(f"== {name}: NOT KILLED - did not build/run (rc={rc}):")
        for l in lines[-12:]:
            print("     " + l)
        return False
    print(f"== {name}: SURVIVED rc={rc}, {' / '.join(summ)}")
    return False


def main(argv):
    only = set(argv)
    good = run_one("m0", None, None, None)
    sel = [m for m in MUTANTS if not only or m[0].split()[0] in only]
    killed = sum(run_one(*m) for m in sel)
    print(f"mutants: {len(sel)}, killed: {killed}, not killed: {len(sel) - killed}; baseline {'OK' if good else 'BAD'}")
    return 0 if good and killed == len(sel) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
