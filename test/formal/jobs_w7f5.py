"""W7-F5 job table (role 壬; test/formal/README.md section 15): F-SELF-b (v1:256) on the isolation view V-SHD and
F-SELF-a (v1:257) on the two-copy view V-FSA. Run through test/formal/f5_run.py (run_formal.py with the views "shd" and
"fsa"; run_formal.py alone does not build them). Registered in jobs.py by one import line. Statements:
test/formal/props/fself_b.md, fself_a.md (committed before any binding, ef42d24f3). Effort floor:
docs/plans/w7-f5/EFFORT.txt."""
from jobs import job, SMT, PDR, SNAPSHOTS

BMC3 = "abc bmc3"
FSB = ["props/w7f5_fsb_top.sv", "props/w7f5_fsb_mon.svh"]  # W7-F5B: the monitor and statement in the .svh (included)
NM_NF = "FSB-NM|FSB-NF"  # "FSB-NM" also matches @FSB-NM-EVERY (the runner matches tags as substrings of the line)


def shd(name, mode, depth, expect, **kw):
    return job(name, "w7f5-fsb", "shd", mode, depth, expect, props=FSB, **kw)


# ---- F-SELF-b (fself_b.md) ----
FSB_JOBS = [
    shd("fsb_cover", "cover", 32, "cover", timeout=7200),
    shd("fsb_bmc", "bmc", 32, "pass", timeout=7200),
    shd("fsb_bmc_lem", "bmc", 32, "pass", defines=["FSB_LEMMAS"], timeout=7200),
    # minimum examples (v1:256 "≤ changed to <"; isa:8081): planted hw variants of hw/rtl/shadow.ml
    shd("fsb_min_wc_strict", "bmc", 32, "fail", tag=NM_NF, hwvar="wc_strict", defines=["FSB_STATEMENT_ONLY"], timeout=7200),
    shd("fsb_min_w1_wide", "bmc", 32, "fail", tag=NM_NF, hwvar="w1_wide", defines=["FSB_STATEMENT_ONLY"], timeout=7200),
    # assume-necessity audit (W定5 (d)): @ASSUME-SPACING dropped; overlapping predictions (FW 0x41) or a violation
    # the premise excluded must follow
    shd("fsb_audit_spacing", "bmc", 32, "fail", tag="FSB-NF|FSB-NM|FSB-NOFW|FSB-PREOVL", defines=["FSB_NO_SPACING"],
        timeout=7200, label="audit: @ASSUME-SPACING dropped"),
    # W7-F5B, review §7: the same audit on the statement alone (FSB_STATEMENT_ONLY), a record of which way it goes; the
    # review expects (NF) and (NM) to hold without the premise (bounded; "pass" is the declared guess). Depth 24: debug
    # run w7f5-bd7 reached step 24 at 1:50:31 of a 7200 s BMC 32 (no failure in steps 0-23; step 23 took 19 min)
    shd("fsb_audit_spacing_stmt", "bmc", 24, "pass", defines=["FSB_NO_SPACING", "FSB_STATEMENT_ONLY"],
        timeout=13800, label="record: @ASSUME-SPACING dropped, statement only"),
    # effort floor (docs/plans/w7-f5/EFFORT.txt): E1 k-induction with lemma set S1, E2 abc pdr, E3 abc bmc3
    # (labels: W7-F5B, review §6 (b); the lemma set is the one frozen in the top the job reads, named in its sha256)
    shd("fsb_kind_k16", "prove", 16, "pass", defines=["FSB_LEMMAS"], timeout=13800, label="E1 k=16 FSB_LEMMAS"),
    shd("fsb_kind_k32", "prove", 32, "pass", defines=["FSB_LEMMAS"], timeout=13800, label="E1 k=32 FSB_LEMMAS"),
    shd("fsb_kind_k48", "prove", 48, "pass", defines=["FSB_LEMMAS"], timeout=13800, label="E1 k=48 FSB_LEMMAS"),
    shd("fsb_pdr", "prove", 16, "pass", engine=PDR, timeout=13800, label="E2 no lemmas"),
    shd("fsb_pdr_lem", "prove", 16, "pass", engine=PDR, defines=["FSB_LEMMAS"], timeout=13800, label="E2 FSB_LEMMAS"),
    shd("fsb_bmc3_600", "bmc", 600, "pass", engine=BMC3, timeout=13800, label="E3 bounded record"),
    # W7-F5B item 1 (review R-B1): red run of @FSB-NM-EVERY on a planted unit that reports only its first violation
    # (define FSB_PLANT_FIRST_ONLY in the top); the statement alone (the first-violation form @FSB-NM and @FSB-NF hold
    # for it, so only @FSB-NM-EVERY may fail)
    shd("fsb_red_first_only", "bmc", 32, "fail", tag="FSB-NM-EVERY", defines=["FSB_PLANT_FIRST_ONLY", "FSB_STATEMENT_ONLY"],
        timeout=7200, label="red: planted unit reports only its first violation"),
]
# W7-F5B item 2 (review §1.2): the same property, covers and methods for vpin index v = 1, 2, 3 (define FSB_PIN<v>)
for _v in (1, 2, 3):
    _p = [f"FSB_PIN{_v}"]
    FSB_JOBS += [
        shd(f"fsb_p{_v}_cover", "cover", 32, "cover", defines=_p, timeout=7200),
        shd(f"fsb_p{_v}_bmc", "bmc", 32, "pass", defines=_p, timeout=7200),
        shd(f"fsb_p{_v}_bmc_lem", "bmc", 32, "pass", defines=_p + ["FSB_LEMMAS"], timeout=7200),
        shd(f"fsb_p{_v}_min_wc_strict", "bmc", 32, "fail", tag=NM_NF, hwvar="wc_strict", defines=_p + ["FSB_STATEMENT_ONLY"],
            timeout=7200),
        shd(f"fsb_p{_v}_min_w1_wide", "bmc", 32, "fail", tag=NM_NF, hwvar="w1_wide", defines=_p + ["FSB_STATEMENT_ONLY"],
            timeout=7200),
        shd(f"fsb_p{_v}_audit_spacing", "bmc", 32, "fail", tag="FSB-NF|FSB-NM|FSB-NOFW|FSB-PREOVL",
            defines=_p + ["FSB_NO_SPACING"], timeout=7200, label="audit: @ASSUME-SPACING dropped"),
        shd(f"fsb_p{_v}_kind_k16", "prove", 16, "pass", defines=_p + ["FSB_LEMMAS"], timeout=13800, label="E1 k=16 FSB_LEMMAS"),
        shd(f"fsb_p{_v}_kind_k32", "prove", 32, "pass", defines=_p + ["FSB_LEMMAS"], timeout=13800, label="E1 k=32 FSB_LEMMAS"),
        shd(f"fsb_p{_v}_pdr", "prove", 16, "pass", engine=PDR, defines=_p, timeout=13800, label="E2 no lemmas"),
        shd(f"fsb_p{_v}_pdr_lem", "prove", 16, "pass", engine=PDR, defines=_p + ["FSB_LEMMAS"], timeout=13800,
            label="E2 FSB_LEMMAS"),
    ]

