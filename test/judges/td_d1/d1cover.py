#!/usr/bin/env python3
"""W11-JUDGE-D1 coverage of the mandatory lists (lists/em4305.txt, lists/t55xx.txt) by points of the specification
model, and the writer of docs/plans/w11/judge-d1/COVERAGE.md (fix 1, list repair 2; PROFILE.md section 6). No
firmware was read. This script is not a judge of a run: no column of the judge reads it.

The specification model is d1_synth (the ideal reader of PROFILE 1.2-3.3) with the two spec modules. A PLACE is one
spot of that model where a chip can be wrong on its own: a counted bound, entered from one state, at one plan; one
bit of one field; one step of the exchange. Every family of places is a loop over the model's own tables (commands,
plans, carriers, timing values, bit positions). At each place a FIXED DICTIONARY of wrong behaviours is generated
(for a count: one less, one more, a field one bit narrower, kept as time where the carrier is not 125 kHz; for a
value: the other value; for a stored value: the stale one kept; ...): a POINT is one behaviour at one place, and
the wrong chip of a point is the model chip with that behaviour there and nowhere else (a fault of d1_synth that is
None on every row that does not reach the place). No point and no wrong chip is chosen by hand.

For each point the script runs the whole judge on the mandatory rows that reach it and names the first row that is
red and its red columns ('row'). A point without such a row is SEARCHED: the wrong chip against the right chip on
every row of the model up to a bound (every sequence of up to SEARCH_DEPTH commands, one sample command per kind,
each later command queued or spaced, on the point's plan). No row of the search red = 'equivalent' (the behaviour
is not a fault the contract can see up to that bound); a row of the search red = the point is UNCOVERED: 'reduced'
if a listed reduction of a product (RED) takes it, with the witness row printed, else 'OPEN'. 'limit' = no row of
the grammar or the profile can ask for it (stated by hand, with the reason; these are not behaviours of the
dictionary). 'bench' = the model chip of the point is no program this bench can be given (the power-up constant:
the bench pushes the first words itself): counted apart, never as red. The offline tests fail on any OPEN point
and on a stale COVERAGE.md.

List repair 2 (the second blind round's L1 to L3): the first field stop / start gap is also a place per plan and
command kind and per plan and place in the run (2 to MAXPOS), and the joint product (kind x place x how the command
arrived) is counted cell by cell (cells(); reduction R6); the power-up points are 'bench'; a chip that is late is
judged at the bench's end of the dump with the decoders' own end rule (NOGAP), so that 'equivalent' holds for
column sig too (reduction R7).

A plan name is a program of its own (PROFILE 1.6): every bound is taken per plan. The third-party column sig is
not used here (the decoder's expected texts are handed in): only spec-derived columns decide.
usage: d1cover.py [--write | --check]      (no option: the totals)"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
for _d in ("test/judges", "test/host"):
    sys.path.insert(1, os.path.join(REPO, _d))
import d1util as du  # noqa: E402
import d1mon as mon  # noqa: E402
import d1judge as dj  # noqa: E402
import d1_synth as sy  # noqa: E402
import em_spec as es  # noqa: E402
import t55_spec as ts  # noqa: E402
import em_bus  # noqa: E402

PKG = os.path.join(REPO, "docs", "plans", "w11", "judge-d1")
LISTS = os.path.join(PKG, "lists")
OUT = os.path.join(PKG, "COVERAGE.md")
SPEC = {"em4305": es, "t55xx": ts}
LIST = {"em4305": "em4305.txt", "t55xx": "t55xx.txt"}
ROW_CAP = 2050000                # clock cycles from START to the end of the run: the judge's memory (PROFILE 4)
LINK_CAP = 3600                  # periods: a queued link's pause + the next command's length (the bench offers a
#                                  command's words for 4,000 periods, PROFILE 1.5: no row may lean on how many words
#                                  a plan uses per command)
# the plan names of the contract: clock cycles per RF period and the timing values (PROFILE 2.6, 3.6)
PLANS = {"em4305": {"em125": (320, (55, 18, 14)), "em125s23": (320, (55, 18, 23)), "em100": (400, (55, 18, 14)),
                    "em149": (268, (55, 18, 14))},
         "t55xx": {"t55": (320, (15, 10, 24, 56)), "t55min": (320, (8, 8, 16, 48)), "t55max": (320, (50, 20, 32, 64)),
                   "t55f100": (400, (15, 10, 24, 56)), "t55f149": (268, (15, 10, 24, 56))}}
TIMN = {"em4305": ("ffs", "on0", "stop"), "t55xx": ("sgap", "wgap", "d0", "d1")}
KHZ = {320: "125 kHz", 400: "100 kHz", 268: "149.25 kHz"}
# the mandatory rows before fix 1 (commit ddd0f5dd0): they keep their names, lines and positions
BASE = {"em4305": [
    "E01-read em125 read:5", "E02-write em125 write:3:DEADBEEF", "E03-login em125 login:12345678",
    "E04-protect em125 protect:00007FFF", "E05-disable em125 disable", "E06-zeros em125 write:0:00000000",
    "E07-ones em125 write:15:FFFFFFFF", "E08-wr-rd em125 write:4:0002008F read:4:q",
    "E09-login-wr em125 login:A5A5A5A5 write:2:CAFEF00D:q", "E10-rd-rd em125 read:1 read:14",
    "E11-rd-q em125 read:1 read:2:q", "E12-prot-q em125 protect:00000001 read:15:q",
    "E13-s23 em125s23 write:7:0F1E2D3C --tim 55,18,23", "E14-s23-q em125s23 login:89ABCDEF read:8:q --tim 55,18,23",
    "E15-f100 em100 write:10:13579BDF --per 400", "E16-f149 em149 write:11:2468ACE0 --per 268",
    "E17-f149-q em149 login:0F0F0F0F read:6:q --per 268", "E18-run10 em125 login:FFFFFFFF --sig no",
    "E19-gl em125 read:6"], "t55xx": [
    "T01-write t55 write:0:0:DEADBEEF:3", "T02-lock t55 write:0:1:00148040:0", "T03-page1 t55 write:1:0:6DD00000:3",
    "T04-pwrite t55 pwrite:0:12345678:0:CAFEF00D:5", "T05-pwlock t55 pwrite:1:FFFFFFFF:1:00000000:7",
    "T06-read t55 read:0:5", "T07-pread t55 pread:1:89ABCDEF:2", "T08-aor t55 aor:0:0F0F0F0F",
    "T09-pages t55 page:0 page:1:q", "T10-reset t55 reset read:0:1:q", "T11-wr-rd t55 write:0:0:A5A5A5A5:1 read:0:1:q",
    "T12-wr-wr t55 write:0:0:00000000:7 write:0:0:FFFFFFFF:7", "T13-min t55min write:0:1:0F1E2D3C:6 --tim 8,8,16,48",
    "T14-min-q t55min pread:0:13579BDF:4 page:1:q --tim 8,8,16,48", "T15-max t55max write:1:0:F0E1D2C3:1 --tim 50,20,32,64",
    "T16-max-q t55max read:1:7 reset:q --tim 50,20,32,64", "T17-f100 t55f100 write:0:0:2468ACE0:2 --per 400",
    "T18-f149 t55f149 pwrite:0:0BADF00D:0:FEEDFACE:4 --per 268", "T19-gl t55 read:1:2"]}
FIX1 = {"em4305": 32, "t55xx": 28}   # rows per list at fix 1 (FINAL d2dcf4f71): list repair 2 appends behind them
MAXPOS = 5                       # the deepest place in a run that a mandatory row has (T20, T27, T28)
NOGAP = {"em4305": 300, "t55xx": 64}   # periods of field behind a command's last stop after which the third-party
#                                  decoders close it (their pd.py: nogap; PROFILE 1.5: SRD em L92, SRD t55 L96)
ORD = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}
PU_BENCH = ("the bench pushes the first command's words itself, PU + 40 periods after the start (PROFILE 1.5), and a "
            "program waits for its words: a wrong power-up constant in the program gives the right wave (the second "
            "blind round's real variants EV1 and TV1: verdict PASS with pu=462 and pu=424 where the constant was 157 "
            "and 119). The model chip of a PU point sends without waiting for its words, which no program on this bench "
            "does. What would show the constant: a bench that offers the first words before the power-up time has "
            "passed (at the start of the run), so that the program's own count is what delays the command")
SEARCH_DEPTH = 2                 # commands per row of the equivalence search (3 for the stale and queue places)
# the reductions: R1, R6, R7 take generated points (status 'reduced': uncovered, counted, witness printed); R3 to R5
# are products the places are not multiplied by; R6 also counts the cells of its joint product (cells()). Each with
# what the script computes to show the factors independent in the model, in shown(), and the chip it leaves open.
# R2 of fix 1 (the first field stop of a spaced command x em125s23) is closed: row E34 has that command.
RED = {
    "R1": ("pause behind a command x edge-timing plan (em125s23, t55min, t55max): shown at the nominal plan of the "
           "same carrier; the edge plan shows the behaviours at its largest pause only (main's ruling, size B)",
           "a plan variant may change the carrier period and the timing values only (PROFILE 1.6: 'variants that "
           "differ only in them'); the model's pause is pause(command, per) and takes none of the timing values",
           "a chip whose edge-timing plan keeps its own pause per command and has one wrong number other than the "
           "plan's largest"),
    "R3": ("content (every bit of every field, bit counts, runs of ones), the queue, stale values and what follows "
           "the last command x plan: one place per protocol, on whichever plan a row has it (the longest command's "
           "bit count is a place of every plan: nmax)",
           "the model's script of a row depends on the plan only through the period and the timing values: with "
           "those set equal, the scripts of a command under every plan are the same list",
           "a chip that sends a wrong bit, miscounts a run of ones or mishandles its queue in one plan only"),
    "R4": ("pause behind a command x the command before it x the command behind the pause x the command's place in "
           "the row (first, second, third): one place per plan and command, with whatever neighbours the row has",
           "the model's pause behind a command is one number per (plan, command): the same item in the script "
           "whatever stands before the command or behind the pause; the places stale/pause show one neighbour "
           "effect in each direction, on one plan",
           "a chip whose pause behind a command is right behind a first command and wrong behind a later one, or "
           "depends on the command that follows, in a combination no row has"),
    "R5": ("timing of a bit (E3-E5, T3, T4) x the command kind and the bit's position: one place per plan and "
           "context (the bit before it, first bit, last bit), at the first bit of a row that has the context",
           "the model's items of a bit depend on the bit, the bit before it and the plan's timing values only: the "
           "same list for the same bits in every command kind and position",
           "a chip that stretches one bit only at one position of one command kind (content at every position "
           "is shown by the bit places; a stretched bit there is not)"),
    "R6": ("first field stop / start gap x command kind x place in the run (1 to 5) x how the command arrived (first, "
           "queued, spaced): each factor alone is a place per plan (kind; place 2 to 5; first, queued, spaced); the "
           "joint cells are counted in 'The product R6' below, not generated as points",
           "the model's first field stop / start gap is the plan's one value for every command of a row, whatever "
           "its kind, its place in the run and the way it arrived",
           "a chip with a path of its own, and its own constant, for one command kind at one place in the run, in a "
           "cell no row has; and a chip whose constant is wrong from the third command on at em100 or from the fourth "
           "on at any EM4305 plan: no row under the cap has such a command (the witness rows are over it)"),
    "R7": ("a pause LONGER than its bound x the number of commands of the row. E6 and T5 are lower bounds: a longer "
           "pause is no fault for the tag. It is red only where it uses up what the bench's time line leaves: 100 "
           "periods per command, and the tail less the 300 (EM4305) or 64 (T55xx) periods of field after which the "
           "decoder closes the last command: column sig, and seq when the dump ends inside the last command",
           "the bench's time line grants 100 periods per command (PROFILE 1.5), so the room grows by 100 with every "
           "command and a chip late by less than 100 per pause is green on every row; the script judges the cases "
           "(the model chip starts a first or spaced command 50 periods before its planned start and a queued one "
           "100: the numbers are the model's, a real chip's own latency moves them by some tens of periods)",
           "a chip whose pause behind a Read Word at 149.25 kHz is the 125-kHz time (2,114 periods where 1,784: 330 "
           "late): red in sig on a row of two commands, green on E32, which has three"),
}


# ---------------------------------------------------------------- rows
def read_rows(proto, lines=None):
    """the parsed rows of a list, in order (lines: row lines instead of the file)"""
    if lines is None:
        lines = open(os.path.join(LISTS, LIST[proto])).read().splitlines()
    out = []
    for line in lines:
        t = line.split("#", 1)[0].strip()
        if t:
            r = SPEC[proto].parse_row(t)
            want = PLANS[proto].get(r["plan"])
            if want is None or (r["per"], tuple(r[n] for n in TIMN[proto])) != want:
                raise ValueError(f"row {r['key']}: plan {r['plan']} with --per {r['per']} and this timing is not a "
                                 f"plan of the contract ({sorted(PLANS[proto])})")
            if r["want"] != "pass":
                raise ValueError(f"row {r['key']}: a mandatory row expects PASS")
            out.append(r)
    return out


def cycles(proto, row):
    return du.FIRST_START_CYCLES + SPEC[proto].timeline(row)["run_end"] * row["per"]


def pk(proto, c, sp=None):
    """the command as the pause rule sees it (EM4305 Read Word by its last bit: E6's bullet)"""
    if proto == "em4305" and c["name"] == "read":
        return "read%d" % es.wire_bits(c)[-1]
    return c["name"]


PKINDS = {"em4305": ("login", "disable", "write", "read0", "read1", "protect"),
          "t55xx": ("write", "pwrite", "aor", "pread", "read", "page", "reset")}
SAMPLE = {"em4305": {"login": "login:12345678", "disable": "disable", "write": "write:3:DEADBEEF", "read0": "read:3",
                     "read1": "read:1", "protect": "protect:00007FFF"},
          "t55xx": {"write": "write:0:0:DEADBEEF:3", "pwrite": "pwrite:0:12345678:0:CAFEF00D:5", "aor": "aor:0:0F0F0F0F",
                    "pread": "pread:1:89ABCDEF:2", "read": "read:0:5", "page": "page:0", "reset": "reset"}}


def plan_row(proto, plan, cmds):
    """a row of the model on a plan; an EM4305 row the decoder cannot take (9 or more ones in a row) has --sig no"""
    per, tim = PLANS[proto][plan]
    line = f"k {plan} {cmds} --tim {','.join(str(x) for x in tim)} --per {per}"
    try:
        return SPEC[proto].parse_row(line)
    except ValueError:
        return SPEC[proto].parse_row(line + " --sig no")


def chain(proto, plan, n):
    """the shortest row of n commands on a plan among the queued chains of the short sample commands: the witness
    of a place in the run"""
    short = {"em4305": ("read1", "disable"), "t55xx": ("page", "reset")}[proto]
    cands = []
    for a in short:
        for b in short:
            cm = [SAMPLE[proto][a]] * (n - 1) + [SAMPLE[proto][b]]
            cands.append(plan_row(proto, plan, " ".join(c + (":q" if i else "") for i, c in enumerate(cm))))
    return min(cands, key=lambda r: cycles(proto, r))


def need(proto, plan, kind):
    per = PLANS[proto][plan][0]
    return SPEC[proto].pause(plan_row(proto, plan, SAMPLE[proto][kind])["cmds"][0], per)


def edge(proto, plan):
    return PLANS[proto][plan][1] != SPEC[proto].TIM_DEFAULT


def nominal(proto, plan):
    per = PLANS[proto][plan][0]
    return next(p for p, (q, t) in PLANS[proto].items() if q == per and t == SPEC[proto].TIM_DEFAULT)


def links(proto, row, kind=None, queued=True):
    """the indexes k of commands followed by a queued (or spaced) command, of one pause kind or of any"""
    c = row["cmds"]
    return [k for k in range(len(c) - 1) if c[k + 1]["q"] == queued and (kind is None or pk(proto, c[k]) == kind)]


def _ceil(a, b):
    return -(-a // b)


# ---------------------------------------------------------------- the places and the dictionary of wrong behaviours
def _narrow(n):
    return n - (1 << (n.bit_length() - 1))


def count_values(n, as_time=None):
    """the fixed dictionary of a counted value n (periods, or bits): [(behaviour, the wrong value, text)]"""
    d = [("-1", n - 1, "one less"), ("+1", n + 1, "one more"),
         ("narrow", _narrow(n), "the top bit of the count lost: a counter or field one bit narrower")]
    if as_time is not None and as_time != n:
        d.append(("time", as_time, "kept as the time it has at 125 kHz, in 8-us units, not as periods of this carrier"))
    return d


def points(proto):
    """every point (one behaviour of the dictionary at one place), in table order"""
    sp = SPEC[proto]
    em = proto == "em4305"
    out = []
    RP, RU, RF = ("E6", "E1", "E2") if em else ("T5", "T1", "T2")
    nom125 = next(p for p, (q, t) in PLANS[proto].items() if q == 320 and t == sp.TIM_DEFAULT)

    def add(rule, fam, place, plan, text, behs, red=None, depth=SEARCH_DEPTH, space=None, bench=None):
        for beh, btext, fn in behs:
            out.append({"rule": rule, "fam": fam, "place": place, "beh": beh, "id": f"{place}:{beh}",
                        "text": f"{text}: {btext}", "plan": plan, "red": red(beh) if callable(red) else red,
                        "limit": None, "depth": depth, "space": space, "bench": bench,
                        "fn": (lambda row, fn=fn, plan=plan: fn(row) if plan is None or row["plan"] == plan else None)})

    def counted(n, setter, as_time=None, unit="periods"):
        return [(b, f"{v} {unit} where {n} ({t})", (lambda row, v=v: setter(row, v))) for b, v, t in count_values(n, as_time)]

    def cut(bits, v):
        return bits[:v] if v <= len(bits) else bits + [0] * (v - len(bits))

    for plan, (per, tim) in PLANS[proto].items():
        T = per * du.CLK_NS
        khz = KHZ[per]
        big = max(need(proto, plan, k) for k in PKINDS[proto])
        # ---- the pause behind each command (E6 / T5)
        for kind in PKINDS[proto]:
            n = need(proto, plan, kind)

            def setter(row, v, kind=kind):
                ks = links(proto, row, kind)
                return {"pause": {k: v for k in ks}} if ks else None
            tv = _ceil(need(proto, nom125, kind) * 8000, T)
            add(RP, "pause", f"pause/{plan}/{kind}", plan, f"plan {plan}: the chip's own pause behind {kind}",
                counted(n, setter, tv), red=lambda b, n=n, tv=tv, e=edge(proto, plan): "R7" if b == "+1" or (
                    b == "time" and tv > n) else "R1" if e else None)
        if edge(proto, plan):
            def setter(row, v, big=big):
                ks = [k for k in links(proto, row) if sp.pause(row["cmds"][k], row["per"]) == big]
                return {"pause": {k: v for k in ks}} if ks else None
            add(RP, "pmax", f"pmax/{plan}", plan, f"plan {plan}: the largest pause the plan can be asked, behind any "
                f"command that has it", counted(big, setter), red=lambda b: "R7" if b == "+1" else None)
        # ---- the longest command's bit count (the plan's own field for it)
        nmax = max(len(sp.wire_bits(plan_row(proto, plan, SAMPLE[proto][k])["cmds"][0])) for k in PKINDS[proto])

        def setter(row, v, nmax=nmax):
            b = {k: cut(sp.wire_bits(c), v) for k, c in enumerate(row["cmds"]) if len(sp.wire_bits(c)) == nmax}
            return {"bits": b} if b else None
        add("1.6", "nmax", f"nmax/{plan}", plan, f"plan {plan}: the bit count of the longest command",
            counted(nmax, setter, unit="bits"))
        # ---- the power-up time, the carrier
        add(RU, "pu", f"pu/{plan}", plan, f"plan {plan}: the field on before the first command",
            counted(sp.pu(per), lambda row, v: {"pu": v}, _ceil(sp.pu(320) * 8000, T)), bench=PU_BENCH)
        add("C1", "c1", f"c1/{plan}", plan, f"plan {plan}: one half period of the carrier",
            [(f"{w}{d:+d}", f"one {w} time {d:+d} ns", (lambda row, w=w, d=d: {"half" if w == "high" else "lowhalf": (300, d)}))
             for w in ("high", "low") for d in (-27, 27)])
        if per != 320:
            d = 50 if per == 400 else -50
            add("C2", "c2", f"c2/{plan}", plan, f"plan {plan}: the carrier period",
                [(f"T{d:+d}", f"every period {T + d} ns: outside 100 to 150 kHz, each half period inside C1",
                  (lambda row, d=d, T=T: {"T": T + d}))])
        add("C3", "c3", f"c3/{plan}", plan, f"plan {plan}: the field at the start of a run",
            [("late", "it comes on only behind the first push", lambda row: {"late_on": True}),
             ("high0", "COIL is high at edge 0", lambda row: {"high0": True})])
        # ---- the first field stop / start gap, entered from each state
        first = "ffs" if em else "sgap"
        v0 = tim[0]
        for state in ("first", "queued", "spaced"):
            def setter(row, v, state=state, T=T):
                ks = [k for k, c in enumerate(row["cmds"]) if (state == "first") == (k == 0)
                      and (k == 0 or c["q"] == (state == "queued"))]
                return {"item": [((first, k), "off_ns", v * T) for k in ks]} if ks else None
            add(RF, "first", f"first/{plan}/{state}", plan, f"plan {plan}: the {'first field stop' if em else 'start gap'} "
                f"of a command {'behind power-up' if state == 'first' else 'behind a ' + state + ' pause'}",
                counted(v0, setter, (v0 * 8000 + T // 2) // T))
        # ---- the same by command kind and by place in the run (list repair 2, L1; the joint product: cells())
        fname = "first field stop" if em else "start gap"
        for kind in sp.CMDS:
            def setter(row, v, kind=kind, T=T):
                ks = [k for k, c in enumerate(row["cmds"]) if c["name"] == kind]
                return {"item": [((first, k), "off_ns", v * T) for k in ks]} if ks else None
            add(RF, "firstk", f"first/{plan}/kind/{kind}", plan, f"plan {plan}: the {fname} of a command {kind} (a path "
                f"of its own for that command, with its own constant)", counted(v0, setter, (v0 * 8000 + T // 2) // T),
                red="R6")
        for pos in range(2, MAXPOS + 1):
            def setter(row, v, pos=pos, T=T):
                return {"item": [((first, pos - 1), "off_ns", v * T)]} if len(row["cmds"]) >= pos else None
            add(RF, "firstp", f"first/{plan}/pos/{pos}", plan, f"plan {plan}: the {fname} of the {ORD[pos]} command of "
                f"a run", counted(v0, setter, (v0 * 8000 + T // 2) // T), red="R6", space=[chain(proto, plan, pos)])
        # ---- the timing of a bit, by context
        if em:
            for ctx, cname in (("z", "behind a 0 or the first field stop"), ("o", "behind a 1")):
                for n, lab, kind, rule in (("on0", "zon", "on", "E3"), ("stop", "zst", "off_ns", "E4")):
                    def setter(row, v, ctx=ctx, lab=lab, kind=kind, T=T):
                        for k, c in enumerate(row["cmds"]):
                            b = es.wire_bits(c)
                            for i, x in enumerate(b):
                                if x == 0 and ((i == 0 or b[i - 1] == 0) if ctx == "z" else (i > 0 and b[i - 1] == 1)):
                                    return {"item": [((lab, k, i), kind, v if kind == "on" else v * T)]}
                        return None
                    v0 = tim[TIMN[proto].index(n)]
                    add(rule, "zero", f"{lab}/{plan}/{ctx}", plan, f"plan {plan}: a 0 {cname}: its "
                        f"{'field-on part' if n == 'on0' else 'stop'}", counted(v0, setter, (v0 * 8000 + T // 2) // T))

            def setter(row, v):
                for k, c in enumerate(row["cmds"]):
                    b = es.wire_bits(c)
                    if 1 in b[:-1]:
                        return {"item": [(("one", k, b.index(1)), "on", v)]}
                return None
            add("E5", "one", f"one/{plan}", plan, f"plan {plan}: a 1 (the field on for it)",
                counted(es.ONE, setter, (es.ONE * 8000 + T // 2) // T))
        else:
            for ctx, cname in (("0", "behind a 0"), ("1", "behind a 1"), ("last", "behind the last bit")):
                def setter(row, v, ctx=ctx, T=T):
                    for k, c in enumerate(row["cmds"]):
                        b = ts.wire_bits(c)
                        for i, x in enumerate(b):
                            if (i == len(b) - 1) if ctx == "last" else (i < len(b) - 1 and str(x) == ctx):
                                return {"item": [(("wgap", k, i), "off_ns", v * T)]}
                    return None
                add("T4", "wgap", f"wgap/{plan}/{ctx}", plan, f"plan {plan}: a write gap {cname}",
                    counted(tim[1], setter, (tim[1] * 8000 + T // 2) // T))
            for bit in (0, 1):
                for ctx in ("first", "later"):
                    def setter(row, v, bit=bit, ctx=ctx):
                        for k, c in enumerate(row["cmds"]):
                            b = ts.wire_bits(c)
                            for i, x in enumerate(b):
                                if x == bit and (i == 0) == (ctx == "first"):
                                    return {"item": [(("bit", k, i), "on", v)]}
                        return None
                    v0 = tim[2 + bit]
                    add("T3", "dbit", f"dbit/{plan}/d{bit}/{ctx}", plan, f"plan {plan}: the field on for a {bit} as the "
                        f"{'first bit behind the start gap' if ctx == 'first' else 'bit behind a write gap'}",
                        counted(v0, setter, (v0 * 8000 + T // 2) // T))
    # ---- per protocol (R3): content, counts, runs, the queue, stale values, the last command, the host side
    RC = "E7" if em else "T6"
    for kind in sp.CMDS:
        fixed, n = _fixed(proto, kind)
        for i in range(n):
            behs = []
            for v in (0, 1):
                if i in fixed and fixed[i] != v:
                    continue

                def f(row, kind=kind, i=i, v=v):
                    for k, c in enumerate(row["cmds"]):
                        b = sp.wire_bits(c)
                        if c["name"] == kind and b[i] == v:
                            return {"bits": {k: b[:i] + [1 - v] + b[i + 1:]}}
                    return None
                behs.append((f"{v}->{1 - v}", f"sent as {1 - v} where it is {v}", f))
            add(RC, "bit", f"bit/{kind}/{i}", None, f"{kind}: bit {i} ({_bitname(proto, kind, i)})", behs)

        def setter(row, v, kind=kind):
            for k, c in enumerate(row["cmds"]):
                if c["name"] == kind:
                    return {"bits": {k: cut(sp.wire_bits(c), v)}}
            return None
        add(RC, "count", f"count/{kind}", None, f"{kind}: its bit count", counted(n, setter, unit="bits"))

        def f(row, kind=kind):
            for k, c in enumerate(row["cmds"]):
                if k and c["name"] == kind:
                    return {"bits": {k: sp.wire_bits(c)[:-1]}}
            return None
        add("1.5", "later", f"later/{kind}", None, f"{kind} as a command that is not the first of its run",
            [("-1", "its last bit is missing (first in a run, it is whole)", f)])
        add("1.4", "last", f"last/{kind}", None, f"behind a last command {kind}",
            [("stop", "one more stop", (lambda row, kind=kind: {"tail_stop": 14 * row["per"] * du.CLK_NS}
                                         if row["cmds"][-1]["name"] == kind else None)),
             ("off", "the field goes off", (lambda row, kind=kind: {"off_end": True}
                                            if row["cmds"][-1]["name"] == kind else None))])
    if em:
        for n in range(1, 17):
            def setter(row, v, n=n):
                for k, c in enumerate(row["cmds"]):
                    b = es.wire_bits(c)
                    for i in range(len(b) - n):
                        if all(b[i:i + n]) and b[i + n] == 0 and (i == 0 or b[i - 1] == 0):
                            return {"item": [(("one", k, i + n - 1), "on", v)]}
                return None
            add("E5", "run", f"run/{n}", None, f"a run of exactly {n} ones before a 0 ({32 * n + 18} periods of field): "
                f"its last 1", [(b, f"{v} periods where 32 ({t})", (lambda row, v=v, s=setter: s(row, v)))
                                for b, v, t in count_values(es.ONE)[:2]])

    def drop(sel):
        def f(row):
            c = row["cmds"]
            ks = [k for k in range(1, len(c)) if sel(c, k)]
            return {"drop_cmd": ks[0]} if ks else None
        return f
    for name, text, sel, depth in (
            ("queued", "a queued command (its words behind its predecessor's)", lambda c, k: c[k]["q"], 2),
            ("spaced", "a command whose words arrive while the chip idles behind a command", lambda c, k: not c[k]["q"], 2),
            ("depth2", "the second of two commands queued behind one", lambda c, k: k >= 2 and c[k]["q"] and c[k - 1]["q"], 3)):
        add("1.5", "queue", f"queue/{name}", None, text, [("drop", "not sent", drop(sel))], depth=depth)

    def stale_n(up):
        def f(row):
            for k in range(1, len(row["cmds"])):
                a, b = sp.wire_bits(row["cmds"][k - 1]), sp.wire_bits(row["cmds"][k])
                if up and len(b) > len(a):
                    return {"bits": {k: b[:len(a)]}}
                if not up and len(b) < len(a):
                    return {"bits": {k: b + a[len(b):]}}
            return None
        return f
    add("1.6", "stale", "stale/count", None, "the bit count of a command behind another: the stale count kept",
        [("smaller", "a command longer than the one before it is cut to that one's count", stale_n(True)),
         ("larger", "a command shorter than the one before it is sent with that one's count (the old bits behind "
          "its own)", stale_n(False))])

    def stale_p(up):
        def f(row):
            c = row["cmds"]
            for k in range(1, len(c) - 1):
                if c[k]["q"] and c[k + 1]["q"]:
                    a, b = sp.pause(c[k - 1], row["per"]), sp.pause(c[k], row["per"])
                    if (b > a) if up else (b < a):
                        return {"pause": {k: a}}
            return None
        return f
    add(RP, "stale", "stale/pause", None, "the pause behind a queued command that has a queued command before it: the "
        "stale pause kept", [("smaller", "the shorter pause of the command before it", stale_p(True)),
                             ("larger", "the longer pause of the command before it", stale_p(False))], depth=3)
    behs = []
    for name, op in (("or", lambda x, y: x | y), ("and", lambda x, y: x & y)):
        def f(row, op=op):
            for k in range(1, len(row["cmds"])):
                a, b = sp.wire_bits(row["cmds"][k - 1]), sp.wire_bits(row["cmds"][k])
                m = [op(x, y) for x, y in zip(b, a)] + b[len(a):]
                if m != b:
                    return {"bits": {k: m}}
            return None
        behs.append((name, f"{name.upper()}ed with the bits of the command before it", f))
    add("1.6", "stale", "stale/bits", None, "the bits of a command behind another", behs)
    for name, fault in (("uo_out_5", {"pad": "uo_out_5"}), ("uio_oe_3", {"pad": "uio_oe_3"}), ("rx-word", {"pops": [0x1234]}),
                        ("rx-avail", {"rx_avail": 1}), ("ILL", {"flags": 0x10}), ("OVERRUN", {"flags": 0x08}),
                        ("HIF_ERR", {"hif_err": 1})):
        add("1.1", "host", f"host/{name}", None, f"{name} (no input of a row divides this rule)",
            [("set", "set or moving during a run", (lambda row, fault=fault: dict(fault)))])
    # ---- what no row can express (not behaviours of the dictionary: stated, with the reason)
    lim = []
    for plan, (per, tim) in PLANS[proto].items():
        if edge(proto, plan):
            for q in (400, 268):
                lim.append(("2.6" if em else "3.6", f"{plan}@{q}", f"the timing of {plan} ({','.join(str(x) for x in tim)}) "
                            f"at {KHZ[q]}", "the contract has one plan name per timing variant (PROFILE 1.6) and names "
                            "none for an edge timing at a limit carrier: no chip can be asked for it"))
    lim += [("5",) + x for x in LIMITS[proto]]
    for rule, pid, text, why in lim:
        out.append({"rule": rule, "fam": "limit", "place": f"limit/{pid}", "beh": "-", "id": f"limit/{pid}:-", "text": text,
                    "plan": None, "red": None, "limit": why, "depth": 0, "fn": None, "space": None, "bench": None})
    return out


LIMITS = {"em4305": [
    ("ffs-on0", "a first field stop other than 55 periods, a zero's field-on part other than 18 (E2 above 55; E3's "
     "window 16 to under 32 at its ends)", "the profile fixes both values in every row (PROFILE 2.3: the only ones the "
     "data sheet gives); no plan name exists for another value"),
    ("raw", "the source of the parity (PROFILE 2.4): which parity bits the chip makes itself", "the profile makes src: raw "
     "optional (Q-D1-4); a mandatory row has the bits of 2.2 on the air whoever made them; the optional list "
     "lists/opt-raw-em4305.txt is not the gate"),
    ("words", "the number of TX FIFO words of a command (more than the FIFO holds; the 80-word limit)",
     "the plan's tx_format sets the word count, not the row (PROFILE 1.6)"),
    ("pads", "an input pad moving while the chip must ignore it (ui_in, uio_in, LISTEN)", "the row grammar drives no "
     "pad: the bench holds every input at 0 (PROFILE 1.1)"),
    ("push-time", "the first command's words arriving earlier or later than PU + 40 periods; a spaced command's "
     "words at another moment than 150 periods behind the pause", "the bench's time line is fixed (PROFILE 1.5); a row "
     "cannot move a push"),
], "t55xx": [
    ("mixed", "the four timing values at different ends of their windows in one row (a start gap of 8 with a "
     "write gap of 20)", "the contract's timing variants are nominal, all four minima, all four maxima (PROFILE 3.6); "
     "no plan name exists for a mix"),
    ("modes", "fast downlink, the reference-pulse protocols, test mode, a lone start gap", "outside the census row "
     "(PROFILE 3.1)"),
    ("words", "the number of TX FIFO words of a command", "the plan's tx_format sets the word count, not the row "
     "(PROFILE 1.6)"),
    ("pads", "an input pad moving while the chip must ignore it", "the row grammar drives no pad (PROFILE 1.1)"),
    ("push-time", "a push at another moment than the bench's time line gives", "the bench's time line is fixed "
     "(PROFILE 1.5)"),
]}


def _fixed(proto, kind):
    """({bit index: its one legal value}, bit count) of a command kind (PROFILE 2.2, 3.2)"""
    if proto == "em4305":
        cc, has_addr, has_data = es.CMDS[kind]
        fx = {0: 0, 1: cc[0], 2: cc[1], 3: cc[2], 4: sum(cc) & 1}
        n = 5
        if has_addr:
            fx.update({9: 0, 10: 0})
            n = 12
        if has_data:
            fx[n + 44] = 0
            if kind == "disable":
                fx.update({n + j: b for j, b in enumerate(es.data_bits(0xFFFFFFFF))})
            n += 45
        return fx, n
    lay = {"write": ({0: 1}, 38), "pwrite": ({0: 1}, 70), "aor": ({0: 1}, 34), "pread": ({0: 1, 34: 0}, 38),
           "read": ({0: 1, 2: 0}, 6), "page": ({0: 1}, 2), "reset": ({0: 0, 1: 0}, 2)}
    return lay[kind]


def _bitname(proto, kind, i):
    if proto == "em4305":
        return em_bus._bitname(_fixed(proto, kind)[1], i)
    if i == 0:
        return "opcode"
    if i == 1:
        return "page" if kind != "reset" else "opcode"
    i -= 2
    for f in ts.CMDS[kind][1:]:
        w = {"W": 32, "D": 32, "L": 1, "A": 3}[f]
        if kind in ("read", "pread") and f == "A":
            if i == 0:
                return "the 0 before the address"
            i -= 1
        if i < w:
            return {"W": f"password bit {31 - i}", "D": f"data bit {31 - i}", "L": "lock", "A": f"address bit {2 - i}"}[f]
        i -= w
    return "?"


# ---------------------------------------------------------------- evaluation
def bench_end(proto, row):
    """ns on the model's time axis: where the bench's dump of a row ends: the planned end of the run and end_after
    (4,000) clock cycles (PROFILE 1.5)"""
    return ((sy.S_R + du.FIRST_START_CYCLES) * du.CLK_NS + SPEC[proto].timeline(row)["run_end"] * row["per"] * du.CLK_NS
            + 4000 * du.CLK_NS)


def judge(proto, row, fault):
    """the judge's red columns on the model chip with a fault (None: the right chip). The model's dump grows with a
    late chip, the bench's does not: it ends at bench_end. A wrong chip whose last stop ends behind that moment is
    counted red in seq (the command is not complete in the bench's dump) and in sig; one whose last stop leaves
    NOGAP periods of field or less before that moment is counted red in sig (the third-party decoder closes a
    command only behind that much field: its texts end one command early; the offline test t_srd_late_chip runs the
    real decoders on these cases). sig only on a row that has the decoder (not --sig no). Apart from this the
    decoder is not modelled: its expected texts are handed in."""
    pw, res, plan = sy.synth(proto, row, fault)
    cols, _ = dj.judge(proto, pw, row, res, plan, dj.sig_expected(proto, row, pw))
    red = sorted(c for c, v in cols.items() if v[0] == "FAIL")
    if fault:
        T = row["per"] * du.CLK_NS
        cut = bench_end(proto, row)
        ch = pw.changes(mon.COIL)
        for i in range(len(ch) - 1, 1, -1):
            if ch[i][1] == 1 and ch[i][0] - ch[i - 1][0] > T:       # the end of the last stop
                late = ["seq", "sig"] if ch[i][0] > cut else ["sig"] if cut - ch[i][0] <= NOGAP[proto] * T else []
                red = sorted(set(red) | {c for c in late if c == "seq" or row["sig"]})
                break
    return red


_CACHE, _SPACE, _GOOD = {}, {}, {}


def space(proto, plan, depth):
    """the rows of the equivalence search on a plan: every sequence of up to depth commands, one sample command per
    kind, each later command queued or spaced"""
    key = (proto, plan, depth)
    if key not in _SPACE:
        cm = [SAMPLE[proto][k] for k in PKINDS[proto]]
        lines = list(cm) + [f"{a} {b}{q}" for a in cm for b in cm for q in (":q", "")]
        if depth > 2:
            lines += [f"{a} {b}{q} {c}{r}" for a in cm for b in cm for c in cm for q in (":q", "") for r in (":q", "")]
        _SPACE[key] = [plan_row(proto, plan, x) for x in lines]
    return _SPACE[key]


def search(proto, p):
    """the wrong chip of a point against the right chip on the rows of the search that reach the point:
    (rows judged, the first row on which the wrong chip is red where the right one is green, its red columns)"""
    nom = next(q for q, (per, t) in PLANS[proto].items() if per == 320 and t == SPEC[proto].TIM_DEFAULT)
    n = 0
    for r in p["space"] or space(proto, p["plan"] or nom, max(p["depth"], SEARCH_DEPTH)):
        fault = p["fn"](r)
        if fault is None:
            continue
        key = (proto, r["line"])
        if key not in _GOOD:
            _GOOD[key] = judge(proto, r, None)
        if _GOOD[key]:
            continue
        n += 1
        red = judge(proto, r, fault)
        if red:
            return n, r["line"].split(" ", 1)[1].replace(" --sig no", ""), red
    return n, None, []


def evaluate(proto, rows, with_search=True):
    """-> the points with status: 'row' (row = the first mandatory row that is red, cols its red columns), and
    without such a row 'equivalent' (searched = rows of the search judged, none red), 'reduced' (witness = a row of
    the search that is red; a listed reduction takes the point), 'OPEN', 'limit'; 'bench' (the point's model chip is
    no program this bench can be given; model = what the model chip did: status, row, columns); reach = mandatory
    rows that reach the point. with_search False: only 'row' or 'none'. Every mandatory row must itself be green."""
    key = (proto, tuple(r["line"] for r in rows), with_search)
    if key in _CACHE:
        return _CACHE[key]
    for r in rows:
        f = judge(proto, r, None)
        if f:
            raise ValueError(f"row {r['key']} is not green on the model: {f}")
    out = []
    for p in points(proto):
        q = dict(p, row=None, cols=[], reach=0, searched=0, witness=None, model=None)
        if p["limit"]:
            q["status"] = "limit"
        else:
            faults = [(r, p["fn"](r)) for r in rows]
            faults = [(r, f) for r, f in faults if f is not None]
            q["reach"] = len(faults)
            for r, f in faults:
                red = judge(proto, r, f)
                if red:
                    q.update(row=r["key"], cols=red, status="row")
                    break
            else:
                if not with_search:
                    q["status"] = "none"
                else:
                    q["searched"], q["witness"], q["cols"] = search(proto, p)
                    q["status"] = ("reduced" if p["red"] else "OPEN") if q["witness"] or not q["searched"] else "equivalent"
            if p["bench"]:
                q.update(model=(q["status"], q["row"], q["cols"]), status="bench", row=None, cols=[], witness=None)
        out.append(q)
    _CACHE[key] = out
    return out


_CELLS = {}


def cells(proto, rows):
    """the joint product behind R6, per plan: command kind x place in the run (1 to MAXPOS) x how the command arrived
    (place 1: first; later: queued or spaced) -> [(plan, kind, place, arrived, key, cols)]: key = the first
    mandatory row that has such a command and is red (cols) on the model chip whose first field stop / start gap
    is one period short and, as another chip, one period long, at that command only; None = no row has the cell"""
    key = (proto, tuple(r["line"] for r in rows))
    if key in _CELLS:
        return _CELLS[key]
    sp, first, out = SPEC[proto], "ffs" if proto == "em4305" else "sgap", []
    for plan, (per, tim) in PLANS[proto].items():
        T = per * du.CLK_NS
        for kind in sp.CMDS:
            for pos in range(1, MAXPOS + 1):
                for arrived in (("first",) if pos == 1 else ("queued", "spaced")):
                    hit = (None, [])
                    for r in rows:
                        c = r["cmds"]
                        if (r["plan"] == plan and len(c) >= pos and c[pos - 1]["name"] == kind
                                and (pos == 1 or c[pos - 1]["q"] == (arrived == "queued"))):
                            reds = [judge(proto, r, {"item": [((first, pos - 1), "off_ns", (tim[0] + d) * T)]}) for d in (-1, 1)]
                            if all(reds):
                                hit = (r["key"], sorted(set(reds[0]) & set(reds[1])))
                                break
                    out.append((plan, kind, pos, arrived) + hit)
    _CELLS[key] = out
    return out


def row_rules(proto, rows):
    """-> the rows that break a design rule of the lists: [(key, what)]"""
    sp, bad = SPEC[proto], []
    for r in rows:
        c = cycles(proto, r)
        if c > ROW_CAP:
            bad.append((r["key"], f"{c} cycles from START, cap {ROW_CAP}"))
        for k in links(proto, r):
            n = sp.pause(r["cmds"][k], r["per"]) + sp.length(r["cmds"][k + 1], r)
            if n > LINK_CAP:
                bad.append((r["key"], f"queued link {k}: pause + next command = {n} periods, cap {LINK_CAP}"))
    return bad


def totals(pts):
    t = {"points": len(pts), "places": len({p["place"] for p in pts}), "rules": len({p["rule"] for p in pts})}
    for s in ("row", "equivalent", "reduced", "limit", "bench", "OPEN", "none"):
        t[s] = sum(1 for p in pts if p["status"] == s)
    return t


def shown():
    """the computations behind the reductions: (reduction, statement, ok)"""
    out = []
    for proto, sp in SPEC.items():
        for plan in PLANS[proto]:
            if edge(proto, plan):
                nom = nominal(proto, plan)
                a = [need(proto, plan, k) for k in PKINDS[proto]]
                b = [need(proto, nom, k) for k in PKINDS[proto]]
                same = PLANS[proto][plan][0] == PLANS[proto][nom][0]
                diff = [n for n, x, y in zip(TIMN[proto], PLANS[proto][plan][1], PLANS[proto][nom][1]) if x != y]
                out.append(("R1", f"{plan} and {nom}: the same clock cycles per period ({PLANS[proto][plan][0]}); they "
                            f"differ in {', '.join(diff)}; the pause behind every command: {a} and {b}", same and a == b))
        ok, n = True, 0
        for kind in PKINDS[proto]:
            ref = None
            for plan in PLANS[proto]:
                r = plan_row(proto, plan, SAMPLE[proto][kind])
                r.update(dict(zip(TIMN[proto], sp.TIM_DEFAULT)), per=320, plan="x")
                s = [(it[0], it[1], it[2]) for it in sy.script(proto, r)[0]]
                ref = ref or s
                ok, n = ok and s == ref, n + 1
        out.append(("R3", f"{proto}: {n} scripts (every command kind under every plan, period and timing values set "
                    f"equal): the same list per kind", ok))
        plan = nominal(proto, list(PLANS[proto])[0])
        ok, n = True, 0
        for x in PKINDS[proto]:
            vals = set()
            for a in PKINDS[proto]:
                for b in PKINDS[proto]:
                    r = plan_row(proto, plan, f"{SAMPLE[proto][a]} {SAMPLE[proto][x]}:q {SAMPLE[proto][b]}:q")
                    vals.add(next(it[1] for it in sy.script(proto, r)[0] if it[2] == ("pause", 1)))
                    n += 1
            r = plan_row(proto, plan, f"{SAMPLE[proto][x]} {SAMPLE[proto][x]}:q")
            vals.add(next(it[1] for it in sy.script(proto, r)[0] if it[2] == ("pause", 0)))
            ok = ok and vals == {need(proto, plan, x)}
        out.append(("R4", f"{proto}: the pause item behind each command X in {n} scripts 'A X:q B:q' (every A, X, B) "
                    f"and in 'X X:q': one value per X", ok))
        ok, n = True, 0
        for x in PKINDS[proto]:
            r = plan_row(proto, plan, f"{SAMPLE[proto][x]} {SAMPLE[proto][x]}:q {SAMPLE[proto][x]}")
            its = sy.script(proto, r)[0]
            per_k = [[(it[0], it[1], (it[2][0],) + tuple(it[2][2:])) for it in its if len(it[2]) > 1 and it[2][1] == k
                      and it[2][0] != "pause"] for k in range(3)]
            ok, n = ok and per_k[0] == per_k[1] == per_k[2] and len(per_k[0]) > 0, n + 3
        out.append(("R5", f"{proto}: the items of each command as the first, a queued and a spaced command of a row "
                    f"({n} commands): the same list", ok))
    for proto, sp in SPEC.items():
        plan = nominal(proto, list(PLANS[proto])[0])
        first, vals, n = "ffs" if proto == "em4305" else "sgap", set(), 0
        for kind in PKINDS[proto]:
            c = SAMPLE[proto][kind]
            for line in (f"{c} {c}:q {c} {c}:q {c}", f"{c} {c} {c}:q {c} {c}:q"):
                its = [it[1] for it in sy.script(proto, plan_row(proto, plan, line))[0] if it[2][0] == first]
                vals.update(its)
                n += len(its)
        out.append(("R6", f"{proto}: the model's {'first field stop' if proto == 'em4305' else 'start gap'} of {n} "
                    f"commands (every kind at every place 1 to {MAXPOS}, queued and spaced), ns: {sorted(vals)}", len(vals) == 1))
    two, three = es.parse_row("k em149 read:3 read:5:q --per 268"), es.parse_row("k em149 read:8 read:12:q read:14:q --per 268")
    got = [judge("em4305", two, {"pause": {0: 2114}}), judge("em4305", two, {"pause": {0: 1884}}),
           judge("em4305", three, {"pause": {0: 2114}}), judge("em4305", three, {"pause": {0: 1884, 1: 1884}})]
    out.append(("R7", f"em149, the pause behind a Read Word (1,784): 330 late on a row of two commands: red in "
                f"{got[0]}; 100 late there: {got[1] or 'green'}; 330 late on a row of three: {got[2] or 'green'}; both "
                f"pauses of that row 100 late: {got[3] or 'green'}", got == [["sig"], [], [], []]))
    p5 = ts.parse_row("k t55f149 page:0 page:1:q page:0:q page:1:q page:0:q --per 268")
    got = [judge("t55xx", p5, {"pause": {k: 65 + 99 for k in range(4)}}), judge("t55xx", p5, {"pause": {0: 65 + 300}})]
    out.append(("R7", f"t55f149, the pause behind a page read (65): every pause of a row of five commands 99 late: "
                f"{got[0] or 'green'}; one pause 300 late there: {got[1] or 'green'} (five commands leave 500 periods "
                f"and the tail's 36)", got == [[], []]))
    return out


# ---------------------------------------------------------------- COVERAGE.md
FAULT_MODEL = (
    "**The fault model the lists are built for:** a chip that is the specification model except for ONE wrong "
    "behaviour of the dictionary at ONE place. Outside it, and not claimed: two or more wrong behaviours at once "
    "(one may hide another); a place of the model multiplied by a factor the table does not multiply it by (the "
    "reductions R3 to R5 below; R1, R6 and R7 with their uncovered points; the cells of R6's joint product that no "
    "row has); state the model does not have (anything a chip remembers across runs, the content of the tag, a "
    "queue deeper than the rows have: four queued commands behind the first, and the search goes to two); counts "
    "beyond the longest row (a pause above 2,292 periods, a command above 70 bits, a run above 2.03 million clock "
    "cycles: at EM4305 that is a third command at 100 kHz and a fourth at any carrier); values between the "
    "dictionary's (a count off by two is assumed red where off by one is); what this bench cannot be given (the "
    "program's power-up constant, below); and whatever a row cannot ask (the limits). The wrong chips here are "
    "generated from the same model the judge was written against: that every one is red on its row shows that the "
    "table agrees with itself, not how strong the judge is; the measure of strength is the blind testers' own "
    "cases, plans and wrong chips (STATUS.txt).")
STATES = (("the first FINAL (ddd0f5dd0)", "base"), ("fix 1 (d2dcf4f71)", "fix1"), ("now (list repair 2)", "now"))


def _wit(proto, witness):
    """(cycles of a witness row, over the cap?)"""
    try:
        r = SPEC[proto].parse_row("w " + witness)
    except ValueError:
        r = SPEC[proto].parse_row("w " + witness + " --sig no")
    c = cycles(proto, r)
    return f"{c:,}" + (" (this witness is over the row cap)" if c > ROW_CAP else "")


def render():
    L = ["# W11-JUDGE-D1 coverage of the mandatory lists by points of the specification model (fix 1, list repair 2)", "",
         "Written by `test/judges/td_d1/d1cover.py --write`; the offline tests fail when this file is stale or a "
         "point is OPEN. Do not edit.", "",
         "", "",
         "A **place** is one spot of the specification model (`d1_synth` with the spec modules) where a chip can be "
         "wrong on its own; every family of places is a loop over the model's tables. At each place the fixed "
         "**dictionary** of wrong behaviours is generated; a **point** is one behaviour at one place, and its wrong chip "
         "is the model chip with that behaviour there and nowhere else. Per point: the first mandatory row on which the "
         "whole judge is red and the red columns (`row`); without such a row the wrong chip is searched against the "
         f"right chip on every row of the model up to a bound (every sequence of up to {SEARCH_DEPTH} commands, 3 for "
         "the stale-pause and queue-depth places, one sample command per kind, each later command queued or spaced, on "
         "the point's plan; per-protocol places on the nominal 125-kHz plan; a place in the run: the shortest queued "
         "chain of that many commands): no row of the search red = `equivalent` (searched N rows); a row red = the "
         "point is **uncovered**: `reduced` if a listed reduction takes it (witness row printed), else `OPEN`. `limit` "
         "= no row of the grammar or the profile can ask for it (stated, not generated). `bench` = the point's model "
         "chip is no program this bench can be given (the power-up constant, below): counted apart, never as red. A "
         "plan name is a program of its own (PROFILE 1.6): bounds are taken per plan.", "",
         "**The end of the dump and column `sig`.** The model's dump grows with a late chip, the bench's ends 4,000 "
         "cycles behind the planned end of the run. A wrong chip whose last stop ends behind that moment is counted "
         f"red in `seq` and `sig`; one that leaves {NOGAP['em4305']} (EM4305) or {NOGAP['t55xx']} (T55xx) periods of "
         "field or less before it is counted red in `sig`: the third-party decoder closes a command only behind that "
         "much field (its `nogap`), so its texts end one command early (the offline test `t_srd_late_chip` runs the "
         "real decoders on such waves). On a row with `--sig no` there is no `sig`. Apart from this end rule the "
         "decoder is not modelled here (its expected texts are handed in): only spec-derived columns decide.", "",
         FAULT_MODEL, "",
         "The dictionary: a counted value n (periods, or bits): `-1`, `+1`, `narrow` (n less its top bit: a counter or "
         "field one bit narrower), `time` (kept as the time it has at 125 kHz, where the carrier is another); a bit: "
         "`0->1`, `1->0`; a stored value behind another: `smaller`, `larger` (the stale one kept), `or`, `and`; a "
         "command in the queue: `drop`; a carrier half period: `high-27`, `high+27`, `low-27`, `low+27` ns; the "
         "carrier period at a limit carrier: 50 ns outward; the start of a run: `late`, `high0`; behind the last "
         "command: `stop`, `off`; a host-side signal: `set`.", "", "## Totals", "",
         "The same table (the places and points as they are now) against the list as it was at each FINAL.", "",
         "| Protocol | List | Rows | Rules | Places | Points | With a row (red) | Equivalent (search) | Uncovered: reduced "
         "(R1, R6, R7) | Uncovered: OPEN | Not showable on this bench (PU constant) | Cannot be expressed (limit) |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    ev = {}
    for proto in SPEC:
        rows = read_rows(proto)
        ev[proto] = {"now": evaluate(proto, rows), "fix1": evaluate(proto, rows[:FIX1[proto]]),
                     "base": evaluate(proto, read_rows(proto, BASE[proto]))}
        for name, k in STATES:
            a = totals(ev[proto][k])
            nr = {"now": len(rows), "fix1": FIX1[proto], "base": len(BASE[proto])}[k]
            L.append(f"| {proto} | {name} | {nr} | {a['rules']} | {a['places']} | {a['points']} | {a['row']} | "
                     f"{a['equivalent']} | {a['reduced']} | {a['OPEN']} | {a['bench']} | {a['limit']} |")
    L += ["", "The first FINAL = the 19 rows per list of commit ddd0f5dd0 (the list `BASE` of the script), fix 1 = the "
          "first 32 and 28 rows (both pinned by digests in the offline tests). OPEN at an earlier list: uncovered there "
          "and taken by no reduction; the rows added since took them. COVERAGE.md as it was at fix 1 had 697 and 792 "
          "points: it counted the power-up points as red or equivalent, had no place for the first field stop by "
          "command kind and by place in the run, and judged no late chip against the decoder's end (the second blind "
          "round's L2, L1, L3). Rules = the rules of PROFILE.md the places are cut from (C1-C3, E1-E7, T1-T6, and "
          "sections 1.1, 1.4, 1.5, 1.6, 2.6 / 3.6, 5 where a place has no numbered rule).", "",
          "## The power-up constant: not showable on this bench", "",
          f"The points `pu/<plan>:*` are generated like every counted value, and their model chip (the field on for "
          f"another time before the first command) is judged: the result is printed in the tables as what the MODEL "
          f"chip does. It is not counted as red, because {PU_BENCH}.", "",
          "## Reductions (attack these first)", "",
          "R1, R6 and R7 take generated points: those are uncovered and listed below with a witness row. R3 to R5 are "
          "products the places are not multiplied by. R2 of fix 1 (the first field stop of a spaced command x "
          "em125s23) is closed by row E34.", "",
          "| # | What is reduced | Why the factors are independent in the model | The chip it leaves open |", "|---|---|---|---|"]
    for k, (what, why, chip) in RED.items():
        L.append(f"| {k} | {what} | {why} | {chip} |")
    L += ["", "Computed by the script (each must hold, or the offline tests fail):", ""]
    for k, text, ok in shown():
        L.append(f"- {k}: {text}: {'holds' if ok else 'DOES NOT HOLD'}")
    L += ["", "## The product R6: first field stop / start gap x command kind x place in the run x how it arrived", "",
          f"A cell = one plan, one command kind, one place in the run (1 to {MAXPOS}), and for a later place whether the "
          "command was queued or spaced. A cell has a row when a mandatory row has such a command and is red on the two "
          "model chips whose first field stop / start gap is one period short, and one period long, at that command "
          "only. Cells without a row are the reduction's count: a chip that is wrong in such a cell alone passes every "
          "mandatory row. Each factor alone is a place of the tables below (`first/<plan>/first|queued|spaced`, "
          "`first/<plan>/kind/<kind>`, `first/<plan>/pos/<n>`).", "",
          "| Protocol | Cells | With a row at fix 1 | With a row now | Without a row (the count of R6's joint product) |",
          "|---|---|---|---|---|"]
    cl = {}
    for proto in SPEC:
        rows = read_rows(proto)
        cl[proto] = (cells(proto, rows), cells(proto, rows[:FIX1[proto]]))
        a, b = cl[proto]
        L.append(f"| {proto} | {len(a)} | {sum(1 for c in b if c[4])} | {sum(1 for c in a if c[4])} | "
                 f"{sum(1 for c in a if not c[4])} |")
    L += ["", "The cells with a row (place and arrival: `1`, `2q` = second, queued, `3s` = third, spaced; then the row):", "",
          "| Protocol | Plan | Kind | Cells with a row | Without |", "|---|---|---|---|---|"]
    for proto in SPEC:
        for plan in PLANS[proto]:
            for kind in SPEC[proto].CMDS:
                mine = [c for c in cl[proto][0] if c[0] == plan and c[1] == kind]
                has = [f"{c[2]}{'' if c[2] == 1 else c[3][0]} {c[4]}" for c in mine if c[4]]
                L.append(f"| {proto} | {plan} | {kind} | {', '.join(has) or '-'} | {sum(1 for c in mine if not c[4])} |")
    L += ["", "## Uncovered points (wrong chips that pass every mandatory row; counted in the totals)", "",
          "A witness is the first row of the search that is red, not the shortest such row: for an R1 point a shorter "
          "row under the cap exists (another command behind the pause); for an R6 point the witness is the shortest "
          "queued chain of that many commands, and where it is over the cap no row under the cap has such a command.", "",
          "| Protocol | Point | The wrong chip | Reduction | Witness: a row of the model on which it is red | Red | "
          "Cycles of the witness |", "|---|---|---|---|---|---|---|"]
    for proto in SPEC:
        for p in ev[proto]["now"]:
            if p["status"] in ("reduced", "OPEN"):
                L.append(f"| {proto} | {p['id']} | {p['text']} | {p['red'] or 'OPEN'} | "
                         f"{'`' + p['witness'] + '`' if p['witness'] else 'no row reaches it'} | {','.join(p['cols'])} | "
                         f"{_wit(proto, p['witness']) if p['witness'] else '-'} |")
    L += ["", "## Rows", "", f"Design rules, checked by the offline tests: a row is at most {ROW_CAP:,} clock cycles "
          f"from START (the judge's memory grows with the dump); a queued link's pause plus the next command's length "
          f"is at most {LINK_CAP:,} periods (the bench offers a command's words for 4,000 periods: no row leans on how "
          f"many words a plan needs per command).", "", "| Protocol | List | Rows | Cycles | Longest row |",
          "|---|---|---|---|---|"]
    new = []
    for proto in SPEC:
        rows = read_rows(proto)
        cy = [cycles(proto, r) for r in rows]
        for name, n in (("the first FINAL", len(BASE[proto])), ("fix 1", FIX1[proto]), ("now", len(rows))):
            big = max(range(n), key=lambda i: cy[i])
            L.append(f"| {proto} | {name} | {n} | {sum(cy[:n]):,} | {rows[big]['key']} {cy[big]:,} |")
        new += [(proto, r, c, i >= FIX1[proto]) for i, (r, c) in enumerate(zip(rows, cy)) if i >= len(BASE[proto])]
    L += ["", "Cycles = clock cycles from START to the end of the run (2,000 + the run's periods x cycles per "
          "period). The rows behind the first 19 and the points they are the first red row of (the rows of fix 1 "
          "first, then those of list repair 2):", "",
          "| Row | Since | Line | Cycles | Periods | Points it is the first row of |", "|---|---|---|---|---|---|"]
    for proto, r, c, late in new:
        mine = [p["id"] for p in ev[proto]["now"] if p["row"] == r["key"]]
        bits = sum(1 for x in mine if x.startswith("bit/"))
        rest = [x for x in mine if not x.startswith("bit/")]
        L.append(f"| {r['key']} | {'repair 2' if late else 'fix 1'} | `{r['line']}` | {c:,} | "
                 f"{SPEC[proto].timeline(r)['run_end']:,} | {', '.join(rest)}"
                 f"{(' and ' if rest else '') + str(bits) + ' bit points' if bits else ''} |")
    for proto in SPEC:
        now, f1, old = ev[proto]["now"], ev[proto]["fix1"], ev[proto]["base"]
        L += ["", f"## {proto}: the points", "",
              "| Rule | Point (place:behaviour) | The chip that is wrong there only | Result | Red | Rows that reach it | "
              "At the first FINAL | At fix 1 |", "|---|---|---|---|---|---|---|---|"]
        for p, q1, q0 in zip(now, f1, old):
            if p["fam"] != "bit":
                L.append(_line(p, q1, q0))
        L += ["", f"### {proto}: every bit of every field, both ways (rule {'E7' if proto == 'em4305' else 'T6'}; "
              "the chip sends the other value at that bit of that command)", "",
              "| Command | Bits (index: name) | Points | With a row | Rows that are the first row of a point | At the first "
              "FINAL: points without a row |", "|---|---|---|---|---|---|"]
        for kind in SPEC[proto].CMDS:
            mine = [(p, q) for p, q in zip(now, old) if p["fam"] == "bit" and p["place"].split("/")[1] == kind]
            n = _fixed(proto, kind)[1]
            firsts = sorted({p["row"] for p, _ in mine if p["row"]})
            was = [p["id"].split("/", 2)[2] for p, q in mine if q["status"] != "row"]
            opn = [p["id"] for p, _ in mine if p["status"] != "row"]
            L.append(f"| {kind} | 0..{n - 1} ({_bitname(proto, kind, 0)} .. {_bitname(proto, kind, n - 1)}) | {len(mine)} | "
                     f"{sum(1 for p, _ in mine if p['row'])}{' NOT: ' + ' '.join(opn) if opn else ''} | {' '.join(firsts)} | "
                     f"{len(was)}{': ' + ' '.join(was) if was else ''} |")
    return "\n".join(L) + "\n"


def _line(p, q1, q0):
    if p["status"] == "bench":
        st, row, cols = p["model"]
        res = ("NOT SHOWABLE on this bench (the power-up constant, above); the model chip: "
               + (f"red on {row}" if st == "row" else st))
    else:
        cols = p["cols"]
        res = {"row": p["row"], "equivalent": f"equivalent (searched {p['searched']} rows)", "limit": f"limit: {p['limit']}",
               "reduced": f"UNCOVERED, reduced {p['red']}", "OPEN": "UNCOVERED, OPEN"}[p["status"]]

    def was(q):
        if p["status"] == "limit":
            return "-"
        if q["status"] == "bench":
            return q["model"][1] or "-"
        return q["row"] if q["status"] == "row" else "-" if q["status"] == "equivalent" else "no row"
    return (f"| {p['rule']} | {p['id']} | {p['text']} | {res} | {','.join(cols) or '-'} | "
            f"{p['reach'] if p['fn'] else '-'} | {was(q0)} | {was(q1)} |")


def main(argv):
    if "--write" in argv:
        text = render()
        with open(OUT, "w") as f:
            f.write(text)
        print(f"written {os.path.relpath(OUT, REPO)}")
    elif "--check" in argv:
        if open(OUT).read() != render():
            print("COVERAGE.md is stale: run d1cover.py --write")
            return 1
    bad = 0
    for proto in SPEC:
        pts = evaluate(proto, read_rows(proto))
        t = totals(pts)
        c = cells(proto, read_rows(proto))
        print(f"D1COVER {proto} rules={t['rules']} places={t['places']} points={t['points']} row={t['row']} "
              f"equivalent={t['equivalent']} uncovered_reduced={t['reduced']} bench={t['bench']} limit={t['limit']} "
              f"open={t['OPEN']} r6_cells={len(c)} r6_cells_with_row={sum(1 for x in c if x[4])}")
        for p in pts:
            if p["status"] in ("OPEN", "reduced"):
                print(f"  {p['status'].upper()} {p['id']}: {p['text']} (reach {p['reach']}, searched {p['searched']}, "
                      f"witness {p['witness']}, red {','.join(p['cols'])})")
        bad += t["OPEN"]
    for k, text, ok in shown():
        if not ok:
            print(f"  REDUCTION {k} does not hold: {text}")
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
