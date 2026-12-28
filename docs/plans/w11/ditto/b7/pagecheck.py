#!/usr/bin/env python3
"""pagecheck.py (W11-DITTO B7): docs/public/demo-shadow-defect.md against the recorded run it names.

usage: pagecheck.py RUNDIR [PAGE] [--first FIRSTDIR] [--bind BINDFILE]
       (from any working directory; PAGE is docs/public/demo-shadow-defect.md of the current directory unless given)
RUNDIR = docs/plans/w11/ditto/b7/raw/<run> (console.txt, out/b7s2): the run whose table the page shows.
FIRSTDIR: the job that made the first shadow runs, if that is not RUNDIR (RUNDIR is then a repeat and says so).
BINDFILE = docs/plans/w11/ditto/b7/page-bind.txt unless given: values, phrases, names and commands (the rules are the
description of docs/plans/w11/ditto/pagebind.py). HTML comments of the page are not visible text.
Checks, one line 'B7PAGE ok|wrong <name>: ...' (fix 1 and fix 2, 2026-12-22: fail-closed; what is not held to the run
is wrong, and a check does not say ok for a record that is missing, cut, of another run or at odds with itself):
  run-green     console.txt holds one 'B7S2 SUMMARY' line; it says wrong=0 and steps=id,tools,tests,build,session,dry,
                offline,model,chip,red,table,reader (the full step list), no 'B7CHECK' line of the console is other
                than 'B7CHECK ok', and there are as many of those as the summary's ok=N. The run is a run of the
                recorded program image (after B9, A2, 2026-12-23): the console holds a line 'B7BUILD words=...'
                and every such line says receipt_image=equal, and the summary line does not end ' image=other'
                (a run made with run-b7.sh --other-image is not the run of the page); the same of FIRSTDIR's
                console
  names-run     the visible text names that run (a word bound to run.name, see 'numbers'), and every path
                'b7/raw/<name>' anywhere in the page, comments included, is RUNDIR's name or FIRSTDIR's. The record
                says the same (fix 2): the first line of console.txt ('... run NAME,') and its one
                '=== B7S2 start ... run NAME' line name RUNDIR's own name, and every path '/work/X/' in every file
                under RUNDIR (.gz files unpacked) has X = that name; the same of FIRSTDIR and its name (a console,
                a log or an output of another job in the directory is wrong)
  lines         every line of the page file belongs to one class (fenced line, comment line, table row, heading,
                prose: the rules are the description of docs/plans/w11/ditto/pagebind.py); a comment that holds "|",
                a fence marker or a digit of any script is wrong (a row in a comment is not a row of the page and is
                not allowed to stay there); a comment that shares a line with other text, or a comment or a fenced
                block left open, is wrong; a line of text that holds "|" anywhere, or that is not blank and stands
                directly after a table row, is wrong (markdown may read it as a row)
  table         the table rows of the page (every line whose first non-blank character is "|", as it stands in the
                file, leading blanks included) are the rows of out/b7s2/page-table.md, each once, in order, and no
                other row; no cell of the run's table is marked as a difference. The table is the table of the
                run's own rows (fix 2): b7table.py beside this checker, run again on out/b7s2/rows/*.json, ends
                with exit status 0 (six runs, none failed, compared with the EXPECT.txt of the checked tree) and
                writes the same page-table.md, byte for byte (a table of another run, or of rows compared with
                another expectation, is wrong); and every row file is the comparison of the run's own observation:
                b7cmp.py beside this checker, run again on out/b7s2/obs/<name>.obs with that EXPECT.txt, writes
                the row rows/<name>.json (the key "expect_sha256" apart, which rows made before fix 1 do not hold);
                b7cmp.py asks each observation file for every key its way declares in WAYKEYS.txt beside it
                (ruling Q3, 2026-12-23), so a recorded observation file that was cut, at any line, is wrong here
  expectation   the expectation is still the expectation (fix 2): docs/plans/w11/ditto/b7/EXPECT.txt in the checked
                tree is the file that the expectation commit named in the console's order head holds (a file
                changed afterwards, committed or not, in a field the page shows or not, is wrong), and every row
                file of the run that records the sha256 of its expectation records the sha256 of that file.
                The table of the keys each way of running must show is held in the same way (ruling on Q3,
                point 9, 2026-12-23): docs/plans/w11/ditto/b7/WAYKEYS.txt in the checked tree is the file that
                commit ab1535f045c3c76797ded1566df268dba0004427 holds, the commit that added it (b7cmp.py reads
                it; a table cut together with a recorded observation file would otherwise pass)
  counts        the three lines that count the fields and comparisons by where the observed value is read from (the
                shadow's own report or the core's state; restated from the tape or the listing; not observable) are
                in the visible text as the run wrote them, the first two with 0 different
  order         the visible text gives the recording commit, the expectation commit and the staged commit of the
                first shadow run (9 hex digits or more of each), the commit times of the first two and the time
                the first shadow run began, as the head of console.txt and its 'SHADOW RUNS BEGIN' line give them
                (words bound to rec.commit, rec.at, exp.commit, exp.at, first.staged, first.at); and those times are
                in that order (recording, expectation, first shadow run). With --first the first shadow run and its
                staged commit are FIRSTDIR's: its console must hold the 'SHADOW RUNS BEGIN' line, RUNDIR's console
                must not and must name FIRSTDIR's run in its 'SHADOW RUNS: a repeat' line, the visible text must name
                both runs and both staged commits (first.name, run.staged as well), and the repeat is later than the
                first
  summary-line  the visible text quotes, in backticks, the last line of the reader's own run
                (out/b7s2/reader-console.txt), and it is a PASS
  numbers       every number of the prose is bound to one named value and equal to it, and a number bound to nothing
                is wrong (pagebind.py's rules); every line of a fenced block (opened by three backquotes or three
                tildes, indented or not) is, verbatim, a 'command' line of the binding file, and stands once on the
                page. Sources of values: 'run PATH' under RUNDIR, 'first PATH' under FIRSTDIR (RUNDIR without
                --first), 'file PATH' = a file git tracks, unchanged in the checked tree. Given by this checker,
                from the consoles: run.name,
                run.staged, first.name, first.staged, first.at, rec.commit, rec.at, exp.commit, exp.at. The three
                counting lines and the quoted summary line are held by 'counts' and 'summary-line'.
  no-placeholder  none of PLACEHOLDER, TBD, TODO, FIXME, a run of three or more X (XXX, XXXX), "??", "{{...}}",
                "[...FILLS...]", in any letter case, in the visible text or in a comment; and no "@@"
  length        the visible text is at most 900 words
Lines 'B7PAGE number <word> = <value name> (<where it is read>)' list the bound numbers ('B7PAGE number RED ...' those
that are not equal or bound to nothing).
Last line 'B7PAGE checks=N ok=K wrong=M words=W verdict=PASS|FAIL'; exit 0 iff PASS.
Nothing is written under the repository (after B9, A1, 2026-12-23): no bytecode cache (this file's import of
pagebind.py; b7table.py and b7cmp.py are started with -I -B) and no refresh of git's index (GIT_OPTIONAL_LOCKS=0)."""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
EXPECT = "docs/plans/w11/ditto/b7/EXPECT.txt"
sys.dont_write_bytecode = True     # nothing is written under the tree that is read (after B9, A1)
sys.path.insert(0, os.path.join(HERE, ".."))
import pagebind  # noqa: E402

