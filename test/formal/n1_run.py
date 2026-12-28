#!/usr/bin/env python3
"""W7-F6 runner of the N1-UART jobs (role 壬; test/formal/README.md section 15; props/n1uart.md).

Runs the jobs of jobs_w7f6.py exactly as run_formal.py does (its run_job, result lines and checks, unchanged), with the
N1 view built here; run_formal.py itself is not changed. For a job with the key "n1" whose start (jobs.SNAPSHOTS) has
the key "n1":
  1. Pin. The chip (ROOT/tt/src/protoemu_chip.v) must be the pin 4d5de8f5 (sha256 6853e64e...3180), else BUILD-ERROR.
  1a. S1 pin (G11, W7-N1PIN; finding F2 of W7-N1G). The SRAM stand-in files the job builds with must have the pinned
     sha256 (S1PIN), else BUILD-ERROR "N1S1PIN" naming each differing file with its sha256 and the pinned one:
     views/sram_substitute.v of this runner's tree (the file run_formal.py copies; ROOT/test/formal/views/ when run, as
     documented, from the root of the tree given as --root) = the pin 4d5de8f5's; standin_prog_good.v and
     standin_rec_good.v of the stand-in directory (gen.exe test output of ROOT, or --standins DIR) = the values the M1
     receipt judged (runs w7m1c, w7m1d: docs/plans/w7-m1/raw/runC.txt, runD.txt).
  2. Judge. test/formal/n1uart/vendor/uart_rx.v and uart_tx.v must have the sha256 of the pinned, unmodified
     alexforencich/verilog-uart 1b867e53af73 (design v1:231; PIN file there), else BUILD-ERROR.
  3. Props freeze. The checker props/n1uart_<dir>_chk.sv (dir tx or rx, one file per direction) must be the one
     props/MANIFEST.sha256 lists (props_freeze.py), else BUILD-ERROR; --dev DIR takes the checker from DIR instead and prints "N1RUN DEV" (development runs only, never a
     record of a proof).
  4. Host script. The start's frames ("load", then "window") are scheduled at the A.2.2 minimum timings (schedule_min):
     CS_n falls in s, rising SCK in s+8+8i (high 4 cycles, t_CSS = 8), MOSI bit i changes 4 cycles after rise i-1 (setup
     and hold 4), CS_n rises 5 cycles after the last rise (t_CSH 5, SCK low one cycle before), next frame 8 cycles
     later (t_CSW 8). The driver fdrv has run_formal's interface and reset line (the load comparison runs it unchanged).
     The start cycle N is the CS_n fall of the first window frame; the driver keeps the script 4000 more cycles (every
     job's depth), unless the job has drv=False (audit: every pin free from the start) or drv=k, an integer 1..3999
     (the script kept k cycles after the start, then every pin free: a sub-model of the drv=False audit, round 2).
     rst_only=True (with an integer drv only): every pin keeps the 4000-cycle window except rst_n, free from step k.
     Any other drv value, or rst_only without an integer drv, is BUILD-ERROR (N1DRV).
  5. Top. ftop (generated, README 15): fdrv, the chip, a script counter ht (= fdrv's t), and the harness: TX: the free
     words W1, W2 latched from the free input n1_free in step 0 and put on MOSI for the XFER frame's bits (window frame
     "xfer"), the host's last SCK rise of W1/W2 as hdone; RX: ui_in[3] = the peer's line from the start on, the peer's
     tvalid free from the step after the start, tdata free. N1_LOADCMP (the load-comparison cover job): no override,
     no peer (tvalid 0), the chip's pins are fdrv's. The checker module n1_tx_chk / n1_rx_chk is instantiated as chk.
  6. Binding. Every "wire [W:0] x; // @BIND <t>" line of the checker module is bound after flatten by
     "connect -nounset -set chk.x <t'>" (t' = t for chip.<name>, chk.<t> for the judge instance names); a chip name must
     be declared in the pin with width W+1, a judge name in the vendor file with width W+1, else BUILD-ERROR.
  7. FREE (job n1 free=True; audit "start removed"): after the start simulation, the init value of every flip-flop
     whose source is the chip (protoemu_chip.v) is removed (at least 400 such flip-flops, none left with an init): the
     chip's registers start arbitrary, the SRAM words, the driver, the harness and the checker keep the start's values.
usage: n1_run.py --root TREE --out OUT [--dev DIR] JOB...
Prints run_formal's FJOB lines, "N1RUN job=<name> ..." VIEW lines, and "FORMAL SUMMARY ok=N wrong=M"; exit 0 iff M = 0.
"""
import argparse
import hashlib
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_formal as R  # noqa: E402
import props_freeze as PF  # noqa: E402

