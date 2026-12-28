#!/usr/bin/env python3
"""W7-F5 runner wrapper (role 壬; test/formal/README.md section 15): run_formal.py with two more views, run_formal.py
itself unchanged (imported, as f4_pin.py does).

usage: f5_run.py --root TREE --out OUT [run_formal.py options] [JOB...]   (same command line and output as run_formal.py)
       f5_run.py --selftest                                                (offline checks of the binding rules; no tools)
       f5_run.py --guard ROOT VIEW...                                      (W7-F5B: PRODUCT-GUARD verdict of generated V-SHD views)

Views (jobs.py field `view`):
  (both: the props content freeze first, props_freeze.check on the job's props files, as f4_pin.py)
  "shd"  V-SHD, the F-SELF-b isolation view (props/fself_b.md): gen_shadow.exe writes the shadow unit of core 0 alone
         (Shadow.circuit ~index:0, module protoemu_shadow) from hw/ of the staged tree (hw variant: the job's `hwvar`, a
         name of Shadow.Variant.planted, for a minimum example); BINDING check: the view's registers (names not starting
         with '_') equal, name for name and width for width, the product chip's u_boundary$core0_shd_* and
         u_boundary$core0_learn_* registers (the prefix u_boundary$ stripped); the props top (the job's first props
         file) instantiates "fsb_shell u (...)" with one connection .p(h_p) per To_shadow / From_shadow field; fsb_shell.v,
         written here (shell_text), connects "protoemu_shadow core" on each port the generated module has; a props line
         "wire [N:0] x; // @BIND u.<reg>" (active under the job's defines) is driven from u.core.<reg> after flatten
         (connect -nounset -set), the register checked to exist with that width.
  "fsa"  V-FSA, the F-SELF-a two-copy view (props/fself_a.md): see build_fsa_view and fsa_eq_text.
       f5_run.py --gen-fsa-eq                                              (writes props/w7f5_fsa_eq.sv from the chip)
Every other view goes to run_formal.build_chip_view unchanged.
"""
import glob
import hashlib
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_formal as R  # noqa: E402
import props_freeze as PF  # noqa: E402  W7-JFIX5: the props content freeze (as f4_pin.py)
import jobs as J  # noqa: E402

REG_DECL = re.compile(r"^\s*reg\s+(?:\[(\d+):0\]\s+)?([A-Za-z_][A-Za-z0-9_$]*)\s*;", re.M)
PORT_DECL = re.compile(r"^\s*(input|output)\s+(?:\[(\d+):0\]\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*;", re.M)
BIND = re.compile(r"^\s*wire\s+(?:\[(\d+):0\]\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*;\s*//.*@BIND\s+([a-z]+)\.(\S+)")
SHD_PREFIX = re.compile(r"core0_(shd_|learn_)")


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def tree_sha(root, pattern):
    h = hashlib.sha256()
    for f in sorted(glob.glob(os.path.join(root, pattern))):
        h.update(os.path.relpath(f, root).encode() + b"\0" + open(f, "rb").read())
    return h.hexdigest()


# W7-F5B item 3 (review docs/plans/w7-f5rev/review.md section 2: BINDING compares names and widths only and said
# "equal" for the planted views wc_strict and w1_wide, raw/w7f5-o1.txt lines 59-70): PRODUCT-GUARD. A V-SHD view counts
# as the product's unit only if it is byte for byte the view gen_shadow.exe writes with variant Good and index 0 from
# the hw of the pin, the hw that generated the V0-checked product chip (README section 1.1). Recorded for pin 4d5de8f5
# (run w7f5-o1, raw/w7f5-o1.txt lines 30-36; recomputed for W7-F5B): the chip, the hw tree hw/rtl/*.ml, the generator
# text (it hard-codes ~index:0 and passes the variant) and the view it writes. Every job prints the guard's verdict; a
# job without a planted hw variant stops (BUILD-ERROR) unless the guard is green, and a minimum-example job stops
# unless it is red (a planted variant whose view equals the product's would plant nothing).
PIN_GUARD = dict(pin="4d5de8f5",
                 chip="6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180",
                 hw_tree="6d12d30706f0a161d0a2ce2b1efd1742e7bf867f136c4e40b587fe2f8b43e1f0",
                 gen="24dc0bd5da1d77f38fa24276bf52b8051b728b503b0426390b8804160eba2c60",
                 view="eb0835e2a03c22367ccf95cdd0db6f3b4a5cd9e89f13ac8ce391a28b1b24e33b")


