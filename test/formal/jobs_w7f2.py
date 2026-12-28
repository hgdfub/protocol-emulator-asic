"""W7-F2 job table (role 壬; test/formal/README.md section 12): top-level properties P7, T5, P8, F-PASSIVE, H-FREEZE with
RUN-036, LONG-010 with LAT-022 and P3 on the product chip view. Registered in jobs.py by one import line. Statements:
test/formal/props/<p>.md (committed before the bindings, 448c8fb4). Effort floor: docs/plans/w7-f2/EFFORT.txt (written
before the first unbounded or deep attempt). PIN-034 is the structural script test/formal/cone_pin034.py (not a job).

Setups. FREE = every register and memory word arbitrary, no assume: a property that relates one state (or a few
consecutive states) to the next and holds from FREE holds in every reachable state, so `prove` from FREE is the
unbounded proof (no reset assume to audit). RESET = @ASSUME-RESET (rst_n low in step 0). Covers run in the same setup
as the proof they belong to (W定5 (c))."""
import os

from jobs import job, SMT, PDR, SNAPSHOTS

BMC3 = "abc bmc3"
P7, T5, P8, FP = "props/p7.svh", "props/t5.svh", "props/p8.svh", "props/fpassive.svh"
HF, WR, P3 = "props/hfreeze.svh", "props/wrap.svh", "props/p3.svh"
P7R = "props/p7rst.svh"  # (RST) alone (run w7f2-b3: P7_RST_ONLY on p7.svh failed the bound-name check)
STR = "props/p7t5_str.svh"  # P7/T5 strengthening lemmas (assertions only), after the k=8 CTI of run w7f2-b2r


def f2(name, props, mode, depth, expect, init, **kw):
    return job(name, "w7f2", "chip", mode, depth, expect, init=init, props=props, timeout=kw.pop("timeout", 3600), **kw)


