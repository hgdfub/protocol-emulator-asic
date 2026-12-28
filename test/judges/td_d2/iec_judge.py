#!/usr/bin/env python3
"""W11-JUDGE-D2 Commodore serial bus controller judge (docs/plans/w11/judge-d2/PROFILE.md §3.10). One bench run ->
verdict.json and one 'GC run=...' line. Standard library plus test/judges/vcd1.py, test/host/adapter.py and the
third-party decoder sigrok-cli 0.7.2 / libsigrokdecode 0.5.3 `iec`. Written from the PROFILE, blind to any firmware.

Columns (PASS or FAIL with findings; verdict PASS iff none FAIL):
  rc     harness: run complete, the device model without an error, its own record of its pulls = the dump
  sig    third party: sigrok iec 0.5.3: per byte the hex value, the DAT/CMD label (it differs under ATN) and the
         EOI mark = the row's
  bytes  spec-derived: what the device model received (value, ATN, EOI as it saw them) and sent = the row's; the
         bytes read from the DATA line at the CLK rises = the row's
  tim    spec-derived: the chip's own times of §3.5 (C2, C3, C5-C7, C9-C11, C13, C14, C16, C17, X2-X4)
         PROFILE r2 (fix 1): C3 against the device's answer to ATN (a DATA pull of the device that begins after
         the ATN fall; where its pull is older than the fall, ATN fall + 1000 us); C10 as the first instant after
         the ATN release at which the chip pulls none of the three lines, at most 1000 us after data accepted
  drv    spec-derived: X1, ATN pulled once per ATN group, the bus released at the end, other pads quiet
  rx     the popped RX words through rx_format = §3.7; a row that is not finished at its budget (r2: the finding
         says where the bus stood when the run was cut)
  hyg    FLAGS ILL / OVERRUN, CHIP_STAT OP_REJ, HIF_ERR, pad monitor, no timed action (§1.2)
usage: iec_judge.py --dir RUNDIR --row 'ROW LINE' [--want W] [--no-sigrok] [--hostcal]"""
import argparse
import bisect
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
for _d in ("test/judges", "test/host", "test/proto_model"):
    sys.path.insert(1, os.path.join(REPO, _d))
import d2perm as dp  # noqa: E402
import d2util as cu  # noqa: E402
import iec_spec as sp  # noqa: E402
import vcd1  # noqa: E402

PROTO = "iec"
COLS = ("rc", "sig", "bytes", "tim", "drv", "rx", "hyg")
PADS = {"atn": 4, "clk": 5, "data": 6}
LINE = re.compile(r"(\d+)-(\d+) iec-1:(?: (.*))?")
PD = "iec:data=data:clk=clk:atn=atn"
ANN = "iec=items:gpib:eoi"


class Lost(Exception):
    pass


def view(pw):
    v = {"end": pw.end_time}
    for n, j in PADS.items():
        oe, out, ext = (cu.norm(pw.changes(f"uio_{k}_{j}")) for k in ("oe", "out", "in"))
        v["chip_" + n] = cu.combine([oe, out], lambda a, b: 1 if (a and not b) else 0)
        v["high_" + n] = cu.combine([oe, out], lambda a, b: 1 if (a and b) else 0)
        v["dev_" + n] = cu.combine([ext], lambda e: 1 - e)
        v[n] = cu.combine([v["chip_" + n], v["dev_" + n]], lambda a, b: 0 if (a or b) else 1)
    return v


def ge(lst, t):
    i = bisect.bisect_left(lst, t)
    return lst[i] if i < len(lst) else None


