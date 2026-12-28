#!/usr/bin/env python3
"""run/pagecheck.py (W11-DITTO "after B9", E1, 2026-12-23): docs/public/demo-run.md, the page that says how to build
and start the image and gives the one command, held to the recorded reader's job it quotes.

usage: pagecheck.py RUNDIR [PAGE] [--bind BINDFILE]
RUNDIR: the job directory of the reader's recorded run (docs/plans/w11/ditto/b9/raw/<name>, with console.txt and
out/b9/green.console.txt, the console of the one command on the fresh clone).
PAGE: docs/public/demo-run.md unless given. BINDFILE: docs/plans/w11/ditto/run/page-bind.txt unless given: values,
phrases, names and commands (the rules are the description of docs/plans/w11/ditto/pagebind.py). Sources of the
binding file: 'run' = RUNDIR, 'file' = a committed file; the checker gives run.name, the name of RUNDIR.
Checks, one line 'RUNPAGE ok|wrong <name>: ...' (fail-closed: what is not held is wrong, and no check says ok for
a record that is missing, cut or of another job):
  run-green      the one command's console ends with its one line 'DEMOS SUMMARY demos=3 pass=3 fail=0
                 red_checks=run page_checks=run seconds=N verdict=PASS'; console.txt of RUNDIR holds one line
                 '=== B9 run of record', one line 'B9CHECK ok green: exit 0; 3 DEMO lines PASS; ' followed by that
                 same summary line, and no line 'B9CHECK wrong green:' (the step in which the one command ran on
                 the fresh clone; the other steps of the job, its planted faults among them, are not this page's)
  job-clean      the page is bound only to a job whose own summary says every step was right (main's ruling of
                 2026-12-23; a job whose three demonstrations pass and one of whose other steps is wrong was
                 accepted before): console.txt holds exactly one line with 'B9RUN SUMMARY', of the form 'B9RUN
                 SUMMARY ok=N wrong=0 ...', N at least 1 and equal to the number of the console's 'B9CHECK ok'
                 lines; no line holds 'B9CHECK wrong'; and no line of the job's steps ('B9CHECK ...', '=== B9 ...')
                 follows the summary. A console without the line (cut before its end) is wrong.
  names-run      the visible text names that job (a word bound to run.name), and the record is that job's: the
                 first line of console.txt ('... run NAME,') and every path '/work/X/' in every file under RUNDIR
                 (.gz files unpacked) have that name
  lines          every line of the page is of one class (pagebind.py's rules): comments and fenced blocks are
                 closed, a comment holds no digit, no "|" and no fence, and the page has no table row (it declares
                 no table)
  excerpt        the fenced lines that are not commands are the job's own result lines: exactly the lines
                 'DEMO <name> run=...' and 'DEMOS SUMMARY ...' of the one command's console, all of them (four),
                 in that order, each a whole line that stands once in it
  commands       every other non-blank fenced line is, verbatim, a 'command' line of the binding file, each once,
                 and every command of the binding file stands on the page
  build-args     the names after '--build-arg' in the fenced lines are the arguments of the image recipe: the
                 'ARG NAME' lines of env/hdl/Dockerfile, all of them and no other, and each has a line 'NAME=' in
                 env/versions.env (both files as committed)
  options        the one command exists and takes what the page says: docs/plans/w11/ditto/run-demos.sh is a
                 committed file; every word '--x' of the prose is an option of its usage line or a word of a
                 command line of the page; every word in backquotes that opens a list item and is followed by
                 'runs' or 'is' is one of the names of that usage line (d1, d3, b7, short, all)
  numbers        every digit of the prose lies in a bound slot or a declared name, and every bound word is equal
                 to its value (lines 'RUNPAGE number ...', 'RUNPAGE number RED ...' for those that are not)
  no-placeholder no placeholder of pagebind.py's list anywhere in the page
  length         the visible text has at most 900 words
Last line 'RUNPAGE checks=11 ok=K wrong=M words=W verdict=PASS|FAIL'; exit 0 iff PASS.
Nothing is written under the repository: no bytecode cache, no refresh of git's index (pagebind.py)."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True     # nothing is written under the tree that is read (after B9, A1)
sys.path.insert(0, os.path.join(HERE, ".."))
import pagebind  # noqa: E402

SCRIPT = "docs/plans/w11/ditto/run-demos.sh"
DOCKERFILE = "env/hdl/Dockerfile"
PINS = "env/versions.env"
ONE = os.path.join("out", "b9", "green.console.txt")
LAST = r"DEMOS SUMMARY demos=3 pass=3 fail=0 red_checks=run page_checks=run seconds=\d+ verdict=PASS"


def text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def repo_file(path):
    """the text of a file of the repository if it is there as committed, else None"""
    return text(os.path.join(pagebind.ROOT, path)) if pagebind.committed(path) else None


def main(argv):
    opt = {"--bind": os.path.join(HERE, "page-bind.txt")}
    for o in opt:
        if o in argv:
            i = argv.index(o)
            if i + 1 >= len(argv):
                print(__doc__, file=sys.stderr)
                return 2
            opt[o] = argv[i + 1]
            argv = argv[:i] + argv[i + 2:]
    if len(argv) not in (1, 2):
        print(__doc__, file=sys.stderr)
        return 2
    run = os.path.abspath(argv[0])
    page = text(argv[1] if len(argv) == 2 else os.path.join(pagebind.ROOT, "docs", "public", "demo-run.md"))
    console = text(os.path.join(run, "console.txt"))
    clines = console.split("\n")
    glines = text(os.path.join(run, ONE)).rstrip("\n").split("\n")
    res = []

    def chk(name, ok, what):
        res.append(bool(ok))
        print("RUNPAGE %s %s: %s" % ("ok" if ok else "wrong", name, what))

    visible, prose, prows, blocks, closed, problems = pagebind.split_page(page)
    n_rec = sum(1 for x in clines if x.startswith("=== B9 run of record"))
    n_sum = sum(1 for x in glines if x.startswith("DEMOS SUMMARY "))
    last = glines[-1] if re.fullmatch(LAST, glines[-1]) else None
    n_green = sum(1 for x in clines if last and x == "B9CHECK ok green: exit 0; 3 DEMO lines PASS; " + last)
    n_wrong = sum(1 for x in clines if x.startswith("B9CHECK wrong green:"))
    chk("run-green", last is not None and (n_rec, n_sum, n_green, n_wrong) == (1, 1, 1, 0),
        "%s: %d 'DEMOS SUMMARY' line(s), the last line %s; console.txt: %d 'B9 run of record' line(s), %d line(s) 'B9CHECK ok green: exit 0; "
        "3 DEMO lines PASS; ' with that summary line, %d line(s) 'B9CHECK wrong green:' (wanted 1 and the PASS line; 1, 1, 0)"
        % (ONE, n_sum, "is '%s'" % last if last else "is NOT a summary of 3 of 3 PASS with the red and the page checks run", n_rec, n_green, n_wrong))

    sums = [i for i, x in enumerate(clines) if "B9RUN SUMMARY" in x]
    form = re.fullmatch(r"B9RUN SUMMARY ok=(\d+) wrong=(\d+)(?: .*)?", clines[sums[0]]) if len(sums) == 1 else None
    n_okl = sum(1 for x in clines if x.startswith("B9CHECK ok "))
    wrongs = [x for x in clines if "B9CHECK wrong" in x]
    after = [x for x in clines[sums[-1] + 1:] if x.startswith("B9CHECK") or x.startswith("=== B9")] if sums else []
    chk("job-clean", form is not None and int(form.group(2)) == 0 and int(form.group(1)) == n_okl >= 1 and not wrongs and not after,
        "console.txt: %d line(s) with 'B9RUN SUMMARY'%s; 'B9CHECK ok' lines: %d; lines with 'B9CHECK wrong': %d%s; lines of the job's steps "
        "after the summary: %d (wanted: one summary 'B9RUN SUMMARY ok=N wrong=0 ...' with N the number of the 'B9CHECK ok' lines, no "
        "'B9CHECK wrong', nothing of the job after it)"
        % (len(sums), ": '%s'" % " | ".join(clines[i].strip()[:34] for i in sums[:3]) if sums else " (the console is cut, or not a job of the "
           "one command's driver)", n_okl, len(wrongs), " (%s)" % "; ".join(x[:60] for x in wrongs[:3]) if wrongs else "", len(after)))

    name = os.path.basename(run)
    bf = pagebind.Bind(opt["--bind"], {"run": run}, {"run.name": name})
    numbers, bound, n_num, n_ok = bf.check_prose(prose)
    for ok, what in numbers:
        print("RUNPAGE number %s%s" % ("" if ok else "RED ", what))
    first = re.search(r" run (\S+?), ", clines[0])
    paths = pagebind.work_names(run) if os.path.isdir(run) else {}
    said = sorted({first.group(1) if first else "(no name in the first line)"} | set(paths))
    chk("names-run", "run.name" in bound and said == [name],
        "the visible text %s %s; the record of %s is that of %s" % (
            "names" if "run.name" in bound else "does NOT name", name, name,
            "this job" if said == [name] else "%s, NOT of it alone" % ", ".join(said)))
    chk("lines", closed and not problems and not prows,
        "comments and fences: %s; table rows on the page: %d (the page declares no table)" % ("; ".join(problems) or "in order", len(prows)))

    fenced = [l for b in blocks for l in b if l.strip()]
    own = [x for x in glines if re.match(r"DEMO (d1|d3|b7) run=", x) or x.startswith("DEMOS SUMMARY ")]
    shown = [l for l in fenced if l not in bf.commands]
    chk("excerpt", len(own) == 4 and shown == own and all(glines.count(x) == 1 for x in own),
        "result lines of the one command in the job ('DEMO <name> run=...', 'DEMOS SUMMARY ...'): %d; fenced lines of the page that are not commands: %d, %s"
        % (len(own), len(shown), "the same lines in the same order" if shown == own else "NOT those lines: %s" % (
            [x for x in shown if x not in own][:3] or "of the job's lines the page lacks %s" % [x for x in own if x not in shown][:3])))
    cmds = [l for l in fenced if l in bf.commands]
    twice = sorted({l for l in cmds if cmds.count(l) > 1})
    lacking = [c for c in bf.commands if c not in fenced]
    chk("commands", bf.commands != [] and not twice and not lacking,
        "command lines of the binding file: %d, on the page: %d; twice on the page: %s; not on the page: %s"
        % (len(bf.commands), len(set(cmds)), twice or "none", lacking[:3] or "none"))

    df, pins = repo_file(DOCKERFILE), repo_file(PINS)
    args = re.findall(r"--build-arg (\S+)", "\n".join(fenced))
    want = re.findall(r"^ARG ([A-Za-z0-9_]+)\s*$", df or "", re.M)
    unpinned = [a for a in want if not re.search(r"^%s=" % re.escape(a), pins or "", re.M)]
    chk("build-args", df is not None and pins is not None and want != [] and sorted(args) == sorted(want) and not unpinned,
        "%s: %s 'ARG NAME' lines; '--build-arg' names on the page: %d; on the page and not in the recipe: %s; in the recipe and not on the "
        "page: %s; without a line in %s: %s" % (
            DOCKERFILE, "NOT there as committed," if df is None else len(want), len(args), sorted(set(args) - set(want)) or "none",
            sorted(set(want) - set(args)) or "none", PINS if pins is not None else PINS + " (NOT there as committed)", unpinned or "none"))

    sc = repo_file(SCRIPT)
    usage = re.search(r"^usage\(\) \{ echo \"usage: bash \S+ (.*)$", sc or "", re.M)
    takes = re.findall(r"\[(--[a-z-]+)", usage.group(1)) if usage else []
    names = next((w.split("|") for w in (usage.group(1).split() if usage else []) if "|" in w), [])
    flat, _ = pagebind.prose_text(prose)
    asked = sorted(set(re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", flat)))
    in_cmd = {w for c in bf.commands for w in c.split()}
    bad = [o for o in asked if o not in takes and o not in in_cmd]
    said_names = re.findall(r"^\s*- `([^`\s]+)` (?:runs|is)\b", "\n".join(prose), re.M)
    badn = [x for x in said_names if x not in names]
    chk("options", sc is not None and usage is not None and names != [] and said_names != [] and not bad and not badn,
        "%s: %s; its usage line takes %s and the names %s; '--' words of the prose it does not take: %s; names the page says it runs: %s, "
        "not its names: %s" % (SCRIPT, "a committed file" if sc is not None else "NOT there as committed",
                              " ".join(takes) or "(no usage line)", "|".join(names) or "(none)", bad or "none", " ".join(said_names) or "(none)",
                              badn or "none"))
    chk("numbers", n_num == n_ok and all(ok for ok, _ in numbers),
        "%d of %d numbers of the prose are bound to a named value and equal to it" % (n_ok, n_num))
    found = pagebind.placeholders(page) + (["@@"] if "@@" in page else [])
    chk("no-placeholder", not found, "placeholders left: %s" % (found or "none"))
    n = len(visible.split())
    chk("length", 0 < n <= 900, "visible text: %d words (limit: at most 900)" % n)
    wrong = res.count(False)
    print("RUNPAGE checks=%d ok=%d wrong=%d words=%d verdict=%s" % (len(res), len(res) - wrong, wrong, n, "PASS" if wrong == 0 else "FAIL"))
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
