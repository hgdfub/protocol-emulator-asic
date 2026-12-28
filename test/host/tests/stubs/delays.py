"""STATED BAD implementation of delays.py for the red run of tests/test_offline.py (HOST_IMPL=test/host/tests/stubs):
draws each delay independently (no SCK-MOSI skew limit, no collision guard), uses t_io = 20 ns for every setting and
the edge sampler for every setting, ignores layer 'off', and samples bit 0 of the early sampler at its rise.
Never used by the bench."""
import random
import sys
import os

_real = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
T_PS, D_SPI, SETTINGS, LAYERS = 25000, 8, ("good", "bad_setup", "bad_early"), ("on", "off")


def draw(seed):
    rng = random.Random(seed)
    return {"d_sck_ps": rng.randrange(10000, 20001), "d_cs_ps": rng.randrange(10000, 20001),
            "d_mosi_ps": rng.randrange(10000, 20001), "phase_ps": rng.randrange(T_PS)}


def params(setting, d, layer="on"):
    return {"setting": setting, "layer": layer, "d_sck_ps": d["d_sck_ps"], "d_cs_ps": d["d_cs_ps"],
            "d_mosi_ps": d["d_mosi_ps"], "t_io_ps": 20000, "phase_ps": d["phase_ps"], "sample": "edge",
            "sample_offset_ps": 0, "d_spi": D_SPI, "t_ps": T_PS}


def frame_events(nbits, sample, sample_offset_ps, cut_bits=None):
    k = nbits if cut_bits is None else cut_bits
    ev = [(0, "cs", 0, None)]
    for r in range(k):
        rise = (8 + 8 * r) * T_PS
        ev += [(rise - 4 * T_PS, "mosi", None, r), (rise, "sck", 1, None), (rise + 4 * T_PS, "sck", 0, None),
               (rise, "sample", None, r)]
    up = (8 + 8 * (k - 1) + 5) * T_PS
    ev += [(up, "cs", 1, None), (up + 8 * T_PS, "end", None, None)]
    return sorted(ev, key=lambda e: e[0])
