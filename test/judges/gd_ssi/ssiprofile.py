"""SSI profile values of docs/plans/w11/judge-ssi/PROFILE.md (W11-J, role 卯). Every number here has its source
line in PROFILE.md §1-§2 (SICK 8027422/2022-02-08 figure 2, Q-numbers of raw/sick-8027422-excerpt.txt).
Standard library only."""
N_BITS = 24              # P1  position bits, no error bits (SICK §3.7 KH53, Q14)
T_NS = 2000              # P4  500 kHz master clock
HALF_NS = T_NS // 2      # P4  50 % duty; P8 tv < T/2
EDGES = N_BITS + 1       # P6  falling and rising edges per frame
TM_MIN_NS = 15000        # P11 tm 15 us ..
TM_MAX_NS = 25000        #     .. 25 us (Q8)
TP_MIN_NS = 26000        # P13 bench minimum pause, last rising edge to next first falling edge (> tm max)
FIRST_MIN_NS = 20000     # P15 first F1 at least 20 us after the start mark S
END_MIN_NS = 30000       # rows: the run ends at least 30 us after the last R25 (> tm max + T/2)
GAP_NS = 4 * T_NS        # frame split: a fall after the clock was high this long starts a new frame
CLK_NS = 25              # chip clock period (tb_host PERIOD_NS, 40 MHz)

CLOCK_PAD = "ui_in_0"    # §2 CLOCK, peer -> chip
DATA_PAD = "uo_out_4"    # §2 DATA, chip -> peer, push-pull
VIEW_CLK = "ssi_clk"     # judge-view line names (sigrok channels)
VIEW_DATA = "ssi_data"
QUIET_UO = ("uo_out_0", "uo_out_1", "uo_out_2", "uo_out_3", "uo_out_5", "uo_out_6")   # §2 must stay constant
OSEL_UO_B = 0x01         # isa §2.15.4 chip map
DATA_FIELD_MASK = 0x03E0  # OSEL_UO_B [9:5] = uo_out[4]

SIGROK = {"cpol": 1, "cpha": 0, "bitorder": "msb-first", "wordsize": EDGES}


def word(position):
    """the 25-bit word a master sampling every falling edge reads: DATA's idle 1 at F1, then the position"""
    return (1 << N_BITS) | position