STEPS = "id,tools,tests,build,session,dry,offline,model,chip,red,table,reader"
WAYKEYS = "docs/plans/w11/ditto/b7/WAYKEYS.txt"
WAYKEYS_COMMIT = "ab1535f045c3c76797ded1566df268dba0004427"       # the commit that added the table


def image_of(console):
    """is the console that of a run of the recorded program image? -> (yes, text)"""
    lines = re.findall(r"^B7BUILD words=.*$", console, re.M)
    said = sorted({(re.search(r" receipt_image=(\S+)", x) or [None, "not-said"])[1] for x in lines})
    other = re.search(r"^B7S2 SUMMARY .* image=other\b", console, re.M) is not None
    ok = lines != [] and said == ["equal"] and not other
    return ok, "the recorded one (receipt_image=equal in %d build line%s)" % (len(lines), "" if len(lines) == 1 else "s") if ok else \
        "NOT shown to be the recorded one (%s%s)" % ("no B7BUILD line" if not lines else "receipt_image=" + ",".join(said),
                                                     "; the run was made with --other-image" if other else "")


def text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def own_names(run, console):
    """the run the record says it is: (ok, text)"""
    name = os.path.basename(run)
    first = re.search(r" run (\S+?), ", console.split("\n", 1)[0])
    started = re.findall(r"^=== B7S2 start \S+ commit [0-9a-f]{40} run (\S+)", console, re.M)
    paths = pagebind.work_names(run)
    said = sorted({first.group(1) if first else "(no name in the first line)"} | set(started or ["(no start line)"]) | set(paths))
    ok = said == [name] and len(started) == 1
    return ok, "the record of %s is that of %s" % (name, "this run" if ok else "%s, NOT of it alone%s" % (
        ", ".join(said), "".join("; %s holds a path of %s" % (f, x) for x, f in sorted(paths.items()) if x != name)))


