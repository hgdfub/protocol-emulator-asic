#!/usr/bin/env python3
"""W9-U: judge kept run directories again with usb_judge.py (role 乙; rework 2). Each directory is copied to WORK/<id>
first (the source is never written); its pin dump may be pins.vcd, pins.vcd.gz or pins.vcd.xz (W9-UD case inputs),
or, when the directory has none, the file case.json names under "pins" (a path from HOST_REPO, default the current
directory; checked against "pins_sha256" when given; W9-UD round-2 cases).
LIST lines: 'ID EXPECT' (EXPECT red or green; '#' comments); ID is a directory under SRC, judged with --want pass.
Prints one 'REJUDGE id=... expect=... got=... ok=yes|NO <GC line>' per entry, then
'REJUDGE SUMMARY n=N as_expected=A not=B'; exit 0 iff every entry is as expected.
--rows (rework 3: judge the kept runs of a G-C run again): LIST is a G-C row list (usbgc/lists/usb.txt, cal.txt:
'KEY RUN [--want pass|red:J] ...'); KEY is a kept run directory under SRC (out/usb/runs of run-usb.sh), judged with
the row's own --want (default pass); expected = as wanted (the GC line says as_wanted=yes). WORK/KEY/verdict.json
is the new verdict (gcsum.py reads WORK as its --runs). Each line also says kept=same, or kept=differs naming the
fields, against SRC/KEY/verdict.json (verdict, as_wanted, fails and every judge column's PASS/FAIL/n/a), and
text=same, or text=differs naming the columns whose finding texts changed (W9-U-HR: new reads add findings to rows
that were red already); the summary adds kept_same= kept_differs= text_same= text_differs= (reported, not part of
the exit code).
  JUDGE=PATH  the usb_judge.py to use (default: the one next to this file); HOST_REPO as for usb_judge.py
usage: rejudge.py [--rows] SRC WORK LIST [--no-sigrok]"""
import hashlib
import json
import lzma
import os
import pathlib
import shutil
import subprocess
import sys


KEPT_FIELDS = ("verdict", "as_wanted", "fails")


def main(argv):
    rows = "--rows" in argv
    argv = [a for a in argv if a != "--rows"]
    src, work, lst = (pathlib.Path(a) for a in argv[:3])
    extra = [a for a in argv[3:] if a == "--no-sigrok"]
    judge = os.environ.get("JUDGE", str(pathlib.Path(__file__).resolve().parent / "usb_judge.py"))
    n = good = same = tsame = 0
    for line in lst.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        tok = line.split()
        if rows:
            cid = tok[0]
            want = tok[tok.index("--want") + 1] if "--want" in tok else "pass"
            expect = "as-wanted"
        else:
            cid, expect = tok[:2]
            want = "pass"
        d = work / cid
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(src / cid, d)
        if not any((d / n).exists() for n in ("pins.vcd", "pins.vcd.gz", "pins.vcd.xz")) and (d / "case.json").exists():
            cj = json.loads((d / "case.json").read_text())
            if cj.get("pins"):
                pf = pathlib.Path(os.environ.get("HOST_REPO", ".")) / cj["pins"]
                data = pf.read_bytes()
                if cj.get("pins_sha256") and hashlib.sha256(data).hexdigest() != cj["pins_sha256"]:
                    raise SystemExit(f"{cid}: {pf} sha256 differs from case.json pins_sha256")
                (d / ("pins.vcd.gz" if pf.name.endswith(".gz") else pf.name)).write_bytes(data)
        if not (d / "pins.vcd").exists() and (d / "pins.vcd.xz").exists():
            (d / "pins.vcd").write_bytes(lzma.decompress((d / "pins.vcd.xz").read_bytes()))
        (d / "verdict.json").unlink(missing_ok=True)   # the copied kept verdict is never taken for the new one
        p = subprocess.run([sys.executable, judge, "--dir", str(d), "--want", want] + extra, capture_output=True,
                           text=True, timeout=600)
        gc = next((l for l in p.stdout.splitlines() if l.startswith("GC run=")), "")
        if rows:
            got = "as-wanted" if " as_wanted=yes " in gc + " " else "not-as-wanted"
            try:
                old, new = (json.loads((x / cid / "verdict.json").read_text()) for x in (src, work))
                oj, nj = old.get("judges", {}), new.get("judges", {})
                diff = [f for f in KEPT_FIELDS if old.get(f) != new.get(f)]
                cols = sorted(set(oj) | set(nj))
                diff += [f"judges.{c}" for c in cols if (oj.get(c) or [None])[0] != (nj.get(c) or [None])[0]]
                tdiff = [c for c in cols if oj.get(c) != nj.get(c) and f"judges.{c}" not in diff]
            except (OSError, ValueError) as e:
                diff, tdiff = [f"unreadable ({e})"], []
            same += not diff
            tsame += not tdiff
            kept = (" kept=same" if not diff else f" kept=differs({','.join(diff)})") + \
                (" text=same" if not tdiff else f" text=differs({','.join(tdiff)})")
        else:
            got = "green" if " verdict=PASS " in gc else "red"
            kept = ""
        ok = got == expect and bool(gc)
        n += 1
        good += ok
        print(f"REJUDGE id={cid} want={want} expect={expect} got={got} ok={'yes' if ok else 'NO'}{kept} "
              f"{gc or 'no GC line: ' + (p.stderr or p.stdout)[-300:]}", flush=True)
    ks = f" kept_same={same} kept_differs={n - same} text_same={tsame} text_differs={n - tsame}" if rows else ""
    print(f"REJUDGE SUMMARY n={n} as_expected={good} not={n - good}{ks} judge={judge}")
    return 0 if n and good == n else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
