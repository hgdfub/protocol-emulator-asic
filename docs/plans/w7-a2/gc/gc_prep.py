#!/usr/bin/env python3
"""W7-A2: the plan of one G-C run on the RTL (role 乙; docs/plans/w7-a2/README.md §2): the W3 case (by run name) with
its firmware assembled, its host configuration, its host policy parameters and (receive) its stimulus, as JSON for
the simulation (gc_tests.py) and the judging (gc_judge.py). Image protoemu-judge:w3 (pasm; cocotb + iverilog for the
UART receive stimulus of uartcases.stimulus, unchanged).

usage: gc_prep.py --case RUN --out DIR [--mut-fw ID] [--mut-cfg KEY] [--tlow-ns NS]
  --mut-fw ID   a firmware mutant of test/proto_model/mutants_{uart,spi,i2c}.py (its textual edit, found exactly once)
  --mut-cfg KEY a configuration mutant key of the case's host_config (case.mut[KEY] = True)
  --tlow-ns NS  (I2C master) the configured tLOW instead of the design point, tHIGH = the design period - NS (v1:214 edge)
Writes DIR/plan.json; prints 'GCPREP ok RUN ...' or 'GCPREP error RUN ...' (exit 1)."""
import argparse
import json
import math
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = pathlib.Path(os.environ.get("HOST_REPO", HERE.parents[3])).resolve()
for d in ("test/proto_model", "test/judges", "fw/host", "test/host"):
    sys.path.insert(0, str(REPO / d))
sys.path.insert(0, str(HERE))
import gcplan  # noqa: E402
import spicases as sc  # noqa: E402
import uartcases as uc  # noqa: E402
import words as hw  # noqa: E402

FW = {("uart", "tx"): "fw/uart/uart_tx.s", ("uart", "rx"): "fw/uart/uart_rx.s", ("spi", None): "fw/spi/spi_master.s",
      ("i2c", "master"): "fw/i2c/i2c_master.s", ("i2c", "slave"): "fw/i2c/i2c_slave.s"}


def all_cases():
    out = {}
    for c in uc.all_cases():
        out[c.run] = ("uart", c)
    for c in sc.all_cases():
        out[c.run] = ("spi", c)
    try:
        import i2ccases as ic
        for c in ic.all_cases():
            out[c.run] = ("i2c", c)
    except ImportError:          # pragma: no cover - i2ccases is in the staged tree
        pass
    return out


def bursts(recs):
    out = []
    for _, a, v in recs:
        if out and out[-1][0] + len(out[-1][1]) == a:
            out[-1][1].append(v)
        else:
            out.append([a, [v]])
    return out


def fw_mutant(proto, mid):
    mod = {"uart": "mutants_uart", "spi": "mutants_spi", "i2c": "mutants_i2c"}[proto]
    m = __import__(mod)
    for row in m.MUTANTS:
        if row[0] == mid:
            return row
    raise KeyError(f"no mutant {mid} in {mod}")


def assemble(proto, key, out, edit=None):
    src = REPO / FW[(proto, key)]
    text = src.read_text()
    if edit is not None:
        old, new = edit
        if text.count(old) != 1:
            raise ValueError(f"mutant edit found {text.count(old)} times in {src}")
        text = text.replace(old, new)
    d = pathlib.Path(out) / "fwsrc"
    d.mkdir(parents=True, exist_ok=True)
    s = d / src.name
    s.write_text(text)
    b = uc.assemble(str(s), out, src.stem)
    words = [int(x.split()[0], 16) for x in b["hex"].read_text().splitlines() if x.strip() and not x.startswith("#")]
    return b, words


