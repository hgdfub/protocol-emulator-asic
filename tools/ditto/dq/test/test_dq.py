#!/usr/bin/env python3
"""Tests of tools/ditto/dq (the replay queries), written before the tool.

Expected values never come from the tool or from another replay. They come from
  - the RTL probe log of the recorded Verilog runs (probe.txt.gz: core PCs, chip_m, chip_cycle),
  - result.json of the rows (the words the host read back),
  - the tapes through the independent Python decoder test/rec/tapedec.py,
  - docs/plans/w11/ditto/d1/EXPECT.txt (committed before the tool; from the same sources, docs/plans/w7-a5b and the
    listing of isa.md 10.6.6),
  - the source file fw/uart/uart_rx.s (line numbers).
usage (root of a staged tree, inside the HDL image, after the build and after pasm wrote fw/uart/uart_rx.lst):
  python3 -I tools/ditto/dq/test/test_dq.py --dq EXE [--tmp DIR]
Lines "DQTEST ok|FAIL <name> <detail>", last "DQTEST SUMMARY ok=N fail=M exe=EXE"; exit 0 iff fail = 0.
"""
import argparse
import gzip
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, "test/rec")
import tapedec  # noqa: E402

ROW = "W-04.r19.9O2.3M.p25"
DIRS = {"TA": "docs/plans/w7-a5/r3/set/" + ROW, "T0": "docs/plans/w7-a3/set/" + ROW}
REG = "docs/plans/w7-a3/registry.txt"
EXPECT = "docs/plans/w11/ditto/d1/EXPECT.txt"
LST = "fw/uart/uart_rx.lst"
SRC = "fw/uart/uart_rx.s"
WAIT_TICK_NEXT = {0x02: 0x03, 0x07: 0x08, 0x0E: 0x0F}

ap = argparse.ArgumentParser()
ap.add_argument("--dq", required=True)
ap.add_argument("--tmp", default="out/d1/dqtest-tmp")
A = ap.parse_args()
os.makedirs(A.tmp, exist_ok=True)
n_ok = n_fail = 0


def res(ok, name, detail=""):
    global n_ok, n_fail
    if ok:
        n_ok += 1
    else:
        n_fail += 1
    print("DQTEST %s %s %s" % ("ok" if ok else "FAIL", name, detail), flush=True)


