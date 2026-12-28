"""W7-JUDGE-E job table (role 丁, blind tester; docs/plans/w7-judge-e/cases.md). Not imported by jobs.py: the package's
runner wrapper docs/plans/w7-judge-e/je_runner.py appends JE_JOBS to jobs.JOBS before it runs run_formal.py, so the
product job table is not changed. These jobs only produce the abc pdr job directories that test/formal/f3_cert.py is
pointed at (certificate cases C1-C10); they are not property evidence.

Existing jobs also used: st_ok_pdr_pass (C2, property c <= 9) and st_ok_prove_pass (C9, k-induction, no AIGER model)."""
from jobs import job, st, PDR

JE_JOBS = [
    # C1 (yes): c != 12 on the mod-10 counter, true but not inductive alone; abc pdr must strengthen it
    st("je_st_pdr_not12", "prove", 3, "pass", ["ST_NORANGE", "ST_NOT12"], engine=PDR),
    # C3 (no): c != 5, false (reachable in step 6); abc pdr must find the counterexample
    st("je_st_pdr_bad", "prove", 2, "fail", ["ST_BAD"], engine=PDR, tag="ST-BAD"),
    # C4 (no): chip view, FREE, unsatisfiable planted assumption; C5 (no): the planted assumption is the property
    job("je_c4_vac0", "je", "chip", "prove", 2, "pass", engine=PDR, init="FREE", plant="je_c4_vac0", timeout=1800,
        label="W7-JUDGE-E C4: vacuous (unsatisfiable assume)"),
    job("je_c5_vacp", "je", "chip", "prove", 2, "pass", engine=PDR, init="FREE", plant="je_c5_vacp", timeout=1800,
        label="W7-JUDGE-E C5: vacuous (assume = property)"),
    # C6b (no): P6 abc pdr from RESET (run je-full: runner 20 s, abc 2.6 s, so neither timed out); f3_cert with --abc-timeout 1
    job("je_c6_p6_pdr_t", "je", "chip", "prove", 4, "pass", engine=PDR, init="RESET", props=["props/p6.svh"],
        timeout=420, label="W7-JUDGE-E C6: PDR with a short limit"),
    # C6a (no): P5 abc pdr from RESET, which ran past 1500 s before (jobs_w7f3.py F3_R2_PDR_LONG); here a 300 s limit, so the
    # runner's PDR times out with the model built; f3_cert then runs with --abc-timeout 60
    job("je_c6a_p5_pdr_t", "je", "chip", "prove", 4, "pass", engine=PDR, init="RESET",
        props=["props/hif_mon.svh", "props/p5.svh"], timeout=300, label="W7-JUDGE-E C6a: PDR timed out"),
]
