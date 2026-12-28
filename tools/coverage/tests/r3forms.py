"""tools/coverage/tests/r3forms.py (W6-C3 round 3, role 乙, 2026-12-02): the input forms that tools/coverage/README.md
asks for since round 3, shared by the test files (written with tests_round3 before the tool change):
  - G1 (C.16): raw outputs in the form lockstep.exe, run038.exe and diagrun.exe print them (tools/lockstep/README.md
    H.7, tools/coverage/pred/README.md P.7.3, docs/plans/w6-c3/README.md section 3), with the counts that bind the
    coverage file (COUNTS line, rows=, RUN038 COUNTS);
  - G2 (C.23): a calibration row anchored to the raw output of a build-machine run (docs/plans/<P>/raw/<NAME> with its
    bm-runs.txt line and the env/remote/bm-run.sh rc line);
  - G4 (C.18-C.20): the table headers with a sha256 column after each record column.
No imports of the test modules (they import this one).
"""
import hashlib

import r4forms as G

PREMISES = ("passing", "same-build", "same-ops", "v-differ", "halted")  # P.7.3, in its order
# corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the round-4 headers (bin_sha256; staged)
CASES_H, REVIEWED_H, CHANGES_H, CALIB_H = G.CASES_H, G.REVIEWED_H, G.CHANGES_H, G.CALIB_H
IMAGE = "sha256:" + "fc7d60f1733422ebb99951c71badc854d6be5f6f9fef6bae492b2e597d6035ca"


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def counts_line(compared, mismatches=0, model_only=0):
    """H.7 COUNTS line."""
    return ("COUNTS compared_cycles=%d model_only_cycles=%d items_total=%d items_per_cycle_min=100 "
            "items_per_cycle_max=100 dout_compares=10 mismatch_cycles=%d" % (compared, model_only, compared * 100, mismatches))


def lockstep_raw(run, md5, rtl, rows=1000, compared=None, mismatches=0, model_only=0, result=None, counts=True):
    """lockstep.exe run's stdout (H.7): header, a FIRST-MISMATCH block if mismatches, COUNTS, RESULT (last).
    Returns (text, RESULT line number)."""
    compared = rows if compared is None else compared
    # corrected 2026-12-15 (W7-C2 round 5; README C.16 round 5, review-r2 R2-M2: a raw header's build words equal the file's build lines): the header names the file's build in lockstep.exe's and diagrun.exe's forms
    lines = ["LOCKSTEP run=%s stim=s/%s.stim md5=%s rtl=%s seed=- build=fifo_depth=8 pkt_hw=7 latch_present=1 shd_present=1 init_rtl=1 follow_rtl=0 rec_depth_log2=9 rows=%d faults=none"
             % (run, run, md5, rtl, rows)]
    if mismatches:
        lines += ["FIRST-MISMATCH row=5 cycle=2 items=1",
                  "  MISMATCH row=5 cycle=2 item=core0.PC model=0x001 rtl=0x002 rtl-source=pc"]
    if counts:
        lines.append(counts_line(compared, mismatches, model_only))
    if result is None:
        if mismatches:
            result = "RESULT MISMATCH (first at row 5, cycle 2; %d mismatching cycles of %d compared)" % (
                mismatches, compared)
        else:
            result = "RESULT 0 mismatches (%d cycles, 100 fields per cycle, 10 DOUT compares)" % compared
    lines += result.split("\n")
    return "\n".join(lines) + "\n", len(lines) - len(result.split("\n")) + 1


def model_only_raw(run, md5, rows=1000, result=None):
    """diagrun.exe's raw output (docs/plans/w6-c3/README.md section 3). Returns (text, RESULT line number)."""
    res = result or "RESULT PASS (%d rows)" % rows
    # corrected 2026-12-15 (W7-C2 round 5; README C.16 round 5, review-r2 R2-M2: a raw header's build words equal the file's build lines): the header names the file's build in lockstep.exe's and diagrun.exe's forms
    return "MODEL-ONLY-RUN run=%s stim=s/%s.stim md5=%s build=fifo_depth=8,pkt_hw=7,latch_present=1,shd_present=1,init_rtl=1,follow_rtl=0,rec_depth_log2=9 rows=%d\n%s\n" % (run, run, md5, rows, res), 2


def pair_raw(run_a, run_b, md5a, md5b, rows=1000, result="RUN038 RESULT HIT pair compared", premises=None,
             inputs=None):
    """run038.exe's stdout (P.7.3). premises: [(name, word)]; inputs: {"A"|"B": extra words replacing the defaults}.
    Returns (text, RESULT line number)."""
    def inp(ab, run, md5):
        words = (inputs or {}).get(ab) or "rows=%d verdict=PASS mismatches=0 compared=%d" % (rows, rows)
        return "RUN038 INPUT %s run=%s stim=s/%s.stim md5=%s %s" % (ab, run, ab.lower(), md5, words)
    prem = premises if premises is not None else [(p, "OK") for p in PREMISES]
    lines = [inp("A", run_a, md5a), inp("B", run_b, md5b)]
    lines += ["RUN038 PREMISE %s %s detail" % (p, w) for p, w in prem]
    lines += ["RUN038 COUNTS rows=%d v_rows_differ=990 items_compared=9 exempt_differ=3" % rows, result]
    return "\n".join(lines) + "\n", len(lines)


