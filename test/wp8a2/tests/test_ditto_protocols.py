#!/usr/bin/env python3
"""Tests of the pure helpers of test/wp8a2/ditto_protocols.py (the WP8a protocol rows: the WP8b matrix runs through
tools/ditto record and replay). Expected values are derived in the comments from the file names the matrix harnesses
write (test/proto_model: run_matrix.py writes model.txt; fp.py writes <tag>.pNN.txt per pass, tag fp, or fp<round>
for the reactive I2C hosts; probe and count runs are not the run) and from the ditto replay report line of
tools/ditto/runs.py ("per-cycle compare with the reference trace: N cycles, M mismatches").
Run: PYTHONDONTWRITEBYTECODE=1 python3 test/wp8a2/tests/test_ditto_protocols.py
     DP_IMPL=test/wp8a2/tests/stubs python3 ... runs the same tests against the stub (the red run).
"""
import os
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
if os.environ.get("DP_IMPL"):
    sys.path.insert(0, os.environ["DP_IMPL"])
import ditto_protocols as dp  # noqa: E402


class FinalScript(unittest.TestCase):
    def test_uart_single_run(self):
        # run_matrix.py: one model run, model.txt; expected.txt and cfg.json are not scripts
        self.assertEqual(dp.final_script(["cfg.json", "expected.txt", "model.txt", "model.vcd", "judge.vcd"]), "model.txt")

    def test_fixed_point_last_pass(self):
        # fp.py: the converged pass is the last one written
        self.assertEqual(dp.final_script(["fp.p01.txt", "fp.p02.txt", "fp.p03.txt", "fp.p03.vcd"]), "fp.p03.txt")
        self.assertEqual(dp.final_script(["fp.p09.txt", "fp.p10.txt"]), "fp.p10.txt")

    def test_reactive_rounds_and_probe(self):
        # run_i2c.py: rounds fp1, fp2, ... (the last round is the run); W-16's probe and the count runs are not
        names = ["probe.p01.txt", "probe.p02.txt", "fp1.p01.txt", "fp1.p05.txt", "fp2.p01.txt", "fp2.p04.txt",
                 "cnt1.001.txt", "count.003.txt"]
        self.assertEqual(dp.final_script(names), "fp2.p04.txt")
        self.assertEqual(dp.final_script(["fp10.p02.txt", "fp9.p07.txt"]), "fp10.p02.txt")

    def test_none(self):
        self.assertIsNone(dp.final_script(["probe.p01.txt", "count.001.txt", "cfg.json"]))


class Replay(unittest.TestCase):
    def test_mismatch_line(self):
        self.assertEqual(dp.mismatches("replay: per-cycle compare with the reference trace: 15101 cycles, 0 mismatches"),
                         (15101, 0))
        self.assertEqual(dp.mismatches("per-cycle compare with the reference trace: 4097 cycles, 2326 mismatches"),
                         (4097, 2326))
        self.assertIsNone(dp.mismatches("no RESULT line"))


def row(name, proto, period=20, cycles=10000, words=500, cps=4, ok=True, mm=0, ff41=3, ff42=4, ch41=2, ch42=5,
        win=300, ovf=None):
    return {"name": name, "group": proto, "period": period, "cycles": cycles, "words": words, "checkpoints": cps,
            "check_ok": ok, "replay_ok": ok, "replay_cyc": f"per-cycle compare with the reference trace: {cycles} "
            f"cycles, {mm} mismatches", "peak_ff41": ff41, "peak_ff42": ff42, "peak_chain41": ch41,
            "peak_chain42": ch42, "peak_win": win, "peak_win_pin": win - 10, "overflow42": ovf}


class Summary(unittest.TestCase):
    def test_per_protocol(self):
        rows = [row("a", "UART"), row("b", "UART", period=25, cycles=20000, words=900, cps=6, ff41=5, ch42=7, win=410),
                row("c", "I2C", cycles=1000, words=100, cps=2)]
        s = dp.protocol_summary(rows)
        self.assertEqual(sorted(s), ["I2C", "UART"])
        u = s["UART"]
        self.assertEqual((u["runs"], u["ok"], u["cycles"], u["words"], u["checkpoints"], u["mismatches"]),
                         (2, 2, 30000, 1400, 10, 0))
        # words/s over the run: 500 words / (10000 * 20 ns) = 2.5 M; 900 / (20000 * 25 ns) = 1.8 M; the max is kept
        self.assertAlmostEqual(u["max_rate_mwps"], 2.5)
        # densest 4096-cycle window: 300 / (4096 * 20 ns) = 3.662 M; 410 / (4096 * 25 ns) = 4.004 M
        self.assertAlmostEqual(u["max_window_mwps"], 410 / (4096 * 25e-9) / 1e6)
        self.assertEqual((u["peak_ff41"], u["peak_ff42"], u["peak_chain41"], u["peak_chain42"], u["overflow42"]),
                         (5, 4, 2, 7, 0))
        self.assertEqual(s["I2C"]["runs"], 1)
        # a run shorter than 4096 cycles: its window is the run (1000 cycles)
        self.assertAlmostEqual(s["I2C"]["max_window_mwps"], 300 / (1000 * 20e-9) / 1e6)

    def test_mismatch_and_errors_are_not_ok(self):
        rows = [row("a", "SPI"), row("b", "SPI", mm=3), row("c", "SPI", ok=False),
                {"name": "d", "group": "SPI", "error": "record: Drive_error"}, row("e", "SPI", ovf=1234),
                dict(row("f", "SPI"), check_ok=False)]          # the M/OP round trip differs, the replay passes
        s = dp.protocol_summary(rows)
        self.assertEqual(sorted(s), ["SPI"])
        s = s["SPI"]
        self.assertEqual((s["runs"], s["ok"], s["mismatches"], s["not_run"], s["overflow42"]), (6, 2, 3, 1, 1))
        self.assertEqual(sorted(s["bad"]), ["b", "c", "d", "f"])


if __name__ == "__main__":
    unittest.main()
