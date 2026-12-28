#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recovery/removal STA step of G-B (design v1 section 3.11 and section 7 G-B). Python standard library only.

LibreLane 3.1.0.dev3 does not report recovery/removal on their own. This step runs OpenSTA (the `sta`
binary of the pinned LibreLane image) with tools/gates/rr_sta.tcl on a finished run, one process per
corner, and writes a protoemu-rr-v1 report that tools/gates/gate_b.py reads (--recovery-removal).

  rr_sta.py prepare --run-dir RUN --out DIR [--inject recovery:NS | removal:NS]
      From RUN/resolved.json and the last *-openroad-stapostpnr/state_in.json: per corner the standard-cell,
      io and macro liberties (the same selection LibreLane makes: CELL_LIBS[corner] + MACROS lib entries whose
      pattern matches the corner), RUN/final/nl/<top>.nl.v, RUN/final/sdc/<top>.sdc and the final SPEF whose
      pattern matches the corner. Writes DIR/<corner>.vars.tcl (read by rr_sta.tcl) and DIR/<corner>.async.txt:
      every "<cell> <pin> <clock pin>" whose liberty has a recovery arc (timing_type recovery_*).
  (the caller runs: RR_VARS=DIR/<corner>.vars.tcl sta -no_splash -exit rr_sta.tcl > DIR/<corner>.log)
  rr_sta.py collect --run-dir RUN --dir DIR --out RR.json --expect clean|recovery|removal
      Parses DIR/<corner>.log for every STA corner of the run and writes the report. Exit 0 when:
        clean     no problem, no injection, 0 recovery and 0 removal violations at every corner ("RR PASS");
        recovery  every corner's log has a successful injection of that kind and >= 1 violation of that kind
        removal   ("RR NEGATIVE CONTROL RED"): the negative control the step must turn red on.
      Otherwise exit 1 ("RR FAIL" / "RR NEGATIVE CONTROL NOT RED"); unreadable inputs exit 2.

Per corner, problems (any one fails a clean report):
  - the log is incomplete (no RR-END), names another corner, or checks_enabled is not 1;
  - an asynchronous pin that is undriven or missing; a signal-driven asynchronous pin that is not an
    endpoint of both the recovery and the removal report ("untimed"); an endpoint that is not an
    asynchronous pin of the netlist; a row whose (MET)/(VIOLATED) does not match the sign of its slack;
  - without injection: the corner's worst setup / hold slack from the same STA session differs from
    LibreLane's timing__setup__ws__corner / timing__hold__ws__corner by more than 1e-4 ns (the inputs are
    then not the ones LibreLane timed).
