#!/usr/bin/env python3
"""W7-A3 bench round 4 offline tests (docs/plans/w7-a3/README.md §2, §4; role 乙). Written before the code they test;
each case is red on the round-3 bench plus the A.2.4 frame rule (643a67a4) and green after its item.

Item 9 (the merged bench, contract §2):
  host-*      the spec's host rule reaches RECVERDICT (verdict.py) and the provenance check (provenance.py P10): the
              synthetic run of test_verdict_synth.py with each frame's CS_n rise one cycle earlier is an A.2.4-host
              run (d = 0: CS_n rise = last rise + 4); spec field "host": "a24" -> PASS / past P10, no field (the A.2.2
              default) -> FAIL frames / REFUSE at P10; the unchanged A.2.2 run with "host": "a24" -> FAIL frames; an
              unknown host -> FAIL input / REFUSE spec
  gc-*        kind "gc" specs: step "host_frames" takes the frames between the prologue and the epilogue (at least
              "min", default 1, at most "max", up to the first frame that is the next step's); kind gc needs host a24
One PASS/FAIL line per case, then "RECR4 SUMMARY pass=N fail=M"; exit 1 on any failure. Bounded by the input sizes.
Run locally only through tools/hostguard/hostguard.sh."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, REC)
import capture  # noqa: E402
import provenance  # noqa: E402
import test_verdict_synth as vs  # noqa: E402
import verdict  # noqa: E402

RESULTS = []
COMMIT = "0123456789abcdef0123456789abcdef01234567"


def report(name, good, detail):
    RESULTS.append(bool(good))
    print(f"{'PASS' if good else 'FAIL'} r4 {name}: {detail}")


def to_a24(d):
    """the synthetic run of vs.build with every frame's CS_n rise one cycle earlier (A.2.4 host, d = 0)."""
    p = capture.read_pins(os.path.join(d, "pins.txt"))
    fj = json.load(open(os.path.join(d, "frames.json")))
    for f in fj:
        c = f["last"]                      # the last CS_n = 0 cycle becomes the first CS_n = 1 cycle
        p.ui[c] |= 0x40
        f["last"] -= 1
        f["end"] -= 1
    capture.write_pins(os.path.join(d, "pins.txt"), {k: getattr(p, k) for k in capture.FIELDS})
    json.dump(fj, open(os.path.join(d, "frames.json"), "w"))


def set_spec(d, **kw):
    sp = json.load(open(os.path.join(d, "spec.json")))
    for k, v in kw.items():
        if v is None:
            sp.pop(k, None)
        else:
            sp[k] = v
    json.dump(sp, open(os.path.join(d, "spec.json"), "w"))
    return sp


GC_STEPS = [{"op": "reset", "cycles": 8, "ui": 0x40}, {"op": "read", "ra": 0x38, "n": 2, "save": "id"},
            {"op": "frame", "kind": "wcfg", "args": [3, 0, [0x460F, 0x0272]], "mark": "map"},
            {"op": "host_frames", "max": 50},
            {"op": "frame", "kind": "recclose", "mark": "recclose"}]


def registry_for(specs, d):
    path = os.path.join(d, "registry.txt")
    with open(path, "w") as f:
        f.write("# test registry of test_r4.py\n")
        for s in specs:
            f.write(f"{s['name']} {provenance.sha256_json(s)} test:{s['name']}\n")
    return path


def verdict_case(name, a24, spec_kw, key):
    """key None: PASS wanted; else a FAIL line with that key."""
    d = tempfile.mkdtemp()
    try:
        vs.build(d, "")
        if a24:
            to_a24(d)
        sp = set_spec(d, **spec_kw)
        provenance.REGISTRY = registry_for([sp], d)
        try:
            fails, info = vs.run(d)
        except Exception as e:                                   # noqa: BLE001  a crash is a red case
            report(name, False, f"EXCEPTION {type(e).__name__}: {e}")
            return
        good = (not fails) if key is None else any(f.startswith(key) for f in fails)
        report(name, good, f"fails={[f[:140] for f in fails[:3]]}")
    finally:
        shutil.rmtree(d)


def entry(argv):
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = verdict.main(argv)
    except SystemExit as e:
        rc = e.code
    return rc, out.getvalue().splitlines(), err.getvalue()


