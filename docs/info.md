## How it works

protoemu is a programmable protocol emulator: three small cores run firmware that implements serial protocols (UART,
SPI, I2C and a low-speed USB device, each passing its tests on the RTL and the gate-level netlist) on twelve virtual
pins, which a crossbar maps onto `ui[4:0]`, `uo[6:0]` and `uio[7:0]`.

Each core has a 256-word program memory (IHP SRAM), two 16-bit registers, input and output shift registers, a
fractional-period bit-rate generator (NCO), 8-word transmit and receive FIFOs, and a bit engine with NRZI, bit
stuffing, a configurable CRC and a USB low-speed packet mode. Every instruction that does not wait takes one clock
cycle, and bit timing comes from the NCO, so pin timing is exact and predictable.

Firmware written after the design was frozen adds protocols it was not designed for. Three of them were picked by a
random draw or by a language model: an SSI absolute-encoder interface, a Manchester-coded protocol of our own, and an
SMBus target with PEC. Each passes its tests on the RTL and the gate-level netlist, with no host traffic while the
protocol runs.

The cores run independently, each its own program. Tests against the reference model run all three at once: on the
same USB traffic, and in one test as a UART transmitter, a UART receiver and an SPI master.

A host microcontroller controls the chip over SPI (mode 0, SCK up to f_clk/8): SCK = `ui[7]`, CS_N = `ui[6]`,
MOSI = `ui[5]`, MISO = `uo[7]`. It loads programs and configuration, starts, stops and single-steps the cores, and
exchanges data through the FIFOs.

Two features go beyond protocol emulation:

- **Ditto (record and replay).** The chip records every change of its synchronized inputs and every host operation,
  with periodic checksums of its outputs, either streamed out on up to five `uo` pins (TRACE[3:0], FRAME) or kept in
  a 512x16 on-chip memory and read back over SPI. A recording without overflow replays cycle by cycle in simulation of
  the chip's own source, with every internal signal visible.
- **Shadow mode (core0).** The same firmware that would drive a bus can instead watch a real one: it drives nothing,
  predicts each edge, and latches the first divergence (cycle, program counter, pin, early or late by how many
  cycles). The ATTN and TRIG_OUT outputs signal it.

While `ui[4]` is high (LISTEN, enabled at reset), the chip drives no `uio` pin and only instrument signals on
`uo[6:0]`, so it can be attached to a live bus safely. The design is clocked at 40 MHz.

Full documentation: the README, the ISA reference and the record-format specification in the project repository.

## How to test

**Board settings** (Tiny Tapeout demo board; expected from the board firmware and schematic, not verified on
hardware). Project section of the board's `config.ini`:

```
mode = ASIC_RP_CONTROL
start_in_reset = yes
clock_frequency = 40000000
ui_in = 0b01010000
uio_oe_pico = 0b00000000
```

This sets SCK = 0, CS_N = 1, MOSI = 0 and LISTEN = 1, makes every RP2350 `uio` pin an input (the chip owns `uio`), and
holds reset until the driver releases it. The DIP switches of `ui[7:5]` must be OFF. The RP2350's hardware SPI cannot
reach these pins, so the host SPI uses PIO.

**1. Identity walk (no SPI protocol needed).** With CS_N high, set SCK high and wait at least 8 clock cycles; MISO now
shows bit 31 of the 32-bit design ID. Then repeat 31 times: MOSI high, wait at least 8 cycles, read MISO (the next
bit), MOSI low, wait at least 4 cycles. Finally set SCK low. The 32 bits must equal the design ID of this build:
**0x443C9DAA**. This shows that the clock, reset, the SPI input pins and MISO work.

**2. Load and run firmware.** The host driver (`fw/host/hostif.py`, runs under MicroPython) needs one function that
exchanges a list of bytes over SPI with CS_N held low. It loads a program and its configuration, maps the pins with
the crossbar, starts the core and releases LISTEN. When the project is deselected, Tiny Tapeout powers it down and
its state is lost. After it is selected again, load the program and the configuration again.

The driver, the word formats of the UART, SPI and I2C firmware
(`fw/host/words.py`) and the board settings above (`fw/host/config.ini`) are in the repository. A script for the
RP2350 that provides the SPI function through PIO is not: none was written, and nothing was run on a board. The
tutorial (`docs/public/new-protocol-tutorial.md`, section 5) has a complete host script for one protocol, run
against a simulated chip only.

**3. Record and replay.** Not done on hardware. In simulation the chip's recordings are decoded and replayed by the
tools in `tools/ditto/`; the host driver has the recorder commands and the read-back of a BOOT-mode recording.
`test/rec/deframe.py` rebuilds the words of a streamed recording from a pin log with one sample per clock cycle, as
the simulation writes it. Nothing in the repository reads the capture file of a logic analyzer.

## External hardware

- None for the identity walk.
- For protocol tests, the device to talk to, on `uio` pins for bidirectional or open-drain lines. I2C needs external
  pull-up resistors strong enough to overcome the RP2350's internal pull-downs on the shared pins. When the RP2350
  itself is the peer, the Tiny Tapeout recommended pins apply (UART RX `ui[3]`, TX `uo[4]`; I2C SCL `uio[2]`, SDA
  `uio[3]`); its hardware I2C cannot be used on those two `uio` pins, so it needs PIO or software I2C.
- For streamed recordings, a logic analyzer on TRACE and FRAME (up to five `uo` pins).
- On the demo board every `uo` pin also drives a 7-segment display segment through a jumper; MISO drives the decimal
  point (jumper JP9). Opening the jumpers removes that load.
- Low-speed USB: a connector and line conditioning. No circuit for them is given or was tested; USB electrical
  characteristics are outside the design.
