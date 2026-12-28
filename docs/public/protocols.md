# Protocols

Every protocol is one or two firmware programs, each for one core, plus a short host plan. The chip is the same
frozen RTL for all of them. This page lists each protocol: what is covered, what is not, which specification was
read, which decoder judges it, and what limits were found.

Terms used below:

- **RTL** is the generated Verilog of the chip with the IHP SRAM simulation models.
- **Gate level** is the hardened netlist, simulated without delays. It shows function and unknown values only.
  Timing comes from static timing analysis, at 40 MHz.
- **Words** are 16-bit instruction words. A core holds 256.
- **Replay** is the number of mismatches when the recorded runs are replayed on the chip's source
  ([Ditto](ditto.md)).

Both the RTL and the gate-level runs are driven through the real SPI host interface and judged from the pin
waveforms. Only what is verified today is listed.

## Evidence tiers

- **A, the full standard.** Third-party judges where they exist, calibration rows that must fail, every row on the
  RTL and at gate level, every row recorded and replayed. Seven protocols: the four the chip was designed for, and
  the three written after the RTL freeze, which also pass the autonomy check
  ([how they were chosen and checked](post-freeze.md)).
- **B, written before the freeze as probes of the chip's limits.** Judged on the RTL by judges whose authors did not
  see the firmware; one gate-level row each; recorded and replayed. Firmware lines changed after the freeze are
  listed.
- **C, candidates of the draw that were not drawn.** Firmware written after the freeze, each in the role fixed
  before the draw. Evidence as tier B.
- **D, left by a census of a third-party decoder library.** Rules written beforehand were applied to all 111
  decoders of the library; six protocols remained, and a public beacon fixed their order. Evidence as tier B.

