#!/usr/bin/env python3
"""W11-JUDGE-D2: writes docs/plans/w11/judge-d2/COVERAGE.md from the specification model (sd_spec, iec_spec), the
reference masters and the judges. Nothing in that file is written by hand: change the model, run this script.
  part 1  the drive-permission tables (sd_spec.PERM, iec_spec.PERM) and, per phase, the mandatory rows that visit it
  part 1b the review of correction 1 (2026-12-23): for every entry of both tables what begins its phase, what the
          chip may still be finishing at that instant, whether the entry allows it, and the verdict
  part 2  the enumeration of the points at which a chip can err (d2enum.py), with the row and column that is red on
          the model chip wrong at that point only
usage: d2cover.py            print the file's text
       d2cover.py --write    write COVERAGE.md
       d2cover.py --check    exit 1 if COVERAGE.md is not what this script prints
Standard library only; local runs through tools/hostguard/hostguard.sh python3 -I -B."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "test", "judges"), os.path.join(REPO, "test", "host")]
import d2perm as dp  # noqa: E402
import iec_judge as cj  # noqa: E402
import iec_spec as cs  # noqa: E402
import iec_synth as csy  # noqa: E402
import sd_judge as sj  # noqa: E402
import sd_spec as ss  # noqa: E402
import sd_synth as ssy  # noqa: E402

PKG_DOC = os.path.join(REPO, "docs", "plans", "w11", "judge-d2")
OUT = os.path.join(PKG_DOC, "COVERAGE.md")
PROTO = {"sd": (ss, sj, ssy, "SD card host"), "iec": (cs, cj, csy, "Commodore serial bus controller")}


def rows(name, spec):
    out = []
    for line in open(os.path.join(PKG_DOC, "lists", name)):
        t = line.split("#", 1)[0].strip()
        if t:
            out.append(spec.parse_row(t))
    return out


def visits(proto):
    """{phase: [row keys]} over the mandatory rows, then the optional rows (key in brackets), with the reference
    master as the chip; and the number of rows that are green"""
    spec, mod, syn, _ = PROTO[proto]
    seen = {p: [] for p in spec.PERM}
    n_main = len(rows(f"{proto}.txt", spec))
    for lst, fmt in ((f"{proto}.txt", "{}"), (f"{proto}-opt.txt", "({})")):
        for row in rows(lst, spec):
            pw, res, plan, _ = syn.run(row)
            cols, info = mod.judge(pw, row, res, plan, None)
            if any(v[0] == "FAIL" for v in cols.values()):
                raise RuntimeError(f"{row['key']}: not green with the reference master: {cols}")
            for name in sorted({p[2] for p in info["phases"] if p[1] > p[0]}):
                seen[name].append(fmt.format(row["key"].split("-")[0]))
    for name, keys in seen.items():
        main = [k for k in keys if not k.startswith("(")]
        if len(main) == n_main:
            seen[name] = [f"every mandatory row ({n_main})"] + keys[n_main:]
    return seen


def part1():
    out = ["## Part 1: drive permission",
           "",
           "For every line the chip can drive and every phase of an exchange: what the chip may do on the line for "
           "the whole phase. One check (`d2perm.check`) runs over every phase of every run and every change of "
           "every line; a phase that is not in the table, a line without an entry and a run that its phases do "
           "not cover from time 0 to its end stop the judge with an error (column `rc`), they are never \"allowed\".",
           "",
           "Entry types (a phase is the interval [from, to): a change exactly at its start is the state it starts "
           "with, a change exactly at its end belongs to the next phase):",
           ""]
    for t in dp.TYPES:
        out.append(f"- **{t}**: {dp.WORDS[t].format(on='pulled', off='released')}"
                   + (" (for U!, F!: a release exactly at the end of the phase is in time)" if t == "U!" else ""))
    out += ["",
            "The column in brackets is the judge column a violation is reported in. An entry \"by construction\" "
            "cannot fail (the event that ends the phase is that line's next change); it is listed so that no line of "
            "any phase is without an entry. An **A** entry is not judged by this check and says why: the sources "
            "are silent, or a named rule judges every change of the line in that phase in another check. A phase "
            "that the end of the run cuts short ends there.",
            ""]
    for proto in ("sd", "iec"):
        spec, _, _, title = PROTO[proto]
        bad = dp.check_table(spec.PERM, spec.PERM_LINES)
        if bad:
            raise RuntimeError(f"{proto}: {bad}")
        words = getattr(spec, "PERM_WORDS", None)
        n = dp.counts(spec.PERM, spec.PERM_LINES)
        judged = sum(v for k, v in n.items() if k != "A")
        out += [f"### {title}", ""]
        if proto == "sd":
            out += ["The three columns: the chip's drive of CLK (an entry speaks of \"not driven\"), the chip's drive "
                    "of CMD, and the level of the CMD line. DAT0 (`uio[2]`), `uio[3..7]` and `uo_out[0..6]`: one "
                    "entry for the whole run, **R** must not be driven [drv] (N4, §1): `d2util.quiet_findings`, any "
                    "time from edge 0 to the end of the run.", ""]
        else:
            out += ["The three columns: the chip's pull (`uio_oe` = 1 with `uio_out` = 0) of each line. Driving a "
                    "line high (`uio_oe` = 1 with `uio_out` = 1): **R** for the whole run [drv] (X1). `uio[0..3]`, "
                    "`uio[7]` and `uo_out[0..6]`: **R** must not be driven for the whole run [drv] (§1): "
                    "`d2util.quiet_findings`.", ""]
        out += dp.markdown(spec.PERM, spec.PERM_LINES, spec.PERM_HEADS, words)
        seen = visits(proto)
        out += ["",
                f"{len(spec.PERM)} phases x {len(spec.PERM_LINES)} lines = {len(spec.PERM) * len(spec.PERM_LINES)} "
                f"entries: {judged} judged (" + ", ".join(f"{n[k]} {k}" for k in dp.TYPES if k in n and k != "A")
                + f"), {n.get('A', 0)} not judged (A).",
                "",
                "Rows that visit each phase with the reference master as the chip (optional rows in brackets):",
                ""]
        for name in spec.PERM:
            out.append(f"- `{name}`: " + (", ".join(seen[name]) if seen[name] else
                                          "no row (reached only by a chip that departs from the reference master; "
                                          "the offline tests reach it)"))
        out.append("")
    return out


def part1b():
    out = ["## Part 1b: what a phase inherits (correction 1 of the tables, 2026-12-23)",
           "",
           "A phase that begins at an event of the peer can begin at any instant of the phase before it: the chip "
           "may still hold what that phase allowed (the end of a bit, a pull it is entitled to release). The r3 "
           "table had one entry that forbade such a release: the frozen serial-bus firmware was red on C07-fastdev, "
           "whose device accepts a byte 1 ns after the CLK pull that ends bit 7. Every entry of both tables was "
           "looked at for this form: what begins its phase, what the chip may still be finishing at that instant, "
           "and whether the entry allows it. Where a rule gives the instant (in time or as the order of two edges "
           "of the chip) the entry stands on the rule; where no rule gives a time the entry is worded so that it "
           "needs none. No tolerance is used anywhere.",
           ""]
    total = changed = 0
    peers, c2 = [], []
    for proto in ("iec", "sd"):
        spec, _, _, title = PROTO[proto]
        bad = dp.check_review(spec.PERM, spec.PERM_LINES)
        if bad:
            raise RuntimeError(f"{proto}: {bad}")
        n = len(spec.PERM) * len(spec.PERM_LINES)
        corr = [(p, ln) for p, e in spec.PERM.items() for ln in spec.PERM_LINES if e["review"][ln][0] == "corrected"]
        peer = [p for p, e in spec.PERM.items() if "peer" in e["start"][0]]
        peers += [f"`{p}` ({title})" for p in peer]
        total, changed = total + n, changed + len(corr)
        c2 += [e["ends"][ln][2] for e in spec.PERM.values() for ln in spec.PERM_LINES]
        out += [f"### {title}", "",
                f"{n} entries looked at; phases that begin at an event of the peer: "
                + (", ".join(f"`{p}`" for p in peer) or "none") + "; entries corrected: "
                + (", ".join(f"`{p}` / {spec.PERM_HEADS[ln]}" for p, ln in corr) or "none") + ".", ""]
        out += dp.review_markdown(spec.PERM, spec.PERM_LINES, spec.PERM_HEADS)
        out.append("")
    out += [f"Both tables: entries looked at: {total}; corrected: {changed}. Phases that begin at an event of the "
            f"peer: {', '.join(peers)}. The offline test `t_c1_every_phase_says_what_begins_it_and_the_runs_agree` "
            "holds the column \"the phase begins at\" against the reference runs of every row of the four lists (a "
            "phase that began at an edge of the device without the table saying so would fail it), and "
            "`t_c1_what_a_phase_inherits_at_a_peer_event_is_allowed` holds every pair of entries that meet at an "
            "event of the peer against `d2perm.inherits`.",
            "",
            "Correction 2 (2026-12-23; the second blind round's CHECK-1): the last two columns. Correction 1 asked "
            "what a phase may inherit; it did not ask when what is inherited must be over, and the entries that let "
            "a pull left from the phase before \"end once\" let it stay for the whole phase, and took a pull that "
            "begins at a phase's first instant for one that was left. The table is now derived (PROFILE §1.3, D1 to "
            "D5), and for every entry the column says, with the rule, by which event the state present at the "
            "phase's first instant must have ended, or why it may last: "
            + "; ".join(f"*{v}*" for v in dp.ENDS.values()) + ". No time is used that no source gives.",
            "",
            f"Correction 2: entries with another type: {len([x for x in c2 if '->' in x])}; entries whose type was "
            f"tightened: {len([x for x in c2 if 'tightened' in x])}; unchanged: {len([x for x in c2 if not x])}. "
            "(Tightened: under F and F! only a state that is on BEFORE the phase begins is left from the phase "
            "before; one that begins at the phase's first instant is a state of this phase, which these types "
            "forbid.) The offline tests `t_c2_*` hold the types, the entries and this column.",
            ""]
    return out


def text():
    out = ["# W11-JUDGE-D2 coverage (written by `test/judges/td_d2/d2cover.py`; do not edit by hand)",
           "",
           "Contract: `PROFILE.md` r3. This file is the output of a script over the specification model; the "
           "offline test `t_r3_coverage_file_is_current` fails when it is not what the script prints.",
           ""]
    out += part1()
    out += part1b()
    try:
        import d2enum
    except ImportError:
        d2enum = None
    if d2enum is not None:
        out += d2enum.part2()
    return "\n".join(out).rstrip("\n") + "\n"


def main(argv):
    t = text()
    if "--write" in argv:
        with open(OUT, "w") as f:
            f.write(t)
        print(f"wrote {os.path.relpath(OUT, REPO)}: {len(t.splitlines())} lines")
        return 0
    if "--check" in argv:
        cur = open(OUT).read() if os.path.exists(OUT) else ""
        print("COVERAGE.md is current" if cur == t else "COVERAGE.md is NOT what d2cover.py prints")
        return 0 if cur == t else 1
    sys.stdout.write(t)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
