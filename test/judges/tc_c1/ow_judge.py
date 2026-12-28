#!/usr/bin/env python3
"""W11 tier-C judge c1 (role 辛): the 1-Wire slave judge (PROFILE.md Part W, §W8 columns). Blind to the firmware.
Pipeline per run directory: pin dump -> pad view -> the line view of uio[1] -> judge VCD (the bus, 1 ns) -> sigrok
onewire_link + onewire_network (third party) -> spec checks -> verdict.json and one 'GC run=' line.

Columns: rc (harness), sig (third party), bits, tim, crc, rx (spec-derived), hyg.
Under a reset low the chip pulls nothing, except (fix 1, PROFILE §W5) the one read-0 answer to the fall of a reset
that cuts its transmission where a 0 is due; the accepted answers are in verdict.json info.cut_read0_ns.

  ow_judge.py RUNDIR ROW_LINE PLAN_JSON
Standard library plus test/judges/vcd1.py and test/host/adapter.py; sigrok-cli only in the judge image."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import c1_common as cm  # noqa: E402
import ow_spec as osp  # noqa: E402

COLS = ("rc", "sig", "bits", "tim", "crc", "rx", "hyg")
LINE_J = 1


def sigrok_texts(vcd_path):
    """one sigrok-cli run: onewire_link (standard speed) stacked with onewire_network; the network texts and the link
    warnings (told apart by the decoder instance sigrok-cli prints)"""
    return cm.run_ann(vcd_path, ["-P", "onewire_link:owr=dq:overdrive=no,onewire_network"],
                      "onewire_network=text,onewire_link=warnings")


def _ow_cls(dec, text, start, rows):
    return {"onewire_network": "text", "onewire_link": "warnings"}.get(dec)


def sigrok_parse(lines):
    return cm.parse_lines(lines, _ow_cls)


def _slot_index(slots, t):
    k = None
    for i, s in enumerate(slots):
        if t >= s["t_fall"]:
            k = i
    return k


def check_chip(pw, row, slots, exp):
    lv = cm.line_view(pw, LINE_J)
    chip, end = lv.changes("chip"), pw.end_time
    bits, tim, info = [], [], {"starts_ns": []}
    cp = cm.pulls(chip, end)
    per = {}
    for a, b in cp:
        k = _slot_index(slots, a)
        if k is None:
            bits.append(f"chip pull {a}-{b} ns before the first reset")
            continue
        per.setdefault(k, []).append((a, b))
    for i, s in enumerate(slots):
        e = exp["slots"][i]
        got = per.get(i, [])
        if s["kind"] == "rst":
            inside = [(a, b) for a, b in got if a < s["t_rise"]]
            pres = [(a, b) for a, b in got if a >= s["t_rise"]]
            why = ""
            if e.get("cut") == 0:
                # fix 1, PROFILE §W5 "Read cut by a reset": the reset comes while the chip is sending and a 0 is
                # due. At its fall it is a read slot to the chip (DS L600-604, L663, L974-979), which may answer
                # with one read-0 pull: begun before a read slot's master would release (the profile's read low),
                # released 15-60 us after the fall. Any other pull under the reset low stays a bits finding.
                lim = s["t_fall"] + osp.PROFILES[row["tim"]]["rlow"] * osp.US
                for a, b in [p for p in inside if p[0] < lim][:1]:
                    inside.remove((a, b))
                    info["starts_ns"].append(a)
                    info.setdefault("cut_read0_ns", []).append([a, b])
                    if b - s["t_fall"] < osp.RDV:
                        tim.append(f"slot {i} reset: read-0 answer to the reset's fall released {b - s['t_fall']} ns "
                                   f"after the fall (< 15 us, tRDV)")
                    if b - s["t_fall"] > osp.R0_RELEASE:
                        tim.append(f"slot {i} reset: read-0 answer to the reset's fall released {b - s['t_fall']} ns "
                                   f"after the fall (> 60 us)")
                why = (f" (not the one read-0 answer to its fall, which starts less than {lim - s['t_fall']} ns "
                       f"after it)")
            for a, b in inside:
                bits.append(f"slot {i} reset: chip pull {a}-{b} ns while the master holds the reset{why}")
            if not pres:
                bits.append(f"slot {i}: no presence pulse after the reset released at {s['t_rise']} ns")
                continue
            if len(pres) > 1:
                bits.append(f"slot {i}: {len(pres)} chip pulls after the reset (one presence pulse expected)")
            a, b = pres[0]
            info["starts_ns"].append(a)
            if not osp.PD_HIGH[0] <= a - s["t_rise"] <= osp.PD_HIGH[1]:
                tim.append(f"slot {i}: presence starts {a - s['t_rise']} ns after the release (15-60 us, tPDHIGH)")
            if not osp.PD_LOW[0] <= b - a <= osp.PD_LOW[1]:
                tim.append(f"slot {i}: presence {b - a} ns long (60-240 us, tPDLOW)")
            continue
        want0 = e["send"] and e["bit"] == 0
        if not want0:
            for a, b in got:
                why = (f"the chip sends 1 (bit {e['bit']})" if e["send"] else
                       f"a {s['kind']} slot where the chip only listens or waits for a reset")
                bits.append(f"slot {i}: chip pull {a}-{b} ns in {why}")
            continue
        if not got:
            bits.append(f"slot {i}: read slot at {s['t_fall']} ns: the chip sends no 0 (expected bit 0)")
            continue
        if len(got) > 1:
            bits.append(f"slot {i}: {len(got)} chip pulls in one read slot")
        a, b = got[0]
        info["starts_ns"].append(a)
        if not s["t_fall"] <= a < s["t_rise"]:
            tim.append(f"slot {i}: read-0 pull starts {a - s['t_fall']} ns after the fall, not before the master "
                       f"releases at {s['t_rise'] - s['t_fall']} ns")
        if b - s["t_fall"] < osp.RDV:
            tim.append(f"slot {i}: read-0 pull released {b - s['t_fall']} ns after the fall (< 15 us, tRDV)")
        if b - s["t_fall"] > osp.R0_RELEASE:
            tim.append(f"slot {i}: read-0 pull released {b - s['t_fall']} ns after the fall (> 60 us)")
    for a, b in cm.pulls(lv.changes("drive1"), end):
        info.setdefault("drive1", []).append([a, b])
    return bits, tim, info


def check_master(pw, slots, result):
    f = []
    ext = cm.line_view(pw, LINE_J).changes("ext")
    want = []
    for s in slots:
        want += [(s["t_fall"], 1), (s["t_rise"], 0)]
    got = [(t, 1 - v) for t, v in ext[1:]]
    if ext[0][1] != 1:
        f.append("the bench line is low at edge 0")
    if got != want:
        n = next((k for k in range(min(len(got), len(want))) if got[k] != want[k]), min(len(got), len(want)))
        f.append(f"master edges differ from the schedule at #{n}: got {got[n:n + 2]}, want {want[n:n + 2]} "
                 f"({len(got)} vs {len(want)} edges)")
    return f


def rc_findings(result, row, pw, slots):
    f = []
    if not result.get("complete"):
        f.append(f"run not complete: {result.get('error')}")
    peer = result.get("peer") or {}
    if peer.get("error"):
        f.append(f"peer error: {peer['error']}")
    if not peer.get("done"):
        f.append("the peer master did not finish")
    if peer.get("plan") != row["toks"]:
        f.append(f"the peer's plan {peer.get('plan')} is not the row's {row['toks']}")
    if pw is None:
        return f + ["no pad view"]
    return f + check_master(pw, slots, result)


def sig_findings(srows, exp):
    if srows is None:
        return ["no sigrok output"]
    f = []
    warn = [r for r in srows if r[3] == "warnings"]
    for r in warn[:5]:
        f.append(f"onewire_link warning at {r[0]} ns: {r[4]}")
    got = [r[4] for r in srows if r[2] == "onewire_network" and r[3] == "text"]
    if got != exp["texts"]:
        n = next((k for k in range(min(len(got), len(exp["texts"]))) if got[k] != exp["texts"][k]),
                 min(len(got), len(exp["texts"])))
        f.append(f"network texts differ at #{n}: got {got[n:n + 2]}, want {exp['texts'][n:n + 2]} "
                 f"({len(got)} vs {len(exp['texts'])})")
    return f


def crc_findings(srows, slots, exp):
    """on the decoded bytes of each complete ROM / scratchpad the chip sent: the CRC byte = CRC-8 of the bytes
    before it (DS L425-447); a block the decoder did not show is the sig column's finding"""
    if srows is None:
        return []
    f = []
    net = [r for r in srows if r[2] == "onewire_network" and r[3] == "text"]
    for kind, first, n in exp["blocks"]:
        a = slots[first]["t_fall"]
        b = slots[first + n - 1]["next"]
        mine = [r[4] for r in net if a <= r[0] < b]
        if kind == "rom":
            m = [re.fullmatch(r"ROM: 0x([0-9a-f]{16})", x) for x in mine]
            m = [x for x in m if x]
            if not m:
                continue
            v = int(m[0].group(1), 16)
            bs = [(v >> (8 * k)) & 0xFF for k in range(8)]
            if osp.crc8(bs[:7]) != bs[7]:
                f.append(f"decoded ROM {' '.join(f'{x:02X}' for x in bs)}: CRC byte 0x{bs[7]:02X}, CRC-8 of the "
                         f"first 7 bytes 0x{osp.crc8(bs[:7]):02X}")
        else:
            bs = [int(x[8:], 16) for x in mine if re.fullmatch(r"Data: 0x[0-9a-f]{2}", x)]
            if len(bs) < 9:
                continue
            bs = bs[:9]
            if osp.crc8(bs[:8]) != bs[8]:
                f.append(f"decoded scratchpad {' '.join(f'{x:02X}' for x in bs)}: CRC byte 0x{bs[8]:02X}, CRC-8 "
                         f"of bytes 0-7 0x{osp.crc8(bs[:8]):02X}")
    return f


