"""W7-F3 job table (role 壬; test/formal/README.md section 13): the host_if properties P5, H1, H2, H3 on the product chip
view. Registered in jobs.py by one import line. Statements: test/formal/props/<p>.md and the shared terms
props/hif_terms.md (committed before the bindings: 8eb84a22, H3 8ed4573d). Bindings: props/hif_mon.svh (spec monitor,
HOSTTIMING, RESET, lemmas) plus props/p5.svh, h1.svh, h2.svh, h3.svh. Effort floor: docs/plans/w7-f3/EFFORT.txt (written
before the first unbounded or deep attempt). The register classification of H2 is test/formal/hif_classify.py (not a
job).

Setups. RESET = @ASSUME-RESET (rst_n low in step 0, every input free after it under @ASSUME-HOSTTIMING). The after-load
starts F3_* (README section 2) are built from the scripts below; each is checked by the v1:260 load comparison (the cover
job of the start, run_load_compare.sh JOB:JOB). Frames start at cycle 300 (after reset release and the 256-cycle scrub,
so no frame of a script is BUSY); D_spi = 8 (isa A.2.2)."""
from jobs import job, SMT, PDR, SNAPSHOTS

BMC3 = "abc bmc3"
MON = "props/hif_mon.svh"
P5, H1, H2, H3 = "props/p5.svh", "props/h1.svh", "props/h2.svh", "props/h3.svh"
ALL = [MON, P5, H1, H2, H3]

# ---- host scripts (isa A.5-A.6, A.10) ----
SCRIPT_P5 = [
    [0x10, 0x00, 0xCA, 0x10, 0xC8, 0x11, 0x05, 0x02],  # 0 WPROG core0 pc 0 (core 0 HALTED: accepted), the P6 program
    [0x30, 0x01],                                      # 1 CTRL core0 START (isa A.6.5): core 0 runs
    [0x10, 0x00, 0x12, 0x34, 0x56, 0x78],              # 2 WPROG core0 while core 0 runs: refused, PROG_REF (A.6.3)
]
SCRIPT_H2 = [
    [0x04, 0x9F, 0x00],                    # 0 HIFCLR M = 0x9F (legal: clears HIF_ERR, CRC to 0xFFFF; an action)
    [0x09],                                # 1 illegal command byte
    [0x30, 0x07, 0x00],                    # 2 CTRL core0 SUB 7: illegal at byte 1
    [0x04, 0x00, 0x00],                    # 3 HIFCLR M = 0: illegal at byte 1
    [0x40, 0x00, 0x00, 0x00],              # 4 WEVT SET = CLR = 0: illegal at byte 2
    [0xBC, 0x00],                          # 5 XFER tt = rr = 3: illegal command byte
    [0x05, 0x01, 0x02, 0x00, 0x23],        # 6 RECCFG R1L: PAIR_EN, PAIR_A = PAIR_B = 1: illegal at byte 4 (A.10.3)
    [0x23, 0x40, 0x00, 0x00],              # 7 WCFG chip a = 0x40 > 0x3F: illegal at byte 1, not BUSY
    [0x02, 0x40, 0x00, 0x00, 0x00],        # 8 READ HIF_ERR
]
SCRIPT_REC = [
    [0x06],                                      # 0 ARM in STATE 0 (STREAM recording): refused, ARM_REF (A.6.11)
    [0x05, 0x0F, 0x03, 0x00, 0x00],              # 1 RECCFG: trace port on (TRACE_EN), legal
    [0x23, 0x00, 0x46, 0x0F],                    # 2 WCFG chip OSEL_UO_A: FRAME, TRACE0, TRACE1 on uo_out[0..2]
    [0x08],                                      # 3 RECCLOSE the STREAM tape: STATE 0 -> 2
    [0x02, 0x42, 0x00, 0x00, 0x00],              # 4 READ REC_STAT (0x42), wait for CHAIN_EMPTY (A.6.11 procedure)
    [0x02, 0x42, 0x00, 0x00, 0x00],              # 5 READ REC_STAT
    [0x06],                                      # 6 ARM: BOOT tape, STATE -> 1
    [0x08],                                      # 7 RECCLOSE the BOOT tape: STATE -> 3
    [0x01, 0x00],                                # 8 NOP
    [0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00],  # 9 RDBOOT A = 0 (accepted in STATE 3)
    [0x03, 0xFF, 0xFF, 0x00, 0x00, 0x00, 0x00, 0x00],  # 10 RDBOOT A = 0xFFFF: the word address passes 0xFFFF
]


def at_bit(script, frame, bit, before=3, drive=8):
    """A start `before` cycles ahead of the detection cycle of bit `bit` (0 = MSB of byte 0) of `frame`. fdrv's rising
    SCK of bit i is at s+12+8i, detected at s+14+8i (2-stage synchroniser, hif_terms.md); the frame's last rising SCK is at
    s+8*nbits+4, so the offset from it is 10 + 8i - 8*nbits - before. The driver keeps the script for before+drive
    cycles, then every pin is free (under HOSTTIMING)."""
    nbits = 8 * len(script[frame])
    return dict(frames=script, first=300, frame=frame, offset=10 + 8 * bit - 8 * nbits - before,
                drive_after=before + drive)


