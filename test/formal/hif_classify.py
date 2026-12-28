#!/usr/bin/env python3
"""H2 register classification (W7-F3, role 壬; test/formal/props/h2.md "Classification", isa A.11 H2 isa:10796-10798).

Assigns every host_if flip-flop of the product Verilog (tt/src/protoemu_chip.v: every `reg ... u_host_if$<name>`) to one
of the three groups of isa A.3.1 (isa:10147-10158): F = frame state, P = pin-only (synchronizers and edge-detection
previous values), O = the other host_if registers. Goes red (exit 1) on a register it cannot assign and on a table entry
that names no register. Reading H2-R1: this runs on the RTL product Verilog of the pin, not on a synthesised final
netlist (none exists in this package). Round 7 (docs/plans/w7-f3/ROUND7.md item 1, blind case H-15): the default mode also
cross-checks props/hif_mon.svh's hm_oth (the O registers whose change is @H2-AFTER's and @H3-NOACT's hm_wr_prev) against
the O group: every member is a whole O register of the chip, no member twice, every O register is a member (round 7
left out the 9 OP-bus and strobe registers by reading B-R1; round 8, docs/plans/w7-f3/ROUND8.md, ruling W7-188, withdrew
B-R1: isa:10147-10156 gives the frame state as a closed list and every other host_if register is outside it, and
isa:10788-10795 forbids writing any of them from the CS_n fall to the release, so there is no exclusion), the declared
width [N:0] is the sum of the members' widths and equals hm_oth_q's;
the declaration is unconditional (not inside `ifdef) and the only assignment of hm_oth. Prints "CLASSIFY-OTH ..." lines and
"CLASSIFY-OTH SUMMARY ok|BAD ..."; a BAD makes the exit code 1.
W7-JGUARD (docs/plans/w7-jguard/DISPATCH.md item 2; ruling W7-180): the cross-check is a canonical
form, no longer a reading of what the svh does. From the classification it generates the exact text of the hm_oth
declaration (members = every O register of the chip, in TABLE order; width and width comment), the hm_oth_q
declaration, its update and the hm_wr_prev line; each must stand once in hif_mon.svh as whole lines, with no `
(directive), '/*' or line continuation in hif_mon.svh up to the last of them (so they are unconditional). What the
comparison tolerates (blocks(); W7-JFIX7 item 5, reading (c) of W7-JUDGE-E6 A63 made exact): an item must fill a run of 1
to 6 consecutive non-blank lines (nothing else on them, no blank line inside) whose text, with every run of white space
(spaces, tabs and the line breaks between those lines) replaced by one space and the white space at both ends removed,
equals the generated text exactly. So only the amount and kind of white space where the generated text has a space is
free (a line break included, within 6 lines); white space where it has none (`hm_oth ;` for `hm_oth;`, HC23), a
missing space, more than 6 lines (one member per line, HC13) or anything else on those lines is a difference: BAD.
In every props file (props/*, not *.md) the names hm_oth, hm_oth_q, hm_wr_prev (as substrings, so
\\hm_oth and selects included) may stand only on those lines and on the lines OTH_LISTED (the readers of hm_wr_prev:
@H2-AFTER, @H3-NOACT, hm_m_act, hm_m_act_eff; two comment lines), each of which must stand once in its file. Any other
line with one of the names (an assign to them or to a select of them included) is BAD. Members are reported split by
the Verilog rule that an escaped identifier ends at white space (diagnostics only; the verdict is the canonical text).
W7-JFIX5 (docs/plans/w7-jfix5/DISPATCH.md item 1; ruling W7-184): the canonical form was passed
again by an assign to hm_oth written through `define token pasting (blind cases Q12, Q13 of W7-JUDGE-E4). Now, before
every other check (default mode and --rdb), every file under props/ this script reads (every file but *.md) must be
listed in props/MANIFEST.sha256 with its sha256, and every non-.md file the manifest lists must be there
(props_freeze.py, shared with f4_pin.py; the manifest itself pinned by sha256): otherwise "CLASSIFY-FREEZE BAD <file>
..." and "CLASSIFY-FREEZE SUMMARY BAD", and the exit code is 1; the other checks still run and print their lines (the
canonical form stays as the second layer).
CHIP defaults to tt/src/protoemu_chip.v of the repository this script is in (not of the working directory); props/hif_mon.svh
is the one next to this script (the copy run_formal.py reads).

  hif_classify.py --help              this text
  hif_classify.py [CHIP]              the props freeze (CLASSIFY-FREEZE lines), then the classification and the hm_oth
                                      cross-check; prints CLASSIFY lines, "CLASSIFY SUMMARY ...", CLASSIFY-OTH lines and
                                      "CLASSIFY-OTH SUMMARY ..."
  hif_classify.py --selftest [CHIP]   red check: a copy with one added host_if register must be red, and a copy with
                                      one register removed must be red; each copy of hif_mon.svh with a wrong hm_oth
                                      (oth_mutants) must be red; the props freeze green on the tree and red on edited
                                      copies of props/; prints "CLASSIFY-SELFTEST SUMMARY ..."
  hif_classify.py --rdb [CHIP]        checks that hif_mon.svh's hm_rdbreq wire of the chip's pin (selected by the chip's
                                      sha256: d014f5f1 _16420 under F3_PIN_D014F5F1, 4d5de8f5 _7699 otherwise, round 5;
                                      cd8edb4b's entry withdrawn) is host_if's RDBOOT read request of that pin: the select
                                      of hif_addr[8:0] onto the record address and a term of rec_ren; and that
                                      props/hif_mon.svh binds that wire for that pin (round 5). An unknown pin is BAD;
                                      the props freeze runs first, as in the default mode
Exit 0 iff the check is ok, 1 otherwise, 2 on a usage error (an unknown option or more than one CHIP).
"""
import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import props_freeze as PF  # noqa: E402  W7-JFIX5: the props content freeze (shared with f4_pin.py)

