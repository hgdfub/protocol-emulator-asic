#!/usr/bin/env python3
"""W7-A1 README §8: the model cycle count of every W3 I2C matrix run (the W3 results.json of run4 has no 'end' for I2C,
unlike UART and SPI). Rebuilds each run's script head exactly as test/proto_model/run_i2c.py does (master_setup /
slave_setup with the assembled firmware) and reads its 'run END' line: END is the last model cycle of the run.
Needs pasm (dune build tools/asm/pasm.exe). Prints one line per run and
  W3CYCLES i2c n=N sum=S max=M run=NAME
usage: python3 test/host/w3cycles.py OUTDIR"""
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO / "test" / "proto_model"))
import i2ccases as ic  # noqa: E402
import run_i2c  # noqa: E402
import uartcases as uc  # noqa: E402


def main(out):
    b = {"master": uc.assemble(REPO / "fw/i2c/i2c_master.s", out, "i2c_master"),
         "slave": uc.assemble(REPO / "fw/i2c/i2c_slave.s", out, "i2c_slave")}
    rows = []
    for case in ic.all_cases():
        if case.role == "master":
            lines, start, _ = run_i2c.master_setup(case, b["master"])
        else:
            lines, start, _ = run_i2c.slave_setup(case, b["slave"])
        end = int([x for x in lines if x.startswith("run ")][-1].split()[1])
        rows.append((end, case.run))
        print(f"W3CYCLES-RUN i2c {case.run} start={start} end={end}")
    mx = max(rows)
    print(f"W3CYCLES i2c n={len(rows)} sum={sum(e for e, _ in rows)} max={mx[0]} run={mx[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
