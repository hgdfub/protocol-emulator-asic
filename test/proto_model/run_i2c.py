#!/usr/bin/env python3
"""Run the I2C cases W-11..W-21 and Q10 of the WP8b matrix on the reference model and judge every run (W3 WP8b step
B9; sub-plan docs/plans/2026-11-15-w3-wp8b-subplan.md section 3 rows W-11..W-21, section 2 rows R5-R8, section 7
Q5, Q10). Cases, host configuration and commands: i2ccases.py. Shared helpers (hygiene with ruling Q7, views):
run_matrix.py.

usage: run_i2c.py --master-fw FILE.s --slave-fw FILE.s --out DIR [--cases W-11,...] [--select REGEX] [--mut KEY]
                  [--expect-all-red]
Image protoemu-judge:w3 (pasm, modelrun_cli, sigrok-cli, cocotb + iverilog for Table10I2cMaster).

Every run is a fixed-point replay (fp.py) of its peer: chip = master: peers.I2cSlavePeer (address 0x2A);
chip = slave: i2cmaster.Table10MasterPeer. Reactive hosts (W-14 resync words and pops, W-19 late replies) are
planned from model counts of the closed-loop script (the last replay's stimulus) and the replay is repeated
until the host's OPs no longer change (at most 8 rounds; otherwise a failure).
Judges (columns):
  rc ill rej mw od  run hygiene as run_matrix.py (ruling Q7)
  fp   N9 (b): every replay converged within K = 64 (and the host plan settled)
  v1   check 1 on the judge view (i2c_scl uio_2, i2c_sda uio_3, open-drain; C2, C6)
  c5   check 5: no open-drain pad driven high (pad view)
  c6   check 6 on the pad view;  n9d  N9 (d)
  c8   check 8 (i2c_timing, UM10204 Table 10), role master or slave (slave: only slave-driven rows judged)
  n6   sigrok i2c 0.5.3 (default options; B1 P2) mapped to contract C9 rows + N6 against the expected sequence
  n7   N7 (W-16 only)
  rx   RX words (POP log, then the RX FIFO at the end) = the expected words
  pr   chip = master: the bytes the peer received (writes) = the bytes sent
  n9c  N9 (c) peer-i2c on the final pass (chip = master)
  sil  W-20: during the transfer to the other address the chip drives neither line
  n13  N13 SDA output hold (A2 decision D2): every change of the chip's SDA drive >= 300 ns after the latest SCL
       fall, both roles (test/judges/n13_i2c_sda_hold.py)
"""
import argparse
import json
import math
import pathlib
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "test" / "judges"))
import fp  # noqa: E402
import i2c_timing  # noqa: E402
import i2ccases as ic  # noqa: E402
import n6_i2c_sequence as n6  # noqa: E402
import n7_i2c_timeout as n7  # noqa: E402
import n13_i2c_sda_hold as n13  # noqa: E402  (A2 decision D2, 2026-11-15)
import n9  # noqa: E402
import pads  # noqa: E402
import peers  # noqa: E402
import pm  # noqa: E402
import run_matrix as rm  # noqa: E402
import uartcases as uc  # noqa: E402
import vcd1  # noqa: E402
import views  # noqa: E402

JUDGES = ["rc", "ill", "rej", "mw", "od", "fp", "v1", "c5", "c6", "n9d", "c8", "n6", "n7", "rx", "pr", "n9c", "sil",
          "n13"]
SIG_MAP = {"start": "start", "repeat-start": "repeat-start", "stop": "stop", "ack": "ack", "nack": "nack",
           "address-read": "address-read", "address-write": "address-write", "data-read": "data-read",
           "data-write": "data-write", "warnings": "warning"}


def sigrok_i2c_tsv(vcd_path):
    rows = []
    for cls, name in SIG_MAP.items():
        p = subprocess.run(["sigrok-cli", "-I", "vcd", "-i", str(vcd_path), "-P", "i2c:scl=i2c_scl:sda=i2c_sda",
                            "-A", f"i2c={cls}", "--protocol-decoder-samplenum"], capture_output=True, text=True)
        if p.returncode != 0 or p.stderr.strip():
            raise RuntimeError(f"sigrok-cli i2c {cls}: rc={p.returncode} {p.stderr.strip()}")
        for line in p.stdout.splitlines():
            m = re.fullmatch(r"(\d+)-(\d+) i2c-1: (.*)", line.strip())
            if not m:
                raise RuntimeError(f"unexpected sigrok line {line!r}")
            text = m.group(3)
            if name.startswith(("address", "data")):
                h = re.fullmatch(r".*: ([0-9A-Fa-f]+)", text)
                if not h:
                    continue                    # the R/W bit row ("Read"/"Write") of an address byte
                text = h.group(1)
            rows.append((int(m.group(1)), int(m.group(2)), name, text))
    rows.sort(key=lambda r: r[0])
    return "start_ns\tend_ns\tdecoder\tclass\ttext\n" + "".join(f"{a}\t{b}\ti2c\t{c}\t{t}\n" for a, b, c, t in rows)