F2_JOBS = [
    # ---- P7 (p7.md): (RST) in every state with no clock edge (FREE, depth 1: step 0 has had no clock edge) ----
    f2("f2_p7_rst_free", [P7R], "prove", 1, "pass", "FREE"),
    f2("f2_p7_rst_cover_free", [P7R], "cover", 1, "cover", "FREE"),
    f2("f2_p7_rst_me_free", [P7R], "bmc", 1, "fail", "FREE", plant="w7f2_p7_rst_oe",
       tag="P7-RST", label="red check of @P7-RST"),
    # ---- P7 and T5 from RESET (both are claims on the scrub window; one view carries both) ----
    f2("f2_p7t5_bmc_reset", [P7, T5], "bmc", 24, "pass", "RESET"),
    f2("f2_p7t5_cover_reset", [P7, T5], "cover", 12, "cover", "RESET"),
    f2("f2_p7_me_run_reset", [P7], "bmc", 8, "fail", "RESET", plant="w7f2_p7_run_reset", tag="P7-HALT"),
    f2("f2_p7_me_miso", [P7], "bmc", 12, "fail", "RESET", plant="w7f2_p7_miso_high", tag="P7-MISO-A|P7-MISO-B"),
    f2("f2_t5_me_skip", [T5], "bmc", 12, "fail", "RESET", plant="w7f2_t5_skip_addr", tag="T5-WRITE|T5-ALL"),
    # W定5 (d): @ASSUME-RESET removed (FREE): the window is counted from a reset the trace contains, so the assume is
    # expected unnecessary for the BMC (reported as such)
    f2("f2_p7t5_audit_reset_bmc", [P7, T5], "bmc", 16, "pass", "FREE", label="audit: @ASSUME-RESET removed"),
    # unbounded attempts (EFFORT.txt): k-induction and PDR from RESET
    f2("f2_p7t5_kind_reset", [P7, T5], "prove", 8, "pass", "RESET", timeout=3600),
    f2("f2_p7t5_pdr_reset", [P7, T5], "prove", 8, "pass", "RESET", engine=PDR, timeout=7200),
    # EFFORT.txt "one retry with k = 16 and the strengthening" (after the k = 8 UNKNOWN of run w7f2-b2r): lemmas of p7t5_str.svh
    f2("f2_p7t5_kind_str", [P7, T5, STR], "prove", 16, "pass", "RESET", defines=["P7T5_STRENGTHEN"], timeout=1800),
    # the required depth (depths-draft §5: P7 260, T5 260) and the cover of the deepest event at depth 259
    f2("f2_p7t5_bmc260", [P7, T5], "bmc", 260, "pass", "RESET", timeout=13800),
    # round 3: timeout 10800 s (was 11400, then 5400; run w7f2-b6r took 3523 s; r3a probes projected 8673 s), run alone in one occupation (batch D)
    f2("f2_p7t5_bmc3_260", [P7, T5], "bmc", 260, "pass", "RESET", engine=BMC3, timeout=10800),
    f2("f2_p7t5_cover259", [P7, T5], "cover", 259, "cover", "RESET", defines=["P7_DEEP", "T5_DEEP"], timeout=13800),

    # ---- P8 (p8.md): the equivalence in every state; k-induction from RESET as the statement's method ----
    f2("f2_p8_prove_free", [P8], "prove", 1, "pass", "FREE"),
    f2("f2_p8_cover_free", [P8], "cover", 1, "cover", "FREE"),
    f2("f2_p8_me_free", [P8], "bmc", 1, "fail", "FREE", plant="w7f2_p8_extra_src", tag="P8-EQ"),
    f2("f2_p8_me_reset", [P8], "bmc", 4, "fail", "RESET", plant="w7f2_p8_extra_src", tag="P8-EQ"),
    # bug finding from the after-load start (W定13), P8 and F-PASSIVE in one view
    f2("f2_p8fp_bmc_run", [P8, FP], "bmc", 24, "pass", "POSTLOAD_RUN", timeout=7200),
    f2("f2_p8fp_cover_run", [P8, FP], "cover", 24, "cover", "POSTLOAD_RUN", timeout=7200),
    f2("f2_p8_kind_reset", [P8], "prove", 2, "pass", "RESET"),
    f2("f2_p8_cover_reset", [P8], "cover", 4, "cover", "RESET"),

    # ---- F-PASSIVE (fpassive.md) (A), (B) in every state ----
    f2("f2_fp_prove_free", [FP], "prove", 1, "pass", "FREE"),
    f2("f2_fp_cover_free", [FP], "cover", 1, "cover", "FREE"),
    f2("f2_fp_me_free", [FP], "bmc", 1, "fail", "FREE", plant="w7f2_fp_oe_gate", tag="FP-A|FP-B"),
    f2("f2_fp_me_run", [FP], "bmc", 24, "fail", "POSTLOAD_RUN", plant="w7f2_fp_oe_gate", tag="FP-A|FP-B", timeout=7200),

    # ---- LONG-010, LAT-022 (wrap.md): one-step relations in every state, covers at the wrap ----
    f2("f2_wrap_prove_free", [WR], "prove", 2, "pass", "FREE"),
    f2("f2_wrap_cover_free", [WR], "cover", 2, "cover", "FREE"),
    f2("f2_wrap_me_long", [WR], "bmc", 2, "fail", "FREE", plant="w7f2_long010_saturate", tag="LONG010-STEP"),
    f2("f2_wrap_me_lat", [WR], "bmc", 2, "fail", "FREE", plant="w7f2_lat022_off_by_one", tag="LAT022-TAKE"),
    f2("f2_wrap_kind_reset", [WR], "prove", 2, "pass", "RESET"),
    f2("f2_wrap_cover_reset", [WR], "cover", 4, "cover", "RESET"),

    # ---- P3 (p3.md): (A), (B) with @ASSUME-PADMODEL, (C-OUT), (C-IN), (D) in every state ----
    f2("f2_p3_prove_free", [P3], "prove", 3, "pass", "FREE"),
    f2("f2_p3_cover_free", [P3], "cover", 3, "cover", "FREE"),
    f2("f2_p3_me_free", [P3], "bmc", 3, "fail", "FREE", plant="w7f2_p3_sync_short", tag="P3-A|P3-B"),
    f2("f2_p3_me_reset", [P3], "bmc", 8, "fail", "RESET", plant="w7f2_p3_sync_short", tag="P3-A|P3-B"),
    f2("f2_p3_audit_padmodel", [P3], "bmc", 3, "fail", "FREE", defines=["P3_NO_PADMODEL"], tag="P3-B",
       label="audit: @ASSUME-PADMODEL removed"),
    # the same audit with (B) alone (run w7f2-b3: the audit above with every clause reached TIMEOUT 3600 s at step 0)
    f2("f2_p3_audit_padmodel_b", [P3], "bmc", 3, "fail", "FREE", defines=["P3_NO_PADMODEL", "P3_B_ONLY"], tag="P3-B",
       label="audit: @ASSUME-PADMODEL removed, (B) alone", timeout=1800),
    f2("f2_p3_b_free", [P3], "prove", 3, "pass", "FREE", defines=["P3_B_ONLY"], timeout=1800,
       label="(B) alone in every state, with @ASSUME-PADMODEL"),
    f2("f2_p3_kind_reset", [P3], "prove", 3, "pass", "RESET"),
    f2("f2_p3_cover_reset", [P3], "cover", 4, "cover", "RESET"),

    # ---- H-FREEZE (hfreeze.md): the one-step hold in every state; RUN-036 ran0-rbout0 from RESET ----
    f2("f2_hf_prove_free", [HF], "prove", 2, "pass", "FREE", defines=["HF_NO_RB0"]),
    f2("f2_hf_cover_free", [HF], "cover", 2, "cover", "FREE", defines=["HF_NO_RB0"]),
    # run w7f2-b4: the FREE one-step check fails on an unreachable state (core1 NCO_CTL with unstored bits [7:1] non-zero,
    # cleared by the next edge), so FREE is not a proof setup for H-FREEZE; the RESET fallback of EFFORT.txt:
    f2("f2_hf_kind_reset", [HF], "prove", 2, "pass", "RESET", defines=["HF_NO_RB0"], timeout=1800),
    f2("f2_hf_pdr_reset", [HF], "prove", 2, "pass", "RESET", engine=PDR, defines=["HF_NO_RB0"], timeout=3600),
    f2("f2_hf_me1_free", [HF], "bmc", 2, "fail", "FREE", defines=["HF_NO_RB0"], plant="w7f2_hf_nco_halted", tag="HF-REG"),
    f2("f2_hf_me2_free", [HF], "bmc", 2, "fail", "FREE", defines=["HF_NO_RB0"], plant="w7f2_hf_nco_first", tag="HF-REG"),
    # the same minimum examples as reachable traces from the after-load start POSTLOAD_REJ1 (every core HALTED, scrub done)
    f2("f2_hf_bmc_rej1", [HF], "bmc", 24, "pass", "POSTLOAD_REJ1", defines=["HF_NO_RB0"], timeout=7200),
    # round 3: cover_assert on (as the NCO cover jobs, round 2), so its model keeps the assertions' cone for the load comparison
    f2("f2_hf_cover_rej1", [HF], "cover", 24, "cover", "POSTLOAD_REJ1", defines=["HF_NO_RB0"], opts=("cover_assert on",), timeout=7200),
    f2("f2_hf_me1_rej1", [HF], "bmc", 24, "fail", "POSTLOAD_REJ1", defines=["HF_NO_RB0"], plant="w7f2_hf_nco_halted",
       tag="HF-REG", timeout=7200),
    f2("f2_hf_me2_rej1", [HF], "bmc", 24, "fail", "POSTLOAD_REJ1", defines=["HF_NO_RB0"], plant="w7f2_hf_nco_first",
       tag="HF-REG", timeout=7200),
    f2("f2_rb0_kind_reset", [HF], "prove", 4, "pass", "RESET", defines=["HF_RB0_ONLY", "HF_RB0_LEMMAS"]),
    f2("f2_rb0_pdr_reset", [HF], "prove", 4, "pass", "RESET", engine=PDR, defines=["HF_RB0_ONLY"], timeout=7200),
    f2("f2_rb0_cover_reset", [HF], "cover", 4, "cover", "RESET", defines=["HF_RB0_ONLY"]),
    f2("f2_rb0_me_reset", [HF], "bmc", 10, "fail", "RESET", defines=["HF_RB0_ONLY"], plant="w7f2_rb0_drive",
       tag="RB0-MASK|RB0-ALL"),
    f2("f2_rb0_audit_reset", [HF], "bmc", 1, "fail", "FREE", defines=["HF_RB0_ONLY"], tag="RB0-MASK|RB0-ALL",
       label="audit: @ASSUME-RESET removed"),
]

