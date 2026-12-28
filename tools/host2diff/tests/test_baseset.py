"""W9-QD item 2 (QD1, owner ruling W7-313 item 2: QD1 (a), main's tightening): offline tests of
tools/host2diff/baseset.py, the pin of the expected two-host comparison result (host 1 vs host 3 on one chip, frame
mode). Written before baseset.py. Run: tools/hostguard/hostguard.sh python3 -I tools/host2diff/tests/test_baseset.py.
TEST_BASESET=<path> runs the same tests against another checker file. BASESET_DUMP=<dir> also writes every planted
variant there as <name>.txt (for the one-off run of the old count rule). Prints one line per test and
`TESTS pass=<n> fail=<m>`; exit 0 only if every test passes.

Contract of baseset.py (written here before it):
  check(text) -> (ok, problems, orient): text is the stdout of tools/host2diff/host2diff.py in frame mode.
    ok iff all of:
    - exactly one `H2DIFF SUMMARY` line, with verdict=LISTED, scenarios=20, green=13, red=0, diff_red=0,
      oracle_red=0, listed=10, timing=3 (bytes= is not pinned: BYTES lines are not differences, host2diff contract);
    - no H2DIFF-ITEM line;
    - the H2DIFF-LIST lines are exactly the 10 of docs/plans/w7-d8/VERDICTS.md section 1 (rows 1.1-1.10, as in
      section (2) of docs/plans/w7-d/raw/host3-diff-20261215093646.txt), as a multiset: rows 1.1-1.9 with their
      values (report-form differences: a changed value is another difference), row 1.10 by register only
      (s20_status_bits, check regs, `final RA 0x33`, any two different hex values: the latched cycle is a timing
      value, VERDICTS 1.10 (c));
    - the H2DIFF-TIMING lines are exactly the 3 of that section (s16 step 20, s17 steps 14 and 20; rule E3, check
      steps, data), values free;
    - one orientation for every value-pinned line: A = host 1 (full form) and B = host 3 (orient "ab"), or all
      swapped (orient "ba", e4 case 27 tp4-swapped).
    problems: one string per difference (missing or extra line, summary field, red item); orient "ab"/"ba"/None.
  CLI: baseset.py FILE -> "BASESET OK orient=<o> listed=10 timing=3 s20=[final RA 0x33]" (exit 0), or one
    "BASESET-PROBLEM <text>" line per problem and "BASESET DIFF problems=<n>" (exit 1); unreadable file or bad
    command line: "BASESET USAGE <text>" (exit 2).
"""
import importlib.util
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(TOOL, "..", ".."))
RAW = os.path.join(REPO, "docs", "plans", "w7-d", "raw", "host3-diff-20261215093646.txt")
CHK = os.environ.get("TEST_BASESET", os.path.join(TOOL, "baseset.py"))
DUMP = os.environ.get("BASESET_DUMP")
TESTS = []


def test(f):
    TESTS.append(f)
    return f


