"""Job table of test/formal/run_formal.py (W7-P2; test/formal/README.md sections 4-6).

A job is a dict made by job(). Fields:
  name     unique job name
  group    "selftest" or a property ("p6")
  view     "selftest" (selftest/st_design.v, top st_top), "chip" (V-CHIP, README section 1.1; an init with frames_s
           builds the two-copy F-SELF-a shape), or "m1" (the M1 miter, README section 9; field m1), or "core" (V-CORE, README section 1.2;
           W7-F1: field core = the bound core index, hwvar = None or a planted hw variant BLOCK:NAME of gen_core.exe),
           or "part" (V-PART, README section 14.1; W7-F4: field part = dict(top, copies, keep, shared, plant_b): the
           product chip once per copy under a top of the job's props, u_boundary$ registers cut to free values)
  props    property include files (chip view) relative to test/formal/
  init     None (selftest, M1), "RESET", "FREE" (no init constraint, no assume: every register free; README section 2),
           or the name of an after-load start (SNAPSHOTS)
  plant    None or the name of a plants/<name>.json minimum example (README S3)
  defines  extra -D defines for the property read
  mode     bmc | prove | cover;  engine: SBY engine line;  depth: SBY depth
  expect   pass | fail | cover | measure (capacity probe: no assertion, any SBY status is the measurement);
           tag: for expect fail, the assertion tag every failed assertion must carry
  timeout  wall seconds for the SBY process
  bound    receipt bound text for --official (prove/pdr: unbounded)
  opts     extra SBY [options] lines of the job, e.g. "cover_assert on", "vcd off" (W7-F2 round 2; README section 6)
"""

import re

SMT = "smtbmc yices"
PDR = "abc pdr"


def job(name, group, view, mode, depth, expect, *, engine=SMT, tag=None, init=None, plant=None, props=(), defines=(),
        timeout=3600, label=None, m1=None, core=None, hwvar=None, part=None, opts=()):
    assert expect in ("pass", "fail", "cover", "measure") and mode in ("bmc", "prove", "cover")
    assert (expect == "fail") == (tag is not None), name
    assert expect != "cover" or mode == "cover", name
    assert (view == "m1") == (m1 is not None), name
    assert (view == "core") == (core is not None), name  # W7-F1: V-CORE jobs bind one core (README section 1.2)
    assert (view == "part") == (part is not None), name  # W7-F4: V-PART jobs (README section 14.1)
    assert all(re.fullmatch(r"(cover_assert|vcd) (on|off)", o) for o in opts), name  # W7-F2 round 2: SBY options allowed
    return dict(name=name, group=group, view=view, mode=mode, depth=depth, expect=expect, engine=engine, tag=tag,
                init=init, plant=plant, props=list(props), defines=list(defines), timeout=timeout,
                label=label or ("minimum example" if plant or hwvar else ""), m1=m1, core=core, hwvar=hwvar,
                part=part, opts=list(opts), bound="unbounded" if mode == "prove" else f"{mode}{depth}")


def st(name, mode, depth, expect, defines=(), **kw):
    return job(name, "selftest", "selftest", mode, depth, expect, defines=defines, timeout=600, **kw)


