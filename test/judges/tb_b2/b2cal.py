#!/usr/bin/env python3
"""Calibration of the tier-B B2 judges on synthetic pad views (docs/plans/w11/judge-b2/PROFILE.md §1-§5): every case of
this file is written as a VCD file (b2synth, from the profile values), read back with test/judges/vcd1.py, judged by
the spec check it calibrates (b2check: red at the threshold, green inside) and decoded by the third-party decoder
through the judge's own views (b2sig.judge: "equal" = the row's payload and no warning, "differs" = anything else;
one bit or one edge changed must give "differs"). A case is as wanted iff both are as the case says (None: recorded
only). In the image protoemu-judge:w3 (sigrok-cli). usage: b2cal.py --out DIR [--only PREFIX] -> DIR/<case>/...;
prints 'B2CAL case=... spec_want=... spec=... sig_want=... sig=... as_wanted=yes|NO' per case and
'B2CAL SUMMARY cases=N ok=K wrong=M'; exit 0 iff M = 0."""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))
import vcd1  # noqa: E402  (W3, unchanged)
import b2check  # noqa: E402
import b2rows  # noqa: E402
import b2sig  # noqa: E402
import b2synth as Y  # noqa: E402

ROWS = os.path.join(REPO, "docs", "plans", "w11", "judge-b2", "lists", "rows.json")