class Walk:
    """follows the row's bytes through the dump and measures the chip's times (PROFILE §3.5)"""

    def __init__(self, v, row, exp):
        self.v, self.row, self.exp = v, row, exp
        self.ft, self.fb, self.m = [], [], {}
        self.ph = dp.Marks()          # r3: the phases of the run (drive permission, §3.11)
        self.ph.mark(0, "bus-free")
        self.idle = []                # r3: the idle instant of every byte tagged IDLE, in order (None: there is none)
        e = {}
        for n in PADS:
            for who in ("chip_", "dev_"):
                e[who + n + "_s"] = cu.edges(v[who + n], 1)
                e[who + n + "_e"] = cu.edges(v[who + n], 0)
            e[n + "_f"], e[n + "_r"] = cu.edges(v[n], 0), cu.edges(v[n], 1)
        # r2, C10: 1 while the chip pulls any of the three lines
        self.any = cu.combine([v["chip_atn"], v["chip_clk"], v["chip_data"]], lambda a, b, c: 1 if (a or b or c) else 0)
        e["idle_s"] = cu.edges(self.any, 0)
        self.e = e
        self.band = sp.BAND[row["rate"]]

    def need(self, key, t, what):
        x = ge(self.e[key], t)
        if x is None:
            raise Lost(f"{what} not found after {t} ns")
        return x

    def lim(self, name, val, lo=None, hi=None, rule=""):
        cur = self.m.setdefault(name, [val, val])
        cur[0], cur[1] = min(cur[0], val), max(cur[1], val)
        if lo is not None and val < lo:
            self.ft.append(f"{rule}: {name} = {val} ns (at least {lo})")
        if hi is not None and val > hi:
            self.ft.append(f"{rule}: {name} = {val} ns (at most {hi})")

    def bits(self, who, t_c0, quiet_from):
        """8 bit cells clocked by `who` ("chip_" / "dev_") after its CLK pull at t_c0 -> (byte, last CLK fall)"""
        v, p, val = self.v, t_c0, 0
        for i in range(8):
            r = self.need(who + "clk_e", p + 1, f"CLK rise of bit {i}")
            f = self.need(who + "clk_s", r + 1, f"CLK fall after bit {i}")
            val |= cu.at(v["data"], r) << i
            if who == "chip_":
                self.lim("T_S", r - p, max(sp.TS_MIN, self.band["ts"][0]), self.band["ts"][1], "C7")
                self.lim("T_V", f - r, max(sp.TV_MIN, self.band["tv"][0]), self.band["tv"][1], "C7")
                bad = [c for c in self.e["chip_data_s"] + self.e["chip_data_e"] if r - sp.TS_MIN < c < f]
                if bad:
                    self.ft.append(f"C7/X2: the chip changes DATA at {bad[0]} ns, {abs(bad[0] - r)} ns "
                                   f"{'before' if bad[0] < r else 'after'} the CLK rise of bit {i} at {r} ns (not in "
                                   f"the last {sp.TS_MIN} ns before a rise, not while CLK is high)")
            p = f
        if who == "dev_":
            bad = [c for c in self.e["chip_data_s"] if quiet_from < c < p]
            if bad:
                self.ft.append(f"C16: the chip pulls DATA at {bad[0]} ns, inside a byte it receives")
        return val, p

    def answer(self, t_atn, t_rts):
        """C2 (r2): the device's answer to the ATN fall at t_atn -> (its time, True if the device's DATA pull is
        older than the ATN fall). A DATA pull of the device that begins after the ATN fall, at most 1000 us after
        it, is the answer. A pull that was on at the ATN fall (the listener's data accepted of the byte before)
        is an answer only 1000 us after the ATN fall, unless the device releases DATA and pulls it again before
        the chip's ready to send at t_rts (after ready to send a release is ready for data, and the next pull the
        EOI response or data accepted)."""
        t_lim = t_atn + sp.TAT_MAX
        t_f = cu.first_gt(self.e["dev_data_s"], t_atn)
        if not cu.at(self.v["dev_data"], t_atn):
            if t_f is None or t_f > t_lim:
                raise Lost(f"C2: the device does not answer the ATN fall at {t_atn} ns (no DATA pull of the device "
                           f"within {sp.TAT_MAX} ns)")
            return t_f, False
        if t_f is not None and t_f <= min(t_lim, t_rts):
            return t_f, False
        return t_lim, True

    def nodev(self):
        e = self.e
        t_atn = self.need("chip_atn_s", 0, "the chip's ATN pull")
        self.ph.mark(t_atn, "nodev-wait")
        self.ph.mark(t_atn + sp.NODEV_MIN, "nodev-rel")
        t_rel = self.need("chip_atn_e", t_atn, "the chip's ATN release")
        self.ph.mark(max(t_atn + sp.NODEV_MAX, t_rel), "end")
        self.lim("T_nodev", t_rel - t_atn, sp.NODEV_MIN, sp.NODEV_MAX, "C2")
        late = [x for k in ("chip_atn_s", "chip_clk_s", "chip_data_s") for x in e[k] if x > t_rel]
        if late:
            self.ft.append(f"X4: the chip pulls a line at {min(late)} ns, after device not present")
        if len(e["chip_clk_s"]) > 1:
            self.ft.append(f"C2: the chip pulls CLK {len(e['chip_clk_s'])} times without a device")
        if cu.at(self.v["chip_clk"], t_atn + sp.NODEV_MAX) or cu.at(self.v["chip_data"], t_atn + sp.NODEV_MAX):
            self.ft.append(f"C2: CLK or DATA still pulled {sp.NODEV_MAX} ns after the ATN fall")

    def run(self):
        try:
            if self.exp["nodev"]:
                self.nodev()
            else:
                self.steps()
        except Lost as x:
            self.ft.append(str(x))
            self.ph.mark(self.ph.last(), "lost")
        return self.ft, self.fb, self.m

    def steps(self):
        v, e, row, exp = self.v, self.e, self.row, self.exp
        cur, atn_low, t_ack, nbus = 0, False, None, 0
        ph = self.ph
        n_chip = sum(1 for b in exp["by"] if b == "chip")
        for si, s in enumerate(row["steps"]):
            if si >= n_chip:
                break
            tags, first = s["tags"], False
            if "atn" in tags and not atn_low:
                t_atn = self.need("chip_atn_s", cur, "the chip's ATN pull")
                atn_low, t_ack, first = True, None, True
                ph.mark(t_atn, "atn-lead")
                t_cl = t_atn if cu.at(v["chip_clk"], t_atn) else self.need("chip_clk_s", t_atn, "C1: the CLK pull")
                ph.mark(t_cl, "atn-wait")
                cur = t_cl
            t_rts = self.need("chip_clk_e", cur, "ready to send (the chip's CLK release)")
            ph.mark(t_rts, "rts-wait", atn=atn_low)
            if first:
                t_ans, old = self.answer(t_atn, t_rts)
                if old:
                    self.lim("T_rts(stale)", t_rts - t_atn)
                    if t_rts < t_ans:
                        self.ft.append(f"C3: ready to send {t_rts - t_atn} ns after the ATN fall at {t_atn} ns; the "
                                       f"device's DATA pull is older than that fall (data accepted of the byte "
                                       f"before) and is no answer to ATN before {sp.TAT_MAX} ns (C2)")
                else:
                    self.lim("T_AT(device)", t_ans - t_atn)
                    self.lim("T_rts(answer)", t_rts - t_ans)
                    if t_rts < t_ans:
                        self.ft.append(f"C3: ready to send at {t_rts} ns, before the device answered ATN at {t_ans} ns")
            if t_ack is not None:
                self.lim("T_BB", t_rts - t_ack, sp.TBB_MIN, None, "C3")
            t_rfd = t_rts if cu.at(v["data"], t_rts) == 1 else self.need("data_r", t_rts, "ready for data")
            t_c0 = self.need("chip_clk_s", t_rts + 1, "the chip's CLK pull that starts the byte")
            ph.mark(t_c0, "byte", atn=atn_low)
            if "eoi" in tags:
                t_e0 = ge(e["dev_data_s"], t_rfd)
                if t_e0 is None or t_e0 > t_c0:
                    self.ft.append(f"C6: a byte tagged EOI: the chip pulls CLK {t_c0 - t_rfd} ns after ready for data, "
                                   f"before the listener's EOI response")
                else:
                    t_e1 = self.need("data_r", t_e0, "the end of the EOI response")
                    if t_c0 < t_e1:
                        self.ft.append(f"C6: the chip pulls CLK at {t_c0} ns, inside the EOI response")
                    else:
                        self.lim("T_RY", t_c0 - t_e1, None, sp.TRY_MAX, "C6")
            else:
                if t_c0 < t_rfd:
                    self.ft.append(f"C4: the chip pulls CLK at {t_c0} ns, before ready for data at {t_rfd} ns")
                self.lim("T_NE", t_c0 - t_rfd, None, sp.TNE_MAX, "C5")
            bad = [c for c in e["chip_data_s"] + e["chip_data_e"] if t_rts < c < t_c0]
            if bad:
                self.ft.append(f"X2: the chip changes DATA at {bad[0]} ns, between ready to send and its CLK pull "
                               f"(CLK released)")
            val, f7 = self.bits("chip_", t_c0, None)
            if val != s["byte"]:
                self.fb.append(f"byte {nbus} on the line: 0x{val:02X} at the CLK rises, the row sends 0x{s['byte']:02X}")
            nbus += 1
            t_ack = ge(e["dev_data_s"], f7)
            if exp["stuck"] == "frame" and si == n_chip - 1:
                ph.mark(f7, "frame-wait")
                t_rel = self.need("chip_clk_e", f7, "the chip's CLK release after the frame error")
                ph.mark(t_rel, "frame-end")
                self.lim("T_F wait", t_rel - f7, sp.TF_MAX, None, "C8")
                late = [x for k in ("chip_atn_s", "chip_clk_s", "chip_data_s") for x in e[k] if x > t_rel]
                if late:
                    self.ft.append(f"the chip pulls a line at {min(late)} ns, after the frame error")
                return
            ph.mark(f7, "ack-wait", atn=atn_low)
            if t_ack is None:
                raise Lost(f"data accepted for byte {nbus - 1}")
            ph.mark(t_ack, "turn-ack" if "turn" in tags else "ack-hold", atn=atn_low)
            self.lim("T_F(device)", t_ack - f7)
            cur = f7
            if "rel" not in tags:
                continue
            t_ar = self.need("chip_atn_e", f7, "the chip's ATN release")
            ph.mark(t_ar, "turn-clk" if "turn" in tags else "idle-release" if "idle" in tags else "talk-hold")
            self.lim("T_R", t_ar - t_ack, sp.TR_MIN, None, "C9")
            atn_low = False
            if "turn" in tags:
                t_cr = self.need("chip_clk_e", f7, "the chip's CLK release of the turnaround")
                self.lim("T_TK", t_cr - t_ar, sp.TTK_MIN, sp.TTK_MAX, "C11")
                ph.mark(t_cr, "listen-wait")
                t_dc = self.need("dev_clk_s", t_cr, "the device's talker acknowledge")
                t_rts = self.need("dev_clk_e", t_dc, "talker ready to send")
                t_from, t_low0 = t_ar, t_ack
                if row["mute"]:
                    t_rfd = self.need("chip_data_e", t_from, "ready for data")
                    ph.mark(t_rfd, "listen-byte")
                    t_e0 = self.need("chip_data_s", t_rfd + 1, "the EOI response")
                    self.lim("T_YE", t_e0 - t_rfd, sp.TYE_MIN, None, "C14")
                    t_e1 = self.need("chip_data_e", t_e0, "the end of the EOI response")
                    self.lim("T_EI", t_e1 - t_e0, sp.TEI_MIN, None, "C14")
                    ph.mark(t_e1, "bus-free")
                    cur, t_ack = t_e1, None
                    continue
                for j, want in enumerate(row["say"]):
                    last = j == len(row["say"]) - 1
                    t_rfd = self.need("chip_data_e", t_from, "ready for data (the chip's DATA release)")
                    ph.mark(t_rfd, "listen-byte")
                    if t_rfd < t_rts:
                        self.ft.append(f"C13/C17: the chip releases DATA at {t_rfd} ns, before talker ready to send "
                                       f"at {t_rts} ns")
                    if j == 0:
                        hi = [x for x in e["data_r"] if t_low0 < x < t_rfd]
                        if hi:
                            self.ft.append(f"C11: DATA is high at {hi[0]} ns, between the data accepted of the last "
                                           f"byte under ATN and ready for data")
                    t_c0 = self.need("dev_clk_s", t_rfd, "the talker's CLK pull")
                    acks = [x for x in e["chip_data_s"] if t_rfd < x <= t_c0]
                    if last:
                        if not acks:
                            self.ft.append(f"X3: no EOI response before the last byte ({t_c0 - t_rfd} ns of CLK high)")
                            q = t_rfd
                        else:
                            self.lim("T_YE", acks[0] - t_rfd, sp.TYE_MIN, None, "C14")
                            t_e1 = self.need("chip_data_e", acks[0], "the end of the EOI response")
                            self.lim("T_EI", t_e1 - acks[0], sp.TEI_MIN, None, "C14")
                            q = t_e1
                    else:
                        if acks:
                            self.ft.append(f"X3: the chip pulls DATA at {acks[0]} ns, {acks[0] - t_rfd} ns after ready "
                                           f"for data, before a byte that has no EOI")
                        q = t_rfd
                    val, f7 = self.bits("dev_", t_c0, q)
                    if val != want:
                        self.fb.append(f"byte {nbus} on the line: 0x{val:02X} at the CLK rises, the device sends "
                                       f"0x{want:02X}")
                    nbus += 1
                    t_ack = self.need("chip_data_s", f7, "data accepted (the chip's DATA pull)")
                    ph.mark(t_ack, "listen-ack")
                    self.lim("T_F", t_ack - f7, None, sp.TF_MAX, "C16")
                    t_from = t_ack
                    if last:
                        t_rel = self.need("chip_data_e", t_ack, "the chip's DATA release after the EOI byte")
                        self.lim("T_FR", t_rel - t_ack, sp.TFR_MIN, None, "C17")
                        ph.mark(t_rel, "bus-free")
                        cur = t_rel
                    else:
                        t_rts = self.need("dev_clk_e", t_ack, "talker ready to send")
                t_ack = None
            elif "idle" in tags:
                # C10 (r2): the idle instant: the first time at or after the ATN release at which the chip pulls
                # none of the three lines; what it pulls afterwards is the next byte's
                t_next = cu.first_gt(e["chip_atn_s"], t_ar)
                t_id = t_ar if cu.at(self.any, t_ar) == 0 else cu.first_gt(e["idle_s"], t_ar)
                if t_id is None or (t_next is not None and t_id > t_next):
                    self.ft.append(f"C10: the chip does not release all three lines between its ATN release at {t_ar} "
                                   f"ns and " + (f"its next ATN pull at {t_next} ns" if t_next is not None else
                                                 "the end of the run") + " (no idle instant)")
                    self.idle.append(None)
                    cur, t_ack = t_ar, None
                else:
                    self.lim("T_idle", t_id - t_ack, None, sp.IDLE_MAX, "C10")
                    self.idle.append(t_id)
                    ph.mark(t_id, "bus-free")
                    cur, t_ack = t_id, None
        # r3: the phase after the row's last byte: "end" (everything released) after an idle instant or the end of
        # the listener role with nothing left to send; "tail" where the row's last byte leaves a role open
        if ph.m[-1][1] == "bus-free":
            ph.m[-1] = (ph.m[-1][0], "end", {})
        else:
            ph.mark(ph.last(), "tail")


