#!/usr/bin/env python3
"""Decoder annotation comparison (W3 plan WP5b-0 item 9; design v1 Appendix B "sigrok 通用": sigrok gives no
exit code, so the judgement is "decoded payload equal to the expected values one by one, and zero warning
annotations"). Input contract C4 of docs/plans/w3-cal-ch2/BRIEF-CH2.txt with clarification 1: a TSV
`start_ns end_ns decoder class text`; payload rows are the rows whose class is in payload_classes, in start
order, text = hex value (0x optional); a row whose class contains "warning" or "error", or has "err" as a
hyphen-separated token (sigrok uart 0.5.3 rx-parity-err / tx-parity-err, source excerpt L131-132), any case, is a
warning row; other rows are ignored. Returns a list of findings (empty = pass). Malformed input raises ValueError.
W3 WP8b B5 (rulings 9w, 9w-2, 9w-3 = contract C11): a break row (a class containing "break": rx-break,
tx-break) is a warning row too; rows with equal start_ns order by (start_ns, class); compare_case() reads the
expected payload from the file named by cfg "expected_payload_file" (relative to the case directory), else
<case>.expected.txt. SPI rows use the contract's classes mosi-data, miso-data (payload) and warning (C8).
Standard library only.
"""
import pathlib
import re

_HEX = re.compile(r"(?:0[xX])?([0-9a-fA-F]+)")


def _rows(tsv_text):
    lines = [l for l in tsv_text.splitlines() if l.strip()]
    if not lines or lines[0].split("\t") != ["start_ns", "end_ns", "decoder", "class", "text"]:
        raise ValueError("annotation TSV must start with the header start_ns end_ns decoder class text")
    out = []
    for n, l in enumerate(lines[1:], 2):
        f = l.split("\t")
        if len(f) != 5:
            raise ValueError(f"line {n}: {len(f)} columns, 5 expected")
        try:
            out.append((int(f[0]), int(f[1]), f[2], f[3], f[4]))
        except ValueError:
            raise ValueError(f"line {n}: start_ns and end_ns must be integers") from None
    return sorted(out, key=lambda r: (r[0], r[3]))


def _hex(text, where):
    m = _HEX.fullmatch(text.strip())
    if not m:
        raise ValueError(f"{where}: not a hex value: {text!r}")
    return int(m.group(1), 16)


def compare_text(tsv_text, expected, payload_classes):
    if not payload_classes:
        raise ValueError("payload_classes must name at least one class")
    rows = _rows(tsv_text)
    findings = []
    got = []
    for start, _, dec, cls, text in rows:
        low = cls.lower()
        if "warning" in low or "error" in low or "err" in low.split("-") or "break" in low:
            findings.append(f"warning row at {start} ns: {dec} {cls} {text}")
        elif cls in payload_classes:
            got.append(_hex(text, f"row at {start} ns"))
    for i in range(max(len(got), len(expected))):
        if i >= len(got):
            findings.append(f"payload {i}: missing, expected 0x{expected[i]:02X}")
        elif i >= len(expected):
            findings.append(f"payload {i}: extra 0x{got[i]:02X}")
        elif got[i] != expected[i]:
            findings.append(f"payload {i}: got 0x{got[i]:02X}, expected 0x{expected[i]:02X}")
    return findings


def compare_files(tsv_path, expected_path, payload_classes):
    exp = [_hex(l, f"expected line {n}") for n, l in enumerate(pathlib.Path(expected_path).read_text().splitlines(), 1) if l.strip()]
    return compare_text(pathlib.Path(tsv_path).read_text(), exp, payload_classes)


def compare_case(base, cfg):
    """base: the case path without suffix (<dir>/<case>); the TSV is <case>.tsv."""
    base = pathlib.Path(base)
    exp = base.parent / cfg["expected_payload_file"] if cfg.get("expected_payload_file") else base.with_suffix(".expected.txt")
    return compare_files(base.with_suffix(".tsv"), exp, cfg["payload_classes"])
