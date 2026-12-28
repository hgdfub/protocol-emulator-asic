# SPDX-License-Identifier: Apache-2.0
"""Tests for the expected design ID of test/tt/gl/test_protoemu_gl.py (W7-S15B item 1, 2026-12-15, W6-104 (2);
written before the change they test).

The official Tiny Tapeout gl_test job runs `make GATES=yes` in test/ with no way to pass EXPECT_DESIGN_ID, so the
gate-level test must take the expected design ID from the design itself: the READ copy of the ID in the RTL view
../src/protoemu_chip.v (isa:10685-10686 READ 0x38 ID_H = ID[31:16], 0x39 ID_L = ID[15:0]; the same rule as
env/harden/design-id.sh part (2): u_host_if$hif_rword worked out from the view's assigns with u_host_if$hif_addr =
0x0038 / 0x0039 and every other register, input and instance output unknown).
Contract tested here:
  - EXPECT_DESIGN_ID unset: the identity walk must equal the view's ID (pass), else
    `identity walk read 0x..., expected design ID 0x...` naming the view's ID.
  - EXPECT_DESIGN_ID set (the harden job always sets it to the staged DESIGN_ID): the walk must equal it AND the view's
    ID; a wrong value is red with `identity walk read 0x<walk>, expected design ID 0x<wrong>` (env/harden/harden-job.sh
    glself greps 'identity walk read'; blind case W6-E-F1 G02).
  - the view missing, or READ 0x38 / 0x39 not worked out to 16 known bits: red before any walk (fail-closed).
The test module is loaded with stub cocotb modules and run against a fake DUT that models only the pins the test uses
(the O7 walk of isa §9.14 (C) and MISO 0 outside it); every wait is a no-op.
usage: tools/hostguard/hostguard.sh python3 -I test/tt/test_gl_design_id.py
       GLTEST_UNDER_TEST=<path> runs the cases against another copy of test_protoemu_gl.py."""
import asyncio
import importlib.util
import os
import shutil
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SUT = os.environ.get("GLTEST_UNDER_TEST", os.path.join(HERE, "gl", "test_protoemu_gl.py"))
P_VIEW = os.path.join(REPO, "docs/plans/w6-f2/r0-input/P/protoemu_chip.v")   # staged ID 0x3170A23F (design-id.sh OK)
REPO_VIEW = os.path.join(REPO, "tt/src/protoemu_chip.v")                       # placeholder ID 0x00000000
P_ID = 0x3170A23F


def install_stubs():
    class _Wait:
        def __init__(self, *a, **k):
            pass

        def __await__(self):
            if False:
                yield
            return None

    class Clock:
        def __init__(self, *a, **k):
            pass

        async def start(self):
            return None

    t = [0]

    def get_sim_time(unit="ns"):
        t[0] += 20
        return t[0]

    def start_soon(coro):
        coro.close()

    def test(*a, **k):
        return lambda f: f

    cocotb = types.ModuleType("cocotb")
    cocotb.test = test
    cocotb.start_soon = start_soon
    clock = types.ModuleType("cocotb.clock")
    clock.Clock = Clock
    triggers = types.ModuleType("cocotb.triggers")
    triggers.ClockCycles = _Wait
    triggers.FallingEdge = _Wait
    utils = types.ModuleType("cocotb.utils")
    utils.get_sim_time = get_sim_time
    sys.modules.update({"cocotb": cocotb, "cocotb.clock": clock, "cocotb.triggers": triggers, "cocotb.utils": utils})


class _Sig:
    def __init__(self, v=0):
        self.value = v


class _Out:
    def __init__(self, dut):
        self.dut = dut

    @property
    def value(self):
        return f"{self.dut.miso_bit()}0000000"


class _In:
    def __init__(self, dut):
        self.dut = dut

    @property
    def value(self):
        return self.dut._ui

    @value.setter
    def value(self, v):
        self.dut.set_ui(v)


class _Log:
    def __init__(self):
        self.lines = []

    def info(self, s):
        self.lines.append(s)


class FakeDut:
    """The pins of tb.v the test drives; O7 per isa §9.14 (C): self-test state ST = CS_n high and SCK high, entering ST
    sets IDX = 0, each MOSI rise in ST increments IDX mod 32, MISO = ID[31 - IDX] in ST, else 0."""
    SCK, CS_N, MOSI = 0x80, 0x40, 0x20

    def __init__(self, walk_id):
        self.walk_id = walk_id
        self.clk, self.ena, self.uio_in, self.rst_n = _Sig(), _Sig(), _Sig(), _Sig()
        self._ui = 0
        self.idx = 0
        self.ui_in = _In(self)
        self.uo_out = _Out(self)
        self._log = _Log()

    def st(self, ui):
        return (ui & self.CS_N) and (ui & self.SCK)

    def set_ui(self, v):
        if self.st(v) and not self.st(self._ui):
            self.idx = 0
        elif self.st(v) and (v & self.MOSI) and not (self._ui & self.MOSI):
            self.idx = (self.idx + 1) % 32
        self._ui = v

    def miso_bit(self):
        return (self.walk_id >> (31 - self.idx)) & 1 if self.st(self._ui) else 0


