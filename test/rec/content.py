"""Content checks of a W6-C5 recording that need no probe log (docs/plans/w6-c5/README.md §11.3 P10-P18), shared by
provenance.py (the provenance check) and verdict.py (RECVERDICT). Spec lines at w6 d7f7bce7.

Every function returns its error as a string (None when the input passes) and never raises on bad data from a
recording; the callers turn the string into PROV REFUSE or RECVERDICT FAIL.

  pin_frames(pins, host)           the host frames of the pin log (isa A.2.2 L10069-10077): mosi, miso, first, last,
                                   end, rise_first, rise_last and the OPs they must issue (hostframes.expected_ops);
                                   host "a22" (default): the C5 driver's A.2.2 schedule; "a24" (W7-A3): the merged
                                   bench's cocotb host behind the A.2.4 transport delays (docs/plans/w7-a3/README.md
                                   §2): rises 8 apart, first rise - CS_n fall = 8 + d, CS_n rise - last rise = 4 - d,
                                   one d in {-1, 0, 1} per run, OPs from the rises the pin log shows
  frames_json_error(fj, frames)    frames.json (the driver's write log) against the pin log's frames
  match_spec(spec, frames)         the frames the spec's steps produce, in order (the driver's step semantics):
                                   (marks, saved, error); W7-A3 step "host_frames" (kind gc specs, the merged
                                   bench's G-C host): every frame up to the first one that is the next step's frame,
                                   at least "min" (default 1), at most "max"
  host_rule(spec)                  (host, error): the spec's host frame rule (field "host", default "a22"); kind
                                   "gc" needs "a24" (docs/plans/w7-a3/README.md §2)
  reset_R(pins)                    R = r + 2, r the first cycle of the last rst_n = 1 run (two-stage reset
                                   synchronizer, v1 L144; tape §4.2 L486: CNT(R) = 0)
  reccfg_before(frames, cycle)     REC_CFG0/1 of the last accepted RECCFG before a cycle
  read_answer(frames, ra, n, before)   the words of the last accepted READ of ra with n words
  tape_content(t, origin, pins, frames, lo)   M against the pads, HOST_OPs against the frames, MARK tags, e inside
                                   a RECCLOSE frame (tape §2.3, §8.3; isa A.8)
  container_error(cont, words, frames, r, cfg0_arm_read, cfg0_reccfg, cfg0_record)   tape §13.1 L1609-1620"""
import capture
import hostframes as hf
import tapedec

T_CSW = hf.T_CSW
KINDS = ("nop", "read", "rdboot", "hifclr", "reccfg", "arm", "mark", "recclose", "wprog", "wcfg", "ctrl", "wevt",
         "wreg", "xfer")
NOFRAME_STEPS = ("reset", "idle", "pins", "events", "toggle", "pattern", "phase", "mark_cycle")
ACK = {0x02: 0xFD, 0x03: 0xFC, 0x05: 0xFA, 0x06: 0xF9, 0x07: 0xF8, 0x08: 0xF7}


def hx(bs, n=12):
    s = " ".join(f"{b:02X}" for b in bs[:n])
    return s + (" …" if len(bs) > n else "")


HOSTS = ("a22", "a24")
A24_D = (-1, 0, 1)


def host_rule(spec):
    """(host, error) of a spec: field "host" (default "a22") must be one of HOSTS; kind "gc" needs "a24"."""
    h = spec.get("host", "a22") if isinstance(spec, dict) else None
    if h not in HOSTS:
        return None, f"spec: host {h!r} is not one of {list(HOSTS)}"
    if spec.get("kind") == "gc" and h != "a24":
        return None, f"spec: kind gc needs host 'a24' (the merged bench's G-C host), not {h!r}"
    return h, None


