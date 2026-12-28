#!/usr/bin/env python3
"""W11-JUDGE-C4 SWD target judge (docs/plans/w11/judge-c4/PROFILE.md §3.10). One bench run -> verdict.json and one
'GC run=...' line. Standard library plus test/judges/vcd1.py, test/host/adapter.py and the third-party decoder
sigrok-cli 0.7.2 / libsigrokdecode 0.5.3 `swd` (test/ledger.yaml id sigrok-decoders).

Columns (PASS or FAIL with findings; verdict PASS iff none FAIL):
  rc    harness: run complete, the host done, its SWCLK cycles and its bits on the bench level as the row says,
        its SWDIO changes at falls only, its drive record as §3.6 and consistent with the dump (swd_bus harness),
        its record of the line = the dump
  sig   third party: sigrok swd 0.5.3 annotation texts of the whole run, in order, = its texts of the correct
        wire of the row (ref_wire: the row's clock and host bits and the target's bits of swd_spec.expect). The
        judge does not predict the decoder: what the decoder makes of a legal row's wire is asked of the decoder
        (repair 3 of 2026-12-23, the third blind round's K3; PROFILE §3.10). That it reads the correct wire of
        every row of the lists as the plain request list (swd_spec.expect's sig) is the calibration's check.
  bits, tim, drv  swd_bus (spec-derived)
  rx    the popped RX words through the plan's rx_format = PROFILE §3.5
  hyg   FLAGS ILL / OVERRUN of every loaded core, CHIP_STAT OP_REJ, HIF_ERR, pad monitor, no push action (§1.2)
usage: swd_judge.py --dir RUNDIR --row 'ROW LINE' [--want W] [--no-sigrok] [--hostcal]
  --hostcal: the run of the bench step hostcal (silent stub chip, bench-side reference target): the reference
             device's recorded drive is put in the chip's place first (hostcal_view)"""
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
import c4util as cu  # noqa: E402
import swd_bus as sb  # noqa: E402
import swd_spec as sp  # noqa: E402
import vcd1  # noqa: E402

PROTO = "swd"
COLS = ("rc", "sig", "bits", "tim", "drv", "rx", "hyg")
LINE = re.compile(r"(\d+)-(\d+) swd-1: (.*)")
PD = "swd:swclk=swclk:swdio=swdio"
HOSTCAL_FORMAT = {"wr": {"mask": 0xFFFC, "match": 0x8000, "a_shift": 0}, "data": "lo_hi"}
REF_DELAY_NS = 100   # the reference wire's target changes this long after the rise (inside §3.4's window)


def sig_parse(lines):
    """sigrok-cli lines of the swd decoder (all annotation classes) -> the texts in the order printed"""
    out = []
    for line in lines:
        m = LINE.fullmatch(line.strip())
        if not m:
            raise RuntimeError(f"unexpected sigrok line: {line!r}")
        out.append(m.group(3))
    return out


def sig_decode(ch, end, d, name):
    """sigrok swd on the two lines ch = {"swclk": changes, "swdio": changes} -> its texts"""
    p = os.path.join(d, name)
    with open(p, "w") as f:
        f.write(cu.vcd_text({"swclk": ch["swclk"], "swdio": ch["swdio"]}, end))
    try:
        return sig_parse(cu.sigrok_lines(p, PD))
    finally:
        os.remove(p)


def sig_run(bw, d):
    """the decoder's texts of the run"""
    return sig_decode({"swclk": bw.changes("swclk"), "swdio": bw.changes("swdio")}, bw.end_time, d, "sig-swd.vcd")


def ref_wire(row):
    """The correct wire of the row (PROFILE §3.4, §3.6, §3.10): SWCLK of the row's period from time 0 (cycle n
    from 1 is low from (n - 1) * T, rises at (n - 1) * T + T / 2 and falls at n * T); the host's bit of a cycle set
    at the fall before it; the target's bit of a cycle (swd_spec.expect: the same list the column bits uses)
    driven from REF_DELAY_NS after the cycle's rise until REF_DELAY_NS after the rise of the first cycle in which
    it does not drive; the released line at the pull-up level.
    -> ({"swclk": changes, "swdio": changes}, end time in ns)"""
    cyc = sp.expect(row)["cyc"]
    per = row["swclk_ns"]
    half = per // 2
    clk, host, chip = [(0, 0)], [(0, None)], [(0, None)]
    for i, c in enumerate(cyc):
        clk += [(i * per + half, 1), ((i + 1) * per, 0)]
        if c["host"] != host[-1][1]:
            host.append((i * per, c["host"]))
        if c["chip"] != chip[-1][1]:
            chip.append((i * per + half + REF_DELAY_NS, c["chip"]))
    if host[-1][1] is not None:
        host.append((len(cyc) * per, None))
    host = [x for i, x in enumerate(host) if i == len(host) - 1 or host[i + 1][0] != x[0]]
    line = cu.combine([chip, host], lambda t, h: t if t is not None else (h if h is not None else sp.PULL))
    return {"swclk": clk, "swdio": line}, len(cyc) * per + 4 * per