# W7-F5B item 6 (review §4): the dispatch plant "a SHADOW-mode output that drives a pin" against the property that owns
# it, F-PASSIVE (b) (isa:8013-8015), with W7-F2's binding test/formal/props/fpassive.svh unchanged, in W7-F2's setup of
# its unbounded proof (FREE, every state; f2_fp_prove_free): FAIL @FP-B at step 0 required
FP_JOBS = [job("f5_fp_shadow_drives", "w7f5-fp", "chip", "bmc", 1, "fail", init="FREE", props=["props/fpassive.svh"],
               plant="w7f5_shadow_drives", tag="FP-B", timeout=3600, label="dispatch plant against F-PASSIVE (b)")]



# ---- F-SELF-a (fself_a.md) on V-FSA: two copies D, S from a named after-load start (isa §8.15.2) ----
# Script (isa §2.15, A.6): core0 VPIN_IN INSEL0 = 5 (uio[0]); OSEL_UIO_A uio[0] <- code 1 = vpin (0,0) (push-pull,
# VPIN_OD 0 from reset); LISTEN_CTL = 0; SHADOW_EL (E, L); SHADOW_A CHECK = vpin 0 (LEARN 0); the program; MODE (D: sub
# 5 DRIVE, S: sub 6 SHADOW); START. Program (isa §4.6, §4.8, §4.13, §5.2), N = the loop count:
#   0 SETX vp0=0 (CA10)  1 LDI X,#N (8000|N)  2 DJNZ X,2 (C002)  3 SETV vp0=1 (C811)  4 LDI X,#N  5 DJNZ X,5 (C005)
#   6 SETV vp0=0 (C810)  7 JMP 1 (0501)
# model events of vpin 0 (no stall: LDI, DJNZ, SET never stall): LEVEL(0) at pc 0, EDGE(1) at pc 3, EDGE(0) at pc 6,
# N + 2, N + 2 and N + 3 cycles apart (>= E + L + 3, R1). No INIT word; FOLLOW_EN reads 0 (FOLLOW_RTL 0, hw/rtl/params.ml).
INIT_WORD = 0xD300  # INIT vp0, LOW (isa §4.19: 110100110000opvv); only in the audit start A_INIT


