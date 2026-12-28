"""tools/coverage/tests/r4forms.py (W6-C3 round 4, role 乙, 2026-12-03): the input forms that tools/coverage/README.md
asks for since round 4 (docs/plans/w6-c3/README.md section 13), written with test_round4.py before the tool change:
  - X1, M5 (C.23): a calibration row with the column `staged`; the raw output of the R6 run with one line
    `# staged commit <40 hex>`, the seven `R6 CHECK <c> red=OK green=OK` lines and the SUMMARY line between the TOOL and
    RESULT lines of one part prefix, the env/remote/bm-run.sh rc line whose image is in env/versions.env; its bm-runs.txt
    line with `rc=0` and `staged=<40 hex>`;
  - H2, L5 (C.21): a format-2 receipt whose file is such a raw output (docs/plans/<P>/raw/<name>) with one PROOF line;
  - H1, M3 (C.18-C.20): the tables with a `bin_sha256` column; review records in the fixed REVIEW and PLANT forms
    (C.19, C.20) and case-list records as review table rows (C.18);
  - M4 (C.19): lib_sha256 over every .ml and .mli file of the batch's directory but the batch itself, and dune.
No imports of the test modules (they import this one).
"""
import hashlib
import os

BINS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "model", "bins.tsv")
with open(BINS, "rb") as _f:
    BIN_IDS = set(x.split(b"\t", 1)[0].decode("ascii") for x in _f.read().split(b"\n")[1:] if x)
PROOF_PKG = "docs/plans/proofpkg"

STAGED = "5" * 40
STAGED_B = "6" * 40
IMAGE_HEX = "fc7d60f1733422ebb99951c71badc854d6be5f6f9fef6bae492b2e597d6035ca"
IMAGE = "sha256:" + IMAGE_HEX
VERSIONS_ENV = ("# env/versions.env (test fixture: the image line env/remote/bm-run.sh checks)\n"
                "PROTOEMU_HDL_IMAGE_ID=%s\n" % IMAGE)
CALIB_H = "tool_sha256\tdate\traw\traw_sha256\tstaged\ttool_line\tresult_line"
CASES_H = "id\tcases\tbin_sha256\treview\treview_sha256"
REVIEWED_H = ("id\tbatch\tbatch_sha256\tlib_sha256\tbin_sha256\treviewer\tdate\tverdict\trecord\trecord_sha256\tplant"
              "\tplant_sha256")
CHANGES_H = ("id\told_sha256\tnew_sha256\tbin_sha256\twhy\tred\tred_sha256\tgreen\tgreen_sha256\treview"
             "\treview_sha256")
H2 = "id\tproperty\tmethod\tbound\tcommit\tdate\treceipt\tsha256\tresult_line\trtl"
R6_CHECKS = ("a1", "a2", "c", "d1", "d2", "b", "e")


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha_file(p):
    with open(p, "rb") as f:
        return sha_bytes(f.read())


def bm_line(rc=0, image=IMAGE, name="w4runset-test"):
    return "bm-run: container rc=%d lock_wait_s=10 wall_s=600 image=%s name=%s" % (rc, image, name)


def bm_record(name, staged=STAGED, rc=0, what="R6 again"):
    """A bm-runs.txt line of the run whose raw output is raw/<name> (docs/plans/w6-c3/bmrun4.sh form)."""
    s = "  staged=%s" % staged if staged else ""
    return ("2026-12-03T00:00:00Z  w4runset-test  head %s%s  image fc7d60f17334  limit_s=100  rc=%d  wall_s=600  "
            "lock_wait_s=10  cleanup_rc=0  raw/%s  %s  SUMMARY: done" % ((staged or "0" * 12)[:12], s, rc, name, what))