def _a24_frame(i, f, nb, d_run):
    """(d, error) of one frame under the a24 rule (README §2 of docs/plans/w7-a3)."""
    r = f["rises"]
    d = r[0] - f["first"] - hf.T_CSS
    if d not in A24_D:
        return None, (f"pin log frame {i} (first cycle {f['first']}): SCK rise 0 in sim cycle {r[0]}, {hf.T_CSS} + d "
                      f"cycles after the CS_n fall with d = {d} not in {list(A24_D)} (a24 host)")
    if d_run is not None and d != d_run:
        return None, (f"pin log frame {i} (first cycle {f['first']}): d = {d}, the run's frames so far have d = "
                      f"{d_run} (one transport delay per pin, a24 host)")
    for k in range(1, nb):
        if r[k] != r[0] + hf.D_SPI * k:
            return None, (f"pin log frame {i} (first cycle {f['first']}): SCK rise {k} in sim cycle {r[k]}, "
                          f"{hf.D_SPI} cycles after rise {k - 1} puts it in {r[0] + hf.D_SPI * k} (a24 host)")
    want = r[-1] + hf.T_CSH - d
    if f["last"] + 1 != want:
        return None, (f"pin log frame {i} (first cycle {f['first']}): CS_n high from sim cycle {f['last'] + 1}, the "
                      f"a24 host from {want} (last rise + {hf.T_CSH} - d, d = {d})")
    return d, None


def pin_frames(pins, host="a22"):
    """(frames, error)."""
    if host not in HOSTS:
        raise ValueError(f"unknown host frame rule {host!r} (one of {HOSTS})")
    out = []
    d_run = None
    for i, f in enumerate(capture.spi_frames(pins.ui, pins.uo)):
        if f.get("open"):
            return None, f"pin log frame {i} (CS_n low from sim cycle {f['first']}) is still open at the end of the log"
        nb = len(f["rises"])
        if nb == 0 or nb % 8:
            return None, f"pin log frame {i} (first cycle {f['first']}): {nb} SCK rises, not whole bytes"
        if host == "a24":
            d_run, err = _a24_frame(i, f, nb, d_run)
            if err:
                return None, err
            if not f["miso"] or not (f["miso"][0] >> 7) & 1:
                return None, f"pin log frame {i} (first cycle {f['first']}): status byte bit 7 = 0"
            fr = hf.Frame("pin", f["mosi"])
            ops = [[c, list(op)] for c, op in hf.expected_ops(fr, f["miso"], rises=f["rises"])]
            out.append({"i": i, "mosi": f["mosi"], "miso": f["miso"], "first": f["first"], "last": f["last"],
                        "end": f["last"] + hf.T_CSW, "rise_first": f["rises"][0], "rise_last": f["rises"][-1],
                        "ops": ops, "d": d_run})
            continue
        rises, cs_up, n = hf.schedule(nb)
        want = [f["first"] + r for r in rises]
        if f["rises"] != want:
            k = next(j for j in range(nb) if f["rises"][j] != want[j])
            return None, (f"pin log frame {i} (first cycle {f['first']}): SCK rise {k} in sim cycle {f['rises'][k]}, "
                          f"the A.2.2 schedule puts it in {want[k]}")
        if f["last"] != f["first"] + cs_up - 1:
            return None, (f"pin log frame {i} (first cycle {f['first']}): CS_n high from sim cycle {f['last'] + 1}, "
                          f"the A.2.2 schedule from {f['first'] + cs_up}")
        if not f["miso"] or not (f["miso"][0] >> 7) & 1:
            return None, f"pin log frame {i} (first cycle {f['first']}): status byte bit 7 = 0"
        fr = hf.Frame("pin", f["mosi"])
        ops = [[f["first"] + c, list(op)] for c, op in hf.expected_ops(fr, f["miso"])]
        out.append({"i": i, "mosi": f["mosi"], "miso": f["miso"], "first": f["first"], "last": f["last"],
                    "end": f["first"] + n - 1, "rise_first": want[0], "rise_last": want[-1], "ops": ops})
    for i in range(1, len(out)):
        if out[i]["first"] <= out[i - 1]["end"]:
            return None, (f"pin log frame {i} starts in sim cycle {out[i]['first']}, inside frame {i - 1}'s t_CSW "
                          f"(until {out[i - 1]['end']})")
    return out, None


def frames_json_error(fj, frames):
    if not isinstance(fj, list):
        return "frames.json: not a list of frames"
    if len(fj) != len(frames):
        return f"frames.json: {len(fj)} frames, the pin log has {len(frames)}"
    for i, (a, b) in enumerate(zip(fj, frames)):
        if not isinstance(a, dict):
            return f"frames.json: frame {i} is not an object"
        for k in ("mosi", "miso", "first", "last", "end", "rise_first", "rise_last", "ops"):
            if a.get(k) != b[k]:
                return f"frames.json: frame {i} {k} {str(a.get(k))[:80]} is not the pin log's {str(b[k])[:80]}"
    return None


