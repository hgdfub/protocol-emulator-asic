#!/usr/bin/env python3
"""protoemu V2 coverage closure report (W4-N, role 乙).

Contract: tools/coverage/README.md (C.1-C.27; tightened by W6-C3 rounds 1-4 and W7-C2 rounds 5-8, 2026-12-15). Method: model/bins.txt section 6 (R1-R7) with section 1 (case rule,
bin kinds, host-error runs). Python 3.11 standard library only; run it through tools/hostguard/hostguard.sh:

  tools/hostguard/hostguard.sh python3 tools/coverage/closure_report.py \
      [--root DIR] [--bins PATH] [--receipts PATH] [--candidates] [--manifest PATH] [--hifdiff PATH] RUN [RUN ...]
  tools/hostguard/hostguard.sh python3 tools/coverage/closure_report.py [--root DIR] [--bins PATH] --list-refs

The verdict is the one stdout line that starts with CLOSURE; the exit status repeats it (0 COMPLETE, 1 INCOMPLETE,
2 usage error, 3 INVALID, 4 ERROR); COMPLETE needs OFFICIAL yes (--manifest and a calibration row, C.16, C.23).
The tool evaluates no predicate, applies no waiver and no conditional ruling,
and has no option that changes the frozen hash.
"""
import argparse
import datetime
import hashlib
import os
import re
import sys
import traceback

FROZEN_BINS_SHA256 = "411378eca242e9710d2653915e9cd827894824b84396c9af75bc57038a852eef"  # README C.2 (S83, owner ruling 2026-12-11)

REPORT_MAGIC = "protoemu-coverage-report 1"
COV_MAGIC = "protoemu-coverage 1"
BINS_HEADER = "id\tarea\tdescription\thow reached\tkind"
RECEIPTS_HEADER = "id\tproperty\tmethod\tbound\tcommit\tdate\treceipt"
KINDS = ("SIM", "SIM-OUT", "VARIANT", "DIAG", "FORMAL", "EXCL", "UNREACH")
CLOSABLE = ("SIM", "SIM-OUT", "VARIANT", "DIAG")
META = "META-001"
# bins.txt section 1 (host-error runs) and README C.5
ERROR_DIAG = frozenset(("BEG-062", "BEG-063", "BEG-081", "BEG-082", "PKTX-031", "PKTX-046", "PKTX-049", "PKTX-050",
                        "PKRX-065", "PKRX-080", "DIAG-040"))
# bins.txt:216-223 as written there (README C.7, C.9); printed, never applied
CONDITIONAL = (
    ("HIF-025,HIF-040..HIF-043",
     "O7 self-test: excluded if A1 declines O7 (isa 9.14); not applied, frozen kind used (bins:217)"),
    ("INIT-*,FOL-*,SHD-035,INIT-026",
     "and every bin that needs an INIT word or FOLLOW_EN = 1: closed against the RTL only if A2 (G1) puts INIT and "
     "FOLLOW into the RTL (isa 8.11.1), otherwise closed on the model alone and reported as model only (INIT/FOLLOW "
     "not in RTL); not applied, frozen kind used (bins:218-221)"),
    ("SHD-030,SHD-031",
     "the (E, L) rows follow the values approved at A2 (isa 8.12.4, second freeze); not applied (bins:222)"),
    ("VARIANT",
     "bins whose build constants have no RTL build are reported model only (bins:223); shown per bin by the BIN mark "
     "and the MODEL-ONLY list"),
)

SOURCES = ("lockstep", "model-only", "rtl-sim")
ALL = SOURCES
SEGS_FOR = {"lockstep": ("cmp", "unc", "herr"), "model-only": ("cmp", "herr"), "rtl-sim": ("cmp",)}
VERDICTS = ("PASS", "FAIL", "INVALID", "ERROR")
# key: (number of values, repeatable, sources that allow it, sources that require it)   README C.3
HEADER = {
    "run": (1, False, ALL, ALL),
    "test": (1, False, ALL, ALL),
    "seed": (1, False, ALL, ALL),
    "source": (1, False, ALL, ALL),
    "build": (2, True, ALL, ()),
    "model": (1, False, ("lockstep", "model-only"), ("lockstep", "model-only")),
    "design": (1, False, ("lockstep", "rtl-sim"), ("lockstep", "rtl-sim")),
    "stimulus": (1, False, ALL, ()),
    "cycles": (1, False, ALL, ALL),
    "compared": (1, False, ("lockstep",), ("lockstep",)),
    "mismatches": (1, False, ("lockstep",), ("lockstep",)),
    "judge": (2, True, ("rtl-sim",), ("rtl-sim",)),
    "verdict": (1, False, ALL, ALL),
    "herr": (2, True, ("lockstep", "model-only"), ()),
    "pred": (1, True, ("lockstep", "model-only"), ()),  # README C.3 (round 2, 2026-12-02): pred/<name>=<sha256>
}

# W6-C3 (README C.14-C.23, added 2026-12-02): pinned tables, the manifest, receipt format 2, the HIF list
RECLASS_SHA256 = "8f1d721a823186edfd7583ab2853da2d32e6a22a714305c4a57b28585eaee85a"  # README C.14 (model/bins-reclass.tsv)
PROPS_SHA256 = "383eb2a547fd726b18a7b43e95d77ad7eff03f5129ec5b7cecdf2373acdab196"    # README C.21 (tools/coverage/props.tsv)
HELD_SHA256 = "60581259ad3882693568c1831824a4bd7fc29228cb230afa5e33bfc69569805b"     # README C.22 (tools/coverage/held.tsv)
RECLASS_PATH = "model/bins-reclass.tsv"
PROPS_PATH = "tools/coverage/props.tsv"
HELD_PATH = "tools/coverage/held.tsv"
CALIB_PATH = "tools/coverage/calibration.tsv"
RECLASS_HEADER = "id\tfrom\tto\truling\treason"
RECLASS_ADMITTED = ("T-011", "LONG-010", "LAT-022")   # C.14: kind SIM, how reached cites B row 367
RECEIPTS2_HEADER = RECEIPTS_HEADER + "\tsha256\tresult_line\trtl"
PROPS_HEADER = "id\tproperty\tsource"
HELD_HEADER = "id\tquestion\twhere"
# README C.18-C.20 round 3 (G4): each record column is followed by the sha256 of its file; round 4 (review H1): each
# row names the sha256 of the bin's bins.tsv line it was reviewed against (bin_sha256)
CASES_HEADER = "id\tcases\tbin_sha256\treview\treview_sha256"
REVIEWED_HEADER = ("id\tbatch\tbatch_sha256\tlib_sha256\tbin_sha256\treviewer\tdate\tverdict\trecord\trecord_sha256"
                   "\tplant\tplant_sha256")
CHANGES_HEADER = ("id\told_sha256\tnew_sha256\tbin_sha256\twhy\tred\tred_sha256\tgreen\tgreen_sha256\treview"
                  "\treview_sha256")
VERDICT_CELL_RE = re.compile(r"[A-Za-z]+")  # README C.18 round 4 (review M3): the first word of a table cell
# README C.23 round 3 (G2): the row names the raw output of a build-machine run and the R6 lines it quotes; round 4
# (ruling W6-64 X1): and the commit the run staged
CALIB_HEADER = "tool_sha256\tdate\traw\traw_sha256\tstaged\ttool_line\tresult_line"
R6_CHECKS = ("a1", "a2", "c", "d1", "d2", "b", "e")  # README C.23 round 4 (review M5)
R6_SUMMARY = "R6 SUMMARY checks=7 red_ok=7 green_ok=7 "
# README C.21 and C.23 round 4 (review H2, ruling W6-64 X1): the anchor of a raw output of a build-machine run
VERSIONS_PATH = "env/versions.env"
IMAGE_ID_RE = re.compile(r"PROTOEMU_[A-Z0-9_]+_IMAGE_ID=(sha256:[0-9a-f]{64})")
STAGED_PREFIX = "# staged commit "
BAD_WORD_RE = re.compile(r"(?<![A-Za-z0-9_])(FAIL|FAILED|ERROR|UNKNOWN|TIMEOUT)(?![A-Za-z0-9_])")
BMC_RE = re.compile(r"(?<![A-Za-z0-9])bmc(?![A-Za-z0-9])", re.I)
# README C.21 round 6 (W7-C2; review-r5 F2): bound `unbounded` only for a named unbounded method (the whole field, case
# ignored); every other method, bounded ones (bmc, bmc3, abc bmc3, smtbmc, abc sim3, sim3, cover) included, is refused
UNBOUNDED_METHODS = ("k-induction", "kind", "pdr", "abc pdr", "prove")
# README C.21 round 5 (W7-C2; review-r2 R2-L7, role 丁's R3-G2): the failure words, whole words in any case, other
# engines' words included
BAD_WORD5_RE = re.compile(r"(?<![A-Za-z0-9_-])(FAIL|FAILED|FAILURE|ERROR|UNKNOWN|TIMEOUT|CEX|UNSAFE|FALSIFIED)"
                          r"(?![A-Za-z0-9_-])", re.I)  # a hyphen joins words here: property p1-timeout-path is no failure
# README C.21 round 5 (R3-G1, R3-G2): a PROOF line also when it follows a part prefix `<word>| ` and characters that
# are not letters or digits (indented, commented) or is in another case: `proof<TAB>`, or `proof pass|fail` as words
PROOF_LINE_RE = re.compile(r"(?:[A-Za-z0-9_-]+\| )?[^A-Za-z0-9]*proof(\t|[ \t]+(pass|fail)(?![A-Za-z0-9_]))", re.I)
# README C.21 and C.23 round 5 (R3-G3): the build-machine images an anchored raw may name, pinned here (the key of
# env/versions.env, its value); env/versions.env under --root must hold the same KEY=value line
BM_IMAGES = (("PROTOEMU_HDL_IMAGE_ID", "sha256:fc7d60f1733422ebb99951c71badc854d6be5f6f9fef6bae492b2e597d6035ca"),
             ("PROTOEMU_JUDGE_IMAGE_ID", "sha256:9afe527190710119acf194de07b26adfb573ebf71d05f1df15e7b485dd81e2b5"))
# README C.23 round 5 (R2-M4): the R6 runner and the wrapper that writes the staged-commit line, at the sha256 R6 means;
# docs/plans/w6-c3/checktables.py checks them at the staged commit of the calibration row of the tool (needs git)
R6_PRODUCERS = (("docs/plans/w6-c3/r6/r6.py", "e78e0b2c4450232b63c45e9a15e941a30803c8d74db4c6ee927c1eeb75b7de38"),
                ("docs/plans/w6-c3/bmrun4.sh", "b2f3311895732bc8949e304387132e46379d5e20b09f94d56cbaac49c3faa5cc"))
# README C.18 round 5 (R2-M5 (a)): a deciding AGREE cell with one of these words is a conditional agreement
CONDITIONAL_RE = re.compile(r"(?<![A-Za-z0-9_])(once|if|when|after|until|unless|provided|providing|pending|"
                            r"conditional|conditionally|subject|assuming|but|except)(?![A-Za-z0-9_])", re.I)
# README C.18 round 6 (W7-C2; review-r5 F1): the deciding cell is exactly AGREE or AGREE with one of the citation forms
# measured in the 394 cited lines (a section number N or N.M...): ` (resolved)`, ` (note N)`, ` (note: <word>, N)`, each
# optionally followed by `, low note` and an optional N
CITE = r"[0-9]+(?:\.[0-9]+)*"
DECIDING_RE = re.compile(r"AGREE(?: \((?:resolved|note %s|note: [a-z]+, %s)\)(?:, low note(?: %s)?)?)?" % (CITE, CITE,
                                                                                                          CITE))
# README C.18 round 6 (F1): condition words; in the deciding cell anywhere, in a later cell as its first word (after
# characters that are not letters or digits), or after a first word `only`
CONDITION_WORDS = ("once", "if", "iff", "when", "after", "until", "unless", "provided", "providing", "pending",
                   "conditional", "conditionally", "subject", "assuming", "assume", "assumes", "but", "except",
                   "provisional", "provisionally", "tentative", "tentatively", "tbd", "todo", "needs", "need",
                   "requires", "require", "though", "although", "awaiting", "await", "waiting")
CONDITION6_RE = re.compile(r"(?<![A-Za-z0-9_])(%s)(?![A-Za-z0-9_])" % "|".join(CONDITION_WORDS), re.I)
LATER_CONDITION_RE = re.compile(r"[^A-Za-z0-9]*(?:(%s)|only[^A-Za-z0-9]+(%s|with))(?![A-Za-z0-9_])" % (
    "|".join(CONDITION_WORDS), "|".join(CONDITION_WORDS)), re.I)
# README C.19 round 5 (R2-L6): the Pred helpers of the lockstep library, part of every batch's library hash
PRED_HELPERS = ("tools/lockstep/src/pred.ml", "tools/lockstep/src/pred.mli")
# README C.27 (W6-C3 round 4, review H3): the builds a VARIANT bin closes with
VARIANTS_PATH = "tools/coverage/variants.tsv"
VARIANTS_HEADER = "id\tbuild\tcloses\tsource"
# owner ruling W7-218 (Q30 (a)), README C.27 round 6: CFG-039 narrowed to PKT_HW=1|2|4
VARIANTS_SHA256 = "1029167beaba01809ce93fd6f9dfccb911131a1b7860a46a6e278bf03add8454"
VARIANT_CLOSES = ("rtl", "model-only", "none")
VL_NOTE_RE = re.compile(r"\(design [A-Za-z0-9._@+-]+, x-initial (zero|seed (0|[1-9][0-9]*))\)")  # README C.16 round 4
CALIB_RAW_RE = re.compile(r"docs/plans/([A-Za-z0-9_-][A-Za-z0-9._-]*)/raw/([A-Za-z0-9_-][A-Za-z0-9._-]*)")
PART_PREFIX_RE = re.compile(r"[A-Za-z0-9_-]+\| ")
R6_CS_RE = re.compile(r"(?<![A-Za-z0-9])R6[ \t]+(CHECK|SUMMARY)(?![A-Za-z0-9])", re.I)  # README C.23 round 6 (Q4)
R6_WORD_RE = re.compile(r"[^A-Za-z0-9]*R6(?![A-Za-z0-9])", re.I)  # README C.23 round 8 (G-R12)
# README C.23 round 9 (W7-C2; review-r8 F-3, blind R26, R28, R29): R6, characters that are not letters or digits, then
# CHECK or RESULT as a whole word (`r6 checks` is not CHECK, test_round5 T105 control), any case, anywhere in a line
R6_CR_RE = re.compile(r"R6[^A-Za-z0-9]*(CHECK|RESULT)(?![A-Za-z0-9])", re.I)
R6_RESULT_ANY_RE = re.compile(r"R6[^A-Za-z0-9]*RESULT(?![A-Za-z0-9])", re.I)
BMRUN_RE = re.compile(r"bm-run: container rc=0 lock_wait_s=(0|[1-9][0-9]*) wall_s=(0|[1-9][0-9]*) "
                      r"image=(sha256:[0-9a-f]{64}) name=[A-Za-z0-9._-]+")
# README C.21 round 8 (W7-C2; rulings W7-217, W7-238, W7-241): a format-2 receipt file is the raw output of one official
# run of the pinned proof producers (PROOF_PRODUCERS), as the first build machine's bm-run.sh prints it under the
# staged-commit line: every line one of these full-line forms (taken from the producers' code and the official run
# w7zr-off), in the order RECEIPT_ORDER_RE; any other line makes the receipt a `receipts` failure
RJOB = r"[A-Za-z0-9_.-]+"
RINT = r"(?:0|[1-9][0-9]*)"
RECEIPT_FORMS = (
    ("S", re.compile(r"# staged commit [0-9a-f]{40}")),                         # the wrapper (C.21 round 4)
    ("Q", re.compile(r"bm-run: queue prio=[1-6] ahead=%s" % RINT)),             # env/remote/bm-lock.sh
    ("f", re.compile(r"F4PIN job=(%s) freeze ok \(%s props file\(s\) as in props/MANIFEST\.sha256\)" % (RJOB, RINT))),
    ("n", re.compile(r"F4PIN job=(%s) nets=(?:-|_[0-9]+(?:,_[0-9]+)*) ok" % RJOB)),  # test/formal/f4_pin.py main
    ("k", re.compile(r"F4PIN job=(%s) keys ok" % RJOB)),
    ("J", re.compile(r"FJOB (%s) expect=pass got=PASS OK" % RJOB)),             # run_formal.py run_job: the one job
    ("D", re.compile(r"     mode=(prove|bmc) engine=[A-Za-z0-9_.-]+ depth=(%s) init=[A-Za-z0-9_]+"
                     r"(?: \[([\x20-\x5c\x5e-\x7e]+)\])?(?: opts=[a-z_]+(?:,[a-z_]+)*)? max_step=(?:-|%s) wall_s=%s\.[0-9]"
                     r" maxrss_mib=(?:n/a|%s) cgroup_peak_mib=(?:n/a|%s) traces=%s sim_assert_warnings=0"
                     r"(?: start_sim_write_warnings=%s)? cells_assert=%s cells_assume=%s cells_cover=%s" % (
                         (RINT,) * 10))),                                       # its detail line, no `| why` part
    ("V", re.compile(r"     VIEW (?:M1|source|view|props|S1|S4|start|core-view|binding:|copy|part|part_cut\.vh|F4PIN)"
                     r" [\x20-\x7e]*")),                                       # the view builders' VIEW lines
    ("H", re.compile(r"PROPS-SHA256\t([^\t]+)\t([^\t]+)\t((?:props|selftest)/[A-Za-z0-9_.-]+)\tsha256=([0-9a-f]{64})")),
    ("E", re.compile(r"FORMAL SUMMARY ok=1 wrong=0")),
    ("B", BMRUN_RE),                                                            # env/remote/bm-run.sh (C.21 round 4)
)
# the order: staged-commit line, the queue line, f4_pin.py's three guard lines, the job's FJOB and detail lines, its VIEW
# lines, the PASS line (`P`, line result_line), the PROPS-SHA256 lines, the summary, the container line
RECEIPT_ORDER_RE = re.compile(r"SQ?(?:fnk)?JDV+PH*EB")
# README C.21 round 8: the producers that print a receipt's lines, at the sha256 a receipt means; checked at the
# receipt's staged commit by docs/plans/w6-c3/checktables.py (needs git), as R6_PRODUCERS is for the calibration row
# round 9 (DISPATCH-7 item 7, review-r8 F-4): f4_pin.py re-pinned (was eb59968e...): its VIEW sha256 rewrite of an
# extension job now hashes a path by its path, so the source line is no longer sha256=UNKNOWN
PROOF_PRODUCERS = (("test/formal/run_formal.py", "efa553cd8f7f5848808218dbb59ec61a28871e42ff2b04563394d6b834019e5f"),
                   ("test/formal/f4_pin.py", "1151e871e630a08adec58d8d6a31b9fc42bfbcda08cc6457f75412ae03109c84"))