def calib_texts(tool_sha, name="r6job-20261202000000.txt", prefix="R6| ", rc=0, extra_r6=(), bm_line=True,
                bm_rc=0, bm_before=False):
    """The raw output of a build-machine R6 run as docs/plans/w6-c3/bmrun2.sh keeps it (bm-run.sh's stdout after the
    wrapper's comment lines) and its bm-runs.txt line. Returns (raw text, tool_line, result_line, bm-runs line).
    corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): the round-4 form: the line `# staged commit <G.STAGED>` (in place of the start line, so that the TOOL
    line stays line 4), the seven CHECK lines before the SUMMARY line, `staged=<G.STAGED>` in the bm-runs line; the
    RESULT line is line 13 (was 6)."""
    bm = "bm-run: container rc=%d lock_wait_s=10 wall_s=600 image=%s name=w4runset-test" % (rc, IMAGE)
    lines = ["# docs/plans/r6pkg run w4runset-test: R6", "# staged commit " + G.STAGED,
             "JOBR2-STEP R6 rc=0 wall_s=600"]
    if bm_line and bm_before:
        lines.append(bm)
    lines.append(prefix + "R6 TOOL sha256=" + tool_sha)
    t = len(lines)
    lines += [prefix + "R6 CHECK %s red=OK green=OK" % c for c in G.R6_CHECKS]
    lines.append(prefix + "R6 SUMMARY checks=7 red_ok=7 green_ok=7 c_groups=9 c_bins=15")
    lines += list(extra_r6)
    lines.append(prefix + "R6 RESULT PASS")
    r = len(lines)
    lines.append("JOBR2 OK R6: R6 SUMMARY checks=7 red_ok=7 green_ok=7; R6 TOOL sha256=" + tool_sha)
    if bm_line and not bm_before:
        lines.append(bm)
    lines.append("# cleanup rc=0: bm-run: removed /work/w4runset-test")
    rec = ("2026-12-02T00:00:00Z  w4runset-test  head 0123456789ab  staged=%s  image fc7d60f17334  limit_s=100  rc=%d  "
           "wall_s=600  lock_wait_s=10  cleanup_rc=0  raw/%s  R6 again  SUMMARY: R6 RESULT PASS" % (G.STAGED, bm_rc, name))
    return "\n".join(lines) + "\n", t, r, rec


def counts_of(result, mismatches=0, rows=1000):
    """(compared_cycles, model_only_cycles, mismatch_cycles) of a raw output consistent with its RESULT line (H.7);
    for a RESULT line without numbers: (rows, 0, mismatches)."""
    import re
    first = result.split("\n")[0]
    m = re.search(r"; ([0-9]+) cycles compared, ([0-9]+) model-only$", first)
    if first.startswith("RESULT MODEL-ONLY from ") and m:
        return int(m.group(1)), int(m.group(2)), 0
    m = re.fullmatch(r"RESULT MISMATCH \(first at row [0-9]+, cycle [0-9]+; ([0-9]+) mismatching cycles of ([0-9]+) "
                     r"compared\)", first)
    if m:
        return int(m.group(2)), 0, int(m.group(1))
    m = re.match(r"RESULT 0 mismatches \(([0-9]+) cycles", first)
    if m:
        return int(m.group(1)), 0, 0
    return rows, 0, mismatches


def ref_sha(root, ref):
    """sha256 of the record file of <path>:<line> under root (64 zeros if it does not exist)."""
    import os
    p = os.path.join(str(root), ref.rsplit(":", 1)[0])
    if not os.path.isfile(p):
        return "0" * 64
    with open(p, "rb") as f:
        return sha_bytes(f.read())


def add_shas(kind, row, root):
    """A table row given in the round-2 form (cases 3, reviewed 9, changes 7 fields) with the round-3 sha256 column
    after each record column (the record files' sha256 under root); other rows unchanged.
    corrected 2026-12-03 (W6-C3 round 4; README C.18-C.21, C.23 round 4 (review H1, H2, M3, M5; ruling W6-64 X1); measured docs/plans/w6-c3/raw/local/r4-old-on-new-20261203.txt: the old suites fail on the round-4 tool for the old fixture forms): and with the round-4 column bin_sha256 (the id's current bins.tsv line, G.bins_line_sha) after cases,
    lib_sha256 and new_sha256; a row in the round-3 form (cases 4, reviewed 11, changes 10 fields) gets that column."""
    f = row.split("\t")
    if kind == "cases" and len(f) == 3:
        f.append(ref_sha(root, f[2]))
    elif kind == "reviewed" and len(f) == 9:
        f = f[:8] + [ref_sha(root, f[7]), f[8], ref_sha(root, f[8])]
    elif kind == "changes" and len(f) == 7:
        f = f[:5] + [ref_sha(root, f[4]), f[5], ref_sha(root, f[5]), f[6], ref_sha(root, f[6])]
    at = {"cases": (4, 2), "reviewed": (11, 4), "changes": (10, 3)}[kind]
    if len(f) == at[0]:
        f.insert(at[1], G.bins_line_sha(G.BINS, f[0]) if f[0] in G.BIN_IDS else "0" * 64)
    return "\t".join(f)
