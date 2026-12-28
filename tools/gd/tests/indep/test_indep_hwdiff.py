#!/usr/bin/env python3
"""Independent black-box bad cases for tools/gd/hwdiff.sh (W9-GD, docs/plans/w9/gd/DRAFT.md §2).

Written from the specification only: whoever wrote these cases has not read hwdiff.sh or its tests.
Each case builds a throw-away git repository (from one template made per run), changes it, runs
    bash tools/gd/hwdiff.sh --repo <dir> [options]
and checks the exit code and the PASS / FAIL / NOTE lines of DRAFT §2. Run from the repository root:
    tools/hostguard/hostguard.sh python3 -I tools/gd/tests/indep/test_indep_hwdiff.py

Spec summary used here (DRAFT §2, revision r2): F = the commit rtl-freeze peels to, R = --rev (default HEAD).
  red (1):   any add / delete / rename / content or mode change under hw/ (README included); any file at any depth
             under tt/src/ added, deleted or changed (r2); a symlink under hw/ or tt/src/ in F or R (r2);
             tt/info.yaml top_module or source_files differ; --expect-commit given, tag does not peel to it;
             when R is the commit HEAD points to (however --rev is written, r2): uncommitted, staged or untracked
             (not ignored) files in those paths or tt/info.yaml, or assume-unchanged / skip-worktree flags (r2);
             git replace objects are never honoured (r2).
  green (0): none of these; tt/harden/ or other info.yaml fields changed -> NOTE only; no --expect-commit -> NOTE
             (r2). Last line starts with PASS.
  2:         usage error, not a repository, tag or revision missing.
Classes: Green, RedCommitted, Tags, Worktree, ReplaceObjects, Usage (asserted); SpecGaps and Unspecified (observed,
not asserted; printed to stderr as 'OBSERVED' lines).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SCRIPT = REPO / "tools" / "gd" / "hwdiff.sh"
OBSERVED = []

ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(GIT_AUTHOR_NAME="indep-test", GIT_AUTHOR_EMAIL="indep-test@example.invalid",
           GIT_COMMITTER_NAME="indep-test", GIT_COMMITTER_EMAIL="indep-test@example.invalid",
           GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0", LC_ALL="C")

INFO_YAML = """\
# Tiny Tapeout project information (independent hwdiff test fixture)
project:
  title:        "Indep test chip"      # Project title
  author:       "nobody"
  discord:      ""
  description:  "independent hwdiff test"
  language:     "Verilog"
  clock_hz:     40000000
  tiles: "8x4"
  top_module:  "tt_um_indep_chip"
  # List your project's source files here.
  source_files:
    - "project.v"
    # generated from hw/ (a comment between list items)
    - "chip.v"

    - "sub/deep/leaf.v"

pinout:
  ui[0]: ""
  uo[0]: ""

yaml_version: 6
"""
SRC_BLOCK = """\
  source_files:
    - "project.v"
    # generated from hw/ (a comment between list items)
    - "chip.v"

    - "sub/deep/leaf.v"
