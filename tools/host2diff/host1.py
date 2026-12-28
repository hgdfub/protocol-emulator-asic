"""W7-D part 1 (role 乙): host 1 of the two-host differential bench = the cocotb host of test/host (W7-P1, W7-A1),
run through the bench interface of docs/plans/w7-d/HOST-API.md: run(scenario, link) -> report.

What of the cocotb host this is (entry points, also in docs/plans/w7-d/STATUS.txt):
  fw/host/hostif.py   HostIf (exchange, _frame, nop, read, param, rdboot, hifclr, reccfg, arm, mark, recclose, wprog,
                      wcfg, ctrl, wevt, wreg, xfer, new_session), load_session, header_len, decode_status and its
                      exceptions: every command step and every response check is hostif's own code, unchanged;
  test/host/delays.py frame_events, D_SPI, T_PS, use_period: the pin schedule of a frame (A.2.2 at the minimum CS_n
                      timing), unchanged;
  test/host/hostdrv.py Host.aframe / Host.reset / Host.idle: in the native mode (link.native_frame present, bench
                      DIFF_NATIVE=1) every frame is hostdrv's own aframe; in the tick mode (the default, the mode a
                      second host uses) the same frame_events schedule is played one host step at a time through
                      link.tick, sampled like aframe's edge sampler (pins of the step first, then MISO).
The two modes must give identical runs (calibration case `native` in docs/plans/w7-d/STATUS.txt).

Dependencies are loaded by file path under private module names (h1_hostif, h1_delays), from this file's directory
if it holds hostif.py / delays.py (a copy of host 1, or a planted copy), else from the repository (DIFF_REPO, default
two levels up). The mutation points used by the planted copies are the module constants below and lines of the
copied hostif.py / delays.py (tools/host2diff/mkhostmut.py)."""
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.environ.get("DIFF_REPO", os.path.join(HERE, "..", "..")))
SAMPLE_SHIFT = 0            # host steps added to every MISO sample (0 = at the bit's own rising SCK edge)
CUT_RELEASES_CS = True      # a cut frame ends with CS_n high (A.3.1); False keeps CS_n low into the next frame


def _load(name, local, repo_rel):
    path = os.path.join(HERE, local)
    if not os.path.exists(path):
        path = os.path.join(REPO, repo_rel)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, path


hostif, HOSTIF_PATH = _load("h1_hostif", "hostif.py", "fw/host/hostif.py")
delays, DELAYS_PATH = _load("h1_delays", "delays.py", "test/host/delays.py")


def _xfer_form(c):
    """a legal XFER command byte (A.6.8 legality; hostif.header_len's XFER test)"""
    return c & 0xC3 == 0x80 and (c >> 2) & 0xF != 0xF


