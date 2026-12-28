"""Stub (red run of tests/test_td_d3.py): no run at all."""
import vcd1

START_NS = 0


def _res():
    return {"complete": True, "error": None, "peer": {"done": True, "gave_up": None, "t_end": 0}, "pops": [],
            "drives": [], "pushes": [], "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0, "tx_left": 0},
            "info": {"end_cycle": 0}, "s_r": 0}


def run(row, knobs=None, rt=0, t_max=0):
    ch = {f"uio_{k}_{j}": [(0, 0)] for k in ("oe", "out", "in") for j in range(8)}
    ch.update({f"uo_out_{j}": [(0, 0)] for j in range(7)})
    return vcd1.Wave(ch, 0), _res(), {}, {"t_end": 0, "errors": []}


def silent(row):
    return run(row)[:3]


def duration_cycles(row):
    return 0
