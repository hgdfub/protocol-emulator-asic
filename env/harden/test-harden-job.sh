#!/usr/bin/env bash
# Local tests of env/harden/harden-job.sh steps that run without a build machine (W6-F2, role 辛, 2026-12-01; written
# before the change they test). The job runs on fake work folders: ROOT = <case>/W/src with the job's env files,
# PROJ = <case>/W/proj with a stub tt/tt_tool.py (no LibreLane, no docker). Cases:
#   gds-harden-fails    tt_tool --harden exits 1 printing LibreLane's deferred-error block of run
#                       w6f2-r0-20261201T060429Z (its gds.log, 2026-12-01 09:39:49): the step line must carry the
#                       error text ("Setup violations found in the following corners: * nom_slow_1p08V_125C"), and
#                       gds.env must say submission_rc=skipped (the submission is not attempted; R0 wrote 0)
#   gds-ok              harden 0, submission 0 with the GDS: "HJ gds OK ... submission_rc=0"
#   gds-submission-fails  harden 0, submission exits 3: FAIL with submission_rc=3
#   gds-no-gds          harden 0, submission 0 but no tt_submission GDS: FAIL naming the missing file
#   precheck-no-gds     no tt_submission GDS: "HJ precheck FAIL no tt_submission/<top>.gds" before any container
#                       (R0 ran the precheck on the missing file: 8 rows ❌ "Unable to open", 1 row ✅)
#   drv-timing          the drv step prints per candidate and corner the setup/hold/DRV metrics of the last STA step (stub
#                       librelane writing R0 STAPostPNR files); an earlier STAMidPNR-3 must not be used
#   drv-route           (W6-F3 round 2) the drv step also prints env/harden/drv_route.py's ROUTE lines, density.py's D on the
#                       last state's metrics, and leaves gzip copies of the routing logs and DRC reports in the log folder
#                       (stub librelane laying out A3 round 1's routing files)
#   drv-probe           (W6-F3 round 2 part 2) with HJ_DRV_PROBE the drv step runs that Tcl file of the staged tree in
#                       the LibreLane image on the candidate's newest <top>.odb (stub docker) and relays its PROBE far,
#                       drv, summary and END lines; drv-probe-noend: a probe without "PROBE END" fails the step
#   drv-json            (W6-F3 r2b, MAIN-NOTE-20261205 item 2 (b)) a candidate "tag:K=V,...+json=FILE+sdc=FILE" merges the
#                       JSON object FILE of the staged tree into the candidate's config.json (lists of objects and a "meta"
#                       block, which K=V cannot carry; its "//" key is not copied) and appends the SDC; drv-json-frozen: a
#                       frozen key in the JSON is refused (FAIL, no LibreLane run); drv-json-badopt: an unknown "+opt=" FAILs
#   prep-id-swapped     (W6-F1c item 2) prep on a harden.sh stage whose DESIGN_ID is the half-swapped 0xA23F3170: FAIL on
#                       the design ID; prep-id-ok: the same stage with 0x3170A23F passes the ID check (stops at the fetch,
#                       a stub git: no network)
#   prep-chip-otherbus  (W6-F1d item 1) prep on a stage whose chip's ID mux select is an internal bus bit (blind case
#                       W6-E part 3 I20): FAIL on the design ID, READ 0x38/0x39 not decided by the address
#   gate-job-steps      (W6-F1d item 2) the gate step gives gate_b --product the job's whole step list (--job-steps)
#   gltest-run-netlist  (W6-F1d item 2) in a job with gds, gltest walks the run's own tt_submission netlist, not
#                       HJ_GL_NETLIST (FAIL when that netlist walks another ID); gltest-alone-netlist: without gds in the
#                       job, HJ_GL_NETLIST is the netlist as before (OK)
#   gl-walk-disagrees   (W6-F1c item 7) gltest on blind case H30's stage (P-A23E, DESIGN_ID 0x3170A23E) with a stub make
#                       whose chip walks 0x3170A23F: FAIL "identity walk read 0x3170A23F, expected design ID 0x3170A23E",
#                       the simulation given EXPECT_DESIGN_ID = DESIGN_ID; gl-walk-override: HJ_GL_EXPECT=0x3170A23F is
#                       refused (FAIL, no simulation); gl-walk-agrees: P view, 0x3170A23F, walk 0x3170A23F: OK
#   gl-clock-25/-20     (W6-F3 step 1) gltest gives the simulation CLK_NS = the staged config's CLOCK_PERIOD (25 / 20) and
#                       ends its line "clk_ns=<n>"; gl-clock-frac: CLOCK_PERIOD 25.5 FAILs before any simulation
#   usage: tools/hostguard/hostguard.sh bash env/harden/test-harden-job.sh
#   HARDEN_JOB_UNDER_TEST=<path>  run the cases against another copy (red checks)
# Each job run is bounded by `timeout 60` (rc 124 = the case FAILs). Prints PASS/FAIL per case and
# "HARDEN-JOB-TEST SUMMARY ok=N wrong=M"; exit 0 iff wrong=0.
set -uo pipefail
REPO=$(cd "$(dirname "$0")/../.." && pwd)
SUT=${HARDEN_JOB_UNDER_TEST:-$REPO/env/harden/harden-job.sh}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
TOP=tt_um_hgdfub_protoemu
ok=0 wrong=0
pass() { echo "PASS $1"; ok=$((ok + 1)); }
fail() { echo "FAIL $1: $2"; wrong=$((wrong + 1)); }

mkwork() { # case mode -> prints W
  local W=$T/$1/W
  mkdir -p "$W/src/env" "$W/proj/tt"
  cp "$REPO/env/versions.env" "$REPO/env/tt-fetch-pinned.sh" "$W/src/env/"
  echo 0x3170A23F > "$W/src/DESIGN_ID"; : > "$W/src/hj.env"
  echo "$2" > "$W/stub.mode"
  # LibreLane's deferred-error block as R0's gds.log has it (lines 38630-38640 of the pack's logs/gds.log)
  cat > "$W/stub-error.txt" <<'EOF'
[09:39:48] WARNING  klayout__drc_error__count not reported.          misc.py:102
                    KLayout.DRC may have been skipped.
[09:39:49] ERROR    The following error was encountered while    __main__.py:189
                    running the flow:
                    One or more deferred errors were
                    encountered:
                    Setup violations found in the following
                    corners:
                    * nom_slow_1p08V_125C
[09:39:49] ERROR    LibreLane will now quit.                     __main__.py:190
2026-12-01 09:39:49,511 - project    - ERROR    - harden failed
EOF
  cat > "$W/proj/tt/tt_tool.py" <<'EOF'
#!/usr/bin/env bash
# stub of tt-support-tools' tt_tool.py for test-harden-job.sh; runs with cwd = PROJ
mode=$(cat ../stub.mode)
case "$1" in
  --create-user-config) exit 0 ;;
  --harden) if [ "$mode" = harden_fail ]; then cat ../stub-error.txt; exit 1; fi; echo "stub harden ok"; exit 0 ;;
  --print-warnings|--print-stats|--print-cell-category) echo "stub $1"; exit 0 ;;
  --create-tt-submission)
    echo called > ../stub-submission-called
    case $mode in
      sub_fail) exit 3 ;;
      no_gds) exit 0 ;;
      *) mkdir -p tt_submission && echo gds > tt_submission/tt_um_hgdfub_protoemu.gds; exit 0 ;;
    esac ;;
