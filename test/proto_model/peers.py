"""Python peers for the fixed-point replay (fp.py), W3 WP8b step B4 ②. Author-written (ledger class
author-check); calibrated through N9 (c) (n9.py) with channel 2's peer-i2c and peer-spi cases (B6).

Each peer has stimulus(prev_run) -> [(t_ns, pad, level)]: the external levels (pull-ups included) of the pads it
drives for the next pass, computed only from the chip's outputs in prev_run (None on the first pass: the peer has
seen nothing and keeps its lines released / idle). Every reaction at time t depends only on chip outputs before t
(causal), which is what makes the replay converge (fp.py).

I2cSlavePeer (chip = I2C master; W-11..W-16, R5/R6). The bus is the wired-AND of the chip's pull-downs of the
previous pass (pm.pull_trace) and the peer's own pulls of this pass, evaluated in time order:
  - START: SDA falls while SCL is high (SCL high before and after); STOP: SDA rises while SCL is high. A START
    with no STOP since the last START is an Sr. Either resets the byte state.
  - The first byte after a START is the address and R/W, sampled at the 8 SCL rises. At the SCL fall after
    the 8th bit the peer pulls SDA (ACK) if the address matches and `ack(n)` says so for byte n (n counts the
    bytes of the transfer from 0 = the address byte), else leaves it released (NACK). It releases after the
    9th clock's fall.
  - Write (R/W = 0): data bytes sampled at the rises, ACKed by the same rule; received bytes are recorded.
  - Read (R/W = 1): after the address ACK the peer puts `read_data` bits (MSB first) on SDA, each hd_ns after
    the SCL fall that ends the previous clock; after 8 bits it releases SDA for the master's ACK, samples it at
    the 9th rise, and continues on ACK or stops on NACK.
  - Every peer SDA change is made hd_ns after an SCL fall (data hold; tVD;DAT max 0.9 / 3.45 us), so it is
    inside the low phase while the chip's tLOW exceeds hd_ns + tSU;DAT.
  - Stretching: stretch = {f: ns}. f numbers the bus SCL falls after a START or Sr: f = 0 is the fall that
    follows the START condition, f = 9*m + i + 1 the fall that ends bit i (0-7 data, 8 = the ACK bit) of byte
    m (m = 0 is the address byte). At fall f the peer pulls SCL at that fall and releases it ns later. A peer
    SDA change made for the next bit comes hd_ns after the fall, so the setup before the release is ns -
    hd_ns, which must be at least 400 (Fm) / 1250 (Sm) ns (isa:9411-9415; checked in __init__).
  - tokens: the transaction as seen on the bus, in the N6 token form (S, Sr, P, AW:xx, AR:xx, DW:xx, DR:xx,
    A, N), of the last pass computed.
SpiMisoPeer (chip = SPI master; W-09, W-10, R4). The peer drives MISO only (CS_n, SCK, MOSI are the chip's,
pm.drive_trace; a line the chip does not drive counts as high = idle, as with a pull-up). Inside every CS-low
interval (closed, ruling N4-2) the SCK edges are numbered from 0; edge 2b is the leading and 2b+1 the trailing
edge of bit b. The launching edge of bit b is: CPHA 0, edge 2b-1 (the CS fall for b = 0; ruling PS-1 for the
first bit of a later word); CPHA 1, edge 2b. MISO carries the complement of bit b from its launching edge and
the bit from launch + (h - 2) cycles (the latest start the window of isa:9356-9364 allows; the "G-C slave
model") until the next launching edge. After the last bit MISO keeps the last bit (ruling PS-2: not judged).
Words are taken in order from `words` across CS-low intervals (word_bits each; msb-first or lsb-first); bits
beyond the list are 0.
"""
import pm

T_SU_STRETCH = {"Sm": 1250, "Fm": 400}     # isa:9411-9415 (tr max + tSU;DAT)
T_SU_DAT = {"Sm": 250, "Fm": 100}          # isa:9530