# README C.21 round 9 (W7-C2; review-r8 F-2, blind round 2 7.5): in the free text of a VIEW line (after `VIEW `) and
# in the detail label: a planted view (VIEW lines only), the failure words with a hyphen or a bracket also separating
# words (an underscore joins, as in identifiers and file names), more words, and the PASS line's form
PLANT_RE = re.compile(r"plant", re.I)
FREE_WORD9 = ("FAIL", "FAILED", "FAILURE", "ERROR", "UNKNOWN", "TIMEOUT", "CEX", "UNSAFE", "FALSIFIED",  # round 5
              "UNPROVEN", "UNPROVED", "WRONG", "NOSTATUS", "PAIRING", "UNDRIVEN", "UNREACHED")  # round 9
FREE_WORD9_RE = re.compile(r"(?<![A-Za-z0-9_])(%s)(?![A-Za-z0-9_])" % "|".join(FREE_WORD9), re.I)
PASS_FORM_RE = re.compile(r"proof[^A-Za-z0-9]*pass", re.I)
# README C.21 and C.23 round 8 (I07): a KEY=value line of env/versions.env (the key read as a shell would)
ENV_KEY_RE = re.compile(r"[ \t]*(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)=")
HIF_HEADER = "id\tcase\tstimulus\traw\tsame_line\tcover_line\thw\tref\traw_sha256\tcheck"
MANIFEST_MAGIC = "protoemu-coverage-manifest 1"
BUILD_NAMES = ("FIFO_DEPTH", "PKT_HW", "LATCH_PRESENT", "SHD_PRESENT", "INIT_RTL", "FOLLOW_RTL", "REC_DEPTH_LOG2")
# README C.16 round 5 (review-r2 R2-M2, L3): the RTL build of an official report, the W4-W5 build of
# tools/lockstep/README.md H.2 (定3; isa 1.10: the chip's build); changed only by an owner ruling with variants.tsv
RTL_BUILD = {"FIFO_DEPTH": 8, "PKT_HW": 7, "LATCH_PRESENT": 1, "SHD_PRESENT": 1, "INIT_RTL": 1, "FOLLOW_RTL": 0,
             "REC_DEPTH_LOG2": 9}
V2_SIDES = ("cyclesim", "verilator")
PIN_NAMES = ("cases", "reviewed", "changes", "hifdiff", "receipts")  # receipts: README C.16 round 4 (review M2)
# README C.16 round 3 (D2, ruling W6-55 (2)): a pin line names its table at this fixed path, nowhere else
PIN_PATHS = {"cases": "tools/coverage/cases.tsv", "reviewed": "tools/coverage/reviewed.tsv",
             "changes": "tools/coverage/changes.tsv", "hifdiff": "tools/coverage/hifdiff.tsv",
             "receipts": "tools/coverage/receipts.tsv"}
RUN038_PREMISES = ("passing", "same-build", "same-ops", "v-differ", "halted")  # pred README P.7.3
DECLARABLE = {"lockstep": ("SIM", "VARIANT", "DIAG", "UNREACH"), "model-only": ("SIM", "VARIANT", "DIAG", "UNREACH"),
              "rtl-sim": ("SIM-OUT",)}  # C.6 declare-source (review section 3 15)
SHA_RE = re.compile(r"[0-9a-f]{64}")
HEX40_RE = re.compile(r"[0-9a-f]{40}")
MD5_RE = re.compile(r"[0-9a-f]{32}")
PRED_RE = re.compile(r"(pred/[A-Za-z0-9_]+\.mli?)=([0-9a-f]{64})")  # README C.3 (round 2)
PRED_DIR = "tools/coverage/pred"

INT_RE = re.compile(r"0|[1-9][0-9]*")
RUN_RE = re.compile(r"[A-Za-z0-9._:+-]+")
ID_RE = re.compile(r"[A-Z]+-[0-9]{3}")
HEX_RE = re.compile(r"0x[0-9A-F]+")
COMMIT_RE = re.compile(r"[0-9a-f]{7,40}")
DATE_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
DEPTH_RE = re.compile(r"depth=(?:0|[1-9][0-9]*)")


def clean(s):
    """A report field: no TAB, CR or LF."""
    return str(s).replace("\t", " ").replace("\r", " ").replace("\n", " ")


def show(s, n=60):
    s = clean(s)
    return repr(s if len(s) <= n else s[:n] + "...")


def is_int(s):
    return INT_RE.fullmatch(s) is not None


def is_word(s):
    return s != "" and all("!" <= ch <= "~" for ch in s)


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


class Errors:
    """The INVALID lines (README C.6), in the order found; one line per failure."""

    def __init__(self):
        self.lines = []

    def add(self, check, path, line, detail):
        self.lines.append([check, "%s:%d" % (clean(path), line), clean(detail)])

    def __bool__(self):
        return bool(self.lines)


BAD_BYTE = re.compile(rb"[^\t\n\x20-\x7e]")
BAD_BYTE_HIGH_OK = re.compile(rb"[^\t\n\x20-\x7e\x80-\xff]")


def first_bad_byte(data, allow_high):
    """Offset of the first byte that is not TAB, LF or 0x20-0x7E (allow_high: bytes >= 0x80 allowed), or -1."""
    m = (BAD_BYTE_HIGH_OK if allow_high else BAD_BYTE).search(data)
    return -1 if m is None else m.start()


def split_lines(data, encoding):
    text = data.decode(encoding, errors="replace")
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    return lines


# ---------------------------------------------------------------------------------------------------- bin list
class Bins:
    def __init__(self, path):
        self.path = path
        self.sha = None
        self.rows = []      # (id, kind, how reached) in file order, each id once
        self.kind = {}
        self.how = {}
        self.area = {}
        self.line_sha = {}  # README C.18-C.20 round 4 (review H1): id -> sha256 of its line's bytes without the LF


def read_bins(path, errs):
    b = Bins(path)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        errs.add("read", path, 0, "bin list cannot be read: %s" % e.strerror)
        return None
    b.sha = sha256_hex(data)
    if b.sha != FROZEN_BINS_SHA256:
        errs.add("bins-hash", path, 0, "sha256 %s differs from the frozen %s" % (b.sha, FROZEN_BINS_SHA256))
    bad = first_bad_byte(data, allow_high=True)
    if bad >= 0:
        errs.add("bins-format", path, data.count(b"\n", 0, bad) + 1, "byte 0x%02X is not allowed" % data[bad])
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as e:
        errs.add("bins-format", path, data.count(b"\n", 0, e.start) + 1, "not UTF-8 at byte offset %d" % e.start)
    if data and not data.endswith(b"\n"):
        errs.add("bins-format", path, data.count(b"\n") + 1, "the last line has no LF")
    lines = split_lines(data, "utf-8")
    raw_lines = data.split(b"\n")
    if not lines or lines[0] != BINS_HEADER:
        errs.add("bins-format", path, 1, "line 1 is not the bins.tsv header")
    unreach = []
    for idx in range(1, len(lines)):
        ln = idx + 1
        f = lines[idx].split("\t")
        if lines[idx] == "":
            errs.add("bins-format", path, ln, "empty line")
            continue
        if len(f) != 5 or any(x == "" for x in f):
            errs.add("bins-format", path, ln, "not 5 non-empty fields")
            continue
        i, kind, how = f[0], f[4], f[3]
        if ID_RE.fullmatch(i) is None:
            errs.add("bins-format", path, ln, "id %s does not match [A-Z]+-[0-9]{3}" % show(i))
            continue
        if kind not in KINDS:
            errs.add("bins-format", path, ln, "kind %s is not one of %s" % (show(kind), ",".join(KINDS)))
            continue
        if i in b.kind:
            errs.add("bins-once", path, ln, "id %s occurs more than once" % i)
            continue
        b.rows.append((i, kind, how))
        b.kind[i] = kind
        b.how[i] = how
        b.area[i] = f[1]
        b.line_sha[i] = sha256_hex(raw_lines[idx])
        if kind == "UNREACH":
            unreach.append(i)
    if META not in b.kind:
        errs.add("bins-format", path, 0, "%s is missing" % META)
    if unreach != [META] and META in b.kind:
        errs.add("bins-format", path, 0, "UNREACH bins are %s, must be exactly %s" % (",".join(unreach) or "none", META))
    return b


# ---------------------------------------------------------------------------------------------------- receipts
class Receipts:
    def __init__(self, path):
        self.path = path
        self.sha = None
        self.nlines = 0
        self.format = 1
        self.rows = []      # (id, property, method, bound, commit, date, receipt[, sha256, result_line, rtl]) in file order


def receipt_cell(r):
    cell = "%s@%s:%s:%s:%s" % (r[6], r[4], r[3], r[5], r[2])
    if len(r) == 10:  # format 2 (README C.21)
        cell += ":%s:rtl=%s" % (r[1], r[9])
    return cell


def proof_pass_line(r):
    """README C.21: the fixed PASS line of a format-2 receipt line r."""
    return "PROOF\tPASS\t%s\t%s\t%s\trtl=%s" % (r[0], r[1], r[3], r[9])


def read_receipts(path, root, bins_kind, errs):
    rc = Receipts(path)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        errs.add("read", path, 0, "receipt list cannot be read: %s" % e.strerror)
        return rc
    rc.sha = sha256_hex(data)
    bad = first_bad_byte(data, allow_high=False)
    if bad >= 0:
        errs.add("receipts", path, data.count(b"\n", 0, bad) + 1, "byte 0x%02X is not allowed" % data[bad])
    if data and not data.endswith(b"\n"):
        errs.add("receipts", path, data.count(b"\n") + 1, "the last line has no LF")
    lines = split_lines(data, "ascii")
    nf = 7
    if lines and lines[0] == RECEIPTS2_HEADER:
        nf = 10
    elif not lines or lines[0] != RECEIPTS_HEADER:
        errs.add("receipts", path, 1, "line 1 is not the receipt-list header (format 1 or 2)")
    rc.format = 2 if nf == 10 else 1
    rc.nlines = max(len(lines) - 1, 0)
    seen = {}
    for idx in range(1, len(lines)):
        ln = idx + 1
        line = lines[idx]
        if line == "":
            errs.add("receipts", path, ln, "empty line")
            continue
        if line in seen:  # README C.21 (review section 3 23)
            errs.add("receipts", path, ln, "line identical to line %d" % seen[line])
            continue
        seen[line] = ln
        f = line.split("\t")
        if len(f) != nf or any(x == "" for x in f):
            errs.add("receipts", path, ln, "not %d non-empty fields" % nf)
            continue
        i, _prop, _method, bound, commit, date, rpath = f[:7]
        problems = []
        if bins_kind is not None and i not in bins_kind:
            problems.append("id %s is not in bins.tsv" % show(i))
        if bound != "unbounded" and DEPTH_RE.fullmatch(bound) is None:
            problems.append("bound %s is not unbounded or depth=N" % show(bound))
        if COMMIT_RE.fullmatch(commit) is None:
            problems.append("commit %s is not 7-40 lower-case hex digits" % show(commit))
        elif nf == 10 and HEX40_RE.fullmatch(commit) is None:  # README C.21 round 4 (review L5)
            problems.append("commit %s is not the 40 hex digits of the staged commit (format 2)" % show(commit))
        if nf == 10 and bound == "unbounded" and BMC_RE.search(_method):  # README C.21 round 4 (review L5)
            problems.append("method %s is a bounded check (BMC) and bound is unbounded" % show(_method))
        if nf == 10 and bound == "unbounded" and _method.lower() not in UNBOUNDED_METHODS:  # README C.21 round 6 (F2)
            problems.append("method %s is not a named unbounded method (%s, any case) and bound is unbounded" % (
                show(_method), ", ".join(UNBOUNDED_METHODS)))
        m = DATE_RE.fullmatch(date)
        if m is None:
            problems.append("date %s is not YYYY-MM-DD" % show(date))
        else:
            try:
                datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                problems.append("date %s is not a calendar date" % show(date))
        rp, why = inside(root, rpath)  # README C.4 round 3 (D1)
        if rp is None:
            problems.append("receipt file " + why)
        elif nf == 10:
            problems.extend(receipt2_problems(f, rp, root))
        if problems:
            errs.add("receipts", path, ln, "; ".join(problems))
            continue
        rc.rows.append(tuple(f))
    return rc


def receipt2_problems(f, rfile, root):
    """README C.21: sha256, result_line, rtl and the fixed PASS line of a format-2 line; round 4 (review H2): the file is
    the raw output of a build-machine run (bm_anchor), its PASS line its only PROOF line, no FAIL/ERROR word in it."""
    out = []
    rsha, rline, rtl = f[7], f[8], f[9]
    if SHA_RE.fullmatch(rsha) is None:
        out.append("sha256 %s is not 64 lower-case hex digits" % show(rsha))
    if not is_int(rline) or int(rline) < 1:
        out.append("result_line %s is not an int >= 1" % show(rline))
    if HEX40_RE.fullmatch(rtl) is None:
        out.append("rtl %s is not 40 lower-case hex digits" % show(rtl))
    if out:
        return out
    try:
        with open(rfile, "rb") as fh:
            data = fh.read()
    except OSError as e:
        return ["receipt file cannot be read: %s" % e.strerror]
    if sha256_hex(data) != rsha:
        out.append("receipt file sha256 %s differs from the line's %s" % (sha256_hex(data), rsha))
    lines = split_lines(data, "ascii")
    k = int(rline)
    want = proof_pass_line(f)
    if k > len(lines):
        out.append("receipt file has %d lines, result_line is %d" % (len(lines), k))
    elif lines[k - 1] != want:
        out.append("line %d of the receipt is %s, not the PASS line %s" % (k, show(lines[k - 1]), show(want)))
    # round 5 (R3-G1, R3-G2): also a PROOF line after characters that are not letters or digits, or in another case
    proofs = [n + 1 for n, x in enumerate(lines) if x.startswith("PROOF") or PROOF_LINE_RE.match(x)]
    if proofs != [k]:
        out.append("the receipt's PROOF lines (starting with PROOF, or proof<TAB> or proof pass|fail after "
                   "non-alphanumerics, any case) are %s, not line %d alone" % (proofs[:5], k))
    words = [n + 1 for n, x in enumerate(lines) if BAD_WORD_RE.search(x) or BAD_WORD5_RE.search(x)]
    if words:
        out.append("receipt lines %s hold a whole word FAIL, FAILED, FAILURE, ERROR, UNKNOWN, TIMEOUT, CEX, UNSAFE "
                   "or FALSIFIED (any case)" % words[:5])
    out.extend("receipt " + x for x in bm_anchor(root, f[6], lines, f[4], k))
    out.extend(receipt_form_problems(f, lines, k, want))
    return out


def receipt_form_problems(f, lines, k, want):
    """README C.21 round 8 (W7-C2; rulings W7-217, W7-238, W7-241): every line of the receipt file is one of the
    RECEIPT_FORMS, in the order RECEIPT_ORDER_RE (the producers' PASS rule: one job, expected pass, ended PASS OK; the
    PROOF line, then its PROPS-SHA256 lines, then `FORMAL SUMMARY ok=1 wrong=0`); the F4PIN lines name the FJOB job;
    the PROPS-SHA256 lines name the line's id and property; the detail line's mode is `prove` for bound `unbounded` and
    `bmc` with the same depth for `depth=N`."""
    kinds, other, ms = [], [], []
    for n, x in enumerate(lines):
        if n == k - 1 and x == want:
            kinds.append("P")
            ms.append(None)
            continue
        for kind, rx in RECEIPT_FORMS:
            m = rx.fullmatch(x)
            if m:
                kinds.append(kind)
                ms.append(m)
                break
        else:
            kinds.append("?")
            ms.append(None)
            other.append(n + 1)
    if other:
        return ["receipt lines %s are not lines of the receipt form (C.21 round 8: the staged-commit line, bm-run "
                "queue line, F4PIN guard lines, FJOB and detail line, VIEW lines, the PASS line, PROPS-SHA256 lines, "
                "FORMAL SUMMARY ok=1 wrong=0, the bm-run container line): %s" % (other[:5], show(lines[other[0] - 1]))]
    seq = "".join(kinds)
    if RECEIPT_ORDER_RE.fullmatch(seq) is None:
        return ["the receipt's lines are not in the order of the receipt form (C.21 round 8: %s; the file's: %s)" % (
            RECEIPT_ORDER_RE.pattern, show(seq, 80))]
    out = []
    job = ms[kinds.index("J")].group(1)
    bad = [n + 1 for n, c in enumerate(kinds) if c in "fnk" and ms[n].group(1) != job]
    if bad:
        out.append("receipt lines %s are F4PIN lines of another job than the FJOB line's %s" % (bad[:5], show(job)))
    bad = [n + 1 for n, c in enumerate(kinds) if c == "H" and (ms[n].group(1), ms[n].group(2)) != (f[0], f[1])]
    if bad:
        out.append("receipt lines %s are PROPS-SHA256 lines of another id or property than %s %s" % (bad[:5], f[0],
                                                                                                    show(f[1])))
    d = ms[kinds.index("D")]
    if (f[3] == "unbounded" and d.group(1) != "prove") or (f[3] != "unbounded" and (
            d.group(1) != "bmc" or "depth=" + d.group(2) != f[3])):
        out.append("the receipt's job ran mode=%s depth=%s, which does not give bound %s (prove for unbounded, bmc "
                   "for depth=N)" % (d.group(1), d.group(2), show(f[3])))
    # round 9 (review-r8 F-2): no planted view; the producers print a plant in `VIEW plant`, `VIEW copy ... (source +
    # plant ...)` and `VIEW core-view ... planted hw variant`, and a planted chip is not the RTL
    views = [n for n, c in enumerate(kinds) if c == "V"]
    bad = [n + 1 for n in views if PLANT_RE.search(lines[n])]
    if bad:
        out.append("receipt lines %s are VIEW lines of a planted view (`plant` in the text, any case, also inside a "
                   "word; C.21 round 9)" % bad[:5])
    # round 9 (blind 7.5 V02, V03, V06, V07, F08, F11): the free parts carry no failure word, also hyphen- or
    # bracket-joined, and not the PASS line's form
    free = [(n, lines[n][len("     VIEW "):]) for n in views]
    dn = kinds.index("D")
    if ms[dn].group(3) is not None:
        free.append((dn, ms[dn].group(3)))
    bad = sorted({n + 1 for n, t in free if FREE_WORD9_RE.search(t)})
    if bad:
        out.append("receipt lines %s hold a failure word in the free text of a VIEW line or the detail label (%s, any "
                   "case; a hyphen or bracket separates words there; C.21 round 9)" % (bad[:5], ", ".join(FREE_WORD9)))
    bad = sorted({n + 1 for n, t in free if PASS_FORM_RE.search(t)})
    if bad:
        out.append("receipt lines %s hold the PASS line's form (PROOF, then PASS, any case) in the free text of a VIEW "
                   "line or the detail label (C.21 round 9)" % bad[:5])
    # round 9 (blind D07): one PROPS-SHA256 line per props file of the job
    seen, bad = {}, []
    for n, c in enumerate(kinds):
        if c == "H":
            path = ms[n].group(3)
            if path in seen:
                bad.append(n + 1)
            seen.setdefault(path, n + 1)
    if bad:
        out.append("receipt lines %s name a props path twice in PROPS-SHA256 lines (one per props file; C.21 round 9)"
                   % bad[:5])
    return out


