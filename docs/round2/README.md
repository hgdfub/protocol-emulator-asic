# Round 2: twelve protocols drawn by a public beacon

## 1. In one minute

Twelve protocols are drawn from the 53 listed here by drand round 35333812 (2027-01-01 12:00:00 UTC), which does
not exist when this file is published. Nobody can choose or swap them. For each one the test rows are fixed, and
their hashes published, before its program is written. The judge is the unmodified sigrok decoder. All twelve
appear in the results. Work stops on 2027-01-10. Section 12 says what you can check and what you must take from us.

Before the draw, and before reading the data sheets, we expect about 22 of the 53 to end with a limit or a failure;
`GUESSES.tsv` has our guess for each entry. It is a guess, not a rule.

This file, `LIST.tsv` and `GUESSES.tsv` are in `docs/round2/`; the results will be too.

## 2. The chip

The chip was frozen on 2026-12-21 and does not change: the
[RTL-unchanged check](../public/post-freeze.md#13-rtl-unchanged) must pass in every run that counts. The layout is
the GDS file in `gds/`, SHA-256 `e3bf25990fa27743788ae906aaeea8e74d38a7ad270e901bc16728b3b1e78580`.

## 3. The list

The list comes from libsigrokdecode 0.5.3 (Ubuntu package `libsigrokdecode4_0.5.3-4build3_amd64.deb`, SHA-256
`b8d9d06bc61d6e9ccb7a4f5feaaa7d6f7fc362e93a83a97954bcaa1b787d26fa`), which judges the earlier rounds. It starts
from 60 decoders:

- the 51 that stack: they read another decoder's output, not the wires. The chip plays the device behind the bus
  (in three entries the controller, section 4). It has spoken that bus in an earlier round, except Microwire
  (`eeprom93xx`) and MDIO clause 45 (`cfp`);
- the nine wire-level decoders that the earlier census set aside by its
  [two general decisions](../public/post-freeze.md#71-the-universe-and-the-rules): `avr_pdi`, `maple_bus`,
  `miller`, `parallel`, `qi`, `sda2506`, `tdm_audio`, `tlc5620`, `usb_power_delivery`.

Seven are left out, for reasons that can be checked in the decoders' sources or the earlier rounds. `lin`,
`onewire_network` and `usb_packet` already judge a protocol shown earlier. `i2cdemux` and `i2cfilter` emit no
annotation. `ook_vis` is a visualisation, not a protocol. `mlx90614` decodes only what the controller writes after
a repeated start (`pd.py` lines 50 to 78), never a read of the device.

The 53 entries are in `docs/round2/LIST.tsv`, sorted by id: 54 lines, SHA-256
`31b7a9c50b18f3dfefde8a446996c42d133973ecea7245df716b1318b676bb55`. Columns: id, name, `IN` (the ordering tool
needs it), role, judge (the decoders in stacking order), device. The list file decides; the annex is a copy for
reading.

## 4. Role, rate and what the chip must do

**Role.** Fixed in the list: the device behind the bus; the controller where the device would drive no line the
decoder reads; the sender of a one-way protocol; for the nine, the side driving the most of the decoder's channels
(a tie: the device side).

**Rate.** Fixed by these lines when the contract is written, and not changed after the seal.

- Under a stacked decoder: the bus mode the device's specification requires (of several, the lowest-numbered).
- USB: low speed, 1.5 Mbit/s. That is above the 1 Mbit/s limit of the nine; it stays because the chip has shown it
  in an earlier round.
- 1-Wire: standard speed.
- I2C: 400 kHz if the specification allows fast mode, else 100 kHz.
- Any other clocked bus: 1 MHz, or the specification's maximum if lower.
- UART: the specification's default rate, else the highest it defines up to 1 Mbit/s, else 115,200 baud, the `uart`
  decoder's default.
- The nine: at most 4 signal lines, two-level logic, 1 kbit/s to 1 Mbit/s, no timing tolerance tighter than ±50 ns;
  of a range or a maximum, the top inside these limits.
- No document gives a rate: 1 MHz, or 1 Mbit/s without a clock line.
- A specified rate outside these limits: reported as failed, with the numbers, and not run at another rate.

**What the chip must do.** The host microcontroller may supply only what a real device holds or measures: memory
and register contents, readings, payload and descriptor bytes. Addressing, command decoding, pointers and counters,
framing, the checksums and CRCs that the specification puts in the device, the responses and their timing are the
chip's. Anything else the specification puts in the device that the chip cannot compute is named in the contract
and supplied by the host; the result then reads "passed with host help", with what the host did. In the
controller role the host supplies the values, and the chip forms the words, frames and strobes.

## 5. The beacon and the round

- Beacon: drand quicknet, chain hash `52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971`. Round r
  has Unix time 1692803367 + 3 (r − 1).
- **The round is 35333812, at 2027-01-01 12:00:00 UTC.**
- C is the commit that brought this file to the default branch. It also holds the list file,
  `tools/census/order.py`, `tools/drand/drand_seed.py` and their tests. The repository was public when C was
  pushed, and the default branch is never rewritten.
- The time of the push is the time GitHub shows in this repository's activity view (its address followed by
  `/activity`), which also shows any rewrite. A workflow run that GitHub starts for the push is a second record.
  Dates inside a commit are no evidence.
- If the push is less than 24 hours before the round, the round is instead the first one at a whole hour at least
  24 hours after the push.
- There is no substitute round. If drand has not published the round, or cannot be reached, the project waits. If drand never publishes it, the
  round is the next one drand publishes.
- The randomness must be equal, byte for byte, from at least two of `api.drand.sh`, `api2.drand.sh`,
  `api3.drand.sh` and `drand.cloudflare.com`, and equal SHA-256 of the signature. The signature is checked against
  the chain's public key; two altered inputs must be rejected.
- This file is not changed after C. A section "Changes after publication" may be added at its end only to correct a
  misprint or a broken reference, with date and reason; it changes no rule. If a rule proves impossible to follow,
  the rule stands, and the results say what was done instead.

## 6. The draw

- S = SHA-256(C as 40 lowercase hexadecimal ASCII characters ‖ the round's randomness as 32 bytes).
- B_i = SHA-256(S ‖ i as 4 bytes, big-endian); U_i = B_i read as an unsigned big-endian number.
- L = the entries of the list file, in its order, n of them. For i = 0 to n − 2 in turn: swap L[i] with
  L[i + (U_i mod (n − i))].
- The first twelve entries of L are drawn. No entry is drawn again, replaced, or given another role.

```
python3 tools/census/order.py order --commit C --round R --randomness X --census docs/round2/LIST.tsv
```

This tool, that of the [earlier rounds](../public/post-freeze.md#72-the-order), prints the draw and the list file's
SHA-256. It does not check that X belongs to round R: fetch X from `https://api.drand.sh/<chain hash>/public/R`.
The record of the draw is published with the results.

## 7. Before any firmware: the contract and the seal

For each drawn protocol:

1. **Contract.** Written from the specification, without sight of any firmware for the protocol. It fixes the
   role, the rate, the pins, what the host supplies, the decoders' options, the SHA-256 of each decoder file and of
   each document read, the model of the other device, the rows, and the row that runs at gate level. Rows include
   the error cases the specification defines for the device (a wrong checksum, a wrong address, a command it must
   refuse), as far as the role reaches them.
2. **Device and documents.** Where a decoder covers several devices, the device is the one in the list file's
   `device` column. The specification is the maker's document for the device; only if there is none, the standard. Where none can be
   had, the contract is written from the decoder's own documentation, and the result is marked "no specification".
3. **Coverage.** The contract lists every command or message that the decoder can tell apart in the chip's role and
   marks each as covered by a sealed row or left out, with the reason. If any is left out, the result reads
   "passed, K of M commands", not "passed".
4. **Seal.** A seal file lists the SHA-256 of the contract and of each row file. It is published before any
   firmware for the protocol is written, attached to a GitHub release of this repository with the tag
   `round2-seal-K` (K counts the seals from 1) and immutable releases switched on. If a
   release cannot be made, it is committed to the branch `round2-seals`, which is never rewritten. Contracts are
   sealed in the order of the draw, several in one seal if need be; an attempt starts with its seal. A seal is
   never edited or withdrawn: a wrong one is followed by a new one, and both are reported. If a seal could not be
   published before the firmware was written, the result says "sealed in the project's own record only".
5. **Firmware.** Written from the contract, without sight of the bench or of the model of the other device. It is
   frozen before the run that counts; its SHA-256 goes into the project's record and is not published outside.

Sealed rows are never changed or removed. Rows added after the seal are run with them and reported apart.

## 8. The judge

- The decoders named in the list, run by sigrok-cli 0.7.2 (Ubuntu package version 0.7.2-1build2) with the
  contract's options. The project's harness, which is in this repository, calls sigrok-cli, which loads the
  unchanged decoder files of the package of section 3. The harness prints the SHA-256 of each decoder file loaded;
  a row judged by a file whose SHA-256 is not the contract's does not pass.
- A row passes when the annotations of the decoders named in the contract equal the row's expected values, in
  order, and every check of the contract passes. The contract lists, for each decoder, the annotations that mean a
  fault. A row passes with none of them, except those the row itself expects: a row that sends a wrong checksum
  expects the decoder to say so. A decoder that stops with an error fails the row.
- The other device is an unmodified third-party model named in the contract, or, where none exists, a model
  written from the specification with the contract.

## 9. What counts as a pass

The run that counts is the first run of the frozen firmware on all sealed rows, from a clean checkout. It is not
repeated, except when it broke before any row was judged (a tool or launch error); then both runs are reported. A
drawn protocol passes when that run shows all of these:

1. the RTL-unchanged check passes;
2. the contract and the row files have their sealed SHA-256, and the firmware its recorded one;
3. every sealed row passes on the RTL;
4. the row that the contract names for gate level passes on the gate-level netlist of the layout;
5. the chip's recorder logs that row once on the RTL and once at gate level, and each log, replayed cycle by cycle
   on the chip's Hardcaml source, shows no mismatch.

After a failed run the firmware may be changed once and is frozen again. Both runs are reported, and the result
reads "passed at the second attempt". There is no third.

If an added row fails, the result reads "passed the sealed rows, fails an added row", not "passed". If a sealed row
is found to contradict the specification, it stays and counts as failed; the result reads "not passed: sealed row N
is wrong", with the clause of the specification and the result of the corrected row beside it.

## 10. What is reported

Every drawn entry gets one of these results. Every count is out of twelve, and the headline counts plain passes
only.

- **Passed.**
- **Passed with a limit**, each limit named: K of M commands; with host help; at the second attempt; no
  specification (judged against the decoder only); fails an added row; sealed in the project's own record only.
- **Not passed**: the chip cannot meet the contract or the rate, the program does not fit, or a sealed row fails or
  is wrong. The limit is named, with the numbers.
- **Started, not finished**: the contract is sealed and the run that counts did not finish by the stop date. The
  result of its last run is given.
- **Not attempted**: no contract is sealed. This is allowed only if no entry after it in the draw has a sealed
  contract.

The results table also gives, for every entry: position in the draw; role and rate; the time GitHub shows for its
seal; the sealed and the added rows, and how many of each passed; the program's size; the number of RTL runs; what
the host supplied.

## 11. Stop date

No run that counts starts after 2027-01-10 23:59:59 UTC. The results are published in `docs/round2/` no later than
2027-01-15, with the contracts, the rows, the firmware, the model of the other device, the harness and the records.

## 12. What a reader can check, and what not

A reader can check:

- that C was pushed at least 24 hours before the round (the activity view, for as long as GitHub keeps it), and the round's time and randomness (drand);
- the draw, by the command of section 6;
- when each seal was published (GitHub's date), and that the published contract and row files have the sealed
  SHA-256;
- that the decoders are unmodified: the decoder files of the package of section 3 have the SHA-256 written in each
  contract, and the harness, run from this repository on the RTL with the reader's own sigrok-cli 0.7.2 and that
  package, gives the annotations of the records;
- that each result record rebuilds from its raw files, and that the RTL-unchanged check passes.

A reader cannot check these; they rest on the project's own record:

- that the repository was public at the moment C was pushed;
- that no firmware existed before its contract was sealed. A seal proves only that the contract and the rows did
  not change after its date;
- when a firmware was frozen, and how often it was run or changed before the run that counts;
- which decoder files the project's own runs loaded;
- the gate-level run and the two replays, whose bench is not in this repository;
- the commit ids that the records print: they belong to the private development repository.

## Annex: the list, a copy for reading

"Device" is given where a decoder covers several devices.

| id | Protocol | Device | Judge | Role |
|---|---|---|---|---|
| `ade77xx` | ADE77xx energy-metering IC | Analog Devices ADE7758 | spi, ade77xx | device |
| `adf435x` | ADF4350/ADF4351 RF synthesizer | Analog Devices ADF4350 | spi, adf435x | controller |
| `adns5020` | ADNS-5020 optical mouse sensor | - | spi, adns5020 | device |
| `amulet_ascii` | Amulet LCD controller ASCII protocol | - | uart, amulet_ascii | display controller |
| `arm_etmv3` | ARM ETM v3 instruction trace | - | uart, arm_etmv3 | trace source |
| `arm_itm` | ARM ITM trace | - | uart, arm_itm | trace source |
| `arm_tpiu` | ARM TPIU formatted trace | - | uart, arm_tpiu | trace source |
| `atsha204a` | ATSHA204A crypto authentication | Microchip ATSHA204A | i2c, atsha204a | device |
| `avr_isp` | AVR in-system programming | Atmel AT90S1200 | spi, avr_isp | device (target) |
| `avr_pdi` | AVR XMEGA PDI | Atmel XMEGA A series | avr_pdi | programmer |
| `cc1101` | CC1101 sub-1 GHz transceiver | - | spi, cc1101 | device |
| `cfp` | CFP module management | - | mdio, cfp | device (module) |
| `ds1307` | DS1307 real-time clock | - | i2c, ds1307 | device |
| `ds2408` | DS2408 1-Wire switch | - | onewire_link, onewire_network, ds2408 | device |
| `ds243x` | DS243x 1-Wire EEPROM | Maxim DS2432 | onewire_link, onewire_network, ds243x | device |
| `ds28ea00` | DS28EA00 1-Wire thermometer | - | onewire_link, onewire_network, ds28ea00 | device |
| `edid` | EDID over DDC | - | i2c, edid | device (display) |
| `eeprom24xx` | 24xx I2C EEPROM | Microchip 24AA65 | i2c, eeprom24xx | device |
| `eeprom93xx` | 93xx Microwire EEPROM | STMicroelectronics M93C66, 16-bit words | microwire, eeprom93xx | device |
| `enc28j60` | ENC28J60 Ethernet controller, SPI side | - | spi, enc28j60 | device |
| `hdcp` | HDCP messages over DDC | - | i2c, hdcp | device (receiver) |
| `jtag_ejtag` | MIPS EJTAG | - | jtag, jtag_ejtag | device (target) |
| `jtag_stm32` | STM32 JTAG | ST STM32F10xxx, low-density | jtag, jtag_stm32 | device (target) |
| `lm75` | LM75 temperature sensor | National LM75, 9-bit | i2c, lm75 | device |
| `maple_bus` | SEGA Maple bus | - | maple_bus | peripheral |
| `max7219` | MAX7219/MAX7221 LED driver | Maxim MAX7219 | spi, max7219 | controller |
| `midi` | MIDI | - | uart, midi | sender |
| `miller` | Modified Miller, reader to card | - | miller | reader |
| `modbus` | Modbus RTU | - | uart, modbus | server |
| `mrf24j40` | MRF24J40 IEEE 802.15.4 transceiver | - | spi, mrf24j40 | device |
| `mxc6225xu` | MXC6225XU orientation sensor | - | i2c, mxc6225xu | device |
| `nes_gamepad` | NES gamepad | - | spi, nes_gamepad | device (gamepad) |
| `nrf24l01` | nRF24L01(+) transceiver | Nordic nRF24L01 | spi, nrf24l01 | device |
| `nunchuk` | Wii Nunchuk | - | i2c, nunchuk | device |
| `ook_oregon` | Oregon Scientific weather sensor | Oregon Scientific WGR800 (ID 1984) | ook, ook_oregon | sensor (sender) |
| `pan1321` | PAN1321 Bluetooth module, serial port profile | - | uart, pan1321 | device (module) |
| `parallel` | Generic parallel synchronous bus | - | parallel | sender |
| `pca9571` | PCA9571 output expander | - | i2c, pca9571 | device |
| `qi` | Qi, receiver to charger | - | qi | power receiver |
| `rfm12` | RFM12 transceiver | - | spi, rfm12 | device |
| `rgb_led_spi` | RGB LED values over SPI | - | spi, rgb_led_spi | controller |
| `rtc8564` | RTC-8564 real-time clock | - | i2c, rtc8564 | device |
| `sda2506` | SDA 2506 serial EEPROM | - | sda2506 | controller |
| `sdcard_spi` | SD card in SPI mode | SD card, standard capacity (SDSC) | spi, sdcard_spi | device (card) |
| `spiflash` | xx25 SPI NOR flash | Macronix MX25L1605D | spi, spiflash | device |
| `ssi32` | Bosch SSI32 | - | spi, ssi32 | device |
| `tca6408a` | TCA6408A I/O expander | - | i2c, tca6408a | device |
| `tdm_audio` | TDM audio | - | tdm_audio | bus master (transmitter) |
| `tlc5620` | TLC5620 DAC serial interface | - | tlc5620 | controller |
| `usb_power_delivery` | USB Power Delivery, CC line | - | usb_power_delivery | sink |
| `usb_request` | USB requests, low speed | - | usb_signalling, usb_packet, usb_request | device |
| `x2444m` | X2444M/P NOVRAM | - | spi, x2444m | device |
| `xfp` | XFP module management | - | i2c, xfp | device (module) |