def perm_findings(v, marks):
    """r3 §3.11: the drive-permission check over the three lines and the whole run -> {column: findings}"""
    return dp.check({n: v["chip_" + n] for n in PADS}, v["end"], marks.phases(v["end"]), sp.PERM, sp.PERM_NAMES)


def ok_findings(result, exp, plan, idle):
    """r3, C10 "... the idle instant; then push the record `ok`": the record of an IDLE byte is not in the RX FIFO
    before that byte's idle instant. What the judge can see is the pop frame that took the record (result.json
    poplog: the cycle of each frame's CS_n fall and the words it took). A frame had ended when the next one began,
    and the frame that ended the bench's pop loop had ended at s_r + info.end_cycle: where that time is before the
    idle instant, the record was pushed too early. Only for a stream that is the row's (else rx is red already);
    a result without a pop log (the synthetic runs of the offline tests) has nothing to check. -> findings (tim)"""
    log, s_r = result.get("poplog"), result.get("s_r")
    fmt = plan.get("rx_format")
    if not log or not isinstance(s_r, int) or sp.check_rx_format(fmt):
        return []
    want = sp.rx_expect(exp, fmt)
    got, bad = sp.rx_items(list(result.get("pops") or []), fmt)
    if bad or got[:len(want)] != want:
        return []
    ec = (result.get("info") or {}).get("end_cycle")
    f, n, k, j = [], 0, 0, 0
    for i, it in enumerate(want):
        while k < len(log) and n + log[k][2] <= i:
            n += log[k][2]
            k += 1
        if it != ("mark", sp.MARK_OK):
            continue
        t_id = idle[j] if j < len(idle) else None
        j += 1
        if t_id is None or k >= len(log):
            continue
        ends = [log[k + 1][0]] if k + 1 < len(log) else []
        if isinstance(ec, int) and log[k][0] <= s_r + ec and (not ends or s_r + ec < ends[0]):
            ends.append(s_r + ec)
        if ends and min(ends) * cu.CLK_NS < t_id:
            f.append(f"C10: the record `ok` of IDLE byte {j} was popped by a frame that had ended {min(ends) * cu.CLK_NS}"
                     f" ns after edge 0, before the idle instant at {t_id} ns (the chip still pulled a line): the "
                     f"record is pushed after the idle instant")
    return f