SELFTEST = [
    st("st_ok_bmc_pass", "bmc", 12, "pass"),
    st("st_ok_prove_pass", "prove", 2, "pass"),
    st("st_ok_pdr_pass", "prove", 2, "pass", engine=PDR),
    st("st_ok_bmc_fail", "bmc", 12, "fail", ["ST_BAD"], tag="ST-BAD"),
    st("st_ok_cover", "cover", 12, "cover"),
    # declared outcome wrong, or a rule broken: each must be WRONG
    st("st_wrong_pass_is_fail", "bmc", 12, "pass", ["ST_BAD"]),
    st("st_wrong_fail_is_pass", "bmc", 12, "fail", [], tag="ST-BAD"),
    st("st_wrong_fail_tag", "bmc", 12, "fail", ["ST_BADOTHER"], tag="ST-BAD"),
    st("st_wrong_cover_unreached", "cover", 12, "cover", ["ST_COVER_UNREACH"]),
    st("st_wrong_unpaired", "bmc", 12, "pass", ["ST_UNPAIRED"]),
    st("st_wrong_induction", "prove", 3, "pass", ["ST_NORANGE", "ST_NOT12"]),
    st("st_wrong_bmc_short", "bmc", 3, "fail", ["ST_BAD"], tag="ST-BAD"),
    # W7-M1: capacity probes (expect measure) carry no assertion (isa:11602)
    st("st_ok_measure", "cover", 4, "measure", ["ST_NORANGE", "ST_COVER_UNREACH"]),
    st("st_wrong_measure_assert", "cover", 4, "measure", ["ST_COVER_UNREACH"]),
    # W7-F2 round 2: SBY [options] lines from the job's opts. With "cover_assert on" SBY keeps the assertions in a cover
    # job's model (sby_core.py: "chformal -live -fair -remove" instead of "... -assert -remove"); test_runner.sh checks
    # the $assert cells of SBY's model/design_prep.il (st_ok_cover_assert >= 1, st_ok_cover 0). Measured (runs w7f2-r2a,
    # w7f2-r2c SEM): smtbmc checks the kept assertions only on the trace it writes for a reached cover ("Assert failed
    # ... (step 6)" on the trace to a cover behind the failing state; ST_BAD with covers reached before step 6 gave no
    # failed assertion), and does not assume them in the search, so the solver's outcome is not the check. With "vcd off"
    # the cover job writes no VCD trace (test_runner.sh checks traces=0).
    st("st_ok_cover_assert", "cover", 12, "cover", opts=("cover_assert on",)),
    st("st_ok_cover_novcd", "cover", 12, "cover", opts=("vcd off",)),
]

# ---- P6 (test/formal/props/p6.md; README sections 2, 4) ----
# The host script of the after-load starts (isa A.5-A.6; D_spi = 8; frames start at cycle 300, after reset release in
# cycle 2 and the 256-cycle scrub, so no frame begins while BUSY):
SCRIPT_P6 = [
    [0x20, 0x12, 0x00, 0x01],                          # 0 WCFG core0 a=0x12 VPIN_OD = 0001: vpin (0,0) open-drain
    [0x23, 0x03, 0x00, 0x01],                          # 1 WCFG chip a=0x03 OSEL_UIO_A: uio[0] <- code 1 = vpin (0,0)
    [0x23, 0x00, 0x00, 0x02],                          # 2 WCFG chip a=0x00 OSEL_UO_A: uo_out[0] <- code 2 = vpin (0,1)
    [0x10, 0x00, 0xCA, 0x10, 0xC8, 0x11, 0x05, 0x02],  # 3 WPROG core0 pc 0: SETX vp0=0; SETV vp0=1; JMP 2 (isa §4.13, §5.2, §5.4)
    [0x23, 0x00, 0x00, 0x01],                          # 4 WCFG chip OSEL_UO_A: uo_out[0] <- code 1 (open-drain): rejection 1
    [0x53, 0x00, 0x00, 0x01],                          # 5 WREG chip idx 0 ERR_CLR = 1: clears OP_REJ (isa A.6.7)
    [0x20, 0x12, 0x00, 0x03],                          # 6 WCFG core0 VPIN_OD = 0011 while uo_out[0] selects vpin (0,1): rejection 2
    [0x30, 0x01],                                      # 7 CTRL core0 START (isa A.6.5)
]
# POSTLOAD_REJ2 uses the script without frames 4-5 (rejection 1 and ERR_CLR): run p6-batch3 showed that a planted
# variant with the judge dropped accepts frame 4 already in the simulation that builds the start, so its red came from
# rejection 1 in step 0, not from rejection 2. Without frames 4-5 the rejection-2 frame is the first rejected OP.
SCRIPT_P6_REJ2 = [SCRIPT_P6[k] for k in (0, 1, 2, 3, 6, 7)]
# start = the cycle after `offset` cycles past the last rising SCK of `frame` (yosys sim -w of that many cycles); the
# driver keeps the script for `drive_after` more cycles (to the end of the frame), then every pin is free
SNAPSHOTS = {
    "POSTLOAD_REJ1": dict(frames=SCRIPT_P6, first=300, frame=4, offset=1, drive_after=16),
    "POSTLOAD_REJ2": dict(frames=SCRIPT_P6_REJ2, first=300, frame=4, offset=1, drive_after=16),
    "POSTLOAD_RUN": dict(frames=SCRIPT_P6, first=300, frame=7, offset=1, drive_after=16),
}
# the same starts with the driver window removed (P6 review F3): every pin free from the start state on
for _n in ("POSTLOAD_REJ1", "POSTLOAD_REJ2", "POSTLOAD_RUN"):
    SNAPSHOTS[_n + "_NODRV"] = dict(SNAPSHOTS[_n], drive_after=0, same_start=_n)  # same state, same covers
