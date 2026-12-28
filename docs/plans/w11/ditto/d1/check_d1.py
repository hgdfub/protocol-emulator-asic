#!/usr/bin/env python3
"""W11-DITTO-D1: the walk-back table and the red checks of the "time travel" demonstration.

Reads only what the query tool (tools/ditto/dq) printed into DIR (run-d1.sh writes the files) and the committed
expectation; standard library only.
  check_d1.py --out DIR --expect EXPECT.txt
A file of DIR that is there only as NAME.gz (the recorded run d1/raw/d1-j4/out/d1/d1-fresh holds its two tables so) is
read from the compressed file; if both are there, NAME is read. A file that is missing, or a .gz that cannot be
unpacked, is read as empty, and the checks that need it are RED. The expectation file must be readable (else
'D1CHECK RED expect ...' and exit 1).
Files in DIR: rx-TA.txt rx-T0.txt (dq rx), table-TA.txt table-T0.txt (dq table with the signals SIGNALS below and the
firmware column, covering every cycle the expectation names), cmp.txt (dq cmp T0 TA), lines.txt (dq line for every
address), cause-14.txt cause-15.txt control.txt (dq rx on TA with one pin record moved), movepin.txt and
cause-14-tape.txt (the first of these edits made in the tape file by tools/ditto/dx/movepin.py; dq rx on that file).
Prints
  D1 WORDS ...          the 18 delivered words of TA with the cycle of each push, beside T0's
  D1 WALK ...           the walk-back table of each flagged word (from the tool's output only)
  D1 CMP ...            the T0 / TA comparison
  D1CHECK ok|RED expect-<kind> checked=N equal=M [first difference]     the expectation as committed, per kind
  D1CHECK ok|RED cause-<k> ...   TA with the pin record of the edge into the parity bit of word k moved one cycle
                                 earlier: word k loses the flag and the other 17 words stay as they are
  D1CHECK ok|RED cause-14-tape ...  the same edit as a tape file from another editor, replayed as any tape: the same
                                 words, every checkpoint of the edited tape still matching
  D1CHECK ok|RED control ...     another pin record moved: nothing changes
  D1CHECK ok|RED replay ...      every query replayed the recorded tape with all checkpoints matching
  D1CHECK SUMMARY expect=M/N cause=ok|RED replay=ok|RED verdict=PASS|RED
exit 0 iff verdict=PASS.
Checker fix 1 (2026-12-22):
  - cause-14-tape also asks that movepin.txt names the edit of cause-14 itself: its 'cycle=' is the cycle the record
    was moved from in cause-14.txt ('move-pin:FROM:TO') and its 'by=' is TO - FROM;
  - a value of the expectation written '0x..' is compared as a number written in hex: letter case and leading zeros do
    not matter (0x02aa = 0x02AA = 0x2AA); every other value is compared as text.
Checker fix 2 (2026-12-22): no check says ok for a file that is missing, cut, of another query or at odds with itself.
  - Every file of a replaying query (rx-TA, rx-T0, table-TA, table-T0, cause-14, cause-15, control, cause-14-tape) is
    asked for its own result line: it holds exactly one line 'DQ RESULT ...', that line is its last line, it is
    'DQ RESULT PASS tape=T ... checkpoints=K/K query=Q' with K >= 1, Q the query the file is for (rx or table), T the
    tape its first line names ('# dq Q: tape=T'), and 'edited=E' exactly when its second line says
    '# dq EDITED INPUT (E)' with the same E. An rx file says '# dq rx: P pushes, Q pops' and holds P 'push' and Q 'pop'
    lines. A file that fails this makes its check RED (replay, cause-14, cause-15, control, cause-14-tape) and the
    line says why ('result: ...').
  - cause-K: the record moved is the one of the walk-back of word K: FROM is the cycle in which rx rises in TA
    (rx_rise_cycle of the walk of word K) and TO is FROM - 1. control: its edit is 'move-pin:F:T' with F none of the
    cycles the cause checks move.
  - check 'files' (new): the files are of one pair of tapes. rx-TA and table-TA name one tape, rx-T0 and table-T0
    another, cause-14, cause-15 and control name TA's, movepin.txt has one 'MOVEPIN RESULT' line with 'in=' TA's tape
    and 'out=' the tape cause-14-tape.txt names, and cmp.txt ends with its one line 'DQ RESULT CMP a=A b=B' with A
    T0's tape and B TA's, as its first line says.
  - lines.txt has no result line (dq line prints none); a line the expectation names and lines.txt does not hold is RED
    in expect-line, as before. A table file whose rows end before the cycles of the walk-back is RED, not an error.
  - A line 'E KIND ...' of the expectation whose KIND this tool does not know is RED ('expect-kind'), not skipped; a
    kind without any line is RED as before. How many lines the expectation should hold this tool cannot know: the
    page checker holds the count of the recorded run to the committed file (d1/pagecheck.py, check 'order').
"""
import argparse
import gzip
import os
import re
import sys

