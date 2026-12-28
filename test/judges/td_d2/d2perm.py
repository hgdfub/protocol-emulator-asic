#!/usr/bin/env python3
"""W11-JUDGE-D2 drive permission (docs/plans/w11/judge-d2/PROFILE.md r3 §1.3; COVERAGE.md part 1): one check for
both protocols. A protocol's specification module (sd_spec.PERM, iec_spec.PERM) holds a table: for every phase of an
exchange (each stretch of time between two protocol events, the time before the chip's first action and the time
after the end included) and every line the chip can drive, what the chip may do on that line for the WHOLE phase.
The judge cuts the run into phases (Marks) and check() looks at every change of every line inside every phase; a
phase that the table does not have, a line without an entry and a run that the phases do not cover from time 0 to
its end are errors of the judge (PermError), never "allowed".

A line is given as a 0/1 change list of the thing the entry speaks of ("the chip pulls the line", "the chip does
not drive CLK", "the CMD line is low"): 1 = active. Entry types (the whole phase [t0, t1): a change exactly at t0
is the state the phase starts with, a change exactly at t1 belongs to the next phase):
  P   active throughout (must pull)
  R   never active (must not pull)
  U   at most one change, and that a change to active (released, then pulled and held)
  U!  as U, and active up to the end of the phase (a release exactly at t1 is in time)
  F   a state that is active BEFORE the phase begins (left from the phase before) may go on and may end once;
      nothing else: no change to active, and no active state that begins at t0 (correction 2: a pull that begins
      at a phase's first instant is a pull of that phase, not one left from the phase before)
  F!  as F, and inactive when the phase ends (a release exactly at t1 is in time)
  F<  (correction 2) as F, and the state left must have ended BEFORE the phase ends: inactive just before t1 (a
      release exactly at t1 is late: the event that ends the phase is the chip acting on what the line was to
      tell it)
  A   allowed and not judged by this check: the sources are silent, or a named rule judges the line in this phase
      over the whole interval in another check (the entry says which)
  G   only in a table: "P while the byte's ATN group is open, R otherwise"; the judge resolves it per phase
  F<U! (correction 2, 2026-12-23; it replaces correction 1's FU!) where the line is active just before t0 and at
      t0 (a state left from the phase before), that state MUST end, once, inside the phase; from then on, and
      where nothing is left: at most one change, to active, and active when the phase ends (a change to active
      exactly at t1 is in time). FU! let the state left go on as the phase's own.
An entry is (type, column, text): the judge column a violation is reported in, and the rule that forbids it (for A:
why it is not judged).

Correction 1 (the review of what a phase inherits): a phase that begins at an event of the peer can begin at any
instant of the phase before it, while the chip still holds what that phase allowed. Every phase therefore says
what begins it ("start": (kinds, text); kinds from START) and, for every line, what the chip may still be
finishing when the phase begins and whether the entry allows it ("review": {line: (verdict, text)}; verdict
"holds" or "corrected"). check_review() checks that the table has them; inherits() is the rule for two entries
that follow each other across an event of the peer.

Correction 2 (what the table is derived from, PROFILE §1.3 D1 to D5): every entry also says by which event the
state present at the phase's first instant must have ended, or why it may last ("ends": {line: (kind, text,
what correction 2 changed or "")}; kinds from ENDS). Standard library only."""
TYPES = ("P", "R", "U", "U!", "F", "F!", "F<", "A", "G", "F<U!")
ENDS = {"demanded": "it is the state the rule demands for the whole phase",
        "before": "it must have ended before the event that ends the phase (at that very instant is late)",
        "instant": "it must have ended by the instant that ends the phase, that instant included",
        "later": "it may last through the phase; the entry of the phase after gives its end",
        "open": "not judged by this check"}
START = {"chip": "an edge of the chip itself", "peer": "an event of the peer",
         "time": "an instant counted from an edge of the chip (the chip knows it beforehand)",
         "bench": "time 0", "any": "the last event the walk found"}
