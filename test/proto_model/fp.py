"""Fixed-point replay (FP) of a peer against the reference model (W3 WP8b step B4 ②; sub-plan section 7 Q1).

The model run is open loop in time (tools/modelrun takes the external levels as a script), so a peer that
must react to the chip (an I2C slave or master, an SPI slave's MISO) is replayed to a fixed point:
  pass 1: the base script plus the peer's stimulus before it has seen the chip (peer.stimulus(None));
  pass k >= 2: the base script plus peer.stimulus(run of pass k-1): the peer's reaction to the chip's outputs of
            the previous pass. The peers are causal (a reaction at time t depends only on chip outputs before t),
            so every pass extends the prefix that agrees with the closed-loop solution.
  stop: the first pass k >= 2 whose chip outputs (pm.chip_outputs: every uo_out, uio_out, uio_oe change) are
        byte-identical to pass k-1's. Then the final stimulus is the peer's reaction to the final chip outputs
        (N9 (b)).
  failure: no such pass within K passes (K = 64), or a model run that fails (rc != 0). A failure is never a
        pass: FPResult.converged is False and .reason says why.
Every result records the number of passes and the wall clock (time.monotonic) of the whole replay.

fixed_point(base, peer, runner, out_dir, tag, K=64) -> FPResult
  base: pm.Script; peer: an object with stimulus(prev_run or None) -> [(t_ns, pad, level)];
  runner(script, out_dir, tag) -> pm.Run-like (rc, wave; the default is pm.run_modelrun).
"""
import hashlib
import time

import pm

K_DEFAULT = 64


class FPResult:
    def __init__(self):
        self.converged = False
        self.reason = ""
        self.passes = 0
        self.wall_s = 0.0
        self.digests = []      # sha256 of the chip outputs of every pass, in order
        self.stimuli = []      # the stimulus of every pass
        self.runs = []         # every pass's run
        self.final = None      # the converged pass's run

    def summary(self):
        st = "converged" if self.converged else "NOT CONVERGED"
        return (f"FP {st} after {self.passes} passes, wall {self.wall_s:.2f} s"
                + (f" ({self.reason})" if self.reason else "")
                + "; output sha256 per pass: " + " ".join(d[:12] for d in self.digests))


def fixed_point(base, peer, runner=None, out_dir=".", tag="fp", K=K_DEFAULT):
    if K < 2:
        raise ValueError("K must be at least 2 (convergence compares two passes)")
    runner = runner or pm.run_modelrun
    res = FPResult()
    t0 = time.monotonic()
    prev_run, prev_out = None, None
    try:
        for k in range(1, K + 1):
            stim = peer.stimulus(prev_run)
            run = runner(base.with_pads(stim), out_dir, f"{tag}.p{k:02d}")
            res.passes = k
            res.stimuli.append(stim)
            res.runs.append(run)
            if run.rc != 0 or run.wave is None:
                res.reason = f"pass {k}: model run failed (rc {run.rc}): {run.stderr.strip()[:300]}"
                return res
            out = pm.chip_outputs(run.wave)
            res.digests.append(hashlib.sha256(out).hexdigest())
            if prev_out is not None and out == prev_out:
                res.converged, res.final = True, run
                return res
            prev_run, prev_out = run, out
        res.reason = f"no two consecutive passes with identical chip outputs within K = {K}"
        return res
    finally:
        res.wall_s = time.monotonic() - t0
