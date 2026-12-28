"""W7-F4 job table (role 壬; test/formal/README.md section 14): Ditto completeness T1, T2, T4 (lemmas L1-L10) on the
V-PART view (README section 14.1), plus the V-PART runner selftest (selftest/test_runner_part.sh). Registered in
jobs.py by one import line. Statements: test/formal/props/rec_terms.md, t1.md, t2.md, t4.md, t4l1.md ... t4l10.md, t7.md
(committed before any binding, 66881d15). Effort floor: docs/plans/w7-f4/EFFORT.txt (e1327df2)."""
from jobs import job, SMT, PDR

BMC3 = "abc bmc3"
ST_TOP = "props/w7f4_st_top.sv"


def part(top, copies=("a",), keep=(), shared=False, plant_b=None, share=(), xcut=(), cutw=()):
    # share / xcut / cutw: the f4_pin.py V-PART extensions (round 2, README section 14.5); absent when empty
    d = dict(top=top, copies=list(copies), keep=list(keep), shared=shared, plant_b=plant_b)
    d.update({k: list(v) for k, v in (("share", share), ("xcut", xcut), ("cutw", cutw)) if v})
    return d


def sp(name, expect, shared=True, defines=("ST_SAME_PINS",), plant=None, plant_b=None, tag=None):
    return job(name, "selftest-part", "part", "bmc", 8, expect, init="RESET", props=[ST_TOP], defines=defines,
               plant=plant, tag=tag, timeout=1800, label="runner check",
               part=part("w7f4_st_top", ("a", "b"), shared=shared, plant_b=plant_b))


# V-PART runner selftest (README section 14.1): the pin's view with shared cuts must hold @ST-EQ; per-copy cuts or a
# copy-b plant must fail it; a view whose registers are not the pin's, and a @BIND to a name the pin lacks, must be
# refused before SBY (BINDING).
SP_SELFTEST = [
    sp("sp_ok_shared", "pass"),
    sp("sp_wrong_unshared", "fail", shared=False, tag="ST-EQ"),
    sp("sp_wrong_plant_b", "fail", plant_b="w7f4_st_plantb_vis", tag="ST-EQ"),
    sp("sp_wrong_view_extra_reg", "pass", plant="w7f4_st_extra_reg"),
    sp("sp_wrong_bind", "pass", defines=("ST_SAME_PINS", "ST_BAD_BIND")),
]


# ---- T1, T2 (two-copy miters; t1.md, t2.md) ----
BUN = "props/w7f4_bun.sv"
T1 = [BUN, "props/w7f4_t1_top.sv"]
T2 = [BUN, "props/w7f4_t2_top.sv"]
T1P = part("w7f4_t1_top", ("a", "b"), shared=True)
T2P = part("w7f4_t2_top", ("a", "b"), shared=False)


def f4(name, group, props, prt, mode, depth, expect, init="RESET", **kw):
    return job(name, group, "part", mode, depth, expect, init=init, props=props, part=prt, **kw)


T1_JOBS = [
    f4("t1_bmc", "t1", T1, T1P, "bmc", 20, "pass", timeout=1800),
    f4("t1_cover", "t1", T1, T1P, "cover", 24, "cover", timeout=2400),
    f4("t1_me_merge_off", "t1", T1, T1P, "bmc", 16, "fail", plant="w7f4_t1_me_merge_off", tag="T1-M", timeout=1800),
    f4("t1_audit_reset", "t1", T1, T1P, "bmc", 12, "fail", init="FREE", tag="T1-M|T1-SAME-TAPE", timeout=900,
       label="assume audit: RESET dropped"),
    f4("t1_kind", "t1", T1, T1P, "prove", 40, "pass", timeout=7200),
    f4("t1_pdr", "t1", T1, T1P, "prove", 40, "pass", engine=PDR, timeout=7200),
]
T2_JOBS = [
    f4("t2_bmc", "t2", T2, T2P, "bmc", 20, "pass", timeout=1800),
    f4("t2_cover", "t2", T2, T2P, "cover", 80, "cover", timeout=2400),
    f4("t2_me_pop_unrec", "t2", T2, T2P, "bmc", 80, "fail", plant="w7f4_t2_me_pop_unrec", tag="T2-OP", timeout=2400),
    f4("t2_audit_reset", "t2", T2, T2P, "bmc", 12, "fail", init="FREE", tag="T2-OP", timeout=900,
       label="assume audit: RESET dropped"),
    f4("t2_kind", "t2", T2, T2P, "prove", 40, "pass", timeout=7200),
    f4("t2_pdr", "t2", T2, T2P, "prove", 40, "pass", engine=PDR, timeout=7200),
]

