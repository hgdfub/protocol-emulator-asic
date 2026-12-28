"""Profile values of docs/plans/w11/judge-b1/PROFILE.md (W11-JUDGE-B1, role 戊). Every number has its source line in
PROFILE.md (sections 1-4; quotes in docs/plans/w11/judge-b1/raw/spec-excerpts.txt). Standard library only."""
CLK_NS = 25                  # 1.1 chip clock, 40 MHz
F_CLK = 40_000_000
FIFO_MARKER = 0x0100         # S9 SPI RX marker at every CS_n rise
FLAG_UNDERRUN = 1 << 2       # isa A.9 FLAGS [2]
FLAG_OVERRUN = 1 << 3        # isa A.9 FLAGS [3]
FLAG_ILL = 1 << 4            # isa A.9 FLAGS [4]
OSEL_UIO_A = 0x03            # isa 9.5 chip config: uio[0..3] selects
UIO_MASK = {"spi": 0x000F, "i2s": 0x0FFF, "dmx": 0x000F}     # 1.3 fields of the protocol's output pads
OUT_PADS = {"spi": (0,), "i2s": (0, 1, 2), "dmx": (0,)}        # uio pads the protocol drives (2.1, 3.1, 4.1)
IN_BITS = {"spi": (0, 1, 2), "i2s": (), "dmx": ()}             # ui_in bits the peer drives
PROTOS = ("spi", "i2s", "dmx")
GL_MAX_CYCLES = 500_000      # 1.5 gate-level row bound
S_BUDGET_NS = 600_000        # 1.5 allowance for bring-up and load before S in the gl bound (24,000 cycles)

# SPI (2.2)
SPI_SCK_MAX_HZ = F_CLK / 12  # S8
SPI_TSU_NS = 25              # S5 master input setup (DP256 table A-18 row 5); hold 0 (row 6)
SPI_GAP_MIN_NS = 100_000     # 2.3 tI >= 100 us in every row (host time for the marker and the next push)
SPI_FIRST_MIN_NS = 20_000    # first master write at least 20 us after S (the host's START frame ends before)
SPI_END_MARGIN_NS = 40_000   # run end at least 40 us after the last CS_n rise

# I2S (3.2)
I2S_WORD = 16                # I1
I2S_DELAY_FRAC = 0.8         # I5 tdtr <= 0.8 T
I2S_HL_FRAC = 0.35           # I6 tHC, tLC >= 0.35 T
I2S_RATE_TOL = 0.001         # I8 +-0.1 % of the span between the first and the last rising edge ...
I2S_RATE_SLACK_NS = 50       # ... plus two chip cycles (quantisation of the first and the last edge)
I2S_NCO_MIN = 0x000400       # P >= 4

# DMX (4.2)
DMX_TB_NOM = 4000            # D2 nominal bit time
DMX_TB_MIN = 3920            # D2
DMX_TB_MAX = 4080            # D2
DMX_BREAK_DETECT = 88_000    # E1.11 3.3: a low of at least 88 us is a BREAK
DMX_BREAK_MIN = 92_000       # D3
DMX_MAB_MIN = 12_000         # D4
DMX_MAX_1S = 1_000_000_000   # D4, D5, D6 (< 1 s), D7 (<= 1 s)
DMX_B2B_MIN = 1_204_000      # D7
DMX_SLOT_WINDOW = 40_000     # edges of a slot lie within 9 * 4.08 us = 36.72 us of its start; the next start >= 43.12 us
DMX_CUT_PRE = 20_000         # 4.4 sigrok: each packet's file starts 20 us before its BREAK
DMX_SIGROK_DOWNSAMPLE = 26   # 4.4 sigrok reads the 1 ns view at 38.46 MHz: decoder bit 153 samples = 3.978 us, so its
                             # end-of-stop-bit sample stays inside the stop bit with zero MARK between slots

# judge-view line names (sigrok channels)
VIEW = {"spi": ("spi_sck", "spi_mosi", "spi_cs", "spi_miso"), "i2s": ("i2s_sck", "i2s_ws", "i2s_sd"),
        "dmx": ("dmx",)}
