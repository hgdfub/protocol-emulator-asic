#!/usr/bin/env python3
"""F-SELF-a without a depth bound, by one-step induction from reset (SPEC.md in this directory).

usage: fsg.py --root TREE --out NEWDIR [--par N] [--table FILE] [NAME...]        (inside the pinned image)

The model is put together from TREE: the product chip twice, the frozen checker w7f5_fsa_eq.sv, the frozen preconditions of
w7f5_fsa_top.sv word for word, wiring.svh and a lemma file. Uses the runner parts of ../ind/prove.py."""
import argparse
import collections
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ind"))
import prove as P  # noqa: E402

ENGINES = ("smtbmc bitwuzla", "smtbmc boolector")
EQ, TOP = "props/w7f5_fsa_eq.sv", "props/w7f5_fsa_top.sv"
FIRST = "  // ---- D's registers the preconditions read ----\n"
LAST = "`ifdef FSA_LEMMAS\n"
# these two frozen preconditions are asked for only while core 0 runs: a weaker premise, so a stronger statement
RUNNING = ("if (post) assume (path_ok);", "if (post) assume (!d_listen);")
CUT = (("op_valid", 1, "c_opv"), ("pop_now", 1, "c_popn"), ("pop_core", 2, "c_popc"), ("op_type", 3, "c_opt"),
       ("op_addr", 10, "c_opa"), ("op_data", 16, "c_opd"))
# _4014 (bound in lemmas.svh) is the number of reports of core 0's shadow unit: the counter adds nothing else of the unit
PINNED = ("assign _4016 = _2941 ? _1460 : _4014;", "assign _5513 = _4016 + _5512;", "assign _5516 = _5513 + _5515;",
          "assign _5519 = _5516 + _5518;", "assign _5520 = { _1507,", "assign _5521 = _5509 + _5520;")
BIND = re.compile(r"^\s*wire\s*(?:\[(\d+):0\]\s*)?(\w+)\s*;\s*// @(?:BIND|B) ([ds])\.([\w$.]+)")
K = 1
IDLE = 262


def one_time(text, a, b):
    if text.count(a) != 1:
        raise ValueError(f"text found {text.count(a)} times: {a[:80]!r}")
    return text.replace(a, b)


def chip_copy(text, cut_reg):
    """The chip with the six registers of the host operation replaced by inputs."""
    ports = decls = ""
    for n, w, port in CUT:
        text, d = cut_reg(text, "u_host_if$hif_" + n, w, port)
        ports, decls = ports + f"    {port},\n", decls + d + "\n"
    text = one_time(text, "module protoemu_chip (\n", "module fsg_chip (\n" + ports)
    return re.sub(r"^endmodule\b", lambda m: decls + "endmodule", text, count=1, flags=re.M)


def words():
    out, conn = [], []
    for n in range(3):
        for c in "ds":
            out += [f"  wire [15:0] w_{c}{n}_{i};" for i in range(256)]
            out.append(f"  wire [4095:0] {c}_mem{n} = {{" + ", ".join(f"w_{c}{n}_{i}" for i in reversed(range(256))) + "};")
            conn += [f"connect -nounset -set w_{c}{n}_{i} {c}.prog_sram_{n}.s.m1_sram_standin_mem[{i}]" for i in range(256)]
    return "\n".join(out) + "\n", conn


class Frozen:
    """What a row needs from TREE's frozen files, checked once."""

    def __init__(self, root, standins):
        sys.path.insert(0, os.path.join(root, "test", "formal"))
        import f4_pin as F4
        import f5_run as F5
        formal = os.path.join(root, "test", "formal")
        self.R, self.cut_reg, self.root = F5.R, F4.cut_reg, root
        self.chip = P.read(os.path.join(root, "tt", "src", "protoemu_chip.v"))
        self.eq = P.read(os.path.join(formal, EQ))
        F5.PF.check([os.path.join(formal, p) for p in (EQ, TOP)])
        if self.eq != F5.fsa_eq_text(self.chip):
            raise ValueError("the frozen checker does not belong to this chip")
        gone = [x for x in PINNED if self.chip.count(x) != 1]
        if gone:
            raise ValueError(f"net equations not found: {gone}")
        top = P.read(os.path.join(formal, TOP))
        if top.count(FIRST) != 1 or top.count(LAST) != 1:
            raise ValueError("the frozen top's block is not where it should be")
        self.block = top[top.index(FIRST):top.index(LAST)]
        for x in RUNNING:
            self.block = one_time(self.block, x, x.replace("(post)", "(running)"))
        self.standins = [os.path.join(standins, "m1", f"standin_{x}_good.v") for x in ("prog", "rec")]
        self.sub = os.path.join(formal, "views", "sram_substitute.v")


