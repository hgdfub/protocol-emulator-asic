# SPDX-License-Identifier: Apache-2.0
"""Behavioural tests of src/protoemu_sram_pdn.tcl in a real Tcl 8.6 interpreter (tkinter),
with OpenROAD/LibreLane commands replaced by recording stubs. Covers what can be tested
without OpenDB: the file sources cleanly, the default macro grid is gone, the exact-count
check (pp_sram_check_expected) and the pdngen wrapper's control flow. The OpenDB-dependent
parts of the TeslaCoilerOW checks are exercised only by the real flow (run-probe.sh pdnneg).

Needs tkinter (the protoemu-tt-driver:p0 image has Tcl 8.6.14); skipped where it is missing.
PDN_TCL=<path> tests another file (used for the TDD red run)."""
import os
import tempfile
import unittest

try:
    import tkinter
except ImportError:  # pragma: no cover - local host without tkinter
    tkinter = None

HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.dirname(os.path.dirname(HERE))
PDN = os.environ.get("PDN_TCL", os.path.join(PROBE, "src", "protoemu_sram_pdn.tcl"))

STUBS = r"""
rename ::puts ::pp_test_orig_puts
proc ::puts {args} { lappend ::out [lindex $args end] }
set ::out {}
set ::calls {}
proc set_global_connections {} {}
proc append_if_equals {args} {}
proc append_if_flag {args} {}
proc append_if_exists_argument {args} {}
proc set_voltage_domain {args} { lappend ::calls [concat set_voltage_domain $args] }
proc define_pdn_grid {args} { lappend ::calls [concat define_pdn_grid $args] }
proc add_pdn_stripe {args} { lappend ::calls [concat add_pdn_stripe $args] }
proc add_pdn_connect {args} { lappend ::calls [concat add_pdn_connect $args] }
proc add_pdn_ring {args} { lappend ::calls [concat add_pdn_ring $args] }
proc pdngen {args} { lappend ::calls [concat original_pdngen $args]; return orig }
namespace eval ::ord {}
proc ::ord::get_db_block {} { return pp_test_block }
proc pp_test_block {cmd args} {
    switch -- $cmd { getInsts { return {} } default { error "pp_test_block $cmd not stubbed" } }
}
namespace eval ::pdn {}
proc ::pdn::check_setup {} { lappend ::calls check_setup }
proc ::pdn::build_grids {trim} { lappend ::calls [list build_grids $trim] }
proc ::pdn::write_to_db {a b} { lappend ::calls [list write_to_db $a] }
proc ::pdn::reset_shapes {} { lappend ::calls reset_shapes }
proc check_power_grid {args} { lappend ::calls [concat check_power_grid $args] }
"""

ENV = {
    "VDD_NETS": "VPWR", "GND_NETS": "VGND", "VDD_NET": "VPWR", "GND_NET": "VGND",
    "PDN_MULTILAYER": "0", "PDN_ENABLE_PINS": "1", "PDN_VERTICAL_LAYER": "Metal4",
    "PDN_HORIZONTAL_LAYER": "TopMetal1", "PDN_VWIDTH": "2.1", "PDN_VPITCH": "67.44",
    "PDN_VOFFSET": "25.40", "PDN_VSPACING": "3.52", "PDN_ENABLE_RAILS": "1",
    "PDN_RAIL_LAYER": "Metal1", "PDN_RAIL_WIDTH": "0.44", "PDN_CORE_RING": "0",
}

PINS = [f"core.{m}/{p}" for m in ("prog_sram_0", "prog_sram_1", "prog_sram_2", "rec_sram")
        for p in ("VDD!", "VDDARRAY!", "VSS!")]


def counts_dict(values):
    return " ".join(f"{{{k}}} {v}" for k, v in values.items())


