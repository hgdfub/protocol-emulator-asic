#!/usr/bin/env python3
"""Tier-B judge of one RTL run of judge-b1 (W11-JUDGE-B1, role 戊; docs/plans/w11/judge-b1/PROFILE.md 1.4).

Chain: the pin dump (tb_host +dumpvcd) -> the pad view (test/host/adapter.pad_wave: time 0 = edge 0) -> the judge
view (PROFILE 2.5, 3.4, 4.1) -> sigrok (b1sigrok, third party) and the spec checks (spicheck, i2scheck, dmxcheck)
-> verdict.json and one GC line. Columns (PASS iff none FAILs): rc, rej, ill, stim, pads, sig, spec, host and, for
SPI, peer (PROFILE 1.4). --want red:J is as wanted iff FAIL with J red and rc, stim PASS.

usage: b1judge.py --dir RUNDIR --rows ROWS.json [--want pass|red:J] [--no-sigrok]
RUNDIR holds plan.json, result.json, pins.vcd or pins.vcd.gz, pins.txt; writes verdict.json, judge.vcd (and for DMX
judge-p<j>.vcd per packet), sigrok.tsv; exit 0 iff as wanted."""
import argparse
import gzip
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.environ.get("HOST_REPO", os.path.join(HERE, "..", "..", "..")))
COLUMNS = {"spi": ("rc", "rej", "ill", "stim", "pads", "sig", "spec", "host", "peer"),
           "i2s": ("rc", "rej", "ill", "stim", "pads", "sig", "spec", "host"),
           "dmx": ("rc", "rej", "ill", "stim", "pads", "sig", "spec", "host")}
ALL = ("rc", "rej", "ill", "stim", "pads", "sig", "spec", "host", "peer")


def verdict(cols, want):
    """(verdict, as_wanted, failing columns sorted); want = 'pass' or 'red:J'"""
    fails = sorted(j for j, (s, _) in cols.items() if s == "FAIL")
    v = "FAIL" if fails else "PASS"
    if want == "pass":
        return v, v == "PASS", fails
    if not want.startswith("red:") or want[4:] not in ALL:
        raise ValueError(f"want {want!r}: pass or red:<one of {', '.join(ALL)}>")
    j = want[4:]
    return v, v == "FAIL" and j in fails and "rc" not in fails and "stim" not in fails, fails


def col(findings):
    return ("FAIL" if findings else "PASS", list(findings))


def _constant(ch, name, value=None):
    if len(ch) > 1:
        return f"{name} changes at {ch[1][0]} ns"
    if value is not None and ch[0][1] != value:
        return f"{name} is {ch[0][1]}, expected {value}"
    return None


def _first_diff(a, b, name):
    if a == b:
        return []
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return [f"{name} differs from the master's schedule at change {i}: dump {a[i] if i < len(a) else None}, "
            f"schedule {b[i] if i < len(b) else None} ({len(a)} / {len(b)} changes)"]


def _write_vcd(path, lines, end):
    import b1synth
    with open(path, "w") as f:
        f.write(b1synth.vcd_text(lines, end))