esac
exit 9
EOF
  chmod +x "$W/proj/tt/tt_tool.py"
  echo "$W"
}
run_job() { # W step -> output in $W/job.out, rc in $W/job.rc
  local rc=0
  (cd "$1/src" && BMSYNTH_LABEL=protoemu.bmsynth=test-harden-job timeout 60 bash "$SUT" "$2") > "$1/job.out" 2>&1 || rc=$?
  echo $rc > "$1/job.rc"
}
check() { # name W pattern-in-step-line [extra-condition-text extra-condition-rc]
  local name=$1 W=$2 pat=$3 line rc
  rc=$(cat "$W/job.rc")
  line=$(grep -E '^HJ (gds|precheck) (OK|FAIL)' "$W/job.out" | tail -n 1)
  if [ "$rc" = 124 ]; then fail "$name" "job hit the 60 s bound"; return 1; fi
  if grep -qE -- "$pat" <<<"$line"; then return 0; fi
  fail "$name" "step line '$(cut -c1-300 <<<"$line")' does not match '$pat'"; return 1
}

W=$(mkwork gds-harden-fails harden_fail); run_job "$W" gds
if check gds-harden-fails "$W" '^HJ gds FAIL harden_rc=1 .*submission_rc=skipped .*Setup violations found in the following corners: \* nom_slow_1p08V_125C'; then
  if grep -qx 'submission_rc=skipped' "$W/logs/gds.env" 2>/dev/null && [ ! -e "$W/stub-submission-called" ]; then pass gds-harden-fails
  else fail gds-harden-fails "gds.env: $(tr '\n' ' ' < "$W/logs/gds.env" 2>/dev/null); submission called: $([ -e "$W/stub-submission-called" ] && echo yes || echo no)"; fi
fi
W=$(mkwork gds-ok ok); run_job "$W" gds
check gds-ok "$W" '^HJ gds OK harden_rc=0 harden_wall_s=[0-9]+ submission_rc=0 gds_wall_s=[0-9]+' && pass gds-ok
W=$(mkwork gds-submission-fails sub_fail); run_job "$W" gds
check gds-submission-fails "$W" '^HJ gds FAIL harden_rc=0 .*submission_rc=3 ' && pass gds-submission-fails
W=$(mkwork gds-no-gds no_gds); run_job "$W" gds
check gds-no-gds "$W" "^HJ gds FAIL harden_rc=0 .*submission_rc=0 .*no tt_submission/$TOP\\.gds" && pass gds-no-gds
W=$(mkwork precheck-no-gds ok); run_job "$W" precheck
check precheck-no-gds "$W" "^HJ precheck FAIL no tt_submission/$TOP\\.gds" && pass precheck-no-gds

# drv-timing: the drv step must print, per candidate, the setup/hold/DRV metrics of the LAST STA step it reached, one line
# per corner (W6-F2 (A): the gain run to OpenROAD.STAPostPNR is judged on them; the job's pack does not carry drv-*).
# Stub `python -m librelane` writes R0's STAPostPNR checks.rpt per corner and a state_out.json whose metrics are R0's
# final metrics (docs/plans/w6-f2/r0/key/), plus an earlier STAMidPNR-3 with a different typ WS that must not be used.
W=$(mkwork drv-timing ok)
mkdir -p "$W/src/tools/gates" "$W/src/env/harden" "$W/proj/src" "$W/bin" "$W/fix"
cp "$REPO/tools/gates/checks_rpt.py" "$W/src/tools/gates/"
# W6-F3 round 2 (2026-12-03): the drv step now also runs env/harden/drv_route.py and tools/gates/density.py per candidate
# and fails when the report cannot be made, so the staged tree of this case carries them as harden.sh stages them (fixture
# only; the expected lines are unchanged; without them this case FAILs: raw/r2/harden-job-test-green-20261203T090517Z.txt)
cp "$REPO/tools/gates/density.py" "$W/src/tools/gates/"; cp "$REPO/env/harden/drv_route.py" "$W/src/env/harden/"
echo '{"DESIGN_NAME": "tt_um_hgdfub_protoemu"}' > "$W/proj/src/config.json"
K=$REPO/docs/plans/w6-f2/r0/key
for c in nom_fast_1p32V_m40C nom_slow_1p08V_125C nom_typ_1p20V_25C; do cp "$K/stapostpnr-$c-checks.rpt" "$W/fix/$c-checks.rpt"; done
python3 -c 'import json, sys; json.dump({"metrics": json.load(open(sys.argv[1]))}, open(sys.argv[2], "w"))' "$K/metrics.json" "$W/fix/state_out.json"
cat > "$W/bin/python" <<EOF
#!/usr/bin/env bash
if [ "\${1:-}" = -m ] && [ "\${2:-}" = librelane ]; then
  m=runs/wokwi/43-openroad-stamidpnr-3; mkdir -p "\$m"; echo '{"timing__setup__ws__corner:nom_typ_1p20V_25C": 6.60604}' > "\$m/or_metrics_out.json"
  r=runs/wokwi/55-openroad-stapostpnr
  for c in nom_fast_1p32V_m40C nom_slow_1p08V_125C nom_typ_1p20V_25C; do mkdir -p "\$r/\$c"; cp "$W/fix/\$c-checks.rpt" "\$r/\$c/checks.rpt"; done
  cp "$W/fix/state_out.json" "\$r/state_out.json"; echo "stub librelane \$*"; exit 0
fi
exec python3 "\$@"
EOF
chmod +x "$W/bin/python"
printf "export HJ_DRV_TO='OpenROAD.STAPostPNR'\nexport HJ_DRV_CANDIDATES='base;c1:DESIGN_REPAIR_MAX_SLEW_PCT=40'\n" > "$W/src/hj.env"
rc=0; (cd "$W/src" && PATH="$W/bin:$PATH" PDK_ROOT=/nonexistent BMSYNTH_LABEL=protoemu.bmsynth=test-harden-job timeout 60 bash "$SUT" drv) > "$W/job.out" 2>&1 || rc=$?
want=("^HJ drv base TIMING step=55-openroad-stapostpnr corner=nom_slow_1p08V_125C setup_ws=-9\\.266627 setup_tns=-6337\\.412 setup_vio=1632 hold_ws=0\\.617368 hold_vio=0 max_slew_vio=259 max_cap_vio=26\$"
      "^HJ drv base TIMING step=55-openroad-stapostpnr corner=nom_fast_1p32V_m40C setup_ws=7\\.976763 "
      "^HJ drv c1 TIMING step=55-openroad-stapostpnr corner=nom_typ_1p20V_25C setup_ws=1\\.701679 "
      "^HJ drv OK 2 candidate\\(s\\) ran to OpenROAD\\.STAPostPNR")