J = R.J
PIN_CHIP = "6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180"  # 4d5de8f5 (UPDATE-20261215 item 1)
VENDOR = {"uart_rx.v": "e686104e5ff2d25fa1504e8d08259cef508f2ec9c9e8cfa63364f3fcb39b9f5c",
          "uart_tx.v": "e9559ddebf124f8fbface06bf7091296baa78c7acab95a36b40a919663349d34"}
# G11 (module doc item 1a): sram_substitute.v at the pin 4d5de8f5; the two stand-ins as the M1 receipt (w7m1c, w7m1d)
S1PIN = {"sram_substitute.v": "6c5448ef0e84024ed7f8186beb3bf881447a0d858c508483405565f843d62184",
         "standin_prog_good.v": "ceb24c4e12d2e1d71d4069ad2045348abe9d9a7de93f9cc281b9bc8b11362039",
         "standin_rec_good.v": "ab7b0c16369afda52b237b50406aefa5cddd4a888a051cb3085794192ff0da59"}
STOP_AFTER = 4000
BIND = re.compile(r"^\s*wire\s+(?:\[(\d+):0\]\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*;\s*//\s*@BIND\s+(\S+)", re.M)
VDECL = re.compile(r"^\s*reg\s+(?:\[(\d+):0\]\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", re.M)
CUR = {"dev": None}


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def schedule_min(frames, first):
    """A.2.2 minimum timings (module doc item 4)."""
    plan, s = [], first
    for f in frames:
        nb = 8 * len(f)
        last = s + 8 + 8 * (nb - 1)
        plan.append(dict(start=s, end=last + 5, nbits=nb, bits="".join(f"{b:08b}" for b in f), last_rise=last))
        s = last + 5 + 8
    return plan


def fdrv_min(plan, stop, mod="fdrv"):
    body = []
    for k, p in enumerate(plan):
        s, n = p["start"], p["nbits"]
        hexb = " ".join("%02X" % int(p["bits"][i:i + 8], 2) for i in range(0, n, 8))
        body += [f"    // frame {k}: bytes {hexb}",
                 f"    if (t >= 16'd{s} && t < 16'd{p['end']}) begin csn = 1'b0;",
                 f"      if (t >= 16'd{s + 8} && t < 16'd{s + 8 * n + 4}) sck = ((t - 16'd{s}) & 16'd7) < 16'd4;",
                 f"      bi = (t < 16'd{s + 4}) ? 16'd0 : ((t - 16'd{s + 4}) >> 3);",
                 f"      if (bi > 16'd{n - 1}) bi = 16'd{n - 1};",
                 f"      mosi = |((F{k} >> (16'd{n - 1} - bi)) & {n}'d1);",
                 "    end"]
    params = "\n".join(f"  localparam [{p['nbits'] - 1}:0] F{k} = {p['nbits']}'b{p['bits']};" for k, p in enumerate(plan))
    return f"""// generated by test/formal/n1_run.py: scripted host at the A.2.2 minimum timings (README section 15; isa
// A.2.1-A.2.2): CS_n falls in s, rising SCK in s+8+8i (high 4 cycles), MOSI bit i from 4 cycles after rise i-1, CS_n
// rises 5 cycles after the last rise, 8 cycles high between frames. rst_n low in cycles 0-1, every other input 0.
// (Bits are selected by a shift, not by a variable part-select: no x fill, which the abc engines cannot read.)
`default_nettype none
module {mod} (input wire clk, output wire on, output reg rst_n, output reg [7:0] ui_in, output wire [7:0] uio_in);
  reg [15:0] t = 16'd0;
  always @(posedge clk) if (t != 16'hFFFF) t <= t + 16'd1;
  assign on = t < 16'd{stop};
  assign uio_in = 8'd0;
{params}
  reg sck, csn, mosi;
  reg [15:0] bi;
  always @(*) begin
    rst_n = t >= 16'd2; sck = 1'b0; csn = 1'b1; mosi = 1'b0; bi = 16'd0;
{chr(10).join(body)}
    ui_in = {{sck, csn, mosi, 5'b00000}};
  end
endmodule
`default_nettype wire
"""


