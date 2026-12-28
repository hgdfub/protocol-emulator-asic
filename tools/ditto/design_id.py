#!/usr/bin/env python3
"""Design ID of tape.md 7, used by WP8a as a stand-in: there is no Hardcaml RTL yet, so the ID is computed over the
reference model's source tree (model/src) with exactly the algorithm of tape.md 7, and the replay's registry has
that one ID (docs/plans/w3-wp8a-tdd/questions.txt Q6).

  entries  = for every regular file p under ROOT, except ID_FILE:
                 lowercase_hex(sha256(contents(p))) + "  " + relative_path(p, '/'-separated, UTF-8) + "\\n"
  sort entries bytewise by relative path; digest = sha256(concatenation); ID = digest bytes 0..3, big-endian
  A symbolic link or a non-regular file under ROOT makes the script fail.

usage: design_id.py ROOT [--id-file REL]   prints 0xXXXXXXXX
"""
import argparse
import hashlib
import os
import stat
import sys


class IdError(Exception):
    pass


def design_id(root, id_file=None):
    ents = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in sorted(dirnames + filenames):
            p = os.path.join(dirpath, name)
            st = os.lstat(p)
            if stat.S_ISDIR(st.st_mode):
                continue
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            if not stat.S_ISREG(st.st_mode):
                raise IdError(f"{rel}: not a regular file (symbolic link or special file)")
            if id_file is not None and rel == id_file:
                continue
            with open(p, "rb") as f:
                h = hashlib.sha256(f.read()).hexdigest()
            ents.append((rel.encode("utf-8"), h.encode("ascii")))
    ents.sort(key=lambda x: x[0])
    text = b"".join(h + b"  " + rel + b"\n" for rel, h in ents)
    return int.from_bytes(hashlib.sha256(text).digest()[:4], "big")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--id-file")
    a = ap.parse_args(argv)
    try:
        print(f"0x{design_id(a.root, a.id_file):08X}")
    except (IdError, OSError) as e:
        print(f"design_id.py: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