def sig_ref(row, d):
    """the decoder's texts of the correct wire of the row"""
    ch, end = ref_wire(row)
    return sig_decode(ch, end, d, "sig-swd-ref.vcd")


def sig_findings(texts, want):
    """texts: the decoder on the run; want: the decoder on the correct wire of the row"""
    if texts == want:
        return []
    k = next((i for i in range(min(len(texts), len(want))) if texts[i] != want[i]), min(len(texts), len(want)))
    return [f"sigrok swd differs at annotation {k}: got {texts[k] if k < len(texts) else '(end)'!r}, expected "
            f"{want[k] if k < len(want) else '(end)'!r} ({len(texts)} decoded, {len(want)} expected; before it: "
            f"{' | '.join(texts[max(0, k - 3):k]) or '(start)'})"]


def rx_decode(words, fmt):
    h = fmt.get("wr") if isinstance(fmt, dict) else None
    if not isinstance(h, dict) or not {"mask", "match", "a_shift"} <= set(h) or fmt.get("data") not in ("lo_hi",
                                                                                                         "hi_lo"):
        raise ValueError("rx_format needs wr with mask, match, a_shift and data = lo_hi or hi_lo (PROFILE §3.5)")
    recs, f = [], []
    i = 0
    while i < len(words):
        w = words[i]
        if (w & h["mask"]) != h["match"]:
            f.append(f"RX word {i} 0x{w:04X} is not a write-record header")
            i += 1
            continue
        if i + 2 >= len(words):
            f.append(f"RX word {i} 0x{w:04X}: a header without its two data words")
            break
        a, b = words[i + 1], words[i + 2]
        lo, hi = (a, b) if fmt["data"] == "lo_hi" else (b, a)
        recs.append(((w >> h["a_shift"]) & 3, (hi << 16) | lo))
        i += 3
    return recs, f


def rx_text(recs):
    return ", ".join(f"W{a} {d:08X}" for a, d in recs) or "(none)"


def rc_findings(result, row, bw, n):
    f = cu.run_findings(result)
    peer = result.get("peer") or {}
    if peer.get("cycles") != n:
        f.append(f"the host reports {peer.get('cycles')} SWCLK cycles, the row has {n}")
    f += cu.record_findings(peer.get("line"), bw.changes("swdio"), cu.edges(bw.changes("swclk"), 0), "SWDIO")
    return f


def judge(pw, row, result, plan, texts, ref=None):
    """texts: the decoder's texts of the run (sig_run), with ref: its texts of the correct wire of the row
    (sig_ref); texts None: sigrok not run, the sig column is empty"""
    exp = sp.expect(row)
    bw = sb.view(pw)
    bc = sb.check(bw, pw, row, result)
    if texts is not None and ref is None:
        raise ValueError("column sig needs the decoder's texts of the correct wire of the row (sig_ref)")
    cols = {"rc": rc_findings(result, row, bw, len(exp["cyc"])) + bc["harness"],
            "sig": sig_findings(texts, ref) if texts is not None else [],
            "bits": bc["bits"], "tim": bc["tim"], "drv": bc["drv"]}
    try:
        recs, rf = rx_decode(list(result.get("pops") or []), (plan or {}).get("rx_format") or {})
        want = [tuple(x) for x in exp["rx"]]
        cols["rx"] = rf + ([] if recs == want else [f"RX write records {rx_text(recs)}, expected {rx_text(want)}"])
    except ValueError as e:
        cols["rx"] = [f"plan: {e}"]
    cols["hyg"] = cu.hyg_findings(result, plan)
    return cu.cols_out(cols, COLS), bc["info"]