def at_end(script, frame, before=3, drive=8):
    """A start `before` cycles ahead of the frame's end e (CS_n rises 8 cycles after the last rising SCK, detected 2 later)."""
    return dict(frames=script, first=300, frame=frame, offset=10 - before, drive_after=before + drive)


F3_STARTS = {
    "F3_P5ACC": at_bit(SCRIPT_P5, 0, 31),        # d_3 of the accepted WPROG: the first write-program OP
    "F3_P5D0": at_bit(SCRIPT_P5, 2, 7),          # d_0 of the refused WPROG
    "F3_P5D1": at_bit(SCRIPT_P5, 2, 15),         # d_1: PROG_REF in d_1 + 1
    "F3_P5D3": at_bit(SCRIPT_P5, 2, 31),         # d_3: the word's last bit (the deep event of p5.md)
    "F3_H2RC": at_bit(SCRIPT_H2, 6, 39),         # d_4 of the illegal RECCFG
    "F3_H2WC": at_bit(SCRIPT_H2, 7, 15),         # d_1 of the illegal WCFG
    "F3_H2WC3": at_bit(SCRIPT_H2, 7, 31),        # d_3 of the illegal WCFG (the A.11-path event of h2.md)
    "F3_H3RD": at_bit(SCRIPT_REC, 4, 7),         # d_0 of READ REC_STAT
    "F3_ARM": at_bit(SCRIPT_REC, 6, 7),          # d_0 of the accepted ARM
    "F3_H3RDB": at_bit(SCRIPT_REC, 9, 24),       # byte 3, bit 0 of RDBOOT A = 0: the first read request
    "F3_H1RDB": at_bit(SCRIPT_REC, 10, 63),      # the last bit of RDBOOT A = 0xFFFF, its release 8 cycles later (run
                                                 # w7f3-b1r: from 3 cycles before the release no rising SCK was in reach)
    "F3_H1MID": at_bit(SCRIPT_REC, 8, 11, drive=1),  # NOP, byte 1 bit 3; pins free from step 4 (CS_n may rise mid-byte)
}
SNAPSHOTS.update(F3_STARTS)


def f3(name, props, mode, depth, expect, init, **kw):
    return job(name, "w7f3", "chip", mode, depth, expect, init=init, props=props, timeout=kw.pop("timeout", 3600), **kw)


_short = {s: s[3:].lower() for s in F3_STARTS}  # F3_P5D0 -> p5d0

# ---- bug finding (W定4, v1:260): BMC and covers of all four properties from every after-load start ----
F3_START_JOBS = []
for _s, _n in _short.items():
    F3_START_JOBS += [f3(f"f3_bmc_{_n}", ALL, "bmc", 20, "pass", _s), f3(f"f3_cover_{_n}", ALL, "cover", 20, "cover", _s)]

# ---- minimum examples (v1:213; not calibration evidence): planted defects, red as BMC counterexamples ----
F3_ME_JOBS = [
    f3("f3_p5_me1_no_halted", [MON, P5], "bmc", 8, "fail", "F3_P5D1", plant="w7f3_p5_no_halted",
       tag="P5-A|P5-B1|P5-B2|P5-C"),
    f3("f3_p5_me2_no_progref", [MON, P5], "bmc", 8, "fail", "F3_P5D1", plant="w7f3_p5_no_progref", tag="P5-B2"),
    f3("f3_h1_me_bitc_kept", [MON, H1], "bmc", 12, "fail", "F3_H1MID", plant="w7f3_h1_bitc_kept", tag="H1-IDLE"),
    f3("f3_h2_me_cfg0_early", [MON, H2], "bmc", 8, "fail", "F3_H2RC", plant="w7f3_h2_cfg0_early", tag="H2-MON"),
    f3("f3_h3_me_read_clears", [MON, H3], "bmc", 8, "fail", "F3_H3RD", plant="w7f3_h3_read_clears", tag="H3-NOACT"),
]

# ---- W定5 (d) audit: HOSTTIMING removed (from starts; declared outcome = the prediction of the statement's readings),
# the RESET assume removed (FREE: every register arbitrary) ----
F3_AUDIT_JOBS = [
    f3("f3_audit_ht_h1mid", [MON, H1], "bmc", 20, "pass", "F3_H1MID", defines=["HIF_NO_HOSTTIMING"],
       label="audit: @ASSUME-HOSTTIMING removed (h1.md R4: expected unnecessary)"),
    f3("f3_audit_ht_p5d0", [MON, P5], "bmc", 20, "pass", "F3_P5D0", defines=["HIF_NO_HOSTTIMING"],
       label="audit: @ASSUME-HOSTTIMING removed (p5.md R4: matters only for a pending pop; none in the script)"),
    f3("f3_audit_ht_h2rc", [MON, H2], "bmc", 20, "fail", "F3_H2RC", defines=["HIF_NO_HOSTTIMING"],
       tag="H2-MON|H2-AFTER", label="audit: @ASSUME-HOSTTIMING removed (predicted needed: SCK high at the release)"),
    f3("f3_audit_ht_h3rdb", [MON, H3], "bmc", 20, "fail", "F3_H3RDB", defines=["HIF_NO_HOSTTIMING"],
       tag="H3-NOACT|H3-REC", label="audit: @ASSUME-HOSTTIMING removed (predicted needed: SCK high at the release)"),
    f3("f3_audit_reset_p5", [MON, P5], "bmc", 3, "fail", "FREE", tag="P5-A|P5-B1|P5-B2|P5-C",
       label="audit: @ASSUME-RESET removed"),
    f3("f3_audit_reset_h1", [MON, H1], "bmc", 3, "fail", "FREE", tag="H1-IDLE|H1-DISCARD|H1-MISO",
       label="audit: @ASSUME-RESET removed"),
    f3("f3_audit_reset_h2", [MON, H2], "bmc", 3, "fail", "FREE", tag="H2-MON|H2-AFTER",
       label="audit: @ASSUME-RESET removed"),
    f3("f3_audit_reset_h3", [MON, H3], "bmc", 3, "fail", "FREE", tag="H3-NOACT|H3-REC",
       label="audit: @ASSUME-RESET removed"),
]

