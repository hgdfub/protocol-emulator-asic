#!/usr/bin/env python3
"""Round-2 tests of the W6-C5 provenance check (docs/plans/w6-c5/README.md §11.2-§11.5), on real records of verdict run
4 (tests/fixtures/: fixture-stream, fixture-boot and its STREAM part; chip.v ca58e9ed, staged commit 615597f0; the
capture, write log, tape, spec and BOOT container as that run wrote them). Each test builds a complete round-2 record
around the fixture files (provenance.make_record, provenance.write_manifest, a run log), shows it accepted, then edits
it the way a forger would: the tape and the pads or MISO bits that carry it rewritten together, every sha256, the
record and the manifest rewritten (helpers below, written from tape §10.2 and isa A.2.2, not from the check), so that
only the targeted item of §11.3 can see the edit; the check must refuse with that item's reason, and never raise.
The disagreement each case answers (docs/plans/w6-e5/disagreements.txt) is named in its docstring.
One PASS/FAIL line per test, then "RECPROV2 SUMMARY pass=N fail=M"; exit 1 on any failure. Every loop is bounded by
its input size. Run locally only through tools/hostguard/hostguard.sh.
Round 3 (README §12; ruling W6-56, W6-58 (4); docs/plans/w6-e7/disagreements.txt): v34_* (P20, the test name bound to
its registered spec; the fixtures' specs are the registered fixture-stream and fixture-boot specs of
test/rec/spec-registry.txt)."""
import copy
import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.dirname(HERE)
IMPL = os.environ.get("REC_IMPL", REC)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(IMPL))
import synth  # noqa: E402
import capture  # noqa: E402
import provenance  # noqa: E402
import tapedec  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
RUN = "w6c5r2-test-run"
COMMIT = "615597f02ecfd3a7a78215576c81b41e1cf71f58"
TESTS = []


def test(fn):
    TESTS.append(fn)
    return fn


def ok(cond, what):
    if not cond:
        raise AssertionError(what)


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


# ------------------------------------------------------------------------------------------------- record builder

class S:
    pass


def setup(d, which="fixture-stream"):
    """a complete round-2 record of one fixture in d/records/<test>/, a chip, a wrapper, a bench, a manifest and a
    run log; returns S with the paths and the record dict."""
    s = S()
    s.d = d
    src = os.path.join(FIX, "fixture-boot" if which.startswith("fixture-boot") else "fixture-stream")
    pre = "stream-" if which == "fixture-boot-stream" else ""
    r4 = json.load(open(os.path.join(src, pre + "run4.json")))
    s.test, s.mode = r4["test"], r4["mode"]
    s.rd = os.path.join(d, "records", s.test)
    os.makedirs(s.rd)
    shutil.copy(os.path.join(src, pre + "tape.words"), os.path.join(s.rd, "tape.words"))
    for f in ("pins.txt.gz", "frames.json", "spec.json"):
        shutil.copy(os.path.join(src, f), os.path.join(s.rd, f))
    if s.mode == "BOOT":
        shutil.copy(os.path.join(src, "boot-container.json"), os.path.join(s.rd, "boot-container.json"))
    json.dump({"driver_version": "w6c5-driver-1", "saved": {}, "marks": {}}, open(os.path.join(s.rd, "result.json"), "w"))
    with gzip.GzipFile(os.path.join(s.rd, "probe.txt.gz"), "wb", mtime=0) as z:
        z.write(b"end 0\n")
    s.chip = os.path.join(d, "chip.v")
    open(s.chip, "w").write("module protoemu_chip; endmodule\n")
    s.wrap = os.path.join(d, "wrap.v")
    open(s.wrap, "w").write("module tt_um_hgdfub_protoemu; endmodule\n")
    s.bench = os.path.join(d, "bench")
    os.makedirs(s.bench)
    open(os.path.join(s.bench, "a.py"), "w").write("x = 1\n")
    s.spec = os.path.join(s.rd, "spec.json")
    files = {k: os.path.join(s.rd, n) for k, n in (("pins", "pins.txt.gz"), ("tape", "tape.words"),
                                                   ("frames", "frames.json"), ("result", "result.json"),
                                                   ("spec", "spec.json"), ("probe", "probe.txt.gz"))}
    extra = None
    if s.mode == "BOOT":
        files["boot_container"] = os.path.join(s.rd, "boot-container.json")
        extra = {"boot_container": "boot-container.json"}
    s.rec = provenance.make_record(
        test=s.test, mode=s.mode, capture_method=r4["capture_method"], chip_v=s.chip, wrap_v=s.wrap,
        w6_commit=COMMIT, bench_dir=s.bench, driver_version="w6c5-driver-1", spec=json.load(open(s.spec)),
        config=r4["config"], cycles=r4["cycles"], design_id=r4["design_id"], files=files, tools={},
        verdict=r4["verdict"], extra=extra)
    s.prov = os.path.join(s.rd, "provenance.json")
    s.tape = os.path.join(s.rd, "tape.words")
    s.pins = os.path.join(s.rd, "pins.txt.gz")
    s.manifest = os.path.join(d, "MANIFEST.txt")
    s.log = os.path.join(d, "run.log")
    write_rec(s)
    resign(s)
    return s


def write_rec(s):
    json.dump(s.rec, open(s.prov, "w"), indent=1)


def resign(s, manifest=True, files=True):
    """a forger's consistent rewrite: every sha256 in the record from the files, then the manifest and the run log."""
    if files and isinstance(s.rec.get("files"), dict) and isinstance(s.rec.get("file_names"), dict):
        for k, n in s.rec["file_names"].items():
            p = os.path.join(s.rd, n)
            if os.path.exists(p):
                s.rec["files"][k] = sha(p)
    write_rec(s)
    if manifest:
        lines = provenance.write_manifest(s.manifest, RUN, COMMIT, s.chip, s.wrap, s.bench, os.path.join(s.d, "records"))
        with open(s.log, "w") as f:
            f.write("== W6-C5 record bench (test run log)\n" + "".join(x + "\n" for x in lines)
                    + f"bm-run: container rc=0 lock_wait_s=1 wall_s=1 image=sha256:0 name={RUN}\n")


