#!/usr/bin/env python3
"""Tests of tools/r4/r4check.py (W11-R4) on copies of a frozen fault-free run directory changed in known ways
(the fixtures of test_classify.py). Run under hostguard:
  tools/hostguard/hostguard.sh /usr/bin/python3 -I tools/r4/tests/test_check.py
Last line 'R4CHKTEST SUMMARY pass=N fail=M'."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_classify as tc  # noqa: E402

TOOL = os.environ.get("R4CHK_TOOL", os.path.join(HERE, "..", "r4check.py"))
res = []


def check(name, ok, why=""):
    res.append(bool(ok))
    print(f"R4CHKTEST {'ok ' if ok else 'BAD'} {name}" + (f": {why}" if why and not ok else ""))


def run(*args):
    r = subprocess.run(tc.PY + [TOOL] + list(args), capture_output=True, text=True, timeout=600)
    return r.returncode, r.stdout + r.stderr


def inj_trace(d, site, cyc, mode, q, iq):
    """write an injector log with trace lines for cycles cyc-2 .. cyc+12; q, iq: strings of 15 characters"""
    with open(os.path.join(d, "r4inj.txt"), "w") as f:
        f.write(f"R4INJ start site={site} cyc={cyc} mode={mode} snap=16210 nf=8 form=port flops_sha256=x\n")
        for k in range(15):
            f.write(f"R4TR c={cyc - 2 + k} q={q[k]} iq={iq[k]}\n")
        fv = q[2]
        f.write(f"R4INJ done site={site} cyc={cyc} mode={mode} v={iq[2]} forced={fv} qp_mid={fv} qn_mid={fv} iq_mid={iq[2]} "
                f"qp_after={iq[3]} qn_after={iq[3]} iq_after={iq[3]} ok=1\nR4INJ snapshot cyc=16210\n")


def main():
    if not os.path.exists(TOOL):
        check("tool exists", False)
        print("R4CHKTEST SUMMARY pass=0 fail=1")
        return 1
    with tempfile.TemporaryDirectory() as base:
        fake = os.path.join(base, "fake-replay")
        with open(fake, "w") as f:
            f.write(tc.FAKE)
        os.chmod(fake, 0o755)
        # ---- frozen
        rc, out = run("frozen", tc.FROZEN, tc.FROZEN)
        check("K1 the frozen result against itself: same=yes", rc == 0 and " same=yes " in out and "DIFFERS" not in out, out)
        d = os.path.join(base, "fz")
        shutil.copytree(tc.FROZEN, d)
        rj = json.load(open(os.path.join(d, "result.json")))
        rj["wall_s"] = 99.9
        json.dump(rj, open(os.path.join(d, "result.json"), "w"))
        rc, out = run("frozen", d, tc.FROZEN)
        check("K2 only the driver's wall-clock seconds differ: same=yes", rc == 0 and " same=yes " in out, out)
        tc.flip_pin(d, 9017, 3, 3)
        rc, out = run("frozen", d, tc.FROZEN)
        check("K3 one pad bit in one cycle differs: same=NO, pads named", rc == 1 and "pads-per-cycle=DIFFERS" in out, out)
        d = os.path.join(base, "fz2")
        shutil.copytree(tc.FROZEN, d)
        rj["pops"] = [170, 341]
        json.dump(rj, open(os.path.join(d, "result.json"), "w"))
        rc, out = run("frozen", d, tc.FROZEN)
        check("K4 a popped word differs: same=NO, the key named", rc == 1 and "result.json=DIFFERS(differing keys pops)" in out, out)
        d = os.path.join(base, "fz3")
        shutil.copytree(tc.FROZEN, d)
        p = os.path.join(d, "glrec", "replay.out")
        open(p, "w").write(open(p).read().replace("R1REPLAY RESULT PASS", "R1REPLAY RESULT MISMATCH"))
        rc, out = run("frozen", d, tc.FROZEN)
        check("K5 the replay line is not the frozen one: same=NO", rc == 1 and "replay=DIFFERS" in out, out)

        # ---- runs: reference, nulls, flips
        runs = os.path.join(base, "runs")
        os.mkdir(runs)
        OFF = {"mode": "off", "row": "A"}
        ref = tc.mk(runs, "refA")
        tc.extract(ref, fake)
        tc.classify(ref, ref, OFF)

        def add(name, mode, site, cyc, q=None, iq=None, pad=None, fakemode="pass", state=None):
            dd = tc.mk(runs, name, inj=({"null": "2", "flip": "1"}[mode], str(site), str(cyc)), state=state)
            if q:
                inj_trace(dd, site, cyc, {"null": 2, "flip": 1}[mode], q, iq)
            if pad:
                tc.flip_pin(dd, *pad)
            tc.extract(dd, fake, fakemode)
            tc.classify(dd, ref, {"mode": mode, "site": str(site), "cyc": str(cyc), "row": "A"})
            return dd

        Z, ONE = "0" * 15, "1" * 15
        add("nullH", "null", 5, 9000, q=Z, iq=Z)
        add("flipH", "flip", 5, 9000, q="00" + "1" * 13, iq="000" + "1" * 12, state="00110100")   # the flip stays
        add("nullP", "null", 6, 9000, q="001100110011001", iq="001100110011001")
        add("flipP", "flip", 6, 9000, q="000100110011001", iq="001100110011001")                  # wrong in cycle 9000 only
        add("nullH2", "null", 9, 9000, q=Z, iq=Z)                 # another flip-flop with the same trace as nullH
        dd = add("nullR", "null", 5, 9000, q=Z, iq=Z)             # a null run whose host result differs in a key no layer reads
        rj = json.load(open(os.path.join(dd, "result.json")))
        rj["poplog"] = rj["poplog"][:-1]
        json.dump(rj, open(os.path.join(dd, "result.json"), "w"))
        add("pos", "flip", 7, 9017, pad=(9017, 3, 3), fakemode="cp+pad")
        add("sil", "flip", 8, tc_cs, pad=(tc_cs, 2, 7))
        rc, out = run("same", os.path.join(runs, "nullH"), ref)
        check("K6 a null run with the reference's files: same=yes", rc == 0 and " same=yes " in out, out)
        rc, out = run("same", os.path.join(runs, "flipH"), ref)
        check("K7 a run whose end state differs: same=NO (end-state); with --no-state same=yes",
              rc == 1 and "end-state=DIFFERS" in out and run("same", os.path.join(runs, "flipH"), ref, "--no-state")[0] == 0, out)

        def lst(name, lines):
            p = os.path.join(base, name)
            with open(p, "w") as f:
                f.write("# name\trow\tmode\tsite\tcycle\texpect\tnote\n")
                for l in lines:
                    f.write("\t".join(l) + "\n")
            return p

        good = lst("good.tsv", [("refA", "A", "off", "-", "-", "reference", ""), ("nullH", "A", "null", "5", "9000", "identical", ""),
                                ("nullP", "A", "null", "6", "9000", "identical", ""),
                                ("flipH", "A", "flip", "5", "9000", "hold:nullH", ""), ("flipP", "A", "flip", "6", "9000", "pipe:nullP", ""),
                                ("pos", "A", "flip", "7", "9017", "caught", ""), ("sil", "A", "flip", "8", str(tc_cs), "-", "")])
        rc, out = run("controls", "--runs", good, "--dir", runs)
        check("K8 a control list whose expectations all hold: ok=6 red=0", rc == 0 and "R4CHECK SUMMARY ok=6 red=0" in out, out)
        for i, (line, why) in enumerate((
                (("pos", "A", "flip", "7", "9017", "identical", ""), "a run with a pad difference claimed identical"),
                (("sil", "A", "flip", "8", str(tc_cs), "caught", ""), "a SILENT run claimed caught"),
                (("flipP", "A", "flip", "6", "9000", "hold:nullP", ""), "a pipeline register claimed to hold"),
                (("flipH", "A", "flip", "5", "9000", "pipe:nullH", ""), "a hold register claimed not to hold"),
                (("flipH", "A", "flip", "5", "9000", "hold:nullP", ""), "the null run of another flip-flop"),
                (("gone", "A", "flip", "5", "9000", "caught", ""), "a run without a result claimed caught"),
                (("flipH", "A", "flip", "5", "9000", "identical", ""), "a run whose end state differs claimed identical"),
                (("flipH", "A", "flip", "5", "9000", "hold:nullH2", ""), "the null run of another flip-flop with the same trace"),
                (("nullR", "A", "null", "5", "9000", "identical", ""), "a null run whose result.json differs from the reference's"))):
            bad = lst(f"bad{i}.tsv", [("refA", "A", "off", "-", "-", "reference", ""), ("nullH", "A", "null", "5", "9000", "identical", ""),
                                      ("nullP", "A", "null", "6", "9000", "identical", ""),
                                      ("nullH2", "A", "null", "9", "9000", "identical", ""), line])
            rc, out = run("controls", "--runs", bad, "--dir", runs)
            check(f"K9.{i} red: {why}", rc == 1 and "red=1" in out and f"R4CHECK RED {line[0]} " in out, out[-500:])
        rc, out = run("table", "--runs", good, "--dir", runs)
        check("K10 the table: 7 runs, MASKED 4, LATENT 1, CAUGHT-TAPE 1, SILENT 1 (flipP: nothing differs, MASKED)",
              rc == 0 and "R4TABLE runs=7 MASKED=4 LATENT=1 CAUGHT-TAPE=1 CAUGHT-PADS=0 CAUGHT-JUDGE=0 SILENT=1" in out, out[-600:])
        sel = os.path.join(base, "sel.tsv")
        with open(sel, "w") as f:
            f.write("# LABEL test\n# row_id\trole\tordinal\tcounter_i\tk\tflop_index\tinstance\tregion\tcycle\ttape_cycle\tkey\n")
            for row in ("A", "B"):
                for role, cnt in (("site", 3), ("reserve", 2)):
                    for i in range(1, cnt + 1):
                        f.write(f"{row}\t{role}\t{i}\t{i}\t{1000 + i}\t{40 + i}\t_i{i}_\tcore0\t{5000 + i}\t{4983 + i}\tKEY{row}\n")
        rl = os.path.join(base, "runlist.tsv")
        rc, out = run("runlist", "--selected", sel, "--out", rl)
        got = [l.split("\t")[:6] for l in open(rl).read().splitlines() if not l.startswith("#")] if rc == 0 else []
        want = []
        for row in ("A", "B"):
            want.append([f"{row}-ref", row, "off", "-", "-", "reference"])
            want += [[f"{row}-s0{i}", row, "flip", str(40 + i), str(5000 + i), "-"] for i in (1, 2, 3)]
            want += [[f"{row}-r{i}", row, "flip", str(40 + i), str(5000 + i), "reserve"] for i in (1, 2)]
        check("K11 runlist: per row the reference, the sites in order (expect '-'), the reserves (expect 'reserve'); "
              "site = flop_index, cycle = bench cycle", got == want, f"{got[:3]} {out}")
    print(f"R4CHKTEST SUMMARY pass={sum(res)} fail={len(res) - sum(res)}")
    return 0 if all(res) else 1


head, full, n = tc.expand(tc.pins_lines(tc.FROZEN))
tc_cs = next(c for c in range(9000, n) if all((int(full[x][0], 16) >> 6) & 1 for x in range(c - 2, c + 3)))

if __name__ == "__main__":
    sys.exit(main())