class _Bad(Exception):
    pass


def match_spec(spec, frames):
    """(marks {mark: frame index}, saved {name: value}, error): the pin log's frames against the spec's steps, with the
    driver's semantics (test/rec/rec_driver.py run_step)."""
    marks, saved = {}, {}
    pos = [0]

    def take(mosi, ack, what):
        i = pos[0]
        if i >= len(frames):
            raise _Bad(f"spec: {what}: the pin log has no frame left ({len(frames)} frames)")
        f = frames[i]
        if f["mosi"] != list(mosi):
            raise _Bad(f"spec: frame {i} (first cycle {f['first']}) is {hx(f['mosi'])}, the spec's {what} is "
                       f"{hx(list(mosi))}")
        if ack is not None and (len(f["miso"]) < 2 or f["miso"][1] != ack):
            got = f["miso"][1] if len(f["miso"]) > 1 else None
            raise _Bad(f"spec: frame {i} ({what}): MISO byte 1 {got}, ACK 0x{ack:02X} expected")
        pos[0] = i + 1
        return f

    try:
        steps = spec["steps"]
        if not isinstance(steps, list):
            raise _Bad("spec: 'steps' is not a list")
        for k, s in enumerate(steps):
            op = s["op"]
            if op in NOFRAME_STEPS:
                continue
            if op == "nop_until_ready":
                fr = hf.nop()
                for _ in range(int(s.get("max", 100))):
                    f = take(fr.mosi, fr.ack, f"step {k} NOP until ready")
                    if not (f["miso"][0] >> 6) & 1:
                        break
                else:
                    raise _Bad(f"spec: step {k}: S.BUSY did not clear in {s.get('max', 100)} NOP frames")
            elif op == "frame":
                if s["kind"] not in KINDS:
                    raise _Bad(f"spec: step {k}: unknown frame kind {s['kind']!r}")
                fr = getattr(hf, s["kind"])(*s.get("args", []))
                ca = s.get("check_ack", s["kind"] != "xfer")
                f = take(fr.mosi, fr.ack if ca else None, f"step {k} {fr.name}")
                if s["kind"] == "xfer":
                    n = len(fr.mosi) // 2 - 1
                    saved.setdefault(s.get("save", "xfer"), []).append(
                        {"cnt": f["miso"][1], "words": hf.words_from(f["miso"], 2, n)})
                if "mark" in s:
                    marks[s["mark"]] = pos[0] - 1
            elif op == "host_frames":
                # W7-A3 (kind gc): the host's frames between the prologue and the epilogue, up to the first frame
                # that is the next step's frame
                if k + 1 >= len(steps) or steps[k + 1].get("op") != "frame" or steps[k + 1].get("kind") not in KINDS:
                    raise _Bad(f"spec: step {k}: host_frames must be followed by a frame step")
                nx = getattr(hf, steps[k + 1]["kind"])(*steps[k + 1].get("args", []))
                lo, hi = int(s.get("min", 1)), int(s["max"])
                i0 = pos[0]
                while pos[0] < len(frames) and frames[pos[0]]["mosi"] != nx.mosi:
                    if pos[0] - i0 >= hi:
                        raise _Bad(f"spec: step {k}: more than {hi} host frames from frame {i0} (first cycle "
                                   f"{frames[i0]['first']}) before the next step's frame {hx(nx.mosi)}")
                    pos[0] += 1
                if pos[0] - i0 < lo:
                    raise _Bad(f"spec: step {k}: {pos[0] - i0} host frames from frame {i0} before the next step's "
                               f"frame {hx(nx.mosi)}, at least {lo} wanted")
                saved["host_frames"] = [i0, pos[0] - i0]
            elif op == "read":
                fr = hf.read(s["ra"], s["n"])
                f = take(fr.mosi, fr.ack, f"step {k} READ 0x{s['ra']:02X}")
                saved[s["save"]] = hf.words_from(f["miso"], 3, s["n"])
            elif op == "poll":
                fr = hf.read(s["ra"], 1)
                for _ in range(int(s["max"])):
                    f = take(fr.mosi, fr.ack, f"step {k} poll READ 0x{s['ra']:02X}")
                    w = hf.words_from(f["miso"], 3, 1)[0]
                    if w & s["mask"] == s["value"]:
                        saved[s.get("save", "poll")] = w
                        break
                else:
                    raise _Bad(f"spec: step {k}: poll READ 0x{s['ra']:02X} not done in {s['max']} frames")
            elif op == "rdboot":
                fr = hf.read(0x43, 1)
                f = take(fr.mosi, fr.ack, f"step {k} READ REC_WCNT")
                n = hf.words_from(f["miso"], 3, 1)[0]
                saved["rec_wcnt"] = n
                fb = hf.rdboot(0, n + 2)
                f = take(fb.mosi, fb.ack, f"step {k} RDBOOT of {n} + 2 words")
                ws = hf.words_from(f["miso"], 4, n + 2)
                if ws[n:] != [0, 0]:
                    raise _Bad(f"spec: step {k}: RDBOOT words beyond REC_WCNT {n} are {ws[n:]}, not 0x0000 (A.6.14)")
                saved["rdboot"] = ws[:n]
            else:
                raise _Bad(f"spec: step {k}: unknown step {op!r}")
    except _Bad as e:
        return None, None, str(e)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
        return None, None, f"spec: a malformed step ({type(e).__name__}: {e})"
    if pos[0] != len(frames):
        f = frames[pos[0]]
        return None, None, (f"spec: {len(frames) - pos[0]} frames in the pin log after the spec's last frame, the first "
                            f"is frame {pos[0]} {hx(f['mosi'])} (first cycle {f['first']})")
    return marks, saved, None


