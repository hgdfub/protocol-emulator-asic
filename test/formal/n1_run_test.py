#!/usr/bin/env python3
"""Offline test of n1_run.py's view builder (W7-F6 round 2, role 壬; README section 15). No yosys, no SBY: it calls
n1_run.build_n1_view for chosen jobs into a temporary directory (stand-in files are empty dummies: the builder only
copies them) and checks the generated text. Run on this host only as
  tools/hostguard/hostguard.sh python3 -I test/formal/n1_run_test.py
Cases:
  UNCHANGED  the default jobs' generated ftop.v and fdrv.v keep the sha256 of the recorded runs (w7f6-r4a, -r6, -r11,
             -r16, -r18): the round-2 options change no existing view
  CUT        drv = 134 (integer): the driver keeps the script 134 cycles after the start, then every pin is free:
             fdrv's on = t < N + 134, the VIEW line says driver_stop = N + 134
  RSTONLY    drv = 134 with rst_only: fdrv keeps the full window (N + 4000); only rst_n is free from N + 134 on
  GUARD      drv = 0, 4000, -1, "134", 1.5, and rst_only with drv True or False: each refused (ValueError "N1DRV")
  S1PIN      (W7-N1PIN, guard G11; finding F2 of docs/plans/w7-n1g/README.md) the SRAM stand-in files an N1 job builds
             with are pinned: VALUES the runner's pins are the receipt values (sram_substitute.v at the pin 4d5de8f5;
             standin_prog_good.v, standin_rec_good.v as judged by the M1 receipt, runs w7m1c, w7m1d); TREE this tree's
             test/formal/views/sram_substitute.v has its pin; refused before any proof (ValueError "N1S1PIN" naming
             the file, its sha256 and the pinned sha256): an edited sram_substitute.v (G10-B3: one line added), its two
             macro module names exchanged (M-A1), an edited standin_prog_good.v, an edited standin_rec_good.v, the two
             stand-ins exchanged; GOOD the unchanged files still build, with a "VIEW N1 S1PIN" line naming the three
             pinned values
usage: n1_run_test.py [--standins DIR]
  DIR = the stand-ins gen.exe writes (DIR/m1/standin_prog_good.v ...; run_formal.py's --standins). Without it the
  stand-ins are two distinct dummy files (the builder only copies them) and, for the duration of the test, the runner's
  pins of those two files are set to the dummies' sha256 (VALUES still checks the runner's real pins); with it the
  real files and the runner's own pins are used, unchanged.
Prints one line per case and "N1RUNTEST SUMMARY ok=N bad=M"; exit 0 iff M = 0.
"""
import argparse
import hashlib
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import n1_run as N  # noqa: E402
import jobs_w7f6 as F6  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RECORDED = {  # job: (ftop.v sha256, fdrv.v sha256) as printed by the record runs named
    "n1tx_bmc3_628": ("80bfc66296a96d574936369f4856e08607144d0e2210d1ac917d35ad3ab31648",
                      "0d490fb9457e94bd18c67ff3e679e27711c4e78def39c520dcd15c365a68d1a7"),  # w7f6-r4a
    "n1tx_audit_free_bmc3": ("80bfc66296a96d574936369f4856e08607144d0e2210d1ac917d35ad3ab31648",
                             "0d490fb9457e94bd18c67ff3e679e27711c4e78def39c520dcd15c365a68d1a7"),  # w7f6-r16
    "n1tx_audit_nodrv_bmc3": ("80bfc66296a96d574936369f4856e08607144d0e2210d1ac917d35ad3ab31648",
                              "718e2791f6e5b65a995f0f50fd7f5b3bf54d61789546105ccf1af48b3cd543cf"),  # w7f6-r11
    "n1rx_bmc_btor_305": ("f1820388d25515113887403ba11809698cb0996a84ebebcd6f7097e8dc2d09fb",
                          "a608aa1db5fa008276c39213c418720375dc89969c15f7cd65c35255892221c9"),  # w7f6-r6
    "n1rx_audit_nodrv": ("f1820388d25515113887403ba11809698cb0996a84ebebcd6f7097e8dc2d09fb",
                         "7dd85cffcb02ef678fe235c6907948dd41a51fe3f199860d61c1814eaa820304"),  # w7f6-r18
}


