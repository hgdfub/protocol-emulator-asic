# W7-A2 G-C on the RTL (role 乙; docs/plans/w7-a2/README.md §2): test/host/tb_host.v (W7-P1/A1 bench, unchanged) with
# the cocotb module gc_tests.py of this directory; built as test/host/Makefile: the product wrapper, the chip view
# CHIP_V (default the P view of pin 73915844), the IHP SRAM models, -DFUNCTIONAL, Icarus with vvp -N.
#   PERIOD_NS  20 or 25 (the W3 case's clock); one SIM_BUILD per period
# Run from this directory with PYTHONPATH holding this directory and test/host (run-gc.sh does).
REPO ?= $(abspath $(PWD)/../../../..)
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
CHIP_V ?= $(REPO)/docs/plans/w6-f3pre/P/protoemu_chip.v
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
COCOTB_TEST_MODULES = gc_tests

include $(shell cocotb-config --makefiles)/Makefile.sim
