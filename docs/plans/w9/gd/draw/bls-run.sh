#!/usr/bin/env bash
# G-D draw (2026-12-21; byte copy of docs/plans/w6-g-seed/bls-run.sh except these two header lines): offline BLS check
# from ROUND instead of written in): offline BLS check of the r* beacons in the drand image (protoemu-drand:w3,
# --network none), staged with tools/drand and docs/plans/2026-09-29-drand at the reported commit.
#   usage: bash bls-run.sh ROUND BEACON.json [BEACON.json ...]
# Runs two negative controls that must FAIL (verify_bls.mjs exit 1), then verify_bls.mjs on the given beacons, which
# must all pass (exit 0). Prints "BLS RUN: PASS" or "BLS RUN: FAIL (...)" and exits 0 or 1.
#   neg/beacon-othersig-ROUND.json        round field ROUND, signature and randomness of round 34108367 (the
#                                         2026-11-19 official beacon): round and sha256 checks pass, the BLS check
#                                         must not
#   neg/beacon-wronground-ROUND+1.json    the r* signature and randomness with round field ROUND+1, checked as round
#                                         ROUND+1: the BLS check must not pass
set -u
[ $# -ge 2 ] || { echo "usage: bash bls-run.sh ROUND BEACON.json [...]"; exit 2; }
R=$1; shift
R1=$((R + 1))
INFO=docs/plans/2026-09-29-drand/info_api_52db9ba7.json
bad=()
echo "== negative control 1: other round's signature under round field $R (must FAIL)"
node tools/drand/verify_bls.mjs --info "$INFO" --round "$R" "neg/beacon-othersig-$R.json"; r=$?
echo "neg1_rc=$r"; [ "$r" = 1 ] || bad+=("neg1 rc $r")
echo "== negative control 2: r* signature under round field $R1 (must FAIL)"
node tools/drand/verify_bls.mjs --info "$INFO" --round "$R1" "neg/beacon-wronground-$R1.json"; r=$?
echo "neg2_rc=$r"; [ "$r" = 1 ] || bad+=("neg2 rc $r")
echo "== beacons: round $R, $*"
node tools/drand/verify_bls.mjs --info "$INFO" --round "$R" "$@"; v=$?
echo "verify_rc=$v"; [ "$v" = 0 ] || bad+=("verify rc $v")
if [ ${#bad[@]} -eq 0 ]; then echo "BLS RUN: PASS"; exit 0; fi
echo "BLS RUN: FAIL (${bad[*]})"; exit 1
