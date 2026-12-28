#!/usr/bin/env python3
"""RUN-036 halted-OP lemma: the run from reset in which the planted defect breaks it (SPEC.md).

  python3 -I -B docs/plans/w15/hop/hop.py --root TREE --out NEWDIR     (in the pinned image)

Simulates (Yosys sim) the frozen two-copy top test/formal/props/w7f2_hop_top.sv twice, on the chip as it is and with the
frozen plant test/formal/plants/w7f2_hop_vis_gate.json, from reset, with one SPI frame. Last line: HOP SUMMARY ok|bad.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ind"))
import prove as P  # noqa: E402

TOP = "props/w7f2_hop_top.sv"
PLANT = "w7f2_hop_vis_gate.json"
FRAME = [0x23, 0x00, 0x00, 0x01]   # WCFG, unit 3 (chip), OSEL_UO_A := 1 (uo_out[0] shows vpin 0 of core 0); isa A.6.4
START, HALF = 264, 4               # first cycle of the frame (the scrub ends at 256 + a few); half an SCK period, isa A.5
EXPECT = ["@HOP-REG chip_osel_uo_0"]
COVERS = ["@COVER-HOP_MDIFF", "@COVER-HOP_OP", "@COVER-HOP_PRE"]


def bench():
    """The pins of both copies: the same reset and SPI frame (ui_in[7:5] = SCK, CS_N, MOSI, SPI mode 0, MSB first);
    ui_in[0], an input the cores can see, is 1 in copy a and 0 in copy b."""
    bits = "".join(f"{b:08b}" for b in FRAME)
    end = START + HALF * (2 * len(bits) + 2)
    v = ["module hop_bench (input clk, input rst_n);", "  reg [9:0] t = 10'd0;", "  always @(posedge clk) t <= t + 10'd1;",
         f"  wire [{len(bits) - 1}:0] frame = {len(bits)}'b{bits};",
         f"  wire on = t >= 10'd{START} && t < 10'd{end};", f"  wire [9:0] s = (t - 10'd{START}) / {HALF};  // half periods since CS_N fell",
         f"  wire in_bits = on && s >= 10'd1 && s < 10'd{2 * len(bits) + 1};", "  wire [9:0] n = s - 10'd1;",
         f"  wire mosi = in_bits && frame[{len(bits) - 1} - (n >> 1)];", "  wire sck = in_bits && n[0];",
         "  wire [7:0] ui = {sck, !on, mosi, 5'd0};",
         "  w7f2_hop_top top (.clk(clk), .rst_n(rst_n), .ui_a(ui | 8'd1), .uio_a(8'd0), .ui_b(ui), .uio_b(8'd0));", "endmodule"]
    return "\n".join(v) + "\n", end + 30


def run(name, a, standins, planted):
    d = os.path.join(a.out, name)
    os.makedirs(d)
    formal = os.path.join(a.root, "test", "formal")
    chip = P.read(os.path.join(a.root, "tt", "src", "protoemu_chip.v"))
    plant = json.loads(P.read(os.path.join(formal, "plants", PLANT)))
    if hashlib.sha256(chip.encode()).hexdigest() != plant["chip_sha256"]:
        raise ValueError("the plant was written for another chip")
    for e in plant["edits"] if planted else []:
        if chip.count(e["anchor"]) != 1:
            raise ValueError("plant anchor")
        chip = chip.replace(e["anchor"], e["replacement"])
    copy_b, n = re.subn(r"^module protoemu_chip\b", "module protoemu_chip_b", chip, flags=re.M)
    if n != 1:
        raise ValueError("chip module")
    text, cycles = bench()
    top = P.read(os.path.join(formal, TOP))
    files = {"chip.v": chip, "chip_b.v": copy_b, "w7f2_hop_top.sv": top, "bench.sv": text,
             "part_cut.vh": "", "part_conn_a.vh": "", "part_conn_b.vh": ""}   # nothing is cut: both copies are whole chips
    for f, t in files.items():
        with open(os.path.join(d, f), "w") as h:
            h.write(t)
    for p in standins + [os.path.join(formal, "views", "sram_substitute.v")]:
        shutil.copy(p, d)
    lines = [x for x in top.splitlines() if "@BIND" in x and not x.lstrip().startswith("//")]
    bind = [re.fullmatch(r"\s*wire (?:\[\d+:0\] )?(\w+);\s*// @BIND ([ab]\.\S+)(?: .*)?", x) for x in lines]
    if not bind or None in bind:
        raise ValueError("a binding of the frozen top was not understood")
    sa, sb = (os.path.basename(x) for x in standins)
    script = [f"read_verilog -formal {sa}", "rename m1_standin formal_standin_prog", f"read_verilog -formal {sb}",
              "rename m1_standin formal_standin_rec", "read_verilog -formal sram_substitute.v", "read_verilog -formal -sv chip.v chip_b.v",
              "read_verilog -formal -sv -DCOVER_JOB -DINIT_FREE w7f2_hop_top.sv bench.sv", "hierarchy -check -top hop_bench", "proc", "flatten",
              *[f"connect -nounset -set top.{m.group(1)} top.{m.group(2)}" for m in bind],
              "memory -nomap", "prep -top hop_bench", "chformal -lower",
              f"sim -clock clk -resetn rst_n -rstlen 3 -zinit -n {cycles} hop_bench"]
    with open(os.path.join(d, "run.ys"), "w") as h:
        h.write("\n".join(script) + "\n")
    rc = P.run(["yosys", "-s", "run.ys"], d, os.path.join(d, "yosys.txt"), P.CAP)
    said = [x for x in P.read(os.path.join(d, "yosys.txt")).splitlines() if re.search(r"(Assertion|Assumption|Cover)\b.*\b(failed|reached)", x)]
    src = top.splitlines()
    got = {"failed": [], "reached": []}
    for x in said:
        m = re.search(r"w7f2_hop_top\.sv:(\d+)\.", x)
        tag = re.search(r"// (@[\w-]+(?: \w+)?)", src[int(m.group(1)) - 1]) if m else None
        got["failed" if "failed" in x else "reached"].append(tag.group(1) if tag else x[:120])
    fails = sorted(set(got["failed"]))   # the simulator reports a cycle once per clock phase
    cov = sorted({t.split()[0] for t in got["reached"]})
    ok = rc == 0 and fails == (EXPECT if planted else []) and cov == COVERS
    print(f"HOP RUN {name} rc={rc} cycles={cycles} bindings={len(bind)} failed={'; '.join(fails[:5]) or '-'} "
          f"covers={','.join(cov) or '-'} {'OK' if ok else 'WRONG'}", flush=True)
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    a.root, a.out = os.path.abspath(a.root), os.path.abspath(a.out)
    os.makedirs(a.out)
    sys.path.insert(0, os.path.join(a.root, "test", "formal"))
    import f5_run as F5
    F5.PF.check([os.path.join(a.root, "test", "formal", TOP)])   # the frozen file is the one in the manifest
    log = os.path.join(a.out, "standins.txt")
    rc = P.run([sys.executable, "-I", "-B", os.path.join(HERE, "..", "ind", "prove.py"), "--standins", a.root, a.out], a.root, log, 1500)
    where = re.findall(r"^STANDINS (.*)$", P.read(log), re.M)
    if rc != 0 or not where:
        raise SystemExit("hop.py: no memory stand-ins: " + P.tail(log))
    std = [os.path.join(where[-1], "m1", f"standin_{x}_good.v") for x in ("prog", "rec")]
    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        res = list(ex.map(lambda r: run(r[0], a, std, r[1]), (("good", False), ("planted", True))))
    print(f"HOP SUMMARY {'ok' if all(res) else 'bad'} runs={len(res)}")
    return 0 if all(res) else 1


if __name__ == "__main__":
    sys.exit(main())
