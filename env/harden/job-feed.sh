#!/usr/bin/env bash
# job-feed.sh: run ONE step of the committed harden job (env/harden/harden-job.sh) on this host on prepared inputs, so the
# step verdicts can be fed bad cases without a LibreLane run (W6-F1c item 9, 2026-12-02, ruling W6-30; blind cases W6-E
# X01-X04 were "not fed"). Contract: docs/plans/w6-f1/README.md section 9. Nothing leaves this host (no docker, no build
# machine, no network): LibreLane (`python -m librelane`) and tt-support-tools (`tt/tt_tool.py`) are stubs that replay what
# is given here; everything else (the step's own verdict code, python3 helpers) is the real job.
# The job and its files are those committed at --pkg (default HEAD), staged by env/harden/harden.sh --stage-only from the P
# view of hw pin 7a004fa (docs/plans/w6-f2/r0-input/P/protoemu_chip.v, design ID 0x3170A23F); the fake project PROJ gets
# the staged tt/harden/{config.json,protoemu.sdc,protoemu_pdn.tcl} in src/ and the stub tt/tt_tool.py.
#   usage: tools/hostguard/hostguard.sh bash env/harden/job-feed.sh --step STEP --work DIR [--pkg REV] [feeds]
#   --step     pdnpos | pdnneg | pdnbad | gds | drv | prep | gltest (prep and gltest: W6-F1d item 4, 2026-12-02, ruling
#              W6-33 (2), blind cases W6-E part 3 X06, X07)
#   --work DIR must not exist: DIR/stage (the staged tree, the job's ROOT), DIR/proj (PROJ), DIR/logs (the job's logs)
#   feeds (all optional):
#     --librelane-log FILE  pdn*: becomes the GeneratePDN log runs/wokwi/40-openroad-generatepdn/feed.log of the run
#     --librelane-rc N      pdn*, drv: the exit code of the stub LibreLane (default 0)
#     --run-dir DIR         drv (any LibreLane step): copied into runs/wokwi/ of every run, e.g. NN-openroad-sta*/<corner>/
#                           checks.rpt and state_out.json, as LibreLane leaves them
#     --harden-log FILE     gds: printed by `tt_tool.py --harden`; --harden-rc N its exit code (default 0)
#     --submission-rc N     gds: exit code of `tt_tool.py --create-tt-submission` (default 0); --no-gds: it writes no
#                           tt_submission/<top>.gds (otherwise a one-line stand-in)
#     --set HJ_KEY=VALUE    into hj.env (harden.sh --set; e.g. HJ_DRV_TO, HJ_DRV_CANDIDATES)
#     --stage-design-id S   any step: after staging, the staged DESIGN_ID becomes the one line S (any text up to 64
#                           characters, also malformed) and SHA256SUMS is re-made: a stage harden.sh itself refuses to make
#     --stage-chip FILE     any step: likewise the staged tt/src/protoemu_chip.v becomes FILE (any chip view)
#     --gl-walk 0xXXXXXXXX  gltest (required): the stub simulator's chip answers the O7 identity walk with this value; the
#                           netlist PROJ/tt_submission/<top>.v carries it. The stub `make` (in place of test/tt/gl's cocotb
#                           run) passes iff it equals EXPECT_DESIGN_ID as an integer, else prints "AssertionError: identity
#                           walk read 0x..., expected design ID 0x..." as test_protoemu_gl.py does; after the job
#                           job-feed prints "job-feed stub make calls: N[: EXPECT_DESIGN_ID=... GATES=...; ...]"
# prep: the job's real prep up to its fetch of the pinned template, which a stub git makes fail (no network, no PDK
# here): prep is never OK under job-feed; its checks before the fetch (staged tree vs SHA256SUMS, product config check,
# make_pdn up to date, DESIGN_ID's form, the design ID in the chip by env/harden/design-id.sh) give their own FAIL line,
# and a passed design-ID check shows as the line "HJ prep: design ID ..." before "HJ prep FAIL fetch of the pinned ...".
# Prints the job's output (its "HJ <step> OK|FAIL ..." line, "HJ SUMMARY ...") and exits with the job's exit code (0 iff the
# step is OK). The job run is bounded by `timeout 300` (rc 124). Usage errors: one line "job-feed: ...", exit 2.
# Tests: env/harden/test-job-feed.sh.
set -uo pipefail
die() { echo "job-feed: $*" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/../.." && pwd)
VIEW=$REPO/docs/plans/w6-f2/r0-input/P/protoemu_chip.v
STEP= WORK= PKG=HEAD LLLOG= LLRC=0 RUNDIR= HLOG= HRC=0 SUBRC=0 NOGDS=0 SDID= SDID_SET=0 SCHIP= GLWALK=
SETS=()
while [ $# -gt 0 ]; do
  case $1 in
    --step) STEP=${2-}; shift 2 ;;
    --work) WORK=${2-}; shift 2 ;;
    --pkg) PKG=${2-}; shift 2 ;;
    --librelane-log) LLLOG=${2-}; shift 2 ;;
    --librelane-rc) LLRC=${2-}; shift 2 ;;
    --run-dir) RUNDIR=${2-}; shift 2 ;;
    --harden-log) HLOG=${2-}; shift 2 ;;
    --harden-rc) HRC=${2-}; shift 2 ;;
    --submission-rc) SUBRC=${2-}; shift 2 ;;
    --no-gds) NOGDS=1; shift ;;
    --set) SETS+=(--set "${2-}"); shift 2 ;;
    --stage-design-id) SDID=${2-}; SDID_SET=1; shift 2 ;;
    --stage-chip) SCHIP=${2-}; shift 2 ;;
    --gl-walk) GLWALK=${2-}; shift 2 ;;
    *) die "unknown argument: $1" ;;
  esac
