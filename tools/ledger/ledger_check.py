#!/usr/bin/env python3
"""Judge provenance ledger checker (design v1 §6.1; W2 plan WP5a).

Every judge verdict must be traceable to a judge whose category is derived MECHANICALLY from
where its source lives, never typed in freely. The ledger (test/ledger.yaml) declares a
category per judge; this tool derives the category from the source and reports a MISMATCH when
the two differ. It exits 0 only if every entry is well-formed and every declared category equals
the derived one.

The ledger file is JSON, which is also valid YAML 1.2 (the host has no YAML library and none is
installed on purpose); it keeps the name test/ledger.yaml from the design document.

Derivation rules
  vendored  source under a path component named "vendor", commit pinned to 40 hex digits, a
            sha256sum manifest whose files all exist and match, and no extra files in the tree
            except declared source.local_files (our provenance notes, e.g. PIN; never judged files)
            -> 3P-RTL-* if any judged file is Verilog (.v/.sv/.vh), else 3P-SW-*; "-formal" if
            use == formal, else "-sim". Any modified, missing or extra file -> author-check
            (a patched third-party file is the author's code). A "vendored" claim outside a
            vendor directory is not trusted -> author-check.
  pip       exact version (digits and dots only) -> 3P-SW-sim
  pip-git   40-hex commit -> 3P-SW-sim
  apt       exact Debian version string (no range operators) -> 3P-SW-sim
  author    file or directory that exists and is not under a vendor directory:
            under model/ -> self-model; with a non-empty spec_ref -> spec-derived;
            otherwise -> author-check.
  Unpinned or malformed sources are errors (exit 1), not a category.

--verify-upstream ID...  additionally clones the entry's upstream at its commit (git, any URL
git accepts, including file://) and compares every manifest file byte for byte with the
upstream file (path map: source.upstream_paths {local: upstream}, default same path). This
catches a file and its manifest being changed together, which the offline check cannot see.

Output: one line per entry, then "SUMMARY {json}" with counts per derived category.
usage: ledger_check.py [--root DIR] LEDGER [--verify-upstream ID ...]
"""
import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import tempfile

CATEGORIES = {"3P-RTL-formal", "3P-RTL-sim", "3P-SW-sim", "spec-derived", "self-model", "author-check"}
HEX40 = re.compile(r"^[0-9a-f]{40}$")
PIP_VERSION = re.compile(r"^[0-9]+(\.[0-9]+)*$")
APT_VERSION = re.compile(r"^[0-9A-Za-z.+~:-]+$")
RTL_EXT = {".v", ".sv", ".vh"}


class LedgerError(Exception):
    pass


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_manifest(path):
    entries = {}
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        m = re.match(r"^([0-9a-f]{64})  (?:\./)?(.+)$", line)
        if not m:
            raise LedgerError(f"{path}:{n}: not a sha256sum line")
        entries[m.group(2)] = m.group(1)
    if not entries:
        raise LedgerError(f"{path}: empty manifest")
    return entries


def under_vendor(rel):
    return "vendor" in pathlib.PurePosixPath(rel).parts


def derive(entry, root):
    """Return (derived_category, notes)."""
    src = entry.get("source") or {}
    kind = src.get("kind")
    use = entry.get("use")
    if use not in ("sim", "formal"):
        raise LedgerError("use must be 'sim' or 'formal'")
    if kind == "vendored":
        rel = src.get("path", "")
        if not HEX40.match(src.get("commit", "")):
            raise LedgerError("vendored source needs a 40-hex commit")
        if not src.get("upstream"):
            raise LedgerError("vendored source needs an upstream URL")
        if not under_vendor(rel):
            return "author-check", f"'{rel}' is not under a vendor directory, so it is not trusted as third-party"
        tree = root / rel
        man = read_manifest(root / src.get("manifest", ""))
        problems = []
        for f, h in sorted(man.items()):
            p = tree / f
            if not p.is_file():
                problems.append(f"missing {f}")
            elif sha256(p) != h:
                problems.append(f"modified {f}")
        local = set(src.get("local_files") or [])
        actual = {p.relative_to(tree).as_posix() for p in tree.rglob("*") if p.is_file()}
        for extra in sorted(actual - set(man) - local):
            problems.append(f"extra {extra}")
        if problems:
            return "author-check", "vendored tree differs from its manifest: " + ", ".join(problems)
        files = entry.get("files") or []
        if not files:
            raise LedgerError("vendored entry needs 'files' (the judged source files)")
        for f in files:
            if f in local:
                raise LedgerError(f"judged file {f} is declared a local file, not an upstream file")
            if f not in man:
                raise LedgerError(f"judged file {f} is not in the manifest")
        rtl = any(pathlib.PurePosixPath(f).suffix in RTL_EXT for f in files)
        if not rtl and use == "formal":
            raise LedgerError("a software judge cannot be used in formal verification")
        return f"3P-{'RTL' if rtl else 'SW'}-{use}", ""
    if kind in ("pip", "pip-git", "apt"):
        if use != "sim":
            raise LedgerError(f"{kind} judges are software simulation judges (use must be sim)")
        if kind == "pip" and not (src.get("package") and PIP_VERSION.match(src.get("version", ""))):
            raise LedgerError("pip source needs a package and an exact version")
        if kind == "pip-git" and not (src.get("url") and HEX40.match(src.get("commit", ""))):
            raise LedgerError("pip-git source needs a url and a 40-hex commit")
        if kind == "apt" and not (src.get("package") and APT_VERSION.match(src.get("version", ""))
                                  and not any(op in src.get("version", "") for op in ("<", ">", "="))):
            raise LedgerError("apt source needs a package and an exact version")
        return "3P-SW-sim", ""
    if kind == "author":
        rel = src.get("path", "")
        if not rel or not (root / rel).exists():
            raise LedgerError(f"author path '{rel}' does not exist")
        if under_vendor(rel):
            raise LedgerError("an author judge must not live under a vendor directory")
        if pathlib.PurePosixPath(rel).parts[0] == "model":
            return "self-model", ""
        if (entry.get("spec_ref") or "").strip():
            return "spec-derived", ""
        return "author-check", ""
    raise LedgerError(f"unknown source kind {kind!r}")