# ---- W7-F2 round 2 (docs/plans/w7-f2/ROUND2.md; effort floor EFFORT.txt "round 2", written before these runs) ----
# After-load starts with core0's NCO configured (ROUND2.md item 4; README section 2; v1:260 load comparison of README 2.5
# on the cover jobs f2_ncoa_cover, f2_ncob_cover). Host script (isa A.6.3-A.6.5, D_spi = 8, frames from cycle 300 as
# SCRIPT_P6): WPROG core0 pc 0 = NOP (0x2500), NOP, 0x0000 (ILLEGAL: trap, ILL, halt, latch FW 0x40; isa §4.21, §8.9.2);
# WCFG core0 a = 0x02 NCO_PER_L = 0x0300 (period 3.0 in 16.8, isa §2.6, §2.15 row 0x02: the accumulator then changes in
# every running cycle); CTRL core0 START. POSTLOAD_NCOA starts after frame 1 (the period write's OP comes after the
# start: every core HALTED, scrub done); POSTLOAD_NCOB after frame 2 (core0 starts after the start, runs NOP, NOP, traps,
# halts). Both: driver window 16 cycles, then every pin free.
SCRIPT_NCO = [
    [0x10, 0x00, 0x25, 0x00, 0x25, 0x00, 0x00, 0x00],  # 0 WPROG core0 pc 0: NOP; NOP; 0x0000 (illegal)
    [0x20, 0x02, 0x03, 0x00],                          # 1 WCFG core0 a=0x02 NCO_PER_L = 0x0300
    [0x30, 0x01],                                      # 2 CTRL core0 START
]
SNAPSHOTS["POSTLOAD_NCOA"] = dict(frames=SCRIPT_NCO, first=300, frame=1, offset=1, drive_after=16)
SNAPSHOTS["POSTLOAD_NCOB"] = dict(frames=SCRIPT_NCO, first=300, frame=2, offset=1, drive_after=16)
CA = ("cover_assert on",)  # a cover job keeps the assertions in its model, so the load comparison is judged on the
                           # state the BMC jobs of the same start use (ROUND2.md item 1). Measured (runs w7f2-r2c SEM,
                           # w7f2-r2d smtbmc source): smtbmc checks the kept assertions only on the trace it writes for
                           # each reached cover, and does not assume them in the search; a cover_assert job is not a
                           # check of any assertion and no receipt counts it as one (W7-F2 round 3, ROUND3.md item 5)