# ---- RESET setup: shallow BMC and covers (the setup of the unbounded attempts) ----
F3_RESET_JOBS = [
    f3("f3_bmc_reset16", ALL, "bmc", 16, "pass", "RESET"),
    f3("f3_cover_reset16", ALL, "cover", 16, "cover", "RESET"),
]

# ---- unbounded attempts (EFFORT.txt): k-induction with the lemmas, PDR, from RESET, one property per job ----
F3_PROOF_JOBS = []
for _p, _f in (("p5", P5), ("h1", H1), ("h2", H2), ("h3", H3)):
    F3_PROOF_JOBS += [
        f3(f"f3_kind_{_p}", [MON, _f], "prove", 4, "pass", "RESET", defines=["HIF_LEMMAS"], timeout=1500),
        f3(f"f3_pdr_{_p}", [MON, _f], "prove", 4, "pass", "RESET", engine=PDR, timeout=1500),
    ]
# strengthening round 1 (EFFORT.txt item 2, after the induction counterexamples of run w7f3-b2): the S1 lemmas plus
# @HIF-L-CMD and @HIF-L-ARGS, k = 4 and k = 8
for _p, _f in (("p5", P5), ("h1", H1), ("h2", H2), ("h3", H3)):
    F3_PROOF_JOBS += [
        f3(f"f3_kind_r1_{_p}", [MON, _f], "prove", 4, "pass", "RESET", defines=["HIF_LEMMAS"], timeout=1500),
        f3(f"f3_kind8_r1_{_p}", [MON, _f], "prove", 8, "pass", "RESET", defines=["HIF_LEMMAS"], timeout=1500),
    ]

# ---- deep BMC (required depths: P5 942, H1 1112, H2 818, H3 1112; depths-draft §5): one job carries all four, so one
# unrolling serves all four up to its depth. Segment 1 measures the unit cost (EFFORT.txt); abc bmc3 attempt ----
F3_DEEP_JOBS = [
    f3("f3_seg1_bmc_reset", ALL, "bmc", 64, "pass", "RESET", timeout=3600),
    f3("f3_bmc3_reset", ALL, "bmc", 1112, "pass", "RESET", engine=BMC3, timeout=3600),
]
# not run (EFFORT.txt): the required-depth covers from RESET (P5 941, H1/H3 1111, H2 817)
F3_NOT_RUN = [
    f3("f3_cover_deep_p5", [MON, P5], "cover", 941, "cover", "RESET", defines=["P5_DEEP"], timeout=14400),
    f3("f3_cover_deep_h1", [MON, H1], "cover", 1111, "cover", "RESET", defines=["H1_DEEP"], timeout=14400),
    f3("f3_cover_deep_h2", [MON, H2], "cover", 817, "cover", "RESET", defines=["H2_DEEP"], timeout=14400),
    f3("f3_cover_deep_h3", [MON, H3], "cover", 1111, "cover", "RESET", defines=["H3_DEEP"], timeout=14400),
]

F3_JOBS = F3_START_JOBS + F3_ME_JOBS + F3_AUDIT_JOBS + F3_RESET_JOBS + F3_PROOF_JOBS + F3_DEEP_JOBS + F3_NOT_RUN
F3_BATCH1 = [j["name"] for j in F3_START_JOBS + F3_ME_JOBS + F3_AUDIT_JOBS + F3_RESET_JOBS]

# ==== round 2 (docs/plans/w7-f3/ROUND2.md; main rulings W7-68, W7-70; owner Q7 2026-12-10; EFFORT.txt round 2) ====
# S2 needs an after-load start near the deepest H2 event, the XFER pop of a word a core's firmware pushed (h2.md D-POP):
SCRIPT_POP = [
    [0x10, 0x00, 0x80, 0x5A, 0xC6, 0xA0, 0x05, 0x02],  # 0 WPROG core0 pc 0 (HALTED: accepted): LDI X, #0x5A (isa 4.6,
                                                       #   0x805A); PUSH X (4.11, 0xC6A0); JMP 2 (4.2, 0x0502)
    [0x30, 0x01],                                      # 1 CTRL core0 START: core 0 pushes X into its RX FIFO, then loops
    [0xB0, 0x10, 0x00, 0x00],                          # 2 XFER tt = 3 (none), rr = 0, N = {n_rx 1, n_tx 0} (A.6.8):
                                                       #   RX word 0 launched with byte 1's last bit, popped 4 cycles later
]
F3_R2_STARTS = {
    "F3_H2POP": at_bit(SCRIPT_POP, 2, 15),       # byte 1's last bit: the launch of RX word 0, its pop 4 cycles later
    # audit starts (ROUND2.md item 3): the same start states, pins free after 1 cycle of the driver window
    "F3_H2POP_A": dict(at_bit(SCRIPT_POP, 2, 15, drive=1), same_start="F3_H2POP"),
    "F3_H2WC_A": dict(at_bit(SCRIPT_H2, 7, 15, drive=1), same_start="F3_H2WC"),
    "F3_H1RDB_A": dict(at_bit(SCRIPT_REC, 10, 63, drive=1), same_start="F3_H1RDB"),
}
SNAPSHOTS.update(F3_R2_STARTS)

