#!/usr/bin/env python3
"""W11-J SMBus+PEC judge (role 寅; docs/plans/w11/judge-smbus/PROFILE.md). One bench run -> verdict.json and one
'GC run=...' line. Standard library plus test/judges/vcd1.py, test/host/adapter.py (pin dump -> pad view) and the
third-party decoder sigrok-cli 0.7.2 / libsigrokdecode 0.5.3 `i2c` (test/ledger.yaml id sigrok-decoders).

spec_ref: SMBus 3.3.1 §5.2, §6.4, §6.5.3 (r2), §6.5.4, §6.5.5 (PEC and protocol rows), Table 2 (through smbus_bus);
PROFILE r2 §3.2, §5, §8 (write after Sr, payload content, plan rx_format, hygiene).

Columns (each PASS or FAIL with findings; verdict PASS iff none FAIL):
  rc    harness: host run complete, peer master done without error, the peer's planned bytes = the row's
        (smbus_spec.messages, B flip included), the peer's Table 2 times (smbus_bus harness), the decoded PEC of each
        peer write correct exactly when the row says so, the pin dump readable (adapter)
  seq   sigrok i2c tokens (S, Sr, P, AW/AR:addr, DW/DR:byte, A, N) = smbus_spec.expect tokens; no warning row
  pec   on the sigrok-decoded bytes: every PEC the chip sent on a read or a Receive Byte (r2) = CRC-8 over the
        message's bytes; on every write with PEC to the chip, ACK after a correct PEC and NACK after a wrong one
        (Q-SV2 (a)); messages without PEC have nothing to check here (their bytes: seq, bits)
  bits  smbus_bus: the chip's SMBDAT pull at every clock = expected; no chip drive outside a message; r2: no SMBDAT
        pull starts between a segment's last clock and its Sr / STOP
  tim   smbus_bus: Table 2 rules on the chip's own drives (PROFILE §6)
  rx    the popped RX words, classified by the plan's rx_format, = the expected records (PROFILE §5); r2: a row with
        a write after Sr (srw) leaves that message's records unjudged: before + anything + after
  hyg   FLAGS ILL = 0 and OVERRUN = 0, CHIP_STAT OP_REJ = 0, HIF_ERR = 0, no pad-monitor error (PROFILE §8)
Info printed for the autonomy receipt: the decoded nominal bit time (rule (3)) and every message's start time (5).

usage: smbus_judge.py --dir RUNDIR --row 'ROW LINE' [--want W]
  RUNDIR holds result.json, plan.json and pins.vcd (or pins.vcd.gz) of the bench; writes judge.vcd, sigrok.tsv,
  verdict.json; prints 'GC run=...'; exit 0 iff as wanted."""
import argparse
import gzip
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
for _d in ("test/judges", "test/host", "test/proto_model"):
    sys.path.insert(1, os.path.join(REPO, _d))
import smbus_spec as sp  # noqa: E402
import smbus_bus as sb  # noqa: E402
import vcd1  # noqa: E402

COLS = ("rc", "seq", "pec", "bits", "tim", "rx", "hyg")
SIG_CLASSES = {"start": "start", "repeat-start": "repeat-start", "stop": "stop", "ack": "ack", "nack": "nack",
               "address-read": "address-read", "address-write": "address-write", "data-read": "data-read",
               "data-write": "data-write", "warnings": "warning"}
TOK = {"start": "S", "repeat-start": "Sr", "stop": "P", "ack": "A", "nack": "N", "address-read": "AR",
       "address-write": "AW", "data-read": "DR", "data-write": "DW"}
LINE = re.compile(r"(\d+)-(\d+) i2c-1: (.*)")
SIGROK_TIMEOUT_S = 600


