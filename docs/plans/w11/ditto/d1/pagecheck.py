#!/usr/bin/env python3
"""W11-DITTO-D1: the public page of the "time travel" demonstration against the recorded output of the run it names.

  pagecheck.py --page docs/public/demo-time-travel.md --raw RECORDED_OUTPUT_FILE [OTHER_FILE...] [--max-words 900]
               [--bind docs/plans/w11/ditto/d1/page-bind.txt] [--quiet]
From any working directory (paths of the binding file are taken from the repository this file lies in); standard
library and git. The first --raw file is the recorded output the page is held to; it must lie at
<RUN>/out/d1/<NAME>.txt (as docs/plans/w11/ditto/d1/raw/d1-j4/out/d1/d1-fresh.txt does). Further files must lie under
the same <RUN> directory and are not read. HTML comments are not visible text.

Checks (fix 1 and fix 2, 2026-12-22; the rule is fail-closed: what is not held to the run is red, and a check does
not say ok for a record that is missing, cut, of another run or at odds with itself):
  lines           every line of the page file belongs to one class (fenced line, comment line, table row, heading,
                  prose: the rules are the description of docs/plans/w11/ditto/pagebind.py) and each class is owned:
                  this page declares no table, so any table row (a line whose first non-blank character is "|") is
                  red; a comment that holds "|", a fence marker or a digit of any script is red; a comment that
                  shares a line with other text, or a comment or fenced block left open, is red; a line of text
                  that holds "|" anywhere is red (markdown may read it as a row)
  words           the visible text has fewer than --max-words words (fence markers not counted)
  names-run       the visible text names the run and its output file (the words bound to run.name = <RUN> and
                  run.output = out/d1/<NAME>.txt, see 'numbers'), every further --raw file is of that run, and no path
                  'd1/raw/<other>' stands anywhere in the page, comments included. The record says the same: the
                  first line of <RUN>/console.txt names the run ('... run <RUN>,'), every path '/work/X/' of the
                  recorded output (at least one) and of every other file under <RUN> (.gz files unpacked) has
                  X = <RUN>, and every '/work/<RUN>/src/out/d1/Y/' of the recorded output has Y = <NAME>
  run-green       the recorded output holds one 'D1 SUMMARY' line, its last line, with expect=N/N (N > 0), cause=ok,
                  replay=ok, red=none, checks=PASS, freeze-test=ok, plant=none, verdict=PASS; one line
                  'D1CHECK SUMMARY expect=N/N cause=ok replay=ok red=none verdict=PASS' with the same N; no
                  'D1CHECK' line that is not 'D1CHECK ok' or that summary; and 'D1CHECK ok' once each for the full
                  list expect-word, expect-push, expect-pc, expect-rx, expect-tick, expect-walk, expect-cmp,
                  expect-line, cause-14, cause-14-tape, cause-15, control, replay, and for no other name but 'files'
                  (once: the check that check_d1.py has since fix 2; the recorded run d1-j4 is older and has none)
  judge           the recorded output is what the judge says of the run's own query files: check_d1.py beside this
                  checker, run again on the directory <RUN>/out/d1/<NAME>/ (the query outputs the run left, beside
                  its output file) with EXPECT.txt beside this checker, ends with exit status 0, and the lines it
                  prints are the lines of the recorded output of each of its kinds, in the same order: the lines
                  that begin 'D1 WALK', 'D1 WORDS', 'D1 NOTE', 'D1 CMP' and 'D1CHECK ' (lines 'D1CHECK ok files'
                  apart, on both sides: the recorded run d1-j4 is older than that check). An output file without
                  its query directory, or one that says another thing than its query files, is red
  tapes           for every line 'tape LABEL PATH' of the binding file: the recorded output's line 'D1 tapes: ...
                  LABEL <16 hex digits> ...' gives the first digits of the sha256 of the tape the run read, and the
                  file PATH in the checked tree has that sha256 and is the file as committed (a recording changed
                  after the run is red); the binding file must hold such a line for TA and for T0
  excerpt         every fenced block that is not the command block is one excerpt that the binding file declares, each
                  declared excerpt at most once: 'excerpt table HEAD :: rows K...' = of the table the output prints
                  after its line 'D1 WALK HEAD' (the lines 'D1 WALK ...' up to the next 'D1 WALK word'), the rows whose
                  first cell is K, each once, in the output's order, and no other line; 'excerpt block HEAD :: lines N'
                  = the N lines after the one output line that starts with HEAD. Lines are compared verbatim up to
                  trailing blanks; a page line may carry the script's prefix 'D1 WALK '.
  commands        the block whose first line starts with "bash " holds the reader's commands: each of its lines is,
                  verbatim, a 'command' line of the binding file, and stands once; there is one such block. Every
                  other fenced block (opened by three backquotes or three tildes, indented or not) is an excerpt
  numbers         every number of the prose is bound to one named value and equal to it, and a number bound to nothing
                  is red: the rules of docs/plans/w11/ditto/pagebind.py (its description), with the binding file
                  d1/page-bind.txt. Sources of values: 'run output' = the recorded output file; 'file PATH' = a file
                  git tracks, unchanged in the checked tree. Given by this checker: run.name, run.output.
  no-placeholder  none of PLACEHOLDER, TBD, TODO, FIXME, a run of three or more X (XXX, XXXX), "??", "{{...}}",
                  "[...FILLS...]", in any letter case, in the visible text or in a comment
  order           for the binding file's line 'order EXPECTATION before TOOLFILE...': the last commit that changed
                  EXPECTATION is earlier, by commit time, than the first commit of each TOOLFILE (the commit that
                  added it) and is an ancestor of it, and EXPECTATION in the working tree is the committed file
                  (git log, git diff); and every 'require TEXT' line of the binding file stands in the visible text
                  (the sentence that says what the order rests on). Commit times of the development repository:
                  nothing was published in between, and the check says no more than that. Also: the N of the run's
                  'expect=N/N' is the number of lines 'E <kind> ...' of EXPECTATION in the checked tree, the lines
                  'E origin ...' apart (a run that was compared with a shorter or longer expectation is red).
Lines "PAGECHECK ok|RED <name> <detail>", "PAGECHECK number <word> = <value name> (<where it is read>)", last
"PAGECHECK SUMMARY words=N excerpt_lines=A/B numbers=C/D red=<names|none> verdict=PASS|RED"; exit 0 iff PASS.
Nothing is written under the repository (after B9, A1, 2026-12-23): no bytecode cache (this file's import of
pagebind.py; check_d1.py is started with -I -B) and no refresh of git's index (GIT_OPTIONAL_LOCKS=0).
"""
import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True     # nothing is written under the tree that is read (after B9, A1)
sys.path.insert(0, os.path.join(HERE, ".."))
import pagebind  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--page", required=True)
ap.add_argument("--raw", required=True, nargs="+")
ap.add_argument("--max-words", type=int, default=900)
ap.add_argument("--bind", default=os.path.join(HERE, "page-bind.txt"))
ap.add_argument("--quiet", action="store_true", help="do not list the numbers that are bound and equal")
A = ap.parse_args()
red = []