# ---- S2 (deepest-event reachability): the start of each deepest event (depths-draft §5), its cover job (the short
# BMC cover, all four properties' covers of that start) and the v1:260 load comparison of that cover job (run script),
# plus the assumption check of the scripted host: HOSTTIMING E1-E7 and RESET asserted (HIF_HT_CHK), the assumptions
# removed, depth = the driver window: the runner's SIM check covers every simulated cycle up to the start, the BMC the
# driven cycles after it. P5: F3_P5D3 / @COVER-P5_DEEP; H1: F3_H1RDB / @COVER-H1_DR; H2: F3_H2POP / @COVER-H2_POP and
# F3_ARM / @COVER-H2_ARM; H3: F3_H3RDB / @COVER-H3_DR.
F3_S2 = {"p5d3": "F3_P5D3", "h1rdb": "F3_H1RDB", "h2pop": "F3_H2POP", "arm": "F3_ARM", "h3rdb": "F3_H3RDB"}
F3_S2_JOBS = [f3("f3_bmc_h2pop", ALL, "bmc", 20, "pass", "F3_H2POP"),
              f3("f3_cover_h2pop", ALL, "cover", 20, "cover", "F3_H2POP")]
for _n, _s in F3_S2.items():
    _w = SNAPSHOTS[_s]["drive_after"]
    F3_S2_JOBS.append(f3(f"f3_s2chk_{_n}", ALL, "bmc", _w, "pass", _s, defines=["HIF_NO_HOSTTIMING", "HIF_HT_CHK"],
                         label="S2: the scripted host satisfies HOSTTIMING and RESET (SIM check up to the start, BMC "
                               "over the driver window)"))
# the red check (stated defect: E2 asks 9 cycles, HIF_HT_CHK_RED): required red = the runner's SIM check reports
# assertion failures (FJOB ... WRONG with "SIM:") and the BMC fails at the E2 line
F3_S2_JOBS.append(f3("f3_s2chk_red_p5d3", ALL, "bmc", SNAPSHOTS["F3_P5D3"]["drive_after"], "fail", "F3_P5D3",
                     defines=["HIF_NO_HOSTTIMING", "HIF_HT_CHK", "HIF_HT_CHK_RED"], tag="HIF-HT-CHK",
                     label="S2 red check: E2 asks 9 cycles; required: SIM assertion failures and FAIL at the E2 line"))

# ---- round 2 of strengthening (ROUND2.md item 2): S1 + round 1 + @HIF-L-MON, @HIF-L-REF0, k = 4 and k = 8 ----
F3_R2_PROOF_JOBS = []
for _p, _f in (("p5", P5), ("h1", H1), ("h2", H2), ("h3", H3)):
    F3_R2_PROOF_JOBS += [
        f3(f"f3_kind_r2_{_p}", [MON, _f], "prove", 4, "pass", "RESET", defines=["HIF_LEMMAS"], timeout=1500),
        f3(f"f3_kind8_r2_{_p}", [MON, _f], "prove", 8, "pass", "RESET", defines=["HIF_LEMMAS"], timeout=1500),
    ]
# abc pdr for P5 and H3 with the longer limit (ROUND2.md item 2; the 1500 s attempts timed out)
F3_R2_PDR_LONG = [f3(f"f3_pdr_long_{_p}", [MON, _f], "prove", 4, "pass", "RESET", engine=PDR, timeout=5400)
                  for _p, _f in (("p5", P5), ("h3", H3))]

