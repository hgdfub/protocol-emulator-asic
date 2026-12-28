#!/usr/bin/env python3
"""W7-A3 bench round 4, items 1, 2, 3 and 8 (docs/plans/w7-a3/README.md §4; ruling W6-63 (1)(2);
docs/plans/w6-e9/disagreements.txt). Written before the code; each case red on the bench of 38d43926.
  item 1  (W6-63 (1), the tool's registry not bound): verdict.py --records writes registry_sha256 = the sha256 of the
          running tool's test/rec/spec-registry.txt into the record; the manifest header carries it; the provenance
          check refuses a record whose registry_sha256 is not the running tool's registry (P20), a record without it
          (malformed), and a manifest whose header value is not the record's (P5)
          r1-record-field, r1-accepted, r1-tool-registry-edited, r1-record-forged, r1-record-missing, r1-manifest-header
  item 2  (S18): verdict.py --tag must be the spec's name, else 'RECVERDICT FAIL <tag>: input: --tag ...'
          r2-tag-other, r2-tag-same
  item 3  (U02): the probe's end must equal the pin log's end (key R): pin log longer than the probe, probe longer
          r3-pins-longer, r3-probe-longer
  item 8  (E06, A09, A17 wording): r8-e06 both registry hashes in full; r8-a09 'rs_sync never reads 1' (no 'None');
          r8-a17 'rst_n is X/Z in sim cycle n' (no '-1'); r8-p6-p5-full: P6 and P5 lines with both hashes in full
          (W6-71 (4): the set-v2 check quotes PROV's line in its FAIL line)
One PASS/FAIL line each, 'RECR4B SUMMARY pass=N fail=M'; exit 1 on a failure. Bounded by the fixtures (test_prov2.py's
real records of W6-C5 verdict run 4, test_verdict_synth.py's synthetic run). Local runs only through hostguard."""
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
import content  # noqa: E402
import provenance  # noqa: E402
import test_prov2 as tp  # noqa: E402
import test_verdict_synth as vs  # noqa: E402
import verdict  # noqa: E402

RES = []
REG0 = provenance.REGISTRY


def case(name, cond, detail):
    RES.append(bool(cond))
    print(f"{'PASS' if cond else 'FAIL'} r4b {name}: {str(detail)[:300]}")


def tmp(fn, *a):
    d = tempfile.mkdtemp(prefix="w7a3-r4b-")
    try:
        return fn(d, *a)
    except Exception as e:                                          # noqa: BLE001  a crash is a red case
        return False, f"EXCEPTION {type(e).__name__}: {e}"
    finally:
        provenance.REGISTRY = REG0
        shutil.rmtree(d)


# ----------------------------------------------------------------------------------------------------------- item 1

def r1_record_field(d):
    s = tp.setup(d)
    want = provenance.sha256_file(provenance.REGISTRY)
    return s.rec.get("registry_sha256") == want, f"record registry_sha256 {s.rec.get('registry_sha256')}, tool {want}"


def r1_accepted(d):
    s = tp.setup(d)
    r = tp.check(s)
    hdr = provenance.parse_manifest(s.manifest)[0]
    return r[0] is True and hdr.get("registry_sha256") == s.rec.get("registry_sha256"), f"{r} header {hdr}"


def r1_tool_registry_edited(d):
    s = tp.setup(d)
    ed = os.path.join(d, "edited-registry.txt")
    shutil.copy(REG0, ed)
    with open(ed, "a") as f:
        f.write(f"forged-test {'0' * 64} forger\n")
    provenance.REGISTRY = ed
    r = tp.check(s)
    return r[0] is False and "registry" in r[1] and "registry_sha256" in r[1], r


def r1_record_forged(d):
    s = tp.setup(d)
    s.rec["registry_sha256"] = "0" * 64
    tp.resign(s)
    r = tp.check(s)
    return r[0] is False and "registry" in r[1], r


def r1_record_missing(d):
    s = tp.setup(d)
    s.rec.pop("registry_sha256", None)
    tp.resign(s)
    r = tp.check(s)
    return r[0] is False and "malformed record" in r[1] and "registry_sha256" in r[1], r


def r1_manifest_header(d):
    s = tp.setup(d)
    txt = open(s.manifest).read()
    reg = provenance.sha256_file(provenance.REGISTRY)
    if f"registry_sha256 {reg}" not in txt:
        return False, "the manifest header has no registry_sha256"
    open(s.manifest, "w").write(txt.replace(f"registry_sha256 {reg}", f"registry_sha256 {'1' * 64}"))
    r = tp.check(s, run_log=None)
    return r[0] is False and r[1].startswith("manifest") and "registry_sha256" in r[1], r


# ------------------------------------------------------------------------------------------------- items 2, 3, 8 (A09)

def synth_run(d, tag=None):
    vs.build(d, "")
    sp = json.load(open(os.path.join(d, "spec.json")))
    reg = os.path.join(d, "registry.txt")
    open(reg, "w").write(f"{sp['name']} {provenance.sha256_json(sp)} test\n")
    provenance.REGISTRY = reg
    return sp