def calib_texts(tool_sha, name, prefix="R6| ", staged=STAGED, staged_lines=None, image=IMAGE, checks=None,
                summary=True, tool_prefix=None, result_prefix=None, extra_r6=(), extra_after=(), bm_rc=0,
                bm_staged=None, bm=True):
    """The raw output of a build-machine R6 run as docs/plans/w6-c3/bmrun4.sh keeps it, and its bm-runs.txt line.
    checks: {name: words} replacing `red=OK green=OK` (None drops the line). Returns (raw, tool_line, result_line,
    bm-runs line)."""
    tp = prefix if tool_prefix is None else tool_prefix
    rp = prefix if result_prefix is None else result_prefix
    lines = ["# docs/plans/r6pkg round 4 run w4runset-test: R6"]
    for s in ([staged] if staged_lines is None else staged_lines):
        lines.append("# staged commit " + s)
    lines += ["# start (date -u) 2026-12-03T00:00:00Z", "JOBR2-STEP R6 rc=0 wall_s=600"]
    lines.append(tp + "R6 TOOL sha256=" + tool_sha)
    t = len(lines)
    lines.append(tp + "R6 TOOL bad-meta-closed 2 replacement(s) applied (stage/bad/closure_report.py)")
    for c in R6_CHECKS:
        words = (checks or {}).get(c, "red=OK green=OK")
        if words is not None:
            lines.append(prefix + "R6 CHECK %s %s" % (c, words))
    if summary:
        lines.append(prefix + "R6 SUMMARY checks=7 red_ok=7 green_ok=7 c_groups=9 c_bins=15")
    lines += list(extra_r6)
    lines.append(rp + "R6 RESULT PASS")
    r = len(lines)
    lines += list(extra_after)
    lines.append("JOBR2 OK R6: R6 SUMMARY checks=7 red_ok=7 green_ok=7; R6 TOOL sha256=" + tool_sha)
    if bm:
        lines.append(bm_line(0, image))
    lines.append("# cleanup rc=0: bm-run: removed /work/w4runset-test")
    rec = bm_record(name, staged=staged if bm_staged is None else bm_staged, rc=bm_rc)
    return "\n".join(lines) + "\n", t, r, rec


def passline(i, prop, rtl, bound="unbounded"):
    return "PROOF\tPASS\t%s\t%s\t%s\trtl=%s" % (i, prop, bound, rtl)


# corrected 2026-12-15 (W7-C2 round 8; README C.21 round 8, rulings W7-217, W7-238, W7-241: every line of a format-2
# receipt file is one of the forms of the producers' official output; measured docs/plans/w7-c2/raw/local/
# r8-fixtures-on-r7-20261215.txt: green on the round-7 tool eafe1292, which reads only the PROOF lines, the words and
# the anchor of these files): the job lines of test/formal/run_formal.py's official mode (FJOB, detail, a VIEW line),
# its PROPS-SHA256 and FORMAL SUMMARY lines, and env/remote/bm-lock.sh's queue line, in the order the producers print
PROOF_JOB = "pin034_prove"
VIEW_LINE = "     VIEW source tt/src/protoemu_chip.v sha256=" + "c" * 64
QUEUE_LINE = "bm-run: queue prio=3 ahead=0"
SUMMARY_LINE = "FORMAL SUMMARY ok=1 wrong=0"


def job_lines(bound="unbounded", job=PROOF_JOB):
    """The FJOB, detail and VIEW lines run_formal.py prints for one passing job of the receipt's bound (README C.21
    round 8: mode prove for unbounded, bmc with the depth for depth=N)."""
    mode, eng, depth = ("bmc", "smtbmc_yices", bound[6:]) if bound.startswith("depth=") else ("prove", "abc_pdr", "40")
    return ["FJOB %s expect=pass got=PASS OK" % job,
            "     mode=%s engine=%s depth=%s init=RESET max_step=- wall_s=12.3 maxrss_mib=195 cgroup_peak_mib=513 "
            "traces=0 sim_assert_warnings=0 cells_assert=6 cells_assume=1 cells_cover=0" % (mode, eng, depth),
            VIEW_LINE]


def props_line(i, prop, path="props/p8.svh"):
    return "PROPS-SHA256\t%s\t%s\t%s\tsha256=%s" % (i, prop, path, "d" * 64)


def proof_raw(i, prop, rtl, staged=STAGED, image=IMAGE, before=(), after=(), staged_line=True, bm=True,
              bound="unbounded"):
    """The raw output of a build-machine proof run (README C.21 round 4): the staged-commit line, the proof job's
    lines (round 8: the producers' official output), the one PROOF line, the bm-run rc line. Returns (text,
    result_line). `before` goes before the PROOF line, `after` after its PROPS-SHA256 line."""
    lines = []
    if staged_line:
        lines.append("# staged commit " + staged)
    lines += [QUEUE_LINE] + job_lines(bound)
    lines += list(before)
    lines.append(passline(i, prop, rtl, bound))
    k = len(lines)
    lines.append(props_line(i, prop))
    lines += list(after)
    lines.append(SUMMARY_LINE)
    if bm:
        lines.append(bm_line(0, image, "w4runset-proof"))
    return "\n".join(lines) + "\n", k