def dq(*args, timeout=600):
    p = subprocess.run([A.dq] + [str(a) for a in args], capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def result_line(out):
    ls = [l for l in out.split("\n") if l.startswith("DQ RESULT ")]
    return ls[-1] if ls else ""


def parse_table(out):
    """-> (names, {cycle: [int...]}, {cycle: text after the first ' | '})"""
    names, rows, texts = None, {}, {}
    for l in out.split("\n"):
        left, _, right = l.partition(" | ")
        t = left.split()
        if not t:
            continue
        if t[0] == "cycle":
            names = [x.rsplit(":", 1)[0] for x in t[1:]]
        elif t[0].isdigit() and names is not None:
            rows[int(t[0])] = [int(x, 16) for x in t[1:]]
            texts[int(t[0])] = right
    return names, rows, texts


def load_probe(path):
    ch, ks, end = {}, [], None
    with gzip.open(path, "rt") as f:
        for line in f:
            if line.startswith("#"):
                continue
            t = line.split()
            if t[0] == "K":
                ks.append((int(t[1]), t[2]))
            elif t[0] == "end":
                end = int(t[1])
            else:
                for kv in t[1:]:
                    k, v = kv.split("=")
                    ch.setdefault(k, []).append((int(t[0]), v))
    out = {}
    for k, changes in ch.items():
        col, cur, j = [], None, 0
        for n in range(end):
            while j < len(changes) and changes[j][0] == n:
                v = changes[j][1]
                cur = None if "x" in v.lower() else int(v, 16)
                j += 1
            col.append(cur)
        out[k] = col
    R = -[int(v, 16) - n for n, v in ks if "x" not in v.lower()][0]
    return out, R


def load_tape(d):
    w = [int(l, 16) for l in open(d + "/tape.words").read().split()]
    (t,) = tapedec.decode(w)
    return t, w


def expect():
    e = {}
    for l in open(EXPECT):
        if l.startswith("E "):
            t = l.split("#")[0].split()
            e.setdefault(t[1], []).append(t[2:])
    return e


EXP = expect()
PROBE = {k: load_probe(d + "/probe.txt.gz") for k, d in DIRS.items()}
TAPE = {k: load_tape(d) for k, d in DIRS.items()}
TA, T0 = DIRS["TA"] + "/tape.words", DIRS["T0"] + "/tape.words"
E_TA = TAPE["TA"][0].e

# A tool whose output cannot be read at all (the stub of the red run) makes a test raise: that is one FAIL, and the
# tests after it are not run.
try:
    # ---- t01 signals
    rc, out, err = dq("signals")
    ls = out.split("\n")
    want = ["reg core0_pc 8", "node core0_tick 1", "node core0_vis 4", "in ext 13", "out pc 24", "reg core0_isr 16",
            "reg chip_cycle 32", "reg core0_crc_ok 1", "reg core0_rxbit 1", "out rx_head 48"]
    miss = [w for w in want if w not in ls]
    res(rc == 0 and not miss and len(ls) > 400, "t01-signals", "rc=%d lines=%d missing=%s" % (rc, len(ls), miss))

    # ---- t02 the whole run against the probe log (both tapes): PCs, M, the cycle counter
    FULL = {}
    for k in ("TA", "T0"):
        t, _ = TAPE[k]
        pr, R = PROBE[k]
        rc, out, err = dq("table", DIRS[k] + "/tape.words", "--registry", REG, "--from", 0, "--to", t.e - 1, "--signals",
                          "core0_pc,core1_pc,core2_pc,pc,ext,cnt,chip_cycle,core0_tick,core0_crc_ok,ext[3]")
        names, rows, _ = parse_table(out)
        FULL[k] = rows
        bad = []
        if names != ["core0_pc", "core1_pc", "core2_pc", "pc", "ext", "cnt", "chip_cycle", "core0_tick", "core0_crc_ok", "ext[3]"]:
            bad.append("header %s" % names)
        elif sorted(rows) != list(range(t.e)):
            bad.append("%d rows, want %d" % (len(rows), t.e))
        else:
            for c in range(t.e):
                n = c + R
                w = [pr["p0"][n], pr["p1"][n], pr["p2"][n], pr["p0"][n] | (pr["p1"][n] << 8) | (pr["p2"][n] << 16),
                     pr["m"][n], c, c]
                if rows[c][:7] != w or rows[c][9] != (pr["m"][n] >> 3) & 1:
                    bad.append("cycle %d: tool %s, probe %s" % (c, rows[c], w))
                    break
        res(rc == 0 and not bad, "t02-table-whole-run-" + k, "rc=%d rows=%d %s" % (rc, len(rows), "; ".join(bad)[:300]))
        # ---- t03 the result line
        rl = result_line(out)
        res(rl.startswith("DQ RESULT PASS ") and "cycles=%d " % t.e in rl + " " and "checkpoints=9/9" in rl
            and "id=0x443C9DAA" in rl, "t03-result-line-" + k, rl[:200])

    # ---- t05 a named wire: the engine tick, 2 cycles before every instruction that follows a WAIT TICK (a5b 1.3)
    for k in ("TA", "T0"):
        pr, R = PROBE[k]
        pc = pr["p0"]
        rows = FULL[k]
        want = [n - R - 2 for n in range(R + 1, len(pc)) if pc[n - 1] in WAIT_TICK_NEXT and pc[n] == WAIT_TICK_NEXT[pc[n - 1]]]
        ex = sorted(int(x[1]) for x in EXP["tick"] if x[0] == k)
        got1 = [c for c in want if c in rows and rows[c][7] == 1]
        ones = sum(1 for c in rows if rows[c][7] == 1)
        # the tick is not constant: the cycle of the instruction itself has none (the period is 13 cycles)
        zero = [c for c in want if c + 2 in rows and rows[c + 2][7] == 0]
        res(len(want) == 216 and want == ex and got1 == want and zero == want and 216 <= ones < len(rows) // 10,
            "t05-wire-tick-" + k, "expected ticks %d, tool has 1 in %d of them, 0 two cycles later in %d; ones in the run %d"
            % (len(want), len(got1), len(zero), ones))

    # ---- t04 state at a cycle
    rc, out, err = dq("state", TA, "--registry", REG, "--at", 13498)
    st = {}
    for l in out.split("\n"):
        t = l.split()
        if len(t) == 4 and t[0] in ("reg", "mem", "node", "in", "out"):
            st[t[1]] = (t[0], int(t[2]), int(t[3], 16))
    rc2, out2, _ = dq("signals")
    names_all = [l.split()[1] for l in out2.split("\n") if l.split()[:1] and l.split()[0] in ("reg", "node", "in", "out")]
    missing = [n for n in names_all if n not in st]
    pr, R = PROBE["TA"]
    n = 13498 + R
    chk = {"core0_pc": pr["p0"][n], "core1_pc": pr["p1"][n], "chip_cycle": 13498, "cnt": 13498, "ext": pr["m"][n],
           "core0_tick": 0}
    badv = ["%s=%s want %X" % (k, st.get(k), v) for k, v in chk.items() if k not in st or st[k][2] != v]
    mems = [k for k in st if st[k][0] == "mem"]
    res(rc == 0 and not missing and not badv and len(mems) >= 3 * 256 and result_line(out).startswith("DQ RESULT PASS"),
        "t04-state", "rc=%d entries=%d missing=%s wrong=%s memory words=%d" % (rc, len(st), missing[:5], badv, len(mems)))
    rc, out, err = dq("state", TA, "--registry", REG, "--at", 13498, "--grep", "core0_rxf")
    got = [l.split()[1] for l in out.split("\n") if l.split()[:1] and l.split()[0] in ("reg", "mem", "node", "in", "out")]
    res(rc == 0 and len(got) == 10 and all("core0_rxf" in g for g in got), "t04-state-grep", "names=%s" % got)

    # ---- t06 the last change of a signal before a cycle (expected from the probe log)
    def last_change(col, R, before, f=lambda x: x):
        for c in range(before - 1, 0, -1):
            if f(col[c + R]) != f(col[c - 1 + R]):
                return c, f(col[c - 1 + R]), f(col[c + R])
        return None


    pr, R = PROBE["TA"]
    cases = [("core0_pc", 13498, last_change(pr["p0"], R, 13498)), ("core0_pc", 13499, last_change(pr["p0"], R, 13499)),
             ("ext[3]", 13498, last_change(pr["m"], R, 13498, lambda x: (x >> 3) & 1)),
             ("ext[3]", 13497, last_change(pr["m"], R, 13497, lambda x: (x >> 3) & 1)),
             ("core1_pc", 30000, None)]
    bad = []
    for sig, before, w in cases:
        rc, out, err = dq("lastchange", TA, "--registry", REG, "--signal", sig, "--before", before)
        l = next((x for x in out.split("\n") if x.startswith("lastchange ")), "")
        if w is None:
            ok = rc == 0 and re.match(r"^lastchange %s before %d: none " % (re.escape(sig), before), l)
        else:
            m = re.match(r"^lastchange %s before %d: cycle (\d+) ([0-9A-F]+) -> ([0-9A-F]+)$" % (re.escape(sig), before), l)
            ok = rc == 0 and m and (int(m.group(1)), int(m.group(2), 16), int(m.group(3), 16)) == w
        if not ok:
            bad.append("%s before %d: %r want %s" % (sig, before, l, w))
    res(not bad and cases[0][2] == (13487, 9, 7) and cases[1][2] == (13498, 7, 8) and cases[2][2] == (13497, 0, 1),
        "t06-lastchange", "; ".join(bad)[:300])

    # ---- t07 VCD of a window with internal signals: read back = the table
    SIGS = "core0_pc,ext[3],core0_tick,core0_isr,core0_crc_ok"
    vcd = os.path.join(A.tmp, "w.vcd")
    if os.path.exists(vcd):
        os.remove(vcd)
    rc, out, err = dq("vcd", TA, "--registry", REG, "--from", 13480, "--to", 13520, "--signals", SIGS, "--out", vcd, "--period", 25)
    rc2, out2, _ = dq("table", TA, "--registry", REG, "--from", 13480, "--to", 13520, "--signals", SIGS)
    names, rows, _ = parse_table(out2)
    bad = []
    try:
        ids, cur, t_now, seen = {}, {}, None, {}
        for l in open(vcd):
            l = l.strip()
            m = re.match(r"^\$var wire (\d+) (\S+) (\S+)(?: \[\d+:\d+\])? \$end$", l)
            if m:
                ids[m.group(2)] = (m.group(3), int(m.group(1)))
            elif l.startswith("#"):
                if t_now is not None:
                    seen[t_now] = dict(cur)
                t_now = int(l[1:])
            elif l and l[0] in "01" and l[1:] in ids:
                cur[ids[l[1:]][0]] = int(l[0])
            elif l.startswith("b"):
                v, i = l[1:].split()
                cur[ids[i][0]] = int(v, 2)
        vn = sorted(x[0] for x in ids.values())
        if len(vn) != 5:
            bad.append("vars %s" % vn)
        for c in range(13480, 13521):
            s = seen.get(c * 25)
            if s is None:
                bad.append("no time %d" % (c * 25))
                break
            got = [s.get(re.sub(r"[\[\]]", "_", nm)) for nm in names]
            if got != rows[c]:
                bad.append("cycle %d: vcd %s table %s" % (c, got, rows[c]))
                break
    except Exception as ex:  # a missing or unreadable file is a failed test, reported
        bad.append("vcd not readable: %r" % ex)
    res(rc == 0 and rc2 == 0 and not bad and len(rows) == 41, "t07-vcd", "rc=%d %s" % (rc, "; ".join(bad)[:300]))

    # ---- t08 address -> firmware line through the assembler listing
    src_lines = open(SRC).read().split("\n")
    bad = []
    for a, word, text in EXP["line"]:
        a = int(a, 16)
        rc, out, err = dq("line", "--listing", LST, "--pc", "0x%02X" % a)
        l = next((x for x in out.split("\n") if x.startswith("line ")), "")
        m = re.match(r"^line ([0-9A-F]{2}) ([0-9A-F]{4}) (\S+):(\d+) \| (.*)$", l)
        if not (rc == 0 and m and int(m.group(1), 16) == a and m.group(2) == word and m.group(3).endswith("uart_rx.s")):
            bad.append("%02X: %r" % (a, l))
            continue
        ln = int(m.group(4))
        mnem = text.split("_")[0]
        code = src_lines[ln - 1].split(";")[0]
        if mnem not in code.split() or " ".join(code.split()) not in " ".join(m.group(5).split()):
            bad.append("%02X: line %d is %r, listing text %r" % (a, ln, src_lines[ln - 1][:40], text))
    rc, out, err = dq("line", "--listing", LST, "--pc", "0x1F")
    res(not bad and len(EXP["line"]) == 31 and rc != 0, "t08-line", "31 addresses; beyond the program rc=%d; %s" % (rc, "; ".join(bad)[:300]))

    # ---- t09 the table with the firmware column, and the tape's program against the listing
    rc, out, err = dq("table", TA, "--registry", REG, "--from", 13494, "--to", 13513, "--signals", "core0_pc", "--listing", LST)
    names, rows, texts = parse_table(out)
    lst = {int(a, 16): (w, t) for a, w, t in EXP["line"]}
    bad = []
    for c in range(13494, 13514):
        pcv = PROBE["TA"][0]["p0"][c + 17]
        tx = texts.get(c, "")
        if not (tx.startswith("%02X %s " % (pcv, lst[pcv][0])) and lst[pcv][1].split("_")[0] in tx.split()):
            bad.append("cycle %d pc %02X: %r" % (c, pcv, tx))
    pl = next((l for l in out.split("\n") if l.startswith("# dq listing:")), "")
    res(rc == 0 and not bad and "31/31" in pl, "t09-table-firmware-column", "%s; %s" % (pl[:120], "; ".join(bad)[:200]))

    # ---- t10 the RX FIFO: pushes (cycle, word) and host pops
    for k in ("TA", "T0"):
        t, _ = TAPE[k]
        rc, out, err = dq("rx", DIRS[k] + "/tape.words", "--registry", REG, "--core", 0)
        push = [l.split() for l in out.split("\n") if l.startswith("push ")]
        pop = [l.split() for l in out.split("\n") if l.startswith("pop ")]
        wp = [(int(x[1]), int(x[2])) for x in EXP["push"] if x[0] == k]
        ww = [int(x[2], 16) for x in EXP["word"] if x[0] == k]
        pops_tape = [c for c, o in t.ops if o[0] == 4 and o[1] >> 8 == 0]
        res_json = json.load(open(DIRS[k] + "/result.json"))["pops"]
        g_push = [(int(x[1]), int(x[2]), int(x[3], 16)) for x in push]
        g_pop = [(int(x[1]), int(x[2]), int(x[3], 16)) for x in pop]
        ok = (rc == 0 and g_push == [(i, c, ww[i]) for i, c in wp] and ww == res_json
              and g_pop == [(i, c, ww[i]) for i, c in enumerate(pops_tape)] and len(g_push) == 18)
        res(ok, "t10-rx-" + k, "rc=%d pushes=%d pops=%d first push %s" % (rc, len(g_push), len(g_pop), g_push[:1]))

    # ---- t11 refusals and a tape whose replay mismatches
    rc, out, err = dq("table", TA, "--registry", REG, "--from", 10, "--to", 12, "--signals", "no_such_signal")
    res(rc != 0 and not parse_table(out)[1] and "no_such_signal" in out + err, "t11-unknown-signal", "rc=%d" % rc)
    rc, out, err = dq("table", TA, "--registry", REG, "--from", E_TA - 2, "--to", E_TA, "--signals", "core0_pc")
    res(rc != 0 and not parse_table(out)[1], "t11-cycle-beyond-the-tape", "rc=%d %s" % (rc, result_line(out)[:120]))
    reg2 = os.path.join(A.tmp, "registry-other.txt")
    open(reg2, "w").write("0x12345678 hw-commit=none tape-format=0x001 source=test\n")
    rc, out, err = dq("table", TA, "--registry", reg2, "--from", 10, "--to", 12, "--signals", "core0_pc")
    res(rc != 0 and result_line(out).startswith("DQ RESULT REFUSED") and not parse_table(out)[1], "t11-id-not-registered",
        "rc=%d %s" % (rc, result_line(out)[:120]))
    t, words = TAPE["TA"]
    cp1 = t.cps[1]                       # the checkpoint of cycle 8192
    wi = next(i for i, c, nm in t.recs if nm == "CHECKPOINT" and c == cp1[0])
    bad_words = list(words)
    bad_words[wi + 2] ^= 1
    bad_tape = os.path.join(A.tmp, "ta-cpflip.words")
    open(bad_tape, "w").write("".join("%04X\n" % x for x in bad_words))
    rc, out, err = dq("table", bad_tape, "--registry", REG, "--from", 13494, "--to", 13499, "--signals", "core0_pc")
    rl = result_line(out)
    res(rc != 0 and rl.startswith("DQ RESULT MISMATCH") and "first=misr@8192" in rl, "t11-checkpoint-mismatch",
        "rc=%d %s" % (rc, rl[:200]))

    # ---- t12 one pin record moved (an edited input stream, said so in the output)
    rc, out, err = dq("table", TA, "--registry", REG, "--from", 13494, "--to", 13499, "--signals", "ext[3],core0_pc",
                      "--move-pin", "13497:13496")
    names, rows, _ = parse_table(out)
    rl = result_line(out)
    res(rows.get(13495, [9])[0] == 0 and rows.get(13496, [9])[0] == 1 and "edited=move-pin:13497:13496" in rl
        and any(l.startswith("# dq EDITED INPUT") for l in out.split("\n")), "t12-move-pin", "rc=%d %s" % (rc, rl[:200]))
    rc, out, err = dq("table", TA, "--registry", REG, "--from", 13494, "--to", 13499, "--signals", "ext[3]", "--move-pin", "13495:13496")
    res(rc != 0 and not parse_table(out)[1], "t12-move-pin-no-record", "rc=%d" % rc)
    rc, out, err = dq("table", TA, "--registry", REG, "--from", 13494, "--to", 13499, "--signals", "ext[3]", "--move-pin", "13497:13483")
    res(rc != 0 and not parse_table(out)[1], "t12-move-pin-onto-another-record", "rc=%d" % rc)

    # ---- t13 the comparison of two tapes (decoded records; no replay)
    rc, out, err = dq("cmp", T0, TA)
    got = {l.split()[1]: l.split()[2] for l in out.split("\n") if l.startswith("cmp ") and len(l.split()) == 3}
    want = {x[2]: x[3] for x in EXP["cmp"] if x[2] != "words_differ"}
    want["one_cycle_later_in_B"] = want.pop("one_cycle_later_in_TA")
    bad = ["%s: tool %s want %s" % (k, got.get(k), v) for k, v in want.items() if got.get(k) != v]
    res(rc == 0 and not bad, "t13-cmp", "; ".join(bad)[:300] or "keys %d" % len(want))

    # ---- t14 the text waveform: 1-bit rows decode back to the table
    rc, out, err = dq("wave", TA, "--registry", REG, "--from", 13490, "--to", 13519, "--signals", "ext[3],core0_tick,core0_pc",
                      "--cell", 3)
    rc2, out2, _ = dq("table", TA, "--registry", REG, "--from", 13490, "--to", 13519, "--signals", "ext[3],core0_tick,core0_pc")
    names, rows, _ = parse_table(out2)
    wl = {l.split()[0]: l for l in out.split("\n") if l.split()[:1] and l.split()[0] in ("ext[3]", "core0_tick", "core0_pc")}
    bad = []
    for j, nm in enumerate(("ext[3]", "core0_tick")):
        l = wl.get(nm, "")
        body = l[len(l) - 90:] if len(l) >= 90 else ""
        bits = [1 if body[3 * i + 2] == "-" else 0 for i in range(30)] if body else []
        if bits != [rows[c][j] for c in range(13490, 13520)] or not set(body) <= set("_-/\\"):
            bad.append("%s: %r" % (nm, l))
    pcs = wl.get("core0_pc", "")
    for v in ("07", "08", "09", "0A", "0D", "0E", "0F", "10", "01"):
        if "|" + v not in pcs:
            bad.append("core0_pc row lacks |%s" % v)
    res(rc == 0 and not bad and len(rows) == 30, "t14-wave", "rc=%d %s" % (rc, "; ".join(bad)[:300]))
except Exception as e:  # noqa: BLE001
    import traceback
    res(False, "crashed", "%s: %s at line %d of the test script; the tests after it were not run"
        % (type(e).__name__, e, traceback.extract_tb(e.__traceback__)[-1].lineno))

print("DQTEST SUMMARY ok=%d fail=%d exe=%s" % (n_ok, n_fail, A.dq))
sys.exit(0 if n_fail == 0 else 1)
