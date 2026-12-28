#!/usr/bin/env python3
"""W7-F2 per-pin binding check and job wrapper (role 壬; W7-F2 round 3, docs/plans/w7-f2/ROUND3.md item 1; the pattern
of W7-F3's hif_classify.py --rdb and f3_pinrun.py, commit 28dec467).

A few W7-F2 property and keep files bind numbered nets of the generated chip Verilog (props/hfreeze.svh and
props/wrap.svh: the recorder SRAM read data; props/w7f2_hop_top.sv: the three program SRAM read data), and the W7-F2
plants anchor on such numbers. Wire numbers move whenever tt/src/protoemu_chip.v is regenerated (d014f5f1 -> cd8edb4b:
_16441 -> _16442 and thousands of others), so every such binding is made for ONE pin, listed in PINS by the sha256 of
the chip file. This script, before any job:
  1. refuses every chip whose sha256 is not in PINS (BAD "unknown pin");
  2. collects every numbered net (a token _<digits>) in the W7-F2 files of FILES, comments included (the V-PART
     bindings are '// @BIND a._N' comments): each must be listed in NETS[pin] (else BAD "unlisted"), and each listed
     net must be, by structure on the chip being judged, the named port of the named macro instance (e.g. _16442 =
     the net on rec_sram's .A_DOUT); a mismatch is BAD;
  3. run mode: the plants of the selected jobs must anchor exactly once on this chip (as run_formal does per job), and
     a plant whose edits name a numbered net must carry "chip_sha256" equal to the chip judged (round 4).
Only then does it run each job with run_formal.run_job, unchanged (run_formal.py is not changed). With a BAD check
every selected job is "BUILD-ERROR WRONG" and no SBY runs.

usage:
  f2_pin.py check [--root TREE] [--chip FILE]          the check alone
  f2_pin.py run --root TREE --out OUT JOB...          the check, then the jobs
  f2_pin.py selftest [--root TREE] [--chip FILE]      red cases of the check on edited copies (must all be BAD) and the
                                                      unedited chip and files (must be ok)
Prints "F2PIN <ok|BAD> ..." lines and "F2PIN SUMMARY ok|BAD pin=<pin> chip=<sha256>"; run mode then run_formal's
FJOB lines and "FORMAL SUMMARY ok=N wrong=M"; selftest "F2PIN-SELFTEST ok|BAD <case> ..." and
"F2PIN-SELFTEST SUMMARY ok=N bad=M". Exit 0 iff everything is ok, 1 otherwise, 2 on a usage error.
"""
import argparse
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHIP_FILE = "tt/src/protoemu_chip.v"
# the pins the W7-F2 bindings and plants are made for (sha256 of tt/src/protoemu_chip.v -> pin)
# (round 4, ROUND4.md item 1: the final pin 4d5de8f5 only; cd8edb4b's chip 1072d2af... is refused from now on)
PINS = {"6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180": "4d5de8f5"}
# per pin: every numbered net the W7-F2 files may use -> (macro instance, port) it must be on that chip
NETS = {"4d5de8f5": {"_7720": ("rec_sram", "A_DOUT"),
                     "_20808": ("prog_sram_0", "A_DOUT"),
                     "_21022": ("prog_sram_1", "A_DOUT"),
                     "_21191": ("prog_sram_2", "A_DOUT")}}
# the W7-F2 property, lemma and keep files read by W7-F2 jobs (test/formal/README.md section 12)
FILES = ["props/p3.svh", "props/p6.svh", "props/p7.svh", "props/p7rst.svh", "props/p7t5_str.svh", "props/p8.svh",
         "props/t5.svh", "props/fpassive.svh", "props/hfreeze.svh", "props/wrap.svh", "props/w7f2_hop_top.sv",
         "props/w7f2_hop_keep.txt"]
NUM = re.compile(r"(?<![A-Za-z0-9_$\\])_\d+\b")


def port_net(chip, inst, port):
    """The net on port `port` of the macro instance `inst` (a line holding only the instance name, then its port list
    up to ');'), or None; also the number of such instances."""
    hits = list(re.finditer(r"^[ \t]+" + re.escape(inst) + r"[ \t]*\n[ \t]*\((.*?)\);", chip, re.M | re.S))
    if len(hits) != 1:
        return None, len(hits)
    m = re.search(r"\." + re.escape(port) + r"\(\s*(_\d+)\s*(?:\[[^\]]*\])?\s*\)", hits[0].group(1))
    return (m.group(1) if m else None), 1


