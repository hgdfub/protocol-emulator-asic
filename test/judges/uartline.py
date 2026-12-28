"""UART line helpers shared by the WP8b checks N1, N2 and N8 (W3 WP8b step B5). Standard library only.

A line is a change list [(t_ns, level)] with a first entry at 0 (vcd1.Wave.changes). A frame has
cells = 1 (start) + n data + p parity + s stop bits, idle high (the brief's UART facts).
frame_starts(): frame starts as a receiver finds them: a fall from high is a start; after a start at s the next
start is the first fall at or after s + (1 + n + p + 0.5) * T, i.e. after the centre of the last data or parity bit,
so that data edges are never taken for a start and an early next start (inside the stop bits) is still found.
"""


def edges(changes, t0=None, t1=None):
    """The real changes after time 0, optionally restricted to the closed interval [t0, t1]."""
    out = []
    for i in range(1, len(changes)):
        t, v = changes[i]
        if v == changes[i - 1][1]:
            continue
        if (t0 is None or t >= t0) and (t1 is None or t <= t1):
            out.append((t, v))
    return out


def level_at(changes, t):
    v = changes[0][1]
    for tc, vc in changes:
        if tc <= t:
            v = vc
        else:
            break
    return v


def data_cells(n, parity):
    return 1 + n + (0 if parity == "none" else 1)


def frame_starts(changes, n, parity, bit_ns, t0=None, t1=None):
    cells = data_cells(n, parity)
    out = []
    ready = None
    for t, v in edges(changes, t0, t1):
        if v != 0:
            continue
        if ready is not None and t < ready:
            continue
        out.append(t)
        ready = t + (cells + 0.5) * bit_ns
    return out
