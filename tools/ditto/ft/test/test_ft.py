#!/usr/bin/env python3
"""Tests of tools/ditto/ft (freeze-test, docs/specs/tape.md 13.6), written before the tool.

Expected values come from the contract (tape.md 13.6: the canonical text "all N checkpoints match", the refusal of a
tape whose replay mismatches, the red test on substituted words) and from the tape through the independent Python
decoder test/rec/tapedec.py (N, the cycles and MISR fields of the checkpoints); never from the tool.
usage (root of a prepared tree: design ID written, the tool built; inside the HDL image):
  python3 -I tools/ditto/ft/test/test_ft.py --ft FT_CLI_EXE [--work DIR] [--keep DIR]
--work is a new directory inside the dune workspace for the generated tests (removed at the end); --keep receives
the generated files as *.txt. Lines "FTTEST ok|FAIL <name> <detail>", last "FTTEST SUMMARY ok=N fail=M exe=EXE";
exit 0 iff fail = 0.
"""
import argparse
import os
import shutil
import sys

sys.path.insert(0, "tools/ditto/ft")
import calibrate as C  # noqa: E402

ROW = "W-04.r19.9O2.3M.p25"
TA = "docs/plans/w7-a5/r3/set/%s/tape.words" % ROW
T0 = "docs/plans/w7-a3/set/%s/tape.words" % ROW
REG = "docs/plans/w7-a3/registry.txt"

ap = argparse.ArgumentParser()
ap.add_argument("--ft", required=True)
ap.add_argument("--work", default="fttest-work")
ap.add_argument("--keep", default="")
A = ap.parse_args()
if os.path.exists(A.work):
    sys.exit("test_ft.py: %s exists" % A.work)
os.makedirs(A.work)
if A.keep:
    os.makedirs(A.keep, exist_ok=True)
n_ok = n_fail = 0


def res(ok, name, detail=""):
    global n_ok, n_fail
    if ok:
        n_ok += 1
    else:
        n_fail += 1
    print("FTTEST %s %s %s" % ("ok" if ok else "FAIL", name, detail), flush=True)


def ft(tape, name, out, registry=REG):
    return C.run([A.ft, "freeze-test", tape, "--registry", registry, "--name", name, "--out", out])


def last(out, prefix="FREEZE-TEST "):
    ls = [l for l in out.split("\n") if l.startswith(prefix)]
    return ls[-1] if ls else "(no %sline)" % prefix


def tail(out, n=3):
    return " / ".join(l.strip() for l in out.strip().split("\n")[-n:])[:300]


