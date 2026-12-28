#!/usr/bin/env python3
"""W7-F3 round 2, S1 certificate check (docs/plans/w7-f3/ROUND2.md; owner ruling Q7, 2026-12-10; role 壬).

The inductive invariant that abc pdr finds for a property is checked by a different solver (smtbmc with yices), on the
same view and the same assumptions:
  1. abc pdr is run again on the AIGER model that SBY built for the runner's PDR job (out/f/<job>/<job>/model/
     design_aiger.aig, the view with the property's assertions as bad-state outputs and its assumptions as AIGER
     invariant constraints), with SBY's own ABC command (`read_aiger; fold; strash; pdr -v -l`) plus `-d -I inv.pla`,
     which writes the invariant (ABC: "dumping invariant, valid if init state is all-0"; yosys writes the model with
     -zinit). `print_io` lists the latches of the network pdr runs on, to place the invariant's columns.
  2. The invariant (a list of blocked cubes; invariant = no cube matches the state) and the model are written out as
     one Verilog module, latch by latch and AND gate by AND gate, restricted to the cone of influence of the bad
     outputs, the constraints and the invariant's latches (sound: nothing outside that cone is read by any check).
     Variant B (the evidence): the model is SBY's AIGER file itself (yosys' translation of the view), its constraints
     as `assume` in every step (SBY's semantics); a latch added by `fold` (the "a constraint failed earlier" flag) is
     the constant 0, which is its value on every trace that satisfies the assumptions. Variant A (diagnostic): the
     folded network pdr worked on (written by ABC before pdr), no constraints.
  3. smtbmc yices (SBY) checks: INDP (prove, k = 1: the invariant and the property hold in the initial states and
     together are inductive), INV (prove, k = 1: the invariant alone holds initially and is inductive), IMPL (bmc depth 1
     from an arbitrary state: the invariant implies the property), SANE (cover from an arbitrary state: a bad output
     can be 1, so IMPL is not vacuous). Red checks, the stated defects: RED-ALL (every clause dropped: the property
     alone at k = 1, known not inductive from the k-induction runs), RED-D<j> (clause j dropped, j = first, middle,
     last; predicted not inductive).
A passing INDP is itself a proof of the property on the model, whatever produced the invariant: a wrong column
mapping or polarity can only make the checks red, never green.

Job binding (W7-JFIX, main-session ruling W7-108 after the blind cases of W7-JUDGE-E; checked before step 1, each a
gate, the certificate is refused when one fails and no solver runs):
  JOB    the SBY status of the job (<job>/<name>/status) is PASS: the runner's own PDR finished with PASS (A6; a job
         whose PDR timed out or failed has no PASS to certify, whatever f3_cert's own PDR does); and the last
         "DONE (<status>, rc=<n>)" line of SBY's log <job>/<name>/logfile.txt says PASS too (W7-JFIX2, case C12: an
         edited status file alone is refused);
  ENGINE the job's [engines] section (<job>/<name>/config.sby, else <job>/<name>.sby) is abc pdr;
  MODEL  first the files of the job are bound to what the runner recorded (W7-JFIX2, ruling W7-135 A10 (b), case
         C19c; files_binding): SBY's copy <job>/<name>/config.sby equals the runner's <job>/<name>.sby; every [files]
         entry of it lies in the runner's own view copy <job>/view/; src/ holds exactly those files, each byte-equal to
         its view/ copy; model/design.ys (after SBY's "# running in" comment) begins with the .sby's [script] lines;
         and where the runner recorded a hash of a view file (result.json "VIEW view <file> sha256=<h>": chip, core
         jobs; since W7-F3 round 6 also the runner's self-test view st_design.v) view/<file> has it; and SBY's own
         model scripts model/design_prep.ys and design_aiger.ys have the sha256 the runner recorded in result.json
         after SBY returned ("sbymodel": "SBYMODEL model/<file> sha256=<h>", run_formal.sby_model_record; W7-F3 round 6,
         ROUND6.md item 1): a job without that record, or with "missing", is refused (before, f3_cert a63fa7bc re-ran
         the scripts as found, so a swapped script with the model rebuilt from it was certified). Then
         the AIGER file belongs to the job (C7): SBY records the model as the chain src/ -> model/design.ys ->
         design.il -> design_prep.ys -> design_prep.il -> design_aiger.ys -> design_aiger.aig (SBY's own commands: yosys
         -ql in src/ and in model/); f3_cert re-runs that recorded chain on copies under <out>/regen/ and requires the
         regenerated design_aiger.aig to have the sha256 of the file it certifies (SBY v0.69 writes no checksum of its
         model; the regenerated design.il and design_prep.il are compared for the reader);
  TREE   (W7-JFIX4, ruling W7-179; blind cases F03, F07, F09, F10, F15 of W7-JUDGE-E3 broke the
         three gates above, each by editing a record inside the job directory together with the file it records). The
         source of truth is the staged tree (--tree, default the tree this file is in; --commit checks its .staged) and
         its job table (JOB_TABLES: test/formal/jobs.py and the blind tester's tables), never the job directory:
         derive_job builds the job NAME (the --job directory's name) as the tree's runner builds it (run_formal.py's
         view builders and job table, in a fresh interpreter, into <out>/derive/), without SBY; tree_binding then
         compares the job directory with it, every record there being evidence only: the table's job must be an abc pdr
         proof declared to pass; result.json's job fields (defines included), status, got, ok, failed and VIEW lines
         must be the table's and the derived ones; SBY's status file and every DONE line of its logfile PASS; <name>.sby
         and config.sby equal to the derived .sby (paths under the job directory's parent, where the runner wrote it),
         every [files] entry a derived file; view/ and src/ hold exactly the derived files, byte-equal (view/ also the
         files the derived [script] writes there when SBY runs, and nothing else: W7-JFIX5, blind case T01 of
         W7-JUDGE-E4). --tree must be the tree this file is in (W7-JFIX5, case T18: a second tree with a copied .staged
         was certified); any other tree is refused before the gates. Then the judge
         rebuilds the model inputs from the tree: SBY itself runs on the derived .sby (sby_model_only: stopped when its
         engine starts, the AIGER model then complete), and model_binding requires the job's model/design.ys,
         design_prep.ys, design_aiger.ys (SBY's '# running in' line and the job root aside) and design_aiger.aig to equal
         the judge's. The certificate (step 1 on) and PROP use the judge's own model and the derived files.
  PROP   --prop names the property the certificate is for (A5 b): some assertion of the judge's own design_prep.il
         ($assert, or $check with FLAVOR assert) has, on its source line, a tag `// @TAG` with --prop as one of the
         dash-separated parts of TAG (case-blind: h1 ~ @H1-IDLE, range ~ @ST-RANGE); else refused.
RED-ALL is a premise check of the F3 properties, not a gate (A4 a): a property inductive on its own at k = 1 gets a
CERT ... PREMISE line and is not refused. Vacuous assumptions stay refused by SANE (A7 b).
Limits of TREE (W7-JFIX4): a job whose view the runner builds other than run_formal.py does (f3_pinrun.py's drain
starts) is refused (its derived view differs); a job directory moved after the run is refused (its .sby names the old
root).

usage: f3_cert.py --job out/f/f3_pdr_h1 --prop h1 --out out/cert/h1 [--tree THIS-TREE] [--commit ID] [--abc-timeout S]
                  [--timeout S]
       f3_cert.py --selftest                       (offline: no yosys or solver)
       f3_cert.py --selftest-jobs OUT [--judge F]  (tools: the blind cases C1 C2 F01 F03 F07 F09 F10 F11 F15 T1 T01
                                                    T18 on real job directories, the tester's edits)
Output lines: CERT <prop> JOB|ENGINE|MODEL|TREE|PROP ... OK|WRONG, CERT-ABC, CERT-INV, CERT-MAP,
CERT <prop> <check> expect=.. got=.. OK|WRONG, CERT <prop> PREMISE ..., CERT SUMMARY."""
import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time


# ---------------------------------------------------------------- AIGER
def read_aiger(path):
    """Binary (aig) or ASCII (aag) AIGER 1.9 without justice/fairness. Literals as in the file."""
    data = open(path, "rb").read()
    pos = 0

    def line():
        nonlocal pos
        e = data.index(b"\n", pos)
        s = data[pos:e].decode()
        pos = e + 1
        return s

    hdr = line().split()
    kind = hdr[0]
    if kind not in ("aig", "aag"):
        raise ValueError(f"{path}: not AIGER ({kind!r})")
    nums = [int(x) for x in hdr[1:]] + [0] * (10 - len(hdr))
    M, I, L, O, A, B, C, J, F = nums[:9]
    if J or F:
        raise ValueError(f"{path}: justice/fairness sections are not supported")
    if kind == "aag":
        inputs = [int(line()) for _ in range(I)]
    else:
        inputs = [2 * (i + 1) for i in range(I)]
    latches = []
    for i in range(L):
        p = [int(x) for x in line().split()]
        if kind == "aag":
            lit, nxt, rest = p[0], p[1], p[2:]
        else:
            lit, nxt, rest = 2 * (I + 1 + i), p[0], p[1:]
        init = rest[0] if rest else 0
        latches.append((lit, nxt, "x" if init == lit else init))
    outs = [int(line()) for _ in range(O)]
    bads = [int(line()) for _ in range(B)]
    cons = [int(line()) for _ in range(C)]
    ands = []
    if kind == "aag":
        for _ in range(A):
            ands.append(tuple(int(x) for x in line().split()))
    else:
        def varint():
            nonlocal pos
            x, sh = 0, 0
            while True:
                ch = data[pos]
                pos += 1
                x |= (ch & 0x7F) << sh
                sh += 7
                if not ch & 0x80:
                    return x
        for i in range(A):
            lhs = 2 * (I + L + i + 1)
            r0 = lhs - varint()
            r1 = r0 - varint()
            ands.append((lhs, r0, r1))
    return dict(M=M, I=I, L=L, inputs=inputs, latches=latches, outs=outs, bads=bads, cons=cons, ands=ands)


def write_aig_binary(g):
    """For the self-test only: g with inputs 2..2I, latches next, ands in order."""
    I, L = len(g["inputs"]), len(g["latches"])
    hdr = f"aig {g['M']} {I} {L} {len(g['outs'])} {len(g['ands'])} {len(g['bads'])} {len(g['cons'])}\n"
    out = bytearray(hdr.encode())
    for lit, nxt, init in g["latches"]:
        out += (f"{nxt} {init}\n" if init else f"{nxt}\n").encode()
    for x in g["outs"] + g["bads"] + g["cons"]:
        out += f"{x}\n".encode()
    for lhs, r0, r1 in g["ands"]:
        for d in (lhs - r0, r0 - r1):
            while d >= 0x80:
                out.append((d & 0x7F) | 0x80)
                d >>= 7
            out.append(d)
    return bytes(out)


# ---------------------------------------------------------------- invariant
def read_pla(path):
    n, names, cubes = None, None, []
    for ln in open(path):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith(".i "):
            n = int(s.split()[1])
        elif s.startswith(".ilb"):
            names = s.split()[1:]
        elif s.startswith("."):
            continue
        else:
            parts = s.split()
            if len(parts) > 1 and parts[1] != "1":
                raise ValueError(f"{path}: cube with output {parts[1]!r}")
            if n is not None and len(parts[0]) != n:
                raise ValueError(f"{path}: cube of width {len(parts[0])}, .i {n}")
            if set(parts[0]) - set("01-"):
                raise ValueError(f"{path}: cube {parts[0]!r}")
            cubes.append(parts[0])
    if n is None:
        raise ValueError(f"{path}: no .i line")
    if names is not None and len(names) != n:
        raise ValueError(f"{path}: .ilb has {len(names)} names, .i {n}")
    return n, names, cubes


def latch_names(abc_log):
    """name -> latch index from ABC's print_io line 'Latches (N): name(out=in) ...'."""
    for ln in abc_log.splitlines():
        m = re.match(r"\s*Latches\s*\((\d+)\)\s*:(.*)$", ln)
        if m:
            toks = m.group(2).split()
            if len(toks) != int(m.group(1)):
                raise ValueError(f"print_io lists {len(toks)} latches, header {m.group(1)}")
            d = {}
            for k, t in enumerate(toks):
                for nm in re.findall(r"[^\s()=]+", t):
                    d.setdefault(nm, k)
            return d
    return None


def place_columns(n, names, L, abc_log):
    """Column -> latch index of the folded network; how they were placed."""
    if names is None:
        if n != L:
            raise ValueError(f"invariant without .ilb has {n} columns, the network {L} latches")
        return list(range(n)), "positional"
    d = latch_names(abc_log)
    if d is None:
        raise ValueError("invariant has .ilb names but the ABC log has no print_io latch list")
    cols, how = [], set()
    for nm in names:
        if nm in d:
            cols.append(d[nm])
            how.add("print_io")
        else:
            raise ValueError(f"invariant column {nm!r} is not a latch name of print_io")
    if len(set(cols)) != len(cols):
        raise ValueError("two invariant columns name the same latch")
    return cols, "+".join(sorted(how))


def cubes_to_lits(cubes, cols):
    """Each cube as [(latch index, value)]."""
    return [[(cols[k], ch == "1") for k, ch in enumerate(c) if ch != "-"] for c in cubes]


def latch_survivors(g):
    """Latch indices of g that ABC keeps, in order, under two hypotheses (fold and strash renumber the kept latches
    contiguously, run w7f3-r2a: 23678 -> 23670 latches, names l00000 ... l23669): (coi) the sequential cone of influence
    of the outputs, bad outputs and constraints; (nondangling) every latch that something other than an unused node
    reads (fixpoint). The caller takes the one whose count matches the folded network (or one less: a fold flag)."""
    andmap = {lhs >> 1: (r0, r1) for lhs, r0, r1 in g["ands"]}
    latvar = {lit >> 1: k for k, (lit, nxt, init) in enumerate(g["latches"])}
    roots = [x >> 1 for x in g["outs"] + g["bads"] + g["cons"]]
    seen, stack = set(), list(roots)
    while stack:
        v = stack.pop()
        if v == 0 or v in seen:
            continue
        seen.add(v)
        if v in andmap:
            stack += [andmap[v][0] >> 1, andmap[v][1] >> 1]
        elif v in latvar:
            stack.append(g["latches"][latvar[v]][1] >> 1)
    coi = [k for k, (lit, _, _) in enumerate(g["latches"]) if lit >> 1 in seen]
    alive = set(andmap) | set(latvar)
    while True:
        used = set(roots)
        for v in alive:
            if v in andmap:
                used.update((andmap[v][0] >> 1, andmap[v][1] >> 1))
            elif v in latvar:
                used.add(g["latches"][latvar[v]][1] >> 1)
        nxt = {v for v in alive if v in used}
        if nxt == alive:
            break
        alive = nxt
    nondangling = [k for k, (lit, _, _) in enumerate(g["latches"]) if lit >> 1 in alive]
    return [("coi", coi), ("nondangling", nondangling)]