SIGNALS = ["ext[3]", "core0_tick", "core0_rxbit", "core0_crc_r", "core0_crc_ok", "core0_pc", "core0_x", "core0_isr_cnt",
           "core0_isr"]
FLAGGED = (14, 15)

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--expect", required=True)
A = ap.parse_args()
reds = []


def rd(name):
    p = os.path.join(A.out, name)
    try:
        if os.path.exists(p):
            with open(p) as f:
                return f.read().split("\n")
        if os.path.exists(p + ".gz"):
            with gzip.open(p + ".gz", "rt", encoding="utf-8") as f:
                return f.read().split("\n")
    except (OSError, EOFError, UnicodeDecodeError):
        pass
    return []


def hexcanon(s):
    """a number written in hex, '0x02aa' or '0x2AA' -> 682; any other text unchanged"""
    return int(s, 16) if isinstance(s, str) and re.fullmatch(r"0[xX][0-9A-Fa-f]+", s) else s


def result_line(lines):
    r = [l for l in lines if l.startswith("DQ RESULT ")]
    return r[-1] if r else "(no DQ RESULT line)"


def tape_of(lines):
    """the tape the first line of a query's output names"""
    m = re.match(r"# dq \w+: tape=(\S+)", lines[0]) if lines else None
    return m.group(1) if m else None


def asked(lines, query):
    """the file of a replaying query, asked for its own result line -> '' or what is wrong with it"""
    body = [l for l in lines if l.strip()]
    rs = [l for l in body if l.startswith("DQ RESULT")]
    if len(rs) != 1 or body[-1] != rs[0]:
        return "%d 'DQ RESULT' lines%s" % (len(rs), "" if len(rs) != 1 else ", not the last line")
    m = re.fullmatch(r"DQ RESULT PASS tape=(\S+) id=0x[0-9A-F]{8} cycles=\d+ checkpoints=(\d+)/(\d+) query=(\w+)(?: edited=(\S+))?", rs[0])
    if not m or m.group(2) != m.group(3) or int(m.group(3)) < 1:
        return "the result line is not a PASS with every checkpoint matching: %s" % rs[0][:60]
    ed = re.match(r"# dq EDITED INPUT \((\S+)\)", body[1]) if len(body) > 1 else None
    if m.group(4) != query or m.group(1) != tape_of(body):
        return "the result line is not that of this query on the tape the first line names"
    if (ed.group(1) if ed else None) != m.group(5):
        return "the result line and the head of the file do not name the same edit"
    if query == "rx":
        c = [re.fullmatch(r"# dq rx: (\d+) pushes, (\d+) pops", l) for l in body]
        c = [x for x in c if x]
        if len(c) != 1 or (int(c[0].group(1)), int(c[0].group(2))) != (sum(l.startswith("push ") for l in body), sum(l.startswith("pop ") for l in body)):
            return "the count line of pushes and pops is missing or is not the count of the lines"
    return ""


def parse_rx(lines):
    push, pop = {}, {}
    for l in lines:
        t = l.split()
        try:
            if t and t[0] in ("push", "pop"):
                (push if t[0] == "push" else pop)[int(t[1])] = (int(t[2]), int(t[3], 16))
        except (IndexError, ValueError):
            return {}, {}                                    # a line that is cut: the file is not an answer
    return push, pop


def parse_table(lines):
    names, rows, fw = None, {}, {}
    for l in lines:
        left, _, right = l.partition(" | ")
        t = left.split()
        if not t:
            continue
        if t[0] == "cycle":
            names = [x.rsplit(":", 1)[0] for x in t[1:]]
        elif t[0].isdigit() and names is not None:
            try:
                rows[int(t[0])] = dict(zip(names, (int(x, 16) for x in t[1:])))
            except ValueError:
                continue
            fw[int(t[0])] = right
    return names, rows, fw


