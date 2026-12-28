#!/usr/bin/env python3
"""W11-JUDGE-C2 PS/2 device judge (role 壬; docs/plans/w11/judge-c2/PROFILE.md §2). One bench run -> verdict.json
and one 'GC run=...' line. Standard library plus test/judges/vcd1.py, test/host/adapter.py (pin dump -> pad view)
and the third-party decoder sigrok-cli 0.7.2 / libsigrokdecode 0.5.3 `ps2` (test/ledger.yaml id sigrok-decoders).

Columns (PASS or FAIL with findings; verdict PASS iff none FAIL):
  rc   harness: host run complete, the peer done without error, the peer's sent frames = the row's tx steps, the
       host's own timing (ps2_bus harness), the pin dump readable
  sig  sigrok ps2 on each segment of the bus between the host's CLK pulls (the 0.5.3 decoder emits a frame only at
       the 12th CLK fall, SRD ps2 L085-L093): the decoded frames in order = the row's complete frames: 'Data: bb',
       'Parity OK' (host frames with :par: 'Parity error'), the 11th bit 1 for a device frame (stop) and 0 for a
       host frame (the line-control bit, or DATA still held low by the host for :frmN)
  seq, tim, drv  ps2_bus (spec-derived)
  rx   the popped RX words, classified by the plan's rx_format, = PROFILE §2.5
  hyg  FLAGS ILL / OVERRUN, CHIP_STAT OP_REJ, HIF_ERR, pad monitor
usage: ps2_judge.py --dir RUNDIR --row 'ROW LINE' [--want W] [--no-sigrok]"""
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
import c2util as cu  # noqa: E402
import ps2_bus as pb  # noqa: E402
import ps2_spec as sp  # noqa: E402

COLS = ("rc", "sig", "seq", "tim", "drv", "rx", "hyg")
LINE = re.compile(r"(\d+)-(\d+) ps2-1: (.*)")


# ---------------------------------------------------------------- sigrok (third party)
def sig_segments(bw):
    """[(a, b_cut)] of the segments that hold chip clocks; b_cut includes the closing host CLK fall"""
    dec = pb.decode(bw)
    out = []
    for s in dec["segments"]:
        if s["pulses"]:
            out.append((s["a"], min(s["b"] + 1000, bw.end_time) if s["closed"] else bw.end_time))
    return out


def sig_parse(lines):
    """sigrok-cli ps2 lines of one segment -> [{"byte", "par": "ok"|"err", "bits": [11 values]}]"""
    words, pars, bits = [], [], []
    for line in lines:
        m = LINE.fullmatch(line.strip())
        if not m:
            raise RuntimeError(f"unexpected sigrok line: {line!r}")
        ss, txt = int(m.group(1)), m.group(3)
        if txt in ("0", "1"):
            bits.append((ss, int(txt)))
        elif txt.startswith("Data: "):
            words.append((ss, int(txt[6:], 16)))
        elif txt == "Parity OK":
            pars.append("ok")
        elif txt == "Parity error":
            pars.append("err")
        elif txt in ("Start bit", "Stop bit"):
            pass
        else:
            raise RuntimeError(f"unexpected sigrok ps2 text: {txt!r}")
    bits.sort()
    if len(words) != len(pars) or len(bits) != 11 * len(words):
        raise RuntimeError(f"sigrok ps2: {len(words)} words, {len(pars)} parity rows, {len(bits)} bits")
    out = []
    for k, (_, w) in enumerate(sorted(words)):
        out.append({"byte": w, "par": pars[k], "bits": [b for _, b in bits[11 * k:11 * k + 11]]})
    return out


def sig_run(bw, d):
    frames = []
    for n, (a, b) in enumerate(sig_segments(bw)):
        p = os.path.join(d, f"sig-{n:02d}.vcd")
        with open(p, "w") as f:
            f.write(cu.vcd_text({"clk": bw.changes("clk"), "data": bw.changes("data")}, b, a))
        fr = sig_parse(cu.sigrok_lines(p, "ps2:clk=clk:data=data"))
        for x in fr:
            x["seg"] = n
        frames += fr
        os.remove(p)
    return frames


