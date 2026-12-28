#!/usr/bin/env python3
"""Offline self-test of the runner's VIEW hash lines (W7-M1b; P6 review round 2 N1, MAIN-NOTE-20261207 of W7-M1b).

The view is the source plus one `include` line, so its sha256 does not identify the property file (N1). The runner
must print, for every job, one line `VIEW props <path> sha256=<hex>` per props file and `VIEW plant plants/<name>.json
sha256=<hex>` for a plant, and in official mode a `PROPS-SHA256` line after the PROOF line. No SBY, no yosys: this test
calls the view builder on a one-module stand-in chip and the runner's main() with run_job replaced.
W7-C2 round 8 (ruling W7-217, owner Q30 (a); docs/plans/w7-c2/DISPATCH-5.md item 1): the props line was
`PROOF-PROPS`; it starts with PROOF, so tools/coverage/README.md C.21 (round 4) refused every receipt that held it.
The owner chose renaming the producer's line over loosening the judge: it is now `PROPS-SHA256`, and in official
mode the PASS line is the only line that starts with PROOF, in run_formal.py and in test/formal/f4_pin.py (whose
main() is called here with its guard and run_job replaced).
Run locally (tools/hostguard/hostguard.sh python3 -I ...) or in the image, from the repository root:
    python3 test/formal/selftest/test_view_hashes.py
Prints "VIEWHASH OK|BAD <what>" and "VIEWHASH SUMMARY ok=N bad=M"; exit 0 iff M = 0.
"""
import contextlib
import hashlib
import io
import os
import re
import shutil
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
FORMAL = os.path.dirname(HERE)
sys.path.insert(0, FORMAL)
import jobs as J  # noqa: E402
import run_formal as R  # noqa: E402

ok = bad = 0


def chk(cond, what):
    global ok, bad
    if cond:
        ok += 1
        print(f"VIEWHASH OK  {what}")
    else:
        bad += 1
        print(f"VIEWHASH BAD {what}")


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def props_lines(vlines):
    return [m.groups() for v in vlines for m in [re.fullmatch(r"VIEW props (\S+) sha256=([0-9a-f]{64})", v)] if m]