def bins_line_sha(bins_path, i):
    """README C.18-C.20 round 4: the sha256 of the bin's bins.tsv line, its bytes without the LF."""
    with open(bins_path, "rb") as f:
        for line in f.read().split(b"\n"):
            if line.split(b"\t", 1)[0] == i.encode("ascii"):
                return sha_bytes(line)
    raise KeyError(i)


def review_line(i, verdict, batch, lib, binsha):
    return "REVIEW\t%s\t%s\tbatch=%s\tlib=%s\tbin=%s" % (i, verdict, batch, lib, binsha)


def plant_line(i, batch):
    return "PLANT\t%s\tKILLED\tbatch=%s" % (i, batch)


def case_line(i, cases, verdict="AGREE", note="the case list matches the bin text"):
    """A review table row (README C.18 round 4): first cell the id, a verdict cell."""
    return "| %s | %s | %s | %s |" % (i, cases, verdict, note)


def records(ids, decl, bsha, lib, verdict="AGREE"):
    """Fixture record lines of README C.18-C.19 round 4 for ids (sorted): line k+1 the REVIEW line of ids[k], line
    n+k+1 its PLANT line, line 2n+k+1 its case-list review table row. Returns the lines."""
    return ([review_line(i, verdict, bsha, lib, bins_line_sha(BINS, i)) for i in ids] +
            [plant_line(i, bsha) for i in ids] + [case_line(i, decl[i]) for i in ids])


def raw_of(path):
    """The receipt path of README C.21 round 4 for a fixture's receipt path: docs/plans/proofpkg/raw/<basename>."""
    return "%s/raw/%s" % (PROOF_PKG, os.path.basename(path))


def wrap_receipt(text, name):
    """A fixture's receipt text as the raw output of a build-machine run (C.21 round 4): two comment lines before it
    (the second `# staged commit <STAGED>`), the bm-run rc line after it. Returns (text, lines added before)."""
    if not text.endswith("\n"):
        text += "\n"
    # corrected 2026-12-15 (W7-C2 round 8; README C.21 round 8; measured docs/plans/w7-c2/raw/local/
    # r8-fixtures-on-r7-20261215.txt): the producers' lines around the text (job_lines of the PASS line's bound, the
    # summary), no comment line
    bound = next((x.split("\t")[4] for x in text.split("\n") if x.startswith("PROOF\tPASS\t") and
                  len(x.split("\t")) > 4), "unbounded")
    head = ["# staged commit " + STAGED, QUEUE_LINE] + job_lines(bound)
    return "\n".join(head) + "\n" + text + SUMMARY_LINE + "\n" + bm_line(0, IMAGE, "w4runset-proof") + "\n", len(head)


def lib_sha(batch_file):
    """README C.19 round 4 (M4): every .ml and .mli file directly in the batch's directory except the batch file, and
    dune, one line `<sha256>  <name>` each in name order."""
    d = os.path.dirname(batch_file)
    me = os.path.basename(batch_file)
    out = []
    for n in sorted(os.listdir(d)):
        p = os.path.join(d, n)
        if n == me or not os.path.isfile(p):
            continue
        if n.endswith(".ml") or n.endswith(".mli") or n == "dune":
            out.append("%s  %s\n" % (sha_file(p), n))
    # corrected 2026-12-15 (W7-C2 round 5; README C.19 round 5, review-r2 R2-L6: lib_sha256 also covers the lockstep library's Pred helpers under --root; measured docs/plans/w7-c2/raw/local/r5-old-on-new-20261215.txt)
    return sha_bytes(("".join(out) + helper_lines(os.path.join(d, "..", "..", ".."))).encode("ascii"))


PRED_HELPERS = ("tools/lockstep/src/pred.ml", "tools/lockstep/src/pred.mli")


def helper_lines(root):
    """README C.19 round 5 (R2-L6): the lines lib_sha256 adds after the directory's files, one per Pred helper file
    under root: `<sha256>  <path>` or `missing  <path>`."""
    out = []
    for rel in PRED_HELPERS:
        p = os.path.join(root, rel)
        out.append("%s  %s\n" % (sha_file(p) if os.path.isfile(p) else "missing", rel))
    return "".join(out)