miss=""; for p in "${want[@]}"; do grep -qE -- "$p" "$W/job.out" || miss+=" [$p]"; done
grep -q '"DESIGN_REPAIR_MAX_SLEW_PCT": 40' "$W/drv-c1/src/config.json" 2>/dev/null || miss+=" [drv-c1 config has DESIGN_REPAIR_MAX_SLEW_PCT 40]"
[ "$(grep -c ' TIMING .*setup_ws=6\.60604' "$W/job.out")" = 0 ] || miss+=" [a TIMING line from the earlier STAMidPNR-3]"
if [ "$rc" = 124 ]; then fail drv-timing "job hit the 60 s bound"
elif [ -z "$miss" ]; then pass drv-timing
else fail drv-timing "rc=$rc; missing:$miss; HJ drv lines: $(grep '^HJ drv' "$W/job.out" | cut -c1-200 | tr '\n' '|')"; fi


# drv-route (W6-F3 round 2, 2026-12-03; written before the change): per candidate the drv step must also print the routing
# report of env/harden/drv_route.py (global-routing overflow per layer, detailed-routing passes, DRC markers by macro frame,
# antenna, LVS) as "HJ drv <tag> ROUTE ..." lines, D from tools/gates/density.py on the last state's metrics as
# "HJ drv <tag> D ...", and leave gzip copies of the routing logs and DRC reports in the job's log folder (the pack carries
# them). Stub librelane lays out A3 round 1's own routing files (docs/plans/w6-f3/a3/post/routing, the round's resolved.json
# with this repository's LEF paths, its metrics after 62-magic-drc as the last state): expected numbers from round 1's
# README section 2 (overflow 831, 39 -> 97 -> 175, all over core.rec_sram) and D 48.74 %.
W=$(mkwork drv-route ok)
mkdir -p "$W/src/tools/gates" "$W/src/env/harden" "$W/proj/src" "$W/bin" "$W/fix/run/39-openroad-globalrouting" "$W/fix/run/44-openroad-detailedrouting" "$W/fix/run/62-magic-drc"
cp "$REPO/tools/gates/checks_rpt.py" "$REPO/tools/gates/density.py" "$W/src/tools/gates/"
cp "$REPO/env/harden/drv_route.py" "$W/src/env/harden/" 2>/dev/null
echo '{"DESIGN_NAME": "tt_um_hgdfub_protoemu"}' > "$W/proj/src/config.json"
RT=$REPO/docs/plans/w6-f3/a3/post/routing
zcat "$RT/39-openroad-globalrouting__openroad-globalrouting.log.gz" > "$W/fix/run/39-openroad-globalrouting/openroad-globalrouting.log"
zcat "$RT/44-openroad-detailedrouting__openroad-detailedrouting.log.gz" > "$W/fix/run/44-openroad-detailedrouting/openroad-detailedrouting.log"
for k in 0 1 2; do mkdir -p "$W/fix/run/44-openroad-detailedrouting/drt-run-$k"; zcat "$RT/44-openroad-detailedrouting__drt-run-${k}__$TOP.drc.gz" > "$W/fix/run/44-openroad-detailedrouting/drt-run-$k/$TOP.drc"; done
zcat "$RT/44-openroad-detailedrouting__$TOP.drc.gz" > "$W/fix/run/44-openroad-detailedrouting/$TOP.drc"
python3 - "$REPO" "$W/fix/run" <<'EOF'
import json, os, sys
repo, run = sys.argv[1:3]
a3 = os.path.join(repo, "docs/plans/w6-f3/a3/key")
cfg = json.load(open(os.path.join(a3, "resolved.json")))
for n, m in cfg["MACROS"].items():
    m["lef"] = [os.path.join(repo, "probe/sram/macros", n, n + ".lef")]
json.dump(cfg, open(os.path.join(run, "resolved.json"), "w"))
m = {"metrics": json.load(open(os.path.join(a3, "metrics-after-62-magic-drc.json")))}
json.dump(m, open(os.path.join(run, "62-magic-drc/state_out.json"), "w"))
# round 1's STAPostPNR checks per corner (the drv step's CHECKS and TIMING lines need an STA step)
sta = os.path.join(run, "55-openroad-stapostpnr")
for c in ("nom_fast_1p32V_m40C", "nom_slow_1p08V_125C", "nom_typ_1p20V_25C"):
    os.makedirs(os.path.join(sta, c))
    open(os.path.join(sta, c, "checks.rpt"), "w").write(open(os.path.join(a3, f"stapostpnr-{c}-checks.rpt")).read())
json.dump(m, open(os.path.join(sta, "state_out.json"), "w"))
EOF
cat > "$W/bin/python" <<EOF
#!/usr/bin/env bash
if [ "\${1:-}" = -m ] && [ "\${2:-}" = librelane ]; then
  mkdir -p runs/wokwi && cp -r "$W/fix/run/." runs/wokwi/; echo "stub librelane \$*"; exit 0
fi
exec python3 "\$@"
EOF
chmod +x "$W/bin/python"
printf "export HJ_DRV_TO='OpenROAD.STAPostPNR'\nexport HJ_DRV_CANDIDATES='c1:GRT_ADJUSTMENT=0.15'\n" > "$W/src/hj.env"
rc=0; (cd "$W/src" && PATH="$W/bin:$PATH" PDK_ROOT=/nonexistent BMSYNTH_LABEL=protoemu.bmsynth=test-harden-job timeout 60 bash "$SUT" drv) > "$W/job.out" 2>&1 || rc=$?
want=("^HJ drv c1 ROUTE grt step=39-openroad-globalrouting allow_congestion=yes adjustment_pct=30 overflow_total=831 Metal2=70\\.06%/15 Metal3=80\\.13%/803 Metal4=21\\.49%/13 "
      "^HJ drv c1 ROUTE drt pass=2 start=191 end=175 last_iter=64\$"
      "^HJ drv c1 ROUTE drt end passes=3 violations=175 "
      "^HJ drv c1 ROUTE drc file=tt_um_hgdfub_protoemu\\.drc markers=175 where=core\\.rec_sram:175 "
      "^HJ drv c1 ROUTE state step=62-magic-drc "
      "^HJ drv c1 D = 48\\.74%"
      "^HJ drv OK 1 candidate\\(s\\) ran to OpenROAD\\.STAPostPNR")
miss=""; for p in "${want[@]}"; do grep -qE -- "$p" "$W/job.out" || miss+=" [$p]"; done
for f in drv-c1-39-openroad-globalrouting.log.gz drv-c1-44-openroad-detailedrouting.log.gz drv-c1-44-final.drc.gz drv-c1-44-drt-run-0.drc.gz; do
  [ -s "$W/logs/$f" ] || miss+=" [copy $f in the job's log folder]"
done
grep -q '"GRT_ADJUSTMENT": 0.15' "$W/drv-c1/src/config.json" 2>/dev/null || miss+=" [drv-c1 config has GRT_ADJUSTMENT 0.15]"
if [ "$rc" = 124 ]; then fail drv-route "job hit the 60 s bound"
elif [ -z "$miss" ]; then pass drv-route
else fail drv-route "rc=$rc; missing:$miss; HJ drv lines: $(grep '^HJ drv' "$W/job.out" | cut -c1-160 | tr '\n' '|')"; fi