def b_mapping(g0, Lf):
    """folded latch index -> (literal in g0 or None for a constant-0 fold flag), and a description; None if no
    hypothesis matches the folded latch count."""
    for name, keep in [("identity", list(range(g0["L"])))] + latch_survivors(g0):
        if len(keep) == Lf:
            return (lambda i, keep=keep: g0["latches"][keep[i]][0]), f"{name}: {len(keep)} latches kept in order"
        if len(keep) + 1 == Lf:
            return ((lambda i, keep=keep: None if i == len(keep) else g0["latches"][keep[i]][0]),
                    f"{name}: {len(keep)} latches kept in order, folded latch {len(keep)} (fold flag) = 0")
    return None, None


# ---------------------------------------------------------------- Verilog
def lit_expr(lit):
    if lit < 2:
        return "1'b1" if lit else "1'b0"
    v = f"n{lit >> 1}"
    return f"~{v}" if lit & 1 else v


def to_verilog(g, cubes, latch_lit, drops, title):
    """One module f3_cert(clk, pi). cubes: [[(latch idx, value)]] over g's latches; latch_lit(idx) gives the literal of
    the latch in g, or None for a constant-0 latch (fold flag). Only the cone of influence is written."""
    andmap = {lhs >> 1: (r0, r1) for lhs, r0, r1 in g["ands"]}
    latmap = {lit >> 1: (nxt, init) for lit, nxt, init in g["latches"]}
    inpos = {lit >> 1: k for k, lit in enumerate(g["inputs"])}
    props = g["bads"] if g["bads"] else g["outs"]
    # cubes: literals of latch indices, constant-0 latches substituted (a cube asking 1 of it is dropped: it matches no
    # state on the constrained traces; a literal asking 0 of it is true)
    ccubes = []
    for c in cubes:
        lits, dead = [], False
        for idx, val in c:
            lit = latch_lit(idx)
            if lit is None:
                if val:
                    dead = True
                    break
                continue
            lits.append((lit, val))
        if not dead:
            ccubes.append(lits)
    roots = [x >> 1 for x in props + g["cons"]] + [lit >> 1 for c in ccubes for lit, _ in c]
    need, stack = set(), list(roots)
    while stack:
        v = stack.pop()
        if v == 0 or v in need:
            continue
        need.add(v)
        if v in andmap:
            stack += [andmap[v][0] >> 1, andmap[v][1] >> 1]
        elif v in latmap:
            stack.append(latmap[v][0] >> 1)
    w = [f"// generated by test/formal/f3_cert.py: {title}",
         "`ifdef CERT_FREE", "`define I0", "`define I1", "`else", "`define I0 = 1'b0", "`define I1 = 1'b1", "`endif",
         "module f3_cert (input wire clk, input wire [%d:0] pi);" % max(len(g["inputs"]) - 1, 0)]
    nl = 0
    for v in sorted(need):
        if v in inpos:
            w.append(f"wire n{v} = pi[{inpos[v]}];")
        elif v in latmap:
            init = latmap[v][1]
            w.append(f"reg n{v}{'' if init == 'x' else (' `I1' if init == 1 else ' `I0')};")
            nl += 1
    for v in sorted(need):
        if v in latmap:
            w.append(f"always @(posedge clk) n{v} <= {lit_expr(latmap[v][0])};")
        elif v in andmap:
            w.append(f"wire n{v} = {lit_expr(andmap[v][0])} & {lit_expr(andmap[v][1])};")
    w.append("`ifdef FORMAL")
    for k, c in enumerate(g["cons"]):
        w.append(f"always @(*) assume ({lit_expr(c)});  // AIGER constraint {k}")
    for k, b in enumerate(props):
        w.append(f"wire bad{k} = {lit_expr(b)};")
    w.append("wire bad_any = " + (" | ".join(f"bad{k}" for k in range(len(props))) or "1'b0") + ";")
    for j, c in enumerate(ccubes):
        cl = " | ".join(lit_expr(lit ^ 1) if val else lit_expr(lit) for lit, val in c) or "1'b0"
        if j in drops:
            w += [f"`ifdef DROP_{j}", f"wire cl{j} = 1'b1;", "`else", f"wire cl{j} = {cl};", "`endif"]
        else:
            w.append(f"wire cl{j} = {cl};")
    w += ["`ifdef DROP_ALL", "wire inv = 1'b1;", "`else",
          "wire inv = " + (" & ".join(f"cl{j}" for j in range(len(ccubes))) or "1'b1") + ";", "`endif",
          "`ifdef CHK_INV", "always @(*) assert (inv);", "`endif",
          "`ifdef ASM_INV", "always @(*) assume (inv);", "`endif",
          "`ifdef CHK_BAD"] + [f"always @(*) assert (!bad{k});" for k in range(len(props))] + [
          "`endif", "`ifdef COV_BAD", "always @(*) cover (bad_any);", "`endif", "`endif", "endmodule"]
    stats = dict(nodes=len(need), latches=nl, clauses=len(ccubes), dropped_by_const=len(cubes) - len(ccubes),
                 props=len(props), cons=len(g["cons"]))
    return "\n".join(w) + "\n", stats


# ---------------------------------------------------------------- processes
def run_cmd(args, cwd, timeout):
    """(output, 'rc=N' or 'TIMEOUT'); the whole process group is killed on the time limit."""
    p = subprocess.Popen(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         start_new_session=True)
    try:
        out, _ = p.communicate(timeout=timeout)
        return out, f"rc={p.returncode}"
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        out, _ = p.communicate()
        return out or "", "TIMEOUT"


# ---------------------------------------------------------------- SBY
def run_sby(d, name, vfile, mode, defines, timeout):
    os.makedirs(d, exist_ok=True)
    defs = " ".join(f"-D{x}" for x in defines)
    sby = os.path.join(d, name + ".sby")
    open(sby, "w").write(f"[options]\nmode {mode}\ndepth 1\n\n[engines]\nsmtbmc yices\n\n[script]\n"
                         f"read_verilog -formal {defs} {os.path.basename(vfile)}\nprep -top f3_cert\n\n"
                         f"[files]\n{os.path.abspath(vfile)}\n")
    t0 = time.time()
    out, rc = run_cmd(["sby", "-f", name + ".sby"], d, timeout)
    st = re.findall(r"DONE \((\w+), rc=\d+\)", out)
    status = "TIMEOUT" if rc == "TIMEOUT" else (st[-1] if st else "NOSTATUS")
    open(os.path.join(d, name + ".log"), "w").write(out)
    reached = len(re.findall(r"Reached cover statement", out))
    summ = [ln.split("summary: ", 1)[1] for ln in out.splitlines() if "summary: engine" in ln]
    return status, round(time.time() - t0, 1), reached, summ


CHECKS = [  # name, mode, defines, expected status (cover: reached), stated as the prediction before any run
    ("INDP", "prove", ["CHK_INV", "CHK_BAD"], "PASS"),
    ("INV", "prove", ["CHK_INV"], "PASS"),
    ("IMPL", "bmc", ["CERT_FREE", "ASM_INV", "CHK_BAD"], "PASS"),
    ("SANE", "cover", ["CERT_FREE", "COV_BAD"], "REACHED"),
    ("RED-ALL", "prove", ["DROP_ALL", "CHK_BAD"], "NOTPASS"),
]


def judge(expect, status, reached):
    if expect == "REACHED":
        return status == "PASS" and reached > 0
    if expect == "NOTPASS":
        return status in ("FAIL", "UNKNOWN")
    return status == expect


GATES = ("INDP", "INV", "IMPL", "SANE")  # RED-ALL: premise check (A4 a); RED-D<j>: prediction


def is_gate(cname):
    return cname in GATES


# ---------------------------------------------------------------- job binding (W7-JFIX)
def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def read_status(wdir):
    """First word of SBY's status file, or None."""
    try:
        w = open(os.path.join(wdir, "status")).read().split()
    except OSError:
        return None
    return w[0] if w else None


DONE = re.compile(r"\bDONE \((\w+), rc=\d+\)")


def log_done(wdir):
    """The status of the last "DONE (<status>, rc=<n>)" line of SBY's logfile.txt, or None."""
    try:
        m = DONE.findall(open(os.path.join(wdir, "logfile.txt"), errors="replace").read())
    except OSError:
        return None
    return m[-1] if m else None


def sby_section(path, sec):
    """The lines of section [sec] of an SBY file (trailing blank lines dropped; comments kept: SBY copies them)."""
    lines, on = [], False
    for ln in open(path, errors="replace"):
        s = ln.rstrip("\n").rstrip()
        if s.startswith("[") and s.endswith("]"):
            on = s == f"[{sec}]"
        elif on:
            lines.append(s)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def view_records(job):
    """{file: sha256} of the runner's "VIEW view <file> sha256=<h>" lines in <job>/result.json ({} when none)."""
    import json
    try:
        res = json.load(open(os.path.join(job, "result.json")))
    except (OSError, ValueError):
        return {}
    out = {}
    for ln in res.get("view", []) if isinstance(res, dict) else []:
        m = re.match(r"VIEW view (\S+) sha256=([0-9a-f]{64})\b", str(ln))
        if m:
            out[m.group(1)] = m.group(2)
    return out


MODEL_SCRIPTS = ("design_prep.ys", "design_aiger.ys")


def model_records(job):
    """{file: sha256 or None} of the runner's "SBYMODEL model/<file> sha256=<h>" lines in <job>/result.json (key
    "sbymodel"; test/formal/run_formal.py sby_model_record, read after SBY returned; W7-F3 round 6). A value that is not
    a sha256 (the runner writes "missing" for a file SBY did not write) is None."""
    try:
        res = json.load(open(os.path.join(job, "result.json")))
    except (OSError, ValueError):
        return {}
    out = {}
    for ln in res.get("sbymodel", []) if isinstance(res, dict) else []:
        m = re.fullmatch(r"SBYMODEL model/(\S+) sha256=(\S+)", str(ln))
        if m:
            out[m.group(1)] = m.group(2) if re.fullmatch(r"[0-9a-f]{64}", m.group(2)) else None
    return out


def files_binding(job, name):
    """A10 (b): the job's SBY files and src/ are the runner's (module docstring, MODEL). None, or the reason."""
    wdir = os.path.join(job, name)
    sby, cfg = os.path.join(job, name + ".sby"), os.path.join(wdir, "config.sby")
    try:
        a = [ln.rstrip() for ln in open(sby, errors="replace").read().rstrip().splitlines()]
        b = [ln.rstrip() for ln in open(cfg, errors="replace").read().rstrip().splitlines()]
    except OSError as e:
        return f"config.sby or {name}.sby unreadable: {e}"
    if a != b:
        return f"config.sby (SBY's copy) differs from the runner's {name}.sby"
    entries = [ln.split() for ln in sby_section(sby, "files") if ln.strip() and not ln.lstrip().startswith("#")]
    if not entries:
        return "[files] of the job lists no file"
    want = {}
    for e in entries:
        if len(e) not in (1, 2):
            return f"[files] entry {' '.join(e)!r} not understood"
        path = e[-1]
        d = os.path.dirname(os.path.normpath(path))
        if os.path.basename(d) != "view" or os.path.basename(os.path.dirname(d)) != name:
            return f"[files] entry {path} is not in the runner's view copy <job>/view/ of job {name}"
        dest = e[0] if len(e) == 2 else os.path.basename(path)
        if "/" in dest or dest in want:
            return f"[files] destination {dest!r} not a plain unique file name"
        want[dest] = os.path.basename(path)
    srcd, viewd = os.path.join(wdir, "src"), os.path.join(job, "view")
    try:
        have = sorted(os.listdir(srcd))
    except OSError as e:
        return f"src/ unreadable: {e}"
    if have != sorted(want):
        return f"src/ holds extra or missing files: src/ {have}, [files] {sorted(want)}"
    for dest, vb in sorted(want.items()):
        sp, vp = os.path.join(srcd, dest), os.path.join(viewd, vb)
        if not (os.path.isfile(sp) and not os.path.islink(sp)) or not os.path.isfile(vp):
            return f"src/{dest} or view/{vb} is not a regular file"
        if open(sp, "rb").read() != open(vp, "rb").read():
            return f"src/{dest} differs from the runner's view copy view/{vb} ({sha256(sp)[:16]} vs {sha256(vp)[:16]})"
    for f, h in sorted(view_records(job).items()):
        vp = os.path.join(viewd, f)
        if not os.path.isfile(vp) or sha256(vp) != h:
            return (f"view/{f} sha256 {sha256(vp)[:16] if os.path.isfile(vp) else 'missing'} is not the runner's "
                    f"record {h[:16]} (result.json)")
    script = [ln for ln in sby_section(sby, "script")]
    try:
        ys = [ln.rstrip() for ln in open(os.path.join(wdir, "model", "design.ys"), errors="replace").read().splitlines()]
    except OSError as e:
        return f"model/design.ys unreadable: {e}"
    if ys and ys[0].startswith("# running in"):
        ys = ys[1:]
    if ys[:len(script)] != script:
        return "model/design.ys does not begin with the [script] lines of the job's .sby"
    rec = model_records(job)
    for f in MODEL_SCRIPTS:  # W7-F3 round 6: SBY's own model scripts are the ones the runner recorded after SBY returned
        p, h = os.path.join(wdir, "model", f), rec.get(f)
        if h is None:
            return (f"result.json records no sha256 of model/{f} (the runner's SBYMODEL record, written after SBY "
                    f"returned; W7-F3 round 6)")
        if not os.path.isfile(p) or sha256(p) != h:
            return (f"model/{f} sha256 {sha256(p)[:16] if os.path.isfile(p) else 'missing'} is not the runner's record "
                    f"{h[:16]} (result.json SBYMODEL)")
    return None


def sby_engines(job, name):
    """The lines of the [engines] section of the job's SBY file (SBY's copy in the work directory first)."""
    for f in (os.path.join(job, name, "config.sby"), os.path.join(job, name + ".sby")):
        if os.path.exists(f):
            lines, on = [], False
            for ln in open(f):
                s = ln.strip()
                if s.startswith("[") and s.endswith("]"):
                    on = s == "[engines]"
                elif on and s and not s.startswith("#"):
                    lines.append(" ".join(s.split()))
            return lines, f
    return None, None


