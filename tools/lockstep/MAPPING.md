# tools/lockstep/MAPPING.md — V2 name map: model export names to RTL names (W4-C)

Written 2026-11-19 by W4-C (role 乙). Decides isa L237-238 ("Until the V2 harness (W4) fixes the mapping to RTL
names, the model's export list ... is the provisional V2 name list") and u08 O-2 for the W4-W5 RTL, under the W4
plan 定5. This file states names and how they are compared; it describes no model behaviour and may be read by
the RTL author (甲). Spec citations are to tag `s13-w3c`.

Changed 2026-11-19 by the W4-C scope step (role 乙, `docs/plans/w4-c-scope/`, main-session ruling 15): the register-array
form of the `fifo` row (section 3) and the default FIFO rows in that form (W4-D D2 builds R+C registers
`core<n>_txf_mem_<k>`, `core<n>_rxf_mem_<k>`); `internal` rows `core<n>_stalling`; the `core<n>.RUN` encoding confirmed
(section 3, naming convention); the scope note of section 6. Written before the code.

Changed 2026-11-21 by the W4-D V2 core bench round 2 (role 乙, `docs/plans/w4-d-v2/` README 8.13; main-session ruling
25): the default rows `core<n>.ACC` read `signed core<n>_acc` (they read `acc_as_r core<n>_nco_r`). W4-E step E1 built
the NCO in the ACC form, register `core<n>_acc`, 25 bits, two's complement (hw/README.md 15.11.1, "rows `core<n>.ACC`
must therefore read `signed core<n>_acc`"). `core<n>.TICKP` -> `core<n>_tickp` and the E2 rows `core<n>.MODE` ->
`core<n>_mode`, `core0.INIT_HOLD`, `.O`, `.P`, `.V`, `.TR0` -> `core0_init_hold`, `core0_init_hold_o`, `_p`, `_v`, `_tr0`
were already the names the RTL uses (hw/README.md 15.11.1, 15.12.1); unchanged. The `acc_as_r` row kind stays (a
mapping file may still use it; README H.5 ⑤). Written before the code.

Changed 2026-11-21 by the W4 chip V2 round 1 (role 乙, `docs/plans/w4-chip-v2/`; main-session ruling 12), for the
names W4-G lists as new or changed (hw/README.md 16.2.6, 16.11 at commit 16ef800): the 15 rows `port.<n>.MEN` ..
`port.<n>.DIN` read the macro-side names `prog<n>_men` .. `prog<n>_din` (they read `core<n>_men` ..; G1 renamed
the ports, G2 drives them with the isa §3.3.3 values); the row `input const0 trace frame` is removed (G2 removed the
boundary inputs `trace`, `frame`); the OP input row was already `input OP op_valid op_type op_addr op_data`. The
chip rows of G1/G2 (`chip_osel_uo_<k>`, `chip_osel_uio_<j>`, `chip_listen_en_cpl`, `chip_rbv1/2`, `chip_rbe1/2`,
`chip_vis_prev`, `chip_cycle`, `chip_op_rej`, `chip_scrub_addr`, `chip_latch_*` with `signed chip_latch_err`,
`chip_divcnt`, `chip_tp0`, `chip_tp1`, the wires `chip_scrub_active`, `chip_param`, `chip_param2`) were already the
names the RTL uses; unchanged (`SCRUB.ACTIVE node chip_scrub_active` stays a node row: hw/README.md 16.11, 16.12).
The `--rtl cyclesim` side builds the G2 boundary (README H.6). Written before the code. After the first run
(docs/plans/w4-chip-v2/raw/r1-20261121101509.txt: the self-check of the default table on the G2 chip FAIL with exactly
102 `node-unresolved` problems, the 34 W4-F items of each core, the bit engine being a stub): section 4 item 5, which
permits `const0` for those items while the engine is a stub; the default table keeps their node rows.

Changed 2026-11-21 by the engine V2 (role 乙, `docs/plans/w4-f-v2/` README section 1; main-session rulings 40 and 42),
written before the code: W4-F built the bit engine (F1 174f833, F2 5488f22; hw/README.md 18.6, 18.10.8), so every one
of the 34 engine items of every core has its own RTL register under the default name. Section 4 item 5 is retired
(`const0` is no longer allowed for the 34 items; the item stays as a numbered note), and section 5's expectation for
`--rtl cyclesim` is PASS with the default table. The default table itself is unchanged.

Changed 2026-12-13 by W7-R4M (role 乙, `docs/plans/w7-r4m/`; main-session ruling W7-141, option (A)), written before the
code: the RTL of 4d5de8f5 (W7-R4) no longer has the named wires `core<n>_hold` (RUN AND INIT_HOLD; they were read only by
a pad tie that W7-R4 removed); the hold cycle itself is unchanged (isa L1574: a running, non-refetch cycle with
INIT_HOLD = 1). The rows `mon.<n>.hold` (n = 0, 1, 2) therefore read `derive core<n>.RUN=2 core<n>.INIT_HOLD=1`
instead of `node core<n>_hold`: a new row kind `derive` (section 3) whose value is 1 iff every term's item, read
through its own row before the edge (the state the row starts from), has the stated value. `core<n>.RUN` reads
`core<n>_run` (2 = RUN, section 3 naming convention); `core0.INIT_HOLD` reads `core0_init_hold`; on cores 1 and 2
`core<n>.INIT_HOLD` is `const0` (section 4 item 2), so their hold rows derive 0. Every item stays compared in every row
(README H.5 rule 1); no item list, scope list or `const0` count changes (44). Self-check problem kind `derive-term`
(section 5). In a scope run a term whose item the scope leaves out is not read and counts as 0, and needs no row (README
H.10: left-out items are neither read nor compared, and a scope mapping may omit their rows): scope D leaves out
`core<n>.INIT_HOLD` (rule D3 of `docs/plans/w4-d-v2/README.md` section 3 keeps it 0), so in a scope D run
`mon.<n>.hold` is 0 whatever `core<n>.RUN` reads, and an INIT hold in a scope D stimulus (which its rules exclude)
would show as a mismatch. The `--rtl model` adapter presents the terms' nodes before the edge from the model's state
before the step (the reset state in a reset row, README H.4).

## 1 Items

An *item* is one thing the harness compares (README section H.5):

- pre items (read before the clock edge of row K, against the model's `outputs` of that row): `pad.uo_out`
  (7 bits, `uo_out[6:0]`), `pad.uio_out`, `pad.uio_oe`, `pc.<n>`, `port.<n>.MEN`, `.WEN`, `.REN`, `.ADDR`, `.DIN`,
  `mon.<n>.refetch`, `.issue`, `.stall`, `.retire`, `.trap`, `.hold`, `.halted` (n = 0, 1, 2; isa §3.3.3, §3.14.8);
- post items (read after the edge, against `Model.export` after the step): the fixed export list (section 2), the
  FIFO entries `core<n>.TXF.k`, `core<n>.RXF.k` (k < COUNT) through the rows `core<n>.TXF`, `core<n>.RXF`.

## 2 The fixed export list (model delivery 7; isa L240-243; A2 ruling A10)

The model exports the same names for every core and every build: 40 chip names, then for each core 102 names
(346 in all), plus the FIFO entries. The harness holds this list and requires it in every row (README H.5 rule 9;
any missing or extra name is `RESULT ERROR`). The list, in export order, is the item column of the post rows of
section 3 without the `core<n>.TXF` / `core<n>.RXF` rows; `lockstep.exe names` prints it.

## 3 The default mapping table

Text form (`lockstep.exe mapping` prints it; `--mapping FILE` reads a file of this form): `#` comment lines; one
row per line, tokens separated by blanks:

| row | meaning |
|---|---|
| `ITEM node NAME` | the RTL node NAME (port, register or named wire), unsigned |
| `ITEM signed NAME` | NAME holds a two's-complement value: sign-extended from NAME's width, compared with the model's logical value (定5 ⑦) |
| `ITEM cpl NAME INIT` | NAME is the stored flip-flop of a register with non-zero reset value INIT (RD-41, hw/README.md §3.3): value = NAME XOR INIT |
| `ITEM acc_as_r NAME` | NAME holds the NCO remaining phase R (isa §7.3.3): compared with max(NCO_PER, 0x100) - ACC (定5 ⑤) |
| `core<n>.TXF fifo MEM RD` (and RXF) | RD is the read-pointer register. MEM is either the FIFO storage memory: entry k = MEM[(RD + k) mod FIFO_DEPTH] (定5 ⑥); or, when MEM ends in `_<k>`, the register-array form: the R+C registers MEM_0 .. MEM_<FIFO_DEPTH-1> (MEM with `<k>` replaced by the decimal k), entry j = register MEM_<(RD + j) mod FIFO_DEPTH> (W4-C scope step, ruling 15) |
| `ITEM const0 -` | the RTL has no such state; the model's value must be 0. Allowed only for the closed list of section 4 |
| `ITEM derive NAME=V...` | (W7-R4M, 2026-12-13) a pre item derived from other rows: 1 iff every NAME, a scalar post item of this table read through its own row (`node`, `signed`, `cpl` or `const0`) before the edge, has the value V (a decimal or 0x number), else 0. At least one term, each NAME once. The row names no RTL node itself; the self-check resolves the nodes of its terms' rows (section 5). In a scope run a term whose item is left out counts as 0 and is not read (README H.10) |
| `input rst_sync_n NAME` | the active-low reset input of the boundary: 0 in every reset-block row |
| `input M NAME` | the 13-bit boundary input M (isa §1.5) |
| `input OP VALID TYPE ADDR DATA` | the OP-bus ports (isa A.8: valid 1, type 3, addr 10, data 16 bits) |
| `input const0 NAME...` | inputs tied to 0 (TRACE[3:0] and FRAME in W4-W5, RD-38, until W4-G G2 removed them; the default table has none since 2026-11-21) |
| `internal NAME REASON...` | an RTL register or memory that is deliberately not compared, with the reason (at least 15 characters) |

The register-array form (added 2026-11-19 by the W4-C scope step after the main session's ruling 15; W4-D D2 built
the FIFO storage this way, hw/README 15.9.2: T6 requires R+C flip-flops, which a memory array is not). `<k>` may
appear only in the MEM of a `fifo` row, exactly once, as the suffix `_<k>`; anywhere else (in a node, a read pointer,
an `internal` name, or in the middle of MEM) it is a mapping parse error (`mapping line N: ...`). FIFO_DEPTH is the
RTL side's build: the stimulus's (H.2 `fifo_depth`; for `lockstep.exe selfcheck`, the `--build`), changed only by an
`rtl-build` fault (README H.6, `--rtl model` only; amended after the scope step's first green run, README introduction). The harness reads storage word s
through the side's `read_mem MEM s` for both forms (README H.6); the self-check expands a register-array MEM to its
FIFO_DEPTH register names (README H.6 (b), (d)).

Naming convention used by the default table (the RTL author names registers this way, or the table changes):

- pads: the boundary's output ports `uo_out_lo`, `uio_out`, `uio_oe` (as `hw/rtl` names them now);
- P1 monitors and PCs: the isa §3.14.8 names `core<n>_refetch` ... `core<n>_halted`, `core<n>_pc`, except `core<n>_hold`, which the RTL no longer has since W7-R4 (4d5de8f5): `mon.<n>.hold` is a `derive` row (introduction, "Changed 2026-12-13");
- program-SRAM port: the macro-side names `prog<n>_men`, `prog<n>_wen`, `prog<n>_ren`, `prog<n>_addr`, `prog<n>_din`
  (W4-G, hw/README.md 16.2.6 and 16.11: they carry the isa §3.3.3 values; until 2026-11-21 `core<n>_men` ..);
- state: chip item `NAME` -> `chip_<name>`, core item `core<n>.NAME` -> `core<n>_<name>`, where `<name>` is NAME in
  lower case with every `.` replaced by `_` (`core0.TXHOLD.VALUE` -> `core0_txhold_value`, `core0.CFG.0x0A` ->
  `core0_cfg_0x0a`, `OSEL_UO.3` -> `chip_osel_uo_3`);
- `core<n>.RUN` -> `node core<n>_run`, unsigned: the export item RUN uses the encoding of isa A.9 CORE_STAT [1:0]
  ("0 HALTED, 1 FETCH, 2 RUN", L10600 at `s13-w4a`), the same as the RTL register `core<n>_run` (hw/README 15.1);
  the main session checked the model's export against it (ruling 15, 2026-11-19 22:4xZ), so the row is unchanged;
- exceptions: `core<n>.DOUT` -> the Cyclesim stand-in's register `prog_sram_<n>_standin_dout` (hw/rtl/sram.ml; DOUT
  is the SRAM's own output register); `core<n>.ACC` -> `signed core<n>_acc` (the ACC form that W4-E E1 built, 25
  bits, hw/README 15.11.1; until 2026-11-21 the row read `acc_as_r core<n>_nco_r`, the remaining-phase form, which a
  mapping file may still use); registers with a non-zero reset value (`LISTEN_EN` = 1,
  `core<n>.CFG.0x10` = 0xFF00) -> `cpl <name>_cpl INIT`; `LATCH.ERR` -> `signed`; FIFO storage in the register-array
  form, registers `core<n>_txf_mem_<k>` (k < FIFO_DEPTH; row `core<n>.TXF fifo core<n>_txf_mem_<k> core<n>_txf_rd`),
  read pointer `core<n>_txf_rd`, count `core<n>_txf_count` (RX likewise; hw/README 15.9.2);
- the per-core stall register `core<n>_stalling` (rd RD-01; hw/README 15.1) is listed `internal`: it is not an
  export item (README H.5 rule ⑩); in every execute row the model's and the RTL's `mon.<n>.issue` = NOT stalling of
  the state before the row (hw/README 15.2 `issue = exec & ~stalling`; isa §3.1.2: a stall cycle follows the
  issue), and after every running row (refetch, hold, execute) stalling = that row's `mon.<n>.stall`, except in a
  row with an accepted per-core RESET OP for core n, which clears it (isa §3.14.7), and in a chip reset; both
  monitors are compared every row, so a wrong stalling bit shows in the next execute row; while a core is HALTED
  the bit holds its value unused (the refetch clears it);
- the boundary's input ports as `hw/rtl` names them now (W4-G G2, hw/README.md 16.9.5): `rst_sync_n`, `ext` (M), the
  OP ports `op_valid`, `op_type`, `op_addr`, `op_data`; no `input const0` row (G2 removed `trace`, `frame`).

The Cyclesim side resolves NAME by the exact Cyclesim name or, failing that, by the unique signal whose name ends in
`$NAME` (a block path prefix such as `u_core0$` is allowed); no match or two matches is a self-check problem.

<!-- mapping-table begin -->
```
input rst_sync_n rst_sync_n
input M ext
input OP op_valid op_type op_addr op_data
pad.uo_out node uo_out_lo
pad.uio_out node uio_out
pad.uio_oe node uio_oe
pc.0 node core0_pc
pc.1 node core1_pc
pc.2 node core2_pc
port.0.MEN node prog0_men
port.0.WEN node prog0_wen
port.0.REN node prog0_ren
port.0.ADDR node prog0_addr
port.0.DIN node prog0_din
port.1.MEN node prog1_men
port.1.WEN node prog1_wen
port.1.REN node prog1_ren
port.1.ADDR node prog1_addr
port.1.DIN node prog1_din
port.2.MEN node prog2_men
port.2.WEN node prog2_wen
port.2.REN node prog2_ren
port.2.ADDR node prog2_addr
port.2.DIN node prog2_din
mon.0.refetch node core0_refetch
mon.0.issue node core0_issue
mon.0.stall node core0_stall
mon.0.retire node core0_retire
mon.0.trap node core0_trap
mon.0.hold derive core0.RUN=2 core0.INIT_HOLD=1
mon.0.halted node core0_halted
mon.1.refetch node core1_refetch
mon.1.issue node core1_issue
mon.1.stall node core1_stall
mon.1.retire node core1_retire
mon.1.trap node core1_trap
mon.1.hold derive core1.RUN=2 core1.INIT_HOLD=1
mon.1.halted node core1_halted
mon.2.refetch node core2_refetch
mon.2.issue node core2_issue
mon.2.stall node core2_stall
mon.2.retire node core2_retire
mon.2.trap node core2_trap
mon.2.hold derive core2.RUN=2 core2.INIT_HOLD=1
mon.2.halted node core2_halted
EVT node chip_evt
CYCLE node chip_cycle
VIS_PREV node chip_vis_prev
RBV1 node chip_rbv1
RBV2 node chip_rbv2
RBE1 node chip_rbe1
RBE2 node chip_rbe2
LATCH.KIND node chip_latch_kind
LATCH.CYCLE node chip_latch_cycle
LATCH.CORE node chip_latch_core
LATCH.PC node chip_latch_pc
LATCH.VPIN node chip_latch_vpin
LATCH.EXPECTED node chip_latch_expected
LATCH.OBSERVED node chip_latch_observed
LATCH.ERR signed chip_latch_err
LATCH.CODE node chip_latch_code
DIVCNT node chip_divcnt
TP0 node chip_tp0
TP1 node chip_tp1
OP_REJ node chip_op_rej
LISTEN_EN cpl chip_listen_en_cpl 0x1
SCRUB.ACTIVE node chip_scrub_active
SCRUB.ADDR node chip_scrub_addr
PARAM node chip_param
PARAM2 node chip_param2
OSEL_UO.0 node chip_osel_uo_0
OSEL_UO.1 node chip_osel_uo_1
OSEL_UO.2 node chip_osel_uo_2
OSEL_UO.3 node chip_osel_uo_3
OSEL_UO.4 node chip_osel_uo_4
OSEL_UO.5 node chip_osel_uo_5
OSEL_UO.6 node chip_osel_uo_6
OSEL_UIO.0 node chip_osel_uio_0
OSEL_UIO.1 node chip_osel_uio_1
OSEL_UIO.2 node chip_osel_uio_2
OSEL_UIO.3 node chip_osel_uio_3
OSEL_UIO.4 node chip_osel_uio_4
OSEL_UIO.5 node chip_osel_uio_5
OSEL_UIO.6 node chip_osel_uio_6
OSEL_UIO.7 node chip_osel_uio_7
core0.PC node core0_pc
core0.RUN node core0_run
core0.STEP node core0_step
core0.RAN node core0_ran
core0.DOUT node prog_sram_0_standin_dout
core0.X node core0_x
core0.Y node core0_y
core0.ISR node core0_isr
core0.ISR_CNT node core0_isr_cnt
core0.BITC node core0_bitc
core0.OSR node core0_osr
core0.OSR_CNT node core0_osr_cnt
core0.T node core0_t
core0.PS node core0_ps
core0.TR node core0_tr
core0.TOUT node core0_tout
core0.ACC signed core0_acc
core0.TICKP node core0_tickp
core0.TXHOLD.VALID node core0_txhold_valid
core0.TXHOLD.VALUE node core0_txhold_value
core0.TXHOLD.IDLE node core0_txhold_idle
core0.TXHOLD.F node core0_txhold_f
core0.REQ.CRC_INIT node core0_req_crc_init
core0.REQ.BE_RESET node core0_req_be_reset
core0.REQ.PKT_TX_START node core0_req_pkt_tx_start
core0.REQ.PKT_TX_END node core0_req_pkt_tx_end
core0.REQ.OUTCRC node core0_req_outcrc
core0.CRC_OK node core0_crc_ok
core0.STUFF_ERR node core0_stuff_err
core0.PKT_EOP node core0_pkt_eop
core0.BARE_EOP node core0_bare_eop
core0.OUT node core0_out
core0.OE node core0_oe
core0.UNDERRUN node core0_underrun
core0.OVERRUN node core0_overrun
core0.ILL node core0_ill
core0.MODE node core0_mode
core0.INIT_HOLD node core0_init_hold
core0.INIT_HOLD.O node core0_init_hold_o
core0.INIT_HOLD.P node core0_init_hold_p
core0.INIT_HOLD.V node core0_init_hold_v
core0.INIT_HOLD.TR0 node core0_init_hold_tr0
core0.TXF.COUNT node core0_txf_count
core0.RXF.COUNT node core0_rxf_count
core0.TXF fifo core0_txf_mem_<k> core0_txf_rd
core0.RXF fifo core0_rxf_mem_<k> core0_rxf_rd
core0.CFG.0x00 node core0_cfg_0x00
core0.CFG.0x01 node core0_cfg_0x01
core0.CFG.0x02 node core0_cfg_0x02
core0.CFG.0x03 node core0_cfg_0x03
core0.CFG.0x04 node core0_cfg_0x04
core0.CFG.0x05 node core0_cfg_0x05
core0.CFG.0x06 node core0_cfg_0x06
core0.CFG.0x08 node core0_cfg_0x08
core0.CFG.0x09 node core0_cfg_0x09
core0.CFG.0x0A node core0_cfg_0x0a
core0.CFG.0x0B node core0_cfg_0x0b
core0.CFG.0x0C node core0_cfg_0x0c
core0.CFG.0x0D node core0_cfg_0x0d
core0.CFG.0x0E node core0_cfg_0x0e
core0.CFG.0x10 cpl core0_cfg_0x10_cpl 0xFF00
core0.CFG.0x11 node core0_cfg_0x11
core0.CFG.0x12 node core0_cfg_0x12
core0.CFG.0x13 node core0_cfg_0x13
core0.CFG.0x14 node core0_cfg_0x14
core0.CFG.0x15 node core0_cfg_0x15
core0.CFG.0x18 node core0_cfg_0x18
core0.CFG.0x19 node core0_cfg_0x19
core0.NRZI_ST node core0_nrzi_st
core0.STUFF_CNT node core0_stuff_cnt
core0.CRC_R node core0_crc_r
core0.TX_PH node core0_tx_ph
core0.SLOT_CNT node core0_slot_cnt
core0.CRC_P node core0_crc_p
core0.END_P node core0_end_p
core0.RXBIT node core0_rxbit
core0.TXCLS node core0_txcls
core0.SYNC_Z node core0_sync_z
core0.PIDREG node core0_pidreg
core0.RX_BITS node core0_rx_bits
core0.HB node core0_hb
core0.CRC_BB node core0_crc_bb
core0.STF_PEND node core0_stf_pend
core0.STF_STK node core0_stf_stk
core0.ACC_L node core0_acc_l
core0.SE0_CNT node core0_se0_cnt
core0.EOPQ node core0_eopq
core0.RX_PH node core0_rx_ph
core0.LAST_JK node core0_last_jk
core0.SHD.0.K node core0_shd_0_k
core0.SHD.0.Y node core0_shd_0_y
core0.SHD.0.A node core0_shd_0_a
core0.SHD.1.K node core0_shd_1_k
core0.SHD.1.Y node core0_shd_1_y
core0.SHD.1.A node core0_shd_1_a
core0.SHD.2.K node core0_shd_2_k
core0.SHD.2.Y node core0_shd_2_y
core0.SHD.2.A node core0_shd_2_a
core0.SHD.3.K node core0_shd_3_k
core0.SHD.3.Y node core0_shd_3_y
core0.SHD.3.A node core0_shd_3_a
core0.LEARN.LVL node core0_learn_lvl
core0.LEARN.VALID node core0_learn_valid
core0.LEARN.REQ node core0_learn_req
core1.PC node core1_pc
core1.RUN node core1_run
core1.STEP node core1_step
core1.RAN node core1_ran
core1.DOUT node prog_sram_1_standin_dout
core1.X node core1_x
core1.Y node core1_y
core1.ISR node core1_isr
core1.ISR_CNT node core1_isr_cnt
core1.BITC node core1_bitc
core1.OSR node core1_osr
core1.OSR_CNT node core1_osr_cnt
core1.T node core1_t
core1.PS node core1_ps
core1.TR node core1_tr
core1.TOUT node core1_tout
core1.ACC signed core1_acc
core1.TICKP node core1_tickp
core1.TXHOLD.VALID node core1_txhold_valid
core1.TXHOLD.VALUE node core1_txhold_value
core1.TXHOLD.IDLE node core1_txhold_idle
core1.TXHOLD.F node core1_txhold_f
core1.REQ.CRC_INIT node core1_req_crc_init
core1.REQ.BE_RESET node core1_req_be_reset
core1.REQ.PKT_TX_START node core1_req_pkt_tx_start
core1.REQ.PKT_TX_END node core1_req_pkt_tx_end
core1.REQ.OUTCRC node core1_req_outcrc
core1.CRC_OK node core1_crc_ok
core1.STUFF_ERR node core1_stuff_err
core1.PKT_EOP node core1_pkt_eop
core1.BARE_EOP node core1_bare_eop
core1.OUT node core1_out
core1.OE node core1_oe
core1.UNDERRUN node core1_underrun
core1.OVERRUN node core1_overrun
core1.ILL node core1_ill
core1.MODE node core1_mode
core1.INIT_HOLD const0 -
core1.INIT_HOLD.O const0 -
core1.INIT_HOLD.P const0 -
core1.INIT_HOLD.V const0 -
core1.INIT_HOLD.TR0 const0 -
core1.TXF.COUNT node core1_txf_count
core1.RXF.COUNT node core1_rxf_count
core1.TXF fifo core1_txf_mem_<k> core1_txf_rd
core1.RXF fifo core1_rxf_mem_<k> core1_rxf_rd
core1.CFG.0x00 node core1_cfg_0x00
core1.CFG.0x01 node core1_cfg_0x01
core1.CFG.0x02 node core1_cfg_0x02
core1.CFG.0x03 node core1_cfg_0x03
core1.CFG.0x04 node core1_cfg_0x04
core1.CFG.0x05 node core1_cfg_0x05
core1.CFG.0x06 node core1_cfg_0x06
core1.CFG.0x08 node core1_cfg_0x08
core1.CFG.0x09 node core1_cfg_0x09
core1.CFG.0x0A node core1_cfg_0x0a
core1.CFG.0x0B node core1_cfg_0x0b
core1.CFG.0x0C node core1_cfg_0x0c
core1.CFG.0x0D node core1_cfg_0x0d
core1.CFG.0x0E node core1_cfg_0x0e
core1.CFG.0x10 cpl core1_cfg_0x10_cpl 0xFF00
core1.CFG.0x11 node core1_cfg_0x11
core1.CFG.0x12 node core1_cfg_0x12
core1.CFG.0x13 node core1_cfg_0x13
core1.CFG.0x14 node core1_cfg_0x14
core1.CFG.0x15 node core1_cfg_0x15
core1.CFG.0x18 const0 -
core1.CFG.0x19 const0 -
core1.NRZI_ST node core1_nrzi_st
core1.STUFF_CNT node core1_stuff_cnt
core1.CRC_R node core1_crc_r
core1.TX_PH node core1_tx_ph
core1.SLOT_CNT node core1_slot_cnt
core1.CRC_P node core1_crc_p
core1.END_P node core1_end_p
core1.RXBIT node core1_rxbit
core1.TXCLS node core1_txcls
core1.SYNC_Z node core1_sync_z
core1.PIDREG node core1_pidreg
core1.RX_BITS node core1_rx_bits
core1.HB node core1_hb
core1.CRC_BB node core1_crc_bb
core1.STF_PEND node core1_stf_pend
core1.STF_STK node core1_stf_stk
core1.ACC_L node core1_acc_l
core1.SE0_CNT node core1_se0_cnt
core1.EOPQ node core1_eopq
core1.RX_PH node core1_rx_ph
core1.LAST_JK node core1_last_jk
core1.SHD.0.K const0 -
core1.SHD.0.Y const0 -
core1.SHD.0.A const0 -
core1.SHD.1.K const0 -
core1.SHD.1.Y const0 -
core1.SHD.1.A const0 -
core1.SHD.2.K const0 -
core1.SHD.2.Y const0 -
core1.SHD.2.A const0 -
core1.SHD.3.K const0 -
core1.SHD.3.Y const0 -
core1.SHD.3.A const0 -
core1.LEARN.LVL const0 -
core1.LEARN.VALID const0 -
core1.LEARN.REQ const0 -
core2.PC node core2_pc
core2.RUN node core2_run
core2.STEP node core2_step
core2.RAN node core2_ran
core2.DOUT node prog_sram_2_standin_dout
core2.X node core2_x
core2.Y node core2_y
core2.ISR node core2_isr
core2.ISR_CNT node core2_isr_cnt
core2.BITC node core2_bitc
core2.OSR node core2_osr
core2.OSR_CNT node core2_osr_cnt
core2.T node core2_t
core2.PS node core2_ps
core2.TR node core2_tr
core2.TOUT node core2_tout
core2.ACC signed core2_acc
core2.TICKP node core2_tickp
core2.TXHOLD.VALID node core2_txhold_valid
core2.TXHOLD.VALUE node core2_txhold_value
core2.TXHOLD.IDLE node core2_txhold_idle
core2.TXHOLD.F node core2_txhold_f
core2.REQ.CRC_INIT node core2_req_crc_init
core2.REQ.BE_RESET node core2_req_be_reset
core2.REQ.PKT_TX_START node core2_req_pkt_tx_start
core2.REQ.PKT_TX_END node core2_req_pkt_tx_end
core2.REQ.OUTCRC node core2_req_outcrc
core2.CRC_OK node core2_crc_ok
core2.STUFF_ERR node core2_stuff_err
core2.PKT_EOP node core2_pkt_eop
core2.BARE_EOP node core2_bare_eop
core2.OUT node core2_out
core2.OE node core2_oe
core2.UNDERRUN node core2_underrun
core2.OVERRUN node core2_overrun
core2.ILL node core2_ill
core2.MODE node core2_mode
core2.INIT_HOLD const0 -
core2.INIT_HOLD.O const0 -
core2.INIT_HOLD.P const0 -
core2.INIT_HOLD.V const0 -
core2.INIT_HOLD.TR0 const0 -
core2.TXF.COUNT node core2_txf_count
core2.RXF.COUNT node core2_rxf_count
core2.TXF fifo core2_txf_mem_<k> core2_txf_rd
core2.RXF fifo core2_rxf_mem_<k> core2_rxf_rd
core2.CFG.0x00 node core2_cfg_0x00
core2.CFG.0x01 node core2_cfg_0x01
core2.CFG.0x02 node core2_cfg_0x02
core2.CFG.0x03 node core2_cfg_0x03
core2.CFG.0x04 node core2_cfg_0x04
core2.CFG.0x05 node core2_cfg_0x05
core2.CFG.0x06 node core2_cfg_0x06
core2.CFG.0x08 node core2_cfg_0x08
core2.CFG.0x09 node core2_cfg_0x09
core2.CFG.0x0A node core2_cfg_0x0a
core2.CFG.0x0B node core2_cfg_0x0b
core2.CFG.0x0C node core2_cfg_0x0c
core2.CFG.0x0D node core2_cfg_0x0d
core2.CFG.0x0E node core2_cfg_0x0e
core2.CFG.0x10 cpl core2_cfg_0x10_cpl 0xFF00
core2.CFG.0x11 node core2_cfg_0x11
core2.CFG.0x12 node core2_cfg_0x12
core2.CFG.0x13 node core2_cfg_0x13
core2.CFG.0x14 node core2_cfg_0x14
core2.CFG.0x15 node core2_cfg_0x15
core2.CFG.0x18 const0 -
core2.CFG.0x19 const0 -
core2.NRZI_ST node core2_nrzi_st
core2.STUFF_CNT node core2_stuff_cnt
core2.CRC_R node core2_crc_r
core2.TX_PH node core2_tx_ph
core2.SLOT_CNT node core2_slot_cnt
core2.CRC_P node core2_crc_p
core2.END_P node core2_end_p
core2.RXBIT node core2_rxbit
core2.TXCLS node core2_txcls
core2.SYNC_Z node core2_sync_z
core2.PIDREG node core2_pidreg
core2.RX_BITS node core2_rx_bits
core2.HB node core2_hb
core2.CRC_BB node core2_crc_bb
core2.STF_PEND node core2_stf_pend
core2.STF_STK node core2_stf_stk
core2.ACC_L node core2_acc_l
core2.SE0_CNT node core2_se0_cnt
core2.EOPQ node core2_eopq
core2.RX_PH node core2_rx_ph
core2.LAST_JK node core2_last_jk
core2.SHD.0.K const0 -
core2.SHD.0.Y const0 -
core2.SHD.0.A const0 -
core2.SHD.1.K const0 -
core2.SHD.1.Y const0 -
core2.SHD.1.A const0 -
core2.SHD.2.K const0 -
core2.SHD.2.Y const0 -
core2.SHD.2.A const0 -
core2.SHD.3.K const0 -
core2.SHD.3.Y const0 -
core2.SHD.3.A const0 -
core2.LEARN.LVL const0 -
core2.LEARN.VALID const0 -
core2.LEARN.REQ const0 -
internal prog_sram_0_standin_mem program SRAM array: not an export item, observable through port.0.* and core0.DOUT (u08 section 2.1)
internal prog_sram_1_standin_mem program SRAM array: not an export item, observable through port.1.* and core1.DOUT (u08 section 2.1)
internal prog_sram_2_standin_mem program SRAM array: not an export item, observable through port.2.* and core2.DOUT (u08 section 2.1)
internal core0_stalling stall state of rd RD-01, not an export item (README H.5 rule 10): seen through mon.0.issue (= NOT it in every execute row) and mon.0.stall, both compared every row
internal core1_stalling stall state of rd RD-01, not an export item (README H.5 rule 10): seen through mon.1.issue (= NOT it in every execute row) and mon.1.stall, both compared every row
internal core2_stalling stall state of rd RD-01, not an export item (README H.5 rule 10): seen through mon.2.issue (= NOT it in every execute row) and mon.2.stall, both compared every row
```
<!-- mapping-table end -->

## 4 The closed list of `const0` names (README H.5 rule 9)

For the stimulus's build B, exactly these names may be mapped `const0`:

1. `core<n>.SHD.<v>.K|Y|A` for every core n without a shadow unit (SHD_PRESENT[n] = 0; isa §8.2.3, L240-243: the
   items are build-absent), and `core<n>.LEARN.LVL|VALID|REQ` for every such core. Since W6-C1 (2026-12-01; plan W6
   W定2, ruling W6-15; docs/plans/w6-c1/README.md): core0's SHD rows name the W6-B1 registers `core0_shd_<v>_k`, `_y`,
   `_a` (hw/README-shadow.md section 5) and may not be `const0`. Since W6-C4 (2026-12-01; ruling W6-27 (3);
   docs/plans/w6-c4/README.md section 2): core0's LEARN rows name the W6-B2 registers `core0_learn_lvl`, `_valid`,
   `_req` (hw/README-shadow.md section 9.4) and may not be `const0` (from W6-C1 to W6-C4 they were, "until W6-B2").
   Rule 14 (README H.5) makes a non-zero core1/core2 SHD.* or LEARN.* `RESULT INVALID`. From 2026-11-19 to W6-C1 (W4
   plan 定3) the item allowed SHD and LEARN of every core. Mapping files that still map core0.SHD `const0`
   (docs/plans/w4-h-v2/map-follow.txt) fail the self-check from W6-C1 on (`const0-not-allowed`); a run at a hw pin
   without the shadow unit (7a004fa and every pin before W6-B1's RTL) uses the harness of a commit before W6-C1, since
   the default rows `core0_shd_*` do not resolve there (12 `node-unresolved`); likewise a run at a hw pin without
   LEARN (W6-B1's e9893924 and every pin before W6-B2's RTL) uses the harness of a commit before W6-C4 (3
   `node-unresolved` of `core0_learn_*` with the default table).
2. `core<n>.INIT_HOLD`, `core<n>.INIT_HOLD.O|P|V|TR0` for every core n that does not have INIT (INIT_RTL = 0 or no
   shadow unit on n; isa L240-243, L595).
3. `LATCH.KIND|CYCLE|CORE|PC|VPIN|EXPECTED|OBSERVED|ERR|CODE`, `DIVCNT`, `TP0`, `TP1` when LATCH_PRESENT = 0.
4. `core<n>.CFG.0x18`, `core<n>.CFG.0x19` for every core n without a shadow unit (isa §2.15.3: core0 only).
5. Retired 2026-11-21 (engine V2, `docs/plans/w4-f-v2/` README 1.1; ruling 42); no name is allowed by it. It was
   added 2026-11-21 by the W4 chip V2 round 1 for the 34 bit-engine items of every core, `core<n>.TXHOLD.VALID|VALUE|IDLE|F`,
   `core<n>.REQ.CRC_INIT|BE_RESET|PKT_TX_START|PKT_TX_END|OUTCRC`, `core<n>.CRC_OK`, `.STUFF_ERR`, `.PKT_EOP`, `.BARE_EOP`,
   `.NRZI_ST`, `.STUFF_CNT`, `.CRC_R`, `.TX_PH`, `.SLOT_CNT`, `.CRC_P`, `.END_P`, `.RXBIT`, `.TXCLS`, `.SYNC_Z`, `.PIDREG`,
   `.RX_BITS`, `.HB`, `.CRC_BB`, `.STF_PEND`, `.STF_STK`, `.ACC_L`, `.SE0_CNT`, `.EOPQ`, `.RX_PH`, `.LAST_JK`, while the
   RTL's bit engine was the `Engine` stub of hw/README.md 15.4 (no state register). W4-F built the engine (F1 174f833,
   F2 5488f22): each of these items has its RTL register `core<n>_<name>` (hw/README.md 18.6, 18.10.8), which the
   default rows name. What still names this item: the mapping files docs/plans/w4-chip-v2/map-chip.txt (chip V2
   rounds 1-2, pins 16ef800, 7185c30) and docs/plans/w4-h-v2/map-follow.txt (follow bench, pin 12281ae), records of
   runs at pins before W4-F. They fail the self-check from now on (`const0-not-allowed`; at an engine pin also
   `register-unmapped` of the 102 engine registers): a re-run at those pins uses the harness of a commit before this
   change, a run at an engine pin the default rows. Since 2026-11-22: map-follow.txt has the default rows for these
   items (4411982, ruling 52), and map-chip.txt is marked RETIRED in its header (ruling 52; docs/plans/w4-chip-v2/
   README.md section 7): no run uses it; it is kept only as the record of rounds 1-2 and as a table the self-check
   must refuse at an engine pin (tests C15 of docs/plans/w4-ding3 and redA-chip of docs/plans/w4-f-v2/job.sh).

A `const0` row for any other name is a self-check problem (`const0-not-allowed`). In the W6 build (W6-C1; the build
constants of the W4-W5 build) the default table uses 44 `const0` rows since W6-C4: list 1 on core1 and core2 (30),
list 2 on core1 and core2 (10), list 4 on core1 and core2 (4); item 5 is retired. (59 from 2026-11-21 to W6-C1: list 1
on all three cores, 45; 47 from W6-C1 to W6-C4: list 1 on core1 and core2 and core0's LEARN, 33.)

## 5 The structural self-check

Run first by every `lockstep.exe run` and alone by `lockstep.exe selfcheck` (README H.6). Problems, one line each
(`SELFCHECK problem <kind> <name>: <detail>`):

| kind | when |
|---|---|
| `item-unmapped` | an item (section 1, the fixed list of section 2, `core<n>.TXF`/`RXF`) has no row (in a scope run, README H.10: only an item of the compared list) |
| `item-duplicate` | an item has two rows |
| `item-unknown` | a row names an item that does not exist |
| `node-unresolved` | a row's RTL node does not resolve on the RTL side (a register-array FIFO row: each of its FIFO_DEPTH registers; in a scope run, README H.10: rows of compared items only) |
| `input-unresolved` | an `input` binding names a port the RTL side does not have, or a binding is missing |
| `const0-not-allowed` | a `const0` row for a name outside section 4 |
| `register-unmapped` | an RTL register or memory is named by no row and not listed `internal` |
| `internal-unknown` | an `internal` row names a register or memory the RTL side does not have |
| `derive-term` | (W7-R4M) a `derive` row of a post item, or a term that is not a scalar post item (a pre item, `core<n>.TXF`/`RXF`, an unknown name), has no mapping row (not required for a term the scope of a scope run leaves out), or whose row is not `node`, `signed`, `cpl` or `const0`; a compared `derive` row whose terms' nodes do not resolve is `node-unresolved` of the derived item |

`SELFCHECK PASS (<a> items, <r> RTL registers and memories, <c> const0)` or `SELFCHECK FAIL <n> problems`.
Expected today: `--rtl model` PASS (the adapter presents exactly the table's names, the internal rows included);
`--rtl cyclesim` on the boundary of the W7-R4 pin (4d5de8f5) PASS with the default table since W7-R4M (2026-12-13),
and FAIL with exactly 3 problems `node-unresolved mon.<n>.hold` with the table before it (`node core<n>_hold`; harness
tests `w7r4m.cyclesim_default_resolves`, `w7r4m.cyclesim_old_table_hold_unresolved`); at a pin before W7-R4 the
default table resolves `core<n>_run` and `core0_init_hold` as well (the derive rows name no new node); before that:
`--rtl cyclesim` on the boundary of a pin with the W6-B2 LEARN registers (c5cb5a1a and later) PASS with the default
table: every row resolves, no register unmapped, 44 `const0` (harness tests `cyclesim.g2_selfcheck_w4f`,
`cyclesim.engine_registers_mapped`, `w6c4.cyclesim_selfcheck_core0_learn`); on the boundary of a pin with the W6-B1
shadow unit but without LEARN (e9893924 up to W6-B2's RTL) the default table since W6-C4 is FAIL with exactly 3
problems, `node-unresolved` of `core0.LEARN.LVL|VALID|REQ` (it was PASS with 47 `const0` from W6-C1 to W6-C4, and the
W6-C1 table was FAIL with 3 `register-unmapped core0_learn_*` at the W6-B2 pins); on the boundary of an engine pin
without the shadow unit (W4-F, 174f833 and later, up to W6-B1's RTL) the default table since W6-C1 is FAIL with
`node-unresolved` of `core0.SHD.<v>.K|Y|A` (12; since W6-C4 also the 3 core0.LEARN rows; item 1; it was PASS with 59
`const0` before W6-C1); a table with the 102 engine rows `const0` (such as
`docs/plans/w4-chip-v2/map-chip.txt`) FAIL with 102 `const0-not-allowed` and 102 `register-unmapped` problems (test
`cyclesim.g2_selfcheck_pass_w4f_const0`). On the G2 boundary before W4-F (pins 16ef800 to 7185c30) the default table
was FAIL with exactly 102 problems, `node-unresolved` of the 34 W4-F items of each core, and PASS with those rows
`const0` (item 5, now retired). `--rtl cyclesim-g1` (the deprecated `Stubs.Boundary`) FAIL: no OP ports
(`input-unresolved OP`). Until 2026-11-21 `--rtl cyclesim` built `Stubs.Boundary` and was FAIL (W4-A skeleton: no
state registers; W4-D D1/D2: the core state existed, the chip state and the OP ports did not).

## 6 Not compared (README H.5 rule 13) and why

- the program SRAM array (`internal` rows above): not an export item; observable through `port.<n>.*` and DOUT;
- FIFO storage words outside COUNT: hold no FIFO state (isa §2.11);
- `port.<n>.ADDR` when the model gives `paddr = None`, `port.<n>.DIN` when the model's WEN is 0: "don't care" in isa
  §3.3.3;
- `core<n>.DOUT` in its window (isa L244-246);
- the per-core stall register `core<n>_stalling` (`internal` rows above): not an export item (README H.5 ⑩); seen
  through `mon.<n>.issue` and `mon.<n>.stall`;
- in a scope run (README H.10), the 168 items of the scope's left-out list, and only those;
- model diagnostics: `warn`, `events`, `accepts`, `mons.tick`, `mons.tick_d` (not P1 monitors; isa §3.14.8 names
  seven per core plus the PC).