# drv-probe (W6-F3 round 2 part 2, 2026-12-05; written before the change): with HJ_DRV_PROBE (a Tcl file of the staged
# tree) the drv step must run it with `openroad -no_init -exit` in the LibreLane image, read-only, on the candidate's newest
# database (the highest-numbered step folder holding <top>.odb; here 43- over 39-), with PROBE_ODB and PROBE_DRIVERS
# (= HJ_DRV_PROBE_DRIVERS) set; keep the whole output as logs/drv-<tag>-probe.txt and relay its "PROBE far|drv|summary|END"
# lines as "HJ drv <tag> PROBE ..." (not the per-pin "PROBE pin=" lines). A probe whose output has no "PROBE END" line must
# fail the step (drv-probe-noend). The stub docker prints canned probe lines only for the expected arguments.
probe_case() { # name mode(ok|noend) -> W
  local W; W=$(mkwork "$1" ok)
  mkdir -p "$W/src/tools/gates" "$W/src/env/harden" "$W/proj/src" "$W/bin" "$W/fix/run/39-openroad-globalrouting" "$W/fix/run/43-openroad-repairantennas" "$W/fix/run/44-openroad-stamidpnr-3"
  cp "$REPO/tools/gates/checks_rpt.py" "$REPO/tools/gates/density.py" "$W/src/tools/gates/"
  cp "$REPO/env/harden/drv_route.py" "$W/src/env/harden/" 2>/dev/null
  echo '# stub probe script (test-harden-job.sh)' > "$W/src/env/harden/drv_probe.tcl"
  echo '{"DESIGN_NAME": "tt_um_hgdfub_protoemu"}' > "$W/proj/src/config.json"
  echo odb39 > "$W/fix/run/39-openroad-globalrouting/$TOP.odb"; echo odb43 > "$W/fix/run/43-openroad-repairantennas/$TOP.odb"
  cp "$REPO/docs/plans/w6-f2/r0/key/stapostpnr-nom_typ_1p20V_25C-checks.rpt" "$W/fix/run/44-openroad-stamidpnr-3/checks.rpt"
  echo '{"timing__setup__ws__corner:nom_typ_1p20V_25C": 9.5}' > "$W/fix/run/44-openroad-stamidpnr-3/or_metrics_out.json"
  python3 -c 'import json, sys; json.dump({"metrics": json.load(open(sys.argv[1]))}, open(sys.argv[2], "w"))' \
    "$REPO/docs/plans/w6-f3/a3/key/metrics-after-62-magic-drc.json" "$W/fix/run/43-openroad-repairantennas/state_out.json"
  echo "$2" > "$W/probe.mode"
  cat > "$W/bin/python" <<EOF
#!/usr/bin/env bash
if [ "\${1:-}" = -m ] && [ "\${2:-}" = librelane ]; then
  mkdir -p runs/wokwi && cp -r "$W/fix/run/." runs/wokwi/; echo "stub librelane \$*"; exit 0
fi
exec python3 "\$@"
EOF
  cat > "$W/bin/docker" <<EOF
#!/usr/bin/env bash
# stub docker (test-harden-job.sh drv-probe): canned probe output for the expected run arguments only
echo "\$*" >> "$W/docker-args.txt"
a=" \$* "
want_odb="-e PROBE_ODB=$W/drv-c1/runs/wokwi/43-openroad-repairantennas/$TOP.odb "
if [ "\${1:-}" = run ] && [[ \$a == *"\$want_odb"* ]] && [[ \$a == *" -e PROBE_DRIVERS=_31365_ "* ]] \\
   && [[ \$a == *" openroad -no_init -exit $W/src/env/harden/drv_probe.tcl "* ]] && [[ \$a == *" --label "* ]]; then
  echo "PROBE pin=core.prog_sram_1/A_DIN[0] driver=_40001_/X(sg13cmos5l_buf_2) dist_um=12.0 sinks=1 net=n1"
  echo "PROBE pin=core.prog_sram_0/A_DIN[14] driver=_34475_/Y(sg13cmos5l_nor2_1) dist_um=99.2 sinks=1 net=n2"
  echo "PROBE far pin=core.prog_sram_0/A_DIN[14] driver=_34475_/Y(sg13cmos5l_nor2_1) dist_um=99.2 sinks=1 net=n2"
  echo "PROBE drv inst=_31365_(sg13cmos5l_a221oi_1) net=_03737_ sinks=4 hpwl_um=306.7 max_dist_um=290.1 sink_masters=sg13cmos5l_nor2_1:4"
  echo "PROBE summary pins=2 dist_gt60=1 dist_gt100=0 dist_gt200=0 far_masters=sg13cmos5l_nor2_1:1 errors=0"
  [ "\$(cat "$W/probe.mode")" = noend ] || echo "PROBE END pins=2"
  exit 0
fi
echo "stub docker: unexpected arguments: \$*" >&2; exit 3
EOF
  chmod +x "$W/bin/python" "$W/bin/docker"
  printf "export HJ_DRV_TO='OpenROAD.STAMidPNR-3'\nexport HJ_DRV_CANDIDATES='c1:GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH=200'\nexport HJ_DRV_PROBE='env/harden/drv_probe.tcl'\nexport HJ_DRV_PROBE_DRIVERS='_31365_'\n" > "$W/src/hj.env"
  local rc=0
  (cd "$W/src" && PATH="$W/bin:$PATH" PDK_ROOT=/nonexistent BMSYNTH_LABEL=protoemu.bmsynth=test-harden-job timeout 60 bash "$SUT" drv) > "$W/job.out" 2>&1 || rc=$?
  echo $rc > "$W/job.rc"
  echo "$W"
}
W=$(probe_case drv-probe ok)
want=("^HJ drv c1 PROBE far pin=core\\.prog_sram_0/A_DIN\\[14\\] driver=_34475_/Y\\(sg13cmos5l_nor2_1\\) dist_um=99\\.2 sinks=1 "
      "^HJ drv c1 PROBE drv inst=_31365_\\(sg13cmos5l_a221oi_1\\) net=_03737_ sinks=4 "
      "^HJ drv c1 PROBE summary pins=2 dist_gt60=1 "
      "^HJ drv c1 PROBE END pins=2\$"
      "^HJ drv OK 1 candidate\\(s\\) ran to OpenROAD\\.STAMidPNR-3")
miss=""; for p in "${want[@]}"; do grep -qE -- "$p" "$W/job.out" || miss+=" [$p]"; done
grep -q '^PROBE pin=core.prog_sram_1/A_DIN\[0\] ' "$W/logs/drv-c1-probe.txt" 2>/dev/null || miss+=" [logs/drv-c1-probe.txt with the per-pin lines]"
grep -q '^HJ drv c1 PROBE pin=' "$W/job.out" && miss+=" [per-pin PROBE lines relayed]"
grep -q ' -v [^ ]*:ro ' "$W/docker-args.txt" 2>/dev/null || miss+=" [the probe container mounts the work folder read-only]"
if [ "$(cat "$W/job.rc")" = 124 ]; then fail drv-probe "job hit the 60 s bound"
elif [ -z "$miss" ]; then pass drv-probe
else fail drv-probe "rc=$(cat "$W/job.rc"); missing:$miss; HJ drv lines: $(grep '^HJ drv' "$W/job.out" | cut -c1-160 | tr '\n' '|')"; fi
W=$(probe_case drv-probe-noend noend)
if [ "$(cat "$W/job.rc")" = 124 ]; then fail drv-probe-noend "job hit the 60 s bound"
elif grep -qE '^HJ drv FAIL ' "$W/job.out" && grep -qE '^HJ drv c1: probe .*no PROBE END' "$W/job.out"; then pass drv-probe-noend
else fail drv-probe-noend "rc=$(cat "$W/job.rc"); want 'HJ drv FAIL' and 'HJ drv c1: probe ... no PROBE END'; HJ drv lines: $(grep '^HJ drv' "$W/job.out" | cut -c1-160 | tr '\n' '|')"; fi


