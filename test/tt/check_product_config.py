#!/usr/bin/env python3
"""Check the product Tiny Tapeout files against the frozen layout (W4-K step K1, 2026-11-21; layout of K2 below).

Layout (W4-K step K2, 2026-11-21, main-session ruling 42): tt/src holds only the wrapper and the generated protoemu_*.v
(lint check 6 of test/rtl/in-image.sh); the harden files config.json and protoemu.sdc live in tt/harden/ and every
staging script copies them into the staged project's src/ (so 'dir::' paths resolve against the config's own
directory in both places).

Frozen at A1 (isa D.2, 'Named-exception limits, halo, IR hint threshold'; W4 plan 1.3: "W4-K 的产品 config.json 逐字照
probe/sram/src/config.json 的宏布局；8x4 上任何偏离都是 §13 条目"). Checks, each a FAIL line with its reason:
  1. tt/harden/config.json: MACROS (types, instance keys, location, orientation, view file names), PDN_MACRO_CONNECTIONS,
     FP_PDN_VPITCH/VWIDTH/VSPACING/VOFFSET, FP_OBSTRUCTIONS, FP_MACRO_HORIZONTAL/VERTICAL_HALO, the named exceptions
     (ERROR_ON_MAGIC_DRC, ERROR_ON_ILLEGAL_OVERLAPS, MAGIC_EXT_ABSTRACT_CELLS) and the margins equal the probe's
     probe/sram/src/config.json exactly;
  2. SETUP_VIOLATION_CORNERS == ["*"] (lessons W1 #1; A1T-16);
  3. PNR_SDC_FILE and SIGNOFF_SDC_FILE are 'dir::<file>' of an existing file in tt/harden, and that SDC creates clock clk
     with the period CLOCK_PERIOD; CLOCK_PERIOD (ns) and info.yaml clock_hz agree; CLOCK_PORT is clk;
  4. tt/info.yaml: tiles "8x4", top_module "tt_um_hgdfub_protoemu", yaml_version 6, every source file exists in tt/src,
     no macro port view (RM_IHPSG13_*) is listed;
  5. the wrapper (top_module's file) instantiates protoemu_chip as "core", and tt/src/protoemu_chip.v instantiates each
     macro instance of MACROS (key core.<inst>) with its macro type.
  6. (K2) no harden file in tt/src: no config.json, no *.sdc and (W6-F1) no *.tcl there.
  7. (W6-F1 N1, 2026-12-01) PDN_CFG is 'dir::<file>' of an existing file in tt/harden, and that file's exact-count block
     (the 'set ::pp_expect_<name> <n>' lines of the probe's pdngen wrapper, each exactly once) is the 8x4 product's:
     macros = the MACROS instance count, crossings = 8 per macro, per_pin = 4, tall_pairs = the stripe pairs of the frozen
     FP_PDN_V* lattice on the 8x4 core of tt_block_8x4_pgvdd.def (x 2.88..1721.28): a pair counts while its GROUND
     stripe fits the core (26). Whether the file is the generator's current output is make_pdn.py --check's job.
usage: check_product_config.py --tt DIR --probe-config FILE
prints one line per check and 'CONFIG-CHECK RESULT PASS|FAIL (n checks, m failed)'; exit 0 PASS, 1 FAIL, 2 usage/IO.
"""
import argparse
import json
import os
import re
import sys

FROZEN = ["MACROS", "PDN_MACRO_CONNECTIONS", "FP_PDN_VPITCH", "FP_PDN_VWIDTH", "FP_PDN_VSPACING", "FP_PDN_VOFFSET",
          "FP_OBSTRUCTIONS", "FP_MACRO_HORIZONTAL_HALO", "FP_MACRO_VERTICAL_HALO", "ERROR_ON_MAGIC_DRC",
          "ERROR_ON_ILLEGAL_OVERLAPS", "MAGIC_EXT_ABSTRACT_CELLS", "TOP_MARGIN_MULT", "BOTTOM_MARGIN_MULT",
          "LEFT_MARGIN_MULT", "RIGHT_MARGIN_MULT", "FP_SIZING"]
