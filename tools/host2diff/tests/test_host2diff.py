"""W7-D part 1 (role 乙): offline tests of the scenario list, host 1's report and the comparator, without a simulator
(tests/fakebench.py stands in for the chip). Run: tools/hostguard/hostguard.sh python3 -I
tools/host2diff/tests/test_host2diff.py. TEST_H2DIFF=<path> runs the same tests against another comparator file
(used to show they go red on a stub that never reports a difference). Prints one line per test and
`TESTS pass=<n> fail=<m>`; exit 0 only if every test passes."""
import copy
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import traceback
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(TOOL, "..", ".."))
MD = os.path.join(REPO, "docs", "plans", "w7-d", "SCENARIOS.md")
NSC = 21                    # scenarios in SCENARIOS.md (20 until W7-D part 5 added s21_boot_ops)
sys.path.insert(0, TOOL)
sys.path.insert(0, HERE)
import scen  # noqa: E402
import mkscen  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


H2 = _load("h2d_under_test", os.environ.get("TEST_H2DIFF", os.path.join(TOOL, "host2diff.py")))
import fakebench  # noqa: E402

TMP = tempfile.mkdtemp(prefix="h2dtest-", dir=os.environ.get("TEST_TMP"))
RUNS = {}


def fake(name, host):
    if name not in RUNS:
        d = os.path.join(TMP, "run-" + name)
        with redirect_stdout(io.StringIO()):
            fakebench.run(host, MD, d)
        RUNS[name] = d
    return RUNS[name]


def mut(name):
    d = os.path.join(TMP, "hm")
    if not os.path.isdir(os.path.join(d, name)):
        with redirect_stdout(io.StringIO()):
            assert _load("mkhostmut", os.path.join(TOOL, "mkhostmut.py")).main(["x", REPO, d, name]) == 0
    return os.path.join(d, name, "host1.py")


def compare(a, b, only=None):
    """-> (exit code, {scenario: [(check, detail)]})"""
    f = io.StringIO()
    argv = ["h2d", "--scenarios", MD, a, b] + (["--only", ",".join(only)] if only else [])
    with redirect_stdout(f):
        rc = H2.main(argv)
    items = {}
    for line in f.getvalue().splitlines():
        if line.startswith("H2DIFF-ITEM "):
            w = line.split(" ", 3)
            items.setdefault(w[1][len("scenario="):], []).append((w[2][len("check="):], w[3] if len(w) > 3 else ""))
    return rc, items, f.getvalue()


ORACLE = {"expect", "op-image", "response", "order", "issue", "idle", "tape"}


def diff_items(items):
    return {s: [it for it in v if it[0] not in ORACLE] for s, v in items.items() if any(it[0] not in ORACLE for it in v)}


def copy_run(src, name):
    d = os.path.join(TMP, name)
    if os.path.exists(d):
        shutil.rmtree(d)
    shutil.copytree(src, d)
    return d


def edit_json(d, fn):
    p = os.path.join(d, "run.json")
    rec = json.load(open(p))
    fn(rec)
    json.dump(rec, open(p, "w"))


def edit_probe(d, fn):
    p = os.path.join(d, "probe.txt")
    lines = open(p).read().splitlines()
    lines = fn(lines)
    open(p, "w").write("\n".join(lines) + "\n")


H1 = os.path.join(TOOL, "host1.py")
TESTS = []


def test(f):
    TESTS.append(f)
    return f


# ---------------------------------------------------------------- scenario list
@test
def scenarios_block_is_mkscen_output():
    text = open(MD).read()
    i, j = text.index(scen.BEGIN), text.index(scen.END)
    want = mkscen.block()
    assert text[i:j + len(scen.END)] == want, "SCENARIOS.md block differs from mkscen.py output"


@test
def scenarios_validate_and_cover():
    ss = scen.load(MD)
    assert len(ss) == NSC and len({s["id"] for s in ss}) == NSC
    kinds = {st["do"] for s in ss for st in s["steps"]}
    need = {"nop", "read", "rdboot", "rdboot_tape", "hifclr", "reccfg", "arm", "mark", "recclose", "wprog", "wcfg",
            "ctrl", "wevt", "wreg", "xfer", "frame", "load", "reset", "idle", "poll_busy", "poll_chain", "param"}
    assert need <= kinds, f"kinds not used: {sorted(need - kinds)}"
    for s in ss:
        assert s["spec"].startswith("A."), f"{s['id']}: spec {s['spec']!r}"
        assert any("isa:" in st.get("note", "") for st in s["steps"]), f"{s['id']}: no step note gives isa lines"


@test
def scen_rejects_bad_lists():
    base = scen.load(MD)
    bad = []
    a = copy.deepcopy(base); a[0]["steps"][0]["do"] = "warp"; bad.append(("unknown kind", a))
    a = copy.deepcopy(base); a[0]["steps"][1]["extra"] = 1; bad.append(("extra field", a))
    a = copy.deepcopy(base); a[1]["id"] = a[0]["id"]; bad.append(("duplicate id", a))
    a = copy.deepcopy(base); a[0]["steps"] = []; bad.append(("empty steps", a))
    for why, x in bad:
        try:
            scen.check(x)
        except scen.ScenarioError:
            continue
        raise AssertionError(f"scen.check accepted a list with {why}")
    try:
        scen.parse_text(scen.BEGIN + '\n```json\n[{"id": "a", "id": "b"}]\n```\n' + scen.END)
    except scen.ScenarioError:
        pass
    else:
        raise AssertionError("duplicate JSON key accepted")


# ---------------------------------------------------------------- host 1 on the stand-in
@test
def host1_report_form():
    d = fake("h1", H1)
    rec = json.load(open(os.path.join(d, "run.json")))
    ss = {s["id"]: s for s in scen.load(MD)}
    for r in rec["scenarios"]:
        assert r["status"] == "done", (r["id"], r["why"])
        p = H2.check_report(r["report"], ss[r["id"]])
        assert p is None, (r["id"], p)


@test
def copy_vs_host1_no_difference():
    rc, items, out = compare(fake("h1", H1), fake("copy", mut("host1copy")))
    assert not diff_items(items), f"differences between host 1 and its copy: {diff_items(items)}"
    assert f"scenarios={NSC}" in out


@test
def same_run_twice_no_difference():
    rc, items, _ = compare(fake("h1", H1), fake("h1", H1))
    assert not diff_items(items)


# the planted hosts the stand-in can show (its MISO answers are crude: CRC, MARK refusals need the real chip)
FAKE_RED = {
    "hm-ack-not-inverted": ("s01_status_busy", "steps"),
    "hm-push-word-late": ("s10_xfer_halted", "pad"),
    "hm-eff-from-request": ("s10_xfer_halted", "steps"),
    "hm-read-byte-order": ("s01_status_busy", "steps"),
    "hm-cs-kept-on-cut": ("s08_crc", "pad"),
    "hm-no-refusal": ("s04_refused_busy", "steps"),
    "hm-sample-early": ("s01_status_busy", "host-pad"),
    "hm-dspi-9": ("s01_status_busy", "pad"),
    "hm-lsb-first": ("s01_status_busy", "pad"),
    "hm-skip-postread": ("s09_hif_err_bits", "pad"),
    "start-empty": ("s01_status_busy", "report"),
    "start-half": ("s01_status_busy", "report"),
    "start-import-error": ("s01_status_busy", "status"),
    "start-raise": ("s01_status_busy", "status"),
}


def _planted(name):
    sc, check = FAKE_RED[name]
    rc, items, out = compare(fake("h1", H1), fake(name, mut(name)))
    assert rc == 1, f"{name}: exit {rc}"
    di = diff_items(items)
    assert di, f"{name}: no difference found"
    first = sorted(di)[0]
    assert first == sc and di[sc][0][0] == check, f"{name}: first difference {first}/{di[first][0]}, want {sc}/{check}"


def _mk(n):
    def t():
        _planted(n)
    t.__name__ = "planted_" + n.replace("-", "_")
    return t


for _n in FAKE_RED:
    test(_mk(_n))


# ---------------------------------------------------------------- completeness (shorter, empty, not started)
@test
def missing_run_dir_red():
    rc, items, _ = compare(fake("h1", H1), os.path.join(TMP, "nothing-here"))
    assert rc == 1 and all(v[0][0] == "run" for v in items.values()) and len(items) == NSC


@test
def incomplete_run_red():
    d = copy_run(fake("h1", H1), "incomplete")
    edit_json(d, lambda r: r.update(complete=False))
    rc, items, _ = compare(fake("h1", H1), d)
    assert rc == 1 and len(items) == NSC and items["s01_status_busy"][0][0] == "run"


@test
def scenario_missing_red():
    d = copy_run(fake("h1", H1), "short")
    edit_json(d, lambda r: r.update(scenarios=r["scenarios"][:-1]))
    rc, items, _ = compare(fake("h1", H1), d)
    assert rc == 1 and list(diff_items(items)) == ["s21_boot_ops"], diff_items(items)


@test
def empty_both_red():
    a = copy_run(fake("h1", H1), "emptyA")
    b = copy_run(fake("h1", H1), "emptyB")
    for d in (a, b):
        edit_json(d, lambda r: r.update(scenarios=[]))
    rc, items, _ = compare(a, b)
    assert rc == 1 and len(items) == NSC, "two equal empty runs must be red"


@test
def both_hosts_empty_reports_red():
    a = copy_run(fake("h1", H1), "emptyrepA")

    def blank(r):
        for s in r["scenarios"]:
            s["report"] = {"frames": [], "steps": []}
    edit_json(a, blank)
    rc, items, _ = compare(a, a)
    assert rc == 1 and all(any(c == "report" for c, _ in v) for v in items.values()) and len(items) == NSC


@test
def probe_missing_red():
    d = copy_run(fake("h1", H1), "noprobe")
    os.remove(os.path.join(d, "probe.txt"))
    rc, items, _ = compare(fake("h1", H1), d)
    assert rc == 1 and items["s05_busy_others"][0][0] == "run"


@test
def duplicate_key_red():
    d = copy_run(fake("h1", H1), "dupkey")
    p = os.path.join(d, "run.json")
    s = open(p).read()
    open(p, "w").write(s.replace('{"meta": {', '{"complete": true, "meta": {', 1) if s.startswith('{"meta"') else
                       s.replace("{", '{"complete": true, ', 1))
    rc, items, _ = compare(fake("h1", H1), d)
    assert rc == 1 and items["s01_status_busy"][0][0] == "run"


@test
def scenario_sha_mismatch_red():
    d = copy_run(fake("h1", H1), "sha")
    edit_json(d, lambda r: r["scenarios"][3].update(sha="0" * 64))
    rc, items, _ = compare(fake("h1", H1), d)
    assert list(diff_items(items)) == ["s04_refused_busy"] and items["s04_refused_busy"][0][0] == "run"


@test
def seed_mismatch_red():
    d = copy_run(fake("h1", H1), "seed")
    edit_json(d, lambda r: r["meta"].update(seed=2))
    rc, items, _ = compare(fake("h1", H1), d)
    assert len(diff_items(items)) == NSC


@test
def step_clocked_no_frame_red():
    d = copy_run(fake("h1", H1), "noframe")

    def drop(r):
        s = r["scenarios"][1]["report"]
        s["frames"] = [f for f in s["frames"] if f["step"] != 4]
    edit_json(d, drop)
    rc, items, _ = compare(d, d)
    assert items["s02_read_map"][0][0] == "report" and "clocked no frame" in items["s02_read_map"][0][1]


@test
def host_status_abort_red():
    d = copy_run(fake("h1", H1), "abort")
    edit_json(d, lambda r: r["scenarios"][2].update(status="abort", why="cycle budget"))
    rc, items, _ = compare(fake("h1", H1), d)
    assert list(diff_items(items)) == ["s03_illegal"] and items["s03_illegal"][0][0] == "status"


# ---------------------------------------------------------------- differences
@test
def one_op_data_bit_red():
    d = copy_run(fake("h1", H1), "opbit")

    def flip(lines):
        for i, l in enumerate(lines):
            if l.startswith("O "):
                w = l.split()
                w[4] = f"{int(w[4], 16) ^ 1:04x}"
                lines[i] = " ".join(w)
                return lines
        raise AssertionError("no O line")
    edit_probe(d, flip)
    rc, items, _ = compare(fake("h1", H1), d)
    di = diff_items(items)
    assert len(di) == 1 and di[list(di)[0]][0][0] == "ops", di
    assert any(c == "op-image" for c, _ in items[list(di)[0]]), "the oracle must also see a wrong OP data word"


@test
def one_op_cycle_red():
    d = copy_run(fake("h1", H1), "opcyc")

    def shift(lines):
        for i, l in enumerate(lines):
            if l.startswith("O "):
                w = l.split()
                w[1] = str(int(w[1]) + 1)
                lines[i] = " ".join(w)
                return lines
    edit_probe(d, shift)
    rc, items, _ = compare(fake("h1", H1), d)
    di = diff_items(items)
    assert len(di) == 1 and di[list(di)[0]][0][0] == "ops"


@test
def one_extra_op_red():
    d = copy_run(fake("h1", H1), "opextra")

    def add(lines):
        for i, l in enumerate(lines):
            if l.startswith("O "):
                lines.insert(i + 1, l)
                return lines
    edit_probe(d, add)
    rc, items, _ = compare(d, d)
    assert any(c == "op-image" for v in items.values() for c, _ in v) or any(
        c == "order" for v in items.values() for c, _ in v), "a duplicated OP must break the A.8 image or order"


@test
def one_miso_bit_red():
    d = copy_run(fake("h1", H1), "misobit")

    def flip(lines):
        n = 0
        for i, l in enumerate(lines):
            if l.startswith("B "):
                n += 1
                if n == 40:
                    w = l.split()
                    w[3] = "1" if w[3] == "0" else "0"
                    lines[i] = " ".join(w)
                    return lines
    edit_probe(d, flip)
    rc, items, _ = compare(fake("h1", H1), d)
    di = diff_items(items)
    assert list(di) == ["s01_status_busy"] and di["s01_status_busy"][0][0] == "pad", di
    assert any(c == "host-pad" for c, _ in di["s01_status_busy"]), "the host did not sample what the pads show"