def judge_dir(rd, rows_path, want, use_sigrok=True):
    for d in ("test/host", "test/judges", "test/judges/tb_b1", "tools/gd/tests/cal"):
        p = os.path.join(REPO, d)
        if p not in sys.path:
            sys.path.insert(0, p)
    import adapter  # noqa: E402  (W7-A1, unchanged)
    import calplan  # noqa: E402  (W9-GD, unchanged)
    import b1plan
    import b1prof as P
    import b1rows
    import b1sigrok
    import b1wave as W
    import dmxcheck
    import i2scheck
    import spicheck
    t0 = time.time()
    rc, cols, info = [], {}, {}
    plan, res, row = None, {}, None
    try:
        res = json.load(open(os.path.join(rd, "result.json")))
    except (OSError, ValueError) as e:
        res = {"complete": False, "error": f"no result.json: {e}"}
    rid = res.get("row")
    try:
        row = b1rows.load(rows_path)[rid]
    except (OSError, ValueError, KeyError) as e:
        rc.append(f"row {rid!r} not in {rows_path}: {type(e).__name__}: {e}")
    proto = row["proto"] if row else res.get("proto", "spi")
    if proto not in COLUMNS:
        proto = "spi"
    try:
        plan = json.load(open(os.path.join(rd, "plan.json")))
    except (OSError, ValueError) as e:
        rc.append(f"no plan.json: {e}")
    if plan is not None and row is not None:
        rc += [f"plan: {x}" for x in b1plan.validate(plan, rid, proto)]
    if not res.get("complete"):
        rc.append("host not complete: " + str(res.get("error") or f"complete = {res.get('complete')!r}"))
    inf = res.get("info") or {}
    if inf.get("late"):
        rc.append(f"bench host late for SPI transfers {inf['late']} (re-time the row)")
    fin = inf.get("finish") or {}
    r = []
    cs, he, fl = fin.get("chip_stat"), fin.get("hif_err"), fin.get("flags")
    if not isinstance(cs, int) or not isinstance(he, int):
        r.append(f"CHIP_STAT {cs!r} or HIF_ERR {he!r} not read")
    else:
        if cs & 1:
            r.append(f"CHIP_STAT 0x{cs:04X}: OP_REJ = 1")
        if he:
            r.append(f"HIF_ERR 0x{he:04X}")
    cols["rej"] = col(r)
    cols["ill"] = col([] if isinstance(fl, int) and not fl & P.FLAG_ILL else [f"FLAGS {fl!r}: ILL set or not read"])
    for c in COLUMNS[proto][3:]:
        cols[c] = ("FAIL", ["not judged (no run)"])
    s_r = res.get("s_r")
    gc = {}
    if row is not None and isinstance(s_r, int) and res.get("complete"):
        try:
            s_ns = s_r * P.CLK_NS
            info["s_ns"] = s_ns
            pins = os.path.join(rd, "pins.vcd")
            text = open(pins).read() if os.path.exists(pins) else gzip.decompress(
                open(pins + ".gz", "rb").read()).decode()
            pw, ainfo = adapter.pad_wave(text)
            info["adapter"] = ainfo
            end = pw.end_time
            log = calplan.read_pinlog(os.path.join(rd, "pins.txt"))
            off = log["meta"].get("off")
            if log["start"] is None or off is None or log["start"] != s_r - off:
                rc.append(f"pin log start mark {log['start']} (off {off}), expected s_r - off for s_r {s_r}")
            c = pw.changes
            # stim
            st = []
            if end < s_ns + row["end_ns"]:
                st.append(f"the dump ends at {end} ns, before the run end {s_ns + row['end_ns']} ns")
            if proto == "spi":
                m = b1rows.spi_master(row, s_ns)
                st += _first_diff(c("ui_in_0"), m["sck"], "SCK (ui_in_0)")
                st += _first_diff(c("ui_in_1"), m["mosi"], "MOSI (ui_in_1)")
                st += _first_diff(c("ui_in_2"), m["cs"], "CS_n (ui_in_2)")
            for k in range(5):
                if k not in P.IN_BITS[proto]:
                    st += [x for x in [_constant(c(f"ui_in_{k}"), f"ui_in_{k}", 0)] if x]
            st += [x for x in [_constant(c(f"uio_in_{j}"), f"uio_in_{j} (external drive)") for j in range(8)] if x]
            cols["stim"] = col(st)
            # pads
            pd = [x for x in [_constant(c(f"uo_out_{k}"), f"uo_out_{k}") for k in range(7)] if x]
            pd += [x for x in [_constant(c(f"uio_oe_{j}"), f"uio_oe_{j}", 0) for j in range(8)
                               if j not in P.OUT_PADS[proto]] if x]
            cols["pads"] = col(pd)
            # host
            h = []
            for ws in inf.get("unaccepted") or []:
                h.append(f"{len(ws)} row words not accepted by the run end: {[hex(x) for x in ws[:8]]}")
            fl = fl if isinstance(fl, int) else 0
            depth = inf.get("depth")
            if proto == "spi":
                exp = b1rows.spi_expected(row, depth if isinstance(depth, int) else 8)
                got = list(res.get("pops") or [])
                if got != exp["rx"]:
                    h.append(f"RX words {[hex(x) for x in got]}, expected {[hex(x) for x in exp['rx']]}")
                for bit, name in ((P.FLAG_UNDERRUN, "underrun"), (P.FLAG_OVERRUN, "overrun")):
                    if bool(fl & bit) != bool(row[name]):
                        h.append(f"FLAGS 0x{fl:04X}: {name.upper()} {int(bool(fl & bit))}, expected {row[name]}")
            elif proto == "i2s" and row["underrun"] == 1 and not fl & P.FLAG_UNDERRUN:
                h.append(f"FLAGS 0x{fl:04X}: UNDERRUN 0, expected 1")
            cols["host"] = col(h)
            # spec and views
            if proto == "spi":
                lines = {"sck": c("ui_in_0"), "cs": c("ui_in_2"), "out": c("uio_out_0"), "oe": c("uio_oe_0")}
                chk = spicheck.check(lines, row, end)
                view = {"spi_sck": c("ui_in_0"), "spi_mosi": c("ui_in_1"), "spi_cs": c("ui_in_2"),
                        "spi_miso": W.gate(c("uio_out_0"), c("uio_oe_0"), 0)}
                gc = {"sck_hz": row["sck_hz"], "mode": row["mode"], "transfers": len(chk["transfers"]),
                      "miso": "/".join(" ".join(f"{b:02X}" for b in t["miso"]) for t in chk["transfers"]) or "-",
                      "rx": ",".join(f"{x:X}" for x in res.get("pops") or []) or "-"}
            elif proto == "i2s":
                lines = {"sck": c("uio_out_0"), "ws": c("uio_out_1"), "sd": c("uio_out_2"),
                         "oe0": c("uio_oe_0"), "oe1": c("uio_oe_1"), "oe2": c("uio_oe_2")}
                chk = i2scheck.check(lines, row, end)
                view = {"i2s_sck": W.gate(lines["sck"], lines["oe0"], 0), "i2s_ws": W.gate(lines["ws"], lines["oe1"], 0),
                        "i2s_sd": W.gate(lines["sd"], lines["oe2"], 0)}
                gc = {"bclk_hz": chk["bclk_hz"], "fs_hz": row["fs_hz"], "words": len(chk["words"]),
                      "first_ws_ns": chk["first_ws_ns"]}
            else:
                lines = {"out": c("uio_out_0"), "oe": c("uio_oe_0")}
                chk = dmxcheck.check(lines, row, end)
                view = {"dmx": W.gate(lines["out"], lines["oe"], 1)}
                gc = {"bit_ns": chk["bit_ns"], "packets": len(chk["packets"]),
                      "breaks_ns": ",".join(str(x) for x in chk["breaks_ns"]) or "-",
                      "slots": ",".join(str(len(pk["slots"])) for pk in chk["packets"]) or "-"}
            cols["spec"] = col(chk["findings"])
            _write_vcd(os.path.join(rd, "judge.vcd"), view, end)
            # sig
            if not use_sigrok:
                cols["sig"] = ("FAIL", ["sigrok not run (--no-sigrok)"])
            elif proto == "spi":
                rs = b1sigrok.rows("spi", os.path.join(rd, "judge.vcd"), row["mode"])
                ex = b1rows.spi_expected(row, 8)
                cols["sig"] = col(b1sigrok.spi_judge(rs, [b for x in row["transfers"] for b in x["mosi"]],
                                                     [b for t in ex["miso"] for b in t]))
            elif proto == "i2s":
                rs = b1sigrok.rows("i2s", os.path.join(rd, "judge.vcd"))
                cols["sig"] = col(b1sigrok.i2s_judge(rs, i2scheck.expected(row)))
            else:
                rs, sf = [], []
                brk = chk["breaks_ns"]
                exp = b1rows.dmx_packets(row)
                if len(brk) != len(exp):
                    sf.append(f"{len(brk)} BREAKs to cut at, expected {len(exp)} packets")
                for j in range(min(len(brk), len(exp))):
                    a, cut, ln = b1sigrok.dmx_cut(view["dmx"], brk, j, end, P.DMX_CUT_PRE)
                    pth = os.path.join(rd, f"judge-p{j}.vcd")
                    _write_vcd(pth, cut, ln)
                    rj = b1sigrok.rows("dmx", pth)
                    sf += [f"packet {j}: {x}" for x in b1sigrok.dmx_judge(rj, exp[j])]
                    rs += [(s + a, e + a, d, k, t) for s, e, d, k, t in rj]
                cols["sig"] = col(sf)
            if use_sigrok:
                with open(os.path.join(rd, "sigrok.tsv"), "w") as f:
                    f.write(b1sigrok.tsv(rs))
            # peer
            if proto == "spi":
                ex = b1rows.spi_expected(row, 8)["miso"]
                rx = inf.get("peer_rx")
                info["peer_rx"] = rx
                cols["peer"] = col([] if rx == ex else [f"master received {rx}, expected {ex}"])
        except Exception as e:  # noqa: BLE001 - an adapter or harness error is a FAIL, never a pass
            import traceback
            rc.append(f"harness: {type(e).__name__}: {e}")
            info["traceback"] = traceback.format_exc()[-3000:]
    cols["rc"] = col(rc)
    cols = {k: cols[k] for k in COLUMNS[proto]}
    v, as_wanted, fails = verdict(cols, want)
    first = next((f"{j}: {cols[j][1][0]}" for j in fails if cols[j][1]), "")
    info["gc"] = gc
    out = {"run": rid, "proto": proto, "verdict": v, "want": want, "as_wanted": as_wanted, "fails": fails,
           "judges": cols, "info": info, "judge_wall_s": round(time.time() - t0, 1)}
    with open(os.path.join(rd, "verdict.json"), "w") as f:
        json.dump(out, f, indent=1, default=str)
    line = (f"GC run={rid} key={os.path.basename(os.path.normpath(rd))} proto={proto} verdict={v} want={want} "
            f"as_wanted={'yes' if as_wanted else 'NO'} fail={','.join(fails) or '-'} "
            + " ".join(f"{k}={str(x).replace(' ', '_')}" for k, x in gc.items())
            + (f" reason={first[:300]}" if first else ""))
    print(line, flush=True)
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--rows", required=True)
    ap.add_argument("--want", default="pass")
    ap.add_argument("--no-sigrok", action="store_true")
    a = ap.parse_args(argv)
    out = judge_dir(a.dir, a.rows, a.want, not a.no_sigrok)
    return 0 if out["as_wanted"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
