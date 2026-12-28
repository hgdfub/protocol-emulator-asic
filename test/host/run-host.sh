#!/bin/bash
# W7-P1 cocotb host bench, in-image runner (HDL image protoemu-hdl:w1-locked; through env/remote/bm-run.sh, see bm.sh).
# Tree staged with
#   git archive <commit> test/host fw/host tt/src test/models docs/plans/w6-f3pre/P/protoemu_chip.v
# usage: HOST_LAYER=on|off HOST_SEED=N bash test/host/run-host.sh COMMIT STEP...
#   STEP: offline | probe | cal | speed | verilator   (docs/plans/w7-p1/README.md §1)
#         cal-plant (W7-A1 MAIN-NOTE-20261206 finding 4: after cal, three planted copies of test/host that apply
#                 other delays than they report (bad_setup t_io 155 / 300 ns, bad_early with the edge sampler);
#                 hostcal must say FAIL naming the applied delays)
#         marg   (W7-A1: H0 with the four marginal rows of docs/plans/w7-a1/README.md §5.4, then hostmarg.py;
#                 HDL image is enough)
#         measure (W7-A1 README §8: W3 I2C cycle counts, Icarus wall with each protocol's firmware; judge image)
#         a1-offline | a1   (W7-A1, docs/plans/w7-a1/README.md; image protoemu-judge:w3, staged by bm.sh --judge):
#         a1-offline runs the fw/host driver tests; a1 runs each test of HOST_A1 (default test/host/A1.txt) in its
#         own Icarus simulation (fresh bench state) and checks it against its wanted outcome (pass, or red for the
#         red cases listed in a1.EXPECT_RED)
#   HOST_PERIOD_NS (default 25): the chip clock of this invocation, 20 or 25 (W7-A1c: the host measures it in the
#             simulation and runs its link at T = that period; one Icarus build per period)
#   HOST_LAYER (default on): off = the host before the delay layer (the red record, README §4)
#   HOST_SEED (default: drawn here from the OS random source and printed): the per-run delays (test/host/delays.py)
# Prints one 'CHECK ok|wrong <name>: ...' line per check and 'HOSTBENCH SUMMARY ok=N wrong=M'; exit 1 if wrong > 0.
# Outputs: out/host/ (fetched: logs, result files), big/host/ (build dirs; stays on the build machine).
set -u
commit=$1; shift
STEPS=" $* "
ROOT=$(pwd)
export PYTHONDONTWRITEBYTECODE=1
[ -d test/vendor/cocotbext-i2c ] && export PYTHONPATH=$ROOT/test/vendor/cocotbext-i2c${PYTHONPATH:+:$PYTHONPATH}
TS() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
OUT=out/host; BIG=big/host
rm -rf "$OUT" "$BIG"; mkdir -p "$OUT/logs" "$OUT/res" "$BIG/run" "$BIG/build"
ok=0; wrong=0
chk() { # chk ok|wrong name text
  if [ "$1" = ok ]; then ok=$((ok + 1)); else wrong=$((wrong + 1)); fi
  echo "CHECK $1 $2: $3"
}
has() { case "$STEPS" in *" $1 "*) return 0;; *) return 1;; esac; }
echo "== W7-P1 cocotb host bench, commit $commit, steps$STEPS, start $(TS)"
echo "env: $(iverilog -V 2>&1 | head -1) | cocotb $(cocotb-config --version 2>&1) | $(python3 --version 2>&1) | $(nproc) CPUs"
echo "env: verilator $(verilator --version 2>&1 | head -1)"
PVIEW=docs/plans/w6-f3pre/P/protoemu_chip.v
PVIEW_SHA=748143bac9a76057481cc7e4c78d000dc291d865780a8805a327e05bba135622
DESIGN_ID=0x25F40EC8
for f in $PVIEW tt/src/tt_um_hgdfub_protoemu.v fw/host/hostif.py test/host/*.py test/host/*.v test/host/*.txt; do
  echo "sha256 $(sha256sum "$f")"
done
s=$(sha256sum "$PVIEW" | cut -c1-64)
[ "$s" = "$PVIEW_SHA" ] && chk ok pview-sha "$PVIEW $s" || chk wrong pview-sha "$PVIEW $s, expected $PVIEW_SHA"
LAYER=${HOST_LAYER:-on}
SEED=${HOST_SEED:-$(python3 -c 'import secrets; print(secrets.randbelow(10**9))')}
PER=${HOST_PERIOD_NS:-25}
case $PER in 20|25) ;; *) echo "HOST_PERIOD_NS=$PER is not 20 or 25"; exit 2;; esac
echo "HOST_SEED=$SEED HOST_LAYER=$LAYER HOST_PERIOD_NS=$PER"
for st in good bad_setup bad_early; do
  python3 -c "import sys; sys.path.insert(0,'test/host'); import delays; delays.use_period($PER * 1000); print(delays.describe(delays.params('$st', delays.draw($SEED), '$LAYER'), $SEED))"
done

# sim TAG SIMULATOR MODE SETTING MAXCYC: one simulation into $BIG/run/TAG; prints HOSTSIM with rc and wall
sim() {
  local tag=$1 simr=$2 mode=$3 st=$4 mc=$5 d=$ROOT/$BIG/run/$1
  rm -rf "$d"; mkdir -p "$d"
  local t0=$(date +%s.%N)
  ( cd ${HOSTDIR:-test/host} && HOST_MODE=$mode HOST_VIEW=$PVIEW HOST_VIEW_SHA=$PVIEW_SHA HOST_SETTING=$st HOST_LAYER=$LAYER HOST_SEED=$SEED HOST_OUT=$d \
      HOST_DESIGN_ID=$DESIGN_ID HOST_REPO=$ROOT HOST_H0=$ROOT/test/host/H0.txt COCOTB_RESULTS_FILE=$d/results.xml \
      HOST_A1_TEST=${A1TEST:-} HOST_FW_DIR=$d/fw HOST_RECORD=${RECORD:-0} HOST_FW_PROTO=${HOST_FW_PROTO:-} \
      HOST_SPEED_CYCLES=${HOST_SPEED_CYCLES:-1000000} \
      make -s REPO=$ROOT SIM=$simr PERIOD_NS=$PER SIM_BUILD=$ROOT/$BIG/build/$simr-p$PER COCOTB_PLUSARGS="+maxcyc=$mc ${PLUS:-}" ) > "$d/sim.log" 2>&1
  local rc=$? t1=$(date +%s.%N)
  SIMWALL=$(python3 -c "print(round($t1 - $t0, 1))")
  echo "HOSTSIM $tag sim=$simr rc=$rc wall_s=$SIMWALL"
  grep -E "HOSTCLOCK|HOSTDELAY|^H0 |^A1 |^HOSTA1 |HOSTPROBE|RTLSPEED|HOSTTB|FAIL|Error|error" "$d/sim.log" | grep -v -E "^\s*$" | head -40
  cp "$d/sim.log" "$OUT/logs/sim-$tag.log"
  for f in result.json frames.json record.json; do [ -f "$d/$f" ] && cp "$d/$f" "$OUT/res/$tag-$f"; done
  return 0
}

if has offline; then
  echo "== offline tests ($(TS))"
  python3 test/host/tests/test_offline.py > "$OUT/logs/offline.txt" 2>&1; r=$?
  s=$(tail -1 "$OUT/logs/offline.txt")
  [ $r = 0 ] && chk ok offline "$s" || chk wrong offline "rc=$r $s"
  python3 test/host/tests/test_period.py > "$OUT/logs/period.txt" 2>&1; r=$?           # W7-A1c
  s=$(tail -1 "$OUT/logs/period.txt")
  [ $r = 0 ] && chk ok period-offline "$s" || chk wrong period-offline "rc=$r $s"
  HOST_IMPL=test/host/tests/stubs python3 test/host/tests/test_offline.py > "$OUT/logs/offline-stubs.txt" 2>&1; r=$?
  s=$(tail -1 "$OUT/logs/offline-stubs.txt")
  case "$r $s" in "1 HOSTOFFLINE SUMMARY"*"fail=0") chk wrong offline-red-on-stubs "rc=$r $s";;
    "1 HOSTOFFLINE SUMMARY"*) chk ok offline-red-on-stubs "$s";; *) chk wrong offline-red-on-stubs "rc=$r $s";; esac
  python3 fw/host/tests/test_hostif.py > "$OUT/logs/hostif-w3.txt" 2>&1; r=$?
  [ $r = 0 ] && chk ok hostif-w3-tests "$(tail -1 "$OUT/logs/hostif-w3.txt")" || chk wrong hostif-w3-tests "rc=$r"
fi

if has marg; then
  echo "== W7-A1 marginal rows (README §5.4, proposed values): offline tests, then H0 with each row, Icarus ($(TS))"
  python3 test/host/tests/test_marginal.py > "$OUT/logs/marginal-offline.txt" 2>&1; r=$?
  s=$(tail -1 "$OUT/logs/marginal-offline.txt")
  [ $r = 0 ] && chk ok marginal-offline "$s" || chk wrong marginal-offline "rc=$r $s"
  for st in tio_in tio_out early_in early_out; do
    python3 -c "import sys; sys.path.insert(0,'test/host'); import delays, marginal; delays.use_period($PER * 1000); print(marginal.describe(marginal.params('$st', delays.draw($SEED)), $SEED))"
    sim "h0-$st" icarus h0 "$st" 3000000
    grep -h '^H0 SUMMARY' "$OUT/logs/sim-h0-$st.log" || echo "no H0 SUMMARY for $st"
  done
  python3 test/host/hostmarg.py --h0 test/host/H0.txt tio_in="$OUT/res/h0-tio_in-result.json" \
    tio_out="$OUT/res/h0-tio_out-result.json" early_in="$OUT/res/h0-early_in-result.json" \
    early_out="$OUT/res/h0-early_out-result.json" > "$OUT/logs/hostmarg.txt" 2>&1; r=$?
  v=$(grep '^HOSTMARG SUMMARY' "$OUT/logs/hostmarg.txt" | head -1)
  echo "$v"
  [ $r = 0 ] && chk ok hostmarg "$v" || chk wrong hostmarg "rc=$r ${v:-$(tail -3 "$OUT/logs/hostmarg.txt")}"
fi

if has a1-offline; then
  echo "== A1 offline: fw/host driver tests ($(TS))"
  for t in fw/host/tests/test_hostif_a1 fw/host/tests/test_hostif fw/host/tests/test_hostif_b10 fw/host/tests/test_words \
      test/host/tests/test_adapter test/host/tests/test_marginal test/host/tests/test_hostcal_a1 test/host/tests/test_period; do
    python3 $t.py > "$OUT/logs/$(basename $t).txt" 2>&1; r=$?; t=$(basename $t)
    [ $r = 0 ] && chk ok "$t" "$(tail -1 "$OUT/logs/$t.txt")" || chk wrong "$t" "rc=$r $(tail -1 "$OUT/logs/$t.txt")"
  done
  python3 -B fw/host/tests/mutants_b10.py > "$OUT/logs/mutants_b10.txt" 2>&1; r=$?
  [ $r = 0 ] && chk ok mutants_b10 "$(tail -1 "$OUT/logs/mutants_b10.txt")" || chk wrong mutants_b10 "rc=$r $(tail -1 "$OUT/logs/mutants_b10.txt")"
fi

if has a1; then
  echo "== A1 chip tests, Icarus, P view ($(TS))"
  dune build tools/asm/pasm.exe 2>&1 | tail -5; echo "dune exit=${PIPESTATUS[0]}"
  A1LIST=${HOST_A1:-test/host/A1.txt}
  for t in $(grep -v -E '^\s*(#|$)' "$A1LIST" | awk '{print $1}'); do
    case $t in rx_uart|rx_spi|rx_i2c) RECORD=1 PLUS="+dumpvcd=$ROOT/$BIG/run/a1-$t/pins.vcd";; *) RECORD=0 PLUS=;; esac
    RECORD=$RECORD PLUS=$PLUS A1TEST=$t sim "a1-$t" icarus a1 good 3000000
    v=$(grep -h '^A1 VERDICT' "$OUT/logs/sim-a1-$t.log" | head -1)
    case "$v" in "A1 VERDICT ok "*) chk ok "a1-$t" "$v";; *) chk wrong "a1-$t" "${v:-no A1 VERDICT line}";; esac
    if [ "$RECORD" = 1 ]; then      # README §6: the pin trace -> the judge view, checked against the bench's record
      case $t in
        rx_uart) pr=uart pins='{"uart_tx": "uo_0", "uart_rx": "ui_3"}';;
        rx_spi) pr=spi pins='{"spi_sck": "uio_3", "spi_mosi": "uio_1", "spi_miso": "uio_2", "spi_cs_n": "uio_0"}';;
        rx_i2c) pr=i2c pins='{"i2c_scl": "uio_2", "i2c_sda": "uio_3"}';;
      esac
      d=$BIG/run/a1-$t
      python3 test/host/adapter.py "$d/pins.vcd" --judge $pr "$pins" "$OUT/res/a1-$t-judge.vcd" --check "$d/record.json" \
        > "$OUT/logs/adapter-$t.txt" 2>&1; r=$?
      v=$(grep -h '^ADAPTER' "$OUT/logs/adapter-$t.txt" | head -1)
      [ $r = 0 ] && chk ok "adapter-$t" "$v" || chk wrong "adapter-$t" "rc=$r ${v:-$(tail -2 "$OUT/logs/adapter-$t.txt")}"
      ls -la "$d/pins.vcd" | awk '{print "pins.vcd bytes " $5}'
      sed -n '1,/enddefinitions/p' "$d/pins.vcd" > "$OUT/logs/pins-header-$t.txt"
      gzip -c "$d/pins.vcd" > "$OUT/res/a1-$t-pins.vcd.gz"
    fi
  done
fi

if has measure; then      # W7-A1 README §8: Icarus on the P view with each protocol's firmware, W3's longest runs
  echo "== A1 measure ($(TS))"
  dune build tools/asm/pasm.exe 2>&1 | tail -5; echo "dune exit=${PIPESTATUS[0]}"
  python3 test/host/w3cycles.py "$BIG/w3cycles" > "$OUT/logs/w3cycles.txt" 2>&1; r=$?
  v=$(grep '^W3CYCLES i2c' "$OUT/logs/w3cycles.txt" | head -1); echo "$v"
  I2CMAX=$(echo "$v" | sed -n 's/.* max=\([0-9]*\) .*/\1/p')
  [ $r = 0 ] && [ -n "$I2CMAX" ] && chk ok w3cycles-i2c "$v" || chk wrong w3cycles-i2c "rc=$r ${v:-$(tail -3 "$OUT/logs/w3cycles.txt")}"
  [ -d "$BIG/build/icarus-p$PER" ] || sim build-icarus icarus probe good 200000
  for pc in uart:1383308 spi:5745 i2c:${I2CMAX:-0}; do
    p=${pc%%:*} n=${pc#*:}
    [ "$n" -gt 0 ] || { chk wrong "speedfw-$p" "no cycle count"; continue; }
    HOST_FW_PROTO=$p HOST_SPEED_CYCLES=$n sim "speedfw-$p" icarus speedfw good $((n + 500000))
    v=$(grep -h '^RTLSPEED-FW' "$OUT/logs/sim-speedfw-$p.log" | head -1)
    [ -n "$v" ] && chk ok "speedfw-$p" "$v sim_wall_s=$SIMWALL" || chk wrong "speedfw-$p" "no RTLSPEED-FW line"
  done
fi

if has probe; then
  echo "== delay-layer probe, Icarus, layer $LAYER ($(TS))"
  sim probe icarus probe good 200000
  v=$(grep -h '^HOSTPROBE' "$OUT/logs/sim-probe.log" | head -1)
  case "$v" in *"verdict=PASS"*) chk ok probe "$v";; *) chk wrong probe "${v:-no HOSTPROBE line}";; esac
