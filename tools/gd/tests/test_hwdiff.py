"""Tests for tools/gd/hwdiff.sh: the G-D check "git diff rtl-freeze -- hw/ src/*.v must be empty" (design v1:279;
W9-GD item 2). In this repository the Tiny Tapeout src/ is tt/src/ and src/config.json is tt/harden/config.json.

Rule under test (docs/plans/w9/gd/DRAFT.md §2):
- FAIL (exit 1) if, between the commit the freeze tag peels to and the evaluated revision, any path under hw/ or any
  *.v under tt/src/ (any depth) is added, deleted, renamed or modified, or the top_module / source_files of
  tt/info.yaml differ; also if the tag does not peel to --expect-commit. With the default revision (HEAD) the
  working tree counts too: modified, staged or untracked (not ignored) files in those paths are a FAIL.
- PASS (exit 0) otherwise; changes under tt/harden/ or elsewhere in tt/info.yaml are reported as NOTE lines
  (design v1:279: src/config.json changes go through §13 and re-run gate level), not a FAIL.
- exit 2 on a usage error or when the tag or revision does not exist.
Run: tools/hostguard/hostguard.sh python3 -I -m unittest discover -s tools/gd/tests -p 'test_hwdiff.py'
"""
import os
import pathlib
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = pathlib.Path(os.environ.get("GD_HWDIFF", HERE.parent / "hwdiff.sh"))

INFO = """project:
  title: "x"
  top_module:  "tt_um_x"
  source_files:
    - "tt_um_x.v"
    - "chip.v"
    # a comment line inside the list
pinout:
  ui[0]: "IN0"
"""