WORDS = {"P": "must be {on} throughout", "R": "must not be {on}", "U": "may become {on} once, then stays {on}",
         "U!": "becomes {on} at most once, stays {on}, and is {on} when the phase ends",
         "F": "a {on} state left from the phase before may become {off} once, then stays {off}; no {on} state "
              "begins here",
         "F!": "a {on} state left from the phase before becomes {off} at most once, stays {off}, and is {off} when "
               "the phase ends; no {on} state begins here",
         "F<": "a {on} state left from the phase before becomes {off} once BEFORE the phase ends, then stays {off}; "
               "no {on} state begins here",
         "A": "not judged by this check", "G": "{on} throughout under ATN, never {on} without ATN",
         "F<U!": "a {on} state left from the phase before must end; then it becomes {on} at most once, stays {on}, "
                 "and is {on} when the phase ends (becoming {on} exactly at the end is in time)"}
# what an entry can leave to the phase after it, where that phase begins at an instant the chip does not choose:
# "1" active, "0" inactive, "1p" active and the chip may still end it once, "0p" inactive and the chip may still
# make it active once; and which of these an entry accepts at its start
_LEAVES = {"P": ("1",), "R": ("0",), "U": ("0p", "1"), "U!": ("0p", "1"), "F": ("1p", "0"), "F!": ("1p", "0"),
           "F<": ("1p", "0"), "F<U!": ("1p", "0p", "1"), "A": ("1p", "0p", "1", "0")}
_ACCEPTS = {"1": ("P", "U", "U!", "F", "F!", "F<", "A", "F<U!"), "0": ("R", "U", "U!", "F", "F!", "F<", "A", "F<U!"),
            "1p": ("F", "F!", "F<", "A", "F<U!"), "0p": ("U", "U!", "A", "F<U!")}


def inherits(prev, nxt):
    """True if an entry of type `nxt` allows everything an entry of type `prev` can leave unfinished when the
    phase is cut at an arbitrary instant (G resolved by the caller)"""
    return all(nxt in _ACCEPTS[s] for s in _LEAVES[prev])


def check_review(table, lines):
    """the reviews of corrections 1 and 2 -> complaints (empty = every phase says what begins it, and every line
    has its statement and verdict, and says how the state present at the first instant ends)"""
    out = []
    for name, ph in table.items():
        st = ph.get("start")
        if not (isinstance(st, tuple) and len(st) == 2 and isinstance(st[0], tuple) and st[0]
                and all(k in START for k in st[0]) and isinstance(st[1], str) and st[1].strip()):
            out.append(f"phase {name!r}: needs start ((kinds), text)")
        rv = ph.get("review")
        for ln in lines:
            e = rv.get(ln) if isinstance(rv, dict) else None
            if not (isinstance(e, tuple) and len(e) == 2 and e[0] in ("holds", "corrected")
                    and isinstance(e[1], str) and e[1].strip()):
                out.append(f"phase {name!r}, line {ln!r}: no review (verdict, text)")
            e = ph["ends"].get(ln) if isinstance(ph.get("ends"), dict) else None
            if not (isinstance(e, tuple) and len(e) == 3 and e[0] in ENDS and isinstance(e[1], str) and e[1].strip()
                    and isinstance(e[2], str)):
                out.append(f"phase {name!r}, line {ln!r}: no ends (kind, text, change)")
    return out


class PermError(Exception):
    """an error of the judge's own phase list or table (never a finding about the chip)"""


class Marks:
    """the phases of one run, in order: mark(t, name) starts phase `name` at t (ns); a mark earlier than the one
    before it starts where that one starts (the earlier phase is then empty: nothing is judged twice)"""

    def __init__(self):
        self.m = []

    def mark(self, t, name, **kw):
        if self.m and t < self.m[-1][0]:
            t = self.m[-1][0]
        self.m.append((t, name, kw))

    def last(self):
        return self.m[-1][0] if self.m else 0

    def phases(self, end):
        """-> [(t0, t1, name, kw)] covering [0, end]"""
        out = []
        for i, (t, name, kw) in enumerate(self.m):
            t1 = self.m[i + 1][0] if i + 1 < len(self.m) else end
            out.append((min(t, end), min(t1, end), name, kw))
        return out


