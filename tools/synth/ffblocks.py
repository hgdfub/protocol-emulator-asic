#!/usr/bin/env python3
"""Per-register and per-block flip-flop counts of a synthesized netlist (W4-K step K1, 2026-11-21; W4 plan 定12 ①;
step K3, 2026-11-22: rules d and fsm and the --yosys-log input, main-session ruling 57).

The product Verilog is one flat module (RD-76) whose register names carry their block path (hw/rtl/chip.ml header):
u_reset_sync$..., u_host_if$..., u_recorder$..., u_boundary$core<n>_..., u_boundary$chip_..., chip_sync1/2. This
script reads
  --verilog    the generated Verilog: every `reg [w-1:0] NAME;` (RTL flip-flop bits per register),
  --netlist    a yosys write_json netlist after synthesis (dfflibmap/abc): every flip-flop cell (type sg13cmos5l_s?df*),
  --yosys-log  (optional, K3) the log of the yosys run that wrote the netlist: its FSM report, for rule fsm
and attributes each flip-flop cell exactly once, by the first of these rules that applies:
  q    the register whose name labels its Q net (a non-hidden netname containing the Q bit; RTL register names first,
       sorted). A cell whose Q net carries two register names counts under the first and the other register is
       reported merged_into it (yosys opt_merge).
  d    (K3) no RTL register name on its Q net, and a netname on its D bit (hidden names included) is a next-state
       name of an RTL register R: the yosys name `$0\R[<msb>:<lsb>]$<n>` (proc_dff), or, with --yosys-log, the net
       the log's FSM report gives for R as "root of input selection tree: <net>" (a public name's leading `\`
       dropped; in the RA view, without the R+C clear, yosys keeps the Hardcaml wire name of the next state there).
       The cell holds a bit of R. (yosys fsm_extract keeps the original state register beside the re-encoded one
       when the register's next-state signal has other users; that copy's Q carries only a Hardcaml wire name.) Only
       these two forms count: a D net that carries another register's own name (a shift register stage) is not
       rule d unless the FSM report names it as R's root.
  fsm  (K3, only with --yosys-log) no RTL register name on its Q net or by rule d, and a netname on its Q bit
       (hidden names included) ends in `flip_bits$<n>`: an *inverted cell* (yosys dfflegalize inside dfflibmap maps
       a flip-flop that resets to 1 onto the library flop, which clears to 0, with inverted D and Q; abc then absorbs
       both inverters, and the register's own net keeps its name with no flip-flop on it). The log's FSM report
       gives, for every FSM whose state register R is an RTL register: "Extracting FSM `\R' ..." with its
       "found reset state: <w>'<code>", and the FSM_RECODE lines "<old> -> <new>" of `$fsm$\R$<n>` (without such
       lines the code is kept). In the reset state's final code ('1' is 1, '0' and '-' are 0), every bit k that is 1,
       where the netlist's netname R has exactly as many bits as the code and its bit k is not the Q net of a
       flip-flop cell, is an *inverted FSM bit* of R. If the number of inverted cells equals the number of inverted
       FSM bits, each inverted FSM bit counts one cell for its register R; otherwise no cell is attributed by this
       rule (line FSM-INVERTED ... MISMATCH) and the inverted cells stay UNATTRIBUTED. The rule fixes how many
       cells each register has, not which of the identical inverted cells is which. An FSM register named twice in
       the log's FSM_EXTRACT or FSM_RECODE report is ambiguous input (exit 2).
Register bits without a flip-flop are the difference rtl - ff (removed as constant or unused, or merged); ff may
exceed rtl (a state register re-encoded one-hot, and its kept copy). Cells no rule attributes are UNATTRIBUTED.
Blocks: the rules in BLOCK_RULES (first match).
usage: ffblocks.py --verilog V --netlist JSON [--top NAME] [--yosys-log LOG]
prints  FSM <R> width=<w> reset=<code> inverted_bits=<k,k..|->   (K3: each FSM of the log whose R is an RTL register;
                                                                  R with no netname of that width: "... no_netname";
                                                                  no reset state, or one missing from the recode
                                                                  table: width=- reset=- inverted_bits=-)
        REG <name> rtl=<bits> ff=<cells> block=<b>[ merged_into=<name>]   (one line per RTL register)
        VIA <name> q=<n> d=<n> fsm=<n>                (K3: one line per register with d or fsm above 0)
        FSM-INVERTED cells=<n> bits=<n|-> attributed=<n>[ MISMATCH]   (K3; bits=- without --yosys-log)
        UNATTRIBUTED <n> <first few Q net names>
        BLOCK <b> rtl=<bits> ff=<cells>
        FFBLOCKS VIA q=<n> d=<n> fsm=<n>              (K3: cells attributed by each rule)
        FFBLOCKS TOTAL cells=<FF cells> attributed=<n> unattributed=<n> rtl_bits=<n>
        FFBLOCKS CHECK OK|FAIL (every cell counted once: attributed + unattributed = cells)
exit 0 iff CHECK OK; 2 on unreadable input (the --yosys-log included) or an ambiguous FSM report.
"""
import argparse
import json
import re
import sys
from collections import OrderedDict

