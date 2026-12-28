#!/usr/bin/env python3
"""W11-R4 candidate set: every flip-flop of the gate-level netlist, its region, and the cycles of a row.

  r4flops.py flops  --netlist NL.v --pview P.v --out flops.tsv
  r4flops.py cycles --key KEY --rundir FROZEN_RUN_DIR --out FILE     (one row's recorded span, from its tape)
  r4flops.py find   --flops flops.tsv REG[BIT]                        (the flip-flop of a source register bit)
  r4flops.py sums   DIR                                               (writes DIR/SHA256SUMS over *.tsv)

How the flip-flops are found. The netlist is a flat structural Verilog file (one module, cell instances
'CELLTYPE NAME ( .PIN(NET), ... );'). A cell is a state element if its type is one of SEQ_PREFIXES of the
sg13cmos5l library (D flip-flops dfrbp*, scan flip-flops sdf*, latches dl*, clock gates lgcp/slgcp): every such
instance is listed; anything else of that kind than a flip-flop makes the tool stop (the fault model is about
flip-flops; a latch would have to be reported as a limit). Hard macros (RM_IHP*) are counted and listed in the
header: their bits are not candidates. Order: instance name, byte order. Index = position in that order, from 0.

Region of a flip-flop (the grouping rule; by the source hierarchy). The netlist was synthesized from the flat
Hardcaml view P.v, whose 433 registers all carry their unit's name. The flip-flop's Q net is named
'\\core.NAME[BIT]' after a signal NAME of P.v:
  direct     NAME is a register of P.v: the flip-flop is NAME[BIT].
  alias      NAME is a wire of P.v that an 'assign' chain of plain names, bit or part selects and concatenations
             leads to one register bit: the flip-flop is that bit.
  expr       NAME is a wire defined by another expression (synthesis kept the name of a mux output for a few
             registers): the registers named in that expression, followed two assigns deep, are collected; if
             they all lie in one region, that is the flip-flop's region; the registers are listed.
  recoded    NAME is a register of P.v but BIT is beyond its width (synthesis re-encoded a state register with
             more bits): the region of NAME. Every flip-flop named after such a register is marked recoded, also
             one whose net name carries an index inside the source width: none of them is a source bit.
  none       no source name (a net such as _00378_), or the collected registers lie in several regions: region
             'other', marked 'unattributed'.
The region of a register is given by its name, first match:
  core0, core1, core2   u_boundary$core0_ / core1_ / core2_   (the core with its bit engine, FIFOs, configuration
                        registers and, for core0, the shadow unit)
  host_if               u_host_if$
  recorder              u_recorder$ and u_trace$              (recorder, its queue and the trace port serializer)
  timing                u_reset_sync$, u_boundary$chip_cycle  (reset synchronizer, the cycle counter)
  pads                  chip_sync1, chip_sync2, u_boundary$chip_osel_, chip_rbv, chip_rbe, chip_vis_prev,
                        chip_listen_en                        (input synchronizers, crossbar selects, readback)
  other                 everything else (divergence latch and its divider, event flags, op-reject flag, scrub
                        address) and the unattributed flip-flops
Standard library only."""
import argparse
import gzip
import hashlib
import json
import os
import re
import sys

SEQ_PREFIXES = ("sg13cmos5l_dfrbp", "sg13cmos5l_sdf", "sg13cmos5l_dl", "sg13cmos5l_lgcp", "sg13cmos5l_slgcp")
NOT_SEQ = ("sg13cmos5l_dlygate",)                       # delay buffers: combinational
FLOP_TYPES = ("sg13cmos5l_dfrbpq_1", "sg13cmos5l_dfrbpq_2", "sg13cmos5l_dfrbp_1", "sg13cmos5l_dfrbp_2")
REGIONS = ("core0", "core1", "core2", "host_if", "recorder", "timing", "pads", "other")
REGION_RULES = (("u_boundary$core0_", "core0"), ("u_boundary$core1_", "core1"), ("u_boundary$core2_", "core2"),
                ("u_host_if$", "host_if"), ("u_recorder$", "recorder"), ("u_trace$", "recorder"),
                ("u_reset_sync$", "timing"), ("u_boundary$chip_cycle", "timing"),
                ("chip_sync1", "pads"), ("chip_sync2", "pads"), ("u_boundary$chip_osel_", "pads"),
                ("u_boundary$chip_rbv", "pads"), ("u_boundary$chip_rbe", "pads"), ("u_boundary$chip_vis_prev", "pads"),
                ("u_boundary$chip_listen_en", "pads"))
