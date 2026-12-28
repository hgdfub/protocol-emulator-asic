#!/usr/bin/env python3
"""Test specs of the W6-C5 record bench (docs/plans/w6-c5/README.md §5, §9): one JSON file per test for rec_driver.py.

  specs.py OUTDIR --fixture-hex tools/modelrun/test/fixtures/wait_setx.hex --uart-hex X.hex --uart-cfg X.cfg

Bench constants (tape §12.7 L1542-1549 R1: W = 4, k_trace = 1; isa §9.5 L8530-8545 select codes):
  REC_CFG0 0x010D = TRACE_EN, W = 4 (field 2), k_trace 1, P_STREAM 12 (field 4), P_BOOT 8 (field 0)
  OSEL_UO_A 0x460F = uo_out[0] FRAME (15), uo_out[1] TRACE[0] (16), uo_out[2] TRACE[1] (17)
  OSEL_UO_B 0x0272 = uo_out[3] TRACE[2] (18), uo_out[4] TRACE[3] (19), uo_out[5] const 0
ui_in[4] (LISTEN pin) is held at 0 (tape §5.10 L727-733)."""
import json
import os
import sys

CFG0_R1 = 0x010D
CFG0_RD118 = 0x0F15          # TRACE_EN, W = 4, k_trace 2, P_STREAM 12, P_BOOT 15
OSEL_A, OSEL_B = 0x460F, 0x0272
PADS = {"frame_pads": [0], "trace_pads": {"0": [1], "1": [2], "2": [3], "3": [4]}}
UART_P = 50                  # cycles per bit, 1 Mbaud at 50 MHz (test/lockstep/f/fset.ml uart_p)
# test/lockstep/f/fset.ml uart_rx_cfg ~parity:true (uartcases host_config), uart_nco = nco 0x003200 0x001501
UART_RX_EXTRA = [(0x11, 0x0330), (0x00, 0x1000), (0x13, 0x0008), (0x08, 0x0012), (0x0D, 0x0020), (0x09, 0x0001),
                 (0x0A, 0x0000), (0x0C, 0x0000), (0x02, 0x3200), (0x03, 0x0000), (0x04, 0x1501), (0x05, 0x0000),
                 (0x06, 0x0000)]
UART_CHARS = [(0x3C, False), (0xA5, False), (0x81, True)]       # (char, bad parity): fset f-fw-uart-rx
UART_EXPECT = [0x078, 0x14A, 0x303]


def read_hex(path):
    return [int(x, 16) for x in open(path).read().split()]


def read_cfg(path):
    recs, wt, we = [], None, None
    for line in open(path):
        t = line.split()
        if not t:
            continue
        if t[0] == "config":
            recs.append((int(t[2], 16), int(t[3], 16)))
        elif t[0] == "wrap_target":
            wt = int(t[1], 16)
        elif t[0] == "wrap":
            we = int(t[1], 16)
    wrap = None if (wt is None and we is None) else (((255 if we is None else we) << 8) | (0 if wt is None else wt))
    return recs, wrap


def cfg_list(recs, wrap, extra):
    """fset.ml cfg_list: program records, then extras (later writes win, order of first appearance), then WRAP."""
    order, tbl = [], {}
    for a, x in list(recs) + list(extra):
        if a not in tbl:
            order.append(a)
        tbl[a] = x
    if wrap is not None and 0x10 not in dict(extra):
        if 0x10 not in tbl:
            order.append(0x10)
        tbl[0x10] = wrap
    return [(a, tbl[a]) for a in order]


def bursts(lst):
    """consecutive addresses in list order -> one WCFG burst each (NCO halves stay in one burst, isa A.6.4)."""
    out = []
    for a, x in lst:
        if out and out[-1][0] + len(out[-1][1]) == a:
            out[-1][1].append(x)
        else:
            out.append((a, [x]))
    return out


def prologue(cfg0, ui0=0x40):
    return [
        {"op": "reset", "cycles": 8, "ui": ui0},
        {"op": "nop_until_ready", "max": 40, "gap": 32},
        {"op": "frame", "kind": "reccfg", "args": [cfg0, 0], "label": "RECCFG", "mark": "reccfg"},
        {"op": "frame", "kind": "wcfg", "args": [3, 0x00, [OSEL_A, OSEL_B]], "label": "map", "mark": "map"},
        {"op": "read", "ra": 0x38, "n": 2, "save": "id"},
        {"op": "frame", "kind": "hifclr", "args": [0x9F], "label": "HIFCLR"},
    ]