def _program(n, init=False):
    """WPROG frame of core0 at pc 0 (the program above; with init, INIT vp0,LOW first and every target moved by 1)."""
    o = 1 if init else 0
    w = ([INIT_WORD] if init else []) + [0xCA10, 0x8000 | n, 0xC000 | (2 + o), 0xC811, 0x8000 | n, 0xC000 | (5 + o),
                                         0xC810, 0x0500 | (1 + o)]
    return [0x10, 0x00] + [b for x in w for b in (x >> 8, x & 0xFF)]


def _fsa_script(e, l, n, drop=(), init=False, after=()):
    """(D frames, S frames, index of the start frame): the configuration frames (without the names in drop), the
    program, MODE, START, then the frames in after (the start is after the last frame)."""
    cfg = [("insel", [0x20, 0x11, 0x00, 0x05]), ("osel", [0x23, 0x03, 0x00, 0x01]), ("listen", [0x23, 0x05, 0x00, 0x00]),
           ("el", [0x20, 0x19, l, e]), ("shadow_a", [0x20, 0x18, 0x00, 0x01])]
    base = [f for k, f in cfg if k not in drop] + [_program(n, init)]
    tail = [[0x30, 0x01]] + [list(f) for f in after]
    d, s = base + [[0x30, 0x05]] + tail, base + [[0x30, 0x06]] + tail
    return d, s, len(d) - 1


def _words(frames):
    return [(f[i] << 8) | f[i + 1] for f in frames if f[0] == 0x10 for i in range(2, len(f), 2)]


# POSTLOAD_F5: E = L = 1, N = 4 (events 6, 6, 7 cycles apart; R1 needs 5): covers, BMC, minimum examples, proofs.
# POSTLOAD_F5_W1: E = L = 0 (as in W1), N = 4: the start of NC2b (isa §8.15.4 fixes L = 0 for it).
# POSTLOAD_F5KB: E = L = 255, N = 511 (events 513, 513, 514 apart; R1 needs 513): the K_b = 775 shape (depths-draft §4).
# Audit starts (W定5 (d), isa §8.15.5), each POSTLOAD_F5 with one precondition broken by the script:
#   A_PATH   the VPIN_IN frame left out: INSEL0 stays at its reset value 0 (ui_in[0]), S observes the free input
#   A_LISTEN the LISTEN_CTL frame left out: LISTEN_EN keeps its reset value 1, LISTEN follows the free ui_in[4]
#   A_R1     N = 1: model events 3, 3, 4 cycles apart (< E + L + 3 = 5)
#   A_INIT   the program starts with INIT vp0, LOW
#   A_FROZEN after START, a configuration write while core0 runs: core0 VPIN_OD <- 1 for vpin 0 (open-drain; the path
#            of P-OBS is kept, so only the frozen-configuration part is broken. The first form, OSEL_UIO_A uio[0] <- 0,
#            also broke the path assume: its assumes were unsatisfiable at step 2, run w7f5-f5)
_STARTS = {"POSTLOAD_F5": dict(e=1, l=1, n=4), "POSTLOAD_F5KB": dict(e=255, l=255, n=511),
           "POSTLOAD_F5_W1": dict(e=0, l=0, n=4),
           "POSTLOAD_F5_A_PATH": dict(e=1, l=1, n=4, drop=("insel",)),
           "POSTLOAD_F5_A_LISTEN": dict(e=1, l=1, n=4, drop=("listen",)),
           "POSTLOAD_F5_A_R1": dict(e=1, l=1, n=1),
           "POSTLOAD_F5_A_INIT": dict(e=1, l=1, n=4, init=True),
           "POSTLOAD_F5_A_FROZEN": dict(e=1, l=1, n=4, after=([0x20, 0x12, 0x00, 0x01],))}
