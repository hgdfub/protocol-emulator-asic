#!/usr/bin/env python3
"""G-D SSI judge of one RTL run (W11-J, role 卯; docs/plans/w11/judge-ssi/PROFILE.md §6-§7).

Chain: the pin dump (tb_host +dumpvcd) -> the pad view (test/host/adapter.pad_wave: time 0 = edge 0) -> the judge
view (ssi_clk = ui_in_0 = CLOCK, ssi_data = uo_out_4 = DATA) -> sigrok spi (ssisigrok) and the SSI checks
(ssicheck) -> verdict.json and one GC line. Columns (PASS iff none FAILs):
  rc    the host finished, no bench error, the plan is valid (ssiplan), the adapter accepted the dump, the pin log
        has its start mark at s_r, the row is known
  rej   CHIP_STAT[0] OP_REJ = 0 and HIF_ERR = 0 after the run (isa A.9, A.10.1)
  ill   FLAGS[4] ILL = 0 (isa A.9)
  stim  harness self-check: CLOCK equals the row's schedule edge for edge; ui_in_1..4 and every uio_in constant
  pads  uo_out_0..3, 5, 6 constant and every uio_oe 0 from edge 0 to the end
  sig   sigrok spi words = (1 << 24) | p_j in order, no warning row
  ssi   ssicheck.check (P3, P6-P12, P15) on the judge view from edge 0 to the dump's end
  peer  the master's 25-bit samples (cocotbext-spi SpiMaster, result.json info.peer_rx) = (1 << 24) | p_j
--want red:J (calibration) is as wanted iff FAIL with J red and rc, stim PASS.
The GC line gives the decoded nominal clock (clock_ns, clock_hz: receipt rule (3)) and every frame's start F1 in
ns after edge 0 (starts=, receipt rule (5)), tm per frame and the values read.

usage: ssijudge.py --dir RUNDIR --rows ROWS.json [--want pass|red:J] [--no-sigrok]
RUNDIR holds plan.json, result.json, pins.vcd or pins.vcd.gz, pins.txt; writes verdict.json, judge.vcd,
sigrok.tsv; exit 0 iff as wanted."""
import argparse
import gzip
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.environ.get("HOST_REPO", os.path.join(HERE, "..", "..", "..")))
COLUMNS = ("rc", "rej", "ill", "stim", "pads", "sig", "ssi", "peer")


def verdict(cols, want):
    """(verdict, as_wanted, failing columns sorted); want = 'pass' or 'red:J'"""
    fails = sorted(j for j, (s, _) in cols.items() if s == "FAIL")
    v = "FAIL" if fails else "PASS"
    if want == "pass":
        return v, v == "PASS", fails
    if not want.startswith("red:") or want[4:] not in COLUMNS:
        raise ValueError(f"want {want!r}: pass or red:<one of {', '.join(COLUMNS)}>")
    j = want[4:]
    return v, v == "FAIL" and j in fails and "rc" not in fails and "stim" not in fails, fails


def _hex6(v):
    return "-" if v is None else f"{v:06X}"


def col(findings):
    return ("FAIL" if findings else "PASS", list(findings))


def _constant(pw, name, value=None):
    ch = pw.changes(name)
    if len(ch) > 1:
        return f"{name} changes at {ch[1][0]} ns"
    if value is not None and ch[0][1] != value:
        return f"{name} is {ch[0][1]}, expected {value}"
    return None