fi

if has cal; then
  echo "== H0 with the three hosts of the A.2.4 table, Icarus, layer $LAYER ($(TS))"
  for st in good bad_setup bad_early; do
    sim "h0-$st" icarus h0 "$st" 3000000
    grep -h '^H0 SUMMARY' "$OUT/logs/sim-h0-$st.log" || echo "no H0 SUMMARY for $st"
  done
  python3 test/host/hostcal.py --h0 test/host/H0.txt good="$OUT/res/h0-good-result.json" \
    bad_setup="$OUT/res/h0-bad_setup-result.json" bad_early="$OUT/res/h0-bad_early-result.json" \
    > "$OUT/logs/hostcal.txt" 2>&1; r=$?
  v=$(grep '^HOSTCAL SUMMARY' "$OUT/logs/hostcal.txt" | head -1)
  echo "$v"
  [ $r = 0 ] && chk ok hostcal "$v" || chk wrong hostcal "rc=$r ${v:-$(tail -3 "$OUT/logs/hostcal.txt")}"
  case "$v" in *" T_ns=$PER.0 "*) chk ok cal-period "hostcal calibrated the host at T = $PER ns, the clock this step built";;
    *) chk wrong cal-period "the HOSTCAL line does not name T_ns=$PER.0";; esac
fi