class I2cSlavePeer:
    def __init__(self, scl_j, sda_j, mode, address, ack=None, read_data=b"", stretch=None, hd_ns=300):
        if mode not in T_SU_STRETCH:
            raise ValueError("mode must be Sm or Fm")
        self.scl_j, self.sda_j, self.mode, self.address = scl_j, sda_j, mode, address
        self.ack = ack or (lambda n: True)
        self.read_data = bytes(read_data)
        self.stretch = dict(stretch or {})
        self.hd_ns = hd_ns
        for c, ns in self.stretch.items():
            if ns - hd_ns < T_SU_STRETCH[mode]:
                raise ValueError(f"stretch of clock {c}: {ns} ns leaves {ns - hd_ns} ns of data setup before the "
                                 f"release, below {T_SU_STRETCH[mode]} ns ({mode})")
        self.tokens, self.received = [], []

    def stimulus(self, prev):
        scl, sda = f"uio_in_{self.scl_j}", f"uio_in_{self.sda_j}"
        if prev is None or prev.wave is None:
            self.tokens, self.received = [], []
            return [(0, scl, 1), (0, sda, 1)]
        chip_scl = pm.pull_trace(prev.wave, self.scl_j)
        chip_sda = pm.pull_trace(prev.wave, self.sda_j)
        return self._simulate(chip_scl, chip_sda, prev.wave.end_time, scl, sda)

    def _simulate(self, chip_scl, chip_sda, end, scl_pad, sda_pad):
        chip_times = sorted({t for t, _ in chip_scl} | {t for t, _ in chip_sda})
        pend = []                        # scheduled peer actions: (t, line, pull)
        p = {"scl": 0, "sda": 0}         # the peer's own pulls
        out = {"scl": [(0, 1)], "sda": [(0, 1)]}
        st = {"state": "idle", "bits": [], "clock": -1, "rw": 0, "byte_n": 0, "match": False, "acking": False,
              "rd_bit": 0, "rd_byte": 0, "phase": "data"}
        self.tokens, self.received = [], []
        bus_prev = (1, 1)

        def bus_at(t):
            cs, cd = pm.value_at(chip_scl, t), pm.value_at(chip_sda, t)
            return (0 if cs or p["scl"] else 1, 0 if cd or p["sda"] else 1)

        def set_pull(t, line, v):
            if p[line] != v:
                p[line] = v
                lv = 1 - v
                if out[line][-1][0] == t:
                    out[line][-1] = (t, lv)
                    if len(out[line]) > 1 and out[line][-2][1] == lv:
                        out[line].pop()
                elif out[line][-1][1] != lv:
                    out[line].append((t, lv))

        def schedule(t, line, v):
            pend.append((t, line, v))

        def put_bit(t_fall):
            byte = self.read_data[st["rd_byte"]] if st["rd_byte"] < len(self.read_data) else 0xFF
            bit = (byte >> (7 - st["rd_bit"])) & 1
            schedule(t_fall + self.hd_ns, "sda", 0 if bit else 1)

        t, ci = -1, 0
        while True:
            while ci < len(chip_times) and chip_times[ci] <= t:
                ci += 1
            nxt = ([chip_times[ci]] if ci < len(chip_times) else []) + [a[0] for a in pend if a[0] > t]
            if not nxt:
                break
            t = min(nxt)
            if t > end:
                break
            for a in sorted([a for a in pend if a[0] == t], key=lambda a: a[1]):
                set_pull(t, a[1], a[2])
            pend[:] = [a for a in pend if a[0] != t]
            bus = bus_at(t)
            scl_b, sda_b = bus
            scl_p, sda_p = bus_prev
            if sda_b != sda_p and scl_b == 1 and scl_p == 1:
                if sda_b == 0:       # START or Sr
                    self.tokens.append("Sr" if st["state"] != "idle" else "S")
                    st.update(state="addr", bits=[], clock=-1, byte_n=0, match=False, phase="data")
                    pend[:] = [a for a in pend if a[1] != "sda"]
                else:                # STOP
                    self.tokens.append("P")
                    st.update(state="idle", bits=[])
                    pend[:] = [a for a in pend if a[1] != "sda"]
            if scl_b == 1 and scl_p == 0 and st["state"] != "idle":          # SCL rise: sample
                if st["phase"] == "data" and st["state"] in ("addr", "write"):
                    st["bits"].append(sda_b)
                elif st["phase"] == "ack" and st["state"] == "read":
                    st["master_ack"] = sda_b
                    self.tokens.append("A" if sda_b == 0 else "N")
            if scl_b == 0 and scl_p == 1 and st["state"] != "idle":          # SCL fall: act
                st["clock"] += 1
                c = st["clock"]
                if c in self.stretch:
                    set_pull(t, "scl", 1)
                    schedule(t + self.stretch[c], "scl", 0)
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
                        schedule(t + self.hd_ns, "sda", 1)
                    self.tokens.append("A" if ack else "N")
                    st.update(phase="ack", acking=ack, bits=[])
                elif st["phase"] == "ack" and st["state"] in ("addr", "write"):
                    acked = st["acking"]
                    st["byte_n"] += 1
                    if acked and st["state"] == "addr" and st["rw"] == 1:
                        st.update(state="read", phase="data", rd_bit=0, rd_byte=0)
                        put_bit(t)
                    else:
                        schedule(t + self.hd_ns, "sda", 0)
                        st.update(state="write" if acked else "nack", phase="data", bits=[])
                elif st["state"] == "read" and st["phase"] == "data":
                    st["rd_bit"] += 1
                    if st["rd_bit"] == 8:
                        byte = self.read_data[st["rd_byte"]] if st["rd_byte"] < len(self.read_data) else 0xFF
                        self.tokens.append(f"DR:{byte:02X}")
                        schedule(t + self.hd_ns, "sda", 0)
                        st["phase"] = "ack"
                    else:
                        put_bit(t)
                elif st["state"] == "read" and st["phase"] == "ack":
                    st["rd_byte"] += 1
                    st["byte_n"] += 1
                    if st.get("master_ack", 1) == 0:
                        st.update(phase="data", rd_bit=0)
                        put_bit(t)
                    else:
                        st.update(state="nack", phase="data")
            bus_prev = bus
        ev = []
        for line, pad in (("scl", scl_pad), ("sda", sda_pad)):
            ev += pm.events_to_pads(out[line], pad)
        return ev


