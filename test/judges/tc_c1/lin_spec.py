#!/usr/bin/env python3
"""W11 tier-C judge c1 (role 辛): what LIN 2.2A says for the LIN slave publisher rows (PROFILE.md Part L). Standard
library only. Written from the specification (docs/plans/w11/judge-c1/raw/lin-2.2A-excerpt.txt, cited 'LIN L<n>'),
blind to the firmware.

- pid / parity_ok: protected identifier, LIN L1244-1263 (P0 = ID0^ID1^ID2^ID4, P1 = not(ID1^ID3^ID4^ID5)).
- sum_with_carry / frame_checksum: inverted eight-bit sum with carry, enhanced (PID and data) except IDs 0x3C/0x3D
  (classic, data only), LIN L1288-1303 and the Table 2.5 example L2225-2254.
- parse_row: the row grammar (PROFILE §L9) with the row checks (header within THeader_Maximum LIN L1309/L1329, break
  >= 13 T and delimiter >= 1 T LIN L1197-1200, master within 0.5 % LIN L4678, 1..20 kbit/s LIN L4661).
- schedule: the master's pulls per frame slot (PROFILE §L3), integer ns.
- expect: per frame slot the chip's bytes (None = silent), the collision point, the third-party decoder tokens
  (alternatives) and the RX records (PROFILE §L4-§L6).
- sig_tokens: what sigrok uart+lin (libsigrokdecode 0.5.3, lin/pd.py handle_checksum) shows for a frame."""

FIRST_BREAK_CYCLES = 2000           # PROFILE §L3: first break 2,000 cycles after START
CLK_NS = 25
IDLE_AFTER_T = 22                    # PROFILE §L3: 22 T after TResponse_Maximum
DEFAULT_N = 2                        # N of a slot nobody (or the master) answers, for the slot length
RATE_MIN, RATE_MAX = 1000, 20000     # LIN L4661
MDEV_MAX_PPM = 5000                  # FTOL_RES_MASTER < 0.5 %, LIN L4678
SLAVE_TOL = 0.015                    # FTOL_RES_SLAVE < 1.5 %, LIN L4679-4680
QUANT_NS = 50                        # two clock cycles of NCO quantisation (PROFILE §L4)
KAUTO_T = 16                         # project rule: first start <= PID start + 16 T_m (PROFILE §L4, §12 Q-C1-2)
CLASSIC = (0x3C, 0x3D)


def pid(i):
    if not 0 <= i <= 0x3F:
        raise ValueError(f"frame identifier 0x{i:X} outside 0..0x3F")
    b = [(i >> k) & 1 for k in range(6)]
    p0 = b[0] ^ b[1] ^ b[2] ^ b[4]
    p1 = 1 ^ (b[1] ^ b[3] ^ b[4] ^ b[5])
    return i | p0 << 6 | p1 << 7


def parity_ok(p):
    return pid(p & 0x3F) == p


def sum_with_carry(bs):
    s = 0
    for b in bs:
        s += b
        if s > 0xFF:
            s -= 0xFF
    return s


def frame_checksum(pid_byte, data):
    """LIN L1288-1303: classic over the data for 0x3C/0x3D, else enhanced over the PID and the data"""
    src = list(data) if (pid_byte & 0x3F) in CLASSIC else [pid_byte] + list(data)
    return (~sum_with_carry(src)) & 0xFF


def decoder_csum_ok(pid_byte, data, c):
    """lin/pd.py checksum_is_valid (version 2): the decoder's own rule (sum, then the carry added once)"""
    s = c + (0 if (pid_byte & 0x3F) in (60, 61) else pid_byte) + sum(data)
    s += s // 256
    return s & 0xFF == 0xFF


def _hex(s, what):
    try:
        v = int(s, 16)
    except ValueError:
        raise ValueError(f"{what}: {s!r} is not hex") from None
    return v