for _nm, _kw in _STARTS.items():
    _d, _s, _k = _fsa_script(**_kw)
    # P-INIT of every start but A_INIT is a property of its script: no INIT word in the program (checked here)
    assert (INIT_WORD in _words(_d)) == bool(_kw.get("init")), _nm
    SNAPSHOTS[_nm] = dict(frames=_d, frames_s=_s, first=300, frame=_k, offset=1, drive_after=16)
# the single-chip halves of the two-copy starts, for the v1:260 load comparison (props/w7f5_load.svh)
for _nm in ("POSTLOAD_F5", "POSTLOAD_F5KB"):
    _t = SNAPSHOTS[_nm]
    SNAPSHOTS[_nm + "_D"] = dict(frames=_t["frames"], first=_t["first"], frame=_t["frame"], offset=_t["offset"],
                                 drive_after=_t["drive_after"])
    SNAPSHOTS[_nm + "_S"] = dict(SNAPSHOTS[_nm + "_D"], frames=_t["frames_s"])
LOAD = ["props/w7f5_load.svh"]
LOAD_JOBS = [job(f"fsa_load_{k.lower()}", "w7f5-load", "chip", "cover", 20, "cover", init=f"POSTLOAD_{k}", props=LOAD,
                 timeout=7200, label="v1:260 load comparison trace")
             for k in ("F5_D", "F5_S", "F5KB_D", "F5KB_S")]
FSA = ["props/w7f5_fsa_top.sv", "props/w7f5_fsa_eq.sv"]
EQ_TAGS = "FSA-EQ|FSA-FW|FSA-VIS|FSA-SRAMW"


def fsa(name, mode, depth, expect, init="POSTLOAD_F5", **kw):
    return job(name, "w7f5-fsa", "fsa", mode, depth, expect, init=init, props=FSA, **kw)


def fsa_audit(name, start, drop, depth=24):
    return fsa(name, "bmc", depth, "fail", init=start, tag=EQ_TAGS, defines=[f"FSA_DROP_{drop}"] if drop else [],
               timeout=13800, label=f"audit: {drop or 'P_INIT'} broken by start {start}")