class Host1:
    def __init__(self, link):
        self.link = link
        self.native = getattr(link, "native_frame", None) is not None
        if not self.native:
            delays.use_period(link.t_ps)
        self.mosi = 0               # MOSI level between frames (the last bit clocked)
        self.frames = []
        self.cur = None             # index of the step being run
        self.hif = hostif.HostIf(self._xfer)

    # ---- one frame, pins ----
    def _tick_frame(self, out, cut):
        nbits = 8 * len(out)
        bits = [(out[r // 8] >> (7 - r % 8)) & 1 for r in range(nbits)]
        ev = delays.frame_events(nbits, "edge", 0, cut)
        T = delays.T_PS
        at = {}
        end = None
        for t, kind, v, b in ev:
            if t % T:
                raise RuntimeError(f"frame event at {t} ps is not on the host step grid")
            k = t // T
            if kind == "sample":
                k += SAMPLE_SHIFT
            if kind == "end":
                end = k
            elif kind == "cs" and v == 1 and cut is not None and not CUT_RELEASES_CS:
                continue
            else:
                at.setdefault(k, []).append((kind, v, b))
        cs, sck = 1, 0
        got = {}
        for k in range(end):
            smp = []
            for kind, v, b in at.get(k, ()):
                if kind == "cs":
                    cs = v
                elif kind == "sck":
                    sck = v
                elif kind == "mosi":
                    self.mosi = bits[b]
                elif kind == "sample":
                    smp.append(b)
            m = self.link.tick(cs, sck, self.mosi)
            for b in smp:
                got[b] = m
        k = len(got)
        mb = [got[b] for b in range(k)]
        miso = bytes(int("".join(map(str, mb[j:j + 8])), 2) for j in range(0, k - k % 8, 8))
        return miso, "".join(map(str, mb[len(miso) * 8:]))

    def frame(self, out, cut=None):
        out = bytes(out)
        if self.native:
            miso, tail = self.link.native_frame(out, cut)
        else:
            miso, tail = self._tick_frame(out, cut)
        self.frames.append({"step": self.cur, "mosi": out.hex(), "nbits": 8 * len(out) if cut is None else cut,
                            "miso": bytes(miso).hex(), "miso_tail": tail})
        return bytes(miso)

    def _xfer(self, out):          # hostif's SPI exchange of one frame
        return self.frame(out)

    def idle(self, n):
        if self.native:
            self.link.native_idle(n)
        else:
            for _ in range(n):
                self.link.tick(1, 0, self.mosi)

    def reset(self):
        self.link.reset()           # the board holds the pins idle (CS_n 1, SCK 0, MOSI 0) through the reset
        self.mosi = 0

    # ---- steps ----
    def _raw(self, st):
        out = bytes.fromhex(st["mosi"])
        cut = st.get("cut")
        if cut is not None:
            m = self.frame(out, cut)
            self.hif.log.append((out, m[:2]))
            return "cut", None, None
        if len(out) < 2 or _xfer_form(out[0]):
            m = self.hif.exchange(out)
            self.hif.last_status = hostif.decode_status(m[0])
            if len(out) < 2:
                return "short", None, None
            if m[1] == 0xFF:
                raise hostif.Illegal(0, "XFER: illegal byte at position 0")
            if self.hif.last_status["BUSY"]:       # HOST-API 4.2 rule 3 (W7-D part 5, B.1): isa:10232, :10398
                raise hostif.Refused("XFER refused: frame began while BUSY")
            return "accepted", None, None
        self.hif._frame(out)
        return "accepted", None, None

    def _step(self, st):
        do, h = st["do"], self.hif
        if do == "reset":
            self.reset()
            h.new_session()
            return "done", None
        if do == "idle":
            self.idle(st["n"])
            return "done", None
        if do == "frame":
            return self._raw(st)[0], None
        if do == "nop":
            h.nop()
            return "accepted", None
        if do == "param":
            return "accepted", h.param()["param"]
        if do == "read":
            return "accepted", h.read(st["ra"], st["n"])
        if do == "rdboot":
            return "accepted", h.rdboot(st["a"], st["n"])
        if do == "rdboot_tape":
            w = h.read(0x43, 1)[0]
            return "accepted", {"wcnt": w, "words": h.rdboot(0, w)}
        if do == "hifclr":
            h.hifclr(st["m"])
        elif do == "reccfg":
            h.reccfg(st["r0"], st["r1"])
        elif do == "arm":
            h.arm()
        elif do == "mark":
            h.mark(st["tag"])
        elif do == "recclose":
            h.recclose()
        elif do == "wprog":
            h.wprog(st["core"], st["pc"], st["words"])
        elif do == "wcfg":
            h.wcfg(st["unit"], st["a"], st["words"])
        elif do == "ctrl":
            h.ctrl(st["unit"], st["sub"])
        elif do == "wevt":
            h.wevt(st["set"], st["clr"])
        elif do == "wreg":
            h.wreg(st["unit"], st["idx"], st["value"])
        elif do == "xfer":
            r = h.xfer(st["tt"], st["rr"], st["n_rx"], st["tx"])
            return "accepted", {"cnt": (r["rx_avail"] << 4) | r["tx_free"], "eff_rx": r["eff_rx"],
                                "eff_tx": r["eff_tx"], "rx": r["rx"]}
        elif do == "poll_busy":
            for _ in range(st["max"]):
                if not h.nop()["BUSY"]:
                    return "done", None
            raise hostif.LinkError(f"S.BUSY still 1 after {st['max']} NOP frames")
        elif do == "poll_chain":
            for _ in range(st["max"]):
                if h.read(0x42, 1)[0] & 0x8:
                    return "done", None
            raise hostif.LinkError(f"REC_STAT.CHAIN_EMPTY still 0 after {st['max']} reads")
        elif do == "load":
            r = hostif.load_session(h, self.reset, st["images"], design_id=None, chip_cfg=st["chip_cfg"],
                                    shadow=st["shadow"], start=st["start"], release_listen=st["release_listen"],
                                    polls=32)
            return "done", {k: r[k] for k in ("crc", "design_id", "fifo_depth", "pcw", "frames")}
        else:
            raise ValueError(f"unknown step kind {do!r}")
        return "accepted", None

    SINGLE = ("frame", "nop", "param", "read", "rdboot", "hifclr", "reccfg", "arm", "recclose", "wprog", "wcfg",
              "ctrl", "wevt", "wreg", "xfer")

    def run_step(self, i, st):
        self.cur = i
        n0 = len(self.frames)
        why = None
        pos = None
        try:
            cls, data = self._step(st)
        except hostif.Illegal as e:
            cls, data, pos, why = "illegal", None, e.position, str(e)
        except hostif.Refused as e:
            cls, data, why = "refused", None, str(e)
        except hostif.HostIfError as e:          # LinkError, LoadError and every other response check of hostif
            cls, data, why = "error", None, f"{type(e).__name__}: {e}"
        except ValueError as e:                  # hostif's own argument checks: nothing sent
            cls, data, why = ("local" if len(self.frames) == n0 else "error"), None, f"ValueError: {e}"
        new = self.frames[n0:]
        if st["do"] in ("poll_busy", "poll_chain"):
            data = {"frames": len(new)}
            if st["do"] == "poll_chain":
                data["value"] = None
                if new and len(bytes.fromhex(new[-1]["miso"])) >= 5:
                    m = bytes.fromhex(new[-1]["miso"])
                    data["value"] = (m[3] << 8) | m[4]
        s = None
        if st["do"] in self.SINGLE and len(new) == 1 and len(new[0]["miso"]) >= 2:
            s = int(new[0]["miso"][:2], 16)
        r = {"step": i, "do": st["do"], "class": cls, "pos": pos, "s": s, "data": data}
        if why:
            r["why"] = why[:300]
        return r


def run(scenario, link):
    """the HOST-API entry point: every step of the scenario in order; returns the report"""
    h = Host1(link)
    steps = [h.run_step(i, st) for i, st in enumerate(scenario["steps"])]
    return {"frames": h.frames, "steps": steps,
            "meta": {"host": "host1", "mode": "native" if h.native else "tick", "hostif": HOSTIF_PATH,
                     "delays": DELAYS_PATH}}
