#!/usr/bin/env python3
"""Provenance records of the W6-C5 record bench and the check a later consumer (W6-C2) runs before it accepts a tape.
Contract: docs/plans/w6-c5/README.md §11 (round 2; §6 is the round-1 record).

  provenance.py check --tape T --prov P --pins C --chip CHIP_V --bench BENCH_DIR --spec SPEC --manifest MANIFEST
                      [--run-log RAW] [--require-pass]
      prints exactly one line, 'PROV OK ...' (exit 0) or 'PROV REFUSE <reason>' (exit 1); the record's other files
      (frames.json, result.json, spec.json, probe.txt.gz, boot-container.json) are read from P's directory by the
      names in its file_names. --require-pass is accepted and has no effect (a verdict other than PASS is always
      refused). The refusal list, in check order, is §11.3 P1-P20 (P20: §12.2); what the check proves and what it does
      not is §11.1.
  provenance.py manifest --run NAME --commit C --chip CHIP_V --wrap WRAP_V --bench BENCH_DIR --records DIR --out F
      writes the verdict run's manifest (§11.5) and prints its lines."""
import argparse
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import capture  # noqa: E402
import content  # noqa: E402
import deframe  # noqa: E402
import tapedec  # noqa: E402

SCHEMA = "w6c5-prov-2"
METHODS = ("trace-port", "rdboot")
MODE_METHOD = {"STREAM": "trace-port", "BOOT": "rdboot"}
FILE_KEYS = ("pins", "tape", "frames", "result", "spec", "probe")
CONFIG_KEYS = ("cfg0", "cfg1", "W", "k_trace", "P_STREAM", "P_BOOT", "frame_pads", "trace_pads", "listen_pin",
               "period_ns", "deframe_window", "pins_mapping")
