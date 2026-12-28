# One-off self-test of tools/host2/host2.py, written by the same author as the host (not independent). Run:
#   tools/hostguard/hostguard.sh python3 -I tools/host2/selftest_host2.py tools/host2/host2.py
import importlib.util, sys
spec = importlib.util.spec_from_file_location("h2_under_test", sys.argv[1])
h = importlib.util.module_from_spec(spec); spec.loader.exec_module(h)
fails = []
def ok(c, m):
    if not c: fails.append(m)

# CRC-16/IBM-3740 vectors, isa A.10.2 (10731-10747)
ok(h.crc16(b"123456789") == 0x29B1, "check value")
def cw(entries):
    c = 0xFFFF
    for core, pc, w in entries: c = h.crc16(bytes([core, pc, w >> 8, w & 255]), c)
    return c
ok(cw([(0, 0, 0x2500)]) == 0x7DD3, "vec1")
ok(cw([(1, 0x10, 0xC600), (1, 0x11, 0x4510)]) == 0x90A8, "vec2")
loop = [0xC600, 0x4510, 0xC810, 0x8008, 0x4000, 0xC400, 0xC004, 0x4000, 0xC811, 0x4000]
ok(cw([(0, i, w) for i, w in enumerate(loop)]) == 0x2FC5, "vec3")
# write-log CRC: A.14 #4, #5 -> 0x90A8; an HIFCLR M[7] in the log resets it
log = [(bytes.fromhex("049f"), bytes.fromhex("80fb")), (bytes.fromhex("1110c6004510"), bytes.fromhex("80ee"))]
ok(h.log_crc(log, 256) == 0x90A8, "log crc")
ok(h.log_crc(log + [(bytes.fromhex("0480"), bytes.fromhex("80fb"))], 256) == 0xFFFF, "log reset")
ok(h.log_crc([(bytes.fromhex("1110c6004510"), bytes.fromhex("8000"))], 256) == 0xFFFF, "refused not counted")
ok(h.log_crc([(bytes.fromhex("1110c60045"), bytes.fromhex("80ee"))], 256) == cw([(1, 0x10, 0xC600)]), "partial word")

# classification, HOST-API 4.2 with A.14 frames
C = h.classify
ok(C(bytes.fromhex("01"), bytes.fromhex("c0")) == ("short", None), "A.14#1")
ok(C(bytes.fromhex("0100"), bytes.fromhex("80fe")) == ("accepted", None), "A.14#2")
ok(C(bytes.fromhex("1300"), bytes.fromhex("80ff")) == ("illegal", 0), "A.14#10")
ok(C(bytes.fromhex("10001234"), bytes.fromhex("80000000")) == ("refused", None), "A.14#11")
ok(C(bytes.fromhex("300700"), bytes.fromhex("80cfff")) == ("illegal", 1), "ctrl sub")
ok(C(bytes.fromhex("0100"), bytes.fromhex("00fe")) == ("error", None), "S 00")
ok(C(bytes.fromhex("0100"), bytes.fromhex("7ffe")) == ("error", None), "S bit7")
ok(C(bytes.fromhex("0100"), bytes.fromhex("80fd")) == ("error", None), "bad ack")
ok(C(bytes.fromhex("8484"), bytes.fromhex("8053")) == ("accepted", None), "xfer")
# 2026-12-15 (W7-S15): "xfer busy" is a misnomer: XFER rr 3 with S 0x80 (BUSY 0) and CNT 0x00 is accepted, not refused
ok(C(bytes.fromhex("8c00"), bytes.fromhex("8000")) == ("accepted", None), "xfer busy")
ok(C(bytes.fromhex("050f14004500"), bytes.fromhex("80fa5a5a5aff")) == ("illegal", 4), "reccfg R1L")
ok(C(bytes.fromhex("0700"), bytes.fromhex("80ff")) == ("illegal", 0), "H beyond len")

# pin schedule, HOST-API section 3, with a fake link answering canned MISO bytes
class Abort(Exception): pass
class FakeLink:
    t_ps = 20000; d_spi = 8; Abort = Abort
    def __init__(self, answers):
        self.answers = list(answers); self.pins = []; self.cur = None; self.prev_cs = 1; self.nbit = 0; self.prev_sck = 0
    def reset(self):
        self.pins.append("R")
    def tick(self, cs, sck, mosi):
        for v in (cs, sck, mosi):
            if v not in (0, 1): raise Abort("pin")
        self.pins.append((cs, sck, mosi))
        if self.prev_cs == 1 and cs == 0:
            self.cur = self.answers.pop(0) if self.answers else b""; self.nbit = 0
        out = 0
        if cs == 0 and sck == 1 and self.prev_sck == 0:
            j = self.nbit; self.nbit += 1
            if j // 8 < len(self.cur): out = (self.cur[j // 8] >> (7 - j % 8)) & 1
        self.prev_cs, self.prev_sck = cs, sck
        return out

L = FakeLink([bytes.fromhex("80fe")])
rep = h.run({"id": "t", "title": "", "spec": "", "steps": [{"do": "nop"}]}, L)
p = L.pins
ok(len(p) == 8 * 16 + 12, "nop steps %d" % len(p))
exp = []
bits = [0,0,0,0,0,0,0,1, 0,0,0,0,0,0,0,0]
cs, sck, mo = 1, 0, 0
for s in range(8 * 16 + 12):
    if s == 0: cs, sck, mo = 0, 0, bits[0]
    elif s >= 8 and s % 8 == 0 and (s - 8) // 8 < 16: sck = 1
    elif s >= 12 and s % 8 == 4 and (s - 12) // 8 <= 14: sck, mo = 0, bits[(s - 12) // 8 + 1]
    elif s == 8 * 16 + 3: sck = 0
    elif s == 8 * 16 + 4: cs = 1
    exp.append((cs, sck, mo))
