#!/usr/bin/env python3
"""RTL independence check: nothing under ROOT/hw may refer to the reference model.

The contract (rules L, P, M, S, C and the forbidden-library set F) is tools/rtl-indep/README.md; run through
check.sh. Usage: rtl_indep.py ROOT. Exit 0 PASS, 1 FAIL (one HIT line per hit), 2 setup error.
"""
import hashlib
import os
import re
import sys

ALWAYS_FORBIDDEN = {"protoemu_model", "modelrun_model"}  # F0
SKIP_DIRS = {".git", "_build", "_work"}
OCAML_EXT = (".ml", ".mli", ".mll", ".mly")
NAMECHAR = r"A-Za-z0-9_.\-"
# a path name "ends there" (README rule P1): followed by "/", end of line or a character outside NAMECHAR, or by
# one or more full stops that are themselves followed by end of line or such a character (W4-A fix: "model/src.")
ENDS = rf"(?=\.*(?:[^{NAMECHAR}]|$))"


class SetupError(Exception):
    pass


class ParseError(Exception):
    pass


# ---------------------------------------------------------------- dune s-expressions
def dune_tokens(text):
    """Tokens of a dune file: ('(', line), (')', line), ('atom', value, line), ('#;', line)."""
    toks, i, n, line = [], 0, len(text), 1
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
            i += 1
        elif c.isspace():
            i += 1
        elif c == ";":
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith("#|", i):
            j = text.find("|#", i + 2)
            if j < 0:
                raise ParseError(f"line {line}: unterminated #| comment")
            line += text.count("\n", i, j)
            i = j + 2
        elif text.startswith("#;", i):
            toks.append(("#;", line))
            i += 2
        elif c in "()":
            toks.append((c, line))
            i += 1
        elif c == '"':
            j, buf = i + 1, []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    buf.append(text[j + 1])
                    j += 2
                else:
                    buf.append(text[j])
                    j += 1
            if j >= n:
                raise ParseError(f"line {line}: unterminated string")
            toks.append(("atom", "".join(buf), line))
            line += text.count("\n", i, j)
            i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '();"':
                j += 1
            toks.append(("atom", text[i:j], line))
            i = j
    return toks


def dune_parse(text):
    """List of top-level data. A datum is (value, line) for an atom or a Python list for a list."""
    toks = dune_tokens(text)
    pos = 0

    def datum():
        nonlocal pos
        if pos >= len(toks):
            raise ParseError("unexpected end of file")
        t = toks[pos]
        pos += 1
        if t[0] == "atom":
            return (t[1], t[2])
        if t[0] == "#;":
            datum()  # the commented-out datum
            return None
        if t[0] == ")":
            raise ParseError(f"line {t[1]}: unbalanced ')'")
        items = []
        while True:
            if pos >= len(toks):
                raise ParseError(f"line {t[1]}: unbalanced '('")
            if toks[pos][0] == ")":
                pos += 1
                return items
            d = datum()
            if d is not None:
                items.append(d)

    out = []
    while pos < len(toks):
        d = datum()
        if d is not None:
            out.append(d)
    return out


def head(x):
    return x[0][0] if isinstance(x, list) and x and isinstance(x[0], tuple) else None


def field(stanza, name):
    for x in stanza[1:]:
        if head(x) == name:
            return x
    return None


def atoms(x):
    if isinstance(x, tuple):
        yield x
    else:
        for y in x:
            yield from atoms(y)


def libraries_fields(x):
    """Every (libraries ...) list at any depth of x."""
    if isinstance(x, list):
        if head(x) == "libraries":
            yield x
        for y in x:
            yield from libraries_fields(y)