# name -> (group, the A.3.1 item it is)
TABLE = {
    # F: frame state (isa:10147-10152)
    "hif_bitc": ("F", "bit counter"),
    "hif_bytec": ("F", "byte counter"),
    "hif_par": ("F", "16-bit word assembly: byte phase"),
    "hif_sh": ("F", "MOSI shift register"),
    "hif_misosh": ("F", "MISO shift register (loaded with the captured status byte S at the fall)"),
    "hif_busyf": ("F", "refusal flags: BUSY sampled at the CS_n fall"),
    "hif_cmd": ("F", "command register"),
    "hif_ign": ("F", "IGNORE flag"),
    "hif_ref": ("F", "refusal flag"),
    "hif_addr": ("F", "header argument / address counters of WPROG, WCFG, READ, RDBOOT"),
    "hif_past": ("F", "RDBOOT address counter: passed the end of the range"),
    "hif_hi": ("F", "16-bit word assembly register / header argument"),
    "hif_hold": ("F", "READ/RDBOOT holding register"),
    "hif_snap": ("F", "XFER count snapshot"),
    "hif_rxl": ("F", "XFER effective count / word counter (RX)"),
    "hif_txl": ("F", "XFER effective count / word counter (TX)"),
    # P: pin-only (isa:10152-10153)
    "hif_cs1_cpl": ("P", "CS_n synchronizer stage 1 (stored complemented)"),
    "hif_cs_s_cpl": ("P", "CS_n synchronizer stage 2 (stored complemented)"),
    "hif_cs_p_cpl": ("P", "CS_n edge-detection previous value (stored complemented)"),
    "hif_sck1": ("P", "SCK synchronizer stage 1"),
    "hif_sck_s": ("P", "SCK synchronizer stage 2"),
    "hif_sck_p": ("P", "SCK edge-detection previous value"),
    "hif_mosi1": ("P", "MOSI synchronizer stage 1"),
    "hif_mosi_s": ("P", "MOSI synchronizer stage 2"),
    "hif_mosi_p": ("P", "MOSI edge-detection previous value"),
    # O: other host_if registers (isa:10154-10158)
    "hif_pop_pend": ("O", "XFER pop commit"),
    "hif_pop_cnt": ("O", "XFER pop commit"),
    "hif_pop_core": ("O", "XFER pop commit"),
    "hif_err": ("O", "HIF_ERR"),
    "hif_crc_cpl": ("O", "HIF_CRC (stored complemented)"),
    "hif_rec_cfg0_cpl": ("O", "record control REC_CFG0 (stored complemented)"),
    "hif_rec_cfg1": ("O", "record control REC_CFG1"),
    "hif_o7_idx": ("O", "O7 self-test registers"),
    "hif_o7_out": ("O", "O7 self-test registers"),
    # O, the OP bus and strobe output registers (W6-T1, hw/README.md 23.2-23.4): watched by hm_oth like every O register
    # since round 8 (reading B-R1, which left them out, withdrawn by ruling W7-188); they also act when valid / high
    "hif_op_valid": ("O", "OP bus output register"),
    "hif_op_type": ("O", "OP bus output register"),
    "hif_op_addr": ("O", "OP bus output register"),
    "hif_op_data": ("O", "OP bus output register"),
    "hif_pop_now": ("O", "OP bus output register (pop)"),
    "hif_act_arm": ("O", "local-action strobe register"),
    "hif_act_mark": ("O", "local-action strobe register"),
    "hif_act_reccfg": ("O", "local-action strobe register"),
    "hif_act_recclose": ("O", "local-action strobe register"),
}
HERE = os.path.dirname(os.path.abspath(__file__))
CHIP = os.path.join(os.path.dirname(os.path.dirname(HERE)), "tt", "src", "protoemu_chip.v")  # repo/test/formal -> repo
# Round 8 (ROUND8.md item 2, ruling W7-188): no O register is left out of hm_oth (round 7's OTH_EXCLUDED, the 9 OP-bus
# and strobe registers of reading B-R1, is removed; the self-test cases "R8 ..." re-add it and must be red)