def rx_findings(result, plan, exp):
    try:
        recs, f = cm.rx_classify(list(result.get("pops") or []), (plan or {}).get("rx_format") or {},
                                 {"byte": True, "reset": False})
    except ValueError as e:
        return [f"plan: {e}"]
    if recs != exp["rx"]:
        def fmt(rs):
            return ["RST" if k == "reset" else f"{v:02X}" for k, v in rs]
        f.append(f"RX records {fmt(recs)}, want {fmt(exp['rx'])}")
    return f


def t0_of(result):
    s_r = result.get("s_r")
    return None if s_r is None else (int(s_r) + osp.FIRST_RESET_CYCLES) * osp.CLK_NS


def judge(pw, row, result, plan, srows):
    exp = osp.expect(row)
    t0 = t0_of(result)
    cols = {c: [] for c in COLS}
    info = {"nominal_bit_ns": osp.PROFILES[row["tim"]]["slot"] * osp.US}
    if t0 is None or pw is None:
        cols["rc"].append("no START cycle (s_r) or no pin dump")
        cols["sig"] = ["no run to decode"]
    else:
        slots, _ = osp.schedule(row, t0)
        cols["rc"] += rc_findings(result, row, pw, slots)
        b, t, inf = check_chip(pw, row, slots, exp)
        cols["bits"], cols["tim"] = b, t
        info.update(inf)
        info["first_change_ns"] = next((x for x, _ in cm.line_view(pw, LINE_J).changes("bus")[1:]), None)
        for a, b2 in inf.get("drive1", []):
            cols["hyg"].append(f"the chip drives 1 on the open-drain line {a}-{b2} ns")
        cols["sig"] = sig_findings(srows, exp)
        cols["crc"] = crc_findings(srows, slots, exp)
    cols["rx"] = rx_findings(result, plan, exp)
    cols["hyg"] += cm.hyg_findings(result)
    return {c: ("FAIL" if cols[c] else "PASS", cols[c]) for c in COLS}, info