def reset_R(pins):
    """(R, r, error)."""
    rs = pins.rstn
    n = len(rs)
    if n == 0 or rs[n - 1] != 1:
        return None, None, "rst_n is not 1 at the end of the pin log"
    r = n - 1
    while r > 0 and rs[r - 1] == 1:
        r -= 1
    if r > 0 and rs[r - 1] < 0:                      # W7-A3 round 4 item 8 (A17)
        return None, None, f"no release of rst_n in the pin log: rst_n is X/Z in sim cycle {r - 1}"
    if r == 0 or rs[r - 1] != 0:
        return None, None, f"no release of rst_n in the pin log (rst_n before sim cycle {r}: {rs[r - 1] if r else None})"
    return r + 2, r, None


def accepted(f, cmd):
    return f["mosi"] and f["mosi"][0] == cmd and len(f["miso"]) > 1 and f["miso"][1] == ACK[cmd]


def reccfg_before(frames, cycle):
    """(cfg0, cfg1, error) of the last accepted RECCFG whose frame starts before cycle."""
    got = [f for f in frames if accepted(f, 0x05) and len(f["mosi"]) == 5 and f["first"] < cycle]
    if not got:
        return None, None, f"no accepted RECCFG before sim cycle {cycle}"
    m = got[-1]["mosi"]
    return (m[1] << 8) | m[2], (m[3] << 8) | m[4], None


def reccfg_inside(frames, lo, hi):
    """the first accepted RECCFG frame starting in [lo, hi), or None."""
    return next((f for f in frames if accepted(f, 0x05) and lo <= f["first"] < hi), None)


def read_answer(frames, ra, n, before=None):
    """(words, error): the last accepted READ of register ra with n words (starting before 'before')."""
    got = [f for f in frames if accepted(f, 0x02) and len(f["mosi"]) == 3 + 2 * n and f["mosi"][1] == ra
           and len(f["miso"]) == 3 + 2 * n and (before is None or f["first"] < before)]
    if not got:
        return None, f"no accepted READ of 0x{ra:02X} with {n} words" + (f" before sim cycle {before}" if before else "")
    return hf.words_from(got[-1]["miso"], 3, n), None


