"""The firmware plan of the Manchester bench: schema check (W11-J, role 辰; PROFILE.md r1 §4).

check_fwplan(obj) -> (cfg, chip_cfg, regs, prefill) or ValueError. Schema gd-manchester-fwplan/1: exactly the keys
schema, source (an assembly file, repo-relative), cfg / chip_cfg / regs (lists of [addr 0..0xFF, value 0..0xFFFF]),
prefill (at most 8 words 0..0xFFFF). chip_cfg must write OSEL_UO_C (0x02) with a vpin code 1..4 of core 0 (isa
§9.5: code 1 + 4n + i), and no other output select (OSEL_UO_A 0x00, OSEL_UO_B 0x01, OSEL_UIO_A 0x03, OSEL_UIO_B
0x04) may be non-zero (PROFILE §2: two lines only)."""
SCHEMA = "gd-manchester-fwplan/1"
KEYS = {"schema", "source", "cfg", "chip_cfg", "regs", "prefill"}
OSEL = {0x00: "OSEL_UO_A", 0x01: "OSEL_UO_B", 0x02: "OSEL_UO_C", 0x03: "OSEL_UIO_A", 0x04: "OSEL_UIO_B"}


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _pairs(v, what, amax):
    if not isinstance(v, list):
        raise ValueError(f"{what} is not a list")
    out = []
    for x in v:
        if (not isinstance(x, list) or len(x) != 2 or not all(_int(y) for y in x)
                or not 0 <= x[0] <= amax or not 0 <= x[1] <= 0xFFFF):
            raise ValueError(f"{what}: entry {x!r} is not [addr 0..{amax:#x}, value 0..0xFFFF]")
        out.append(list(x))
    return out


def check_fwplan(fp):
    if not isinstance(fp, dict):
        raise ValueError("firmware plan is not a JSON object")
    if set(fp) != KEYS:
        raise ValueError(f"firmware plan keys {sorted(fp)}, expected {sorted(KEYS)} (PROFILE §4)")
    if fp["schema"] != SCHEMA:
        raise ValueError(f"schema {fp['schema']!r}, expected {SCHEMA!r}")
    if not isinstance(fp["source"], str) or not fp["source"].endswith(".s"):
        raise ValueError(f"source {fp['source']!r} is not an assembly file")
    cfg = _pairs(fp["cfg"], "cfg", 0xFF)
    chip = _pairs(fp["chip_cfg"], "chip_cfg", 0xFF)
    regs = _pairs(fp["regs"], "regs", 0xFF)
    pre = fp["prefill"]
    if not isinstance(pre, list) or len(pre) > 8 or not all(_int(w) and 0 <= w <= 0xFFFF for w in pre):
        raise ValueError(f"prefill {pre!r}: at most 8 words 0..0xFFFF")
    sel = [v for a, v in chip if a == 0x02]
    if not sel or not all(1 <= v <= 4 for v in sel):
        raise ValueError(f"chip_cfg must write OSEL_UO_C (0x02) with a vpin code 1..4 of core 0, got {sel!r}")
    for a, v in chip:
        if a in OSEL and a != 0x02 and v != 0:
            raise ValueError(f"chip_cfg writes {OSEL[a]} = {v:#06x}: only uo_out[6] may name a source (PROFILE §2)")
    return cfg, chip, regs, list(pre)
