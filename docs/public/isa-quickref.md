# ISA quick reference

A summary of `docs/specs/isa.md` for firmware authors. Each section names the isa.md section it was taken from.

## 1. Machine model

Three identical cores; each runs its own program from its own 256 x 16-bit program memory. (§1.3, §1.10)

**Per-core state** (§2.1, §1.10)

| State | Width | Notes |
|---|---|---|
| PC | 8 | address of the executing instruction (§2.2.2) |
| X, Y | 16 each | general registers; no ALU flags (§2.3) |
| ISR, ISR_CNT, BITC | 16 + 5 + 1 | input shift register, its bit count, "threshold reached" flag (§2.4) |
| OSR, OSR_CNT | 16 + 5 | output shift register and its count (§2.4) |
| T, prescaler; TR | 16 + 15; 16 | timer for timeout WAITs and its reload register (§2.5) |
| TOUT | 1 | the last timeout WAIT took its timeout path (§2.9, §5.4) |
| NCO accumulator, TICKP | 25; 1 | tick generator and the pending ("sticky") tick (§2.6) |
| bit engine and packet-mode state, PIDREG | —; 8 | §2.7, §6.4.3 |
| vpin latches out[3:0], oe[3:0] | 4 + 4 | four virtual pins (§2.8) |
| TX FIFO, RX FIFO | 8 x 16 each | host to core, core to host (§2.11) |
| flags | 1 each | UNDERRUN, OVERRUN, ILL, CRC_OK, STUFF_ERR, PKT_EOP, BARE_EOP (§2.9, §2.13) |
| configuration | 64 addresses x 16 bits | §2.15 |
| MODE | 1 | DRIVE or SHADOW; shadow hardware on core0 only (§2.14) |

**Chip state shared by the cores:** event flags EVT[7:0] (any core sets, clears or waits on them), a 32-bit cycle
counter, the divergence latch. (§2.1, §2.10)

Arithmetic on X, Y and T is 16-bit, modulo 2^16. There is no shift, multiply or register-register ALU operation;
constants wider than 11 bits come from the host (a register write or a TX FIFO word) or from ISR. (§1.9, §2.3)

## 2. Timing rules

(§4.1.2, §3.2)

- One instruction per core per cycle. Every legal instruction that does not stall takes **1 cycle**, a taken jump
  included. The zero-overhead loop (`.wrap`) costs **0 cycles**.
- An instruction that executes in cycle c reads everything in cycle c; all its effects take place at the clock edge
  that ends cycle c and are visible in cycle c+1. There are no hazards and no bypasses.