HOP_TOP = "props/w7f2_hop_top.sv"
_HERE = os.path.dirname(os.path.abspath(__file__))
HOP_KEEP = open(os.path.join(_HERE, "props", "w7f2_hop_keep.txt")).read().split()
HOP_PART = dict(top="w7f2_hop_top", copies=["a", "b"], keep=HOP_KEEP, shared=False, plant_b=None)

F2_R2_JOBS = [
    # item 1 support: nothing here (P6 jobs are jobs.py's)
    # item 2: P7/T5 deepest-event cover at depth 259 without VCD traces (b7 ended at the 7 GiB limit while writing them);
    # the probe first (MAIN-NOTE-20261211-probe.txt): same engine, netlist and options, depth 40, 900 s; its deep covers
    # are unreachable at depth 40, so its verdict is WRONG by design and only its time per step and memory are read
    f2("f2_p7t5_cover259_probe", [P7, T5], "cover", 40, "cover", "RESET", defines=["P7_DEEP", "T5_DEEP"], timeout=900,
       opts=("vcd off",), label="probe (deep covers unreachable at depth 40; time and memory only)"),
    f2("f2_p7t5_cover259_nv", [P7, T5], "cover", 259, "cover", "RESET", defines=["P7_DEEP", "T5_DEEP"], timeout=4200,
       opts=("vcd off",)),
    # item 3: LONG-010 red reachable from RESET (the counter skips 4); LAT-022 red reachable from POSTLOAD_NCOB (the
    # trap's latch take stores CNT + 1)
    f2("f2_wrap_me_long_reset", [WR], "bmc", 12, "fail", "RESET", plant="w7f2_long010_skip3", tag="LONG010-STEP"),
    f2("f2_wrap_bmc_ncob", [WR], "bmc", 32, "pass", "POSTLOAD_NCOB", timeout=3600),
    f2("f2_wrap_me_lat_ncob", [WR], "bmc", 32, "fail", "POSTLOAD_NCOB", plant="w7f2_lat022_off_by_one", tag="LAT022-TAKE",
       timeout=3600),
    # batch r2c: the wrap view alone from POSTLOAD_NCOB as a cover job, for the load comparison of that view's start
    f2("f2_wrap_cover_ncob", [WR], "cover", 32, "cover", "POSTLOAD_NCOB", opts=CA, timeout=3600),
    # item 4: H-FREEZE from the NCO starts: bug-finding BMC, covers of the premises (with the start facts), minimum
    # examples (ME1 NCO counts while halted: from NCOA, after the period write; ME2 NCO counts in the first halted cycle:
    # from NCOB, after core0's trap). The cover jobs carry both views (HF and, for NCOB, wrap) with cover_assert on.
    f2("f2_ncoa_cover", [HF], "cover", 32, "cover", "POSTLOAD_NCOA", defines=["HF_NO_RB0"], opts=CA, timeout=3600),
    f2("f2_ncob_cover", [HF, WR], "cover", 32, "cover", "POSTLOAD_NCOB", defines=["HF_NO_RB0"], opts=CA, timeout=3600),
    f2("f2_hf_bmc_ncoa", [HF], "bmc", 32, "pass", "POSTLOAD_NCOA", defines=["HF_NO_RB0"], timeout=3600),
    f2("f2_hf_bmc_ncob", [HF], "bmc", 32, "pass", "POSTLOAD_NCOB", defines=["HF_NO_RB0"], timeout=3600),
    f2("f2_hf_me1_ncoa", [HF], "bmc", 32, "fail", "POSTLOAD_NCOA", defines=["HF_NO_RB0"], plant="w7f2_hf_nco_halted",
       tag="HF-REG", timeout=3600),
    f2("f2_hf_me2_ncob", [HF], "bmc", 32, "fail", "POSTLOAD_NCOB", defines=["HF_NO_RB0"], plant="w7f2_hf_nco_first",
       tag="HF-REG", timeout=3600),
    # item 5: P3 from the load-compared POSTLOAD_RUN (bug finding and covers, @COVER-PADMODEL with the pad-model assume in
    # force); the RESET-drop audit as a bounded BMC of the RESET setup with @ASSUME-RESET left out
    f2("f2_p3_bmc_run", [P3], "bmc", 24, "pass", "POSTLOAD_RUN", timeout=3600),
    f2("f2_p3_cover_run", [P3], "cover", 24, "cover", "POSTLOAD_RUN", opts=CA, timeout=3600),
    f2("f2_p3_audit_reset", [P3], "bmc", 4, "fail", "RESET", defines=["P3_NO_RESET_ASSUME"],
       tag="P3-A|P3-B|P3-COUT|P3-CIN|P3-PADF|P3-VIS|P3-CODES", timeout=1800, label="audit: @ASSUME-RESET removed"),
    # item 6: RUN-036 halted-OP lemma, two-copy miter (V-PART), FREE, depth 2 = every pair of states and its successor
    job("f2_hop_free", "w7f2", "part", "bmc", 2, "pass", init="FREE", props=[HOP_TOP], part=HOP_PART, timeout=1800),
    job("f2_hop_cover_free", "w7f2", "part", "cover", 2, "cover", init="FREE", props=[HOP_TOP], part=HOP_PART,
        timeout=1200),
    job("f2_hop_me_free", "w7f2", "part", "bmc", 2, "fail", init="FREE", props=[HOP_TOP], part=HOP_PART,
        plant="w7f2_hop_vis_gate", tag="HOP-REG", timeout=1200,
        label="minimum example, arbitrary-state counterexample (FREE pair of states)"),
]
F2_JOBS += F2_R2_JOBS