def verify_upstream(entry, root):
    src = entry["source"]
    if src.get("kind") != "vendored":
        raise LedgerError("--verify-upstream applies to vendored entries only")
    man = read_manifest(root / src["manifest"])
    tree = root / src["path"]
    pmap = src.get("upstream_paths") or {}
    diffs = []
    with tempfile.TemporaryDirectory() as tmp:
        clone = pathlib.Path(tmp) / "up"
        for cmd in (["git", "clone", "-q", "--no-checkout", src["upstream"], str(clone)],
                    ["git", "-C", str(clone), "checkout", "-q", src["commit"]]):
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            if r.returncode != 0:
                raise LedgerError(f"upstream fetch failed: {' '.join(cmd[:3])}: {r.stderr.strip()[:200]}")
        for f in sorted(man):
            up = clone / pmap.get(f, f)
            if not up.is_file():
                diffs.append(f"{f}: not in upstream")
            elif up.read_bytes() != (tree / f).read_bytes():
                diffs.append(f"{f}: differs from upstream")
    return diffs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".", help="project root (paths in the ledger are relative to it)")
    ap.add_argument("ledger")
    ap.add_argument("--verify-upstream", nargs="*", default=[], metavar="ID")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root).resolve()
    try:
        doc = json.loads(pathlib.Path(a.ledger).read_text())
    except (OSError, ValueError) as e:
        print(f"ERROR cannot read ledger {a.ledger}: {e}")
        return 1
    if doc.get("format") != "protoemu-ledger-v1" or not isinstance(doc.get("entries"), list):
        print("ERROR ledger must have format protoemu-ledger-v1 and a list of entries")
        return 1
    bad = 0
    counts = {}
    seen = set()
    for e in doc["entries"]:
        eid = e.get("id", "?")
        if eid in seen:
            print(f"ERROR {eid}: duplicate id")
            bad += 1
            continue
        seen.add(eid)
        declared = e.get("declared_category")
        try:
            if declared not in CATEGORIES:
                raise LedgerError(f"declared_category {declared!r} is not one of {sorted(CATEGORIES)}")
            if not e.get("license"):
                raise LedgerError("license missing")
            derived, note = derive(e, root)
        except (LedgerError, OSError) as err:
            print(f"ERROR {eid}: {err}")
            bad += 1
            continue
        counts[derived] = counts.get(derived, 0) + 1
        if derived != declared:
            print(f"MISMATCH {eid}: declared {declared}, derived {derived}" + (f" ({note})" if note else ""))
            bad += 1
        else:
            print(f"OK {eid}: {derived}" + (f" ({note})" if note else ""))
    by_id = {e.get("id"): e for e in doc["entries"]}
    for eid in a.verify_upstream:
        if eid not in by_id:
            print(f"ERROR {eid}: no such entry for --verify-upstream")
            bad += 1
            continue
        try:
            diffs = verify_upstream(by_id[eid], root)
        except (LedgerError, OSError, subprocess.TimeoutExpired) as err:
            print(f"ERROR {eid}: {err}")
            bad += 1
            continue
        if diffs:
            print(f"UPSTREAM DIFF {eid}: " + "; ".join(diffs))
            bad += 1
        else:
            print(f"UPSTREAM OK {eid}")
    print("SUMMARY " + json.dumps(dict(sorted(counts.items()))))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
