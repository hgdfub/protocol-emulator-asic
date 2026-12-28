#!/usr/bin/env python3
"""W7-A3 offline tests of the G-C pieces of the merged bench that run outside the simulator (docs/plans/w7-a3/README.md
§2, §3): test/rec/gcspec.py (the static spec of a G-C row and its family) and test/rec/gcframes.py (frames.json from
the pin log, compared with the host's write log).
  spec-uart-default     a UART plan: family default, (4, 1), REC_CFG0 0x010D, period = the plan's clock, host a24,
                        max_cycles = bound + 300000, the trace pads of the map
  spec-spi-h8-default   an SPI plan with h = 8 (SCK = f/16): default
  spi-h4-fast           h = 4 (SCK = f/8): spi-fast, (4, 0), 0x0105
  spi-h5-fast           h = 5: spi-fast (f/12 < SCK <= f/8)
  spi-h6-default        h = 6 (SCK = f/12): default
  spi-h3-refused        h = 3 (SCK = f/6): SpecError (outside the A1 table)
  spec-i2c-default      an I2C plan: default
  spec-steps-match      the spec's steps against a synthetic frame list (bring-up NOP with BUSY then without, RECCFG,
                        map, READ 0x38, 3 host frames, RECCLOSE, two REC_STAT polls): content.match_spec gives marks
                        reccfg 2, map 3, recclose 8 and saved host_frames [5, 3]
  frames-good           a24 pin log of 3 frames and the host's log of them (CS_n fall in the host's cycle and the
                        next): GCFRAMES OK, frames.json has 3 frames with mosi, miso, first, ops and the names
                        test/rec/hostframes.py gives them (NOP, READ 38, RECCLOSE: check.py finds RECCFG by name)
  frames-count / -mosi / -miso / -c0 / -cut   the host log with one frame fewer, one MOSI byte changed, one MISO byte
                        changed, c0 two cycles early, a cut frame: GCFRAMES FAIL each
One PASS/FAIL line each, 'RECGC SUMMARY pass=N fail=M'; exit 1 on a failure. GC_IMPL=DIR imports gcspec and gcframes
from DIR (default test/rec; tests/stubs_gc is the stated bad implementation). Bounded by the synthetic inputs. Local
runs only through tools/hostguard/hostguard.sh."""
import copy
import importlib
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.dirname(HERE)
sys.path.insert(0, REC)
sys.path.insert(0, HERE)
import content  # noqa: E402
import hostframes as hf  # noqa: E402
from test_a24 import a24_frame  # noqa: E402
sys.path.insert(0, os.path.abspath(os.environ.get("GC_IMPL", REC)))
for m in ("gcspec", "gcframes"):
    sys.modules.pop(m, None)
gs = importlib.import_module("gcspec")
gf = importlib.import_module("gcframes")
RES = []

UART = {"run": "W-01.x.p25", "proto": "uart", "clk": 25, "bound": 1000}
SPI = {"run": "W-09.x.p20", "proto": "spi", "clk": 20, "bound": 2000, "peer": {"h": 8}}
I2C = {"run": "Q10.x.p25", "proto": "i2c", "clk": 25, "bound": 3000}


def case(name, cond, detail):
    RES.append(bool(cond))
    print(f"{'PASS' if cond else 'FAIL'} gc {name}: {detail}")


def spec_of(plan, h=None):
    p = copy.deepcopy(plan)
    if h is not None:
        p["peer"]["h"] = h
    try:
        return gs.make("K", p["run"], ["--want", "pass"], p), None
    except gs.SpecError as e:
        return None, str(e)


def spec_cases():
    s, _ = spec_of(UART)
    case("spec-uart-default", s and s["family"] == "default" and s["k_trace"] == 1 and s["cfg0"] == 0x010D
         and s["period_ns"] == 25 and s["host"] == "a24" and s["max_cycles"] == 301000 and s["kind"] == "gc"
         and s["trace_pads"] == {"0": [1], "1": [2], "2": [3], "3": [5]} and s["frame_pads"] == [0]
         and s["options"] == ["--want", "pass"], {k: s.get(k) for k in ("family", "cfg0", "max_cycles")} if s else s)
    for h, fam, cfg0 in ((8, "default", 0x010D), (4, "spi-fast", 0x0105), (5, "spi-fast", 0x0105),
                         (6, "default", 0x010D)):
        s, e = spec_of(SPI, h)
        nm = "spec-spi-h8-default" if h == 8 else f"spi-h{h}-{'fast' if fam == 'spi-fast' else 'default'}"
        case(nm, s and s["family"] == fam and s["cfg0"] == cfg0 and s["k_trace"] == (0 if fam == "spi-fast" else 1),
             (s["family"], hex(s["cfg0"])) if s else e)
    s, e = spec_of(SPI, 3)
    case("spi-h3-refused", s is None and e and "outside" in e, e or (s["family"], hex(s["cfg0"])))
    s, _ = spec_of(I2C)
    case("spec-i2c-default", s and s["family"] == "default" and s["cfg0"] == 0x010D, s and s["family"])


def miso_of(fr, s=0x80, data=None):
    m = [s, fr.ack] + [0x5A] * (len(fr.mosi) - 2)
    if data is not None:
        m[3:3 + len(data)] = data
    return m