def tape_content(t, origin, pins, frames, lo):
    """the first content error of a decoded complete tape whose origin is sim cycle 'origin', or None."""
    if origin + t.e > pins.n:
        return f"e = {t.e} is sim cycle {origin + t.e}, beyond the capture's {pins.n} cycles"
    if origin + lo - 2 < 0:
        return f"the tape's origin sim cycle {origin} leaves no pads for M({lo})"
    for c in range(lo, t.e):
        n = origin + c - 2
        ui, uio, oe = pins.ui[n], pins.uio[n], pins.uioe[n]
        if ui < 0 or uio < 0 or oe < 0:
            return f"an input pad or uio_oe is X/Z in sim cycle {n}"
        v = (ui & 0x1F) | ((uio & 0xFF) << 5)
        m = tapedec.m_at(t, c)
        if m & ~v:
            return (f"M({c}) = 0x{m:04X} has a bit that V({c}) = 0x{v:04X}, the input pads of sim cycle {n}, lacks "
                    f"(tape §2.3: M = V AND NOT mask)")
        must = 0x1F | ((~oe & 0xFF) << 5)
        if (m ^ v) & must:
            return (f"M({c}) = 0x{m:04X}, V({c}) = 0x{v:04X} (input pads of sim cycle {n}, uio_oe 0x{oe:02X}) differ at "
                    f"bits the chip cannot mask (0x{(m ^ v) & must:04X})")
    exp = sorted(((n - origin, tuple(op)) for f in frames for n, op in f["ops"] if origin <= n < origin + t.e),
                 key=lambda x: x[0])
    got = [(c, tuple(op)) for c, op in t.ops]
    if got != exp:
        k = next((i for i in range(min(len(got), len(exp))) if got[i] != exp[i]), min(len(got), len(exp)))
        fmt = lambda o: "none" if o is None else f"cycle {o[0]} ({o[1][0]}, 0x{o[1][1]:03X}, 0x{o[1][2]:04X})"  # noqa
        return (f"{len(got)} HOST_OPs on the tape, {len(exp)} issued by the pin log's frames in [{origin}, "
                f"{origin + t.e}); first difference #{k}: tape {fmt(got[k] if k < len(got) else None)}, frames "
                f"{fmt(exp[k] if k < len(exp) else None)} (tape cycles)")
    tags = [(f["mosi"][1] << 8) | f["mosi"][2] for f in frames
            if accepted(f, 0x07) and len(f["mosi"]) == 3 and origin <= f["first"] < origin + t.e]
    if [x for _, x in t.marks] != tags:
        return f"MARK tags on the tape {[x for _, x in t.marks]}, the pin log's MARK frames give {tags}"
    se = origin + t.e
    if not any(accepted(f, 0x08) and f["first"] <= se <= f["end"] for f in frames):
        return f"TAPE_END cycle e = {t.e} (sim {se}) is not inside an accepted RECCLOSE frame (tape §8.3)"
    return None


def container_error(cont, words, frames, r, cfg0_read, cfg0_reccfg, cfg0_record):
    if cont["words"] != list(words):
        k = next((i for i in range(min(len(words), len(cont["words"]))) if cont["words"][i] != words[i]),
                 min(len(words), len(cont["words"])))
        return f"container: its words differ from the tape at word {k} ({len(cont['words'])} words, tape {len(words)})"
    c = cont["rec_cfg0_at_arm"]
    if c != cfg0_read:
        return f"container: REC_CFG0 at ARM 0x{c:04X} is not the READ 0x44 answer 0x{cfg0_read:04X} before the ARM frame"
    if c != cfg0_reccfg:
        return f"container: REC_CFG0 at ARM 0x{c:04X} is not the last RECCFG's 0x{cfg0_reccfg:04X} before ARM"
    if c != cfg0_record:
        return f"container: REC_CFG0 at ARM 0x{c:04X} is not the record's cfg0 0x{cfg0_record:04X}"
    log = [{"mosi": f["mosi"], "miso01": f["miso"][:2]} for f in frames if f["first"] >= r]
    wl = cont["write_log"]
    if wl != log:
        k = next((i for i in range(min(len(wl), len(log))) if wl[i] != log[i]), min(len(wl), len(log)))
        return (f"container: write log entry {k} is not the pin log's frame since the last chip reset "
                f"({len(wl)} entries, {len(log)} frames; tape §13.1 L1614)")
    return None