# ---- HOSTTIMING necessity audit, one item at a time (ROUND2.md item 3; W定5 (d)). All four properties in each job;
# the prediction (written before any run, EFFORT.txt round 2) is the declared outcome. Depth 40 from the start where
# the item is most likely to matter; for every item without a counterexample the proofs are tried without it ----
_AUD = [  # item, start, prediction, reason
    ("1", "F3_H1MID", "pass", "monitor and RTL read the same synchronized SCK; no clause depends on how long a level lasts"),
    ("2", "F3_H2POP_A", "pass", "fast bits move the launch and the pop together; the pop stays 4 cycles after its launch"),
    ("3", "F3_H2WC_A", "pass", "monitor and RTL sample the same synchronized MOSI; legality is decided on the same bits"),
    ("4", "F3_H2WC_A", "pass", "a rising SCK in f is not a bit for the monitor (T-R2) nor, by HIF-L-DEC, for the RTL"),
    ("5", "F3_H1RDB_A", "pass", "CS_n rising at a rising SCK: both sides drop the edge (rise needs CS_n_s low)"),
    ("6", "F3_H2POP_A", "pass", "a pop pending at the release can land in the next frame, but no clause sees it before "
                                "that frame's d_0, at least 60 cycles away under E2: no counterexample within 40"),
    ("7", "F3_H1MID", "fail", "CS_n rising while SCK is high, SCK falling after it: MISO in CS_n high and SCK low "
                              "(@H1-MISO) may still carry a data bit"),
]
F3_HT_AUDIT_JOBS = [
    f3(f"f3_ht_e{_e}", ALL, "bmc", 40, _x, _s, defines=[f"HIF_NO_E{_e}"], timeout=1800,
       tag="P5-A|P5-B1|P5-B2|P5-C|H1-IDLE|H1-DISCARD|H1-MISO|H2-MON|H2-AFTER|H3-NOACT|H3-REC" if _x == "fail" else None,
       label=f"audit: HOSTTIMING E{_e} dropped alone; prediction {_x}: {_r}")
    for _e, _s, _x, _r in _AUD]
# the proof without each item (H1: PDR is cheap; the others as their proofs allow, later runs)
F3_HT_NOE_H1 = [f3(f"f3_pdr_h1_noe{_e}", [MON, H1], "prove", 4, "pass" if _e != "7" else "fail", "RESET", engine=PDR,
                   defines=[f"HIF_NO_E{_e}"], timeout=900, tag="H1-IDLE|H1-DISCARD|H1-MISO" if _e == "7" else None,
                   label=f"H1 proof without E{_e}")
                for _e, _s, _x, _r in _AUD]
# H2 without E6 predicted fail: a pop committed in an XFER frame issues 4 cycles after its launch and may fall in the next
# frame's f ... d_0 when CS_n is high for less than 8 cycles (isa A.6.8 "because t_CSW >= 8 T, it always precedes the next
# frame"); the margin is about one cycle, so the prediction is uncertain
F3_HT_NOE_H2 = [f3(f"f3_pdr_h2_noe{_e}", [MON, H2], "prove", 4, "fail" if _e == "6" else "pass", "RESET", engine=PDR,
                   defines=[f"HIF_NO_E{_e}"], timeout=1800, tag="H2-MON|H2-AFTER" if _e == "6" else None, label=f"H2 proof without E{_e}")
                for _e, _s, _x, _r in _AUD]

F3_JOBS += F3_S2_JOBS + F3_R2_PROOF_JOBS + F3_R2_PDR_LONG + F3_HT_AUDIT_JOBS + F3_HT_NOE_H1 + F3_HT_NOE_H2
# run w7f3-r2a: f3_pdr_h2 reached its 1500 s limit on the final files (w7f3-b4 1049.7 s, w7f3-b2 1329.6 s); the same job
# with 2700 s for the runner's receipt and S1's model (EFFORT.txt item 13)
F3_R2_PDR_H2 = [f3("f3_pdr2700_h2", [MON, H2], "prove", 4, "pass", "RESET", engine=PDR, timeout=2700)]
F3_JOBS += F3_R2_PDR_H2
# run w7f3-r2c: H1 proven by abc pdr without each HOSTTIMING item alone (ROUND2.md item 3: "if the property is proven
# without it, remove it"); removing all of them needs H1 proven with none: run F (EFFORT.txt item 14)
F3_R2_H1_NOHT = [
    f3("f3_pdr_h1_noht", [MON, H1], "prove", 4, "pass", "RESET", engine=PDR, defines=["HIF_NO_HOSTTIMING"], timeout=900),
    f3("f3_kind8_h1_noht", [MON, H1], "prove", 8, "pass", "RESET", defines=["HIF_LEMMAS", "HIF_NO_HOSTTIMING"],
       timeout=1500),
    f3("f3_cover_reset16_h1_noht", [MON, H1], "cover", 16, "cover", "RESET", defines=["HIF_NO_HOSTTIMING"]),
    f3("f3_cover_h1rdb_noht", [MON, H1], "cover", 20, "cover", "F3_H1RDB", defines=["HIF_NO_HOSTTIMING"]),
    f3("f3_cover_h1mid_noht", [MON, H1], "cover", 20, "cover", "F3_H1MID", defines=["HIF_NO_HOSTTIMING"]),
]
F3_JOBS += F3_R2_H1_NOHT
# run w7f3-r2d: H2 proven by abc pdr without each of E1-E5 alone, E6 TIMEOUT (neither), E7 needed (counterexample at
# step 108); ROUND2.md item 3: E1-E5 are removed from H2 if H2 is proven with all five dropped together (run G,
# EFFORT.txt item 15), then H2's covers are rerun without them
_N5 = ["HIF_NO_E1", "HIF_NO_E2", "HIF_NO_E3", "HIF_NO_E4", "HIF_NO_E5"]
F3_R2_H2_NOE15 = [
    f3("f3_pdr_h2_noe15", [MON, H2], "prove", 4, "pass", "RESET", engine=PDR, defines=_N5, timeout=2700),
    f3("f3_cover_reset16_h2_noe15", [MON, H2], "cover", 16, "cover", "RESET", defines=_N5),
] + [f3(f"f3_cover_{_n}_h2_noe15", [MON, H2], "cover", 20, "cover", _s, defines=_N5)
     for _n, _s in (("h2rc", "F3_H2RC"), ("h2wc", "F3_H2WC"), ("h2wc3", "F3_H2WC3"), ("arm", "F3_ARM"),
                    ("h2pop", "F3_H2POP"))]
