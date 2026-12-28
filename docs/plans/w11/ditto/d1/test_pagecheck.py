#!/usr/bin/env python3
"""Tests of d1/pagecheck.py (W11-DITTO checker fix 1): docs/public/demo-time-travel.md against its recorded run.
From the repository root:  python3 -I docs/plans/w11/ditto/d1/test_pagecheck.py
Last line: 'D1PAGETEST SUMMARY tests=N pass=P fail=F'.
The good example is the committed page with the recorded output d1/raw/d1-j4/out/d1/d1-fresh.txt; every bad case is a
copy of the page with one thing changed (an edit that does not apply fails the test), or another recorded output of the
same job. The cases follow the independent tester's findings F1, F6, F7 (docs/plans/w11/blind-demo/STATUS.txt)."""
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
TOOL = os.path.join(HERE, "pagecheck.py")
PAGE = os.path.join(ROOT, "docs", "public", "demo-time-travel.md")
OUT = os.path.join(HERE, "raw", "d1-j4", "out", "d1")
FRESH = os.path.join(OUT, "d1-fresh.txt")
TMP = tempfile.mkdtemp(prefix="d1page-")


def rd(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def run(page_text, raw=(FRESH,), extra=()):
    pp = os.path.join(TMP, "demo-time-travel.md")
    with open(pp, "w", encoding="utf-8") as f:
        f.write(page_text)
    p = subprocess.run([sys.executable, "-I", TOOL, "--page", pp, "--raw"] + list(raw) + list(extra), capture_output=True, text=True, cwd=ROOT)
    return p.returncode, p.stdout + p.stderr


def edit(old, new, count=1, text=None):
    t = rd(PAGE) if text is None else text
    assert t.count(old) == count, "the edit does not apply: %r occurs %d times" % (old, t.count(old))
    return t.replace(old, new)


def line(prefix, text=None):
    ls = [l for l in (rd(PAGE) if text is None else text).split("\n") if l.startswith(prefix)]
    assert len(ls) == 1, "line %r found %d times" % (prefix, len(ls))
    return ls[0]


class Page(unittest.TestCase):
    def red(self, name, page_text, **kw):
        rc, out = run(page_text, **kw)
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"(?m)^PAGECHECK RED %s " % name)
        self.assertRegex(out.strip().splitlines()[-1], r"^PAGECHECK SUMMARY .* verdict=RED$")
        return out

    def green(self, page_text, **kw):
        rc, out = run(page_text, **kw)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out.strip().splitlines()[-1], r"^PAGECHECK SUMMARY .* red=none verdict=PASS$")
        return out

    def test_01_the_committed_page_and_its_run(self):
        out = self.green(rd(PAGE))
        for name in ("words", "names-run", "run-green", "excerpt", "commands", "numbers", "no-placeholder", "order"):
            self.assertRegex(out, r"(?m)^PAGECHECK ok %s " % name)
        m = re.search(r"numbers=(\d+)/(\d+) ", out.strip().splitlines()[-1])
        self.assertTrue(m and m.group(1) == m.group(2) and int(m.group(1)) >= 50, out)

    def test_02_a_number_changed_to_another_number_of_the_run(self):
        """F1 (D1P-10, D1P-24): 13503 and 8 both occur in the recorded output"""
        out = self.red("numbers", edit("host FIFO in cycle 13513", "host FIFO in cycle 13503"))
        self.assertIn("13503 IS NOT", out)
        self.red("numbers", edit("(all 9 match)", "(all 8 match)"))
        self.red("numbers", edit("0555 and 0401", "0555 and 0400"))
        self.red("numbers", edit("has 359 words for", "has 358 words for"))

    def test_03_a_number_bound_to_nothing(self):
        out = self.red("numbers", edit("## Limits", "The walk took 7 queries.\n\n## Limits"))
        self.assertIn("7 is bound to nothing", out)
        # a sentence with a number reworded loses its binding; a hex word without a digit is a number too
        self.red("numbers", edit("only words 14 and 15 differ", "words 14 and 15 alone differ"))
        self.red("numbers", edit("## Limits", "The word FACE is pushed.\n\n## Limits"))
        self.red("numbers", edit("4. **What did", "7. **What did"))
        # a number inside an HTML comment: green in fix 1 (not visible text), red since fix 2 by main's ruling (a comment
        # holds no digit: a commented-out number is how a stale one survives)
        self.red("lines", edit("removed on assembly.", "removed on assembly. Note 99999 and 0BAD."))

    def test_04_equal_values_written_differently(self):
        self.green(edit("34259 cycles", "34,259 cycles"))
        t = rd(PAGE)
        self.green(t.replace(line("13496 |"), "D1 WALK " + line("13496 |") + "   "))
        self.green(t + "\n" + "word " * 5 + "\n")

    def test_05_table_rows_moved_doubled_dropped_added(self):
        """F1 (D1P-19, -20, -25, -26)"""
        t = rd(PAGE)
        a, b, c = line("13497 |"), line("13498 |"), line("13503 |")
        self.red("excerpt", t.replace(a + "\n" + b + "\n", b + "\n" + a + "\n"))
        self.red("excerpt", t.replace(c + "\n", c + "\n" + c + "\n"))
        self.red("excerpt", t.replace(b + "\n", ""))
        other = [l[len("D1 WALK "):] for l in rd(FRESH).split("\n") if l.startswith("D1 WALK 13690 |")]
        self.assertEqual(len(other), 1)
        self.red("excerpt", t.replace(line("13513 |") + "\n", line("13513 |") + "\n" + other[0] + "\n"))
        self.red("excerpt", t.replace("13497 |  1    0     0      0 | 07", "13497 |  0    0     0      0 | 07"))
        self.red("excerpt", t.replace(line("core0_rxbit ") + "\n", ""))

    def test_06_the_run_is_named_in_the_visible_text_and_is_the_one_checked(self):
        """F1 (D1P-22: the name stood only in a comment)"""
        t = rd(PAGE)
        vis = re.sub(r"<!--.*?-->", "", t, flags=re.S)
        self.assertIn("d1-j4", vis)
        self.assertIn("out/d1/d1-fresh.txt", vis)
        self.red("names-run", edit("removed on assembly.", "removed on assembly. Run: docs/plans/w11/ditto/d1/raw/d1-j3 (out)."))
        self.red("names-run", t.replace(vis, vis.replace("d1-j4", "d1-j3")))
        # the page left as it is, another recorded output of the job given (its second green run: 142 s)
        self.red("names-run", t, raw=(os.path.join(OUT, "d1-green.txt"),))
        # a second file of the same job beside the output is allowed
        self.green(t, raw=(FRESH, os.path.join(HERE, "raw", "d1-j4", "console.txt")))

    def test_07_a_run_that_was_not_green(self):
        """F1 (D1P-18): a page written from the run with the cause check RED (135 s)"""
        t = edit("(184 seconds in the recorded run", "(135 seconds in the recorded run").replace("d1-fresh.txt", "d1-red-cause.txt")
        out = self.red("run-green", t, raw=(os.path.join(OUT, "d1-red-cause.txt"),))
        self.assertNotRegex(out, r"(?m)^PAGECHECK RED names-run ")
        cut = os.path.join(TMP, "d1-j4", "out", "d1", "d1-fresh.txt")
        os.makedirs(os.path.dirname(cut), exist_ok=True)
        with open(cut, "w") as f:
            f.write("\n".join(rd(FRESH).rstrip("\n").split("\n")[:-1]) + "\n")
        self.red("run-green", rd(PAGE), raw=(cut,))

    def test_08_the_readers_command(self):
        self.red("commands", edit("bash docs/plans/w11/ditto/d1/run-d1.sh\n", "bash docs/plans/w11/ditto/d1/run-d1.sh --plant 77777\n"))

    def test_09_placeholders(self):
        """F6, main's list: PLACEHOLDER, TBD, TODO, FIXME, XXX, ??, {{...}}, [...FILLS...], any case, text or comment"""
        for p in ("TBD", "todo", "Fixme", "XXX", "??", "{{seconds}}", "[main FILLS this]", "a PLACEHOLDER here"):
            self.red("no-placeholder", edit("## Limits", "It is %s.\n\n## Limits" % p))
        self.red("no-placeholder", edit("removed on assembly.", "removed on assembly. Expectation: tbd."))

    def test_10_length(self):
        n = len(re.sub(r"<!--.*?-->", "", rd(PAGE), flags=re.S).replace("```", " ").split())
        self.assertLess(n, 900)
        self.green(rd(PAGE) + "\n" + "word " * (899 - n) + "\n")
        self.red("words", rd(PAGE) + "\n" + "word " * (900 - n) + "\n")

    def test_11_the_expectation_was_committed_before_the_tool_existed(self):
        """F7: commit time of d1/EXPECT.txt against the first commit of the query tool, from git log"""
        out = self.green(rd(PAGE))
        self.assertRegex(out, r"(?m)^PAGECHECK ok order .*0e6911941.*2026-12-22T12:50:52Z.*8e1ebce4c.*2026-12-22T12:55:31Z")
        vis = " ".join(re.sub(r"<!--.*?-->", "", rd(PAGE), flags=re.S).split())
        self.assertIn("commit times in the development repository", vis)
        self.assertIn("nothing was published in between", vis)
        # a tool that was committed long before the expectation: the order does not hold
        bind = rd(os.path.join(HERE, "page-bind.txt"))
        self.assertEqual(bind.count("tools/ditto/dq/dq.ml"), 1)
        bad = os.path.join(TMP, "bind-order.txt")
        with open(bad, "w") as f:
            f.write(bind.replace("tools/ditto/dq/dq.ml", "tools/ditto/encode.py"))
        self.red("order", rd(PAGE), extra=("--bind", bad))


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("D1PAGETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
