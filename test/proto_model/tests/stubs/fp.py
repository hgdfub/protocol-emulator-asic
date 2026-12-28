"""RED STUB of test/proto_model/fp.py (same API, no behaviour): never runs a pass."""
K_DEFAULT = 64


class FPResult:
    def __init__(self):
        self.converged, self.reason, self.passes, self.wall_s = False, "", 0, 0.0
        self.digests, self.stimuli, self.runs, self.final = [], [], [], None

    def summary(self):
        return "stub"


def fixed_point(base, peer, runner=None, out_dir=".", tag="fp", K=K_DEFAULT):
    return FPResult()
