"""W7-A3 stated bad gc_rec for test_gcrec.py's red run (in the image): the plan's chip WCFG words passed through
unchanged (no trace selects ORed in, nothing refused) and the spec's steps not checked."""
import importlib.util
import os

_p = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "gc_rec.py"))
_s = importlib.util.spec_from_file_location("gc_rec_real", _p)
real = importlib.util.module_from_spec(_s)
_s.loader.exec_module(real)
RecError = real.RecError
OSEL_A, OSEL_B = real.OSEL_A, real.OSEL_B


def merge_chip_cfg(chip_cfg):
    return [[a, list(vs)] for a, vs in chip_cfg]


def spec_parts(spec):
    return spec["cfg0"], [OSEL_A, OSEL_B], spec["steps"][7]