IDENT = r"[A-Za-z_][A-Za-z0-9_$]*"


class Bad(Exception):
    pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def region_of_reg(name):
    for pre, reg in REGION_RULES:
        if name.startswith(pre):
            return reg
    return "other"


def parse_netlist(path):
    """-> (flops [(inst, celltype, qnet)], other sequential cells [(inst, type)], macros [(inst, type)])"""
    text = open(path).read()
    flops, others, macros = [], [], []
    rx = re.compile(r"^\s*(sg13cmos5l_[a-z0-9_]+|RM_IHP[A-Za-z0-9_]+)\s+(\\\S+\s|" + IDENT + r")\s*\((.*?)\);", re.S | re.M)
    for m in rx.finditer(text):
        typ, inst, body = m.group(1), m.group(2).strip(), m.group(3)
        if typ.startswith("RM_IHP"):
            macros.append((inst, typ))
            continue
        if not typ.startswith(SEQ_PREFIXES) or typ.startswith(NOT_SEQ):
            continue
        if typ not in FLOP_TYPES:
            others.append((inst, typ))
            continue
        q = re.search(r"\.Q\s*\(\s*(.*?)\s*\)", body, re.S)
        if not q or not q.group(1):
            raise Bad(f"flip-flop {inst}: no Q net")
        flops.append((inst, typ, q.group(1)))
    names = [f[0] for f in flops]
    if len(set(names)) != len(names):
        raise Bad("duplicate flip-flop instance names")
    flops.sort(key=lambda f: f[0].encode())
    return flops, others, macros


class PView:
    def __init__(self, path):
        self.regs, self.wires, self.assigns = {}, {}, {}
        text = open(path).read()
        for m in re.finditer(r"^\s*(reg|wire)\s*(?:\[(\d+):0\])?\s*(" + IDENT + r")\s*;", text, re.M):
            (self.regs if m.group(1) == "reg" else self.wires)[m.group(3)] = int(m.group(2)) + 1 if m.group(2) else 1
        for m in re.finditer(r"^\s*assign\s+(" + IDENT + r")\s*=\s*([^;]+);", text, re.M):
            self.assigns[m.group(1)] = " ".join(m.group(2).split())
        self._memo = {}

    def width(self, tok):
        """width of a concatenation element, or None"""
        m = re.fullmatch(r"(\d+)'[bhdo][0-9a-fA-FxzXZ_]+", tok)
        if m:
            return int(m.group(1))
        m = re.fullmatch(r"(" + IDENT + r")\[(\d+):(\d+)\]", tok)
        if m:
            return int(m.group(2)) - int(m.group(3)) + 1
        if re.fullmatch(IDENT + r"\[\d+\]", tok):
            return 1
        if re.fullmatch(IDENT, tok):
            return self.regs.get(tok) or self.wires.get(tok)
        return None

    def bit(self, name, bit, depth=0):
        """-> ('reg', (REG, BIT)) | ('const', None) | ('expr', NAME) | ('unknown', NAME)"""
        key = (name, bit)
        if key in self._memo:
            return self._memo[key]
        r = self._bit(name, bit, depth)
        self._memo[key] = r
        return r

    def _bit(self, name, bit, depth):
        if depth > 64:
            return ("unknown", name)
        if name in self.regs:
            return ("reg", (name, bit)) if bit < self.regs[name] else ("unknown", name)
        rhs = self.assigns.get(name)
        if rhs is None:
            return ("unknown", name)
        return self._expr_bit(rhs, bit, depth, name)

    def _expr_bit(self, rhs, bit, depth, name):
        rhs = rhs.strip()
        if re.fullmatch(IDENT, rhs):
            return self.bit(rhs, bit, depth + 1)
        m = re.fullmatch(r"(" + IDENT + r")\[(\d+):(\d+)\]", rhs)
        if m:
            return self.bit(m.group(1), int(m.group(3)) + bit, depth + 1)
        m = re.fullmatch(r"(" + IDENT + r")\[(\d+)\]", rhs)
        if m:
            return self.bit(m.group(1), int(m.group(2)), depth + 1) if bit == 0 else ("unknown", name)
        if re.fullmatch(r"\d+'[bhdo][0-9a-fA-FxzXZ_]+", rhs):
            return ("const", None)
        if rhs.startswith("{") and rhs.endswith("}") and rhs.count("{") == 1:
            parts = [p.strip() for p in rhs[1:-1].split(",")]
            ws = [self.width(p) for p in parts]
            if all(w is not None for w in ws):
                lo = 0
                for p, w in zip(reversed(parts), reversed(ws)):
                    if lo <= bit < lo + w:
                        return self._expr_bit(p, bit - lo, depth, name)
                    lo += w
                return ("unknown", name)
        return ("expr", name)

    def regs_of_expr(self, name, levels=2):
        """the registers named in NAME's defining expression, wires followed 'levels' assigns deep"""
        out, seen, todo = set(), set(), [(name, 0)]
        while todo:
            n, d = todo.pop()
            if n in seen:
                continue
            seen.add(n)
            if n in self.regs:
                out.add(n)
                continue
            rhs = self.assigns.get(n)
            if rhs is None or d > levels:
                continue
            for t in re.findall(r"(?<![0-9'])\b" + IDENT, rhs):
                if t in self.regs or t in self.wires:
                    todo.append((t, d + 1))
        return sorted(out)