def read_text(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8", errors="replace")


# ---------------------------------------------------------------- forbidden libraries F
def under(path, top):
    return os.path.commonpath([path, top]) == top


def collect_libraries(root):
    """[(dir, {names}, module or None, {deps})] and the set of dirs that copy files from ROOT/model."""
    libs, copydirs = [], set()
    model_top = os.path.join(root, "model")
    for d, dirs, files in os.walk(root, followlinks=False):
        if d == root:
            dirs[:] = [x for x in dirs if x != "hw"]
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        if "dune" not in files or os.path.islink(os.path.join(d, "dune")):
            continue
        path = os.path.join(d, "dune")
        try:
            stanzas = dune_parse(read_text(path))
        except ParseError as e:
            raise SetupError(f"cannot parse {os.path.relpath(path, root)}: {e}")
        for s in stanzas:
            h = head(s)
            if h == "library":
                names, module = set(), None
                nm = field(s, "name")
                if nm and len(nm) > 1 and isinstance(nm[1], tuple):
                    names.add(nm[1][0])
                    module = nm[1][0][:1].upper() + nm[1][0][1:]
                pn = field(s, "public_name")
                if pn and len(pn) > 1 and isinstance(pn[1], tuple):
                    names.add(pn[1][0])
                deps = set()
                for lf in libraries_fields(s):
                    deps |= {a[0] for a in atoms(lf[1:])}
                libs.append((d, names, module, deps))
            elif h in ("copy_files", "copy_files#"):
                srcs = []
                for x in s[1:]:
                    if isinstance(x, tuple):
                        srcs.append(x[0])
                    elif head(x) == "files" and len(x) > 1 and isinstance(x[1], tuple):
                        srcs.append(x[1][0])
                for g in srcs:
                    if under(os.path.normpath(os.path.join(d, g)), model_top):
                        copydirs.add(d)
    return libs, copydirs


def forbidden(root):
    mdune = os.path.join(root, "model", "src", "dune")
    if not os.path.isfile(mdune):
        raise SetupError("model/src/dune does not exist")
    try:
        mlibs = [s for s in dune_parse(read_text(mdune)) if head(s) == "library"]
    except ParseError as e:
        raise SetupError(f"cannot parse model/src/dune: {e}")
    if not mlibs:
        raise SetupError("model/src/dune defines no library")
    libs, copydirs = collect_libraries(root)
    model_top = os.path.join(root, "model")
    F = set(ALWAYS_FORBIDDEN)
    modules = {n[:1].upper() + n[1:] for n in ALWAYS_FORBIDDEN}
    members = [False] * len(libs)
    changed = True
    while changed:
        changed = False
        for i, (d, names, module, deps) in enumerate(libs):
            if members[i]:
                continue
            if under(d, model_top) or d in copydirs or deps & F:
                members[i] = True
                changed = True
                F |= names
                if module:
                    modules.add(module)
    return F, modules


# ---------------------------------------------------------------- OCaml comments and strings
def skip_string(s, i):
    j = i + 1
    while j < len(s):
        if s[j] == "\\":
            j += 2
        elif s[j] == '"':
            return j + 1
        else:
            j += 1
    return len(s)


QUOTED = re.compile(r"\{([a-z_]*)\|")
CHARLIT = re.compile(r"'(?:\\(?:[\\'\"ntbr ]|[0-9]{3}|x[0-9a-fA-F]{2}|o[0-7]{3}|u\{[0-9a-fA-F]+\})|[^\\'\n])'")


def skip_quoted(s, i):
    m = QUOTED.match(s, i)
    end = "|" + m.group(1) + "}"
    j = s.find(end, m.end())
    return len(s) if j < 0 else j + len(end)


def strip_ocaml(src):
    """Blank OCaml comments, string literals and character literals, keeping line breaks."""
    out = list(src)

    def blank(a, b):
        for k in range(a, b):
            if out[k] != "\n":
                out[k] = " "

    i, n = 0, len(src)
    while i < n:
        if src.startswith("(*", i):
            j, depth = i + 2, 1
            while j < n and depth:
                if src.startswith("(*", j):
                    depth, j = depth + 1, j + 2
                elif src.startswith("*)", j):
                    depth, j = depth - 1, j + 2
                elif src[j] == '"':
                    j = skip_string(src, j)
                elif QUOTED.match(src, j):
                    j = skip_quoted(src, j)
                else:
                    j += 1
            blank(i, j)
            i = j
        elif src[i] == '"':
            j = skip_string(src, i)
            blank(i, j)
            i = j
        elif QUOTED.match(src, i):
            j = skip_quoted(src, i)
            blank(i, j)
            i = j
        elif src[i] == "'" and not (i and (src[i - 1].isalnum() or src[i - 1] in "_'")):
            m = CHARLIT.match(src, i)
            if m:
                blank(i, m.end())
                i = m.end()
            else:
                i += 1
        else:
            i += 1
    return "".join(out)


# ---------------------------------------------------------------- the scan
def main(argv):
    if len(argv) != 2:
        print("RTL-INDEP RESULT ERROR: usage: check.sh [ROOT]")
        return 2
    root = os.path.realpath(argv[1])
    hw = os.path.join(root, "hw")
    if not os.path.isdir(hw):
        print("RTL-INDEP RESULT ERROR: ROOT/hw is not a directory")
        return 2
    try:
        F, modules = forbidden(root)
    except SetupError as e:
        print(f"RTL-INDEP RESULT ERROR: {e}")
        return 2

    entries = sorted(os.listdir(os.path.join(root, "model")), key=lambda x: (-len(x), x))
    alt = "|".join(re.escape(e) for e in entries)
    path_rules = [
        ("P1", re.compile(rf"(?<![{NAMECHAR}])model/(?:(?:{alt}){ENDS}|[*?\[])"), "path into model/"),
        ("P2", re.compile(rf"(?:\.\./)+model{ENDS}"), "relative path to model/"),
        ("P3", re.compile(rf"tools/modelrun{ENDS}"), "path into tools/modelrun/"),
        ("P4", re.compile(r"w4-c3-measure/patches"), "path into docs/plans/w4-c3-measure/patches/"),
    ]
    mod_re = re.compile(r"(?<![A-Za-z0-9_'.])(" + "|".join(sorted(map(re.escape, modules))) + r")(?![A-Za-z0-9_'])")

    copies = {}
    for top in (os.path.join(root, "model", "src"), os.path.join(root, "docs", "plans", "w4-c3-measure", "patches")):
        for d, dirs, files in os.walk(top, followlinks=False):
            for f in files:
                p = os.path.join(d, f)
                if os.path.isfile(p) and not os.path.islink(p) and os.path.getsize(p) > 0:
                    with open(p, "rb") as fh:
                        copies[hashlib.sha256(fh.read()).hexdigest()] = os.path.relpath(p, root)

    hits, nfiles = [], 0

    def hit(rule, rel, line, why, text):
        loc = f"{rel}:{line}" if line else rel
        hits.append(f"HIT {rule} {loc}: {why}: {text.strip()[:120]}")

    for d, dirs, files in os.walk(hw, followlinks=False):
        dirs.sort()
        for name in sorted(dirs) + sorted(files):
            p = os.path.join(d, name)
            rel = os.path.relpath(p, root)
            if os.path.islink(p):
                target = os.path.realpath(p)
                if not under(target, hw):
                    hit("S", rel, 0, "symlink to a target outside hw/", os.readlink(p))
                continue
            if name not in files or not os.path.isfile(p):
                continue
            nfiles += 1
            with open(p, "rb") as fh:
                data = fh.read()
            if data and hashlib.sha256(data).hexdigest() in copies:
                hit("C", rel, 0, "byte-identical copy of " + copies[hashlib.sha256(data).hexdigest()], "")
            text = data.decode("utf-8", errors="replace")
            for k, line in enumerate(text.splitlines(), 1):
                for rule, rx, why in path_rules:
                    m = rx.search(line)
                    if m:
                        hit("P", rel, k, f"{why} ({rule}: '{m.group(0)}')", line)
            if name == "dune":
                try:
                    stanzas = dune_parse(text)
                except ParseError as e:
                    hit("L", rel, 0, f"dune file cannot be parsed ({e}), so its libraries cannot be checked", "")
                    stanzas = []
                for s in stanzas:
                    for lf in libraries_fields(s):
                        for value, line in atoms(lf[1:]):
                            if value in F:
                                hit("L", rel, line, f"links the forbidden library {value}", value)
            if name.endswith(OCAML_EXT):
                code = strip_ocaml(text)
                for k, (cl, ol) in enumerate(zip(code.splitlines(), text.splitlines()), 1):
                    m = mod_re.search(cl)
                    if m:
                        hit("M", rel, k, f"names the model library module {m.group(1)}", ol)

    for h in hits:
        print(h)
    summary = f"{len(hits)} hits; {nfiles} files under hw/; forbidden libraries: {' '.join(sorted(F))}"
    print(f"RTL-INDEP RESULT {'FAIL' if hits else 'PASS'} ({summary})")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