CYCLE_KEYS = ("sim_cycles", "R_sim", "origin_sim", "e", "cnt0", "words", "scheduled_checkpoints", "host_ops")
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
WORD = re.compile(r"^[0-9A-Fa-f]{1,4}$")
RUN_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
TEST_NAME = re.compile(r"^[A-Za-z0-9._+-]+$")
# the spec registry (README §12.2): test name -> sha256 of its registered spec; the checking tool's own file, read at
# every call (tests may point it elsewhere)
REGISTRY = os.path.join(HERE, "spec-registry.txt")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sha256_json(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def bench_version(bench_dir):
    """sha256 over the lines 'sha256  relpath' of every file under bench_dir (sorted; __pycache__ and *.pyc
    excluded)."""
    lines = []
    for root, dirs, files in os.walk(bench_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for fn in sorted(files):
            if fn.endswith(".pyc"):
                continue
            p = os.path.join(root, fn)
            lines.append(f"{sha256_file(p)}  {os.path.relpath(p, bench_dir)}\n")
    return hashlib.sha256("".join(sorted(lines)).encode()).hexdigest()


def make_record(test, mode, capture_method, chip_v, wrap_v, w6_commit, bench_dir, driver_version, spec, config,
                cycles, design_id, files, tools, verdict, extra=None):
    rec = {
        "schema": SCHEMA, "test": test, "mode": mode, "capture_method": capture_method,
        "chip_v": {"path": chip_v, "sha256": sha256_file(chip_v)},
        "wrap_v": {"path": wrap_v, "sha256": sha256_file(wrap_v)},
        "w6_commit": w6_commit, "bench_version": bench_version(bench_dir), "driver_version": driver_version,
        "registry_sha256": sha256_file(REGISTRY),        # W7-A3 round 4 item 1 (W6-63 (1)): the tool's spec registry
        "spec": {"sha256": sha256_json(spec), "spec": spec},
        "config": config, "cycles": cycles, "design_id": design_id,
        "files": {k: sha256_file(p) for k, p in files.items()},
        "file_names": {k: os.path.basename(p) for k, p in files.items()},
        "tools": tools, "verdict": verdict,
    }
    if extra:
        rec.update(extra)
    return rec


def read_words(path):
    """the words of a tape file (one 1-4 digit hex word per line, '#' lines and empty lines ignored); ValueError
    with the line number otherwise."""
    out = []
    with open(path) as f:
        for i, line in enumerate(f, 1):
            t = line.strip()
            if not t or t.startswith("#"):
                continue
            if not WORD.match(t):
                raise ValueError(f"line {i}: {t[:20]!r} is not one 16-bit hex word")
            out.append(int(t, 16))
    return out


def rdboot_words(pins):
    """(words, error) from the pin log's frames: the last READ 0x43 before the last RDBOOT gives REC_WCNT."""
    frames = capture.spi_frames(pins.ui, pins.uo)
    wcnt, got = None, None
    for f in frames:
        mo, mi = f["mosi"], f["miso"]
        if len(mo) >= 5 and mo[0] == 0x02 and mo[1] == 0x43 and len(mi) >= 5 and mi[1] == 0xFD:
            wcnt = (mi[3] << 8) | mi[4]
        if mo and mo[0] == 0x03:
            if wcnt is None:
                return None, "an RDBOOT frame without a READ of REC_WCNT (0x43) before it"
            if len(mi) < 4 or mi[1] != 0xFC:
                return None, "the RDBOOT frame was refused (MISO byte 1 is not 0xFC)"
            n = (len(mi) - 4) // 2
            if n < wcnt + 2:
                return None, f"the RDBOOT frame clocks {n} words, REC_WCNT is {wcnt} (+2 extra words needed)"
            ws = [(mi[4 + 2 * j] << 8) | mi[5 + 2 * j] for j in range(n)]
            if any(ws[wcnt:wcnt + 2]):
                return None, "the RDBOOT words beyond REC_WCNT are not 0x0000 (isa A.6.14)"
            got = ws[:wcnt]
    if got is None:
        return None, "no RDBOOT frame in the pin log"
    return got, None


# ------------------------------------------------------------------------------------------------- config texts (§12.4)

def mapping_text(frame_pads, trace_pads):
    """the record's config.pins_mapping, from the pads the run used (README §12.4): 'FRAME uo_out[f]' then the trace
    sources: 'TRACE[0-n] uo_out[a-b]' when TRACE[0..n] sit one each on consecutive pads a..b, else 'TRACE[m] <pads>'
    per source (several pads joined by '+', none 'no pad'). ValueError on pads that are not lists of integers."""
    def pads(ps):
        if not isinstance(ps, list) or not all(is_int(p) for p in ps):
            raise ValueError(f"pads {ps!r} are not a list of integers")
        return "+".join(f"uo_out[{p}]" for p in ps) if ps else "no pad"
    tp = {int(m): v for m, v in trace_pads.items()}
    ms = sorted(tp)
    text = f"FRAME {pads(frame_pads)}"
    if not ms:
        return text
    first = tp[ms[0]][0] if isinstance(tp[ms[0]], list) and tp[ms[0]] else None
    if (len(ms) > 1 and ms == list(range(len(ms))) and is_int(first)
            and all(tp[m] == [first + m] for m in ms)):
        return f"{text}, TRACE[0-{len(ms) - 1}] uo_out[{first}-{first + len(ms) - 1}]"
    return text + "".join(f", TRACE[{m}] {pads(tp[m])}" for m in ms)


def listen_text(pins):
    """the record's config.listen_pin, from the pin log (README §12.4): 'ui_in[4] held 0' or 'ui_in[4] held 1' when
    the pad has that value in every cycle of the log, else 'ui_in[4] driven'."""
    vals = {(u >> 4) & 1 if u >= 0 else None for u in pins.ui}
    if vals == {0}:
        return "ui_in[4] held 0"
    if vals == {1}:
        return "ui_in[4] held 1"
    return "ui_in[4] driven"


# ------------------------------------------------------------------------------------------------- registry (§12.2)

def load_registry(path=None):
    """{name: sha256} of the registry file (lines '<name> <sha256> <source>', '#' lines and empty lines ignored);
    ValueError when a line is malformed or a name is listed twice, OSError when the file cannot be read."""
    path = path or REGISTRY
    reg = {}
    with open(path) as f:
        for i, line in enumerate(f, 1):
            t = line.split()
            if not t or t[0].startswith("#"):
                continue
            if len(t) != 3 or not TEST_NAME.match(t[0]) or not HEX64.match(t[1]):
                raise ValueError(f"line {i} is not '<name> <sha256> <source>'")
            if t[0] in reg:
                raise ValueError(f"line {i}: test {t[0]!r} listed twice")
            reg[t[0]] = t[1]
    if not reg:
        raise ValueError("no test registered")
    return reg


def registry_error(spec, path=None):
    """None when the spec is the registered spec of its name (README §12.2), else why not (never raises)."""
    path = path or REGISTRY
    base = os.path.basename(path)
    try:
        reg = load_registry(path)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        return f"the spec registry {base} is not readable ({type(e).__name__}: {e})"
    name = spec.get("name") if isinstance(spec, dict) else None
    if not isinstance(name, str) or name not in reg:
        return f"test {name!r} is not a registered test (no line in the spec registry {base})"
    h = sha256_json(spec)
    if h != reg[name]:
        return (f"the spec of test {name!r} (sha256 {h}) is not the registered spec of that test (sha256 "
                f"{reg[name]}, {base})")
    return None


# ------------------------------------------------------------------------------------------------- manifest (§11.5)

def manifest_lines(run, commit, chip, wrap, bench, records):
    if not RUN_NAME.match(run or ""):
        raise ValueError(f"run name {run!r} must match {RUN_NAME.pattern}")
    return [f"RECMANIFEST run {run} commit {commit} bench_version {bench_version(bench)} chip_v {sha256_file(chip)} "
            f"wrap_v {sha256_file(wrap)} registry_sha256 {sha256_file(REGISTRY)}"] + manifest_file_lines(records)


def manifest_file_lines(records):
    """'RECMANIFEST file <test>/<file> <sha256>' for every regular file of every directory of records, sorted."""
    lines = []
    for name in sorted(os.listdir(records)):
        d = os.path.join(records, name)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            p = os.path.join(d, fn)
            if os.path.isfile(p):
                lines.append(f"RECMANIFEST file {name}/{fn} {sha256_file(p)}")
    return lines


def write_manifest(out, run, commit, chip, wrap, bench, records):
    lines = manifest_lines(run, commit, chip, wrap, bench, records)
    with open(out, "w") as f:
        f.write("# W6-C5 verdict-run manifest (docs/plans/w6-c5/README.md §11.5): sha256 of every record file as the "
                "run wrote it\n" + "".join(x + "\n" for x in lines))
    return lines


def parse_manifest(path):
    """(header dict, {test/file: sha256}, header line, file lines); ValueError when malformed."""
    hdr, hline, ent, flines = None, None, {}, []
    with open(path) as f:
        for line in f:
            line = line.rstrip("\n")
            t = line.split()
            if not t or t[0].startswith("#"):
                continue
            if t[0] != "RECMANIFEST" or len(t) < 2:
                raise ValueError(f"line {line[:60]!r} is not a RECMANIFEST line")
            if t[1] == "run":
                if hdr is not None or len(t) != 13:
                    raise ValueError("not exactly one 'RECMANIFEST run' header line of 13 fields")
                hdr = dict(zip(t[1::2], t[2::2]))
                hline = line
            elif t[1] == "file" and len(t) == 4:
                if t[2] in ent:
                    raise ValueError(f"{t[2]} listed twice")
                ent[t[2]] = t[3]
                flines.append(line)
            else:
                raise ValueError(f"line {line[:60]!r} is not a RECMANIFEST run/file line")
    if hdr is None:
        raise ValueError("no 'RECMANIFEST run' header line")
    return hdr, ent, hline, flines


# ------------------------------------------------------------------------------------------------- check (§11.3)

class Refuse(Exception):
    pass


def need(cond, what):
    if not cond:
        raise Refuse(f"malformed record: {what}")


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _record(prov):
    """P1, P2, P3: the record, its fields and types, the BOOT container."""
    try:
        with open(prov) as f:
            rec = json.load(f)
    except (OSError, ValueError) as e:
        raise Refuse(f"malformed record: not readable JSON ({type(e).__name__}: {e})")
    need(isinstance(rec, dict), "not a JSON object")
    need(rec.get("schema") == SCHEMA, f"schema {rec.get('schema')!r} is not {SCHEMA}")
    for k in ("test", "capture_method", "driver_version", "verdict"):
        need(isinstance(rec.get(k), str) and rec[k], f"{k} missing or not a string")
    need("/" not in rec["test"], "test contains '/'")
    need(rec.get("mode") in MODE_METHOD, f"mode {rec.get('mode')!r} is not STREAM or BOOT")
    for k in ("chip_v", "wrap_v"):
        v = rec.get(k)
        need(isinstance(v, dict) and isinstance(v.get("path"), str) and HEX64.match(str(v.get("sha256"))),
             f"{k} is not {{path, sha256}}")
    need(isinstance(rec.get("w6_commit"), str) and HEX40.match(rec["w6_commit"]), "w6_commit is not 40 hex digits")
    need(isinstance(rec.get("bench_version"), str) and HEX64.match(rec["bench_version"]),
         "bench_version is not 64 hex digits")
    need(isinstance(rec.get("registry_sha256"), str) and HEX64.match(rec["registry_sha256"]),
         "registry_sha256 is not 64 hex digits")                    # W7-A3 round 4 item 1
    sp = rec.get("spec")
    need(isinstance(sp, dict) and isinstance(sp.get("spec"), dict) and HEX64.match(str(sp.get("sha256"))),
         "spec is not {sha256, spec}")
    need(isinstance(sp["spec"].get("name"), str) and sp["spec"].get("mode") in MODE_METHOD,
         "spec has no name or mode")
    cfg = rec.get("config")
    need(isinstance(cfg, dict) and all(k in cfg for k in CONFIG_KEYS),
         f"config lacks {[k for k in CONFIG_KEYS if not isinstance(cfg, dict) or k not in cfg]}")
    cyc = rec.get("cycles")
    need(isinstance(cyc, dict) and all(k in cyc for k in CYCLE_KEYS),
         f"cycles lacks {[k for k in CYCLE_KEYS if not isinstance(cyc, dict) or k not in cyc]}")
    for k in CYCLE_KEYS:
        need(is_int(cyc[k]) or (k == "cnt0" and cyc[k] is None), f"cycles.{k} is not an integer")
    need(is_int(rec.get("design_id")) and 0 <= rec["design_id"] < 1 << 32, "design_id is not a 32-bit integer")
    keys = FILE_KEYS + (("boot_container",) if rec["mode"] == "BOOT" else ())
    for k in ("files", "file_names"):
        v = rec.get(k)
        need(isinstance(v, dict) and set(v) == set(keys), f"{k} keys are not {sorted(keys)}")
    for k in keys:
        need(isinstance(rec["files"][k], str) and HEX64.match(rec["files"][k]), f"files.{k} is not a sha256")
        n = rec["file_names"][k]
        need(isinstance(n, str) and n and "/" not in n and n not in (".", ".."), f"file_names.{k} is not a file name")
    need(isinstance(rec.get("tools"), dict), "tools is not an object")
    cont = None
    if rec["mode"] == "BOOT":
        need(rec.get("boot_container") == rec["file_names"]["boot_container"], "boot_container is not file_names'")
        p = os.path.join(os.path.dirname(os.path.abspath(prov)), rec["file_names"]["boot_container"])
        try:
            with open(p) as f:
                cont = json.load(f)
        except (OSError, ValueError) as e:
            raise Refuse(f"malformed record: container {rec['file_names']['boot_container']} not readable "
                         f"({type(e).__name__})")
        need(isinstance(cont, dict), "container is not an object")
        for k in ("design_id", "tape_format", "rec_cfg0_at_arm"):
            need(is_int(cont.get(k)) and 0 <= cont[k] < 1 << 32, f"container {k} is not an integer")
        need(cont["rec_cfg0_at_arm"] <= 0xFFFF, "container rec_cfg0_at_arm is not 16 bits")
        need(isinstance(cont.get("words"), list) and all(is_int(x) and 0 <= x <= 0xFFFF for x in cont["words"]),
             "container words are not 16-bit integers")
        wl = cont.get("write_log")
        need(isinstance(wl, list) and all(isinstance(e, dict) and isinstance(e.get("mosi"), list)
                                          and isinstance(e.get("miso01"), list) for e in wl),
             "container write_log is not a list of {mosi, miso01}")
    # P2
    meth = rec["capture_method"]
    if meth not in METHODS:
        raise Refuse(f"capture method '{meth}' is not one of {METHODS}: not a tape taken from this bench's pins")
    if MODE_METHOD[rec["mode"]] != meth:
        raise Refuse(f"capture method {meth} does not fit mode {rec['mode']} (STREAM: trace-port, BOOT: rdboot)")
    # P3
    want = f"RECVERDICT PASS {sp['spec']['name']}:"
    if not rec["verdict"].startswith(want):
        raise Refuse(f"recorded verdict is not '{want} ...': {rec['verdict'][:80]!r}")
    return rec, cont


def _config(rec):
    """P4."""
    cfg = rec["config"]
    W, k = cfg["W"], cfg["k_trace"]
    need(W in (1, 2, 4) and is_int(W), f"config W {W!r} is not 1, 2 or 4")
    need(is_int(k) and 0 <= k <= 7, f"config k_trace {k!r} is not 0-7")
    for key in ("cfg0", "cfg1"):
        need(is_int(cfg[key]) and 0 <= cfg[key] <= 0xFFFF, f"config {key} is not 16 bits")
    for key in ("P_STREAM", "P_BOOT", "period_ns"):
        need(is_int(cfg[key]), f"config {key} is not an integer")
    pad = lambda p: is_int(p) and 0 <= p <= 6  # noqa: E731
    fp = cfg["frame_pads"]
    need(isinstance(fp, list) and fp and all(pad(p) for p in fp), "config frame_pads: FRAME on no pad or a pad "
         "outside uo_out[0-6]")
    tp = cfg["trace_pads"]
    need(isinstance(tp, dict) and all(isinstance(m, str) and m.isdigit() and int(m) <= 3 for m in tp),
         "config trace_pads is not {'m': [pads]} with m 0-3")
    for m, ps in tp.items():
        need(isinstance(ps, list) and all(pad(p) for p in ps), f"config trace_pads TRACE[{m}]: a pad outside uo_out[0-6]")
    for m in range(W):
        need(isinstance(tp.get(str(m)), list) and tp[str(m)], f"config trace_pads: TRACE[{m}] (m < W = {W}) on no pad")
    win = cfg["deframe_window"]
    if rec["mode"] == "STREAM":
        need(isinstance(win, list) and len(win) == 2 and is_int(win[0]) and (win[1] is None or is_int(win[1])),
             "config deframe_window is not [int, int or null]")
    else:
        need(win is None, "config deframe_window of a BOOT record is not null")
    c0 = cfg["cfg0"]
    f = {"TRACE_W": (c0 >> 1) & 3, "k_trace": (c0 >> 3) & 7, "P_STREAM": ((c0 >> 6) & 7) + 8,
         "P_BOOT": ((c0 >> 9) & 7) + 8}
    if c0 >> 12:
        raise Refuse(f"config: REC_CFG0 0x{c0:04X} has bits [15:12] set (isa A.10.3)")
    if f["TRACE_W"] == 3:
        raise Refuse(f"config: REC_CFG0 0x{c0:04X} has TRACE_W 3 (illegal, isa A.10.3)")
    if rec["capture_method"] == "trace-port" and not c0 & 1:
        raise Refuse(f"config: REC_CFG0 0x{c0:04X} has TRACE_EN = 0 for a trace-port tape")
    for key, val in (("W", (1, 2, 4)[f["TRACE_W"]]), ("k_trace", f["k_trace"]), ("P_STREAM", f["P_STREAM"]),
                     ("P_BOOT", f["P_BOOT"])):
        if cfg[key] != val:
            raise Refuse(f"config: {key} {cfg[key]} differs from REC_CFG0 0x{c0:04X} ({key} {val}, isa A.10.3)")
    want = mapping_text(fp, tp)                                  # round 3 (W6-58 (4)): the text of the pads
    if cfg["pins_mapping"] != want:
        raise Refuse(f"config: pins_mapping {str(cfg['pins_mapping'])[:80]!r} is not the mapping of the record's "
                     f"frame_pads and trace_pads, {want!r}")


def _files(rec, prov, tape, pins):
    d = os.path.dirname(os.path.abspath(prov))
    out = {k: os.path.join(d, n) for k, n in rec["file_names"].items()}
    out["tape"], out["pins"] = tape, pins
    out["provenance"] = prov
    return out


def _manifest(rec, files, manifest, run_log):
    """P5."""
    if not manifest:
        raise Refuse("manifest: none given (a record is accepted only against its verdict run's manifest, §11.5)")
    try:
        hdr, ent, hline, flines = parse_manifest(manifest)
    except OSError as e:
        raise Refuse(f"manifest: not readable ({e})")
    except ValueError as e:
        raise Refuse(f"manifest: {e}")
    for key, val in (("commit", rec["w6_commit"]), ("bench_version", rec["bench_version"]),
                     ("chip_v", rec["chip_v"]["sha256"]), ("wrap_v", rec["wrap_v"]["sha256"]),
                     ("registry_sha256", rec["registry_sha256"])):
        if hdr.get(key) != val:
            raise Refuse(f"manifest: header {key} {hdr.get(key)} differs from the record's {val}")
    test = rec["test"]
    names = [("provenance", "provenance.json")] + sorted(rec["file_names"].items())
    for k, n in names:
        key = f"{test}/{n if k != 'provenance' else os.path.basename(files['provenance'])}"
        if key not in ent:
            raise Refuse(f"manifest: {key} is not listed (run {hdr['run']})")
        try:
            h = sha256_file(files[k])
        except OSError as e:
            raise Refuse(f"manifest: {key}: file not readable ({e})")
        if h != ent[key]:
            raise Refuse(f"manifest: {key} sha256 {h} differs from the manifest's {ent[key]} "
                         f"(run {hdr['run']})")
    if run_log:
        try:
            with open(run_log, errors="replace") as f:
                log = set(x.rstrip("\n") for x in f)
        except OSError as e:
            raise Refuse(f"run log: not readable ({e})")
        if hline not in log:
            raise Refuse("run log: the manifest's header line is not a line of the run log")
        for x in flines:
            if x.split()[2].startswith(test + "/") and x not in log:
                raise Refuse(f"run log: manifest line '{x[:60]}…' is not a line of the run log")
        if not any(x.startswith("bm-run: container rc=0 ") and x.split()[-1] == f"name={hdr['run']}" for x in log):
            raise Refuse(f"run log: no line 'bm-run: container rc=0 ... name={hdr['run']}'")
    return hdr["run"]


def _hashes(rec, files, chip, bench):
    """P6."""
    for k in sorted(rec["file_names"]):
        try:
            h = sha256_file(files[k])
        except OSError as e:
            raise Refuse(f"file not readable: {k} ({e})")
        if h != rec["files"][k]:
            raise Refuse(f"{k} sha256 {h} differs from the provenance record's {rec['files'][k]}")
    try:
        h = sha256_file(chip)
    except OSError as e:
        raise Refuse(f"file not readable: chip.v ({e})")
    if h != rec["chip_v"]["sha256"]:
        raise Refuse(f"chip.v sha256 {h} differs from the record's {rec['chip_v']['sha256']}")
    bv = bench_version(bench)
    if bv != rec["bench_version"]:
        raise Refuse(f"bench version {bv} differs from the record's {rec['bench_version']}")


def _spec(rec, spec):
    """P7."""
    if not spec:
        raise Refuse("spec: no spec file given")
    try:
        with open(spec) as f:
            sp = json.load(f)
    except (OSError, ValueError) as e:
        raise Refuse(f"spec: the spec file is not readable JSON ({type(e).__name__})")
    emb = rec["spec"]["spec"]
    if sp != emb:
        raise Refuse("spec: the given spec file is not the record's spec")
    if sha256_json(emb) != rec["spec"]["sha256"]:
        raise Refuse("spec: the record's spec sha256 is not the sha256 of its spec")
    name, smode, test, mode = sp["name"], sp["mode"], rec["test"], rec["mode"]
    if not ((test == name and mode == smode) or (test == name + "-stream" and smode == "BOOT" and mode == "STREAM")):
        raise Refuse(f"spec: record test {test!r} mode {mode} is not the spec's {name!r} mode {smode}")
    cfg = rec["config"]
    for k in ("W", "k_trace", "cfg0", "cfg1", "frame_pads", "trace_pads"):
        if cfg[k] != sp.get(k):
            raise Refuse(f"spec: config {k} {cfg[k]!r} differs from the spec's {sp.get(k)!r}")
    return sp


def _check(tape, prov, pins, chip, bench, spec, manifest, run_log):
    rec, cont = _record(prov)                                                    # P1-P3
    _config(rec)                                                                 # P4
    files = _files(rec, prov, tape, pins)
    run = _manifest(rec, files, manifest, run_log)                               # P5
    _hashes(rec, files, chip, bench)                                             # P6
    sp = _spec(rec, spec)                                                        # P7
    try:                                                                         # P8
        words = read_words(tape)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise Refuse(f"tape not readable: {e}")
    try:                                                                         # P9
        p = capture.read_pins(pins)
    except (OSError, EOFError, ValueError, UnicodeDecodeError) as e:
        raise Refuse(f"capture unreadable: {type(e).__name__}: {e}")
    host, err = content.host_rule(sp)                                            # P10 (W7-A3: the spec's host
    if err:                                                                      # frame rule, README §2 of
        raise Refuse(err)                                                        # docs/plans/w7-a3)
    frames, err = content.pin_frames(p, host)
    if err:
        raise Refuse(err)
    try:
        with open(files["frames"]) as f:
            fj = json.load(f)
    except (OSError, ValueError) as e:
        raise Refuse(f"frames.json: not readable JSON ({type(e).__name__})")
    err = content.frames_json_error(fj, frames)
    if err:
        raise Refuse(err)
    marks, saved, err = content.match_spec(sp, frames)                           # P11
    if err:
        raise Refuse(err)
    R, r, err = content.reset_R(p)                                               # P12
    if err:
        raise Refuse(f"R: {err}")
    cyc, cfg = rec["cycles"], rec["config"]
    if cyc["R_sim"] != R:
        raise Refuse(f"R: the record's cycles.R_sim {cyc['R_sim']}, the pin log gives R = {R} (rst_n released in "
                     f"sim cycle {r}, R = r + 2)")
    boot = rec["mode"] == "BOOT"                                                 # P13
    if boot:
        if "arm" not in marks:
            raise Refuse("spec: the spec marks no ARM frame ('arm')")
        armf = frames[marks["arm"]]
        start = armf["first"]
    else:
        start = frames[marks["map"]]["first"] if "map" in marks else 0
        stop = frames[marks["unmap"]]["first"] if "unmap" in marks else None
    c0, c1, err = content.reccfg_before(frames, start)
    if err:
        raise Refuse(f"RECCFG: {err} (the tape's start frame)")
    if (c0, c1) != (cfg["cfg0"], cfg["cfg1"]):
        raise Refuse(f"RECCFG: the last RECCFG before the tape wrote 0x{c0:04X} 0x{c1:04X}, the record's cfg0/cfg1 are "
                     f"0x{cfg['cfg0']:04X} 0x{cfg['cfg1']:04X}")
    close = next((f["first"] for f in frames if content.accepted(f, 0x08) and f["first"] >= start), p.n)
    inside = content.reccfg_inside(frames, start, close)
    if inside:
        raise Refuse(f"RECCFG: an accepted RECCFG in sim cycle {inside['first']} lies inside the tape")
    if not boot:                                                                 # P14
        win = [start, stop]
        if cfg["deframe_window"] != win:
            raise Refuse(f"the capture does not give this tape: the record's deframe window {cfg['deframe_window']} "
                         f"is not {win} (the spec's map and unmap frames)")
        tp = {int(m): v for m, v in cfg["trace_pads"].items()}
        dr = deframe.deframe(p.uo, cfg["W"], cfg["k_trace"], cfg["frame_pads"], tp, start=win[0], end=win[1])
        if dr.errors:
            raise Refuse(f"the capture does not deframe: {dr.errors[0]}")
        got = dr.words
    else:
        got, err = rdboot_words(p)
        if err:
            raise Refuse(f"the capture does not give a BOOT tape: {err}")
    if got != words:
        i = next((j for j in range(min(len(got), len(words))) if got[j] != words[j]), min(len(got), len(words)))
        raise Refuse(f"the capture does not give this tape: first difference at word {i} ({len(got)} words from the "
                     f"capture, {len(words)} in the tape)")
    if boot:                                                                     # P15
        if cont["tape_format"] != 1:
            raise Refuse(f"tape does not decode: the container's TAPE_FORMAT {cont['tape_format']}; the decoder knows "
                         f"TAPE_FORMAT 1 only (tape C1 L688)")
        p_boot = ((cont["rec_cfg0_at_arm"] >> 9) & 7) + 8
    else:
        p_boot = None
    try:
        tapes = tapedec.decode(words, p_boot=p_boot)
    except tapedec.TapeError as e:
        raise Refuse(f"tape does not decode: {e}")
    if len(tapes) != 1 or tapes[0].e is None:
        raise Refuse(f"tape: not one complete tape ({len(tapes)} tapes, last "
                     f"{'truncated' if tapes and tapes[-1].e is None else 'complete'})")
    t = tapes[0]
    if t.kind != rec["mode"]:
        raise Refuse(f"tape: kind {t.kind}, record mode {rec['mode']}")
    if t.overflow is not None or t.reason != 0:
        raise Refuse(f"tape: OVERFLOW in cycle {t.overflow}, TAPE_END reason {t.reason} (RECVERDICT needs neither)")
    ids, err = content.read_answer(frames, 0x38, 2)                              # P16
    if err:
        raise Refuse("no READ of the design ID (0x38/0x39) in the pin log")
    did = (ids[0] << 16) | ids[1]
    if not boot and t.design_id != did:
        raise Refuse(f"design ID: the tape's RESET ID 0x{t.design_id:08X} is not the chip's READ 0x38/0x39 answer "
                     f"0x{did:08X} in the pin log")
    if rec["design_id"] != did:
        raise Refuse(f"design ID: the record's 0x{rec['design_id']:08X} is not the chip's READ 0x38/0x39 answer "
                     f"0x{did:08X} in the pin log")
    if boot:
        if cont["design_id"] != did:
            raise Refuse(f"design ID: the container's 0x{cont['design_id']:08X} is not the chip's READ 0x38/0x39 "
                         f"answer 0x{did:08X} in the pin log")
        rd, err = content.read_answer(frames, 0x44, 1, before=start)              # P17
        if err:
            raise Refuse(f"container: {err} (REC_CFG0 before ARM)")
        err = content.container_error(cont, words, frames, r, rd[0], c0, cfg["cfg0"])
        if err:
            raise Refuse(err)
    origin = R + t.cnt0 if boot else R                                           # P18
    err = content.tape_content(t, origin, p, frames, -2 if boot else 2)
    if err:
        raise Refuse(f"content: {err}")
    if all(((f["mosi"][3] << 8) | f["mosi"][4]) == 0 for f in frames if content.accepted(f, 0x05)
           and len(f["mosi"]) == 5):
        if t.pairs or (boot and t.pair0):
            raise Refuse(f"content: PAIR setting on the tape (ARM 0x{t.pair0:03X}, PAIR records {t.pairs}) while "
                         f"every RECCFG wrote REC_CFG1 = 0")
    if boot and not armf["first"] <= origin <= armf["end"]:
        raise Refuse(f"content: b = sim cycle {origin} (R + CNT(b) {t.cnt0}) is not inside the ARM frame "
                     f"[{armf['first']}, {armf['end']}]")
    for key, val in (("e", t.e), ("words", len(words)), ("origin_sim", origin), ("cnt0", t.cnt0),         # P19
                     ("sim_cycles", p.n), ("scheduled_checkpoints", len(t.cps)), ("host_ops", len(t.ops))):
        if cyc[key] != val:
            raise Refuse(f"record cycles: {key} {cyc[key]} is not the tape's / pin log's {val}")
    lt = listen_text(p)                                                          # round 3 (W6-58 (4))
    if cfg["listen_pin"] != lt:
        raise Refuse(f"record config: listen_pin {str(cfg['listen_pin'])[:60]!r} is not the pin log's {lt!r}")
    try:                                                                         # P20, W7-A3 round 4 item 1
        hreg = sha256_file(REGISTRY)
    except OSError as e:
        raise Refuse(f"registry: the running tool's spec registry is not readable ({e})")
    if rec["registry_sha256"] != hreg:
        raise Refuse(f"registry: the record's registry_sha256 {rec['registry_sha256']} is not the sha256 of the running "
                     f"tool's spec registry {os.path.basename(REGISTRY)}, {hreg}")
    err = registry_error(sp)                                                     # P20 (round 3, V34)
    if err:
        raise Refuse(f"registry: {err}")
    return (f"{rec['test']} {t.kind} {len(words)} words e={t.e} capture={rec['capture_method']} "
            f"chip={rec['chip_v']['sha256'][:12]} commit={rec['w6_commit'][:12]} run={run}")


def check(tape, prov, pins, chip, bench, spec=None, manifest=None, run_log=None, require_pass=True):
    """(True, 'summary') or (False, 'reason'); never raises. require_pass has no effect (round 2: always)."""
    try:
        return True, _check(tape, prov, pins, chip, bench, spec, manifest, run_log)
    except Refuse as e:
        return False, str(e)
    except Exception as e:                                       # noqa: BLE001  fail-closed (§11.2)
        return False, f"check error: {type(e).__name__}: {e}"


def main(argv):
    ap = argparse.ArgumentParser(description="W6-C5 provenance records: check a tape, write a manifest")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    for k in ("--tape", "--prov", "--pins", "--chip", "--bench"):
        c.add_argument(k, required=True)
    # round 3 (README §11.2; H10, H11): --spec and --manifest omitted or empty are refusals (P7, P5), not usage errors
    c.add_argument("--spec", help="the test's spec file; omitted or empty: PROV REFUSE spec: no spec file given (P7)")
    c.add_argument("--manifest", help="the verdict run's manifest; omitted or empty: PROV REFUSE manifest: none given "
                                      "(P5)")
    c.add_argument("--run-log")
    c.add_argument("--require-pass", action="store_true", help="no effect since round 2 (PASS is always required)")
    m = sub.add_parser("manifest")
    for k in ("--run", "--commit", "--chip", "--wrap", "--bench", "--records", "--out"):
        m.add_argument(k, required=True)
    a = ap.parse_args(argv)
    if a.cmd == "manifest":
        for line in write_manifest(a.out, a.run, a.commit, a.chip, a.wrap, a.bench, a.records):
            print(line)
        return 0
    ok, msg = check(a.tape, a.prov, a.pins, a.chip, a.bench, a.spec, a.manifest, a.run_log, a.require_pass)
    print(("PROV OK " if ok else "PROV REFUSE ") + msg.replace("\n", " "))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
