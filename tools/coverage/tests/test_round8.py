"""Tests of the W7-C2 round-8 tightening of tools/coverage/closure_report.py (docs/plans/w7-c2/DISPATCH-5.md items 2-4;
rulings W7-217, W7-238, W7-241; role 丁's blind round docs/plans/w7-c2e/README.md sections 4 and 5: G-P09, G-F08/F11,
G-R12, I07). Written 2026-12-15 by W7-C2 role 乙 (part 5) before the tool change. Each test except the controls is
red on the round-7 tool (sha256 eafe1292...): docs/plans/w7-c2/raw/local/r8-red-20261215.txt. The producer pin
(PROOF_PRODUCERS at the receipt's staged commit) is TCheckR8 in docs/plans/w6-c3/test_checktables.py.
  - T120 (item 2): every line of a format-2 receipt file is one of the forms the proof producers
    (test/formal/run_formal.py, test/formal/f4_pin.py) print in official mode, in their order; the blind cases P02, P09,
    F08, F11 and any other line are refused; the producers' real output stays valid.
  - T121 (item 3): after the R6 RESULT line, no R6 line under a part prefix.
  - T122 (item 4): env/versions.env holds no key twice.
Run:
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -I tools/coverage/tests/test_round8.py
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import r4forms as G  # noqa: E402
from test_closure_report import ROOT  # noqa: E402
from test_round4 import PIN034  # noqa: E402
from test_round5 import R5Base  # noqa: E402
from test_tighten import R40  # noqa: E402

LONG008 = ("LONG-008", "t4-lemma-l9")  # a FORMAL bin with one property (props.tsv)
OTHER_IMAGE = "sha256:" + "e" * 64
FAKE_SBY = """#!/bin/sh
# a stand-in for SBY (tools/coverage/tests/test_round8.py): writes the cell counts the .sby script asks for, reports PASS
grep -o 'tee -q -o [^ ]*' "$2" | while read -r _ _ _ p; do echo "1 objects" > "$p"; done
echo "SBY  0:00:00 [stand-in] DONE (PASS, rc=0)"
"""
F4_DRIVER = """import sys
sys.path.insert(0, sys.argv[1])
import f4_pin as F
F.key_problems = lambda j, sha: []  # the chip-key guard keys W7-F4 jobs only; the self-test job has no key
sys.exit(F.main(sys.argv[2:]))
"""


class R8Base(R5Base):
    def receipt(self, text, k, i=PIN034[0], prop=PIN034[1], method="k-induction", bound="unbounded", rtl=R40):
        return self.run_r([{"i": i, "prop": prop, "method": method, "bound": bound, "text": text, "k": k,
                            "rtl": rtl}])

    def after(self, *lines, **kw):
        text, k = G.proof_raw(PIN034[0], PIN034[1], R40, after=lines, **kw)
        return self.receipt(text, k)

    def wrapped(self, body, i=PIN034[0], prop=PIN034[1], **kw):
        """A receipt file: the staged-commit and queue lines, the producer's lines `body`, the container line."""
        lines = ["# staged commit " + G.STAGED, G.QUEUE_LINE] + list(body) + [G.bm_line(0, G.IMAGE, "w4runset-proof")]
        k = [n + 1 for n, x in enumerate(lines) if x.startswith("PROOF\tPASS\t")]
        self.assertEqual(len(k), 1, lines)
        return self.receipt("\n".join(lines) + "\n", k[0], i=i, prop=prop, **kw)

    def form_bad(self, r):
        self.assertInvalidAt(r, "receipts", "receipt form")


