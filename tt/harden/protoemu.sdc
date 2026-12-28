# protoemu product SDC (W4-K step K1 2026-11-21; values sourced in K2 2026-11-21, ruling 49). Used by LibreLane as
# PNR_SDC_FILE and SIGNOFF_SDC_FILE (tt/harden/config.json; both files are staged into the TT project's src/). First
# use: OpenROAD.STAPrePNR, marked "pre-layout" in every report.
# SPDX-License-Identifier: Apache-2.0
#
# Shape: LibreLane's default SDC, scripts/base.sdc of LibreLane 3.1.0.dev3 (the SDC a Tiny Tapeout CMOS5L project gets
# when it sets no PNR_SDC_FILE; the TT template b86a2a78 ships no SDC and tt_tool --create-user-config adds no SDC
# variable: docs/plans/w4-k/raw/synB2-20261121132201/out/P/user_config.json). The copy read from the driver image is
# docs/plans/w4-k/raw/synB2-20261121132201/out/librelane-base.sdc (sha256 34c8f331c366db51); every command below is
# one of its commands with the LibreLane variable it reads replaced by that variable's value in the resolved
# configuration of the K1 product run (docs/plans/w4-k/raw/synB2-20261121132201/out/P/resolved.json), so that a
# changed default cannot change the product's constraints silently:
#   create_clock          CLOCK_PORT clk, CLOCK_PERIOD 20 (ns; 50 MHz = tt/info.yaml clock_hz)
#   set_input_delay /     CLOCK_PERIOD * IO_DELAY_CONSTRAINT / 100 = 20 * 20 / 100 = 4.0 ns on every input except clk
#   set_output_delay      (rst_n included: base.sdc's reset exception is commented out) and on every output
#   set_max_fanout        MAX_FANOUT_CONSTRAINT 10 on the design
#   (no max_transition / max_capacitance)  MAX_TRANSITION_CONSTRAINT and MAX_CAPACITANCE_CONSTRAINT are null, so
#                         base.sdc sets neither; the liberty defaults apply
#   set_driving_cell      SYNTH_DRIVING_CELL sg13cmos5l_buf_4/X on every input except clk; SYNTH_CLK_DRIVING_CELL is
#                         null, so base.sdc uses the same cell on clk
#   set_load              OUTPUT_CAP_LOAD 6 (fF) / 1000 = 0.006 pF on every output
#   set_clock_uncertainty CLOCK_UNCERTAINTY_CONSTRAINT 0.25 ns
#   set_clock_transition  CLOCK_TRANSITION_CONSTRAINT 0.15 ns
#   set_timing_derate     TIME_DERATING_CONSTRAINT 5 %: early 0.95, late 1.05
#   clock propagation     base.sdc's rule as is: ideal while LibreLane sets OPENLANE_SDC_IDEAL_CLOCKS (the steps before
#                         CTS, STAPrePNR included: its _env tcl in synB2 sets it to 1), propagated otherwise (signoff)
# Which layer sets each value (the PDK's libs.tech/librelane/config.tcl or LibreLane's own default) is printed by the
# K2 route-B job from the pinned PDK and LibreLane image (docs/plans/w4-k/route-b-job.sh, lines "ROUTEB sdc-source").
# UNVERIFIED (assumptions, not measurements): that these defaults model the real Tiny Tapeout environment. The
# 4.0 ns external input/output delays and the 6 fF output load stand for the TT output multiplexer, pad, board and
# host side (t_io, isa §10.8.1), none of which is published or measured for IHP CMOS5L; buf_4 as the driver of every
# input stands for the TT input multiplexer. The pads ui_in and uio_in reach only 2-stage synchronisers (tape §2.1
# R-c) and rst_n only the reset synchroniser, so those input paths are not functional limits.
# Not constrained here (W6, gate G-B): recovery/removal of the synchronised reset are checked from the liberty arcs of
# the RESET_B flip-flops without extra commands; no false path or multicycle path is declared.
# K1 -> K2 changes: set_max_fanout, set_driving_cell and set_timing_derate added (base.sdc); the assumed
# set_input_transition 0.15 removed (base.sdc models the inputs by the driving cell, not by a transition); the clock
# propagation rule added; values otherwise unchanged.

set clk_period 25.0
set io_delay [expr {$clk_period * 20 / 100}]

create_clock [get_ports clk] -name clk -period $clk_period

set_max_fanout 10 [current_design]

set clk_input [get_ports clk]
set clk_indx [lsearch [all_inputs] $clk_input]
set all_inputs_wo_clk [lreplace [all_inputs] $clk_indx $clk_indx]

set_input_delay $io_delay -clock [get_clocks clk] $all_inputs_wo_clk
set_output_delay $io_delay -clock [get_clocks clk] [all_outputs]

set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin X $all_inputs_wo_clk
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin X $clk_input

set_load 0.006 [all_outputs]

set_clock_uncertainty 0.25 [get_clocks clk]
set_clock_transition 0.15 [get_clocks clk]

set_timing_derate -early 0.95
set_timing_derate -late 1.05

if { [info exists ::env(OPENLANE_SDC_IDEAL_CLOCKS)] && $::env(OPENLANE_SDC_IDEAL_CLOCKS) } {
    unset_propagated_clock [all_clocks]
} else {
    set_propagated_clock [all_clocks]
}