class GlDesignId(unittest.TestCase):
    def setUp(self):
        install_stubs()
        self.t = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.t, "test"))
        os.makedirs(os.path.join(self.t, "src"))
        shutil.copy(SUT, os.path.join(self.t, "test", "test_protoemu_gl.py"))
        self.cwd = os.getcwd()
        os.chdir(os.path.join(self.t, "test"))
        self.saved = os.environ.get("EXPECT_DESIGN_ID")
        os.environ.pop("EXPECT_DESIGN_ID", None)

    def tearDown(self):
        os.chdir(self.cwd)
        shutil.rmtree(self.t)
        os.environ.pop("EXPECT_DESIGN_ID", None)
        if self.saved is not None:
            os.environ["EXPECT_DESIGN_ID"] = self.saved

    def view(self, src, edit=None):
        with open(src) as f:
            text = f.read()
        if edit:
            old, new = edit
            self.assertEqual(text.count(old), 1, f"edit anchor {old!r}")
            text = text.replace(old, new)
        with open(os.path.join(self.t, "src", "protoemu_chip.v"), "w") as f:
            f.write(text)

    def run_test(self, walk_id, env=None):
        if env is not None:
            os.environ["EXPECT_DESIGN_ID"] = env
        spec = importlib.util.spec_from_file_location("gl_under_test", os.path.join(self.t, "test", "test_protoemu_gl.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        dut = FakeDut(walk_id)
        try:
            asyncio.run(mod.test_identity_walk(dut))
        except Exception as e:   # cocotb fails a test on any exception
            return "RED", f"{type(e).__name__}: {e}", dut._log.lines
        return "GREEN", "", dut._log.lines

    # --- the change: no EXPECT_DESIGN_ID needed
    def test_unset_right_walk_green(self):
        self.view(P_VIEW)
        r, msg, log = self.run_test(P_ID)
        self.assertEqual(r, "GREEN", msg)
        self.assertTrue(any("IDWALK got 0x3170A23F want 0x3170A23F" in s for s in log), log)

    def test_unset_wrong_walk_red_names_view_id(self):
        self.view(P_VIEW)
        r, msg, _ = self.run_test(P_ID ^ 1)
        self.assertEqual(r, "RED")
        self.assertIn("identity walk read 0x3170A23E, expected design ID 0x3170A23F", msg)

    def test_unset_placeholder_view(self):
        self.view(REPO_VIEW)
        r, msg, _ = self.run_test(0x00000000)
        self.assertEqual(r, "GREEN", msg)
        r, msg, _ = self.run_test(0x00000001)
        self.assertEqual(r, "RED")
        self.assertIn("identity walk read 0x00000001, expected design ID 0x00000000", msg)

    def test_empty_env_is_unset(self):
        self.view(P_VIEW)
        r, msg, _ = self.run_test(P_ID, env="")
        self.assertEqual(r, "GREEN", msg)

    # --- the harden job's use stays as it was
    def test_env_right_green(self):
        self.view(P_VIEW)
        r, msg, _ = self.run_test(P_ID, env="0x3170A23F")
        self.assertEqual(r, "GREEN", msg)

    def test_env_wrong_red_on_walk(self):
        self.view(P_VIEW)
        r, msg, _ = self.run_test(P_ID, env="0x3170A23E")
        self.assertEqual(r, "RED")
        self.assertIn("identity walk read 0x3170A23F, expected design ID 0x3170A23E", msg)

    def test_env_and_walk_agree_but_view_differs_red(self):
        self.view(P_VIEW)
        r, msg, _ = self.run_test(P_ID ^ 1, env="0x3170A23E")
        self.assertEqual(r, "RED")
        self.assertIn("identity walk read 0x3170A23E, expected design ID 0x3170A23F", msg)

    def test_env_not_hex_red(self):
        self.view(P_VIEW)
        r, msg, _ = self.run_test(P_ID, env="zz")
        self.assertEqual(r, "RED")
        self.assertIn("EXPECT_DESIGN_ID", msg)

    # --- fail-closed derivation
    def test_no_view_red(self):
        r, msg, _ = self.run_test(P_ID, env="0x3170A23F")
        self.assertEqual(r, "RED")
        self.assertIn("protoemu_chip.v", msg)

    def test_select_from_other_bit_red(self):
        # P view lines 27666-27669: _13289 = _4858[0:0] selects the half; bit 1 makes READ 0x38 and 0x39 both ID_L
        self.view(P_VIEW, ("assign _13289 = _4858[0:0];", "assign _13289 = _4858[1:1];"))
        r, msg, _ = self.run_test(0x3170A23F)
        self.assertEqual(r, "RED")

    def test_select_unknown_red(self):
        # the select taken from an unknown register bit: READ 0x38 is x, nothing to compare with
        self.view(P_VIEW, ("assign _13289 = _4858[0:0];", "assign _13289 = u_host_if$hif_o7_idx[0:0];"))
        r, msg, _ = self.run_test(P_ID)
        self.assertEqual(r, "RED")
        self.assertIn("READ 0x38", msg)

    def test_halves_swapped_view(self):
        # a view whose READ gives ID_L at 0x38: the view's ID is the swapped value, so the walk of P_ID is red
        self.view(P_VIEW, ("assign _13292 = _13289 ? _13291 : _13290;", "assign _13292 = _13289 ? _13290 : _13291;"))
        r, msg, _ = self.run_test(P_ID)
        self.assertEqual(r, "RED")
        self.assertIn("expected design ID 0xA23F3170", msg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
