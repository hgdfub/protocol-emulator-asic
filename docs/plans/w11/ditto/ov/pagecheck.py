#!/usr/bin/env python3
"""ov/pagecheck.py (W11-DITTO "after B9", second part, 2026-12-23): docs/public/ditto.md, the overview page of
Ditto, held to the sources its numbers come from, so that no page of the set states a number that is bound to
nothing.

usage: pagecheck.py [PAGE] [--bind BINDFILE]
PAGE: docs/public/ditto.md unless given. BINDFILE: docs/plans/w11/ditto/ov/page-bind.txt unless given: values,
phrases, names and commands by the rules of docs/plans/w11/ditto/pagebind.py, and three keywords of this checker:
  run NAME = PATH      a recorded run of a demonstration as a source of values: NAME is d1, d3, b4 or b7, PATH a
                       directory (or, for d1, the recorded output file: its values have the PATH 'output') under
                       docs/plans/w11/ditto/
  held PATH :: TEXT    TEXT (an identifier or a formula that holds a letter, e.g. `ui_in[4:0]`) stands verbatim in
                       the committed file PATH and on the page; its digits are then bound
  open TEXT            a placeholder of the page that is left open on purpose; TEXT is how it begins, after "["
Sources of the values: 'file' = a committed file of this repository, and the runs of the 'run' lines. The numbers
of the demonstrations come from the runs the three demonstration pages are held to: a 'run' line is accepted only
if the one command, docs/plans/w11/ditto/run-demos.sh as committed, gives that path to a page check.
Checks, one line 'DITTOPAGE ok|wrong <name>: ...' (fail-closed):
  sources         the four runs are declared, each once; run-demos.sh is a committed file and holds each path
                  ("$W/..." on a line that calls a pagecheck.py); every file of a run that a value is read from is
                  a file git tracks, unchanged
  lines           comments and fenced blocks are closed; a comment is the draft note that opens the page or a
                  source pointer ('<!-- src: ...'), and holds no "|" and no fence (its digits are not checked: the
                  pointers are removed when the public repository is assembled); nothing follows a comment's end
                  on its line; no comment opens inside a comment (the first was not closed and would hide the text
                  up to the end of the next). Unlike on the demonstration pages, a line of text may hold "|" (the page writes
                  an absolute value so): every line is under the number rule whatever markdown makes of it
  numbers         every digit of the visible text, table cells included (a row is read as text, its cells parted
                  by " | "), lies in a bound slot, a held text or a declared name, and every bound word is equal to
                  its value; a value read from the page itself is refused; a held text must stand in its file and
                  on the page (lines 'DITTOPAGE number ...', 'DITTOPAGE number RED ...')
  commands        every non-blank fenced line is a 'command' line of the binding file; every text in backquotes
                  that begins with 'bash ' is the command of one of the three demonstration pages (a 'command'
                  line of d1/, d3/ or b7/page-bind.txt)
  demonstrations  the page says "Three demonstrations", links each of the three demonstration pages and the page
                  that says how to run them, and gives each page's command
  links           every link target is an anchor of this page or a file beside the page (docs/public/), without
                  blanks; an anchor (also of a file beside the page) is the anchor of one of the file's headings
                  (a wrong section number in an anchor is red)
  placeholders    the placeholders of the visible text are exactly those the binding file declares open (each
                  stands on the page once)
Last line 'DITTOPAGE checks=7 ok=K wrong=M numbers=A/B open_placeholders=P verdict=PASS|FAIL'; exit 0 iff PASS.
Nothing is written under the repository: no bytecode cache, no refresh of git's index (pagebind.py)."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True     # nothing is written under the tree that is read (after B9, A1)
sys.path.insert(0, os.path.join(HERE, ".."))
import pagebind  # noqa: E402

_COMMITTED, _ASKED = pagebind.committed, {}


def committed_once(path):
    """pagebind.committed, asked once per path in a run of this checker (some ninety values are read from a dozen
    files, and each question is five calls of git)"""
    if path not in _ASKED:
        _ASKED[path] = _COMMITTED(path)
    return _ASKED[path]


pagebind.committed = committed_once
DITTO = "docs/plans/w11/ditto"
SCRIPT = DITTO + "/run-demos.sh"
PAGEREL = "docs/public/ditto.md"
DEMOS = (("d1", "demo-time-travel.md"), ("d3", "demo-decode-many.md"), ("b7", "demo-shadow-defect.md"))
RUNPAGE = "demo-run.md"


def text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def anchors(md):
    """the anchors of a markdown file's headings (lower case, punctuation dropped, blanks to hyphens)"""
    cls, _ = pagebind.classify(md)
    out = set()
    for c, l in cls:
        if c == "heading":
            t = l.lstrip().lstrip("#").strip().lower()
            out.add(re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", t)))
    return out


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
    if len(argv) > 1:
        print(__doc__, file=sys.stderr)
        return 2
    pagefile = argv[0] if argv else os.path.join(pagebind.ROOT, PAGEREL)
    page = text(pagefile)
    res = []

    def chk(name, ok, what):
        res.append(bool(ok))
        print("DITTOPAGE %s %s: %s" % ("ok" if ok else "wrong", name, what))

    # the recorded runs: declared in the binding file, and the ones the one command gives to the page checks
    script = text(os.path.join(pagebind.ROOT, SCRIPT)) if pagebind.committed(SCRIPT) else None
    calls = [l for l in (script or "").split("\n") if "pagecheck.py" in l]
    bf = pagebind.Bind(opt["--bind"], {}, {})
    runs, runerr = {}, []
    for kw, rest in bf.other:
        if kw != "run":
            continue
        m = re.fullmatch(r"(d1|d3|b4|b7)\s+=\s+(%s/[\w./-]+)" % re.escape(DITTO), rest.strip())
        if not m or m.group(1) in runs or ".." in m.group(2).split("/"):
            runerr.append("not 'run d1|d3|b4|b7 = %s/PATH', or the name is given twice: %s" % (DITTO, rest[:60]))
        elif not any('"$W/%s"' % m.group(2)[len(DITTO) + 1:] in l for l in calls):
            runerr.append("%s: %s gives no page check the path %s" % (m.group(1), SCRIPT, m.group(2)))
        else:
            runs[m.group(1)] = m.group(2)
    for src, rel in runs.items():
        full = os.path.join(pagebind.ROOT, rel)
        bf.sources[src] = {"output": full} if os.path.isfile(full) else full
    read, own = [], []
    for name, d in sorted(bf.values.items()):
        if d[0] in runs:
            read.append(runs[d[0]] if d[1] == "output" else runs[d[0]] + "/" + d[1])
        if d[0] == "file" and os.path.normpath(d[1]) == PAGEREL:
            own.append(name)
    loose = sorted({p for p in read if not pagebind.committed(p)})
    chk("sources", script is not None and len(runs) == 4 and not runerr and not loose,
        "%s: %s; declared runs that it gives to a page check: %s; not accepted: %s; files of those runs that values are read from: %d, "
        "not tracked or changed: %s" % (SCRIPT, "a committed file" if script is not None else "NOT there as committed",
                                        ", ".join("%s=%s" % (k, v[len(DITTO) + 1:]) for k, v in sorted(runs.items())) or "none",
                                        runerr or "none", len(set(read)), loose or "none"))

    visible, prose, rows, blocks, closed, problems = pagebind.split_page(page)
    cls, _ = pagebind.classify(page)
    comments, cur = [], None
    for c, l in cls:                                   # the comments, each as one text
        if c == "comment":
            cur = (cur + "\n" + l) if cur is not None else l
            if "-->" in l:
                comments.append(cur)
                cur = None
    if cur is not None:
        comments.append(cur)
    notsrc = [c.strip()[:50] for i, c in enumerate(comments)
              if not (c.lstrip().startswith("<!-- src:") or (i == 0 and c.lstrip().startswith("<!-- DRAFT for the public repository")))]
    nested = [c.strip()[:50] for c in comments if c.count("<!--") != 1]
    hard = [p for p in problems if not re.fullmatch(
        r"line \d+: (?:a comment holds a digit|a line of text holds '\|' \(markdown may read it as a row of a table\)): .*", p, re.S)]
    chk("lines", closed and not hard and not notsrc and not nested,
        "comments and fences: %s; comments: %d, not a source pointer ('<!-- src:') nor the draft note that opens the page: %s; "
        "a comment that opens inside a comment (the first is not closed and hides the text between them): %s"
        % ("; ".join(hard) or "in order", len(comments), notsrc or "none", nested or "none"))

    # numbers: prose and table cells; held texts from their files
    held, herr, placeholders_open = [], [], []
    for kw, rest in bf.other:
        if kw == "held":
            pr = rest.split(" :: ", 1)
            lit = pr[1].strip() if len(pr) == 2 else ""
            path = pr[0].strip()
            if len(pr) != 2 or not re.search(r"[A-Za-z]", lit) or not re.search(r"\d", lit):
                herr.append("held %s: not 'held PATH :: TEXT' with a letter and a digit in TEXT" % rest[:60])
            elif os.path.normpath(path) == PAGEREL or os.path.isabs(path) or ".." in path.split("/") or not pagebind.committed(path):
                herr.append("held %s: %s is not a committed file of this repository other than the page" % (lit, path))
            elif lit not in text(os.path.join(pagebind.ROOT, path)):
                herr.append("held %s: the text does not stand in %s" % (lit, path))
            elif lit not in page:
                herr.append("held %s: the text does not stand on the page (the binding file is stale)" % lit)
            else:
                held.append(lit)
        elif kw == "open":
            placeholders_open.append(" ".join(rest.split()))
        elif kw == "run":
            pass
        else:
            herr.append("the binding file has a line this checker does not know: %s %s" % (kw, rest[:40]))
    cells = [" | ".join(c.strip() for c in r.strip().strip("|").split("|")) for r in rows]
    numbers, bound, n_num, n_ok = bf.check_prose(prose + cells, held)
    for ok, what in numbers:
        print("DITTOPAGE number %s%s" % ("" if ok else "RED ", what))
    for e in herr:
        print("DITTOPAGE number RED %s" % e)
    for n in own:
        print("DITTOPAGE number RED the value %s is read from the page itself" % n)
    unused = sorted(n for n in bf.values if n not in bound and not any(re.search(r"(?<![A-Za-z0-9_.])%s(?![A-Za-z0-9_.])" % re.escape(n), d[1])
                                                                     for d in bf.values.values() if d[0] == "calc"))
    for n in unused:
        print("DITTOPAGE number RED the value %s of the binding file is bound to no word of the page (or not equal everywhere)" % n)
    nums_ok = n_num == n_ok and all(ok for ok, _ in numbers) and not herr and not own and not unused and n_num > 0
    chk("numbers", nums_ok, "%d of %d numbers of the text and the tables are bound to a named value and equal to it; held texts: %d; "
        "problems of the binding file: %d" % (n_ok, n_num, len(held), len(herr) + len(own) + len(unused)))

    # commands
    fenced = [l for b in blocks for l in b if l.strip()]
    notcmd = bf.check_commands(blocks)
    demo_cmd = {}
    for d, _ in DEMOS:
        b = "%s/%s/page-bind.txt" % (DITTO, d)
        for l in (text(os.path.join(pagebind.ROOT, b)).split("\n") if pagebind.committed(b) else []):
            if l.startswith("command "):
                demo_cmd.setdefault(l[len("command "):].rstrip(), d)
    flat, _ = pagebind.prose_text(prose)
    quoted = re.findall(r"`(bash [^`]*)`", flat)
    foreign = [q for q in quoted if q not in demo_cmd]
    chk("commands", not notcmd and not foreign,
        "fenced lines: %d, not a declared command: %s; commands in backquotes: %d, not the command of a demonstration page: %s"
        % (len(fenced), notcmd[:3] or "none", len(quoted), foreign[:3] or "none"))

    # the three demonstrations
    targets = re.findall(r"\]\(([^)]*)\)", page)
    lacking = [p for _, p in DEMOS if p not in targets] + ([RUNPAGE] if RUNPAGE not in targets else [])
    nocmd = [d for d, _ in DEMOS if d not in {demo_cmd[q] for q in quoted if q in demo_cmd}]
    three = re.search(r"^Three demonstrations\b", visible, re.M) is not None
    chk("demonstrations", three and not lacking and not nocmd,
        "the page %s 'Three demonstrations'; pages not linked: %s; demonstrations whose command is not given: %s"
        % ("says" if three else "does NOT say", lacking or "none", nocmd or "none"))

    # links
    pdir = os.path.join(pagebind.ROOT, "docs", "public")
    badlink, n_anchor = [], 0
    for t in targets:
        f, _, a = t.partition("#")
        if re.search(r"\s", t) or "/" in f or (f and not os.path.isfile(os.path.join(pdir, f))) or (not f and not a):
            badlink.append(t)
        elif a:
            n_anchor += 1
            if a not in anchors(text(os.path.join(pdir, f)) if f else page):
                badlink.append(t)
    chk("links", not badlink, "link targets: %d, %d with an anchor; not a file beside the page (docs/public/) or not the anchor of a "
        "heading: %s" % (len(targets), n_anchor, badlink[:4] or "none"))

    # placeholders
    vis1 = " ".join(visible.split())
    marks = [m.start() for m in re.finditer(r"\[PLACEHOLDER", vis1)]
    declared = [(o, vis1.count("[" + o)) for o in placeholders_open]
    stale = [o[:40] for o, k in declared if k != 1]
    others = pagebind.placeholders(_without(vis1, placeholders_open))
    chk("placeholders", not stale and len(marks) == len(placeholders_open) and not others,
        "placeholders in the visible text: %d, %d declared open in the binding file; declared and not on the page exactly once: %s; "
        "not declared open: %s" % (len(marks), len(placeholders_open), stale or "none", others[:3] or "none"))
    wrong = res.count(False)
    print("DITTOPAGE checks=%d ok=%d wrong=%d numbers=%d/%d open_placeholders=%d verdict=%s"
          % (len(res), len(res) - wrong, wrong, n_ok, n_num, len(marks), "PASS" if wrong == 0 else "FAIL"))
    return 0 if wrong == 0 else 1


def _without(vis, declared):
    """the visible text without the declared open placeholders (each from its '[' to the next ']')"""
    for o in declared:
        i = vis.find("[" + o)
        if i >= 0:
            j = vis.find("]", i)
            vis = vis[:i] + vis[(j + 1 if j >= 0 else len(vis)):]
    return vis


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