def regs(text):
    return sorted(set(re.findall(r"^\s*reg\s+(?:\[[^\]]*\]\s*)?u_host_if\$(\w+)\s*;", text, re.M)))


def classify(text, quiet=False):
    found = regs(text)
    bad = [n for n in found if n not in TABLE]
    gone = [n for n in TABLE if n not in found]
    if not quiet:
        for n in found:
            g, what = TABLE.get(n, ("?", "UNASSIGNED"))
            print(f"CLASSIFY {g} u_host_if${n}\t{what}")
        for n in gone:
            print(f"CLASSIFY BAD table entry u_host_if${n} names no register")
        for n in bad:
            print(f"CLASSIFY BAD u_host_if${n}: cannot assign")
        cnt = {g: sum(1 for n in found if TABLE.get(n, ("?",))[0] == g) for g in "FPO"}
        print(f"CLASSIFY SUMMARY regs={len(found)} F={cnt['F']} P={cnt['P']} O={cnt['O']} bad={len(bad) + len(gone)}")
    return not bad and not gone and bool(found)


def regwidths(text):
    """{name: width} of every `reg [h:l] u_host_if$<name>` (width 1 without a range)."""
    return {n: (abs(int(h) - int(lo)) + 1 if h else 1) for h, lo, n in
            re.findall(r"^\s*reg\s+(?:\[\s*(\d+)\s*:\s*(\d+)\s*\]\s*)?u_host_if\$(\w+)\s*;", text, re.M)}


# W7-JGUARD (docs/plans/w7-jguard/DISPATCH.md item 2; ruling W7-180): canonical form. The blind cases
# O-16, O-18, O-27, O-28 of W7-PINX round 2 (docs/plans/w7-pinx/README-r2.md) passed a check that read the svh for what
# it does (comments stripped, `ifdef depth counted, members split at commas). Now the text of the four hm_oth items is
# generated from the classification and must stand in hif_mon.svh byte for byte (whitespace normalised only), and the
# names hm_oth, hm_oth_q and hm_wr_prev may stand in a props file only on those lines and on the listed lines OTH_LISTED.
OTH_TOKENS = re.compile(r"hm_oth|hm_wr_prev")   # substring: hm_oth_q, \hm_oth and any longer name included
# (file, line, what): the other lines that may hold the names (the readers of hm_wr_prev and two comment lines)
OTH_LISTED = [
    ("hif_mon.svh", "// keep: in a job without H2/H3 nothing reads hm_oth_q, and prep would drop the O7 registers it "
                    "reads, so the runner's", "comment on hm_oth_q's (* keep *)"),
    ("hif_mon.svh", "hm_m_act <= hm_m_act || hm_act_now || (hm_prev_in && hm_wr_prev);",
     "frame monitor hm_m_act (reads hm_wr_prev)"),
    ("hif_mon.svh", "wire hm_m_act_eff = hm_m_act || (hm_prev_in && hm_wr_prev);", "hm_m_act_eff (reads hm_wr_prev)"),
    ("h2.svh", "// hm_ill), the action terms (hm_act_now: an OP issued or a local-action strobe; hm_wr_prev: a write in "
               "the previous", "comment"),
    ("h2.svh", "always @(*) if (h2_q) assert (!hm_wr_prev); // @H2-AFTER", "assertion @H2-AFTER (reads hm_wr_prev)"),
    ("h3.svh", "always @(*) if (h3_q) assert (!hm_wr_prev); // @H3-NOACT", "assertion @H3-NOACT (reads hm_wr_prev)"),
]


def norm(s):
    return " ".join(s.split())


def oth_canonical(text):
    """(members, width, [(what, normalised text)]) of the four hm_oth items for the chip `text`: the members are every O
    register of the chip, in TABLE order (round 8: no exclusion)."""
    width = regwidths(text)
    mem = [n for n, (g, _) in TABLE.items() if g == "O" and n in width]
    w = sum(width[n] for n in mem)
    return mem, w, [
        ("hm_oth declaration", f"wire [{w - 1}:0] hm_oth = {{" + " , ".join(f"\\u_host_if${n}" for n in mem)
         + f" }}; // {'+'.join(str(width[n]) for n in mem)} = {w} bits"),
        ("hm_oth_q declaration", f"(* keep *) reg [{w - 1}:0] hm_oth_q;"),
        ("hm_oth_q update", "always @(posedge clk) begin hm_oth_q <= hm_oth; hm_crc_q <= \\u_host_if$hif_crc_cpl ; end"),
        ("hm_wr_prev", "wire hm_wr_prev = hm_oth != hm_oth_q;")]


def blocks(lines, item):
    """[(first line index, number of lines)] of every run of 1-6 consecutive non-blank lines whose joined text,
    whitespace normalised, equals `item` (whole lines only)."""
    out = []
    for i in range(len(lines)):
        for k in range(1, 7):
            if i + k > len(lines) or not lines[i + k - 1].strip():
                break
            if norm(" ".join(lines[i:i + k])) == item:
                out.append((i, k))
                break
    return out