def cases(R):
    out = []

    def add(name, row, w=None, spec=None, spec_want=None, sig_want=None, mids=None):
        out.append({"name": name, "row": row, "wave": w, "spec": spec, "spec_want": spec_want, "sig_want": sig_want,
                    "mids": mids})
    # ---- NEC transmitter (N1-N10), row NTX-01: frame 0xFF/0xFF, repeat 108 ms after
    ntx = R["NTX-01"]

    def tx(w):
        return b2check.nec_tx(w, ntx)["findings"]
    add("ntx-good", ntx, Y.ntx_wave(), tx, "green", "equal")
    for nm, kw, sw, gw in [
            ("leader-8.56ms", {"leader": 8560000}, "green", None), ("leader-8.54ms", {"leader": 8540000}, "red", None),
            ("leader-9.44ms", {"leader": 9440000}, "green", None), ("leader-9.46ms", {"leader": 9460000}, "red", None),
            ("dist-14.17ms", {"dist": 14170000}, "green", "equal"), ("dist-14.18ms", {"dist": 14180000}, "red", "differs"),
            ("dist-12.83ms", {"dist": 12830000}, "green", "equal"), ("dist-12.82ms", {"dist": 12820000}, "red", "differs"),
            ("bit1-2.362ms", {"bitd": {0: 2362000}}, "green", "equal"),
            ("bit1-2.363ms", {"bitd": {0: 2363000}}, "red", "differs"),
            ("bit1-2.138ms", {"bitd": {0: 2138000}}, "green", "equal"),
            ("bit1-2.137ms", {"bitd": {0: 2137000}}, "red", "differs"),
            ("bit0-1.181ms", {"bitd": {8: 1181000}}, "green", "equal"),
            ("bit0-1.182ms", {"bitd": {8: 1182000}}, "red", "differs"),
            ("bit0-1.069ms", {"bitd": {8: 1069000}}, "green", "equal"),
            ("bit0-1.068ms", {"bitd": {8: 1068000}}, "red", "differs"),
            ("burst-588.0us", {"blen": {6: 588000}}, "green", None), ("burst-588.1us", {"blen": {6: 588100}}, "red", None),
            ("burst-532.0us", {"blen": {6: 532000}}, "green", None), ("burst-531.9us", {"blen": {6: 531900}}, "red", None),
            ("carrier-each-27.63us", {"last_period": 27630}, "green", None),
            ("carrier-each-27.64us", {"last_period": 27640}, "red", None),
            ("carrier-mean-26.84us", {"cp": 26840, "exact": False}, "green", None),
            ("carrier-mean-26.85us", {"cp": 26850, "exact": False}, "red", None),
            ("carrier-mean-25.79us", {"cp": 25790, "ch": 8600, "exact": False}, "green", None),
            ("carrier-mean-25.78us", {"cp": 25780, "ch": 8590, "exact": False}, "red", None),
            ("duty-0.221", {"ch": 5818, "exact": False}, "green", None), ("duty-0.219", {"ch": 5765, "exact": False}, "red", None),
            ("duty-0.363", {"ch": 9556, "exact": False}, "green", None), ("duty-0.364", {"ch": 9583, "exact": False}, "red", None),
            ("one-data-bit", {"words": (0x00FF, 0x01FF)}, "red", "differs"),
            ("one-burst-missing", {"drop": 12}, "red", "differs")]:
        add(f"ntx-{nm}", ntx, Y.ntx_wave(frame_kw=kw), tx, sw, gw)
    for nm, kw, sw, gw in [("rep-11.81ms", {"dist": 11810000}, "green", "equal"),
                           ("rep-11.82ms", {"dist": 11820000}, "red", "differs"),
                           ("rep-10.69ms", {"dist": 10690000}, "green", "equal"),
                           ("rep-10.68ms", {"dist": 10680000}, "red", "differs")]:
        add(f"ntx-{nm}", ntx, Y.ntx_wave(rep_kw=kw), tx, sw, gw)
    for at, sw in ((113400000, "green"), (113410000, "red"), (102600000, "green"), (102590000, "red")):
        add(f"ntx-period-{at / 1e6:.2f}ms", ntx, Y.ntx_wave(rep_at=at, end=130000000), tx, sw, None)
    add("ntx-repeat-missing", ntx, Y.wave({"uio_out_0": Y.nec_led(Y.S_NS + 900000, "F"),
                                           "uio_oe_0": [(0, 0), (Y.S_NS + 500000, 1)]}, 125000000), tx, "red", "differs")
    add("ntx-stray-pulse", ntx, Y.ntx_wave(extra=[(123000000, 1), (123008775, 0)]), tx, "red", None)
    add("ntx-oe-drops", ntx, Y.ntx_wave(oe=[(0, 0), (Y.S_NS + 500000, 1), (60000000, 0), (60000100, 1)]), tx, "red", None)
    # ---- fix 1, N12 and N13 (the blind round's F1): the carrier inside a burst, whatever the envelope. The decoder's
    # outcome is recorded only (ir_nec's carrier detection also takes a solid burst)
    every = {k: Y.solid for k in range(34)}

    def last_pulse(high):          # burst 6 of the frame (bit 5's): its last pulse `high` ns long
        def f(s, ln):
            b = Y.burst(s, ln)
            return b[:-1] + [(b[-2][0] + high, 0)]
        return {6: f}

    def half(s, ln):               # every second carrier pulse missing: gaps of 43.9 us stay inside one burst (N3)
        return Y.burst(s, ln, cp=2 * Y.CP, exact=False)
    for nm, fk, rk, sw in [
            ("solid-every-burst", {"shape": every}, {"shape": every}, "red"),
            ("solid-leader", {"shape": {0: Y.solid}}, None, "red"),
            ("solid-data-burst", {"shape": {6: Y.solid}}, None, "red"),
            ("solid-final-burst", {"shape": {33: Y.solid}}, None, "red"),
            ("solid-repeat-burst", None, {"shape": {1: Y.solid}}, "red"),
            ("half-cycles-leader", {"shape": {0: half}}, None, "red"),
            ("high-10.039us", {"shape": last_pulse(10039)}, None, "green"),
            ("high-10.040us", {"shape": last_pulse(10040)}, None, "red"),
            ("high-20us", {"shape": last_pulse(20000)}, None, "red"),
            ("last-pulse-stretched-r4", {"stretch": True}, None, "red")]:
        add(f"ntx-{nm}", ntx, Y.ntx_wave(frame_kw=fk, rep_kw=rk), tx, sw, None)
    # ---- r4 N11 (Q-B2-7 (b)), row NTX-03: a frame and a queued repeat, the space between them
    nq = R["NTX-03"]

    def txq(w):
        return b2check.nec_tx(w, nq)["findings"]
    for nm, sp, sw, gw in [("600us", 600000, "green", "equal"), ("534.4us", 534400, "green", "equal"),
                           ("534.3us", 534300, "red", None), ("60us", 60000, "red", None),
                           ("merged", 0, "red", "differs")]:
        add(f"ntx-queued-space-{nm}", nq, Y.ntx_queued_wave(sp), txq, sw, gw)
    # ---- NEC receiver stimuli (third party) and records
    for rid in ("NRX-01", "NRX-02", "NRX-03", "NRX-BAD", "NRX-GL"):
        add(f"nrx-{rid}-good", R[rid], Y.stim_wave(R[rid]), sig_want="equal")
    n1 = R["NRX-01"]
    add("nrx-NRX-01-one-bit", n1, Y.stim_wave(Y.nec_mut_row(n1, 0, addr="43")), sig_want="differs")
    add("nrx-NRX-01-one-edge", n1, Y.stim_wave(n1, mutate=Y.drop_burst(n1, 0, 9)), sig_want="differs")
    n2 = R["NRX-02"]
    add("nrx-NRX-02-one-bit", n2, Y.stim_wave(Y.nec_mut_row(n2, 0, cmd="80")), sig_want="differs")
    nb = R["NRX-BAD"]
    add("nrx-NRX-BAD-bad-is-a-repeat", nb, Y.stim_wave(Y.nec_mut_row(nb, 0, kind="repeat")), sig_want="differs")
    rec = b2rows.nec_rx_expected(n1)
    add("rec-nrx-good", n1, spec=lambda w: b2check.records(rec, b2rows.nec_rx_expected(n1)), spec_want="green")
    add("rec-nrx-one-bit", n1, spec=lambda w: b2check.records([rec[0], rec[1] ^ 0x0100] + rec[2:], rec), spec_want="red")
    # ---- Wiegand stimuli (third party) and records
    for rid in ("WG-01", "WG-02", "WG-LIM", "WG-SLOW", "WG-GL"):
        add(f"wg-{rid}-good", R[rid], Y.stim_wave(R[rid]), sig_want="equal")
    g1 = R["WG-01"]

    def flip(ch):          # bit 5 of WG-01 moves to the other line
        p = sorted(x for x in ch if x[2] == 0)[4]
        q = [x for x in ch if x[1] == p[1] and x[0] > p[0] and x[2] == 1][0]
        other = "ui_in_1" if p[1] == "ui_in_0" else "ui_in_0"
        return [x for x in ch if x not in (p, q)] + [(p[0], other, 0), (q[0], other, 1)]

    def drop(ch):          # pulse 10 of WG-01 missing
        p = sorted(x for x in ch if x[2] == 0)[9]
        q = [x for x in ch if x[1] == p[1] and x[0] > p[0] and x[2] == 1][0]
        return [x for x in ch if x not in (p, q)]
    add("wg-WG-01-one-bit", g1, Y.stim_wave(g1, mutate=flip), sig_want="differs")
    add("wg-WG-01-one-edge", g1, Y.stim_wave(g1, mutate=drop), sig_want="differs")
    wr = b2rows.wg_expected(g1)
    add("rec-wg-good", g1, spec=lambda w: b2check.records(wr, b2rows.wg_expected(g1)), spec_want="green")
    add("rec-wg-count", g1, spec=lambda w: b2check.records(wr[:2] + [25], wr), spec_want="red")
    # ---- quadrature (Q1-Q5): graycode on the stimulus, X differences, quiet windows
    for rid in ("QD-01", "QD-02", "QD-LIM", "QD-BAD"):
        r = R[rid]
        rd = Y.x_reads(r, Y.x_values(r))
        add(f"qd-{rid}-good", r, Y.stim_wave(r), lambda w, r=r, rd=rd: b2check.quad(rd, w, r, Y.S_NS), "green", "equal",
            [(x["t0_ns"] + x["t1_ns"]) // 2 for x in rd])
    q1 = R["QD-01"]
    rd1 = Y.x_reads(q1, Y.x_values(q1))
    mids1 = [(x["t0_ns"] + x["t1_ns"]) // 2 for x in rd1]

    def drop_edge(ch):     # the 7th transition missing: the 8th becomes a double step
        return ch[:6] + ch[7:]
    add("qd-QD-01-one-edge", q1, Y.stim_wave(q1, mutate=drop_edge), None, None, "differs", mids1)
    bad = [dict(x) for x in rd1]
    bad[2]["x"] = (bad[2]["x"] + 1) % 65536
    add("qd-QD-01-x-off-by-one", q1, Y.stim_wave(q1), lambda w: b2check.quad(bad, w, q1, Y.S_NS), "red", None, mids1)
    t_hit = rd1[1]["t0_ns"] - 20000                 # a +1/-1 pair whose last transition is at the quiet-window edge

    def pair(at):
        return lambda ch: ch + [(at - 25 - Y.S_NS, "ui_in_0", 1), (at - Y.S_NS, "ui_in_0", 0)]
    w_in = Y.stim_wave(q1, mutate=pair(t_hit - 1))
    w_at = Y.stim_wave(q1, mutate=pair(t_hit))
    add("qd-quiet-20.001us", q1, w_in, lambda w: b2check.quad(rd1, w, q1, Y.S_NS), "green", None, mids1)
    add("qd-quiet-20.000us", q1, w_at, lambda w: b2check.quad(rd1, w, q1, Y.S_NS), "red", None, mids1)
    late = [dict(x) for x in rd1]
    late[1]["t1_ns"] = Y.S_NS + b2rows.quad_plan(q1)["reads"][1]["t"] + 30001
    add("qd-window-30.001us", q1, Y.stim_wave(q1), lambda w: b2check.quad(late, w, q1, Y.S_NS), "red", None, mids1)
    # ---- pulse capture (C1-C4, contract; no third party)
    p1, p2, po = R["PC-01"], R["PC-02"], R["PC-OVR"]
    e1 = [int(x) for x in b2rows.pulse_expected(p1)]
    add("pc-01-plus1", p1, spec=lambda w: b2check.pulse([x + 1 for x in e1], p1, 8), spec_want="green")
    add("pc-01-minus1", p1, spec=lambda w: b2check.pulse([x - 1 for x in e1], p1, 8), spec_want="green")
    add("pc-01-plus2", p1, spec=lambda w: b2check.pulse([e1[0] + 2] + e1[1:], p1, 8), spec_want="red")
    add("pc-01-minus2", p1, spec=lambda w: b2check.pulse(e1[:-1] + [e1[-1] - 2], p1, 8), spec_want="red")
    add("pc-02-wrap-plus1", p2, spec=lambda w: b2check.pulse([65000, 4465, 40], p2, 8), spec_want="green")
    add("pc-02-wrap-plus2", p2, spec=lambda w: b2check.pulse([65000, 4466, 40], p2, 8), spec_want="red")
    add("pc-02-saturated", p2, spec=lambda w: b2check.pulse([65000, 65535, 40], p2, 8), spec_want="red")
    eo = [int(x) for x in b2rows.pulse_expected(dict(po, overrun=False))]       # fix 1: 12 widths, all different
    add("pc-ovr-first-8", po, spec=lambda w: b2check.pulse(eo[:8], po, 8), spec_want="green")
    add("pc-ovr-7-words", po, spec=lambda w: b2check.pulse(eo[:7], po, 8), spec_want="red")
    add("pc-ovr-last-8", po, spec=lambda w: b2check.pulse(eo[4:], po, 8), spec_want="red")
    add("pc-ovr-from-level-1", po, spec=lambda w: b2check.pulse(eo[1:9], po, 8), spec_want="red")
    add("pc-ovr-newest-in-last-place", po, spec=lambda w: b2check.pulse(eo[:7] + eo[11:], po, 8), spec_want="red")
    add("pc-ovr-equal-40", po, spec=lambda w: b2check.pulse([40] * 8, po, 8), spec_want="red")
    add("pc-ovr-first-6-depth-6", po, spec=lambda w: b2check.pulse(eo[:6], po, 6), spec_want="green")
    add("pc-ovr-last-6-depth-6", po, spec=lambda w: b2check.pulse(eo[6:], po, 6), spec_want="red")
    # ---- stim and pads (harness columns)
    add("stim-good", p1, Y.stim_wave(p1), lambda w: b2check.stim(w, p1, Y.S_NS), "green", None)
    add("stim-one-edge-25ns-late", p1, Y.stim_wave(p1, mutate=lambda ch: [(ch[0][0] + 25,) + ch[0][1:]] + ch[1:]),
        lambda w: b2check.stim(w, p1, Y.S_NS), "red", None)
    add("pads-uo-moves", p1, Y.wave({"uo_out_5": [(0, 0), (200000, 1)]}, 400000), lambda w: b2check.pads(w, "pulse"),
        "red", None)
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    R = b2rows.load(ROWS)
    ok = wrong = 0
    for c in cases(R):
        if not c["name"].startswith(a.only):
            continue
        d = os.path.join(a.out, c["name"])
        os.makedirs(d, exist_ok=True)
        w = None
        if c["wave"] is not None:
            path = os.path.join(d, "pad.vcd")
            text = vcd1.to_vcd_text(c["wave"], module="pad")
            last = max(t for n in c["wave"].names() for t, _ in c["wave"].changes(n))
            if c["wave"].end_time > last:
                text += f"#{c['wave'].end_time}\n"          # the view's end time (vcd1 reads the last time stamp)
            with open(path, "w") as f:
                f.write(text)
            w = vcd1.parse_file(path)
        spec = sig = "-"
        sf, gf = [], []
        if c["spec"] is not None:
            sf = c["spec"](w)
            spec = "red" if sf else "green"
        if w is not None and c["row"]["proto"] != "pulse" and (c["sig_want"] is not None or c["spec"] is not None):
            try:
                gf, text, _, _ = b2sig.judge(w, c["row"], Y.S_NS, d, c["mids"])
                with open(os.path.join(d, "sigrok.tsv"), "w") as f:
                    f.write(text)
                sig = "differs" if gf else "equal"
            except Exception as e:  # noqa: BLE001 - recorded; wrong if a sig outcome was wanted
                sig, gf = "error", [f"{type(e).__name__}: {e}"]
        aw = ((c["spec_want"] is None or c["spec_want"] == spec) and (c["sig_want"] is None or c["sig_want"] == sig))
        ok, wrong = (ok + 1, wrong) if aw else (ok, wrong + 1)
        print(f"B2CAL case={c['name']} spec_want={c['spec_want']} spec={spec} sig_want={c['sig_want']} sig={sig} "
              f"as_wanted={'yes' if aw else 'NO'}" + (f" finding={sf[0][:160]}" if sf else "")
              + (f" sigrok={gf[0][:160]}" if gf else ""), flush=True)
    print(f"B2CAL SUMMARY cases={ok + wrong} ok={ok} wrong={wrong}")
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