def verdict(cols, want):
    return cm.verdict(cols, want)


def bus_vcd(pw, path):
    lv = cm.line_view(pw, LINE_J)
    with open(path, "w") as f:
        f.write(cm.judge_vcd_text({"dq": lv.changes("bus")}, pw.end_time))


def judge_dir(d, row_line, plan_path):
    import adapter
    row = osp.parse_row(row_line)
    result = json.load(open(os.path.join(d, "result.json")))
    plan = json.load(open(plan_path)) if plan_path and os.path.exists(plan_path) else None
    pw, srows, notes = None, None, []
    try:
        pw, _ = adapter.pad_wave(cm.read_dump(d))
    except Exception as e:  # noqa: BLE001 - a dump that cannot be read is the rc column's finding
        notes.append(f"pin dump: {type(e).__name__}: {e}")
    if pw is not None:
        try:
            vp = os.path.join(d, "judge.vcd")
            bus_vcd(pw, vp)
            srows = sigrok_parse(sigrok_texts(vp))
            with open(os.path.join(d, "sigrok.tsv"), "w") as f:
                f.write(cm.tsv(srows))
        except Exception as e:  # noqa: BLE001 - recorded; the sig column is FAIL without output
            notes.append(f"sigrok: {type(e).__name__}: {e}")
    cols, info = judge(pw, row, result, plan, srows)
    for n in notes:
        c = "rc" if n.startswith("pin dump") else "sig"
        cols[c] = ("FAIL", cols[c][1] + [n])
    v, ok, fails = verdict(cols, row["want"])
    out = {"run": row["key"], "proto": "onewire", "row": row["line"], "verdict": v, "want": row["want"],
           "as_wanted": ok, "fails": fails, "columns": {c: {"result": r, "findings": x[:20]} for c, (r, x) in
                                                       cols.items()}, "info": info}
    with open(os.path.join(d, "verdict.json"), "w") as f:
        json.dump(out, f, indent=1)
    print(cm.gc_line(row["key"], "onewire", v, row["want"], ok, fails, cols, info), flush=True)
    return out


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    judge_dir(sys.argv[1], sys.argv[2], sys.argv[3])
