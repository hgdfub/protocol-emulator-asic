# SPDX-License-Identifier: Apache-2.0
"""Product cocotb test at RTL and gate level (W6-F1 item N6, 2026-12-01). Contract: docs/plans/w6-f1/README.md (N6).

Only the Tiny Tapeout pins (tb.v), so the same test runs on the RTL and on a gate-level netlist (GATES=yes). What it
checks comes from the spec, not from the RTL:
  pins (isa §9.3 Pin roles): SCK = ui_in[7], CS_n = ui_in[6], MOSI = ui_in[5], MISO = uo_out[7];
  P7 (isa §9.15 point 3, design v1 §13 S10): MISO is 0 whenever CS_n has been high and SCK low for >= 4 cycles,
     outside the O7 self-test state;
  O7 identity walk, option (C) (isa §9.14): self-test state ST = CS_n high and SCK high; the host sets CS_n = 1,
     SCK = 0, MOSI = 0; sets SCK = 1; waits >= 8 cycles; reads MISO (ID[31]); then 31 times: MOSI = 1, wait >= 8
     cycles, read MISO (next bit), MOSI = 0, wait >= 4 cycles; finally SCK = 0. The 32 bits must equal the design ID
     of the expected build; IDX counts MOSI rises mod 32, so a 33rd rise reads ID[31] again. "with a wrong expected
     ID it must fail (negative control)".
The reset is held 10 cycles; then 300 cycles pass before the first check (scrub SCRUB_CYCLES = 256, isa §1.10; P7 depth 256 + 4, isa:2512).
The expected ID comes from the design (W7-S15B item 1, 2026-12-15, W6-104 (2): the official gl_test job passes no
environment): the READ copy of the ID in the RTL view ../src/protoemu_chip.v, i.e. what READ returns at 0x38 (ID_H =
ID[31:16]) and 0x39 (ID_L = ID[15:0]) (isa:10685-10686), worked out from the view's assign statements with the READ
address register u_host_if$hif_addr = 0x0038 / 0x0039 and every other register, input and instance output unknown:
the rule of env/harden/design-id.sh part (2), ported here (view_design_id). A view that cannot be read, or a READ word
with an unknown bit, fails the test before the walk (fail-closed). So on a netlist the walk copy is compared with the
RTL's READ copy; in the harden job prep also checks that READ copy against the staged DESIGN_ID.
Environment:
  EXPECT_DESIGN_ID  optional, e.g. 0x3170A23F: when set (the harden job sets it to the staged DESIGN_ID) the walk must
                    equal it as well as the view's ID; checked first, so a wrong value is red with
                    "identity walk read 0x<walk>, expected design ID 0x<value>" (harden-job.sh glself wrong-id).
                    Unset or empty: the view's ID only.
  CLK_NS            clock period in ns (default 20, the product's 50 MHz)
Every wait is a fixed number of cycles and the test has a simulated-time bound (timeout_time), so a bad netlist ends.
It prints (and writes to glspeed.txt) "GLSPEED mode=<gl|rtl> cycles=<n> wall_s=<s> cycles_per_s=<r>": simulated clock
cycles per wall-clock second of the test body (v1:328, the W6 gate-level speed)."""
import os
import re
import time

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge
from cocotb.utils import get_sim_time

GATES = os.environ.get("GATES") == "yes"
CLK_NS = int(os.environ.get("CLK_NS", "20"))
SCK, CS_N, MOSI = 0x80, 0x40, 0x20
RESET_CYCLES = 10
AFTER_RESET = 300
VIEW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "protoemu_chip.v")
ADDR, RWORD = "u_host_if$hif_addr", "u_host_if$hif_rword"


class ViewError(Exception):
    pass


class _Need(Exception):
    pass


def _lit(tok):
    """N'b<bits> -> the N bits MSB first (x for x/z), None if tok is not a binary constant."""
    m = re.fullmatch(r"([0-9]+)'b([01xXzZ_]+)", tok)
    if not m:
        return None
    w = int(m.group(1))
    b = re.sub(r"[XzZ]", "x", m.group(2).replace("_", ""))
    return b.rjust(w, "0")[-w:] if w else ""


def _bop(op, a, b):
    r = []
    for x, y in zip(a, b):
        if op == "&":
            r.append("0" if "0" in (x, y) else "1" if x == y == "1" else "x")
        elif op == "|":
            r.append("1" if "1" in (x, y) else "0" if x == y == "0" else "x")
        else:
            r.append("x" if "x" in (x, y) else "0" if x == y else "1")
    return "".join(r)


def _beq(a, b):
    u = False
    for x, y in zip(a, b):
        if "x" in (x, y):
            u = True
        elif x != y:
            return "0"
    return "x" if u else "1"


def _badd(a, b, cin):
    if "x" in a or "x" in b:
        return "x" * len(a)
    r = []
    for x, y in zip(reversed(a), reversed(b)):
        t = int(x) + int(y) + cin
        r.append(str(t % 2))
        cin = t // 2
    return "".join(reversed(r))


