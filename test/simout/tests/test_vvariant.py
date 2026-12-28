#!/usr/bin/env python3
"""Cases for test/simout/vvariant.py (G5; W9-S12 cut C, role 乙; G-CHECKS.md §5, §13). Run folders: committed records
(docs/plans/w6-c2/set/<test>: STREAM tapes closed by RECCLOSE) and the OVERFLOW and TRUNCATED rows of a folder of
cut C runs (<spec>/run/ as s12-incont.sh writes them, copied into a temporary folder): VV_RUNS, default
test/simout/tests/runs (rows 16 and 22 of bm1 run w9s12-shake-20261217233620, commit d1813c7b1; BOOT rows 24, 28
and 30 of w9s12-t3a-20261218001013, commit bdb624a9b). Planted cases edit the run's own deframed words (--words) or the spec's `end` (a temporary copy of the folder).
BOOT mode (G10d): the P view record docs/plans/w6-c5/records/pview/fixture-boot with `boot_ends`; planted BOOT tapes
through --boot-words; a PASS case may also need a text in the verdict line (the BOOT tape was checked).
VV_IMPL selects the implementation. Last line: TEST_VVARIANT pass=N fail=M impl=..."""
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
IMPL = os.environ.get("VV_IMPL", "test/simout/vvariant.py")
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
import tapedec  # noqa: E402

SETV1 = ["long", "pin_setx"]


def words_of(folder):
    p = os.path.join(folder, "tape.words")
    return [int(x, 16) for x in open(p).read().split()]


def run(folder, words=None, td=None, name="x", boot_words=None):
    cmd = [sys.executable, "-I", os.path.join(ROOT, IMPL), "--run", folder]
    for opt, ws, sfx in (("--words", words, ".words"), ("--boot-words", boot_words, ".boot.words")):
        if ws is None:
            continue
        wp = os.path.join(td, name + sfx)
        with open(wp, "w") as f:
            f.write("".join(f"{w:04X}\n" for w in ws))
        cmd += [opt, wp]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    ln = [x for x in p.stdout.splitlines() if x.startswith("RECVERDICT ")]
    return (ln[-1].split()[1] if ln else f"none(rc={p.returncode})"), p.returncode, (ln[-1] if ln else p.stderr[-300:])


def copy_with_spec(src, dst, **kw):
    shutil.copytree(src, dst)
    sp = json.load(open(os.path.join(dst, "spec.json")))
    sp.update(kw)
    json.dump(sp, open(os.path.join(dst, "spec.json"), "w"))
    return dst


def rec_index(ws, name, nth=0):
    t = tapedec.decode(ws)[0]
    hits = [j for j, c, n in t.recs if n == name]
    return hits[nth] if len(hits) > nth else None


cases = []   # (name, want, folder, words or None)


def plant_setv1(td):
    for t in SETV1:
        d = os.path.join(ROOT, "docs/plans/w6-c2/set", t)
        w = words_of(d)
        cases.append((f"{t}-good", "PASS", d, None))
        cases.append((f"{t}-words-own", "PASS", d, list(w)))
        j = rec_index(w, "SHORT_PIN", 1) or rec_index(w, "LONG_PIN", 1)
        x = list(w); x[j] ^= 0x0001
        cases.append((f"{t}-pin-interval+1", "FAIL", d, x))
        x = list(w); x[j], x[j + 1] = x[j + 1], x[j]
        cases.append((f"{t}-swap", "FAIL", d, x))
        cases.append((f"{t}-no-tape-end", "FAIL", d, w[:-2]))
        x = list(w); x[-2] |= 1
        cases.append((f"{t}-reason-1", "FAIL", d, x))
        x = list(w); x[1] ^= 0x0100
        cases.append((f"{t}-design-id", "FAIL", d, x))
        k = rec_index(w, "FORCED_CP")
        x = list(w); x[k + 2] ^= 0x8000
        cases.append((f"{t}-forced-misr", "FAIL", d, x))
        x = list(w); x[-1] += 1
        cases.append((f"{t}-e+1", "FAIL", d, x))                     # F2: e one cycle after RECCLOSE's AP
        cases.append((f"{t}-empty", "FAIL", d, []))
        cases.append((f"{t}-extra-word", "FAIL", d, w + [0xE001]))
        cases.append((f"{t}-spec-overflow", "FAIL", copy_with_spec(d, os.path.join(td, t + "-ovf"), end="OVERFLOW"),
                      None))
        cases.append((f"{t}-spec-truncated", "FAIL",
                      copy_with_spec(d, os.path.join(td, t + "-tr"), end="TRUNCATED"), None))


