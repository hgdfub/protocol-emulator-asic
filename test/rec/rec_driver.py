"""W6-C5 host-frame driver (cocotb test of tb_rec.v; docs/plans/w6-c5/README.md §4). Drives only the chip's pins:
rst_n, ui_in (host_if SCK ui_in[7], CS_n ui_in[6], MOSI ui_in[5]; recorded inputs ui_in[4:0]) and uio_in.
W7-A3 (merged bench, docs/plans/w7-a3/README.md §2): the top is module tb_host; the driver sets drv_direct = 1 and
writes the pads through its registers d_ui and d_uio (the old tb_rec.v's ui_in and uio_in registers).
Reads the test spec from REC_SPEC (JSON, specs.py) and writes into REC_OUT: frames.json (the write log: every frame's
MOSI and MISO bytes, first and last cycle, rise cycles, the OPs it must issue), result.json (the driver's checks,
saved READ values, marks) only when every step finished; a failed check raises (the cocotb test fails).
Every wait has a bound: poll steps 'max' frames, wait steps 'max' cycles; the tb has +maxcyc; the cocotb test a
timeout."""
import json
import os

import cocotb
from cocotb.triggers import FallingEdge, ReadOnly

import hostframes as hf

DRIVER_VERSION = "w6c5-driver-1"


class Fail(Exception):
    pass


def ival(v):
    """an int from a cocotb 2.0 value (LogicArray or int); X/Z raises Fail."""
    if isinstance(v, int):
        return v
    if hasattr(v, "is_resolvable") and not v.is_resolvable:
        raise Fail(f"X/Z value {v}")
    return v.to_unsigned() if hasattr(v, "to_unsigned") else int(v)


