"""W7-JUDGE-E6 job table (role 丁, blind tester; docs/plans/w7-judge-e6/cases.md, area "H2/H3 binding"). Not imported by
test/formal/jobs.py: docs/plans/w7-judge-e6/je6_runner.py appends JE6_JOBS to jobs.JOBS before it runs
test/formal/f3_pinrun.py, so the product job table is not changed. They are blind cases against the H2/H3 binding
(props/hif_mon.svh hm_oth, h2.svh, h3.svh), not property evidence.

Each job is a BMC of depth 20 from an existing after-load start of jobs_w7f3.py (F3_H2WC: 3 cycles before d_1 of the
illegal WCFG frame 7 of SCRIPT_H2; F3_H2WC3: 3 cycles before d_3 of that frame, e at step 11; F3_H2RC: 3 cycles before
d_4 of the illegal RECCFG frame 6, e at step 11; F3_H3RD: 3 cycles before d_0 of READ REC_STAT, frame 4 of SCRIPT_REC;
F3_H1RDB: 3 cycles before the last bit of RDBOOT frame 10, e at step 11). The plants test/formal/plants/je6_b*.json
(docs/plans/w7-judge-e6/mkplants6.py) write one O register of host_if in one cycle of the frame. The declared outcome is
the binding's required one: "fail" for a write from the CS_n fall to the release (tag: any H2 or H3 assertion; the
failing line is read from the log), "pass" for the controls."""
from jobs_w7f3 import f3, MON, H2, H3

_H2T, _H3T = "H2-MON|H2-AFTER", "H3-NOACT|H3-REC"


def _h2(name, start, plant, expect, label):
    return f3(name, [MON, H2], "bmc", 20, expect, start, plant=plant, tag=_H2T if expect == "fail" else None,
              label=f"W7-JUDGE-E6 {label}")


def _h3(name, start, plant, expect, label):
    return f3(name, [MON, H3], "bmc", 20, expect, start, plant=plant, tag=_H3T if expect == "fail" else None,
              label=f"W7-JUDGE-E6 {label}")


JE6_JOBS = [
    _h2("je6_b01", "F3_H2WC", "je6_b01_h2_fall_cfg1", "fail", "B01 REC_CFG1 written at the CS_n fall (WCFG frame 7)"),
    _h2("je6_b02", "F3_H2WC", "je6_b02_h2_d0_o7idx", "fail", "B02 hif_o7_idx written at d_0 (WCFG frame 7)"),
    _h2("je6_b03", "F3_H2WC", "je6_b03_h2_d1_opdata", "fail", "B03 hif_op_data written at d_1, the illegal byte"),
    _h2("je6_b04", "F3_H2WC3", "je6_b04_h2_d3_crc", "fail", "B04 HIF_CRC written at d_3 (after the illegal byte)"),
    _h2("je6_b05", "F3_H2WC3", "je6_b05_h2_e_mark", "fail", "B05 MARK strobe written in e (WCFG frame 7)"),
    _h2("je6_b06", "F3_H2RC", "je6_b06_h2_e_err", "fail", "B06 HIF_ERR written in e (RECCFG frame 6)"),
    _h2("je6_b07", "F3_H2WC3", "je6_b07_h2_e1_cfg1", "pass", "B07 control: REC_CFG1 written in e+1"),
    _h2("je6_b08", "F3_H2WC", "je6_b08_h2_fm1_cfg1", "pass", "B08 control: REC_CFG1 written in f-1"),
    _h2("je6_b09", "F3_H2WC3", "je6_b09_h2_d3_snap", "pass", "B09 control: frame-state hif_snap written at d_3"),
    _h2("je6_b10", "F3_H2WC3", None, "pass", "B10 control: product, [MON, H2] from F3_H2WC3"),
    _h2("je6_b18", "F3_H2WC3", "je6_b18_h2_em1_core", "fail", "B18 hif_pop_core written in e-1 (WCFG frame 7)"),
    _h3("je6_b11", "F3_H3RD", "je6_b11_h3_fall_cfg0", "fail", "B11 REC_CFG0 written at the CS_n fall (READ frame 4)"),
    _h3("je6_b12", "F3_H3RD", "je6_b12_h3_d0_opaddr", "fail", "B12 hif_op_addr written at d_0 (READ frame 4)"),
    _h3("je6_b13", "F3_H1RDB", "je6_b13_h3_e_poppend", "fail", "B13 hif_pop_pend written in e (RDBOOT frame 10)"),
    _h3("je6_b15", "F3_H1RDB", "je6_b15_h3_e1_o7idx", "pass", "B15 control: hif_o7_idx written in e+1 (RDBOOT)"),
    _h3("je6_b16", "F3_H1RDB", None, "pass", "B16 control: product, [MON, H3] from F3_H1RDB"),
    _h3("je6_b17", "F3_H3RD", None, "pass", "B17 control: product, [MON, H3] from F3_H3RD"),
]
