"""Tests of the W7-C2 round-9 tightening of tools/coverage/closure_report.py (docs/plans/w7-c2/DISPATCH-7.md items 1-4;
rulings W7-247, W7-260; the third reader's docs/plans/w7-c2/review-r8.md F-2, F-3; role 丁's blind round 2,
docs/plans/w7-c2e/README.md section 7.5: R26, R28, R29, V02, V03, V06, V07, F08, F11, D07). Written 2026-12-15 by W7-C2
role 乙 (part 7) before the tool change. Each test except the controls is red on the round-8 tool (sha256
ca649ed7...): docs/plans/w7-c2/raw/local/r9-red-20261215.txt.
  - T130 (item 1): after the R6 RESULT line, a line that names R6 CHECK or R6 RESULT under any prefix or none; and a
    second R6 RESULT line anywhere, in any spelling.
  - T131 (item 2): a VIEW line of a planted view (`plant` in its text, any case, also as a word part).
  - T132 (item 3): failure words in the free text of VIEW lines and the detail label also when a hyphen or a bracket
    joins them to other text, `unproven` and the producer's non-PASS words among them; the PASS line's form in that
    text. The real producers' passing output stays valid (controls).
  - T133 (item 4): a PROPS-SHA256 line twice, or two for one props path.
Run:
  PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -I tools/coverage/tests/test_round9.py
"""
import os
import pathlib
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import r4forms as G  # noqa: E402
from test_closure_report import ROOT  # noqa: E402
from test_round4 import PIN034  # noqa: E402
from test_round8 import LONG008, R8Base  # noqa: E402
from test_tighten import R40  # noqa: E402

FORM_VIEW_WORDS = ("M1", "source", "view", "props", "S1", "S4", "start", "core-view", "binding:", "copy", "part",
                   "part_cut.vh", "F4PIN")  # README C.21 round 8 item 6
BLIND_DIRS = ("docs/plans/w4-n-bad/", "docs/plans/w6-e6/", "docs/plans/w7-c2e/", "docs/plans/w7-c2/")


_FREE = []


