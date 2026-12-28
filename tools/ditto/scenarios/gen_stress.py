#!/usr/bin/env python3
"""Generate the stress scenario of tools/ditto (W3 WP8a): a tools/modelrun script with all three cores running
and random toggles on all 13 external inputs, so that the self-drive mask (tape.md 2.3, 2.4) rises and falls
often, LISTEN (ui_in_4) gates the uio OEs now and then, and the cores branch on what they see.
Deterministic: random.Random(seed). Prints the script on stdout.

usage: gen_stress.py [--seed S] [--cycles N] [--gap G] [--listen-gap G4] [--hexdir DIR]

Programs (hand-encoded words, hw/isa/encoding.ml; scenarios/stress_c*.hex):
  core0  0 CA11 SETX vp0=1        drive uio[0] push-pull
         1 CA80 SETX vp3=0        open-drain vp3 pulls uio[2] low
         2 2905 JMP !P0, 5        P0 = VIS of uio_in[0] (INSEL0 = 5): the readback while driven, else the pad
         3 C810 SETV vp0=0
         4 0A07 JMP P1, 7         P1 = uio_in[1] (INSEL1 = 6, never driven)
         5 C910 SETD vp0=0        OE off: uio[0] is recorded again 3 cycles later
         6 0B00 JMP P2, 0         P2 = ui_in[4] (INSEL2 = 4, the LISTEN pin)
         7 C888 SETV vp3=1        open-drain release
         8 C911 SETD vp0=1        OE on
         9 0C02 JMP P3, 2         P3 = uio_in[2] (INSEL3 = 7, the open-drain pin: always recorded)
        10 C880 SETV vp3=0
        11 0500 JMP 0
  core1  2500 NOP; 0500 JMP 0
  core2  2900 JMP !P0, 0; 0901 JMP P0, 1; 0500 JMP 0   (follows ui_in[0], INSEL0 reset value 0)
Chip: uo_out[0] = core0 vp0; uio[0] = core0 vp0, uio[2] = core0 vp3 (open drain), uio[3] = ATTN; LISTEN_EN stays
1 except between two mid-run OPs. Mid-run OPs include two that the boundary rejects (a WPROG to a running core and
an OP of reserved type 7): every OP-bus value is recorded (tape.md 2.5).
"""
import argparse
import random
import sys

PADS = [f"ui_in_{i}" for i in range(5)] + [f"uio_in_{i}" for i in range(8)]


def script(seed=8, cycles=20000, gap=150, listen_gap=900, hexdir=".", period=20, first=1200):
    rnd = random.Random(seed)
    h = (lambda f: f"{hexdir.rstrip('/')}/{f}")
    lines = [f"# stress scenario: gen_stress.py --seed {seed} --cycles {cycles} --gap {gap} --listen-gap {listen_gap}",
             f"period {period}",
             f"load 256 0 {h('stress_c0.hex')}",
             f"load 268 1 {h('stress_c1.hex')}",
             f"load 270 2 {h('stress_c2.hex')}",
             "op 273 wcfg 3 0x00 0x0001    # uo_out[0] = core0 vp0",
             "op 274 wcfg 3 0x03 0xD401    # uio[0] = core0 vp0, uio[2] = core0 vp3, uio[3] = ATTN",
             "op 275 wcfg 0 0x11 0x7465    # INSEL: vp0 <- 5, vp1 <- 6, vp2 <- 4, vp3 <- 7",
             "op 276 wcfg 0 0x12 0x0008    # VPIN_OD: vp3 open drain",
             "op 277 start 0",
             "op 278 start 1",
             "op 279 start 2"]
    mid = [(3000, "wevt 0x05 0"), (3001, "push 1 0x1234"), (6000, "wcfg 3 0x05 0    # LISTEN_EN = 0"),
           (9000, "wcfg 3 0x05 1    # LISTEN_EN = 1"), (12000, "wprog 0 0 0xCA11    # core0 running: OP_REJ"),
           (12100, "raw 7 0x3FF 0xFFFF    # reserved type 7: OP_REJ"), (15000, "stop 2"), (15100, "start 2")]
    lines += [f"op {c} {o}" for c, o in mid if c < cycles]
    end_ns = cycles * period
    for name in PADS:
        mean = listen_gap if name == "ui_in_4" else gap
        t, level = first * period, 0
        while True:
            t += int(rnd.expovariate(1.0 / mean) * period) + 1
            if t >= end_ns:
                break
            level ^= 1
            lines.append(f"pad {t} {name} {level}")
    lines.append(f"run {cycles}")
    return "\n".join(lines) + "\n"


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=8)
    ap.add_argument("--cycles", type=int, default=20000)
    ap.add_argument("--gap", type=int, default=150)
    ap.add_argument("--listen-gap", type=int, default=900)
    ap.add_argument("--hexdir", default=".")
    a = ap.parse_args(argv)
    sys.stdout.write(script(a.seed, a.cycles, a.gap, a.listen_gap, a.hexdir))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