def vrun(d, tag=None):
    a = vs.A()
    a.spec, a.run, a.pins, a.W, a.k, a.tag = os.path.join(d, "spec.json"), d, None, None, None, tag
    r, _, _, _ = verdict.analyse(a)
    return r.fails


def r2_tag(d, other):
    sp = synth_run(d)
    tag = "uart" if other else sp["name"]
    rc, lines, _ = vs.entry(["--run", d, "--tag", tag])
    v = [x for x in lines if x.startswith("RECVERDICT")]
    if other:
        return rc == 1 and v and v[0].startswith(f"RECVERDICT FAIL {tag}: input: --tag") and sp["name"] in v[0], v
    return rc == 0 and v and v[0].startswith(f"RECVERDICT PASS {tag}:"), (rc, v)


def r3(d, which):
    synth_run(d)
    if which == "pins":
        p = capture.read_pins(os.path.join(d, "pins.txt"))
        cols = {k: list(getattr(p, k)) + [getattr(p, k)[-1]] * 100 for k in capture.FIELDS}
        capture.write_pins(os.path.join(d, "pins.txt"), cols)
    else:
        pp = os.path.join(d, "probe.txt")
        t = open(pp).read().splitlines()
        n = int(t[-1].split()[1])
        t[-1] = f"end {n + 100}"
        open(pp, "w").write("\n".join(t) + "\n")
    f = vrun(d)
    return any(x.startswith("R:") and "probe" in x and "end" in x for x in f), f


def r8_a09(d):
    synth_run(d)
    pp = os.path.join(d, "probe.txt")
    txt = open(pp).read()
    open(pp, "w").write(txt.replace(" rs=1 ", " rs=3 "))
    f = [x for x in vrun(d) if x.startswith("R:")]
    return any("rs_sync never reads 1" in x for x in f) and not any("None" in x for x in f), f


def r8_e06(d):
    s = tp.setup(d)
    sp = json.load(open(s.spec))
    h = provenance.sha256_json(sp)
    bad = h[:-1] + ("0" if h[-1] != "0" else "1")
    reg = os.path.join(d, "reg.txt")
    open(reg, "w").write(f"{sp['name']} {bad} test\n")
    err = provenance.registry_error(sp, reg)
    return err is not None and h in err and bad in err, err


def r8_p6_full(d):
    """P6 and P5 (C2 contract W6-71 (4): every hash of a FAIL line in full; the check quotes PROV's line): the tape
    changed without its sha256 (P6), then a manifest entry changed (P5): both hashes of each line in full."""
    s = tp.setup(d)
    ws = tp.words(s)
    ws[-3] ^= 1
    tp.put_words(s, ws)
    tp.resign(s, manifest=True, files=False)              # the manifest re-made from the files, the record not
    r6 = tp.check(s)
    old = s.rec["files"]["tape"]
    new = provenance.sha256_file(s.tape)
    ok6 = r6[0] is False and old in r6[1] and new in r6[1]
    t = tp.setup(os.path.join(d, "t"))
    txt = open(t.manifest).read()
    h = provenance.sha256_file(t.tape)
    open(t.manifest, "w").write(txt.replace(h, "2" * 64))
    r5 = tp.check(t, run_log=None)
    ok5 = r5[0] is False and h in r5[1] and "2" * 64 in r5[1]
    return ok6 and ok5, f"P6 {r6} | P5 {r5}"


def r8_a17(d):
    n = 3000
    rs = [0] * 10 + [1] * 1990 + [-1] + [1] * (n - 2001)
    p = capture.Pins(n, [0x40] * n, [0] * n, [0] * n, [0] * n, [0] * n, rs)
    R, r, err = content.reset_R(p)
    return err is not None and "rst_n is X/Z in sim cycle 2000" in err and "-1" not in err, err


def main():
    for name, fn, a in (("r1-record-field", r1_record_field, ()), ("r1-accepted", r1_accepted, ()),
                        ("r1-tool-registry-edited", r1_tool_registry_edited, ()),
                        ("r1-record-forged", r1_record_forged, ()), ("r1-record-missing", r1_record_missing, ()),
                        ("r1-manifest-header", r1_manifest_header, ()),
                        ("r2-tag-other", r2_tag, (True,)), ("r2-tag-same", r2_tag, (False,)),
                        ("r3-pins-longer", r3, ("pins",)), ("r3-probe-longer", r3, ("probe",)),
                        ("r8-e06", r8_e06, ()), ("r8-a09", r8_a09, ()), ("r8-a17", r8_a17, ()),
                        ("r8-p6-p5-full", r8_p6_full, ())):
        ok, detail = tmp(fn, *a)
        case(name, ok, detail)
    print(f"RECR4B SUMMARY pass={sum(RES)} fail={len(RES) - sum(RES)}")
    return 0 if all(RES) else 1


if __name__ == "__main__":
    sys.exit(main())