def make_peer(case, stretch=None):
    p = case.plan["peer"]
    ack = (lambda n: n != 3) if p.get("ack3") is False else None
    return peers.I2cSlavePeer(ic.SCL_J, ic.SDA_J, case.mode, ic.ADDR, ack=ack, read_data=bytes(p.get("read_data", [])),
                              stretch=stretch if stretch is not None else p.get("stretch"), hd_ns=p.get("hd_ns", 300))


def run_length(case, n_bytes, extra_ns=0):
    bit = {"Fm": 2600, "Sm": 10400}[case.mode]
    return math.ceil((n_bytes * 9 * bit + 40 * bit + extra_ns) / case.clk)


def closed_counter(case, build, lines, stim, work, tag):
    return uc.Counter([l for l in lines if not l.startswith("run ")], stim, work, tag, build["dir"])


def plan_w14(case, build, lines0, start, stim, work, tag):
    """Reactive W-14 host on the closed-loop script: after each step wait until its RX words are in the RX FIFO,
    pop them, push a resync word after an error step, then push the next step's commands."""
    cnt = closed_counter(case, build, lines0, stim, work, tag)
    ops, log = [], []
    t = start + 20
    deadline_step = run_length(case, 6)
    for k, s in enumerate(case.plan["steps"]):
        if k > 0:
            for w in s["cmds"]:
                ops.append(f"op {t} push {ic.CORE} 0x{w:04X}    # step {k}")
                t += 1
        need = len(s["rx"])
        c = uc.wait_until(cnt, "RXF", lambda n, need=need: n >= need, t + 10, t + deadline_step, ops)
        if c is None:
            log.append(f"step {k}: RX FIFO did not reach {need} words by cycle {t + deadline_step}")
            c = t + deadline_step
            pops = int(cnt(c, "RXF", ops))
        else:
            pops = need
        for i in range(pops):
            ops.append(f"op {c + 1 + i} pop {ic.CORE}")
        t = c + 2 + pops
        if s["resync"]:
            ops.append(f"op {t} push {ic.CORE} 0x{ic.RESYNC:04X}    # resync")
            t += 1
        log.append(f"step {k}: {pops} words at cycle {c}" + (", resync" if s["resync"] else ""))
    return ops, log, t


def plan_w19(case, build, lines0, start, stim, work, tag):
    """W-19 host: each reply byte pushed 20 us after the RX FIFO shows its marker (0x100|a, then each 0x300)."""
    cnt = closed_counter(case, build, lines0, stim, work, tag)
    ops, log = [], []
    t = start + 20
    late = math.ceil(20000 / case.clk)
    end = int([l for l in lines0 if l.startswith("run ")][0].split()[1])
    for k, b in enumerate(case.plan["late_tx"]):
        c = uc.wait_until(cnt, "RXF", lambda n, k=k: n >= k + 1, t, end - late - 10, ops)
        if c is None:
            log.append(f"reply {k}: marker {k + 1} not seen by cycle {end - late - 10}")
            break
        ops.append(f"op {c + late} push {ic.CORE} 0x{ic.hw.i2c_s_reply(b):04X}    # reply {k}, 20 us after the marker")
        log.append(f"reply {k}: marker seen at cycle {c}, pushed at {c + late}")
        t = c + late + 1
    return ops, log, t


def master_setup(case, build):
    plan = case.plan
    if "steps" in plan:
        pre = plan["steps"][0]["cmds"]
        n_bytes = sum(len(s["cmds"]) for s in plan["steps"]) + 4
    else:
        cmds = list(plan["cmds"])
        if case.mut.get("sr_as_stop") and case.cid == "W-13":
            cmds[1] |= ic.F_STOP                        # host mutant: STOP after the write, so the read's START is a S
        if case.mut.get("rd_stop") and case.cid == "W-13b":
            cmds[2] |= ic.F_STOP                        # host mutant (Q14): STOP after the read, so the write's START is a S
        pre = cmds
        n_bytes = len(cmds)
    lines, start, tr = ic.setup_lines(case, build, pre)
    extra = 0
    stretch = plan["peer"].get("stretch") or {}
    extra += sum(stretch.values())
    if plan.get("w16"):
        extra += 37_000_000
    end = start + run_length(case, n_bytes, extra)
    return lines + [f"run {end}"], start, tr


