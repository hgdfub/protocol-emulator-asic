#!/usr/bin/env python3
"""W11-JUDGE-D2 serial bus reference controller (docs/plans/w11/judge-d2/PROFILE.md §3.8): a controller written from
§3.5 with the C64's habits, an agent of d2sim / d2bench (open-drain lines "atn", "clk", "data"; source "chip"
offline, a bench source in the peer calibration). It shows that the device model drives what each row says, gives
the row's duration, and with its knobs writes the bad controllers of the calibration. Not a judge of the chip.

Knobs (ns; defaults = a good controller): atn_wait (1,000,000: looks at DATA that long after the ATN fall), ts, tv
(70,000 / 20,000; 20,000 / 20,000 for rate=fast), tne 40,000, tbb 100,000, tr 20,000, ttk 30,000, th 50,000 (ready
for data after the talker's ready to send), tye 250,000 (EOI decision and response), tei 60,000, tf 20,000, tfr
60,000, try_ 30,000, idle 60,000 (CLK released after the ATN rise of an IDLE byte), nodev_rel 1 (ATN released that
long after the look), clk_lead 0 (CLK pulled that long after ATN), late_data (None; NS: DATA pulled NS after the ATN
rise of a turnaround instead of before it), early_data (None; NS: DATA set NS before CLK is pulled for bit 0),
flip (None; (byte number, bit): sends that bit inverted), no_eoi (True: answers no EOI), rtmo 256,000 (after an
EOI response without a byte: gives up), go_after_nodev (True: sends on after device not present).
Knobs added for PROFILE r2 (fix 1; how the controller decides after an ATN fall, and what it does after an IDLE
byte; defaults = the controller above): go_low (None; NS: from NS after the ATN fall it goes on as soon as the DATA
line is low, whenever that low began: the controller of the firmware's RTL run 1; device not present if DATA is
still high atn_wait after the ATN fall), go_fall (False; True: it goes on when it sees the DATA line fall after
the ATN fall, and where none comes looks at DATA once atn_wait after the ATN fall: the earliest controller C2 and
C3 of r2 allow), rts_at (None; NS: ready to send exactly NS after the ATN fall, DATA not looked at), idle_hold
(None; NS: pulls DATA at the ATN rise of an IDLE byte and releases it NS after the data accepted), idle_keep (True:
keeps CLK pulled after an IDLE byte). A row line can set go_low, go_fall, idle and idle_hold with the switch
ref=KNOB:US[,KNOB:US] (iec_spec.parse_row; microseconds; go_fall:1): the bench's peer calibration then runs this
controller (lists/hostcal-iec-ref.txt). The row's duration D is always the default controller's (iec_synth).
Knobs added for fix 2 (the wrong controllers of the enumeration d2enum.py; defaults = the controller above): at
({(step number, knob): ns}: that timing knob (atn_wait, ts, tv, tne, try_, tbb, tr, ttk, th, tye, tei, tf, tfr,
idle) while that one step of the row is in hand, the bytes received after its turnaround included), eoi_xor (a set
of step numbers whose EOI signalling is inverted), deaf (True: device not present whatever DATA shows).
Knobs added for the first correction of the drive-permission table (2026-12-23; defaults = the controller above):
d7_hold (0; NS: after bit 7 DATA is released NS after the CLK pull that ends the bit, not with it: a device that
accepts the byte sooner finds the pull of a 0 in bit 7 still on), turn_take (None; NS: in a turnaround DATA is
pulled NS after the controller saw data accepted, instead of 1 ns before the ATN release), turn_drop (None; (A, B):
in a turnaround DATA is released again A ns after the controller saw data accepted and pulled again B ns after it).
Knobs added for list repair 2 (2026-12-23; the wrong controllers of the second blind round that show only at a later
visit of a state; defaults = the controller above): tf_wait (1,000,000: gives up that long after bit 7 without data
accepted, C8), eoi_stuck (True: once a byte has come with EOI, the first byte of every later turn is stored with the
EOI mark and the controller stops listening after it), rx_max (None; N: the controller does not accept the byte
after the N-th received byte of the run and stops listening), rtmo_later (None; NS: from the second EOI response of
the run on, the wait for the byte after the response is NS instead of rtmo).
report: {"rx": [items], "words": [REF_RX words], "end": ..., "t_end": ns, "done": True, "error": None}"""
import iec_spec as sp