def plant_runs(td, runs):
    """fetched cut C runs: <runs>/<spec>/run/{spec.json,pins.txt.gz,probe.txt.gz,frames.json.gz,result.json,words/}"""
    for name in sorted(os.listdir(runs)):
        src = os.path.join(runs, name, "run")
        if not os.path.isfile(os.path.join(src, "spec.json")):
            continue
        sp = json.load(open(os.path.join(src, "spec.json")))
        if sp.get("mode") == "BOOT":
            plant_boot_run(td, name, src, sp)
            continue
        if sp.get("end") not in ("OVERFLOW", "TRUNCATED"):
            continue
        d = os.path.join(td, "run-" + name)
        os.makedirs(d)
        for f in os.listdir(src):
            p = os.path.join(src, f)
            if f.endswith(".gz") and f != "pins.txt.gz" and f != "probe.txt.gz":
                with gzip.open(p, "rb") as a, open(os.path.join(d, f[:-3]), "wb") as b:
                    b.write(a.read())
            elif os.path.isfile(p):
                shutil.copy(p, d)
        ws = []
        wd = os.path.join(src, "words")
        if os.path.isdir(wd):
            for f in sorted(os.listdir(wd), key=lambda s: int(s.split("-")[1].split(".")[0])):
                ws += [int(x, 16) for x in open(os.path.join(wd, f)).read().split()]
        cases.append((f"{name}-good", "PASS", d, None))
        cases.append((f"{name}-words-own", "PASS", d, list(ws)))
        if sp["end"] == "OVERFLOW":
            j = next(i for i in range(len(ws) - 1, -1, -1) if ws[i] >> 10 == 0b111100 or ws[i] >> 12 == 0xF and
                     (ws[i] >> 10) & 3 == 0)
            k = len(ws) - 7                                  # OVERFLOW (2) + forced CP (3) + TAPE_END (2)
            x = list(ws); x[k + 1] += 1
            cases.append((f"{name}-c_o+1", "FAIL", d, x))
            x = list(ws); x[k + 1] -= 1
            cases.append((f"{name}-c_o-1", "FAIL", d, x)) if ws[k + 1] > 1 else None
            x = list(ws[:k - 1]) + ws[k:]                     # one word of the last bundle before OVERFLOW lost
            cases.append((f"{name}-drop-before-ovf", "FAIL", d, x))
            cases.append((f"{name}-spec-recclose", "FAIL",
                          copy_with_spec(d, os.path.join(td, "rc-" + name), end="RECCLOSE"), None))
            _ = j
        else:
            # a mid-run reset with `end` RECCLOSE is the same reading as TRUNCATED; OVERFLOW is wrong for this run
            cases.append((f"{name}-spec-overflow", "FAIL",
                          copy_with_spec(d, os.path.join(td, "ov-" + name), end="OVERFLOW"), None))
            cases.append((f"{name}-only-second-tape", "FAIL", d, ws[-len(ws) // 6:]))
            j = len(ws) // 3
            x = list(ws); x[j] ^= 0x0001
            cases.append((f"{name}-flip-first-tape", "FAIL", d, x))
            x = list(ws); x[-4] ^= 0x0001
            cases.append((f"{name}-flip-second-tape", "FAIL", d, x))
            x = list(ws); x[-1] += 1                         # the second tape's TAPE_END interval: e one cycle late
            cases.append((f"{name}-e+1", "FAIL", d, x))


def copy_run(td, name, src):
    d = os.path.join(td, "run-" + name)
    os.makedirs(d)
    for f in os.listdir(src):
        p = os.path.join(src, f)
        if f.endswith(".gz") and f != "pins.txt.gz" and f != "probe.txt.gz":
            with gzip.open(p, "rb") as a, open(os.path.join(d, f[:-3]), "wb") as b:
                b.write(a.read())
        elif os.path.isfile(p):
            shutil.copy(p, d)
    return d


def plant_boot_run(td, name, src, sp):
    """a BOOT run of cut C: its BOOT tapes (words/tape-<i>.words starting with ARM, in ARM order) through
    --boot-words. F2 (丁, b1a253f65): b and e must equal the action points of the ARM and RECCLOSE frames (tape §8.5,
    §8.3), and c_o a cycle whose bundle the acceptance rule refuses (tape §9.2)."""
    d = copy_run(td, name, src)
    wd = os.path.join(src, "words")
    tapes = []
    for f in sorted(os.listdir(wd), key=lambda s: int(s.split("-")[1].split(".")[0])):
        w = [int(x, 16) for x in open(os.path.join(wd, f)).read().split()]
        if w and w[0] >> 10 == 0b111001:
            tapes.append(w)
    ends = sp["boot_ends"]
    assert len(tapes) == len(ends), f"{name}: {len(tapes)} BOOT tapes in words/, boot_ends {ends}"
    cat = lambda ts: [w for t in ts for w in t]  # noqa: E731
    cases.append((f"{name}-good", "PASS", d, None, {"needle": "boot0="}))
    cases.append((f"{name}-boot-words-own", "PASS", d, None, {"boot_words": cat(tapes), "needle": "boot0="}))
    for k, (t, end) in enumerate(zip(tapes, ends)):
        x = [list(u) for u in tapes]
        x[k][2] = (x[k][2] + 1) & 0xFFFF                 # CNT(b) + 1: b one cycle after the ARM's action point
        cases.append((f"{name}-boot{k}-b+1", "FAIL", d, None, {"boot_words": cat(x)}))
        x = [list(u) for u in tapes]
        if end == "RECCLOSE":
            x[k][-1] += 1                                # TAPE_END interval + 1: e one cycle after RECCLOSE's AP
            cases.append((f"{name}-boot{k}-e+1", "FAIL", d, None, {"boot_words": cat(x)}))
        else:
            x[k][len(t) - 7 + 1] += 1                    # OVERFLOW interval + 1: c_o one cycle late
            cases.append((f"{name}-boot{k}-c_o+1", "FAIL", d, None, {"boot_words": cat(x)}))
            if t[len(t) - 7 + 1] > 1:
                x = [list(u) for u in tapes]
                x[k][len(t) - 7 + 1] -= 1                # c_o one cycle early: a cycle whose bundle is accepted
                cases.append((f"{name}-boot{k}-c_o-1", "FAIL", d, None, {"boot_words": cat(x)}))
    cases.append((f"{name}-spec-ends-swapped", "FAIL",
                  copy_with_spec(src, os.path.join(td, "be-" + name),
                                 boot_ends=["RECCLOSE" if e == "OVERFLOW" else "OVERFLOW" for e in ends]), None, {}))


BOOT_FIX = "docs/plans/w6-c5/records/pview/fixture-boot"     # P view BOOT record: STREAM tape, then ARM, START, RDBOOT


def boot_index(ws, name, nth=0):
    t = tapedec.decode(ws, p_boot=8)[0]
    hits = [j for j, c, n in t.recs if n == name]
    return hits[nth] if len(hits) > nth else None


def plant_boot(td):
    """G10d / BOOT mode of G5: the BOOT tape read back with RDBOOT (--boot-words replaces its words)."""
    d0 = os.path.join(ROOT, BOOT_FIX)
    bw = words_of(d0)                                   # the record's tape.words is its BOOT tape (24 words)
    assert bw[0] >> 10 == 0b111001 and len(bw) == 24, "fixture-boot: tape.words is not the 24-word BOOT tape"
    d = copy_with_spec(d0, os.path.join(td, "boot"), boot_ends=["RECCLOSE"], variant=True)
    need = "boot0=RECCLOSE:24w"
    cases.append(("boot-good", "PASS", d, None, {"needle": need}))
    cases.append(("boot-words-own", "PASS", d, None, {"boot_words": list(bw), "needle": need}))
    cases.append(("boot-no-ends", "FAIL", copy_with_spec(d0, os.path.join(td, "boot-ne"), variant=True), None, {}))
    cases.append(("boot-ends-overflow", "FAIL",
                  copy_with_spec(d0, os.path.join(td, "boot-eo"), boot_ends=["OVERFLOW"], variant=True), None, {}))
    cases.append(("boot-ends-two", "FAIL",
                  copy_with_spec(d0, os.path.join(td, "boot-e2"), boot_ends=["RECCLOSE", "RECCLOSE"], variant=True),
                  None, {}))
    k = boot_index(bw, "CHECKPOINT")
    x = list(bw); x[k + 2] ^= 0x0001
    cases.append(("boot-cp-misr", "FAIL", d, None, {"boot_words": x}))
    k = boot_index(bw, "FORCED_CP")
    x = list(bw); x[k + 1] ^= 0x4000
    cases.append(("boot-forced-misr", "FAIL", d, None, {"boot_words": x}))
    k = boot_index(bw, "SHORT_PIN") or boot_index(bw, "LONG_PIN", 3)
    x = list(bw); x[k] ^= 0x0001
    cases.append(("boot-pin", "FAIL", d, None, {"boot_words": x}))
    k = boot_index(bw, "HOST_OP")
    x = list(bw); x[k + 1] ^= 0x0001                    # the OP's data word
    cases.append(("boot-op-data", "FAIL", d, None, {"boot_words": x}))
    x = list(bw); x[k + 2] ^= 0x0001                    # the record's third word
    cases.append(("boot-op-word2", "FAIL", d, None, {"boot_words": x}))
    x = list(bw); x[2] = (x[2] + 3000) & 0xFFFF
    cases.append(("boot-cnt0", "FAIL", d, None, {"boot_words": x}))
    x = list(bw); x[2] = (x[2] + 1) & 0xFFFF
    cases.append(("boot-b+1", "FAIL", d, None, {"boot_words": x}))          # F2
    x = list(bw); x[-1] += 1
    cases.append(("boot-e+1", "FAIL", d, None, {"boot_words": x}))          # F2
    x = list(bw); x[-2] |= 1
    cases.append(("boot-reason-1", "FAIL", d, None, {"boot_words": x}))
    k = boot_index(bw, "CHECKPOINT")
    cases.append(("boot-drop-cp", "FAIL", d, None, {"boot_words": bw[:k] + bw[k + 3:]}))
    cases.append(("boot-no-tape-end", "FAIL", d, None, {"boot_words": bw[:-2]}))
    cases.append(("boot-empty", "FAIL", d, None, {"boot_words": []}))


ok = bad = 0
with tempfile.TemporaryDirectory() as td:
    plant_setv1(td)
    plant_runs(td, os.environ.get("VV_RUNS") or os.path.join(ROOT, "test/simout/tests/runs"))
    plant_boot(td)
    for c in cases:
        name, want, folder, words = c[:4]
        ex = c[4] if len(c) > 4 else {}
        got, rc, line = run(folder, words, td, name, ex.get("boot_words"))
        good = got == want and rc == (0 if want == "PASS" else 1) and ex.get("needle", "") in line
        ok += good
        bad += not good
        print(f"CASE {name} want={want} got={got} rc={rc} {'ok' if good else 'WRONG'} | {line[:260]}")
print(f"TEST_VVARIANT pass={ok} fail={bad} impl={IMPL}")
sys.exit(0 if bad == 0 else 1)
