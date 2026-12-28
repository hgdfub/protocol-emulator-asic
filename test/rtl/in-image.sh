#!/usr/bin/env bash
# W4-A1 checks of the product RTL skeleton (lint step: W4-A close part 1), run INSIDE protoemu-hdl:w1-locked
# from the root of a staged tree (dune-project, hw/, test/rtl/, test/models/, tt/, probe/sram/src/,
# tools/lockstep/lint.sh, tools/lockstep/lint-waivers.vlt). Contract (hw/README.md section 9):
#   usage: OUT=<dir> bash test/rtl/in-image.sh [STEP...]     (no STEP = all, in this order)
#   Steps: tools build unit core coreunit coreunits nco engine boundary boundary2 hostif hostifrt recorder shadow gen v0 wrapper m1diff formal chip recport padcone p7ena lint
#   (core: W4-D step D1, hw/README.md section 15.8; coreunit: W4-D step D2, section 15.9.6; coreunits: W4-D step D3,
#   section 15.10.3; nco: W4-E step E1, section 15.11.4; boundary: W4-G step G1, section 16.7; boundary2: W4-G step
#   G2, section 16.13; hostif and p7ena: W4-H, section 17.12; engine: W4-F step F1, section 18.8; recorder: W6-A1, section 20.8; recport: W6-A2, section 22.8; hostifrt: W6-T1, section 23.7; padcone: W7-R3, section 26.2, in the default list since W7-R4)
#   Every check prints one line "OK    <what>" or "WRONG <what>" (good inputs must be green, planted
#   defects red for the named reason); the run ends with "SUMMARY ok=N wrong=M" and exits 0 iff
#   M = 0, else 1 (2 = unknown step). Raw logs go to $OUT (default out/logs).
#   Set DUNE_CACHE=disabled in the calling command (the image's dune cache is not part of the build).
set -uo pipefail
OUT=${OUT:-out/logs}
mkdir -p "$OUT" out
ROOT=$(pwd)
ok=0 wrong=0
note() { echo "[$(date -u +%H:%M:%S)] $*"; }
good() { ok=$((ok + 1)); note "OK    $*"; }
bad() { wrong=$((wrong + 1)); note "WRONG $*"; }
want_rc() { # what rc required
  if [ "$2" = "$3" ]; then good "$1 (rc=$2)"; else bad "$1 (rc=$2, required $3)"; fi
}

step_tools() {
  {
    echo "dune $(dune --version 2>&1)"; ocamlfind ocamlopt -version 2>&1 | sed 's/^/ocaml /'
    ocamlfind list 2>/dev/null | grep -E '^hardcaml ' ; iverilog -V 2>&1 | head -n 1; yosys -V
    sby --version 2>&1 | head -n 1; verilator --version; python3 --version
  } > "$OUT/tools.txt" 2>&1
  sed 's/^/      /' "$OUT/tools.txt"
}

step_build() {
  dune build ./hw/rtl ./hw/gen ./test/rtl > "$OUT/build.txt" 2>&1
  local rc=$?
  tail -n 40 "$OUT/build.txt" | sed 's/^/      /'
  want_rc "dune build ./hw/rtl ./hw/gen ./test/rtl" $rc 0
}

# one Cyclesim test executable; good: rc 0 + RESULT ... PASS; planted: rc 1 + RESULT ... FAIL. Each executable runs
# under a wall-clock limit of UNIT_TIMEOUT_S seconds (default 600; W4-E step E1, after a test looped for 25 hours on a
# bad implementation, docs/plans/w4-e/MAIN-NOTE-2026-11-21.txt): a test that hits it ends with rc 124 (137 if it had
# to be killed), which is WRONG whether PASS or FAIL was required.
unit_one() { # exe args... -- want
  local want=${*: -1} exe=$1 log rc res
  set -- "${@:1:$#-1}"
  log="$OUT/unit-$(echo "$*" | tr ' /' '--').txt"
  timeout -k 10 "${UNIT_TIMEOUT_S:-600}" "./_build/default/test/rtl/$exe.exe" "${@:2}" > "$log" 2>&1
  rc=$?
  res=$(grep -E '^RESULT' "$log" | tail -n 1)
  if [ "$want" = PASS ] && [ $rc -eq 0 ] && [[ "$res" == *" PASS" ]]; then
    good "unit $*: $res"
  elif [ "$want" = FAIL ] && [ $rc -eq 1 ] && [[ "$res" == *" FAIL" ]]; then
    good "unit $* (planted defect): red as required: $res; first: $(grep -m1 '^ASSERT FAIL' "$log" | cut -c1-220)"
  else
    bad "unit $*: rc=$rc '$res' (required $want); first: $(grep -m1 -E '^ASSERT FAIL|exception|Error' "$log" | cut -c1-220)"
  fi
}
step_unit() {
  unit_one test_params PASS
  unit_one test_reset_sync PASS
  unit_one test_reset_sync one_stage FAIL
  unit_one test_rst PASS
  unit_one test_rst async_only FAIL
  unit_one test_rst direct_init FAIL
  local g v
  for g in prog rec; do
    unit_one test_sram "$g" PASS
    for v in comb_read ren_no_hold no_write_through; do unit_one test_sram "$g" "$v" FAIL; done
  done
  unit_one test_chip PASS
  unit_one test_chip one_stage FAIL
}

# W4-D step D1 (hw/README.md section 15.8): one core against the cycle-level transcription of the isa text, one
# group per instruction class or control feature, each good (PASS) and with its own planted defect (FAIL); then the
# W4-B next-address test again (section 11.3), because D1 changed hw/rtl/next_addr.ml and hw/isa/encoding.ml.
CORE_GROUPS=(fetch:wrap_ignored run:step_no_halt reset:reset_keeps_evt trap:trap_gates_ren monitor:stalling_on_trap
  alu:alu_sub_swapped djnz:djnz_x_ne_0 jmp:jk_swapped mov:ext_off_by_one set:setx_no_oe evt:evt_clear_wins
  hostwr:fw_beats_host random:mov_osr_keeps_cnt shift:outb_lsb_wrong_end shift:engine_beats_direct
  pktisr:fw_insert_beats_engine pktisr:clr_drops_engine_bit)
step_core() {
  local gv rc
  for gv in "${CORE_GROUPS[@]}"; do
    unit_one test_core "${gv%%:*}" PASS
    unit_one test_core "${gv%%:*}" "${gv#*:}" FAIL
  done
  ./_build/default/test/rtl/test_core.exe > "$OUT/core-usage.txt" 2>&1
  want_rc "test_core.exe without arguments is a usage error" $? 2
  ./_build/default/test/rtl/test_core.exe fetch no_such_defect >> "$OUT/core-usage.txt" 2>&1
  rc=$?
  want_rc "test_core.exe with an unknown planted defect is a usage error" $rc 2
  unit_one decoder/test_next_addr good PASS
  unit_one decoder/test_next_addr outb_row_mask FAIL
}

# W4-D step D2 (hw/README.md section 15.9.6): one core with its D2 blocks (configuration table, FIFOs, timer,
# divergence outlet) against the composed transcription of the isa text; every group good (PASS), with its own planted
# defect (FAIL) and with the blocks as D1 stubbed them (stub: FAIL; the state before step D2).
COREUNIT_GROUPS=(fifo:push_full_with_pop pullpush:pull_ignores_txne flags:clear_beats_event timer:ps_not_restarted
  tout:tout_on_m00 cfg:nco_ctl_follow_bit cfgw:cfgw_beats_host assert:halt_without_latch random:push_isr_full_width
  auto:apush_unmasked epush:fw_push_kept)
step_coreunit() {
  local gv rc
  for gv in "${COREUNIT_GROUPS[@]}"; do
    unit_one test_core_unit "${gv%%:*}" PASS
    unit_one test_core_unit "${gv%%:*}" "${gv#*:}" FAIL
    unit_one test_core_unit "${gv%%:*}" stub FAIL
  done
  ./_build/default/test/rtl/test_core_unit.exe > "$OUT/coreunit-usage.txt" 2>&1
  want_rc "test_core_unit.exe without arguments is a usage error" $? 2
  ./_build/default/test/rtl/test_core_unit.exe fifo no_such_defect >> "$OUT/coreunit-usage.txt" 2>&1
  rc=$?
  want_rc "test_core_unit.exe with an unknown planted defect is a usage error" $rc 2
}

# W4-D step D3 (hw/README.md section 15.10.3): the core-unit entry point. run: one program per core through
# Core_units.circuit with every environment input driven (PASS), and with each planted wiring defect (FAIL);
# boundary: the chip builds its cores through Core_units.create (PASS).
COREUNITS_WIRING=(dout_swapped latched_swapped env_swapped host_evt_swapped)
# W4-E step E1 (section 15.11.4): the nco group's planted defects
COREUNITS_NCO=(restart_low_only restart_host_only restart_on_change halt_beats_restart late_freeze anchor_keeps_tickp
  same_cycle_consume inbc_keeps engine_owned_delivered mask_tick_suppressed)
# W4-E step E2 (section 15.12.6): groups init (MODE, INIT and its hold on core 0) and follow (the FOLLOW_RTL 1 circuit)
COREUNITS_INIT=(init_in_drive edge_is_level timeout_beats_edge runs_while_halted no_refetch_run tr0_live hold_end_keeps
  mode_switch_keeps reset_keeps count_in_d tout_without_o load_on_tr0 anchor_on_timeout init_uses_h init_keeps_tickp)
COREUNITS_FOLLOW=(follow_ignores_en follow_ignores_mode follow_err_sign)
step_coreunits() {
  local v rc
  unit_one test_core_units run PASS
  for v in "${COREUNITS_WIRING[@]}"; do unit_one test_core_units run "$v" FAIL; done
  unit_one test_core_units boundary PASS
  unit_one test_core_units nco PASS
  for v in "${COREUNITS_NCO[@]}"; do unit_one test_core_units nco "$v" FAIL; done
  unit_one test_core_units init PASS
  for v in "${COREUNITS_INIT[@]}"; do unit_one test_core_units init "$v" FAIL; done
  unit_one test_core_units follow PASS
  for v in "${COREUNITS_FOLLOW[@]}"; do unit_one test_core_units follow "$v" FAIL; done
  ./_build/default/test/rtl/test_core_units.exe > "$OUT/coreunits-usage.txt" 2>&1
  want_rc "test_core_units.exe without arguments is a usage error" $? 2
  ./_build/default/test/rtl/test_core_units.exe run no_such_defect >> "$OUT/coreunits-usage.txt" 2>&1
  rc=$?
  want_rc "test_core_units.exe with an unknown planted defect is a usage error" $rc 2
  ./_build/default/test/rtl/test_core_units.exe boundary dout_swapped >> "$OUT/coreunits-usage.txt" 2>&1
  rc=$?
  want_rc "test_core_units.exe boundary with a planted defect is a usage error" $rc 2
  ./_build/default/test/rtl/test_core_units.exe init dout_swapped >> "$OUT/coreunits-usage.txt" 2>&1
  rc=$?
  want_rc "test_core_units.exe init with a wiring defect is a usage error" $rc 2
}