# W7-N1PIN (G11): the values the S1 files must have. sram_substitute.v: git blob at the pin 4d5de8f5 (unchanged
# since 3ac85d6aa); the two stand-ins: the M1 receipt (docs/plans/w7-m1/raw/runC.txt, runD.txt = runs w7m1c, w7m1d:
# "VIEW M1 prog (256x16): stand-in standin_prog_good.v sha256=ceb24c4e...", "VIEW M1 rec (512x16): stand-in
# standin_rec_good.v sha256=ab7b0c16..."), the same values every N1 record prints on its VIEW S1 line
RECEIPT = {"sram_substitute.v": "6c5448ef0e84024ed7f8186beb3bf881447a0d858c508483405565f843d62184",
           "standin_prog_good.v": "ceb24c4e12d2e1d71d4069ad2045348abe9d9a7de93f9cc281b9bc8b11362039",
           "standin_rec_good.v": "ab7b0c16369afda52b237b50406aefa5cddd4a888a051cb3085794192ff0da59"}
STANDINS = ("standin_prog_good.v", "standin_rec_good.v")
OPT = {"standins": None}  # --standins DIR (real gen.exe output), else dummies


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def make_standins(tmp, name="standins", edit=None):
    """A stand-in directory DIR/m1/: copies of the real files (--standins) or two distinct dummies; edit(f, text) may
    change a file's text (returns the new text)."""
    st = os.path.join(tmp, name)
    shutil.rmtree(st, ignore_errors=True)
    os.makedirs(os.path.join(st, "m1"))
    for f in STANDINS:
        if OPT["standins"]:
            text = open(os.path.join(OPT["standins"], "m1", f)).read()
        else:
            text = f"// dummy {f}\n"
        if edit:
            text = edit(f, text)
        open(os.path.join(st, "m1", f), "w").write(text)
    return st


def build(j, tmp, st=None):
    if st is None:
        st = make_standins(tmp)
    d = os.path.join(tmp, "v_" + j["name"])
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    a = argparse.Namespace(root=ROOT, chip=N.R.CHIP_FILE)
    files, script, vlines = N.build_n1_view(j, a, st, d)
    return d, script, vlines


def jobnamed(name):
    return next(j for j in N.J.JOBS if j["name"] == name)


def start_n(vlines):
    m = next(re.search(r" N=(\d+) driver_stop=(\d+)", v) for v in vlines if v.startswith("VIEW N1 dir="))
    return int(m.group(1)), int(m.group(2))


