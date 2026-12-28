# W11-JUDGE-C4 bench (../PROFILE.md §2.6, §3.6, §4): test/host/tb_host.v (W7-P1/A1 bench, unchanged) with the cocotb
# module c4_tests.py of this directory (protocol by C4_PROTO); built as docs/plans/w11/judge-c2/bench/Makefile: the
# product wrapper, the chip view CHIP_V (default the P view of the final pin 4d5de8f5), the IHP SRAM models,
# -DFUNCTIONAL, Icarus with vvp -N. Run from this directory with PYTHONPATH as run-c4.sh sets it.
REPO ?= $(abspath $(PWD)/../../../../..)
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
CHIP_V ?= $(REPO)/docs/plans/w7-a3/P/protoemu_chip.v
WRAP_V ?= $(REPO)/tt/src/tt_um_hgdfub_protoemu.v
PERIOD_NS ?= 25
SIM_BUILD ?= sim_build/$(SIM)-p$(PERIOD_NS)

SRAM_MODELS  = $(REPO)/test/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v
SRAM_MODELS += $(REPO)/test/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v
SRAM_MODELS += $(REPO)/test/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v

SIM_ARGS += -N
COMPILE_ARGS += -DFUNCTIONAL -DPERIOD_NS=$(PERIOD_NS)
VERILOG_SOURCES = $(WRAP_V) $(CHIP_V) $(SRAM_MODELS) $(REPO)/test/host/tb_host.v
TOPLEVEL = tb_host
COCOTB_TEST_MODULES = c4_tests

include $(shell cocotb-config --makefiles)/Makefile.sim
