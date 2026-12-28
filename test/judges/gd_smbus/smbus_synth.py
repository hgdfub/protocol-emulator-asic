#!/usr/bin/env python3
"""W11-J SMBus+PEC judge: synthetic runs for the offline tests and the calibration (role 寅). A bus made from the
spec, not from the chip: the peer master with the Table10I2cMaster Standard-mode times (probe/judges/i2c-defect/
table10_master.py TIMING["Sm"], the times the bench's peer uses; PROFILE §7) and an ideal SMBus target that drives
exactly smbus_spec.expect's SMBDAT pulls, both on the pads of the judge's pad view (uio_in_j = the bench level,
uio_oe_j / uio_out_j = the chip's drive; open drain: the chip pulls with oe = 1, out = 0). Standard library only.

synth(row, knobs) -> {"pw": vcd1.Wave (pad view), "rows": sigrok-like decoded rows (start, end, class, text) taken
from the bus levels at the SCL rises, "result": a result.json as the bench writes it, "plan": the plan (rx_format),
"info": {"starts_ns", "srs_ns", "stops_ns"}}.

Knobs (calibration perturbations; a clock is (message, segment, byte, bit), bit 8 = the ACK clock):
  t0                 first START (ns, default 50,000)
  master             overrides of the peer's times (low, high, hd_sta, su_sta, su_sto, buf, hd_dat)
  chip_delay         ns after an SCL fall at which the chip changes SMBDAT (default 1,000)
  clock: {clk: {...}} per clock: delay (ns after the preceding fall), flip (invert the chip's pull), stretch
                     (s0, s1): the chip pulls SMBCLK from fall + s0 to fall + s1, high_toggle (ns after the rise:
                     the chip inverts its SMBDAT pull during the high phase)
  scl_pull_high      (msg, seg, byte, bit, ns): the chip pulls SMBCLK 500 ns from that clock's rise + ns
  idle_pull          (anchor, ns, dur): the chip pulls SMBDAT dur ns from ns after the anchor (-1: time 0;
                     i: the STOP of message i)
  read_pec_xor       XOR on the PEC the chip sends on reads (Read Byte/Word, Receive Byte with PEC)
  after_last_pull    (msg, seg, ns, dur): the chip pulls SMBDAT dur ns from ns after the fall of that segment's last
                     clock (the low period before its Sr / STOP; PROFILE r2 §3 release rule)
  silent             the chip never drives
  rx_words, complete, peer_error, peer_plan, finish, padmon: result.json overrides
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import smbus_spec as sp  # noqa: E402
import vcd1  # noqa: E402

MASTER = dict(low=5300, high=4700, hd_sta=4500, su_sta=5000, su_sto=4500, buf=5000, hd_dat=500)  # Table10 "Sm"
FMT = {"byte": {"mask": 0xFF00, "match": 0x0000, "shift": 0}, "end_ok": {"mask": 0xFFFF, "match": 0x8000},
       "end_bad": {"mask": 0xFFFF, "match": 0x8001}}
SIGS = ("ext_scl", "ext_sda", "chip_scl", "chip_sda")
INIT = {"ext_scl": 1, "ext_sda": 1, "chip_scl": 0, "chip_sda": 0}


class Bus:
    def __init__(self):
        self.ev = {n: [(0, 0, INIT[n])] for n in SIGS}
        self.seq = 0

    def set(self, n, t, v):
        self.seq += 1
        self.ev[n].append((int(t), self.seq, v))

    def val(self, n, t):
        best = None
        for e in self.ev[n]:
            if e[0] <= t and (best is None or (e[0], e[1]) > (best[0], best[1])):
                best = e
        return best[2]

    def line(self, which, t):
        return self.val("ext_" + which, t) & (1 - self.val("chip_" + which, t))

    def changes(self, n):
        out = []
        for t, _, v in sorted(self.ev[n]):
            if out and out[-1][0] == t:
                out[-1] = (t, v)
            else:
                out.append((t, v))
        ded = []
        for t, v in out:
            if not ded or ded[-1][1] != v:
                ded.append((t, v))
        return ded


def encode_rx(recs):
    out = []
    for r in recs:
        out.append(r[1] if r[0] == "B" else (0x8000 if r[0] == "OK" else 0x8001))
    return out


def synth(row, knobs=None):
    k = dict(knobs or {})
    M = dict(MASTER, **k.get("master", {}))
    cdelay = k.get("chip_delay", 1000)
    ck = k.get("clock", {})
    silent = k.get("silent", False)
    bus = Bus()
    rows, starts, srs, stops = [], [], [], []
    exp = sp.expect(row)
    st = {"chip": 0}

    def chip_to(t_fall, want, kn):
        if silent:
            return
        if kn.get("flip"):
            want ^= 1
        if want != st["chip"]:
            bus.set("chip_sda", t_fall + kn.get("delay", cdelay), want)
            st["chip"] = want

    def clock(fall, master_level, chip_pull, key):
        kn = ck.get(key, {})
        bus.set("ext_sda", fall + M["hd_dat"], master_level)
        chip_to(fall, chip_pull, kn)
        rise = fall + M["low"]
        bus.set("ext_scl", rise, 1)
        if "stretch" in kn:
            s0, s1 = kn["stretch"]
            bus.set("chip_scl", fall + s0, 1)
            bus.set("chip_scl", fall + s1, 0)
            rise = max(rise, fall + s1)
        sda = bus.line("sda", rise)
        if "high_toggle" in kn and not silent:
            st["chip"] ^= 1
            bus.set("chip_sda", rise + kn["high_toggle"], st["chip"])
        sph = k.get("scl_pull_high")
        if sph and tuple(sph[:4]) == key:
            bus.set("chip_scl", rise + sph[4], 1)
            bus.set("chip_scl", rise + sph[4] + 500, 0)
        nfall = rise + M["high"]
        bus.set("ext_scl", nfall, 0)
        return rise, nfall, sda

    def byte(fall, levels, pulls, key0, ack_level, ack_pull):
        """8 data clocks then the ACK clock -> (next fall, bus byte, bus ack bit, first rise, 8th rise)"""
        v, r0, r7 = 0, None, None
        for i in range(8):
            rise, fall, sda = clock(fall, levels[i], pulls[i], key0 + (i,))
            v = (v << 1) | sda
            r0 = rise if i == 0 else r0
            r7 = rise
        rise, fall, ack = clock(fall, ack_level, ack_pull, key0 + (8,))
        return fall, v, ack, r0, r7, rise

    def stop(fall):
        bus.set("ext_sda", fall + M["hd_dat"], 0)
        chip_to(fall, 0, {})
        rise = fall + M["low"]
        bus.set("ext_scl", rise, 1)
        p = rise + M["su_sto"]
        bus.set("ext_sda", p, 1)
        rows.append((p, p, "stop", ""))
        stops.append(p)
        return p

    t = k.get("t0", 50_000)
    last_fall = {}                                      # (msg, seg) -> the fall that ends the segment's last clock
    last_stop = None
    gap = 0
    mi = 0
    for x in row["txns"]:
        if x["kind"] == "idle":
            gap += x["ns"]
            continue
        e = exp["msgs"][mi]
        m = e["msg"]
        bits = [list(s) for s in e["chip_bits"]]
        if (m["kind"] in ("rb", "rw", "rcv") and m["has_pec"] and m["to_chip"] and "read_pec_xor" in k
                and len(bits) == len(m["segs"])):
            pec = m["read"][-1] ^ k["read_pec_xor"]
            j0 = 9 * len(m["segs"][-1]["send"]) + 9 * (len(m["read"]) - 1)
            bits[-1][j0:j0 + 8] = [1 - ((pec >> (7 - i)) & 1) for i in range(8)]
        if last_stop is not None:
            t = last_stop + gap
            if gap < M["buf"]:
                t += int(M["buf"] - gap) + 1             # Table10I2cMaster.send_start
        gap = 0
        bus.set("ext_sda", t, 0)
        rows.append((t, t, "start", ""))
        starts.append(t)
        fall = t + M["hd_sta"]
        bus.set("ext_scl", fall, 0)

        def pull(seg, idx):
            s = bits[seg] if seg < len(bits) else []
            return s[idx] if idx < len(s) else 0
        nack = False
        nread_total = sum(sg["read"] for sg in m["segs"])
        nread = 0
        for seg, sg in enumerate(m["segs"]):
            if seg > 0:
                # repeated START: SDA released in the low phase, SCL released, then SDA falls (Table10 send_start)
                last_fall[(mi, seg - 1)] = fall
                bus.set("ext_sda", fall + M["hd_dat"], 1)
                chip_to(fall, 0, {})
                rise = fall + M["low"]
                bus.set("ext_scl", rise, 1)
                sr = rise + M["su_sta"]
                bus.set("ext_sda", sr, 0)
                rows.append((sr, sr, "repeat-start", ""))
                srs.append(sr)
                fall = sr + M["hd_sta"]
                bus.set("ext_scl", fall, 0)
            for kb, b in enumerate(sg["send"]):
                base = 9 * kb
                levels = [(b >> (7 - i)) & 1 for i in range(8)]
                pulls = [pull(seg, base + i) for i in range(8)]
                fall, v, ack, r0, r7, ra = byte(fall, levels, pulls, (mi, seg, kb), 1, pull(seg, base + 8))
                if kb == 0:
                    cls = "address-read" if v & 1 else "address-write"
                    rows.append((r0, r7, cls, f"{v >> 1:02X}"))
                else:
                    rows.append((r0, r7, "data-write", f"{v:02X}"))
                rows.append((ra, ra, "nack" if ack else "ack", ""))
                if ack:
                    nack = True
                    break
            if nack:
                break
            ns = len(sg["send"])
            for kr in range(sg["read"]):
                base = 9 * (ns + kr)
                pulls = [pull(seg, base + i) for i in range(8)]
                nread += 1
                last = nread == nread_total
                fall, v, ack, r0, r7, ra = byte(fall, [1] * 8, pulls, (mi, seg, ns + kr), 1 if last else 0,
                                                pull(seg, base + 8))
                rows.append((r0, r7, "data-read", f"{v:02X}"))
                rows.append((ra, ra, "nack" if ack else "ack", ""))
        last_fall[(mi, seg)] = fall
        last_stop = stop(fall)
        mi += 1
    end = (last_stop or t) + 20_000
    alp = k.get("after_last_pull")
    if alp and not silent:
        f0 = last_fall[(alp[0], alp[1])]
        bus.set("chip_sda", f0 + alp[2], 1)
        bus.set("chip_sda", f0 + alp[2] + alp[3], 0)
    ip = k.get("idle_pull")
    if ip and not silent:
        anchor = 0 if ip[0] < 0 else stops[ip[0]]
        bus.set("chip_sda", anchor + ip[1], 1)
        bus.set("chip_sda", anchor + ip[1] + ip[2], 0)
    pw = vcd1.Wave({"uio_in_2": bus.changes("ext_scl"), "uio_in_3": bus.changes("ext_sda"),
                    "uio_oe_2": bus.changes("chip_scl"), "uio_out_2": [(0, 0)],
                    "uio_oe_3": bus.changes("chip_sda"), "uio_out_3": [(0, 0)]}, end)
    words = [] if silent else encode_rx(exp["rx"])
    if "rx_words" in k:
        words = list(k["rx_words"])
    fin = {"flags": 0, "chip_stat": 0, "hif_err": 0}
    fin.update(k.get("finish", {}))
    result = {"complete": k.get("complete", True), "error": None if k.get("complete", True) else "synthetic",
              "pops": words, "finish": fin, "padmon": {"errors": list(k.get("padmon", []))},
              "peer": {"done": "peer_error" not in k, "error": k.get("peer_error"),
                       "plan": k.get("peer_plan", [m["msg"]["master"] for m in exp["msgs"]])}}
    return {"pw": pw, "rows": sorted(rows, key=lambda r: r[0]), "result": result, "plan": {"rx_format": FMT},
            "info": {"starts_ns": starts, "srs_ns": srs, "stops_ns": stops}}