def lemma_problem(text, others):
    """None, or why the lemma file does more than assert about the names it reads."""
    code = P.strip_comments(text)
    if "`" in code or "$" in code or '"' in code or "\\" in code or "(*" in re.sub(r"@\s*\(\*\)", "@", code):
        return "compiler directive, system function, string, attribute or escaped name"
    m = P.BANNED.search(code)
    if m:
        return f"word {m.group(1)}"
    if re.search(r"\b(module|endmodule|input)\b", code) or re.search(r"[A-Za-z_]\w*\s*\.\s*[A-Za-z_]", code):
        return "module, port or hierarchical name"
    for ln in text.splitlines():
        if "@B" in ln and not BIND.match(ln):
            return f"binding not understood: {ln.strip()[:80]}"
    names = set(re.findall(r"[A-Za-z_]\w*", P.strip_comments(others))) - P.WORDS_OK
    bound = {m.group(2) for m in map(BIND.match, text.splitlines()) if m}
    return P.drive_problem(code, [(n, "") for n in names], bound)


def build(fz, d, drop, plant, lemmas):
    """Writes the model into d/src; returns its Yosys script and the line numbers of the lemma part."""
    src = os.path.join(d, "src")
    os.makedirs(src)
    chip, pl = fz.chip, json.loads(P.read(plant)) if plant else {"edits": []}
    if pl.get("chip_sha256") not in (None, hashlib.sha256(chip.encode()).hexdigest()):
        raise ValueError("the plant was written for another chip")
    if drop and f"`ifndef FSA_DROP_{drop}\n" not in fz.block:
        raise ValueError(f"no such precondition: {drop}")
    for e in pl["edits"]:
        chip = one_time(chip, e["anchor"], e["replacement"])
    w, conn = words() if "_mem0[" in lemmas else ("", [])   # Yosys drops the words when nothing reads them
    head = P.read(os.path.join(HERE, "wiring.svh")) + fz.block + w
    files = {"chip.v": chip_copy(chip, fz.cut_reg), "w7f5_fsa_eq.sv": fz.eq, "fsg_top.sv": head + lemmas + "endmodule\n"}
    for n, t in files.items():
        with open(os.path.join(src, n), "w") as f:
            f.write(t)
    for p in fz.standins + [fz.sub]:
        shutil.copy(p, src)
    decl, binds = fz.R.chip_decls(fz.chip), []
    active = {ln for _, ln in fz.R.active_lines(fz.block, {"FORMAL"})}
    for pre, text in (("eq.", fz.eq), ("", fz.block), ("", lemmas)):
        for ln in text.splitlines():
            m = BIND.match(ln)
            if m and (text is not fz.block or ln in active):
                width = int(m.group(1)) + 1 if m.group(1) else 1
                if "." not in m.group(4) and decl.get(m.group(4), (None, None))[1] != width:
                    raise ValueError(f"{m.group(2)}: {m.group(4)} is not a net of the chip with width {width}")
                binds.append(f"connect -nounset -set {pre}{m.group(2)} {m.group(3)}.{m.group(4)}")
    dfn = f" -DFSA_DROP_{drop}" if drop else ""
    a, b = (os.path.basename(x) for x in fz.standins)
    script = [f"read_verilog -formal {a}", "rename m1_standin formal_standin_prog", f"read_verilog -formal {b}",
              "rename m1_standin formal_standin_rec", "read_verilog -formal sram_substitute.v", "read_verilog -formal -sv chip.v",
              f"read_verilog -formal -sv{dfn} w7f5_fsa_eq.sv fsg_top.sv", "hierarchy -check -top ind_top", "proc", "flatten",
              *binds, "memory -nomap", "memory_map", *conn, "prep -top ind_top", "write_rtlil model.il"]
    return script, head.count("\n")


def reach_ops(jobs, e, l, n):
    """The frozen start script of the W7 jobs (jobs_w7f5.py) as host operations (type, address, data), one per cycle."""
    ops = []
    for f in jobs._fsa_script(e, l, n)[0]:
        if f[0] == 0x10:      # program words of core 0
            ops += [(0, f[1] + i, w) for i, w in enumerate(jobs._words([f]))]
        elif f[0] >> 4 == 2:  # one configuration register: unit, address
            ops.append((1, (f[0] & 3) << 8 | f[1], f[2] << 8 | f[3]))
        elif f[0] >> 4 == 3:  # core control: unit, sub
            ops.append((2, (f[0] & 3) << 8 | f[1], 0))
        else:
            raise ValueError(f"frame not understood: {f}")
    return ops


