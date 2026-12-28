#!/usr/bin/env python3
"""v1:260 load comparison (W7-M1 item 3; test/formal/README.md section 2.1).

usage: compare_vcd.py LABEL SIM_VCD TRACE_VCD [--min-signals N] [--shift N] [--state CHIP_V] [--skip-trace-x]
                      [--state-list L --x-bound P [--bound-steps all|last] [--free F] [--flip NAME:BIT] [--plant-drop NAME]
                       [--model-free M [--not-solver-trace]] [--words-absent skip|xonly] [--cover-to N]]
  SIM_VCD    Icarus VCD of tb_load.v (scope tb.chip = the product chip with the IHP SRAM models, tb.drv = the scripted host)
  TRACE_VCD  a SymbiYosys trace of a job that starts from the after-load state (scope ftop.chip, ftop.drv)
For every trace step in which the scripted host still drives the pins (drv.on = 1), the step is aligned with the
simulation cycle that has the same host-script cycle count drv.t, and every chip-level signal present in both files (same
name, same width) is compared bit by bit. A bit that is x or z in the four-state simulation is not compared (counted as
bits_x). (Before W7-M1b this said that the formal start leaves exactly those bits free; that is false: the start leaves
free the bits that the yosys sim of the view leaves x, which is another simulator; README section 2.2.)
  --shift N   negative control: the trace step with script cycle t is compared with the simulation at cycle t + N
  --state F   compare only the state and the pins: signals declared `reg`, `input` or `output` in the chip Verilog F
              (one module) and signals of sub-instances (names with a dot, e.g. the SRAM macro ports); not the other
              wires (README section 2.2, cause 2). Reported as its own result; the rule without --state is the gate.
  --skip-trace-x  also skip bits that are x/z in TRACE_VCD (only for the report of the yosys start simulation against
              the load, README section 2.3: there the "trace" is that simulation and its x bits are free in the start)
Prints one line per mismatching signal (at most 40), then
  LOADCMP <label> steps=<n> t=<first>..<last> signals=<k> bits_compared=<b> bits_x=<x> mismatches=<m>
  LOADCMP OK|FAIL <label>
OK iff at least one step was aligned, at least N signals (default 200) were compared, the host-script cycle counts of the
aligned steps are consecutive, and there is no mismatch. Exit 0 on OK, 1 on FAIL, 2 on a usage or parse error.
Steps and alignment (main ruling W7-65 (1), (3); README section 2.5): a step of a waveform is a time stamp at which drv.t
takes a value; the trace's FIRST step (the formal start) must be driven (drv.on = 1) and aligned with a load step, else
"LOADCMP START" and FAIL; every driven trace step must have a load step at drv.t (+ shift), else "LOADCMP UNALIGNED" and
FAIL. A drv.t value taken at two steps of either file is an ERROR (exit 2, "LOADCMP ERROR ... repeated"); the steps for
this check are, where the file has them, the yosys-smtbmc steps (top-level smt_step; the last time stamp, which carries
no state, is the trace's closing time) or the rising edges of a top-level 1-bit clk, so that a step whose drv.t equals
its predecessor's (no value change in the file) is still seen.
  --cover-to N  the aligned steps must be exactly the script cycles 0..N (the start-simulation case: every cycle from 0
              up to and including the start cycle N, main ruling W7-65 (2)); else "LOADCMP COVER" and FAIL

The gate of v1:260 since W7-M1c (main ruling W7-39; README section 2.5) is the state rule on a state list:
  --state-list L  compare exactly the entries of L ("<kind>\t<name>\t<msb>\t<lsb>", written by state_signals.py from
              the netlist: every state cell output bit, the pins, the SRAM macro ports, plus the SRAM words the run
              script appends), bit by bit at every aligned step. Completeness: every entry must be present in both
              waveforms with the same width (else "LOADCMP MISSING"); prints "LOADCMP STATESET listed=.. bits=..
              compared=.. bits=.. missing=..", FAIL if anything listed is not compared.
  --x-bound P     with --state-list: FAIL if at a bounded step more than P % of the listed state bits are x/z in SIM_VCD
              (the load); "xload_max" is the largest share over the bounded steps
  --bound-steps all|last   the steps the bound applies to (default all; last = only the last aligned step, used for the
              start simulation, whose early cycles are before the reset is released)
  --free F    bits x/z in waveform F (the yosys start simulation of the job) at the first aligned step are free in the
              formal start: not compared there, counted as bits_free (the start is a superset at those bits)
  --flip NAME:BIT   negative control: bit BIT of NAME is inverted in TRACE_VCD at the first aligned step (the start
              with one state bit flipped); NAME:BIT must be a compared bit (else exit 2)
  --plant-drop NAME test plant for the completeness check: NAME is left out of the comparison (required FAIL)
  --model-free M    the bits of the job's proof model that are undriven or absent there (model_state.py): not
              compared at any step (counted as bits_model_free); an entry missing from a waveform is accepted only if
              all its bits are in M (counted as not_in_model). An entry M calls absent (no wire in the solver's netlist)
              that TRACE_VCD carries is an ERROR (exit 2, names printed; main ruling W7-65 (8a)): the rerun netlist must
              account for every state signal of the solver's trace
  --not-solver-trace  TRACE_VCD is not the solver's trace (the yosys start simulation of the design before SBY's prep,
              which holds state the solver's netlist does not): the absent check above is not made
  --words-absent skip|xonly   SRAM words (kind sram-word, names <inst>.mem[<i>]) that TRACE_VCD does not carry: skip
              = not compared there (the SBY trace holds only the words the model reads or writes; default), xonly = the
              word must be x/z in SIM_VCD at every compared step (the yosys start simulation writes only the words
              ever written; an unwritten word is x in both and free in the start); a word missing from SIM_VCD FAILs
  SRAM word bits x/z in TRACE_VCD at a step are not compared there (counted as bits_word_trace_x): the SBY trace
              writer rebuilds a word from what the memory ports read and write and writes x where no port showed it
              (run w7m1c-final2); every written word is compared in full by the start-simulation case. A register or
              pin bit x in the trace is compared (a mismatch unless --skip-trace-x). --flip on a bit x in the trace at
              the first step exits 2.
SRAM word names of the three waveforms are mapped to <inst>.mem[<i>]: Icarus <inst>.i_SRAM_1P_behavioral_bm_bist.
memory[<i>], yosys sim <inst>.s.m1_sram_standin_mem[<i>], SBY trace <inst>.s.m1_sram_standin_mem<hex i>.
The x bound counts the bits x/z in SIM_VCD over every listed entry except SRAM words that SIM_VCD carries.
Main ruling W7-75 (W7-M1e; README section 2.5):
  (1) no free pass: at a bounded step the bound counts every listed bit (SRAM words excepted) that is not compared
      there because it is x/z in SIM_VCD, free at that step (x/z in the --free waveform at the start step, or x/z in
      TRACE_VCD under --skip-trace-x) or undriven in the proof model (--model-free lines "undriven"; absent bits are
      not counted), each bit once; "uncompared_max" is the largest share, "LOADCMP BOUND" and FAIL above P %
  (2) only step-marked waveforms: SIM_VCD, TRACE_VCD and the --free waveform must mark their steps (a top-level 1-bit
      clk with a rising edge, or yosys-smtbmc's top-level smt_step), else "LOADCMP ERROR ... no step marks", exit 2
  (4) verdict order: a usage or parse error, a waveform without step marks or a repeated drv.t is an ERROR (exit 2)
      and no comparison is made (the steps are not defined); otherwise the comparison is made, and if it FAILs (START,
      UNALIGNED, COVER, MISSING, BOUND or a value mismatch) the verdict is FAIL even when an error condition was also
      found (an entry absent from the proof model but in the solver's trace, W7-65 (8a)): that error is printed and
      FAIL wins; without a FAIL such an error gives exit 2
"""
import bisect
import re
import sys


