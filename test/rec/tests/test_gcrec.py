#!/usr/bin/env python3
"""W7-A3 tests of the pure parts of test/rec/gc_rec.py (docs/plans/w7-a3/README.md §2): run IN THE IMAGE (gc_rec
imports cocotb and the W7-A2 G-C modules; PYTHONPATH as docs/plans/w7-a3/a3-incont.sh sets it, HOST_REPO = the tree).
  merge-uo-b        the UART transmit word OSEL_UO_B 0x0020 (chip WCFG a = 1) is written 0x4C32
  merge-burst       a burst from a = 1 of two words: only the word at address 1 is ORed; a burst at a = 0x13 unchanged
  merge-other       chip words at other addresses unchanged
  refuse-osel-a     a chip word at address 0 (OSEL_UO_A): RecError
  refuse-osel-a-burst  a burst from a = 0 (covers address 0): RecError
  refuse-trace-b    an OSEL_UO_B word with the uo_out[3] field set (0x0003): RecError; with the uo_out[5] field
                    (0x0C00): RecError
  parts-good        spec_parts of a test/rec/gcspec.py spec (UART default and SPI spi-fast): (cfg0, map, poll)
  parts-bad-cfg0    the RECCFG step's cfg0 not the spec's cfg0: RecError
  parts-bad-map     the map step with another OSEL_UO_B word: RecError
  parts-bad-order   a step removed: RecError
  finish-unchanged  RecRun keeps W7-A2's finish (the G-C case ends where W7-N2's did; batch 1) and has epilogue();
                    DRIVER_VERSION w7a3-gc-2
One PASS/FAIL line each, 'RECGCREC SUMMARY pass=N fail=M'; exit 1 on a failure. GCREC_IMPL=DIR imports gc_rec from DIR
(default test/rec; tests/stubs_gcrec is the stated bad implementation)."""
import copy
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.dirname(HERE)
sys.path.insert(0, REC)
import gcspec  # noqa: E402
sys.path.insert(0, os.path.abspath(os.environ.get("GCREC_IMPL", REC)))
gr = importlib.import_module("gc_rec")
RES = []


def case(name, cond, detail):
    RES.append(bool(cond))
    print(f"{'PASS' if cond else 'FAIL'} gcrec {name}: {detail}")


def raises(fn, *a):
    try:
        r = fn(*a)
    except gr.RecError as e:
        return True, str(e)
    return False, f"no RecError: {r}"


def main():
    r = gr.merge_chip_cfg([[1, [0x0020]]])
    case("merge-uo-b", r == [[1, [0x4C32]]], r)
    r = gr.merge_chip_cfg([[1, [0x0020, 0x0005]], [0x13, [0x0000]]])
    case("merge-burst", r == [[1, [0x4C32, 0x0005]], [0x13, [0x0000]]], r)
    r = gr.merge_chip_cfg([[2, [0x2800]], [0x08, [0x0011]]])
    case("merge-other", r == [[2, [0x2800]], [0x08, [0x0011]]], r)
    ok, m = raises(gr.merge_chip_cfg, [[0, [0x0010]]])
    case("refuse-osel-a", ok, m)
    ok, m = raises(gr.merge_chip_cfg, [[0, [0x0000, 0x0020]]])
    case("refuse-osel-a-burst", ok, m)
    ok1, m1 = raises(gr.merge_chip_cfg, [[1, [0x0003]]])
    ok2, m2 = raises(gr.merge_chip_cfg, [[1, [0x0C00]]])
    case("refuse-trace-b", ok1 and ok2, f"{m1} | {m2}")
    su = gcspec.make("K", "W-01.x.p25", [], {"run": "W-01.x.p25", "proto": "uart", "clk": 25, "bound": 1000})
    ss = gcspec.make("K", "W-09.x.p20", [], {"run": "W-09.x.p20", "proto": "spi", "clk": 20, "bound": 1000,
                                             "peer": {"h": 4}})
    pu, ps = gr.spec_parts(su), gr.spec_parts(ss)
    case("parts-good", pu[0] == 0x010D and ps[0] == 0x0105 and pu[1] == [0x460F, 0x4C12] and pu[2]["ra"] == 0x42,
         (pu[0], ps[0], pu[1]))
    b = copy.deepcopy(su)
    b["steps"][2]["args"][0] = 0x0105
    ok, m = raises(gr.spec_parts, b)
    case("parts-bad-cfg0", ok, m)
    b = copy.deepcopy(su)
    b["steps"][3]["args"][2] = [0x460F, 0x4C32]
    ok, m = raises(gr.spec_parts, b)
    case("parts-bad-map", ok, m)
    b = copy.deepcopy(su)
    del b["steps"][4]
    try:
        ok, m = raises(gr.spec_parts, b)
    except Exception as e:                                          # noqa: BLE001  a crash is not a refusal
        ok, m = False, f"{type(e).__name__}: {e}"
    case("parts-bad-order", ok, m)
    rr = getattr(gr, "RecRun", None)                  # the stub has none (batch 2: an AttributeError ended its run)
    fin_same = rr is not None and "finish" not in vars(rr) and rr.finish is gr.gcrtl.Run.finish
    case("finish-unchanged", fin_same and callable(getattr(rr, "epilogue", None))
         and getattr(gr, "DRIVER_VERSION", None) == "w7a3-gc-2",
         f"RecRun: {rr is not None}; overrides finish: {rr is not None and 'finish' in vars(rr)}; epilogue: "
         f"{hasattr(rr, 'epilogue')}; driver {getattr(gr, 'DRIVER_VERSION', None)}")
    print(f"RECGCREC SUMMARY pass={sum(RES)} fail={len(RES) - sum(RES)} impl={os.environ.get('GCREC_IMPL', 'test/rec')}")
    return 0 if all(RES) else 1


if __name__ == "__main__":
    sys.exit(main())
