"""Tests for tools/ledger/ledger_check.py (design v1 §6.1: judge categories are derived
mechanically from where the judge's source lives, never typed in freely; W2 plan WP5a).

All fixtures are built in temporary directories; the "upstream" for --verify-upstream is a
local git repository reached through a file:// URL, so no network is used.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tools/ledger/tests/test_ledger_check.py
"""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

TOOL = pathlib.Path(__file__).resolve().parents[1] / "ledger_check.py"


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


class Repo:
    """A fake project tree with a vendored SW judge, a vendored RTL judge, author judges and
    a model directory, plus a local git 'upstream' for the vendored SW judge."""

    def __init__(self, tmp):
        self.root = pathlib.Path(tmp) / "repo"
        self.up = pathlib.Path(tmp) / "upstream"
        r = self.root
        # upstream git repo for the SW judge
        (self.up / "pkg").mkdir(parents=True)
        (self.up / "pkg" / "judge.py").write_text("def judge():\n    return 1\n")
        (self.up / "LICENSE").write_text("MIT\n")
        git("init", "-q", cwd=self.up)
        git("add", ".", cwd=self.up)
        git("commit", "-q", "-m", "u", cwd=self.up)
        self.commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.up, capture_output=True,
                                     text=True, check=True).stdout.strip()
        # vendored copy of the SW judge
        v = r / "test" / "vendor" / "swjudge"
        (v / "pkg").mkdir(parents=True)
        (v / "pkg" / "judge.py").write_text((self.up / "pkg" / "judge.py").read_text())
        (v / "LICENSE").write_text("MIT\n")
        self.write_manifest(v, r / "test" / "vendor" / "swjudge.sha256")
        # vendored RTL judge (no upstream check in these tests)
        h = r / "probe" / "vendor" / "rtljudge"
        h.mkdir(parents=True)
        (h / "uart_rx.v").write_text("module uart_rx; endmodule\n")
        self.write_manifest(h, r / "probe" / "vendor" / "rtljudge.sha256")
        # author judges
        (r / "probe" / "judges").mkdir(parents=True)
        (r / "probe" / "judges" / "check.py").write_text("# author check\n")
        (r / "probe" / "judges" / "crc.py").write_text("# spec-derived\n")
        (r / "model").mkdir()
        (r / "model" / "refmodel.ml").write_text("(* model *)\n")

    @staticmethod
    def write_manifest(d, out):
        lines = []
        for p in sorted(d.rglob("*")):
            if p.is_file():
                lines.append(f"{sha(p)}  ./{p.relative_to(d).as_posix()}")
        out.write_text("\n".join(lines) + "\n")

    def ledger(self, **over):
        entries = [
            {"id": "swjudge", "declared_category": "3P-SW-sim", "use": "sim", "license": "MIT",
             "source": {"kind": "vendored", "path": "test/vendor/swjudge", "manifest": "test/vendor/swjudge.sha256",
                        "upstream": self.up.as_uri(), "commit": self.commit},
             "files": ["pkg/judge.py"]},
            {"id": "rtljudge", "declared_category": "3P-RTL-formal", "use": "formal", "license": "MIT",
             "source": {"kind": "vendored", "path": "probe/vendor/rtljudge", "manifest": "probe/vendor/rtljudge.sha256",
                        "upstream": "https://example.invalid/rtl", "commit": "1" * 40},
             "files": ["uart_rx.v"]},
            {"id": "pipjudge", "declared_category": "3P-SW-sim", "use": "sim", "license": "MIT",
             "source": {"kind": "pip", "package": "cocotbext-uart", "version": "0.1.4"}},
            {"id": "gitjudge", "declared_category": "3P-SW-sim", "use": "sim", "license": "MIT",
             "source": {"kind": "pip-git", "url": "https://example.invalid/spi", "commit": "2" * 40}},
            {"id": "aptjudge", "declared_category": "3P-SW-sim", "use": "sim", "license": "GPL-3.0-or-later",
             "source": {"kind": "apt", "package": "sigrok-cli", "version": "0.7.2-1build2"}},
            {"id": "authorcheck", "declared_category": "author-check", "use": "sim", "license": "Apache-2.0",
             "source": {"kind": "author", "path": "probe/judges/check.py"}},
            {"id": "specderived", "declared_category": "spec-derived", "use": "sim", "license": "Apache-2.0",
             "source": {"kind": "author", "path": "probe/judges/crc.py"}, "spec_ref": "USB 2.0 section 8.3.5"},
            {"id": "selfmodel", "declared_category": "self-model", "use": "sim", "license": "Apache-2.0",
             "source": {"kind": "author", "path": "model/refmodel.ml"}},
        ]
        for eid, patch in over.items():
            for e in entries:
                if e["id"] == eid:
                    patch(e)
        p = self.root / "test" / "ledger.yaml"
        p.write_text(json.dumps({"format": "protoemu-ledger-v1", "entries": entries}, indent=1))
        return p

    def run(self, ledger, *extra):
        return subprocess.run([sys.executable, str(TOOL), "--root", str(self.root), str(ledger), *extra],
                              capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})


class LedgerCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = Repo(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def summary(self, res):
        for line in res.stdout.splitlines():
            if line.startswith("SUMMARY "):
                return json.loads(line[len("SUMMARY "):])
        self.fail("no SUMMARY line:\n" + res.stdout + res.stderr)

    def test_clean_ledger_passes_and_summarises(self):
        res = self.r.run(self.r.ledger())
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.summary(res), {"3P-RTL-formal": 1, "3P-SW-sim": 4, "author-check": 1,
                                             "self-model": 1, "spec-derived": 1})

    def test_calibration_mislabel_author_as_3p_is_red(self):
        def mislabel(e):
            e["declared_category"] = "3P-SW-sim"
        res = self.r.run(self.r.ledger(authorcheck=mislabel))
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("authorcheck", res.stdout)
        self.assertIn("MISMATCH", res.stdout)

    def test_calibration_relabel_changes_summary(self):
        def relabel(e):  # the entry now points at an author file: category follows the location
            e["source"] = {"kind": "author", "path": "probe/judges/check.py"}
            e["declared_category"] = "author-check"
        base = self.summary(self.r.run(self.r.ledger()))
        res = self.r.run(self.r.ledger(pipjudge=relabel))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertNotEqual(self.summary(res), base)
        self.assertEqual(self.summary(res)["author-check"], 2)

    def test_calibration_modified_vendored_file_is_not_3p(self):
        f = self.r.root / "test" / "vendor" / "swjudge" / "pkg" / "judge.py"
        f.write_text(f.read_text() + "# local patch\n")
        res = self.r.run(self.r.ledger())
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("swjudge", res.stdout)
        self.assertIn("author-check", res.stdout)

    def test_vendored_outside_vendor_dir_is_not_trusted(self):
        def move(e):
            e["source"]["path"] = "probe/judges"
            e["source"]["manifest"] = "test/vendor/swjudge.sha256"
        res = self.r.run(self.r.ledger(swjudge=move))
        self.assertEqual(res.returncode, 1, res.stdout)

    def test_declared_local_provenance_file_is_allowed_but_undeclared_is_extra(self):
        pin = self.r.root / "probe" / "vendor" / "rtljudge" / "PIN"
        pin.write_text("source ... commit ...\n")
        res = self.r.run(self.r.ledger())
        self.assertEqual(res.returncode, 1, res.stdout)          # undeclared extra file
        self.assertIn("extra PIN", res.stdout)

        def declare(e):
            e["source"]["local_files"] = ["PIN"]
        res = self.r.run(self.r.ledger(rtljudge=declare))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        def judged(e):
            e["source"]["local_files"] = ["PIN"]
            e["files"] = ["uart_rx.v", "PIN"]
        res = self.r.run(self.r.ledger(rtljudge=judged))
        self.assertEqual(res.returncode, 1, res.stdout)          # a local file cannot be a judged file

    def test_local_file_listed_in_manifest_still_cannot_be_judged(self):
        d = self.r.root / "probe" / "vendor" / "rtljudge"
        (d / "PIN").write_text("provenance\n")
        Repo.write_manifest(d, self.r.root / "probe" / "vendor" / "rtljudge.sha256")   # PIN now in the manifest too

        def judged(e):
            e["source"]["local_files"] = ["PIN"]
            e["files"] = ["uart_rx.v", "PIN"]
        res = self.r.run(self.r.ledger(rtljudge=judged))
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("declared a local file", res.stdout)

    def test_unpinned_pip_is_red(self):
        def unpin(e):
            e["source"]["version"] = ">=0.1"
        res = self.r.run(self.r.ledger(pipjudge=unpin))
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("pipjudge", res.stdout)

    def test_short_commit_is_red(self):
        def short(e):
            e["source"]["commit"] = "2" * 8
        res = self.r.run(self.r.ledger(gitjudge=short))
        self.assertEqual(res.returncode, 1, res.stdout)

    def test_spec_derived_needs_a_spec_reference(self):
        def drop(e):
            e.pop("spec_ref")
        res = self.r.run(self.r.ledger(specderived=drop))
        self.assertEqual(res.returncode, 1, res.stdout)

    def test_rtl_or_sw_follows_file_types(self):
        def sw_as_rtl(e):
            e["declared_category"] = "3P-RTL-sim"
        res = self.r.run(self.r.ledger(swjudge=sw_as_rtl))
        self.assertEqual(res.returncode, 1, res.stdout)

    def test_verify_upstream_passes_on_clean_copy(self):
        def only_sw(e):
            pass
        res = self.r.run(self.r.ledger(), "--verify-upstream", "swjudge")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("UPSTREAM OK swjudge", res.stdout)

    def test_verify_upstream_catches_manifest_and_file_changed_together(self):
        f = self.r.root / "test" / "vendor" / "swjudge" / "pkg" / "judge.py"
        f.write_text(f.read_text() + "# patched and manifest regenerated\n")
        Repo.write_manifest(self.r.root / "test" / "vendor" / "swjudge", self.r.root / "test" / "vendor" / "swjudge.sha256")
        offline = self.r.run(self.r.ledger())
        self.assertEqual(offline.returncode, 0, offline.stdout)  # the manifest alone cannot see it
        res = self.r.run(self.r.ledger(), "--verify-upstream", "swjudge")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("UPSTREAM DIFF swjudge", res.stdout)


if __name__ == "__main__":
    unittest.main()
