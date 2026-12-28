"""W7-A2: the I2C part of a G-C run on the RTL (role 乙; docs/plans/w7-a2/README.md §2, §3). W3: i2ccases.py,
run_i2c.py, peers.I2cSlavePeer, i2cmaster.Table10MasterPeer (all unchanged; their rules carried onto the live bench).

  plan(case, out, edit, tlow_ns, assemble, bursts)   in gc_prep (image): firmware, host configuration (tlow_ns: the
                                                     master's configured tLOW for the v1:214 edge rows), prefill,
                                                     W3's run length relative to START
  bench(dut, plan) -> (peer, padmon)                 in the simulation, before the reset release: open-drain pads
                                                     uio[2] SCL, uio[3] SDA (tb_host pad_mode 2), the live peer
  host(run, dut, peer)                               the host thread: load, START, W3's reactive hosts (W-14 resync,
                                                     W-19 late replies), the run's end
  judge(plan, res, pw, view, rd, case, cols)         run_i2c.run_case's judge calls on the RTL views
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("HOST_REPO", os.path.abspath(os.path.join(HERE, "..", "..", "..", "..")))
for _d in ("fw/host", "test/host", "test/proto_model", "test/judges"):
    _p = os.path.join(REPO, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _ic():
    import i2ccases as ic
    return ic


# ---------------------------------------------------------------- plan (image, outside the simulation)
def plan(case, out, edit, tlow_ns, assemble, bursts):
    ic = _ic()
    import run_i2c
    import words as hw
    b, words = assemble("i2c", case.role, out, edit)
    recs, tr, y = ic.host_config(case, b)
    configured = ic.DESIGN[case.mode][0] if case.role == "master" else ic.TABLE10_LOW[case.mode]
    if tlow_ns:
        # v1:214 edge rows: tLOW set to tlow_ns, tHIGH to (design tLOW + design tHIGH) - tlow_ns, so the SCL period
        # stays the design's and only tLOW moves across the Table 10 minimum (ic.master_nco's formulas)
        if case.role != "master":
            raise ValueError("--tlow-ns is for master cases")
        dl, dh = ic.DESIGN[case.mode]
        thigh = dl + dh - tlow_ns
        f = 1e9 / case.clk
        per = round(256 * f * tlow_ns * 1e-9 / 3)
        hh = round(256 * (f * thigh * 1e-9 - 4))
        new = {"NCO_PER_L": per & 0xFFFF, "NCO_PER_H": per >> 16, "NCO_H_L": hh & 0xFFFF, "NCO_H_H": hh >> 16}
        recs = [(n, a, new.get(n, v)) for n, a, v in recs]
        configured = tlow_ns
    if case.role == "master":
        lines, s_m, _ = run_i2c.master_setup(case, b)
        pl = case.plan
        if "steps" in pl:
            pre = list(pl["steps"][0]["cmds"])
        else:
            pre = list(pl["cmds"])
            if case.mut.get("sr_as_stop") and case.cid == "W-13":
                pre[1] |= ic.F_STOP
            if case.mut.get("rd_stop") and case.cid == "W-13b":
                pre[2] |= ic.F_STOP
        regs = [[2, tr]]
    else:
        lines, s_m, _ = run_i2c.slave_setup(case, b)
        pre = [hw.i2c_s_reply(x) for x in case.plan["tx"]]
        regs = [[2, tr], [1, y]]
    end_m = int([l for l in lines if l.startswith("run ")][0].split()[1])
    p = case.plan.get("peer", {})
    q = ic.tr_timeout(case.clk) * 2 ** ic.K_T
    w16 = case.plan.get("w16")
    stretch = {str(k): v for k, v in (p.get("stretch") or {}).items()}
    w16_after = None
    if w16 == "lt25ms":
        stretch = {"9": 24_000_000}
    elif w16 == "ge35ms":
        stretch = {"9": 35_500_000}
    elif w16 in ("q-2", "q+2"):
        w16_after = (q - 64 if w16 == "q-2" else q + 64) * case.clk     # run_i2c.w16_stretch, from the chip's release
    steps = case.plan.get("steps")
    return {"words": words, "cfg_bursts": bursts(recs), "recs": recs, "wrap": list(b["wrap"]),
            "chip_cfg": [[0x03, [ic.OSEL_UIO_A]]], "regs": regs, "prefill": pre, "s_m": s_m, "end_rel": end_m - s_m,
            "bound": end_m - s_m + 400000, "role": case.role, "mode": case.mode, "configured_tlow_ns": configured,
            "tr": tr, "peer": {"ack3": p.get("ack3"), "read_data": p.get("read_data", []), "stretch": stretch,
                               "hd_ns": p.get("hd_ns", 300), "w16_after_ns": w16_after},
            "steps": steps if case.role == "master" else None,
            "t10_steps": steps if case.role == "slave" else None, "late_tx": case.plan.get("late_tx", []),
            "run_len12": run_i2c.run_length(case, 12), "run_len6": run_i2c.run_length(case, 6)}


# ---------------------------------------------------------------- the live slave peer (chip = master)
class I2cSlaveLive:
    """peers.I2cSlavePeer's rules, evaluated live on the bus (the chip's pull-downs from uio_oe/uio_out and the
    peer's own pulls; the peer releases or pulls through tb_host.i2c_scl_o / i2c_sda_o). Every evaluation runs in
    the ReadWrite phase of its time step, after the chip's clock-edge updates, so a chip change and a peer action at
    the same time are one bus step, as in the W3 peer. Times in ps (absolute); peer actions hd_ns after an SCL fall.
    w16_after_ns (W-16 q-2 / q+2): at fall 9 the peer pulls SCL and releases it w16_after_ns after the chip's own
    SCL release (run_i2c.w16_stretch: delta measured from the chip, here live)."""

    T_SU_STRETCH = {"Sm": 1250, "Fm": 400}

    def __init__(self, dut, scl_j, sda_j, mode, address, ack3=None, read_data=(), stretch=None, hd_ns=300,
                 w16_after_ns=None):
        self.dut, self.scl_j, self.sda_j, self.mode, self.address = dut, scl_j, sda_j, mode, address
        self.ack = (lambda n: n != 3) if ack3 is False else (lambda n: True)
        self.read_data = bytes(read_data)
        self.stretch = {int(k): v for k, v in (stretch or {}).items()}
        self.hd_ps = hd_ns * 1000
        for c, ns in self.stretch.items():
            if ns - hd_ns < self.T_SU_STRETCH[mode]:
                raise ValueError(f"stretch of clock {c}: {ns} ns leaves too little data setup")
        self.w16_after_ps = None if w16_after_ns is None else w16_after_ns * 1000
        self.w16 = {"state": None}
        self.tokens, self.received, self.errors = [], [], []
        self.p = {"scl": 0, "sda": 0}
        self.pend = []
        self.st = {"state": "idle", "bits": [], "clock": -1, "rw": 0, "byte_n": 0, "match": False, "acking": False,
                   "rd_bit": 0, "rd_byte": 0, "phase": "data"}
        self.bus_prev = (1, 1)

    def report(self):
        return {"tokens": self.tokens[:80], "received": self.received, "errors": self.errors[:10],
                "w16": {k: v for k, v in self.w16.items()}}

    def _chip_pull(self, j):
        oe, out = str(self.dut.uio_oe.value)[7 - j], str(self.dut.uio_out.value)[7 - j]
        if oe not in "01" or (oe == "1" and out not in "01"):
            self.errors.append(f"chip drive of uio[{j}] is X/Z (oe {oe}, out {out})")
            return 0
        return 1 if oe == "1" and out == "0" else 0

    def _set_pull(self, line, v):
        if self.p[line] != v:
            self.p[line] = v
            (self.dut.i2c_scl_o if line == "scl" else self.dut.i2c_sda_o).value = 1 - v

    def _schedule(self, t, line, v):
        self.pend.append((t, line, v))

    def _put_bit(self, t_fall):
        st = self.st
        byte = self.read_data[st["rd_byte"]] if st["rd_byte"] < len(self.read_data) else 0xFF
        bit = (byte >> (7 - st["rd_bit"])) & 1
        self._schedule(t_fall + self.hd_ps, "sda", 0 if bit else 1)

    def step(self, t):
        st = self.st
        due = sorted([a for a in self.pend if a[0] <= t], key=lambda a: a[1])
        for a in due:
            self._set_pull(a[1], a[2])
        self.pend = [a for a in self.pend if a[0] > t]
        cs, cd = self._chip_pull(self.scl_j), self._chip_pull(self.sda_j)
        if self.w16["state"] == "held" and cs == 0:              # the chip released SCL while the peer holds it
            self.w16.update(state="scheduled", chip_release_ps=t, release_ps=t + self.w16_after_ps)
            self._schedule(t + self.w16_after_ps, "scl", 0)
        bus = (0 if cs or self.p["scl"] else 1, 0 if cd or self.p["sda"] else 1)
        scl_b, sda_b = bus
        scl_p, sda_p = self.bus_prev
        if sda_b != sda_p and scl_b == 1 and scl_p == 1:
            if sda_b == 0:
                self.tokens.append("Sr" if st["state"] != "idle" else "S")
                st.update(state="addr", bits=[], clock=-1, byte_n=0, match=False, phase="data")
            else:
                self.tokens.append("P")
                st.update(state="idle", bits=[])
            self.pend = [a for a in self.pend if a[1] != "sda"]
        if scl_b == 1 and scl_p == 0 and st["state"] != "idle":
            if st["phase"] == "data" and st["state"] in ("addr", "write"):
                st["bits"].append(sda_b)
            elif st["phase"] == "ack" and st["state"] == "read":
                st["master_ack"] = sda_b
                self.tokens.append("A" if sda_b == 0 else "N")
        if scl_b == 0 and scl_p == 1 and st["state"] != "idle":
            st["clock"] += 1
            c = st["clock"]
            if c in self.stretch:
                self._set_pull("scl", 1)
                self._schedule(t + self.stretch[c] * 1000, "scl", 0)
            elif c == 9 and self.w16_after_ps is not None and self.w16["state"] is None:
                self._set_pull("scl", 1)
                self.w16.update(state="held", fall9_ps=t)
            if st["phase"] == "data" and st["state"] in ("addr", "write") and len(st["bits"]) == 8:
                byte = int("".join(map(str, st["bits"])), 2)
                if st["state"] == "addr":
                    st["rw"] = byte & 1
                    st["match"] = (byte >> 1) == self.address
                    self.tokens.append(("AR:" if st["rw"] else "AW:") + f"{byte >> 1:02X}")
                else:
                    self.received.append(byte)
                    self.tokens.append(f"DW:{byte:02X}")
                ack = st["match"] and self.ack(st["byte_n"])
                if ack:
                    self._schedule(t + self.hd_ps, "sda", 1)
                self.tokens.append("A" if ack else "N")
                st.update(phase="ack", acking=ack, bits=[])
            elif st["phase"] == "ack" and st["state"] in ("addr", "write"):
                acked = st["acking"]
                st["byte_n"] += 1
                if acked and st["state"] == "addr" and st["rw"] == 1:
                    st.update(state="read", phase="data", rd_bit=0, rd_byte=0)
                    self._put_bit(t)
                else:
                    self._schedule(t + self.hd_ps, "sda", 0)
                    st.update(state="write" if acked else "nack", phase="data", bits=[])
            elif st["state"] == "read" and st["phase"] == "data":
                st["rd_bit"] += 1
                if st["rd_bit"] == 8:
                    byte = self.read_data[st["rd_byte"]] if st["rd_byte"] < len(self.read_data) else 0xFF
                    self.tokens.append(f"DR:{byte:02X}")
                    self._schedule(t + self.hd_ps, "sda", 0)
                    st["phase"] = "ack"
                else:
                    self._put_bit(t)
            elif st["state"] == "read" and st["phase"] == "ack":
                st["rd_byte"] += 1
                st["byte_n"] += 1
                if st.get("master_ack", 1) == 0:
                    st.update(phase="data", rd_bit=0)
                    self._put_bit(t)
                else:
                    st.update(state="nack", phase="data")
        self.bus_prev = bus

    async def run(self):
        from cocotb.triggers import Edge, First, ReadWrite
        from hostdrv import now_ps, timer_ps
        d = self.dut
        d.i2c_scl_o.value = 1
        d.i2c_sda_o.value = 1
        while True:
            trig = [Edge(d.uio_oe), Edge(d.uio_out)]
            if self.pend:
                trig.append(timer_ps(max(1, min(a[0] for a in self.pend) - now_ps())))
            await First(*trig)
            await ReadWrite()
            self.step(now_ps())


# ---------------------------------------------------------------- bench and host (simulation)
async def _mon_from_edge0(dut, mon, origin):
    """the pad monitor from edge 0 on (the first rising edge at which the Origin has seen rs_sync released), as the
    adapter reads nothing before edge 0 and W7-A1 starts its monitor after bring-up. Run w7a2-smoke2 started it at
    time 0 and every I2C row was red with od on X at t = 0 ps only (README §7)"""
    from cocotb.triggers import RisingEdge
    from hostdrv import now_ps
    while origin.t_ps is None:
        await RisingEdge(dut.clk)
    await mon.run(now_ps)


def bench(dut, plan, origin):
    import cocotb
    import padmon
    ic = _ic()
    dut.pad_mode.value = 2
    dut.od_mask.value = (1 << ic.SCL_J) | (1 << ic.SDA_J)
    dut.i2c_scl_o.value = 1
    dut.i2c_sda_o.value = 1
    mon = padmon.PadMonitor(dut, (1 << ic.SCL_J) | (1 << ic.SDA_J), 0, "i2c")
    cocotb.start_soon(_mon_from_edge0(dut, mon, origin))
    if plan["role"] == "master":
        pp = plan["peer"]
        peer = I2cSlaveLive(dut, ic.SCL_J, ic.SDA_J, plan["mode"], ic.ADDR, ack3=pp["ack3"], read_data=pp["read_data"],
                            stretch=pp["stretch"], hd_ns=pp["hd_ns"], w16_after_ns=pp["w16_after_ns"])
        cocotb.start_soon(peer.run())
    else:
        peer = T10(dut, plan["mode"])
    return peer, mon


class T10:
    """Table10I2cMaster (probe/judges/i2c-defect/table10_master.py, unchanged) on the bench's bus: reads tb_host.i2c_scl
    / i2c_sda, drives i2c_scl_o / i2c_sda_o (the W3 Table10MasterPeer's job, here live)"""

    def __init__(self, dut, mode):
        self.dut, self.mode = dut, mode
        self.read, self.done, self.task, self.err = [], False, None, None

    def report(self):
        return {"read": self.read, "done": self.done, "error": self.err}

    async def steps(self, origin_ps, start_ps, steps):
        from table10_master import Table10I2cMaster
        from hostdrv import now_ps, timer_ps
        m = Table10I2cMaster(self.dut.i2c_sda, self.dut.i2c_sda_o, self.dut.i2c_scl, self.dut.i2c_scl_o, self.mode)
        dt = origin_ps + start_ps - now_ps()
        if dt > 0:
            await timer_ps(dt)
        try:
            for s in steps:
                if s["op"] == "write":
                    await m.write(s["addr"], bytes(s["data"]))
                elif s["op"] == "read":
                    self.read.append(list(await m.read(s["addr"], s["n"])))
                elif s["op"] == "stop":
                    await m.send_stop()
                elif s["op"] == "idle":
                    from cocotb.triggers import Timer
                    await Timer(s["ns"], "ns")
                else:
                    raise ValueError(f"step {s}")
            self.done = True
        except Exception as e:  # noqa: BLE001 - recorded (W3: the master's own verdicts are only recorded)
            self.err = f"{type(e).__name__}: {e}"
        return True


def host(run, dut, peer):
    import gcrtl
    ic = _ic()
    p = run.plan
    s_r = run.load(p["prefill"])
    shift = s_r - p["s_m"]
    clk = run.clk
    info = {"shift_cycles": shift, "host": []}
    last_op = s_r
    if p["role"] == "slave":
        start_ps = (s_r + 60) * clk * 1000                    # W3: the master starts 60 cycles after START
        run.h.s_run(gcrtl.start_task, peer.steps(run.o.t_ps, start_ps, p["t10_steps"]))
        late = math.ceil(20000 / clk)
        for k, b in enumerate(p["late_tx"]):                 # W-19: each reply 20 us after its marker (plan_w19)
            deadline = s_r + p["end_rel"] - late - 10
            seen = None
            for _ in range(20000):
                rx, _ = run.counts()
                if rx >= k + 1:
                    seen = run.now_cycle()
                    break
                if run.now_cycle() > deadline:
                    break
            if seen is None:
                info["host"].append(f"reply {k}: marker {k + 1} not seen by cycle {deadline}")
                break
            run.wait_cycle(seen + late)
            if run.push([ic.hw.i2c_s_reply(b)]) != 1:
                raise gcrtl.GcError(f"reply {k} not accepted")
            info["host"].append(f"reply {k}: marker seen by cycle {seen}, pushed from {seen + late}")
            last_op = run.now_cycle()
    elif p["steps"]:                                          # W-14, W-14c (plan_w14)
        for k, s in enumerate(p["steps"]):
            if k > 0:
                left = list(s["cmds"])
                for _ in range(200):
                    if not left:
                        break
                    left = left[run.push(left):]
                if left:
                    raise gcrtl.GcError(f"step {k}: {len(left)} commands not accepted")
            need = len(s["rx"])
            deadline = run.now_cycle() + p["run_len6"]
            got = False
            for _ in range(20000):
                rx, _ = run.counts()
                if rx >= need:
                    got = True
                    break
                if run.now_cycle() > deadline:
                    break
            n = need if got else rx
            if not got:
                info["host"].append(f"step {k}: RX FIFO did not reach {need} words by cycle {deadline}")
            popped = 0
            for _ in range(8):
                if popped >= n:
                    break
                popped += run.pop(min(8, n - popped))["eff_rx"]
            if s["resync"]:
                if run.push([ic.RESYNC]) != 1:
                    raise gcrtl.GcError("resync word not accepted")
            info["host"].append(f"step {k}: {popped} words popped" + (", resync" if s["resync"] else ""))
            last_op = run.now_cycle()
    end = max(s_r + p["end_rel"], last_op + (p["run_len12"] if p["steps"] else 0))
    run.wait_cycle(end)
    info["end"] = end
    return info


# ---------------------------------------------------------------- judging (run_i2c.run_case's calls)
def judge(plan, res, pw, view, rd, case, cols):
    import gc_judge as gj
    import run_matrix as rm
    import run_i2c
    import pads
    import pm
    import n9
    import views
    import vcd1
    import i2c_timing
    import n6_i2c_sequence as n6
    import n7_i2c_timeout as n7
    import n13_i2c_sda_hold as n13
    ic = _ic()
    clk = case.clk
    jpath = rd / "judge.vcd"
    rm.write_view(view, jpath)
    rx_words = list(res["pops"])
    expect_rx = list(case.plan.get("rx", []))
    seq = list(case.plan.get("seq", []))
    i2c = {"mode": case.mode, "role": case.role, "configured_tlow_ns": plan["configured_tlow_ns"],
           "speed_hz": ic.SPEED[case.mode]}
    if case.plan.get("w16"):
        expect = case.plan["expect"]
        i2c["timeout"] = {"tr": plan["tr"], "k_t": ic.K_T, "c_f": ic.C_F, "expect": expect}
        if expect == "abort":
            seq = ["S", "AW:2A", "A"]
            expect_rx = [ic.w_echo(ic.ADDR << 1), ic.ERR_TMO]
        else:
            seq = ["S", "AW:2A", "A", "DW:55", "A", "DW:AA", "A", "P"]
            expect_rx = [ic.w_echo(ic.ADDR << 1), ic.w_echo(0x55), ic.w_echo(0xAA)]
    i2c["expected_sequence"] = seq
    c = views.cfg(clk, "i2c", open_drain=["i2c_scl", "i2c_sda"], events=gj.events(plan, res), i2c=i2c,
                  rx_words=rx_words)
    (rd / "cfg.json").write_text(views.dump(c))
    info = {}
    pmon = res.get("padmon") or {}
    peer = res.get("peer") or {}
    od = list(pmon.get("errors", [])) + list(peer.get("errors", []))
    cols["od"] = rm.verdict(od[:5])
    cols["fp"] = ("n/a", [])
    try:
        vcd1.validate_view(vcd1.parse_file(str(jpath)), c)
        cols["v1"] = rm.verdict([])
    except vcd1.VcdError as e:
        cols["v1"] = rm.verdict([str(e)])
    cols["c5"] = rm.verdict([f"{p} driven high from cycle {cy}" for p, cy in
                             pads.open_drain_violations(pw, clk, ["uio_2", "uio_3"])][:5])
    cols["c6"] = rm.verdict([f"{p} cycle {cy}: {g} cycles after the previous edge"
                             for p, cy, g in pads.toggle_violations(pw, clk, c["events"], [])][:5])
    cols["n9d"] = rm.verdict(n9.outer_side_findings(pw, view, ic.PINS))
    f8, rec8 = i2c_timing.check(view, case.mode, case.role, i2c["configured_tlow_ns"])
    cols["c8"] = rm.verdict(f8[:8])
    cols["n13"] = rm.verdict(n13.findings(view, c)[:8])
    info["c8_records"] = rec8[:12]
    tsv = run_i2c.sigrok_i2c_tsv(jpath)
    (rd / "sigrok.tsv").write_text(tsv)
    cols["n6"] = rm.verdict(n6.findings(tsv, c)[:8])
    cols["n7"] = rm.verdict(n7.findings(view, c)[:8] if case.plan.get("w16") else [], bool(case.plan.get("w16")))
    cols["rx"] = rm.verdict([] if rx_words == expect_rx else
                            ["RX words " + " ".join(f"{x:03X}" for x in rx_words) + ", expected "
                             + " ".join(f"{x:03X}" for x in expect_rx)])
    info["rx_words"] = [f"0x{x:03X}" for x in rx_words]
    if case.role == "master":
        want = case.plan["peer"].get("received")
        if case.plan.get("w16"):
            want = [0x55, 0xAA] if case.plan["expect"] == "complete" else []
        got = list(peer.get("received", []))
        cols["pr"] = rm.verdict([] if want is None or got == want else [f"peer received {got}, sent {want}"],
                                want is not None)
        cols["n9c"] = rm.verdict(n9.peer_i2c_findings(view, case.mode)[:8])
        info["peer_tokens"] = peer.get("tokens", [])[:40]
        info["w16"] = peer.get("w16")
    else:
        cols["pr"] = rm.verdict([], False)
        cols["n9c"] = rm.verdict([], False)
        info["table10"] = peer
    if case.plan.get("silent_first"):
        sda, scl = view.changes("i2c_sda"), view.changes("i2c_scl")
        stops = [t for (t, v), (_, pv) in zip(sda[1:], sda) if v == 1 and pv == 0 and pm.value_at(scl, t) == 1]
        t_stop = stops[0] if stops else view.end_time
        drv = [t for j in (ic.SCL_J, ic.SDA_J) for t, v in pm.pull_trace(pw, j) if v == 1 and t <= t_stop]
        cols["sil"] = rm.verdict([f"the chip pulls a line at {drv[0]} ns, during the transfer to the other address"]
                                 if drv else [])
    else:
        cols["sil"] = rm.verdict([], False)
    if case.role == "master":
        scl = view.changes("i2c_scl")
        rises = [t for t, v in scl[1:] if v == 1]
        per = [b - a for a, b in zip(rises, rises[1:]) if b - a < 4 * ic.DESIGN[case.mode][0]]
        info["scl_period_ns"] = [min(per), max(per)] if per else None
    return info