BLOCK_RULES = [
    (r"^u_reset_sync\$", "reset_sync"),
    (r"^chip_sync[12]$", "input_sync"),
    (r"^u_host_if\$", "host_if"),
    (r"^u_recorder\$", "recorder_stub"),
    (r"^u_boundary\$core(\d)_cfg_", r"core\1.config"),
    (r"^u_boundary\$core(\d)_(txf|rxf)_", r"core\1.fifo"),
    (r"^u_boundary\$core(\d)_(acc|tickp)$", r"core\1.nco"),
    (r"^u_boundary\$core(\d)_(t|ps|tr|tout)$", r"core\1.timer"),
    (r"^u_boundary\$core(\d)_init_", r"core\1.init"),
    (r"^u_boundary\$core(\d)_mode$", r"core\1.mode"),
    (r"^u_boundary\$core(\d)_(out|oe)$", r"core\1.vpin"),
    (r"^u_boundary\$core(\d)_", r"core\1.seq"),
    (r"^u_boundary\$chip_cycle$", "chip.cycle_counter"),
    (r"^u_boundary\$chip_(latch_|divcnt|tp[01]$)", "chip.divergence"),
    (r"^u_boundary\$chip_(osel_|listen_en)", "chip.config"),
    (r"^u_boundary\$chip_(rbv|rbe|vis_prev)", "chip.readback_vis"),
    (r"^u_boundary\$chip_scrub_", "chip.scrub"),
    (r"^u_boundary\$chip_evt$", "chip.evt"),
    (r"^u_boundary\$chip_op_rej$", "chip.op_rej"),
]
FF = re.compile(r"^sg13cmos5l_s?df")
# K3 (ruling 57): rule d (yosys proc_dff next-state names) and rule fsm (dfflegalize inversion + the FSM report)
NEXT_STATE = re.compile(r"^\$0\\(?P<reg>.+)\[\d+:\d+\]\$\d+$")
FLIP = re.compile(r"flip_bits\$\d+$")
EXTRACT = re.compile(r"^Extracting FSM `\\(?P<reg>.+)' from module `[^']*'\.?\s*$")
RESET = re.compile(r"^\s+found reset state: \d+'(?P<code>[01xz-]+)\b")
ROOT = re.compile(r"^\s+root of input selection tree: (?P<net>\S+)\s*$")
RECODE = re.compile(r"^Recoding FSM `\$fsm\$\\(?P<reg>.+)\$\d+' from module `[^']*' using `[^']*' encoding:\s*$")
CODE = re.compile(r"^\s+(?P<old>[01xz-]+) -> (?P<new>[01-]+)\s*$")


