#!/usr/bin/env python3
"""Mutants of the pure-Python modules of test/proto_model (W3 WP8b step B4): one exact replacement each in a
scratch copy of the module directory, then tests/test_pure.py with PM_IMPL pointing at the copy. KILLED = the
tests ran (SUMMARY) and at least one FAIL line. An edit that does not apply exactly once is reported as NOT
KILLED. m0 (no edit) must pass. Host only (python3, standard library).
usage: python3 test/proto_model/tests/mutants_pure.py"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE.parent
MODS = ("fp.py", "hostops.py", "n9.py", "peers.py", "uartstim.py", "views.py")
MUTANTS = [
    # fp
    ("f1 convergence compares with pass k-2", "fp.py",
     "            prev_run, prev_out = run, out\n",
     "            prev_run, prev_out = run, (out if k % 2 else prev_out)\n"),
    ("f2 converged when the outputs differ", "fp.py", "if prev_out is not None and out == prev_out:",
     "if prev_out is not None and out != prev_out:"),
    ("f3 one pass fewer than K", "fp.py", "for k in range(1, K + 1):", "for k in range(1, K):"),
    ("f4 a failed run counts as converged", "fp.py",
     "                res.reason = f\"pass {k}: model run failed",
     "                res.converged = True\n                res.reason = f\"pass {k}: model run failed"),
    ("f5 the peer reacts to the first pass forever", "fp.py", "            prev_run, prev_out = run, out\n",
     "            prev_run, prev_out = (prev_run or run), out\n"),
    # peers
    ("p1 ACK pulled at the SCL fall (no hold)", "peers.py", "                        schedule(t + self.hd_ns, \"sda\", 1)",
     "                        schedule(t, \"sda\", 1)"),
    ("p2 any address ACKed", "peers.py", "st[\"match\"] = (byte >> 1) == self.address", "st[\"match\"] = True"),
    ("p3 read data LSB first", "peers.py", "bit = (byte >> (7 - st[\"rd_bit\"])) & 1", "bit = (byte >> st[\"rd_bit\"]) & 1"),
    ("p4 stretch released 1 us early", "peers.py", "schedule(t + self.stretch[c], \"scl\", 0)",
     "schedule(t + self.stretch[c] - 1000, \"scl\", 0)"),
    ("p5 stretch setup bound not checked", "peers.py", "            if ns - hd_ns < T_SU_STRETCH[mode]:",
     "            if False:"),
    ("p6 MISO window starts (h - 1) cycles after the launch", "peers.py", "dly = (self.h - 2) * self.clk_ns",
     "dly = (self.h - 1) * self.clk_ns"),
    ("p7 CPHA 0 launch on the leading edge", "peers.py",
     "launches.append(t0 if k == 0 else edges[2 * k - 1])", "launches.append(t0 if k == 0 else edges[2 * k])"),
    ("p8 no complement before the window", "peers.py", "for tt, v in ((tl, 1 - bit), (tl + dly, bit)):",
     "for tt, v in ((tl, bit), (tl + dly, bit)):"),
    # views
    ("v1 open-drain line taken as push-pull", "views.py",
     "ch[line] = _combine([cin, cout, coe], lambda i, o, e: 0 if (e and not o) else i)",
     "ch[line] = _combine([cin, cout, coe], lambda i, o, e: o if e else i)"),
    ("v2 x_tx_pct not checked", "views.py", "        _need(u[\"x_tx_pct\"] in (0.0234375, 0.029296875),",
     "        _need(True,"),
    ("v3 unknown cfg keys accepted", "views.py", "    _need(set(c) <= top, f\"unknown cfg keys", "    _need(True, f\"unknown cfg keys"),
    ("v4 rejected OPs kept as events", "views.py", "        if c in rejected:\n            continue\n", ""),
    ("v5 clear latch exempts every pad", "views.py",
     "\"pads\": _osel_pads(osel_uo, osel_uio, {13})})", "\"pads\": [f\"uio_{j}\" for j in range(8)]})"),
    ("v6 LISTEN_PORT one cycle late", "views.py", "out.append({\"cycle\": t // clk_ns, \"op\": \"LISTEN_PORT\"",
     "out.append({\"cycle\": t // clk_ns + 1, \"op\": \"LISTEN_PORT\""),
    ("v7 rx_words left as numbers", "views.py",
     "c[\"rx_words\"] = [w if isinstance(w, str) else f\"0x{w:04X}\" for w in rx_words]", "c[\"rx_words\"] = list(rx_words)"),
    # hostops
    ("h1 snapshot one bit late", "hostops.py", "\"snapshot\": r(7) + 2,", "\"snapshot\": r(8) + 2,"),
    ("h2 pop 3 cycles after the launch", "hostops.py", "\"pop\": [r(16 * j + 15) + 2 + 4 for j in range(n)],",
     "\"pop\": [r(16 * j + 15) + 2 + 3 for j in range(n)],"),
    ("h3 eff_rx ignores the snapshot count", "hostops.py", "eff_rx = min(f[\"n\"], rx_avail)", "eff_rx = f[\"n\"]"),
    ("h4 frame period without G", "hostops.py", "\"period\": 8 * d * k + g,", "\"period\": 8 * d * k,"),
    ("h5 counts asked with every OP (not only earlier frames')", "hostops.py",
     "        rx_avail = count_at(s, f[\"rr\"], \"RXF\", list(ops))",
     "        rx_avail = count_at(s, f[\"rr\"], \"RXF\", list(ops) + [(0, \"pop\", 0)])"),
    # uartstim
    ("u1 odd and even parity swapped", "uartstim.py", "    if parity == \"even\":\n        return ones & 1",
     "    if parity == \"even\":\n        return 1 - (ones & 1)"),
    ("u2 short low ends at the stop sample", "uartstim.py", "low = (1 + n + np_) * bit_ns + (3 * bit_ns) // 4",
     "low = (1 + n + np_) * bit_ns + bit_ns // 2"),
    ("u3 C7 stop bit sampled one cell early", "uartstim.py", "stop = _level(changes, centre(1 + n + np_))",
     "stop = _level(changes, centre(n + np_))"),
    ("u4 cocotb baud without the half ns", "uartstim.py", "b = 1e9 / (bit_ns + 0.5)", "b = 1e9 / bit_ns"),
    ("u5 break without margin", "uartstim.py", "seg = [(0, total + margin_bits * bit_ns)]", "seg = [(0, total)]"),
    # n9
    ("n1 tSU;DAT check off by one ns (<= for <)", "n9.py", "if rises and rises[0] - t < T_SU_DAT[mode]:",
     "if rises and rises[0] - t <= T_SU_DAT[mode]:"),
    ("n2 PI-1 not applied (chip SDA edges judged as the peer's)", "n9.py",
     "        if t in chip_sda_changes:\n            continue                                     # PI-1: the chip's\n", ""),
    ("n3 peer-spi window (h - 1) cycles", "n9.py", "    w = (h - 2) * clk_ns", "    w = (h - 1) * clk_ns"),
    ("n4 stimulus: a break row not required", "n9.py", "if kind == \"break\" and \"rx-break\" not in cls:",
     "if False and \"rx-break\" not in cls:"),
    ("n5 SDA change while SCL high not flagged", "n9.py", "        if pm.value_at(scl, t) != 0:", "        if False:"),
    ("n6 outer side not compared", "n9.py", "            if pm.value_at(lc, t) != pm.value_at(stim, t):", "            if False:"),
    # W3 WP8b ruling Q14 (W-06b glitch, C7 false start, glitch rows, contract C12)
    ("q1 a false start taken as a frame", "uartstim.py", "        if _level(changes, centre(0)) == 1:\n            continue",
     "        if False:\n            continue"),
    ("q2 a false start holds the receiver for a frame", "uartstim.py",
     "            continue                     # false start",
     "            t_ready = centre(1 + n + np_)\n            continue                     # false start"),
    ("q3 glitch half a bit wide", "uartstim.py", "w = (int(GLITCH_FRAC * 10) * bit_ns + 5) // 10", "w = (5 * bit_ns + 5) // 10"),
    ("q4 glitch width rounded down", "uartstim.py", "w = (int(GLITCH_FRAC * 10) * bit_ns + 5) // 10",
     "w = (int(GLITCH_FRAC * 10) * bit_ns) // 10"),
    ("q5 glitch rows judged", "n9.py", "        (gl if any(a <= r[0] < b for a, b in spans) else kept).append(r)",
     "        kept.append(r)"),
    ("q6 a glitch's rows run to the end", "n9.py", "spans.append((g, min(nxt) if nxt else float(\"inf\")))",
     "spans.append((g, float(\"inf\")))"),
    ("q7 a row at the next frame start taken as the glitch's", "n9.py", "any(a <= r[0] < b for a, b in spans)",
     "any(a <= r[0] <= b for a, b in spans)"),
    ("q8 C12 after KEEP: start at the CS fall", "views.py", "        if i > 0 and requests[i - 1][\"keep\"]:",
     "        if False:"),
    ("q9 C12 end one edge early", "views.py", "first, last = edges[k], edges[k + n - 1]", "first, last = edges[k], edges[k + n - 2]"),
    ("q10 C12 too few edges not refused", "views.py", "        if k + n > len(edges):", "        if False:"),
    ("q11 C12 keep value not checked", "views.py", "and not isinstance(x[\"keep\"], bool) and x[\"keep\"] in (0, 1), f\"spi transfer",
     ", f\"spi transfer"),
    ("q12 C12 CS low from time 0 not read", "views.py", "(0 if cs[0][1] == 0 else first)", "first"),
]


def run_tests(impl):
    env = dict(os.environ, PM_IMPL=str(impl), PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-I", str(HERE / "test_pure.py")], capture_output=True, text=True, env=env)
    out = (p.stdout + p.stderr).splitlines()
    return p.returncode, [l for l in out if l.startswith("SUMMARY")], [l for l in out if l.startswith("FAIL")], out


def main():
    scratch = pathlib.Path(tempfile.mkdtemp(prefix="pm-mut-"))
    ok = True
    try:
        for m in MODS:
            shutil.copy(SRC / m, scratch / m)
        rc, s, f, out = run_tests(scratch)
        good = rc == 0 and s and "0 failed" in s[-1]
        print(f"== m0 baseline: {s[-1] if s else 'no SUMMARY'} -> {'OK' if good else 'BAD'}", flush=True)
        if not good:
            print("\n".join(out[-20:]))
            sys.exit(1)
        killed = 0
        for name, mod, old, new in MUTANTS:
            text = (SRC / mod).read_text()
            if text.count(old) != 1:
                print(f"== {name}: EDIT DID NOT APPLY ({text.count(old)} matches) -> NOT KILLED")
                ok = False
                continue
            (scratch / mod).write_text(text.replace(old, new))
            try:
                rc, s, f, out = run_tests(scratch)
            finally:
                shutil.copy(SRC / mod, scratch / mod)
            if s and f:
                killed += 1
                print(f"== {name}: KILLED, {s[-1]}")
                for line in f[:3]:
                    print(f"     {line[:200]}")
            else:
                ok = False
                print(f"== {name}: NOT KILLED ({s[-1] if s else 'no SUMMARY: ' + ' | '.join(out[-3:])})")
        rc, s, f, out = run_tests(scratch)
        print(f"== m0 baseline (last): {s[-1] if s else 'no SUMMARY'}")
        print(f"RESULT: {killed} of {len(MUTANTS)} mutants killed")
        sys.exit(0 if ok and killed == len(MUTANTS) and rc == 0 else 1)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    main()