def product_guard(got, pinned=None):
    """Problems (empty = green) of a V-SHD view against the pin's record: got = dict(chip, hw_tree, gen, view) of
    sha256 hex strings; every field must equal PIN_GUARD's."""
    pinned = pinned or PIN_GUARD
    names = dict(chip="product chip", hw_tree="hw tree hw/rtl/*.ml", gen="generator gen_shadow.ml",
                 view="view protoemu_shadow.v")
    return [f"{names[k]} sha256 {str(got.get(k))[:16]} is not the pin's {pinned[k][:16]}" for k in names
            if got.get(k) != pinned[k]]


def shd_binding(view_text, chip_text):
    """(n, problems): the view's registers (names not starting with '_') against the product chip's
    u_boundary$core0_shd_* and u_boundary$core0_learn_* registers, names and widths (README section 15)."""
    v = {n: int(w or 0) + 1 for w, n in REG_DECL.findall(view_text) if not n.startswith("_")}
    c = {}
    for w, n in REG_DECL.findall(chip_text):
        if n.startswith("u_boundary$") and SHD_PREFIX.match(n[len("u_boundary$"):]):
            c[n[len("u_boundary$"):]] = int(w or 0) + 1
    probs = [f"{n}: view only" for n in sorted(set(v) - set(c))] + [f"{n}: product only" for n in sorted(set(c) - set(v))]
    probs += [f"{n}: width {v[n]} vs product {c[n]}" for n in sorted(set(v) & set(c)) if v[n] != c[n]]
    if not c:
        probs.append("the product chip has no u_boundary$core0_shd_* register")
    return len(v), probs


def binds_of(j, prop_files, inst, regs, path=None):
    """connect lines for the active '@BIND <inst>.<reg>' props lines (the register's flattened name <path>.<reg>,
    path = inst by default); problems for a wrong instance, name or width."""
    out, probs = [], []
    for pf in prop_files:
        for _, ln in R.active_lines(open(pf).read(), R.job_defines(j)):
            m = BIND.match(ln)
            if not m:
                continue
            w = int(m.group(1)) + 1 if m.group(1) else 1
            if m.group(3) != inst:
                probs.append(f"{m.group(2)}: instance {m.group(3)} is not {inst}")
            elif regs.get(m.group(4)) != w:
                probs.append(f"{m.group(2)}: {m.group(4)} " + ("not a register of the view" if m.group(4) not in regs
                                                               else f"has width {regs[m.group(4)]}, not {w}"))
            out.append(f"connect -nounset -set {m.group(2)} {path or m.group(3)}.{m.group(4)}")
    return out, probs


SHELL_INST = re.compile(r"^\s*fsb_shell\s+u\s*\((.*?)\);", re.M | re.S)
H_DECL = re.compile(r"^\s*wire\s+(?:\[(\d+):0\]\s+)?(h_\w+(?:\s*,\s*h_\w+)*)\s*[;=]", re.M)
SHD_OUTPUTS = ("pins_", "lrn_sample", "lrn_mask", "lrn_ins", "eng_learn", "learn_lvl", "learn_valid")


