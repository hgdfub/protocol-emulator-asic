#!/usr/bin/env python3
"""Write the design ID of tape.md §7 into the ID file of a Hardcaml source tree (W4-K step K1, 2026-11-21).

ROOT is the design-ID root (hw/, W4 plan 定1) of a STAGED copy: the product tree in the repository keeps its
placeholder (hw/rtl/design_id.ml, `let value = 0x00000000`; hw/README.md §17.13), and this script is run on the
copy that is synthesized, before the Verilog is generated ("The ID constant is written into ID_FILE before
synthesis", tape §7). The ID is computed by the checked-in algorithm of tape §7 (tools/ditto/design_id.py,
design_id(root, id_file)), so the ID file itself never enters it.

The write changes exactly one line: the single line `let value = 0x........` of ROOT/ID_FILE becomes
`let value = 0xXXXXXXXX` (8 upper-case hex digits); every other byte stays. Refused (exit 1, nothing written): the
ID file missing, that line absent or present more than once, a symbolic link or special file under ROOT.

usage: set_design_id.py ROOT [--id-file REL] [--check]
  prints  DESIGN-ID 0xXXXXXXXX ROOT=<ROOT> ID_FILE=<REL> (written|unchanged)
  --check writes nothing; prints DESIGN-ID-CHECK OK 0x... or DESIGN-ID-CHECK MISMATCH file=0x... computed=0x...
          and exits 0 iff the file's value equals the computed ID
exit 0 ok, 1 refused or mismatch, 2 usage
"""
import argparse
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "ditto_design_id", os.path.join(HERE, "..", "ditto", "design_id.py"))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

LINE = re.compile(rb"^let value = 0x[0-9A-Fa-f]{8}$", re.M)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--id-file", default="rtl/design_id.ml")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    path = os.path.join(a.root, a.id_file)
    if not os.path.isfile(path) or os.path.islink(path):
        print(f"set_design_id: {path}: not a regular file", file=sys.stderr)
        return 1
    with open(path, "rb") as f:
        text = f.read()
    hits = LINE.findall(text)
    if len(hits) != 1:
        print(f"set_design_id: {path}: {len(hits)} lines 'let value = 0x........' (want exactly 1)", file=sys.stderr)
        return 1
    try:
        did = _mod.design_id(a.root, a.id_file)
    except (_mod.IdError, OSError) as e:
        print(f"set_design_id: {e}", file=sys.stderr)
        return 1
    want = b"let value = 0x%08X" % did
    if a.check:
        have = hits[0]
        if have.lower() == want.lower():
            print(f"DESIGN-ID-CHECK OK 0x{did:08X}")
            return 0
        print(f"DESIGN-ID-CHECK MISMATCH file={have.decode()[12:]} computed=0x{did:08X}")
        return 1
    new = LINE.sub(want, text, count=1)
    state = "unchanged" if new == text else "written"
    if new != text:
        tmp = path + ".tmp-set-design-id"
        with open(tmp, "wb") as f:
            f.write(new)
        os.replace(tmp, path)
    print(f"DESIGN-ID 0x{did:08X} ROOT={a.root} ID_FILE={a.id_file} {state}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