def hostcal_view(pw, result):
    """The run of the bench step hostcal -> (pw2, result2, plan2) with the reference target's recorded drive in
    the chip's place (uio_oe_1, uio_out_1), the bench level of the pad = the host's drive record alone, and the
    reference target's accepted writes as the popped words. ValueError if the two records and the dump disagree,
    the reference device reports an error, or the (stub) chip drove the pad itself."""
    ref = result.get("refdev")
    if not isinstance(ref, dict) or ref.get("error") or not isinstance(ref.get("drive"), list):
        raise ValueError(f"no usable reference-device record: {str(ref)[:200]}")
    hd = sb.host_drive(result)
    if hd is None:
        raise ValueError("the host left no drive record")
    if pw.changes("uio_oe_1") != [(0, 0)]:
        raise ValueError("the chip drives the SWDIO pad in a hostcal run (the stub must be silent)")
    rd = [(int(t), v) for t, v in ref["drive"]]
    lvl = sb.level(hd, rd)
    if lvl != pw.changes("uio_in_1"):
        raise ValueError(f"the drive records of the host and the reference target and the dump disagree: records "
                         f"{lvl[:4]}... ({len(lvl)} changes), dump {pw.changes('uio_in_1')[:4]}... "
                         f"({len(pw.changes('uio_in_1'))} changes)")
    st = sb.state_list(rd)
    oe = [(t, 0 if v is None else 1) for t, v in st]
    out = [(0, 0)]
    for t, v in st[1:]:
        if v is not None and v != out[-1][1]:
            out.append((t, v))
    ch = {n: pw.changes(n) for n in pw.names()}
    ch["uio_oe_1"], ch["uio_out_1"], ch["uio_in_1"] = [x for i, x in enumerate(oe) if i == 0 or x[1] != oe[i - 1][1]], \
        out, sb.level(hd)
    res2 = dict(result)
    res2["refdev"] = None
    res2["pops"] = []
    for a, d in ref.get("writes") or []:
        res2["pops"] += [0x8000 | (a & 3), d & 0xFFFF, (d >> 16) & 0xFFFF]
    res2["chip_pops"] = list(result.get("pops") or [])
    return vcd1.Wave(ch, pw.end_time), res2, {"plan": "hostcal", "rx_format": HOSTCAL_FORMAT, "actions": []}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--row", required=True)
    ap.add_argument("--want", default=None)
    ap.add_argument("--no-sigrok", action="store_true", help="offline only: column sig is reported as not run (FAIL)")
    ap.add_argument("--hostcal", action="store_true")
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
            if a.hostcal:
                pw, result, plan = hostcal_view(pw, result)
            bw = sb.view(pw)
            with open(os.path.join(d, "judge.vcd"), "w") as f:
                f.write(cu.vcd_text({n: bw.changes(n) for n in ("swclk", "swdio", "oe", "ext")}, bw.end_time))
            texts, ref, sig_err = None, None, None
            if a.no_sigrok:
                sig_err = "sigrok not run (--no-sigrok)"
            else:
                try:
                    ref = sig_ref(row, d)
                    texts = sig_run(bw, d)
                    cu.write_json(os.path.join(d, "sigrok.json"), texts)
                except Exception as e:  # noqa: BLE001 - a decoder that cannot run is a FAIL of its column
                    texts, sig_err = None, f"sigrok swd did not run: {type(e).__name__}: {e}"
            cols, info = judge(pw, row, result, plan, texts, ref)
            if texts is None:
                cols["sig"] = ("FAIL", [sig_err])
            else:
                info["sig_ref"], info["sig_plain"] = ref, ref == sp.expect(row)["sig"]
            info["origin_ps"] = pinfo.get("origin_ps")
        except Exception as e:  # noqa: BLE001 - a judge that cannot run is a FAIL of the run, never a pass
            import traceback
            cols = {c: ("PASS", []) for c in COLS}
            cols["rc"] = ("FAIL", [f"judge: {type(e).__name__}: {e}", traceback.format_exc()[-1500:]])
    v, ok, fails = cu.verdict(cols, want)
    out = {"run": row["key"], "proto": PROTO, "row": row["line"], "verdict": v, "want": want, "as_wanted": ok,
           "fails": fails, "judges": cols, "info": info, "hostcal": bool(a.hostcal)}
    cu.write_json(os.path.join(d, "verdict.json"), out)
    first = next((cols[c][1][0] for c in fails), "")
    print(f"GC run={row['key']} proto={PROTO} verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
          f"fails={','.join(fails) or '-'} swclk_ns={info.get('swclk_ns')} rises={info.get('n_rises')} "
          f"swdio_delay_max_ns={info.get('swdio_delay_max_ns')}" + (" hostcal=1" if a.hostcal else "")
          + (f" first={first[:200]}" if first else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