def drv_findings(pw, v, exp):
    f = []
    for n in PADS:
        hi = cu.edges(v["high_" + n], 1) + ([0] if v["high_" + n][0][1] else [])
        if hi:
            f.append(f"X1: the chip drives {n.upper()} high at {min(hi)} ns (open collector)")
        if v["chip_" + n][-1][1]:
            f.append(f"the chip still pulls {n.upper()} at the end of the run")
    n = len(cu.edges(v["chip_atn"], 1))
    if n != exp["groups"]:
        f.append(f"the chip pulls ATN {n} times, the row has {exp['groups']} ATN groups")
    f += cu.quiet_findings(pw, [0, 1, 2, 3, 7])
    return f


def where(v, result, exp):
    """r2: for a row that is not finished at its budget: where the bus stood when the run was cut"""
    end, lv, last = v["end"], [], None
    for n in PADS:
        c, d = cu.at(v["chip_" + n], end), cu.at(v["dev_" + n], end)
        who = "both pull" if c and d else "the chip pulls" if c else "the device pulls"
        lv.append(f"{n.upper()} " + (f"low ({who})" if c or d else "high"))
        for key, name in (("chip_", "chip"), ("dev_", "device")):
            ch = v[key + n]
            if len(ch) > 1 and (last is None or ch[-1][0] > last[0]):
                last = (ch[-1][0], f"{n.upper()} {'pulled' if ch[-1][1] else 'released'} by the {name} at {ch[-1][0]} ns")
    peer = result.get("peer") or {}
    return (f"; when the run was cut ({end} ns): {', '.join(lv)}; "
            + (f"the last change: {last[1]}" if last else "no change on the three lines")
            + f"; the device has received {len(peer.get('recv') or [])} of {len(exp['recv'])} bytes and sent "
              f"{len(peer.get('sent') or [])} of {len(exp['sent'])}")