def insn(text):
    """'08 C520 fw/uart/uart_rx.s:78 | INB  vp1   ; comment' -> 'INB vp1'"""
    code = text.split(" | ", 1)[-1].split(";")[0]
    code = re.sub(r"^\s*[A-Za-z_][A-Za-z_0-9]*:", "", code)
    return " ".join(code.split())


def check(ok, name, detail):
    if not ok:
        reds.append(name)
    print("D1CHECK %s %s %s" % ("ok" if ok else "RED", name, detail))


RX = {k: parse_rx(rd("rx-%s.txt" % k)) for k in ("TA", "T0")}
TB = {k: parse_table(rd("table-%s.txt" % k)) for k in ("TA", "T0")}

# ---------------------------------------------------------------- what the reader sees (tool output only)
pa, pb = RX["TA"][0], RX["T0"][0]
print("D1 WORDS the words the chip delivered (TA: the recording under test; T0: the same pads, synchronizer as specified)")
print("D1 WORDS  k | TA push cycle  word  flag | T0 push cycle  word  flag")
for k in sorted(pa):
    a = pa[k]
    b = pb.get(k, (0, 0))
    print("D1 WORDS %2d | %13d  %04X  %4d | %13d  %04X  %4d%s" % (k, a[0], a[1], a[1] & 1, b[0], b[1], b[1] & 1,
                                                                 "   <-- flagged" if a[1] & 1 else ""))


def walk(k):
    """the walk-back of word k from the tool's tables: the cycles, then the printed table"""
    w = {}
    for tp in ("TA", "T0"):
        _, rows, fw = TB[tp]
        push = RX[tp][0].get(k)
        if push is None or not rows:
            return None
        P = push[0]
        back = lambda cond: next((c for c in range(P, P - 60, -1) if c in rows and cond(c)), None)  # noqa: E731
        inbc = back(lambda c: c < P and rows[c]["core0_pc"] == 0x0D)
        inb = back(lambda c: c < P and rows[c]["core0_pc"] == 0x08)
        if inbc is None or inb is None:
            return None
        smp = next((c for c in range(inb, inb - 30, -1) if c in rows and rows[c]["core0_tick"] == 1), None)
        rise = next((c for c in range(inb, inb - 30, -1)
                     if c in rows and c - 1 in rows and rows[c]["ext[3]"] != rows[c - 1]["ext[3]"]), None)
        if smp is None or rise is None or smp + 1 not in rows:
            return None
        w[tp] = {"push_cycle": P, "flag_insn_cycle": inbc, "parity_inb_cycle": inb, "engine_sample_cycle": smp,
                 "rx_at_engine_sample": rows[smp]["ext[3]"], "rx_at_parity_inb": rows[inb]["ext[3]"],
                 "rx_rise_cycle": rise, "crc_ok_after_sample": rows[smp + 1]["core0_crc_ok"], "pe": push[1] & 1}
    return w


WALK = {k: walk(k) for k in FLAGGED}
for k in FLAGGED:
    w = WALK[k]
    if w is None:
        print("D1 WALK word %d: the tool's output does not hold the cycles of the walk-back" % k)
        continue
    a, b = w["TA"], w["T0"]
    ra, rb, fw = TB["TA"][1], TB["T0"][1], TB["TA"][2]
    cyc = sorted(set(range(a["engine_sample_cycle"] - 1, a["parity_inb_cycle"] + 2))
                 | {a["flag_insn_cycle"], a["flag_insn_cycle"] + 1, a["push_cycle"] - 1, a["push_cycle"]})
    if any(c not in ra or c not in rb or len(ra[c]) != len(SIGNALS) or len(rb[c]) != len(SIGNALS) for c in cyc):
        WALK[k] = None
        print("D1 WALK word %d: the tool's tables do not hold every cycle of the walk-back" % k)
        continue
    note = {a["engine_sample_cycle"]: "engine tick: it samples rx for the parity verdict",
            a["parity_inb_cycle"]: "the firmware samples the parity bit itself",
            a["flag_insn_cycle"]: "flag = not crc_ok, into bit 0 of isr",
            a["push_cycle"]: "word %04X is pushed to the host FIFO" % RX["TA"][0][k][1]}
    if a["rx_rise_cycle"] != b["rx_rise_cycle"]:
        note[a["rx_rise_cycle"]] = "TA: rx rises here (T0: one cycle earlier)" + (
            "; " + note[a["rx_rise_cycle"]] if a["rx_rise_cycle"] in note else "")
    print("D1 WALK word %d. Tape cycles; left TA (flag set), right T0 (no flag); rx = the receive input as the chip resolved it"
          % k)
    print("D1 WALK cycle | rx tick rxbit crc_ok | pc firmware (TA)      |  isr | T0: rx rxbit crc_ok  isr |")
    for c in cyc:
        x, y = ra[c], rb[c]
        print(("D1 WALK %5d | %2d %4d %5d %6d | %02X %-18s | %04X | %6d %5d %6d %04X | %s" % (
            c, x["ext[3]"], x["core0_tick"], x["core0_rxbit"], x["core0_crc_ok"], x["core0_pc"],
            insn(fw[c])[:18], x["core0_isr"], y["ext[3]"], y["core0_rxbit"], y["core0_crc_ok"],
            y["core0_isr"], note.get(c, ""))).rstrip())

