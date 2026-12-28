#!/usr/bin/env python3
"""W11-JUDGE-D3: writes docs/plans/w11/judge-d3/COVERAGE.md from the specification models and the enumeration
(d3enum): part 1 the drive-permission tables, part 2 every cell of points x wrong behaviours with its outcome,
counted cell by cell (PROFILE §4.2), part 3 the structure of the rows, part 4 the crossings of two dimensions
(PROFILE §8). Usage: d3cover.py --write | --check (exit 1 when the file is stale)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d3am_spec  # noqa: E402
import d3enum  # noqa: E402
import d3swim_judge  # noqa: E402
import d3swim_spec  # noqa: E402

OUT = os.path.join(d3enum.REPO, "docs", "plans", "w11", "judge-d3", "COVERAGE.md")
TITLE = {"swim": "SWIM device", "am230x": "AM2302 sensor"}


def counts(cells):
    n = {"cross": len({(c[0], c[3]) for c in cells}), "devices": 0, "red": 0, "equivalent": 0, "limit": 0,
         "uncovered": 0, "none": 0}
    for c in cells:
        if c[4] is not None:
            n["devices"] += 1
        n[c[5]] += 1
    return n


BLIND1 = """**The first blind round (2026-12-23) found nine wrong programs that the table before this one did not have**
(PROFILE §7: SE1-SE6, AE1-AE3; the lists of that day, S01-S27 and M01-M12, let all nine through). Why the table did
not have them: its points were the rules, each as one place, and each cell held one wrong device that was wrong
everywhere at once (one 1/0 threshold for every low, one reset detector for every bit position, a deaf time that
loses the edge altogether, one way for an exchange to end). The nine programs are each wrong at one place of a
rule only: one bit position, one end of a window, one kind of low, one context of a start signal, one ending and
one kind of step after it, or only after a long enough idle time. A cell counted as covered as soon as its coarse
device was red; the table had no place to ask the finer question, and where the row grammar could not put the
deciding input on the wire (an arbitration delay over 100 ns, a reset of 8,500 ns inside a frame, a reset in the
place of a header) the search for a difference called the device equivalent. Since then the models split those
rules by place (the points listed under "added after the first blind round"), the reference devices have a knob
per place, and two structural tables (part 3) hold every pair of consecutive steps and every context of a start
signal to a row. The counts below say how many of the wrong devices no row of the old lists turned red."""


BLIND2 = """**The second blind round (2026-12-24) found nothing in the checks, and nine of its 23 wrong programs passed
the lists of that day** (S01-S37, M01-M15; PROFILE §8: sv01, sv03, sv05, sv06, av01, av02, av03, av04, av08). Why
the tables of parts 2 and 3 did not have them: after the first round the places of a rule were taken one dimension
at a time. The peer's timing ends (the shortest 0, the shortest and the longest bit period, the shortest lead, the
ends of the arbitration window) each had a row, and so had each kind of exchange (a plain frame, an arbitration, a
cancel by a header, a reset at the threshold); but the ends met only plain writes and reads. The sensor's start
lengths were the ends only (50 and 400 us, 800 us, 20 ms), and a long idle line came only before a valid start.
Each of the nine programs is wrong where two of these meet: a header of 1,200 ns that wins an arbitration or
cancels a read, a reset of 8,500 ns 300 ns after a synchronisation frame, a bit period of 3,000 ns, a start of
400 us after a long idle line, a start of 200 us or of 3.3 ms, a valid start 300 us after a start of 50 us. Part 4
crosses those dimensions pair by pair, with a wrong device in every cell and, next to it, the first row that has
the cell by its text; it counts the cells that no row of the lists of that day had, names the rows added for
them, and lists the crossings that are not taken."""


def new_counts(p, cells):
    """the points added after the first blind round: (points, cells of the cross product, wrong devices, of them red
    on no row of the list as it was before); and the same last count over every wrong device"""
    new = set(d3enum.new_points(p))
    mine = [c for c in cells if c[0] in new]
    late = [c for c in cells if c[4] is not None and c[6].endswith("(new row)")]
    return (len(new), len({(c[0], c[3]) for c in mine}), sum(1 for c in mine if c[4] is not None),
            sum(1 for c in late if c[0] in new), len(late))


def _cell(c):
    """one cell of a crossing table"""
    if c["na"]:
        return "-"
    out = []
    for _, kind, txt in c["devices"]:
        if kind == "red":
            out.append(txt.replace(" (new row)", " **(new)**"))
        else:
            out.append("**not taken**" if kind == "not-taken" else "**uncovered**")
    if c["has_struct"]:
        if c["struct"] is None:
            out.append("in no row" if all(k == "not-taken" for _, k, _ in c["devices"]) else "**in no row**")
        else:
            out.append(f"in {c['struct']}" + ("" if c["old_struct"] else " **(new)**"))
    return "; ".join(out)


def _count_line(n, rows):
    return (f"Cells: {n['cells']}, of them {n['na']} that the grammar does not have; {n['devices']} wrong devices. "
            f"Uncovered before any new row (no row of the lists of r4 has the cell by its text, or none turns its "
            f"wrong device red): {n['uncovered_before']} of the {n['live']} cells. Taken by the new rows ({rows}): "
            f"{n['taken']}. Declared as not taken: {n['not_taken']}. Left uncovered: "
            f"{n['uncovered'] + n['uncovered_old']}.")


def part4(cross=None):
    cross = cross or {p: d3enum.crossing(p) for p in ("swim", "am230x")}
    sw, am = cross["swim"], cross["am230x"]
    by = {(c["table"], c["row"], c["col"]): c for c in sw + am}
    o = ["## Part 4: the crossings (added after the second blind round; PROFILE §8)", "",
         "A cell gives, for each of its wrong devices, the first mandatory row that is red and its red columns, then",
         "the first row that has the cell by its text (\"in ...\"). **(new)**: no row of the lists as they were",
         "before the second blind round (S01-S37, M01-M15) does. \"-\": the grammar has no such cell (reasons under",
         "the table). **not taken**: a declared limit (PROFILE §5, §8.4).", "",
         "### SWIM table 1: the moment at which the debug host opens x what it opens with", "",
         _count_line(d3enum.crossing_counts(sw), "S38-S41") + " The counts take tables 1 and 2 together.", "",
         "The moments and the earliest instant the rows put an opening at:", ""]
    for m, what, when, _ in d3enum.MOMENTS:
        o.append(f"- `{m}`: {what}; {when}.")
    o += ["", "The openings and the wrong device of each column:", ""]
    dev = {c: next(l for l, _ in d[4]) for c, d in ((x[2], x) for x in d3enum.crossing_devices("swim")
                                                    if x[0] == "moment x opening" and x[1] == "cmd-end")}
    arb = {x[2]: x[4][0][0] for x in d3enum.crossing_devices("swim") if x[1] == "arb1"}
    for name, what in d3enum.OPENINGS:
        o.append(f"- `{name}`: {what}. Wrong device (at `cmd-end`; the times follow the moment's earliest instant): "
                 f"{dev[name]}." + (f" At an arbitration: {arb[name]}." if name == "h1200" else ""))
    o += ["", "| Moment | " + " | ".join(f"`{n}`" for n, _ in d3enum.OPENINGS) + " |",
          "|---|" + "---|" * len(d3enum.OPENINGS)]
    for m, _, _, _ in d3enum.MOMENTS:
        o.append(f"| `{m}` | " + " | ".join(_cell(by[("moment x opening", m, n)]) for n, _ in d3enum.OPENINGS) + " |")
    o += ["", "\"-\": " + "; ".join(sorted({f"`{m}`: {why}" for (m, _), why in d3enum.X1_NA.items()})) + ".", "",
          "### SWIM table 2: the debug host's longest wait inside a frame (per=3000 t1=150: 2,850 ns from the rise "
          "of a 1 to the next fall) x the place where the chip waits", "",
          "Wrong device of every cell: drops the frame when that element begins more than 2,700 ns after the rise",
          "before it. The places after a 0 are not cells: the next fall comes at most 1,500 ns after its rise.", "",
          "| The chip waits for | Outcome |", "|---|---|"]
    for c in sw:
        if c["table"] == "longest wait x place":
            o.append(f"| {c['col']} | {_cell(c)} |")
    o += ["", "### AM2302: what came before a start signal x the length of the start", "",
          _count_line(d3enum.crossing_counts(am), "M16-M21"), "",
          "Wrong device of a cell with a short start: a start of that length (0 to 100, 100 to 300, 300 to 600 us) is",
          "answered there; of a cell with a valid start: a start of that length (600 to 900, 1,500 to 2,000, 3,000",
          "to 3,600, 6,300 to 6,900 us, over 16 ms) is not answered there. Second device of the cells `800 us` after",
          "a short start or an answer: not looking for 350 us (150 us after an answer) after it, start threshold",
          "780 us. Third device of the cell 200 us after 200 us: the lows of short starts under 300 us add up.", "",
          "| Before the start | " + " | ".join(t for _, t, _, _ in d3enum.CLASSES) + " |",
          "|---|" + "---|" * len(d3enum.CLASSES)]
    for b, what in d3enum.BEFORE:
        o.append(f"| {what} | " + " | ".join(_cell(by[("before x start length", b, c)])
                                             for c, _, _, _ in d3enum.CLASSES) + " |")
    o += ["", "Not taken: " + "; ".join(sorted({v[len("not taken: "):] for v in d3enum.AM_NOT_TAKEN.values()})) + "."]
    return o


def text(data=None, cross=None):
    data = data or {p: d3enum.enumerate_proto(p) for p in ("swim", "am230x")}
    o = ["# W11-JUDGE-D3 coverage (written by test/judges/td_d3/d3cover.py --write; do not edit by hand)", "",
         "Source: the specification models `d3swim_spec`, `d3am_spec`, the reference devices `d3swim_ref`, `d3am_ref` with one",
         "knob each, the mandatory lists `lists/swim.txt` and `lists/am230x.txt`, all offline (no chip, no firmware,",
         "sigrok not run: the red columns named are `seq`, `tim`, `drv`, `rx`). PROFILE §4.1 is the fault model,",
         "§4.2 the method.", "", BLIND1, "", BLIND2, "", "## Part 1: drive permission", "",
         "### SWIM (PROFILE §2.5; `d3swim_spec.PHASES`, kinds of pull from `d3swim_judge.ALLOW`)", "",
         "| Phase | From, to | The chip may | Kinds of pull the judge accepts | Rule |", "|---|---|---|---|---|"]
    for name, span, may, rule in d3swim_spec.PHASES:
        o.append(f"| `{name}` | {span} | {may} | {', '.join(d3swim_judge.ALLOW[name]) or 'none'} | {rule} |")
    o += ["", "Kinds: `sync` a synchronisation frame; `ack` an acknowledge bit; `hdr` the header of a data frame",
          "(in `host-frame` and `reset` only as an arbitration header: at most T1, begun no later than 250 ns after",
          "the debug host's fall, and no earlier than W9 lets a data frame begin: `tim`); `bit` a later bit of a data",
          "frame. Every other pull is red in `drv`.", "",
          "### AM2302 (PROFILE §3.4; `d3am_spec.PHASES`)", "", "| Phase | From, to | The chip may | Rule |",
          "|---|---|---|---|"]
    for name, span, may, rule in d3am_spec.PHASES:
        o.append(f"| `{name}` | {span} | {may} | {rule} |")
    o += ["", "## Part 2: points x wrong behaviours", "",
          f"Dictionary of wrong behaviours: {', '.join(d3enum.BEH_TEXT[b] for b in d3enum.BEHAVIOURS)}. A cell with a",
          "wrong device gives the first mandatory row that is red and its red columns; a cell without one says why",
          f"(\"limit:\" marks a known limit of PROFILE §5). Equivalence search: {d3enum.RANDOM_N} random rows of seed",
          f"`{d3enum.RANDOM_SEED}` per protocol (`d3randrows.py`). \"(new row)\" after an outcome: no row of the list as it",
          "was before the first blind round (S01-S27, M01-M12) turns that device red; the row named is one added since.",
          "The rows added after the second blind round (S38-S41, M16-M21) come after them in the lists, so that an",
          "outcome of this part names one of them only where no earlier row is red.", ""]
    for p in ("swim", "am230x"):
        cells = data[p]
        n = counts(cells)
        o += [f"### {TITLE[p]}", "",
              f"Totals: {n['cross']} cells of the cross product; {n['devices']} wrong devices built; red on a mandatory "
              f"row {n['red']}; equivalent {n['equivalent']}; limit {n['limit']}; uncovered {n['uncovered']}; cells "
              f"without a wrong device {n['none']}.", ""]
        npts, ncross, ndev, nlate, late = new_counts(p, cells)
        o += [f"Added after the first blind round: {npts} points ({', '.join(d3enum.new_points(p))}), {ncross} cells of "
              f"the cross product, {ndev} wrong devices. Red on no row of the old list (uncovered before any new row): "
              f"{nlate} of these {ndev}, and {late} of all {n['devices']} wrong devices.", "",
              "| Point | Rule | Wrong behaviour | Wrong device | Outcome |", "|---|---|---|---|---|"]
        for point, rule, what, beh, label, kind, txt in cells:
            if label is None:
                o.append(f"| {point}: {what} | {rule} | {d3enum.BEH_TEXT[beh]} | - | "
                         f"{'limit' if kind == 'limit' else 'no wrong device'}: {txt.replace('limit: ', '')} |")
            else:
                o.append(f"| {point}: {what} | {rule} | {d3enum.BEH_TEXT[beh]} | {label} | "
                         f"{'**' + kind + '**' if kind != 'red' else 'red'} {txt} |")
        o.append("")
    o += ["## Part 3: structure of the rows", "",
          "### SWIM: every pair (how a step left the exchange, the kind of the next step)", "",
          "Endings: `d3swim_spec.ENDS` (an idle step between two steps does not break the pair). The first mandatory",
          "row that has the pair; \"-\" where the grammar has no such pair (PROFILE §2.9), with the reason.", "",
          "| After | `srst` | `r` | `w` | `rst` |", "|---|---|---|---|---|"]
    pt = d3enum.pair_table()
    for e in d3swim_spec.ENDS:
        row = [next((key or "**no row**") if legal else "- (after an arbitration the next step is a command)"
                    for e2, n2, key, legal in pt if (e2, n2) == (e, n)) for n in d3swim_spec.NEXT]
        o.append(f"| {e}: {next(p[2] for p in d3swim_spec.POINTS if p[0] == 'after-' + e)[len('the next step after '):]} | "
                 + " | ".join(row) + " |")
    o += ["", "### AM2302: every context of a start signal", "",
          "For each context: the row with a start of 400 us (too short) and the row with a start of 800 us (the",
          "shortest valid one), each with the shortest idle line before it, and the longest idle line before a start.",
          "", "| Context | Start of 400 us | Start of 800 us | Longest idle line before a start |", "|---|---|---|---|"]
    names = {"first": "the first start of a run", "answer": "a start after an answer",
             "short": "a start after a start that was too short"}
    for ctx, best in d3enum.context_table():
        def cell(n, unit):
            return f"{best[n][1]} ({best[n][0]:,} us {unit})" if n in best else "**no row**"
        o.append(f"| {names[ctx]} | {cell('short400', 'after what came before')} | "
                 f"{cell('s800', 'after what came before')} | {cell('idle', 'of idle line')} |")
    o += [""] + part4(cross)
    o.append("")
    return "\n".join(o)


def main(argv):
    if argv not in (["--write"], ["--check"]):
        print(__doc__)
        return 2
    t = text()
    if argv == ["--write"]:
        with open(OUT, "w") as f:
            f.write(t)
        print(f"wrote COVERAGE.md ({len(t.splitlines())} lines)")
        return 0
    old = open(OUT).read() if os.path.exists(OUT) else ""
    print("COVERAGE.md is current" if old == t else "COVERAGE.md is STALE: run d3cover.py --write")
    return 0 if old == t else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