def dev_levels(result):
    lv = {n: [(0, 1)] for n in PADS}
    for t, src, ln, val in result.get("drives") or []:
        if src == "peer":
            lv[ln].append((t, 0 if val else 1))
    return {n: cu.norm(c) for n, c in lv.items()}


def rc_findings(pw, result):
    f = cu.run_findings(result) + list(result.get("anchor") or [])
    lv = dev_levels(result)
    for n, j in PADS.items():
        a, b = lv[n], cu.norm(pw.changes(f"uio_in_{j}"))
        if a != b:
            k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            f.append(f"the device model's record of {n.upper()} differs from the outer level of the dump at change "
                     f"{k}: record {a[k] if k < len(a) else None}, dump {b[k] if k < len(b) else None}")
    return f


def bytes_findings(result, exp):
    f = []
    peer = result.get("peer") or {}
    for key, what in (("recv", "received"), ("sent", "sent")):
        got = [tuple(int(y) for y in x) for x in peer.get(key) or []]
        want = [tuple(int(y) for y in x) for x in exp[key]]
        if got != want:
            k = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
            f.append(f"the device {what} {len(got)} bytes, the row has {len(want)}; byte {k}: device "
                     f"{got[k] if k < len(got) else None}, row {want[k] if k < len(want) else None} "
                     f"(value, {'ATN, ' if key == 'recv' else ''}EOI)")
    return f