# ---- T4 and the lemmas (single copy; t4.md, t4l1.md ... t4l10.md) ----
T4 = [BUN, "props/w7f4_pfx.sv", "props/w7f4_t4_top.sv"]
T4P = part("w7f4_t4_top")
T4P_SCRUB = part("w7f4_t4_top", keep=("u_boundary$chip_scrub_addr",))   # L2: the boundary's scrub is the product's
# (tag(s), check define, minimum-example plant, ME depth, part)
LEM = {
    "t4":  ("T4-P-GEN|T4-P-WORD|T4-P-OCC|T4-P-ADDR|T4-P-WCNT|T4-P-FIT", "CHK_T4", "w7f4_t4_me_fifo_full", 40, T4P),
    "l1":  ("L1-ONE|L1-GAP4|L1-W64", "CHK_L1", "w7f4_l1_me_pop_at_2", 200, T4P),
    "l2":  ("L2-A|L2-B|L2-C", "CHK_L2", "w7f4_l2_me_busy_unsampled", 80, T4P_SCRUB),
    "l3":  ("L3-W", "CHK_L3", "w7f4_l3_me_window_b3", 250, T4P),
    "l4":  ("L4-8|L4-9", "CHK_L4", "w7f4_l4_me_arm10", 250, T4P),
    "l5":  ("L5-RES|L5-FF", "CHK_L5", "w7f4_l5_me_reserve6", 60, T4P),
    "l6":  ("L6-FFQ|L6-SRAM", "CHK_L6", "w7f4_l6_me_base_q", 40, T4P),
    "l7":  ("L7-SEQ|L7-STOP", "CHK_L7", "w7f4_l7_me_no_overflow_rec", 40, T4P),
    "l8":  ("L8-FIT|L8-CAP|L8-DONE", "CHK_L8", "w7f4_l8_me_close_free13", 40, T4P),
    "l9":  ("L9-SCHED|L9-FIELDS", "CHK_L9", "w7f4_l9_me_wrap", 20, T4P),
    "l10": ("L10-ARM", "CHK_L10", "w7f4_l10_me_no_chain_empty", 250, T4P),
}


def lem_jobs(k, bmc_depth=20, kind_depth=40, timeout=900, short=600):
    # caps of run w7f4-r3 (one lock occupation, 4 streams): bmc/audit 600 s, ME 1200 s (1800 s at depth >= 200),
    # k-induction and PDR 900 s (below the EFFORT.txt F1/F2 2 h; a lemma not proven here is not at the floor)
    tag, chk, me, me_depth, prt = LEM[k]
    return [
        f4(f"{k}_bmc", k, T4, prt, "bmc", bmc_depth, "pass", defines=(chk,), timeout=short),
        f4(f"{k}_me", k, T4, prt, "bmc", me_depth, "fail", defines=(chk,), plant=me, tag=tag,
           timeout=1800 if me_depth >= 200 else 1200),
        f4(f"{k}_audit_reset", k, T4, prt, "bmc", 12, "fail", init="FREE", defines=(chk,), tag=tag, timeout=short,
           label="assume audit: RESET dropped"),
        f4(f"{k}_kind", k, T4, prt, "prove", kind_depth, "pass", defines=(chk,), timeout=timeout),
        f4(f"{k}_pdr", k, T4, prt, "prove", kind_depth, "pass", engine=PDR, defines=(chk,), timeout=timeout),
    ]


T4_JOBS = [j for k in LEM for j in lem_jobs(k)] + [
    f4("t4_cover", "t4", T4, T4P, "cover", 60, "cover", defines=("COVER_T4",), timeout=1800),
    f4("t4_cover_boot", "t4", T4, T4P, "cover", 250, "cover", defines=("COVER_BOOT",), timeout=1800),
    f4("l1_cover", "l1", T4, T4P, "cover", 200, "cover", defines=("CHK_L1",), timeout=1800),
    f4("l1_audit_hosttiming", "l1", T4, T4P, "bmc", 40, "fail", defines=("CHK_L1", "NO_HOSTTIMING"),
       tag=LEM["l1"][0], timeout=600, label="assume audit: HOSTTIMING dropped"),
    f4("l2_cover", "l2", T4, T4P_SCRUB, "cover", 280, "cover", defines=("CHK_L2",), timeout=1800),
]
F4_JOBS = SP_SELFTEST + T1_JOBS + T2_JOBS + T4_JOBS

# build-and-memory probes of the new tops (README section 14.1: a new view's memory measured before the batch)
ALLCHK = tuple(LEM[k][1] for k in LEM)
PROBES = [
    f4("t1_probe", "probe", T1, T1P, "bmc", 3, "pass", timeout=1800, label="build/memory probe"),
    f4("t2_probe", "probe", T2, T2P, "bmc", 3, "pass", timeout=1800, label="build/memory probe"),
    f4("t4_probe", "probe", T4, T4P_SCRUB, "bmc", 3, "pass", defines=ALLCHK, timeout=1800, label="build/memory probe"),
]
F4_JOBS = F4_JOBS + PROBES

# round w7f4-r4: the EFFORT.txt floor (F1 k-induction, F2 PDR: 2 h each) for the properties not decided at the r3 caps
# (900 s), the L6 bounded check at 1800 s (r3: timeout at 600 s), and the T1 covers at depth 100 (r3 depth 24 left
# C-PAIR13 and C-ARM unreached: both need a host frame)
def floor_job(k, eng, depth=40, timeout=7200):
    tag, chk, me, me_depth, prt = LEM[k]
    sfx = "pdr_f" if eng == PDR else "kind_f"
    return f4(f"{k}_{sfx}", k, T4, prt, "prove", depth, "pass", defines=(chk,), timeout=timeout,
              **({"engine": PDR} if eng == PDR else {}), label="EFFORT floor")


FLOOR_JOBS = [floor_job("t4", PDR), floor_job("t4", SMT), floor_job("l6", PDR), floor_job("l6", SMT),
              floor_job("l7", PDR), floor_job("l8", PDR), floor_job("l1", PDR),
              f4("l6_bmc_f", "l6", T4, T4P, "bmc", 20, "pass", defines=("CHK_L6",), timeout=1800),
              f4("t1_cover_deep", "t1", T1, T1P, "cover", 100, "cover", timeout=3600)]
