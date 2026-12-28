#!/usr/bin/env python3
"""pagebind.py (W11-DITTO, checker fix 1): the numbers of a public page bound to named values. A library used by
d1/pagecheck.py, d3/pagecheck.py and b7/pagecheck.py (it has no command line); standard library only.

The rule (main, 2026-12-22): every number of a page's visible text is bound to one named value of the recorded run or
of a named committed file, and a number that is bound to nothing is red. "It occurs somewhere in the output" is not a
binding.

The lines of a page (checker fix 2, 2026-12-22: the classification is total and is made on the raw file). Every line
of the file belongs to exactly one class, decided line by line from the top, by the first of these rules that applies:
  1 fenced line    the page is inside a fenced block: every line up to the closing line is a fenced line, whatever
                   it holds; the closing line (a fence line) holds nothing but the character that opened the block
                   (backquote or tilde), at least as many as the opening line began with, and blanks around them
  2 comment line   the page is inside an HTML comment: every line up to and including the next line that holds "-->"
  3 fence line     the first non-blank characters are three or more backquotes or tildes: a fenced block opens
  4 comment line   the first non-blank characters are "<!--": a comment opens (it may close on the same line)
  5 table row      the first non-blank character is "|", indented or not
  6 heading        the first non-blank character is "#"
  7 prose          every other line, blank lines too
and each class is owned:
  fenced lines     by the page checker: every non-blank fenced line is a line of a declared excerpt of the run or,
                   verbatim, a 'command' line of the binding file, each command at most once on the page; a fenced
                   line that no declaration owns is red
  table rows       by the page checker's table check: the rows of the page, as they stand in the file (leading blanks
                   included), are the rows of the run's declared table, each once, in order; a row that no declared
                   table owns is red, on every page, also on a page that declares no table. What markdown may read
                   as a row without a leading "|" is red too: a heading or prose line that holds "|" anywhere, and
                   a prose line that is not blank and stands directly after a table row
  comment lines    are not visible text and are held to hold nothing that could be a row, an excerpt or a number: a
                   comment that holds "|", three backquotes, three tildes or a digit of any script is red (a
                   commented-out row or number is how a stale one survives). A comment opens at the start of a line
                   and nothing but blanks follows its "-->": "<!--" or "-->" inside a line of another class is red.
                   A comment or a fenced block that is not closed at the end of the file is red.
  headings, prose  by the number rule below (a heading is checked as prose)
Visible text: every line that is not a comment line (the word limits count it).
In the prose every digit must lie in one of
  a bound slot    the binding file gives phrases, text of the page with slots: 'phrase sends {frames} frames'. Where
                  the phrase stands in the prose (white space of any length is one blank), the word in the slot is
                  bound to the value of that name and must be equal to it. A phrase that does not stand in the page
                  binds nothing; a number whose sentence was reworded is then bound to nothing and red. A phrase may
                  hold no digit of its own outside declared names, and must hold two letters in a row. Where two
                  phrases cover the same word, the longer phrase binds it.
  a held text     a text another check of the page checker holds verbatim against the run (a quoted summary line)
  a declared name 'name T0 P2 I2C': a word in which every run of digits touches a letter (a label, not a number)
A word of exactly four upper-case hex digits that lies in none of them is a number too. Any other digit is red:
"bound to nothing". A digit is any character of a Unicode number category (full-width digits, superscripts, Roman
numeral signs, circled numbers and the like count); a digit that is not an ASCII digit is never bound and is red.
A link target, "](" up to the next ")" with no blank in between, is not text the reader sees and is removed before
the number rule (the link's text stays and is checked); a target that holds a blank is not removed. The numeral "N. "
that opens a list item is not a number of the text if it is 1 or follows the numeral before it (otherwise it is an
error).

Values, in the binding file:
  value NAME = SRC PATH :: REGEX   the one group of REGEX, which must match exactly once in the file (a pattern that
                                   matches twice or not at all gives no value: red). The group holds no literal
                                   letter or digit. SRC names a directory of the recorded run the checker was given
                                   (each checker lists its sources), or 'file': PATH from the repository root, a file
                                   that git tracks and that is, in the checked tree, the file as committed (a file
                                   changed and not committed gives no value).
  value NAME = calc EXPR           + - * / // ( ) round(), over whole numbers and other values
and values the checker gives itself (the run's name and the like; each checker lists them).
Equality of a word of the page and a value: as text, where a decimal number is the same with or without thousands
separators (34,259 = 34259). A value of 40 hex digits is a commit id: the page gives its first 9 digits or more.
A value that is a time (2026-12-22T15:52:44Z or ...+00:00) is equal to its time of day (15:52:44) or to the whole
time in either form; a slot written {NAME:date} takes its date (2026-12-22) and nothing else.

Placeholders (main's ruling on Q1): any of PLACEHOLDER (also inside a word), and as words TBD, TODO, FIXME and any run
of three or more X (XXX, XXXX, ...); "??", a "{{...}}" form or a "[...FILLS...]" form; in any letter case, in the
visible text or in a comment.

Nothing is written under the repository (W11-DITTO after B9, A1, 2026-12-23): "is this file what the commit holds"
is answered by comparing blob ids (git ls-tree against git hash-object, see unchanged()), not by git diff or git
status, which rewrite the index file when a file's time has changed; git is asked with GIT_OPTIONAL_LOCKS=0; the
checkers that import this module switch the bytecode cache off before they do.
"""
import ast
import os
import re
import subprocess
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
WORD = r"[0-9A-Za-z_]+(?:[-.:,/+][0-9A-Za-z_]+)*"
SLOT = re.compile(r"\{([A-Za-z][A-Za-z0-9_.]*)(?::(date))?\}")
PLACEHOLDERS = (r"placeholder", r"(?<![0-9a-z])(?:tbd|todo|fixme|x{3,})(?![0-9a-z])", r"\?\?", r"\{\{.*?\}\}",
                r"\[[^\]\n]*fills[^\]\n]*\]")