def ftop_text(d, n, xf, rst_cut=None):
    head = f"""// generated by test/formal/n1_run.py (README section 15): the product chip under the scripted host fdrv and the
// N1 harness ({d.upper()}); start cycle N = {n} (the script counter ht equals fdrv's t)
`default_nettype none
// The chip's outputs are outputs of ftop: the whole chip stays in the model (no cone reduction to the property; the
// v1:260 load comparison needs every listed state in the start simulation, run w7f6-d1c)
module ftop (input wire clk, input wire rst_n_f, input wire [7:0] ui_in_f, input wire [7:0] uio_in_f,
             input wire [31:0] n1_free, output wire [7:0] uo_out, output wire [7:0] uio_out, output wire [7:0] uio_oe);
  wire on, d_rst_n;
  wire [7:0] d_ui, d_uio;
  fdrv drv (.clk(clk), .on(on), .rst_n(d_rst_n), .ui_in(d_ui), .uio_in(d_uio));
  reg [15:0] ht = 16'd0;
  always @(posedge clk) if (ht != 16'hFFFF) ht <= ht + 16'd1;
  wire active = ht >= 16'd{n};
"""
    if d == "tx":
        s, nb, last = xf["start"], xf["nbits"], xf["last_rise"]
        assert nb == 48, "the TX XFER frame has 6 bytes"
        body = f"""  // TX: the free words W1, W2 (latched in step 0), on MOSI for the XFER frame at cycle {s} (bits 0-47 = 8C 02 W1 W2)
  reg [15:0] w1 = 16'd0, w2 = 16'd0;
  always @(posedge clk) if (ht == 16'd{n}) begin w1 <= n1_free[31:16]; w2 <= n1_free[15:0]; end
  wire [47:0] xfr = {{8'h8C, 8'h02, w1, w2}};
  wire [15:0] xo = (ht < 16'd{s + 4}) ? 16'd0 : ((ht - 16'd{s + 4}) >> 3);
  wire [5:0] xi = (xo > 16'd47) ? 6'd47 : xo[5:0];
  wire xwin = ht >= 16'd{s} && ht < 16'd{xf['end']};
`ifdef N1_LOADCMP
  wire mosi = d_ui[5];
`else
  wire mosi = xwin ? |((xfr >> (6'd47 - xi)) & 48'd1) : d_ui[5];
`endif
  wire [1:0] hdone = {{ht == 16'd{s + 8 + 8 * 47}, ht == 16'd{s + 8 + 8 * 31}}};
  wire [7:0] ui_eff = on ? {{d_ui[7:6], mosi, d_ui[4:0]}} : ui_in_f;
  protoemu_chip chip (.clk(clk), .rst_n(on ? d_rst_n : rst_n_f), .ui_in(ui_eff), .uio_in(on ? d_uio : uio_in_f),
                      .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe));
  n1_tx_chk chk (.clk(clk), .active(active), .line(uo_out[4]), .hdone(hdone), .w1(w1), .w2(w2));
"""
        assert last == s + 8 + 8 * 47
    else:
        body = f"""  // RX: the peer's line on ui_in[3] from the start on; its tvalid free from the step after the start, tdata free
  wire ptxd;
`ifdef N1_LOADCMP
  wire tv = 1'b0;
`else
  wire tv = (ht > 16'd{n}) ? n1_free[8] : 1'b0;
`endif
  n1_rx_chk chk (.clk(clk), .active(active), .tv_free(tv), .td_free(n1_free[7:0]), .txd(ptxd));
  wire [7:0] ui_base = on ? d_ui : ui_in_f;
`ifdef N1_LOADCMP
  wire [7:0] ui_eff = ui_base;
`else
  wire [7:0] ui_eff = active ? {{ui_base[7:4], ptxd, ui_base[2:0]}} : ui_base;
`endif
  protoemu_chip chip (.clk(clk), .rst_n(on ? d_rst_n : rst_n_f), .ui_in(ui_eff), .uio_in(on ? d_uio : uio_in_f),
                      .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe));
"""
    if rst_cut is not None:  # rst_only (module doc item 4): rst_n free from cycle rst_cut, every other pin scripted
        old = ".rst_n(on ? d_rst_n : rst_n_f)"
        assert body.count(old) == 1
        body = body.replace(old, f".rst_n((on && ht < 16'd{rst_cut}) ? d_rst_n : rst_n_f)")
    return head + body + "endmodule\n`default_nettype wire\n"


