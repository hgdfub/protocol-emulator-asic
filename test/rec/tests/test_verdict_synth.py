#!/usr/bin/env python3
"""Offline smoke test of test/rec/verdict.py on a synthetic STREAM run (no simulator): pins, probe, frames and result
files built from the spec (tests/synth.py serializer and SPI schedule, tools/ditto/encode.py for the tape words), then
the verdict must PASS; six red variants must FAIL with the named check: an OP the host issued missing from the
tape (round 1: missing from frames.json's expected list, now variant op-frames, see below), chip_m differing in one cycle, a tape with one forced-checkpoint MISR bit flipped, a capture with one
FRAME cycle lost, a capture with one word's cycles idle on every trace pad (run 3's drop-word: the verdict raised
IndexError), a tape whose TAPE_END puts e beyond the end of the capture. A variant FAILs on its content (never an
exception, never driver/capture/R). Bounded by its input size. Run locally only through
tools/hostguard/hostguard.sh.
Round 2 (docs/plans/w6-c5/README.md §11.7): the synthetic run has a READ 0x38 frame and spec steps that produce its
frames; the expected OPs come from the pin log, so round 1's op edit (frames.json's frame without its OP) is variant
op-frames (key frames:) and op drops the OP from the tape instead (key OP:, docs/plans/w6-c5r2/raw/
local-vsynth-2-op-variant.txt); red variants frames (frames.json is not the pin log's frames), spec (a spec step that the pin log's frames do
not match), marks and saved (result.json's frame mark or saved READ value is not the pin log's), rel (R from the probe
is not the rst_n release + 2 of the pin log), id (the pin log's READ 0x38/0x39 answer is not the tape's design ID);
and the entry point verdict.py --run DIR: exactly one RECVERDICT line and no traceback for a good folder, a gzip pin
log, and folders with the probe, frames.json, result.json or spec.json missing or malformed.
Round 3 (docs/plans/w6-c5/README.md §12; ruling W6-56, disagreement V11): red variants rs-late, rs-early (the probe's
first rs_sync = 1 one cycle after / before R, nothing else changed) and rs-reset2 (rs_sync 0 for 3 cycles inside the
run) must FAIL on key R (tape L207: R is the first cycle with rst_sync deasserted). V34: with a spec registry that
registers 'synth' (and 'uart' with another spec), variant renamed (the synthetic run's spec named 'uart'),
unregistered (named 'nosuch') and registry-garbage (the green run against a malformed registry) must FAIL on key
registry. W6-58 (4): green variant pads26 (the trace on uo_out[2-6] as the W6-C2 set maps it, ui_in[4] driven) and
records-strings-c5 / records-strings-pads26: the written record's pins_mapping and listen_pin are the run's own."""
import contextlib
import gzip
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
import synth  # noqa: E402
import capture  # noqa: E402
import hostframes as hf  # noqa: E402
import verdict  # noqa: E402

enc = synth.enc
R, N, W, K = 10, 3200, 4, 1
SPEC = {"name": "synth", "mode": "STREAM", "period_ns": 20, "W": W, "k_trace": K, "cfg0": 0x010D, "cfg1": 0,
        "frame_pads": [0], "trace_pads": {"0": [1], "1": [2], "2": [3], "3": [4]}, "max_cycles": N,
        "steps": [{"op": "reset", "cycles": 8, "ui": 0x40}, {"op": "read", "ra": 0x38, "n": 2, "save": "id"},
                  {"op": "frame", "kind": "wcfg", "args": [3, 0, [0x460F, 0x0272]], "mark": "map"},
                  {"op": "frame", "kind": "wcfg", "args": [3, 5, [0]]},
                  {"op": "frame", "kind": "recclose", "mark": "recclose"}]}