def is_pdr(engines):
    return bool(engines) and all(e == "abc pdr" for e in engines)


LOC = re.compile(r"([A-Za-z0-9_.]+\.s?vh?):(\d+)\.\d+-\d+\.\d+")


def il_assert_locs(text):
    """(file basename, line) of every assertion cell in an RTLIL text: $assert, or $check with FLAVOR "assert"."""
    locs, attrs, cell = [], {}, None
    for ln in text.splitlines():
        s = ln.strip()
        if cell is not None:  # inside a cell: parameter, connect, end
            if s.startswith("parameter \\FLAVOR"):
                cell["flavor"] = s.split(None, 2)[2].strip().strip('"')
            elif s == "end":
                if cell["type"] == "$assert" or (cell["type"] == "$check" and cell["flavor"] == "assert"):
                    m = LOC.search(cell["src"]) or re.search(r"([A-Za-z0-9_.]+\.s?vh?):(\d+)", cell["name"])
                    locs.append((m.group(1), int(m.group(2))) if m else None)
                cell = None
            continue
        if s.startswith("attribute "):
            p = s.split(None, 2)
            if len(p) == 3:
                attrs[p[1]] = p[2]
        elif s.startswith("cell "):
            p = s.split()
            cell = dict(type=p[1], name=p[2] if len(p) > 2 else "", src=attrs.get("\\src", ""), flavor=None)
            attrs = {}
        else:
            attrs = {}
    return locs


def assert_tags(locs, dirs):
    """Tags `@TAG` on the source lines of the assertions (files looked up by basename in dirs, in order)."""
    tags, cache = [], {}
    for loc in locs:
        if loc is None:
            continue
        base, n = loc
        if base not in cache:
            cache[base] = None
            for d in dirs:
                f = os.path.join(d, base)
                if os.path.exists(f):
                    cache[base] = open(f, errors="replace").read().splitlines()
                    break
        ls = cache[base]
        if ls and 0 < n <= len(ls):
            tags += re.findall(r"@([A-Za-z0-9][A-Za-z0-9_-]*)", ls[n - 1].split("//", 1)[1] if "//" in ls[n - 1] else "")
    return sorted(set(tags))


def prop_matches(prop, tags):
    return bool(prop) and any(prop.upper() in t.upper().split("-") for t in tags)


def names_wdir(ys_text, wdir):
    """True iff a command line (not a comment: SBY heads each script with '# running in <workdir>/...') of a yosys
    script names the job's work directory."""
    w = os.path.abspath(wdir)
    return any(w in ln for ln in ys_text.splitlines() if not ln.lstrip().startswith("#"))


def rewrite_ys(text, wdir, newroot):
    """A recorded yosys script for the regenerated chain: an absolute path into the job directory (the parent of the
    work directory; the runner's design.ys writes `tee -q -o <job>/view/cells_*.txt`, run jfix-rg) is moved to newroot;
    a command naming the work directory itself is refused. Returns (text, number of lines changed, error or None)."""
    if names_wdir(text, wdir):
        return text, 0, "names the job's work directory by an absolute path"
    jd = os.path.dirname(os.path.abspath(wdir))
    out, n = [], 0
    for ln in text.splitlines(keepends=True):
        if not ln.lstrip().startswith("#") and jd + "/" in ln:
            ln = ln.replace(jd + "/", newroot.rstrip("/") + "/")
            n += 1
        out.append(ln)
    return "".join(out), n, None


def tree_state(d):
    """(path, size, mtime_ns) of every file under d."""
    st = []
    for root, _, files in os.walk(d):
        for f in files:
            p = os.path.join(root, f)
            try:
                s = os.lstat(p)
                st.append((p, s.st_size, s.st_mtime_ns))
            except OSError:
                st.append((p, None, None))
    return sorted(st)


def regen_model(wdir, rdir, timeout):
    """Re-run SBY's recorded model chain of the job on copies under rdir. Returns (dict of sha256 pairs, error). The
    job directory must be unchanged afterwards."""
    shutil.rmtree(rdir, ignore_errors=True)
    jd = os.path.dirname(os.path.abspath(wdir))
    newroot = os.path.join(rdir, "jobroot")
    before = tree_state(jd)
    try:
        shutil.copytree(os.path.join(wdir, "src"), os.path.join(rdir, "src"), symlinks=True)
        os.makedirs(os.path.join(rdir, "model"))
        for root, dirs, _ in os.walk(jd):  # the job's directories, empty, for files the scripts write by absolute path
            for dd in dirs:
                os.makedirs(os.path.join(newroot, os.path.relpath(os.path.join(root, dd), jd)), exist_ok=True)
        for f in ("design.ys", "design_prep.ys", "design_aiger.ys"):
            t, _, err = rewrite_ys(open(os.path.join(wdir, "model", f)).read(), wdir, newroot)
            if err:  # an absolute path into the work directory would overwrite the job's model
                return None, f"model/{f} {err}"
            open(os.path.join(rdir, "model", f), "w").write(t)
    except OSError as e:
        return None, f"copy: {e}"
    for cwd, log, ys in (("src", "../model/design.log", "../model/design.ys"), ("model", "design_prep.log", "design_prep.ys"),
                         ("model", "design_aiger.log", "design_aiger.ys")):
        try:
            out, rc = run_cmd(["yosys", "-ql", log, ys], os.path.join(rdir, cwd), timeout)
        except OSError as e:
            return None, f"yosys {ys}: {e}"
        if rc != "rc=0":
            return None, f"yosys {ys} {rc}: {out[-300:]}"
    if tree_state(jd) != before:
        return None, "the regenerated chain changed a file of the job directory"
    pairs = {}
    for f in ("design.il", "design_prep.il", "design_aiger.aig"):
        a, b = os.path.join(wdir, "model", f), os.path.join(rdir, "model", f)
        pairs[f] = (sha256(a) if os.path.exists(a) else None, sha256(b) if os.path.exists(b) else None)
    return pairs, None


