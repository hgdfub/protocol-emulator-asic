"""W7-P1 cocotb host: the transport-delay model of isa A.2.4 (isa:10121-10137 at w6 373eea05) and the A.2.2 frame
schedule (isa:10069-10077). Pure Python (no cocotb), so it is tested offline (tests/test_offline.py, tests/test_period.py).

Times are integer picoseconds. T = the run's chip clock period (W7-A1c, ruling W7-28; isa 10.7.1 at w7 396bf117:
the G-C host runs SCK = f_clk/D with D = 8 and G = t_CSH + t_CSW = 12 cycles, isa:9484-9489, :9507; A.2.2 gives a
50 MHz and a 40 MHz column, isa:10069-10077): 20 ns or 25 ns, set once per run by use_period() from the clock the
bench measured in the simulation (hostdrv.use_clock); T_PS is 25 ns until then. D_spi = 8. The transport delays
stay in ns as A.2.4 writes them.
Per run, one seed gives the constants (for that T):
  d_sck_ps, d_cs_ps, d_mosi_ps  host pin -> chip pad delay, each 10-20 ns, |d_sck - d_mosi| <= 5 ns (A.2.4)
  phase_ps                      the host's step grid: host events at phase + k T (the host is not phase-locked to the
                                chip clock in reality; a fixed per-run phase stands in for that)
Draws are on a 100 ps grid; a draw that puts a pad edge within 200 ps of a rising clock edge, or a host sample within
200 ps of a MISO change at the host, is redrawn (no same-time races in the simulator; a race there would be decided by
event order, not by the model).

Settings (A.2.4 table):
  good       t_io = 20 ns; sampler at the bit's own rising SCK edge (host time)
  bad_setup  t_io = (D_spi - 2) T + 10 ns (160 ns at 25 ns, 130 ns at 20 ns): every MISO bit reaches the sampler after
             its sampling edge
  bad_early  t_io = 20 ns; the sample of bit r is taken 2 T - 10 ns after the preceding rising SCK edge (host
             time; bit 0: after the CS_n fall, the edge that launches it), before the earliest launch of bit r
Layer 'off' is the host before the delay layer: every delay 0 and the edge sampler, whatever the setting (the red
record of the calibration check, docs/plans/w7-p1/README.md §4).

Frame (A.2.2 at the minimum CS_n timing, isa 10.7.1 "consecutive frames at the minimum CS_n timing"): CS_n falls at
step 0, rising SCK at t_CSS + D r = 8 + 8 r, high 4 steps (the last bit: 3 steps, so SCK is low at the CS_n rise), CS_n
rises t_CSH = 4 steps after the last rise, t_CSW = 8 steps of CS_n high; the next frame starts at the first grid
point at or after the end (next_start): G = t_CSH + t_CSW = 12 T. A sampler that samples later than 4 T after the
last rise (the W7-A2 late rows) keeps CS_n low until the first step after its last sample.
"""
import random

PERIODS_PS = (20000, 25000)     # A.2.2 columns: 50 MHz, 40 MHz
T_PS = 25000                    # the run's clock period: use_period()
D_SPI = 8
SCK_HI = 4          # SCK high steps (50 % duty)
T_CSS = 8           # CS_n fall -> first rise, steps
T_CSH = 4           # last rise -> CS_n rise, steps (>= 4 T; the last SCK high is cut to 3 steps: SCK low at the CS_n rise)
T_CSW = 8           # CS_n high between frames, steps (G = T_CSH + T_CSW = 12, isa 10.7.1)
MOSI_LEAD = 4       # MOSI bit r is set 4 steps before its rise (at the preceding SCK fall)
T_IO_PS = 20000
GRID_PS = 100
GUARD_PS = 200
SETTINGS = ("good", "bad_setup", "bad_early")
LAYERS = ("on", "off")
EARLY_OFFSET_PS = 2 * T_PS - 10000