def member_names(body):
    """Members of a concatenation body by the Verilog rule that an escaped identifier runs to the next white space:
    [(name or None, text)], None when the member is not exactly one escaped name \\u_host_if$<name> (diagnostics)."""
    toks, out, cur = re.findall(r"\\\S+|,|[^\s,\\]+", body), [], []
    for t in toks + [","]:
        if t == ",":
            m = re.fullmatch(r"\\u_host_if\$(\w+)", cur[0]) if len(cur) == 1 else None
            out.append((m.group(1) if m else None, " ".join(cur)))
            cur = []
        else:
            cur.append(t)
    return out


def oth_check(text, svh, quiet=False, others=None):
    """Round 7 (H-15) and W7-JGUARD: hif_mon.svh's hm_oth items in canonical form for the chip `text`, and the names only
    on those and the OTH_LISTED lines in every props file (svh: hif_mon.svh's text; others: {file: text} of the other
    props files, default props_texts())."""
    files = dict(props_texts() if others is None else others, **{"hif_mon.svh": svh})
    width = regwidths(text)
    grp = {n: TABLE.get(n, ("?",))[0] for n in width}
    o = sorted(n for n in width if grp[n] == "O")
    mem, total, items = oth_canonical(text)
    why = []
    # diagnostics of the first declaration-like text (raw text, no comment model): which members differ
    m = re.search(r"wire\s*\[\s*(\d+)\s*:\s*0\s*\]\s*hm_oth\s*=\s*\{([^{}]*)\}", svh)
    members, declared = [], int(m.group(1)) + 1 if m else None
    for n, t in member_names(m.group(2)) if m else []:
        if n is None:
            why.append(f"hm_oth member {t!r} is not a whole u_host_if register (an escaped name ends at white space)")
        else:
            members.append(n)
    for n in sorted(set(members)):
        if members.count(n) > 1:
            why.append(f"hm_oth holds u_host_if${n} {members.count(n)} times")
        if grp.get(n) != "O":
            why.append(f"hm_oth holds u_host_if${n}, group {grp.get(n, 'none (no such register in the chip)')}, not O")
    for n in o:
        if n not in members:
            why.append(f"O register u_host_if${n} is not in hm_oth (round 8: every O register is watched; B-R1 withdrawn, "
                       f"W7-188)")
    # the canonical items (exactly once each, whole lines, in hif_mon.svh) and the listed lines (exactly once each)
    covered = {f: set() for f in files}
    last = -1
    for what, item in items:
        b = blocks(files["hif_mon.svh"].splitlines(), item)
        if len(b) != 1:
            why.append(f"canonical {what} found {len(b)} times in hif_mon.svh (need once, byte for byte up to white "
                       f"space): {item[:110]}")
        for i, k in b:
            covered["hif_mon.svh"].update(range(i, i + k))
            last = max(last, i + k - 1)
    for f, item, what in OTH_LISTED:
        b = blocks(files.get(f, "").splitlines(), item)
        if len(b) != 1:
            why.append(f"listed line ({what}) found {len(b)} times in {f} (need once): {item[:90]}")
        for i, k in b:
            covered[f].update(range(i, i + k))
    # the names on no other line of any props file (an assign to them or to a select of them included)
    tok = 0
    for f in sorted(files):
        for i, ln in enumerate(files[f].splitlines()):
            if OTH_TOKENS.search(ln):
                tok += 1
                if i not in covered[f]:
                    why.append(f"{f}:{i + 1}: hm_oth / hm_oth_q / hm_wr_prev outside the canonical and listed lines: "
                               f"{ln.strip()[:90]}")
    # the canonical items unconditional: hif_mon.svh up to their last line holds no directive, no block comment and
    # no line continuation (raw text)
    pre = files["hif_mon.svh"].splitlines()[:last + 1]
    for i, ln in enumerate(pre):
        if "`" in ln or "/*" in ln or ln.rstrip().endswith("\\"):
            why.append(f"hif_mon.svh:{i + 1}: a ` / '/*' / line continuation before the end of the canonical hm_oth "
                       f"items: {ln.strip()[:80]}")
    if not quiet:
        for n in members:
            print(f"CLASSIFY-OTH member u_host_if${n} group={grp.get(n, 'none')} width={width.get(n, 0)}")
        for what, item in items:
            print(f"CLASSIFY-OTH canonical {what}: {item}")
        for w in why:
            print(f"CLASSIFY-OTH BAD {w}")
        print(f"CLASSIFY-OTH SUMMARY {'BAD' if why else 'ok'} members={len(members)} width={total} declared={declared} "
              f"O={len(o)} name_lines={tok} bad={len(why)}")
    return not why


def check(text, svh, quiet=False, others=None):
    """The default mode's check of CHIP and props/hif_mon.svh (text of svh in svh): classification and hm_oth."""
    c = classify(text, quiet=quiet)
    o = oth_check(text, svh, quiet=quiet, others=others)
    return c and o


OTH_DECL_RE = re.compile(r"wire \[(\d+):0\] hm_oth = \{")


