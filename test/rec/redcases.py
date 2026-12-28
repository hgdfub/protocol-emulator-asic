#!/usr/bin/env python3
"""Red-case inputs of the W6-C5 bench (docs/plans/w6-c5/README.md §8), made from a green run.

  redcases.py capture PINS SPEC RUNDIR OUTDIR
      corrupted copies of a STREAM capture (deframed from the first cycle of the run's mapping frame, as verdict.py): flip-frame.txt (FRAME pad flipped in the first cycle of word 10),
      flip-trace.txt (TRACE[2] flipped for the whole of beat 1 of words 6, 12, 18, 24), drop-word.txt (word 8's
      cycles idle on every trace pad)
  redcases.py prov RECORD_DIR SPEC MANIFEST CHIP CHIP_OTHER BENCH OUTDIR
      provenance red cases (README §11.3) on a PASS round-2 record directory (with x1-encode.words), its spec and
      its run's manifest: prints one 'REDPROV <case> OK|REFUSE <reason>' line per case: good, encode-own (an encode.py
      tape with an honest record: capture method encode.py), encode-swap (an encode.py tape, one forced-checkpoint
      MISR bit changed, put into the real record: the manifest refuses it), encode-swap-sha (the same with the
      record's tape sha256 and the manifest updated), chip-other (the real tape against another chip.v), bench-other
      (a bench directory with one file changed), verdict-fail (the record's verdict FAIL), no-manifest, id-edit (the
      record's design ID changed), spec-other (another spec file). Every edited record is a copy under OUTDIR/<case>
      with a manifest re-made over the copy (a forger's consistent edit, §11.1 (b)).
  redcases.py idcases RECORD_DIR SPEC MANIFEST CHIP CHIP_OTHER BENCH OUTDIR
      the design-ID rule (README §11.3 P16, for any design ID: ruling W6-50 (2)) on a PASS round-2 record: one
      'REDID <case> OK|REFUSE <reason>' line per case: good; STREAM: tape-id (the tape's RESET ID changed, the trace
      pads rewritten to carry it); BOOT: container-id (the container's design ID changed); both: pin-id (the chip's
      READ 0x38/0x39 answer changed in the pin log's MISO bits, frames.json and result.json; OUTDIR/pin-id/<test> is
      then a run folder for RECVERDICT), record-id (the record's design_id changed), chip-other (the record against
      another chip.v). Every edited record is a copy with its sha256s and a manifest re-made.
  redcases.py r3 RECORD_DIR MANIFEST CHIP BENCH OUTDIR
      round 3 (README §12.5) on a PASS STREAM record directory and its run's manifest: one 'REDR3 <case>
      PASS|FAIL|OK|REFUSE <line>' per case: good-verdict (RECVERDICT on the record directory), good-prov; rs-moved
      (the probe's first rs_sync = 1 one cycle later, V11: RECVERDICT); renamed-verdict, renamed-prov (the record as
      test uart: directory, spec name, embedded spec, verdict text, sha256s and manifest re-made, V34); mapping
      (config pins_mapping of another mapping), listen (config listen_pin 'ui_in[4] driven'), manifest re-made."""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import capture  # noqa: E402
import deframe  # noqa: E402
import provenance  # noqa: E402


def cols_of(p):
    return {"ui": list(p.ui), "uio": list(p.uio), "uo": list(p.uo), "uioo": list(p.uioo), "uioe": list(p.uioe),
            "rstn": list(p.rstn)}