class HwDiff(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = pathlib.Path(self.tmp.name)
        self.env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                        GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "-q")
        self.write("hw/rtl/chip.ml", "let x = 1\n")
        self.write("hw/README.md", "hw\n")
        self.write("tt/src/tt_um_x.v", "module tt_um_x; endmodule\n")
        self.write("tt/src/chip.v", "module chip; endmodule\n")
        self.write("tt/info.yaml", INFO)
        self.write("tt/harden/config.json", "{}\n")
        self.write("docs/a.md", "a\n")
        self.write("fw/p.s", "nop\n")
        self.write(".gitignore", "_build/\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "freeze")
        self.freeze = self.git("rev-parse", "HEAD")
        self.git("tag", "-a", "-m", "freeze", "rtl-freeze")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.r), *a], env=self.env, capture_output=True, text=True,
                              check=True, timeout=30).stdout.strip()

    def write(self, rel, text):
        p = self.r / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def commit(self, msg="c"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def run_check(self, *extra):
        p = subprocess.run(["bash", str(SCRIPT), "--repo", str(self.r), *extra], capture_output=True, text=True,
                           timeout=60, env=self.env)
        return p.returncode, p.stdout + p.stderr

    def assert_pass(self, *extra):
        rc, out = self.run_check(*extra)
        self.assertEqual(rc, 0, out)
        self.assertIn("PASS", out)
        return out

    def assert_fail(self, *extra):
        rc, out = self.run_check(*extra)
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL", out)
        return out

    # --- green cases
    def test_unchanged_passes(self):
        out = self.assert_pass()
        self.assertIn(self.freeze, out)

    def test_firmware_and_docs_change_passes(self):
        self.write("fw/p.s", "nop\nnop\n")
        self.write("docs/a.md", "b\n")
        self.commit()
        self.assert_pass()

    def test_ignored_build_output_passes(self):
        self.write("hw/_build/x.o", "obj\n")
        self.assert_pass()

    def test_harden_config_change_is_a_note(self):
        self.write("tt/harden/config.json", '{"X": 1}\n')
        self.commit()
        out = self.assert_pass()
        self.assertIn("NOTE", out)
        self.assertIn("tt/harden/config.json", out)

    def test_change_then_revert_passes(self):
        self.write("hw/rtl/chip.ml", "let x = 2\n")
        self.commit()
        self.write("hw/rtl/chip.ml", "let x = 1\n")
        self.commit()
        self.assert_pass()

    def test_rev_equal_to_freeze_passes(self):
        self.assert_pass("--rev", self.freeze)

    # --- red cases
    def test_one_byte_in_hw_committed(self):
        self.write("hw/rtl/chip.ml", "let x = 2\n")
        self.commit()
        out = self.assert_fail()
        self.assertIn("hw/rtl/chip.ml", out)

    def test_one_byte_in_hw_readme_committed(self):
        self.write("hw/README.md", "hW\n")
        self.commit()
        self.assert_fail()

    def test_uncommitted_hw_change(self):
        self.write("hw/rtl/chip.ml", "let x = 2\n")
        out = self.assert_fail()
        self.assertIn("hw/rtl/chip.ml", out)

    def test_staged_hw_change(self):
        self.write("hw/rtl/chip.ml", "let x = 2\n")
        self.git("add", "hw/rtl/chip.ml")
        self.assert_fail()

    def test_untracked_file_in_hw(self):
        self.write("hw/rtl/new.ml", "let y = 0\n")
        out = self.assert_fail()
        self.assertIn("hw/rtl/new.ml", out)

    def test_verilog_changed(self):
        self.write("tt/src/chip.v", "module chip; wire a; endmodule\n")
        self.commit()
        self.assert_fail()

    def test_verilog_deleted(self):
        (self.r / "tt/src/chip.v").unlink()
        self.commit()
        out = self.assert_fail()
        self.assertIn("tt/src/chip.v", out)

    def test_verilog_added_in_subdirectory(self):
        self.write("tt/src/sub/extra.v", "module extra; endmodule\n")
        self.commit()
        self.assert_fail()

    def test_source_files_list_changed(self):
        self.write("tt/info.yaml", INFO.replace('    - "chip.v"\n', '    - "chip.v"\n    - "../../fw/evil.v"\n'))
        self.commit()
        out = self.assert_fail()
        self.assertIn("source_files", out)

    def test_top_module_changed(self):
        self.write("tt/info.yaml", INFO.replace('"tt_um_x"', '"tt_um_y"'))
        self.commit()
        self.assert_fail()

    def test_later_hw_change_fails_even_with_rev_given(self):
        self.write("hw/rtl/chip.ml", "let x = 3\n")
        self.commit()
        bad = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", self.freeze)
        self.assert_fail("--rev", bad)

    def test_expect_commit_mismatch(self):
        self.write("fw/p.s", "nop\nnop\n")
        self.commit()
        other = self.git("rev-parse", "HEAD")
        self.assert_fail("--expect-commit", other)

    def test_moved_tag_detected_by_expect_commit(self):
        self.write("hw/rtl/chip.ml", "let x = 4\n")
        self.commit()
        self.git("tag", "-f", "-a", "-m", "moved", "rtl-freeze")
        self.assert_fail("--expect-commit", self.freeze)

    # --- r2 (DRAFT §2 revision after the independent bad cases)
    def test_explicit_rev_head_checks_worktree(self):
        self.write("hw/rtl/new.ml", "let y = 0\n")
        self.assert_fail("--rev", "HEAD")

    def test_rev_branch_name_at_head_checks_worktree(self):
        branch = self.git("rev-parse", "--abbrev-ref", "HEAD")
        self.write("hw/rtl/chip.ml", "let x = 2\n")
        self.assert_fail("--rev", branch)

    def test_assume_unchanged_does_not_hide_a_change(self):
        self.git("update-index", "--assume-unchanged", "hw/rtl/chip.ml")
        self.write("hw/rtl/chip.ml", "let x = 2\n")
        self.assert_fail()

    def test_skip_worktree_does_not_hide_a_change(self):
        self.git("update-index", "--skip-worktree", "tt/src/chip.v")
        self.write("tt/src/chip.v", "module chip; wire b; endmodule\n")
        self.assert_fail()

    def test_replace_object_is_ignored(self):
        self.write("hw/rtl/chip.ml", "let x = 5\n")
        self.commit()
        c1 = self.git("rev-parse", "HEAD")
        self.git("replace", self.freeze, c1)
        self.assert_fail("--expect-commit", self.freeze)

    def test_non_verilog_file_in_tt_src(self):
        self.write("tt/src/defs.vh", "`define W 8\n")
        self.commit()
        self.assert_fail()

    def test_mode_change_in_hw(self):
        (self.r / "hw/rtl/chip.ml").chmod(0o755)
        self.commit()
        self.assert_fail()

    def test_symlink_in_hw_pointing_outside(self):
        (self.r / "hw/rtl/link.ml").symlink_to("../../fw/p.s")
        self.commit()
        self.git("tag", "-f", "-a", "-m", "freeze with a link", "rtl-freeze")
        self.write("fw/p.s", "jmp 0\n")  # the link's target changes, hw/ itself does not
        self.commit()
        out = self.assert_fail()
        self.assertIn("hw/rtl/link.ml", out)

    # --- r3: repo config must not hide working-tree changes or run code
    def test_repo_checkstat_minimal_does_not_hide_a_change(self):
        self.git("config", "core.checkStat", "minimal")
        self.git("config", "core.trustctime", "false")
        f = self.r / "hw/rtl/chip.ml"
        old = f.stat().st_mtime_ns - 10 * 10**9
        os.utime(f, ns=(old, old))  # older than the index by 10 s, so git does not treat it as racily clean
        self.git("update-index", "--refresh")
        st = f.stat()
        f.write_text("let x = 2\n")  # same size
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(self.git("status", "--porcelain"), "")  # git itself is blind here
        self.assert_fail()

    def test_repo_fsmonitor_hook_is_not_run_and_does_not_hide(self):
        self.git("status")  # fill the index stat data
        marker = self.r / ".git" / "hook-ran"
        hook = self.r / ".git" / "fsm-hook"
        hook.write_text(f"#!/bin/sh\ntouch '{marker}'\nprintf '/\\0'\nexit 0\n")
        hook.chmod(0o755)
        self.git("config", "core.fsmonitor", str(hook))
        self.write("tt/src/chip.v", "module chip; wire b; endmodule\n")
        out = self.assert_fail()
        self.assertFalse(marker.exists(), out)

    def test_repo_clean_filter_does_not_hide(self):
        (self.r / ".git" / "info").mkdir(exist_ok=True)
        (self.r / ".git" / "info" / "attributes").write_text("*.ml filter=hide\n")
        self.git("config", "filter.hide.clean", "sed s/2/1/")
        self.write("hw/rtl/chip.ml", "let x = 2\n")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assert_fail()

    def test_missing_expect_commit_is_noted(self):
        out = self.assert_pass()
        self.assertIn("NOTE", out)
        self.assertIn("--expect-commit", out)

    # --- errors
    def test_missing_tag_is_exit_2(self):
        rc, out = self.run_check("--tag", "no-such-tag")
        self.assertEqual(rc, 2, out)

    def test_missing_rev_is_exit_2(self):
        rc, out = self.run_check("--rev", "0" * 40)
        self.assertEqual(rc, 2, out)

    def test_bad_option_is_exit_2(self):
        rc, out = self.run_check("--bogus")
        self.assertEqual(rc, 2, out)


if __name__ == "__main__":
    unittest.main()
