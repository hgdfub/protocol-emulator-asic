"""Profile values of the tier-B B2 judges (W11-JUDGE-B2, role 己; docs/plans/w11/judge-b2/PROFILE.md). Every number has
its source line in PROFILE.md (§0-§5; quotes in docs/plans/w11/judge-b2/raw/spec-excerpts.txt). Standard library only."""
CLK_NS = 25                    # chip clock period (tb_host PERIOD_NS, 40 MHz)
GRID_OFF_NS = 10               # PROFILE 0.1: peer edges at S + 25 k + 10 ns
PROTOS = ("nec_tx", "nec_rx", "wiegand", "quad", "pulse")

# pads (PROFILE 0.1)
IN_PADS = {"nec_tx": (), "nec_rx": ("ui_in_0",), "wiegand": ("ui_in_0", "ui_in_1"), "quad": ("ui_in_0", "ui_in_1"),
           "pulse": ("ui_in_0",)}
IDLE = {"nec_rx": {"ui_in_0": 1}, "wiegand": {"ui_in_0": 1, "ui_in_1": 1}}   # quad / pulse: from the row
LED_PAD, LED_OE = "uio_out_0", "uio_oe_0"
QUIET_UO = tuple(f"uo_out_{k}" for k in range(7))
OSEL_ADDRS = (0x00, 0x01, 0x02, 0x03, 0x04)
OSEL_UIO_A = 0x03

# NEC (PROFILE §1, §2)
NEC_CARRIER_NS = 1e9 / 38000.0      # N1 26.316 us ([V] V1, V4; [R] R1)
NEC_CARRIER_TOL_EACH = 0.05         # N1 judge tolerance, each period
NEC_CARRIER_TOL_MEAN = 0.02         # N1 judge tolerance, burst mean
NEC_DUTY = (0.25 - 0.03, 1 / 3 + 0.03)   # N2 ([V] V4 1/3, [R] R1 "1/4 or 1/3")
NEC_GAP_PERIODS = 2                 # N3 a gap < 2 carrier periods stays inside a burst
NEC_LEADER_NS = 9000000             # N4
NEC_LEADER_DIST_NS = 13500000       # N4 leader start -> first data burst start
NEC_BURST_NS = 560000               # N5 [R] R1
NEC_D0_NS = 1125000                 # N5 "0"
NEC_D1_NS = 2250000                 # N5 "1"
NEC_REPEAT_DIST_NS = 11250000       # N7 9 ms + 2.25 ms
NEC_PERIOD_NS = 108000000           # N8 [V] V6
NEC_TOL = 0.05                      # N9 (= sigrok ir_nec tolerance)
NEC_MIN_SPACE_NS = 534375           # N11 562.5 us ([R] R1, the shortest NEC space) - 5 % (N9)
# N12 (fix 1): a burst of n carrier pulses spans n - 1 periods and one high; with N1's mean tolerance
# length / (1.02 T) <= n <= length / (0.98 T) + 1, T = NEC_CARRIER_NS (b2check.cycle_bounds)
# N13 (fix 1): the longest single high = the largest duty of N2 at the longest single period of N1: 10039.47 ns
NEC_HIGH_MAX_NS = NEC_DUTY[1] * NEC_CARRIER_NS * (1 + NEC_CARRIER_TOL_EACH)
NEC_H_FRAME, NEC_H_REPEAT = 0x0000, 0x0001   # IF: H = 0 frame, H != 0 repeat
NEC_REC_FRAME, NEC_REC_REPEAT, NEC_REC_ERR = 0x0001, 0x0002, 0x0003   # IF NEC receiver records

# Wiegand (PROFILE §3)
WG_TPW_NS = (20000, 100000)         # W2 [F] F2
WG_TPI_NS = (200000, 20000000)      # W3 [F] F2, F4
WG_MARGIN_NS = 1000000              # W6 the TR window keeps 1 ms from the next frame and from the run end
WG_BITWIDTH_OPTIONS = (1, 2, 4, 8, 16, 32)   # sigrok wiegand pd.py option values

# quadrature (PROFILE §4)
QD_UP = ((0, 0), (1, 0), (1, 1), (0, 1))     # Q2 [H] H3: (A, B) sequence counting up
QD_READ_WIN_NS = 30000              # a script 'read' occupies 30 us of quiet
QD_QUIET_BEFORE_NS = 20000          # no transition from 20 us before a READ frame to its end
QD_MIN_STEP_NS = 100                # Q5: 4 cycles
RA_X = 0x02                         # isa A.9 core 0 X

# pulse capture (PROFILE §5, author contract)
PC_UNIT_CYCLES = 2                  # C2
PC_TOL = 1                          # C2 +-1
RA_PARAM = 0x3A                     # isa A.9 PARAM [3:0] FIFO_DEPTH
RECORD_PROTOS = ("nec_rx", "wiegand", "pulse")   # the programs whose RX words are judged: the final drain must empty the FIFO

# runs
END_MIN_NS = 20000                  # the run end lies at least 20 us after the last scheduled event
CLK_KEEP_NS = 1000                  # PROFILE 0.6: clock changes kept up to edge 0 + 1 us
POP_MARGIN_NS = 100000            # a timed pop lies at least 100 us before the next frame
