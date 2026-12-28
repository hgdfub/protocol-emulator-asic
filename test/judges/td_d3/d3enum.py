#!/usr/bin/env python3
"""W11-JUDGE-D3: the coverage enumeration (docs/plans/w11/judge-d3/PROFILE.md §4.2). The points of the two
specification models (d3swim_spec.POINTS, d3am_spec.POINTS: every rule split into the places where it acts) are crossed
with a fixed dictionary of wrong behaviours (BEHAVIOURS). For every cell that names a wrong device (CELLS: the
reference device with one knob) the wrong device is run offline over the mandatory rows; the outcome is the first
row and the columns that are red there (sigrok is not run here: the columns are seq, tim, drv, rx), or
"equivalent" (wire and RX words equal the right device's on every mandatory row and on RANDOM_N random rows of seed
RANDOM_SEED), "limit" (with the reason) or "uncovered". A cell without a wrong device says why. Standard library."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(REPO, "test", "judges"))
import d3am_judge  # noqa: E402
import d3am_spec  # noqa: E402
import d3am_synth  # noqa: E402
import d3randrows  # noqa: E402
import d3swim_judge  # noqa: E402
import d3swim_spec  # noqa: E402
import d3swim_synth  # noqa: E402

BEHAVIOURS = ("omitted", "twice", "inverted", "below-min", "above-max", "too-early", "forbidden", "state-kept")
BEH_TEXT = {"omitted": "omitted", "twice": "done twice", "inverted": "value inverted", "below-min": "below the minimum",
            "above-max": "above the maximum", "too-early": "too early", "forbidden": "done although forbidden",
            "state-kept": "state kept from the exchange before"}
LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-d3", "lists")
RANDOM_SEED, RANDOM_N = "cover-1", 60
MODS = {"swim": (d3swim_spec, d3swim_synth, d3swim_judge, "swim.txt"), "am230x": (d3am_spec, d3am_synth, d3am_judge, "am230x.txt")}
US = 1000


def list_rows(proto, name=None):
    spec = MODS[proto][0]
    out = []
    for ln in open(os.path.join(LISTS, name or MODS[proto][3])):
        ln = ln.split("#")[0].strip()
        if ln:
            out.append(spec.parse_row(ln))
    return out


def swim_cells():
    c = {}

    def add(point, beh, label, **knobs):
        c.setdefault((point, beh), []).append((label, knobs))

    def f(point, beh, label, name=None):
        add(point, beh, label, faults=(name or f"{point}:{beh}",))
    f("off", "forbidden", "acknowledges a command in OFF")
    f("entry", "omitted", "never activates")
    f("entry", "forbidden", "activates after four and three pulses and 1 ms of silence", "entry:forbidden-43")
    f("entry", "forbidden", "activates on eight pulses at 1 kHz", "entry:forbidden-same")
    for p, key in (("sync-entry", "sync_entry"), ("sync-reset", "sync_reset")):
        f(p, "omitted", "no synchronisation frame")
        f(p, "twice", "two synchronisation frames")
        add(p, "below-min", "SYNC 15,199 ns", **{key: 15199})
        add(p, "above-max", "SYNC 16,801 ns", **{key: 16801})
        f(p, "too-early", "begins while the debug host still pulls")
    f("lead", "omitted", "deaf for 600 ns after its synchronisation frame")
    f("decode", "below-min", "threshold 900 ns: a low of 925 ns is read as 0")
    f("decode", "above-max", "threshold 1,250 ns: a low of 1,200 ns is read as 1")
    add("decode", "omitted", "a low under 175 ns is not seen", min_seen=175)
    add("decode", "state-kept", "not ready for the next fall until 225 ns after a rise", rearm=225)
    f("rst-detect", "omitted", "no low is a communication reset")
    f("rst-detect", "below-min", "threshold 2,450 ns: a 0 of 2,500 ns is taken as a reset")
    f("rst-detect", "above-max", "threshold 9,000 ns: a low of 8,500 ns is no reset")
    for kind in ("cmd", "byte"):
        what = "a command frame" if kind == "cmd" else "a byte frame"
        f(f"ack-{kind}", "omitted", f"no acknowledge bit after {what}")
        f(f"ack-{kind}", "inverted", f"negative acknowledge on every good {kind} frame")
        f(f"ack-{kind}", "twice", f"two acknowledge pulls after {what}")
        f(f"nack-{kind}", "omitted", f"no pull after {what} with a parity error")
        f(f"nack-{kind}", "inverted", f"acknowledge on {what} with a parity error")
    add("ack-cmd", "below-min", "T1 of the acknowledge 149 ns", ack_t1=149)
    add("ack-cmd", "above-max", "T1 of the acknowledge 251 ns", ack_t1=251)
    add("nack-cmd", "below-min", "T0 of the negative acknowledge 1,599 ns", nack_t0=1599)
    add("nack-cmd", "above-max", "T0 of the negative acknowledge 2,401 ns", nack_t0=2401)
    f("ack-time", "too-early", "the acknowledge begins 100 ns before the rise of a pb bit that is 0")
    f("not-taken", "forbidden", "a refused command frame is taken", "not-taken:forbidden-cmd")
    f("not-taken", "forbidden", "a refused byte frame is taken", "not-taken:forbidden-byte")
    f("not-taken", "state-kept", "the parity is not cleared after a refused frame")
    for b in range(3):
        add("cmd-decode", "inverted", f"command bit b{b} received inverted", flip=("cmd", b))
    for b in range(8):
        add("count", "inverted", f"N bit {b} received inverted", flip=("n", b))
    f("count", "above-max", "counts N + 1 bytes")
    f("count", "below-min", "counts N - 1 bytes")
    f("count", "below-min", "a byte counter of 7 bits (N modulo 128)", "count:below-min-7bit")
    for cls, name in (("e", "@E"), ("h", "@H"), ("l", "@L")):
        for b in range(8):
            add("address", "inverted", f"{name} bit {b} received inverted", flip=(cls, b))
    for b in range(8):
        add("write", "inverted", f"write data bit {b} received inverted", flip=("data", b))
    f("write", "omitted", "no RX word for a write byte")
    f("write", "twice", "two RX words for a write byte")
    f("data-header", "inverted", "the header of a data frame is 0")
    for i in range(1, 9):
        add("data-bits", "inverted", f"b{8 - i} of every data frame inverted", dflip=i)
    f("data-bits", "omitted", "nine bits: b0 is not sent")
    f("data-bits", "twice", "eleven bits: b0 is sent twice")
    add("data-parity", "inverted", "the parity bit inverted", dflip=9)
    f("data-parity", "state-kept", "the parity is not cleared between two data bytes")
    for beh, key, val in (("below-min", "t1", 149), ("above-max", "t1", 251), ("below-min", "t0", 1599),
                          ("above-max", "t0", 2401), ("below-min", "per", 2612), ("above-max", "per", 2888)):
        add("data-timing", beh, f"{key.upper() if key != 'per' else 'PER'} {val:,} ns", **{key: val})
    add("data-start", "too-early", "the next data frame 2,612 ns after the acknowledge bit's fall", prefetch=True,
        data_start=2612)
    f("resend", "omitted", "the next byte after a negative acknowledge of the debug host")
    f("resend", "twice", "asks the memory again for the byte it repeats")
    f("cancel", "omitted", "the read goes on after the new command")
    f("arbitration", "omitted", "does not give way: sends its frame over the debug host's")
    f("arbitration", "state-kept", "the read stays pending after a lost arbitration")
    f("reset-state", "state-kept", "a pending read survives the reset", "reset-state:state-kept-read")
    f("reset-state", "state-kept", "a write in progress survives the reset", "reset-state:state-kept-write")
    f("reset-state", "state-kept", "the bits of a broken frame survive the reset", "reset-state:state-kept-bits")
    f("quiet", "forbidden", "a pull 200 us after the last element", "quiet:forbidden-end")
    f("quiet", "forbidden", "a pull inside a frame of the debug host", "quiet:forbidden-hostframe")
    f("rx", "omitted", "no RX word for a command", "rx:omitted-cmd")
    f("rx", "omitted", "no RX word for N and the address bytes", "rx:omitted-byte")
    f("rx", "twice", "two RX words for a command and for N")
    f("rx", "inverted", "bit 0 of every RX value inverted")
    f("need", "omitted", "no need word")
    f("need", "twice", "two need words per byte")
    f("need", "state-kept", "the answer to a cancelled need is used for the next read")
    # ---- added after the first blind round (PROFILE §4.5): the rules at every place where they act
    add("arb-window", "below-min", "watches the line for 225 ns after its own header fall", arb_watch=225)
    add("arb-window", "omitted", "looks at the line only when its own header pull ends", arb_watch=0)
    for kind, n in (("cmd", 3), ("byte", 8)):
        names = ["the header"] + [f"b{n - 1 - i}" for i in range(n)] + ["pb"]
        fr = "command frame" if kind == "cmd" else "byte frame"
        for j, nm in enumerate(names):
            if j:                                  # what a device does with a header of 1 is not specified (§5)
                add("decode-pos", "above-max", f"{fr}, {nm}: threshold 1,250 ns there (a 0 of 1,200 ns is read as 1)",
                    th_pos={(kind, j): 1250})
            if j and not (kind == "cmd" and j == 1):   # a header is never 1, nor is b2 of a command (codes 0 to 2)
                add("decode-pos", "below-min", f"{fr}, {nm}: threshold 900 ns there (a 1 of 925 ns is read as 0)",
                    th_pos={(kind, j): 900})
            if j or kind == "byte":                    # the header place of a command is the idle line: rst-detect
                add("rst-pos", "omitted", f"{fr}, in the place of {nm}: no reset is seen there",
                    rst_pos={(kind, j): 10**12})
                add("rst-pos", "above-max", f"{fr}, in the place of {nm}: threshold 9,000 ns there",
                    rst_pos={(kind, j): 9000})
                add("rst-pos", "below-min", f"{fr}, {nm}: threshold 2,450 ns there (a 0 of 2,500 ns is a reset)",
                    rst_pos={(kind, j): 2450})
    add("hostack-decode", "below-min", "threshold 900 ns: an acknowledge of 925 ns is read as a negative one",
        th_hack=900)
    add("hostack-decode", "above-max", "threshold 1,250 ns: a negative acknowledge of 1,200 ns is read as an "
                                       "acknowledge", th_hack=1250)
    add("hostack-decode", "above-max", "threshold 1,500 ns for the debug host's acknowledge", th_hack=1500)
    add("rst-length", "above-max", "a low over 12,800 ns is no reset (a counter that wraps)", rst_max=12800)
    add("rst-length", "above-max", "a low over 25,600 ns is no reset (a counter that wraps)", rst_max=25600)
    add("resend-start", "too-early", "the repeated byte begins 750 ns after the rise of the negative acknowledge",
        start_rise=750)
    add("arb-window", "omitted", "sees the debug host's header only as a fall after its own release",
        arb_edge=True)
    for name, ns, what in (("sync-entry", 1700, "the synchronisation frame of the entry"),
                           ("sync-reset", 1700, "the synchronisation frame after a communication reset"),
                           ("ack", 3300, "its acknowledge"), ("nack", 1500, "its negative acknowledge"),
                           ("frame", 450, "its data frame")):
        add("ready-own", "omitted", f"not looking for {ns:,} ns after {what}; a low still there is measured from "
                                    f"then", deaf_after={name: ns})
    for us in (3300, 6600):
        add("idle-long", "forbidden", f"ACTIVE: a pull after {us:,} us of idle line", faults=("quiet:forbidden-end",),
            spur_us=us)
        add("idle-long", "forbidden", f"OFF: a pull after {us:,} us of idle line", off_spur_us=us)
    for e in d3swim_spec.ENDS:
        for n, name in (("srst", "an SRST"), ("r", "a read"), ("w", "a write")):
            if set(d3swim_spec.END_KIND[e]) - {n}:     # else the command before is of the same kind, or there is none
                f(f"after-{e}", "state-kept", f"{name} that comes next is handled as the kind of the command before "
                                              f"it (SRST, read or write)", f"after:{e}:{n}:opkept")
        if d3swim_spec.pair_legal(e, "rst"):
            f(f"after-{e}", "omitted", "a communication reset that comes next is not seen", f"after:{e}:rstblind")
    for e in ("brk-cmd", "brk-hdr", "brk-wdata"):
        f(f"after-{e}", "state-kept", "the bits of the broken frame are kept for the next frame", f"after:{e}:bitskept")
    for e in ("brk-hdr", "brk-wdata"):
        f(f"after-{e}", "state-kept", "the broken command goes on after the reset", f"after:{e}:stkept")
    for e in ("cancel0", "cancelK", "arb0", "arbK"):
        f(f"after-{e}", "state-kept", "the read stays pending", f"after:{e}:readkept")
    for e in ("arb0", "arbK"):
        f(f"after-{e}", "state-kept", "the byte it did not send stays in the TX FIFO: the next read's first byte",
          f"after:{e}:needkept")
    return c


def am_cells():
    c = {}

    def add(point, beh, label, **knobs):
        c.setdefault((point, beh), []).append((label, knobs))

    def f(point, beh, label, name=None):
        add(point, beh, label, faults=(name or f"{point}:{beh}",))
    f("idle", "forbidden", "a pull during the start signal")
    f("idle", "forbidden", "a pull 150 us after the end of an answer", "idle:forbidden-end")
    f("start", "omitted", "no response to a valid start")
    f("start", "above-max", "threshold 900 us: a start of 800 us is not answered")
    add("start", "below-min", "a start of more than 10 ms is not answered (a timer that runs over)",
        max_start=10000 * US)
    f("short", "forbidden", "threshold 40 us: every short start is answered")
    add("short", "below-min", "threshold 300 us: a start of 400 us is answered", th_start=300 * US)
    f("short", "state-kept", "a short start uses up two TX words")
    for name, key in (("Tgo", "tgo"), ("Trel", "trel"), ("Treh", "treh"), ("TLOW", "tlow"), ("TH0", "th0"),
                      ("TH1", "th1"), ("Ten", "ten")):
        lo, _, hi = d3am_spec.TABLE[name]
        point = {"Tgo": "go", "Trel": "response", "Treh": "response", "Ten": "end"}.get(name, "bits")
        add(point, "below-min", f"{name} {lo - 1:,} ns", **{key: lo - 1})
        add(point, "above-max", f"{name} {hi + 1:,} ns", **{key: hi + 1})
    for i in range(32):
        add("bits", "inverted", f"{d3am_spec.bit_name(i)} inverted", bflip=i)
    f("bits", "omitted", "39 bits")
    f("bits", "twice", "41 bits")
    for i in range(32, 40):
        add("checksum", "inverted", f"{d3am_spec.bit_name(i)} inverted", bflip=i)
    f("checksum", "omitted", "the checksum byte is 0")
    f("checksum", "omitted", "the sum of three bytes only", "checksum:omitted-byte")
    f("checksum", "inverted", "the exclusive-or of the four bytes (no carries)", "checksum:inverted-xor")
    f("checksum", "state-kept", "the sum starts from the checksum of the read before")
    f("end", "omitted", "no end pull")
    f("end", "twice", "two end pulls")
    f("words", "state-kept", "the second read repeats the words of the first")
    f("words", "inverted", "temperature sent before humidity")
    f("rx", "omitted", "no RX word")
    f("rx", "twice", "two RX words per answer")
    f("rx", "inverted", "bit 0 of the RX word inverted")
    f("ready", "omitted", "deaf for 200 us after its end pull")
    # ---- added after the first blind round (PROFILE §4.5): the rules in every context, for every idle length
    for ctx, name in (("first", "the first start"), ("answer", "a start after an answer"),
                      ("short", "a start after a start that was too short")):
        add("start-ctx", "above-max", f"{name}: threshold 900 us (a start of 800 us is not answered)",
            th_ctx={ctx: 900 * US})
        add("start-ctx", "below-min", f"{name}: threshold 300 us (a start of 400 us is answered)",
            th_ctx={ctx: 300 * US})
        if ctx == "first":
            add("start-max", "below-min", f"{name}: a start of more than 10 ms is not answered",
                max_ctx={ctx: 10000 * US})
        for us in (3300, 6600):
            add("idle-long", "forbidden", f"{name}: falls into a response after {us:,} us of idle line",
                spur={ctx: us})
    f("short-sum", "state-kept", "the low times of two short starts add up", "short:acc")
    add("ready-ctx", "omitted", "not looking for 350 us after its end pull; a low still there is measured from then",
        deaf={"answer": 350})
    add("ready-ctx", "omitted", "not looking for 600 us after a start that was too short; a low still there is "
                                "measured from then", deaf={"short": 600})
    return c


CELLS = {"swim": swim_cells(), "am230x": am_cells()}
# a cell of the cross product that names no wrong device: the reason, by cell or by behaviour
NA = {
    ("swim", "address", "state-kept"): "limit: the address counter (increment, wrap at 2^24) is the memory "
                                       "service's, not the chip's (PROFILE §1.2); row S27 shows the wrap of the bench",
    ("swim", "ack-byte", "below-min"): "the same pull as ack-cmd (one length for every acknowledge bit)",
    ("swim", "ack-byte", "above-max"): "the same pull as ack-cmd (one length for every acknowledge bit)",
    ("swim", "nack-byte", "below-min"): "the same pull as nack-cmd",
    ("swim", "nack-byte", "above-max"): "the same pull as nack-cmd",
    ("swim", "lead", "too-early"): "the debug host's time, not the chip's",
    ("swim", "ack-time", "above-max"): "limit: UM0470 has no latest instant; the bench's 200 us (PROFILE §5)",
    ("swim", "data-start", "above-max"): "limit: UM0470 has no latest instant; the bench's 2 ms (PROFILE §5)",
    ("swim", "decode", "inverted"): "every frame would be refused or misread: the cells of cmd-decode, count, "
                                    "address and write (one received bit inverted) are the single faults",
    ("am230x", "go", "omitted"): "the cell start/omitted",
    ("am230x", "response", "omitted"): "the cell start/omitted",
    ("am230x", "ready", "above-max"): "limit: the manual's 2 s between reads is not run (PROFILE §5)",
    ("swim", "after-entry", "state-kept"): "no command before the entry whose kind could be kept",
    ("swim", "after-arb0", "omitted"): "the grammar has no reset right after an arbitration (§2.9: a command follows)",
    ("swim", "after-arbK", "omitted"): "the grammar has no reset right after an arbitration (§2.9: a command follows)",
    ("swim", "rst-length", "below-min"): "the cells of rst-detect and rst-pos (threshold 2,450 ns)",
    ("swim", "idle-long", "above-max"): "limit: the longest idle line in a row is 7 ms (PROFILE §5)",
    ("swim", "rst-pos", "too-early"): "limit: a reset in the place of the debug host's acknowledge of a data frame, "
                                      "or while the chip sends, is not in the grammar (PROFILE §5)",
    ("am230x", "start-max", "above-max"): "limit: a start of 20 ms only as the first start of a row (PROFILE §5)",
    ("am230x", "idle-long", "above-max"): "limit: the longest idle line in a row is 7 ms (PROFILE §5)",
}
OLD_N = {"swim": 27, "am230x": 12}       # the rows of the list before the first blind round (S01-S27, M01-M12)
OLD_POINTS = {"swim": 29, "am230x": 11}  # the points of the models before it; the ones after them are new


def new_points(proto):
    pts = d3swim_spec.POINTS if proto == "swim" else d3am_spec.POINTS
    return [p[0] for p in pts[OLD_POINTS[proto]:]]
NA_BEH = {"omitted": "nothing at this point can be left out without being another cell's fault",
          "twice": "nothing at this point is an element that can come twice",
          "inverted": "no value at this point",
          "below-min": "no quantity with a minimum at this point",
          "above-max": "no quantity with a maximum at this point",
          "too-early": "no earliest instant at this point",
          "forbidden": "nothing forbidden at this point that is not another cell's",
          "state-kept": "no state at this point that outlives an exchange"}


def run_one(proto, row, knobs):
    """-> (FAIL columns without sig, signature of wire and RX)"""
    spec, synth, jm, _ = MODS[proto]
    pw, res, plan, info = synth.run(row, knobs)
    if info["errors"]:
        return ["sim:" + info["errors"][0][:80]], None
    cols, _ = jm.judge(pw, row, res, plan, None)
    sig = (tuple(pw.changes(f"uio_oe_{jm.PAD}")), tuple(pw.changes(f"uio_in_{jm.PAD}")), tuple(res["pops"]))
    return sorted(c for c, v in cols.items() if v[0] != "PASS"), sig


def outcome(proto, knobs, rows, extra, base):
    """-> (kind, text); a wrong device that only a row added after the first blind round turns red: "(new row)" """
    same = True
    for i, row in enumerate(rows + extra):
        fails, sig = run_one(proto, row, knobs)
        if fails:
            if i < len(rows):
                return "red", f"{row['key']}: {','.join(fails)}" + (" (new row)" if i >= OLD_N[proto] else "")
            return "uncovered", f"no mandatory row is red; random row `{row['line']}` is ({','.join(fails)})"
        same = same and sig == base[row["key"]]
    if same:
        return "equivalent", (f"wire and RX words equal the reference device's on the {len(rows)} mandatory rows and "
                              f"on {len(extra)} random rows (seed {RANDOM_SEED})")
    return "uncovered", "the wire or the RX words differ from the reference device's and no row is red"


def enumerate_proto(proto):
    """-> [(point, rule, what, behaviour, label or None, kind, text)]"""
    spec = MODS[proto][0]
    rows = list_rows(proto)
    extra = [spec.parse_row(x) for x in d3randrows.rows(RANDOM_SEED, proto, RANDOM_N, "X")]
    base = {}
    for row in rows + extra:
        fails, sig = run_one(proto, row, None)
        if fails:
            raise RuntimeError(f"the reference device is red on {row['line']}: {fails}")
        base[row["key"]] = sig
    out = []
    for point, rule, what in spec.POINTS:
        for beh in BEHAVIOURS:
            cells = CELLS[proto].get((point, beh))
            if not cells:
                why = NA.get((proto, point, beh), NA_BEH[beh])
                out.append((point, rule, what, beh, None, "limit" if why.startswith("limit:") else "none", why))
                continue
            for label, knobs in cells:
                kind, text = outcome(proto, knobs, rows, extra, base)
                out.append((point, rule, what, beh, label, kind, text))
    known = {p[0] for p in spec.POINTS}
    stray = [k for k in CELLS[proto] if k[0] not in known or k[1] not in BEHAVIOURS]
    if stray:
        raise RuntimeError(f"cells outside the points or the dictionary: {stray}")
    return out


def pair_table():
    """SWIM: every pair (how a step ended, the kind of the next step) -> the first mandatory row that has it"""
    rows, out = list_rows("swim"), []
    for e in d3swim_spec.ENDS:
        for n in d3swim_spec.NEXT:
            key = next((r["key"] for r in rows if (e, n) in d3swim_spec.pairs(r)), None)
            out.append((e, n, key, d3swim_spec.pair_legal(e, n)))
    return out


def context_table():
    """AM2302: for every context of a start signal -> the rows with a short start of 400 us, a start of 800 us (each
    with the shortest idle time before it), and the longest idle line before any start"""
    rows, out = list_rows("am230x"), []
    for ctx in d3am_spec.CONTEXTS:
        best = {}
        for r in rows:
            for c, st, idle in d3am_spec.contexts(r):
                if c != ctx:
                    continue
                for name, hit, val in (("short400", st["op"] == "short" and st["us"] == 400, -idle),
                                       ("s800", st["op"] == "rd" and st["us"] == 800, -idle),
                                       ("idle", True, idle)):
                    if hit and (name not in best or val > best[name][0]):
                        best[name] = (val, r["key"])
        out.append((ctx, {n: (abs(v), key) for n, (v, key) in best.items()}))
    return out


# ---------------------------------------------------------------- the crossings (after the second blind round)
# PROFILE §8. The second blind round found nine wrong programs, each where two dimensions meet: a timing end of
# the peer with a kind of exchange, a length of a start signal with what came before it. The tables below cross
# those dimensions. A cell holds wrong reference devices (one knob each, with a legal threshold where said), the
# first mandatory row that turns each red, and the first row that has the cell by its text (the structural reading).
OLD2_N = {"swim": 37, "am230x": 15}      # the rows of the lists before the second blind round (PROFILE r4)
FAST = {"per": 2200, "t0": 1200}         # the peer's short ends
SLOW = {"per": 3000, "t1": 150}          # the peer's long end: 2,850 ns from the rise of a 1 to the next fall

# SWIM table 1: every moment at which the debug host of PROFILE §2.7 opens x what it opens with.
# (name, the moment, the earliest instant in the rows, ns from the event to that instant); the event is the end of
# the chip's own pull, and for read-end and cancelK the fall of the debug host's acknowledge
MOMENTS = [
    ("entry-sync", "after the synchronisation frame of the entry", "lead=300: 300 ns after its end", 300),
    ("reset-sync", "after the synchronisation frame that answers a reset", "lead=300: 300 ns after its end", 300),
    ("cmd-end", "after the chip's acknowledge that ends a command", "per=2200: 2,200 ns after its fall", 2000),
    ("in-cmd", "after the chip's acknowledge inside a command", "per=2200: 2,200 ns after its fall", 2000),
    ("nack", "after the chip's negative acknowledge (the frame again)", "per=2200: 250 ns after its rise", 250),
    ("read-end", "after the debug host's acknowledge of a read's last byte", "per=2200: 2,200 ns after its fall",
     2200),
    ("cancel0", "a read pending, before its first byte (/c0)", "2,900 ns after the fall of the chip's acknowledge",
     2700),
    ("cancelK", "a read pending, after a byte (/cK)", "2,600 ns after the fall of the debug host's acknowledge",
     2600),
    ("arb1", "the chip's own header of a data frame, arb=1 (/aK)", "1 ns after its fall", 1),
    ("arb250", "the chip's own header of a data frame, arb=250 (/aK)", "250 ns after its fall", 250),
]
OPENINGS = [("h1200", "a header of 1,200 ns (t0=1200) at the earliest instant"),
            ("h2500", "a header of 2,500 ns (t0=2500)"),
            ("slow", "a frame with a 1 before its last bit at per=3000 t1=150"),
            ("r8500", "a reset of 8,500 ns at the earliest instant"), ("r16000", "a reset of 16,000 ns")]
_RST = {8500: "r8500", 16000: "r16000"}
X1_NA = {(m, o): why for m, why in (
    ("nack", "after a negative acknowledge the debug host sends the frame again (§2.7): no reset there"),
    ("arb1", "after /aK the next step is a command (§2.9)"),
    ("arb250", "after /aK the next step is a command (§2.9)"))
    for o in ("r8500", "r16000")}
# SWIM table 2: the peer's longest wait inside a frame (per=3000 t1=150) x the place where the chip waits
GAP_PLACES = [(("cmd", 3), "b0 of a command, after b1 = 1"), (("cmd", 4), "pb of a command, after b0 = 1")] + \
             [(("byte", j), f"{'pb' if j == 9 else 'b%d' % (8 - j)} of a byte, after {'b%d' % (9 - j)} = 1")
              for j in range(2, 10)] + \
             [(("hack", 0), "the debug host's acknowledge of a data frame, after the chip's pb = 1")]

# AM2302: what came before a start signal x the length of the start
BEFORE = [("first", "the first start of the run"), ("idle", "an idle line of 7 ms"),
          ("s50", "a short start of 50 us"), ("s200", "a short start of 200 us"), ("s400", "a short start of 400 us"),
          ("answer", "the end of an answer")]
CLASSES = [("s50", "50 us (too short)", "ans_bef", (0, 100)), ("s200", "200 us (too short)", "ans_bef", (100, 300)),
           ("s400", "400 us (too short)", "ans_bef", (300, 600)), ("v800", "800 us", "no_bef", (600, 900)),
           ("v1700", "1,700 us", "no_bef", (1500, 2000)), ("v3300", "3,300 us", "no_bef", (3000, 3600)),
           ("v6600", "6,600 us", "no_bef", (6300, 6900)), ("v20000", "20,000 us", "no_bef", (16000, 10**6))]
_AM_SAMPLE = {50: "s50", 200: "s200", 400: "s400", 800: "v800", 1700: "v1700", 3300: "v3300", 6600: "v6600",
              20000: "v20000"}
AM_NOT_TAKEN = {}
for _b in ("idle", "s50", "s200", "s400"):
    for _c in ("v1700", "v3300", "v6600"):
        AM_NOT_TAKEN[(_b, _c)] = "not taken: a start between the ends is the first start of a row or follows an " \
                                 "answer"
for _b in ("idle", "s50", "s200", "s400", "answer"):
    AM_NOT_TAKEN[(_b, "v20000")] = "not taken: a start of 20 ms is the first start of a row only (0.8 M cycles each)"


def swim_openings(row):
    """the cells of SWIM table 1 a row has by its text: {(moment, opening)}"""
    sw, out = row["sw"], set()
    fast = sw["per"] == FAST["per"] and sw["gap"] == 0
    slow = all(sw[k] == v for k, v in SLOW.items())
    arb = {1: "arb1", 250: "arb250"}.get(sw["arb"])
    early = {"entry-sync": sw["lead"] == 300, "reset-sync": sw["lead"] == 300, "cmd-end": fast, "in-cmd": fast,
             "nack": sw["per"] == FAST["per"], "read-end": fast, "cancel0": True, "cancelK": True, "arb1": True,
             "arb250": True}

    def ones(kind, val):                       # a 1 before the frame's last bit: its next bit comes 2,850 ns later
        return any(d3swim_spec.frame_bits(kind, val)[:-1])

    def frame(mo, late, kind, val):
        if not mo:
            return
        if sw["t0"] == 2500:
            out.add((mo, "h2500"))
        if sw["t0"] == FAST["t0"] and early[mo] and not late:
            out.add((mo, "h1200"))
        if slow and ones(kind, val):
            out.add((mo, "slow"))

    def reset(mo, late, ns):
        if mo and ns in _RST and (ns != 8500 or (early[mo] and not late)):
            out.add((mo, _RST[ns]))

    end, m, late = None, None, False
    for st in row["steps"]:
        op = st["op"]
        if op == "idle":
            late = True
            continue
        if op == "ent":
            if st["v"] == "ok":
                end, m, late = "entry", "entry-sync", False
            continue
        if end is None:
            continue                           # OFF: no exchange
        if op == "rst":
            reset(m, late, st["ns"])
        else:
            fr, mods = d3swim_spec.frames(st), st["mods"]
            b = mods["b"]
            if b is None or b[0] > 0 or b[1] > 0:
                frame(m, late, *fr[0])
            for f in range(1, len(fr)):
                if b is not None and f > b[0]:
                    break
                if b is not None and f == b[0]:
                    if b[1] == 0:
                        reset("in-cmd", False, b[2])
                    else:
                        frame("in-cmd", False, *fr[f])
                    break
                frame("in-cmd", False, *fr[f])
            for f in mods["p"]:
                if f < len(fr) and (b is None or f < b[0]):
                    frame("nack", False, *fr[f])
        end = d3swim_spec.step_end(st, end)
        m = {"entry": "entry-sync", "srst": "cmd-end", "w": "cmd-end", "r": "read-end", "cancel0": "cancel0",
             "cancelK": "cancelK", "arb0": arb, "arbK": arb}.get(end, "reset-sync")
        late = False
    return out


def am_cross(row):
    """the cells of the AM2302 table a row has by its text: {(what came before, length of the start)}"""
    out, prev = set(), None
    for ctx, st, idle in d3am_spec.contexts(row):
        bef = "idle" if idle >= 3200 else "first" if ctx == "first" else "answer" if ctx == "answer" else prev
        c = _AM_SAMPLE.get(st["us"])
        if c and bef and (c[0] == "s") == (st["op"] == "short"):
            out.add((bef, c))
        if st["op"] == "short":
            prev = "s50" if st["us"] < 100 else "s200" if st["us"] < 300 else "s400"
    return out


def _first_red(proto, knobs, rows):
    for i, row in enumerate(rows):
        fails, _ = run_one(proto, row, knobs)
        if fails:
            return i, f"{row['key']}: {','.join(fails)}"
    return None, None


def crossing_devices(proto):
    """-> [(table, row name, column name, reason it does not exist or None, [(label, knobs)], structural reading or
    None, reason it is not taken or None)]"""
    out = []
    if proto == "swim":
        for m, what, _, off in MOMENTS:
            rm = "arb" if m.startswith("arb") else m
            at = what.split("(")[0].strip()
            for o, _ in OPENINGS:
                if o == "h1200" and rm == "arb":
                    devs = [(f"looks for the debug host's header once, {off + 1250:,} ns after its own header fall",
                             {"arb_sample": off + 1250})]
                elif o == "h1200":
                    devs = [(f"not looking for {off + 1250:,} ns {at}", {"blind": {rm: off + 1250}})]
                elif o == "h2500":
                    devs = [("reset threshold 2,450 ns for the low that opens there", {"th_m": {rm: 2450}})]
                elif o == "slow":
                    devs = [("drops the frame that opens there when a bit begins more than 2,700 ns after the rise "
                             "before it", {"gap_max_m": {rm: 2700}})]
                elif o == "r8500":
                    devs = [(f"not looking for {off + 600:,} ns {at}; reset threshold 8,000 ns",
                             {"blind": {rm: off + 600}, "th_rst": 8000})]
                else:
                    devs = [("a low over 12,800 ns that opens there is no reset (a counter that wraps)",
                             {"max_m": {rm: 12800}})]
                out.append(("moment x opening", m, o, X1_NA.get((m, o)), devs, swim_openings, None))
        for pos, what in GAP_PLACES:
            out.append(("longest wait x place", "per=3000 t1=150", what, None,
                        [("drops the frame when that element begins more than 2,700 ns after the rise before it",
                          {"gap_max_pos": {pos: 2700}})], None, None))
    else:
        for b, _ in BEFORE:
            for c, _, knob, band in CLASSES:
                if knob == "ans_bef":
                    devs = [(f"a start of {band[0]} to {band[1]} us is answered there", {knob: {b: band}})]
                elif band[1] < 10**6:
                    devs = [(f"a start of {band[0]:,} to {band[1]:,} us is not answered there", {knob: {b: band}})]
                else:
                    devs = [(f"a start over {band[0]:,} us is not answered there", {knob: {b: band}})]
                if c == "v800" and b in ("s50", "s200", "s400", "answer"):
                    us = 150 if b == "answer" else 350
                    devs.append((f"not looking for {us} us after it (a low still there is measured from then); "
                                 f"start threshold 780 us", {"deaf_bef": {b: us}, "th_start": 780 * US}))
                if (b, c) == ("s200", "s200"):
                    devs.append(("the lows of short starts under 300 us add up", {"acc_under": 300}))
                out.append(("before x start length", b, c, None, devs, am_cross, AM_NOT_TAKEN.get((b, c))))
    return out


def crossing(proto, rows=None):
    """-> [cell]: {"table", "row", "col", "na": the reason the cell does not exist or None, "struct": the first
    mandatory row that has the cell by its text or None, "old_struct": a row of the lists of r4 has it, "devices":
    [(label, kind, text)]}; kind "red" (text: the first red row and its columns, with "(new row)" when no row of
    the lists of r4 is red), "not-taken" (a declared limit; text: the reason) or "uncovered" """
    rows = rows or list_rows(proto)
    n_old = OLD2_N[proto]
    for row in rows:
        if run_one(proto, row, None)[0]:
            raise RuntimeError(f"the reference device is red on {row['line']}")
    cells = []
    for table, r, c, na, devs, struct, not_taken in crossing_devices(proto):
        out = []
        for label, knobs in ([] if na else devs):
            i, txt = _first_red(proto, knobs, rows)
            if i is None:
                out.append((label, "not-taken" if not_taken else "uncovered", not_taken or "no mandatory row is red"))
            else:
                out.append((label, "red", txt + (" (new row)" if i >= n_old else "")))
        has = [row["key"] for row in rows if struct and (r, c) in struct(row)]
        cells.append({"table": table, "row": r, "col": c, "na": na, "struct": has[0] if has else None,
                      "has_struct": struct is not None,
                      "old_struct": any(struct and (r, c) in struct(row) for row in rows[:n_old]), "devices": out})
    return cells


def crossing_counts(cells):
    """cells: all; na: cells that do not exist; live; devices; uncovered_before: live cells that no row of the lists
    of r4 has (by its text, or a wrong device of the cell red on none of them); taken: of those, the cells a new
    row has now, every device red; not_taken: the declared limits; uncovered: neither"""
    live = [c for c in cells if not c["na"]]

    def before(c):
        return (c["has_struct"] and not c["old_struct"]) or any(k != "red" or t.endswith("(new row)")
                                                                for _, k, t in c["devices"])

    def now(c):
        return all(k == "red" for _, k, _ in c["devices"]) and (c["struct"] or not c["has_struct"])
    late = [c for c in live if before(c)]
    nt = [c for c in late if not now(c) and any(k == "not-taken" for _, k, _ in c["devices"])]
    return {"cells": len(cells), "na": len(cells) - len(live), "live": len(live),
            "devices": sum(len(c["devices"]) for c in live), "uncovered_before": len(late),
            "taken": sum(1 for c in late if now(c)), "not_taken": len(nt),
            "uncovered": sum(1 for c in late if not now(c)) - len(nt),
            "uncovered_old": sum(1 for c in live if c not in late and not now(c))}


if __name__ == "__main__":
    for _p in ("swim", "am230x"):
        for _r in enumerate_proto(_p):
            if _r[4] is not None:
                print(_p, _r[0], _r[3], "|", _r[4], "|", _r[5], _r[6][:150])
