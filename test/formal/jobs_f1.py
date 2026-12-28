"""W7-F1 job table (role 壬; test/formal/README.md section 1.2 and section 11): P1, P2, P4, B1 on V-CORE, for core 0
(shadow unit, INIT in RTL, LEARN) and core 1 (a non-core0 core), and the V-CORE runner self-test. Registered in jobs.py
by one import line. Effort floor: docs/plans/w7-f1/EFFORT.txt (written before the first unbounded attempt)."""
from jobs import job, SMT, PDR

BMC3 = "abc bmc3"
ENV = "props/vcore_env.svh"  # the bound core's environment (assumes), included first in every V-CORE job

CORES = (0, 1)


def vc(name, group, props, mode, depth, expect, core, init="RESET", **kw):
    # VCORE<n>: the bound core, for the clauses and covers that exist on core 0 only (INIT hold, shadow unit)
    defines = list(kw.pop("defines", ())) + [f"VCORE{core}"]
    return job(name, group, "core", mode, depth, expect, init=init, props=props, core=core, defines=defines,
               timeout=kw.pop("timeout", 1800), **kw)


# V-CORE runner self-test (selftest/test_runner_core.sh): vc_ok_* must be OK, vc_wrong_* WRONG
VC_SELFTEST = [
    vc("vc_ok_bind_c0", "selftest-core", [ENV, "props/p2.svh"], "bmc", 3, "pass", 0, timeout=900),
    vc("vc_ok_bind_c1", "selftest-core", [ENV, "props/p2.svh"], "bmc", 3, "pass", 1, timeout=900),
    # a view that is not the pin's core: the engine variant extra_reg adds a register the product chip does not have
    vc("vc_wrong_view_extra_reg", "selftest-core", [ENV, "props/p2.svh"], "bmc", 3, "pass", 0, hwvar="engine:extra_reg",
       timeout=900, label="runner check: view not the pin's"),
    # a wrong core index: a core-1 job whose props name core 0
    vc("vc_wrong_core_index", "selftest-core", [ENV, "selftest/vc_wrong_index.svh"], "bmc", 3, "pass", 1, timeout=900,
       label="runner check: wrong core index"),
    # a core that does not exist: the bound names u3_* are not in the view
    vc("vc_wrong_core3", "selftest-core", [ENV, "props/p2.svh"], "bmc", 3, "pass", 3, timeout=900,
       label="runner check: no core 3"),
]

ALLTAGS = {
    "p1": ("P1-ONE|P1-POLL|P1-W00|P1-STALLCLS|P1-STALL|P1-NEXT|P1-TICKP|P1-START|P1-STOP|P1-TRAP|P1-RESET|"
           "P1-W01C|P1-W01T|P1-W01W|P1-TR0|P1-STEPEND|P1-TRAPSTOP|P1-DIVHALT|P1-HOLD|P1-PIN|P1-LEARN|P1-ENG|"
           "P1-S5"),
    "p2": "P2-WRAP|P2-SKIP1|P2-SKIP2",
    "p4": "P4-ORDER|P4-COUNT|P4-NOOVW|P4-FULL|P4-RESET",
    "b1": "B1-HOLD|B1-PINS|B1-RESET",
}
# minimum examples (sanity demonstrations, v1:213): planted hw variants of the view, BMC from RESET
PLANTS = {
    "p1": [("nco:same_cycle_consume", "P1-TICKP", 12), ("timer:tout_on_m00", "P1-W00", 12),
           ("timer:ps_not_restarted", "P1-W01C|P1-W01T|P1-W01W|P1-TR0|P1-POLL", 16)],
    "p2": [("core:wrap_ignored", "P2-WRAP|P2-SKIP1|P2-SKIP2", 12)],
    "p4": [("fifo:push_full_with_pop", "P4-ORDER|P4-COUNT|P4-NOOVW|P4-FULL", 24)],
    "b1": [("engine:b1_off_tick", "B1-HOLD", 16)],
}
# The assumes of props/vcore_env.svh each property's jobs use (W7-F1A, ruling W7-251; v1:281, W定5 (d)). An assume
# whose removal still lets the property's proof PASS is removed from all of the property's jobs (fewer assumes: a
# tightening, never a weakening), and the assume audit drops only the assumes kept here. Evidence and runs:
# docs/plans/w7-f1/STATUS.txt, section W7-F1A.
#   p2, b1: none (k-induction k=20 PASS with no assume at all, start FREE: *_kind_noassume, run w7f1-r5b11)
#   p4: RESET only (k-induction k=20 with S2 PASS with RESET as the only assume: *_kind_s2_resetonly, run w7f1-r5b11)
#   p1: RESET and ONE_OP (k-induction k=20 with the @P1-S5 lemmas PASS without OP_HALTED, without HOST_FIFO and without
#       both: p1_c<n>_kind_s5_no_*, run w7f1a-1, FORMAL SUMMARY ok=8 wrong=0)
ENV_ASSUMES = ("ONE_OP", "OP_HALTED", "HOST_FIFO")
USES = {"p1": ("RESET", "ONE_OP"), "p2": (), "p4": ("RESET",), "b1": ()}