def main():
    tmp = tempfile.mkdtemp(prefix="viewhash-")
    try:
        root = os.path.join(tmp, "root")
        os.makedirs(os.path.join(root, "tt", "src"))
        open(os.path.join(root, "tt", "src", "protoemu_chip.v"), "w").write(
            "module protoemu_chip (input wire clk);\n  wire w; // VIEWHASH-ANCHOR\nendmodule\n")
        st = os.path.join(tmp, "standins", "m1")
        os.makedirs(st)
        for f in ("standin_prog_good.v", "standin_rec_good.v"):
            open(os.path.join(st, f), "w").write("module m1_standin (); endmodule\n")
        a = types.SimpleNamespace(root=root, chip="tt/src/protoemu_chip.v")
        # two jobs that differ only in the props file
        ja = J.job("vh_a", "p6", "chip", "bmc", 1, "pass", init="RESET", props=["props/p6.svh"])
        jb = J.job("vh_b", "p6", "chip", "bmc", 1, "pass", init="RESET", props=["props/cap.svh"])
        out = {}
        for j in (ja, jb):
            d = os.path.join(tmp, j["name"])
            os.makedirs(d)
            _, _, vl = R.build_chip_view(j, a, os.path.join(tmp, "standins"), d)
            out[j["name"]] = vl
        pa, pb = props_lines(out["vh_a"]), props_lines(out["vh_b"])
        chk(len(pa) == 1 and pa[0][0] == "props/p6.svh", f"job a prints one VIEW props line for props/p6.svh: {pa}")
        chk(len(pb) == 1 and pb[0][0] == "props/cap.svh", f"job b prints one VIEW props line for props/cap.svh: {pb}")
        chk(bool(pa) and bool(pb) and pa[0][1] != pb[0][1], "the two props hashes differ")
        chk(bool(pa) and pa[0][1] == sha(os.path.join(FORMAL, "props", "p6.svh")), "job a's props hash = sha256 of p6.svh")
        # N1 itself: the view hashes of the two jobs, printed for the record (they differ only by the include line)
        va = [v for v in out["vh_a"] if v.startswith("VIEW view ")]
        chk(len(va) == 1, "one VIEW view line")
        # a plant job prints the plant file's hash
        pj = os.path.join(FORMAL, "plants", "vh_selftest_plant.json")
        jp = J.job("vh_p", "p6", "chip", "bmc", 1, "fail", init="RESET", props=["props/p6.svh"],
                   plant="vh_selftest_plant", tag="X")
        d = os.path.join(tmp, "vh_p")
        os.makedirs(d)
        _, _, vl = R.build_chip_view(jp, a, os.path.join(tmp, "standins"), d)
        pl = [v for v in vl if v.startswith("VIEW plant ")]
        chk(pl == [f"VIEW plant plants/vh_selftest_plant.json sha256={sha(pj)}"], f"plant job prints the plant hash: {pl}")
        # official mode: the receipt carries the props hash on the line after the PROOF line
        R.run_job = lambda j, a, s: True
        R.standins_dir = lambda a: os.path.join(tmp, "standins")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = R.main(["--root", root, "--out", os.path.join(tmp, "o"), "--official", "P6-X:p6", "--rtl", "0" * 40,
                         "p6_kind_reset"])
        lines = buf.getvalue().splitlines()
        i = next((k for k, ln in enumerate(lines) if ln.startswith("PROOF\tPASS\t")), None)
        # W7-C2 round 8 (ruling W7-217): the line after the PROOF line is PROPS-SHA256 (was PROOF-PROPS)
        want = f"PROPS-SHA256\tP6-X\tp6\tprops/p6.svh\tsha256={sha(os.path.join(FORMAL, 'props', 'p6.svh'))}"
        chk(rc == 0 and i is not None and i + 1 < len(lines) and lines[i + 1] == want,
            f"official mode prints '{want[:40]}...' after the PROOF line (rc={rc})")
        proofs = [ln for ln in lines if ln.startswith("PROOF")]
        chk(len(proofs) == 1 and proofs[0] == lines[i] if i is not None else False,
            f"official mode: the PASS line is the only line that starts with PROOF (C.21 round 4): {proofs}")
        # the same lines from test/formal/f4_pin.py's official mode (its guard and run_job replaced; job l9_r3pdr,
        # the LONG-008 job of the official runs w7f4-r3off and w7zr-off)
        import f4_pin as F
        F.freeze = lambda j: None
        F.check = lambda text, nets, sha=None: []
        F.key_problems = lambda j, sha: []
        fj = {x["name"]: x for x in F.J.JOBS}["l9_r3pdr"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = F.main(["--root", root, "--out", os.path.join(tmp, "o4"), "--official", "LONG-008:t4-lemma-l9",
                         "--rtl", "0" * 40, "l9_r3pdr"])
        lines = buf.getvalue().splitlines()
        i = next((k for k, ln in enumerate(lines) if ln.startswith("PROOF\tPASS\t")), None)
        want = [f"PROPS-SHA256\tLONG-008\tt4-lemma-l9\t{p}\tsha256={sha(os.path.join(FORMAL, p))}" for p in fj["props"]]
        chk(rc == 0 and i is not None and lines[i + 1:i + 1 + len(want)] == want and len(want) >= 1,
            f"f4_pin.py official mode prints {len(want)} PROPS-SHA256 line(s) after the PROOF line (rc={rc})")
        proofs = [ln for ln in lines if ln.startswith("PROOF")]
        chk(len(proofs) == 1 and i is not None and proofs[0] == lines[i],
            f"f4_pin.py official mode: the PASS line is the only line that starts with PROOF: {proofs}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"VIEWHASH SUMMARY ok={ok} bad={bad}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
