"""Judge views, cfg files and check-6 events for the WP8b checks (W3 WP8b step B4), to the input contract C1-C3
of docs/plans/w3-cal-ch2/BRIEF-CH2.txt and C6-C11 of BRIEF-CH2-WP8B-A.txt, with the rulings of
docs/plans/w3-cal-ch2/wp8b-a-rulings.txt (9w-3 = C11).

judge_view(pad_wave, protocol, pins) -> vcd1.Wave with only the protocol's lines and their pairs (C6):
  pins maps a line to a pad: "uio_<j>", "uo_<k>" (uo_out, output only) or "ui_<k>" (ui_in, input only).
  - chip-to-peer push-pull lines (uart_tx, spi_sck, spi_mosi, spi_cs_n) and spi_miso: line = <pad>_out while
    <pad>_oe = 1, else the test-bench pad level uio_in_j; on a uo pad: line = uo_out_k, __oe = 1, __out = uo_out_k;
  - open-drain lines (i2c_scl, i2c_sda): line = 0 if (oe and not out) else uio_in_j (the wired-AND, isa 9.7);
  - peer-to-chip uart_rx: the pad level (ui_in_k or uio_in_j) only, no pair (C6);
  every chip-drivable line keeps <line>__oe and <line>__out. The outer side is always the test-bench stimulus
  (ui_in/uio_in), never the v_* wires (V-13; N9 (d) checks it).
cfg(view, clk_ns, protocol, ...) -> dict: C3 plus the protocol object (C7 uart, C8 spi, C9 i2c), rx_words (C10)
  and expected_payload_file (C11). check_cfg(cfg) refuses a dict that leaves the contract (missing or extra
  keys, wrong types or values); every cfg the harness writes goes through it.
events(script_text, clk_ns, notes) -> the C3 "events" list for check 6 (isa 10.10 exemptions), derived from the
  script's OPs and pad events (step B4 ④):
    op reset CORE                      -> CORE_RESET, pads selecting that core's vpins
    op wcfg CORE 0x12 (VPIN_OD)        -> VPIN_OD, pads selecting that core's vpins
    op wcfg 3 0x00-0x02 / 0x03-0x04    -> XBAR, the uo_out / uio pads of that select register
    op wcfg 3 0x05 (LISTEN_CTL)        -> LISTEN_CTL, every uio and uo_out pad
    op mode_drive / mode_shadow CORE   -> MODE, pads selecting that core's vpins
    op clear_latch                     -> CLEAR_LATCH, the pads selecting ATTN (select code 13)
    ui_in_4 changing while LISTEN_EN=1 -> LISTEN_PORT in the cycle of the change (floor(t / clk_ns))
  "raw" OPs are decoded the same way (type 1 = WCFG, 2 = CTRL). An OP the boundary rejected (an "OP ...
  rejected" note of tools/modelrun) is dropped. Pads are named as test/judges/pads.py does: uo_out_<k>, uio_<j>.
  Only the clear-latch pads restrict the exemption (ruling 6w-1); the others are informative. rst_n_low is []:
  a model run has no chip reset after cycle -1 (CHIP_RESET does not occur).
"""
import json
import re

import pm
import vcd1

PUSH_PULL_OUT = ("uart_tx", "spi_sck", "spi_mosi", "spi_cs_n")
LINES = {"uart": ("uart_tx", "uart_rx"), "spi": ("spi_sck", "spi_mosi", "spi_cs_n", "spi_miso"),
         "i2c": ("i2c_scl", "i2c_sda")}


def _pad(spec):
    m = re.fullmatch(r"(uio|uo|ui)_(\d)", spec)
    if not m or (m.group(1) == "uio" and int(m.group(2)) > 7) or (m.group(1) != "uio" and int(m.group(2)) > 6):
        raise ValueError(f"bad pad {spec!r}")
    return m.group(1), int(m.group(2))


def _combine(srcs, fn):
    times = sorted({t for s in srcs for t, _ in s})
    out = []
    for t in times:
        v = fn(*[pm.value_at(s, t) for s in srcs])
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out