F4_JOBS = F4_JOBS + FLOOR_JOBS

# round w7f4-r5 (after r4b): every job capped below 1 h (main note MAIN-NOTE-20261211-probe: a job expected to hold the
# lock for more than 1 h needs a probe first), so these are not floor attempts. T1 after its premise rebinding; L7 and L8
# PDR again (r4b: counterexamples at steps 476 and 158, traces not kept) so the driver prints them; L9 unbounded again;
# the L8 minimum example deeper (r3, r4b: no counterexample at depth 40).
def r5(k, eng, timeout=3000):
    tag, chk, me, me_depth, prt = LEM[k]
    return f4(f"{k}_{'pdr' if eng == PDR else 'kind'}_r5", k, T4, prt, "prove", 40, "pass", defines=(chk,),
              timeout=timeout, **({"engine": PDR} if eng == PDR else {}))


R5_JOBS = [f4("t1_kind_r5", "t1", T1, T1P, "prove", 40, "pass", timeout=3000),
           f4("t1_pdr_r5", "t1", T1, T1P, "prove", 40, "pass", engine=PDR, timeout=3000),
           r5("l7", PDR), r5("l8", PDR), r5("l9", PDR), r5("l9", SMT), r5("l1", PDR),
           f4("l8_me_d80", "l8", T4, T4P, "bmc", 80, "fail", defines=("CHK_L8",), plant=LEM["l8"][2], tag=LEM["l8"][0],
              timeout=2400)]
F4_JOBS = F4_JOBS + R5_JOBS


# ======== round 2 (docs/plans/w7-f4/ROUND2.md; pin cd8edb4b; every job runs through test/formal/f4_pin.py) ========
# f4_pin.py extension checks (README 14.5): each extension must change exactly what it says; the *_ctl jobs are the
# same check without the extension. Red first: run through run_formal.py (no extension), sp2_cutw, sp2_share, sp2_xcut
# give the wrong outcome.
ST2 = "props/w7f4_st2_top.sv"


def sp2(name, expect, define, tag=None, **pk):
    return job(name, "selftest-part2", "part", "bmc", 6, expect, init="RESET", props=[ST2], defines=(define,), tag=tag,
               timeout=1200, label="f4_pin extension check", part=part("w7f4_st2_top", ("a", "b"), **pk))


SP2 = [sp2("sp2_cutw", "fail", "ST2_CUTW", tag="ST2-CUTW", cutw=("_673",)),  # round 3: _678 of cd8edb4b -> _673
       sp2("sp2_cutw_ctl", "pass", "ST2_CUTW"),
       sp2("sp2_share", "pass", "ST2_SHARE", share=("u_boundary$chip_rbe2",)),
       sp2("sp2_share_ctl", "fail", "ST2_SHARE", tag="ST2-SHARE"),
       sp2("sp2_xcut", "fail", "ST2_XCUT", tag="ST2-XCUT", xcut=("u_host_if$hif_rec_cfg1",)),
       sp2("sp2_xcut_ctl", "pass", "ST2_XCUT"),
       sp2("sp2_xsame", "pass", "ST2_XSAME", xcut=("u_host_if$hif_rec_cfg1",))]