def shell_text(top_text, ports):
    """fsb_shell: one port per connection '.p(h_p)' of the top's 'fsb_shell u (...)' (width of the top's wire h_p;
    direction output for the From_shadow fields), holding 'protoemu_shadow core' connected on each port protoemu_shadow
    has. ValueError if a connection is not '.p(h_p)', a port of protoemu_shadow is not among them, or a width or
    direction differs."""
    m = SHELL_INST.search(top_text)
    if not m:
        raise ValueError("SHELL: the props top has no instance 'fsb_shell u (...);'")
    conns = re.findall(r"\.(\w+)\(([^()]*)\)", m.group(1))
    bad = [f".{p}({x})" for p, x in conns if x.strip() != "h_" + p]
    width = {}
    for w, names in H_DECL.findall(top_text):
        for n in names.split(","):
            width[n.strip()[2:]] = int(w or 0) + 1
    have = {n: (io, int(w or 0) + 1) for io, w, n in ports}
    names = [p for p, _ in conns]
    bad += [f"{n}: a port of protoemu_shadow not connected in the top" for n in have if n not in names]
    bad += [f"{n}: no wire h_{n} in the top" for n in names if n not in width]
    out = lambda n: n.startswith(SHD_OUTPUTS)  # noqa: E731
    bad += [f"{n}: width {width.get(n)} / direction {'output' if out(n) else 'input'} vs protoemu_shadow's {io} "
            f"width {w}" for n, (io, w) in have.items() if n in width and (width[n] != w or (io == "output") != out(n))]
    if bad:
        raise ValueError("SHELL: " + "; ".join(bad[:8]))
    decl = "".join(f"  {'output' if out(n) else 'input'} wire {'[%d:0] ' % (width[n] - 1) if width[n] > 1 else ''}{n};\n"
                   for n in names)
    return ("// generated by test/formal/f5_run.py (W7-F5): every To_shadow / From_shadow field the props top connects;\n"
            "// the generated unit connected on each of its own ports (an input no logic reads is not one, left unread)\n"
            f"module fsb_shell ({', '.join(names)});\n{decl}"
            f"  protoemu_shadow core ({', '.join(f'.{n}({n})' for n in names if n in have)});\nendmodule\n")