def judge_view(pw, protocol, pins):
    if protocol not in LINES or set(pins) != set(LINES[protocol]):
        raise ValueError(f"{protocol}: pins must name exactly {LINES.get(protocol)}")
    ch = {}
    for line in LINES[protocol]:
        kind, n = _pad(pins[line])
        if line == "uart_rx":
            if kind == "uo":
                raise ValueError("uart_rx must be an input pad (ui_<k> or uio_<j>)")
            ch[line] = list(pw.changes(f"ui_in_{n}" if kind == "ui" else f"uio_in_{n}"))
            continue
        if kind == "ui":
            raise ValueError(f"{line}: ui_in pads cannot be driven by the chip")
        if kind == "uo":
            if line.startswith("i2c") or line == "spi_miso":
                raise ValueError(f"{line} must be on a uio pad")
            o = list(pw.changes(f"uo_out_{n}"))
            ch[line], ch[line + "__oe"], ch[line + "__out"] = o, [(0, 1)], list(o)
            continue
        cin, cout, coe = (list(pw.changes(f"uio_{x}_{n}")) for x in ("in", "out", "oe"))
        if line.startswith("i2c"):
            ch[line] = _combine([cin, cout, coe], lambda i, o, e: 0 if (e and not o) else i)
        else:
            ch[line] = _combine([cin, cout, coe], lambda i, o, e: o if e else i)
        ch[line + "__oe"], ch[line + "__out"] = coe, cout
    return vcd1.Wave(ch, pw.end_time)


def view_text(wave):
    return vcd1.to_vcd_text(wave, module="judge")


# ---------------------------------------------------------------- cfg (C3, C7-C11)

_UART_BASE = {"baud": int, "data_bits": int, "parity": str, "stop_bits": int, "declared_tolerance_pct": float}


def cfg(clk_ns, protocol, view="judge", open_drain=(), events=(), rst_n_low=(), uart=None, spi=None, i2c=None,
        rx_words=None, expected_payload_file=None, payload_classes=None):
    c = {"view": view, "clk_ns": clk_ns, "protocol": protocol, "open_drain": list(open_drain),
         "events": list(events), "rst_n_low": [list(x) for x in rst_n_low]}
    for k, v in (("uart", uart), ("spi", spi), ("i2c", i2c)):
        if v is not None:
            c[k] = v
    if rx_words is not None:
        c["rx_words"] = [w if isinstance(w, str) else f"0x{w:04X}" for w in rx_words]
    if expected_payload_file is not None:
        c["expected_payload_file"] = expected_payload_file
    if payload_classes is not None:
        c["payload_classes"] = list(payload_classes)
    check_cfg(c)
    return c


def dump(c):
    check_cfg(c)
    return json.dumps(c, indent=1, sort_keys=True) + "\n"


class ContractError(ValueError):
    pass


def _need(cond, msg):
    if not cond:
        raise ContractError(msg)


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check_cfg(c):
    top = {"view", "clk_ns", "protocol", "open_drain", "events", "rst_n_low", "uart", "spi", "i2c", "rx_words",
           "expected_payload_file", "payload_classes"}
    _need(isinstance(c, dict), "cfg must be an object")
    _need(set(c) <= top, f"unknown cfg keys {sorted(set(c) - top)}")
    for k in ("view", "clk_ns", "protocol", "open_drain", "events", "rst_n_low"):
        _need(k in c, f"cfg lacks {k}")
    _need(c["view"] in ("pad", "judge"), "view must be pad or judge")
    _need(c["clk_ns"] in (20, 25), "clk_ns must be 20 or 25")
    _need(c["protocol"] in ("usb", "uart", "i2c", "spi", "none"), "bad protocol")
    _need(isinstance(c["open_drain"], list) and all(isinstance(x, str) for x in c["open_drain"]), "open_drain")
    for e in c["events"]:
        _need(isinstance(e, dict) and set(e) == {"cycle", "op", "pads"} and isinstance(e["cycle"], int)
              and e["op"] in ("CHIP_RESET", "CORE_RESET", "VPIN_OD", "XBAR", "LISTEN_CTL", "LISTEN_PORT", "MODE",
                              "CLEAR_LATCH") and isinstance(e["pads"], list), f"bad event {e!r}")
    _need(all(isinstance(r, list) and len(r) == 2 and all(isinstance(x, int) for x in r) for r in c["rst_n_low"]),
          "rst_n_low")
    p = c["protocol"]
    for k in ("uart", "spi", "i2c"):
        _need((k in c) == (p == k), f"protocol {p} with{'out' if p == k else ''} a {k} object")
    if p == "uart":
        _check_uart(c["uart"])
    if p == "spi":
        s = c["spi"]
        base = {"cpol", "cpha", "bit_order", "word_bits", "half_period_cycles"}
        _need(set(s) in (base, base | {"transfers"}), f"spi keys {sorted(s)}")
        for x in s.get("transfers", []):          # contract C12 (BRIEF-CH2-WP8B-A2.txt)
            _need(isinstance(x, dict) and set(x) == {"start_ns", "end_ns", "keep"}
                  and all(isinstance(x[k], int) and not isinstance(x[k], bool) for k in ("start_ns", "end_ns"))
                  and not isinstance(x["keep"], bool) and x["keep"] in (0, 1), f"spi transfer {x}")
        _need(s["cpol"] in (0, 1) and s["cpha"] in (0, 1) and s["bit_order"] in ("msb-first", "lsb-first")
              and s["word_bits"] in (8, 16) and _num(s["half_period_cycles"]) and s["half_period_cycles"] > 0,
              f"spi values {s}")
    if p == "i2c":
        i = c["i2c"]
        _need({"mode", "role", "configured_tlow_ns"} <= set(i) <= {"mode", "role", "configured_tlow_ns", "speed_hz",
                                                                    "timeout", "expected_sequence"}, f"i2c keys {sorted(i)}")
        _need(i["mode"] in ("Sm", "Fm") and i["role"] in ("master", "slave") and _num(i["configured_tlow_ns"]),
              f"i2c values {i}")
        if "speed_hz" in i:
            _need(i["speed_hz"] in (100000, 400000), "speed_hz")
        if "timeout" in i:
            to = i["timeout"]
            _need(set(to) == {"tr", "k_t", "c_f", "expect"} and isinstance(to["tr"], int) and isinstance(to["k_t"], int)
                  and to["c_f"] == 4 and to["expect"] in ("abort", "complete"), f"timeout {to}")
        if "expected_sequence" in i:
            _need(all(isinstance(x, str) and re.fullmatch(r"S|Sr|P|A|N|(AW|AR|DW|DR):[0-9A-F]{2}", x)
                      for x in i["expected_sequence"]), "expected_sequence tokens")
    if "rx_words" in c:
        _need(all(isinstance(w, str) and re.fullmatch(r"0x[0-9A-Fa-f]+", w) for w in c["rx_words"]), "rx_words")
    if "expected_payload_file" in c:
        _need(isinstance(c["expected_payload_file"], str) and c["expected_payload_file"].endswith(".expected.txt"),
              "expected_payload_file must be <case>.expected.txt (ruling 9w-3)")
    if "payload_classes" in c:
        _need(isinstance(c["payload_classes"], list) and c["payload_classes"], "payload_classes")


