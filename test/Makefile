# Product cocotb test, RTL and gate level (W6-F1 item N6, 2026-12-01; cocotb 2.0.1 + Icarus 13.0).
# Based on TinyTapeout/ttihp-verilog-template@b86a2a78 test/Makefile (Apache-2.0) via probe/sram/test/Makefile;
# changes: the product sources, the three IHP SRAM models in both branches, -DFUNCTIONAL in both, sg13cmos5l_udp.v at
# gate level, vvp -N, the test module, and the two hooks below. Contract: docs/plans/w6-f1/README.md (N6).
# In an assembled TT project this directory is test/ (env/harden/harden-job.sh copies it there, the SRAM models into
# test/models/), the sources are ../src. `make` runs RTL; `make GATES=yes` runs gate level on gate_level_netlist.v
# (tt_submission/*.v copied in first, as the official gl_test job does).
#   EXPECT_DESIGN_ID=0x........   optional: the walk must also equal it (the expected ID comes from ../src/protoemu_chip.v,
#                                 READ 0x38/0x39; W7-S15B item 1, test_protoemu_gl.py)
#   EXTRA_TEST_MODULES=a,b        hook: more cocotb modules in this directory (e.g. a UART test on the netlist later)
#   EXTRA_VERILOG_SOURCES=...     hook: more Verilog for those tests (e.g. a UART model)

SIM ?= icarus
FST ?= -fst
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
# The port-only RM_*.v views in ../src (LibreLane's blackboxes) are NOT listed: the models below define the same
# modules.
PROJECT_SOURCES = tt_um_hgdfub_protoemu.v protoemu_chip.v

# IHP SRAM behavioural models: unmodified copies from IHP-Open-PDK 2bbec755 ihp-sg13g2/libs.ref/sg13g2_sram/verilog/
# (Apache-2.0, models/NOTICE), byte-compared with the PDK when staged. Needed in BOTH branches: the netlist keeps the
# macros as instances.
SRAM_MODELS  = $(PWD)/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v
SRAM_MODELS += $(PWD)/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v
SRAM_MODELS += $(PWD)/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v

# vvp -N: $stop ends the simulation with exit code 1 (the IHP models call $stop on a misuse; without -N vvp carried
# on and the suite stayed green, probe negative control DLY0).
SIM_ARGS += -N

EXTRA_TEST_MODULES ?=
EXTRA_VERILOG_SOURCES ?=

ifneq ($(GATES),yes)

# RTL. -DFUNCTIONAL: without it the SRAM model takes its specify branch and reads X (v1 3.10).
SIM_BUILD        = sim_build/rtl
COMPILE_ARGS    += -DFUNCTIONAL
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))
VERILOG_SOURCES += $(SRAM_MODELS)

else

# Gate level.
SIM_BUILD        = sim_build/gl
COMPILE_ARGS    += -DGL_TEST
COMPILE_ARGS    += -DFUNCTIONAL
COMPILE_ARGS    += -DSIM
VERILOG_SOURCES += $(PDK_ROOT)/ihp-sg13cmos5l/libs.ref/sg13cmos5l_io/verilog/sg13cmos5l_io.v
VERILOG_SOURCES += $(PDK_ROOT)/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog/sg13cmos5l_stdcell.v
# The template omits this file; sg13cmos5l_stdcell.v uses UDPs that only it defines (probe plan section 0, finding 4).
VERILOG_SOURCES += $(PDK_ROOT)/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog/sg13cmos5l_udp.v
VERILOG_SOURCES += $(SRAM_MODELS)
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v

endif

COMPILE_ARGS    += -I$(SRC_DIR)
VERILOG_SOURCES += $(EXTRA_VERILOG_SOURCES)
VERILOG_SOURCES += $(PWD)/tb.v
TOPLEVEL = tb

COCOTB_TEST_MODULES = test_protoemu_gl
ifneq ($(EXTRA_TEST_MODULES),)
COCOTB_TEST_MODULES := $(COCOTB_TEST_MODULES),$(EXTRA_TEST_MODULES)
endif

include $(shell cocotb-config --makefiles)/Makefile.sim