def s1pin_cases(tmp, pin, got_pins):
    """W7-N1PIN (G11) cases; pin = the sha256 each S1 file must have in this test run; got_pins = the runner's own
    pins as read before the test set any (None: the runner has none)."""
    res = []
    real_here = N.R.HERE
    sub_real = os.path.join(real_here, "views", "sram_substitute.v")
    res.append(("S1PIN VALUES runner pins = receipt", got_pins == RECEIPT,
                f"runner S1PIN {'missing' if got_pins is None else {k: v[:8] for k, v in got_pins.items()}}"
                f" (want {({k: v[:8] for k, v in RECEIPT.items()})})"))
    res.append(("S1PIN TREE views/sram_substitute.v", sha(sub_real) == RECEIPT["sram_substitute.v"],
                f"sha256 {sha(sub_real)[:16]} (pin {RECEIPT['sram_substitute.v'][:16]})"))
    sub_text = open(sub_real).read()
    P, Q = "RM_IHPSG13_1P_256x16_c2_bm_bist", "RM_IHPSG13_1P_512x16_c2_bm_bist"

    def swap_names(t):  # M-A1: the two macro module names exchanged in sram_substitute.v
        t = re.sub(r"^module " + P + r"\b", "module N1PIN_TMP_P", t, flags=re.M)
        t = re.sub(r"^module " + Q + r"\b", "module " + P, t, flags=re.M)
        return re.sub(r"^module N1PIN_TMP_P\b", "module " + Q, t, flags=re.M)

    def exchange(f, t):  # the two stand-in files exchanged (each holds the other's text)
        other = STANDINS[1 - STANDINS.index(f)]
        src = os.path.join(OPT["standins"], "m1", other) if OPT["standins"] else None
        return open(src).read() if src else f"// dummy {other}\n"

    def run_case(label, job, fname, sub=None, edit=None):
        """Build job with sram_substitute.v text sub (None: the tree's) and the stand-ins edited by edit; the job must
        be refused with ValueError N1S1PIN naming fname, its sha256 and the pinned sha256."""
        st = make_standins(tmp, "st_" + label.replace(" ", "_"), edit)
        if sub is not None:
            ft = os.path.join(tmp, "ftree_" + label.replace(" ", "_"))
            os.makedirs(os.path.join(ft, "views"), exist_ok=True)
            open(os.path.join(ft, "views", "sram_substitute.v"), "w").write(sub)
            got = sha(os.path.join(ft, "views", "sram_substitute.v"))
            N.R.HERE = ft
        else:
            got = sha(os.path.join(st, "m1", fname))
        if got == pin[fname]:
            return (f"S1PIN {label}", False, f"PLANT-FAILED: {fname} still has the pinned sha256")
        try:
            build(jobnamed(job), tmp, st)
            return (f"S1PIN {label}", False, f"accepted ({fname} sha256 {got[:16]}, pin {pin[fname][:16]})")
        except ValueError as e:
            s = str(e)
            ok = s.startswith("N1S1PIN") and fname in s and got in s and pin[fname] in s
            return (f"S1PIN {label}", ok, f"ValueError: {s[:220]}")
        except Exception as e:  # noqa: BLE001  any other error is not the guard
            return (f"S1PIN {label}", False, f"{type(e).__name__}: {str(e)[:160]}")
        finally:
            N.R.HERE = real_here

    res.append(run_case("sram_substitute.v line added (G10-B3)", "n1tx_bmc_s40", "sram_substitute.v",
                        sub=sub_text + "// n1pin\n"))
    res.append(run_case("sram_substitute.v module names exchanged (M-A1)", "n1rx_rom_s10", "sram_substitute.v",
                        sub=swap_names(sub_text)))
    res.append(run_case("standin_prog_good.v line added", "n1rx_bmc_s40", "standin_prog_good.v",
                        edit=lambda f, t: t + "// n1pin\n" if f == "standin_prog_good.v" else t))
    res.append(run_case("standin_rec_good.v line added", "n1tx_bmc_s40", "standin_rec_good.v",
                        edit=lambda f, t: t + "// n1pin\n" if f == "standin_rec_good.v" else t))
    res.append(run_case("stand-in files exchanged", "n1rx_shrink_s10", "standin_prog_good.v", edit=exchange))
    # GOOD: the unchanged files build; the VIEW line names the three pinned values
    try:
        _, _, vl = build(jobnamed("n1tx_bmc_s40"), tmp)
        line = next((v for v in vl if v.startswith("VIEW N1 S1PIN")), "")
        ok = bool(line) and all(f"{f} sha256={pin[f]}" in line for f in pin)
        res.append(("S1PIN GOOD unchanged files build", ok, line[:300] or "built, but no VIEW N1 S1PIN line"))
    except Exception as e:  # noqa: BLE001
        res.append(("S1PIN GOOD unchanged files build", False, f"{type(e).__name__}: {str(e)[:200]}"))
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(prog="n1_run_test.py")
    ap.add_argument("--standins")
    OPT["standins"] = ap.parse_args(argv).standins
    if OPT["standins"]:
        OPT["standins"] = os.path.abspath(OPT["standins"])
    # the pins in effect: the receipt's, or (dummy stand-ins) the dummies' sha256 for the two stand-ins
    pin = dict(RECEIPT)
    if not OPT["standins"]:
        for f in STANDINS:
            pin[f] = hashlib.sha256(f"// dummy {f}\n".encode()).hexdigest()
    rp = getattr(N, "S1PIN", None)
    real_pins = dict(rp) if isinstance(rp, dict) else None
    res = []
    tmp = tempfile.mkdtemp(prefix="n1rt_")
    try:
        if real_pins is not None and not OPT["standins"]:
            rp.update({f: pin[f] for f in STANDINS})  # dummies: the runner's two stand-in pins set for this test only
        for name, (h_top, h_drv) in RECORDED.items():
            d, _, _ = build(jobnamed(name), tmp)
            got = (sha(os.path.join(d, "ftop.v")), sha(os.path.join(d, "fdrv.v")))
            res.append((f"UNCHANGED {name}", got == (h_top, h_drv),
                        f"ftop {got[0][:8]} (want {h_top[:8]}) fdrv {got[1][:8]} (want {h_drv[:8]})"))
        # CUT: the driver window cut after 134 cycles (every pin free from N + 134)
        try:
            d, _, vl = build(jobnamed("n1rx_audit_nodrv134"), tmp)
            n, stop = start_n(vl)
            fd = open(os.path.join(d, "fdrv.v")).read()
            ft = open(os.path.join(d, "ftop.v")).read()
            ok = stop == n + 134 and f"assign on = t < 16'd{n + 134};" in fd and "ht <" not in ft.split("protoemu_chip chip")[1].split(";")[0]
            res.append(("CUT n1rx_audit_nodrv134", ok, f"N={n} driver_stop={stop} (want {n + 134})"))
        except (StopIteration, ValueError, KeyError) as e:
            res.append(("CUT n1rx_audit_nodrv134", False, f"{type(e).__name__}: {e}"))
        # RSTONLY: the full window for every pin but rst_n, which is free from N + 134
        try:
            d, _, vl = build(jobnamed("n1rx_audit_rst134"), tmp)
            n, stop = start_n(vl)
            fd = open(os.path.join(d, "fdrv.v")).read()
            ft = open(os.path.join(d, "ftop.v")).read()
            inst = ft.split("protoemu_chip chip")[1].split(";")[0]
            ok = (stop == n + N.STOP_AFTER and f"assign on = t < 16'd{n + N.STOP_AFTER};" in fd
                  and f".rst_n((on && ht < 16'd{n + 134}) ? d_rst_n : rst_n_f)" in inst
                  and ".ui_in(ui_eff)" in inst and any("rst_n free from step 134" in v for v in vl))
            res.append(("RSTONLY n1rx_audit_rst134", ok, f"N={n} driver_stop={stop} rst_n expr in ftop: "
                        f"{re.search(r'[.]rst_n[(][^;]*?rst_n_f[)]', inst).group(0) if 'rst_n_f' in inst else '?'}"))
        except (StopIteration, ValueError, KeyError, AttributeError) as e:
            res.append(("RSTONLY n1rx_audit_rst134", False, f"{type(e).__name__}: {e}"))
        # GUARD: bad drv values and rst_only without an integer drv are refused
        bad = [dict(drv=0), dict(drv=N.STOP_AFTER), dict(drv=-1), dict(drv="134"), dict(drv=1.5),
               dict(drv=True, rst_only=True), dict(drv=False, rst_only=True)]
        for k, kw in enumerate(bad):
            j = F6.n1(f"n1_guard_{k}", "bmc", 4, "pass", F6.RX)
            j["n1"].update(kw)
            try:
                build(j, tmp)
                res.append((f"GUARD {kw}", False, "accepted"))
            except ValueError as e:
                res.append((f"GUARD {kw}", str(e).startswith("N1DRV"), f"ValueError: {str(e)[:100]}"))
            except Exception as e:  # noqa: BLE001  any other error is not the guard
                res.append((f"GUARD {kw}", False, f"{type(e).__name__}: {str(e)[:100]}"))
        res += s1pin_cases(tmp, pin, real_pins)
    finally:
        if real_pins is not None:
            rp.clear()
            rp.update(real_pins)
        shutil.rmtree(tmp, ignore_errors=True)
    for name, ok, why in res:
        print(f"N1RUNTEST {'OK ' if ok else 'BAD'} {name}: {why}")
    nb = sum(not ok for _, ok, _ in res)
    print(f"N1RUNTEST SUMMARY ok={len(res) - nb} bad={nb}")
    return 1 if nb else 0


if __name__ == "__main__":
    sys.exit(main())
