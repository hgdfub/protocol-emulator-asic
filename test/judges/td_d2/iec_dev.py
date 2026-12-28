#!/usr/bin/env python3
"""W11-JUDGE-D2 serial bus device model (docs/plans/w11/judge-d2/PROFILE.md §3.6): one device on the bench that
listens and talks with the row's timing values. An agent of d2sim / d2bench (open-drain lines "atn", "clk", "data";
source "peer"; io.set(line, True) pulls). Written from the PROFILE (§3.4, PRG Figure 6-4), blind to any firmware.

PROFILE r2 (fix 1), §3.6: the device answers ATN `tat` after the ATN fall and takes no notice of CLK before. When it
answers and finds CLK released although the controller has held CLK low at some time since the ATN fall (the CLK
line was low while the device itself did not pull it), it takes that for the controller's ready to send, as a device
that reads the level of CLK does, and goes on. (The r1 model waited there for a CLK pull that never came, and the
row hung to its budget.) Whether the controller was allowed to be that early is rule C3 and the judge's business,
not the model's. If the controller has not pulled CLK since the ATN fall, the device waits for that pull first, as
in r1: a released CLK before the controller's CLK pull is not a ready to send.

report (rep): {"recv": [[byte, atn, eoi]], "sent": [[byte, eoi]], "notes": [...], "done": True, "error": None}"""
import iec_spec as sp

US = 1000


class Abort(Exception):
    """ATN changed while the device was waiting"""


def watch(io, shared):
    """a second agent of the device: notes the time of every ATN fall (T_AT counts from the fall, whatever the
    device is doing at that moment)"""
    while True:
        yield ("edge", "atn", 0, None)
        shared["t_atn"] = io.now()


def watch_clk(io, shared):
    """a third agent of the device (r2): notes the level of the CLK line at its start and every change, as
    (ns, level)"""
    shared["clk"].append((io.now(), io.get("clk")))
    while True:
        to = 1 - shared["clk"][-1][1]
        yield ("edge", "clk", to, None)
        shared["clk"].append((io.now(), to))


def level_at(changes, t):
    """the value of a change list [(ns, value)] at time t (a change at t counts)"""
    v = changes[0][1]
    for tc, vc in changes:
        if tc > t:
            break
        v = vc
    return v


def agents(make_io, row, rep):
    """[(name, generator, io)] of the device: make_io() gives a new io of the source 'peer'"""
    shared = {"t_atn": None, "clk": [(0, 1)], "own": [(0, False)]}
    io1, io2, io3 = make_io(), make_io(), make_io()
    return [("device-atn", watch(io1, shared), io1), ("device-clk", watch_clk(io3, shared), io3),
            ("device", run(io2, row, rep, shared), io2)]


