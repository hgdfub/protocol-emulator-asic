#!/usr/bin/env python3
"""W11-JUDGE-D1 random held-out rows (docs/plans/w11/sv/MAIN-DECISIONS.md, addendum 2026-12-23 (6); PROFILE.md
section 6): draw legal rows of the row grammar from a seed, as a list file the bench runs like lists/em4305.txt and
lists/t55xx.txt. No firmware was read; the seed is fixed by main after this package's FINAL, and main runs the rows.

usage: randrows.py --proto em4305|t55xx --seed HEX --n N [--max-cycles M] [--draw 1|2] [--out FILE]
  --seed        hex digits (any length); the output is a function of proto, seed, n, max-cycles and draw only
  --max-cycles  the longest row, clock cycles from START to the end of the run (default and upper limit: draw 2
                2,050,000 = the lists' own cap, d1cover.ROW_CAP; draw 1 2,000,000)
  --draw        2 (default; list repair 2) or 1 (the draw of fix 1: an old seed gives its old rows, byte for byte)

Draw 2 (the second blind round found that draw 1 cannot give more than three commands, runs of 13 or more ones, or
the chip's own pause behind the long commands at the slow plans: a draw over the cap was drawn again as a whole):
  the plan; 1 to 5 commands (weights 4, 5, 3, 2, 2); each later command queued or spaced (3, 1); the command kind;
  addresses, pages and lock bits over their range; every 32-bit word either uniform (weight 2), sparse (0 to 3 bits
  set: weight 1) or dense (0 to 3 bits clear: weight 1; EM4305: runs of ones up to the longest the format has).
  A row over --max-cycles or with a queued link over 3,600 periods is SHORTENED FROM ITS END and not drawn again:
  the last command that is not yet the protocol's shortest kind (EM4305 Read Word, T55xx page read) becomes one,
  with a drawn address or page; when all later commands are that kind, the last command is dropped; a single
  command that does not fit is drawn again. So a long command keeps its place and the chip's own pause behind it.
  (EM4305: no row of four commands fits under the cap at any plan, and none of three at em100.)

Draw 1, what is drawn (uniformly unless said), all inside what the contract's plan names allow:
  the plan (EM4305: em125, em125s23, em100, em149; T55xx: t55, t55min, t55max, t55f100, t55f149), which fixes the
  carrier and the timing values; 1, 2 or 3 commands (weights 3, 4, 2); each later command queued or spaced
  (weights 3, 1); the command kind; every address, page, lock bit, data word and password over its whole range.
  A draw whose row is over --max-cycles, or has a queued link whose pause plus next command is over 3,600 periods
  (d1cover.LINK_CAP: the bench offers a command's words for 4,000 periods), is drawn again. An EM4305 row with a
  run of 9 or more ones gets --sig no, as the list parser requires (PROFILE 2.5: outside the sigrok decoder).
Expected outcome of every row: verdict PASS. It comes from the specification model: the generator runs the judge
on the model chip's wave of each row (d1_synth) and refuses to write a row that is not green; the comment line
before each row gives what the row asks for (cycles, commands, the pause the chip must keep behind each queued
command). The generator is its own random source (SHA-256 in counter mode): the same bytes on every Python."""
import argparse
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d1cover as dc  # noqa: E402

MAX_CYCLES = 2000000             # draw 1
VERSION = 2                      # the default draw


class Draw:
    """deterministic uniform integers from a seed: SHA-256(seed text | counter), 8 bytes at a time"""

    def __init__(self, text):
        self.text, self.n = text.encode(), 0

    def below(self, k):
        lim = (1 << 64) - (1 << 64) % k
        while True:
            v = int.from_bytes(hashlib.sha256(self.text + b"|%d" % self.n).digest()[:8], "big")
            self.n += 1
            if v < lim:
                return v % k

    def pick(self, items, weights=None):
        if weights is None:
            return items[self.below(len(items))]
        v = self.below(sum(weights))
        for it, w in zip(items, weights):
            if v < w:
                return it
            v -= w


