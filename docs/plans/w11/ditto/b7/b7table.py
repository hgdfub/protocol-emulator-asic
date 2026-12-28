#!/usr/bin/env python3
"""b7table.py (W11-DITTO B7 stage 2): the table of expected against observed, from the row files that b7cmp.py
writes (one per run: two sessions, three ways of running).

  b7table.py --out TABLE.md [--page PAGE-TABLE.md] ROW.json...

One table per session: a line per field of EXPECT.txt, the expected value, per way what the run showed ('=' when it
is the expected value, the observed text marked DIFFERENT when it is not, '-' when that way of running cannot show
the field), and where the observed value is read from:
  shadow           the shadow's own report (the divergence latch, the divergence counter, the cycle the latch was
                   written in) or the core's state (core0's PC per cycle)
  tape or listing  restated from the passive tape or the program listing, alone or together with a value of the
                   first kind. The writer of the expectation had the same tape and the same program: such a line
                   shows that both sides read them alike; it is not an observation of the shadow
  not observable   no way of running shows the field
The kind is taken from what b7cmp.py recorded as the source of the observed value (the row's "how"); a source this
tool does not know is a refusal ('B7TABLE REFUSED why="..."', exit 2), and so is a field read from different kinds
of source in different ways of running.
One expectation (checker fix 1, 2026-12-22): the rows of one table were compared with one expectation file.
  - b7cmp.py records in each row file the sha256 of the EXPECT.txt it compared with ("expect_sha256"). Rows that carry
    different sha256 values, or some that carry one and some that carry none, are a refusal.
  - Whether the row files record it or not (the recorded runs of 2026-12-22 were written before they did), a field for
    which the rows of a session give different expected values is a refusal.
  - The table names the expectation in the line before its last:
    'B7TABLE expectation sha256=<sha256|not-recorded> rows_that_record_it=K of N; ...' and says how it stands to the file
    EXPECT.txt beside this tool: the same file (by sha256, or, when no row records one, every expected value of the
    rows is the value of that file), and the commit that last changed that file (git log; 'not known' outside a
    checkout, 'changed since in the working tree' if it differs from the committed file). If it is not that file:
    'B7TABLE wrong expectation: ...' and exit 1.
A row file that cannot be read as a row of b7cmp.py (cut, not JSON, a key missing) is a refusal that names the file.
A row file at odds with itself is a refusal too (checker fix 2): its "verdict" must be PASS exactly when none of its
fields is DIFFERENT, its "counts" must be the counts of its fields by status, and its fields must be the fields that
EXPECT.txt beside this tool holds for its session, each once (a row made from a cut expectation is refused).
A row that b7cmp.py made from an observation file without a key its way declares (the row's "missing_keys"; ruling Q3,
2026-12-23) is refused and the file named: such a run has no place in the table, whatever its fields say.
A run that is missing is named: 'B7TABLE wrong runs: missing <session> <way>' (one line each, before the last line).
Last line of the output 'B7TABLE runs=N pass=P fail=F fields_equal=E fields_different=D fields_not_observed=K
shadow_fields=.. shadow_equal=.. shadow_different=.. restated_fields=.. restated_equal=.. restated_different=..
never_observed_fields=..'; exit 0 iff every run is there once (six runs), none failed and the expectation is the
file beside this tool; 1 otherwise; 2 on a refusal.
--page: the short table of the public page: the fields of the first kind, with the value each run showed (bold when
it is not the expected value, a dash when that way of running cannot show it; the predicting PC and its cycle are
one observation and one row), and three lines that count the fields and the comparisons of each kind.
Nothing is written under the repository (after B9, A1, 2026-12-23): git is asked with GIT_OPTIONAL_LOCKS=0."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

WAYS = (("cyclesim", "offline replay (Cyclesim of the RTL)"), ("model", "reference model"), ("rtl", "on chip (RTL simulation)"))
SESSIONS = ("defect", "control")
KIND_TEXT = {"shadow": "shadow", "restated": "tape or listing", None: "not observable"}
PAIR = ("predicting_pc", "reference_cycle")        # one observation: core0's PC in the reference cycle
# the reading order of the page's table; a field of the first kind that is not named here follows, none is left out
PAGE_ORDER = ("latch", "latch_fields", "core", "vpin", "expected", "observed", "err", "code", "pc", "cycle",
              "latch_written_at_edge", "predicting_pc", "divergence_count")


class Refused(Exception):
    pass


def source(row):
    """where the observed value of a compared field is read from: 'shadow', 'restated', or None (not observed)"""
    if row["status"] == "not-observed":
        return None
    how = row["how"].replace(" is missing from the run's observations", "")
    if "tape." in how or "listing" in how:
        return "restated"
    if re.fullmatch(r"latch\.\w+|pc0\.c\d+|attn_first|divcnt|the nine latch fields", how):
        return "shadow"
    raise Refused("%s: the source of the observed value is not known to this tool: %s" % (row["field"], row["how"]))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--page")
    ap.add_argument("rows", nargs="+")
    a = ap.parse_args(argv)
    try:
        return table(a)
    except Refused as e:
        print('B7TABLE REFUSED why="%s"' % str(e).replace('"', "'"))
        return 2


def table(a):
    runs = {}
    for p in a.rows:
        try:
            with open(p) as f:
                r = json.load(f)
            key = (r["session"], r["way"])
            ok = isinstance(r["verdict"], str) and all(isinstance(x[k], str) for x in r["rows"] for k in ("field", "expected", "status", "how"))
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise Refused("%s cannot be read as a row file of b7cmp.py: %s" % (os.path.basename(p), str(e)[:80]))
        if not ok:
            raise Refused("%s is not a row file of b7cmp.py" % os.path.basename(p))
        if key in runs:
            raise Refused("two rows for %s %s" % key)
        if "missing_keys" in r:
            raise Refused("%s: the observation file of this run does not hold every key its way declares (WAYKEYS.txt): %s"
                          % (os.path.basename(p), str(r["missing_keys"])[:200]))
        st = [x["status"] for x in r["rows"]]
        cnt = {s: st.count(s) for s in ("equal", "DIFFERENT", "not-observed")}
        if (r["verdict"] == "PASS") != ("DIFFERENT" not in st) or r.get("counts") != cnt or sum(cnt.values()) != len(st):
            raise Refused("%s is at odds with itself: verdict %s, counts %s, its fields by status %s"
                          % (os.path.basename(p), r["verdict"], r.get("counts"), cnt))
        want = expect_fields(r["session"])
        got = [x["field"] for x in r["rows"]]
        if want is not None and sorted(got) != sorted(want):
            raise Refused("%s does not hold the fields of EXPECT.txt beside this tool for its session, each once: %s"
                          % (os.path.basename(p), ", ".join(sorted(set(got) ^ set(want)) or ["a field twice"])))
        runs[key] = r
    shas = {}
    for key, r in sorted(runs.items()):
        shas.setdefault(r.get("expect_sha256"), []).append("%s %s" % key)
    if len(shas) > 1 and None in shas:
        raise Refused("some rows record the sha256 of the expectation they were compared with (%s) and others do not (%s)"
                      % (", ".join(x for k, v in shas.items() if k for x in v), ", ".join(shas[None])))
    if len(shas) > 1:
        raise Refused("the rows were compared with different expectation files: %s"
                      % "; ".join("sha256 %s (%s)" % (k[:12], ", ".join(v)) for k, v in sorted(shas.items())))
    exp_of = {}
    for (ses, way), r in sorted(runs.items()):
        for x in r["rows"]:
            exp_of.setdefault(x["field"], {}).setdefault(x["expected"], []).append(way)
    for field, vals in exp_of.items():
        if len(vals) > 1:
            raise Refused("%s: the rows give different expected values: %s"
                          % (field, "; ".join("%s (%s)" % (v, ", ".join(w)) for v, w in sorted(vals.items()))))
    cell = {}        # (session, field, way) -> row of b7cmp
    order = {}       # session -> fields in the order of the first run that has them
    for (ses, way), r in runs.items():
        for x in r["rows"]:
            f = x["field"].split(".", 1)[1]
            cell[(ses, f, way)] = x
            if f not in order.setdefault(ses, []):
                order[ses].append(f)
    kind = {}        # (session, field) -> 'shadow' | 'restated' | None
    for ses in SESSIONS:
        for f in order.get(ses, []):
            ks = {source(cell[(ses, f, w)]) for w, _ in WAYS if (ses, f, w) in cell} - {None}
            if len(ks) > 1:
                raise Refused("%s.%s is read from different kinds of source in different ways of running" % (ses, f))
            kind[(ses, f)] = ks.pop() if ks else None
    n = {"equal": 0, "DIFFERENT": 0, "not-observed": 0}
    g = {k: {"equal": 0, "DIFFERENT": 0} for k in ("shadow", "restated")}
    extra_no = 0     # comparisons not observable in a way of running, of fields that another way shows
    out = []
    for ses in SESSIONS:
        if ses not in order:
            continue
        out.append("| %s: field | expected | %s | read from |" % (ses, " | ".join(t for w, t in WAYS)))
        out.append("|---|---|%s---|" % ("---|" * len(WAYS)))
        for f in order[ses]:
            cells, exp = [], None
            for w, _ in WAYS:
                row = cell.get((ses, f, w))
                if row is None:
                    cells.append("(no run)")
                    continue
                exp = row["expected"]
                n[row["status"]] += 1
                if row["status"] == "equal":
                    cells.append("=")
                elif row["status"] == "not-observed":
                    cells.append("-")
                    extra_no += kind[(ses, f)] is not None
                else:
                    cells.append("DIFFERENT: %s" % row["observed"])
                if row["status"] != "not-observed":
                    g[kind[(ses, f)]][row["status"]] += 1
            out.append("| %s | %s | %s | %s |" % (f, exp, " | ".join(cells), KIND_TEXT[kind[(ses, f)]]))
        out.append("")
    nk = {k: sum(1 for v in kind.values() if v == k) for k in ("shadow", "restated", None)}
    fail = sum(1 for r in runs.values() if r["verdict"] != "PASS")
    line = ("B7TABLE runs=%d pass=%d fail=%d fields_equal=%d fields_different=%d fields_not_observed=%d "
            "shadow_fields=%d shadow_equal=%d shadow_different=%d restated_fields=%d restated_equal=%d restated_different=%d "
            "never_observed_fields=%d"
            % (len(runs), len(runs) - fail, fail, n["equal"], n["DIFFERENT"], n["not-observed"],
               nk["shadow"], g["shadow"]["equal"], g["shadow"]["DIFFERENT"], nk["restated"], g["restated"]["equal"],
               g["restated"]["DIFFERENT"], nk[None]))
    with open(a.out, "w") as f:
        f.write("\n".join(out) + "\n" + line + "\n")
    if a.page:
        pg = ["| Session: field | Expected | Offline replay | Reference model | On chip |", "|---|---|---|---|---|"]
        for ses in SESSIONS:
            fs = [f for f in order.get(ses, []) if kind[(ses, f)] == "shadow" and f != PAIR[1]]
            for f in sorted(fs, key=lambda f: (PAGE_ORDER.index(f) if f in PAGE_ORDER else len(PAGE_ORDER), fs.index(f))):
                cells, exp = [], "?"
                for w, _ in WAYS:
                    row = cell.get((ses, f, w))
                    if row is None:
                        cells.append("(no run)" if (ses, w) not in runs else "–")
                        continue
                    exp = row["expected"]
                    if f == PAIR[0] and (ses, PAIR[1], w) in cell:
                        other = cell[(ses, PAIR[1], w)]
                        exp = "%s in %s" % (row["expected"], other["expected"])
                        if row["status"] == "not-observed":
                            cells.append(row["short"])
                        else:
                            bad = "DIFFERENT" in (row["status"], other["status"])
                            text = "%s in %s" % (row["short"], other["expected"])
                            cells.append("**%s**" % text if bad else text)
                        continue
                    cells.append("**%s**" % row["short"] if row["status"] == "DIFFERENT" else row["short"])
                label = "%s in %s" % PAIR if f == PAIR[0] and (ses, PAIR[1]) in kind else f
                pg.append("| %s: %s | %s | %s |" % (ses, label, exp, " | ".join(cells)))
        pg.append("")
        ns, nr = sum(g["shadow"].values()), sum(g["restated"].values())
        pg.append("Read from the shadow's own report or from the core's state (the rows above; the predicting PC and its cycle "
                  "are one observation): %d of the %d fields; %d comparisons in the six runs, %d equal, %d different."
                  % (nk["shadow"], len(kind), ns, g["shadow"]["equal"], g["shadow"]["DIFFERENT"]))
        pg.append("")
        pg.append("Restated from the passive tape or the program listing, which the writer of the expectation also had: %d "
                  "fields; %d comparisons, %d equal, %d different. They show that both sides read the tape and the program "
                  "alike; they are not observations of the shadow." % (nk["restated"], nr, g["restated"]["equal"], g["restated"]["DIFFERENT"]))
        pg.append("")
        pg.append("Not observable: %d fields in no way of running, and %d comparison%s more in one way of running (a dash above)."
                  % (nk[None], extra_no, "" if extra_no == 1 else "s"))
        with open(a.page, "w") as f:
            f.write("\n".join(pg) + "\n")
    for ses in SESSIONS:
        for w, _ in WAYS:
            if (ses, w) not in runs:
                print("B7TABLE wrong runs: missing %s %s" % (ses, w))
    exp_ok = expectation(shas, exp_of, len(runs))
    print(line)
    return 0 if len(runs) == len(WAYS) * len(SESSIONS) and fail == 0 and exp_ok else 1


def expect_fields(session):
    """the fields 'SESSION.FIELD' of EXPECT.txt beside this tool, or None when there is no such file"""
    try:
        with open(os.path.join(HERE, "EXPECT.txt"), encoding="utf-8", errors="replace") as f:
            return [m.group(1) for m in (re.match(r"^(%s\.[a-z0-9_]+) = " % re.escape(str(session)), l.strip()) for l in f) if m]
    except OSError:
        return None


def expectation(shas, exp_of, n_runs):
    """the line that names the expectation of the rows against EXPECT.txt beside this tool; -> is it that file"""
    path = os.path.join(HERE, "EXPECT.txt")
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        print("B7TABLE wrong expectation: no EXPECT.txt beside this tool to hold the rows to")
        return False
    here = hashlib.sha256(data).hexdigest()
    try:
        p = subprocess.run(["git", "log", "-1", "--format=%H", "--", "EXPECT.txt"], capture_output=True, text=True, cwd=HERE, timeout=60, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
        # the file against the head commit by blob id: git diff would rewrite the index file (after B9, A1)
        d = [subprocess.run(["git", *x], capture_output=True, text=True, cwd=HERE, timeout=60, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
             for x in (["rev-parse", "HEAD:./EXPECT.txt"], ["hash-object", "--", "EXPECT.txt"])]
        same = d[0].returncode == 0 and d[1].returncode == 0 and d[0].stdout.strip() == d[1].stdout.strip() != ""
        commit = p.stdout.strip() if p.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", p.stdout.strip()) else None
        commit = "commit not known (no git checkout here)" if commit is None else \
            "last changed in commit %s%s" % (commit, "" if same else ", changed since in the working tree")
    except (OSError, subprocess.SubprocessError):
        commit = "commit not known (no git here)"
    sha = next(iter(shas), None)
    k = sum(len(v) for s, v in shas.items() if s)
    if sha is not None:
        if sha != here:
            print("B7TABLE wrong expectation: the rows were compared with a file of sha256 %s, NOT the file EXPECT.txt beside this tool "
                  "(sha256 %s, %s)" % (sha, here, commit))
            return False
        print("B7TABLE expectation sha256=%s rows_that_record_it=%d of %d; EXPECT.txt beside this tool: the same file, %s" % (sha, k, n_runs, commit))
        return True
    want = {}
    for l in data.decode("utf-8", "replace").splitlines():
        m = re.match(r"^((?:defect|control)\.[a-z0-9_]+) = (.*)$", l.strip())
        if m:
            want[m.group(1)] = m.group(2).strip()
    bad = sorted(f for f, vals in exp_of.items() if list(vals) != [want.get(f)])
    if bad or not exp_of:
        print("B7TABLE wrong expectation: the rows record no sha256, and their expected values are NOT the file EXPECT.txt beside this "
              "tool (sha256 %s, %s) in: %s" % (here, commit, ", ".join(bad) or "(no rows)"))
        return False
    print("B7TABLE expectation sha256=not-recorded rows_that_record_it=0 of %d; the expected values of the rows are those of EXPECT.txt "
          "beside this tool (sha256 %s, %s)" % (n_runs, here, commit))
    return True


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
