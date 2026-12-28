#!/usr/bin/env python3
"""W11-JUDGE-C3 WS2812 forwarding pixel: rows and expected outcomes (docs/plans/w11/judge-c3/PROFILE.md section 3).
Written from the Worldsemi WS2812B data sheet (docs/plans/w11/judge-c3/raw/ws2812b-excerpt.txt, 'WSB Lnn') and the
sigrok 0.5.3 rgb_led_ws281x decoder source (raw/sigrok-can-ws281x-0.5.3.txt, 'SRD ws Lnnn'); no firmware was read.
Standard library only.

Row: KEY PLAN FRAME... [--t T0H,T0L,T1H,T1L] [--gap US] [--ab A|B] [--want W]
FRAME = x:PIX.PIX...[/N]: PIX six hex digits GGRRBB as on the wire (high bit first, WSB L113-L114); /N cuts the frame
after its first N bits. --t in ns (default 400,850,800,450, WSB L80-L84); --gap: DIN low between frames in us
(default 300: a reset under both data sheets, PROFILE 3.3)."""

T_DEFAULT = (400, 850, 800, 450)
GAP_US = 300
OWN_BITS = 24
# data-sheet windows of the B sheet (WSB L80-L85), ns
WIN_H = {0: (250, 550), 1: (650, 950)}
WIN_L = {0: (700, 1000), 1: (300, 600)}
NOM_H = {0: 400, 1: 800}
SHAPE_NS = 75                 # PROFILE P6 (project rule)
TPLZ_NS = 300                 # WSB L68-L69
PHASE_NS = 7                  # the controller's first rise is 7 ns after peer time 0 (PROFILE 3.6)
DONE_US = 350                 # the controller is done 350 us after its last fall


def parse_frame(tok):
    if not tok.startswith("x:"):
        raise ValueError(f"frame {tok!r}: x:GGRRBB.GGRRBB...[/N]")
    body, _, cut = tok[2:].partition("/")
    pix = body.split(".")
    bits = []
    for p in pix:
        if len(p) != 6:
            raise ValueError(f"frame {tok!r}: a pixel is six hex digits")
        v = int(p, 16)
        bits += [v >> k & 1 for k in range(23, -1, -1)]
    if cut:
        if not cut.isdigit() or not 1 <= int(cut) <= len(bits):
            raise ValueError(f"frame {tok!r}: /N from 1 to {len(bits)}")
        bits = bits[:int(cut)]
    elif "/" in tok:
        raise ValueError(f"frame {tok!r}: /N")
    return {"bits": bits}


def parse_row(line):
    t = line.split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN FRAME...")
    r = {"key": t[0], "plan": t[1], "line": " ".join(t), "frames": [], "t": T_DEFAULT, "gap_us": GAP_US, "ab": None,
         "want": "pass"}
    i = 2
    while i < len(t):
        a = t[i]
        if a.startswith("--"):
            if i + 1 >= len(t):
                raise ValueError(f"row {t[0]}: {a} needs a value")
            v = t[i + 1]
            if a == "--t":
                p = v.split(",")
                if len(p) != 4 or not all(x.isdigit() and int(x) > 0 for x in p):
                    raise ValueError(f"row {t[0]}: --t T0H,T0L,T1H,T1L in ns")
                r["t"] = tuple(int(x) for x in p)
            elif a == "--gap":
                if not v.isdigit() or int(v) < 1:
                    raise ValueError(f"row {t[0]}: --gap {v}")
                r["gap_us"] = int(v)
            elif a == "--ab":
                if v not in ("A", "B"):
                    raise ValueError(f"row {t[0]}: --ab {v}")
                r["ab"] = v
            elif a == "--want":
                if v != "pass" and not (v.startswith("red:") and len(v) > 4):
                    raise ValueError(f"row {t[0]}: --want {v}")
                r["want"] = v
            else:
                raise ValueError(f"row {t[0]}: option {a}")
            i += 2
        else:
            r["frames"].append(parse_frame(a))
            i += 1
    if not r["frames"]:
        raise ValueError(f"row {t[0]}: no frame")
    return r


def sig_texts(frames):
    """the sigrok rgb_led_ws281x 0.5.3 annotation texts of the bit lists `frames` (each followed by a reset gap) in the
    order the decoder emits them (SRD ws L086-L133): every bit but a frame's last at the next rise, '#rrggbb' behind
    every 24th bit; at the RESET first the '#rrggbb' the last bit completes, then that bit, then 'RESET'. The decoder
    shows G and R swapped (L071): GRB 112233 is '#221133'. A frame without bits gives nothing."""
    out = []
    for bits in frames:
        acc = []
        for i, b in enumerate(bits):
            acc.append(b)
            rgb = None
            if len(acc) == OWN_BITS:
                v = 0
                for x in acc:
                    v = (v << 1) | x
                rgb = "#%06x" % (((v & 0xFF0000) >> 8) | ((v & 0x00FF00) << 8) | (v & 0xFF))
                acc = []
            if i == len(bits) - 1:
                out += ([rgb] if rgb else []) + [str(b), "RESET"]
            else:
                out += [str(b)] + ([rgb] if rgb else [])
    return out


def expect(row):
    """per frame: its bits, the chip's own colour (the first 24 bits; None for a shorter frame: no record, Q-C3-7) and
    the forwarded bits (from the 25th on); the RX records; the sigrok texts of DIN and of DOUT"""
    frames, rx = [], []
    for f in row["frames"]:
        bits = f["bits"]
        own = None
        if len(bits) >= OWN_BITS:
            own = 0
            for b in bits[:OWN_BITS]:
                own = (own << 1) | b
            rx.append(own)
        frames.append({"bits": bits, "own": own, "fwd": bits[OWN_BITS:]})
    return {"frames": frames, "rx": rx, "din_sig": sig_texts([f["bits"] for f in frames]),
            "dout_sig": sig_texts([f["fwd"] for f in frames])}