F3_JOBS += F3_R2_H2_NOE15

# ---- round 3 (docs/plans/w7-f3/ROUND3.md, main ruling W7-86; EFFORT.txt items 16-20, written before the run) ----
# item 3: P5 with the lemmas of all rounds (round 3: @HIF-L-WPI), one abc pdr run of 1 h; P5 and the lemmas are proven
# together (the lemmas are assertions, never assumptions); prediction TIMEOUT (uncertain)
F3_R3_P5 = [f3("f3_pdr_r3_p5", [MON, P5], "prove", 4, "pass", "RESET", engine=PDR, defines=["HIF_LEMMAS"], timeout=3600)]
# item 4: H2 without E6. H2 assumes RESET, E6, E7 since round 2 (props/h2.md), so E1-E6 are all dropped; prediction
# FAIL (uncertain: a pop committed in an XFER frame may issue in the next frame's f ... d_0 when CS_n is high for less
# than 8 cycles, isa A.6.8); H2's covers without E1-E6 for the case that the proof passes (then E6 is removed)
_N6 = _N5 + ["HIF_NO_E6"]
F3_R3_H2_NOE16 = [
    f3("f3_pdr_h2_noe16", [MON, H2], "prove", 4, "fail", "RESET", engine=PDR, defines=_N6, timeout=3600,
       tag="H2-MON|H2-AFTER", label="H2 without E1-E6 (E7 kept); prediction fail, uncertain"),
    f3("f3_cover_reset16_h2_noe16", [MON, H2], "cover", 16, "cover", "RESET", defines=_N6),
] + [f3(f"f3_cover_{_n}_h2_noe16", [MON, H2], "cover", 20, "cover", _s, defines=_N6)
     for _n, _s in (("h2rc", "F3_H2RC"), ("h2wc", "F3_H2WC"), ("h2wc3", "F3_H2WC3"), ("arm", "F3_ARM"),
                    ("h2pop", "F3_H2POP"))]
F3_JOBS += F3_R3_P5 + F3_R3_H2_NOE16

# ==== round 4 (docs/plans/w7-f3/ROUND4.md, ruling W7-99; owner Q9 decided: design v1 §13 S82; pin cd8edb4b; EFFORT.txt
# items 21-24, written before the runs). Jobs with a drain start or the old-pin define run through test/formal/f3_pinrun.py
# (run_formal.py's view and runner, plus the pin check and the drain bench's host); every round-4 run uses it ----
DRAIN = "props/f3r4_drain.svh"
# the host of test/formal/f3_h3drain_tb.v (rounds 2-3): the bench's frames at the bench's cycles (its send() task leaves
# CS_n high 14 cycles between frames), the filler toggles of ui_in[0] every 32 cycles from cycle 1824 to 17664 (the
# bench's fill loop ended at 17668 with REC_WCNT = 505, run w7f3-r3a "H3DRAIN filled t=17732" = 17668 + 64), and the TOG
# toggle at fs + TOG of the RDBOOT frame (fs = 17734, run w7f3-r3a "H3DRAIN frame fs=17734"). The bench's RDBOOT frame
# reads 512 words (1028 bytes); here it has the same first 8 bytes and ends after them (the checks end at byte 3).
DRAIN_FRAMES = [
    [0x05, 0x0F, 0x03, 0x00, 0x00],              # RECCFG: trace port on (SCRIPT_REC frame 1)
    [0x23, 0x00, 0x46, 0x0F],                    # WCFG chip OSEL_UO_A (frame 2)
    [0x08],                                      # RECCLOSE the STREAM tape (frame 3)
    [0x02, 0x42, 0x00, 0x00, 0x00],              # READ REC_STAT (frames 4, 5)
    [0x02, 0x42, 0x00, 0x00, 0x00],
    [0x06],                                      # ARM: BOOT tape (frame 6); then the filler
    [0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00],  # RDBOOT A = 0
]
DRAIN_FS = [302, 648, 930, 1020, 1366, 1712, 17734]


def drain(tog, before=3, drive=8):
    """A drain start `before` cycles ahead of the detection of bit 24 (byte 3, bit 0: the first read request of an
    accepted RDBOOT) of the RDBOOT frame: cycle 17734 + 14 + 8 * 24 - before = 17937; the driver keeps the host for
    before + drive cycles."""
    return dict(frames=DRAIN_FRAMES, first=DRAIN_FS[0], frame=6, offset=10 + 8 * 24 - 8 * 64 - before,
                drive_after=before + drive, drain=dict(fs=DRAIN_FS, fill=(1824, 17664), tog=DRAIN_FS[6] + tog))