def retable(run, table):
    """b7table.py run again on the run's own rows: (exit status 0 and the same page-table.md, text)"""
    rows = sorted(glob.glob(os.path.join(run, "out", "b7s2", "rows", "*.json")))
    if not rows:
        return False, "the run has no row files (out/b7s2/rows/*.json) to make its table from"
    tmp = tempfile.mkdtemp(prefix="b7page-")
    try:
        p = subprocess.run([sys.executable, "-I", "-B", os.path.join(HERE, "b7table.py"), "--out", os.path.join(tmp, "table.md"),
                            "--page", os.path.join(tmp, "page-table.md")] + rows, capture_output=True, text=True, timeout=300)
        same = text(os.path.join(tmp, "page-table.md")) == table and table != ""
        bad = [x for x in p.stdout.splitlines() if x.startswith(("B7TABLE wrong", "B7TABLE REFUSED"))]
        off = []
        for r in rows:                                       # every row is the comparison of the run's own observations
            n = os.path.basename(r)[:-5]
            new = os.path.join(tmp, n + ".json")
            subprocess.run([sys.executable, "-I", "-B", os.path.join(HERE, "b7cmp.py"), "--expect", os.path.join(HERE, "EXPECT.txt"),
                            "--obs", os.path.join(run, "out", "b7s2", "obs", n + ".obs"), "--row", new], capture_output=True, text=True, timeout=300)
            try:
                with open(new) as f1, open(r) as f2:
                    a, b = json.load(f1), json.load(f2)
                a.pop("expect_sha256", None)
                b.pop("expect_sha256", None)
                if a != b:
                    off.append(n)
            except (OSError, ValueError, AttributeError):
                off.append(n)
        return p.returncode == 0 and same and not off, "b7table.py on the run's %d row files: exit status %d%s, %s page-table.md; " \
            "b7cmp.py on the run's observations (out/b7s2/obs): %s" % (
            len(rows), p.returncode, "" if not bad else " (%s)" % bad[0][:160], "the same" if same else "ANOTHER",
            "the same rows" if not off else "NOT the row files of %s" % ", ".join(off))
    except (OSError, subprocess.SubprocessError) as e:
        return False, "b7table.py could not be run: %s" % type(e).__name__
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv):
    opt = {"--first": None, "--bind": os.path.join(HERE, "page-bind.txt")}
    for o in opt:
        if o in argv:
            i = argv.index(o)
            if i + 1 >= len(argv):
                print(__doc__, file=sys.stderr)
                return 2
            opt[o] = argv[i + 1]
            argv = argv[:i] + argv[i + 2:]
    first = None if opt["--first"] is None else os.path.abspath(opt["--first"])
    if len(argv) not in (1, 2):
        print(__doc__, file=sys.stderr)
        return 2
    run = os.path.abspath(argv[0])
    page = text(argv[1] if len(argv) == 2 else "docs/public/demo-shadow-defect.md")
    console = text(os.path.join(run, "console.txt"))
    table = text(os.path.join(run, "out", "b7s2", "page-table.md"))
    reader = text(os.path.join(run, "out", "b7s2", "reader-console.txt"))
    res = []

    def chk(name, ok, what):
        res.append(bool(ok))
        print("B7PAGE %s %s: %s" % ("ok" if ok else "wrong", name, what))

    visible, prose, prows, blocks, closed, problems = pagebind.split_page(page)
    ms = re.findall(r"^B7S2 SUMMARY ok=(\d+) wrong=(\d+)(?: steps=(\S+))?", console, re.M)
    bc = re.findall(r"^B7CHECK (\S+) ([^:\s]+)", console, re.M)
    not_ok = [n for s, n in bc if s != "ok"]
    n_ok_lines = len(bc) - len(not_ok)
    img, img_text = image_of(console)
    if first is not None:
        img1, img1_text = image_of(text(os.path.join(first, "console.txt")))
        img, img_text = img and img1, "%s; of the first shadow runs: %s" % (img_text, img1_text)
    chk("run-green", len(ms) == 1 and ms[0][1] == "0" and ms[0][2] == STEPS and not not_ok and n_ok_lines == int(ms[0][0]) and img,
        "console: %s; B7CHECK lines: %d ok, not ok: %s; program image: %s"
        % ("B7S2 SUMMARY ok=%s wrong=%s steps=%s%s" % (ms[0] + ("" if ms[0][2] == STEPS else " (the full list is %s)" % STEPS,)) if len(ms) == 1
           else "%d B7S2 SUMMARY lines" % len(ms), n_ok_lines, not_ok[:6] or "none", img_text))
    chk("lines", closed and not problems, "comments and fences: %s" % ("; ".join(problems) or "in order"))
    rows = [x for x in table.splitlines() if x.startswith("|")]
    marked = [x for x in rows if "**" in x or "(no run)" in x]
    again, aseen = retable(run, table)
    chk("table", rows != [] and prows == rows and not marked and again,
        "table rows: %d in the run's page-table.md, %d in the page, %s; rows of the run with a difference or a missing run: %d; %s"
        % (len(rows), len(prows), "identical" if prows == rows else "NOT identical", len(marked), aseen))
    cl = [x for x in table.splitlines() if x.strip() and not x.startswith("|")]
    flat = " ".join(visible.split())
    shape = (len(cl) == 3 and cl[0].startswith("Read from the shadow's own report or from the core's state ")
             and cl[1].startswith("Restated from the passive tape or the program listing, ") and cl[2].startswith("Not observable: "))
    zero = shape and cl[0].endswith(" equal, 0 different.") and " equal, 0 different. " in cl[1]
    miss = [x.split(":")[0][:40] for x in cl if " ".join(x.split()) not in flat]
    chk("counts", shape and zero and not miss,
        "the three counting lines of the run (read from the shadow or the core's state; restated from the tape or the listing; not "
        "observable): %s; %s; %s" % ("%d lines" % len(cl) if not shape else "as the table tool writes them",
                                     "0 different in the first two" if zero else "NOT 0 different in the first two",
                                     "all in the page" if not miss else "missing from the page: %s" % miss))
    head = r"recording commit ([0-9a-f]{40}) \((\S+?)\).*?\n#\s+([0-9a-f]{40}) \((\S+?)\).*?staged commit ([0-9a-f]{40}) "
    begin = r"^=== B7S2 STEP offline (\S+) SHADOW RUNS BEGIN"
    norm = lambda t: t.replace("+00:00", "Z")      # noqa: E731
    hms = lambda t: norm(t)[11:19]                  # noqa: E731
    fconsole = console if first is None else text(os.path.join(first, "console.txt"))
    m = re.search(head, fconsole, re.S)
    b = re.search(begin, fconsole, re.M)
    m2 = re.search(head, console, re.S)
    rl = [x for x in reader.splitlines() if x.startswith("B7 SUMMARY ")]
    given = {"run.name": os.path.basename(run), "first.name": os.path.basename(run if first is None else first),
             "run.staged": m2.group(5) if m2 else None, "first.staged": m.group(5) if m else None, "first.at": b.group(1) if b else None,
             "rec.commit": m.group(1) if m else None, "rec.at": m.group(2) if m else None,
             "exp.commit": m.group(3) if m else None, "exp.at": m.group(4) if m else None}
    bf = pagebind.Bind(opt["--bind"], {"run": run, "first": run if first is None else first}, given)
    numbers, bound, n_num, n_ok = bf.check_prose(prose, cl + ["`%s`" % x for x in rl[:1]])
    for ok, what in numbers:
        print("B7PAGE number %s%s" % ("" if ok else "RED ", what))
    named = "run.name" in bound or (first is None and "first.name" in bound)
    others = sorted({x for x in re.findall(r"b7/raw/([0-9A-Za-z_.\-]+)", page) if x not in (given["run.name"], given["first.name"])})
    own, oseen = own_names(run, console)
    if first is not None:
        own2, oseen2 = own_names(first, fconsole)
        own, oseen = own and own2, oseen + "; " + oseen2
    chk("names-run", named and not others and own, "the visible text names the run %s: %s; other runs named in the page: %s; %s"
        % (os.path.basename(run), "yes" if named else "NO", others or "none", oseen))
    held, why = pagebind.same_as_commit(EXPECT, given["exp.commit"])
    here = pagebind.sha256_file(EXPECT)
    rec = []
    for p in sorted(glob.glob(os.path.join(run, "out", "b7s2", "rows", "*.json"))):
        try:
            with open(p) as f:
                s = json.load(f).get("expect_sha256")
        except (OSError, ValueError, AttributeError):
            s = "unreadable"
        if s is not None:
            rec.append((os.path.basename(p), s))
    off = [n for n, s in rec if s != here]
    wk, wk_why = pagebind.same_as_commit(WAYKEYS, WAYKEYS_COMMIT)
    chk("expectation", held and not off and wk, "%s; row files of the run that record the sha256 of their expectation: %d, of another file than that: %s; %s"
        % (why, len(rec), off or "none", wk_why))
    if m and b:
        rec, t_rec, exp, t_exp, staged = m.groups()
        t_run = b.group(1)
        want = ["rec.commit", "exp.commit", "first.staged", "rec.at", "exp.at", "first.at"]
        in_order = norm(t_rec) < norm(t_exp) < norm(t_run)
        more = ""
        if first is not None:
            rp = re.search(r"^=== B7S2 STEP offline (\S+) SHADOW RUNS: a repeat; .*\b%s\b" % re.escape(os.path.basename(first)), console, re.M)
            same = m2 is not None and m2.group(1) == rec and m2.group(3) == exp
            claims = re.search(begin, console, re.M) is not None
            want += ["first.name", "run.staged"]
            in_order = in_order and rp is not None and same and not claims and norm(t_run) < norm(rp.group(1))
            more = "; the table's run %s is a repeat of it: %s" % (os.path.basename(run), "yes, begun %s from commit %s" % (norm(rp.group(1)), m2.group(5)[:9])
                                                                   if rp and same and not claims else "NOT established by its console")
        miss = [x for x in want if x not in bound]
        chk("order", not miss and in_order,
            "recording %s %s, expectation %s %s, first shadow run %s from commit %s: %s%s%s"
            % (rec[:9], norm(t_rec), exp[:9], norm(t_exp), norm(t_run), staged[:9],
               "in this order" if in_order else "NOT in this order", more,
               "" if not miss else "; not given in the visible text, or not equal: %s" % miss))
    else:
        chk("order", False, "%s has no order head or no 'SHADOW RUNS BEGIN' line" % ("console.txt" if first is None else "the first run's console.txt"))
    ok = len(rl) == 1 and re.fullmatch(r"B7 SUMMARY runs=6 pass=6 fail=0 checks_ok=\d+ checks_wrong=0 seconds=\d+ verdict=PASS", rl[0]) is not None
    chk("summary-line", ok and ("`%s`" % rl[0]) in flat, "the reader's own run: %s" % (rl[0] if rl else "no B7 SUMMARY line"))
    loose = bf.check_commands(blocks)
    chk("numbers", n_num == n_ok and all(ok for ok, _ in numbers) and not loose and closed,
        "%d of %d numbers of the prose are bound to a named value and equal to it; lines of fenced blocks that are not a command of the "
        "binding file: %s" % (n_ok, n_num, loose or "none"))
    found = pagebind.placeholders(page) + (["@@"] if "@@" in page else [])
    chk("no-placeholder", not found, "placeholders left: %s" % (found or "none"))
    n = len(visible.split())
    chk("length", 0 < n <= 900, "visible text: %d words (limit: at most 900)" % n)
    wrong = res.count(False)
    print("B7PAGE checks=%d ok=%d wrong=%d words=%d verdict=%s" % (len(res), len(res) - wrong, wrong, n, "PASS" if wrong == 0 else "FAIL"))
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