The method for tiers B and C is in [post-freeze.md, section 6](post-freeze.md#6-tiers-b-and-c); the census is in
[section 7](post-freeze.md#7-tier-d-a-census-of-a-decoder-library).

Counts today. Tier B: eight programs, all with a result. Seven of them serve six protocols, and one of the six,
SPI, is already in tier A. The eighth, pulse-width capture, has no outside specification and is not counted as a
protocol. Tier C: eight protocols, all with a result. Tier D: six protocols, all with a result.

That gives 26 protocols with a result: 7 in tier A, 5 more in tier B, 8 in tier C and 6 in tier D.

A result below means that the firmware passes its judge's rows. It does not mean that the chip complies with the
standard. For tier B and for six protocols of tier C (LIN, 1-Wire, PS/2, MDIO, CAN, WS2812), list adequacy was not
measured. Second testers attacked the checks, and no tester ran wrong chips of their own over all mandatory rows.
For JTAG, SWD and the six tier D protocols it was measured, and wrong chips escaped. The ratios and the escapes
are in [post-freeze.md, section 6.7](post-freeze.md#67-judges-whose-row-lists-are-measured).

## All protocols

| Tier | Protocol | Role | Firmware | Words | Judge (third party) | RTL rows | Gate level | Replay |
|---|---|---|---|---|---|---|---|---|
| A | UART | transmit and receive | `fw/uart/uart_tx.s`, `fw/uart/uart_rx.s` | 46, 31 | sigrok, cocotbext-uart | 119 of 119 | 119 of 119 | 0 |
| A | SPI | master | `fw/spi/spi_master.s` | 77 | sigrok | 40 of 40 | 40 of 40 | 0 |
| A | I2C | master and slave | `fw/i2c/i2c_master.s`, `fw/i2c/i2c_slave.s` | 64, 69 | sigrok, cocotbext-i2c | 62 of 62 | 62 of 62 | 0 |
| A | USB low speed | device, on one core | `fw/usb/usb_device.s` | 106 | sigrok; ValentyUSB for stimulus | 90 of 90 | 90 of 90 | 0 |
| A | Manchester (drawn) | receives frames and replies | `fw/manchester/manchester.s` | 76 | sigrok `ook`, an independent decoder | 12 of 12 | 12 of 12 | 0 |
| A | SMBus with PEC (drawn) | target | `fw/smbus/smbus_target.s` | 227 | sigrok `i2c` | 19 of 19 | 19 of 19 | 0 |
| A | SSI (off-list) | absolute encoder | `fw/ssi/ssi_encoder.s` | 32 | sigrok `spi`, cocotbext-spi master | 8 of 8 | 8 of 8 | 0 |
| B | SPI slave | slave, modes 0 and 3 | `fw/spi_slave/spi_slave.s` | 26 | sigrok `spi`, cocotbext-spi master | 8 of 8 | 1 of 1 | 0 |
| B | I2S | transmitter, bus master | `fw/i2s_tx/i2s_tx.s` | 34 | sigrok `i2s` | 6 of 6 | 1 of 1 | 0 |
| B | DMX512 | transmitter | `fw/dmx_tx/dmx_tx.s` | 29 | sigrok `dmx512` | 6 of 6 | 1 of 1 | 0 |
| B | NEC infrared | transmitter and receiver | `fw/nec/nec_tx.s`, `fw/nec/nec_rx.s` | 65, 46 | sigrok `ir_nec` | 4 of 4, 5 of 5 | 1 of 1, 1 of 1 | 0 |
| B | Wiegand | receiver | `fw/wiegand/wiegand_rx.s` | 12 | sigrok `wiegand`, on the stimulus | 5 of 5 | 1 of 1 | 0 |
| B | Quadrature encoder | x4 counter | `fw/quad/quad_cnt.s` | 25 | sigrok `graycode`, on the stimulus | 4 of 4 | 1 of 1 | 0 |
| B | Pulse-width capture | input capture | `fw/pulse_capture/pulse_capture.s` | 10 | none: the program's own contract | 3 of 3 | 1 of 1 | 0 |
| C | LIN 2.2A | slave, publisher | `fw/lin/lin_slave.s` | 62 | sigrok `uart` and `lin` | 12 of 12 | 1 of 1 | 0 |
| C | 1-Wire | slave, standard speed | `fw/onewire/onewire_slave.s` | 91 | sigrok `onewire_link` and `onewire_network` | 10 of 10 | 1 of 1 | 0 |
| C | PS/2 | device | `fw/ps2/ps2_device.s` | 170 | sigrok `ps2` | 13 of 13 | 1 of 1 | 0 |
| C | MDIO clause 22 | PHY | `fw/mdio/mdio_phy.s` | 108 | sigrok `mdio` | 12 of 12 | 1 of 1 | 0 |
| C | CAN 2.0A | transmit node, single master | `fw/can/can_tx.s` | 96 | sigrok `can` | 18 of 18 | 1 of 1 | 0 |
| C | WS2812B | forwarding pixel | `fw/ws2812/ws_pixel.s` | 37 | sigrok `rgb_led_ws281x` | 15 of 15 | 1 of 1 | 0 |
| C | JTAG | TAP with IDCODE and BYPASS | `fw/jtag/jtag_tap.s` | 99 | sigrok `jtag` | 49 of 49 | 1 of 1 | 0 |
| C | SWD | target, debug port only | `fw/swd/swd_dp.s` | 173 | sigrok `swd` | 65 of 65 | 1 of 1 | 0 |
| D | EM4305 | reader, commands to the tag | `fw/em4305/em4305_reader.s` | 61 | sigrok `em4305` | 34 of 34 | 1 of 1 | 0 |
| D | SD card | host, card identification | `fw/sdhost/sd_host.s` | 160 | sigrok `sdcard_sd` | 25 of 25 | 1 of 1 | 0 |
| D | T55xx | reader, downlink | `fw/t55xx/t55xx_reader.s` | 60 | sigrok `t55xx` | 32 of 32 | 1 of 1 | 0 |
| D | Commodore serial bus | controller | `fw/iec/iec_ctrl.s` | 107 | sigrok `iec` | 18 of 18 | 1 of 1 | 0 |
| D | SWIM | device, low-speed format | `fw/swim/swim_dev.s` | 188 | sigrok `swim` | 41 of 41 | 1 of 1 | 0 |
| D | AM2302 | sensor | `fw/am230x/am_sensor.s` | 134 | sigrok `am230x` | 21 of 21 | 1 of 1 | 0 |

Every judge also runs checks written from the specification; they are named as such in each entry below. For tiers
B, C and D the gate-level cell holds one row per program, not every row, and the replay cell is for that row.

## Effort per protocol added after the freeze

One row per program written after the freeze. "RTL runs" counts runs on the RTL after the program was green on the
reference model, until every row listed at the time passed. Engineering time is not recorded. For JTAG, SWD and
tier D the lists grew afterwards, and the unchanged programs passed the final lists. Totals are in
[post-freeze.md, section 6.9](post-freeze.md#69-what-it-took-to-add-a-protocol).

| Tier | Program | Words | Cores | What the host supplies during a run | RTL runs | Changed after an RTL result |
|---|---|---|---|---|---|---|
| A | Manchester | 76 | 1 | nothing; the reply is encoded on chip | 2; the first ran no row | no |
| A | SMBus with PEC | 227 | 1 | the data bytes of a read; the PEC is computed on chip | 2 | yes, 2 words |
| A | SSI encoder | 32 | 1 | the position, as two words | 2; the first ran no row | no |
| C | LIN slave | 62 | 1 | the response bytes and their checksum | 2 | no |
| C | 1-Wire slave | 91 | 1 | the ROM code and the scratchpad, CRC bytes included | 1 | no |
| C | PS/2 device | 170 | 1 | the bytes to send, one per word | 2 | no |
| C | MDIO PHY | 108 | 1 | nothing; the transmit FIFO is not used | 1 | no |
| C | CAN transmit node | 96 | 1 | identifier and length in one word, then two data bytes per word; no CRC, no stuff bit | 1 | no |
| C | WS2812 forwarding pixel | 37 | 1 | nothing; the host pushes no word | 1 | no |
| C | JTAG TAP | 99 | 1 | nothing; the IDCODE is a constant of the program | 1, on the first list | no |
| C | SWD target | 173 | 1 | nothing; the DPIDR value is a constant of the program | 1, on the first list | no |
| D | EM4305 reader | 61 | 1 | per command: the bit count, the bits with their parities, the pause | 2 | no |
| D | T55xx reader | 60 | 1 | per command: the bit count, the bits, the pause | 2 | no |
| D | SD host | 160 | 1 | one word: the low 12 bits of the CMD8 argument | 1 | no |
| D | Serial-bus controller | 107 | 1 | up to 8 words, each one byte with five tag bits | 2 | yes, once |
| D | SWIM device | 188 | 1 | the memory: one word for each byte the chip has to send | 1, on the first list | no |
| D | AM2302 sensor | 134 | 1 | two words per read, humidity and temperature; the checksum is computed on chip | 1, on the first list | no |

For the eight tier B programs, written before the freeze, the number of RTL runs is not recorded. Three of them were
changed after the judges' first runs; the lines are listed in
[post-freeze.md, section 6.4](post-freeze.md#64-firmware-lines-changed-after-the-freeze-tier-b).

## Tier A: designed for

Calibration rows, which must go red, behave as required on the RTL: 40 for UART, SPI and I2C together, and 74 for
USB. Evidence for all four: [Verification, section 2](verification.md#2-protocols-on-the-rtl-and-at-gate-level).

### UART

- **Role and firmware.** Transmit (`fw/uart/uart_tx.s`, 46 words) and receive (`fw/uart/uart_rx.s`, 31 words).
- **Covered.** 5–9 data bits; parity none, odd or even; 1 or 2 stop bits; 9,600, 115,200, 1 M and 3 M baud. Peer bit
  time off by ±2 %; chip clock 50 and 40 MHz in simulation.
- **Result.** 119 of 119 rows on the RTL and at gate level.
- **Limits found.** 19 rows are tested as bursts only: their sustained data rate exceeds what the SPI host link
  can carry. Two of them fail the sustained check and pass by the burst check, on the RTL and at gate level. At the
  slower reference clocks of the specification (33 and 25 MHz) the 3 Mbaud formats with parity lack sampling margin
  ([the finding](verification.md#3-record-and-replay-ditto)).

### SPI master

- **Role and firmware.** Master (`fw/spi/spi_master.s`, 77 words).
- **Covered.** Modes 0–3; MSB or LSB first; 8- or 16-bit words; SCK at f_clk/8 (the maximum), f_clk/9 and f_clk/16.
- **Result.** 40 of 40 rows on the RTL and at gate level.

### I2C master and slave

- **Role and firmware.** Master (`fw/i2c/i2c_master.s`, 64 words) and slave (`fw/i2c/i2c_slave.s`, 69 words).
- **Master covered.** 100 and 400 kHz; START, STOP, repeated START; 7-bit addresses; read and write; ACK and NACK;
  clock stretching with timeout; multi-byte transfers.
- **Slave covered.** Address from a register; received bytes to the RX FIFO, sent bytes from the TX FIFO; stretches
  SCL while it has nothing to send.
- **Result.** 62 of 62 rows, master and slave together, on the RTL and at gate level.
- **Reaction.** In the autonomy check the slave reacts after 1.98 bit times at 400 kHz and 1.975 at 100 kHz, with no
  host traffic.

### USB low-speed device

- **Role and firmware.** Device on one core (`fw/usb/usb_device.s`, 106 words).
- **Covered.** IN→DATA, IN→NAK, DATA→ACK, SETUP always acknowledged, no reply to CRC or stuffing errors, nothing
  sent after a keep-alive; host bit rate −1.5 %, 0, +1.5 %.
- **Result.** 90 of 90 rows on the RTL and at gate level. On the RTL the device starts its reply 3.009–3.038 bit
  times after the host's end of packet at 40 MHz; the allowed window is 2 to 7.44 bit times. In the autonomy check
  it reacts after 6.04 bit times.
- **What is hardware and what is firmware.** The USB bit layer (NRZI, bit stuffing, the two CRCs, SYNC and EOP) is a
  mode of each core's bit engine. Everything above it (token decoding, address match, handshakes, timeouts) is
  firmware; the host sets the data toggle and repeats a failed packet. With the mode bit off, the same engine is a generic serializer with configurable NRZI, stuffing, CRC
  (width up to 16, any polynomial) and clock recovery. See [architecture](architecture.md#usb-packet-mode).
- **Not covered.** Bus reset, STALL, NAK flow control on OUT, DATA2, transaction timeouts. Control requests are
  answered by the host microcontroller, not by the chip.

## Tier A: written after the freeze

The full statement for these three, with the procedure, the rows and the draw record, is in
[post-freeze.md](post-freeze.md). Each judge is in this repository: its code under `test/judges/gd_manchester/`,
`test/judges/gd_smbus/` and `test/judges/gd_ssi/`, and its profile at `docs/plans/w11/judge-manchester/PROFILE.md`,
`docs/plans/w11/judge-smbus/PROFILE.md` and `docs/plans/w11/judge-ssi/PROFILE.md`, with the row lists and the
bench beside it. The judges of tiers B, C and D are laid out the same way; `INDEX.md` at the root lists them.

The result records of all tiers and the raw outputs of the development runs are kept in the development
repository and can be shown on request.

### Manchester

- **Role and firmware.** Receives 17-bit frames at 100 kbit/s on one line and answers each valid frame on another
  (`fw/manchester/manchester.s`, 76 words).
- **Specification read.** The line code is standard; the convention source read is Microchip application note
  AN2371, §2.2. The IEEE 802.3 text itself was not read. The frame and the reply rule are this project's own.
- **Judge.** sigrok `ook` decoder in Manchester mode, an independent decoder, and timing and content checks from the
  protocol definition.
- **Covered.** Data bytes 0x00, 0xFF, 0xA5 and 0x3C; a wrong parity bit; frames cut after 5 and after 12 bits. The
  other device's bit rate 2 % slow and 2 % fast; three frames back to back.
- **Not a published protocol.** It is not DALI or any other published protocol.
- **Result.** 12 of 12 on the RTL and at gate level; reaction after 3.5 bit times.

### SMBus with PEC

- **Role and firmware.** Target at 100 kHz with a 7-bit address (`fw/smbus/smbus_target.s`, 227 words).
- **Specification read.** SMBus 3.3.1.
- **Judge.** sigrok `i2c` decoder, and PEC, sequence and timing checks from the specification.
- **Covered.** Write Byte, Write Word, Read Byte, Read Word and Receive Byte, each with and without PEC; a wrong PEC
  answered with a NACK; messages to another address; a write address after a repeated START.
- **Not covered.** Quick Command, Send Byte, Process Call, block transfers and the 32- and 64-bit protocols, ARP,
  Host Notify, Alert, general call, the timeout tTIMEOUT, the 400 kHz and 1 MHz classes.
- **Limits found.** No clock stretching: if the host falls behind, bytes are dropped or repeated and a flag is set.
  The NACK of a wrong PEC is only encouraged by the specification; this project requires it.
- **Result.** 19 of 19 on the RTL and at gate level; reaction after 1.0725 bit times.

### SSI

- **Role and firmware.** Absolute encoder, 24-bit binary position, master clock 500 kHz
  (`fw/ssi/ssi_encoder.s`, 32 words).
- **Specification read.** SICK's SSI interface description. SSI has more than one vendor description; the rows
  follow SICK's.
- **Judge.** sigrok `spi` decoder, an unmodified third-party SPI master model (cocotbext-spi) as the master, and
  checks from the specification.
- **Covered.** One read; three reads back to back at the minimum pause; positions with the MSB 0 and 1, all zeros,
  all ones.
- **Not covered.** Extra or missing clocks, a read that starts during the 20 µs after a read, error bits, Gray code,
  the synchronous mode, other clock rates, cable-delay compensation.
- **Limits found.** The host pushes a position as two words; a push during a read can tear the two halves, so the
  host pushes only between reads.
- **Result.** 8 of 8 on the RTL and at gate level; reaction after 0.55 bit times.

## Tier B: written before the freeze

These programs were written before the freeze to find what the instruction set cannot do. The judges came after the
freeze. Pulse-width capture is a measuring function without an outside specification: it is listed here and is not
counted as a protocol. Three programs were changed after the freeze; the table of changes is in
[post-freeze.md, section 6](post-freeze.md#6-tiers-b-and-c).

### SPI slave

- **Role and firmware.** Slave with chip select, modes 0 and 3, 8-bit words, MSB first
  (`fw/spi_slave/spi_slave.s`, 26 words; 19 before the freeze).
- **Specification read.** Motorola *SPI Block User Guide* S12SPIV2/D V02.07, and the SPI timing tables of the
  *MC9S12DP256B Device User Guide* V02.15.
- **Judge.** sigrok `spi` decoder, with an unmodified cocotbext-spi master as the other device. Checks written from
  the specification: MISO stable 25 ns before each sample edge, each bit held until the next shift edge, MISO
  released within half an SCK period after chip select rises.
- **Covered.** Both modes at 1 MHz; transfers of 1, 4 and 7 bytes; all-zero and all-one bytes. Both modes at the
  limit, SCK = f_clk/12 (3.333 MHz); a host that supplies too few bytes; more bytes than the receive FIFO holds.
- **Not covered.** Modes 1 and 2; several bytes in one chip-select assertion in mode 0; chip select rising inside a
  byte.
- **Limits found.** SCK at most f_clk/12; chip select at least 6 cycles before the first edge. The host pushes the
  next transfer's bytes only after it has read the previous transfer's end marker. An empty transmit FIFO sends 0xFF
  and sets UNDERRUN; a full receive FIFO drops bytes and sets OVERRUN.
- **Result.** 8 of 8 rows on the RTL; the gate-level row passes; both replays of that row (14,421 cycles each)
  without a mismatch. Not judged: how long the output is held after the last sample edge of a mode-0 byte.

### I2S transmitter

- **Role and firmware.** Bus master, Philips format, stereo, 16-bit samples, no master clock output
  (`fw/i2s_tx/i2s_tx.s`, 34 words; 31 before the freeze).
- **Specification read.** Philips *I2S bus specification*, February 1986, revised June 5, 1996.
- **Judge.** sigrok `i2s` decoder. Checks written from the specification: word select changes one clock before the
  MSB; data and word select change within 0.8 of a clock period after a rising edge. Clock high and low each last at
  least 0.35 of the period; the mean bit clock is within ±0.1 % of the nominal.
- **Covered.** 48 kHz with 16 samples streamed past the FIFO depth, extreme sample values, a single frame; 44.1 kHz;
  a host underrun; the limit row at a bit clock of f_clk/8 (156.25 kHz sample rate).
- **Limits found.** The host sets the bit-clock period. At 48 kHz each bit-clock half period is 13 or 14 cycles.
  An empty FIFO sends a zero sample and sets UNDERRUN.
- **Result.** 6 of 6 rows on the RTL; the gate-level row passes; both replays (18,320 cycles each) without a
  mismatch. A known false alarm of the judge: a bus that stops with the bit clock high right after the last
  word-select change is called wrong, because the third-party decoder waits for one more falling edge. This
  firmware does not stop that way.

### DMX512 transmitter

- **Role and firmware.** Controller (`fw/dmx_tx/dmx_tx.s`, 29 words, unchanged since before the freeze).
- **Specification read.** ANSI E1.11-2008 (R2018), *USITT DMX512-A*.
- **Judge.** sigrok `dmx512` decoder, one packet at a time. Checks written from the specification: BREAK at least 92
  µs, mark after break at least 12 µs, bit time 3.92–4.08 µs, break to break at least 1,204 µs, slot format 8N2.
- **Covered.** A nominal packet; two packets; a packet with the start code only; 513 slots at 250 kbaud (the
  limit); the alternate start code 0x17; a host pause inside a packet.
- **Limits found.** The sigrok decoder is read at a sample rate of 38.46 MHz, not 40 MHz: at 40 MHz it loses the
  slot framing when slots follow each other without a gap, which the standard allows. A line bit of 3.92 to 3.98 µs
  with no gap would be a false failure in that decoder, never a false pass.
- **Result.** 6 of 6 rows on the RTL; the gate-level row passes; both replays (39,284 cycles each) without a
  mismatch. No row reaches the upper bounds of 1 s.

### NEC infrared transmitter and receiver

- **Role and firmware.** Transmitter with a 38 kHz carrier made on chip (`fw/nec/nec_tx.s`, 65 words; 62 before the
  freeze), and receiver behind an infrared receiver module (`fw/nec/nec_rx.s`, 46 words, unchanged).
- **Specification read.** Vishay *Data Formats for IR Remote Control* (80071, Rev. 2.3) and Renesas AN-1184. The NEC
  uPD6121 data sheet could not be fetched and was not read.
- **Judge.** sigrok `ir_nec`. For the transmitter it reads the raw LED pin with its own carrier detection. For the
  receiver it decodes the stimulus, and the chip's records must equal it. Checks written from the sources: carrier
  period within ±5 %, duty between about 1/4 and 1/3, leader, bit and repeat timings within ±5 %, and at least
  534.375 µs of darkness between two queued transmissions.
- **Covered.** Transmit: a frame with a repeat after 108 ms; all-zero and all-one fields; a frame and a repeat
  queued together. Receive: time scales 0.92, 1.00 and 1.08; a broken frame followed by a good one.
- **Limits found.** The ±5 % tolerance is the judge's, taken from the sigrok decoder; the sources give nominal
  values only. The host computes the inverted address and command bytes and times the 108 ms period. The gate-level
  rows use a lone repeat code, because a full frame does not fit the 500,000-cycle budget. The receiver's gate-level
  row runs at time scale 0.96; the nominal receive rows run on the RTL only.
- **Result.** Transmitter: 4 of 4 rows on the RTL; receiver: 5 of 5. One gate-level row each passes, and both
  replays of each (498,996 and 489,192 cycles) are without a mismatch. The receiver's rows at nominal timing ran on
  the RTL only; its gate-level row runs at 0.96 of nominal. The judge's first version passed an LED held on without
  a carrier; two carrier checks were added
  ([post-freeze.md, section 6.6](post-freeze.md#66-how-these-judges-were-tested)).

### Wiegand receiver

- **Role and firmware.** Receiver; the card reader is the other device (`fw/wiegand/wiegand_rx.s`, 12 words,
  unchanged).
- **Specification read.** Farpointe Data *Wiegand Data Format* (01546-002, Rev. 1.1), which quotes SIA AC-01. SIA
  AC-01 itself was not read first-hand.
- **Judge.** sigrok `wiegand` decodes the stimulus; the chip's records must equal the frames sent.
- **Covered.** A 26-bit frame; 26 zeros; 26 ones; a frame with a parity error, reported as received. The shortest
  pulse (20 µs) and interval (200 µs) with frames of 1, 16, 17, 32 and 37 bits; the slowest interval (20 ms).
- **Not covered.** Overlapping pulses on the two data lines: no reaction is defined, and none is tested.
- **Limits found.** The chip does not check parity; the host does. The host sets the frame-end timeout.
- **Result.** 5 of 5 rows on the RTL; the gate-level row passes; both replays (353,172 cycles each) without a
  mismatch. The SIA AC-01 standard was not read first-hand; the values come from a vendor's quotation of it.

### Quadrature encoder counter

- **Role and firmware.** x4 counter (`fw/quad/quad_cnt.s`, 25 words, unchanged).
- **Specification read.** The data sheet of a quadrature decoder IC, Avago/Broadcom HCTL-2032 (AV02-0096EN).
- **Judge.** sigrok `graycode` counts the stimulus; the differences between the chip's counter reads must equal
  the differences of that count.
- **Covered.** 100 steps up and 40 down at 10 µs per transition; a wrap below the start value; dither on one line.
  The limit of 4 cycles (100 ns) per transition over a net 77,500 counts; an illegal double step.
- **Limits found.** The counter has 16 bits and wraps; the host must read it at least once per 32,768 counts and
  keep the high part. A double step raises no error flag and is not compared.
- **Result.** 4 of 4 rows on the RTL; the gate-level row passes; both replays (72,804 cycles each) without a
  mismatch. Reads across an illegal double step are not compared.

### Pulse-width capture

- **Role and firmware.** Input capture (`fw/pulse_capture/pulse_capture.s`, 10 words, unchanged).
- **Specification read.** None exists. The rows check the program's own stated contract, and the check is named an
  author contract. No third-party decoder is used.
- **Covered.** Ten levels from 1 µs to 100 µs; an input that is low at the start; a level long enough to wrap; a
  host that does not read, so that the FIFO overflows.
- **Limits found.** Firmware cannot read a timer, so a counting loop times each level: resolution 2 cycles, ±1
  count. A level longer than 65,535 counts (3.28 ms) wraps. A full receive FIFO drops widths and sets OVERRUN.
- **Result.** 3 of 3 rows on the RTL; the gate-level row passes; both replays (22,716 cycles each) without a
  mismatch. The overflow row ran on the RTL only. The contract is the author's own.

## Tier C: candidates that were not drawn

### LIN slave

- **Role and firmware.** LIN 2.2A slave that publishes unconditional frames: on a header with one of its identifiers
  it sends the data and the checksum (`fw/lin/lin_slave.s`, 62 words).
- **Specification read.** LIN Specification Package, Revision 2.2A.
- **Judge.** sigrok `uart` and `lin` decoders; checks written from the specification: byte format, checksum, bit
  rate within ±1.5 %, response not before the end of the header, response length, silence everywhere else.
- **Covered.** Frames of 1, 2 and 8 data bytes; two published frames among frames of other nodes; identifier parity
  errors. A false break of 9 bit times; a wrong sync byte; a collision during the response, which the chip must
  detect and abort. The classic checksum of identifier 0x3D; 20,000 bit/s; a slow and a fast master.
- **Not covered.** Sleep and wake-up, event-triggered and sporadic frames, diagnostics transport, subscribing, node
  configuration, a master break during the response.
- **Limits found.** The host computes the checksum. The chip answers only the identifier of the next queued
  response, so the host queues responses in the order of the master's schedule.
- **Two rules are this project's.** The response must start within 8 bit times of the start of the identifier's last
  parity bit: stricter than LIN, and the bound fixed for this candidate before the draw. After a wrong sync byte the chip stays
  silent: LIN 2.2A does not say this in so many words.
- **Result.** 12 of 12 rows on the RTL; the gate-level row passes; both replays (227,273 cycles each) without a
  mismatch. A break inside a response is never sent.

### 1-Wire slave

- **Role and firmware.** Slave at standard speed, the only slave on the bus (`fw/onewire/onewire_slave.s`, 91
  words).
- **Specification read.** Maxim DS18B20 data sheet (REV 042208) and Maxim Application Note 126.
- **Judge.** sigrok `onewire_link` and `onewire_network` decoders. Checks written from the data sheet: the presence
  pulse starts 15–60 µs after the reset ends and lasts 60–240 µs. A read-0 holds the line at least 15 µs and
  releases it within 60 µs. CRC-8 of the ROM code and the scratchpad.
- **Covered.** Read ROM, Skip ROM, Match ROM with the right and with a wrong code, a command out of order, a reset
  in the middle of a transaction. Three timing profiles: nominal, the specification's minimums, its maximums.
- **Not covered.** Search ROM, Alarm Search, overdrive, Convert T, Write and Copy Scratchpad, Recall E², Read Power
  Supply, parasite power, more than one slave.
- **Limits found.** The ROM code and the scratchpad, CRC bytes included, are host data. In the fastest read slot
  the chip has 1 µs (40 cycles) to start pulling the line. A low of 120 to 180 µs is taken as a write-0, not a reset.
- **Result.** 10 of 10 rows on the RTL; the gate-level row passes; both replays (267,497 cycles each) without a
  mismatch. The tenth row was added after a second tester found that the judge failed a right chip: a reset that
  cuts a read where a 0 bit is due. That row ran on the RTL only.

### PS/2 device

- **Role and firmware.** The device side of the link: keyboard or auxiliary device (`fw/ps2/ps2_device.s`, 170
  words).
- **Specification read.** IBM *Personal System/2 Hardware Interface Technical Reference*, May 1988.
- **Judge.** sigrok `ps2` decoder, frame by frame; checks of sequence, timing and line drive written from the
  reference.
- **Covered.** Bytes to the host; host commands with replies; a parity error and framing errors from the host, each
  answered by the chip's own Resend byte (0xFE). A host that inhibits the clock; a host request while a byte waits;
  a byte interrupted by the host and sent again; clock half periods of 32, 40 and 48 µs.
- **Not covered.** The keyboard and mouse command set: those bytes come from the host microcontroller.
- **Limits found.** Where the reference gives no number, the profile states its own reading: the timing of the
  line-control bit, the pause after a frame, the Resend after a parity error, and the 100 µs abort interval. A host
  error frame that arrives while an interrupted byte is waiting replaces that byte by the Resend; the byte is lost.
- **A fault found in the judge.** The first RTL run failed one row. The cause was the judge's own host model, which
  did not make the framing error the row describes when the parity bit was 1. The model was fixed, with a
  calibration case that fails on the old model; the row and the firmware did not change.
- **Result.** 13 of 13 rows on the RTL; the gate-level row passes; both replays (170,875 cycles each) without a
  mismatch. The judge does not compare the bits that the host drove with the row.

### MDIO clause 22 PHY

- **Role and firmware.** The managed device with registers 0 to 3 (`fw/mdio/mdio_phy.s`, 108 words).
- **Specification read.** TI DP83848 data sheet (SNLS266E) for the frame and the registers, and IEEE 802.3
  Interpretation 2-07/02. IEEE 802.3 clause 22 itself was not read first-hand. Two values taken from it rest on
  secondary sources and are unverified: the output delay of 0–300 ns and the maximum clock of 2.5 MHz.
- **Judge.** sigrok `mdio` decoder; checks of bits, timing and line drive written from the sources.
- **Covered.** Reads of the identifier and status registers; a write to the control register and its read-back;
  writes to read-only registers; frames to other addresses. A clock of 2.5 MHz; a clock with pauses of 20–50 µs
  inside a frame; invalid frames (a clause 45 start, opcodes 00 and 11).
- **Not covered.** Preamble suppression, frames with fewer than 32 preamble bits, registers 4 to 31, a write with a
  wrong turnaround, PHY address 0.
- **Limits found.** The chip changes its output 75–100 ns after the clock edge, before pad delays. That is inside
  0–300 ns. It cannot meet the 0–30 ns that the DP83848 data sheet gives for that product.
- **Result.** 12 of 12 rows on the RTL; the gate-level row passes; both replays (32,105 cycles each) without a
  mismatch. There is no row with a short preamble.

### CAN transmit node

- **Role and firmware.** A single transmit node that checks the acknowledge slot: CAN 2.0A data frames with an
  11-bit identifier and 0 to 8 data bytes (`fw/can/can_tx.s`, 96 words).
- **Specification read.** Bosch *CAN Specification 2.0* (1991), Part A. ISO 11898-1 was not read.
- **Judge.** sigrok `can` decoder; checks of frame bits, stuffing, bit timing and the reaction written from the
  specification. The decoder of this version does not verify the CRC; the judge computes it with its own code.
- **The chip's own work.** Frame bits, the CRC, bit stuffing, bit timing, the acknowledge check, the error flag,
  and one host record per frame. The host cannot hand over a CRC: the judge fails a plan that carries one.
- **Covered.** Frames of 0, 1, 2, 4 and 8 data bytes; 15 and 16 stuff bits; a stuff bit after the last data bit
  and after the last CRC bit. A frame without acknowledge: an error flag of 6 dominant bits at the next bit, alone
  on the bus and with a receiver's flag on top. A late acknowledge; a dominant glitch too short to count; three
  frames queued; a frame queued behind an error flag. 500 kbit/s, with rows at 1 Mbit/s and 125 kbit/s.
- **Not covered.** Arbitration, reception, remote, extended and overload frames, bit-error and form-error
  detection, error counters, automatic retransmission: the host queues the frame again. No transceiver.
- **Limits found.** One transmitter only. The acknowledge slot is sampled at 82.5 %, 78.75 % and 75.9 % of the bit
  at 1000, 500 and 125 kbit/s; the allowed range is 55.6 % to 96 %.
- **Result.** 18 of 18 rows on the RTL; the gate-level row passes; both replays (42,848 cycles each) without a
  mismatch. The record was rebuilt once from the kept files of its run
  ([post-freeze.md, section 6.5](post-freeze.md#65-results)).

### WS2812 forwarding pixel

- **Role and firmware.** One pixel of a WS2812B chain. After a reset gap it takes the first 24 bits as its own
  color and reports them to the host. It sends every later bit of the frame on, reshaped
  (`fw/ws2812/ws_pixel.s`, 37 words).
- **Specification read.** Worldsemi WS2812B data sheet, and its V5 data sheet. The rows follow the B sheet: 800
  kbit/s, windows of ±150 ns, reset above 50 µs.
- **Judge.** sigrok `rgb_led_ws281x` decoder; checks written from the data sheet: the forwarded pulse rises at most
  300 ns after the input, its high time has the bit's value, and there is one pulse per forwarded bit.
- **The chip's own work.** It measures every input bit, counts to 24, detects the reset gap, forwards and reshapes.
  The host sends nothing during a run.
- **Covered.** Frames of one to eight pixels; all-zero and all-one colors; the shortest and the longest high times
  of the data sheet. Bit periods of 1,200 and 1,300 ns; a frame cut inside a pixel; two frames with a reset gap.
- **Not covered.** A chain of chips; an input low between 1 µs and 280 µs; an input high between 550 and 650 ns;
  glitches; the LED outputs.
- **Limits found.** The forwarded pulse rises 225 to 250 ns after the input, measured without pad delays; the bound
  is 300 ns. The bit period must be at least 1,100 ns. The reset threshold lies near 45 µs and is not established
  by a row.
- **One rule is this project's.** The forwarded high time must lie within 75 ns of the typical value. The data
  sheet says that distortion must not accumulate and gives no number.
- **Result.** 15 of 15 rows on the RTL; the gate-level row passes; both replays (49,949 cycles each) without a
  mismatch.

### JTAG TAP

- **Role and firmware.** A test access port driven by an external probe: the 16-state controller, a 4-bit
  instruction register, BYPASS and IDCODE (`fw/jtag/jtag_tap.s`, 99 words).
- **Specification read.** Texas Instruments *IEEE Std 1149.1 (JTAG) Testability Primer* (SSYA002C) and the
  SN74LVTH18502A data sheet. IEEE Std 1149.1 itself was not read.
- **Judge.** sigrok `jtag` decoder; checks of bits, drive and timing written from the sources. The decoder follows
  the same published state diagram; it is independent code, not an independent specification.
- **The chip's own work.** It follows the probe's clock, runs the state machine, decodes the instruction, captures,
  shifts and enables TDO. The host sends nothing during a row.
- **Not covered.** A boundary-scan register, SAMPLE/PRELOAD, EXTEST, TRST. The chip is a TAP with two instructions,
  not a boundary-scan device.
- **Limits found.** Rows run at 1 MHz and at 2 MHz. Nothing above 3.33 MHz was tried.
- **Result.** 49 of 49 rows on the RTL; the gate-level row passes; both replays (30,553 cycles each) without a
  mismatch. Five optional rows also pass and are not counted.
- **How far the rows reach.** The first list had 12 rows. Second testers found holes, and it was repaired twice.
  On the final list a tester ran 368 one-slip variants of the firmware over every row. 307 were red, and 6 of the
  61 that passed are escapes, wrong at 2 MHz only
  ([post-freeze.md, section 6.7](post-freeze.md#67-judges-whose-row-lists-are-measured)).

### SWD target

- **Role and firmware.** A Serial Wire Debug target: the debug port of protocol version 1, with no access port
  behind it (`fw/swd/swd_dp.s`, 173 words).
- **Specification read.** Arm *Debug Interface Architecture Specification* ADIv5.0 to ADIv5.2 (IHI 0031G), chapters
  B1, B2 and B4.
- **Judge.** sigrok `swd` decoder; checks of bits, drive and timing written from the specification.
- **The chip's own work.** Line-reset detection, request decode with its parity, the stop and park checks, the
  choice of acknowledge, read data with parity, the parity check of write data, the CTRL/STAT bits and the sticky
  error flag. The host sends nothing during a row.
- **Not covered.** An access port, and with it WAIT; RDBUFF and RESEND; other turnaround lengths; overrun
  detection; protocol version 2; the JTAG-to-SWD switch sequence. Line resets shorter than 50 cycles are not
  tested.
- **Limits found.** Rows run at 1 MHz and at 2 MHz. Nothing above 3.33 MHz was tried.
- **Result.** 65 of 65 rows on the RTL; the gate-level row passes; both replays (45,761 cycles each) without a
  mismatch. Two optional rows also pass and are not counted.
- **How far the rows reach.** The first list had 14 rows; it was repaired twice. On the final list 298 of 376
  one-slip variants were red, and 8 of the 78 that passed are escapes, wrong at 2 MHz only. The decoder column
  once failed the right chip on rows outside the list; it was repaired
  ([post-freeze.md, section 6.7](post-freeze.md#67-judges-whose-row-lists-are-measured)).

## Tier D: left by the census

How these six were selected and ordered is in
[post-freeze.md, section 7](post-freeze.md#7-tier-d-a-census-of-a-decoder-library). All six have a result. The
entries say what each contract asks and what the result is.

### EM4305 reader

- **Role and firmware.** The reader side of the EM4205/EM4305 link: the five commands Login, Write Word, Read Word,
  Protect and Disable, each with its parity bits and the pause after it (`fw/em4305/em4305_reader.s`, 61 words).
- **Specification read.** EM Microelectronic EM4205/EM4305 data sheet, reader-to-tag communication.
- **Judge.** sigrok `em4305` decoder, with its options fixed by the contract; checks written from the data sheet.
- **The chip's own work.** It makes every edge of the 125 kHz carrier, 320 clock cycles per period, and switches
  the carrier on and off. A bit is 32 carrier periods. The chip keeps the power-up time and the pause.
- **Not covered.** The tag's reply is not received. There is no tag, no antenna and no field: the pad is a
  logic-level signal.
- **Limits found.** In this program the host supplies the parity bits with the command bits. A second program of
  121 words makes them on chip; the contract does not require it. Limit rows run at 100 kHz and 149.25 kHz.
- **Result.** 34 of 34 rows on the RTL; the gate-level row passes; both replays (446,168 cycles each) without a
  mismatch.
- **How far the rows reach.** The first list had 19 rows; it was repaired twice. On the list after the first
  repair, 51 of a tester's 76 aimed wrong chips were red on some row. That ratio is of the list before its last 2
  rows were added. Of 823 generated wrong chips, 40 pass the final list and are printed as uncovered
  ([post-freeze.md, section 6.7](post-freeze.md#67-judges-whose-row-lists-are-measured)).

### T55xx reader

- **Role and firmware.** The reader side of the T55xx downlink in its fixed-bit-length form: standard write,
  protected write, direct access, wake-up, regular read of page 0 and page 1, and reset
  (`fw/t55xx/t55xx_reader.s`, 60 words).
- **Specification read.** Microchip ATA5577C data sheet (DS70005357B), section 4.12.
- **Judge.** sigrok `t55xx` decoder, with its options fixed by the contract; checks written from the data sheet.
- **The chip's own work.** As for the EM4305 reader: the carrier, its gaps and the pause.
- **Not covered.** The tag's reply; a tag, an antenna, a field.
- **Result.** 32 of 32 rows on the RTL; the gate-level row passes; both replays (317,480 cycles each) without a
  mismatch.
- **How far the rows reach.** The first list had 19 rows; it was repaired twice. On the list after the first
  repair, 50 of a tester's 77 aimed wrong chips were red on some row. That ratio is of the list before its last 4
  rows were added. Of 979 generated wrong chips, 2 pass the final list and are printed as uncovered.

### SD host

- **Role and firmware.** The host of an SD card in SD mode, on the clock and command lines: card identification
  from power-up to the stand-by state, at a clock of at most 400 kHz (`fw/sdhost/sd_host.s`, 160 words).
- **Specification read.** SD Specifications Part 1, *Physical Layer Simplified Specification* version 6.00.
- **Judge.** sigrok `sdcard_sd` decoder; checks written from the specification.
- **The chip's own work.** At least 74 clocks, then CMD0, CMD8, CMD55 with ACMD41 until the card is ready, CMD2 and
  CMD3. The chip builds every command, computes every CRC7 and checks the CRC7 of each response. It decides the
  version branch and the ACMD41 loop, counts its own clocks to detect a missing response, and stops on an error.
  The host hands over one word and sends nothing after the start.
- **Not covered.** Everything after the stand-by state: no data block is read or written. The card in the bench is
  a model written from the simplified specification, not a real card. Three timing numbers of the judge are not
  first-hand, because the simplified specification leaves its timing section blank: the gap between a command and
  its response is one of them.
- **Result.** 25 of 25 rows on the RTL; the gate-level row passes; both replays (128,037 cycles each) without a
  mismatch. Three optional rows also pass and are not counted. One of them runs another program,
  `fw/sdhost/sd_sel.s` (194 words).
- **How far the rows reach.** The list was repaired twice, from 18 rows to 25. In the second round 7 wrong chips
  escaped, one of them shown with a real program; each is now reached by a row. In the last round 32 of 32 edited
  waveform and result files were red. No wrong program was run over the final list
  ([post-freeze.md, section 6.7](post-freeze.md#67-judges-whose-row-lists-are-measured)).

### Commodore serial bus controller

- **Role and firmware.** The controller of the Commodore serial bus, the computer's side, on ATN, CLK and DATA
  (`fw/iec/iec_ctrl.s`, 107 words).
- **Specification read.** *Commodore 64 Programmer's Reference Guide*, chapter 6, the serial bus and its timing
  table.
- **Judge.** sigrok `iec` decoder; checks written from the reference.
- **The chip's own work.** LISTEN, data and UNLISTEN with the end-of-data signal; TALK, the turnaround, receiving
  with the end-of-data signal, and UNTALK; a device that is not present. The host hands over up to 8 words, one byte
  with five tag bits each. Everything on the wires is the chip's.
- **Not covered.** The SRQ line is not connected.
- **Limits found.** The first RTL run failed rows. The firmware had relied on a DATA level from before ATN fell. It
  now waits about 1 ms after every fall of ATN.
- **Result.** 18 of 18 rows on the RTL; the gate-level row passes; both replays (345,453 cycles each) without a
  mismatch. Three optional rows also pass and are not counted.
- **How far the rows reach.** Second testers got wrong chips past the judge's checks in two rounds, and the judge
  once failed the frozen firmware on a row by its own fault; each was repaired. The list grew from 14 rows to 18.
  In the last round 34 of 34 edited waveform and result files were red; no wrong program was run over the final
  list. A chip without a time-out for a missing acknowledge is caught by no mandatory row.

### SWIM device

- **Role and firmware.** The device side of SWIM, the single-wire debug interface of STM8 microcontrollers, in its
  low-speed bit format at 363.6 kbit/s: the entry sequence and the commands SRST, ROTF (read) and WOTF (write)
  (`fw/swim/swim_dev.s`, 188 words).
- **Specification read.** STMicroelectronics UM0470 rev 4, *STM8 SWIM communication protocol and debug module*;
  for the clock tolerance, the STM8S003F3/K3 data sheet.
- **Judge.** sigrok `swim` decoder; checks written from the manual. The decoder does not check parity; the
  judge's own checks do.
- **The chip's own work.** It detects the entry sequence and sends the synchronisation frame. It measures every
  low pulse of the debug host and decides 1, 0 or communication reset. It checks the parity of every frame and
  decides acknowledge or negative acknowledge. It counts the bytes, frames each byte it sends with a header and
  its own parity bit, repeats a refused byte, and gives way when the debug host starts a command.
- **Its own pulses.** A 1 and an acknowledge are 200 ns low, a 0 and a negative acknowledge 1,700 ns. From fall
  to fall a bit takes 2,725 to 2,775 ns, and the synchronisation frame is 16,000 ns long.
- **Not covered.** The high-speed format. A memory on the chip: the host holds the memory, and each read byte
  crosses the SPI link while the debug host waits. The debug module, the SWIM_CSR bits and the reset that SRST
  asks for.
- **Limits found.** The manual contradicts itself on the low time of a 0: its format gives 2,500 ns, its Table 3
  gives 1.6 to 2.4 µs. The judge holds the chip to the table. The firmware does not check that a header is a 0,
  treats command codes 3 to 7 like a write, does not handle a length of 0, and sees no reset while it sends.
- **Result.** 41 of 41 rows on the RTL; the gate-level row passes; both replays (308,701 cycles each) without a
  mismatch. Two optional rows also pass and are not counted.
- **How far the rows reach.** The first list had 27 rows; it was repaired twice, to 37 and then 41. Before the
  first repair 6 of a tester's 20 wrong programs were not red on the rows that reach their fault; before the
  second, 4 of a second tester's 11.
- **The ten on the complete lists.** Run over the complete lists afterwards, each of the ten passes every row of
  the list its round measured. Each is red on the final list, only on rows that the repairs added. No fresh
  wrong program was run against the final list
  ([post-freeze.md, section 6.7](post-freeze.md#67-judges-whose-row-lists-are-measured)).

### AM2302 sensor

- **Role and firmware.** The sensor side of the AM2302 single-bus link: after a start signal of the reading host,
  a response and 40 data bits (`fw/am230x/am_sensor.s`, 134 words). The rate is 13.2 kbit/s for a 0 and
  8.3 kbit/s for a 1.
- **Specification read.** Aosong AM2302 product manual, with its timing table.
- **Judge.** sigrok `am230x` decoder; checks written from the manual. The decoder accepts wider times than the
  manual's table, so the timing bounds are the judge's.
- **The chip's own work.** It tells a valid start signal from one that is too short. It times the response and
  all 40 bits, sends the two fields most significant bit first, computes the checksum byte itself and reports it
  to the host.
- **Not covered.** The measurement: the host hands over humidity and temperature, two words per read, before
  the start. The 2 s that the manual asks between two reads: the rows use 100 µs to 2 ms.
- **Limits found.** The firmware answers a start of at least 600.05 µs. The manual gives the host's minimum of
  800 µs and no threshold for the sensor; the band from 400 to 800 µs is not judged. A host that pulls during an
  answer is not noticed.
- **Result.** 21 of 21 rows on the RTL; the gate-level row passes; both replays (236,997 cycles each) without a
  mismatch.
- **How far the rows reach.** The first list had 12 rows; it was repaired twice, to 15 and then 21. Before the
  first repair 3 of a tester's 20 wrong programs were not red on the rows that reach their fault; before the
  second, 5 of a second tester's 12. Run over the complete lists afterwards, each of the eight passes every row
  of the list its round measured. Seven are red on the final list, only on rows that the repairs added.
- **A known hole of the final list.** The eighth passes all 21 rows. It adds the low time of a start shorter
  than 300 µs to the next start, and so answers a start that is too short. No row of the list puts such a start
  in front of one long enough to complete the sum; the tester's own row does, and the frozen program passes it.
  The list was not repaired a third time, and no fresh wrong program was run against it
  ([post-freeze.md, section 6.7](post-freeze.md#67-judges-whose-row-lists-are-measured)).
- **Start lengths.** In the judge's table of what comes before a start, by the start's length, 17 of 48 cells are
  declared as not taken.
