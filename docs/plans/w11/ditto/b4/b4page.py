#!/usr/bin/env python3
"""b4page.py (W11-DITTO B4): the rows of the public page for the three new chip runs, from the recorded job and the
commit that holds their predictions.

  b4page.py make --job JOBDIR --pred-commit COMMIT --ta TA.words --out DIR      (from the repository root)

JOBDIR = docs/plans/w11/ditto/b4/raw/<job> (console.txt, out/b4/{rows,runs}); COMMIT: the commit that holds
docs/plans/w11/ditto/b4/pred/, given by its full id of 40 hex digits (a shorter id is refused: 'B4PAGE REFUSED
why="--pred-commit ..."', exit 2, nothing written); TA.words: the archival recording.
Checks, one line 'B4PAGE ok|wrong <name>: ...':
  job-green      the job was staged at COMMIT and ended green on its full step list: its one 'B4RUN SUMMARY' line
                 says wrong=0 and steps=id,tools,tests,asm,plan,rtl (the list with the chip runs, step 'rtl'); the
                 console holds no 'B4CHECK' line that is not 'B4CHECK ok', as many 'B4CHECK ok' lines as the summary's
                 ok=N, and among them, once each, 'B4CHECK ok input-V:' and 'B4CHECK ok rtl-V:' for V = n1, n4, n3
                 (the chip step's own checks: the committed input, the comparison of the run). The console is the
                 console of the job the directory is named for (checker fix 2): its first line ('... run NAME,') and
                 its '=== B4RUN start ... run NAME' line name JOBDIR's own name, and every path '/work/X/' in every
                 file under JOBDIR has X = that name; a console, a log or a row of another job in the directory is
                 wrong
  ta             the file given as TA.words has the sha256 the job's console records for the recording it ran on (its
                 'sha256 <hash>  <path>/tape.words' line): another recording with the same input records is not TA
  order          COMMIT's commit time (git) is before the job's container started the chip runs
  row-V          the job's own comparison of run V (n1, n4, n3) passed, and the row file rows/V.json says that it is
                 the comparison of run V (its "name"), of this job (the replay line it records names the tape
                 '/work/<JOBDIR's name>/src/out/b4/runs/V/tape.words'), of the tape that lies in runs/V (its
                 "tape_sha256" is the sha256 of runs/V/tape.words) and with the committed prediction (its
                 "pred_sha256" is the sha256 of V.tape.words in COMMIT)
  committed-V    the tape of run V equals, word for word, V.tape.words as committed in COMMIT (read with git show,
                 not from the working tree), and the words the host read are those of the committed V.pops
  one-word       the committed operation scripts of n1 and n4 differ in one program word, at address 0x0D
  widths         what the pulse firmware of n3 must deliver, from its header and TA's input records alone: the words
                 predicted for a fast host are the widths of consecutive levels of the line (units of 2 cycles,
                 within 1), from the first falling edge; the first 8 words the chip delivered (before its 8-word
                 FIFO overran on TA's host schedule) are the first 8 of them
  red-V          a comparison that must fail does fail, in the named checks and in no other (b4tape.py compare):
                 red-n1  N1's run against TA itself as the prediction (the recording was made with LISTEN off): tape
                 red-n4  N4's run against the prediction of N1 (the program without the wrong instruction): tape, words
                 red-n3  N3's run against the words predicted for a host that pops at once (n3-fast.pops): pops, words
Writes DIR/page-table.md (the table of the three runs, then the three red rows for the page's table of red checks),
DIR/red-V.txt (the comparison's own lines) and DIR/summary.txt. The line before the last of the output and of
summary.txt, 'B4PAGE wrote page-table.md sha256=<64 hex digits>', ties the table to this summary (d3/pagecheck.py
compares it with the file). Last line 'B4PAGE SUMMARY job=... prediction_commit=...
prediction_time=... rtl_start=... rows=3 pass=P red=3 red_ok=K checks=N ok=K wrong=M verdict=PASS|FAIL'; exit 0 iff PASS.
Nothing is written under the repository (after B9, A1, 2026-12-23): the bytecode cache is switched off before
test/rec/tapedec.py is imported, b4tape.py is started with -I -B, git is asked with GIT_OPTIONAL_LOCKS=0."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
PRED = "docs/plans/w11/ditto/b4/pred"
STEPS = "id,tools,tests,asm,plan,rtl"            # the job's full step list; 'rtl' is the step of the chip runs
RUNS = (("n1", "N1", "LISTEN high"),
        ("n4", "N4", "LISTEN high; one wrong instruction"),
        ("n3", "N3", "LISTEN high; pulse-capture firmware"))


def rd(p):
    with open(p) as f:
        return f.read()


def git(*args):
    p = subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    if p.returncode != 0:
        raise RuntimeError("git %s: %s" % (" ".join(args[:2]), p.stderr.strip()[:200]))
    return p.stdout


def pops_words(text):
    """ditto_dx pops: K CYCLE CORE COUNT WORD STATUS -> the words of the pops with status ok"""
    out = []
    for line in text.splitlines():
        t = line.split()
        if t and not t[0].startswith("#") and t[5] == "ok":
            out.append(int(t[4], 16))
    return out


def widths(changes, words):
    """changes: [(cycle, level)] of the line; words: the firmware's counts. fw/pulse_capture/pulse_capture.s: one word
    per level from the first falling edge on, the width in units of 2 cycles, within 1 count.
    -> (ok, levels checked, text)"""
    k = next((i for i, (c, v) in enumerate(changes) if v == 0 and i > 0), None)
    if k is None or not words:
        return False, 0, "no falling edge or no word"
    lev = [changes[i + 1][0] - changes[i][0] for i in range(k, len(changes) - 1)]
    if len(words) > len(lev):
        return False, 0, "%d words for %d complete levels" % (len(words), len(lev))
    bad = [(i, w, lev[i]) for i, w in enumerate(words) if abs(2 * w - lev[i]) > 2]
    if bad:
        return False, len(words), "word %d is %d, the level is %d cycles" % bad[0]
    return True, len(words), "shortest level %d cycles" % min(lev[:len(words)])


def line_changes(ta_words_path, bit=3):
    """the changes of one synchronized input (M index) in a tape's input records: [(cycle, level)]"""
    sys.dont_write_bytecode = True     # nothing is written under the tree that is read (after B9, A1)
    sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
    import tapedec
    t = tapedec.decode([int(x, 16) for x in rd(ta_words_path).split()])[0]
    out, prev = [], None
    for c, m in t.pins:
        v = (m >> bit) & 1
        if v != prev:
            out.append((c, v))
        prev = v
    return out


