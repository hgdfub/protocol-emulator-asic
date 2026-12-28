"""Shared helpers of test/proto_model (W3 WP8b step B4): tools/modelrun scripts, runs and the chip's drive.

- Script: a tools/modelrun script built from lines, with extra pad events (a peer's stimulus) appended.
- parse_script(text): the directives of a script (the subset the harness needs: period, run, od, op, pad, load).
- run_modelrun(script, out_dir, tag): runs the CLI (tools/modelrun/modelrun_cli.exe) with --export and
  --pop-log; returns a Run (rc, wave, notes, pops, export, paths). Never raises on a model error: rc and stderr
  say what happened.
- chip_outputs(wave): the chip's own outputs of a run as canonical bytes (uo_out_0..6, uio_out_0..7,
  uio_oe_0..7 change lists); the fixed-point replay compares these between passes.
- pull_trace(wave, j) / drive_trace(wave, j): the chip's drive of pad uio_j as change lists: pull = uio_oe AND NOT
  uio_out (open-drain view), drive = uio_out where uio_oe = 1 else None (push-pull view).
Standard library and test/judges/vcd1.py only.
"""
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO / "test" / "judges"))
import vcd1  # noqa: E402

PAD_INPUTS = [f"ui_in_{i}" for i in range(5)] + [f"uio_in_{j}" for j in range(8)]
CHIP_OUTPUTS = [f"uo_out_{i}" for i in range(7)] + [f"uio_out_{j}" for j in range(8)] + [f"uio_oe_{j}" for j in range(8)]


def modelrun_cli():
    return os.environ.get("MODELRUN", str(REPO / "_build" / "default" / "tools" / "modelrun" / "modelrun_cli.exe"))


def pasm():
    return os.environ.get("PASM", str(REPO / "_build" / "default" / "tools" / "asm" / "pasm.exe"))


class ScriptError(ValueError):
    pass


def _strip(line):
    i = line.find("#")
    return (line if i < 0 else line[:i]).split()


def parse_script(text):
    """{'period', 'run', 'od': [names], 'ops': [(cycle, kind, args)], 'pads': [(t_ns, name, level)],
    'loads': [(cycle, core, file, pc0, nwords or None)]} in file order. Only the syntax; the CLI validates."""
    out = {"period": 20, "run": None, "od": [], "ops": [], "pads": [], "loads": []}
    for n, raw in enumerate(text.splitlines(), 1):
        tok = _strip(raw)
        if not tok:
            continue
        try:
            if tok[0] == "period":
                out["period"] = int(tok[1], 0)
            elif tok[0] == "run":
                out["run"] = int(tok[1], 0)
            elif tok[0] == "od":
                out["od"] += tok[1:]
            elif tok[0] == "op":
                out["ops"].append((int(tok[1], 0), tok[2], tok[3:]))
            elif tok[0] == "pad":
                out["pads"].append((int(tok[1], 0), tok[2], int(tok[3], 0)))
            elif tok[0] == "load":
                out["loads"].append((int(tok[1], 0), int(tok[2], 0), tok[3], int(tok[4], 0) if len(tok) > 4 else 0))
            else:
                raise ScriptError(f"line {n}: unknown directive {tok[0]!r}")
        except (IndexError, ValueError) as e:
            raise ScriptError(f"line {n}: {raw.strip()!r}: {e}") from None
    if out["run"] is None:
        raise ScriptError("no run line")
    return out


class Script:
    """A script as text lines plus pad events added by the harness (a peer's stimulus)."""

    def __init__(self, lines, base_dir=None):
        self.lines = list(lines)
        self.extra = []          # (t_ns, pad, level)
        self.base_dir = base_dir  # directory the 'load' files are relative to
        self.dropped = 0

    def copy(self):
        s = Script(self.lines, self.base_dir)
        s.extra = list(self.extra)
        return s

    def end_ns(self):
        period, run = 20, None
        for line in self.lines:
            tok = _strip(line)
            if tok and tok[0] == "period":
                period = int(tok[1], 0)
            elif tok and tok[0] == "run":
                run = int(tok[1], 0)
        return None if run is None else run * period

    def with_pads(self, events):
        """A copy with these pad events added; events at or after the run's end (they cannot be sampled, and
        the CLI refuses them) are dropped and counted in .dropped."""
        s = self.copy()
        end = self.end_ns()
        ev = sorted(set(events), key=lambda e: (e[0], e[1]))
        s.extra = [e for e in ev if end is None or e[0] < end]
        s.dropped = len(ev) - len(s.extra)
        return s

    def text(self):
        body = list(self.lines)
        if self.extra:
            body.append("# --- stimulus added by test/proto_model")
            body += [f"pad {t} {p} {lv}" for t, p, lv in self.extra]
        return "\n".join(body) + "\n"

    def parsed(self):
        return parse_script(self.text())

    def write(self, path):
        path = pathlib.Path(path)
        text = self.text()
        if self.base_dir is not None:
            # make 'load' paths absolute so that the script can live anywhere
            fixed = []
            for line in text.splitlines():
                tok = _strip(line)
                if tok and tok[0] == "load" and not os.path.isabs(tok[3]):
                    tok[3] = str(pathlib.Path(self.base_dir) / tok[3])
                    line = " ".join(tok)
                fixed.append(line)
            text = "\n".join(fixed) + "\n"
        path.write_text(text)
        return path