def module_text(text, mod):
    m = re.search(r"^module\s+" + mod + r"\b.*?^endmodule\b", text, re.M | re.S)
    if not m:
        raise ValueError(f"N1: module {mod} not found in the checker")
    return m.group(0)


_BUILD = R.build_chip_view
_SCHEDULE, _FDRV, _FTOP = R.schedule, R.fdrv_text, R.FTOP


def build_n1_view(j, a, standins, d):
    src = os.path.join(a.root, a.chip)
    if sha(src) != PIN_CHIP:
        raise ValueError(f"N1PIN: chip {a.chip} sha256 {sha(src)[:16]} is not the pin 4d5de8f5 ({PIN_CHIP[:16]})")
    # G11: the S1 files exactly as run_formal.build_chip_view takes them (R.HERE at call time)
    s1 = {"sram_substitute.v": os.path.join(R.HERE, "views", "sram_substitute.v"),
          "standin_prog_good.v": os.path.join(standins, "m1", "standin_prog_good.v"),
          "standin_rec_good.v": os.path.join(standins, "m1", "standin_rec_good.v")}
    s1sha = {f: sha(p) for f, p in s1.items()}
    bad = [f"{f} ({s1[f]}) sha256 {s1sha[f]} is not the pinned {S1PIN[f]}" for f in S1PIN if s1sha[f] != S1PIN[f]]
    if bad:
        raise ValueError("N1S1PIN: " + "; ".join(bad) + " (sram_substitute.v: pin 4d5de8f5; stand-ins: M1 receipt "
                         "w7m1c, w7m1d)")
    vend = os.path.join(HERE, "n1uart", "vendor")
    for f, h in VENDOR.items():
        if sha(os.path.join(vend, f)) != h:
            raise ValueError(f"N1JUDGE: n1uart/vendor/{f} is not the pinned unmodified file (sha256 {h[:16]})")
    snap = J.SNAPSHOTS[j["init"]]["n1"]
    CHK = f"n1uart_{snap['dir']}_chk.sv"
    if CUR["dev"]:
        chk = os.path.join(CUR["dev"], CHK)
    else:
        chk = os.path.join(HERE, "props", CHK)
        PF.check([chk])
    plan = schedule_min(snap["load"] + snap["window"], snap["first"])
    nl = len(snap["load"])
    n = plan[nl]["start"]
    drv, rst_only = j["n1"]["drv"], j["n1"].get("rst_only", False)
    if not (isinstance(drv, bool) or (type(drv) is int and 0 < drv < STOP_AFTER)):
        raise ValueError(f"N1DRV: drv must be True, False or an integer 1..{STOP_AFTER - 1}, not {drv!r}")
    if rst_only is not False and (rst_only is not True or isinstance(drv, bool)):
        raise ValueError(f"N1DRV: rst_only={rst_only!r} needs an integer drv (got {drv!r})")
    if drv is True or rst_only:
        stop = n + STOP_AFTER
    else:
        stop = n + (0 if drv is False else drv)
    rst_cut = n + drv if rst_only else None
    xf = plan[nl + snap["xfer"]] if snap["xfer"] is not None else None
    # run_formal's build_chip_view with this start, the minimum-timing driver and the N1 top
    tmp = f"_N1_{j['name']}"
    J.SNAPSHOTS[tmp] = dict(frames=snap["load"] + snap["window"], first=snap["first"], cycle=n, drive_after=stop - n,
                            same_start=j["init"])
    R.schedule = schedule_min
    R.fdrv_text = fdrv_min
    R.FTOP = ftop_text(snap["dir"], n, xf, rst_cut)
    try:
        files, script, vlines = _BUILD(dict(j, props=[], init=tmp), a, standins, d)
    finally:
        R.schedule, R.fdrv_text, R.FTOP = _SCHEDULE, _FDRV, _FTOP
        del J.SNAPSHOTS[tmp]
    # checker and judge files
    shutil.copy(chk, os.path.join(d, CHK))
    for f in VENDOR:
        shutil.copy(os.path.join(vend, f), os.path.join(d, f))
    files += [os.path.join(d, CHK)] + [os.path.join(d, f) for f in VENDOR]
    defs = " ".join(f"-D{x}" for x in sorted(R.job_defines(j) - {"FORMAL"}))
    # binding (module doc item 6)
    mod = "n1_tx_chk" if snap["dir"] == "tx" else "n1_rx_chk"
    pin_decl = R.chip_decls(open(src).read())
    vdecl = {}
    for f, inst in (("uart_rx.v", "urx"), ("uart_tx.v", "utx")):
        for m in VDECL.finditer(open(os.path.join(vend, f)).read()):
            vdecl[f"{inst}.{m.group(2)}"] = int(m.group(1)) + 1 if m.group(1) else 1
    binds, probs = [], []
    for m in BIND.finditer(module_text(open(chk).read(), mod)):
        w, x, t = int(m.group(1)) + 1 if m.group(1) else 1, m.group(2), m.group(3)
        if t.startswith("chip."):
            got = pin_decl.get(t[5:], (None, None))[1]
            tgt = t
        else:
            got = vdecl.get(t)
            tgt = "chk." + t
        if got != w:
            probs.append(f"{x}: {t} " + ("not declared" if got is None else f"has width {got}, not {w}"))
        binds.append(f"connect -nounset -set chk.{x} {tgt}")
    if probs:
        raise ValueError("BINDING: " + "; ".join(probs))
    i = script.index("read_verilog -formal -sv fdrv.v ftop.v")
    script[i:i + 1] = [f"read_verilog -formal -sv {defs} fdrv.v ftop.v {CHK}".replace("  ", " "),
                       "read_verilog -formal " + " ".join(VENDOR)]
    i = script.index("prep -flatten -top ftop")
    script[i:i + 1] = ["hierarchy -check -top ftop", "proc", "flatten"] + binds + ["prep -top ftop"]
    if j["n1"].get("rom"):
        # fallback (a) of v1:281, EFFORT.txt 3 (a): ROM-ised program store. After the start simulation (the scrub and the
        # load have written the macros) every program macro's write enable is tied to 0, so its words are the loaded
        # image as constants (no program write happens after the start: the host sends no WPROG, isa §2.2.1)
        script += [f"connect -set chip.prog_sram_{k}.A_WEN 1'0" for k in range(3)]
        vlines.append("VIEW N1 ROM (substitution, v1:281 fallback (a), W定3): program macros prog_sram_0..2 write "
                      "enable tied to 0 after the start simulation: the loaded image is constant")
    if j["n1"].get("shrink"):
        # fallback (b) of v1:281, EFFORT.txt 3 (b), on top of (a): the ROM-ised program macros become constant logic.
        # memory_map turns each into words whose write enable is the constant 0; opt_dff makes each word its loaded
        # constant (D = Q, init kept); the read becomes a mux of constants, which opt folds to the used (non-zero)
        # words. The record macro is left as it is. Guards: exactly 3 program memories before, none after.
        assert j["n1"].get("rom"), "shrink needs rom"
        sel = "t:$mem_v2 a:src=*standin_prog_good.v* %i"
        script += ["opt -fast", f"select -assert-count 3 {sel}", f"memory_map {sel}", "opt_dff", "opt -fast",
                   f"select -assert-none {sel}", "select -assert-count 1 t:$mem_v2"]
        vlines.append("VIEW N1 SHRINK (substitution, v1:281 fallback (b), W定3): the ROM-ised program macros mapped to "
                      "constant logic (only the loaded non-zero words remain); the record macro unchanged")
    if j["n1"]["free"]:
        # the chip's flip-flops are selected by their source file, not by wire name: after async2sync the init values
        # sit on $auto wires (431 of them, runs w7f6-diag2..4, where "w:chip.*" removed none); the selection must not
        # be empty and no init may remain on it
        sel = "t:$*ff* a:src=*protoemu_chip.v* %i"
        script += [f"select -assert-min 400 {sel}",
                   f"setattr -unset init {sel} %co:+[Q] w:* %i",
                   f"select -assert-none {sel} %co:+[Q] w:* %i a:init %i"]
        vlines.append("VIEW N1 FREE: every init value of a chip register removed after the start simulation (audit: the "
                      "start removed; the SRAM words and the harness keep the start's values)")
    if rst_only:
        vlines.append(f"VIEW N1 RSTONLY: rst_n free from step {drv} (cycle {rst_cut}); every other pin keeps the script "
                      f"(driver window {STOP_AFTER} cycles): a sub-model of the driver-window audit")
    elif not isinstance(drv, bool):
        vlines.append(f"VIEW N1 CUT: the script kept {drv} cycles after the start, then every host pin free: a "
                      f"sub-model of the driver-window audit (drv=False)")
    vlines += [f"VIEW N1 S1PIN " + " ".join(f"{f} sha256={h}" for f, h in s1sha.items())
               + " (pinned: sram_substitute.v of the pin 4d5de8f5, stand-ins of the M1 receipt w7m1c/w7m1d)",
               f"VIEW N1 dir={snap['dir']} start={j['init']} N={n} driver_stop={stop} frames={len(plan)} "
               f"(load {nl}, window {len(plan) - nl}) timings=A.2.2-minimum",
               f"VIEW N1 checker {CHK} sha256={sha(chk)}{' DEV (not frozen)' if CUR['dev'] else ' (props freeze ok)'} "
               f"module={mod}; {len(binds)} @BIND name(s) bound",
               *[f"VIEW N1 judge {f} sha256={h} (pinned, unmodified)" for f, h in VENDOR.items()],
               f"VIEW N1 ftop.v sha256={sha(os.path.join(d, 'ftop.v'))} fdrv.v sha256={sha(os.path.join(d, 'fdrv.v'))}"]
    return files, script, vlines


def build_chip_view(j, a, standins, d):
    if "n1" in j:
        return build_n1_view(j, a, standins, d)
    return _BUILD(j, a, standins, d)


def main(argv):
    ap = argparse.ArgumentParser(prog="n1_run.py", add_help=False)
    ap.add_argument("--dev")
    a, rest = ap.parse_known_args(argv)
    a.rest = rest
    if a.dev:
        CUR["dev"] = os.path.abspath(a.dev)
        print(f"N1RUN DEV checker from {CUR['dev']} (development run, not a record)", flush=True)
    bad = [x for x in a.rest if not x.startswith("-") and x in {jj["name"] for jj in J.JOBS}
           and "n1" not in next(jj for jj in J.JOBS if jj["name"] == x)]
    if bad:
        print(f"n1_run.py: not N1 jobs: {' '.join(bad)}", file=sys.stderr)
        return 2
    R.build_chip_view = build_chip_view
    return R.main(a.rest)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