def set_reg(d, k, ra, value):
    """one final register changed the way a chip would change it: dump.regs, dump.miso and the MISO bits of the final
    READ's pad frame (W7-D part 5: the comparator checks that the three agree, blind case tp-dump)"""
    rec = json.load(open(os.path.join(d, "run.json")))
    w = rec["scenarios"][k]
    w["dump"]["regs"][ra] = value
    m = bytearray.fromhex(w["dump"]["miso"])
    m[3 + 2 * ra], m[4 + 2 * ra] = value >> 8, value & 0xFF
    w["dump"]["miso"] = m.hex()
    json.dump(rec, open(os.path.join(d, "run.json"), "w"))
    bits = "".join(f"{v:08b}" for v in m)

    def fix(lines):
        out, j, on = [], None, False
        for l in lines:
            x = l.split()
            if x and x[0] == "F" and w["host_end_cyc"] <= int(x[1]) <= w["end_cyc"] and j is None:
                j, on = 0, True
            elif x and x[0] == "R" and on:
                on = False
            elif x and x[0] == "B" and on:
                x[3] = bits[j]
                j += 1
                l = " ".join(x)
            out.append(l)
        return out
    edit_probe(d, fix)


@test
def one_reg_red():
    """W7-D part 5: the fixture now changes the register consistently (set_reg); the pads of the final READ then
    differ too, so `pad` comes first; the regs item is the same as before"""
    d = copy_run(fake("h1", H1), "reg")
    set_reg(d, 5, 0x41, 0x1234)
    rc, items, _ = compare(fake("h1", H1), d)
    di = diff_items(items)
    assert list(di) == ["s06_prog_refused"] and ("regs", "final RA 0x41: A=0xFFFF B=0x1234") in di["s06_prog_refused"]
    assert [c for c, _ in di["s06_prog_refused"]] == ["pad", "regs"] and "dump" not in checks(items), items


@test
def one_step_data_red():
    d = copy_run(fake("h1", H1), "stepdata")
    edit_json(d, lambda r: r["scenarios"][1]["report"]["steps"][2].update(data=[1, 2]))
    rc, items, _ = compare(fake("h1", H1), d)
    di = diff_items(items)
    assert list(di) == ["s02_read_map"] and di["s02_read_map"][0][0] == "steps"


@test
def usage_errors_exit_2():
    with redirect_stdout(io.StringIO()):
        assert H2.main(["h2d", fake("h1", H1)]) == 2
        assert H2.main(["h2d", "--scenarios", os.path.join(TMP, "none.md"), "a", "b"]) == 2
        assert H2.main(["h2d", "--scenarios", MD, "a", "b", "--only", "s99"]) == 2


# ---------------------------------------------------------------- oracle images (A.3.2, A.6, A.8)
@test
def oracle_images():
    e = H2.expected_ops
    assert e([0x11, 0x05, 0x12, 0x34, 0xAB, 0xCD], 48, [0x80, 0xEE, 0x5A, 0x5A, 0x5A, 0x5A], 128) == \
        [(0, 0x105, 0x1234), (0, 0x106, 0xABCD)]
    assert e([0x11, 0x7F, 0x12, 0x34, 0xAB, 0xCD], 48, [0x80, 0xEE, 0x5A, 0x5A, 0x5A, 0x5A], 128) == \
        [(0, 0x17F, 0x1234), (0, 0x100, 0xABCD)]                  # PC wraps mod PROG_DEPTH
    assert e([0x11, 0x05, 0x12, 0x34, 0xAB], 40, [0x80, 0xEE, 0x5A, 0x5A, 0x5A], 128) == [(0, 0x105, 0x1234)]
    assert e([0x11, 0x05, 0x12, 0x34], 32, [0xC0, 0x00, 0x00, 0x00], 128) == []             # refused
    assert e([0x11, 0x80, 0x12, 0x34], 32, [0x80, 0xEE, 0xFF, 0xFF], 128) == []             # PC illegal
    # XFER tt=1 rr=1, N = 2 rx 2 tx, CNT rx_avail 1 tx_free 8: pop 0, push 0, push 1
    assert e([0x94, 0x22, 0x11, 0x11, 0x22, 0x22], 48, [0x80, 0x18, 0xAB, 0xCD, 0, 0], 128) == \
        [(4, 0x100, 0), (3, 0x100, 0x1111), (3, 0x100, 0x2222)]
    assert e([0x94, 0x22, 0x11, 0x11, 0x22], 40, [0x80, 0x88, 0, 0, 0], 128) == \
        [(4, 0x100, 0), (3, 0x100, 0x1111), (4, 0x100, 0)]       # word 1 launched (popped), not complete (no push)
    assert e([0x40, 0x03, 0x00, 0x00], 32, [0x80, 0xBF, 0x5A, 0x5A], 128) == [(5, 0, 0x0003)]
    assert e([0x40, 0x00, 0x00, 0x00], 32, [0x80, 0xBF, 0x5A, 0xFF], 128) == []
    assert e([0x52, 0x03, 0xBE, 0xEF, 0x00], 40, [0x80, 0xAD, 0x5A, 0x5A, 0x5A], 128) == [(6, 0x203, 0xBEEF)]
    assert e([0x31, 0x01, 0x00], 24, [0x80, 0xCE, 0x5A], 128) == [(2, 0x101, 0)]
    assert e([0x02, 0x00, 0x00], 24, [0x80, 0xFD, 0x5A], 128) == []


@test
def oracle_responses():
    r = H2.response_problem
    assert r([0x01, 0x00], [0x80, 0xFE], 128) is None
    assert r([0x01, 0x00], [0x7F, 0xFE], 128) is not None                 # S bit 7
    assert r([0x09, 0x00], [0x80, 0xFF], 128) is None                     # illegal C
    assert r([0x09, 0x00], [0x80, 0x5A], 128) is not None
    assert r([0x09, 0x00, 0x00], [0x80, 0xFF, 0x00], 128) is not None     # FF must continue
    assert r([0x11, 0x00, 0x12, 0x34], [0xC0, 0x00, 0x00, 0x00], 128) is None      # refused
    assert r([0x11, 0x00, 0x12, 0x34], [0xC0, 0x00, 0x5A, 0x00], 128) is not None
    assert r([0x05, 0x10, 0x00, 0x00, 0x00, 0x00], [0x80, 0xFA, 0x5A, 0x5A, 0xFF, 0xFF], 128) is None
    assert r([0x05, 0x10, 0x00, 0x00, 0x00, 0x00], [0x80, 0xFA, 0x5A, 0x5A, 0x5A, 0x5A], 128) is not None
    assert r([0x94, 0x11, 0, 0], [0x80, 0x18, 0xAB, 0xCD], 128) is None
    assert r([0x94, 0x11, 0, 0], [0x80, 0x08, 0xAB, 0xCD], 128) is not None       # word beyond eff_rx not 0
    assert r([0x9C, 0x10, 0, 0], [0x80, 0x10, 0, 0], 128) is not None              # rr = 3 with rx_avail
    assert r([0x94, 0x11, 0, 0], [0x80, 0x19, 0, 0], 128) is not None              # nibble 9
    assert r([0x02, 0x00, 0x00, 0, 0], [0x80, 0xFD, 0x5A, 0xFF, 0xFF], 128) is None  # FF as READ data
    assert r([0xC0, 0x00, 0x00], [0x80, 0xFF, 0xFF], 256) is None     # 0xC0 is not 10ttrr00: illegal C (smoke run 1)
    assert H2.header_len(0xC0) is None and H2.header_len(0x80) == 2 and H2.header_len(0xBC) is None


@test
def oracle_match():
    m = H2.match
    assert m(None, 5) and m(5, 5) and not m(5, 6) and not m(5, True)
    assert m({"mask": 0x0F, "value": 3}, 0x13) and not m({"mask": 0x0F, "value": 3}, 0x14)
    assert m([1, None], [1, 9]) and not m([1, None], [1]) and not m([1], [1, 2])
    assert m({"a": 1, "b": None}, {"a": 1, "b": 2}) and not m({"a": 1}, {"a": 1, "b": 2})


@test
def oracle_order_pop_after_push():
    d = copy_run(fake("h1", H1), "order")
    # one XFER frame whose push is followed 5 cycles later by a pop (A.6.8 wants 4)
    edit_probe(d, lambda lines: lines)
    rec = json.load(open(os.path.join(d, "run.json")))
    sc = scen.load(MD)[0]
    X = {"rep": None, "regs": [0] * 0x46, "pre": [], "hend": 0,
         "frames": [{"f": 0, "r": 100, "mosi": "".join(f"{v:08b}" for v in [0x94, 0x22, 0x11, 0x11, 0x22, 0x22]),
                     "miso": "".join(f"{v:08b}" for v in [0x80, 0x28, 0, 1, 0, 2]),
                     "ops": [(10, "4", "100", "0000"), (20, "3", "100", "1111"), (25, "4", "100", "0000"),
                             (30, "3", "100", "2222")]}]}
    X["regs"][0x3A] = 0x2078
    S = H2.Scen(sc)
    H2.oracle(S, "A", sc, X)
    assert any(c == "order" and "5 cycles" in dd for c, dd in S.items), S.items
    X["frames"][0]["ops"][2] = (24, "4", "100", "0000")
    S = H2.Scen(sc)
    H2.oracle(S, "A", sc, X)
    assert not any(c in ("order", "op-image") for c, _ in S.items), S.items
    assert rec["complete"]


# ================================================================ W7-D part 5 (role 乙, docs/plans/w7-d/DISPATCH-5.md)
# Each test below was red on the comparator of 31596f350 (the run records: docs/plans/w7-d/local-runs.txt).
MDMIN = os.path.join(REPO, "docs", "plans", "w7-d", "min", "SCENARIOS-min.md")


def compare_x(a, b, extra, only=None):
    """compare() with extra command-line arguments (--mode, --identity, --scenarios-min); the H2DIFF-LIST lines
    are returned in items under the check name prefixed with 'LIST:'"""
    f = io.StringIO()
    argv = ["h2d", "--scenarios", MD, a, b] + list(extra) + (["--only", ",".join(only)] if only else [])
    with redirect_stdout(f):
        rc = H2.main(argv)
    items = {}
    for line in f.getvalue().splitlines():
        if line.startswith("H2DIFF-ITEM ") or line.startswith("H2DIFF-LIST ") or line.startswith("H2DIFF-BYTES "):
            w = line.split(" ", 3)
            c = w[2][len("check="):] if w[2].startswith("check=") else "BYTES"
            items.setdefault(w[1][len("scenario="):], []).append(
                (("LIST:" + c) if line.startswith("H2DIFF-LIST") else c, w[3] if len(w) > 3 else ""))
    # H2DIFF-BYTES lines come out as check "BYTES"
    return rc, items, f.getvalue()


MINHOST = """# a host of the HOST-API-min form for the offline tests: every step that is not reset/wait clocks one NOP frame
# (W7-D part 11: except `frame` steps, which clock the scenario's bits: the comparator now checks them, item 6)
D = 8
def frame_bits(link, out, n, step):
    bits = [(out[r // 8] >> (7 - r % 8)) & 1 for r in range(8 * len(out))][:n]
    got = []
    m = bits[0]
    for _ in range(8):
        link.tick(0, 0, m)
    for r in range(len(bits)):
        got.append(link.tick(0, 1, m))
        for _ in range(3):
            link.tick(0, 1, m)
        if r + 1 < len(bits):
            m = bits[r + 1]
        for _ in range(4):
            link.tick(0, 0, m)
    for _ in range(8):
        link.tick(1, 0, m)
    k = len(bits) - len(bits) % 8
    mo, mi = "".join(map(str, bits)), "".join(map(str, got))
    return {"step": step, "mosi": bytes(int(mo[j:j + 8], 2) for j in range(0, k, 8)).hex(), "mosi_tail": mo[k:],
            "miso": bytes(int(mi[j:j + 8], 2) for j in range(0, k, 8)).hex(), "miso_tail": mi[k:]}

def frame(link, out):
    bits = [(out[r // 8] >> (7 - r % 8)) & 1 for r in range(8 * len(out))]
    got = []
    m = bits[0]
    link.tick(0, 0, m)
    for _ in range(7):
        link.tick(0, 0, m)
    for r, b in enumerate(bits):
        got.append(link.tick(0, 1, m))
        for _ in range(3):
            link.tick(0, 1, m)
        if r + 1 < len(bits):
            m = bits[r + 1]
        for _ in range(4):
            link.tick(0, 0, m)
    for _ in range(8):
        link.tick(1, 0, m)
    n = len(got) - len(got) % 8
    return bytes(int("".join(map(str, got[j:j + 8])), 2) for j in range(0, n, 8)).hex()

def run(scenario, link):
    frames, steps = [], []
    for i, st in enumerate(scenario["steps"]):
        if st["do"] == "reset":
            link.reset()
            res = "done"
        elif st["do"] == "wait":
            for _ in range(st["cycles"]):
                link.tick(1, 0, 0)
            res = "done"
        elif st["do"] == "frame":
            b = bytes.fromhex(st["mosi"])
            frames.append(frame_bits(link, b, st.get("cut", 8 * len(b)), i))
            res = "other"
        else:
            mi = frame(link, bytes([1, 0]))
            frames.append({"step": i, "mosi": "0100", "mosi_tail": "", "miso": mi, "miso_tail": ""})
            res = "other"
        steps.append({"step": i, "do": st["do"], "result": res, "pos": None, "data": None, "why": "test host"})
    return {"frames": frames, "steps": steps}
"""


def minhost():
    d = os.path.join(TMP, "minhost")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "host3.py")
    if not os.path.exists(p):
        open(p, "w").write(MINHOST)
    return p


def fake_min():
    if "min" not in RUNS:
        d = os.path.join(TMP, "run-min")
        with redirect_stdout(io.StringIO()):
            fakebench.run(minhost(), MDMIN, d)
        RUNS["min"] = d
    return RUNS["min"]


def checks(items):
    return {c for v in items.values() for c, _ in v}


def other_host():
    """host 1 with one comment line added: the same behaviour, another file (sha)"""
    d = os.path.join(TMP, "hm", "host1other")
    if not os.path.isdir(d):
        shutil.copytree(os.path.dirname(mut("host1copy")), d)
        with open(os.path.join(d, "host1.py"), "a") as f:
            f.write("# W7-D part 5 identity test: same code, another file\n")
    return os.path.join(d, "host1.py")