try:
    words = C.read_words(TA)
    cps = C.checkpoints(words)
    N = len(cps)
    design_id = (words[1] << 16) | words[2]                    # tape.md 5.2: the RESET header carries the ID
    canon = "[%%expect {| all %d checkpoints match |}]" % N

    # ---- f01 the generated test: files, the canonical expected text from the checkpoint count, the tape's words
    orig = os.path.join(A.work, "orig")
    rc, out = ft(TA, "t_orig", orig)
    ml_path = os.path.join(orig, "ft_t_orig.ml")
    have = rc == 0 and os.path.isfile(os.path.join(orig, "dune")) and os.path.isfile(ml_path)
    res(have and last(out).startswith("FREEZE-TEST WROTE") and sorted(os.listdir(orig)) == ["dune", "ft_t_orig.ml"],
        "f01-writes-a-test", "rc=%d %s" % (rc, last(out)[:200]))
    ml = open(ml_path).read() if have else ""
    res(have and ml.count(canon) == 1 and ml.count("[%expect") == 1, "f02-canonical-expected-text",
        "N=%d by the independent decoder; '%s' found %d time(s)" % (N, canon, ml.count(canon)))
    res(have and C.W_BEGIN in ml and C.embedded_words(ml) == words and ("0x%08X" % design_id) in ml,
        "f03-embeds-the-tape", "%d words of the tape, design ID 0x%08X" % (len(words), design_id))
    dune_text = open(os.path.join(orig, "dune")).read() if have else ""
    res(have and "(inline_tests)" in dune_text and "ft_t_orig" in dune_text and "let%expect_test" in ml,
        "f04-is-a-dune-expect-test", "")
    if have and A.keep:
        C.keep(orig, A.keep, "orig")

    # ---- f05 green on the original; f06 the test really runs the replay (a wrong N in the expected text is red and
    #      the output shows the canonical text of the true N); f07 another design ID in the test is red
    if have:
        rc, out = C.dune_runtest(orig)
        res(rc == 0, "f05-generated-test-green", "dune runtest rc=%d %s" % (rc, "" if rc == 0 else tail(out)))
        wrong = os.path.join(A.work, "wrongn")
        C.derive(orig, "t_orig", wrong, "t_wrongn",
                 lambda m: m.replace(canon, "[%%expect {| all %d checkpoints match |}]" % (N - 1)))
        rc, out = C.dune_runtest(wrong)
        res(rc != 0 and ("all %d checkpoints match" % N) in out, "f06-wrong-count-is-red",
            "dune runtest rc=%d; output names 'all %d checkpoints match': %s" % (rc, N, ("all %d checkpoints match" % N) in out))
        wid = os.path.join(A.work, "wrongid")
        C.derive(orig, "t_orig", wid, "t_wrongid", lambda m: m.replace("0x%08X" % design_id, "0x%08X" % (design_id ^ 0x10)))
        rc, out = C.dune_runtest(wid)
        res(rc != 0 and "refused" in out, "f07-wrong-design-id-is-red", "dune runtest rc=%d %s" % (rc, tail(out, 2) if rc == 0 else ""))
    else:
        for n in ("f05-generated-test-green", "f06-wrong-count-is-red", "f07-wrong-design-id-is-red"):
            res(False, n, "no generated test")

    # ---- f08 a tape whose replay mismatches is refused and no test is written (a scheduled and the forced checkpoint)
    #      f09 the original's test with such a copy's words is red and prints that checkpoint's comparison
    for tag, j, k in (("scheduled", 3, 7), ("forced", N - 1, 29)):
        cyc, wi, misr, kind = cps[j]
        bad = C.flip_cp_bit(words, j, k)
        copy = os.path.join(A.work, "copy-%s.words" % tag)
        C.write_words(copy, bad)
        cdir = os.path.join(A.work, "copy-" + tag)
        rc, out = ft(copy, "t_copy_" + tag, cdir)
        cm = C.CMP_RE.search(out)
        shown = cm is not None and int(cm.group(1)) == j and cm.group(2) == kind and int(cm.group(3)) == cyc \
            and int(cm.group(5), 16) == misr ^ (1 << k) and int(cm.group(6), 16) == misr
        res(kind == tag and rc == 1 and last(out).startswith("FREEZE-TEST REFUSED") and not os.path.exists(cdir) and shown,
            "f08-refuses-mismatching-tape-" + tag,
            "checkpoint %d bit %d: rc=%d written=%s %s | %s" % (j, k, rc, os.path.exists(cdir), last(out)[:120],
                                                               cm.group(0) if cm else "no comparison line"))
        if have:
            sub = os.path.join(A.work, "subst-" + tag)
            C.derive(orig, "t_orig", sub, "t_subst_" + tag, lambda m: C.substitute_words(m, bad))
            rc, out = C.dune_runtest(sub)
            cms = {m.group(0) for m in C.CMP_RE.finditer(out)}
            cm = C.CMP_RE.search(out)
            res(rc != 0 and len(cms) == 1 and int(cm.group(1)) == j and int(cm.group(3)) == cyc
                and (int(cm.group(5), 16) ^ int(cm.group(6), 16)) == 1 << k, "f09-substituted-words-red-" + tag,
                "dune runtest rc=%d %s" % (rc, cm.group(0) if cm else tail(out)))
            if A.keep and tag == "scheduled":
                C.keep(sub, A.keep, "subst")
                open(os.path.join(A.keep, "runtest-subst.txt"), "w").write(out)
        else:
            res(False, "f09-substituted-words-red-" + tag, "no generated test")

    # ---- f10 refusals: nothing is written
    def refused(name, tape, lib, registry=REG, out_dir=None, want=""):
        d = out_dir or os.path.join(A.work, "ref-" + lib)
        before = sorted(os.listdir(d)) if os.path.isdir(d) else None
        rc, out = ft(tape, lib, d, registry)
        after = sorted(os.listdir(d)) if os.path.isdir(d) else None
        res(rc != 0 and before == after and "FREEZE-TEST WROTE" not in out and want in out, name,
            "rc=%d %s" % (rc, last(out)[:160]))

    reg2 = os.path.join(A.work, "registry-other.txt")
    open(reg2, "w").write("0x12345678 hw-commit=none tape-format=0x001 source=test\n")
    refused("f10-id-not-registered", TA, "t_r1", registry=reg2, want="FREEZE-TEST REFUSED")
    cut = os.path.join(A.work, "cut.words")
    C.write_words(cut, words[:-5])                              # no forced checkpoint, no TAPE_END
    refused("f10-tape-not-closed", cut, "t_r2", want="FREEZE-TEST REFUSED")
    junk = os.path.join(A.work, "junk.words")
    C.write_words(junk, [0x0000, 0x1234, 0x5678])
    refused("f10-not-a-stream-tape", junk, "t_r3", want="STREAM")
    refused("f10-missing-file", os.path.join(A.work, "nothing.words"), "t_r4", want="FREEZE-TEST REFUSED")
    boot = os.path.join(A.work, "boot.words")
    C.write_words(boot, [0xE400, 0x0000, 0x0000])               # an ARM record: a BOOT tape begins with it (tape.md 5.7)
    refused("f10-boot-tape", boot, "t_r5", want="BOOT")
    if have:
        refused("f10-output-directory-exists", TA, "t_orig", out_dir=orig, want="FREEZE-TEST REFUSED")
    else:
        res(False, "f10-output-directory-exists", "no generated test")
    refused("f10-library-name", TA, "Bad-Name", want="")

    # ---- f11 the second archival tape (T0) also freezes and is green
    d0 = os.path.join(A.work, "t0")
    rc, out = ft(T0, "t_t0", d0)
    n0 = len(C.checkpoints(C.read_words(T0)))
    ok = rc == 0 and os.path.isfile(os.path.join(d0, "ft_t_t0.ml")) and \
        open(os.path.join(d0, "ft_t_t0.ml")).read().count("[%%expect {| all %d checkpoints match |}]" % n0) == 1
    rc2, out2 = C.dune_runtest(d0) if ok else (-1, "")
    res(ok and rc2 == 0, "f11-second-tape", "freeze-test rc=%d, N=%d, dune runtest rc=%d" % (rc, n0, rc2))
finally:
    shutil.rmtree(A.work)
print("FTTEST SUMMARY ok=%d fail=%d exe=%s" % (n_ok, n_fail, A.ft))
sys.exit(0 if n_fail == 0 else 1)
