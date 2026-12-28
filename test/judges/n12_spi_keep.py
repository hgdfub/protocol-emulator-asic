#!/usr/bin/env python3
"""N12: SPI CS held under KEEP (W3 WP8b ruling Q14; sub-plan docs/plans/2026-11-15-w3-wp8b-subplan.md section 7 Q14).
spec_ref: none in the ledger (author-check; rule sources: design v1:272 "SPI 主机", the WP8b matrix row W-10 "KEEP 时 CS
保持有效", the C7 header's KEEP bit; isa.md does not define KEEP)
Rule (BRIEF-CH2-WP8B-A2.txt N12 with rulings N12-1 and N12-2 of wp8b-a-rulings.txt); input contract C12:
cfg.spi.transfers = [{"start_ns", "end_ns", "keep"}], one entry per transfer the host requested, in order; end_ns = the
transfer's last SCK edge, keep = the KEEP bit of its header word.
  - a transfer with keep = 1 that has a successor: spi_cs_n stays 0 from its end_ns through the first SCK edge of the
    next transfer (closed interval: a CS change in the same ns as either end counts);
  - a transfer with keep = 0: spi_cs_n is 1 at some time between its end_ns and the next transfer's first SCK edge,
    or the end of the waveform for the last transfer (closed interval);
  - the number of CS-low intervals equals the number of transfers minus the number of keep = 1 transfers that have a
    successor; a CS-low interval still open at the end of the waveform counts as one (N12-1); a final keep = 1
    transfer has no release rule (N12-1).
  READING: "the first SCK edge of the next transfer" is the first SCK edge after end_ns (end_ns is the transfer's own
  last edge, so the next edge on the line is the next transfer's first). start_ns is checked for form only: after a
  KEEP transfer it is the host's request time, which may lie before the previous end_ns (the host asked early), and
  it adds nothing to locating the next edge. CS-low intervals as in N4 (n4_spi_cpol.cs_intervals: CS low from time 0
  is an interval; an interval open at the end counts).
findings(wave, cfg) -> list of strings starting with "N12 keep:", "N12 release:", "N12 count:", "N12 transfer:" or
"N12 contract:"; empty = green.
Standard library only; ledger class author-check (test/ledger.yaml id wp8b-n12-spi-keep).
"""
from n4_spi_cpol import cs_intervals


def _level(ch, t):
    v = ch[0][1]
    for tc, vc in ch:
        if tc <= t:
            v = vc
        else:
            break
    return v


def _contract(s):
    tr = s.get("transfers") if isinstance(s, dict) else None
    if not isinstance(tr, list):
        return None, "spi.transfers missing or not a list (contract C12)"
    prev = None
    for i, x in enumerate(tr):
        if not isinstance(x, dict) or set(x) != {"start_ns", "end_ns", "keep"}:
            return None, f"transfer {i}: keys must be start_ns, end_ns, keep (contract C12): {x!r}"
        if not all(isinstance(x[k], int) and not isinstance(x[k], bool) and x[k] >= 0 for k in ("start_ns", "end_ns")):
            return None, f"transfer {i}: start_ns and end_ns must be whole ns >= 0: {x!r}"
        if isinstance(x["keep"], bool) or x["keep"] not in (0, 1):
            return None, f"transfer {i}: keep must be 0 or 1: {x!r}"
        if x["start_ns"] > x["end_ns"]:
            return None, f"transfer {i}: start_ns {x['start_ns']} after its end_ns {x['end_ns']}"
        if prev is not None and x["end_ns"] <= prev:
            return None, f"transfer {i}: end_ns {x['end_ns']} not after the previous end_ns {prev} (transfers in order)"
        prev = x["end_ns"]
    return tr, None


def findings(wave, cfg):
    tr, err = _contract(cfg.get("spi"))
    if err:
        return [f"N12 contract: {err}"]
    sck, cs = wave.changes("spi_sck"), wave.changes("spi_cs_n")
    edges = [t for i, (t, v) in enumerate(sck) if i > 0 and v != sck[i - 1][1]]
    end = wave.end_time
    out = []
    for i, x in enumerate(tr):
        last = i == len(tr) - 1
        a = x["end_ns"]
        if last:
            b = end
        else:
            nxt = [t for t in edges if t > a]
            if not nxt:
                out.append(f"N12 transfer: no SCK edge after transfer {i}'s end at {a} ns: transfer {i + 1} is missing")
                continue
            b = nxt[0]
        ones = ([a] if _level(cs, a) == 1 else []) + [t for t, v in cs if a < t <= b and v == 1]
        if x["keep"] == 1 and not last and ones:
            out.append(f"N12 keep: transfer {i} (keep = 1) ends at {a} ns; CS_n is 1 at {ones[0]} ns, before or at the "
                       f"next transfer's first SCK edge at {b} ns")
        if x["keep"] == 0 and not ones:
            out.append(f"N12 release: transfer {i} (keep = 0) ends at {a} ns; CS_n stays 0 until "
                       + (f"the end of the waveform at {b} ns" if last else f"the next transfer's first SCK edge at {b} ns"))
    kept = sum(1 for i, x in enumerate(tr) if x["keep"] == 1 and i < len(tr) - 1)
    n_iv = len(cs_intervals(cs, end))
    if n_iv != len(tr) - kept:
        out.append(f"N12 count: {n_iv} CS-low intervals, expected {len(tr) - kept} ({len(tr)} transfers, {kept} with "
                   f"keep = 1 and a successor)")
    return out