# ---- A.1 (review F1): identity of the two runs in the host2 mode
@test
def identity_same_run_twice_red():
    rc, items, _ = compare_x(fake("h1", H1), fake("h1", H1), ["--identity", H1])
    assert rc == 1 and len(items) == NSC and all(v[0][0] == "run" for v in items.values()), items
    assert any("host_files" in d for v in items.values() for _, d in v)


@test
def identity_copy_is_not_a_second_host_red():
    rc, items, _ = compare_x(fake("h1", H1), fake("copy", mut("host1copy")), ["--identity", mut("host1copy")])
    assert rc == 1 and any("host_files" in d for v in items.values() for _, d in v), items


@test
def identity_other_host_green():
    o = other_host()
    rc, items, out = compare_x(fake("h1", H1), fake("other", o), ["--identity", o])
    assert not diff_items(items) and "run" not in checks(items), (items, out[-300:])


@test
def identity_chip_differs_red():
    o = other_host()
    d = copy_run(fake("other", o), "otherchip")
    edit_json(d, lambda r: r["meta"].update(chip_sha256="0" * 64))
    rc, items, _ = compare_x(fake("h1", H1), d, ["--identity", o])
    assert rc == 1 and any(c == "run" and "chip" in dd for v in items.values() for c, dd in v), items


@test
def identity_wrong_sha_red():
    o = other_host()
    p = os.path.join(TMP, "notthehost.py")
    shutil.copy(o, p)
    with open(p, "a") as f:
        f.write("# changed after the run\n")
    rc, items, _ = compare_x(fake("h1", H1), fake("other", o), ["--identity", p])
    assert rc == 1 and all(v[0][0] == "run" for v in items.values()), items


@test
def identity_not_required_without_flag():
    rc, items, _ = compare(fake("h1", H1), fake("h1", H1))
    assert "run" not in checks(items), items