US = 1000
DEFK = {"atn_wait": 1000 * US, "ts": None, "tv": 20 * US, "tne": 40 * US, "tbb": 100 * US, "tr": 20 * US,
        "ttk": 30 * US, "th": 50 * US, "tye": 250 * US, "tei": 60 * US, "tf": 20 * US, "tfr": 60 * US,
        "try_": 30 * US, "idle": 60 * US, "nodev_rel": 1, "clk_lead": 0, "late_data": None, "early_data": None,
        "flip": None, "no_eoi": False, "rtmo": 256 * US, "go_after_nodev": False, "start": 2000,
        "go_low": None, "go_fall": False, "rts_at": None, "idle_hold": None, "idle_keep": False,
        "at": {}, "eoi_xor": (), "deaf": False,
        "d7_hold": 0, "turn_take": None, "turn_drop": None,
        "tf_wait": sp.TF_MAX, "eoi_stuck": False, "rx_max": None, "rtmo_later": None}


def run(io, row, rep, knobs=None):
    k = dict(DEFK)
    for name, us in (row.get("ref") or {}).items():              # the row's ref= switch (microseconds)
        k[name] = bool(us) if name == "go_fall" else us * US
    k.update(knobs or {})
    if k["ts"] is None:
        k["ts"] = 20 * US if row["rate"] == "fast" else 70 * US
    rep.update({"rx": [], "words": [], "end": None, "done": False, "error": None})
    st = {"atn": False, "t_ack": None, "n": 0, "si": 0, "nrx": 0, "neoi": 0, "had_eoi": False}

    def kk(name):
        """the knob for the step in hand"""
        return k["at"].get((st["si"], name), k[name])

    def item(*it):
        rep["rx"].append(tuple(it))

    def send(byte, eoi):
        """-> True, or False on a frame error"""
        if st["t_ack"] is not None:
            d = st["t_ack"] + kk("tbb") - io.now()
            if d > 0:
                yield ("delay", d)
        else:
            yield ("delay", 1)
        io.set("clk", False)                                   # ready to send
        yield ("level", lambda: io.get("data") == 1, None)
        if eoi:
            yield ("edge", "data", 0, None)
            yield ("edge", "data", 1, None)
            yield ("delay", kk("try_"))
        else:
            yield ("delay", kk("tne"))
        if k["early_data"] is not None:
            b0 = (byte ^ (1 if k["flip"] == (st["n"], 0) else 0)) & 1
            io.set("data", not b0)
            yield ("delay", k["early_data"])
        io.set("clk", True)
        for i in range(8):
            b = (byte >> i) & 1
            if k["flip"] == (st["n"], i):
                b ^= 1
            io.set("data", not b)
            yield ("delay", kk("ts"))
            io.set("clk", False)
            yield ("delay", kk("tv"))
            io.set("clk", True)
        if k["d7_hold"]:
            yield ("delay", k["d7_hold"])
        io.set("data", False)
        st["n"] += 1
        ok = yield ("level", lambda: io.get("data") == 0, k["tf_wait"])
        if not ok:
            return False
        st["t_ack"] = io.now()
        return True

    def receive():
        """bytes from the talking device until EOI. -> "eoi" | "rtmo" | "full" """
        nturn = 0
        while True:
            yield ("level", lambda: io.get("clk") == 1, None)   # talker ready to send
            yield ("delay", kk("th"))
            io.set("data", False)                              # ready for data
            ok = yield ("edge", "clk", 0, kk("tye") - 1)
            eoi = False
            if not ok:
                if k["no_eoi"]:
                    yield ("edge", "clk", 0, None)
                else:
                    yield ("delay", 1)
                    io.set("data", True)
                    yield ("delay", kk("tei"))
                    io.set("data", False)
                    eoi = True
                    st["neoi"] += 1
                    later = k["rtmo_later"] is not None and st["neoi"] > 1
                    ok = yield ("edge", "clk", 0, k["rtmo_later"] if later else k["rtmo"])
                    if not ok:
                        return "rtmo"
            v = 0
            for i in range(8):
                yield ("edge", "clk", 1, None)
                v |= io.get("data") << i
                yield ("edge", "clk", 0, None)
            if k["rx_max"] is not None and st["nrx"] >= k["rx_max"]:
                return "full"                                  # the byte is not accepted
            first_of_turn, nturn = nturn == 0, nturn + 1
            if k["eoi_stuck"] and st["had_eoi"] and first_of_turn:
                eoi = True                                     # the last-byte flag of an earlier turn is still set
            st["nrx"] += 1
            st["had_eoi"] = st["had_eoi"] or eoi
            yield ("delay", kk("tf"))
            io.set("data", True)                               # data accepted
            st["t_ack"] = io.now()
            item("data", v, eoi)
            if eoi:
                yield ("delay", kk("tfr"))
                io.set("data", False)
                return "eoi"

    def release_all():
        io.set("atn", False)
        io.set("clk", False)
        io.set("data", False)

    def sequence():
        for si, s in enumerate(row["steps"]):
            tags = s["tags"]
            st["si"] = si
            if "atn" in tags and not st["atn"]:
                yield ("delay", 1)
                io.set("atn", True)
                io.set("data", False)
                if k["clk_lead"]:
                    yield ("delay", k["clk_lead"])
                io.set("clk", True)
                st["atn"], st["t_ack"] = True, None
                t_look = io.now() - k["clk_lead"] + kk("atn_wait")
                if k["rts_at"] is not None:                    # ready to send at a fixed time, DATA not looked at
                    yield ("delay", k["rts_at"] - k["clk_lead"] - 1)
                    present = True
                elif k["go_low"] is not None:                  # on as soon as DATA is low, however old that low is
                    yield ("delay", k["go_low"] - k["clk_lead"] - 1)
                    present = yield ("level", lambda: io.get("data") == 0, t_look - io.now())
                elif k["go_fall"]:                             # on at a DATA fall seen after the ATN fall
                    present = yield ("edge", "data", 0, t_look - io.now())
                    present = present or io.get("data") == 0
                else:                                          # the C64: one look after the wait (KRN L44-L49)
                    yield ("delay", kk("atn_wait") - k["clk_lead"])
                    present = io.get("data") == 0
                if k["deaf"]:
                    present = False
                if not present:                                # device not present
                    yield ("delay", k["nodev_rel"])
                    release_all()
                    st["atn"] = False
                    item("mark", sp.MARK_NODEV)
                    if not k["go_after_nodev"]:
                        return "nodev"
                    yield ("delay", 100 * US)
                    io.set("clk", True)
            ok = yield from send(s["byte"], ("eoi" in tags) != (si in k["eoi_xor"]))
            if not ok:
                yield ("delay", 1)
                release_all()
                item("mark", sp.MARK_FRAME)
                return "frame"
            if "rel" in tags:
                if "turn" in tags and k["late_data"] is None:
                    ev = [(kk("tr") - 1 if k["turn_take"] is None else k["turn_take"], True)]
                    if k["turn_drop"] is not None:
                        ev += [(k["turn_drop"][0], False), (k["turn_drop"][1], True)]
                    t = 0
                    for at, val in sorted(ev):
                        if at > t:
                            yield ("delay", at - t)
                            t = at
                        io.set("data", val)
                    if kk("tr") > t:
                        yield ("delay", kk("tr") - t)
                else:
                    yield ("delay", kk("tr"))
                io.set("atn", False)
                st["atn"] = False
                if "turn" in tags:
                    if k["late_data"] is not None:
                        yield ("delay", k["late_data"])
                        io.set("data", True)
                        yield ("delay", kk("ttk") - k["late_data"])
                    else:
                        yield ("delay", kk("ttk"))
                    io.set("clk", False)
                    yield ("edge", "clk", 0, None)             # the device acknowledges it is the talker
                    r = yield from receive()
                    if r == "rtmo":
                        yield ("delay", 1)
                        io.set("data", False)
                        item("mark", sp.MARK_RTMO)
                    st["t_ack"] = None
                elif "idle" in tags:
                    if k["idle_hold"] is not None:
                        io.set("data", True)
                    yield ("delay", kk("idle"))
                    if not k["idle_keep"]:
                        io.set("clk", False)
                    if k["idle_hold"] is not None:
                        d = st["t_ack"] + k["idle_hold"] - io.now()
                        if d > 0:
                            yield ("delay", d)
                    io.set("data", False)
                    st["t_ack"] = None
                    item("mark", sp.MARK_OK)
        return "end"

    yield ("delay", k["start"])
    rep["end"] = yield from sequence()
    items = []
    for it in rep["rx"]:
        if it[0] == "data":
            items += [("data", it[1])] + ([("mark", sp.MARK_EOI)] if it[2] else [])
        else:
            items.append(("mark", it[1]))
    rep["words"] = sp.ref_rx_words(items)
    yield ("delay", 1)
    rep["t_end"] = io.now()
    rep["done"] = True