def _bytes(s, what):
    out = [_hex(x, what) for x in s.split(",")] if s else []
    if not out or any(not 0 <= b <= 0xFF for b in out):
        raise ValueError(f"{what}: bytes {s!r}")
    return out


def T_ns(baud):
    return 1e9 / baud


def parse_row(line):
    t = line.split("#", 1)[0].split()
    if len(t) < 3:
        raise ValueError(f"row {line!r}: KEY PLAN ... expected")
    r = {"key": t[0], "plan": t[1], "line": " ".join(t), "baud": 19200, "mdev": 0, "brk": 13, "del": 1, "ibs": 0,
         "pub": {}, "frames": [], "want": "pass", "gl": False}
    i = 2
    opts = {"--baud": "baud", "--mdev": "mdev", "--brk": "brk", "--del": "del", "--ibs": "ibs"}
    seen_pub = False
    while i < len(t):
        a = t[i]
        if a in opts:
            if i + 1 >= len(t):
                raise ValueError(f"{a} needs a value")
            r[opts[a]] = int(t[i + 1])
            i += 2
        elif a == "--pub":
            for x in t[i + 1].split(","):
                ids, n = x.split(":")
                k = _hex(ids, "--pub")
                if k in r["pub"] or not 0 <= k <= 0x3D or not 1 <= int(n) <= 8:
                    raise ValueError(f"--pub {x}")
                r["pub"][k] = int(n)
            seen_pub = True
            i += 2
        elif a == "--want":
            r["want"] = t[i + 1]
            i += 2
        elif a == "--gl":
            r["gl"] = True
            i += 1
        elif a.startswith("--"):
            raise ValueError(f"unknown option {a}")
        else:
            r["frames"].append(_frame(a))
            i += 1
    if not seen_pub:
        raise ValueError("--pub missing")
    if not RATE_MIN <= r["baud"] <= RATE_MAX:
        raise ValueError(f"--baud {r['baud']} outside 1..20 kbit/s (LIN L4661)")
    if abs(r["mdev"]) >= MDEV_MAX_PPM:
        raise ValueError(f"--mdev {r['mdev']} ppm: the master must stay within 0.5 % (LIN L4678)")
    if r["brk"] < 13 or r["del"] < 1 or r["ibs"] < 0:
        raise ValueError("break >= 13 T, delimiter >= 1 T, inter-byte space >= 0 (LIN L1197-1200)")
    tm = 1 / (1 + r["mdev"] * 1e-6)
    if (r["brk"] + r["del"] + 20 + r["ibs"]) * tm > 1.4 * 34 + 1e-9:
        raise ValueError("header longer than THeader_Maximum = 1.4 x 34 T (LIN L1309, L1329)")
    if r["want"] != "pass" and not (r["want"].startswith("red:") and len(r["want"]) > 4):
        raise ValueError(f"--want {r['want']}")
    if not r["frames"] or all(f["kind"] == "idle" for f in r["frames"]):
        raise ValueError("no frame")
    for f in r["frames"]:
        _check_frame(f, r["pub"])
    return r


def _frame(a):
    kind, _, rest = a.partition(":")
    f = {"kind": kind, "tok": a}
    if kind == "idle":
        f["bits"] = int(rest)
        if f["bits"] < 0:
            raise ValueError(a)
        return f
    if kind == "f":
        ids, _, d = rest.partition("=")
        f["id"], f["data"] = _hex(ids, a), (_bytes(d, a) if d else None)
    elif kind == "m":
        ids, _, d = rest.partition("=")
        f["id"], f["data"] = _hex(ids, a), _bytes(d, a)
    elif kind == "p":
        ids, _, mm = rest.partition("^")
        f["id"], f["mm"] = _hex(ids, a), _hex(mm, a)
    elif kind in ("fb", "bs"):
        f["id"] = _hex(rest, a)
    elif kind == "col":
        body, _, at = rest.partition("@")
        ids, _, d = body.partition("=")
        j, _, k = at.partition(".")
        f["id"], f["data"], f["j"], f["k"] = _hex(ids, a), _bytes(d, a), int(j), int(k)
    else:
        raise ValueError(f"unknown frame {a!r}")
    if not 0 <= f["id"] <= 0x3F:
        raise ValueError(f"{a}: ID")
    return f