# ---- A.5 (blind case tp-dump): dump.miso decoded must equal dump.regs
@test
def dump_miso_not_regs_red():
    d = copy_run(fake("h1", H1), "dumpmiso")

    def zero(r):
        m = r["scenarios"][4]["dump"]["miso"]
        r["scenarios"][4]["dump"]["miso"] = "00" * (len(m) // 2)
    edit_json(d, zero)
    rc, items, _ = compare(fake("h1", H1), d)
    assert rc == 1 and list(diff_items(items)) == ["s05_busy_others"], items
    assert items["s05_busy_others"][0][0] == "dump", items["s05_busy_others"]


@test
def dump_regs_not_miso_red_at_dump():
    d = copy_run(fake("h1", H1), "dumpregs")
    edit_json(d, lambda r: r["scenarios"][2]["dump"]["regs"].__setitem__(0x3A, 0x1111))
    rc, items, _ = compare(d, d)
    assert rc == 1 and items["s03_illegal"][0][0] == "dump", items


# ---- A.6 (blind case hg-float-s): a non-integer s or data word is a malformed report
@test
def float_s_red_at_report():
    d = copy_run(fake("h1", H1), "floats")

    def fl(r):
        for st in r["scenarios"][0]["report"]["steps"]:
            if isinstance(st["s"], int):
                st["s"] = float(st["s"])
    edit_json(d, fl)
    rc, items, _ = compare(fake("h1", H1), d)
    assert rc == 1 and list(diff_items(items)) == ["s01_status_busy"], items
    assert items["s01_status_busy"][0][0] == "report", items["s01_status_busy"]


@test
def float_data_word_red_at_report():
    d = copy_run(fake("h1", H1), "floatdata")

    def fl(r):
        for st in r["scenarios"][1]["report"]["steps"]:
            if isinstance(st["data"], list) and st["data"]:
                st["data"][0] = float(st["data"][0])
                return
    edit_json(d, fl)
    rc, items, _ = compare(d, d)
    assert items["s02_read_map"][0][0] == "report", items


@test
def bool_or_float_step_index_red():
    d = copy_run(fake("h1", H1), "floatstep")
    edit_json(d, lambda r: r["scenarios"][1]["report"]["steps"][3].update(step=3.0))
    rc, items, _ = compare(d, d)
    assert items["s02_read_map"][0][0] == "report", items


# ---- A.2 (review F2): issue cycles against the pad SCK edge of the action bit (A.8 "Issue cycles"; isa 10.8.1)
def _bits(bs):
    return "".join(f"{v:08b}" for v in bs)


def pframe(f0, mosi, miso, ops, nbits=None):
    """a pad frame of the comparator's form: CS_n fall at f0, SCK rising edge r at f0 + 8 + 8r (the HOST-API
    schedule), OPs given as (cycle, type, addr, data) strings"""
    nb = 8 * len(mosi) if nbits is None else nbits
    return {"f": f0, "r": f0 + 8 * nb + 4, "mosi": _bits(mosi)[:nb], "miso": _bits(miso)[:nb],
            "edges": [f0 + 8 + 8 * r for r in range(nb)], "ops": [(c, t, a, d) for c, t, a, d in ops]}


def run_oracle(frames, regs=None):
    sc = scen.load(MD)[0]
    X = {"rep": None, "regs": regs or [0] * 0x46, "pre": [], "hend": 0, "frames": frames, "form": "full",
         "W": {"rst": [(0, "1")], "miso": [(f["r"], "0") for f in frames], "k": [], "has_m": True,
               "miso_before": (-1, "0")}}
    if regs is None:
        X["regs"][0x3A] = 0x2088
    S = H2.Scen(sc)
    H2.oracle(S, "A", sc, X)
    return S.items


def _wprog_frame(f0, late=0):
    # WPROG core 1 pc 5, two words: OPs at the detection of bits 31 and 47 (A.6.3; isa:10586, A.8 issue cycles)
    e = lambda r: f0 + 8 + 8 * r  # noqa: E731
    return pframe(f0, [0x11, 0x05, 0x12, 0x34, 0xAB, 0xCD], [0x80, 0xEE, 0x5A, 0x5A, 0x5A, 0x5A],
                  [(e(31) + 2 + late, "0", "105", "1234"), (e(47) + 2 + late, "0", "106", "abcd")])


def _ctrl_frame(f0, late=0):
    e = lambda r: f0 + 8 + 8 * r  # noqa: E731
    return pframe(f0, [0x31, 0x01, 0x00], [0x80, 0xCE, 0x5A], [(e(15) + 2 + late, "2", "101", "0000")])


def _xfer_frame(f0, pop_late=0, push_late=0):
    # XFER tt = rr = 1, N = 0x22, CNT 0x28: pop 0 at launch of word 0 (bit 15) + 4, push 0 at bit 31, pop 1 at
    # launch of word 1 (bit 31) + 4, push 1 at bit 47 (A.6.8 ordering, isa:10410-10411)
    e = lambda r: f0 + 8 + 8 * r  # noqa: E731
    return pframe(f0, [0x94, 0x22, 0x11, 0x11, 0x22, 0x22], [0x80, 0x28, 0x00, 0x01, 0x00, 0x02],
                  [(e(15) + 6 + pop_late, "4", "100", "0000"), (e(31) + 2 + push_late, "3", "100", "1111"),
                   (e(31) + 6 + pop_late, "4", "100", "0000"), (e(47) + 2 + push_late, "3", "100", "2222")])


@test
def issue_on_time_green():
    it = run_oracle([_wprog_frame(100), _ctrl_frame(1000), _xfer_frame(2000)])
    assert not [i for i in it if i[0] in ("issue", "op-image", "order")], it


@test
def issue_all_ops_one_late_red():
    """the review's E4 case: every OP one cycle later (Op_registered class, hw/README 23.6) with pops still 4 cycles
    after their push"""
    it = run_oracle([_wprog_frame(100, 1), _ctrl_frame(1000, 1), _xfer_frame(2000, 1, 1)])
    assert any(c == "issue" for c, _ in it), it
    assert not any(c == "order" for c, _ in it), it


@test
def issue_one_op_late_red():
    it = run_oracle([_wprog_frame(100), _ctrl_frame(1000, 1), _xfer_frame(2000)])
    assert any(c == "issue" for c, _ in it), it


@test
def issue_pops_late_red():
    it = run_oracle([_xfer_frame(2000, pop_late=1)])
    assert any(c == "issue" for c, _ in it), it


@test
def issue_fakebench_green():
    rc, items, out = compare(fake("h1", H1), fake("copy", mut("host1copy")))
    assert "issue" not in checks(items), [i for v in items.values() for i in v if i[0] == "issue"][:3]


@test
def issue_shift_all_ops_both_runs_red():
    """the review's E4 on the stand-in: every O line of both probes +1 cycle (both runs equal, so no difference)"""
    d = copy_run(fake("h1", H1), "late1")

    def late(lines):
        out = []
        for l in lines:
            w = l.split()
            if w and w[0] == "O":
                w[1] = str(int(w[1]) + 1)
                l = " ".join(w)
            out.append(l)
        return out
    edit_probe(d, late)
    rc, items, _ = compare(d, d)
    assert rc == 1 and "issue" in checks(items), checks(items)


# ---- A.4 (review F4): MISO and SCK while CS_n is high; rst_n events
@test
def idle_miso_one_red():
    """the blind plant rtl-miso-idle-1 on the stand-in: MISO 1 from 3 cycles after a CS_n rise (A.2.1, A.3.1 H1)"""
    d = copy_run(fake("h1", H1), "misoidle")

    def one(lines):
        out, n = [], 0
        for l in lines:
            out.append(l)
            w = l.split()
            if w and w[0] == "R":
                n += 1
                if n == 30:
                    out.append(f"M {int(w[1]) + 5} 1")
        return out
    edit_probe(d, one)
    rc, items, _ = compare(fake("h1", H1), d)
    di = {s: v for s, v in items.items() if any(c == "idle" for c, _ in v)}
    assert rc == 1 and len(di) == 1, items


@test
def idle_miso_settles_in_time_green():
    """MISO may still show the last data bit for 2 cycles after the CS_n rise (detection 2 cycles after the pad
    edge, isa 10.8.1; H1 MISO goes to 0 at the detection)"""
    d = copy_run(fake("h1", H1), "misosettle")

    def late0(lines):
        out = []
        for l in lines:
            w = l.split()
            if w and w[0] == "M" and out and out[-1].startswith("R "):
                out += [f"M {w[1]} 1", f"M {int(w[1]) + 3} 0"]
            else:
                out.append(l)
        return out
    edit_probe(d, late0)
    rc, items, _ = compare(d, d)
    assert "idle" not in checks(items), [i for v in items.values() for i in v if i[0] == "idle"][:2]


@test
def idle_miso_record_missing_red():
    d = copy_run(fake("h1", H1), "nomrec")
    edit_probe(d, lambda lines: [l for l in lines if not l.startswith("M ")])
    rc, items, _ = compare(d, d)
    assert rc == 1 and "idle" in checks(items), checks(items)


@test
def idle_sck_while_cs_high_red():
    d = copy_run(fake("h1", H1), "sckidle")

    def k(lines):
        out, n = [], 0
        for l in lines:
            out.append(l)
            w = l.split()
            if w and w[0] == "R":
                n += 1
                if n == 7:
                    out.append(f"K {int(w[1]) + 6}")
        return out
    edit_probe(d, k)
    rc, items, _ = compare(fake("h1", H1), d)
    assert rc == 1 and "idle" in checks(items), items


@test
def reset_event_moved_red():
    d = copy_run(fake("h1", H1), "rstmoved")

    def mv(lines):
        out, n = [], 0
        for l in lines:
            w = l.split()
            if w and w[0] == "S" and w[2] == "0":
                n += 1
                if n == 5:
                    l = f"S {int(w[1]) - 1} 0"
            out.append(l)
        return out
    edit_probe(d, mv)
    rc, items, _ = compare(fake("h1", H1), d)
    assert rc == 1 and len(diff_items(items)) == 1, items
    assert any(c == "pad" and "rst_n" in dd for v in items.values() for c, dd in v), items


@test
def frame_during_reset_red():
    d = copy_run(fake("h1", H1), "frameinreset")

    def ins(lines):
        out, done = [], False
        for l in lines:
            out.append(l)
            w = l.split()
            if not done and w and w[0] == "S" and w[2] == "0" and int(w[1]) > 1000:
                out += [f"F {int(w[1]) + 2}", f"R {int(w[1]) + 4}", f"M {int(w[1]) + 4} 0"]
                done = True
        return out
    edit_probe(d, ins)
    rc, items, _ = compare(d, d)
    assert rc == 1 and "idle" in checks(items), checks(items)


@test
def release_event_missing_red():
    d = copy_run(fake("h1", H1), "norelease")
    edit_probe(d, lambda lines: [l for l in lines if not (l.startswith("S ") and l.endswith(" 1"))])
    rc, items, _ = compare(d, d)
    assert rc == 1 and len(items) == NSC and "idle" in checks(items), checks(items)


# ---- A.3 (review F3): the BOOT tape's HOST_OP and MARK records against the probe
def tape_words(cnt0, recs, end):
    """a BOOT tape (tape.md 5.3-5.7) for the tests: ARM, 3 LONG_PIN, then host records [("op", c, t, a, d) or
    ("mark", c, tag)] at cycles c from b, forced CHECKPOINT, TAPE_END at e; no scheduled checkpoint (cycles small)"""
    w = [0xE400, cnt0 >> 16, cnt0 & 0xFFFF] + [0x8000, 0x0000] * 3
    last = 0
    for r in recs:
        if r[0] == "op":
            _, c, t, a, d = r
            w += [0xA000 | (t << 10) | a, d, c - last]
        else:
            _, c, tag = r
            w += [0xE800, tag, c - last]
        last = r[1]
    w += [0xD000, 0x1234, 0x5678, 0xF000, end - last]
    return w


def boot_frames(tape, op_late=0, tag=0xBEEF):
    """ARM at 100 (b = edge of bit 7 + 2), MARK, CTRL START core 0, RECCLOSE, then RDBOOT of the tape from 0"""
    e = lambda f0, r: f0 + 8 + 8 * r  # noqa: E731
    b = e(100, 7) + 2
    fr = [pframe(100, [0x06, 0x00], [0x88, 0xF9], []),
          pframe(1000, [0x07, tag >> 8, tag & 0xFF], [0x80, 0xF8, 0x5A], []),
          _ctrl_frame(2000, op_late),
          pframe(3000, [0x08, 0x00], [0x88, 0xF7], [])]
    mi = [0x88, 0xFC, 0x5A, 0x5A] + [x for v in tape for x in (v >> 8, v & 0xFF)]
    fr.append(pframe(4000, [0x03, 0x00, 0x00, 0x00] + [0] * (2 * len(tape)), mi, []))
    return fr, b


def _good_tape():
    _, b = boot_frames([])
    e = lambda f0, r: f0 + 8 + 8 * r  # noqa: E731
    return tape_words(0x1000, [("mark", e(1000, 23) + 2 - b, 0xBEEF), ("op", e(2000, 15) + 2 - b, 2, 0x101, 0)],
                      e(3000, 7) + 2 - b)


@test
def tape_matches_probe_green():
    fr, _ = boot_frames(_good_tape())
    it = run_oracle(fr)
    assert not [i for i in it if i[0] in ("tape", "issue", "op-image", "response")], it


@test
def tape_op_data_differs_red():
    t = _good_tape()
    t[t.index(0xA901) + 1] ^= 1
    it = run_oracle(boot_frames(t)[0])
    assert any(c == "tape" for c, _ in it), it


@test
def tape_op_missing_red():
    t = _good_tape()
    i = t.index(0xA901)
    t[i + 5] += t[i + 2]                     # the next record's interval absorbs the dropped HOST_OP's
    del t[i:i + 3]
    it = run_oracle(boot_frames(t)[0])
    assert any(c == "tape" for c, _ in it), it


@test
def tape_mark_tag_differs_red():
    it = run_oracle(boot_frames(_good_tape(), tag=0xBEEE)[0])
    assert any(c == "tape" for c, _ in it), it


@test
def tape_truncated_red():
    t = _good_tape()[:-2]
    it = run_oracle(boot_frames(t)[0])
    assert any(c == "tape" for c, _ in it), it


@test
def tape_decoder_checkpoint_cycles():
    """a scheduled CHECKPOINT (no interval) moves last_timed to the cycle with CNT = 0 mod 2^P_this (tape.md 5.9)"""
    # CNT(b) = 0x0FF0, P_this = 8: the first scheduled cycle after b + 4 with CNT = 0 mod 256 is c = 0x10 (CNT 0x1000)
    w = [0xE400, 0x0000, 0x0FF0] + [0x8000, 0x0000] * 3
    w += [0xC000 | (0 << 9) | (0 << 6) | 0x10, 0x0000, 0x0000]        # scheduled checkpoint, P_this = P_next = 8
    w += [0xA000 | (5 << 10), 0x0001, 7]                              # HOST_OP WEVT 7 cycles after it
    w += [0xD000, 0, 0, 0xF000, 3]
    recs, prob = H2.decode_boot(w)
    assert prob is None, prob
    assert [r for r in recs if r[0] == "op"] == [("op", 0x10 + 7, 5, 0, 1)], recs


# ---- A.8 frame-level mode (owner ruling Q29 (a)): no cycle alignment
def stretch_run(src, name, k, sid="s02_read_map"):
    """every idle gap after a CS_n rise of one scenario's host frames made k cycles longer (every later cycle of the
    run moves by k per such rise, probe lines and run.json windows alike): another host timing, the same bytes"""
    d = copy_run(src, name)
    rec = json.load(open(os.path.join(d, "run.json")))
    w = next(x for x in rec["scenarios"] if x["id"] == sid)
    p = os.path.join(d, "probe.txt")
    lines = open(p).read().splitlines()
    rs = sorted(int(l.split()[1]) for l in lines if l.startswith("R ")
                and w["start_cyc"] <= int(l.split()[1]) < w["host_end_cyc"])

    def mv(c):
        return c + k * sum(1 for r in rs if r < c)
    out = []
    for l in lines:
        x = l.split()
        if x and x[0] in ("F", "R", "B", "O", "M", "S", "K"):
            x[1] = str(mv(int(x[1])))
            l = " ".join(x)
        out.append(l)
    open(p, "w").write("\n".join(out) + "\n")
    for x in rec["scenarios"]:
        for key in ("start_cyc", "release_cyc", "host_end_cyc", "dump_cyc", "end_cyc"):
            x[key] = mv(x[key])
    json.dump(rec, open(os.path.join(d, "run.json"), "w"))
    return d


@test
def frame_mode_copy_green():
    rc, items, _ = compare_x(fake("h1", H1), fake("copy", mut("host1copy")), ["--mode", "frame"])
    assert checks(items) <= {"expect"} and rc in (0, 1), items


@test
def frame_mode_timing_differs_green_exact_red():
    d = stretch_run(fake("h1", H1), "stretched", 3)
    rc, items, _ = compare(fake("h1", H1), d, only=["s02_read_map"])
    assert rc == 1 and "pad" in checks(items), items
    rc, items, out = compare_x(fake("h1", H1), d, ["--mode", "frame"], only=["s02_read_map"])
    assert checks(items) <= {"expect"}, (items, out[-400:])


@test
def frame_mode_byte_difference_red():
    d = copy_run(fake("h1", H1), "fmbyte")

    def flip(lines):
        n = 0
        for i, l in enumerate(lines):
            if l.startswith("B "):
                n += 1
                if n == 60:
                    w = l.split()
                    w[3] = "1" if w[3] == "0" else "0"
                    lines[i] = " ".join(w)
                    return lines
    edit_probe(d, flip)
    rc, items, _ = compare_x(fake("h1", H1), d, ["--mode", "frame"])
    assert rc == 1 and "host-pad" in checks(items), items


@test
def frame_mode_lists_every_step_difference():
    d = copy_run(fake("h1", H1), "fmsteps")

    def two(r):
        st = r["scenarios"][1]["report"]["steps"]
        st[2]["data"] = [1, 2]
        st[5]["data"] = [7, 7]
    edit_json(d, two)
    rc, items, _ = compare_x(fake("h1", H1), d, ["--mode", "frame"], only=["s02_read_map"])
    st = [dd for c, dd in items.get("s02_read_map", []) if c == "LIST:steps"]
    assert len(st) == 2, items


@test
def frame_mode_op_value_differs_listed():
    """ruling W7-210 (4): an OP difference between the hosts is a finding (H2DIFF-LIST); here it is also an op-image
    red item of run B, since the planted OP no longer fits its frame"""
    d = copy_run(fake("h1", H1), "fmop")

    def flip(lines):
        for i, l in enumerate(lines):
            if l.startswith("O "):
                w = l.split()
                w[4] = f"{int(w[4], 16) ^ 1:04x}"
                lines[i] = " ".join(w)
                return lines
    edit_probe(d, flip)
    rc, items, _ = compare_x(fake("h1", H1), d, ["--mode", "frame"])
    assert rc == 1 and "LIST:ops" in checks(items) and "op-image" in checks(items), items


def _min_nop_byte1(d, value):
    """run d (min form): MISO byte 1 of the first frame of a `nop` step set to value, in the report and the pads"""
    rec = json.load(open(os.path.join(d, "run.json")))
    for w in rec["scenarios"]:
        fr = w["report"]["frames"]
        ks = [k for k, f in enumerate(fr) if w["report"]["steps"][f["step"]]["do"] == "nop"]
        if ks:
            break
    k = ks[0]
    m = bytearray.fromhex(fr[k]["miso"])
    m[1] = value
    fr[k]["miso"] = m.hex()
    json.dump(rec, open(os.path.join(d, "run.json"), "w"))
    bits = f"{value:08b}"

    def fix(lines):
        out, n, j = [], -1, None
        for l in lines:
            x = l.split()
            if x and x[0] == "F" and w["start_cyc"] <= int(x[1]) < w["host_end_cyc"]:
                n += 1
                j = 0 if n == k else None
            elif x and x[0] == "B" and j is not None:
                if 8 <= j < 16:
                    x[3] = bits[j - 8]
                    l = " ".join(x)
                j += 1
            out.append(l)
        return out
    edit_probe(d, fix)
    return w["id"], fr[k]["step"]


@test
def frame_mode_byte_difference_listed_apart():
    """ruling W7-210 (4): a byte-level difference of a step's command frame is listed in its own section (H2DIFF-BYTES,
    with the step) and is not a failure on its own; the step results and OPs being equal, the verdict stays GREEN"""
    d = copy_run(fake_min(), "fmbytes")
    sid, i = _min_nop_byte1(d, 0x00)
    rc, items, out = compare_x(fake_min(), d, ["--mode", "frame", "--scenarios-min", MDMIN], only=[sid])
    by = [l for l in out.splitlines() if l.startswith("H2DIFF-BYTES ")]
    assert rc == 0 and len(by) == 1 and f"step={i} " in by[0] and "bytes=1 verdict=GREEN" in out, (rc, out[-600:])


@test
def frame_mode_host_chosen_bytes_not_compared():
    """CHANGES.md C2: bytes a host chooses (here a trailing byte after a NOP) are not compared: no BYTES line"""
    src = MINHOST.replace('mi = frame(link, bytes([1, 0]))\n            frames.append({"step": i, "mosi": "0100"',
                          'mi = frame(link, bytes([1, 0, 0x33]))\n            frames.append({"step": i, "mosi": "010033"')
    assert src != MINHOST
    dd = os.path.join(TMP, "minhost2")
    os.makedirs(dd, exist_ok=True)
    open(os.path.join(dd, "host3.py"), "w").write(src)
    d = os.path.join(TMP, "run-min2")
    with redirect_stdout(io.StringIO()):
        fakebench.run(os.path.join(dd, "host3.py"), MDMIN, d)
    rc, items, out = compare_x(fake_min(), d, ["--mode", "frame", "--scenarios-min", MDMIN])
    nop = [l for l in out.splitlines() if l.startswith("H2DIFF-BYTES ") and "(nop)" in l]
    assert not nop and "host-pad" not in checks(items) and "report" not in checks(items), (nop[:2], items)


@test
def frame_mode_expect_only_for_full_form():
    """ruling W7-209 C5: the expect values judge a full-form run (host 1), never a min-form run (host 3)"""
    d = copy_run(fake("h1", H1), "fmexpect")
    edit_json(d, lambda r: r["scenarios"][1]["report"]["steps"][2].update(data=[1, 2]))
    rc, items, _ = compare_x(d, d, ["--mode", "frame"], only=["s02_read_map"])
    assert "expect" in checks(items), items
    rc, items, out = compare_x(fake("h1", H1), fake_min(), ["--mode", "frame", "--scenarios-min", MDMIN],
                               only=["s02_read_map"])
    assert not any(c == "expect" and "run B" in dd for v in items.values() for c, dd in v), items


@test
def frame_mode_keeps_oracles():
    """an OP of reserved type 7 inside a frame: both runs equal, so only the op-image oracle can see it"""
    d2 = copy_run(fake("h1", H1), "fmoracle")
    edit_probe(d2, lambda lines: lines[:60] + [f"O {lines[59].split()[1]} 7 3ff ffff"] + lines[60:])
    rc, items, _ = compare_x(d2, d2, ["--mode", "frame"])
    assert rc == 1 and "op-image" in checks(items), items


# ---- B.2 (ruling W7-209 B2): the min report form and its form check
@test
def min_form_good_host_ok():
    rec = json.load(open(os.path.join(fake_min(), "run.json")))
    assert rec["meta"]["scenario_list"] == "min"
    assert fakebench.form_problems(rec, MDMIN) == [], fakebench.form_problems(rec, MDMIN)[:3]


def _min_bad(fn):
    rec = json.load(open(os.path.join(fake_min(), "run.json")))
    fn(rec["scenarios"][1]["report"])
    return fakebench.form_problems(rec, MDMIN)


@test
def min_form_red_cases():
    cases = {
        "mosi_tail missing": lambda r: r["frames"][0].pop("mosi_tail"),
        "bit counts differ": lambda r: r["frames"][0].update(miso_tail="1"),
        "upper-case hex": lambda r: r["frames"][0].update(mosi="0A00"),
        "unknown result": lambda r: r["steps"][1].update(result="error"),
        "illegal without pos": lambda r: r["steps"][1].update(result="illegal", pos=None),
        "float in data": lambda r: r["steps"][1].update(data={"words": [1.0]}),
        "bool pos": lambda r: r["steps"][1].update(pos=True),
        "step missing": lambda r: r["steps"].pop(),
        "wrong do": lambda r: r["steps"][1].update(do="param"),
        "frames out of order": lambda r: r["frames"].reverse(),
        "no frames": lambda r: r.update(frames=[]),
        "class instead of result": lambda r: [st.update({"class": st.pop("result")}) for st in r["steps"]],
        "tail of 8 bits": lambda r: r["frames"][0].update(mosi="", miso="", mosi_tail="00000001",
                                                          miso_tail="10000000"),
    }
    bad = [k for k, fn in cases.items() if not _min_bad(fn)]
    assert not bad, f"form check passed: {bad}"


@test
def min_form_run_in_exact_mode_red():
    rc, items, _ = compare(fake("h1", H1), fake_min())
    assert rc == 1 and all(v[0][0] == "run" for v in items.values()), items


@test
def min_form_frame_mode_compares():
    rc, items, out = compare_x(fake("h1", H1), fake_min(), ["--mode", "frame", "--scenarios-min", MDMIN])
    assert "H2DIFF-SKIP" in out or len([l for l in out.splitlines() if l.startswith("H2DIFF scenario=")]) == 20, out[-300:]
    assert "report" not in checks(items) and "run" not in checks(items), [i for v in items.values() for i in v][:3]
    assert any(c.startswith("LIST:") for v in items.values() for c, _ in v), "the test host's NOPs must be listed"


# ---- B.1 host 1 on the stand-in: an XFER frame step in a BUSY frame is refused (A.4, A.6.8)
@test
def host1_busy_xfer_frame_refused():
    d = fake("h1", H1)
    rec = json.load(open(os.path.join(d, "run.json")))
    ss = {s["id"]: s for s in scen.load(MD)}
    seen = 0
    for r in rec["scenarios"]:
        for st, res in zip(ss[r["id"]]["steps"], r["report"]["steps"]):
            if st["do"] == "frame" and H2.xfer_form(int(st["mosi"][:2], 16)) and res["s"] is not None and res["s"] & 0x40:
                seen += 1
                assert res["class"] == "refused", (r["id"], res)
    assert seen >= 2, seen


# ---- F3 / F4 / B.1 in the scenario list
@test
def scenarios_reach_review_f3_paths():
    ss = scen.load(MD)
    st = [x for s in ss for x in s["steps"]]
    assert any(x["do"] == "xfer" and x["rr"] == 0 and isinstance(x.get("expect_data"), dict)
               and x["expect_data"].get("eff_rx", 0) >= 1 for x in st), "no pop from core 0"
    assert any(x["do"] == "wreg" and x["unit"] == 1 for x in st), "no WREG to core 1"
    assert any(x["do"] == "wcfg" and x["unit"] == 2 and x["a"] <= 0x3F for x in st), "no WCFG to core 2"
    for u in (1, 2):
        for sub in (3, 4, 5, 6):
            assert any(x["do"] == "ctrl" and x["unit"] == u and x["sub"] == sub for x in st), f"no CTRL {u}/{sub}"
    assert any(x["do"] == "xfer" and x["tt"] == 2 and x["rr"] in (0, 1) for x in st), "no XFER tt = 2, rr = 0/1"
    tapes = [s["id"] for s in ss if any(x["do"] == "rdboot_tape" for x in s["steps"])]
    assert len(tapes) >= 3, tapes


@test
def scenarios_procedure_steps_expect_done():
    for s in scen.load(MD):
        for i, x in enumerate(s["steps"]):
            if x["do"] in ("poll_busy", "poll_chain", "reset", "idle"):
                assert x.get("expect") == "done", (s["id"], i, x)


@test
def scenarios_busy_xfer_expect_refused():
    n = 0
    for s in scen.load(MD):
        for i, x in enumerate(s["steps"]):
            if x["do"] == "frame" and H2.xfer_form(int(x["mosi"][:2], 16)) and "BUSY" in x.get("note", ""):
                n += 1
                assert x.get("expect") == "refused", (s["id"], i, x)
    assert n >= 2, n


@test
def catch_abort_recorded_abort():
    """blind case hb-catch-abort: the cycle budget passes, the host catches link.Abort and returns; the bench (here
    the stand-in, the same rule as diff_tests.py) records "abort" and the comparator's first check is `status`"""
    rc, items, _ = compare(fake("h1", H1), fake("catch", mut("start-catch-abort")), only=["s01_status_busy"])
    rec = json.load(open(os.path.join(fake("catch", mut("start-catch-abort")), "run.json")))
    assert rec["scenarios"][0]["status"] == "abort", rec["scenarios"][0]["status"]
    assert rc == 1 and items["s01_status_busy"][0][0] == "status", items


@test
def frame_mode_reset_pulses_by_step_not_frame_count():
    """(found on the first host-3 run, 2026-12-15) the rst_n pulses are placed by scenario step, not by the number of
    frames before them: a host that clocks two frames per step where another clocks one has its resets in the same
    steps, so no finding"""
    src = MINHOST.replace('            mi = frame(link, bytes([1, 0]))\n',
                          '            frame(link, bytes([1, 0]))\n            frames.append({"step": i, "mosi": "0100", '
                          '"mosi_tail": "", "miso": "80fe", "miso_tail": ""})\n            mi = frame(link, bytes([1, 0]))\n')
    assert src != MINHOST
    dd = os.path.join(TMP, "minhost3")
    os.makedirs(dd, exist_ok=True)
    open(os.path.join(dd, "host3.py"), "w").write(src)
    d = os.path.join(TMP, "run-min3")
    with redirect_stdout(io.StringIO()):
        fakebench.run(os.path.join(dd, "host3.py"), MDMIN, d)
    rc, items, out = compare_x(fake_min(), d, ["--mode", "frame", "--scenarios-min", MDMIN], only=["s04_refused_busy"])
    assert not [l for l in out.splitlines() if "rst_n" in l], [l for l in out.splitlines() if "rst_n" in l][:2]


@test
def frame_mode_reset_after_host_end_ignored():
    """an rst_n pulse after the host's end (the bench's reset of the next scenario at the window's edge) is not a step
    of either host: no finding"""
    d = copy_run(fake_min(), "fmrstend")
    rec = json.load(open(os.path.join(d, "run.json")))
    w = next(x for x in rec["scenarios"] if x["id"] == "s02_read_map")
    edit_probe(d, lambda lines: lines + [f"S {w['end_cyc']} 0"])
    rc, items, out = compare_x(fake_min(), d, ["--mode", "frame", "--scenarios-min", MDMIN], only=["s02_read_map"])
    assert not [l for l in out.splitlines() if "rst_n" in l], [l for l in out.splitlines() if "rst_n" in l][:2]


@test
def frame_mode_reset_in_another_step_listed():
    """a host whose reset falls in another step is still a finding"""
    d = copy_run(fake_min(), "fmrstmove")
    rec = json.load(open(os.path.join(d, "run.json")))
    w = next(x for x in rec["scenarios"] if x["id"] == "s02_read_map")
    fr = [f for f in w["report"]["frames"]]

    def add(lines):
        fs = [int(l.split()[1]) for l in lines if l.startswith("F ") and w["start_cyc"] <= int(l.split()[1]) < w["host_end_cyc"]]
        c = fs[len(fs) // 2] - 1
        return lines + [f"S {c} 0", f"S {c} 1"]
    edit_probe(d, add)
    rc, items, out = compare_x(fake_min(), d, ["--mode", "frame", "--scenarios-min", MDMIN], only=["s02_read_map"])
    assert "LIST:pad" in checks(items), out[-500:]




# ================================================================ W7-D part 11 (role 乙, docs/plans/w7-d/DISPATCH-11.md)
# Frame mode tightened after the blind round E2 (docs/plans/w7-d/e2/README.md, REVIEW.md). Each test below was red on
# the comparator of 9fe1d89f2 (record: docs/plans/w7-d/local-runs.txt, W7-D11 section), except the ones marked
# "guard", which hold an exemption or a listing that must stay.
MINHOST2 = '''# W7-D11 test host of the HOST-API-min form (offline tests only). CFG is replaced per variant by the tests.
CFG = {}
D = CFG.get("D", 8)
CSW = CFG.get("CSW", 8)


def at(sc, i, key):
    return CFG.get(key, {}).get(f"{sc}/{i}")


def frame(link, out, nbits=None):
    bits = [(out[r // 8] >> (7 - r % 8)) & 1 for r in range(8 * len(out))][:nbits]
    got = []
    m = bits[0]
    for _ in range(8):
        link.tick(0, 0, m)
    for r in range(len(bits)):
        got.append(link.tick(0, 1, m))
        for _ in range(D // 2 - 1):
            link.tick(0, 1, m)
        if r + 1 < len(bits):
            m = bits[r + 1]
        for _ in range(D - D // 2):
            link.tick(0, 0, m)
    for _ in range(CSW):
        link.tick(1, 0, m)
    n = len(got) - len(got) % 8
    mo = "".join(map(str, bits))
    mi = "".join(map(str, got))
    return {"mosi": bytes(int(mo[j:j + 8], 2) for j in range(0, n, 8)).hex(), "mosi_tail": mo[n:],
            "miso": bytes(int(mi[j:j + 8], 2) for j in range(0, n, 8)).hex(), "miso_tail": mi[n:]}


def run(scenario, link):
    frames, steps = [], []
    sid = scenario["id"][:3]

    def fr(i, out, nbits=None):
        f = frame(link, out, nbits)
        f["step"] = i
        frames.append(f)
        return bytes.fromhex(f["miso"])

    def words(mi, k0, n):
        return [(mi[k0 + 2 * j] << 8) | mi[k0 + 2 * j + 1] for j in range(n)]
    for i, st in enumerate(scenario["steps"]):
        do = st["do"]
        res, data = "other", None
        for _ in range(at(sid, i, "delay") or 0):
            link.tick(1, 0, 0)
        if at(sid, i, "wreg"):
            fr(i, bytes([0x50, 0x00, 0x0B, 0xAD]))
        if do == "reset":
            link.reset()
            res = "done"
        elif do == "wait":
            for _ in range(st["cycles"]):
                link.tick(1, 0, 0)
            res = "done"
        elif do == "wait_not_busy":
            while fr(i, bytes([1, 0]))[0] & 0x40:
                pass
            res = "done"
        elif do == "read_param":
            mi = fr(i, bytes([2, 0x3A, 0, 0, 0]))
            w = words(mi, 3, 1)[0]
            res, data = "accepted", {"param": w, "fifo_depth": w & 0xF, "pcw": (w >> 4) & 0xF}
        elif do == "read":
            ra = at(sid, i, "ra")
            ra = st["ra"] if ra is None else ra
            mi = fr(i, bytes([2, ra, 0] + [0] * (2 * st["n"])))
            res, data = "accepted", {"words": words(mi, 3, st["n"])}
        elif do == "rdboot":
            mi = fr(i, bytes([3, st["a"] >> 8, st["a"] & 0xFF, 0] + [0] * (2 * st["n"])))
            if mi[1] == 0xFC:
                res, data = "accepted", {"words": words(mi, 4, st["n"])}
            else:
                res = "refused"
        elif do == "read_boot_tape":
            n = words(fr(i, bytes([2, 0x43, 0, 0, 0])), 3, 1)[0]
            mi = fr(i, bytes([3, 0, 0, 0] + [0] * (2 * n)))
            if mi[1] != 0xFC:
                steps.append({"step": i, "do": do, "result": "other", "pos": None, "data": None})
                continue
            ws = words(mi, 4, n)
            if CFG.get("lie_word") is not None and len(ws) > CFG["lie_word"]:
                ws[CFG["lie_word"]] ^= 1
            res, data = "done", {"rec_wcnt": n + CFG.get("lie_wcnt", 0), "words": ws}
        elif do == "mark":
            for _ in range(2 if CFG.get("mark_twice") else 1):
                mi = fr(i, bytes([7, st["tag"] >> 8, st["tag"] & 0xFF]))
            res = "accepted" if mi[1] == 0xF8 else "refused"
        elif do == "nop":
            if CFG.get("phantom_nop"):
                res = "accepted"
            else:
                mi = fr(i, bytes([1, 0]) if st.get("bytes", 2) == 2 else bytes([1]))
                res = "accepted" if len(mi) < 2 or mi[1] == 0xFE else "refused"
        elif do == "xfer":
            n_rx, n_tx = st["n_rx"], st["n_tx"]
            k = max(n_rx, n_tx)
            tx = st["tx"] + [0] * (k - n_tx)
            mi = fr(i, bytes([0x80 | (st["tt"] << 4) | (st["rr"] << 2), (n_rx << 4) | n_tx]
                             + [x for w in tx for x in (w >> 8, w & 0xFF)]))
            e_rx, e_tx = min(n_rx, mi[1] >> 4), min(n_tx, mi[1] & 0xF)
            res = "refused" if mi[0] & 0x40 else "accepted"
            data = None if res == "refused" else {"eff_rx": e_rx, "eff_tx": e_tx, "rx": words(mi, 2, e_rx)}
        elif do == "frame":
            mo = at(sid, i, "frame") or st["mosi"]
            b = bytes.fromhex(mo)
            fr(i, b, st.get("cut"))
        else:
            fr(i, bytes([1, 0]))
        res = at(sid, i, "result") or res
        steps.append({"step": i, "do": do, "result": res, "pos": None, "data": data})
    return {"frames": frames, "steps": steps}
'''


def h2run(tag, cfg=None, only=("s02_read_map",), chip=None):
    """a run of MINHOST2 with configuration cfg on the stand-in with chip options chip, over the min list"""
    key = "h2run-" + tag + repr((cfg, tuple(only), chip))
    if key not in RUNS:
        tag = f"{tag}-{len(RUNS)}"
        dd = os.path.join(TMP, "mh2-" + tag)
        os.makedirs(dd, exist_ok=True)
        src = MINHOST2.replace("CFG = {}\n", f"CFG = {cfg or {}!r}\n", 1)
        assert src != MINHOST2 or not cfg
        open(os.path.join(dd, "host3.py"), "w").write(src)
        d = os.path.join(TMP, "run-mh2-" + tag)
        with redirect_stdout(io.StringIO()):
            rec = fakebench.run(os.path.join(dd, "host3.py"), MDMIN, d, only=list(only), chip_opts=chip)
        bad = [(r["id"], r["status"], r["why"]) for r in rec["scenarios"] if r["status"] != "done"]
        assert not bad, bad
        RUNS[key] = d
    return RUNS[key]


def fm(a, b, only):
    """frame mode, both runs min form -> (rc, {check or LIST:check or TIMING:rule}, output)"""
    rc, items, out = compare_x(a, b, ["--mode", "frame", "--scenarios-min", MDMIN], only=list(only))
    got = checks(items) | {"TIMING:" + l.split(" rule=")[1].split()[0] for l in out.splitlines()
                           if l.startswith("H2DIFF-TIMING ")}
    return rc, got, out


def lines(out, prefix):
    return [l for l in out.splitlines() if l.startswith(prefix)]


OVF = {"regs": {0x42: 0x000E}}                 # REC_STAT with OVF (bit 2) set
S02 = ("s02_read_map",)


@test
def mh2_base_green():
    """the W7-D11 test host against itself on two stand-in chips: no item, no finding (the base of the tests below)"""
    both = S02 + ("s16_boot_capture", "s12_xfer_snapshot", "s20_status_bits")
    rc, got, out = fm(h2run("b1", only=both), h2run("b2", only=both), both)
    assert rc == 0 and not got, (got, out[-600:])


# ---- item 1: E4 only for recorder values; a one-sided overflow is a finding
@test
def e4_one_sided_overflow_listed():
    """blind case hb3-e4-flood: one run overflows, the other does not; run B also sends an extra WREG in s02 step 3.
    Before: E4 exempted every result, data and OP sequence of the scenario (GREEN). Now: LIST (overflow, OPs)"""
    rc, got, out = fm(h2run("base"), h2run("ovf-wreg", {"wreg": {"s02/3": 1}}, chip=OVF), S02)
    assert rc == 3 and "LIST:regs" in got and "LIST:ops" in got, (got, out[-800:])
    assert any("STREAM OVERFLOW" in l and "only" in l for l in lines(out, "H2DIFF-LIST")), out[-800:]


@test
def e4_both_overflow_ops_compared():
    """both runs overflow: the OP sequences are still compared (an OVERFLOW changes no OP, A.1, A.8)"""
    rc, got, out = fm(h2run("ovf", chip=OVF), h2run("ovf-wreg", {"wreg": {"s02/3": 1}}, chip=OVF), S02)
    assert rc == 3 and "LIST:ops" in got, (got, out[-800:])


@test
def e4_both_overflow_recorder_exempt():
    """guard: both runs overflow and REC_WCNT (RA 0x43) differs, read in s02 step 7 (RA 0x40-0x47) and in the final
    registers: E4 still exempts the recorder values"""
    rc, got, out = fm(h2run("ovf", chip=OVF), h2run("ovf-wcnt", chip={"regs": {0x42: 0x000E, 0x43: 0x0007}}), S02)
    assert rc == 0 and "TIMING:E4" in got, (got, out[-800:])


@test
def e4_both_overflow_other_word_listed():
    """both runs overflow; a READ word that is not a recorder value (HIF_CRC, RA 0x41) differs in s02 step 7 and in
    the final registers: listed"""
    rc, got, out = fm(h2run("ovf", chip=OVF), h2run("ovf-crc", chip={"regs": {0x42: 0x000E, 0x41: 0x1234}}), S02)
    assert rc == 3 and "LIST:steps" in got and "LIST:regs" in got, (got, out[-800:])


# ---- item 2: E3 and E5 tied to the run's own frames, narrowed
TAPE = None


def h2tape(tag_word=0xBEEF, cnt0=0x1000, delta=7):
    t = tape_words(cnt0, [("mark", 50, tag_word), ("op", 50 + delta, 2, 0x100, 0)], 50 + delta + 9)
    return {"tape": t, "regs": {0x43: len(t)}}


S16 = ("s16_boot_capture",)


@test
def e3_tape_word_lie_red():
    """blind case hb3-tape-lie-word: the host reports a tape word its own RDBOOT frame did not carry"""
    rc, got, out = fm(h2run("tape", only=S16, chip=h2tape()), h2run("tape-lie", {"lie_word": 10}, S16, h2tape()), S16)
    assert rc == 1 and "host-data" in got, (got, out[-800:])


@test
def e3_tape_wcnt_lie_red():
    """blind case hb3-tape-lie-wcnt: the host reports REC_WCNT + 1"""
    rc, got, out = fm(h2run("tape", only=S16, chip=h2tape()), h2run("tape-wcnt", {"lie_wcnt": 1}, S16, h2tape()), S16)
    assert rc == 1 and "host-data" in got, (got, out[-800:])


@test
def e3_tape_records_differ_listed():
    """two honest runs whose tapes differ in a MARK tag (not a cycle field): listed, not exempt"""
    rc, got, out = fm(h2run("tape", only=S16, chip=h2tape()), h2run("tape-tag", only=S16, chip=h2tape(0xBEEE)), S16)
    assert rc == 3 and "LIST:steps" in got, (got, out[-800:])


@test
def e3_tape_cycle_fields_timing():
    """guard: two honest tapes that differ only in cycle fields (the ARM cycle count, a record interval): E3"""
    rc, got, out = fm(h2run("tape", only=S16, chip=h2tape()), h2run("tape-cyc", only=S16, chip=h2tape(cnt0=0x1234,
                      delta=9)), S16)
    assert rc == 0 and "TIMING:E3" in got, (got, out[-800:])


S06 = ("s06_prog_refused",)


@test
def e5_read_of_another_ra_red():
    """blind case hb3-e5-misread: s06 step 7 reads RA 0x10 instead of the scenario's RA 0x00"""
    rc, got, out = fm(h2run("s06", only=S06), h2run("s06-ra", {"ra": {"s06/7": 0x10}}, S06), S06)
    assert rc == 1 and "host-data" in got, (got, out[-800:])


@test
def e5_only_run_state_bits():
    """s06 step 7 (a running core's CORE_STAT): a difference in bit 3 (RAN) is listed; E5 covers bits [1:0] only"""
    rc, got, out = fm(h2run("s06-st", only=S06, chip={"seq": {0x00: [0x0002, 0]}}),
                      h2run("s06-st2", only=S06, chip={"seq": {0x00: [0x000A, 0]}}), S06)
    assert rc == 3 and "LIST:steps" in got, (got, out[-800:])


@test
def e5_run_state_bits_timing():
    """guard: CORE_STAT 1 (FETCH) against 2 (RUN) in s06 step 7: E5"""
    rc, got, out = fm(h2run("s06-st", only=S06, chip={"seq": {0x00: [0x0002, 0]}}),
                      h2run("s06-st1", only=S06, chip={"seq": {0x00: [0x0001, 0]}}), S06)
    assert rc == 0 and "TIMING:E5" in got, (got, out[-800:])


# ---- item 3: E2 and E6 narrowed; the OP sequence is never exempt
S12 = ("s12_xfer_snapshot",)


@test
def e2_extra_wreg_listed():
    """blind case hb3-e2-sneak: an extra WREG core 0 inside s12 step 8"""
    rc, got, out = fm(h2run("s12", only=S12), h2run("s12-wreg", {"wreg": {"s12/8": 1}}, S12), S12)
    assert rc == 3 and "LIST:ops" in got, (got, out[-800:])


@test
def e2_result_compared():
    """s12 step 8: a different result is a finding (an XFER outside BUSY is accepted whatever the counts)"""
    rc, got, out = fm(h2run("s12", only=S12), h2run("s12-res", {"result": {"s12/8": "other"}}, S12), S12)
    assert rc == 3 and "LIST:steps" in got, (got, out[-800:])


@test
def e6_core_that_never_ran_listed():
    """s12: core 0 never ran, so its final registers (RA 0x00-0x0F) are compared"""
    rc, got, out = fm(h2run("s12", only=S12), h2run("s12-x0", only=S12, chip={"regs": {0x02: 0x0BAD}}), S12)
    assert rc == 3 and "LIST:regs" in got, (got, out[-800:])


@test
def e6_core_that_ran_timing():
    """guard: s12 core 2 ran (SLOWPUSH), so its final registers stay exempt"""
    rc, got, out = fm(h2run("s12", only=S12), h2run("s12-y2", only=S12, chip={"regs": {0x23: 0x0021}}), S12)
    assert rc == 0 and ("TIMING:E6" in got or "TIMING:E2" in got), (got, out[-800:])


@test
def e6_blocks_follow_the_scenarios():
    """the E6 blocks are the cores each scenario STARTs (CTRL SUB 1, load `start`) in SCENARIOS-min.md"""
    blocks = getattr(H2, "E6_BLOCKS", None)
    assert isinstance(blocks, dict), "no E6_BLOCKS"
    for s in scen.load_min(MDMIN):
        ran = {st["unit"] for st in s["steps"] if st["do"] == "ctrl" and st["sub"] == 1} | \
              {c for st in s["steps"] if st["do"] == "load" for c in st["start"]}
        if s["id"] in blocks:
            assert blocks[s["id"]] == ran, (s["id"], blocks[s["id"]], ran)


# ---- item 4: repeated and phantom command frames
@test
def mark_twice_red():
    """blind case hb3-mark-twice: a single-command step that clocks its (state-changing) command twice"""
    rc, got, out = fm(h2run("s16", only=S16), h2run("mark2", {"mark_twice": 1}, S16), S16)
    assert rc == 1 and "step-frames" in got, (got, out[-800:])


@test
def phantom_nop_red():
    """blind case hb3-skip-nop-phantom: `nop` steps send nothing and report `accepted`"""
    S01 = ("s01_status_busy",)
    rc, got, out = fm(h2run("s01", only=S01), h2run("s01-phantom", {"phantom_nop": 1}, S01), S01)
    assert rc == 1 and "step-frames" in got, (got, out[-800:])


@test
def nop_twice_green():
    """guard (blind case hb3-nop-twice): a pure command (NOP, READ, RDBOOT) may be clocked more than once (C3)"""
    src = MINHOST2.replace("mi = fr(i, bytes([1, 0]) if st.get(\"bytes\", 2) == 2 else bytes([1]))",
                           "fr(i, bytes([1, 0]))\n                mi = fr(i, bytes([1, 0]) if st.get(\"bytes\", 2) == 2 "
                           "else bytes([1]))")
    assert src != MINHOST2
    dd = os.path.join(TMP, "mh2-nop2")
    os.makedirs(dd, exist_ok=True)
    open(os.path.join(dd, "host3.py"), "w").write(src)
    d = os.path.join(TMP, "run-mh2-nop2")
    with redirect_stdout(io.StringIO()):
        fakebench.run(os.path.join(dd, "host3.py"), MDMIN, d, only=["s20_status_bits"])
    rc, got, out = fm(h2run("s20", only=("s20_status_bits",)), d, ("s20_status_bits",))
    assert rc == 0, (got, out[-800:])


# ---- item 5: A.2.2 pin timing per run
@test
def pins_fast_sck_red():
    """blind case hb3-fast-sck: SCK period 6 T < 8 T (isa:10071)"""
    rc, got, out = fm(h2run("base"), h2run("sck6", {"D": 6}), S02)
    assert rc == 1 and "pins" in got, (got, out[-800:])


@test
def pins_short_csw_red():
    """blind case hb3-short-csw: CS_n high 4 T < 8 T between frames (isa:10077)"""
    rc, got, out = fm(h2run("base"), h2run("csw4", {"CSW": 4}), S02)
    assert rc == 1 and "pins" in got, (got, out[-800:])


@test
def pins_slow_sck_green():
    """guard: SCK period 12 T, CS_n high 12 T (legal, slower)"""
    rc, got, out = fm(h2run("base"), h2run("slow", {"D": 12, "CSW": 12}), S02)
    assert rc == 0 and "pins" not in got, (got, out[-800:])


# ---- item 6: the MOSI bytes of a `frame` step are the scenario's
@test
def frame_step_other_bytes_red():
    """blind case hb3-frame-bytes: s03 step 6 sends another illegal command byte (0A instead of 09)"""
    S03 = ("s03_illegal",)
    rc, got, out = fm(h2run("s03", only=S03), h2run("s03-0a", {"frame": {"s03/6": "0a0000"}}, S03), S03)
    assert rc == 1 and "step-frames" in got, (got, out[-800:])


# ---- item 7: E1 for a READ decides at the copy of its first word (isa:10295-10297)
S05 = ("s05_busy_others",)


@test
def e1_read_copied_after_busy_timing():
    """blind case hg3-slow-sck: s05 step 0 READ CHIP_STAT `when: busy`: run B's CS_n falls in BUSY, but its word is
    copied after BUSY (BUSY = 0). Before: LIST. Now: E1 (the condition is taken at the copy)"""
    rc, got, out = fm(h2run("s05", only=S05, chip={"dyn_busy": True}),
                      h2run("s05-late", {"delay": {"s05/0": 200}}, S05, {"dyn_busy": True}), S05)
    assert rc == 0 and "TIMING:E1" in got, (got, out[-800:])


@test
def e1_read_copied_in_busy_listed():
    """guard: both copies in BUSY and the words differ (run B's chip has no BUSY bit): still listed"""
    rc, got, out = fm(h2run("s05", only=S05, chip={"dyn_busy": True}), h2run("s05-static", only=S05), S05)
    assert rc == 3 and "LIST:steps" in got, (got, out[-800:])


# ================================================================ W7-D part 13 (role 乙, docs/plans/w7-d/DISPATCH-13.md)
# Exemptions narrowed after the blind round E3 (docs/plans/w7-d/e3/README.md, cases.md). Each test below was red on
# the comparator of 8fea68027 (record: docs/plans/w7-d/local-runs.txt, W7-D13 section), except the ones marked
# "guard" (an exemption or a reading that must stay; they pass on both).
# MINHOST3 = MINHOST2 that clocks every command step with the scenario's bytes (MINHOST2 clocks a NOP for wprog,
# wcfg, ctrl, wevt, wreg, hifclr, reccfg, arm, recclose), with these CFG keys per "sNN/i": bytes (hex sent instead of
# the scenario's), noframe (send nothing), pre (hex of an extra frame first), pos (reported pos), rx_xor (XOR into
# every reported rx word), efftx_add.
MINHOST3 = MINHOST2.replace('''        if at(sid, i, "wreg"):''', '''        if at(sid, i, "pre"):
            fr(i, bytes.fromhex(at(sid, i, "pre")))
        if at(sid, i, "wreg"):''', 1).replace(
    '''mi = fr(i, bytes([7, st["tag"] >> 8, st["tag"] & 0xFF]))''',
    '''mi = fr(i, cmd(i, bytes([7, st["tag"] >> 8, st["tag"] & 0xFF])))''', 1).replace(
    '''            mi = fr(i, bytes([0x80 | (st["tt"] << 4) | (st["rr"] << 2), (n_rx << 4) | n_tx]
                             + [x for w in tx for x in (w >> 8, w & 0xFF)]))''',
    '''            mi = fr(i, cmd(i, bytes([0x80 | (st["tt"] << 4) | (st["rr"] << 2), (n_rx << 4) | n_tx]
                             + [x for w in tx for x in (w >> 8, w & 0xFF)])))''', 1).replace(
    '''            data = None if res == "refused" else {"eff_rx": e_rx, "eff_tx": e_tx, "rx": words(mi, 2, e_rx)}''',
    '''            data = None if res == "refused" else {"eff_rx": e_rx, "eff_tx": e_tx + (at(sid, i, "efftx_add") or 0),
                                                  "rx": [w ^ (at(sid, i, "rx_xor") or 0) for w in words(mi, 2, e_rx)]}''',
    1).replace('''        else:
            fr(i, bytes([1, 0]))
''', '''        elif do in CMDS:
            b = cmd(i, CMDS[do](st))
            if not at(sid, i, "noframe"):
                mi = fr(i, b)
                res = "accepted" if len(mi) > 1 and mi[1] == (~b[0]) & 0xFF else ("refused" if len(mi) > 1 and mi[1] == 0 else "other")
        else:
            fr(i, bytes([1, 0]))
''', 1).replace('''"result": res, "pos": None, "data": data})
    return''', '''"result": res, "pos": at(sid, i, "pos"), "data": data})
    return''', 1).replace('''def run(scenario, link):
    frames, steps = [], []''', '''def _w(ws):
    return [x for w in ws for x in (w >> 8, w & 0xFF)]


CMDS = {"hifclr": lambda st: bytes([4, st["m"]]),
        "reccfg": lambda st: bytes([5] + _w([st["r0"], st["r1"]])),
        "arm": lambda st: bytes([6]), "recclose": lambda st: bytes([8]),
        "wprog": lambda st: bytes([0x10 + st["core"], st["pc"]] + _w(st["words"])),
        "wcfg": lambda st: bytes([0x20 + st["unit"], st["a"]] + _w(st["words"])),
        "ctrl": lambda st: bytes([0x30 + st["unit"], st["sub"]]),
        "wevt": lambda st: bytes([0x40, st["set"], st["clr"]]),
        "wreg": lambda st: bytes([0x50 + st["unit"], st["idx"]] + _w([st["value"]]))}


def run(scenario, link):
    frames, steps = [], []''', 1).replace('''    for i, st in enumerate(scenario["steps"]):
        do = st["do"]''', '''    def cmd(i, b):
        return bytes.fromhex(at(sid, i, "bytes")) if at(sid, i, "bytes") else b
    for i, st in enumerate(scenario["steps"]):
        do = st["do"]''', 1)


def h3run(tag, cfg=None, only=("s02_read_map",), chip=None, meta=None):
    """a run of MINHOST3 with configuration cfg on the stand-in with chip options chip (and meta_extra), min list"""
    key = "h3run-" + tag + repr((cfg, tuple(only), chip, meta))
    if key not in RUNS:
        tag = f"{tag}-{len(RUNS)}"
        dd = os.path.join(TMP, "mh3-" + tag)
        os.makedirs(dd, exist_ok=True)
        src = MINHOST3.replace("CFG = {}\n", f"CFG = {cfg or {}!r}\n", 1)
        open(os.path.join(dd, "host3.py"), "w").write(src)
        d = os.path.join(TMP, "run-mh3-" + tag)
        with redirect_stdout(io.StringIO()):
            rec = fakebench.run(os.path.join(dd, "host3.py"), MDMIN, d, only=list(only), chip_opts=chip,
                                meta_extra=meta)
        bad = [(r["id"], r["status"], r["why"]) for r in rec["scenarios"] if r["status"] != "done"]
        assert not bad, bad
        RUNS[key] = d
    return RUNS[key]


@test
def mh3_host_differs_from_mh2_and_is_green():
    """the W7-D13 test host: every replacement applied; against itself on two stand-in chips no item, no finding"""
    for k in ('if at(sid, i, "pre")', 'cmd(i, bytes([7', 'cmd(i, bytes([0x80', 'efftx_add', 'elif do in CMDS',
              '"pos": at(sid, i, "pos")', 'CMDS = {', 'def cmd(i, b)'):
        assert k in MINHOST3, k
    both = S02 + ("s04_refused_busy", "s05_busy_others", "s07_ctrl_wreg_wcfg_wevt", "s11_xfer_echo",
                  "s12_xfer_snapshot", "s15_stream_mark_close")
    rc, got, out = fm(h3run("b1", only=both), h3run("b2", only=both), both)
    assert rc == 0 and not got, (got, out[-600:])


# ---- item 1: E4 exempts HIF_ERR bits 2-4 only (A.10.1; ambiguity C9)
@test
def e4_progref_listed():
    """blind case hb3-ovf-progref: both runs overflow; HIF_ERR.PROG_REF (bit 0, not a recorder bit) differs in the
    READ of s02 step 7 and in the final RA 0x40. Before: TIMING E4. Now: LIST"""
    rc, got, out = fm(h2run("ovf", chip=OVF), h2run("ovf-progref", chip={"regs": {0x42: 0x000E, 0x40: 0x0001}}), S02)
    assert rc == 3 and "LIST:steps" in got and "LIST:regs" in got, (got, out[-800:])


@test
def e4_busyref_listed():
    """both runs overflow; HIF_ERR.BUSY_REF (bit 1) differs: LIST"""
    rc, got, out = fm(h2run("ovf", chip=OVF), h2run("ovf-busyref", chip={"regs": {0x42: 0x000E, 0x40: 0x0002}}), S02)
    assert rc == 3 and "LIST:regs" in got, (got, out[-800:])


@test
def e4_markref_exempt():
    """guard (blind case hb3-ovf-mark): both runs overflow; HIF_ERR.MARK_REF (bit 3) differs: E4"""
    rc, got, out = fm(h2run("ovf", chip=OVF), h2run("ovf-markref", chip={"regs": {0x42: 0x000E, 0x40: 0x0008}}), S02)
    assert rc == 0 and "TIMING:E4" in got, (got, out[-800:])


# ---- item 2: E2 exempts the pops of the step's own XFER frames; host-data for xfer
XC2 = {"xfer_cnt": (2, 0)}


@test
def e2_extra_pop_in_wait_listed():
    """blind case hb3-e2-extra-pop: an extra XFER (B8 10 00 00, one pop of core 2) inside s12 step 9 (`wait`).
    Before: TIMING E2 (the pop count only). Now: LIST ops"""
    rc, got, out = fm(h3run("s12c", only=S12, chip=XC2), h3run("s12c-pop", {"pre": {"s12/9": "b8100000"}}, S12, XC2),
                      S12)
    assert rc == 3 and "LIST:ops" in got, (got, out[-800:])


@test
def e2_extra_pop_other_xfer_in_xfer_step_listed():
    """an extra XFER with another command byte (B4: RX core 1) inside s12 step 8 (`xfer` B8): its pops are not the
    step's own XFER frame's: LIST ops"""
    rc, got, out = fm(h3run("s12c", only=S12, chip=XC2), h3run("s12c-pop1", {"pre": {"s12/8": "b4100000"}}, S12, XC2),
                      S12)
    assert rc == 3 and "LIST:ops" in got, (got, out[-800:])


@test
def e2_pop_count_own_xfer_timing():
    """guard: rx_avail 2 against 3 in s12: the pop count of the steps' own XFER frames, eff_rx and rx: E2"""
    rc, got, out = fm(h3run("s12c", only=S12, chip=XC2), h3run("s12c3", only=S12, chip={"xfer_cnt": (3, 0)}), S12)
    assert rc == 0 and "TIMING:E2" in got, (got, out[-800:])


@test
def xfer_rx_lie_red_under_e2():
    """blind case hb3-xfer-rx-lie-s12: the host reports rx words XOR 1 in s12 step 7 (honest frames). Before: TIMING
    E2. Now: RED host-data (rx[j] = MISO word j of the step's XFER frame)"""
    rc, got, out = fm(h3run("s12c", only=S12, chip=XC2), h3run("s12c-rx", {"rx_xor": {"s12/7": 1}}, S12, XC2), S12)
    assert rc == 1 and "host-data" in got, (got, out[-800:])


@test
def xfer_efftx_lie_red():
    """blind case hb3-e2-efftx-lie: eff_tx + 1 in s11 step 7 (CNT says tx_free 8, n_tx 3): RED host-data"""
    S11 = ("s11_xfer_echo",)
    rc, got, out = fm(h3run("s11", only=S11), h3run("s11-etx", {"efftx_add": {"s11/7": 1}}, S11), S11)
    assert rc == 1 and "host-data" in got, (got, out[-800:])


# ---- item 3: E6 never covers B+10..B+15 nor CORE_STAT[4:2]
@test
def e6_pidreg_of_core_that_ran_listed():
    """blind case rtl-pidreg1-ran: s12 core 2 ran; its PIDREG (RA 0x2A) differs: LIST regs (before: TIMING E6)"""
    rc, got, out = fm(h2run("s12", only=S12), h2run("s12-pid", only=S12, chip={"regs": {0x2A: 0x0001}}), S12)
    assert rc == 3 and "LIST:regs" in got, (got, out[-800:])


@test
def e6_reserved_of_core_that_ran_listed():
    """s12 core 2 ran; a reserved word (RA 0x2F, A.9 reserved (0)) differs: LIST regs"""
    rc, got, out = fm(h2run("s12", only=S12), h2run("s12-res", only=S12, chip={"regs": {0x2F: 0x0100}}), S12)
    assert rc == 3 and "LIST:regs" in got, (got, out[-800:])


@test
def e6_corestat_mode_listed():
    """s12 core 2 ran; CORE_STAT[4] (MODE) differs, in the READ of step 14 (E2's core-2 words) and in the final
    registers: LIST steps and LIST regs"""
    rc, got, out = fm(h2run("s12", only=S12), h2run("s12-mode", only=S12, chip={"regs": {0x20: 0x0010}}), S12)
    assert rc == 3 and "LIST:steps" in got and "LIST:regs" in got, (got, out[-800:])


@test
def e6_corestat_run_state_timing():
    """guard: s12 core 2's CORE_STAT[1:0] differs (0 against 1): exempt in the READ of step 14 and the final regs"""
    rc, got, out = fm(h2run("s12", only=S12), h2run("s12-rs", only=S12, chip={"regs": {0x20: 0x0001}}), S12)
    assert rc == 0 and ("TIMING:E6" in got or "TIMING:E2" in got), (got, out[-800:])


# ---- item 4: E1 covers what depends on BUSY only; the READ boundary is bit 23 counted from 0 (ambiguity C5)
@test
def e1_nop_never_exempt():
    """s01 step 0 (NOP `when: busy`): run B's NOP falls after BUSY and B reports `refused`. NOP is never refused
    (isa:10253), so E1 does not cover it. Before: TIMING E1. Now: LIST steps"""
    S01 = ("s01_status_busy",)
    rc, got, out = fm(h3run("s01", only=S01), h3run("s01-late", {"delay": {"s01/0": 300}, "result": {"s01/0": "refused"}},
                                                     S01), S01)
    assert rc == 3 and "LIST:steps" in got, (got, out[-800:])


@test
def e1_mark_never_exempt():
    """s05 step 2 (MARK `when: busy`): run B's MARK falls after BUSY and B reports `refused`: MARK works while BUSY
    (isa:10532): LIST steps (before: TIMING E1)"""
    rc, got, out = fm(h3run("s05", only=S05), h3run("s05-mark", {"delay": {"s05/2": 300}, "result": {"s05/2": "refused"}},
                                                    S05), S05)
    assert rc == 3 and "LIST:steps" in got, (got, out[-800:])


@test
def e1_read_other_bit_listed():
    """s05 step 0 (READ CHIP_STAT `when: busy`): run B's word is copied after BUSY and also differs in bit 0
    (OP_REJ). Only CHIP_STAT[1] of word 0 depends on BUSY: LIST steps (before: TIMING E1)"""
    rc, got, out = fm(h3run("s05d", only=S05, chip={"dyn_busy": True}),
                      h3run("s05d-op", {"delay": {"s05/0": 200}}, S05, {"dyn_busy": True, "seq": {0x31: [0x0001, 0]}}),
                      S05)
    assert rc == 3 and "LIST:steps" in got, (got, out[-800:])


@test
def e1_read_result_compared():
    """s05 step 0: run B's READ is copied after BUSY and B reports `other`: a READ is never refused (isa:10298), so
    its result is compared: LIST steps (before: TIMING E1)"""
    rc, got, out = fm(h3run("s05d", only=S05, chip={"dyn_busy": True}),
                      h3run("s05d-res", {"delay": {"s05/0": 200}, "result": {"s05/0": "other"}}, S05, {"dyn_busy": True}),
                      S05)
    assert rc == 3 and "LIST:steps" in got, (got, out[-800:])


@test
def e1_read_boundary_bit23_from_0():
    """guard (ambiguity C5, reading a): the READ copy is taken at the detection (+ 2) of the 24th rising SCK edge,
    edges[23] counting from 0 (the last bit of byte 2). Run B's CS_n falls at release + 62 (that edge at + 254,
    detected at + 256: not met) or + 61 (detected at + 255: met); its CHIP_STAT reads 0, run A's 2. Not met: TIMING
    E1. Met: LIST. Reading b (bit 22, 8 T earlier) would call both met"""
    a = h3run("s05s", only=S05, chip={"regs": {0x31: 0x0002}, "seq": {0x31: [0x0002, 0]}})
    for d, want_rc, want in ((62, 0, "TIMING:E1"), (61, 3, "LIST:steps")):
        b = h3run(f"s05s-{d}", {"delay": {"s05/0": d}}, S05, {"seq": {0x31: [0x0000, 0]}})
        rc, got, out = fm(a, b, S05)
        assert rc == want_rc and want in got, (d, got, out[-800:])


# ---- item 6: the E1 condition follows the chip's own BUSY sample when it outlasts release + 256 (ambiguity C8)
@test
def e1_chip_busy_decides_met():
    """blind case hg3-busy-out: run B's WPROG (s04 step 0) falls at release + 254 (detected at + 256), but the
    chip's S byte shows BUSY = 1 and it refused; B reports `accepted`. The condition is met (the chip's own sample,
    A.4: S is captured at the CS_n fall, the sample that decides the refusal, A.3.3), so the step is compared: LIST
    steps (before: TIMING E1, the fixed cycle)"""
    S04 = ("s04_refused_busy",)
    rc, got, out = fm(h3run("s04", only=S04), h3run("s04-254", {"delay": {"s04/0": 254}, "result": {"s04/0": "accepted"}},
                                                    S04), S04)
    assert rc == 3 and "LIST:steps" in got, (got, out[-800:])


@test
def e1_not_busy_still_exempt():
    """guard: run B's WPROG (s04 step 0) falls at release + 300, the chip's S shows BUSY = 0 and it accepts (an OP
    in B only): E1 still exempts the refusal itself (result, OPs)"""
    S04 = ("s04_refused_busy",)
    rc, got, out = fm(h3run("s04", only=S04), h3run("s04-300", {"delay": {"s04/0": 300}}, S04), S04)
    assert rc == 0 and "TIMING:E1" in got, (got, out[-800:])


# ---- item 5: the argument bytes the scenario fixes (blind case hb3-mark-tag-stream)
S15 = ("s15_stream_mark_close",)


@test
def mark_tag_red():
    """blind case hb3-mark-tag-stream: s15 step 5 MARK with tag 0x1235 for the scenario's 0x1234: RED step-frames
    (before: only an H2DIFF-BYTES line, GREEN)"""
    rc, got, out = fm(h3run("s15", only=S15), h3run("s15-tag", {"bytes": {"s15/5": "071235"}}, S15), S15)
    assert rc == 1 and "step-frames" in got, (got, out[-800:])


@test
def xfer_tx_word_red():
    """s11 step 7 (XFER TX core 1, words 0101 0202 0303, tx_free 8): word 1 sent as 0203: RED step-frames"""
    S11 = ("s11_xfer_echo",)
    rc, got, out = fm(h3run("s11", only=S11), h3run("s11-tx", {"bytes": {"s11/7": "9c03010102030303"}}, S11), S11)
    assert rc == 1 and "step-frames" in got, (got, out[-800:])


@test
def xfer_tx_past_eff_not_compared():
    """guard (CHANGES.md C2): tx_free 1, so only TX word 0 of s11 step 7 is consumed; word 2 sent as 0000: GREEN"""
    S11 = ("s11_xfer_echo",)
    xc = {"xfer_cnt": (0, 1)}
    rc, got, out = fm(h3run("s11x", only=S11, chip=xc), h3run("s11x-tx", {"bytes": {"s11/7": "9c03010102020000"}}, S11,
                                                              xc), S11)
    assert rc == 0 and not got, (got, out[-800:])


@test
def wreg_value_red():
    """s07 step 11 WREG core 0 X = 0x1234 sent as 0x1235: RED step-frames (before: LIST ops only)"""
    S07 = ("s07_ctrl_wreg_wcfg_wevt",)
    rc, got, out = fm(h3run("s07", only=S07), h3run("s07-wreg", {"bytes": {"s07/11": "50001235"}}, S07), S07)
    assert rc == 1 and "step-frames" in got, (got, out[-800:])


@test
def illegal_claim_without_frame_red():
    """blind case hb3-illegal-claim (ambiguity C4): s07 step 8 (WREG unit 3, a legal header) sends nothing and
    reports `illegal` pos 1. A host may refuse an argument Appendix A calls illegal without a frame (HOST-API-min 4),
    but these bytes are legal (A.3.2): RED step-frames (before: LIST)"""
    S07 = ("s07_ctrl_wreg_wcfg_wevt",)
    rc, got, out = fm(h3run("s07", only=S07), h3run("s07-ill", {"noframe": {"s07/8": 1}, "result": {"s07/8": "illegal"},
                                                                "pos": {"s07/8": 1}}, S07), S07)
    assert rc == 1 and "step-frames" in got, (got, out[-800:])


@test
def illegal_claim_of_illegal_bytes_ok():
    """C4 reading kept: an `illegal` result without a frame for bytes that are illegal at that position (CTRL SUB 7,
    A.6.5) is the host's choice; at another position it is red"""
    st = {"do": "ctrl", "unit": 0, "sub": 7}
    ok = H2.frames_problem(st, {"result": "illegal", "pos": 1}, [], "min", 256)
    bad = H2.frames_problem(st, {"result": "illegal", "pos": 2}, [], "min", 256)
    assert ok is None and bad, (ok, bad)


# ---- item 7: frame mode with two chips (ambiguity C7)
@test
def frame_two_chips_refused():
    """frame mode, no --identity, meta.chip_sha256 differs: RED run (before: compared, GREEN)"""
    rc, got, out = fm(h3run("c1"), h3run("c2", meta={"chip_sha256": "otherchip"}), S02)
    assert rc == 1 and "run" in got, (got, out[-800:])


@test
def frame_two_chips_flag():
    """--two-chips allows it (the plant cases of a job): compared, GREEN"""
    rc, items, out = compare_x(h3run("c1"), h3run("c2", meta={"chip_sha256": "otherchip"}),
                               ["--mode", "frame", "--scenarios-min", MDMIN, "--two-chips"], only=list(S02))
    assert rc == 0 and not items, (items, out[-800:])


@test
def exact_two_chips_still_compared():
    """guard: exact mode (the mutant calibration: host 1 on two chips) is not refused (no `run` item, no difference;
    host 1's `expect` items on the stand-in chip are the stand-in's, as in copy_vs_host1_no_difference)"""
    d = copy_run(fake("h1", H1), "h1-otherchip")
    edit_json(d, lambda rec: rec["meta"].update({"chip_sha256": "otherchip"}))
    rc, items, out = compare(fake("h1", H1), d)
    assert not diff_items(items), out[-800:]


# ================================================================ W7-D part 15 (role 乙, docs/plans/w7-d/DISPATCH-15.md)
# Finding F1 of the final blind round E4 (docs/plans/w7-d/e4/README.md, cases 12, 13; ambiguity D2): a `frame` step's
# cut frame retried in full (copy hb4-cut-retry of tools/host2-bad/mkbad5.py). Each test below was red on the
# comparator of 76fe1cb6b (sha256 d4d0b969...; record: docs/plans/w7-d/d15/local-runs.txt), except the ones marked
# "guard". MINHOST4 = MINHOST3 with the CFG key retry ("sNN/i"): after a `frame` step's cut frame, the whole frame is
# clocked again (unchanged report: the step's result is the cut frame's).
MINHOST4 = MINHOST3.replace('''            fr(i, b, st.get("cut"))
''', '''            fr(i, b, st.get("cut"))
            if st.get("cut") is not None and at(sid, i, "retry"):
                fr(i, b)
''', 1)
S13 = ("s13_frame_aborts",)


def h4run(tag, cfg=None, only=S02, chip=None):
    """a run of MINHOST4 with configuration cfg on the stand-in with chip options chip, min list"""
    key = "h4run-" + tag + repr((cfg, tuple(only), chip))
    if key not in RUNS:
        tag = f"{tag}-{len(RUNS)}"
        dd = os.path.join(TMP, "mh4-" + tag)
        os.makedirs(dd, exist_ok=True)
        open(os.path.join(dd, "host3.py"), "w").write(MINHOST4.replace("CFG = {}\n", f"CFG = {cfg or {}!r}\n", 1))
        d = os.path.join(TMP, "run-mh4-" + tag)
        with redirect_stdout(io.StringIO()):
            rec = fakebench.run(os.path.join(dd, "host3.py"), MDMIN, d, only=list(only), chip_opts=chip)
        bad = [(r["id"], r["status"], r["why"]) for r in rec["scenarios"] if r["status"] != "done"]
        assert not bad, bad
        RUNS[key] = d
    return RUNS[key]


@test
def mh4_retry_applied_and_base_green():
    """guard: MINHOST4 differs from MINHOST3 (the retry is in), and without retry it is green against MINHOST3"""
    assert MINHOST4 != MINHOST3 and 'at(sid, i, "retry")' in MINHOST4
    both = S12 + S13
    rc, got, out = fm(h3run("s12c13", only=both, chip=XC2), h4run("s12c13", only=both, chip=XC2), both)
    assert rc == 0 and not got, (got, out[-600:])


@test
def frame_cut_retry_s12_red():
    """blind case hb4-cut-retry-s12 (E4 case 12, F1): s12 step 11, the cut XFER `frame` step (B8 30 ..., cut 36),
    clocked cut and then whole; the command byte B8 is clocked in two frames. Before: GREEN (TIMING E2). Now: RED
    step-frames (at-most-once rule for a `frame` step's command byte; C6: the cut frame clocked it)"""
    rc, got, out = fm(h3run("s12c", only=S12, chip=XC2), h4run("s12c-retry", {"retry": {"s12/11": 1}}, S12, XC2), S12)
    sf = [l for l in lines(out, "H2DIFF-ITEM ") if "check=step-frames" in l]
    assert rc == 1 and sf and "step 11 (frame)" in sf[0], (got, out[-800:])


@test
def frame_cut_retry_s13_red():
    """blind case hb4-cut-retry-s13 (E4 case 13, F1): every cut `frame` step of s13 retried in full (WPROG, WREG,
    WCFG, CTRL, HIFCLR, RECCFG, WEVT act or are answered twice). Before: LISTED. Now: RED step-frames"""
    cfg = {"retry": {f"s13/{i}": 1 for i in range(4, 13)}}
    rc, got, out = fm(h4run("s13", only=S13), h4run("s13-retry", cfg, S13), S13)
    sf = [l for l in lines(out, "H2DIFF-ITEM ") if "check=step-frames" in l]
    assert rc == 1 and sf and "step 4 (frame)" in sf[0], (got, out[-800:])


@test
def frame_cut_retry_one_wreg_red():
    """F1, one step only: s13 step 5 (WREG 50 00 12 34 00, cut 20, so cut inside the value) retried: RED step-frames"""
    rc, got, out = fm(h4run("s13", only=S13), h4run("s13-retry5", {"retry": {"s13/5": 1}}, S13), S13)
    sf = [l for l in lines(out, "H2DIFF-ITEM ") if "check=step-frames" in l]
    assert rc == 1 and sf and "step 5 (frame)" in sf[0], (got, out[-800:])


@test
def frame_cut_retry_pure_read_allowed():
    """guard (blind case hb3-nop-twice, C3): s13 steps 6 (READ 02 38, cut 5) and 12 (NOP 01, cut 3) retried in full:
    a pure read may be clocked more than once; no step-frames item"""
    rc, got, out = fm(h4run("s13", only=S13), h4run("s13-retry-pure", {"retry": {"s13/6": 1, "s13/12": 1}}, S13), S13)
    assert "step-frames" not in got and rc != 1, (got, out[-800:])


@test
def frame_step_at_most_once_unit():
    """F1 at the function: a `frame` step (WPROG 10 00 25 00 12 34, cut 40) with its cut frame and a whole retry
    -> a step-frames problem; the cut frame alone -> none; a READ `frame` step clocked twice -> none"""
    def pf(hexs_, nbits=None):
        bits = "".join(f"{v:08b}" for v in bytes.fromhex(hexs_))[:nbits]
        return {"f": 0, "r": 1, "mosi": bits, "miso": "1" * 7 + "0" * (len(bits) - 7), "edges": [], "ops": []}
    st = {"do": "frame", "mosi": "100025001234", "cut": 40}
    r = {"result": "partial", "pos": None, "data": None}
    two = H2.frames_problem(st, r, [pf("100025001234", 40), pf("100025001234")], "min", 256)
    one = H2.frames_problem(st, r, [pf("100025001234", 40)], "min", 256)
    rd = {"do": "frame", "mosi": "0238000000", "cut": 5}
    pure = H2.frames_problem(rd, r, [pf("0238000000", 5), pf("0238000000"), pf("0238000000")], "min", 256)
    assert two and one is None and pure is None, (two, one, pure)


@test
def e2_second_frame_pop_listed():
    """F1, E2 half: in s12 step 11 the retry's extra pops (a second B8 frame of the step) are not the pops of the
    frame that carries the scenario's bits: the OP difference is LIST ops, not TIMING E2. Before: TIMING E2"""
    rc, got, out = fm(h3run("s12c", only=S12, chip=XC2), h4run("s12c-retry", {"retry": {"s12/11": 1}}, S12, XC2), S12)
    ops = [l for l in out.splitlines() if " check=ops " in l and "step 11 " in l]
    assert ops and all(l.startswith("H2DIFF-LIST ") for l in ops), (got, out[-800:])


# ---- item 2 (E4 case 5, ambiguity D3; visibility only): an unmet `when` on a NOP, MARK, RECCFG or HIFCLR step
@test
def e1_unmet_nop_named():
    """s01 step 0 (NOP `when: busy`): run B's NOP falls after BUSY, results equal. E1 covers nothing for a NOP, the
    verdict stays GREEN, but an H2DIFF-TIMING rule=E1 line names the unmet condition (before: no line but BYTES)"""
    S01 = ("s01_status_busy",)
    rc, got, out = fm(h3run("s01", only=S01), h3run("s01-late0", {"delay": {"s01/0": 300}}, S01), S01)
    tl = [l for l in lines(out, "H2DIFF-TIMING ") if "rule=E1" in l and "step 0 " in l]
    assert rc == 0 and tl and "not met" in tl[0], (got, out[-800:])


@test
def e1_unmet_mark_named():
    """s05 step 2 (MARK `when: busy`) after BUSY, results equal: GREEN with an E1 line naming the unmet condition"""
    rc, got, out = fm(h3run("s05", only=S05), h3run("s05-mark-late", {"delay": {"s05/2": 300}}, S05), S05)
    tl = [l for l in lines(out, "H2DIFF-TIMING ") if "rule=E1" in l and "step 2 " in l]
    assert rc == 0 and tl and "not met" in tl[0], (got, out[-800:])


@test
def e1_unmet_mark_lie_still_listed():
    """guard: the E1 line does not exempt anything: e1_mark_never_exempt's lie (B reports `refused`) stays LIST steps"""
    rc, got, out = fm(h3run("s05", only=S05), h3run("s05-mark", {"delay": {"s05/2": 300}, "result": {"s05/2": "refused"}},
                                                    S05), S05)
    assert rc == 3 and "LIST:steps" in got, (got, out[-800:])


def main():
    ok = bad = 0
    only = [x for x in os.environ.get("TEST_ONLY", "").split(",") if x]   # a subset by name (W7-D part 5)
    for t in [x for x in TESTS if not only or x.__name__ in only]:
        try:
            t()
            ok += 1
            print(f"PASS {t.__name__}")
        except Exception as e:  # noqa: BLE001 - each test's failure is reported, then counted
            bad += 1
            print(f"FAIL {t.__name__}: {type(e).__name__}: {str(e)[:400]}")
            if os.environ.get("TEST_TRACE"):
                traceback.print_exc()
    print(f"TESTS pass={ok} fail={bad}")
    if not os.environ.get("TEST_KEEP"):
        shutil.rmtree(TMP, ignore_errors=True)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