def reach(fz, d, depth, late):
    """(found, note): one simulated run of the same model, both copies, with the W7 script's operations after reset and
    scrub (IDLE cycles) and the free pins at 0. found: reach.svh's cover is reached and no assumption (precondition) and
    no assertion fails. late = L of SHADOW_EL."""
    import jobs_w7f5
    ops = reach_ops(jobs_w7f5, 1, late, 4)
    script, _ = build(fz, d, None, None, P.read(os.path.join(HERE, "reach.svh")))
    src = os.path.join(d, "src")
    top = P.read(os.path.join(src, "fsg_top.sv"))
    top = one_time(top, "  always @(*) if ($initstate) assume (!rst_n);  // @ASSUME-RESET\n", "")
    top = one_time(top, "module ind_top (input clk, input rst_n, input [7:0] ui_in, input [7:0] uio_in,\n"
                   "                input opv, input popn, input [1:0] popc, input [2:0] opt, input [9:0] opa, input [15:0] opd);\n",
                   "module ind_top (input clk, input rst_n);\n  reg [9:0] age = 10'd0;\n"
                   "  always @(posedge clk) if (age != 10'd1023) age <= age + 10'd1;\n"
                   f"  wire [7:0] ui_in = 8'd0, uio_in = 8'd0;\n  wire popn = 1'b0;\n  wire [1:0] popc = 2'd0;\n"
                   f"  wire opv = age >= 10'd{IDLE} && age < 10'd{IDLE + len(ops)};\n  reg [2:0] opt;\n  reg [9:0] opa;\n"
                   "  reg [15:0] opd;\n  always @(*) case (age)\n"
                   + "".join(f"    10'd{IDLE + i}: {{opt, opa, opd}} = {{3'd{o[0]}, 10'd{o[1]}, 16'd{o[2]}}};\n" for i, o in enumerate(ops))
                   + "    default: {opt, opa, opd} = 29'd0;\n  endcase\n")
    with open(os.path.join(src, "fsg_top.sv"), "w") as f:
        f.write(top)
    script = script[:-1] + ["chformal -lower", f"sim -clock clk -resetn rst_n -rstlen 3 -zinit -n {IDLE + depth} ind_top"]
    with open(os.path.join(src, "reach.ys"), "w") as f:
        f.write("\n".join(script) + "\n")
    log = os.path.join(d, "p_reach.txt")
    rc = P.run(["yosys", "-s", "reach.ys"], src, log, P.CAP)
    said = [x for x in P.read(log).splitlines() if re.search(r"(Assertion|Assumption|Cover)\b.*\b(failed|reached)", x)]
    hit = [x for x in said if "reached" in x and "fsg_top.sv" in x]
    r1 = sum("ssumption" in x and "fsg_top.sv" in x for x in said)
    return rc == 0 and bool(hit) and len(hit) == len(said), \
        f"L={late} operations={len(ops)} rc={rc} reached={len(hit)} assumptions-failed={r1} other-failed={len(said) - len(hit) - r1}"


def model_problem(found, fz, drop, top_text, lemma_from):
    """None, or how the assertions and assumptions of the prepared design differ from the frozen text's and the lemmas'."""
    have = collections.defaultdict(set)
    for kind, where in found:
        for f, n in re.findall(r"([\w.-]+\.\w+):(\d+)\.", where):
            have[kind, f].add(int(n))
    dfn = {"FORMAL"} | ({f"FSA_DROP_{drop}"} if drop else set())
    want = {("$assert", "w7f5_fsa_eq.sv"): {i for i, x in enumerate(fz.eq.splitlines(), 1) if "assert (" in x.split("//")[0]},
            ("$assert", "sram_substitute.v"): {i for i, x in enumerate(P.read(fz.sub).splitlines(), 1) if re.search(r"\bassert\b", x.split("//")[0])}}
    act = [(i, x.split("//")[0]) for i, x in fz.R.active_lines(top_text, dfn)]
    want["$assume", "fsg_top.sv"] = {i for i, x in act if "assume (" in x}
    want["$assert", "fsg_top.sv"] = {i for i, x in act if "assert (" in x and i > lemma_from}
    if any("assert (" in x and i <= lemma_from for i, x in act):
        return "an assertion before the lemma part"
    for key in sorted(set(have) | set(want)):
        if have.get(key, set()) != want.get(key, set()):
            return f"{key[0]} in {key[1]}: lines {sorted(have.get(key, set()) ^ want.get(key, set()))[:8]} differ"
    return None