# a start inside the scrub (ME6 of @P6-SCRUB, run w7m1c): 240 cycles from reset (released in cycle 2), no frame; the
# driver also drives the start step itself (script cycle 240, the idle levels: rst_n 1, CS_n high, every other input
# 0) and every pin is free from the next step on (W7-M1e, main ruling W7-75 (5): the start step must be driven and
# compared, v1:260 and W7-65 (1)-(2); before, drive_after was 0 and the start step was undriven, E6 case A12);
# `cycle` = the absolute start cycle instead of frame/offset
SNAPSHOTS["SCRUB_MID"] = dict(frames=[], first=300, cycle=240, drive_after=1)
P6 = ["props/p6.svh"]


def p6(name, mode, depth, expect, init, **kw):
    return job(name, "p6", "chip", mode, depth, expect, init=init, props=P6, timeout=kw.pop("timeout", 7200), **kw)


P6_JOBS = [
    # bug finding first (W定4): BMC from after-load starts, each with its cover job in the same setup
    p6("p6_bmc_run", "bmc", 24, "pass", "POSTLOAD_RUN"),
    p6("p6_cover_run", "cover", 24, "cover", "POSTLOAD_RUN"),
    p6("p6_bmc_rej1", "bmc", 12, "pass", "POSTLOAD_REJ1"),
    p6("p6_cover_rej1", "cover", 12, "cover", "POSTLOAD_REJ1"),
    p6("p6_bmc_rej2", "bmc", 12, "pass", "POSTLOAD_REJ2"),
    p6("p6_cover_rej2", "cover", 12, "cover", "POSTLOAD_REJ2"),
    # the proof: k-induction from RESET (two engines) and the RESET cover
    p6("p6_kind_reset", "prove", 4, "pass", "RESET"),
    p6("p6_pdr_reset", "prove", 4, "pass", "RESET", engine=PDR),
    p6("p6_cover_reset", "cover", 8, "cover", "RESET"),
    # minimum examples (sanity demonstrations, not calibration): red must be a BMC counterexample
    p6("p6_me1_push_high_once", "bmc", 24, "fail", "POSTLOAD_RUN", plant="p6_me1_push_high_once", tag="P6-C1"),
    p6("p6_me2_drop_judge_rej1", "bmc", 12, "fail", "POSTLOAD_REJ1", plant="p6_me2_drop_cfg_judge", tag="P6-C2A|P6-C2S|P6-I1"),
    p6("p6_me3_drop_judge_rej2", "bmc", 12, "fail", "POSTLOAD_REJ2", plant="p6_me2_drop_cfg_judge", tag="P6-C2B|P6-C2S|P6-I1"),
    # red checks of the assertions added after the P6 review (F4 @P6-C2S, F2 @P6-SCRUB): BMC counterexamples
    p6("p6_me5_rej_not_sticky", "bmc", 12, "fail", "POSTLOAD_REJ2", plant="p6_me5_rej_not_sticky", tag="P6-C2S"),
    # ME6 from a start inside the scrub (from RESET it needs depth 262: TIMEOUT at step 109 in run w7m1c, see NOT_RUN_JOBS)
    # cover_assert on (W7-F2 round 2, ROUND2.md item 1). Reading, checked in run w7f2-r2a (SBY source quote, assert
    # cells of the solver's model): without it SBY drops the assertions from a cover job's model (cover mode, option
    # cover_assert off by default; uo_out, read only by @P6-I2, is absent from the POSTLOAD cover models, README 2.5), so
    # this job's model held only the cone of its two covers (rs_sync and the window counter) and left 283 listed state
    # bits undriven (7.9 %, over the 5 % bound of the v1:260 load comparison, ruling W7-85 (4)); with the assertions
    # kept, the model is the BMC job's plus the covers
    p6("p6_cover_scrub_mid", "cover", 40, "cover", "SCRUB_MID", opts=("cover_assert on",)),
    p6("p6_bmc_scrub_mid", "bmc", 40, "pass", "SCRUB_MID"),
    p6("p6_me6_scrub_flag_mid", "bmc", 40, "fail", "SCRUB_MID", plant="p6_me6_scrub_flag_stuck", tag="P6-SCRUB"),
    # I2 alone, in every state (p6.md; P6 review F1): no other clause in the hypothesis, every register free
    p6("p6_i2_free", "bmc", 1, "pass", "FREE", defines=["P6_I2_ONLY"]),
    p6("p6_i2_cover_free", "cover", 1, "cover", "FREE", defines=["P6_I2_ONLY"]),
    # ME4 (backstop removed): red in the I2-alone check (an arbitrary-state counterexample, the right red for a claim
    # about every state); the RESET k-induction with every clause does not see it (the review's F1, recorded as a pass)
    p6("p6_me4_i2_free", "bmc", 1, "fail", "FREE", defines=["P6_I2_ONLY"], plant="p6_me4_no_backstop", tag="P6-I2",
       label="minimum example, arbitrary-state counterexample"),
    p6("p6_me4_kind_reset", "prove", 4, "pass", "RESET", plant="p6_me4_no_backstop",
       label="ME4 under the RESET k-induction: expected not seen (P6 review F1)"),
]