def decl_width(svh):
    """(index of the hm_oth declaration, its declared width) in hif_mon.svh (the mutants follow the width; round 8)."""
    m = OTH_DECL_RE.search(svh)
    return m.start(), int(m.group(1)) + 1


def oth_mutants(svh):
    """Round 7 (H-15): copies of hif_mon.svh with a wrong hm_oth; each must be red. Round 8: the widths follow the
    declared width W of the svh (round 7 wrote them for W = 53); the case that added the then excluded hif_op_valid now
    adds it a second time."""
    i, W = decl_width(svh)
    k = svh.index("};", i) + 2
    d = svh[i:k]
    top = f"[{W - 1}:0]"

    def wd(n):
        return f"[{n - 1}:0]"

    def sub(new):  # hm_oth_q follows the declared width, so a case is red for its own fault only
        w = re.match(r"wire \[(\d+):0\]", new)
        q = svh[k:].replace(f"reg {top} hm_oth_q;", f"reg [{w.group(1)}:0] hm_oth_q;", 1) if w else svh[k:]
        return svh[:i] + new + q
    err = " \\u_host_if$hif_err ,"
    return [
        ("no-hif_err", sub(d.replace(err, "", 1))),
        (f"no-hif_err-width{W - 5}", sub(d.replace(err, "", 1).replace(top, wd(W - 5), 1))),
        ("plus-op_valid-twice", sub(d.replace("{", "{\\u_host_if$hif_op_valid , ", 1).replace(top, wd(W + 1), 1))),
        ("plus-pin-only-sck_s", sub(d.replace("{", "{\\u_host_if$hif_sck_s , ", 1).replace(top, wd(W + 1), 1))),
        ("plus-frame-bitc", sub(d.replace("{", "{\\u_host_if$hif_bitc , ", 1).replace(top, wd(W + 3), 1))),
        ("hif_err-twice", sub(d.replace(err, err + err, 1).replace(top, wd(W + 5), 1))),
        (f"width{W + 1}", sub(d.replace(top, wd(W + 1), 1))),
        ("part-select-err", sub(d.replace(err, " \\u_host_if$hif_err [3:0],", 1).replace(top, wd(W - 1), 1))),
        (f"oth_q-width{W - 1}", svh.replace(f"reg {top} hm_oth_q;", f"reg {wd(W - 1)} hm_oth_q;", 1)),
        ("commented-out", sub("// " + d.replace("\n", "\n// "))),
        ("inside-ifdef", sub("`ifdef NEVER_W7F3R7\n" + d + "\n`endif")),
    ]


def freeze(quiet=False, props_dir=None, want=PF.MANIFEST_SHA256):
    """W7-JFIX5: every non-.md file under props/ (the files this script reads) listed in props/MANIFEST.sha256 with its
    sha256, every non-.md file listed present (props_freeze.tree_problems). Prints CLASSIFY-FREEZE lines unless quiet;
    returns ok."""
    d = props_dir or os.path.join(HERE, "props")
    probs = PF.tree_problems(d, want, md=False)
    if not quiet:
        for x in probs:
            print(f"CLASSIFY-FREEZE BAD {x}")
        print(f"CLASSIFY-FREEZE SUMMARY {'ok' if not probs else 'BAD'} files={len(PF.manifest(d, want)[0])} "
              f"bad={len(probs)} ({PF.WHY})")
    return not probs


def freeze_mutants(svh, others):
    """W7-JFIX5 item 1: (name, edit of a copy of props/, expected ok) for the freeze; the edits of the red cases (blind
    cases Q12, Q13 of W7-JUDGE-E4 and further ones) must be red, the controls green."""
    wr = "wire        hm_wr_prev  = hm_oth != hm_oth_q;\n"

    def put(f, text):
        return lambda d: open(os.path.join(d, f), "w").write(text)

    def rewrite(d):
        open(os.path.join(d, "h2.svh"), "a").write("`define JE4_CAT(a,b) a``b\nassign `JE4_CAT(hm_o,th)[0] = 1'b0;\n")
        open(os.path.join(d, PF.MANIFEST), "w").write(PF.manifest_text(d))
    return [
        ("control: the unedited copy", lambda d: None, True),
        ("control: a new .md file (not read, as W7-JUDGE-E4 Q11b)", put("jf5_new.md", "hm_oth @IBIND\n"), True),
        ("Q12 h2.svh: assign to hm_oth through `define token pasting", put("h2.svh", others["h2.svh"]
         + "`define JE4_CAT(a,b) a``b\nassign `JE4_CAT(hm_o,th)[0] = 1'b0;\n"), False),
        ("Q13 hif_mon.svh: the same after the last canonical line", put("hif_mon.svh", svh.replace(
            wr, wr + "`define JE4_PX(x) hm_``x\nassign `JE4_PX(oth)[1] = 1'b0;\n", 1)), False),
        ("one changed byte in a comment of h3.svh", put("h3.svh", others["h3.svh"].replace("H3 binding", "H3 bindinG", 1)),
         False),
        ("a new unlisted props file", put("jf5_new.svh", "// harmless\n"), False),
        ("Q12 with the manifest rewritten to the edited file", rewrite, False),
        ("a listed props file removed (p5.svh)", lambda d: os.remove(os.path.join(d, "p5.svh")), False),
        ("a symbolic link in props/", lambda d: os.symlink("h2.svh", os.path.join(d, "jf5_link.svh")), False),
    ]