def _check_uart(u):
    base = set(_UART_BASE)
    extra = {"direction", "x_tx_pct", "decode_bit_ns", "segments", "claimed_class", "fifo_depth", "overrun", "frames"}
    _need(base <= set(u) <= base | extra, f"uart keys {sorted(u)}")
    _need(isinstance(u["baud"], int) and u["data_bits"] in (5, 6, 7, 8, 9) and u["parity"] in ("none", "odd", "even")
          and u["stop_bits"] in (1, 2) and _num(u["declared_tolerance_pct"]), f"uart values {u}")
    if "direction" in u:
        _need(u["direction"] in ("tx", "rx"), "direction")
    if "x_tx_pct" in u:
        _need(u["x_tx_pct"] in (0.0234375, 0.029296875), "x_tx_pct (C7: 0.0234375 at clk 20, 0.029296875 at 25)")
    if "decode_bit_ns" in u:
        _need(set(u["decode_bit_ns"]) == {"plus", "minus"} and all(_num(v) for v in u["decode_bit_ns"].values()),
              "decode_bit_ns")
    for s in u.get("segments", []):
        _need(set(s) == {"line", "kind", "start_ns", "end_ns", "sign", "bit_ns"} and s["line"] in ("uart_tx", "uart_rx")
              and s["kind"] in ("continuous", "sustained", "burst", "stimulus") and s["sign"] in ("+", "-", "0")
              and isinstance(s["start_ns"], int) and isinstance(s["end_ns"], int) and _num(s["bit_ns"]),
              f"segment {s}")
    if "claimed_class" in u:
        _need(u["claimed_class"] in ("sustained", "burst"), "claimed_class")
    if "fifo_depth" in u:
        _need(isinstance(u["fifo_depth"], int), "fifo_depth")
    if "overrun" in u:
        _need(u["overrun"] in (0, 1), "overrun")
    for f in u.get("frames", []):
        _need(set(f) == {"start_ns", "data", "parity_bit", "stop_bit"} and isinstance(f["start_ns"], int)
              and re.fullmatch(r"0x[0-9A-F]+", f["data"]) and f["parity_bit"] in (0, 1, None) and f["stop_bit"] in (0, 1),
              f"frame {f}")


# ---------------------------------------------------------------- contract C12 (W3 WP8b ruling Q14)