CORE_8X4_NM = (2880, 1721280)   # tt-support-tools d66cf179 tt_block_8x4_pgvdd.def: rows at x 2880, 3580 sites of 480 nm


def lattice_pairs(cfg, core=CORE_8X4_NM):
    """Stripe pairs of the FP_PDN_V* lattice on the core (probe/sram/tools/geom_check.py stripes(), integer nm)."""
    try:
        w, sp, pitch, off = (round(float(cfg[k]) * 1000) for k in
                             ("FP_PDN_VWIDTH", "FP_PDN_VSPACING", "FP_PDN_VPITCH", "FP_PDN_VOFFSET"))
    except (KeyError, TypeError, ValueError):
        return None
    if pitch <= 0:
        return None
    n = 0
    while core[0] + off + n * pitch + sp + w + w // 2 <= core[1]:
        n += 1
    return n


def yaml_scalar(text, key):
    m = re.search(r'^\s*' + re.escape(key) + r':\s*"?([^"#\n]*?)"?\s*(#.*)?$', text, re.M)
    return m.group(1).strip() if m else None


def yaml_sources(text):
    m = re.search(r'^\s*source_files:\s*\n((?:\s*(?:-\s*"[^"]*"|#.*)\s*\n)+)', text, re.M)
    if not m:
        return None
    return re.findall(r'-\s*"([^"]*)"', m.group(1))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tt", required=True)
    ap.add_argument("--probe-config", required=True)
    a = ap.parse_args(argv)
    src = os.path.join(a.tt, "src")
    hdn = os.path.join(a.tt, "harden")
    try:
        cfg = json.load(open(os.path.join(hdn, "config.json")))
        probe = json.load(open(a.probe_config))
        info = open(os.path.join(a.tt, "info.yaml")).read()
    except (OSError, ValueError) as e:
        print(f"check_product_config: {e}", file=sys.stderr)
        return 2
    n = 0
    bad = []

    def check(name, cond, why):
        nonlocal n
        n += 1
        if cond:
            print(f"OK   {name}")
        else:
            print(f"FAIL {name}: {why}")
            bad.append(name)

    for k in FROZEN:
        check(k, k in cfg and cfg[k] == probe.get(k), f"product {json.dumps(cfg.get(k))[:160]} != probe {json.dumps(probe.get(k))[:160]}")
    check("SETUP_VIOLATION_CORNERS", cfg.get("SETUP_VIOLATION_CORNERS") == ["*"], f"{cfg.get('SETUP_VIOLATION_CORNERS')!r}, want ['*']")
    check("CLOCK_PORT", cfg.get("CLOCK_PORT") == "clk", f"{cfg.get('CLOCK_PORT')!r}")
    period = cfg.get("CLOCK_PERIOD")
    hz = yaml_scalar(info, "clock_hz")
    check("CLOCK_PERIOD vs clock_hz", isinstance(period, (int, float)) and hz is not None and hz.isdigit()
          and abs(1e9 / float(period) - int(hz)) < 1, f"CLOCK_PERIOD {period} ns, info.yaml clock_hz {hz}")
    sdc_text = {}
    for k in ("PNR_SDC_FILE", "SIGNOFF_SDC_FILE"):
        v = cfg.get(k)
        ok = isinstance(v, str) and v.startswith("dir::") and os.path.isfile(os.path.join(hdn, v[5:]))
        check(k, ok, f"{v!r} is not 'dir::<existing file in tt/harden>'")
        if ok:
            sdc_text[v] = open(os.path.join(hdn, v[5:])).read()
    for v, t in sdc_text.items():
        m = re.search(r'^\s*set\s+clk_period\s+([0-9.]+)\s*$', t, re.M)
        per = float(m.group(1)) if m else None
        cc = re.search(r'^\s*create_clock\s+\[get_ports clk\]\s+-name clk\s+-period\s+(\$clk_period|[0-9.]+)\s*$', t, re.M)
        cper = (per if cc and cc.group(1) == "$clk_period" else (float(cc.group(1)) if cc else None))
        check(f"SDC {v} clock", cper is not None and period is not None and abs(cper - float(period)) < 1e-9,
              f"create_clock on clk with period {cper}, CLOCK_PERIOD {period}")
    v = cfg.get("PDN_CFG")
    pdn_ok = isinstance(v, str) and v.startswith("dir::") and os.path.isfile(os.path.join(hdn, v[5:]))
    why = f"{v!r} is not 'dir::<existing file in tt/harden>'"
    if pdn_ok:
        ptext = open(os.path.join(hdn, v[5:]), encoding="utf-8").read()
        nmac = sum(len(m.get("instances") or {}) for m in (cfg.get("MACROS") or {}).values())
        want = {"macros": nmac, "crossings": 8 * nmac, "per_pin": 4, "tall_pairs": lattice_pairs(cfg)}
        got = {k: re.findall(r'^set ::pp_expect_' + k + r'\s+(\d+)\b', ptext, re.M) for k in want}
        wrong = [f"{k} {got[k]} want [{want[k]}]" for k in want if got[k] != [str(want[k])]]
        pdn_ok = not wrong
        why = f"exact counts of {v[5:]}: " + "; ".join(wrong)
    check("PDN_CFG", pdn_ok, why)

    check("tiles", yaml_scalar(info, "tiles") == "8x4", f"{yaml_scalar(info, 'tiles')!r}, want 8x4")
    top = yaml_scalar(info, "top_module")
    check("top_module", top == "tt_um_hgdfub_protoemu", f"{top!r}")
    check("yaml_version", yaml_scalar(info, "yaml_version") == "6", f"{yaml_scalar(info, 'yaml_version')!r}")
    srcs = yaml_sources(info) or []
    missing = [s for s in srcs if not os.path.isfile(os.path.join(src, s))]
    nl = [s for s in srcs if s.startswith("RM_IHPSG13_")]
    check("source_files", srcs and not missing and not nl and "protoemu_chip.v" in srcs,
          f"listed {srcs}, missing {missing}, macro port views listed {nl}")

    wrapper = next((s for s in srcs if os.path.isfile(os.path.join(src, s))
                    and re.search(r'^\s*module\s+' + re.escape(top or "-") + r'\b', open(os.path.join(src, s)).read(), re.M)), None)
    wtext = open(os.path.join(src, wrapper)).read() if wrapper else ""
    check("wrapper instance core", re.search(r'^\s*protoemu_chip\s+core\s*\(', wtext, re.M) is not None,
          f"no 'protoemu_chip core (' in the top module's file {wrapper}")
    chip_path = os.path.join(src, "protoemu_chip.v")
    chip = open(chip_path).read() if os.path.isfile(chip_path) else ""
    insts = dict((i, t) for t, i in re.findall(r'^\s*(RM_IHPSG13_1P_\w+)\s+(\w+)\s*\(', chip, re.M))
    for mtype, m in (cfg.get("MACROS") or {}).items():
        for key in m.get("instances", {}):
            inst = key.split(".", 1)[1] if key.startswith("core.") else None
            check(f"chip instance {key}", inst is not None and insts.get(inst) == mtype,
                  f"protoemu_chip.v has {insts.get(inst) if inst else None} for {inst} (want {mtype}); instances {sorted(insts)}")
    stray = sorted(e for e in (os.listdir(src) if os.path.isdir(src) else [])
                   if e == "config.json" or e.endswith(".sdc") or e.endswith(".tcl"))
    check("no harden files in tt/src", not stray, f"harden files in tt/src: {stray} (they belong in tt/harden; staging copies them)")
    print(f"CONFIG-CHECK RESULT {'PASS' if not bad else 'FAIL'} ({n} checks, {len(bad)} failed)")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
