"""Tests for tools/model-indep/check_model_indep.py: the reference model must not use the single-source
encoding library hw/isa (design v1 §4 item 13: the model decodes from the isa.md bit map on its own; W2 plan
r3 WP4 "参考模型目录若依赖 hw/isa 就判红", calibrated with a planted dependency).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tools/model-indep/tests/test_check_model_indep.py
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

TOOL = pathlib.Path(__file__).resolve().parents[1] / "check_model_indep.py"


def run(model_dir):
    p = subprocess.run([sys.executable, str(TOOL), str(model_dir)], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


class Tree:
    """A fake repo with hw/isa and a clean model/ directory."""

    def __init__(self, tmp):
        self.root = pathlib.Path(tmp)
        (self.root / "hw" / "isa").mkdir(parents=True)
        (self.root / "hw" / "isa" / "dune").write_text("(library (name protoemu_isa))\n")
        self.model = self.root / "model"
        (self.model / "src").mkdir(parents=True)
        (self.model / "src" / "dune").write_text("(library (name protoemu_model) (libraries hardcaml base))\n")
        (self.model / "src" / "decode.ml").write_text(
            "(* decoder written from isa.md section 5.2 *)\nlet decode w = if w land 0xC000 = 0 then `Jmp else `Other\n")
        (self.model / "README.md").write_text("Reference model. Decodes from the isa.md bit map.\n")


class Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Tree(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_clean_model_passes(self):
        rc, out = run(self.t.model)
        self.assertEqual(rc, 0, out)
        self.assertIn("PASS", out)

    def test_dune_library_dependency_is_red(self):
        (self.t.model / "src" / "dune").write_text(
            "(library (name protoemu_model) (libraries hardcaml protoemu_isa))\n")
        rc, out = run(self.t.model)
        self.assertEqual(rc, 1, out)
        self.assertIn("protoemu_isa", out)

    def test_ocaml_module_reference_is_red(self):
        (self.t.model / "src" / "x.ml").write_text("let w = Protoemu_isa.Encoding.encode ~tw:8 \"NOP\" []\n")
        rc, out = run(self.t.model)
        self.assertEqual(rc, 1, out)
        self.assertIn("x.ml", out)

    def test_open_statement_is_red(self):
        (self.t.model / "src" / "y.ml").write_text("open Protoemu_isa\n")
        rc, out = run(self.t.model)
        self.assertEqual(rc, 1, out)

    def test_path_into_hw_isa_is_red(self):
        (self.t.model / "src" / "dune").write_text(
            "(library (name protoemu_model))\n(copy_files ../../hw/isa/encoding.ml)\n")
        rc, out = run(self.t.model)
        self.assertEqual(rc, 1, out)
        self.assertIn("hw/isa", out)

    def test_symlink_into_hw_is_red(self):
        os.symlink(self.t.root / "hw" / "isa" / "dune", self.t.model / "src" / "isa_dune")
        rc, out = run(self.t.model)
        self.assertEqual(rc, 1, out)
        self.assertIn("symlink", out)

    def test_golden_tables_are_red(self):
        (self.t.model / "golden_tw8.rle").write_text("0000 04ff ILLEGAL\n")
        rc, out = run(self.t.model)
        self.assertEqual(rc, 1, out)
        self.assertIn("golden", out)

    def test_missing_directory_is_usage_error(self):
        rc, out = run(self.t.root / "nope")
        self.assertEqual(rc, 2, out)


if __name__ == "__main__":
    unittest.main()
