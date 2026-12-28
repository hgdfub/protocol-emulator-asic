#!/usr/bin/env bash
# Product harden job (W6-F1 item N4, 2026-12-01; u3 N1-N8, N12). Runs on the build machine INSIDE the TT driver
# container of env/remote/bm-synth.sh --route B (docker socket, /work/NAME and /work/pdk at identical paths,
# PDK_ROOT=/work/pdk, the project serial lock held for the whole job, the watchdog kills the driver, every LibreLane
# container and every container labelled BMSYNTH_LABEL at --limit). Started by env/harden/harden.sh, never by hand:
#   bm-synth.sh --route B --src STAGE --name NAME --limit S --out OUT --fetch out -- 'bash env/harden/harden-job.sh STEP...'
# from the root of the staged tree STAGE (= /work/NAME/src, built by harden.sh from a commit; SHA256SUMS lists it).
# Contract: docs/plans/w6-f1/README.md (N4). Steps run in the order given:
#   prep      staged tree vs SHA256SUMS; product config check (test/tt/check_product_config.py) and make_pdn.py --check;
#             fresh project PROJ = TT template + tt-support-tools fetched BY SHA (env/tt-fetch-pinned.sh, HEAD checked);
#             info.yaml, tt/harden/{config.json,protoemu.sdc,protoemu_pdn.tcl}, the wrapper, the chip, the
#             RM_*.v port views into src/ (the chip is the staged tt/src/protoemu_chip.v); vendored macro views (sha256 list + byte compare with /work/pdk, 12 files);
#             the product cocotb test (test/tt/gl) into test/ with the SRAM models (byte compare with the PDK); the
#             design ID of DESIGN_ID in the chip as READ returns it (env/harden/design-id.sh, the rule harden.sh applies:
#             0x38 ID_H = ID[31:16], 0x39 ID_L = ID[15:0]; W6-F1c 2026-12-02); the 8x4 geometry check with its negative
#             controls (test/tt/geom_check_product.py --proj); a git commit (tt_tool records it). Refuses a PROJ that
#             holds a finished run (HJ_FORCE_PREP=1 replaces it).
#   pdnpos    LibreLane --to OpenROAD.GeneratePDN on a copy of PROJ: exit 0, the exact line PDN_OK, no PPSRAM BAD
#   pdnneg    the same with core.rec_sram moved x + 0.48 um: must fail with PPSRAM BAD
#   pdnbad    stated bad PDN script (tall pairs 19, the 6x4 count): must fail with PPSRAM BAD (red check of pdnpos)
#   gds       tt_tool --create-user-config, --harden, --print-warnings/-stats/-cell-category, --create-tt-submission;
#             harden exit code and wall, gds wall (the whole step, as the probe's 4410 s) into $LOG/gds.env
#   pdnlog    PDN_OK in the real run's GeneratePDN log
#   gltest    the product cocotb test on tt_submission/*.v (or HJ_GL_NETLIST, only in a job without gds: W6-F1d item 2,
#             2026-12-02), EXPECT_DESIGN_ID = DESIGN_ID: all pass; CLK_NS = CLOCK_PERIOD of the staged tt/harden/config.json
#             (a positive whole number of ns, else FAIL before any simulation; the line ends "clk_ns=N"; W6-F3 step 1);
#             the GLSPEED line (cycles per second). DESIGN_ID is the only expected ID (HJ_GL_EXPECT is refused: W6-F1c
#             item 7, 2026-12-02): prep checks the READ 0x38-0x39 copy of the ID, this step the O7 identity-walk copy, so
#             a chip whose two copies disagree goes red here (blind case W6-E H30 / G08)
#   glself    the gate-level test's own controls on HJ_GL_NETLIST (no tt_submission needed): no netlist -> red; wrong
#             ID -> red; MISO-inverted netlist (test/tt/gl/mutate_netlist.py miso-inv) -> red; the netlist -> green;
#             RTL (make without GATES) -> green
#   precheck  tt-support-tools precheck (image protoemu-precheck:p0, ID checked, a labelled sibling) on
#             tt_submission/<top>.gds: exit 0 and no ❌ row
#   pctest    the precheck run path on HJ_PC_GDS (a known-good GDS; HJ_PC_LEF its LEF, HJ_PC_INFO its info.yaml), each
#             staged as a TT submission (<dir>/tt_submission/<top>.gds and .lef, <dir>/info.yaml: precheck.py reads the
#             LEF beside the GDS for "Pin check", run w6f1-n5n7b-20261201T030939Z), and on its copy with one TopMetal1
#             (126/0) rectangle (tools/gates/add_forbidden_shape.py); verdict tools/gates/pctest_judge.py: the good
#             GDS exit 0 with the pinned 9 rows all ✅, the copy red on exactly KLayout Checks and Layer check {(126, 0)}
#   overlap   classify_exceptions.py --self-test, then E1/E2/E3 on the run (four product macros, E1 <= 64)
#   rr        recovery/removal STA per corner (tools/gates/rr_sta.py + rr_sta.tcl): injected recovery and removal
#             negatives must be red, then the clean report
#   rtree     tools/synth/check_reset_tree.py on the final netlist (yosys JSON in protoemu-hdl:w1-locked, a labelled
#             sibling), --expect-flops = F of the run's synthesis (tools/synth/sf.py); then the 4 netlist mutants
#             (tools/synth/reset_tree_mutants.py), each must FAIL on its rule
#   gate      tools/gates/gate_b.py --product (harden exit code, resolved SETUP_VIOLATION_CORNERS ["*"], gds wall, and the
#             job's step list --job-steps: prep first, gds and gltest once, gltest after gds; W6-F1d item 2, 2026-12-02)
#   density   tools/gates/density.py on the run
#   ir        tools/gates/row2d.py ir on the run's irdrop.rpt
#   drv       short runs to HJ_DRV_TO (default OpenROAD.STAMidPNR-1, the first STA after the post-GPL repair) on copies
#             of PROJ, one per candidate of HJ_DRV_CANDIDATES ("tag[:KEY=JSON,...][+sdc=REL][+json=REL]" separated by ';';
#             +json merges a JSON object file of the staged tree into the copy's config.json, e.g. "meta" substituting
#             steps and INSERT_ECO_BUFFERS (MAIN-NOTE-20261205 item 2 (b)); frozen layout keys are refused); tools/gates/checks_rpt.py per corner on every STA step's checks.rpt; per
#             candidate also env/harden/drv_route.py's ROUTE lines (global-routing overflow per layer, detailed-routing
#             passes and DRC markers by macro frame, antenna, LVS, resizer; gzip copies drv-<tag>-*.gz in $LOG) and
#             "D = ..." of tools/gates/density.py on the last state's metrics (W6-F3 round 2); with HJ_DRV_PROBE (a Tcl file
#             of the staged tree, env/harden/drv_probe.tcl) a read-only `openroad -no_init -exit` of it in the LibreLane image
#             on the candidate's newest <top>.odb (PROBE_ODB; PROBE_DRIVERS = HJ_DRV_PROBE_DRIVERS), output in
#             $LOG/drv-<tag>-probe.txt, its "PROBE far|drv|summary|END" lines relayed; no "PROBE END" fails the step
#             (W6-F3 round 2 part 2, 2026-12-05)
#   pack      small files of v1 10 / plan row 8 (metrics, resolved, reports, STA summaries, netlist gz, logs) into
#             out/pack-NAME.tgz; gds / lef / spef stay here, their sha256 in out/big-files.sha256; the pack bytes
#   row2d     row 2d: without HJ_ROW2D_LIMITS `row2d.py set` (R0) -> out/row2d-limits.json; with it `row2d.py judge`
#   summary   per-step lines, metrics, memory and host receipts into out/summary.txt
# Every step prints "HJ <step> OK|FAIL ..." (also in $LOG/steps.txt); the last line is "HJ SUMMARY ok=N fail=M steps=[...]"
# and the exit status is 0 iff fail=0. A FAIL of prep, pdnpos or pdnneg stops the job before any later step (no harden
# on an untrusted PDN check). Outputs: $LOG = /work/NAME/logs (outside src/, so a re-upload keeps it), copied to
# out/logs at the end; PROJ = /work/NAME/proj (HJ_PROJ). Steps after gds can be re-run alone on the same PROJ.
# Environment (from hj.env of the staged tree, written by harden.sh): HJ_GL_NETLIST HJ_PC_GDS HJ_PC_LEF HJ_PC_INFO
# HJ_DRV_TO HJ_DRV_CANDIDATES HJ_DRV_PROBE HJ_DRV_PROBE_DRIVERS HJ_ROW2D_LIMITS HJ_FORCE_PREP HJ_PROJ; BMSYNTH_LABEL comes from
# bm-synth.sh.
set -uo pipefail
ROOT=$(pwd)
[ -f "$ROOT/hj.env" ] && . "$ROOT/hj.env"
W=$(dirname "$ROOT")
NAME=$(basename "$W")
PROJ=${HJ_PROJ:-$W/proj}
RUN=$PROJ/runs/wokwi
LOG=$W/logs
OUT=$ROOT/out
# shellcheck disable=SC1091
. "$ROOT/env/versions.env"
# shellcheck disable=SC1091
. "$ROOT/env/tt-fetch-pinned.sh"
# shellcheck disable=SC1091
. "$ROOT/env/harden/design-id.sh"
TOP=tt_um_hgdfub_protoemu
LL=ghcr.io/librelane/librelane:$LIBRELANE_VERSION
PRECHECK=protoemu-precheck:p0
HDL=protoemu-hdl:w1-locked
SRAM_DIR=/work/pdk/ihp-sg13g2/libs.ref/sg13g2_sram
TYP_LIB=/work/pdk/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib
PDN_OK='PPSRAM EXPECTED OK macros 4 crossings 32 pins 12 tall VPWR 26 VGND 26'
E1_MAX=64
MACRO_INSTS="core.prog_sram_0 core.prog_sram_1 core.prog_sram_2 core.rec_sram"
BB="--blackbox RM_IHPSG13_1P_256x16_c2_bm_bist --blackbox RM_IHPSG13_1P_512x16_c2_bm_bist"
LABEL=${BMSYNTH_LABEL:-}
EXPECT_ID=$(tr -d ' \n' < "$ROOT/DESIGN_ID" 2>/dev/null || true)
mkdir -p "$LOG" "$OUT"
ok=0 fail=0 STEPS_RUN=""
JOB_STEPS="$*"   # the whole step list as given (W6-F1d item 2: the gate step hands it to gate_b --product)
stamp() { date -u +%Y-%m-%dT%H:%M:%SZ; }
res() { # step OK|FAIL text
  if [ "$2" = OK ]; then ok=$((ok + 1)); else fail=$((fail + 1)); fi
  echo "HJ $1 $2 ${3:-}" | tee -a "$LOG/steps.txt"
  [ "$2" = OK ]
}
info() { echo "HJ $*" | tee -a "$LOG/steps.txt"; }
need_label() { [ -n "$LABEL" ] || { res "$1" FAIL "no BMSYNTH_LABEL: run through env/remote/bm-synth.sh (W6-F1) so the watchdog can kill this step's containers"; return 1; }; }
image_is() { # image wanted_id
  local got; got=$(docker image inspect --format '{{.Id}}' "$1" 2>&1) && [ "$got" = "$2" ] || { echo "image $1 is '$got', pinned $2"; return 1; }
}
sib() { docker run --rm --label "$LABEL" "$@"; }   # a labelled sibling container (killed by bm-synth at the limit)