# ---------------------------------------------------------------------------------------------------- case lists
class CaseSet:
    """A declared case list (README C.3): none, list:..., range:LO..HI (decimal or 0x + fixed-width upper hex)."""

    def __init__(self, spec):
        self.spec = spec
        self.labels = None
        self.lo = self.hi = self.width = None
        if spec == "none":
            self.labels = ["-"]
        elif spec.startswith("list:"):
            labels = spec[5:].split(",")
            if spec[5:] == "" or any(x == "" for x in labels):
                raise ValueError("empty label in %s" % show(spec))
            if len(set(labels)) != len(labels):
                raise ValueError("a label occurs twice in %s" % show(spec))
            self.labels = labels
        elif spec.startswith("range:"):
            parts = spec[6:].split("..")
            if len(parts) != 2:
                raise ValueError("range %s is not LO..HI" % show(spec))
            lo, hi = parts
            if is_int(lo) and is_int(hi):
                self.lo, self.hi = int(lo), int(hi)
            elif HEX_RE.fullmatch(lo) and HEX_RE.fullmatch(hi) and len(lo) == len(hi):
                self.lo, self.hi, self.width = int(lo[2:], 16), int(hi[2:], 16), len(lo) - 2
            else:
                raise ValueError("range %s: LO and HI are not both decimal ints or both 0x hex of one width"
                                 % show(spec))
            if self.lo > self.hi:
                raise ValueError("range %s has LO > HI" % show(spec))
        else:
            raise ValueError("case list %s is not none, list:... or range:LO..HI" % show(spec))
        self.index = {x: k for k, x in enumerate(self.labels)} if self.labels is not None else None

    @property
    def n(self):
        return len(self.labels) if self.labels is not None else self.hi - self.lo + 1

    def key(self, label):
        """The case key of a canonical label, or None if the label is not a case of this list."""
        if self.labels is not None:
            return self.index.get(label)
        if self.width is None:
            if not is_int(label):
                return None
            v = int(label)
        else:
            if len(label) != self.width + 2 or HEX_RE.fullmatch(label) is None:
                return None
            v = int(label[2:], 16)
        return v if self.lo <= v <= self.hi else None

    def fmt(self, v):
        return str(v) if self.width is None else "0x%0*X" % (self.width, v)

    def missing(self, keys):
        if self.labels is not None:
            return ",".join(x for k, x in enumerate(self.labels) if k not in keys)
        out = []
        cur = self.lo
        for v in sorted(keys):
            if v > cur:
                out.append(self._run(cur, v - 1))
            cur = v + 1
        if cur <= self.hi:
            out.append(self._run(cur, self.hi))
        return ",".join(out)

    def _run(self, a, b):
        return self.fmt(a) if a == b else self.fmt(a) + ".." + self.fmt(b)


# ---------------------------------------------------------------------------------------------------- coverage files
class Header:
    def __init__(self):
        self.run = self.test = self.seed = self.source = self.model = self.design = self.stimulus = None
        self.cycles = self.compared = self.mismatches = self.verdict = None
        self.build = []
        self.judges = []
        self.windows = []    # [(FROM, TO)] half-open; None if a window line is bad
        self.run_ln = 0
        self.preds = {}      # README C.3 (round 2): pred/<name> -> sha256


class Hit:
    __slots__ = ("id", "key", "label", "seg", "count", "first", "ln")

    def __init__(self, i, key, label, seg, count, first, ln):
        self.id, self.key, self.label, self.seg, self.count, self.first, self.ln = i, key, label, seg, count, first, ln


class CovFile:
    def __init__(self, path, data):
        self.path = path
        self.sha = sha256_hex(data)
        self.h = Header()
        self.declares = {}   # id -> (spec, CaseSet, line)
        self.bad_declares = set()
        self.hits = []
        self.format_bad = False


def parse_cov(path, data, bins_kind, errs):
    cf = CovFile(path, data)

    def fmt(ln, detail):
        cf.format_bad = True
        errs.add("format", path, ln, detail)

    if data == b"":
        fmt(0, "empty file")
        return cf
    bad = first_bad_byte(data, allow_high=False)
    if bad >= 0:
        fmt(data.count(b"\n", 0, bad) + 1, "byte 0x%02X is not allowed (TAB, LF, 0x20-0x7E only)" % data[bad])
    if not data.endswith(b"\n"):
        fmt(data.count(b"\n") + 1, "the last line has no LF")
    lines = split_lines(data, "ascii")
    if lines[0] != COV_MAGIC:
        fmt(1, "line 1 is not %s" % show(COV_MAGIC))  # parsing goes on, so that a META-001 hit is still found
    for idx in range(1, len(lines)):  # README C.6: meta-hit is reported whatever else is wrong with the file
        f = lines[idx].split("\t", 2)
        if f[0] == "hit" and len(f) > 1 and f[1] == META:
            errs.add("meta-hit", path, idx + 1, "hit line for %s (bins.txt R4)" % META)

    header_lines = []
    state = {"header_done": False}
    h = cf.h
    seen_hits = set()
    phase = 0          # 0 header, 1 declare, 2 hit, 3 after end
    n_decl = n_hit = 0

    def finish_header():
        if not state["header_done"]:
            state["header_done"] = True
            check_header(cf, header_lines, fmt)

    for idx in range(1, len(lines)):
        ln = idx + 1
        line = lines[idx]
        if phase == 3:
            fmt(ln, "line after the end line")
            continue
        if line == "":
            fmt(ln, "empty line")
            continue
        if line.startswith("#"):
            continue
        f = line.split("\t")
        badf =[k + 1 for k, x in enumerate(f) if not is_word(x)]
        if badf:
            fmt(ln, "field %s empty or not a word (0x21-0x7E)" % ",".join(map(str, badf)))
            if f[0] == "declare":
                n_decl += 1
                if len(f) > 1:
                    cf.bad_declares.add(f[1])
            elif f[0] == "hit":
                n_hit += 1
            continue
        t = f[0]
        if t in HEADER:
            if phase > 0:
                fmt(ln, "header line %s after a declare or hit line" % show(t))
            else:
                header_lines.append((t, f[1:], ln))
            continue
        if t not in ("declare", "hit", "end"):
            fmt(ln, "unknown key or record %s" % show(t))
            continue
        finish_header()
        if t == "declare":
            n_decl += 1
            if phase > 1:
                fmt(ln, "declare line after a hit line")
            else:
                phase = 1
            parse_declare(cf, f, ln, bins_kind, errs, fmt)
        elif t == "hit":
            n_hit += 1
            phase = 2
            parse_hit(cf, f, ln, bins_kind, errs, fmt, seen_hits)
        else:
            phase = 3
            if len(f) != 3 or not is_int(f[1]) or not is_int(f[2]):
                fmt(ln, "end line is not end<TAB>ND<TAB>NH")
            elif (int(f[1]), int(f[2])) != (n_decl, n_hit):
                fmt(ln, "end says ND=%s NH=%s, the file has %d declare and %d hit lines" % (f[1], f[2], n_decl, n_hit))
    finish_header()
    if phase != 3:
        fmt(0, "no end line")
    if h.source in ("lockstep", "model-only") and META not in cf.declares and META not in cf.bad_declares:
        errs.add("meta-declared", path, 0, "a %s file has no declare line for %s (bins.txt:281-283)" % (h.source, META))
    return cf


def check_header(cf, header_lines, fmt):
    h = cf.h
    by = {}
    for key, vals, ln in header_lines:
        by.setdefault(key, []).append((vals, ln))
    good = {}
    for key, entries in by.items():
        nvals, rep, _allowed, _req = HEADER[key]
        if not rep and len(entries) > 1:
            fmt(entries[1][1], "key %s given more than once" % key)
        ok = []
        for vals, ln in entries:
            if len(vals) != nvals:
                fmt(ln, "key %s needs %d value(s), has %d" % (key, nvals, len(vals)))
            else:
                ok.append((vals, ln))
        good[key] = ok
    src_entries = good.get("source", [])
    if src_entries:
        v, ln = src_entries[0]
        if v[0] in SOURCES:
            h.source = v[0]
        else:
            fmt(ln, "source %s is not lockstep, model-only or rtl-sim" % show(v[0]))
    if h.source is not None:
        for key, entries in by.items():
            if h.source not in HEADER[key][2]:
                fmt(entries[0][1], "key %s is not allowed in a %s file" % (key, h.source))
                good[key] = []
        for key, spec in HEADER.items():
            if h.source in spec[3] and key not in by:
                fmt(0, "required key %s is missing" % key)
    else:
        for key in ("run", "test", "seed", "source", "cycles", "verdict"):
            if key not in by:
                fmt(0, "required key %s is missing" % key)

    def one(key):
        e = good.get(key) or []
        return e[0] if e else (None, 0)

    v, ln = one("run")
    if v is not None:
        if RUN_RE.fullmatch(v[0]):
            h.run, h.run_ln = v[0], ln
        else:
            fmt(ln, "run id %s has a character outside [A-Za-z0-9._:+-]" % show(v[0]))
    for key in ("test", "seed", "model", "design", "stimulus"):
        v, ln = one(key)
        if v is not None:
            setattr(h, key, v[0])
    for key in ("cycles", "compared", "mismatches"):
        v, ln = one(key)
        if v is not None:
            if not is_int(v[0]):
                fmt(ln, "%s %s is not an int" % (key, show(v[0])))
            elif key == "cycles" and int(v[0]) < 1:
                fmt(ln, "cycles must be >= 1")
            else:
                setattr(h, key, int(v[0]))
    if h.compared is not None and h.cycles is not None and h.compared > h.cycles:
        fmt(one("compared")[1], "compared %d > cycles %d" % (h.compared, h.cycles))
    v, ln = one("verdict")
    if v is not None:
        if v[0] in VERDICTS:
            h.verdict = v[0]
        else:
            fmt(ln, "verdict %s is not PASS, FAIL, INVALID or ERROR" % show(v[0]))
    names = set()
    for v, ln in good.get("build", []):
        if v[0] in names:
            fmt(ln, "build constant %s given twice" % show(v[0]))
        names.add(v[0])
        h.build.append((v[0], v[1]))
    names = set()
    for v, ln in good.get("judge", []):
        if v[0] in names:
            fmt(ln, "judge %s given twice" % show(v[0]))
        names.add(v[0])
        if v[1] not in ("PASS", "FAIL"):
            fmt(ln, "judge verdict %s is not PASS or FAIL" % show(v[1]))
        h.judges.append((v[0], v[1]))
    wins = []
    for v, ln in good.get("herr", []):
        a, b = v
        if not is_int(a) or not (is_int(b) or b == "end"):
            fmt(ln, "herr window %s %s: FROM is not an int or TO not an int or end" % (show(a), show(b)))
            wins = None
            continue
        if h.cycles is None:
            wins = None
            continue
        lo = int(a)
        hi = h.cycles if b == "end" else int(b)
        if not lo < hi <= h.cycles:
            fmt(ln, "herr window [%d, %s) breaks FROM < TO <= cycles (%d)" % (lo, b, h.cycles))
            wins = None
            continue
        if wins is not None:
            wins.append((lo, hi, ln))
    if wins:
        s = sorted(wins)
        for (a0, b0, _l0), (a1, _b1, l1) in zip(s, s[1:]):
            if a1 < b0:
                fmt(l1, "herr window at %d overlaps the window [%d, %d)" % (a1, a0, b0))
                wins = None
                break
    h.windows = None if wins is None else [(a, b) for a, b, _ in wins]
    for v, ln in good.get("pred", []):  # README C.3 (round 2, 2026-12-02)
        m = PRED_RE.fullmatch(v[0])
        if m is None:
            fmt(ln, "pred %s is not pred/<name>.ml|.mli=<64 lower-case hex>" % show(v[0]))
        elif m.group(1) in h.preds:
            fmt(ln, "pred %s given twice" % m.group(1))
        else:
            h.preds[m.group(1)] = m.group(2)


def parse_declare(cf, f, ln, bins_kind, errs, fmt):
    if len(f) != 3:
        fmt(ln, "declare line needs 3 fields")
        if len(f) > 1:
            cf.bad_declares.add(f[1])
        return
    i, spec = f[1], f[2]
    if bins_kind is not None and i not in bins_kind:
        errs.add("unknown-id", cf.path, ln, "declare names %s, not in bins.tsv" % show(i))
        cf.bad_declares.add(i)
        return
    if i in cf.declares:
        fmt(ln, "second declare line for %s" % i)
        return
    try:
        cs = CaseSet(spec)
    except ValueError as e:
        fmt(ln, str(e))
        cf.bad_declares.add(i)
        return
    cf.declares[i] = (spec, cs, ln)


def parse_hit(cf, f, ln, bins_kind, errs, fmt, seen):
    if len(f) != 6:
        fmt(ln, "hit line needs 6 fields")
        return
    _, i, label, seg, count_s, first_s = f
    if bins_kind is not None and i not in bins_kind:
        errs.add("unknown-id", cf.path, ln, "hit names %s, not in bins.tsv" % show(i))
        return
    ok = True
    key = None
    decl = cf.declares.get(i)
    if decl is None:
        ok = False
        if i not in cf.bad_declares:
            errs.add("unknown-case", cf.path, ln, "hit for %s, but the file has no declare line for it" % i)
    else:
        key = decl[1].key(label)
        if key is None:
            ok = False
            errs.add("unknown-case", cf.path, ln, "label %s is not in the declared list %s of %s"
                     % (show(label), show(decl[0]), i))
    h = cf.h
    if seg not in ("cmp", "unc", "herr"):
        fmt(ln, "SEG %s is not cmp, unc or herr" % show(seg))
        ok = False
    elif h.source is not None and seg not in SEGS_FOR[h.source]:
        fmt(ln, "SEG %s is not allowed in a %s file" % (seg, h.source))
        ok = False
    count = first = None
    if not is_int(count_s) or int(count_s) < 1:
        fmt(ln, "COUNT %s is not an int >= 1" % show(count_s))
        ok = False
    else:
        count = int(count_s)
    if not is_int(first_s):
        fmt(ln, "FIRST %s is not an int" % show(first_s))
        ok = False
    else:
        first = int(first_s)
        if h.cycles is not None and first >= h.cycles:
            fmt(ln, "FIRST %d is not < cycles %d" % (first, h.cycles))
            ok = False
        elif h.windows is not None and seg in ("cmp", "unc", "herr"):
            inside = any(a <= first < b for a, b in h.windows)
            if seg == "herr" and not inside:
                fmt(ln, "FIRST %d of a herr hit lies outside every host-error window" % first)
                ok = False
            elif seg != "herr" and inside:
                fmt(ln, "FIRST %d of a %s hit lies inside a host-error window" % (first, seg))
                ok = False
    k = (i, label, seg)
    if k in seen:
        fmt(ln, "second hit line for %s/%s %s" % (i, label, seg))
        ok = False
    seen.add(k)
    if ok:
        cf.hits.append(Hit(i, key, label, seg, count, first, ln))


# ---------------------------------------------------------------------------------------------------- W6-C3 tables
# README C.14-C.23 (added 2026-12-02, W6-C3; docs/plans/w6-c3/README.md; review docs/plans/w5-contract-review/review.md)
class Table:
    """A TSV input in the C.4 "Added" format: path, sha256 (None if unreadable), rows [(line, fields)]."""

    def __init__(self, path):
        self.path = path
        self.sha = None
        self.rows = []
        self.nlines = 0
        self.missing = False


def read_table(path, header, nfields, check, errs, missing_ok=False):
    t = Table(path)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        t.missing = True
        if not missing_ok:
            errs.add(check, path, 0, "cannot be read: %s" % e.strerror)
        return t
    t.sha = sha256_hex(data)
    bad = first_bad_byte(data, allow_high=False)
    if bad >= 0:
        errs.add(check, path, data.count(b"\n", 0, bad) + 1, "byte 0x%02X is not allowed" % data[bad])
    if data and not data.endswith(b"\n"):
        errs.add(check, path, data.count(b"\n") + 1, "the last line has no LF")
    lines = split_lines(data, "ascii")
    if not lines or lines[0] != header:
        errs.add(check, path, 1, "line 1 is not the header %s" % show(header, 120))
        return t
    t.nlines = len(lines) - 1
    for idx in range(1, len(lines)):
        ln = idx + 1
        f = lines[idx].split("\t")
        if lines[idx] == "":
            errs.add(check, path, ln, "empty line")
        elif len(f) != nfields or any(x == "" for x in f):
            errs.add(check, path, ln, "not %d non-empty fields" % nfields)
        else:
            t.rows.append((ln, f))
    return t


def calendar_date(s):
    m = DATE_RE.fullmatch(s)
    if m is None:
        return False
    try:
        datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return False
    return True


def inside(root, rel):
    """README C.4 round 3 (D1, ruling W6-55 (3)): (path, None) for a regular file named relative to --root that stays
    inside --root, else (None, why). The name is relative, has no . or .. component, and its real path (symbolic
    links resolved) lies inside the real path of --root."""
    if rel == "" or rel.startswith("/"):
        return None, "%s is not a path relative to --root (no path may lead outside --root)" % show(rel)
    if any(c in (".", "..") for c in rel.split("/")):
        return None, "%s has a . or .. component (no path may lead outside --root)" % show(rel)
    p = os.path.join(root, rel)
    if not under_root(root, p):
        return None, "%s leads outside --root (real path %s)" % (show(rel), show(os.path.realpath(p), 120))
    if not os.path.isfile(p):
        return None, "%s is missing (or not a regular file) under --root" % show(rel)
    return p, None