TIME = re.compile(r"(\d{4}-\d\d-\d\d)T(\d\d:\d\d:\d\d)(?:Z|\+00:00)")


def placeholders(page):
    """the placeholders left in a page (visible text and comments), as found"""
    out = []
    for p in PLACEHOLDERS:
        out += [m.group(0)[:30] for m in re.finditer(p, page, re.I | re.S)]
    return out


def is_digit(c):
    """a character of a Unicode number category"""
    return unicodedata.category(c)[0] == "N"


def classify(page):
    """-> [(class, line)] for every line of the raw file, problems. Classes: fence, fenced, comment, row, heading,
    prose (the rules are in the description of this file)"""
    out, problems, fence, comment = [], [], None, False
    for i, l in enumerate(page.split("\n"), 1):
        s = l.lstrip()
        if fence is not None:
            t = s.rstrip()
            if len(t) >= fence[1] and set(t) == {fence[0]}:
                out.append(("fence", l))
                fence = None
            else:
                out.append(("fenced", l))
            continue
        if comment or s.startswith("<!--"):
            out.append(("comment", l))
            body = l if comment else s[4:]
            comment = True
            if "-->" in body:
                comment = False
                if body.split("-->", 1)[1].strip():
                    problems.append("line %d: text follows the end of a comment on its line" % i)
                body = body.split("-->", 1)[0]
            bad = [w for w, hit in (("'|'", "|" in body), ("a fence marker", "```" in body or "~~~" in body),
                                    ("a digit", any(is_digit(c) for c in body))) if hit]
            if bad:
                problems.append("line %d: a comment holds %s: %s" % (i, " and ".join(bad), l.strip()[:50]))
            continue
        if s.startswith("```") or s.startswith("~~~"):
            out.append(("fence", l))
            fence = (s[0], len(s) - len(s.lstrip(s[0])))
            continue
        out.append(("row" if s.startswith("|") else "heading" if s.startswith("#") else "prose", l))
        if "<!--" in l or "-->" in l:
            problems.append("line %d: a comment begins or ends inside a line of text: %s" % (i, l.strip()[:50]))
        if out[-1][0] != "row" and "|" in l:
            problems.append("line %d: a line of text holds '|' (markdown may read it as a row of a table): %s" % (i, l.strip()[:50]))
        elif out[-1][0] == "prose" and s and len(out) > 1 and out[-2][0] == "row":
            problems.append("line %d: text directly after a table row (markdown reads it as a further row): %s" % (i, l.strip()[:50]))
    if fence is not None:
        problems.append("a fenced block is not closed at the end of the file")
    if comment:
        problems.append("a comment is not closed at the end of the file")
    return out, problems


