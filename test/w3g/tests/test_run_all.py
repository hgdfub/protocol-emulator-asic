#!/usr/bin/env python3
"""Test of test/w3g/run_all.sh's per-part bm-run --memory (W9-QD-Q2 (a)), run hermetically: the script under test is
copied into a throw-away git repository whose env/remote/bm-run.sh is a stub that only logs its arguments, so no
build machine is ever contacted (run_all.sh finds bm-run.sh relative to its own location).

Expected values (W9-QD-Q2 (a), from the bm-run mem_peak_mib lines of docs/plans/w9/qd/raw/w3g-20261218060711:
rs1 1818 MiB, every other part 187 MiB or less): rs1 --memory 3g, every other part --memory 1g; exactly one
--memory per bm-run job; command.txt of each part shows the same value.

Run: tools/hostguard/hostguard.sh python3 -I -B test/w3g/tests/test_run_all.py
     W3G_RUN_ALL=<file> ... tests another copy of run_all.sh (the red run uses the one before the change).
"""
import os
import pathlib
import shlex
import shutil
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
RUN_ALL = pathlib.Path(os.environ.get("W3G_RUN_ALL") or HERE.parent / "run_all.sh")
PARTS = ("model", "tools", "drand", "judges", "usb", "wp8b", "w3p", "wp8a", "rs1")
WANT = {p: ("3g" if p == "rs1" else "1g") for p in PARTS}

STUB_BMRUN = """#!/bin/bash
# stub of env/remote/bm-run.sh: one line per call, the arguments shell-quoted
printf '%q ' "$@" >> "$W3G_FAKE_LOG"; echo >> "$W3G_FAKE_LOG"
[ "${1:-}" = --cleanup ] && exit 0
echo "bm-run: container rc=0 lock_wait_s=0 wall_s=1 image=sha256:stub name=stub"
"""
STUB_W3G = """import sys
if sys.argv[1] == "judge":
    print("PART %s: PASS" % sys.argv[2])
else:
    print("W3-G: PASS")
"""


def sh(args, cwd, env=None):
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)


def part_paths(run_all):
    """The staging paths of every part, read from run_all.sh's own paths() function."""
    fn = "eval \"$(sed -n '/^paths() {/,/^}/p' %s)\"; for p in %s; do paths $p; done" % (
        shlex.quote(str(run_all)), " ".join(PARTS))
    r = subprocess.run(["bash", "-c", fn], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return sorted({p for line in r.stdout.split("\n") for p in line.split() if p != "."})


class Memory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp(prefix="w3g-runall-"))
        repo = cls.tmp / "repo"
        (repo / "env" / "remote").mkdir(parents=True)
        (repo / "test" / "w3g").mkdir(parents=True)
        (repo / "env" / "versions.env").write_text(
            "PROTOEMU_HDL_IMAGE_ID=sha256:h\nPROTOEMU_DRAND_IMAGE_ID=sha256:d\nPROTOEMU_JUDGE_IMAGE_ID=sha256:j\n")
        (repo / "env" / "remote" / "bm-run.sh").write_text(STUB_BMRUN)
        (repo / "env" / "remote" / "bm-run.sh").chmod(0o755)
        (repo / "test" / "w3g" / "w3g.py").write_text(STUB_W3G)
        (repo / "test" / "w3g" / "parts.sh").write_text("exit 0\n")
        for rel in part_paths(RUN_ALL):
            p = repo / rel
            if "." in p.name and p.name != "dune-project":
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x\n")
            elif not p.exists():
                p.mkdir(parents=True, exist_ok=True)
                (p / "x").write_text("x\n")
        git = ["git", "-c", "user.name=w3g-test", "-c", "user.email=w3g-test@invalid", "-c", "commit.gpgsign=false"]
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "fixture"]):
            r = sh(git + args, repo)
            assert r.returncode == 0, r.stderr
        shutil.copy(RUN_ALL, repo / "test" / "w3g" / "run_all.sh")
        cls.log = cls.tmp / "bm-run.log"
        cls.out = cls.tmp / "out"
        env = dict(os.environ, W3G_FAKE_LOG=str(cls.log))
        cls.proc = sh(["bash", str(repo / "test" / "w3g" / "run_all.sh"), "HEAD", str(cls.out)], repo, env)
        cls.calls = [shlex.split(l) for l in cls.log.read_text().splitlines()] if cls.log.exists() else []

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def jobs(self):
        """{part: argument list} of the bm-run job calls (not --cleanup)."""
        out = {}
        for a in self.calls:
            if a and a[0] == "--cleanup":
                continue
            name = a[a.index("--name") + 1]
            out[name.split("-")[1]] = a
        return out

    def test_every_part_ran_once(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stdout + self.proc.stderr)
        jobs = [a for a in self.calls if a and a[0] != "--cleanup"]
        self.assertEqual(len(jobs), len(PARTS), self.calls)
        self.assertEqual(sorted(self.jobs()), sorted(PARTS))

    def test_memory_per_part(self):
        jobs = self.jobs()
        for p in PARTS:
            a = jobs.get(p, [])
            self.assertEqual(a.count("--memory"), 1, (p, a))
            self.assertEqual(a[a.index("--memory") + 1], WANT[p], p)

    def test_memory_before_the_command(self):
        # bm-run options end at "--": a --memory after it would be part of the container command
        for p, a in self.jobs().items():
            self.assertIn("--", a, p)
            self.assertIn("--memory", a, p)
            self.assertLess(a.index("--memory"), a.index("--"), p)

    def test_command_txt_records_it(self):
        for p in PARTS:
            t = (self.out / p / "command.txt").read_text()
            self.assertIn("--memory %s " % WANT[p], t, p)


if __name__ == "__main__":
    unittest.main()