def props_texts(skip=("hif_mon.svh",)):
    """{file name: text} of every props file next to this script (props/*, not *.md), except `skip`."""
    d = os.path.join(HERE, "props")
    return {n: open(os.path.join(d, n)).read() for n in sorted(os.listdir(d))
            if os.path.isfile(os.path.join(d, n)) and not n.endswith(".md") and n not in skip}


def oth_mutants_jg(svh, others):
    """W7-JGUARD item 2 (docs/plans/w7-jguard/DISPATCH.md; blind cases O-15, O-16, O-18, O-20, O-23, O-27, O-28 of
    docs/plans/w7-pinx/README-r2.md and further JG cases): (name, hif_mon.svh text, {other props file: text}); each must
    be red."""
    i, W = decl_width(svh)                               # round 8: the widths follow the declared width W
    k = svh.index("\n", svh.index("};", i)) + 1          # after the declaration's last line
    dec = svh[i:k]
    wr = "wire        hm_wr_prev  = hm_oth != hm_oth_q;\n"
    err = "\\u_host_if$hif_err ,"

    def after_decl(s):
        return svh[:k] + s + svh[k:]

    def other(name, old, new, count=1):
        t = others[name]
        return dict(others, **{name: t.replace(old, new, 1) if old else t + new}) if (not old or t.count(old) == count) \
            else dict(others, **{name: "MUTANT ANCHOR NOT FOUND " + old})
    p1, p2 = "\\u_host_if$hif_pop_pend , \\u_host_if$hif_pop_cnt ,", "\\u_host_if$hif_pop_cnt , \\u_host_if$hif_pop_pend ,"
    return [
        ("O-15 second full assign", after_decl(f"assign hm_oth = {W}'d0;\n"), others),
        ("O-16 bit-select assign", after_decl("assign hm_oth[0] = 1'b0;\n"), others),
        ("O-18 comma inside the escaped name", svh.replace(err, "\\u_host_if$hif_err,", 1), others),
        ("O-20 members permuted (byte-for-byte form)", svh.replace(p1, p2, 1), others),
        ("O-23 select of the whole register", svh.replace("\\u_host_if$hif_crc_cpl ,", "\\u_host_if$hif_crc_cpl [15:0],",
                                                         1), others),
        ("O-27 hm_wr_prev without O7_OUT", svh.replace(wr, f"wire        hm_wr_prev  = hm_oth[{W - 1}:1] != hm_oth_q[{W - 1}:1];\n",
                                                      1), others),
        ("O-28 assign hm_oth in props/h2.svh", svh, other("h2.svh", "", f"assign hm_oth = {W}'d0;  // pinx O-28\n")),
        ("JG-a assign to the escaped name \\hm_oth", after_decl("assign \\hm_oth [0] = 1'b0;\n"), others),
        ("JG-b hm_oth_q update changed", svh.replace("hm_oth_q <= hm_oth;", f"hm_oth_q <= hm_oth ^ {W}'d1;", 1), others),
        ("JG-c assign hm_oth_q[0] in props/h3.svh", svh, other("h3.svh", "", "assign hm_oth_q[0] = 1'b0;\n")),
        ("JG-d declaration inside `ifdef hidden by a // /* ... */ comment", svh[:i] + "// /*\n`ifdef NEVER_W7JG\n// */ `endif\n"
         + dec + "`endif\n" + svh[k:], others),
        ("JG-e hm_wr_prev line twice", svh.replace(wr, wr + wr, 1), others),
        ("JG-f @H2-AFTER assertion changed", svh,
         other("h2.svh", "assert (!hm_wr_prev);", "assert (!hm_wr_prev || h2_q);")),
        ("JG-g declaration's width comment changed", svh.replace(f"= {W} bits", f"= {W + 1} bits", 1), others),
        ("JG-h a new reader of hm_oth in props/h2.svh", svh, other("h2.svh", "", "wire w7jg_r = hm_oth[3];\n")),
        ("JG-i the hm_wr_prev line behind other code on the same line", svh.replace(
            wr, "assign hm_oth[0] = 1'b0; wire hm_wr_prev = hm_oth != hm_oth_q;\n", 1), others),
        ("JG-j the @H3-NOACT assertion removed from props/h3.svh", svh,
         other("h3.svh", "always @(*) if (h3_q) assert (!hm_wr_prev);                 // @H3-NOACT\n", "")),
    ]


