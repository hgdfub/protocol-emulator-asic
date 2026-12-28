#!/usr/bin/env bash
# Tests for env/harden/job-feed.sh (W6-F1c item 9, 2026-12-02; written before the tool; prep and gltest cases W6-F1d item 4,
# 2026-12-02, written before that change): one step of the committed harden
# job runs on this host on prepared inputs (stub LibreLane and tt_tool), so the step verdicts the blind cases W6-E X01-X04
# could not feed (PPSRAM log, gds FAIL block, drv TIMING lines) can be fed. Inputs: the PDN log lines of the contract
# (docs/plans/w6-f1/README.md section 9), LibreLane's deferred-error block of run w6f2-r0-20261201T060429Z (as
# env/harden/test-harden-job.sh), R0's STAPostPNR checks.rpt and final metrics (docs/plans/w6-f2/r0/key/).
#   usage: tools/hostguard/hostguard.sh bash env/harden/test-job-feed.sh
#   JOB_FEED_UNDER_TEST=<path>  run the cases against another copy
# Each feed run is bounded (job-feed's own 300 s job bound; this test adds `timeout 400`). Prints PASS/FAIL per case and
# "JOB-FEED-TEST SUMMARY ok=N wrong=M"; exit 0 iff wrong=0.
set -uo pipefail
REPO=$(cd "$(dirname "$0")/../.." && pwd)
SUT=${JOB_FEED_UNDER_TEST:-$REPO/env/harden/job-feed.sh}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok=0 wrong=0
pass() { echo "PASS $1"; ok=$((ok + 1)); }
fail() { echo "FAIL $1: $2"; wrong=$((wrong + 1)); }
feed() { # name want-rc step-line-regex -- job-feed args (--work is added)
  local name=$1 want=$2 pat=$3 rc=0 out line; shift 4
  out=$(timeout 400 bash "$SUT" --work "$T/$name" "$@" 2>&1) || rc=$?
  line=$(grep -E '^(HJ [a-z0-9]+ (OK|FAIL)|job-feed: )' <<<"$out" | grep -v '^HJ SUMMARY' | tail -n 1)
  LAST=$out
  if [ "$rc" = "$want" ] && grep -qE -- "$pat" <<<"$line"; then pass "$name (rc=$rc)"
  else fail "$name" "rc=$rc want $want; line '$(cut -c1-300 <<<"$line")' want /$pat/; $(tail -n 2 <<<"$out" | tr '\n' ' ' | cut -c1-200)"; fi
}
OKL='PPSRAM EXPECTED OK macros 4 crossings 32 pins 12 tall VPWR 26 VGND 26'
printf '[INFO] PPSRAM core.rec_sram VDD! runs inside x 1.0 .. 2.0\n%s\n' "$OKL" > "$T/pdn-ok.log"
printf '%s\n' "${OKL/crossings 32/crossings 31}" > "$T/pdn-31.log"
printf '[ERROR] PPSRAM BAD core.rec_sram VDD!: 3 stripes, want 4\n' > "$T/pdn-bad.log"
cat > "$T/gds-error.log" <<'EOF'
[09:39:49] ERROR    The following error was encountered while    __main__.py:189
                    running the flow:
                    One or more deferred errors were
                    encountered:
                    Setup violations found in the following
                    corners:
                    * nom_slow_1p08V_125C
[09:39:49] ERROR    LibreLane will now quit.                     __main__.py:190
EOF
K=$REPO/docs/plans/w6-f2/r0/key
R=$T/run; mkdir -p "$R/43-openroad-stamidpnr-3"
for c in nom_fast_1p32V_m40C nom_slow_1p08V_125C nom_typ_1p20V_25C; do mkdir -p "$R/55-openroad-stapostpnr/$c"; cp "$K/stapostpnr-$c-checks.rpt" "$R/55-openroad-stapostpnr/$c/checks.rpt"; done
python3 -c 'import json, sys; json.dump({"metrics": json.load(open(sys.argv[1]))}, open(sys.argv[2], "w"))' "$K/metrics.json" "$R/55-openroad-stapostpnr/state_out.json"
echo '{"timing__setup__ws__corner:nom_typ_1p20V_25C": 6.60604}' > "$R/43-openroad-stamidpnr-3/or_metrics_out.json"