def slave_setup(case, build):
    plan = case.plan
    lines, start, tr = ic.setup_lines(case, build, plan["tx"])
    n_bytes = sum(len(s.get("data", [])) + s.get("n", 0) + (1 if s["op"] in ("write", "read") else 0)
                  for s in plan["steps"])
    extra = 25000 * len(plan.get("late_tx", [])) + 30000 + plan.get("idle_ns", 0)
    end = start + run_length(case, n_bytes, extra)
    return lines + [f"run {end}"], start, tr


def replace_ops(lines, ops, margin=0):
    """lines with the host OPs added; the run is extended to the last OP plus margin cycles (B9 run 1: a W-14 plan
    round put OPs after the planned end, a modelrun script error)."""
    body = [l for l in lines if not l.startswith("run ")]
    end = int([l for l in lines if l.startswith("run ")][0].split()[1])
    if ops:
        end = max(end, max(int(o.split()[1]) for o in ops) + margin)
    return body + ops + [f"run {end}"]


def w16_stretch(case, build, lines, rd):
    """Probe replay without a stretch: delta = the chip's SCL release after bus SCL fall f = 9 (the fall after the
    address byte's ACK; data bit 7 of byte 1 = 0, SDA held low by the master). Stretch (ns from that fall) per
    sub-case: q-2: SCL rises 2 quanta (64 cycles) before q after the release; q+2: 2 quanta after; lt25ms: SCL low
    24 ms from the fall; ge35ms: 35.5 ms."""
    q = ic.tr_timeout(case.clk) * 2 ** ic.K_T
    sub = case.plan["w16"]
    if sub == "lt25ms":
        return 24_000_000, None
    if sub == "ge35ms":
        return 35_500_000, None
    peer = make_peer(case, stretch={})
    probe_lines = [l if not l.startswith("run ") else f"run {int(l.split()[1]) - 37_000_000 // case.clk}" for l in lines]
    r = fp.fixed_point(pm.Script(probe_lines, build["dir"]), peer, None, rd, "probe")
    delta = None
    if r.converged:
        view = views.judge_view(r.final.wave, "i2c", ic.PINS)
        scl, sda = view.changes("i2c_scl"), view.changes("i2c_sda")
        starts = [t for (t, v), (_, pv) in zip(sda[1:], sda) if v == 0 and pv == 1 and pm.value_at(scl, t) == 1]
        falls = [t for t, v in scl[1:] if v == 0 and starts and t > starts[0]]
        pull = pm.pull_trace(r.final.wave, ic.SCL_J)
        rel = [t for t, v in pull[1:] if v == 0 and len(falls) > 9 and t > falls[9]]
        if rel:
            delta = rel[0] - falls[9]
    if delta is None:                    # no transfer in the probe (a red stub): the design tLOW stands in
        delta = ic.DESIGN["Fm"][0]
        ns = delta + (q - 64 if sub == "q-2" else q + 64) * case.clk
        return ns, f"probe: no SCL fall 9 or no chip release after it ({r.summary()[:60]}); delta = tLOW {delta} ns"
    ns = delta + (q - 64 if sub == "q-2" else q + 64) * case.clk
    return ns, f"probe: chip releases SCL {delta} ns after fall 9; q = {q} cycles"


