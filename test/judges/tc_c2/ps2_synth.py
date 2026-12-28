#!/usr/bin/env python3
"""W11-JUDGE-C2 PS/2: synthetic pad views written from PROFILE.md §2 (an ideal device and the peer's host behaviour of
§2.6) for the judge's calibration and offline tests (role 壬). Not a model of the chip: every time is a PROFILE value
or a planted fault. Standard library plus vcd1.

synth(row, fault=None) -> (pw, result, plan): pw a vcd1.Wave in the adapter's pad-view names (uio_in_j = bench level,
uio_oe_j / uio_out_j = the chip, ui_in_k, uo_out_k), result a bench result.json dict (peer record, pops, finish),
plan a plan dict with RX_FORMAT. fault (dict) plants one departure from the ideal, keys:
  half_ns      the device's clock phases (default the row's target)
  t1_ns        start-bit DATA fall to the 1st CLK fall (ideal 15 us)
  t2_ns        a device DATA change this long after its CLK rise (ideal half/2)
  t2_bit       which change (1-based clock whose high phase carries it; default all)
  gap_ns       start bit of a device frame after the previous frame's last rise, when the host does not inhibit
               (the ideal host inhibits 20 us after it; gap_ns > 0 drops that inhibit)
  lc_start_ns  line-control DATA pull after the clock rise before it (ideal 10 us)
  lc_rel_ns    line-control release after its clock rise (ideal 10 us)
  no_lc        True: no line-control pull
  rts_ns       first device clock after the request-to-send release (ideal 50 us)
  resend_ns    extra delay before the chip's Resend (ideal: next opportunity after the post-frame inhibit)
  abort_rel_ns the chip releases DATA this long after the host's contention pull (ideal 20 us)
  flip         (frame index, bit index 0..10) a device frame bit inverted
  pull_in_inh  True: the chip pulls DATA for 5 us in the middle of the first post-frame inhibit
  rx_words     replace the popped RX words
  extra_clock  True: one chip clock after the last frame
  drop_clock   (device frame index, clock 1-11): that clock is not given (one edge pair missing)
  quiet        pad name driven 1 at 1 ms (a quiet pad)"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, ".."))
import ps2_spec as sp  # noqa: E402
import vcd1  # noqa: E402

US = sp.US
PEER0 = 100 * US
RX_FORMAT = {"byte": {"mask": 0xFF00, "match": 0x0000, "shift": 0}, "bad": {"mask": 0xFFFF, "match": 0x8000}}


class Tl:
    """level timelines: name -> {time: value} events, resolved in time order"""

    def __init__(self):
        self.ev = {}

    def set(self, name, t, v):
        self.ev.setdefault(name, []).append((int(t), v))

    def pull(self, name, t0, t1):
        self.set(name, t0, 1)
        self.set(name, t1, 0)

    def changes(self, name, init):
        evs = sorted(self.ev.get(name, []), key=lambda x: x[0])
        out = [(0, init)]
        cur = init
        for t, v in evs:
            if t == 0:
                out = [(0, v)]
                cur = v
                continue
            if v != cur:
                if out[-1][0] == t:
                    out[-1] = (t, v)
                    if len(out) > 1 and out[-2][1] == v:
                        out.pop()
                else:
                    out.append((t, v))
                cur = v
        return out


def synth(row, fault=None):
    fz = dict(fault or {})
    half = fz.get("half_ns", row["half_us"] * US)
    tl = Tl()          # chip pulls: cclk, cdata; host pulls: hclk, hdata
    t = PEER0
    if row["inh0_us"]:
        tl.pull("hclk", 0, PEER0 + row["inh0_us"] * US)
        # a first tx step ends the hold with its request-to-send (PROFILE §2.6 --inh0)
        t = PEER0 + row["inh0_us"] * US + (-100 * US if row["steps"][0]["k"] == "tx" else 30 * US)
    exp = sp.expect(row)
    efr = iter(exp["frames"])
    dev_idx = [0]
    last_rise = [None]
    sent, pops = [], []
    first_inh = [True]

    def post_inhibit(t_end, drop=False):
        if drop:
            return t_end
        t0 = t_end + 20 * US
        tl.pull("hclk", t0, t0 + 100 * US)
        if fz.get("pull_in_inh") and first_inh[0]:
            tl.pull("cdata", t0 + 40 * US, t0 + 45 * US)
        first_inh[0] = False
        return t0 + 100 * US

    def device_frame(t, byte, abort_k=None):
        bits = sp.frame_bits(byte)
        di = dev_idx[0]
        if fz.get("flip") and fz["flip"][0] == di:
            bits[fz["flip"][1]] ^= 1
        dev_idx[0] += 1
        if last_rise[0] is not None and "gap_ns" in fz:
            t = last_rise[0] + fz["gap_ns"]
        st = t
        f1 = st + fz.get("t1_ns", 15 * US)
        tl.set("cdata", st, 1)                      # start bit 0 = pull
        cur = 1
        fall = f1
        for k in range(11):
            rise = fall + half
            if abort_k is not None and k == abort_k:
                break
            if fz.get("drop_clock") != (di, k + 1):
                tl.pull("cclk", fall, rise)
            if k < 10:
                nb = bits[k + 1]
                tc = rise + fz.get("t2_ns", half // 2) if fz.get("t2_bit") in (None, k + 1) else rise + half // 2
                want_pull = 1 if nb == 0 else 0
                if want_pull != cur:
                    tl.set("cdata", tc, want_pull)
                    cur = want_pull
            fall = rise + half
            last = rise
        if abort_k is not None:
            hp = last + 10 * US
            tl.pull("hclk", hp, hp + 200 * US)
            if cur:
                tl.set("cdata", hp + fz.get("abort_rel_ns", 20 * US), 0)
            return hp + 200 * US + 30 * US
        last_rise[0] = last
        end = post_inhibit(last, drop="gap_ns" in fz)
        return end + 30 * US

    def host_frame(t, s):
        byte, err, frm = s["b"], s["err"], s["frm"]
        bits = sp.frame_bits(byte, par_ok=err != "par")[1:10]          # D0..D7, P (placed after falls 1..9)
        tl.pull("hclk", t, t + 100 * US)
        tl.set("hdata", t + 90 * US, 1)                                # start bit (request-to-send)
        rel = t + 100 * US
        fall = rel + fz.get("rts_ns", 50 * US)
        lc = 10 + frm + 1 if err == "frm" else 11
        cur = 1
        for k in range(1, lc + 1):
            rise = fall + half
            tl.pull("cclk", fall, rise)
            if k <= 9:
                want = 1 - bits[k - 1]
            elif k == 10:
                want = 1 if err == "frm" else 0                      # stop bit: release, or held low (frmN)
            elif err == "frm" and k == 10 + frm:
                want = 0
            else:
                want = cur
            if want != cur:
                tl.set("hdata", fall + 10 * US, want)
                cur = want
            if k == lc - 1 and not fz.get("no_lc"):
                tl.set("cdata", rise + fz.get("lc_start_ns", 10 * US), 1)
            if k == lc and not fz.get("no_lc"):
                tl.set("cdata", rise + fz.get("lc_rel_ns", 10 * US), 0)
            fall = rise + half
            last = rise
        last_rise[0] = last
        sent.append({"byte": byte, "err": err or "ok", "frm": frm})
        pops.append(byte if err is None else 0x8000)
        rel_t = last + max(fz.get("lc_rel_ns", 10 * US), 10 * US)
        end = post_inhibit(rel_t)
        return end + 30 * US + (fz.get("resend_ns", 0) if err else 0)

    for s in row["steps"]:
        k = s["k"]
        if k == "tx":
            next(efr)
            t = host_frame(t, s)
        elif k in ("rx", "rs"):
            next(efr)
            t = device_frame(t, s["b"])
        elif k == "abort":
            e = next(efr)
            t = device_frame(t, e["byte"], abort_k=s["K"])
        elif k == "idle":
            t += s["us"] * US
        elif k == "inhibit":
            tl.pull("hclk", t, t + s["us"] * US)
            t += s["us"] * US + 30 * US
    if fz.get("extra_clock"):
        tl.pull("cclk", t, t + half)
        t += half + 30 * US
    end = t + 200 * US
    cclk, cdata = tl.changes("cclk", 0), tl.changes("cdata", 0)
    hclk, hdata = tl.changes("hclk", 0), tl.changes("hdata", 0)
    inv = lambda ch: [(x, 1 - v) for x, v in ch]  # noqa: E731
    ch = {"uio_in_0": inv(hclk), "uio_in_1": inv(hdata), "uio_oe_0": cclk, "uio_oe_1": cdata,
          "uio_out_0": [(0, 0)], "uio_out_1": [(0, 0)]}
    for j in range(2, 8):
        ch[f"uio_in_{j}"] = [(0, 0)]
        ch[f"uio_oe_{j}"] = [(0, 0)]
        ch[f"uio_out_{j}"] = [(0, 0)]
    for k in range(7):
        ch[f"uo_out_{k}"] = [(0, 0)]
    for k in range(5):
        ch[f"ui_in_{k}"] = [(0, 0)]
    if fz.get("quiet"):
        ch[fz["quiet"]] = [(0, 0), (1000 * US, 1)]
    pw = vcd1.Wave(ch, end)
    result = {"complete": True, "error": None, "peer": {"done": True, "error": None, "sent": sent},
              "pops": fz.get("rx_words", pops),
              "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0}, "padmon": {"errors": []}}
    plan = {"plan": "synth", "rx_format": RX_FORMAT}
    return pw, result, plan
