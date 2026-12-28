"""W7-A1 marginal hosts at the edge of the isa A.2.3 budget (ruling W7-6; derivation in docs/plans/w7-a1/README.md §5,
committed 5a6c1f09 before any run). The spec gives no sharp edge (README §5.3); these four rows are the README §5.4
PROPOSAL, not chosen values. Pure Python (no cocotb); tested offline by tests/test_marginal.py.

  tio_in     t_io = min((D-3)T - d_sck, 4T - d_cs) - eps          sampler at the own rising edge     proposed: pass
  tio_out    t_io = (D-2)T - d_sck + eps                           sampler at the own rising edge     proposed: fail
  early_in   t_io = 20 ns; bit r >= 1 sampled e = (D-3)T - d_sck - t_io - eps before its own edge,
             bit 0 e0 = 4T - d_cs - t_io - eps before its own edge                                    proposed: pass
  early_out  t_io = 20 ns; bit r >= 1 sampled e = (D-2)T - d_sck - t_io + eps before its own edge,
             bit 0 at its own edge                                                                    proposed: fail
eps = 1 ns. The other parameters are the good host's (delays.params('good', d)). P1's guard is kept as a check: a row
that puts a host sample within 0.2 ns of a MISO change at the host (the chip's rising clock edges, T/2 + k T, plus
t_io) raises ValueError (the clock is fixed, so the seed is refused, never shifted).
W7-A1c: T is the run's clock period (delays.T_PS after delays.use_period), read at each call."""
import delays

D = delays.D_SPI
EPS = 1000
T_IO_GOOD = delays.T_IO_PS
NAMES = ("tio_in", "tio_out", "early_in", "early_out")
PROPOSED = {"tio_in": "pass", "tio_out": "fail", "early_in": "pass", "early_out": "fail"}


def row(name, d):
    """(t_io, sampler, e, e0) of a row for the draw d (README §5.4 formulas)."""
    T = delays.T_PS
    a = (D - 3) * T - d["d_sck_ps"]          # (a): edge-launched bits, latency <= 3 T (isa:10084, :10093-10095)
    b = 4 * T - d["d_cs_ps"]                 # (b): bit 0, valid <= 4 T after the CS_n fall (isa:10086), t_CSS = 8 T
    c = (D - 2) * T - d["d_sck_ps"]          # (c): latency > 2 T for every compliant chip (isa:10084)
    if name == "tio_in":
        return min(a, b) - EPS, "edge", 0, 0
    if name == "tio_out":
        return c + EPS, "edge", 0, 0
    if name == "early_in":
        return T_IO_GOOD, "before", a - T_IO_GOOD - EPS, b - T_IO_GOOD - EPS
    if name == "early_out":
        return T_IO_GOOD, "before", c - T_IO_GOOD + EPS, 0
    raise ValueError(f"unknown marginal row {name!r} (one of {NAMES})")


def _near(x, y):
    T = delays.T_PS
    r = (x - y) % T
    return min(r, T - r) < delays.GUARD_PS


def params(name, d):
    t_io, sample, e, e0 = row(name, d)
    if t_io <= 0 or e < 0 or e0 < 0:
        raise ValueError(f"{name}: negative value for draw {d}")
    miso = delays.T_PS // 2 + t_io                     # MISO changes at the host: rising clock edges + t_io
    offs = (0,) if sample == "edge" else (e, e0)
    for o in offs:
        if _near(d["phase_ps"] - o, miso):
            raise ValueError(f"{name}: a host sample {(d['phase_ps'] - o) % delays.T_PS} ps into the period is within "
                             f"{delays.GUARD_PS} ps of a MISO change at {miso % delays.T_PS} ps (seed refused)")
    p = delays.params("good", d, "on")
    p.update({"setting": name, "t_io_ps": t_io, "sample": sample, "sample_offset_ps": e, "sample_offset0_ps": e0})
    return p


def describe(p, seed):
    ns = lambda x: f"{x / 1000:.1f}"  # noqa: E731
    smp = ("own rise" if p["sample"] == "edge" else
           f"bit r>=1 {ns(p['sample_offset_ps'])}ns and bit 0 {ns(p['sample_offset0_ps'])}ns before its own rise")
    return (f"HOSTDELAY seed={seed} setting={p['setting']} (W7-A1 marginal, proposed {PROPOSED[p['setting']]}) "
            f"layer={p['layer']} d_sck_ns={ns(p['d_sck_ps'])} d_cs_ns={ns(p['d_cs_ps'])} d_mosi_ns={ns(p['d_mosi_ps'])} "
            f"t_io_ns={ns(p['t_io_ps'])} phase_ns={ns(p['phase_ps'])} sampler=({smp}) D_spi={p['d_spi']} "
            f"T_ns={ns(p['t_ps'])}")