# W4-E step E1 (hw/README.md section 15.11.4): the NCO block alone. Every group good (PASS) under both case-4 rules
# (MODE suppress, frozen); every planted defect FAIL in its group and in random (MODE suppress); other_mode (the circuit
# built with the other clkrec_tick) FAIL in rephase and random under both MODEs; usage errors rc 2.
NCO_GROUPS=(schedule:short_adder,no_per_clamp,no_h_clamp
  phase:counts_while_halted,late_freeze,anchor_keeps_tick,anchor_keeps_tickp,restart_keeps_tickp,halt_beats_restart,unmet_anchor,reset_keeps_acc
  tickp:same_cycle_consume,stalled_consumes,inbc_keeps,engine_owned_delivered
  rephase:rephase_clears_tickp,rephase_beats_anchor,rephase_while_halted,rephase_no_min,mask_tick_suppressed)
# W4-E step E2 (section 15.12.6): groups init and follow; each of their planted defects FAIL in its own group
NCO_E2_GROUPS=(init:init_uses_h,init_saturates,init_no_clamp,init_clamp_first,init_keeps_tickp,init_keeps_tick,follow_without_rtl
  follow:follow_beats_anchor,rephase_beats_follow,follow_while_halted,follow_suppresses_tick,follow_no_lo_clamp,follow_no_hi_clamp,follow_hi_p,follow_err_sign,follow_unsigned_err,follow_on_acc,follow_ignores_en,follow_ignores_mode,follow_needs_err)