# ---- W7-F2 round 3 (docs/plans/w7-f2/ROUND3.md; effort floor EFFORT.txt "ROUND 3", written before these runs). Every W7-F2
# job of round 3 runs through test/formal/f2_pin.py (per-pin binding check, item 1) on pin cd8edb4b.
# Probes (ruling W7-106): at depths 40 and 80, same engine, netlist and options as the long job, first in the long job's
# own occupation; the batch script projects time (power law through the two probes) and memory (line through them) to
# the long job's depth and starts it only if the projection fits the occupation (4 h) and 6144 MiB RSS. A cover probe's
# deep covers are unreachable at its depth, so its verdict is WRONG by design; only its time and memory are read.
VO = ("vcd off",)
F2_R3_JOBS = [
    f2("f2_p7t5_cover259_probe80", [P7, T5], "cover", 80, "cover", "RESET", defines=["P7_DEEP", "T5_DEEP"], timeout=900,
       opts=VO, label="probe (deep covers unreachable at depth 80; time and memory only)"),
    f2("f2_p7t5_bmc3_probe40", [P7, T5], "bmc", 40, "pass", "RESET", engine=BMC3, timeout=900, label="probe of f2_p7t5_bmc3_260"),
    f2("f2_p7t5_bmc3_probe80", [P7, T5], "bmc", 80, "pass", "RESET", engine=BMC3, timeout=900, label="probe of f2_p7t5_bmc3_260"),
    # item 4 (a): @COVER-PADMODEL (the antecedent of @ASSUME-PADMODEL) in the proof's own setup (RESET, both assumes in
    # force). A pad can be driven only after an accepted OP: BUSY is sampled when CS_n falls (isa:10200, 10650), so the
    # first OP-issuing frame begins at R+256 or later (R+256 = step 259, run w7f2-r2b's @COVER-P7_SCRUB255 at step 258),
    # and the shortest such frame, WCFG chip OSEL_UIO_A = 13 (ATTN: oe = NOT LISTEN, isa §9.6), has 32 bits, each at
    # least two cycles through the SCK synchronizer: the cover is expected near step 330; depth 360
    f2("f2_p3_cover_reset_probe40", [P3], "cover", 40, "cover", "RESET", opts=VO, timeout=900,
       label="probe (@COVER-PADMODEL unreachable at depth 40; time and memory only)"),
    f2("f2_p3_cover_reset_probe80", [P3], "cover", 80, "cover", "RESET", opts=VO, timeout=900,
       label="probe (@COVER-PADMODEL unreachable at depth 80; time and memory only)"),
    f2("f2_p3_cover_reset_deep", [P3], "cover", 360, "cover", "RESET", opts=VO, timeout=7200),
]
# item 3: the RESET-drop audit of P3 on the P3 clauses. Dropping @ASSUME-RESET from the RESET setup leaves FREE with
# @ASSUME-PADMODEL; the helper @P3-CODES (INIT_RESET only, a strengthening lemma, not a P3 clause) is then absent. Each
# clause group alone (P3_SKIP_* switches), BMC from FREE at the depth of its history (A, B: 3; COUT, CIN: 2; PADF, VIS:
# 1), which covers every state. Declared outcome FAIL (W定5 (d): the drop must give a counterexample); a PASS is the
# finding "this clause holds in every state without the RESET assume".
P3_CLAUSES = ("A", "B", "COUT", "CIN", "PADF_UIO", "PADF_UO", "VIS")