# ---------------------------------------------------------------- sigrok (third party)
def _cli(args):
    r = subprocess.run(["sigrok-cli"] + args, capture_output=True, text=True, timeout=SIGROK_TIMEOUT_S)
    if r.returncode != 0 or r.stderr.strip():
        raise RuntimeError(f"sigrok-cli {' '.join(args)}: rc={r.returncode} {r.stderr.strip()[:300]}")
    return r.stdout


def sigrok_texts(vcd_path):
    """{class: [output lines]} of sigrok-cli i2c on the judge VCD, one run per annotation class (sigrok-cli prints
    no class; test/usb_model/sigrokrun.py pattern); the samplerate must be 1 GHz (1 sample per ns)"""
    m = re.search(r"^Samplerate: (\d+)$", _cli(["-I", "vcd", "-i", str(vcd_path), "--show"]), re.M)
    if not m or int(m.group(1)) != 10**9:
        raise RuntimeError(f"samplerate of {vcd_path}: {m.group(1) if m else 'none'} (1 GHz expected)")
    out = {}
    for cls in SIG_CLASSES:
        out[cls] = _cli(["-I", "vcd", "-i", str(vcd_path), "-P", "i2c:scl=i2c_scl:sda=i2c_sda", "-A", f"i2c={cls}",
                         "--protocol-decoder-samplenum"]).splitlines()
    return out


def sigrok_parse(texts):
    """{class: lines} -> rows (start_ns, end_ns, class, text); the R/W row of an address byte (text without a hex
    value) is dropped (as test/proto_model/run_i2c.sigrok_i2c_tsv)"""
    rows = []
    for cls, lines in texts.items():
        if cls not in SIG_CLASSES:
            raise RuntimeError(f"unknown sigrok class {cls!r}")
        for line in lines:
            if not line.strip():
                continue
            m = LINE.fullmatch(line.strip())
            if not m:
                raise RuntimeError(f"unexpected sigrok line for {cls}: {line!r}")
            text = m.group(3)
            if cls.startswith(("address", "data")):
                h = re.fullmatch(r".*: ([0-9A-Fa-f]+)", text)
                if not h:
                    continue
                text = h.group(1)
            rows.append((int(m.group(1)), int(m.group(2)), SIG_CLASSES[cls], text))
    return sorted(rows, key=lambda r: r[0])


def tsv(rows):
    return "start_ns\tend_ns\tdecoder\tclass\ttext\n" + "".join(f"{a}\t{b}\ti2c\t{c}\t{t}\n" for a, b, c, t in rows)


def tokens(rows):
    toks, warn = [], []
    for start, _, cls, text in sorted(rows, key=lambda r: r[0]):
        if cls == "warning":
            warn.append(f"sigrok warning at {start} ns: {text}")
            continue
        k = TOK.get(cls)
        if k is None:
            continue
        toks.append((f"{k}:{int(text, 16):02X}" if k in ("AW", "AR", "DW", "DR") else k, start))
    return toks, warn


# ---------------------------------------------------------------- columns
def seq_findings(toks, want):
    got = [t for t, _ in toks]
    if got == want:
        return []
    k = next((i for i in range(min(len(got), len(want))) if got[i] != want[i]), min(len(got), len(want)))
    at = f" at {toks[k][1]} ns" if k < len(toks) else ""
    return [f"sigrok tokens differ at {k}{at}: got {' '.join(got[k:k + 6]) or '(end)'}, expected "
            f"{' '.join(want[k:k + 6]) or '(end)'} ({len(got)} tokens, {len(want)} expected)"]


def _messages(toks):
    """token messages: [[(tok, t), ...]] from S to P"""
    out, cur = [], None
    for tk in toks:
        if tk[0] == "S":
            cur = [tk]
            out.append(cur)
        elif cur is not None:
            cur.append(tk)
            if tk[0] == "P":
                cur = None
    return out


