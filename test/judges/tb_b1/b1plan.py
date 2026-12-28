"""The firmware plan schema tb-b1-plan/1 (docs/plans/w11/judge-b1/PROFILE.md 1.3): validate(plan, row_id, proto) ->
findings (empty = valid). Standard library only."""
import b1prof as P

REQUIRED = ("schema", "row", "proto", "clk", "words", "cfg_bursts", "chip_cfg", "regs", "prefill", "pushes", "reads")
OPTIONAL = ("note",)


def _is_int(x, lo, hi):
    return isinstance(x, int) and not isinstance(x, bool) and lo <= x <= hi


def _words(x, lo_n, hi_n):
    return isinstance(x, list) and lo_n <= len(x) <= hi_n and all(_is_int(w, 0, 0xFFFF) for w in x)


def _bursts(x):
    return isinstance(x, list) and all(isinstance(b, list) and len(b) == 2 and _is_int(b[0], 0, 0xFF)
                                       and _words(b[1], 1, 256) for b in x)


def validate(plan, row, proto):
    if not isinstance(plan, dict):
        return ["plan is not a JSON object"]
    f = []
    extra = sorted(set(plan) - set(REQUIRED) - set(OPTIONAL))
    if extra:
        f.append(f"unknown keys {extra}")
    missing = [k for k in REQUIRED if k not in plan]
    if missing:
        return f + [f"missing keys {missing}"]
    if plan["schema"] != "tb-b1-plan/1":
        f.append(f"schema {plan['schema']!r}")
    if plan["row"] != row:
        f.append(f"row {plan['row']!r}, the bench runs {row!r}")
    if plan["proto"] != proto:
        f.append(f"proto {plan['proto']!r}, the row is {proto!r}")
    if plan["clk"] != P.CLK_NS:
        f.append(f"clk {plan['clk']!r}, expected {P.CLK_NS}")
    if not _words(plan["words"], 1, 256):
        f.append("words: 1 to 256 words 0..0xFFFF")
    if not _bursts(plan["cfg_bursts"]):
        f.append("cfg_bursts: [[addr, [v, ...]], ...]")
    if not _bursts(plan["chip_cfg"]):
        f.append("chip_cfg: [[addr, [v, ...]], ...]")
    else:
        mask = P.UIO_MASK.get(proto, 0)
        for a, vs in plan["chip_cfg"]:
            if a != P.OSEL_UIO_A or len(vs) != 1:
                f.append(f"chip_cfg writes 0x{a:02X}..0x{a + len(vs) - 1:02X}; only OSEL_UIO_A (0x03) is allowed "
                         "(PROFILE 1.3)")
            elif vs[0] & ~mask:
                f.append(f"chip_cfg OSEL_UIO_A 0x{vs[0]:04X} sets fields outside 0x{mask:04X} (the {proto} pads)")
    regs = plan["regs"]
    if not (isinstance(regs, list) and all(isinstance(r, list) and len(r) == 2 and _is_int(r[0], 0, 4)
                                           and _is_int(r[1], 0, 0xFFFF) for r in regs)):
        f.append("regs: [[idx 0..4, v], ...]")
    if not _words(plan["prefill"], 0, 8):
        f.append("prefill: 0 to 8 words")
    pushes = plan["pushes"]
    if not (isinstance(pushes, list) and all(isinstance(p, list) and len(p) == 2 and _is_int(p[0], 0, 10**8)
                                             and _words(p[1], 1, 8) for p in pushes)):
        f.append("pushes: [[at >= 0, [1 to 8 words]], ...]")
    elif any(b[0] <= a[0] for a, b in zip(pushes, pushes[1:])):
        f.append("pushes: times must ascend")
    reads = plan["reads"]
    if not (isinstance(reads, list) and all(isinstance(r, list) and len(r) == 2 and _is_int(r[0], 0, 0xFF)
                                            and _is_int(r[1], 1, 64) for r in reads)):
        f.append("reads: [[ra, n 1..64], ...]")
    if "note" in plan and not isinstance(plan["note"], str):
        f.append("note must be a string")
    return f