FSA_JOBS = [
    fsa("fsa_cover", "cover", 24, "cover", timeout=7200),
    fsa("fsa_bmc", "bmc", 24, "pass", timeout=7200),
    fsa("fsa_bmc_lem", "bmc", 24, "pass", defines=["FSA_LEMMAS"], timeout=7200, label="lemma set A1 checked by BMC"),
    # minimum examples (v1:257, isa §8.15.4; DISPATCH): plants on the product view (test/formal/plants/w7f5_*.json)
    fsa("fsa_min_mispredict", "bmc", 24, "fail", plant="w7f5_shd_mispredict", tag=EQ_TAGS, timeout=13800),
    fsa("fsa_min_nc1", "bmc", 24, "fail", plant="w7f5_nc1_stall", tag=EQ_TAGS, timeout=13800),
    fsa("fsa_min_nc2a", "bmc", 24, "fail", plant="w7f5_nc2a_rb1", tag=EQ_TAGS, timeout=13800),
    fsa("fsa_min_nc2b", "bmc", 24, "fail", init="POSTLOAD_F5_W1", plant="w7f5_nc2b_w1", tag=EQ_TAGS, timeout=13800),
    fsa("fsa_min_nc3", "bmc", 24, "fail", plant="w7f5_nc3_rb0", tag=EQ_TAGS, timeout=13800),
    # the dispatch's "SHADOW-mode output that drives a pin": S's pads are not compared (isa:8109) and the readback stages
    # of a pad core0 drives in D are exempt (isa:8133), so F-SELF-a as stated cannot see it; declared PASS, with a
    # cover showing the plant is active (S drives uio[0] in SHADOW). For_main.
    fsa("fsa_min_shadow_drives", "bmc", 24, "pass", plant="w7f5_shadow_drives", timeout=13800,
        label="dispatch plant, invisible by the statement"),
    fsa("fsa_cover_shadow_drives", "cover", 24, "cover", plant="w7f5_shadow_drives", defines=["FSA_COVER_SDRIVE"],
        timeout=13800, label="dispatch plant active"),
    # assume-necessity audit (W定5 (d), isa §8.15.5)
    fsa_audit("fsa_audit_path", "POSTLOAD_F5_A_PATH", "P_OBS_PATH"),
    fsa_audit("fsa_audit_listen", "POSTLOAD_F5_A_LISTEN", "P_OBS_LISTEN"),
    fsa_audit("fsa_audit_r1", "POSTLOAD_F5_A_R1", "P_R1"),
    fsa_audit("fsa_audit_init", "POSTLOAD_F5_A_INIT", None),
    fsa_audit("fsa_audit_frozen", "POSTLOAD_F5_A_FROZEN", "P_OBS_FROZEN"),
    # the same start with every assume kept (run w7f5-f5b: the audit above found no counterexample): if the start's
    # VPIN_OD write takes effect after the start step, @ASSUME-P_OBS_FROZEN excludes every trace from then on and SBY
    # reports the assumptions unsatisfiable (ERROR) at that step; a PASS would mean the write landed before the start
    # deeper (run w7f5-f5b: none in 24 steps, of which only steps 16-23 have free pins)
    fsa_audit("fsa_audit_frozen_d48", "POSTLOAD_F5_A_FROZEN", "P_OBS_FROZEN", depth=48),
    fsa("fsa_audit_frozen_kept", "bmc", 24, "pass", init="POSTLOAD_F5_A_FROZEN", timeout=13800,
        label="does the A_FROZEN write land after the start? (ERROR PREUNSAT = yes)"),
    # effort floor (EFFORT.txt): E1 k-induction k = 2, 4; E2 abc pdr; E3 abc bmc3 from the K_b start
    fsa("fsa_kind_k2", "prove", 2, "pass", timeout=13800, label="E1 k=2"),
    fsa("fsa_kind_k2_lem", "prove", 2, "pass", defines=["FSA_LEMMAS"], timeout=13800, label="E1 A1 k=2"),
    fsa("fsa_kind_k4_lem", "prove", 4, "pass", defines=["FSA_LEMMAS"], timeout=13800, label="E1 A1 k=4"),
    fsa("fsa_pdr_lem", "prove", 4, "pass", engine=PDR, defines=["FSA_LEMMAS"], timeout=13800, label="E2 A1"),
    fsa("fsa_kind_k4", "prove", 4, "pass", timeout=13800, label="E1 k=4"),
    fsa("fsa_pdr", "prove", 4, "pass", engine=PDR, timeout=13800, label="E2"),
    fsa("fsa_kb_probe", "bmc", 775, "pass", init="POSTLOAD_F5KB", engine=BMC3, timeout=900,
        label="E3 probe (15 min) toward K_b = 775"),
    fsa("fsa_kb_seg1", "bmc", 775, "pass", init="POSTLOAD_F5KB", engine=BMC3, timeout=13800,
        label="E3 segment 1 toward K_b = 775"),
]