# Not in the P6 set (W7-M1 item 3, W定9, W定5 (e)): PDR from RESET on the judge-dropped variant. Run p6-me-pdr (W7-P2,
# docs/plans/w7-p2/bm-runs.txt, staged 6b094080): abc pdr returned FAIL at step 388, then SBY's smtbmc replay of the trace
# reached the 6 GiB container limit and wrote no trace (ERROR). An engine run that dies on memory is "not run" (W定9),
# neither red nor green; the minimum examples of P6 are the BMC counterexamples above (W定5 (e)). Kept for the record,
# not selected by any default run, never with `aigsmt none`.
NOT_RUN_JOBS = [
    p6("p6_me2_pdr_reset", "prove", 4, "fail", "RESET", engine=PDR, plant="p6_me2_drop_cfg_judge",
       tag="P6-C2A|P6-C2B|P6-I1", timeout=3600, label="not run (memory, W定9); not a minimum example"),
]
# Not run (W定9), measured in run w7m1c and the capacity table (README section 10): from RESET these need hundreds of
# whole-chip steps. The F6 cover of the C1/C2 antecedents in the RESET setup (scrub plus at least one SPI frame, about
# 600 steps; one chip from RESET reached step 67 in 1200 s, README section 10), and ME6 from RESET (depth 262; TIMEOUT
# 2400 s at step 109 in w7m1c; replaced by p6_me6_scrub_flag_mid from SCRUB_MID).
NOT_RUN_JOBS += [
    p6("p6_cover_reset_ante", "cover", 600, "cover", "RESET", defines=["P6_RESET_ANTE"], timeout=7200),
    p6("p6_me6_scrub_flag_reset", "bmc", 262, "fail", "RESET", plant="p6_me6_scrub_flag_stuck", tag="P6-SCRUB",
       timeout=2400),
]
# S1 as hierarchical references to the array words (M1_STRENGTHEN_DIRECT): yosys 0.69 stops with 'Don't know how to
# detect sign and width for AST_AUTOWIRE node' (run w7m1a, ERROR in 0.4 s for both shapes); S1 is bound on the mapped
# words instead (M1_STRENGTHEN_MAP). Kept here as the record; not run.
for _g in ("prog", "rec"):
    NOT_RUN_JOBS += [
        job(f"m1u_kind_s1d_{_g}", "m1", "m1", "prove", 20, "pass", engine=SMT, defines=["M1_STRENGTHEN_DIRECT"],
            timeout=1800, label="not run (yosys: hierarchical reference to a memory word not supported)",
            m1=dict(geom=_g, standin=f"standin_{_g}_good", macro=f"macro_{_g}_good")),
        job(f"m1u_invd_bm0_{_g}", "m1", "m1", "bmc", 2, "fail", engine=SMT, defines=["M1_STRENGTHEN_DIRECT"],
            tag="M1-INV", timeout=1800, label="not run (yosys: hierarchical reference to a memory word not supported)",
            m1=dict(geom=_g, standin=f"standin_{_g}_good", macro=f"macro_{_g}_bm0")),
    ]