def shd_view_file(j, a):
    tag = j["hwvar"] or "good"
    g = os.path.join(a.out, "genshd", tag)
    f = os.path.join(g, "protoemu_shadow.v")
    if not os.path.exists(f):
        os.makedirs(g, exist_ok=True)
        env = dict(os.environ, DUNE_CACHE="disabled")
        cmd = "dune build ./test/formal/gen/gen_shadow.exe && ./_build/default/test/formal/gen/gen_shadow.exe " + g
        r = subprocess.run(cmd + (" " + j["hwvar"] if j["hwvar"] else ""), shell=True, cwd=a.root, env=env,
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(f):
            raise RuntimeError("gen_shadow.exe failed: " + (r.stdout + r.stderr)[-600:])
    return f


def build_shd_view(j, a, standins, d):
    src = shd_view_file(j, a)
    text = open(src).read()
    chip = os.path.join(a.root, a.chip)
    nreg, probs = shd_binding(text, open(chip).read())
    if probs:
        raise ValueError("BINDING: the view's registers are not the product's: " + "; ".join(probs[:8]))
    gprobs = product_guard(dict(chip=sha(chip), hw_tree=tree_sha(a.root, "hw/rtl/*.ml"),
                                gen=sha(os.path.join(HERE, "gen", "gen_shadow.ml")), view=sha(src)))
    if not j["hwvar"] and gprobs:
        raise ValueError("PRODUCT-GUARD red: the view is not the product's unit: " + "; ".join(gprobs))
    if j["hwvar"] and not gprobs:
        raise ValueError(f"PRODUCT-GUARD green for the planted variant {j['hwvar']}: the plant changed nothing")
    mods = re.findall(r"^module\s+(\w+)", text, re.M)
    if mods != ["protoemu_shadow"]:
        raise ValueError(f"{src}: expected one module protoemu_shadow, found {mods}")
    view = os.path.join(d, "protoemu_shadow.v")
    open(view, "w").write(text)
    ports = PORT_DECL.findall(text)
    pfiles = []
    for p in j["props"]:
        dst = os.path.join(d, os.path.basename(p))
        open(dst, "w").write(open(os.path.join(HERE, p)).read())
        pfiles.append(dst)
    shell = os.path.join(d, "fsb_shell.v")
    open(shell, "w").write(shell_text(open(pfiles[0]).read(), ports))
    regs = {n: int(w or 0) + 1 for w, n in REG_DECL.findall(text) if not n.startswith("_")}
    binds, bprobs = binds_of(j, pfiles, "u", regs, path="u.core")
    if bprobs:
        raise ValueError("BINDING: @BIND names do not bind to the view: " + "; ".join(bprobs[:8]))
    top = re.search(r"^module\s+(\w+)", open(pfiles[0]).read(), re.M).group(1)
    defs = " ".join(f"-D{x}" for x in sorted(R.job_defines(j) - {"FORMAL"}))
    srcs = [os.path.basename(p) for p in pfiles if not p.endswith(".svh")]  # .svh files are `included by the .sv files
    script = ["read_verilog -formal protoemu_shadow.v", "read_verilog -formal fsb_shell.v",
              f"read_verilog -formal -sv {defs} {' '.join(srcs)}".replace("  ", " "),
              f"hierarchy -check -top {top}", "proc", "flatten"] + binds + [f"prep -top {top}"] + R.cell_count_lines(d)
    vlines = [f"VIEW source {a.chip} sha256={sha(chip)} (the product chip the view's registers are checked against)",
              f"VIEW hw-tree hw/rtl/*.ml sha256={tree_sha(a.root, 'hw/rtl/*.ml')} (the hw the generator instantiated)",
              f"VIEW shd-view {os.path.relpath(src, a.out)} sha256={sha(src)} (gen_shadow.exe: Shadow.circuit ~index:0"
              + (f", planted hw variant {j['hwvar']}" if j["hwvar"] else "") + ")",
              f"VIEW generator test/formal/gen/gen_shadow.ml sha256={sha(os.path.join(HERE, 'gen', 'gen_shadow.ml'))}",
              f"VIEW binding: {nreg} view registers vs the product's u_boundary$core0_shd_*/core0_learn_* registers "
              "(names, widths): equal; substitutions against the product view: the unit's inputs are the top's "
              "isolated-model drivers (props), nothing else (no SRAM, no ID constant in this view)",
              ("VIEW PRODUCT-GUARD green: chip, hw tree, generator and view equal the pin's record "
               f"(pin {PIN_GUARD['pin']}): the product's unit" if not gprobs else
               f"VIEW PRODUCT-GUARD red (as required for the planted variant {j['hwvar']}): " + "; ".join(gprobs)),
              f"VIEW fsb_shell.v sha256={sha(shell)} (protoemu_shadow's {len(ports)} ports connected); "
              f"{len(binds)} @BIND name(s)",
              *[f"VIEW props {p} sha256={sha(os.path.join(HERE, p))}" for p in j["props"]]]
    return [view, shell] + pfiles, script, vlines


# ---------------------------------------------------------------------------------------------------------------
_ORIG_BUILD = R.build_chip_view


def freeze(j):
    """W7-JFIX5 (README 14.9), as f4_pin.py: every props file the job reads listed in props/MANIFEST.sha256 with its
    sha256 (ValueError naming the file, i.e. a BUILD-ERROR before SBY)."""
    try:
        PF.check([os.path.join(HERE, p) for p in j["props"]])
    except ValueError as e:
        raise ValueError(f"F5 freeze: {e}") from None


def build_dispatch(j, a, standins, d):
    if j["view"] in ("shd", "fsa"):
        freeze(j)
    if j["view"] == "shd":
        return build_shd_view(j, a, standins, d)
    if j["view"] == "fsa":
        return build_fsa_view(j, a, standins, d)
    return _ORIG_BUILD(j, a, standins, d)


# ---- V-FSA (F-SELF-a, props/fself_a.md) ----
# The (EQ) list of fself_a.md: every boundary register (u_boundary$*, isa:336) of S equal to D's, except MODE[0]
# (core0_mode), the shadow unit's per-pin state (core0_shd_<v>_k/_y/_a) and, per uio pad, the readback stages
# (chip_rbv1/2, chip_rbe1/2; bit j = uio[j], hw/rtl/crossbar.ml) of a pad core0 drives in D (reading F5-A1: input `ex`);
# (FW) the divergence latch and counter (chip_latch_*, chip_divcnt; tagged FSA-FW); (VIS) chip_vis; the program-SRAM
# contents through their write ports (u_boundary$prog<k>_men/_wen/_addr/_din: equal writes from equal contents keep
# them equal; the start's contents are equal by the load, checked by the start simulation and the load comparison).
FSA_EXEMPT = re.compile(r"core0_mode$|core0_shd_[0-3]_[kya]$")
FSA_UIO = ("chip_rbv1", "chip_rbv2", "chip_rbe1", "chip_rbe2")
FSA_FW = re.compile(r"chip_latch_|chip_divcnt$")
FSA_EQ_FILE = "props/w7f5_fsa_eq.sv"
FSA_EQ_HEAD = ("// GENERATED by test/formal/f5_run.py --gen-fsa-eq from the product chip; do not edit (W7-F5, role 壬; README "
               "section 15).\n// The (EQ), (FW) and (VIS) lines of props/fself_a.md as assertions on bound names of the "
               "copies d and s of fsa_top.\n")


def fsa_eq_text(chip_text):
    """The module fsa_eq of FSA_EQ_FILE from the product chip text (one assertion per boundary register)."""
    decl = R.chip_decls(chip_text)
    regs = sorted(n for n, (k, _) in decl.items() if k == "reg" and n.startswith("u_boundary$"))
    out = [FSA_EQ_HEAD, f"// chip sha256={hashlib.sha256(chip_text.encode()).hexdigest()}; {len(regs)} boundary registers; "
           f"exempt: {sum(bool(FSA_EXEMPT.search(r)) for r in regs)} (MODE[0], shadow per-pin state); per pad: "
           f"{' '.join(FSA_UIO)}\n", "`default_nettype none\n",
           "module fsa_eq (input wire post, input wire [7:0] ex);  // ex[j]: uio[j] driven by core0 in D (F5-A1)\n"]
    for r in regs:
        n = r[len("u_boundary$"):]
        w = decl[r][1]
        rng = f"[{w - 1}:0] " if w > 1 else ""
        if FSA_EXEMPT.search(r):
            out.append(f"  // exempt: {n}\n")
            continue
        out.append(f"  wire {rng}d_{n};  // @BIND d.{r}\n  wire {rng}s_{n};  // @BIND s.{r}\n")
        if n in FSA_UIO:
            out.append(f"  always @(*) if (post) assert (((d_{n} ^ s_{n}) & ~ex) == {w}'d0);  // @FSA-EQ {n} (F5-A1)\n")
        else:
            tag = "FSA-FW" if FSA_FW.match(n) else "FSA-EQ"
            out.append(f"  always @(*) if (post) assert (d_{n} == s_{n});  // @{tag} {n}\n")
    out.append("  wire [12:0] d_vis;  // @BIND d.u_boundary$chip_vis\n  wire [12:0] s_vis;  // @BIND s.u_boundary$chip_vis\n"
               "  always @(*) if (post) assert (d_vis == s_vis);  // @FSA-VIS\n")
    for k in range(3):
        for f, w in (("men", 1), ("wen", 1), ("addr", 8), ("din", 16)):
            rng = f"[{w - 1}:0] " if w > 1 else ""
            out.append(f"  wire {rng}d_p{k}{f};  // @BIND d.u_boundary$prog{k}_{f}\n"
                       f"  wire {rng}s_p{k}{f};  // @BIND s.u_boundary$prog{k}_{f}\n")
        out.append(f"  always @(*) if (post) assert (d_p{k}men == s_p{k}men && d_p{k}wen == s_p{k}wen && (!d_p{k}wen || "
                   f"(d_p{k}addr == s_p{k}addr && d_p{k}din == s_p{k}din)));  // @FSA-SRAMW prog{k}\n")
    out.append("endmodule\n`default_nettype wire\n")
    return "".join(out)


FSA_BIND = re.compile(r"^\s*wire\s+(?:\[(\d+):0\]\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*;\s*//.*@BIND\s+([ds])\.(\S+)")


def fsa_binds(j, pfiles, decl, inst_of):
    """connect lines for the active '@BIND d.<name>' / '@BIND s.<name>' lines (inst_of: props file -> the instance path
    of its module in fsa_top, '' for the top); problems for a name the chip lacks or a width that differs."""
    out, probs = [], []
    for pf in pfiles:
        pre = inst_of.get(os.path.basename(pf), "")
        for _, ln in R.active_lines(open(pf).read(), R.job_defines(j)):
            m = FSA_BIND.match(ln)
            if not m:
                if "@BIND" in ln.split("//", 1)[-1] and "//" in ln:
                    probs.append(f"{os.path.basename(pf)}: unreadable @BIND line: {ln.strip()[:80]}")
                continue
            w = int(m.group(1)) + 1 if m.group(1) else 1
            if decl.get(m.group(4), (None, None))[1] != w:
                probs.append(f"{m.group(2)}: {m.group(4)} " + ("not declared in the chip" if m.group(4) not in decl
                                                               else f"has width {decl[m.group(4)][1]}, not {w}"))
            out.append(f"connect -nounset -set {pre}{m.group(2)} {m.group(3)}.{m.group(4)}")
    return out, probs


def build_fsa_view(j, a, standins, d):
    """V-FSA: build_chip_view's two-copy start (a SNAPSHOTS entry with frames_s; props none inside the chip) with its
    generated top ftop2 replaced by the props top fsa_top (the job's first props file: the same copies and drivers; both copies' uio inputs
    are D's pad levels in every cycle (run w7f5-d3); plus the preconditions and covers) holding 'fsa_eq eq' (FSA_EQ_FILE, the job's second props file, which must
    be fsa_eq_text of the product chip); START_N (the start cycle) set by chparam; @BIND names connected after flatten."""
    if standins is None:
        standins = R.standins_dir(a)
    snap = J.SNAPSHOTS.get(j["init"]) if j["init"] else None
    if not snap or "frames_s" not in snap:
        raise ValueError(f"view fsa: start {j['init']} is not a two-copy start (frames_s)")
    if list(j["props"][1:2]) != [FSA_EQ_FILE]:
        raise ValueError(f"view fsa: the second props file must be {FSA_EQ_FILE}")
    chip_text = open(os.path.join(a.root, a.chip)).read()
    if open(os.path.join(HERE, FSA_EQ_FILE)).read() != fsa_eq_text(chip_text):
        raise ValueError(f"BINDING: {FSA_EQ_FILE} is not fsa_eq_text of {a.chip} (run f5_run.py --gen-fsa-eq)")
    files, script, vlines = _ORIG_BUILD(dict(j, props=[]), a, standins, d)
    files = [f for f in files if os.path.basename(f) != "ftop2.v"]
    os.remove(os.path.join(d, "ftop2.v"))
    pfiles = []
    for p in j["props"]:
        dst = os.path.join(d, os.path.basename(p))
        shutil.copy(os.path.join(HERE, p), dst)
        pfiles.append(dst)
    plan = R.schedule(snap["frames"], snap["first"])
    n = plan[snap["frame"]]["last_rise"] + snap["offset"]
    decl = R.chip_decls(chip_text)
    binds, probs = fsa_binds(j, pfiles, decl, {os.path.basename(FSA_EQ_FILE): "eq."})
    if probs:
        raise ValueError("BINDING: @BIND names do not bind to the chip: " + "; ".join(probs[:8]))
    defs = " ".join(f"-D{x}" for x in sorted(R.job_defines(j) - {"FORMAL"}))
    rd = "read_verilog -formal -sv fdrv_d.v fdrv_s.v ftop2.v"
    if script.count(rd) != 1 or script.count("prep -flatten -top ftop2") != 1:
        raise ValueError("view fsa: build_chip_view's two-copy script is not the expected one")
    new = []
    for ln in script:
        if ln == rd:
            new += ["read_verilog -formal -sv fdrv_d.v fdrv_s.v",
                    f"read_verilog -formal -sv {defs} {' '.join(os.path.basename(p) for p in pfiles)}".replace("  ", " "),
                    f"chparam -set START_N {n} fsa_top", "hierarchy -check -top fsa_top", "proc", "flatten"] + binds
        elif ln == "prep -flatten -top ftop2":
            new.append("prep -top fsa_top")
        else:
            new.append(re.sub(r"\bftop2\b", "fsa_top", ln))
    vlines = [v for v in vlines if not v.startswith("VIEW view protoemu_chip.v")]
    vlines += [f"VIEW fsa: top fsa_top ({j['props'][0]}) replaces the generated ftop2 (same copies d, s and drivers; "
               f"uio inputs of both copies = D's pad levels in every cycle, isa §8.15.2); START_N={n}; {len(binds)} @BIND names connected (names and widths as declared in "
               f"the chip); {FSA_EQ_FILE} = fsa_eq_text of the chip (checked)",
               *[f"VIEW props {p} sha256={sha(os.path.join(HERE, p))}" for p in j["props"]]]
    extra = abc_undef_lines(j)
    if extra:
        new += extra
        vlines.append("VIEW fsa abc: " + "; ".join(extra) + " after the start (write_aiger refuses x/z constants, run "
                      "w7f5-f7a; each such constant becomes a free value in every cycle: more behaviours, so a PASS is "
                      "sound; smtbmc jobs do not get it)")
    return files + pfiles, new, vlines


def abc_undef_lines(j):
    """Script lines for a V-FSA job with an abc engine (pdr, bmc3): the AIGER backend refuses x/z constants (run
    w7f5-f7a: "Design contains 'x' or 'z' bits"), so they become $anyseq after the start is written. setundef without
    -undriven replaces exactly those constants ("-undef" is a value option, refused with -anyseq: run w7f5-d11)."""
    return list(ABC_LOWER) if j["engine"].startswith("abc ") else []


# run w7f5-d12: "setundef -anyseq" right after the start was not enough (the x/z constants appear when SBY's aig flow
# lowers memories, cells and flip-flops: memory_map, techmap, dffunmap), so the abc jobs lower first and then replace
# every x/z constant; SBY's own aig flow then finds nothing left to lower
ABC_LOWER = ["memory_map", "opt -fast", "techmap", "dffunmap", "opt -fast", "setundef -anyseq"]


def selftest():
    """Offline (no tools): the binding rules must accept the product's own register set and refuse each change."""
    chip = open(os.path.join(HERE, "..", "..", R.CHIP_FILE)).read()
    regs = [(n[len("u_boundary$"):], int(w or 0) + 1) for w, n in REG_DECL.findall(chip)
            if n.startswith("u_boundary$") and SHD_PREFIX.match(n[len("u_boundary$"):])]

    def view(rs):
        return "module protoemu_shadow (clock);\n" + "".join(
            f"    reg {'[%d:0] ' % (w - 1) if w > 1 else ''}{n};\n" for n, w in rs) + "    reg [3:0] _12;\nendmodule\n"
    cases = [("product set", view(regs), True),
             ("one register more", view(regs + [("core0_shd_4_k", 3)]), False),
             ("one register less", view(regs[1:]), False),
             ("one width changed", view([(n, w + 1) if i == 0 else (n, w) for i, (n, w) in enumerate(regs)]), False),
             ("a renamed register", view([(n + "x", w) if i == 0 else (n, w) for i, (n, w) in enumerate(regs)]), False)]
    ok = bad = 0
    for name, text, want in cases:
        _, probs = shd_binding(text, chip)
        good = (not probs) == want
        ok += good
        bad += not good
        print(f"F5-SELFTEST {'ok ' if good else 'BAD'} {name}: required {'equal' if want else 'refused'}, got "
              f"{'equal' if not probs else 'refused (' + '; '.join(probs[:2]) + ')'}")
    # the shell (shell_text) on the real props top, against port lists of a generated unit
    top = open(os.path.join(HERE, "props", "w7f5_fsb_top.sv")).read()
    width = {}
    for w, names in H_DECL.findall(top):
        for n in names.split(","):
            width[n.strip()[2:]] = int(w or 0) + 1
    conns = [p for p, _ in re.findall(r"\.(\w+)\(([^()]*)\)", SHELL_INST.search(top).group(1))]
    gen = [("output" if n.startswith(SHD_OUTPUTS) else "input", str(width[n] - 1) if width[n] > 1 else "", n)
           for n in conns if n not in ("init_v", "tick")]
    scases = [("shell: the unit's ports", top, gen, True),
              ("shell: a unit port the top lacks", top, gen + [("input", "", "extra_in")], False),
              ("shell: a width differs", top, [(io, "7" if n == "check" else w, n) for io, w, n in gen], False),
              ("shell: a direction differs", top, [("output" if n == "mode" else io, w, n) for io, w, n in gen], False),
              ("shell: a connection is not .p(h_p)", top.replace(".mode(h_mode)", ".mode(h_learn)"), gen, False),
              ("shell: no instance", top.replace("fsb_shell u (", "fsb_shellx u ("), gen, False)]
    for name, text, ports, want in scases:
        try:
            s = shell_text(text, ports)
            got = "protoemu_shadow core (" in s
            why = "accepted"
        except ValueError as e:
            got, why = False, f"refused ({str(e)[:90]})"
        good = got == want
        ok += good
        bad += not good
        print(f"F5-SELFTEST {'ok ' if good else 'BAD'} {name}: required {'accepted' if want else 'refused'}, got {why}")
    # @BIND names (binds_of) on the real props top under FSB_LEMMAS, against the product's register set
    preg = dict(regs)
    bj = dict(name="st", defines=["FSB_LEMMAS"], init=None, mode="bmc")
    tmp = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"f5_selftest_{os.getpid()}.sv")
    bcases = [("bind: the top's names", top, True),
              ("bind: an unknown register", top.replace("@BIND u.core0_shd_0_y", "@BIND u.core0_shd_0_z"), False),
              ("bind: a width differs", top.replace("wire b_y;", "wire [1:0] b_y;"), False),
              ("bind: another instance", top.replace("@BIND u.core0_shd_0_a", "@BIND v.core0_shd_0_a"), False)]
    for name, text, want in bcases:
        open(tmp, "w").write(text)
        try:
            lines, probs = binds_of(bj, [tmp], "u", preg, path="u.core")
        finally:
            os.remove(tmp)
        good = (not probs and len(lines) == 3) == want
        ok += good
        bad += not good
        print(f"F5-SELFTEST {'ok ' if good else 'BAD'} {name}: required {'bound' if want else 'refused'}, got "
              f"{'bound ' + str(len(lines)) if not probs else 'refused (' + '; '.join(probs)[:90] + ')'}")
    # V-FSA with an abc engine (run w7f5-f7a: abc pdr ERROR "Design contains 'x' or 'z' bits"): the extra script lines (run w7f5-d11: "-undef" is a value option of setundef, so "-undef -anyseq" is refused; setundef without -undriven replaces the x/z constants)
    # run w7f5-d12: "setundef -anyseq" right after the start did not remove them (x constants appear when SBY's aig flow
    # lowers memories, cells and flip-flops): ABC_LOWER lowers first, then replaces every x/z constant
    for name, eng, want in [("abc pdr gets the lowering and setundef -anyseq", "abc pdr", True),
                            ("abc bmc3 gets the lowering and setundef -anyseq", "abc bmc3", True),
                            ("smtbmc gets no setundef", "smtbmc yices", False)]:
        try:
            got = abc_undef_lines(dict(name="st", engine=eng)) == ABC_LOWER
            why = str(got)
        except NameError as e:
            got, why = None, f"error ({e})"
        good = got is want
        ok += good
        bad += not good
        print(f"F5-SELFTEST {'ok ' if good else 'BAD'} {name}: required {want}, got {why}")
    # W7-F5B item 3: PRODUCT-GUARD on records (the views themselves are generated on the build machine: guard_files)
    good = dict(PIN_GUARD)
    good.pop("pin")
    for name, got, want in [("guard: the pin's record", good, True),
                            ("guard: another view (planted variant)", dict(good, view="0" * 64), False),
                            ("guard: another hw tree", dict(good, hw_tree="1" * 64), False),
                            ("guard: another generator text", dict(good, gen="2" * 64), False),
                            ("guard: another chip", dict(good, chip="3" * 64), False)]:
        probs = product_guard(got)
        good_case = (not probs) == want
        ok += good_case
        bad += not good_case
        print(f"F5-SELFTEST {'ok ' if good_case else 'BAD'} {name}: required {'green' if want else 'red'}, got "
              f"{'green' if not probs else 'red (' + probs[0][:80] + ')'}")
    print(f"F5-SELFTEST registers={len(regs)} SUMMARY ok={ok} bad={bad}")
    return 0 if bad == 0 and regs else 1