def uart_plan(case, out, edit):
    b, words = assemble("uart", case.direction, out, edit)
    recs, y, tr = uc.host_config(case, b)
    fb = uc.frame_bits(case.n, case.parity, case.stop)
    N, H, bN = gcplan.uart_timing(case, uc.NCO[(case.clk, case.baud)], fb)
    p = {"words": words, "cfg_bursts": bursts(recs), "recs": recs, "wrap": list(b["wrap"]), "regs": [[1, y], [2, tr]],
         "y": y, "n": case.n, "frame_bits": fb, "N": N, "H": H, "bN": bN}
    if case.direction == "tx":
        q = uc.q_tx(case.n, case.mut.get("tx_q1"))
        chars = list(case.chars)
        tail = None
        if case.tx_mode == "w01" and q == 2:
            tx_words, tail = hw.uart_tx_pack(chars, case.n)
        else:
            tx_words = uc.pack(chars, case.n, q)
        end_rel = math.ceil(H + 15 * bN) + 200 if case.tx_mode == "w01" else math.ceil(H + (len(chars) + 4) * bN) + 200
        p.update({"chip_cfg": [[0x01, [uc.OSEL_UO_B_TX]]], "q": q, "tx_mode": case.tx_mode, "tx_words": tx_words,
                  "tail": tail, "idle_gap_bits": list(uc.IDLE_GAP_BITS), "end_rel": end_rel,
                  "bound": end_rel + 40 * len(tx_words) * 300 + 400000})
    else:
        cache = pathlib.Path(os.environ.get("GC_STIM_CACHE", str(pathlib.Path(out) / "stimcache")))
        stim = uc.stimulus(case, cache, pathlib.Path(out) / "stimwork")
        _, s_m, _ = uc._setup(case, b, [], b["hex"].name)
        npar = uc.p_bits(case.parity)
        pops = gcplan.uart_rx_pops(case, stim, case.clk, npar)
        end_m = gcplan.uart_rx_end(stim, case.clk, pops)
        p.update({"chip_cfg": [], "stim": {k: stim[k] for k in ("line", "segments", "frames", "glitches", "key")},
                  "s_m": s_m, "pops": pops, "end_m": end_m, "bound": end_m + 400000})
    return p


def spi_plan(case, out, edit):
    b, words = assemble("spi", None, out, edit)
    recs = sc.host_config(case, b)
    tx = sc.tx_words(case)
    c = 256 + b["n"] + 1 + len(recs) + 2
    pre = 2 if case.gapped else sc.FIFO_DEPTH
    s_m = c + pre
    wc = sc.word_cycles(case)
    gap_cycles = []
    if case.gapped:
        g, t = 3 * wc, s_m + 40
        for i in range(len(tx) - 2):
            gap_cycles.append(t)
            t += g if i not in (3,) else 2 * g
        end_m = t + 4 * wc + 400
    else:
        end_m = s_m + 12 * wc + 600
    return {"words": words, "cfg_bursts": bursts(recs), "recs": recs, "wrap": list(b["wrap"]),
            "chip_cfg": [[0x03, [sc.OSEL_UIO_A]]], "regs": [[2, sc.TR_CS]], "tx_words": tx, "gapped": case.gapped,
            "gap_cycles": gap_cycles, "word_cycles": wc, "s_m": s_m, "end_rel": end_m - s_m, "spi": case.spi,
            "bound": end_m - s_m + 400000, "peer": {"sck_j": sc.SCK_J, "cs_j": sc.CS_J, "miso_j": sc.MISO_J,
                                                    "mosi_j": sc.MOSI_J, "h": int(math.floor(case.P)),
                                                    "words": sc.peer_words(case.w)}}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mut-fw", default="")
    ap.add_argument("--mut-cfg", default="")
    ap.add_argument("--tlow-ns", type=int, default=0)
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        cases = all_cases()
        if a.case not in cases:
            raise KeyError(f"no W3 case {a.case}")
        proto, case = cases[a.case]
        edit, mut_desc = None, ""
        if a.mut_fw:
            row = fw_mutant(proto, a.mut_fw)
            if not isinstance(row[3], tuple):
                raise ValueError(f"mutant {a.mut_fw} is not a firmware edit")
            edit, mut_desc = row[3], f"fw:{a.mut_fw}"
        if a.mut_cfg:
            case.mut = {a.mut_cfg: True}
            mut_desc = f"cfg:{a.mut_cfg}"
        if proto == "uart":
            p = uart_plan(case, out, edit)
            p["direction"] = case.direction
        elif proto == "spi":
            p = spi_plan(case, out, edit)
        else:
            import gci2c
            p = gci2c.plan(case, out, edit, a.tlow_ns, assemble, bursts)
            if a.tlow_ns:
                mut_desc = (mut_desc + " " if mut_desc else "") + f"tlow:{a.tlow_ns}ns"
        p.update({"run": a.case, "proto": proto, "cid": case.cid, "clk": case.clk, "mutant": mut_desc,
                  "expect_fail": sorted(case.expect_fail) if hasattr(case, "expect_fail") else []})
        (out / "plan.json").write_text(json.dumps(p, indent=1, default=str))
        print(f"GCPREP ok {a.case} proto={proto} clk={case.clk} words={len(p['words'])} bound={p['bound']}"
              + (f" mutant={mut_desc}" if mut_desc else ""))
        return 0
    except Exception as e:  # noqa: BLE001 - reported as the run's prep failure
        import traceback
        traceback.print_exc()
        print(f"GCPREP error {a.case} {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
