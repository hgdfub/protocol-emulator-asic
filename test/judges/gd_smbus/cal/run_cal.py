#!/usr/bin/env python3
"""W11-J SMBus+PEC judge calibration on synthetic VCDs made from the spec (smbus_synth: Table10 Standard-mode peer
and an ideal SMBus target, never the chip), design v1 §6.2 style (role 寅; PROFILE.md §6). Runs in protoemu-judge:w3
(sigrok-cli 0.7.2, libsigrokdecode 0.5.3 i2c).

Per case: synthetic run -> the judge VCD (smbus_judge.judge_vcd_text) -> sigrok-cli i2c -> (a) with annot: the sigrok
tokens must equal the synthetic run's own decoded tokens ("sigrok i2c annotations as expected on the same file");
(b) smbus_judge.judge with the sigrok rows: each named column must have the wanted colour. Threshold pairs: green at
the bound, red one 25-ns cycle past it. Cases with sigrok=False (25-ms stretches: 25 M samples) use the synthetic
rows for (b) and skip (a).
Prints 'SMBCAL case=... ok|wrong ...' per case and 'SMBCAL SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
usage: run_cal.py --out DIR [--no-sigrok]  (--no-sigrok: local dry run only, not the calibration)"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.path.insert(0, PKG)
sys.path.insert(1, os.path.join(PKG, ".."))
import smbus_spec as sp  # noqa: E402
import smbus_bus as sb  # noqa: E402
import smbus_judge as sj  # noqa: E402
import smbus_synth as sy  # noqa: E402

ROWS = os.path.join(PKG, "..", "..", "..", "docs", "plans", "w11", "judge-smbus", "lists", "smbus.txt")
WB = "K P wb:2A:21:5A"
ACK0 = (0, 0, 0, 8)
ST = {"stretch": (1000, 6000)}
EXT = 12_500_000
RCV = "K P rcv:2A=C3"
RCVNP = "K P rcv:2A=3C:nopec"
RBNP = "K P rb:2A:23=C3:nopec"
SRW = "K P srw:2A:21 wb:2A:21:5A"


def cases():
    out = []
    for line in open(ROWS):
        t = line.split("#", 1)[0].strip()
        if t:
            out.append((f"green-{t.split()[0]}", t, {}, {c: "PASS" for c in sj.COLS}, True, True))
    out += [
        ("ack-4450", WB, {"clock": {ACK0: {"delay": 4450}}}, {"tim": "PASS", "seq": "PASS"}, True, True),
        ("ack-4475", WB, {"clock": {ACK0: {"delay": 4475}}}, {"tim": "FAIL", "seq": "PASS"}, True, True),
        ("setup-250", WB, {"clock": {ACK0: dict(ST, delay=5750)}}, {"tim": "PASS"}, True, True),
        ("setup-225", WB, {"clock": {ACK0: dict(ST, delay=5775)}}, {"tim": "FAIL"}, True, True),
        ("hold-300", WB, {"clock": {ACK0: {"delay": 300}}}, {"tim": "PASS"}, True, True),
        ("hold-275", WB, {"clock": {ACK0: {"delay": 275}}}, {"tim": "FAIL"}, True, True),
        ("high-change", WB, {"clock": {ACK0: {"high_toggle": 2000}}}, {"tim": "FAIL"}, False, True),
        ("nack-due-cmd", WB, {"clock": {(0, 0, 1, 8): {"flip": True}}},
         {"bits": "FAIL", "seq": "FAIL", "rc": "PASS"}, True, True),
        ("nack-due-addr", WB, {"clock": {ACK0: {"flip": True}}}, {"bits": "FAIL", "seq": "FAIL"}, True, True),
        ("pec-read-51", "K P rb:2A:23=C3", {"read_pec_xor": 0x01}, {"pec": "FAIL"}, True, True),
        ("pec-read-D0", "K P rb:2A:23=C3", {"read_pec_xor": 0x80}, {"pec": "FAIL"}, True, True),
        ("pec-bad-acked", "K P wb:2A:21:5A:pec^01", {"clock": {(0, 0, 3, 8): {"flip": True}}},
         {"pec": "FAIL", "bits": "FAIL"}, True, True),
        ("pec-bad-nacked", "K P wb:2A:21:5A:pec^01", {}, {c: "PASS" for c in sj.COLS}, True, True),
        ("stretch-4450", WB, {"clock": {ACK0: {"stretch": (4450, 6000)}}}, {"tim": "PASS"}, True, True),
        ("stretch-4475", WB, {"clock": {ACK0: {"stretch": (4475, 6000)}}}, {"tim": "FAIL"}, True, True),
        ("text-25ms", WB, {"clock": {(0, 0, 1, 3): {"stretch": (1000, 5300 + EXT)},
                                     (0, 0, 2, 3): {"stretch": (1000, 5300 + EXT)}}}, {"tim": "PASS"}, False, False),
        ("text-25ms+25", WB, {"clock": {(0, 0, 1, 3): {"stretch": (1000, 5300 + EXT)},
                                        (0, 0, 2, 3): {"stretch": (1000, 5300 + EXT + 25)}}},
         {"tim": "FAIL"}, False, False),
        ("idle-drive", "K P wb:2A:21:5A idle:50000 wb:2A:21:5A", {"idle_pull": (0, 10000, 3000)},
         {"bits": "FAIL"}, False, True),
        ("silent", WB, {"silent": True}, {"seq": "FAIL", "bits": "FAIL", "rx": "FAIL", "rc": "PASS"}, True, True),
        ("peer-tlow-4675", WB, {"master": {"low": 4675}}, {"rc": "FAIL"}, True, True),
        # r2 (PROFILE r2 §3, §3.2, §5): release before Sr / STOP, Receive Byte, no-PEC variants, write after Sr
        ("rel-release-300", WB, {"chip_delay": 300}, {c: "PASS" for c in sj.COLS}, True, True),
        ("rel-rbnp-nack+300", RBNP, {"after_last_pull": (0, 1, 300, 25)}, {"bits": "FAIL", "rc": "PASS"}, True, True),
        ("rel-rcvnp-at-fall", RCVNP, {"after_last_pull": (0, 0, 0, 25)}, {"bits": "FAIL"}, True, True),
        ("rel-rcvnp-at-rise", RCVNP, {"after_last_pull": (0, 0, 5275, 25)}, {"bits": "FAIL"}, True, True),
        ("rel-own-nack", "K P wb:2B:21:5A wb:2A:21:5A", {"after_last_pull": (0, 0, 1000, 25)}, {"bits": "FAIL"},
         True, True),
        ("rel-before-sr", "K P rb:2A:23=C3", {"after_last_pull": (0, 0, 2000, 25)}, {"bits": "FAIL"}, True, True),
        ("rcv-addr-nack", RCV, {"clock": {ACK0: {"flip": True}}}, {"bits": "FAIL", "seq": "FAIL", "rc": "PASS"},
         True, True),
        ("rcv-pec-0B", RCV, {"read_pec_xor": 0x01}, {"pec": "FAIL", "rc": "PASS"}, True, True),
        ("rcv-pec-8A", RCV, {"read_pec_xor": 0x80}, {"pec": "FAIL"}, True, True),
        ("wbnp-rx-bad", "K P wb:2A:21:5A:nopec", {"rx_words": [0x21, 0x5A, 0x8001]}, {"rx": "FAIL"}, True, True),
        ("wbnp-nack-last", "K P wb:2A:21:5A:nopec", {"clock": {(0, 0, 2, 8): {"flip": True}}},
         {"bits": "FAIL", "seq": "FAIL"}, True, True),
        ("rwnp-data-bit", "K P rw:2A:A4=78,56:nopec", {"clock": {(0, 1, 2, 3): {"flip": True}}},
         {"bits": "FAIL", "seq": "FAIL"}, True, True),
        ("srw-nack", SRW, {"clock": {(0, 1, 0, 8): {"flip": True}}}, {"bits": "FAIL", "seq": "FAIL", "rc": "PASS"},
         True, True),
        ("srw-rx-free", SRW, {"rx_words": [0x21, 0x8000, 0x21, 0x5A, 0x8000]}, {c: "PASS" for c in sj.COLS},
         True, True),
        ("srw-rx-bad", SRW, {"rx_words": [0x21, 0x5A, 0x8001]}, {"rx": "FAIL"}, True, True),
    ]
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-sigrok", action="store_true", help="local dry run: the synthetic rows stand in for sigrok")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    ok = wrong = 0
    for name, line, knobs, want, annot, use_sigrok in cases():
        row = sp.parse_row(line)
        s = sy.synth(row, knobs)
        msgs = []
        try:
            if use_sigrok and not a.no_sigrok:
                jp = os.path.join(a.out, f"{name}.vcd")
                with open(jp, "w") as f:
                    f.write(sj.judge_vcd_text(sb.view(s["pw"])))
                srows = sj.sigrok_parse(sj.sigrok_texts(jp))
                with open(os.path.join(a.out, f"{name}.tsv"), "w") as f:
                    f.write(sj.tsv(srows))
            else:
                srows = s["rows"]
            an = "-"
            if annot:
                got = [t for t, _ in sj.tokens(srows)[0]]
                exp = [t for t, _ in sj.tokens(s["rows"])[0]]
                an = "ok" if got == exp and not sj.tokens(srows)[1] else "wrong"
                if an == "wrong":
                    msgs.append(f"sigrok {' '.join(got)} | synthetic {' '.join(exp)}")
            cols, info = sj.judge(s["pw"], row, s["result"], s["plan"], srows)
            got_c = {c: cols[c][0] for c in want}
            good = got_c == want and an != "wrong"
            for c in want:
                if cols[c][0] != want[c] or cols[c][1]:
                    msgs.append(f"{c}: {cols[c][1][:2]}")
        except Exception as e:  # noqa: BLE001 - a case that cannot run is wrong
            good, got_c, an = False, {}, "-"
            msgs.append(f"{type(e).__name__}: {e}")
        if good:
            ok += 1
        else:
            wrong += 1
        print(f"SMBCAL case={name} want={want} got={got_c} annot={an} {'ok' if good else 'wrong'}"
              + (f" :: {' || '.join(msgs)[:600]}" if msgs else ""), flush=True)
    print(f"SMBCAL SUMMARY ok={ok} wrong={wrong}")
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