info "start $(stamp) name=$NAME job_sha256=$(sha256sum "$ROOT/env/harden/harden-job.sh" | cut -c1-64) stage_sums_sha256=$(sha256sum "$ROOT/SHA256SUMS" 2>/dev/null | cut -c1-16) pkg=$(cat "$ROOT/PKG" 2>/dev/null) pin=$(cat "$ROOT/PIN" 2>/dev/null) expect_id=${EXPECT_ID:-none} label=${LABEL:-none}"
info "librelane $(python -c 'import librelane; print(librelane.__version__)' 2>&1 | tail -n 1); pdk $(git -c safe.directory='*' -C /work/pdk rev-parse HEAD 2>&1)"
[ -f "$W/bm-synth-host.txt" ] && cp "$W/bm-synth-host.txt" "$LOG/host.txt"

# ------------------------------------------------------------------------------------------------ helpers
project_copy() { # dest   (PROJ without run outputs)
  rm -rf "$1" && mkdir -p "$1"
  (cd "$PROJ" && tar --exclude=./runs --exclude=./tt_submission -cf - .) | (cd "$1" && tar -xf -)
}
commit_proj() { # dir message
  git -C "$1" add -A -- . ':!tt' && git -C "$1" -c user.name=protoemu -c user.email=protoemu@localhost commit -qm "$2"
}
librelane_to() { # project step log   (project.py harden() with --to, as run-probe.sh / route-b-job.sh)
  (cd "$1" && ./tt/tt_tool.py --create-user-config --ihp && rm -rf runs/wokwi && mkdir -p runs/wokwi \
     && python -m librelane --pdk-root "$PDK_ROOT" --docker-no-tty --dockerized --pdk ihp-sg13cmos5l --manual-pdk \
          --run-tag wokwi --force-run-dir runs/wokwi --to "$2" src/config_merged.json) > "$3" 2>&1
}
bin16() { local n=$1 s="" i; for i in $(seq 15 -1 0); do s+=$(( (n >> i) & 1 )); done; echo "$s"; }
results() { # log results.xml -> "TESTS=n PASS=p FAIL=f SKIP=s xml_failures=x xml_errors=y"
  local line; line=$(grep -oE 'TESTS=[0-9]+ +PASS=[0-9]+ +FAIL=[0-9]+ +SKIP=[0-9]+' "$1" 2>/dev/null | tail -1 | tr -s ' ' || true)
  if [ -f "$2" ]; then echo "${line:-no-summary-line} xml_failures=$(grep -c '<failure' "$2") xml_errors=$(grep -c '<error' "$2")"
  else echo "${line:-no-summary-line} no-results.xml"; fi
}

# ------------------------------------------------------------------------------------------------ steps
step_prep() {
  if [ -e "$RUN/final" ] && [ "${HJ_FORCE_PREP:-0}" != 1 ]; then res prep FAIL "$PROJ holds a finished run; not replaced (HJ_FORCE_PREP=1)"; return 1; fi
  (cd "$ROOT" && sha256sum -c --quiet SHA256SUMS) > "$LOG/stage-check.txt" 2>&1 || { res prep FAIL "staged tree differs from SHA256SUMS: $(head -n 3 "$LOG/stage-check.txt" | tr '\n' ' ')"; return 1; }
  python3 test/tt/check_product_config.py --tt tt --probe-config probe/sram/src/config.json > "$LOG/config-check.txt" 2>&1
  grep -q '^CONFIG-CHECK RESULT PASS' "$LOG/config-check.txt" || { res prep FAIL "$(tail -n 1 "$LOG/config-check.txt")"; return 1; }
  local pdnc; pdnc=$(python3 tt/harden/make_pdn.py --check 2>&1)
  grep -q 'up to date' <<<"$pdnc" || { res prep FAIL "make_pdn: $pdnc"; return 1; }
  [ -s tt/src/protoemu_chip.v ] || { res prep FAIL "no tt/src/protoemu_chip.v"; return 1; }
  if [[ $EXPECT_ID =~ ^0x[0-9A-Fa-f]{8}$ ]]; then
    local id=$((EXPECT_ID)); local lo hi idm; lo=$(bin16 $((id & 0xFFFF))); hi=$(bin16 $(((id >> 16) & 0xFFFF)))
    idm=$(design_id_check tt/src/protoemu_chip.v "$EXPECT_ID") \
      || { res prep FAIL "tt/src/protoemu_chip.v does not carry design ID $EXPECT_ID (16'b$hi, 16'b$lo): $idm"; return 1; }
    info "prep: $idm"
  else res prep FAIL "DESIGN_ID is '$EXPECT_ID', want 0x followed by 8 hex digits"; return 1; fi
  rm -rf "$PROJ"
  { tt_fetch_pinned https://github.com/TinyTapeout/ttihp-verilog-template "$PROJ" "$TT_TEMPLATE_REF" \
      && tt_fetch_pinned https://github.com/TinyTapeout/tt-support-tools "$PROJ/tt" "$TT_SUPPORT_TOOLS_REF"; } > "$LOG/fetch.txt" 2>&1 \
    || { res prep FAIL "fetch of the pinned template / tt-support-tools failed: $(tail -n 2 "$LOG/fetch.txt" | tr '\n' ' ')"; return 1; }
  [ "$(git -C "$PROJ" rev-parse HEAD)" = "$TT_TEMPLATE_REF" ] && [ "$(git -C "$PROJ/tt" rev-parse HEAD)" = "$TT_SUPPORT_TOOLS_REF" ] \
    || { res prep FAIL "checked-out commits differ from the pins"; return 1; }
  git -C "$PROJ" remote set-url origin https://github.com/hgdfub/protoemu-w6-harden.git   # tt_tool needs a remote; never pushed
  rm -f "$PROJ/src/project.v"; rm -rf "$PROJ/test"; mkdir -p "$PROJ/test/models"
  cp tt/info.yaml "$PROJ/info.yaml"
  cp tt/harden/config.json tt/harden/protoemu.sdc tt/harden/protoemu_pdn.tcl "tt/src/$TOP.v" tt/src/protoemu_chip.v probe/sram/src/RM_IHPSG13_1P_*_bm_bist.v "$PROJ/src/"
  cp tt/harden/NOTICE "$PROJ/NOTICE.protoemu-harden"
  cp -a probe/sram/macros "$PROJ/macros"
  (cd "$PROJ" && grep '  macros/' macros/PDK-2bbec755.sha256 | sha256sum -c --quiet) > "$LOG/macros-check.txt" 2>&1 \
    || { res prep FAIL "vendored macro views: sha256 list mismatch"; return 1; }
  local f sub n=0
  while read -r _ f; do
    case "$f" in *.gds) sub=gds ;; *.lef) sub=lef ;; *.cdl) sub=cdl ;; *.lib) sub=lib ;; *) continue ;; esac
    cmp -s "$PROJ/$f" "$SRAM_DIR/$sub/$(basename "$f")" || { res prep FAIL "$f differs from $SRAM_DIR/$sub"; return 1; }
    n=$((n + 1))
  done < <(grep '  macros/' "$PROJ/macros/PDK-2bbec755.sha256")
  [ $n = 12 ] || { res prep FAIL "$n vendored macro files compared with $SRAM_DIR, want 12"; return 1; }
  cp test/tt/gl/Makefile test/tt/gl/tb.v test/tt/gl/test_protoemu_gl.py test/tt/gl/requirements.txt test/tt/gl/mutate_netlist.py "$PROJ/test/"
  cp probe/sram/test/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v probe/sram/test/models/RM_IHPSG13_1P_256x16_c2_bm_bist.v \
     probe/sram/test/models/RM_IHPSG13_1P_512x16_c2_bm_bist.v probe/sram/test/models/NOTICE probe/sram/test/models/LICENSE.IHP-Open-PDK "$PROJ/test/models/"
  for f in RM_IHPSG13_1P_core_behavioral_bm_bist.v RM_IHPSG13_1P_256x16_c2_bm_bist.v RM_IHPSG13_1P_512x16_c2_bm_bist.v; do
    cmp -s "$PROJ/test/models/$f" "$SRAM_DIR/verilog/$f" || { res prep FAIL "test model $f differs from $SRAM_DIR/verilog"; return 1; }
  done
  python3 test/tt/geom_check_product.py --proj "$PROJ" --negative-controls > "$LOG/geom.txt" 2>&1
  grep -q '^GEOM8X4 RESULT PASS' "$LOG/geom.txt" || { res prep FAIL "$(grep '^GEOM8X4' "$LOG/geom.txt" || tail -n 2 "$LOG/geom.txt" | tr '\n' ' ')"; return 1; }
  cp SHA256SUMS "$LOG/inputs.sha256"; cp "$PROJ/src/config.json" "$LOG/config.json"
  commit_proj "$PROJ" "protoemu W6 harden $NAME (pkg $(cat PKG 2>/dev/null), pin $(cat PIN 2>/dev/null))" || { res prep FAIL "git commit in $PROJ"; return 1; }
  res prep OK "template $(git -C "$PROJ" rev-parse --short=8 HEAD^ 2>/dev/null) tt-support-tools $(git -C "$PROJ/tt" rev-parse --short=8 HEAD); 12 macro views + 3 models = PDK; design ID $EXPECT_ID in the chip ($(sha256sum tt/src/protoemu_chip.v | cut -c1-16)); $(tail -n 1 "$LOG/config-check.txt"); $(grep '^GEOM8X4' "$LOG/geom.txt"); make_pdn up to date"
}

