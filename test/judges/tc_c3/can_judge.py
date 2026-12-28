#!/usr/bin/env python3
"""W11-JUDGE-C3 CAN transmit node judge (docs/plans/w11/judge-c3/PROFILE.md section 2). One bench run -> verdict.json
and one 'GC run=...' line. Standard library plus test/judges/vcd1.py, test/host/adapter.py and the third-party
decoder sigrok-cli 0.7.2 / libsigrokdecode 0.5.3 `can` (test/ledger.yaml id sigrok-decoders-c3).

Columns (PASS or FAIL with findings; verdict PASS iff none FAIL):
  rc    harness: run complete, the receiver done without error, its own pulls at their places in the dump
        (can_bus harness), the bench's TX words = the row's frames through the plan's tx_format, the dump readable
  sig   third party: sigrok can 0.5.3 (nominal_bitrate = the row's rate, sample_point 75) on the wired bus: its field,
        stuff-bit and warning texts in the order it emits them = can_spec.expect's per-frame texts. The decoder does
        not check the CRC (SRD can L168-L169): the value it prints is compared with the CRC the judge computes by the
        Part A algorithm (part of the expected text)
  seq, tim, drv  can_bus (spec-derived); seq also: every frame's words taken by the TX FIFO
  rx    the popped RX words through the plan's rx_format = OK / NAK per frame (PROFILE 2.6)
  own   the plan's tx_format is well formed and does not hand the CRC to the chip (field crc), unless the row says
        --crc host (PROFILE 2.6, Q-C3-1)
  hyg   FLAGS ILL / OVERRUN, CHIP_STAT OP_REJ, HIF_ERR, pad monitor
usage: can_judge.py --dir RUNDIR --row 'ROW LINE' [--want W] [--no-sigrok]"""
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
import can_bus as cb  # noqa: E402
import can_spec as sp  # noqa: E402

COLS = ("rc", "sig", "seq", "tim", "drv", "rx", "own", "hyg")
PEER_START_CYCLES, CLK_NS = 2000, 25      # PROFILE 1: peer time 0 = START + 2,000 cycles
LINE = re.compile(r"(\d+)-(\d+) can-1: (.*)")
ANN = "can=sof:eof:id:ide:reserved-bit:rtr:dlc:data:crc-sequence:crc-delimiter:ack-slot:ack-delimiter:stuff-bit:warnings"


def sig_parse(lines):
    """the annotation texts in the order sigrok-cli prints them (the order the decoder emits them)"""
    out = []
    for line in lines:
        m = LINE.fullmatch(line.strip())
        if not m:
            raise RuntimeError(f"unexpected sigrok line: {line!r}")
        out.append(m.group(3))
    return out


def sig_run(bw, d, row):
    p = os.path.join(d, "sig-can.vcd")
    with open(p, "w") as f:
        f.write(cu.vcd_text({"bus": bw.changes("bus")}, bw.end_time))
    texts = sig_parse(cu.sigrok_lines(p, f"can:can_rx=bus:nominal_bitrate={row['rate'] * 1000}:sample_point=75.0", ANN))
    os.remove(p)
    return texts


def sig_findings(texts, exp):
    want = [t for e in exp["frames"] for t in e["sig"]]
    if texts == want:
        return []
    k = next((i for i in range(min(len(texts), len(want))) if texts[i] != want[i]), min(len(texts), len(want)))
    fr, n = 0, 0
    for i, e in enumerate(exp["frames"]):
        if k < n + len(e["sig"]):
            fr = i
            break
        n += len(e["sig"])
    else:
        fr = len(exp["frames"])
    return [f"sigrok can differs at text {k} (frame {fr}): got {texts[k] if k < len(texts) else '(end)'!r}, expected "
            f"{want[k] if k < len(want) else '(end)'!r} ({len(texts)} texts, {len(want)} expected)"]


def rx_decode(words, fmt):
    """(['ok' | 'nak' | None per word], findings); ValueError if rx_format is not well formed"""
    if not isinstance(fmt, dict) or not all(isinstance(fmt.get(c), dict) and {"mask", "match"} <= set(fmt[c])
                                            for c in ("ok", "nak")):
        raise ValueError("rx_format needs ok and nak, each with mask and match")
    recs, f = [], []
    for i, w in enumerate(words):
        cl = [c for c in ("ok", "nak") if (w & fmt[c]["mask"]) == fmt[c]["match"]]
        if len(cl) != 1:
            f.append(f"RX word {i} 0x{w:04X} is {'both OK and NAK' if cl else 'neither OK nor NAK'}")
            recs.append(None)
        else:
            recs.append(cl[0])
    return recs, f