def spi_transfers(sck, cs, requests, word_bits):
    """Contract C12 "spi.transfers" (BRIEF-CH2-WP8B-A2.txt) from the judge view's spi_sck and spi_cs_n change lists
    and the host's requests [{"keep", "words", "request_ns"}] in order (keep = the KEEP bit of the header word,
    request_ns = when the host pushed the header). The SCK edges are given out in order, 2 * word_bits * words per
    transfer: end_ns = the transfer's last edge; start_ns = the last CS fall at or before its first edge (0 when CS
    is low from time 0, the first edge when CS never fell), or, after a KEEP transfer, request_ns ("the time its first
    SCK edge is due: the host's request time"). ValueError when the line has fewer edges than the requests need."""
    edges = [t for i, (t, v) in enumerate(sck) if i > 0 and v != sck[i - 1][1]]
    falls = [t for i, (t, v) in enumerate(cs) if i > 0 and v == 0 and cs[i - 1][1] == 1]
    out, k = [], 0
    for i, r in enumerate(requests):
        n = 2 * word_bits * r["words"]
        if k + n > len(edges):
            raise ValueError(f"C12: transfer {i} needs SCK edges {k + 1}..{k + n}, the line has {len(edges)}")
        first, last = edges[k], edges[k + n - 1]
        if i > 0 and requests[i - 1]["keep"]:
            start = r["request_ns"]
        else:
            f = [t for t in falls if t <= first]
            start = f[-1] if f else (0 if cs[0][1] == 0 else first)
        out.append({"start_ns": int(start), "end_ns": int(last), "keep": int(r["keep"])})
        k += n
    return out


# ---------------------------------------------------------------- check-6 events from a script (④)

def _osel_pads(osel_uo, osel_uio, codes):
    pads = [f"uo_out_{k}" for k in range(7) if osel_uo[k] in codes]
    pads += [f"uio_{j}" for j in range(8) if osel_uio[j] in codes]
    return pads


def _core_codes(n):
    return {1 + 4 * n + i for i in range(4)}


def events(script_text, clk_ns, notes=()):
    sc = pm.parse_script(script_text)
    rejected = set()
    for n in notes:
        m = re.match(r"cycle (\d+): OP .* rejected", n)
        if m:
            rejected.add(int(m.group(1)))
    osel_uo, osel_uio = [0] * 7, [0] * 8
    listen_en = 1
    out = []
    timeline = sorted([(c, "op", (kind, args)) for c, kind, args in sc["ops"]]
                      + [(t // clk_ns, "pad", (t, name, lv)) for t, name, lv in sc["pads"]], key=lambda x: (x[0], x[1]))
    last_ui4 = None
    for c, what, payload in timeline:
        if what == "pad":
            t, name, lv = payload
            if name == "ui_in_4":
                if last_ui4 is not None and lv != last_ui4 and listen_en and t > 0:
                    out.append({"cycle": t // clk_ns, "op": "LISTEN_PORT", "pads": []})
                last_ui4 = lv
            continue
        if c in rejected:
            continue
        kind, args = payload
        a = [int(x, 0) for x in args]
        if kind == "raw":
            typ, addr, data = a
            unit, low = addr >> 8, addr & 0xFF
            kind, a = {1: "wcfg", 2: "ctrl"}.get(typ, "other"), [unit, low, data]
            if kind == "ctrl":
                sub = low & 0xF
                kind = {1: "clear_latch" if unit == 3 else "start", 4: "reset", 5: "mode_drive", 6: "mode_shadow"}.get(sub, "other")
                a = [unit]
        if kind == "reset":
            out.append({"cycle": c, "op": "CORE_RESET", "pads": _osel_pads(osel_uo, osel_uio, _core_codes(a[0]))})
        elif kind in ("mode_drive", "mode_shadow"):
            out.append({"cycle": c, "op": "MODE", "pads": _osel_pads(osel_uo, osel_uio, _core_codes(a[0]))})
        elif kind == "clear_latch":
            out.append({"cycle": c, "op": "CLEAR_LATCH", "pads": _osel_pads(osel_uo, osel_uio, {13})})
        elif kind == "wcfg":
            unit, addr, data = a
            if unit < 3 and addr == 0x12:
                out.append({"cycle": c, "op": "VPIN_OD", "pads": _osel_pads(osel_uo, osel_uio, _core_codes(unit))})
            elif unit == 3 and addr in (0x00, 0x01, 0x02):
                base = {0: 0, 1: 3, 2: 6}[addr]
                nf = 1 if addr == 2 else 3
                pads = []
                for k in range(nf):
                    osel_uo[base + k] = (data >> (5 * k)) & 0x1F
                    pads.append(f"uo_out_{base + k}")
                out.append({"cycle": c, "op": "XBAR", "pads": pads})
            elif unit == 3 and addr in (0x03, 0x04):
                base = 0 if addr == 3 else 4
                pads = []
                for k in range(4):
                    osel_uio[base + k] = (data >> (4 * k)) & 0xF
                    pads.append(f"uio_{base + k}")
                out.append({"cycle": c, "op": "XBAR", "pads": pads})
            elif unit == 3 and addr == 0x05:
                listen_en = data & 1
                out.append({"cycle": c, "op": "LISTEN_CTL",
                            "pads": [f"uo_out_{k}" for k in range(7)] + [f"uio_{j}" for j in range(8)]})
    return out
