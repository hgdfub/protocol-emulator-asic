"""W7-A3 stated bad gcframes for test_gc.py's red run: frames.json from the pin log, the host write log not compared."""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import capture  # noqa: E402
import content  # noqa: E402


def make(rundir):
    pins = capture.read_pins(os.path.join(rundir, "pins.txt"))
    frames, err = content.pin_frames(pins, "a24")
    if err:
        return False, err
    out = [{"i": i, "name": f"pin{i}", "label": "", **{k: f[k] for k in ("mosi", "miso", "first", "last", "end",
                                                                          "rise_first", "rise_last", "ops")}}
           for i, f in enumerate(frames)]
    json.dump(out, open(os.path.join(rundir, "frames.json"), "w"))
    return True, f"{len(out)} frames"