def split_page(page):
    """-> visible text, prose lines (headings too), table rows as they stand in the file, fenced blocks (lists of
    lines), all fences closed, problems of the classification"""
    cls, problems = classify(page)
    prose, rows, blocks, cur = [], [], [], None
    for c, l in cls:
        if c == "fence":
            if cur is None:
                cur = []
            else:
                blocks.append(cur)
                cur = None
        elif c == "fenced":
            cur.append(l.rstrip())
        elif c == "row":
            rows.append(l)
        elif c in ("prose", "heading"):
            prose.append(l)
    vis = "\n".join("" if c == "comment" else l for c, l in cls)
    return vis, prose, rows, blocks, cur is None, problems


def prose_text(prose_lines):
    """-> the prose as one line (list numerals and link targets removed), problems"""
    out, problems, last = [], [], 0
    for l in prose_lines:
        m = re.match(r"^\s*(\d+)\.\s", l)
        if m:
            n = int(m.group(1))
            if n not in (1, last + 1):
                problems.append("the list numeral %d follows %d" % (n, last))
            last = n
            l = l[m.end():]
        out.append(l)
    t = re.sub(r"\]\([^)\s]*\)", "]", " ".join(out))
    return " ".join(t.split()), problems


def canon(s):
    return s.replace(",", "") if re.fullmatch(r"\d{1,3}(?:,\d{3})+", s) else s


def same(tok, val, fmt=None):
    """is the word of the page the value?"""
    if re.fullmatch(r"[0-9a-f]{40}", val):
        return re.fullmatch(r"[0-9a-f]{9,40}", tok) is not None and val.startswith(tok)
    m = TIME.fullmatch(val)
    if m:
        d, t = m.groups()
        return tok == d if fmt == "date" else tok in (t, d + "T" + t + "Z", d + "T" + t + "+00:00")
    return fmt is None and canon(tok) == canon(val)


def git(*args):
    """-> (exit status, output) of git in the repository of this file; (None, '') when git cannot be run"""
    try:
        p = subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT, timeout=120, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return p.returncode, p.stdout.strip()


def tracked(path):
    """is PATH (from the repository root) a file that git tracks?"""
    return git("ls-files", "--error-unmatch", "--", path)[0] == 0


def unchanged(path, commit="HEAD"):
    """does the checked tree hold at PATH (a file or a directory, from the repository root) the files COMMIT holds
    there, the same names (as git's index lists them), each with the same content? Blob ids are compared (git
    ls-tree against git hash-object of the file). git diff is not used: it rewrites the index file when a file's
    time has changed, and nothing is written under the tree that is read (after B9, A1). A changed mode alone is
    not seen; a symbolic link counts as changed."""
    rc, t = git("ls-tree", "-r", "-z", commit, "--", path)
    if rc != 0 or not t:
        return False
    want = {}
    for rec in t.split("\0"):
        if rec:
            meta, name = rec.split("\t", 1)
            want[name] = meta.split()[2] if meta.split()[0] != "120000" else "a link"
    rc, idx = git("ls-files", "-z", "--", path)
    if rc != 0 or {x for x in idx.split("\0") if x} != set(want):
        return False
    names = sorted(want)
    for i in range(0, len(names), 200):
        part = names[i:i + 200]
        if not all(os.path.isfile(os.path.join(ROOT, n)) and not os.path.islink(os.path.join(ROOT, n)) for n in part):
            return False
        rc, h = git("hash-object", "--", *part)
        if rc != 0 or h.split() != [want[n] for n in part]:
            return False
    return True