@unittest.skipIf(tkinter is None, "tkinter (Tcl) not available on this host")
class PdnTcl(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        common = os.path.join(self.tmp.name, "openroad", "common")
        os.makedirs(common)
        for f in ("io.tcl", "set_global_connections.tcl"):
            open(os.path.join(common, f), "w").close()
        self.tcl = tkinter.Tcl()
        self.tcl.eval(STUBS)
        for k, v in ENV.items():
            self.tcl.eval(f"set ::env({k}) {{{v}}}")
        self.tcl.eval(f"set ::env(SCRIPTS_DIR) {{{self.tmp.name}}}")
        self.tcl.eval(f"source {{{PDN}}}")
        self.good = {k: 4 for k in PINS}

    def tearDown(self):
        self.tmp.cleanup()

    def out(self):
        return self.tcl.eval("join $::out \\n")

    def procs(self):
        return self.tcl.eval("info procs").split()

    def require_expected_proc(self):
        self.assertIn("pp_sram_check_expected", self.procs(), "pp_sram_check_expected not defined")

    def expected(self, nmacros=4, ncross=32, counts=None, vpwr=19, vgnd=19):
        c = counts_dict(counts if counts is not None else self.good)
        return self.tcl.eval(f"pp_sram_check_expected {nmacros} {ncross} {{{c}}} {vpwr} {vgnd}")

    # --- structure ---------------------------------------------------------
    def test_sources_and_defines_the_checks(self):
        for p in ("pp_sram_check_macro_stripes", "pp_sram_check_power_ports", "pp_sram_check_expected"):
            self.assertIn(p, self.procs())
        self.assertNotEqual(self.tcl.eval("info commands ::pp_sram_pdngen_unwrapped"), "")
        self.assertEqual(self.tcl.eval("set ::pp_expect_crossings"), "32")

    def test_default_macro_grid_is_not_defined(self):
        calls = self.tcl.eval("join $::calls \\n")
        self.assertIn("define_pdn_grid -name stdcell_grid", calls)
        self.assertNotIn("-macro", calls)

    # --- pp_sram_check_expected --------------------------------------------
    def test_expected_accepts_the_probe_counts(self):
        self.require_expected_proc()
        self.expected()
        self.assertIn("PPSRAM EXPECTED OK macros 4 crossings 32 pins 12 tall VPWR 19 VGND 19", self.out())
        self.assertNotIn("PPSRAM BAD", self.out())

    def _bad(self, needle, **kw):
        self.require_expected_proc()
        with self.assertRaises(tkinter.TclError):
            self.expected(**kw)
        self.assertIn("PPSRAM BAD", self.out())
        self.assertIn(needle, self.out())

    def test_expected_rejects_wrong_macro_count(self):
        self._bad("macros 3 != 4", nmacros=3)

    def test_expected_rejects_wrong_crossing_count(self):
        self._bad("crossings 31 != 32", ncross=31)

    def test_expected_rejects_a_pin_with_three_stripes(self):
        c = dict(self.good)
        c["core.rec_sram/VDDARRAY!"] = 3
        self._bad("core.rec_sram/VDDARRAY! carries 3 stripes", counts=c)

    def test_expected_rejects_missing_pin(self):
        c = dict(self.good)
        del c["core.prog_sram_1/VSS!"]
        self._bad("11 supply pins, expected 12", counts=c)

    def test_expected_rejects_tall_stripe_count(self):
        self._bad("tall stripes VPWR 18 VGND 19", vpwr=18)

    # --- pdngen wrapper ------------------------------------------------------
    def _wrap(self, crossings=32, vpwr=19):
        c = counts_dict(self.good)
        self.tcl.eval("proc pp_sram_check_macro_stripes {} { return [list 4 %d {%s}] }" % (crossings, c))
        self.tcl.eval("proc pp_sram_check_power_ports {} { return [dict create VPWR %d VGND 19] }" % vpwr)

    def test_wrapper_runs_pdngen_steps_and_checks(self):
        self._wrap()
        self.tcl.eval("pdngen")
        calls = self.tcl.eval("join $::calls \\n")
        for step in ("check_setup", "build_grids 1", "write_to_db 1", "reset_shapes",
                     "check_power_grid -net VPWR", "check_power_grid -net VGND"):
            self.assertIn(step, calls)
        self.assertIn("PPSRAM EXPECTED OK", self.out())

    def test_wrapper_fails_on_wrong_counts(self):
        self._wrap(vpwr=18)
        with self.assertRaises(tkinter.TclError):
            self.tcl.eval("pdngen")
        self.assertIn("PPSRAM BAD tall stripes VPWR 18", self.out())
        self.assertNotIn("check_power_grid", self.tcl.eval("join $::calls \\n"))

    def test_wrapper_skip_trim_and_passthrough(self):
        self._wrap()
        self.tcl.eval("pdngen -skip_trim")
        self.assertIn("build_grids 0", self.tcl.eval("join $::calls \\n"))
        self.assertEqual(self.tcl.eval("pdngen -report_only"), "orig")


if __name__ == "__main__":
    unittest.main()
