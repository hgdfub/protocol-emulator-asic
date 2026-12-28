#!/usr/bin/env python3
"""Tests of ov/pagecheck.py, the page check of docs/public/ditto.md (W11-DITTO "after B9", second part, 2026-12-23).
From the repository root:  python3 -I -B docs/plans/w11/ditto/ov/test_pagecheck.py
Last line: 'DITTOPAGETEST SUMMARY tests=N pass=P fail=F'. The page, the binding file and the sources are the
committed ones; altered copies of the page and of the binding file are made in a temporary directory, nothing under
the repository is written."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
TOOL = os.path.join(HERE, "pagecheck.py")
BIND = os.path.join(HERE, "page-bind.txt")
PAGE = os.path.join(ROOT, "docs", "public", "ditto.md")
TMP = tempfile.mkdtemp(prefix="dittopage-")


def rd(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def wr(text, name="page.md"):
    d = tempfile.mkdtemp(dir=TMP)
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def ed(text, old, new, count=1):
    assert text.count(old) == count, "the edit does not apply: %r occurs %d times" % (old, text.count(old))
    return text.replace(old, new)


def check(page=None, bind=None, cwd=ROOT):
    args = [sys.executable, "-I", TOOL, PAGE if page is None else page] + ([] if bind is None else ["--bind", bind])
    p = subprocess.run(args, capture_output=True, text=True, cwd=cwd, timeout=600)
    return p.returncode, p.stdout + p.stderr


class Page(unittest.TestCase):
    def green(self, res):
        rc, out = res
        self.assertEqual(rc, 0, out[-3000:])
        self.assertRegex(out.strip().split("\n")[-1], r"^DITTOPAGE checks=(\d+) ok=\1 wrong=0 numbers=(\d+)/\2 open_placeholders=\d+ verdict=PASS$")
        return out

    def red(self, res, *names):
        rc, out = res
        self.assertEqual(rc, 1, out[-3000:])
        self.assertNotIn("Traceback", out)
        self.assertRegex(out.strip().split("\n")[-1], r"^DITTOPAGE checks=\d+ ok=\d+ wrong=[1-9]\d* numbers=\d+/\d+ open_placeholders=\d+ verdict=FAIL$")
        for n in names:
            self.assertIn("DITTOPAGE wrong %s:" % n, out, out[-3000:])
        return out

    def page(self, old, new, *names, count=1):
        return self.red(check(wr(ed(rd(PAGE), old, new, count))), *names)

    def test_01_the_committed_page_is_green(self):
        out = self.green(check())
        self.assertNotIn("DITTOPAGE number RED", out)
        self.green(check(cwd=TMP))

    def test_02_a_number_of_a_demonstration_that_is_not_the_runs(self):
        self.page("(359\nof 359 words, same SHA-256)", "(358\nof 359 words, same SHA-256)", "numbers")
        self.page("(360, 360 and 288 words)", "(360, 360 and 289 words)", "numbers")
        self.page("walks back from word 14 (0555,", "walks back from word 14 (0554,", "numbers")
        self.page("the engine's sample (13496)", "the engine's sample (13495)", "numbers")
        self.page("184 seconds in the recorded run", "148 seconds in the recorded run", "numbers")
        self.page("first bit: 15\nfields", "first bit: 16\nfields", "numbers")
        self.page("(44 comparisons)", "(45 comparisons)", "numbers")

    def test_03_a_number_of_the_other_sections(self):
        self.page("its 13 external input pins", "its 14 external input pins", "numbers")
        self.page("(`ui_in[4:0]`, `uio_in[7:0]`)", "(`ui_in[5:0]`, `uio_in[7:0]`)", "numbers")
        self.page("5.0 million words per second", "5.5 million words per second", "numbers")
        self.page("about 0.1 s of an idle bus", "about 0.2 s of an idle bus", "numbers")
        self.page("T1 and T4 hold only up to 192 and 106 cycles", "T1 and T4 hold only up to 192 and 160 cycles", "numbers")
        self.page("each of the 350 judged protocol runs (311 and 39)", "each of the 351 judged protocol runs (311 and 39)", "numbers")
        self.page("[Verification, sections 5 and 6]", "[Verification, sections 5 and 7]", "numbers")
        self.page("USENIX\nATC 2017)", "USENIX\nATC 2018)", "numbers")
        self.page("    state(t+1) = f(state(t), M(t), OP(t))", "    state(t+2) = f(state(t), M(t), OP(t))", "numbers")

    def test_04_a_number_in_a_table(self):
        self.page("no counterexample within 192 cycles from reset", "no counterexample within 129 cycles from reset", "numbers")
        self.page("QuickCheck: 7,496 and 13 cases, 0 bad", "QuickCheck: 7,496 and 13 cases, 1 bad", "numbers")
        self.page("| 372 of 372; 10,179 checkpoints | 0 |", "| 372 of 372; 10,197 checkpoints | 0 |", "numbers")
        self.page("| 311 of 311; 9,925 checkpoints | 0 |", "| 311 of 311; 9,925 checkpoints | 2 |", "numbers")
        self.page("| 39 of 39 (8, 12 and 19) | 0 |", "| 39 of 39 (8, 13 and 19) | 0 |", "numbers")
        self.page("| 361 of 361, and 6 of 6 for USB rows added later | 0 |", "| 360 of 361, and 6 of 6 for USB rows added later | 0 |", "numbers")
        self.page("| T7 | the tape encoder and decoder are inverses |", "| T7 | the tape encoder and decoder are inverses |\n| T8 | a new part | bounded: 55 cycles |", "numbers")

    def test_05_a_number_bound_to_nothing(self):
        self.page("## Limits", "The recorder has 9 states.\n\n## Limits", "numbers")
        self.page("## Limits", "<p>It took 3 days.</p>\n\n## Limits", "numbers")
        self.page("It adds\n*checkpoints*", "It adds, every 4096 cycles,\n*checkpoints*", "numbers")

    def test_06_comments_are_source_pointers_only(self):
        self.page("## Limits", "<!-- it was 371 before -->\n\n## Limits", "lines")
        self.page("## Limits", "<!-- src: a table: | A | B | -->\n\n## Limits", "lines")
        self.page("## Limits", "<!-- src: not closed\n\n## Limits", "lines")
        t = rd(PAGE)
        self.green(check(wr(ed(t, "## Limits", "<!-- src: docs/specs/tape.md 12.1, lines 100-120 -->\n\n## Limits"))))

    def test_07_fenced_lines_are_declared_commands(self):
        self.page("## Prior art", "```\npython3 tools/ditto/runs.py --out OUT\n```\n\n## Prior art", "commands")
        self.page("## Prior art", "```\nnot closed\n\n## Prior art", "lines")

    def test_08_the_commands_are_the_demonstrations_own(self):
        self.page("`bash docs/plans/w11/ditto/d3/run-d3.sh`", "`bash docs/plans/w11/ditto/d3/run-d4.sh`", "commands")
        self.page("Command: `bash docs/plans/w11/ditto/b7/run-b7.sh`.", "Command: `bash docs/plans/w11/ditto/b7/b7s2-incont.sh`.", "commands")

    def test_09_links_lead_to_pages_of_the_set(self):
        self.page("[running the demonstrations](demo-run.md).\n\n###", "[running the demonstrations](demo-runs.md).\n\n###", "links")
        self.page("Page: [Time travel](demo-time-travel.md).", "Page: [Time travel]( demo-time-travel.md ).", "links")

    def test_10_placeholders_are_the_declared_open_ones(self):
        # 2026-12-24 (the pages for a reader of the public repository): the page's two placeholders are filled, so
        # the committed binding file declares none open. Before, this test held the committed page to "2 declared
        # open" and took the freeze-test placeholder out of it; the same three red cases are made now with a
        # binding file that declares one open, and the accepted case with it.
        out = self.green(check())
        self.assertRegex(out, r"DITTOPAGE ok placeholders: placeholders in the visible text: 0, 0 declared open")
        self.page("## Prior art", "[PLACEHOLDER: a new one.]\n\n## Prior art", "placeholders")
        self.page("## Prior art", "The number is TBD.\n\n## Prior art", "placeholders")
        t = rd(PAGE)
        opened = wr(rd(BIND) + "\nopen PLACEHOLDER: a new one\n", "page-bind.txt")
        marked = ed(t, "## Prior art", "[PLACEHOLDER: a new one.]\n\n## Prior art")
        out = self.green(check(wr(marked), bind=opened))                              # declared open, on the page once
        self.assertRegex(out, r"DITTOPAGE ok placeholders: placeholders in the visible text: 1, 1 declared open")
        self.red(check(bind=opened), "placeholders")                                  # a declared one is gone: the binding file is stale
        self.red(check(wr(marked.replace("## Prior art", "[PLACEHOLDER: a new one.]\n\n## Prior art")), bind=opened), "placeholders")   # twice on the page

    def test_11_the_three_demonstrations_are_there(self):
        self.page("Page: [Someone else's defect](demo-shadow-defect.md). Command: `bash docs/plans/w11/ditto/b7/run-b7.sh`.", "", "demonstrations")
        self.page("Three demonstrations, each with its own page", "Two demonstrations, each with its own page", "demonstrations")

    def test_12_the_binding_file(self):
        b = rd(BIND)
        self.red(check(bind=os.path.join(TMP, "none.txt")), "numbers")
        old = [l for l in b.split("\n") if l.startswith("value pins ")]
        self.assertEqual(len(old), 1)
        self.red(check(bind=wr(b.replace(old[0], "value pins = file docs/specs/tape.md :: its (\\d+) external input pins of nothing"), "page-bind.txt")), "numbers")
        held = [l for l in b.split("\n") if l.startswith("held ") and "ui_in[4:0]" in l]
        self.assertEqual(len(held), 1)
        self.red(check(bind=wr(b.replace(held[0], held[0].replace("ui_in[4:0]", "ui_in[6:0]")), "page-bind.txt")), "numbers")   # not in the source
        self.red(check(bind=wr(b + "\nheld docs/specs/tape.md :: 16\n", "page-bind.txt")), "numbers")             # a bare number is no held text
        self.red(check(bind=wr(b + "\nvalue me = file docs/public/ditto.md :: words \\((\\d+), 360 and\n", "page-bind.txt")), "numbers")   # the page as its own source


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    shutil.rmtree(TMP, ignore_errors=True)
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("DITTOPAGETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