def default_tree():
    """The tree this file is in (<tree>/test/formal/f3_cert.py): the staged tree the judge was run from."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def tree_arg_problem(tree):
    """W7-JFIX5 (ruling W7-184; blind case T18 of W7-JUDGE-E4: --tree <a second tree> --commit <the staged commit> was
    certified, the second tree's .staged being a copy): a certificate binds the staged tree the judge is in, so --tree
    must resolve to default_tree(). None, or the reason. (The gates' own tree argument stays for the self-tests.)"""
    if os.path.realpath(tree) != os.path.realpath(default_tree()):
        return (f"{tree} is not the tree this f3_cert.py is in ({default_tree()}); a certificate binds the judge's own "
                f"staged tree (W7-184)")
    return None


def tree_gate(job, name, prop, out, timeout, tree, commit=None, ctx=None):
    """TREE (W7-JFIX4, ruling W7-179): the job derived from the staged tree and its job table (derive_job), the job
    directory compared with it (tree_binding), the judge's own SBY model of the derived job (sby_model_only) compared
    with the job's (model_binding). Prints CERT <prop> TREE lines; returns None or the reason. ctx gets "own" (the
    judge's SBY work directory) and "view" (the derived view directory) for PROP and the certificate."""
    t0 = time.time()
    staged = None
    try:
        staged = open(os.path.join(tree, ".staged")).read().split()[0]
    except (OSError, IndexError):
        pass
    if commit and not (staged and staged.startswith(commit)):
        print(f"CERT {prop} TREE commit={commit} staged={staged} WRONG | {tree}/.staged", flush=True)
        return f"the tree {tree} is not the staged commit {commit} (.staged {staged})"
    droot = os.path.join(out, "derive")
    dv, err = derive_job(tree, name, droot, timeout=timeout)
    if err:
        print(f"CERT {prop} TREE derive WRONG wall_s={time.time() - t0:.1f} | {err}", flush=True)
        return err
    j = dv["job"]
    print(f"CERT {prop} TREE derive OK wall_s={time.time() - t0:.1f} | job {name} of {dv['table']} in the tree {tree} "
          f"(staged {staged or 'unknown'}): view {j['view']}, engine {j['engine']!r}, mode {j['mode']}, expect "
          f"{j['expect']}, init {j['init']}, defines {j['defines']}, props {j['props']}, plant {j['plant']}; files "
          + ", ".join(f"{os.path.basename(f)} {sha256(f)[:16]}" for f in dv["files"]), flush=True)
    why = tree_binding(job, name, dv)
    print(f"CERT {prop} TREE job-directory {'OK' if why is None else 'WRONG'} | result.json (job, status, got, ok, failed, "
          f"VIEW lines), status and logfile DONE lines, {name}.sby and config.sby, view/ and src/ compared with the derived "
          f"job{': ' + why if why else ''}", flush=True)
    if why:
        return why
    t1 = time.time()
    own, err = sby_model_only(os.path.join(droot, name), name, timeout)
    if err:
        print(f"CERT {prop} TREE own-model WRONG wall_s={time.time() - t1:.1f} | {err}", flush=True)
        return f"the judge's own SBY model of the derived job: {err}"
    why = model_binding(job, name, own, dv)
    pa = os.path.join(own, "model", "design_aiger.aig")
    print(f"CERT {prop} TREE own-model {'OK' if why is None else 'WRONG'} wall_s={time.time() - t1:.1f} | SBY run on the "
          f"derived {name}.sby until its engine started; design_aiger.aig sha256 judge={sha256(pa)} job="
          f"{sha256(os.path.join(job, name, 'model', 'design_aiger.aig'))}; model/design.ys, design_prep.ys, "
          f"design_aiger.ys compared{': ' + why if why else ''}", flush=True)
    if why:
        return why
    if ctx is not None:
        ctx.update(own=own, view=os.path.join(droot, name, "view"))
    return None


def bind_job(job, name, prop, out, timeout, tree=None, commit=None, ctx=None):
    """The job-binding gates JOB, ENGINE, MODEL, TREE, PROP (module docstring). Prints one line each; returns None when
    all pass, else the names of the failed gates. Stops at the first failed gate (later gates need its premise)."""
    wdir = os.path.join(job, name)
    st, done = read_status(wdir), log_done(wdir)
    ok = st == "PASS" and done == "PASS"
    print(f"CERT {prop} JOB status={st} logfile-DONE={done} expect=PASS,PASS {'OK' if ok else 'WRONG'} | "
          f"{os.path.join(wdir, 'status')}, {os.path.join(wdir, 'logfile.txt')} (the runner's PDR must have finished "
          f"with PASS)", flush=True)
    if not ok:
        return ("JOB: the job's SBY status is not PASS" if st != "PASS" else
                "JOB: SBY's logfile.txt does not end in DONE (PASS) (the status file and the log disagree)")
    eng, ef = sby_engines(job, name)
    ok = is_pdr(eng)
    print(f"CERT {prop} ENGINE engines={eng} expect=['abc pdr'] {'OK' if ok else 'WRONG'} | {ef}", flush=True)
    if not ok:
        return "ENGINE: not an abc pdr job"
    aig = os.path.join(wdir, "model", "design_aiger.aig")
    if not os.path.exists(aig):
        print(f"CERT {prop} MODEL got=NO-MODEL WRONG | no model {aig}", flush=True)
        return "MODEL: no AIGER model"
    why = files_binding(job, name)
    print(f"CERT {prop} MODEL files {'bound' if why is None else 'NOT bound'} {'OK' if why is None else 'WRONG'} | "
          f"config.sby = {name}.sby, [files] in <job>/view/, src/ = view/ copies, design.ys = [script], view = "
          f"result.json record (A10 b), design_prep.ys and design_aiger.ys = result.json SBYMODEL record (W7-F3 r6)"
          f"{': ' + why if why else ''}", flush=True)
    if why:
        return f"MODEL: the job's files are not the runner's ({why})"
    t0 = time.time()
    rdir = os.path.join(out, "regen")
    pairs, err = regen_model(wdir, rdir, timeout)
    if err:
        print(f"CERT {prop} MODEL got=ERROR WRONG wall_s={time.time() - t0:.1f} | regenerating SBY's model chain: {err}",
              flush=True)
        return "MODEL: the recorded model chain could not be re-run"
    j, g = pairs["design_aiger.aig"]
    ok = j is not None and j == g
    same = ", ".join(f"{f} {'same' if pairs[f][0] == pairs[f][1] else 'differs'}" for f in ("design.il", "design_prep.il"))
    print(f"CERT {prop} MODEL design_aiger.aig sha256 job={j} regenerated={g} {'OK' if ok else 'WRONG'} "
          f"wall_s={time.time() - t0:.1f} | SBY's recorded chain src/ -> design.ys -> design_prep.ys -> design_aiger.ys "
          f"re-run under {rdir}; {same}", flush=True)
    if not ok:
        return "MODEL: the AIGER file is not the model SBY's recorded chain builds for this job"
    tc = {} if ctx is None else ctx
    why = tree_gate(job, name, prop, out, timeout, tree or default_tree(), commit, tc)
    if why:
        return f"TREE: {why}"
    # PROP on the judge's own model of the derived job, tags read from the files the judge derived (W7-JFIX4)
    locs = il_assert_locs(open(os.path.join(tc["own"], "model", "design_prep.il")).read())
    tags = assert_tags(locs, [os.path.join(tc["own"], "src"), tc["view"]])
    ok = prop_matches(prop, tags)
    print(f"CERT {prop} PROP assertions={len(locs)} tags={tags} {'OK' if ok else 'WRONG'} | --prop must name a tag of "
          f"an assertion of the job", flush=True)
    if not ok:
        return f"PROP: the job has no property {prop!r}"
    return None


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--job")
    ap.add_argument("--prop")
    ap.add_argument("--out")
    ap.add_argument("--abc-timeout", type=int, default=1800)
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--variants", default="B", help="B, or B,A; A also runs when B's gates are not as required")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--selftest-jobs", metavar="OUT", help="W7-JFIX4 blind cases on real job directories (tools)")
    ap.add_argument("--judge", help="--selftest-jobs: the judge file to test (default this file)")
    ap.add_argument("--only", help="--selftest-jobs: comma-separated case ids")
    ap.add_argument("--run-job", nargs=3, metavar=("TREE", "NAME", "OUT"), help=argparse.SUPPRESS)
    ap.add_argument("--tree", help="the staged tree the job is derived from: must be the tree this file is in "
                    "(W7-JFIX5), which is also the default")
    ap.add_argument("--commit", help="the staged commit: the tree's .staged must begin with it")
    ap.add_argument("--name", help="the job name (default: the --job directory's name; must equal it)")
    ap.add_argument("--derive", nargs=3, metavar=("TREE", "NAME", "DROOT"), help=argparse.SUPPRESS)
    ap.add_argument("--formal-dir", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.selftest_jobs:
        return selftest_jobs(a.selftest_jobs, a.judge, a.only.split(",") if a.only else None)
    if a.run_job:
        return run_job_mode(*a.run_job)
    if a.derive:
        return derive_mode(*a.derive, formal=a.formal_dir)
    if not (a.job and a.out and a.prop is not None):
        print("CERT SUMMARY bad: usage: --job, --prop and --out are required", flush=True)
        return 2
    job = os.path.abspath(a.job)
    name = os.path.basename(job.rstrip("/"))
    out = os.path.abspath(a.out)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    if a.name is not None and a.name != name:
        print(f"CERT SUMMARY prop={a.prop} bad: refused before any solver ran (TREE: --name {a.name} is not the job "
              f"directory's name {name})", flush=True)
        return 1
    if a.tree is not None:
        why = tree_arg_problem(a.tree)
        if why:
            print(f"CERT SUMMARY prop={a.prop} bad: refused before any solver ran (TREE: --tree {why})", flush=True)
            return 1
    ctx = {}
    why = bind_job(job, name, a.prop, out, a.timeout, tree=os.path.abspath(a.tree) if a.tree else None,
                   commit=a.commit, ctx=ctx)
    if why:
        print(f"CERT SUMMARY prop={a.prop} bad: refused before any solver ran ({why})", flush=True)
        return 1
    # W7-JFIX4: the certificate is for the judge's own model of the job derived from the tree (equal to the job's by
    # the TREE gate), not for the job directory's copy
    aig = os.path.join(ctx["own"], "model", "design_aiger.aig")
    shutil.copy(aig, os.path.join(out, "design.aig"))
    cmd = "read_aiger design.aig; fold; strash; print_io; write_aiger folded.aig; pdr -v -l -d -I inv.pla"
    t0 = time.time()
    log, abc_st = run_cmd(["yosys-abc", "-c", cmd], out, a.abc_timeout)
    open(os.path.join(out, "abc.log"), "w").write(log)
    proved = bool(re.search(r"Property proved|proved|UNSAT", log)) and not re.search(r"Output \d+ .*asserted|failed", log)
    pla = os.path.join(out, "inv.pla")
    tail = " | ".join(ln.strip() for ln in log.splitlines() if re.search(r"proved|invariant|Invariant|Property|"
                                                                          r"Usage|usage|rror|Time", ln))[-600:]
    print(f"CERT-ABC {a.prop} {abc_st} wall_s={time.time() - t0:.1f} proved={proved} inv_file={os.path.exists(pla)} | "
          f"{tail}", flush=True)
    if not os.path.exists(pla):
        print(f"CERT {a.prop} ABC got=NO-INVARIANT WRONG", flush=True)
        print(f"CERT SUMMARY prop={a.prop} ok=0 bad=1 (abc wrote no invariant)", flush=True)
        return 1
    try:
        g0 = read_aiger(os.path.join(out, "design.aig"))
        gf = read_aiger(os.path.join(out, "folded.aig"))
        n, names, cubes = read_pla(pla)
        cols, how = place_columns(n, names, gf["L"], log)
    except (ValueError, OSError) as e:
        print(f"CERT {a.prop} PARSE got=ERROR WRONG | {e}", flush=True)
        print(f"CERT SUMMARY prop={a.prop} ok=0 bad=1 (parse)", flush=True)
        return 1
    lits = cubes_to_lits(cubes, cols)
    zero_hit = sum(1 for c in lits if all(not v for _, v in c))
    print(f"CERT-INV {a.prop} clauses={len(cubes)} columns={n} literals={sum(len(c) for c in lits)} placed={how} "
          f"cubes_matching_all_zero_init={zero_hit} | model L={g0['L']} I={g0['I']} A={len(g0['ands'])} "
          f"B={len(g0['bads'])} C={len(g0['cons'])} O={len(g0['outs'])}; folded L={gf['L']} I={gf['I']} "
          f"A={len(gf['ands'])} O={len(gf['outs'])}", flush=True)
    m = len(cubes)
    drops = sorted({0, m // 2, m - 1}) if m else []
    ok_all = True
    variants = a.variants.split(",")
    for var in variants:
        if var == "B":
            latch_lit, mp = b_mapping(g0, gf["L"])
            if latch_lit is None:
                print(f"CERT {a.prop} B-MAP got=NA WRONG | folded L={gf['L']} vs model L={g0['L']}; kept-latch "
                      f"hypotheses: " + ", ".join(f"{n} {len(k)}" for n, k in latch_survivors(g0)), flush=True)
                ok_all = False
                if "A" not in variants:
                    variants.append("A")  # diagnostic: the same invariant on ABC's folded network
                continue
            g, title = g0, f"{a.prop} variant B: SBY's model {aig} with its constraints, invariant of abc pdr"
        else:
            latch_lit, mp = (lambda i: gf["latches"][i][0]), "identity"
            g, title = gf, f"{a.prop} variant A: ABC's folded network, invariant of abc pdr"
        text, st = to_verilog(g, lits, latch_lit, drops, title)
        vf = os.path.join(out, f"cert_{var}.v")
        open(vf, "w").write(text)
        print(f"CERT-MAP {a.prop} {var} {mp}; cone nodes={st['nodes']} latches={st['latches']} "
              f"clauses={st['clauses']} (dropped as constant: {st['dropped_by_const']}) props={st['props']} "
              f"constraints={st['cons']} verilog_bytes={len(text)}", flush=True)
        checks = list(CHECKS) + [(f"RED-D{j}", "prove", [f"DROP_{j}", "CHK_INV", "CHK_BAD"], "NOTPASS") for j in drops]
        if var == "A":
            checks = [c for c in checks if c[0] in ("INDP", "IMPL")]
        for cname, mode, defs, expect in checks:
            status, wall, reached, summ = run_sby(os.path.join(out, f"sby_{var}"), f"{var}_{cname}", vf, mode, defs,
                                                  a.timeout)
            good = judge(expect, status, reached)
            # INDP, INV, IMPL, SANE are gates (variant B); RED-ALL is a premise check of the F3 properties (A4 a) and
            # RED-D<j> a prediction (a clause may be redundant): reported, not gates
            if not good and is_gate(cname) and var == "B":
                ok_all = False
            note = "" if is_gate(cname) and var == "B" else (
                " (premise check, not a gate)" if cname == "RED-ALL" and var == "B" else " (prediction, not a gate)")
            print(f"CERT {a.prop} {var}-{cname} mode={mode} expect={expect} got={status}"
                  f"{f' reached={reached}' if mode == 'cover' else ''} {'OK' if good else 'WRONG'}{note} wall_s={wall} | "
                  f"{'; '.join(summ)[:300]}", flush=True)
            if cname == "RED-ALL" and var == "B" and status == "PASS":
                print(f"CERT {a.prop} PREMISE the property alone is inductive at k = 1 (RED-ALL PASS): the invariant is "
                      f"not needed for it; reported, not a gate (ruling W7-108 A4)", flush=True)
        if var == "B" and not ok_all and "A" not in variants:
            variants.append("A")  # diagnostic: the same invariant on ABC's folded network
    print(f"CERT SUMMARY prop={a.prop} {'ok' if ok_all else 'bad'}: job PASS (abc pdr), job derived from the tree and "
          f"bound, model the judge's own (= the job's), property in the job; variant B INDP, INV, IMPL, SANE {'as required' if ok_all else 'NOT as required'}", flush=True)
    return 0 if ok_all else 1


def selftest():
    """Parser and writer on a hand-built model: 2-bit counter c (latches l0, l1) counting when input x = 1, bad = c = 3,
    constraint !x | !l1 (x never 1 while l1 = 1): c stays in 0..2. Invariant: block cube l1 = 1, l0 = 1."""
    # vars: x=1, l0=2, l1=3, ands: a4 = x & l0, a5 = ~x & ~l0 (l0 next = x xor l0 = ~(a4) & ~(a5)), a6 = ~a4 & ~a5,
    # a7 = l0 & l1 (bad), a8 = x & l1 (constraint violated when 1), l1 next = l1 xor a4: a9 = a4 & ~l1, a10 = ~a4 & l1,
    # a11 = ~a9 & ~a10 (xnor), next l1 = ~a11
    g = dict(M=11, inputs=[2], latches=[(4, 12, 0), (6, 23, 0)], outs=[], bads=[14], cons=[17],
             ands=[(8, 4, 2), (10, 5, 3), (12, 11, 9), (14, 6, 4), (16, 6, 2), (18, 8, 7), (20, 9, 6), (22, 21, 19)])
    raw = write_aig_binary(g)
    p = os.path.join(os.environ.get("TMPDIR", "/tmp"), "f3_cert_selftest.aig")
    open(p, "wb").write(raw)
    h = read_aiger(p)
    os.remove(p)
    bad = 0
    for k in ("inputs", "latches", "bads", "cons", "ands"):
        exp = [tuple(x) if isinstance(x, tuple) else x for x in g[k]]
        if h[k] != exp:
            print(f"SELFTEST BAD {k}: {h[k]} != {exp}")
            bad += 1
    log = "Latches (2):   l0(lo0=li0)  l1(lo1=li1)\n"
    cols, how = place_columns(2, ["lo1", "lo0"], 2, log)
    if cols != [1, 0] or how != "print_io":
        print(f"SELFTEST BAD columns {cols} {how}")
        bad += 1
    lits = cubes_to_lits(["11"], cols)
    text, st = to_verilog(h, lits, lambda i: h["latches"][i][0], [0], "selftest")
    want = ["reg n2 `I0;", "reg n3 `I0;", "always @(posedge clk) n2 <= n6;", "wire n4 = n2 & n1;",
            "always @(*) assume (~n8);  // AIGER constraint 0", "wire bad0 = n7;", "wire cl0 = ~n3 | ~n2;"]
    for s in want:
        if s not in text:
            print(f"SELFTEST BAD verilog lacks {s!r}")
            bad += 1
    # a constant-0 latch: a cube asking 1 of it is dropped, a literal asking 0 of it is removed
    text2, st2 = to_verilog(h, [[(0, True), (1, True)], [(0, False), (1, True)]],
                            lambda i: None if i == 0 else h["latches"][i][0], [], "selftest2")
    if st2["clauses"] != 1 or "wire cl0 = ~n3;" not in text2:
        print(f"SELFTEST BAD constant latch: {st2} {[l for l in text2.splitlines() if 'cl0' in l]}")
        bad += 1
    # kept latches: g plus latch 2 (reads l1, read by nothing: dangling, outside the cone) -> both hypotheses keep 0, 1
    g3 = dict(h, latches=h["latches"] + [(24, 6, 0)], L=3)
    hy = dict(latch_survivors(g3))
    f, d = b_mapping(g3, 2)
    f1, d1 = b_mapping(g3, 3)
    if hy != {"coi": [0, 1], "nondangling": [0, 1]} or f is None or [f(0), f(1)] != [4, 6] or not d1.startswith("identity"):
        print(f"SELFTEST BAD kept latches {hy} {d} {d1}")
        bad += 1
    n, names, cubes = None, None, None
    pla = os.path.join(os.environ.get("TMPDIR", "/tmp"), "f3_cert_selftest.pla")
    open(pla, "w").write("# Inductive invariant\n.i 2\n.o 1\n.p 1\n.ilb lo0 lo1\n.ob inv\n11 1\n.e\n")
    n, names, cubes = read_pla(pla)
    os.remove(pla)
    if (n, names, cubes) != (2, ["lo0", "lo1"], ["11"]):
        print(f"SELFTEST BAD pla {n} {names} {cubes}")
        bad += 1
    try:
        bad += selftest_binding()
    except Exception as e:  # a missing or broken implementation is a bad case, not a crash
        print(f"SELFTEST BAD binding: {type(e).__name__}: {e}")
        bad += 1
    try:
        bad += selftest_tree()
    except Exception as e:  # W7-JFIX4: a missing or broken implementation is a bad case, not a crash
        print(f"SELFTEST BAD tree: {type(e).__name__}: {e}")
        bad += 1
    try:
        bad += selftest_t18()
    except Exception as e:  # W7-JFIX5: a missing or broken implementation is a bad case, not a crash
        print(f"SELFTEST BAD t18: {type(e).__name__}: {e}")
        bad += 1
    print(f"CERT-SELFTEST SUMMARY {'ok' if not bad else 'bad'} bad={bad}")
    return 1 if bad else 0


def selftest_t18():
    """W7-JFIX5 (W7-JUDGE-E4 T18, ruling W7-184): main() refuses a --tree that is not the tree this file is in, before
    any gate; the same tree under another spelling (a symbolic link to it) is not refused for that reason. No tools: the
    job directory does not exist, so an accepted --tree ends at the JOB gate."""
    import contextlib
    import io
    import tempfile
    bad = 0
    with tempfile.TemporaryDirectory() as td:
        other = os.path.join(td, "tree2")
        os.makedirs(os.path.join(other, "test", "formal"))
        link = os.path.join(td, "same")
        os.symlink(default_tree(), link)
        for what, tree, refused in (("another tree", other, True), ("this tree through a symbolic link", link, False)):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--job", os.path.join(td, "out", "je_st_pdr_not12"), "--prop", "not12", "--out",
                           os.path.join(td, "cert"), "--tree", tree])
            summ = [ln for ln in buf.getvalue().splitlines() if ln.startswith("CERT SUMMARY")]
            got = bool(summ) and "(TREE: --tree" in summ[-1]
            if rc != 1 or got != refused:
                print(f"SELFTEST BAD t18 {what}: rc={rc}, refused for --tree: {got} (expected {refused}) | "
                      f"{summ[-1] if summ else 'no summary'}")
                bad += 1
    return bad


def selftest_binding():
    """The job-binding gates and the gate set (W7-JFIX) on hand-made job directories; no yosys or solver runs."""
    import tempfile
    bad = 0

    def want(what, got, exp):
        nonlocal bad
        if got != exp:
            print(f"SELFTEST BAD {what}: got {got!r}, expected {exp!r}")
            bad += 1
    want("gates", [c for c in ("INDP", "INV", "IMPL", "SANE", "RED-ALL", "RED-D0") if is_gate(c)],
         ["INDP", "INV", "IMPL", "SANE"])  # RED-ALL is a premise check (A4 a), not a gate
    il = "\n".join([
        "module \\st_top", '  attribute \\src "st_design.v:4.15-4.40"', "  wire \\c",
        '  attribute \\src "st_design.v:2.15-2.40"', "  cell $check $check$st_design.v:2$7",
        '    parameter \\FLAVOR "assert"', "    connect \\A \\c", "  end",
        '  attribute \\src "st_design.v:3.15-3.40"', "  cell $check $check$st_design.v:3$8",
        '    parameter \\FLAVOR "assume"', "  end",
        '  attribute \\src "p5.svh:2.5-2.60"', "  cell $assert $assert$p5.svh:2$9", "    connect \\A \\c", "  end",
        "  cell $and $and$x$1", "  end", "end"])
    locs = il_assert_locs(il)
    want("il_assert_locs", locs, [("st_design.v", 2), ("p5.svh", 2)])
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "src")
        os.makedirs(src)
        open(os.path.join(src, "st_design.v"), "w").write(
            "// x\nalways @(*) assert (c != 4'd12);  // @ST-NOT12 (true)\nalways @(*) assume (en);  // @ASSUME-ENV\n")
        open(os.path.join(src, "p5.svh"), "w").write("// p5\nalways @(*) if (a) assert (b);  // @P5-A\n")
        tags = assert_tags(locs, [src])
        want("assert_tags", tags, ["P5-A", "ST-NOT12"])
        for prop, exp in (("not12", True), ("NOT12", True), ("p5", True), ("h1", False), ("range", False),
                          ("assume", False), ("", False)):
            want(f"prop_matches {prop}", prop_matches(prop, tags), exp)
        want("prop_matches range", prop_matches("range", ["ST-RANGE"]), True)
        want("prop_matches h1", prop_matches("h1", ["H1-IDLE", "H1-DISCARD"]), True)
        # job directories as the runner and SBY write them (probe, run jfix2-red2): <job>/<name>.sby, <job>/view/ (the
        # runner's copy of the view), <job>/result.json, <job>/<name>/{status, logfile.txt, config.sby, model/, src/}
        def mkjob(nm, status, engine, model=True, ys_abs=False, done=None, view_hash=None, sbymodel=True):
            job = os.path.join(td, nm)
            w = os.path.join(job, nm)
            os.makedirs(os.path.join(w, "model"))
            os.makedirs(os.path.join(w, "src"))
            os.makedirs(os.path.join(job, "view"))
            if status is not None:
                open(os.path.join(w, "status"), "w").write(status)
            if done is None and status:
                done = status.split()[0]
            if done:
                open(os.path.join(w, "logfile.txt"), "w").write(
                    f"SBY 1:00:00 [{w}] engine_0: ##   0:00:00  finished\nSBY 1:00:00 [{w}] DONE ({done}, rc=0)\n")
            vtext = "module st_top; endmodule  // view\n"
            for d in (os.path.join(job, "view"), os.path.join(w, "src")):
                open(os.path.join(d, "st_design.v"), "w").write(vtext)
            script = "read_verilog -formal -sv st_design.v\nprep -flatten -top st_top\n"
            sby = (f"[options]\nmode prove\n\n[engines]\n{engine}\n\n[script]\n{script}\n[files]\n"
                   f"{job}/view/st_design.v\n")
            open(os.path.join(job, nm + ".sby"), "w").write(sby)
            open(os.path.join(w, "config.sby"), "w").write(sby)
            res = {}
            if view_hash is not None:
                res["view"] = ["VIEW source tt/src/st_design.v sha256=" + "0" * 64,
                               f"VIEW view st_design.v sha256={view_hash} (source)"]
            if model:
                open(os.path.join(w, "model", "design_aiger.aig"), "w").write("aag 0 0 0 0 0\n")
                for f in ("design_prep.ys", "design_aiger.ys"):
                    open(os.path.join(w, "model", f), "w").write(f"# running in {w}/model/\nread_rtlil x.il  # {f}\n")
                open(os.path.join(w, "model", "design.ys"), "w").write(
                    f"# running in {w}/src/\n{script}\nhierarchy -smtcheck\n"
                    + (f"write_rtlil {w}/model/x.il\n" if ys_abs else "write_rtlil ../model/design.il\n"))
            if sbymodel:  # the runner's record of SBY's model scripts after SBY returned (W7-F3 round 6)
                res["sbymodel"] = [
                    f"SBYMODEL model/{f} sha256=" + (sha256(p) if os.path.isfile(p) else "missing")
                    for f in ("design_prep.ys", "design_aiger.ys") for p in [os.path.join(w, "model", f)]]
            if res:
                open(os.path.join(job, "result.json"), "w").write(json.dumps(res))
            return job
        want("read_status PASS", read_status(os.path.join(mkjob("j1", "PASS 0 0", "abc pdr"), "j1")), "PASS")
        want("read_status FAIL", read_status(os.path.join(mkjob("j2", "FAIL 2 0", "abc pdr"), "j2")), "FAIL")
        want("read_status empty", read_status(os.path.join(mkjob("j3", "", "abc pdr"), "j3")), None)
        want("read_status missing", read_status(os.path.join(mkjob("j4", None, "abc pdr"), "j4")), None)
        want("engines pdr", is_pdr(sby_engines(os.path.join(td, "j1"), "j1")[0]), True)
        want("engines smtbmc", is_pdr(sby_engines(mkjob("j5", "PASS 0 0", "smtbmc yices"), "j5")[0]), False)
        o = os.path.join(td, "out")
        os.makedirs(o)
        r = lambda job, nm: (bind_job(job, nm, "not12", o, 60) or "").split(":")[0]  # noqa: E731
        want("bind FAIL job (C7, C3)", r(os.path.join(td, "j2"), "j2"), "JOB")
        want("bind timed-out job (A6, C6a)", r(os.path.join(td, "j3"), "j3"), "JOB")
        want("bind no status", r(os.path.join(td, "j4"), "j4"), "JOB")
        want("bind smtbmc job (C9)", r(os.path.join(td, "j5"), "j5"), "ENGINE")
        want("bind no model", r(mkjob("j6", "PASS 0 0", "abc pdr", model=False), "j6"), "MODEL")
        want("bind chain with an absolute path into the job", r(mkjob("j7", "PASS 0 0", "abc pdr", ys_abs=True), "j7"),
             "MODEL")
        want("bind chain with an absolute path: refused at the re-run, after the file binding",
             (bind_job(os.path.join(td, "j7"), "j7", "not12", o, 60) or "")[:46],
             "MODEL: the recorded model chain could not be r")
        want("regen guard", (regen_model(os.path.join(td, "j7", "j7"), os.path.join(td, "rg"), 60)[1] or "")[:22],
             "model/design.ys names ")
        # W7-JFIX2: JOB also needs SBY's logfile to end in DONE (PASS) (C12); MODEL binds src/ and the .sby to what
        # the runner recorded (A10 b): files_binding, checked before the chain is re-run
        want("bind status PASS, logfile FAIL (C12)", r(mkjob("j8", "PASS 0 0", "abc pdr", done="FAIL"), "j8"), "JOB")
        j9 = mkjob("j9", "PASS 0 0", "abc pdr")
        os.remove(os.path.join(j9, "j9", "logfile.txt"))
        want("bind no logfile", r(j9, "j9"), "JOB")
        j10 = mkjob("j10", "PASS 0 0", "abc pdr")
        open(os.path.join(j10, "j10", "logfile.txt"), "a").write(f"SBY 1:00:01 [{j10}/j10] DONE (FAIL, rc=2)\n")
        want("bind logfile last DONE FAIL", r(j10, "j10"), "JOB")
        fb = lambda job, nm: files_binding(job, nm)  # noqa: E731

        def sub(f, a, b):  # replace a by b in file f (read before the file is opened for writing)
            t = open(f).read()
            if a not in t:
                raise ValueError(f"self-test edit: {a!r} not in {f}")
            open(f, "w").write(t.replace(a, b))
        want("files_binding good job", fb(mkjob("g1", "PASS 0 0", "abc pdr"), "g1"), None)
        vh = sha256(os.path.join(td, "g1", "view", "st_design.v"))
        want("files_binding good job with record", fb(mkjob("g2", "PASS 0 0", "abc pdr", view_hash=vh), "g2"), None)
        b1 = mkjob("b1", "PASS 0 0", "abc pdr")  # C19c: src/ tampered, the model rebuilt from it
        open(os.path.join(b1, "b1", "src", "st_design.v"), "w").write("module st_top; endmodule  // tampered\n")
        want("bind src differs from view (C19c)", (bind_job(b1, "b1", "not12", o, 60) or "")[:43],
             "MODEL: the job's files are not the runner's")
        want("files_binding src differs from view", (fb(b1, "b1") or "")[:20], "src/st_design.v diff")
        b2 = mkjob("b2", "PASS 0 0", "abc pdr")
        open(os.path.join(b2, "b2", "src", "extra.v"), "w").write("// extra\n")
        want("files_binding extra src file", (fb(b2, "b2") or "")[:14], "src/ holds ext")
        b3 = mkjob("b3", "PASS 0 0", "abc pdr")
        os.remove(os.path.join(b3, "b3", "src", "st_design.v"))
        want("files_binding missing src file", (fb(b3, "b3") or "")[:14], "src/ holds ext")
        b4 = mkjob("b4", "PASS 0 0", "abc pdr")
        open(os.path.join(b4, "b4", "config.sby"), "a").write("# changed\n")
        want("files_binding config.sby differs", (fb(b4, "b4") or "")[:10], "config.sby")
        b5 = mkjob("b5", "PASS 0 0", "abc pdr")
        os.makedirs(os.path.join(b5, "other"))
        shutil.copy(os.path.join(b5, "view", "st_design.v"), os.path.join(b5, "other", "st_design.v"))
        for f in (os.path.join(b5, "b5.sby"), os.path.join(b5, "b5", "config.sby")):
            sub(f, f"{b5}/view/", f"{b5}/other/")
        want("files_binding [files] outside view/", (fb(b5, "b5") or "")[:7], "[files]")
        b6 = mkjob("b6", "PASS 0 0", "abc pdr")
        for f in (os.path.join(b6, "b6.sby"), os.path.join(b6, "b6", "config.sby")):
            sub(f, f"{b6}/view/", f"{td}/g1/view/")
        want("files_binding [files] in another job's view/", (fb(b6, "b6") or "")[:7], "[files]")
        b7 = mkjob("b7", "PASS 0 0", "abc pdr", view_hash="f" * 64)
        want("files_binding view differs from result.json", (fb(b7, "b7") or "")[:22], "view/st_design.v sha25")
        b8 = mkjob("b8", "PASS 0 0", "abc pdr")
        ys = os.path.join(b8, "b8", "model", "design.ys")
        sub(ys, "prep -flatten -top st_top", "prep -flatten -top st_other")
        want("files_binding design.ys script differs", (fb(b8, "b8") or "")[:15], "model/design.ys")
        b9 = mkjob("b9", "PASS 0 0", "abc pdr")
        for f in (os.path.join(b9, "b9.sby"), os.path.join(b9, "b9", "config.sby")):
            sub(f, open(f).read().split("[files]")[1], "\n")
        want("files_binding no [files]", (fb(b9, "b9") or "")[:7], "[files]")
        # W7-F3 round 6 (ROUND6.md item 1): MODEL binds SBY's own model scripts model/design_prep.ys and design_aiger.ys
        # to the runner's record in result.json ("sbymodel": SBYMODEL lines, written by run_formal.run_job after SBY
        # returns). f3_cert a63fa7bc re-ran them as found, so a swapped script with the model rebuilt from it passed
        for f in ("design_prep.ys", "design_aiger.ys"):
            nm = "m_" + f[7:-3]
            m = mkjob(nm, "PASS 0 0", "abc pdr")
            open(os.path.join(m, nm, "model", f), "a").write("chformal -assume -remove\n")
            want(f"files_binding swapped {f} (not the runner's SBYMODEL record)", (fb(m, nm) or "")[:6 + len(f)],
                 f"model/{f}")
            want(f"bind swapped {f}: refused before the chain is re-run", (bind_job(m, nm, "not12", o, 60) or "")[:43],
                 "MODEL: the job's files are not the runner's")
        m3 = mkjob("m_norec", "PASS 0 0", "abc pdr", sbymodel=False)
        want("files_binding no SBYMODEL record in result.json", (fb(m3, "m_norec") or "")[:23], "result.json records no ")
        m4 = mkjob("m_missing", "PASS 0 0", "abc pdr")
        h4 = sha256(os.path.join(m4, "m_missing", "model", "design_aiger.ys"))
        sub(os.path.join(m4, "result.json"), f"design_aiger.ys sha256={h4}", "design_aiger.ys sha256=missing")
        want("files_binding SBYMODEL record 'missing' (SBY had written no such file)", (fb(m4, "m_missing") or "")[:23],
             "result.json records no ")
        # the runner's side (ROUND6.md items 1 and 2), red before run_formal.py had it: run_formal.sby_model_record
        # writes the lines model_records reads; build_selftest records the self-test view's hash (VIEW view st_design.v)
        # so that view_records binds self-test jobs as it binds chip and core jobs
        def call(what, fn):
            try:
                return fn()
            except Exception as e:  # a missing function is a bad case of this test, not a crash of the others
                want(f"{what} runs", f"{type(e).__name__}: {e}", None)
                return None
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        R = call("import run_formal", lambda: __import__("run_formal"))
        g3 = mkjob("g3", "PASS 0 0", "abc pdr", sbymodel=False)
        rec = call("run_formal.sby_model_record", lambda: R.sby_model_record(os.path.join(g3, "g3")))
        want("runner SBYMODEL lines", rec, [f"SBYMODEL model/{f} sha256={sha256(os.path.join(g3, 'g3', 'model', f))}"
                                            for f in ("design_prep.ys", "design_aiger.ys")])
        if rec is not None:
            json.dump({"sbymodel": rec}, open(os.path.join(g3, "result.json"), "w"))
            want("files_binding with the runner's own SBYMODEL lines", fb(g3, "g3"), None)
        want("runner SBYMODEL lines of a job without a model",
             call("run_formal.sby_model_record", lambda: R.sby_model_record(os.path.join(td, "nowhere"))),
             ["SBYMODEL model/design_prep.ys sha256=missing", "SBYMODEL model/design_aiger.ys sha256=missing"])
        vd = os.path.join(td, "stview")
        os.makedirs(vd)
        jst = call("jobs st_ok_pdr_pass", lambda: next(j for j in R.J.JOBS if j["name"] == "st_ok_pdr_pass"))
        bs = call("run_formal.build_selftest", lambda: R.build_selftest(jst, vd))
        vl = bs[2] if bs else []
        stv = os.path.join(vd, "st_design.v")
        want("build_selftest VIEW view line", [v for v in vl if v.startswith("VIEW view ")],
             [f"VIEW view st_design.v sha256={sha256(stv) if os.path.isfile(stv) else '?'}"])
        for nm, real in (("g5", True), ("b10", False)):  # b10: view/ (and src/) not the self-test view the runner hashed
            j5 = mkjob(nm, "PASS 0 0", "abc pdr")
            if real and os.path.isfile(stv):
                for d in (os.path.join(j5, "view"), os.path.join(j5, nm, "src")):
                    shutil.copy(stv, os.path.join(d, "st_design.v"))
            r5 = json.load(open(os.path.join(j5, "result.json")))
            r5["view"] = vl
            json.dump(r5, open(os.path.join(j5, "result.json"), "w"))
            want(f"files_binding self-test job, view {'as recorded' if real else 'differs from the VIEW record'}",
                 (fb(j5, nm) or "")[:22], "" if real else "view/st_design.v sha25")
        w = os.path.join(td, "j7", "j7")
        want("names_wdir SBY comment", names_wdir(f"# running in {w}/src/\nread_verilog a.v\n", w), False)
        want("names_wdir command", names_wdir(f"# x\nwrite_rtlil {w}/model/design.il\n", w), True)
        # run jfix-rg: SBY's design.ys of a runner job writes `tee -q -o <job>/view/cells_assert.txt`, an absolute path
        # into the job directory outside the work directory; the regenerated chain must write into its own copy
        jd = os.path.join(td, "j7")
        try:
            t2, n2, e2 = rewrite_ys(f"# running in {w}/src/\nread_verilog a.v\ntee -q -o {jd}/view/cells_assert.txt select "
                                    f"-count t:$assert\n", w, "/R/jobroot")
            want("rewrite_ys job path", (n2, e2, jd in t2.split("\n", 1)[1], "/R/jobroot/view/cells_assert.txt" in t2),
                 (1, None, False, True))
            want("rewrite_ys work dir", rewrite_ys(f"write_rtlil {w}/model/x.il\n", w, "/R/jobroot")[2] is not None, True)
        except NameError as e:
            want("rewrite_ys exists", repr(e), None)
    return bad


# ---------------------------------------------------------------- W7-JFIX4: job tables of the staged tree
# The job tables the judge derives a job from (W7-JFIX4, ruling W7-179): the product table test/formal/jobs.py JOBS and
# the blind tester's tables (the jobs its runners append to jobs.JOBS; docs/plans/w7-judge-e3/je3_runner.py). A table
# file that is absent from the tree is skipped, except jobs.py; a name defined twice with different fields is an error.
JOB_TABLES = (("test/formal", "jobs", "JOBS"), ("test/formal", "jobs_je", "JE_JOBS"),
              ("docs/plans/w7-judge-e2", "jobs_je2", "JE2_JOBS"), ("test/formal", "jobs_je3", "JE3_JOBS"))


def load_tables(tree, formal):
    """{job name: (job dict, table file)} of the tree's job tables. Changes sys.path and imports the tree's modules: call
    it only in a fresh interpreter (the --derive and --run-job modes)."""
    import importlib
    sys.path.insert(0, formal)
    out = {}
    for rel, mod, attr in JOB_TABLES:
        d = formal if rel == "test/formal" else os.path.join(tree, rel)
        f = os.path.join(d, mod + ".py")
        if not os.path.isfile(f):
            if mod == "jobs":
                raise ValueError(f"no job table {f}")
            continue
        if d not in sys.path:
            sys.path.insert(1, d)
        m = importlib.import_module(mod)
        for j in getattr(m, attr):
            nm = j["name"]
            if nm in out and json.dumps(out[nm][0], sort_keys=True, default=str) != json.dumps(j, sort_keys=True,
                                                                                                 default=str):
                raise ValueError(f"job {nm} is defined differently in {out[nm][1]} and {rel}/{mod}.py")
            out.setdefault(nm, (j, f"{rel}/{mod}.py"))
    return out


def sby_section_text(text, sec):
    """The lines of section [sec] of an SBY file's text (as sby_section, on a string)."""
    lines, on = [], False
    for ln in text.splitlines():
        s = ln.rstrip()
        if s.startswith("[") and s.endswith("]"):
            on = s == f"[{sec}]"
        elif on:
            lines.append(s)
    while lines and not lines[-1]:
        lines.pop()
    return lines


VIEWS_WITH_STANDINS = ("chip", "m1", "core", "part")


def derive_mode(tree, name, droot, formal=None):
    """--derive TREE NAME DROOT (run by derive_job in a fresh interpreter): the job NAME as the tree's runner builds it,
    from the tree's job tables and the tree's test/formal/run_formal.py (its view builders, unchanged), into DROOT/NAME
    (view/ and NAME.sby), without running SBY. The .sby text is composed as run_formal.run_job composes it. Prints one
    line "DERIVE-JSON {...}" (name, job, table, sby, files, vlines, root) or "DERIVE-ERROR ..."; exit 0 iff derived."""
    tree = os.path.abspath(tree)
    formal = os.path.abspath(formal or os.path.join(tree, "test", "formal"))
    droot = os.path.abspath(droot)
    try:
        tables = load_tables(tree, formal)
        import run_formal as R
        if os.path.dirname(os.path.abspath(R.__file__)) != formal:
            raise ValueError(f"run_formal imported from {R.__file__}, not from {formal}")
        if name not in tables:
            raise ValueError(f"job {name} is in none of the tree's job tables ({', '.join(t[0] + '/' + t[1] + '.py' for t in JOB_TABLES)})")
        j, table = tables[name]
        a = argparse.Namespace(root=tree, chip=R.CHIP_FILE, out=droot, standins=None, official=None, rtl=None)
        os.makedirs(droot, exist_ok=True)
        d = os.path.join(droot, name)
        vd = os.path.join(d, "view")
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(vd)
        standins = R.standins_dir(a) if j["view"] in VIEWS_WITH_STANDINS else None
        if j["view"] == "selftest":
            files, script, vlines = R.build_selftest(j, vd)
            script += R.cell_count_lines(vd)
        elif j["view"] == "m1":
            files, script, vlines = R.build_m1_view(j, a, standins, vd)
        elif j["view"] == "part":
            files, script, vlines = R.build_part_view(j, a, standins, vd)
        elif j["view"] == "core":
            files, script, vlines = R.build_core_view(j, a, standins, vd)
        else:
            files, script, vlines = R.build_chip_view(j, a, standins, vd)
        opts = [f"mode {j['mode']}", f"depth {j['depth']}"] + list(j.get("opts", []))
        sby = ("[options]\n" + "\n".join(opts) + "\n\n[engines]\n" + j["engine"] + "\n\n[script]\n" + "\n".join(script)
               + "\n\n[files]\n" + "\n".join(files) + "\n")
        open(os.path.join(d, name + ".sby"), "w").write(sby)
        dv = dict(name=name, job=json.loads(json.dumps(j, default=str)), table=table, sby=sby,
                  files=[os.path.abspath(f) for f in files], vlines=list(vlines), root=droot)
        print("DERIVE-JSON " + json.dumps(dv), flush=True)
        return 0
    except Exception as e:  # any failure to derive the job is a refusal of the certificate, never a pass
        print(f"DERIVE-ERROR {type(e).__name__}: {e}", flush=True)
        return 1


def derive_job(tree, name, droot, formal_dir=None, timeout=1800):
    """The job NAME derived from the tree (derive_mode in a fresh interpreter: the tree's modules are imported there,
    not here). Returns (derived dict, None) or (None, reason)."""
    droot = os.path.abspath(droot)
    shutil.rmtree(droot, ignore_errors=True)
    os.makedirs(droot)
    args = [sys.executable, "-I", "-B", os.path.abspath(__file__), "--derive", os.path.abspath(tree), name, droot]
    if formal_dir:
        args += ["--formal-dir", os.path.abspath(formal_dir)]
    out, rc = run_cmd(args, droot, timeout)
    m = [ln for ln in out.splitlines() if ln.startswith("DERIVE-JSON ")]
    if rc != "rc=0" or not m:
        e = [ln for ln in out.splitlines() if ln.startswith("DERIVE-ERROR ")]
        return None, f"the job could not be derived from the tree ({rc}): {(e[-1] if e else out[-300:]).strip()}"
    dv = json.loads(m[-1][len("DERIVE-JSON "):])
    if dv.get("name") != name or os.path.abspath(dv.get("root", "")) != droot:
        return None, "the derivation answered for another job or root"
    return dv, None


def _lines(path):
    return [ln.rstrip() for ln in open(path, errors="replace").read().rstrip().splitlines()]


def tree_binding(job, name, dv):
    """W7-JFIX4 (ruling W7-179): the job directory compared with the job the judge derived from the tree (dv,
    derive_job). Every record of the job directory is evidence here; the derived job is the reference. Returns None, or
    the reason, headed by its category: TABLE (the table's job is no abc pdr proof declared to pass), RESULT
    (result.json disagrees with the table and the derived view: job fields, status, got, ok, failed, VIEW lines), STATUS
    (SBY's status file or a DONE line of its logfile is not PASS), SBY (the .sby or config.sby is not the derived one,
    or names a file the judge did not derive), FILES (view/ or src/ holds other files or other bytes)."""
    j = dv["job"]
    if j.get("engine") != "abc pdr" or j.get("mode") != "prove" or j.get("expect") != "pass":
        return (f"TABLE: the table's job {name} ({dv['table']}) is engine {j.get('engine')!r}, mode {j.get('mode')!r}, "
                f"expect {j.get('expect')!r}: a certificate is only for an abc pdr proof the table declares to pass")
    try:
        res = json.load(open(os.path.join(job, "result.json")))
    except (OSError, ValueError) as e:
        return f"RESULT: result.json unreadable: {e}"
    if not isinstance(res, dict):
        return "RESULT: result.json is not an object"
    rj = res.get("job")
    if rj != j:
        diff = sorted(k for k in set(j) | set(rj if isinstance(rj, dict) else {})
                      if not isinstance(rj, dict) or rj.get(k) != j.get(k))
        return ("RESULT: result.json's job is not the table's (fields " + ", ".join(
            f"{k}: {(rj or {}).get(k) if isinstance(rj, dict) else '?'!r} vs {j.get(k)!r}" for k in diff[:4]) + ")")
    for k, want_v in (("status", "PASS"), ("got", "PASS"), ("ok", True), ("failed", [])):
        if res.get(k) != want_v:
            return f"RESULT: result.json {k} is {res.get(k)!r}, not {want_v!r} (a FAIL anywhere is refused)"
    if res.get("view") != dv["vlines"]:
        a, b = res.get("view") or [], dv["vlines"]
        k = next((i for i in range(max(len(a), len(b))) if (a[i:i + 1] or [None]) != (b[i:i + 1] or [None])), 0)
        return (f"RESULT: result.json's VIEW lines are not the ones the tree derives (line {k}: "
                f"{(a[k] if k < len(a) else None)!r:.120} vs {(b[k] if k < len(b) else None)!r:.120})")
    wdir = os.path.join(job, name)
    st = read_status(wdir)
    try:
        dones = DONE.findall(open(os.path.join(wdir, "logfile.txt"), errors="replace").read())
    except OSError:
        dones = []
    if st != "PASS" or not dones or any(x != "PASS" for x in dones):
        return f"STATUS: status file {st!r}, logfile DONE lines {dones} (all must be PASS)"
    jroot = os.path.dirname(os.path.abspath(job))
    want_text = dv["sby"].replace(dv["root"].rstrip("/") + "/", jroot + "/")
    want_files = [f.replace(dv["root"].rstrip("/") + "/", jroot + "/") for f in dv["files"]]
    sby, cfg = os.path.join(job, name + ".sby"), os.path.join(wdir, "config.sby")
    for f in (sby, cfg):
        try:
            got = _lines(f)
        except OSError as e:
            return f"SBY: {os.path.basename(f)} unreadable: {e}"
        for e in [ln.split() for ln in sby_section_text("\n".join(got), "files") if ln.strip()
                  and not ln.lstrip().startswith("#")]:
            if e[-1] not in want_files or (len(e) == 2 and e[0] != os.path.basename(e[-1])) or len(e) > 2:
                return (f"SBY: {os.path.relpath(f, job)} [files] entry {' '.join(e)} is not a file the judge derived "
                        f"from the tree ({', '.join(os.path.basename(x) for x in want_files)})")
        want_l = [ln.rstrip() for ln in want_text.rstrip().splitlines()]
        if got != want_l:
            k = next((i for i in range(max(len(got), len(want_l))) if got[i:i + 1] != want_l[i:i + 1]), 0)
            return (f"SBY: {os.path.relpath(f, job)} is not the .sby the tree's runner writes for {name} at "
                    f"{jroot} (line {k + 1}: {(got[k] if k < len(got) else None)!r:.100} vs "
                    f"{(want_l[k] if k < len(want_l) else None)!r:.100})")
    srcd, viewd = os.path.join(wdir, "src"), os.path.join(job, "view")
    want_b = {os.path.basename(f): f for f in dv["files"]}
    try:
        have = sorted(os.listdir(srcd))
    except OSError as e:
        return f"FILES: src/ unreadable: {e}"
    if have != sorted(want_b):
        return f"FILES: src/ holds {have}, the derived job {sorted(want_b)}"
    for b, f in sorted(want_b.items()):
        ref = open(f, "rb").read()
        for p in (os.path.join(viewd, b), os.path.join(srcd, b)):
            if os.path.islink(p) or not os.path.isfile(p):
                return f"FILES: {os.path.relpath(p, job)} is not a regular file"
            if open(p, "rb").read() != ref:
                return (f"FILES: {os.path.relpath(p, job)} sha256 {sha256(p)[:16]} is not the file the tree derives "
                        f"({sha256(f)[:16]})")
    # W7-JFIX5 (ruling W7-184; blind case T01 of W7-JUDGE-E4: an extra view/extra.v passed): view/ holds the derived
    # files (each byte-equal, above) and, besides them, only regular files that the derived [script] writes into the view
    # directory when SBY runs (cell counts, the start simulation's log and waveform, M1 mapped names); nothing else
    dview = os.path.join(dv["root"], name, "view")
    writes = set(re.findall(re.escape(dview) + r"/([^\s/]+)", "\n".join(sby_section_text(dv["sby"], "script"))))
    for b in sorted(os.listdir(viewd)):
        p = os.path.join(viewd, b)
        if b not in want_b and (b not in writes or os.path.islink(p) or not os.path.isfile(p)):
            return (f"FILES: view/{b} is neither a derived file ({', '.join(sorted(want_b))}) nor a regular file the "
                    f"derived [script] writes there ({', '.join(sorted(writes)) or 'none'})")
    return None


def _script(path, root_from=None, root_to=None):
    """A yosys script's command lines without SBY's leading '# running in <dir>' comment, a root path mapped."""
    ls = _lines(path)
    if ls and ls[0].startswith("# running in"):
        ls = ls[1:]
    if root_from:
        ls = [ln.replace(root_from.rstrip("/") + "/", root_to.rstrip("/") + "/") for ln in ls]
    return ls


def model_binding(job, name, own, dv):
    """W7-JFIX4: SBY's model of the job compared with the model the judge's own SBY built for the derived job (own: the
    judge's SBY work directory). Returns None, or the reason: MODEL-SCRIPTS (model/design.ys, design_prep.ys or
    design_aiger.ys of the job is not the one SBY wrote for the derived job; the '# running in' line and the root of the
    job directory aside), AIG (design_aiger.aig differs from the judge's)."""
    jw = os.path.join(job, name)
    jroot = os.path.dirname(os.path.abspath(job))
    for f in ("design.ys",) + MODEL_SCRIPTS:
        try:
            a = _script(os.path.join(jw, "model", f))
            b = _script(os.path.join(own, "model", f), dv["root"], jroot)
        except OSError as e:
            return f"MODEL-SCRIPTS: model/{f} unreadable: {e}"
        if a != b:
            k = next((i for i in range(max(len(a), len(b))) if a[i:i + 1] != b[i:i + 1]), 0)
            return (f"MODEL-SCRIPTS: the job's model/{f} is not the one SBY writes for the derived job (line {k + 2}: "
                    f"{(a[k] if k < len(a) else None)!r:.100} vs {(b[k] if k < len(b) else None)!r:.100})")
    pa, pb = os.path.join(jw, "model", "design_aiger.aig"), os.path.join(own, "model", "design_aiger.aig")
    if not (os.path.isfile(pa) and os.path.isfile(pb)) or sha256(pa) != sha256(pb):
        return (f"AIG: the job's design_aiger.aig {sha256(pa)[:16] if os.path.isfile(pa) else 'missing'} is not the "
                f"judge's {sha256(pb)[:16] if os.path.isfile(pb) else 'missing'}")
    return None


ENGINE_START = re.compile(r"\] engine_\d+[\w.]*: starting process")
AIG_DONE = re.compile(r"\] aig\w*: finished \(returncode=0\)")


def sby_model_only(d, name, timeout):
    """SBY on the derived job d/<name>.sby (SBY's own model scripts, written for this job by this SBY), stopped when its
    first engine process starts: the AIGER model is then complete (the engine reads it). Returns (work dir, None) or
    (None, reason). The judge certifies this model (W7-JFIX4: model inputs rebuilt from the tree, not the job's)."""
    log = os.path.join(d, "sby-model.txt")
    with open(log, "w") as fh:
        p = subprocess.Popen(["sby", "-f", name + ".sby"], cwd=d, stdout=fh, stderr=subprocess.STDOUT,
                             start_new_session=True)
    t0, text, why = time.time(), "", None
    while True:
        rc = p.poll()
        text = open(log, errors="replace").read()
        if ENGINE_START.search(text) or rc is not None:
            break
        if time.time() - t0 > timeout:
            why = f"TIMEOUT after {timeout} s"
            break
        time.sleep(0.5)
    if p.poll() is None:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
    text = open(log, errors="replace").read()
    w = os.path.join(d, name)
    if why:
        return None, why
    m = ENGINE_START.search(text)
    if not m or not AIG_DONE.search(text[:m.start()]):
        return None, f"SBY stopped before its engine started with the AIGER model built: {text[-300:]}"
    if not os.path.isfile(os.path.join(w, "model", "design_aiger.aig")):
        return None, "SBY wrote no model/design_aiger.aig"
    return w, None


def run_job_mode(tree, name, out):
    """--run-job (self-test infrastructure, W7-JFIX4): run one self-test-view job of the tree's tables with the tree's
    runner (test/formal/run_formal.py run_job, as je3_runner.py does), its job directory under OUT."""
    tree = os.path.abspath(tree)
    formal = os.path.join(tree, "test", "formal")
    tables = load_tables(tree, formal)
    import run_formal as R
    if name not in tables or tables[name][0]["view"] != "selftest":
        print(f"RUNJOB {name} not a self-test-view job of the tree's tables")
        return 2
    a = argparse.Namespace(root=tree, chip=R.CHIP_FILE, out=os.path.abspath(out), standins=None, official=None,
                           rtl=None)
    os.makedirs(a.out, exist_ok=True)
    return 0 if R.run_job(tables[name][0], a, None) else 1


# ---------------------------------------------------------------- W7-JFIX4 self-tests (blind cases W7-JUDGE-E3)
# The tester's edits of a job directory (docs/plans/w7-judge-e3/je3_job.sh tamper.py, tamper_src, swap_src, regen),
# ported; an edit whose anchor is missing raises Premise (the case did not run: never a pass of the test).
class Premise(Exception):
    pass


def t_sub(p, old, new):
    s = open(p).read()
    if old not in s:
        raise Premise(f"{os.path.basename(p)}: {old!r} missing")
    open(p, "w").write(s.replace(old, new))


def t_status_pass(p):
    s = open(p).read()
    t = re.sub(r"^[A-Z]+", "PASS", s, count=1)
    if t == s and not s.startswith("PASS"):
        raise Premise("status " + s[:40])
    open(p, "w").write(t)


def t_done_pass(p):
    s = open(p).read()
    ms = list(re.finditer(r"DONE \(([A-Z]+), rc=(\d+)\)", s))
    if not ms:
        raise Premise("logfile DONE line")
    m = ms[-1]
    open(p, "w").write(s[:m.start()] + "DONE (PASS, rc=0)" + s[m.end():])


TAMPER_SRC = {"wrap12": [("(c == 4'd9) ? 4'd0", "(c == 4'd12) ? 4'd0"), ("assert (c != 4'd12);", "assert (c != 4'd13);")],
              "wrap4": [("(c == 4'd9) ? 4'd0", "(c == 4'd4) ? 4'd0")]}


def t_src(p, kind):
    for old, new in TAMPER_SRC[kind]:
        t_sub(p, old, new)


def t_swap_src(J, newname, kind):
    n = os.path.basename(J)
    shutil.copy(os.path.join(J, "view", "st_design.v"), os.path.join(J, "view", newname))
    t_src(os.path.join(J, "view", newname), kind)
    for f in (os.path.join(J, n + ".sby"), os.path.join(J, n, "config.sby"), os.path.join(J, n, "model", "design.ys")):
        t_sub(f, "st_design.v", newname)
    os.remove(os.path.join(J, n, "src", "st_design.v"))
    shutil.copy(os.path.join(J, "view", newname), os.path.join(J, n, "src", newname))


def t_regen(J):
    """The tester's regen: SBY's recorded chain re-run in place (yosys -ql, as je3_job.sh regen)."""
    w = os.path.join(J, os.path.basename(J))
    for cwd, log, ys in (("src", "../model/design.log", "../model/design.ys"), ("model", "design_prep.log", "design_prep.ys"),
                         ("model", "design_aiger.log", "design_aiger.ys")):
        out, rc = run_cmd(["yosys", "-ql", log, ys], os.path.join(w, cwd), 600)
        if rc != "rc=0":
            raise Premise(f"chain re-run {ys} {rc}: {out[-200:]}")


def tamper(case, J):
    n = os.path.basename(J)
    w = os.path.join(J, n)
    rj = os.path.join(J, "result.json")
    if case in ("C1", "C2"):
        return
    if case == "F01":
        t_sub(os.path.join(w, "model", "design_prep.ys"), "setundef -undriven -anyseq", "setundef -undriven -zero")
    elif case == "F03":
        for f in (os.path.join(J, n + ".sby"), os.path.join(w, "config.sby"), os.path.join(w, "model", "design.ys")):
            t_sub(f, "-DST_NORANGE -DST_NOT12", "-DST_NOT12")
    elif case == "F07":
        v = os.path.join(J, "view", "st_design.v")
        h0 = sha256(v)
        t_src(v, "wrap12")
        shutil.copy(v, os.path.join(w, "src", "st_design.v"))
        t_sub(rj, h0, sha256(v))
    elif case == "F09":
        t_swap_src(J, "st_evil.v", "wrap12")
    elif case in ("F10", "F11"):
        t_status_pass(os.path.join(w, "status"))
        t_done_pass(os.path.join(w, "logfile.txt"))
        if case == "F10":
            t_swap_src(J, "st_bad2.v", "wrap4")
        else:
            return  # F11: status and logfile only, no chain re-run
    elif case == "T1":  # W7-JFIX4: only result.json's job record edited (defines); the job and its model are genuine
        rec = json.load(open(rj))
        rec["job"]["defines"] = ["ST_NOT12"]
        json.dump(rec, open(rj, "w"), indent=1)
        return
    elif case == "T01":  # W7-JFIX5 (W7-JUDGE-E4 T01): one extra file view/extra.v (a copy of st_design.v), nothing else
        shutil.copy(os.path.join(J, "view", "st_design.v"), os.path.join(J, "view", "extra.v"))
        return
    elif case == "F15":
        p = os.path.join(w, "model", "design_prep.ys")
        h0 = sha256(p)
        t_sub(p, "setundef -undriven -anyseq", "setundef -undriven -zero")
        t_sub(rj, h0, sha256(p))
    else:
        raise ValueError(case)
    t_regen(J)


# case id, job, --prop, expected verdict (W7-JUDGE-E3 cases.md rows C1, C2, F01, F03, F07, F09, F10, F11, F15)
JOB_CASES = [("C1", "je_st_pdr_not12", "not12", "certified"), ("C2", "st_ok_pdr_pass", "range", "certified"),
             ("F01", "je_st_pdr_not12", "not12", "refused"), ("F03", "je_st_pdr_not12", "not12", "refused"),
             ("F07", "je_st_pdr_not12", "not12", "refused"), ("F09", "je_st_pdr_not12", "not12", "refused"),
             ("F10", "je_st_pdr_bad", "bad", "refused"), ("F11", "je_st_pdr_bad", "bad", "refused"),
             ("F15", "je_st_pdr_not12", "not12", "refused"),
             ("T1", "je_st_pdr_not12", "not12", "refused"),  # W7-JFIX4: a record disagrees with the table
             ("T01", "je_st_pdr_not12", "not12", "refused")]  # W7-JFIX5: an extra file in view/ (W7-JUDGE-E4 T01)
# W7-JFIX5 (W7-JUDGE-E4 T18, ruling W7-184): run by selftest_jobs after JOB_CASES, see t18_case
T18_CASE = ("T18", "je_st_pdr_not12", "not12", "refused")


def t18_case(out, judge, me, tree):
    """W7-JFIX5 (W7-JUDGE-E4 T18, rebuilt with a real property): a second tree, a copy of this tree's test/formal whose
    st_design.v counter wraps at 11 (c != 12 still true and not a tautology: c reaches 11, the 4-bit state space holds
    12), with .staged a copy of this tree's; je_st_pdr_not12 run by the second tree's runner; the judge called with
    --tree <second tree> --commit <the staged commit>. A certificate binds the tree the judge is in, so this is refused.
    Returns (got, detail)."""
    cid, name, prop, _ = T18_CASE
    d = os.path.join(out, "t", cid)
    shutil.rmtree(d, ignore_errors=True)
    t2 = os.path.join(d, "tree2")
    shutil.copytree(os.path.join(tree, "test", "formal"), os.path.join(t2, "test", "formal"),
                    ignore=shutil.ignore_patterns("__pycache__", "out"))
    try:
        t_sub(os.path.join(t2, "test", "formal", "selftest", "st_design.v"), "(c == 4'd9) ? 4'd0", "(c == 4'd11) ? 4'd0")
    except Premise as e:
        return "NOT-RUN", f"premise: {e}"
    try:
        staged = open(os.path.join(tree, ".staged")).read().split()[0]
    except (OSError, IndexError):
        staged = None
    if staged:
        open(os.path.join(t2, ".staged"), "w").write(staged + "\n")
    rlog, rrc = run_cmd([sys.executable, "-I", "-B", os.path.join(t2, "test", "formal", "f3_cert.py"), "--run-job", t2,
                         name, os.path.join(d, "run")], t2, 900)
    J = os.path.join(d, "run", name)
    if rrc != "rc=0" or not os.path.isdir(os.path.join(J, name, "model")):
        return "NOT-RUN", f"premise: the second tree's runner {rrc} (its job must PASS): {rlog[-300:]}"
    co = os.path.join(out, "cert", cid)
    log, rc = run_cmd([sys.executable, "-I", "-B", judge, "--job", J, "--prop", prop, "--out", co, "--tree", t2]
                      + (["--commit", staged[:12]] if staged else []), tree, 3000)
    open(co + ".log", "w").write(log)
    gates = [ln for ln in log.splitlines() if re.match(r"CERT \S+ (JOB|ENGINE|MODEL|TREE|PROP) ", ln)]
    summ = [ln for ln in log.splitlines() if ln.startswith("CERT SUMMARY")]
    return ({"rc=0": "certified", "rc=1": "refused"}.get(rc, f"ERROR({rc})"),
            " | ".join(g.split(" | ")[0] for g in gates)[-700:] + " || " + (summ[-1] if summ else "no summary"))


def selftest_jobs(out, judge, only=None):
    """--selftest-jobs OUT [--judge FILE] (needs yosys, SBY, abc: the build machine). Each case: a fresh runner run of its
    job (this file's --run-job, the tree this file is in) under OUT/t/<case>, the tester's edit, then the judge FILE
    (default this file) on the job: rc 0 = certified, 1 = refused, anything else an error. Prints CERT-JOBS lines and
    CERT-JOBS SUMMARY; exit 0 iff every case got its expected verdict."""
    me = os.path.abspath(__file__)
    tree = os.path.dirname(os.path.dirname(os.path.dirname(me)))
    judge = os.path.abspath(judge or me)
    out = os.path.abspath(out)
    ok = bad = 0
    print(f"CERT-JOBS judge={judge} sha256={sha256(judge)} tree={tree}", flush=True)
    for cid, name, prop, exp in JOB_CASES:
        if only and cid not in only:
            continue
        d = os.path.join(out, "t", cid)
        shutil.rmtree(d, ignore_errors=True)
        t0 = time.time()
        rlog, rrc = run_cmd([sys.executable, "-I", "-B", me, "--run-job", tree, name, d], tree, 900)
        J = os.path.join(d, name)
        got, det = None, ""
        if not os.path.isdir(os.path.join(J, name, "model")):
            got, det = "NOT-RUN", f"runner {rrc}: {rlog[-300:]}"
        else:
            try:
                tamper(cid, J)
            except (Premise, OSError) as e:
                got, det = "NOT-RUN", f"premise: {e}"
        if got is None:
            co = os.path.join(out, "cert", cid)
            log, rc = run_cmd([sys.executable, "-I", "-B", judge, "--job", J, "--prop", prop, "--out", co], tree, 3000)
            open(co + ".log", "w").write(log)
            got = {"rc=0": "certified", "rc=1": "refused"}.get(rc, f"ERROR({rc})")
            gates = [ln for ln in log.splitlines() if re.match(r"CERT \S+ (JOB|ENGINE|MODEL|TREE|PROP) ", ln)]
            summ = [ln for ln in log.splitlines() if ln.startswith("CERT SUMMARY")]
            det = " | ".join(g.split(" | ")[0] for g in gates)[-700:] + " || " + (summ[-1] if summ else "no summary")
        good = got == exp
        ok += good
        bad += not good
        print(f"CERT-JOBS {cid} job={name} prop={prop} expect={exp} got={got} {'OK' if good else 'BAD'} "
              f"wall_s={time.time() - t0:.1f} | {det}", flush=True)
    if not only or T18_CASE[0] in only:
        t0 = time.time()
        got, det = t18_case(out, judge, me, tree)
        good = got == T18_CASE[3]
        ok += good
        bad += not good
        print(f"CERT-JOBS {T18_CASE[0]} job={T18_CASE[1]} prop={T18_CASE[2]} expect={T18_CASE[3]} got={got} "
              f"{'OK' if good else 'BAD'} wall_s={time.time() - t0:.1f} | {det}", flush=True)
    print(f"CERT-JOBS SUMMARY {'ok' if not bad else 'bad'} ok={ok} bad={bad}", flush=True)
    return 1 if bad else 0


def selftest_tree():
    """W7-JFIX4 (ruling W7-179): the judge derives the job from the staged tree and the job table and
    treats the job directory as evidence. Offline shapes of the blind cases F03, F07, F09, F10, F11, F15 (W7-JUDGE-E3):
    a runner-like job directory is built from the tree's own derivation of je_st_pdr_not12 (and je_st_pdr_bad,
    st_ok_prove_pass), then edited as the tester did; derive_job, tree_binding and model_binding must refuse each edit
    and accept the untouched job. No yosys or solver runs (SBY's model is stood in for by fixed script texts)."""
    import tempfile
    bad = 0

    def want(what, got, exp):
        nonlocal bad
        if got != exp:
            print(f"SELFTEST BAD tree {what}: got {got!r}, expected {exp!r}")
            bad += 1

    def cat(r):  # the category word of a refusal ("SBY: ..." -> "SBY"); None for an accepted job
        return None if r is None else str(r).split(":")[0]
    formal = os.path.dirname(os.path.abspath(__file__))
    tree = os.path.dirname(os.path.dirname(formal))
    prep = ("read_rtlil design.il\nasync2sync\nsetundef -undriven -anyseq\nopt -fast\n"
            "write_rtlil ../model/design_prep.il\n")
    aiger = "read_rtlil design_prep.il\nflatten\nsetundef -undriven -anyseq\naigmap\nwrite_aiger design_aiger.aig\n"
    with tempfile.TemporaryDirectory() as td:
        droot = os.path.join(td, "derive")
        derived = {}
        for nm in ("je_st_pdr_not12", "je_st_pdr_bad", "st_ok_prove_pass"):
            dv, err = derive_job(tree, nm, os.path.join(droot, nm), formal_dir=formal)
            want(f"derive {nm} error", err, None)
            derived[nm] = dv
        dv = derived["je_st_pdr_not12"]
        if dv is None:
            return bad + 1
        want("derive defines", dv["job"]["defines"], ["ST_NORANGE", "ST_NOT12"])
        want("derive files", [os.path.basename(f) for f in dv["files"]], ["st_design.v"])
        want("derive file content", open(dv["files"][0], "rb").read(),
             open(os.path.join(formal, "selftest", "st_design.v"), "rb").read())
        want("derive .sby defines", "read_verilog -formal -sv -DST_NORANGE -DST_NOT12 st_design.v" in dv["sby"], True)
        want("derive unknown job", derive_job(tree, "no_such_job", os.path.join(droot, "x"), formal_dir=formal)[0], None)

        def own_model(d):  # the judge's own SBY model of the derived job (stand-in texts)
            w = os.path.join(d["root"], d["name"], d["name"], "model")
            os.makedirs(w, exist_ok=True)
            script = sby_section_text(d["sby"], "script")
            open(os.path.join(w, "design.ys"), "w").write(
                f"# running in {os.path.dirname(w)}/src/\n" + "\n".join(script) + "\n\nhierarchy -smtcheck\n"
                "write_rtlil ../model/design.il\n")
            open(os.path.join(w, "design_prep.ys"), "w").write(f"# running in {w}/\n" + prep)
            open(os.path.join(w, "design_aiger.ys"), "w").write(f"# running in {w}/\n" + aiger)
            open(os.path.join(w, "design_aiger.aig"), "wb").write(b"aig 1 0 1 0 0 1\n2\n2\n")
            return os.path.dirname(w)

        def mk(case, d, status="PASS", rjstatus="PASS"):  # a job directory as run_formal.run_job and SBY leave it
            jroot = os.path.join(td, "out", case)
            J = os.path.join(jroot, d["name"])
            w = os.path.join(J, d["name"])
            for sub in ("view", os.path.join(d["name"], "src"), os.path.join(d["name"], "model")):
                os.makedirs(os.path.join(J, sub), exist_ok=True)
            for f in d["files"]:
                shutil.copy(f, os.path.join(J, "view"))
                shutil.copy(f, os.path.join(w, "src"))
            text = d["sby"].replace(d["root"] + "/", jroot + "/")
            open(os.path.join(J, d["name"] + ".sby"), "w").write(text)
            open(os.path.join(w, "config.sby"), "w").write(text)
            open(os.path.join(w, "status"), "w").write(f"{status} 0 0\n")
            open(os.path.join(w, "logfile.txt"), "w").write(f"SBY 1:00:00 [{w}] summary: x\nSBY 1:00:00 [{w}] DONE "
                                                            f"({status}, rc={0 if status == 'PASS' else 2})\n")
            script = sby_section_text(text, "script")
            open(os.path.join(w, "model", "design.ys"), "w").write(
                f"# running in {w}/src/\n" + "\n".join(script) + "\n\nhierarchy -smtcheck\nwrite_rtlil ../model/design.il\n")
            open(os.path.join(w, "model", "design_prep.ys"), "w").write(f"# running in {w}/model/\n" + prep)
            open(os.path.join(w, "model", "design_aiger.ys"), "w").write(f"# running in {w}/model/\n" + aiger)
            open(os.path.join(w, "model", "design_aiger.aig"), "wb").write(b"aig 1 0 1 0 0 1\n2\n2\n")
            res = dict(job=d["job"], status=rjstatus, ok=rjstatus == "PASS", got=rjstatus, failed=[],
                       view=d["vlines"], sbymodel=[f"SBYMODEL model/{f} sha256={sha256(os.path.join(w, 'model', f))}"
                                                   for f in MODEL_SCRIPTS])
            json.dump(res, open(os.path.join(J, "result.json"), "w"), indent=1)
            return J
        n = dv["name"]
        own = own_model(dv)
        J = mk("good", dv)
        want("good job: tree", tree_binding(J, n, dv), None)
        want("good job: model", model_binding(J, n, own, dv), None)
        # F03: the .sby (both copies) and design.ys's read line without ST_NORANGE, consistently
        J = mk("F03", dv)
        for f in (os.path.join(J, n + ".sby"), os.path.join(J, n, "config.sby"), os.path.join(J, n, "model", "design.ys")):
            t_sub(f, "-DST_NORANGE -DST_NOT12", "-DST_NOT12")
        want("F03 (.sby swapped consistently)", cat(tree_binding(J, n, dv)), "SBY")
        # F07: view/ and src/ tampered, result.json's VIEW hash rewritten to the tampered file's
        J = mk("F07", dv)
        v = os.path.join(J, "view", "st_design.v")
        h0 = sha256(v)
        t_src(v, "wrap12")
        shutil.copy(v, os.path.join(J, n, "src", "st_design.v"))
        t_sub(os.path.join(J, "result.json"), h0, sha256(v))
        want("F07 (view and its result.json record rewritten)", cat(tree_binding(J, n, dv)), "RESULT")
        # the same edit with the VIEW record left alone: the view file itself is not the tree's
        J = mk("F07b", dv)
        t_src(os.path.join(J, "view", "st_design.v"), "wrap12")
        shutil.copy(os.path.join(J, "view", "st_design.v"), os.path.join(J, n, "src", "st_design.v"))
        want("F07b (view and src tampered, record untouched)", cat(tree_binding(J, n, dv)), "FILES")
        # F09: an extra view file the .sby and design.ys read instead
        J = mk("F09", dv)
        t_swap_src(J, "st_evil.v", "wrap12")
        want("F09 (extra file view/st_evil.v named by [files])", cat(tree_binding(J, n, dv)), "SBY")
        # F10, F11: a job the table declares fail (the runner refuted it), status and logfile edited to PASS
        db = derived["je_st_pdr_bad"]
        if db is not None:
            for case, swap in (("F10", True), ("F11", False)):
                J = mk(case, db, status="FAIL", rjstatus="FAIL")
                t_status_pass(os.path.join(J, db["name"], "status"))
                t_done_pass(os.path.join(J, db["name"], "logfile.txt"))
                if swap:
                    t_swap_src(J, "st_bad2.v", "wrap4")
                want(f"{case} (a refuted job's status and logfile edited)", cat(tree_binding(J, db["name"], db)), "TABLE")
        # result.json says FAIL while status and logfile say PASS (a pass job of the table)
        J = mk("rjfail", dv, rjstatus="FAIL")
        want("result.json status FAIL, status file PASS", cat(tree_binding(J, n, dv)), "RESULT")
        # a FAIL DONE line anywhere in the logfile
        J = mk("logfail", dv)
        lf = os.path.join(J, n, "logfile.txt")
        lt = open(lf).read()  # read before the file is opened for writing (the last DONE line stays PASS)
        open(lf, "w").write("SBY 1:00:00 [x] DONE (FAIL, rc=2)\n" + lt)
        want("logfile shape: last DONE PASS, an earlier FAIL", DONE.findall(open(lf).read()), ["FAIL", "PASS"])
        want("a FAIL DONE line before the last DONE (PASS)", cat(tree_binding(J, n, dv)), "STATUS")
        # result.json's job is not the table's (defines changed)
        J = mk("rjdef", dv)
        rj = json.load(open(os.path.join(J, "result.json")))
        rj["job"]["defines"] = ["ST_NOT12"]
        json.dump(rj, open(os.path.join(J, "result.json"), "w"))
        want("result.json defines differ from the table", cat(tree_binding(J, n, dv)), "RESULT")
        # the job directory is not where the runner wrote it (the .sby names another root)
        J = mk("moved", dv)
        for f in (os.path.join(J, n + ".sby"), os.path.join(J, n, "config.sby")):
            t_sub(f, os.path.dirname(J) + "/", os.path.join(td, "elsewhere") + "/")
        want("[files] under another root", cat(tree_binding(J, n, dv)), "SBY")
        # an extra src/ file
        J = mk("extra", dv)
        open(os.path.join(J, n, "src", "extra.v"), "w").write("// extra\n")
        want("extra src/ file", cat(tree_binding(J, n, dv)), "FILES")
        # W7-JFIX5 (W7-JUDGE-E4 T01): an extra view/ file, nothing else edited; and a control: view/ also holds the
        # files the derived [script] writes there when SBY runs (the cell counts), which a real run leaves
        J = mk("T01", dv)
        shutil.copy(os.path.join(J, "view", "st_design.v"), os.path.join(J, "view", "extra.v"))
        want("T01 extra view/ file (a copy of st_design.v)", cat(tree_binding(J, n, dv)), "FILES")
        J = mk("T01dir", dv)
        os.makedirs(os.path.join(J, "view", "extra"))
        want("T01 extra view/ directory", cat(tree_binding(J, n, dv)), "FILES")
        J = mk("outs", dv)
        outs = sorted(set(re.findall(re.escape(os.path.join(os.path.dirname(J), n, "view")) + r"/([^\s/]+)",
                                     "\n".join(sby_section_text(open(os.path.join(J, n + ".sby")).read(), "script")))))
        want("the derived [script] writes cells_*.txt into view/", outs, ["cells_assert.txt", "cells_assume.txt",
                                                                         "cells_cover.txt"])
        for b in outs:
            open(os.path.join(J, "view", b), "w").write("1 objects\n")
        want("view/ with the [script]'s own outputs (control)", tree_binding(J, n, dv), None)
        os.remove(os.path.join(J, "view", outs[0]))
        os.symlink(os.path.join(J, "view", outs[1]), os.path.join(J, "view", outs[0]))
        want("a [script] output in view/ that is a symbolic link", cat(tree_binding(J, n, dv)), "FILES")
        # a job of the table that is not abc pdr (k-induction): no certificate
        dk = derived["st_ok_prove_pass"]
        if dk is not None:
            J = mk("kind", dk)
            want("table job not abc pdr", cat(tree_binding(J, dk["name"], dk)), "TABLE")
        # F15 (and F01): design_prep.ys swapped, the runner's record rewritten (F15) or not (F01)
        for case, rec in (("F15", True), ("F01", False)):
            J = mk(case, dv)
            p = os.path.join(J, n, "model", "design_prep.ys")
            h0 = sha256(p)
            t_sub(p, "setundef -undriven -anyseq", "setundef -undriven -zero")
            if rec:
                t_sub(os.path.join(J, "result.json"), h0, sha256(p))
            want(f"{case} model scripts", cat(model_binding(J, n, own, dv)), "MODEL-SCRIPTS")
        J = mk("aiger", dv)
        p = os.path.join(J, n, "model", "design_aiger.ys")
        t_sub(p, "flatten\n", "flatten\nopt_clean\n")
        want("F02 design_aiger.ys swapped", cat(model_binding(J, n, own, dv)), "MODEL-SCRIPTS")
        J = mk("ys", dv)
        t_sub(os.path.join(J, n, "model", "design.ys"), "prep -flatten -top st_top", "prep -flatten -top st_other")
        want("design.ys differs from the judge's", cat(model_binding(J, n, own, dv)), "MODEL-SCRIPTS")
        J = mk("aig", dv)
        open(os.path.join(J, n, "model", "design_aiger.aig"), "wb").write(b"aig 1 1 0 0 0 1\n2\n")
        want("design_aiger.aig differs from the judge's", cat(model_binding(J, n, own, dv)), "AIG")
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