def _edges_in(sck, t0, t1):
    """SCK change times in the closed interval [t0, t1]."""
    return [t for t, _ in sck[1:] if t0 <= t <= t1]


class SpiMisoPeer:
    def __init__(self, sck_j, cs_j, miso_j, cpol, cpha, word_bits, bit_order, h_cycles, clk_ns, words):
        if word_bits not in (8, 16) or bit_order not in ("msb-first", "lsb-first") or h_cycles < 2:
            raise ValueError("bad SPI peer configuration")
        self.sck_j, self.cs_j, self.miso_j = sck_j, cs_j, miso_j
        self.cpol, self.cpha, self.w, self.order = cpol, cpha, word_bits, bit_order
        self.h, self.clk_ns, self.words = h_cycles, clk_ns, list(words)
        self.windows = []   # (bit index, value, window start ns, next launch ns or None) of the last pass

    def _bit(self, b):
        wi, i = divmod(b, self.w)
        word = self.words[wi] if wi < len(self.words) else 0
        k = (self.w - 1 - i) if self.order == "msb-first" else i
        return (word >> k) & 1

    @staticmethod
    def _level(drive, idle=1):
        """push-pull drive trace -> line level (an undriven line counts as idle high)."""
        out = []
        for t, v in drive:
            lv = idle if v is None else v
            if not out or out[-1][1] != lv:
                out.append((t, lv))
        return out

    def stimulus(self, prev):
        pad = f"uio_in_{self.miso_j}"
        self.windows = []
        if prev is None or prev.wave is None:
            return [(0, pad, 1 - self._bit(0))]
        sck = self._level(pm.drive_trace(prev.wave, self.sck_j), idle=self.cpol)
        cs = self._level(pm.drive_trace(prev.wave, self.cs_j), idle=1)
        end = prev.wave.end_time
        intervals, t_fall = [], None
        for t, v in cs:
            if v == 0 and t_fall is None:
                t_fall = t
            elif v == 1 and t_fall is not None:
                intervals.append((t_fall, t))
                t_fall = None
        if t_fall is not None:
            intervals.append((t_fall, end))
        out = [(0, 1 - self._bit(0))]
        dly = (self.h - 2) * self.clk_ns
        b = 0
        for t0, t1 in intervals:
            edges = _edges_in(sck, t0, t1)
            nbits = len(edges) // 2
            launches = []
            for k in range(nbits):
                if self.cpha == 0:
                    launches.append(t0 if k == 0 else edges[2 * k - 1])
                else:
                    launches.append(edges[2 * k])
            for k, tl in enumerate(launches):
                bit = self._bit(b + k)
                nxt = launches[k + 1] if k + 1 < len(launches) else None
                for tt, v in ((tl, 1 - bit), (tl + dly, bit)):
                    if out[-1][0] == tt:
                        out[-1] = (tt, v)
                    elif out[-1][1] != v:
                        out.append((tt, v))
                self.windows.append((b + k, bit, tl + dly, nxt))
            b += nbits
        cleaned = []
        for t, v in out:
            if cleaned and cleaned[-1][1] == v:
                continue
            cleaned.append((t, v))
        return pm.events_to_pads(cleaned, pad)