def pec_findings(toks, row):
    """(pec findings, harness findings) on the decoded messages to the chip"""
    f, h = [], []
    planned = [m for m in sp.messages(row)]
    for i, msg in enumerate(_messages(toks)):
        names = [t for t, _ in msg]
        if (len(names) < 2 or not names[1].startswith(("AW:", "AR:"))
                or int(names[1][3:], 16) != row["addr"]):
            continue
        a = int(names[1][3:], 16)
        acks = {}
        seq, j = [], 1
        while j < len(names):
            t = names[j]
            if re.fullmatch(r"(AW|AR|DW|DR):[0-9A-F]{2}", t):
                b = int(t[3:], 16)
                if t.startswith("AW"):
                    b = a << 1
                elif t.startswith("AR"):
                    b = (a << 1) | 1
                ack = names[j + 1] if j + 1 < len(names) and names[j + 1] in ("A", "N") else None
                seq.append((t[:2], b, ack))
            j += 1
        dw = [x for x in seq if x[0] == "DW"]
        dr = [x for x in seq if x[0] == "DR"]
        if seq and seq[0][0] == "AR":                             # Receive Byte (r2): addr+R, data, PEC if asked
            if len(dr) == 2:
                body = [seq[0][1], dr[0][1]]
                if sp.crc8(body) != dr[1][1]:
                    f.append(f"message {i}: the chip's Receive Byte PEC 0x{dr[1][1]:02X}, CRC-8 of "
                             f"{' '.join(f'{b:02X}' for b in body)} is 0x{sp.crc8(body):02X}")
            continue
        if not dw:
            continue
        n = 2 if sp.is_word(dw[0][1]) else 1
        if any(x[0] == "AR" for x in seq):
            if len(dr) == n + 1:
                body = [x[1] for x in seq if x[0] in ("AW", "AR", "DW")] + [x[1] for x in dr[:-1]]
                if sp.crc8(body) != dr[-1][1]:
                    f.append(f"message {i}: the chip's read PEC 0x{dr[-1][1]:02X}, CRC-8 of "
                             f"{' '.join(f'{b:02X}' for b in body)} is 0x{sp.crc8(body):02X}")
        elif len(dw) == n + 2:
            body = [a << 1] + [x[1] for x in dw[:-1]]
            ok = sp.crc8(body) == dw[-1][1]
            ack = dw[-1][2]
            if ok and ack != "A":
                f.append(f"message {i}: correct PEC 0x{dw[-1][1]:02X} answered {ack or 'nothing'}, ACK due")
            if not ok and ack != "N":
                f.append(f"message {i}: wrong PEC 0x{dw[-1][1]:02X} (CRC-8 0x{sp.crc8(body):02X}) answered "
                         f"{ack or 'nothing'}, NACK due (Q-SV2 (a))")
            same = [m for m in planned if m["kind"] in ("wb", "ww") and m["has_pec"] and m["master"][:-1] == body]
            if same and all(m["pec_ok"] != ok for m in same):
                h.append(f"message {i}: the peer's PEC is {'right' if ok else 'wrong'}, the row says otherwise")
    return f, h


def rx_decode(words, fmt):
    for k in ("byte", "end_ok", "end_bad"):
        if k not in fmt or not {"mask", "match"} <= set(fmt[k]):
            raise ValueError(f"rx_format needs {k} with mask and match")
    if "shift" not in fmt["byte"]:
        raise ValueError("rx_format byte needs shift")
    recs, f = [], []
    for i, w in enumerate(words):
        hit = [k for k in ("byte", "end_ok", "end_bad") if (w & fmt[k]["mask"]) == fmt[k]["match"]]
        if len(hit) != 1:
            f.append(f"RX word {i} 0x{w:04X} matches {hit or 'no class'} of rx_format")
            continue
        if hit[0] == "byte":
            recs.append(("B", (w >> fmt["byte"]["shift"]) & 0xFF))
        else:
            recs.append(("OK",) if hit[0] == "end_ok" else ("BAD",))
    return recs, f


