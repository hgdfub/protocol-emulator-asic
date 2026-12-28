#!/usr/bin/env python3
"""W11-JUDGE-C3 WS2812 forwarding pixel judge (docs/plans/w11/judge-c3/PROFILE.md section 3). One bench run ->
verdict.json and one 'GC run=...' line. Standard library plus test/judges/vcd1.py, test/host/adapter.py and the
third-party decoder sigrok-cli 0.7.2 / libsigrokdecode 0.5.3 `rgb_led_ws281x` (test/ledger.yaml id sigrok-decoders-c3).

Columns (PASS or FAIL with findings; verdict PASS iff none FAIL):
  rc     harness: run complete, the controller done without error, its DIN pulses as the row says (ws_bus harness),
         sigrok rgb_led_ws281x on DIN = the row's bits and colours, the dump readable
  sig    third party: sigrok rgb_led_ws281x on DOUT: bit, colour and RESET texts in the order it emits them =
         ws_spec.expect's (the forwarded bits of every frame)
  seq, tim, shape, drv  ws_bus (spec-derived; shape is the project rule P6)
  rx     the popped RX words through the plan's rx_format = one colour per frame of 24 bits or more (PROFILE 3.5)
  hyg    FLAGS ILL / OVERRUN, CHIP_STAT OP_REJ, HIF_ERR, pad monitor
usage: ws_judge.py --dir RUNDIR --row 'ROW LINE' [--want W] [--no-sigrok]"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
for _d in ("test/judges", "test/host", "test/proto_model"):
    sys.path.insert(1, os.path.join(REPO, _d))
import c3util as cu  # noqa: E402
import ws_bus as wb  # noqa: E402
import ws_spec as sp  # noqa: E402

COLS = ("rc", "sig", "seq", "tim", "shape", "drv", "rx", "hyg")
LINE = re.compile(r"(\d+)-(\d+) rgb_led_ws281x-1: (.*)")
LEAD_NS = 100000


def sig_parse(lines):
    out = []
    for line in lines:
        m = LINE.fullmatch(line.strip())
        if not m:
            raise RuntimeError(f"unexpected sigrok line: {line!r}")
        out.append(m.group(3))
    return out


def sig_run(bw, d):
    """(texts of DIN, texts of DOUT); the VCDs start 100 us before the first DIN rise (the decoder steps through
    every sample)"""
    rises = cu.edges(bw.changes("din"), 1)
    start = max(0, (rises[0] if rises else 0) - LEAD_NS)
    out = []
    for name in ("din", "dout"):
        p = os.path.join(d, f"sig-ws-{name}.vcd")
        with open(p, "w") as f:
            f.write(cu.vcd_text({name: bw.changes(name)}, bw.end_time, start))
        out.append(sig_parse(cu.sigrok_lines(p, f"rgb_led_ws281x:din={name}")))
        os.remove(p)
    return out[0], out[1]


def _diff(what, texts, want):
    if texts == want:
        return []
    k = next((i for i in range(min(len(texts), len(want))) if texts[i] != want[i]), min(len(texts), len(want)))
    return [f"sigrok rgb_led_ws281x on {what} differs at text {k}: got {texts[k] if k < len(texts) else '(end)'!r}, "
            f"expected {want[k] if k < len(want) else '(end)'!r} ({len(texts)} texts, {len(want)} expected)"]


def sig_findings(din_texts, dout_texts, exp):
    """(harness findings: DIN, sig findings: DOUT)"""
    return _diff("DIN", din_texts, exp["din_sig"]), _diff("DOUT", dout_texts, exp["dout_sig"])


def rx_decode(words, fmt):
    """([24-bit values], findings); ValueError if rx_format is not well formed (PROFILE 3.5)"""
    if not isinstance(fmt, dict) or fmt.get("words") not in (1, 2, 3) or not isinstance(fmt.get("fields"), list):
        raise ValueError("rx_format needs words (1 to 3) and fields")
    n = 0
    for fd in fmt["fields"]:
        if not isinstance(fd, dict) or not {"word", "shift", "bits"} <= set(fd) or not set(fd) <= {"word", "shift", "bits", "rev"}:
            raise ValueError(f"rx_format field {fd!r}")
        if not all(isinstance(fd[k], int) and not isinstance(fd[k], bool) for k in ("word", "shift", "bits")):
            raise ValueError(f"rx_format field {fd!r}")
        if not (0 <= fd["word"] < fmt["words"] and fd["shift"] >= 0 and fd["bits"] >= 1 and fd["shift"] + fd["bits"] <= 16
                and fd.get("rev", 0) in (0, 1)):
            raise ValueError(f"rx_format field {fd!r}")
        n += fd["bits"]
    if n != 24:
        raise ValueError(f"rx_format fields have {n} bits, a record has 24")
    w = fmt["words"]
    vals, f = [], []
    for i in range(0, len(words) - w + 1, w):
        v = 0
        for fd in fmt["fields"]:
            x = (words[i + fd["word"]] >> fd["shift"]) & ((1 << fd["bits"]) - 1)
            if fd.get("rev"):
                x = int(format(x, f"0{fd['bits']}b")[::-1], 2)
            v = (v << fd["bits"]) | x
        vals.append(v)
    if len(words) % w:
        f.append(f"{len(words)} RX words: {len(words) % w} left over after records of {w} words")
    return vals, f


def judge(pw, row, result, plan, din_texts, dout_texts):
    exp = sp.expect(row)
    bw = wb.view(pw)
    bc = wb.check(bw, pw, row, result)
    sh, sg = ([], [])
    if din_texts is not None and dout_texts is not None:
        sh, sg = sig_findings(din_texts, dout_texts, exp)
    cols = {"rc": cu.run_findings(result) + bc["harness"] + sh, "sig": sg, "seq": bc["seq"], "tim": bc["tim"],
            "shape": bc["shape"], "drv": bc["drv"]}
    try:
        vals, rf = rx_decode(list(result.get("pops") or []), (plan or {}).get("rx_format"))
        cols["rx"] = rf + ([] if vals == exp["rx"] else
                           [f"RX colours {' '.join(f'{v:06X}' for v in vals) or '(none)'}, expected "
                            f"{' '.join(f'{v:06X}' for v in exp['rx']) or '(none)'}"])
    except ValueError as e:
        cols["rx"] = [f"plan: {e}"]
    cols["hyg"] = cu.hyg_findings(result)
    return cu.cols_out(cols, COLS), bc["info"]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--row", required=True)
    ap.add_argument("--want", default=None)
    ap.add_argument("--no-sigrok", action="store_true", help="offline only: column sig is reported as not run (FAIL)")
    a = ap.parse_args(argv)
    row = sp.parse_row(a.row)
    want = a.want or row["want"]
    d = a.dir
    info, cols = {}, None
    try:
        result = json.load(open(os.path.join(d, "result.json")))
    except Exception as e:  # noqa: BLE001 - the run left no result: rc FAIL
        result = None
        cols = {c: ("PASS", []) for c in COLS}
        cols["rc"] = ("FAIL", [f"result.json: {type(e).__name__}: {e}"])
    if result is not None:
        try:
            import adapter
            plan = json.load(open(os.path.join(d, "plan.json")))
            pw, pinfo = adapter.pad_wave(cu.read_dump(d))
            bw = wb.view(pw)
            with open(os.path.join(d, "judge.vcd"), "w") as f:
                f.write(cu.vcd_text({n: bw.changes(n) for n in ("din", "dout")}, bw.end_time))
            texts = (None, None) if a.no_sigrok else sig_run(bw, d)
            if texts[0] is not None:
                cu.write_json(os.path.join(d, "sigrok.json"), {"din": texts[0], "dout": texts[1]})
            cols, info = judge(pw, row, result, plan, texts[0], texts[1])
            if texts[0] is None:
                cols["sig"] = ("FAIL", ["sigrok not run (--no-sigrok)"])
            info["origin_ps"] = pinfo.get("origin_ps")
        except Exception as e:  # noqa: BLE001 - a judge that cannot run is a FAIL of the run, never a pass
            import traceback
            cols = {c: ("PASS", []) for c in COLS}
            cols["rc"] = ("FAIL", [f"judge: {type(e).__name__}: {e}", traceback.format_exc()[-1500:]])
    v, ok, fails = cu.verdict(cols, want)
    out = {"run": row["key"], "proto": "ws2812", "row": row["line"], "verdict": v, "want": want, "as_wanted": ok,
           "fails": fails, "judges": cols, "info": info}
    cu.write_json(os.path.join(d, "verdict.json"), out)
    first = next((cols[c][1][0] for c in fails), "")

    def rng(k):
        x = info.get(k)
        return f"{x[0]}..{x[1]}" if x else "-"
    print(f"GC run={row['key']} proto=ws2812 verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
          f"fails={','.join(fails) or '-'} fwd={info.get('fwd_bits')}/{info.get('fwd_expected')} "
          f"delay_ns={rng('delay_ns')} high0_ns={rng('high0_ns')} high1_ns={rng('high1_ns')}"
          + (f" first={first[:200]}" if first else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