def committed(path):
    """is PATH (a file or a directory, from the repository root) in the checked tree what the head commit holds: tracked,
    not changed, and with no file beside it that git does not track?"""
    return (tracked(path) and unchanged(path, "HEAD")
            and git("ls-files", "--others", "--exclude-standard", "--", path) == (0, ""))


def same_as_commit(path, commit):
    """is PATH (a file or a directory) in the checked tree what COMMIT holds? -> (yes, why not)"""
    if not re.fullmatch(r"[0-9a-f]{40}", commit or "") or git("cat-file", "-e", commit + "^{commit}")[0] != 0:
        return False, "the commit %s is not in this repository" % (commit or "(none)")[:12]
    if git("ls-tree", "-r", "--name-only", commit, "--", path)[1] == "":
        return False, "%s holds no %s" % (commit[:9], path)
    if not unchanged(path, commit):
        return False, "%s in the checked tree is NOT what %s holds" % (path, commit[:9])
    if git("ls-files", "--others", "--exclude-standard", "--", path) != (0, ""):
        return False, "%s holds a file that git does not track" % path
    return True, "%s in the checked tree is what %s holds" % (path, commit[:9])


def work_names(d):
    """the job names X of every path '/work/X/' in every file under the directory D (.gz files unpacked)
    -> {X: a file that holds it}"""
    import gzip
    import zlib
    out = {}
    for base, _dirs, files in os.walk(d):
        for f in sorted(files):
            p = os.path.join(base, f)
            try:
                with (gzip.open(p, "rb") if f.endswith(".gz") else open(p, "rb")) as h:
                    data = h.read()
            except (OSError, EOFError, zlib.error):
                continue
            for x in set(re.findall(rb"/work/([^/\s]+)/", data)):
                out.setdefault(x.decode("utf-8", "replace"), os.path.relpath(p, d))
    return out