def _bnot(a):
    return "".join("1" if x == "0" else "0" if x == "1" else "x" for x in a)


def view_design_id(path):
    """The design ID the view's READ returns at 0x38 / 0x39 (env/harden/design-id.sh part (2), same forms, same
    fail-closed refusals). Raises ViewError with the reason."""
    try:
        with open(path) as f:
            lines = f.read().splitlines()
    except OSError as e:
        raise ViewError(f"cannot read the RTL view {path}: {e.strerror}")
    width, kind, rhs, multi, part = {}, {}, {}, set(), set()
    buf, inas = "", False

    def take(text):
        t = re.sub(r"^[ \t]*assign[ \t]+", "", text)
        t = re.sub(r";[ \t]*$", "", t)
        p = t.find(" = ")
        if p < 0:
            return
        lhs = re.sub(r"[ \t]", "", t[:p])
        if "[" in lhs:
            part.add(lhs[:lhs.index("[")])
            return
        if lhs in rhs:
            multi.add(lhs)
        rhs[lhs] = t[p + 3:]

    for line in lines:
        f = line.split()
        if inas:
            buf += " " + line
            if re.search(r";[ \t]*$", line):
                inas = False
                take(buf)
            continue
        if f and f[0] == "assign":
            buf = line
            if re.search(r";[ \t]*$", line):
                take(buf)
            else:
                inas = True
            continue
        if len(f) >= 2 and f[0] in ("wire", "reg", "input", "output"):
            m = re.fullmatch(r"\[([0-9]+):([0-9]+)\]", f[1])
            if m:
                if len(f) < 3:
                    continue
                w, nm = int(m.group(1)) - int(m.group(2)) + 1, f[2]
            else:
                w, nm = 1, f[1]
            nm = re.sub(r"[;,]$", "", nm)
            if nm and w > 0:
                width[nm], kind[nm] = w, f[0]
    if width.get(ADDR) != 16 or kind.get(ADDR) != "reg":
        raise ViewError(f"the view has no 16-bit register {ADDR} (the host interface READ address)")
    if RWORD not in rhs or width.get(RWORD) != 16:
        raise ViewError(f"the view assigns no 16-bit wire {RWORD} (the host interface READ word)")

    def evaluate(addr):
        val = {}

        def wid(nm):
            if nm not in width:
                raise ViewError(f"no declaration (width) for {nm}")
            return width[nm]

        def val_of(nm):
            if nm == ADDR:
                return addr
            if nm in val:
                return val[nm]
            if nm not in rhs or nm in multi or nm in part:   # a register, an input, an instance output: unknown
                val[nm] = "x" * wid(nm)
                return val[nm]
            raise _Need(nm)

        def get(tok):
            s = _lit(tok)
            if s is not None:
                return s
            if "[" not in tok:
                return val_of(tok)
            base, rng = tok.split("[", 1)
            m = re.fullmatch(r"([0-9]+):([0-9]+)\]", rng) or re.fullmatch(r"(([0-9]+))\]", rng)
            if not m:
                raise ViewError(f"unsupported select {tok}")
            h, lo = int(m.group(1)), int(m.group(2))
            s = val_of(base)
            if h >= len(s) or lo > h:
                raise ViewError(f"select {tok} outside the {len(s)} bits of {base}")
            return s[len(s) - 1 - h:len(s) - lo]

        def compute(nm):
            if nm not in rhs or nm in multi or nm in part:
                return val_of(nm)
            t = rhs[nm].replace("{", " { ").replace("}", " } ").replace(",", " , ").split()
            n = len(t)
            if n and t[0] == "{":
                if t[-1] != "}" or n < 3:
                    raise ViewError(f"malformed concatenation in the assign of {nm}")
                r = ""
                for i in range(1, n - 1, 2):
                    if i + 1 < n - 1 and t[i + 1] != ",":
                        raise ViewError(f"malformed concatenation in the assign of {nm}")
                    r += get(t[i])
                return r
            if n == 1:
                return get(t[0])
            if n == 2 and t[0] == "~":
                return _bnot(get(t[1]))
            if n == 5 and t[1] == "?" and t[3] == ":":
                c = get(t[0])
                if len(c) != 1:
                    raise ViewError(f"the select {t[0]} of {nm} is {len(c)} bits")
                if c == "1":
                    return get(t[2])
                if c == "0":
                    return get(t[4])
                return "x" * wid(nm)
            if n == 3:
                op = t[1]
                if op not in ("&", "|", "^", "==", "!=", "<", ">", "<=", ">=", "+", "-"):
                    return "x" * wid(nm)
                a, b = get(t[0]), get(t[2])
                if len(a) != len(b):
                    raise ViewError(f"operands of {op} in the assign of {nm} differ in width")
                if op in ("&", "|", "^"):
                    return _bop(op, a, b)
                if op == "==":
                    return _beq(a, b)
                if op == "!=":
                    r = _beq(a, b)
                    return "x" if r == "x" else "0" if r == "1" else "1"
                if op == "+":
                    return _badd(a, b, 0)
                if op == "-":
                    return _badd(a, _bnot(b), 1)
                if "x" in a or "x" in b:
                    return "x"
                return "1" if {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op] else "0"
            return "x" * wid(nm)                              # any other form: unknown

        stack, onst, steps = [RWORD], {RWORD}, 0
        while stack:
            steps += 1
            if steps > 400000:
                raise ViewError("more than 400000 evaluation steps")
            nm = stack[-1]
            if nm in val:
                onst.discard(nm)
                stack.pop()
                continue
            try:
                r = compute(nm)
            except _Need as e:
                need = e.args[0]
                if need in onst:
                    raise ViewError(f"the assigns loop through {need}")
                stack.append(need)
                onst.add(need)
                continue
            if nm in width and len(r) != width[nm]:
                raise ViewError(f"{nm} is declared {width[nm]} bits, its assign gives {len(r)}")
            val[nm] = r
            onst.discard(nm)
            stack.pop()
        return val[RWORD]

    halves = []
    for a, an in ((0x38, "0x38"), (0x39, "0x39")):
        try:
            w = evaluate(format(a, "016b"))
        except ViewError as e:
            raise ViewError(f"READ {an}: {RWORD} with {ADDR} = 0x{a:04X} cannot be worked out from the assigns of "
                            f"{path}: {e}")
        if "x" in w:
            raise ViewError(f"READ {an} returns 16'b{w} ({RWORD} with {ADDR} = 0x{a:04X}, every other register and "
                            f"input unknown) in {path}: not a known ID half")
        halves.append(w)
    return int(halves[0] + halves[1], 2)


