"""I2S transmitter checks of the tier-B judge-b1 (column `spec`; docs/plans/w11/judge-b1/PROFILE.md 3.2, 3.4).
Spec-derived: Philips I2S bus specification (1986, revised 1996) sections 3, 4, 6.2, figure 2, table 1.

words(sck, ws, sd) -> (rises, [(channel, value, a, a2)]): rising edges r_0.. of the view's BCLK; a boundary is a rising
edge r_a whose latched WS (the level just before r_a) differs from the one latched at r_{a-1} (before r_0: 1, the
sigrok i2s convention, pd.py:65); between boundaries a < a2 the word is SD latched at r_{a+1} .. r_{a2}, channel =
WS latched at r_a (0 = left), I3, I7.
check(lines, row, end) -> {"findings", "words", "bclk_hz", "first_ws_ns", "oe_on"}; lines: change lists of
"sck", "ws", "sd" (uio_out_0..2) and "oe0", "oe1", "oe2" (uio_oe_0..2); views: out while oe = 1, else 0.
Standard library only."""
import b1prof as P
import b1rows
import b1wave as W


def expected(row):
    """the host samples, then the zero right sample of an underrun row (I9)"""
    s = b1rows.i2s_expected(row)
    return s + [0] if row["underrun"] == 1 else s


def words(sck, ws, sd):
    rises = W.edges(sck, True)
    out, prev, bounds = [], 1, []
    for i, r in enumerate(rises):
        w = W.value_at(ws, r, strict=True)
        if w != prev:
            bounds.append(i)
        prev = w
    for a, a2 in zip(bounds, bounds[1:]):
        v = 0
        for i in range(a + 1, a2 + 1):
            v = (v << 1) | W.value_at(sd, rises[i], strict=True)
        out.append((W.value_at(ws, rises[a], strict=True), v, a, a2))
    return rises, out


def check(lines, row, end):
    f = []
    oes = [W.norm(lines[f"oe{i}"]) for i in range(3)]
    on = []
    for i, oe in enumerate(oes):
        if oe[-1][1] != 1 or len(oe) > 2:
            f.append(f"uio_oe_{i}: {oe[:4]}..., expected one rise and on to the run end")
        on.append(oe[1][0] if len(oe) == 2 and oe[1][1] == 1 else (0 if oe == [(0, 1)] else None))
    sck, ws, sd = (W.gate(W.norm(lines[n]), oes[i], 0) for i, n in enumerate(("sck", "ws", "sd")))
    rises, wl = words(sck, ws, sd)
    falls = W.edges(sck, False)
    info = {"findings": f, "words": [], "bclk_hz": None, "first_ws_ns": None, "oe_on": on}
    if len(rises) < 2:
        f.append(f"BCLK: {len(rises)} rising edges")
        return info
    early = [t for t, _ in sck[1:] if None not in on and t < max(on)]
    if early:
        f.append(f"BCLK toggles at {early[0]} ns before all three outputs are enabled ({max(on)} ns)")
    # I6 high and low time of every full period; I8 rate
    for k in range(len(rises) - 1):
        r0, r1 = rises[k], rises[k + 1]
        fl = [t for t in falls if r0 < t < r1]
        T = r1 - r0
        if len(fl) != 1:
            f.append(f"BCLK period at {r0} ns: {len(fl)} falling edges")
            continue
        if fl[0] - r0 < P.I2S_HL_FRAC * T or r1 - fl[0] < P.I2S_HL_FRAC * T:
            f.append(f"BCLK period at {r0} ns: high {fl[0] - r0} ns, low {r1 - fl[0]} ns, T {T} ns: below 0.35 T "
                     "(figure 2)")
    n = len(rises) - 1
    span = rises[-1] - rises[0]
    ideal = 1e9 / (row["fs_hz"] * 32)
    info["bclk_hz"] = round(n * 1e9 / span)
    if abs(span - n * ideal) > P.I2S_RATE_TOL * n * ideal + P.I2S_RATE_SLACK_NS:
        f.append(f"BCLK {info['bclk_hz']} Hz over {n} periods, expected {row['fs_hz'] * 32} Hz +- 0.1 %")
    # I5 delay and hold of SD and WS changes
    for name, ln in (("WS", ws), ("SD", sd)):
        for t, _ in ln[1:]:
            if t < rises[0]:
                if t > rises[0] - (1 - P.I2S_DELAY_FRAC) * (rises[1] - rises[0]):
                    f.append(f"{name} changes at {t} ns, less than 0.2 T before the first rising edge {rises[0]} ns")
                continue
            if t in rises:
                f.append(f"{name} changes at the rising edge {t} ns (hold thtr >= 0 at the dump's resolution)")
                continue
            k = max(i for i, r in enumerate(rises) if r < t)
            T = rises[k + 1] - rises[k] if k + 1 < len(rises) else rises[k] - rises[k - 1]
            if t - rises[k] > P.I2S_DELAY_FRAC * T:
                f.append(f"{name} changes at {t} ns, {t - rises[k]} ns after the rising edge {rises[k]} ns: above "
                         f"0.8 T = {P.I2S_DELAY_FRAC * T:.0f} ns (tdtr)")
    # I1, I3, I7 words
    for i, (ch, v, a, a2) in enumerate(wl):
        if a2 - a != P.I2S_WORD:
            f.append(f"word {i} (WS {ch} from {rises[a]} ns): {a2 - a} bits, expected {P.I2S_WORD}")
    info["words"] = [(ch, v) for ch, v, _, _ in wl]
    info["first_ws_ns"] = rises[wl[0][2]] if wl else None
    exp = expected(row)
    got = info["words"]
    if len(got) < len(exp):
        f.append(f"{len(got)} words received (closed by a WS change), expected at least {len(exp)}")
    for i, (ch, v) in enumerate(got):
        if ch != i % 2:
            f.append(f"word {i}: channel {'right' if ch else 'left'}, expected {'right' if i % 2 else 'left'} "
                     "(the first word is left)")
            break
        want = exp[i] if i < len(exp) else 0
        if v != want:
            f.append(f"word {i} ({'R' if ch else 'L'}{i // 2}): 0x{v:04X}, expected 0x{want:04X}"
                     + ("" if i < len(exp) else " (after the host's samples)"))
    return info