R.build_chip_view = build_dispatch

if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    if sys.argv[1:2] == ["--guard"]:  # f5_run.py --guard ROOT VIEW...: PRODUCT-GUARD of generated views (W7-F5B item 3)
        root, nbad = sys.argv[2], 0
        rec = dict(chip=sha(os.path.join(root, R.CHIP_FILE)), hw_tree=tree_sha(root, "hw/rtl/*.ml"),
                   gen=sha(os.path.join(root, "test", "formal", "gen", "gen_shadow.ml")))
        for v in sys.argv[3:]:
            probs = product_guard(dict(rec, view=sha(v)))
            print(f"PRODUCT-GUARD {'green' if not probs else 'red'} {v} sha256={sha(v)}"
                  + ("" if not probs else ": " + "; ".join(probs)))
        sys.exit(0)
    if sys.argv[1:2] == ["--gen-fsa-eq"]:  # f5_run.py --gen-fsa-eq: write FSA_EQ_FILE from the product chip
        open(os.path.join(HERE, FSA_EQ_FILE), "w").write(
            fsa_eq_text(open(os.path.join(HERE, "..", "..", R.CHIP_FILE)).read()))
        print(f"wrote {FSA_EQ_FILE}")
        sys.exit(0)
    sys.exit(R.main(sys.argv[1:]))