def sha256_file(path):
    """sha256 of a file from the repository root, or None"""
    import hashlib
    try:
        with open(os.path.join(ROOT, path), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


class Bind:
    """a binding file: values, phrases, names, commands, and lines of other keywords for the checker"""

    def __init__(self, path, sources, given=None):
        """sources: SRC -> directory, or SRC -> {PATH: file}; given: values of the checker itself"""
        self.path, self.sources, self.given = path, dict(sources), dict(given or {})
        self.values, self.phrases, self.names, self.commands, self.other, self.errors = {}, [], [], [], [], []
        self.cache = {}
        try:
            with open(path, encoding="utf-8") as f:
                lines = [l.rstrip("\n") for l in f]
        except OSError as e:
            self.errors.append("no binding file: %s" % e)
            return
        ent = [(i, l.split(None, 1)) for i, l in enumerate(lines, 1) if l.strip() and not l.lstrip().startswith("#")]
        for i, t in ent:
            if t[0] == "name":
                for n in t[1].split() if len(t) > 1 else []:
                    if all(re.search(r"[A-Za-z_]\d+|\d+[A-Za-z_]", n[max(0, m.start() - 1):m.end() + 1]) for m in re.finditer(r"\d+", n)) \
                            and not re.fullmatch(r"[0-9A-F]{4}|0[xX][0-9A-Fa-f]+|[0-9a-f]{9,40}", n):
                        self.names.append(n)
                    else:
                        self.errors.append("line %d: %s is a number, not a name" % (i, n))
        for i, t in ent:
            rest = t[1] if len(t) > 1 else ""
            if t[0] == "value":
                m = re.fullmatch(r"(\S+)\s+=\s+(\S+)\s+(.*)", rest)
                if not m or m.group(1) in self.values or m.group(1) in self.given:
                    self.errors.append("line %d: not 'value NAME = SRC PATH :: REGEX' or 'value NAME = calc EXPR', or the name is given twice" % i)
                elif m.group(2) == "calc":
                    self.values[m.group(1)] = ("calc", m.group(3).strip())
                else:
                    pr = m.group(3).split(" :: ", 1)
                    if len(pr) != 2:
                        self.errors.append("line %d: no ' :: REGEX'" % i)
                    else:
                        self.values[m.group(1)] = (m.group(2), pr[0].strip(), pr[1].strip())
            elif t[0] == "phrase":
                self._phrase(i, " ".join(rest.split()))
            elif t[0] == "command":
                self.commands.append(rest.rstrip())
            elif t[0] != "name":
                self.other.append((t[0], rest))
        self.phrases.sort(key=lambda p: -len(p[0]))

    def _phrase(self, i, text):
        lit = SLOT.sub(" ", text)
        for n in sorted(self.names, key=len, reverse=True):
            lit = re.sub(r"(?<![0-9A-Za-z_])%s(?![0-9A-Za-z_])" % re.escape(n), " ", lit)
        slots = [(m.group(1), m.group(2)) for m in SLOT.finditer(text)]
        if re.search(r"\d", lit) or not re.search(r"[A-Za-z]{2}", lit) or not slots:
            self.errors.append("line %d: a phrase holds a slot, two letters in a row and no digit of its own: %s" % (i, text))
            return
        rx, pos = "", 0
        for k, m in enumerate(SLOT.finditer(text)):
            rx += re.escape(text[pos:m.start()]) + r"(?<![0-9A-Za-z_])(?P<s%d>%s)(?![0-9A-Za-z_])" % (k, WORD)
            pos = m.end()
        self.phrases.append((text, re.compile(rx + re.escape(text[pos:])), slots))

    def _read(self, src, path):
        if src == "file":
            if os.path.isabs(path) or ".." in path.split("/") or not committed(path):
                return None, "%s is not a file that git tracks in this repository, or it is changed and not committed" % path
            full = os.path.join(ROOT, path)
        elif src in self.sources:
            base = self.sources[src]
            full = base.get(path) if isinstance(base, dict) else (os.path.join(base, path) if base else None)
            if full is None:
                return None, "the checker was given no %s %s" % (src, path)
        else:
            return None, "unknown source %s" % src
        try:
            with open(full, encoding="utf-8", errors="replace") as f:
                return f.read(), "%s %s" % (src, path)
        except OSError:
            return None, "%s %s cannot be read" % (src, path)

    def value(self, name):
        """-> (value as text or None, where it is from or why there is none)"""
        if name in self.cache:
            return self.cache[name]
        self.cache[name] = (None, "the value %s is defined through itself" % name)
        self.cache[name] = r = self._value(name)
        return r

    def _value(self, name):
        if name in self.given:
            return (self.given[name], "given by the checker") if self.given[name] is not None else (None, "the checker has no %s" % name)
        if name not in self.values:
            return None, "no value named %s" % name
        d = self.values[name]
        if d[0] == "calc":
            return self._calc(d[1])
        text, where = self._read(d[0], d[1])
        if text is None:
            return None, where
        try:
            rx = re.compile(d[2], re.M)
        except re.error as e:
            return None, "bad pattern: %s" % e
        g = re.search(r"(?<!\\)\((?!\?)(.*?)(?<!\\)\)", d[2])
        if rx.groups != 1 or g is None or re.search(r"[0-9A-Za-z]", re.sub(r"\\.|\[[^\]]*\]|\{[\d,]*\}", "", g.group(1))):
            return None, "the pattern must have one group, without a literal letter or digit in it"
        ms = list(rx.finditer(text))
        if len(ms) != 1:
            return None, "the pattern matches %d times in %s (exactly once is a value)" % (len(ms), where)
        line = text[text.rfind("\n", 0, ms[0].start()) + 1:].split("\n", 1)[0]
        return ms[0].group(1), "%s: %s" % (where, line.strip()[:110])

    def _calc(self, expr):
        used = []

        def sub(m):
            if m.group(0) == "round":
                return "round"
            v, why = self.value(m.group(0))
            if v is None or not re.fullmatch(r"\d+", canon(v)):
                raise ValueError("%s: %s" % (m.group(0), why if v is None else "not a whole number: %s" % v))
            used.append("%s=%s" % (m.group(0), v))
            return canon(v)

        def ev(n):
            if isinstance(n, ast.Expression):
                return ev(n.body)
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
                return n.value
            if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv)):
                a, b = ev(n.left), ev(n.right)
                return {ast.Add: a + b, ast.Sub: a - b, ast.Mult: a * b}[type(n.op)] if not isinstance(n.op, (ast.Div, ast.FloorDiv)) \
                    else (a / b if isinstance(n.op, ast.Div) else a // b)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "round" and len(n.args) == 1 and not n.keywords:
                return round(ev(n.args[0]))
            raise ValueError("not allowed in calc: %s" % ast.dump(n)[:40])
        try:
            v = ev(ast.parse(re.sub(r"[A-Za-z][A-Za-z0-9_.]*", sub, expr), mode="eval"))
        except (ValueError, SyntaxError, ZeroDivisionError) as e:
            return None, "calc %s: %s" % (expr, e)
        if v != int(v):
            return None, "calc %s is not a whole number: %s" % (expr, v)
        return str(int(v)), "calc %s (%s)" % (expr, ", ".join(used))

    def check_commands(self, blocks):
        """the lines of the fenced blocks that are not, verbatim, a command of the binding file, or stand a second time"""
        ls = [l for b in blocks for l in b if l.strip()]
        return [l for i, l in enumerate(ls) if l not in self.commands or l in ls[:i]]

    def check_prose(self, prose_lines, held=()):
        """-> lines [(ok, text)], names bound and equal everywhere they are bound, count of bound words, count ok"""
        text, problems = prose_text(prose_lines)
        out = [(False, p) for p in problems + self.errors]
        cov = [False] * len(text)
        for h in held:
            h = " ".join(h.split())
            for m in re.finditer(re.escape(h), text) if h else []:
                cov[m.start():m.end()] = [True] * (m.end() - m.start())
        state, n, n_ok = {}, 0, 0
        for ptext, rx, slots in self.phrases:
            for m in rx.finditer(text):
                spans = [m.span("s%d" % k) for k in range(len(slots))]
                if any(any(cov[a:b]) for a, b in spans):
                    continue
                for (name, fmt), (a, b) in zip(slots, spans):
                    cov[a:b] = [True] * (b - a)
                    tok = text[a:b]
                    val, how = self.value(name)
                    ok = val is not None and same(tok, val, fmt)
                    n += 1
                    n_ok += ok
                    state[name] = state.get(name, True) and ok
                    out.append((ok, "%s %s %s (%s) in '%s'" % (tok, "=" if ok else "IS NOT", name, how if val is None or ok else "%s; %s" % (val, how), ptext[:60])))
        for nm in sorted(self.names, key=len, reverse=True):
            for m in re.finditer(r"(?<![0-9A-Za-z_])%s(?![0-9A-Za-z_])" % re.escape(nm), text):
                if not any(cov[m.start():m.end()]):
                    cov[m.start():m.end()] = [True] * (m.end() - m.start())
        for m in re.finditer(WORD, text):
            a, b = m.span()
            loose = [text[i] for i in range(a, b) if not cov[i]]
            if any(c.isdigit() for c in loose) or (len(loose) == b - a and re.fullmatch(r"[0-9A-F]{4}", m.group(0))):
                n += 1
                out.append((False, "%s is bound to nothing: '...%s...'" % (m.group(0), text[max(0, a - 30):b + 20])))
        for i, c in enumerate(text):
            if not c.isascii() and is_digit(c):
                n += 1
                out.append((False, "%s (U+%04X) is a digit that is not an ASCII digit and is bound to nothing: '...%s...'"
                            % (c, ord(c), text[max(0, i - 30):i + 20])))
        return out, {k for k, v in state.items() if v}, n, n_ok