# PDN log verdicts (README section 9 pdnpos / pdnneg / pdnbad; X01, X02)
feed pdnpos-ok 0 "^HJ pdnpos OK $OKL\$" -- --step pdnpos --librelane-log "$T/pdn-ok.log"
feed pdnpos-31 1 '^HJ pdnpos FAIL exit 0; want exactly' -- --step pdnpos --librelane-log "$T/pdn-31.log"
feed pdnpos-rc1 1 '^HJ pdnpos FAIL exit 1;' -- --step pdnpos --librelane-log "$T/pdn-ok.log" --librelane-rc 1
feed pdnneg-bad 0 '^HJ pdnneg OK red as required: exit 1, .*PPSRAM BAD' -- --step pdnneg --librelane-log "$T/pdn-bad.log" --librelane-rc 1
feed pdnneg-setup 1 '^HJ pdnneg FAIL exit 95, 1 BAD lines' -- --step pdnneg --librelane-log "$T/pdn-bad.log" --librelane-rc 95
feed pdnneg-nobad 1 '^HJ pdnneg FAIL exit 1, 0 BAD lines' -- --step pdnneg --librelane-log "$T/pdn-ok.log" --librelane-rc 1
feed pdnbad-bad 0 '^HJ pdnbad OK red as required' -- --step pdnbad --librelane-log "$T/pdn-bad.log" --librelane-rc 1
# the gds step (F2 section 7; X03)
feed gds-fail 1 '^HJ gds FAIL harden_rc=1 .*submission_rc=skipped .*Setup violations found in the following corners: \* nom_slow_1p08V_125C' -- --step gds --harden-log "$T/gds-error.log" --harden-rc 1
feed gds-ok 0 '^HJ gds OK harden_rc=0 harden_wall_s=[0-9]+ submission_rc=0 gds_wall_s=[0-9]+$' -- --step gds
feed gds-nogds 1 '^HJ gds FAIL harden_rc=0 .*submission_rc=0 .*no tt_submission/tt_um_hgdfub_protoemu\.gds' -- --step gds --no-gds
# drv TIMING lines (F2 section 7; X04)
feed drv-timing 0 '^HJ drv OK 1 candidate\(s\) ran to OpenROAD\.STAPostPNR' -- --step drv --run-dir "$R" --set HJ_DRV_TO=OpenROAD.STAPostPNR
if grep -qE '^HJ drv base TIMING step=55-openroad-stapostpnr corner=nom_slow_1p08V_125C setup_ws=-9\.266627 setup_tns=-6337\.412 setup_vio=1632 hold_ws=0\.617368 hold_vio=0 max_slew_vio=259 max_cap_vio=26$' <<<"$LAST" \
   && grep -q '^HJ drv base CHECKS ' <<<"$LAST"; then pass drv-timing-lines
