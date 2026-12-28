#!/usr/bin/env python3
"""b4plan.py (W11-DITTO B4): the input tables and host-operation scripts of the new RTL runs of "record once,
decode many", made from the archival recording TA (row W-04.r19.9O2.3M.p25 under R3, seed 0x9bdc3d7c).

A run of B4 gives the chip, in every cycle, the levels its ports had in TA (the pin log of the recording: the UART
line on ui_in[3] with the delays the R3 hook gave it, the host's SPI pins) with stated changes:
  n0  nothing changed (the calibration of the player: the tape must be TA's, byte for byte)
  n1  the LISTEN pin ui_in[4] strapped high (isa 2.16: the chip cannot drive a peer pin)
  n4  n1, and one word of the program in the WPROG frame replaced (a planted wrong instruction)
  n3  n1, and another program and configuration: the WPROG frame and the configuration frames replaced, the
      register writes left out; every other frame (START, the XFER frames, the READs, RECCLOSE) as recorded
A replaced frame is laid out as TA's host laid its frames out (isa A.2.2: 8 cycles per bit, SCK high 4 cycles, MOSI
set 4 cycles before a rise; in TA the last SCK pulse is 3 cycles and CS_n rises 4 cycles after the last rise);
test_b4plan.py checks that this layout reproduces every frame of TA cycle for cycle.

The operations script is what the chip's host interface will issue for the frames (isa Appendix A, as coded in the
bench's test/rec/hostframes.py): unconditional operations as 'op CYCLE TYPE ADDR DATA' in tape cycles (sim cycle -
R), and for every word slot j of an XFER frame 'xpop CYCLE CORE J SNAP': a pop if j < the RX FIFO count in the cycle
byte 0 completes (A.6.8). It is the input of tools/ditto/dx (ditto_dx_cli.exe whatif TA --ops-script).

usage (from the repository root; standard library and test/rec only):
  b4plan.py make TA_DIR NAME --out DIR [--words HEXFILE] [--cfg CFGFILE] [--set NAME=VALUE]...
      writes DIR/NAME.table.gz (per cycle: ui_in, uio_in, rst_n; change-only), DIR/NAME.ops, DIR/NAME.plan.json;
      prints 'B4PLAN name=... cycles=... frames=... new_frames=... ops=... xpops=... table_sha256=...'
  NAME n0, n1, n4 (--words: the planted program, one word of TA's changed), n3 (--words, --cfg: pasm's .hex and
  .cfg; --set overrides a configuration value by name)
  b4plan.py plant TA_DIR --orig ORIG.hex --planted PLANTED.hex --out OUT.hex
      ORIG and PLANTED: pasm's images of a program and of the same program with one instruction changed. They must
      differ in exactly one word, and the recording's program must hold ORIG's word there; OUT = the recording's
      program with that word replaced. Prints 'B4PLANT word=0x.. recorded=0x.... planted=0x.... words=N
      current_image_is_the_recorded_program=yes|no'.
Refusals: 'B4PLAN REFUSED why="..."', exit 2."""
import argparse
import gzip
import hashlib
import json
import os
import sys

sys.dont_write_bytecode = True     # no cache under the tree a tool is started from (after B9, ruling Q4)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "test", "rec"))
import capture            # noqa: E402
import hostframes as hf   # noqa: E402

LISTEN = 0x10             # ui_in[4]
HOST = 0xE0               # ui_in[7:5]: SCK, CS_n, MOSI
IDLE = 0x40               # CS_n high
CFG_ADDR = {"SHIFT_CTL": 0x00, "T_CFG": 0x01, "NCO_PER_L": 0x02, "NCO_PER_H": 0x03, "NCO_H_L": 0x04,
            "NCO_H_H": 0x05, "NCO_CTL": 0x06, "BE_CTL": 0x08, "CRC_POLY": 0x09, "CRC_INIT": 0x0A,
            "CRC_XOROUT": 0x0B, "CRC_RESID": 0x0C, "BE_FMT": 0x0D, "PKT_CTL": 0x0E, "WRAP": 0x10, "VPIN_IN": 0x11,
            "VPIN_OD": 0x12, "BE_PINS": 0x13, "PKT_CFG": 0x14, "CORE_OPT": 0x15, "SHADOW_A": 0x18,
            "SHADOW_EL": 0x19}          # isa 2.15.3 (tools/asm/asm.ml config_map)