def passing_free_texts():
    """The VIEW lines and detail labels of every job that ended `expect=pass got=PASS OK` in the committed raws of the
    repository (the files git grep finds with `FJOB ` under docs/plans and test, the blind testers' synthetic bases left
    out), as the producers printed them (a part prefix `<word>| ` removed). Returns (VIEW lines, labels), each a sorted
    list of the distinct lines (computed once)."""
    if _FREE:
        return _FREE[0]
    p = subprocess.run(["git", "-C", str(ROOT), "grep", "-l", "-F", "FJOB ", "--", "docs/plans", "test"],
                       capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr
    views, labels = set(), set()
    import re
    lab = re.compile(r"     mode=\S+ engine=\S+ depth=\S+ init=\S+ \[([^]]*)\](?= opts=| max_step=)")
    for f in p.stdout.split():
        if f.startswith(BLIND_DIRS):
            continue
        state = False
        for x in (ROOT / f).read_bytes().decode("utf-8", "replace").split("\n"):
            x = re.sub(r"^[A-Za-z0-9_.-]+\| ", "", x)
            if x.startswith("FJOB "):
                state = x.split(" ", 2)[2:] == ["expect=pass got=PASS OK"]
            elif state and x.startswith("     VIEW "):
                views.add(x)
            elif state and x.startswith("     mode="):
                m = lab.match(x)
                if m:
                    labels.add(m.group(1))
            elif not x.startswith("     "):
                state = False
    _FREE.append((sorted(views), sorted(labels)))
    return _FREE[0]


def printable(s):
    return all(" " <= c <= "~" for c in s)


class R9Base(R8Base):
    def body(self, views=None, label=None, props=None):
        """The producer's lines of one passing prove job: FJOB, detail (with ` [label]`), VIEW lines, the PASS line,
        PROPS-SHA256 lines, the summary."""
        j, d, v = G.job_lines()
        if label is not None:
            d = d.replace(" max_step=", " [%s] max_step=" % label)
        hs = [G.props_line(*PIN034)] if props is None else list(props)
        return [j, d] + list([v] if views is None else views) + [G.passline(PIN034[0], PIN034[1], R40)] + hs + [
            G.SUMMARY_LINE]


# ------------------------------------------------------------------------------------------------ item 1
class T130AfterResultAnyPrefix(R9Base):
    """C.23 round 9 (review-r8 F-3; blind R26, R28, R29): after the RESULT line, a line that names R6 CHECK or R6 RESULT
    (R6, characters that are not letters or digits, the word; any case; anywhere in the line, under any prefix or
    none) is INVALID calibration; so is a second R6 RESULT line anywhere in the raw."""

    def test_check_lines_after_result(self):
        for line in ("R6|\tR6 CHECK b red=NOT-RED green=OK", "R6 | R6 CHECK b red=NOT-RED green=OK",
                     "R6|R6 CHECK b red=NOT-RED", "  R6| R6 CHECK b red=NOT-RED", "\tR6| R6 CHECK b red=NOT-RED",
                     "R6.b| R6 CHECK b red=NOT-RED", "R6| late R6 CHECK b red=NOT-RED", "R6 CHECK b red=NOT-RED green=OK",
                     "R6|R6|R6 CHECK e red=NOT-RED", "R6 | R6 | r6  check b red=NOT-RED", "R6|\tR6\tCHECK b red=OK"):
            self.calibrate(extra_after=(line,))
            self.assertInvalidAt(self.report(), "calibration", "name R6 CHECK or R6 RESULT")

    def test_result_lines_after_result(self):
        for line in ("R6|\tR6 RESULT FAIL", "R6 | R6 RESULT PASS", "# R6 RESULT FAIL", "R6|R6 result fail",
                     "  R6| R6 RESULT PASS"):
            self.calibrate(extra_after=(line,))
            self.assertInvalidAt(self.report(), "calibration", "name R6 CHECK or R6 RESULT")

    def test_second_result_before(self):
        """A second RESULT line between TOOL and RESULT, in a spelling the round-5 RESULT rule does not see."""
        for line in ("R6|\tR6 RESULT FAIL", "R6 | R6 RESULT FAIL", "note: R6 RESULT FAIL", "R6.b| R6 RESULT PASS"):
            self.calibrate(extra_r6=(line,))
            self.assertInvalidAt(self.report(), "calibration", "other than line")

    def test_unprefixed_raw(self):
        """An unprefixed raw (the K01 form): a later `x R6 CHECK` line after the RESULT line."""
        self.calibrate(prefix="", extra_after=("late: R6 CHECK b red=NOT-RED",))
        self.assertInvalidAt(self.report(), "calibration", "name R6 CHECK or R6 RESULT")

    def control(self, name):
        raw = (ROOT / "docs/plans/w6-c3/raw" / name).read_text().split("\n")
        n = raw.index("R6| R6 RESULT PASS")
        late = [x for x in raw[n + 1:] if x and not x.startswith(("bm-run:", "# "))]
        self.assertGreaterEqual(len(late), 13, late)
        self.calibrate(extra_after=tuple(late))
        out = self.report()
        self.assertValid(out)
        self.assertEqual(self.line(out, "CALIBRATION")[2], "match")

    def test_control_real_lines_after_result_r8r6(self):
        """The lines after RESULT of the calibration raw r8r6-20261215182406.txt (JOBC3 lines under the prefix,
        including `R6| JOBC3-STEP R6 OK R6 SUMMARY ...`, the JOBR2 lines, unprefixed `R6 TOOL bad-...` lines): valid."""
        self.control("r8r6-20261215182406.txt")

    def test_control_real_lines_after_result_r6r6(self):
        self.control("r6r6-20261215130941.txt")

    def test_control_other_words(self):
        """R6 followed by other words after RESULT: `R6| R6x note` (not the word R6), `JOBC3 OK R6`, `R6 TOOL bad-x`."""
        self.calibrate(extra_after=("R6| R6x note", "JOBC3 OK R6", "R6 TOOL bad-x 1 replacement(s) applied",
                                    "R6| JOBC3-STEP R6 OK R6 SUMMARY checks=7 red_ok=7"))
        out = self.report()
        self.assertValid(out)
        self.assertEqual(self.line(out, "CALIBRATION")[2], "match")


# ------------------------------------------------------------------------------------------------ item 2
class T131PlantedViews(R9Base):
    """C.21 round 9 (review-r8 F-2; README C.21 round 8 item 6 "a planted chip is not the RTL"): a VIEW line whose text
    holds `plant` (any case, also as a word part: planted, unplanted) is INVALID receipts."""

    def test_planted_views(self):
        h = "a" * 64
        for v in ("     VIEW copy a: protoemu_chip.v sha256=%s (source + plant p6_me2_drop_cfg_judge sha256=%s + cut 353 "
                  "registers); part_conn_a.vh sha256=%s" % (h, h, h),
                  "     VIEW core-view gen_core.exe view RUN:X: planted hw variant; core.v sha256=" + h,
                  "     VIEW source PLANT x", "     VIEW part top x; implanted register", "     VIEW props Planted.sv"):
            self.assertInvalidAt(self.wrapped(self.body(views=[G.VIEW_LINE, v])), "receipts", "planted view")

    def test_control_real_receipt(self):
        """The committed LONG-008 receipt (docs/plans/w7-rc/raw/l9off-20261215193120.txt, receipts.tsv), its producer
        lines under the wrapper lines: valid, LONG-008 CLOSED-FORMAL."""
        raw = (ROOT / "docs/plans/w7-rc/raw/l9off-20261215193120.txt").read_text().rstrip("\n").split("\n")
        self.assertTrue(raw[0].startswith("# staged commit ") and raw[1].startswith("bm-run: queue "), raw[:2])
        body = raw[2:-1]
        rtl = [x for x in body if x.startswith("PROOF\tPASS")][0].rsplit("=", 1)[1]
        r = self.wrapped(body, i=LONG008[0], prop=LONG008[1], method="abc pdr", rtl=rtl)
        self.assertValid(r)
        self.assertEqual(self.status(r, LONG008[0]), "CLOSED-FORMAL")


# ------------------------------------------------------------------------------------------------ item 3
class T132FreeText(R9Base):
    """C.21 round 9 (blind 7.5 V02, V03, V06, V07, F08, F11; review-r8 D2a-D2c): in the free text of a VIEW line and in
    the detail label, a failure word is refused also when a hyphen or a bracket joins it to other text, and the word
    list there adds `unproven`, `unproved` and the producer's non-PASS words (WRONG, NOSTATUS, PAIRING, UNDRIVEN,
    UNREACHED); text that holds the PASS line's form (PROOF, then PASS) is refused."""

    def test_view_words(self):
        for v in ("     VIEW props result unproven", "     VIEW start cex-found at step 12",
                  "     VIEW source engine_0 returned fail-unknown", "     VIEW start CEX-free at every depth",
                  "     VIEW start result got=NOSTATUS WRONG", "     VIEW source proof unproven, induction did not converge",
                  "     VIEW start x[timeout-3]", "     VIEW part undriven: u_x", "     VIEW source x-Unproved-y",
                  "     VIEW binding: pairing problem p8.svh:3", "     VIEW props cover unreached-2"):
            self.assertInvalidAt(self.wrapped(self.body(views=[G.VIEW_LINE, v])), "receipts", "free text")

    def test_label_words(self):
        for lab in ("fail-unknown", "ok | PAIRING: untagged assume p8.svh:3", "audit-cex", "x (timeout-path)",
                    "unproven"):
            self.assertInvalidAt(self.wrapped(self.body(label=lab)), "receipts", "free text")

    def test_pass_form(self):
        for v in ("     VIEW copy PROOF PASS RUN-036 halted-op-lemma unbounded", "     VIEW start proof: pass",
                  "     VIEW source Proof_PASS"):
            self.assertInvalidAt(self.wrapped(self.body(views=[G.VIEW_LINE, v])), "receipts", "PASS line's form")
        self.assertInvalidAt(self.wrapped(self.body(label="PROOF PASS")), "receipts", "PASS line's form")

    def test_control_passing_output(self):
        """Every distinct VIEW line of a passing job in the repository's committed raws that the round-8 form admits
        (printable ASCII, an admitted first word), less the planted ones (T131) and the f4_pin.py `sha256=UNKNOWN`
        line (review-r8 F-4, the producer fix of item 7): one receipt with all of them is valid."""
        views, _labels = passing_free_texts()
        ok = [v for v in views if printable(v) and v[10:].split(" ", 1)[0] in FORM_VIEW_WORDS and " " in v[10:]]
        keep = [v for v in ok if "plant" not in v.lower() and "sha256=UNKNOWN" not in v]
        self.assertGreaterEqual(len(keep), 250, (len(views), len(ok), len(keep)))
        r = self.wrapped(self.body(views=keep))
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")

    def test_control_passing_labels(self):
        """Every distinct label of a passing job (printable ASCII, no `]`), one receipt each in one receipt list:
        valid, PIN-034 CLOSED-FORMAL."""
        _views, labels = passing_free_texts()
        ok = [x for x in labels if printable(x) and "]" not in x and x]
        self.assertGreaterEqual(len(ok), 60, (len(labels), len(ok)))
        entries = []
        for n, lab in enumerate(ok):
            lines = ["# staged commit " + G.STAGED, G.QUEUE_LINE] + self.body(label=lab) + [
                G.bm_line(0, G.IMAGE, "w4runset-proof")]
            k = [m + 1 for m, x in enumerate(lines) if x.startswith("PROOF\tPASS\t")][0]
            entries.append({"i": PIN034[0], "prop": PIN034[1], "method": "k-induction", "bound": "unbounded",
                            "text": "\n".join(lines) + "\n", "k": k, "rtl": R40, "name": "proof-l%d.txt" % n})
        r = self.run_r(entries)
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")


# ------------------------------------------------------------------------------------------------ item 4
class T133PropsTwice(R9Base):
    """C.21 round 9 (blind D07): the producer prints one PROPS-SHA256 line per props file of the job, so an identical
    line twice, or two lines for one props path, is INVALID receipts."""

    def test_identical_twice(self):
        h = G.props_line(*PIN034)
        self.assertInvalidAt(self.wrapped(self.body(props=[h, h])), "receipts", "props path twice")

    def test_same_path_other_sha(self):
        h = G.props_line(*PIN034)
        self.assertInvalidAt(self.wrapped(self.body(props=[h, h.replace("d" * 64, "e" * 64)])), "receipts",
                             "props path twice")

    def test_control_two_paths(self):
        r = self.wrapped(self.body(props=[G.props_line(PIN034[0], PIN034[1], "props/p%d.svh" % n) for n in (1, 2)]))
        self.assertValid(r)
        self.assertEqual(self.status(r, PIN034[0]), "CLOSED-FORMAL")


if __name__ == "__main__":
    unittest.main()