def parse(path):
    """Returns (vars: key -> (id, width) for every var, changes: id -> ([times], [values]))."""
    scopes, vars_, changes, t = [], {}, {}, 0
    with open(path) as fh:
        it = iter(fh.read().split())
    for tok in it:
        if tok == "$scope":
            next(it)
            scopes.append(next(it))
            next(it)  # $end
        elif tok == "$upscope":
            scopes.pop()
            next(it)
        elif tok == "$var":
            next(it)  # type
            width = int(next(it))
            ident = next(it)
            words = []
            w = next(it)
            while w != "$end":
                words.append(w)
                w = next(it)
            name = words[0]
            # a yosys `sim -vcd` file writes flattened names with dots in one scope (chip.u_x): split them like scopes
            vars_[tuple(scopes) + tuple(name.split("."))] = (ident, width)
            changes.setdefault(ident, ([], []))
        elif tok.startswith("$"):
            if tok in ("$dumpvars", "$dumpon", "$dumpoff", "$dumpall", "$end"):
                continue
            w = tok
            while w != "$end":
                w = next(it)
        elif tok[0] == "#":
            t = int(tok[1:])
        elif tok[0] in "bB":
            ident = next(it)
            put(changes, ident, t, tok[1:].lower())
        elif tok[0] in "rR":
            next(it)
        elif tok[0] in "01xXzZ":
            put(changes, tok[1:], t, tok[0].lower())
    return vars_, changes


