#!/usr/bin/env python3
"""W11-JUDGE-D2 SD reference host (docs/plans/w11/judge-d2/PROFILE.md §2.7): a host written from §2.4, an agent of
d2sim / d2bench (lines "clk", "cmd"; source "chip" offline, a bench source in the peer calibration). It shows that
the card model drives what each row says, gives the row's duration, and with its knobs writes the bad hosts of the
calibration. It is not a judge of the chip. Written from the PROFILE, blind to any firmware.

Knobs (K; defaults = a good host): period (ns, from the row's rate), pre (80 rises before CMD0), nrc (8 rises
between a response and the next start bit), ncc (8 after CMD0), tmo (65 rises without a start bit = no response),
tail (8 rises after the end), rel_fall (CMD released at this fall after the end-bit rise, 1), setup (None: CMD
changes at the fall; NS: that many ns before the rise), hold (None; NS: CMD changes NS after the rise before),
crc_xor ({command number in the run from 0: xor on the CRC7}), arg41_xor (xor on the argument of the second and
later CMD41), go_on (True: ignores a bad verdict), extra (a command (idx, arg) sent after the end), sample_at
("rise"; NS: response bits read NS after the fall), low (ns of the low phase, default half), hcs_v1 (0),
end_bit (1), drive_idle (True: CMD driven 1 between tokens outside the response windows; False: released).
Knobs added for fix 2 (the wrong hosts of the enumeration d2enum.py; defaults = the host above): tok_xor ({command
number: 48-bit mask xored on that token, bit 47 = the start bit}), at ({(command number, knob): value}: that knob
(nrc, ncc, tmo, rel_fall, setup, hold) for that one command only), mis ({(command index, what the response is:
"ok" | "none" | "crc" | "echo"): (the record pushed or None for no record, what the host acts on)}), echo_first
(True: the echo of an R7 is checked before its CRC7), extra_round (N: N more rounds of CMD55 + ACMD41 after the
card said ready), hcs_v2 (1: HCS after an answered CMD8).
Knob added for list repair 2 (a wrong host that shows only at a later visit; default = the host above): arg_xor
({command number: mask xored on that command's argument, the CRC7 right for the changed argument}).
report: {"rx": [words in sd_spec.REF_FORMAT], "end": ..., "t_end": ns, "done": True, "error": None}"""
import sd_spec as sp

DEFK = {"pre": 80, "nrc": 8, "ncc": 8, "tmo": 65, "tail": 8, "rel_fall": 1, "setup": None, "hold": None,
        "crc_xor": {}, "arg41_xor": 0, "go_on": False, "extra": None, "sample_at": "rise", "low": None,
        "hcs_v1": 0, "end_bit": 1, "drive_idle": True, "start": 2000, "stop_after": None,
        "tok_xor": {}, "at": {}, "mis": {}, "echo_first": False, "extra_round": 0, "hcs_v2": 1, "arg_xor": {}}


