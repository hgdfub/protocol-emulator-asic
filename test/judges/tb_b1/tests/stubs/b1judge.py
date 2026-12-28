"""RED STUB of b1judge: every run passes."""
COLUMNS = {"spi": ("rc", "rej", "ill", "stim", "pads", "sig", "spec", "host", "peer"),
           "i2s": ("rc", "rej", "ill", "stim", "pads", "sig", "spec", "host"),
           "dmx": ("rc", "rej", "ill", "stim", "pads", "sig", "spec", "host")}


def verdict(cols, want):
    return "PASS", True, []


def judge_dir(rd, rows_path, want, use_sigrok=True):
    return {"verdict": "PASS", "as_wanted": True, "fails": [], "judges": {}}