done
case $STEP in pdnpos|pdnneg|pdnbad|gds|drv|prep|gltest) ;; *) die "--step must be one of pdnpos pdnneg pdnbad gds drv prep gltest (got '$STEP')" ;; esac
[ "$STEP" != gltest ] || [ -n "$GLWALK" ] || die "--step gltest needs --gl-walk 0xXXXXXXXX (the walk value of the stub chip)"
[ -z "$GLWALK" ] || [[ $GLWALK =~ ^0x[0-9A-Fa-f]{8}$ ]] || die "--gl-walk must be 0x followed by 8 hex digits (got '$GLWALK')"
[ $SDID_SET = 0 ] || { [[ $SDID != *$'\n'* ]] && [ ${#SDID} -le 64 ]; } || die "--stage-design-id must be one line of at most 64 characters"
[ -z "$SCHIP" ] || { [ -f "$SCHIP" ] && [ -r "$SCHIP" ]; } || die "cannot read --stage-chip $SCHIP"
[ -n "$WORK" ] || die "--work DIR is required"
[ ! -e "$WORK" ] || die "--work $WORK exists (give a new directory)"
for f in "$LLLOG" "$HLOG"; do [ -z "$f" ] || { [ -f "$f" ] && [ -r "$f" ]; } || die "cannot read $f"; done
[ -z "$RUNDIR" ] || [ -d "$RUNDIR" ] || die "cannot read --run-dir $RUNDIR (not a directory)"
for n in "$LLRC" "$HRC" "$SUBRC"; do [[ $n =~ ^[0-9]{1,3}$ ]] || die "an exit code must be 0..255 (got '$n')"; done
mkdir -p "$WORK" || die "cannot create $WORK"
WORK=$(cd "$WORK" && pwd)
F=$WORK/feed P=$WORK/proj
bash "$REPO/env/harden/harden.sh" --pin 7a004fa --pkg "$PKG" --name job-feed --limit 300 --steps "$STEP" --stage-only \
  --view "$VIEW" --design-id 0x3170A23F --out "$WORK" "${SETS[@]}" > "$WORK/stage.txt" 2>&1 \
  || die "staging with env/harden/harden.sh failed: $(tail -n 1 "$WORK/stage.txt")"
mkdir -p "$F" "$P/src" "$P/tt" "$P/test" "$WORK/bin" || die "cannot create the work folders"
# a stage harden.sh refuses to make (W6-F1d item 4): replace DESIGN_ID or the chip, then SHA256SUMS as harden.sh makes it
if [ $SDID_SET = 1 ] || [ -n "$SCHIP" ]; then
  [ $SDID_SET = 0 ] || printf '%s\n' "$SDID" > "$WORK/stage/DESIGN_ID" || die "cannot write the staged DESIGN_ID"
  [ -z "$SCHIP" ] || cp "$SCHIP" "$WORK/stage/tt/src/protoemu_chip.v" || die "cannot copy --stage-chip $SCHIP"
  (cd "$WORK/stage" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS) || die "cannot re-make SHA256SUMS"
fi
cp "$WORK/stage/tt/harden/config.json" "$WORK/stage/tt/harden/protoemu.sdc" "$WORK/stage/tt/harden/protoemu_pdn.tcl" "$P/src/" \
  || die "cannot copy the staged tt/harden files"
[ -n "$LLLOG" ] && cp "$LLLOG" "$F/librelane.log"
[ -n "$HLOG" ] && cp "$HLOG" "$F/harden.log"
[ -n "$RUNDIR" ] && cp -a "$RUNDIR/." "$F/run/"
echo "$LLRC" > "$F/librelane.rc"; echo "$HRC" > "$F/harden.rc"; echo "$SUBRC" > "$F/submission.rc"
[ $NOGDS = 1 ] && : > "$F/no-gds"
cat > "$P/tt/tt_tool.py" <<EOF
#!/usr/bin/env bash
# job-feed.sh stub of tt-support-tools' tt_tool.py (cwd = the project or a copy of it)
F='$F'
case "\$1" in
  --create-user-config) exit 0 ;;
  --harden) [ -f "\$F/harden.log" ] && cat "\$F/harden.log"; exit "\$(cat "\$F/harden.rc")" ;;
  --print-warnings|--print-stats|--print-cell-category) echo "job-feed stub tt_tool.py \$1"; exit 0 ;;
  --create-tt-submission)
    rc=\$(cat "\$F/submission.rc")
    if [ "\$rc" = 0 ] && [ ! -e "\$F/no-gds" ]; then mkdir -p tt_submission && echo "job-feed stand-in" > tt_submission/tt_um_hgdfub_protoemu.gds; fi
    exit "\$rc" ;;