def stream_end():
    return [
        {"op": "frame", "kind": "recclose", "label": "RECCLOSE", "mark": "recclose"},
        {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0A, "max": 400, "gap": 64, "save": "rec_stat_end",
         "label": "REC_STAT until STATE 2 and CHAIN_EMPTY"},
        {"op": "idle", "cycles": 20},
    ]


def uart_events(chars, t0, spacing):
    ev = []
    for k, (ch, bad) in enumerate(chars):
        par = bin(ch).count("1") & 1
        bits = [0] + [(ch >> i) & 1 for i in range(8)] + [par ^ (1 if bad else 0)] + [1]
        st = t0 + k * spacing
        for j, b in enumerate(bits):
            ev.append([st + j * UART_P, "ui", 3, b])
    return ev


def uart_load(hexw, recs, wrap):
    st = [{"op": "frame", "kind": "wprog", "args": [0, 0, hexw], "label": "load uart_rx"}]
    for a, ws in bursts(cfg_list(recs, wrap, UART_RX_EXTRA)):
        st.append({"op": "frame", "kind": "wcfg", "args": [0, a, ws], "label": f"config 0x{a:02X}"})
    st += [{"op": "frame", "kind": "wreg", "args": [0, 1, 0x1000], "label": "Y"},
           {"op": "frame", "kind": "wreg", "args": [0, 2, 9], "label": "TR = n + p"},
           {"op": "frame", "kind": "ctrl", "args": [0, 1], "label": "START core0", "mark": "start"}]
    return st


