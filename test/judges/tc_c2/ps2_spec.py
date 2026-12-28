#!/usr/bin/env python3
"""W11-JUDGE-C2 PS/2 device: rows and expected outcomes from the specification (role 壬; PROFILE.md §2).

spec_ref: IBM PS/2 Hardware Interface Technical Reference (May 1988), Keyboard and Auxiliary Device Controller
(Type 1) pp. 12-14 Fig. 7-9 (frame, device-to-host and host-to-device sequences and timings T1-T9), Keyboards
(101/102) pp. 27-28 (Resend FE after a bad input), pp. 38-40 (data output / input, 10 ms RTS check, 20 ms response,
framing error); excerpt docs/plans/w11/judge-c2/raw/ibm-hitr-excerpt.txt. Readings of PROFILE §9 Q-C2-2..6 as
r1 states them.

parse_row(line) -> row dict; frame_bits(byte, par) -> the 11 bits on the wire; expect(row) -> {"frames": [...],
"rx": [...], "tx_fifo": [...]}:
  frames: the bus sequence, dicts {"dir": "D"|"H", "byte": b, "kind": "ok"|"rs"|"par"|"frm"|"abort", "frm": N,
          "abort_k": K}; a device frame of kind "abort" is interrupted by the host after its K-th clock;
  rx:     [("B", b)] for a good host frame, [("BAD",)] for a host frame with a parity or framing error (§2.5);
  tx_fifo: the bytes the host must give the device (rx steps, minus the chip's own Resends, an aborted byte once).
Times in ns."""
US = 1000
T1 = (5 * US, 25 * US)          # DATA fall (start bit) to the 1st CLK fall (Fig. 8 T1)
T2_MIN = 5 * US                 # a device DATA change >= 5 us after a CLK rise and >= 5 us before the next fall (T2)
PHASE = (30 * US, 50 * US)      # CLK low / high phases (T3, T4, T7, T8)
T5 = 50 * US                    # no new device frame within 50 us of the last CLK rise of a frame (Q-C2-4)
ABORT = 100 * US                # the device ends its pulls within 100 us of a host CLK pull (Type 1 item 3, Q-C2-6)
RTS_MAX = 10_000 * US           # first device clock after a request-to-send (keyboard p. 40)
RESEND_MAX = 20_000 * US        # Resend after the line-control bit, host CLK hold not counted (keyboard p. 40)
LC_REL_MAX = 50 * US            # line-control bit released within T4 max of its clock's rise (Q-C2-3)
TARGET_TOL = 2 * US             # the row's half-period target +- 2 us (project rule, TC-3)
RESEND = 0xFE
STEP_KINDS = ("tx", "rx", "rs", "abort", "idle", "inhibit")


def parity(b):
    """the odd-parity bit: data bits plus parity hold an odd number of 1s (IBM Fig. 7)"""
    return 1 - (bin(b & 0xFF).count("1") & 1)


def frame_bits(b, par_ok=True):
    """start, D0..D7 (LSB first), parity (odd; inverted if not par_ok), stop"""
    p = parity(b) if par_ok else 1 - parity(b)
    return [0] + [(b >> i) & 1 for i in range(8)] + [p, 1]


def _hex(s, what):
    try:
        v = int(s, 16)
    except ValueError:
        raise ValueError(f"{what}: not hex: {s!r}") from None
    if not 0 <= v <= 0xFF:
        raise ValueError(f"{what}: {s} out of range")
    return v


def parse_step(tok):
    p = tok.split(":")
    k = p[0]
    if k == "tx":
        if len(p) not in (2, 3):
            raise ValueError(f"step {tok!r}")
        st = {"k": "tx", "b": _hex(p[1], tok), "err": None, "frm": 0}
        if len(p) == 3:
            if p[2] == "par":
                st["err"] = "par"
            elif p[2].startswith("frm") and p[2][3:].isdigit() and 1 <= int(p[2][3:]) <= 8:
                st["err"], st["frm"] = "frm", int(p[2][3:])
            else:
                raise ValueError(f"step {tok!r}: suffix must be par or frmN (N 1..8)")
        return st
    if k == "rx" and len(p) == 2:
        return {"k": "rx", "b": _hex(p[1], tok)}
    if k == "rs" and len(p) == 1:
        return {"k": "rs", "b": RESEND}
    if k == "abort" and len(p) == 2 and p[1].isdigit() and 1 <= int(p[1]) <= 9:
        return {"k": "abort", "K": int(p[1])}
    if k in ("idle", "inhibit") and len(p) == 2 and p[1].isdigit() and int(p[1]) > 0:
        return {"k": k, "us": int(p[1])}
    raise ValueError(f"step {tok!r}")


