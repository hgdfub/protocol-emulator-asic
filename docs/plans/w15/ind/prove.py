#!/usr/bin/env python3
"""T1, T4 and recorder lemmas by short induction: runs the rows of a table (SPEC.md in this directory).

usage: prove.py --root TREE --out NEWDIR [--par N] [--table FILE] [NAME...]        (inside the pinned image)

For each row TREE's own frozen f4_pin.py checks its pins and builds the job's view (no solver runs there). The lemma file's top
instantiates the frozen top as `t`; the job's own Yosys script is used with that instance name put before every bound
name. SBY then proves the frozen assertions and the lemmas together by k-induction."""
import argparse
import collections
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINES = ("smtbmc yices", "smtbmc bitwuzla")
CAP = 600
WORDS = 512
MEM = "t.a.rec_sram.s.m1_sram_standin_mem"
BIND = re.compile(r"^\s*wire\s*(?:\[\d+:0\]\s*)?(\w+)\s*;\s*// @B (t\.[\w$.]+)\s*$")
WORDS_OK = set("module endmodule input wire reg assign always posedge if assert begin end genvar generate endgenerate for".split())
BANNED = re.compile(r"\b(assume|restrict|cover|initial|force|release|bind|property|sequence|checker|defparam|expect)\b")


def run(cmd, cwd, log, cap):
    """rc of cmd (None: time limit); output goes to the file log."""
    with open(log, "w") as f:
        try:
            return subprocess.run(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, timeout=cap, check=False).returncode
        except subprocess.TimeoutExpired:
            return None


def read(path):
    with open(path, errors="replace") as f:
        return f.read()


def tail(path):
    lines = read(path).strip().splitlines()
    return lines[-1][:200] if lines else ""


def strip_comments(text):
    return re.sub(r"//[^\n]*|/\*.*?\*/", " ", text, flags=re.S)


def drive_problem(body, ports, bound):
    """None, or why the file's own statements could drive something that is not the file's own: an input, a bound wire."""
    body = re.sub(r"\d*'[sS]?[bdhBDH][0-9a-fA-F_]+", " 0 ", body)
    flat = body
    while re.search(r"\([^()]*\)|\[[^\[\]]*\]|\{[^{}]*\}", flat):
        flat = re.sub(r"\([^()]*\)|\[[^\[\]]*\]|\{[^{}]*\}", " ", flat)
    names, driven, labels = [], [], re.findall(r"\bbegin\s*:\s*(\w+)", flat)
    for st in re.split(r";|\bbegin\b(?:\s*:\s*\w+)?|\bend\b|\bendgenerate\b", flat):
        decl = re.match(r"\s*(wire|reg|genvar)\b(.*)", st, re.S)
        for part in decl.group(2).split(",") if decl else [st]:
            lhs = re.split(r"<=|=", part, maxsplit=1)
            last = (re.findall(r"\w+", lhs[0]) or [""])[-1]
            if decl:
                names.append(last)
            if len(lhs) == 2:
                driven.append(last)
    own = set(names)
    if len(own) != len(names) or own & ({n for n, _ in ports} | WORDS_OK):
        return "a name declared twice, or with the name of an input"
    bad = sorted({x for x in driven if x not in own or x in bound or re.fullmatch(r"mw_\d+", x)})
    if bad:
        return f"drives {bad[0] or 'something'}, which is not the file's own"
    odd = sorted(set(re.findall(r"[A-Za-z_]\w*", body)) - own - WORDS_OK - set(labels) - {n for n, _ in ports})
    return f"unknown word {odd[0]}" if odd else None


def lemma_problem(text, top, ports):
    """None, or why the lemma file is not one module that only adds assertions to an untouched instance of top."""
    code = strip_comments(text)
    if "`" in code:
        return "compiler directive"
    if "$" in code:
        return "system function"
    if '"' in code or "(*" in re.sub(r"@\s*\(\*\)", "@", code) or "\\" in code:
        return "string, attribute or escaped name"
    m = BANNED.search(code)
    if m:
        return f"word {m.group(1)}"
    if re.findall(r"\bmodule\s+(\w+)", code) != ["ind_top"] or len(re.findall(r"\bendmodule\b", code)) != 1:
        return "not exactly one module ind_top"
    head = re.search(r"\bmodule\s+ind_top\s*\((.*?)\)\s*;", code, re.S)
    if not head or re.sub(r"\s+", " ", head.group(1)).strip() != ", ".join(f"input {r}{n}" for n, r in ports):
        return "ports of ind_top are not the frozen top's"
    inst = re.findall(r"\b(\w+)\s+(\w+)\s*\(\s*\.(.*?)\)\s*;", code, re.S)
    if [x[:2] for x in inst] != [(top, "t")]:
        return "not exactly one instance, the frozen top as t"
    if re.sub(r"\s+", " ", "." + inst[0][2]).strip() != ", ".join(f".{n}({n})" for n, _ in ports):
        return "the instance's ports are not passed through by name"
    body = code.replace(re.search(r"\bw7f4_\w+\s+t\s*\(.*?\)\s*;", code, re.S).group(0), " ")
    if re.search(r"[A-Za-z_]\w*\s*\.\s*[A-Za-z_]", body):
        return "hierarchical name"
    if "assert" not in body:
        return "no assertion"
    for ln in text.splitlines():
        if "@B" in ln and not BIND.match(ln):
            return f"binding not understood: {ln.strip()[:80]}"
    body = re.sub(r"\bmodule\s+ind_top\s*\(.*?\)\s*;", " ", body, count=1, flags=re.S)
    return drive_problem(body, ports, {m.group(1) for m in map(BIND.match, text.splitlines()) if m})