def under_root(root, p):
    """README C.4 round 3 (D1): the real path of p lies inside the real path of --root."""
    rr, rp = os.path.realpath(root), os.path.realpath(p)
    return rp != rr and os.path.commonpath([rr, rp]) == rr


def rel_file(root, rel):
    """The path of a regular file named relative to --root that stays inside --root (inside), or None."""
    return inside(root, rel)[0]


def read_lines(p):
    with open(p, "rb") as f:
        return split_lines(f.read(), "ascii")


def names_id(line, i):
    return re.search(r"(?<![A-Za-z0-9-])" + re.escape(i) + r"(?![A-Za-z0-9])", line) is not None


def names_word(line, w):
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(w) + r"(?![A-Za-z0-9_])", line) is not None


def names_token(line, tok):
    return re.search(r"(?<![^\s,;:()|])" + re.escape(tok) + r"(?![^\s,;:()|])", line) is not None


def record_line(root, ref, want_sha=None):
    """README C.18-C.20, C.15: (line, None) for ref = <path>:<line> of a record file under --root, else (None, why);
    C.18-C.20 round 3 (G4): want_sha, the row's sha256 of the record file, is the file's."""
    m = re.fullmatch(r"(.+):([1-9][0-9]*)", ref)
    if m is None:
        return None, "record %s is not <path>:<line>" % show(ref)
    p, why = inside(root, m.group(1))
    if p is None:
        return None, "record file " + why
    try:
        with open(p, "rb") as f:
            data = f.read()
    except OSError as e:
        return None, "record file %s cannot be read: %s" % (show(m.group(1)), e.strerror)
    if want_sha is not None:
        if SHA_RE.fullmatch(want_sha) is None:
            return None, "record %s: sha256 %s is not 64 lower-case hex digits" % (show(ref), show(want_sha))
        if sha256_hex(data) != want_sha:
            return None, "record file %s: sha256 %s differs from the row's %s" % (show(m.group(1)), sha256_hex(data),
                                                                                 want_sha)
    lines = split_lines(data, "ascii")
    k = int(m.group(2))
    if k > len(lines):
        return None, "record %s: the file has %d lines" % (show(ref), len(lines))
    return lines[k - 1], None


def fixed_record_problem(root, ref, want, want_sha):
    """README C.19, C.20 round 4 (review M3): the record line is exactly `want` (a REVIEW or PLANT line)."""
    line, why = record_line(root, ref, want_sha)
    if why is not None:
        return why
    if line != want:
        return "record %s is %s, not %s" % (show(ref), show(line, 90), show(want, 200))
    return None


def review_line(i, verdict, bsha, lsha, binsha):
    """README C.19 round 4 (review M3): the review record of a reviewed.tsv row."""
    return "REVIEW\t%s\t%s\tbatch=%s\tlib=%s\tbin=%s" % (i, verdict, bsha, lsha, binsha)


def table_record_problem(root, ref, i, want_sha):
    """README C.18 round 4 (review M3): the case-list record is a review table row `| <id> | ... |` whose first cell is
    the id and whose last cell with first word AGREE, DISAGREE or UNCLEAR has first word AGREE."""
    line, why = record_line(root, ref, want_sha)
    if why is not None:
        return why
    s = line.strip()
    if len(s) < 2 or not s.startswith("|") or not s.endswith("|"):
        return "record %s is not a table row '| %s | ... |'" % (show(ref), i)
    cells = [c.strip() for c in s[1:-1].split("|")]
    if cells[0] != i:
        return "record %s: the first cell %s is not %s" % (show(ref), show(cells[0]), i)
    v = cell = None
    di = 0
    for n, c in enumerate(cells[1:], 1):
        w = VERDICT_CELL_RE.match(c)
        if w and w.group(0) in ("AGREE", "DISAGREE", "UNCLEAR"):
            v, cell, di = w.group(0), c, n
    if v != "AGREE":
        return "record %s: the last cell whose first word is AGREE, DISAGREE or UNCLEAR says %s, not AGREE" % (
            show(ref), v or "nothing")
    cw = CONDITIONAL_RE.search(cell)
    if cw:  # README C.18 round 5 (review-r2 R2-M5 (a))
        return "record %s: the deciding cell %s is a conditional agreement (word %s)" % (show(ref), show(cell),
                                                                                         cw.group(0))
    # README C.18 round 6 (review-r5 F1): the deciding cell in a closed form, no condition word in it, and no later
    # cell that starts with a condition word
    if DECIDING_RE.fullmatch(cell) is None or CONDITION6_RE.search(cell):
        return "record %s: the deciding cell %s is not AGREE alone or AGREE with a C.18 round-6 citation form (a " \
               "qualified or conditional agreement)" % (show(ref), show(cell))
    for c in cells[di + 1:]:
        lw = LATER_CONDITION_RE.match(c)
        if lw:
            return "record %s: the cell %s after the deciding AGREE cell starts with the condition word %s (a " \
                   "conditional agreement)" % (show(ref), show(c), lw.group(1) or "only " + lw.group(2))
    return None


def record_problem(root, ref, i, words, tokens=(), want_sha=None):
    """README C.18-C.20, C.15: ref = <path>:<line> of a committed record line that names id i and every word;
    C.18-C.20 round 3 (G4): want_sha, the row's sha256 of the record file, is the file's."""
    line, why = record_line(root, ref, want_sha)
    if why is not None:
        return why
    if not names_id(line, i):
        return "record %s does not name %s" % (show(ref), i)
    for w in words:
        if not names_word(line, w):
            return "record %s does not say %s" % (show(ref), w)
    for t in tokens:
        if not names_token(line, t):
            return "record %s does not name %s" % (show(ref), show(t))
    return None


class Pins:
    """PIN lines (README C.16): (name, path shown, sha256 or None, matches)."""

    def __init__(self):
        self.lines = []

    def add(self, name, shown, sha, ok):
        self.lines.append("PIN\t%s\t%s\tsha256=%s\t%s" % (name, clean(shown), sha or "-", "match" if ok else "MISMATCH"))