pdn_run() { # kind (pos|neg|bad) -> librelane exit code; PPSRAM lines in $LOG/pdn<kind>.txt
  local kind=$1 d=$W/pdnctl-$1 rc=0 t0
  project_copy "$d"
  case $kind in
    neg) python3 - "$d/src/config.json" <<'EOF' || return 90
import json, sys
p = sys.argv[1]
cfg = json.load(open(p))
loc = cfg["MACROS"]["RM_IHPSG13_1P_512x16_c2_bm_bist"]["instances"]["core.rec_sram"]["location"]
loc[0] = round(loc[0] + 0.48, 3)
json.dump(cfg, open(p, "w"), indent=2)
print("pdnneg: core.rec_sram location ->", loc)
EOF
    ;;
    bad) grep -q '^set ::pp_expect_tall_pairs 26 ' "$d/src/protoemu_pdn.tcl" || return 91
         sed -i 's/^set ::pp_expect_tall_pairs 26 /set ::pp_expect_tall_pairs 19 /' "$d/src/protoemu_pdn.tcl" ;;
  esac
  t0=$(date +%s)
  librelane_to "$d" OpenROAD.GeneratePDN "$LOG/pdn$kind.log" || rc=$?
  grep -h PPSRAM "$d"/runs/wokwi/*-openroad-generatepdn/*.log > "$LOG/pdn$kind.txt" 2>/dev/null || true
  info "pdn$kind: librelane exit $rc, wall $(( $(date +%s) - t0 )) s, $(grep -c 'runs inside' "$LOG/pdn$kind.txt") crossing lines, $(grep -c 'PPSRAM BAD' "$LOG/pdn$kind.txt") BAD lines"
  return $rc
}
step_pdnpos() {
  local rc=0; pdn_run pos || rc=$?
  if [ $rc = 0 ] && grep -qxF "$PDN_OK" "$LOG/pdnpos.txt" && ! grep -q 'PPSRAM BAD' "$LOG/pdnpos.txt"; then res pdnpos OK "$PDN_OK"
  else res pdnpos FAIL "exit $rc; want exactly '$PDN_OK' and no BAD; got: $(grep -E 'EXPECTED|BAD' "$LOG/pdnpos.txt" | head -n 3 | tr '\n' ' ')"; fi
}
step_pdnneg() {
  local rc=0; pdn_run neg || rc=$?
  if [ $rc != 0 ] && [ $rc -lt 90 ] && grep -q 'PPSRAM BAD' "$LOG/pdnneg.txt"; then res pdnneg OK "red as required: exit $rc, $(grep -m1 'PPSRAM BAD' "$LOG/pdnneg.txt" | cut -c1-160)"
  else res pdnneg FAIL "exit $rc, $(grep -c 'PPSRAM BAD' "$LOG/pdnneg.txt") BAD lines: the PDN check did not catch core.rec_sram x + 0.48"; fi
}
step_pdnbad() {
  local rc=0; pdn_run bad || rc=$?
  if [ $rc != 0 ] && [ $rc -lt 90 ] && grep -q 'PPSRAM BAD' "$LOG/pdnbad.txt" && ! grep -qxF "$PDN_OK" "$LOG/pdnbad.txt"; then
    res pdnbad OK "red as required (stated bad script, tall pairs 19): exit $rc, $(grep -m1 'PPSRAM BAD' "$LOG/pdnbad.txt" | cut -c1-160)"
  else res pdnbad FAIL "exit $rc: the stated bad PDN script (tall pairs 19) was not caught"; fi
}

step_gds() {
  # submission_rc=skipped when the harden failed (R0 wrote 0 for a submission that was never attempted); the FAIL line
  # carries LibreLane's own error block (R0: "Setup violations found ..." was on the lines after the 3 ERROR lines kept)
  local t0 t1 rc=0 hrc=0 src=skipped
  rm -f "$LOG/gds.env"
  t0=$(date +%s)
  (cd "$PROJ" && ./tt/tt_tool.py --create-user-config --ihp) > "$LOG/gds.log" 2>&1 || rc=$?
  t1=$(date +%s)
  [ $rc = 0 ] && { (cd "$PROJ" && ./tt/tt_tool.py --harden --ihp) >> "$LOG/gds.log" 2>&1 || hrc=$?; }
  [ $rc != 0 ] && hrc=$rc
  local hwall=$(( $(date +%s) - t1 ))
  (cd "$PROJ" && { ./tt/tt_tool.py --print-warnings --ihp; ./tt/tt_tool.py --print-stats --ihp; ./tt/tt_tool.py --print-cell-category --ihp; }) >> "$LOG/gds.log" 2>&1 || true
  [ $hrc = 0 ] && { src=0; (cd "$PROJ" && ./tt/tt_tool.py --create-tt-submission --ihp) >> "$LOG/gds.log" 2>&1 || src=$?; }
  local wall=$(( $(date +%s) - t0 ))
  printf 'harden_rc=%s\nharden_wall_s=%s\nsubmission_rc=%s\ngds_wall_s=%s\n' "$hrc" "$hwall" "$src" "$wall" > "$LOG/gds.env"
  local d; for d in "$RUN"/*/; do printf '%s %s\n' "$(basename "$d")" "$(tr -d '\n' < "$d/runtime.txt" 2>/dev/null || echo -)"; done > "$LOG/step-runtimes.txt"
  if [ $hrc = 0 ] && [ $src = 0 ] && [ -s "$PROJ/tt_submission/$TOP.gds" ]; then res gds OK "harden_rc=0 harden_wall_s=$hwall submission_rc=0 gds_wall_s=$wall"
  else
    local why lle
    lle=$(awk '/The following error was encountered/{f=1} f && /LibreLane will now quit/{exit} f{sub(/^\[[0-9:]+\] +ERROR +/, ""); sub(/ +[A-Za-z_]+\.py:[0-9]+ *$/, ""); printf "%s ", $0}' "$LOG/gds.log" | tr -s ' ' | cut -c1-400)
    if [ -n "$lle" ]; then why="LibreLane: $lle"
    elif [ $hrc = 0 ] && [ $src = 0 ]; then why="no tt_submission/$TOP.gds after the submission step"
    else why=$(grep -E 'ERROR|Error' "$LOG/gds.log" | tail -n 3 | tr '\n' ' ' | cut -c1-400); fi
    res gds FAIL "harden_rc=$hrc harden_wall_s=$hwall submission_rc=$src gds_wall_s=$wall; $why"
  fi
}

