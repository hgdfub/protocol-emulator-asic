#!/usr/bin/env python3
"""W7-A3: frames.json of a G-C run on the merged bench (role 乙; docs/plans/w7-a3/README.md §2).

  gcframes.py RUNDIR        (RUNDIR holds pins.txt or pins.txt.gz and host-frames.json of test/rec/gc_rec.py)

The host frames of the pin log under the A.2.4 host rule (content.pin_frames(pins, "a24"): rises 8 apart, one d per
run, OPs from the rises the pin log shows) are compared with the host's own write log host-frames.json (hostdrv.Host
.frames: per frame the tb cycle c0 of the host's CS_n fall, the MOSI and the MISO bytes the host's sampler read):
the same number of frames; per frame the same MOSI bytes, the same MISO bytes (the host read at its own sampler what
the chip drove on uo_out[7] in the cycle of each rise), no cut frame, and the pad's CS_n fall in the host's cycle c0
or the next (the transport delay of A.2.4 is 10-20 ns, at most one 20 ns cycle). Then frames.json is written in the
form rec_driver.py writes it (i, name as test/rec/hostframes.py names it, label, mosi, miso, first, last, end, rise_first, rise_last, ops), which
RECVERDICT and the provenance check compare with the pin log again.
Prints one line 'GCFRAMES OK <n> frames d=<d> RUNDIR' (exit 0) or 'GCFRAMES FAIL <why>' (exit 1); never a traceback."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import capture  # noqa: E402
import content  # noqa: E402

NAMES = {0x01: "NOP", 0x03: "RDBOOT", 0x04: "HIFCLR", 0x05: "RECCFG", 0x06: "ARM", 0x07: "MARK", 0x08: "RECCLOSE",
         0x40: "WEVT"}


def name_of(mosi):
    """the frame's name as test/rec/hostframes.py builds it (from the command byte)."""
    c = mosi[0] if mosi else -1
    if c == 0x02 and len(mosi) > 1:
        return f"READ {mosi[1]:02X}"
    if c in NAMES:
        return NAMES[c]
    for base, nm in ((0x10, "WPROG"), (0x20, "WCFG"), (0x30, "CTRL"), (0x50, "WREG")):
        if base <= c < base + 4:
            return f"{nm}{c - base}"
    if c >= 0x80:
        return "XFER"
    return f"CMD{c:02X}"


def make(rundir):
    pp = next((os.path.join(rundir, n) for n in ("pins.txt", "pins.txt.gz") if os.path.isfile(os.path.join(rundir, n))),
              None)
    if pp is None:
        return False, "no pins.txt or pins.txt.gz"
    pins = capture.read_pins(pp)
    frames, err = content.pin_frames(pins, "a24")
    if err:
        return False, f"pin log: {err}"
    hl = json.load(open(os.path.join(rundir, "host-frames.json")))
    if len(hl) != len(frames):
        return False, f"host write log has {len(hl)} frames, the pin log {len(frames)}"
    out = []
    for i, (h, f) in enumerate(zip(hl, frames)):
        if h.get("cut") is not None or h.get("nbits") != 8 * len(f["mosi"]):
            return False, f"frame {i}: the host's frame is cut or has {h.get('nbits')} bits, the pin log {8 * len(f['mosi'])}"
        if bytes.fromhex(h["mosi"]) != bytes(f["mosi"]):
            return False, f"frame {i}: host MOSI {h['mosi']}, pin log {bytes(f['mosi']).hex()}"
        if bytes.fromhex(h["miso"]) != bytes(f["miso"]):
            return False, (f"frame {i} (first cycle {f['first']}): the host's sampler read MISO {h['miso']}, the pin log's "
                           f"uo_out[7] at the rises gives {bytes(f['miso']).hex()}")
        if f["first"] - h["c0"] not in (0, 1):
            return False, f"frame {i}: pad CS_n falls in cycle {f['first']}, the host's in cycle {h['c0']}"
        out.append({"i": i, "name": name_of(f["mosi"]), "label": "", "mosi": f["mosi"], "miso": f["miso"], "first": f["first"],
                    "last": f["last"], "end": f["end"], "rise_first": f["rise_first"], "rise_last": f["rise_last"],
                    "ops": f["ops"]})
    with open(os.path.join(rundir, "frames.json"), "w") as fo:
        json.dump(out, fo)
    return True, f"{len(out)} frames d={frames[0]['d'] if frames else None} {rundir}"


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    try:
        ok, msg = make(argv[0])
    except Exception as e:                                       # noqa: BLE001  fail closed
        ok, msg = False, f"error: {type(e).__name__}: {e}"
    print(("GCFRAMES OK " if ok else "GCFRAMES FAIL ") + msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
