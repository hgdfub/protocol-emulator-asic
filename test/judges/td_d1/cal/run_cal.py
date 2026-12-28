#!/usr/bin/env python3
"""W11-JUDGE-D1 calibration on synthetic runs written from PROFILE.md (d1_synth), through the whole judge including
the third-party decoders (sigrok-cli 0.7.2, libsigrokdecode 0.5.3 em4305 / t55xx; needs the judge image).
  good     every row of lists/em4305.txt and lists/t55xx.txt: verdict PASS; column sig PASS on what sigrok-cli prints
           (E18, --sig no: sig not run, said so)
  sigrok   one bit wrong and one edge wrong (a data bit, a parity bit, a stop or gap one period outside the
           decoder's window, a missing stop or gap, a bit time outside its window): column sig FAIL; and the cases
           where the decoder is blind while a spec-derived column is red (named: sig PASS, the column FAIL)
  pairs    each threshold of PROFILE 1.4, 2.3, 3.3 at the bound (every column PASS, sigrok included) and 2 ns past it
           (the column named FAIL; 1 ns is the measuring tolerance of PROFILE 1.1); project-rule bounds (set) likewise
  hostcal  every row of lists/hostcal-*.txt on the synthetic wave of its reference reader: the row's verdict (the
           same rows run on the bench in step hostcal)
Prints 'D1CAL ok|wrong NAME: ...' per case and 'D1CAL SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
usage: run_cal.py --out DIR"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
sys.path[:0] = [PKG, os.path.join(REPO, "test", "judges"), os.path.join(REPO, "test", "host")]
import d1util as du  # noqa: E402
import d1judge as dj  # noqa: E402
import d1_synth as sy  # noqa: E402
import em_spec as es  # noqa: E402
import t55_spec as ts  # noqa: E402

LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-d1", "lists")
N = {"ok": 0, "wrong": 0}
T = 8000


def say(ok, name, detail):
    N["ok" if ok else "wrong"] += 1
    print(f"D1CAL {'ok' if ok else 'wrong'} {name}: {detail}"[:600], flush=True)


def rows(name, proto):
    out = []
    for line in open(os.path.join(LISTS, name)):
        t = line.split("#", 1)[0].strip()
        if t:
            out.append(dj.SPEC[proto].parse_row(t))
    return out


def run(proto, line, fault, d):
    """(sorted FAIL columns, info, first findings) of the whole judge, sigrok-cli included, on a synthetic run"""
    row = dj.SPEC[proto].parse_row(line) if isinstance(line, str) else line
    pw, res, plan = sy.synth(proto, row, fault)
    texts = dj.sig_run(proto, pw, d, row) if row["sig"] else None
    cols, info = dj.judge(proto, pw, row, res, plan, texts)
    fails = sorted(c for c, v in cols.items() if v[0] == "FAIL")
    return fails, info, {c: cols[c][1][0][:160] for c in fails}


def expect(name, proto, line, fault, want, d, must_pass=()):
    """want: the columns that must be FAIL (a set: exactly these; a str: at least this one); must_pass: columns
    that must be PASS"""
    try:
        fails, info, first = run(proto, line, fault, d)
        if isinstance(want, str):
            ok = want in fails and not set(must_pass) & set(fails)
        else:
            ok = set(fails) == set(want)
        say(ok, name, f"fails={','.join(fails) or '-'} sig={info.get('sig')} want={want if isinstance(want, str) else ','.join(sorted(want)) or '-'}"
            + (f" {first}" if not ok else ""))
    except Exception as e:  # noqa: BLE001 - a case that cannot run is wrong
        say(False, name, f"{type(e).__name__}: {e}")


def it(*a):
    return {"item": [a]}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    d = a.out
    os.makedirs(d, exist_ok=True)
    # ---- good rows
    for proto, name in (("em4305", "em4305.txt"), ("t55xx", "t55xx.txt")):
        for r in rows(name, proto):
            expect(f"good-{r['key']}", proto, r, None, set(), d)
    # ---- hostcal rows on the synthetic wave of the reference reader
    for proto, name in (("em4305", "hostcal-em4305.txt"), ("t55xx", "hostcal-t55xx.txt")):
        for r in rows(name, proto):
            try:
                pw, res, plan = sy.synth(proto, r, sy.bad(proto, r, r["bad"]) if r["bad"] else None)
                cols, info = dj.judge(proto, pw, r, res, plan, dj.sig_run(proto, pw, d, r))
                v, ok, fails = du.verdict(cols, r["want"])
                say(ok, f"ref-{r['key']}", f"verdict={v} fails={','.join(fails) or '-'} want={r['want']} sig={info.get('sig')}")
            except Exception as e:  # noqa: BLE001
                say(False, f"ref-{r['key']}", f"{type(e).__name__}: {e}")
    # ---- EM4305: sigrok on wrong files
    W = "k em125 write:3:DEADBEEF"          # bits 9 and 1 are zeros behind a zero, bit 16 a zero behind four ones
    wb = es.wire_bits(es.parse_row(W)["cmds"][0])
    flip = lambda b, i: {"bits": {0: b[:i] + [1 - b[i]] + b[i + 1:]}}  # noqa: E731
    for name, fault, want in (
            ("em-sig-data-bit", flip(wb, 14), "sig"), ("em-sig-row-parity-bit", flip(wb, 20), "sig"),
            ("em-sig-column-parity-bit", flip(wb, 50), "sig"), ("em-sig-command-bit", flip(wb, 2), "sig"),
            ("em-sig-final-bit", flip(wb, 56), "sig"), ("em-sig-bit-missing", {"bits": {0: wb[:56]}}, "sig"),
            ("em-sig-ffs-54", {"tim": {"ffs": 54}}, "sig"),
            ("em-sig-stop-13", it(("zst", 0, 9), "off_ns", 13 * T), "sig"),
            ("em-sig-stop-24-behind-ones", it(("zst", 0, 16), "off_ns", 24 * T), "sig"),
            ("em-sig-stop-missing", it(("zst", 0, 9), "del", 0), "sig"),
            ("em-sig-zero-field-14", it(("zon", 0, 9), "on", 14), "sig"),
            ("em-sig-zero-field-25", it(("zon", 0, 9), "on", 25), "sig")):
        expect(name, "em4305", W, fault, want, d)
    expect("em-sig-queued-250-behind-login", "em4305", "k em125 login:12345678 read:5:q", {"pause": {0: 250}}, "sig", d)
    # the decoder's blind spots (PROFILE 2.5): a spec-derived column is red, sig is green
    expect("em-blind-stop-24-behind-a-zero", "em4305", W, it(("zst", 0, 9), "off_ns", 24 * T), "tim", d, ("sig",))
    expect("em-blind-pause-329-behind-login", "em4305", "k em125 login:12345678 read:5:q",
           it(("pause", 0), "on", 329), "tim", d, ("sig",))
    expect("em-last-1-cut-by-the-end-of-the-run", "em4305", "k em125 read:1", {"last_burst": 20}, "seq", d)
    expect("em-blind-power-up-412", "em4305", W, {"pu": 412}, "tim", d, ("sig",))
    # ---- EM4305: pairs
    S23 = "k em125s23 write:3:DEADBEEF --tim 55,18,23"
    Q = "k em125 login:12345678 read:5:q"
    for name, line, good, bad, col in (
            ("em-E1-power-up-413", W, {"pu": 413}, {"pu": 413, "item": [(("pu",), "extra", -2)]}, "tim"),
            ("em-E2-ffs-55", W, it(("ffs", 0), "off_ns", 55 * T - 1), it(("ffs", 0), "off_ns", 55 * T - 2), "tim"),
            ("em-E4-stop-14", W, it(("zst", 0, 16), "off_ns", 14 * T - 1), it(("zst", 0, 16), "off_ns", 14 * T - 2), "tim"),
            ("em-E4-stop-23", S23, it(("zst", 0, 16), "off_ns", 23 * T + 1), it(("zst", 0, 16), "off_ns", 23 * T + 2), "tim"),
            ("em-E3-r-16", "k em125 write:3:DEADBEEF --tim 55,16,14", it(("zon", 0, 0), "extra", -1),
             it(("zon", 0, 0), "extra", -2), "tim"),
            ("em-E6-pause-330-login", Q, None, it(("pause", 0), "extra", -2), "tim"),
            ("em-E6-pause-1770-read-ending-in-1", "k em125 read:1 read:2:q", None, it(("pause", 0), "extra", -2), "tim"),
            ("em-E6-pause-1609-write", "k em125 write:4:0002008F read:4:q", None, it(("pause", 0), "extra", -2), "tim"),
            ("em-E6-pause-1961-protect", "k em125 protect:00000001 read:15:q", None, it(("pause", 0), "extra", -2), "tim"),
            ("em-set-ffs-55.5", W, it(("ffs", 0), "off_ns", 55 * T + T // 2 + 1),
             it(("ffs", 0), "off_ns", 55 * T + T // 2 + 2), "set"),
            ("em-set-stop-14.5", W, it(("zst", 0, 16), "off_ns", 14 * T + T // 2 + 1),
             it(("zst", 0, 16), "off_ns", 14 * T + T // 2 + 2), "set"),
            ("em-set-stop-22.5", S23, it(("zst", 0, 16), "off_ns", 22 * T + T // 2 - 1),
             it(("zst", 0, 16), "off_ns", 22 * T + T // 2 - 2), "set")):
        expect(name + "-at", "em4305", line, good, set(), d)
        expect(name + "-past", "em4305", line, bad, col, d)
    expect("em-set-zero-field-17", "em4305", W, it(("zon", 0, 7), "on", 17), {"set"}, d)
    expect("em-set-zero-field-19", "em4305", W, it(("zon", 0, 7), "on", 19), {"set"}, d)
    expect("em-set-one-33", "em4305", W, it(("one", 0, 2), "on", 33), {"set"}, d)
    expect("em-E3-r-31-inside-MOD_ON", "em4305", "k em125 write:15:FFFFFFFF --tim 55,31,14", None, "sig", d,
           ("tim", "set", "seq"))               # the decoder's own window for a 0 without a 1 before it is 15..24
    expect("em-E3-r-32-too-late", "em4305", "k em125 write:3:DEADBEEF --tim 55,32,14", None, "tim", d)
    # ---- T55xx: sigrok on wrong files
    TW = "k t55 write:0:0:DEADBEEF:3"       # bit 0 is a 1, bit 2 a 0
    tb = ts.wire_bits(ts.parse_row(TW)["cmds"][0])
    for name, fault in (
            ("t55-sig-data-bit", flip(tb, 17)), ("t55-sig-opcode-bit", flip(tb, 1)), ("t55-sig-address-bit", flip(tb, 37)),
            ("t55-sig-bit-missing", {"bits": {0: tb[:37]}}), ("t55-sig-start-gap-7", {"tim": {"sgap": 7}}),
            ("t55-sig-write-gap-7", it(("wgap", 0, 9), "off_ns", 7 * T)),
            ("t55-sig-zero-15", it(("bit", 0, 2), "on", 15)), ("t55-sig-zero-33", it(("bit", 0, 2), "on", 33)),
            ("t55-sig-one-47", it(("bit", 0, 0), "on", 47)), ("t55-sig-one-65", it(("bit", 0, 0), "on", 65)),
            ("t55-sig-no-gap-behind-last-bit", it(("wgap", 0, 37), "del", 0))):
        expect(name, "t55xx", TW, fault, "sig", d)
    expect("t55-blind-write-gap-21", "t55xx", TW, it(("wgap", 0, 9), "off_ns", 21 * T), "tim", d, ("sig",))
    expect("t55-blind-start-gap-51", "t55xx", TW, {"tim": {"sgap": 51}}, "tim", d, ("sig",))
    expect("t55-blind-pause-749-behind-write", "t55xx", "k t55 write:0:0:A5A5A5A5:1 read:0:1:q",
           it(("pause", 0), "on", 749), "tim", d, ("sig",))
    expect("t55-pause-64-behind-page-read", "t55xx", "k t55 page:0 page:1:q", {"pause": {0: 64}}, "seq", d)
    expect("t55-pause-66-behind-page-read", "t55xx", "k t55 page:0 page:1:q", {"pause": {0: 66}}, set(), d)
    # ---- T55xx: pairs
    MIN = "k t55min write:0:1:0F1E2D3C:6 --tim 8,8,16,48"        # bit 0 a 1, bit 1 a 0
    MAX = "k t55max write:1:0:F0E1D2C3:1 --tim 50,20,32,64"      # bit 0 a 1, bit 2 a 0
    for name, line, good, bad, col in (
            ("t55-T1-power-up-375", TW, {"pu": 375}, {"pu": 375, "item": [(("pu",), "extra", -2)]}, "tim"),
            ("t55-T2-start-gap-8", MIN, it(("sgap", 0), "off_ns", 8 * T - 1), it(("sgap", 0), "off_ns", 8 * T - 2), "tim"),
            ("t55-T2-start-gap-50", MAX, it(("sgap", 0), "off_ns", 50 * T + 1), it(("sgap", 0), "off_ns", 50 * T + 2), "tim"),
            ("t55-T4-write-gap-8", MIN, it(("wgap", 0, 5), "off_ns", 8 * T - 1), it(("wgap", 0, 5), "off_ns", 8 * T - 2), "tim"),
            ("t55-T4-write-gap-20", MAX, it(("wgap", 0, 5), "off_ns", 20 * T + 1), it(("wgap", 0, 5), "off_ns", 20 * T + 2), "tim"),
            ("t55-T4-last-write-gap-20", MAX, it(("wgap", 0, 37), "off_ns", 20 * T + 1),
             it(("wgap", 0, 37), "off_ns", 20 * T + 2), "tim"),
            ("t55-T3-d0-16", MIN, it(("bit", 0, 1), "extra", -1), it(("bit", 0, 1), "extra", -2), "tim"),
            ("t55-T3-d0-32", MAX, it(("bit", 0, 2), "extra", 1), it(("bit", 0, 2), "extra", 2), "tim"),
            ("t55-T3-d1-48", MIN, it(("bit", 0, 0), "extra", -1), it(("bit", 0, 0), "extra", -2), "tim"),
            ("t55-T3-d1-64", MAX, it(("bit", 0, 0), "extra", 1), it(("bit", 0, 0), "extra", 2), "seq"),
            ("t55-T5-pause-750-write", "k t55 write:0:0:A5A5A5A5:1 read:0:1:q", None, it(("pause", 0), "extra", -2), "tim"),
            ("t55-T5-pause-375-reset", "k t55 reset read:0:1:q", None, it(("pause", 0), "extra", -2), "tim"),
            ("t55-T5-pause-65-page", "k t55 page:0 page:1:q", None, it(("pause", 0), "extra", -2), "tim"),
            ("t55-set-start-gap-15.5", TW, it(("sgap", 0), "off_ns", 15 * T + T // 2 + 1),
             it(("sgap", 0), "off_ns", 15 * T + T // 2 + 2), "set"),
            ("t55-set-write-gap-9.5", TW, it(("wgap", 0, 3), "off_ns", 9 * T + T // 2 - 1),
             it(("wgap", 0, 3), "off_ns", 9 * T + T // 2 - 2), "set")):
        expect(name + "-at", "t55xx", line, good, set(), d)
        expect(name + "-past", "t55xx", line, bad, col, d)
    for name, tim in (("d0-25", {"d0": 25}), ("d1-55", {"d1": 55}), ("write-gap-12", {"wgap": 12}),
                      ("start-gap-17", {"sgap": 17})):
        expect(f"t55-set-{name}", "t55xx", TW, {"tim": tim}, {"set"}, d)
    # ---- both: carrier, pads, RX, hygiene, harness
    for proto, line in (("em4305", W), ("t55xx", TW)):
        for name, good, bad, col in (
                ("C1-high-25", {"half": (300, 25)}, {"half": (300, 27)}, "car"),
                ("C1-high-short-25", {"half": (300, -25)}, {"half": (300, -27)}, "car"),
                ("C1-low-25", {"lowhalf": (300, 25)}, {"lowhalf": (300, 27)}, "car")):
            expect(f"{proto}-{name}-at", proto, line, good, set(), d)
            expect(f"{proto}-{name}-past", proto, line, bad, {"car"}, d)
        for name, fault, col in (("C2-151-kHz", {"T": 6620}, "car"), ("C3-field-on-late", {"late_on": True}, "car"),
                                 ("C3-high-at-edge-0", {"high0": True}, "car"), ("drv-uo_out_5", {"pad": "uo_out_5"}, "drv"),
                                 ("drv-uio_oe_3", {"pad": "uio_oe_3"}, "drv"), ("rx-word", {"pops": [0x1234]}, "rx"),
                                 ("hyg-ILL", {"flags": 0x10}, "hyg"), ("hyg-OVERRUN", {"flags": 0x08}, "hyg"),
                                 ("rc-monitor-record", {"mon": "shift"}, "rc"), ("rc-incomplete", {"incomplete": True}, "rc"),
                                 ("seq-stop-in-the-tail", {"tail_stop": 14 * T}, "seq"),
                                 ("seq-field-off-at-the-end", {"off_end": True}, "seq"),
                                 ("seq-words-not-taken", {"short": [[0, 2]]}, "seq")):
            expect(f"{proto}-{name}", proto, line, fault, col, d)
    # the limit carriers through sigrok (coilfreq 100000 and 149253)
    expect("em-f100-stop-23", "em4305", "k em100 write:3:DEADBEEF --tim 55,18,23 --per 400", None, set(), d)
    expect("em-f149-stop-23", "em4305", "k em149 write:3:DEADBEEF --tim 55,18,23 --per 268", None, set(), d)
    expect("t55-f100-max", "t55xx", "k t55f100 write:1:0:F0E1D2C3:1 --tim 50,20,32,64 --per 400", None, set(), d)
    expect("t55-f149-min", "t55xx", "k t55f149 write:0:1:0F1E2D3C:6 --tim 8,8,16,48 --per 268", None, set(), d)
    expect("t55-f149-pause-65", "t55xx", "k t55f149 page:0 page:1:q --per 268", None, set(), d)
    print(f"D1CAL SUMMARY ok={N['ok']} wrong={N['wrong']}")
    return 0 if N["wrong"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
