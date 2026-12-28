# W6-C5 record bench (role 乙; docs/plans/w6-c5/README.md §2): cocotb 2.0.1 + Icarus 13.0 of the HDL image, built
# like test/tt/gl/Makefile (RTL branch): the product wrapper and chip, the three IHP SRAM models (test/models, unmodified
# PDK copies), -DFUNCTIONAL, vvp -N ($stop of a model fails the run). No waveform dump (G-C runs: +dumpvcd).
# W7-A3: the top is the merged bench tb_host (tb_rec.v; docs/plans/w7-a3/README.md §2); COCOTB_TEST_MODULES
# rec_driver (the v1 host-frame driver, default) or gc_rec (the G-C module; PYTHONPATH must hold
# docs/plans/w7-a2/gc and test/host); PERIOD_NS 20 or 25 (one SIM_BUILD per period and chip).
#   CHIP_V=path      chip source (default tt/src/protoemu_chip.v; a planted copy for the red cases)
#   SIM_BUILD=dir    one build directory per chip copy
#   REC_SPEC, REC_OUT environment: the test spec (JSON) and the output directory (rec_driver.py)
#   PLUSARGS         +pins=... +probe=... +maxcyc=...
REPO ?= $(abspath $(PWD)/../..)
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
CHIP_V ?= $(REPO)/tt/src/protoemu_chip.v
WRAP_V ?= $(REPO)/tt/src/tt_um_hgdfub_protoemu.v
SIM_BUILD ?= sim_build/product
PERIOD_NS ?= 20

SRAM_MODELS  = $(REPO)/test/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v
SRAM_MODELS += $(REPO)/test/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v
SRAM_MODELS += $(REPO)/test/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v

SIM_ARGS += -N
COMPILE_ARGS += -DFUNCTIONAL -DPERIOD_NS=$(PERIOD_NS)
VERILOG_SOURCES = $(WRAP_V) $(CHIP_V) $(SRAM_MODELS) $(PWD)/tb_rec.v
TOPLEVEL = tb_host
COCOTB_TEST_MODULES ?= rec_driver

include $(shell cocotb-config --makefiles)/Makefile.sim
