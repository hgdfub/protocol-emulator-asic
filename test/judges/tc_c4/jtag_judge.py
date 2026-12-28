#!/usr/bin/env python3
"""W11-JUDGE-C4 JTAG TAP judge (docs/plans/w11/judge-c4/PROFILE.md §2.9). One bench run -> verdict.json and one
'GC run=...' line. Standard library plus test/judges/vcd1.py, test/host/adapter.py and the third-party decoder
sigrok-cli 0.7.2 / libsigrokdecode 0.5.3 `jtag` (test/ledger.yaml id sigrok-decoders).

Columns (PASS or FAIL with findings; verdict PASS iff none FAIL):
  rc    harness: run complete, the probe done, its TCK cycles, phases, TMS and TDI as the row says and changed at
        TCK falls only (jtag_bus harness), its record of TDO = the dump; and the probe calibrated by a third party:
        sigrok jtag 0.5.3 on the probe's own lines gives the row's state sequence and 'IR TDI' / 'DR TDI' strings
  sig   third party: sigrok jtag 0.5.3 'IR TDO' / 'DR TDO' strings of the run = jtag_spec.expect's sig_tdo
  bits, tim, drv  jtag_bus (spec-derived)
  rx    the popped RX words through the plan's rx_format = PROFILE §2.5
  hyg   FLAGS ILL / OVERRUN of every loaded core, CHIP_STAT OP_REJ, HIF_ERR, pad monitor, no push action (§1.2)
usage: jtag_judge.py --dir RUNDIR --row 'ROW LINE' [--want W] [--no-sigrok] [--hostcal]
  --hostcal: the run of the bench step hostcal (silent stub chip, bench-side reference TAP): the reference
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
import jtag_bus as jb  # noqa: E402
import jtag_spec as sp  # noqa: E402
import vcd1  # noqa: E402

PROTO = "jtag"
COLS = ("rc", "sig", "bits", "tim", "drv", "rx", "hyg")
LINE = re.compile(r"(\d+)-(\d+) jtag-1: (.*)")
PD = "jtag:tdi=tdi:tdo=tdo:tck=tck:tms=tms"
HOSTCAL_FORMAT = {"ir": {"mask": 0xFFF0, "match": 0x8000, "shift": 0}}
FIRST_START_CYCLES, CLK_NS = 2000, 25


def sig_parse(lines):
    """sigrok-cli lines of the jtag decoder (all annotation classes, in the order printed) ->
    {"states": [...], "tdi": [...], "tdo": [...]}; the per-bit annotations ('0' / '1') are not used"""
    out = {"states": [], "tdi": [], "tdo": []}
    for line in lines:
        m = LINE.fullmatch(line.strip())
        if not m:
            raise RuntimeError(f"unexpected sigrok line: {line!r}")
        t = m.group(3)
        if t in sp.NEXT:
            out["states"].append(t)
        elif t.startswith(("IR TDI: ", "DR TDI: ")):
            out["tdi"].append(t)
        elif t.startswith(("IR TDO: ", "DR TDO: ")):
            out["tdo"].append(t)
        elif t not in ("0", "1"):
            raise RuntimeError(f"unexpected sigrok annotation: {line!r}")
    return out


def sig_run(bw, d):
    p = os.path.join(d, "sig-jtag.vcd")
    with open(p, "w") as f:
        f.write(cu.vcd_text({n: bw.changes(n) for n in ("tdi", "tdo", "tck", "tms")}, bw.end_time))
    try:
        return sig_parse(cu.sigrok_lines(p, PD))
    finally:
        os.remove(p)


def _diff(what, got, want):
    if got == want:
        return []
    k = next((i for i in range(min(len(got), len(want))) if got[i] != want[i]), min(len(got), len(want)))
    return [f"sigrok jtag {what} differ at item {k}: got {got[k] if k < len(got) else '(end)'!r}, expected "
            f"{want[k] if k < len(want) else '(end)'!r} ({len(got)} decoded, {len(want)} expected)"]


def sig_findings(sig, exp):
    """(findings of column sig: the TDO strings; findings of column rc: the probe's states and TDI strings)"""
    return (_diff("TDO strings", sig["tdo"], exp["sig_tdo"]),
            _diff("states (the probe's TMS)", sig["states"], exp["sig_states"])
            + _diff("TDI strings (the probe's TDI)", sig["tdi"], exp["sig_tdi"]))


def rx_decode(words, fmt):
    h = fmt.get("ir") if isinstance(fmt, dict) else None
    if not isinstance(h, dict) or not {"mask", "match", "shift"} <= set(h):
        raise ValueError("rx_format needs ir with mask, match, shift (PROFILE §2.5)")
    vals, f = [], []
    for i, w in enumerate(words):
        if (w & h["mask"]) != h["match"]:
            f.append(f"RX word {i} 0x{w:04X} is not an IR record")
        else:
            vals.append((w >> h["shift"]) & 15)
    return vals, f


def rx_text(vals):
    return " ".join(f"{v:X}" for v in vals) or "(none)"


def peer_t0(result):
    s_r = result.get("s_r")
    return (s_r + FIRST_START_CYCLES) * CLK_NS if isinstance(s_r, int) else None


def rc_findings(result, row, bw):
    f = cu.run_findings(result)
    peer = result.get("peer") or {}
    if peer.get("cycles") != len(row["cyc"]):
        f.append(f"the probe reports {peer.get('cycles')} TCK cycles, the row has {len(row['cyc'])}")
    f += cu.record_findings(peer.get("tdo"), bw.changes("tdo"), cu.edges(bw.changes("tck"), 1), "TDO")
    return f


def judge(pw, row, result, plan, sig):
    """sig: sig_parse's dict, or None (sigrok not run: the sig column and the sigrok part of rc are empty)"""
    exp = sp.expect(row)
    bw = jb.view(pw)
    bc = jb.check(bw, pw, row, peer_t0(result))
    s_sig, s_rc = sig_findings(sig, exp) if sig is not None else ([], [])
    cols = {"rc": rc_findings(result, row, bw) + bc["harness"] + s_rc, "sig": s_sig,
            "bits": bc["bits"], "tim": bc["tim"], "drv": bc["drv"]}
    try:
        vals, rf = rx_decode(list(result.get("pops") or []), (plan or {}).get("rx_format") or {})
        cols["rx"] = rf + ([] if vals == exp["rx"] else
                           [f"RX IR records {rx_text(vals)}, expected {rx_text(exp['rx'])}"])
    except ValueError as e:
        cols["rx"] = [f"plan: {e}"]
    cols["hyg"] = cu.hyg_findings(result, plan)
    return cu.cols_out(cols, COLS), bc["info"]


def hostcal_view(pw, result):
    """The run of the bench step hostcal -> (pw2, result2, plan2) with the reference TAP's recorded drive in the
    chip's place (uio_oe_0, uio_out_0), the bench level of the pad back at the pull level and the reference TAP's
    IR records as the popped words. ValueError if the record and the dump disagree, the reference device reports
    an error, or the (stub) chip drove the pad itself."""
    ref = result.get("refdev")
    if not isinstance(ref, dict) or ref.get("error") or not isinstance(ref.get("drive"), list):
        raise ValueError(f"no usable reference-device record: {str(ref)[:200]}")
    if pw.changes("uio_oe_0") != [(0, 0)]:
        raise ValueError("the chip drives the TDO pad in a hostcal run (the stub must be silent)")
    oe, out, lvl = [(0, 0)], [(0, 0)], [(0, sp.PULL)]
    for t, v in ref["drive"]:
        for lst, x in ((oe, 0 if v is None else 1), (out, out[-1][1] if v is None else v),
                       (lvl, sp.PULL if v is None else v)):
            if x != lst[-1][1]:
                lst.append((t, x))
    if lvl != pw.changes("uio_in_0"):
        raise ValueError(f"the reference TAP's drive record and the dump disagree: record {lvl[:4]}... "
                         f"({len(lvl)} changes), dump {pw.changes('uio_in_0')[:4]}... "
                         f"({len(pw.changes('uio_in_0'))} changes)")
    ch = {n: pw.changes(n) for n in pw.names()}
    ch["uio_oe_0"], ch["uio_out_0"], ch["uio_in_0"] = oe, out, [(0, sp.PULL)]
    res2 = dict(result)
    res2["pops"] = [0x8000 | (v & 15) for v in ref.get("rx") or []]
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
            bw = jb.view(pw)
            with open(os.path.join(d, "judge.vcd"), "w") as f:
                f.write(cu.vcd_text({n: bw.changes(n) for n in ("tck", "tms", "tdi", "tdo", "oe")}, bw.end_time))
            sig, sig_err = None, None
            if a.no_sigrok:
                sig_err = "sigrok not run (--no-sigrok)"
            else:
                try:
                    sig = sig_run(bw, d)
                    cu.write_json(os.path.join(d, "sigrok.json"), sig)
                except Exception as e:  # noqa: BLE001 - a decoder that cannot run is a FAIL of both of its columns
                    sig_err = f"sigrok jtag did not run: {type(e).__name__}: {e}"
            cols, info = judge(pw, row, result, plan, sig)
            if sig is None:
                cols["sig"] = ("FAIL", [sig_err])
                if not a.no_sigrok:
                    cols["rc"] = ("FAIL", cols["rc"][1] + [sig_err])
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
          f"fails={','.join(fails) or '-'} tck_ns={info.get('tck_ns')} rises={info.get('n_rises')} "
          f"tdo_delay_max_ns={info.get('tdo_delay_max_ns')}" + (" hostcal=1" if a.hostcal else "")
          + (f" first={first[:200]}" if first else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
