#!/usr/bin/env python3
"""pagecheck.py (W11-DITTO B3): docs/public/demo-decode-many.md against the recorded run it names.

usage: pagecheck.py RUNDIR [PAGE] [--b4 PAGEDIR] [--bind BINDFILE]
       (from any working directory; PAGE is docs/public/demo-decode-many.md of the current directory unless given)
RUNDIR = docs/plans/w11/ditto/d3/raw/<run> (console.txt, out/d3/demo, out/d3/reader)
PAGEDIR = docs/plans/w11/ditto/b4/page (page-table.md, summary.txt: written by b4/b4page.py from the job of the new
chip runs and the commit that holds their predictions)
BINDFILE = docs/plans/w11/ditto/d3/page-bind.txt unless given: values, phrases, names and commands (the rules are the
description of docs/plans/w11/ditto/pagebind.py). HTML comments of the page are not visible text.

Checks, one line 'PAGECHECK ok|wrong <name>: ...' (fix 1 and fix 2, 2026-12-22: fail-closed; what is not held to the
run is wrong, and a check does not say ok for a record that is missing, cut, of another run or at odds with itself):
  run-green       console.txt holds one 'D3RUN SUMMARY' line; it says wrong=0 and steps=id,build,r1,offline,red,green,
                  demo,reader (the full step list); no 'D3CHECK' line of the console is other than 'D3CHECK ok', there are
                  as many of those as the summary's ok=N, and among them, once each, 'D3CHECK ok demo:' and
                  'D3CHECK ok reader:'
  demo-pass       out/d3/demo/claims.txt ends 'D3 SUMMARY claims=N ok=N wrong=0 verdict=PASS', has N lines 'D3CLAIM ok'
                  and no other 'D3CLAIM' line; out/d3/demo-console.txt is there and its last 'D3 SUMMARY' line is the
                  same line. The table and the claims are the judge's own (fix 2): d3table.py beside this checker,
                  run again on a copy of out/d3/demo, writes the same table.md and the same claims.txt, byte for
                  byte (a table or a claims file of another run, or cut, or changed by hand, is wrong). The
                  recordings are the ones the run read: the sha256 that claim p1.tape gives for TA's file and claim
                  p2.tape for TB's file are those of docs/plans/w7-a5/r3/set/W-04.r19.9O2.3M.p25/tape.words and
                  docs/plans/w9/q28r/r3set/W-04.r19.9O2.3M.p25/tape.words in the checked tree, and both are the files
                  as committed (a recording changed after the run is wrong)
  reader-pass     the same of out/d3/reader/claims.txt, out/d3/reader/table.md and out/d3/reader-console.txt, with
                  the summary line of the demo
  names-run       the visible text names the run (a word bound to run.name, the name of RUNDIR, see 'counts'), and no
                  path 'd3/raw/<other>' stands anywhere in the page, comments included. The record says the same
                  (fix 2): the first line of console.txt ('... run NAME,') and its one '=== D3RUN start ... run NAME'
                  line name RUNDIR's own name, and every path '/work/X/' in every file under RUNDIR (.gz files
                  unpacked) has X = that name (a console, a claims file or a log of another run is wrong)
  tables          every line of the page file belongs to one class (fenced line, comment line, table row, heading,
                  prose: the rules are the description of pagebind.py). The table rows of the page (every line whose
                  first non-blank character is "|", as it stands in the file, leading blanks included) are the rows
                  of the run's out/d3/demo/table.md, each once, in order, and no other row. With --b4: the rows of
                  the run's table.md and the rows of PAGEDIR/page-table.md, each set unchanged and in its order, and
                  no other row. Without --b4 a page that holds such rows fails here. A comment that holds "|", a
                  fence marker or a digit of any script is wrong (a row in a comment is not a row of the page and
                  is not allowed to stay there); a comment that shares a line with other text, or a comment or a
                  fenced block left open, is wrong; a line of text that holds "|" anywhere, or that is not blank
                  and stands directly after a table row, is wrong (markdown may read it as a row)
  b4-green        (--b4) PAGEDIR/summary.txt ends with a 'B4PAGE SUMMARY ... verdict=PASS' line in which every run
                  passed, every red check was red and no check was wrong, and it is the summary of the full list of
                  b4page.py's checks: one 'B4PAGE ok <name>:' line for each of job-green, ta, order, one-word, widths
                  and row-V, committed-V, red-V (V = n1, n4, n3), no 'B4PAGE wrong' line, checks=14; and its line
                  'B4PAGE wrote page-table.md sha256=...' gives the sha256 of PAGEDIR/page-table.md as it lies there
                  (a table and a summary of two different makes are wrong); and PAGEDIR is what the maker writes
                  from the recorded job: b4page.py beside this checker's directory (../b4/b4page.py), run again on
                  ../b4/raw/<job> with the summary's job and prediction commit and TA's recording, writes the same
                  summary.txt and the same page-table.md, byte for byte (a PAGEDIR made from another job directory
                  than the recorded one, or changed by hand, is wrong)
  b4-names-run    (--b4) the visible text names that job (a word bound to b4.job)
  b4-order        (--b4) the visible text gives the prediction commit (9 hex digits or more of it), its commit time and
                  the start of the chip runs (words bound to pred.commit, pred.time, rtl.start), and the first time
                  is before the second. The prediction is still the prediction (fix 2): the commit is in this
                  repository, the time the summary gives is its commit time, and docs/plans/w11/ditto/b4/pred in the
                  checked tree is what that commit holds, file for file (a prediction changed afterwards, committed
                  or not, is wrong)
  summary-line    the visible text quotes, in backticks, the summary line of the demo
  reader-seconds  the visible text gives the seconds of the reader's command (a word bound to reader.seconds,
                  'D3COST reader wall_s=' of the console)
  counts          every number of the prose is bound to one named value and equal to it, and a number bound to
                  nothing is wrong (pagebind.py's rules: a number is the same with or without thousands separators);
                  every line of a fenced block (opened by three backquotes or three tildes, indented or not) is,
                  verbatim, a 'command' line of the binding file, and stands once on the page. Sources of values:
                  'run PATH' under RUNDIR, 'b4 PATH' under PAGEDIR (no value without --b4), 'file PATH' = a file git
                  tracks, unchanged in the checked tree. Given by this checker: run.name. The quoted summary line is
                  held by 'summary-line'.
  flags           the claim chip.flags of the run says 18 words, flags on words 14 and 15 of TA and none of TB, and
                  the visible text says "delivered 18 words and set the parity-error flag on words 14 and 15"
  no-placeholder  none of PLACEHOLDER, TBD, TODO, FIXME, a run of three or more X (XXX, XXXX), "??", "{{...}}",
                  "[...FILLS...]", in any letter case, in the visible text or in a comment; and no "@"
  length          the visible text is at most 1,000 words (main's ruling W11-B4-Q1 of 2026-12-22 for the page with
                  the rows of the new chip runs; the bound of the first stage's page was "under 900")
Lines 'PAGECHECK number <word> = <value name> (<where it is read>)' list the bound numbers ('PAGECHECK number RED ...'
those that are not equal or bound to nothing).
Last line 'PAGECHECK checks=N ok=K wrong=M words=W verdict=PASS|FAIL' (N = 11, with --b4 14); exit 0 iff PASS.
Nothing is written under the repository (after B9, A1, 2026-12-23): no bytecode cache (this file's import of
pagebind.py; d3table.py and b4/b4page.py are started with -I -B and switch the cache off themselves) and no
refresh of git's index (GIT_OPTIONAL_LOCKS=0); the copies the helpers work on are in a temporary directory."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True     # nothing is written under the tree that is read (after B9, A1)
sys.path.insert(0, os.path.join(HERE, ".."))
import pagebind  # noqa: E402

STEPS = "id,build,r1,offline,red,green,demo,reader"
ROW = "W-04.r19.9O2.3M.p25"
TAPES = (("TA", "p1.tape", "docs/plans/w7-a5/r3/set/%s/tape.words" % ROW), ("TB", "p2.tape", "docs/plans/w9/q28r/r3set/%s/tape.words" % ROW))
PRED = "docs/plans/w11/ditto/b4/pred"
B4CHECKS = ["job-green", "ta", "order", "one-word", "widths"] + ["%s-%s" % (k, v) for k in ("row", "committed", "red") for v in ("n1", "n4", "n3")]


def text(path):
    try:
        return open(path, encoding="utf-8").read()
    except OSError:
        return ""


def interleaved(page_rows, a, b):
    """page_rows is a merge of a and b that keeps the order of each"""
    if len(page_rows) != len(a) + len(b):
        return False
    reach = {(0, 0)}
    for row in page_rows:
        reach = ({(i + 1, j) for i, j in reach if i < len(a) and a[i] == row}
                 | {(i, j + 1) for i, j in reach if j < len(b) and b[j] == row})
        if not reach:
            return False
    return (len(a), len(b)) in reach


def rejudge(d):
    """d3table.py run again on a copy of the step's output directory: does it write the same table.md and claims.txt?"""
    tmp = tempfile.mkdtemp(prefix="d3page-")
    try:
        c = os.path.join(tmp, "out")
        shutil.copytree(d, c)
        subprocess.run([sys.executable, "-I", "-B", os.path.join(HERE, "d3table.py"), c], capture_output=True, text=True, timeout=300)
        diff = [n for n in ("table.md", "claims.txt") if text(os.path.join(c, n)) != text(os.path.join(d, n)) or not text(os.path.join(d, n))]
    except (OSError, subprocess.SubprocessError) as e:
        diff = ["(the judge could not be run: %s)" % type(e).__name__]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return diff