def miso(dut):
    s = str(dut.uo_out.value)   # MSB first: s[0] is uo_out[7]
    assert len(s) == 8 and s[0] in "01", f"MISO (uo_out[7]) is not 0/1: uo_out = {s}"
    return int(s[0])


async def drive(dut, ui, cycles):
    await FallingEdge(dut.clk)
    dut.ui_in.value = ui
    await ClockCycles(dut.clk, cycles)
    await FallingEdge(dut.clk)


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_identity_walk(dut):
    try:
        design = view_design_id(VIEW)
    except ViewError as e:
        raise AssertionError(f"no expected design ID from the design: {e}") from None
    want_s = os.environ.get("EXPECT_DESIGN_ID", "")
    want = None
    if want_s:
        assert re.fullmatch(r"(0[xX])?[0-9A-Fa-f]{1,8}", want_s), \
            f"EXPECT_DESIGN_ID {want_s!r} is not a 32-bit hex value (e.g. 0x3170A23F)"
        want = int(want_s, 16)
    t_wall = time.monotonic()
    t_sim = get_sim_time(unit="ns")
    cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns").start())
    dut.ena.value = 1
    dut.uio_in.value = 0
    dut.ui_in.value = CS_N
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, RESET_CYCLES)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, AFTER_RESET)
    await FallingEdge(dut.clk)
    assert miso(dut) == 0, "P7: MISO must be 0 with CS_n high and SCK low (after reset and scrub)"

    await drive(dut, CS_N | SCK, 8)                 # enter ST, MOSI = 0
    bits = [miso(dut)]                              # ID[31]
    for _ in range(31):
        await drive(dut, CS_N | SCK | MOSI, 8)
        bits.append(miso(dut))
        await drive(dut, CS_N | SCK, 4)
    got = 0
    for b in bits:
        got = (got << 1) | b
    await drive(dut, CS_N | SCK | MOSI, 8)          # 33rd rise: IDX wraps to 0
    wrap = miso(dut)
    await drive(dut, CS_N | SCK, 4)
    await drive(dut, CS_N, 8)                       # leave ST: SCK = 0
    idle = miso(dut)

    cycles = round((get_sim_time(unit="ns") - t_sim) / CLK_NS)
    wall = time.monotonic() - t_wall
    line = (f"GLSPEED mode={'gl' if GATES else 'rtl'} cycles={cycles} wall_s={wall:.2f} "
            f"cycles_per_s={cycles / wall if wall > 0 else 0:.1f}")
    print(line)
    dut._log.info(line)
    with open("glspeed.txt", "w") as f:
        f.write(line + "\n")
    env_note = "" if want is None else f" EXPECT_DESIGN_ID 0x{want:08X}"
    dut._log.info(f"IDWALK got 0x{got:08X} want 0x{design:08X} (READ 0x38/0x39 of the RTL view){env_note}")
    if want is not None:
        assert got == want, f"identity walk read 0x{got:08X}, expected design ID 0x{want:08X} (EXPECT_DESIGN_ID)"
    assert got == design, (f"identity walk read 0x{got:08X}, expected design ID 0x{design:08X} (READ 0x38/0x39 of "
                           f"{VIEW})")
    assert wrap == bits[0], f"33rd MOSI rise: MISO {wrap}, want ID[31] = {bits[0]} (IDX mod 32)"
    assert idle == 0, "P7: MISO must be 0 again once SCK is low with CS_n high"
