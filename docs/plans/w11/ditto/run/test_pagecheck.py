#!/usr/bin/env python3
"""Tests of run/pagecheck.py, the page check of docs/public/demo-run.md (W11-DITTO "after B9", E1, 2026-12-23).
From the repository root:  python3 -I -B docs/plans/w11/ditto/run/test_pagecheck.py
Last line: 'RUNPAGETEST SUMMARY tests=N pass=P fail=F'. The page, the binding file and the recorded job are the
committed ones; altered copies are made in a temporary directory, nothing under the repository is written.
The job is the one the page is bound to (w11b9-rec5-20261223070510 since e2812367b). Tests 14 to 18 (main's
ruling of 2026-12-23): the page may be bound only to a job whose own summary says every step was right; the job
w11b9-rec4-20261223055120 (three demonstrations PASS, 'B9RUN SUMMARY ok=14 wrong=1') with the page and the binding
file as commit e29ca166f bound them to it is the example that passed before."""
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
PAGE = os.path.join(ROOT, "docs", "public", "demo-run.md")
RUN = os.path.join(HERE, "..", "b9", "raw", "w11b9-rec5-20261223070510")
REC4 = os.path.join(HERE, "..", "b9", "raw", "w11b9-rec4-20261223055120")
REC4_BOUND = "e29ca166f3608ffa0e55000d6b516f91f97c2164"      # the commit that bound the page and the binding file to REC4
TMP = tempfile.mkdtemp(prefix="runpage-")


