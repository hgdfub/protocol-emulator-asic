#!/usr/bin/env python3
"""Stream filter of the tb_host dump (docs/plans/w11/judge-b2/PROFILE.md §0.6): keep every line except the changes of
the clock after the anchor (the last rise of the reset synchronizer's output: tb_host.rs_sync_mon or
u_reset_sync$rs_sync; time 0 if the dump has none) plus keep_ns. adapter.pad_wave needs the clock only to place edge 0
(the second rising edge after the last rst_n rise); a 120 ms row would otherwise carry ~10^7 clock changes.
Time lines with no kept change are dropped, except the last one (the dump's end time).
usage: vcdthin.py SRC DST [--keep-ns N]; prints 'VCDTHIN kept=.. dropped=.. anchor_ps=..'. Standard library only."""
import re
import sys

UNITS_PS = {"s": 10**12, "ms": 10**9, "us": 10**6, "ns": 10**3, "ps": 1, "fs": 0}


def _header(f):
    head = []
    for line in f:
        head.append(line)
        if "$enddefinitions" in line:
            break
    return head


def _ids(head, clock):
    text = "".join(head)
    m = re.search(r"\$timescale\s+(\d+)\s*([a-z]+)\s+\$end", text)
    if not m or not UNITS_PS.get(m.group(2)):
        raise ValueError("no $timescale in ps..s")
    ts = int(m.group(1)) * UNITS_PS[m.group(2)]
    clk, anchor, scope = set(), set(), []
    for tok in re.finditer(r"\$scope\s+\w+\s+(\S+)\s+\$end|\$upscope\s+\$end|\$var\s+\w+\s+(\d+)\s+(\S+)\s+(\S+)", text):
        if tok.group(1):
            scope.append(tok.group(1))
        elif tok.group(0).startswith("$upscope"):
            scope = scope[:-1]
        else:
            ident, name = tok.group(3), tok.group(4)
            if scope == ["tb_host"] and name == clock:
                clk.add(ident)
            if (scope == ["tb_host"] and name == "rs_sync_mon") or name.lstrip("\\") == "u_reset_sync$rs_sync":
                anchor.add(ident)
    if not clk:
        raise ValueError(f"no {clock} in scope tb_host")
    return ts, clk, anchor


def _ident(line):
    if line[0] in "bBrR":
        return line.split()[-1]
    if line[0] in "01xXzZ":
        return line[1:]
    return None


def thin(src, dst, clock="clk", keep_ns=1000):
    with open(src) as f:
        head = _header(f)
        ts, clk, anchor = _ids(head, clock)
        t = a_t = 0
        for line in f:
            s = line.strip()
            if s.startswith("#"):
                t = int(s[1:])
            elif s and _ident(s) in anchor and s[0] == "1":
                a_t = t
    limit = a_t + keep_ns * 1000 // ts
    kept = dropped = 0
    with open(src) as f, open(dst, "w") as g:
        _header(f)
        g.writelines(head)
        pending, t = None, 0
        for line in f:
            s = line.strip()
            if not s:
                continue
            if s.startswith("#"):
                pending, t = s, int(s[1:])
                continue
            if not s.startswith("$") and _ident(s) in clk and t > limit:
                dropped += 1
                continue
            if pending is not None:
                g.write(pending + "\n")
                pending = None
            g.write(s + "\n")
            kept += 1
        if pending is not None:
            g.write(pending + "\n")
    return {"kept": kept, "dropped": dropped, "anchor_ps": a_t * ts}


if __name__ == "__main__":
    a = sys.argv[1:]
    keep = 1000
    if "--keep-ns" in a:
        i = a.index("--keep-ns")
        keep = int(a[i + 1])
        a = a[:i] + a[i + 2:]
    r = thin(a[0], a[1], "clk", keep)
    print(f"VCDTHIN kept={r['kept']} dropped={r['dropped']} anchor_ps={r['anchor_ps']}")