F3R4_STARTS = {"F3R4_DRAIN62": drain(62), "F3R4_DRAIN40": drain(40)}
SNAPSHOTS.update(F3R4_STARTS)
OLDPIN = ["F3_PIN_D014F5F1"]
# item 1, red first on the old pin d014f5f1 (staged with that pin's chip): H3 with the S82 prediction gives a
# counterexample from reset in the drain window; control: the chain drained before d_0 (TOG 40), no counterexample
F3R4_RED = [
    f3("f3r4_bmc_drain62_old", [MON, H3, DRAIN], "bmc", 8, "fail", "F3R4_DRAIN62", defines=OLDPIN, tag="H3-REC",
       label="ROUND4 item 1 red: S82 prediction on the old pin, drain window TOG 62; required FAIL at @H3-REC"),
    f3("f3r4_cover_drain62_old", [MON, H3, DRAIN], "cover", 8, "cover", "F3R4_DRAIN62", defines=OLDPIN),
    f3("f3r4_bmc_drain40_old", [MON, H3, DRAIN], "bmc", 8, "pass", "F3R4_DRAIN40", defines=OLDPIN,
       label="control: the chain drained before d_0 (TOG 40): accepted on both readings, no counterexample"),
]
# item 3, H3 on pin cd8edb4b: the same drain start (no counterexample, the RTL refuses), its cover and load comparison,
# the host's HOSTTIMING/RESET check, and minimum example 2 (the refusal without CHAIN_EMPTY, plant)
F3R4_DRAIN_NEW = [
    f3("f3r4_bmc_drain62", ALL + [DRAIN], "bmc", 20, "pass", "F3R4_DRAIN62"),
    f3("f3r4_cover_drain62", [MON, H3, DRAIN], "cover", 8, "cover", "F3R4_DRAIN62"),
    f3("f3r4_s2chk_drain62", ALL + [DRAIN], "bmc", 11, "pass", "F3R4_DRAIN62", defines=["HIF_NO_HOSTTIMING", "HIF_HT_CHK"],
       label="the drain host satisfies HOSTTIMING and RESET (SIM check up to the start, BMC over the driver window)"),
    f3("f3r4_h3_me2_no_ce", [MON, H3, DRAIN], "bmc", 8, "fail", "F3R4_DRAIN62", plant="w7f3_h3_no_chain_empty",
       tag="H3-REC"),
]
# item 3, the effort floor of H3 (EFFORT.txt item 23): abc pdr without lemmas and with the lemmas (HIF_LEMMAS plus the
# H3 lemma @HIF-L-RDB), each a 900 s probe first (rule W7-90); smtbmc k-induction k = 8 with the lemmas; then, only if
# none proves H3, abc pdr 3600 s and abc bmc3 900 s; W定5 (d): H3 without HOSTTIMING (RESET only) and its covers
H3LEM = ["HIF_LEMMAS", "HIF_LEMMAS_H3"]
F3R4_H3 = [
    f3("f3r4_pdr_h3", [MON, H3], "prove", 4, "pass", "RESET", engine=PDR, timeout=900, label="H3 abc pdr S0, probe"),
    f3("f3r4_pdr_h3_lem", [MON, H3], "prove", 4, "pass", "RESET", engine=PDR, defines=H3LEM, timeout=900,
       label="H3 abc pdr with the lemmas, probe"),
    f3("f3r4_kind8_h3", [MON, H3], "prove", 8, "pass", "RESET", defines=H3LEM, timeout=1500),
    f3("f3r4_pdr_h3_long", [MON, H3], "prove", 4, "pass", "RESET", engine=PDR, timeout=3600),
    f3("f3r4_bmc3_h3", [MON, H3], "bmc", 1112, "pass", "RESET", engine=BMC3, timeout=900,
       label="effort floor: abc bmc3 attempt to the required depth (expected to end at the limit)"),
    f3("f3r4_pdr_h3_noht", [MON, H3], "prove", 4, "pass", "RESET", engine=PDR, defines=["HIF_NO_HOSTTIMING"],
       timeout=900, label="W定5 (d): H3 without HOSTTIMING (RESET only)"),
    f3("f3r4_cover_reset16_h3_noht", [MON, H3], "cover", 16, "cover", "RESET", defines=["HIF_NO_HOSTTIMING"]),
    f3("f3r4_cover_h3rd_noht", [MON, H3], "cover", 20, "cover", "F3_H3RD", defines=["HIF_NO_HOSTTIMING"]),
    f3("f3r4_cover_h3rdb_noht", [MON, H3], "cover", 20, "cover", "F3_H3RDB", defines=["HIF_NO_HOSTTIMING"]),
]
F3_JOBS += F3R4_RED + F3R4_DRAIN_NEW + F3R4_H3
# run w7f3-r4a: the v1:260 start-sim case of f3r4_cover_drain62_old FAILs only on record-SRAM words, which are x in the
# H3-only start simulation (the SRAM data path reaches no assertion or cover of [MON, H3, DRAIN], so it is not in the
# model: init case words_not_in_trace=512) and defined in the load; the window and init cases are OK. The same cause
# as round 3's H2-only cover jobs. Fix in the job (ROUND3 item 1): the drain cover jobs carry all four properties (H1
# reads MISO, so the SRAM data path is in the model), as the S2 cover jobs do; run w7f3-r4c
F3R4_DRAIN_ALL = [
    f3("f3r4_cover_drain62_old_all", ALL + [DRAIN], "cover", 8, "cover", "F3R4_DRAIN62", defines=OLDPIN),
    f3("f3r4_cover_drain62_all", ALL + [DRAIN], "cover", 8, "cover", "F3R4_DRAIN62"),
]
F3_JOBS += F3R4_DRAIN_ALL

