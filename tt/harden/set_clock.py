#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Switch the product clock period between 20.0 ns (50 MHz) and 25.0 ns (40 MHz) in one command (W6-F1 item N11,
2026-12-01; W6 plan W定5: the A3 round starts at 50 MHz, one 40 MHz round if the slow corner fails setup; any other
frequency is an owner decision, v1:370, so this tool refuses it).

It changes the three places test/tt/check_product_config.py cross-checks, one line each, and nothing else:
  TT/harden/config.json   the single line  "CLOCK_PERIOD": <n>,        -> 20 or 25
  TT/harden/protoemu.sdc  the single line  set clk_period <n>           -> 20.0 or 25.0
  TT/info.yaml            the single line  clock_hz: <n> (spacing kept) -> 50000000 or 40000000
Text-level edits (config.json carries repeated "//" comment keys that a JSON rewrite would drop). Before writing, all
three lines must be found exactly once and must agree with each other (CLOCK_PERIOD = clk_period = 1e9/clock_hz);
otherwise nothing is written. The three files are written through temporary files renamed into place.
usage: set_clock.py --tt DIR PERIOD          PERIOD is exactly 20.0 or 25.0
       set_clock.py --tt DIR --check PERIOD  writes nothing; exit 0 iff all three places are at PERIOD
prints  SET-CLOCK <P> ns (<Hz> Hz): config.json CLOCK_PERIOD a -> b; protoemu.sdc clk_period a -> b; info.yaml clock_hz a -> b
        (or '... unchanged'), SET-CLOCK-CHECK OK <P> | SET-CLOCK-CHECK MISMATCH ..., or SET-CLOCK refused: <reason>
exit 0 done / check OK; 1 refused (a place missing, ambiguous or the places disagree) or check mismatch;
2 a period other than 20.0 / 25.0, or usage."""
import argparse
import os
import re
import sys

PERIODS = {"20.0": (20, "20.0", 50000000), "25.0": (25, "25.0", 40000000)}
PLACES = [
    ("config.json CLOCK_PERIOD", os.path.join("harden", "config.json"),
     re.compile(r'^([ \t]*"CLOCK_PERIOD":[ \t]*)([0-9.]+)(,[ \t]*)$', re.M), 0),
    ("protoemu.sdc clk_period", os.path.join("harden", "protoemu.sdc"),
     re.compile(r'^([ \t]*set[ \t]+clk_period[ \t]+)([0-9.]+)([ \t]*)$', re.M), 1),
    ("info.yaml clock_hz", "info.yaml",
     re.compile(r'^([ \t]*clock_hz:[ \t]*)([0-9]+)([ \t]*(?:#.*)?)$', re.M), 2),
]


def refuse(msg, rc=1):
    print(f"SET-CLOCK refused: {msg}")
    return rc


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tt", required=True)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("period")
    a = ap.parse_args(argv)
    if a.period not in PERIODS:
        return refuse(f"period must be 20.0 or 25.0 (got {a.period!r}; other frequencies are an owner decision)", 2)
    want = PERIODS[a.period]
    texts, matches, now = {}, {}, []
    for name, rel, rx, k in PLACES:
        path = os.path.join(a.tt, rel)
        try:
            texts[rel] = open(path, encoding="utf-8").read()
        except OSError as e:
            return refuse(f"{name}: {e}")
        m = list(rx.finditer(texts[rel]))
        if len(m) != 1:
            return refuse(f"{name}: {len(m)} matching lines in {path}, want exactly 1")
        matches[rel] = m[0]
        now.append(m[0].group(2))
    try:
        cfg_p, sdc_p, hz = float(now[0]), float(now[1]), int(now[2])
    except ValueError:
        return refuse(f"unreadable values {now}")
    if a.check:
        at = abs(cfg_p - want[0]) < 1e-9 and abs(sdc_p - want[0]) < 1e-9 and hz == want[2]
        if at:
            print(f"SET-CLOCK-CHECK OK {a.period} ns: CLOCK_PERIOD {now[0]}, clk_period {now[1]}, clock_hz {now[2]}")
            return 0
        print(f"SET-CLOCK-CHECK MISMATCH want {a.period} ns: CLOCK_PERIOD {now[0]}, clk_period {now[1]}, clock_hz {now[2]}")
        return 1
    if not (abs(cfg_p - sdc_p) < 1e-9 and abs(1e9 / cfg_p - hz) < 1):
        return refuse(f"the three places disagree before the switch: CLOCK_PERIOD {now[0]}, clk_period {now[1]}, "
                      f"clock_hz {now[2]}")
    new, report = {}, []
    for (name, rel, rx, k), old in zip(PLACES, now):
        m = matches[rel]
        val = str(want[k])
        new[rel] = texts[rel][:m.start()] + m.group(1) + val + m.group(3) + texts[rel][m.end():]
        report.append(f"{name} {old} -> {val}")
    if all(new[rel] == texts[rel] for rel in new):
        print(f"SET-CLOCK {a.period} ns ({want[2]} Hz): unchanged ({'; '.join(report)})")
        return 0
    for rel, t in new.items():
        path = os.path.join(a.tt, rel)
        tmp = path + ".set-clock.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(t)
        os.replace(tmp, path)
    print(f"SET-CLOCK {a.period} ns ({want[2]} Hz): {'; '.join(report)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
