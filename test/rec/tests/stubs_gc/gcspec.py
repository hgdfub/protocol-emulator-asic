"""W7-A3 stated bad gcspec for test_gc.py's red run: every row default (no family from the plan), no refusal."""
import importlib.util
import os

_p = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "gcspec.py"))
_s = importlib.util.spec_from_file_location("gcspec_real", _p)
real = importlib.util.module_from_spec(_s)
_s.loader.exec_module(real)
SpecError = real.SpecError
real.family = lambda plan: "default"
make = real.make
main = real.main