def top_ports(view, top):
    for f in sorted(os.listdir(view)):
        m = re.search(r"\bmodule\s+" + top + r"\s*\((.*?)\)\s*;", strip_comments(read(os.path.join(view, f))), re.S)
        if m:
            out = []
            for p in m.group(1).split(","):
                q = re.fullmatch(r"\s*input\s+(\[\d+:0\]\s*)?(\w+)\s*", p)
                if not q:
                    raise ValueError(f"port of {top} not understood: {p}")
                out.append((q.group(2), (q.group(1).strip() + " ") if q.group(1) else ""))
            return out
    raise ValueError(f"{top} not in the view")


def ind_script(script, top, lemma_name, text):
    """The frozen job's Yosys script, with ind_top as the top and the frozen instance's names one level deeper."""
    out, seen = [], collections.Counter()
    for ln in script:
        if ln == f"hierarchy -check -top {top}":
            out += [f"read_verilog -formal -sv {lemma_name}", "hierarchy -check -top ind_top"]
            seen["hier"] += 1
        elif ln.startswith("connect "):
            m = re.fullmatch(r"connect -nounset -set (\w+) ([\w$.]+)", ln)
            if not m:
                raise ValueError(f"script line not understood: {ln}")
            out.append(f"connect -nounset -set t.{m.group(1)} t.{m.group(2)}")
        elif ln == f"prep -top {top}":
            for x in text.splitlines():
                m = BIND.match(x)
                if m:
                    out.append(f"connect -nounset -set {m.group(1)} {m.group(2)}")
            if re.search(r"^\s*wire \[15:0\] mw_0;", text, re.M):
                out += ["memory -nomap", "memory_map"]
                out += [f"connect -nounset -set mw_{i} {MEM}[{i}]" for i in range(WORDS)]
            out.append("prep -top ind_top")
            seen["prep"] += 1
            break
        else:
            out.append(ln)
    if seen != {"hier": 1, "prep": 1}:
        raise ValueError(f"script of the frozen job not understood: {dict(seen)}")
    return out


def checks(d, script, name):
    """Counter of (kind, file:line...) of the assertions and assumptions of the prepared design."""
    ys = os.path.join(d, name + ".ys")
    with open(ys, "w") as f:
        f.write("\n".join(script + ["chformal -lower", "select t:$assert t:$assume t:$cover t:$live t:$fair",
                                    f"write_json -selected {name}.json"]) + "\n")
    rc = run(["yosys", "-q", "-s", name + ".ys"], d, os.path.join(d, name + ".txt"), CAP)
    if rc != 0:
        raise ValueError(f"yosys {name}: rc={rc} {tail(os.path.join(d, name + '.txt'))}")
    c = collections.Counter()
    with open(os.path.join(d, name + ".json")) as f:
        for mod in json.load(f)["modules"].values():
            for cell in mod["cells"].values():
                c[(cell["type"], cell["attributes"].get("src", "?"))] += 1
    return c


def tags_of(src, found):
    """The @TAGs of the frozen source lines whose assertions are in the prepared design."""
    out = set()
    for kind, where in found:
        m = re.match(r"([\w./-]+):(\d+)\.", where)
        if kind == "$assert" and m:
            out.update(re.findall(r"// @([\w-]+)", read(os.path.join(src, os.path.basename(m.group(1)))).splitlines()[int(m.group(2)) - 1])[:1])
    return sorted(out)


def model_problem(frozen, ours, lemma_name):
    own = {k: n for k, n in ours.items() if k[1].startswith(lemma_name + ":")}
    rest = {k: n for k, n in ours.items() if k not in own}
    if not frozen or rest != dict(frozen):
        diff = sorted(k for k in set(frozen) | set(rest) if frozen.get(k) != rest.get(k))
        return f"frozen assertions or assumptions differ: {diff[:3]}"
    if not own or {k[0] for k in own} != {"$assert"}:
        return "the lemma file adds something other than assertions, or nothing"
    return None