def check_table(table, lines):
    """the table itself -> complaints (empty = every phase has an entry for every line, each of a known type, each
    with its column and its text)"""
    out = []
    for name, ph in table.items():
        if not (isinstance(ph, dict) and ph.get("from") and ph.get("to") and isinstance(ph.get("lines"), dict)):
            out.append(f"phase {name!r}: needs from, to, lines")
            continue
        for ln in lines:
            e = ph["lines"].get(ln)
            if not (isinstance(e, tuple) and len(e) == 3 and e[0] in TYPES and isinstance(e[2], str) and e[2].strip()):
                out.append(f"phase {name!r}, line {ln!r}: no entry (type, column, text)")
            elif (e[0] == "A") != (e[1] is None):
                out.append(f"phase {name!r}, line {ln!r}: a judged entry needs a column, an A entry has none")
        for ln in ph["lines"]:
            if ln not in lines:
                out.append(f"phase {name!r}: unknown line {ln!r}")
    return out


def tiles(phases, end):
    if not phases:
        raise PermError("no phase at all")
    if phases[0][0] != 0 or phases[-1][1] != end:
        raise PermError(f"the phases cover {phases[0][0]} to {phases[-1][1]} ns, the run is 0 to {end} ns")
    for a, b in zip(phases, phases[1:]):
        if a[1] != b[0] or a[0] > a[1]:
            raise PermError(f"phase {a[2]!r} ends at {a[1]} ns, phase {b[2]!r} starts at {b[0]} ns")


def _before(ch, t0):
    """the value just before t0 (0 where the list has no change earlier than t0)"""
    v = 0
    for t, x in ch:
        if t >= t0:
            break
        v = x
    return v


def _seg(ch, t0, t1):
    """(value at t0 with the changes at t0 applied, [(t, v)] changes with t0 < t < t1)"""
    v0, inside = ch[0][1], []
    for t, v in ch:
        if t <= t0:
            v0 = v
        elif t < t1:
            inside.append((t, v))
        else:
            break
    return v0, inside