def prov_case(name, a24, spec_kw, want):
    """the record written by verdict.py --records from an A.2.2 run (spec without host) or an A.2.4 run (host a24),
    then provenance.check with the spec file edited by spec_kw (record and manifest made consistent): want 'P13'
    (the check gets past P10-P12 and stops at P13: the synthetic run has no RECCFG) or the start of the refusal."""
    d = tempfile.mkdtemp()
    try:
        run = os.path.join(d, "run")
        os.makedirs(run)
        vs.build(run, "")
        if a24:
            to_a24(run)
            sp0 = set_spec(run, host="a24")
        else:
            sp0 = json.load(open(os.path.join(run, "spec.json")))
        sp1 = dict(sp0, **{k: v for k, v in spec_kw.items() if v is not None})
        for k, v in spec_kw.items():
            if v is None:
                sp1.pop(k, None)
        provenance.REGISTRY = registry_for([sp0], d) if sp1 == sp0 else registry_for([sp1], d)
        recs = os.path.join(d, "records")
        chip, wrap, bench = (os.path.join(d, x) for x in ("chip.v", "wrap.v", "bench"))
        open(chip, "w").write("module c; endmodule\n")
        open(wrap, "w").write("module w; endmodule\n")
        os.makedirs(bench)
        open(os.path.join(bench, "a.py"), "w").write("x = 1\n")
        provenance.REGISTRY = registry_for([sp0], d)
        rc, lines, err = entry(["--run", run, "--records", recs, "--chip", chip, "--wrap", wrap, "--bench", bench,
                                "--commit", COMMIT])
        rd = os.path.join(recs, sp0["name"])
        if rc != 0 or not os.path.isdir(rd):
            report(name, False, f"recording verdict rc={rc} {[x for x in lines if x.startswith('RECVERDICT')][:1]}")
            return
        if sp1 != sp0:                       # the spec edited in the spec file, the record and the manifest
            json.dump(sp1, open(os.path.join(rd, "spec.json"), "w"), indent=1, sort_keys=True)
            rec = json.load(open(os.path.join(rd, "provenance.json")))
            rec["spec"] = {"sha256": provenance.sha256_json(sp1), "spec": sp1}
            rec["files"]["spec"] = provenance.sha256_file(os.path.join(rd, "spec.json"))
            provenance.REGISTRY = registry_for([sp1], d)
            # round 4 item 1: the forger's consistent edit includes the record's registry_sha256 (the tool's
            # registry now registers sp1), so only P10 can see the edit
            rec["registry_sha256"] = provenance.sha256_file(provenance.REGISTRY)
            json.dump(rec, open(os.path.join(rd, "provenance.json"), "w"), indent=1)
        man = os.path.join(d, "MANIFEST.txt")
        provenance.write_manifest(man, "r4-run", COMMIT, chip, wrap, bench, recs)
        ok, msg = provenance.check(os.path.join(rd, "tape.words"), os.path.join(rd, "provenance.json"),
                                   os.path.join(rd, "pins.txt.gz"), chip, bench, spec=os.path.join(rd, "spec.json"),
                                   manifest=man)
        if want == "P13":
            good = not ok and msg.startswith("RECCFG: no accepted RECCFG")
        else:
            good = not ok and msg.startswith(want)
        report(name, good, f"{ok} {msg[:160]}")
    except Exception as e:                                       # noqa: BLE001
        report(name, False, f"EXCEPTION {type(e).__name__}: {e}")
    finally:
        shutil.rmtree(d)


def gc_case(name, spec_kw, key, steps=None):
    d = tempfile.mkdtemp()
    try:
        vs.build(d, "")
        to_a24(d)
        kw = dict(kind="gc", host="a24", steps=steps if steps is not None else GC_STEPS)
        kw.update(spec_kw)
        sp = set_spec(d, **kw)
        rp = os.path.join(d, "result.json")              # the G-C driver saves [first index, count] of the host's
        res = json.load(open(rp))                        # frames (gc_rec.py); here frame 2, one frame
        res["saved"]["host_frames"] = [2, 1]
        json.dump(res, open(rp, "w"))
        provenance.REGISTRY = registry_for([sp], d)
        try:
            fails, info = vs.run(d)
        except Exception as e:                                   # noqa: BLE001
            report(name, False, f"EXCEPTION {type(e).__name__}: {e}")
            return
        good = (not fails) if key is None else any(f.startswith(key) for f in fails)
        report(name, good, f"fails={[f[:140] for f in fails[:3]]}")
    finally:
        shutil.rmtree(d)


def main():
    reg0 = provenance.REGISTRY
    try:
        verdict_case("host-a24-green", True, {"host": "a24"}, None)
        verdict_case("host-a24-run-default-rule", True, {}, "frames:")
        verdict_case("host-a22-run-a24-rule", False, {"host": "a24"}, "frames:")
        verdict_case("host-a22-explicit-green", False, {"host": "a22"}, None)
        verdict_case("host-unknown", False, {"host": "a25"}, "input:")
        prov_case("prov-host-a24", True, {}, "P13")
        prov_case("prov-host-a24-rule-dropped", True, {"host": None}, "pin log frame 0")
        prov_case("prov-host-a22-run-a24-rule", False, {"host": "a24"}, "pin log frame 0")
        prov_case("prov-host-unknown", False, {"host": "a25"}, "spec: host")
        gc_case("gc-green", {}, None)
        gc_case("gc-host-a22", {"host": "a22"}, "input:")
        gc_case("gc-no-host-frame", {}, "spec:", steps=[s for s in GC_STEPS if s["op"] != "host_frames"]
                [:3] + [{"op": "host_frames", "max": 50}, {"op": "frame", "kind": "wcfg", "args": [3, 5, [0]]},
                        {"op": "frame", "kind": "recclose", "mark": "recclose"}])
        gc_case("gc-host-frames-max", {}, "spec:", steps=GC_STEPS[:3] + [{"op": "host_frames", "max": 0}]
                + GC_STEPS[4:])
        gc_case("gc-host-frames-last-step", {}, "spec:", steps=GC_STEPS[:4])
        gc_case("gc-epilogue-missing", {}, "spec:", steps=GC_STEPS[:4] + [{"op": "frame", "kind": "recclose"},
                                                                          {"op": "frame", "kind": "recclose"}])
    finally:
        provenance.REGISTRY = reg0
    print(f"RECR4 SUMMARY pass={sum(RESULTS)} fail={len(RESULTS) - sum(RESULTS)}")
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
