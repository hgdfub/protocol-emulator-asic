"""The r4 pin log of the tier-B B2 benches from value-change events (docs/plans/w11/judge-b2/PROFILE.md §0.6): the
bench records (t_ps, (ui, uio, uo, uioo, uioe, rstn)) after every change of those pins (cocotb ReadOnly); sample n is
the falling clock edge at (n + 1) * P and sees every change at or before it, so a change at t belongs to sample
ceil(t / P) - 1 (the last change of a sample wins). lines() gives the change-only lines of
tools/gd/tests/cal/calplan.pin_line (unchanged format) for the samples below n_end. Standard library and calplan."""
import calplan as cp


def lines(events, period_ps, n_end):
    out, prev = [], None
    groups = []
    for t, v in events:
        n = max(-(-t // period_ps) - 1, 0)
        if groups and groups[-1][0] == n:
            groups[-1][1] = v
        else:
            groups.append([n, v])
    for n, v in groups:
        if n >= n_end:
            break
        if v != prev:
            out.append(cp.pin_line(n, *v))
            prev = v
    return out


def offset(t0_ps, origin_ps, period_ps):
    """sample 0 at t0_ps (a falling edge) relative to edge 0 (a rising edge): the sample index of cycle 0 is -off"""
    if origin_ps is None:
        return None
    num = t0_ps - period_ps // 2 - origin_ps
    if num % period_ps:
        raise ValueError(f"sample 0 at {t0_ps} ps is not half a period after a rising edge (origin {origin_ps} ps)")
    return num // period_ps