def check(waves, end, phases, table, names, words=None):
    """waves {line: change list, 1 = active}; phases from Marks.phases(end); names {line: text for a finding};
    words {line: (active word, inactive word)} (default pulled / released)
    -> {column: [findings]}; raises PermError on a hole in the phases or the table"""
    tiles(phases, end)
    out = {}
    for t0, t1, name, kw in phases:
        if name not in table:
            raise PermError(f"phase {name!r} is not in the table")
        if t1 <= t0:
            continue
        for ln, ch in waves.items():
            e = table[name]["lines"].get(ln)
            if e is None:
                raise PermError(f"phase {name!r} has no entry for line {ln!r}")
            typ, col, why = e
            if typ == "G":
                typ = "P" if kw.get("atn") else "R"
            if typ == "A":
                continue
            v0, inside = _seg(ch, t0, t1)
            on, off = (words or {}).get(ln, ("pulled", "released"))
            bad = None
            if typ == "P":
                if not v0:
                    bad = (t0, f"is {off} at {t0} ns")
                elif inside:
                    bad = (inside[0][0], f"is {off} at {inside[0][0]} ns")
            elif typ == "R":
                if v0:
                    bad = (t0, f"is {on} at {t0} ns")
                elif inside:
                    bad = (inside[0][0], f"is {on} at {inside[0][0]} ns")
            elif typ == "F<U!":
                seq = inside
                left = bool(v0 and _before(ch, t0))
                if left and seq and seq[0][1] == 0:
                    seq, v0, left = seq[1:], 0, False            # the state left from the phase before ends, once
                if left:
                    bad = (t1, f"is still {on} from the phase before when the phase ends (that state must end "
                               f"before the line becomes {on} for this phase)")
                elif seq and seq[0][1] != 1:
                    bad = (seq[0][0], f"is {off} at {seq[0][0]} ns (it may only become {on} here)")
                elif len(seq) > 1:
                    bad = (seq[1][0], f"is {off} again at {seq[1][0]} ns")
                elif (seq[-1][1] if seq else v0) != 1 and _seg(ch, t1, t1)[0] != 1:
                    bad = (t1, f"is still {off} when the phase ends")
            else:
                want = 1 if typ[0] == "U" else 0
                if not want and v0 and not _before(ch, t0):
                    bad = (t0, f"becomes {on} at {t0} ns, the first instant of the phase (a {on} state that begins "
                               f"there is a state of this phase, not one left from the phase before)")
                elif inside and inside[0][1] != want:
                    bad = (inside[0][0], f"is {off if want else on} at {inside[0][0]} ns (it may only become "
                                         f"{on if want else off} here)")
                elif len(inside) > 1:
                    bad = (inside[1][0], f"is {off if want else on} again at {inside[1][0]} ns")
                elif typ == "U!" and (inside[-1][1] if inside else v0) != 1:
                    bad = (t1, f"is still {off} when the phase ends")
                elif typ == "F!" and (inside[-1][1] if inside else v0) != 0 and _seg(ch, t1, t1)[0] != 0:
                    bad = (t1, f"is still {on} when the phase ends")
                elif typ == "F<" and (inside[-1][1] if inside else v0) != 0:
                    bad = (t1, f"is still {on} when the phase ends at {t1} ns (it had to become {off} before that)")
            if bad:
                out.setdefault(col, []).append(
                    f"drive permission: {names[ln]} {bad[1]}, in phase {name!r} ({t0} to {t1} ns): "
                    f"{WORDS[typ].format(on=on, off=off)} ({why})")
    return out


def markdown(table, lines, heads, words=None):
    """the table as Markdown rows (COVERAGE.md)"""
    out = ["| Phase | From | To | " + " | ".join(heads[ln] for ln in lines) + " |",
           "|---|---|---|" + "---|" * len(lines)]
    for name, ph in table.items():
        cells = []
        for ln in lines:
            typ, col, why = ph["lines"][ln]
            on, off = (words or {}).get(ln, ("pulled", "released"))
            cells.append(f"**{typ}** {WORDS[typ].format(on=on, off=off)}" + (f" [{col}]" if col else "") + f": {why}")
        out.append(f"| `{name}` | {ph['from']} | {ph['to']} | " + " | ".join(cells) + " |")
    return out


def review_markdown(table, lines, heads, words=None):
    """the reviews of corrections 1 and 2 as Markdown rows: one row per entry"""
    out = ["| Phase | Line | Entry | The phase begins at | What the chip may still be finishing; does the entry "
           "allow it | Verdict (correction 1) | The state present at the first instant: by which event it must have "
           "ended, or why it may last | Correction 2 |", "|---|---|---|---|---|---|---|---|"]
    for name, ph in table.items():
        kinds, how = ph["start"]
        for ln in lines:
            verdict, why = ph["review"][ln]
            kind, ends, c2 = ph["ends"][ln]
            out.append(f"| `{name}` | {heads[ln]} | **{ph['lines'][ln][0]}** | "
                       f"{'; '.join(START[k] for k in kinds)}: {how} | {why} | "
                       f"{'**corrected**' if verdict == 'corrected' else 'holds'} | {ENDS[kind]}: {ends} | "
                       f"{'**' + c2 + '**' if c2 else 'unchanged'} |")
    return out


def counts(table, lines):
    """{type: number of entries}"""
    n = {}
    for ph in table.values():
        for ln in lines:
            n[ph["lines"][ln][0]] = n.get(ph["lines"][ln][0], 0) + 1
    return n