def _load():
    spec = importlib.util.spec_from_file_location("baseset_under_test", CHK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def section2():
    """the comparator lines of section (2) of the committed raw (after the rst_n placement fix): the base set"""
    with open(RAW, encoding="utf-8") as f:
        t = f.read()
    a = t.index("## (2) after the rst_n placement fix")
    b = t.index("## Notes on the findings of (2)")
    lines = [x for x in t[a:b].split("\n")[1:] if x.startswith("H2DIFF")]
    assert len(lines) >= 30, len(lines)
    return lines


BASE = section2()


def text(lines):
    return "\n".join(lines) + "\n"


def summary(lines, **kv):
    """lines with the SUMMARY fields replaced by kv"""
    out = []
    for x in lines:
        if x.startswith("H2DIFF SUMMARY "):
            for k, v in kv.items():
                x, n = re.subn(rf" {k}=\S+", f" {k}={v}", x)
                assert n == 1, (k, x)
        out.append(x)
    return out


def replace(lines, old, new, count=1):
    out, n = [], 0
    for x in lines:
        if old in x and n < count:
            x = x.replace(old, new)
            n += 1
        out.append(x)
    assert n == count, (old, n)
    return out


def drop(lines, sub):
    out = [x for x in lines if sub not in x]
    assert len(out) == len(lines) - 1, sub
    return out


S20 = "H2DIFF-LIST scenario=s20_status_bits check=regs final RA 0x33: A=0x1D5F B=0x1DAB"


def swap_ab(line):
    """swap the A= and B= values of a LIST or TIMING line (as host2diff prints a pair given in the other order)"""
    m = re.match(r"^(.*?: )A=(.*) B=(.*)$", line)
    assert m, line
    return f"{m.group(1)}A={m.group(3)} B={m.group(2)}"


def swapped(lines):
    return [swap_ab(x) if x.startswith(("H2DIFF-LIST ", "H2DIFF-TIMING ")) else x for x in lines]


# planted variants: name -> (lines, want ok)
def variants():
    v = {}
    v["base"] = (BASE, True)
    v["swapped"] = (swapped(BASE), True)
    v["s20-other-values"] = (replace(BASE, "A=0x1D5F B=0x1DAB", "A=0x1000 B=0x2000"), True)
    tl = [x for x in BASE if x.startswith("H2DIFF-TIMING ")][0]
    v["timing-other-values"] = (replace(BASE, tl, tl.replace("58368, 0, 3997", "58368, 0, 4001")), True)
    v["bytes-line"] = (BASE + ["H2DIFF-BYTES scenario=s07_ctrl_wreg_wcfg_wevt step=3 frames A=1 B=2"], True)
    # one more listed difference
    i = BASE.index(S20)
    v["extra-s20-reg"] = (summary(BASE[:i + 1] + [S20.replace("RA 0x33: A=0x1D5F B=0x1DAB", "RA 0x32: A=0x0000 B=0x0001")]
                                  + BASE[i + 1:], listed=11), False)
    v["extra-s20-reg-count-kept"] = (BASE[:i + 1] + [S20.replace("RA 0x33: A=0x1D5F B=0x1DAB", "RA 0x32: A=0x0000 B=0x0001")]
                                     + BASE[i + 1:], False)
    v["extra-s02-regs"] = (summary(BASE + ["H2DIFF-LIST scenario=s02_read_map check=regs final RA 0x40: A=0x0000 B=0x0008"],
                                   listed=11, green=12), False)
    v["dup-s20"] = (summary(BASE[:i + 1] + [S20] + BASE[i + 1:], listed=11), False)
    # one fewer
    v["no-s20"] = (summary(drop(BASE, S20), listed=9, green=14), False)
    v["no-s01"] = (summary(drop(BASE, "scenario=s01_status_busy check=steps"), listed=9, green=14), False)
    # a different register for s20, or the register in another scenario (counts unchanged)
    v["s20-ra32"] = (replace(BASE, "final RA 0x33:", "final RA 0x32:"), False)
    v["s20-ra34"] = (replace(BASE, "final RA 0x33:", "final RA 0x34:"), False)
    v["s20-check-steps"] = (replace(BASE, S20, "H2DIFF-LIST scenario=s20_status_bits check=steps step 3 (read) data: "
                                                "A={\"words\": [1]} B={\"words\": [2]}"), False)
    v["reg-in-s19"] = (replace(BASE, "scenario=s20_status_bits check=regs", "scenario=s19_ff_payload check=regs"), False)
    v["s20-equal-values"] = (replace(BASE, "A=0x1D5F B=0x1DAB", "A=0x1D5F B=0x1D5F"), False)
    # a report-form difference with another value
    v["s01-refused"] = (replace(BASE, 'result: A="short" B="accepted"', 'result: A="short" B="refused"'), False)
    v["s15-words"] = (replace(BASE, 'step 7 (frame) data: A=null B={"words": [0]}',
                              'step 7 (frame) data: A=null B={"words": [1]}'), False)
    v["mixed-orient"] = (replace(BASE, 'result: A="short" B="accepted"', 'result: A="accepted" B="short"'), False)
    # timing lines
    v["extra-timing"] = (summary(BASE + ["H2DIFF-TIMING scenario=s16_boot_capture rule=E3 check=steps step 21 "
                                         "(rdboot) data: A={\"words\": [1]} B={\"words\": [2]}"], timing=4), False)
    v["no-timing"] = (summary(drop(BASE, "rule=E3 check=steps step 14 (rdboot_tape)"), timing=2), False)
    v["timing-rule"] = (replace(BASE, "rule=E3 check=steps step 14 (rdboot_tape)", "rule=E4 check=steps step 14 (rdboot_tape)"),
                        False)
    v["timing-to-list"] = (summary(replace(BASE, "H2DIFF-TIMING scenario=s16_boot_capture rule=E3 check=steps",
                                           "H2DIFF-LIST scenario=s16_boot_capture check=steps"), listed=11, timing=2), False)
    # the summary and red items
    v["red-item"] = (summary(BASE + ["H2DIFF-ITEM scenario=s02_read_map check=response run A frame 3: S = 0xFF"],
                             red=1, diff_red=0, oracle_red=1, green=12, verdict="RED"), False)
    v["item-only"] = (BASE + ["H2DIFF-ITEM scenario=s02_read_map check=response run A frame 3: S = 0xFF"], False)
    v["no-summary"] = ([x for x in BASE if not x.startswith("H2DIFF SUMMARY")], False)
    v["two-summaries"] = (BASE + [[x for x in BASE if x.startswith("H2DIFF SUMMARY")][0]], False)
    v["scenario-dropped"] = (summary(BASE, scenarios=19, green=12), False)
    v["verdict-green"] = (summary(BASE, verdict="GREEN"), False)
    return v


VARIANTS = variants()


@test
def base_raw_has_the_verdict_rows():
    """guard on the input: the committed raw holds the 10 LIST lines and 3 TIMING lines of VERDICTS section 1"""
    assert sum(x.startswith("H2DIFF-LIST ") for x in BASE) == 10
    assert sum(x.startswith("H2DIFF-TIMING ") for x in BASE) == 3
    assert S20 in BASE
    assert [x for x in BASE if x.startswith("H2DIFF SUMMARY")] == [
        "H2DIFF SUMMARY scenarios=20 green=13 red=0 diff_red=0 oracle_red=0 listed=10 timing=3 bytes=0 verdict=LISTED"]


def _mk_test(name, lines, want):
    def t():
        m = _load()
        ok, problems, orient = m.check(text(lines))
        assert ok is want, f"{name}: want ok={want}, got ok={ok} problems={problems[:4]}"
        if want:
            assert problems == [], problems
            assert orient == ("ba" if name == "swapped" else "ab"), orient
        else:
            assert problems, "a red verdict names at least one problem"
    t.__name__ = f"variant_{name.replace('-', '_')}"
    t.__doc__ = f"planted variant {name}: want {'OK' if want else 'DIFF'}"
    return t


for _n, (_l, _w) in VARIANTS.items():
    test(_mk_test(_n, _l, _w))


@test
def problems_name_the_s20_register():
    """a different s20 register is reported as one line missing (RA 0x33) and one extra (RA 0x32)"""
    m = _load()
    ok, problems, _ = m.check(text(VARIANTS["s20-ra32"][0]))
    j = " | ".join(problems)
    assert not ok and "RA 0x33" in j and "RA 0x32" in j, problems


def cli(path):
    r = subprocess.run([sys.executable, "-I", CHK, path], capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout


@test
def cli_ok_on_the_committed_raw_section():
    """CLI exit 0 and the OK line on the base set"""
    p = os.path.join(os.environ.get("TEST_TMP", "/tmp"), f"baseset-cli-{os.getpid()}.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write(text(BASE))
    try:
        rc, out = cli(p)
    finally:
        os.remove(p)
    assert rc == 0, (rc, out)
    assert out.strip().split("\n")[-1] == "BASESET OK orient=ab listed=10 timing=3 s20=[final RA 0x33]", out


@test
def cli_diff_on_a_variant():
    """CLI exit 1, one BASESET-PROBLEM line per problem and the DIFF line"""
    p = os.path.join(os.environ.get("TEST_TMP", "/tmp"), f"baseset-cli-{os.getpid()}.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write(text(VARIANTS["s20-ra32"][0]))
    try:
        rc, out = cli(p)
    finally:
        os.remove(p)
    lines = out.strip().split("\n")
    assert rc == 1, (rc, out)
    assert lines[-1] == f"BASESET DIFF problems={len(lines) - 1}", out
    assert all(x.startswith("BASESET-PROBLEM ") for x in lines[:-1]) and len(lines) >= 3, out


@test
def cli_usage():
    """CLI exit 2 on a missing file and on a bad command line"""
    rc, out = cli("/nonexistent/baseset-input.txt")
    assert rc == 2 and out.startswith("BASESET USAGE "), (rc, out)
    r = subprocess.run([sys.executable, "-I", CHK], capture_output=True, text=True, timeout=60)
    assert r.returncode == 2 and r.stdout.startswith("BASESET USAGE "), (r.returncode, r.stdout)


@test
def judges_use_the_pin():
    """the places that judge the h1 vs host 3 base comparison call baseset.py: the BASE want of
    docs/plans/w7-d/e4/job.sh (control-base and cases 26-28, 36) and the host3 mode of docs/plans/w7-d/job.sh
    (before: counts only, listed=10 timing=3; host3 mode: any verdict)"""
    e4 = open(os.path.join(REPO, "docs", "plans", "w7-d", "e4", "job.sh"), encoding="utf-8").read()
    base = [x for x in e4.split("\n") if x.strip().startswith("BASE)")]
    assert len(base) == 1 and "tools/host2diff/baseset.py" in base[0], base
    assert '*" listed=10 timing=3 "*' not in base[0], base
    j = open(os.path.join(REPO, "docs", "plans", "w7-d", "job.sh"), encoding="utf-8").read()
    assert re.search(r"^\s*cmp_case host3 h1 host3 BASE ", j, re.M), "host3 mode does not want BASE"
    jb = [x for x in j.split("\n") if x.strip().startswith("BASE)")]
    assert len(jb) == 1 and "tools/host2diff/baseset.py" in jb[0], jb


def main():
    if DUMP:
        os.makedirs(DUMP, exist_ok=True)
        for n, (lines, want) in VARIANTS.items():
            with open(os.path.join(DUMP, f"{n}.txt"), "w", encoding="utf-8") as f:
                f.write(text(lines))
    ok = bad = 0
    for t in TESTS:
        try:
            t()
            ok += 1
            print(f"PASS {t.__name__}")
        except Exception as e:  # noqa: BLE001 - each test's failure is reported, then counted
            bad += 1
            print(f"FAIL {t.__name__}: {type(e).__name__}: {str(e)[:300]}")
    print(f"TESTS pass={ok} fail={bad}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