# T1 strict (t1.md T1-R1 round 2): per-copy cuts and pads, the mask and the pair setting shared
T1S = part("w7f4_t1_top", ("a", "b"), shared=False, share=("u_boundary$chip_rbe2",), xcut=("u_host_if$hif_rec_cfg1",))
NS = ("T1_SKIP_SAME_TAPE",)
T1S_JOBS = [
    f4("t1s_probe", "probe", T1, T1S, "bmc", 3, "pass", timeout=1800, label="build/memory probe"),
    f4("t1s_bmc", "t1", T1, T1S, "bmc", 20, "pass", timeout=1800),
    f4("t1m_bmc", "t1", T1, T1S, "bmc", 20, "pass", defines=NS, timeout=1800, label="T1-M only"),
    f4("t1m_me_merge_off", "t1", T1, T1S, "bmc", 16, "fail", defines=NS, plant="w7f4_t1_me_merge_off", tag="T1-M",
       timeout=1800),
    f4("t1s_audit_reset", "t1", T1, T1S, "bmc", 12, "fail", init="FREE", tag="T1-M|T1-SAME-TAPE", timeout=900,
       label="assume audit: RESET dropped"),
    f4("t1m_audit_reset", "t1", T1, T1S, "bmc", 12, "fail", init="FREE", defines=NS, tag="T1-M", timeout=900,
       label="assume audit: RESET dropped"),
    f4("t1s_cover", "t1", T1, T1S, "cover", 40, "cover", timeout=2400),
    f4("t1m_kind", "t1", T1, T1S, "prove", 40, "pass", defines=NS, timeout=7200, label="EFFORT F1"),
    f4("t1m_pdr", "t1", T1, T1S, "prove", 40, "pass", defines=NS, engine=PDR, timeout=7200, label="EFFORT F2"),
    f4("t1m_bmc3", "t1", T1, T1S, "bmc", 400, "pass", defines=NS, engine=BMC3, timeout=7200, label="EFFORT F3"),
]
# T2 strict (t2.md T2-R2 round 2): the five recorder-status wires host_if reads cut per copy
# round 3 (pin 4d5de8f5, chip 6853e64e): the same five wires, numbered for that chip (f4_pin.NETS; cd8edb4b had
# _678 _11 _101 _63 _62)
T2S = part("w7f4_t2_top", ("a", "b"), shared=False, cutw=("_673", "_11", "_96", "_58", "_57"))
T2S_JOBS = [
    f4("t2s_probe", "probe", T2, T2S, "bmc", 3, "pass", timeout=1800, label="build/memory probe"),
    f4("t2s_bmc", "t2", T2, T2S, "bmc", 20, "pass", timeout=1800),
    f4("t2s_me_pop_unrec", "t2", T2, T2S, "bmc", 80, "fail", plant="w7f4_t2_me_pop_unrec", tag="T2-OP", timeout=2400),
    f4("t2s_audit_reset", "t2", T2, T2S, "bmc", 12, "fail", init="FREE", tag="T2-OP", timeout=900,
       label="assume audit: RESET dropped"),
    f4("t2s_cover", "t2", T2, T2S, "cover", 80, "cover", timeout=2400),
    f4("t2s_kind", "t2", T2, T2S, "prove", 40, "pass", timeout=3600),
    f4("t2s_pdr", "t2", T2, T2S, "prove", 40, "pass", engine=PDR, timeout=3600),
]
# T4-G (t4.md; ROUND2.md item 4) on V-PART (CNT free; T4-R4) and, as corroboration, with the product counter kept
T4G = ("CHK_T4G",)
T4PK = part("w7f4_t4_top", keep=("u_boundary$chip_cycle",))
T4G_JOBS = [
    f4("t4g_probe", "probe", T4, T4P, "bmc", 3, "pass", defines=T4G + ALLCHK, timeout=1800, label="build/memory probe"),
    f4("t4g_bmc", "t4", T4, T4P, "bmc", 20, "pass", defines=T4G, timeout=1800),
    f4("t4g_me_merge_off", "t4", T4, T4P, "bmc", 16, "fail", defines=T4G, plant="w7f4_t1_me_merge_off", tag="T4-G-N",
       timeout=1800, label="minimum example (T4-G: a bundle cut short, 1 word for 2)"),
    f4("t4g_audit_reset", "t4", T4, T4P, "bmc", 12, "fail", init="FREE", defines=T4G, tag="T4-G-ORG|T4-G-N|T4-G-END",
       timeout=900, label="assume audit: RESET dropped"),
    f4("t4g_bmc_cnt", "t4", T4, T4PK, "bmc", 20, "pass", defines=T4G, timeout=1800, label="product counter kept"),
    f4("t4g_cover", "t4", T4, T4P, "cover", 60, "cover", defines=T4G + ("COVER_T4",), timeout=2400),
    f4("t4g_kind", "t4", T4, T4P, "prove", 40, "pass", defines=T4G, timeout=7200, label="EFFORT F1"),
    f4("t4g_pdr", "t4", T4, T4P, "prove", 40, "pass", defines=T4G, engine=PDR, timeout=7200, label="EFFORT F2"),
    f4("t4g_bmc3", "t4", T4, T4P, "bmc", 400, "pass", defines=T4G, engine=BMC3, timeout=7200, label="EFFORT F3"),
]


def lem2(k, mode, sfx, depth, expect, engine=SMT, timeout=1800, init="RESET", extra=(), plant=None, tag=None,
         label=None):
    _tag, chk, me, me_depth, prt = LEM[k]
    return f4(f"{k}_{sfx}", k, T4, prt, mode, depth, expect, init=init, defines=(chk,) + tuple(extra), engine=engine,
              timeout=timeout, plant=plant, tag=tag, label=label)


R2_LEM = []
for _k in LEM:
    _tag, _chk, _me, _md, _prt = LEM[_k]
    R2_LEM += [lem2(_k, "bmc", "r2bmc", 20, "pass", timeout=900),
               lem2(_k, "bmc", "r2audit", 12, "fail", init="FREE", tag=_tag, timeout=900,
                    label="assume audit: RESET dropped")]
# minimum examples: shallow ones by smtbmc, deep ones (a host frame, an ARM or a full queue first) by abc bmc3
R2_ME = [lem2(k, "bmc", "r2me", d, "fail", engine=e, plant=LEM[k][2], tag=LEM[k][0], timeout=c)
         for k, d, e, c in (("t4", 40, SMT, 1200), ("l2", 80, SMT, 1200), ("l6", 40, SMT, 1200), ("l7", 40, SMT, 1200),
                            ("l9", 20, SMT, 900), ("l10", 60, SMT, 1200), ("l1", 300, BMC3, 1800),
                            ("l3", 250, BMC3, 1800), ("l4", 250, BMC3, 1800), ("l8", 200, BMC3, 1800),
                            ("l5", 300, BMC3, 1800))]
R2_PDR = [lem2(k, "prove", "r2pdr", 40, "pass", engine=PDR, timeout=c)
          for k, c in (("l7", 900), ("l10", 1500), ("l2", 1500), ("l3", 1500), ("l4", 1500), ("l9", 1800),
                       ("l8", 1800), ("l5", 1800), ("l1", 3300))]
# L1 without HOSTTIMING (ROUND2.md item 5: one assume fewer is a tightening): the audit deeper by bmc3, and PDR
R2_L1N = [lem2("l1", "bmc", "r2audit_ht", 150, "fail", engine=BMC3, extra=("NO_HOSTTIMING",), tag=LEM["l1"][0],
               timeout=1500, label="assume audit: HOSTTIMING dropped"),
          lem2("l1", "prove", "r2pdr_noht", 40, "pass", engine=PDR, extra=("NO_HOSTTIMING",), timeout=1800,
               label="L1 without HOSTTIMING")]