Asynchronous pins driven by a tie cell (const) have no recovery/removal check and are only counted."""
import argparse
import fnmatch
import glob
import hashlib
import json
import os
import re
import sys

FORMAT = "protoemu-rr-v1"
WS_TOL = 1e-4


class InputError(Exception):
    pass


# ---------------------------------------------------------------------------------------------- liberty

_TOK = re.compile(r'"(?:[^"\\]|\\.)*"|[A-Za-z0-9_.!&|*+\'\-\[\]]+|[(){}:;,]')


def _groups(toks, i, end):
    """Direct children of a group body toks[i:end): ('attr', name, value) | ('group', name, args, b0, b1)."""
    while i < end:
        t = toks[i]
        if t in ("}", ";", ","):
            i += 1
            continue
        if i + 1 < end and toks[i + 1] == ":":
            k = i + 2
            val = []
            while k < end and toks[k] not in (";", "}"):
                val.append(toks[k].strip('"'))
                k += 1
            yield ("attr", t, " ".join(val))
            i = k + 1 if k < end and toks[k] == ";" else k
        elif i + 1 < end and toks[i + 1] == "(":
            k = i + 2
            args = []
            while k < end and toks[k] != ")":
                if toks[k] != ",":
                    args.append(toks[k].strip('"'))
                k += 1
            k += 1
            if k < end and toks[k] == "{":
                depth, j = 0, k
                while j < end:
                    if toks[j] == "{":
                        depth += 1
                    elif toks[j] == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                yield ("group", t, args, k + 1, j)
                i = j + 1
            else:
                i = k
        else:
            i += 1


def scan_liberty(text):
    """[(cell, pin, related clock pin)] for every pin of a top-level cell with a recovery timing arc."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"\\\s*\n", " ", text)
    toks = _TOK.findall(text)
    out = set()
    for lib in _groups(toks, 0, len(toks)):
        if lib[0] != "group" or lib[1] != "library":
            continue
        for cell in _groups(toks, lib[3], lib[4]):
            if cell[0] != "group" or cell[1] != "cell":
                continue
            for pin in _groups(toks, cell[3], cell[4]):
                if pin[0] != "group" or pin[1] != "pin":
                    continue
                for tg in _groups(toks, pin[3], pin[4]):
                    if tg[0] != "group" or tg[1] != "timing":
                        continue
                    attrs = {a[1]: a[2] for a in _groups(toks, tg[3], tg[4]) if a[0] == "attr"}
                    if attrs.get("timing_type", "").startswith("recovery_") and attrs.get("related_pin"):
                        for p in pin[2]:
                            out.add((cell[2][0], p, attrs["related_pin"].split()[0]))
    return sorted(out)


# ---------------------------------------------------------------------------------------------- inputs

def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise InputError(f"cannot read {path}: {e}")


def _need(path):
    if not os.path.isfile(path):
        raise InputError(f"missing {path}")
    return path


def resolve(run_dir):
    cfg = _read_json(os.path.join(run_dir, "resolved.json"))
    top = cfg["DESIGN_NAME"]
    corners = list(cfg["STA_CORNERS"])
    sta_dirs = sorted(glob.glob(os.path.join(run_dir, "*-openroad-stapostpnr")),
                      key=lambda d: int(os.path.basename(d).split("-")[0]))
    if not sta_dirs:
        raise InputError(f"no *-openroad-stapostpnr step in {run_dir}")
    state = _read_json(os.path.join(sta_dirs[-1], "state_in.json"))
    spef_patterns = state.get("spef") or {}
    r = {"top": top, "corners": corners, "run_dir": run_dir,
         "nl": _need(os.path.join(run_dir, "final", "nl", f"{top}.nl.v")),
         "sdc": _need(os.path.join(run_dir, "final", "sdc", f"{top}.sdc")),
         "spef": {}, "libs": {}, "clock_period": cfg.get("CLOCK_PERIOD"),
         "tie_cells": [cfg[k].split("/")[0] for k in ("SYNTH_TIEHI_CELL", "SYNTH_TIELO_CELL") if cfg.get(k)]}
    for c in corners:
        hits = [p for pat, p in spef_patterns.items() if fnmatch.fnmatch(c, pat)]
        if len(hits) != 1:
            raise InputError(f"corner {c}: {len(hits)} SPEF patterns in the STA state match (need 1): {spef_patterns}")
        rc = os.path.basename(os.path.dirname(hits[0]))
        r["spef"][c] = _need(os.path.join(run_dir, "final", "spef", rc, os.path.basename(hits[0])))
        libs = list(cfg["CELL_LIBS"].get(c) or [])
        if not libs:
            raise InputError(f"corner {c}: no CELL_LIBS entry")
        for mname, m in sorted((cfg.get("MACROS") or {}).items()):
            ml = [p for pat, ps in (m.get("lib") or {}).items() if fnmatch.fnmatch(c, pat) for p in ps]
            if not ml:
                raise InputError(f"corner {c}: macro {mname} has no liberty for this corner")
            libs += ml
        r["libs"][c] = libs
    return r


def _tcl_list(items):
    return "[list " + " ".join("{" + i + "}" for i in items) + "]"