cmp_ = {t[1]: t[2] for t in (l.split() for l in rd("cmp.txt") if l.startswith("cmp ")) if len(t) == 3}
wd = [k for k in sorted(pa) if k in pb and pa[k][1] != pb[k][1]]
yn = {"1": "yes", "0": "no"}
print("D1 CMP T0 against TA: pin records %s, the same sequence of values: %s; %s of them in the same cycle, %s one cycle"
      " later in TA; host operations %s, equal: %s; delivered words that differ: %s"
      % (cmp_.get("pin_records"), yn.get(cmp_.get("same_value_sequence"), "?"), cmp_.get("same_cycle"),
         cmp_.get("one_cycle_later_in_B"), cmp_.get("host_ops"), yn.get(cmp_.get("host_ops_equal"), "?"),
         ",".join(str(k) for k in wd) or "none"))

# ---------------------------------------------------------------- red check 1: the expectation as committed
E = {}
try:
    with open(A.expect, encoding="utf-8", errors="replace") as _f:
        for l in _f:
            if l.startswith("E "):
                t = l.split("#")[0].split()
                if len(t) < 3:
                    raise ValueError("a line of the expectation is cut: %s" % l.strip()[:40])
                E.setdefault(t[1], []).append(t[2:])
except (OSError, ValueError) as e:
    print("D1CHECK RED expect the expectation cannot be read: %s" % str(e)[:120])
    print("D1CHECK SUMMARY expect=0/0 cause=RED replay=RED red=expect verdict=RED")
    sys.exit(1)
lines_out = {}
for l in rd("lines.txt"):
    m = re.match(r"^line ([0-9A-F]{2}) ([0-9A-F]{4}) \S+ \| (.*)$", l)
    if m:
        lines_out[int(m.group(1), 16)] = (m.group(2), m.group(3))


def tool_value(kind, f):
    """the tool's value for one expectation line (None: the tool's output has none)"""
    if kind in ("word", "push", "pc", "rx", "tick") and f[0] not in RX:
        return None
    if kind == "word":
        push, pop = RX[f[0]]
        k = int(f[1])
        return "0x%04X" % push[k][1] if k in push and k in pop and push[k][1] == pop[k][1] else None
    if kind == "push":
        push = RX[f[0]][0]
        return str(push[int(f[1])][0]) if int(f[1]) in push else None
    if kind in ("pc", "rx", "tick"):
        row = TB[f[0]][1].get(int(f[1]))
        if row is None:
            return None
        return {"pc": "0x%02X" % row["core0_pc"], "rx": str(row["ext[3]"]), "tick": str(row["core0_tick"])}[kind]
    if kind == "walk":
        w = WALK.get(int(f[1]))
        return str(w[f[0]][f[2]]) if w and f[0] in w and f[2] in w[f[0]] else None
    if kind == "cmp":
        if f[2] == "words_differ":
            return ",".join(str(k) for k in wd)
        return cmp_.get({"one_cycle_later_in_TA": "one_cycle_later_in_B"}.get(f[2], f[2]))
    if kind == "line":
        got = lines_out.get(int(f[0], 16))
        if got is None:
            return None
        return "%s %s" % (got[0], f[2]) if f[2].split("_")[0] in insn(got[1]).split() else "%s %s" % (got[0], insn(got[1]))
    return None