# covers, each in its lemma's job setup (the lemma's define; W定5 (c))
R2_COV = [lem2(k, "cover", "r2cover", d, "cover", timeout=c)
          for k, d, c in (("l1", 260, 2700), ("l2", 280, 2700), ("l3", 120, 2400), ("l4", 120, 2400), ("l6", 40, 1500),
                          ("l7", 80, 2400), ("l8", 40, 1500), ("l9", 80, 2400), ("l10", 120, 2400), ("l5", 30, 900))]
R2_T4 = [f4("t4_r2cover", "t4", T4, T4P, "cover", 60, "cover", defines=("COVER_T4",), timeout=1800),
         f4("t4_r2cover_boot", "t4", T4, T4P, "cover", 120, "cover", defines=("COVER_BOOT",), timeout=1800),
         f4("l6_kind_f2", "l6", T4, T4P, "prove", 40, "pass", defines=("CHK_L6",), timeout=7200, label="EFFORT F1"),
         f4("l6_pdr_f2", "l6", T4, T4P, "prove", 40, "pass", defines=("CHK_L6",), engine=PDR, timeout=7200,
            label="EFFORT F2"),
         f4("l6_bmc3_f2", "l6", T4, T4P, "bmc", 400, "pass", defines=("CHK_L6",), engine=BMC3, timeout=7200,
            label="EFFORT F3"),
         f4("t4_kind_f2", "t4", T4, T4P, "prove", 40, "pass", defines=("CHK_T4",), timeout=7200, label="EFFORT F1"),
         f4("t4_pdr_f2", "t4", T4, T4P, "prove", 40, "pass", defines=("CHK_T4",), engine=PDR, timeout=7200,
            label="EFFORT F2"),
         f4("t4_bmc3_f2", "t4", T4, T4P, "bmc", 400, "pass", defines=("CHK_T4",), engine=BMC3, timeout=7200,
            label="EFFORT F3")]
F4_JOBS = F4_JOBS + SP2 + T1S_JOBS + T2S_JOBS + T4G_JOBS + R2_LEM + R2_ME + R2_PDR + R2_L1N + R2_COV + R2_T4



# ======== round 3 (docs/plans/w7-f4/ROUND3.md; pin 4d5de8f5, chip 6853e64e; rulings W7-131 items 2-3, W7-141) ========
# Every job of this table (rounds 1-3) is keyed on the chip of the pin: test/formal/f4_pin.py refuses a job whose "chip"
# is not the sha256 of the chip judged (README 14.5, round-3 item 3). The round-1 and round-2 job names are reused for
# the W定14 rerun on this pin.
F4_CHIP = "6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180"

# effort-floor batch (EFFORT.txt F1-F3; ROUND3.md item 2): T2, T1-M, T4-P, T4-G, L6 x (k-induction 2 h, PDR, bmc3 2 h), L8
# and L9 PDR. PDR caps 12600 s (the floor's 2 h and more, below the 4 h of one bm2 job); bmc3 (F3) to depth 3000, so it
# runs its 2 h and K is the last frame it finished.
T2_FLOOR = [
    f4("t2s_kind_f", "t2", T2, T2S, "prove", 40, "pass", timeout=7200, label="EFFORT F1"),
    f4("t2s_pdr_f", "t2", T2, T2S, "prove", 40, "pass", engine=PDR, timeout=12600, label="EFFORT F2"),
    f4("t2s_bmc3_f", "t2", T2, T2S, "bmc", 3000, "pass", engine=BMC3, timeout=7200, label="EFFORT F3"),
]
T1M_FLOOR = [
    f4("t1m_kind_f", "t1", T1, T1S, "prove", 40, "pass", defines=NS, timeout=7200, label="EFFORT F1"),
    f4("t1m_pdr_f", "t1", T1, T1S, "prove", 40, "pass", defines=NS, engine=PDR, timeout=12600, label="EFFORT F2"),
    f4("t1m_bmc3_f", "t1", T1, T1S, "bmc", 3000, "pass", defines=NS, engine=BMC3, timeout=7200, label="EFFORT F3"),
]


def floor3(k, prt, chk, name):
    return [f4(f"{name}_kind_f3", k, T4, prt, "prove", 40, "pass", defines=chk, timeout=7200, label="EFFORT F1"),
            f4(f"{name}_pdr_f3", k, T4, prt, "prove", 40, "pass", defines=chk, engine=PDR, timeout=12600,
               label="EFFORT F2"),
            f4(f"{name}_bmc3_f3", k, T4, prt, "bmc", 3000, "pass", defines=chk, engine=BMC3, timeout=7200,
               label="EFFORT F3")]


R3_FLOOR = (T2_FLOOR + T1M_FLOOR + floor3("t4", T4P, ("CHK_T4",), "t4p") + floor3("t4", T4P, T4G, "t4g")
            + floor3("l6", T4P, ("CHK_L6",), "l6")
            + [lem2("l8", "prove", "r3pdr", 40, "pass", engine=PDR, timeout=7200, label="2 h (W7-131)"),
               lem2("l9", "prove", "r3pdr", 40, "pass", engine=PDR, timeout=7200, label="2 h (W7-131)")])