def use_period(t_ps):
    """set T for this run (one of PERIODS_PS; anything else is refused)"""
    global T_PS, EARLY_OFFSET_PS
    if isinstance(t_ps, bool) or not isinstance(t_ps, int) or t_ps not in PERIODS_PS:
        raise ValueError(f"host period {t_ps!r} ps is not one of the A.2.2 clock periods {PERIODS_PS}")
    T_PS = t_ps
    EARLY_OFFSET_PS = 2 * T_PS - 10000


def check_period(p, clk_ps):
    """the host's parameters p against the chip clock the bench measured: T = the clock period, D_spi = 8, and the
    module's T the same (ValueError otherwise; W7-A1c)"""
    if clk_ps not in PERIODS_PS:
        raise ValueError(f"measured chip clock {clk_ps!r} ps is not one of the A.2.2 periods {PERIODS_PS}")
    if p.get("t_ps") != clk_ps or T_PS != clk_ps:
        raise ValueError(f"host T = {p.get('t_ps')} ps (module {T_PS} ps) is not the run's clock period {clk_ps} ps")
    if p.get("d_spi") != D_SPI:
        raise ValueError(f"host D_spi = {p.get('d_spi')}, not {D_SPI}")


def next_start(t, phase_ps):
    """the first host grid point (phase + k T) at or after t: where the host's next frame starts"""
    k = -((phase_ps - t) // T_PS)
    return phase_ps + k * T_PS


def _t_io(setting):
    return (D_SPI - 2) * T_PS + 10000 if setting == "bad_setup" else T_IO_PS


def _near(x, y):
    r = (x - y) % T_PS
    return min(r, T_PS - r) < GUARD_PS


def _ok(d):
    pos = T_PS // 2
    for k in ("d_sck_ps", "d_cs_ps", "d_mosi_ps"):
        if _near(d["phase_ps"] + d[k], pos):
            return False
    for st in SETTINGS:
        off = EARLY_OFFSET_PS if st == "bad_early" else 0
        if _near(d["phase_ps"] + off, pos + _t_io(st)) or _near(d["phase_ps"] + off, pos):
            return False
    return True


def draw(seed):
    """the per-run constants of one seed (reproducible; at most 1000 redraws, then ValueError)."""
    rng = random.Random(f"w7p1-host-delays-{seed}")
    for _ in range(1000):
        sck = 10000 + GRID_PS * rng.randrange(101)
        lo, hi = max(10000, sck - 5000), min(20000, sck + 5000)
        mosi = lo + GRID_PS * rng.randrange((hi - lo) // GRID_PS + 1)
        cs = 10000 + GRID_PS * rng.randrange(101)
        phase = GRID_PS * rng.randrange(T_PS // GRID_PS)
        d = {"d_sck_ps": sck, "d_cs_ps": cs, "d_mosi_ps": mosi, "phase_ps": phase}
        if _ok(d):
            return d
    raise ValueError(f"seed {seed}: no collision-free draw in 1000 tries")


def params(setting, d, layer="on"):
    """the host parameters of one setting for the draw d."""
    if setting not in SETTINGS:
        raise ValueError(f"unknown host setting {setting!r} (one of {SETTINGS})")
    if layer not in LAYERS:
        raise ValueError(f"unknown layer {layer!r} (on or off)")
    if layer == "off":
        return {"setting": setting, "layer": "off", "d_sck_ps": 0, "d_cs_ps": 0, "d_mosi_ps": 0, "t_io_ps": 0,
                "phase_ps": d["phase_ps"], "sample": "edge", "sample_offset_ps": 0, "d_spi": D_SPI, "t_ps": T_PS}
    early = setting == "bad_early"
    return {"setting": setting, "layer": "on", "d_sck_ps": d["d_sck_ps"], "d_cs_ps": d["d_cs_ps"],
            "d_mosi_ps": d["d_mosi_ps"], "t_io_ps": _t_io(setting), "phase_ps": d["phase_ps"],
            "sample": "early" if early else "edge", "sample_offset_ps": EARLY_OFFSET_PS if early else 0,
            "d_spi": D_SPI, "t_ps": T_PS}


def describe(p, seed):
    """the HOSTDELAY log line of a run."""
    ns = lambda x: f"{x / 1000:.1f}"  # noqa: E731
    return (f"HOSTDELAY seed={seed} setting={p['setting']} layer={p['layer']} d_sck_ns={ns(p['d_sck_ps'])} "
            f"d_cs_ns={ns(p['d_cs_ps'])} d_mosi_ns={ns(p['d_mosi_ps'])} "
            f"skew_sck_mosi_ns={ns(p['d_sck_ps'] - p['d_mosi_ps'])} t_io_ns={ns(p['t_io_ps'])} "
            f"phase_ns={ns(p['phase_ps'])} sampler={p['sample']}"
            + (f"(+{ns(p['sample_offset_ps'])}ns after the preceding rise)" if p["sample"] == "early" else "(own rise)")
            + f" D_spi={p['d_spi']} T_ns={ns(p['t_ps'])}")


def frame_events(nbits, sample, sample_offset_ps, cut_bits=None, sample_offset0_ps=0):
    """host-side events of one frame, times in ps from the CS_n fall (host time), sorted:
    (t, 'cs'|'sck'|'mosi'|'sample'|'end', value, bit). A sample event's value is None. 'end' is the end of t_CSW.
    cut_bits = k < nbits: CS_n is released after the k-th rising edge (a frame cut mid-way, A.3.1 H1).
    W7-A1 sampler 'before' (marginal hosts, docs/plans/w7-a1/README.md §5): bit r >= 1 is sampled sample_offset_ps
    before its own rising edge, bit 0 sample_offset0_ps before its own (first) rising edge; offsets that would take
    bit r before bit r - 1's sample, or bit 0 before the CS_n fall, raise ValueError.
    W7-A1c: CS_n rises t_CSH = 4 steps after the last rise (the last SCK high 3 steps, so SCK is low at the CS_n edge),
    or, for a sampler whose last sample is at or after that, at the first step after its last sample."""
    if sample not in ("edge", "early", "before"):
        raise ValueError(f"sampler {sample!r}")
    if sample == "before" and not (0 <= sample_offset_ps < D_SPI * T_PS and 0 <= sample_offset0_ps <= T_CSS * T_PS
                                   and T_CSS * T_PS - sample_offset0_ps < (T_CSS + D_SPI) * T_PS - sample_offset_ps):
        raise ValueError(f"before sampler offsets e={sample_offset_ps} e0={sample_offset0_ps} out of order")
    k = nbits if cut_bits is None else cut_bits
    if not 0 < k <= nbits:
        raise ValueError(f"cut_bits {cut_bits} for {nbits} bits")
    ev = [(0, 0, "cs", 0, None)]                   # (t, order, kind, value, bit); order: pins before samples
    rises = [(T_CSS + D_SPI * r) * T_PS for r in range(k)]
    samples = []
    for r in range(k):
        if sample == "edge":
            samples.append(rises[r])
        elif sample == "before":
            samples.append(rises[r] - (sample_offset0_ps if r == 0 else sample_offset_ps))
        else:
            samples.append((rises[r - 1] if r else 0) + sample_offset_ps)
    t_csh = T_CSH                                  # W7-A1c: t_CSH = 4 T, longer only for a sampler after 4 T
    if samples[-1] >= rises[-1] + t_csh * T_PS:
        t_csh = (samples[-1] - rises[-1]) // T_PS + 1
    cs_up = rises[-1] + t_csh * T_PS
    for r in range(k):
        tm = 0 if r == 0 else rises[r] - MOSI_LEAD * T_PS
        ev.append((tm, 1, "mosi", None, r))
        ev.append((rises[r], 0, "sck", 1, None))
        hi = SCK_HI if r < k - 1 else min(SCK_HI, t_csh - 1)     # the last SCK falls before the CS_n rise
        ev.append((rises[r] + hi * T_PS, 0, "sck", 0, None))
        ev.append((samples[r], 2, "sample", None, r))
    ev.append((cs_up, 0, "cs", 1, None))
    ev.append((cs_up + T_CSW * T_PS, 3, "end", None, None))
    ev.sort(key=lambda e: (e[0], e[1]))
    return [(t, kind, v, b) for t, _, kind, v, b in ev]