if has cal-plant; then   # W7-A1 MAIN-NOTE-20261206 finding 4: a bench that applies other delays than it reports
  echo "== cal plants: planted copies of test/host, each run with one A.2.4 setting, hostcal must say FAIL ($(TS))"
  [ -f "$OUT/res/h0-good-result.json" ] || { chk wrong cal-plant "run step cal first"; }
  TIO5=$(( (8 - 2) * PER * 1000 + 10000 - 5000 ))     # W7-A1c: bad_setup's A.2.4 t_io at this clock - 5 ns
  for pl in "tio155:bad_setup:applied t_io=${TIO5}ps" "tio300:bad_setup:applied t_io=300000ps" "edgesampler:bad_early:applied sampler"; do
    name=${pl%%:*} rest=${pl#*:}; st=${rest%%:*} want="$st:${rest#*:}" pd=$ROOT/$BIG/plant/$name
    rm -rf "$pd"; mkdir -p "$pd"; cp -r test/host "$pd/host"
    case $name in
      tio155) sed -i 's|d.t_io_ps.value = self.p\["t_io_ps"\]|d.t_io_ps.value = self.p["t_io_ps"] - 5000|' "$pd/host/hostdrv.py";;
      tio300) sed -i 's|d.t_io_ps.value = self.p\["t_io_ps"\]|d.t_io_ps.value = 300000|' "$pd/host/hostdrv.py";;
      edgesampler) sed -i 's|ev = delays.frame_events(nbits, self.p\["sample"\], self.p\["sample_offset_ps"\], cut_bits,|ev = delays.frame_events(nbits, "edge", 0, cut_bits,|' "$pd/host/hostdrv.py";;
    esac
    if diff -q test/host/hostdrv.py "$pd/host/hostdrv.py" > /dev/null; then chk wrong "plant-$name" "the plant changed nothing"; continue; fi
    diff test/host/hostdrv.py "$pd/host/hostdrv.py" | head -4
    HOSTDIR=$pd/host sim "plant-$name" icarus h0 "$st" 3000000
    grep -h '^H0 SUMMARY\|^HOSTAPPLIED' "$OUT/logs/sim-plant-$name.log" | cut -c1-300
    args="good=$OUT/res/h0-good-result.json bad_setup=$OUT/res/h0-bad_setup-result.json bad_early=$OUT/res/h0-bad_early-result.json"
    args=$(echo "$args" | sed "s|$st=[^ ]*|$st=$OUT/res/plant-$name-result.json|")
    python3 test/host/hostcal.py --h0 test/host/H0.txt $args > "$OUT/logs/hostcal-plant-$name.txt" 2>&1; r=$?
    v=$(grep '^HOSTCAL SUMMARY' "$OUT/logs/hostcal-plant-$name.txt" | head -1)
    case "$r $v" in "1 HOSTCAL SUMMARY"*"verdict=FAIL"*"$want"*) chk ok "plant-$name" "${v:0:600}";;
      *) chk wrong "plant-$name" "rc=$r ${v:-$(tail -2 "$OUT/logs/hostcal-plant-$name.txt")}";; esac
  done