def run(io, row, rep, knobs=None):
    k = dict(DEFK)
    k.update(knobs or {})
    per = k.get("period") or sp.PERIOD[row["rate"]]
    low = k["low"] or per // 2
    high = per - low
    fmt = sp.REF_FORMAT
    rep.update({"rx": [], "end": None, "done": False, "error": None, "n_cmd": 0})
    st = {"n": 0}

    def kk(name):
        """the knob for the command in hand (the last one sent)"""
        return k["at"].get((st["n"] - 1, name), k[name])

    def period(at_fall=None, before_rise=None, after_rise=None, sample=True):
        io.set("clk", 0)
        if at_fall:
            at_fall()
        v = None
        if before_rise:
            yield ("delay", low - before_rise[0])
            before_rise[1]()
            yield ("delay", before_rise[0])
        elif k["sample_at"] != "rise" and sample:
            yield ("delay", k["sample_at"])
            v = io.get("cmd")
            yield ("delay", low - k["sample_at"])
        else:
            yield ("delay", low)
        if v is None:
            v = io.get("cmd")
        io.set("clk", 1)
        if after_rise:
            yield ("delay", after_rise[0])
            after_rise[1]()
            yield ("delay", high - after_rise[0])
        else:
            yield ("delay", high)
        return v

    def idle(n):
        for _ in range(n):
            yield from period()

    def send(idx, arg):
        bits = sp.cmd_token(idx, arg ^ k["arg_xor"].get(st["n"], 0))
        x = k["crc_xor"].get(st["n"], 0)
        if x:
            bits = bits[:40] + sp.to_bits(sp.from_bits(bits[40:47]) ^ x, 7) + [1]
        bits[47] = k["end_bit"]
        m = k["tok_xor"].get(st["n"], 0)
        if m:
            bits = [b ^ ((m >> (47 - i)) & 1) for i, b in enumerate(bits)]
        st["n"] += 1
        setup, hold = kk("setup"), kk("hold")
        rep["n_cmd"] = st["n"]
        for i, b in enumerate(bits):
            def setb(b=b):
                io.set("cmd", b)
            if hold is not None:
                nxt = None
                if i + 1 < 48:
                    def nxt_set(bb=bits[i + 1]):
                        io.set("cmd", bb)
                    nxt = (hold, nxt_set)
                yield from period(at_fall=setb if i == 0 else None, after_rise=nxt, sample=False)
            elif setup is not None:
                yield from period(before_rise=(setup, setb), sample=False)
            else:
                yield from period(at_fall=setb, sample=False)

    def command(idx, arg, has_resp=True):
        """-> (bits or None); the clock is left at the fall time after the last rise used"""
        yield from send(idx, arg)
        if not has_resp:
            yield from idle(kk("ncc"))
            return None
        got, n = None, 0
        while n < kk("tmo"):
            n += 1
            rel = None
            if n == kk("rel_fall"):
                def rel():
                    io.set("cmd", None)
            v = yield from period(at_fall=rel)
            if v == 0 and n >= kk("rel_fall"):
                got = [0]
                break
        if got is None:
            if k["drive_idle"]:
                io.set("cmd", 1)
            return None
        want = sp.RESP_LEN.get(idx, 48)
        while len(got) < want:
            got.append((yield from period()))
        nrc = kk("nrc")
        for j in range(nrc):
            def drv():
                io.set("cmd", 1)
            yield from period(at_fall=drv if (j == min(1, nrc - 1) and k["drive_idle"]) else None)
        return got

    def step(idx, arg):
        r = yield from command(idx, arg)
        if r is None:
            v = "none"
        else:
            echo = idx == 8 and sp.from_bits(r[28:40]) != (arg & 0xFFF)
            crc = idx != 41 and not sp.crc_ok(r)
            v = ("echo" if echo else "crc" if crc else "ok") if k["echo_first"] else \
                ("crc" if crc else "echo" if echo else "ok")
        rec, act = k["mis"].get((idx, v), (v, v))
        if r is not None:
            rep["rx"] += [w for w, _ in sp.resp_words(r, fmt["tail"])]
        if rec is not None:
            rep["rx"].append(fmt[rec])
        return r, act

    def sequence():
        yield from command(0, 0, has_resp=False)
        r, v = yield from step(8, 0x100 | row["pat"])
        if v not in ("ok", "none") and not k["go_on"]:
            return "abort"
        hcs = k["hcs_v2"] if v != "none" else k["hcs_v1"]
        n41, extra = 0, k["extra_round"]
        while True:
            r, v = yield from step(55, 0)
            if v != "ok" and not k["go_on"]:
                return "abort"
            n41 += 1
            r, v = yield from step(41, sp.ARG41[hcs] ^ (k["arg41_xor"] if n41 > 1 else 0))
            if v != "ok":
                return "abort"
            if r is None or r[8] or (k["stop_after"] and n41 >= k["stop_after"]):
                if extra > 0 and not (k["stop_after"] and n41 >= k["stop_after"]):
                    extra -= 1
                    continue
                break
        r, v = yield from step(2, 0)
        if v != "ok":
            return "abort"
        r, v = yield from step(3, 0)
        if v != "ok":
            return "abort"
        if row["seq"] == "sel":
            rca = sp.from_bits(r[8:24])
            for idx in (7, 13):
                r, v = yield from step(idx, rca << 16)
                if v != "ok":
                    return "abort"
        return "done"

    io.set("clk", 0)
    io.set("cmd", 1 if k["drive_idle"] else None)
    yield ("delay", k["start"])
    yield from idle(k["pre"])
    end = yield from sequence()
    rep["rx"].append(fmt[end])
    rep["end"] = end
    if k["extra"]:
        yield from command(k["extra"][0], k["extra"][1], has_resp=False)
    yield from idle(k["tail"])
    io.set("clk", 0)
    rep["t_end"] = io.now()
    rep["done"] = True
