# W7-D part 1 (role 乙): cocotb build of the two-host differential bench (tb_diff.v around test/host/tb_host.v),
# built like test/host/Makefile: the product wrapper, the chip view CHIP_V (default tt/src/protoemu_chip.v, the pin
# 4d5de8f5), the three IHP SRAM models (test/models, unmodified PDK copies), -DFUNCTIONAL; Icarus with vvp -N.
#   CHIP_V=path    chip source (a planted copy for the bad-RTL runs)
#   SIM_BUILD=dir  one build directory per chip view
#   PERIOD_NS      clock period (default 25 = 40 MHz)
# The run itself is configured by DIFF_* environment variables (diff_tests.py).
REPO ?= $(abspath $(PWD)/../..)
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
CHIP_V ?= $(REPO)/tt/src/protoemu_chip.v
WRAP_V ?= $(REPO)/tt/src/tt_um_hgdfub_protoemu.v
SIM_BUILD ?= sim_build/$(SIM)
PERIOD_NS ?= 25

SRAM_MODELS  = $(REPO)/test/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v
SRAM_MODELS += $(REPO)/test/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v
SRAM_MODELS += $(REPO)/test/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v

ifneq ($(SIM),icarus)
$(error the differential bench runs on Icarus only (X on MISO and on the OP bus must stay visible))
endif
SIM_ARGS += -N
COMPILE_ARGS += -DFUNCTIONAL -DPERIOD_NS=$(PERIOD_NS)
VERILOG_SOURCES = $(WRAP_V) $(CHIP_V) $(SRAM_MODELS) $(REPO)/test/host/tb_host.v $(PWD)/tb_diff.v
TOPLEVEL = tb_diff
COCOTB_TEST_MODULES = diff_tests

include $(shell cocotb-config --makefiles)/Makefile.sim
