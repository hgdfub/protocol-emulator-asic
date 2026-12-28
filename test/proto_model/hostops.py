"""Host OP schedule of the simulated host link (W3 WP8b step B4 ③; sub-plan section 0 row 4, risk 3).

host_if is outside the reference model, so the sustained-rate tests (W-03, W-07, W-08) place the FIFO OPs that
host_if would issue for back-to-back XFER frames (isa Appendix A.6.8) at the cycles the frame timing gives:
  - mode-0 host, SCK period D cycles (D = 8), CS_n fall at t0, first rising SCK edge t0 + t_CSS (t_CSS = 8,
    A.2.2), rising edge of frame bit i at r_i = t0 + t_CSS + i*D; bytes: C, N, then the words (2 bytes each),
    so a frame of n words has k = c + 2n bytes with c = 2 (A.12);
  - the detection cycle of a rising edge at r is r + 2 (2-flop synchronizer; tools/modelrun convention: a pad
    change at edge r is V from r + 2, isa 1.5 P3, 10.8.1);
  - count snapshot (rx_avail, tx_free) in the detection cycle of byte 0's last bit: s = r_7 + 2;
    eff_rx = min(n_rx, rx_avail), eff_tx = min(n_tx, tx_free) (A.6.8 "Effective counts");
  - push of MOSI word j (j < eff_tx) in the detection cycle of its last bit: r_{16j+31} + 2;
  - MISO word j is launched in the detection cycle of the previous word's last bit (word 0: of byte 1's last
    bit), r_{16j+15} + 2, and its pop (j < eff_rx) is issued 4 cycles later (A.6.8 "Receive", "Ordering");
  - the next frame starts 8*D*(c + 2n) + G cycles after t0, G = t_CSH + t_CSW = 12 (isa 10.7.1: 1,164 cycles
    for n = 8): t_CSS + (8k - 1)*D + t_CSH + t_CSW with t_CSH = 4, t_CSW = 8.
schedule(frames, count_at, depth=8) builds the OPs frame by frame. count_at(cycle, core, fifo, ops) must return
the FIFO count ('RXF' or 'TXF') that the chip holds in that cycle given the OPs so far (the snapshot rule makes
the host causal: a frame's counts depend only on the OPs of earlier frames, so frames are decided in order and
no iteration is needed). ModelCounter gives that count from tools/modelrun (a run of the base script plus the OPs
so far, ending just before the snapshot cycle, read from the final state export).
Gaps (risk 3): no host_if, no frame layer, no MISO word values, no t_io; the OP cycles follow the formulas
above, not a host_if implementation.
"""
import pm

D, C_BYTES, T_CSS, G = 8, 2, 8, 12


def frame_slots(t0, n, d=D, c=C_BYTES, t_css=T_CSS, g=G):
    r = lambda i: t0 + t_css + i * d  # noqa: E731
    k = c + 2 * n
    return {"t0": t0, "snapshot": r(7) + 2,
            "push": [r(16 * j + 31) + 2 for j in range(n)],
            "pop": [r(16 * j + 15) + 2 + 4 for j in range(n)],
            "last_sck": r(8 * k - 1), "period": 8 * d * k + g, "next": t0 + 8 * d * k + g}


def schedule(frames, count_at, depth=8):
    """frames: [{"t0", "n", "tt": core or None, "rr": core or None, "words": [push words]}] in time order.
    Returns (ops, log): ops = [(cycle, "push", core, word) | (cycle, "pop", core)] sorted by cycle; log = per frame
    {t0, snapshot, rx_avail, tx_free, eff_rx, eff_tx}."""
    ops, log = [], []
    last_next = None
    for f in frames:
        sl = frame_slots(f["t0"], f["n"])
        if last_next is not None and f["t0"] < last_next:
            raise ValueError(f"frame at {f['t0']} starts before the previous one ends ({last_next})")
        last_next = sl["next"]
        s = sl["snapshot"]
        rx_avail = count_at(s, f["rr"], "RXF", list(ops)) if f.get("rr") is not None else 0
        tx_free = depth - count_at(s, f["tt"], "TXF", list(ops)) if f.get("tt") is not None else 0
        words = list(f.get("words", []))
        eff_tx = min(len(words), f["n"], tx_free)
        eff_rx = min(f["n"], rx_avail)
        for j in range(eff_tx):
            ops.append((sl["push"][j], "push", f["tt"], words[j]))
        for j in range(eff_rx):
            ops.append((sl["pop"][j], "pop", f["rr"]))
        log.append({"t0": f["t0"], "snapshot": s, "rx_avail": rx_avail, "tx_free": tx_free, "eff_rx": eff_rx,
                    "eff_tx": eff_tx, "pushed": words[:eff_tx]})
    ops.sort(key=lambda o: o[0])
    cyc = [o[0] for o in ops]
    if len(cyc) != len(set(cyc)):
        raise ValueError("two host OPs in one cycle")
    return ops, log


def op_lines(ops):
    out = []
    for o in ops:
        if o[1] == "push":
            out.append(f"op {o[0]} push {o[2]} 0x{o[3]:04X}")
        else:
            out.append(f"op {o[0]} pop {o[2]}")
    return out


def _with_run(lines, n):
    out, seen = [], False
    for line in lines:
        tok = line.split("#")[0].split()
        if tok and tok[0] == "run":
            out.append(f"run {n}")
            seen = True
        else:
            out.append(line)
    if not seen:
        out.append(f"run {n}")
    return out


class ModelCounter:
    """count_at for schedule(): runs tools/modelrun on base + ops with 'run cycle' and reads the export."""

    def __init__(self, base, out_dir, tag="count", runner=None):
        self.base, self.out_dir, self.tag, self.runner = base, out_dir, tag, runner or pm.run_modelrun
        self.calls = 0

    def __call__(self, cycle, core, fifo, ops):
        self.calls += 1
        s = pm.Script(_with_run(self.base.lines, cycle) + op_lines(ops), self.base.base_dir)
        s.extra = list(self.base.extra)
        run = self.runner(_truncate(s, cycle), self.out_dir, f"{self.tag}.{self.calls:03d}")
        if run.rc != 0:
            raise RuntimeError(f"count run to cycle {cycle} failed: {run.stderr.strip()[:300]}")
        return int(run.export.get(f"core{core}.{fifo}.COUNT", "0x0"), 16)


def _truncate(script, cycle):
    """Drop pad events at or after the end of a shortened run (the CLI refuses them)."""
    sc = pm.parse_script(script.text())
    end_ns = cycle * sc["period"]
    lines = []
    for line in script.lines:
        tok = line.split("#")[0].split()
        if tok and tok[0] == "pad" and int(tok[1], 0) >= end_ns:
            continue
        if tok and tok[0] == "op" and int(tok[1], 0) >= cycle:
            continue
        lines.append(line)
    s = pm.Script(lines, script.base_dir)
    s.extra = [e for e in script.extra if e[0] < end_ns]
    return s