# round 3 (README §12.2, V34): the spec registry the verdict is given in these tests (provenance.REGISTRY, set by
# main()): 'synth' with the sha256 of SPEC, 'uart' with another spec's; variant renamed is SPEC named 'uart',
# unregistered is SPEC named 'nosuch'
RENAMED = {"renamed": "uart", "unregistered": "nosuch"}
# round 3 (README §12.4, ruling W6-58 (4)): variant pads26 is a registered test 'synth26' with the trace port on
# uo_out[2] (FRAME) and uo_out[3-6] (TRACE[0-3]), as the W6-C2 set maps it, and ui_in[4] driven (1 in sim 1200-1299)
PADS = ([0], {0: [1], 1: [2], 2: [3], 3: [4]})
PADS26 = ([2], {0: [3], 1: [4], 2: [5], 3: [6]})
SPEC26 = dict(SPEC, name="synth26", frame_pads=PADS26[0], trace_pads={str(m): p for m, p in PADS26[1].items()})


def build(d, variant=""):
    ui = [0x40] * N
    uo = [0] * N
    frames = []
    plan = [(20, hf.read(0x38, 2), ""), (500, hf.wcfg(3, 0, [0x460F, 0x0272]), "map"), (1000, hf.wcfg(3, 5, [0]), ""),
            (2500, hf.recclose(), "recclose")]
    marks = {}
    idw = [1, 0] if variant == "id" else [0, 0]
    for first, f, mark in plan:
        ack = f.ack
        miso = [0x80, ack] + [0x5A] * (len(f.mosi) - 2)
        if f.mosi[0] == 0x02:
            miso = [0x80, ack, 0x5A] + [idw[0] >> 8, idw[0] & 0xFF, idw[1] >> 8, idw[1] & 0xFF]
        u, mi = synth.spi_pins(f.mosi, miso)
        for x in range(len(u)):
            ui[first + x] = u[x]
            uo[first + x] |= mi[x] << 7
        rises, cs_up, n = hf.schedule(8 * len(f.mosi))
        ops = [(first + c, op) for c, op in hf.expected_ops(f, miso)]
        frames.append({"i": len(frames), "name": f.name, "label": mark, "mosi": f.mosi, "miso": miso, "first": first,
                       "last": first + cs_up - 1, "end": first + n - 1, "rise_first": first + rises[0],
                       "rise_last": first + rises[-1], "ops": [[c, list(op)] for c, op in ops]})
        if mark:
            marks[mark] = len(frames) - 1
    for n in range(1000, N):
        ui[n] |= 0x01                                  # ui_in[0] = 1 from sim cycle 1000
    fp, tp = PADS26 if variant == "pads26" else PADS
    if variant == "pads26":
        for n in range(1200, 1300):
            ui[n] |= 0x10                              # ui_in[4] = 1 in sim cycles 1200-1299
    h0, h1 = frames[1]["ops"][0][0], frames[1]["ops"][1][0]
    osel = [[0] * N for _ in range(7)]
    for j, pad in enumerate(fp + [tp[m][0] for m in range(4)]):   # FRAME, TRACE[0-3]: selects 15-19
        for n in range(N):
            if n > (h0 if j < 3 else h1):
                osel[pad][n] = 15 + j
    pc0 = [(n // 7) & 0xFF for n in range(N)]
    v = [0] * N
    for n in range(R + 2, N):
        v[n] = ui[n - 2] & 0x1F
    m = list(v)
    if variant == "m":
        m[1500] ^= 0x2
    e = 2500 + 70 - R
    ops = {c - R: op for j, fr in enumerate(frames) for c, op in fr["ops"] if not (variant == "op" and j == 2)}
    rows = []
    for c in range(e):
        n = R + c
        q = (pc0[n] & 0xFF) << 23
        rows.append(enc.Row(v[n], v[n], ops.get(c), q))
    words = enc.encode(rows, 0, close=e).words
    if variant == "misr":
        words[len(words) - 3] ^= 1
    if variant == "late":
        # TAPE_END(00, interval) is the last word (tape §8.3); make e = N + 400 - R, beyond the capture (N cycles)
        # and still before the first scheduled checkpoint (4096 at P_STREAM 12)
        last = words[-1]
        words[-1] = (last & ~0x0FFF) | ((last & 0x0FFF) + (N + 400 - R - e))
    takes = synth.back_to_back(words, W, K, first_take=h1 + 5)
    tr = synth.serialize(takes, W, K, fp, tp, N)
    for n in range(N):
        uo[n] |= tr[n]
    if variant == "frame":
        uo[takes[5][0] + 1] &= ~1
    if variant == "drop":
        for c in range(takes[8][0] + 1, takes[8][0] + 1 + (16 // W) * (1 << K)):
            uo[c] &= ~0x1F
    if variant == "op-frames":
        frames[2]["ops"] = []
    if variant == "frames":
        frames[1]["miso"][3] ^= 0x10
    spec = json.loads(json.dumps(SPEC))
    if variant == "spec":
        spec["steps"][3]["args"] = [3, 6, [0]]
    if variant in RENAMED:                             # round 3, V34: the same run under another test name
        spec["name"] = RENAMED[variant]
    if variant == "pads26":
        spec = json.loads(json.dumps(SPEC26))
    rel = 9 if variant == "rel" else 8
    capture.write_pins(os.path.join(d, "pins.txt"), {"ui": ui, "uio": [0] * N, "uo": uo, "uioo": [0] * N,
                                                     "uioe": [0] * N, "rstn": [0] * rel + [1] * (N - rel)})
    # rs_sync in the probe (round 3, V11): 1 from R (tape L207: R is the first cycle with rst_sync deasserted);
    # rs-late / rs-early move its first 1 by one cycle, rs-reset2 drops it for 3 cycles inside the run
    rs_on = {"rs-late": R + 1, "rs-early": R - 1}.get(variant, R)
    with open(os.path.join(d, "probe.txt"), "w") as f:
        prev = None
        for n in range(N):
            rs = 1 if n >= rs_on and not (variant == "rs-reset2" and 2000 <= n < 2003) else 0
            cur = (rs, m[n], v[n], pc0[n], tuple(osel[j][n] for j in range(7)))
            if cur != prev:
                f.write(f"{n} rs={cur[0]:x} m={cur[1]:x} v={cur[2]:x} p0={cur[3]:x} p1=0 p2=0 "
                        + " ".join(f"o{j}={cur[4][j]:x}" for j in range(7)) + " q=0 fc=0 nwv=0 tw=0 tl=0\n")
                prev = cur
            if n % 1024 == 0:
                f.write(f"K {n} {max(n - R, 0):x}\n" if n >= R else f"K {n} 0\n")
        f.write(f"end {N}\n")
    json.dump(frames, open(os.path.join(d, "frames.json"), "w"))
    saved = {"id": [0, 1] if variant == "saved" else list(idw)}
    if variant == "marks":
        marks["map"] = 2
    json.dump({"driver_version": "synth", "saved": saved, "marks": marks, "end_cycle": N},
              open(os.path.join(d, "result.json"), "w"))
    json.dump(spec, open(os.path.join(d, "spec.json"), "w"))
    return words


class A:
    pass


def run(d):
    a = A()
    a.spec, a.run, a.pins, a.W, a.k, a.tag = os.path.join(d, "spec.json"), d, None, None, None, None
    r, tag, spec, ctx = verdict.analyse(a)
    return r.fails, r.info


def entry(argv):
    """verdict.main(argv): (exit code, stdout lines, stderr text); SystemExit (argparse) gives its code."""
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = verdict.main(argv)
    except SystemExit as e:
        rc = e.code
    except Exception as e:                                       # noqa: BLE001  a crash is not a verdict
        rc = f"EXCEPTION {type(e).__name__}: {e}"
    return rc, out.getvalue().splitlines(), err.getvalue()


def entry_cases():
    """(name, ok, detail) for the verdict.py --run DIR contract (README §11.7)."""
    res = []

    def one(name, prep, want_rc, want_head, argv_extra=()):
        d = tempfile.mkdtemp()
        try:
            build(d, "")
            tagdir = os.path.join(d, "run-folder")
            os.makedirs(tagdir)
            for f in os.listdir(d):
                if f != "run-folder":
                    shutil.move(os.path.join(d, f), os.path.join(tagdir, f))
            prep(tagdir)
            rc, lines, err = entry(["--run", tagdir] + list(argv_extra))
            vl = [x for x in lines if x.startswith("RECVERDICT")]
            good = (rc == want_rc and len(vl) == (1 if want_head else 0)
                    and (not want_head or vl[0].startswith(want_head)) and "Traceback" not in err + "".join(lines))
            res.append((name, good, f"rc={rc} verdict={vl[:1]} err={err.strip()[-120:]!r}"))
        finally:
            shutil.rmtree(d)

    def gz(t):
        with open(os.path.join(t, "pins.txt"), "rb") as f, gzip.GzipFile(os.path.join(t, "pins.txt.gz"), "wb",
                                                                           mtime=0) as z:
            shutil.copyfileobj(f, z)
        os.remove(os.path.join(t, "pins.txt"))

    def rm(name):
        return lambda t: os.remove(os.path.join(t, name))

    def bad(name, text):
        return lambda t: open(os.path.join(t, name), "w").write(text)

    one("entry-green", lambda t: None, 0, "RECVERDICT PASS synth:")
    one("entry-pins-gz", gz, 0, "RECVERDICT PASS synth:")
    one("entry-no-probe", rm("probe.txt"), 1, "RECVERDICT FAIL synth: input:")
    one("entry-bad-frames", bad("frames.json", "["), 1, "RECVERDICT FAIL synth: input:")
    one("entry-bad-probe", bad("probe.txt", "12 m=1\nK x\n"), 1, "RECVERDICT FAIL synth: input:")
    one("entry-no-result", rm("result.json"), 1, "RECVERDICT FAIL synth: driver:")
    one("entry-no-spec", rm("spec.json"), 1, "RECVERDICT FAIL run-folder: input:")
    one("entry-bad-spec", bad("spec.json", "[]"), 1, "RECVERDICT FAIL run-folder: input:")
    one("entry-records-no-chip", lambda t: None, 2, None, ("--records", "/nonexistent-records"))
    res.append(records_case())
    res.append(pin_id_case())
    res.append(records_strings_case(""))
    res.append(records_strings_case("pads26"))
    return res


def records_strings_case(variant):
    """round 3 (README §12.4, ruling W6-58 (4)): the record's config strings pins_mapping and listen_pin are written
    from the run's own pads and pins: 'FRAME uo_out[0], TRACE[0-3] uo_out[1-4]' / 'ui_in[4] held 0' for the synthetic
    run, 'FRAME uo_out[2], TRACE[0-3] uo_out[3-6]' / 'ui_in[4] driven' for variant pads26."""
    want = {"": ("FRAME uo_out[0], TRACE[0-3] uo_out[1-4]", "ui_in[4] held 0"),
            "pads26": ("FRAME uo_out[2], TRACE[0-3] uo_out[3-6]", "ui_in[4] driven")}[variant]
    name = "records-strings-" + (variant or "c5")
    d = tempfile.mkdtemp()
    try:
        run = os.path.join(d, "run")
        os.makedirs(run)
        build(run, variant)
        recs = os.path.join(d, "records")
        chip, wrap, bench = (os.path.join(d, x) for x in ("chip.v", "wrap.v", "bench"))
        open(chip, "w").write("module c; endmodule\n")
        open(wrap, "w").write("module w; endmodule\n")
        os.makedirs(bench)
        open(os.path.join(bench, "a.py"), "w").write("x = 1\n")
        rc, lines, err = entry(["--run", run, "--records", recs, "--chip", chip, "--wrap", wrap, "--bench", bench,
                                "--commit", "0123456789abcdef0123456789abcdef01234567"])
        tag = "synth26" if variant == "pads26" else "synth"
        p = os.path.join(recs, tag, "provenance.json")
        if rc != 0 or not os.path.isfile(p):
            return name, False, f"rc={rc} {[x for x in lines if x.startswith('RECVERDICT')][:1]} {err.strip()[-200:]!r}"
        cfg = json.load(open(p))["config"]
        got = (cfg.get("pins_mapping"), cfg.get("listen_pin"))
        return name, got == want, f"config strings {got}, wanted {want}"
    finally:
        shutil.rmtree(d)


def pin_id_case():
    """test/rec/redcases.py edit_pin_id (ruling W6-50 (2)): the chip's READ 0x38/0x39 answer in the pin log changed to
    0x25F40EC8 (MISO bits, frames.json and result.json's saved value edited together): RECVERDICT FAILs on ID, and
    on no host-side key (frames, spec), since those files agree with the edited pin log."""
    import redcases
    d = tempfile.mkdtemp()
    try:
        build(d, "")
        old = redcases.edit_pin_id(d, 0x25F40EC8)
        rc, lines, err = entry(["--run", d])
        v = [x for x in lines if x.startswith("RECVERDICT")]
        good = (old == 0 and rc == 1 and len(v) == 1 and " ID: RESET design ID 0x00000000" in v[0]
                and "0x25F40EC8" in v[0] and " frames:" not in v[0] and " spec:" not in v[0])
        return "entry-pin-id", good, f"old ID {old}, rc={rc} {v[:1]} {err.strip()[-200:]!r}"
    except Exception as e:                                       # noqa: BLE001  a crash is a red test
        return "entry-pin-id", False, f"EXCEPTION {type(e).__name__}: {e}"
    finally:
        shutil.rmtree(d)


def records_case():
    """§11.6: --records writes a round-2 record (files pins, tape, frames, result, spec, probe); the record directory
    is itself a run folder whose verdict is PASS; the provenance check, given a manifest of the record, gets through
    P1-P12 and refuses at P13 only, because the synthetic run has no RECCFG frame."""
    import provenance
    d = tempfile.mkdtemp()
    try:
        run = os.path.join(d, "run")
        os.makedirs(run)
        build(run, "")
        recs = os.path.join(d, "records")
        chip, wrap, bench = (os.path.join(d, x) for x in ("chip.v", "wrap.v", "bench"))
        open(chip, "w").write("module c; endmodule\n")
        open(wrap, "w").write("module w; endmodule\n")
        os.makedirs(bench)
        open(os.path.join(bench, "a.py"), "w").write("x = 1\n")
        commit = "0123456789abcdef0123456789abcdef01234567"
        rc, lines, err = entry(["--run", run, "--records", recs, "--chip", chip, "--wrap", wrap, "--bench", bench,
                                "--commit", commit])
        rd = os.path.join(recs, "synth")
        names = sorted(os.listdir(rd)) if os.path.isdir(rd) else []
        want = ["frames.json", "pins.txt.gz", "probe.txt.gz", "provenance.json", "result.json", "spec.json",
                "tape.words", "verdict.txt", "x1-encode.words"]
        if rc != 0 or names != want:
            return "entry-records", False, f"rc={rc} files {names} err={err.strip()[-200:]!r}"
        rec = json.load(open(os.path.join(rd, "provenance.json")))
        if rec.get("schema") != "w6c5-prov-2" or sorted(rec["files"]) != ["frames", "pins", "probe", "result",
                                                                           "spec", "tape"]:
            return "entry-records", False, f"record schema {rec.get('schema')} files {sorted(rec['files'])}"
        rc2, lines2, err2 = entry(["--run", rd])
        v2 = [x for x in lines2 if x.startswith("RECVERDICT")]
        if rc2 != 0 or len(v2) != 1 or not v2[0].startswith("RECVERDICT PASS synth:"):
            return "entry-records", False, f"verdict on the record directory: rc={rc2} {v2} {err2.strip()[-200:]!r}"
        man = os.path.join(d, "MANIFEST.txt")
        provenance.write_manifest(man, "synth-run", commit, chip, wrap, bench, recs)
        ok, msg = provenance.check(os.path.join(rd, "tape.words"), os.path.join(rd, "provenance.json"),
                                   os.path.join(rd, "pins.txt.gz"), chip, bench, spec=os.path.join(rd, "spec.json"),
                                   manifest=man)
        good = not ok and msg.startswith("RECCFG: no accepted RECCFG")
        return "entry-records", good, f"verdict on the record directory {v2[0][:60]}; provenance: {ok} {msg[:120]}"
    finally:
        shutil.rmtree(d)


def registries(d):
    """(good, garbage): the registry these tests give the verdict (README §12.2 format), and a malformed one."""
    import provenance
    other = dict(SPEC, name="uart", period_ns=25)
    good = os.path.join(d, "registry.txt")
    with open(good, "w") as f:
        f.write("# test registry of test_verdict_synth.py\n"
                f"synth {provenance.sha256_json(SPEC)} test:synth\n"
                f"synth26 {provenance.sha256_json(json.loads(json.dumps(SPEC26)))} test:synth26\n"
                f"uart {provenance.sha256_json(other)} test:other-spec\n")
    bad = os.path.join(d, "garbage.txt")
    with open(bad, "w") as f:
        f.write("synth not-a-sha256\n")
    return good, bad


def main():
    import provenance
    res = []
    content = ("decode:", "tape:", "M:", "OP:", "e:", "MISR:", "X1:", "ID:")
    cases = [("", None), ("op", ("OP:",)), ("op-frames", ("frames:",)), ("m", ("M:",)), ("misr", ("MISR:",)), ("frame", ("deframe:",)),
             ("drop", content), ("late", ("e:",)), ("frames", ("frames:",)), ("spec", ("spec:",)),
             ("marks", ("spec:",)), ("saved", ("spec:",)), ("rel", ("R:",)), ("id", ("ID:",)),
             ("rs-late", ("R:",)), ("rs-early", ("R:",)), ("rs-reset2", ("R:",)),
             ("renamed", ("registry:",)), ("unregistered", ("registry:",)), ("registry-garbage", ("registry:",)),
             ("pads26", None)]
    regdir = tempfile.mkdtemp()
    reg_good, reg_bad = registries(regdir)
    try:
        for variant, key in cases:
            d = tempfile.mkdtemp()
            provenance.REGISTRY = reg_bad if variant == "registry-garbage" else reg_good
            try:
                build(d, "" if variant == "registry-garbage" else variant)
                try:
                    fails, info = run(d)
                except Exception as ex:  # a crash is not a verdict
                    fails, info, good = [f"EXCEPTION {type(ex).__name__}: {ex}"], [], False
                else:
                    if key is None:
                        good = not fails
                    else:
                        good = any(f.startswith(key) for f in fails)
                res.append(good)
                print(f"{'PASS' if good else 'FAIL'} verdict-synth {variant or 'green'}: fails={fails[:3]} "
                      f"info={info[:2]}")
            finally:
                shutil.rmtree(d)
        provenance.REGISTRY = reg_good
        for name, good, detail in entry_cases():
            res.append(good)
            print(f"{'PASS' if good else 'FAIL'} verdict-synth {name}: {detail}")
    finally:
        shutil.rmtree(regdir)
    print(f"RECVSYNTH SUMMARY pass={sum(res)} fail={len(res) - sum(res)}")
    return 0 if all(res) else 1


if __name__ == "__main__":
    sys.exit(main())