n_all = n_eq = 0
for kind in ("word", "push", "pc", "rx", "tick", "walk", "cmp", "line"):
    n = eq = 0
    first = ""
    for f in E.get(kind, []):
        want = " ".join(f[1:]) if kind == "line" else f[-1]
        try:
            got = tool_value(kind, f)
        except (IndexError, ValueError, KeyError):
            got = None                                       # a line of the expectation this tool cannot read: not equal
        n += 1
        if hexcanon(got) == hexcanon(want):
            eq += 1
        elif not first:
            first = "first difference: %s %s: expected %s, the tool says %s" % (kind, " ".join(f[:-1]), want, got)
    n_all += n
    n_eq += eq
    check(n > 0 and eq == n, "expect-" + kind, "checked=%d equal=%d %s" % (n, eq, first))
print("D1 NOTE expectation lines not compared with the tool (they state the origin of the probe log's cycle numbers): %d"
      % len(E.get("origin", [])))
unknown = sorted(set(E) - {"word", "push", "pc", "rx", "tick", "walk", "cmp", "line", "origin"})
if unknown:
    n_all += sum(len(E[k]) for k in unknown)
    check(False, "expect-kind", "the expectation holds lines of a kind this tool does not know, and they are not compared: %s" % ", ".join(unknown))

# ---------------------------------------------------------------- red check 2: the cause
ta_words = {k: v[1] for k, v in RX["TA"][0].items()}
cause_ok = True


def moved(lines):
    m = re.search(r"move-pin:\d+:\d+", " ".join(l for l in lines if l.startswith("# dq EDITED INPUT")))
    return m.group(0) if m else "(no EDITED INPUT line)"


def others(got, k):
    """what became of the words other than word k, against the recorded words of TA"""
    rest = [i for i in sorted(ta_words) if i != k]
    diff = [i for i in rest if got.get(i) != ta_words[i]]
    return "the %s%d words as recorded" % ("other " if k is not None else "", len(rest)) if not diff \
        else "words that differ from the recorded ones: %s" % diff


def all_cp(rl):
    """the result line of a replay says PASS with every checkpoint of the tape matching"""
    m = re.search(r" checkpoints=(\d+)/(\d+) ", rl + " ")
    return rl.startswith("DQ RESULT PASS ") and m is not None and m.group(1) == m.group(2) and int(m.group(2)) >= 1


def why(lines, query="rx"):
    """'' or '; result: <what is wrong with the file's own result line>'"""
    w = asked(lines, query)
    return "; result: " + w if w else ""


cause_from = []
for k in FLAGGED:
    lines = rd("cause-%d.txt" % k)
    push, _ = parse_rx(lines)
    got = {i: v[1] for i, v in push.items()}
    want = dict(ta_words)
    if k in want:
        want[k] &= ~1
    rise = WALK[k]["TA"]["rx_rise_cycle"] if WALK.get(k) else None
    the_edge = rise is not None and moved(lines) == "move-pin:%d:%d" % (rise, rise - 1)
    cause_from.append(rise)
    ok = len(got) == 18 and got == want and ta_words.get(k, 0) & 1 == 1 and asked(lines, "rx") == "" and the_edge
    cause_ok &= ok
    check(ok, "cause-%d" % k, "edited input %s: word %d = %s (recorded %s), %s; %s%s%s"
          % (moved(lines), k, "%04X" % got[k] if k in got else None, "%04X" % ta_words.get(k, 0),
             others(got, k), result_line(lines).split(" tape=")[0], why(lines),
             "" if the_edge else "; NOT the record of the edge into the parity bit of word %d (rx rises in cycle %s)" % (k, rise)))
    if k == FLAGGED[0]:
        tl = rd("cause-%d-tape.txt" % k)
        tgot = {i: v[1] for i, v in parse_rx(tl)[0].items()}
        mp = next((l for l in rd("movepin.txt") if l.startswith("MOVEPIN ")), "(no MOVEPIN line)")
        rl = result_line(tl)
        ed = re.fullmatch(r"move-pin:(\d+):(\d+)", moved(lines))
        mc, mb = re.search(r" cycle=(\d+)(?: |$)", mp), re.search(r" by=(-?\d+)(?: |$)", mp)
        same_edit = (ed is not None and mc is not None and mb is not None and int(mc.group(1)) == int(ed.group(1))
                     and int(mb.group(1)) == int(ed.group(2)) - int(ed.group(1)))
        ok = (len(tgot) == 18 and tgot == want and all_cp(rl) and "edited=" not in rl and mp.startswith("MOVEPIN RESULT ")
              and same_edit and asked(tl, "rx") == "")
        cause_ok &= ok
        cp = re.search(r"checkpoints=\S+", rl)
        check(ok, "cause-%d-tape" % k, "the edit as a tape file (%s), replayed as any tape: word %d = %s, %s; %s %s%s%s"
              % (" ".join(x for x in mp.split() if x.startswith(("cycle=", "by=", "changed_words="))) or mp[:60], k,
                 "%04X" % tgot[k] if k in tgot else None, others(tgot, k), rl.split(" tape=")[0], cp.group(0) if cp else "",
                 "" if same_edit else "; NOT the edit of cause-%d (%s)" % (k, moved(lines)), why(tl)))