def _rx_text(recs):
    return " ".join(f"{r[1]:02X}" if r[0] == "B" else r[0] for r in recs) or "(none)"


def rx_findings(recs, want, gap=None):
    """recs = want; with gap (r2, a write after Sr, PROFILE §5): recs = want[:gap] + anything + want[gap:]"""
    recs, want = list(recs), list(want)
    if gap is None:
        if recs == want:
            return []
        return [f"RX content {_rx_text(recs)}, expected {_rx_text(want)}"]
    head, tail = want[:gap], want[gap:]
    if len(recs) >= len(want) and recs[:len(head)] == head and recs[len(recs) - len(tail):] == tail:
        return []
    return [f"RX content {_rx_text(recs)}, expected {_rx_text(head)} + (records of the write after Sr, not judged)"
            f" + {_rx_text(tail)}"]


def hyg_findings(result):
    f = []
    fin = result.get("finish")
    if not isinstance(fin, dict):
        return ["no final reads (finish)"]
    fl, cs, he = fin.get("flags"), fin.get("chip_stat"), fin.get("hif_err")
    if fl is None or cs is None or he is None:
        return [f"final reads incomplete: {fin}"]
    if fl >> 4 & 1:
        f.append(f"FLAGS ILL = 1 (FLAGS 0x{fl:04X})")
    if fl >> 3 & 1:
        f.append(f"FLAGS OVERRUN = 1 (FLAGS 0x{fl:04X})")
    if cs & 1:
        f.append(f"CHIP_STAT OP_REJ = 1 (0x{cs:04X})")
    if he:
        f.append(f"HIF_ERR = 0x{he:04X}")
    for e in (result.get("padmon") or {}).get("errors", []):
        f.append(f"pad monitor: {e}")
    return f


def rc_findings(result, row):
    f = []
    if result.get("complete") is not True or result.get("error"):
        f.append(f"host run not complete: {result.get('error')}")
    peer = result.get("peer") or {}
    if peer.get("done") is not True or peer.get("error"):
        f.append(f"peer master not done: {peer.get('error')}")
    want = [m["master"] for m in sp.messages(row)]
    if peer.get("plan") != want:
        f.append(f"the peer's planned bytes {peer.get('plan')} are not the row's {want}")
    return f


def judge(pw, row, result, plan, srows):
    exp = sp.expect(row)
    bw = sb.view(pw)
    bc = sb.check(bw, exp["msgs"])
    toks, warn = tokens(srows)
    pf, ph = pec_findings(toks, row)
    cols = {}
    cols["rc"] = rc_findings(result, row) + bc["harness"] + ph
    cols["seq"] = seq_findings(toks, exp["tokens"]) + warn
    cols["pec"] = pf
    cols["bits"] = bc["bits"]
    cols["tim"] = bc["tim"]
    try:
        recs, rf = rx_decode(list(result.get("pops") or []), (plan or {}).get("rx_format") or {})
        cols["rx"] = rf + rx_findings(recs, exp["rx"], exp.get("rx_gap"))
    except ValueError as e:
        cols["rx"] = [f"plan: {e}"]
    cols["hyg"] = hyg_findings(result)
    out = {c: ("FAIL" if cols[c] else "PASS", cols[c]) for c in COLS}
    info = dict(bc["info"])
    info["sigrok_starts_ns"] = [t for k, t in toks if k == "S"]
    return out, info


def verdict(cols, want):
    """(verdict, as_wanted, sorted FAIL columns); want 'pass' or 'red:J' (FAIL with J red and rc PASS)"""
    if "rc" not in cols:
        raise ValueError("no rc column")
    fails = sorted(c for c, v in cols.items() if v[0] == "FAIL")
    v = "PASS" if not fails else "FAIL"
    if want == "pass":
        return v, v == "PASS", fails
    if want.startswith("red:") and len(want) > 4:
        return v, v == "FAIL" and want[4:] in fails and cols["rc"][0] == "PASS", fails
    raise ValueError(f"want {want!r}")