ok(p == exp, "schedule")
ok(rep["frames"] == [{"step": 0, "mosi": "0100", "nbits": 16, "miso": "80fe", "miso_tail": ""}], "frame rep %r" % rep["frames"])
ok(rep["steps"][0]["class"] == "accepted" and rep["steps"][0]["s"] == 0x80, "step rep %r" % rep["steps"])

# cut frame: 5 bits
L = FakeLink([bytes.fromhex("80")])
rep = h.run({"id": "t", "title": "", "spec": "", "steps": [{"do": "frame", "mosi": "0238000000", "cut": 5}, {"do": "idle", "n": 3}]}, L)
ok(len(L.pins) == 8 * 5 + 12 + 3, "cut steps")
ok(rep["frames"][0]["nbits"] == 5 and rep["frames"][0]["miso"] == "" and rep["frames"][0]["miso_tail"] == "10000", "cut rep %r" % rep["frames"])
ok(rep["steps"][0]["class"] == "cut" and rep["steps"][0]["s"] is None, "cut class")
ok(rep["steps"][1]["class"] == "done", "idle")
ok(all(x[0] == 1 and x[1] == 0 for x in L.pins[-10:]), "cs high at end")

# xfer A.14 #9: n_rx 8, tx 4 words -> 8 words clocked; CNT 0x53
miso = bytes.fromhex("8053") + bytes.fromhex("0001000200030004000500000000" + "0000")
L = FakeLink([miso])
rep = h.run({"id": "t", "title": "", "spec": "", "steps": [{"do": "xfer", "tt": 0, "rr": 1, "n_rx": 8, "tx": [1, 2, 3, 4]}]}, L)
ok(rep["frames"][0]["mosi"] == "8484" + "0001000200030004" + "0000" * 4, "xfer mosi %s" % rep["frames"][0]["mosi"])
ok(rep["steps"][0]["data"] == {"cnt": 0x53, "eff_rx": 5, "eff_tx": 3, "rx": [1, 2, 3, 4, 5]}, "xfer data %r" % rep["steps"][0])

# frame forms (HOST-API 4.1)
forms = [({"do": "read", "ra": 0x3A, "n": 2}, "023a0000000000"), ({"do": "rdboot", "a": 0x1F0, "n": 1}, "0301f0000000"),
         ({"do": "hifclr", "m": 0x9F}, "049f00"), ({"do": "reccfg", "r0": 0x0F14, "r1": 0x0065}, "050f14006500"),
         ({"do": "arm"}, "0600"), ({"do": "recclose"}, "0800"), ({"do": "wprog", "core": 2, "pc": 0xFF, "words": [0x1111]}, "12ff1111"),
         ({"do": "wcfg", "unit": 3, "a": 5, "words": [0]}, "23050000"), ({"do": "ctrl", "unit": 3, "sub": 1}, "330100"),
         ({"do": "wevt", "set": 0x81, "clr": 0}, "40810000"), ({"do": "wreg", "unit": 0, "idx": 3, "value": 0x0101}, "5003010100"),
         ({"do": "param"}, "023a000000")]
for st, mo in forms:
    L = FakeLink([])
    rep = h.run({"id": "t", "title": "", "spec": "", "steps": [st]}, L)
    ok(rep["frames"][0]["mosi"] == mo, "form %s: %s" % (st["do"], rep["frames"][0]["mosi"]))
    ok(rep["steps"][0]["class"] == "error", "zero miso is error for %s" % st["do"])

# W7-D9: an XFER in a frame that begins while S.BUSY (bit 6) = 1 is refused (HOST-API 4.2 rule 3 as corrected
# 2026-12-15; isa:10232, :10398-10399: CNT = 0x00, nothing transferred). Illegal (0xFF at byte 1) still comes first.
ok(C(bytes.fromhex("8484"), bytes.fromhex("c000")) == ("refused", None), "xfer BUSY refused")
ok(C(bytes.fromhex("8c00"), bytes.fromhex("c000")) == ("refused", None), "xfer BUSY refused (rr 3)")
ok(C(bytes.fromhex("8484"), bytes.fromhex("e000")) == ("refused", None), "xfer BUSY+ATTN refused")
ok(C(bytes.fromhex("8484"), bytes.fromhex("c0ff")) == ("illegal", 0), "xfer BUSY illegal first")
L = FakeLink([bytes.fromhex("c000") + bytes(8)])
rep = h.run({"id": "t", "title": "", "spec": "", "steps": [{"do": "xfer", "tt": 0, "rr": 1, "n_rx": 4, "tx": [1, 2]}]}, L)
ok(rep["steps"][0]["class"] == "refused" and rep["steps"][0]["data"] is None and rep["steps"][0]["s"] == 0xC0,
   "xfer step BUSY %r" % rep["steps"][0])
L = FakeLink([bytes.fromhex("c000")])
rep = h.run({"id": "t", "title": "", "spec": "", "steps": [{"do": "frame", "mosi": "8400"}]}, L)
ok(rep["steps"][0]["class"] == "refused" and rep["steps"][0]["s"] == 0xC0, "frame step BUSY xfer %r" % rep["steps"][0])

print("SELFTEST", "PASS" if not fails else "FAIL", len(fails))
for f in fails: print("  ", f)
sys.exit(1 if fails else 0)