def specs(fixture_hex, uart_hex, uart_cfg):
    fx = read_hex(fixture_hex)
    uh = read_hex(uart_hex)
    recs, wrap = read_cfg(uart_cfg)
    base = {"period_ns": 20, "W": 4, "k_trace": 1, "cfg0": CFG0_R1, "cfg1": 0, **PADS}
    out = {}
    # W3 fixture 'turnaround' (tools/modelrun/test/fixtures/turnaround.txt): WPROG core0 wait_setx.hex, WCFG chip
    # 0x03 = 0x0001, 0x05 = 0, START; ui_in[0] rises 39 cycles after START (fixture: START 261, pad 300); run 59
    fixture_body = [
        {"op": "frame", "kind": "wprog", "args": [0, 0, fx], "label": "load wait_setx"},
        {"op": "frame", "kind": "wcfg", "args": [3, 0x03, [0x0001]], "label": "OSEL uio[0] = core0 vp0"},
        {"op": "frame", "kind": "wcfg", "args": [3, 0x05, [0x0000]], "label": "LISTEN_EN = 0"},
    ]
    start = {"op": "frame", "kind": "ctrl", "args": [0, 1], "label": "START core0", "mark": "start"}
    pin = {"op": "events", "anchor": "op:start", "list": [[39, "ui", 0, 1]]}
    out["fixture-stream"] = dict(base, name="fixture-stream", mode="STREAM", max_cycles=12000, source="turnaround",
                                 steps=prologue(CFG0_R1) + fixture_body + [start, pin, {"op": "idle", "cycles": 30}]
                                 + stream_end())
    out["fixture-boot"] = dict(base, name="fixture-boot", mode="BOOT", max_cycles=16000, source="turnaround",
                               steps=prologue(CFG0_R1) + fixture_body + [
                                   {"op": "frame", "kind": "recclose", "label": "RECCLOSE STREAM",
                                    "mark": "recclose_stream"},
                                   {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0A, "max": 100, "gap": 64,
                                    "save": "rec_stat_stream", "label": "REC_STAT until CHAIN_EMPTY"},
                                   {"op": "frame", "kind": "wcfg", "args": [3, 0x00, [0x0000, 0x0000]],
                                    "label": "unmap: restore the selects", "mark": "unmap"},
                                   {"op": "read", "ra": 0x44, "n": 1, "save": "rec_cfg0_at_arm"},
                                   {"op": "frame", "kind": "arm", "label": "ARM", "mark": "arm"},
                                   start, pin, {"op": "idle", "cycles": 300},
                                   {"op": "frame", "kind": "recclose", "label": "RECCLOSE BOOT", "mark": "recclose"},
                                   {"op": "poll", "ra": 0x42, "mask": 0x0F, "value": 0x0B, "max": 50, "gap": 32,
                                    "save": "rec_stat_end", "label": "REC_STAT until STATE 3 and CHAIN_EMPTY"},
                                   {"op": "rdboot"}, {"op": "idle", "cycles": 20}])
    # UART RX firmware (fset f-fw-uart-rx): line idle 1 from reset; 3 frames 13 bits apart; XFER pops 3 words
    ev = uart_events(UART_CHARS, 300, 13 * UART_P)
    out["uart"] = dict(base, name="uart", mode="STREAM", max_cycles=40000, source="fset f-fw-uart-rx",
                       expect_rx=UART_EXPECT,
                       steps=prologue(CFG0_R1, ui0=0x48) + uart_load(uh, recs, wrap) + [
                           {"op": "events", "anchor": "op:start", "list": ev}, {"op": "idle", "cycles": 300},
                           {"op": "frame", "kind": "xfer", "args": [3, 0, 3, 0, []], "label": "XFER pop 3",
                            "save": "rx"}] + stream_end())
    # longer than a checkpoint period: the three frames 5000 cycles apart, one pop after each; >= 3 scheduled
    # checkpoints after START
    steps = prologue(CFG0_R1, ui0=0x48) + uart_load(uh, recs, wrap)
    for k, chv in enumerate(UART_CHARS):
        anchor = "op:start" if k == 0 else f"op:pop{k - 1}"
        steps += [{"op": "events", "anchor": anchor, "list": uart_events([chv], 300 if k == 0 else 4000, 0)},
                  {"op": "idle", "cycles": 300},
                  {"op": "frame", "kind": "xfer", "args": [3, 0, 1, 0, []], "label": f"XFER pop {k}", "save": "rx",
                   "mark": f"pop{k}"}]
    steps += [{"op": "idle", "cycles": 3000}] + stream_end()
    out["long"] = dict(base, name="long", mode="STREAM", max_cycles=60000, source="fset f-fw-uart-rx, spread",
                       expect_rx=UART_EXPECT, min_cps_after_start=3, steps=steps)
    # record SRAM close to full: ui_in[0] toggles every 2 cycles 640 times (1 SHORT_PIN per 2 cycles; the trace port
    # sends 1 word per 8 cycles): about 1280 * (1/2 - 1/8) = 480 words in the chain, no OVERFLOW
    out["full"] = dict(base, name="full", mode="STREAM", max_cycles=30000, source="pin burst", min_peak_chain=450,
                       steps=prologue(CFG0_R1) + [{"op": "toggle", "bit": 0, "every": 2, "n": 640},
                                                  {"op": "idle", "cycles": 200}] + stream_end())
    # RD-118: W = 4, k_trace = 2; a backlog of words that carry 1s on every TRACE line in beats 1-3: M alternates
    # between 0x0FEF and 0x1EEE every 15 cycles (3 bits change: LONG_PIN 0x8FEF / 0x9EEE + interval 0x000F; 2 words
    # per 15 cycles against 1 per 16 sent; ui_in[4] stays 0); a WCFG of OSEL_UO_A that unmaps TRACE[1] (uo_out[2]
    # select 17 -> 0) whose OP lands in beat 1 of a word (OP 258 cycles after the frame's first cycle, effective
    # one cycle later: frame start = FRAME rise + 2 puts it 5 cycles into a 16-cycle word); 120 cycles later remap
    rd = dict(base, name="rd118", mode="STREAM", max_cycles=30000, source="RD-118 distinguishing stimulus",
              k_trace=2, cfg0=CFG0_RD118)
    rd["steps"] = prologue(CFG0_RD118) + [
        {"op": "pattern", "values": [[0x0F, 0x7F], [0x0E, 0xF7]], "every": 15, "n": 70},
        {"op": "phase", "pad": 0, "offset": 2, "max": 2000, "save": "frame_rise"},
        {"op": "frame", "kind": "wcfg", "args": [3, 0x00, [0x020F]], "label": "unmap TRACE[1]", "mark": "unmap"},
        {"op": "idle", "cycles": 120},
        {"op": "frame", "kind": "wcfg", "args": [3, 0x00, [OSEL_A]], "label": "remap TRACE[1]", "mark": "remap"},
        {"op": "poll", "ra": 0x42, "mask": 0x08, "value": 0x08, "max": 100, "gap": 64, "label": "drain"},
    ] + stream_end()
    out["rd118"] = rd
    return out


def main(argv):
    if len(argv) != 7 or argv[1] != "--fixture-hex" or argv[3] != "--uart-hex" or argv[5] != "--uart-cfg":
        print(__doc__)
        return 2
    os.makedirs(argv[0], exist_ok=True)
    for name, s in specs(argv[2], argv[4], argv[6]).items():
        with open(os.path.join(argv[0], name + ".json"), "w") as f:
            json.dump(s, f, indent=1)
    print(f"specs: {len(specs(argv[2], argv[4], argv[6]))} written to {argv[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