def p3_only(*keep):
    return ["P3_SKIP_" + c for c in P3_CLAUSES if c not in keep]


for _n, _k, _d, _tag in (("a", ("A",), 3, "P3-A"), ("b", ("B",), 3, "P3-B"), ("c", ("COUT", "CIN"), 2, "P3-COUT|P3-CIN"),
                         ("vis", ("VIS",), 1, "P3-VIS"), ("padf_uo", ("PADF_UO",), 1, "P3-PADF"),
                         ("padf_uio", ("PADF_UIO",), 1, "P3-PADF")):
    F2_R3_JOBS.append(f2(f"f2_p3_audit_reset_{_n}", [P3], "bmc", _d, "fail", "FREE", defines=p3_only(*_k), tag=_tag,
                         timeout=1200, label=f"audit: @ASSUME-RESET removed, {'+'.join(_k)} alone (PASS = finding)"))
# run w7f2-r3b: f2_p3_audit_reset_padf_uio (smtbmc yices, depth 1) TIMEOUT at 1200 s, no answer; the same audit with
# abc bmc3 (EFFORT.txt round 3: the next attempt for a clause that times out)
F2_R3_JOBS.append(f2("f2_p3_audit_reset_padf_uio_bmc3", [P3], "bmc", 1, "fail", "FREE", engine=BMC3,
                     defines=p3_only("PADF_UIO"), tag="P3-PADF", timeout=3600,
                     label="audit: @ASSUME-RESET removed, PADF_UIO alone, abc bmc3 (PASS = finding)"))