def at(commit, path):
    """the text of a file of the repository as a commit holds it (git is only read)"""
    p = subprocess.run(["git", "show", "%s:%s" % (commit, path)], capture_output=True, text=True, cwd=ROOT, timeout=120,
                       env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    assert p.returncode == 0, p.stderr[:300]
    return p.stdout


def wrongs(out):
    return [l.split(":", 1)[0] for l in out.split("\n") if l.startswith("RUNPAGE wrong ")]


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


def copy_run(name=None, edit=None, path="console.txt"):
    """a copy of the recorded job; edit: (old, new) in the file 'path' of the copy, or a function text -> text"""
    d = os.path.join(tempfile.mkdtemp(dir=TMP), name or os.path.basename(RUN))
    shutil.copytree(RUN, d)
    if edit is not None:
        p = os.path.join(d, path)
        t = rd(p)
        with open(p, "w", encoding="utf-8") as f:
            f.write(edit(t) if callable(edit) else ed(t, *edit))
    return d


ONE = os.path.join("out", "b9", "green.console.txt")       # the one command's own console in the job


def check(page=None, run=RUN, bind=None, cwd=ROOT):
    args = [sys.executable, "-I", TOOL, run, PAGE if page is None else page] + ([] if bind is None else ["--bind", bind])
    p = subprocess.run(args, capture_output=True, text=True, cwd=cwd, timeout=600)
    return p.returncode, p.stdout + p.stderr


class Page(unittest.TestCase):
    def green(self, res):
        rc, out = res
        self.assertEqual(rc, 0, out[-2500:])
        self.assertRegex(out.strip().split("\n")[-1], r"^RUNPAGE checks=(\d+) ok=\1 wrong=0 words=\d+ verdict=PASS$")
        return out

    def red(self, res, *names):
        rc, out = res
        self.assertEqual(rc, 1, out[-2500:])
        self.assertNotIn("Traceback", out)
        self.assertRegex(out.strip().split("\n")[-1], r"^RUNPAGE checks=\d+ ok=\d+ wrong=[1-9]\d* words=\d+ verdict=FAIL$")
        for n in names:
            self.assertIn("RUNPAGE wrong %s:" % n, out, out[-2500:])
        return out

    def test_01_the_committed_page_is_green(self):
        out = self.green(check())
        self.assertNotIn("RUNPAGE number RED", out)
        self.green(check(cwd=TMP))

    def test_02_a_number_that_is_not_the_runs(self):
        t = rd(PAGE)
        self.red(check(wr(ed(t, "`d1`: 533 seconds", "`d1`: 534 seconds"))), "numbers")
        self.red(check(wr(ed(t, "the page check 3)", "the page check 4)"))), "numbers")
        self.red(check(wr(ed(t, "`short`: 666 seconds", "`short`: 667 seconds"))), "numbers")
        self.red(check(wr(ed(t, "about 14 minutes", "about 13 minutes"))), "numbers")
        self.red(check(wr(ed(t, "4 CPU threads and 8 GB", "4 CPU threads and 16 GB"))), "numbers")
        self.red(check(wr(ed(t, "1,229 seconds", "1,129 seconds"))), "numbers")

    def test_03_a_number_bound_to_nothing(self):
        t = rd(PAGE)
        self.red(check(wr(ed(t, "## If it fails", "It needs 3 GB of disk.\n\n## If it fails"))), "numbers")
        self.red(check(wr(ed(t, "the run 153, its", "the run of 153, its"))), "numbers")       # the sentence reworded

    def test_04_the_output_lines_are_the_runs(self):
        t = rd(PAGE)
        self.red(check(wr(ed(t, "page=ok seconds=133 verdict=PASS", "page=ok seconds=132 verdict=PASS"))), "excerpt")
        self.red(check(wr(ed(t, "DEMO d3 run=ok red=in-run page=ok seconds=133 verdict=PASS\n", ""))), "excerpt")
        self.red(check(wr(ed(t, "DEMO d3 run=ok", "DEMO d3 run=ok\nDEMO d4 run=ok"))), "excerpt")

    def test_05_a_command_line_that_is_not_the_declared_one(self):
        t = rd(PAGE)
        # 2026-12-24: the page prints the one command with --no-page-checks (the form for a reader of the public repository)
        self.red(check(wr(ed(t, "run-demos.sh --no-page-checks all\n```", "run-demos.sh --no-page-checks all --fast\n```"))), "commands")
        self.red(check(wr(ed(t, "--network none -v", "--network host -v"))), "commands")

    def test_06_the_build_line_names_the_arguments_of_the_recipe(self):
        t, b = rd(PAGE), rd(BIND)
        old = "--build-arg PY_EXCLUDE_NEWER --build-arg VERILATOR_MIN \\"
        new = "--build-arg PY_EXCLUDE_NEWER \\"
        self.red(check(wr(ed(t, old, new)), bind=wr(ed(b, old, new), "page-bind.txt")), "build-args")
        new = "--build-arg PY_EXCLUDE_NEWER --build-arg VERILATOR_MIN --build-arg NO_SUCH_PIN \\"
        self.red(check(wr(ed(t, old, new)), bind=wr(ed(b, old, new), "page-bind.txt")), "build-args")

    def test_07_rows_and_comments(self):
        t = rd(PAGE)
        self.red(check(wr(ed(t, "## If it fails", "| step | seconds |\n|---|---|\n| d1 | fast |\n\n## If it fails"))), "lines")
        self.red(check(wr(ed(t, "## If it fails", "<!-- was 548 before -->\n\n## If it fails"))), "lines")
        self.red(check(wr(ed(t, "## If it fails", "<!-- not closed\n\n## If it fails"))), "lines")

    def test_08_placeholders_and_length(self):
        t = rd(PAGE)
        self.red(check(wr(ed(t, "## If it fails", "The pull line: TBD.\n\n## If it fails"))), "no-placeholder")
        self.red(check(wr(t + "\n" + "word " * 900 + "\n")), "length")

    def test_09_an_option_the_script_does_not_take(self):
        t = rd(PAGE)
        self.red(check(wr(ed(t, "`--no-page-checks` leaves out", "`--no-page-check` leaves out"))), "options")
        self.red(check(wr(ed(t, "- `short` runs `d1` and `d3`.", "- `quick` runs `d1` and `d3`."))), "options")

    def test_10_the_recorded_job_is_green_and_is_this_job(self):
        self.red(check(run=copy_run(edit=("B9CHECK ok green: exit 0;", "B9CHECK wrong green: exit 1;"))), "run-green")
        r = copy_run()
        os.remove(os.path.join(r, "console.txt"))
        self.red(check(run=r), "run-green")
        r = copy_run()
        os.remove(os.path.join(r, ONE))                          # the one command's console is not there
        self.red(check(run=r), "run-green", "excerpt", "numbers")
        self.red(check(run=copy_run("w11b9-rec9-20261223070510")), "names-run")      # the record of another job under this name
        self.red(check(run=copy_run(edit=lambda c: c + c)), "run-green")             # two jobs in one console
        # the one command's console is that of the step with the planted faults (two of three FAIL)
        r = copy_run(edit=lambda c: rd(os.path.join(RUN, "out", "b9", "faults.console.txt")), path=ONE)
        self.red(check(run=r), "run-green", "excerpt")
        # the last line of the one command's console is cut off
        self.red(check(run=copy_run(edit=lambda c: c.rstrip("\n").rsplit("\n", 1)[0] + "\n", path=ONE)), "run-green")

    def test_11_the_page_follows_the_job_it_is_given(self):
        out = self.red(check(run=copy_run(edit=("DEMO d3 step page rc=0 seconds=5:", "DEMO d3 step page rc=0 seconds=6:"), path=ONE)), "numbers")
        self.assertIn("d3.page", out)
        out = self.red(check(run=copy_run(edit=("B9COST git-clone seconds=10", "B9COST git-clone seconds=11"))), "numbers")
        self.assertIn("IS NOT clone", out)

    def test_12_the_names_of_the_recorded_runs(self):
        t = rd(PAGE)
        self.red(check(wr(ed(t, "`w11b9-rec5-20261223070510`", "`w11b9-rec4-20261223055120`", 2))), "names-run")
        self.red(check(wr(ed(t, "its table is from\n  is `w11b7s2-a3-20261222172435`", "its table is from\n  is `w11b7s2-a2-20261222171500`"))), "numbers")
        self.red(check(wr(ed(t, "`w11d3-g1-20261222130002`", "`w11d3-g2-20261222130002`"))), "numbers")

    def test_13_no_binding_file(self):
        self.red(check(bind=os.path.join(TMP, "none.txt")), "numbers")

    SUMMARY = "B9RUN SUMMARY ok=15 wrong=0 name=all commit=ef15def89c29b2e1cbf8bacc81888165ccadd8db end=2026-12-23T07:28:46Z\n"

    def only_job_clean(self, res):
        out = self.red(res, "job-clean")
        self.assertEqual(wrongs(out), ["RUNPAGE wrong job-clean"], out[-2500:])
        self.assertNotIn("RUNPAGE number RED", out)
        return out

    def test_14_the_job_the_page_is_bound_to_is_wholly_clean(self):
        out = self.green(check())
        self.assertIn("RUNPAGE ok job-clean: ", out)
        self.assertIn("ok=15 wrong=0", [l for l in out.split("\n") if l.startswith("RUNPAGE ok job-clean: ")][0])

    def test_15_a_job_with_all_demonstrations_green_and_a_wrong_step(self):
        # the page and the binding file as they were bound to that job: every other check is green
        page = wr(at(REC4_BOUND, "docs/public/demo-run.md"))
        bind = wr(at(REC4_BOUND, "docs/plans/w11/ditto/run/page-bind.txt"), "page-bind.txt")
        out = self.only_job_clean(check(page, run=REC4, bind=bind))
        self.assertIn("ok=14 wrong=1", out)
        self.assertIn("wrapper-test", out)                       # the step that was wrong is named

    def test_16_a_console_cut_before_the_summary(self):
        self.only_job_clean(check(run=copy_run(edit=lambda c: c[:c.index("B9RUN SUMMARY ")])))
        self.only_job_clean(check(run=copy_run(edit=lambda c: ed(c, self.SUMMARY, ""))))       # the line alone is gone

    def test_17_a_second_summary_line(self):
        self.only_job_clean(check(run=copy_run(edit=lambda c: ed(c, self.SUMMARY, self.SUMMARY + self.SUMMARY))))
        self.only_job_clean(check(run=copy_run(edit=lambda c: ed(c, self.SUMMARY, self.SUMMARY.replace("ok=15 wrong=0", "ok=14 wrong=1") + self.SUMMARY))))
        self.only_job_clean(check(run=copy_run(edit=lambda c: c + self.SUMMARY)))                  # one more at the very end

    def test_18_a_summary_that_is_not_the_jobs_last_word_or_not_its_count(self):
        late = "B9CHECK ok clone-unchanged-at-end: git status --porcelain --ignored is empty\n"
        self.only_job_clean(check(run=copy_run(edit=lambda c: ed(c, self.SUMMARY, self.SUMMARY.replace("ok=15 wrong=0", "ok=14 wrong=1")))))
        self.only_job_clean(check(run=copy_run(edit=lambda c: ed(c, late + self.SUMMARY, "B9CHECK wrong clone-unchanged-at-end: 1 entry\n" + self.SUMMARY))))
        self.only_job_clean(check(run=copy_run(edit=lambda c: ed(c, late + self.SUMMARY, self.SUMMARY + late))))      # a check after the summary
        self.only_job_clean(check(run=copy_run(edit=lambda c: ed(c, self.SUMMARY, self.SUMMARY + "=== B9 STEP more 2026-12-23T07:29:00Z\n"))))
        self.only_job_clean(check(run=copy_run(edit=lambda c: ed(c, late + self.SUMMARY, self.SUMMARY))))             # ok=15 and fourteen ok lines
        self.only_job_clean(check(run=copy_run(edit=lambda c: ed(c, self.SUMMARY, self.SUMMARY.replace("ok=15 wrong=0", "ok=0 wrong=0")))))
        self.only_job_clean(check(run=copy_run(edit=lambda c: ed(c, self.SUMMARY, "  " + self.SUMMARY))))             # not a line of its own form


if __name__ == "__main__":
    res = unittest.main(exit=False, verbosity=1).result
    shutil.rmtree(TMP, ignore_errors=True)
    n = res.testsRun
    f = len(res.failures) + len(res.errors)
    print("RUNPAGETEST SUMMARY tests=%d pass=%d fail=%d" % (n, n - f, f))
    sys.exit(1 if f else 0)