def parse_row(line):
    t = line.split("#", 1)[0].split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN STEP... expected")
    row = {"key": t[0], "plan": t[1], "line": " ".join(t), "steps": [], "half_us": 40, "inh0_us": 0, "ab": None,
           "want": "pass", "wait_us": 0}
    i = 2
    while i < len(t):
        a = t[i]
        if a == "--half":
            row["half_us"] = int(t[i + 1]); i += 2
        elif a == "--inh0":
            row["inh0_us"] = int(t[i + 1]); i += 2
        elif a == "--ab":
            if t[i + 1] not in ("A", "B"):
                raise ValueError(f"--ab {t[i + 1]}")
            row["ab"] = t[i + 1]; i += 2
        elif a == "--want":
            row["want"] = t[i + 1]; i += 2
        elif a == "--wait":
            row["wait_us"] = int(t[i + 1]); i += 2
        elif a.startswith("--"):
            raise ValueError(f"row {row['key']}: unknown option {a}")
        else:
            row["steps"].append(parse_step(a)); i += 1
    if not 30 <= row["half_us"] <= 50:
        raise ValueError(f"row {row['key']}: --half {row['half_us']} outside the spec window 30-50 us")
    if not row["steps"]:
        raise ValueError(f"row {row['key']}: no steps")
    expect(row)                       # validates the step sequence
    return row


def expect(row):
    frames, rx, tx = [], [], []
    steps = row["steps"]
    pending_rs = False
    pending_abort = None
    for i, s in enumerate(steps):
        k = s["k"]
        if pending_rs and k != "rs":
            raise ValueError(f"row {row['key']}: step {i}: a host frame with an error must be followed by rs")
        if k == "tx":
            if pending_abort is not None:
                raise ValueError(f"row {row['key']}: step {i}: the aborted byte must be received (rx) first")
            kind = s["err"] or "ok"
            frames.append({"dir": "H", "byte": s["b"], "kind": kind, "frm": s["frm"]})
            rx.append(("B", s["b"]) if s["err"] is None else ("BAD",))
            pending_rs = s["err"] is not None
        elif k == "rs":
            if not pending_rs:
                raise ValueError(f"row {row['key']}: step {i}: rs only right after a tx with :par or :frmN")
            frames.append({"dir": "D", "byte": RESEND, "kind": "rs"})
            pending_rs = False
        elif k == "abort":
            if pending_abort is not None:
                raise ValueError(f"row {row['key']}: step {i}: two aborts without the byte between")
            nxt = next((x for x in steps[i + 1:] if x["k"] == "rx"), None)
            if nxt is None:
                raise ValueError(f"row {row['key']}: step {i}: abort needs a later rx (the byte sent again, Q-C2-2)")
            pending_abort = s["K"]
            frames.append({"dir": "D", "byte": nxt["b"], "kind": "abort", "abort_k": s["K"]})
        elif k == "rx":
            frames.append({"dir": "D", "byte": s["b"], "kind": "ok"})
            tx.append(s["b"])
            pending_abort = None
    if pending_rs:
        raise ValueError(f"row {row['key']}: the last host frame has an error and no rs follows")
    if pending_abort is not None:
        raise ValueError(f"row {row['key']}: abort without the byte after it")
    return {"frames": frames, "rx": rx, "tx_fifo": tx}


def frame_text(f):
    s = f"{f['dir']}:{f['byte']:02X}"
    if f["kind"] != "ok":
        s += f":{f['kind']}" + (str(f.get("frm")) if f["kind"] == "frm" else "") + \
             (str(f.get("abort_k")) if f["kind"] == "abort" else "")
    return s