# W定5 (d) assume-necessity audit (W7-M1 item 3): every assume and every named start constraint of the P6 jobs removed in
# turn; each removal must give a counterexample or is reported as unnecessary (isa §8.15.5 wording). FREE = no reset
# assume, no init state: the chip's registers and memories start arbitrary (the property's own helper registers keep their
# declared initial values).
P6_AUDIT = [
    # @ASSUME-RESET removed from the proof jobs (k-induction and PDR)
    p6("p6_audit_reset_kind", "prove", 4, "fail", "FREE", tag="P6-C1|P6-C2A|P6-C2B|P6-C2S|P6-I1|P6-I2|P6-SCRUB",
       label="audit: @ASSUME-RESET removed"),
    p6("p6_audit_reset_pdr", "prove", 4, "fail", "FREE", engine=PDR, tag="P6-C1|P6-C2A|P6-C2B|P6-C2S|P6-I1|P6-I2|P6-SCRUB",
       label="audit: @ASSUME-RESET removed (PDR)"),
    # a named after-load start removed: the same BMC from an arbitrary state (one job stands for POSTLOAD_REJ1, _REJ2 and
    # _RUN: without the start, the three jobs are the same job up to the depth)
    p6("p6_audit_start_bmc", "bmc", 24, "fail", "FREE", tag="P6-C1|P6-C2A|P6-C2B|P6-C2S|P6-I1|P6-I2|P6-SCRUB",
       label="audit: named after-load start removed"),
    # the driver window removed (the pins are free from the start state on): required outcome declared as PASS, i.e.
    # the window is expected to be unnecessary for the assertions (it fixes the input trace, review F3); reported so
    p6("p6_audit_nodrv_rej1", "bmc", 12, "pass", "POSTLOAD_REJ1_NODRV", label="audit: driver window removed"),
    p6("p6_audit_nodrv_rej2", "bmc", 12, "pass", "POSTLOAD_REJ2_NODRV", label="audit: driver window removed"),
    p6("p6_audit_nodrv_run", "bmc", 24, "pass", "POSTLOAD_RUN_NODRV", label="audit: driver window removed"),
]