def one(row, a, fz):
    name, expect, drop, plant, lem = row
    text_ok = not (drop or plant)   # may a gate on the text refuse the row? Only if the row is about a lemma file
    d, out, gates, shown, frozen = os.path.join(a.out, name), [], {}, False, False
    os.makedirs(d)

    def gate(g, ok, note=""):
        gates[g] = bool(ok)
        out.append(f"PROVE GATE {name} {g} {'ok' if ok else 'bad'} {note}".rstrip())
        return ok

    try:
        if expect == "reach":
            gate("REACH", *reach(fz, os.path.join(d, "run"), 45, 2))
            ok, note = reach(fz, os.path.join(d, "control"), 45, 8)   # L = 8: the events are too close together (P-R1)
            gate("REACH-CONTROL", not ok and " rc=0 " in note and "assumptions-failed=0" not in note, note)
            raise StopIteration
        lemmas = P.read(lem)
        w, _ = words()
        why = lemma_problem(lemmas, P.read(os.path.join(HERE, "wiring.svh")) + fz.block + w)
        if gate("LEMMA", why is None, why or os.path.basename(lem)):
            script, n = build(fz, d, drop, plant, lemmas)
            src = os.path.join(d, "src")
            found = P.checks(src, script, "model")
            why = model_problem(found, fz, drop, P.read(os.path.join(src, "fsg_top.sv")), n)
            gate("MODEL", why is None, why or f"assertions and assumptions: {sum(found.values())} cells")
            for eng in ENGINES if expect == "proof" else ENGINES[:1]:
                ok, _, note = P.prove(d, ["read_rtlil model.il", "prep -top ind_top"], K, eng, "")
                gate("PROOF-" + eng.split()[1], ok, note)
                shown = shown or (not ok and "rc=None" not in note and not note.endswith("failed=-"))
                frozen = frozen or bool(re.search(r"failed=.*(FSA-|FSG-)", note))
            os.remove(os.path.join(src, "model.il"))
    except StopIteration:
        pass
    except (ValueError, OSError, KeyError, IndexError) as e:
        gate("ERROR", False, f"{type(e).__name__}: {str(e)[:300]}")
    proofs = [v for g, v in gates.items() if g.startswith("PROOF-")]
    allok = all(gates.values()) and len(proofs) == (len(ENGINES) if expect == "proof" else 1)
    if expect == "reach":
        good = allok = gates.get("REACH", False) and gates.get("REACH-CONTROL", False) and "ERROR" not in gates
    elif expect == "proof":
        good = allok
    else:   # refused: by a gate on the text, or with a failing assertion named (a time limit does not count)
        good = "ERROR" not in gates and not allok and (shown or (text_ok and not (gates["LEMMA"] and gates.get("MODEL"))))
    out.append(f"PROVE ROW {name} expect={expect} got={(expect if expect == 'reach' else 'proof') if allok else 'refused'} {'OK' if good else 'WRONG'}"
               + (f" property-line-failed={'yes' if frozen else 'no'}" if shown else ""))
    with open(os.path.join(d, "result.txt"), "w") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out), flush=True)
    return bool(good)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--par", type=int, default=3)
    ap.add_argument("--table", default=os.path.join(HERE, "table.tsv"))
    ap.add_argument("names", nargs="*")
    a = ap.parse_args()
    a.root, a.out, a.table = (os.path.abspath(x) for x in (a.root, a.out, a.table))
    rows = []
    for ln in P.read(a.table).splitlines():
        if ln.strip() and not ln.startswith("#"):
            r = ln.split("\t")
            if len(r) not in (4, 5) or not re.fullmatch(r"[\w.-]+", r[0]) or r[1] not in ("proof", "refused", "reach") \
                    or (r[1] != "refused" and r[2:] != ["-", "-"]):
                raise SystemExit(f"fsg.py: table row not understood: {r}")
            here = os.path.dirname(a.table)
            plant = None if r[3] == "-" else os.path.join(a.root if r[3].startswith("test/") else here, r[3])
            rows.append((r[0], r[1], None if r[2] == "-" else r[2], plant,
                         os.path.join(here, r[4]) if len(r) == 5 else os.path.join(HERE, "lemmas.svh")))
    if len({r[0] for r in rows}) != len(rows) or set(a.names) - {r[0] for r in rows}:
        raise SystemExit("fsg.py: a row name occurs twice, or no such row")
    rows = [r for r in rows if not a.names or r[0] in a.names]
    os.makedirs(a.out)
    log = os.path.join(a.out, "standins.txt")
    rc = P.run([sys.executable, "-I", "-B", os.path.join(HERE, "..", "ind", "prove.py"), "--standins", a.root, a.out], a.root, log, 1500)
    got = re.findall(r"^STANDINS (.*)$", P.read(log), re.M)
    if rc != 0 or not got:
        raise SystemExit("fsg.py: no memory stand-ins: " + P.tail(log))
    fz = Frozen(a.root, got[-1])
    with concurrent.futures.ThreadPoolExecutor(a.par) as ex:
        res = list(ex.map(lambda r: one(r, a, fz), rows))
    bad = [r[0] for r, ok in zip(rows, res) if not ok]
    print(f"PROVE SUMMARY {'bad' if bad or not res else 'ok'} rows={len(res)} proof={sum(r[1] == 'proof' for r in rows)}" + (f" wrong={','.join(bad)}" if bad else ""))
    return 1 if bad or not res else 0


if __name__ == "__main__":
    sys.exit(main())
