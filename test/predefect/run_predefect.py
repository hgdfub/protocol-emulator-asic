#!/usr/bin/env python3
"""W3-P on the reference model: core0 in SHADOW runs the fw/i2c master program (c02c7ef) with one INIT line, and
listens to (a) the vendored cocotbext-i2c master with its defect (the defect run) and (b) the same transfer made by
the same program in DRIVE (the control). Expectation: docs/plans/w3-predefect-tdd/preregistration.txt (committed
before any run), in code: predefect.py.

usage: run_predefect.py --master-fw fw/i2c/i2c_master.s --out DIR [--clocks 20,25]
Image protoemu-judge:w3 (pasm, modelrun_cli, cocotb + iverilog). Prints per run the latch, the comparison with the
pre-registration and the model notes; writes DIR/results.json and per run DIR/<run>/ (scripts, VCDs, exports).
Exit 0 iff every run matches its pre-registered expectation.

Steps per clock:
  1 assemble fw/i2c/i2c_master.s (DRIVE) and its SHADOW build (predefect.shadow_source); check the SHADOW listing's
    PCs (INIT 0x0E, bit: WAIT TICK 0x14, INB with the SCL side-set 0x1C) before any model run;
  2 defect stimulus: predefect_cocotb.py in iverilog (vendored I2cMaster speed 400e3 + I2cMemory at 0x50);
  3 control stimulus: the DRIVE program with peers.I2cSlavePeer at 0x50, fixed-point replay (fp.py); the bus levels
    of the converged pass, shifted 20 us later;
  4 SHADOW runs on both stimuli; read LATCH.* and DIVCNT from the final-state export; compare.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "test" / "proto_model"))
sys.path.insert(0, str(REPO / "test" / "judges"))
sys.path.insert(0, str(REPO / "fw" / "host"))
import fp  # noqa: E402
import peers  # noqa: E402
import pm  # noqa: E402
import predefect as pd  # noqa: E402
import uartcases as uc  # noqa: E402  (assemble, CFG_ADDR)
import views  # noqa: E402
import words as hw  # noqa: E402

ADDR, DATA = 0x50, [0x55]
OSEL_UIO_A = 0x2100
BUS = REPO / "probe" / "judges" / "i2c-defect" / "i2c_bus.v"
MAKEFILE = """# written by test/predefect/run_predefect.py
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
VERILOG_SOURCES = {bus}
TOPLEVEL = i2c_bus
COCOTB_TEST_MODULES = predefect_cocotb
export PYTHONPATH := {here}:{repo}/test/vendor/cocotbext-i2c:$(PYTHONPATH)
export PD_JOB := {job}
include $(shell cocotb-config --makefiles)/Makefile.sim
"""


def defect_stimulus(work, start_ns=30000, tail_ns=20000):
    work.mkdir(parents=True, exist_ok=True)
    out = work / "result.json"
    job = {"speed": 400e3, "addr": ADDR, "data": DATA, "start_ns": start_ns, "tail_ns": tail_ns, "out": str(out)}
    (work / "job.json").write_text(json.dumps(job))
    (work / "Makefile").write_text(MAKEFILE.format(bus=BUS, here=HERE, repo=REPO, job=work / "job.json"))
    p = subprocess.run(["make", "-s"], cwd=work, capture_output=True, text=True)
    (work / "make.log").write_text(p.stdout + p.stderr)
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", p.stdout + p.stderr)
    if p.returncode != 0 or not m or m.group(3) != "0" or not out.exists():
        raise RuntimeError(f"cocotb defect stimulus failed: rc={p.returncode} {m.group(0) if m else 'no TESTS line'}")
    r = json.loads(out.read_text())
    return [tuple(x) for x in r["scl"]], [tuple(x) for x in r["sda"]]


def config_lines(build, clk, shadow, c0):
    c = pd.CONFIG[clk]
    doc = [("VPIN_OD", 0x3), ("VPIN_IN", 0x0087), ("SHIFT_CTL", 0x0390), ("T_CFG", 5),
           ("NCO_PER_L", c["nco_per"] & 0xFFFF), ("NCO_PER_H", c["nco_per"] >> 16), ("NCO_H_L", c["nco_h"] & 0xFFFF),
           ("NCO_H_H", c["nco_h"] >> 16), ("NCO_CTL", 0)]
    ws, we = build["wrap"]
    doc.append(("WRAP", ((we if we is not None else 255) << 8) | (ws or 0)))
    lines, cyc = [], c0
    for name, v in doc:
        lines.append(f"op {cyc} wcfg 0 0x{uc.CFG_ADDR[name]:02X} 0x{v:04X}    # {name}")
        cyc += 1
    if shadow:
        lines.append(f"op {cyc} wcfg 0 0x18 0x0003    # SHADOW_A: CHECK vp0 (SCL), vp1 (SDA); LEARN 0")
        lines.append(f"op {cyc + 1} wcfg 0 0x19 0x{(c['L'] << 8) | c['E']:04X}    # SHADOW_EL: E = {c['E']}, L = {c['L']}")
        cyc += 2
    lines.append(f"op {cyc} wcfg 3 0x03 0x{OSEL_UIO_A:04X}    # OSEL_UIO_A: uio[2] <- vp0, uio[3] <- vp1 (rule R0)")
    lines.append(f"op {cyc + 1} wreg 0 2 0x{c['tr']:04X}    # TR: the 30 ms stretch timeout")
    cyc += 2
    for w in hw.i2c_write(ADDR, DATA):
        lines.append(f"op {cyc} push 0 0x{w:04X}    # command (fw/host/words.py)")
        cyc += 1
    if shadow:
        lines.append(f"op {cyc} mode_shadow 0    # switch-MODE OP while HALTED (isa 8.2.2)")
        cyc += 1
    lines.append(f"op {cyc} start 0")
    return lines


def control_stimulus(build, clk, rd):
    lines = [f"# W3-P control: the master program in DRIVE, clk {clk} ns", f"period {clk}",
             f"load 256 0 {build['hex'].name}", "od uio_in_2 uio_in_3"]
    lines += config_lines(build, clk, False, 256 + build["n"] + 1)
    lines.append("run 12000")
    peer = peers.I2cSlavePeer(2, 3, "Fm", ADDR)
    r = fp.fixed_point(pm.Script(lines, build["dir"]), peer, None, rd, "drive")
    if not r.converged:
        raise RuntimeError(f"control DRIVE replay: {r.summary()}")
    view = views.judge_view(r.final.wave, "i2c", {"i2c_scl": "uio_2", "i2c_sda": "uio_3"})
    return list(view.changes("i2c_scl")), list(view.changes("i2c_sda")), r.summary(), peer.tokens


def check_listing(build):
    lst = (build["dir"] / f"{build['dir'].name}.lst").read_text().splitlines()
    by = {}
    for line in lst:
        m = re.match(r"([0-9A-F]{2}) [0-9A-F]{4} \S+ .*\| (.*)$", line)
        if m:
            by[int(m.group(1), 16)] = m.group(2)
    want = {pd.PC_INIT: r"INIT\s+vp1,\s*LOW", pd.PC_BIT_WAIT: r"bit:\s+WAIT TICK", pd.PC_INB_SS: r"INB\s+vp1,\s*ss vp0\.OUT=0"}
    return [f"listing 0x{pc:02X}: {by.get(pc)!r} does not match {rx!r}" for pc, rx in want.items()
            if not re.match(rx, by.get(pc, ""))]


def shadow_run(build, clk, scl, sda, offset_ns, rd, tag):
    lines = [f"# W3-P SHADOW run ({tag}), clk {clk} ns", f"period {clk}", f"load 256 0 {build['hex'].name}"]
    lines += config_lines(build, clk, True, 256 + build["n"] + 1)
    end_ns = max(scl[-1][0], sda[-1][0]) + offset_ns + 40000
    lines.append(f"run {end_ns // clk}")
    s = pm.Script(lines, build["dir"]).with_pads(pd.pad_events(scl, sda, offset_ns))
    return pm.run_modelrun(s, rd, tag)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--master-fw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--clocks", default="20,25")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    src = pathlib.Path(a.master_fw).read_text()
    shadow_src = out / "i2c_master_shadow.s"
    shadow_src.write_text(pd.shadow_source(src))
    drive = uc.assemble(a.master_fw, out, "i2c_master")
    shadow = uc.assemble(shadow_src, out, "i2c_master_shadow")
    print(f"DRIVE build: {drive['count']['total_words']} words; SHADOW build: {shadow['count']['total_words']} words "
          f"(pasm count rows {json.dumps(drive['count'], separators=(',', ':'))} / "
          f"{json.dumps(shadow['count'], separators=(',', ':'))})")
    print("SHADOW build vs fw: " + subprocess.run(["diff", a.master_fw, str(shadow_src)], capture_output=True,
                                                    text=True).stdout.strip().replace("\n", " | "))
    bad = check_listing(shadow)
    print("listing check: " + ("OK (INIT 0x0E, bit: WAIT TICK 0x14, INB ss 0x1C)" if not bad else "; ".join(bad)))
    if bad:
        return 2
    results, ok_all = [], True
    for clk in [int(x) for x in a.clocks.split(",")]:
        rd = out / f"p{clk}"
        rd.mkdir(parents=True, exist_ok=True)
        dscl, dsda = defect_stimulus(rd / "cocotb")
        t_start = pd.start_time(dscl, dsda)
        t_rise = pd.first_scl_rise_after_start(dscl, dsda)
        ninth = pd.scl_fall_after_start(dscl, dsda, 10)          # fall 1 ends the START's hold; falls 2-10: 9 clocks
        cscl, csda, csum, ctok = control_stimulus(drive, clk, rd / "drive")
        for kind, scl, sda, off in (("defect", dscl, dsda, 0), ("control", cscl, csda, 20000)):
            run = shadow_run(shadow, clk, scl, sda, off, rd, f"shadow_{kind}")
            ex = run.export
            info = {"run": f"{kind}.p{clk}", "rc": run.rc, "notes": run.notes[:40],
                    "latch": {k: ex.get(k) for k in ("LATCH.KIND", "LATCH.CYCLE", "LATCH.CORE", "LATCH.PC", "LATCH.VPIN",
                                                    "LATCH.EXPECTED", "LATCH.OBSERVED", "LATCH.ERR", "LATCH.CODE",
                                                    "DIVCNT")}}
            if run.rc != 0:
                f = [f"modelrun rc={run.rc}: {run.stderr.strip()[-300:]}"]
            elif kind == "defect":
                exp = pd.expected_latch(clk, t_rise)
                f = pd.compare_latch(ex, exp)
                ninth_v = ninth // clk + 2 if ninth is not None else None
                cyc = int(ex.get("LATCH.CYCLE", "0x0"), 16)
                if ninth_v is None or not cyc < ninth_v:
                    f.append(f"not within the first byte: detection cycle {cyc}, ninth SCL fall seen in {ninth_v}")
                info.update({"stimulus_start_ns": t_start, "first_scl_rise_ns": t_rise, "ninth_fall_v": ninth_v,
                             "expected": exp, "predicting_pc_t": cyc - pd.LAMBDA - pd.CONFIG[clk]["L"]})
            else:
                f = pd.compare_empty(ex)
                info.update({"drive_replay": csum, "drive_peer_tokens": ctok})
            lag = [n for n in run.notes if "INIT anchor lag" in n]
            want_k = f"INIT anchor lag k = {pd.init_lag(clk)} "
            if not lag or want_k not in lag[0] + " ":
                f.append(f"INIT anchor lag note {lag[:1]}, pre-registered k = {pd.init_lag(clk)}")
            info["findings"] = f
            ok_all &= not f
            results.append(info)
            print(f"== {info['run']}: {'MATCHES the pre-registration' if not f else 'DIFFERS: ' + '; '.join(f)}")
            print(f"   latch {info['latch']}")
            for n in run.notes[:12]:
                print(f"   note: {n}")
    (out / "results.json").write_text(json.dumps(results, indent=1, default=str))
    print(f"W3-P: {sum(1 for r in results if not r['findings'])}/{len(results)} runs match the pre-registration")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