LAST_HI, CS_UP = 3, 4     # TA's host: the last SCK pulse and the rise of CS_n after the last SCK rise


class Refused(Exception):
    pass


def frame_name(mosi):
    c = mosi[0]
    if c in hf.NAMES:
        return hf.NAMES[c] if c != 0x02 else "READ %02X" % mosi[1]
    if c == 0x02:
        return "READ %02X" % mosi[1]
    if 0x10 <= c <= 0x12:
        return "WPROG%d" % (c & 3)
    if 0x20 <= c <= 0x23:
        return "WCFG%d" % (c & 3)
    if 0x30 <= c <= 0x33:
        return "CTRL%d" % (c & 3)
    if 0x50 <= c <= 0x53:
        return "WREG%d" % (c & 3)
    if c & 0xC3 == 0x80:
        return "XFER"
    return "?%02X" % c


def layout(mosi):
    """the host pins of one frame per frame cycle (frame cycle 0 = the first cycle with CS_n = 0), and the number
    of cycles with CS_n = 0"""
    nbits = 8 * len(mosi)
    rises = [hf.T_CSS + hf.D_SPI * r for r in range(nbits)]
    bits = [(mosi[r // 8] >> (7 - r % 8)) & 1 for r in range(nbits)]
    cs_up = rises[-1] + CS_UP
    out, bi = [], 0
    for x in range(cs_up):
        while bi + 1 < nbits and rises[bi + 1] - 4 <= x:
            bi += 1
        hi = any(r <= x < r + (LAST_HI if k == nbits - 1 else hf.SCK_HI)
                 for k, r in ((k, rises[k]) for k in range(max(0, bi - 1), min(nbits, bi + 2))))
        out.append((0x80 if hi else 0) | (bits[bi] << 5))
    return out, cs_up


def put_frame(ui, first, mosi):
    """write the frame's host pins into ui (the other bits are kept); returns the last cycle with CS_n = 0"""
    pins, cs_up = layout(mosi)
    if first + cs_up + hf.T_CSW > len(ui):
        raise Refused("the frame of cycle %d does not fit the table" % first)
    for x, v in enumerate(pins):
        ui[first + x] = (ui[first + x] & ~HOST & 0xFF) | v
    return first + cs_up - 1


def clear_span(ui, a, b):
    for c in range(a, b + 1):
        ui[c] = (ui[c] & ~HOST & 0xFF) | IDLE


def load(ta_dir):
    pp = os.path.join(ta_dir, "pins.txt.gz")
    p = capture.read_pins(pp)
    rel = next((c for c in range(p.n) if p.rstn[c] == 1), None)
    if rel is None:
        raise Refused("%s: rst_n is never released" % pp)
    frames = [{"first": f["first"], "last": f["last"], "mosi": f["mosi"], "miso": f["miso"]}
              for f in capture.spi_frames(p.ui, p.uo)]
    if any(f.get("open") for f in capture.spi_frames(p.ui, p.uo)):
        raise Refused("%s: the log ends inside a frame" % pp)
    z = lambda col: [x if x >= 0 else 0 for x in col]   # noqa: E731  (X before the bench drives: 0)
    with open(pp, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    return {"dir": ta_dir, "n": p.n, "R": rel + 2, "ui": z(p.ui), "uio": z(p.uio), "rstn": z(p.rstn),
            "frames": frames, "pins_sha256": sha}


def read_words(path):
    with open(path) as f:
        return [int(x, 16) for x in f.read().split() if not x.startswith("#")]


def read_cfg(path, override=None):
    """pasm's .cfg -> [(address, value)]: the 'config' records in file order, then WRAP = (end << 8) | start
    (isa 2.15: WRAP_START [7:0], WRAP_END [15:8]); override {name: value} replaces a recorded value"""
    override = dict(override or {})
    out, ws, we = [], None, None
    with open(path) as fh:
        text = fh.read()
    for line in text.splitlines():
        f = line.split()
        if not f:
            continue
        if f[0] == "config" and len(f) == 4:
            name, addr, val = f[1], int(f[2], 16), int(f[3], 16)
            if CFG_ADDR.get(name) != addr:
                raise Refused("%s: %s at address 0x%02X" % (path, name, addr))
            out.append((addr, override.pop(name, val)))
        elif f[0] == "wrap_target":
            ws = int(f[1], 16)
        elif f[0] == "wrap":
            we = int(f[1], 16)
        else:
            raise Refused("%s: record not handled: %s" % (path, line.strip()))
    if override:
        raise Refused("%s has no record %s to override" % (path, ", ".join(sorted(override))))
    out.append((CFG_ADDR["WRAP"], ((we if we is not None else 255) << 8) | (ws or 0)))
    return out


def prog_words(mosi):
    return [(mosi[2 + 2 * j] << 8) | mosi[3 + 2 * j] for j in range((len(mosi) - 2) // 2)]


def plant(ta, orig, planted):
    """(word index, recorded word, planted word, the recording's program with that word replaced, orig == recorded)"""
    wp = [f for f in ta["frames"] if frame_name(f["mosi"]) == "WPROG0"]
    if len(wp) != 1:
        raise Refused("%d WPROG0 frames in the recording, 1 expected" % len(wp))
    rec = prog_words(wp[0]["mosi"])
    if len(orig) != len(planted):
        raise Refused("the two images have %d and %d words" % (len(orig), len(planted)))
    d = [j for j in range(len(orig)) if orig[j] != planted[j]]
    if len(d) != 1:
        raise Refused("the two images differ in %d words, not 1" % len(d))
    k = d[0]
    if k >= len(rec) or rec[k] != orig[k]:
        raise Refused("word 0x%02X of the recorded program is %s, the image before the change has 0x%04X"
                      % (k, "0x%04X" % rec[k] if k < len(rec) else "absent", orig[k]))
    out = list(rec)
    out[k] = planted[k]
    return k, rec[k], planted[k], out, orig == rec


def variant(ta, name, words=None, cfg=None):
    ui, frames = list(ta["ui"]), [dict(f, src="recorded") for f in ta["frames"]]
    listen = name != "n0"
    note = []
    if name not in ("n0", "n1", "n3", "n4"):
        raise Refused("unknown variant %s" % name)
    if listen:
        ui = [x | LISTEN for x in ui]
    wp = [i for i, f in enumerate(frames) if frame_name(f["mosi"]) == "WPROG0"]
    if name in ("n3", "n4"):
        if len(wp) != 1:
            raise Refused("%d WPROG0 frames in the recording, 1 expected" % len(wp))
        if not words:
            raise Refused("%s needs the program words" % name)
        old = frames[wp[0]]
        was = prog_words(old["mosi"])
    if name == "n4":
        if len(words) != len(was):
            raise Refused("the planted program has %d words, the recorded one %d" % (len(words), len(was)))
        d = [j for j in range(len(was)) if was[j] != words[j]]
        if len(d) != 1:
            raise Refused("the planted program differs from the recorded one in %d words, not 1" % len(d))
        new = hf.wprog(0, old["mosi"][1], words).mosi
        clear_span(ui, old["first"], old["last"])
        last = put_frame(ui, old["first"], new)
        frames[wp[0]] = {"first": old["first"], "last": last, "mosi": new, "src": "new"}
        note.append("program word 0x%02X: 0x%04X instead of 0x%04X" % (d[0], words[d[0]], was[d[0]]))
    if name == "n3":
        if not cfg:
            raise Refused("n3 needs the configuration")
        ctrl = [i for i, f in enumerate(frames) if frame_name(f["mosi"]) == "CTRL0"]
        if len(ctrl) != 1 or ctrl[0] < wp[0]:
            raise Refused("no single CTRL0 frame after the WPROG0 frame")
        drop = [i for i in range(wp[0] + 1, ctrl[0]) if frame_name(frames[i]["mosi"])[:4] in ("WCFG", "WREG")]
        if not drop:
            raise Refused("no configuration frame between WPROG0 and CTRL0")
        keep_after = min(i for i in range(wp[0] + 1, len(frames)) if i not in drop)
        new = hf.wprog(0, 0, words).mosi
        clear_span(ui, old["first"], old["last"])
        last = put_frame(ui, old["first"], new)
        if last + hf.T_CSW >= frames[wp[0] + 1]["first"]:
            raise Refused("the program does not fit before the next frame")
        nf = [{"first": old["first"], "last": last, "mosi": new, "src": "new"}]
        at = frames[drop[0]]["first"]
        for i in drop:
            clear_span(ui, frames[i]["first"], frames[i]["last"])
        for addr, val in cfg:
            m = hf.wcfg(0, addr, [val]).mosi
            last = put_frame(ui, at, m)
            nf.append({"first": at, "last": last, "mosi": m, "src": "new"})
            at = last + 1 + hf.T_CSW
        lim = min(frames[i]["first"] for i in range(wp[0] + 1, len(frames)) if i not in drop and frames[i]["first"] > frames[drop[0]]["first"])
        if at > lim:
            raise Refused("the configuration frames end in cycle %d, the next recorded frame starts in %d" % (at, lim))
        frames = [f for i, f in enumerate(frames) if i != wp[0] and i not in drop] + nf
        frames.sort(key=lambda f: f["first"])
        note.append("program: %d words; configuration: %s; %d recorded configuration and register frames left out"
                    % (len(words), " ".join("0x%02X=0x%04X" % c for c in cfg), len(drop)))
        del keep_after
    return {"name": name, "listen": listen, "ui": ui, "uio": list(ta["uio"]), "rstn": list(ta["rstn"]),
            "frames": frames, "R": ta["R"], "note": note}


def ops_script(frames, R):
    """the lines of the operations script of a frame list (sim cycles 'first'), in tape cycles"""
    lines = ["# ditto_dx ops 1: op CYCLE TYPE ADDR DATA | xpop CYCLE CORE J SNAP (isa A.6.8); tape cycles, R = sim cycle %d" % R]
    for f in sorted(frames, key=lambda f: f["first"]):
        fr = hf.Frame(frame_name(f["mosi"]), f["mosi"])
        is_xfer = fr.cmd & 0xC3 == 0x80
        ops = hf.expected_ops(fr, [0x80, 0x88] if is_xfer else [0x80, fr.ack])
        if not ops:
            continue
        lines.append("# %s, sim cycle %d" % (fr.name, f["first"]))
        snap = f["first"] + hf.T_CSS + hf.D_SPI * 7 + hf.DET - R
        j = 0
        for c, (typ, addr, data) in ops:
            cyc = f["first"] + c - R
            if is_xfer and typ == 4:
                lines.append("xpop %d %d %d %d" % (cyc, addr >> 8, j, snap))
                j += 1
            else:
                lines.append("op %d %d 0x%03X 0x%04X" % (cyc, typ, addr, data))
    return lines


def expected_pins(pins, listen):
    """the pin records [(cycle, M)] a run must show: the recording's, the LISTEN pin (M index 4) at 1 from cycle 2
    when it is strapped high (two synchronizer flops reset to 0: tape 2.3, 5.10)"""
    if not listen:
        return list(pins)
    out, prev = [], None
    for c, m in pins:
        m2 = m | (LISTEN if c >= 2 else 0)
        if m2 != prev:
            out.append((c, m2))
            prev = m2
    return out


def write_table(path, v):
    """change-only lines 'n ui uio rstn' (hex), last line 'end N'; returns the sha256 of the uncompressed text"""
    lines, prev = ["# b4 input table 1: n ui_in uio_in rst_n (hex, change-only), the levels of the chip's ports per sim cycle"], None
    for c in range(len(v["ui"])):
        cur = (v["ui"][c], v["uio"][c], v["rstn"][c])
        if cur != prev:
            lines.append("%d %02x %02x %x" % ((c,) + cur))
            prev = cur
    lines.append("end %d" % len(v["ui"]))
    text = ("\n".join(lines) + "\n").encode("ascii")
    with gzip.GzipFile(path, "wb", mtime=0) as f:
        f.write(text)
    return hashlib.sha256(text).hexdigest()


def read_table(path):
    rows, n = [], None
    with gzip.open(path, "rt") as f:
        for line in f:
            t = line.split()
            if not t or t[0].startswith("#"):
                continue
            if t[0] == "end":
                n = int(t[1])
                break
            rows.append((int(t[0]), int(t[1], 16), int(t[2], 16), int(t[3], 16)))
    if n is None or not rows or rows[0][0] != 0:
        raise Refused("%s: not a complete input table" % path)
    ui, uio, rstn = [0] * n, [0] * n, [0] * n
    for i, r in enumerate(rows):
        c1 = rows[i + 1][0] if i + 1 < len(rows) else n
        for c in range(r[0], c1):
            ui[c], uio[c], rstn[c] = r[1], r[2], r[3]
    return ui, uio, rstn


def main(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("ta")
    m.add_argument("name")
    m.add_argument("--out", required=True)
    m.add_argument("--words")
    m.add_argument("--cfg")
    m.add_argument("--set", action="append", default=[])
    pl = sub.add_parser("plant")
    pl.add_argument("ta")
    pl.add_argument("--orig", required=True)
    pl.add_argument("--planted", required=True)
    pl.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        ta = load(a.ta)
        if a.cmd == "plant":
            k, was, new, out, same = plant(ta, read_words(a.orig), read_words(a.planted))
            with open(a.out, "w") as f:
                f.write("".join("%04X\n" % w for w in out))
            print("B4PLANT word=0x%02X recorded=0x%04X planted=0x%04X words=%d current_image_is_the_recorded_program=%s"
                  % (k, was, new, len(out), "yes" if same else "no"))
            return 0
        words = read_words(a.words) if a.words else None
        ov = {}
        for s in a.set:
            k, _, val = s.partition("=")
            ov[k] = int(val, 0)
        cfg = read_cfg(a.cfg, ov) if a.cfg else None
        v = variant(ta, a.name, words=words, cfg=cfg)
        os.makedirs(a.out, exist_ok=True)
        sha = write_table(os.path.join(a.out, a.name + ".table.gz"), v)
        ops = ops_script(v["frames"], v["R"])
        with open(os.path.join(a.out, a.name + ".ops"), "w") as f:
            f.write("\n".join(ops) + "\n")
        plan = {"name": a.name, "from": os.path.basename(os.path.normpath(a.ta)), "from_pins_sha256": ta["pins_sha256"],
                "R_sim": v["R"], "cycles": len(v["ui"]), "listen": v["listen"], "note": v["note"],
                "table_sha256": sha,
                "frames": [{"first": f["first"], "last": f["last"], "name": frame_name(f["mosi"]), "src": f["src"],
                            "mosi": f["mosi"]} for f in v["frames"]]}
        with open(os.path.join(a.out, a.name + ".plan.json"), "w") as f:
            json.dump(plan, f, indent=1, sort_keys=True)
            f.write("\n")
        print("B4PLAN name=%s cycles=%d frames=%d new_frames=%d ops=%d xpops=%d listen=%d table_sha256=%s%s"
              % (a.name, len(v["ui"]), len(v["frames"]), sum(1 for f in v["frames"] if f["src"] == "new"),
                 sum(1 for x in ops if x.startswith("op ")), sum(1 for x in ops if x.startswith("xpop ")),
                 1 if v["listen"] else 0, sha, "".join("; " + n for n in v["note"])))
        return 0
    except Refused as e:
        print('B4PLAN REFUSED why="%s"' % e)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
