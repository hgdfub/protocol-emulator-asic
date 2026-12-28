#!/usr/bin/env python3
"""W11-JUDGE-C3 calibration on synthetic runs written from PROFILE.md (can_synth, ws_synth), through the whole judge
including the third-party decoders (sigrok-cli 0.7.2, libsigrokdecode 0.5.3 can / rgb_led_ws281x; needs the judge
image).
  good     every row of lists/can.txt and lists/ws2812.txt: verdict PASS, sigrok content = expected (column sig PASS)
  sigrok   one bit wrong and one edge wrong (CAN: a data bit, a CRC bit, a stuff bit, the error flag, one rising
           edge one bit late; WS2812: a forwarded bit, a missing pulse, one falling edge moved): column sig FAIL
  pairs    each threshold of PROFILE 2.5 / 3.4 at the bound (every column PASS, or the named column where a second
           rule is also at its edge) and 2 ns past it (the column named FAIL; 1 ns is the measuring tolerance of
           PROFILE 1)
Prints 'C3CAL ok|wrong NAME: ...' per case and 'C3CAL SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
usage: run_cal.py --out DIR"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(PKG, "..", "..", ".."))
sys.path[:0] = [PKG, os.path.join(REPO, "test", "judges"), os.path.join(REPO, "test", "host")]
import can_bus as cb  # noqa: E402
import can_judge as cj  # noqa: E402
import can_spec as cs  # noqa: E402
import can_synth as csy  # noqa: E402
import ws_bus as wb  # noqa: E402
import ws_judge as wj  # noqa: E402
import ws_spec as ws  # noqa: E402
import ws_synth as wsy  # noqa: E402

LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-c3", "lists")
N = {"ok": 0, "wrong": 0}


def say(ok, name, detail):
    N["ok" if ok else "wrong"] += 1
    print(f"C3CAL {'ok' if ok else 'wrong'} {name}: {detail}"[:600], flush=True)


def rows(name, spec):
    out = {}
    for line in open(os.path.join(LISTS, name)):
        t = line.split("#", 1)[0].strip()
        if t:
            r = spec.parse_row(t)
            out[r["key"]] = r
    return out


def run_can(row, fault, d):
    pw, res, plan = csy.synth(row, fault)
    texts = cj.sig_run(cb.view(pw), d, row)
    cols, _ = cj.judge(pw, row, res, plan, texts)
    return cols


def run_ws(row, fault, d):
    pw, res, plan = wsy.synth(row, fault)
    din, dout = wj.sig_run(wb.view(pw), d)
    cols, _ = wj.judge(pw, row, res, plan, din, dout)
    return cols


def case(run, name, row, fault, want, d):
    """want: 'pass' (every column PASS) | 'pass:COL' (that column PASS) | 'red:COL' (that column FAIL, rc PASS)"""
    try:
        cols = run(row, fault, d)
    except Exception as e:  # noqa: BLE001 - a case that cannot run is wrong
        say(False, name, f"{type(e).__name__}: {e}")
        return
    fl = sorted(c for c, v in cols.items() if v[0] == "FAIL")
    if want == "pass":
        ok = not fl
    elif want.startswith("pass:"):
        ok = cols[want[5:]][0] == "PASS" and cols["rc"][0] == "PASS"
    else:
        ok = cols[want[4:]][0] == "FAIL" and cols["rc"][0] == "PASS"
    first = next((cols[c][1][0] for c in fl), "")
    say(ok, name, f"want {want} fails={','.join(fl) or '-'}" + (f" first={first[:160]}" if first else ""))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    d = a.out
    os.makedirs(d, exist_ok=True)

    # ------------------------------------------------------------ CAN
    def c(name, row, fault, want):
        case(run_can, f"can {name}", row, fault, want, d)
    for k, r in rows("can.txt", cs).items():
        c(f"good {k}", r, None, "pass")
    ra = cs.parse_row("K can500 f:123:DEADBEEF f:456:01:q")
    rn = cs.parse_row("K can500 f:123:DEADBEEF:nak f:456:01:q")
    rt = cs.parse_row("K can500 f:123:DEADBEEF f:456:01:nak")
    w = cs.frame(0x123, [0xDE, 0xAD, 0xBE, 0xEF])
    wire, st = w["wire"], w["is_stuff"]
    kd = next(i for i in range(25, len(wire)) if not st[i] and not st[i - 1])
    fall = next(i for i in range(8, len(wire)) if wire[i - 1] == 1 and wire[i] == 0)
    rise = next(i for i in range(8, len(wire)) if wire[i - 1] == 0 and wire[i] == 1)
    c("sigrok data bit", ra, {"flip": (0, kd)}, "red:sig")
    c("sigrok crc bit", ra, {"crc_xor": (0, 1)}, "red:sig")
    c("sigrok stuff bit missing", ra, {"drop_stuff": (0, 0)}, "red:sig")
    c("sigrok stuff bit extra", ra, {"add_stuff": (0, 20)}, "red:sig")
    c("sigrok no error flag", rn, {"no_flag": 0}, "red:sig")
    c("sigrok flag after ack", ra, {"flag_after_ack": 0}, "red:sig")
    r1b = next(i for i in range(8, len(wire) - 1) if wire[i - 1] == 0 and wire[i] == 1 and wire[i + 1] == 1)
    c("sigrok one rising edge one bit late", ra, {"flip": (0, r1b)}, "red:sig")
    c("content data bit", ra, {"flip": (0, kd)}, "red:seq")
    c("content crc bit", ra, {"crc_xor": (0, 1)}, "red:seq")
    c("content stuff bit missing", ra, {"drop_stuff": (0, 0)}, "red:seq")
    r4 = cs.parse_row("K can500 f:64C:350D439E f:456:01:q")
    c("content tail stuff bit missing", r4, {"drop_stuff": (0, sum(cs.frame(0x64C, [0x35, 0x0D, 0x43, 0x9E])["is_stuff"]) - 1)},
      "red:seq")
    c("content frame missing", ra, {"drop_frame": 1}, "red:seq")
    c("content extra frame", ra, {"extra_frame": True}, "red:seq")
    for kk, nm in ((fall, "fall"), (rise, "rise")):
        for ns, want in ((125, "pass"), (-125, "pass"), (127, "red:tim"), (-127, "red:tim")):
            c(f"T4 {nm} {ns:+d} ns", ra, {"edge": (0, kk, ns)}, want)
    for ns, want in ((2010, "pass"), (1990, "pass"), (2011, "red:tim"), (1989, "red:tim")):
        c(f"T4 bit time {ns} ns", rt, {"bit_ns": ns}, want)
    r1 = cs.parse_row("K can1000 f:123:DEADBEEF f:456:01:nak --rate 1000")
    for ns, want in ((1005, "pass"), (995, "pass"), (1006, "red:tim"), (994, "red:tim")):
        c(f"T4 1 Mbit/s bit time {ns} ns", r1, {"bit_ns": ns}, want)
    r2 = cs.parse_row("K can125 f:123:DEADBEEF --rate 125")
    c("T4 125 kbit/s fall +500 ns", r2, {"edge": (0, fall, 500)}, "pass")
    c("T4 125 kbit/s fall +502 ns", r2, {"edge": (0, fall, 502)}, "red:tim")
    for ns, want in ((125, "pass"), (-125, "pass"), (127, "red:tim"), (-127, "red:tim")):
        c(f"T7 flag start {ns:+d} ns", rn, {"flag_start": ns}, want)
        c(f"T7 flag length 6 bits {ns:+d} ns", rn, {"flag_len": ns}, want)
    c("T7 flag one bit late", rn, {"flag_start": 2000}, "red:tim")
    c("T7 flag of 5 bits", rn, {"flag_len": -2000}, "red:tim")
    c("T7 no flag", rn, {"no_flag": 0}, "red:seq")
    c("T6 flag after ack", ra, {"flag_after_ack": 0}, "red:seq")
    c("T6 SOF 11 bits - 1 tq", ra, {"gap": (1, -125)}, "pass")
    c("T6 SOF 2 ns earlier", ra, {"gap": (1, -127)}, "red:tim")
    c("T8 SOF 11 bits - 1 tq", rn, {"gap": (1, -125)}, "pass")
    c("T8 SOF 2 ns earlier", rn, {"gap": (1, -127)}, "red:tim")
    re_ = cs.parse_row("K can500 f:123:DEADBEEF:nak:eflag f:456:01:q")
    c("T8 from own flag end, not the bus", re_, {"gap": (1, -2000)}, "red:tim")
    c("T5 pull in the ACK slot", ra, {"ack_pull": 0}, "red:drv")
    rl = cs.parse_row("K can500 f:123:DEADBEEF:late f:456:01:q")
    rg = cs.parse_row("K can500 f:123:DEADBEEF:glitch f:456:01:q")
    for sp_ in (5 / 9, 24 / 25):
        c(f"T5 late ACK, sample at {sp_:.3f}", rl, {"sample": sp_}, "pass")
        c(f"T5 glitch, sample at {sp_:.3f}", rg, {"sample": sp_}, "pass")
    c("T5 late ACK missed (sample at 25 %)", rl, {"sample": 0.25}, "red:seq")
    c("T5 glitch taken (sample at 30 %)", rg, {"sample": 0.30}, "red:seq")
    c("own host CRC", ra, {"tx_format": {"head": [[{"f": "id", "w": 11}], [{"f": "crc", "w": 15}]], "data": None, "tail": []}},
      "red:own")
    c("rx record wrong", ra, {"rx_words": [0x0100, 0x0200]}, "red:rx")
    c("drv drives 1", ra, {"drive1": True}, "red:drv")
    c("drv other pad", ra, {"quiet": "uo_out_3"}, "red:drv")
    c("hyg ILL", ra, {"result": {"finish": {"flags": 0x10, "chip_stat": 0, "hif_err": 0}}}, "red:hyg")

    # ------------------------------------------------------------ WS2812
    def x(name, row, fault, want):
        case(run_ws, f"ws {name}", row, fault, want, d)
    for k, r in rows("ws2812.txt", ws).items():
        x(f"good {k}", r, None, "pass")
    r = ws.parse_row("K ws x:112233.A5C3F0.0F3C5A x:445566.5A0FC3")
    x("sigrok forwarded bit", r, {"flip": (0, 31)}, "red:sig")
    x("sigrok missing pulse", r, {"drop": (0, 25)}, "red:sig")
    x("sigrok one falling edge late", r, {"high_at": {(0, 31): 700}}, "red:sig")
    x("sigrok pulse in an own bit", r, {"early": (0, 24)}, "red:sig")
    x("content forwarded bit", r, {"flip": (0, 31)}, "red:seq")
    x("content missing pulse", r, {"drop": (0, 25)}, "red:seq")
    x("content pulse in an own bit", r, {"early": (0, 24)}, "red:seq")
    x("content no reset", r, {"no_reset": True}, "red:seq")
    x("content stray pulse", r, {"stray": 100000}, "red:seq")
    x("P4 delay 300 ns", r, {"delay": 300}, "pass")
    x("P4 delay 302 ns", r, {"delay": 302}, "red:tim")
    x("P4 delay 0 ns", r, {"delay": 0}, "red:tim")
    for v, lo, hi in ((0, 250, 550), (1, 650, 950)):
        x(f"P5 high{v} {lo} ns", r, {f"high{v}": lo}, "pass:tim")
        x(f"P5 high{v} {hi} ns", r, {f"high{v}": hi}, "pass:tim")
        x(f"P5 high{v} {lo - 2} ns", r, {f"high{v}": lo - 2}, "red:tim")
        x(f"P5 high{v} {hi + 2} ns", r, {f"high{v}": hi + 2}, "red:tim")
    for v, lo, hi in ((0, 325, 475), (1, 725, 875)):
        x(f"P6 high{v} {lo} ns", r, {f"high{v}": lo}, "pass")
        x(f"P6 high{v} {hi} ns", r, {f"high{v}": hi}, "pass")
        x(f"P6 high{v} {lo - 2} ns", r, {f"high{v}": lo - 2}, "red:shape")
        x(f"P6 high{v} {hi + 2} ns", r, {f"high{v}": hi + 2}, "red:shape")
    x("P7 low after 0 = 700", r, {"delay_at": {(0, 26): 200, (0, 27): 50}}, "pass")
    x("P7 low after 0 = 698", r, {"delay_at": {(0, 26): 200, (0, 27): 48}}, "red:tim")
    x("P7 low after 0 = 1000", r, {"delay_at": {(0, 26): 100, (0, 27): 250}}, "pass")
    x("P7 low after 0 = 1002", r, {"delay_at": {(0, 26): 100, (0, 27): 252}}, "red:tim")
    x("P7 low after 1 = 300", r, {"delay_at": {(0, 25): 200, (0, 26): 50}}, "pass")
    x("P7 low after 1 = 298", r, {"delay_at": {(0, 25): 200, (0, 26): 48}}, "red:tim")
    x("P7 low after 1 = 600", r, {"delay_at": {(0, 25): 100, (0, 26): 250}}, "pass")
    x("P7 low after 1 = 602", r, {"delay_at": {(0, 25): 100, (0, 26): 252}}, "red:tim")
    rs = ws.parse_row("K ws x:112233.445566.778899 --t 250,1000,650,600")
    x("P6 repeater at the shortest highs", rs, {"copy": True}, "red:shape")
    x("rx colour wrong", r, {"rx_words": [0x1122, 0x3300, 0x4455, 0x6700]}, "red:rx")
    x("rx record for a 10-bit frame", ws.parse_row("K ws x:112233/10 x:445566.778899"),
      {"rx_words": [0x1122, 0, 0x4455, 0x6600]}, "red:rx")
    x("drv other pad", r, {"quiet": "uo_out_2"}, "red:drv")
    x("hyg OP_REJ", r, {"result": {"finish": {"flags": 0, "chip_stat": 1, "hif_err": 0}}}, "red:hyg")
    print(f"C3CAL SUMMARY ok={N['ok']} wrong={N['wrong']}")
    return 0 if N["wrong"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