def env_defines(p):
    # the defines that switch off every environment assume property p does not use
    return [f"VC_NO_{a}" for a in ENV_ASSUMES if a not in USES[p]]


def proof_init(p):
    # the start of p's BMC and proof jobs: RESET only if p uses @ASSUME-RESET. Covers and minimum examples always start
    # in RESET: their traces must be reachable from the chip reset (W定5 (c), (e)); a trace from RESET is also a trace
    # of the FREE start, so a cover reached from RESET is reached in the FREE setup too.
    return "RESET" if "RESET" in USES[p] else "FREE"


F1_JOBS = []
for _p in ("p1", "p2", "p4", "b1"):
    _props = [ENV, f"props/{_p}.svh"] + (["props/p1b.svh"] if _p == "p1" else [])
    _d, _i = env_defines(_p), proof_init(_p)
    for _c in CORES:
        s = f"{_p}_c{_c}"
        F1_JOBS += [
            # bug finding first: BMC from RESET (V-CORE has no scrub: OPs act from the first cycle after reset)
            vc(f"{s}_bmc", _p, _props, "bmc", 12, "pass", _c, init=_i, defines=_d),
            vc(f"{s}_cover", _p, _props, "cover", 16, "cover", _c, defines=_d),
            # the proof (effort floor docs/plans/w7-f1/EFFORT.txt): k-induction to k = 20, PDR, bmc3 (bounded, 40)
            vc(f"{s}_kind", _p, _props, "prove", 20, "pass", _c, init=_i, defines=_d, timeout=3600),
            vc(f"{s}_pdr", _p, _props, "prove", 20, "pass", _c, init=_i, defines=_d, engine=PDR, timeout=3600),
            vc(f"{s}_bmc3", _p, _props, "bmc", 40, "pass", _c, init=_i, defines=_d, engine=BMC3, timeout=3600),
        ]
        # assume audit (W定5 (d)): each assume the property uses, dropped in turn, must give a counterexample
        for _a in USES[_p]:
            if _a == "RESET":
                F1_JOBS.append(vc(f"{s}_audit_reset", _p, _props, "bmc", 12, "fail", _c, init="FREE", defines=_d,
                                  tag=ALLTAGS[_p], label="audit: @ASSUME-RESET removed"))
            else:
                F1_JOBS.append(vc(f"{s}_audit_{_a.lower()}", _p, _props, "bmc", 12, "fail", _c, init=_i,
                                  defines=_d + [f"VC_NO_{_a}"], tag=ALLTAGS[_p], label=f"audit: @ASSUME-{_a} removed"))
        if _p == "p4":
            F1_JOBS += [
                vc(f"{s}_cover_multi", _p, _props, "cover", 16, "cover", _c, defines=["P4_MULTI"] + _d,
                   label="information: same-cycle RX push requests"),
            ]
        for _v, _tag, _dep in PLANTS[_p]:
            F1_JOBS.append(vc(f"{s}_me_{_v.split(':')[1]}", _p, _props, "bmc", _dep, "fail", _c, hwvar=_v, tag=_tag,
                              defines=_d))