def check(ok, name, detail):
    if not ok:
        red.append(name)
    print("PAGECHECK %s %s %s" % ("ok" if ok else "RED", name, detail))


def git(*args):
    p = subprocess.run(["git", *args], capture_output=True, text=True, cwd=pagebind.ROOT, timeout=120, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    return p.returncode, p.stdout.strip()


page = open(A.page, encoding="utf-8").read()
visible, prose, rows, blocks, closed, problems = pagebind.split_page(page)
try:
    raw = [l.rstrip() for l in open(A.raw[0], encoding="utf-8", errors="replace").read().split("\n")]
except OSError:
    raw = []
parts = os.path.abspath(A.raw[0]).split(os.sep)
placed = len(parts) >= 5 and parts[-3:-1] == ["out", "d1"]
run_name = parts[-4] if placed else None
run_dir = os.sep.join(parts[:-3]) if placed else None
bf = pagebind.Bind(A.bind, {"run": {"output": A.raw[0]}},
                   {"run.name": run_name, "run.output": "out/d1/" + parts[-1] if placed else None})

check(closed and not problems and not rows, "lines", "table rows: %d (this page declares no table: %s); comments and fences: %s"
      % (len(rows), "none may stand" if not rows else "first: %s" % rows[0].strip()[:50], "; ".join(problems) or "in order"))
n_words = sum(len(l.split()) for l in visible.split("\n") if not l.startswith("```"))
check(n_words < A.max_words, "words", "visible words: %d (limit: fewer than %d)" % (n_words, A.max_words))

# ---------------------------------------------------------------- the excerpts and the reader's commands
decl = []                                  # (text of the declaration, lines of the recorded output or None)
for kw, rest in bf.other:
    if kw != "excerpt":
        continue
    m = re.fullmatch(r"table (.+?) :: rows (.+)", rest)
    b = re.fullmatch(r"block (.+?) :: lines (\d+)", rest)
    want = None
    if m:
        head = [i for i, l in enumerate(raw) if l.startswith("D1 WALK " + m.group(1))]
        if len(head) == 1:
            tab = []
            for l in raw[head[0] + 1:]:
                if not l.startswith("D1 WALK ") or l.startswith("D1 WALK word "):
                    break
                tab.append(l[len("D1 WALK "):])
            keys = m.group(2).split()
            sel = [l for l in tab if l.split() and l.split()[0] in keys]
            if sorted(l.split()[0] for l in sel) == sorted(keys):
                want = sel
    elif b:
        head = [i for i, l in enumerate(raw) if l.startswith(b.group(1))]
        if len(head) == 1 and head[0] + int(b.group(2)) < len(raw):
            want = raw[head[0] + 1:head[0] + 1 + int(b.group(2))]
    decl.append((rest, want))
cmd_blocks = [b for b in blocks if b and b[0].startswith("bash ")]
n_ex = n_ex_ok = 0
used = set()
for b in blocks:
    if b and b[0].startswith("bash "):
        continue
    got = [l[len("D1 WALK "):] if l.startswith("D1 WALK ") else l for l in b if l.strip()]
    n_ex += len(got)
    hit = next((i for i, (_t, want) in enumerate(decl) if want is not None and want == got and i not in used), None)
    if hit is not None:
        used.add(hit)
        n_ex_ok += len(got)
    else:
        near = max((w for _t, w in decl if w is not None), key=lambda w: len(set(w) & set(got)), default=[])
        print("PAGECHECK RED excerpt a fenced block of %d lines is not a declared excerpt of the recorded output, line for line; "
              "lines of the block that are not in the nearest one: %s; lines of that excerpt missing or out of place: %d"
              % (len(got), [l[:40] for l in got if l not in near][:3], sum(1 for i, l in enumerate(near) if i >= len(got) or got[i] != l)))
bad_decl = [t for t, w in decl if w is None]
check(n_ex == n_ex_ok and n_ex > 0 and not bad_decl, "excerpt", "%d of %d excerpt lines are the declared rows of the recorded output, in its order%s"
      % (n_ex_ok, n_ex, "" if not bad_decl else "; not found in the output: %s" % bad_decl))
loose = bf.check_commands(cmd_blocks)
check(len(cmd_blocks) == 1 and not loose, "commands", "%d command block(s); lines that are not a command of the binding file: %s"
      % (len(cmd_blocks), loose or "none"))

# ---------------------------------------------------------------- the numbers
res, bound, n_num, n_num_ok = bf.check_prose(prose)
for ok, text in res:
    if not ok:
        print("PAGECHECK RED number %s" % text)
    elif not A.quiet:
        print("PAGECHECK number %s" % text)
check(n_num == n_num_ok and n_num > 0 and all(ok for ok, _ in res), "numbers",
      "%d of %d numbers of the prose are bound to a named value and equal to it" % (n_num_ok, n_num))

# ---------------------------------------------------------------- the run: named, the one checked, green
others = sorted({x for x in re.findall(r"d1/raw/([0-9A-Za-z_.\-]+)", page) if x != run_name})
strangers = [f for f in A.raw[1:] if not placed or os.path.commonpath([os.path.abspath(f), run_dir]) != run_dir]
try:
    con1 = open(os.path.join(run_dir, "console.txt"), encoding="utf-8", errors="replace").readline() if placed else ""
except OSError:
    con1 = ""
mc = re.search(r" run (\S+?), ", con1)
work = re.findall(r"/work/([^/\s]+)/", "\n".join(raw)) + (sorted(pagebind.work_names(run_dir)) if placed else [])
outs = re.findall(r"/work/[^/\s]+/src/out/d1/([^/\s]+)/", "\n".join(raw))
own = (placed and mc is not None and mc.group(1) == run_name and work and set(work) == {run_name}
       and set(outs) <= {parts[-1][:-4] if parts[-1].endswith(".txt") else parts[-1]})
check(placed and {"run.name", "run.output"} <= bound and not others and not strangers and own, "names-run",
      "the recorded output %s; named in the visible text: run %s, output %s; other runs named in the page: %s; files of another run: %s; "
      "the record itself: console.txt says run %s, the output's paths say %s"
      % ("is %s of run %s" % (parts[-1], run_name) if placed else "does not lie at <RUN>/out/d1/<NAME>.txt",
         "yes" if "run.name" in bound else "NO", "yes" if "run.output" in bound else "NO", others or "none", len(strangers),
         mc.group(1) if mc else "(no console.txt, or no run named in its first line)",
         ", ".join(sorted({"%s/%s" % (w, o) for w in set(work) for o in (set(outs) or {"-"})})) or "(no /work/ path)"))
last = next((l for l in reversed(raw) if l.strip()), "")
m = re.fullmatch(r"D1 SUMMARY tape=TA \d+ words, flagged: [\d,]+; expect=(\d+)/(\d+) cause=ok replay=ok red=none checks=PASS; freeze-test=ok; "
                 r"plant=none; build \d+ s, queries \d+ s, total \d+ s; verdict=PASS", last)
m_sum = m
FULL = ["expect-" + k for k in ("word", "push", "pc", "rx", "tick", "walk", "cmp", "line")] + ["cause-14", "cause-14-tape", "cause-15", "control", "replay"]
dc = [l for l in raw if l.startswith("D1CHECK ")]
oks = [l.split()[2] for l in dc if l.startswith("D1CHECK ok ") and len(l.split()) > 2]
cs = [l for l in dc if l.startswith("D1CHECK SUMMARY ")]
ms = re.fullmatch(r"D1CHECK SUMMARY expect=(\d+)/(\d+) cause=ok replay=ok red=none verdict=PASS", cs[0]) if len(cs) == 1 else None
stray = [l[:40] for l in dc if not l.startswith(("D1CHECK ok ", "D1CHECK SUMMARY "))]
n_sum = sum(1 for l in raw if l.startswith("D1 SUMMARY "))
green = (m is not None and m.group(1) == m.group(2) and int(m.group(1)) > 0 and n_sum == 1 and ms is not None
         and ms.group(1) == ms.group(2) == m.group(1) and not stray and sorted(x for x in oks if x != "files") == sorted(FULL)
         and oks.count("files") <= 1)
check(green, "run-green", "the last line of the recorded output: %s; 'D1 SUMMARY' lines: %d; its checks: %d ok of the %d of the full list%s, "
      "not ok: %s; their summary: %s"
      % (last[:200] or "(empty)", n_sum, len([n for n in FULL if oks.count(n) == 1]), len(FULL),
         "" if green else " (missing, twice or unknown: %s)" % sorted((set(FULL) ^ set(oks)) - {"files"} | {n for n in oks if oks.count(n) > 1}),
         stray or "none", cs[0][:90] if len(cs) == 1 else "%d 'D1CHECK SUMMARY' lines" % len(cs)))
qdir = os.path.join(run_dir, "out", "d1", parts[-1][:-4]) if placed and parts[-1].endswith(".txt") else ""
try:
    jp = subprocess.run([sys.executable, "-I", "-B", os.path.join(HERE, "check_d1.py"), "--out", qdir, "--expect", os.path.join(HERE, "EXPECT.txt")],
                        capture_output=True, text=True, timeout=600) if os.path.isdir(qdir) else None
except (OSError, subprocess.SubprocessError):
    jp = None
said = [l.rstrip() for l in (jp.stdout.split("\n") if jp else []) if l.strip() and not l.startswith("D1CHECK ok files ")]
have = [l for l in raw if l.strip() and not l.startswith("D1CHECK ok files ")]
KINDS = ("D1 WALK", "D1 WORDS", "D1 NOTE", "D1 CMP", "D1CHECK ")
differ = [k.strip() for k in KINDS if [l for l in said if l.startswith(k)] != [l for l in have if l.startswith(k)]]
block = said != [] and not differ and all(l.startswith(KINDS) for l in said)
check(jp is not None and jp.returncode == 0 and block, "judge", "check_d1.py run again on the query files of the run (%s): %s; its %d lines %s"
      % ("out/d1/" + os.path.basename(qdir) if qdir else "no directory", "no such directory, or it could not be run" if jp is None
         else "exit status %d" % jp.returncode, len(said), "are the lines of these kinds in the recorded output" if block
         else "are NOT the lines of the recorded output in: %s" % (", ".join(differ) or "(a line of an unknown kind)")))
tl = [l for l in raw if l.startswith("D1 tapes: ")]
tapes = dict(rest.split(None, 1) for kw, rest in bf.other if kw == "tape" and len(rest.split()) == 2)
tdet, tok = [], len(tl) == 1 and {"TA", "T0"} <= set(tapes)
for label, path in sorted(tapes.items()):
    mt = re.search(r"[ :]%s ([0-9a-f]{16})\b" % re.escape(label), tl[0]) if len(tl) == 1 else None
    have = pagebind.sha256_file(path)
    good = mt is not None and have is not None and have.startswith(mt.group(1)) and pagebind.committed(path)
    tok = tok and good
    tdet.append("%s: the run read sha256 %s..., %s %s" % (label, mt.group(1) if mt else "(not recorded)", path,
                                                           "has it and is the committed file" if good else "does NOT have it, or is not the file as committed"))
check(tok, "tapes", "; ".join(tdet) or "the binding file names no 'tape LABEL PATH', or the output has no one 'D1 tapes:' line")
found = pagebind.placeholders(page)
check(not found, "no-placeholder", "placeholders left: %s" % (found or "none"))

# ---------------------------------------------------------------- the order: the expectation before the tool
flat = " ".join(visible.split())
missing = [rest for kw, rest in bf.other if kw == "require" and " ".join(rest.split()) not in flat]
orders = [rest for kw, rest in bf.other if kw == "order"]
detail, ok = [], bool(orders)
for o in orders:
    m = re.fullmatch(r"(\S+) before (.+)", o)
    if not m:
        ok = False
        detail.append("not 'order FILE before TOOLFILE...': %s" % o)
        continue
    exp = m.group(1)
    rc, e = git("log", "-1", "--format=%H %cI", "--", exp)
    clean = pagebind.unchanged(exp, "HEAD") and pagebind.tracked(exp)
    if rc != 0 or not e:
        ok = False
        detail.append("no commit of %s" % exp)
        continue
    eh, et = e.split()
    et = et.replace("+00:00", "Z")
    detail.append("%s last changed in %s at %s%s" % (exp, eh[:9], et, "" if clean else " and CHANGED since in the working tree"))
    ok = ok and clean
    try:
        n_e = sum(1 for l in open(os.path.join(pagebind.ROOT, exp), encoding="utf-8", errors="replace") if l.startswith("E ") and not l.startswith("E origin "))
    except OSError:
        n_e = -1
    same_n = m_sum is not None and int(m_sum.group(2)) == n_e
    ok = ok and same_n
    detail.append("it holds %d lines to compare, the run compared %s%s" % (n_e, m_sum.group(2) if m_sum else "?", "" if same_n else ": NOT the same number"))
    for tool in m.group(2).split():
        rc, t = git("log", "--diff-filter=A", "--format=%H %cI", "--", tool)
        if rc != 0 or not t:
            ok = False
            detail.append("no commit adds %s" % tool)
            continue
        th, tt = t.splitlines()[-1].split()
        tt = tt.replace("+00:00", "Z")
        before = et < tt and git("merge-base", "--is-ancestor", eh, th)[0] == 0
        ok = ok and before
        detail.append("%s first committed in %s at %s: %s" % (tool, th[:9], tt, "later, and a descendant" if before else "NOT later"))
check(ok and not missing, "order", "by commit times of the development repository (nothing published in between): %s%s"
      % ("; ".join(detail) or "the binding file has no 'order' line", "" if not missing else "; the visible text does not say: %s" % missing))

v = "PASS" if not red else "RED"
print("PAGECHECK SUMMARY words=%d excerpt_lines=%d/%d numbers=%d/%d red=%s verdict=%s"
      % (n_words, n_ex_ok, n_ex, n_num_ok, n_num, ",".join(dict.fromkeys(red)) or "none", v))
sys.exit(0 if v == "PASS" else 1)
