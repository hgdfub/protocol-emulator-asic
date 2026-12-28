#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Static floorplan / PDN geometry check of the product on the 8x4 tile (W6-F1 item N3, 2026-12-01).

It is probe/sram/tools/geom_check.py (checks G0-G8 and the negative controls NC1-NC7, unchanged, imported from the
probe tree) with three product settings:
  - EXPECT pairs 26 (the probe's 19 was for 6x4): POWER centres 28.28 + 67.44n, n = 0..25, on the 8x4 core
    2.88..1721.28 of tt-support-tools d66cf179 tech/ihp-sg13cmos5l/def/tt_block_8x4_pgvdd.def; macros 4, 8 crossings
    per macro and 4 stripes per supply pin as in the probe (the frozen placement is the probe's);
  - DEF: tt_block_8x4_pgvdd.def (in a staged project tt/tech/ihp-sg13cmos5l/def/; in the repository the fixture
    test/tt/fixtures/tt_block_8x4_pgvdd.def, an unmodified copy);
  - RTL names (G5): the instance name of protoemu_chip in the top-module file tt_um_hgdfub_protoemu.v
    ('protoemu_chip <inst> ('), joined with the RM_IHPSG13_1P_* instances of protoemu_chip.v (both in --rtl-dir).
Inputs: --config (default tt/harden/config.json), --src-dir (the directory the config's 'dir::' paths resolve
against; default probe/sram/src, whose ../macros and ./RM_*.v are the vendored views the staging copies), --def
(default the fixture), --rtl-dir (default tt/src), or --proj DIR for a staged TT project (src/config.json,
src/*.v, tt/tech/.../tt_block_8x4_pgvdd.def). --negative-controls also runs NC1-NC7, each must fail its target check.
Output: geom_check's report (one line per check, 'GEOM PASS' or 'GEOM FAIL: ...'), with --negative-controls one line
per control and 'NEGATIVE CONTROLS PASS|FAIL ...', then the summary line
  GEOM8X4 RESULT PASS|FAIL (<pairs> pairs, <crossings> crossings, <pins> pins, <islands> islands, controls <k>/<n>)
exit 0 iff the geometry passes and (with --negative-controls) every control failed as required; 1 otherwise;
2 on unreadable inputs."""
import argparse
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
_spec = importlib.util.spec_from_file_location("geom_check", os.path.join(REPO, "probe", "sram", "tools", "geom_check.py"))
gc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gc)

gc.EXPECT = {"macros": 4, "pairs": 26, "per_macro_crossings": 8, "per_pin": 4}
gc.DEF_REL = os.path.join("tt", "tech", "ihp-sg13cmos5l", "def", "tt_block_8x4_pgvdd.def")
EXPECT = gc.EXPECT
TOP_FILE = "tt_um_hgdfub_protoemu.v"
CHIP_FILE = "protoemu_chip.v"


def rtl_macro_names(rtl_dir):
    """(core instance name, {(core.<macro inst>, master)}) from the product wrapper and chip."""
    with open(os.path.join(rtl_dir, TOP_FILE), encoding="utf-8") as f:
        top = re.sub(r"//[^\n]*", "", f.read())
    m = re.search(r"\bprotoemu_chip\s*(?:#\s*\((?:[^()]|\([^()]*\))*\))?\s*(\w+)\s*\(", top)
    if not m:
        return None, set()
    core = m.group(1)
    with open(os.path.join(rtl_dir, CHIP_FILE), encoding="utf-8") as f:
        body = re.sub(r"//[^\n]*", "", f.read())
    names = {(f"{core}.{i}", master) for master, i in re.findall(r"\b(RM_IHPSG13_1P_\w+)\s+(\w+)\s*\(", body)}
    return core, names


gc.rtl_macro_names = rtl_macro_names
analyse = gc.analyse
negative_controls = gc.negative_controls


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--proj", help="staged TT project dir (src/config.json, src/*.v, tt/ checkout)")
    ap.add_argument("--config")
    ap.add_argument("--src-dir")
    ap.add_argument("--rtl-dir")
    ap.add_argument("--def", dest="def_path")
    ap.add_argument("--negative-controls", action="store_true")
    a = ap.parse_args(argv)
    if a.proj:
        config = a.config or os.path.join(a.proj, "src", "config.json")
        src_dir = a.src_dir or os.path.join(a.proj, "src")
        rtl_dir = a.rtl_dir or os.path.join(a.proj, "src")
        def_path = a.def_path or os.path.join(a.proj, gc.DEF_REL)
    else:
        config = a.config or os.path.join(REPO, "tt", "harden", "config.json")
        src_dir = a.src_dir or os.path.join(REPO, "probe", "sram", "src")
        rtl_dir = a.rtl_dir or os.path.join(REPO, "tt", "src")
        def_path = a.def_path or os.path.join(HERE, "fixtures", "tt_block_8x4_pgvdd.def")
    try:
        with open(config, encoding="utf-8") as f:
            cfg = json.load(f)
        r = analyse(cfg, src_dir, def_path, rtl_dir)
    except (OSError, ValueError, KeyError) as e:
        print(f"geom_check_product: cannot read the inputs: {e}")
        print("GEOM8X4 RESULT FAIL (inputs unreadable)")
        return 2
    print(f"config {config}; views relative to {src_dir}; def {def_path}; rtl {rtl_dir}")
    print(r.report())
    ok = r.ok
    ctl = "not run"
    if a.negative_controls:
        res = negative_controls(cfg, src_dir, def_path, rtl_dir)
        caught = 0
        for name, target, failed in res:
            if target in failed:
                caught += 1
                print(f"{name}: FAIL as required (target {target}; failed {','.join(failed)})")
            else:
                print(f"{name}: target {target} did NOT fail (failed: {','.join(failed) or 'none'}) -> control broken")
        if not r.ok:
            print("NEGATIVE CONTROLS NOT MEANINGFUL: the unperturbed config already fails")
        elif caught != len(res):
            print(f"NEGATIVE CONTROLS FAIL: {len(res) - caught} control(s) not caught")
        else:
            print("NEGATIVE CONTROLS PASS")
        ok = ok and caught == len(res)
        ctl = f"{caught}/{len(res)}"
    print(f"GEOM8X4 RESULT {'PASS' if ok else 'FAIL'} ({len(r.pairs)} pairs, {r.crossings} crossings, "
          f"{len(r.pin_counts)} pins, {len(r.islands)} islands, controls {ctl})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
