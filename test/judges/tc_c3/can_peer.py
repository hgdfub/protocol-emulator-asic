#!/usr/bin/env python3
"""W11-JUDGE-C3 CAN peers: the receiver the bench runs against the chip's transmit node, and the reference transmitter
of the receiver's own calibration (docs/plans/w11/judge-c3/PROFILE.md 2.7, section 4). cocotb 2.0 coroutines on
test/host/tb_host.v (unchanged), pad_mode 0.

spec_ref: Bosch CAN Specification 2.0 Part A (docs/plans/w11/judge-c3/raw/can20-excerpt.txt): frame L41-L165, ACK
L147-L158 (a receiver that got the frame writes dominant into the ACK SLOT), error flag L181-L194, L298-L308, error
delimiter L203-L206, intermission L229-L233, bit stuffing L261-L268, bit timing L408-L457, L489-L496.

Pad: the bus = uio[0], open drain with a pull-up (od_mask 0x01); the peers pull through peer_pull_r[0] (PadShim,
sources 'rx' and 'ref') and read the wired line tb_host.spi_cs (= uio_in[0], the level the chip sees).

CanRx (PROFILE 2.7): from peer time 0 it takes a falling edge of the bus as a START OF FRAME when the bus was
recessive for cs.IDLE_BITS bit times, receives the frame with can_bus.Rx (the bit timing of PROFILE 2.4) and, if the
frame is valid, pulls as the row says for the frame of that number: ack 0..100 % of the ACK slot, late 30..130 %,
glitch 0..40 %, nak nothing, eflag (with nak) 200..800 %. An invalid frame gets nothing. Patience: cs.PATIENCE_BITS
bit times per frame; when it runs out the row ends (recorded as 'stopped'; the peer is done, rc stays green).
RefTx (bench step hostcal; the chip runs the silent stub): an ideal transmitter written from PROFILE 2.3-2.5: the
row's frames at their push times + 6,400 ns (queued frames 11 bit times after the reference), one ACK sample at
--sp percent of the slot, the error flag at the next bit for 6 bit times, then the first recessive bit, 7 more and
the intermission. It records its pulls and one 'ok' / 'nak' per frame."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import can_bus as cb  # noqa: E402
import can_spec as cs  # noqa: E402

PAD = 0
OD_MASK = 1 << PAD
NEG = -10**18
REF_LAT_NS = 6400


class PadShim:
    """peer_pull_r[j] = OR over the sources' pulls of pad j (1 = pull low); test/judges/tc_c2/ps2_host pattern"""

    def __init__(self, dut):
        self.dut, self.pulls = dut, {}

    def set(self, src, j, pull):
        self.pulls[(src, j)] = 1 if pull else 0
        v = 0
        for (_, jj), p in self.pulls.items():
            v |= p << jj
        self.dut.peer_pull_r.value = v


def _v(sig):
    s = str(sig.value)
    return int(s) if s in ("0", "1") else None


class _Timed:
    origin_ps = None

    def rel_ns(self):
        from hostdrv import now_ps
        return (now_ps() - self.origin_ps) // 1000

    async def until(self, t):
        from cocotb.triggers import Timer
        dt = t - self.rel_ns()
        if dt > 0:
            await Timer(dt, "ns")

    async def start(self, origin_ps, start_ps):
        from hostdrv import now_ps, timer_ps
        self.origin_ps = origin_ps
        dt = origin_ps + start_ps - now_ps()
        if dt > 0:
            await timer_ps(dt)
        return self.rel_ns()