def check(s, **kw):
    a = dict(tape=s.tape, prov=s.prov, pins=s.pins, chip=s.chip, bench=s.bench, spec=s.spec, manifest=s.manifest,
             run_log=s.log)
    a.update(kw)
    try:
        return provenance.check(a.pop("tape"), a.pop("prov"), a.pop("pins"), a.pop("chip"), a.pop("bench"), **a)
    except Exception as e:                                           # noqa: BLE001  a crash is not a refusal
        return None, f"EXCEPTION {type(e).__name__}: {e}"


def refused(s, key, **kw):
    r = check(s, **kw)
    if os.environ.get("REC_SHOW"):
        print(f"    refused? {r}")
    ok(r[0] is False and key in r[1], f"expected PROV REFUSE with '{key}', got {r}")
    return r


def accepted(s, **kw):
    r = check(s, **kw)
    ok(r[0] is True, f"expected PROV OK, got {r}")
    return r


def words(s):
    return [int(x, 16) for x in open(s.tape).read().split()]


def put_words(s, ws, container=True):
    open(s.tape, "w").write("".join(f"{x:04X}\n" for x in ws))
    if container and s.mode == "BOOT":
        c = json.load(open(os.path.join(s.rd, "boot-container.json")))
        c["words"] = list(ws)
        json.dump(c, open(os.path.join(s.rd, "boot-container.json"), "w"))


def pins_cols(s):
    p = capture.read_pins(s.pins)
    return {k: list(getattr(p, k)) for k in capture.FIELDS}


def put_pins(s, cols):
    capture.write_pins(s.pins, cols)