# ---- W7-M1 capacity probes (README section 10; W定4, W定8, W定9; isa:11602): no assertion, covers only, full-size
# stand-ins; measured for a few depths, no depth is drawn from them ----
# F-SELF-a shape: two copies D and S (isa §8.15.2), loaded with the same frame timing; S's MODE frame selects SHADOW.
# Configuration (isa §2.15): core0 VPIN_IN INSEL0 = 5 (uio[0]); OSEL_UIO_A uio[0] <- vpin (0,0); LISTEN_CTL = 0; core0
# SHADOW_A CHECK = vpin 0; the P6 program; MODE (D: sub 5 DRIVE, S: sub 6 SHADOW); START.
_FSA = [
    [0x20, 0x11, 0x00, 0x05],                          # 0 WCFG core0 a=0x11 VPIN_IN: INSEL0 = 5 (uio[0])
    [0x23, 0x03, 0x00, 0x01],                          # 1 WCFG chip OSEL_UIO_A: uio[0] <- code 1 = vpin (0,0)
    [0x23, 0x05, 0x00, 0x00],                          # 2 WCFG chip LISTEN_CTL: LISTEN_EN = 0
    [0x20, 0x18, 0x00, 0x01],                          # 3 WCFG core0 SHADOW_A: CHECK = vpin 0
    SCRIPT_P6[3],                                      # 4 WPROG core0 pc 0 (the P6 program)
    None,                                              # 5 CTRL core0 MODE
    [0x30, 0x01],                                      # 6 CTRL core0 START
]
FSA_D = [f if f is not None else [0x30, 0x05] for f in _FSA]
FSA_S = [f if f is not None else [0x30, 0x06] for f in _FSA]
SNAPSHOTS["POSTLOAD_FSA"] = dict(frames=FSA_D, frames_s=FSA_S, first=300, frame=6, offset=1, drive_after=16)
CAP = ["props/cap.svh"]


def cap(name, depth, init, shape, timeout=1200):
    return job(name, "cap", "chip", "cover", depth, "measure", init=init, props=CAP, defines=["CAP_PROBE", shape],
               timeout=timeout, label="capacity probe, no assertion")


CAP_JOBS = [cap(f"cap_t4_d{d}", d, "RESET", "CAP_T4") for d in (32, 96, 192)] + \
           [cap(f"cap_fsa_d{d}", d, "POSTLOAD_FSA", "CAP_FSELFA") for d in (16, 48, 96)]

# ---- W7-M1 item 1: M1 unbounded (docs/plans/w7-m1/M1-EFFORT.txt, written before the first attempt; README section 9) ----
def m1(name, geom, mode, depth, expect, *, standin="good", macro="good", defines=(), engine=SMT, tag=None, timeout=1800,
       label=None):
    return job(name, "m1", "m1", mode, depth, expect, engine=engine, tag=tag, defines=defines, timeout=timeout,
               label=label, m1=dict(geom=geom, standin=f"standin_{geom}_{standin}", macro=f"macro_{geom}_{macro}"))