step_pdnlog() {
  grep -h PPSRAM "$RUN"/*-openroad-generatepdn/*.log > "$LOG/pdn.txt" 2>/dev/null || true
  if grep -qxF "$PDN_OK" "$LOG/pdn.txt" && ! grep -q 'PPSRAM BAD' "$LOG/pdn.txt"; then res pdnlog OK "$PDN_OK"
  else res pdnlog FAIL "the real run's PDN counts differ from '$PDN_OK': $(grep -E 'EXPECTED|BAD' "$LOG/pdn.txt" | head -n 2 | tr '\n' ' ')"; fi
}

GL_CLK_NS= GL_CLK_WHY=
gl_clock() { # sets GL_CLK_NS = CLOCK_PERIOD of the staged tt/harden/config.json (prep copies it into the run's src/), the
  # period the product is hardened at (tt/harden/set_clock.py: 20 or 25; W6-F3 step 1, 2026-12-03); test_protoemu_gl.py
  # reads CLK_NS as a whole number of ns. Returns 1 with the reason in GL_CLK_WHY when it is not a positive whole number.
  local out
  if out=$(python3 -c 'import json, sys
v = json.load(open(sys.argv[1])).get("CLOCK_PERIOD")
ok = isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 and v == int(v)
print(int(v) if ok else "CLOCK_PERIOD %r in %s is not a positive whole number of ns" % (v, sys.argv[1]))
sys.exit(0 if ok else 1)' "$ROOT/tt/harden/config.json" 2>&1); then GL_CLK_NS=$out; return 0; fi
  GL_CLK_NS= GL_CLK_WHY=$(tail -n 1 <<<"${out:-cannot read CLOCK_PERIOD of tt/harden/config.json}"); return 1
}
gl_make() { # tag gates(yes|no) expect netlist-or-empty -> make exit code; result line in $LOG/gl-<tag>.res (CLK_NS = GL_CLK_NS)
  local tag=$1 gates=$2 expect=$3 nl=$4 rc=0
  local t=$PROJ/test
  rm -f "$t/results.xml" "$t/glspeed.txt" "$t/gate_level_netlist.v" "$t/tb.fst"
  if [ -n "$nl" ]; then case $nl in *.gz) gunzip -c "$nl" > "$t/gate_level_netlist.v" ;; *) cp "$nl" "$t/gate_level_netlist.v" ;; esac; fi
  (cd "$t" && if [ "$gates" = yes ]; then GATES=yes CLK_NS=$GL_CLK_NS EXPECT_DESIGN_ID=$expect timeout 3600 make; else CLK_NS=$GL_CLK_NS EXPECT_DESIGN_ID=$expect timeout 3600 make; fi) > "$LOG/gl-$tag.log" 2>&1 || rc=$?
  cp "$t/results.xml" "$LOG/gl-$tag-results.xml" 2>/dev/null || true
  echo "make_rc=$rc $(results "$LOG/gl-$tag.log" "$t/results.xml"); $(cat "$t/glspeed.txt" 2>/dev/null || echo 'no GLSPEED'); clk_ns=$GL_CLK_NS" > "$LOG/gl-$tag.res"
  rm -f "$t/tb.fst"
  return $rc
}
gl_green() { [ "$1" = 0 ] && grep -q ' TESTS=1 PASS=1 FAIL=0 SKIP=0 xml_failures=0 xml_errors=0;' "$2"; }
step_gltest() {
  local nl=${HJ_GL_NETLIST:+$ROOT/$HJ_GL_NETLIST} rc=0
  # the walk is judged against the staged DESIGN_ID only (W6-F1c item 7): an override could pass a chip whose walk and
  # READ copies of the ID disagree (run before W6-F1c honoured HJ_GL_EXPECT)
  [ -z "${HJ_GL_EXPECT+x}" ] || { res gltest FAIL "HJ_GL_EXPECT='$HJ_GL_EXPECT' is refused: the identity walk is judged against DESIGN_ID ($EXPECT_ID) only"; return; }
  [[ $EXPECT_ID =~ ^0x[0-9A-Fa-f]{8}$ ]] || { res gltest FAIL "DESIGN_ID is '$EXPECT_ID', want 0x followed by 8 hex digits"; return; }
  gl_clock || { res gltest FAIL "$GL_CLK_WHY"; return; }
  # in a job that runs gds, the walk is compared on THAT run's netlist, never on a supplied one (W6-F1d item 2, ruling
  # W6-33 (2)): gate_b --product requires gltest after gds in the step list, and HJ_GL_NETLIST would let it walk another chip
  if [[ " $JOB_STEPS " == *" gds "* ]]; then
    [ -z "${HJ_GL_NETLIST:-}" ] || info "gltest: HJ_GL_NETLIST ($HJ_GL_NETLIST) is not used: this job runs gds, gltest walks the run's tt_submission netlist"
    nl=$(ls "$PROJ"/tt_submission/*.v 2>/dev/null | head -n 1)
  fi
  [ -n "$nl" ] || nl=$(ls "$PROJ"/tt_submission/*.v 2>/dev/null | head -n 1)
  [ -n "$nl" ] && [ -s "$nl" ] || { res gltest FAIL "no netlist (tt_submission/*.v or HJ_GL_NETLIST)"; return; }
  gl_make final yes "$EXPECT_ID" "$nl" || rc=$?
  if gl_green $rc "$LOG/gl-final.res"; then res gltest OK "$(cat "$LOG/gl-final.res")"
  else res gltest FAIL "$(cat "$LOG/gl-final.res"); $(grep -E 'AssertionError|identity walk|P7' "$LOG/gl-final.log" | head -n 2 | tr '\n' ' ' | cut -c1-300)"; fi
}
step_glself() {
  local nl=${HJ_GL_NETLIST:+$ROOT/$HJ_GL_NETLIST} rc bad=0 wrong
  [[ $EXPECT_ID =~ ^0x[0-9A-Fa-f]{8}$ ]] || { res glself FAIL "DESIGN_ID is '$EXPECT_ID', want 0x followed by 8 hex digits"; return; }
  gl_clock || { res glself FAIL "$GL_CLK_WHY"; return; }
  [ -n "$nl" ] && [ -s "$nl" ] || { res glself FAIL "HJ_GL_NETLIST not set or missing"; return; }
  wrong=$(printf '0x%08X' $(( EXPECT_ID ^ 0x00000001 )))
  rc=0; gl_make none yes "$EXPECT_ID" "" || rc=$?
  if gl_green $rc "$LOG/gl-none.res"; then info "glself no-netlist: NOT red: $(cat "$LOG/gl-none.res")"; bad=1; else info "glself no-netlist: red as required: $(cat "$LOG/gl-none.res")"; fi
  rc=0; gl_make wrongid yes "$wrong" "$nl" || rc=$?
  if gl_green $rc "$LOG/gl-wrongid.res" || ! grep -q 'identity walk read' "$LOG/gl-wrongid.log"; then info "glself wrong-id $wrong: NOT red on the ID: $(cat "$LOG/gl-wrongid.res")"; bad=1
  else info "glself wrong-id $wrong: red as required: $(cat "$LOG/gl-wrongid.res"); $(grep -m1 -oE 'identity walk read 0x[0-9A-F]+, expected design ID 0x[0-9A-F]+' "$LOG/gl-wrongid.log")"; fi
  local mut=$W/gl-miso-inv.nl.v
  case $nl in *.gz) gunzip -c "$nl" > "$W/gl-in.nl.v" ;; *) cp "$nl" "$W/gl-in.nl.v" ;; esac
  if python3 test/tt/gl/mutate_netlist.py miso-inv "$W/gl-in.nl.v" "$mut" > "$LOG/gl-mutant.txt" 2>&1; then
    rc=0; gl_make misoinv yes "$EXPECT_ID" "$mut" || rc=$?
    if gl_green $rc "$LOG/gl-misoinv.res"; then info "glself miso-inv: NOT red: $(cat "$LOG/gl-misoinv.res")"; bad=1
    else info "glself miso-inv: red as required: $(cat "$LOG/gl-mutant.txt"); $(cat "$LOG/gl-misoinv.res"); $(grep -m1 -oE '(P7: MISO must be 0[^"]*|identity walk read 0x[0-9A-F]+)' "$LOG/gl-misoinv.log")"; fi
  else info "glself miso-inv: mutant not made: $(cat "$LOG/gl-mutant.txt")"; bad=1; fi
  rm -f "$mut" "$W/gl-in.nl.v"
  rc=0; gl_make net yes "$EXPECT_ID" "$nl" || rc=$?
  if gl_green $rc "$LOG/gl-net.res"; then info "glself netlist $(basename "$nl") with $EXPECT_ID: green: $(cat "$LOG/gl-net.res")"
  else info "glself netlist with $EXPECT_ID: NOT green: $(cat "$LOG/gl-net.res"); $(grep -E 'AssertionError|Error' "$LOG/gl-net.log" | head -n 2 | tr '\n' ' ' | cut -c1-300)"; bad=1; fi
  rc=0; gl_make rtl no "$EXPECT_ID" "" || rc=$?
  if gl_green $rc "$LOG/gl-rtl.res"; then info "glself RTL with $EXPECT_ID: green: $(cat "$LOG/gl-rtl.res")"
  else info "glself RTL with $EXPECT_ID: NOT green: $(cat "$LOG/gl-rtl.res"); $(grep -E 'AssertionError|Error' "$LOG/gl-rtl.log" | head -n 2 | tr '\n' ' ' | cut -c1-300)"; bad=1; fi
  if [ $bad = 0 ]; then res glself OK "3 controls red (no netlist, wrong ID, MISO inverted), netlist and RTL green; $(grep -h -oE 'GLSPEED .*' "$LOG/gl-net.res" "$LOG/gl-rtl.res" | tr '\n' ';')"
  else res glself FAIL "see the glself lines above"; fi
}

precheck_gds() { # name gds -> precheck exit code; $LOG/precheck-<name>-results.md
  local name=$1 gds=$2 rc=0 t0 pr=$W/precheck-$1
  t0=$(date +%s)
  rm -rf "$pr" && cp -a "$PROJ/tt" "$pr" && chown -R 1000:1000 "$pr"
  sib --name "hj-precheck-$name-$$" -v "$W:$W" -v /work/pdk:/work/pdk:ro -w "$pr/precheck" \
    -e PDK_ROOT=/work/pdk -e PDK=ihp-sg13cmos5l "$PRECHECK" bash -euo pipefail -c "
      cp /home/tt/precheck-nix/default.nix /tmp/pinned.nix
      cmp default.nix /tmp/pinned.nix
      nix-shell --run 'python precheck.py --gds $gds --tech ihp-sg13cmos5l'
    " > "$LOG/precheck-$name.log" 2>&1 || rc=$?
  cp "$pr/precheck/reports/results.md" "$LOG/precheck-$name-results.md" 2>/dev/null || rm -f "$LOG/precheck-$name-results.md"
  info "precheck $name: exit $rc, wall $(( $(date +%s) - t0 )) s, $(grep -c '✅' "$LOG/precheck-$name-results.md" 2>/dev/null) rows ✅, $(grep -c '❌' "$LOG/precheck-$name-results.md" 2>/dev/null) rows ❌"
  return $rc
}
precheck_ready() { need_label "$1" || return 1; local m; m=$(image_is "$PRECHECK" "$PROTOEMU_PRECHECK_IMAGE_ID") || { res "$1" FAIL "$m"; return 1; }; }
step_precheck() {
  # no GDS: say so before any container (R0 ran the precheck on the missing file: 8 rows "Unable to open", 1 row ✅)
  [ -s "$PROJ/tt_submission/$TOP.gds" ] || { res precheck FAIL "no tt_submission/$TOP.gds (the gds step wrote no submission); precheck not run"; return; }
  precheck_ready precheck || return
  local rc=0; precheck_gds pos "$PROJ/tt_submission/$TOP.gds" || rc=$?
  cp "$LOG/precheck-pos-results.md" "$LOG/precheck-results.md" 2>/dev/null || true
  if [ $rc = 0 ] && [ -s "$LOG/precheck-results.md" ] && ! grep -q '❌' "$LOG/precheck-results.md"; then res precheck OK "$(grep -c '✅' "$LOG/precheck-results.md") rows ✅, none ❌"
  else res precheck FAIL "exit $rc; $(grep '❌' "$LOG/precheck-results.md" 2>/dev/null | cut -c1-160 | tr '\n' ' ')"; fi
}
step_pctest() {
  precheck_ready pctest || return
  local g=${HJ_PC_GDS:+$ROOT/$HJ_PC_GDS} l=${HJ_PC_LEF:+$ROOT/$HJ_PC_LEF} y=${HJ_PC_INFO:+$ROOT/$HJ_PC_INFO} rc=0 prc=0 d=$W/pctest
  [ -n "$g" ] && [ -s "$g" ] || { res pctest FAIL "HJ_PC_GDS not set or missing"; return; }
  [ -n "$l" ] && [ -s "$l" ] || { res pctest FAIL "HJ_PC_LEF (the LEF of that GDS) not set or missing"; return; }
  [ -n "$y" ] && [ -s "$y" ] || { res pctest FAIL "HJ_PC_INFO (the info.yaml of that GDS) not set or missing"; return; }
  [ -d "$PROJ/tt/precheck" ] || { res pctest FAIL "no $PROJ/tt/precheck (run prep first)"; return; }
  # precheck.py (d66cf179) looks for info.yaml upwards from the GDS's directory (run n5n7-20261201T030134Z: "info.yaml
  # not found") and reads <gds stem>.lef for "Pin check" (run n5n7b-20261201T030939Z: Errno 2 on the .lef), so each GDS
  # sits in <dir>/tt_submission/ with its LEF, and its info.yaml in <dir>, as tt_tool --create-tt-submission lays it out
  rm -f "$LOG/precheck-pcgood-results.md" "$LOG/precheck-pcbad-results.md" "$LOG/pctest-judge.txt"
  rm -rf "$d" && mkdir -p "$d/good/tt_submission" "$d/bad/tt_submission" && cp "$g" "$d/good/tt_submission/$TOP.gds" \
    && cp "$l" "$d/good/tt_submission/$TOP.lef" && cp "$l" "$d/bad/tt_submission/$TOP.lef" \
    && cp "$y" "$d/good/info.yaml" && cp "$y" "$d/bad/info.yaml" || { res pctest FAIL "staging into $d failed"; return; }
  precheck_gds pcgood "$d/good/tt_submission/$TOP.gds" || rc=$?
  docker run --rm --name "hj-forbid-$$" -v "$W:$W" -w "$d" "$LL" python3 "$ROOT/tools/gates/add_forbidden_shape.py" "$d/good/tt_submission/$TOP.gds" "$d/bad/tt_submission/$TOP.gds" > "$LOG/pctest-shape.txt" 2>&1 || prc=90
  if [ $prc = 90 ]; then res pctest FAIL "the TopMetal1 copy was not made: $(tail -n 1 "$LOG/pctest-shape.txt")"; return; fi
  precheck_gds pcbad "$d/bad/tt_submission/$TOP.gds" || prc=$?
  local jrc=0
  python3 tools/gates/pctest_judge.py --good-md "$LOG/precheck-pcgood-results.md" --good-rc "$rc" \
    --bad-md "$LOG/precheck-pcbad-results.md" --bad-rc "$prc" > "$LOG/pctest-judge.txt" 2>&1 || jrc=$?
  if [ $jrc = 0 ] && grep -q '^PCTEST RESULT PASS ' "$LOG/pctest-judge.txt"; then
    res pctest OK "good GDS $(sha256sum "$g" | cut -c1-16) LEF $(sha256sum "$l" | cut -c1-16); $(tail -n 1 "$LOG/pctest-judge.txt"); shape: $(tail -n 1 "$LOG/pctest-shape.txt" | cut -c1-80)"
  else res pctest FAIL "judge exit $jrc: $(tail -n 1 "$LOG/pctest-judge.txt" | cut -c1-600); shape: $(tail -n 1 "$LOG/pctest-shape.txt" | cut -c1-80)"; fi
  rm -f "$d/bad/tt_submission/$TOP.gds"
}

step_overlap() {
  local rc=0
  # the whole output (self-test, then the report) is what gate_b.py reads
  { python3 probe/sram/tools/classify_exceptions.py --self-test && python3 probe/sram/tools/classify_exceptions.py --run-dir "$RUN" --macros "$PROJ/macros" --e1-max $E1_MAX; } \
    > "$LOG/exceptions.txt" 2>&1 || rc=$?
  local s; s="$(grep -E '^SELF-TEST' "$LOG/exceptions.txt" | tail -n 1); $(grep -E '^EXCEPTIONS' "$LOG/exceptions.txt"); $(grep -E '^E1:' "$LOG/exceptions.txt" | cut -c1-160)"
  if [ $rc = 0 ]; then res overlap OK "$s"; else res overlap FAIL "exit $rc; $s"; fi
}

rr_run() { # out_dir inject(""|recovery|removal) expect json
  local d=$1 inj=$2 want=$3 json=$4 rc=0 c period
  rm -rf "$d" && mkdir -p "$d"
  period=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["CLOCK_PERIOD"])' "$RUN/resolved.json") || return 2
  python3 tools/gates/rr_sta.py prepare --run-dir "$RUN" --out "$d" \
    ${inj:+--inject "$inj:$(python3 -c "print(2 * float('$period'))")"} > "$d/prepare.txt" 2>&1 || { cat "$d/prepare.txt" >> "$LOG/rr.txt"; return 2; }
  for c in $(cd "$d" && ls *.vars.tcl | sed 's/\.vars\.tcl$//'); do
    docker run --rm --label "${LABEL:-protoemu.bmsynth=unlabelled}" --name "hj-rr-$c-$$" -e RR_VARS="$d/$c.vars.tcl" -v "$W:$W" -v /work/pdk:/work/pdk:ro -w "$d" "$LL" \
      sta -no_splash -exit "$ROOT/tools/gates/rr_sta.tcl" > "$d/$c.log" 2>&1 || true
  done
  python3 tools/gates/rr_sta.py collect --run-dir "$RUN" --dir "$d" --out "$json" --expect "$want" > "$d/collect.txt" 2>&1 || rc=$?
  cat "$d/collect.txt" >> "$LOG/rr.txt"
  return $rc
}
step_rr() {
  : > "$LOG/rr.txt"
  local bad=0 rc k neg=""
  for k in recovery removal; do
    rc=0; rr_run "$W/rr-neg-$k" "$k" "$k" "$LOG/rr-neg-$k.json" || rc=$?
    if [ $rc = 0 ]; then neg+="$k red; "; else neg+="$k NOT red (rc $rc: $(tail -n 1 "$W/rr-neg-$k/collect.txt" 2>/dev/null)); "; bad=1; fi
  done
  rc=0; rr_run "$W/rr-pos" "" clean "$LOG/rr.json" || rc=$?
  local s; s="$(grep -E '^RR (PASS|FAIL)' "$W/rr-pos/collect.txt" 2>/dev/null)"
  if [ $bad = 0 ] && [ $rc = 0 ]; then res rr OK "negatives: $neg$s"; else res rr FAIL "negatives: $neg clean rc $rc: ${s:-$(tail -n 2 "$W/rr-pos/prepare.txt" 2>/dev/null | tr '\n' ' ')}"; fi
}

step_rtree() {
  need_label rtree || return
  local m; m=$(image_is "$HDL" "$PROTOEMU_HDL_IMAGE_ID") || { res rtree FAIL "$m"; return; }
  local nl=$RUN/final/nl/$TOP.nl.v d=$W/rtree stat f
  [ -s "$nl" ] || { res rtree FAIL "no $nl"; return; }
  stat=$(find "$RUN" -path '*yosys-synthesis*' -name stat.json | head -n 1)
  f=$( [ -n "$stat" ] && python3 tools/synth/sf.py "$stat" 2>&1 | sed -n 's/^SF S=[^ ]* F=\([0-9]*\) .*/\1/p')
  [ -n "$f" ] || { res rtree FAIL "no flip-flop count F from the run's synthesis stat.json ($stat)"; return; }
  rm -rf "$d" && mkdir -p "$d" && cp -r tools/synth "$d/synth" && chown -R 1000:1000 "$d"
  sib --name "hj-rtree-$$" -u 1000 --network none -v "$W:$W" -v /work/pdk:/work/pdk:ro -w "$d" "$HDL" bash -lc "
    set -e
    yosys -q -l yosys.log -p 'read_liberty -lib $TYP_LIB; read_verilog -lib $ROOT/probe/sram/src/RM_IHPSG13_1P_256x16_c2_bm_bist.v; read_verilog -lib $ROOT/probe/sram/src/RM_IHPSG13_1P_512x16_c2_bm_bist.v; read_verilog $nl; hierarchy -top $TOP; write_json nl.json'
    python3 synth/check_reset_tree.py nl.json --liberty $TYP_LIB --top $TOP $BB --expect-flops $f > check.txt 2>&1 || echo \$? > check.rc
    python3 synth/reset_tree_mutants.py nl.json mut --liberty $TYP_LIB --top $TOP $BB > mutants.txt 2>&1 || true
    for m in mut/*.json; do python3 synth/check_reset_tree.py \$m --liberty $TYP_LIB --top $TOP $BB > \${m%.json}.txt 2>&1 || true; done
  " > "$LOG/rtree.log" 2>&1 || { res rtree FAIL "container failed: $(tail -n 3 "$LOG/rtree.log" | tr '\n' ' ')"; return; }
  cp "$d/check.txt" "$LOG/rtree-check.txt" 2>/dev/null; cp "$d/mutants.txt" "$LOG/rtree-mutants.txt" 2>/dev/null
  local real; real=$(grep -E '^RESET TREE (OK|FAIL)' "$d/check.txt" | head -n 1)
  local nm=0 nk=0 badm="" name rule
  while read -r _ name rule _; do
    nm=$((nm + 1))
    if grep -q '^RESET TREE FAIL' "$d/mut/$name.txt" && grep -q "^  - $rule " "$d/mut/$name.txt"; then nk=$((nk + 1)); else badm+=" $name(want FAIL on $rule)"; fi
  done < <(grep '^MUTANT ' "$d/mutants.txt")
  if [ ! -e "$d/check.rc" ] && [[ $real == "RESET TREE OK"* ]] && [ $nm = 4 ] && [ $nk = 4 ]; then
    res rtree OK "$real (expect-flops $f); 4 of 4 mutants FAIL on their rule"
  else res rtree FAIL "${real:-no verdict} (expect-flops $f; $(grep -E '^  - ' "$d/check.txt" | head -n 3 | tr '\n' ' ' | cut -c1-300)); mutants $nk of $nm red (want 4 of 4):$badm"; fi
}

step_gate() {
  local hrc gw rc=0
  hrc=$(sed -n 's/^harden_rc=//p' "$LOG/gds.env" 2>/dev/null); gw=$(sed -n 's/^gds_wall_s=//p' "$LOG/gds.env" 2>/dev/null)
  python3 tools/gates/gate_b.py "$RUN" --precheck "$LOG/precheck-results.md" --exceptions "$LOG/exceptions.txt" \
    --recovery-removal "$LOG/rr.json" --product ${hrc:+--harden-rc "$hrc"} --resolved "$RUN/resolved.json" ${gw:+--gds-wall-s "$gw"} --job-steps "$JOB_STEPS" \
    > "$LOG/gate_b.txt" 2>&1 || rc=$?
  local s; s="$(tail -n 1 "$LOG/gate_b.txt"); $(grep -E '^\[(FAIL|UNVERIFIED)' "$LOG/gate_b.txt" | tr -s ' ' | tr '\n' ' ')"
  if [ $rc = 0 ] && [ "$(tail -n 1 "$LOG/gate_b.txt")" = "G-B PASS" ]; then res gate OK "$s"; else res gate FAIL "exit $rc: $s"; fi
}

step_density() {
  local rc=0
  python3 tools/gates/density.py "$RUN" > "$LOG/density.txt" 2>&1 || rc=$?
  if [ $rc = 0 ]; then res density OK "$(grep -E '^D = |cross-check' "$LOG/density.txt" | tr '\n' ' ' | tr -s ' ')"
  else res density FAIL "exit $rc: $(tail -n 2 "$LOG/density.txt" | tr '\n' ' ')"; fi
}

step_ir() {
  local r; r=$(ls "$RUN"/*-openroad-irdropreport/irdrop.rpt 2>/dev/null)
  [ "$(echo "$r" | grep -c .)" = 1 ] || { res ir FAIL "want exactly one irdrop.rpt, found: ${r:-none}"; return; }
  cp "$r" "$LOG/irdrop.rpt"
  local rc=0; python3 tools/gates/row2d.py ir --ir-rpt "$r" > "$LOG/ir.txt" 2>&1 || rc=$?
  if [ $rc = 0 ] && grep -q '^ROW2D IR ' "$LOG/ir.txt"; then res ir OK "$(grep '^ROW2D IR ' "$LOG/ir.txt")"; else res ir FAIL "exit $rc: $(tail -n 1 "$LOG/ir.txt")"; fi
}

FROZEN_RX='^(MACROS|PDN_CFG|FP_PDN_.*|PDN_.*|FP_OBSTRUCTIONS|.*HALO.*|.*OBSTRUCTION.*|ERROR_ON_ILLEGAL_OVERLAPS|ERROR_ON_MAGIC_DRC|MAGIC_EXT_ABSTRACT_CELLS|CLOCK_PERIOD|DIE_AREA|FP_SIZING|CLOCK_PORT)$'
step_drv() {
  local to=${HJ_DRV_TO:-OpenROAD.STAMidPNR-1} cands=${HJ_DRV_CANDIDATES:-base} c tag kv sdc jsn opt d rc t0 bad=0 n=0
  local IFS_OLD=$IFS
  IFS=';'; set -f; local list=($cands); set +f; IFS=$IFS_OLD
  for c in "${list[@]}"; do
    n=$((n + 1))
    tag=${c%%[:+]*}; kv=""; sdc=""; jsn=""
    [[ $c == *:* ]] && { kv=${c#*:}; kv=${kv%%+*}; }
    # options after the first '+': sdc=REL (appended to the PnR SDC), json=REL (a JSON object merged into the candidate's
    # config.json, frozen keys refused; W6-F3 round 2 part 2, MAIN-NOTE-20261205 item 2 (b)); anything else is refused
    local opts="" optlist=() o_bad=0
    [[ $c == *+* ]] && opts=${c#*+}
    IFS='+'; set -f; [ -n "$opts" ] && optlist=($opts); set +f; IFS=$IFS_OLD
    for opt in "${optlist[@]}"; do
      case $opt in
        sdc=?*) sdc=${opt#sdc=} ;;
        json=?*) jsn=${opt#json=} ;;
        *) info "drv candidate '$c': unknown option +$opt"; o_bad=1 ;;
      esac
    done
    [ "$o_bad" = 0 ] || { bad=1; continue; }
    [[ $tag =~ ^[A-Za-z0-9_-]+$ ]] || { info "drv candidate '$c': bad tag"; bad=1; continue; }
    d=$W/drv-$tag; project_copy "$d"
    if [ -n "$kv" ]; then
      python3 - "$d/src/config.json" "$kv" "$FROZEN_RX" > "$LOG/drv-$tag-config.txt" 2>&1 <<'EOF' || { info "drv $tag: config edit refused: $(cat "$LOG/drv-$tag-config.txt")"; bad=1; continue; }
import json, re, sys
p, kv, frozen = sys.argv[1], sys.argv[2], re.compile(sys.argv[3])
cfg = json.load(open(p))
for item in kv.split(","):
    k, v = item.split("=", 1)
    if frozen.match(k):
        sys.exit(f"{k} is a frozen layout key (tt/harden/config.json line 4) or an owner value: not changed here")
    cfg[k] = json.loads(v)
    print(f"{k} = {json.dumps(cfg[k])}")
json.dump(cfg, open(p, "w"), indent=2)
EOF
    fi
    if [ -n "$jsn" ]; then
      [ -s "$ROOT/$jsn" ] || { info "drv $tag: no $jsn"; bad=1; continue; }
      python3 - "$d/src/config.json" "$ROOT/$jsn" "$jsn" "$FROZEN_RX" >> "$LOG/drv-$tag-config.txt" 2>&1 <<'EOF' || { info "drv $tag: json patch refused: $(tail -n 1 "$LOG/drv-$tag-config.txt")"; bad=1; continue; }
import json, re, sys
p, src, rel, frozen = sys.argv[1], sys.argv[2], sys.argv[3], re.compile(sys.argv[4])
cfg = json.load(open(p))
patch = json.load(open(src))
if not isinstance(patch, dict):
    sys.exit(f"{rel} is not a JSON object")
hit = sorted(k for k in patch if frozen.match(k))
if hit:
    sys.exit(f"{rel} sets frozen layout key(s) {hit} (tt/harden/config.json line 4) or owner values: not changed here")
for k, v in patch.items():
    if k == "//":
        continue
    cfg[k] = v
    print(f"{k} = {json.dumps(v)} (from {rel})")
json.dump(cfg, open(p, "w"), indent=2)
EOF
    fi
    if [ -n "$sdc" ]; then
      [ -s "$ROOT/$sdc" ] || { info "drv $tag: no $sdc"; bad=1; continue; }
      { echo; echo "# W6-F1 N7 candidate $tag: $sdc"; cat "$ROOT/$sdc"; } >> "$d/src/protoemu.sdc"
    fi
    rc=0; t0=$(date +%s)
    librelane_to "$d" "$to" "$LOG/drv-$tag.log" || rc=$?
    local el=$(( $(date +%s) - t0 )) rpts="" s
    for s in "$d"/runs/wokwi/*-openroad-sta*; do
      [ -d "$s" ] || continue
      # per-corner subdirs (STAPrePNR, STAPostPNR) or the step root (STAMidPNR*, the default corner only: run
      # n5n7-20261201T030134Z found 31-/36-openroad-stamidpnr*/checks.rpt at the root)
      for r in "$s"/checks.rpt "$s"/*/checks.rpt; do [ -f "$r" ] && rpts+=" $r"; done
    done
    # shellcheck disable=SC2086
    python3 tools/gates/checks_rpt.py --macro-inst $MACRO_INSTS --label-from-path -- $rpts > "$LOG/drv-$tag-checks.txt" 2>&1
    local rs=""; for s in "$d"/runs/wokwi/*-openroad-repairdesign*/; do [ -d "$s" ] && rs+="$(basename "$s"): $(grep -hE '^\[INFO RSZ-00(3[4-9]|4[0-9])\]|Inserted [0-9]+ (input|output)? ?buffers|Found [0-9]+ (slew|cap|fanout|long wire)' "$s"/*.log 2>/dev/null | tr -s ' ' | tr '\n' ';' | cut -c1-600) "; done
    info "drv $tag: librelane --to $to exit $rc, ${el} s; $(cat "$LOG/drv-$tag-config.txt" 2>/dev/null | tr '\n' ' ')${sdc:+sdc+$sdc }repair: ${rs:-none}"
    grep '^CHECKS ' "$LOG/drv-$tag-checks.txt" | sed "s/^/HJ drv $tag /" | tee -a "$LOG/steps.txt"
    # W6-F2 (A): the timing of the last STA step reached, per corner (the pack does not carry drv-*; R0's typ estimate
    # after global routing read 4.9 ns better than its SPEF, so a candidate is judged at OpenROAD.STAPostPNR)
    python3 - "$d/runs/wokwi" > "$LOG/drv-$tag-timing.txt" 2>&1 <<'EOF'