# Round 8 (docs/plans/w7-f3/ROUND8.md item 2, ruling W7-188: reading B-R1 withdrawn, review docs/plans/w7-zrev/review.md
# F1): hm_oth holds every O register (isa:10147-10156, the closed frame-state list; isa:10788-10795). A copy of
# hif_mon.svh that leaves registers out of hm_oth in a self-consistent text (members in TABLE order, width, width comment
# and hm_oth_q's width agree) re-adds an exclusion and must be red.
R8_DECL = re.compile(r"wire\s*\[\s*\d+\s*:\s*0\s*\]\s*hm_oth\s*=\s*\{[^{}]*\}\s*;[^\n]*")
R8_QDECL = re.compile(r"\(\* keep \*\) reg \[\d+:0\] hm_oth_q;")
R8_B_R1 = ("hif_op_valid", "hif_op_type", "hif_op_addr", "hif_op_data", "hif_pop_now", "hif_act_arm", "hif_act_mark",
           "hif_act_reccfg", "hif_act_recclose")


def oth_decl_for(text, members):
    """(width, declaration text) of hm_oth with `members`, in the canonical layout, for the chip `text`."""
    width = regwidths(text)
    w = sum(width[n] for n in members)
    return w, (f"wire [{w - 1}:0] hm_oth = {{" + " , ".join(f"\\u_host_if${n}" for n in members)
               + f" }}; // {'+'.join(str(width[n]) for n in members)} = {w} bits")


def oth_mutants_r8(text, svh):
    """Round 8: (name, hif_mon.svh text) with an exclusion re-added; each must be red."""
    width = regwidths(text)
    o = [n for n, (g, _) in TABLE.items() if g == "O" and n in width]

    def excl(drop):
        w, d = oth_decl_for(text, [n for n in o if n not in drop])
        s = R8_DECL.sub(lambda m: d, svh, count=1)
        return R8_QDECL.sub(lambda m: f"(* keep *) reg [{w - 1}:0] hm_oth_q;", s, count=1)
    return [("R8 B-R1 re-added: the 9 OP-bus and strobe registers left out", excl(R8_B_R1))] + [
        (f"R8 exclusion re-added: {n} left out", excl((n,))) for n in ("hif_act_reccfg", "hif_op_valid", "hif_pop_now")]


def selftest(text, svh):
    ok = check(text, svh, quiet=True)
    i = text.index("    reg u_host_if$hif_par;")
    plus = text[:i] + "    reg u_host_if$hif_extra_w7f3;\n" + text[i:]
    minus = text.replace("    reg u_host_if$hif_par;\n", "", 1)
    r1, r2 = classify(plus, quiet=True), classify(minus, quiet=True)
    print(f"CLASSIFY-SELFTEST product green={ok} added-register red={not r1} removed-register red={not r2}")
    good = ok and not r1 and not r2
    for name, m in oth_mutants(svh):
        red = m != svh and not check(text, m, quiet=True)
        print(f"CLASSIFY-SELFTEST hm_oth {name} red={red}")
        good = good and red
    for name, m in oth_mutants_r8(text, svh):
        red = m != svh and not check(text, m, quiet=True)
        print(f"CLASSIFY-SELFTEST hm_oth {name} red={red}")
        good = good and red
    others = props_texts()
    for name, m, o in oth_mutants_jg(svh, others):
        try:
            red = (m != svh or o != others) and not (check(text, m, quiet=True, others=o) if o is not others else
                                                     check(text, m, quiet=True))
        except TypeError as e:   # a check that cannot read the other props files
            print(f"CLASSIFY-SELFTEST hm_oth {name}: {e}")
            red = False
        print(f"CLASSIFY-SELFTEST hm_oth {name} red={red}")
        good = good and red
    # W7-JFIX5: the props freeze, green on the tree, on copies of props/ red for each edit and green for the controls
    import shutil
    import tempfile
    tree_ok = freeze(quiet=True)
    print(f"CLASSIFY-SELFTEST freeze tree green={tree_ok}")
    good = good and tree_ok
    with tempfile.TemporaryDirectory() as td:
        for k, (name, edit, want) in enumerate(freeze_mutants(svh, props_texts(skip=()))):
            d = os.path.join(td, f"c{k}", "props")
            shutil.copytree(os.path.join(HERE, "props"), d, symlinks=True)
            edit(d)
            got = freeze(quiet=True, props_dir=d)
            print(f"CLASSIFY-SELFTEST freeze {name} {'green' if want else 'red'}={got == want}")
            good = good and got == want
    print(f"CLASSIFY-SELFTEST SUMMARY {'ok' if good else 'BAD'}")
    return good


