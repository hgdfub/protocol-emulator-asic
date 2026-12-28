#!/usr/bin/env python3
"""W11-JUDGE-D2 SD card model (docs/plans/w11/judge-d2/PROFILE.md §2.5): a card on the bench that answers the
identification commands as the specification says, with the row's switches. An agent of d2sim / d2bench (lines
"clk", "cmd"; source "peer"). It answers whatever commands arrive, in the order they arrive, with the state machine
sd_spec.card_respond (r3: sd_spec.expect drives the same state machine with the commands of §2.4, so the expected
stream cannot disagree with the card). Written from the PROFILE, blind to any firmware.

It samples CMD at every CLK rise (the level just before the rise), finds 48-bit command tokens, and drives a
response: the start bit odly ns after the fall that follows the (gap)th rise after the command's end-bit rise,
every later bit odly ns after the next fall, released odly ns after the fall that follows its end-bit rise
(odly = 0 is 1 ns: an agent never drives in the time step of its trigger).

report (rep): {"cmds": [{"idx", "arg", "crc_ok", "framing_ok", "rise", "answered", "gap"}], "sent": [[bits]],
"done": True, "error": None, "state": ...}"""
import sd_spec as sp


class Card:
    """the row's card: its state machine is sd_spec.card_respond (r3: the same one the expected stream is computed
    with); this class adds the gap list"""

    def __init__(self, row):
        self.row, self.st, self.gi = row, sp.card_new(), 0

    @property
    def state(self):
        return self.st["state"]

    def respond(self, idx, arg):
        return sp.card_respond(self.row, self.st, idx, arg)

    def gap(self):
        g = self.row["ncr"][self.gi % len(self.row["ncr"])]
        self.gi += 1
        return g


def run(io, row, rep):
    """the agent; never ends by itself (the bench stops the run)"""
    card = Card(row)
    rep.update({"cmds": [], "sent": [], "done": True, "error": None})
    odly = max(1, row["odly"])
    last, tok, rise = 1, None, 0
    while True:
        yield ("edge", "clk", 1, None)
        rise += 1
        b = io.was("cmd")
        if tok is None:
            if last == 1 and b == 0:
                tok = [0]
            last = b
            continue
        tok.append(b)
        if len(tok) < 48:
            continue
        bits, tok, last = tok, None, 1
        idx, arg = sp.from_bits(bits[2:8]), sp.from_bits(bits[8:40])
        c = {"idx": idx, "arg": arg, "rise": rise, "crc_ok": sp.crc7(bits[:40]) == sp.from_bits(bits[40:47]),
             "framing_ok": bits[1] == 1 and bits[47] == 1, "answered": False, "gap": None}
        rep["cmds"].append(c)
        rep["state"] = card.state
        if not (c["crc_ok"] and c["framing_ok"]):
            continue
        r = card.respond(idx, arg)
        rep["state"] = card.state
        if r is None:
            continue
        g = card.gap()
        c["answered"], c["gap"] = True, g
        rep["sent"].append(r)
        for _ in range(g):
            yield ("edge", "clk", 1, None)
            rise += 1
        for bit in r:
            yield ("edge", "clk", 0, None)
            yield ("delay", odly)
            io.set("cmd", bit)
        yield ("edge", "clk", 1, None)
        rise += len(r)
        yield ("edge", "clk", 0, None)
        yield ("delay", odly)
        io.set("cmd", None)
