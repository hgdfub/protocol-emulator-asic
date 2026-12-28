# SPDX-License-Identifier: Apache-2.0
"""Tests for tt/harden/make_pdn.py (W6-F1 item N1, 2026-12-01; written before the generator).

The product PDN script tt/harden/protoemu_pdn.tcl is derived from the P0-2 probe's checked pdngen wrapper
(probe/sram/src/protoemu_sram_pdn.tcl) for the 8x4 tile. Expected numbers are derived here independently of the
generator:
  - tall stripe pairs: probe/sram/tools/geom_check.py's lattice rule (POWER = core xMin + VOFFSET + n VPITCH, a pair
    counts while its GROUND stripe fits the core) on the 8x4 DEF of tt-support-tools d66cf179 (test fixture) and the
    frozen FP_PDN_V* of tt/harden/config.json: core 2.88..1721.28, last GROUND right edge 1720.95, n = 0..25 -> 26;
  - macros: the instance count of MACROS in tt/harden/config.json (4); crossings 8 per macro (4 POWER + 4 GROUND
    stripes over each macro, probe receipt: 32 for 4 macros); 4 stripes per supply pin.
usage: tools/hostguard/hostguard.sh python3 test/tt/test_make_pdn.py
       MAKE_PDN_UNDER_TEST=<path> runs the cases against another copy of the generator."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
GEN = os.environ.get("MAKE_PDN_UNDER_TEST", os.path.join(REPO, "tt", "harden", "make_pdn.py"))
SRC = os.path.join(REPO, "probe", "sram", "src", "protoemu_sram_pdn.tcl")
OUT = os.path.join(REPO, "tt", "harden", "protoemu_pdn.tcl")
CFG = os.path.join(REPO, "tt", "harden", "config.json")
DEF8 = os.path.join(HERE, "fixtures", "tt_block_8x4_pgvdd.def")

_spec = importlib.util.spec_from_file_location("geom_check", os.path.join(REPO, "probe", "sram", "tools", "geom_check.py"))
geom_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(geom_check)


def gen(*args, timeout=60):
    return subprocess.run([sys.executable, GEN, *args], capture_output=True, text=True, timeout=timeout)


def expect_value(text, name):
    m = re.findall(r"^set ::pp_expect_" + name + r"\s+(\d+)", text, re.M)
    return [int(v) for v in m]


def lattice_pairs_8x4():
    cfg = json.load(open(CFG))
    d = geom_check.Def(DEF8)
    return len(geom_check.stripes(cfg, d.core)), d.core


class Committed(unittest.TestCase):
    def test_check_up_to_date(self):
        r = gen("--check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("make_pdn --check: up to date", r.stdout)

    def test_independent_lattice_count_is_26(self):
        n, core = lattice_pairs_8x4()
        self.assertEqual(core[0], 2880)
        self.assertEqual(core[2], 1721280)
        self.assertEqual(n, 26)

    def test_exact_counts(self):
        text = open(OUT).read()
        n, _ = lattice_pairs_8x4()
        macros = sum(len(m["instances"]) for m in json.load(open(CFG))["MACROS"].values())
        self.assertEqual(expect_value(text, "tall_pairs"), [n])
        self.assertEqual(expect_value(text, "macros"), [macros])
        self.assertEqual(expect_value(text, "crossings"), [8 * macros])
        self.assertEqual(expect_value(text, "per_pin"), [4])

    def test_no_6x4_left(self):
        text = open(OUT).read()
        self.assertNotIn("6x4", text)
        self.assertNotIn("n = 0..18", text)
        self.assertIn("8x4", text)

    def test_only_header_and_count_block_differ(self):
        """Every line from the first BEGIN marker on is the probe's, except the exact-count block."""
        def body(lines):
            i = next(i for i, l in enumerate(lines) if l.startswith("# ==== BEGIN verbatim"))
            a = next(j for j in range(i, len(lines)) if lines[j].startswith("# protoemu addition"))
            b = next(j for j in range(a, len(lines)) if lines[j].startswith("set ::pp_expect_tall_pairs"))
            return lines[i:a] + lines[b + 1:], lines[a:b + 1]
        src = open(SRC).read().splitlines()
        out = open(OUT).read().splitlines()
        (bs, block_src), (bo, block_out) = body(src), body(out)
        self.assertEqual(bs, bo)
        self.assertNotEqual(block_src, block_out)
        self.assertEqual(src[:17], out[:17])   # the LibreLane / OpenLane licence header