fi

speed() { # speed SIMULATOR
  sim "speed-$1" "$1" speed good 1400000
  local cyc w
  cyc=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['cycles'])" "$OUT/res/speed-$1-result.json" 2>/dev/null)
  w=$SIMWALL
  if [ -n "$cyc" ] && [ "$cyc" -ge 1000000 ]; then
    v="RTLSPEED sim=$1 cycles=$cyc wall_s=$w cycles_per_s=$(python3 -c "print(round($cyc / $w))")"
    echo "$v"
    chk ok "speed-$1" "$v (wall = the whole simulation run, vvp/model load and cocotb start included, build not)"
  else
    chk wrong "speed-$1" "cycles=${cyc:-none} (fewer than 1000000 or no result)"
  fi
}
if has speed; then
  echo "== speed, Icarus ($(TS))"
  [ -d "$BIG/build/icarus-p$PER" ] || sim build-icarus icarus probe good 200000   # build first, so the wall excludes it
  speed icarus
fi
if has verilator; then
  echo "== Verilator: probe (also builds), then speed ($(TS))"
  if command -v verilator > /dev/null; then
    sim probe-verilator verilator probe good 200000
    v=$(grep -h '^HOSTPROBE' "$OUT/logs/sim-probe-verilator.log" | head -1)
    case "$v" in *"verdict=PASS"*) chk ok probe-verilator "$v";;
      *) chk wrong probe-verilator "${v:-no HOSTPROBE line; build or run failed, see logs/sim-probe-verilator.log}";; esac
    case "$v" in *"verdict=PASS"*) speed verilator;; *) echo "verilator speed skipped: the probe did not pass";; esac
  else
    chk wrong verilator "no verilator in the image"
  fi
fi
echo "HOSTBENCH SUMMARY ok=$ok wrong=$wrong commit=$commit layer=$LAYER seed=$SEED period_ns=$PER end $(TS)"
[ $wrong = 0 ]
