#!/usr/bin/env python3
"""W11 tier-C judge c1 (role 辛): calibration in the judge image (sigrok-cli 0.7.2, libsigrokdecode 0.5.3). Synthetic
runs (synth.py, values from PROFILE.md §L4-§L6 and §W3-§W7) are written as the judge's bus VCD, decoded by the real
third-party decoders and judged with that output (lin_judge / ow_judge.judge), as a bench run would be.

Cases:
- good: every row of lists/lin.txt and lists/onewire.txt, synthesised as the spec says: every column PASS, and the
  decoded content (tokens / network texts) = the expected one;
- wrong: one bit or one edge wrong (a flipped data bit, a read-0 released before 15 us, a cut stop bit, ...): the
  decoded content differs and the named columns are red;
- thresholds: each spec-derived bound green at the bound and red one 25-ns cycle past it (PROFILE §L4, §W5), with the
  third-party decoder's colour recorded beside it (and asserted where the decoder has the same bound);
- fix 1 (PROFILE §W5): a reset that cuts a read where a 0 is due: the read-0 answer to its fall green (and no pull
  green), its start, hold and release bounds, and every other pull under a reset low red.
One 'C1CAL ok|wrong NAME: ...' line per case and 'C1CAL SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
  cal.py --out DIR   (DIR/NAME.tsv: the decoder rows of each case)"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import lin_judge as lj  # noqa: E402
import lin_spec as ls  # noqa: E402
import ow_judge as oj  # noqa: E402
import ow_spec as osp  # noqa: E402
import synth as sy  # noqa: E402
import c1_common as cm  # noqa: E402

REPO = cm.REPO
LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-c1", "lists")
L1 = "C-L1 P --pub 30:2 f:30=4A,55"
W1 = "C-W1 P rst w:33 r:64"
TB = 1e9 / 19200


def rows(name):
    out = []
    for line in open(os.path.join(LISTS, name)):
        t = line.split("#", 1)[0].strip()
        if t:
            out.append(t)
    return out


def run_case(proto, line, knobs, out, name):
    if proto == "lin":
        r = ls.parse_row(line)
        s = sy.lin_synth(r, knobs)
        vp = os.path.join(out, name + ".vcd")
        lj.bus_vcd(s["pw"], vp)
        srows = lj.sigrok_parse(lj.sigrok_texts(vp, r["baud"]))
        cols, info = lj.judge(s["pw"], r, s["result"], s["plan"], srows)
        got = [t for t, *_ in lj.tokens(srows)]
        want = [t for alts in ls.expect(r)["tokens"] for t in alts[0]]
    else:
        r = osp.parse_row(line)
        s = sy.ow_synth(r, knobs)
        vp = os.path.join(out, name + ".vcd")
        oj.bus_vcd(s["pw"], vp)
        srows = oj.sigrok_parse(oj.sigrok_texts(vp))
        cols, info = oj.judge(s["pw"], r, s["result"], s["plan"], srows)
        got = [x[4] for x in srows]
        want = osp.expect(r)["texts"]
    with open(os.path.join(out, name + ".tsv"), "w") as f:
        f.write(cm.tsv(srows))
    os.remove(vp)
    return {c: v[0] for c, v in cols.items()}, cols, got, want


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    nok = nwrong = 0

    def report(ok, name, msg):
        nonlocal nok, nwrong
        nok += ok
        nwrong += not ok
        print(f"C1CAL {'ok' if ok else 'wrong'} {name}: {msg}"[:900], flush=True)

    def case(proto, line, knobs, name, red=(), green=(), content=None):
        """red / green: columns that must be FAIL / PASS; content 'same' or 'differs' (decoded vs expected)"""
        t0 = time.time()
        try:
            col, cols, got, want = run_case(proto, line, knobs, a.out, name)
        except Exception as e:  # noqa: BLE001 - a case that cannot run is wrong
            report(False, name, f"{type(e).__name__}: {e}")
            return
        bad = [c for c in red if col.get(c) != "FAIL"] + [c for c in green if col.get(c) != "PASS"]
        if content == "same" and got != want:
            bad.append("decoded content differs from the expected")
        if content == "differs" and got == want:
            bad.append("decoded content does not differ")
        fails = sorted(c for c, v in col.items() if v == "FAIL")
        first = "; ".join(f"{c}: {cols[c][1][0]}" for c in fails if cols[c][1])[:300]
        report(not bad, name, f"{'; '.join(bad) or 'as wanted'} | fails={','.join(fails) or '-'} "
               f"| decoded {len(got)} items | {round(time.time() - t0, 1)} s | {first}")

    # ---- good rows: everything green, the decoder shows the expected content
    for line in rows("lin.txt"):
        case("lin", line, {}, f"good-{line.split()[0]}", green=lj.COLS, content="same")
    for line in rows("onewire.txt"):
        case("ow", line, {}, f"good-{line.split()[0]}", green=oj.COLS, content="same")

    # ---- one bit / one edge wrong: the third-party content differs
    case("lin", L1, {"flip": {(0, 0, 3)}}, "lin-bit-data", red=("sig", "bits", "csum"), green=("rc",),
         content="differs")
    case("lin", L1, {"flip": {(0, 2, 7)}}, "lin-bit-csum", red=("sig", "bits", "csum"), green=("rc",),
         content="differs")
    case("lin", L1, {"gap": {(0, 1): -0.55 * TB}}, "lin-edge-stop", red=("bits", "sig"), green=("rc",),
         content="differs")
    case("lin", L1, {"silent": True}, "lin-silent", red=("sig", "bits"), green=("rc",), content="differs")
    case("lin", "C-L08 P --pub 31:8 col:31=01,23,45,67,89,AB,CD,EF@1.1", {}, "lin-col-bit", green=lj.COLS)
    case("lin", "C-L08 P --pub 31:8 col:31=01,23,45,67,89,AB,CD,EF@1.1", {"abort": "byte"}, "lin-col-byte",
         green=lj.COLS)
    case("lin", "C-L08 P --pub 31:8 col:31=01,23,45,67,89,AB,CD,EF@1.1", {"abort": "none"}, "lin-col-none",
         red=("bits",), green=("rc",))
    case("ow", W1, {"flip_bit": {3}}, "ow-bit-rom", red=("sig", "bits", "crc"), green=("rc",), content="differs")
    case("ow", W1, {"r0_end": 14000}, "ow-edge-read0", red=("sig", "tim"), green=("rc",), content="differs")
    case("ow", W1, {"no_presence": {0}}, "ow-no-presence", red=("sig", "bits"), green=("rc",), content="differs")
    case("ow", W1, {"silent": True}, "ow-silent", red=("sig", "bits"), green=("rc",), content="differs")

    # ---- thresholds: green at the bound, red one cycle past it; the decoder's colour where it has the same bound
    T6 = 6 * TB
    for nm, k_in, k_out, col, sig_in, sig_out in [
        ("lin-space", {"space": {0: 0}}, {"space": {0: -25}}, "tim", None, None),
        ("lin-kauto", {"space": {0: T6}}, {"space": {0: T6 + 25}}, "kauto", "PASS", None),
        ("lin-tresp", {"space": {0: 0}, "gap": {(0, 1): T6, (0, 2): T6}},
         {"space": {0: 0}, "gap": {(0, 1): T6, (0, 2): T6 + 25}}, "tim", None, None),
        ("lin-rate-fast", {"scale": 0.9851}, {"scale": 0.9835}, "tim", "PASS", None),
        ("lin-rate-slow", {"scale": 1.0149}, {"scale": 1.0165}, "tim", "PASS", None),
        ("lin-stop", {"gap": {(0, 1): -0.15 * TB}}, {"gap": {(0, 1): -0.15 * TB - 75}}, "tim", "PASS", None),
    ]:
        case("lin", L1, k_in, nm + "-in", green=(col, "rc") + (("sig",) if sig_in == "PASS" else ()))
        case("lin", L1, k_out, nm + "-out", red=(col,), green=("rc",))
    for nm, k_in, k_out, col, sig_in, sig_out in [
        ("ow-pdhigh-min", {"pd_high": 15000}, {"pd_high": 14975}, "tim", "PASS", "FAIL"),
        ("ow-pdhigh-max", {"pd_high": 59975}, {"pd_high": 60025}, "tim", "PASS", "FAIL"),
        ("ow-pdlow-min", {"pd_low": 60000}, {"pd_low": 59975}, "tim", "PASS", "FAIL"),
        ("ow-pdlow-max", {"pd_low": 240000}, {"pd_low": 240025}, "tim", "PASS", "FAIL"),
        ("ow-r0-start", {"r0_start": 5975}, {"r0_start": 6000}, "tim", "PASS", None),
        ("ow-r0-hold", {"r0_end": 15000}, {"r0_end": 14975}, "tim", "PASS", "FAIL"),
        ("ow-r0-release", {"r0_end": 60000}, {"r0_end": 60025}, "tim", "PASS", None),
    ]:
        case("ow", W1, k_in, nm + "-in", green=(col, "rc") + (("sig",) if sig_in == "PASS" else ()))
        case("ow", W1, k_out, nm + "-out", red=(col,) + (("sig",) if sig_out == "FAIL" else ()), green=("rc",))
    # ---- fix 1 (PROFILE §W5 "Reset low", "Read cut by a reset"): the blind tester's row shape; its second reset
    # (slot 35) cuts the scratchpad read where bit 18, a 0, is due. The chip's pull under the master's low does not
    # show on the bus, so the third-party decoder sees the same bus in every case that keeps the presence pulse.
    WB = "C-WB P rst w:CC,BE r:18 rst w:33 r:8"
    W06 = "C-W06 P rst w:CC,BE r:16 rst w:33 r:8"         # the bit due at its second reset (slot 33) is a 1
    ans = [(100, 30000)]
    case("ow", WB, {}, "ow-cut0-answer", green=oj.COLS, content="same")
    case("ow", WB, {"no_cut_pull": True}, "ow-cut0-no-pull", green=oj.COLS, content="same")
    for nm, k_in, k_out, col in [
        ("ow-cut0-start", [(5975, 30000)], [(6000, 36000)], "bits"),
        ("ow-cut0-hold", [(100, 15000)], [(100, 14975)], "tim"),
        ("ow-cut0-release", [(100, 60000)], [(100, 60025)], "tim"),
    ]:
        case("ow", WB, {"rst_pulls": {35: k_in}}, nm + "-in", green=oj.COLS, content="same")
        case("ow", WB, {"rst_pulls": {35: k_out}}, nm + "-out", red=(col,), green=("rc",))
    case("ow", WB, {"rst_pulls": {35: ans + [(40000, 70000)]}}, "ow-cut0-two-pulls", red=("bits",), green=("rc",))
    case("ow", WB, {"rst_pulls": {0: ans}}, "ow-rst-pull-first-reset", red=("bits",), green=("rc",))
    case("ow", W06, {"rst_pulls": {33: ans}}, "ow-rst-pull-bit-1-due", red=("bits",), green=("rc",))
    case("ow", "C-WR P rst w:33 r:64 rst w:33 r:8", {"rst_pulls": {73: ans}}, "ow-rst-pull-after-rom",
         red=("bits",), green=("rc",))
    case("ow", WB, {"rst_pulls": {35: [(430000, 550000)]}, "no_presence": {35}}, "ow-presence-inside-reset",
         red=("bits",), green=("rc",))
    print(f"C1CAL SUMMARY ok={nok} wrong={nwrong}", flush=True)
    return 0 if nwrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
