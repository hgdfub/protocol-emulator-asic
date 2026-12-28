#!/usr/bin/env python3
"""W11-JUDGE-D2 enumeration (PROFILE.md §4.2; COVERAGE.md part 2; fix 2): the points at which a chip can err, taken
from the specification model, the model chip that is wrong at one point only, and which mandatory row is red on it.

The model chip is the reference master (sd_ref / iec_ref: the host and the controller written from the PROFILE)
against the row's peer in the offline simulator. A POINT is a place of the model; a wrong chip is the model chip
with ONE behaviour of a fixed dictionary at one point:
  line    (phase of the drive-permission table, state, line): the chip's drive of that line is held released /
          held pulled (SD: released, 0, 1) for that phase, or pulsed to the opposite for one bit time in its middle;
          the peer reacts to what it sees
  value   (token or byte of a state, bit): that bit sent inverted; serial bus: EOI signalled where the row has
          none and not signalled where it has one
  decide  (state, event): the chip takes the event for another one (an error for a good response and the reverse,
          the other record, no record, goes on where it must stop, leaves or stays in a loop one round off,
          device present / not present)
  bound   (counted or timed bound, state): the last failing value (must be red) and the first passing value
          (must be green: "inside the rule")
  store   (kind of RX word): missing, twice, the value of another kind, one bit inverted, the stale value of the
          word before
  later   (list repair 2, 2026-12-23) a fault that shows only at a LATER visit of a state, or only for one value:
          the wrong chips of the second blind round that passed every row of the lists of FINAL c4bc27d11 (LATER
          below: each with the rows on which it differs from the model chip). The points above are the FIRST visit
          of each state on a row; a chip that is right at the first visit and wrong at the n-th is in none of them.
          These eleven are the ones a tester found; the class is not enumerated (PROFILE §5): random rows of
          generation 2 reach later rounds, second turns and longer turns.
States and events are those the specification model reaches on the rows of the SEARCH SPACE: the mandatory rows
plus the random rows of randrows.py (SPACE below: seed and number). A chip is run on every mandatory row that visits
its point until one is red; if none is, on the first SEARCH_RAND random rows that visit it (the bound of the
search). For every chip:
  red         a mandatory row on which the judge FAILs (the first in list order; its columns are printed)
  equivalent  no mandatory row is red AND on every row of the search space that visits the point the chip's
              drives and its RX stream are the same as the model chip's, event for event (the search; its bound is
              the search space)
  inside      a bound's first passing value: differs from the model chip, green on every row searched
  legal       differs from the model chip, and on every row searched the judge is green AND the run has the model
              chip's sequence of phases and its RX stream: the same path with other times or with a drive the
              drive-permission table allows; by the PROFILE as written a legal chip. (If such a chip ought to be
              wrong, a rule is missing in the PROFILE, not a row in the list: they are all printed.)
  limit       differs somewhere, no mandatory row red, and the point is one the sources leave open: the
              drive-permission entry is "not judged" (its reason is printed) or the profile names the limit
  UNCOVERED   none of these: counted and printed; a mandatory row is missing or the judge has a hole
Nothing is labelled by hand except the limits, each with its citation in LIMITS. Standard library plus the judge."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d2sim  # noqa: E402
import iec_dev  # noqa: E402
import iec_judge  # noqa: E402
import iec_ref  # noqa: E402
import iec_spec  # noqa: E402
import iec_synth  # noqa: E402
import randrows  # noqa: E402
import sd_card  # noqa: E402
import sd_judge  # noqa: E402
import sd_ref  # noqa: E402
import sd_spec  # noqa: E402
import sd_synth  # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
LISTS = os.path.join(REPO, "docs", "plans", "w11", "judge-d2", "lists")
SPACE = {"sd": ("d2e0", 96), "iec": ("d2e0", 96)}          # randrows seed and number of rows of the search space
SEARCH_RAND = 12                                           # per point: every mandatory row that visits it, then
#                                                            at most this many random rows that visit it, in order
US = 1000
FOREVER = 10**13                                           # a fault in the last phase of a run does not end
# limits: (protocol, kind, test on the point's key) -> the reason, with its citation. A point that is not red and
# not equivalent is a limit only if one of these applies; otherwise it is UNCOVERED.
LIMITS = [
    ("iec", "line", lambda k: k[1] == "bus-free" and k[3] == "atn" and k[4] == "pull",
     "ATN pulled earlier than CLK: C1 gives no order of the two pulls and no time between them (the computer pulls "
     "ATN first, KRN L36-L42); with a device on the bus nothing bounds the lead (PROFILE §5)"),
    ("iec", "line", lambda k: k[1] in ("idle-release", "talk-hold") and k[3] == "atn" and k[4] == "pull",
     "ATN released later: T_R has a minimum only (C9; PRG 'Serial bus timing': T_R min 20 us, no maximum); for an "
     "IDLE byte the idle instant of C10 bounds it and is kept"),
    ("iec", "bound", lambda k: k[1] == "tne" and k[2] == "passing",
     "T_NE = 200 us exactly: green on every row whose device has tye > 200; against a device with tye = 200 (row "
     "C07-fastdev) the byte is taken as EOI: the Guide's table gives T_NE max 200 us and T_YE min 200 us and does "
     "not say who wins at equality (PRG 'Serial bus timing'; PROFILE §3.4, §6 Q-D2-18)"),
    ("sd", "bound", lambda k: k[1] == "tail",
     "the clocks after a time-out that ends the run: H12 counts from a response's end bit; after 65 rises without "
     "a response (H8) the sources give no further count (PROFILE §2.4 H12, §5)"),
]


class FaultIo:
    """the chip's side of the bus with one line that can be forced"""

    def __init__(self, io):
        self.io, self.want, self.force = io, {}, {}

    def set(self, line, v):
        self.want[line] = v
        if line not in self.force:
            self.io.set(line, v)

    def get(self, line):
        return self.io.get(line)

    def was(self, line):
        return self.io.was(line)

    def now(self):
        return self.io.now()