import glob, json, os, re, sys
run = sys.argv[1]
steps = sorted((d for d in glob.glob(os.path.join(run, "*-openroad-sta*")) if os.path.isdir(d)),
               key=lambda d: int(re.match(r"(\d+)-", os.path.basename(d)).group(1)))
if not steps:
    sys.exit(f"TIMING none: no STA step under {run}")
s = steps[-1]
corner_dirs = [d for d in glob.glob(os.path.join(s, "*")) if os.path.isdir(d)]
src = os.path.join(s, "state_out.json") if corner_dirs else os.path.join(s, "or_metrics_out.json")
try:
    m = json.load(open(src))
except (OSError, ValueError) as e:
    sys.exit(f"TIMING none: {src}: {e}")
m = m.get("metrics", m) if corner_dirs else m
corners = sorted(k.split(":", 1)[1] for k in m if k.startswith("timing__setup__ws__corner:"))
if not corners:
    sys.exit(f"TIMING none: no timing__setup__ws__corner:* in {src}")
def g(k, c, f):
    v = m.get(f"{k}__corner:{c}")
    return "-" if v is None else f % v
for c in corners:
    print(f"TIMING step={os.path.basename(s)} corner={c} setup_ws={g('timing__setup__ws', c, '%.6f')} "
          f"setup_tns={g('timing__setup__tns', c, '%.3f')} setup_vio={g('timing__setup_vio__count', c, '%d')} "
          f"hold_ws={g('timing__hold__ws', c, '%.6f')} hold_vio={g('timing__hold_vio__count', c, '%d')} "
          f"max_slew_vio={g('design__max_slew_violation__count', c, '%d')} max_cap_vio={g('design__max_cap_violation__count', c, '%d')}")