def prove(d, script, k, engine, tag):
    """(passed, failing source lines, note)"""
    name = "p_" + engine.split()[1]
    files = [f for f in sorted(os.listdir(os.path.join(d, "src")))]
    with open(os.path.join(d, name + ".sby"), "w") as f:
        f.write(f"[options]\nmode prove\ndepth {k}\n\n[engines]\n{engine}\n\n[script]\n" + "\n".join(script)
                + "\n\n[files]\n" + "\n".join("src/" + x for x in files) + "\n")
    log = os.path.join(d, name + ".txt")
    rc = run(["sby", "-f", name + ".sby"], d, log, CAP)
    text = read(log)
    ok = (rc == 0 and re.search(r"DONE \(PASS, rc=0\)", text) and "successful proof by k-induction" in text
          and re.search(r"returned pass for basecase", text) and re.search(r"returned pass for induction", text)
          and not re.search(r"returned (?!pass)\w+ for|DONE \((?!PASS)", text))
    failed = sorted(set(re.findall(r"failed assertion \S+ at (\S+?):(\d+)", text)))
    shutil.rmtree(os.path.join(d, name, "model"), ignore_errors=True)
    hits = []
    for f, n in failed:
        p = os.path.join(d, "src", os.path.basename(f))
        line = read(p).splitlines()[int(n) - 1] if os.path.exists(p) else ""
        hits += re.findall(r"// @([\w-]+)", line)[:1]
    sec = re.findall(r"Elapsed clock time.*\((\d+)\)", text)
    note = f"engine={engine.split()[1]} k={k} rc={rc} s={sec[-1] if sec else '?'} failed={','.join(hits) or '-'}"
    return bool(ok), [h for h in hits if tag and h.startswith(tag)], note


def derive(root, job, d, standins):
    """--derive (a fresh interpreter per job): the view of a W7-F4 job as TREE's f4_pin.py main() builds it, up to SBY."""
    sys.path.insert(0, os.path.join(root, "test", "formal"))
    import f4_pin as F
    j = {x["name"]: x for x in F.J.JOBS}[job]
    if j["view"] != "part" or "w7f4_" not in j["part"]["top"]:
        raise ValueError(f"{job} is not a W7-F4 job")
    text = read(os.path.join(root, F.R.CHIP_FILE))
    F.freeze(j)
    bad = [x for x in F.check(text, F.job_nets(j)) if not x[1]] + F.key_problems(j, hashlib.sha256(text.encode()).hexdigest())
    if bad:
        raise ValueError(f"pin guard: {bad[:3]}")
    os.makedirs(d)
    a = argparse.Namespace(root=root, chip=F.R.CHIP_FILE, out=d, standins=standins, official=None, rtl=None)
    files, script, _ = F.build_part_view(j, a, standins, d)
    print("DERIVED " + json.dumps(dict(part=j["part"], files=[os.path.abspath(f) for f in files], script=script)))


def standins_of(root, out):
    """The memory stand-ins, generated from TREE by the frozen runner."""
    sys.path.insert(0, os.path.join(root, "test", "formal"))
    import run_formal as R
    print("STANDINS " + os.path.abspath(R.standins_dir(argparse.Namespace(root=root, out=out, standins=None))))


def fresh(args, a, log):
    """The JSON or path that this script prints when started again with args; None if it failed."""
    rc = run([sys.executable, "-I", "-B", os.path.abspath(__file__), *args], a.root, log, 1500)
    m = re.findall(r"^(?:DERIVED|STANDINS) (.*)$", read(log), re.M)
    return m[-1] if rc == 0 and m else None