def _check_frame(f, pub):
    k, a = f["kind"], f["tok"]
    if k == "idle":
        return
    i = f["id"]
    if k == "f":
        if i in pub:
            if f["data"] is None or len(f["data"]) != pub[i]:
                raise ValueError(f"{a}: a published ID needs its {pub[i]} data bytes")
        elif f["data"] is not None:
            raise ValueError(f"{a}: data for an ID the chip does not publish (use m:)")
    elif k == "m":
        if i in pub:
            raise ValueError(f"{a}: the master publishes an ID of the chip")
        if not 1 <= len(f["data"]) <= 8:
            raise ValueError(f"{a}: 1..8 data bytes")
    elif k in ("p", "fb", "bs", "col"):
        if i not in pub:
            raise ValueError(f"{a}: {k}: needs a published ID")
        if k == "p" and (f["mm"] == 0 or f["mm"] & ~0xC0):
            raise ValueError(f"{a}: the mask must touch only the parity bits (0x40, 0x80)")
        if k == "col":
            n = pub[i]
            if len(f["data"]) != n:
                raise ValueError(f"{a}: {n} data bytes")
            if not 0 <= f["j"] <= n or not 0 <= f["k"] <= 7:
                raise ValueError(f"{a}: byte 0..{n}, bit 0..7")
            full = f["data"] + [frame_checksum(pid(i), f["data"])]
            if not (full[f["j"]] >> f["k"]) & 1:
                raise ValueError(f"{a}: bit {f['k']} of byte {f['j']} (0x{full[f['j']]:02X}) is 0: no collision")


def slot_n(f, pub):
    if f["kind"] == "m":
        return len(f["data"])
    if f["id"] in pub and f["kind"] in ("f", "p", "fb", "bs", "col"):
        return pub[f["id"]]
    return DEFAULT_N


def byte_cells(b):
    """levels of the 10 cells of a byte: start 0, data LSB first, stop 1 (LIN L1174-1176)"""
    return [0] + [(b >> k) & 1 for k in range(8)] + [1]


def schedule(row, t0):
    """([slot], end_ns): per non-idle frame {kind, tok, id, pid, sync, n, t_brk, t_pid, pid_end, next, edges
    [(t, pull)], mbytes}; all times integer ns, t0 = the first break"""
    T = T_ns(row["baud"])
    Tm = T / (1 + row["mdev"] * 1e-6)
    t = float(t0)
    slots = []
    for f in row["frames"]:
        if f["kind"] == "idle":
            t += f["bits"] * T
            continue
        k = f["kind"]
        p = pid(f["id"]) ^ (f.get("mm", 0) if k == "p" else 0)
        sync = 0x54 if k == "bs" else 0x55
        segs = []                                        # (level, duration ns)
        if k == "fb":
            segs += [(lv, Tm) for lv in byte_cells(0x00)]
        else:
            segs += [(0, row["brk"] * Tm), (1, row["del"] * Tm)]
        segs += [(lv, Tm) for lv in byte_cells(sync)]
        segs += [(1, row["ibs"] * Tm)]
        pid_off = sum(d for _, d in segs)
        segs += [(lv, Tm) for lv in byte_cells(p)]
        mbytes = []
        if k == "m":
            mbytes = f["data"] + [frame_checksum(p, f["data"])]
            for b in mbytes:
                segs += [(lv, Tm) for lv in byte_cells(b)]
        edges, cur, lvl = [], t, 1
        for lv, d in segs:
            if lv != lvl and d > 0:
                edges.append((round(cur), 1 - lv))
                lvl = lv
            cur += d
        if lvl != 1:
            raise AssertionError("the master's segments end dominant")
        t_pid = round(t + pid_off)
        pid_end = round(t + pid_off + 10 * Tm)
        n = slot_n(f, row["pub"])
        nxt = t + pid_off + 10 * Tm + 1.4 * 10 * (n + 1) * T + IDLE_AFTER_T * T
        slots.append({"kind": k, "tok": f["tok"], "id": f["id"], "pid": p, "sync": sync, "n": n, "t_brk": round(t),
                      "t_pid": t_pid, "pid_end": pid_end, "kauto_end": round(t + pid_off + KAUTO_T * Tm),
                      "resp_max_ns": 1.4 * 10 * (n + 1) * T, "edges": edges, "mbytes": mbytes, "Tm": Tm, "T": T})
        t = nxt
    for i, s in enumerate(slots):
        s["next"] = slots[i + 1]["t_brk"] if i + 1 < len(slots) else round(t)
    return slots, round(t)