# drv-json*: W6-F3 round 2 part 2 (2026-12-05, MAIN-NOTE-20261205 item 2 (b); written before the change). The ECO-buffer
# candidate needs config values the K=V list cannot carry (INSERT_ECO_BUFFERS is a list of objects; the flow change is a
# "meta" block), so a candidate may name a JSON object file of the staged tree with "+json=FILE": its keys are merged into
# the candidate's config.json after the K=V edits, each refused like K=V when it matches FROZEN_RX; its "//" comment key is
# not copied. "+json=" and "+sdc=" may come in either order; any other "+opt=" fails the step.
json_case() { # name candidate patch-json -> W
  local W; W=$(mkwork "$1" ok)
  mkdir -p "$W/src/tools/gates" "$W/src/env/harden" "$W/src/inputs" "$W/proj/src" "$W/bin" "$W/fix/run/43-openroad-repairantennas" "$W/fix/run/44-openroad-stamidpnr-3"
  cp "$REPO/tools/gates/checks_rpt.py" "$REPO/tools/gates/density.py" "$W/src/tools/gates/"
  cp "$REPO/env/harden/drv_route.py" "$W/src/env/harden/" 2>/dev/null
  echo '{"//": "base comment", "DESIGN_NAME": "tt_um_hgdfub_protoemu", "GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH": 0}' > "$W/proj/src/config.json"
  echo 'create_clock [get_ports clk] -name clk -period 25.0' > "$W/proj/src/protoemu.sdc"
  echo '# extra-sdc-line (test-harden-job.sh drv-json)' > "$W/src/inputs/extra.sdc"
  printf '%s\n' "$3" > "$W/src/inputs/eco.json"
  echo odb43 > "$W/fix/run/43-openroad-repairantennas/$TOP.odb"
  cp "$REPO/docs/plans/w6-f2/r0/key/stapostpnr-nom_typ_1p20V_25C-checks.rpt" "$W/fix/run/44-openroad-stamidpnr-3/checks.rpt"
  echo '{"timing__setup__ws__corner:nom_typ_1p20V_25C": 9.5}' > "$W/fix/run/44-openroad-stamidpnr-3/or_metrics_out.json"
  python3 -c 'import json, sys; json.dump({"metrics": json.load(open(sys.argv[1]))}, open(sys.argv[2], "w"))' \
    "$REPO/docs/plans/w6-f3/a3/key/metrics-after-62-magic-drc.json" "$W/fix/run/43-openroad-repairantennas/state_out.json"
  cat > "$W/bin/python" <<EOF
#!/usr/bin/env bash
if [ "\${1:-}" = -m ] && [ "\${2:-}" = librelane ]; then
  echo ran >> "$W/librelane-runs.txt"
  mkdir -p runs/wokwi && cp -r "$W/fix/run/." runs/wokwi/; echo "stub librelane \$*"; exit 0
fi
exec python3 "\$@"
EOF
  chmod +x "$W/bin/python"
  printf "export HJ_DRV_TO='OpenROAD.STAMidPNR-3'\nexport HJ_DRV_CANDIDATES='%s'\n" "$2" > "$W/src/hj.env"
  local rc=0
  (cd "$W/src" && PATH="$W/bin:$PATH" PDK_ROOT=/nonexistent BMSYNTH_LABEL=protoemu.bmsynth=test-harden-job timeout 60 bash "$SUT" drv) > "$W/job.out" 2>&1 || rc=$?
  echo $rc > "$W/job.rc"
  echo "$W"
}
ECO='{"//": "patch comment", "meta": {"version": 1, "flow": "Classic", "substituting_steps": {"+OpenROAD.RepairDesignPostGRT": "Odb.InsertECOBuffers"}}, "INSERT_ECO_BUFFERS": [{"target": "core.prog_sram_0/A_DIN[14]", "buffer": "sg13cmos5l_buf_2", "placement": [233.18, 136.68]}]}'
W=$(json_case drv-json 'c1:GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH=200+json=inputs/eco.json+sdc=inputs/extra.sdc' "$ECO")
C=$W/drv-c1/src/config.json
miss=""
grep -qE '^HJ drv OK 1 candidate\(s\) ran to OpenROAD\.STAMidPNR-3' "$W/job.out" || miss+=" [HJ drv OK]"
python3 - "$C" <<'EOF' || miss+=" [merged config: $(python3 - "$C" 2>&1 <<'EOG' | tail -n 1
import json, sys; print(json.dumps(json.load(open(sys.argv[1])))[:300])
EOG
)]"
import json, sys
c = json.load(open(sys.argv[1]))
m = c.get("meta") or {}
ok = (m.get("flow") == "Classic" and m.get("substituting_steps") == {"+OpenROAD.RepairDesignPostGRT": "Odb.InsertECOBuffers"}
      and c.get("INSERT_ECO_BUFFERS") == [{"target": "core.prog_sram_0/A_DIN[14]", "buffer": "sg13cmos5l_buf_2",
                                          "placement": [233.18, 136.68]}]
      and c.get("GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH") == 200 and c.get("//") == "base comment")
sys.exit(0 if ok else 1)
EOF
grep -q 'extra-sdc-line' "$W/drv-c1/src/protoemu.sdc" 2>/dev/null || miss+=" [the +sdc file appended to protoemu.sdc]"
grep -q 'INSERT_ECO_BUFFERS' "$W/logs/drv-c1-config.txt" 2>/dev/null || miss+=" [logs/drv-c1-config.txt names the merged keys]"
if [ "$(cat "$W/job.rc")" = 124 ]; then fail drv-json "job hit the 60 s bound"
elif [ -z "$miss" ]; then pass drv-json
else fail drv-json "rc=$(cat "$W/job.rc"); missing:$miss; HJ drv lines: $(grep '^HJ drv' "$W/job.out" | cut -c1-160 | tr '\n' '|')"; fi
W=$(json_case drv-json-frozen 'c1:GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH=200+json=inputs/eco.json' '{"meta": {"version": 1, "flow": "Classic"}, "MACROS": {}}')
if [ "$(cat "$W/job.rc")" = 124 ]; then fail drv-json-frozen "job hit the 60 s bound"
elif grep -qE '^HJ drv FAIL ' "$W/job.out" && grep -qE '^HJ drv c1: json patch refused: .*MACROS' "$W/job.out" && [ ! -s "$W/librelane-runs.txt" ]; then pass drv-json-frozen
else fail drv-json-frozen "rc=$(cat "$W/job.rc"); want 'HJ drv FAIL', 'HJ drv c1: json patch refused: ...MACROS' and no LibreLane run; HJ drv lines: $(grep '^HJ drv' "$W/job.out" | cut -c1-160 | tr '\n' '|')"; fi
W=$(json_case drv-json-badopt 'c1:GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH=200+jsn=inputs/eco.json' "$ECO")
if [ "$(cat "$W/job.rc")" = 124 ]; then fail drv-json-badopt "job hit the 60 s bound"
elif grep -qE '^HJ drv FAIL ' "$W/job.out" && grep -qE "^HJ drv candidate .*unknown option \+jsn=" "$W/job.out" && [ ! -s "$W/librelane-runs.txt" ]; then pass drv-json-badopt
else fail drv-json-badopt "rc=$(cat "$W/job.rc"); want 'HJ drv FAIL', 'HJ drv candidate ... unknown option +jsn=' and no LibreLane run; HJ drv lines: $(grep '^HJ drv' "$W/job.out" | cut -c1-160 | tr '\n' '|')"; fi