def block_of(name):
    for pat, b in BLOCK_RULES:
        m = re.match(pat, name)
        if m:
            return m.expand(b)
    return "other"


def read_fsm_report(text):
    """The FSM_EXTRACT and FSM_RECODE parts of a yosys log: ({reg: reset code or None}, {reg: {old: new}},
    {reg: netname of the next-state root}). A register extracted or recoded twice raises ValueError (ambiguous)."""
    ext, rec, root = OrderedDict(), {}, {}
    in_ext = in_rec = None
    for line in text.splitlines():
        m = EXTRACT.match(line)
        if m:
            r = m.group("reg")
            if r in ext:
                raise ValueError(f"FSM {r} is extracted twice in the log (ambiguous FSM report)")
            ext[r] = None
            in_ext, in_rec = r, None
            continue
        m = RECODE.match(line)
        if m:
            r = m.group("reg")
            if r in rec:
                raise ValueError(f"FSM {r} is recoded twice in the log (ambiguous FSM report)")
            rec[r] = {}
            in_ext, in_rec = None, r
            continue
        if in_ext is not None:
            m = RESET.match(line)
            mr = ROOT.match(line)
            if m and ext[in_ext] is None:
                ext[in_ext] = m.group("code")
            elif mr and in_ext not in root:
                net = mr.group("net")
                root[in_ext] = net[1:] if net.startswith("\\") else net
            elif not line.startswith(" "):
                in_ext = None
        elif in_rec is not None:
            m = CODE.match(line)
            if m:
                rec[in_rec][m.group("old")] = m.group("new")
            elif not line.startswith("  mapping "):
                in_rec = None
    return ext, rec, root


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--verilog", required=True)
    ap.add_argument("--netlist", required=True)
    ap.add_argument("--top")
    ap.add_argument("--yosys-log")
    a = ap.parse_args(argv)
    try:
        vtext = open(a.verilog).read()
        net = json.load(open(a.netlist))
        fsm = read_fsm_report(open(a.yosys_log, errors="replace").read()) if a.yosys_log else None
    except (OSError, ValueError) as e:
        print(f"ffblocks: {e}", file=sys.stderr)
        return 2
    regs = OrderedDict()
    for m in re.finditer(r"^\s*reg\s+(?:\[(\d+):(\d+)\]\s+)?([A-Za-z_][A-Za-z0-9_$]*)\s*;", vtext, re.M):
        w = abs(int(m.group(1)) - int(m.group(2))) + 1 if m.group(1) else 1
        regs[m.group(3)] = w
    mods = net.get("modules", {})
    top = mods.get(a.top) if a.top else (next(iter(mods.values())) if len(mods) == 1 else None)
    if top is None:
        top = max(mods.values(), key=lambda m: len(m.get("cells", {})), default=None)
    if top is None:
        print("ffblocks: no module", file=sys.stderr)
        return 2
    names_of_bit = {}   # non-hidden netnames (rule q)
    all_names = {}      # every netname, hidden ones included (rules d and fsm)
    for nm, info in top.get("netnames", {}).items():
        for b in info.get("bits", []):
            if isinstance(b, int):
                all_names.setdefault(b, []).append(nm)
                if not info.get("hide_name", 0):
                    names_of_bit.setdefault(b, []).append(nm)
    flops = [(cname, c) for cname, c in top.get("cells", {}).items() if FF.match(c.get("type", ""))]
    flop_q = {c.get("connections", {}).get("Q", [None])[0] for _, c in flops}
    root_of = {}   # rule d, second form: netname of an FSM register's next-state root (--yosys-log)
    if fsm is not None:
        for r, n in fsm[2].items():
            if r in regs:
                root_of.setdefault(n, set()).add(r)
    ff = {r: 0 for r in regs}
    via = {r: {"q": 0, "d": 0, "fsm": 0} for r in regs}
    merged = {}
    unattr = []
    inverted = []
    for cname, c in flops:
        conn = c.get("connections", {})
        q = conn.get("Q", [None])[0]
        label = ",".join(sorted(names_of_bit.get(q, []))[:2]) or f"<{cname}>"
        cand = sorted(n for n in names_of_bit.get(q, []) if n in regs)
        if cand:
            ff[cand[0]] += 1
            via[cand[0]]["q"] += 1
            for other in cand[1:]:
                merged.setdefault(other, cand[0])
            continue
        d = conn.get("D", [None])[0]
        dreg = sorted({m.group("reg") for n in all_names.get(d, []) for m in [NEXT_STATE.match(n)]
                       if m and m.group("reg") in regs}
                      | {r for n in all_names.get(d, []) for r in root_of.get(n, ())})
        if dreg:
            ff[dreg[0]] += 1
            via[dreg[0]]["d"] += 1
            continue
        if any(FLIP.search(n) for n in all_names.get(q, [])):
            inverted.append(label)
            continue
        unattr.append(label)
    # rule fsm: inverted FSM bits from the log's FSM report
    netnames = top.get("netnames", {})
    inv_bits = []
    if fsm is not None:
        ext, rec, _ = fsm
        for r, old in ext.items():
            if r not in regs:
                continue
            if old is None:
                code = None
            elif r in rec and rec[r]:
                code = rec[r].get(old)
            else:
                code = old
            if code is None:
                print(f"FSM {r} width=- reset=- inverted_bits=-")
                continue
            code = "".join("1" if ch == "1" else "0" for ch in code)
            w = len(code)
            info = netnames.get(r)
            bits = info.get("bits", []) if info and not info.get("hide_name", 0) else None
            ks = []
            if bits is not None and len(bits) == w:
                for k in range(w):
                    if code[w - 1 - k] == "1" and isinstance(bits[k], int) and bits[k] not in flop_q:
                        ks.append(k)
                        inv_bits.append(r)
            print(f"FSM {r} width={w} reset={code} inverted_bits={','.join(map(str, ks)) or '-'}"
                  f"{'' if bits is not None and len(bits) == w else ' no_netname'}")
    n_fsm = 0
    if fsm is not None and len(inverted) == len(inv_bits):
        for r in inv_bits:
            ff[r] += 1
            via[r]["fsm"] += 1
        n_fsm = len(inv_bits)
    else:
        unattr.extend(inverted)
    blocks = OrderedDict()
    for r, w in regs.items():
        b = block_of(r)
        extra = f" merged_into={merged[r]}" if r in merged and ff[r] == 0 else ""
        print(f"REG {r} rtl={w} ff={ff[r]} block={b}{extra}")
        rb, fb = blocks.get(b, (0, 0))
        blocks[b] = (rb + w, fb + ff[r])
    for r in regs:
        if via[r]["d"] or via[r]["fsm"]:
            print(f"VIA {r} q={via[r]['q']} d={via[r]['d']} fsm={via[r]['fsm']}")
    mism = fsm is not None and len(inverted) != len(inv_bits)
    print(f"FSM-INVERTED cells={len(inverted)} bits={len(inv_bits) if fsm is not None else '-'} attributed={n_fsm}"
          f"{' MISMATCH' if mism else ''}")
    print(f"UNATTRIBUTED {len(unattr)} {' '.join(unattr[:8])}")
    for b in sorted(blocks):
        print(f"BLOCK {b} rtl={blocks[b][0]} ff={blocks[b][1]}")
    att = sum(ff.values())
    print("FFBLOCKS VIA " + " ".join(f"{k}={sum(v[k] for v in via.values())}" for k in ("q", "d", "fsm")))
    print(f"FFBLOCKS TOTAL cells={len(flops)} attributed={att} unattributed={len(unattr)} rtl_bits={sum(regs.values())}")
    okc = att + len(unattr) == len(flops)
    print(f"FFBLOCKS CHECK {'OK' if okc else 'FAIL'} (every cell counted once: {att} + {len(unattr)} = {len(flops)})")
    return 0 if okc else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
