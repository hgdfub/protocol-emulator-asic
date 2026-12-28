# Writing a new protocol

A protocol on protoemu is firmware for one core plus a short host plan; the chip itself does not change. This page
follows SSI, the absolute-encoder interface, along the path that every protocol written after the RTL freeze took:

1. a **protocol profile**, written from the specification before any firmware, by an author who does not see the
   firmware; the judge checks exactly what the profile says;
2. the **firmware**, written from the profile by an author who does not see the judge's code;
3. the firmware author's own checks on the **reference model**, red on a dummy firmware first;
4. the **judged rows** on the RTL and on the hardened gate-level netlist, each also recorded and replayed;
5. the **autonomy pair**: two runs that differ only on the other device's side, to show that the chip answers by
   itself.

To see a change of your own on the pins first, go to [section 6.1](#61-try-a-change): one command, in the HDL image.

"§" numbers on this page are sections of `docs/specs/isa.md`; the [ISA quick reference](isa-quickref.md) is its short
form. SSI is the smallest of the three post-freeze protocols: 32 instructions on one core. It was chosen from outside the
draw list after the freeze ([how](gd/README.md)). The last part of the page shows what changes when the chip itself
must make the bit timing, using the UART transmitter.

Contents: [1. What you have to work with](#1-what-you-have-to-work-with) ·
[2. The protocol profile](#2-the-protocol-profile) · [3. The firmware](#3-the-firmware) ·
[4. Assemble](#4-assemble) · [5. The host side](#5-the-host-side) ·
[6. Check on the reference model](#6-check-on-the-reference-model) ([6.1 Try a change](#61-try-a-change)) ·
[7. Judged rows on the RTL and at gate level](#7-judged-rows-on-the-rtl-and-at-gate-level) ·
[8. The autonomy pair](#8-the-autonomy-pair) ·
[9. When the chip makes the bit timing](#9-when-the-chip-makes-the-bit-timing) · [10. Checklist](#10-checklist)

## 1. What you have to work with

| Resource | Per core | Where it is specified |
|---|---|---|
| Program memory | 256 words of 16 bits; every instruction is one word | §1.3, §5.1 |
| Pins | 4 virtual pins (vpins), each an input, a push-pull output or an open-drain output | §2.8, §9.11 |
| Inputs | each vpin reads one of 13 pads (`ui_in[0..4]`, `uio_in[0..7]`), chosen by the host | §2.15.3 (VPIN_IN) |
| Outputs | the host maps vpins onto `uo_out[6:0]` and `uio[7:0]` with the crossbar | §2.15.4 |
| Timing | every non-waiting instruction takes one cycle (25 ns at 40 MHz); a `WAIT` can end on a pin level, on a timeout of the timer, or on a tick of the NCO, which makes bit ticks with a fractional period | §1.7, §3.5, §7.3 |
| Bit engine | shifts bits out and in at NCO ticks, with optional NRZI, bit stuffing and a CRC of width 1 to 16 | §6.3 |
| Data to and from the host | an 8-word transmit FIFO and an 8-word receive FIFO of 16-bit words | §2.11 |

Three limits decide most designs:

- **Reaction time.** The fastest pin-in to pin-out reaction is 3 to 4 cycles after the external change, plus pad
  delays: 75 to 100 ns at 40 MHz (§1.6). A protocol that needs a faster answer cannot be done in firmware.
- **The host link.** All payload goes through the SPI host link. One transfer of n words costs
  8·D·(c + 2n) + G cycles (§10.7.1); at 40 MHz with D = 8, c = 2, n = 8 and G = 12 that is 1,164 cycles for 8 words,
  about 275,000 words per second at most. Bit timing and every answer to the other device must come from the
  firmware, not from the host.
- **Bidirectional lines** (open-drain buses, a data line that changes direction) must go on `uio` pins (§9.11).

## 2. The protocol profile

SSI has a master (a drive controller, for example) and an encoder. The master clocks the encoder; the encoder must
latch its position at the first clock edge and shift it out bit by bit on the following edges. Here the chip is the
encoder. The profile takes its values from SICK's *SSI Interface Description* (8027422, 2022-02-08) and says where
that document is silent and the profile had to choose (the clock's duty cycle, power-up, the exact instant of the
low after the LSB).

| Item | Value |
|---|---|
| Position | 24 bits, natural binary, most significant bit first, no error bits |
| Clock | from the master, 500 kHz (bit time T = 2,000 ns), 50 % duty, high when idle |
| One read | 25 falling and 25 rising clock edges, the first edge falling, the last rising |
| Latch | the first falling edge F1 latches the position; DATA stays high until the first rising edge R1 |
| Data | bit k (k = 1 is the MSB) changes at the rising edge R_k, at most T/2 later; the master samples it at the next falling edge |
| After the LSB | DATA goes low (if the LSB was 1), between the last falling edge and T/2 after the last rising edge |
| Monoflop time tm | DATA then rises once, 15 to 25 µs after the last falling edge, and stays high until the next read |
| Pause | longer than tm between the last rising edge of one read and the first falling edge of the next; the rows use at least 26 µs |
| Positions | supplied by the host, one per read, in order |

**Pins.** CLOCK from the master on `ui_in[0]`; DATA from the chip, push-pull, on `uo_out[4]`. Every other pad must
stay quiet.

**The master and the judge.** The master is cocotbext-spi's `SpiMaster`, unmodified, configured as an SSI master
(clock polarity 1, phase 0, 25-bit words, 500 kHz, no chip select); its 25 samples per read must be the idle 1
followed by the position. A row passes only if every judge column passes:

| Column | Check |
|---|---|
| `sig` | third party: the sigrok `spi` protocol decoder on CLOCK and DATA decodes one 25-bit word per read, equal to the expected one, with no warning |
| `ssi` | checks derived from the profile, per read: edge counts, DATA steady before R1, every DATA change inside its window, the value at each sample edge, the low after the LSB, tm, nothing between reads, at most one change before the first read |
| `peer` | the master's own samples equal the expected words |
| `stim`, `pads`, `rej`, `ill`, `rc` | the stimulus is exactly the row's schedule; no other pad moves; no refused host operation, no host-interface error, no illegal instruction; the run completed |

**Rows.** One read of 0x5A3C96; three back-to-back reads at the minimum pause; positions with the MSB 0 and 1, all
zeros and all ones; and the autonomy pair (section 8). Before the firmware was committed, the judge was calibrated on
synthetic waveforms (28 of 28 cases as intended, each check red just outside its threshold and green just inside),
and on the RTL a silent dummy firmware (it drives DATA high and never answers) failed every row in the `ssi` column.

Things the profile leaves out are listed as such: extra or missing clocks, a read that starts during tm, error bits,
Gray code, the synchronous SSI mode, other clock rates and cable-delay compensation.

## 3. The firmware

`fw/ssi/ssi_encoder.s` is 32 instructions. Its header states, before any code: the pins (vp0 = CLOCK from
`ui_in[0]`, vp1 = DATA to `uo_out[4]`), the host configuration, the transmit FIFO word format, the frame timing with
its cycle counts, what the program does outside the profile's rows, and a start-up delay. The whole program:

```
.config SHIFT_CTL, 0x110C    ; OSR_THR 12, OSR MSB first, AUTOPULL 0, AUTOPUSH 0, NOSTALL 1, TX_IDLE 0
.config VPIN_IN,   0x0000    ; INSEL0 = 0: vp0 = ui_in[0] (CLOCK); vp1-vp3 are not read
.config NCO_PER_L, 0xFFFF    ; NCO period 0xFFFFFF (16.8): one tick per 65 536 cycles (hygiene only, see header)
.config NCO_PER_H, 0x00FF

start:  LDI  TR, #STARTUP        ; first pass through the monoflop: the start-up delay
tm:     WAIT !P0, TR             ; CLOCK stays high for TR cycles? met (CLOCK low): -> next-but-one; timeout: slot
tmup:   SETX vp1=1               ; slot: DATA high (idle level), driven; TOUT = 1
        JMP  TOUT, up            ; slot path -> idle
low:    WAIT P0                  ; CLOCK low during tm (extra clock or early sequence): wait for its rise
        JMP  tm                  ;   and restart tm (DATA stays low: the master reads 0)
up:     LDI  TR, #TM             ; from now on TR = the monoflop time
idle:   WAIT !P0, ANC            ; F1: the master starts a read (level test: a fall cannot be missed)
        MOV  X, ISR              ; X = previous p[11:0] (kept if the FIFO is empty)
        PULL Y                   ; latch p[23:12] (NOSTALL: unchanged on an empty FIFO, UNDERRUN set)
        PULL X                   ; latch p[11:0]
        MOV  ISR, X              ; keep p[11:0] in ISR for the second half
        MOV  OSR, Y              ; OSR = p[23:12], OSR_CNT = 12
        LDI  X, #12
hi:     WAIT P0, TR              ; R_k, k = 1..12
        JMP  low                 ;   CLOCK low for TM cycles: read cut short
        OUTB vp1                 ; bit k = p[24-k] on DATA
        WAIT !P0, TR             ; F_{k+1}: the master samples bit k
        JMP  tmup                ;   CLOCK high for TM cycles: read cut short, DATA high now
        DJNZ X, hi
        MOV  OSR, ISR            ; OSR = p[11:0]
        LDI  X, #12
lo:     WAIT P0, TR              ; R_k, k = 13..24
        JMP  low
        OUTB vp1                 ; bit k = p[24-k]; k = 24 is the LSB
        WAIT !P0, TR             ; F_{k+1}; k = 24: F25, the master takes the LSB
        JMP  tmup
        DJNZ X, lo
        WAIT P0, TR              ; R25, the last rising edge
        JMP  low
        SETV vp1=0               ; DATA low after the LSB (P10)
        JMP  tm                  ; tm: DATA rises once CLOCK has stayed high for TM cycles
```

(`P10` in the last comments refers to item P10 of the profile, "DATA after the LSB". `STARTUP` is 400 and `TM` is 755
cycles, set by `.define` lines above the excerpt.)

**Timing from the master's clock, not from the NCO.** The master owns the bit timing, so the program follows its
edges. `WAIT P0` ends when vp0 reads high, `WAIT !P0` when it reads low. With `TR` the wait also has a timeout of TR
cycles (§3.5.3): if the condition is met, the instruction after the `WAIT` (its *slot*) is skipped; if the time runs
out first, the slot runs and the flag TOUT is set. The program uses this in two ways:

- **tm, the monoflop.** After the LSB the program sets DATA low and waits for CLOCK to stay high for TM = 755 cycles;
  the timeout slot then drives DATA high. That gives tm = 1,000 ns + (755 + 6) × 25 ns − d = 20,025 ns − d after the
  last falling edge, where d (0 to 25 ns) is where the clock edge falls inside a chip cycle: inside the 15 to 25 µs
  the profile allows.
- **A read cut short.** Inside a read, every `WAIT` has the same timeout, so a master that stops in the middle of a
  read sends the program to `low` or `tmup`, never to a hang.

`NCO_PER` is set to its maximum only so that no tick can interfere; nothing in the program waits for a tick.

**Reacting in time.** A rising edge reaches vp0 after the 2-flop input synchronizer, the `WAIT P0` retires, and the
`OUTB` writes DATA at the next clock edge: 3 to 4 cycles in all (§1.6), well inside the T/2 = 40 cycles the profile
allows. On the model DATA changes 100 ns (4 cycles) after a rising edge that falls exactly on a chip clock edge. The
longest stretch between two waits is the 6 instructions after F1; a half clock period is 40 cycles.

**24 bits through a 16-bit shift register.** At F1 the program pulls two FIFO words, p[23:12] and p[11:0], and sends
them as two halves of 12 bits. With an OSR threshold of 12 and MSB first, each `OUTB` sends bit 11 of OSR and shifts
left (§4.9), so the first bit out is p[23]. `OUTB` on vp1 is a direct write: vp1 is not the bit engine's pin, so DATA
changes one cycle after the instruction (§4.9, step 3).

**When the host is late.** `NOSTALL` is set, so a `PULL` from an empty FIFO does not wait: the register keeps its
value and UNDERRUN is set, and the read sends the previous position again, as an encoder that has not moved would.
The host must push a position's two words in one transfer and only between reads; a push that lands in the middle of
F1 could pair the new upper half with the old lower half. The header documents this as a limitation.

**Start-up.** After START the program leaves DATA undriven until CLOCK has been high for 400 cycles (10 µs), then
drives it high once. The autonomy check of section 8 requires that no declared pin changes between the release of
reset and the moment the test bench starts the protocol, which comes about 62 cycles after the chip's START; 400
cycles keeps the first DATA change clear of it.

**Outside the rows.** The header also says what happens on extra clocks (every extra bit reads 0, and each extra
rising edge restarts tm), on a read that starts while DATA is still low (handled as extra clocks: 0 bits, no position
taken) and on a read cut short (the position is spent). These were checked only by the firmware author on the model.

## 4. Assemble

The assembler `pasm` (`tools/asm/`) is built with dune and run on the source file. The two lines are typed in the
project's HDL image, at the root of a writable copy of the clone;
[running the demonstrations](demo-run.md) gives the image's build line. This line, typed at the root of the clone, opens
a shell there:

```
docker run --rm -it -v "$PWD":/src:ro protoemu-hdl bash -c 'cp -a /src ~/w && cd ~/w && exec bash'
```

```
dune build tools/asm/pasm.exe
_build/default/tools/asm/pasm.exe --tw 8 --prog-depth 256 fw/ssi/ssi_encoder.s
```

It prints five `jmp-in-timeout-slot` warnings, one for each read that is cut short: the jump out of such a read costs
one cycle more, which does not matter there. It writes three files next to the source: `ssi_encoder.hex` (32 lines, one 16-bit word each, in hexadecimal),
`ssi_encoder.lst` (each address with its source line, which the replay and shadow-mode reports use to name the
firmware line) and `ssi_encoder.cfg`, which carries the `.config` records to the host:

```
config SHIFT_CTL 0x00 0x110C
config VPIN_IN 0x11 0x0000
config NCO_PER_L 0x02 0xFFFF
config NCO_PER_H 0x03 0x00FF
```

There are no wrap records: the program has no `.wrap`, because every path ends in a jump. The repository keeps the
assembled `.hex` and `.cfg` next to the source, and the firmware author's model check (section 6) re-assembles the
source and compares.

## 5. The host side

The host driver `fw/host/hostif.py` runs under CPython and MicroPython and imports nothing. It needs one function
from you: `xfer(bytes) -> bytes`, one SPI mode-0 exchange with CS_N held low for the whole list. On the demo board
that function drives the SPI pins; in the RTL test bench a simulated host provides the same function, so the same
driver code runs in RTL simulation and on the board.

The host plan for SSI is short: load the program and its four configuration records into core 0, route vp1 to
`uo_out[4]` with the crossbar, write no registers, put the positions into the transmit FIFO as two words each, and
start the core. The script below does exactly that.

```python
import hostif   # fw/host/hostif.py

DESIGN_ID = 0x443C9DAA      # this build
OSEL_UO_B = 0x01            # chip configuration address of the uo_out[4] select
DATA_ON_UO4 = 2 << 5        # field [9:5] = 2: uo_out[4] <- core 0 vp1


def read_image(base):
    """pasm output: BASE.hex (one word per line) and BASE.cfg (config records; this program has no wrap records)."""
    prog = [int(l, 16) for l in open(base + ".hex") if l.strip()]
    cfg = []
    for line in open(base + ".cfg"):
        f = line.split()
        if f and f[0] == "config":
            cfg.append((int(f[2], 16), [int(f[3], 16)]))     # in source order
        elif f:
            raise ValueError("record not handled here: " + line)
    return prog, cfg


def position_words(p):
    """One 24-bit position as the firmware's two TX FIFO words: p[23:12], then p[11:0]."""
    return [(p >> 12) & 0xFFF, p & 0xFFF]


def start_ssi_encoder(hif, reset, base, positions):
    prog, cfg = read_image(base)
    image = {"core": 0, "pc": 0, "words": prog, "cfg": cfg, "regs": []}
    hostif.load_session(hif, reset, [image], design_id=DESIGN_ID,
                        chip_cfg=[(OSEL_UO_B, [DATA_ON_UO4])])
    words = [w for p in positions for w in position_words(p)]   # up to 4 positions fill the 8-word FIFO
    r = hif.xfer(0, 3, 0, words)                                  # to core 0's TX FIFO; read nothing
    if r["eff_tx"] != len(words):
        raise RuntimeError("TX FIFO took %d of %d words" % (r["eff_tx"], len(words)))
    hif.ctrl(0, hostif.START)


def queue_position(hif, p):
    """Queue one more position; call it only between reads, so that a read never takes half of a pair."""
    if hif.xfer(0, 3, 0, [])["tx_free"] < 2:
        return False
    hif.xfer(0, 3, 0, position_words(p))
    return True


# hif = hostif.HostIf(spi_xfer)          # spi_xfer: your SPI exchange; reset_chip: your function that resets the chip
# start_ssi_encoder(hif, reset_chip, "ssi_encoder", [0x5A3C96])
```

What `load_session` does, in order: resets the chip, waits until it is not busy, checks the link and the design ID,
writes the program, the configuration and the registers, writes the crossbar, and checks a CRC over every program
word it wrote and that no write was refused. `xfer` is one full-duplex transfer: it pushes words into one core's TX
FIFO and pops words from one core's RX FIFO, and reports how many it really moved. In the judged runs `ui_in[4]`
(LISTEN) is held low, so the chip may drive `uo_out[4]` as soon as the core runs.

The script was run under CPython against the driver's own fake chip (`class Chip` in
`fw/host/tests/test_hostif_a1.py`): the frames it sends carry the same program
words, configuration records, crossbar value, FIFO words and START, in the same order, as the plan the judged runs
used for the same positions. It has not been run on a board. This repository has no board version of it: nothing
here provides `spi_xfer` through the RP2350's PIO. The board settings in `fw/host/config.ini` are derived from the
board firmware and schematic and are not verified on hardware. The simulations of sections 6 and 7 have host plans of
their own and do not need this script.

## 6. Check on the reference model

The reference model (`model/`) is a cycle-accurate OCaml model of everything inside the replay boundary, written
from the specification. `tools/modelrun` runs it from a script of host operations and pin changes
(format: `tools/modelrun/README.txt`) and writes a pin-level VCD. The firmware author's checks, `docs/plans/w11/fw-ssi/modelcheck.py`, are written from the profile and
the firmware header, not from the judge: they re-assemble the source and compare it with the committed image, run
every row's host plan on the model with the master's clock schedule, check the profile's rules on the result, and
run four more cases for the behavior outside the rows (extra clocks, a read during tm, an empty FIFO, a read cut
short). In the HDL image of `env/`:

```
dune build tools/modelrun/modelrun_cli.exe tools/asm/pasm.exe
python3 docs/plans/w11/fw-ssi/modelcheck.py --build _build/default --out OUT --stub docs/plans/w11/fw-ssi/stub_silent.s
python3 docs/plans/w11/fw-ssi/modelcheck.py --build _build/default --out OUT
```

The first run replaces the program with a two-instruction dummy that drives DATA high and never answers; it must
fail, and it does: `SUMMARY pass=54 fail=58`. The second runs the firmware: `SUMMARY pass=120 fail=0`. On the model,
DATA changes 100 ns after a rising edge that falls exactly on a chip clock edge, and tm is 20,025 ns in every read.

### 6.1 Try a change

Changed firmware needs clocks of its own: the checks above and the rows of section 7 know only the 25 clocks of the
profile. `fw/ssi/try/try.py` runs a changed program and the original on the model with the same host operations and the
same clocks, and prints the bits the master reads from each. `fw/ssi/try/ssi_status.s` is an example. It is the SSI
encoder with a 26th clock, on which it sends a status bit: 1 when the read repeats an old position.

```
dune build tools/modelrun/modelrun_cli.exe tools/asm/pasm.exe
python3 fw/ssi/try/try.py fw/ssi/try/ssi_status.s
```

Two positions are queued and four reads are made. Read 3 finds nothing new, and only there the programs differ:

```
read 3  original  11110110111001011101010010
        changed   11110110111001011101010011
                                           ^
```

The summary line is `TRY SUMMARY reads=4 clocks=26 different_samples=1`. For a change of your own, copy the example, edit
the copy and run the tool on it; `--clocks N` sets the clocks per read. A finished protocol still needs sections 2, 7
and 8.

## 7. Judged rows on the RTL and at gate level

On the RTL the chip is the generated Verilog with the IHP SRAM simulation models, in Icarus Verilog, driven by a
cocotb test bench. The bench's host speaks the SPI host protocol on the real pins with the `xfer` function of
section 5 and executes the host plan; the master of section 2 drives CLOCK; the judge decides from the pin waveforms.
One line per row, for example:

```
GC run=SSI-02 key=SSI-02 proto=ssi verdict=PASS want=pass as_wanted=yes fail=- clock_ns=2000 clock_hz=500000 frames=3 starts=211650,286650,361650 tm_ns=20025,20025,20025 values=123456,EDCBA9,555555 sim_rc=0 sim_wall_s=14
```

The final run, from a fresh clone at one commit whose RTL was first checked to be the frozen RTL byte for byte:

| Step | Result |
|---|---|
| RTL rows | `GC SUMMARY listed=8 pass=8 fail=0 skip=0 extra=0 burst=0 verdict=OK`; with one row skipped on purpose the summary goes red, as it must |
| gate level (hardened netlist, no delays, unknown values checked) | 8 of 8 pass |
| every row recorded on chip and replayed on the Hardcaml source | 0 mismatches, on the RTL and at gate level; one planted pad flip in each of the 8 gate-level recordings is reported exactly |

The RTL rows run in the judge image, which adds the third-party judges to the HDL image. Its recipe
`env/judge/Dockerfile` starts from the tag `protoemu-hdl:w1-locked`, so the HDL image gets that tag first:

```
docker tag protoemu-hdl protoemu-hdl:w1-locked
docker build -t protoemu-judge env/judge
```

In a container of that image, at the root of a writable copy of the clone (the line of section 4 with `protoemu-judge`),
the judge's own runner makes the rows:

```
bash docs/plans/w11/judge-ssi/bench/run-ssi.sh COMMIT --plan docs/plans/w11/fw-ssi/plans/ssiplan.py list:lists/ssi.txt gate abdiff:SSI-AB-A,SSI-AB-B
```

`COMMIT` is a label that the runner prints. Its last line starts with `SSIRUN SUMMARY` and must hold `wrong=0`.
The two docker lines and this command were run as printed on a fresh GitHub Actions machine on 2026-12-25: `ok=6 wrong=0`. The
development runs used an image built from the same recipe by a launcher that is not published.
The table above is the development run; its raw outputs are kept in the development repository and can be shown
on request.

The gate-level and recorded rows use the hardened netlist, the one file of the directory `gl`. This repository
has no one-command script for them, and gate-level simulation needs the IHP cell library, which is not in it.
The gate-level test that is here is the Tiny Tapeout one, `test/test_protoemu_gl.py`: it reads the design ID from
the pins.

## 8. The autonomy pair

Most protocols require the chip to answer the other device: acknowledge an address, reject a bad checksum, send a
bit at the right clock edge. That answer must come from the firmware within a few bit times; the host is far too
slow for it (section 1). The check `tools/gd/autonomy.py` shows that the chip does this by itself. The same firmware,
configuration and host plan run twice, and the second run differs in one declared place on the other device's side.
For SSI, run B starts its read one clock period (2,000 ns) later than run A; the position and everything the host
does are the same.

A declaration, committed before both runs, names the reaction and the pins:

```json
{"protocol": "SSI encoder slave (absolute-encoder side), fw/ssi/ssi_encoder.s; master clock 500 kHz, 24-bit binary position, MSB first",
 "reaction": "the master's first falling clock edge (start of a read) -> the MSB on DATA at the next rising edge (SICK 8027422 SSI Interface Description, figure 2 times 1-2: the first high-low clock edge loads the position, the first low-high edge sends the most significant bit)",
 "bit_time_ns": 2000, "clock_period_ns": 25,
 "peer_inputs": ["ui_in_0"], "chip_outputs": ["uo_out_4"]}
```

The verdict on the two RTL pin logs:

```
E = 199250 ns (ui_in_0)
R = 200350 ns (uo_out_4)
H: host pins identical over the span
J: undeclared inputs identical over the span
L = 0.55 bit times
U_A = 0.000 % over window [187725 ns, 267275 ns], capped length 79550 ns
U_B = 0.000 % over window [187725 ns, 269275 ns], capped length 81550 ns
VERDICT: PASS
```

E is where the two runs first differ on the other device's lines (run A's first falling clock edge; in run B the
clock is still high). R is where the chip's outputs first differ: in run A the chip latched the position and, at the
first rising edge 1,000 ns later, drove its MSB (0) onto DATA, 100 ns after that edge. H and J say that the host's
pins and every undeclared input were identical in both runs, so nothing but the declared difference can explain R.
L = (R − E) / T = 0.55 bit times, within the limit of 8; no host transfer overlapped the protocol (U = 0 %), within the
limit of 30 %. A firmware that only plays out levels the host computed in advance fails this check because its
outputs are the same in both runs; a host that reads the input and writes the answer back fails it because the
host's pins differ before the chip reacts. Both bad designs were run on the RTL and failed as intended before the
check was used.

`RUN_A` and `RUN_B` are the directories `out/ssi/runs/SSI-AB-A` and `out/ssi/runs/SSI-AB-B`, which the command of
section 7 leaves in its container:

```
python3 tools/gd/autonomy.py --decl docs/plans/w11/fw-ssi/decl/ssi.json --a RUN_A/pins.txt --b RUN_B/pins.txt --format pinlog
```

## 9. When the chip makes the bit timing

SSI gets its timing from the master's clock. A protocol without a clock line (UART, a Manchester line, USB) needs
the chip to make the bit timing itself; that is what the NCO and the bit engine are for. The UART transmitter
`fw/uart/uart_tx.s` (46 instructions) shows the pattern.

**The NCO.** Its period is 24 bits in 16.8 fixed point, so P = NCO_PER / 256 cycles, and adjacent ticks are ⌊P⌋ or
⌈P⌉ cycles apart: at most one cycle of jitter and no drift. NCO_PER = round(256 · f_clk / baud): 115,200 baud at
40 MHz is 0x015B39; 3 Mbaud is 0x000D55 (P = 13.33 cycles, period error −97.7 ppm). A `WAIT` with the anchor bit
re-phases the NCO at the cycle its condition is met, so the first bit starts a fixed time after the event that
started the frame (§10.3, §7.3).

**The bit engine.** An `OUTB` on the engine's transmit pin does not drive the pin directly: the bit goes into a
holding register and the engine writes it to the pin at the next tick (§3.9.2). Every edge therefore falls on the
NCO's grid whatever path the program took. The engine also computes CRCs; UART parity is a CRC of width 1 with
polynomial x + 1, emitted after the last data bit, with the output XOR choosing even or odd parity (§6.9.4, §4.18).

**Will the program keep up?** A loop that executes one `WAIT TICK` per tick never misses a tick if every stretch
from the end of one `WAIT TICK` to the start of the next takes at most ⌊P⌋ cycles (§7.4.3). The longest stretch in
the UART transmitter is 13 cycles, so it needs ⌊P⌋ ≥ 13: 3 Mbaud at 40 MHz (P = 13.33) fits. Do this count for every
new protocol at its fastest rate, and write it into the header.

## 10. Checklist

1. Profile first, from the specification, by someone who will not write the firmware: pins, the other device's
   behavior, the rows (including the autonomy pair), the judge columns, and what is out of scope.
2. Firmware header before code: pins, host configuration, host registers, FIFO word format, timing argument, behavior
   outside the rows, known limitations.
3. Count the worst stretch between waits and check it against the protocol's tightest window (or ⌊P⌋ when the NCO
   makes the timing).
4. Choose pins: bidirectional and open-drain lines on `uio`; use the recommended pins where they fit.
5. Keep every answer to the other device in firmware; use the FIFOs only for payload; check the host-link load.
6. Assemble with no warnings you cannot explain; commit the assembled image.
7. On the model: a dummy firmware must fail your checks before the real one passes them.
8. Commit the autonomy declaration before any A/B run.
9. Judged rows on the RTL with a planted skip that must turn the summary red, then gate level, with every row
   recorded and replayed.