RDB_NEED = {
    # pin d014f5f1 (tt/src/protoemu_chip.v sha256 3f32fd7a...681b): hm_rdbreq = _16420
    "3f32fd7aa7fc397bc78b071aaf461c84e052059a526a992c698093f89252681b": ("d014f5f1", "_16420", [
        r"assign _16420 = _16411 & _16419;", r"assign _16428 = u_host_if$hif_addr[8:0];",
        r"assign _16429 = _16420 ? _16428 : _16437;", r"assign _16422 = _16420 & _16421;",
        r"assign _16424 = _16422 & _16423;", r"assign _16432 = _14701 | _16424;",
        r"assign _16433 = _16432 & u_reset_sync$rs_sync;", r"assign u_recorder$rec_ren = _16433;",
        r"assign _16403 = u_host_if$hif_rise & _16402;", r"assign _16402 = u_host_if$hif_bitc == _26285;",
        r"assign _16407 = ~ u_host_if$hif_ign;", r"assign _16409 = ~ u_host_if$hif_ref;"]),
    # pin cd8edb4b (round 4): entry withdrawn in round 5 (ruling W7-141, W定14); it was _16421 (git history, 28dec467)
    # pin 4d5de8f5 (sha256 6853e64e...3180; round 5, W定14): hm_rdbreq = _7699: the request (AND of hif_rise, hif_bitc = 0,
    # RDBOOT (hif_cmd = 0x03), not IGNORE, not refused, odd3, word available), the select of hif_addr[8:0] onto rec_addr,
    # and a term of rec_ren (found by the structure of cd8edb4b's chain, depth 8, a single candidate; raw/r5-local.txt)
    "6853e64e6d43a7af9088a9bb7543fa224fdadc7c8b9cd171074c0d433d7b3180": ("4d5de8f5", "_7699", [
        r"assign _7699 = _7690 & _7698;", r"assign _7707 = u_host_if$hif_addr[8:0];",
        r"assign _7708 = _7699 ? _7707 : _5410;", r"assign _7709 = _7703 ? _7708 : _7705;",
        r"assign _7710 = _6023 ? u_recorder$rec_rp : _7709;", r"assign u_recorder$rec_addr = _7710;",
        r"assign _7701 = _7699 & _7700;", r"assign _7703 = _7701 & _7702;", r"assign _7711 = _6023 | _7703;",
        r"assign _7712 = _7711 & u_reset_sync$rs_sync;", r"assign u_recorder$rec_ren = _7712;",
        r"assign _7682 = u_host_if$hif_rise & _7681;", r"assign _7681 = u_host_if$hif_bitc == _21622;",
        r"assign _21622 = 3'b000;", r"assign _7685 = _7682 & _7684;", r"assign _7684 = u_host_if$hif_cmd == _7846;",
        r"assign _7846 = 8'b00000011;", r"assign _7686 = ~ u_host_if$hif_ign;", r"assign _7687 = _7685 & _7686;",
        r"assign _7688 = ~ u_host_if$hif_ref;", r"assign _7689 = _7687 & _7688;", r"assign _7690 = _7689 & _1743;",
        r"assign _1743 = u_host_if$hif_par & _1742;"]),
}
SVH = os.path.join(HERE, "props", "hif_mon.svh")


def svh_binding():
    """{pin: wire} of props/hif_mon.svh's hm_rdbreq: the F3_PIN_D014F5F1 branch is d014f5f1, the other is 4d5de8f5."""
    m = re.search(r"`ifdef F3_PIN_D014F5F1\nwire hm_rdbreq = (_\d+);\n`else\nwire hm_rdbreq = (_\d+);\n`endif",
                  open(SVH).read())
    return {"d014f5f1": m.group(1), "4d5de8f5": m.group(2)} if m else {}


def rdb(text):
    h = hashlib.sha256(text.encode()).hexdigest()
    if h not in RDB_NEED:
        print(f"CLASSIFY-RDB BAD unknown pin: chip sha256 {h}")
        print("CLASSIFY-RDB SUMMARY BAD missing=all")
        return False
    pin, wire, need = RDB_NEED[h]
    miss = [s for s in need if text.count(s) != 1]
    for s in need:
        print(f"CLASSIFY-RDB {'ok ' if s not in miss else 'BAD'} {s}")
    bound = svh_binding().get(pin)
    print(f"CLASSIFY-RDB {'ok ' if bound == wire else 'BAD'} props/hif_mon.svh binds hm_rdbreq = {bound} for pin {pin}")
    good = not miss and bound == wire
    print(f"CLASSIFY-RDB SUMMARY {'ok' if good else 'BAD'} missing={len(miss) + (bound != wire)} pin={pin} hm_rdbreq={wire}")
    return good


def main(argv):
    if argv[:1] in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    mode = argv[0] if argv and argv[0].startswith("-") else None
    rest = argv[1:] if mode else argv
    if mode not in (None, "--selftest", "--rdb") or len(rest) > 1:
        print(f"hif_classify.py: usage error ({' '.join(argv)}); usage: hif_classify.py [--help|--selftest|--rdb] [CHIP]",
              file=sys.stderr)
        return 2
    text = open(rest[0] if rest else CHIP).read()
    if mode == "--selftest":
        return 0 if selftest(text, open(SVH).read()) else 1
    frozen = freeze()  # W7-JFIX5: before every other check; a BAD here makes the exit code 1 whatever follows
    good = rdb(text) if mode == "--rdb" else check(text, open(SVH).read())  # the second layer, reported as before
    return 0 if frozen and good else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