def attribute(qnet, pv):
    """-> (region, how, source text)"""
    m = re.fullmatch(r"\\core\.(.+?)(?:\[(\d+)\])?", qnet)
    if not m:
        return "other", "none", "unattributed:no-source-name"
    name, bit = m.group(1), int(m.group(2) or 0)
    if name in pv.regs and bit >= pv.regs[name]:
        # a state register that synthesis re-encoded with more bits than the source has: the unit is known by name
        return region_of_reg(name), "recoded", f"{name}{{re-encoded bit {bit}, source width {pv.regs[name]}}}"
    kind, v = pv.bit(name, bit)
    if kind == "reg":
        how = "direct" if v[0] == name else "alias"
        return region_of_reg(v[0]), how, f"{v[0]}[{v[1]}]"
    if kind == "expr":
        rs = pv.regs_of_expr(v)
        regions = sorted(set(region_of_reg(r) for r in rs))
        if len(regions) == 1:
            return regions[0], "expr", ",".join(rs[:6]) + (",..." if len(rs) > 6 else "")
        return "other", "none", "unattributed:" + ("no-register" if not rs else "regions=" + "+".join(regions))
    return "other", "none", f"unattributed:{kind}"


def cmd_flops(a):
    flops, others, macros = parse_netlist(a.netlist)
    if others:
        raise Bad(f"{len(others)} state elements that are not D flip-flops, first {others[:3]}: outside the fault model")
    pv = PView(a.pview)
    rows, count = [], {r: 0 for r in REGIONS}
    how_n = {}
    for i, (inst, typ, q) in enumerate(flops):
        if not re.fullmatch(IDENT, inst):
            raise Bad(f"flip-flop instance name {inst!r} is not a simple identifier")
        region, how, src = attribute(q, pv)
        count[region] += 1
        rows.append((i, inst, typ, q, region, how, src))
    # a re-encoded state register: none of its flip-flops is a source bit, whatever index its net name carries
    recoded = {r[6].split("{")[0] for r in rows if r[5] == "recoded"}
    for k, r in enumerate(rows):
        if r[5] in ("direct", "alias") and r[6].split("[")[0] in recoded:
            rows[k] = r[:5] + ("recoded", f"{r[6].split('[')[0]}{{re-encoded, net named after bit {r[6].split('[')[1][:-1]}}}")
    for r in rows:
        how_n[r[5]] = how_n.get(r[5], 0) + 1
    with open(a.out, "w") as f:
        f.write(f"# W11-R4 flip-flops of the netlist sha256 {sha256_file(a.netlist)}; source view sha256 "
                f"{sha256_file(a.pview)}\n")
        f.write(f"# {len(rows)} flip-flops (every instance of {', '.join(sorted(set(r[2] for r in rows)))}); other "
                f"sequential standard cells: 0; hard macros (not candidates): "
                f"{', '.join(f'{i} {t}' for i, t in sorted(macros))}\n")
        f.write("# regions: " + " ".join(f"{r}={count[r]}" for r in REGIONS) + "; attribution: "
                + " ".join(f"{k}={how_n[k]}" for k in sorted(how_n)) + "\n")
        f.write("# index\tinstance\tcell\tq_net\tregion\thow\tsource\n")
        for r in rows:
            f.write("\t".join(str(x) for x in r) + "\n")
    print(f"R4FLOPS flops={len(rows)} " + " ".join(f"{r}={count[r]}" for r in REGIONS) + " "
          + " ".join(f"{k}={how_n[k]}" for k in sorted(how_n)) + f" macros={len(macros)} out={a.out}")
    return 0