def sig_tokens(kind, pid_byte, bus_bytes, after_fb):
    """the decoder's tokens for one frame slot (lin/pd.py): BRK, ERR (inline 'Error'), SYNC, E:SYNC, ID:hh:ok|bad,
    E:PAR, D:hh, C:hh (valid) or C!:hh + E:CSUM (invalid)"""
    if kind == "fb":
        return ["ERR", "ERR"]
    toks = ["BRK"] + (["ERR"] if after_fb else []) + ["SYNC"]
    if kind == "bs":
        toks.append("E:SYNC")
    i = pid_byte & 0x3F
    if parity_ok(pid_byte):
        toks.append(f"ID:{i:02X}:ok")
    else:
        toks += [f"ID:{i:02X}:bad", "E:PAR"]
    if len(bus_bytes) >= 2:
        data, c = bus_bytes[:-1], bus_bytes[-1]
        toks += [f"D:{b:02X}" for b in data]
        toks += [f"C:{c:02X}"] if decoder_csum_ok(pid_byte, data, c) else [f"C!:{c:02X}", "E:CSUM"]
    return toks


def col_variants(full, j, k):
    """byte J on the bus when the chip aborts after bit m (m = k..7): bit k forced 0, bits k+1..m as sent, the rest 1"""
    out = []
    for m in range(k, 8):
        v = 0
        for b in range(8):
            if b < k:
                bit = (full[j] >> b) & 1
            elif b == k:
                bit = 0
            elif b <= m:
                bit = (full[j] >> b) & 1
            else:
                bit = 1
            v |= bit << b
        if v not in out:
            out.append(v)
    return out


def expect(row):
    """{chip: [bytes or None per slot], col: [(J, K) or None], tokens: [[alternative token lists]], rx: [(kind, pid)]}"""
    chip, col, toks, rx = [], [], [], []
    after_fb = False
    for f in row["frames"]:
        k = f["kind"]
        if k == "idle":
            continue
        p = pid(f["id"])
        if k == "f" and f["id"] in row["pub"]:
            full = f["data"] + [frame_checksum(p, f["data"])]
            chip.append(full)
            col.append(None)
            toks.append([sig_tokens("f", p, full, after_fb)])
            rx.append(("ok", p))
        elif k == "col":
            full = f["data"] + [frame_checksum(p, f["data"])]
            chip.append(full)
            col.append((f["j"], f["k"]))
            alts = []
            for v in col_variants(full, f["j"], f["k"]):
                tl = sig_tokens("f", p, full[:f["j"]] + [v], after_fb)
                if tl not in alts:
                    alts.append(tl)
            toks.append(alts)
            rx.append(("err", p))
        else:
            chip.append(None)
            col.append(None)
            if k == "m":
                toks.append([sig_tokens("m", p, f["data"] + [frame_checksum(p, f["data"])], after_fb)])
            elif k == "p":
                toks.append([sig_tokens("p", p ^ f["mm"], [], after_fb)])
            else:
                toks.append([sig_tokens(k, p, [], after_fb)])
        after_fb = k == "fb"
    return {"chip": chip, "col": col, "tokens": toks, "rx": rx}
