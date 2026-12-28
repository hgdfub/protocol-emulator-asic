#!/usr/bin/env python3
"""Tests of tools/r4/r4classify.py (W11-R4) on copies of a frozen fault-free gate-level run directory
(W-06b.8N1.3M.p25 of the W10-GL S6 run), changed in known ways. The replay tool does not run on this host: a stand-in
prints the replay tool's lines (the formats of tools/ditto/rtl/rreplay.ml) as the test asks. Run under hostguard:
  tools/hostguard/hostguard.sh /usr/bin/python3 -I tools/r4/tests/test_classify.py
Last line 'R4CLSTEST SUMMARY pass=N fail=M'."""
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
TOOL = os.environ.get("R4CLS_TOOL", os.path.join(HERE, "..", "r4classify.py"))
FROZEN = os.path.join(REPO, "docs/plans/w9/w10gl/raw/w10gl-s6c-p01-20261219t062659z/out/gl/runs/W-06b.8N1.3M.p25")
PY = [sys.executable, "-I"]
res = []

FAKE = r'''#!/usr/bin/python3 -I
import os, sys
a = sys.argv
tape, ref = a[2], a[a.index("--ref") + 1]
mode = os.environ.get("R4FAKE", "pass")
empty = "end 0" in open(ref).read()
n = sum(1 for _ in open(tape))
print("replay: tape closed (RECCLOSE): replay covers cycles [origin, 15769)")
cp = mode in ("cp", "cp+pad")
pad = mode in ("pad", "cp+pad") and not empty
if mode == "refuse":
    print('R1REPLAY RESULT REFUSED tape=%s standin=good why="decode: word 7: illegal word" judge=self-model' % tape)
    sys.exit(1)
print("replay: checkpoints in the tape: 4; compared and matching: %d" % (2 if cp else 4))
if cp:
    print("replay: FIRST MISMATCH: scheduled checkpoint of cycle 12288 (word 150): tape MISR 0x0000ABCD, replay MISR 0x00001234; window (8192, 12288]")
print("replay: per-cycle pad compare with the Verilog run: %d cycles, %d mismatches (reference has %d cycles)" % (0 if empty else 15769, 3 if pad else 0, 0 if empty else 16199))
if pad:
    print("replay: first differing cycle 9000, uio_out[3]: reference pads 0x000400, replay pads 0x000000")
v = "MISMATCH" if cp or pad else ("FAIL" if empty else "PASS")
extra = (" fail=PADS-REF-SHORT" if empty else "") + (" first=misr@12288(window:8192..12288)" if cp else (" first=pad@9000:uio_out[3]" if pad else ""))
print("R1REPLAY RESULT %s tape=%s standin=good id=0x443C9DAA cycles=15769 checkpoints=%d/4 padcycles=%d padmismatch=%d ovf=0 close=RECCLOSE wk=4,1 family=default%s judge=self-model" % (v, tape, 2 if cp else 4, 0 if empty else 15769, 3 if pad else 0, extra))
sys.exit(0 if v == "PASS" else 1)
'''


def check(name, ok, why=""):
    res.append(bool(ok))
    print(f"R4CLSTEST {'ok ' if ok else 'BAD'} {name}" + (f": {why}" if why and not ok else ""))


def pins_lines(d):
    with gzip.open(os.path.join(d, "pins.txt.gz"), "rt") as f:
        return f.read().splitlines()


def write_pins(d, lines):
    with gzip.open(os.path.join(d, "pins.txt.gz"), "wt") as f:
        f.write("\n".join(lines) + "\n")


def expand(lines):
    """change-only pin log -> (header, {cycle: [fields]}, n)"""
    head = [l for l in lines if l.startswith("#")]
    rows = [l.split() for l in lines if l and not l.startswith("#") and not l.startswith("end")]
    n = int([l for l in lines if l.startswith("end")][0].split()[1])
    full = {}
    for i, r in enumerate(rows):
        c1 = int(rows[i + 1][0]) if i + 1 < len(rows) else n
        for c in range(int(r[0]), c1):
            full[c] = r[1:]
    return head, full, n