lines = rd("control.txt")
push, _ = parse_rx(lines)
got = {i: v[1] for i, v in push.items()}
ce = re.fullmatch(r"move-pin:(\d+):(\d+)", moved(lines))
another = ce is not None and int(ce.group(1)) not in cause_from and None not in cause_from
ok = len(got) == 18 and got == ta_words and asked(lines, "rx") == "" and another
cause_ok &= ok
check(ok, "control", "edited input %s: %s; %s%s%s" % (moved(lines), others(got, None), result_line(lines).split(" tape=")[0], why(lines),
                                                      "" if another else "; NOT another record than those the cause checks move"))

# ---------------------------------------------------------------- the replays behind the answers
bad = []
for f in ("rx-TA.txt", "rx-T0.txt", "table-TA.txt", "table-T0.txt"):
    fl = rd(f)
    rl = result_line(fl)
    if not (all_cp(rl) and "edited=" not in rl and asked(fl, f.split("-")[0]) == ""):
        bad.append("%s: %s%s" % (f, rl[:90], why(fl, f.split("-")[0])))
check(not bad, "replay", "rx and table of TA and T0: DQ RESULT PASS with every checkpoint matching in %d of 4 %s"
      % (4 - len(bad), "; ".join(bad)))
tp = {f: tape_of(rd(f)) for f in ("rx-TA.txt", "table-TA.txt", "rx-T0.txt", "table-T0.txt", "cause-14.txt", "cause-15.txt", "control.txt",
                                    "cause-14-tape.txt")}
ta_t, t0_t = tp["rx-TA.txt"], tp["rx-T0.txt"]
odd = []
if not ta_t or not t0_t or ta_t == t0_t:
    odd.append("rx-TA and rx-T0 do not name two tapes")
odd += ["%s names another tape than rx-%s" % (f, x) for f, x, t in (("table-TA.txt", "TA", ta_t), ("table-T0.txt", "T0", t0_t), ("cause-14.txt", "TA", ta_t),
                                                                     ("cause-15.txt", "TA", ta_t), ("control.txt", "TA", ta_t)) if tp[f] != t or not t]
mpl = [l for l in rd("movepin.txt") if l.startswith("MOVEPIN ")]
mi, mo = (re.search(r" in=(\S+)", mpl[0]), re.search(r" out=(\S+)", mpl[0])) if len(mpl) == 1 else (None, None)
if not (mi and mo and mi.group(1) == ta_t and mo.group(1) == tp["cause-14-tape.txt"]):
    odd.append("movepin.txt does not say, in one line, that it wrote the tape of cause-14-tape.txt from TA")
cl = [l for l in rd("cmp.txt") if l.strip()]
if not (cl and cl[-1] == "DQ RESULT CMP a=%s b=%s" % (t0_t, ta_t) and sum(l.startswith("DQ RESULT") for l in cl) == 1
        and cl[0].startswith("# dq cmp: A=%s B=%s " % (t0_t, ta_t))):
    odd.append("cmp.txt is not, from its first line to its one result line, the comparison of T0 (A) with TA (B)")
check(not odd, "files", "the files are of one pair of tapes (TA %s, T0 %s)%s" % (ta_t, t0_t, "".join("; " + x for x in odd)))
for f in ("cause-14.txt", "cause-15.txt", "control.txt"):
    print("D1 NOTE %s (edited input): %s" % (f, " ".join(result_line(rd(f)).split()[:3] + [x for x in result_line(rd(f)).split() if x.startswith(("checkpoints=", "edited=", "first="))])))

verdict = "PASS" if not reds else "RED"
print("D1CHECK SUMMARY expect=%d/%d cause=%s replay=%s red=%s verdict=%s"
      % (n_eq, n_all, "ok" if cause_ok else "RED", "ok" if not bad else "RED", ",".join(reds) or "none", verdict))
sys.exit(0 if verdict == "PASS" else 1)
