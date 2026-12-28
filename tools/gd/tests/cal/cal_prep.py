#!/usr/bin/env python3
"""W9-GD Q4: the plan of one calibration run of the G-D autonomy check (CALIBRATION FIXTURE, NOT A PROTOCOL).
In the image protoemu-judge:w3 (pasm built by the runner). Builds on the W7-A2 I2C bench (gc_prep.py, gci2c.py) and
the W9-U USB bench (usb_prep.py), both unchanged; writes DIR/plan.json with a "cal" block for cal_tests.py.

usage:
  cal_prep.py i2c --case RUN --variant A|B --out DIR
      the I2C slave (fw/i2c/i2c_slave.s) run RUN of the W3 matrix; B = the master addresses own address ^ 1
  cal_prep.py usb --variant A|B --out DIR
      U-03_p25_r+0.0 (OUT + DATA0, device ACK); B = the same with the last CRC16 bit of DATA0 flipped (before NRZI)
  cal_prep.py fw --fw player|relay --tick P --variant probe|A|B --out DIR [--ref DIR_A --probe DIR_PROBE]
                 [--mode scheduled|stream]
      the calibration firmware on the W-17.Sm.p25 bench (Table10 master, Sm). probe: no master, eight prefilled
      words that pull SDA on every other tick (tick times). A/B: the master's start delay puts the ticks at the
      middle of SCL low (P >= 100) or keeps W3's 60 cycles; the player's levels are the reference slave's SDA pull
      (DIR_A = the I2C A run of W-17.Sm.p25) at each tick; B = the master addresses own address ^ 1.
Prints 'CALPREP ok ...' or 'CALPREP error ...' (exit 1)."""
import argparse
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = pathlib.Path(os.environ.get("HOST_REPO", HERE.parents[3])).resolve()
GC = REPO / "docs" / "plans" / "w7-a2" / "gc"
UG = REPO / "docs" / "plans" / "w9" / "u" / "usbgc"
for d in (HERE, UG, GC, REPO / "test" / "usb_model", REPO / "test" / "judges", REPO / "test" / "proto_model",
          REPO / "fw" / "host", REPO / "test" / "host"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
import calplan as cp  # noqa: E402

SM_CASE = "W-17.Sm.p25"
OWN = 0x2A                       # i2ccases.ADDR
MASTER_DELAY = 60                # gci2c.host: the master starts 60 cycles after START
CLK = 25


def _plan(out):
    return json.loads((pathlib.Path(out) / "plan.json").read_text())


def _write(out, p):
    (pathlib.Path(out) / "plan.json").write_text(json.dumps(p, indent=1, default=str))


def gc_prep(case, out):
    import gc_prep as g
    rc = g.main(["--case", case, "--out", str(out)])
    if rc != 0:
        raise RuntimeError(f"gc_prep {case} rc={rc}")
    return _plan(out)


def prep_i2c(case, variant, out):
    p = gc_prep(case, out)
    if p.get("role") != "slave":
        raise ValueError(f"{case} is not a slave case")
    p["cal"] = {"kind": "i2c", "variant": variant, "base": case}
    if variant == "B":
        p["t10_steps"] = cp.flip_address(p["t10_steps"])
        p["cal"]["perturbation"] = "the master addresses own address ^ 1 (A0 flipped)"
    _write(out, p)
    return p


def prep_usb(variant, out):
    import usb_prep
    import cases
    run = "U-03_p25_r+0.0"
    orig = cases.all_cases
    if variant == "B":
        def patched():
            cs = orig()
            c = next(c for c in cs if c.cid == "U-03")
            if [pk.name for pk in c.packets] != ["OUT", "DATA0"]:
                raise ValueError(f"U-03 packets {[pk.name for pk in c.packets]}, expected OUT, DATA0")
            bits = cp.flip_last_bit(cases.vp.data_packet(cases.PID.DATA0, cases.P_OUT))
            old = c.packets[1]
            # expect stays "ACK": the script's run length and every host time stay those of A (cases.script)
            c.packets[1] = cases.Pkt("DATA0/crc16-last", cases._wrap(bits), old.expect, old.payload, old.gap_after)
            return cs
        usb_prep.cases.all_cases = patched
    try:
        rc = usb_prep.main(["--run", run, "--out", str(out)])
    finally:
        usb_prep.cases.all_cases = orig
    if rc != 0:
        raise RuntimeError(f"usb_prep {run} rc={rc}")
    p = _plan(out)
    p["cal"] = {"kind": "usb", "variant": variant, "base": run}
    if variant == "B":
        p["cal"]["perturbation"] = "the last CRC16 bit of the host DATA0 flipped before NRZI and stuffing"
    _write(out, p)
    return p


def assemble_fw(name, out):
    import uartcases as uc
    b = uc.assemble(str(HERE / f"{name}.s"), str(out), name)
    words = [int(x.split()[0], 16) for x in b["hex"].read_text().splitlines() if x.strip() and not x.startswith("#")]
    if len(words) != b["n"]:
        raise ValueError(f"{name}: {len(words)} words, assembler counted {b['n']}")
    if b["warnings"]:
        raise ValueError(f"{name}: assembler warnings {b['warnings']}")
    return b, words


def fw_recs(b, tick):
    per = 256 * tick
    recs = list(b["recs"])
    ws, we = b["wrap"]
    recs.append(("WRAP", 0x10, ((we if we is not None else 255) << 8) | (ws or 0)))
    recs += [("T_CFG", 0x01, 0), ("NCO_PER_L", 0x02, per & 0xFFFF), ("NCO_PER_H", 0x03, per >> 16),
             ("NCO_H_L", 0x04, 0x0100), ("NCO_H_H", 0x05, 0), ("NCO_CTL", 0x06, 0)]
    return recs


def ref_timing(ref_dir):
    """from the reference I2C A run (real slave, W-17.Sm.p25): SCL falls and SDA pulls, in cycles after the
    master's start (START + MASTER_DELAY)"""
    log = cp.read_pinlog(str(pathlib.Path(ref_dir) / "pins.txt"))
    res = json.loads((pathlib.Path(ref_dir) / "result.json").read_text())
    base = res["s_r"] + MASTER_DELAY - log["meta"]["off"]          # sample index of the master's start
    scl = [(n - base, v) for n, v in cp.bit_changes(log, "uio", 2)]
    falls = [t for (t, v), (_, pv) in zip(scl[1:], scl) if v == 0 and pv == 1 and t > 0]
    rises = [t for (t, v), (_, pv) in zip(scl[1:], scl) if v == 1 and pv == 0 and t > 0]
    if len(falls) < 3:
        raise ValueError(f"reference run: {len(falls)} SCL falls after the master's start")
    lows = sorted(next(r for r in rises if r > f) - f for f in falls[:-1] if any(r > f for r in rises))
    pull = [(n - base, v) for n, v in cp.pull_changes(log, 3)]
    return {"fall0": falls[0], "low": lows[len(lows) // 2], "pull": [(-10 ** 9, 0)] + pull,
            "last": max(t for t, _ in scl + pull)}


def probe_ticks(probe_dir, tick):
    log = cp.read_pinlog(str(pathlib.Path(probe_dir) / "pins.txt"))
    res = json.loads((pathlib.Path(probe_dir) / "result.json").read_text())
    base = res["s_r"] - log["meta"]["off"]
    ch = [n - base for n, _ in cp.pull_changes(log, 3)[1:]]
    t0, per = cp.tick_fit(ch)
    if per != tick:
        raise ValueError(f"probe: ticks every {per} cycles, configured {tick}")
    if len(ch) != 32:
        raise ValueError(f"probe: {len(ch)} SDA changes, 32 expected (8 words x 4 ticks)")
    return t0


def prep_fw(fw, tick, variant, out, ref=None, probe=None, mode="scheduled"):
    p = gc_prep(SM_CASE, out)
    b, words = assemble_fw(fw, out)
    recs = fw_recs(b, tick)
    p.update({"words": words, "recs": recs, "cfg_bursts": [[a, [v]] for _, a, v in recs], "regs": []})
    cal = {"kind": fw, "variant": variant, "tick": tick, "base": SM_CASE, "fw_words": len(words)}
    if variant == "probe":
        p["t10_steps"] = []
        cal.update({"delay": MASTER_DELAY, "levels": [0xFDFD] * 8, "prefill": 8, "mode": "prefill-only"})
    else:
        r = ref_timing(ref)
        t0 = probe_ticks(probe, tick)
        delay = cp.choose_delay(t0, tick, r["fall0"], r["low"], MASTER_DELAY) if tick >= 100 else MASTER_DELAY
        n_ticks = (delay + r["last"] + 40 * tick - t0) // tick + 1
        ticks = [t0 + k * tick for k in range(n_ticks)]
        nib = cp.levels_from_pull(r["pull"], [t - delay for t in ticks])
        cal.update({"delay": delay, "t0": t0, "ref_fall0": r["fall0"], "ref_low": r["low"], "own": OWN})
        if variant == "B":
            p["t10_steps"] = cp.flip_address(p["t10_steps"])
            cal["perturbation"] = "the master addresses own address ^ 1 (A0 flipped)"
        if fw == "player":
            lv = cp.pack_levels(nib)
            cal.update({"levels": lv, "prefill": 8, "mode": mode,
                        "push_at": [t0 + (16 + 16 * j) * tick + tick // 2 for j in range((len(lv) - 8 + 3) // 4)]})
        else:
            steps = (n_ticks + 7) // 8
            cal.update({"levels": [0xFFFF] * 4, "prefill": 4, "mode": "relay", "ack_word": 0xDDDD,
                        "step_at": [t0 + (8 * m + 7) * tick + tick // 2 for m in range(steps)]})
    p["end_rel"] = max(p["end_rel"], (cal.get("push_at") or cal.get("step_at") or [0])[-1] + 40 * tick)
    p["bound"] = p["end_rel"] + 400000
    p["cal"] = cal
    _write(out, p)
    return p


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=("i2c", "usb", "fw"))
    ap.add_argument("--case")
    ap.add_argument("--variant", required=True, choices=("A", "B", "probe"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--fw", choices=("player", "relay"))
    ap.add_argument("--tick", type=int)
    ap.add_argument("--ref")
    ap.add_argument("--probe")
    ap.add_argument("--mode", default="scheduled", choices=("scheduled", "stream"))
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        if a.what == "i2c":
            p = prep_i2c(a.case, a.variant, out)
        elif a.what == "usb":
            p = prep_usb(a.variant, out)
        else:
            if a.variant != "probe" and not (a.ref and a.probe):
                raise ValueError("fw A/B need --ref and --probe")
            p = prep_fw(a.fw, a.tick, a.variant, out, a.ref, a.probe, a.mode)
        c = p["cal"]
        print(f"CALPREP ok {a.what} {c['kind']} variant={a.variant} clk={p['clk']} words={len(p['words'])} "
              f"bound={p['bound']}" + "".join(f" {k}={c[k]}" for k in ("tick", "delay", "t0") if k in c)
              + (f" levels={len(c['levels'])}" if "levels" in c else ""))
        return 0
    except Exception as e:  # noqa: BLE001 - reported as the run's prep failure
        import traceback
        traceback.print_exc()
        print(f"CALPREP error {a.what} {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