# deep-cover witnesses (ROUND3.md item 3; f4_pin.py "witness"): the cover written negated as an assertion, abc bmc3; a
# counterexample = cover reached (a cover, with its depth and time; never an assertion check). Setups = the cover jobs'.
# @COVER-HOSTTIMING is not witnessed: it is the pair of @ASSUME-HOSTTIMING (the runner's pairing rule needs its cover).
def wit(cover, k, props, prt, defines, depth, timeout):
    j = f4(f"w_{k}_{cover.lower().replace('-', '_')}", k, props, prt, "bmc", depth, "fail",
           defines=tuple(defines) + ("COVER_JOB",),
           engine=BMC3, tag="COVER-" + cover, timeout=timeout,
           label="cover witness (negated cover; a FAIL = cover reached, not an assertion check)")
    j["witness"] = "COVER-" + cover
    return j


_W = [("ARM", "t1", T1, T1S, NS, 400, 3600)]  # NS: in r3w @T1-SAME-TAPE failed first (step 7)
_W += [(c, "t4p", T4, T4P, ("COVER_T4",), 800, 7200) for c in ("TAKE", "PCHANGE")]
_W += [(c, "t4g", T4, T4P, T4G + ("COVER_T4",), 800, 7200) for c in ("TAKE", "PCHANGE")]
_W += [(c, "boot", T4, T4P, ("COVER_BOOT",), 400, 3600) for c in ("BOOTW", "NINE", "WIN-B")]
_W += [(c, "l1", T4, T4P, ("CHK_L1",), 400, 3600) for c in ("PAIR", "RECCLOSE", "ARMSTROBE", "L1-OP",
                                                             "L1-MARK", "L1-RECCFG")]
_W += [(c, "l2", T4, T4P_SCRUB, ("CHK_L2",), 600, 3600) for c in ("BUSYFRAME", "WEND", "AFTER")]
_W += [(c, "l3", T4, T4P, ("CHK_L3",), 400, 3600) for c in ("L3-WIN-R", "L3-WIN-B", "AFTER-WIN")]
_W += [(c, "l4", T4, T4P, ("CHK_L4",), 400, 3600) for c in ("L4-EIGHT", "L4-NINE", "SEVEN-PAIR")]
_W += [("L5-AT-CAP7", "l5", T4, T4P, ("CHK_L5",), 1200, 12600)]
# REFUSE: in r3w abc logged an output asserted at frame 503 at 12526 s, the 12600 s cap came before the trace
_W += [("REFUSE", "l5", T4, T4P, ("CHK_L5",), 1200, 18000)]
_W += [(c, "l6", T4, T4P, ("CHK_L6",), 1200, 12600) for c in ("L6-WRAP",)]
_W += [(c, "l6", T4, T4P, ("CHK_L6",), 600, 3600) for c in ("READWRITE",)]
_W += [(c, "l7", T4, T4P, ("CHK_L7",), 600, 7200) for c in ("REARM",)]
_W += [(c, "l8", T4, T4P, ("CHK_L8",), 1200, 12600) for c in ("CLOSE-ATCAP",)]
_W += [(c, "l9", T4, T4P, ("CHK_L9",), 600, 7200) for c in ("L9-PCHANGE",)]
_W += [(c, "l10", T4, T4P, ("CHK_L10",), 400, 3600) for c in ("ARM2", "ARM3", "L10-REFUSED")]
R3_WIT = [wit(c, k, pr, pt, d, dp, to) for c, k, pr, pt, d, dp, to in _W]

F4_JOBS = F4_JOBS + R3_FLOOR + R3_WIT
for _j in F4_JOBS:
    _j["chip"] = F4_CHIP

# round 3 diagnostic (docs/plans/w7-f4/diag.sh): T2 strict to depth 60 by abc bmc3, for the whole counterexample trace of
# run w7f4-r3fc (t2s_bmc3_f FAIL at step 53); same setup as t2s_bmc3_f, a pass-expected check
R3_DIAG = [f4("t2s_diag", "t2", T2, T2S, "bmc", 60, "pass", engine=BMC3, timeout=2400, label="diagnostic trace")]
for _j in R3_DIAG:
    _j["chip"] = F4_CHIP
F4_JOBS = F4_JOBS + R3_DIAG


# ======== round 4 (docs/plans/w7-f4/ROUND4.md; ruling W7-168; pin 4d5de8f5, chip 6853e64e) ========
# T2 wiring change (t2.md reading T2-R3; W定6, for the reviewer): in the two-copy miter the five recorder status wires
# host_if reads (hw/rtl/chip.ml Host_if.I rec_state, rec_ovf, chain_empty, rec_wcnt, rec_dout) come from the copy's own
# recorder, as in the product: the part has no cutw. Every u_boundary$ register stays cut per copy (the other boundary
# status inputs free per copy), every pad free per copy, rst_n shared; no assume added (RESET only).
# status="free" is the T2-R2 cut of rounds 2-3 (the five wires of f4_pin.NETS cut to a free value per copy), kept as a
# job parameter: T2S above is exactly t2_part("free").
T2_STATUS_WIRES = ("_673", "_11", "_96", "_58", "_57")


def t2_part(status):
    if status not in ("own", "free"):
        raise ValueError(f"t2_part: status {status!r} (own = T2-R3 product wiring, free = T2-R2 cut)")
    return part("w7f4_t2_top", ("a", "b"), shared=False, cutw=T2_STATUS_WIRES if status == "free" else ())


