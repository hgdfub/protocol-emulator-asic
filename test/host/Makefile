# W7-P1 cocotb host bench (role 乙; docs/plans/w7-p1/README.md §2): cocotb 2.0.1 with Icarus 13.0 (default) or
# Verilator (SIM=verilator, the speed comparison of README §5 only) of the HDL image, built like test/rec/Makefile:
# the product wrapper, the chip view CHIP_V (default the P view of pin 73915844, design ID 0x25F40EC8), the three IHP
# SRAM models (test/models, unmodified PDK copies), -DFUNCTIONAL; Icarus with vvp -N ($stop of a model fails the run).
# No waveform dump.
#   CHIP_V=path      chip source
#   SIM_BUILD=dir    one build directory per chip copy and simulator
#   PERIOD_NS        clock period (default 25 = 40 MHz, the product clock since A3)
#   HOST_* environment: see host_tests.py
REPO ?= $(abspath $(PWD)/../..)
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
CHIP_V ?= $(REPO)/docs/plans/w6-f3pre/P/protoemu_chip.v
WRAP_V ?= $(REPO)/tt/src/tt_um_hgdfub_protoemu.v
SIM_BUILD ?= sim_build/$(SIM)
PERIOD_NS ?= 25

SRAM_MODELS  = $(REPO)/test/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v
SRAM_MODELS += $(REPO)/test/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v
SRAM_MODELS += $(REPO)/test/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v

ifeq ($(SIM),icarus)
SIM_ARGS += -N
COMPILE_ARGS += -DFUNCTIONAL -DPERIOD_NS=$(PERIOD_NS)
else
# Verilator: the flags of the W4-J chip build (docs/plans/w4-j/README.md §3) plus --timing for the delay layer
EXTRA_ARGS += --timing --timescale 1ns/1ps -DFUNCTIONAL -DPERIOD_NS=$(PERIOD_NS) --x-initial unique --x-assign unique \
  -Wno-fatal
endif
VERILOG_SOURCES = $(WRAP_V) $(CHIP_V) $(SRAM_MODELS) $(PWD)/tb_host.v
TOPLEVEL = tb_host
COCOTB_TEST_MODULES = host_tests

include $(shell cocotb-config --makefiles)/Makefile.sim
