#!/usr/bin/env python3
"""W11-JUDGE-D3 SWIM: the reference device (docs/plans/w11/judge-d3/PROFILE.md §2.4, §2.6), an agent of d3sim
(offline: the source "chip") and of d3bench (peer calibration: the source "ref", pulling the pad from outside). It
is a behavioural model of the rules W1-W13, not a program for the chip, and is written blind to any firmware. Its
link (Link) stands for the SPI side: the RX words it pushes go through the memory service d3swim_spec.Memory, whose
answers come back after a round-trip time. The knobs make it wrong in one way at a time (d3enum, the calibration).
Knobs added after the first blind round: arb_watch (how long after its own header fall it watches for the debug
host's, W11), th_pos / rst_pos (a 1/0 or reset threshold of its own at one bit position of a command or byte
frame), th_hack (the threshold for the debug host's acknowledge of a data frame), rst_max (a low longer than this is
no reset: a counter that wraps), start_rise (a data frame begins this long after the rise of the acknowledge before
it, not W9's time after its fall), deaf_after (not looking at the line for so many ns after one of its own pulls:
"sync-entry", "sync-reset", "ack", "nack", "frame"; a low still there afterwards is measured from then), arb_edge
(it looks for the debug host's header only as a fall after its own release), spur_us / off_spur_us (a pull after
this much idle line), and the faults after:E:... (something kept after the ending E of d3swim_spec.ENDS).
Knobs added after the second blind round, each for one moment at which the debug host may open (d3enum.MOMENTS:
"entry-sync", "reset-sync", "cmd-end", "in-cmd", "nack", "read-end", "cancel0", "cancelK", "arb"; the event is the
end of the chip's own pull, and for "read-end" and "cancelK" the fall of the debug host's acknowledge): blind (not
looking for so many ns after the event of that moment; a low still there afterwards is measured from then), th_m
(a reset threshold of its own for the low that opens there), max_m (a low longer than this is no reset there);
and arb_sample (it looks for the debug host's header once, so many ns after its own header fall), gap_max (a frame
is dropped when its next bit, or the debug host's acknowledge, begins later than this after the rise before it),
gap_max_pos (the same at one bit position of a command or byte frame, or at the acknowledge ("hack", 0)),
gap_max_m (the same in the frame that opens at one moment)."""
import d3swim_spec as sp

L = "swim"
DEF = {"t1": 200, "t0": 2000, "per": 2750, "ack_t1": 200, "nack_t0": 2000, "sync_entry": 16000, "sync_reset": 16000,
       "sync_delay": 5000, "ack_delay": 500, "data_start": 2750, "th1": 1050, "th_rst": 5000, "prefetch": False,
       "faults": (), "flip": None, "dflip": None, "busy": (), "min_seen": 0, "rearm": 0,
       "arb_watch": sp.ARB_WIN + 1, "th_pos": None, "rst_pos": None, "th_hack": None, "rst_max": None,
       "start_rise": None, "deaf_after": None, "arb_edge": False, "spur_us": 200, "off_spur_us": None,
       "blind": None, "th_m": None, "max_m": None, "arb_sample": None, "gap_max": None, "gap_max_pos": None,
       "gap_max_m": None}
FLIP_CLASSES = ("cmd", "n", "e", "h", "l", "data")


class Link:
    """the host computer's side for the reference device: RX words, the memory service, its answers"""

    def __init__(self, mem=None, rt=100_000):
        self.mem, self.rt = sp.Memory(mem), rt
        self.words, self.answers = [], []      # answers: [ready time, byte]

    def push(self, cls, val, now):
        self.words.append(sp.rx_word(cls, val, sp.REF_RX))
        b = self.mem.feed(cls, val)
        if b is not None:
            self.answers.append([now + self.rt, b])


def _near(d, v):
    return all(abs(x - v) * 10 <= v for x in d)