def read_reclass(root, bins, errs, pins):
    """README C.14: id -> (from, to, ruling)."""
    t = read_table(os.path.join(root, RECLASS_PATH), RECLASS_HEADER, 5, "reclass", errs)
    pins.add("reclass", RECLASS_PATH, t.sha, t.sha == RECLASS_SHA256)
    if t.sha is not None and t.sha != RECLASS_SHA256:
        errs.add("reclass", t.path, 0, "sha256 %s differs from the pinned %s" % (t.sha, RECLASS_SHA256))
    reg = {}
    for ln, (i, frm, to, ruling, _reason) in t.rows:
        p = []
        if bins is not None and i not in bins.kind:
            p.append("id %s is not in bins.tsv" % show(i))
        if i in reg:
            p.append("id %s on two rows" % i)
        if bins is not None and i in bins.kind and frm != bins.kind[i]:
            p.append("from %s is not the bin's kind %s" % (show(frm), bins.kind[i]))
        if to != "FORMAL":
            p.append("to %s is not FORMAL" % show(to))
        if i not in RECLASS_ADMITTED or (bins is not None and i in bins.kind and
                                         (bins.kind[i] != "SIM" or "B row 367" not in bins.how[i])):
            p.append("%s is not a bin the ruling admits (SIM, how reached citing B row 367)" % show(i))
        if re.search(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", ruling) is None:
            p.append("ruling has no date YYYY-MM-DD")
        if p:
            errs.add("reclass", t.path, ln, "; ".join(p))
        elif i not in reg:
            reg[i] = (frm, to, ruling)
    return reg


def read_props(root, kind_eff, errs, pins):
    """README C.21: id -> [property, ...] for every FORMAL bin."""
    t = read_table(os.path.join(root, PROPS_PATH), PROPS_HEADER, 3, "props", errs)
    pins.add("props", PROPS_PATH, t.sha, t.sha == PROPS_SHA256)
    if t.sha is not None and t.sha != PROPS_SHA256:
        errs.add("props", t.path, 0, "sha256 %s differs from the pinned %s" % (t.sha, PROPS_SHA256))
    props = {}
    for ln, (i, prop, _src) in t.rows:
        if kind_eff is not None and kind_eff.get(i) != "FORMAL":
            errs.add("props", t.path, ln, "%s is not a FORMAL bin" % show(i))
        elif not is_word(prop):
            errs.add("props", t.path, ln, "property %s is not a word" % show(prop))
        elif prop in props.get(i, []):
            errs.add("props", t.path, ln, "%s %s twice" % (i, prop))
        else:
            props.setdefault(i, []).append(prop)
    if kind_eff is not None and t.sha is not None:
        for i in sorted(x for x, k in kind_eff.items() if k == "FORMAL"):
            if i not in props:
                errs.add("props", t.path, 0, "FORMAL bin %s has no property" % i)
    return props


def read_held(root, bins_kind, errs, pins):
    """README C.22: the held ids."""
    t = read_table(os.path.join(root, HELD_PATH), HELD_HEADER, 3, "held", errs)
    pins.add("held", HELD_PATH, t.sha, t.sha == HELD_SHA256)
    if t.sha is not None and t.sha != HELD_SHA256:
        errs.add("held", t.path, 0, "sha256 %s differs from the pinned %s" % (t.sha, HELD_SHA256))
    held = set()
    for ln, (i, _q, _w) in t.rows:
        if bins_kind is not None and i not in bins_kind:
            errs.add("held", t.path, ln, "id %s is not in bins.tsv" % show(i))
        elif i in held:
            errs.add("held", t.path, ln, "id %s twice" % i)
        else:
            held.add(i)
    return held


def read_variants(root, bins, errs, pins):
    """README C.27 (W6-C3 round 4, review H3): id -> ({NAME: {int}}, closes) for every VARIANT bin."""
    t = read_table(os.path.join(root, VARIANTS_PATH), VARIANTS_HEADER, 4, "variants", errs)
    pins.add("variants", VARIANTS_PATH, t.sha, t.sha == VARIANTS_SHA256)
    if t.sha is not None and t.sha != VARIANTS_SHA256:
        errs.add("variants", t.path, 0, "sha256 %s differs from the pinned %s" % (t.sha, VARIANTS_SHA256))
    out, seen = {}, set()
    for ln, (i, build, closes, _src) in t.rows:
        p = []
        if bins is not None and bins.kind.get(i) != "VARIANT":
            p.append("%s is not a VARIANT bin of bins.tsv" % show(i))
        if i in seen:
            p.append("id %s twice" % i)
        seen.add(i)
        if closes not in VARIANT_CLOSES:
            p.append("closes %s is not rtl, model-only or none" % show(closes))
        cond = {}
        if (build == "-") != (closes == "none"):
            p.append("build - goes with closes none, and only with it")
        elif build != "-":
            for part in build.split(","):
                name, eq, vals = part.partition("=")
                vs = vals.split("|")
                if name not in BUILD_NAMES or not eq or name in cond or any(not is_int(v) for v in vs):
                    p.append("build %s is not NAME=VALUE[|VALUE],... with isa 1.10 names (each once) and ints"
                             % show(build))
                    break
                cond[name] = set(int(v) for v in vs)
        if p:
            errs.add("variants", t.path, ln, "; ".join(p))
        else:
            out[i] = (cond, closes)
    if bins is not None and t.sha is not None:
        for i in sorted(x for x, k in bins.kind.items() if k == "VARIANT" and x not in seen):
            errs.add("variants", t.path, 0, "VARIANT bin %s has no row" % i)
    return out


def variant_counts(vr, h):
    """README C.27: does a hit of a VARIANT bin with row vr count from a file with header h (official reports)?"""
    if vr is None:
        return False
    cond, closes = vr
    if closes != {"lockstep": "rtl", "model-only": "model-only"}.get(h.source):
        return False
    b = dict(h.build)
    return all(is_int(b.get(n, "")) and int(b[n]) in vs for n, vs in cond.items())


def versions_images(root):
    """README C.21 and C.23 round 4 (ruling W6-64 X1): the image IDs of env/versions.env, or (None, why)."""
    p, why = inside(root, VERSIONS_PATH)
    if p is None:
        return None, why
    ls = read_lines(p)
    dup = env_duplicate_problem(ls)
    if dup:
        return None, dup
    ids = set(m.group(1) for m in (IMAGE_ID_RE.fullmatch(x) for x in ls) if m)
    if not ids:
        return None, "%s has no line PROTOEMU_<NAME>_IMAGE_ID=sha256:<64 hex>" % VERSIONS_PATH
    return ids, None


def env_duplicate_problem(ls):
    """README C.21 and C.23 round 8 (role 丁's I07): env/versions.env holds no key twice (a shell keeps the later line,
    the pinned KEY=value line could be overridden)."""
    seen = {}
    for n, x in enumerate(ls):
        m = ENV_KEY_RE.match(x)
        if m is None:
            continue
        if m.group(1) in seen:
            return "%s holds the key %s twice (lines %d and %d)" % (VERSIONS_PATH, m.group(1), seen[m.group(1)], n + 1)
        seen[m.group(1)] = n + 1
    return None


def bm_anchor(root, rel, lines, staged, after):
    """README C.21 and C.23 round 4 (review H2, ruling W6-64 X1): rel (docs/plans/<P>/raw/<name>) is the raw output of a
    build-machine run as its package's wrapper keeps it: exactly one line `# staged commit <staged>`; exactly one line
    of docs/plans/<P>/bm-runs.txt has the word raw/<name>, and it has the words rc=0 and staged=<staged>; after line
    `after`, exactly one line `bm-run: container rc=0 ...` whose image is an image ID of env/versions.env."""
    m = CALIB_RAW_RE.fullmatch(rel)
    if m is None:
        return ["%s is not docs/plans/<package>/raw/<name> (the raw output of a build-machine run)" % show(rel)]
    out = []
    st = [n + 1 for n, x in enumerate(lines) if x.startswith(STAGED_PREFIX)]
    if len(st) != 1 or lines[st[0] - 1] != STAGED_PREFIX + staged:
        out.append("%s has not exactly one line '%s%s' (staged commit lines: %s)" % (show(rel), STAGED_PREFIX, staged,
                                                                                    st[:5]))
    bm_rel = "docs/plans/%s/bm-runs.txt" % m.group(1)
    bm, why = inside(root, bm_rel)
    if bm is None:
        out.append("the run record " + why)
    else:
        recs = [x.split() for x in read_lines(bm) if "raw/" + m.group(2) in x.split()]
        if len(recs) != 1:
            out.append("%s has %d lines with the word raw/%s, not 1" % (bm_rel, len(recs), m.group(2)))
        elif "rc=0" not in recs[0] or "staged=" + staged not in recs[0]:
            out.append("the %s line of raw/%s lacks the word rc=0 or the word staged=%s" % (bm_rel, m.group(2), staged))
    bms = [n + 1 for n, x in enumerate(lines) if x.startswith("bm-run: container rc=")]
    bm_m = BMRUN_RE.fullmatch(lines[bms[0] - 1]) if len(bms) == 1 else None
    if bm_m is None or bms[0] <= after:
        out.append("%s has not exactly one line 'bm-run: container rc=0 lock_wait_s=N wall_s=N image=sha256:<64 hex> "
                   "name=NAME' after line %d (bm-run lines: %s)" % (show(rel), after, bms[:5]))
    else:
        imgs, why = versions_images(root)
        if imgs is None:
            out.append(why)
        elif bm_m.group(3) not in imgs:
            out.append("the bm-run line's image %s is not an image ID of %s" % (bm_m.group(3), VERSIONS_PATH))
        out.extend(pinned_image_problems(root, bm_m.group(3)))
    return out


def pinned_image_problems(root, image):
    """README C.21 and C.23 round 5 (role 丁's R3-G3): the image is one the tool pins (BM_IMAGES), and env/versions.env
    under --root has that KEY=value line, so a key added under --root admits nothing."""
    keys = [k for k, v in BM_IMAGES if v == image]
    if not keys:
        return ["the bm-run line's image %s is not an image the tool pins (%s)" % (
            image, ", ".join("%s=%s..." % (k, v[:19]) for k, v in BM_IMAGES))]
    p, why = inside(root, VERSIONS_PATH)
    if p is None:
        return ["the bm-run line's image: " + why]
    want = "%s=%s" % (keys[0], image)
    ls = read_lines(p)
    dup = env_duplicate_problem(ls)  # README C.21 and C.23 round 8 (I07)
    if dup:
        return ["the bm-run line's image %s: %s" % (image, dup)]
    if want not in ls:
        return ["the bm-run line's image %s: %s under --root has no line %s" % (image, VERSIONS_PATH, want)]
    return []


def read_calibration(root, tool_sha, errs):
    """README C.23 (round 3, G2): the CALIBRATION cell (raw:result_line) or None. Every row is checked for the form
    of its fields; only a row of this tool's sha256 has its files read (rows of another tool are otherwise ignored)."""
    t = read_table(os.path.join(root, CALIB_PATH), CALIB_HEADER, 7, "calibration", errs, missing_ok=True)
    found = None
    for ln, (s, date, raw, rsha, staged, tl, rl) in t.rows:
        p = []
        if HEX40_RE.fullmatch(staged) is None:  # README C.23 round 4 (ruling W6-64 X1)
            p.append("staged %s is not the 40 lower-case hex digits of the staged commit" % show(staged))
        if SHA_RE.fullmatch(s) is None:
            p.append("tool_sha256 %s is not 64 lower-case hex digits" % show(s))
        if not calendar_date(date):
            p.append("date %s is not a calendar date" % show(date))
        if raw.startswith("/") or any(c in (".", "..") for c in raw.split("/")):
            p.append("raw %s is not relative to --root without . or .. components (no path may lead outside "
                     "--root)" % show(raw))
        elif CALIB_RAW_RE.fullmatch(raw) is None:
            p.append("raw %s is not docs/plans/<package>/raw/<name>" % show(raw))
        if SHA_RE.fullmatch(rsha) is None:
            p.append("raw_sha256 %s is not 64 lower-case hex digits" % show(rsha))
        if not is_int(tl) or not is_int(rl) or not 1 <= int(tl) < int(rl):
            p.append("tool_line %s and result_line %s are not ints with 1 <= tool_line < result_line (the R6 TOOL "
                     "line before the R6 RESULT line)" % (show(tl), show(rl)))
        if not p and s == tool_sha:
            p.extend(calibration_anchor(root, raw, rsha, int(tl), int(rl), tool_sha, staged))
            if not p and found is None:
                found = "%s:%s" % (raw, rl)
        if p:
            errs.add("calibration", t.path, ln, "; ".join(p))
    return found


def calibration_anchor(root, raw, rsha, tl, rl, tool_sha, staged):
    """README C.23 round 3 (G2): the raw output of the build-machine R6 run that a calibration row quotes; round 4
    (ruling W6-64 X1, review M5): its anchor (bm_anchor) names the staged commit, and the R6 lines of one part."""
    rp, why = inside(root, raw)
    if rp is None:
        return ["raw " + why]
    with open(rp, "rb") as f:
        data = f.read()
    if sha256_hex(data) != rsha:
        return ["raw %s: sha256 %s differs from the row's raw_sha256 %s" % (show(raw), sha256_hex(data), rsha)]
    lines = split_lines(data, "ascii")
    out = bm_anchor(root, raw, lines, staged, rl)

    def part(x):
        pm = PART_PREFIX_RE.match(x)
        return (pm.group(0), x[pm.end():]) if pm else ("", x)

    def bare(x):
        return part(x)[1]
    want = "R6 TOOL sha256=" + tool_sha
    if tl > len(lines) or bare(lines[tl - 1]) != want:
        out.append("line %d of %s is not %s (after an optional 'PART| ')" % (tl, show(raw), show(want, 90)))
    if rl > len(lines) or bare(lines[rl - 1]) != "R6 RESULT PASS":
        out.append("line %d of %s is not 'R6 RESULT PASS' (after an optional 'PART| ')" % (rl, show(raw)))
    def r6(x):
        """README C.23 round 5 (R3-G1, R3-G2): the text after the part prefix and any characters that are not letters or
        digits, upper-cased, to find R6 RESULT and R6 TOOL lines that are indented or in another case"""
        return re.sub(r"^[^A-Za-z0-9]*", "", bare(x)).upper()
    res = [n + 1 for n, x in enumerate(lines) if bare(x).startswith("R6 RESULT ") or r6(x).startswith("R6 RESULT ")]
    if res != [rl]:
        out.append("the R6 RESULT lines of %s are lines %s, not line %d alone" % (show(raw), res[:5], rl))
    # README C.23 round 4 (review M5): one TOOL line; the TOOL and RESULT lines of one part; between them, in that
    # part, one `R6 CHECK <c> red=OK green=OK` per check and one SUMMARY line with every check red and green
    tools = [n + 1 for n, x in enumerate(lines) if bare(x).startswith("R6 TOOL sha256=") or
             r6(x).startswith("R6 TOOL SHA256=")]
    if tools != [tl]:
        out.append("the R6 TOOL sha256= lines of %s are lines %s, not line %d alone" % (show(raw), tools[:5], tl))
    if tl < rl <= len(lines):
        pre = part(lines[tl - 1])[0]
        if part(lines[rl - 1])[0] != pre:
            out.append("the R6 TOOL line %d and the R6 RESULT line %d have different part prefixes %s and %s" % (
                tl, rl, show(pre), show(part(lines[rl - 1])[0])))
        mid = [part(x)[1] for x in lines[tl:rl - 1] if part(x)[0] == pre]
        checks = sorted(x for x in mid if x.startswith("R6 CHECK "))
        if checks != sorted("R6 CHECK %s red=OK green=OK" % c for c in R6_CHECKS):
            out.append("the R6 CHECK lines between lines %d and %d (prefix %s) are not one 'R6 CHECK <c> red=OK "
                       "green=OK' for each of %s: %s" % (tl, rl, show(pre), " ".join(R6_CHECKS),
                                                       show(" | ".join(checks), 160)))
        sums = [x for x in mid if x.startswith("R6 SUMMARY ")]
        if len(sums) != 1 or not sums[0].startswith(R6_SUMMARY):
            out.append("between lines %d and %d (prefix %s) there is not one line '%s...': %s" % (
                tl, rl, show(pre), R6_SUMMARY, show(" | ".join(sums) or "(none)", 160)))
        # README C.23 round 6 (review-r5 Q4): between them, a line that names R6 CHECK or R6 SUMMARY (any case, after
        # any text) is one of the lines above: the TOOL line's prefix, then the words at the start, in upper case
        stray = [tl + 1 + n for n, x in enumerate(lines[tl:rl - 1]) if R6_CS_RE.search(x) and not (
            part(x)[0] == pre and (part(x)[1].startswith("R6 CHECK ") or part(x)[1].startswith("R6 SUMMARY ")))]
        if stray:
            out.append("lines %s between lines %d and %d name R6 CHECK or R6 SUMMARY but are not such a line under "
                       "the prefix %s (indented, another case or prefix, or after other text)" % (stray[:5], tl, rl,
                                                                                                    show(pre)))
    if rl <= len(lines):
        # README C.23 round 8 (role 丁's G-R12): after the RESULT line, no line with a part prefix (or, when the RESULT
        # line has none, no line at all) whose text after it and any characters that are not letters or digits starts
        # with the word R6 (any case): a later `R6| R6 CHECK b red=NOT-RED ...` would contradict the run
        pre = part(lines[rl - 1])[0]
        late = [rl + 1 + n for n, x in enumerate(lines[rl:]) if (part(x)[0] or pre == "") and R6_WORD_RE.match(
            part(x)[1])]
        if late:
            out.append("lines %s after the R6 RESULT line %d are R6 lines under a part prefix (C.23 round 8)" % (
                late[:5], rl))
        # README C.23 round 9 (review-r8 F-3; blind R26, R28, R29): after the RESULT line, no line names R6 CHECK or R6
        # RESULT under any prefix or none (`R6|\tR6 CHECK`, `R6 | R6 CHECK`, `R6|R6 CHECK`, an indented prefix, an
        # unprefixed line, a word before it); the M5 lines all come before the RESULT line
        late = [rl + 1 + n for n, x in enumerate(lines[rl:]) if R6_CR_RE.search(x)]
        if late:
            out.append("lines %s after the R6 RESULT line %d name R6 CHECK or R6 RESULT (R6, characters that are not "
                       "letters or digits, the word; any case, anywhere in the line, under any prefix or none; C.23 "
                       "round 9)" % (late[:5], rl))
    # README C.23 round 9: line result_line is the only line of the raw that names R6 RESULT in any spelling
    res = [n + 1 for n, x in enumerate(lines) if n + 1 != rl and R6_RESULT_ANY_RE.search(x)]
    if res:
        out.append("lines %s other than line %d name R6 RESULT (R6, characters that are not letters or digits, RESULT; "
                   "any case, anywhere in the line; C.23 round 9)" % (res[:5], rl))
    return out


class Manifest:
    def __init__(self, path):
        self.path = path
        self.sha = None
        self.model = self.rtl = None
        self.sides = []
        self.build = {}
        self.pins = {}       # name -> (path, sha256, line)
        self.vmo = set()     # variant-model-only ids
        self.vmo_ln = {}     # id -> its line (README C.27 round 4)
        self.runs = {}       # id -> dict
        self.run_order = []


def read_manifest(path, bins_kind, errs):
    """README C.16: format checks of the manifest (check manifest)."""
    m = Manifest(path)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        errs.add("read", path, 0, "manifest cannot be read: %s" % e.strerror)
        return None
    m.sha = sha256_hex(data)

    def bad(ln, d):
        errs.add("manifest", path, ln, d)

    b = first_bad_byte(data, allow_high=False)
    if b >= 0:
        bad(data.count(b"\n", 0, b) + 1, "byte 0x%02X is not allowed" % data[b])
    if data and not data.endswith(b"\n"):
        bad(data.count(b"\n") + 1, "the last line has no LF")
    lines = split_lines(data, "ascii")
    if not lines or lines[0] != MANIFEST_MAGIC:
        bad(1, "line 1 is not %s" % show(MANIFEST_MAGIC))
    once = {}
    in_runs = False
    for idx in range(1, len(lines)):
        ln = idx + 1
        line = lines[idx]
        f = line.split("\t")
        if line == "" or any(x == "" for x in f):
            bad(ln, "empty line or empty field")
            continue
        k = f[0]
        if k != "run" and in_runs:
            bad(ln, "header line %s after a run line" % show(k))
            continue
        if k in ("model", "rtl", "sides"):
            if k in once:
                bad(ln, "%s given twice" % k)
                continue
            once[k] = ln
            if len(f) != 2:
                bad(ln, "%s needs one value" % k)
            elif k in ("model", "rtl"):
                if HEX40_RE.fullmatch(f[1]) is None:
                    bad(ln, "%s %s is not 40 lower-case hex digits" % (k, show(f[1])))
                else:
                    setattr(m, k, f[1])
            else:
                ss = f[1].split(",")
                if any(s not in V2_SIDES for s in ss) or len(set(ss)) != len(ss):
                    bad(ln, "sides %s: each must be cyclesim or verilator, none twice" % show(f[1]))
                elif sorted(ss) != sorted(V2_SIDES):  # README C.16 round 2 (ruling W6-42 (4), design v1:226)
                    bad(ln, "sides %s: an official run set runs on both sides, cyclesim and verilator" % show(f[1]))
                    m.sides = ss
                else:
                    m.sides = ss
        elif k == "build":
            if len(f) != 3 or f[1] not in BUILD_NAMES or not is_int(f[2]) or f[1] in m.build:
                bad(ln, "build line is not NAME VALUE with an isa 1.10 name (once) and an int")
            else:
                m.build[f[1]] = f[2]
        elif k == "pin":
            if len(f) != 4 or f[1] not in PIN_NAMES or f[1] in m.pins or SHA_RE.fullmatch(f[3]) is None:
                bad(ln, "pin line is not NAME PATH SHA256 with NAME cases, reviewed, changes, hifdiff or receipts "
                        "(once)")
            else:
                m.pins[f[1]] = (f[2], f[3], ln)
        elif k == "variant-model-only":
            if len(f) != 2 or (bins_kind is not None and bins_kind.get(f[1]) != "VARIANT") or f[1] in m.vmo:
                bad(ln, "variant-model-only needs one VARIANT id (once)")
            else:
                m.vmo.add(f[1])
                m.vmo_ln[f[1]] = ln
        elif k == "run":
            in_runs = True
            if len(f) != 10:
                bad(ln, "run line needs 10 fields")
                continue
            _, rid, src, cov, csha, raw, rsha, rl, md5, side = f
            p = []
            if RUN_RE.fullmatch(rid) is None:
                p.append("run id %s" % show(rid))
            if src not in SOURCES:
                p.append("source %s" % show(src))
            if SHA_RE.fullmatch(csha) is None or SHA_RE.fullmatch(rsha) is None:
                p.append("a sha256 is not 64 lower-case hex digits")
            if not is_int(rl) or int(rl) < 1:
                p.append("RESULT_LINE %s" % show(rl))
            if MD5_RE.fullmatch(md5) is None:
                p.append("md5 %s" % show(md5))
            if src == "lockstep" and side not in V2_SIDES:
                p.append("side %s of a lockstep run is not cyclesim or verilator" % show(side))
            if src == "model-only" and side != "-":
                p.append("side of a model-only run is not -")
            if src == "rtl-sim":
                p.append("rtl-sim runs are not part of an official report until their raw form is fixed (W7-W8, "
                         "README C.16)")
            if rid in m.runs:
                p.append("run id %s twice" % rid)
            if p:
                bad(ln, "; ".join(p))
                continue
            m.runs[rid] = {"id": rid, "source": src, "cov": cov, "cov_sha": csha, "raw": raw, "raw_sha": rsha,
                           "line": int(rl), "md5": md5, "side": side, "ln": ln}
            m.run_order.append(rid)
        else:
            bad(ln, "unknown line %s" % show(k))
    for k in ("model", "rtl", "sides"):
        if k not in once:
            bad(0, "no %s line" % k)
    if len(m.build) != len(BUILD_NAMES):
        bad(0, "the RTL build has %d of the 7 build lines" % len(m.build))
    elif {k: build_value(v) for k, v in m.build.items()} != RTL_BUILD:  # README C.16 round 5 (review-r2 R2-M2)
        bad(0, "the build %s is not the RTL build of tools/lockstep/README.md H.2 (%s); another build needs an owner "
               "ruling" % (",".join("%s=%s" % (k, m.build[k]) for k in BUILD_NAMES if k in m.build),
                           ",".join("%s=%d" % (k, RTL_BUILD[k]) for k in BUILD_NAMES)))
    for k in ("cases", "reviewed", "changes"):
        if k not in m.pins:
            bad(0, "no pin line for %s" % k)
    return m


LOCKSTEP_RESULT = (("RESULT 0 mismatches (", "PASS"), ("RESULT MODEL-ONLY from ", "PASS"), ("RESULT MISMATCH", "FAIL"),
                   ("RESULT ERROR", "ERROR"), ("RESULT INVALID", "INVALID"))
MODELONLY_RESULT = (("RESULT PASS (", "PASS"), ("RESULT ERROR: ", "ERROR"))


def raw_kv(line):
    """The key=value words of a raw output's header line."""
    return dict(x.split("=", 1) for x in line.split(" ")[1:] if "=" in x)


RTL_SIDE_RE = re.compile(r" rtl=([A-Za-z0-9-]+)(\([^()]*\))?(?= |$)")


def rtl_side(line):
    """README C.16 (corrected 2026-12-02): the side word of a lockstep header's rtl= value, written rtl=<side> or
    rtl=<side>(<note>) (lockstep.ml side_note); None if the line has no such value."""
    m = RTL_SIDE_RE.search(line)
    return None if m is None else m.group(1)


def check_raw(cf, row, lines, m, bad):
    """README C.16: the raw output of one row; sets row["pair"] and, for a pair row, row["inputs"]."""
    h = cf.h
    k = row["line"]
    if h.source == "lockstep" and 1 <= k <= len(lines) and lines[k - 1].startswith("RUN038 RESULT "):
        # README C.16 round 2: a pair row (the RUN-038 pair file, pred README P.7.3)
        row["pair"] = True
        results = [n + 1 for n, l in enumerate(lines) if l.startswith("RUN038 RESULT ")]
        if results != [k]:
            bad("the raw output's RUN038 RESULT lines are %s, the manifest says %d" % (results[:5], k))
        if re.fullmatch(r"RUN038 RESULT HIT( .*)?", lines[k - 1]) is None:
            bad("line %d %s is not a RUN038 RESULT HIT line" % (k, show(lines[k - 1])))
        if h.verdict != "PASS":
            bad("a pair file says verdict %s, not PASS" % h.verdict)
        inputs = {}
        for ab in ("A", "B"):
            heads = [l for l in lines[:k - 1] if l.startswith("RUN038 INPUT %s " % ab)]
            if len(heads) != 1:
                bad("%d RUN038 INPUT %s lines before the RESULT line, not 1" % (len(heads), ab))
                continue
            kv = raw_kv(heads[0][len("RUN038"):])
            if "run" not in kv or MD5_RE.fullmatch(kv.get("md5", "")) is None:
                bad("RUN038 INPUT %s %s names no run= and md5=" % (ab, show(heads[0])))
                continue
            inputs[ab] = (kv["run"], kv["md5"])
        row["inputs"] = inputs
        check_pair_counts(h, row, lines[:k - 1], bad)
        if "B" in inputs and inputs["B"][1] != row["md5"]:
            bad("the pair row's MD5 %s is not its input B's %s" % (row["md5"], inputs["B"][1]))
        if row["side"] not in m.sides:
            bad("side %s is not one of the manifest's sides %s" % (row["side"], ",".join(m.sides)))
        return
    row["pair"] = False
    results = [n + 1 for n, l in enumerate(lines) if l.startswith("RESULT ")]
    if results != [k]:
        bad("the raw output's RESULT lines are %s, the manifest says %d" % (results[:5], k))
        return
    res = lines[k - 1]
    forms = LOCKSTEP_RESULT if h.source == "lockstep" else MODELONLY_RESULT
    rv = next((v for pre, v in forms if res.startswith(pre)), None)
    if rv is None:
        bad("line %d %s is not a %s RESULT line" % (k, show(res), h.source))
    elif rv != h.verdict:
        bad("RESULT line %s goes with verdict %s, the file says %s" % (show(res), rv, h.verdict))
    # README C.16 (corrected 2026-12-02): the lockstep header is the H.7 line `LOCKSTEP run=...` (lockstep.exe also
    # prints `LOCKSTEP source ...` lines); its rtl= value is <side> or <side>(<note>)
    tag = "LOCKSTEP run=" if h.source == "lockstep" else "MODEL-ONLY-RUN "
    heads = [l for l in lines[:k - 1] if l.startswith(tag)]
    if len(heads) != 1:
        bad("%d %s... lines before the RESULT line, not 1" % (len(heads), tag))
        return
    kv = raw_kv(heads[0])
    hb = header_build_problem(h, heads[0])  # README C.16 round 5 (review-r2 R2-M2, G1)
    if hb:
        bad(hb)
    if kv.get("md5") != row["md5"]:
        bad("the raw output's md5 %s is not the manifest's %s" % (show(kv.get("md5")), row["md5"]))
    # README C.16 round 3 (G1): the file's cycles are the raw output's rows=
    if not is_int(kv.get("rows", "")) or int(kv["rows"]) != h.cycles:
        bad("the file's cycles %s is not the raw output's rows=%s" % (h.cycles, show(kv.get("rows"))))
    if h.source == "lockstep":
        side = rtl_side(heads[0])
        if side != row["side"]:
            bad("the raw output's rtl= side %s is not the manifest's side %s" % (show(side), row["side"]))
        # README C.16 round 4 (review M1): the side's note names the good design, and the run injects no fault
        sm = RTL_SIDE_RE.search(heads[0])
        note = sm.group(2) if sm else None
        if note is not None and not ((side == "cyclesim" and note == "(standin good)") or
                                     (side == "verilator" and VL_NOTE_RE.fullmatch(note))):
            bad("the raw output's rtl= note %s is not (standin good) on cyclesim or (design <label>, x-initial "
                "zero|seed <n>) on verilator" % show(note))
        fl = [x for x in heads[0].split(" ") if x.startswith("faults=")]
        if fl != ["faults=none"]:
            bad("the raw output's header has the faults words %s, not faults=none once" % show(" ".join(fl) or "(none)"))
        if row["side"] not in m.sides:
            bad("side %s is not one of the manifest's sides %s" % (row["side"], ",".join(m.sides)))
        if rv is not None:
            check_lockstep_counts(h, lines[:k - 1], res, rv, kv, bad)
    elif rv == "PASS":
        mo = re.fullmatch(r"RESULT PASS \((0|[1-9][0-9]*) rows\)", res)
        if mo is None or mo.group(1) != kv.get("rows"):
            bad("RESULT line %s does not name the raw output's rows=%s" % (show(res), show(kv.get("rows"))))


def build_value(v):
    """H.2: a build value, decimal or 0x/0b; None if it is neither."""
    m = re.fullmatch(r"(0|[1-9][0-9]*)|0[xX]([0-9A-Fa-f]+)|0[bB]([01]+)", v or "")
    if m is None:
        return None
    return int(m.group(1)) if m.group(1) is not None else int(m.group(2), 16) if m.group(2) is not None else int(
        m.group(3), 2)


def header_build_problem(h, head):
    """README C.16 round 5 (review-r2 R2-M2, G1): the raw header's build equals the file's build lines. Lockstep
    (H.7): the words from `build=` on, `build=<name>=<v>` then `<name>=<v>` words; model-only (diagrun.exe): one word
    `build=<name>=<v>,...`. Names lower case, each of the file's names once and no other, values equal as ints."""
    words = head.split(" ")
    bw = [n for n, w in enumerate(words) if w.startswith("build=")]
    if len(bw) != 1:
        return "the raw header has %d build= words, not 1" % len(bw)
    first = words[bw[0]][len("build="):]
    if h.source == "lockstep":
        # round 6 (review-r5 F4): the 6 words right after build= are the other build words (H.7)
        parts = [first] + words[bw[0] + 1:bw[0] + len(BUILD_NAMES)]
        mine = range(bw[0], bw[0] + len(BUILD_NAMES))
    else:
        parts = first.split(",")
        mine = range(bw[0], bw[0] + 1)
    # README C.16 round 6 (review-r5 F4): "no other name occurs": no other word of the header has a build name (case
    # ignored) before its `=`
    stray = [w for n, w in enumerate(words) if n not in mine and w.split("=", 1)[0].upper() in BUILD_NAMES]
    if stray:
        return "the raw header has build name words outside its build words: %s" % show(" ".join(stray), 120)
    got = {}
    for x in parts:
        k, eq, v = x.partition("=")
        if not eq or k.upper() not in BUILD_NAMES or k != k.lower() or k.upper() in got or build_value(v) is None:
            return "the raw header's build %s is not <name>=<value> words of the 7 build names, each once" % show(
                " ".join(parts), 120)
        got[k.upper()] = build_value(v)
    want = {k: build_value(v) for k, v in h.build}
    if got != want:
        return "the raw header's build %s is not the file's build lines %s" % (
            show(",".join("%s=%s" % kv for kv in sorted(got.items())), 120),
            show(",".join("%s=%s" % kv for kv in sorted(want.items())), 120))
    return None


def count_kv(line, names):
    """The int values of names in a COUNTS line (None for a value that is missing or not an int)."""
    kv = raw_kv(line)
    return {n: int(kv[n]) if is_int(kv.get(n, "")) else None for n in names}


def check_lockstep_counts(h, before, res, rv, head, bad):
    """README C.16 round 3 (G1): the H.7 COUNTS line binds the file's compared and mismatches, and the raw output is
    consistent with itself (its RESULT line, its COUNTS line, its mismatch block, its rows=)."""
    counts = [x for x in before if x.startswith("COUNTS ")]
    if len(counts) != 1:
        bad("%d COUNTS lines before the RESULT line, not 1 (H.7)" % len(counts))
        return
    c = count_kv(counts[0], ("compared_cycles", "model_only_cycles", "mismatch_cycles"))
    if None in c.values():
        bad("COUNTS line %s lacks an int compared_cycles, model_only_cycles or mismatch_cycles" % show(counts[0]))
        return
    n, mo, x = c["compared_cycles"], c["model_only_cycles"], c["mismatch_cycles"]
    if h.compared != n:
        bad("the file's compared %s is not the raw output's compared_cycles=%d" % (h.compared, n))
    if h.mismatches != x:
        bad("the file's mismatches %s is not the raw output's mismatch_cycles=%d" % (h.mismatches, x))
    rows = int(head["rows"]) if is_int(head.get("rows", "")) else None
    if rows is not None and n + mo > rows:
        bad("compared_cycles=%d + model_only_cycles=%d exceed the raw output's rows=%d" % (n, mo, rows))
    if res.startswith("RESULT 0 mismatches ("):
        r = re.match(r"RESULT 0 mismatches \((0|[1-9][0-9]*) cycles, ", res)
        if r is None or int(r.group(1)) != n or x != 0 or mo != 0:
            bad("RESULT line %s goes with compared_cycles=N, mismatch_cycles=0 and model_only_cycles=0; the COUNTS "
                "line says compared_cycles=%d mismatch_cycles=%d model_only_cycles=%d" % (show(res), n, x, mo))
    elif res.startswith("RESULT MODEL-ONLY from "):
        r = re.search(r"; (0|[1-9][0-9]*) cycles compared, (0|[1-9][0-9]*) model-only$", res)
        if r is None or int(r.group(1)) != n or int(r.group(2)) != mo or x != 0 or mo < 1:
            bad("RESULT line %s goes with compared_cycles=N, model_only_cycles=M >= 1 and mismatch_cycles=0; the "
                "COUNTS line says compared_cycles=%d model_only_cycles=%d mismatch_cycles=%d" % (show(res), n, mo, x))
    elif res.startswith("RESULT MISMATCH"):
        r = re.fullmatch(r"RESULT MISMATCH \(first at row [0-9]+, cycle [0-9]+; (0|[1-9][0-9]*) mismatching cycles "
                         r"of (0|[1-9][0-9]*) compared\)", res)
        if r is None or int(r.group(1)) != x or int(r.group(2)) != n or x < 1:
            bad("RESULT line %s goes with mismatch_cycles=X >= 1 and compared_cycles=N; the COUNTS line says "
                "mismatch_cycles=%d compared_cycles=%d" % (show(res), x, n))
    if rv == "PASS":
        blk = [y for y in before if y.lstrip().startswith("FIRST-MISMATCH ") or y.lstrip().startswith("MISMATCH row=")]
        if blk:
            bad("a passing RESULT line, but the raw output has a FIRST-MISMATCH or MISMATCH line: %s" % show(blk[0]))


def check_pair_counts(h, row, before, bad):
    """README C.16 round 3 (G1): a pair file's counts are the RUN038 COUNTS line's rows; the five premises of P.7.3
    are OK; each RUN038 INPUT line names a passing run of those rows (row["input_kv"], checked against the input's
    file in check_manifest_runs)."""
    counts = [x for x in before if x.startswith("RUN038 COUNTS ")]
    n = None
    if len(counts) != 1:
        bad("%d RUN038 COUNTS lines before the RESULT line, not 1" % len(counts))
    else:
        n = count_kv(counts[0][len("RUN038"):], ("rows",))["rows"]
        if n is None or h.cycles != n or h.compared != n or h.mismatches != 0:
            bad("the pair file's cycles %s, compared %s and mismatches %s are not the RUN038 COUNTS rows=%s, rows=%s "
                "and 0" % (h.cycles, h.compared, h.mismatches, n, n))
    prem = {}
    for x in before:
        if x.startswith("RUN038 PREMISE "):
            w = x.split(" ")
            prem.setdefault(w[2] if len(w) > 2 else "", []).append(w[3] if len(w) > 3 else "")
    for name in RUN038_PREMISES:
        if prem.get(name) != ["OK"]:
            bad("RUN038 PREMISE %s: %s, not one line saying OK" % (name, show(" ".join(prem.get(name, [])) or
                                                                         "no line")))
    extra = sorted(set(prem) - set(RUN038_PREMISES))
    if extra:
        bad("RUN038 PREMISE lines of unknown premises %s" % show(",".join(extra)))
    row["input_kv"] = {}
    for ab in ("A", "B"):
        heads = [x for x in before if x.startswith("RUN038 INPUT %s " % ab)]
        if len(heads) != 1:
            continue
        kv = raw_kv(heads[0][len("RUN038"):])
        row["input_kv"][ab] = kv
        if n is not None and (kv.get("rows") != str(n) or kv.get("verdict") != "PASS" or kv.get("mismatches") != "0"
                              or kv.get("compared") != str(n)):
            bad("RUN038 INPUT %s %s does not say rows=%d verdict=PASS mismatches=0 compared=%d" % (
                ab, show(heads[0], 160), n, n))


def pred_files(root):
    """README C.16 round 2: pred/<name> -> sha256 for every .ml and .mli file directly in --root/tools/coverage/pred."""
    d = os.path.join(root, PRED_DIR)
    out = {}
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for n in names:
        p = os.path.join(d, n)
        if (n.endswith(".ml") or n.endswith(".mli")) and os.path.isfile(p):
            with open(p, "rb") as f:
                out["pred/" + n] = sha256_hex(f.read())
    return out


def check_manifest_runs(m, root, cfs, errs):
    """README C.16: every coverage file against its run line and raw output (check manifest), and check pins."""
    by_run = {}
    for cf in cfs:
        if cf.h.run is not None and not cf.format_bad:
            by_run.setdefault(cf.h.run, []).append(cf)
    for rid in m.run_order:
        if rid not in by_run:
            errs.add("manifest", m.path, m.runs[rid]["ln"], "run %s: its coverage file is not in the run set" % rid)
    preds = pred_files(root)
    checked = []
    for cf in cfs:
        h = cf.h
        if h.run is None or cf.format_bad:
            continue
        row = m.runs.get(h.run)
        if row is None:
            errs.add("manifest", cf.path, 0, "run %s has no run line in the manifest" % h.run)
            continue

        def bad(d, cf=cf):
            errs.add("manifest", cf.path, 0, "run %s: %s" % (cf.h.run, d))

        cp, why = inside(root, row["cov"])  # README C.4 round 3 (D1)
        try:
            same = cp is not None and os.path.samefile(cp, cf.path)
        except OSError:
            same = False
        if cp is None:
            bad("the manifest's COV " + why)
        elif not same:
            bad("the manifest's COV %s is not this file" % show(row["cov"]))
        if row["cov_sha"] != cf.sha:
            bad("sha256 %s differs from the manifest's %s" % (cf.sha, row["cov_sha"]))
        if row["source"] != h.source:
            bad("source %s differs from the manifest's %s" % (h.source, row["source"]))
        rp, why = inside(root, row["raw"])  # README C.4 round 3 (D1)
        if rp is None:
            bad("raw output " + why)
        else:
            with open(rp, "rb") as fh:
                rdata = fh.read()
            if sha256_hex(rdata) != row["raw_sha"]:
                bad("raw output sha256 %s differs from the manifest's %s" % (sha256_hex(rdata), row["raw_sha"]))
            check_raw(cf, row, split_lines(rdata, "ascii"), m, bad)
        row["cf"] = cf
        checked.append((cf, row, bad))
        if h.stimulus is None or not h.stimulus.endswith("md5:" + row["md5"]):
            bad("stimulus %s does not end with md5:%s" % (show(h.stimulus), row["md5"]))
        # check pins (review section 3 7, 12)
        if h.source in ("lockstep", "model-only") and h.model != m.model:
            errs.add("pins", cf.path, 0, "model %s is not the manifest's %s" % (show(h.model), m.model))
        if h.source == "lockstep":
            if h.design not in ("hw@%s" % m.rtl, m.rtl):
                errs.add("pins", cf.path, 0, "design %s is not hw@%s" % (show(h.design), m.rtl))
            if dict(h.build) != m.build or len(h.build) != len(BUILD_NAMES):
                errs.add("pins", cf.path, 0, "build %s is not the manifest's RTL build" % show(
                    ",".join("%s=%s" % b for b in h.build), 120))
        # README C.16 round 2: the predicates the run was written with are the files under --root
        if h.source in ("lockstep", "model-only") and not row.get("pair") and h.preds != preds:
            diff = sorted(set(k for k in set(h.preds) | set(preds) if h.preds.get(k) != preds.get(k)))
            errs.add("pins", cf.path, 0, "pred lines differ from the files under --root/%s for %s" % (
                PRED_DIR, show(",".join(diff) or "(no pred lines)", 160)))
    # README C.16 round 2: pair inputs; one run per stimulus and side; both sides; one raw output per row
    for cf, row, bad in checked:
        for ab, (rid, md5) in sorted(row.get("inputs", {}).items()):
            x = m.runs.get(rid)
            if x is None or x.get("pair") or x["source"] != "lockstep" or x["side"] != row["side"] or x["md5"] != md5:
                bad("RUN038 INPUT %s run=%s md5=%s is not a lockstep run row of side %s with that MD5" % (
                    ab, rid, md5, row["side"]))
            elif x.get("cf") is not None:
                # README C.16 round 3 (G1): the INPUT line's counts are those of its run's file
                xh, kv = x["cf"].h, row.get("input_kv", {}).get(ab, {})
                got = (kv.get("rows"), kv.get("verdict"), kv.get("mismatches"), kv.get("compared"))
                want = (str(xh.cycles), xh.verdict, str(xh.mismatches), str(xh.compared))
                if got != want:
                    bad("RUN038 INPUT %s says rows=%s verdict=%s mismatches=%s compared=%s; the file of run %s says "
                        "cycles %s, verdict %s, mismatches %s, compared %s" % ((ab,) + got + (rid,) + want))
    groups, raws = {}, {}
    for rid in m.run_order:
        row = m.runs[rid]
        if row["raw_sha"] in raws:
            errs.add("manifest", m.path, row["ln"], "run %s: RAW_SHA256 %s... also on the row of run %s" % (
                rid, row["raw_sha"][:16], raws[row["raw_sha"]]))
        else:
            raws[row["raw_sha"]] = rid
        if row.get("pair"):
            ins = row.get("inputs", {})
            key = ("pair", ins.get("A", ("", ""))[1], row["md5"])
        else:
            key = (row["source"], row["md5"])
        groups.setdefault(key, []).append(row)
    for key, rows in groups.items():
        sides = [r["side"] for r in rows]
        what = "pair of stimuli %s+%s" % key[1:] if key[0] == "pair" else "stimulus md5 %s" % key[1]
        for s in sorted(set(sides)):
            if sides.count(s) > 1:
                errs.add("manifest", m.path, rows[0]["ln"], "%s twice on side %s (runs %s)" % (
                    what, s, ",".join(r["id"] for r in rows if r["side"] == s)))
        if key[0] != "model-only" and m.sides and sorted(set(sides)) != sorted(m.sides):
            errs.add("manifest", m.path, rows[0]["ln"], "%s has runs on sides %s, not on every side %s" % (
                what, ",".join(sorted(set(sides))), ",".join(m.sides)))


def check_pinned(m, root, name, errs, pins):
    """README C.16: a pin line's file, read as a table by its reader; returns the path or None. Round 3 (D2, ruling
    W6-55 (2)): the pin line names the table's fixed path PIN_PATHS[name] as written; any other path is INVALID and
    the file is not read."""
    rel, want, ln = m.pins[name]
    if rel != PIN_PATHS[name]:
        pins.add(name, rel, None, False)
        errs.add("pin", m.path, ln, "%s %s is not the fixed path %s of the %s table" % (name, show(rel),
                                                                                       PIN_PATHS[name], name))
        return None
    p, why = inside(root, rel)
    if p is None:
        pins.add(name, rel, None, False)
        errs.add("pin", m.path, ln, "%s %s" % (name, why))
        return None
    with open(p, "rb") as f:
        got = sha256_hex(f.read())
    pins.add(name, rel, got, got == want)
    if got != want:
        errs.add("pin", m.path, ln, "%s %s: sha256 %s, pinned %s" % (name, show(rel), got or "(missing)", want))
        return None
    return p


def read_cases(path, bins, errs, root):
    """README C.18: id -> CASES."""
    t = read_table(path, CASES_HEADER, 5, "cases", errs)
    rows = {}
    for ln, (i, spec, binsha, rev, rev_sha) in t.rows:
        p = []
        if i not in bins.kind:
            p.append("id %s is not in bins.tsv" % show(i))
        if SHA_RE.fullmatch(binsha) is None:  # README C.18 round 4 (review H1)
            p.append("bin_sha256 %s is not 64 lower-case hex digits" % show(binsha))
        elif i in bins.line_sha and binsha != bins.line_sha[i]:
            p.append("bin_sha256 %s... is not the sha256 %s... of %s's bins.tsv line (the case list was reviewed "
                     "against another text of the bin)" % (binsha[:16], bins.line_sha[i][:16], i))
        if i in rows:
            p.append("id %s twice" % i)
        try:
            CaseSet(spec)
        except ValueError as e:
            p.append(str(e))
        if spec == "none" and bins.how.get(i, "").startswith("Sweep:"):
            p.append("%s is a Sweep bin and its CASES is none" % i)
        rp = table_record_problem(root, rev, i, rev_sha)  # README C.18 round 4 (review M3)
        if rp:
            p.append(rp)
        if p:
            errs.add("cases", path, ln, "; ".join(p))
        else:
            rows[i] = spec
    return rows


def lib_sha256(batch_file, root):
    """README C.19: the sha256 of the batch's library; round 4 (review M4): every .ml and .mli file directly in the
    batch's directory but the batch file itself (covpred.ml and the other batches included), and dune; round 5
    (review-r2 R2-L6): then one line per Pred helper file of the lockstep library under --root (PRED_HELPERS),
    `<sha256>  <path>` or `missing  <path>`."""
    d = os.path.dirname(batch_file)
    me = os.path.basename(batch_file)
    out = []
    for n in sorted(os.listdir(d)):
        p = os.path.join(d, n)
        if n == me or not os.path.isfile(p):
            continue
        if n.endswith(".ml") or n.endswith(".mli") or n == "dune":
            with open(p, "rb") as f:
                out.append("%s  %s\n" % (sha256_hex(f.read()), n))
    for rel in PRED_HELPERS:
        hp, _why = inside(root, rel)
        h = "missing"
        if hp is not None:
            with open(hp, "rb") as f:
                h = sha256_hex(f.read())
        out.append("%s  %s\n" % (h, rel))
    return sha256_hex("".join(out).encode("ascii", errors="replace"))


def subdirs_problem(batch_file):
    """README C.19 round 5 (R2-L6): a dune file in the batch's directory with include_subdirs makes its subdirectories
    part of the library, which lib_sha256 does not cover."""
    p = os.path.join(os.path.dirname(batch_file), "dune")
    try:
        with open(p, "rb") as f:
            text = f.read().decode("ascii", errors="replace")
    except OSError:
        return None
    if re.search(r"(?<![A-Za-z0-9_])include_subdirs(?![A-Za-z0-9_])", text):
        return "the batch directory's dune has include_subdirs: its subdirectories are in the library and lib_sha256 " \
               "does not cover them"
    return None


def read_reviewed(path, bins, errs, root):
    """README C.19: (admitted ids, ids with an AGREE row, ids whose last row of the current hashes is DISAGREE, AGREE
    rows per id [(line, batch_sha256, bin_sha256)]). Round 4 (review H1, M3): a row's hashes are the batch file's, the
    library's and the bin's bins.tsv line's; of the rows of the current hashes the last one (file order) decides."""
    t = read_table(path, REVIEWED_HEADER, 12, "reviewed", errs)
    admitted, agreed, disagreed, chain = set(), set(), set(), {}
    cur, last = {}, {}
    for ln, (i, batch, bsha, lsha, binsha, who, date, verdict, rec, rec_sha, plant, plant_sha) in t.rows:
        p = []
        if i not in bins.kind:
            p.append("id %s is not in bins.tsv" % show(i))
        bf, why = inside(os.path.join(root, "tools", "coverage"), batch)  # README C.4 round 3 (D1)
        if bf is None:
            p.append("batch %s is not a file under tools/coverage/: %s" % (show(batch), why))
        else:
            with open(bf, "rb") as f:
                bdata = f.read()
            if ('"%s"' % i).encode("ascii") not in bdata:
                p.append("batch %s does not contain \"%s\"" % (show(batch), i))
            sp = subdirs_problem(bf)  # README C.19 round 5 (R2-L6)
            if sp:
                p.append(sp)
            # README C.19 round 6 (review-r5 Q3): a row hashed while a Pred helper was missing (its lib_sha256 is the
            # library hash of this tree, whose helper line says `missing`) is no review of the helpers
            mh = [rel for rel in PRED_HELPERS if inside(root, rel)[0] is None]
            if mh and lsha == lib_sha256(bf, root):
                p.append("lib_sha256 is the library hash with the Pred helper line 'missing' for %s: a row hashed "
                         "without the helpers" % ", ".join(mh))
        if SHA_RE.fullmatch(bsha) is None or SHA_RE.fullmatch(lsha) is None or SHA_RE.fullmatch(binsha) is None:
            p.append("a sha256 is not 64 lower-case hex digits")
        if not is_word(who):
            p.append("reviewer %s is not a word" % show(who))
        if not calendar_date(date):
            p.append("date %s is not a calendar date" % show(date))
        if verdict not in ("AGREE", "DISAGREE"):
            p.append("verdict %s is not AGREE or DISAGREE" % show(verdict))
        else:  # README C.19 round 4 (review M3): the record is the REVIEW line of the row's values
            rp = fixed_record_problem(root, rec, review_line(i, verdict, bsha, lsha, binsha), rec_sha)
            if rp:
                p.append(rp)
        pp = fixed_record_problem(root, plant, "PLANT\t%s\tKILLED\tbatch=%s" % (i, bsha), plant_sha)
        if pp:
            p.append("plant " + pp)
        if p:
            errs.add("reviewed", path, ln, "; ".join(p))
            continue
        if verdict == "AGREE":
            agreed.add(i)
            chain.setdefault(i, []).append((ln, bsha, binsha))
        if bf not in cur:
            with open(bf, "rb") as f:
                cur[bf] = (sha256_hex(f.read()), lib_sha256(bf, root))
        if cur[bf] == (bsha, lsha) and binsha == bins.line_sha.get(i):
            last[i] = verdict
    for i, v in last.items():
        (admitted if v == "AGREE" else disagreed).add(i)
    return admitted, agreed, disagreed, chain


def check_changes(path, chain, bins, errs, root, rpath):
    """README C.20."""
    t = read_table(path, CHANGES_HEADER, 11, "changes", errs)
    pairs = set()
    for ln, (i, old, new, binsha, _why, red, red_sha, green, green_sha, rev, rev_sha) in t.rows:
        p = []
        if i not in bins.kind:
            p.append("id %s is not in bins.tsv" % show(i))
        if SHA_RE.fullmatch(old) is None or SHA_RE.fullmatch(new) is None or SHA_RE.fullmatch(binsha) is None:
            p.append("a sha256 is not 64 lower-case hex digits")
        for ref, w, rs in ((red, "WRONG", red_sha), (green, "OK", green_sha)):
            rp = record_problem(root, ref, i, (w,), want_sha=rs)
            if rp:
                p.append(rp)
        # README C.20 round 4 (review M3, H1): the review record is a REVIEW line of the new version and the bin text
        line, why = record_line(root, rev, rev_sha)
        if why is not None:
            p.append(why)
        elif re.fullmatch("REVIEW\t%s\tAGREE\tbatch=%s\tlib=[0-9a-f]{64}\tbin=%s" % (
                re.escape(i), re.escape(new), re.escape(binsha)), line) is None:
            p.append("review record %s is %s, not 'REVIEW<TAB>%s<TAB>AGREE<TAB>batch=%s...<TAB>lib=<sha256><TAB>"
                     "bin=%s...'" % (show(rev), show(line, 90), i, new[:16], binsha[:16]))
        if p:
            errs.add("changes", path, ln, "; ".join(p))
        else:
            pairs.add((i, old, new, binsha))
    for i, rows in chain.items():
        seen = {rows[0][1]}
        for ln, s, b in rows[1:]:
            if s in seen:
                continue
            if not any((i, o, s, b) in pairs for o in seen):
                errs.add("changes", rpath, ln, "%s: AGREE row of batch %s... and bin text %s... without a change row "
                                               "from an earlier AGREE row" % (i, s[:16], b[:16]))
            seen.add(s)


def read_hifdiff(path, root, bins, kind_eff, cfs, errs):
    """README C.15 (changed 2026-12-02): the valid rows [(id, case key, case, stimulus, raw, same_line, hw)]."""
    t = read_table(path, HIF_HEADER, 10, "hifdiff", errs)
    rtl_decl = {}
    for cf in cfs:
        if cf.h.source == "rtl-sim":
            for i, (spec, cs, _ln) in cf.declares.items():
                rtl_decl.setdefault(i, cs)
    out = []
    seen = set()
    for ln, f in t.rows:
        i, case, stim, raw, sl, cl, hw, ref, rsha, chk = f
        p = []
        if "\t".join(f) in seen:
            p.append("line occurs twice")
        seen.add("\t".join(f))
        if i not in bins.kind or bins.area.get(i) != "HIF" or kind_eff.get(i) != "SIM-OUT":
            p.append("%s is not a bin of area HIF and kind SIM-OUT" % show(i))
        cs = rtl_decl.get(i)
        key = None
        if cs is None:
            p.append("no rtl-sim file of the run set declares %s" % show(i))
        else:
            key = cs.key(case)
            if key is None:
                p.append("case %s is not in the declared list of %s" % (show(case), i))
        if HEX40_RE.fullmatch(hw) is None or HEX40_RE.fullmatch(ref) is None:
            p.append("hw or ref is not 40 lower-case hex digits")
        if not is_int(sl) or not is_int(cl) or int(sl) < 1 or int(cl) < 1:
            p.append("same_line or cover_line is not an int >= 1")
        rp, why = inside(root, raw)  # README C.4 round 3 (D1)
        if rp is None:
            p.append("raw " + why)
        rcp = record_problem(root, chk, i, ("AGREE",), (case,))
        if rcp:
            p.append("check " + rcp)
        if rp is not None and not p:
            with open(rp, "rb") as fh:
                data = fh.read()
            if sha256_hex(data) != rsha:
                p.append("raw sha256 %s differs from the row's %s" % (sha256_hex(data), rsha))
            lines = split_lines(data, "ascii")
            hwl = [re.search(r"hw commit ([0-9a-f]{40})", l) for l in lines if l.startswith("#")]
            hwl = [x.group(1) for x in hwl if x]
            rfl = [re.search(r"hif-ref commit ([0-9a-f]{40})", l) for l in lines if l.startswith("#")]
            rfl = [x.group(1) for x in rfl if x]
            if not hwl or hwl[0] != hw:
                p.append("the raw's header names hw commit %s, not %s" % (hwl[0] if hwl else "none", hw))
            if not rfl or rfl[0] != ref:
                p.append("the raw's header names hif-ref commit %s, not %s" % (rfl[0] if rfl else "none", ref))
            s, c = int(sl), int(cl)
            st = re.escape(stim)
            same_re = re.compile(r"(HIFDIFF-SET STIM|HIFDIFF RESULT) %s SAME( |$)" % st)
            fail_re = re.compile(r"(HIFDIFF-SET STIM|HIFDIFF RESULT) %s (DIFF|INVALID|ERROR)( |$)" % st)
            if s > len(lines) or not same_re.match(lines[s - 1]):
                p.append("line %d of the raw is not a SAME result of %s" % (s, show(stim)))
            if any(fail_re.match(l) for l in lines):
                p.append("the raw has a DIFF, INVALID or ERROR result for %s" % show(stim))
            if c > len(lines) or not lines[c - 1].startswith("HIFDIFF COVER "):
                p.append("line %d of the raw is not a HIFDIFF COVER line" % c)
            else:
                nxt = next((n for n in range(c, len(lines)) if lines[n].startswith("HIFDIFF RESULT ")
                            or lines[n].startswith("HIFDIFF COVER ")), None)
                if nxt is None or not re.match(r"HIFDIFF RESULT %s( |$)" % st, lines[nxt]):
                    p.append("the cover line %d is not followed by the RESULT line of %s alone" % (c, show(stim)))
        if p:
            errs.add("hifdiff", path, ln, "; ".join(p))
        else:
            out.append((i, key, case, stim, raw, int(sl), hw, ln))
    return t, out


# ---------------------------------------------------------------------------------------------------- counting
def failing_whys(h):
    """README C.5 and C.9 UNCOUNTED: empty list = passing run."""
    whys = []
    if h.verdict != "PASS":
        whys.append("verdict=%s" % h.verdict)
    if h.source == "lockstep":
        if h.mismatches != 0:
            whys.append("mismatches=%d" % h.mismatches)
        if h.compared == 0:
            whys.append("compared=0")
        if h.design == "model-adapter":  # README C.16 (review section 3 1)
            whys.append("design=model-adapter")
    elif h.source == "rtl-sim":
        whys.extend("judge=%s:%s" % (n, v) for n, v in h.judges if v != "PASS")
        names = set(n for n, _v in h.judges)  # README C.17 (review section 3 11)
        if "hostif-ref" not in names and "injected-op" not in names:
            whys.append("judge=hostif-ref|injected-op:missing")
        whys.extend("judge=%s:missing" % n for n in ("t7-decode", "replay") if n not in names)
    return whys


def taken(kind, source, seg, i):
    """README C.5: does a hit line of a passing run count for a bin of this kind?"""
    if kind == "SIM":
        return source == "lockstep" and seg == "cmp"
    if kind == "VARIANT":
        return source in ("lockstep", "model-only") and seg == "cmp"
    if kind == "DIAG":
        return source in ("lockstep", "model-only") and (seg in ("cmp", "unc") or (seg == "herr" and i in ERROR_DIAG))
    if kind == "SIM-OUT":
        return source == "rtl-sim" and seg == "cmp"
    if kind == "UNREACH":
        return True
    return False  # FORMAL, EXCL


class Agg:
    def __init__(self):
        self.keys = set()
        self.lock_keys = set()
        self.counted = 0
        self.uncounted = 0
        self.first = None    # (run, cycle, test, seed)
        self.runs = set()


def run_line(cf):
    h = cf.h
    lk = h.source == "lockstep"
    return "\t".join([
        "RUN", h.run, h.source, "test=" + h.test, "seed=" + h.seed, "verdict=" + h.verdict,
        "mismatches=%s" % (h.mismatches if lk else "-"), "compared=%s" % (h.compared if lk else "-"),
        "cycles=%d" % h.cycles,
        "judges=" + (",".join("%s:%s" % j for j in h.judges) or "-"),
        "herr=%d" % len(h.windows),
        "build=" + (",".join("%s=%s" % b for b in h.build) or "-"),
        "model=" + (h.model or "-"), "design=" + (h.design or "-"), "stimulus=" + (h.stimulus or "-"),
        "failing" if failing_whys(h) else "passing",
        "file=" + clean(cf.path), "sha256=" + cf.sha])


# ---------------------------------------------------------------------------------------------------- report
class Ctx:
    """What the W6-C3 inputs (README C.14-C.23) add to a report."""

    def __init__(self):
        self.kind = None          # id -> kind after the registry (C.14)
        self.reclass = {}         # id -> (from, to, ruling)
        self.props = {}           # id -> [property]
        self.manifest = None
        self.calib = None
        self.admitted = None      # official: ids whose predicate is admitted (C.19)
        self.agreed = set()
        self.disagreed = set()    # official: ids whose last row of the current hashes is DISAGREE (C.19 round 4)
        self.variants = {}        # README C.27: VARIANT id -> (build, closes)
        self.hif_rows = []
        self.hif_given = False


RUN_BODY_SKIP = (b"#", b"run\t", b"test\t", b"seed\t")


def run_body(data):
    """README C.6 runset (round 2): a coverage file without comments, run, test and seed lines, and with each
    stimulus path reduced to its md5 part; two files with equal bodies are the same run."""
    out = []
    for x in data.split(b"\n"):
        if x.startswith(RUN_BODY_SKIP):
            continue
        if x.startswith(b"stimulus\t"):
            x = b"stimulus\t" + re.sub(rb"[^+\t]*@md5:", b"md5:", x[len(b"stimulus\t"):])
        out.append(x)
    return b"\n".join(out)


def build_report(args):
    errs = Errors()
    with open(os.path.abspath(__file__), "rb") as f:
        tool_sha = sha256_hex(f.read())
    root = args.root
    bins_path = args.bins if args.bins is not None else os.path.join(root, "model", "bins.tsv")
    bins = read_bins(bins_path, errs)
    bins_kind = bins.kind if bins is not None else None
    ctx = Ctx()
    pins = Pins()
    if bins is not None:
        ctx.reclass = read_reclass(root, bins, errs, pins)
        ctx.kind = dict(bins.kind)
        for i, (_frm, to, _r) in ctx.reclass.items():
            ctx.kind[i] = to
    ctx.props = read_props(root, ctx.kind, errs, pins)
    held = read_held(root, bins_kind, errs, pins)
    ctx.variants = read_variants(root, bins, errs, pins)  # README C.27 (round 4)
    ctx.calib = read_calibration(root, tool_sha, errs)
    if args.manifest is not None:
        # README C.1 round 3 (D1, ruling W6-55 (3)): an official report reads its lists from files under --root
        for opt, val, check in (("--manifest", args.manifest, "manifest"), ("--receipts", args.receipts, "receipts"),
                                ("--hifdiff", args.hifdiff, "hifdiff")):
            if val is not None and not under_root(root, val):
                errs.add(check, val, 0, "%s %s lies outside --root (real path %s); an official report reads only "
                         "files under --root" % (opt, show(val), show(os.path.realpath(val), 120)))
    receipts = None
    if args.receipts is not None:
        receipts = read_receipts(args.receipts, root, bins_kind, errs)
    if args.manifest is not None:
        ctx.manifest = read_manifest(args.manifest, bins_kind, errs)

    paths = []
    for arg in args.runs:
        if os.path.isdir(arg):
            try:
                names = sorted(os.listdir(arg))
            except OSError as e:
                errs.add("read", arg, 0, "directory cannot be listed: %s" % e.strerror)
                continue
            covs = [os.path.join(arg, n) for n in names if n.endswith(".cov") and os.path.isfile(os.path.join(arg, n))]
            if not covs:
                errs.add("read", arg, 0, "directory contains no .cov file")
            paths.extend(covs)
        else:
            paths.append(arg)
    if not paths:
        errs.add("runset", "-", 0, "the run set has no coverage file")
    cfs = []
    bodies = {}
    copies = []
    for p in paths:
        try:
            with open(p, "rb") as f:
                data = f.read()
        except OSError as e:
            errs.add("read", p, 0, "coverage file cannot be read: %s" % e.strerror)
            continue
        cfs.append(parse_cov(p, data, bins_kind, errs))
        body = run_body(data)
        if body in bodies:  # README C.6 runset (review section 3 23; round 2: the run, not the bytes)
            copies.append((bodies[body], cfs[-1]))
        else:
            bodies[body] = cfs[-1]
    for first, cf in copies:
        rows = ctx.manifest.runs if ctx.manifest is not None else {}
        ra, rb = rows.get(first.h.run), rows.get(cf.h.run)
        if ra is not None and rb is not None and ra["side"] != rb["side"]:
            continue  # README C.6 round 2: one stimulus on two sides of the manifest (C.16)
        errs.add("runset", cf.path, 0, "the same run as %s (equal but for comments, run, test, seed and stimulus "
                 "paths)" % clean(first.path))
    seen_run = {}
    for cf in cfs:
        r = cf.h.run
        if r is None:
            continue
        if r in seen_run:
            errs.add("runset", cf.path, cf.h.run_ln, "run id %s also in %s" % (r, clean(seen_run[r])))
        else:
            seen_run[r] = cf.path
    first_decl = {}
    for cf in cfs:
        for i, (spec, _cs, ln) in cf.declares.items():
            if i not in first_decl:
                first_decl[i] = (spec, cf.path)
            elif first_decl[i][0] != spec:
                errs.add("declare-differs", cf.path, ln, "%s declared %s here, %s in %s"
                         % (i, show(spec), show(first_decl[i][0]), clean(first_decl[i][1])))
            if ctx.kind is not None and cf.h.source is not None and ctx.kind[i] not in DECLARABLE[cf.h.source]:
                errs.add("declare-source", cf.path, ln, "a %s file declares %s, a %s bin%s" % (
                    cf.h.source, i, ctx.kind[i], " (reclassified, C.14)" if i in ctx.reclass else ""))
            if i in held:
                errs.add("held", cf.path, ln, "%s is held by an open owner question (held.tsv)" % i)

    m = ctx.manifest
    hif_path = args.hifdiff
    if m is not None and bins is not None:
        check_manifest_runs(m, root, cfs, errs)
        pinned = {n: check_pinned(m, root, n, errs, pins) for n in PIN_NAMES if n in m.pins}
        if pinned.get("cases"):
            rows = read_cases(pinned["cases"], bins, errs, root)
            for cf in cfs:
                for i, (spec, _cs, ln) in cf.declares.items():
                    if i not in rows:
                        errs.add("cases", cf.path, ln, "%s is declared and has no valid row in the case table" % i)
                    elif rows[i] != spec:
                        errs.add("cases", cf.path, ln, "%s declared %s, the case table has %s" % (i, show(spec),
                                                                                                show(rows[i])))
        # README C.16 and C.21 round 4 (review M2): the receipt list of an official report is the pinned file
        rpin = m.pins.get("receipts")
        if rpin is not None and args.receipts is None:
            errs.add("pin", m.path, rpin[2], "the manifest pins the receipt list %s and --receipts is not given"
                     % show(rpin[0]))
        elif args.receipts is not None:
            try:
                same = pinned.get("receipts") is not None and os.path.samefile(pinned["receipts"], args.receipts)
            except OSError:
                same = False
            if rpin is None:
                errs.add("pin", m.path, 0, "--receipts %s is given and the manifest has no pin line for receipts"
                         % show(args.receipts))
            elif pinned.get("receipts") is not None and not same:
                errs.add("pin", m.path, rpin[2], "--receipts %s is not the file of the manifest's pin receipts line"
                         % show(args.receipts))
        # README C.27 (round 4, review H3): a variant-model-only line names a bin the table closes model-only
        for i, ln in sorted(m.vmo_ln.items()):
            vr = ctx.variants.get(i)
            if vr is None or vr[1] != "model-only":
                errs.add("manifest", m.path, ln, "variant-model-only %s: %s does not say closes model-only for it "
                         "(%s)" % (i, VARIANTS_PATH, vr[1] if vr else "no row"))
        if pinned.get("reviewed"):
            ctx.admitted, ctx.agreed, ctx.disagreed, chain = read_reviewed(pinned["reviewed"], bins, errs, root)
            if pinned.get("changes"):
                check_changes(pinned["changes"], chain, bins, errs, root, pinned["reviewed"])
        for r in receipts.rows if receipts is not None else []:
            if len(r) == 10 and r[9] != m.rtl:
                errs.add("pins", receipts.path, 0, "receipt line %s %s: rtl %s is not the manifest's %s"
                         % (r[0], r[1], r[9], m.rtl))
        if hif_path is not None:
            pin = m.pins.get("hifdiff")
            hp = pinned.get("hifdiff")
            try:
                same = hp is not None and os.path.samefile(hp, hif_path)
            except OSError:
                same = False
            if pin is None or not same:
                errs.add("pin", m.path, pin[2] if pin else 0, "the --hifdiff list is not the file of the manifest's "
                                                             "pin hifdiff line")
    hif_table = None
    if hif_path is not None and bins is not None:
        ctx.hif_given = True
        hif_table, ctx.hif_rows = read_hifdiff(hif_path, root, bins, ctx.kind, cfs, errs)
        if m is not None:
            for row in ctx.hif_rows:
                if row[6] != m.rtl:
                    errs.add("pins", hif_path, row[7], "HIF row hw %s is not the manifest's rtl %s" % (row[6], m.rtl))

    shown = sorted((cf for cf in cfs if not cf.format_bad and cf.h.run is not None),
                   key=lambda c: (c.h.run, c.path))
    npass = sum(1 for cf in shown if not failing_whys(cf.h))
    out = ["COVERAGE-REPORT\t" + REPORT_MAGIC, "TOOL\tsha256=" + tool_sha]
    if bins is None:
        out.append("BINS\t%s\tsha256=-\tfrozen=%s\tMISMATCH\tbins=0" % (clean(bins_path), FROZEN_BINS_SHA256))
    else:
        out.append("BINS\t%s\tsha256=%s\tfrozen=%s\t%s\tbins=%d" % (
            clean(bins_path), bins.sha, FROZEN_BINS_SHA256, "match" if bins.sha == FROZEN_BINS_SHA256 else "MISMATCH",
            len(bins.rows)))
    if receipts is None:
        out.append("RECEIPTS\tnone")
    else:
        out.append("RECEIPTS\t%s\tsha256=%s\tlines=%d" % (clean(receipts.path), receipts.sha or "-", receipts.nlines))
    out.append("RUNSET\truns=%d\tpassing=%d\tfailing=%d" % (len(shown), npass, len(shown) - npass))
    out.extend(run_line(cf) for cf in shown)
    # README C.9 (added 2026-12-02): after the RUN lines, in INVALID reports too
    out.append("MANIFEST\tnone" if m is None else "MANIFEST\t%s\tsha256=%s" % (clean(m.path), m.sha or "-"))
    out.append("CALIBRATION\tnone" if ctx.calib is None else "CALIBRATION\t%s\tmatch" % clean(ctx.calib))
    if hif_table is None:
        out.append("HIFDIFF-LIST\tnone")
    else:
        out.append("HIFDIFF-LIST\t%s\tsha256=%s\tlines=%d" % (clean(hif_table.path), hif_table.sha or "-",
                                                             hif_table.nlines))
    out.extend(pins.lines)
    if errs:
        return invalid(out, errs)
    return valid(out, args, bins, receipts, shown, errs, ctx)


def invalid(out, errs):
    out.extend("INVALID\t" + "\t".join(e) for e in errs.lines)
    out.append("CLOSURE\tINVALID\terrors=%d" % len(errs.lines))
    return out, 3


PASSING_WHYS = ("not-taken", "side-failing", "unreviewed", "superseded", "disagreed")  # README C.9 (round 2, 4), in this order


def valid(out, args, bins, receipts, runs, errs, ctx):
    kinds = ctx.kind
    m = ctx.manifest
    rec_by_id = {}
    for r in receipts.rows if receipts is not None else []:
        rec_by_id.setdefault(r[0], []).append(r)
    spec_of = {}
    for cf in runs:
        for i, (spec, cs, _ln) in cf.declares.items():
            spec_of.setdefault(i, (spec, cs))
    hif_keys = {}
    for i, key, _case, _stim, _raw, _sl, _hw, _ln in ctx.hif_rows:
        hif_keys.setdefault(i, set()).add(key)
    agg = {i: Agg() for i, _k, _h in bins.rows}
    unc_runs = []
    side_bad = set()  # README C.16 round 2: stimuli (md5) with a failing lockstep run on some side
    if m is not None:
        for cf in runs:
            row = m.runs.get(cf.h.run)
            if row is not None and cf.h.source == "lockstep" and not row.get("pair") and failing_whys(cf.h):
                side_bad.add(row["md5"])
    for cf in runs:  # run-id order (README C.8)
        h = cf.h
        whys = failing_whys(h)
        nl = nc = 0
        pw = set()
        sf = False
        if m is not None and h.source == "lockstep" and not whys:
            row = m.runs[h.run]
            mds = [md for _r, md in row.get("inputs", {}).values()] if row.get("pair") else [row["md5"]]
            sf = any(x in side_bad for x in mds)
        for hit in cf.hits:
            a = agg[hit.id]
            kind = kinds[hit.id]
            tk = taken(kind, h.source, hit.seg, hit.id)
            if tk and m is not None and kind == "VARIANT" and h.source == "model-only" and hit.id not in m.vmo:
                tk = False  # README C.16: a VARIANT bin takes model-only hits only with a variant-model-only line
            if tk and m is not None and kind == "VARIANT" and not variant_counts(ctx.variants.get(hit.id), h):
                tk = False  # README C.27 (round 4, review H3): only from a build that has the bin's constants
            adm = m is None or (ctx.admitted is not None and hit.id in ctx.admitted)  # README C.19
            if not whys and tk and adm and not sf:
                a.keys.add(hit.key)
                if h.source == "lockstep":
                    a.lock_keys.add(hit.key)
                a.counted += hit.count
                a.runs.add(h.run)
                cand = (h.run, hit.first)
                if a.first is None or cand < a.first[:2]:
                    a.first = (h.run, hit.first, h.test, h.seed)
            else:
                a.uncounted += hit.count
                nl += 1
                nc += hit.count
                if not tk:
                    pw.add("not-taken")
                elif sf:
                    pw.add("side-failing")
                elif hit.id in ctx.disagreed:
                    pw.add("disagreed")  # README C.9, C.19 round 4 (review M3)
                else:
                    pw.add("superseded" if hit.id in ctx.agreed else "unreviewed")
        if nl:
            unc_runs.append((h.run, "failing:" + ",".join(whys) if whys else
                             "passing:" + ",".join(w for w in PASSING_WHYS if w in pw), nl, nc))

    status = {}
    bin_lines, open_lines, fo_lines, excl_lines, mo_lines = [], [], [], [], []
    for i, _frozen_kind, how in bins.rows:
        kind = kinds[i]
        a = agg[i]
        unc = "uncounted=%d" % a.uncounted
        if kind == "FORMAL":
            recs = rec_by_id.get(i, [])
            cell = " ; ".join(receipt_cell(r) for r in recs)
            proved = set(r[1] for r in recs if len(r) == 10 and r[3] == "unbounded")
            need = ctx.props.get(i, [])
            st = "CLOSED-FORMAL" if need and all(x in proved for x in need) else "FORMAL-OPEN"  # README C.21
            mark = "reclass:%s" % ctx.reclass[i][0] if i in ctx.reclass else "-"
            bin_lines.append([i, kind, st, "-", "-", "-", cell or "-", "-", mark, unc])
            if st == "FORMAL-OPEN":
                fo_lines.append("FORMAL-OPEN\t%s\t%s" % (i, cell or "none"))
        elif kind == "EXCL":
            st = "EXCLUDED"
            bin_lines.append([i, kind, st, "-", "-", "-", "-", clean(how), "-", unc])
            excl_lines.append("EXCLUDED\t%s\t%s" % (i, clean(how)))
        else:
            mark = "-"
            if i not in spec_of:
                st, cases, missing = "OPEN", "0/?", "(no predicate declared)"
            else:
                cs = spec_of[i][1]
                keys = a.keys | hif_keys.get(i, set())
                st = "CLOSED" if len(keys) == cs.n else "OPEN"
                cases = "%d/%d" % (len(keys), cs.n)
                missing = cs.missing(keys)
                if kind == "VARIANT" and st == "CLOSED":
                    mark = "RTL" if len(a.lock_keys) == cs.n else "model only"
                    if mark == "model only":
                        mo_lines.append("MODEL-ONLY\t%s\t%s\t%s" % (i, kind, cases))
                if hif_keys.get(i, set()) - a.keys:
                    mark = "hifdiff"  # README C.15 (changed 2026-12-02)
            first = "-" if a.first is None else "run=%s test=%s seed=%s cycle=%d" % (
                a.first[0], a.first[2], a.first[3], a.first[1])
            bin_lines.append([i, kind, st, cases, str(a.counted), first, "-", "-", mark, unc])
            if st == "OPEN" and kind in CLOSABLE:
                open_lines.append("OPEN\t%s\t%s\t%s\tmissing=%s" % (i, kind, cases, missing))
        status[i] = st
    if status.get(META) != "OPEN":
        raise RuntimeError("%s is %s in a valid report (R4 says the report is broken)" % (META, status.get(META)))
    ids = [b[0] for b in bin_lines]
    if len(ids) != len(set(ids)) or set(ids) != set(bins.kind):
        errs.add("bins-once", bins.path, 0, "the report would not have exactly one BIN line per id")
        return invalid(out, errs)

    out.append("VALIDITY\tOK")
    reasons = ([] if m is not None else ["no-manifest"]) + ([] if ctx.calib is not None else ["calibration=none"])
    official = not reasons
    out.append("OFFICIAL\tyes" if official else "OFFICIAL\tno\t" + ",".join(reasons))  # README C.16
    out.extend("BIN\t" + "\t".join(b) for b in bin_lines)
    n_closed = sum(1 for i, _k, _h in bins.rows if kinds[i] in CLOSABLE and status[i] == "CLOSED")
    n_cf = sum(1 for i in status if status[i] == "CLOSED-FORMAL")
    n_ex = sum(1 for i in status if status[i] == "EXCLUDED")
    complete = not open_lines and not fo_lines
    if complete and official:
        out.append("CLOSURE\tCOMPLETE\tbins=%d\tclosed=%d\tclosed_formal=%d\texcluded=%d\tmeta=OPEN"
                   % (len(bins.rows), n_closed, n_cf, n_ex))
        rc = 0
    else:
        out.append("CLOSURE\tINCOMPLETE\topen=%d\tformal_open=%d" % (len(open_lines), len(fo_lines)))
        rc = 1
    out.extend(open_lines)
    out.extend(fo_lines)
    out.extend(excl_lines)
    out.extend("CONDITIONAL\t%s\t%s" % c for c in CONDITIONAL)
    out.extend("RECLASS\t%s\t%s\t%s\t%s" % (i, frm, to, clean(r)) for i, (frm, to, r) in ctx.reclass.items())
    out.extend(mo_lines or ["MODEL-ONLY\tnone"])
    sup = ["SUPPORT\t%s\t%s\t%s" % (r[0], kinds[r[0]], receipt_cell(r))
           for r in (receipts.rows if receipts is not None else []) if kinds[r[0]] != "FORMAL"]
    out.extend(sup or ["SUPPORT\tnone"])
    if ctx.hif_given:
        out.extend(["HIFDIFF\t%s\t%s\t%s\t%s:%d" % (i, case, stim, raw, sl)
                    for i, _k, case, stim, raw, sl, _hw, _ln in ctx.hif_rows] or ["HIFDIFF\tnone"])
    out.extend(["UNCOUNTED\t%s\t%s\tlines=%d\tcount=%d" % u for u in unc_runs] or ["UNCOUNTED\tnone"])
    for k in KINDS:
        ks = [status[i] for i, _kk, _h in bins.rows if kinds[i] == k]
        if k == "FORMAL":
            cols = ["CLOSED-FORMAL=%d" % ks.count("CLOSED-FORMAL"), "FORMAL-OPEN=%d" % ks.count("FORMAL-OPEN")]
        elif k == "EXCL":
            cols = ["EXCLUDED=%d" % ks.count("EXCLUDED")]
        else:
            cols = ["CLOSED=%d" % ks.count("CLOSED"), "OPEN=%d" % ks.count("OPEN")]
        out.append("\t".join(["COUNTS", k, "total=%d" % len(ks)] + cols))
    if args.candidates:
        cb, ce = [], []
        for i, kind, how in bins.rows:
            if status[i] != "CLOSED":
                continue
            a = agg[i]
            if len(a.runs) == 1:
                cb.append("CANDIDATE-B\t%s\t%s" % (i, next(iter(a.runs))))
            spec, cs = spec_of[i]
            if how.startswith("Sweep:") and cs.n >= 2:
                ce.append("CANDIDATE-E\t%s\t%s\tcases=%d" % (i, spec, cs.n))
        out.extend(cb or ["CANDIDATE-B\tnone"])
        out.extend(ce or ["CANDIDATE-E\tnone"])
    return out, rc


REF_COLUMNS = ("review", "record", "plant", "red", "green", "check")  # <path>:<line> columns of C.15, C.18-C.20


def list_refs(args):
    """README C.26 (W6-C3 round 3, ruling W6-57): every file under --root that a report reads by itself, whatever RUN
    arguments and options it gets (the fixed inputs, the calibration row of this tool and the files the pinned tables
    cite). Prints "REF<TAB>path<TAB>present" or "REF<TAB>path<TAB>MISSING<TAB>why" per file, then
    "REFS<TAB>refs=N<TAB>present=P<TAB>missing=M"; returns 0 iff M = 0, else 1. The tables are read leniently (by
    their header names): a malformed table is the report's business, not this list's."""
    root = args.root
    with open(os.path.abspath(__file__), "rb") as f:
        tool_sha = sha256_hex(f.read())
    refs = []

    def add(rel):
        if rel not in refs:
            refs.append(rel)

    def table(rel):
        try:
            lines = read_lines(os.path.join(root, rel))
        except OSError:
            return [], []
        return (lines[0].split("\t") if lines else []), [x.split("\t") for x in lines[1:] if x]

    if args.bins is None:
        add("model/bins.tsv")
    for rel in (RECLASS_PATH, PROPS_PATH, HELD_PATH, VARIANTS_PATH):
        add(rel)
    for rel in (CALIB_PATH,) + tuple(PIN_PATHS[n] for n in PIN_NAMES):  # optional: listed when present
        if os.path.isfile(os.path.join(root, rel)):
            add(rel)
    h, rows = table(CALIB_PATH)
    if "tool_sha256" in h and "raw" in h:
        for r in rows:
            if len(r) == len(h) and r[h.index("tool_sha256")] == tool_sha:
                add(r[h.index("raw")])
                m = CALIB_RAW_RE.fullmatch(r[h.index("raw")])
                if m:
                    add("docs/plans/%s/bm-runs.txt" % m.group(1))
                add(VERSIONS_PATH)  # README C.26 round 4: the anchor reads the image IDs (C.23)
    for n in PIN_NAMES:
        h, rows = table(PIN_PATHS[n])
        for r in rows:
            if len(r) != len(h):
                continue
            for k, col in enumerate(h):
                if col in REF_COLUMNS:
                    m = re.fullmatch(r"(.+):([1-9][0-9]*)", r[k])
                    add(m.group(1) if m else r[k])
                elif col == "batch":
                    add("tools/coverage/" + r[k])
                elif col == "raw" and n == "hifdiff":
                    add(r[k])
                elif col == "receipt" and n == "receipts":  # README C.26 round 4: the receipt and its run record
                    add(r[k])
                    m = CALIB_RAW_RE.fullmatch(r[k])
                    if m:
                        add("docs/plans/%s/bm-runs.txt" % m.group(1))
                    add(VERSIONS_PATH)
    out, missing = [], 0
    for rel in refs:
        p, why = inside(root, rel)
        if p is None:
            missing += 1
            out.append("REF\t%s\tMISSING\t%s" % (clean(rel), clean(why)))
        else:
            out.append("REF\t%s\tpresent" % clean(rel))
    out.append("REFS\trefs=%d\tpresent=%d\tmissing=%d" % (len(refs), len(refs) - missing, missing))
    sys.stdout.write("\n".join(out) + "\n")
    sys.stdout.flush()
    return 1 if missing else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="closure_report.py", add_help=False, allow_abbrev=False,
                                 description="V2 coverage closure report (tools/coverage/README.md)")
    ap.add_argument("--root", default=".")
    ap.add_argument("--bins")
    ap.add_argument("--receipts")
    ap.add_argument("--candidates", action="store_true")
    ap.add_argument("--manifest")
    ap.add_argument("--hifdiff")
    ap.add_argument("--list-refs", action="store_true")
    ap.add_argument("runs", nargs="*", metavar="RUN")
    args = ap.parse_args(argv)
    if args.list_refs:  # README C.26
        if args.runs or args.receipts or args.manifest or args.hifdiff or args.candidates:
            ap.error("--list-refs takes only --root and --bins")
        return list_refs(args)
    try:
        lines, rc = build_report(args)
    except Exception as e:  # README C.9 / C.11: internal error -> CLOSURE ERROR, rc 4, traceback on stderr
        traceback.print_exc(file=sys.stderr)
        sys.stdout.write("CLOSURE\tERROR\t%s\n" % clean("%s: %s" % (type(e).__name__, e)))
        sys.stdout.flush()
        return 4
    sys.stdout.buffer.write(("\n".join(lines) + "\n").encode("utf-8"))
    sys.stdout.flush()
    return rc


if __name__ == "__main__":
    sys.exit(main())
