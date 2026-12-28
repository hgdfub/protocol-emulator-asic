"""SPI slave checks of the tier-B judge-b1 (column `spec`; docs/plans/w11/judge-b1/PROFILE.md 2.2, 2.5). Spec-derived:
Motorola S12SPIV2 V02.07 4.3, 4.4 and MC9S12DP256B tables A-18, A-19 (quotes in raw/spec-excerpts.txt).

check(lines, row, end) -> {"findings": [...], "transfers": [{"f", "r", "miso": [bytes seen at the sample edges]}]}
lines: change lists [(t_ns, v)] of "sck", "cs" (the master's lines in the dump) and "out", "oe" (uio_out_0,
uio_oe_0); the MISO pad view is out while oe = 1, else 0 (PROFILE 1.1). Edges come from the dump, not from the
schedule (column `stim` compares the two). Standard library only."""
import b1prof as P
import b1rows
import b1wave as W


def check(lines, row, end):
    f = []
    mode = row["mode"]
    Pn = b1rows.spi_period_ns(row["sck_hz"])
    H = Pn // 2
    exp = b1rows.spi_expected(row, 8)["miso"]
    sck, cs, oe = W.norm(lines["sck"]), W.norm(lines["cs"]), W.norm(lines["oe"])
    miso = W.gate(W.norm(lines["out"]), oe, 0)
    lows = W.low_intervals(cs, end)
    trs = []
    if len(lows) != len(exp):
        f.append(f"{len(lows)} CS_n assertions in the dump, the row has {len(exp)} transfers")
    for j, (a, b) in enumerate(lows[:len(exp)]):
        nb = len(exp[j])
        tr = {"f": a, "r": b, "miso": []}
        trs.append(tr)
        e = [(t, v) for t, v in sck[1:] if a < t < b]
        if len(e) != 16 * nb:
            f.append(f"transfer {j}: {len(e)} SCK edges while CS_n is low, expected {16 * nb}")
            continue
        samples = [t for t, v in e if v == 1]                  # modes 0 and 3 sample on rising edges (S2, S3)
        shifts = [t for t, v in e if v == 0]
        if mode == 3 and e[0][1] != 0 or mode == 0 and e[0][1] != 1:
            f.append(f"transfer {j}: first SCK edge {e[0]} does not match mode {mode}")
            continue
        # S7 output enable while selected
        s1, sl = samples[0], samples[-1]
        if W.value_at(oe, s1 - P.SPI_TSU_NS) != 1 or W.changes_in(oe, s1 - P.SPI_TSU_NS, sl):
            f.append(f"transfer {j}: MISO output enable not 1 throughout [{s1 - P.SPI_TSU_NS}, {sl}] ns")
        bits = []
        for k, s in enumerate(samples):
            v = W.value_at(miso, s, strict=True)
            bits.append(v)
            want = (exp[j][k // 8] >> (7 - k % 8)) & 1
            if v != want:
                f.append(f"transfer {j} byte {k // 8} bit {7 - k % 8}: MISO {v} at the sample edge {s} ns, "
                         f"expected {want}")
            ch = W.changes_in(miso, s - P.SPI_TSU_NS, s)      # S5: stable over (s - tsu, s]
            if ch:
                f.append(f"transfer {j} byte {k // 8} bit {7 - k % 8}: MISO changes at {ch[0]} ns, inside the "
                         f"{P.SPI_TSU_NS} ns before the sample edge {s} ns (master set-up, DP256 A-18)")
            if k >= 1:                                           # S6: hold until the shift edge before s
                sh = [t for t in shifts if samples[k - 1] < t < s]
                if len(sh) != 1:
                    f.append(f"transfer {j}: no single shift edge between samples {samples[k - 1]} and {s} ns")
                else:
                    ch = W.changes_in(miso, samples[k - 1], sh[0], hi_open=True)
                    if ch:
                        f.append(f"transfer {j} byte {k // 8} bit {7 - k % 8}: MISO changes at {ch[0]} ns, "
                                 f"before the shift edge {sh[0]} ns (slave output hold, DP256 A-19)")
        tr["miso"] = [sum(bits[8 * i + n] << (7 - n) for n in range(8)) for i in range(nb)]
    # S7 output enable off while not selected (within tI = P/2 after CS_n rises)
    allowed = [(a, b + H) for a, b in lows]
    for a, b in W.high_intervals(oe, end):
        if not any(x <= a and b <= y for x, y in allowed):
            f.append(f"MISO output enable on over [{a}, {b}] ns, outside every [CS_n fall, CS_n rise + {H} ns]")
    return {"findings": f, "transfers": trs}