def rx_findings(result, exp, plan):
    fmt = plan.get("rx_format")
    f = sp.check_rx_format(fmt) + (sp.check_tx_format(plan.get("tx_format")) if "tx_format" in plan else [])
    if f:
        return f
    got, f = sp.rx_items(list(result.get("pops") or []), fmt)
    if f:
        return f
    want = sp.rx_expect(exp, fmt)
    if got != want:
        k = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
        def show(lst):
            return f"{lst[k][0]} 0x{lst[k][1]:02X}" if k < len(lst) else "nothing"
        f.append(f"RX record {k}: expected {show(want)}, popped {show(got)} ({len(got)} records, {len(want)} expected)")
    return f


# ---------------------------------------------------------------- third party
def sig_expect(exp):
    return [("%02X" % b, sp.gpib_label(b, atn), "EOI" if eoi else " ") for b, atn, eoi in exp["bus"]]


def sig_parse(lines):
    texts = []
    for line in lines:
        m = LINE.fullmatch(line.rstrip("\n"))
        if not m:
            m = LINE.fullmatch(line.strip())
            if not m:
                raise RuntimeError(f"unexpected sigrok line: {line!r}")
        texts.append(m.group(3) if m.group(3) not in (None, "") else " ")
    if len(texts) % 3:
        raise RuntimeError(f"sigrok iec gave {len(texts)} texts (3 per byte expected)")
    return [tuple(texts[i:i + 3]) for i in range(0, len(texts), 3)]


