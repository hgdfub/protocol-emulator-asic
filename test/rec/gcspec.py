#!/usr/bin/env python3
"""W7-A3: the spec of one G-C row on the merged bench (role 乙; docs/plans/w7-a3/README.md §2 "Test identity", §3).

  gcspec.py --key KEY --run RUN --plan PLAN.json --out SPEC.json [--options 'OPT ...']

Static fields only (the row's identity, never a measured value): name = the list key, kind gc, run, options (the list
line's options, in order), mode STREAM, (W, k_trace) and REC_CFG0 of the family (§3), REC_CFG1 0, the trace pads of
the map (FRAME uo_out[0], TRACE[0-2] uo_out[1-3], TRACE[3] uo_out[5]), period_ns = the plan's clock, host a24,
host_seed gcplan.GC_SEED, max_cycles = the plan's bound + 300000 (as run-gc.sh's +maxcyc), and the steps gc_rec.py sends and content.match_spec checks (bring-up, prologue, host frames, epilogue).
Family (tape §12.7 :1540-1564, frozen at A1; contract §3): SPI master rows with the peer half period h (SCK = f/2h):
h >= 6 (SCK <= f/12) default (4, 1), REC_CFG0 0x010D; 4 <= h < 6 (f/12 < SCK <= f/8) spi-fast (4, 0), 0x0105; h < 4
is outside the table: refused (a second-freeze change, dispatch item 4). UART and I2C rows: default.
Prints 'GCSPEC <key> family=<f> wk=4,<k> cfg0=0x.... period_ns=<p>' (exit 0) or 'GCSPEC FAIL <key>: <why>' (exit 1)."""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
GC_SEED = 20261206                 # docs/plans/w7-a2/gc/gcplan.py GC_SEED (checked against it by run-r4 batch tests)
RESET_CYCLES = 10                  # test/host/h0.py RESET_CYCLES
HOST_FRAMES_MAX = 4000             # bound of the host_frames step (W7-N2: at most 617 host frames in a row)
FAMILIES = {"default": (1, 0x010D), "spi-fast": (0, 0x0105)}
OSEL_A, OSEL_B = 0x460F, 0x4C12
PADS = {"frame_pads": [0], "trace_pads": {"0": [1], "1": [2], "2": [3], "3": [5]}}


class SpecError(Exception):
    pass


def family(plan):
    if plan.get("proto") == "spi":
        h = plan["peer"]["h"]
        if not isinstance(h, int) or h < 4:
            raise SpecError(f"SPI peer half period h = {h!r} cycles (SCK = f/{2 * h if isinstance(h, int) else '?'}) "
                            "is outside the A1-frozen table (tape §12.7): not recorded, second freeze")
        return "default" if h >= 6 else "spi-fast"
    if plan.get("proto") not in ("uart", "i2c"):
        raise SpecError(f"plan proto {plan.get('proto')!r} is not uart, spi or i2c")
    return "default"


def steps(cfg0):
    return [
        {"op": "reset", "cycles": RESET_CYCLES},
        {"op": "nop_until_ready", "max": 32, "gap": 16},
        {"op": "frame", "kind": "reccfg", "args": [cfg0, 0], "label": "RECCFG", "mark": "reccfg"},
        {"op": "frame", "kind": "wcfg", "args": [3, 0x00, [OSEL_A, OSEL_B]], "label": "map", "mark": "map"},
        {"op": "read", "ra": 0x38, "n": 2, "save": "id"},
        {"op": "host_frames", "max": HOST_FRAMES_MAX, "label": "the G-C host's frames"},
        {"op": "frame", "kind": "recclose", "label": "RECCLOSE", "mark": "recclose"},
        {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0A, "max": 400, "gap": 64, "save": "rec_stat_end",
         "label": "REC_STAT until STATE 2 and CHAIN_EMPTY"},
        {"op": "idle", "cycles": 20},
    ]


def make(key, run, options, plan):
    fam = family(plan)
    k, cfg0 = FAMILIES[fam]
    return {"name": key, "kind": "gc", "run": run, "options": list(options), "mode": "STREAM", "W": 4, "k_trace": k,
            "cfg0": cfg0, "cfg1": 0, **json.loads(json.dumps(PADS)), "period_ns": plan["clk"], "host": "a24",
            "host_seed": GC_SEED, "family": fam, "max_cycles": int(plan["bound"]) + 300000,
            "source": f"gc:{key}", "steps": steps(cfg0)}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--options", default="")
    a = ap.parse_args(argv)
    try:
        plan = json.load(open(a.plan))
        if plan.get("run") != a.run:
            raise SpecError(f"plan run {plan.get('run')!r} is not {a.run!r}")
        sp = make(a.key, a.run, a.options.split(), plan)
    except (SpecError, OSError, ValueError, KeyError) as e:
        print(f"GCSPEC FAIL {a.key}: {type(e).__name__}: {e}")
        return 1
    with open(a.out, "w") as f:
        json.dump(sp, f, indent=1, sort_keys=True)
    print(f"GCSPEC {a.key} family={sp['family']} wk=4,{sp['k_trace']} cfg0=0x{sp['cfg0']:04X} period_ns={sp['period_ns']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