def judge_dir(rd, rows_path, want, use_sigrok=True):
    for d in ("test/host", "test/judges", "test/judges/gd_ssi", "tools/gd/tests/cal"):
        p = os.path.join(REPO, d)
        if p not in sys.path:
            sys.path.insert(0, p)
    import adapter  # noqa: E402  (W7-A1, unchanged)
    import calplan  # noqa: E402  (W9-GD, unchanged)
    import vcd1  # noqa: E402
    import ssicheck
    import ssiplan
    import ssiprofile as P
    import ssirows
    import ssisigrok
    t0 = time.time()
    rc, cols, info = [], {}, {}
    plan, res, row, rid = None, {}, None, None
    try:
        res = json.load(open(os.path.join(rd, "result.json")))
    except (OSError, ValueError) as e:
        res = {"complete": False, "error": f"no result.json: {e}"}
    rid = res.get("row")
    try:
        plan = json.load(open(os.path.join(rd, "plan.json")))
    except (OSError, ValueError) as e:
        rc.append(f"no plan.json: {e}")
    try:
        rows = ssirows.load(rows_path)
        row = rows[rid]
    except (OSError, ValueError, KeyError) as e:
        rc.append(f"row {rid!r} not in {rows_path}: {type(e).__name__}: {e}")
    if plan is not None:
        rc += [f"plan: {x}" for x in ssiplan.validate(plan, rid)]
    if not res.get("complete"):
        rc.append("host not complete: " + str(res.get("error") or f"complete = {res.get('complete')!r}"))
    inf = res.get("info") or {}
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
    cols["ill"] = col([] if isinstance(fl, int) and not fl & 0x10 else [f"FLAGS {fl!r}: ILL set or not read"])
    s_r = res.get("s_r")
    for c in ("stim", "pads", "sig", "ssi", "peer"):
        cols[c] = ("FAIL", ["not judged (no run)"])
    if row is not None and isinstance(s_r, int) and res.get("complete"):
        try:
            s_ns = s_r * P.CLK_NS
            exp_words = ssirows.expected_words(row)
            pins = os.path.join(rd, "pins.vcd")
            text = open(pins).read() if os.path.exists(pins) else gzip.decompress(
                open(pins + ".gz", "rb").read()).decode()
            pw, ainfo = adapter.pad_wave(text)
            info["adapter"] = ainfo
            log = calplan.read_pinlog(os.path.join(rd, "pins.txt"))
            off = log["meta"].get("off")
            if log["start"] is None or off is None or log["start"] != s_r - off:
                rc.append(f"pin log start mark {log['start']} (off {off}), expected s_r - off for s_r {s_r}")
            clk, data = pw.changes(P.CLOCK_PAD), pw.changes(P.DATA_PAD)
            view = vcd1.Wave({P.VIEW_CLK: clk, P.VIEW_DATA: data}, pw.end_time)
            vt = vcd1.to_vcd_text(view, module="judge")
            if not vt.rstrip().endswith(f"#{pw.end_time}"):
                vt += f"#{pw.end_time}\n"
            with open(os.path.join(rd, "judge.vcd"), "w") as f:
                f.write(vt)
            # stim
            st = []
            want_clk = ssirows.clock_changes(row, s_ns)
            if clk != want_clk:
                bad = next((i for i, (a, b) in enumerate(zip(clk, want_clk)) if a != b), min(len(clk), len(want_clk)))
                st.append(f"CLOCK differs from the schedule at change {bad}: dump "
                          f"{clk[bad] if bad < len(clk) else None}, schedule "
                          f"{want_clk[bad] if bad < len(want_clk) else None} ({len(clk)} / {len(want_clk)} changes)")
            for k in (1, 2, 3, 4):
                st += [x for x in [_constant(pw, f"ui_in_{k}", 0)] if x]
            for j in range(8):
                st += [x for x in [_constant(pw, f"uio_in_{j}")] if x]
            if pw.end_time < s_ns + row["end_ns"]:
                st.append(f"the dump ends at {pw.end_time} ns, before the run end {s_ns + row['end_ns']} ns")
            cols["stim"] = col(st)
            # pads
            pd = [x for x in [_constant(pw, n) for n in P.QUIET_UO] if x]
            pd += [x for x in [_constant(pw, f"uio_oe_{j}", 0) for j in range(8)] if x]
            cols["pads"] = col(pd)
            # ssi
            chk = ssicheck.check(clk, data, pw.end_time, row["positions"], s_ns)
            cols["ssi"] = col(chk["findings"])
            info["frames"] = chk["frames"]
            info["clock_ns"] = chk["T"]
            # sig
            if use_sigrok:
                rs = ssisigrok.rows(os.path.join(rd, "judge.vcd"))
                with open(os.path.join(rd, "sigrok.tsv"), "w") as f:
                    f.write(ssisigrok.tsv(rs))
                info["sigrok_words"] = [f"{w:07X}" for w in ssisigrok.words(rs)]
                cols["sig"] = col(ssisigrok.judge(rs, exp_words))
            else:
                cols["sig"] = ("FAIL", ["sigrok not run (--no-sigrok)"])
            # peer
            rx = inf.get("peer_rx")
            info["peer_rx"] = rx
            cols["peer"] = col([] if rx == exp_words else
                               [f"master samples {[hex(x) for x in rx] if isinstance(rx, list) else rx}, expected "
                                f"{[hex(x) for x in exp_words]}"])
            info["s_ns"] = s_ns
        except Exception as e:  # noqa: BLE001 - an adapter or harness error is a FAIL, never a pass
            import traceback
            rc.append(f"harness: {type(e).__name__}: {e}")
            info["traceback"] = traceback.format_exc()[-3000:]
    cols["rc"] = col(rc)
    v, as_wanted, fails = verdict(cols, want)
    first = next((f"{j}: {cols[j][1][0]}" for j in fails if cols[j][1]), "")
    T = info.get("clock_ns")
    fr = info.get("frames") or []
    out = {"run": rid, "proto": "ssi", "verdict": v, "want": want, "as_wanted": as_wanted, "fails": fails,
           "judges": cols, "info": info, "judge_wall_s": round(time.time() - t0, 1)}
    with open(os.path.join(rd, "verdict.json"), "w") as f:
        json.dump(out, f, indent=1, default=str)
    line = (f"GC run={rid} key={os.path.basename(os.path.normpath(rd))} proto=ssi verdict={v} want={want} "
            f"as_wanted={'yes' if as_wanted else 'NO'} fail={','.join(fails) or '-'} clock_ns={T} "
            f"clock_hz={round(1e9 / T) if T else None} frames={len(fr)} "
            f"starts={','.join(str(x['F1']) for x in fr) or '-'} "
            f"tm_ns={','.join(str(x['tm']) for x in fr) or '-'} "
            f"values={','.join(_hex6(x['value']) for x in fr) or '-'}"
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