def sig_findings(sframes, exp):
    want = []
    for e in exp["frames"]:
        if e["kind"] == "abort":
            continue
        par = "err" if e["kind"] == "par" else "ok"
        want.append((e["byte"], par, 1 if e["dir"] == "D" else 0))
    got = [(x["byte"], x["par"], x["bits"][10]) for x in sframes]
    if got == want:
        return []
    k = next((i for i in range(min(len(got), len(want))) if got[i] != want[i]), min(len(got), len(want)))
    fmt = lambda v: " ".join(f"{b:02X}/{p}/{s}" for b, p, s in v)  # noqa: E731
    return [f"sigrok ps2 frames differ at {k}: got {fmt(got[k:k + 3]) or '(end)'}, expected "
            f"{fmt(want[k:k + 3]) or '(end)'} ({len(got)} decoded, {len(want)} expected; byte/parity/11th bit)"]


# ---------------------------------------------------------------- RX and harness
def rx_decode(words, fmt):
    for k in ("byte", "bad"):
        if k not in fmt or not {"mask", "match"} <= set(fmt[k]):
            raise ValueError(f"rx_format needs {k} with mask and match")
    if "shift" not in fmt["byte"]:
        raise ValueError("rx_format byte needs shift")
    recs, f = [], []
    for i, w in enumerate(words):
        hit = [k for k in ("byte", "bad") if (w & fmt[k]["mask"]) == fmt[k]["match"]]
        if len(hit) != 1:
            f.append(f"RX word {i} 0x{w:04X} matches {hit or 'no class'} of rx_format")
            continue
        recs.append(("B", (w >> fmt["byte"]["shift"]) & 0xFF) if hit[0] == "byte" else ("BAD",))
    return recs, f


def rx_text(recs):
    return " ".join(f"{r[1]:02X}" if r[0] == "B" else r[0] for r in recs) or "(none)"


def rc_findings(result, row):
    f = cu.run_findings(result)
    peer = result.get("peer") or {}
    want = [[s["b"], s["err"] or "ok", s["frm"]] for s in row["steps"] if s["k"] == "tx"]
    sent = [[x.get("byte"), x.get("err"), x.get("frm")] for x in peer.get("sent", [])]
    if peer.get("stopped"):            # a patience ran out (the chip's failure, column seq): the row's frames up to it
        if sent != want[:len(sent)]:
            f.append(f"the peer sent {sent} before it stopped ({peer['stopped']}), the row says {want}")
    elif sent != want:
        f.append(f"the peer sent {sent}, the row says {want}")
    return f


def judge(pw, row, result, plan, sframes):
    exp = sp.expect(row)
    bw = pb.view(pw)
    bc = pb.check(bw, pw, row)
    cols = {"rc": rc_findings(result, row) + bc["harness"],
            "sig": sig_findings(sframes, exp) if sframes is not None else [],
            "seq": bc["seq"], "tim": bc["tim"], "drv": bc["drv"]}
    try:
        recs, rf = rx_decode(list(result.get("pops") or []), (plan or {}).get("rx_format") or {})
        cols["rx"] = rf + ([] if recs == exp["rx"] else [f"RX content {rx_text(recs)}, expected {rx_text(exp['rx'])}"])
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
            bw = pb.view(pw)
            with open(os.path.join(d, "judge.vcd"), "w") as f:
                f.write(cu.vcd_text({n: bw.changes(n) for n in bw.names()}, bw.end_time))
            sframes = None if a.no_sigrok else sig_run(bw, d)
            if sframes is not None:
                cu.write_json(os.path.join(d, "sigrok.json"), sframes)
            cols, info = judge(pw, row, result, plan, sframes)
            if sframes is None:
                cols["sig"] = ("FAIL", ["sigrok not run (--no-sigrok)"])
            info["origin_ps"] = pinfo.get("origin_ps")
        except Exception as e:  # noqa: BLE001 - a judge that cannot run is a FAIL of the run, never a pass
            import traceback
            cols = {c: ("PASS", []) for c in COLS}
            cols["rc"] = ("FAIL", [f"judge: {type(e).__name__}: {e}", traceback.format_exc()[-1500:]])
    v, ok, fails = cu.verdict(cols, want)
    out = {"run": row["key"], "proto": "ps2", "row": row["line"], "verdict": v, "want": want, "as_wanted": ok,
           "fails": fails, "judges": cols, "info": info}
    cu.write_json(os.path.join(d, "verdict.json"), out)
    first = next((cols[c][1][0] for c in fails), "")
    print(f"GC run={row['key']} proto=ps2 verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
          f"fails={','.join(fails) or '-'} nominal_bit_ns={info.get('nominal_bit_ns')} "
          f"frames={','.join(info.get('frames', [])) or '-'} first_change_ns={info.get('first_change_ns')}"
          + (f" first={first[:200]}" if first else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