esac
echo "job-feed stub tt_tool.py: not fed: \$*" >&2; exit 9
EOF
cat > "$WORK/bin/python" <<EOF
#!/usr/bin/env bash
# job-feed.sh stub: 'python -m librelane ...' replays the feeds in the current run folder; anything else is python3
F='$F'
if [ "\${1:-}" = -m ] && [ "\${2:-}" = librelane ]; then
  mkdir -p runs/wokwi
  [ -d "\$F/run" ] && cp -a "\$F/run/." runs/wokwi/
  if [ -f "\$F/librelane.log" ]; then mkdir -p runs/wokwi/40-openroad-generatepdn && cp "\$F/librelane.log" runs/wokwi/40-openroad-generatepdn/feed.log; fi
  echo "job-feed stub librelane \$*"
  exit "\$(cat "\$F/librelane.rc")"
fi
exec python3 "\$@"
EOF
chmod +x "$P/tt/tt_tool.py" "$WORK/bin/python"
if [ "$STEP" = prep ]; then   # the fetch of the pinned template must not reach the network
  printf '#!/bin/sh\necho "job-feed stub git: no network" >&2\nexit 97\n' > "$WORK/bin/git" && chmod +x "$WORK/bin/git" || die "cannot write the stub git"
fi
if [ "$STEP" = gltest ]; then
  mkdir -p "$P/tt_submission" && printf '// job-feed stub netlist\n// WALK %s\n' "$GLWALK" > "$P/tt_submission/tt_um_hgdfub_protoemu.v" \
    || die "cannot write the stub netlist"
  cat > "$WORK/bin/make" <<EOF
#!/usr/bin/env bash
# job-feed.sh stub of make in test/tt/gl (cwd PROJ/test): the chip answers the identity walk with the WALK value of
# gate_level_netlist.v; the test passes iff it equals EXPECT_DESIGN_ID (an integer, as test_protoemu_gl.py reads it)
F='$F'
echo "EXPECT_DESIGN_ID=\${EXPECT_DESIGN_ID-unset} GATES=\${GATES-unset}" >> "\$F/make-calls.txt"
walk=\$(sed -n 's|^// WALK \(0x[0-9A-Fa-f]\{8\}\)\$|\1|p' gate_level_netlist.v 2>/dev/null)
want=\${EXPECT_DESIGN_ID-}
if [ -n "\$walk" ] && [[ \$want =~ ^(0x)?[0-9A-Fa-f]{1,8}\$ ]] && [ \$((walk)) = \$((16#\${want#0x})) ]; then
  echo "GLSPEED mode=gl cycles=1 wall_s=1.00 cycles_per_s=1.0" > glspeed.txt
  echo '<testsuites><testsuite><testcase name="test_identity_walk"/></testsuite></testsuites>' > results.xml
  echo "** TESTS=1 PASS=1 FAIL=0 SKIP=0 **"; exit 0
fi
if [ -n "\$walk" ] && [[ \$want =~ ^(0x)?[0-9A-Fa-f]{1,8}\$ ]]; then
  printf 'AssertionError: identity walk read 0x%08X, expected design ID 0x%08X\n' \$((walk)) \$((16#\${want#0x}))
else echo "AssertionError: EXPECT_DESIGN_ID '\$want' or the netlist walk '\$walk' unusable"; fi
echo '<testsuites><testsuite><testcase name="test_identity_walk"><failure/></testcase></testsuite></testsuites>' > results.xml
echo "** TESTS=1 PASS=0 FAIL=1 SKIP=0 **"; exit 2
EOF
  chmod +x "$WORK/bin/make"; : > "$F/make-calls.txt"
fi
rc=0
(cd "$WORK/stage" && PATH="$WORK/bin:$PATH" PDK_ROOT=/nonexistent BMSYNTH_LABEL=protoemu.bmsynth=job-feed \
  timeout 300 bash env/harden/harden-job.sh "$STEP") || rc=$?
if [ "$STEP" = gltest ]; then
  n=$(grep -c . "$F/make-calls.txt"); calls=$(paste -sd ';' "$F/make-calls.txt" | sed 's/;/; /g')
  echo "job-feed stub make calls: $n${calls:+: $calls}"
fi
exit $rc
