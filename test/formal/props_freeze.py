#!/usr/bin/env python3
"""Props content freeze (W7-JFIX5, role 壬; ruling W7-184; test/formal/README.md section 14.9).

The text guards f4_pin.py (@IBIND, W1-W4) and hif_classify.py (the hm_oth canonical form) were each passed again by a
new spelling of the same edit (blind round W7-JUDGE-E4: P16, P16b, P16c a second copy of the frozen region; Q12, Q13 an
assign to hm_oth through `define token pasting). So the props are frozen by content, not read for what they do:
props/MANIFEST.sha256 lists every file under props/ (the manifest itself excluded) as sha256sum writes it, one line
"<sha256>  <name>" per file, names relative to props/, sorted; the manifest's own sha256 is MANIFEST_SHA256 below (so an
edit of a props file together with its manifest line is refused too). f4_pin.py (every props file a job reads) and
hif_classify.py (every non-.md file under props/, the files it reads) run this check before their other checks: a file
whose sha256 is not the manifest's, a file the manifest does not list, a file that is not directly under props/ or is a
symbolic link, and a manifest that is not the pinned one are refused (f4_pin: BUILD-ERROR; hif_classify: BAD), and the
message names the file. The text guards stay as a second layer.
Any props edit is a W定6 matter for the main session: the manifest (`props_freeze.py --print > props/MANIFEST.sha256`)
and MANIFEST_SHA256 (the sha256 of that file) are updated in the same commit as the edit.

usage: props_freeze.py --check    every file under props/ against the manifest, both ways (an unlisted file, a listed
                                  file missing, a changed file, a manifest that is not the pinned one); "PROPS-FREEZE"
                                  lines; exit 0 iff ok, 1 otherwise
       props_freeze.py --print    the manifest text of the files under props/ as they are now (for a W定6 props edit)
"""
import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROPS = os.path.join(HERE, "props")
MANIFEST = "MANIFEST.sha256"
# sha256 of props/MANIFEST.sha256 (generated from the props of 4bb723abd, W7-JFIX5; regenerated in W7-F3 round 8 for the
# hif_mon.svh hm_oth edit, ruling W7-188); changes only with a W定6 props edit
MANIFEST_SHA256 = "105f31de33de6e39dc7c4b7726e7231173a5c17574aa4949d5a26b342b7a3083"
LINE = re.compile(r"([0-9a-f]{64})  ([A-Za-z0-9_][A-Za-z0-9_.+-]*)")
WHY = "props are frozen by content (W7-184, README 14.9; a props edit is a W定6 matter)"


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def manifest(props_dir=PROPS, want=MANIFEST_SHA256):
    """({name: sha256}, [problem]) of props_dir/MANIFEST.sha256; a problem names the manifest. want: the manifest's
    required sha256 (None: not checked, for a self-test copy with its own manifest)."""
    m = os.path.join(props_dir, MANIFEST)
    try:
        if os.path.islink(m):
            raise OSError("a symbolic link")
        raw = open(m, "rb").read()
    except OSError as e:
        return {}, [f"props/{MANIFEST}: unreadable ({e})"]
    probs, out = [], {}
    h = hashlib.sha256(raw).hexdigest()
    if want is not None and h != want:
        probs.append(f"props/{MANIFEST} sha256 {h[:16]} is not the manifest pinned in props_freeze.py "
                     f"({want[:16]}): the manifest itself was changed")
    lines = raw.decode("utf-8", errors="replace").split("\n")
    if lines[-1] == "":
        lines.pop()  # the final newline
    for i, ln in enumerate(lines, 1):
        mm = LINE.fullmatch(ln)
        if not mm or mm.group(2) == MANIFEST or mm.group(2) in out:
            probs.append(f"props/{MANIFEST}:{i}: not a line '<sha256>  <name>' of a further props file: {ln[:80]!r}")
            continue
        out[mm.group(2)] = mm.group(1)
    return out, probs


def problems(paths, props_dir=PROPS, want=MANIFEST_SHA256):
    """[problem] for the files `paths` (as a job or a check reads them): each must be a regular file directly under
    props_dir (not a symbolic link), listed in the manifest with its sha256. Each problem names the file."""
    listed, probs = manifest(props_dir, want)
    root = os.path.realpath(props_dir)
    for p in paths:
        ap = os.path.abspath(p)
        name = os.path.basename(ap)
        if os.path.realpath(os.path.dirname(ap)) != root:
            probs.append(f"{p}: not a file directly under props/ (the manifest lists props/ only)")
        elif name == MANIFEST:
            probs.append(f"props/{name}: the manifest is not a props file")
        elif os.path.islink(ap) or not os.path.isfile(ap):
            probs.append(f"props/{name}: not a regular file (a symbolic link, a directory or missing)")
        elif name not in listed:
            probs.append(f"props/{name}: not listed in props/{MANIFEST}")
        else:
            h = sha(ap)
            if h != listed[name]:
                probs.append(f"props/{name} sha256 {h[:16]} is not the manifest's {listed[name][:16]}")
    return probs


def check(paths, props_dir=PROPS, want=MANIFEST_SHA256):
    """problems() as a ValueError (the callers' BUILD-ERROR); None when there is none."""
    probs = problems(paths, props_dir, want)
    if probs:
        raise ValueError(f"PROPS-FREEZE: {WHY}: " + "; ".join(probs))


def tree_problems(props_dir=PROPS, want=MANIFEST_SHA256, md=True):
    """Both ways over props_dir: every entry (but the manifest) a listed regular file with its sha256, every listed name
    present. md=False leaves *.md files out on both sides (hif_classify reads no .md file)."""
    names = sorted(n for n in os.listdir(props_dir) if n != MANIFEST and (md or not n.endswith(".md")))
    probs = problems([os.path.join(props_dir, n) for n in names], props_dir, want)
    listed, _ = manifest(props_dir, want)
    probs += [f"props/{n}: listed in props/{MANIFEST} but not present" for n in sorted(listed)
              if n not in names and (md or not n.endswith(".md"))]
    return probs


def manifest_text(props_dir=PROPS):
    return "".join(f"{sha(os.path.join(props_dir, n))}  {n}\n" for n in sorted(os.listdir(props_dir))
                   if n != MANIFEST and os.path.isfile(os.path.join(props_dir, n)))


def main(argv):
    if argv == ["--print"]:
        sys.stdout.write(manifest_text())
        return 0
    if argv == ["--check"]:
        probs = tree_problems()
        for p in probs:
            print(f"PROPS-FREEZE BAD {p}")
        print(f"PROPS-FREEZE SUMMARY {'ok' if not probs else 'BAD'} listed={len(manifest()[0])} bad={len(probs)}")
        return 0 if not probs else 1
    print("usage: props_freeze.py --check | --print", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