assert t2_part("free") == T2S
T2W = t2_part("own")
T2W_JOBS = [
    f4("t2w_probe", "probe", T2, T2W, "bmc", 3, "pass", timeout=1800, label="build/memory probe"),
    # red first (ROUND4.md item 1): the same props under the T2-R2 cut still give the step-53 counterexample (r3fc)
    f4("t2r2_red", "t2", T2, t2_part("free"), "bmc", 60, "fail", engine=BMC3, tag="T2-OP", timeout=2400,
       label="red first: T2-R2 cut (status free per copy), expected abc bmc3 counterexample at step 53"),
    f4("t2w_bmc", "t2", T2, T2W, "bmc", 20, "pass", timeout=1800),
    f4("t2w_me_pop_unrec", "t2", T2, T2W, "bmc", 80, "fail", plant="w7f4_t2_me_pop_unrec", tag="T2-OP", timeout=2400),
    f4("t2w_audit_reset", "t2", T2, T2W, "bmc", 12, "fail", init="FREE", tag="T2-OP", timeout=900,
       label="assume audit: RESET dropped"),
    f4("t2w_cover", "t2", T2, T2W, "cover", 80, "cover", timeout=2400),
    f4("t2w_kind", "t2", T2, T2W, "prove", 40, "pass", timeout=7200, label="EFFORT F1"),
    f4("t2w_pdr", "t2", T2, T2W, "prove", 40, "pass", engine=PDR, timeout=12600, label="EFFORT F2"),
]
for _j in T2W_JOBS:
    _j["chip"] = F4_CHIP
F4_JOBS = F4_JOBS + T2W_JOBS

# round 4 diagnostics (not verdicts): k-induction at k = 20 for the four properties of ROUND4.md item 2, to read the
# induction counterexample (CTI) the round-3 floor jobs hit (r3fb: t1m :123, t4p :305, t4g :316, l6 :331), before the
# strengthening lemmas are written (EFFORT.txt round-4 addendum). docs/plans/w7-f4/round4.sh prints the trace.
R4_CTI = [
    f4("t1m_cti", "t1", T1, T1S, "prove", 20, "pass", defines=NS, timeout=3600, label="diagnostic: CTI trace"),
    f4("t4p_cti", "t4", T4, T4P, "prove", 20, "pass", defines=("CHK_T4",), timeout=3600, label="diagnostic: CTI trace"),
    f4("t4g_cti", "t4", T4, T4P, "prove", 20, "pass", defines=T4G, timeout=3600, label="diagnostic: CTI trace"),
    f4("l6_cti", "l6", T4, T4P, "prove", 20, "pass", defines=("CHK_L6",), timeout=3600, label="diagnostic: CTI trace"),
]
for _j in R4_CTI:
    _j["chip"] = F4_CHIP
F4_JOBS = F4_JOBS + R4_CTI

# F4 strengthening, one attempt each (ROUND4.md item 2; EFFORT.txt round-4 addendum): the property's job with its lemma
# define (lemmas appended to props/w7f4_t1_top.sv and w7f4_t4_top.sv, each its own @*-L-* tag, proven in the same job;
# the prefix checkers' registers bound by f4_pin.py @IBIND). bmc = sanity of the lemmas before the unbounded jobs.
def lem4(name, k, props, prt, defs, bmc_depth):
    return [f4(f"{name}_lem_bmc", k, props, prt, "bmc", bmc_depth, "pass", defines=defs, timeout=2400,
               label="lemma sanity (bmc)"),
            f4(f"{name}_lem_kind", k, props, prt, "prove", 40, "pass", defines=defs, timeout=7200,
               label="EFFORT F4: F1 with lemmas"),
            f4(f"{name}_lem_pdr", k, props, prt, "prove", 40, "pass", defines=defs, engine=PDR, timeout=12600,
               label="EFFORT F4: F2 with lemmas")]


R4_LEM = lem4("t1m", "t1", T1, T1S, NS + ("T1_LEMMAS",), 12)   # no @IBIND: kept (ROUND6.md item 2)
# Retired in round 6 (docs/plans/w7-f4/ROUND6.md item 2; ruling W7-174): the T4-P, T4-G and L6 lemma jobs need the
# prefix checkers' / bundle observer's registers bound by f4_pin.py @IBIND, which is retired (f4_pin.py refuses every
# active @IBIND line). Their definitions are kept here as the record, out of F4_JOBS (R6_RETIRED below); the lemma
# blocks stay, inactive without their *_LEMMAS define, in props/w7f4_t4_top.sv.
R4_LEM_IBIND = (lem4("t4p", "t4", T4, T4P, ("CHK_T4", "T4P_LEMMAS"), 15)
                + lem4("t4g", "t4", T4, T4P, T4G + ("T4G_LEMMAS",), 15)
                + lem4("l6", "l6", T4, T4P, ("CHK_L6", "L6_LEMMAS"), 12))
for _j in R4_LEM + R4_LEM_IBIND:
    _j["chip"] = F4_CHIP
F4_JOBS = F4_JOBS + R4_LEM