def prepare(run_dir, out_dir, inject=None, max_paths=1000000):
    r = resolve(run_dir)
    os.makedirs(out_dir, exist_ok=True)
    mode, ns = inject if inject else ("", "")
    for c in r["corners"]:
        arcs = set()
        for lib in r["libs"][c]:
            try:
                with open(lib, encoding="utf-8", errors="replace") as f:
                    arcs.update(scan_liberty(f.read()))
            except OSError as e:
                raise InputError(f"cannot read liberty {lib}: {e}")
        apath = os.path.join(out_dir, c + ".async.txt")
        with open(apath, "w") as f:
            f.write("".join(f"{a} {b} {k}\n" for a, b, k in sorted(arcs)))
        with open(os.path.join(out_dir, c + ".vars.tcl"), "w") as f:
            f.write(f"# written by tools/gates/rr_sta.py prepare for {run_dir}\n"
                    f"set ::rr(corner) {{{c}}}\n"
                    f"set ::rr(libs) {_tcl_list(r['libs'][c])}\n"
                    f"set ::rr(nl) {{{r['nl']}}}\n"
                    f"set ::rr(top) {{{r['top']}}}\n"
                    f"set ::rr(sdc) {{{r['sdc']}}}\n"
                    f"set ::rr(spef) {{{r['spef'][c]}}}\n"
                    f"set ::rr(async_file) {{{os.path.abspath(apath)}}}\n"
                    f"set ::rr(tie_cells) {_tcl_list(r['tie_cells'])}\n"
                    f"set ::rr(inject_mode) {{{mode}}}\n"
                    f"set ::rr(inject_ns) {{{ns}}}\n"
                    f"set ::rr(max_paths) {{{max_paths}}}\n")
    return r


# ---------------------------------------------------------------------------------------------- parsing

_ROW = re.compile(r"^(\S+) \(([^)]*)\)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?) \((MET|VIOLATED)\)\s*$")


def parse_log(text):
    p = {"corner": None, "sta_version": None, "checks_enabled": None, "complete": False, "async_pins": {},
         "async_count": None, "recovery": {}, "removal": {}, "ws_setup": None, "ws_hold": None, "inject": None,
         "inject_failed": False, "problems": []}
    section = None
    for line in text.splitlines():
        s = line.rstrip()
        if s.startswith("RR-META "):
            f = s.split()
            kv = dict(zip(f[1::2], f[2::2]))
            p["corner"], p["sta_version"] = kv.get("corner"), kv.get("sta_version")
            try:
                p["checks_enabled"] = int(kv.get("checks_enabled", ""))
            except ValueError:
                p["checks_enabled"] = None
        elif s.startswith("RR-ASYNC-PIN "):
            f = s.split()
            if len(f) == 3:
                p["async_pins"][f[1]] = f[2]
        elif s.startswith("RR-ASYNC-COUNT "):
            p["async_count"] = int(s.split()[1])
        elif s.startswith("RR-INJECT "):
            m = re.match(r"^RR-INJECT (\S+) (\S+) -> (\S+) (\S+) endpoint (\S+)$", s)
            if m:
                p["inject"] = {"mode": m.group(1), "from": m.group(2), "to": m.group(3), "ns": float(m.group(4)),
                               "endpoint": m.group(5)}
            else:
                p["inject_failed"] = True
                p["inject"] = {"mode": s.split()[1], "failed": s}
        elif s.startswith("RR-SECTION "):
            section = s.split()[1]
        elif s.startswith("RR-WS "):
            f = s.split()
            p["ws_setup" if f[1] == "setup" else "ws_hold"] = float(f[2])
        elif s == "RR-END":
            p["complete"] = True
        elif section in ("recovery", "removal"):
            m = _ROW.match(s)
            if not m:
                continue
            ep, slack, flag = m.group(1), float(m.group(5)), m.group(6)
            if (flag == "VIOLATED") != (slack < 0):
                p["problems"].append(f"{section} row {ep}: slack {slack} marked ({flag})")
            rows = p[section]
            rows[ep] = min(slack, rows.get(ep, slack))
    return p