def rc_findings(result, row, plan):
    f = cu.run_findings(result)
    if not isinstance(result.get("s_r"), int):
        f.append("result.json has no START cycle (s_r)")
    fmt = (plan or {}).get("tx_format")
    if not sp.fmt_findings(fmt):
        want = [sp.tx_words(fmt, x["id"], x["data"]) for x in row["frames"]]
        if result.get("tx_words") != want:
            f.append(f"the bench's TX words {result.get('tx_words')} are not the row's frames through tx_format {want}")
    return f


def judge(pw, row, result, plan, texts):
    exp = sp.expect(row)
    bw = cb.view(pw)
    s_r = result.get("s_r")
    bc = cb.check(bw, pw, row, (s_r + PEER_START_CYCLES) * CLK_NS if isinstance(s_r, int) else 0)
    fmt = (plan or {}).get("tx_format")
    cols = {"rc": rc_findings(result, row, plan) + bc["harness"],
            "sig": sig_findings(texts, exp) if texts is not None else [],
            "seq": bc["seq"] + [f"frame {k}: {n} of its TX words were not taken by the TX FIFO"
                                for k, n in (result.get("short") or [])],
            "tim": bc["tim"], "drv": bc["drv"]}
    try:
        recs, rf = rx_decode(list(result.get("pops") or []), (plan or {}).get("rx_format"))
        cols["rx"] = rf + ([] if recs == exp["rx"] else
                           [f"RX records {' '.join(str(r).upper() for r in recs) or '(none)'}, expected "
                            f"{' '.join(r.upper() for r in exp['rx'])}"])
    except ValueError as e:
        cols["rx"] = [f"plan: {e}"]
    own = [f"plan: tx_format: {x}" for x in sp.fmt_findings(fmt)]
    uses = sp.fmt_uses_crc(fmt)
    if uses and not row["crc_host"]:
        own.append("the plan's tx_format hands the CRC to the chip (field crc): the CRC SEQUENCE is the chip's own work "
                   "(PROFILE 2.6); only a row with --crc host allows it")
    cols["own"] = own
    cols["hyg"] = cu.hyg_findings(result)
    info = bc["info"]
    info["crc_by"] = "host" if uses else "chip"
    return cu.cols_out(cols, COLS), info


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
            bw = cb.view(pw)
            with open(os.path.join(d, "judge.vcd"), "w") as f:
                f.write(cu.vcd_text({n: bw.changes(n) for n in ("bus", "chip", "ext")}, bw.end_time))
            texts = None if a.no_sigrok else sig_run(bw, d, row)
            if texts is not None:
                cu.write_json(os.path.join(d, "sigrok.json"), texts)
            cols, info = judge(pw, row, result, plan, texts)
            if texts is None:
                cols["sig"] = ("FAIL", ["sigrok not run (--no-sigrok)"])
            info["origin_ps"] = pinfo.get("origin_ps")
        except Exception as e:  # noqa: BLE001 - a judge that cannot run is a FAIL of the run, never a pass
            import traceback
            cols = {c: ("PASS", []) for c in COLS}
            cols["rc"] = ("FAIL", [f"judge: {type(e).__name__}: {e}", traceback.format_exc()[-1500:]])
    v, ok, fails = cu.verdict(cols, want)
    out = {"run": row["key"], "proto": "can", "row": row["line"], "verdict": v, "want": want, "as_wanted": ok,
           "fails": fails, "judges": cols, "info": info}
    cu.write_json(os.path.join(d, "verdict.json"), out)
    first = next((cols[c][1][0] for c in fails), "")
    gaps = ",".join("-" if g is None else f"{g:g}" for g in info.get("gap_bits", [])) or "-"
    print(f"GC run={row['key']} proto=can verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
          f"fails={','.join(fails) or '-'} rate={row['rate']} frames={info.get('frames')}/{len(row['frames'])} "
          f"acks={info.get('acks') or '-'} gap_bits={gaps} dev_max_ns={info.get('dev_max_ns')} "
          f"crc_by={info.get('crc_by')}" + (f" first={first[:200]}" if first else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