# after run w7f1 batch2 (docs/plans/w7-f1/bm-runs.txt):
_NOENV = ["VC_NO_ONE_OP", "VC_NO_OP_HALTED", "VC_NO_HOST_FIFO"]
for _c in CORES:
    F1_JOBS += [
        # P1 failed in BMC: list every failing clause in one run (smtbmc --keep-going)
        vc(f"p1_c{_c}_bmc_all", "p1", [ENV, "props/p1.svh", "props/p1b.svh"], "bmc", 12, "pass", _c,
           init=proof_init("p1"), defines=env_defines("p1"), engine="smtbmc --keep-going yices",
           label="every failing P1 assertion"),
        # P4: EFFORT.txt S2
        vc(f"p4_c{_c}_kind_s2", "p4", [ENV, "props/p4.svh"], "prove", 20, "pass", _c, init=proof_init("p4"),
           defines=["F1_STRENGTHEN"] + env_defines("p4"), timeout=3600, label="EFFORT S2"),
        vc(f"p4_c{_c}_pdr_s2", "p4", [ENV, "props/p4.svh"], "prove", 20, "pass", _c, engine=PDR, init=proof_init("p4"),
           defines=["F1_STRENGTHEN"] + env_defines("p4"), timeout=3600, label="EFFORT S2"),
    ]
    # P2 and B1: every assume's drop gave no counterexample (audit, batch2); prove them with no assume at all
    # (since W7-F1A the same setup as p2/b1_c<n>_kind; kept as the record of the trial)
    for _p in ("p2", "b1"):
        F1_JOBS.append(vc(f"{_p}_c{_c}_kind_noassume", _p, [ENV, f"props/{_p}.svh"], "prove", 20, "pass", _c,
                          init="FREE", defines=_NOENV, timeout=3600, label="no assume: start FREE, env assumes off"))
# after run w7f1 batch3: P4 with RESET as its only assume (the audit found ONE_OP, OP_HALTED, HOST_FIFO unneeded at 12;
# since W7-F1A the same setup as p4_c<n>_kind_s2; kept as the record of the trial)
for _c in CORES:
    F1_JOBS.append(vc(f"p4_c{_c}_kind_s2_resetonly", "p4", [ENV, "props/p4.svh"], "prove", 20, "pass", _c,
                      defines=["F1_STRENGTHEN"] + _NOENV, timeout=3600, label="EFFORT S2; RESET the only assume"))
# after ruling W7-82 (@P1-ENG bound): P1 with its @P1-S5 lemmas, and minimum examples of the engine and learn parts
_P1 = [ENV, "props/p1.svh", "props/p1b.svh"]
_P1ME = "P1-ENG|P1-PIN|P1-LEARN|P1-STALL|P1-TICKP"
for _c in CORES:
    F1_JOBS += [
        vc(f"p1_c{_c}_kind_s5", "p1", _P1, "prove", 20, "pass", _c, init=proof_init("p1"),
           defines=["F1_STRENGTHEN"] + env_defines("p1"), timeout=3600, label="EFFORT S5"),
        vc(f"p1_c{_c}_pdr_s5", "p1", _P1, "prove", 20, "pass", _c, engine=PDR, init=proof_init("p1"),
           defines=["F1_STRENGTHEN"] + env_defines("p1"), timeout=3600, label="EFFORT S5"),
        vc(f"p1_c{_c}_me_nrzi_inverted", "p1", _P1, "bmc", 16, "fail", _c, hwvar="engine:nrzi_inverted", tag=_P1ME,
           defines=env_defines("p1")),
        vc(f"p1_c{_c}_me_owned_data_slot", "p1", _P1, "bmc", 16, "fail", _c, hwvar="engine:owned_data_slot", tag=_P1ME,
           defines=env_defines("p1")),
    ]
    # W7-F1A trials (ruling W7-251): the P1 proof (k-induction k=20 with the @P1-S5 lemmas) with the assumes whose
    # audit gave no counterexample at depth 12 removed, one at a time and both together (all PASS, run w7f1a-1; since
    # then _no_both is the setup of p1_c<n>_kind_s5; kept as the record of the trial)
    for _n, _off in (("no_op_halted", ["VC_NO_OP_HALTED"]), ("no_host_fifo", ["VC_NO_HOST_FIFO"]),
                     ("no_both", ["VC_NO_OP_HALTED", "VC_NO_HOST_FIFO"])):
        F1_JOBS.append(vc(f"p1_c{_c}_kind_s5_{_n}", "p1", _P1, "prove", 20, "pass", _c, defines=["F1_STRENGTHEN"] + _off,
                          timeout=3600, label=f"W7-F1A trial: EFFORT S5 with {' and '.join(_off)}")),
# learn: core 0 only (the shadow unit and LEARN exist there only)
for _v in ("corelrn:lrn_blocks", "corelrn:lrn_reads_osr", "corelrn:lrn_no_write", "shd:lrn_ignores_mode"):
    F1_JOBS.append(vc(f"p1_c0_me_{_v.split(':')[1]}", "p1", _P1, "bmc", 16, "fail", 0, hwvar=_v, tag=_P1ME,
                      defines=env_defines("p1")))
F1_JOBS = VC_SELFTEST + F1_JOBS
