#!/usr/bin/env python3
"""Tier-D census: build CENSUS.tsv from the parsed universe and the hand-written decisions (W11-TIERD-CENSUS item 4).

  universe   docs/plans/w11/tierd/raw/universe.tsv, written by tools/census/extract.py from the package
  decisions  docs/plans/w11/tierd/DECISIONS.txt: "## id" then "key: value" lines, one entry per decoder that passes C1
  output     one row per decoder of the universe in byte order of the decoder id; columns
             id, name, verdict, reason, source, role, lines, nominal_rate, specification, decoder_judges ("-" = none)

Rule C1 is applied here from the metadata: a decoder whose inputs are not exactly "logic" is OUT:C1 and must have no
hand-written decision. Every other decoder must have exactly one decision: IN, OUT:C2 .. OUT:C7 or UNDECIDED. An IN row
names role, lines (1 to 4 and not below the decoder's required channels), rate, spec and judged; an OUT row names none of
them; an UNDECIDED row says what is "MISSING:" and may give the four as what would hold if it came in.

Usage (standard library only):
  build_census.py --universe U --decisions D > CENSUS.tsv     the table on stdout, the counts per verdict on stderr
  build_census.py --universe U --decisions D --check CENSUS.tsv
        exit 0 and "check OK ..." if the file equals a fresh build; exit 1 otherwise
Exit 1 on any failed check, with "FAIL: reason" on stderr and nothing on stdout.
"""
import argparse
import pathlib
import re
import sys

UNI_HEADER = ["id", "dir", "name", "longname", "desc", "inputs", "outputs", "tags", "n_req", "req_channels", "n_opt",
              "opt_channels", "pd_sha256", "init_sha256", "init_doc"]
OUT_HEADER = ["id", "name", "verdict", "reason", "source", "role", "lines", "nominal_rate", "specification",
              "decoder_judges"]
KEYS = ("verdict", "reason", "source", "role", "lines", "rate", "spec", "judged")
IN_KEYS = ("role", "lines", "rate", "spec", "judged")
VERDICTS = ["IN"] + [f"OUT:C{k}" for k in range(1, 8)] + ["UNDECIDED"]
_HAND_VERDICT = re.compile(r"IN|OUT:C[2-7]|UNDECIDED")


def read_universe(path):
    lines = pathlib.Path(path).read_text(encoding="utf-8").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines or lines[0].split("\t") != UNI_HEADER:
        raise ValueError(f"{path}: the header is not that of tools/census/extract.py")
    uni = {}
    for n, line in enumerate(lines[1:], start=2):
        f = line.split("\t")
        if len(f) != len(UNI_HEADER):
            raise ValueError(f"{path}:{n}: {len(f)} columns, expected {len(UNI_HEADER)}")
        row = dict(zip(UNI_HEADER, f))
        if not row["id"]:
            raise ValueError(f"{path}:{n}: empty id")
        if row["id"] in uni:
            raise ValueError(f"{path}:{n}: duplicate decoder id {row['id']!r}")
        uni[row["id"]] = row
    if not uni:
        raise ValueError(f"{path}: no decoder")
    return uni


def read_decisions(path):
    dec, cur = {}, None
    for n, line in enumerate(pathlib.Path(path).read_text(encoding="utf-8").split("\n"), start=1):
        if "\t" in line:
            raise ValueError(f"{path}:{n}: tab character (entry {cur!r})")
        if not line.strip() or line.startswith("# ") or line == "#":
            continue
        if line.startswith("## "):
            cur = line[3:].strip()
            if not cur:
                raise ValueError(f"{path}:{n}: empty decoder id")
            if cur in dec:
                raise ValueError(f"{path}:{n}: second entry for decoder {cur!r}")
            dec[cur] = {}
            continue
        if cur is None:
            raise ValueError(f"{path}:{n}: text before the first '## id' line")
        key, sep, value = line.partition(": ")
        if not sep:
            raise ValueError(f"{path}:{n}: entry {cur!r}: not a 'key: value' line")
        if key not in KEYS:
            raise ValueError(f"{path}:{n}: entry {cur!r}: unknown key {key!r}")
        if key in dec[cur]:
            raise ValueError(f"{path}:{n}: entry {cur!r}: key {key!r} given twice")
        if not value.strip():
            raise ValueError(f"{path}:{n}: entry {cur!r}: empty value for {key!r}")
        dec[cur][key] = value.strip()
    return dec