# ------------------------------------------------------------------------------------------------ item 2
class T120ReceiptForm(R8Base):
    """C.21 round 8: a format-2 receipt file holds only the lines of one official run of the producers."""

    def test_control(self):
        text, k = G.proof_raw(PIN034[0], PIN034[1], R40)
        r = self.receipt(text, k)
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")

    def test_blind_cases(self):
        """docs/plans/w7-c2e/c2ecases.py P02, P09, F08, F11 (inserted after the PASS line), and `cex-found`."""
        for line in ("PROOF-PROPS halted-op-lemma", "Proof: unproven", "engine_0 returned fail-unknown",
                     "CEX-free at every depth", "engine_0: cex-found at step 3"):
            self.form_bad(self.after(line))

    def test_other_lines(self):
        """Lines no producer prints in a pass receipt. Each is admitted by the round-7 rules (no PROOF line, no failure
        word) except item 8, `PROOF-PROPS<TAB>...`, which starts with PROOF and is refused there by the round-4 PROOF-line
        rule too; here it is refused by the form (the assertion names the form's reason).
        Docstring corrected 2026-12-15 (W7-C2 round 9, review-r8 F-5): it said every item is admitted by round 7."""
        for line in ("# note: proof run on bm1", "SBY engine abc pdr: proof run started", "",
                     "# docs/plans/proofpkg proof run w4runset-proof: PIN-034", "bm-run: removed /work/w4runset-proof",
                     "== end 22:13:16 SECONDS=2191 f4_pin rc=0", "bm2-run: mem_peak_mib=502",
                     "PROOF-PROPS\t%s\t%s\tprops/p8.svh\tsha256=%s" % (PIN034[0], PIN034[1], "d" * 64),
                     "FORMAL SUMMARY ok=1 wrong=1", "FORMAL SUMMARY ok=2 wrong=0", "     VIEW plant plants/x.json sha256=" +
                     "a" * 64, "     VIEW WITNESS @COVER-X: cover props/p8.svh:3 replaced", "     VIEW note proved",
                     "     VIEW props props/p8.svh\tsha256=" + "a" * 64, "FJOB pin034_prove expect=pass got=PASS OK",
                     "    VIEW source x sha256=1", "status: unproven", "props hash ok"):
            self.form_bad(self.after(line))

    def test_detail_line(self):
        """The detail line of a job that did not end OK, or with a failing step, is no line of the form."""
        d = G.job_lines()[1]
        for bad in (d + " | PAIRING: untagged assume p8.svh:3", d.replace("sim_assert_warnings=0",
                                                                         "sim_assert_warnings=2"),
                    d.replace(" wall_s=", " fail_step=7 wall_s="), d.replace("cells_assert=6", "cells_assert=None"),
                    d.replace("mode=prove", "mode=cover"), d.replace("     mode", "    mode")):
            body = [G.job_lines()[0], bad, G.VIEW_LINE, G.passline(PIN034[0], PIN034[1], R40), G.SUMMARY_LINE]
            self.form_bad(self.wrapped(body))

    def test_fjob_line(self):
        """An FJOB line other than `FJOB <job> expect=pass got=PASS OK` is no line of the form. Items 2 and 3 (FAIL,
        TIMEOUT) are refused on round 7 already by the failure words; the assertion names the form's reason, so they
        show the form at work. Strengthened 2026-12-15 (W7-C2 round 9, review-r8 F-5): it asserted only `receipts`."""
        for bad in ("FJOB pin034_prove expect=pass got=PASS WRONG", "FJOB pin034_prove expect=fail got=FAIL OK",
                    "FJOB pin034_prove expect=pass got=TIMEOUT WRONG", "FJOB pin034_prove expect=cover got=PASS OK"):
            body = [bad] + G.job_lines()[1:] + [G.passline(PIN034[0], PIN034[1], R40), G.SUMMARY_LINE]
            self.assertInvalid(self.wrapped(body), "receipts")
            self.form_bad(self.wrapped(body))

    def test_order(self):
        j, d, v = G.job_lines()
        p, h, e = G.passline(PIN034[0], PIN034[1], R40), G.props_line(*PIN034), G.SUMMARY_LINE
        f4 = ["F4PIN job=pin034_prove freeze ok (1 props file(s) as in props/MANIFEST.sha256)",
              "F4PIN job=pin034_prove nets=- ok", "F4PIN job=pin034_prove keys ok"]
        for body in ([j, d, v, p, e, h], [j, d, v, h, p, e], [j, d, v, p, h], [d, v, p, h, e], [j, v, p, h, e],
                     [j, d, p, h, e], [j, d, v, j, d, v, p, h, e], [j, d, v, p, h, e, e], [v, j, d, p, h, e],
                     [j, d, v, f4[0], f4[1], f4[2], p, h, e], [f4[1], f4[0], f4[2], j, d, v, p, h, e],
                     [f4[0], f4[1], j, d, v, p, h, e], [p, j, d, v, h, e], [j, d, v, p, G.QUEUE_LINE, h, e]):
            self.form_bad(self.wrapped(body))
        text = "\n".join([G.QUEUE_LINE, "# staged commit " + G.STAGED, j, d, v, p, h, e,
                          G.bm_line(0, G.IMAGE, "w4runset-proof")]) + "\n"
        self.form_bad(self.receipt(text, 6))

    def test_names(self):
        """The F4PIN lines name the FJOB line's job; the PROPS-SHA256 lines the receipt's id and property."""
        j, d, v = G.job_lines()
        p, e = G.passline(PIN034[0], PIN034[1], R40), G.SUMMARY_LINE
        f4 = ["F4PIN job=other_job freeze ok (1 props file(s) as in props/MANIFEST.sha256)",
              "F4PIN job=pin034_prove nets=- ok", "F4PIN job=pin034_prove keys ok"]
        self.assertInvalidAt(self.wrapped(f4 + [j, d, v, p, G.props_line(*PIN034), e]), "receipts", "F4PIN")
        for h in (G.props_line(PIN034[0], "other-prop"), G.props_line("RUN-036", PIN034[1])):
            self.assertInvalidAt(self.wrapped([j, d, v, p, h, e]), "receipts", "PROPS-SHA256")

    def test_mode_and_bound(self):
        """bound unbounded needs mode=prove; bound depth=N needs mode=bmc and depth=N."""
        j, d, v = G.job_lines()
        p, e = G.passline(PIN034[0], PIN034[1], R40), G.SUMMARY_LINE
        self.assertInvalidAt(self.wrapped([j, d.replace("mode=prove", "mode=bmc"), v, p, e]), "receipts", "mode=")
        jb, db, vb = G.job_lines("depth=20")
        pb = G.passline(PIN034[0], PIN034[1], R40, "depth=20")
        for dd in (db.replace("depth=20", "depth=30"), db.replace("mode=bmc", "mode=prove")):
            self.assertInvalidAt(self.wrapped([jb, dd, vb, pb, e], bound="depth=20"), "receipts", "mode=")

    def test_control_bounded(self):
        jb, db, vb = G.job_lines("depth=20")
        r = self.wrapped([jb, db, vb, G.passline(PIN034[0], PIN034[1], R40, "depth=20"), G.SUMMARY_LINE],
                         bound="depth=20")
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "FORMAL-OPEN")

    def test_control_forms(self):
        """Every optional part of the form: the F4PIN guard lines, a label and opts in the detail line, several VIEW
        and PROPS-SHA256 lines, no queue line."""
        f4 = ["F4PIN job=pin034_prove freeze ok (2 props file(s) as in props/MANIFEST.sha256)",
              "F4PIN job=pin034_prove nets=_1427,_7720 ok", "F4PIN job=pin034_prove keys ok"]
        j, d, v = G.job_lines()
        d2 = d.replace(" max_step=", " [2 h (W7-131); audit: E6 dropped] opts=cover_assert_on,vcd_off max_step=")
        d2 = d2.replace(" cells_assert=", " start_sim_write_warnings=3 cells_assert=")
        views = ["     VIEW part top w7f4_t4_top; copies a; cut 353 u_boundary$ registers to free values (per copy)",
                 "     VIEW binding: the view's registers equal the pin's (39 names, widths) in every copy",
                 "     VIEW props props/w7f4_bun.sv sha256=" + "a" * 64, "     VIEW part_cut.vh sha256=" + "b" * 64,
                 "     VIEW M1 caveat: the SRAM macros are replaced by the M1 stand-in",
                 "     VIEW F4PIN extensions (f4_pin.py, README 14.5): share -; xcut (shared) -; cutw (per copy) -",
                 "     VIEW start FREE: no reset assume; every register and memory word starts arbitrary"]
        p = G.passline(PIN034[0], PIN034[1], R40)
        hs = [G.props_line(PIN034[0], PIN034[1], "props/p%d.svh" % n) for n in range(3)]
        lines = ["# staged commit " + G.STAGED] + f4 + [j, d2] + views + [p] + hs + [
            G.SUMMARY_LINE, G.bm_line(0, G.IMAGE, "w4runset-proof")]
        r = self.receipt("\n".join(lines) + "\n", lines.index(p) + 1)
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")

    def test_control_real_official_run(self):
        """The producer lines of the official run w7zr-off (docs/plans/w7-zrerun/raw/w7zr-off.txt, f4_pin.py
        --official LONG-008:t4-lemma-l9), its props line renamed as the producers print it since W7-217, under the
        first build machine's wrapper lines: valid, LONG-008 CLOSED-FORMAL."""
        raw = (ROOT / "docs/plans/w7-zrerun/raw/w7zr-off.txt").read_text().split("\n")
        body = [x.replace("PROOF-PROPS\t", "PROPS-SHA256\t") for x in raw
                if x.startswith(("F4PIN ", "FJOB ", "     ", "PROOF", "FORMAL SUMMARY"))]
        self.assertEqual(len(body), 12, body)
        rtl = [x for x in body if x.startswith("PROOF\tPASS")][0].rsplit("=", 1)[1]
        r = self.wrapped(body, i=LONG008[0], prop=LONG008[1], method="abc pdr", rtl=rtl)
        self.assertValid(r)
        self.assertEqual(self.status(r, LONG008[0]), "CLOSED-FORMAL")

    def test_real_official_raw_as_kept(self):
        """The same raw as its bm2 wrapper kept it: wrapper comment lines, round3.sh's `==` lines, PROOF-PROPS lines,
        a bm2 container line: no receipt. INVALID on the round-7 tool too (PROOF-PROPS, ` host=bm2`), so this test is
        red there only for the reason it names (the receipt form)."""
        raw = (ROOT / "docs/plans/w7-zrerun/raw/w7zr-off.txt").read_text()
        k = [n + 1 for n, x in enumerate(raw.split("\n")) if x.startswith("PROOF\tPASS")][0]
        rtl = raw.split("\n")[k - 1].rsplit("=", 1)[1]
        r = self.receipt(raw.replace("0533a5d94fddd07abd1307218a786090d5999859", G.STAGED, 1), k, i=LONG008[0],
                         prop=LONG008[1], method="abc pdr", rtl=rtl)
        self.form_bad(r)

    def producer_run(self, f4=False):
        """Runs test/formal/run_formal.py (f4: test/formal/f4_pin.py with its chip-key guard replaced) in official
        mode on the self-test job st_ok_pdr_pass (prove, abc pdr) with a stand-in SBY on PATH; returns its stdout."""
        with tempfile.TemporaryDirectory() as td:
            bindir = pathlib.Path(td) / "bin"
            bindir.mkdir()
            (bindir / "sby").write_text(FAKE_SBY)
            (bindir / "sby").chmod(0o755)
            formal = ROOT / "test/formal"
            args = ["--root", str(ROOT), "--out", str(pathlib.Path(td) / "out"), "--official",
                    "%s:%s" % PIN034, "--rtl", R40, "st_ok_pdr_pass"]
            if f4:
                drv = pathlib.Path(td) / "drv.py"
                drv.write_text(F4_DRIVER)
                cmd = [sys.executable, "-I", str(drv), str(formal)] + args
            else:
                cmd = [sys.executable, "-I", str(formal / "run_formal.py")] + args
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=300, cwd=td,
                               env={**os.environ, "PATH": str(bindir) + os.pathsep + os.environ.get("PATH", ""),
                                    "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout.rstrip("\n").split("\n")

    def test_control_producer_run_formal(self):
        """Real output of the producer, run here (no SBY: a stand-in reports PASS), under the wrapper lines: valid."""
        body = self.producer_run()
        self.assertTrue(body[0].startswith("FJOB st_ok_pdr_pass expect=pass got=PASS OK"), body)
        r = self.wrapped(body, method="abc pdr")
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")

    def test_control_producer_f4_pin(self):
        body = self.producer_run(f4=True)
        self.assertTrue(body[0].startswith("F4PIN job=st_ok_pdr_pass freeze ok"), body)
        r = self.wrapped(body, method="abc pdr")
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")


# ------------------------------------------------------------------------------------------------ item 3
class T121AfterResult(R8Base):
    """C.23 round 8 (G-R12): after the R6 RESULT line, no line with a part prefix whose text starts with the word R6."""

    def test_r6_lines_after_result(self):
        for line in ("R6| R6 CHECK b red=NOT-RED green=OK", "R6|   r6 summary checks=7 red_ok=6 green_ok=7",
                     "R6| R6 INFO late note", "R6| # R6 CHECK e red=NOT-RED", "X| R6 CHECK b red=NOT-RED"):
            self.calibrate(extra_after=(line,))
            self.assertInvalidAt(self.report(), "calibration", "after the R6 RESULT line")

    def test_unprefixed_result(self):
        """Without a part prefix on the RESULT line, any later line starting with the word R6."""
        self.calibrate(prefix="", extra_after=("R6 CHECK b red=NOT-RED green=OK",))
        self.assertInvalidAt(self.report(), "calibration", "after the R6 RESULT line")

    def test_control_real_lines_after_result(self):
        """The lines after RESULT of the calibration raw r6r6-20261215130941.txt (job-c3.sh's JOBC3 lines under the
        prefix, the JOBR2 lines and unprefixed R6 TOOL bad-... lines): valid, CALIBRATION match."""
        raw = (ROOT / "docs/plans/w6-c3/raw/r6r6-20261215130941.txt").read_text().split("\n")
        n = raw.index("R6| R6 RESULT PASS")
        late = [x for x in raw[n + 1:] if x and not x.startswith(("bm-run:", "# "))]
        self.assertEqual(len(late), 13, late)
        self.calibrate(extra_after=tuple(late))
        out = self.report()
        self.assertValid(out)
        self.assertEqual(self.line(out, "CALIBRATION")[2], "match")


# ------------------------------------------------------------------------------------------------ item 4
class T122EnvKeys(R8Base):
    """C.21 and C.23 round 8 (I07): env/versions.env under --root holds no key twice."""

    def test_receipt_second_image_line(self):
        self.w("env/versions.env", G.VERSIONS_ENV + "PROTOEMU_HDL_IMAGE_ID=%s\n" % OTHER_IMAGE)
        self.assertInvalidAt(self.after(), "receipts", "twice")

    def test_receipt_other_key_twice(self):
        for extra in ("PYTHON_VERSION=3.11\nPYTHON_VERSION=3.12\n", "export PROTOEMU_HDL_IMAGE_ID=%s\n" % OTHER_IMAGE,
                      "  PROTOEMU_HDL_IMAGE_ID=%s\n" % G.IMAGE):
            self.w("env/versions.env", G.VERSIONS_ENV + extra)
            self.assertInvalidAt(self.after(), "receipts", "twice")

    def test_calibration_second_image_line(self):
        self.calibrate()
        self.w("env/versions.env", G.VERSIONS_ENV + "PROTOEMU_HDL_IMAGE_ID=%s\n" % OTHER_IMAGE)
        self.assertInvalidAt(self.report(), "calibration", "twice")

    def test_control(self):
        self.w("env/versions.env", G.VERSIONS_ENV + "PYTHON_VERSION=3.11\n# PROTOEMU_HDL_IMAGE_ID=%s\n" % OTHER_IMAGE)
        self.calibrate()
        r = self.after()
        self.assertValid(r)
        self.assertEqual(self.line(r, "CALIBRATION")[2], "match")
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")

    def test_control_real_env(self):
        """The repository's env/versions.env has no key twice."""
        self.w("env/versions.env", (ROOT / "env/versions.env").read_text())
        self.calibrate()
        r = self.after()
        self.assertValid(r)
        self.assertEqual(self.line(r, "CALIBRATION")[2], "match")


if __name__ == "__main__":
    unittest.main()