def command(proto, d):
    h8 = lambda: f"{d.below(1 << 32):08X}"  # noqa: E731
    if proto == "em4305":
        k = d.pick(("login", "write", "read", "protect", "disable"))
        return {"login": lambda: f"login:{h8()}", "write": lambda: f"write:{d.below(16)}:{h8()}",
                "read": lambda: f"read:{d.below(16)}", "protect": lambda: f"protect:{h8()}", "disable": lambda: "disable"}[k]()
    k = d.pick(("write", "pwrite", "aor", "pread", "read", "page", "reset"))
    return {"write": lambda: f"write:{d.below(2)}:{d.below(2)}:{h8()}:{d.below(8)}",
            "pwrite": lambda: f"pwrite:{d.below(2)}:{h8()}:{d.below(2)}:{h8()}:{d.below(8)}",
            "aor": lambda: f"aor:{d.below(2)}:{h8()}", "pread": lambda: f"pread:{d.below(2)}:{h8()}:{d.below(8)}",
            "read": lambda: f"read:{d.below(2)}:{d.below(8)}", "page": lambda: f"page:{d.below(2)}", "reset": lambda: "reset"}[k]()


def word2(d):
    """a 32-bit word of draw 2: uniform, sparse or dense"""
    style = d.pick(("any", "sparse", "dense"), (2, 1, 1))
    if style == "any":
        return d.below(1 << 32)
    v = 0
    for _ in range(d.below(4)):
        v |= 1 << d.below(32)
    return v if style == "sparse" else v ^ 0xFFFFFFFF


def command2(proto, d, kind=None):
    h8 = lambda: f"{word2(d):08X}"  # noqa: E731
    if proto == "em4305":
        k = kind or d.pick(("login", "write", "read", "protect", "disable"))
        return {"login": lambda: f"login:{h8()}", "write": lambda: f"write:{d.below(16)}:{h8()}",
                "read": lambda: f"read:{d.below(16)}", "protect": lambda: f"protect:{h8()}", "disable": lambda: "disable"}[k]()
    k = kind or d.pick(("write", "pwrite", "aor", "pread", "read", "page", "reset"))
    return {"write": lambda: f"write:{d.below(2)}:{d.below(2)}:{h8()}:{d.below(8)}",
            "pwrite": lambda: f"pwrite:{d.below(2)}:{h8()}:{d.below(2)}:{h8()}:{d.below(8)}",
            "aor": lambda: f"aor:{d.below(2)}:{h8()}", "pread": lambda: f"pread:{d.below(2)}:{h8()}:{d.below(8)}",
            "read": lambda: f"read:{d.below(2)}:{d.below(8)}", "page": lambda: f"page:{d.below(2)}", "reset": lambda: "reset"}[k]()


SHORT = {"em4305": "read", "t55xx": "page"}


def draw_row2(proto, d, key, max_cycles):
    """one legal row under the caps, draw 2: (parsed row, changes made to fit it: commands made short, dropped or
    drawn again)"""
    sp = dc.SPEC[proto]
    plan = d.pick(sorted(dc.PLANS[proto]))
    per, tim = dc.PLANS[proto][plan]
    cmds = [command2(proto, d)]
    links = []
    for _ in range(d.pick((0, 1, 2, 3, 4), (4, 5, 3, 2, 2))):
        cmds.append(command2(proto, d))
        links.append(d.pick((":q", ""), (3, 1)))
    changed = 0
    while True:
        line = f"{key} {plan} {' '.join(c + q for c, q in zip(cmds, [''] + links))}"
        if tim != sp.TIM_DEFAULT:
            line += f" --tim {','.join(str(x) for x in tim)}"
        if per != 320:
            line += f" --per {per}"
        try:
            row = sp.parse_row(line)
        except ValueError:
            row = sp.parse_row(line + " --sig no")        # EM4305: 9 or more ones in a row (PROFILE 2.5)
        if dc.cycles(proto, row) <= max_cycles and not dc.row_rules(proto, [row]):
            return row, changed
        changed += 1
        late = [k for k in range(1, len(cmds)) if not cmds[k].startswith(SHORT[proto] + ":")]
        if late:
            cmds[late[-1]] = command2(proto, d, SHORT[proto])
        elif len(cmds) > 1:
            cmds.pop()
            links.pop()
        else:
            cmds[0] = command2(proto, d)


