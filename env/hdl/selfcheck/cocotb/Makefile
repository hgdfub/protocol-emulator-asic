# Same shape as the Tiny Tapeout template test/Makefile (cocotb 2.0.1, icarus), pointed at
# the Hardcaml-generated counter4.v that selfcheck.sh copies next to this file.
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
VERILOG_SOURCES = $(PWD)/counter4.v
TOPLEVEL = counter4
COCOTB_TEST_MODULES = test_counter4
include $(shell cocotb-config --makefiles)/Makefile.sim
