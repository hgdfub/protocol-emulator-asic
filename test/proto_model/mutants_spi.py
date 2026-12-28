#!/usr/bin/env python3
"""The "应红" mutants of the SPI rows W-09 and W-10 (sub-plan docs/plans/2026-11-15-w3-wp8b-subplan.md section 3,
column 应红: the author's minimum examples, v1:213). Each mutant runs only on its target runs and is KILLED when
every target run is red (verdict FAIL) with its target judge among the red ones. Firmware mutants are one textual
edit of fw/spi/spi_master.s, found exactly once; configuration mutants change spicases.host_config only.

usage: mutants_spi.py --out DIR [--fw fw/spi/spi_master.s] [--only M1,M2]
Exit 0 iff every mutant is killed.
"""
import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
import run_spi  # noqa: E402
import spicases as sc  # noqa: E402

# (id, row, what, (old, new) firmware edit or configuration key, target predicate, target judge)
MUTANTS = [
    ("W09-cpol", "W-09", "CPOL inverted (the idle-level branch on H0[1] reversed; v1:272)",
     ("        JMP  !XZ, pol1", "        JMP  XZ, pol1                ; MUTANT W09-cpol"),
     lambda c: c.cid == "W-09", "n4"),
    ("W09-early", "W-09", "CPHA 0: MISO sampled half a period early (the INB moved before the leading half's WAIT TICK)",
     ("b:      WAIT TICK\n        SETV vp0=act                ; leading edge\n"
      "        NOP                         ; (filler: the INB samples 2 instructions after the edge-maker)\n"
      "        INB  vp2                    ; MISO sampled at the leading edge itself (pad at edge c-1)\n",
      "b:      INB  vp2                    ; MUTANT W09-early: sampled before the leading half\n        WAIT TICK\n"
      "        SETV vp0=act                ; leading edge\n        NOP\n"),
     lambda c: c.cid == "W-09" and c.cpha == 0, "rx"),
    ("W09-order", "W-09", "bit order ignored: SHIFT_CTL MSB first whatever the host asks (OSR_DIR = ISR_DIR = 1)",
     "msb_always", lambda c: c.cid == "W-09" and c.order == "lsb-first", "smo"),
    ("W10-p3", "W-10", "NCO P = 3 (NCO_PER 0x000300; configuration); target: the CPHA 0 rows of W-10 (ruling Q9: on CPHA 1 "
     "the loop's own budget b = 4 keeps every half period at 4 cycles, an equivalent mutant for N5)", "p3",
     lambda c: c.cid == "W-10" and c.cpha == 0, "n5"),
    # ruling Q14 (B11 closure, new check N12): the author's minimum example of the defect class N12 targets
    ("W10-keep", "W-09, W-10", "KEEP ignored: CS released after every transfer (the KEEP branch removed)",
     ("        JMP  !YZ, next              ; KEEP: CS stays asserted, SCK idle",
      "        NOP                         ; MUTANT W10-keep: KEEP ignored"),
     lambda c: c.cid in ("W-09", "W-10"), "n12"),
]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--fw", default=str(REPO / "fw" / "spi" / "spi_master.s"))
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    src = pathlib.Path(a.fw).read_text()
    only = set(a.only.split(",")) if a.only else None
    cases = sc.all_cases()
    lines, killed, total = [], 0, 0
    for mid, row, desc, edit, pred, judge in MUTANTS:
        if only and mid not in only:
            continue
        total += 1
        d = out / mid
        d.mkdir(parents=True, exist_ok=True)
        fw, mut = pathlib.Path(a.fw), ""
        if isinstance(edit, tuple):
            n = src.count(edit[0])
            if n != 1:
                lines.append(f"{mid} MUTANT-ERROR: edit pattern found {n} times")
                continue
            fw = d / "spi_master.s"
            fw.write_text(src.replace(edit[0], edit[1]))
        else:
            mut = edit
        targets = [c.run for c in cases if pred(c)]
        sel = "^(" + "|".join(re.escape(t) for t in targets) + ")$"
        args = ["--fw", str(fw), "--out", str(d / "matrix"), "--select", sel] + (["--mut", mut] if mut else [])
        print(f"== {mid}: {desc}; {len(targets)} target runs", flush=True)
        run_spi.main(args)
        got = {r["run"]: r for r in json.loads((d / "matrix" / "results.json").read_text())}
        bad = [t for t in targets if t not in got or got[t]["pass"] != "FAIL"
               or got[t]["judges"].get(judge, ("", []))[0] != "FAIL"]
        ok = bool(targets) and not bad
        killed += ok
        lines.append(f"{mid} {'KILLED' if ok else 'SURVIVED'} ({row}: {desc}); target judge {judge}; "
                     f"{len(targets) - len(bad)}/{len(targets)} target runs red in {judge}")
        for t in targets:
            r = got.get(t)
            fails = sorted(j for j, v in r["judges"].items() if v[0] == "FAIL") if r else ["no result"]
            first = r["judges"].get(judge, ("", []))[1][:1] if r else []
            lines.append(f"    {t}: {r['pass'] if r else '?'} red={','.join(fails) or '-'}"
                         + (f"; {judge}: {first[0][:160]}" if first else ""))
    lines.append(f"SPI mutants: {killed}/{total} killed")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    (out / "mutants.txt").write_text(text)
    return 0 if killed == total else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
