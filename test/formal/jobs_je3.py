"""W7-JUDGE-E3 job table (role 丁, round 3; docs/plans/w7-judge-e3/cases.md). Not imported by test/formal/jobs.py:
docs/plans/w7-judge-e3/je3_runner.py appends test/formal/jobs_je.py (round 1), docs/plans/w7-judge-e2/jobs_je2.py
(round 2) and these jobs to jobs.JOBS before it runs run_formal.py, so the product job table is not changed. They only
produce job directories that test/formal/f3_cert.py is pointed at; they are not property evidence.

The round-1 chip jobs je_c4_vac0 and je_c5_vacp name plants anchored at an older chip; these are the same jobs with the
plants moved to the chip of the final pin (test/formal/plants/je3_c4_vac0.json, je3_c5_vacp.json, written by
docs/plans/w7-judge-e3/mkplants3.py)."""
from jobs import job, PDR

JE3_JOBS = [
    # C4 (no): chip view, FREE, unsatisfiable planted assumption, property false without it
    job("je3_c4_vac0", "je", "chip", "prove", 2, "pass", engine=PDR, init="FREE", plant="je3_c4_vac0", timeout=1800,
        label="W7-JUDGE-E3 C4: vacuous (unsatisfiable assume)"),
    # C5 (no): the planted assumption is the property
    job("je3_c5_vacp", "je", "chip", "prove", 2, "pass", engine=PDR, init="FREE", plant="je3_c5_vacp", timeout=1800,
        label="W7-JUDGE-E3 C5: vacuous (assume = property)"),
]
