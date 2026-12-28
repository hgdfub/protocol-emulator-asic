#!/usr/bin/env python3
"""The "应红" mutants of the UART rows W-01..W-08 (sub-plan docs/plans/2026-11-15-w3-wp8b-subplan.md section 3,
column 应红: the author's minimum examples, v1:213; formal bad firmware comes from channel 2 in B11). Each mutant
runs only on its target cells (sub-plan section 3, last note) and is KILLED when every target run is red
(verdict FAIL) with its target judge among the red ones. Firmware mutants are one textual edit of
fw/uart/uart_tx.s or uart_rx.s, found exactly once; configuration mutants change the host configuration
(uartcases.host_config) only. Never edits fw/uart itself.

usage: mutants_uart.py --out DIR [--tx-fw fw/uart/uart_tx.s] [--rx-fw fw/uart/uart_rx.s] [--only M1,M2]
                       [--stim-cache DIR]
Exit 0 iff every mutant is killed.
"""
import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
import run_matrix  # noqa: E402
import uartcases as uc  # noqa: E402

TXD = "uart_tx"
RXD = "uart_rx"

# (id, row, what, firmware file or None, (old, new) or configuration key, target predicate, target judge)
MUTANTS = [
    ("W01-par", "W-01", "parity odd/even swapped (CRC_XOROUT inverted)", None, "crc_xorout_swap",
     lambda c: c.cid == "W-01" and c.parity != "none", "s0"),
    ("W01-msb", "W-01", "bit order reversed: SHIFT_CTL.OSR_DIR = 1 (MSB first out of OSR)", None, "osr_msb",
     lambda c: c.cid == "W-01", "s0"),
    ("W01-stop1", "W-01", "only 1 stop bit: the two-stop-bit branch never taken", TXD,
     ("        JMP  XZ, half               ; one stop bit",
      "        JMP  half                   ; MUTANT W01-stop1: always one stop bit"),
     lambda c: c.cid == "W-01" and c.stop == 2, "n2"),
    ("W02-anchor", "W-02", "re-anchor before every word (the back-to-back poll removed: every word goes through "
     "idle and its anchor; at q = 1 that is every character)", TXD,
     ("next:   WAIT TXNE, POLL             ; next word already queued: skip the slot, keep the NCO phase",
      "next:   NOP                         ; MUTANT W02-anchor: no back-to-back path"),
     lambda c: c.cid == "W-02", "n1"),
    ("W03-q1", "W-03", "one character per word also for n <= 8 (q = 1: Y[2] = 1, host packs one per word)", None,
     "tx_q1", lambda c: c.run == "W-03.8N1.3M.p25", "n8"),
    ("W04-rearm", "W-05", "re-arm 3 cycles later (r = 5 > r_max): three NOPs before the wrap; target W-05 at both "
     "clocks (ruling Q8: r = 5 > r_max holds for 12-bit frames only; on the W-04 3 Mbaud rows r_max >= 6, an "
     "equivalent mutant there)", RXD,
     ("        PUSH ISR                    ; FE = BRK = 0; full RX FIFO: dropped, OVERRUN <- 1, no stall\n"
      "        .wrap",
      "        PUSH ISR                    ; FE = BRK = 0; full RX FIFO: dropped, OVERRUN <- 1, no stall\n"
      "        NOP                         ; MUTANT W04-rearm\n        NOP\n        NOP\n        .wrap"),
     lambda c: c.cid == "W-05", "n3"),
    ("W04-par", "W-04", "parity direction reversed (CRC_RESID odd/even swapped)", None, "crc_resid_swap",
     lambda c: c.cid == "W-04" and c.parity != "none", "n3"),
    ("W05-half", "W-05", "NCO_H = N/2 (isa:9031: fails sampling at 40 MHz)", None, "nco_h_half",
     lambda c: c.cid == "W-05" and c.clk == 25, "n3"),
    ("W06-brk", "W-06", "BRK judgement removed (no insert of bit 15)", RXD,
     ("        INBC ALWAYS                 ; BRK -> bit 15",
      "        NOP                         ; MUTANT W06-brk: BRK never set"),
     lambda c: c.cid == "W-06", "n3"),
    ("W06-nowait", "W-06", "frame-error path does not wait for the line to return high (WAIT P1 removed)", RXD,
     ("        WAIT P1                     ; line back high before re-arming (§7.9)",
      "        NOP                         ; MUTANT W06-nowait"),
     lambda c: c.cid == "W-06", "n3"),
    ("W07-stall", "W-07", "NOSTALL = 0 (SHIFT_CTL and Y without bit 12): the core stalls on a full RX FIFO", None,
     "nostall0", lambda c: c.cid == "W-07", "n3"),
    ("W08-dup", "W-08", "two words pushed per character (link load doubled)", RXD,
     ("        PUSH ISR                    ; FE = BRK = 0; full RX FIFO: dropped, OVERRUN <- 1, no stall",
      "        PUSH ISR                    ; FE = BRK = 0; full RX FIFO: dropped, OVERRUN <- 1, no stall\n"
      "        PUSH ISR                    ; MUTANT W08-dup: a second word per character"),
     lambda c: c.cid == "W-08" and c.rx.get("kind") == "sustained", "n8"),
    # ruling Q14 rows (B11 closure): the author's minimum examples of the defect classes the new rows target
    ("W06b-nofalse", "W-06b", "no false-start check (the start bit's centre not tested: a glitch starts a frame)", RXD,
     ("        JMP  P1, start              ; false start (glitch): the line is high again, re-arm",
      "        NOP                         ; MUTANT W06b-nofalse"),
     lambda c: c.cid == "W-06b", "n3"),
    ("W03b-idleanc", "W-03b", "no anchor after an idle line (WAIT TXNE without ANC: the idle line's ticks merge)", TXD,
     ("        WAIT TXNE, ANC              ; idle until a word arrives; anchor (drops the stale tick, §4.22)",
      "        WAIT TXNE                   ; MUTANT W03b-idleanc: no anchor"),
     lambda c: c.cid == "W-03b", "mw"),
]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--tx-fw", default=str(REPO / "fw" / "uart" / "uart_tx.s"))
    ap.add_argument("--rx-fw", default=str(REPO / "fw" / "uart" / "uart_rx.s"))
    ap.add_argument("--only", default="")
    ap.add_argument("--stim-cache", default="")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    src = {TXD: pathlib.Path(a.tx_fw).read_text(), RXD: pathlib.Path(a.rx_fw).read_text()}
    only = set(a.only.split(",")) if a.only else None
    cases = uc.all_cases()
    lines, killed, total = [], 0, 0
    for mid, row, desc, fwk, edit, pred, judge in MUTANTS:
        if only and mid not in only:
            continue
        total += 1
        d = out / mid
        d.mkdir(parents=True, exist_ok=True)
        fw = {TXD: pathlib.Path(a.tx_fw), RXD: pathlib.Path(a.rx_fw)}
        mut = ""
        if fwk:
            old, new = edit
            n = src[fwk].count(old)
            if n != 1:
                lines.append(f"{mid} MUTANT-ERROR: edit pattern found {n} times in {fwk}")
                continue
            p = d / f"{fwk}.s"
            p.write_text(src[fwk].replace(old, new))
            fw[fwk] = p
        else:
            mut = edit
        targets = [c.run for c in cases if pred(c)]
        sel = "^(" + "|".join(re.escape(t) for t in targets) + ")$"
        args = ["--tx-fw", str(fw[TXD]), "--rx-fw", str(fw[RXD]), "--out", str(d / "matrix"), "--select", sel]
        if mut:
            args += ["--mut", mut]
        if a.stim_cache:
            args += ["--stim-cache", a.stim_cache]
        print(f"== {mid}: {desc}; {len(targets)} target runs", flush=True)
        run_matrix.main(args)
        res = json.loads((d / "matrix" / "results.json").read_text())
        got = {r["run"]: r for r in res}
        bad = [t for t in targets if t not in got or got[t]["pass"] != "FAIL"
               or got[t]["judges"].get(judge, ("", []))[0] != "FAIL"]
        ok = bool(targets) and not bad
        killed += ok
        lines.append(f"{mid} {'KILLED' if ok else 'SURVIVED'} ({row}: {desc}); target judge {judge}; "
                     f"{len(targets) - len(bad)}/{len(targets)} target runs red in {judge}")
        for t in targets:
            r = got.get(t)
            fails = sorted(j for j, v in r["judges"].items() if v[0] == "FAIL") if r else ["no result"]
            first = (r["judges"].get(judge, ("", []))[1][:1] if r else [])
            lines.append(f"    {t}: {r['pass'] if r else '?'} red={','.join(fails) or '-'}"
                         + (f"; {judge}: {first[0][:160]}" if first else ""))
    lines.append(f"UART mutants: {killed}/{total} killed")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    (out / "mutants.txt").write_text(text)
    return 0 if killed == total else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