# ======== round 5 (docs/plans/w7-f4/ROUND5.md item 2; ruling W7-170; pin 4d5de8f5, chip 6853e64e) ========
# T4-G, second attempt: the T4G lemma set of round 4 plus @T4G-L-Q (q <= 12) and @T4G-L-BQ (the bundle observer's q_p =
# q of c), appended under T4G_LEMMAS in props/w7f4_t4_top.sv (EFFORT.txt round-5 addendum). Same defines as t4g_lem_*;
# t4g_lem_bmc (round 4, depth 15) carries the two lemmas now and is item 1's lemma sanity. k-induction and abc pdr, each
# capped at 13500 s (<= 4 h with the build, one bm2 job of --limit 14400). No third attempt (ROUND5.md).
R5_T4G = [
    f4("t4g5_lem_kind", "t4", T4, T4P, "prove", 40, "pass", defines=T4G + ("T4G_LEMMAS",), timeout=13500,
       label="EFFORT F4, 2nd attempt (W7-170): F1 with lemmas"),
    f4("t4g5_lem_pdr", "t4", T4, T4P, "prove", 40, "pass", defines=T4G + ("T4G_LEMMAS",), engine=PDR, timeout=13500,
       label="EFFORT F4, 2nd attempt (W7-170): F2 with lemmas"),
]
for _j in R5_T4G:
    _j["chip"] = F4_CHIP


# ======== round 6 (docs/plans/w7-f4/ROUND6.md; rulings W7-174, W7-175) ========
# @IBIND retired: every job that defines T4P_LEMMAS, L6_LEMMAS or T4G_LEMMAS (the R4_LEM_IBIND jobs and R5_T4G, the
# T4-G second attempt) is out of F4_JOBS; definitions kept for the record and for the f4_pin.py selftest (each is
# refused "@IBIND is retired, W7-174"). No FPROOF line depends on any of them.
R6_RETIRED = R4_LEM_IBIND + R5_T4G


# ======== round 7 (docs/plans/w7-f4/ROUND7.md; owner Q27 (a), ruling W7-196; pin 4d5de8f5, chip 6853e64e) ========
# Push K for the tape 3.4 restatement of T1 and T4: abc bmc3 from RESET on the final props, the same setups as the
# round-3 F3 jobs t1m_bmc3_f, t4p_bmc3_f3, t4g_bmc3_f3 (unchanged above), cap 13800 s so that a whole bm2 job (build,
# probe, solver) ends inside one 4 h lock occupation (W定9). Depth 3000 is not reached: each job runs to its cap
# (TIMEOUT) and K = the last frame abc printed as finished. A counterexample stops the property (S14).
R7_K = [
    f4("t1m_bmc3_k7", "t1", T1, T1S, "bmc", 3000, "pass", defines=NS, engine=BMC3, timeout=13800,
       label="round 7 K push (W7-196), as t1m_bmc3_f"),
    f4("t4p_bmc3_k7", "t4", T4, T4P, "bmc", 3000, "pass", defines=("CHK_T4",), engine=BMC3, timeout=13800,
       label="round 7 K push (W7-196), as t4p_bmc3_f3"),
    f4("t4g_bmc3_k7", "t4", T4, T4P, "bmc", 3000, "pass", defines=T4G, engine=BMC3, timeout=13800,
       label="round 7 K push (W7-196), as t4g_bmc3_f3"),
]
for _j in R7_K:
    _j["chip"] = F4_CHIP
F4_JOBS = F4_JOBS + R7_K


# ======== round 7b (ruling W7-211, item 1): the T1 cover gap ========
# @COVER-ARM (w7f4_t1_top.sv:136) witness to at least 193 frames from RESET so that every T1 cover lies within K = 192:
# the setup of w_t1_arm (round 3; unchanged above) with the cap 13800 s (one 4 h lock occupation, W定9); depth bound 400.
_w = wit("ARM", "t1", T1, T1S, NS, 400, 13800)
_w["name"] = "w_t1_arm_k7"
_w["label"] = "round 7b cover witness (W7-211), as w_t1_arm with cap 13800 s; a FAIL = cover reached"
_w["chip"] = F4_CHIP
R7B_WIT = [_w]
F4_JOBS = F4_JOBS + R7B_WIT


# ======== round 7c (ruling W7-232): @COVER-ARM witness, two engines at once ========
# W定5 (c): every T1 cover reachable within K = 192; w_t1_arm_k7 (round 7b) reached frame 124 only. The setup of w_t1_arm
# (unchanged above) with three SAT back ends of abc bmc3 (yosys-abc 'bmc3 -h' on the image: -g Glucose 3.0, -c CaDiCaL;
# default = abc's own solver): first a 900 s calibration of each (w_t1_arm_cal_*), then two 13800 s jobs (one 4 h lock
# each, W定9) run at the same time (w_t1_arm_k7c_*): the default and the faster of -g / -c in the calibration.
def _arm(name, engine, cap, label):
    w = wit("ARM", "t1", T1, T1S, NS, 400, cap)
    w.update(name=name, engine=engine, label=label, chip=F4_CHIP)
    return w


R7C_WIT = [_arm(f"w_t1_arm_cal_{s}", e, 900, f"round 7c calibration (W7-232): {e}, 900 s")
           for s, e in (("d", BMC3), ("g", BMC3 + " -g"), ("c", BMC3 + " -c"))]
R7C_WIT += [_arm(f"w_t1_arm_k7c_{s}", e, 13800, f"round 7c cover witness (W7-232): {e}, cap 13800 s")
            for s, e in (("d", BMC3), ("g", BMC3 + " -g"), ("c", BMC3 + " -c"))]
F4_JOBS = F4_JOBS + R7C_WIT