def collapse(head, full, n):
    out, prev = list(head), None
    for c in range(n):
        if full[c] != prev:
            out.append(" ".join([str(c)] + full[c]))
            prev = full[c]
    out.append(f"end {n}")
    return out


def flip_pin(d, cycle, col, bit):
    """flip one bit of one column (0 ui, 1 uio, 2 uo, 3 uioo, 4 uioe) of the pin log in one cycle"""
    head, full, n = expand(pins_lines(d))
    f = list(full[cycle])
    f[col] = f"{int(f[col], 16) ^ (1 << bit):02x}"
    full[cycle] = f
    write_pins(d, collapse(head, full, n))


def mk(base, name, inj=None, state=None):
    d = os.path.join(base, name)
    shutil.copytree(FROZEN, d)
    shutil.copy(os.path.join(d, "sim-tail.log"), os.path.join(d, "sim.log"))
    shutil.rmtree(os.path.join(d, "glrec"))
    mode, site, cyc = inj or ("0", "-1", "-1")
    with open(os.path.join(d, "r4inj.txt"), "w") as f:
        f.write(f"R4INJ start site={site} cyc={cyc} mode={mode} snap=16210 nf=8 form=port flops_sha256=x\n")
        if mode != "0":
            v = "1"
            fv = "0" if mode == "1" else "1"
            f.write(f"R4TR c={int(cyc) - 1} q=1 iq=1\nR4TR c={cyc} q={fv} iq=1\n")
            f.write(f"R4INJ done site={site} cyc={cyc} mode={mode} v={v} forced={fv} q_mid={fv} iq_mid=1 q_after=1 iq_after=1 ok=1\n")
        f.write("R4INJ snapshot cyc=16210\n")
    with open(os.path.join(d, "r4state.txt"), "w") as f:
        f.write("R4STATE cyc=16210 nf=8\nflops " + (state or "00110101") + "\nprog_sram_0 dr_r 0000000000000000\n"
                "prog_sram_0 0 xxxxxxxxxxxxxxxx\nprog_sram_0 1 0000000000000001\nR4STATE end\n")
    return d


def extract(d, fake, mode="pass"):
    env = dict(os.environ, R4FAKE=mode, HOST_REPO=REPO)
    r = subprocess.run(PY + [TOOL, "extract", d, "--spec", os.path.join(d, "spec.json"), "--replay", fake, "--registry",
                             os.path.join(REPO, "docs/plans/w7-a3/registry.txt")], capture_output=True, text=True, env=env,
                       timeout=600)
    return r


def classify(d, ref, meta):
    r = subprocess.run(PY + [TOOL, "classify", d, "--ref", ref, "--meta"] + [f"{k}={v}" for k, v in meta.items()],
                       capture_output=True, text=True, env=dict(os.environ, HOST_REPO=REPO), timeout=600)
    c = None
    try:
        c = json.load(open(os.path.join(d, "r4", "class.json")))
    except (OSError, ValueError):
        pass
    return r, c