- **Direct pin writes** (SETV, SETD, SETX, side-set, OUTB to a vpin that is not the engine's transmit vpin) change the
  pin at edge c+1. **Bit-engine pins** change at the first delivered NCO tick x ≥ c+1, at edge x+1. (§3.9)
- **Inputs:** an instruction in cycle c sees the pad level captured at edge c−1 (pad to core is 2 cycles). (§3.10)
- **λ = 3:** a core sees its own output 3 cycles after the cycle of the write, whether through the on-chip readback
  (push-pull) or through the bus (open-drain, released, or shadow). (§1.6, §3.11)
- Fastest pin-in to pin-out reaction (`WAIT pin; SETV`): 3 clock edges after the sampling edge. (§1.6)
- **Stalls:** an instruction that cannot complete (PULL on an empty TX FIFO, PUSH on a full RX FIFO, OUTB with
  autopull and nothing to pull, INB or INBC whose autopush meets a full RX FIFO, EVTW with no flag set, WAIT before its
  condition or timeout) stalls *before* it executes: it changes nothing until it retires, in the cycle after the
  unblocking event. With **NOSTALL** set, the four FIFO cases never stall; they retire in 1 cycle and set UNDERRUN or
  OVERRUN instead. (§4.1.2 rule 3, §2.12, §3.4)
- **Pending tick:** only `WAIT TICK` (met), OUTB, INB and INBC consume TICKP, and none of them waits for a tick. A tick
  delivered in cycle t can be consumed from cycle t+1. (§4.1.2 rule 4, §2.6)
- A host operation in cycle h takes effect at edge h+1. (§3.2)

## 3. Word format

16-bit words, bit 15 first. Jump targets are absolute 8-bit addresses. (§5.1)

| D[15:14] | D[13] | Region |
|---|---|---|
| 00 | any | JMP |
| 01 | any | condition-bearing: WAIT, INBC, ASSERT |
| 10 | 0 | LDI |
| 10 | 1 | ALU |
| 11 | any | misc: op = D[13:8], operand or target = D[7:0] |

Fixed field positions: condition invert at [13] and index at [12:8]; jump target at [7:0]; side-set enable at [4] and
value at [3:0]; SET mask at [7:4] and values at [3:0]. Every bit of a legal word is a field bit or must be zero; every
word that matches no legal row is **illegal** and traps. (§5.1, §5.2, §4.1.2 rule 9, §4.21)

## 4. Instructions

Field letters as in the patterns of §5.2: `i` invert, `c` condition index, `t` target, `m` mode or mask, `a` anchor,
`o` operand, `e`/`s` side-set enable and value, `r` register, `n` immediate or count, `p` operation, `g` X/Y select,
`v` vpin or values, `d` direction or destination, `k` code, `b` bank. "+stall" = can stall (section 2).

| Mnemonic and syntax | Pattern | Cycles | What it does | § |
|---|---|---|---|---|
| `JMP [!]cond, target`; `JMP target`; `NOP` | `00iccccctttttttt` | 1 | jump if cond XOR i | 4.2 |
| `WAIT [!]cond [, TR \| , POLL] [, ANC]`; also `WAIT EDGE vpN, RISE\|FALL …`, `WAIT CHG vpA\|vpB …` | `01iccccc0mmaoooo` | 1 if met at issue; else until met | wait for a condition; TR: timeout after TR·2^k_T cycles (or ticks, per T_CFG), then the next word (the *slot*) runs, otherwise it is skipped; POLL: 1-cycle check with the same slot rule; ANC: re-phase the NCO at the met cycle | 4.3 |
| `INBC [!]cond [, ss …]` | `01iccccc100essss` | 1 +stall | insert a condition bit into ISR as INB would | 4.4 |
| `ASSERT [!]cond, #code`; `FAIL #code` | `01iccccc11kkkkkk` | 1 | firmware check: if the condition is false, latch a divergence with code 0–63 (both modes) | 4.5 |
| `LDI X\|Y\|TR\|OSR, #imm` | `100rrnnnnnnnnnnn` | 1 | load an 11-bit unsigned immediate | 4.6 |
| `ADD\|SUB\|AND\|XOR X\|Y, #imm`; `NOT`, `INC`, `DEC` | `101ppgnnnnnnnnnn` | 1 | ALU with a 10-bit sign-extended immediate (−512…+511) | 4.7 |
| `DJNZ X, target` | `11000000tttttttt` | 1 | X ← X−1; jump if X was not 1 | 4.8 |
| `OUTB vpN [, ss …]` | `110001000vvessss` | 1 +stall | shift one bit out of OSR to vpin N, or to the bit engine if vpN is its transmit vpin | 4.9 |
| `INB vpN [, ss …]` | `110001010vvessss` | 1 +stall | shift one bit into ISR from vpin N, or the engine's decoded bit if vpN is its receive vpin | 4.10 |
| `PULL OSR\|X\|Y\|TR [, ss …]`; `PUSH ISR\|X\|Y\|PIDREG [, ss …]` | `11000110drressss` | 1 +stall | pop the TX FIFO into a register; push a register into the RX FIFO | 4.11 |
| `EVTW evA[\|evB…]` | `11000111mmmmmmmm` | 1 +stall | wait until any masked event flag is set | 4.12 |
| `EVTS …`, `EVTC …` | `11001100mmmmmmmm`, `11001101mmmmmmmm` | 1 | set, clear event flags | 4.12 |
| `SETV vpA=b[, …]`, `SETD …`, `SETX …` | `110010kkmmmmvvvv` | 1 | set vpin values, output enables, or both (OE ← 1) | 4.13 |
| `EXT X\|Y, count` | `11001110000gnnnn` | 1 | dest ← the low `count` bits of ISR, zero-extended; ISR unchanged | 4.14 |
| `MOV dst, src` | `1100111100dddsss` | 1 | move between X, Y, ISR, OSR, TR (source also PIDREG) | 4.15 |
| `CFGW name\|#addr, X\|Y` | `110100000gaaaaaa` | 1 | write the core's own configuration (firmware-writable addresses only) | 4.16 |
| `CTL strobe[\|strobe…]` | `11010001b00sssss` | 1 | bank 0: clear flags, ISR or OSR (next cycle); bank 1: engine requests (next tick) | 4.17 |
| `OUTCRC width` | `110100100000nnnn` | 1 | emit the engine's CRC, 1–16 bits, after the pending bit | 4.18 |
| `INIT vpN, HIGH\|LOW [, TR]` | `110100110000opvv` | 1 (+hold in SHADOW) | shadow: wait for the peer to drive the line, then align predictions to it | 4.19 |
| anything else | — | trap | halt the core, set ILL, latch divergence code 0x40 | 4.21 |

Reserved rows (CALL, RET, DJNZ.Y, CFGR and others) are illegal in this design. (§4.20, §5.2)

## 5. Conditions

One 5-bit index plus an invert bit. Indices 0–4 are usable only in WAIT. (§5.4)

| idx | Name | True when | idx | Name | True when |
|---|---|---|---|---|---|
| 0 | TICK | a tick is pending (WAIT only) | 14 | J | line state J on the configured pair |
| 1 | TXNE | TX FIFO not empty (WAIT only) | 15 | K | line state K |
| 2 | RXNF | RX FIFO not full (WAIT only) | 16 | SE0 | both pair lines low |
| 3 | EDGE | the operand vpin just changed to the operand level (WAIT only) | 17 | CRCOK | received CRC (and in packet mode the PID) correct |
| 4 | CHG | any vpin of the operand mask just changed (WAIT only) | 18 | STUFFERR | stuffing rule violated on receive |
| 5 | ALWAYS | always (inverted: never) | 19 | PKTEOP | EOP received after a SYNC |
| 6 | XZ | X = 0 | 20 | BAREEOP | EOP with no SYNC before it (keep-alive) |
| 7 | YZ | Y = 0 | 21 | UNDERRUN | sticky underrun |
| 8 | XNEY | X ≠ Y | 22 | OVERRUN | sticky overrun |
| 9–12 | P0–P3 | level of vp0–vp3 | 23 | TOUT | the last timeout WAIT timed out |
| 13 | BITC | the latest ISR insert reached the ISR threshold | 24–31 | EV0–EV7 | event flag n |

Register conditions show values after the previous edge; registered event sources show an event of cycle t from
cycle t+1; pin conditions show the pad as captured at edge t−1. J, K and SE0 are raw, unfiltered levels. (§5.4)

## 6. Field values

**Side-set** (OUTB, INB, INBC, PULL, PUSH; written `, ss vpN.OUT=b` or `, ss vpN.OE=b`): s[3:2] = vpin, s[1] = 0 for
the value latch or 1 for the output-enable latch, s[0] = level. Applied at edge c+1, only when the instruction
retires; it sets, never toggles. (§5.5, §4.1.2 rule 5)

**WAIT mode m:** 00 none; 01 TR timeout with slot; 10 POLL; 11 reserved. Operand: EDGE [3:2] vpin, [1] 1 = rise /
0 = fall; CHG vpin mask, non-zero. (§5.5)

**Registers** (§5.5)

| Field | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| LDI r | X | Y | TR | OSR | | |
| ALU p | ADD | SUB | AND | XOR | | |
| PULL r | OSR | X | Y | TR | | |
| PUSH r | ISR | X | Y | PIDREG | | |
| MOV d / s | X | Y | ISR | OSR | TR | — / PIDREG |

**CTL strobes** (§4.17)

| Bit | Bank 0 (effect from c+1) | Bank 1 (applied at the next tick) |
|---|---|---|
| s0 | CLR_UNDERRUN | CRC_INIT (reload the CRC register) |
| s1 | CLR_OVERRUN | BE_RESET (NRZI and stuffing state) |
| s2 | CLR_ISR | PKT_TX_START (packet mode: send SYNC) |
| s3 | CLR_OSR | PKT_TX_END (packet mode: CRC by PID, then EOP) |
| s4 | CLR_PKT (packet flags) | reserved |

**Divergence codes** (8-bit latch field): 0x00–0x3F ASSERT code; 0x40 illegal instruction; 0x41 prediction overlap
(shadow); the rest reserved. (§5.5)

## 7. Pins, NCO and bit engine

**vpins.** Each core has 4 vpins. vpin i reads the external input selected by its INSEL code (0–12: `ui_in[0..4]` are
0–4, `uio_in[0..7]` are 5–12). It drives through its out and oe latches. Push-pull: pad OE = oe, pad value = out.
Open-drain: the pad is pulled low when oe = 1 and out = 0 and released otherwise. Every writer sets a value; nothing
toggles. A direct write by the executing instruction beats a bit-engine update at the same edge. (§2.8, §9.4)

**Crossbar.** The host maps pads to sources: `uo_out[k]` codes 0 = constant 0, 1 + 4n + i = vpin i of core n, 13 = ATTN,
14 = TRIG_OUT, 15 = FRAME, 16–19 = TRACE[0–3]; `uio[j]` uses codes 0–14 only. Firmware cannot change the crossbar or
the input selects. (§9.5)

**NCO and ticks.** Period NCO_PER is 24-bit in 16.8 fixed point (P = NCO_PER/256 cycles, at least 1). Adjacent ticks are
⌊P⌋ or ⌈P⌉ cycles apart. Writing the period restarts the NCO. `WAIT …, ANC` met in cycle d places tick k at
d + ⌈H_e + k·P⌉ with H_e = max(H, 1), H the configured anchor offset. Ticks that fall on engine-owned slots (stuff,
SYNC, CRC, EOP) are not delivered to firmware. While the core is halted, the NCO and TICKP hold. (§2.6, §7.3, §7.5)

**Bit engine.** One per core, configured by BE_CTL, BE_FMT, BE_PINS and the CRC registers. OUTB goes to the engine's
holding register iff its vpin is VP_A and TX_EN = 1; INB reads the engine's decoded bit iff its vpin is VP_B and
RX_EN = 1; otherwise both act on the vpin directly. Engine registers change only at ticks (property B1, with six
listed exceptions). A second OUTB to the engine before the first bit was sent overwrites it, with an assembler
warning. Packet mode (BE_PINS.PKT_MODE) adds USB low-speed SYNC, CRC5/CRC16 by PID, EOP, the PID register and an
EOP detector. (§2.7, §6.2, §6.12, §6.13)

## 8. Per-core configuration

Written by the host; addresses marked FW are also writable by firmware with CFGW. B1 fields take effect at the next
tick, the others in the next cycle. (§2.15.2, §2.15.3)

| Addr | Name | Fields | Access |
|---|---|---|---|
| 0x00 | SHIFT_CTL | OSR_THR, ISR_THR (0 = 16), OSR_DIR, ISR_DIR, AUTOPULL, AUTOPUSH, NOSTALL, TX_IDLE | H, FW |
| 0x01 | T_CFG | k_T (prescaler 2^k_T), T_SRC (cycles or ticks) | H, FW |
| 0x02–0x03 | NCO_PER_L/H | NCO period, 24 bits, 16.8 (a write restarts the NCO) | H, FW |
| 0x04–0x05 | NCO_H_L/H | anchor offset H, 24 bits, 16.8 | H, FW |
| 0x06 | NCO_CTL | CLKREC_EN, FOLLOW_EN (reads 0 in this build), CLKREC_ADV | H, FW |
| 0x08 | BE_CTL | TX_EN, RX_EN, NRZI_EN, STUFF_EN, CRC_EN (B1) | H, FW |
| 0x09–0x0C | CRC_POLY, CRC_INIT, CRC_XOROUT, CRC_RESID | 16 bits each (B1) | H, FW |
| 0x0D | BE_FMT | stuff run length and values, CRC_MSB_OUT, CRC width (B1) | H, FW |
| 0x0E | PKT_CTL | RX_ACCEPT | H, FW |
| 0x10 | WRAP | WRAP_START, WRAP_END | H |
| 0x11 | VPIN_IN | INSEL0–INSEL3 | H |
| 0x12 | VPIN_OD | open-drain per vpin | H |
| 0x13 | BE_PINS | VP_A, VP_B, DIFF, PKT_MODE | H |
| 0x14 | PKT_CFG | SE0_MIN (EOP qualification length) | H |
| 0x15 | CORE_OPT | HALT_ON_DIV | H |
| 0x18–0x19 | SHADOW_A, SHADOW_EL | CHECK mask, LEARN; tolerances E and L (core0 only) | H |

The host cannot read configuration back; the driver keeps a log of its writes. (§2.15.1)

## 9. Assembler

The assembler `pasm` (tools/asm) follows §5.10.

- One statement per line: `[label:] [mnemonic operands] [; comment]`. Expressions use integer literals, `.define`
  constants, labels and C-like operators. (§5.10.1)
- Directives: `.define NAME expr`; `.wrap_target` and `.wrap` (set WRAP_START and WRAP_END); `.config NAME, expr`
  (a host configuration write carried in the output image); `.macro NAME params` … `.endm`. (§5.10.2, §5.10.4)
- Aliases, one word each: `NOP`, `JMP target`, `ANCHOR` (WAIT ALWAYS, ANC), `DELAY` (WAIT !ALWAYS, TR: always
  times out after TR), `PARK` (wait forever), `FAIL #k`, `NOT r`, `INC r`, `DEC r`. (§5.10.3)
- Output: the words, the configuration records, and a listing from every address to its source line, which the
  replay tool and divergence reports use to name the firmware line. (§5.10.5)

## 10. Example: the UART receiver's main loop

From `fw/uart/uart_rx.s` (lines 76–94; four lines that build the parity flag are left out and marked `…`). The host
configures the NCO period to one bit time and the anchor offset H to put tick 0 in the middle of the start bit; vp1 is
the receive pin, X counts bits, TR holds the number of data bits plus one if parity is on, and the RX FIFO receives
one word per character.

```
        WAIT P1                     ; arm only on an idle (high) line
        .wrap_target
start:  WAIT !P1, ANC               ; start bit seen (level): anchor in cycle d
        WAIT TICK                   ; tick 0 = start-bit centre
        JMP  P1, start              ; false start (glitch): the line is high again, re-arm
        CFGW SHIFT_CTL, Y           ; ISR LSB first (the previous frame left it MSB first)
        CTL  CRC_INIT               ; parity register <- 0, applied at tick 1 before data bit 0
        MOV  X, TR                  ; X = n + p
bit:    WAIT TICK
        INB  vp1                    ; raw pad at j = 1: d0 .. d(n-1), then the parity bit
        DJNZ X, bit
        …                           ; parity flag into ISR bit 0 (four instructions)
        WAIT TICK                   ; stop-bit centre
        JMP  !P1, ferr              ; stop-sampling instruction: 0 = frame error (maybe break)
        PUSH ISR                    ; FE = BRK = 0; full RX FIFO: dropped, OVERRUN <- 1, no stall
        .wrap                       ; -> start: the start wait issues r = 2 cycles after the stop sample
```

- `WAIT !P1, ANC` waits until vp1 reads low and re-phases the NCO in that cycle, so tick 0 falls at d + ⌈H⌉, the
  middle of the start bit, and tick k at d + ⌈H + k·P⌉. (§4.3, §2.6)
- `WAIT TICK` / `JMP P1, start`: at tick 0 the line must still be low, otherwise it was a glitch. (§4.3, §4.2, §5.4)
- `CFGW` sets the ISR shift direction from Y (the firmware switches it per frame); `CTL CRC_INIT` is a bank-1 strobe,
  applied at the next tick, that clears the engine's width-1 CRC used as the parity register. (§4.16, §4.17, §6.9)
- The bit loop `WAIT TICK; INB vp1; DJNZ X, bit` takes 3 cycles per bit; the INB right after the
  `WAIT TICK` samples the raw pin level. At 3 Mbaud a bit lasts 13.33 cycles at 40 MHz, so the loop has slack.
  (§3.4, §4.10, §4.8, §1.7)
- After the stop-bit tick, `JMP !P1, ferr` branches to the frame-error path (not shown) if the stop bit is low;
  otherwise `PUSH ISR` queues the character. NOSTALL is set in SHIFT_CTL, so a full RX FIFO drops the word and sets
  OVERRUN instead of stalling the receiver. (§4.11, §2.12)
- `.wrap` returns to `start` in 0 cycles. (§2.2.3)