step_nco() {
  local m g gv v vs rc
  for m in suppress frozen; do
    for g in schedule phase tickp rephase random init follow; do unit_one test_nco "$g" "$m" PASS; done
  done
  for gv in "${NCO_E2_GROUPS[@]}"; do
    g=${gv%%:*}
    vs=${gv#*:}
    for v in ${vs//,/ }; do unit_one test_nco "$g" suppress "$v" FAIL; done
  done
  for m in suppress frozen; do unit_one test_nco follow "$m" other_mode FAIL; done
  for gv in "${NCO_GROUPS[@]}"; do
    g=${gv%%:*}
    vs=${gv#*:}
    for v in ${vs//,/ }; do
      unit_one test_nco "$g" suppress "$v" FAIL
      unit_one test_nco random suppress "$v" FAIL
    done
  done
  for m in suppress frozen; do
    unit_one test_nco rephase "$m" other_mode FAIL
    unit_one test_nco random "$m" other_mode FAIL
  done
  ./_build/default/test/rtl/test_nco.exe > "$OUT/nco-usage.txt" 2>&1
  want_rc "test_nco.exe without arguments is a usage error" $? 2
  ./_build/default/test/rtl/test_nco.exe nowhere suppress >> "$OUT/nco-usage.txt" 2>&1
  rc=$?
  want_rc "test_nco.exe with an unknown group is a usage error" $rc 2
  ./_build/default/test/rtl/test_nco.exe phase sometimes >> "$OUT/nco-usage.txt" 2>&1
  rc=$?
  want_rc "test_nco.exe with an unknown MODE is a usage error" $rc 2
  ./_build/default/test/rtl/test_nco.exe phase suppress no_such_defect >> "$OUT/nco-usage.txt" 2>&1
  rc=$?
  want_rc "test_nco.exe with an unknown planted defect is a usage error" $rc 2
}


# W4-F step F1 (hw/README.md section 18.8): the bit engine alone (groups tx .. random against the transcription of
# section 18.5) and through the G2 boundary (chip). Every group good (PASS); every planted defect FAIL in its own group
# and in random (extra_reg in b1 only; rxbit_not_routed is the boundary's, in chip); usage errors rc 2.
# Step F2 (section 18.10.9): the packet-mode groups ptx abort mon prx close mask (each planted defect FAIL in its group
# and in random), pkthw (pkt_regs_everywhere FAIL in pkthw only), chip with pidreg_not_routed FAIL.
# V2 fix round (2026-11-22, section 18.8): idle_from_txhold (the idle slot drives TXHOLD.value) FAIL in tx and random.
ENGINE_GROUPS=(tx:nrzi_inverted,f_not_kept,pair_vp_a_wins,idle_from_txhold
  stuff:stuff_off_by_one
  crc:crc_no_mask,xorout_every_slot,crc_ok_on_shift,crc_start_consumes
  req:outcrc_in_crc_phase,req_same_tick,be_reset_rx_from_latch,crc_init_ok_pkt
  rx:rx_no_nrzi_update
  clkrec:rephase_while_tx,last_jk_se0
  owned:owned_data_slot
  b1:b1_off_tick
  ptx:pcrc_not_inverted,eop_writes_nrzi,no_stuff_before_eop,idle_keeps_txhold
  abort:abort_delivered,abort_keeps_end_p
  mon:se0_qual_late,eopq_kept_invalid,monitor_runs_halted
  prx:sync_two_zeros,pid_msb_first,token_12_bits,no_holdback,stf_stk_new
  close:verdict_crc_now,dribble_kept,status_byte_even
  mask:mask_no_s0,pclk_needs_clkrec_en,start_keeps_rx)
step_engine() {
  local g gv v vs rc exe=./_build/default/test/rtl/test_engine.exe
  for g in tx stuff crc req rx clkrec owned b1 ptx abort mon prx close mask pkthw random chip; do
    unit_one test_engine "$g" PASS
  done
  for gv in "${ENGINE_GROUPS[@]}"; do
    g=${gv%%:*}
    vs=${gv#*:}
    for v in ${vs//,/ }; do
      unit_one test_engine "$g" "$v" FAIL
      unit_one test_engine random "$v" FAIL
    done
  done
  unit_one test_engine b1 extra_reg FAIL
  unit_one test_engine chip rxbit_not_routed FAIL
  unit_one test_engine pkthw pkt_regs_everywhere FAIL
  unit_one test_engine chip pidreg_not_routed FAIL
  $exe > "$OUT/engine-usage.txt" 2>&1
  want_rc "test_engine.exe without arguments is a usage error" $? 2
  $exe nowhere >> "$OUT/engine-usage.txt" 2>&1
  rc=$?
  want_rc "test_engine.exe with an unknown group is a usage error" $rc 2
  $exe tx no_such_defect >> "$OUT/engine-usage.txt" 2>&1
  rc=$?
  want_rc "test_engine.exe with an unknown planted defect is a usage error" $rc 2
  $exe chip nrzi_inverted >> "$OUT/engine-usage.txt" 2>&1
  rc=$?
  want_rc "test_engine.exe chip with an engine defect is a usage error" $rc 2
  # W7-R1 (hw/README.md section 24): generic CRC_OK at a tick that applies CRC_INIT, also in a CRC slot (isa §6.9.2
  # L5088, rows 159 and 346), literal expectations from the isa text
  unit_one test_crc_ok PASS
  unit_one test_crc_ok crc_ok_after_slot FAIL
}

# W4-G step G1 (hw/README.md section 16.7): the chip-boundary blocks (crossbar, chip configuration table and judge, cycle
# counter, host EVT pair) and the G1 chip. Every group good (PASS); every planted defect FAIL in its own group; usage
# errors rc 2.
BOUNDARY_GROUPS=(pads:uo_od_passes,uio_no_mode_gate,uio15_trig
  readback:sd_ignores_od,readback_one,vis_prev_of_m
  vis:insel_13_wraps,vis_prev_current
  listen:listen_low_active,listen_gates_instr
  chipcfg:listen_en_reset0,uio_b_to_a
  judge:od_rule_new_only,uo_od_ignored,uo_c_checks_high,insel_15_only,chip_addr_6_ok
  cycle:async_only,wrap_31
  evt:pair_swapped,ignores_accepted)
step_boundary() {
  local g gv v vs rc exe=./_build/default/test/rtl/test_boundary.exe
  for g in pads readback vis listen chipcfg judge cycle evt chip reset; do unit_one test_boundary "$g" PASS; done
  for gv in "${BOUNDARY_GROUPS[@]}"; do
    g=${gv%%:*}
    vs=${gv#*:}
    for v in ${vs//,/ }; do unit_one test_boundary "$g" "$v" FAIL; done
  done
  "$exe" > "$OUT/boundary-usage.txt" 2>&1
  want_rc "test_boundary.exe without arguments is a usage error" $? 2
  "$exe" nowhere >> "$OUT/boundary-usage.txt" 2>&1
  rc=$?
  want_rc "test_boundary.exe with an unknown group is a usage error" $rc 2
  "$exe" pads wrap_31 >> "$OUT/boundary-usage.txt" 2>&1
  rc=$?
  want_rc "test_boundary.exe pads with a defect of another module is a usage error" $rc 2
  "$exe" chip uo_od_passes >> "$OUT/boundary-usage.txt" 2>&1
  rc=$?
  want_rc "test_boundary.exe chip with a planted defect is a usage error" $rc 2
}

# W4-G step G2 (hw/README.md section 16.13): the OP decode, the scrub and program port, the divergence latch, the
# boundary through its input ports, the chip (M former, leg, names) and the reset-release test. Every group good
# (PASS); every planted defect FAIL in its group; usage errors rc 2.
BOUNDARY2_GROUPS=(opdec:scrub_not_gated,mode_any_state,start_no_reject,pc_wr_running,wprog_running,push_full_ok,pop_empty_ok,ctrl_data_ignored,type7_ok,core3_ok,wreg_idx5_ok,rej_not_sticky,err_clr_ignored,cfg_high_ok,wevt_addr_ignored,stop_rejected_halted
  scrub:holds_255,starts_at_1,ren_on_write,men_in_reset,din_in_scrub
  latch:high_core_first,instr_before_pins,clear_drops_event,counter_wraps,trig_tp0_only,overwrite,clear_clears_tp,latched_any,reset_keeps_pins,cycle_plus_1,count_one
  bound:prog_addr_swapped,mode_val_inverted,rmap_ill_bit3,attn_not_routed,latch_raw_trap)
step_boundary2() {
  local g gv v vs rc exe=./_build/default/test/rtl/test_boundary_g2.exe
  for g in opdec scrub latch bound chip2 reset2; do unit_one test_boundary_g2 "$g" PASS; done
  for gv in "${BOUNDARY2_GROUPS[@]}"; do
    g=${gv%%:*}
    vs=${gv#*:}
    for v in ${vs//,/ }; do unit_one test_boundary_g2 "$g" "$v" FAIL; done
  done
  "$exe" > "$OUT/boundary2-usage.txt" 2>&1
  want_rc "test_boundary_g2.exe without arguments is a usage error" $? 2
  "$exe" nowhere >> "$OUT/boundary2-usage.txt" 2>&1
  rc=$?
  want_rc "test_boundary_g2.exe with an unknown group is a usage error" $rc 2
  "$exe" opdec holds_255 >> "$OUT/boundary2-usage.txt" 2>&1
  rc=$?
  want_rc "test_boundary_g2.exe opdec with a defect of another module is a usage error" $rc 2
  "$exe" chip2 overwrite >> "$OUT/boundary2-usage.txt" 2>&1
  rc=$?
  want_rc "test_boundary_g2.exe chip2 with a planted defect is a usage error" $rc 2
  # 2026-11-22 (hw/README.md 19.1, ruling 41): the core-variant passthrough of Boundary.circuit and Chip.circuit
  unit_one test_boundary_g2 corevar PASS
  unit_one test_boundary_g2 corevar jk_swapped FAIL
  unit_one test_boundary_g2 corevar_chip PASS
  "$exe" corevar alu_sub_swapped >> "$OUT/boundary2-usage.txt" 2>&1
  rc=$?
  want_rc "test_boundary_g2.exe corevar with a variant other than jk_swapped is a usage error" $rc 2
}

# W4-H (hw/README.md section 17.12; groups rdbce, chiprdb: W7-R2, section 25): host_if against the per-cycle reference of test_host_if.ml and the W4-H chip
# through its pads. Every group good (PASS); every planted defect of Host_if.Variant FAIL in its group; usage errors
# rc 2.
HOSTIF_GROUPS=(cmds:ack_not_inverted,op_registered,no_halted_check,refbit_on_illegal,rdboot_no_past
  xfer:pop_at_3,pop_at_5,snapshot_at_byte1,xfer_wrap
  regs:cfg0_early,crc_swapped,read_torn,read_clears,hifclr_crc_ignored
  frame:busy_at_byte0,bitc_not_cleared,miso_two_regs,mark_no_recheck,err_no_hiferr,mark_ref_00
  o7:o7_no_reset
  rdbce:rdboot_no_chain_empty)
step_hostif() {
  local g gv v vs rc exe=./_build/default/test/rtl/test_host_if.exe
  for g in cmds xfer regs frame o7 random chip3 rdbce chiprdb; do unit_one test_host_if "$g" PASS; done
  for gv in "${HOSTIF_GROUPS[@]}"; do
    g=${gv%%:*}
    vs=${gv#*:}
    for v in ${vs//,/ }; do unit_one test_host_if "$g" "$v" FAIL; done
  done
  "$exe" > "$OUT/hostif-usage.txt" 2>&1
  want_rc "test_host_if.exe without arguments is a usage error" $? 2
  "$exe" nowhere >> "$OUT/hostif-usage.txt" 2>&1
  rc=$?
  want_rc "test_host_if.exe with an unknown group is a usage error" $rc 2
  "$exe" cmds no_such_defect >> "$OUT/hostif-usage.txt" 2>&1
  rc=$?
  want_rc "test_host_if.exe with an unknown defect is a usage error" $rc 2
  "$exe" chip3 o7_no_reset >> "$OUT/hostif-usage.txt" 2>&1
  rc=$?
  want_rc "test_host_if.exe chip3 with a planted defect is a usage error" $rc 2
}

# W6-T1 (hw/README.md section 23.7): the retimed host_if against Host_if.Variant.Comb_ref (the OP bus and the strobes
# in their own cycle). (a) test_retime.exe compares every output in every cycle: every group good PASS, every planted
# variant of HOSTIFRT_PLANTED FAIL, usage errors rc 2; (b) run_equiv.sh: equiv_induct and the SBY BMC miter, good
# PASS, every planted variant FAIL (EQUIV SUMMARY wrong=0).
HOSTIFRT_PLANTED=(op_registered op_early)
step_hostifrt() {
  local g v rc exe=./_build/default/test/rtl/hostif_retime/test_retime.exe
  for g in directed random; do
    unit_one hostif_retime/test_retime "$g" PASS
    for v in "${HOSTIFRT_PLANTED[@]}"; do unit_one hostif_retime/test_retime "$g" "$v" FAIL; done
  done
  "$exe" > "$OUT/hostifrt-usage.txt" 2>&1
  want_rc "test_retime.exe without arguments is a usage error" $? 2
  "$exe" nowhere >> "$OUT/hostifrt-usage.txt" 2>&1
  rc=$?
  want_rc "test_retime.exe with an unknown group is a usage error" $rc 2
  "$exe" directed no_halted_check >> "$OUT/hostifrt-usage.txt" 2>&1
  rc=$?
  want_rc "test_retime.exe with a variant other than op_registered/op_early is a usage error" $rc 2
  bash test/rtl/hostif_retime/run_equiv.sh out/hostifrt "${HOSTIFRT_PLANTED[@]}" > "$OUT/hostifrt-equiv.txt" 2>&1
  rc=$?
  sed 's/^/      /' "$OUT/hostifrt-equiv.txt"
  if [ $rc -eq 0 ] && grep -q '^EQUIV SUMMARY ok=[1-9][0-9]* wrong=0$' "$OUT/hostifrt-equiv.txt"; then
    good "hostif retime formal (equiv_induct + BMC): $(tail -n 1 "$OUT/hostifrt-equiv.txt")"
  else bad "hostif retime formal rc=$rc: $(tail -n 1 "$OUT/hostifrt-equiv.txt")"; fi
}

# W6-A1 (hw/README.md section 20.8): the recorder core alone. Every group of test_recorder.exe PASS, every planted
# defect FAIL in its group, usage errors rc 2; gen_recorder.exe writes the macro view out/recorder/protoemu_recorder.v,
# which must pass the product lint with top protoemu_recorder and the 512x16 port view (a planted unused wire must
# make it FAIL with UNUSEDSIGNAL), and whose every always block must have the asynchronous reset on rst_sync_n (R+C,
# isa §2.17; a planted block without it must be found).
RECORDER_GROUPS=(records:short_at_2048,pair_new canon:pair_always interval:host_ivl bundle:cp_first
  sched:window_b3,p_immediate misr:snapshot_mc,fold_no_19,boot_misr_kept states:state_at_drain
  close:close_counts_pop,recclose_offers accept:accept_no_h overflow:reserve_6 chain:chain_empty_no_nwv
  port:write_first,ren_on_write boot:boot_addr_kept reset:hist_not_cleared)
# lint.sh on FILE + the 512x16 port view, top protoemu_recorder (PASS / FAIL as lint_case)
rec_lint() { # name want(PASS|FAIL) rule("" for PASS) file
  local name=$1 want=$2 rule=$3 f=$4 log rc res
  log="$OUT/lint-$name.txt"
  bash "$LINT" --top-module protoemu_recorder "$f" "${MACRO_VIEWS[1]}" > "$log" 2>&1
  rc=$?
  res=$(tail -n 1 "$log")
  if [ "$want" = PASS ] && [ $rc -eq 0 ] && [[ $res == "LINT RESULT PASS (2 sources, "* ]]; then
    good "lint $name: $res: $f"
  elif [ "$want" = FAIL ] && [ $rc -eq 1 ] && [[ $res == "LINT RESULT FAIL ("* ]] && grep -q "^%Warning-$rule: " "$log"; then
    good "lint $name (planted): red as required: $(grep -m1 "^%Warning-$rule: " "$log" | sed 's|/work/[^ ]*/src/||' | cut -c1-200); $res"
  else
    bad "lint $name: rc=$rc '$res' (required $want${rule:+ with %Warning-$rule}): $(grep -m3 -E '^%(Warning|Error)|^lint: ' "$log" | sed 's|/work/[^ ]*/src/||' | tr '\n' ';' | cut -c1-300)"
  fi
}
# R+C text check: "" when every always block of FILE is "always @(posedge C or negedge N)" with one N that is
# rst_sync_n or a wire assigned from it, and there is at least one; otherwise the problem
rec_rc_problem() { # file
  local f=$1 n k names
  n=$(grep -c 'always @(posedge' "$f")
  k=$(grep -cE 'always @\(posedge [^ ]+ or negedge [^ )]+\)' "$f")
  names=$(sed -nE 's/.*always @\(posedge [^ ]+ or negedge ([^ )]+)\).*/\1/p' "$f" | sort -u | tr '\n' ' ')
  if [ "$n" -eq 0 ]; then echo "no always block"; return; fi
  if [ "$n" != "$k" ]; then echo "$((n - k)) of $n always blocks without an asynchronous reset"; return; fi
  if [ "$(echo $names | wc -w)" != 1 ]; then echo "asynchronous resets on several nets: $names"; return; fi
  set -- $names
  if [ "$1" != rst_sync_n ] && ! grep -qE "^[[:space:]]*assign $1 = rst_sync_n;" "$f"; then echo "the reset net $1 is not rst_sync_n"; return; fi
}
step_recorder() {
  local g gv v vs rc p f=out/recorder/protoemu_recorder.v exe=./_build/default/test/rtl/recorder/test_recorder.exe
  for g in records canon bundle interval sched misr states close overflow accept chain port boot reset random; do
    unit_one recorder/test_recorder "$g" PASS
  done
  for gv in "${RECORDER_GROUPS[@]}"; do
    g=${gv%%:*}
    vs=${gv#*:}
    for v in ${vs//,/ }; do unit_one recorder/test_recorder "$g" "$v" FAIL; done
  done
  "$exe" > "$OUT/recorder-usage.txt" 2>&1
  want_rc "test_recorder.exe without arguments is a usage error" $? 2
  "$exe" nowhere >> "$OUT/recorder-usage.txt" 2>&1
  rc=$?
  want_rc "test_recorder.exe with an unknown group is a usage error" $rc 2
  "$exe" records no_such_defect >> "$OUT/recorder-usage.txt" 2>&1
  rc=$?
  want_rc "test_recorder.exe with an unknown defect is a usage error" $rc 2
  rm -rf out/recorder
  ./_build/default/test/rtl/recorder/gen_recorder.exe out/recorder > "$OUT/recorder-gen.txt" 2>&1
  want_rc "gen_recorder.exe out/recorder" $? 0
  [ -f "$f" ] || { bad "recorder: $f not written"; return; }
  rec_lint recorder PASS "" "$f"
  if plant_after "$f" '^[[:space:]]*output take;' '    wire lint_planted;' out/recorder/neg_unused/protoemu_recorder.v; then
    rec_lint recorder_neg_unused FAIL UNUSEDSIGNAL out/recorder/neg_unused/protoemu_recorder.v
  fi
  p=$(rec_rc_problem "$f")
  if [ -z "$p" ]; then good "recorder R+C: all $(grep -c 'always @(posedge' "$f") always blocks of $f have the asynchronous reset on rst_sync_n"
  else bad "recorder R+C: $p"; fi
  if plant_sed "$f" '0,/ or negedge [^ )]+\)/s// )/' out/recorder/neg_rc/protoemu_recorder.v; then
    p=$(rec_rc_problem out/recorder/neg_rc/protoemu_recorder.v)
    if [ -n "$p" ]; then good "recorder R+C check (planted block without reset): red as required: $p"
    else bad "recorder R+C check accepted a planted block without the asynchronous reset"; fi
  fi
}

# W6-B1 (hw/README-shadow.md): test/rtl/shadow/run.sh without its build step (step build has built ./test/rtl); every
# OK or WRONG line of it counts here, and its own SUMMARY line must agree with them
step_shadow() {
  local log="$OUT/shadow-run.txt" rc n_ok n_bad last
  OUT="$OUT" bash test/rtl/shadow/run.sh groups planted usage gen lgroups lplanted lusage lfsm > "$log" 2>&1
  rc=$?
  grep -E '^\[[0-9:]+\] (OK|WRONG) ' "$log"
  n_ok=$(grep -cE '^\[[0-9:]+\] OK ' "$log")
  n_bad=$(grep -cE '^\[[0-9:]+\] WRONG ' "$log")
  ok=$((ok + n_ok))
  wrong=$((wrong + n_bad))
  last=$(tail -n 1 "$log")
  [ "$last" = "SUMMARY ok=$n_ok wrong=$n_bad" ] || bad "shadow: run.sh summary '$last' does not match its $n_ok OK and $n_bad WRONG lines"
  if [ $rc -ne 0 ] && [ "$n_bad" -eq 0 ]; then bad "shadow: run.sh rc=$rc without a WRONG line"; fi
}

GEN=./_build/default/hw/gen/gen.exe
step_gen() {
  rm -rf out/product out/product2 out/test
  { $GEN product out/product && $GEN product out/product2 && $GEN test out/test; } > "$OUT/gen.txt" 2>&1
  want_rc "gen.exe product (twice) and gen.exe test" $? 0
  if diff -r out/product out/product2 >> "$OUT/gen.txt" 2>&1; then
    good "two product generations byte-identical: $(cd out/product && sha256sum ./*.v | tr -s ' ' | tr '\n' ';')"
  else
    bad "two product generations differ"
  fi
  (cd out/test && find . -name '*.v' | LC_ALL=C sort | xargs sha256sum) >> "$OUT/gen.txt"
  "$GEN" > "$OUT/gen-usage.txt" 2>&1
  want_rc "gen.exe without arguments is a usage error" $? 2
}

# V0 (hw/README.md section 5) and its negative controls, each in a copy of the tree
v0_case() { # name want(PASS|FAIL) setup-command (run inside the copy)
  local name=$1 want=$2 setup=$3 d rc
  d=$(mktemp -d)
  cp dune-project "$d/" && cp -R hw "$d/hw" && mkdir -p "$d/tt" && cp -R tt/src "$d/tt/src"
  (cd "$d" && eval "$setup") >> "$OUT/v0-$name.txt" 2>&1
  bash test/rtl/v0/v0.sh "$d" >> "$OUT/v0-$name.txt" 2>&1
  rc=$?
  if [ "$want" = PASS ] && [ $rc -eq 0 ] && grep -q '^V0 PASS' "$OUT/v0-$name.txt"; then
    good "V0 $name: $(grep '^V0 PASS' "$OUT/v0-$name.txt"); $(grep '^V0 sha256' "$OUT/v0-$name.txt" | tr '\n' ';')"
  elif [ "$want" = FAIL ] && [ $rc -eq 1 ] && grep -q '^V0 FAIL' "$OUT/v0-$name.txt"; then
    good "V0 negative control $name: red as required: $(grep -m1 '^V0 FAIL' "$OUT/v0-$name.txt" | cut -c1-200)"
  else
    bad "V0 $name: rc=$rc (required $want): $(grep -m1 '^V0 ' "$OUT/v0-$name.txt" | cut -c1-200)"
  fi
  rm -rf "$d"
}
step_v0() {
  : > "$OUT/v0-committed.txt"
  bash test/rtl/v0/v0.sh . > "$OUT/v0-committed.txt" 2>&1
  local rc=$?
  if [ $rc -eq 0 ] && grep -q '^V0 PASS' "$OUT/v0-committed.txt"; then
    good "V0 on the staged tree: $(grep '^V0 PASS' "$OUT/v0-committed.txt"); $(grep '^V0 sha256' "$OUT/v0-committed.txt" | tr '\n' ';')"
  else
    bad "V0 on the staged tree: rc=$rc: $(grep '^V0 ' "$OUT/v0-committed.txt" | tr '\n' ';' | cut -c1-300)"
  fi
  v0_case byte_changed FAIL 'printf "\n" >> tt/src/protoemu_chip.v'
  v0_case param_changed FAIL "sed -i 's/rec_depth_log2 = 9/rec_depth_log2 = 8/' hw/rtl/params.ml && grep -q 'rec_depth_log2 = 8' hw/rtl/params.ml"
  v0_case committed_missing FAIL 'rm tt/src/protoemu_chip.v'
  v0_case stale_extra FAIL 'cp tt/src/protoemu_chip.v tt/src/protoemu_stale.v'
  v0_case build_broken FAIL 'echo "let broken = (" >> hw/rtl/params.ml'
  bash test/rtl/v0/v0.sh > "$OUT/v0-usage.txt" 2>&1
  want_rc "v0.sh without arguments is a usage error" $? 2
}

step_wrapper() {
  python3 test/rtl/wrapper/tests/test_check_wrapper.py > "$OUT/wrapper-unit.txt" 2>&1
  local rc=$?
  if [ $rc -eq 0 ]; then good "wrapper checker unit tests: $(grep -E '^Ran ' "$OUT/wrapper-unit.txt") $(tail -n 1 "$OUT/wrapper-unit.txt")"
  else bad "wrapper checker unit tests rc=$rc: $(tail -n 1 "$OUT/wrapper-unit.txt"); $(grep -m2 -E '^(FAIL|ERROR):' "$OUT/wrapper-unit.txt" | tr '\n' ';')"; fi
  python3 test/rtl/wrapper/tests/mutate_check_wrapper.py > "$OUT/wrapper-mutate.txt" 2>&1
  rc=$?
  if [ $rc -eq 0 ]; then good "wrapper checker mutation: $(tail -n 1 "$OUT/wrapper-mutate.txt")"
  else bad "wrapper checker mutation rc=$rc: $(tail -n 1 "$OUT/wrapper-mutate.txt")"; fi
  python3 test/rtl/wrapper/check_wrapper.py tt/src/tt_um_hgdfub_protoemu.v > "$OUT/wrapper-real.txt" 2>&1
  rc=$?
  want_rc "check_wrapper on tt/src/tt_um_hgdfub_protoemu.v + tt/src/protoemu_chip.v: $(head -n 1 "$OUT/wrapper-real.txt")" $rc 0
}

step_m1diff() {
  bash test/rtl/m1/run_m1_diff.sh out/test test/models out/m1diff > "$OUT/m1diff.txt" 2>&1
  local rc=$?
  sed 's/^/      /' "$OUT/m1diff.txt"
  if [ $rc -eq 0 ] && grep -q '^M1DIFF SUMMARY ok=[1-9][0-9]* wrong=0$' "$OUT/m1diff.txt"; then good "M1 (a) differential simulation: $(tail -n 1 "$OUT/m1diff.txt")"
  else bad "M1 (a) differential simulation rc=$rc: $(tail -n 1 "$OUT/m1diff.txt")"; fi
  # harness self-test: requiring PASS of a planted stand-in must make the harness exit 1
  M1_SELFTEST=1 M1_N=20000 bash test/rtl/m1/run_m1_diff.sh out/test test/models out/m1diff-selftest > "$OUT/m1diff-selftest.txt" 2>&1
  rc=$?
  if [ $rc -eq 1 ] && grep -q '^WRONG m1diff prog_ren_no_hold' "$OUT/m1diff-selftest.txt"; then
    good "M1 (a) harness self-test: exits 1 when a planted stand-in is required to pass ($(tail -n 1 "$OUT/m1diff-selftest.txt"))"
  else bad "M1 (a) harness self-test rc=$rc: $(tail -n 1 "$OUT/m1diff-selftest.txt")"; fi
}

step_formal() {
  python3 test/rtl/m1/run_m1_formal.py out/test test/models out/sby > "$OUT/formal.txt" 2>&1
  local rc=$?
  sed 's/^/      /' "$OUT/formal.txt"
  if [ $rc -eq 0 ] && grep -q '^FORMAL SUMMARY ok=[1-9][0-9]* wrong=0$' "$OUT/formal.txt"; then good "M1 (b) BMC miter: $(tail -n 1 "$OUT/formal.txt")"
  else bad "M1 (b) BMC miter rc=$rc: $(tail -n 1 "$OUT/formal.txt")"; fi
  (cd out/sby && tar -czf "$ROOT/$OUT/formal-jobs.tgz" --exclude='*.smt2' --exclude='*.il' --exclude='model' \
    ./*.sby ./*-stdout.txt ./*/logfile.txt ./*/status ./*/engine_*/*.vcd 2>/dev/null || true)
}

# generated chip: macro spies (instances, ties, skeleton outputs) and the IHP models
chip_case() { # name core.v views(spy|models) want(PASS|FAIL|STOP)
  local name=$1 core=$2 views=$3 want=$4 log vvp rc srcs
  log="$OUT/chip-$name.txt" vvp=out/chip/$name.vvp
  mkdir -p out/chip
  if [ "$views" = spy ]; then srcs=test/rtl/netlist/spy_macros.v
  else srcs="test/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v test/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v test/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v"; fi
  # shellcheck disable=SC2086
  if ! iverilog -g2005 -DFUNCTIONAL -o "$vvp" test/rtl/netlist/tb_chip.v tt/src/tt_um_hgdfub_protoemu.v "$core" $srcs > "$log" 2>&1; then
    bad "chip $name: compile failed: $(grep -m1 -i error "$log" | cut -c1-200)"; return
  fi
  vvp -N "$vvp" > "$log.run" 2>&1
  rc=$?
  grep -v '^SPYE ' "$log.run" >> "$log" # the per-edge rows stay in chip-<name>.spylog (spies) only
  if [ "$views" = spy ]; then
    python3 test/rtl/netlist/check_chip.py --core-v "$core" --spy-log "$log.run" > "$log.check" 2>&1
    local crc=$?
    cp "$log.run" "$OUT/chip-$name.spylog"
    cat "$log.check" >> "$log"
    if [ "$want" = PASS ] && [ $rc -eq 0 ] && [ $crc -eq 0 ]; then good "chip $name (spies): $(tail -n 1 "$log.check")"
    elif [ "$want" = FAIL ] && [ $crc -eq 1 ]; then good "chip $name (spies, planted): red as required: $(head -n 1 "$log.check" | cut -c1-240)"
    else bad "chip $name (spies): vvp rc=$rc check rc=$crc (required $want): $(head -n 1 "$log.check" | cut -c1-240)"; fi
  else
    if [ "$want" = PASS ] && [ $rc -eq 0 ] && grep -q '^CHIPTB PASS$' "$log.run"; then good "chip $name (IHP models): $(grep '^CHIPTB checks' "$log.run")"
    elif [ "$want" = STOP ] && [ $rc -ne 0 ] && grep -qE "A_DLY must (be tied to|remain) 1'b1" "$log.run" && ! grep -q '^CHIPTB PASS' "$log.run"; then
      good "chip $name (IHP models, planted): red as required (rc=$rc): $(grep -m1 -E "A_DLY must (be tied to|remain) 1'b1" "$log.run" | sed 's/^ *//')"
    else bad "chip $name (IHP models): vvp rc=$rc (required $want): $(grep -E '^CHIPTB (PASS|FAIL|BAD)' "$log.run" | head -n 2 | tr '\n' ';')"; fi
  fi
  rm -f "$log.run" "$log.check"
}
step_chip() {
  mkdir -p out/chip
  sed -E 's/^([[:space:]]+)prog_sram_1$/\1prog_sram_x/' tt/src/protoemu_chip.v > out/chip/protoemu_chip_renamed.v
  if cmp -s out/chip/protoemu_chip_renamed.v tt/src/protoemu_chip.v; then
    bad "chip: the instance-renaming edit did not apply (no line consisting of prog_sram_1)"
  fi
  chip_case committed tt/src/protoemu_chip.v spy PASS
  chip_cover committed "$OUT/chip-committed.spylog" ok
  chip_case neg_bm0 out/test/neg/protoemu_chip_bm0.v spy FAIL
  chip_case neg_dly0 out/test/neg/protoemu_chip_dly0.v spy FAIL
  chip_case neg_rec256 out/test/neg/protoemu_chip_rec256.v spy FAIL
  chip_case neg_renamed out/chip/protoemu_chip_renamed.v spy FAIL
  chip_case committed_models tt/src/protoemu_chip.v models PASS
  chip_case neg_dly0_models out/test/neg/protoemu_chip_dly0.v models STOP
  # W4-E step E2 (section 15.12.5): the measure-only FOLLOW_RTL 1 build of gen.exe test
  chip_case follow1 out/test/measure/protoemu_chip_follow1.v spy PASS
  chip_cover follow1 "$OUT/chip-follow1.spylog" ok
  chip_case follow1_models out/test/measure/protoemu_chip_follow1.v models PASS
  python3 test/rtl/netlist/check_chip.py > "$OUT/chip-usage.txt" 2>&1
  want_rc "check_chip.py without arguments is a usage error" $? 2
  # W4-G step G2 (hw/README.md 16.13): the port-row checks of check_chip.py on planted copies of the committed run's spy
  # log, each required red
  local base=$OUT/chip-committed.spylog
  if [ -s "$base" ]; then
    spylog_case neg_log_skip "$base" '0,/^(SPYE path=tb_chip\.dut\.core\.prog_sram_0 .*ADDR=)05( )/s//\106\2/'
    spylog_case neg_log_ren_reset "$base" '0,/^(SPYE path=tb_chip\.dut\.core\.prog_sram_1 .*REN=)0/s//\11/'
    # macro 1 differs from macro 0 in its last row only (IDLE -> RESET: a legal 3.3.3 row on its own)
    local last1
    last1=$(grep -n '^SPYE path=tb_chip\.dut\.core\.prog_sram_1 .*MEN=1 WEN=0 REN=0' "$base" | tail -n 1 | cut -d: -f1)
    if [ -n "$last1" ]; then spylog_case neg_log_differ "$base" "${last1}s/MEN=1 WEN=0 REN=0/MEN=0 WEN=0 REN=0/"
    else bad "chip neg_log_differ: no IDLE row of prog_sram_1 in the committed spy log"; fi
    spylog_case neg_log_count "$base" '0,/^SPYE path=tb_chip\.dut\.core\.prog_sram_2 /{/^SPYE path=tb_chip\.dut\.core\.prog_sram_2 /d}'
    spylog_case neg_log_rec "$base" '0,/^(SPYE path=tb_chip\.dut\.core\.rec_sram .*MEN=)0/s//\11/'
    # 2026-11-22 (hw/README.md 19.3, ruling 45): macro 1's last IDLE row with another ADDR (identity includes ADDR in
    # every edge); the first reset row of every program macro with DIN = 0001 (DIN = 0 outside scrub and program
    # writes, 16.12; the same in all three, so only that rule can catch it)
    local lastidle1
    lastidle1=$(grep -n '^SPYE path=tb_chip\.dut\.core\.prog_sram_1 .*MEN=1 WEN=0 REN=0' "$base" | tail -n 1 | cut -d: -f1)
    if [ -n "$lastidle1" ]; then
      spylog_case neg_log_addr_differ "$base" "${lastidle1}{s/ADDR=00 /ADDR=01 /;t;s/ADDR=[0-9a-f]+ /ADDR=00 /}"
    else bad "chip neg_log_addr_differ: no IDLE row of prog_sram_1 in the committed spy log"; fi
    local n din_reset=
    for n in 0 1 2; do
      din_reset="${din_reset}0,/^(SPYE path=tb_chip\.dut\.core\.prog_sram_$n .*MEN=0 WEN=0 REN=0 ADDR=[0-9a-f]+ DIN=)0000/s//\10001/;"
    done
    spylog_case neg_log_din_reset "$base" "$din_reset"
    # the coverage assertion's own control: the committed log without each program macro's first, interrupted scrub
    # (reset rows, one full scrub, IDLE rows): check_chip.py must pass it, the coverage assertion must be red
    local one=$OUT/chip-cover_one_start.spylog rc
    awk '/^SPYE path=tb_chip\.dut\.core\.prog_sram_[012] / {
           p = $2; w = ($0 ~ / WEN=1 /); r = ($0 ~ / MEN=0 WEN=0 REN=0 /)
           if (w && !done[p]) { cut[p] = 1; next }
           if (cut[p] && r) done[p] = 1
         }
         { print }' "$base" > "$one"
    python3 test/rtl/netlist/check_chip.py --core-v tt/src/protoemu_chip.v --spy-log "$one" > "$OUT/chip-cover_one_start.check" 2>&1
    rc=$?
    if [ $rc -eq 0 ]; then
      good "chip cover_one_start (planted spy log, one reset phase): check_chip.py passes it: $(tail -n 1 "$OUT/chip-cover_one_start.check" | cut -c1-200)"
    else
      bad "chip cover_one_start (planted spy log, one reset phase): check rc=$rc (required 0): $(head -n 1 "$OUT/chip-cover_one_start.check" | cut -c1-240)"
    fi
    chip_cover cover_one_start "$one" red
  else
    bad "chip: no spy log of the committed chip for the planted-log controls"
  fi
}
# the coverage assertion of hw/README.md 19.3 (ruling 45; moved out of check_chip.py's per-edge verdict): on a real spy
# log of tb_chip.v every program macro shows at least two scrub starts (SPYE rows MEN=1 WEN=1 REN=0 ADDR=0; the second
# reset at cycle 80 restarts the scrub). check_chip.py validates the row sequence; this counts the starts.
cover_counts() { # spylog -> "n0 n1 n2" (scrub starts of prog_sram_0, _1, _2)
  awk '$1 == "SPYE" {
         f["path"] = f["MEN"] = f["WEN"] = f["REN"] = f["ADDR"] = ""
         for (i = 2; i <= NF; i++) { k = $i; sub(/=.*/, "", k); v = $i; sub(/^[^=]*=/, "", v); f[k] = v }
         if (f["MEN"] == "1" && f["WEN"] == "1" && f["REN"] == "0" && f["ADDR"] ~ /^0+$/) n[f["path"]]++
       }
       END { printf "%d %d %d", n["tb_chip.dut.core.prog_sram_0"], n["tb_chip.dut.core.prog_sram_1"], n["tb_chip.dut.core.prog_sram_2"] }' "$1"
}
chip_cover() { # name spylog want(ok|red)
  local name=$1 log=$2 want=$3 c x met=1
  if [ ! -s "$log" ]; then bad "chip $name coverage: no spy log $log"; return; fi
  c=$(cover_counts "$log")
  [ "$(echo "$c" | wc -w)" -eq 3 ] || met=0
  for x in $c; do [ "$x" -ge 2 ] || met=0; done
  if [ "$want" = ok ]; then
    if [ $met = 1 ]; then good "chip $name coverage: scrub starts per program macro $c (>= 2 each)"
    else bad "chip $name coverage: scrub starts per program macro $c (need >= 2 each)"; fi
  elif [ $met = 0 ]; then good "chip $name coverage (planted): red as required: scrub starts per program macro $c"
  else bad "chip $name coverage (planted): scrub starts per program macro $c, required < 2 on some macro"; fi
}
spylog_case() { # name base-log sed-expression: the planted log must make check_chip.py exit 1 with a CHIP FAIL line
  local name=$1 out=$OUT/chip-$1.spylog rc
  sed -E "$3" "$2" > "$out"
  if cmp -s "$2" "$out"; then bad "chip $name: the planted log edit did not apply"; return; fi
  python3 test/rtl/netlist/check_chip.py --core-v tt/src/protoemu_chip.v --spy-log "$out" > "$OUT/chip-$name.check" 2>&1
  rc=$?
  if [ $rc -eq 1 ] && grep -q '^CHIP FAIL' "$OUT/chip-$name.check"; then
    good "chip $name (planted spy log): red as required: $(grep -m1 '^CHIP FAIL' "$OUT/chip-$name.check" | cut -c1-240)"
  else
    bad "chip $name (planted spy log): check rc=$rc (required 1): $(head -n 1 "$OUT/chip-$name.check" | cut -c1-240)"
  fi
}

# W6-A2 (hw/README.md 22.8): the trace port, the mapping interlock and the recorder in the chip. Runs after step gen
# (out/test/neg/protoemu_chip_ren_on_write.v). test_trace.exe groups good and planted (22.7), usage errors; the T6′,
# R+C, R-c/T3 and F-SELF-a check of 22.5 on the committed chip and on planted copies; the rec_sram rule of 22.6 on
# the planted chip and on planted copies of this step's own spy log of the committed chip.
TRACE_GROUPS=(framing:frame_every_beat,lsb_first,high_lines,idle_in_last_beat,ready_after_idle change:w_live,k_live
  interlock:no_frame_check,all_four chain:ser_idle_tied stream:id_not_passed beat:start_off_grid beatchip:start_off_grid)
t6p_case() { # name kind [reg]: the planted copy of tt/src/protoemu_chip.v must make check_t6p.py exit 1 with T6P FAIL
  local name=$1 out=out/recport/t6p-$1.v log=$OUT/recport-t6p-$1.txt rc
  shift
  mkdir -p out/recport
  if ! python3 test/rtl/recorder/plant_t6p.py tt/src/protoemu_chip.v "$out" "$@" > "$log" 2>&1; then
    bad "recport T6P control $name: the planted edit did not apply: $(tail -n 1 "$log" | cut -c1-200)"; return
  fi
  python3 test/rtl/recorder/check_t6p.py "$out" >> "$log" 2>&1
  rc=$?
  if [ $rc -eq 1 ] && grep -q '^T6P FAIL' "$log"; then
    good "recport T6P control $name (planted): red as required: $(grep -m1 '^T6P FAIL' "$log" | cut -c1-220)"
  else
    bad "recport T6P control $name: check rc=$rc (required 1): $(tail -n 1 "$log" | cut -c1-220)"
  fi
}
step_recport() {
  local g gv v vs rc base exe=./_build/default/test/rtl/recorder/test_trace.exe log=$OUT/recport-t6p-committed.txt
  # beat, beatchip: W7-R3 (hw/README.md 26.1), the beat grid of tape L1268, L1281-1283
  for g in framing change interlock chain stream boot full beat beatchip; do unit_one recorder/test_trace "$g" PASS; done
  for gv in "${TRACE_GROUPS[@]}"; do
    g=${gv%%:*}
    vs=${gv#*:}
    for v in ${vs//,/ }; do unit_one recorder/test_trace "$g" "$v" FAIL; done
  done
  "$exe" > "$OUT/recport-usage.txt" 2>&1
  want_rc "test_trace.exe without arguments is a usage error" $? 2
  "$exe" nowhere >> "$OUT/recport-usage.txt" 2>&1
  want_rc "test_trace.exe with an unknown group is a usage error" $? 2
  "$exe" framing no_such_defect >> "$OUT/recport-usage.txt" 2>&1
  want_rc "test_trace.exe with an unknown defect is a usage error" $? 2
  "$exe" framing ser_idle_tied >> "$OUT/recport-usage.txt" 2>&1
  want_rc "test_trace.exe with a Recorder_port defect in a trace-only group is a usage error" $? 2
  python3 test/rtl/recorder/check_t6p.py tt/src/protoemu_chip.v > "$log" 2>&1
  rc=$?
  if [ $rc -eq 0 ] && grep -q '^T6P OK' "$log"; then good "recport T6P committed chip: $(grep -m1 '^T6P OK' "$log" | cut -c1-400)"
  else bad "recport T6P committed chip: rc=$rc: $(grep '^T6P' "$log" | head -n 4 | tr '\n' ';' | cut -c1-400)"; fi
  python3 test/rtl/recorder/check_t6p.py > "$OUT/recport-t6p-usage.txt" 2>&1
  want_rc "check_t6p.py without arguments is a usage error" $? 2
  t6p_case rename rename 'u_recorder$rec_nwv'
  t6p_case noasync noasync 'u_trace$trc_left'
  t6p_case noclear noclear 'u_recorder$rec_misr'
  t6p_case resetval resetval 'u_host_if$hif_rec_cfg1'
  t6p_case rc rc chip_sync2
  t6p_case move_trace move_trace
  chip_case neg_ren_on_write out/test/neg/protoemu_chip_ren_on_write.v spy FAIL
  chip_case recport_committed tt/src/protoemu_chip.v spy PASS
  base=$OUT/chip-recport_committed.spylog
  if [ -s "$base" ]; then
    spylog_case neg_rec_men0 "$base" '0,/^(SPYE path=tb_chip\.dut\.core\.rec_sram .*MEN=)1/s//\10/'
    spylog_case neg_rec_ren_write "$base" '0,/^(SPYE path=tb_chip\.dut\.core\.rec_sram .*WEN=1 REN=)0/s//\11/'
    spylog_case neg_rec_first_din "$base" '0,/^(SPYE path=tb_chip\.dut\.core\.rec_sram .*WEN=1 REN=0 ADDR=[0-9a-f]+ DIN=)e001/s//\1e002/'
  else
    bad "recport: no spy log of the committed chip for the rec_sram controls"
  fi
}

# W7-R3 (hw/README.md 26.2; owner rulings Q18/Q19): the pad-cone check of test/rtl/netlist/check_pad_cone.py on the
# committed chip (PASS: no *_sink / *_tie0 net and no x & 0 term in the combinational cones of uo_out, uio_out, uio_oe;
# the readback stages present) and on planted copies of it, each required red (PADCONE FAIL, rc 1)
padcone_case() { # name sed-expression
  local name=$1 out=out/padcone/$1.v log=$OUT/padcone-$1.txt rc
  mkdir -p out/padcone
  sed -E "$2" tt/src/protoemu_chip.v > "$out"
  if cmp -s tt/src/protoemu_chip.v "$out"; then bad "padcone $name: the planted edit did not apply"; return; fi
  timeout -k 10 600 python3 test/rtl/netlist/check_pad_cone.py "$out" > "$log" 2>&1
  rc=$?
  if [ $rc -eq 1 ] && grep -q '^PADCONE FAIL' "$log"; then
    good "padcone $name (planted): red as required: $(grep -m1 '^PADCONE FAIL' "$log" | cut -c1-220)"
  else
    bad "padcone $name (planted): rc=$rc (required 1): $(tail -n 1 "$log" | cut -c1-220)"
  fi
}
step_padcone() {
  local log=$OUT/padcone-committed.txt rc
  timeout -k 10 600 python3 test/rtl/netlist/check_pad_cone.py tt/src/protoemu_chip.v > "$log" 2>&1
  rc=$?
  if [ $rc -eq 0 ] && grep -q '^PADCONE PASS' "$log"; then good "padcone committed chip: $(tail -n 1 "$log" | cut -c1-300)"
  else bad "padcone committed chip: rc=$rc: $(grep '^PADCONE' "$log" | head -n 3 | tr '\n' ';' | cut -c1-300)"; fi
  # the skeleton tie of cd8edb4b back on uo_out (a *_tie0 net); a *_sink net on uio_out; an x & 0 term on uio_oe; an
  # x & 0 term deeper in the cone (on u_trace$trc_busy, which reaches TRACE/FRAME); readback stage rbv1 not a reg
  padcone_case tie_uo 's/^(    assign uo_out = )([^;]+);/\1\2 | {8{u_boundary$boundary_tie0}};/'
  padcone_case sink_uio 's/^(    assign uio_out = )([^;]+);/\1\2 | {8{u_boundary$w7r3_sink}};/'
  padcone_case zero_and_oe 's/^(    assign uio_oe = )([^;]+);/\1\2 | {8{chip_sync2[0] \& gnd}};/'
  padcone_case zero_and_deep 's/^(    assign u_trace\$trc_busy = )([^;]+);/\1(\2) | (gnd \& chip_sync2[1]);/'
  padcone_case no_rbv1 's/^(    )reg (\[7:0\] )?u_boundary\$chip_rbv1;/\1wire \2u_boundary$chip_rbv1;/'
  python3 test/rtl/netlist/check_pad_cone.py > "$OUT/padcone-usage.txt" 2>&1
  want_rc "check_pad_cone.py without arguments is a usage error" $? 2
}

# W4-H (hw/README.md section 17.12): tb_p7.v on the generated Verilog with the IHP models: the P7 asynchronous clause
# (clock stopped, rst_n low: every output 0 after 1 ns and 200 ns), ena (two instances, ena = 1 and random, identical
# outputs), the O7 walk and READ 0x38/0x39 against the design ID. Cases: the committed chip with EXPECT_ID =
# Design_id.value (hw/rtl/design_id.ml); gen.exe test's measure/protoemu_chip_id.v (ID 0xA5C31E69); negative controls,
# each P7TB FAIL with its own BAD line: the committed chip with every "negedge u_reset_sync$rs_sync" removed from its
# always lists (synchronous reset only), the wrapper with .rst_n(rst_n & ena), and the ID chip with a wrong expected ID.
P7_MODELS="test/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v test/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v test/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v"
p7_case() { # name core.v wrapper.v expect-id(8 hex) want(PASS|FAIL) [BAD-pattern for FAIL]
  local name=$1 core=$2 wrap=$3 id=$4 want=$5 pat=${6:-} log=$OUT/p7-$1.txt vvp=out/p7/$1.vvp rc
  mkdir -p out/p7
  # shellcheck disable=SC2086
  if ! iverilog -g2005 -DFUNCTIONAL "-DEXPECT_ID=32'h$id" -o "$vvp" test/rtl/netlist/tb_p7.v "$wrap" "$core" $P7_MODELS > "$log" 2>&1; then
    bad "p7ena $name: compile failed: $(grep -m1 -i error "$log" | cut -c1-200)"; return
  fi
  timeout -k 10 "${UNIT_TIMEOUT_S:-600}" vvp -N "$vvp" >> "$log" 2>&1
  rc=$?
  if [ "$want" = PASS ] && [ $rc -eq 0 ] && grep -q '^P7TB PASS$' "$log"; then
    good "p7ena $name: $(grep '^P7TB checks' "$log")"
  elif [ "$want" = FAIL ] && [ $rc -eq 0 ] && grep -q '^P7TB FAIL$' "$log" && grep -q "^P7TB BAD $pat" "$log"; then
    good "p7ena $name (planted): red as required: $(grep -m1 "^P7TB BAD $pat" "$log" | cut -c1-200)"
  else
    bad "p7ena $name: vvp rc=$rc (required $want${pat:+, BAD $pat}): $(grep -E '^P7TB (PASS|FAIL|BAD)' "$log" | head -n 3 | tr '\n' ';' | cut -c1-300)"
  fi
}
step_p7ena() {
  mkdir -p out/p7
  local id n
  id=$(sed -n 's/^let value = 0x\([0-9A-Fa-f]\{8\}\)$/\1/p' hw/rtl/design_id.ml)
  if [ -z "$id" ]; then bad "p7ena: no 'let value = 0x<8 hex>' line in hw/rtl/design_id.ml"; return; fi
  local wrap=tt/src/tt_um_hgdfub_protoemu.v
  p7_case committed tt/src/protoemu_chip.v "$wrap" "$id" PASS
  if [ -f out/test/measure/protoemu_chip_id.v ]; then
    p7_case test_id out/test/measure/protoemu_chip_id.v "$wrap" A5C31E69 PASS
    p7_case neg_wrong_id out/test/measure/protoemu_chip_id.v "$wrap" A5C31E68 FAIL 'O7 walk'
  else
    bad "p7ena: out/test/measure/protoemu_chip_id.v missing (run step gen first)"
  fi
  sed -E 's/always @\(posedge ([^ ]+) or negedge u_reset_sync\$rs_sync\)/always @(posedge \1)/' tt/src/protoemu_chip.v > out/p7/protoemu_chip_syncrst.v
  n=$(diff tt/src/protoemu_chip.v out/p7/protoemu_chip_syncrst.v | grep -c '^>')
  if [ "$n" -gt 0 ]; then
    p7_case neg_sync_reset out/p7/protoemu_chip_syncrst.v "$wrap" "$id" FAIL 'P7 async'
  else
    bad "p7ena neg_sync_reset: the edit removed no asynchronous reset"
  fi
  sed -E 's/\.rst_n *\(rst_n\)/.rst_n  (rst_n \& ena)/' "$wrap" > out/p7/wrapper_ena.v
  if cmp -s "$wrap" out/p7/wrapper_ena.v; then
    bad "p7ena neg_ena_reset: the wrapper edit did not apply"
  else
    p7_case neg_ena_reset tt/src/protoemu_chip.v out/p7/wrapper_ena.v "$id" FAIL 'ena: the instances differ'
  fi
}

# Product lint (hw/README.md section 9.1; W4 plan lint row; tightened by the W4-A fix 2026-11-19). Every Verilog
# file in tt/src (the hand-written wrapper and the generated core) goes through the lint policy
# tools/lockstep/lint.sh (verilator --lint-only -Wall, every warning is an error, the only exceptions are waivers
# with a written reason in tools/lockstep/lint-waivers.vlt; inline tool directives in any source are an ERROR),
# top tt_um_hgdfub_protoemu, with the macros' port-only views from test/rtl/lint/views (the product lint's copies
# of the probe views LibreLane reads, without their inline pragmas; check 7 keeps the module text identical).
# Then the same files with LibreLane's own Verilator.Lint flags (errors fail the flow). Check 1 counts every form of
# the top's declaration (test/rtl/lint/top_decls.py); check 2: no product file carries a tool metacomment; check 6:
# tt/src holds only the wrapper and protoemu_*.v (V0 makes the latter the generated set). Negative controls for
# every check, each required red, and one near miss required green.
TOP=tt_um_hgdfub_protoemu
LINT=tools/lockstep/lint.sh
VIEWS_DIR=test/rtl/lint/views
PROBE_VIEWS_DIR=probe/sram/src
VIEW_NAMES=(RM_IHPSG13_1P_256x16_c2_bm_bist.v RM_IHPSG13_1P_512x16_c2_bm_bist.v)
MACRO_VIEWS=("$VIEWS_DIR/${VIEW_NAMES[0]}" "$VIEWS_DIR/${VIEW_NAMES[1]}")
LL_LINT="--lint-only --Wall --Wno-fatal --Werror-LATCH --Werror-MULTIDRIVEN"
# a comment that a tool reads as a directive (Verilator lint_off/public/..., synopsys or pragma translate_off)
META_RE='(//|/\*)[[:space:]]*(verilator|synopsys|pragma|lint_(off|on)|translate_(off|on))'
meta_hits() { grep -n -H -i -E "$META_RE" "$@"; }

# lint.sh on FILE... + the port views; PASS: rc 0 and "LINT RESULT PASS (<n> sources, ...)" with n = the
# number of files given + 2; FAIL: rc 1, "LINT RESULT FAIL (...)" and a "%Warning-RULE: " line
lint_case() { # name want(PASS|FAIL) rule("" for PASS) file...
  local name=$1 want=$2 rule=$3 log rc res n
  shift 3
  n=$(($# + ${#MACRO_VIEWS[@]}))
  log="$OUT/lint-$name.txt"
  bash "$LINT" --top-module "$TOP" "$@" "${MACRO_VIEWS[@]}" > "$log" 2>&1
  rc=$?
  res=$(tail -n 1 "$log")
  if [ "$want" = PASS ] && [ $rc -eq 0 ] && [[ $res == "LINT RESULT PASS ($n sources, "* ]]; then
    good "lint $name: $res: $*"
  elif [ "$want" = FAIL ] && [ $rc -eq 1 ] && [[ $res == "LINT RESULT FAIL ("* ]] && grep -q "^%Warning-$rule: " "$log"; then
    good "lint $name (planted): red as required: $(grep -m1 "^%Warning-$rule: " "$log" | sed 's|/work/[^ ]*/src/||' | cut -c1-200); $res"
  else
    bad "lint $name: rc=$rc '$res' (required $want${rule:+ with %Warning-$rule}): $(grep -m3 -E '^%(Warning|Error)|^lint: inline' "$log" | sed 's|/work/[^ ]*/src/||' | tr '\n' ';' | cut -c1-300)"
  fi
}

# write SRC with the line matching the ERE ANCHOR followed by TEXT into DST; WRONG if the edit did not apply
plant_after() { # src anchor text dst
  mkdir -p "$(dirname "$4")"
  PLANT_A=$2 PLANT_T=$3 awk '{ print } $0 ~ ENVIRON["PLANT_A"] { print ENVIRON["PLANT_T"] }' "$1" > "$4"
  if cmp -s "$1" "$4"; then bad "lint: planted edit did not apply (no line matching '$2' in $1)"; return 1; fi
}
# write SRC through the sed expression EXPR into DST; WRONG if nothing changed
plant_sed() { # src expr dst
  mkdir -p "$(dirname "$3")"
  sed -E "$2" "$1" > "$3"
  if cmp -s "$1" "$3"; then bad "lint: planted edit did not apply (sed '$2' changed nothing in $1)"; return 1; fi
}

# check 1: declarations of $TOP over FILE... -> "<total> <files>" (or "ERR"); log in $1
top_count() { # log file...
  local log=$1; shift
  if ! python3 test/rtl/lint/top_decls.py "$TOP" "$@" > "$log" 2>&1; then echo ERR; return; fi
  sed -n 's/^TOP-DECLS \([0-9]*\) in \([0-9]*\) files$/\1 \2/p' "$log" | tail -n 1
}
# a check-1 control: the declarations over FILE... must total WANT
top_case() { # name want(total) what file...
  local name=$1 want=$2 what=$3 got log
  shift 3
  log="$OUT/lint-top-$name.txt"
  got=$(top_count "$log" "$@")
  if [ "${got%% *}" = "$want" ]; then
    if [ "$want" = 1 ]; then good "lint check 1 $name (near miss): $want declaration as required ($what)"
    else good "lint check 1 $name (planted): red as required: $want declarations found ($what): $(grep '^DECL' "$log" | sed 's|^DECL ||' | tr '\n' ';')"; fi
  else bad "lint check 1 $name: '${got:-none}' declarations (total files), required $want ($what): $(tr '\n' ';' < "$log" | cut -c1-200)"; fi
}

# check 6: one line per entry of DIR that is not allowed; empty = DIR holds exactly the wrapper and protoemu_*.v
fileset_problems() { # dir
  local e b
  { [ -f "$1/$TOP.v" ] && [ ! -L "$1/$TOP.v" ]; } || echo "the wrapper $TOP.v is missing"
  while IFS= read -r -d '' e; do
    b=${e##*/}
    if [ -L "$e" ]; then echo "symbolic link $b"
    elif [ -d "$e" ]; then echo "directory $b/"
    elif [ ! -f "$e" ]; then echo "not a regular file: $b"
    else case $b in "$TOP.v"|protoemu_*.v) ;; *) echo "unexpected file $b" ;; esac; fi
  done < <(find "$1" -mindepth 1 -maxdepth 1 -print0 | LC_ALL=C sort -z)
}
fileset_case() { # name setup-command (run in a copy of tt/src)
  local name=$1 setup=$2 c=out/lint/$1/src p
  rm -rf "out/lint/$1"; mkdir -p "out/lint/$1" && cp -R tt/src "$c"
  if ! (cd "$c" && eval "$setup") > "$OUT/lint-fileset-$name.txt" 2>&1; then bad "lint check 6 $name: setup failed"; return; fi
  p=$(fileset_problems "$c")
  if [ -n "$p" ]; then good "lint check 6 $name (planted): red as required: $(printf '%s\n' "$p" | tr '\n' ';')"
  else bad "lint check 6 $name: the planted copy of tt/src was accepted"; fi
}

# check 7: one line per view in VIEWDIR whose module text differs from PROBEDIR's
modtext() { sed -n '/^module /,/^endmodule/p' "$1"; }
view_problems() { # viewdir probedir
  local b
  for b in "${VIEW_NAMES[@]}"; do
    if [ ! -f "$1/$b" ] || [ ! -f "$2/$b" ]; then echo "missing $1/$b or $2/$b"; continue; fi
    [ -n "$(modtext "$2/$b")" ] || { echo "no module text in $2/$b"; continue; }
    cmp -s <(modtext "$1/$b") <(modtext "$2/$b") || echo "$b: module text differs from $2/$b"
  done
}

step_lint() {
  local files tl wrapper hits rc d=out/lint p ln
  rm -rf "$d"; mkdir -p "$d"
  files=(tt/src/*.v)
  # 1. the TT tools find the top module by its module declaration, in exactly one source file (isa 9.2)
  tl=$(top_count "$OUT/lint-top-decls.txt" "${files[@]}")
  wrapper=
  if [ "$tl" = "1 1" ]; then wrapper=$(sed -n 's/^DECL \(.*\) 1$/\1/p' "$OUT/lint-top-decls.txt")
    good "lint: module $TOP is declared exactly once in the ${#files[@]} files of tt/src: $wrapper"
  else bad "lint: module $TOP is declared '${tl:-?}' times (total, files) in tt/src (required once, in one file): $(grep -E '^(DECL|TOP-DECLS|top_decls)' "$OUT/lint-top-decls.txt" | tr '\n' ';')"; fi
  # 2. no tool metacomment in a product file
  hits=$(meta_hits "${files[@]}")
  if [ -z "$hits" ]; then good "lint: no tool metacomment in the ${#files[@]} files of tt/src (pattern $META_RE)"
  else bad "lint: tool metacomment in a product file: $(printf '%s\n' "$hits" | head -n 3 | tr '\n' ';' | cut -c1-240)"; fi
  # 3. the lint policy
  lint_case product PASS "" "${files[@]}"
  # 4. LibreLane's Verilator.Lint flags
  # shellcheck disable=SC2086
  verilator $LL_LINT --top-module "$TOP" "${files[@]}" "${MACRO_VIEWS[@]}" > "$OUT/lint-librelane-flags.txt" 2>&1
  rc=$?
  if [ $rc -eq 0 ] && ! grep -q '%Error' "$OUT/lint-librelane-flags.txt"; then
    good "verilator lint (LibreLane flags) on tt/src + port views: 0 errors; warnings: $(grep -oE '%Warning-[A-Z0-9_]+' "$OUT/lint-librelane-flags.txt" | sort | uniq -c | tr -s ' ' | tr '\n' ';')"
  else bad "verilator lint (LibreLane flags) rc=$rc: $(grep -m2 '%Error' "$OUT/lint-librelane-flags.txt" | tr '\n' ';' | cut -c1-240)"; fi
  # 6. tt/src holds exactly the wrapper and protoemu_*.v
  p=$(fileset_problems tt/src)
  if [ -z "$p" ]; then good "lint: tt/src holds exactly $TOP.v and protoemu_*.v ($(cd tt/src && ls -A | tr '\n' ' '))"
  else bad "lint: tt/src holds entries outside {$TOP.v, protoemu_*.v}: $(printf '%s\n' "$p" | tr '\n' ';')"; fi
  # 7. the views' module text equals the probe views'
  p=$(view_problems "$VIEWS_DIR" "$PROBE_VIEWS_DIR")
  if [ -z "$p" ]; then good "lint: port views $VIEWS_DIR have the module text of $PROBE_VIEWS_DIR (${VIEW_NAMES[*]})"
  else bad "lint: port views differ from $PROBE_VIEWS_DIR: $(printf '%s\n' "$p" | tr '\n' ';')"; fi
  # 5. negative controls
  if [ -n "$wrapper" ]; then
    mkdir -p "$d/neg_file_name" && cp "$wrapper" "$d/neg_file_name/project.v"
    lint_case neg_file_name FAIL DECLFILENAME "$d/neg_file_name/project.v" tt/src/protoemu_chip.v
    if plant_after "$wrapper" '^`default_nettype none' '/* verilator lint_off DECLFILENAME */' "$d/neg_meta/project.v"; then
      hits=$(meta_hits "$d/neg_meta/project.v")
      if [ -n "$hits" ]; then good "lint: metacomment check (planted inline lint_off): red as required: $(printf '%s\n' "$hits" | head -n 1 | cut -c1-200)"
      else bad "lint: metacomment check did not find the planted inline lint_off in $d/neg_meta/project.v"; fi
      ln=$(( $(grep -n -m1 '^`default_nettype none' "$wrapper" | cut -d: -f1) + 1 ))
      bash "$LINT" --top-module "$TOP" "$d/neg_meta/project.v" tt/src/protoemu_chip.v "${MACRO_VIEWS[@]}" > "$OUT/lint-neg_meta.txt" 2>&1
      rc=$?
      if [ $rc -eq 2 ] && tail -n 1 "$OUT/lint-neg_meta.txt" | grep -q '^LINT RESULT ERROR: ' \
         && grep -q "^lint: inline tool directive: .*/project\.v:$ln: " "$OUT/lint-neg_meta.txt"; then
        good "lint neg_meta (planted inline lint_off): lint.sh ERROR as required: $(grep -m1 '^lint: inline tool directive: ' "$OUT/lint-neg_meta.txt" | sed 's|/work/[^ ]*/src/||' | cut -c1-200)"
      else bad "lint neg_meta: lint.sh rc=$rc '$(tail -n 1 "$OUT/lint-neg_meta.txt" | cut -c1-200)' (required exit 2, LINT RESULT ERROR naming project.v:$ln)"; fi
    fi
    if plant_after tt/src/protoemu_chip.v '^[[:space:]]*output \[7:0\] uio_oe;' '    wire lint_planted;' "$d/neg_unused/protoemu_chip.v"; then
      lint_case neg_unused FAIL UNUSEDSIGNAL "$wrapper" "$d/neg_unused/protoemu_chip.v"
    fi
    if plant_after tt/src/protoemu_chip.v '^[[:space:]]*output \[7:0\] uio_oe;' '    wire [3:0] lint_planted; assign lint_planted = uio_in;' "$d/neg_width/protoemu_chip.v"; then
      lint_case neg_width FAIL WIDTHTRUNC "$wrapper" "$d/neg_width/protoemu_chip.v"
    fi
    # check 1 controls (planted file sets; the wrapper is the one declaration of tt/src)
    mkdir -p "$d/neg_top_semicolon" && { cat tt/src/protoemu_chip.v; printf 'module %s;\nendmodule\n' "$TOP"; } > "$d/neg_top_semicolon/protoemu_chip.v"
    top_case neg_top_semicolon 2 "core + 'module $TOP;' appended" "$wrapper" "$d/neg_top_semicolon/protoemu_chip.v"
    if plant_sed "$wrapper" "s/^module ($TOP)/  module \\1/" "$d/neg_top_indented/tt_um_dup2.v"; then
      top_case neg_top_indented 2 "wrapper + an indented copy" "$wrapper" "$d/neg_top_indented/tt_um_dup2.v"
    fi
    if plant_sed "$wrapper" "s/^module ($TOP)/module\\n\\1/" "$d/neg_top_split/tt_um_dup3.v"; then
      top_case neg_top_split 2 "wrapper + a copy with a line end between module and the name" "$wrapper" "$d/neg_top_split/tt_um_dup3.v"
    fi
    mkdir -p "$d/top_in_comment" && printf '// module %s (\n/* module %s;\n   macromodule %s */\nmodule %s_other;\nendmodule\n' "$TOP" "$TOP" "$TOP" "$TOP" > "$d/top_in_comment/comments.v"
    top_case top_in_comment 1 "wrapper + declarations only inside comments and a longer name" "$wrapper" "$d/top_in_comment/comments.v"
  fi
  # check 6 controls (planted copies of tt/src)
  fileset_case neg_set_extra_v 'printf "module tt_um_extra;\nendmodule\n" > tt_um_extra.v'
  fileset_case neg_set_hidden 'cp protoemu_chip.v .extra.v'
  fileset_case neg_set_other 'echo notes > notes.txt'
  fileset_case neg_set_dir 'mkdir sub && cp protoemu_chip.v sub/'
  fileset_case neg_set_no_wrapper "rm $TOP.v"
  # check 7 control (a planted view copy)
  mkdir -p "$d/neg_view_drift" && cp "${MACRO_VIEWS[1]}" "$d/neg_view_drift/"
  if plant_sed "${MACRO_VIEWS[0]}" 's/^(    input  wire )\[7:0\](  A_ADDR,)$/\1[8:0]\2/' "$d/neg_view_drift/${VIEW_NAMES[0]}"; then
    p=$(view_problems "$d/neg_view_drift" "$PROBE_VIEWS_DIR")
    if [ -n "$p" ]; then good "lint check 7 neg_view_drift (planted): red as required: $(printf '%s\n' "$p" | tr '\n' ';')"
    else bad "lint check 7 neg_view_drift: the drifted view copy was accepted"; fi
  fi
}

STEPS=("$@")
[ ${#STEPS[@]} -gt 0 ] || STEPS=(tools build unit core coreunit coreunits nco engine boundary boundary2 hostif hostifrt recorder shadow gen v0 wrapper m1diff formal chip recport padcone p7ena lint)
for s in "${STEPS[@]}"; do
  case $s in
    tools|build|unit|core|coreunit|coreunits|nco|engine|boundary|boundary2|hostif|hostifrt|recorder|shadow|gen|v0|wrapper|m1diff|formal|chip|recport|padcone|p7ena|lint) note "---- step $s"; "step_$s" ;;
    *) note "unknown step $s"; echo "SUMMARY ok=$ok wrong=$((wrong + 1)) (unknown step $s)"; exit 2 ;;
  esac
done
echo "SUMMARY ok=$ok wrong=$wrong"
[ $wrong -eq 0 ]
