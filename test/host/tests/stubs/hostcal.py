"""STATED BAD implementation of hostcal.py for the red run of tests/test_offline.py (HOST_IMPL=test/host/tests/stubs):
it counts passes and fails only, and checks nothing else (labels, completeness, the H0 list, layer, seed, the A.2.4
parameters). Never used by the bench."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import delays  # noqa: E402,F401


def read_h0(path):
    with open(path) as f:
        return [s.split()[0] for s in (ln.split("#", 1)[0].strip() for ln in f) if s]


def verdict(h0_path, paths):
    h0 = read_h0(h0_path)
    res = {}
    for st, p in paths.items():
        with open(p) as f:
            res[st] = json.load(f)
    ok = True
    parts = []
    for st, r in res.items():
        fails = [t for t, v in r["tests"].items() if not v["pass"]]
        if st == "good":
            ok = ok and not fails
            parts.append(f"good=pass({len(r['tests']) - len(fails)}/{len(h0)})")
        else:
            ok = ok and bool(fails)
            parts.append(f"{st}=fail({len(fails)}/{len(h0)}:{','.join(fails)})")
    return ok, "HOSTCAL SUMMARY " + " ".join(parts) + f" verdict={'OK' if ok else 'FAIL'}"