def run(io, row, rep, shared):
    rep.update({"recv": [], "sent": [], "notes": [], "done": True, "error": None})
    if row["dev"] is None:
        return
        yield  # noqa: unreachable - makes this a generator
    T = {k: max(1, v * US) for k, v in row["t"].items()}
    dev = row["dev"]
    st = {"listening": False, "armed": False, "n": 0}

    def low(line):
        return io.get(line) == 0

    def clk(pull):
        """the device's own CLK pull, noted for ctl_low()"""
        io.set("clk", pull)
        if shared["own"][-1][1] != pull:
            shared["own"].append((io.now(), pull))

    def ctl_low(t0):
        """True if the controller has held CLK low at some time from t0 to now: the CLK line was low at a time at
        which the device itself did not pull CLK"""
        now = io.now()
        times = {t0} | {t for t, _ in shared["clk"] if t0 < t < now} | {t for t, _ in shared["own"] if t0 < t < now}
        return any(level_at(shared["clk"], t) == 0 and not level_at(shared["own"], t) for t in sorted(times))

    def wait(pred, tmo=None):
        ok = yield ("level", pred, tmo)
        return ok

    def recv_byte(atn_mode):
        """one byte as a listener; DATA is pulled by the device on entry. -> "byte" | "atn" (ATN changed)"""
        yield from wait(lambda: io.get("clk") == 1 or low("atn") != atn_mode)
        if low("atn") != atn_mode:
            return "atn"
        atn = 1 if low("atn") else 0
        yield ("delay", T["th"])
        io.set("data", False)                                  # ready for data
        ok = yield ("edge", "clk", 0, T["tye"] - 1)
        eoi = 0
        if not ok:
            yield ("delay", 1)
            io.set("data", True)                               # EOI response
            yield ("delay", T["tei"])
            io.set("data", False)
            eoi = 1
            yield ("edge", "clk", 0, None)
        v = 0
        for i in range(8):
            yield ("edge", "clk", 1, None)
            v |= io.get("data") << i
            yield ("edge", "clk", 0, None)
        st["n"] += 1
        if row["noack"] == st["n"]:
            rep["notes"].append(f"byte {st['n']} (0x{v:02X}) not acknowledged (noack)")
            yield from wait(lambda: False)
        if not (atn or st["listening"]):
            rep["notes"].append(f"data byte 0x{v:02X} while not the listener: not acknowledged")
            yield from wait(lambda: low("atn"))
            return "atn"
        yield ("delay", T["tf"])
        io.set("data", True)                                   # data accepted
        rep["recv"].append([v, atn, eoi])
        if atn:
            if v == 0x20 | dev:
                st["listening"] = True
            elif v == 0x3F:
                st["listening"] = False
            elif v == 0x40 | dev:
                st["armed"] = True
            elif v == 0x5F or 0x40 <= v < 0x5F:
                st["armed"] = False
        return "byte"

    def talk():
        """after the ATN rise with TALK armed: the turnaround, then the bytes of say. -> when ATN falls or done"""
        yield ("delay", 1)
        io.set("data", False)
        yield from wait(lambda: io.get("clk") == 1 or low("atn"))
        if low("atn"):
            return
        yield ("delay", T["tdc"])
        clk(True)                                              # the device acknowledges it is the talker
        yield ("delay", T["tda"])
        clk(False)                                             # talker ready to send
        if row["mute"]:
            return
        say = row["say"]
        for j, b in enumerate(say):
            last = j == len(say) - 1
            yield from wait(lambda: io.get("data") == 1 or low("atn"))
            if low("atn"):
                clk(False)
                return
            if last:
                yield ("edge", "data", 0, None)
                yield ("edge", "data", 1, None)
                yield ("delay", T["try"])
            else:
                yield ("delay", T["tne"])
            clk(True)
            for i in range(8):
                io.set("data", not (b >> i) & 1)
                yield ("delay", T["ts"])
                clk(False)
                yield ("delay", T["tv"])
                clk(True)
            io.set("data", False)
            yield from wait(lambda: io.get("data") == 0)
            rep["sent"].append([b, 1 if last else 0])
            yield ("delay", T["tfr"] if last else T["tbb"])
            clk(False)

    while True:
        yield from wait(lambda: low("atn"))
        yield ("delay", 1)                                     # the ATN watcher has noted the fall by now
        t_atn = shared["t_atn"] if shared["t_atn"] is not None else io.now()
        d = t_atn + T["tat"] - io.now()
        if d > 0:
            yield ("delay", d)
        clk(False)
        io.set("data", True)                                   # the ATN response
        # the controller holds CLK low under ATN (C1): wait for its CLK pull if it has not come yet; r2: if it
        # has come and CLK is released again, that is a ready to send given before this answer: go on
        yield from wait(lambda: low("clk") or not low("atn") or ctl_low(t_atn))
        if low("atn") and not low("clk"):
            rep["notes"].append(f"CLK found released at the answer ({io.now()} ns) to the ATN fall at {t_atn} ns: "
                                f"taken as ready to send")
        while True:                                            # command bytes under ATN
            r = yield from recv_byte(True)
            if r == "atn":
                break
        if low("atn"):
            continue
        if st["armed"]:
            yield from talk()
            st["armed"] = False
            continue
        if not st["listening"]:
            yield ("delay", 1)
            io.set("data", False)
            continue
        while True:                                            # data bytes as the listener
            r = yield from recv_byte(False)
            if r == "atn":
                break