# W7-F5B item 4 (review §3, W定5 (e)): F-SELF-b's monitor and statement (w7f5_fsb_mon.svh) bound on the whole product
# chip (w7f5_fsbp.svh, covers w7f5_fsbp_cov.svh) from the after-load start POSTLOAD_F5B: S's script of _fsa_script with
# E = 4 (WC = 1, so the claim-expiry plant shows), L = 1, N = 20 (model events 22, 22, 23 cycles apart >= λ + L = 4;
# the first EDGE about 22 cycles after u, so it lies after the 16-cycle driver window, in which uio[0] is held at 0: with
# N = 4 (debug runs w7f5-bd4, bd7, bd8) the first EDGE fell inside the window, its LATE was forced at step 14, and (NF),
# which constrains nothing after the first violation, could not be shown red), one chip, MODE SHADOW (the observed pad uio[0] is not driven by the chip: no self-feed). Load comparison (v1:260) of the
# start on fsbp_cover, with POSTLOAD_F5_S (another script: E = L = 1) as the negative control. Plants are text edits of
# the product chip (plants/w7f5_fsbp_*.json); the unplanted chip is the control at the same depth.
_d, _s, _k = _fsa_script(e=4, l=1, n=20)
assert INIT_WORD not in _words(_s)  # P-INIT: no INIT word in the program (S54: F-SELF-b has no INIT input)
SNAPSHOTS["POSTLOAD_F5B"] = dict(frames=_s, first=300, frame=_k, offset=1, drive_after=16)
FSBP = ["props/w7f5_fsbp.svh", "props/w7f5_fsb_mon.svh", "props/w7f5_fsbp_cov.svh"]


def fsbp(name, mode, depth, expect, defines=(), **kw):
    return job(name, "w7f5-fsbp", "chip", mode, depth, expect, init="POSTLOAD_F5B", props=FSBP,
               defines=["FSBP"] + list(defines), **kw)


FSBP_JOBS = [
    fsbp("fsbp_cover", "cover", 48, "cover", timeout=13800, label="product view covers; load comparison trace"),
    fsbp("fsbp_control", "bmc", 48, "pass", defines=["FSB_STATEMENT_ONLY"], timeout=13800,
         label="control: the unplanted chip, the minimum examples' setup"),
    fsbp("fsbp_bmc", "bmc", 48, "pass", timeout=13800, label="the unplanted chip, with the supporting assertions"),
    fsbp("fsbp_min_wc_strict", "bmc", 48, "fail", defines=["FSB_STATEMENT_ONLY"], plant="w7f5_fsbp_wc_strict",
         tag="FSB-NM", timeout=13800),
    fsbp("fsbp_min_w1_wide", "bmc", 48, "fail", defines=["FSB_STATEMENT_ONLY"], plant="w7f5_fsbp_w1_wide",
         tag="FSB-NM", timeout=13800),
    fsbp("fsbp_min_claim_strict", "bmc", 48, "fail", defines=["FSB_STATEMENT_ONLY"], plant="w7f5_fsbp_claim_strict",
         tag="FSB-NF", timeout=13800, label="minimum example: a false report (NF red)"),
    # after debug runs w7f5-bd7, bd8: the coarse form of the false report (no early arrival ever matched)
    fsbp("fsbp_min_claim_never", "bmc", 48, "fail", defines=["FSB_STATEMENT_ONLY"], plant="w7f5_fsbp_claim_never",
         tag="FSB-NF", timeout=13800, label="minimum example: a false report (NF red), coarse"),
    # W7-F5D (owner ruling Q34 (c), W7-251): the drop audit of @ASSUME-FSBP_SETUP (W定5 (d)): fsbp_control with the
    # setup assume dropped (FSBP_NO_SETUP, w7f5_fsbp.svh); the unplanted chip must give a counterexample of the
    # statement (any of @FSB-NF, @FSB-NM, @FSB-NM-EVERY). Timeout 10800 s so that, run after the seven fsbp jobs, its own
    # result line comes before the 14400 s bm2 limit.
    fsbp("fsbp_audit_setup", "bmc", 48, "fail", defines=["FSB_STATEMENT_ONLY", "FSBP_NO_SETUP"], tag=NM_NF,
         timeout=10800, label="audit: @ASSUME-FSBP_SETUP dropped (the unplanted chip)"),
]

F5_JOBS = FSB_JOBS + FSA_JOBS + LOAD_JOBS + FP_JOBS + FSBP_JOBS