def run(io, link, rep, knobs=None):
    k = dict(DEF)
    k.update(knobs or {})
    bad = set(k) - set(DEF)
    if bad:
        raise ValueError(f"knobs {sorted(bad)}")
    F = set(k["faults"])
    flip, dflip = k["flip"], k["dflip"]
    now = io.now
    rep.update(active=False, used=0, asked=0, sent=[])
    th1 = 900 if "decode:below-min" in F else 1250 if "decode:above-max" in F else k["th1"]
    th_rst = (9000 if "rst-detect:above-max" in F else 2450 if "rst-detect:below-min" in F
              else 10**12 if "rst-detect:omitted" in F else k["th_rst"])

    def pull(ns):
        io.set(L, True)
        yield ("delay", ns)
        io.set(L, False)

    st = {"st": "cmd", "op": 0, "hdr": [], "left": 0, "carry": [], "acc": 0, "dacc": 0}
    box = {"read": None, "last_ack": 0, "last_rise": 0, "spur": False, "end": "entry", "prev_op": None,
           "rst_at": None, "deaf": False, "hf": 0, "ev": ("off", 0)}
    BLIND, TH_M, MAX_M = k["blind"] or {}, k["th_m"] or {}, k["max_m"] or {}
    GAPS, GAPM = k["gap_max_pos"] or {}, k["gap_max_m"] or {}

    def gap_max(pos, moment=None):
        lim = [x for x in (k["gap_max"], GAPS.get(pos), GAPM.get(moment)) if x]
        return min(lim) if lim else None

    def blind():
        """the wrong device: after the event of this moment it does not look at the line for a while"""
        m, te = box["ev"]
        if m in BLIND and now() < te + BLIND[m]:
            yield ("delay", te + BLIND[m] - now())
            box["deaf"] = True

    def deaf(name):
        d = (k["deaf_after"] or {}).get(name)
        if d:
            yield ("delay", d)
            box["deaf"] = True

    def sync(point):
        if point + ":omitted" not in F:
            n = k["sync_entry" if point == "sync-entry" else "sync_reset"]
            yield ("delay", k["sync_delay"])
            yield from pull(n)
            if point + ":twice" in F:
                yield ("delay", 2000)
                yield from pull(n)
        box["ev"] = ("entry-sync" if point == "sync-entry" else "reset-sync", now())
        if "lead:omitted" in F:
            yield ("delay", 600)
        yield from deaf(point)

    # ------------------------------------------------------------ OFF (W1, W2)
    rises, shorts, pend, offspur = [], 0, False, False
    while True:
        if not pend:
            if k["off_spur_us"] and not offspur:
                if not (yield ("edge", L, 0, k["off_spur_us"] * 1000)):
                    offspur = True             # the wrong device: something of its own after a long idle line
                    yield ("delay", 1)
                    yield from pull(200)
                    continue
            else:
                yield ("edge", L, 0, None)
        pend = False
        tf = now()
        yield ("edge", L, 1, None)
        rises.append(now())
        del rises[:-9]
        if "entry:omitted" in F:
            continue
        if "off:forbidden" in F:
            shorts = shorts + 1 if now() - tf < 5000 else 0
            if shorts == 5:
                shorts = 0
                yield ("delay", k["ack_delay"])
                yield from pull(k["ack_t1"])
        d = [b - a for a, b in zip(rises, rises[1:])]
        if len(d) == 8 and _near(d[:4], 1_000_000) and _near(d[4:], 500_000):
            break
        if "entry:forbidden-same" in F and len(d) == 8 and _near(d, 1_000_000):
            break
        if len(d) >= 7 and _near(d[-7:-3], 1_000_000) and _near(d[-3:], 500_000):
            if "entry:forbidden-43" in F:
                if not (yield ("edge", L, 0, 1_000_000)):
                    break
                pend = True
            elif "sync-entry:too-early" in F:
                yield ("edge", L, 0, None)
                yield ("delay", 1000)
                yield from pull(k["sync_entry"])
                yield ("edge", L, 1, None)
                F.add("sync-entry:omitted")
                break
    rep["active"] = True
    yield from sync("sync-entry")

    # ------------------------------------------------------------ ACTIVE
    box["last_ack"] = box["last_rise"] = now()

    def low(tf, last=False, pos=None):
        """the low that began at tf, at the place pos = (kind of frame, bit index) or ("hack", 0), the debug
        host's acknowledge of a data frame -> "1" | "0" | "rst" | "rstdone" | "early0" | "none" (W4)"""
        t1x, trx, mx = th1, th_rst, k["rst_max"]
        if pos is not None and pos[1] == 0 and pos[0] != "hack":   # the low that opens a frame at this moment
            trx, mx = TH_M.get(box["ev"][0], trx), MAX_M.get(box["ev"][0], mx)
        if pos is not None:
            if k["th_pos"] and pos in k["th_pos"]:
                t1x = k["th_pos"][pos]
            if pos[0] == "hack" and k["th_hack"] is not None:
                t1x = k["th_hack"]
            if k["rst_pos"] and pos in k["rst_pos"]:
                trx = k["rst_pos"][pos]
            if pos == ("cmd", 0) and f"after:{box['end']}:rstblind" in F:
                trx = 10**12
        if last and "ack-time:too-early" in F:
            if not (yield ("edge", L, 1, 2399)):
                return "early0"
        elif "sync-reset:too-early" in F:
            if not (yield ("edge", L, 1, th_rst + 100)):
                yield ("delay", 1)
                yield from pull(k["sync_reset"])
                if io.get(L) == 0:
                    yield ("edge", L, 1, None)
                return "rstdone"
        else:
            yield ("edge", L, 1, None)
        d = now() - tf
        if k["rearm"]:
            yield ("delay", k["rearm"])        # the wrong device: not ready for a fall until then
        if d >= trx and (mx is None or d <= mx):
            return "rst"
        return "none" if d < k["min_seen"] else "1" if d < t1x else "0"

    def frame(tf):
        """a frame of the debug host whose header fell at tf -> ("rst" | "rstdone",) or (kind, value, parity
        right, acknowledge already sent)"""
        kind = "cmd" if st["st"] == "cmd" else "byte"
        opened = box["ev"][0]
        n = 3 if kind == "cmd" else 8
        v, st["carry"] = list(st["carry"]), []
        early = False
        while True:
            b = yield from low(tf, last=len(v) == n + 1, pos=(kind, len(v)))
            if b in ("rst", "rstdone"):
                at = "rst" if st["st"] == "cmd" and not v else "brk-" + st["st"]
                box["rst_at"] = at
                if "reset-state:state-kept-bits" in F or f"after:{at}:bitskept" in F:
                    st["carry"] = v
                return (b,)
            early = b == "early0"
            if b == "none":                    # the wrong device: a low too short for it to see
                yield ("edge", L, 0, None)
                tf = now()
                continue
            v.append(1 if b == "1" else 0)
            if len(v) == 2 and "quiet:forbidden-hostframe" in F:
                yield ("delay", 100)
                yield from pull(100)
            if len(v) == n + 2:
                break
            if not (yield ("edge", L, 0, gap_max((kind, len(v)), opened))):
                return ("drop",)               # the wrong device: its wait for the next bit ran out
            tf = now()
        par = sp.parity(v[1:]) ^ st["acc"]
        return kind, sum(b << (n - 1 - i) for i, b in enumerate(v[1:n + 1])), par == 0, early

    def take(kind, val):
        """W8: the state of the command; the RX word"""
        if kind == "cmd":
            cls = "cmd"
        elif st["st"] == "hdr":
            cls = "nehl"[len(st["hdr"])]
        else:
            cls = "data"
        if flip and flip[0] == cls:
            val ^= 1 << flip[1]
        word = val ^ 1 if "rx:inverted" in F else val
        skip = ("rx:omitted-cmd" in F and kind == "cmd") or ("rx:omitted-byte" in F and cls in "nehl") \
            or ("write:omitted" in F and cls == "data")
        if not skip:
            link.push(kind, word, now())
            if ("rx:twice" in F and cls in ("cmd", "n")) or ("write:twice" in F and cls == "data"):
                link.push(kind, word, now())
        if kind == "cmd":
            op = val
            nm = {0: "srst", 1: "r", 2: "w"}.get(val)
            if f"after:{box['end']}:{nm}:opkept" in F and box["prev_op"] in (0, 1, 2):
                op = box["prev_op"]            # the wrong device: the kind of the command before
            box["prev_op"] = val
            if op not in (1, 2):
                box["end"] = "srst"
            st["hdr"] = []
            st["st"], st["op"] = ("hdr", op) if op in (1, 2) else ("cmd", 0)
        elif st["st"] == "hdr":
            st["hdr"].append(val)
            if len(st["hdr"]) == 4:
                n = st["hdr"][0] + (1 if "count:above-max" in F else -1 if "count:below-min" in F else 0)
                if "count:below-min-7bit" in F:
                    n &= 0x7F
                if st["op"] == 2:
                    st["st"], st["left"] = ("wdata", n) if n > 0 else ("cmd", 0)
                else:
                    st["st"] = "cmd"
                    box["read"] = {"left": n, "idx": None, "nxt": None, "ok": 0} if n > 0 else None
        else:
            st["left"] -= 1
            if st["left"] == 0:
                st["st"] = "cmd"
                box["end"] = "w"

    def ask():
        if "need:omitted" in F:
            return None
        i = rep["asked"]
        link.push("need", None, now())
        rep["asked"] += 1
        if "need:twice" in F:
            link.push("need", None, now())
            rep["asked"] += 1
        return i

    def cancel():
        box["read"] = None

    def reset(done):
        E = "rst-read" if box.get("saved") is not None or box["read"] is not None else box["rst_at"] or "rst"
        if "reset-state:state-kept-read" not in F:
            cancel()
        elif box.get("saved") is not None:
            box["read"] = box["saved"]         # the wrong device: the read that the reset's fall interrupted
        box["saved"] = None
        if "reset-state:state-kept-write" not in F and f"after:{E}:stkept" not in F:
            st["st"], st["hdr"] = "cmd", []
        st["acc"] = 0
        box["end"], box["rst_at"] = E, None
        if not done:
            yield from sync("sync-reset")

    def send(r):
        """the data frame of the read's byte, the header falling now -> "lost" | "1" | "0" | "rst" | "rstdone" """
        byte = link.answers[r["idx"]][1]
        bits = sp.data_bits(byte)
        if "data-parity:state-kept" in F:
            bits[9] ^= st["dacc"]
            st["dacc"] = bits[9]
        if "data-header:inverted" in F:
            bits[0] ^= 1
        if dflip is not None:
            bits[dflip] ^= 1
        if "data-bits:omitted" in F:
            del bits[8]
        if "data-bits:twice" in F:
            bits.insert(8, bits[8])
        if k["prefetch"] and r["left"] > 1 and r["nxt"] is None:
            r["nxt"] = ask()
        t0f = now()
        rep["sent"].append(byte)
        for i, b in enumerate(bits):
            if i:
                yield ("delay", max(1, t0f + i * k["per"] - now()))
            yield from pull(k["t1"] if b else k["t0"])
            if i == 0 and k["arb_sample"]:      # the wrong device: one look, so long after its own header fall
                yield ("delay", max(1, t0f + k["arb_sample"] - now()))
                if io.get(L) == 0:
                    box["hf"] = now()
                    return "lost"
            elif i == 0 and "arbitration:omitted" not in F:
                if not k["arb_edge"] and not (yield ("level", lambda: io.get(L) == 1, 1)):
                    box["hf"] = t0f
                    return "lost"
                w = t0f + k["arb_watch"] - now()   # W11: the debug host's header up to 250 ns after its own
                if w > 0 and (yield ("edge", L, 0, w)):
                    box["hf"] = now()
                    return "lost"
        yield from deaf("frame")
        if box["deaf"] and io.get(L) == 0:
            pass                               # the wrong device looks again: the acknowledge has begun
        elif not (yield ("edge", L, 0, gap_max(("hack", 0)))):
            return "gone"                      # the wrong device: its wait for the acknowledge ran out
        box["deaf"] = False
        box["last_ack"] = now()
        res = yield from low(now(), pos=("hack", 0))
        box["last_rise"] = now()
        return res

    tf = None
    while True:
        r = box["read"]
        if tf is None and r is None:
            yield from blind()
            if box["deaf"] and io.get(L) == 0:
                box["deaf"] = False            # the wrong device looks again: the line is low already
            elif "quiet:forbidden-end" in F and not box["spur"]:
                box["deaf"] = False
                if not (yield ("edge", L, 0, k["spur_us"] * 1000)):
                    box["spur"] = True
                    yield ("delay", 1)
                    yield from pull(200)
                    continue
            else:
                box["deaf"] = False
                yield ("edge", L, 0, None)
            tf = now()
        elif tf is None:
            box["deaf"] = False
            if r["idx"] is None:
                r["idx"] = ask()
                if "need:state-kept" in F or "need:twice" in F:
                    r["idx"] = rep["used"]     # the head of the TX FIFO, whatever it is the answer to
            if box.get("fifo"):
                r["idx"] = rep["used"]         # the wrong device: the head of the TX FIFO
            ans = link.answers[r["idx"]] if r["idx"] is not None and r["idx"] < len(link.answers) else None
            t_go = None if ans is None else max(ans[0], box["last_ack"] + k["data_start"])
            if ans is not None and k["start_rise"] is not None:
                t_go = max(ans[0], box["last_rise"] + k["start_rise"])
            E = "cancel0" if r["ok"] == 0 else "cancelK"
            yield from blind()
            late, box["deaf"] = box["deaf"] and io.get(L) == 0, False
            if late or (yield ("edge", L, 0, None if t_go is None else max(1, t_go - 1 - now()))):
                tf = now()
                box["saved"] = r
                box["end"] = E
                if "cancel:omitted" not in F and f"after:{E}:readkept" not in F:
                    cancel()
                continue
            yield ("delay", 1)
            rep["used"] = r["idx"] + 1
            res = yield from send(r)
            box["ev"] = ("arb", now()) if res == "lost" else ("cancelK", box["last_ack"])
            if res == "gone":
                cancel()
            elif res == "lost":
                tf = box["hf"]
                box["end"] = E = "arb0" if r["ok"] == 0 else "arbK"
                if "arbitration:state-kept" not in F and f"after:{E}:readkept" not in F:
                    cancel()
                if f"after:{E}:needkept" in F:
                    rep["used"] -= 1           # the wrong device: the byte it did not send stays in the TX FIFO
                    box["fifo"] = True
            elif res in ("rst", "rstdone"):
                yield from reset(res == "rstdone")
            elif res == "1" or "resend:omitted" in F:
                r["left"] -= 1
                r["ok"] += 1
                r["idx"], r["nxt"] = r["nxt"], None
                if r["left"] == 0:
                    box["read"] = None
                    box["end"] = "r"
                    box["ev"] = ("read-end", box["last_ack"])
            elif "resend:twice" in F:
                r["idx"] = None
            continue
        res = yield from frame(tf)
        tf = None
        if res[0] == "drop":
            continue
        if res[0] not in ("rst", "rstdone"):
            box["saved"] = None
        if res[0] in ("rst", "rstdone"):
            yield from reset(res[0] == "rstdone")
            continue
        kind, val, good, early = res
        if not early:
            yield ("delay", k["ack_delay"])
        else:
            yield ("delay", 1)
        box["last_ack"] = now()
        box["last_rise"] = now() + k["ack_t1"]
        box["good"] = box.get("good", -1) + (1 if good else 0)
        if good and box["good"] in k["busy"] and not box.get("was_busy"):
            box["was_busy"], box["good"] = True, box["good"] - 1       # W6: "not yet ready", once for this frame
            yield from pull(k["nack_t0"])
            continue
        box["was_busy"] = False
        if good:
            if f"ack-{kind}:inverted" in F:
                yield from pull(k["nack_t0"])
                continue
            take(kind, val)
            if f"ack-{kind}:omitted" not in F:
                yield from pull(k["ack_t1"])
                box["ev"] = ("cancel0" if box["read"] is not None else "cmd-end" if st["st"] == "cmd" else "in-cmd",
                             now())
                yield from deaf("ack")
                if f"ack-{kind}:twice" in F:
                    yield ("delay", 1000)
                    yield from pull(k["ack_t1"])
        else:
            if f"nack-{kind}:inverted" in F:
                take(kind, val)
                yield from pull(k["ack_t1"])
                continue
            if f"not-taken:forbidden-{kind}" in F:
                take(kind, val)
            if "not-taken:state-kept" in F:
                st["acc"] = 1
            if f"nack-{kind}:omitted" not in F:
                yield from pull(k["nack_t0"])
                box["ev"] = ("nack", now())
                yield from deaf("nack")