class Generator(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.t)

    def test_writes_same_as_committed(self):
        out = os.path.join(self.t, "pdn.tcl")
        r = gen("--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(out).read(), open(OUT).read())

    def test_check_stale_copy_fails(self):
        out = os.path.join(self.t, "pdn.tcl")
        shutil.copy(OUT, out)
        with open(out, "a") as f:
            f.write("# edited by hand\n")
        r = gen("--check", "--out", out)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("OUT OF DATE", r.stdout)

    def test_check_missing_out_fails(self):
        r = gen("--check", "--out", os.path.join(self.t, "nothere.tcl"))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("OUT OF DATE", r.stdout)

    def test_source_block_changed_refused(self):
        src = os.path.join(self.t, "src.tcl")
        text = open(SRC).read().replace("set ::pp_expect_tall_pairs 19", "set ::pp_expect_tall_pairs 20")
        open(src, "w").write(text)
        out = os.path.join(self.t, "pdn.tcl")
        r = gen("--src", src, "--out", out)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("not found exactly once", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(out))


class IoErrors(unittest.TestCase):
    """W6-F1c item 1 (2026-12-02; blind case W6-E D10, ruling W6-30): an input or output that cannot be read or written
    is an IO error, exit 2 (README section 1: "2 usage / IO"), with one line `make_pdn: ...` and no traceback; exit 1
    stays "out of date" and "a block not found". Written before the change: D10 saw exit 1 for a missing --src."""

    def setUp(self):
        self.t = tempfile.mkdtemp()

    def tearDown(self):
        for root, dirs, _ in os.walk(self.t):
            for d in dirs:
                os.chmod(os.path.join(root, d), 0o755)
        shutil.rmtree(self.t)

    def assertIoError(self, r, path):
        text = r.stdout + r.stderr
        self.assertEqual(r.returncode, 2, text)
        self.assertNotIn("Traceback", text)
        self.assertNotIn("up to date", text)
        self.assertNotIn("OUT OF DATE", text)
        lines = [l for l in text.splitlines() if l.strip()]
        self.assertEqual(len(lines), 1, text)
        self.assertTrue(lines[0].startswith("make_pdn: "), text)
        self.assertIn(path, lines[0])

    def test_check_missing_src(self):
        src = os.path.join(self.t, "missing.tcl")
        self.assertIoError(gen("--check", "--src", src), src)

    def test_write_missing_src_writes_nothing(self):
        src, out = os.path.join(self.t, "missing.tcl"), os.path.join(self.t, "pdn.tcl")
        self.assertIoError(gen("--src", src, "--out", out), src)
        self.assertFalse(os.path.exists(out))

    def test_write_into_missing_directory(self):
        out = os.path.join(self.t, "no", "such", "dir", "pdn.tcl")
        self.assertIoError(gen("--out", out), out)

    def test_check_unreadable_out(self):
        out = os.path.join(self.t, "pdn.tcl")
        shutil.copy(OUT, out)
        os.chmod(out, 0)
        if os.access(out, os.R_OK):
            self.skipTest("running with privileges that ignore file modes")
        self.assertIoError(gen("--check", "--out", out), out)

    def test_missing_out_is_still_out_of_date(self):
        """A product script that does not exist is not up to date (exit 1, as before; blind case D11 allows 1 or 2)."""
        r = gen("--check", "--out", os.path.join(self.t, "nothere.tcl"))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("OUT OF DATE", r.stdout)

    def test_check_out_is_a_directory(self):
        """W6-F1d item 3 (2026-12-02; blind case W6-E part 3 O03, ruling W6-33 (2); written before the change): --out
        naming a directory is a product script that exists but cannot be read (README section 1: "2 usage / IO: a ...
        product script that cannot be read"), not a missing one: exit 2, the one line `make_pdn: cannot read --out
        <dir>: ...`. O03 saw `make_pdn --check: OUT OF DATE (...)`, exit 1."""
        d = os.path.join(self.t, "adir")
        os.mkdir(d)
        r = gen("--check", "--out", d)
        self.assertIoError(r, d)
        self.assertTrue(r.stdout.startswith(f"make_pdn: cannot read --out {d}: "), r.stdout + r.stderr)

    def test_write_out_is_a_directory(self):
        """Control (W6-F1d item 3): writing to a directory is already the IO error `make_pdn: cannot write ...`, exit 2."""
        d = os.path.join(self.t, "adir")
        os.mkdir(d)
        r = gen("--out", d)
        self.assertIoError(r, d)
        self.assertTrue(r.stdout.startswith(f"make_pdn: cannot write --out {d}: "), r.stdout + r.stderr)


class CheckNonRegularOut(unittest.TestCase):
    """W7-SMALL item 2 (P05, W6-38; 2026-12-16; written before the change): `--check --out` naming anything that is not
    a regular file (a FIFO, a socket, a device, a directory, or a link to one of them) is refused before it is opened:
    exit 2, the one line `make_pdn: cannot read --out <path>: not a regular file (...)`. Measured before the change
    (docs/plans/w7-s15b/raw/item4-p05-fifo.txt): a FIFO with no writer hangs (rc 124 at a 15 s bound). A tightening
    only: a regular file, or a link to one, behaves as before (controls below). Uses IoErrors' fixture and check."""

    BOUND = 15  # seconds: a hang is a failure of this test, not of the suite

    setUp = IoErrors.setUp
    tearDown = IoErrors.tearDown
    assertIoError = IoErrors.assertIoError

    def check(self, out):
        try:
            return gen("--check", "--out", out, timeout=self.BOUND)
        except subprocess.TimeoutExpired:
            self.fail(f"make_pdn --check --out {out} did not finish within {self.BOUND} s (hangs on a non-regular file)")

    def assertRefused(self, out):
        r = self.check(out)
        self.assertIoError(r, out)
        self.assertTrue(r.stdout.startswith(f"make_pdn: cannot read --out {out}: not a regular file"), r.stdout + r.stderr)

    def test_check_out_is_a_fifo_without_writer(self):
        p = os.path.join(self.t, "fifo")
        os.mkfifo(p)
        self.assertRefused(p)

    def test_check_out_is_a_socket(self):
        import socket
        p = os.path.join(self.t, "sock")
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.bind(p)
            self.assertRefused(p)
        finally:
            s.close()

    def test_check_out_is_a_char_device(self):
        """/dev/null reads as empty, so before the change it was OUT OF DATE (1); it is not a product script either."""
        if not os.path.exists(os.devnull):
            self.skipTest("no null device")
        self.assertRefused(os.devnull)

    def test_check_out_is_a_link_to_a_fifo(self):
        f = os.path.join(self.t, "fifo")
        os.mkfifo(f)
        p = os.path.join(self.t, "link")
        os.symlink(f, p)
        self.assertRefused(p)

    def test_check_out_is_a_directory_message(self):
        d = os.path.join(self.t, "adir")
        os.mkdir(d)
        self.assertRefused(d)

    def test_control_regular_copy_up_to_date(self):
        out = os.path.join(self.t, "pdn.tcl")
        shutil.copy(OUT, out)
        r = self.check(out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("up to date", r.stdout)

    def test_control_link_to_regular_copy_up_to_date(self):
        out = os.path.join(self.t, "pdn.tcl")
        shutil.copy(OUT, out)
        p = os.path.join(self.t, "link")
        os.symlink(out, p)
        r = self.check(p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("up to date", r.stdout)

    def test_control_dangling_link_is_io_error(self):
        p = os.path.join(self.t, "link")
        os.symlink(os.path.join(self.t, "nothere"), p)
        r = self.check(p)
        self.assertIoError(r, p)
        self.assertTrue(r.stdout.startswith(f"make_pdn: cannot read --out {p}: "), r.stdout + r.stderr)

    def test_control_write_mode_unchanged_on_regular_file(self):
        out = os.path.join(self.t, "pdn.tcl")
        r = gen("--out", out, timeout=self.BOUND)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(open(out).read(), open(OUT).read())


if __name__ == "__main__":
    unittest.main()