def reframe(s, ws):
    """the trace pads of the capture rewritten to carry ws (tape §10.2: FRAME = 1 in beat 0, beat j = bits
    [15 - jW : 16 - (j+1)W]): word i at the FRAME rise of the old word i, extra words back to back after the last."""
    cfg = s.rec["config"]
    W, k = cfg["W"], cfg["k_trace"]
    fp = cfg["frame_pads"]
    tp = {int(m): p for m, p in cfg["trace_pads"].items()}
    L = (16 // W) << k
    cols = pins_cols(s)
    uo = cols["uo"]
    w0, w1 = cfg["deframe_window"][0], cfg["deframe_window"][1] or len(uo)
    f = fp[0]
    rises = [c for c in range(w0, w1) if (uo[c] >> f) & 1 and not (uo[c - 1] >> f) & 1]
    ok(len(rises) == len(words(s)), f"reframe: {len(rises)} FRAME rises, {len(words(s))} words")
    mask = sum(1 << p for p in fp + [x for v in tp.values() for x in v])
    for c in range(w0, w1):
        uo[c] &= ~mask
    starts = []
    for i in range(len(ws)):
        starts.append(rises[i] if i < len(rises) else starts[-1] + L)
    ser = synth.serialize([(c - 1, x) for c, x in zip(starts, ws)], W, k, fp, tp, len(uo))
    for c in range(w0, w1):
        uo[c] |= ser[c]
    put_pins(s, cols)


def rdboot_rewrite(s, ws):
    """the RDBOOT frame's MISO bits (uo_out[7], held from 4 cycles before each SCK rise, isa A.2.2) rewritten to give
    ws followed by the two 0x0000 words; the word count is kept."""
    cols = pins_cols(s)
    fr = [f for f in capture.spi_frames(cols["ui"], cols["uo"]) if f["mosi"] and f["mosi"][0] == 0x03][-1]
    data = []
    for x in list(ws) + [0, 0]:
        data += [(x >> 8) & 0xFF, x & 0xFF]
    ok(4 + len(data) == len(fr["miso"]), "rdboot_rewrite keeps the word count")
    for j, byte in enumerate(data):
        for b in range(8):
            r = fr["rises"][8 * (4 + j) + b]
            v = (byte >> (7 - b)) & 1
            for c in range(r - 4, r + 1):
                cols["uo"][c] = (cols["uo"][c] & 0x7F) | (v << 7)
    put_pins(s, cols)
    p = os.path.join(s.rd, "frames.json")
    fj = json.load(open(p))
    e = [x for x in fj if x["mosi"][0] == 0x03][-1]
    e["miso"] = e["miso"][:4] + data
    json.dump(fj, open(p, "w"))


def mosi_rewrite(s, i, mosi):
    """frame i's MOSI bits (ui_in[5], set 4 cycles before each SCK rise and held to the next, isa A.2.2) and its
    frames.json entry rewritten to the bytes mosi (same length)."""
    cols = pins_cols(s)
    fr = capture.spi_frames(cols["ui"], cols["uo"])[i]
    ok(len(mosi) == len(fr["mosi"]), "mosi_rewrite keeps the length")
    bits = [(mosi[r // 8] >> (7 - r % 8)) & 1 for r in range(8 * len(mosi))]
    for q, r in enumerate(fr["rises"]):
        for c in range(r - 4, (fr["rises"][q + 1] - 4) if q + 1 < len(fr["rises"]) else fr["last"] + 1):
            cols["ui"][c] = (cols["ui"][c] & ~0x20) | (bits[q] << 5)
    put_pins(s, cols)
    p = os.path.join(s.rd, "frames.json")
    fj = json.load(open(p))
    fj[i]["mosi"] = list(mosi)
    json.dump(fj, open(p, "w"))


def decoded(s, p_boot=8):
    return tapedec.decode(words(s), p_boot=p_boot if s.mode == "BOOT" else None)[0]


def run(fn):
    d = tempfile.mkdtemp()
    try:
        fn(d)
    finally:
        shutil.rmtree(d)


# ------------------------------------------------------------------------------------------------- accepted

@test
def good_stream(d):
    """the fixture-stream record as run 4 wrote it, with its manifest and run log: PROV OK."""
    s = setup(d)
    r = accepted(s)
    ok(f"run={RUN}" in r[1] and "fixture-stream STREAM 35 words e=3147" in r[1], f"OK line: {r[1]}")
    accepted(s, run_log=None)
    accepted(s, require_pass=False)


@test
def good_boot(d):
    """the fixture-boot BOOT record (container, RDBOOT read-back): PROV OK."""
    s = setup(d, "fixture-boot")
    r = accepted(s)
    ok("fixture-boot BOOT 24 words e=611 capture=rdboot" in r[1], f"OK line: {r[1]}")


@test
def good_boot_stream(d):
    """the STREAM part of the BOOT run (spec fixture-boot, record fixture-boot-stream): PROV OK."""
    s = setup(d, "fixture-boot-stream")
    r = accepted(s)
    ok("fixture-boot-stream STREAM 31 words e=2947" in r[1], f"OK line: {r[1]}")


# ------------------------------------------------------------------------------------------------- P1, P2, P4, P8

@test
def t17_tape_not_hex(d):
    """T17: a tape word 'E00G' (files.tape and the manifest updated): P8, no traceback."""
    s = setup(d)
    text = open(s.tape).read()
    open(s.tape, "w").write(text.replace("E001", "E00G", 1))
    resign(s)
    refused(s, "tape not readable")
    text = open(s.tape).read().replace("E00G", "E001", 1)
    open(s.tape, "w").write("1FFFF\n" + text)
    resign(s)
    refused(s, "tape not readable")


@test
def r09_trace_port_on_boot(d):
    """R09: capture method trace-port on the BOOT record (deframe window null); rdboot on the STREAM record: P2."""
    s = setup(d, "fixture-boot")
    s.rec["capture_method"] = "trace-port"
    resign(s)
    refused(s, "does not fit mode BOOT")
    t = setup(os.path.join(d, "stream"))
    t.rec["capture_method"] = "rdboot"
    resign(t)
    refused(t, "does not fit mode STREAM")


@test
def r22_config_key_missing(d):
    """R22: config.W removed: P1; and every other config, cycles, files key in turn: a refusal, never an exception."""
    s = setup(d)
    del s.rec["config"]["W"]
    resign(s)
    refused(s, "malformed record")
    for sect in ("config", "cycles", "files", "file_names", "spec", "chip_v", "wrap_v"):
        base = setup(os.path.join(d, f"k-{sect}"))
        keys = list(base.rec[sect].keys())
        for k in keys:
            t = setup(os.path.join(d, f"k-{sect}-{k}"))
            del t.rec[sect][k]
            resign(t, files=False)
            r = check(t)
            ok(r[0] is False and not r[1].startswith("EXCEPTION"), f"{sect}.{k} removed: {r}")


@test
def r35_trace_on_no_pad(d):
    """R35: config.trace_pads TRACE[0] = [] (on no pad): P4, no IndexError."""
    s = setup(d)
    s.rec["config"]["trace_pads"]["0"] = []
    resign(s)
    refused(s, "malformed record")
    s.rec["config"]["trace_pads"]["0"] = [9]
    resign(s)
    refused(s, "malformed record")
    s.rec["config"]["trace_pads"]["0"] = [1]
    s.rec["config"]["frame_pads"] = []
    resign(s)
    refused(s, "malformed record")


@test
def p1_garbage_records(d):
    """P1: not JSON, a JSON list, schema w6c5-prov-1, fields of the wrong type: refused, never an exception."""
    s = setup(d)
    for text in ("{", "[]", "null", json.dumps(dict(s.rec, schema="w6c5-prov-1"))):
        open(s.prov, "w").write(text)
        refused(s, "malformed record")
    for field, val in (("config", []), ("cycles", "x"), ("files", None), ("design_id", "0"), ("test", 5),
                       ("mode", "TRACE"), ("bench_version", "abc"), ("spec", {"sha256": 1})):
        t = setup(os.path.join(d, f"g-{field}"))
        t.rec[field] = val
        resign(t)
        refused(t, "malformed record")


@test
def p4_config_not_cfg0(d):
    """P4: config k_trace 2 while REC_CFG0 0x010D says k_trace 1 (and the other fields in turn)."""
    s = setup(d)
    for key, val in (("k_trace", 2), ("W", 2), ("P_BOOT", 9), ("P_STREAM", 13)):
        t = setup(os.path.join(d, key))
        t.rec["config"][key] = val
        resign(t)
        refused(t, "REC_CFG0")
    s.rec["config"]["cfg0"] = 0x010C                     # TRACE_EN = 0
    resign(s)
    refused(s, "REC_CFG0")


# ------------------------------------------------------------------------------------------------- P3 (verdict, commit)

@test
def r28_no_commit(d):
    """R28: w6_commit removed; and not 40 hex digits: P1."""
    s = setup(d)
    del s.rec["w6_commit"]
    resign(s)
    refused(s, "malformed record")
    s.rec["w6_commit"] = "615597f0"
    resign(s)
    refused(s, "malformed record")


@test
def r29_verdict_fail(d):
    """R29: the run's own verdict FAIL: P3, with and without --require-pass."""
    s = setup(d)
    s.rec["verdict"] = "RECVERDICT FAIL fixture-stream: OP: 8 HOST_OPs on the tape, 7 issued"
    resign(s)
    refused(s, "recorded verdict")
    refused(s, "recorded verdict", require_pass=False)


@test
def r30_no_verdict(d):
    """R30: verdict removed: P1; a PASS of another test: P3."""
    s = setup(d)
    del s.rec["verdict"]
    resign(s)
    refused(s, "malformed record")
    s.rec["verdict"] = "RECVERDICT PASS uart: R = sim cycle 11"
    resign(s)
    refused(s, "recorded verdict")


# ------------------------------------------------------------------------------------------------- P5 (manifest, run log)

@test
def p5_manifest(d):
    """P5: no manifest; the record's line missing; another commit in the header; a file listed with another sha256."""
    s = setup(d)
    refused(s, "manifest", manifest=None)
    refused(s, "manifest", manifest=os.path.join(d, "nonexistent.txt"))
    lines = open(s.manifest).read().splitlines()
    m2 = os.path.join(d, "m2.txt")
    open(m2, "w").write("\n".join(x for x in lines if "fixture-stream/provenance.json" not in x) + "\n")
    refused(s, "manifest", manifest=m2, run_log=None)
    open(m2, "w").write("\n".join(x.replace(COMMIT, "0" * 40) for x in lines) + "\n")
    refused(s, "manifest", manifest=m2, run_log=None)
    open(m2, "w").write("\n".join(x for x in lines if " run " not in x) + "\n")
    refused(s, "manifest", manifest=m2, run_log=None)
    # a file of the record changed after the manifest was written (record resigned, manifest not)
    open(os.path.join(s.rd, "result.json"), "w").write("{}")
    resign(s, manifest=False)
    refused(s, "manifest")


@test
def p5_run_log(d):
    """P5 with --run-log: a manifest line not in the log; no 'bm-run: container rc=0 ... name=<run>' line."""
    s = setup(d)
    log = open(s.log).read().splitlines()
    l2 = os.path.join(d, "l2.txt")
    open(l2, "w").write("\n".join(x for x in log if "fixture-stream/tape.words" not in x) + "\n")
    refused(s, "run log", run_log=l2)
    open(l2, "w").write("\n".join(x for x in log if not x.startswith("bm-run:")) + "\n")
    refused(s, "run log", run_log=l2)
    open(l2, "w").write("\n".join(x.replace("rc=0", "rc=1") for x in log) + "\n")
    refused(s, "run log", run_log=l2)


@test
def c01_container_stale_sha(d):
    """C01: container tape_format 2, nothing rewritten: refused (manifest / sha256)."""
    s = setup(d, "fixture-boot")
    p = os.path.join(s.rd, "boot-container.json")
    c = json.load(open(p))
    c["tape_format"] = 2
    json.dump(c, open(p, "w"))
    r = check(s)
    ok(r[0] is False and ("manifest" in r[1] or "sha256" in r[1]), f"{r}")


# ------------------------------------------------------------------------------------------------- P15, P17 (container)

def container_edit(d, fn, key):
    s = setup(d, "fixture-boot")
    p = os.path.join(s.rd, "boot-container.json")
    c = json.load(open(p))
    fn(c)
    json.dump(c, open(p, "w"))
    resign(s)
    return refused(s, key)


@test
def c02_tape_format(d):
    """C02: container TAPE_FORMAT 2, sha256 updated: P15 (the decoder's only format is 1)."""
    container_edit(d, lambda c: c.update(tape_format=2), "TAPE_FORMAT")


@test
def c03_p_boot_9(d):
    """C03: container REC_CFG0 at ARM 0x10D -> 0x30D (P_BOOT 9): refused (decode with P_BOOT 9 or REC_CFG0)."""
    s = setup(d, "fixture-boot")
    p = os.path.join(s.rd, "boot-container.json")
    c = json.load(open(p))
    c["rec_cfg0_at_arm"] = 0x30D
    json.dump(c, open(p, "w"))
    resign(s)
    r = check(s)
    ok(r[0] is False and ("decode" in r[1] or "container" in r[1]), f"{r}")


@test
def c04_container_id(d):
    """C04: container design ID 0x3170A23F: P16."""
    container_edit(d, lambda c: c.update(design_id=0x3170A23F), "design ID")


@test
def c05_container_words(d):
    """C05: container words[17] AE9F -> AE9E (the tape not changed): P17."""
    def f(c):
        c["words"][17] ^= 1
    container_edit(d, f, "container")


@test
def c06_write_log_entry_missing(d):
    """C06: the WPROG entry removed from the container's write log: P17."""
    def f(c):
        c["write_log"] = [e for e in c["write_log"] if e["mosi"][0] != 0x10]
    container_edit(d, f, "container")


@test
def c07_write_log_byte(d):
    """C07: WPROG's first instruction 0x4900 -> 0x4901 in the container's write log: P17."""
    def f(c):
        e = next(e for e in c["write_log"] if e["mosi"][0] == 0x10)
        e["mosi"][3] ^= 1
    container_edit(d, f, "container")


@test
def c08_container_absent(d):
    """C08: the container file absent while the record names it: refused, no exception."""
    s = setup(d, "fixture-boot")
    os.remove(os.path.join(s.rd, "boot-container.json"))
    resign(s)
    refused(s, "container")


@test
def c09_cfg0_k2(d):
    """C09: container REC_CFG0 at ARM 0x10D -> 0x115 (k_trace 2, P_BOOT unchanged): P17 against READ 0x44."""
    container_edit(d, lambda c: c.update(rec_cfg0_at_arm=0x115), "container")


# ------------------------------------------------------------------------------------------------- P16 (design ID)

@test
def f18_design_id_edit(d):
    """F18: the RESET design ID 0x3170A23F on the tape and the trace pads, and in the record: P16 against the chip's
    READ 0x38/0x39 answer in the pin log."""
    s = setup(d)
    ws = words(s)
    ws[1], ws[2] = 0x3170, 0xA23F
    reframe(s, ws)
    put_words(s, ws)
    s.rec["design_id"] = 0x3170A23F
    resign(s)
    refused(s, "design ID")


# ------------------------------------------------------------------------------------------------- P6, P7, P10-P14, P19

@test
def f32_record_at_k2(d):
    """F32: the whole record at k_trace 2 (config k_trace and cfg0 together): P7 against the spec file."""
    s = setup(d)
    s.rec["config"]["k_trace"] = 2
    s.rec["config"]["cfg0"] = 0x0115
    resign(s)
    refused(s, "spec")


@test
def r33_test_renamed(d):
    """R33: the record's test renamed to uart (directory and manifest too): P7."""
    s = setup(d)
    new = os.path.join(d, "records", "uart")
    os.rename(s.rd, new)
    s.rd, s.prov, s.tape, s.pins, s.spec = (new, os.path.join(new, "provenance.json"), os.path.join(new, "tape.words"),
                                            os.path.join(new, "pins.txt.gz"), os.path.join(new, "spec.json"))
    s.rec["test"] = "uart"
    resign(s)
    refused(s, "spec")


@test
def f24_other_capture(d):
    """F24: another run's capture, write log and tape (fixture-boot's STREAM part) inside fixture-stream's record: P11
    (the pin log's host frames are not the frames of fixture-stream's spec)."""
    s = setup(d)
    o = setup(os.path.join(d, "other"), "fixture-boot-stream")
    for f in ("tape.words", "pins.txt.gz", "frames.json"):
        shutil.copy(os.path.join(o.rd, f), os.path.join(s.rd, f))
    s.rec["config"] = copy.deepcopy(o.rec["config"])
    s.rec["cycles"] = copy.deepcopy(o.rec["cycles"])
    resign(s)
    refused(s, "spec")


@test
def spec_file_other(d):
    """P7: the given spec file is not the record's (one word of the WPROG program changed)."""
    s = setup(d)
    sp = json.load(open(s.spec))
    st = next(x for x in sp["steps"] if x.get("kind") == "wprog")
    st["args"][2][0] ^= 1
    p = os.path.join(d, "other-spec.json")
    json.dump(sp, open(p, "w"))
    refused(s, "spec", spec=p)
    refused(s, "spec", spec=None)


@test
def frames_json_edited(d):
    """P10: frames.json with one OP removed, and with one MISO byte changed (sha256s updated): refused."""
    s = setup(d)
    p = os.path.join(s.rd, "frames.json")
    fr = json.load(open(p))
    fr[4]["ops"] = fr[4]["ops"][1:]
    json.dump(fr, open(p, "w"))
    resign(s)
    refused(s, "frames.json")
    fr = json.load(open(os.path.join(FIX, "fixture-stream", "frames.json")))
    fr[5]["miso"][3] ^= 0x10
    json.dump(fr, open(p, "w"))
    resign(s)
    refused(s, "frames.json")


@test
def r32_r_sim(d):
    """R32: cycles.R_sim 11 -> 12: P12 (R = rst_n release + 2 in the pin log)."""
    s = setup(d)
    s.rec["cycles"]["R_sim"] = 12
    resign(s)
    refused(s, "R_sim")


@test
def deframe_window_moved(d):
    """P14: the record's deframe window does not start at the spec's map frame."""
    s = setup(d)
    s.rec["config"]["deframe_window"] = [831, None]
    resign(s)
    refused(s, "window")


@test
def record_cycles(d):
    """P19: the record's cycles.e or words differ from the decoded tape's."""
    s = setup(d)
    s.rec["cycles"]["e"] = 3148
    resign(s)
    refused(s, "record cycles")
    s.rec["cycles"]["e"] = 3147
    s.rec["cycles"]["words"] = 34
    resign(s)
    refused(s, "record cycles")


# ------------------------------------------------------------------------------------------------- P15, P18 (content)

def tape_record_index(s, name, nth=0):
    t = decoded(s)
    return [j for j, c, n in t.recs if n == name][nth]


@test
def f06_op_data(d):
    """F06: a HOST_OP's data changed on the tape and the trace pads (WCFG OSEL_UO_A 0x460F -> 0x460E): P18 (OPs)."""
    s = setup(d)
    ws = words(s)
    j = tape_record_index(s, "HOST_OP")
    ok(ws[j + 1] == 0x460F, f"fixture: first HOST_OP data 0x{ws[j + 1]:04X}")
    ws[j + 1] = 0x460E
    reframe(s, ws)
    put_words(s, ws)
    resign(s)
    refused(s, "content")


@test
def f23_ops_swapped(d):
    """F23: two HOST_OPs' type/address and data swapped (the WPROG words 0 and 1), intervals kept: P18 (OPs)."""
    s = setup(d)
    ws = words(s)
    a, b = tape_record_index(s, "HOST_OP", 2), tape_record_index(s, "HOST_OP", 3)
    ws[a], ws[a + 1], ws[b], ws[b + 1] = ws[b], ws[b + 1], ws[a], ws[a + 1]
    reframe(s, ws)
    put_words(s, ws)
    resign(s)
    refused(s, "content")


@test
def f07_pin_change_moved_to_other_pin(d):
    """F07-like: the SHORT_PIN of ui_in[0] recorded as ui_in[1] (tape and pads; word count kept): P18 (M vs pads)."""
    s = setup(d)
    ws = words(s)
    j = tape_record_index(s, "SHORT_PIN")
    ok((ws[j] >> 11) & 15 == 0, "fixture: SHORT_PIN code 0")
    ws[j] = (ws[j] & ~(15 << 11)) | (1 << 11)
    reframe(s, ws)
    put_words(s, ws)
    resign(s)
    refused(s, "content")


@test
def p22_input_pad_edited(d):
    """P22: ui_in[1] set for 10 cycles inside the tape in the pin log only (an M input; sha256s updated): P18 (M)."""
    s = setup(d)
    cols = pins_cols(s)
    for c in range(2000, 2010):
        cols["ui"][c] |= 0x02
    put_pins(s, cols)
    resign(s)
    refused(s, "content")


@test
def f31_e_before_recclose(d):
    """F31: TAPE_END interval 95 -> 20 (e = 3072 = sim 3083, before the RECCLOSE frame's first cycle 3092; tape
    canonical): P18 (e)."""
    s = setup(d)
    ws = words(s)
    ok(ws[-1] == 95, f"fixture: TAPE_END interval {ws[-1]}")
    ws[-1] = 20
    reframe(s, ws)
    put_words(s, ws)
    s.rec["cycles"]["e"] = 3072
    resign(s)
    refused(s, "content")


@test
def f25_b_moved(d):
    """F25: the BOOT ARM's CNT(b) + 256 (b = sim 4418, after the ARM frame; checkpoint phase kept, their sequence
    fields + 1, so the tape stays canonical; tape, container, RDBOOT MISO and frames.json rewritten): P18."""
    s = setup(d, "fixture-boot")
    ws = words(s)
    cnt = ((ws[1] << 16) | ws[2]) + 256
    ws[1], ws[2] = cnt >> 16, cnt & 0xFFFF
    for j in [j for j, c, n in decoded(s).recs if n == "CHECKPOINT"]:
        ws[j] = (ws[j] & ~63) | (((ws[j] & 63) + 1) & 63)
    ok(tapedec.decode(ws, p_boot=8)[0].cnt0 == cnt, "the edited BOOT tape decodes")
    rdboot_rewrite(s, ws)
    put_words(s, ws)
    s.rec["cycles"]["cnt0"] = cnt
    s.rec["cycles"]["origin_sim"] += 256
    resign(s)
    refused(s, "content")


@test
def f02_overflow(d):
    """F02: OVERFLOW 10 cycles after the last pin change, then forced CHECKPOINT and TAPE_END(01, 0) (tape and pads):
    P15."""
    s = setup(d)
    ws = words(s)
    j = tape_record_index(s, "FORCED_CP")
    new = ws[:j] + [0xEC00, 10] + ws[j:j + 3] + [0xF001, 0]
    ok(tapedec.decode(new)[0].overflow is not None, "the edited tape decodes with OVERFLOW")
    reframe(s, new)
    put_words(s, new)
    resign(s)
    refused(s, "OVERFLOW")


@test
def f25_b_check_alone(d):
    """P18 b: the edit of f25_b_moved with the M, OP, MARK and e checks of content.tape_content switched off (they
    refuse it first): the ARM-frame check alone refuses b = sim 4418 (ARM frame 4096-4236)."""
    s = setup(d, "fixture-boot")
    ws = words(s)
    cnt = ((ws[1] << 16) | ws[2]) + 256
    ws[1], ws[2] = cnt >> 16, cnt & 0xFFFF
    for j in [j for j, c, n in decoded(s).recs if n == "CHECKPOINT"]:
        ws[j] = (ws[j] & ~63) | (((ws[j] & 63) + 1) & 63)
    rdboot_rewrite(s, ws)
    put_words(s, ws)
    s.rec["cycles"]["cnt0"] = cnt
    s.rec["cycles"]["origin_sim"] += 256
    resign(s)
    import content
    keep = content.tape_content
    content.tape_content = lambda *a, **k: None
    try:
        refused(s, "not inside the ARM frame")
    finally:
        content.tape_content = keep


@test
def pair_on_boot_arm(d):
    """P18 PAIR: the BOOT ARM record's pair setting 0x212 (PAIR_EN, D+ 1, D- 2; tape, container and RDBOOT MISO
    rewritten) while the only RECCFG wrote REC_CFG1 = 0."""
    s = setup(d, "fixture-boot")
    ws = words(s)
    ok(ws[0] == 0xE400, f"fixture: ARM word 0x{ws[0]:04X}")
    ws[0] = 0xE400 | 0x212
    ok(tapedec.decode(ws, p_boot=8)[0].pair0 == 0x212, "the edited BOOT tape decodes with pair 0x212")
    rdboot_rewrite(s, ws)
    put_words(s, ws)
    resign(s)
    refused(s, "PAIR")


@test
def p13_reccfg_other_cfg0(d):
    """P13: the pin log's RECCFG writes 0x011D (k_trace 3) and the spec's RECCFG step says so too, while the spec's and
    the record's cfg0 field stay 0x010D (pins, frames.json, spec and record rewritten together)."""
    s = setup(d)
    sp = json.load(open(s.spec))
    st = next(x for x in sp["steps"] if x.get("kind") == "reccfg")
    st["args"][0] = 0x011D
    json.dump(sp, open(s.spec, "w"), indent=1, sort_keys=True)
    s.rec["spec"] = {"sha256": provenance.sha256_json(sp), "spec": sp}
    mosi_rewrite(s, 3, [0x05, 0x01, 0x1D, 0x00, 0x00])
    resign(s)
    refused(s, "RECCFG")


@test
def cli_one_line(d):
    """§11.2: the command prints exactly one PROV line (exit 0 / 1) for a good and a garbage record, accepts
    --require-pass, and a missing argument is a usage error (exit 2)."""
    import contextlib
    import io
    s = setup(d)
    args = ["check", "--tape", s.tape, "--prov", s.prov, "--pins", s.pins, "--chip", s.chip, "--bench", s.bench,
            "--spec", s.spec, "--manifest", s.manifest, "--run-log", s.log, "--require-pass"]
    for text, rc, head in ((None, 0, "PROV OK fixture-stream"), ("[1, 2", 1, "PROV REFUSE malformed record")):
        if text is not None:
            open(s.prov, "w").write(text)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                got = provenance.main(args)
        except SystemExit as e:                     # argparse refused the arguments
            got = f"SystemExit {e.code}"
        lines = out.getvalue().splitlines()
        ok(got == rc and len(lines) == 1 and lines[0].startswith(head), f"rc {got}, output {lines}")
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            provenance.main(["check", "--tape", s.tape])
        ok(False, "a missing argument did not exit")
    except SystemExit as e:
        ok(e.code == 2, f"usage error exit {e.code}")


REDPROV_WANT = {"good": ("OK", ""), "encode-own": ("REFUSE", "capture method"),
                "encode-swap": ("REFUSE", "tape.words sha256"), "encode-swap-sha": ("REFUSE", "capture does not give"),
                "chip-other": ("REFUSE", "chip.v sha256"), "bench-other": ("REFUSE", "bench version"),
                "verdict-fail": ("REFUSE", "recorded verdict"), "no-manifest": ("REFUSE", "manifest: none given"),
                "id-edit": ("REFUSE", "design ID"), "spec-other": ("REFUSE", "spec:")}


@test
def redcases_prov(d):
    """the bench's red provenance cases (test/rec/redcases.py prov, run by run-bench.sh 'red: provenance' on the
    fresh fixture-stream record) on fixture-stream: one REDPROV line per case with the result and key run-bench.sh
    expects (the same table there)."""
    import contextlib
    import io
    import redcases
    s = setup(d)
    shutil.copy(s.tape, os.path.join(s.rd, "x1-encode.words"))   # X1 equals the tape on a PASS run
    resign(s)
    other = os.path.join(d, "chip-other.v")
    open(other, "w").write("module other; endmodule\n")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = redcases.main(["prov", s.rd, s.spec, s.manifest, s.chip, other, s.bench, os.path.join(d, "red")])
    got = {}
    for line in out.getvalue().splitlines():
        t = line.split(" ", 3)
        if t[0] == "REDPROV":
            got[t[1]] = (t[2], t[3] if len(t) > 3 else "")
    ok(rc == 0 and sorted(got) == sorted(REDPROV_WANT), f"rc {rc}, cases {sorted(got)}: {out.getvalue()[-300:]}")
    for k, (res, key) in REDPROV_WANT.items():
        ok(got[k][0] == res and key in got[k][1], f"{k}: {got[k]}, wanted {res} '{key}'")


REDID_WANT = {"STREAM": {"good": ("OK", ""), "tape-id": ("REFUSE", "design ID"), "pin-id": ("REFUSE", "design ID"),
                          "record-id": ("REFUSE", "design ID"), "chip-other": ("REFUSE", "chip.v sha256")},
              "BOOT": {"good": ("OK", ""), "container-id": ("REFUSE", "design ID"), "pin-id": ("REFUSE", "design ID"),
                       "record-id": ("REFUSE", "design ID"), "chip-other": ("REFUSE", "chip.v sha256")}}


def idcases(d, which):
    """test/rec/redcases.py idcases on a record (main-session note 2026-12-02, ruling W6-50 (2): the design-ID rule
    P16 for any ID, run by run-bench.sh on the P-view records): one REDID line per case with the table's result."""
    import contextlib
    import io
    import redcases
    s = setup(d, which)
    other = os.path.join(d, "chip-other.v")
    open(other, "w").write("module other; endmodule\n")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = redcases.main(["idcases", s.rd, s.spec, s.manifest, s.chip, other, s.bench, os.path.join(d, "red")])
    got = {}
    for line in out.getvalue().splitlines():
        t = line.split(" ", 3)
        if t[0] == "REDID":
            got[t[1]] = (t[2], t[3] if len(t) > 3 else "")
    want = REDID_WANT[s.mode]
    ok(rc == 0 and sorted(got) == sorted(want), f"rc {rc}, cases {sorted(got)}: {out.getvalue()[-300:]}")
    for k, (res, key) in want.items():
        ok(got[k][0] == res and key in got[k][1], f"{k}: {got[k]}, wanted {res} '{key}'")


@test
def redcases_idcases_stream(d):
    idcases(d, "fixture-stream")


@test
def redcases_idcases_boot(d):
    idcases(d, "fixture-boot")


# ------------------------------------------------------------------------------------------------- round 3: H10, H11

@test
def h10_h11_omitted_manifest_or_spec(d):
    """H10, H11 (README §11.2, round 3): --manifest or --spec omitted on the command line is a refusal, exactly one
    line PROV REFUSE with P5's / P7's reason and exit 1, as an empty value; the other arguments stay required (exit 2)."""
    import contextlib
    import io
    s = setup(d)
    base = ["check", "--tape", s.tape, "--prov", s.prov, "--pins", s.pins, "--chip", s.chip, "--bench", s.bench]
    for extra, head in ((["--spec", s.spec], "PROV REFUSE manifest: none given"),
                        (["--manifest", s.manifest], "PROV REFUSE spec: no spec file given"),
                        ([], "PROV REFUSE manifest: none given"),
                        (["--spec", s.spec, "--manifest", ""], "PROV REFUSE manifest: none given"),
                        (["--spec", "", "--manifest", s.manifest], "PROV REFUSE spec: no spec file given")):
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                got = provenance.main(base + extra)
        except SystemExit as e:                     # argparse refused the arguments
            got = f"SystemExit {e.code}"
        lines = out.getvalue().splitlines()
        ok(got == 1 and len(lines) == 1 and lines[0].startswith(head), f"{extra}: rc {got}, output {lines}")
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            provenance.main(["check", "--tape", s.tape, "--prov", s.prov, "--spec", s.spec, "--manifest", s.manifest])
        ok(False, "a missing --pins did not exit")
    except SystemExit as e:
        ok(e.code == 2, f"usage error exit {e.code}")


# ------------------------------------------------------------------------------------------------- round 3: 3b (W6-58 (4))

@test
def pins_mapping_vs_pads(d):
    """P4 (round 3, ruling W6-58 (4)): the record's pins_mapping text names other pads than its frame_pads and
    trace_pads (the W6-C2 set's case the other way round: the text says FRAME uo_out[2], the pads are uo_out[0-4]),
    or is not a mapping at all; every sha256, manifest and run log re-made."""
    s = setup(d)
    ok(s.rec["config"]["pins_mapping"] == "FRAME uo_out[0], TRACE[0-3] uo_out[1-4]", "fixture: the C5 mapping text")
    for text in ("FRAME uo_out[2], TRACE[0-3] uo_out[3-6]", "anything"):
        t = setup(os.path.join(d, text.replace(" ", "_").replace("[", "").replace("]", "").replace(",", "")))
        t.rec["config"]["pins_mapping"] = text
        resign(t)
        refused(t, "pins_mapping")


@test
def listen_pin_vs_pins(d):
    """P19 (round 3, ruling W6-58 (4)): the record's listen_pin says ui_in[4] driven (or held 1) while the pin log
    holds ui_in[4] at 0 in every cycle; every sha256, manifest and run log re-made."""
    s = setup(d)
    ok(s.rec["config"]["listen_pin"] == "ui_in[4] held 0", "fixture: listen_pin text")
    for text in ("ui_in[4] driven", "ui_in[4] held 1"):
        t = setup(os.path.join(d, text.replace(" ", "_").replace("[", "").replace("]", "")))
        t.rec["config"]["listen_pin"] = text
        resign(t)
        refused(t, "listen_pin")


# ------------------------------------------------------------------------------------------------- round 3: P20 (V34)

def rename(s, new_name, spec_edit=None):
    """a forger's consistent re-naming of the record (README §12.2; disagreement V34): directory, record test, the spec
    file's and the embedded spec's name and sha256, the verdict text; spec_edit(spec) may change the spec too; every
    sha256, the manifest and the run log re-made."""
    old = s.test
    sp = json.load(open(s.spec))
    sp["name"] = new_name
    if spec_edit:
        spec_edit(sp)
    if new_name != old:
        new = os.path.join(s.d, "records", new_name)
        os.rename(s.rd, new)
        s.rd, s.prov, s.tape, s.pins, s.spec = (new, os.path.join(new, "provenance.json"),
                                                os.path.join(new, "tape.words"), os.path.join(new, "pins.txt.gz"),
                                                os.path.join(new, "spec.json"))
    json.dump(sp, open(s.spec, "w"), indent=1, sort_keys=True)
    s.rec["test"] = new_name
    s.rec["spec"] = {"sha256": provenance.sha256_json(sp), "spec": sp}
    s.rec["verdict"] = s.rec["verdict"].replace(f"RECVERDICT PASS {old}:", f"RECVERDICT PASS {new_name}:", 1)
    resign(s)


@test
def v34_renamed_uart(d):
    """V34: fixture-stream's record renamed uart (directory, test, spec name, embedded spec, verdict; manifest and run
    log re-made; the uart spec has expect_rx, this one none): P20 against the spec registry."""
    s = setup(d)
    rename(s, "uart")
    refused(s, "registry")


@test
def v34_unregistered_name(d):
    """P20: the same record renamed to a test name the registry does not list."""
    s = setup(d)
    rename(s, "nosuch")
    refused(s, "registry")


@test
def v34_registered_name_other_spec(d):
    """P20: the name kept, the spec changed consistently (max_cycles 9000; spec file, embedded spec and its sha256):
    no other item reads max_cycles, the registry refuses it."""
    s = setup(d)
    rename(s, s.test, lambda sp: sp.update(max_cycles=9000))
    refused(s, "registry")


@test
def v34_registry_garbage(d):
    """P20 fails closed: the good record against a malformed registry file."""
    s = setup(d)
    bad = os.path.join(d, "garbage.txt")
    open(bad, "w").write("fixture-stream xyz\n")
    keep = getattr(provenance, "REGISTRY", None)
    provenance.REGISTRY = bad
    try:
        refused(s, "registry")
    finally:
        provenance.REGISTRY = keep


# ------------------------------------------------------------------------------------------------- P6 (kept from round 1)

@test
def p6_hashes(d):
    """P6: tape changed and its sha256 not updated; another chip.v; another bench."""
    s = setup(d)
    ws = words(s)
    ws[-3] ^= 1
    put_words(s, ws)
    r = check(s)
    ok(r[0] is False and ("sha256" in r[1] or "manifest" in r[1]), f"{r}")
    t = setup(os.path.join(d, "t"))
    other = os.path.join(d, "chip2.v")
    open(other, "w").write("module protoemu_chip; wire x; endmodule\n")
    refused(t, "chip", chip=other)
    open(os.path.join(t.bench, "a.py"), "w").write("x = 2\n")
    refused(t, "bench")


def main():
    npass = nfail = 0
    for fn in TESTS:
        try:
            run(fn)
            print(f"PASS {fn.__name__}")
            npass += 1
        except Exception as e:                     # noqa: BLE001  (any exception is a FAIL of that test)
            msg = str(e).splitlines()[0] if str(e) else type(e).__name__
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {msg[:300]}")
            if os.environ.get("REC_TB"):
                traceback.print_exc()
            nfail += 1
    print(f"RECPROV2 SUMMARY pass={npass} fail={nfail} impl={os.path.relpath(IMPL, REC)}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