def claims_pass(d, console):
    """-> (the summary line; the claims file is a full PASS, the console's last summary agrees and the judge run again
    writes the same files; what was seen)"""
    claims = text(os.path.join(d, "claims.txt"))
    lines = claims.strip().splitlines()
    summ = lines[-1] if lines else ""
    m = re.fullmatch(r"D3 SUMMARY claims=(\d+) ok=\1 wrong=0 verdict=PASS", summ)
    cl = [x for x in lines if x.startswith("D3CLAIM")]
    oks = [x for x in cl if x.startswith("D3CLAIM ok ")]
    cs = [x for x in console.splitlines() if x.startswith("D3 SUMMARY ")]
    diff = rejudge(d) if os.path.isdir(d) else ["(no such directory)"]
    ok = m is not None and len(cl) == len(oks) == int(m.group(1)) and cs != [] and cs[-1] == summ and not diff
    return summ, ok, "%s; D3CLAIM lines: %d, ok: %d; the console of that step ends: %s; the judge run again writes %s" % (
        summ or "no claims.txt", len(cl), len(oks), "the same line" if cs and cs[-1] == summ else (cs[-1] if cs else "(no step console, or no summary in it)"),
        "the same table.md and claims.txt" if not diff else "ANOTHER %s" % " and ".join(diff))