# prep-id-*: W6-F1c item 2 (2026-12-02, ruling W6-30; written before the change): the job's prep checks DESIGN_ID against
# the chip by the same rule as harden.sh (the ID as READ returns it, ID_H at 0x38 and ID_L at 0x39; blind case W6-E H03).
# A stage made by harden.sh --stage-only from the P view, then DESIGN_ID rewritten (SHA256SUMS re-made, so only the ID
# check can object): the half-swapped 0xA23F3170 must FAIL prep on the design ID; the unedited 0x3170A23F must pass that
# check and stop at the fetch, which a stub git on PATH makes fail (no network from this host).
VIEW=$REPO/docs/plans/w6-f2/r0-input/P/protoemu_chip.v
prep_case() { # name design-id [chip view] -> runs prep, output in $T/<name>/job.out (W6-F1d: optional staged chip)
  local W=$T/$1 rc=0
  mkdir -p "$W/bin"
  printf '#!/bin/sh\necho "stub git (test-harden-job.sh): no network" >&2\nexit 97\n' > "$W/bin/git"; chmod +x "$W/bin/git"
  if ! bash "$REPO/env/harden/harden.sh" --pin 7a004fa --name t --limit 60 --steps prep --stage-only --view "$VIEW" \
       --design-id 0x3170A23F --out "$W" > "$W/stage.out" 2>&1; then echo "staging failed: $(tail -n 1 "$W/stage.out")" > "$W/job.out"; echo 90 > "$W/job.rc"; return; fi
  echo "$2" > "$W/stage/DESIGN_ID"
  [ -n "${3:-}" ] && cp "$3" "$W/stage/tt/src/protoemu_chip.v"   # W6-F1d item 1: another chip in the stage
  cp "$(dirname "$SUT")/design-id.sh" "$W/stage/env/harden/" 2>/dev/null || true   # the helper next to the job under test
  (cd "$W/stage" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
  (cd "$W/stage" && PATH="$W/bin:$PATH" BMSYNTH_LABEL=protoemu.bmsynth=test-harden-job timeout 60 bash "$SUT" prep) > "$W/job.out" 2>&1 || rc=$?
  echo $rc > "$W/job.rc"
}
prep_case prep-id-swapped 0xA23F3170
line=$(grep -E '^HJ prep (OK|FAIL)' "$T/prep-id-swapped/job.out" | tail -n 1)
if grep -qE '^HJ prep FAIL tt/src/protoemu_chip.v does not carry design ID 0xA23F3170 ' <<<"$line"; then pass prep-id-swapped
else fail prep-id-swapped "rc=$(cat "$T/prep-id-swapped/job.rc"); prep line '$(cut -c1-300 <<<"$line")'; $(tail -n 1 "$T/prep-id-swapped/job.out")"; fi
prep_case prep-id-ok 0x3170A23F
line=$(grep -E '^HJ prep (OK|FAIL)' "$T/prep-id-ok/job.out" | tail -n 1)
if grep -qE '^HJ prep FAIL fetch of the pinned template' <<<"$line"; then pass prep-id-ok
else fail prep-id-ok "rc=$(cat "$T/prep-id-ok/job.rc"); prep line '$(cut -c1-300 <<<"$line")'; $(tail -n 1 "$T/prep-id-ok/job.out")"; fi

# prep-chip-otherbus: W6-F1d item 1 (2026-12-02, ruling W6-33 (2); written before the change; blind case W6-E part 3 I20):
# prep applies the same READ rule as harden.sh (env/harden/design-id.sh): a staged chip (SHA256SUMS re-made) whose
# ID mux takes its select from an internal bus (_13289 = _42[0:0], not the READ address) must FAIL prep on the design ID.
awk '$0 == "    assign _13289 = _4858[0:0];" { print "    assign _13289 = _42[0:0];"; n++; next } { print } END { exit n != 1 }' "$VIEW" > "$T/otherbus.v" \
  || fail setup-otherbus "the select line is not in the P view exactly once"
prep_case prep-chip-otherbus 0x3170A23F "$T/otherbus.v"
line=$(grep -E '^HJ prep (OK|FAIL)' "$T/prep-chip-otherbus/job.out" | tail -n 1)
if grep -qE '^HJ prep FAIL tt/src/protoemu_chip.v does not carry design ID 0x3170A23F .*READ 0x3[89]' <<<"$line"; then pass prep-chip-otherbus
else fail prep-chip-otherbus "rc=$(cat "$T/prep-chip-otherbus/job.rc"); prep line '$(cut -c1-300 <<<"$line")'; $(tail -n 1 "$T/prep-chip-otherbus/job.out")"; fi

# gl-walk-*: W6-F1c item 7 (2026-12-02, ruling W6-30; written before the change): the chip holds its design ID twice, the
# READ 0x38-0x39 constants (checked by harden.sh and prep) and the O7 identity-walk bits (isa §9.14 (C): "the same constant
# READ returns at 0x38-0x39"); only a simulation reads the walk. The job's gltest must run test/tt/gl with EXPECT_DESIGN_ID
# = the staged DESIGN_ID, with no way to override it, so a chip whose two copies disagree goes red there. Input: blind case
# W6-E H30's view docs/plans/w6-e-f1/cases/view/P-A23E.v (READ copy edited to 0x3170A23E; its walk still answers 0x3170A23F,
# measured by W6-E gl2 G07/G08), staged by harden.sh with --design-id 0x3170A23E as H30 does. A stub `make` stands in for
# the simulator: it answers the walk value written in the stub netlist ("// WALK 0x..."), judged like test_protoemu_gl.py,
# and records the EXPECT_DESIGN_ID it was given.
A23E=$REPO/docs/plans/w6-e-f1/cases/view/P-A23E.v
gl_case() { # name view design-id walk [extra harden.sh args] -> runs gltest; $T/<name>/{job.out,job.rc,stub-make-calls.txt}
  local name=$1 view=$2 did=$3 walk=$4 W=$T/$1 rc=0; shift 4
  mkdir -p "$W/bin" "$W/proj/test"
  printf '// stub netlist (test-harden-job.sh)\n// WALK %s\n' "$walk" > "$W/stub.nl.v"
  cat > "$W/bin/make" <<'STUB'
#!/usr/bin/env bash
# stub of make in test/tt/gl (test-harden-job.sh): the chip answers the walk value of the stub netlist
echo "EXPECT_DESIGN_ID=${EXPECT_DESIGN_ID-unset} GATES=${GATES-unset}" >> ../../stub-make-calls.txt
walk=$(sed -n 's|^// WALK \(0x[0-9A-F]\{8\}\)$|\1|p' gate_level_netlist.v 2>/dev/null)
if [ -n "$walk" ] && [ "$walk" = "${EXPECT_DESIGN_ID-}" ]; then
  echo "GLSPEED mode=gl cycles=1 wall_s=1.00 cycles_per_s=1.0" > glspeed.txt
  echo '<testsuites><testsuite><testcase name="test_identity_walk"/></testsuite></testsuites>' > results.xml
  echo "** TESTS=1 PASS=1 FAIL=0 SKIP=0 **"; exit 0
fi
echo "AssertionError: identity walk read ${walk:-none}, expected design ID ${EXPECT_DESIGN_ID-unset}"
echo '<testsuites><testsuite><testcase name="test_identity_walk"><failure/></testcase></testsuite></testsuites>' > results.xml
echo "** TESTS=1 PASS=0 FAIL=1 SKIP=0 **"; exit 2
STUB
  chmod +x "$W/bin/make"
  if ! bash "$REPO/env/harden/harden.sh" --pin 7a004fa --name t --limit 60 --steps gltest --stage-only --view "$view" \
       --design-id "$did" --out "$W" --add "$W/stub.nl.v:nl/stub.nl.v" --set HJ_GL_NETLIST=nl/stub.nl.v "$@" > "$W/stage.out" 2>&1; then
    echo "staging failed: $(tail -n 1 "$W/stage.out")" > "$W/job.out"; echo 90 > "$W/job.rc"; return; fi
  (cd "$W/stage" && PATH="$W/bin:$PATH" BMSYNTH_LABEL=protoemu.bmsynth=test-harden-job timeout 60 bash "$SUT" gltest) > "$W/job.out" 2>&1 || rc=$?
  echo $rc > "$W/job.rc"
}
gl_check() { # name want-step-line-regex want-expect ("" = the simulation must not run at all)
  local W=$T/$1 line calls want=""
  line=$(grep -E '^HJ gltest (OK|FAIL)' "$W/job.out" | tail -n 1); calls=$(tr '\n' ' ' < "$W/stub-make-calls.txt" 2>/dev/null)
  [ -n "$3" ] && want="EXPECT_DESIGN_ID=$3 GATES=yes "
  if [ "$(cat "$W/job.rc")" = 124 ]; then fail "$1" "job hit the 60 s bound"
  elif grep -qE -- "$2" <<<"$line" && [ "$calls" = "$want" ]; then pass "$1"
  else fail "$1" "gltest line '$(cut -c1-300 <<<"$line")' (want /$2/); make calls: '$calls' (want '$want'); $(tail -n 1 "$W/job.out" | cut -c1-200)"; fi
}
gl_case gl-walk-disagrees "$A23E" 0x3170A23E 0x3170A23F
gl_check gl-walk-disagrees '^HJ gltest FAIL .*identity walk read 0x3170A23F, expected design ID 0x3170A23E' 0x3170A23E
# an HJ_GL_EXPECT that would make the same chip pass is refused before any simulation (the job used to honour it)
gl_case gl-walk-override "$A23E" 0x3170A23E 0x3170A23F --set HJ_GL_EXPECT=0x3170A23F
gl_check gl-walk-override '^HJ gltest FAIL .*HJ_GL_EXPECT' ""
gl_case gl-walk-agrees "$VIEW" 0x3170A23F 0x3170A23F
gl_check gl-walk-agrees '^HJ gltest OK make_rc=0 TESTS=1 PASS=1 FAIL=0 SKIP=0 xml_failures=0 xml_errors=0; GLSPEED' 0x3170A23F

# ---- W6-F1d item 2 (2026-12-02, ruling W6-33 (2); written before the change; blind cases W6-E part 3 K02-K04) ----
# gate-job-steps: the job's gate step hands gate_b --product the job's whole step list (--job-steps "STEP ..."), which
# gate_b judges (prep first, gds and gltest once, gltest after gds; tools/gates/tests/test_gate_b_product.py JobSteps).
# A stub tools/gates/gate_b.py in the fake ROOT records its arguments and prints G-B PASS.
W=$(mkwork gate-job-steps ok)
mkdir -p "$W/src/tools/gates"
cat > "$W/src/tools/gates/gate_b.py" <<'EOF'
import sys
open("../gate-args.txt", "w").write("\n".join(sys.argv[1:]) + "\n")
print("G-B PASS")
EOF
rc=0; (cd "$W/src" && BMSYNTH_LABEL=protoemu.bmsynth=test-harden-job timeout 60 bash "$SUT" pdnlog gate) > "$W/job.out" 2>&1 || rc=$?
got=$(awk 'p { print; exit } $0 == "--job-steps" { p = 1 }' "$W/gate-args.txt" 2>/dev/null)
if [ "$rc" = 124 ]; then fail gate-job-steps "job hit the 60 s bound"
elif grep -qx -- '--product' "$W/gate-args.txt" 2>/dev/null && [ "$got" = "pdnlog gate" ]; then pass gate-job-steps
else fail gate-job-steps "gate_b got '--job-steps ${got:-<none>}' (want 'pdnlog gate'): $(tr '\n' ' ' < "$W/gate-args.txt" 2>/dev/null | cut -c1-300)"; fi

# gltest-run-netlist: in a job that runs gds, gltest compares the identity walk on THAT run's netlist (tt_submission/<top>.v),
# never on HJ_GL_NETLIST: otherwise a product job could pass gltest on a supplied netlist of another chip while the
# hardened chip's walk copy disagrees with DESIGN_ID (the copy README section 9 says only gltest / glself compare). Stage:
# P view, DESIGN_ID 0x3170A23F, HJ_GL_NETLIST = a stub netlist walking 0x3170A23F (right); the stub tt_tool's submission
# writes tt_submission/<top>.v walking 0x3170A23E (wrong). gltest must FAIL on 0x3170A23E. Control gltest-alone-netlist:
# the same stage with steps "gltest" only (no gds in the job) still uses HJ_GL_NETLIST (OK), as gl-walk-agrees above.
gl_run_case() { # name steps -> $T/<name>/{job.out,job.rc,stub-make-calls.txt}
  local W=$T/$1 rc=0; shift
  mkdir -p "$W/bin" "$W/proj/test" "$W/proj/tt"
  printf '// stub netlist (test-harden-job.sh)\n// WALK 0x3170A23F\n' > "$W/stub.nl.v"
  cp "$T/gl-walk-agrees/bin/make" "$W/bin/make"
  cat > "$W/proj/tt/tt_tool.py" <<'EOF'
#!/usr/bin/env bash
# stub tt_tool.py (test-harden-job.sh gltest-run-netlist): the run's netlist walks 0x3170A23E
case "$1" in
  --create-user-config|--print-warnings|--print-stats|--print-cell-category) exit 0 ;;
  --harden) echo "stub harden ok"; exit 0 ;;
  --create-tt-submission) mkdir -p tt_submission && echo gds > tt_submission/tt_um_hgdfub_protoemu.gds \
    && printf '// stub run netlist\n// WALK 0x3170A23E\n' > tt_submission/tt_um_hgdfub_protoemu.v; exit 0 ;;