def do_capture(pins_path, spec_path, rundir, outdir):
    spec = json.load(open(spec_path))
    p = capture.read_pins(pins_path)
    tp = {int(m): v for m, v in spec["trace_pads"].items()}
    frames = json.load(open(os.path.join(rundir, "frames.json")))
    marks = json.load(open(os.path.join(rundir, "result.json")))["marks"]
    start = frames[marks["map"]]["first"]
    r = deframe.deframe(p.uo, spec["W"], spec["k_trace"], spec["frame_pads"], tp, start=start)
    if r.errors or len(r.cycles) < 25:
        print(f"redcases: the source capture gives {len(r.cycles)} words, errors {r.errors[:1]}")
        return 2
    L = 1 << spec["k_trace"]
    wl = (16 // spec["W"]) * L
    os.makedirs(outdir, exist_ok=True)
    c = cols_of(p)
    f = r.cycles[10]
    c["uo"][f] ^= 1
    capture.write_pins(os.path.join(outdir, "flip-frame.txt"), c)
    print(f"redcases: flip-frame: uo_out[0] flipped in sim cycle {f} (word 10, 0x{r.words[10]:04X})")
    c = cols_of(p)
    for i in (6, 12, 18, 24):
        f = r.cycles[i]
        for x in range(f + L, f + 2 * L):
            c["uo"][x] ^= 1 << 3
        print(f"redcases: flip-trace: uo_out[3] (TRACE[2]) flipped in sim cycles {f + L}-{f + 2 * L - 1} (word {i}, "
              f"0x{r.words[i]:04X} -> 0x{r.words[i] ^ (1 << 10):04X})")
    capture.write_pins(os.path.join(outdir, "flip-trace.txt"), c)
    c = cols_of(p)
    f = r.cycles[8]
    for x in range(f, f + wl):
        c["uo"][x] &= ~0x1F
    capture.write_pins(os.path.join(outdir, "drop-word.txt"), c)
    print(f"redcases: drop-word: trace pads idle in sim cycles {f}-{f + wl - 1} (word 8, 0x{r.words[8]:04X})")
    return 0


def words(path):
    return provenance.read_words(path)


def put_words(path, ws):
    with open(path, "w") as f:
        f.write("".join(f"{x:04X}\n" for x in ws))


def remanifest(manifest, records, out):
    """a forger's consistent manifest of the records directory: the verdict run's header line, every file's sha256."""
    hdr, ent, hline, flines = provenance.parse_manifest(manifest)
    with open(out, "w") as f:
        f.write("".join(x + "\n" for x in [hline] + provenance.manifest_file_lines(records)))
    return out


def do_prov(rec_dir, spec, manifest, chip, chip_other, bench, outdir):
    os.makedirs(outdir, exist_ok=True)
    test = os.path.basename(os.path.normpath(rec_dir))
    names = ("tape.words", "provenance.json", "pins.txt.gz")

    def chk(d, chip_=chip, bench_=bench, spec_=spec, manifest_=manifest):
        tape, prov, pins = (os.path.join(d, x) for x in names)
        return provenance.check(tape, prov, pins, chip_, bench_, spec=spec_, manifest=manifest_)

    def show(case, res):
        print(f"REDPROV {case} {'OK' if res[0] else 'REFUSE'} {res[1]}")

    def copy(case):
        recs = os.path.join(outdir, case)
        if os.path.exists(recs):
            shutil.rmtree(recs)
        d = os.path.join(recs, test)
        shutil.copytree(rec_dir, d)
        return recs, d

    def edit(d, **kw):
        p = os.path.join(d, "provenance.json")
        rec = json.load(open(p))
        files = dict(rec["files"], **kw.pop("files", {}))
        rec.update(kw, files=files)
        json.dump(rec, open(p, "w"), indent=1)

    show("good", chk(rec_dir))
    x1 = words(os.path.join(rec_dir, "x1-encode.words"))
    # encode-own: an encode.py tape, honest record and manifest
    recs, d = copy("encode-own")
    put_words(os.path.join(d, "tape.words"), x1)
    edit(d, capture_method="encode.py", files={"tape": provenance.sha256_file(os.path.join(d, "tape.words"))})
    show("encode-own", chk(d, manifest_=remanifest(manifest, recs, os.path.join(recs, "MANIFEST.txt"))))
    # encode-swap: one MISR bit of the forced checkpoint (words len-5 .. len-3), real record and manifest
    x2 = list(x1)
    x2[len(x2) - 3] ^= 1
    recs, d = copy("encode-swap")
    put_words(os.path.join(d, "tape.words"), x2)
    show("encode-swap", chk(d))
    # encode-swap-sha: the same, record and manifest updated
    edit(d, files={"tape": provenance.sha256_file(os.path.join(d, "tape.words"))})
    show("encode-swap-sha", chk(d, manifest_=remanifest(manifest, recs, os.path.join(recs, "MANIFEST.txt"))))
    show("chip-other", chk(rec_dir, chip_=chip_other))
    b2 = os.path.join(outdir, "bench-copy")
    if os.path.exists(b2):
        shutil.rmtree(b2)
    shutil.copytree(bench, b2, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    with open(os.path.join(b2, "deframe.py"), "a") as f:
        f.write("# changed\n")
    show("bench-other", chk(rec_dir, bench_=b2))
    recs, d = copy("verdict-fail")
    edit(d, verdict=f"RECVERDICT FAIL {test}: OP: one HOST_OP missing")
    show("verdict-fail", chk(d, manifest_=remanifest(manifest, recs, os.path.join(recs, "MANIFEST.txt"))))
    show("no-manifest", chk(rec_dir, manifest_=None))
    recs, d = copy("id-edit")
    rec = json.load(open(os.path.join(d, "provenance.json")))
    edit(d, design_id=rec["design_id"] ^ 1)
    show("id-edit", chk(d, manifest_=remanifest(manifest, recs, os.path.join(recs, "MANIFEST.txt"))))
    sp = json.load(open(spec))
    sp["W"] = 2 if sp.get("W") != 2 else 4
    s2 = os.path.join(outdir, "spec-other.json")
    json.dump(sp, open(s2, "w"))
    show("spec-other", chk(rec_dir, spec_=s2))
    return 0


def pins_file(folder):
    for n in ("pins.txt", "pins.txt.gz"):
        p = os.path.join(folder, n)
        if os.path.isfile(p):
            return p
    raise FileNotFoundError(f"no pins.txt or pins.txt.gz in {folder}")


def put_miso(cols, fr, first_byte, data):
    """MISO (uo_out[7]) of frame fr from byte first_byte on: each bit held from 4 cycles before its SCK rise to the
    rise (isa A.2.2), where the capture samples it."""
    for j, byte in enumerate(data):
        for b in range(8):
            r = fr["rises"][8 * (first_byte + j) + b]
            v = (byte >> (7 - b)) & 1
            for c in range(r - 4, r + 1):
                cols["uo"][c] = (cols["uo"][c] & 0x7F) | (v << 7)


def edit_pin_id(folder, new_id, spec=None):
    """the chip's answer to the last accepted READ 0x38 of 2 words in the run folder's pin log changed to new_id, with
    frames.json (that frame's MISO and OPs) and result.json (the saved value of the spec's READ 0x38 steps) edited to
    agree; returns the old answer."""
    import content
    p = pins_file(folder)
    cols = cols_of(capture.read_pins(p))
    frs = capture.spi_frames(cols["ui"], cols["uo"])
    idx = [i for i, f in enumerate(frs) if f["mosi"][:2] == [0x02, 0x38] and len(f["mosi"]) == 7
           and len(f["miso"]) == 7 and f["miso"][1] == 0xFD]
    if not idx:
        raise ValueError("no accepted READ 0x38 of 2 words in the pin log")
    i = idx[-1]
    m = frs[i]["miso"]
    old = (m[3] << 24) | (m[4] << 16) | (m[5] << 8) | m[6]
    put_miso(cols, frs[i], 3, [(new_id >> sh) & 0xFF for sh in (24, 16, 8, 0)])
    capture.write_pins(p, cols)
    pf, err = content.pin_frames(capture.read_pins(p))
    if err:
        raise ValueError(f"the edited pin log: {err}")
    fp = os.path.join(folder, "frames.json")
    fj = json.load(open(fp))
    fj[i]["miso"], fj[i]["ops"] = pf[i]["miso"], pf[i]["ops"]
    json.dump(fj, open(fp, "w"))
    sp = json.load(open(spec or os.path.join(folder, "spec.json")))
    names = [st["save"] for st in sp["steps"] if st.get("op") == "read" and st.get("ra") == 0x38 and st.get("n") == 2]
    rp = os.path.join(folder, "result.json")
    res = json.load(open(rp))
    for n in names:
        res["saved"][n] = [new_id >> 16, new_id & 0xFFFF]
    json.dump(res, open(rp, "w"))
    return old


def retape(d, rec, ws):
    """the trace pads of the record's pin log rewritten to carry ws (tape §10.2: FRAME = 1 in beat 0, beat j = bits
    [15 - jW : 16 - (j+1)W]), word i at the FRAME rise of the old word i (same number of words)."""
    sys.path.insert(0, os.path.join(HERE, "tests"))
    import synth
    cfg = rec["config"]
    W, k, fp = cfg["W"], cfg["k_trace"], cfg["frame_pads"]
    tp = {int(m): q for m, q in cfg["trace_pads"].items()}
    p = os.path.join(d, "pins.txt.gz")
    cols = cols_of(capture.read_pins(p))
    uo = cols["uo"]
    w0, w1 = cfg["deframe_window"][0], cfg["deframe_window"][1] or len(uo)
    f = fp[0]
    rises = [c for c in range(w0, w1) if (uo[c] >> f) & 1 and not (uo[c - 1] >> f) & 1]
    if len(rises) != len(ws):
        raise ValueError(f"retape: {len(rises)} FRAME rises, {len(ws)} words")
    mask = sum(1 << q for q in fp + [x for v in tp.values() for x in v])
    ser = synth.serialize([(c - 1, x) for c, x in zip(rises, ws)], W, k, fp, tp, len(uo))
    for c in range(w0, w1):
        uo[c] = (uo[c] & ~mask) | ser[c]
    capture.write_pins(p, cols)


def rehash(d):
    """the record's file sha256s re-made from its files (a forger's consistent record)."""
    p = os.path.join(d, "provenance.json")
    rec = json.load(open(p))
    rec["files"] = {k: provenance.sha256_file(os.path.join(d, n)) for k, n in rec["file_names"].items()}
    json.dump(rec, open(p, "w"), indent=1)
    return rec


def do_idcases(rec_dir, spec, manifest, chip, chip_other, bench, outdir):
    os.makedirs(outdir, exist_ok=True)
    test = os.path.basename(os.path.normpath(rec_dir))
    rec = json.load(open(os.path.join(rec_dir, "provenance.json")))
    new = rec["design_id"] ^ 0x5A5A0F0F

    def chk(d, chip_=chip, man=None):
        return provenance.check(*(os.path.join(d, x) for x in ("tape.words", "provenance.json", "pins.txt.gz")),
                                chip_, bench, spec=spec, manifest=man or manifest)

    def show(case, res):
        print(f"REDID {case} {'OK' if res[0] else 'REFUSE'} {res[1]}")

    def copy(case):
        recs = os.path.join(outdir, case)
        if os.path.exists(recs):
            shutil.rmtree(recs)
        d = os.path.join(recs, test)
        shutil.copytree(rec_dir, d)
        return recs, d

    def forged(recs, d):
        rehash(d)
        return chk(d, man=remanifest(manifest, recs, os.path.join(recs, "MANIFEST.txt")))

    show("good", chk(rec_dir))
    if rec["mode"] == "STREAM":
        recs, d = copy("tape-id")
        ws = words(os.path.join(d, "tape.words"))
        ws[1], ws[2] = new >> 16, new & 0xFFFF
        retape(d, rec, ws)
        put_words(os.path.join(d, "tape.words"), ws)
        show("tape-id", forged(recs, d))
    else:
        recs, d = copy("container-id")
        cp = os.path.join(d, rec["boot_container"])
        cont = json.load(open(cp))
        cont["design_id"] = new
        json.dump(cont, open(cp, "w"))
        show("container-id", forged(recs, d))
    recs, d = copy("pin-id")
    edit_pin_id(d, new, os.path.join(d, "spec.json"))
    show("pin-id", forged(recs, d))
    recs, d = copy("record-id")
    p = os.path.join(d, "provenance.json")
    r2 = json.load(open(p))
    r2["design_id"] = new
    json.dump(r2, open(p, "w"), indent=1)
    show("record-id", forged(recs, d))
    show("chip-other", chk(rec_dir, chip_=chip_other))
    return 0


def verdict_line(folder):
    """(exit code, the RECVERDICT line) of verdict.py --run folder, run in this process."""
    import contextlib
    import io
    import verdict
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        rc = verdict.main(["--run", folder])
    v = [x for x in out.getvalue().splitlines() if x.startswith("RECVERDICT")]
    return rc, (v[0] if len(v) == 1 else f"{len(v)} RECVERDICT lines")


def move_rs(folder):
    """the probe's first rs_sync = 1 moved one cycle later (README §12.1, disagreement V11); returns that cycle."""
    import gzip
    p = os.path.join(folder, "probe.txt.gz")
    lines = gzip.open(p, "rt").read().splitlines()
    i = next(j for j, x in enumerate(lines) if "rs=1" in x.split()[1:])
    t = lines[i].split()
    c = int(t[0])
    rest = [kv for kv in t[1:] if kv != "rs=1"]
    lines[i:i + 1] = ([" ".join([t[0]] + rest)] if rest else []) + [f"{c + 1} rs=1"]
    with open(p, "wb") as f, gzip.GzipFile(filename="probe.txt", mode="wb", fileobj=f, mtime=0) as z:
        z.write(("\n".join(lines) + "\n").encode())
    return c


def do_r3(rec_dir, manifest, chip, bench, outdir):
    """round-3 red cases (README §12.5) on a PASS STREAM record directory of this bench: one 'REDR3 <case> <result>
    <line>' per case."""
    os.makedirs(outdir, exist_ok=True)
    test = os.path.basename(os.path.normpath(rec_dir))

    def prov(d, man):
        return provenance.check(*(os.path.join(d, x) for x in ("tape.words", "provenance.json", "pins.txt.gz")),
                                chip, bench, spec=os.path.join(d, "spec.json"), manifest=man)

    def show(case, res):
        if isinstance(res[0], bool):
            print(f"REDR3 {case} {'OK' if res[0] else 'REFUSE'} {res[1]}")
        else:
            print(f"REDR3 {case} {'PASS' if res[0] == 0 else 'FAIL'} {res[1]}")

    def copy(case, name=None):
        recs = os.path.join(outdir, case)
        if os.path.exists(recs):
            shutil.rmtree(recs)
        d = os.path.join(recs, name or test)
        shutil.copytree(rec_dir, d)
        return recs, d

    def man(recs):
        return remanifest(manifest, recs, os.path.join(recs, "MANIFEST.txt"))

    show("good-verdict", verdict_line(rec_dir))
    show("good-prov", prov(rec_dir, manifest))
    recs, d = copy("rs-moved")
    c = move_rs(d)
    print(f"redcases: rs-moved: the probe's first rs_sync = 1 moved from sim cycle {c} to {c + 1}")
    show("rs-moved", verdict_line(d))
    # V34: the record as test 'uart' (the uart spec has expect_rx, this one none): directory, spec name, record
    recs, d = copy("renamed", "uart")
    sp = json.load(open(os.path.join(d, "spec.json")))
    sp["name"] = "uart"
    with open(os.path.join(d, "spec.json"), "w") as f:
        json.dump(sp, f, indent=1, sort_keys=True)
    p = os.path.join(d, "provenance.json")
    rec = json.load(open(p))
    rec.update(test="uart", spec={"sha256": provenance.sha256_json(sp), "spec": sp},
               verdict=rec["verdict"].replace(f"RECVERDICT PASS {test}:", "RECVERDICT PASS uart:", 1))
    json.dump(rec, open(p, "w"), indent=1)
    rehash(d)
    show("renamed-verdict", verdict_line(d))
    show("renamed-prov", prov(d, man(recs)))
    for case, key, text in (("mapping", "pins_mapping", "FRAME uo_out[2], TRACE[0-3] uo_out[3-6]"),
                            ("listen", "listen_pin", "ui_in[4] driven")):
        recs, d = copy(case)
        p = os.path.join(d, "provenance.json")
        rec = json.load(open(p))
        rec["config"][key] = text
        json.dump(rec, open(p, "w"), indent=1)
        show(case, prov(d, man(recs)))
    return 0


def main(argv):
    if len(argv) == 5 and argv[0] == "capture":
        return do_capture(*argv[1:])
    if len(argv) == 8 and argv[0] == "prov":
        return do_prov(*argv[1:])
    if len(argv) == 8 and argv[0] == "idcases":
        return do_idcases(*argv[1:])
    if len(argv) == 6 and argv[0] == "r3":
        return do_r3(*argv[1:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