class CanRx(_Timed):
    def __init__(self, dut, shim, row):
        self.dut, self.shim, self.row = dut, shim, row
        self.bus = dut.spi_cs
        self.bit, self.tq = row["bit"], row["tq"]
        self.frames, self.pulls = [], []
        self.own = 0
        self.rise_ps = None            # absolute time of the bus's last rise
        self.done, self.err, self.stopped, self.t_peer0 = False, None, None, None

    async def monitor(self):
        """from the start of the test: the time of every rise of the bus (for the bus-idle rule)"""
        from cocotb.triggers import RisingEdge
        from hostdrv import now_ps
        while True:
            await RisingEdge(self.bus)
            self.rise_ps = now_ps()

    def rise_rel(self):
        return NEG if self.rise_ps is None else (self.rise_ps - self.origin_ps) // 1000

    async def pull(self, t0, t1, what):
        from cocotb.triggers import Timer
        await self.until(t0)
        self.own += 1
        self.shim.set("rx", PAD, True)
        a = self.rel_ns()
        await Timer(t1 - a, "ns")
        self.own -= 1
        if self.own == 0:
            self.shim.set("rx", PAD, False)
        self.pulls.append([a, self.rel_ns(), what])

    async def receiver(self):
        import cocotb
        from cocotb.triggers import FallingEdge, First, ReadOnly, Timer
        bit = self.bit
        try:
            while True:
                await FallingEdge(self.bus)
                e = self.rel_ns()
                if e - self.rise_rel() < cs.IDLE_BITS * bit:
                    continue
                k = len(self.frames)
                rx = cb.Rx(bit, self.tq, e)
                rec = {"k": k, "t_sof": e}
                self.frames.append(rec)
                while rx.state not in ("done", "error"):
                    dt = rx.t_sample() - self.rel_ns()
                    fell = False
                    if dt > 0:
                        r = await First(FallingEdge(self.bus), Timer(dt, "ns"))
                        fell = not isinstance(r, Timer)
                    if fell and self.rel_ns() < rx.t_sample():
                        if self.own == 0:
                            rx.fall(self.rel_ns())
                        continue
                    await ReadOnly()
                    v = _v(self.bus)
                    if v is None:
                        raise RuntimeError(f"the bus is not 0 or 1 at {self.rel_ns()} ns")
                    rx.sample(v)
                why = rx.why_invalid()
                rec.update({"text": rx.text(), "valid": why is None, "why": why, "action": None,
                            "slot": rx.slot() if rx.state == "done" else None})
                if why is None:
                    opt = self.row["frames"][k] if k < len(self.row["frames"]) else {"ack": "ack", "eflag": False}
                    s = rx.slot()
                    rec["action"] = opt["ack"] + (":eflag" if opt["eflag"] else "")
                    p = cs.ACK_PULL[opt["ack"]]
                    if p:
                        cocotb.start_soon(self.pull(s + p[0] * bit // 100, s + p[1] * bit // 100, f"frame {k} {opt['ack']}"))
                    if opt["eflag"]:
                        cocotb.start_soon(self.pull(s + cs.EFLAG_PULL[0] * bit // 100, s + cs.EFLAG_PULL[1] * bit // 100,
                                                    f"frame {k} eflag"))
        except Exception as e:  # noqa: BLE001 - recorded; rc of the judge reads it
            import traceback
            self.err = f"{type(e).__name__}: {e} | {traceback.format_exc()[-600:]}"

    async def run(self, origin_ps, start_ps):
        import cocotb
        from cocotb.triggers import Timer
        try:
            self.t_peer0 = await self.start(origin_ps, start_ps)
            cocotb.start_soon(self.receiver())
            exp = cs.expect(self.row)["frames"]
            push, bit = cs.push_bits(self.row), self.bit
            prev_end = self.t_peer0
            for k, e in enumerate(exp):
                deadline = (prev_end if e["q"] else self.t_peer0 + push[k] * bit) + cs.PATIENCE_BITS * bit
                while len(self.frames) <= k and self.rel_ns() < deadline and not self.err:
                    await Timer(bit, "ns")
                if len(self.frames) <= k:
                    self.stopped = f"frame {k}: no START OF FRAME within {cs.PATIENCE_BITS} bit times"
                    break
                limit = self.rel_ns() + (len(e["wire"]) + 2 * cs.PATIENCE_BITS) * bit
                while not self.err:
                    if len(self.frames) > k + 1:
                        break
                    if ("valid" in self.frames[k] and _v(self.bus) == 1 and self.own == 0
                            and self.rel_ns() - self.rise_rel() >= 11 * bit):
                        break
                    if self.rel_ns() > limit:
                        self.stopped = f"frame {k}: the bus did not go idle"
                        break
                    await Timer(bit, "ns")
                if self.stopped or self.err:
                    break
                prev_end = self.rel_ns()
            self.done = self.err is None
        except Exception as e:  # noqa: BLE001 - recorded; rc of the judge reads it
            import traceback
            self.err = f"{type(e).__name__}: {e} | {traceback.format_exc()[-600:]}"
        return True

    def report(self):
        return {"done": self.done, "error": self.err, "stopped": self.stopped, "t_peer0_ns": self.t_peer0,
                "frames": self.frames, "pulls": sorted(self.pulls)}


class RefTx(_Timed):
    def __init__(self, dut, shim, row):
        self.dut, self.shim, self.row = dut, shim, row
        self.bus = dut.spi_cs
        self.pulls, self.records, self.sent = [], [], []
        self.done, self.err, self.t_on = False, None, None

    def set(self, pull):
        self.shim.set("ref", PAD, pull)
        if pull:
            self.t_on = self.rel_ns()
        else:
            self.pulls.append([self.t_on, self.rel_ns()])

    async def run(self, origin_ps, start_ps):
        from cocotb.triggers import ReadOnly
        row = self.row
        try:
            t0 = await self.start(origin_ps, start_ps)
            bit, push, ref = row["bit"], cs.push_bits(row), None
            sp = row["sp"] * bit // 100
            for k, f in enumerate(row["frames"]):
                wire = cs.frame(f["id"], f["data"], 1 if row["badcrc"] == k else 0)["wire"]
                start = ref + 11 * bit if (f["q"] and ref is not None) else t0 + push[k] * bit + REF_LAT_NS
                await self.until(start)
                lvl = 1
                for i, b in enumerate(wire):
                    if b != lvl:
                        self.set(b == 0)
                        lvl = b
                    await self.until(start + (i + 1) * bit)
                if lvl == 0:
                    self.set(False)
                slot = start + (len(wire) + 1) * bit
                await self.until(slot + sp)
                await ReadOnly()
                acked = _v(self.bus) == 0
                self.sent.append({"k": k, "t_sof": start, "slot": slot, "acked": acked})
                if acked:
                    self.records.append("ok")
                    ref = slot + bit
                    continue
                await self.until(slot + bit)
                self.set(True)
                await self.until(slot + (1 + cs.FLAG_BITS) * bit)
                self.set(False)
                m = 1 + cs.FLAG_BITS
                while True:
                    await self.until(slot + m * bit + sp)
                    await ReadOnly()
                    if _v(self.bus) == 1:
                        break
                    m += 1
                    if m > 40:
                        raise RuntimeError("the bus stays dominant behind the error flag")
                ref = slot + m * bit
                self.records.append("nak")
            self.done = True
        except Exception as e:  # noqa: BLE001 - recorded; hostcal_check reads it
            import traceback
            self.err = f"{type(e).__name__}: {e} | {traceback.format_exc()[-600:]}"
        return True

    def report(self):
        return {"done": self.done, "error": self.err, "pulls": self.pulls, "records": self.records, "sent": self.sent}