def norm(log):
    """the drives of a run as one wave per (source, line): order inside a time step and drives that change
    nothing do not count"""
    w = {}
    for t, src, line, v in log:
        c = w.setdefault((src, line), [])
        if c and c[-1][0] == t:
            c[-1] = (t, v)
        else:
            c.append((t, v))
    out = {}
    for k, c in w.items():
        o = []
        for t, v in c:
            v = v if not isinstance(v, bool) else int(v)
            if (o[-1][1] if o else (0 if isinstance(c[0][1], bool) else None)) != v:
                o.append((t, v))
        if o:
            out[k] = o
    return out


def _fault_agent(fio, io, f, od):
    line, how, t0, t1 = f["line"], f["how"], f["t0"], f["t1"]
    rest = False if od else None

    def val():
        w = fio.want.get(line, rest)
        if how == "pulse":
            return (not w) if od else (0 if w in (1, None) else 1)
        return {"rel": False, "pull": True}[how] if od else {"z": None, "0": 0, "1": 1}[how]
    if how == "pulse":
        w = max(1, min(f["bit"], (t1 - t0) // 4))
        t0 = (t0 + t1) // 2
        t1 = t0 + w
    yield ("delay", max(1, t0))
    fio.force[line] = True
    io.set(line, val())
    yield ("delay", max(1, t1 - max(1, t0)))
    del fio.force[line]
    io.set(line, fio.want.get(line, rest))


class Proto:
    def __init__(self, name):
        self.name = name
        self.sd = name == "sd"
        self.spec, self.ref, self.synth, self.judge = (
            (sd_spec, sd_ref, sd_synth, sd_judge) if self.sd else (iec_spec, iec_ref, iec_synth, iec_judge))
        self.good = {}

    def rows(self, fname):
        out = []
        for ln in open(os.path.join(LISTS, fname)):
            if ln.strip() and not ln.startswith("#"):
                out.append(self.spec.parse_row(ln))
        return out

    def run(self, row, fault=None, t_max=None):
        """-> {"cols": red columns, "first": first finding, "log": drives, "pops": words, "done": bool,
        "info": the judge's info or None, "error": text or None}"""
        sim = d2sim.Sim(self.synth.LINES)
        ioh = sim.io("chip")
        hrep, prep = {}, {}
        kind = fault["kind"] if fault else None
        fio = FaultIo(ioh) if kind == "line" else ioh
        sim.add("master", self.ref.run(fio, row, hrep, fault["knobs"] if kind == "knob" else None), ioh)
        if self.sd:
            ioc = sim.io("peer")
            sim.add("card", sd_card.run(ioc, row, prep), ioc)
        else:
            for name, gen, io in iec_dev.agents(lambda: sim.io("peer"), row, prep):
                sim.add(name, gen, io)
        if kind == "line":
            io2 = sim.io("chip")
            sim.add("fault", _fault_agent(fio, io2, fault, not self.sd), io2)
        t_max = t_max or 4 * 10**9
        try:
            t = sim.run(t_max)
        except d2sim.SimError as e:
            return {"cols": ["sim"], "first": f"the simulator refused the chip: {e}", "log": None, "pops": None,
                    "done": False, "info": None, "error": str(e)}
        done = bool(hrep.get("done"))
        end = (hrep["t_end"] + self.synth.TAIL_NS) if done else max(t, t_max)
        if self.sd:
            pops = list(hrep.get("rx") or [])
        else:
            items = []
            for it in hrep.get("rx") or []:
                if it[0] == "data":
                    items += [("data", it[1])] + ([("mark", iec_spec.MARK_EOI)] if it[2] else [])
                else:
                    items.append(("mark", it[1]))
            pops = iec_spec.ref_rx_words(items)
        if kind == "store":
            pops = fault["fn"](list(pops))
        peer = dict(prep)
        peer["error"] = next((e for e in sim.errors if not e.startswith("master:")), None)
        result = {"complete": True, "error": None, "peer": peer, "pops": pops,
                  "drives": [list(x) for x in sim.bus.log],
                  "finish": {"flags": 0, "chip_stat": 0, "hif_err": 0, "cores": {}}, "padmon": {"errors": []},
                  "ref": dict(hrep)}
        if not done:                                       # as on the bench: the row runs to its budget
            result.update({"over_budget": True, "budget": (t_max - 2000) // 25})
        plan = {"plan": "synth", "rx_format": dict(self.spec.REF_FORMAT if self.sd else self.spec.REF_RX)}
        if not self.sd:
            plan["tx_format"] = dict(self.spec.REF_TX)
        out = {"log": norm(sim.bus.log), "pops": list(pops), "done": done, "info": None,
               "error": None, "t_end": hrep.get("t_end"), "path": None}
        try:
            cols, info = self.judge.judge(sim.pad_wave(end), row, result, plan, None)
        except Exception as e:  # noqa: BLE001 - reported as its own class, never as red
            out.update({"cols": ["JUDGE-ERROR"], "first": f"{type(e).__name__}: {e}", "error": str(e)})
            return out
        red = [c for c in self.judge.COLS if cols[c][0] == "FAIL"]
        out.update({"cols": red, "info": info, "path": [n for a, b, n in info["phases"] if b > a],
                    "first": next((f"{c}: {cols[c][1][0]}" for c in red if cols[c][1]), "")})
        return out

    def base(self, row):
        """the model chip on the row (cached): its run, the phases with their states, the model's events"""
        k = row["line"]
        if k not in self.good:
            g = self.run(row)
            if g["cols"] or not g["done"]:
                raise RuntimeError(f"the model chip is not green on {row['key']}: {g['cols']} {g['first']}")
            g["budget_ns"] = 2000 + (2 * ((g["t_end"] - 2000 + 24) // 25) + 20000) * 25
            g["pts"] = (sd_points if self.sd else iec_points)(row, g)
            self.good[k] = g
        return self.good[k]


# ---------------------------------------------------------------------------------------------------- SD points
SD_BOUNDS = [  # (knob, where, rule, failing value, passing value)
    ("pre", "run", "H2: at least 74 clocks before the first command", 73, 74),
    ("period", "run", "H1: the period not under the plan's", 2475, 2500),
    ("period", "run", "H1: the period inside the band", 2775, 2750),
    ("setup", "cmd", "H5: set-up of a CMD change", 4, 5),
    ("hold", "cmd", "H5: hold of a CMD change", 4, 5),
    ("ncc", "cmd0", "H12: 8 clocks after CMD0", 7, 8),
    ("nrc", "resp", "H12: 8 clocks from a response to the next command", 7, 8),
    ("last", "resp-last", "H12: at least 8 rises after the last response", 7, 8),
    ("tail", "none-last", "the clocks after a time-out that ends the run", 7, 8),
    ("rel_fall", "wait", "H6: CMD released by the second fall after the end bit", 3, 2),
    ("tmo", "wait", "H8: 65 rises without a start bit (64: N2)", 64, 65),
    ("tmo", "wait", "H8: not before 65 rises (66 is allowed)", None, 66),
]


def sd_states(row):
    """the model's (command index, event) per command of the row's expected run"""
    exp = sd_spec.expect(row)
    out, it, n = [], iter(exp["items"]), {}
    for idx, arg in exp["cmds"]:
        n[idx] = n.get(idx, 0) + 1
        if idx == 0:
            out.append((0, "-", arg))
            continue
        item = next(it)
        if item[0] == "none":
            ev = "none"
        else:
            bits, v = item[1], item[2]
            ev = v
            if idx == 8 and v == "crc" and sd_spec.from_bits(bits[28:40]) != (arg & 0xFFF):
                ev = "crc+echo"
            if idx == 41:
                flip = any(b["kind"] == "bit" and b["cmd"] == 41 and b["n"] == 39 and b["k"] == n[41]
                           for b in row["bad"])
                ev = ("reads-" if flip else "") + ("ready" if bits[8] else "busy")
        out.append((idx, ev, arg))
    return exp, out


def _sd_labels(exp):
    lab = []
    for item in exp["items"]:
        if item[0] == "none":
            lab.append("none")
        else:
            lab += ["word"] * len(sd_spec.resp_words(item[1], sd_spec.REF_FORMAT["tail"])) + [item[2]]
    return lab + [exp["end"]]


def _store(labels, values, others):
    """-> {(kind of word, behaviour): fn(pops)}: the first word of each kind"""
    out = {}
    for kind in dict.fromkeys(labels):
        i = labels.index(kind)
        out[(kind, "missing")] = lambda p, i=i: p[:i] + p[i + 1:]
        out[(kind, "twice")] = lambda p, i=i: p[:i + 1] + p[i:]
        out[(kind, "one bit inverted")] = lambda p, i=i: p[:i] + [p[i] ^ 1] + p[i + 1:]
        if i > 0:
            out[(kind, "the stale word before it")] = lambda p, i=i: p[:i] + [p[i - 1]] + p[i + 1:]
        for o in others:
            if o != kind and kind in values:
                out[(kind, f"the record {o}")] = lambda p, i=i, o=o: p[:i] + [values[o]] + p[i + 1:]
    return out


def sd_points(row, g):
    """-> {key: fault} for the model chip's run g of this row"""
    exp, states = sd_states(row)
    pts = {}
    # line points: the phases of the run, each with the state it belongs to
    j = -1
    seen = set()
    for t0, t1, name in g["info"]["phases"]:
        if name == "command":
            j += 1
        st = ("-", "-") if j < 0 or name in ("power", "init-clocks") else states[min(j, len(states) - 1)][:2]
        if st[0] == "-":
            st = "-"
        elif name in ("command", "turn", "window"):        # before the response is known: the command is the state
            st = f"CMD{st[0]}"
        else:
            st = f"CMD{st[0]}/{st[1]}"
        if t1 - t0 < 4 or (name, st) in seen:
            continue
        seen.add((name, st))
        last = t1 >= g["info"]["phases"][-1][1]
        for line, hows in (("clk", ("z", "0", "1")), ("cmd", ("z", "0", "1", "pulse"))):
            for how in hows:
                pts[("line", name, st, line, how)] = {
                    "kind": "line", "line": line, "how": how, "t0": t0, "bit": 1250,
                    "t1": FOREVER if last and how != "pulse" else t1}
    first = {}
    for n, (idx, ev, arg) in enumerate(states):
        first.setdefault((idx, ev), n)
    # value points: every bit of the token of each state (the argument's class with it)
    seen = set()
    for n, (idx, ev, arg) in enumerate(states):
        cls = {8: "pattern", 41: f"HCS={(arg >> 30) & 1}"}.get(idx, "-")
        if (idx, cls) in seen:
            continue
        seen.add((idx, cls))
        for bit in range(48):
            pts[("value", f"CMD{idx}", cls, f"bit {bit}")] = {"kind": "knob", "knobs": {"tok_xor": {n: 1 << bit}}}
    # decide points
    for (idx, ev), n in first.items():
        if idx == 0:
            continue
        base = {"none": "none", "crc": "crc", "echo": "echo", "crc+echo": "crc"}.get(ev, "ok")
        d = {}
        if base != "ok" and not (idx == 8 and base == "none"):
            d["taken as a good response"] = {"mis": {(idx, base): ("ok", "ok")}}
            d["the right record, but goes on"] = {"mis": {(idx, base): (base, "ok")}}
            d["no record"] = {"mis": {(idx, base): (None, base)}}
            for rec in ("ok", "none", "crc", "echo"):
                if rec != base:
                    d[f"the record {rec}"] = {"mis": {(idx, base): (rec, base)}}
        elif base == "none":
            d["taken as an error: stops"] = {"mis": {(8, "none"): ("none", "crc")}}
            d["HCS as after an answered CMD8"] = {"hcs_v1": 1}
            d["the record ok"] = {"mis": {(8, "none"): ("ok", "none")}}
            d["no record"] = {"mis": {(8, "none"): (None, "none")}}
        else:
            d["taken as a CRC error: stops"] = {"mis": {(idx, "ok"): ("crc", "crc")}}
            d["the record crc, goes on"] = {"mis": {(idx, "ok"): ("crc", "ok")}}
            d["no record"] = {"mis": {(idx, "ok"): (None, "ok")}}
            if idx == 8:
                d["HCS as after no answer"] = {"hcs_v2": 0}
        if ev == "crc+echo":
            d["the echo checked before the CRC7"] = {"echo_first": True}
        if idx == 41 and ev in ("busy", "reads-busy"):
            d["leaves the loop on busy"] = {"stop_after": sum(1 for s in states[:n + 1] if s[0] == 41)}
        if idx == 41 and ev in ("ready", "reads-ready"):
            d["one more round after ready"] = {"extra_round": 1}
        for how, knobs in d.items():
            pts[("decide", f"CMD{idx}", ev, how)] = {"kind": "knob", "knobs": knobs}
    # bound points
    for knob, where, rule, bad, ok in SD_BOUNDS:
        for val, side in ((bad, "failing"), (ok, "passing")):
            if val is None:
                continue
            if where == "run":
                if knob == "period" and row["rate"] != 400:
                    continue
                pts[("bound", knob, val, side, "-", rule)] = {"kind": "knob", "knobs": {knob: val}}
                continue
            if where in ("resp-last", "none-last"):          # the end of the run, by how its last command ended
                idx, ev = states[-1][:2]
                if (ev == "none") == (where == "none-last"):
                    kn = {"tail": val} if where == "none-last" else {"at": {(len(states) - 1, "nrc"): 0}, "tail": val}
                    pts[("bound", knob, val, side, f"CMD{idx}/{ev}", rule)] = {"kind": "knob", "knobs": kn}
                continue
            for (idx, ev), n in first.items():
                if (where == "cmd0") != (idx == 0) and where != "cmd":
                    continue
                if where == "resp" and (ev == "none" or n == len(states) - 1):
                    continue
                st = f"CMD{idx}/{ev}" if where == "resp" else f"CMD{idx}"    # before the response: the command
                if where != "resp":
                    n = next(i for i, x in enumerate(states) if x[0] == idx)
                pts[("bound", knob, val, side, st, rule)] = {"kind": "knob", "knobs": {"at": {(n, knob): val}}}
    # later visits (list repair 2)
    n41 = [n for n, s in enumerate(states) if s[0] == 41]
    n55 = [n for n, s in enumerate(states) if s[0] == 55]
    for b in row["bad"]:
        if b["kind"] == "vca":
            for bits in (3, 2):                              # the echo of the voltage 0001 compared in its low bits
                if b["x"] != 1 and (b["x"] ^ 1) & ((1 << bits) - 1) == 0:
                    pts[("later", "CMD8", "echo", f"the voltage echo compared in its low {bits} bits")] = {
                        "kind": "knob", "knobs": {"mis": {(8, "echo"): ("ok", "ok")}}}
        if b.get("cmd") == 55 and b.get("k", 1) >= 3 and len(n55) >= b["k"]:
            ev = states[n55[b["k"] - 1]][1]
            if ev == "crc":
                pts[("later", "CMD55", "crc", "taken as a good response from the third round on")] = {
                    "kind": "knob", "knobs": {"mis": {(55, "crc"): ("ok", "ok")}}}
            if ev == "none":
                pts[("later", "CMD55", "none", "goes on from the third round on")] = {
                    "kind": "knob", "knobs": {"mis": {(55, "none"): ("none", "ok")}}}
    if len(n41) >= 9:
        pts[("later", "CMD41", "busy", "the loop given up after 8 rounds")] = {
            "kind": "knob", "knobs": {"stop_after": 8}}
    if len(n41) >= 5:
        pts[("later", "CMD41", "round 5", "CMD released one fall late in the window, this round only")] = {
            "kind": "knob", "knobs": {"at": {(n41[4], "rel_fall"): 3}}}
        pts[("later", "CMD41", "round 5", "the argument's HCS bit lost, this round only")] = {
            "kind": "knob", "knobs": {"arg_xor": {n41[4]: 1 << 30}}}
    # store points
    f = sd_spec.REF_FORMAT
    for (kind, how), fn in _store(_sd_labels(exp), {k: f[k] for k in ("ok", "none", "crc", "echo", "done", "abort")},
                                  ("ok", "none", "crc", "echo", "done", "abort")).items():
        pts[("store", kind, how)] = {"kind": "store", "fn": fn}
    return pts


# --------------------------------------------------------------------------------------------- serial bus points
def _iec_bounds(rate):
    b = iec_spec.BAND[rate]
    s = iec_spec
    return [  # (knob, where, rule, failing, passing)
        ("atn_wait", "group", "C2 / C3: not before 1000 us after an ATN fall that no DATA fall follows",
         s.NODEV_MIN - 2, s.NODEV_MIN - 1),
        ("atn_wait", "nodev", "C2: released by 2000 us", s.NODEV_MAX, s.NODEV_MAX - 1),
        ("tne", "noeoi", "C5: T_NE at most 200 us", s.TNE_MAX + 1, s.TNE_MAX),
        ("try_", "eoi", "C6: T_RY at most 60 us", s.TRY_MAX + 1, s.TRY_MAX),
        ("ts", "byte", "C7: T_S at least the band's minimum", b["ts"][0] - 1, b["ts"][0]),
        ("ts", "byte", "C7: T_S at most the band's maximum", b["ts"][1] + 1, b["ts"][1]),
        ("tv", "byte", "C7: T_V at least the band's minimum", b["tv"][0] - 1, b["tv"][0]),
        ("tv", "byte", "C7: T_V at most the band's maximum", b["tv"][1] + 1, b["tv"][1]),
        ("tbb", "next", "C8: T_BB at least 100 us", s.TBB_MIN - 1, s.TBB_MIN),
        ("tr", "rel", "C9: T_R at least 20 us", s.TR_MIN - 1, s.TR_MIN),
        ("ttk", "turn", "C11: T_TK at least 20 us", s.TTK_MIN - 1, s.TTK_MIN),
        ("ttk", "turn", "C11: T_TK at most 100 us", s.TTK_MAX + 1, s.TTK_MAX),
        ("tye", "turn", "C15: T_YE at least 200 us", s.TYE_MIN - 1, s.TYE_MIN),
        ("tei", "turn", "C15: T_EI at least 60 us", s.TEI_MIN - 1, s.TEI_MIN),
        ("tf", "turn", "C16: T_F at most 1000 us", s.TF_MAX + 1, s.TF_MAX),
        ("tfr", "turn", "C17: T_FR at least 60 us", s.TFR_MIN - 1, s.TFR_MIN),
        ("idle", "idle", "C10: the idle instant at most 1000 us after the data accepted", s.IDLE_MAX - 20 * US + 1,
         s.IDLE_MAX - 20 * US),
    ]


def iec_steps(row):
    """the model's state of each step: its tags, first of its ATN group or not"""
    out, atn_low, prev = [], False, None
    for s in row["steps"]:
        t = s["tags"]
        first = "atn" in t and not atn_low
        held = first and prev is not None and not ({"idle", "turn"} & prev)
        prev = t
        if "atn" in t:
            atn_low = True
        if "rel" in t:
            atn_low = False
        cls = ("ATN" if "atn" in t else "data") + ("+EOI" if "eoi" in t else "") + \
            ("+TURN" if "turn" in t else "+IDLE" if "idle" in t else "+REL" if "rel" in t else "")
        out.append({"cls": cls + (" (first of its group, the device holds DATA)" if held else
                                  " (first of its group)" if first else ""), "first": first, "held": held,
                    "tags": t})
    return out


def _iec_labels(exp):
    lab = []
    for it in exp["items"]:
        if it[0] == "data":
            lab += ["data"] + (["eoi"] if it[2] else [])
        else:
            lab.append({iec_spec.MARK_OK: "ok", iec_spec.MARK_NODEV: "nodev", iec_spec.MARK_FRAME: "frame",
                        iec_spec.MARK_RTMO: "rtmo"}[it[1]])
    return lab


def iec_points(row, g):
    exp = iec_spec.expect(row)
    steps = iec_steps(row)
    nodev = exp["nodev"]
    pts = {}
    si, opened, rx, turn_i, seen = -1, False, 0, 0, set()
    if nodev:
        steps = [dict(steps[0], cls="no device")]
    for t0, t1, name in g["info"]["phases"]:
        if name in ("atn-lead", "atn-wait", "rts-wait") and not opened:
            si, opened = si + 1, True
        if name == "byte":
            opened = False
        if name == "listen-wait":
            turn_i = 0
        if name == "listen-byte":
            rx, turn_i = rx + 1, turn_i + 1
        if nodev or name in ("bus-free", "end", "tail", "lost", "nodev-wait", "nodev-rel"):
            st = "no device" if nodev else "-"
        elif name in ("listen-byte", "listen-ack"):
            eoi = exp["sent"][min(rx, len(exp["sent"])) - 1][1]
            st = "received byte" + (" with EOI" if eoi else "") + (" (first of its turn)" if turn_i == 1 else "")
        else:
            st = steps[min(max(si, 0), len(steps) - 1)]["cls"]
        if t1 - t0 < 4 or (name, st) in seen:
            continue
        seen.add((name, st))
        last = t1 >= g["info"]["phases"][-1][1]
        for line in ("atn", "clk", "data"):
            for how in ("rel", "pull", "pulse"):
                pts[("line", name, st, line, how)] = {"kind": "line", "line": line, "how": how, "t0": t0,
                                                      "t1": FOREVER if last and how != "pulse" else t1,
                                                      "bit": 40 * US}
    first = {}
    for i, s in enumerate(steps):
        first.setdefault(s["cls"], i)
    if nodev:
        pts[("decide", "ATN fall", "no device answers", "goes on and sends")] = {
            "kind": "knob", "knobs": {"go_after_nodev": True}}
    else:
        pts[("decide", "ATN fall", "a device answers", "device not present")] = {"kind": "knob",
                                                                              "knobs": {"deaf": True}}
        for cls, i in first.items():
            for bit in range(8):
                pts[("value", cls, f"bit {bit}")] = {"kind": "knob", "knobs": {"flip": (i, bit)}}
            pts[("value", cls, "EOI signalling inverted")] = {"kind": "knob", "knobs": {"eoi_xor": (i,)}}
        if exp["sent"]:
            pts[("decide", "byte received", "the talker signals EOI", "no EOI response")] = {
                "kind": "knob", "knobs": {"no_eoi": True}}
    for knob, where, rule, bad, ok in _iec_bounds(row["rate"]):
        for val, side in ((bad, "failing"), (ok, "passing")):
            if where == "nodev":
                if nodev:
                    pts[("bound", knob, side, "no device", rule)] = {"kind": "knob", "knobs": {knob: val}}
                continue
            if nodev and where != "group":
                continue
            for cls, i in first.items():
                s = steps[i]
                use = {"group": s["held"] or nodev, "noeoi": "eoi" not in s["tags"], "eoi": "eoi" in s["tags"], "byte": True,
                       "next": not s["first"], "rel": "rel" in s["tags"], "turn": "turn" in s["tags"],
                       "idle": "idle" in s["tags"]}[where]
                if use:
                    pts[("bound", knob, side, cls, rule)] = {
                        "kind": "knob", "knobs": {"at": {(i, knob): val}}}
    # later visits (list repair 2)
    if not nodev:
        got = [it for it in exp["items"] if it[0] == "data"]
        n_eoi = len([it for it in got if it[2]])
        if n_eoi >= 2 and len(row["say"]) >= 2:
            pts[("later", "second TALK turn", "the last-byte flag never cleared")] = {
                "kind": "knob", "knobs": {"eoi_stuck": True}}
        if n_eoi >= 2:
            pts[("later", "second EOI response", "the wait for the byte not armed again")] = {
                "kind": "knob", "knobs": {"rtmo_later": 1}}
        if len(got) >= 7:
            pts[("later", "seventh received byte", "a receive counter of 6")] = {
                "kind": "knob", "knobs": {"rx_max": 6}}
        if row["t"]["tf"] > 996:
            pts[("later", "data accepted after 996 us", "the wait for data accepted 996 us")] = {
                "kind": "knob", "knobs": {"tf_wait": 996 * US}}
    vals = {"ok": 0x8000 | iec_spec.MARK_OK, "nodev": 0x8000 | iec_spec.MARK_NODEV, "eoi": 0x8000 | iec_spec.MARK_EOI}
    for (kind, how), fn in _store(_iec_labels(exp), vals, ("ok", "nodev", "eoi")).items():
        pts[("store", kind, how)] = {"kind": "store", "fn": fn}
    return pts


# ------------------------------------------------------------------------------------------------- the enumeration
def limit_of(P, key):
    """-> the reason this point is one the sources leave open, or None"""
    if key[0] == "line":
        phase, line = key[1], key[3]
        e = P.spec.PERM[phase]["lines"]
        if P.sd:
            ent = [e["clk"]] if line == "clk" else [e["cmd"], e["level"]]
        else:
            ent = [e[line]]
        if all(x[0] == "A" for x in ent):
            return "drive permission, not judged: " + "; ".join(x[2] for x in ent)
    for proto, kind, test, why in LIMITS:
        if proto == P.name and kind == key[0] and test(key):
            return why
    return None


def enumerate_proto(name, lists=None, space=None):
    """-> {"points": [(key, outcome, detail)], "rows": mandatory rows, "n_space": rows searched, "classes": ...}"""
    P = Proto(name)
    mand = []
    for f in (lists or [f"{name}.txt"]):
        mand += P.rows(f)
    seed, n = space or SPACE[name]
    rand = [P.spec.parse_row(line) for line, _ in randrows.rows(name, seed, n)]
    allrows = mand + rand
    keys = {}
    for r in allrows:
        for k in P.base(r)["pts"]:
            keys.setdefault(k, []).append(r)
    out = []
    for key in sorted(keys, key=lambda k: tuple(str(x) for x in k)):
        visit = keys[key]
        passing = key[0] == "bound" and "passing" in key
        red = diff = off = None
        n_run = 0
        for r in visit:
            if r not in mand:
                continue
            g = P.base(r)
            c = P.run(r, g["pts"][key], g["budget_ns"])
            n_run += 1
            if c["cols"]:
                red = (r["key"], c["cols"], c["first"])
                break
            if diff is None and (c["log"] != g["log"] or c["pops"] != g["pops"]):
                diff = r["key"]
            if off is None and (c["path"] != g["path"] or c["pops"] != g["pops"]):
                off = r["key"]
        if red is None:                                     # the search over the rest of the space
            for r in [r for r in visit if r not in mand][:SEARCH_RAND]:
                g = P.base(r)
                c = P.run(r, g["pts"][key], g["budget_ns"])
                n_run += 1
                if c["cols"]:
                    diff = (r["line"], c["cols"], c["first"])
                    break
                if diff is None and (c["log"] != g["log"] or c["pops"] != g["pops"]):
                    diff = r["key"]
                if off is None and (c["path"] != g["path"] or c["pops"] != g["pops"]):
                    off = r["key"]
        n_m = len([r for r in visit if r in mand])
        why = limit_of(P, key)
        if red is not None and "JUDGE-ERROR" in red[1]:
            out.append((key, "UNCOVERED", f"the judge stopped on {red[0]}: {red[2]}"))
        elif red is not None and passing:
            out.append((key, "limit", why) if why else
                       (key, "UNCOVERED", f"a passing value is red on {red[0]}: {red[2]}"))
        elif red is not None:
            out.append((key, "red", (red[0], ",".join(red[1]))))
        elif diff is None:
            out.append((key, "equivalent", f"{n_run} runs on {len(visit)} rows ({n_m} mandatory)"))
        elif passing and not isinstance(diff, tuple):
            out.append((key, "inside", f"green on {n_run} rows"))
        else:
            if why:
                out.append((key, "limit", why))
            elif not isinstance(diff, tuple) and off is None:
                out.append((key, "legal", f"green, the model chip's path and RX stream on {n_run} rows"))
            elif isinstance(diff, tuple):
                out.append((key, "UNCOVERED", f"no mandatory row is red ({n_m} visit the point); red on the row: "
                                              f"{diff[0]} [{','.join(diff[1])}]"))
            else:
                out.append((key, "UNCOVERED", f"differs from the model chip on {diff}, green on all {n_run} rows "
                                              f"searched ({n_m} mandatory)"))
    return {"points": out, "rows": [r["key"] for r in mand], "n_space": len(allrows), "n_rand": len(rand),
            "seed": seed}


def counts(res):
    c = {}
    for key, outc, _ in res["points"]:
        c.setdefault(key[0], {}).setdefault(outc, 0)
        c[key[0]][outc] += 1
    return c


KINDS = ("line", "value", "decide", "bound", "store", "later")
OUTC = ("red", "equivalent", "inside", "legal", "limit", "UNCOVERED")
_CACHE = {}


def result(name):
    if name not in _CACHE:
        _CACHE[name] = enumerate_proto(name)
    return _CACHE[name]


def _keytext(key):
    return " / ".join(str(x) for x in key[1:])


def part2():
    """COVERAGE.md part 2 (lines)"""
    out = ["## Part 2: the points of the specification model and the chip wrong at one point",
           "",
           "Written by `d2enum.py` (its head says what a point, a wrong chip and each outcome is). The model chip "
           "is the reference master of the PROFILE; a wrong chip is the model chip with one behaviour of the "
           "dictionary at one point; the peer reacts to it in the offline simulator and the judge judges the "
           "result as it judges a bench run (column `sig` is not run offline).",
           ""]
    for name, title in (("iec", "Serial bus"), ("sd", "SD")):
        res = result(name)
        c = counts(res)
        out += [f"### {title}", "",
                f"Mandatory rows: {len(res['rows'])} (`lists/{name}.txt`). Search space: these and {res['n_rand']} "
                f"random rows (`randrows.py --proto {name} --seed {res['seed']} --n {res['n_rand']}`).", "",
                "| Kind of point | chips | red on a mandatory row | equivalent (search) | inside the rule | "
                "legal (same path) | limit | UNCOVERED |", "|---|---|---|---|---|---|---|---|"]
        tot = {o: 0 for o in OUTC}
        for k in KINDS:
            row = c.get(k, {})
            for o in OUTC:
                tot[o] += row.get(o, 0)
            out.append(f"| {k} | {sum(row.values())} | " + " | ".join(str(row.get(o, 0)) for o in OUTC) + " |")
        out.append(f"| all | {sum(tot.values())} | " + " | ".join(str(tot[o]) for o in OUTC) + " |")
        out.append("")
        by_row = {}
        for key, outc, det in res["points"]:
            if outc == "red":
                by_row.setdefault(det[0], {}).setdefault(det[1], 0)
                by_row[det[0]][det[1]] += 1
        out += ["Red chips per mandatory row (the first row in list order that is red on the chip) and columns:", ""]
        for r in res["rows"]:
            cols = by_row.get(r, {})
            out.append(f"- `{r}`: {sum(cols.values())}" + (" (" + "; ".join(
                f"{n} {c_}" for c_, n in sorted(cols.items(), key=lambda x: -x[1])) + ")" if cols else ""))
        out.append("")
        for outc, head in (("UNCOVERED", "UNCOVERED points (each is a hole: a row is missing or the judge does not "
                                         "see it)"),
                           ("limit", "Limits (the sources leave the point open; not red on any mandatory row)"),
                           ("legal", "Legal by the PROFILE as written (green, the model chip's path and RX stream "
                                     "on every row searched; if one of these ought to be wrong, the PROFILE lacks "
                                     "the rule)"),
                           ("equivalent", "Equivalent by search (the chip is the model chip on every row searched)"),
                           ("inside", "Inside the rule (a bound's first passing value: green)")):
            sel = [(key, det) for key, o, det in res["points"] if o == outc]
            out += [f"{head}: {len(sel)}", ""]
            grp = {}
            for key, det in sel:
                grp.setdefault((key[0], det if outc in ("limit", "UNCOVERED") else ""), []).append(key)
            for (kind, det), ks in grp.items():
                if outc in ("equivalent", "inside", "legal") or len(ks) > 6:
                    names = sorted({_keytext(k) for k in ks})
                    out.append(f"- {kind} ({len(ks)}): " + "; ".join(names[:400]) + (f" -- {det}" if det else ""))
                else:
                    for k in ks:
                        out.append(f"- {kind}: {_keytext(k)} -- {det}")
            out.append("")
        out += ["Every red chip, by kind (point -> row [columns]):", ""]
        for k in KINDS:
            grp = {}
            for key, outc, det in res["points"]:
                if key[0] == k and outc == "red":
                    head = " / ".join(str(x) for x in key[1:3])
                    grp.setdefault(head, []).append(" / ".join(str(x) for x in key[3:]) + f" -> {det[0]} [{det[1]}]")
            for head, items in grp.items():
                out.append(f"- {k}: {head}: " + "; ".join(items))
        out.append("")
    return out


def main(argv):
    bad = 0
    for name in (argv or ["iec", "sd"]):
        res = result(name)
        c = counts(res)
        tot = {o: sum(c.get(k, {}).get(o, 0) for k in KINDS) for o in OUTC}
        print(f"D2ENUM {name}: chips={sum(tot.values())} " + " ".join(f"{o}={tot[o]}" for o in OUTC)
              + f" space={res['n_space']} rows")
        for key, outc, det in res["points"]:
            if outc == "UNCOVERED":
                print(f"  UNCOVERED {key[0]}: {_keytext(key)} -- {det}")
        bad += tot["UNCOVERED"]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
