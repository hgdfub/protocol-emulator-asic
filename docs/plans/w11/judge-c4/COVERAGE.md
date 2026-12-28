# W11-JUDGE-C4: coverage of the contract by the mandatory rows (fix 1, 2026-12-22)

Written by `test/judges/tc_c4/c4cov.py --md` (do not edit by hand; the class table is `c4cov.classes()`). The contract is `PROFILE.md` §2 (JTAG TAP) and §3 (SWD target).



A **class** is one of the cases into which a rule of the contract divides what the peer can send. For every class the table names a mandatory row that puts the class on the wire, and a **wrong chip**: the ideal device of the judge's specification model with exactly this class handled wrongly (`c4cov.MTap`, `c4cov.MWire`; written from the rule, not from any firmware). The last column is what the judge says about that wrong chip on the named row (the columns that are FAIL, without `sig`, which needs sigrok; `rc` and `hyg` stay PASS). `tests/test_tc_c4.py` (`t_coverage_*`) proves every line of the table in every offline run. "Before" is the first of the r1 rows (J01-J12, S01-S14) on which the same wrong chip is red; `-` means that the wrong chip passed every mandatory row before fix 1.

## Totals

- Rules that divide the inputs: 28 (12 JTAG, 16 SWD). Classes: 305 (153 JTAG, 152 SWD).
- Classes without a mandatory row before fix 1: 191. After: 0.
- Classes the row grammar cannot express: 12 (last table; PROFILE §5). Classes outside the mandatory scope of PROFILE §2.4, with optional rows: 3.
- Mandatory rows: 49 JTAG (12 of r1 + 37), 65 SWD (14 of r1 + 51).

## JTAG TAP (PROFILE §2)

