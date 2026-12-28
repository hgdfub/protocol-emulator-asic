#!/usr/bin/env python3
"""Tests of tools/r4/r4flops.py (the candidate set) and tools/r4/r4gen.py (the injector generator), W11-R4.
Needs the product netlist (not in git as a plain file): R4_NETLIST or docs/plans/w11/r4/_work/nl/netlist.v
(extracted from the hardening pack in git; its sha256 is the one flops.tsv names). Run under hostguard:
  tools/hostguard/hostguard.sh /usr/bin/python3 -I tools/r4/tests/test_gen.py
Expected values are recomputed here from the netlist text and the written rules, not taken from the tools.
Last line 'R4GENTEST SUMMARY pass=N fail=M'."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PKG = os.path.join(REPO, "docs/plans/w11/r4")
CAND = os.path.join(PKG, "candidates")
NL = os.environ.get("R4_NETLIST", os.path.join(PKG, "_work/nl/netlist.v"))
PVIEW = os.path.join(REPO, "docs/plans/w7-a3/P/protoemu_chip.v")
FLOPS_TOOL = os.environ.get("R4FLOPS_TOOL", os.path.join(HERE, "..", "r4flops.py"))
GEN_TOOL = os.environ.get("R4GEN_TOOL", os.path.join(HERE, "..", "r4gen.py"))
PY = [sys.executable, "-I"]
res = []
RULES = (("u_boundary$core0_", "core0"), ("u_boundary$core1_", "core1"), ("u_boundary$core2_", "core2"),
         ("u_host_if$", "host_if"), ("u_recorder$", "recorder"), ("u_trace$", "recorder"), ("u_reset_sync$", "timing"),
         ("u_boundary$chip_cycle", "timing"), ("chip_sync1", "pads"), ("chip_sync2", "pads"),
         ("u_boundary$chip_osel_", "pads"), ("u_boundary$chip_rbv", "pads"), ("u_boundary$chip_rbe", "pads"),
         ("u_boundary$chip_vis_prev", "pads"), ("u_boundary$chip_listen_en", "pads"))


def check(name, ok, why=""):
    res.append(bool(ok))
    print(f"R4GENTEST {'ok ' if ok else 'BAD'} {name}" + (f": {why}" if why and not ok else ""))


def run(tool, *args):
    r = subprocess.run(PY + [tool] + list(args), capture_output=True, text=True, timeout=900)
    return r.returncode, r.stdout + r.stderr


def rows(path):
    return [l.rstrip("\n").split("\t") for l in open(path) if l.strip() and not l.startswith("#")]


def main():
    if not os.path.exists(NL):
        check(f"the netlist {NL} is there", False)
        print("R4GENTEST SUMMARY pass=0 fail=1")
        return 1
    committed = os.path.join(CAND, "flops.tsv")
    fl = rows(committed)
    text = open(NL).read()
    with tempfile.TemporaryDirectory() as t:
        out = os.path.join(t, "flops.tsv")
        rc, o = run(FLOPS_TOOL, "flops", "--netlist", NL, "--pview", PVIEW, "--out", out)
        check("G1 flops.tsv regenerated from the netlist = candidates/flops.tsv, byte for byte",
              rc == 0 and os.path.exists(out) and open(out, "rb").read() == open(committed, "rb").read(), o[-300:])
        # independent count: every instance of a cell whose type starts with a sequential prefix of the library
        inst = re.findall(r"^\s*(sg13cmos5l_(?:dfrbp|sdf|dl(?!ygate)|lgcp|slgcp)\w*)\s+(\S+)\s*\(", text, re.M)
        names = sorted((n for _, n in inst), key=lambda s: s.encode())
        check("G2 every sequential cell of the netlist is in the file, once, in byte order (3129 D flip-flops, nothing else)",
              len(inst) == 3129 and {c for c, _ in inst} == {"sg13cmos5l_dfrbpq_1"} and [r[1] for r in fl] == names
              and [int(r[0]) for r in fl] == list(range(3129)), f"{len(inst)} {sorted({c for c, _ in inst})}")
        qs = dict(re.findall(r"^\s*sg13cmos5l_dfrbpq_1\s+(\S+)\s*\((?:[^;]*?)\.Q\(\s*(\S+?)\s*\)", text, re.M | re.S))
        check("G3 every flip-flop's Q net in the file is the net on its Q pin in the netlist",
              len(qs) == 3129 and all(qs.get(r[1]) == r[3] for r in fl), str([(r[1], r[3], qs.get(r[1])) for r in fl if qs.get(r[1]) != r[3]][:3]))
        mac = re.findall(r"^\s*(RM_IHPSG13_\w+)\s+(\S+)\s*\(", text, re.M)
        head = open(committed).read().split("\n")[1]
        check("G4 the four memory macros are named in the header and are not candidates",
              sorted(mac) == [("RM_IHPSG13_1P_256x16_c2_bm_bist", "\\core.prog_sram_0"), ("RM_IHPSG13_1P_256x16_c2_bm_bist", "\\core.prog_sram_1"),
                              ("RM_IHPSG13_1P_256x16_c2_bm_bist", "\\core.prog_sram_2"), ("RM_IHPSG13_1P_512x16_c2_bm_bist", "\\core.rec_sram")]
              and all(n in head for _, n in mac), str(mac))

        def region(src):
            for pre, reg in RULES:
                if src.startswith(pre):
                    return reg
            return "other"
        bad = [r for r in fl if r[5] in ("direct", "alias", "recoded") and region(r[6].split("[")[0].split(" ")[0]) != r[4]]
        none = [r for r in fl if r[5] == "none"]
        cnt = {}
        for r in fl:
            cnt[r[4]] = cnt.get(r[4], 0) + 1
        check("G5 the region of every attributed flip-flop follows the prefix table; unattributed ones are 'other'; counts",
              not bad and all(r[4] == "other" for r in none) and len(none) == 7 and sum(cnt.values()) == 3129
              and set(cnt) <= {"core0", "core1", "core2", "host_if", "recorder", "timing", "pads", "other"}, f"{bad[:3]} {cnt}")
        pv = open(PVIEW).read()
        regs = dict((m.group(2), int(m.group(1) or 0) + 1) for m in re.finditer(r"^\s*reg\s+(?:\[(\d+):0\]\s+)?(\S+?);", pv, re.M))
        direct = [r for r in fl if r[5] in ("direct", "alias")]
        seen = {}
        for r in direct:
            m = re.fullmatch(r"(.+)\[(\d+)\]", r[6])
            seen.setdefault(m.group(1), set()).add(int(m.group(2)))
        over = [(k, sorted(v)) for k, v in seen.items() if k not in regs or max(v) >= regs[k]]
        rec = [r for r in fl if r[5] == "recoded"]
        dup = len(direct) - sum(len(v) for v in seen.values())
        check("G6 every direct or alias attribution names an existing bit of a source register, no bit twice",
              not over and dup == 0, f"{over[:3]} dup={dup}")
        for row, key, fz in (("A", "W-06b.8N1.3M.p25", "w10gl-s6c-p01-20261219t062659z"), ("B", "W-09.m0.lsb.w8.p20", "w10gl-s6b-p06-20261218t231112z")):
            d = os.path.join(REPO, "docs/plans/w9/w10gl/raw", fz, "out/gl/runs", key)
            gv = json.load(open(os.path.join(d, "glrec", "glverdict.json")))
            c = rows(os.path.join(CAND, f"cycles-{row}.tsv"))
            fzl = [r for r in rows(os.path.join(PKG, "rows-frozen.tsv")) if r[0] == row]
            check(f"G7.{row} cycles file = the frozen run's R and e; rows.tsv and rows-frozen.tsv name the row and that run",
                  len(c) == 1 and c[0][0] == key and int(c[0][1]) == gv["R"] and int(c[0][2]) == gv["e"]
                  and int(c[0][3]) == gv["R"] and int(c[0][4]) == gv["R"] + gv["e"] - 1 and int(c[0][5]) == gv["e"]
                  and [r for r in rows(os.path.join(CAND, "rows.tsv")) if r[0] == row] == [[row, key, f"cycles-{row}.tsv"]]
                  and fzl == [[row, key, os.path.relpath(d, REPO)]], f"{c} {fzl}")
        sums = dict(reversed(l.split()) for l in open(os.path.join(CAND, "SHA256SUMS")))
        check("G8 SHA256SUMS covers the four candidate files and holds",
              sorted(sums) == ["cycles-A.tsv", "cycles-B.tsv", "flops.tsv", "rows.tsv"]
              and all(hashlib.sha256(open(os.path.join(CAND, n), "rb").read()).hexdigest() == h for n, h in sums.items()))
        rc, o = run(FLOPS_TOOL, "find", "--flops", committed, "u_recorder$rec_misr[0]")
        want = [r for r in fl if r[6] == "u_recorder$rec_misr[0]"]
        check("G9 find names the one flip-flop of a register bit", rc == 0 and len(want) == 1 and f"index={want[0][0]} inst={want[0][1]} " in o, o)
        # ---- the injector generator
        gen = {}
        for form in ("port", "net"):
            p = os.path.join(t, f"inj.{form}.v")
            rc, o = run(GEN_TOOL, "--flops", committed, "--form", form, "--out", p)
            gen[form] = open(p).read() if rc == 0 and os.path.exists(p) else ""
        rc, o = run(GEN_TOOL, "--flops", committed, "--form", "port", "--out", os.path.join(t, "again.v"))
        check("G10 the generator is deterministic", gen["port"] and open(os.path.join(t, "again.v")).read() == gen["port"])
        ok = True
        why = ""
        for form in ("port", "net"):
            g = gen[form]
            rd = re.findall(r"^\s*(\d+): begin p = (\S+); n = (\S+ ?); iq = (\S+); end$", g, re.M)
            fr = re.findall(r"^\s*(\d+): if \(val\) force (\S+ ?) = 1'b1; else force (\S+ ?) = 1'b0;$", g, re.M)
            rl = re.findall(r"^\s*(\d+): release (\S+ ?);$", g, re.M)
            sn = re.findall(r"^\s*st\[(\d+)\] = (\S+);$", g, re.M)
            for i, r in enumerate(fl):
                port, net, state = f"tb_host.dut.{r[1]}.Q", f"tb_host.dut.{r[3]}" + (" " if r[3].startswith("\\") else ""), f"tb_host.dut.{r[1]}.int_fwire_IQ"
                tgt = port if form == "port" else net
                if not (len(rd) == len(fr) == len(rl) == len(sn) == 3129 and rd[i] == (str(i), port, net, state)
                        and fr[i] == (str(i), tgt, tgt) and rl[i] == (str(i), tgt) and sn[i] == (str(i), state)):
                    ok, why = False, f"{form} site {i}: {rd[i] if i < len(rd) else None} {fr[i] if i < len(fr) else None}"
                    break
        check("G11 both forms: for every flip-flop index the read, force, release and snapshot lines name that flip-flop's "
              "state, port and net; the force and release name the form's target only", ok, why)
        check("G12 the injector forces constants only, waits for the cycle before, acts after #0, and never names a seed",
              all("force" not in l or re.search(r"= 1'b[01];", l) for l in gen["port"].splitlines() if re.match(r"\s*\d+: if", l))
              and "while (tb_host.cyc !== cyc - 1) @(posedge tb_host.clk);\n      #0;\n      rd(site, p0, n0, v);" in gen["port"]
              and "@(posedge tb_host.clk);\n        #0;\n        rel(site);" in gen["port"] and "seed" not in gen["port"])
    print(f"R4GENTEST SUMMARY pass={sum(res)} fail={len(res) - sum(res)}")
    return 0 if all(res) else 1


if __name__ == "__main__":
    sys.exit(main())
