#!/usr/bin/env python3
"""Tier-D census, step 1: list every decoder of an unpacked libsigrokdecode package (W11-TIERD-CENSUS item 1).

Reads DECODERS_DIR/*/pd.py and __init__.py as text and parses them with `ast`; nothing of the package is imported
or executed. A decoder is a directory whose pd.py has a class named Decoder. For each decoder the class-level
assignments id, name, longname, desc, inputs, outputs, tags, channels, optional_channels are evaluated as
literals; a value that is not a literal (for example a list built by a function call) is given as its source
text with the prefix "EXPR:" and a channel count of "?", so that nobody mistakes it for a parsed value.

Output: TSV on stdout, one header line, rows in the byte order of the decoder id (LC_ALL=C sort):
  id  dir  name  longname  desc  inputs  outputs  tags  n_req  req_channels  n_opt  opt_channels
  pd_sha256  init_sha256  init_doc
Channel lists are "id:name" items joined by ", ". init_doc is the docstring of __init__.py on one line.
Directories without a Decoder class (the helper library "common") are reported on stderr and counted.

Usage: tools/hostguard/hostguard.sh python3 -I tools/census/extract.py DECODERS_DIR > universe.tsv
"""
import ast
import hashlib
import pathlib
import sys

FIELDS = ("id", "name", "longname", "desc", "inputs", "outputs", "tags", "channels", "optional_channels")


def _eval(node, src):
    """Literal value of a class attribute, or ('EXPR', source text) if it is not a literal. Nothing is executed."""
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return ("EXPR", ast.get_source_segment(src, node))


def _flat(s):
    return " ".join(str(s).split())


def _chan(v):
    if isinstance(v, tuple) and len(v) == 2 and v[0] == "EXPR":
        return "?", "EXPR:" + _flat(v[1])
    items = []
    for c in v:
        if not isinstance(c, dict) or "id" not in c:
            raise ValueError(f"channel entry without id: {c!r}")
        items.append(f"{c['id']}:{_flat(c.get('name', ''))}")
    return str(len(items)), ", ".join(items)


def _scalar(v):
    if isinstance(v, tuple) and len(v) == 2 and v[0] == "EXPR":
        return "EXPR:" + _flat(v[1])
    if isinstance(v, (list, tuple)):
        return ",".join(_flat(x) for x in v)
    return _flat(v)


def decoder_row(d):
    pd = d / "pd.py"
    if not pd.is_file():
        return None
    raw = pd.read_bytes()
    src = raw.decode("utf-8")
    tree = ast.parse(src)
    cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Decoder"]
    if not cls:
        return None
    if len(cls) != 1:
        raise ValueError(f"{pd}: {len(cls)} Decoder classes")
    got = {}
    for node in cls[0].body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            k = node.targets[0].id
            if k in FIELDS:
                if k in got:
                    raise ValueError(f"{pd}: {k} assigned twice")
                got[k] = _eval(node.value, src)
    for k in ("id", "name", "longname", "desc", "inputs", "outputs"):
        if k not in got:
            raise ValueError(f"{pd}: no {k}")
    init = d / "__init__.py"
    init_raw = init.read_bytes()
    init_doc = ast.get_docstring(ast.parse(init_raw.decode("utf-8"))) or ""
    n_req, req = _chan(got.get("channels", ()))
    n_opt, opt = _chan(got.get("optional_channels", ()))
    return [
        _scalar(got["id"]), d.name, _scalar(got["name"]), _scalar(got["longname"]), _scalar(got["desc"]),
        _scalar(got["inputs"]), _scalar(got["outputs"]), _scalar(got.get("tags", ())),
        n_req, req, n_opt, opt,
        hashlib.sha256(raw).hexdigest(), hashlib.sha256(init_raw).hexdigest(), _flat(init_doc),
    ]


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    root = pathlib.Path(argv[1])
    if not root.is_dir():
        print(f"FAIL: not a directory: {root}", file=sys.stderr)
        return 1
    rows, skipped = [], []
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        row = decoder_row(d)
        if row is None:
            skipped.append(d.name)
        else:
            rows.append(row)
    ids = [r[0] for r in rows]
    if len(set(ids)) != len(ids):
        print("FAIL: duplicate decoder ids", file=sys.stderr)
        return 1
    for r in rows:
        if any("\t" in f or "\n" in f for f in r):
            print(f"FAIL: tab or newline in a field of {r[0]}", file=sys.stderr)
            return 1
    rows.sort(key=lambda r: r[0].encode("utf-8"))
    print("\t".join(("id", "dir", "name", "longname", "desc", "inputs", "outputs", "tags", "n_req", "req_channels",
                     "n_opt", "opt_channels", "pd_sha256", "init_sha256", "init_doc")))
    for r in rows:
        print("\t".join(r))
    print(f"decoders={len(rows)} directories={len(rows) + len(skipped)} not_decoders={','.join(skipped) or '-'}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