EOF
    grep -E '^TIMING ' "$LOG/drv-$tag-timing.txt" | sed "s/^/HJ drv $tag /" | tee -a "$LOG/steps.txt"
    # W6-F3 round 2 (2026-12-03): the routing report (global-routing overflow per layer, detailed-routing passes, DRC
    # markers by macro frame, antenna, LVS, resizer) with gzip copies of the routing logs and DRC reports in $LOG (the
    # pack carries them), and D (density.py) on the last state's metrics; a report the tool cannot make fails the step
    local rrc=0 drc=0
    rm -f "$LOG/drv-$tag-last-metrics.json"
    python3 env/harden/drv_route.py "$d/runs/wokwi" --copy-to "$LOG" --prefix "drv-$tag-" \
      --metrics-out "$LOG/drv-$tag-last-metrics.json" > "$LOG/drv-$tag-route.txt" 2>&1 || rrc=$?
    grep -E '^ROUTE ' "$LOG/drv-$tag-route.txt" | sed "s/^/HJ drv $tag /" | tee -a "$LOG/steps.txt"
    [ $rrc = 0 ] || { info "drv $tag: drv_route.py exit $rrc: $(tail -n 2 "$LOG/drv-$tag-route.txt" | tr '\n' ' ')"; bad=1; }
    if [ -s "$LOG/drv-$tag-last-metrics.json" ]; then
      python3 tools/gates/density.py "$LOG/drv-$tag-last-metrics.json" > "$LOG/drv-$tag-density.txt" 2>&1 || drc=$?
      info "drv $tag $(grep -E '^D = |cross-check' "$LOG/drv-$tag-density.txt" | tr '\n' ' ' | tr -s ' ')(density.py exit $drc)"
    else
      info "drv $tag D none (no state_out.json reached)"
    fi
    # W6-F3 round 2 part 2 (2026-12-05): the read-only driver probe on the candidate's newest database (header, drv)
    if [ -n "${HJ_DRV_PROBE:-}" ]; then
      local odb prc=0
      odb=$(python3 - "$d/runs/wokwi" "$TOP" <<'EOF'
import glob, os, re, sys
run, top = sys.argv[1:3]
best = None
for p in glob.glob(os.path.join(run, "*", top + ".odb")):
    m = re.match(r"(\d+)-", os.path.basename(os.path.dirname(p)))
    if m and (best is None or int(m.group(1)) > best[0]):
        best = (int(m.group(1)), p)
print(best[1] if best else "")
EOF
)
      if [ ! -f "$ROOT/$HJ_DRV_PROBE" ]; then info "drv $tag: probe $HJ_DRV_PROBE is not a file of the staged tree"; bad=1
      elif [ -z "$odb" ]; then info "drv $tag: probe: no $TOP.odb under $d/runs/wokwi"; bad=1
      else
        sib --name "hj-drvprobe-$tag-$$" -e PROBE_ODB="$odb" -e PROBE_DRIVERS="${HJ_DRV_PROBE_DRIVERS:-}" -v "$W:$W:ro" -w /tmp "$LL" \
          openroad -no_init -exit "$ROOT/$HJ_DRV_PROBE" > "$LOG/drv-$tag-probe.txt" 2>&1 || prc=$?
        grep -E '^PROBE (far|drv|summary|END)( |$)' "$LOG/drv-$tag-probe.txt" | sed "s/^/HJ drv $tag /" | tee -a "$LOG/steps.txt"
        if [ $prc != 0 ] || ! grep -q '^PROBE END' "$LOG/drv-$tag-probe.txt"; then
          info "drv $tag: probe rc $prc, no PROBE END or a failed run: $(tail -n 2 "$LOG/drv-$tag-probe.txt" | tr '\n' ' ' | cut -c1-300)"; bad=1
        fi
      fi
    fi
    [ $rc = 0 ] && grep -q '^CHECKS ' "$LOG/drv-$tag-checks.txt" || bad=1
  done
  if [ $bad = 0 ]; then res drv OK "$n candidate(s) ran to $to; per-corner CHECKS lines above"; else res drv FAIL "a candidate did not run to $to or gave no CHECKS lines"; fi
}