def check_decision(dec_id, d, uni_row):
    for key in ("verdict", "reason", "source"):
        if key not in d:
            raise ValueError(f"decision {dec_id!r}: no {key}")
    v = d["verdict"]
    if not _HAND_VERDICT.fullmatch(v):
        raise ValueError(f"decision {dec_id!r}: verdict {v!r} is not IN, OUT:C2..OUT:C7 or UNDECIDED "
                         "(OUT:C1 comes from the metadata only)")
    if v == "IN":
        for key in IN_KEYS:
            if key not in d:
                raise ValueError(f"decision {dec_id!r}: an IN row needs {key}")
        m = re.match(r"(\d+)( |$)", d["lines"])
        if not m:
            raise ValueError(f"decision {dec_id!r}: lines must start with a number")
        n_lines = int(m.group(1))
        if not 1 <= n_lines <= 4:
            raise ValueError(f"decision {dec_id!r}: an IN row with {n_lines} lines contradicts C4")
        if uni_row["n_req"].isdigit() and n_lines < int(uni_row["n_req"]):
            raise ValueError(f"decision {dec_id!r}: {n_lines} lines, but the decoder requires {uni_row['n_req']} channels")
    elif v == "UNDECIDED":
        if "MISSING:" not in d["reason"]:
            raise ValueError(f"decision {dec_id!r}: an UNDECIDED row must say what is 'MISSING:'")
    else:
        for key in IN_KEYS:
            if key in d:
                raise ValueError(f"decision {dec_id!r}: an OUT row must not give {key}")


def build(universe_path, decisions_path):
    uni = read_universe(universe_path)
    dec = read_decisions(decisions_path)
    for dec_id in dec:
        if dec_id not in uni:
            raise ValueError(f"decision for {dec_id!r}, which is not a decoder of the universe")
        if uni[dec_id]["inputs"] != "logic":
            raise ValueError(f"decision for {dec_id!r}, which is OUT:C1 by its metadata (inputs = {uni[dec_id]['inputs']!r})")
    rows, counts = [], dict.fromkeys(VERDICTS, 0)
    for dec_id in sorted(uni, key=lambda s: s.encode("utf-8")):
        u = uni[dec_id]
        if u["inputs"] != "logic":
            d = {"verdict": "OUT:C1",
                 "reason": f"stacked decoder: inputs = [{u['inputs']}], it reads another decoder's output, not logic channels",
                 "source": f"pd.py inputs (sha256 {u['pd_sha256'][:16]}, raw/universe.tsv)"}
        elif dec_id not in dec:
            raise ValueError(f"decoder {dec_id!r} passes C1 and has no decision")
        else:
            d = dec[dec_id]
            check_decision(dec_id, d, u)
        counts[d["verdict"]] += 1
        row = [dec_id, u["name"], d["verdict"], d["reason"], d["source"], d.get("role", "-"), d.get("lines", "-"),
               d.get("rate", "-"), d.get("spec", "-"), d.get("judged", "-")]
        if any("\t" in x or "\n" in x or not x for x in row):
            raise ValueError(f"decoder {dec_id!r}: an empty field or a tab in a field")
        rows.append(row)
    text = "".join("\t".join(r) + "\n" for r in [OUT_HEADER] + rows)
    summary = f"decoders={len(rows)} " + " ".join(f"{v}={counts[v]}" for v in VERDICTS)
    return text, summary


def first_difference(want, have):
    w, h = want.split("\n"), have.split("\n")
    for n, (a, b) in enumerate(zip(w, h), start=1):
        if a != b:
            return f"line {n} (id {a.split(chr(9))[0]!r} in the build, {b.split(chr(9))[0]!r} in the file) differs"
    return f"the files differ in length: {len(w) - 1} lines built, {len(h) - 1} in the file"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--universe", required=True)
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--check", metavar="CENSUS.tsv")
    args = ap.parse_args(argv)
    try:
        text, summary = build(args.universe, args.decisions)
        if args.check:
            have = pathlib.Path(args.check).read_bytes().decode("utf-8")
            if have != text:
                raise ValueError(f"{args.check} is not what the universe and the decisions give: "
                                 + first_difference(text, have))
    except (ValueError, OSError) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    if args.check:
        print(f"check OK: {args.check} equals a fresh build; {summary}")
    else:
        sys.stdout.buffer.write(text.encode("utf-8"))
        sys.stdout.buffer.flush()
        print(summary, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