esac
exit 9
EOF
  chmod +x "$W/proj/tt/tt_tool.py"
  if ! bash "$REPO/env/harden/harden.sh" --pin 7a004fa --name t --limit 60 --steps "$*" --stage-only --view "$VIEW" \
       --design-id 0x3170A23F --out "$W" --add "$W/stub.nl.v:nl/stub.nl.v" --set HJ_GL_NETLIST=nl/stub.nl.v > "$W/stage.out" 2>&1; then
    echo "staging failed: $(tail -n 1 "$W/stage.out")" > "$W/job.out"; echo 90 > "$W/job.rc"; return; fi
  (cd "$W/stage" && PATH="$W/bin:$PATH" BMSYNTH_LABEL=protoemu.bmsynth=test-harden-job timeout 60 bash "$SUT" "$@") > "$W/job.out" 2>&1 || rc=$?
  echo $rc > "$W/job.rc"
}
if [ -x "$T/gl-walk-agrees/bin/make" ]; then
  gl_run_case gltest-run-netlist gds gltest
  gl_check gltest-run-netlist '^HJ gltest FAIL .*identity walk read 0x3170A23E, expected design ID 0x3170A23F' 0x3170A23F
  gl_run_case gltest-alone-netlist gltest
  gl_check gltest-alone-netlist '^HJ gltest OK make_rc=0 TESTS=1 PASS=1 FAIL=0 SKIP=0 xml_failures=0 xml_errors=0; GLSPEED' 0x3170A23F