# ---------------------------------------------------------------- CLI
def judge_wave(bw):
    """the VCD sigrok reads: i2c_scl, i2c_sda = the bus lines, plus the chip's pulls and the bench levels"""
    ch = {"i2c_scl": bw.changes("scl"), "i2c_sda": bw.changes("sda"), "chip_scl": bw.changes("scl_chip"),
          "chip_sda": bw.changes("sda_chip"), "ext_scl": bw.changes("scl_ext"), "ext_sda": bw.changes("sda_ext")}
    return vcd1.Wave(ch, bw.end_time)


def judge_vcd_text(bw):
    """the judge VCD (vcd1.to_vcd_text of judge_wave) closed by the run's end time: sigrok's VCD input makes samples
    only up to the last timestamp of the file, so without it the last STOP (the file's last change) is never decoded
    (build-machine run of 2026-12-21, cal step)"""
    text = vcd1.to_vcd_text(judge_wave(bw), module="judge")
    last = max([int(x[1:]) for x in text.splitlines() if x.startswith("#")] or [0])
    if bw.end_time > last:
        text += f"#{bw.end_time}\n"
    return text


def read_dump(d):
    p = os.path.join(d, "pins.vcd")
    if os.path.exists(p):
        return open(p).read()
    if os.path.exists(p + ".gz"):
        with gzip.open(p + ".gz", "rt") as f:
            return f.read()
    raise FileNotFoundError(f"no pins.vcd(.gz) in {d}")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--row", required=True)
    ap.add_argument("--want", default=None)
    a = ap.parse_args(argv)
    row = sp.parse_row(a.row)
    want = a.want or row["want"]
    d = a.dir
    info, cols = {}, None
    try:
        result = json.load(open(os.path.join(d, "result.json")))
    except Exception as e:  # noqa: BLE001 - the run left no result: rc FAIL
        result = None
        cols = {c: ("PASS", []) for c in COLS}
        cols["rc"] = ("FAIL", [f"result.json: {type(e).__name__}: {e}"])
    if result is not None:
        try:
            import adapter
            plan = json.load(open(os.path.join(d, "plan.json")))
            pw, pinfo = adapter.pad_wave(read_dump(d))
            bw = sb.view(pw)
            jp = os.path.join(d, "judge.vcd")
            with open(jp, "w") as f:
                f.write(judge_vcd_text(bw))
            srows = sigrok_parse(sigrok_texts(jp))
            with open(os.path.join(d, "sigrok.tsv"), "w") as f:
                f.write(tsv(srows))
            cols, info = judge(pw, row, result, plan, srows)
            info["origin_ps"] = pinfo.get("origin_ps")
        except Exception as e:  # noqa: BLE001 - a judge that cannot run is a FAIL of the run, never a pass
            import traceback
            cols = {c: ("PASS", []) for c in COLS}
            cols["rc"] = ("FAIL", [f"judge: {type(e).__name__}: {e}", traceback.format_exc()[-1500:]])
    v, ok, fails = verdict(cols, want)
    out = {"run": row["key"], "proto": "smbus", "row": row["line"], "verdict": v, "want": want, "as_wanted": ok,
           "fails": fails, "judges": cols, "info": info}
    with open(os.path.join(d, "verdict.json"), "w") as f:
        json.dump(out, f, indent=1, default=str)
    first = next((cols[c][1][0] for c in fails), "")
    line = (f"GC run={row['key']} proto=smbus verdict={v} want={want} as_wanted={'yes' if ok else 'NO'} "
            f"fails={','.join(fails) or '-'} nominal_bit_ns={info.get('nominal_bit_ns')} "
            f"starts_ns={','.join(str(x) for x in info.get('starts_ns', [])) or '-'} "
            f"first_change_ns={info.get('first_change_ns')}" + (f" first={first[:200]}" if first else ""))
    print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
