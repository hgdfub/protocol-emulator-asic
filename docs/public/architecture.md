# Architecture

One synchronous design on a single clock. All behavior sits inside a **replay boundary** whose only inputs are the
synchronized pins M, the host operations OP, the clock and the synchronized reset: state(t+1) = f(state(t), M(t),
OP(t)); the recorder logs M and OP ([Ditto](#ditto-recorder)). Inside: the three cores and program memories, the
shadow unit, crossbar, readback delay, event flags, configuration, scrub controller, a 32-bit cycle counter. Outside:
input synchronizers, SPI host interface, recorder (MISR, record memory), trace port. (§1.3, §1.4)

## Block diagram

```
         host MCU (for example the RP2350 on the Tiny Tapeout demo board)
                |  SPI mode 0: SCK = ui[7], CS_N = ui[6], MOSI = ui[5]; MISO = uo[7]
                v
 ui[4:0] ---> 2-flop          host interface: SPI frames -> host operations (OPs)
 uio[7:0] --> synchronizers         |
                |  M (13 inputs)    |  OP
 +--------------v-------------------v-------------------------------------------------+
 |  REPLAY BOUNDARY            state(t+1) = f(state(t), M(t), OP(t))                  |
 |                                                                                     |
 |  core0 (+ shadow unit)        core1                      core2                      |
 |    each core: 256x16 program SRAM, PC, X, Y, ISR, OSR, timer T/TR, NCO,             |
 |               bit engine with USB packet mode, 8x16 TX and RX FIFOs, 4 vpins        |
 |  crossbar: 13 inputs -> 12 vpins;  12 vpins + ATTN + TRIG_OUT -> uo[6:0], uio[7:0]  |
 |  readback delay (own outputs seen 3 cycles later), 8 event flags,                   |
 |  divergence latch, post-reset SRAM scrub, 32-bit cycle counter                      |
 +---------------------------------------+---------------------------------------------+
                                         |  pad outputs, 3 program counters
  Ditto recorder (outside the boundary)  v
    pin and OP logger -> 12-word queue -> 512x16 record SRAM -> trace port (TRACE[3:0], FRAME on uo_out)
    MISR checkpoints over pads and PCs                       -> or read back over SPI (BOOT mode)
```

The full specifications are `docs/specs/isa.md` (instruction set, timing, pins, host protocol) and
`docs/specs/tape.md` (record format and recorder). A short form of the instruction set is the
[ISA quick reference](isa-quickref.md).

## Cores

Three identical cores, except that only core0 has the shadow unit (§1.3, §1.10, §2.1). Each: a 256x16 **program SRAM** (one IHP macro), one instruction per word,
8-bit PC, written only while halted and never read back (a CRC over accepted writes and a 32-bit design ID check it;
§2.2.1, §1.4); 16-bit **X, Y** (no flags), **ISR, OSR** (independent counters, thresholds, directions,
auto-push/pull), **timer T** with reload TR and power-of-two prescaler, **NCO** (§2.3–§2.6); 8x16 **TX and RX FIFOs**
(§2.11); **4 vpins** (input select, output and enable latches, open drain; §2.8); one zero-overhead loop and 64
configuration addresses (§2.2.3, §2.15). Non-stalling instructions take one cycle, taken jumps included; the wrap
takes none; a wait stalls without side effects, and with NOSTALL FIFO instructions flag UNDERRUN or OVERRUN instead.
The host starts, stops, steps and resets each core; a halted core freezes. Illegal words (0x0000 among them) halt and
report. Eight shared event flags. (§3.2, §4.1.2, §2.12, §2.16, §2.13, §2.10)

## Bit engine and NCO

NCO: 24-bit period in 16.8 fixed point, ticks ⌊P⌋ or ⌈P⌉ cycles apart (at most one cycle of jitter, no drift); a
`WAIT` with the anchor bit re-phases it, tick k at d + ⌈H + k·P⌉ (d: cycle the condition was met, H ≥ one cycle); a
tick during busy firmware is held pending; `OUTB`, `INB` take one cycle and never wait for a tick (§2.6, §7.3, §7.5). Bit engine,
between OSR/ISR and two vpins, acting at ticks: NRZI, stuffing, CRC of width 1 to 16 (all parameters configurable),
J/K/SE0 line states, per-edge clock recovery; UART parity is a width-1 CRC (§2.7, §6.1, §6.2; `fw/uart/uart_tx.s`).

## USB packet mode

A mode bit per core, on all three, fixes the USB low-speed **bit layer** (SYNC, NRZI, stuffing, CRC5, CRC16, EOP, a
false-SE0 filter, the PID register, CRC kept out of the FIFO); tokens, address match, handshakes and timeouts are
firmware; data toggles, retries and control requests are the host's. A bit is about 27 cycles at 40 MHz and needs work in each. Bit off: the
generic engine. A USB bit-layer accelerator, not protocol-neutral hardware. (§6.17, §6.12–§6.14, §1.7)

## Pins and host interface

13 inputs (`ui_in[4:0]`, `uio_in[7:0]`), each with a two-flop synchronizer (pad to core 2 cycles), selectable by any
vpin (§9.3, §9.4). Each `uo_out[6:0]` pin selects one of 20 sources (0, 12 vpins, ATTN, TRIG_OUT, FRAME, TRACE[3:0]),
each `uio[7:0]` one of 15; only the host writes selects (§9.5). Own push-pull outputs read back through a two-stage
delay: every change is visible exactly 3 cycles after the write, by either path (§1.5, §1.6). LISTEN: while `ui_in[4]`
is high (enabled at reset) no `uio` drives and `uo_out[6:0]` carries only instrument signals (§9.8). Host: SPI slave,
mode 0, SCK ≤ f_clk/8 (5 MHz at 40 MHz), oversampled; SCK `ui_in[7]`, CS_N `ui_in[6]`, MOSI `ui_in[5]`, MISO
`uo_out[7]` (§9.3); one command per frame (writes, core control incl. DRIVE/SHADOW, flags, `XFER` of up to 8 words
each way, reads, recorder control); reads change nothing inside the boundary, every change is a recorded operation;
CS_N and SCK held high shift out the 32-bit design ID (Appendix A.1, A.2, A.5; §1.5; §9.14).

## Ditto recorder

16-bit words: every change of the 13 synchronized inputs, every host operation, and **checkpoints** with a 32-bit MISR
over pad outputs and the three PCs; inputs of own push-pull pins are masked; every tape carries the **design ID**
(first 32 bits of the SHA-256 of the Hardcaml source) (tape.md §1.1, §2.3, §6, §7). **STREAM**: 1, 2 or 4 TRACE lines
plus FRAME on `uo_out`, a beat per 2^k cycles, k ≥ 1 on silicon (4 lines, k = 1, 40 MHz: 5.0 M words/s; tape.md §10).
**BOOT**: a 512x16 record SRAM read over SPI, about 0.1 s of an idle bus (tape.md §1.2, §8.5). Excess traffic gives an
OVERFLOW record where replay stops; tape.md §12 lists configurations that cannot overflow. Replay steps the Hardcaml
model with the record and reports the first checkpoint or pad-output mismatch (tape.md §13).

## Shadow mode

core0's **shadow unit**: in SHADOW mode the firmware runs unchanged, drives nothing, and each output action on a CHECK
pin predicts the bus 3 cycles later within early/late tolerances of 0–255 cycles. The **first divergence** (cycle,
core, PC, vpin, kind, levels, signed timing error) is latched; ATTN rises, TRIG_OUT pulses, the core may halt.
Predictions never wait, so timing equals a driving core's. LEARN takes unknown data from the bus; INIT aligns to a
peer that starts first (both in the RTL; FOLLOW specified, not built). The latch is inside the boundary, so a tape
replays a report's cause. (§8.1, §8.9, §8.10, §8.11; hw/README.md §2)

## Clock, reset, memories, hardened design

One clock, no gating, no scan chain; numbers specified for 50 and 40 MHz; hardened for **40 MHz** (`tt/info.yaml`;
§1.7). Reset asserts asynchronously, releases synchronously; boundary flip-flops also clear synchronously; program
SRAMs are scrubbed in 256 cycles (6.4 µs at 40 MHz), host answers BUSY meanwhile (§1.4, §2.2.1, §2.17). Four IHP SRAM
macros: three 256x16, one 512x16 (hw/README.md §1). Hardened: cells fill 51.55 % of the core area outside the macros;
timing closes at 25 ns at all three corners, worst setup +1.638 ns (slow), worst hold +0.049 ns (fast); estimated
power 9.09 mW, not measured ([Verification](verification.md#9-hardening-and-official-ci)).

## Repository map

The top level has the layout Tiny Tapeout expects: `info.yaml`, `src/`, `test/`, `docs/info.md`, the directories
`gds`, `lef` and `gl`, and `.github/workflows/`. Every other file keeps the path it has in the development repository, because
scripts and hashes name those paths. `INDEX.md` at the root lists where things are, topic by topic.

| Path | Contents |
|---|---|
| `hw/rtl/` | Hardcaml RTL of the chip |
| `hw/isa/` | the instruction encoding, shared by the RTL decoder and the assembler |
| `hw/gen/` | the generator that writes the Verilog |
| `tt/src/` | generated Verilog as the generator writes it, and the thin Tiny Tapeout wrapper; `tt/info.yaml`; hardening configuration in `tt/harden/` |
| `src/`, `info.yaml` | the Tiny Tapeout project at the root: the generated Verilog as hardened, with the design ID written, and the wrapper |
| `gds`, `lef`, `gl` | hardened layout, abstract and gate-level netlist, one file in each directory; their SHA-256 are in `docs/plans/w9/w10h/w10/tt_submission.sha256` |
| `fw/` | firmware: `uart/`, `spi/`, `i2c/`, `usb/` (designed for); `manchester/`, `smbus/`, `ssi/` (written after the freeze); `spi_slave/`, `i2s_tx/`, `dmx_tx/`, `nec/`, `wiegand/`, `quad/`, `pulse_capture/` (written before the freeze as limit probes); `lin/`, `onewire/`, `ps2/`, `mdio/`, `can/`, `ws2812/`, `jtag/`, `swd/` (draw candidates that were not drawn, written after the freeze); `em4305/`, `sdhost/`, `t55xx/`, `iec/`, `swim/`, `am230x/` (left by the census, written after the freeze); the host driver in `fw/host/` |
| `tools/asm/` | the assembler `pasm` |
| `tools/ditto/` | record, decode and replay on the reference model; `tools/ditto/rtl/` replays on the RTL |
| `tools/modelrun/` | runs the reference model from a script and writes a pin-level VCD |
| `tools/gd/` | the post-freeze checks: protocol draw, RTL-unchanged check, autonomy check |
| `model/` | the cycle-accurate reference model, written from the specification alone |
| `test/` | test benches, protocol judges (`test/judges/`), formal properties (`test/formal/`), vendored third-party judges (`test/vendor/`); at its top the Tiny Tapeout test (`Makefile`, `tb.v`, `test_protoemu_gl.py`) |
| `INDEX.md` | where the files are that keep a development path: per judge the profile, row lists and bench, the demonstrations, the two draws, the recordings the demonstrations replay, the harden reports |
| `docs/specs/` | `isa.md` and `tape.md` |
| `docs/public/` | this documentation |
| `env/` | pinned tool images |