class Run:
    def __init__(self, rc, stdout, stderr, vcd, export_path, pops_path, script_path):
        self.rc, self.stdout, self.stderr = rc, stdout, stderr
        self.vcd, self.export_path, self.pops_path, self.script_path = vcd, export_path, pops_path, script_path
        self.notes = [l[len("modelrun: note: "):] for l in stderr.splitlines() if l.startswith("modelrun: note: ")]
        self.wave = vcd1.parse_file(str(vcd)) if rc == 0 and vcd.exists() else None
        self.export = {}
        if rc == 0 and export_path.exists():
            for line in export_path.read_text().splitlines():
                if line and not line.startswith("#"):
                    k, v = line.split(" ", 1)
                    self.export[k] = v
        self.pops = []
        if rc == 0 and pops_path.exists():
            for line in pops_path.read_text().splitlines():
                c, k, w = line.split()
                self.pops.append((int(c), int(k), int(w, 16)))

    def fifo(self, core, which):
        """The words left in a FIFO at the end ('RXF' or 'TXF'), from the export."""
        n = int(self.export.get(f"core{core}.{which}.COUNT", "0x0"), 16)
        return [int(self.export[f"core{core}.{which}.{i}"], 16) for i in range(n)]


def run_modelrun(script, out_dir, tag):
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sp = script.write(out_dir / f"{tag}.txt") if isinstance(script, Script) else pathlib.Path(script)
    vcd, st, pops = out_dir / f"{tag}.vcd", out_dir / f"{tag}.state", out_dir / f"{tag}.pops"
    p = subprocess.run([modelrun_cli(), str(sp), str(vcd), "--export", str(st), "--pop-log", str(pops)],
                       capture_output=True, text=True)
    return Run(p.returncode, p.stdout, p.stderr, vcd, st, pops, sp)


def chip_outputs(wave):
    """Canonical bytes of the chip's own outputs (one line per wire: name and its change list)."""
    lines = []
    for n in CHIP_OUTPUTS:
        ch = wave.changes(n)
        lines.append(n + " " + " ".join(f"{t}:{v}" for t, v in ch))
    return ("\n".join(lines) + "\n").encode("ascii")


def _merge(a, b, fn):
    times = sorted({t for t, _ in a} | {t for t, _ in b})
    out, ia, ib, va, vb = [], 0, 0, a[0][1], b[0][1]
    for t in times:
        while ia < len(a) and a[ia][0] <= t:
            va = a[ia][1]
            ia += 1
        while ib < len(b) and b[ib][0] <= t:
            vb = b[ib][1]
            ib += 1
        v = fn(va, vb)
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out


def pull_trace(wave, j):
    """[(t, 1 if the chip pulls uio_j low else 0)] (uio_oe AND NOT uio_out), change list from 0."""
    return _merge(wave.changes(f"uio_oe_{j}"), wave.changes(f"uio_out_{j}"), lambda oe, o: 1 if oe and not o else 0)


def drive_trace(wave, j):
    """[(t, None | 0 | 1)]: uio_out_j while uio_oe_j = 1, else None (not driven)."""
    return _merge(wave.changes(f"uio_oe_{j}"), wave.changes(f"uio_out_{j}"), lambda oe, o: o if oe else None)


def value_at(changes, t):
    """Value of a change list at time t (the last change at or before t)."""
    v = changes[0][1]
    for tc, vc in changes:
        if tc <= t:
            v = vc
        else:
            break
    return v


def events_to_pads(changes, pad):
    """A change list [(t, level)] -> modelrun pad events (t, pad, level), the first at time 0."""
    out = []
    for t, v in changes:
        if v not in (0, 1):
            raise ValueError(f"{pad}: level {v!r} at {t} ns is not 0 or 1")
        out.append((int(t), pad, int(v)))
    if not out or out[0][0] != 0:
        raise ValueError(f"{pad}: the stimulus must start at time 0")
    return out