def tapes_held(claims):
    """the recordings in the checked tree against the sha256 the run's claims give -> (ok, text)"""
    ok, det = True, []
    for label, claim, path in TAPES:
        m = re.search(r"^D3CLAIM ok %s: .*, %s's file ([0-9a-f]{64})$" % (re.escape(claim), label), claims, re.M)
        have = pagebind.sha256_file(path)
        good = m is not None and have == m.group(1) and pagebind.committed(path)
        ok = ok and good
        det.append("%s %s" % (label, "is the file the run read (sha256 %s...), as committed" % have[:12] if good
                              else "is NOT the file the run read, or not the file as committed (run %s, tree %s)" % (m.group(1)[:12] if m else "?", (have or "none")[:12])))
    return ok, "; ".join(det)


def own_names(run, console):
    """the run the record says it is: (ok, text)"""
    name = os.path.basename(run)
    first = re.search(r" run (\S+?), ", console.split("\n", 1)[0])
    started = re.findall(r"^=== D3RUN start \S+ commit [0-9a-f]{40} run (\S+) ", console, re.M)
    paths = pagebind.work_names(run)
    said = sorted({first.group(1) if first else "(no name in the first line)"} | set(started or ["(no start line)"]) | set(paths))
    ok = said == [name] and len(started) == 1
    return ok, "the record is that of %s" % ("this run" if ok else "%s, NOT of %s alone%s" % (
        ", ".join(said), name, "".join("; %s holds a path of %s" % (f, x) for x, f in sorted(paths.items()) if x != name)))