def draw_row(proto, d, key, max_cycles):
    """one legal row under the caps, draw 1: (parsed row, draws rejected before it)"""
    sp = dc.SPEC[proto]
    rejected = 0
    while True:
        plan = d.pick(sorted(dc.PLANS[proto]))
        per, tim = dc.PLANS[proto][plan]
        cmds = [command(proto, d)]
        for _ in range(d.pick((0, 1, 2), (3, 4, 2))):
            cmds.append(command(proto, d) + d.pick((":q", ""), (3, 1)))
        line = f"{key} {plan} {' '.join(cmds)}"
        if tim != sp.TIM_DEFAULT:
            line += f" --tim {','.join(str(x) for x in tim)}"
        if per != 320:
            line += f" --per {per}"
        try:
            row = sp.parse_row(line)
        except ValueError:
            row = sp.parse_row(line + " --sig no")        # EM4305: 9 or more ones in a row (PROFILE 2.5)
        if dc.cycles(proto, row) <= max_cycles and not dc.row_rules(proto, [row]):
            return row, rejected
        rejected += 1


def draw_rows(proto, seed, n, max_cycles=None, draw=VERSION):
    """the drawn rows (parsed), not checked on the model: what generate() writes, without its check"""
    return [row for row, _ in _draw(proto, seed, n, max_cycles, draw)[0]]


def _draw(proto, seed, n, max_cycles, draw):
    """([(parsed row, changes or rejected draws)], the cap used)"""
    if proto not in dc.SPEC or not seed or any(c not in "0123456789abcdefABCDEF" for c in seed):
        raise ValueError("--proto em4305|t55xx, --seed HEX")
    if draw not in (1, 2):
        raise ValueError("--draw 1|2")
    top = MAX_CYCLES if draw == 1 else dc.ROW_CAP
    max_cycles = top if max_cycles is None else max_cycles
    if not 1 <= n <= 999 or not 300000 <= max_cycles <= top:
        raise ValueError(f"--n 1..999, --max-cycles 300000..{top}")
    seed = seed.lower()
    d = Draw(f"td-d1-randrows-v{draw}|{proto}|{seed}|{n}|{max_cycles}")
    one = draw_row if draw == 1 else draw_row2
    return [one(proto, d, f"X{proto[0].upper()}{seed[:6]}-{i + 1:03d}", max_cycles) for i in range(n)], max_cycles


def generate(proto, seed, n, max_cycles=None, draw=VERSION):
    """the list file's text"""
    drawn, max_cycles = _draw(proto, seed, n, max_cycles, draw)
    seed = seed.lower()
    sp = dc.SPEC[proto]
    rows, total, rejected = [], 0, 0
    for row, rej in drawn:
        red = dc.judge(proto, row, None)
        if red:
            raise ValueError(f"row {row['line']!r} is not green on the specification model: {red}")
        c = dc.cycles(proto, row)
        pauses = [str(sp.pause(row["cmds"][k], row["per"])) for k in dc.links(proto, row)]
        rows.append(f"# expect PASS; {c} cycles; {len(row['cmds'])} command(s), "
                    f"{sum(len(sp.wire_bits(x)) for x in row['cmds'])} bits; the chip's own pause(s), periods: "
                    f"{', '.join(pauses) or 'none'}\n{row['line']}\n")
        total, rejected = total + c, rejected + rej
    head = (f"# W11-JUDGE-D1 random held-out rows, {proto} (test/judges/td_d1/randrows.py version {draw}).\n"
            f"# seed {seed}, n {n}, max-cycles {max_cycles}: {total} cycles from START in all; {rejected} "
            + ("draw(s) over a cap drawn again.\n" if draw == 1 else "change(s) to fit a row under the caps (a later "
               "command made short, dropped, or a single command drawn again).\n")
            + f"# Every row expects verdict PASS (the specification model's chip is green on each: checked when written).\n")
    return head + "".join(rows)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--proto", required=True)
    ap.add_argument("--seed", required=True)
    ap.add_argument("--n", type=int, required=True)
    ap.add_argument("--max-cycles", type=int)
    ap.add_argument("--draw", type=int, default=VERSION)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        text = generate(a.proto, a.seed, a.n, a.max_cycles, a.draw)
    except ValueError as e:
        print(f"randrows.py: {e}", file=sys.stderr)
        return 2
    if a.out:
        with open(a.out, "w") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
