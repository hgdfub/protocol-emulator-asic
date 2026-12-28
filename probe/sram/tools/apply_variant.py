#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Apply a probe variant overlay (variants/*.json) to a LibreLane config.json, keeping key order
and the duplicate "//" comment keys. Overlay format:
  {"//": "...", "variant": "<name>", "set": {KEY: value, ...}, "delete": [KEY, ...]}
Existing keys keep their position; new keys are added at the end; a marker comment
"VARIANT <name> applied ..." goes after the first comment, and applying the same variant twice is
an error, as is deleting a key that is not there (overlay out of sync with the config).

Usage: apply_variant.py --config <config.json> --overlay <overlay.json> [--overlay ...] [--out f]
       apply_variant.py --config <config.json> --print-rtl-defines
         prints VERILOG_DEFINES as iverilog flags (-DNAME=V ...) for test/Makefile PROBE_DEFINES
Python standard library only."""
import argparse
import json
import sys


class VariantError(Exception):
    pass


class Pairs(list):
    """A JSON object kept as an ordered list of (key, value) pairs (duplicates allowed)."""


def _load(text):
    return json.loads(text, object_pairs_hook=Pairs)


def _dump(v, indent=0):
    pad = "  " * indent
    if isinstance(v, Pairs):
        if not v:
            return "{}"
        if all(not isinstance(x, (Pairs, list)) for _, x in v) and len(v) <= 3:
            return "{ " + ", ".join(f"{json.dumps(k)}: {json.dumps(x)}" for k, x in v) + " }"
        inner = ",\n".join(f"{pad}  {json.dumps(k)}: {_dump(x, indent + 1)}" for k, x in v)
        return "{\n" + inner + "\n" + pad + "}"
    if isinstance(v, list):
        return "[" + ", ".join(_dump(x, indent + 1) for x in v) + "]"
    return json.dumps(v)


def load_overlay(path):
    with open(path, encoding="utf-8") as f:
        ov = json.load(f)
    for k in ("variant", "set", "delete"):
        if k not in ov:
            raise VariantError(f"{path}: overlay has no '{k}'")
    return ov


def apply_text(text, overlay):
    cfg = _load(text)
    name = overlay["variant"]
    marker = f"VARIANT {name} applied by tools/apply_variant.py"
    if any(k == "//" and isinstance(v, str) and v.startswith(f"VARIANT {name} ") for k, v in cfg):
        raise VariantError(f"variant {name} already applied")
    keys = [k for k, _ in cfg]
    for k in overlay["delete"]:
        if k not in keys:
            raise VariantError(f"variant {name}: key {k} to delete is not in the config")
    out = Pairs()
    done = set()
    for k, v in cfg:
        if k in overlay["delete"]:
            continue
        if k in overlay["set"]:
            v = overlay["set"][k]
            done.add(k)
        out.append((k, v))
    for k, v in overlay["set"].items():
        if k not in done:
            out.append((k, v))
    note = (f"{marker}: set {sorted(overlay['set'])}, deleted {sorted(overlay['delete'])}")
    first = next((i for i, (k, _) in enumerate(out) if k == "//"), -1)
    out.insert(first + 1, ("//", note))
    return _dump(out) + "\n"


def rtl_defines(cfg):
    return " ".join(f"-D{d}" for d in (cfg.get("VERILOG_DEFINES") or []))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--overlay", action="append", default=[])
    ap.add_argument("--out")
    ap.add_argument("--print-rtl-defines", action="store_true")
    a = ap.parse_args(argv)
    with open(a.config, encoding="utf-8") as f:
        text = f.read()
    if a.print_rtl_defines:
        print(rtl_defines(json.loads(text)))
        return 0
    if not a.overlay:
        ap.error("need --overlay (or --print-rtl-defines)")
    try:
        for p in a.overlay:
            text = apply_text(text, load_overlay(p))
            print(f"applied {p}")
    except VariantError as e:
        print(f"VARIANT NOT APPLIED: {e}")
        return 1
    with open(a.out or a.config, "w", encoding="utf-8") as f:
        f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