def steps_case():
    s, _ = spec_of(UART)
    ws = lambda *w: [b for x in w for b in (x >> 8, x & 0xFF)]  # noqa: E731
    fl = [(hf.nop().mosi, miso_of(hf.nop(), 0xC0)), (hf.nop().mosi, miso_of(hf.nop(), 0x80)),
          (hf.reccfg(0x010D, 0).mosi, miso_of(hf.reccfg(0x010D, 0))),
          (hf.wcfg(3, 0, [0x460F, 0x4C12]).mosi, miso_of(hf.wcfg(3, 0, [0x460F, 0x4C12]))),
          (hf.read(0x38, 2).mosi, miso_of(hf.read(0x38, 2), data=ws(0x59C5, 0xA9CA))),
          (hf.wcfg(3, 1, [0x0020]).mosi, miso_of(hf.wcfg(3, 1, [0x0020]))),
          (hf.read(0x3A, 1).mosi, miso_of(hf.read(0x3A, 1), data=ws(3))),
          (hf.ctrl(0, 1).mosi, miso_of(hf.ctrl(0, 1))),
          (hf.recclose().mosi, miso_of(hf.recclose())),
          (hf.read(0x42, 1).mosi, miso_of(hf.read(0x42, 1), data=ws(0x0003))),
          (hf.read(0x42, 1).mosi, miso_of(hf.read(0x42, 1), data=ws(0x000A)))]
    frames = [{"mosi": list(m), "miso": list(x), "first": 100 * i} for i, (m, x) in enumerate(fl)]
    marks, saved, err = content.match_spec(s, frames)
    case("spec-steps-match", err is None and marks == {"reccfg": 2, "map": 3, "recclose": 8}
         and saved.get("host_frames") == [5, 3] and saved.get("id") == [0x59C5, 0xA9CA]
         and saved.get("rec_stat_end") == 0x000A, f"err={err} marks={marks} saved={saved}")


FR = [([0x01, 0x00], [0xC0, 0xFE]), ([0x02, 0x38, 0, 0, 0], [0x80, 0xFD, 0x5A, 0x59, 0xC5]),
      ([0x08, 0x00], [0x80, 0xF7])]


def write_pins(d, d_delta=0, lead=20):
    ui, uo, firsts = [0x40] * lead, [0] * lead, []
    for mosi, miso in FR:
        fu, fo, _, _ = a24_frame(mosi, miso, d_delta)
        firsts.append(len(ui))
        ui += fu + [0x40] * 6
        uo += fo + [0] * 6
    n = len(ui)
    with open(os.path.join(d, "pins.txt"), "w") as f:
        f.write("# W6-C5 pin log: n ui uio uo uioo uioe rstn (hex), change-only; period 20 ns\n")
        prev = None
        for c in range(n):
            row = (ui[c], 0, uo[c], 0, 0, 1)
            if row != prev:
                f.write(f"{c} " + " ".join(f"{x:02x}" for x in row[:5]) + " 1\n")
                prev = row
        f.write(f"end {n}\n")
    return firsts


def host_log(firsts, shift=(0, 1, 0)):
    return [{"c0": c - s, "mosi": bytes(m).hex(), "miso": bytes(x).hex(), "nbits": 8 * len(m), "cut": None}
            for (m, x), c, s in zip(FR, firsts, shift)]


def frames_case(name, edit, want_ok):
    d = tempfile.mkdtemp(prefix="w7a3-gc-")
    try:
        firsts = write_pins(d)
        hl = host_log(firsts)
        edit(hl)
        json.dump(hl, open(os.path.join(d, "host-frames.json"), "w"))
        try:
            ok, msg = gf.make(d)
        except Exception as e:                                      # noqa: BLE001
            ok, msg = False, f"raised {type(e).__name__}: {e}"
        fj = json.load(open(os.path.join(d, "frames.json"))) if os.path.exists(os.path.join(d, "frames.json")) else None
        good = ok == want_ok and (not want_ok or (fj and len(fj) == 3 and fj[1]["mosi"] == FR[1][0]
                                                   and fj[1]["miso"] == FR[1][1] and "ops" in fj[0]
                                                   and [f["name"] for f in fj] == ["NOP", "READ 38", "RECCLOSE"]))
        case(name, good, f"ok={ok} {msg}")
    finally:
        shutil.rmtree(d)


def main():
    spec_cases()
    steps_case()
    frames_case("frames-good", lambda hl: None, True)
    frames_case("frames-count", lambda hl: hl.pop(), False)
    frames_case("frames-mosi", lambda hl: hl[1].__setitem__("mosi", "0239000000"), False)
    frames_case("frames-miso", lambda hl: hl[1].__setitem__("miso", "80fd5a59c6"), False)
    frames_case("frames-c0", lambda hl: hl[2].__setitem__("c0", hl[2]["c0"] - 2), False)
    frames_case("frames-cut", lambda hl: hl[0].__setitem__("cut", 5), False)
    print(f"RECGC SUMMARY pass={sum(RES)} fail={len(RES) - sum(RES)} impl={os.environ.get('GC_IMPL', 'test/rec')}")
    return 0 if all(RES) else 1


if __name__ == "__main__":
    sys.exit(main())