def sig_run(v, d, runner=None):
    runner = runner or (lambda p: cu.sigrok_lines(p, PD, ANN))
    p = os.path.join(d, "sig-iec.vcd")
    with open(p, "w") as f:
        f.write(cu.vcd_text({n: v[n] for n in PADS}, v["end"]))
    try:
        return sig_parse(runner(p))
    finally:
        os.remove(p)


def sig_findings(got, exp):
    want = sig_expect(exp)
    got = [tuple(x) for x in got]
    if got == want:
        return []
    k = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
    return [f"sigrok iec byte {k}: expected {want[k] if k < len(want) else 'nothing'}, decoded "
            f"{got[k] if k < len(got) else 'nothing'} ({len(got)} bytes, {len(want)} expected; value, label, EOI)"]


# ---------------------------------------------------------------- the judge
def judge(pw, row, result, plan, sig):
    """sig: the decoded bytes, or a callable (view) -> bytes, or None (not run)"""
    exp = sp.expect(row)
    v = view(pw)
    cols = {c: [] for c in COLS}
    cols["rc"] = rc_findings(pw, result)
    w = Walk(v, row, exp)
    ft, fb, m = w.run()
    pf = perm_findings(v, w.ph)
    cols["tim"] = ft + pf.get("tim", []) + ok_findings(result, exp, plan, w.idle)
    cols["bytes"] = bytes_findings(result, exp) + fb
    cols["drv"] = drv_findings(pw, v, exp) + pf.get("drv", [])
    cols["rx"] = rx_findings(result, exp, plan)
    if result.get("over_budget"):
        cols["rx"].append(f"not finished inside the row's budget ({result.get('budget')} cycles after START)"
                          + where(v, result, exp))
    cols["hyg"] = cu.hyg_findings(result, plan)
    info = {"times_ns": {k: x for k, x in sorted(m.items())}, "bus_bytes": len(exp["bus"]), "rate": row["rate"],
            "phases": [[a, b, n] for a, b, n, _ in w.ph.phases(v["end"])]}
    if callable(sig):
        try:
            sig = sig(v)
        except Exception as e:  # noqa: BLE001 - a decoder that cannot run is a FAIL of its column
            cols["sig"] = [f"sigrok iec did not run: {type(e).__name__}: {str(e)[:300]}"]
            sig = None
    if sig is not None:
        cols["sig"] = sig_findings(sig, exp)
        info["sig_bytes"] = len(sig)
    return cu.cols_out(cols, COLS), info