# run w7f2-r3f2 (bm2): abc bmc3 ERROR before any check ("aig: ERROR: Design contains 'x' or 'z' bits": the variable
# index of p3_uio_f yields x fill out of range; the abc path has no setundef). Next: smtbmc with a longer timeout and
# smtbmc with the other solvers, one job each (one combinational step, so no shallower probe exists; W定9 bounds:
# timeout 12600 s, --memory 6g)
for _sfx, _eng in (("long", "smtbmc yices"), ("btor", "smtbmc boolector"), ("bwz", "smtbmc bitwuzla"), ("z3", "smtbmc z3")):
    F2_R3_JOBS.append(f2(f"f2_p3_audit_reset_padf_uio_{_sfx}", [P3], "bmc", 1, "fail", "FREE", engine=_eng,
                         defines=p3_only("PADF_UIO"), tag="P3-PADF", timeout=12600,
                         label=f"audit: @ASSUME-RESET removed, PADF_UIO alone, {_eng} (PASS = finding)"))
F2_JOBS += F2_R3_JOBS

# the shallow set of batch 2 (everything but the deep and the PDR attempts)
F2_DEEP = {"f2_p7t5_bmc260", "f2_p7t5_bmc3_260", "f2_p7t5_cover259", "f2_p7t5_pdr_reset", "f2_rb0_pdr_reset", "f2_hf_pdr_reset"}
F2_SHALLOW = [j["name"] for j in F2_JOBS if j["name"] not in F2_DEEP]

# ---- W7-F2 round 4 (docs/plans/w7-f2/ROUND4.md item 2; final pin 4d5de8f5; effort floor EFFORT.txt "ROUND 4", written
# before these runs). P3 without the RESET assume: each P3 clause group alone, BMC from FREE at the depth of its history
# window (A, B: 3; COUT + CIN: 2; PADF uo, PADF uio, VIS: 1), which checks the clause in every state; @ASSUME-PADMODEL in
# force; @ASSUME-RESET and the helper @P3-CODES are absent (they exist only under INIT_RESET). The same views as round 3's
# RESET-drop audits f2_p3_audit_reset_*, here with the proof's declared outcome (pass). PADF uio with smtbmc boolector and
# smtbmc bitwuzla (smtbmc yices gave no answer in 1200 s in run w7f2-r3b). The helper @P3-CODES keeps the RESET setup
# (f2_p3_kind_reset); its RESET-drop audit is f2_p3_audit_reset (FAIL @P3-CODES at step 0 in rounds 2-3).
F2_R4_JOBS = []
for _n, _k, _d, _eng in (("a", ("A",), 3, SMT), ("b", ("B",), 3, SMT), ("c", ("COUT", "CIN"), 2, SMT),
                         ("vis", ("VIS",), 1, SMT), ("padf_uo", ("PADF_UO",), 1, SMT),
                         ("padf_uio_btor", ("PADF_UIO",), 1, "smtbmc boolector"),
                         ("padf_uio_bwz", ("PADF_UIO",), 1, "smtbmc bitwuzla")):
    F2_R4_JOBS.append(f2(f"f2_p3_free_{_n}", [P3], "bmc", _d, "pass", "FREE", engine=_eng, defines=p3_only(*_k),
                         timeout=1800, label=f"P3 {'+'.join(_k)} in every state (FREE, history depth {_d}), no RESET assume"))
F2_JOBS += F2_R4_JOBS