else fail gltest-run-netlist "no stub make from gl-walk-agrees"; fail gltest-alone-netlist "no stub make from gl-walk-agrees"; fi

# ---- W6-F3 step 1 (2026-12-03, role 辛; written before the change) ----
# gl-clock-*: the job's gltest simulates the product at the clock period it is hardened at: CLK_NS (test/tt/gl/
# test_protoemu_gl.py, default 20) = CLOCK_PERIOD of the staged tt/harden/config.json, the file prep copies byte for byte
# into the run's src/ (tt/harden/set_clock.py switches it 20 <-> 25 together with the SDC and info.yaml; the A3 round is at
# 25 ns = 40 MHz, W定5). The stage's CLOCK_PERIOD line is set by the case (independent of the repository's own value); a
# stub make records the CLK_NS it was given and answers the walk. gl-clock-25: CLK_NS=25 and the step line ends
# "clk_ns=25"; gl-clock-20: CLK_NS=20; gl-clock-frac: 25.5 is not a whole number of ns (the test reads CLK_NS as an
# integer): FAIL naming CLOCK_PERIOD before any simulation.
gl_clk_case() { # name period -> runs gltest; $T/<name>/{job.out,job.rc,stub-make-calls.txt}
  local W=$T/$1 rc=0
  mkdir -p "$W/bin" "$W/proj/test"
  printf '// stub netlist (test-harden-job.sh)\n// WALK 0x3170A23F\n' > "$W/stub.nl.v"
  cat > "$W/bin/make" <<'STUB'
#!/usr/bin/env bash
# stub of make in test/tt/gl (test-harden-job.sh gl-clock-*): records CLK_NS, the chip answers the walk of the stub netlist
echo "CLK_NS=${CLK_NS-unset}" >> ../../stub-make-calls.txt
walk=$(sed -n 's|^// WALK \(0x[0-9A-F]\{8\}\)$|\1|p' gate_level_netlist.v 2>/dev/null)
if [ -n "$walk" ] && [ "$walk" = "${EXPECT_DESIGN_ID-}" ]; then
  echo "GLSPEED mode=gl cycles=1 wall_s=1.00 cycles_per_s=1.0" > glspeed.txt
  echo '<testsuites><testsuite><testcase name="test_identity_walk"/></testsuite></testsuites>' > results.xml
  echo "** TESTS=1 PASS=1 FAIL=0 SKIP=0 **"; exit 0
fi
echo "AssertionError: identity walk read ${walk:-none}, expected design ID ${EXPECT_DESIGN_ID-unset}"
echo '<testsuites><testsuite><testcase name="test_identity_walk"><failure/></testcase></testsuite></testsuites>' > results.xml
echo "** TESTS=1 PASS=0 FAIL=1 SKIP=0 **"; exit 2
STUB
  chmod +x "$W/bin/make"
  if ! bash "$REPO/env/harden/harden.sh" --pin 7a004fa --name t --limit 60 --steps gltest --stage-only --view "$VIEW" \
       --design-id 0x3170A23F --out "$W" --add "$W/stub.nl.v:nl/stub.nl.v" --set HJ_GL_NETLIST=nl/stub.nl.v > "$W/stage.out" 2>&1; then
    echo "staging failed: $(tail -n 1 "$W/stage.out")" > "$W/job.out"; echo 90 > "$W/job.rc"; return; fi
  sed -i "s/^\\([ \\t]*\"CLOCK_PERIOD\":[ \\t]*\\)[0-9.]*,/\\1$2,/" "$W/stage/tt/harden/config.json"
  if [ "$(grep -c "^[ \t]*\"CLOCK_PERIOD\":[ \t]*$2,[ \t]*\$" "$W/stage/tt/harden/config.json")" != 1 ]; then
    echo "setup: the staged CLOCK_PERIOD line is not $2" > "$W/job.out"; echo 91 > "$W/job.rc"; return; fi
  (cd "$W/stage" && PATH="$W/bin:$PATH" BMSYNTH_LABEL=protoemu.bmsynth=test-harden-job timeout 60 bash "$SUT" gltest) > "$W/job.out" 2>&1 || rc=$?
  echo $rc > "$W/job.rc"
}
gl_clk_check() { # name want-step-line-regex want-calls ("" = no simulation at all)
  local W=$T/$1 line calls
  line=$(grep -E '^HJ gltest (OK|FAIL)' "$W/job.out" | tail -n 1); calls=$(tr '\n' ' ' < "$W/stub-make-calls.txt" 2>/dev/null)
  if [ "$(cat "$W/job.rc")" = 124 ]; then fail "$1" "job hit the 60 s bound"
  elif grep -qE -- "$2" <<<"$line" && [ "$calls" = "$3" ]; then pass "$1"
  else fail "$1" "gltest line '$(cut -c1-300 <<<"$line")' (want /$2/); make calls: '$calls' (want '$3'); $(tail -n 1 "$W/job.out" | cut -c1-200)"; fi
}
gl_clk_case gl-clock-25 25
gl_clk_check gl-clock-25 '^HJ gltest OK make_rc=0 TESTS=1 PASS=1 FAIL=0 SKIP=0 xml_failures=0 xml_errors=0; GLSPEED .* clk_ns=25$' 'CLK_NS=25 '
gl_clk_case gl-clock-20 20
gl_clk_check gl-clock-20 '^HJ gltest OK make_rc=0 TESTS=1 PASS=1 FAIL=0 SKIP=0 xml_failures=0 xml_errors=0; GLSPEED .* clk_ns=20$' 'CLK_NS=20 '
gl_clk_case gl-clock-frac 25.5
gl_clk_check gl-clock-frac '^HJ gltest FAIL .*CLOCK_PERIOD' ''
echo "HARDEN-JOB-TEST SUMMARY ok=$ok wrong=$wrong"
[ $wrong = 0 ]