else fail drv-timing-lines "no slow-corner TIMING line with R0's values or no CHECKS line: $(grep '^HJ drv' <<<"$LAST" | cut -c1-160 | tr '\n' '|')"; fi
# ---- W6-F1d item 4 (2026-12-02, ruling W6-33 (2); written before the change; blind cases W6-E part 3 X06, X07) ----
# prep (X06): the job's own prep on a stage harden.sh would refuse to make (--stage-design-id / --stage-chip replace the
# staged file after staging, SHA256SUMS re-made); a stub git makes the fetch fail (no network), so prep is never OK here:
# a passed design-ID check shows as the line "HJ prep: design ID ..." before "HJ prep FAIL fetch of the pinned ...".
feed prep-id-passes 1 '^HJ prep FAIL fetch of the pinned template' -- --step prep
if grep -qE '^HJ prep: design ID 0x3170A23F: .*READ word u_host_if\$hif_rword: 0x0038 -> 0x3170, 0x0039 -> 0xA23F$' <<<"$LAST"; then pass prep-id-line
else fail prep-id-line "no 'HJ prep: design ID' line: $(grep '^HJ prep' <<<"$LAST" | cut -c1-200 | tr '\n' '|')"; fi
feed prep-id-swapped 1 '^HJ prep FAIL tt/src/protoemu_chip.v does not carry design ID 0xA23F3170 ' -- --step prep --stage-design-id 0xA23F3170
feed prep-id-malformed 1 "^HJ prep FAIL DESIGN_ID is '0x3170A23', want 0x followed by 8 hex digits" -- --step prep --stage-design-id 0x3170A23
awk '$0 == "    assign _13289 = _4858[0:0];" { print "    assign _13289 = _42[0:0];"; next } { print }' "$REPO/docs/plans/w6-f2/r0-input/P/protoemu_chip.v" > "$T/otherbus.v"
feed prep-chip-otherbus 1 '^HJ prep FAIL tt/src/protoemu_chip.v does not carry design ID 0x3170A23F .*READ 0x38' -- --step prep --stage-chip "$T/otherbus.v"
# gltest (X07): a stub make stands in for the simulator: the identity walk reads the --gl-walk value carried by the netlist
# tt_submission/<top>.v and the test passes iff it equals EXPECT_DESIGN_ID (as test/tt/gl/test_protoemu_gl.py judges);
# job-feed prints the calls the stub got ("job-feed stub make calls: N[: ...]")
feed gltest-ok 0 '^HJ gltest OK make_rc=0 TESTS=1 PASS=1 FAIL=0 SKIP=0 xml_failures=0 xml_errors=0; GLSPEED' -- --step gltest --gl-walk 0x3170A23F
grep -qx 'job-feed stub make calls: 1: EXPECT_DESIGN_ID=0x3170A23F GATES=yes' <<<"$LAST" && pass gltest-ok-calls || fail gltest-ok-calls "$(grep 'stub make' <<<"$LAST")"
feed gltest-walk-differs 1 '^HJ gltest FAIL .*identity walk read 0x3170A23E, expected design ID 0x3170A23F' -- --step gltest --gl-walk 0x3170A23E
feed gltest-id-malformed 1 "^HJ gltest FAIL DESIGN_ID is '0x3170A23', want 0x followed by 8 hex digits" -- --step gltest --gl-walk 0x3170A23F --stage-design-id 0x3170A23
grep -qx 'job-feed stub make calls: 0' <<<"$LAST" && pass gltest-id-malformed-no-sim || fail gltest-id-malformed-no-sim "$(grep 'stub make' <<<"$LAST")"
feed gltest-expect-refused 1 "^HJ gltest FAIL HJ_GL_EXPECT='0x3170A23F' is refused" -- --step gltest --gl-walk 0x3170A23F --set HJ_GL_EXPECT=0x3170A23F
feed gltest-no-walk 2 '^job-feed: --step gltest needs --gl-walk' -- --step gltest
feed gl-walk-form 2 '^job-feed: --gl-walk must be 0x' -- --step gltest --gl-walk 3170A23F
feed stage-chip-missing 2 '^job-feed: cannot read' -- --step prep --stage-chip "$T/none.v"
feed stage-id-newline 2 '^job-feed: --stage-design-id must be one line' -- --step prep --stage-design-id "$(printf '0x3170A23F\n0x1')"
# refusals (exit 2, nothing run)
feed step-not-fed 2 '^job-feed: --step must be one of' -- --step precheck   # was --step gltest; W6-F1d item 4 feeds gltest (own commit)
mkdir -p "$T/exists"
feed work-exists 2 '^job-feed: --work .* exists' -- --step gds --work "$T/exists"
feed log-missing 2 '^job-feed: cannot read' -- --step pdnpos --librelane-log "$T/none.log"
echo "JOB-FEED-TEST SUMMARY ok=$ok wrong=$wrong"
[ $wrong = 0 ]
