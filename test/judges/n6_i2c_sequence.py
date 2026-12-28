#!/usr/bin/env python3
"""N6: I2C sequence comparison (W3 WP8b step B5; new check N6 of the sub-plan 4.1; wraps the third-party
decoder's annotations).
spec_ref: none in the ledger (author-check; rule sources test/judge-exemptions.yaml:19 EX1 replacement_rule (b),
design v1:666)
Rule (BRIEF-CH2-WP8B-A.txt N6, C9; ruling N6-1): the TSV (C4 format; class names of C9: start, repeat-start, stop,
address-read, address-write (text = the 7-bit address, unshifted, hex), data-read, data-write (text = the byte,
hex), ack, nack) is mapped to tokens S, Sr, P, AR:xx, AW:xx, DR:xx, DW:xx, A, N in start order (rows with the same
start keep their file order); other classes are ignored, except warning rows, judged as check 9 does (a class
containing "warning" or "error", having "err" as a hyphen-separated token, or containing "break"; any case):
any warning row is red. The token list must equal cfg.i2c.expected_sequence exactly; the hex of a token compares
as a number (N6-1).
findings(tsv_text, cfg) -> list of strings starting with "N6"; empty = green.
Standard library only; ledger class author-check (test/ledger.yaml id wp8b-n6-i2c-sequence).
"""
import re

TOK = {"start": "S", "repeat-start": "Sr", "stop": "P", "ack": "A", "nack": "N",
       "address-read": "AR", "address-write": "AW", "data-read": "DR", "data-write": "DW"}


def _warning(cls):
    low = cls.lower()
    return "warning" in low or "error" in low or "err" in low.split("-") or "break" in low


def _rows(tsv_text):
    lines = [l for l in tsv_text.splitlines() if l.strip()]
    if not lines or lines[0].split("\t") != ["start_ns", "end_ns", "decoder", "class", "text"]:
        raise ValueError("annotation TSV must start with the header start_ns end_ns decoder class text")
    out = []
    for n, l in enumerate(lines[1:], 2):
        f = l.split("\t")
        if len(f) != 5:
            raise ValueError(f"line {n}: {len(f)} columns, 5 expected")
        out.append((int(f[0]), int(f[1]), f[2], f[3], f[4]))
    return sorted(out, key=lambda r: r[0])


def _token(kind, value):
    return kind if value is None else (kind, value)


def _parse_expected(tok):
    m = re.fullmatch(r"(AW|AR|DW|DR):([0-9A-Fa-f]{2})", tok)
    return (m.group(1), int(m.group(2), 16)) if m else tok


def findings(tsv_text, cfg):
    out, got = [], []
    for start, _, dec, cls, text in _rows(tsv_text):
        if _warning(cls):
            out.append(f"N6 warning: row at {start} ns: {dec} {cls} {text}")
            continue
        kind = TOK.get(cls)
        if kind is None:
            continue
        if kind in ("AR", "AW", "DR", "DW"):
            m = re.fullmatch(r"\s*(?:0[xX])?([0-9a-fA-F]+)\s*", text)
            if not m:
                raise ValueError(f"row at {start} ns: not a hex value: {text!r}")
            got.append(((kind, int(m.group(1), 16)), start))
        else:
            got.append((kind, start))
    want = [_parse_expected(t) for t in cfg["i2c"]["expected_sequence"]]
    show = lambda t: t if isinstance(t, str) else f"{t[0]}:{t[1]:02X}"  # noqa: E731
    for i in range(max(len(want), len(got))):
        if i >= len(got):
            out.append(f"N6 sequence: token {i}: missing, expected {show(want[i])}")
            break
        if i >= len(want):
            out.append(f"N6 sequence: token {i}: extra {show(got[i][0])} at {got[i][1]} ns")
            break
        if got[i][0] != want[i]:
            out.append(f"N6 sequence: token {i}: got {show(got[i][0])} at {got[i][1]} ns, expected {show(want[i])}")
            break
    return out