def run_case(case, builds, out):
    rd = out / "runs" / case.run
    rd.mkdir(parents=True, exist_ok=True)
    work = rd / "work"
    info = {"note": case.note}
    t_wall = time.time()
    build = builds[case.role]
    res = {}
    if case.role == "master":
        lines, start, tr = master_setup(case, build)
        stretch = None
        if case.plan.get("w16"):
            ns, msg = w16_stretch(case, build, lines, rd)
            stretch = {9: ns}
            info["w16"] = (msg or "") + f"; stretch {ns} ns from fall 9"
        peer_f = lambda: make_peer(case, stretch=stretch)  # noqa: E731
    else:
        lines, start, tr = slave_setup(case, build)
        end_ns = int(lines[-1].split()[1]) * case.clk
        steps = case.plan["steps"]
        peer_f = lambda: __import__("i2cmaster").Table10MasterPeer(  # noqa: E731
            ic.SCL_J, ic.SDA_J, case.mode, steps, (start + 60) * case.clk, end_ns - 20000, work / "t10")
    reactive = bool(("steps" in case.plan and case.role == "master") or case.plan.get("late_tx"))
    ops, host_log, rounds = [], [], 0
    while True:
        rounds += 1
        peer = peer_f()
        r = fp.fixed_point(pm.Script(replace_ops(lines, ops, run_length(case, 12)), build["dir"]), peer, None, rd,
                           f"fp{rounds}")
        if not reactive or not r.converged or rounds > 8:
            break
        planner = plan_w14 if case.role == "master" else plan_w19
        new_ops, host_log, _ = planner(case, build, replace_ops(lines, []), start, r.stimuli[-1], work, f"cnt{rounds}")
        if new_ops == ops:
            break
        ops = new_ops
    info["fp"] = r.summary() + (f"; host plan rounds {rounds}" if reactive else "")
    info["host"] = host_log
    settled = (not reactive) or (rounds <= 8)
    res["fp"] = rm.verdict([] if r.converged and settled else [info["fp"] if not r.converged else "host plan did not settle"])
    run = r.final if r.converged else (r.runs[-1] if r.runs else None)
    if run is None or run.rc != 0:
        res["rc"] = rm.verdict([f"modelrun rc={run.rc if run else '?'}: {(run.stderr if run else r.reason).strip()[-400:]}"])
        info["wall_s"] = round(time.time() - t_wall, 3)
        return res, info
    res["rc"] = rm.verdict([])
    ill = int(run.export.get(f"core{ic.CORE}.ILL", "0x0"), 16)
    res["ill"] = rm.verdict([f"core 0 trapped: ILL = 1, PC {run.export.get(f'core{ic.CORE}.PC')}"] if ill else [])
    rej, mw, od = rm.notes_split(run.notes)
    res["rej"], res["mw"], res["od"] = rm.verdict(rej[:5]), rm.verdict(mw[:5]), rm.verdict(od[:5])
    info["notes"] = run.notes[:20]
    info["per_use"] = rm.per_use_counts(run.notes)
    clk = case.clk
    view = views.judge_view(run.wave, "i2c", ic.PINS)
    jpath = rd / "judge.vcd"
    rm.write_view(view, jpath)
    rx_words = [w for _, k, w in run.pops if k == ic.CORE] + run.fifo(ic.CORE, "RXF")
    expect_rx = list(case.plan.get("rx", []))
    seq = list(case.plan.get("seq", []))
    i2c = {"mode": case.mode, "role": case.role,
           "configured_tlow_ns": ic.DESIGN[case.mode][0] if case.role == "master" else ic.TABLE10_LOW[case.mode],
           "speed_hz": ic.SPEED[case.mode]}
    if case.plan.get("w16"):
        expect = case.plan["expect"]
        i2c["timeout"] = {"tr": tr, "k_t": ic.K_T, "c_f": ic.C_F, "expect": expect}
        if expect == "abort":
            seq = ["S", "AW:2A", "A"]
            expect_rx = [ic.w_echo(ic.ADDR << 1), ic.ERR_TMO]
        else:
            seq = ["S", "AW:2A", "A", "DW:55", "A", "DW:AA", "A", "P"]
            expect_rx = [ic.w_echo(ic.ADDR << 1), ic.w_echo(0x55), ic.w_echo(0xAA)]
    i2c["expected_sequence"] = seq
    c = views.cfg(clk, "i2c", open_drain=["i2c_scl", "i2c_sda"],
                  events=views.events(run.script_path.read_text(), clk, run.notes), i2c=i2c, rx_words=rx_words)
    (rd / "cfg.json").write_text(views.dump(c))
    try:
        vcd1.validate_view(vcd1.parse_file(str(jpath)), c)
        res["v1"] = rm.verdict([])
    except vcd1.VcdError as e:
        res["v1"] = rm.verdict([str(e)])
    res["c5"] = rm.verdict([f"{p} driven high from cycle {cy}" for p, cy in
                            pads.open_drain_violations(run.wave, clk, ["uio_2", "uio_3"])][:5])
    res["c6"] = rm.verdict([f"{p} cycle {cy}: {g} cycles after the previous edge"
                            for p, cy, g in pads.toggle_violations(run.wave, clk, c["events"], [])][:5])
    res["n9d"] = rm.verdict(n9.outer_side_findings(run.wave, view, ic.PINS))
    f8, rec8 = i2c_timing.check(view, case.mode, case.role, i2c["configured_tlow_ns"])
    res["c8"] = rm.verdict(f8[:8])
    res["n13"] = rm.verdict(n13.findings(view, c)[:8])
    info["c8_records"] = rec8[:12]
    tsv = sigrok_i2c_tsv(jpath)
    (rd / "sigrok.tsv").write_text(tsv)
    res["n6"] = rm.verdict(n6.findings(tsv, c)[:8])
    res["n7"] = rm.verdict(n7.findings(view, c)[:8] if case.plan.get("w16") else [], bool(case.plan.get("w16")))
    res["rx"] = rm.verdict([] if rx_words == expect_rx else
                           ["RX words " + " ".join(f"{x:03X}" for x in rx_words) + ", expected "
                            + " ".join(f"{x:03X}" for x in expect_rx)])
    info["rx_words"] = [f"0x{x:03X}" for x in rx_words]
    dec = []
    for w in rx_words:                           # the driver's decoding (fw/host/words.py), recorded
        try:
            dec.append(ic.hw.i2c_rx_decode(w) if case.role == "master" else ic.hw.i2c_s_decode(w))
        except ValueError as e:
            dec.append(("invalid", str(e)))
    info["rx_decoded"] = [":".join(str(x) for x in d) for d in dec]
    if case.role == "master":
        want = case.plan["peer"].get("received")
        if case.plan.get("w16"):
            want = [0x55, 0xAA] if case.plan["expect"] == "complete" else []
        got = list(peer.received)
        res["pr"] = rm.verdict([] if want is None or got == want else [f"peer received {got}, sent {want}"],
                               want is not None)
        res["n9c"] = rm.verdict(n9.peer_i2c_findings(view, case.mode)[:8])
        info["peer_tokens"] = peer.tokens[:40]
    else:
        res["pr"] = rm.verdict([], False)
        res["n9c"] = rm.verdict([], False)
        info["table10_read"] = (peer.last or {}).get("read")
        info["table10_done"] = (peer.last or {}).get("done")
    if case.plan.get("silent_first"):
        sda, scl = view.changes("i2c_sda"), view.changes("i2c_scl")
        stops = [t for (t, v), (_, pv) in zip(sda[1:], sda) if v == 1 and pv == 0 and pm.value_at(scl, t) == 1]
        t_stop = stops[0] if stops else view.end_time
        drv = [t for j in (ic.SCL_J, ic.SDA_J) for t, v in pm.pull_trace(run.wave, j) if v == 1 and t <= t_stop]
        res["sil"] = rm.verdict([f"the chip pulls a line at {drv[0]} ns, during the transfer to the other address"]
                                if drv else [])
    else:
        res["sil"] = rm.verdict([], False)
    # SCL period inside transfers (risk 7: the Fm period on the model must not be under 2.5 us)
    if case.role == "master":
        scl = view.changes("i2c_scl")
        rises = [t for t, v in scl[1:] if v == 1]
        per = [b - a for a, b in zip(rises, rises[1:]) if b - a < 4 * ic.DESIGN[case.mode][0]]
        info["scl_period_ns"] = [min(per), max(per)] if per else None
    info["wall_s"] = round(time.time() - t_wall, 3)
    return res, info


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--master-fw", required=True)
    ap.add_argument("--slave-fw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cases", default="")
    ap.add_argument("--select", default="")
    ap.add_argument("--mut", default="")
    ap.add_argument("--expect-all-red", action="store_true")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    builds = {"master": uc.assemble(a.master_fw, out, "i2c_master"), "slave": uc.assemble(a.slave_fw, out, "i2c_slave")}
    for r, b in builds.items():
        print(f"firmware {r}: {b['fw']}: {b['count']['total_words']} words (pasm count row: "
              f"{json.dumps(b['count'], separators=(',', ':'))})" + (f"; pasm warnings: {b['warnings']}" if b["warnings"] else ""))
    want = set(a.cases.split(",")) if a.cases else None
    sel = re.compile(a.select) if a.select else None
    mut = {k: True for k in a.mut.split(",") if k}
    results, t_all = [], time.time()
    for case in ic.all_cases():
        if (want and case.cid not in want) or (sel and not sel.search(case.run)):
            continue
        case.mut = dict(mut)
        try:
            res, info = run_case(case, builds, out)
        except Exception as e:  # a harness failure is reported as such, never as a pass
            import traceback
            res, info = {"rc": ("FAIL", [f"harness error: {type(e).__name__}: {e}"])}, {"traceback": traceback.format_exc()}
            print(f"  HARNESS ERROR in {case.run}:\n" + info["traceback"], flush=True)
        fails = sorted(j for j, v in res.items() if v[0] == "FAIL")
        ok = not fails and res.get("rc", ("",))[0] == "PASS"
        results.append({"run": case.run, "case": case.cid, "judges": res, "info": info, "pass": "PASS" if ok else "FAIL",
                        "expect_fail": []})
        pu = info.get("per_use") or {}
        print(f"  {case.run:26} {results[-1]['pass']}  fail={','.join(fails) or '-'}  per-use INBC "
              f"{pu.get('every INBC', '-')} slotJMP {pu.get('JMP in a timeout slot', '-')}  SCL period "
              f"{info.get('scl_period_ns')}  {info.get('fp', '')[:60]}  wall {info.get('wall_s', '?')} s", flush=True)
    lines, flines = [f"{'run':26} " + " ".join(f"{j:4}" for j in JUDGES) + "  cell"], []
    counts = {j: {"PASS": 0, "FAIL": 0, "n/a": 0} for j in JUDGES}
    n_fail = 0
    for row in results:
        js = row["judges"]
        cells = []
        for j in JUDGES:
            if j in js:
                counts[j][js[j][0]] += 1
                cells.append({"PASS": "P", "FAIL": "FAIL", "n/a": "-"}[js[j][0]])
            else:
                cells.append("x")
        n_fail += row["pass"] == "FAIL"
        lines.append(f"{row['run']:26} " + " ".join(f"{c:4}" for c in cells) + f"  {row['pass']}")
        for j in JUDGES:
            if j in js and js[j][0] == "FAIL":
                flines += [f"{row['run']} {j}: {f}" for f in js[j][1]]
    lines.append("")
    lines.append("judge totals: " + "; ".join(f"{j} {c['PASS']}/{c['FAIL']}/{c['n/a']}" for j, c in counts.items())
                 + "  (PASS/FAIL/n-a)")
    by_case = {}
    for row in results:
        by_case.setdefault(row["case"], []).append(row["pass"])
    lines.append("per case: " + "; ".join(f"{k} {v.count('PASS')}/{len(v)} PASS" for k, v in by_case.items()))
    per = {}
    for row in results:
        p = (row["info"] or {}).get("scl_period_ns")
        if p:
            k = row["run"].split(".")[1] + "." + row["run"].split(".")[2]
            per.setdefault(k, []).append(tuple(p))
    for k, v in sorted(per.items()):
        lines.append(f"SCL rise-to-rise period inside transfers, master runs {k}: min {min(x[0] for x in v)} ns, "
                     f"max {max(x[1] for x in v)} ns")
    agg = {}
    for row in results:
        for n in (row["info"] or {}).get("notes", []):
            k = re.sub(r"^cycle \d+: ", "", n)
            agg[k] = agg.get(k, 0) + 1
    for k, v in sorted(agg.items()):
        tag = " [isa 5.10.6 per-use report: not a hygiene failure, ruling Q7]" if rm.per_use_kind("cycle 0: " + k) else ""
        lines.append(f"model note (first 20 per run) {v} times: {k}{tag}")
    lines.append(f"runs: {len(results)}, PASS {len(results) - n_fail}, FAIL {n_fail}; wall {time.time() - t_all:.1f} s"
                 + (f"; configuration mutant {sorted(mut)}" if mut else ""))
    text = "\n".join(lines) + "\n"
    print(text, end="")
    (out / "summary.txt").write_text(text)
    (out / "findings.txt").write_text("\n".join(flines) + ("\n" if flines else ""))
    (out / "results.json").write_text(json.dumps(results, indent=1, default=str))
    harness = [r["run"] for r in results if any("harness error" in f for f in r["judges"].get("rc", ("", []))[1])]
    if harness:
        print(f"HARNESS ERRORS in {len(harness)} runs (not a firmware verdict): {harness[:10]}")
    if a.expect_all_red:
        red = n_fail == len(results) and bool(results) and not harness
        print(f"expect-all-red: {n_fail}/{len(results)} runs red, harness errors {len(harness)} -> "
              f"{'OK' if red else 'NOT ALL RED'}")
        return 0 if red else 1
    return 0 if n_fail == 0 and not harness else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