def corner_entry(parsed, corner, metrics):
    """(protoemu-rr-v1 corner entry, problems) for one corner's parsed log."""
    problems = list(parsed["problems"])
    if parsed["corner"] != corner:
        problems.append(f"log is for corner {parsed['corner']!r}, expected {corner!r}")
    if not parsed["complete"]:
        problems.append("log incomplete: no RR-END line (STA stopped early?)")
    if parsed["checks_enabled"] != 1:
        problems.append(f"checks_enabled = {parsed['checks_enabled']!r} (recovery/removal checks must be on)")
    pins = parsed["async_pins"]
    if parsed["async_count"] is not None and parsed["async_count"] != len(pins):
        problems.append(f"RR-ASYNC-COUNT {parsed['async_count']} != {len(pins)} RR-ASYNC-PIN lines")
    signal = sorted(k for k, v in pins.items() if v == "signal")
    const = [k for k, v in pins.items() if v == "const"]
    for k, v in sorted(pins.items()):
        if v not in ("signal", "const"):
            problems.append(f"asynchronous pin {k} is {v}")
    rec, rem = parsed["recovery"], parsed["removal"]
    untimed = [k for k in signal if k not in rec or k not in rem]
    if untimed:
        problems.append(f"{len(untimed)} untimed asynchronous pin(s) (no recovery or no removal check): "
                        + ", ".join(untimed[:10]) + (" ..." if len(untimed) > 10 else ""))
    for sec, rows in (("recovery", rec), ("removal", rem)):
        extra = sorted(k for k in rows if k not in pins)
        if extra:
            problems.append(f"{sec} endpoint(s) that are not asynchronous pins of the netlist: " + ", ".join(extra[:10]))
    if not signal:
        problems.append("no signal-driven asynchronous pins")
    inj = parsed["inject"]
    if inj is None:
        for kind, ws in (("setup", parsed["ws_setup"]), ("hold", parsed["ws_hold"])):
            key = f"timing__{kind}__ws__corner:{corner}"
            ref = metrics.get(key)
            if ws is None:
                problems.append(f"no RR-WS {kind} line")
            elif not isinstance(ref, (int, float)) or isinstance(ref, bool):
                problems.append(f"metrics has no numeric {key}")
            elif abs(ws - ref) > WS_TOL:
                problems.append(f"{kind} worst slack {ws} from this STA != LibreLane {key} = {ref} "
                                "(the inputs are not the ones LibreLane timed)")
    entry = {
        "recovery_vio_count": sum(1 for v in rec.values() if v < 0),
        "removal_vio_count": sum(1 for v in rem.values() if v < 0),
        "recovery_ws": min(rec.values()) if rec else None,
        "removal_ws": min(rem.values()) if rem else None,
        "checks_enabled": parsed["checks_enabled"],
        "async_pins": len(signal),
        "async_pins_const": len(const),
        "recovery_endpoints": sum(1 for k in rec if k in pins),
        "removal_endpoints": sum(1 for k in rem if k in pins),
        "untimed_async_pins": untimed,
        "setup_ws_sta": parsed["ws_setup"],
        "hold_ws_sta": parsed["ws_hold"],
        "sta_version": parsed["sta_version"],
    }
    return entry, problems


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def collect(run_dir, log_dir):
    """(protoemu-rr-v1 report, problems). Problems are prefixed with the corner."""
    cfg = _read_json(os.path.join(run_dir, "resolved.json"))
    mpath = os.path.join(run_dir, "final", "metrics.json")
    metrics = _read_json(mpath)
    rep = {"format": FORMAT, "run_dir": os.path.abspath(run_dir), "metrics_sha256": _sha(mpath), "inject": None,
           "corners": {}}
    problems, injects = [], {}
    for c in cfg["STA_CORNERS"]:
        lp = os.path.join(log_dir, c + ".log")
        try:
            with open(lp, encoding="utf-8", errors="replace") as f:
                parsed = parse_log(f.read())
        except OSError as e:
            problems.append(f"{c}: cannot read {lp}: {e}")
            continue
        entry, pr = corner_entry(parsed, c, metrics)
        rep["corners"][c] = entry
        problems += [f"{c}: {x}" for x in pr]
        injects[c] = parsed["inject"]
    kinds = {json.dumps(v and {"mode": v.get("mode"), "ns": v.get("ns")}, sort_keys=True) for v in injects.values()}
    if len(kinds) > 1:
        problems.append(f"inject differs between corners: {injects}")
    if any(v is not None for v in injects.values()):
        rep["inject"] = {c: v for c, v in injects.items()}
        rep["inject"]["mode"] = next(v["mode"] for v in injects.values() if v)
    return rep, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("prepare")
    a1.add_argument("--run-dir", required=True)
    a1.add_argument("--out", required=True)
    a1.add_argument("--inject", help="recovery:NS or removal:NS (negative control)")
    a2 = sub.add_parser("collect")
    a2.add_argument("--run-dir", required=True)
    a2.add_argument("--dir", required=True)
    a2.add_argument("--out", required=True)
    a2.add_argument("--expect", choices=["clean", "recovery", "removal"], required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "prepare":
            inj = None
            if a.inject:
                m = re.fullmatch(r"(recovery|removal):(\d+(?:\.\d+)?)", a.inject)
                if not m:
                    ap.error("--inject must be recovery:NS or removal:NS")
                inj = (m.group(1), float(m.group(2)))
            r = prepare(a.run_dir, a.out, inj)
            for c in r["corners"]:
                n = sum(1 for _ in open(os.path.join(a.out, c + ".async.txt")))
                print(f"RR PREPARE {c}: {len(r['libs'][c])} liberties, {n} asynchronous (cell, pin) arcs, "
                      f"spef {r['spef'][c]}")
            return 0
        rep, problems = collect(a.run_dir, a.dir)
    except InputError as e:
        print(f"RR INPUT ERROR: {e}")
        return 2
    with open(a.out, "w") as f:
        json.dump(rep, f, indent=1, sort_keys=True)
    for c, e in sorted(rep["corners"].items()):
        print(f"RR {c}: recovery vio {e['recovery_vio_count']} WNS {e['recovery_ws']} | removal vio "
              f"{e['removal_vio_count']} WNS {e['removal_ws']} | async pins {e['async_pins']} (+{e['async_pins_const']} "
              f"tied), endpoints {e['recovery_endpoints']}/{e['removal_endpoints']}, untimed {len(e['untimed_async_pins'])}"
              f" | STA setup/hold WS {e['setup_ws_sta']}/{e['hold_ws_sta']}")
    for p in problems:
        print(f"  - {p}")
    corners = rep["corners"].values()
    if a.expect == "clean":
        ok = (not problems and rep["inject"] is None and rep["corners"]
              and all(e["recovery_vio_count"] == 0 and e["removal_vio_count"] == 0 for e in corners))
        print(f"RR {'PASS' if ok else 'FAIL'} {a.out}")
        return 0 if ok else 1
    key = f"{a.expect}_vio_count"
    inj = rep["inject"] or {}
    ok = (inj.get("mode") == a.expect and len(rep["corners"]) == len(_read_json(os.path.join(a.run_dir, "resolved.json"))["STA_CORNERS"])
          and all(isinstance(inj.get(c), dict) and "failed" not in inj[c] and e[key] >= 1 for c, e in rep["corners"].items()))
    print(f"RR NEGATIVE CONTROL {'RED' if ok else 'NOT RED'} ({a.expect}) {a.out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
