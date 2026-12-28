"""W7-A1 receive readback through the host path (role 乙; docs/plans/w7-a1/README.md §3; K3-13 last clause,
w3-closeout:31 "RX 读回不经主机 POP/MISO 路径"): the received words of a core are read the way isa Appendix A defines it,
never from inside the chip: S.RXNEn says the RX FIFO of core n is non-empty (A.4, isa:10224-10247); XFER with rr = n
pops them and carries them on MISO (A.6.8, isa:10386-10437, show-ahead head word, pop 4 cycles later); FIFO_DEPTH
from PARAM (A.9) bounds n_rx. The words are opaque (A.6.8); fw/host/words.py decodes them per protocol.

service() is the full-duplex service loop of A.13.1 ("RXNE -> XFER") with TX words for the same core (A.6.8: tt and
rr may be the same core). Every loop is bounded by max_frames; reaching it raises RxTimeout (never returns short).
Works with any hostif.HostIf (synchronous); idle() is called between polls."""


class RxTimeout(Exception):
    pass


def fifo_depth(hif):
    d = getattr(hif, "fifo_depth", None)
    if d is None:
        p = hif.read(0x3A, 1)[0]                     # PARAM [3:0] FIFO_DEPTH (A.9)
        d = p & 0xF
        if not 1 <= d <= 8:
            raise RxTimeout(f"PARAM 0x{p:04X}: FIFO_DEPTH {d}")
    return d


def read_rx(hif, core, n, max_frames=64, idle=None):
    """n RX words of core (0-2), in FIFO order."""
    return service(hif, core, [], n, max_frames, idle)["rx"]


def service(hif, core, tx_words, n_rx, max_frames=64, idle=None):
    """push tx_words into core's TX FIFO and pop n_rx words from its RX FIFO, XFER by XFER (tt = rr = core).
    Returns {"rx": words, "frames": XFER count, "polls": NOP count}."""
    if core not in (0, 1, 2):
        raise ValueError("core 0-2")
    depth = fifo_depth(hif)
    tx = list(tx_words)
    rx = []
    frames = polls = 0
    for _ in range(max_frames):
        if len(rx) >= n_rx and not tx:
            return {"rx": rx, "frames": frames, "polls": polls}
        st = hif.nop()
        polls += 1
        want_rx = min(n_rx - len(rx), depth) if st["RXNE%d" % core] else 0
        if want_rx or tx:
            r = hif.xfer(core if tx else 3, core if want_rx else 3, want_rx, tx[:depth] if tx else [])
            frames += 1
            rx += r["rx"]
            tx = tx[r["eff_tx"]:]
            if r["eff_rx"] or r["eff_tx"]:
                continue
        if idle is not None:
            idle()
    if len(rx) >= n_rx and not tx:
        return {"rx": rx, "frames": frames, "polls": polls}
    raise RxTimeout(f"core {core}: {len(rx)} of {n_rx} RX words, {len(tx)} TX words left after {max_frames} polls")