# ==== round 6 (docs/plans/w7-f3/ROUND6.md item 4, ruling W7-156; pin 4d5de8f5; EFFORT.txt items 28-31, written before
# the runs): HOSTTIMING single-item drops on the proofs as they stand. P5 (f3_pdr_r3_p5: RESET, E1-E7, HIF_LEMMAS) and
# H3 (f3r4_pdr_h3_lem: RESET, E1-E7, HIF_LEMMAS + HIF_LEMMAS_H3): each of E1-E7 dropped alone, abc pdr, the same files,
# lemmas and limit class as the proof (900 s, as every earlier drop of a short proof). The declared outcome is the
# prediction of EFFORT.txt item 29; a failure may be at the property or at one of the lemmas proven with it (tag HIF-L).
# H2 (f3_pdr_h2_noe15: RESET, E6, E7): E6 dropped (f3_pdr_h2_noe16, round 3, unchanged) and E7 dropped (below); E6 also
# with the approved lemmas asserted (a second strengthening of the same proof, not an assume).
_R6_TAG = {"p5": "P5-A|P5-B1|P5-B2|P5-C|HIF-L", "h3": "H3-NOACT|H3-REC|HIF-L"}
_R6_PRED = {  # property -> the items whose drop is predicted to break the proof (EFFORT.txt item 29)
    "p5": {"7"}, "h3": {"7"}}
F3R6_DROPS = [f3(f"f3r6_pdr_{_p}_noe{_e}", [MON, _f], "prove", 4, "fail" if _e in _R6_PRED[_p] else "pass", "RESET",
                 engine=PDR, defines=_d + [f"HIF_NO_E{_e}"], timeout=900,
                 tag=_R6_TAG[_p] if _e in _R6_PRED[_p] else None,
                 label=f"ROUND6 item 4: {_p.upper()} proof without HOSTTIMING E{_e}")
              for _p, _f, _d in (("p5", P5, ["HIF_LEMMAS"]), ("h3", H3, H3LEM)) for _e in "1234567"]
F3R6_H2 = [
    f3("f3r6_pdr_h2_noe157", [MON, H2], "prove", 4, "fail", "RESET", engine=PDR, defines=_N5 + ["HIF_NO_E7"],
       timeout=1800, tag="H2-MON|H2-AFTER", label="ROUND6 item 4: H2 proof (RESET, E6, E7) without E7"),
    f3("f3r6_pdr_h2_noe16_lem", [MON, H2], "prove", 4, "fail", "RESET", engine=PDR, defines=_N6 + ["HIF_LEMMAS"],
       timeout=3600, tag="H2-MON|H2-AFTER|HIF-L",
       label="ROUND6 item 4: H2 proof without E6, lemmas asserted (prediction fail at @HIF-L-PRE, uncertain)"),
]
F3_JOBS += F3R6_DROPS + F3R6_H2
# run w7f3-r6d1/d2: P5's proof holds with each of E1-E7 dropped alone (E7 predicted fail: wrong), so no single item is
# needed; the proof without all of HOSTTIMING (RESET only, lemmas asserted) says whether the items are needed together
# (EFFORT.txt item 33, written before the run)
F3R6_P5_NOHT = [f3("f3r6_pdr_p5_noht", [MON, P5], "prove", 4, "fail", "RESET", engine=PDR,
                   defines=["HIF_LEMMAS", "HIF_NO_HOSTTIMING"], timeout=900, tag=_R6_TAG["p5"],
                   label="ROUND6 item 4: P5 proof without HOSTTIMING (RESET only)")]
F3_JOBS += F3R6_P5_NOHT

# ==== round 8 (docs/plans/w7-f3/ROUND8.md, ruling W7-188; reading B-R1 withdrawn by review docs/plans/w7-zrev/review.md F1):
# a write in the end cycle e of one of the 9 OP-bus and strobe registers. Plants (committed before the props change):
# the RECCFG strobe written in e without the IGNORE check, REC_CFG loaded while it is high in e+1. H2: an illegal RECCFG
# frame of 5 bytes (SCRIPT_H2 frame 6, from F3_H2RC, e at step 11); H3: the same in a READ frame (SCRIPT_REC frame 4, from
# F3_H3RD). Declared outcome = the new binding's: FAIL at the h2_q / h3_q line (step e+1). On the binding before round 8
# (hm_oth without the 9 registers) the same jobs PASS at depth 20, which is the red record (EFFORT.txt item 35).
F3R8_PLANT = [
    f3("f3r8_h2_reccfg_e", [MON, H2], "bmc", 20, "fail", "F3_H2RC", plant="w7f3_h2_reccfg_at_e", tag="H2-AFTER",
       label="ROUND8 item 1: RECCFG strobe written in e without IGNORE check; required FAIL at @H2-AFTER (h2_q)"),
    f3("f3r8_h3_read_reccfg_e", [MON, H3], "bmc", 20, "fail", "F3_H3RD", plant="w7f3_h3_read_reccfg_at_e",
       tag="H3-NOACT", label="ROUND8 item 1: RECCFG strobe written in e of a READ frame; required FAIL at @H3-NOACT (h3_q)"),
]
F3_JOBS += F3R8_PLANT
