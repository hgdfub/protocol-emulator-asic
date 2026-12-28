"""Local form check for host3.py with a crude fake link (W7-D7 work item 4).

It checks form only: frames are well formed, every step has a result, the report is valid JSON, the run is
deterministic, the host's own pins keep the A.2.2 minimums (zero-delay view), and run() ends with CS_n = 1 and
SCK = 0. The fake chip answers with a few fixed bytes; it is not a model of host_if and says nothing about whether
the host's readings are right. It also runs negative controls, to show the checks can go red.

Run (from the repository root): tools/hostguard/hostguard.sh python3 -I tools/host3/selfcheck.py
"""
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCEN = os.path.join(ROOT, "docs", "plans", "w7-d", "min", "SCENARIOS-min.md")

RESULTS = {"accepted", "refused", "illegal", "rejected", "stuck", "partial", "done", "other"}


def load_host(tag):
    spec = importlib.util.spec_from_file_location("host3_selfcheck_" + tag, os.path.join(HERE, "host3.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def load_scenarios():
    text = open(SCEN, encoding="utf-8").read()
    a = text.index("<!-- BEGIN SCENARIOS-MIN JSON")
    b = text.index("```json", a) + len("```json")
    e = text.index("```", b)
    return json.loads(text[b:e])


class Abort(Exception):
    pass


class FakeLink:
    """Crude fake: CS_n/SCK/MOSI in, MISO out, fixed answers; checks the host's pin timing at zero delay."""
    Abort = Abort
    t_ps = 20000
    d_spi = 8

    def __init__(self, budget=4_000_000):
        self.budget = budget
        self.ticks = 0
        self.t = 0                       # ticks since reset release
        self.cs, self.sck, self.mosi = 1, 0, 0
        self.errors = []
        self.frames = []                 # rising-edge count per frame
        self.aborted = False
        self.last_rise = None
        self.last_sck_change = 0
        self.cs_change = -11             # the bench's reset held CS_n high for 11 cycles before run()
        self.mosi_change = 0
        self.frame = None

    # --- crude chip answers ---
    # Since W9-QD-Q6 (b) (2026-12-18) the answers keep to the MISO layout and the fixed read bits of Appendix A (isa
    # lines at 8d46be978): 0xFF from the byte after an illegal byte to the end (isa:10227-10228), read words with only
    # the bits the read map defines (isa:10700), XFER CNT 0 for tt or rr = 3 and words past eff_rx 0x0000 (isa:10442,
    # 10452), RDBOOT words past address 511 0x0000 (isa:10604). The fake has PCW 8 and FIFO_DEPTH 8 (PARAM 0x2088;
    # PCW 7 until W9-QD-Q8 (a) ruled PCW = 8, isa:543, 560, 580-581).
    FAKE_WORD = 0x1234
    CORE_BITS = {0: 0x001F, 1: 0x007F, 2: 0xFFFF, 3: 0xFFFF, 4: 0xFFFF, 5: 0xFFFF, 6: 0xFFFF, 7: 0x1F1F, 8: 0x00FF,
                 9: 0x01FF, 10: 0x00FF}                            # B+0 ... B+10 (isa:10706-10716)
    CHIP_BITS = {0x30: 0x00FF, 0x31: 0x000F, 0x32: 0xFFFF, 0x33: 0xFFFF, 0x34: 0xFFFF, 0x36: 0xFFFF, 0x38: 0xFFFF,
                 0x39: 0xFFFF, 0x3B: 0x003F, 0x40: 0x001F, 0x41: 0xFFFF, 0x44: 0x0FFF, 0x45: 0x01FF}   # isa:10723-10744
    FIXED_WORDS = {0x35: 0x0034, 0x3A: 0x2088, 0x3B: 0x0029, 0x42: 0x000B, 0x43: 0x0003}   # DIV_B, PARAM, PARAM2, REC_*

    @staticmethod
    def _legal(c):
        """A.5 command bytes (isa:10298-10315)."""
        if c in (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x40):
            return True
        if 0x10 <= c <= 0x12 or 0x20 <= c <= 0x23 or 0x30 <= c <= 0x33 or 0x50 <= c <= 0x53:
            return True
        return (c & 0xC3) == 0x80 and (c & 0x3C) != 0x3C           # XFER 0b10ttrr00, not tt = rr = 3

    @staticmethod
    def _illegal_at(m):
        """MOSI position of the first illegal argument byte among the bytes received so far (A.7, isa:10614), or
        None; PCW 8, so every PC byte is < PROG_DEPTH (isa:543, 10353-10354)."""
        c, n = m[0], len(m)
        if 0x10 <= c <= 0x12 and n > 1 and m[1] >= (1 << 8):
            return 1
        if 0x20 <= c <= 0x23 and n > 1 and m[1] > 0x3F:
            return 1
        if 0x30 <= c <= 0x33 and n > 1 and not ((c < 0x33 and 1 <= m[1] <= 6) or (c == 0x33 and m[1] == 1)):
            return 1
        if c == 0x40 and n > 2 and m[1] == 0 and m[2] == 0:
            return 2
        if c == 0x04 and n > 1 and (m[1] == 0 or m[1] & 0x60):
            return 1
        if c == 0x05:
            if n > 1 and m[1] & 0xF0:
                return 1
            if n > 2 and (m[2] >> 1) & 3 == 3:
                return 2
            if n > 3 and m[3] & 0xFE:
                return 3
            if n > 4:
                pa, pb = (m[4] >> 1) & 0xF, ((m[3] & 1) << 3) | (m[4] >> 5)
                if m[4] & 1 and (pa > 12 or pb > 12 or pa == pb):
                    return 4
        return None

    def _word(self, ra):
        if ra in self.FIXED_WORDS:
            return self.FIXED_WORDS[ra]
        bits = self.CORE_BITS.get(ra & 0xF, 0) if ra < 0x30 else self.CHIP_BITS.get(ra, 0)
        return self.FAKE_WORD & bits                               # unused addresses and bits read 0

    def _resp(self, k):
        f = self.frame
        if k == 0:
            return 0xC0 if f["fall_t"] < 256 else 0x80
        m = f["mosi"]
        c = m[0]
        busy = f["fall_t"] < 256
        if not self._legal(c):
            return 0xFF                  # illegal command byte: 0xFF from MISO byte 1 on
        ill = self._illegal_at(m)
        if ill is not None and k > ill:
            return 0xFF                  # illegal argument byte: 0xFF from the next MISO byte on, refused or not
        if k >= 2 and self._resp(1) == 0x00:
            return 0x00                  # refused at byte 0: 0x00 from MISO byte 1 on (isa:10229 at 8d46be978)
        if k == 1:
            if (c & 0xC0) == 0x80:
                tt, rr = (c >> 4) & 3, (c >> 2) & 3
                return 0x00 if busy else (0x40 if rr != 3 else 0) | (0x04 if tt != 3 else 0)
            if busy and ((c & 0xF0) in (0x10, 0x20, 0x30, 0x40, 0x50) or c in (0x03, 0x06)):
                return 0x00              # BUSY refusals; RDBOOT has no closed BOOT tape while BUSY
            return (~c) & 0xFF
        if c == 0x02:
            if k == 2:
                return 0x5A
            j, half = divmod(k - 3, 2)
            w = self._word((m[1] + j) & 0xFF)
            return (w >> 8) if half == 0 else (w & 0xFF)
        if c == 0x03:
            if k < 4:
                return 0x5A
            if ((m[1] << 8) | m[2]) + (k - 4) // 2 >= 512:
                return 0x00
            return 0xBE if k % 2 == 0 else 0xEF
        if (c & 0xC0) == 0x80:
            return 0x11 if (k - 2) // 2 < min(m[1] >> 4, self._resp(1) >> 4) else 0x00
        return 0x5A

    def reset(self):
        if self.aborted:
            raise Abort("aborted")
        for _ in range(11):
            self._step(1, 0, 0, check=False)
        self.t = 0
        self.cs, self.sck, self.mosi = 1, 0, 0

    def tick(self, cs_n, sck, mosi):
        if self.aborted:
            raise Abort("aborted")
        for v in (cs_n, sck, mosi):
            if v not in (0, 1) or isinstance(v, bool):
                self.aborted = True
                raise Abort("pin value %r" % (v,))
        return self._step(cs_n, sck, mosi, check=True)

    def _err(self, msg):
        if len(self.errors) < 50:
            self.errors.append("t=%d %s" % (self.t, msg))

    def _step(self, cs_n, sck, mosi, check):
        self.ticks += 1
        if self.ticks > self.budget:
            self.aborted = True
            raise Abort("budget")
        now = self.ticks
        miso = 0
        if check:
            if cs_n != self.cs and (sck or self.sck):
                self._err("SCK high while CS_n changes")
            if cs_n == 1 and sck == 1:
                self._err("SCK high while CS_n high (O7 entry)")
            if self.cs == 1 and cs_n == 0:                       # CS_n fall
                if now - self.cs_change < 8:
                    self._err("t_CSW %d < 8" % (now - self.cs_change))
                self.frame = {"fall": now, "fall_t": self.t, "mosi": [], "bits": 0, "cur": 0, "resp": {}}
                self.last_rise = None
            if self.cs == 0 and cs_n == 1:                       # CS_n rise
                if self.last_rise is not None and now - self.last_rise < 4:
                    self._err("t_CSH %d < 4" % (now - self.last_rise))
                self.frames.append(self.frame["bits"])
                self.frame = None
            if sck != self.sck:
                width = now - self.last_sck_change
                if width < 2:
                    self._err("SCK level %d < 2" % width)
            if mosi != self.mosi and self.sck == 1 and self.last_rise is not None and now - self.last_rise < 2:
                self._err("MOSI hold < 2")
            if self.sck == 0 and sck == 1 and cs_n == 0 and self.frame is not None:   # rising edge
                f = self.frame
                if self.last_rise is None and now - f["fall"] < 8:
                    self._err("t_CSS %d < 8" % (now - f["fall"]))
                if self.last_rise is not None and now - self.last_rise < 8:
                    self._err("SCK period %d < 8" % (now - self.last_rise))
                if mosi != self.mosi and True:
                    self._err("MOSI changed with the rising edge (setup < 1)")
                elif now - self.mosi_change < 1:
                    self._err("MOSI setup < 1")
                k, i = divmod(f["bits"], 8)
                if k not in f["resp"]:
                    f["resp"][k] = self._resp(k)
                miso = (f["resp"][k] >> (7 - i)) & 1
                f["cur"] = (f["cur"] << 1) | mosi
                f["bits"] += 1
                if f["bits"] % 8 == 0:
                    f["mosi"].append(f["cur"])
                    f["cur"] = 0
                self.last_rise = now
        if sck != self.sck:
            self.last_sck_change = now
        if cs_n != self.cs:
            self.cs_change = now
        if mosi != self.mosi:
            self.mosi_change = now
        self.cs, self.sck, self.mosi = cs_n, sck, mosi
        self.t += 1
        return miso


def form_errors(scn, rep, link):
    errs = []
    try:
        text = json.dumps(rep, sort_keys=True)
        if json.loads(text) != rep:
            errs.append("JSON round trip changes the report")
    except (TypeError, ValueError) as e:
        return ["report is not JSON: %s" % e]
    if set(rep) != {"frames", "steps"}:
        errs.append("report keys %s" % sorted(rep))
        return errs
    steps = rep["steps"]
    if len(steps) != len(scn["steps"]):
        errs.append("%d step entries for %d steps" % (len(steps), len(scn["steps"])))
    for i, s in enumerate(steps):
        for key in ("step", "do", "result", "pos", "data"):
            if key not in s:
                errs.append("step %d lacks %s" % (i, key))
        if s.get("step") != i:
            errs.append("step entry %d has index %r" % (i, s.get("step")))
        if i < len(scn["steps"]) and s.get("do") != scn["steps"][i].get("do"):
            errs.append("step %d do %r != %r" % (i, s.get("do"), scn["steps"][i].get("do")))
        if s.get("result") not in RESULTS:
            errs.append("step %d result %r" % (i, s.get("result")))
        if (s.get("result") == "illegal") != isinstance(s.get("pos"), int):
            errs.append("step %d pos %r with result %r" % (i, s.get("pos"), s.get("result")))
    if len(rep["frames"]) != len(link.frames):
        errs.append("%d frames reported, %d CS_n falls seen" % (len(rep["frames"]), len(link.frames)))
    last = -1
    for j, f in enumerate(rep["frames"]):
        for key in ("step", "mosi", "mosi_tail", "miso", "miso_tail"):
            if key not in f:
                errs.append("frame %d lacks %s" % (j, key))
                continue
        if not isinstance(f.get("step"), int) or not (0 <= f["step"] < len(scn["steps"])) or f["step"] < last:
            errs.append("frame %d step %r" % (j, f.get("step")))
        else:
            last = f["step"]
        for h in ("mosi", "miso"):
            v = f.get(h, "")
            if len(v) % 2 or v != v.lower() or any(ch not in "0123456789abcdef" for ch in v):
                errs.append("frame %d %s %r not lower-case whole bytes" % (j, h, v))
            tl = f.get(h + "_tail", "")
            if len(tl) > 7 or any(ch not in "01" for ch in tl):
                errs.append("frame %d %s_tail %r" % (j, h, tl))
        nm = 4 * len(f.get("mosi", "")) + len(f.get("mosi_tail", ""))
        ns = 4 * len(f.get("miso", "")) + len(f.get("miso_tail", ""))
        edges = link.frames[j] if j < len(link.frames) else None
        if not (nm == ns == edges):
            errs.append("frame %d bit counts mosi %d miso %d edges %r" % (j, nm, ns, edges))
    if (link.cs, link.sck) != (1, 0):
        errs.append("run ended with CS_n=%d SCK=%d" % (link.cs, link.sck))
    errs += ["timing: " + e for e in link.errors]
    return errs


def run_one(mod, scn):
    link = FakeLink()
    rep = mod.run(scn, link)
    return rep, link


def crc_vectors(mod):
    """A.10.2 test vectors (isa:10740-10747) through host3's write-log CRC."""
    out = []
    if mod.crc16(b"123456789") != 0x29B1:
        out.append("check value")

    def wlog(core, pc, words):
        mosi = [0x10 + core, pc] + [b for w in words for b in (w >> 8, w & 0xFF)]
        return {"mosi": mosi, "nbits": 8 * len(mosi), "miso0": 0x80, "miso1": (~(0x10 + core)) & 0xFF}
    cases = [([], 0xFFFF), ([wlog(0, 0, [0x2500])], 0x7DD3), ([wlog(1, 0x10, [0xC600, 0x4510])], 0x90A8),
             ([wlog(0, 0, [0xC600, 0x4510, 0xC810, 0x8008, 0x4000, 0xC400, 0xC004, 0x4000, 0xC811, 0x4000])],
              0x2FC5)]
    for lg, want in cases:
        got = mod.crc_from_log(lg, 8)
        if got != want:
            out.append("vector %04x got %04x" % (want, got))
    return out


def worked_frames(mod):
    """Readings of the A.14 worked frames (isa:11025-11038) and a few A.3.2/A.7 forms."""
    cases = [("01", "c0", "accepted"), ("0100", "80fe", "accepted"), ("02380000000000", "80fd5a12345678", "accepted"),
             ("049f", "80fb", "accepted"), ("1110c6004510", "80ee5a5a5a5a", "accepted"), ("3101", "80ce", "accepted"),
             ("23050000", "80dc5a5a", "accepted"), ("8484" + "00" * 10, "8053" + "11" * 10, "accepted"),
             ("1300", "80ff", "illegal"), ("10001234", "80000000", "refused"), ("3301", "80cc", "accepted"),
             ("300700", "80cfff", "illegal"), ("10ff1234", "8000ffff", "illegal"), ("8402", "c000", "refused"),
             ("0100", "0000", "stuck")]
    out = []
    for mo, mi, want in cases:
        a, b = list(bytes.fromhex(mo)), list(bytes.fromhex(mi))
        got = mod.classify(a, 8 * len(a), b, 7)[0]
        if got != want:
            out.append("%s/%s: %s, want %s" % (mo, mi, got, want))
    return out


def s86_frames(mod):
    """Readings under design v1 §13 S86 (isa A.6.12, W9-QD-Q3 (a)): after an ACK, every response-code byte is 0x5A;
    a MARK refused only at its action point keeps 0x5A (80 F8 5A 5A, the refusal shows only in HIF_ERR.MARK_REF), so a
    0x00 at a code byte after the ACK is outside the spec: `other`, never `refused`; for MARK the `why` cites A.6.12 and
    S86, for other commands their own rule (W9-QD-Q7 (a): the 0x5A filler, isa:10221, and 0x00 only after a refusal at
    byte 0, isa:10229). Refusal at byte 0 (byte 1 = 0x00; XFER CNT 0x00 with S.BUSY) stays `refused`."""
    cases = [("07123400", "80f85a5a", "accepted", None),     # MARK refused only at its action point (S86 raw f=22)
             ("07123400", "80f80000", "other", "A.6.12"),    # planted: 0x00 from byte 2 on after ACK F8
             ("07123400", "80f85a00", "other", "A.6.12"),    # planted: 0x00 at the confirm byte only
             ("010000", "80fe00", "other", "filler"),        # planted: NOP with a 0x00 after its ACK
             ("23050000", "80dc005a", "other", "filler"),    # planted: WCFG with a 0x00 after its ACK
             ("10001234", "80000000", "refused", None),      # refused at byte 0: unchanged
             ("8402", "c000", "refused", None)]              # XFER while BUSY, CNT 0x00: unchanged
    out = []
    for mo, mi, want, cite in cases:
        a, b = list(bytes.fromhex(mo)), list(bytes.fromhex(mi))
        res, _pos, why = mod.classify(a, 8 * len(a), b, 7)
        if res != want:
            out.append("%s/%s: %s, want %s" % (mo, mi, res, want))
        elif cite == "A.6.12" and not (why and cite in why and "S86" in why):
            out.append("%s/%s: why %r does not cite %s and S86" % (mo, mi, why, cite))
        elif cite == "filler" and not (why and _cites(why, "10221") and _cites(why, "10229") and "S86" not in why):
            # W9-QD-Q7 (a): a command other than MARK gets its own rule (the 0x5A filler, isa:10221; 0x00 only after
            # a refusal at byte 0, isa:10229), not the MARK S86 text
            out.append("%s/%s: why %r does not cite isa:10221 and isa:10229 without S86" % (mo, mi, why))
    return out


def _cites(why, line):
    """True if why cites isa line `line` at 8d46be978, alone or as the start of a range."""
    return bool(re.search(r"isa:%s(-\d+)?@8d46be978" % line, why))


# W9-QD-Q7 (a), 2026-12-18: the why of a 0x00 after an ACK names the command's own rule. Rows: MOSI hex, rising SCK
# edges, MISO hex, wanted result, texts the why must contain (digits = an isa line at 8d46be978), texts it must not.
ACK00_CASES = [
    ("049f00", 24, "80fb00", "other", ["10221", "10229", "10301"], ["S86", "A.6.12"]),    # CASES3 line 49 (R3-B10)
    ("050f14", 28, "80fa00", "other", ["10221", "10229", "10302"], ["S86", "A.6.12"]),    # CASES3 line 61 (R3-B13)
    ("010000", 24, "80fe00", "other", ["10221", "10229", "10298"], ["S86", "A.6.12"]),    # NOP
    ("0242000000", 40, "80fd000000", "other", ["10221", "10229", "10299"], ["S86", "A.6.12"]),   # READ turnaround
    ("23050000", 32, "80dc005a", "other", ["10221", "10229", "10245"], ["S86", "A.6.12"]),  # WCFG, refusable
    ("07123400", 32, "80f80000", "other", ["A.6.12", "S86", "10576"], []),                # MARK keeps the S86 text
]


def ack00_frames(mod):
    out = []
    for mo, nbits, mi, want, need, forbid in ACK00_CASES:
        a, b = list(bytes.fromhex(mo)), list(bytes.fromhex(mi))
        res, _pos, why = mod.classify(a, nbits, b, None)
        if res != want:
            out.append("%s/%s: %s, want %s" % (mo, mi, res, want))
            continue
        why = why or ""
        miss = [n for n in need if not (_cites(why, n) if n.isdigit() else n in why)]
        bad = [f for f in forbid if f in why]
        if miss or bad:
            out.append("%s/%s: why %r lacks %s, has %s" % (mo, mi, why, miss, bad))
    return out


def blind1_frames(mod):
    """Blind round 1 findings (docs/plans/w9/qd/host3-blind/CASES.txt; W9-QD-Q4 (a)): frames no spec-following chip
    can send must read as `other`, with a `why` that cites isa, never as an in-spec verdict. Each planted frame is
    followed by in-spec controls of the same rule, which must keep their readings."""
    cases = [
        # B3: 0xFF where A.7 makes no byte illegal (isa:10227-10228, 10242-10243, 10614)
        ("07123400", "80f85aff", "other", None),    # MARK: no illegal argument values (B3, CASES line 16)
        ("0100", "80ff", "other", None),            # NOP is a legal command byte: 0xFF at byte 1 is not its answer
        ("11000000", "80ee5aff", "other", None),    # WPROG data byte past the header: no legality check there
        ("300700", "80cfff", "illegal", 1),         # control: CTRL unassigned SUB is illegal at byte 1 (isa:10399)
        ("1300", "80ff", "illegal", 0),             # control: illegal command byte (A.14)
        # B4: refused at byte 0, then not 0x00 (isa:10229)
        ("07123400", "80005a5a", "other", None),    # MARK (B4, CASES line 18)
        ("10001234", "80005a5a", "other", None),    # WPROG refused, then 0x5A
        ("8402" + "0000", "c000" + "1234", "other", None),   # XFER while BUSY: words after CNT 0x00 not 0x00
        ("07123400", "88000000", "refused", None),  # control: MARK refused at byte 0
        ("10800000", "8000ffff", "illegal", 1),     # control: refused and illegal (isa:10229-10230)
        # B6: a command A.5 never refuses answers 0x00 (isa:10298-10302)
        ("0100", "8000", "other", None),            # NOP (B6, CASES line 24)
        ("0242000000", "8000000000", "other", None),  # READ
        ("0480", "8000", "other", None),            # HIFCLR
        # B8: S.BUSY = 1 and an OP-issuing command or ARM accepted (isa:10277, 10245-10246)
        ("3101", "c0ce", "other", None),            # CTRL START (B8, CASES line 30)
        ("0600", "c0f9", "other", None),            # ARM accepted while BUSY
        ("23050000", "c0dc5a5a", "other", None),    # WCFG accepted while BUSY
        ("3101", "c000", "refused", None),          # control: CTRL refused while BUSY
        ("07123400", "c0f85a5a", "accepted", None),  # control: MARK works while BUSY (A.6.12)
        ("0100", "c0fe", "accepted", None),         # control: NOP while BUSY
    ]
    out = []
    for mo, mi, want, wpos in cases:
        a, b = list(bytes.fromhex(mo)), list(bytes.fromhex(mi))
        res, pos, why = mod.classify(a, 8 * len(a), b, 7)
        if res != want or (want == "illegal" and pos != wpos):
            out.append("%s/%s: %s pos=%s, want %s" % (mo, mi, res, pos, want))
        elif want == "other" and not (why and "isa:" in why):
            out.append("%s/%s: why %r cites no isa line" % (mo, mi, why))
    return out


def xfer_cnt_frames(mod):
    """W9-QD-Q5 (a): an XFER count byte with a nibble above 8 is outside the spec (FIFO_DEPTH <= 8, so each nibble
    is <= 8: isa:10443 at 8d46be978): `other`, with a `why` citing isa:10443; nibbles up to 8 keep `accepted`."""
    cases = [("8400", "8090", "other"),            # rx_avail nibble 9
             ("8400", "8009", "other"),            # tx_free nibble 9
             ("8411", "80f0", "other"),            # rx_avail nibble 15
             ("8400", "8088", "accepted"),         # control: both nibbles 8
             ("8400", "8044", "accepted"),         # control
             ("8400", "c000", "refused")]          # control: BUSY frame, CNT 0x00
    out = []
    for mo, mi, want in cases:
        a, b = list(bytes.fromhex(mo)), list(bytes.fromhex(mi))
        res, _pos, why = mod.classify(a, 8 * len(a), b, 7)
        if res != want:
            out.append("%s/%s: %s, want %s" % (mo, mi, res, want))
        elif want == "other" and not (why and "isa:10443" in why):
            out.append("%s/%s: why %r does not cite isa:10443" % (mo, mi, why))
    return out


U = "unknown"
# W9-QD-Q6 (b), 2026-12-18: MISO template frames. Each row: MOSI hex, MISO hex, pcw, fifo_depth (U = not read from
# PARAM yet), wanted result, wanted pos (illegal only), and for `other` a text the why must contain (the rule's isa
# line at 8d46be978). Bad frames come with in-spec controls of the same rule, which must keep their readings.
TEMPLATE_CASES = [
    # -- byte 1: 0x00 only where A.5 allows a refusal given S (isa:10245, 10188, 10307-10310) --
    ("20050000", "80000000", U, U, "other", None, "isa:10307"),       # R2-B1: WCFG refused, S.BUSY = 0
    ("3101", "8000", U, U, "other", None, "isa:10308"),               # CTRL refused, S.BUSY = 0
    ("40010000", "80000000", U, U, "other", None, "isa:10309"),       # WEVT refused, S.BUSY = 0
    ("50001234", "80000000", U, U, "other", None, "isa:10310"),       # WREG refused, S.BUSY = 0
    ("4000", "8000", U, U, "other", None, "isa:10309"),               # the same, cut inside the header
    ("20050000", "c0000000", U, U, "refused", None, None),            # control: WCFG refused while BUSY
    ("4000", "c000", U, U, "partial", None, None),                    # control: refusal cut in the header (E2)
    ("0600", "8000", U, U, "refused", None, None),                    # control: ARM refused, not BUSY (RAN etc.)
    # -- byte 1: ACK only where acceptance is possible given S --
    ("0800", "88f7", U, U, "other", None, "isa:10586"),               # R2-B10: RECCLOSE accepted, S.RECSTOP = 1
    ("07123400", "88f85a5a", U, U, "other", None, "isa:10574"),       # MARK accepted, S.RECSTOP = 1
    ("030000000000", "c0fc5a5a1234", U, U, "other", None, "isa:10600"),   # RDBOOT accepted, S.BUSY = 1
    ("0800", "8000", U, U, "refused", None, None),                    # control R2-G4: RECSTOP = 0, refused
    ("0800", "c0f7", U, U, "accepted", None, None),                   # control R2-G3: RECCLOSE while BUSY
    ("0800", "8800", U, U, "refused", None, None),                    # control: RECCLOSE refused, RECSTOP = 1
    ("0600", "88f9", U, U, "accepted", None, None),                   # control: ARM accepted, RECSTOP = 1
    ("030000000000", "88fc5a5a1234", U, U, "accepted", None, None),   # control: RDBOOT accepted, not BUSY
    ("030000000000", "c00000000000", U, U, "refused", None, None),    # control: RDBOOT refused while BUSY
    # -- 0xFF only where A.7 makes the byte illegal; required there (isa:10227-10228, 10614) --
    ("40002000", "80bfffff", U, U, "other", None, "isa:10614"),       # R2-B2: WEVT SET = 0 alone is legal
    ("050f14017900", "80fa5a5a5aff", U, U, "other", None, "isa:10614"),   # R2-B3: RECCFG legal, PAIR_EN = 1
    ("10001234", "80efffff", U, U, "other", None, "isa:10614"),       # WPROG PC 0 is legal for every PCW
    ("20400000", "80df5a5a", U, U, "other", None, "isa:10227"),       # WCFG a = 0x40 illegal: byte 2 must be 0xFF
    ("040000", "80fb5a", U, U, "other", None, "isa:10227"),           # HIFCLR M = 0 illegal: byte 2 must be 0xFF
    ("10ff1234", "80ef5a5a", 7, U, "other", None, "isa:10227"),       # WPROG PC 0xFF at PCW 7: byte 2 must be 0xFF
    ("10ff1234", "80000000", 7, U, "other", None, "isa:10230"),       # refused and illegal: 0xFF after the PC
    ("20400000", "80dfff12", U, U, "other", None, "isa:10227"),       # 0xFF, then not 0xFF
    ("130000", "80ff5a", U, U, "other", None, "isa:10227"),           # illegal command byte: 0xFF to the end
    ("20400000", "8000ffff", U, U, "other", None, "isa:10307"),       # WCFG refused (not BUSY) and illegal
    ("20400000", "c000ffff", U, U, "illegal", 1, None),               # control: BUSY, refused and illegal
    ("10ff1234", "80efffff", U, U, "illegal", 1, None),               # control E1: PC rule, PCW unknown
    ("10ff1234", "80ef5a5a", U, U, "accepted", None, None),           # control E1: PC rule, PCW unknown
    ("050f1401ba00", "80fa5a5a5aff", U, U, "illegal", 4, None),       # control E1: PAIR_EN = 0 (NOTES C1)
    ("050f1401ba00", "80fa5a5a5a5a", U, U, "accepted", None, None),   # control E1: PAIR_EN = 0 (NOTES C1)
    ("2040", "80df", U, U, "illegal", 1, None),                       # control R2-Q4: header complete, no 0xFF yet
    ("400000", "80bf5a", U, U, "illegal", 2, None),                   # control R2-Q4
    ("050f14001b", "80fa5a5a5a", U, U, "illegal", 4, None),           # control R2-Q4: PAIR_A = 13, PAIR_EN = 1
    ("40000000", "80bf5aff", U, U, "illegal", 2, None),               # control R2-G2
    # -- XFER count byte and words (isa:10441-10443, 10452) --
    ("8c111234", "80340000", U, U, "other", None, "isa:10442"),       # R2-B8: rr = 3, rx_avail 3
    ("b0111234", "80010000", U, U, "other", None, "isa:10442"),       # tt = 3, tx_free 1
    ("8c111234", "80041234", U, U, "other", None, "isa:10452"),       # word 0 >= eff_rx = 0: must be 0x0000
    ("841100000000", "801112345678", U, U, "other", None, "isa:10452"),   # word 1 >= eff_rx = 1
    ("8400", "8077", U, 6, "other", None, "isa:10442"),               # nibble 7 above FIFO_DEPTH 6
    ("8411", "8200", U, U, "other", None, "isa:10446"),               # S.RXNE1 = 1, rr = 1, rx_avail 0
    ("b0111234", "80000000", U, U, "accepted", None, None),           # control R2-G5
    ("8c111234", "80040000", U, U, "accepted", None, None),           # control: rr = 3, rx 0, word 0x0000
    ("84111234", "80111234", U, U, "accepted", None, None),           # control: eff_rx = 1, word free
    ("8400", "8077", U, U, "accepted", None, None),                   # control: FIFO_DEPTH unknown
    ("8400", "8066", U, 6, "accepted", None, None),                   # control: nibbles at FIFO_DEPTH 6
    ("8411", "8210", U, U, "accepted", None, None),                   # control: S.RXNE1 = 1, rx_avail 1
    ("8411", "8100", U, U, "accepted", None, None),                   # control: S.RXNE0 only, rr = 1
    # -- READ and RDBOOT data fixed by the spec (isa:10339, 10700, 10703-10744, 10604) --
    ("0280000000", "80fd5a1234", U, U, "other", None, "isa:10339"),   # R2-Q5: unused RA 0x80 reads 0x0000
    ("0200000000", "80fd5a0020", U, U, "other", None, "isa:10700"),   # CORE_STAT bit 5
    ("02ff0000000000", "80fd5a00000020", U, U, "other", None, "isa:10700"),   # RA 0xFF, then wraps to CORE_STAT
    ("0235000000", "80fd5a0100", U, U, "other", None, "isa:10728"),   # DIV_B not sign-extended
    ("023a000000", "80fd5a0078", U, U, "other", None, "isa:10318"),   # PARAM protocol version 0
    ("0201000000", "80fd5a0080", 7, U, "other", None, "isa:10707"),   # PC bit 7 at PCW 7
    ("0208000000", "80fd5a0090", U, U, "other", None, "isa:10443"),   # FIFO_CNT RX count 9
    ("0208000000", "80fd5a0007", U, 6, "other", None, "isa:551"),     # FIFO_CNT TX count 7 at FIFO_DEPTH 6
    ("0240000000", "80fd5a0020", U, U, "other", None, "isa:10769"),   # HIF_ERR reserved bit 5
    ("0244000000", "80fd5a1f14", U, U, "other", None, "isa:10810"),   # REC_CFG0 [15:12] must be 0
    ("02800000", "80fd5a12", U, U, "other", None, "isa:10339"),       # unused RA, high byte of a cut word
    ("0301fe00000000000000", "80fc5a5a123412341234", U, U, "other", None, "isa:10604"),   # RDBOOT A + 2 = 512
    ("0280000000", "80fd5a0000", U, U, "accepted", None, None),       # control: unused RA reads 0x0000
    ("0200000000", "80fd5a001f", U, U, "accepted", None, None),       # control: CORE_STAT [4:0]
    ("0235000000", "80fd5aff00", U, U, "accepted", None, None),       # control: DIV_B -256
    ("023a000000", "80fd5a2088", U, U, "accepted", None, None),       # control: PARAM (PCW 8; was 2078 before Q8)
    ("0201000000", "80fd5a0080", U, U, "accepted", None, None),       # control: PC bit 7, PCW unknown
    ("0208000000", "80fd5a0088", U, U, "accepted", None, None),       # control: FIFO_CNT 8 and 8
    ("0244000000", "80fd5a0f14", U, U, "accepted", None, None),       # control: REC_CFG0 reset value
    ("0301fe00000000000000", "80fc5a5a123412340000", U, U, "accepted", None, None),   # control: word at 512 = 0
    # -- W9-QD-Q7 (a) R3-Q3: PARAM and PARAM2 hold build constants (isa:587-603, 10719, 10732-10733) --
    ("023a000000", "80fd5a2977", U, U, "other", None, "isa:603"),     # FIFO_DEPTH 7: 8, or 6 under step 4
    ("023a000000", "80fd5a2968", U, U, "other", None, "isa:543"),     # PCW 6
    ("023a000000", "80fd5a2998", U, U, "other", None, "isa:543"),     # PCW 9
    ("023a000000", "80fd5a2a88", U, U, "other", None, "isa:600"),     # SHD_PRESENT 0b010
    ("023a000000", "80fd5a2988", 7, U, "other", None, "isa:589"),     # PCW 8 to a host that holds pcw 7 (formula)
    ("023a000000", "80fd5a2978", U, U, "other", None, "isa:543"),     # W9-QD-Q8 (a): PCW 7 (CASES4 Q1), pcw unknown
    ("023a000000", "80fd5a2978", 8, U, "other", None, "isa:543"),     # W9-QD-Q8 (a): PCW 7 after the host read 8
    ("023a000000", "80fd5a2986", U, 8, "other", None, "isa:589"),     # FIFO_DEPTH 6 after the host read 8
    ("023b000000", "80fd5a0027", U, U, "other", None, "isa:10733"),   # PARAM2 log2 depth 7
    ("023b000000", "80fd5a0019", U, U, "other", None, "isa:10733"),   # PARAM2 N_CORES - 1 = 1
    ("023a000000", "80fd5a2988", 8, 8, "accepted", None, None),       # control: the RTL's PARAM, as known
    ("023a000000", "80fd5a2986", U, U, "accepted", None, None),       # control: PCW 8, FIFO_DEPTH 6
    ("023a000000", "80fd5a2976", U, U, "other", None, "isa:543"),     # W9-QD-Q8 (a): PCW 7, FIFO_DEPTH 6
    ("023a000000", "80fd5a2788", U, U, "accepted", None, None),       # control: SHD_PRESENT 0b111, INIT_RTL 0
    ("023a000000", "80fd5a2178", U, U, "other", None, "isa:543"),     # CASES3 R3-G2 (PCW 7): other since W9-QD-Q8 (a)
    ("023b000000", "80fd5a0028", U, U, "accepted", None, None),       # control: PARAM2, 256x16 record SRAM
    ("023b000000", "80fd5a0029", U, U, "accepted", None, None),       # control: PARAM2, 512x16
]


def template_frames(mod):
    """W9-QD-Q6 (b): every MISO byte must lie in the set the spec allows for it, given MOSI, S, PCW and FIFO_DEPTH;
    a byte outside reads `other` with the rule's isa line in the why (TEMPLATE_CASES)."""
    out = []
    for mo, mi, pcw, fd, want, wpos, cite in TEMPLATE_CASES:
        a, b = list(bytes.fromhex(mo)), list(bytes.fromhex(mi))
        p = None if pcw == U else pcw
        try:
            if fd == U:
                res, pos, why = mod.classify(a, 8 * len(a), b, p)
            else:
                res, pos, why = mod.classify(a, 8 * len(a), b, p, fifo_depth=fd)
        except TypeError as e:
            out.append("%s/%s fifo=%s: %s" % (mo, mi, fd, e))
            continue
        if res != want or (want == "illegal" and pos != wpos):
            out.append("%s/%s: %s pos=%s, want %s%s" % (mo, mi, res, pos, want, "" if wpos is None else "/%d" % wpos))
        elif cite is not None and not (why and re.search(r"%s(-\d+)?@8d46be978" % cite, why)):
            out.append("%s/%s: why %r does not cite %s (alone or as the start of a range) @8d46be978" % (
                mo, mi, why, cite))
    return out


def main():
    scns = load_scenarios()
    mod = load_host("a")
    total_err = 0
    we = worked_frames(mod)
    print("worked frames (A.14): %s" % ("OK" if not we else "FAIL " + "; ".join(we)))
    total_err += len(we)
    se = s86_frames(mod)
    print("S86 frames (A.6.12): %s" % ("OK" if not se else "FAIL " + "; ".join(se)))
    total_err += len(se)
    be = blind1_frames(mod)
    print("blind round 1 frames (B3 B4 B6 B8): %s" % ("OK" if not be else "FAIL " + "; ".join(be)))
    total_err += len(be)
    xe = xfer_cnt_frames(mod)
    print("XFER CNT frames (isa:10443): %s" % ("OK" if not xe else "FAIL " + "; ".join(xe)))
    total_err += len(xe)
    ae = ack00_frames(mod)
    print("0x00 after ACK whys (W9-QD-Q7 (a), %d): %s" % (len(ACK00_CASES), "OK" if not ae else "FAIL %d: " % len(ae)
                                                            + "; ".join(ae)))
    total_err += len(ae)
    te = template_frames(mod)
    print("template frames (W9-QD-Q6 (b), %d): %s" % (len(TEMPLATE_CASES), "OK" if not te else "FAIL %d: " % len(te)
                                                      + "; ".join(te)))
    total_err += len(te)
    print("scenarios: %d" % len(scns))
    for scn in scns:
        rep, link = run_one(mod, scn)
        rep2, _ = run_one(mod, scn)
        errs = form_errors(scn, rep, link)
        if json.dumps(rep, sort_keys=True) != json.dumps(rep2, sort_keys=True):
            errs.append("two runs differ (not deterministic)")
        counts = {}
        for s in rep["steps"]:
            counts[s["result"]] = counts.get(s["result"], 0) + 1
        print("%-26s steps %3d frames %4d ticks %8d %s %s" % (
            scn["id"], len(rep["steps"]), len(rep["frames"]), link.ticks,
            " ".join("%s=%d" % kv for kv in sorted(counts.items())), "OK" if not errs else "FAIL"))
        for e in errs[:10]:
            print("    " + e)
        total_err += len(errs)
    ce = crc_vectors(mod)
    print("crc vectors (A.10.2): %s" % ("OK" if not ce else "FAIL " + ", ".join(ce)))
    total_err += len(ce)

    # negative controls: each must make the checks go red
    neg_ok = True
    bad = load_host("bad_tcss")
    bad.T_CSS = 7
    rep, link = run_one(bad, scns[0])
    red = form_errors(scns[0], rep, link)
    print("negative control T_CSS=7: %s" % ("red" if red else "GREEN (checker missed it)"))
    neg_ok &= bool(red)
    bad = load_host("bad_tcsw")
    bad.T_CSW = 5
    rep, link = run_one(bad, scns[0])
    red = form_errors(scns[0], rep, link)
    print("negative control T_CSW=5: %s" % ("red" if red else "GREEN (checker missed it)"))
    neg_ok &= bool(red)
    rep, link = run_one(mod, scns[1])
    rep["steps"].pop()
    red = form_errors(scns[1], rep, link)
    print("negative control dropped step: %s" % ("red" if red else "GREEN (checker missed it)"))
    neg_ok &= bool(red)
    rep, link = run_one(mod, scns[1])
    rep["frames"][0]["mosi"] = rep["frames"][0]["mosi"][:-1]
    red = form_errors(scns[1], rep, link)
    print("negative control odd hex: %s" % ("red" if red else "GREEN (checker missed it)"))
    neg_ok &= bool(red)
    rep, link = run_one(mod, scns[1])
    rep["steps"][0]["result"] = "fine"
    red = form_errors(scns[1], rep, link)
    print("negative control bad result word: %s" % ("red" if red else "GREEN (checker missed it)"))
    neg_ok &= bool(red)

    ok = total_err == 0 and neg_ok
    print("SELFCHECK %s (form errors %d, negative controls %s)" % (
        "PASS" if ok else "FAIL", total_err, "all red" if neg_ok else "some green"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
