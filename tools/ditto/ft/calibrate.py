#!/usr/bin/env python3
"""Calibration of freeze-test (docs/specs/tape.md 13.6) with a seed that the author does not choose.

  python3 -I tools/ditto/ft/calibrate.py --seed S --tape TAPE.words --registry REG --ft FT_CLI_EXE --out DIR
          [--work DIR_IN_THE_DUNE_WORKSPACE]
Run it from the root of a prepared tree (design ID written, the tool built), inside the HDL image.

S is the 32-byte seed of design v1 6.2 as 64 hex digits (tools/drand/drand_seed.py prints it as "S="). The random
byte stream is SHA-256(S || i), i a 4-byte big-endian counter from 0 (isa.md 8.16.2 item 6). The first 4 stream
bytes, read as a big-endian number, modulo N give the checkpoint (numbered from 0 in tape order, the forced one
included; N = the number of checkpoints of the tape), the next byte modulo 32 gives the bit k of its MISR field.

Steps (tape.md 13.6 "Calibration"):
  vector   the stream function reproduces the test vector of isa.md 8.16.2 item 6
  draw     checkpoint j and bit k from S; N from the independent decoder test/rec/tapedec.py
  green    freeze-test writes a test from the original tape, and "dune runtest" on it is green
  copy     a copy of the tape with MISR[k] of checkpoint j inverted (tape.md 5.6: MISR[31:16] is word 1 of the
           record, MISR[15:0] word 2); decoded again, it differs from the original in that bit only
  refused  freeze-test refuses the copy and writes no test
  red      the test generated from the original, with the copy's words substituted for the original's, is red, and
           its output is the comparison of checkpoint j alone, tape MISR and replay MISR differing in bit k alone
Lines "FTCAL ok|RED <step> <detail>", last "FTCAL SUMMARY seed=S N=N checkpoint=j bit=k ... verdict=PASS|RED";
exit 0 iff PASS. The generated tests are written under --work (inside the dune workspace, removed at the end) and
kept as *.txt under --out.
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, "test/rec")
import tapedec  # noqa: E402

VECTOR_S = "6734935963eb111f83dda48fcda1e8b1808085e591b8cd7f50a9f9f7b55552dc"   # isa.md 8.16.2 item 6
VECTOR_STREAM8 = "024beade01d7bf98"
W_BEGIN, W_END = "(* FT-WORDS-BEGIN *)", "(* FT-WORDS-END *)"
CMP_RE = re.compile(r"checkpoint (\d+) \((scheduled|forced), cycle (\d+), tape word (\d+)\): "
                    r"tape MISR 0x([0-9A-F]{8}), replay MISR 0x([0-9A-F]{8})")


def stream(s, n):
    out, i = bytearray(), 0
    while len(out) < n:
        out += hashlib.sha256(s + i.to_bytes(4, "big")).digest()
        i += 1
    return bytes(out[:n])


def draw(seed_hex, n_cp):
    st = stream(bytes.fromhex(seed_hex), 5)
    return int.from_bytes(st[:4], "big") % n_cp, st[4] % 32, st


def read_words(path):
    return [int(x, 16) for x in open(path).read().split()]


def write_words(path, words):
    with open(path, "w") as f:
        f.write("".join("%04X\n" % w for w in words))


def checkpoints(words):
    """[(cycle, word index of the record, MISR, 'scheduled'|'forced')] in tape order, by the independent decoder"""
    tapes = tapedec.decode(list(words))
    if len(tapes) != 1 or tapes[0].kind != "STREAM" or tapes[0].e is None:
        raise ValueError("not one closed STREAM tape")
    t = tapes[0]
    widx = [i for i, _c, nm in t.recs if nm == "CHECKPOINT"]
    cps = [(c, wi, misr, "scheduled") for (c, _pt, _pn, _seq, misr), wi in zip(t.cps, widx)]
    if len(widx) != len(t.cps):
        raise ValueError("checkpoint records and checkpoints disagree")
    f = [i for i, _c, nm in t.recs if nm == "FORCED_CP"]
    if t.forced is not None and len(f) == 1:
        cps.append((t.e, f[0], t.forced, "forced"))
    return cps


def flip_cp_bit(words, j, k):
    """a copy of the words with MISR[k] of checkpoint j inverted"""
    _c, wi, _m, _kind = checkpoints(words)[j]
    w = list(words)
    w[wi + (1 if k >= 16 else 2)] ^= 1 << (k % 16)
    return w


def words_block(words):
    return "\n".join("     " + " ".join("0x%04X;" % w for w in words[i:i + 12]) for i in range(0, len(words), 12))


def embedded_words(ml_text):
    a, b = ml_text.index(W_BEGIN) + len(W_BEGIN), ml_text.index(W_END)
    return [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{4});", ml_text[a:b])]


def derive(src_dir, src_name, dst_dir, dst_name, edit):
    """a copy of the generated test src_dir (library ft_<src_name>) as library ft_<dst_name>, its .ml through edit()"""
    os.makedirs(dst_dir)
    d = open(os.path.join(src_dir, "dune")).read()
    m = open(os.path.join(src_dir, "ft_%s.ml" % src_name)).read()
    assert d.count("ft_" + src_name) == 1
    open(os.path.join(dst_dir, "dune"), "w").write(d.replace("ft_" + src_name, "ft_" + dst_name))
    m2 = edit(m)
    assert m2 != m, "the edit changed nothing"
    open(os.path.join(dst_dir, "ft_%s.ml" % dst_name), "w").write(m2)


def substitute_words(ml_text, words):
    a, b = ml_text.index(W_BEGIN) + len(W_BEGIN), ml_text.index(W_END)
    return ml_text[:a] + "\n" + words_block(words) + "\n     " + ml_text[b:]


def run(cmd, timeout=1200):
    env = dict(os.environ, DUNE_CACHE="disabled")
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    return p.returncode, p.stdout + p.stderr


def dune_runtest(d):
    return run(["dune", "runtest", "--force", d])


def keep(gen_dir, out_dir, tag):
    """the generated files as *.txt (a file named dune under the workspace would be read by dune)"""
    for f in sorted(os.listdir(gen_dir)):
        shutil.copyfile(os.path.join(gen_dir, f), os.path.join(out_dir, "%s-%s.txt" % (tag, f)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", required=True)
    ap.add_argument("--tape", required=True)
    ap.add_argument("--registry", required=True)
    ap.add_argument("--ft", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default="ftcal-work")
    a = ap.parse_args()
    if not re.fullmatch(r"[0-9a-f]{64}", a.seed):
        print("FTCAL RED seed: S is 64 lowercase hex digits")
        return 2
    if os.path.exists(a.work):
        print("FTCAL RED work: %s exists" % a.work)
        return 2
    os.makedirs(a.out, exist_ok=True)
    os.makedirs(a.work)
    st = {}

    def step(ok, name, detail):
        st[name] = bool(ok)
        print("FTCAL %s %s %s" % ("ok" if ok else "RED", name, detail), flush=True)
        return ok

    j = k = n_cp = -1
    try:
        got = stream(bytes.fromhex(VECTOR_S), 8).hex()
        step(got == VECTOR_STREAM8, "vector", "stream of the isa.md 8.16.2 test vector starts %s (specified %s)"
             % (got, VECTOR_STREAM8))
        words = read_words(a.tape)
        cps = checkpoints(words)
        n_cp = len(cps)
        j, k, sb = draw(a.seed, n_cp)
        cyc, wi, misr, kind = cps[j]
        step(True, "draw", "stream5=%s: %d mod %d = checkpoint %d (%s, cycle %d, tape word %d, MISR 0x%08X); %d mod 32 = bit %d"
             % (sb.hex(), int.from_bytes(sb[:4], "big"), n_cp, j, kind, cyc, wi, misr, sb[4], k))

        orig = os.path.join(a.work, "orig")
        rc, out = run([a.ft, "freeze-test", a.tape, "--registry", a.registry, "--name", "cal_orig", "--out", orig])
        wrote = [l for l in out.split("\n") if l.startswith("FREEZE-TEST WROTE")]
        ml = os.path.join(orig, "ft_cal_orig.ml")
        canon = "[%%expect {| all %d checkpoints match |}]" % n_cp
        gen_ok = rc == 0 and len(wrote) == 1 and os.path.exists(ml) and open(ml).read().count(canon) == 1 \
            and embedded_words(open(ml).read()) == words
        if gen_ok:
            keep(orig, a.out, "orig")
            rrc, rout = dune_runtest(orig)
            open(os.path.join(a.out, "runtest-orig.txt"), "w").write(rout)
            step(rrc == 0, "green", "generated from the original (%s); dune runtest rc=%d"
                 % (wrote[0][:160], rrc))
        else:
            step(False, "green", "freeze-test on the original: rc=%d %s" % (rc, out.strip().split("\n")[-1][:200]))

        bad_words = flip_cp_bit(words, j, k)
        diff = [i for i in range(len(words)) if words[i] != bad_words[i]]
        cps2 = checkpoints(bad_words)
        only = len(cps2) == n_cp and all((cps2[i][2] ^ cps[i][2]) == ((1 << k) if i == j else 0) for i in range(n_cp))
        copy = os.path.join(a.out, "copy.words")
        write_words(copy, bad_words)
        step(len(diff) == 1 and only, "copy", "%s: word %d 0x%04X -> 0x%04X; decoded again, checkpoint %d MISR 0x%08X -> 0x%08X, nothing else"
             % (copy, diff[0], words[diff[0]], bad_words[diff[0]], j, cps[j][2], cps2[j][2]))

        cdir = os.path.join(a.work, "copy")
        rc, out = run([a.ft, "freeze-test", copy, "--registry", a.registry, "--name", "cal_copy", "--out", cdir])
        open(os.path.join(a.out, "freeze-test-copy.txt"), "w").write(out)
        ref = [l for l in out.split("\n") if l.startswith("FREEZE-TEST REFUSED")]
        step(rc == 1 and len(ref) == 1 and not os.path.exists(cdir), "refused",
             "rc=%d, test written: %s; %s" % (rc, "yes" if os.path.exists(cdir) else "no", (ref or ["(no REFUSED line)"])[0][:200]))

        if gen_ok:
            sub = os.path.join(a.work, "subst")
            derive(orig, "cal_orig", sub, "cal_subst", lambda m: substitute_words(m, bad_words))
            keep(sub, a.out, "subst")
            rrc, rout = dune_runtest(sub)
            open(os.path.join(a.out, "runtest-subst.txt"), "w").write(rout)
            cm = [m for m in CMP_RE.finditer(rout)]
            one = len({m.group(0) for m in cm}) == 1
            ok = rrc != 0 and one and int(cm[0].group(1)) == j and int(cm[0].group(3)) == cyc \
                and int(cm[0].group(5), 16) == cps2[j][2] and int(cm[0].group(6), 16) == cps[j][2] \
                and (int(cm[0].group(5), 16) ^ int(cm[0].group(6), 16)) == 1 << k
            step(ok, "red", "the original's test with the copy's words: dune runtest rc=%d; %s"
                 % (rrc, cm[0].group(0) if cm else "no checkpoint comparison in its output"))
        else:
            step(False, "red", "no generated test to substitute into")
    finally:
        shutil.rmtree(a.work)
    names = ["vector", "draw", "green", "copy", "refused", "red"]
    v = "PASS" if all(st.get(n) for n in names) else "RED"
    print("FTCAL SUMMARY seed=%s N=%d checkpoint=%d bit=%d %s verdict=%s"
          % (a.seed, n_cp, j, k, " ".join("%s=%s" % (n, "ok" if st.get(n) else "RED") for n in names), v))
    return 0 if v == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
