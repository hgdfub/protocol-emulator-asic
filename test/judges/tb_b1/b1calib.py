#!/usr/bin/env python3
"""Synthetic calibration of the tier-B judge-b1 in the image (sigrok-cli 0.7.2, libsigrokdecode 0.5.3; PROFILE.md 1.6
step cal). For every case: b1synth builds a run, the spec check (spicheck, i2scheck, dmxcheck) must be red or green
as the case says, and in the sigrok cases the decoder on the case's VCD must give the expected payload (good file)
or a different payload (one bit or one edge wrong), with the judge's sigrok verdict red or green as said.
One line per case "B1CAL case=NAME spec=green|red sig=green|red|- payload=same|differs|- as_wanted=yes|NO", then
"B1CAL SUMMARY cases=N ok=M wrong=K"; exit 1 if any case is not as wanted.
usage: b1calib.py --out DIR"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
import b1prof as P  # noqa: E402
import b1rows  # noqa: E402
import b1sigrok  # noqa: E402
import b1synth as Y  # noqa: E402
import dmxcheck  # noqa: E402
import i2scheck  # noqa: E402
import spicheck  # noqa: E402

ROWS = b1rows.load(os.path.join(REPO, "docs", "plans", "w11", "judge-b1", "lists", "rows.json"))
S = 600_000


def spi_case(rid, **kw):
    row = ROWS[rid]
    lines, view, end = Y.spi(row, S, **kw)
    return row, spicheck.check(lines, row, end)["findings"], view, end


def i2s_case(rid, row=None, **kw):
    row = row or ROWS[rid]
    lines, view, end = Y.i2s(row, **kw)
    return row, i2scheck.check(lines, row, end)["findings"], view, end


def dmx_case(rid, **kw):
    row = ROWS[rid]
    lines, view, end = Y.dmx(row, **kw)
    return row, dmxcheck.check(lines, row, end), view, end


def sig_spi(row, view, end, path):
    with open(path, "w") as f:
        f.write(Y.vcd_text(view, end))
    rs = b1sigrok.rows("spi", path, row["mode"])
    ex = b1rows.spi_expected(row, 8)
    exp = [b for t in ex["miso"] for b in t]
    got = [int(r[4], 16) for r in rs if r[3] == "miso-data"]
    return b1sigrok.spi_judge(rs, [b for x in row["transfers"] for b in x["mosi"]], exp), got == exp, rs


def sig_i2s(row, view, end, path):
    with open(path, "w") as f:
        f.write(Y.vcd_text(view, end))
    rs = b1sigrok.rows("i2s", path)
    exp = i2scheck.expected(row)
    got = [v for _, v in b1sigrok.i2s_words(rs)]
    return b1sigrok.i2s_judge(rs, exp), got[:len(exp)] == exp, rs


def sig_dmx(row, chk, view, end, path):
    exp = b1rows.dmx_packets(row)
    f, same, allrs = [], True, []
    brk = chk["breaks_ns"]
    if len(brk) != len(exp):
        return [f"{len(brk)} BREAKs"], False, []
    for j in range(len(exp)):
        a, cut, ln = b1sigrok.dmx_cut(view["dmx"], brk, j, end, P.DMX_CUT_PRE)
        pth = f"{path[:-4]}-p{j}.vcd"
        with open(pth, "w") as fh:
            fh.write(Y.vcd_text(cut, ln))
        rs = b1sigrok.rows("dmx", pth)
        f += b1sigrok.dmx_judge(rs, exp[j])
        same = same and b1sigrok.dmx_values(rs) == exp[j]
        allrs += rs
    return f, same, allrs


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    ok = wrong = 0
    out = []
    m3 = ROWS["SPI-M3-01"]
    smp = b1rows.spi_master(m3, S)["transfers"][0]["bytes"][1]["samples"]
    shf = b1rows.spi_master(m3, S)["transfers"][0]["bytes"][1]["shifts"]
    i3 = ROWS["I2S-03"]
    r2 = dict(i3, fs_hz=50_000)                   # fixed 625 ns clock = 32 * 50 kHz
    # (name, builder, want spec red?, sigrok: None | "same" | "differs")
    cases = [
        ("spi-m0-good", lambda: spi_case("SPI-M0-01"), False, "same"),
        ("spi-m3-good", lambda: spi_case("SPI-M3-02"), False, "same"),
        ("spi-lim-m0-good", lambda: spi_case("SPI-LIM-M0", tv=125, toff=150), False, "same"),
        ("spi-lim-m3-good", lambda: spi_case("SPI-LIM-M3", tv=100), False, "same"),
        ("spi-under-good", lambda: spi_case("SPI-UNDER"), False, "same"),
        ("spi-bit-wrong", lambda: spi_case("SPI-M3-01", flip=(0, 13)), True, "differs"),
        ("spi-edge-missing", lambda: spi_case("SPI-M3-01", drop=(0, 20)), True, "differs"),
        ("spi-m0-bit-wrong", lambda: spi_case("SPI-M0-02", flip=(1, 1)), True, "differs"),
        ("spi-setup-25", lambda: spi_case("SPI-M3-01", move={(0, 11): smp[2] - 25}), False, None),
        ("spi-setup-24", lambda: spi_case("SPI-M3-01", move={(0, 11): smp[2] - 24}), True, None),
        ("spi-hold-at-shift", lambda: spi_case("SPI-M3-01", move={(0, 11): shf[2]}), False, None),
        ("spi-hold-before-shift", lambda: spi_case("SPI-M3-01", move={(0, 12): shf[3] - 1}), True, None),
        ("spi-oe-on-25", lambda: spi_case("SPI-M0-01", oe_on=1475), False, None),
        ("spi-oe-on-24", lambda: spi_case("SPI-M0-01", oe_on=1476), True, None),
        ("spi-oe-off-H", lambda: spi_case("SPI-M0-01", toff=500), False, None),
        ("spi-oe-off-H+1", lambda: spi_case("SPI-M0-01", toff=501), True, None),
        ("spi-silent", lambda: spi_case("SPI-M3-01", silent=True), True, "differs"),
        ("i2s-good", lambda: i2s_case("I2S-01"), False, "same"),
        ("i2s-good-44k1", lambda: i2s_case("I2S-04"), False, "same"),
        ("i2s-good-limit", lambda: i2s_case("I2S-LIMIT"), False, "same"),
        ("i2s-good-under", lambda: i2s_case("I2S-UNDER"), False, "same"),
        ("i2s-bit-wrong", lambda: i2s_case("I2S-01", flip=5), True, "differs"),
        ("i2s-edge-missing", lambda: i2s_case("I2S-01", drop=40), True, "differs"),
        ("i2s-delay-0.8T", lambda: i2s_case(None, row=dict(i3, fs_hz=62_500), period=500, hi=250, tv=150), False,
         None),
        ("i2s-delay-0.85T", lambda: i2s_case(None, row=dict(i3, fs_hz=62_500), period=500, hi=250, tv=175), True,
         None),
        ("i2s-high-0.36T", lambda: i2s_case(None, row=r2, period=625, hi=225, tv=250), False, None),
        ("i2s-high-0.32T", lambda: i2s_case(None, row=r2, period=625, hi=200, tv=250), True, None),
        ("i2s-low-0.32T", lambda: i2s_case(None, row=r2, period=625, hi=425, tv=25), True, None),
        ("i2s-rate+0.08%", lambda: i2s_case("I2S-03", rate=1.0008), False, None),
        ("i2s-rate+0.3%", lambda: i2s_case("I2S-03", rate=1.003), True, None),
        ("i2s-not-closed", lambda: i2s_case("I2S-03", tail=0, close=False), True, None),
        ("dmx-good", lambda: dmx_case("DMX-01"), False, "same"),
        ("dmx-good-2pk", lambda: dmx_case("DMX-02"), False, "same"),
        ("dmx-good-n1", lambda: dmx_case("DMX-03"), False, "same"),
        ("dmx-good-513", lambda: dmx_case("DMX-04"), False, "same"),
        ("dmx-good-pause", lambda: dmx_case("DMX-06", gaps={(0, 2): 250_000}), False, "same"),
        ("dmx-bit-wrong", lambda: dmx_case("DMX-01", flip=(0, 3)), True, "differs"),
        ("dmx-edge-shifted", lambda: dmx_case("DMX-01", shift=(0, 2, 3, 4000)), True, "differs"),
        ("dmx-break-92us", lambda: dmx_case("DMX-01", break_ns=92_000), False, None),
        ("dmx-break-91.975us", lambda: dmx_case("DMX-01", break_ns=91_975), True, None),
        ("dmx-mab-12us", lambda: dmx_case("DMX-01", mab=12_000), False, None),
        ("dmx-mab-11.975us", lambda: dmx_case("DMX-01", mab=11_975), True, None),
        ("dmx-tb-4.08", lambda: dmx_case("DMX-01", tb=4080), False, None),
        ("dmx-tb-4.10", lambda: dmx_case("DMX-01", tb=4100), True, None),
        ("dmx-tb-3.92", lambda: dmx_case("DMX-01", tb=3920), False, None),
        ("dmx-tb-3.90", lambda: dmx_case("DMX-01", tb=3900), True, None),
        ("dmx-one-stop-bit", lambda: dmx_case("DMX-01", stop=1), True, None),
        ("dmx-b2b-1204us", lambda: dmx_case("DMX-02", b2b=1_204_000), False, None),
        ("dmx-b2b-1203.975us", lambda: dmx_case("DMX-02", b2b=1_203_975), True, None),
    ]
    for name, fn, want_red, sig in cases:
        res = fn()
        row, f, view, end = res
        chk = None
        if row["proto"] == "dmx":
            chk, f = f, f["findings"]
        spec_red = bool(f)
        sres, same = "-", None
        if sig is not None:
            path = os.path.join(a.out, f"{name}.vcd")
            try:
                if row["proto"] == "spi":
                    sf, same, rs = sig_spi(row, view, end, path)
                elif row["proto"] == "i2s":
                    sf, same, rs = sig_i2s(row, view, end, path)
                else:
                    sf, same, rs = sig_dmx(row, chk, view, end, path)
                with open(os.path.join(a.out, f"{name}.tsv"), "w") as fh:
                    fh.write(b1sigrok.tsv(rs))
                sres = "red" if sf else "green"
            except Exception as e:  # noqa: BLE001 - a decoder failure is a wrong case
                sres, same, sf = "error", None, [f"{type(e).__name__}: {e}"]
        good = spec_red == want_red
        if sig == "same":
            good = good and sres == "green" and same is True
        elif sig == "differs":
            good = good and sres == "red" and same is False
        ok += good
        wrong += not good
        line = (f"B1CAL case={name} proto={row['proto']} spec={'red' if spec_red else 'green'} sig={sres} "
                f"payload={'-' if same is None else ('same' if same else 'differs')} "
                f"want_spec={'red' if want_red else 'green'} want_sig={sig or '-'} as_wanted={'yes' if good else 'NO'}"
                + (f" first={f[0][:160]}" if f else ""))
        print(line, flush=True)
        out.append({"case": name, "spec": f, "sig": sres, "same": same, "as_wanted": good})
    with open(os.path.join(a.out, "calib.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    print(f"B1CAL SUMMARY cases={ok + wrong} ok={ok} wrong={wrong}", flush=True)
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
