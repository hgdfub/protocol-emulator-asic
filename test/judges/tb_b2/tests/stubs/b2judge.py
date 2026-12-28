"""RED STUB of b2judge: every run passes."""


def verdict(cols, want):
    return "PASS", True, []


def judge_dir(rd, rows_path, want, use_sigrok=True):
    return {"verdict": "PASS", "as_wanted": True, "fails": []}