def utc(t):
    return t.strip().replace("+00:00", "Z")


def make(a):
    res, lines = [], []

    def chk(name, ok, text):
        res.append(bool(ok))
        lines.append("B4PAGE %s %s: %s" % ("ok" if ok else "wrong", name, text))

    job = a.job.rstrip("/")
    console = rd(os.path.join(job, "console.txt"))
    os.makedirs(a.out, exist_ok=True)
    ms = re.findall(r"^B4RUN SUMMARY ok=(\d+) wrong=(\d+) steps=(\S+) commit=([0-9a-f]{40})", console, re.M)
    m = ms[0] if len(ms) == 1 else None
    st = re.search(r"^# staged commit ([0-9a-f]{40}) ", console, re.M)
    b = re.search(r"^=== B4RUN start (\S+) commit ([0-9a-f]{40}) ", console, re.M)
    cl = re.findall(r"^B4CHECK (\S+) ([^:\s]+)", console, re.M)
    not_ok = [n for s, n in cl if s != "ok"]
    oks = [n for s, n in cl if s == "ok"]
    chip = [n for n in ["%s-%s" % (k, v) for v, _l, _w in RUNS for k in ("input", "rtl")] if oks.count(n) != 1]
    jobname = os.path.basename(os.path.abspath(job))
    first = re.search(r" run (\S+?), ", console.split("\n", 1)[0])
    started = re.findall(r"^=== B4RUN start \S+ commit [0-9a-f]{40} run (\S+) ", console, re.M)
    said = {first.group(1) if first else "(no name in the first line)"} | set(started or ["(no start line)"])
    for base, _dirs, files in os.walk(job):
        for fn in files:
            try:
                with open(os.path.join(base, fn), "rb") as fh:
                    said |= {x.decode("utf-8", "replace") for x in re.findall(rb"/work/([^/\s]+)/", fh.read())}
            except OSError:
                pass
    said = sorted(said)
    chk("job-green", m is not None and m[1] == "0" and m[2] == STEPS and st is not None and b is not None
        and m[3] == st.group(1) == b.group(2) == a.pred_commit and not not_ok and len(oks) == int(m[0]) and not chip
        and said == [jobname] and len(started) == 1,
        "%s; staged at %s; B4CHECK lines: %d ok, not ok: %s; checks of the chip step missing or not once: %s; the console is that of %s"
        % ("B4RUN SUMMARY ok=%s wrong=%s steps=%s (the full list is %s)" % (m[0], m[1], m[2], STEPS) if m else "%d B4RUN SUMMARY lines" % len(ms),
           st.group(1)[:9] if st else "?", len(oks), not_ok or "none", chip or "none",
           "this job" if said == [jobname] and len(started) == 1 else "%s, NOT of %s alone" % (", ".join(said), jobname)))
    sha = re.findall(r"^sha256 ([0-9a-f]{64})  \S*/tape\.words$", console, re.M)
    with open(a.ta, "rb") as f:
        ta_sha = hashlib.sha256(f.read()).hexdigest()
    chk("ta", len(sha) == 1 and sha[0] == ta_sha, "the recording given as TA has sha256 %s; the job ran on %s"
        % (ta_sha[:16], sha[0][:16] if len(sha) == 1 else "%d recordings named in its console" % len(sha)))
    t_pred = utc(git("log", "-1", "--format=%cI", a.pred_commit))
    t_rtl = b.group(1) if b else "?"
    chk("order", b is not None and t_pred < t_rtl,
        "the predictions were committed in %s at %s; the job's container started at %s" % (a.pred_commit[:9], t_pred, t_rtl))
    tmp = tempfile.mkdtemp(prefix="b4page-")
    committed = {}
    for name in ("n1.tape.words", "n1.pops", "n4.tape.words", "n4.pops", "n3.tape.words", "n3.pops", "n3-fast.pops", "n1.ops", "n4.ops"):
        committed[name] = git("show", "%s:%s/%s" % (a.pred_commit, PRED, name))
        with open(os.path.join(tmp, name), "w") as f:
            f.write(committed[name])
    table = ["| | Changed against TA | Predicted tape against the chip's | Host words as predicted |", "|---|---|---|---|"]
    npass = 0
    for v, label, what in RUNS:
        row = json.loads(rd(os.path.join(job, "out", "b4", "rows", v + ".json")))
        with open(os.path.join(job, "out", "b4", "runs", v, "tape.words"), "rb") as f:
            run_sha = hashlib.sha256(f.read()).hexdigest()
        own = []
        if row.get("name") != v:
            own.append("rows/%s.json says it is the comparison of run %s" % (v, row.get("name")))
        if "tape=/work/%s/src/out/b4/runs/%s/tape.words " % (jobname, v) not in str(row.get("r1")) + " ":
            own.append("its replay line does not name the tape of run %s of this job" % v)
        if row.get("tape_sha256") != run_sha:
            own.append("its tape_sha256 is not the sha256 of runs/%s/tape.words" % v)
        if row.get("pred_sha256") != hashlib.sha256(committed[v + ".tape.words"].encode()).hexdigest():
            own.append("its pred_sha256 is not the sha256 of the committed %s.tape.words" % v)
        ok_row = row["verdict"] == "PASS" and row["tape_equal"] and row["words_equal"] and not own
        chk("row-" + v, ok_row, "the job's comparison of %s: verdict %s%s" % (v, row["verdict"], "".join("; " + x for x in own)))
        want = committed[v + ".tape.words"].split()
        got = rd(os.path.join(job, "out", "b4", "runs", v, "tape.words")).split()
        host = json.loads(rd(os.path.join(job, "out", "b4", "runs", v, "host.json")))
        pw = pops_words(committed[v + ".pops"])
        same_tape = [x.upper() for x in want] == [x.upper() for x in got]
        same_words = host["rx_words"] == pw
        chk("committed-" + v, same_tape and same_words,
            "the run's tape (%d words) %s the tape committed in %s (%d words); the host read %d words, %s the %d committed"
            % (len(got), "equals" if same_tape else "is NOT", a.pred_commit[:9], len(want), len(host["rx_words"]),
               "equal to" if same_words else "NOT", len(pw)))
        good = ok_row and same_tape and same_words
        npass += good
        table.append("| %s | %s | %s | %s |" % (
            label, what,
            "equal, %d of %d words" % (len(got), len(want)) if same_tape and row["tape_sha256"] == row["pred_sha256"]
            else "**differs from the chip's**",
            "%d of %d" % (len(host["rx_words"]), len(pw)) if same_words else "**not as predicted**"))
    d = [(x, y) for x, y in zip(committed["n1.ops"].splitlines(), committed["n4.ops"].splitlines()) if x != y]
    one = (len(d) == 1 and len(committed["n1.ops"].splitlines()) == len(committed["n4.ops"].splitlines())
           and d[0][0].split()[:4] == d[0][1].split()[:4] and d[0][0].split()[2:4] == ["0", "0x00D"])
    chk("one-word", one, "the operation scripts of n1 and n4 differ in %d line%s%s"
        % (len(d), "" if len(d) == 1 else "s", ": %s | %s" % d[0] if d else ""))
    fast = pops_words(committed["n3-fast.pops"])
    ch = line_changes(a.ta)
    okw, nw, tw = widths(ch, fast)
    rx3 = json.loads(rd(os.path.join(job, "out", "b4", "runs", "n3", "host.json")))["rx_words"]
    first8 = rx3[:8] == fast[:8] and len(rx3) >= 8
    lev = [ch[i + 1][0] - ch[i][0] for i in range(1, len(ch) - 1)]
    chk("widths", okw and first8,
        "the %d words predicted for a fast host are the widths of %d consecutive levels of the line in TA's input records (units of 2 "
        "cycles, within 1); the shortest level is %d cycles; the first 8 words the chip delivered are the first 8 of them"
        % (len(fast), nw, min(lev)) if okw and first8 else "%s; first 8 words of the chip %s" % (tw, "equal" if first8 else "NOT equal"))
    # red checks: the real comparison tool on wrong pairs
    reds = (("n1", "R4", "N1's run against TA itself as prediction", a.ta, "n1.pops", "n1", {"tape"}),
            ("n4", "R5", "N4's run against N1's prediction", os.path.join(tmp, "n1.tape.words"), "n1.pops", "n4", {"tape", "words"}),
            ("n3", "R6", "N3's run against fast-host words", os.path.join(tmp, "n3.tape.words"), "n3-fast.pops", "n3",
             {"pops", "words"}))
    red_ok = 0
    for v, label, what, pred, pops, run, want_wrong in reds:
        p = subprocess.run([sys.executable, "-I", "-B", os.path.join(HERE, "b4tape.py"), "compare", "--name", "red-" + v, "--pred", pred,
                            "--pred-pops", os.path.join(tmp, pops), "--run", os.path.join(job, "out", "b4", "runs", run),
                            "--ta", a.ta, "--listen", "1"], capture_output=True, text=True, cwd=ROOT)
        out = p.stdout + p.stderr
        with open(os.path.join(a.out, "red-%s.txt" % v), "w") as f:
            f.write("# %s: %s (must fail in: %s)\n%s" % (label, what, ", ".join(sorted(want_wrong)), out.replace(ROOT, "<repo>").replace(tmp, "<committed>")))
        wrong = set(re.findall(r"^B4CMP wrong (\w+):", out, re.M))
        ok = p.returncode == 1 and wrong == want_wrong
        text = "the comparison did not fail as required"
        if ok:
            t = re.search(r"^B4CMP wrong tape: predicted (\d+) words, the run (\d+); first differing word (\d+): predicted (\S+), the run (\S+)$", out, re.M)
            w = re.search(r"^B4CMP wrong words: the host received (\d+) words, (\d+) predicted; first difference at word (\d+):", out, re.M)
            if v == "n1" and t:
                text = "tape differs at word %s" % t.group(3)
            elif v == "n4" and t and w:
                pw = pops_words(committed["n1.pops"])
                rx = json.loads(rd(os.path.join(job, "out", "b4", "runs", "n4", "host.json")))["rx_words"]
                eq = sum(1 for x, y in zip(pw, rx) if x == y)
                text = "tape differs at word %s; %d of %d host words equal" % (t.group(3), eq, len(pw))
            elif v == "n3" and w:
                text = "%s words read, %s predicted" % w.group(1, 2)
            else:
                ok = False
        red_ok += ok
        chk("red-" + v, ok, "%s: rc=%d, failed checks %s, required %s" % (what, p.returncode, sorted(wrong), sorted(want_wrong)))
        table.append("| %s | %s | %s | %s |" % (label, what, text if ok else "**" + text + "**", "red, as required" if ok else "**NOT red**"))
    page_table = "\n".join(table[:2 + len(RUNS)]) + "\n\n" + "\n".join(table[2 + len(RUNS):]) + "\n"
    with open(os.path.join(a.out, "page-table.md"), "w") as f:
        f.write(page_table)
    lines.append("B4PAGE wrote page-table.md sha256=%s" % hashlib.sha256(page_table.encode()).hexdigest())
    wrong = res.count(False)
    last = ("B4PAGE SUMMARY job=%s prediction_commit=%s prediction_time=%s rtl_start=%s rows=%d pass=%d red=%d red_ok=%d checks=%d ok=%d "
            "wrong=%d verdict=%s" % (os.path.basename(job), a.pred_commit, t_pred, t_rtl, len(RUNS), npass, len(reds), red_ok, len(res),
                                     len(res) - wrong, wrong, "PASS" if wrong == 0 else "FAIL"))
    with open(os.path.join(a.out, "summary.txt"), "w") as f:
        f.write("\n".join(lines) + "\n" + last + "\n")
    print("\n".join(lines))
    print(last)
    return 0 if wrong == 0 else 1


def main(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--job", required=True)
    m.add_argument("--pred-commit", required=True)
    m.add_argument("--ta", required=True)
    m.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{40}", a.pred_commit):
        print('B4PAGE REFUSED why="--pred-commit must be the full commit id, 40 hex digits (the job\'s console and the summary line carry '
              'the full id); got %d characters: %s"' % (len(a.pred_commit), a.pred_commit[:60]))
        return 2
    try:
        return make(a)
    except (OSError, RuntimeError, KeyError, ValueError) as e:
        print('B4PAGE REFUSED why="%s"' % str(e).replace('"', "'")[:300])
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