# ---- W7-F2 round 5 (docs/plans/w7-f2/ROUND5.md; owner Q24 (a), ruling W7-146; effort floor EFFORT.txt "ROUND 5", written
# before these runs; final pin 4d5de8f5). RUN-036 HOP, W定5 (e) from RESET: props/w7f2_hop_top.sv carries @ASSUME-RESET
# (INIT_RESET only, rst_n shared by both copies, the one assume the owner approved) and its pairing cover @COVER-RESET.
# The red needs both copies past the scrub (R + 256) and one accepted WCFG of OSEL_UO_A: about 330-340 steps from RESET.
# Probes (W7-106) of the deep jobs first, in their own bm2 job; the plant's probes cannot be red below ~330, so their
# declared outcome is pass and only their time, memory and bmc3's per-frame log are read. Audit (W定5 (d)): dropping
# @ASSUME-RESET gives the FREE start (f2_hop_me_free: red at step 1 from an arbitrary pair of states; f2_hop_free: PASS).
_HOPV = "w7f2_hop_vis_gate"
F2_R5_JOBS = [
    job("f2_hop_cover_reset", "w7f2", "part", "cover", 6, "cover", init="RESET", props=[HOP_TOP], part=HOP_PART,
        timeout=1800, label="the RESET setup's cover (@COVER-RESET, pairing of @ASSUME-RESET)"),
    job("f2_hop_me_reset_probe40", "w7f2", "part", "bmc", 40, "pass", init="RESET", props=[HOP_TOP], part=HOP_PART,
        engine=BMC3, plant=_HOPV, timeout=1800, label="probe of f2_hop_me_reset (no red below ~330; time and memory only)"),
    job("f2_hop_me_reset_probe80", "w7f2", "part", "bmc", 80, "pass", init="RESET", props=[HOP_TOP], part=HOP_PART,
        engine=BMC3, plant=_HOPV, timeout=7200, label="probe of f2_hop_me_reset (no red below ~330; time and memory only)"),
    job("f2_hop_bmc_reset_probe40", "w7f2", "part", "bmc", 40, "pass", init="RESET", props=[HOP_TOP], part=HOP_PART,
        engine=BMC3, timeout=1800, label="probe of f2_hop_bmc_reset (time and memory only)"),
]
F2_JOBS += F2_R5_JOBS
# the long jobs (run w7f2-r5p: probes 40 and 80 of the plant 1160.4 s and 2484.9 s, bmc3 about 34 s per frame from frame
# 10 on, PROJECT GO at 340, 360 and 400: 14560 s and 11195 MiB to 400), each a bm2 long job of its own (--memory 24g,
# --limit 43200). The plant's depth only bounds the search (bmc3 stops at the first counterexample); the good design to
# the same depth 400 (EFFORT.txt "ROUND 5": 400 because the projection to 400 fits).
F2_R5_LONG = [
    job("f2_hop_me_reset", "w7f2", "part", "bmc", 400, "fail", init="RESET", props=[HOP_TOP], part=HOP_PART, engine=BMC3,
        plant=_HOPV, tag="HOP-REG", timeout=42000,
        label="minimum example from RESET (W定5 (e), owner Q24 (a)): reachable two-copy counterexample"),
    job("f2_hop_bmc_reset", "w7f2", "part", "bmc", 400, "pass", init="RESET", props=[HOP_TOP], part=HOP_PART, engine=BMC3,
        timeout=42000, label="good design from RESET at the minimum example's depth bound (W定5 (e))"),
]
F2_JOBS += F2_R5_LONG

# ---- W7-F2 round 6 (docs/plans/w7-f2/ROUND6.md, ruling W7-171; effort floor EFFORT.txt "ROUND 6", written before these
# runs; pin 4d5de8f5, top c721a608 unchanged). One try at the HOP plant's reachable red from RESET with abc bmc3 checking
# only from a late start frame (bmc3 -S: frames below the start unrolled, not checked). Red-first sanity first, on the
# same view and plant from FREE (red known at step 1): -S must still find a red at or after the start, and the control
# (every frame below the start) shows that the option takes effect.
F2_R6_SANITY = [
    job("f2_hop_me_free_b3", "w7f2", "part", "bmc", 2, "fail", init="FREE", props=[HOP_TOP], part=HOP_PART,
        engine=BMC3, plant=_HOPV, tag="HOP-REG", timeout=1200, label="sanity: abc bmc3 finds the FREE red (step 1)"),
    job("f2_hop_me_free_b3s1", "w7f2", "part", "bmc", 2, "fail", init="FREE", props=[HOP_TOP], part=HOP_PART,
        engine=BMC3 + " -S 1", plant=_HOPV, tag="HOP-REG", timeout=1200,
        label="sanity: bmc3 -S 1 finds the red in its start frame (step 1)"),
    job("f2_hop_me_free_b3s40", "w7f2", "part", "bmc", 48, "fail", init="FREE", props=[HOP_TOP], part=HOP_PART,
        engine=BMC3 + " -S 40", plant=_HOPV, tag="HOP-REG", timeout=3600,
        label="sanity: bmc3 -S 40, frames 0-39 not checked, red at step >= 40; replay cost of a 41-step trace"),
    job("f2_hop_me_free_b3s8ctl", "w7f2", "part", "bmc", 8, "pass", init="FREE", props=[HOP_TOP], part=HOP_PART,
        engine=BMC3 + " -S 8", plant=_HOPV, timeout=1200,
        label="control: bmc3 -S 8 at depth 8 checks no frame, so the planted red is not found (the option takes effect)"),
]
F2_JOBS += F2_R6_SANITY
