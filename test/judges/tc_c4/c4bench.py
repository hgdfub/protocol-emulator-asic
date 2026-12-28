#!/usr/bin/env python3
"""W11-JUDGE-C4 bench helpers shared by the two peers (cocotb 2.0 on test/host/tb_host.v, unchanged, pad_mode 0).

PadShim: the push-pull pads of tb_host (od_mask bit = 0: uio_ext[j] = ext_en[j] ? ext_val_r[j] : dflt[j]) driven by
named sources ('host', 'ref'); a source drives a pad with 0 / 1 or releases it (None). Two sources driving one pad
at once is a contention: recorded in .errors (the first source keeps the pad).
level(sig) -> 0 / 1, or the simulator's text for anything else. ns_since(origin_ps) -> whole ns since edge 0."""


class PadShim:
    ORDER = ("host", "ref")

    def __init__(self, dut):
        self.dut, self.drv, self.errors = dut, {}, []
        self.en = self.val = 0

    def set(self, src, j, v, t_ns=None):
        self.drv[(src, j)] = v
        en = val = 0
        for (s, jj), x in sorted(self.drv.items(), key=lambda kv: self.ORDER.index(kv[0][0])):
            if x is None:
                continue
            if en >> jj & 1:
                self.errors.append(f"pad {jj} driven by two bench sources at {t_ns} ns")
                continue
            en |= 1 << jj
            val |= (1 if x else 0) << jj
        # no intermediate level: a pad being enabled gets its value first, a pad being released loses its
        # enable first (the order of test/judges/tc_c2/mdio_sta.MdioSta.drive)
        if en & ~self.en:
            self.dut.ext_val_r.value = val
            self.dut.ext_en.value = en
        else:
            self.dut.ext_en.value = en
            self.dut.ext_val_r.value = val
        self.en, self.val = en, val


def level(sig):
    s = str(sig.value)
    return int(s) if s in ("0", "1") else s


def ns_since(origin_ps):
    from hostdrv import now_ps
    d = now_ps() - origin_ps
    if d % 1000:
        raise ValueError(f"time {d} ps after edge 0 is not a whole ns")
    return d // 1000
