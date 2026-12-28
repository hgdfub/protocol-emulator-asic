"""RED STUB of vcdthin: copies nothing."""


def thin(src, dst, clock, keep_ns):
    open(dst, "w").close()
    return {"dropped": 0}