def main():
    if not os.path.exists(TOOL):
        check("tool exists", False)
        print(f"R4CLSTEST SUMMARY pass=0 fail=1")
        return 1
    with tempfile.TemporaryDirectory() as base:
        fake = os.path.join(base, "fake-replay")
        with open(fake, "w") as f:
            f.write(FAKE)
        os.chmod(fake, 0o755)
        OFF = {"mode": "off", "row": "A"}
        FL = {"mode": "flip", "site": "5", "cyc": "9000", "row": "A", "inst": "_x_", "region": "core0"}
        head, full, n = expand(pins_lines(FROZEN))
        cy = next(c for c in range(9000, n) if int(full[c][2], 16) & 1)     # FRAME (uo_out[0]) high: a word starts
        cs = next(c for c in range(9000, n) if all((int(full[x][0], 16) >> 6) & 1 for x in range(c - 2, c + 3)))
        ref = mk(base, "ref")
        r = extract(ref, fake)
        F = json.load(open(os.path.join(ref, "r4", "facts.json"))) if r.returncode == 0 else {}
        T = F.get("tape", {})
        check("C1 extract of the fault-free run: 198 words, e 15769, 3 scheduled checkpoints, no error",
              r.returncode == 0 and T.get("words") == 198 and T.get("e") == 15769 and T.get("scheduled") == 3
              and T.get("deframe_errors") == 0 and not T.get("decode_error") and not T.get("content_error")
              and T.get("R") == 17 and F["judge"]["as_wanted"] == "yes" and F["host"]["complete"] is True,
              (r.stdout + r.stderr)[-400:] + json.dumps(T)[:400])
        r, c = classify(ref, ref, OFF)
        check("C2 the reference against itself: MASKED, every layer green, nothing differs",
              c and c["class"] == "MASKED" and not c["a"]["red"] and c["b"]["red"] is False and not c["c"]["red"]
              and not c["d"]["flag_red"] and not c["d"]["read_red"] and not c["observable"] and c["truth"]["state"] is False
              and "class=MASKED" in r.stdout, r.stdout[-300:] + r.stderr[-300:])
        frozen_words = open(os.path.join(FROZEN, "glrec", "tape.words")).read()
        check("C3 the words deframed here are the frozen run's tape.words",
              open(os.path.join(ref, "r4", "tape.words")).read() == frozen_words)

        d = mk(base, "null", inj=("2", "5", "9000"))
        extract(d, fake)
        r, c = classify(d, ref, dict(FL, mode="null"))
        check("C4 null control equal to the reference: MASKED, self-check ok", c and c["class"] == "MASKED" and c["inj_ok"])

        d = mk(base, "pad", inj=("1", "5", "9017"))
        flip_pin(d, 9017, 3, 3)                         # uio_out[3] in bench cycle 9017 = tape cycle 9000
        extract(d, fake, "pad")
        r, c = classify(d, ref, dict(FL, cyc="9017"))
        check("C5 a pad differs, replay reports the pad only: CAUGHT-PADS, pad latency 0, truth pads",
              c and c["class"] == "CAUGHT-PADS" and c["truth"]["pads"] and c["truth"]["pads_first"] == 9017
              and c["latency"].get("pads") == 0 and not c["a"]["red"], r.stdout[-300:])

        d = mk(base, "cp", inj=("1", "5", "9017"))
        flip_pin(d, 9017, 3, 3)
        extract(d, fake, "cp+pad")
        r, c = classify(d, ref, dict(FL, cyc="9017"))
        check("C6 replay reports a checkpoint mismatch: CAUGHT-TAPE, checkpoint 12288, latency 12288 + 17 - 9017",
              c and c["class"] == "CAUGHT-TAPE" and c["a"]["detect"] == ["checkpoint:scheduled", 12288]
              and c["latency"].get("tape") == 12288 + 17 - 9017 and c["b"]["red"], r.stdout[-300:])

        d = mk(base, "trace", inj=("1", "5", str(cy)))
        flip_pin(d, cy, 2, 5)                           # TRACE[3] = uo_out[5] in the word's first cycle only
        r0 = extract(d, fake)
        r, c = classify(d, ref, dict(FL, cyc=str(cy)))
        check("C7 one trace pad wrong for one cycle inside a beat: the tape is malformed, CAUGHT-TAPE (real deframe)",
              c and c["class"] == "CAUGHT-TAPE" and any("malformed" in w for w in c["a"]["why"]) and c["truth"]["pads"],
              r.stdout[-300:] + r0.stdout[-200:])

        d = mk(base, "trace1b", inj=("1", "5", str(cy + 1)))
        flip_pin(d, cy + 1, 2, 5)                       # the second cycle of the beat: the word read is unchanged
        extract(d, fake)
        r, c = classify(d, ref, dict(FL, cyc=str(cy + 1)))
        check("C7b a trace pad wrong in the second cycle of a beat: same words, yet the tape is malformed: CAUGHT-TAPE",
              c and c["class"] == "CAUGHT-TAPE" and not c["truth"]["tape"] and c["truth"]["pads"]
              and c["a"]["detect"] == ["deframe", cy + 1 - 17] and c["latency"].get("tape") == 0, r.stdout[-300:])

        d = mk(base, "trace2", inj=("1", "5", str(cy)))
        flip_pin(d, cy, 2, 5)
        flip_pin(d, cy + 1, 2, 5)                       # the whole beat (k_trace = 1: 2 cycles): a wrong tape word
        extract(d, fake)
        r, c = classify(d, ref, dict(FL, cyc=str(cy)))
        check("C8 a whole wrong nibble on the trace port: tape words differ; caught by the tape or by tape + pads",
              c and c["truth"]["tape"] and c["class"] in ("CAUGHT-TAPE", "CAUGHT-PADS"), r.stdout[-300:])

        d = mk(base, "judge", inj=("1", "5", "9017"))
        with open(os.path.join(d, "judge.log"), "w") as f:
            f.write("GC run=W-06b.8N1.3M.p25 proto=uart verdict=FAIL want=pass as_wanted=NO fail=n2 expect=- cycles=11967\n")
        flip_pin(d, 9017, 0, 3)                         # an input pad differs too (the peer's line)
        extract(d, fake)
        r, c = classify(d, ref, dict(FL, cyc="9017"))
        check("C9 only the judge is red: CAUGHT-JUDGE (judge) ... unless the tape content check sees the input pad",
              c and ((c["class"] == "CAUGHT-JUDGE" and c["sub"] == "judge") or (c["class"] == "CAUGHT-PADS"
                     and any("content" in w for w in c["b"]["why"]))), r.stdout[-300:])

        d = mk(base, "judge1", inj=("1", "5", "9000"))
        with open(os.path.join(d, "judge.log"), "w") as f:
            f.write("GC run=W-06b.8N1.3M.p25 proto=uart verdict=FAIL want=pass as_wanted=NO fail=n2 expect=- cycles=11967\n")
        extract(d, fake)
        r, c = classify(d, ref, FL)
        check("C9b the judge's verdict is FAIL and nothing else is red: CAUGHT-JUDGE (judge)",
              c and c["class"] == "CAUGHT-JUDGE" and c["sub"] == "judge" and c["c"]["red"], r.stdout[-300:])

        d = mk(base, "judge2", inj=("1", "5", "9000"))
        with open(os.path.join(d, "judge.log"), "w") as f:
            f.write("Traceback: AdapterError\n")
        extract(d, fake)
        r, c = classify(d, ref, FL)
        check("C10 no judge line at all: CAUGHT-JUDGE (judge)", c and c["class"] == "CAUGHT-JUDGE" and c["sub"] == "judge")

        d = mk(base, "hostread", inj=("1", "5", "9000"))
        hf = json.load(open(os.path.join(d, "host-frames.json")))
        hf[10]["miso"] = hf[10]["miso"][:-2] + ("00" if hf[10]["miso"][-2:] != "00" else "01")
        json.dump(hf, open(os.path.join(d, "host-frames.json"), "w"))
        extract(d, fake)
        r, c = classify(d, ref, FL)
        check("C11 one byte the host read differs: CAUGHT-JUDGE (host-read), truth host",
              c and c["class"] == "CAUGHT-JUDGE" and c["sub"] == "host-read" and c["truth"]["host_read"]
              and c["truth"]["host_first"] == 10, r.stdout[-300:])

        d = mk(base, "hostflag", inj=("1", "5", "9000"))
        rj = json.load(open(os.path.join(d, "result.json")))
        rj["info"]["finish"]["overrun"] = 1
        json.dump(rj, open(os.path.join(d, "result.json"), "w"))
        extract(d, fake)
        r, c = classify(d, ref, FL)
        check("C12 an end-of-run flag differs: CAUGHT-JUDGE (host-flag)",
              c and c["class"] == "CAUGHT-JUDGE" and c["sub"] == "host-flag", r.stdout[-300:])

        d = mk(base, "silent", inj=("1", "5", str(cs)))
        flip_pin(d, cs, 2, 7)                           # MISO (uo_out[7]) for one cycle while CS_n is high
        extract(d, fake)
        r, c = classify(d, ref, dict(FL, cyc=str(cs)))
        check("C13 a pad differs that no layer reads (MISO outside a frame): SILENT, observable",
              c and c["class"] == "SILENT" and c["observable"] and c["truth"]["pads"] and c["latency"].get("truth_pads") == 0,
              r.stdout[-300:])

        d = mk(base, "latent", inj=("1", "5", "9000"), state="00110100")
        extract(d, fake)
        r, c = classify(d, ref, FL)
        check("C14 only the end state differs: LATENT, 1 flip-flop (index 0: the last character of the vector)", c and c["class"] == "LATENT" and c["truth"]["state_flops"] == 1 and c["truth"]["state_flop_list"] == [0])

        d = mk(base, "nostate", inj=("1", "5", "9000"))
        os.remove(os.path.join(d, "r4state.txt"))
        extract(d, fake)
        r, c = classify(d, ref, FL)
        check("C15 no end-state file and nothing observable: LATENT (never MASKED without the state)",
              c and c["class"] == "LATENT" and c["truth"]["state"] is True)

        d = mk(base, "mech", inj=("1", "5", "9000"))
        t = open(os.path.join(d, "r4inj.txt")).read().replace("ok=1", "ok=0")
        open(os.path.join(d, "r4inj.txt"), "w").write(t)
        extract(d, fake)
        r, c = classify(d, ref, FL)
        check("C16 the injector's self-check failed: MECHANICAL, not a class", c and c["class"] == "MECHANICAL" and not c["inj_ok"])
        r, c = classify(d, ref, dict(FL, site="6"))
        check("C17 the injector log names another site than the run: MECHANICAL", c and c["class"] == "MECHANICAL")
        d = mk(base, "mech2")
        extract(d, fake)
        r, c = classify(d, ref, FL)
        check("C18 a 'flip' run whose injector was off: MECHANICAL", c and c["class"] == "MECHANICAL")

        d = mk(base, "cut", inj=("1", "5", "9000"))
        write_pins(d, pins_lines(d)[:-1])               # no end line: the simulation died
        os.remove(os.path.join(d, "result.json"))
        extract(d, fake)
        r, c = classify(d, ref, FL)
        check("C19 a simulation that neither ended its log nor hit the bench bound: MECHANICAL",
              c and c["class"] == "MECHANICAL" and "simulation" in c["sub"], r.stdout[-300:])

        d = mk(base, "bound", inj=("1", "5", "9000"))
        head, full, n = expand(pins_lines(d))
        write_pins(d, collapse(head, full, 12001)[:-1] + ["# RECTB BOUND cycle 12001 reached"])
        os.remove(os.path.join(d, "result.json"))
        with open(os.path.join(d, "sim.log"), "a") as f:
            f.write("RECTB BOUND cycle 12001 reached\n")
        extract(d, fake)
        r, c = classify(d, ref, FL)
        check("C19b the bench bound cut the run: the capture so far is analysed: no end mark, CAUGHT-TAPE, host flag red",
              c and c["class"] == "CAUGHT-TAPE" and any("no-end-mark" in w for w in c["a"]["why"]) and c["d"]["flag_red"]
              and c["truth"]["pads"] and c["truth"]["end"] == [12001, 16216], r.stdout[-300:] + json.dumps(c)[:600])

        d = mk(base, "xpad", inj=("1", "5", "9017"))
        head, full, n = expand(pins_lines(d))
        f = list(full[9017]); f[3] = "xx"; full[9017] = f
        write_pins(d, collapse(head, full, n))
        extract(d, fake)
        r, c = classify(d, ref, dict(FL, cyc="9017"))
        check("C20 an X on a boundary pad: no pad reference can be built: CAUGHT-PADS",
              c and c["class"] == "CAUGHT-PADS" and any("pad-reference" in w for w in c["b"]["why"]), r.stdout[-300:])

        d = mk(base, "refuse", inj=("1", "5", "9000"))
        extract(d, fake, "refuse")
        r, c = classify(d, ref, FL)
        check("C21 the replay tool refuses the tape: CAUGHT-TAPE", c and c["class"] == "CAUGHT-TAPE"
              and any("replay-refused" in w for w in c["a"]["why"]))
    print(f"R4CLSTEST SUMMARY pass={sum(res)} fail={len(res) - sum(res)}")
    return 0 if all(res) else 1


if __name__ == "__main__":
    sys.exit(main())
