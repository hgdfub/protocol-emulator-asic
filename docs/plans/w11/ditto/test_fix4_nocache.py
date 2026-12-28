#!/usr/bin/env python3
"""Test of W11-DITTO "after B9", ruling Q4 (2026-12-23): the eight run tools of the demonstrations leave no bytecode
cache when they are started from the tree (in the image they run in a scratch copy; their tests start them from the
tree). From any directory:  python3 -I -B docs/plans/w11/ditto/test_fix4_nocache.py      (one process)
Last line: 'FIX4NOCACHETEST SUMMARY tests=N pass=P fail=F'.

The test makes the scratch clone of test_fix2_clone.py (a sparse checkout, with the working tree's changes under
docs/plans/w11/ditto and docs/public laid over it and committed there), so nothing of the repository this file lies
in is written, also while the test is red. In the clone it
  1 reads each tool: the line 'sys.dont_write_bytecode = True' stands once, before the first 'sys.path.insert' and
    before the first import that is not at the left margin's top block of standard modules;
  2 starts each tool as its users do ('python3 -I TOOL', no -B; here with --help, so the imports at the top of the
    file run and nothing else does) and looks for a __pycache__ directory or a .pyc file anywhere in the clone;
  3 runs the tests of the tools as the green run does ('python3 -I -B TEST': the test itself writes no cache, the
    tools it starts are on their own) and looks again."""
import os
import re
import shutil
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_fix2_clone as c2  # noqa: E402

CL, DITTO = c2.CL, c2.DITTO
TOOLS = ["b7/b7obs.py", "b7/b7rec.py", "b7/b7build.py", "b7/b7stim.py", "b7/b7session.py", "b7/tapedump.py", "b4/b4plan.py", "d1/mk_expect.py"]
TESTS = ["b7/test_b7obs.py", "b7/test_b7rec.py", "b7/test_b7session.py", "b4/test_b4plan.py"]
setUpModule = c2.setUpModule


def caches(remove=True):
    """the bytecode caches under the clone (its .git apart), from the clone's root; removed, so that the next
    command starts clean"""
    out = []
    for d, dirs, files in os.walk(CL):
        if ".git" in dirs:
            dirs.remove(".git")
        out += [os.path.relpath(os.path.join(d, f), CL) for f in files if f.endswith(".pyc")]
        for x in [x for x in dirs if x == "__pycache__"]:
            if not any(o.startswith(os.path.relpath(os.path.join(d, x), CL) + os.sep) for o in out) and not os.listdir(os.path.join(d, x)):
                out.append(os.path.relpath(os.path.join(d, x), CL) + os.sep)
    out = sorted(out)
    if remove:
        for d, dirs, _files in os.walk(CL):
            for x in [x for x in dirs if x == "__pycache__"]:
                shutil.rmtree(os.path.join(d, x))
    return out


class NoCache(unittest.TestCase):
    def setUp(self):
        caches()

    def test_01_every_tool_switches_the_cache_off_before_it_imports(self):
        for t in TOOLS:
            with self.subTest(tool=t):
                with open(os.path.join(CL, DITTO, t), encoding="utf-8") as f:
                    lines = f.read().split("\n")
                sw = [i for i, l in enumerate(lines) if l.split("#")[0].strip() == "sys.dont_write_bytecode = True"]
                self.assertEqual(len(sw), 1, "%s: the line 'sys.dont_write_bytecode = True' stands %d times" % (t, len(sw)))
                ins = [i for i, l in enumerate(lines) if "sys.path.insert" in l]
                self.assertTrue(ins, "%s inserts nothing into sys.path: is it still a tool that imports from the tree?" % t)
                self.assertLess(sw[0], ins[0], "%s: the switch stands after the first sys.path.insert" % t)
                top = [i for i, l in enumerate(lines) if re.match(r"(import|from)\s", l)]
                self.assertTrue(any(lines[i].strip() == "import sys" and i < sw[0] for i in top), "%s: 'import sys' does not stand before the switch" % t)

    def test_02_a_tool_started_from_the_tree_leaves_no_cache(self):
        for t in TOOLS:
            with self.subTest(tool=t):
                p = subprocess.run([sys.executable, "-I", os.path.join(DITTO, t), "--help"], capture_output=True, text=True, cwd=CL, timeout=300)
                left = caches()
                self.assertEqual(left, [], "%s (rc=%d) left a cache: %s" % (t, p.returncode, left[:6]))

    def test_03_the_tests_of_the_tools_leave_no_cache(self):
        for t in TESTS:
            with self.subTest(test=t):
                p = subprocess.run([sys.executable, "-I", "-B", os.path.join(DITTO, t)], capture_output=True, text=True, cwd=CL, timeout=1200)
                left = caches()
                self.assertEqual((left, p.returncode), ([], 0), "%s left a cache (%s) or does not pass on the clone (rc=%d): %s"
                                 % (t, left[:6], p.returncode, (p.stdout + p.stderr)[-600:] if p.returncode else ""))


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    n = res.testsRun
    f = len({str(t).split(" (tool=")[0].split(" (test=")[0] for t, _ in res.failures + res.errors})      # a test with several red tools is one
    print("FIX4NOCACHETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