def check(chip, texts, sha):
    """chip text, {file: text}, chip sha256 -> (ok, pin, lines)"""
    lines = []
    pin = PINS.get(sha)
    if pin is None:
        lines.append(f"F2PIN BAD unknown pin: chip sha256 {sha} is not a pin of the W7-F2 bindings "
                     f"({', '.join(f'{p} {s[:16]}' for s, p in PINS.items())})")
        return False, "unknown", lines
    ok = True
    lines.append(f"F2PIN ok   pin {pin}: chip sha256 {sha}")
    used = {}
    for f, t in texts.items():
        for m in NUM.finditer(t):
            used.setdefault(m.group(0), set()).add(f)
    for n in sorted(used, key=lambda s: int(s[1:])):
        if n not in NETS[pin]:
            ok = False
            lines.append(f"F2PIN BAD unlisted numbered net {n} in {' '.join(sorted(used[n]))} (not bound for pin {pin})")
    for n, (inst, port) in sorted(NETS[pin].items()):
        got, k = port_net(chip, inst, port)
        good = got == n
        ok &= good
        lines.append(f"F2PIN {'ok ' if good else 'BAD'}  {n} = {inst}.{port}: "
                     + (f"the chip's {inst}.{port} is {got}" if k == 1 else f"{k} instances named {inst}")
                     + f"; used in {' '.join(sorted(used.get(n, []))) or '-'}")
    return ok, pin, lines


def read_files(root_formal):
    return {f: open(os.path.join(root_formal, f)).read() for f in FILES}


def plant_check(p, d, chip, sha):
    """one plant (name, parsed json) on the chip judged -> (ok, lines)"""
    out, ok = [], True
    nums = sorted({m.group(0) for e in d["edits"] for m in NUM.finditer(e["anchor"] + e["replacement"])},
                  key=lambda s: int(s[1:]))
    if nums:
        key = d.get("chip_sha256")
        good = key == sha
        ok &= good
        out.append(f"F2PIN {'ok ' if good else 'BAD'}  plant {p}: names numbered nets ({' '.join(nums[:6])}"
                   f"{' ...' if len(nums) > 6 else ''}) and is keyed to chip {key[:16] if key else '(no chip_sha256)'}"
                   + ("" if good else f", not the chip judged ({sha[:16]})"))
    for i, e in enumerate(d["edits"]):
        n = chip.count(e["anchor"])
        ok &= n == 1
        out.append(f"F2PIN {'ok ' if n == 1 else 'BAD'}  plant {p} edit {i}: anchor occurs {n} time(s)")
    return ok, out


def plant_lines(chip, plants, sha):
    out, ok = [], True
    for p in sorted(plants):
        pok, lines = plant_check(p, json.load(open(os.path.join(HERE, "plants", p + ".json"))), chip, sha)
        ok &= pok
        out += lines
    return ok, out


def do_check(chip_path, formal_dir):
    raw = open(chip_path, "rb").read()
    ok, pin, lines = check(raw.decode(), read_files(formal_dir), hashlib.sha256(raw).hexdigest())
    return ok, pin, raw.decode(), hashlib.sha256(raw).hexdigest(), lines