M1_JOBS = []
for _g in ("prog", "rec"):
    M1_JOBS += [
        m1(f"m1u_cover_{_g}", _g, "cover", 8, "cover", defines=["M1_COVER"]),
        # E1 k-induction: S0 (no strengthening; expected not to converge, recorded attempt), S1 on the mapped words
        m1(f"m1u_kind_s0_{_g}", _g, "prove", 20, "pass", label="E1 S0"),
        m1(f"m1u_kind_s1m_{_g}", _g, "prove", 20, "pass", defines=["M1_STRENGTHEN_MAP"], label="E1 S1 mapped"),
        # the same with k = 2 (within the floor, k <= 20): SBY tries the induction step at the full depth first, and at
        # k = 20 it did not return within 1800 s on either shape (run w7m1c); S1 is expected to make @M1-EQ 1-inductive
        m1(f"m1u_kind_s1m_k2_{_g}", _g, "prove", 2, "pass", defines=["M1_STRENGTHEN_MAP"], label="E1 S1 mapped, k = 2"),
        # E2 PDR (S0, then S1), E3 bmc3
        m1(f"m1u_pdr_s0_{_g}", _g, "prove", 20, "pass", engine=PDR, label="E2 S0"),
        m1(f"m1u_pdr_s1m_{_g}", _g, "prove", 20, "pass", engine=PDR, defines=["M1_STRENGTHEN_MAP"], label="E2 S1 mapped"),
        m1(f"m1u_bmc3_{_g}", _g, "bmc", 64, "pass", engine="abc bmc3", label="E3 (bounded)"),
        # S1 binding checks: with the BM = 0 macro (writes nothing) the word agreement fails in step 1, before any
        # DOUT difference can show (step 2), so a red @M1-INV in depth 2 shows the references reach the arrays; @M1-EQ
        # is left out (M1_NO_EQ) so that @M1-INV is the only assertion that can be named (run w7m1a)
        m1(f"m1u_invm_bm0_{_g}", _g, "bmc", 2, "fail", macro="bm0", defines=["M1_STRENGTHEN_MAP", "M1_NO_EQ"],
           tag="M1-INV", label="binding check of S1 mapped"),
        # planted differences: reachable (BMC) counterexamples on @M1-EQ
        m1(f"m1u_me_dout_{_g}", _g, "bmc", 8, "fail", defines=["M1_PLANT_DOUT_BIT0"], tag="M1-EQ",
           label="minimum example: one DOUT bit"),
        m1(f"m1u_me_ren_{_g}", _g, "bmc", 8, "fail", standin="ren_no_hold", tag="M1-EQ",
           label="minimum example: REN hold"),
    ]

JOBS = SELFTEST + P6_JOBS + P6_AUDIT + CAP_JOBS + M1_JOBS

# Runner check on the chip view (selftest/test_runner_chip.sh): a start built by a simulation in which an assertion
# already fails is past a violation; its BMC red in step 0 is not a counterexample from a valid start (MAIN-NOTE item 2),
# so the runner must answer WRONG. Here: the judge-dropped variant accepts frame 4 (rejection 1) during the simulation
# that builds POSTLOAD_RUN.
STC_JOBS = [
    job("stc_wrong_start_past_violation", "selftest-chip", "chip", "bmc", 4, "fail", init="POSTLOAD_RUN", props=P6,
        plant="p6_me2_drop_cfg_judge", tag="P6-I1", timeout=1800, label="runner check"),
]
JOBS = JOBS + STC_JOBS
from jobs_f1 import F1_JOBS as _F1_JOBS; JOBS = JOBS + _F1_JOBS  # noqa: E402  W7-F1 job table (test/formal/jobs_f1.py)
from jobs_w7f2 import F2_JOBS as _F2_JOBS; JOBS = JOBS + _F2_JOBS  # noqa: E402  W7-F2 job table (test/formal/jobs_w7f2.py)
from jobs_w7f3 import F3_JOBS as _F3_JOBS; JOBS = JOBS + _F3_JOBS  # noqa: E402  W7-F3 job table (test/formal/jobs_w7f3.py)
from jobs_w7f4 import F4_JOBS as _F4_JOBS; JOBS = JOBS + _F4_JOBS  # noqa: E402  W7-F4 job table (test/formal/jobs_w7f4.py)
from jobs_w7f5 import F5_JOBS as _F5_JOBS; JOBS = JOBS + _F5_JOBS  # noqa: E402  W7-F5 job table (test/formal/jobs_w7f5.py)
from jobs_w7f6 import F6_JOBS as _F6_JOBS; JOBS = JOBS + _F6_JOBS  # noqa: E402  W7-F6 job table (test/formal/jobs_w7f6.py; run through n1_run.py)