def put(changes, ident, t, v):
    ts, vs = changes.setdefault(ident, ([], []))
    if ts and ts[-1] == t:
        vs[-1] = v
    else:
        ts.append(t)
        vs.append(v)


def value(changes, ident, width, t):
    ts, vs = changes[ident]
    i = bisect.bisect_right(ts, t) - 1
    if i < 0:
        return "x" * width
    v = vs[i]
    if len(v) < width:  # VCD left-extension: 0/1 pad with 0, x/z pad with themselves
        v = (v[0] if v[0] in "xz" else "0") * (width - len(v)) + v
    return v[-width:]


WORD = [(re.compile(r"^(.+)\.i_SRAM_1P_behavioral_bm_bist\.memory\[(\d+)\]$"), 10),
        (re.compile(r"^(.+)\.s\.m1_sram_standin_mem\[(\d+)\]$"), 10),
        (re.compile(r"^(.+)\.s\.m1_sram_standin_mem<([0-9a-fA-F]+)>$"), 16)]


def canon(name):
    """SRAM word names of the three waveforms -> <inst>.mem[<i>] (README section 2.5); other names unchanged"""
    for rx, base in WORD:
        m = rx.match(name)
        if m:
            return f"{m.group(1)}.mem[{int(m.group(2), base)}]"
    return name


def norm(key, scope):
    """('tb', 'chip', '\\u_x$y') -> 'u_x$y' for keys under the scope named `scope`; None otherwise."""
    if scope not in key:
        return None
    i = key.index(scope)
    return canon(".".join(k.lstrip("\\").strip() for k in key[i + 1:]))


def find(vars_, parent, name):
    for k, v in vars_.items():
        if len(k) >= 2 and k[-2] == parent and k[-1].lstrip("\\") == name:
            return v
    return None


def times_of(changes, ident, width):
    """[(time, int value)] of a counter."""
    ts, vs = changes[ident]
    out = []
    for t, v in zip(ts, vs):
        if all(c in "01" for c in v):
            out.append((t, int(v, 2)))
    return out


def runs(changes, ident, width):
    """[(time, int value)] of a counter, one entry per run of equal values (a writer may repeat an unchanged value)"""
    out = []
    for t, v in times_of(changes, ident, width):
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out


def step_times(vars_, changes):
    """(times, how) of the steps of a waveform where the file marks them: yosys-smtbmc's top-level smt_step (its last
    time stamp is the trace's closing time and carries no state: dropped when no multi-bit signal other than smt_step
    changes there), else the rising edges of a top-level 1-bit clk; ([], None) if neither"""
    if ("smt_step",) in vars_:
        sid, sw = vars_[("smt_step",)]
        ts = [t for t, _ in runs(changes, sid, sw)]
        if ts:
            last = ts[-1]
            wid = {i: w for i, w in vars_.values()}
            moved = any(i != sid and wid.get(i, 1) > 1 and last in tl for i, (tl, _) in changes.items())
            if not moved:
                ts = ts[:-1]
        return ts, "smt_step"
    for k, (i, w) in vars_.items():
        if len(k) == 2 and k[1].lstrip("\\") == "clk" and w == 1 and changes[i][0]:
            out, prev = [], None
            for t, v in zip(*changes[i]):
                if v == "1" and prev != "1":
                    out.append(t)
                prev = v
            return out, "clk"
    return [], None