def selftest(chip_path, formal_dir):
    raw = open(chip_path, "rb").read()
    chip, sha = raw.decode(), hashlib.sha256(raw).hexdigest()
    texts = read_files(formal_dir)
    pin = PINS.get(sha)
    cases = [("unedited chip and files", chip, texts, sha, True)]
    if pin is None:
        print(f"F2PIN-SELFTEST BAD the chip given ({sha[:16]}) is not a listed pin; the selftest needs a listed pin")
        print("F2PIN-SELFTEST SUMMARY ok=0 bad=1")
        return False
    n0, (inst, port) = sorted(NETS[pin].items())[0]
    other = "_%d" % (int(n0[1:]) + 1)
    # each edited case must be BAD (the sha256 stays that of the pin, so only the structure or the list can fail it)
    cases.append((f"chip copy with {inst}.{port} moved to {other}",
                  re.sub(r"(\." + port + r"\()" + n0 + r"\b", r"\g<1>" + other, chip, count=1), texts, sha, False))
    cases.append((f"chip copy with a second instance named {inst}",
                  chip.replace(f"\n        {inst}\n", f"\n        {inst}\n          ();\n    RM_X\n        {inst}\n", 1),
                  texts, sha, False))
    t2 = dict(texts)
    t2["props/wrap.svh"] = texts["props/wrap.svh"] + "\nwire w7f2_st = _12345;\n"
    cases.append(("props/wrap.svh copy with an unlisted net _12345", chip, t2, sha, False))
    t3 = dict(texts)
    hb = re.search(r"// @BIND a\.(_\d+)", texts["props/w7f2_hop_top.sv"])
    hn = hb.group(1) if hb else "_0"
    ho = "_%d" % (int(hn[1:]) + 1)
    t3["props/w7f2_hop_top.sv"] = texts["props/w7f2_hop_top.sv"].replace(f"// @BIND a.{hn}", f"// @BIND a.{ho}", 1)
    cases.append((f"props/w7f2_hop_top.sv copy binding a.{ho} in place of a.{hn}", chip, t3, sha, False))
    cases.append(("the same chip under another sha256 (any other chip)", chip, texts, "0" * 64, False))
    # plants (round 4): a plant whose edits name a numbered net is keyed to one chip (its chip_sha256) and refused on any
    # other chip, even where its anchor text happens to occur once
    pc = []
    for pn in sorted(f[:-5] for f in os.listdir(os.path.join(HERE, "plants")) if f.endswith(".json")):
        d = json.load(open(os.path.join(HERE, "plants", pn + ".json")))
        if d.get("chip_sha256") == sha and any(NUM.search(e["anchor"] + e["replacement"]) for e in d["edits"]):
            pc.append((pn, d))
    if not pc:
        print(f"F2PIN-SELFTEST BAD no plant keyed to this chip ({sha[:16]}) names a numbered net; the plant cases need one")
        bad0 = 1
    else:
        bad0 = 0
        pn, d = pc[0]
        dk = dict(d, chip_sha256="0" * 64)
        dn = {k: v for k, v in d.items() if k != "chip_sha256"}
        cases.append((f"plant {pn} as keyed (chip_sha256 = this chip)", chip, ("plant", pn, d), sha, True))
        cases.append((f"plant {pn} copy keyed to another chip (its anchors still occur once here)", chip, ("plant", pn, dk),
                      sha, False))
        cases.append((f"plant {pn} copy without chip_sha256", chip, ("plant", pn, dn), sha, False))
    good, bad = 0, bad0
    for name, c, t, s, want in cases:
        if isinstance(t, tuple):
            ok, lines = plant_check(t[1], t[2], c, s)
        else:
            ok, _, lines = check(c, t, s)
        res = ok == want
        good += res
        bad += not res
        why = next((ln for ln in lines if ln.startswith("F2PIN BAD")), "no BAD line")
        print(f"F2PIN-SELFTEST {'ok ' if res else 'BAD'} {name}: required {'ok' if want else 'BAD'}, got "
              f"{'ok' if ok else 'BAD'} ({why[:160]})")
    print(f"F2PIN-SELFTEST SUMMARY ok={good} bad={bad}")
    return bad == 0


def main(argv):
    ap = argparse.ArgumentParser(prog="f2_pin.py")
    ap.add_argument("mode", choices=["check", "run", "selftest"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--chip", default=CHIP_FILE)
    ap.add_argument("--out")
    ap.add_argument("jobs", nargs="*")
    try:
        a = ap.parse_intermixed_args(argv)
    except SystemExit:
        return 2
    a.root = os.path.abspath(a.root)
    chip_path = os.path.join(a.root, a.chip)
    formal_dir = os.path.join(a.root, "test", "formal")
    if a.mode == "selftest":
        return 0 if selftest(chip_path, formal_dir) else 1
    ok, pin, chip, sha, lines = do_check(chip_path, formal_dir)
    if a.mode == "check":
        for ln in lines:
            print(ln)
        print(f"F2PIN SUMMARY {'ok' if ok else 'BAD'} pin={pin} chip={sha}")
        return 0 if ok else 1
    sys.path.insert(0, HERE)
    import run_formal as R  # noqa: E402
    byname = {j["name"]: j for j in R.J.JOBS}
    unknown = [n for n in a.jobs if n not in byname]
    if unknown or not a.out or not a.jobs:
        print(f"f2_pin.py: usage error (unknown jobs {unknown}; --out and at least one job required)", file=sys.stderr)
        return 2
    pok, plines = plant_lines(chip, {byname[n]["plant"] for n in a.jobs if byname[n]["plant"]}, sha)
    ok &= pok
    for ln in lines + plines:
        print(ln, flush=True)
    print(f"F2PIN SUMMARY {'ok' if ok else 'BAD'} pin={pin} chip={sha}", flush=True)
    a.out = os.path.abspath(a.out)
    a.standins, a.official, a.rtl = None, None, None
    os.makedirs(a.out, exist_ok=True)
    good = bad = 0
    standins = None
    for name in a.jobs:
        j = byname[name]
        try:
            if not ok:
                raise ValueError(f"F2PIN: the chip (sha256 {sha[:16]}, pin {pin}) fails the W7-F2 per-pin binding check")
            if standins is None and j["view"] in ("chip", "m1", "core", "part"):
                standins = R.standins_dir(a)
            res = R.run_job(j, a, standins)
        except (OSError, ValueError, RuntimeError, KeyError) as e:
            print(f"FJOB {name} expect={j['expect']} got=BUILD-ERROR WRONG", flush=True)
            print(f"     {type(e).__name__}: {e}", flush=True)
            res = False
        good += res
        bad += not res
    print(f"FORMAL SUMMARY ok={good} wrong={bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
