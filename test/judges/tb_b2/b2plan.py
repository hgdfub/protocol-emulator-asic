"""Plan schema tb-b2-plan/1 of the tier-B B2 benches (docs/plans/w11/judge-b2/PROFILE.md §0.4): validate(plan, rid,
row) -> findings (empty = valid). The plan is the firmware side's; nothing in it is trusted beyond this check.
Standard library only."""
import b2prof as P

KEYS = {"schema", "row", "proto", "clk", "words", "cfg_bursts", "chip_cfg", "regs", "prefill", "reads"}
OPTIONAL = {"note"}


def _u16(x):
    return isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 0xFFFF


def _burst_list(v, what, lo, hi, out):
    if not isinstance(v, list):
        out.append(f"{what}: not a list")
        return []
    ok = []
    for b in v:
        if not (isinstance(b, list) and len(b) == 2 and isinstance(b[0], int) and lo <= b[0] <= hi
                and isinstance(b[1], list) and b[1] and all(_u16(x) for x in b[1])):
            out.append(f"{what}: bad burst {b!r} (address {lo:#x}..{hi:#x}, then a non-empty list of 16-bit words)")
            continue
        ok.append(b)
    return ok


def validate(plan, rid, row):
    out = []
    if not isinstance(plan, dict):
        return ["plan: not a JSON object"]
    keys = set(plan)
    if not KEYS <= keys or keys - KEYS - OPTIONAL:
        return [f"plan: keys {sorted(keys)}; required {sorted(KEYS)}, optional {sorted(OPTIONAL)}"]
    if plan["schema"] != "tb-b2-plan/1":
        out.append(f"schema {plan['schema']!r}")
    if plan["row"] != rid:
        out.append(f"row {plan['row']!r}, the run is {rid}")
    if row is None:
        out.append(f"row {rid}: unknown")
        return out
    if plan["proto"] != row["proto"]:
        out.append(f"proto {plan['proto']!r}, the row is {row['proto']}")
    if plan["clk"] != P.CLK_NS:
        out.append(f"clk {plan['clk']!r}, expected {P.CLK_NS}")
    w = plan["words"]
    if not (isinstance(w, list) and 1 <= len(w) <= 256 and all(_u16(x) for x in w)):
        out.append("words: 1..256 16-bit words")
    _burst_list(plan["cfg_bursts"], "cfg_bursts", 0, 0xFF, out)
    chip = _burst_list(plan["chip_cfg"], "chip_cfg", min(P.OSEL_ADDRS), max(P.OSEL_ADDRS), out)
    osel = {}
    for a, vs in chip:
        for j, v in enumerate(vs):
            if a + j not in P.OSEL_ADDRS:
                out.append(f"chip_cfg: address {a + j:#04x} is not an OSEL register (0x00-0x04 only)")
            osel[a + j] = v
    if plan["proto"] == "nec_tx":
        led = osel.get(P.OSEL_UIO_A, 0) & 0xF
        if not 1 <= led <= 4:
            out.append(f"chip_cfg: OSEL_UIO_A[3:0] = {led}, expected a vpin code 1-4 of core 0 (LED on uio[0])")
        rest = {a: v for a, v in osel.items() if a != P.OSEL_UIO_A}
        rest[P.OSEL_UIO_A] = osel.get(P.OSEL_UIO_A, 0) & ~0xF
        if any(rest.values()):
            out.append(f"chip_cfg: another OSEL field is nonzero ({ {hex(a): hex(v) for a, v in rest.items() if v} })")
    elif any(osel.values()):
        out.append(f"chip_cfg: an OSEL value is nonzero on a receiver ({ {hex(a): hex(v) for a, v in osel.items() if v} })")
    r = plan["regs"]
    if not (isinstance(r, list) and all(isinstance(x, list) and len(x) == 2 and isinstance(x[0], int)
                                        and 0 <= x[0] <= 4 and _u16(x[1]) for x in r)):
        out.append("regs: [[index 0..4, 16-bit value], ...]")
    pf = plan["prefill"]
    if not (isinstance(pf, list) and len(pf) <= 8 and all(_u16(x) for x in pf)):
        out.append("prefill: at most 8 16-bit words")
    rd = plan["reads"]
    if not (isinstance(rd, list) and all(isinstance(x, list) and len(x) == 2 and isinstance(x[0], int)
                                         and 0 <= x[0] <= 0xFF and isinstance(x[1], int) and 1 <= x[1] <= 64
                                         for x in rd)):
        out.append("reads: [[ra 0..0xFF, n 1..64], ...]")
    if "note" in plan and not isinstance(plan["note"], str):
        out.append("note: not a string")
    return out