def one(row, a):
    name, job, lem, k, expect, plant = row
    d = os.path.join(a.out, name)
    os.makedirs(d)
    out, gates, tagged = [], {}, False

    def gate(g, ok, note=""):
        gates[g] = bool(ok)
        out.append(f"PROVE GATE {name} {g} {'ok' if ok else 'bad'} {note}".rstrip())
        return ok

    tag = expect.partition(":")[2]
    try:
        got = fresh(["--derive", a.root, job, os.path.join(d, "derive"), a.standins], a, os.path.join(d, "derive.txt"))
        if not gate("DERIVE", got, f"job={job} {'' if got else tail(os.path.join(d, 'derive.txt'))}"):
            raise StopIteration
        dv = json.loads(got)
        src = os.path.join(d, "src")
        os.makedirs(src)
        for f in dv["files"]:
            shutil.copy(f, src)
        script = dv["script"]
        if plant != "-":
            edits = json.loads(read(os.path.join(os.path.dirname(a.table), plant)))["edits"]
            for c in dv["part"]["copies"]:
                f = os.path.join(src, "protoemu_chip" + ("" if c == "a" else "_" + c) + ".v")
                t = read(f)
                for e in edits:
                    if t.count(e["anchor"]) != 1:
                        raise ValueError(f"plant {plant}: anchor occurs {t.count(e['anchor'])} times")
                    t = t.replace(e["anchor"], e["replacement"])
                with open(f, "w") as g:
                    g.write(t)
        top = dv["part"]["top"]
        lp = os.path.join(os.path.dirname(a.table), lem)
        text, ln = read(lp), "ind_" + os.path.basename(lp)
        why = lemma_problem(text, top, top_ports(src, top))
        gate("LEMMA", why is None, why or os.path.basename(lp))
        if why is None or not expect.startswith("refused"):
            if why:
                raise StopIteration
            shutil.copy(lp, os.path.join(src, ln))
            cut = script.index(f"prep -top {top}") + 1
            ours = ind_script(script, top, ln, text)
            frozen = checks(src, script[:cut], "frozen")
            why = model_problem(frozen, checks(src, ours, "ours"), ln)
            gate("MODEL", why is None, why or f"frozen assertions: {' '.join(tags_of(src, frozen))}")
            for x in ("frozen", "ours"):
                for e in (".ys", ".json", ".txt"):
                    shutil.move(os.path.join(src, x + e), os.path.join(d, x + e))
            for eng in ENGINES if expect == "proof" else ENGINES[:1]:
                ok, hit, note = prove(d, ours, k, eng, tag)
                gate("PROOF-" + eng.split()[1], ok, note)
                tagged = tagged or bool(hit)
    except StopIteration:
        pass
    except (ValueError, OSError, AttributeError, KeyError, IndexError) as e:
        gate("ERROR", False, f"{type(e).__name__}: {str(e)[:300]}")
    proofs = [v for g, v in gates.items() if g.startswith("PROOF-")]
    allok = all(gates.values()) and len(proofs) == (len(ENGINES) if expect == "proof" else 1)
    if expect == "proof":
        good = allok
    elif tag:
        good = gates.get("DERIVE") and gates.get("LEMMA") and gates.get("MODEL") and proofs == [False] and tagged
    else:
        good = gates.get("DERIVE") and not allok and "ERROR" not in gates
    out.append(f"PROVE ROW {name} expect={expect} got={'proof' if allok else 'refused'} {'OK' if good else 'WRONG'}")
    with open(os.path.join(d, "result.txt"), "w") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out), flush=True)
    return bool(good)


def main():
    if sys.argv[1:2] == ["--derive"]:
        return derive(*sys.argv[2:])
    if sys.argv[1:2] == ["--standins"]:
        return standins_of(*sys.argv[2:])
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--par", type=int, default=4)
    ap.add_argument("--table", default=os.path.join(HERE, "table.tsv"))
    ap.add_argument("names", nargs="*")
    a = ap.parse_args()
    a.root, a.out, a.table = (os.path.abspath(x) for x in (a.root, a.out, a.table))
    rows = [ln.split("\t") for ln in read(a.table).splitlines() if ln.strip() and not ln.startswith("#")]
    for r in rows:
        if len(r) != 6 or not re.fullmatch(r"[\w.-]+", r[0]) or not re.fullmatch(r"[1-9]\d?", r[3]) \
                or not re.fullmatch(r"proof|refused(:[\w-]+)?", r[4]):
            raise SystemExit(f"prove.py: table row not understood: {r}")
        if r[4] == "proof" and r[5] != "-":
            raise SystemExit(f"prove.py: a proof row must use the chip as it is: {r[0]}")
    if len({r[0] for r in rows}) != len(rows):
        raise SystemExit("prove.py: a row name occurs twice")
    unknown = set(a.names) - {r[0] for r in rows}
    if unknown:
        raise SystemExit(f"prove.py: no such rows: {sorted(unknown)}")
    rows = [(r[0], r[1], r[2], int(r[3]), r[4], r[5]) for r in rows if not a.names or r[0] in a.names]
    os.makedirs(a.out)
    a.standins = fresh(["--standins", a.root, a.out], a, os.path.join(a.out, "standins.txt"))
    if not a.standins:
        raise SystemExit("prove.py: no memory stand-ins: " + tail(os.path.join(a.out, "standins.txt")))
    with concurrent.futures.ThreadPoolExecutor(a.par) as ex:
        res = list(ex.map(lambda r: one(r, a), rows))
    bad = [r[0] for r, ok in zip(rows, res) if not ok]
    print(f"PROVE SUMMARY {'bad' if bad or not res else 'ok'} rows={len(res)}" + (f" wrong={','.join(bad)}" if bad else ""))
    return 1 if bad or not res else 0


if __name__ == "__main__":
    sys.exit(main())