class Host:
    def __init__(self, dut, spec):
        self.dut = dut
        self.spec = spec
        self.ui = 0x40
        self.uio = 0
        self.log = []
        self.saved = {}
        self.marks = {}
        self.checks = []

    def cyc(self):
        return ival(self.dut.cyc.value)

    def put(self):
        self.dut.d_ui.value = self.ui & 0xFF
        self.dut.d_uio.value = self.uio & 0xFF

    async def idle(self, n):
        for _ in range(max(n, 0)):
            await FallingEdge(self.dut.clk)

    async def until(self, c):
        """idle so that the next awaited falling edge is in cycle c (c >= current + 1)."""
        now = self.cyc()
        if c < now + 1:
            raise Fail(f"until {c}: already in cycle {now}")
        await self.idle(c - 1 - now)

    async def frame(self, f, label="", check_ack=True):
        nbits = 8 * len(f.mosi)
        rises, cs_up, n = hf.schedule(nbits)
        rset = {r: q for q, r in enumerate(rises)}
        bits = [(f.mosi[r // 8] >> (7 - r % 8)) & 1 for r in range(nbits)]
        miso_bits, first, rises_abs = [], None, []
        bi = 0
        for x in range(n):
            await FallingEdge(self.dut.clk)
            if x == 0:
                first = self.cyc()
            while bi + 1 < nbits and rises[bi + 1] - 4 <= x:
                bi += 1
            cs = 0 if x < cs_up else 1
            sck = 1 if any(r <= x < r + hf.SCK_HI for r in rises[max(0, bi - 1):bi + 2]) else 0
            mosi = bits[bi] if (nbits and x < cs_up) else 0
            self.ui = (self.ui & 0x1F) | (sck << 7) | (cs << 6) | (mosi << 5)
            self.put()
            if x in rset:
                await ReadOnly()
                ch = str(self.dut.uo_out.value)[0]          # uo_out[7:0] MSB first: bit 7 = MISO
                if ch not in "01":
                    raise Fail(f"{f.name}: MISO is {ch} in cycle {self.cyc()}")
                miso_bits.append(int(ch))
                rises_abs.append(self.cyc())
        miso = [int("".join(map(str, miso_bits[i:i + 8])), 2) for i in range(0, nbits, 8)]
        ops = [(first + c, op) for c, op in hf.expected_ops(f, miso)]
        ent = {"i": len(self.log), "name": f.name, "label": label, "mosi": f.mosi, "miso": miso, "first": first,
               "last": first + cs_up - 1, "end": first + n - 1, "rise_first": rises_abs[0] if rises_abs else None,
               "rise_last": rises_abs[-1] if rises_abs else None, "ops": ops}
        self.log.append(ent)
        if not miso or not (miso[0] >> 7) & 1:
            raise Fail(f"{f.name} {label}: status byte 0x{miso[0] if miso else 0:02X} has bit 7 = 0")
        if check_ack and len(miso) > 1 and miso[1] != f.ack:
            raise Fail(f"{f.name} {label}: MISO byte 1 0x{miso[1]:02X}, ACK 0x{f.ack:02X} expected (frame cycle {first})")
        return ent

    async def read(self, ra, n, label=""):
        ent = await self.frame(hf.read(ra, n), label or f"READ {ra:02X}")
        return hf.words_from(ent["miso"], 3, n)


async def run_step(h, s):
    op = s["op"]
    if op == "reset":
        h.dut.rst_n.value = 0
        h.ui, h.uio = s.get("ui", 0x40), s.get("uio", 0)
        h.put()
        await h.idle(s["cycles"])
        await FallingEdge(h.dut.clk)
        h.dut.rst_n.value = 1
        h.marks["rst_release"] = h.cyc()
    elif op == "nop_until_ready":
        for k in range(s.get("max", 100)):
            ent = await h.frame(hf.nop(), "NOP until ready")
            if not (ent["miso"][0] >> 6) & 1:
                h.marks["ready"] = h.cyc()
                return
            await h.idle(s.get("gap", 32))
        raise Fail(f"BUSY did not clear in {s.get('max', 100)} NOP frames (cycle {h.cyc()})")
    elif op == "frame":
        f = getattr(hf, s["kind"])(*s.get("args", []))
        ent = await h.frame(f, s.get("label", ""), check_ack=s.get("check_ack", s["kind"] != "xfer"))
        if s["kind"] == "xfer":
            n = len(f.mosi) // 2 - 1
            h.saved.setdefault(s.get("save", "xfer"), []).append(
                {"cnt": ent["miso"][1], "words": hf.words_from(ent["miso"], 2, n)})
        if "mark" in s:
            h.marks[s["mark"]] = ent["i"]
    elif op == "read":
        ws = await h.read(s["ra"], s["n"], s.get("label", ""))
        h.saved[s["save"]] = ws
        if "expect" in s and ws != s["expect"]:
            raise Fail(f"READ 0x{s['ra']:02X}: {ws}, expected {s['expect']}")
    elif op == "poll":
        for k in range(s["max"]):
            w = (await h.read(s["ra"], 1, s.get("label", "poll")))[0]
            if w & s["mask"] == s["value"]:
                h.saved[s.get("save", "poll")] = w
                return
            await h.idle(s.get("gap", 64))
        raise Fail(f"poll READ 0x{s['ra']:02X} & 0x{s['mask']:X} != 0x{s['value']:X} after {s['max']} frames")
    elif op == "rdboot":
        n = (await h.read(0x43, 1, "READ REC_WCNT"))[0]
        h.saved["rec_wcnt"] = n
        ent = await h.frame(hf.rdboot(0, n + 2), "RDBOOT")
        ws = hf.words_from(ent["miso"], 4, n + 2)
        if ws[n:] != [0, 0]:
            raise Fail(f"RDBOOT words beyond REC_WCNT {n}: {ws[n:]} (isa A.6.14: 0x0000)")
        h.saved["rdboot"] = ws[:n]
    elif op == "idle":
        await h.idle(s["cycles"])
    elif op == "pins":
        h.ui = (h.ui & 0xE0) | (s.get("ui", h.ui) & 0x1F)
        h.uio = s.get("uio", h.uio)
        await FallingEdge(h.dut.clk)
        h.put()
    elif op == "events":
        # [[dt, 'ui'|'uio', bit, level], ...]: cycle = anchor + dt; anchor 'now' or 'op:<frame mark>' (the
        # frame's last OP cycle)
        a = s.get("anchor", "now")
        if a == "now":
            base = h.cyc() + 1
        else:
            ent = h.log[h.marks[a.split(":", 1)[1]]]
            base = ent["ops"][-1][0] if ent["ops"] else ent["end"]
        evs = sorted((base + dt, port, b, v) for dt, port, b, v in s["list"])
        for c, port, b, v in evs:
            if c > h.cyc():
                await h.until(c)
                await FallingEdge(h.dut.clk)
            if h.cyc() != c:
                raise Fail(f"event for cycle {c} applied in cycle {h.cyc()}")
            if port == "ui":
                h.ui = (h.ui & ~(1 << b)) | (v << b)
            else:
                h.uio = (h.uio & ~(1 << b)) | (v << b)
            h.put()
    elif op == "toggle":
        # one recorded input toggled every 'every' cycles, 'n' times
        b = s["bit"]
        for k in range(s["n"]):
            await FallingEdge(h.dut.clk)
            h.ui ^= 1 << b
            h.put()
            await h.idle(s["every"] - 1)
    elif op == "pattern":
        # the recorded inputs step through 'values' ([[ui_in[4:0], uio_in], ...]) every 'every' cycles, 'n' times
        vals = s["values"]
        for k in range(s["n"]):
            await FallingEdge(h.dut.clk)
            ui, uio = vals[k % len(vals)]
            h.ui = (h.ui & 0xE0) | (ui & 0x1F)
            h.uio = uio & 0xFF
            h.put()
            await h.idle(s["every"] - 1)
    elif op == "phase":
        # wait (bounded) for uo_out[pad] 0 -> 1 in cycle f0, then idle so that the next frame starts in f0 + offset
        prev = None
        for k in range(s["max"]):
            await FallingEdge(h.dut.clk)
            await ReadOnly()
            v = (ival(h.dut.uo_out.value) >> s["pad"]) & 1
            if prev == 0 and v == 1:
                f0 = h.cyc()
                h.marks[s.get("save", "phase")] = f0
                await FallingEdge(h.dut.clk)
                await h.until(f0 + s["offset"])
                return
            prev = v
        raise Fail(f"no FRAME rise on uo_out[{s['pad']}] in {s['max']} cycles")
    elif op == "mark_cycle":
        h.marks[s["name"]] = h.cyc()
    else:
        raise Fail(f"unknown step {op}")


@cocotb.test(timeout_time=int(os.environ.get("REC_TIMEOUT_MS", "3600000")), timeout_unit="ms")
async def record(dut):
    with open(os.environ["REC_SPEC"]) as f:
        spec = json.load(f)
    out = os.environ["REC_OUT"]
    h = Host(dut, spec)
    dut.drv_direct.value = 1                     # W7-A3: the merged top's direct drive (the old tb_rec.v pads)
    h.put()
    err = None
    try:
        for i, s in enumerate(spec["steps"]):
            await run_step(h, s)
    except Fail as e:
        err = f"step {i} ({spec['steps'][i]['op']}): {e}"
    await FallingEdge(dut.clk)
    dut.fin.value = 1
    await FallingEdge(dut.clk)
    await FallingEdge(dut.clk)
    with open(os.path.join(out, "frames.json"), "w") as f:
        json.dump(h.log, f)
    if err:
        with open(os.path.join(out, "driver-error.txt"), "w") as f:
            f.write(err + "\n")
        raise AssertionError("RECDRIVER FAIL " + err)
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump({"driver_version": DRIVER_VERSION, "saved": h.saved, "marks": h.marks, "end_cycle": h.cyc(),
                   "frames": len(h.log)}, f, indent=1)
    dut._log.info("RECDRIVER OK %s: %d frames, %d cycles", spec["name"], len(h.log), h.cyc())