def hostcal_view(pw, result):
    """the peer calibration (PROFILE §4): the reference controller's recorded pulls in the chip's place"""
    ch = {n: pw.changes(n) for n in pw.names()}
    pull = {n: [(0, 0)] for n in PADS}
    for t, src, ln, val in result.get("drives") or []:
        if src == "ref":
            pull[ln].append((t, 1 if val else 0))
    lv = dev_levels(result)
    for n, j in PADS.items():
        ch[f"uio_oe_{j}"], ch[f"uio_out_{j}"], ch[f"uio_in_{j}"] = cu.norm(pull[n]), [(0, 0)], lv[n]
    res2 = dict(result)
    res2["chip_pops"] = list(result.get("pops") or [])
    res2["pops"] = list((result.get("ref") or {}).get("words") or [])
    res2["anchor"] = cu.anchor_findings(pw, result.get("drives") or [], {n: ("od", j, 1) for n, j in PADS.items()})
    if (result.get("ref") or {}).get("done") is not True:
        res2["anchor"].append("the reference controller did not end")
    return vcd1.Wave(ch, pw.end_time), res2, {"plan": "hostcal", "rx_format": sp.REF_RX, "tx_format": sp.REF_TX}


def main_findings(d, row, result, plan, end_ns, hostcal):
    """what the run directory adds to judge(), for a run with a chip -> findings of column hyg: a limit-rate plan
    has the nominal plan's program (§1.2); the quiet time after the end record and the fixed plan values (§1.4)"""
    if hostcal:
        return []
    f = []
    if row["rate"] != "nom":
        pn = os.path.join(d, "plan-nominal.json")
        f += cu.same_program(plan, json.load(open(pn)) if os.path.exists(pn) else None)
    return f + cu.tail_findings(result, plan, end_ns)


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
            same = main_findings(d, row, result, plan, pw.end_time, a.hostcal)
            if a.hostcal:
                pw, result, plan = hostcal_view(pw, result)
            vv = view(pw)
            with open(os.path.join(d, "judge.vcd"), "w") as f:
                f.write(cu.vcd_text({n: vv[n] for n in ("atn", "clk", "data", "chip_atn", "chip_clk", "chip_data")},
                                    vv["end"]))

            def sig(v):
                got = sig_run(v, d)
                cu.write_json(os.path.join(d, "sigrok.json"), got)
                return got
            cols, info = judge(pw, row, result, plan, None if a.no_sigrok else sig)
            if a.no_sigrok:
                cols["sig"] = ("FAIL", ["sigrok not run (--no-sigrok)"])
            if same:
                cols["hyg"] = ("FAIL", list(cols["hyg"][1]) + same)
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
    tm = info.get("times_ns") or {}
    def mm(k, i):
        return tm[k][i] if k in tm else None
    print(f"GC run={row['key']} proto={PROTO} verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
          f"fails={','.join(fails) or '-'} bytes={info.get('bus_bytes')} ts_min_ns={mm('T_S', 0)} "
          f"tv_min_ns={mm('T_V', 0)} tne_max_ns={mm('T_NE', 1)}" + (" hostcal=1" if a.hostcal else "")
          + (f" first={first[:200]}" if first else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