def read_flops(path):
    """-> [dict(index, inst, cell, q, region, how, source)]"""
    out = []
    for l in open(path):
        if l.startswith("#") or not l.strip():
            continue
        p = l.rstrip("\n").split("\t")
        if len(p) != 7:
            raise Bad(f"{path}: a line with {len(p)} columns")
        out.append({"index": int(p[0]), "inst": p[1], "cell": p[2], "q": p[3], "region": p[4], "how": p[5],
                    "source": p[6]})
    if [r["index"] for r in out] != list(range(len(out))):
        raise Bad(f"{path}: indices are not 0..{len(out) - 1} in order")
    if [r["inst"].encode() for r in out] != sorted(r["inst"].encode() for r in out):
        raise Bad(f"{path}: instances are not in byte order")
    return out


def tape_span(rundir):
    """(R, e, end) of a fault-free run directory: R and e from glrec/glverdict.json, end from the pin log"""
    gv = json.load(open(os.path.join(rundir, "glrec", "glverdict.json")))
    end = None
    p = os.path.join(rundir, "pins.txt.gz")
    with (gzip.open(p, "rt") if os.path.exists(p) else open(os.path.join(rundir, "pins.txt"))) as f:
        for l in f:
            if l.startswith("end "):
                end = int(l.split()[1])
    if end is None:
        raise Bad(f"{rundir}: the pin log has no end line")
    return int(gv["R"]), int(gv["e"]), end


def cmd_cycles(a):
    R, e, end = tape_span(a.rundir)
    with open(a.out, "w") as f:
        f.write(f"# W11-R4 cycles of row {a.key}: the recorded span of its fault-free gate-level run (tape cycles "
                f"0..e-1 = bench cycles R..R+e-1; pin log sample n is bench cycle n)\n")
        f.write("# key\tR\te\tfirst_cycle\tlast_cycle\tn_cycles\tsim_cycles\n")
        f.write(f"{a.key}\t{R}\t{e}\t{R}\t{R + e - 1}\t{e}\t{end}\n")
    print(f"R4CYCLES key={a.key} R={R} e={e} first={R} last={R + e - 1} n={e} sim_cycles={end} out={a.out}")
    return 0


def read_cycles(path):
    rows = [l.rstrip("\n").split("\t") for l in open(path) if l.strip() and not l.startswith("#")]
    if len(rows) != 1 or len(rows[0]) != 7:
        raise Bad(f"{path}: one row line with 7 columns wanted")
    k, R, e, first, last, n, sim = rows[0]
    d = {"key": k, "R": int(R), "e": int(e), "first": int(first), "last": int(last), "n": int(n), "sim_cycles": int(sim)}
    if d["first"] != d["R"] or d["last"] != d["R"] + d["e"] - 1 or d["n"] != d["e"] or d["n"] < 1:
        raise Bad(f"{path}: inconsistent span")
    return d


def find_reg(flops, spec):
    m = re.fullmatch(r"(.+?)\[(\d+)\]", spec)
    want = spec if m else spec + "[0]"
    hits = [r for r in flops if r["how"] in ("direct", "alias") and r["source"] == want]
    if len(hits) != 1:
        raise Bad(f"{spec}: {len(hits)} flip-flops attributed to exactly that register bit (one wanted)")
    return hits[0]


def cmd_find(a):
    r = find_reg(read_flops(a.flops), a.reg)
    print(f"R4FIND {a.reg} index={r['index']} inst={r['inst']} q={r['q']} region={r['region']} how={r['how']}")
    return 0


def cmd_sums(a):
    names = sorted(n for n in os.listdir(a.dir) if n.endswith(".tsv"))
    with open(os.path.join(a.dir, "SHA256SUMS"), "w") as f:
        for n in names:
            f.write(f"{sha256_file(os.path.join(a.dir, n))}  {n}\n")
    print(f"R4SUMS {len(names)} files in {a.dir}/SHA256SUMS")
    return 0


def main(argv):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("flops"); p.add_argument("--netlist", required=True); p.add_argument("--pview", required=True)
    p.add_argument("--out", required=True)
    p = sp.add_parser("cycles"); p.add_argument("--key", required=True); p.add_argument("--rundir", required=True)
    p.add_argument("--out", required=True)
    p = sp.add_parser("find"); p.add_argument("--flops", required=True); p.add_argument("reg")
    p = sp.add_parser("sums"); p.add_argument("dir")
    a = ap.parse_args(argv)
    try:
        return {"flops": cmd_flops, "cycles": cmd_cycles, "find": cmd_find, "sums": cmd_sums}[a.cmd](a)
    except Bad as e:
        print(f"R4FLOPS REFUSE {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