| Rule | Class | Row | Before | Wrong chip: red columns on the row |
|---|---|---|---|---|
| §2.1 Reset: power-up | a data scan with no reset before it reads IDCODE | J02-pwr | J02-pwr | `pwr`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in RUN-TEST/IDLE, BYPASS loaded before | J19-rst-dr-a | - | `noreset(RUN-TEST/IDLE)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in SELECT-DR-SCAN, BYPASS loaded before | J19-rst-dr-a | - | `noreset(SELECT-DR-SCAN)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in SELECT-IR-SCAN, BYPASS loaded before | J20-rst-dr-b | - | `noreset(SELECT-IR-SCAN)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in CAPTURE-DR, BYPASS loaded before | J19-rst-dr-a | - | `noreset(CAPTURE-DR)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in SHIFT-DR, BYPASS loaded before | J07-rst | J07-rst | `noreset(SHIFT-DR)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in EXIT1-DR, BYPASS loaded before | J19-rst-dr-a | - | `noreset(EXIT1-DR)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in PAUSE-DR, BYPASS loaded before | J07-rst | J07-rst | `noreset(PAUSE-DR)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in EXIT2-DR, BYPASS loaded before | J20-rst-dr-b | - | `noreset(EXIT2-DR)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in UPDATE-DR, BYPASS loaded before | J20-rst-dr-b | - | `noreset(UPDATE-DR)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in SHIFT-IR, BYPASS loaded before | J21-rst-ir | - | `noreset(SHIFT-IR)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in EXIT1-IR, BYPASS loaded before | J21-rst-ir | - | `noreset(EXIT1-IR)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in PAUSE-IR, BYPASS loaded before | J21-rst-ir | - | `noreset(PAUSE-IR)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in EXIT2-IR, BYPASS loaded before | J21-rst-ir | - | `noreset(EXIT2-IR)`: bits |
| §2.1 Reset: TMS = 1 for five rises from any state; T6 (IDCODE is the instruction again) | five rises with TMS = 1 that begin in UPDATE-IR, BYPASS loaded before | J21-rst-ir | - | `noreset(UPDATE-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0000 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J17-codes-a | J04-unk | `code(0, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0000 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J29-codes-pe-a | - | `code(0, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0001 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J17-codes-a | - | `code(1, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0001 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J29-codes-pe-a | - | `code(1, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0010 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J17-codes-a | - | `code(2, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0010 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J29-codes-pe-a | - | `code(2, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0011 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J17-codes-a | J09-fast | `code(3, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0011 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J29-codes-pe-a | - | `code(3, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0100 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J17-codes-a | - | `code(4, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0100 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J29-codes-pe-a | - | `code(4, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0101 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J17-codes-a | J04-unk | `code(5, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0101 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J29-codes-pe-a | - | `code(5, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0110 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J17-codes-a | - | `code(6, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0110 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J29-codes-pe-a | - | `code(6, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0111 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J18-codes-b | - | `code(7, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 0111 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J29-codes-pe-a | - | `code(7, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1000 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J18-codes-b | J04-unk | `code(8, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1000 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J30-codes-pe-b | - | `code(8, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1001 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J18-codes-b | - | `code(9, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1001 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J30-codes-pe-b | - | `code(9, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1010 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J18-codes-b | - | `code(0xA, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1010 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J30-codes-pe-b | - | `code(0xA, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1011 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J18-codes-b | - | `code(0xB, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1011 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J30-codes-pe-b | - | `code(0xB, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1100 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J18-codes-b | - | `code(0xC, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1100 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J30-codes-pe-b | - | `code(0xC, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1101 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J18-codes-b | - | `code(0xD, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1101 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J30-codes-pe-b | - | `code(0xD, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1110 selects IDCODE in the data scan after it; Update-IR entered from EXIT1-IR | J03-ir | J03-ir | `code(0xE, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1110 selects IDCODE in the data scan after it; Update-IR entered from EXIT2-IR | J05-pause | J05-pause | `code(0xE, EXIT2-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1111 selects the bypass register in the data scan after it; Update-IR entered from EXIT1-IR | J03-ir | J03-ir | `code(0xF, EXIT1-IR)`: bits |
| §2.1 Instructions; T6 (Update-IR, entered from Exit1-IR or from Exit2-IR) | code 1111 selects the bypass register in the data scan after it; Update-IR entered from EXIT2-IR | J30-codes-pe-b | - | `code(0xF, EXIT2-IR)`: bits |
| T1 / §2.3 at the nominal rate | TEST-LOGIC-RESET with TMS = 0 goes to RUN-TEST/IDLE | J01-id | J01-id | `edge(TEST-LOGIC-RESET, 0)`: bits, drv |
| T1 / §2.3 at the nominal rate | TEST-LOGIC-RESET with TMS = 1 goes to TEST-LOGIC-RESET | J06-walk | J06-walk | `edge(TEST-LOGIC-RESET, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | RUN-TEST/IDLE with TMS = 0 goes to RUN-TEST/IDLE | J02-pwr | J02-pwr | `edge(RUN-TEST/IDLE, 0)`: bits, rx |
| T1 / §2.3 at the nominal rate | RUN-TEST/IDLE with TMS = 1 goes to SELECT-DR-SCAN | J01-id | J01-id | `edge(RUN-TEST/IDLE, 1)`: bits, drv |
| T1 / §2.3 at the nominal rate | SELECT-DR-SCAN with TMS = 0 goes to CAPTURE-DR | J01-id | J01-id | `edge(SELECT-DR-SCAN, 0)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | SELECT-DR-SCAN with TMS = 1 goes to SELECT-IR-SCAN | J03-ir | J03-ir | `edge(SELECT-DR-SCAN, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | SELECT-IR-SCAN with TMS = 0 goes to CAPTURE-IR | J03-ir | J03-ir | `edge(SELECT-IR-SCAN, 0)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | SELECT-IR-SCAN with TMS = 1 goes to TEST-LOGIC-RESET | J06-walk | J06-walk | `edge(SELECT-IR-SCAN, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | CAPTURE-DR with TMS = 0 goes to SHIFT-DR | J01-id | J01-id | `edge(CAPTURE-DR, 0)`: bits, drv |
| T1 / §2.3 at the nominal rate | CAPTURE-DR with TMS = 1 goes to EXIT1-DR | J06-walk | J06-walk | `edge(CAPTURE-DR, 1)`: bits, drv |
| T1 / §2.3 at the nominal rate | SHIFT-DR with TMS = 0 goes to SHIFT-DR | J01-id | J01-id | `edge(SHIFT-DR, 0)`: bits, drv |
| T1 / §2.3 at the nominal rate | SHIFT-DR with TMS = 1 goes to EXIT1-DR | J01-id | J01-id | `edge(SHIFT-DR, 1)`: drv |
| T1 / §2.3 at the nominal rate | EXIT1-DR with TMS = 0 goes to PAUSE-DR | J05-pause | J05-pause | `edge(EXIT1-DR, 0)`: bits, drv |
| T1 / §2.3 at the nominal rate | EXIT1-DR with TMS = 1 goes to UPDATE-DR | J03-ir | J03-ir | `edge(EXIT1-DR, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | PAUSE-DR with TMS = 0 goes to PAUSE-DR | J05-pause | J05-pause | `edge(PAUSE-DR, 0)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | PAUSE-DR with TMS = 1 goes to EXIT2-DR | J05-pause | J05-pause | `edge(PAUSE-DR, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | EXIT2-DR with TMS = 0 goes to SHIFT-DR | J05-pause | J05-pause | `edge(EXIT2-DR, 0)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | EXIT2-DR with TMS = 1 goes to UPDATE-DR | J05-pause | J05-pause | `edge(EXIT2-DR, 1)`: drv |
| T1 / §2.3 at the nominal rate | UPDATE-DR with TMS = 0 goes to RUN-TEST/IDLE | J03-ir | J03-ir | `edge(UPDATE-DR, 0)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | UPDATE-DR with TMS = 1 goes to SELECT-DR-SCAN | J06-walk | J06-walk | `edge(UPDATE-DR, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | CAPTURE-IR with TMS = 0 goes to SHIFT-IR | J03-ir | J03-ir | `edge(CAPTURE-IR, 0)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | CAPTURE-IR with TMS = 1 goes to EXIT1-IR | J22-cap1 | - | `edge(CAPTURE-IR, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | SHIFT-IR with TMS = 0 goes to SHIFT-IR | J03-ir | J03-ir | `edge(SHIFT-IR, 0)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | SHIFT-IR with TMS = 1 goes to EXIT1-IR | J03-ir | J03-ir | `edge(SHIFT-IR, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | EXIT1-IR with TMS = 0 goes to PAUSE-IR | J05-pause | J05-pause | `edge(EXIT1-IR, 0)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | EXIT1-IR with TMS = 1 goes to UPDATE-IR | J03-ir | J03-ir | `edge(EXIT1-IR, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | PAUSE-IR with TMS = 0 goes to PAUSE-IR | J05-pause | J05-pause | `edge(PAUSE-IR, 0)`: bits, drv |
| T1 / §2.3 at the nominal rate | PAUSE-IR with TMS = 1 goes to EXIT2-IR | J05-pause | J05-pause | `edge(PAUSE-IR, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | EXIT2-IR with TMS = 0 goes to SHIFT-IR | J05-pause | J05-pause | `edge(EXIT2-IR, 0)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | EXIT2-IR with TMS = 1 goes to UPDATE-IR | J05-pause | J05-pause | `edge(EXIT2-IR, 1)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | UPDATE-IR with TMS = 0 goes to RUN-TEST/IDLE | J03-ir | J03-ir | `edge(UPDATE-IR, 0)`: bits, drv, rx |
| T1 / §2.3 at the nominal rate | UPDATE-IR with TMS = 1 goes to SELECT-DR-SCAN | J06-walk | J06-walk | `edge(UPDATE-IR, 1)`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | TEST-LOGIC-RESET with TMS = 0 goes to RUN-TEST/IDLE | J09-fast | J09-fast | `edge(TEST-LOGIC-RESET, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | TEST-LOGIC-RESET with TMS = 1 goes to TEST-LOGIC-RESET | J26-fast-walk | - | `edge(TEST-LOGIC-RESET, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | RUN-TEST/IDLE with TMS = 0 goes to RUN-TEST/IDLE | J27-fast-cap1 | - | `edge(RUN-TEST/IDLE, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | RUN-TEST/IDLE with TMS = 1 goes to SELECT-DR-SCAN | J09-fast | J09-fast | `edge(RUN-TEST/IDLE, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | SELECT-DR-SCAN with TMS = 0 goes to CAPTURE-DR | J09-fast | J09-fast | `edge(SELECT-DR-SCAN, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | SELECT-DR-SCAN with TMS = 1 goes to SELECT-IR-SCAN | J09-fast | J09-fast | `edge(SELECT-DR-SCAN, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | SELECT-IR-SCAN with TMS = 0 goes to CAPTURE-IR | J09-fast | J09-fast | `edge(SELECT-IR-SCAN, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | SELECT-IR-SCAN with TMS = 1 goes to TEST-LOGIC-RESET | J26-fast-walk | - | `edge(SELECT-IR-SCAN, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | CAPTURE-DR with TMS = 0 goes to SHIFT-DR | J09-fast | J09-fast | `edge(CAPTURE-DR, 0) at 2 MHz only`: bits, drv |
| T1 / §2.3 at the limit rate (2 MHz) | CAPTURE-DR with TMS = 1 goes to EXIT1-DR | J26-fast-walk | - | `edge(CAPTURE-DR, 1) at 2 MHz only`: bits, drv |
| T1 / §2.3 at the limit rate (2 MHz) | SHIFT-DR with TMS = 0 goes to SHIFT-DR | J09-fast | J09-fast | `edge(SHIFT-DR, 0) at 2 MHz only`: bits, drv |
| T1 / §2.3 at the limit rate (2 MHz) | SHIFT-DR with TMS = 1 goes to EXIT1-DR | J09-fast | J09-fast | `edge(SHIFT-DR, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | EXIT1-DR with TMS = 0 goes to PAUSE-DR | J09-fast | J09-fast | `edge(EXIT1-DR, 0) at 2 MHz only`: bits, drv |
| T1 / §2.3 at the limit rate (2 MHz) | EXIT1-DR with TMS = 1 goes to UPDATE-DR | J09-fast | J09-fast | `edge(EXIT1-DR, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | PAUSE-DR with TMS = 0 goes to PAUSE-DR | J25-fast-pause | - | `edge(PAUSE-DR, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | PAUSE-DR with TMS = 1 goes to EXIT2-DR | J09-fast | J09-fast | `edge(PAUSE-DR, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | EXIT2-DR with TMS = 0 goes to SHIFT-DR | J09-fast | J09-fast | `edge(EXIT2-DR, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | EXIT2-DR with TMS = 1 goes to UPDATE-DR | J25-fast-pause | - | `edge(EXIT2-DR, 1) at 2 MHz only`: drv |
| T1 / §2.3 at the limit rate (2 MHz) | UPDATE-DR with TMS = 0 goes to RUN-TEST/IDLE | J09-fast | J09-fast | `edge(UPDATE-DR, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | UPDATE-DR with TMS = 1 goes to SELECT-DR-SCAN | J26-fast-walk | - | `edge(UPDATE-DR, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | CAPTURE-IR with TMS = 0 goes to SHIFT-IR | J09-fast | J09-fast | `edge(CAPTURE-IR, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | CAPTURE-IR with TMS = 1 goes to EXIT1-IR | J27-fast-cap1 | - | `edge(CAPTURE-IR, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | SHIFT-IR with TMS = 0 goes to SHIFT-IR | J09-fast | J09-fast | `edge(SHIFT-IR, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | SHIFT-IR with TMS = 1 goes to EXIT1-IR | J09-fast | J09-fast | `edge(SHIFT-IR, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | EXIT1-IR with TMS = 0 goes to PAUSE-IR | J25-fast-pause | - | `edge(EXIT1-IR, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | EXIT1-IR with TMS = 1 goes to UPDATE-IR | J09-fast | J09-fast | `edge(EXIT1-IR, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | PAUSE-IR with TMS = 0 goes to PAUSE-IR | J25-fast-pause | - | `edge(PAUSE-IR, 0) at 2 MHz only`: bits, drv |
| T1 / §2.3 at the limit rate (2 MHz) | PAUSE-IR with TMS = 1 goes to EXIT2-IR | J25-fast-pause | - | `edge(PAUSE-IR, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | EXIT2-IR with TMS = 0 goes to SHIFT-IR | J25-fast-pause | - | `edge(EXIT2-IR, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | EXIT2-IR with TMS = 1 goes to UPDATE-IR | J25-fast-pause | - | `edge(EXIT2-IR, 1) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | UPDATE-IR with TMS = 0 goes to RUN-TEST/IDLE | J09-fast | J09-fast | `edge(UPDATE-IR, 0) at 2 MHz only`: bits, drv, rx |
| T1 / §2.3 at the limit rate (2 MHz) | UPDATE-IR with TMS = 1 goes to SELECT-DR-SCAN | J26-fast-walk | - | `edge(UPDATE-IR, 1) at 2 MHz only`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves TEST-LOGIC-RESET | J24-stops | - | `miss(TEST-LOGIC-RESET, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters TEST-LOGIC-RESET | J24-stops | - | `miss(TEST-LOGIC-RESET, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves RUN-TEST/IDLE | J24-stops | - | `miss(RUN-TEST/IDLE, lo)`: bits, drv, rx; `stop(RUN-TEST/IDLE, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters RUN-TEST/IDLE | J24-stops | - | `miss(RUN-TEST/IDLE, hi)`: bits, drv, rx; `stop(RUN-TEST/IDLE, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves SELECT-DR-SCAN | J24-stops | - | `miss(SELECT-DR-SCAN, lo)`: bits, drv, rx; `stop(SELECT-DR-SCAN, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters SELECT-DR-SCAN | J24-stops | - | `miss(SELECT-DR-SCAN, hi)`: bits, drv, rx; `stop(SELECT-DR-SCAN, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves SELECT-IR-SCAN | J24-stops | - | `miss(SELECT-IR-SCAN, lo)`: bits, drv, rx; `stop(SELECT-IR-SCAN, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters SELECT-IR-SCAN | J24-stops | - | `miss(SELECT-IR-SCAN, hi)`: bits, drv, rx; `stop(SELECT-IR-SCAN, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves CAPTURE-DR | J24-stops | - | `miss(CAPTURE-DR, lo)`: bits, drv; `stop(CAPTURE-DR, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters CAPTURE-DR | J24-stops | - | `miss(CAPTURE-DR, hi)`: bits, drv; `stop(CAPTURE-DR, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves SHIFT-DR | J24-stops | J08-stop | `miss(SHIFT-DR, lo)`: bits; `stop(SHIFT-DR, lo)`: bits, drv |
| T1: after any stop of TCK | TCK stands high after the rise that enters SHIFT-DR | J24-stops | J08-stop | `miss(SHIFT-DR, hi)`: bits; `stop(SHIFT-DR, hi)`: bits, drv |
| T1: after any stop of TCK | TCK stands low before the rise that leaves EXIT1-DR | J24-stops | - | `miss(EXIT1-DR, lo)`: drv; `stop(EXIT1-DR, lo)`: drv |
| T1: after any stop of TCK | TCK stands high after the rise that enters EXIT1-DR | J24-stops | - | `miss(EXIT1-DR, hi)`: drv; `stop(EXIT1-DR, hi)`: drv |
| T1: after any stop of TCK | TCK stands low before the rise that leaves PAUSE-DR | J24-stops | - | `miss(PAUSE-DR, lo)`: drv; `stop(PAUSE-DR, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters PAUSE-DR | J24-stops | - | `miss(PAUSE-DR, hi)`: drv; `stop(PAUSE-DR, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves EXIT2-DR | J24-stops | - | `miss(EXIT2-DR, lo)`: drv; `stop(EXIT2-DR, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters EXIT2-DR | J24-stops | - | `miss(EXIT2-DR, hi)`: drv; `stop(EXIT2-DR, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves UPDATE-DR | J24-stops | - | `miss(UPDATE-DR, lo)`: bits, rx; `stop(UPDATE-DR, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters UPDATE-DR | J24-stops | - | `miss(UPDATE-DR, hi)`: bits, rx; `stop(UPDATE-DR, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves CAPTURE-IR | J24-stops | - | `miss(CAPTURE-IR, lo)`: bits, drv, rx; `stop(CAPTURE-IR, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters CAPTURE-IR | J24-stops | - | `miss(CAPTURE-IR, hi)`: bits, drv, rx; `stop(CAPTURE-IR, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves SHIFT-IR | J24-stops | - | `miss(SHIFT-IR, lo)`: bits, rx; `stop(SHIFT-IR, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters SHIFT-IR | J24-stops | - | `miss(SHIFT-IR, hi)`: bits, rx; `stop(SHIFT-IR, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves EXIT1-IR | J24-stops | - | `miss(EXIT1-IR, lo)`: bits, drv, rx; `stop(EXIT1-IR, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters EXIT1-IR | J24-stops | - | `miss(EXIT1-IR, hi)`: bits, drv, rx; `stop(EXIT1-IR, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves PAUSE-IR | J24-stops | - | `miss(PAUSE-IR, lo)`: bits, drv, rx; `stop(PAUSE-IR, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters PAUSE-IR | J24-stops | - | `miss(PAUSE-IR, hi)`: bits, drv, rx; `stop(PAUSE-IR, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves EXIT2-IR | J24-stops | - | `miss(EXIT2-IR, lo)`: bits, drv, rx; `stop(EXIT2-IR, lo)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands high after the rise that enters EXIT2-IR | J24-stops | - | `miss(EXIT2-IR, hi)`: bits, drv, rx; `stop(EXIT2-IR, hi)`: bits, drv, rx |
| T1: after any stop of TCK | TCK stands low before the rise that leaves UPDATE-IR | J24-stops | - | `miss(UPDATE-IR, lo)`: bits, drv; `stop(UPDATE-IR, lo)`: bits, drv |
| T1: after any stop of TCK | TCK stands high after the rise that enters UPDATE-IR | J24-stops | - | `miss(UPDATE-IR, hi)`: bits, drv; `stop(UPDATE-IR, hi)`: bits, drv |
| T2: the rise that leaves Capture loads | Capture left with TMS = 1 loads the instruction register (0001); the scan starts after Pause | J22-cap1 | - | `cap1(IR)`: bits |
| T2: the rise that leaves Capture loads | Capture left with TMS = 1 loads the bypass register (0); the scan starts after Pause | J22-cap1 | - | `cap1(BYP)`: bits |
| T2: the rise that leaves Capture loads | Capture left with TMS = 1 loads IDCODE; the scan starts after Pause | J22-cap1 | - | `cap1(IDC)`: bits |
| T2: every Capture-DR loads | a second bypass scan starts with 0 again | J23-keep | J03-ir | `norecap(BYP)`: bits |
| T2: every Capture-DR loads | a second IDCODE scan reads IDCODE again | J23-keep | J05-pause | `norecap(IDC)`: bits |
| T3: the rise that enters Shift from Exit2 does not shift; T5 | a scan paused and resumed | J05-pause | J05-pause | `exit2_shift`: bits, rx |
| T4: enable and release around a scan of one bit | a data scan of one bit, then Update | J23-keep | - | `one_norelease`: drv |
| T6: the instruction selects the register of every later data scan | a bypass scan does not make IDCODE the instruction: two data scans after one instruction scan | J23-keep | J07-rst | `upd_dr(0xE)`: bits |
| T6: the instruction selects the register of every later data scan | an IDCODE scan does not make BYPASS the instruction: two data scans after one instruction scan | J23-keep | - | `upd_dr(0xF)`: bits |
| §2.5: one IR record per entry into Update-IR | Update-IR entered from Exit2-IR | J05-pause | J05-pause | `pe_norx`: rx |

## SWD target (PROFILE §3)

| Rule | Class | Row | Before | Wrong chip: red columns on the row |
|---|---|---|---|---|
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong par | S17-pe-idr | - | `noerr(1, 0, par)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong stop | S17-pe-idr | - | `noerr(1, 0, stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong park | S08-park | S08-park | `noerr(1, 0, park)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong par, stop | S22-pe2-idr | - | `noerr(1, 0, par+stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong par, park | S22-pe2-idr | - | `noerr(1, 0, par+park)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong stop, park | S22-pe2-idr | - | `noerr(1, 0, park+stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong par, stop, park | S22-pe2-idr | - | `noerr(1, 0, par+park+stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT read with wrong par | S06-par | S06-par | `noerr(1, 1, par)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT read with wrong stop | S18-pe-rcs | - | `noerr(1, 1, stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT read with wrong park | S18-pe-rcs | - | `noerr(1, 1, park)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT read with wrong par, stop | S23-pe2-rcs | - | `noerr(1, 1, par+stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT read with wrong par, park | S23-pe2-rcs | - | `noerr(1, 1, par+park)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT read with wrong stop, park | S23-pe2-rcs | - | `noerr(1, 1, park+stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT read with wrong par, stop, park | S23-pe2-rcs | - | `noerr(1, 1, par+park+stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | ABORT write with wrong par | S19-pe-wab | - | `noerr(0, 0, par)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | ABORT write with wrong stop | S19-pe-wab | - | `noerr(0, 0, stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | ABORT write with wrong park | S19-pe-wab | - | `noerr(0, 0, park)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | ABORT write with wrong par, stop | S24-pe2-wab | - | `noerr(0, 0, par+stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | ABORT write with wrong par, park | S24-pe2-wab | - | `noerr(0, 0, par+park)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | ABORT write with wrong stop, park | S24-pe2-wab | - | `noerr(0, 0, park+stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | ABORT write with wrong par, stop, park | S24-pe2-wab | - | `noerr(0, 0, par+park+stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT write with wrong par | S20-pe-wcs | - | `noerr(0, 1, par)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT write with wrong stop | S07-stop | S07-stop | `noerr(0, 1, stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT write with wrong park | S20-pe-wcs | - | `noerr(0, 1, park)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT write with wrong par, stop | S25-pe2-wcs | - | `noerr(0, 1, par+stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT write with wrong par, park | S25-pe2-wcs | - | `noerr(0, 1, par+park)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT write with wrong stop, park | S25-pe2-wcs | - | `noerr(0, 1, park+stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | CTRL/STAT write with wrong par, stop, park | S25-pe2-wcs | - | `noerr(0, 1, par+park+stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | SELECT write with wrong par | S21-pe-wse | - | `noerr(0, 2, par)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | SELECT write with wrong stop | S21-pe-wse | - | `noerr(0, 2, stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | SELECT write with wrong park | S21-pe-wse | - | `noerr(0, 2, park)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | SELECT write with wrong par, stop | S26-pe2-wse | - | `noerr(0, 2, par+stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | SELECT write with wrong par, park | S26-pe2-wse | - | `noerr(0, 2, par+park)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | SELECT write with wrong stop, park | S26-pe2-wse | - | `noerr(0, 2, park+stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | SELECT write with wrong par, stop, park | S26-pe2-wse | - | `noerr(0, 2, par+park+stop)`: bits, drv, rx |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong par as the first request after a line reset | S45-pe-rst | - | `noerr_rst(par)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong stop as the first request after a line reset | S45-pe-rst | - | `noerr_rst(stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong park as the first request after a line reset | S14-ab-b | S14-ab-b | `noerr_rst(park)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong par, stop as the first request after a line reset | S46-pe2-rst | - | `noerr_rst(par+stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong par, park as the first request after a line reset | S46-pe2-rst | - | `noerr_rst(par+park)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong stop, park as the first request after a line reset | S46-pe2-rst | - | `noerr_rst(park+stop)`: bits, drv |
| §3.1 Protocol error; §3.4 (no answer, nothing driven) | DPIDR read with wrong par, stop, park as the first request after a line reset | S46-pe2-rst | - | `noerr_rst(par+park+stop)`: bits, drv |
| §3.1 Protocol error: the target answers again after a line reset | line reset after a wrong DPIDR read | S08-park | S08-park | `stuck(1, 0)`: bits, drv |
| §3.1 Protocol error: the target answers again after a line reset | line reset after a wrong CTRL/STAT read | S06-par | S06-par | `stuck(1, 1)`: bits, drv |
| §3.1 Protocol error: the target answers again after a line reset | line reset after a wrong ABORT write | S19-pe-wab | - | `stuck(0, 0)`: bits, drv |
| §3.1 Protocol error: the target answers again after a line reset | line reset after a wrong CTRL/STAT write | S07-stop | S07-stop | `stuck(0, 1)`: bits, drv |
| §3.1 Protocol error: the target answers again after a line reset | line reset after a wrong SELECT write | S21-pe-wse | - | `stuck(0, 2)`: bits, drv |
| §3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes while WDATAERR = 1) | DPIDR read while WDATAERR = 0 | S01-id | S01-id | `ack(1, 0, 0)`: bits, drv |
| §3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes while WDATAERR = 1) | DPIDR read while WDATAERR = 1 | S04-wderr | S04-wderr | `ack(1, 0, 1)`: bits, drv, rx |
| §3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes while WDATAERR = 1) | CTRL/STAT read while WDATAERR = 0 | S02-ctrl | S02-ctrl | `ack(1, 1, 0)`: bits, drv, rx |
| §3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes while WDATAERR = 1) | CTRL/STAT read while WDATAERR = 1 | S04-wderr | S04-wderr | `ack(1, 1, 1)`: bits, drv, rx |
| §3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes while WDATAERR = 1) | ABORT write while WDATAERR = 0 | S28-ab0-a | - | `ack(0, 0, 0)`: bits, drv, rx |
| §3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes while WDATAERR = 1) | ABORT write while WDATAERR = 1 | S04-wderr | S04-wderr | `ack(0, 0, 1)`: bits, drv, rx |
| §3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes while WDATAERR = 1) | CTRL/STAT write while WDATAERR = 0 | S02-ctrl | S02-ctrl | `ack(0, 1, 0)`: bits, drv, rx |
| §3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes while WDATAERR = 1) | CTRL/STAT write while WDATAERR = 1 | S05-abort | S05-abort | `ack(0, 1, 1)`: bits, drv, rx |
| §3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes while WDATAERR = 1) | SELECT write while WDATAERR = 0 | S03-sel | S03-sel | `ack(0, 2, 0)`: bits, drv, rx |
| §3.3 the ACK of each access (OK; FAULT for CTRL/STAT and SELECT writes while WDATAERR = 1) | SELECT write while WDATAERR = 1 | S04-wderr | S04-wderr | `ack(0, 2, 1)`: bits, drv, rx |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x00 while WDATAERR = 1: the flag is kept | S41-dpar | - | `ab1(0)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x04 while WDATAERR = 1: the flag is kept | S05-abort | S05-abort | `ab1(4)`: bits, drv, rx |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x08 while WDATAERR = 1: the flag is cleared | S04-wderr | S04-wderr | `ab1(8)`: bits, rx |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x0C while WDATAERR = 1: the flag is cleared | S33-cs-10e | - | `ab1(0xC)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x10 while WDATAERR = 1: the flag is kept | S27-ab1 | - | `ab1(0x10)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x14 while WDATAERR = 1: the flag is kept | S27-ab1 | - | `ab1(0x14)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x18 while WDATAERR = 1: the flag is cleared | S34-cs-40e | - | `ab1(0x18)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x1C while WDATAERR = 1: the flag is cleared | S05-abort | S05-abort | `ab1(0x1C)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x00 while WDATAERR = 0: the flag stays 0 | S31-ab0-d | - | `ab0(0)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x04 while WDATAERR = 0: the flag stays 0 | S28-ab0-a | - | `ab0(4)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x08 while WDATAERR = 0: the flag stays 0 | S28-ab0-a | - | `ab0(8)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x0C while WDATAERR = 0: the flag stays 0 | S29-ab0-b | - | `ab0(0xC)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x10 while WDATAERR = 0: the flag stays 0 | S29-ab0-b | - | `ab0(0x10)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x14 while WDATAERR = 0: the flag stays 0 | S30-ab0-c | - | `ab0(0x14)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x18 while WDATAERR = 0: the flag stays 0 | S30-ab0-c | - | `ab0(0x18)`: bits |
| §3.3 ABORT: WDERRCLR (bit 3) clears WDATAERR, bits 2 and 4 change nothing | ABORT = 0x1C while WDATAERR = 0: the flag stays 0 | S31-ab0-d | - | `ab0(0x1C)`: bits |
| §3.3 WDATAERR: set by a write whose data parity bit is wrong; that write is discarded | CTRL/STAT write, data with an even number of 1s, parity bit wrong | S04-wderr | S04-wderr | `dpar(1, 0, None)`: bits, drv, rx |
| §3.3 WDATAERR: set by a write whose data parity bit is wrong; that write is discarded | CTRL/STAT write, data with an odd number of 1s, parity bit wrong | S41-dpar | - | `dpar(1, 1, None)`: bits, rx |
| §3.3 WDATAERR: set by a write whose data parity bit is wrong; that write is discarded | SELECT write, data with an even number of 1s, parity bit wrong | S05-abort | S05-abort | `dpar(2, 0, None)`: bits, drv, rx |
| §3.3 WDATAERR: set by a write whose data parity bit is wrong; that write is discarded | SELECT write, data with an odd number of 1s, parity bit wrong | S39-lr-err | - | `dpar(2, 1, None)`: bits, rx |
| §3.3 WDATAERR: set by a write whose data parity bit is wrong; that write is discarded | ABORT write, data with an even number of 1s, parity bit wrong, WDATAERR = 0 before | S33-cs-10e | - | `dpar(0, 0, 0)`: bits, rx |
| §3.3 WDATAERR: set by a write whose data parity bit is wrong; that write is discarded | ABORT write, data with an odd number of 1s, parity bit wrong, WDATAERR = 0 before | S34-cs-40e | - | `dpar(0, 1, 0)`: bits, rx |
| §3.3 WDATAERR: set by a write whose data parity bit is wrong; that write is discarded | ABORT write, data with an even number of 1s, parity bit wrong, WDATAERR = 1 before | S41-dpar | - | `dpar(0, 0, 1)`: bits, rx |
| §3.3 WDATAERR: set by a write whose data parity bit is wrong; that write is discarded | ABORT write, data with an odd number of 1s, parity bit wrong, WDATAERR = 1 before | S41-dpar | - | `dpar(0, 1, 1)`: bits, rx |
| §3.3 CTRL/STAT read: bits 30, 28 as stored, 31, 29 their mirror, bit 7 = WDATAERR, every other bit 0 | stored bits 0x00000000, WDATAERR = 0 | S02-ctrl | S02-ctrl | `cs_val(0, 0)`: bits |
| §3.3 CTRL/STAT read: bits 30, 28 as stored, 31, 29 their mirror, bit 7 = WDATAERR, every other bit 0 | stored bits 0x10000000, WDATAERR = 0 | S02-ctrl | S02-ctrl | `cs_val(0x10000000, 0)`: bits |
| §3.3 CTRL/STAT read: bits 30, 28 as stored, 31, 29 their mirror, bit 7 = WDATAERR, every other bit 0 | stored bits 0x40000000, WDATAERR = 0 | S03-sel | S03-sel | `cs_val(0x40000000, 0)`: bits |
| §3.3 CTRL/STAT read: bits 30, 28 as stored, 31, 29 their mirror, bit 7 = WDATAERR, every other bit 0 | stored bits 0x50000000, WDATAERR = 0 | S02-ctrl | S02-ctrl | `cs_val(0x50000000, 0)`: bits |
| §3.3 CTRL/STAT read: bits 30, 28 as stored, 31, 29 their mirror, bit 7 = WDATAERR, every other bit 0 | stored bits 0x00000000, WDATAERR = 1 | S04-wderr | S04-wderr | `cs_val(0, 1)`: bits |
| §3.3 CTRL/STAT read: bits 30, 28 as stored, 31, 29 their mirror, bit 7 = WDATAERR, every other bit 0 | stored bits 0x10000000, WDATAERR = 1 | S33-cs-10e | - | `cs_val(0x10000000, 1)`: bits |
| §3.3 CTRL/STAT read: bits 30, 28 as stored, 31, 29 their mirror, bit 7 = WDATAERR, every other bit 0 | stored bits 0x40000000, WDATAERR = 1 | S34-cs-40e | - | `cs_val(0x40000000, 1)`: bits |
| §3.3 CTRL/STAT read: bits 30, 28 as stored, 31, 29 their mirror, bit 7 = WDATAERR, every other bit 0 | stored bits 0x50000000, WDATAERR = 1 | S32-cs-flt | - | `cs_val(0x50000000, 1)`: bits |
| §3.3 CTRL/STAT write: bits 30 and 28 stored | bit 30 written 0 while it is 0 | S09-min | S09-min | `cs_tr(0x1E, 0, 0)`: bits |
| §3.3 CTRL/STAT write: bits 30 and 28 stored | bit 30 written 1 while it is 0 | S02-ctrl | S02-ctrl | `cs_tr(0x1E, 0, 1)`: bits |
| §3.3 CTRL/STAT write: bits 30 and 28 stored | bit 30 written 0 while it is 1 | S02-ctrl | S02-ctrl | `cs_tr(0x1E, 1, 0)`: bits |
| §3.3 CTRL/STAT write: bits 30 and 28 stored | bit 30 written 1 while it is 1 | S35-cs-bits | - | `cs_tr(0x1E, 1, 1)`: bits |
| §3.3 CTRL/STAT write: bits 30 and 28 stored | bit 28 written 0 while it is 0 | S03-sel | S03-sel | `cs_tr(0x1C, 0, 0)`: bits |
| §3.3 CTRL/STAT write: bits 30 and 28 stored | bit 28 written 1 while it is 0 | S02-ctrl | S02-ctrl | `cs_tr(0x1C, 0, 1)`: bits |
| §3.3 CTRL/STAT write: bits 30 and 28 stored | bit 28 written 0 while it is 1 | S35-cs-bits | - | `cs_tr(0x1C, 1, 0)`: bits |
| §3.3 CTRL/STAT write: bits 30 and 28 stored | bit 28 written 1 while it is 1 | S02-ctrl | S02-ctrl | `cs_tr(0x1C, 1, 1)`: bits |
| §3.3 CTRL/STAT write answered FAULT: nothing stored | FAULT while bits 30, 28 are set | S32-cs-flt | - | `fault_zero`: bits |
| §3.3 ABORT: changes nothing but WDATAERR | an ABORT write while bits 30, 28 are set | S36-cs-ab | - | `ab_req`: bits |
| §3.3 SELECT: no effect | a SELECT write while bits 30, 28 are set | S03-sel | S03-sel | `sel_store`: bits |
| §3.3 WDATAERR: cleared only by ABORT.WDERRCLR | a DPIDR read while WDATAERR = 1 | S39-lr-err | - | `idr_clears`: bits |
| §3.3 a line reset changes none of the registers | line reset while the target waits for a request, WDATAERR = 1 | S37-lr-wderr | - | `lr_wderr(0)`: bits, drv, rx |
| §3.3 a line reset changes none of the registers | line reset while the target waits for a request, bits 30, 28 set | S11-keep | S11-keep | `lr_req(0)`: bits |
| §3.3 a line reset changes none of the registers | line reset in the protocol-error state, WDATAERR = 1 | S39-lr-err | - | `lr_wderr(1)`: bits |
| §3.3 a line reset changes none of the registers | line reset in the protocol-error state, bits 30, 28 set | S20-pe-wcs | - | `lr_req(1)`: bits |
| §3.1 Line reset: at least 50 cycles high, at least 2 low | 50 cycles high and 2 low after a request without an answer | S40-lr-min | S09-min | `lr_min(0x33)`: bits, drv |
| §3.1 Line reset: at least 50 cycles high, at least 2 low | 100 cycles high (a count that wraps at 64 misses it) | S38-lr-len | - | `lr_wrap(6)`: bits, drv |
| §3.1 Line reset: at least 50 cycles high, at least 2 low | 150 cycles high (a count that wraps at 128 misses it) | S38-lr-len | - | `lr_wrap(7)`: bits, drv |
| §3.4 idle cycles: any number, none included; the turnaround cycle is not a Start bit | the next Start bit is the first host bit after an OK read | S09-min | S09-min | `i0(read)`: bits, drv, rx |
| §3.4 idle cycles: any number, none included; the turnaround cycle is not a Start bit | the next Start bit is the first host bit after an OK write | S09-min | S09-min | `i0(write)`: bits, drv |
| §3.4 idle cycles: any number, none included; the turnaround cycle is not a Start bit | the next Start bit is the first host bit after a FAULT | S42-i0 | - | `i0(fault)`: bits, drv, rx |
| §3.4 idle cycles: any number, none included; the turnaround cycle is not a Start bit | the next Start bit is the first host bit after a discarded write | S42-i0 | - | `i0(disc)`: bits, drv, rx |
| §3.4 idle cycles: any number, none included; the turnaround cycle is not a Start bit | 300 idle cycles before a request | S47-rx-bits | - | `idle_wrap(6)`: bits, drv, rx; `idle_wrap(7)`: bits, drv, rx; `idle_wrap(8)`: bits, drv, rx |
| §3.5 the write record carries the 32 data bits | data bit 2 = 1 in an accepted write | S05-abort | S05-abort | `rxbit(2)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 3 = 1 in an accepted write | S04-wderr | S04-wderr | `rxbit(3)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 4 = 1 in an accepted write | S03-sel | S03-sel | `rxbit(4)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 5 = 1 in an accepted write | S03-sel | S03-sel | `rxbit(5)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 6 = 1 in an accepted write | S03-sel | S03-sel | `rxbit(6)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 7 = 1 in an accepted write | S03-sel | S03-sel | `rxbit(7)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 8 = 1 in an accepted write | S47-rx-bits | - | `rxbit(8)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 9 = 1 in an accepted write | S47-rx-bits | - | `rxbit(9)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 10 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0xA)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 11 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0xB)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 12 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0xC)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 13 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0xD)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 14 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0xE)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 15 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0xF)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 16 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x10)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 17 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x11)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 18 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x12)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 19 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x13)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 20 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x14)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 21 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x15)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 22 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x16)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 23 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x17)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 24 = 1 in an accepted write | S03-sel | S03-sel | `rxbit(0x18)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 25 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x19)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 26 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x1A)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 27 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x1B)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 28 = 1 in an accepted write | S02-ctrl | S02-ctrl | `rxbit(0x1C)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 29 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x1D)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 30 = 1 in an accepted write | S02-ctrl | S02-ctrl | `rxbit(0x1E)`: rx |
| §3.5 the write record carries the 32 data bits | data bit 31 = 1 in an accepted write | S47-rx-bits | - | `rxbit(0x1F)`: rx |
| §1 Rates: the limit rate (2 MHz) | OK read and its release at 2 MHz | S44-fast-min | - | `i0(read) at 2 MHz only`: bits, drv, rx |
| §1 Rates: the limit rate (2 MHz) | OK write stored at 2 MHz | S12-fast | S12-fast | `cs_tr(0x1C, 0, 1) at 2 MHz only`: bits |
| §1 Rates: the limit rate (2 MHz) | FAULT at 2 MHz | S43-fast-flt | - | `ack(0, 1, 1) at 2 MHz only`: bits, drv, rx |
| §1 Rates: the limit rate (2 MHz) | discarded write sets WDATAERR at 2 MHz | S43-fast-flt | - | `dpar(1, 0, None) at 2 MHz only`: bits, drv, rx |
| §1 Rates: the limit rate (2 MHz) | ABORT clears WDATAERR at 2 MHz | S43-fast-flt | - | `ab1(8) at 2 MHz only`: bits, drv, rx |
| §1 Rates: the limit rate (2 MHz) | request parity at 2 MHz | S12-fast | S12-fast | `noerr(1, 1, par) at 2 MHz only`: bits, drv |
| §1 Rates: the limit rate (2 MHz) | Stop at 2 MHz | S44-fast-min | - | `noerr(1, 0, stop) at 2 MHz only`: bits, drv |
| §1 Rates: the limit rate (2 MHz) | Park (with another fault: S22-S26) at 2 MHz | S22-pe2-idr | - | `noerr(1, 0, park+stop) at 2 MHz only`: bits, drv |
| §1 Rates: the limit rate (2 MHz) | line reset of 50 cycles at 2 MHz | S44-fast-min | - | `lr_min(0x33) at 2 MHz only`: bits, drv, rx |

## Rules that do not divide the inputs

| Protocol | Rule | What must hold | Where it is judged |
|---|---|---|---|
| jtag | §2.1 values; T2 | Capture-IR loads 0001, Capture-DR loads 0 or 0xA5C39001 | bits, sig: every scan of every row |
| jtag | T3, T4 | one shift per rise in Shift, TDO enabled for exactly the stay in Shift | bits, sig, drv: every scan; drv over the whole dump (§2.9) |
| jtag | T7 | every TDO drive change while TCK is low, 4 ns before the next rise | tim: every drive change of every row |
| jtag | §2.5 | one IR record per Update-IR, nothing else | rx: every row (the popped words are compared whole) |
| swd | §3.3 DPIDR; §3.1 ACK, parity | DPIDR = 0x5A311001; ACK and data parity as the table says | bits, sig: every answer of every row |
| swd | §3.4 timing | every SWDIO drive change while SWCLK is high | tim: every drive change of every row |
| swd | §3.4 drive | the target drives only its answers | drv over the whole dump (§3.10) |
| swd | §3.5 | one write record per accepted write, nothing else | rx: every row (the popped words are compared whole) |
| both | §1 | the other pads quiet; hygiene; one plan, no push | drv, hyg: every row |

## Outside the mandatory scope (PROFILE §2.4, Q-C4-7): optional rows

| Protocol | Rule | Class | Optional row |
|---|---|---|---|
| jtag | §2.4 | an instruction scan of more than 4 bits, an IDCODE scan of more than 32 bits | J13-opt-thru |
| jtag | §2.1 Reset | five rises with TMS = 1 from Shift-IR after fewer than 3 shifts (Update-IR sees a part-shifted register) | J14-opt-irrst |
| jtag | §2.1 Reset | five rises with TMS = 1 from Capture-IR (a 0-bit instruction scan: Update-IR sees 0001) | J28-opt-rstcap |

## Classes the row grammar cannot express (PROFILE §5)

| Protocol | Rule | Class | Why |
|---|---|---|---|
| swd | §3.3 | a request with APnDP = 1 (an access port) | REG is DPIDR, CTRLSTAT, SELECT or ABORT |
| swd | §3.3 | a RDBUFF read (A[3:2] = 11) | REG |
| swd | §3.3 | a RESEND read (A[3:2] = 10) | REG |
| swd | §3.3 | a write with A[3:2] = 11 | REG |
| swd | §3.3 | ABORT written with bit 0 (DAPABORT) or bit 1 set | the write mask of ABORT |
| swd | §3.3 | SELECT written with bits 3-0 (DPBANKSEL) not 0; CTRL/STAT written with a bit other than 30, 28 | the write masks of SELECT and CTRLSTAT |
| swd | §3.1 | a request before the first line reset | the first step of a row is lr |
| swd | §3.1 | fewer than 50 cycles high, or fewer than 2 low after them | lr:N:Z needs N >= 50 and Z >= 2 |
| swd | §3.4, §3.8 | 1 to 7 idle cycles before a Start bit | idle counts are 0 or at least 8 (the third-party decoder) |
| swd | §3.4 | a valid request in the protocol-error state | after a request without an answer only lr may follow |
| swd | §3.4 | a line reset that begins inside a transaction | lr is a step of its own |
| jtag | T1, §2.6 | TMS or TDI changing anywhere but at a TCK fall; a TCK phase shorter than half the row's period | the probe sets both lines at the fall and only lengthens a phase |

## The wrong chips

JTAG (`c4cov.MTap`):

```
("pwr",)             BYPASS is the instruction at power-up
("code", X, P)       instruction code X is decoded wrongly (IDCODE for a bypass code, bypass for 1110) when
                     Update-IR is entered from P (EXIT1-IR or EXIT2-IR)
("edge", S, T)       in state S a rise with TMS = T goes where TMS = 1 - T goes
("noreset", S)       five rises with TMS = 1 that begin in state S reach Test-Logic-Reset, but the instruction
                     is still the one before the entry when the TAP leaves it
("cap1", R)          Capture left with TMS = 1 does not load the register R (IR, BYP, IDC)
("upd_dr", I)        Update-DR makes I the instruction
("norecap", R)       only the first Capture-DR loads R (BYP, IDC); later scans go on with what was shifted
("one_norelease",)   after a scan of one bit TDO stays enabled until Update
("exit2_shift",)     the rise that enters Shift from Exit2 shifts
("pe_norx",)         no IR record when Update-IR is entered from Exit2-IR
("stop", S, P)       a stopped TCK (P = lo: low before the rise that leaves S; hi: high after the rise that
                     enters S) makes the TAP fall back to Test-Logic-Reset
("miss", S, P)       after such a stop the TAP misses the next TCK rise
("fast", M)          M, only at the limit rate (TCK period <= 500 ns)
("h1",)              the wrong chip H1 of the blind round: bit 3 of the instruction code is ignored (0110 selects
                     IDCODE)
```

SWD (`c4cov.MWire`):

```
("noerr", RNW, A, F)   a request of that kind whose faults are exactly the set F (of par, stop, park) is taken
                       as a valid request (not the first request after a line reset)
("noerr_rst", F)       the same for a DPIDR read that is the first request after a line reset
("stuck", RNW, A)      a line reset does not end the protocol-error state that a wrong request of that kind began
("rxbit", B)           data bit B of an accepted write is 0 in the write record
("idle_wrap", B)       after 2**B idle cycles in a row the target takes no request until the next line reset
("ack", RNW, A, W)     the ACK of that request kind is the other one (OK / FAULT) while WDATAERR = W
("ab1", V)             ABORT written with bits 4-2 = V while WDATAERR = 1: the flag is cleared for a V without
                       WDERRCLR, kept for a V with it
("ab0", V)             ABORT written with bits 4-2 = V while WDATAERR = 0 sets the flag
("dpar", A, P, W)      a write to A whose data has parity P and whose parity bit is wrong is taken as a good
                       write (for ABORT: while WDATAERR = W)
("cs_val", REQ, W)     the CTRL/STAT read is wrong in bit 7 while the stored bits are REQ and WDATAERR = W
("cs_tr", BIT, O, N)   a CTRL/STAT write that takes BIT from O to N stores the other value
("fault_zero",)        a CTRL/STAT write answered FAULT clears the stored bits
("ab_req",)            an ABORT write clears the stored CTRL/STAT bits
("sel_store",)         a SELECT write stores its bits 30 and 28 as CTRL/STAT's
("idr_clears",)        a DPIDR read clears WDATAERR
("lr_wderr", E) / ("lr_req", E)   a line reset clears WDATAERR / the stored bits (E = 1: in the protocol-error
                       state, 0: while waiting for a request)
("lr_min", T)          a line reset needs T cycles high, not 50
("lr_wrap", B)         the count of cycles high wraps at 2**B
("no_recover",)        a line reset does not end the protocol-error state
("i0", K)              the Start bit is missed when it is the first bit after K (read, write, fault, disc = a
                       discarded write)
("fast", M)            M, only at the limit rate (SWCLK period <= 500 ns)
the wrong chips of the blind round (docs/plans/w11/blind-c4/STATUS.txt), as the tester describes them:
("h2",)                the request parity is checked only on a CTRL/STAT read, Stop only on a CTRL/STAT write,
                       Park only on a DPIDR read
("h3",)                ABORT clears WDATAERR on bit 3 or bit 4
("h4",)                every line reset clears WDATAERR
```

## Fix 2: the points of the specification models and the generated wrong chips

Printed by `test/judges/tc_c4/c4pts.py --md` (pinned by the offline test `t_points_md`); every line of `c4pts.py --check` names the chip, its status and the row and columns. A point, a generated chip and the six statuses are defined at the head of `c4pts.py`.

### The fault model

The lists are built for this fault model: ONE wrong behaviour of the dictionary (stuck at 0, stuck at 1, takes the input, keeps the stale value, one clock early, one clock late, a count plus one, a count minus one, another state or value of the model) at ONE point of the specification model, at one of the two clock rates. Outside it: two or more wrong behaviours together (they can mask each other); state the model does not have (extra counters, wider registers, a memory of more than one step back other than the families named in COVERAGE.md); counts beyond the longest row (a wrong behaviour that needs more cycles, records or transfers than a row holds); behaviour the specification leaves unpredictable or undefined (the limits of COVERAGE.md). Inside it and not established, each chip counted in COVERAGE.md: a point at the clock rate at which no mandatory row walks it (point x rate), and single positions of a JTAG scan on the edges off the straight scan (point x position). A generated chip is called equivalent only when a search over the product of the right chip and the wrong chip finds no input sequence of any length that tells them apart. Measured by the third blind round on wrong programs of the tester's own (2026-12-23; COVERAGE.md, the third blind round): of the variants that are not equivalent to the right chip the lists show 307 of 319 (JTAG) and 298 of 321 (SWD); the 14 that pass every row without being a limit are wrong at one rate only, each together with one more condition that is not a point of the table (the edge out of Update-IR for one instruction code; the idle count after an ABORT write; the idle count before a line reset in the protocol-error state).

### Totals

| protocol | points | generated chips | red at both rates | red at one rate only | position or idle count not established | equivalent | limit | uncovered | red on rows of fix 1 alone |
|---|---|---|---|---|---|---|---|---|---|
| jtag | 1436 | 9285 | 7510 | 86 | 333 | 1251 | 105 | 0 | 1909 |
| swd | 364 | 487 | 340 | 114 | 1 | 0 | 32 | 0 | 214 |

Of the 3370 JTAG chips that are wrong at one position of a scan on an edge off the straight scan, 2385 are red at both rates, 4 at one rate, 568 are equivalent, 80 are limits and 333 are 'position not established'.

### By wrong behaviour (the dictionary)

| protocol | behaviour | chips | red | one rate only | position | equivalent | limit | uncovered |
|---|---|---|---|---|---|---|---|---|
| jtag | stuck at 0 | 1134 | 750 | 2 | 86 | 282 | 14 | 0 |
| jtag | stuck at 1 | 1134 | 759 | 1 | 72 | 268 | 34 | 0 |
| jtag | takes the input | 1132 | 797 | 3 | 63 | 259 | 10 | 0 |
| jtag | keeps the stale value | 367 | 323 | 6 | 23 | 10 | 5 | 0 |
| jtag | one clock early | 347 | 324 | 1 | 0 | 14 | 8 | 0 |
| jtag | one clock late | 370 | 342 | 2 | 18 | 8 | 0 | 0 |
| jtag | other state | 3021 | 2957 | 36 | 0 | 28 | 0 | 0 |
| jtag | other value | 1536 | 1016 | 33 | 71 | 382 | 34 | 0 |
| jtag | record extra or missing | 244 | 242 | 2 | 0 | 0 | 0 | 0 |
| swd | stuck at 0 | 34 | 20 | 14 | 0 | 0 | 0 | 0 |
| swd | stuck at 1 | 69 | 58 | 7 | 0 | 0 | 4 | 0 |
| swd | takes the input | 76 | 31 | 45 | 0 | 0 | 0 | 0 |
| swd | keeps the stale value | 53 | 13 | 40 | 0 | 0 | 0 | 0 |
| swd | one clock early | 10 | 10 | 0 | 0 | 0 | 0 | 0 |
| swd | one clock late | 43 | 42 | 1 | 0 | 0 | 0 | 0 |
| swd | count plus one | 25 | 22 | 1 | 1 | 0 | 1 | 0 |
| swd | count minus one | 25 | 0 | 0 | 0 | 0 | 25 | 0 |
| swd | other value | 139 | 131 | 6 | 0 | 0 | 2 | 0 |
| swd | record extra or missing | 13 | 13 | 0 | 0 | 0 | 0 | 0 |

### By family

| protocol | family | chips | red | one rate only | position | equivalent | limit | uncovered |
|---|---|---|---|---|---|---|---|---|
| jtag | next | 3988 | 3870 | 42 | 20 | 48 | 8 | 0 |
| jtag | ins | 244 | 163 | 5 | 0 | 76 | 0 | 0 |
| jtag | rec | 244 | 242 | 2 | 0 | 0 | 0 | 0 |
| jtag | reg | 4552 | 3009 | 7 | 313 | 1127 | 96 | 0 |
| jtag | dec | 16 | 10 | 6 | 0 | 0 | 0 | 0 |
| jtag | decE | 8 | 8 | 0 | 0 | 0 | 0 | 0 |
| jtag | recval | 64 | 44 | 20 | 0 | 0 | 0 | 0 |
| jtag | tlr | 7 | 2 | 4 | 0 | 0 | 1 | 0 |
| jtag | oe | 61 | 61 | 0 | 0 | 0 | 0 | 0 |
| jtag | val | 85 | 85 | 0 | 0 | 0 | 0 | 0 |
| jtag | pwr_state | 15 | 15 | 0 | 0 | 0 | 0 | 0 |
| jtag | pwr_ins | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| swd | start | 23 | 22 | 1 | 0 | 0 | 0 | 0 |
| swd | lrmin | 25 | 22 | 1 | 1 | 0 | 1 | 0 |
| swd | lr49 | 25 | 0 | 0 | 0 | 0 | 25 | 0 |
| swd | noerr_k | 35 | 4 | 31 | 0 | 0 | 0 | 0 |
| swd | noerr_o | 15 | 10 | 5 | 0 | 0 | 0 | 0 |
| swd | noerr_w | 6 | 6 | 0 | 0 | 0 | 0 | 0 |
| swd | silent | 25 | 14 | 7 | 0 | 0 | 4 | 0 |
| swd | ack | 20 | 20 | 0 | 0 | 0 | 0 | 0 |
| swd | ackt | 20 | 20 | 0 | 0 | 0 | 0 | 0 |
| swd | rel | 10 | 10 | 0 | 0 | 0 | 0 | 0 |
| swd | csval | 48 | 42 | 6 | 0 | 0 | 0 | 0 |
| swd | idval | 4 | 4 | 0 | 0 | 0 | 0 | 0 |
| swd | cs_val | 12 | 12 | 0 | 0 | 0 | 0 | 0 |
| swd | cs_ign | 4 | 4 | 0 | 0 | 0 | 0 | 0 |
| swd | cs_dis | 4 | 4 | 0 | 0 | 0 | 0 | 0 |
| swd | dis | 14 | 9 | 5 | 0 | 0 | 0 | 0 |
| swd | ab | 16 | 3 | 13 | 0 | 0 | 0 | 0 |
| swd | qchg | 24 | 10 | 14 | 0 | 0 | 0 | 0 |
| swd | qset | 24 | 24 | 0 | 0 | 0 | 0 | 0 |
| swd | wclr | 7 | 7 | 0 | 0 | 0 | 0 | 0 |
| swd | wset | 7 | 7 | 0 | 0 | 0 | 0 | 0 |
| swd | rec | 13 | 13 | 0 | 0 | 0 | 0 | 0 |
| swd | recA | 3 | 3 | 0 | 0 | 0 | 0 | 0 |
| swd | recbit | 64 | 62 | 0 | 0 | 0 | 2 | 0 |
| swd | stuck | 35 | 4 | 31 | 0 | 0 | 0 | 0 |
| swd | pwr_q | 3 | 3 | 0 | 0 | 0 | 0 | 0 |
| swd | pwr_w | 1 | 1 | 0 | 0 | 0 | 0 | 0 |

### How the product was reduced

- JTAG, history: a point holds how the state was entered one rise back, not the whole walk. The model itself holds no more: its next state, register operation and TDO enable are functions of the state alone (jtag_spec.NEXT, Tap.rise); the one thing a longer history decides, the reset at the end of a run of TMS = 1, is a family of its own (tlr, by the state the run began in).
- JTAG, register content: for the instruction and identification registers the content of a point is the count of bits shifted since Capture (0-4, 0-32); the TDI bits shifted in before are not part of the point. For a chip that is red only with certain earlier bits the rows carry them (the script confirms each chip on its row); bypass has its one bit in the point.
- JTAG, position in a scan: a wrong next state is generated with all 15 states at every point without the position, and with the position (bits shifted so far) only as the inverted TMS decision in the Shift states; register operations are generated at every position.
- JTAG, position x edge off the straight scan: on the straight scan (Capture, Shift, Shift, ...) every position of every edge has its chips and each must be red. In Exit1, Pause and Exit2 and on the way back from Exit2 into Shift the product edge x TMS x TDI x position (up to 32) is not walked in full: there a chip wrong at one position that no row shows is counted as 'position not established' when the same wrong behaviour at the same edge is red at both rates at other positions (checked chip by chip, never assumed; the totals say how many positions are shown). The specification model has no position counter: the position stands for the register content there.
- JTAG, instruction codes: the decode of each of the 16 codes (any entry, any instruction before) and of each entry (Exit1-IR, Exit2-IR) x instruction before x class of the new code are two families, not their product (Tap.rise writes the instruction from the four bits alone). The edge out of Update-IR (TMS = 0 to Run-Test/Idle, TMS = 1 to Select-DR-Scan) x code is not a point either: a chip that is slow in Update-IR for one code is in no line of the table (the third blind round's L1).
- SWD: the full product state x event x stored bits x flag is cut into pairs: (origin, idle gap) x (first cycle high seen, line reset of 50 taken, request of each kind answered, each one framing fault refused); request kind x flag (answer, its timing); request kind x set of framing faults (refused, and the line reset after it taken); stored bits x flag (value read); value written (stored, ignored); event x stored bit, event x flag (kept). The model holds nothing else: after a finished transfer, a line reset or an error DpWire is in one of two states (waiting, protocol error) and Dp holds the two stored bits and the flag.
- SWD, origin: 13 origins (power-up; line reset; read of DPIDR, of CTRL/STAT; accepted write to ABORT, CTRL/STAT, SELECT; discarded write to each; FAULT of a CTRL/STAT and of a SELECT write; protocol error) x 2 gaps (the shortest the row grammar has, more) for the first cycle high and for the 50-cycle line reset; 'more' is one count, the default 8 idle cycles (chips named '..., idle]'): longer gaps are not points (the third blind round's L3: a chip that misses the line reset after 13 idle cycles and takes it after 8). The request kinds and the single framing faults are paired with 5 classes of origin (line reset, read, accepted write, discarded write, FAULT), not with the 13: at a Start bit DpWire holds nothing of what came before (shown by the offline test t_points_space: one wire state at every Start bit of every mandatory row). The three framing faults after a protocol error and the kinds of request before it are the stuck family (kind x fault set), not origins of their own.
- SWD, record bits: each data bit of a write record inverted when written as 0 and as 1 (64 chips), not per register; the header per register.
- Rate: every generated chip is taken as wrong only below the limit rate and as wrong only at it; a row at 1.25 MHz or slower counts as 1 MHz.

### Rows of fix 2: the chips first red on each

These rows were added after the last blind measurement (the second round): no tester has tried them.

| row | rate | cycles | generated chips first red on it at its rate |
|---|---|---|---|
| J31-walk1 | 1 MHz | 607 | 874 |
| J32-walk1-fast | 2 MHz | 607 | 1066 |
| J33-walk2 | 1 MHz | 607 | 1235 |
| J34-walk2-fast | 2 MHz | 607 | 1480 |
| J35-walk3 | 1 MHz | 610 | 637 |
| J36-walk3-fast | 2 MHz | 610 | 740 |
| J37-walk4 | 1 MHz | 604 | 624 |
| J38-walk4-fast | 2 MHz | 604 | 628 |
| J39-walk5 | 1 MHz | 605 | 379 |
| J40-walk5-fast | 2 MHz | 605 | 387 |
| J41-walk6 | 1 MHz | 608 | 351 |
| J42-walk6-fast | 2 MHz | 608 | 352 |
| J43-walk7 | 1 MHz | 625 | 222 |
| J44-walk7-fast | 2 MHz | 625 | 237 |
| J45-walk8 | 1 MHz | 606 | 249 |
| J46-walk8-fast | 2 MHz | 606 | 254 |
| J47-walk9 | 1 MHz | 206 | 172 |
| J48-walk9-fast | 2 MHz | 206 | 204 |
| J49-walk10 | 1 MHz | 120 | 125 |
| J50-walk10-fast | 2 MHz | 120 | 125 |
| J51-walk11 | 1 MHz | 68 | 33 |
| J52-walk11-fast | 2 MHz | 68 | 58 |
| J53-walk12 | 1 MHz | 72 | 42 |
| J54-walk12-fast | 2 MHz | 72 | 46 |
| S48-pts1 | 1 MHz | 980 | 5 |
| S49-pts1-fast | 2 MHz | 980 | 19 |
| S50-pts2 | 1 MHz | 902 | 5 |
| S51-pts2-fast | 2 MHz | 902 | 7 |
| S52-pts3 | 1 MHz | 917 | 6 |
| S53-pts3-fast | 2 MHz | 917 | 46 |
| S54-pts4 | 1 MHz | 911 | 5 |
| S55-pts4-fast | 2 MHz | 911 | 11 |
| S56-pts5 | 1 MHz | 965 | 5 |
| S57-pts5-fast | 2 MHz | 965 | 9 |
| S58-pts6 | 1 MHz | 952 | 8 |
| S59-pts6-fast | 2 MHz | 952 | 10 |
| S60-pts7 | 1 MHz | 965 | 4 |
| S61-pts7-fast | 2 MHz | 965 | 7 |
| S62-pts8 | 1 MHz | 874 | 4 |
| S63-pts8-fast | 2 MHz | 874 | 5 |
| S64-pts9 | 1 MHz | 363 | 3 |
| S65-pts9-fast | 2 MHz | 363 | 10 |
| S66-pts10 | 1 MHz | 288 | 2 |
| S67-pts10-fast | 2 MHz | 288 | 2 |

### Equivalent chips (no input tells them from the right chip)

- jtag `next`: 48 chips. no input sequence of any length tells it from the right chip (all N reachable states of the product searched). For example: next[(CAPTURE-DR EXIT1-DR 1 0 B), None, RUN-TEST/IDLE]; next[(CAPTURE-DR EXIT1-DR 1 0 I), None, RUN-TEST/IDLE].
- jtag `ins`: 76 chips. no input sequence of any length tells it from the right chip (all N reachable states of the product searched). For example: ins[(CAPTURE-IR EXIT1-IR 0 0 B), None, flip]; ins[(CAPTURE-IR EXIT1-IR 0 0 I), None, flip].
- jtag `reg`: 959 chips. no input sequence of any length tells it from the right chip (all N reachable states of the product searched). For example: reg[(EXIT1-DR UPDATE-DR 0 0 B), None, shift]; reg[(EXIT1-DR UPDATE-DR 0 0 B), None, cap].
- jtag `reg`: 168 chips. the wrong operation gives the right result for every content the point allows (N tried). For example: reg[(SELECT-DR-SCAN CAPTURE-DR 0 0 B), None, capshift]; reg[(SELECT-DR-SCAN CAPTURE-DR 0 0 B), None, zero].

### Limits (no mandatory row may show them)

- jtag `next`: 8 chips. no input sequence inside the mandatory scope (PROFILE §2.4, §2.8: instruction scans of exactly 4 bits, IDCODE scans of at most 32 bits) tells it from the right chip (all N reachable states of the product searched); only an optional row could. For example: next[(CAPTURE-IR SHIFT-IR 1 0 B), None, PAUSE-IR]; next[(CAPTURE-IR SHIFT-IR 1 0 I), None, PAUSE-IR].
- jtag `reg`: 96 chips. the bits that differ are shifted out after the 32nd: an IDCODE scan of the mandatory scope ends there (PROFILE §2.4; the true shift register is the optional row J13-opt-thru). For example: reg[(EXIT1-DR PAUSE-DR 0 0 I), 31, cap]; reg[(EXIT1-DR PAUSE-DR 0 0 I), 31, ones].
- jtag `tlr`: 1 chips. a run of TMS = 1 from Capture-IR to Test-Logic-Reset passes Update-IR after a 0-bit instruction scan: outside the mandatory scope (PROFILE §2.4, §2.8; optional row J28-opt-rstcap). For example: tlr[CAPTURE-IR].
- swd `lr49`: 25 chips. line resets shorter than 50 cycles are not tested: the specification does not say they must be ignored (PROFILE §5). For example: lr49[pwr, min]; lr49[lr, min].
- swd `lrmin`: 1 chips. after a request without an answer the released line reads 1 for 37 cycles and the row grammar lets only a line reset follow (swd_spec.parse_row; PROFILE §3.9): with no idle cycle between (`:i=0`, the gap of this chip) that line reset is 87 cycles high at the target, the bound of 50 is not on the wire; with idle cycles between, a 50-cycle line reset is on the wire as 50 (the chip lrmin[err, idle]). For example: lrmin[err, min].
- swd `silent`: 4 chips. the first request after a line reset is a DPIDR read in every row: anything else there is UNPREDICTABLE in the specification (PROFILE §3.1, §5). For example: silent[1, 1, lr]; silent[0, 0, lr].
- swd `recbit`: 2 chips. no register of the rows can be written with bit 0 or bit 1 set (PROFILE §3.3; the write masks). For example: recbit[0, 1]; recbit[1, 1].

### Point x rate not established (red at one rate only)

- jtag `next`: 42 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: next[(EXIT2-DR UPDATE-DR 0 0 B), None, TEST-LOGIC-RESET]; next[(EXIT2-DR UPDATE-DR 0 0 B), None, SELECT-DR-SCAN].
- jtag `ins`: 5 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: ins[(EXIT2-DR UPDATE-DR 0 0 B), None, flip]; ins[(EXIT2-IR UPDATE-IR 0 0 B), None, flip].
- jtag `rec`: 2 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: rec[(EXIT2-DR UPDATE-DR 0 0 B), None, None]; rec[(RUN-TEST/IDLE RUN-TEST/IDLE 0 0 B), None, None].
- jtag `reg`: 7 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: reg[(EXIT2-IR SHIFT-IR 1 1 I), 3, hold]; reg[(EXIT2-IR SHIFT-IR 1 1 I), 3, cap].
- jtag `dec`: 6 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: dec[5]; dec[6].
- jtag `recval`: 20 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: recval[5, 1]; recval[5, 2].
- jtag `tlr`: 4 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: tlr[CAPTURE-DR]; tlr[PAUSE-DR].
- swd `start`: 1 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: start[pwr, min].
- swd `lrmin`: 1 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: lrmin[pwr, min].
- swd `noerr_k`: 11 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: noerr_k[1, 0, par]; noerr_k[1, 1, stop].
- swd `noerr_k`: 20 chips. point x rate not established: no mandatory row walks the point at 1 MHz. For example: noerr_k[1, 0, par+stop]; noerr_k[1, 0, par+park].
- swd `noerr_o`: 5 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: noerr_o[lr, par]; noerr_o[lr, stop].
- swd `silent`: 6 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: silent[1, 0, dis]; silent[1, 0, flt].
- swd `silent`: 1 chips. point x rate not established: no mandatory row walks the point at 1 MHz. For example: silent[0, 1, flt].
- swd `csval`: 6 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: csval[0x50000000, 1, 31]; csval[0x50000000, 1, 30].
- swd `dis`: 5 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: dis[0, 0, 0, good]; dis[0, 0, 0, noflag].
- swd `ab`: 13 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: ab[0, 1]; ab[4, 0].
- swd `qchg`: 13 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: qchg[rd0, 0x10000000]; qchg[wr0, 0x40000000].
- swd `qchg`: 1 chips. point x rate not established: no mandatory row walks the point at 1 MHz. For example: qchg[flt2, 0x10000000].
- swd `stuck`: 11 chips. point x rate not established: no mandatory row walks the point at 2 MHz. For example: stuck[1, 0, par]; stuck[1, 1, stop].
- swd `stuck`: 20 chips. point x rate not established: no mandatory row walks the point at 1 MHz. For example: stuck[1, 0, par+stop]; stuck[1, 0, par+park].

### Point x position not established (JTAG, edges off the straight scan); point x idle count not established (SWD, measured)

- jtag `reg`: 313 chips. point x position not established: no mandatory row passes this edge off the straight scan with this count of bits shifted; the same wrong behaviour at the same edge is red at both rates with other counts. For example: reg[(EXIT1-DR PAUSE-DR 0 0 I), 10, shift]; reg[(EXIT1-DR PAUSE-DR 0 0 I), 10, cap].
- jtag `next`: 20 chips. point x position not established: no mandatory row passes this edge off the straight scan with this count of bits shifted; the same wrong behaviour at the same edge is red at both rates with other counts. For example: next[(EXIT2-DR SHIFT-DR 0 0 I), 10, EXIT1-DR]; next[(EXIT2-DR SHIFT-DR 0 1 I), 12, EXIT1-DR].
- swd `lrmin`: 1 chips. point x idle count not established: the generated chip is red on the rows (8 idle cycles before the line reset), but real chips at this point pass every mandatory row (the third blind round's L3: at 2 MHz a 50-cycle line reset in the protocol-error state is taken after 8 idle cycles and missed after 13); the idle count before a line reset is not a point of the table. For example: lrmin[err, idle].

### Uncovered

None.

### The third blind round: the measured strength of the lists (2026-12-23)

Round three (`docs/plans/w11/blind-c4r3/STATUS.txt`; judge and lists of fix 2 at 248e4d236). The lists were measured and are closed: no row was added after it, and none is changed by repair 3. A wrong chip of that round is the frozen firmware with one slip (a real program variant), run over ALL mandatory rows; the numbers are the tester's.

| protocol | real variants tried | red on a mandatory row | pass every row | of those: equivalent | limit | escape | red of those not equivalent | red of those neither equivalent nor a limit |
|---|---|---|---|---|---|---|---|---|
| jtag | 368 | 307 | 61 | 49 | 6 | 6 | 307 of 319 | 307 of 313 |
| swd | 376 | 298 | 78 | 55 | 15 | 8 | 298 of 321 | 298 of 306 |

Model chips (JTAG, wrong at one position of a pause, as edited dumps): 236 tried, 188 red, 48 pass: 24 take Exit2-DR to Update-DR as Shift after K bits (not in the table: a wrong next state with a position is generated in the Shift states only), 5 are 'position not established', 3 are limits (a part-shifted instruction register), 16 need a bit counter in bypass (outside the model). Two slips in one chip: no masking pair found (JTAG 7,438 + 11 of 7,438 + 12 red, SWD 6,000 + 10 of 6,000 + 12; the pairs alive are right programs or two limits).

The escapes: wrong chips that pass every mandatory row and are neither equivalent nor a limit. All 14 are wrong at 2 MHz only, each with one more condition that is not a point of the table.

- **L1** (JTAG, 6 variants: J-CSL-3, -5, -8, -9, -A, -C). Update-IR takes longer for one instruction code; at 2 MHz the next rise is missed, and it shows only when Update-IR is left with TMS = 1 (to Select-DR-Scan). Codes 5, 8, 9, A, C are the table's `dec` points 'red at one rate only': that label is right (no mandatory row walks them at 2 MHz). Code 3 is walked at 2 MHz (J09-fast), but there Update-IR is left with TMS = 0: the edge out of Update-IR x code is not a point of the table, so this chip is in no line of it (the generated chip `dec[3]`, a wrong decode at every rate and edge, is red and stays so). Shown by the tester's row KJ-codes-fast.
- **L2** (SWD, 3 variants: S-SLD-p092-12, -18, S-GSL-081-EV0). The path after an ABORT write that clears WDATAERR is too slow at 2 MHz; it shows only when the next request follows with no idle cycle. These are the table's 13 `ab` points 'red at one rate only': the label is right; the cause is the idle count after the write together with the rate, not the rate alone. Shown by the tester's row KS-ab-fast.
- **L3** (SWD, 5 variants: S-SLD-i000-18, S-ESL-002-18, S-GSL-000-EV0, -EV1, -EV2). In the protocol-error state every 0 on the line costs the chip more time: at 2 MHz a 50-cycle line reset is taken after 8 idle cycles (row S44-fast-min) and missed after 13. The table of fix 2 called the generated chip `lrmin[err, idle]` (the gap 'more' of the reductions) red at both rates: for the point that label did not hold, the idle count before a line reset is not a point of the table. The chip is now counted as 'idle count not established' (above). Shown by the tester's rows KS-lr50-err-fast and KS-lr50-err-wderr-fast.

Limits and wording the round checked:

- **L4** (no chip of the fault model). Chips that take 49, 48 or about 8 cycles high as a line reset pass every mandatory row and every row of the tester's own: no legal row sends fewer than 50 (the limit `lr49`). The limit `lrmin[err, min]` said the line reset after a lost request is 87 cycles high at the target: true only with no idle cycle after the request (`:i=0`); with the default 8 idle cycles a 50-cycle line reset is on the wire as 50. The wording is corrected (Limits, above).
- Not in the table, a limit of the row grammar (SWD, 8 variants): a chip without the protocol-error state, or one whose count of cycles high is not restarted by a 0, falls silent after a request without an answer all the same, because the grammar lets only a line reset follow such a request (PROFILE §3.9). No legal row can show them.
- The other limits among the passing variants: JTAG 5 that differ after the 32nd bit only and 1 that needs a 0-bit instruction scan; SWD 4 `lr49` and 3 that need writes outside the write masks.

The testers' rows (`docs/plans/w11/judge-c4/testers/rows-jtag.txt`, `rows-swd.txt`: KJ-codes-fast, KS-ab-fast, KS-lr50-err-fast, KS-lr50-err-wderr-fast) show the 14 escapes. They are the tester's rows, not rows of the mandatory lists and not part of the gate; main runs them on the frozen firmware (bench step `opt:testers/rows-jtag.txt opt:testers/rows-swd.txt`) and publishes them with the lists.

Random held-out rows (`randrows.py`, 20 rows of one seed per protocol) on the three strongest escapes of each protocol: J-CSL-5 red on 2 rows, J-CSL-C on 1, J-CSL-3 and the three SWD chips on none. `randrows.py --ext 1` (repair 3) draws the shapes of L1 and L3 (a scan ended with e=sel at 2 MHz; a lost request, 13 or more idle cycles and a 50-cycle line reset at 2 MHz); no tester has measured those rows.

### The second blind round's own chips (not generated)

Round one (`docs/plans/w11/blind-c4/STATUS.txt`): 130 of the tester's 136 cases were red on the lists of r1 (JTAG 67 of 69, SWD 63 of 67); the six that were not are the findings H1-H5, closed by fix 1 (rows for H1-H4, the interval rule of the drv columns for H5; the first part of this page).

Round two (`docs/plans/w11/blind-c4r2/STATUS.txt`): the tester ran 104 wrong chips of the tester's own on the lists of fix 1; 87 were red on a mandatory row (those rows and the judge's columns are unchanged, word for word), 17 passed every row (findings F1-F5 and the note N1). The 17, written here as the tester describes them (`c4pts.T_CHIPS`: the specification model with the wrong behaviour described, not the tester's code), on the lists as they are now. M-stay-UDR-0, which the tester withdrew as equivalent, is equivalent by the search too (offline test `t_points_equiv`).

| chip | finding | passes every row of fix 1 | red now on |
|---|---|---|---|
| M-pwr-state-RTI | F2 | yes | 1MHz:J31-walk1(drv) 2MHz:J32-walk1-fast(drv) |
| M-pwr-state-UDR | F2 | yes | 1MHz:J31-walk1(drv) 2MHz:J32-walk1-fast(drv) |
| M-reset-count5 | F3 | yes | 1MHz:J31-walk1(bits) 2MHz:J32-walk1-fast(bits) |
| M-byp-cap-or | F1 | yes | 1MHz:J33-walk2(bits) 2MHz:J34-walk2-fast(bits) |
| M-byp-cap-set | F1 | yes | 1MHz:J33-walk2(bits) 2MHz:J34-walk2-fast(bits) |
| M-byp-cap1-or | F1 | yes | 1MHz:J33-walk2(bits) 2MHz:J34-walk2-fast(bits) |
| M-byp-res-or | F1 | yes | 1MHz:J31-walk1(bits) 2MHz:J32-walk1-fast(bits) |
| M-byp-pause-or | F1 | yes | 1MHz:J31-walk1(bits) 2MHz:J32-walk1-fast(bits) |
| M-ir-cap-or | F1 | yes | 1MHz:J33-walk2(bits) 2MHz:J34-walk2-fast(bits) |
| M-ir-res-or | F1 | yes | 1MHz:J37-walk4(bits,rx) 2MHz:J38-walk4-fast(bits,rx) |
| M-ir-pause-or | F1 | yes | 1MHz:J33-walk2(rx) 2MHz:J34-walk2-fast(rx) |
| A-cap1-BYP | F5 | yes | 1MHz:J33-walk2(bits) 2MHz:J34-walk2-fast(bits) |
| M-lr-idle-51 | F4 | yes | 1MHz:S48-pts1(bits,drv,rx) 2MHz:S49-pts1-fast(bits,drv,rx) |
| M-lr-idle-52 | F4 | yes | 1MHz:S48-pts1(bits,drv,rx) 2MHz:S49-pts1-fast(bits,drv,rx) |
| M-lr-idle-54 | F4 | yes | 1MHz:S48-pts1(bits,drv,rx) 2MHz:S49-pts1-fast(bits,drv,rx) |
| M-lr-idle-56 | F4 | yes | 1MHz:S48-pts1(bits,drv,rx) 2MHz:S49-pts1-fast(bits,drv,rx) |
| M-cs-zero-ignored | N1 | yes | 1MHz:S60-pts7(bits) 2MHz:S61-pts7-fast(bits) |