def repeated(vars_, changes, t_var):
    """(value, times) of a drv.t value taken at two steps of the file, else None: at two separate runs of its value
    changes, or (where the file marks its steps, step_times) at two marked steps"""
    seen = {}
    for t, v in runs(changes, *t_var):
        if v in seen:
            return v, f"{seen[v]}, {t}"
        seen[v] = t
    seen = {}
    for t in step_times(vars_, changes)[0]:
        v = value(changes, t_var[0], t_var[1], t)
        if all(c in "01" for c in v):
            if v in seen:
                return int(v, 2), f"{seen[v]}, {t}"
            seen[v] = t
    return None


def read_list(path):
    out = []
    for ln in open(path):
        if ln.strip() and not ln.startswith("#"):
            k, n, m, lo = ln.rstrip("\n").split("\t")
            out.append((k, n, int(m), int(lo)))
    return out


def sl(v, w, msb, lsb):
    """bits msb..lsb (MSB first) of a value string of width w"""
    return v[w - 1 - msb:w - lsb]


def main(argv):
    args = list(argv)
    mins, shift, state, slist, xbound, bsteps, freef, flip, drop = 200, 0, None, None, None, "all", None, None, None
    mfreef, wabs = None, "skip"
    skip_tx = "--skip-trace-x" in args
    if skip_tx:
        args.remove("--skip-trace-x")
    not_solver = "--not-solver-trace" in args
    if not_solver:
        args.remove("--not-solver-trace")
    cover_to = None
    for opt in ("--min-signals", "--shift", "--state", "--state-list", "--x-bound", "--bound-steps", "--free", "--flip",
                "--plant-drop", "--model-free", "--words-absent", "--cover-to"):
        if opt in args:
            i = args.index(opt)
            if i + 1 >= len(args):
                print(__doc__, file=sys.stderr)
                return 2
            v = args[i + 1]
            del args[i:i + 2]
            try:
                if opt == "--state":
                    state = v
                elif opt == "--state-list":
                    slist = v
                elif opt == "--x-bound":
                    xbound = float(v)
                elif opt == "--bound-steps":
                    if v not in ("all", "last"):
                        raise ValueError(v)
                    bsteps = v
                elif opt == "--free":
                    freef = v
                elif opt == "--flip":
                    fn, fb = v.rsplit(":", 1)
                    flip = (fn, int(fb))
                elif opt == "--plant-drop":
                    drop = v
                elif opt == "--model-free":
                    mfreef = v
                elif opt == "--words-absent":
                    if v not in ("skip", "xonly"):
                        raise ValueError(v)
                    wabs = v
                elif opt == "--shift":
                    shift = int(v)
                elif opt == "--cover-to":
                    cover_to = int(v)
                else:
                    mins = int(v)
            except ValueError:
                print(__doc__, file=sys.stderr)
                return 2
    if len(args) != 3 or (slist is not None and xbound is None) or (slist is None and (xbound is not None or freef
                                                                                       or flip or drop or mfreef)):
        print(__doc__, file=sys.stderr)
        return 2
    label, simf, trf = args
    try:
        sv, sc = parse(simf)
        tv, tc = parse(trf)
        fv, fc = parse(freef) if freef else (None, None)
        entries = read_list(slist) if slist else None
        mfree, absent, und = {}, set(), {}
        for ln in (open(mfreef) if mfreef else []):
            if ln.strip() and not ln.startswith("#"):
                _, n, hi, lo, why = ln.rstrip("\n").split("\t")
                mfree.setdefault(n, set()).update(range(int(lo), int(hi) + 1))
                if why == "absent":
                    absent.add(n)
                elif why == "undriven":
                    und.setdefault(n, set()).update(range(int(lo), int(hi) + 1))
    except (OSError, StopIteration, ValueError) as e:
        print(f"LOADCMP parse error: {e}", file=sys.stderr)
        return 2
    s_t, t_t, t_on = find(sv, "drv", "t"), find(tv, "drv", "t"), find(tv, "drv", "on")
    if not (s_t and t_t and t_on):
        print("LOADCMP FAIL " + label + ": drv.t / drv.on not found in both files")
        return 1
    for role, vv, cc in (("load", sv, sc), ("trace", tv, tc)) + ((("--free waveform", fv, fc),) if freef else ()):
        if not step_times(vv, cc)[0]:
            print(f"LOADCMP ERROR {label}: the {role} has no step marks (no top-level 1-bit clk with a rising edge, no "
                  "top-level smt_step): only step-marked waveforms are read (main ruling W7-75 (2))")
            return 2
    for role, vv, cc, xt in (("load", sv, sc, s_t), ("trace", tv, tc, t_t)):
        rep = repeated(vv, cc, xt)
        if rep:
            print(f"LOADCMP ERROR {label}: drv.t {rep[0]} repeated in the {role} ({role} steps at times {rep[1]}); "
                  "a script cycle must be one step (main ruling W7-65 (3))")
            return 2
    s_chip = {norm(k, "chip"): v for k, v in sv.items() if norm(k, "chip")}
    t_chip = {norm(k, "chip"): v for k, v in tv.items() if norm(k, "chip")}
    errors = []  # error conditions found in the inputs; a FAIL of the comparison wins over them (W7-75 (4))
    if entries is not None and not not_solver:
        hit = sorted(n for n in absent if n in t_chip)
        if hit:
            errors.append(f"{len(hit)} state signal(s) absent from the proof model (the rerun solver netlist) but in the "
                          f"solver's trace: {' '.join(hit[:20])} (main ruling W7-65 (8a))")
    # trace steps: the times at which the trace's script counter takes each value (compressed runs)
    t_runs = runs(tc, *t_t)
    steps, unaligned = [], []
    sim_at = {}
    for tm, v in runs(sc, *s_t):
        sim_at.setdefault(v, tm)
    for tm, v in t_runs:
        if value(tc, t_on[0], 1, tm) == "1":
            steps.append((tm, v))
            if v + shift not in sim_at:
                unaligned.append(v)
    # the trace's first step (the formal start): the earliest time stamp at which it has a step
    cand = [tm for tm, _ in t_runs[:1]] + (step_times(tv, tc)[0][:1] or [])
    start_ok, start_txt = False, "the trace has no step"
    if cand:
        t0 = min(cand)
        v0, on0 = value(tc, t_t[0], t_t[1], t0), value(tc, t_on[0], 1, t0)
        if all(c in "01" for c in v0):
            v0 = int(v0, 2)
            start_ok = on0 == "1" and v0 + shift in sim_at
        start_txt = f"t={v0} drv.on={on0}"
    missing = []
    if entries is not None:
        listed = entries
        use = [e for e in entries if e[1] != drop]

        def fits(n, e, d):
            return n in d and d[n][1] > e[2] >= e[3] >= 0

        comp, xonly, notmodel, untraced = [], [], [], []
        for e in use:
            n = e[1]
            if e[0] == "sram-word":
                if not fits(n, e, s_chip):
                    continue
                if fits(n, e, t_chip) and s_chip[n][1] == t_chip[n][1]:
                    comp.append(e)
                elif wabs == "xonly":
                    xonly.append(e)
                else:
                    untraced.append(e)
            elif fits(n, e, s_chip) and fits(n, e, t_chip) and s_chip[n][1] == t_chip[n][1]:
                comp.append(e)
            elif all(b in mfree.get(n, ()) for b in range(e[3], e[2] + 1)):
                notmodel.append(e)
        done = set(map(tuple, comp + xonly + notmodel + untraced))
        missing = [e for e in listed if tuple(e) not in done]
        lbits = sum(e[2] - e[3] + 1 for e in listed)
        cbits = sum(e[2] - e[3] + 1 for e in comp + xonly)
        print(f"LOADCMP STATESET {label} listed={len(listed)} bits={lbits} compared={len(comp) + len(xonly)} "
              f"bits={cbits} not_in_model={len(notmodel)} words_not_in_trace={len(untraced)} missing={len(missing)}"
              + (f" plant-drop={drop}" if drop else ""))
        for e in missing[:20]:
            print(f"LOADCMP MISSING {e[0]} {e[1]}[{e[2]}:{e[3]}] sim={'yes' if e[1] in s_chip else 'no'} "
                  f"trace={'yes' if e[1] in t_chip else 'no'}")
        if flip and not any(e[1] == flip[0] and e[2] >= flip[1] >= e[3] and flip[1] not in mfree.get(e[1], ())
                            for e in comp):
            print(f"LOADCMP usage error: --flip {flip[0]}:{flip[1]} is not a compared bit", file=sys.stderr)
            return 2
        common = [e[1] for e in comp]
    else:
        common = sorted(n for n in s_chip if n in t_chip and s_chip[n][1] == t_chip[n][1])
        if state:
            try:
                text = open(state).read()
            except OSError as e:
                print(f"LOADCMP parse error: {e}", file=sys.stderr)
                return 2
            keep = set(re.findall(r"^\s*(?:reg|input|output)\s+(?:\[[^\]]+\]\s*)?([^\s;]+)\s*;", text, re.M))
            common = [n for n in common if n in keep or "." in n]
        comp = [("sig", n, s_chip[n][1] - 1, 0) for n in common]
        xonly, mfree = [], {}
    f_chip, free_tm = {}, None
    if freef:
        f_chip = {norm(k, "chip"): v for k, v in fv.items() if norm(k, "chip")}
        f_t = find(fv, "drv", "t")
        if not f_t:
            print("LOADCMP FAIL " + label + ": drv.t not found in the --free waveform")
            return 1
        f_at = {}
        for tm, v in times_of(fc, *f_t):
            f_at.setdefault(v, tm)
    nb = nx = nxl = nfree = nm = nmf = nwx = 0
    shown = 0
    aligned = []
    xmax, xmax_t, over = 0.0, None, False
    bnd = [e for e in (entries or []) if e[0] != "sram-word" and e[1] in s_chip and s_chip[e[1]][1] > e[2]]
    step_bits = sum(e[2] - e[3] + 1 for e in (entries or []) if e[0] != "sram-word")
    # W7-75 (1): listed bits undriven in the proof model are compared at no step: they count at every bounded step
    und_bits = {(e[1], b) for e in (entries or []) if e[0] != "sram-word" for b in und.get(e[1], ()) if e[2] >= b >= e[3]}
    umax, umax_t, umax_parts = 0.0, None, ""
    for tm, v in steps:
        if v + shift not in sim_at:
            continue
        aligned.append(v)
    nal = len(aligned)
    k = 0
    for tm, v in steps:
        if v + shift not in sim_at:
            continue
        first = k == 0
        bounded = bsteps == "all" or k == nal - 1
        k += 1
        st = sim_at[v + shift]
        if first and freef:
            free_tm = f_at.get(v)
        xl = 0
        xbits, fbits = set(), set()  # at a bounded step: bits x in the load, bits free at this step (W7-75 (1))
        for kind, n, msb, lsb in bnd:
            ws = s_chip[n][1]
            vx = sl(value(sc, s_chip[n][0], ws, st), ws, msb, lsb)
            xl += sum(1 for c in vx if c in "xz")
            if bounded:
                xbits.update((n, msb - j) for j, c in enumerate(vx) if c in "xz")
        for kind, n, msb, lsb in comp + xonly:
            ws = s_chip[n][1]
            a = sl(value(sc, s_chip[n][0], ws, st), ws, msb, lsb)
            if n in t_chip and (kind, n, msb, lsb) not in xonly:
                wt = t_chip[n][1]
                b = list(sl(value(tc, t_chip[n][0], wt, tm), wt, msb, lsb))
            else:
                wt, b = ws, ["-"] * len(a)  # xonly: a word the start simulation never wrote
            if first and flip and flip[0] == n and msb >= flip[1] >= lsb:
                j = msb - flip[1]
                if b[j] not in "01":
                    print(f"LOADCMP usage error: --flip {flip[0]}:{flip[1]} is {b[j]} in the trace at the first step",
                          file=sys.stderr)
                    return 2
                b[j] = {"0": "1", "1": "0"}[b[j]]
            fr = None
            if first and freef:
                if n in f_chip and free_tm is not None:
                    wf = f_chip[n][1]
                    fr = sl(value(fc, f_chip[n][0], wf, free_tm), wf, msb, lsb)
            bad = False
            mf = mfree.get(n, ())
            for j, (ca, cb) in enumerate(zip(a, b)):
                if bounded and kind != "sram-word" and ((skip_tx and cb in "xz") or (fr is not None and fr[j] in "xz")):
                    fbits.add((n, msb - j))
                if ca in "xz":
                    nx += 1
                    nxl += 1
                    continue
                if msb - j in mf:
                    nmf += 1
                    continue
                if cb == "-":
                    bad = True
                    continue
                if kind == "sram-word" and cb in "xz":
                    nwx += 1
                    continue
                if (skip_tx and cb in "xz") or (fr is not None and fr[j] in "xz"):
                    nx += 1
                    nfree += 1
                    continue
                nb += 1
                if ca != cb:
                    bad = True
            if bad:
                nm += 1
                if shown < 40:
                    sfx = f"[{msb}:{lsb}]" if entries is not None and (lsb or msb != ws - 1) else ""
                    print(f"LOADCMP MISMATCH t={v} {n}{sfx}: sim={a} trace={''.join(b)}")
                    shown += 1
        if entries is not None and bounded and step_bits:
            share = 100.0 * xl / step_bits
            if share > xmax or xmax_t is None:
                xmax, xmax_t = share, v
            unc = xbits | fbits | und_bits
            ushare = 100.0 * len(unc) / step_bits
            if ushare > umax or umax_t is None:
                umax, umax_t = ushare, v
                umax_parts = (f"{len(unc)} of {step_bits} bits: x in the load {len(xbits)}, free {len(fbits)}, undriven "
                              f"in the proof model {len(und_bits)}, each bit once")
            if ushare > xbound:
                over = True
    consecutive = bool(aligned) and aligned == list(range(aligned[0], aligned[0] + len(aligned)))
    cover_ok = cover_to is None or aligned == list(range(0, cover_to + 1))
    rng = f"{aligned[0]}..{aligned[-1]}" if aligned else "-"
    rule = " rule=state-list" if entries is not None else (" rule=state" if state else " rule=all")
    extra = ""
    if entries is not None:
        extra = (f" bits_xload={nxl} bits_free={nfree} bits_model_free={nmf} bits_word_trace_x={nwx} xload_max={xmax:.2f}%" + (f"@t={xmax_t}" if xmax_t is not None
                 else "") + f" uncompared_max={umax:.2f}%" + (f"@t={umax_t}" if umax_t is not None else "")
                 + f" undriven_bits={len(und_bits)} bound={xbound:g}% bound_steps={bsteps}"
                 + (f" flip={flip[0]}:{flip[1]}" if flip else ""))
    print(f"LOADCMP {label} steps={len(aligned)} t={rng} signals={len(common)} bits_compared={nb} bits_x={nx} "
          f"mismatches={nm}" + (f" shift={shift}" if shift else "") + rule
          + (" skip-trace-x" if skip_tx else "") + extra)
    ok = (bool(aligned) and len(common) >= mins and consecutive and nm == 0 and not missing and not over and start_ok
          and not unaligned and cover_ok)
    if not start_ok:
        print(f"LOADCMP START {label}: the trace's first step ({start_txt}) is not an aligned, compared step (main "
              "ruling W7-65 (1))")
    if unaligned:
        print(f"LOADCMP UNALIGNED {label}: {len(unaligned)} driven trace step(s) with no load step at drv.t"
              f"{f' + {shift}' if shift else ''}: t={' '.join(map(str, unaligned[:10]))} (main ruling W7-65 (3))")
    if not cover_ok:
        print(f"LOADCMP COVER {label}: aligned steps {rng} ({len(aligned)}), required every script cycle 0..{cover_to} "
              "(main ruling W7-65 (2))")
    if over:
        print(f"LOADCMP BOUND {label}: state bits not compared (x in the load, free, or undriven in the proof model) "
              f"above {xbound:g}% at a bounded step (max {umax:.2f}% at t={umax_t}: {umax_parts}; main ruling W7-75 (1))")
    for m in errors:
        print(f"LOADCMP ERROR {label}: {m}" + ("; the comparison FAILs, and FAIL wins over this error (main ruling "
                                               "W7-75 (4))" if not ok else ""))
    if errors and ok:
        return 2
    print(f"LOADCMP {'OK' if ok else 'FAIL'} {label}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