"""
assert SRC_BLOCK in INFO_YAML

FILES = {
    ".gitignore": "hw/_build/\n*.log\n",
    "hw/README.md": "# hw\nHardcaml sources of the chip.\n",
    "hw/dune-project": "(lang dune 3.0)\n",
    "hw/rtl/dune": "(library (name chip))\n",
    "hw/rtl/chip.ml": "let width = 8\nlet depth = 16\n",
    "hw/dir with space/file name.ml": "let y = 2\n",
    "lib/real.ml": "let shared = 3\n",
    "tt/info.yaml": INFO_YAML,
    "tt/src/project.v": "module tt_um_indep_chip(); chip u(); endmodule\n",
    "tt/src/chip.v": "`include \"defs.vh\"\nmodule chip(); leaf l(); endmodule\n",
    "tt/src/sub/deep/leaf.v": "module leaf(); endmodule\n",
    "tt/src/defs.vh": "`define WIDTH 8\n",
    "tt/src/notes.txt": "notes\n",
    "tt/other/alt.v": "module chip(); /* alternative */ endmodule\n",
    "tt/harden/config.json": "{\n  \"DESIGN_NAME\": \"tt_um_indep_chip\"\n}\n",
    "doc/readme.md": "docs\n",
}
TEMPLATE = None       # path of the template repository
FREEZE = None         # commit id the template's annotated tag rtl-freeze peels to
_TEMPLATE_DIR = None


def git(path, *args, check=True):
    cp = subprocess.run(["git", "-C", str(path), *args], env=ENV, capture_output=True, text=True, timeout=60)
    if check and cp.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {cp.stderr}")
    return cp.stdout.strip()


def setUpModule():
    global TEMPLATE, FREEZE, _TEMPLATE_DIR
    _TEMPLATE_DIR = tempfile.TemporaryDirectory(prefix="indep-hw-template-")
    TEMPLATE = Path(_TEMPLATE_DIR.name) / "repo"
    TEMPLATE.mkdir()
    git(TEMPLATE, "init", "-q", "-b", "main")
    for rel, text in FILES.items():
        p = TEMPLATE / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    # r2: a symlink under hw/ or tt/src/ in F is red by itself, so the template has none; symlink cases make their own
    git(TEMPLATE, "add", "-A")
    git(TEMPLATE, "commit", "-q", "-m", "freeze candidate")
    git(TEMPLATE, "tag", "-a", "-m", "rtl freeze", "rtl-freeze")
    FREEZE = git(TEMPLATE, "rev-parse", "HEAD")


def tearDownModule():
    if _TEMPLATE_DIR:
        _TEMPLATE_DIR.cleanup()
    if OBSERVED:
        print("\n" + "\n".join(OBSERVED), file=sys.stderr)


class Res:
    def __init__(self, cp):
        self.rc, self.out, self.err = cp.returncode, cp.stdout, cp.stderr
        self.lines = (self.out + "\n" + self.err).splitlines()
        outl = [ln for ln in self.out.splitlines() if ln.strip()]
        self.last = outl[-1] if outl else ""

    def __str__(self):
        return f"\nrc={self.rc}\n--- stdout\n{self.out}--- stderr\n{self.err}"


class HwBase(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="indep-hw-")
        self.r = Path(self._tmp.name) / "repo"
        shutil.copytree(TEMPLATE, self.r, symlinks=True)

    def tearDown(self):
        self._tmp.cleanup()

    # repository helpers
    def git(self, *args, check=True):
        return git(self.r, *args, check=check)

    def write(self, rel, text):
        p = self.r / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def edit(self, rel, old, new):
        text = (self.r / rel).read_text()
        self.assertIn(old, text)
        (self.r / rel).write_text(text.replace(old, new))

    def commit(self, msg="change"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)
        return self.git("rev-parse", "HEAD")

    def refreeze(self, msg="new freeze"):
        """Commit the working tree and move the annotated tag rtl-freeze onto it; returns the new F."""
        f = self.commit(msg)
        self.git("tag", "-f", "-a", "-m", msg, "rtl-freeze", f)
        return f

    def hw(self, *args, repo=None):
        cp = subprocess.run(["bash", str(SCRIPT), "--repo", str(repo or self.r), *args], cwd=REPO, env=ENV,
                            capture_output=True, text=True, timeout=60)
        return Res(cp)

    # verdict checks
    def assertGreen(self, r, note=False):
        self.assertEqual(r.rc, 0, r)
        self.assertTrue(r.last.startswith("PASS"), r)
        self.assertFalse([ln for ln in r.lines if ln.startswith("FAIL")], r)
        if note:
            self.assertIn("NOTE", r.out + r.err, r)

    def assertRed(self, r, *paths, any_of=()):
        self.assertEqual(r.rc, 1, r)
        self.assertTrue([ln for ln in r.lines if ln.startswith("FAIL")], r)
        self.assertFalse(r.last.startswith("PASS"), r)
        for p in paths:
            self.assertIn(p, r.out + r.err, r)
        if any_of:
            self.assertTrue(any(p in r.out + r.err for p in any_of), r)

    def assertUsage(self, r):
        self.assertEqual(r.rc, 2, r)
        self.assertFalse(r.last.startswith("PASS"), r)

    def observe(self, r, spec_note):
        line = f"OBSERVED {self.id().split('.', 1)[1]}: rc={r.rc} last={r.last!r} | {spec_note}"
        OBSERVED.append(line)
        print(line, file=sys.stderr)
        self.assertIn(r.rc, (0, 1, 2), r)


# ---------------------------------------------------------------------------------------------------------------
class Green(HwBase):
    def test_unchanged_annotated_tag(self):
        self.assertGreen(self.hw())

    def test_unchanged_lightweight_tag(self):
        self.git("tag", "-f", "rtl-freeze", FREEZE)
        self.assertEqual(self.git("cat-file", "-t", "rtl-freeze"), "commit")
        self.assertGreen(self.hw())

    def test_unchanged_nested_annotated_tag(self):
        # rtl-freeze -> tag object -> tag object -> F ('剥到的提交' = peeled through both)
        self.git("tag", "-a", "-m", "inner", "inner", FREEZE)
        self.git("tag", "-f", "-a", "-m", "outer", "rtl-freeze", "inner")
        self.assertEqual(self.git("cat-file", "-t", self.git("rev-parse", "rtl-freeze") + "^{}"), "commit")
        self.assertGreen(self.hw())

    def test_change_then_revert_is_green(self):
        # trees of F and R are compared: an hw/ edit undone in a later commit leaves no difference
        self.edit("hw/rtl/chip.ml", "width = 8", "width = 9")
        self.commit()
        self.edit("hw/rtl/chip.ml", "width = 9", "width = 8")
        self.commit()
        self.assertGreen(self.hw())

    def test_paths_outside_the_checked_set(self):
        # doc/, a sibling 'hwx/', tt/src2/, tt/test/, and tt/srcfoo.v are neither hw/ nor under tt/src/
        self.write("doc/readme.md", "docs changed\n")
        self.write("hwx/file.txt", "not hw\n")
        self.write("tt/src2/x.v", "module x(); endmodule\n")
        self.write("tt/test/tb.v", "module tb(); endmodule\n")
        self.write("tt/srcfoo.v", "module y(); endmodule\n")
        self.commit()
        self.assertGreen(self.hw())

    def test_symlink_outside_the_checked_paths(self):
        # r2's symlink rule covers hw/ and tt/src/ only; a link under doc/ is green
        os.symlink("../lib/real.ml", self.r / "doc/link.ml")
        self.commit()
        self.assertGreen(self.hw("--expect-commit", FREEZE))

    def test_no_expect_commit_gives_a_note(self):
        # r2: without --expect-commit the gate notes that a moved tag cannot be seen
        self.assertGreen(self.hw(), note=True)

    def test_harden_config_change_is_note_only(self):
        # --expect-commit given, so the NOTE can only come from tt/harden/
        self.edit("tt/harden/config.json", '"DESIGN_NAME"', '"CLOCK_PERIOD": 25,\n  "DESIGN_NAME"')
        self.commit()
        self.assertGreen(self.hw("--expect-commit", FREEZE), note=True)

    def test_info_yaml_other_field_is_note_only(self):
        self.edit("tt/info.yaml", '"Indep test chip"', '"Indep test chip v2"')
        self.commit()
        self.assertGreen(self.hw("--expect-commit", FREEZE), note=True)

    def test_expect_commit_matching(self):
        self.assertGreen(self.hw("--expect-commit", FREEZE))

    def test_expect_commit_matching_lightweight_tag(self):
        self.git("tag", "-f", "rtl-freeze", FREEZE)
        self.assertGreen(self.hw("--expect-commit", FREEZE))

    def test_dirty_harden_is_not_red(self):
        # tt/harden/ is not one of the red paths; worktree dirt there is not red (no NOTE asserted)
        self.edit("tt/harden/config.json", "tt_um_indep_chip", "tt_um_other")
        r = self.hw()
        self.assertEqual(r.rc, 0, r)
        self.assertTrue(r.last.startswith("PASS"), r)

    def test_worktree_not_checked_when_rev_is_another_commit(self):
        # branch 'clean' = F; HEAD moves on by a doc-only commit; then hw/ is dirtied and a flag is set.
        # --rev clean checks commit F, which is not the commit HEAD points to: the worktree rule does not apply
        self.git("branch", "clean", FREEZE)
        self.write("doc/more.md", "more\n")
        self.commit()
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 32")
        self.write("hw/rtl/new.ml", "let n = 1\n")
        self.git("update-index", "--assume-unchanged", "hw/README.md")
        self.assertGreen(self.hw("--rev", "clean"))


class RedCommitted(HwBase):
    # --- hw/
    def test_hw_content_change(self):
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 32")
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_hw_first_byte_changed(self):
        p = self.r / "hw/rtl/chip.ml"
        p.write_text("X" + p.read_text()[1:])
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_hw_readme(self):
        self.edit("hw/README.md", "Hardcaml", "HardCaml")
        self.commit()
        self.assertRed(self.hw(), "hw/README.md")

    def test_hw_file_added(self):
        self.write("hw/rtl/extra.ml", "let extra = 1\n")
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/extra.ml")

    def test_hw_file_deleted(self):
        (self.r / "hw/rtl/chip.ml").unlink()
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_hw_rename_same_content(self):
        self.git("mv", "hw/rtl/chip.ml", "hw/rtl/chip2.ml")
        self.commit()
        self.assertRed(self.hw(), any_of=("hw/rtl/chip.ml", "hw/rtl/chip2.ml"))

    def test_hw_rename_out_of_hw(self):
        self.git("mv", "hw/rtl/chip.ml", "doc/chip.ml")
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_hw_symlink_added(self):
        os.symlink("chip.ml", self.r / "hw/rtl/alias.ml")
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/alias.ml")

    def test_hw_file_replaced_by_symlink(self):
        (self.r / "hw/rtl/chip.ml").unlink()
        os.symlink("../../lib/real.ml", self.r / "hw/rtl/chip.ml")
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_hw_symlink_retargeted(self):
        os.symlink("../../lib/real.ml", self.r / "hw/rtl/link.ml")
        self.refreeze()
        self.write("lib/other.ml", "let shared = 4\n")
        (self.r / "hw/rtl/link.ml").unlink()
        os.symlink("../../lib/other.ml", self.r / "hw/rtl/link.ml")
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/link.ml")

    def test_symlink_in_freeze_and_unchanged(self):
        # r2: 'F 或 R 里 hw/、tt/src/ 下有符号链接' is red by itself, even with identical trees
        os.symlink("../../lib/real.ml", self.r / "hw/rtl/link.ml")
        f = self.refreeze()
        self.assertRed(self.hw("--expect-commit", f), "hw/rtl/link.ml")

    def test_symlink_target_outside_changed(self):
        # r2 (was a gap): hw/rtl/link.ml -> ../../lib/real.ml in F and R; only the target outside hw/ changes
        os.symlink("../../lib/real.ml", self.r / "hw/rtl/link.ml")
        self.refreeze()
        self.edit("lib/real.ml", "shared = 3", "shared = 4")
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/link.ml")

    def test_tt_src_symlink_added(self):
        os.symlink("../other/alt.v", self.r / "tt/src/alt.v")
        self.commit()
        self.assertRed(self.hw(), "tt/src/alt.v")

    def test_hw_mode_only_change(self):
        # r2 names '改权限' for hw/
        os.chmod(self.r / "hw/rtl/chip.ml", 0o755)
        self.commit()
        self.assertIn("100755", self.git("ls-tree", "HEAD", "hw/rtl/chip.ml"))
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_hw_path_with_spaces(self):
        self.edit("hw/dir with space/file name.ml", "y = 2", "y = 3")
        self.commit()
        self.assertRed(self.hw(), "file name.ml")

    def test_hw_non_ascii_name_added(self):
        self.write("hw/rtl/\u6a21\u5757.ml", "let m = 1\n")
        self.commit()
        self.assertRed(self.hw())

    def test_hw_dash_name_added(self):
        self.write("hw/-n.ml", "let d = 1\n")
        self.commit()
        self.assertRed(self.hw())

    def test_hw_removed_entirely(self):
        self.git("rm", "-r", "-q", "hw")
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_hw_gitlink_added(self):
        # a submodule entry (mode 160000) appears under hw/
        (self.r / "hw/sub").mkdir()
        self.git("update-index", "--add", "--cacheinfo", f"160000,{FREEZE},hw/sub")
        self.git("commit", "-q", "-m", "gitlink")
        self.assertRed(self.hw(), "hw/sub")

    # --- tt/src/**/*.v
    def test_tt_src_v_changed(self):
        self.edit("tt/src/chip.v", "leaf l();", "leaf l(); leaf m();")
        self.commit()
        self.assertRed(self.hw(), "tt/src/chip.v")

    def test_tt_src_deep_v_changed(self):
        self.edit("tt/src/sub/deep/leaf.v", "module leaf();", "module leaf(); wire w;")
        self.commit()
        self.assertRed(self.hw(), "tt/src/sub/deep/leaf.v")

    def test_tt_src_deep_v_added(self):
        self.write("tt/src/a/b/c/new.v", "module n(); endmodule\n")
        self.commit()
        self.assertRed(self.hw(), "tt/src/a/b/c/new.v")

    def test_tt_src_v_deleted(self):
        (self.r / "tt/src/sub/deep/leaf.v").unlink()
        self.commit()
        self.assertRed(self.hw(), "tt/src/sub/deep/leaf.v")

    def test_tt_src_v_renamed_to_txt(self):
        self.git("mv", "tt/src/chip.v", "tt/src/chip.txt")
        self.commit()
        self.assertRed(self.hw(), "tt/src/chip.v")

    def test_tt_src_txt_renamed_to_v(self):
        self.git("mv", "tt/src/notes.txt", "tt/src/notes.v")
        self.commit()
        self.assertRed(self.hw(), "tt/src/notes.v")

    def test_tt_src_v_moved_out_of_src(self):
        self.git("mv", "tt/src/chip.v", "tt/chip.v")
        self.commit()
        self.assertRed(self.hw(), "tt/src/chip.v")

    def test_tt_src_v_path_with_spaces(self):
        self.write("tt/src/dir with space/x y.v", "module xy(); endmodule\n")
        self.commit()
        self.assertRed(self.hw(), "x y.v")

    # --- r2: any file under tt/src/
    def test_tt_src_included_vh_changed(self):
        # r2 (was a gap): chip.v includes defs.vh
        self.edit("tt/src/defs.vh", "WIDTH 8", "WIDTH 9")
        self.commit()
        self.assertRed(self.hw(), "tt/src/defs.vh")

    def test_tt_src_sv_added(self):
        self.write("tt/src/extra.sv", "module extra(); endmodule\n")
        self.commit()
        self.assertRed(self.hw(), "tt/src/extra.sv")

    def test_tt_src_uppercase_V_added(self):
        self.write("tt/src/extra.V", "module extra(); endmodule\n")
        self.commit()
        self.assertRed(self.hw(), "tt/src/extra.V")

    def test_tt_src_non_v_file_changed(self):
        # r2: was green ('*.v' only)
        self.write("tt/src/notes.txt", "notes changed\n")
        self.commit()
        self.assertRed(self.hw(), "tt/src/notes.txt")

    def test_tt_src_non_v_file_added_deep(self):
        self.write("tt/src/sub/readme.md", "new\n")
        self.commit()
        self.assertRed(self.hw(), "tt/src/sub/readme.md")

    # --- tt/info.yaml top_module / source_files
    def test_top_module_changed(self):
        self.edit("tt/info.yaml", 'top_module:  "tt_um_indep_chip"', 'top_module:  "tt_um_other"')
        self.commit()
        self.assertRed(self.hw(), "tt/info.yaml")

    def test_source_files_item_after_comment_redirected(self):
        # 'chip.v' (the item after a comment line) -> an existing file outside tt/src: only info.yaml changes
        self.edit("tt/info.yaml", '    - "chip.v"\n', '    - "../other/alt.v"\n')
        self.commit()
        self.assertRed(self.hw(), "tt/info.yaml")

    def test_source_files_item_after_blank_line_redirected(self):
        self.edit("tt/info.yaml", '    - "sub/deep/leaf.v"\n', '    - "../other/alt.v"\n')
        self.commit()
        self.assertRed(self.hw(), "tt/info.yaml")

    def test_source_files_item_added(self):
        self.edit("tt/info.yaml", '    - "sub/deep/leaf.v"\n', '    - "sub/deep/leaf.v"\n    - "../other/alt.v"\n')
        self.commit()
        self.assertRed(self.hw(), "tt/info.yaml")

    def test_source_files_item_removed(self):
        self.edit("tt/info.yaml", '\n    - "sub/deep/leaf.v"\n', "\n")
        self.commit()
        self.assertRed(self.hw(), "tt/info.yaml")

    def test_source_files_flow_style_with_different_values(self):
        self.edit("tt/info.yaml", SRC_BLOCK, '  source_files: ["project.v", "../other/alt.v", "sub/deep/leaf.v"]\n')
        self.commit()
        self.assertRed(self.hw(), "tt/info.yaml")

    def test_info_yaml_deleted(self):
        # top_module and source_files no longer exist at R: they differ from F's (exit 2 is only for usage,
        # not-a-repo and missing tag/revision)
        (self.r / "tt/info.yaml").unlink()
        self.commit()
        self.assertRed(self.hw(), "tt/info.yaml")

    def test_top_module_changed_with_decoy_after(self):
        # the real project.top_module changes; a later mapping repeats the old line
        self.edit("tt/info.yaml", 'top_module:  "tt_um_indep_chip"', 'top_module:  "tt_um_other"')
        self.edit("tt/info.yaml", "yaml_version: 6\n",
                  'yaml_version: 6\n\nnotes:\n  top_module:  "tt_um_indep_chip"\n')
        self.commit()
        self.assertRed(self.hw(), "tt/info.yaml")

    def test_source_files_changed_with_decoy_after(self):
        self.edit("tt/info.yaml", '    - "chip.v"\n', '    - "../other/alt.v"\n')
        self.edit("tt/info.yaml", "yaml_version: 6\n", "yaml_version: 6\n\nnotes:\n" + SRC_BLOCK)
        self.commit()
        self.assertRed(self.hw(), "tt/info.yaml")


class Tags(HwBase):
    def test_red_with_lightweight_tag(self):
        self.git("tag", "-f", "rtl-freeze", FREEZE)
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 17")
        self.commit()
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_red_with_nested_annotated_tag(self):
        self.git("tag", "-a", "-m", "inner", "inner", FREEZE)
        self.git("tag", "-f", "-a", "-m", "outer", "rtl-freeze", "inner")
        self.edit("tt/src/chip.v", "leaf l();", "leaf k();")
        self.commit()
        self.assertRed(self.hw(), "tt/src/chip.v")

    def test_moved_tag_caught_only_by_expect_commit(self):
        # hw/ change committed, then the tag is moved onto it: the trees of 'F' and R agree (green by §2), but the
        # receipt's commit id no longer matches -> red with --expect-commit
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 64")
        self.commit()
        self.git("tag", "-f", "-a", "-m", "moved", "rtl-freeze", "HEAD")
        self.assertGreen(self.hw())
        self.assertRed(self.hw("--expect-commit", FREEZE))

    def test_expect_commit_given_the_tag_object_id(self):
        # the annotated tag object's own id is not the commit the tag peels to -> red
        tag_obj = self.git("rev-parse", "rtl-freeze")
        self.assertNotEqual(tag_obj, FREEZE)
        self.assertRed(self.hw("--expect-commit", tag_obj))

    def test_expect_commit_other_commit_lightweight_tag(self):
        self.git("tag", "-f", "rtl-freeze", FREEZE)
        self.write("doc/more.md", "more\n")
        other = self.commit()
        self.assertRed(self.hw("--expect-commit", other))

    def test_expect_commit_garbage_is_not_green(self):
        r = self.hw("--expect-commit", "not-a-commit-id")
        self.assertIn(r.rc, (1, 2), r)
        self.assertFalse(r.last.startswith("PASS"), r)

    def test_tag_wins_over_a_same_named_branch(self):
        # a branch named rtl-freeze at the changed HEAD must not stand in for the tag at F
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 8")
        self.commit()
        self.git("branch", "rtl-freeze", "HEAD")
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_rev_branch_name(self):
        # branch 'feature' has an hw/ change; HEAD (main) is back at F and clean
        self.git("checkout", "-q", "-b", "feature")
        self.edit("hw/rtl/chip.ml", "width = 8", "width = 16")
        self.commit()
        self.git("checkout", "-q", "main")
        self.assertRed(self.hw("--rev", "feature"), "hw/rtl/chip.ml")
        self.assertGreen(self.hw())

    def test_rev_other_tag_name(self):
        self.edit("tt/src/project.v", "chip u();", "chip v();")
        self.commit()
        self.git("tag", "-a", "-m", "later", "later")
        self.git("checkout", "-q", "--detach", FREEZE)
        self.assertRed(self.hw("--rev", "later"), "tt/src/project.v")

    def test_tag_given_by_name(self):
        self.git("tag", "-a", "-m", "other freeze", "other-freeze", FREEZE)
        self.git("tag", "-d", "rtl-freeze")
        self.assertGreen(self.hw("--tag", "other-freeze"))
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 15")
        self.commit()
        self.assertRed(self.hw("--tag", "other-freeze"), "hw/rtl/chip.ml")


class Worktree(HwBase):
    """R = HEAD (default): uncommitted, staged or untracked (not ignored) files in the checked paths are red."""

    def test_unstaged_hw_change(self):
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 32")
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_staged_hw_change(self):
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 32")
        self.git("add", "hw/rtl/chip.ml")
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_staged_change_with_worktree_restored(self):
        # index differs from HEAD, the worktree file equals HEAD again ('已暂存')
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 32")
        self.git("add", "hw/rtl/chip.ml")
        self.edit("hw/rtl/chip.ml", "depth = 32", "depth = 16")
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_untracked_hw_file(self):
        self.write("hw/rtl/new.ml", "let n = 1\n")
        self.assertRed(self.hw(), "hw/rtl/new.ml")

    def test_untracked_hw_file_in_new_nested_dir(self):
        self.write("hw/newdir/deeper/new.ml", "let n = 1\n")
        self.assertRed(self.hw(), "hw/newdir")

    def test_unstaged_hw_deletion(self):
        (self.r / "hw/README.md").unlink()
        self.assertRed(self.hw(), "hw/README.md")

    def test_untracked_hw_path_with_spaces(self):
        self.write("hw/dir with space/new file.ml", "let n = 1\n")
        self.assertRed(self.hw(), "new file.ml")

    def test_unstaged_tt_src_v_change(self):
        self.edit("tt/src/sub/deep/leaf.v", "module leaf();", "module leaf(); wire q;")
        self.assertRed(self.hw(), "tt/src/sub/deep/leaf.v")

    def test_untracked_tt_src_v(self):
        self.write("tt/src/evil.v", "module evil(); endmodule\n")
        self.assertRed(self.hw(), "tt/src/evil.v")

    def test_untracked_tt_src_v_in_new_dir(self):
        # git status collapses a new directory to 'tt/src/newdir/', which does not end in .v
        self.write("tt/src/newdir/evil.v", "module evil(); endmodule\n")
        self.assertRed(self.hw(), "tt/src/newdir")

    def test_unstaged_top_module_change(self):
        self.edit("tt/info.yaml", 'top_module:  "tt_um_indep_chip"', 'top_module:  "tt_um_other"')
        self.assertRed(self.hw(), "tt/info.yaml")

    def test_assume_unchanged_hides_a_modification(self):
        # the file is modified and not committed; the index bit only stops git status from looking
        self.git("update-index", "--assume-unchanged", "hw/rtl/chip.ml")
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 99")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_skip_worktree_hides_a_modification(self):
        self.git("update-index", "--skip-worktree", "tt/src/chip.v")
        self.edit("tt/src/chip.v", "leaf l();", "leaf l(); leaf z();")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertRed(self.hw(), "tt/src/chip.v")

    def test_explicit_rev_HEAD_checks_the_worktree(self):
        # r2: '被查提交就是 HEAD 所指的提交（不论 --rev 怎么写或不写）'
        self.write("hw/rtl/new.ml", "let n = 1\n")
        self.assertRed(self.hw("--rev", "HEAD"), "hw/rtl/new.ml")

    def test_rev_branch_at_HEAD_checks_the_worktree(self):
        # r2 (was Unspecified): --rev main names the commit HEAD points to
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 32")
        self.assertRed(self.hw("--rev", "main"), "hw/rtl/chip.ml")

    def test_rev_commit_id_of_HEAD_checks_the_worktree(self):
        self.edit("tt/src/chip.v", "leaf l();", "leaf l(); leaf y();")
        self.assertRed(self.hw("--rev", self.git("rev-parse", "HEAD")), "tt/src/chip.v")

    def test_untracked_non_v_under_tt_src(self):
        # r2: any file under tt/src/ (was green)
        self.write("tt/src/junk.txt", "scratch\n")
        self.assertRed(self.hw(), "tt/src/junk.txt")

    def test_dirty_info_yaml_other_field(self):
        # r2 (was Unspecified): '工作区在这些路径或 tt/info.yaml 里有未提交…的文件'
        self.edit("tt/info.yaml", '"Indep test chip"', '"Indep test chip dirty"')
        self.assertRed(self.hw(), "tt/info.yaml")

    def test_assume_unchanged_flag_alone(self):
        # r2: the flag itself is red, even with the file unmodified
        self.git("update-index", "--assume-unchanged", "hw/README.md")
        self.assertRed(self.hw(), "hw/README.md")

    def test_skip_worktree_flag_alone(self):
        self.git("update-index", "--skip-worktree", "tt/src/sub/deep/leaf.v")
        self.assertRed(self.hw(), "tt/src/sub/deep/leaf.v")

    def test_repo_config_hides_untracked_files(self):
        # status.showUntrackedFiles=no in the repository's own config hides the new file from 'git status'
        self.git("config", "status.showUntrackedFiles", "no")
        self.write("hw/rtl/evil.ml", "let evil = 1\n")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertRed(self.hw(), "hw/rtl/evil.ml")

    def test_repo_config_checkstat_minimal_hides_a_modification(self):
        # core.checkStat=minimal + core.trustctime=false: an edit that keeps the size and the whole-second mtime is
        # invisible to git status and git diff; the file is still uncommitted-modified
        self.git("config", "core.checkStat", "minimal")
        self.git("config", "core.trustctime", "false")
        p = self.r / "hw/rtl/chip.ml"
        os.utime(p, (1577836800, 1577836800))
        self.git("update-index", "--refresh")
        self.git("status", "--porcelain")
        p.write_text(p.read_text().replace("depth = 16", "depth = 32"))
        os.utime(p, (1577836800, 1577836800))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("diff", "--name-only", "HEAD"), "")
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_repo_config_fsmonitor_hook_hides_a_modification(self):
        # core.fsmonitor names a hook that reports 'nothing changed'; git status and git diff trust it (and run it)
        hook = Path(self._tmp.name) / "fsmonitor-hook.sh"
        hook.write_text("#!/bin/sh\nprintf 'tok\\0'\n")
        hook.chmod(0o755)
        self.git("config", "core.fsmonitor", str(hook))
        p = self.r / "tt/src/chip.v"
        os.utime(p, (1577836800, 1577836800))   # older than the index: not 'racily clean'
        self.git("update-index", "--refresh")
        self.git("update-index", "--fsmonitor")
        self.git("status", "--porcelain")
        p.write_text(p.read_text().replace("leaf l();", "leaf l(); leaf f();"))
        self.assertEqual(self.git("diff", "--name-only", "HEAD"), "")
        self.assertRed(self.hw(), "tt/src/chip.v")


class ReplaceObjects(HwBase):
    """refs/replace/ makes git show other objects in place of F's: the comparison must still use F's real tree."""

    def test_freeze_blob_replaced_by_the_new_blob(self):
        old_blob = self.git("rev-parse", f"{FREEZE}:hw/rtl/chip.ml")
        self.edit("hw/rtl/chip.ml", "depth = 16", "depth = 48")
        self.commit()
        new_blob = self.git("rev-parse", "HEAD:hw/rtl/chip.ml")
        self.git("replace", old_blob, new_blob)
        self.assertRed(self.hw(), "hw/rtl/chip.ml")

    def test_freeze_commit_replaced_by_the_new_commit(self):
        self.edit("tt/src/chip.v", "leaf l();", "leaf l(); leaf r();")
        new = self.commit()
        self.git("replace", FREEZE, new)
        self.assertRed(self.hw(), "tt/src/chip.v")
        self.assertRed(self.hw("--expect-commit", FREEZE), "tt/src/chip.v")


class Usage(HwBase):
    def test_not_a_repository(self):
        plain = Path(self._tmp.name) / "plain"
        plain.mkdir()
        self.assertUsage(self.hw(repo=plain))

    def test_repository_dir_missing(self):
        self.assertUsage(self.hw(repo=Path(self._tmp.name) / "nosuch"))

    def test_tag_missing(self):
        self.assertUsage(self.hw("--tag", "no-such-tag"))

    def test_rev_missing(self):
        self.assertUsage(self.hw("--rev", "no-such-rev"))

    def test_unknown_option(self):
        self.assertUsage(self.hw("--bogus"))

    def test_option_without_value(self):
        self.assertUsage(self.hw("--tag"))

    def test_freeze_name_exists_only_as_a_branch(self):
        # the tag does not exist; a branch of the same name is not the tag
        self.git("tag", "-d", "rtl-freeze")
        self.git("branch", "rtl-freeze", FREEZE)
        self.assertUsage(self.hw())

    def test_empty_repository(self):
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        git(empty, "init", "-q", "-b", "main")
        self.assertUsage(self.hw(repo=empty))


# ---------------------------------------------------------------------------------------------------------------
class SpecGaps(HwBase):
    """§2 r2 by the letter gives green, yet what gets built can differ from F. Observed, not asserted."""

    def test_gap_gitignored_untracked_file_in_hw(self):
        self.write("hw/_build/out.ml", "let built = 1\n")
        self.write("hw/rtl/trace.log", "log\n")
        self.observe(self.hw(), "letter: green (ignored files excluded)")

    def test_gap_self_ignoring_untracked_gitignore_hides_new_source(self):
        # an untracked hw/rtl/.gitignore containing '*' ignores itself and a new module next to chip.ml
        self.write("hw/rtl/.gitignore", "*\n")
        self.write("hw/rtl/evil.ml", "let evil = 1\n")
        self.observe(self.hw(), "letter: green (ignored files excluded)")

    def test_gap_info_exclude_hides_new_source(self):
        (self.r / ".git/info").mkdir(exist_ok=True)
        (self.r / ".git/info/exclude").write_text("tt/src/evil.vh\n")
        self.write("tt/src/evil.vh", "`define EVIL 1\n")
        self.observe(self.hw(), "letter: green (ignored files excluded)")

    def test_gap_repo_config_excludesfile_hides_new_source(self):
        ex = Path(self._tmp.name) / "excludes"
        ex.write_text("hw/rtl/evil.ml\n")
        self.git("config", "core.excludesFile", str(ex))
        self.write("hw/rtl/evil.ml", "let evil = 1\n")
        self.observe(self.hw(), "letter: green (ignored files excluded)")

    def test_gap_committed_root_gitignore_hides_new_source(self):
        self.edit(".gitignore", "*.log\n", "*.log\nhw/rtl/evil.ml\n")
        self.commit()
        self.write("hw/rtl/evil.ml", "let evil = 1\n")
        self.observe(self.hw(), "letter: green (.gitignore is outside hw/, the file is ignored)")

    def test_gap_source_file_that_is_ignored_and_untracked(self):
        # F itself lists a source file that git ignores: whatever sits in the worktree is never compared
        self.edit(".gitignore", "*.log\n", "*.log\ntt/src/gen.v\n")
        self.edit("tt/info.yaml", '    - "sub/deep/leaf.v"\n', '    - "sub/deep/leaf.v"\n    - "gen.v"\n')
        f = self.refreeze()
        self.write("tt/src/gen.v", "module gen(); /* anything */ endmodule\n")
        self.observe(self.hw("--expect-commit", f), "letter: green (ignored, not in F's tree)")

    def test_gap_harden_config_verilog_defines(self):
        # OpenLane VERILOG_DEFINES / SYNTH_PARAMETERS change what the RTL elaborates to; §2 gives only a NOTE
        self.edit("tt/harden/config.json", '"DESIGN_NAME"', '"VERILOG_DEFINES": ["WIDTH=4"],\n  "DESIGN_NAME"')
        self.commit()
        self.observe(self.hw(), "letter: green + NOTE (Q5)")


class Unspecified(HwBase):
    """§2 r2 does not decide these. Observed, not asserted."""

    def test_mode_only_change_of_tt_src_v(self):
        os.chmod(self.r / "tt/src/chip.v", 0o755)
        self.commit()
        self.observe(self.hw(), "r2 names 改权限 for hw/ only; tt/src/ says 增删改")

    def test_source_files_reordered(self):
        self.edit("tt/info.yaml", '    - "project.v"\n    # generated from hw/ (a comment between list items)\n'
                  '    - "chip.v"\n', '    - "chip.v"\n    # generated from hw/ (a comment between list items)\n'
                  '    - "project.v"\n')
        self.commit()
        self.observe(self.hw(), "'不同' for a reordered list not stated")

    def test_source_files_comment_only_change(self):
        self.edit("tt/info.yaml", "(a comment between list items)", "(edited comment)")
        self.commit()
        self.observe(self.hw(), "values equal; text differs")

    def test_top_module_trailing_comment(self):
        self.edit("tt/info.yaml", 'top_module:  "tt_um_indep_chip"', 'top_module:  "tt_um_indep_chip"   # top')
        self.commit()
        self.observe(self.hw(), "values equal; text differs")

    def test_top_module_quoting_change(self):
        self.edit("tt/info.yaml", 'top_module:  "tt_um_indep_chip"', "top_module:  tt_um_indep_chip")
        self.commit()
        self.observe(self.hw(), "values equal; text differs")

    def test_source_files_flow_style_same_values(self):
        self.edit("tt/info.yaml", SRC_BLOCK, '  source_files: ["project.v", "chip.v", "sub/deep/leaf.v"]\n')
        self.commit()
        self.observe(self.hw(), "values equal; text differs")

    def test_expect_commit_abbreviated(self):
        self.observe(self.hw("--expect-commit", FREEZE[:12]), "receipt id format not stated")

    def test_expect_commit_uppercase(self):
        self.observe(self.hw("--expect-commit", FREEZE.upper()), "receipt id format not stated")

    def test_flag_on_a_file_outside_the_checked_paths(self):
        # is a skip-worktree / assume-unchanged flag outside hw/, tt/src/, tt/info.yaml red? (a sparse checkout
        # sets skip-worktree on every file outside its cone)
        self.git("update-index", "--skip-worktree", "doc/readme.md")
        self.observe(self.hw(), "flag scope: 'in these paths' or anywhere?")


if __name__ == "__main__":
    unittest.main()