step_pack() {
  local P=$W/pack-$NAME f d
  rm -rf "$P" "$OUT/pack-$NAME.tgz" && mkdir -p "$P/run/final" "$P/run/reports" "$P/logs"
  if [ -d "$RUN" ]; then
    for f in "$RUN"/final/metrics.json "$RUN"/final/metrics.csv "$RUN"/final/sdc/*.sdc "$RUN"/resolved.json "$RUN"/flow.log; do [ -f "$f" ] && cp "$f" "$P/run/final/"; done
    for f in "$RUN"/final/nl/*.nl.v "$RUN"/final/pnl/*.pnl.v; do [ -f "$f" ] && gzip -9c "$f" > "$P/run/final/$(basename "$f").gz"; done
    for d in "$RUN"/*/reports; do [ -d "$d" ] && mkdir -p "$P/run/reports/$(basename "$(dirname "$d")")" && cp -a "$d/." "$P/run/reports/$(basename "$(dirname "$d")")/"; done
    for d in "$RUN"/*-openroad-sta*/ "$RUN"/*-openroad-irdropreport/ "$RUN"/*-openroad-generatepdn/ "$RUN"/*-magic-spiceextraction/ "$RUN"/*-magic-drc/ "$RUN"/*-netgen-lvs/; do
      [ -d "$d" ] || continue
      (cd "$d" && find . -type f \( -name '*.rpt' -o -name '*.log' -o -name '*.txt' -o -name 'feedback.txt' -o -name '*.json' \) -size -20M -print0 \
         | tar --null -T - -cf -) | (mkdir -p "$P/run/reports/$(basename "$d")" && cd "$P/run/reports/$(basename "$d")" && tar -xf -)
    done
    find "$P/run/reports" -type f -size +1M ! -name '*.gz' -exec gzip -9 {} +
    (cd "$RUN" && find . -type f \( -name '*.gds' -o -name '*.lef' -o -name '*.spef' -o -name '*.odb' -o -name '*.def' \) -path './final/*' -print0 | sort -z | xargs -0 -r sha256sum) > "$P/big-files.sha256"
  fi
  [ -d "$PROJ/tt_submission" ] && (cd "$PROJ/tt_submission" && find . -type f -print0 | sort -z | xargs -0 -r sha256sum) > "$P/tt_submission.sha256"
  cp "$LOG"/* "$P/logs/" 2>/dev/null || true
  (cd "$P" && find . -type f ! -name manifest.sha256 -print0 | sort -z | xargs -0 sha256sum > manifest.sha256)
  tar -C "$W" -czf "$OUT/pack-$NAME.tgz" "pack-$NAME"
  local bytes; bytes=$(stat -c %s "$OUT/pack-$NAME.tgz")
  echo "pack_bytes=$bytes" > "$LOG/pack.env"
  cp "$P/big-files.sha256" "$OUT/big-files.sha256" 2>/dev/null || true
  res pack OK "out/pack-$NAME.tgz $bytes bytes, $(wc -l < "$P/manifest.sha256") files, sha256 $(sha256sum "$OUT/pack-$NAME.tgz" | cut -c1-64); big files (stay here): $(wc -l < "$P/big-files.sha256" 2>/dev/null || echo 0)"
}

step_row2d() {
  local gw pb r rc=0
  gw=$(sed -n 's/^gds_wall_s=//p' "$LOG/gds.env" 2>/dev/null); pb=$(sed -n 's/^pack_bytes=//p' "$LOG/pack.env" 2>/dev/null)
  r=$(ls "$RUN"/*-openroad-irdropreport/irdrop.rpt 2>/dev/null | head -n 1)
  [ -n "$gw" ] && [ -n "$pb" ] && [ -n "$r" ] || { res row2d FAIL "need gds_wall_s (gds), pack_bytes (pack) and irdrop.rpt: '$gw' '$pb' '$r'"; return; }
  if [ -n "${HJ_ROW2D_LIMITS:-}" ]; then
    python3 tools/gates/row2d.py judge --limits "$ROOT/$HJ_ROW2D_LIMITS" --ir-rpt "$r" --metrics "$RUN/final/metrics.json" --gds-wall-s "$gw" --pack-bytes "$pb" > "$LOG/row2d.txt" 2>&1 || rc=$?
  else
    python3 tools/gates/row2d.py set --ir-rpt "$r" --metrics "$RUN/final/metrics.json" --gds-wall-s "$gw" --pack-bytes "$pb" --out "$OUT/row2d-limits.json" > "$LOG/row2d.txt" 2>&1 || rc=$?
  fi
  if [ $rc = 0 ] && grep -qE '^ROW2D (SET|JUDGE) ' "$LOG/row2d.txt"; then res row2d OK "$(grep -E '^ROW2D (SET|JUDGE) ' "$LOG/row2d.txt")"; else res row2d FAIL "exit $rc: $(tail -n 2 "$LOG/row2d.txt" | tr '\n' ' ')"; fi
}

step_summary() {
  {
    echo "== W6 harden job $NAME summary ($(stamp)); PROJ $PROJ"
    echo "== host"; cat "$LOG/host.txt" 2>/dev/null; echo "cpus $(nproc), memory $(free -m | awk '/Mem:/{print $2}') MiB"
    echo "== steps"; cat "$LOG/steps.txt"
    echo "== gds"; cat "$LOG/gds.env" 2>/dev/null
    echo "== LibreLane step runtimes, slowest first"; grep -v ' -$' "$LOG/step-runtimes.txt" 2>/dev/null | sort -k2 -r | head -15
    echo "== metrics"
    python3 - "$RUN/final/metrics.json" <<'EOF' 2>&1
import json, re, sys
m = json.load(open(sys.argv[1]))
pat = re.compile(r"^(design__instance__(count|area)(__macros|__stdcell)?$|design__instance__utilization|magic__illegal_overlap__count"
                 r"|magic__drc_error__count|design__lvs_|route__drc_errors|route__antenna_violation__count|antenna__violating"
                 r"|timing__(setup|hold)__ws|timing__(setup|hold)_vio__count|design__power_grid_violation__count"
                 r"|design__max_(slew|cap|fanout)_violation__count|ir__|power__)")
for k in sorted(m):
    if pat.search(k):
        print(k, m[k])
EOF
  } > "$OUT/summary.txt" 2>&1
  res summary OK "out/summary.txt"
}

STOP_ON_FAIL=" prep pdnpos pdnneg "
for s in "$@"; do
  STEPS_RUN="$STEPS_RUN $s"
  if ! declare -F "step_$s" > /dev/null; then res "$s" FAIL "unknown step"; break; fi
  f0=$fail
  "step_$s"
  if [ "$fail" != "$f0" ] && [[ $STOP_ON_FAIL == *" $s "* ]]; then info "stop: $s failed, later steps not run"; break; fi
done
mkdir -p "$OUT/logs" && cp "$LOG"/*.txt "$LOG"/*.env "$LOG"/*.res "$LOG"/*.md "$LOG"/*.json "$OUT/logs/" 2>/dev/null
# the step logs too (precheck, gl, drv, pdn, LibreLane stdout), each cut to its last 2 MB (run n5n7-20261201T030134Z: a precheck that
# failed in 7 s left no results.md and its .log stayed on the build machine)
for f in "$LOG"/*.log; do [ -f "$f" ] && tail -c 2000000 "$f" > "$OUT/logs/$(basename "$f")"; done
echo "HJ SUMMARY ok=$ok fail=$fail steps=[${STEPS_RUN# }]" | tee -a "$LOG/steps.txt"
[ $fail = 0 ]