def main(argv):
    opt = {"--b4": None, "--bind": os.path.join(HERE, "page-bind.txt")}
    for o in opt:
        if o in argv:
            i = argv.index(o)
            if i + 1 >= len(argv):
                print(__doc__, file=sys.stderr)
                return 2
            opt[o] = argv[i + 1]
            argv = argv[:i] + argv[i + 2:]
    b4 = None if opt["--b4"] is None else os.path.abspath(opt["--b4"])
    if len(argv) not in (1, 2):
        print(__doc__, file=sys.stderr)
        return 2
    run = os.path.abspath(argv[0])
    page_path = argv[1] if len(argv) == 2 else "docs/public/demo-decode-many.md"
    page = text(page_path)
    console = text(os.path.join(run, "console.txt"))
    table = text(os.path.join(run, "out", "d3", "demo", "table.md"))
    claims = text(os.path.join(run, "out", "d3", "demo", "claims.txt"))
    rclaims = text(os.path.join(run, "out", "d3", "reader", "claims.txt"))
    visible, prose, prows, blocks, closed, problems = pagebind.split_page(page)
    flat = " ".join(visible.split())
    res = []

    def chk(name, ok, what):
        res.append(bool(ok))
        print("PAGECHECK %s %s: %s" % ("ok" if ok else "wrong", name, what))

    ms = re.findall(r"^D3RUN SUMMARY ok=(\d+) wrong=(\d+) steps=(\S+)", console, re.M)
    cl = re.findall(r"^D3CHECK (\S+) ([^:\s]+)", console, re.M)
    oks = [n for s, n in cl if s == "ok"]
    not_ok = [n for s, n in cl if s != "ok"]
    green = (len(ms) == 1 and ms[0][1] == "0" and ms[0][2] == STEPS and not not_ok and len(oks) == int(ms[0][0])
             and oks.count("demo") == 1 and oks.count("reader") == 1)
    chk("run-green", green, "console: %s; D3CHECK lines: %d ok (demo: %d, reader: %d), not ok: %s"
        % ("D3RUN SUMMARY ok=%s wrong=%s steps=%s%s" % (ms[0] + ("" if ms[0][2] == STEPS else " (the full list is %s)" % STEPS,)) if len(ms) == 1
           else "%d D3RUN SUMMARY lines" % len(ms), len(oks), oks.count("demo"), oks.count("reader"), not_ok or "none"))
    dcon, rcon = text(os.path.join(run, "out", "d3", "demo-console.txt")), text(os.path.join(run, "out", "d3", "reader-console.txt"))
    summ, ok, seen = claims_pass(os.path.join(run, "out", "d3", "demo"), dcon)
    tok, tseen = tapes_held(claims)
    chk("demo-pass", ok and tok, "demo: %s; %s" % (seen, tseen))
    rs, rok, seen = claims_pass(os.path.join(run, "out", "d3", "reader"), rcon)
    chk("reader-pass", rok and rs == summ and summ != "", "reader's own run: %s" % seen)

    held = ["`%s`" % summ] if summ else []
    bf = pagebind.Bind(opt["--bind"], {"run": run, "b4": b4}, {"run.name": os.path.basename(run)})
    numbers, bound, n_num, n_ok = bf.check_prose(prose, held)
    for ok, what in numbers:
        print("PAGECHECK number %s%s" % ("" if ok else "RED ", what))

    name = os.path.basename(os.path.abspath(run))
    others = sorted({x for x in re.findall(r"d3/raw/([0-9A-Za-z_.\-]+)", page) if x != name})
    nok, nseen = own_names(run, console)
    chk("names-run", "run.name" in bound and not others and nok, "the visible text names the run %s: %s; other runs named in the page: %s; %s"
        % (name, "yes" if "run.name" in bound else "NO", others or "none", nseen))
    rows = [line for line in table.splitlines() if line.startswith("|")]
    b4table = "" if b4 is None else text(os.path.join(b4, "page-table.md"))
    b4rows = [line for line in b4table.splitlines() if line.startswith("|")]
    same = interleaved(prows, rows, b4rows)
    chk("tables", rows != [] and same and (b4 is None or b4rows != []) and not problems and closed,
        "table rows: %d in the run's table.md%s, %d in the page, %s; comments and fences: %s"
        % (len(rows), "" if b4 is None else " and %d in %s/page-table.md" % (len(b4rows), os.path.basename(b4)), len(prows),
           "identical" if same else "NOT identical", "; ".join(problems) or "in order"))
    if b4 is not None:
        b4s = text(os.path.join(b4, "summary.txt")).strip().splitlines()
        m = re.fullmatch(r"B4PAGE SUMMARY job=(\S+) prediction_commit=([0-9a-f]{40}) prediction_time=(\S+) rtl_start=(\S+) rows=(\d+) pass=\5 "
                         r"red=(\d+) red_ok=\6 checks=(\d+) ok=\7 wrong=0 verdict=PASS", b4s[-1] if b4s else "")
        names = [x.split()[2].rstrip(":") for x in b4s[:-1] if x.startswith("B4PAGE ok ") and len(x.split()) > 2]
        wrote = [x for x in b4s[:-1] if x.startswith("B4PAGE wrote page-table.md sha256=")]
        tied = len(wrote) == 1 and b4table != "" and wrote[0].split("=", 1)[1] == hashlib.sha256(b4table.encode()).hexdigest()
        if m and tied:                                       # PAGEDIR is what b4page.py writes from the recorded job
            tmp = tempfile.mkdtemp(prefix="d3page-b4-")
            try:
                subprocess.run([sys.executable, "-I", "-B", os.path.join(HERE, "..", "b4", "b4page.py"), "make", "--job",
                                os.path.join(HERE, "..", "b4", "raw", m.group(1)), "--pred-commit", m.group(2), "--ta",
                                os.path.join(pagebind.ROOT, TAPES[0][2]), "--out", tmp], capture_output=True, text=True, timeout=600, cwd=pagebind.ROOT)
                tied = all(text(os.path.join(tmp, n)) == text(os.path.join(b4, n)) for n in ("summary.txt", "page-table.md"))
            except (OSError, subprocess.SubprocessError):
                tied = False
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        full = sorted(names) == sorted(B4CHECKS) and len(b4s) == len(B4CHECKS) + 2 and m is not None and int(m.group(7)) == len(B4CHECKS)
        chk("b4-green", m is not None and full and tied, "the new chip runs: %s; lines of its checks: %d ok of the %d of the full list%s; "
            "page-table.md is %s" % (b4s[-1][:200] if b4s else "no summary.txt", len([n for n in B4CHECKS if names.count(n) == 1]), len(B4CHECKS),
               "" if full else "; missing, twice or not ok: %s" % ([n for n in B4CHECKS if names.count(n) != 1] or "other lines"),
               "what b4page.py writes from the recorded job" if tied else "NOT what b4page.py writes from the recorded job b4/raw/<job> "
               "(summary.txt and page-table.md, byte for byte), or not the table of this summary (its sha256 line)"))
        if m:
            job, commit, t_pred, t_rtl = m.group(1, 2, 3, 4)
            chk("b4-names-run", "b4.job" in bound, "the visible text names the job %s: %s" % (job, "yes" if "b4.job" in bound else "NO"))
            miss = [x for x in ("pred.commit", "pred.time", "rtl.start") if x not in bound]
            held, why = pagebind.same_as_commit(PRED, commit)
            t_git = pagebind.git("log", "-1", "--format=%cI", commit)[1].replace("+00:00", "Z")
            chk("b4-order", t_pred < t_rtl and not miss and held and t_git == t_pred,
                "predictions committed in %s at %s, chip runs started %s: %s%s; %s; the commit's time in this repository: %s"
                % (commit[:9], t_pred, t_rtl, "in this order" if t_pred < t_rtl else "NOT in this order",
                   "" if not miss else "; not given in the visible text, or not equal: %s" % miss, why, t_git or "(no such commit)"))
        else:
            chk("b4-names-run", False, "no job to name")
            chk("b4-order", False, "no order to check")
    chk("summary-line", summ != "" and ("`%s`" % summ) in flat, "the visible text quotes the summary line of the run")
    m = re.search(r"^D3COST reader wall_s=(\d+)$", console, re.M)
    chk("reader-seconds", m is not None and "reader.seconds" in bound, "reader's command: %s s in the run; given in the visible text: %s"
        % (m.group(1) if m else "?", "yes" if "reader.seconds" in bound else "NO"))
    loose = bf.check_commands(blocks)
    chk("counts", n_num > 0 and n_num == n_ok and all(ok for ok, _ in numbers) and not loose and closed,
        "%d of %d numbers of the prose are bound to a named value and equal to it; lines of fenced blocks that are not a command of the "
        "binding file: %s" % (n_ok, n_num, loose or "none"))
    m = re.search(r"^D3CLAIM ok chip\.flags: the chip delivered 18 words in each run; with the parity-error flag: TA \[14, 15\], TB \[\]$", claims, re.M)
    chk("flags", m is not None and "delivered 18 words and set the parity-error flag on words 14 and 15" in flat,
        "18 words, flags on words 14 and 15 (claim chip.flags)")
    found = pagebind.placeholders(page) + (["@"] if "@" in page else [])
    chk("no-placeholder", not found, "placeholders left: %s" % (found or "none"))
    n = len(visible.split())
    chk("length", 0 < n <= 1000, "visible text: %d words (limit: at most 1,000)" % n)
    wrong = res.count(False)
    print("PAGECHECK checks=%d ok=%d wrong=%d words=%d verdict=%s" % (len(res), len(res) - wrong, wrong, n, "PASS" if wrong == 0 else "FAIL"))
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
