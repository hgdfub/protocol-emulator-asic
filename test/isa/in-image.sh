#!/usr/bin/env bash
# W4-B runner (hw/README.md section 14), run INSIDE protoemu-hdl:w1-locked from the root of a staged tree that
# holds dune-project, hw/, test/isa/, test/rtl/decoder/, tools/asm/, fw/, docs/specs/isa.md and
# docs/plans/w4-b/fw-before.txt.
#   usage: export DUNE_CACHE=disabled; OUT=<dir> bash test/isa/in-image.sh [STEP...]   (no STEP = all, in order)
#   Steps: build golden asm pred regen fw decoder nextaddr
#   Every check prints "OK    <what>" or "WRONG <what>"; the run ends with "SUMMARY ok=N wrong=M" and exits
#   0 iff M = 0, else 1 (2 = unknown step). Logs go to $OUT (default out/logs).
set -uo pipefail
export DUNE_CACHE=disabled
OUT=${OUT:-out/logs}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
ROOT=$(pwd)
B=$ROOT/_build/default
ok=0 wrong=0
note() { echo "[$(date -u +%H:%M:%S)] $*"; }
good() { ok=$((ok + 1)); note "OK    $*"; }
bad() { wrong=$((wrong + 1)); note "WRONG $*"; }

step_build() {
  dune build ./hw/isa ./hw/rtl ./test/isa ./test/rtl/decoder ./tools/asm > "$OUT/build.txt" 2>&1
  local rc=$?
  tail -n 60 "$OUT/build.txt" | sed 's/^/      /'
  if [ $rc -eq 0 ]; then good "dune build ./hw/isa ./hw/rtl ./test/isa ./test/rtl/decoder ./tools/asm (rc=0)"
  else bad "dune build (rc=$rc)"; fi
}

step_golden() {
  (cd hw/isa/test && "$B/hw/isa/test/test_encoding.exe") > "$OUT/golden.txt" 2>&1
  local rc=$?
  sed 's/^/      /' "$OUT/golden.txt"
  if [ $rc -eq 0 ] && [ "$(tail -n 1 "$OUT/golden.txt")" = "ALL PASS (0 failures)" ]; then
    good "hw/isa golden test (unchanged): $(tail -n 1 "$OUT/golden.txt")"
  else bad "hw/isa golden test rc=$rc: $(tail -n 1 "$OUT/golden.txt")"; fi
}

step_asm() {
  (cd tools/asm/test && "$B/tools/asm/test/test_asm.exe") > "$OUT/asm.txt" 2>&1
  local rc=$?
  if [ $rc -eq 0 ] && [ "$(tail -n 1 "$OUT/asm.txt")" = "ALL PASSED" ]; then
    good "tools/asm test (unchanged): $(tail -n 2 "$OUT/asm.txt" | head -n 1)"
  else bad "tools/asm test rc=$rc: $(grep -m 3 FAIL "$OUT/asm.txt" | tr '\n' ';' | cut -c1-300) $(tail -n 1 "$OUT/asm.txt")"; fi
}

step_pred() {
  "$B/test/isa/test_pred.exe" > "$OUT/pred.txt" 2>&1
  local rc=$?
  grep -E '^FAIL|exception' "$OUT/pred.txt" | head -n 20 | sed 's/^/      /'
  local res
  res=$(grep '^RESULT' "$OUT/pred.txt" | tail -n 1)
  if [ $rc -eq 0 ] && [[ "$res" == *" PASS" ]]; then good "test_pred: $res"
  else bad "test_pred rc=$rc: '$res'; first: $(grep -m1 -E '^FAIL|exception' "$OUT/pred.txt" | cut -c1-240)"; fi
}

# a copy of the staged tree (without _build and out) in a new directory; prints its path
copy_tree() {
  local d
  d=$(mktemp -d)
  tar --exclude=./_build --exclude=./out -cf - . | tar -x -C "$d"
  echo "$d"
}

# planted edit: file, literal old text, literal new text (python3 -I; anchor must occur exactly once)
plant() {
  python3 -I - "$1" "$2" "$3" <<'PY'
import sys
p, a, b = sys.argv[1], sys.argv[2], sys.argv[3]
s = open(p, encoding="utf-8").read()
if s.count(a) != 1:
    print("anchor occurs %d times in %s: %r" % (s.count(a), p, a)); sys.exit(3)
open(p, "w", encoding="utf-8").write(s.replace(a, b))
PY
}

regen_neg() { # name required-part file old new
  local name=$1 part=$2 file=$3 old=$4 new=$5 d rc log parts
  d=$(copy_tree)
  log=$OUT/regen-neg-$name.txt
  if ! plant "$d/$file" "$old" "$new" > "$log" 2>&1; then
    bad "regen negative control $name: planted edit failed: $(cat "$log")"; rm -rf "$d"; return
  fi
  bash test/isa/regen52.sh "$d" "$OUT/regen-neg-$name" >> "$log" 2>&1
  rc=$?
  parts=$(grep '^REGEN52 FAIL' "$log" | sed 's/^REGEN52 FAIL \([a-c]\):.*/\1/' | tr '\n' ',' | sed 's/,$//')
  # a planted edit that does not compile proves nothing about the check: build failures do not count
  if [ $rc -eq 1 ] && grep -q '^REGEN52 RESULT FAIL$' "$log" && grep -q "^REGEN52 FAIL $part:" "$log" \
     && ! grep -q '^REGEN52 FAIL a: build failed' "$log"; then
    good "regen negative control $name: red as required (failing parts $parts, required $part): $(grep -m1 "^REGEN52 FAIL $part:" "$log" | cut -c1-200)"
  else
    bad "regen negative control $name: rc=$rc, failing parts '$parts' (required rc 1 with part $part): $(tail -n 1 "$log")"
  fi
  rm -rf "$d"
}

step_regen() {
  bash test/isa/regen52.sh . "$OUT/regen" > "$OUT/regen.txt" 2>&1
  local rc=$?
  sed 's/^/      /' "$OUT/regen.txt"
  if [ $rc -eq 0 ] && [ "$(tail -n 1 "$OUT/regen.txt")" = "REGEN52 RESULT PASS" ]; then good "regen52 on the staged tree: REGEN52 RESULT PASS"
  else bad "regen52 on the staged tree rc=$rc: $(grep -m 2 '^REGEN52 FAIL' "$OUT/regen.txt" | tr '\n' ';' | cut -c1-400)"; fi
  local E=hw/isa/encoding.ml
  regen_neg ext_bit a "$E" '"11001110000gnnnn"' '"11001110001gnnnn"'
  regen_neg cfgw07 a "$E" 'let cfgw_fw = List.init 7 Fun.id @' 'let cfgw_fw = List.init 8 Fun.id @'
  regen_neg jmp4 a "$E" "let jcond = Cmp (Ge, 'c', Dec 5)" "let jcond = Cmp (Ge, 'c', Dec 4)"
  regen_neg overlap_setv b "$E" '; "SETV", Used, "11001000mmmmvvvv", set_ok' \
    '; "SETV", Used, "11001000mmmmvvvv", set_ok
  ; "BAD", Used, "11001000mmmm0000", True'
  regen_neg wait_mbz a "$E" '; "WAIT", Used, "01iccccc0mmaoooo", wait_ok' \
    "; \"WAIT\", Used, \"01iccccc0mmaoooo\", (ignore wait_ok; Cmp (Ne, 'm', Bin 0b11))"
  regen_neg inbc_cond b "$E" '"01iccccc100essss"' '"01i100cccccessss"'
  regen_neg label_text a "$E" '"operand rules"' '"operand rule"'
  regen_neg isa_char a docs/specs/isa.md '| 25 | EXT | used | `11001110000gnnnn` | — | 32 |' \
    '| 25 | EXT | used | `11001110000gnnnn` | — | 33 |'
  bash test/isa/regen52.sh > "$OUT/regen-usage.txt" 2>&1
  rc=$?
  if [ $rc -eq 2 ]; then good "regen52.sh without arguments is a usage error (rc=2)"; else bad "regen52.sh without arguments rc=$rc (required 2)"; fi
}

step_fw() {
  bash test/isa/fw-asm.sh . "$OUT/fw" docs/plans/w4-b/fw-before.txt > "$OUT/fw.txt" 2>&1
  local rc=$?
  sed 's/^/      /' "$OUT/fw.txt"
  if [ $rc -eq 0 ] && grep -q '^FWASM RESULT PASS programs=6 ' "$OUT/fw.txt"; then good "fw assembly identical to the before-record: $(tail -n 1 "$OUT/fw.txt")"
  else bad "fw assembly vs the before-record rc=$rc: $(tail -n 1 "$OUT/fw.txt")"; fi
  local d log
  d=$(copy_tree)
  log=$OUT/fw-neg.txt
  if plant "$d/hw/isa/encoding.ml" '"11001000mmmmvvvv"' '"11001000vvvvmmmm"' > "$log" 2>&1; then
    bash test/isa/fw-asm.sh "$d" "$OUT/fw-neg" docs/plans/w4-b/fw-before.txt >> "$log" 2>&1
    rc=$?
    if [ $rc -eq 1 ] && grep -q '^FWASM RESULT FAIL' "$log" && grep -q '^FWASM DIFF' "$log"; then
      good "fw negative control (SETV fields swapped): red as required, $(grep -c '^FWASM DIFF' "$log") DIFF lines"
    else bad "fw negative control rc=$rc: $(tail -n 1 "$log")"; fi
  else bad "fw negative control: planted edit failed: $(cat "$log")"; fi
  rm -rf "$d"
}

# one Cyclesim test; good: rc 0 + RESULT ... PASS; planted: rc 1 + RESULT ... FAIL + reason in the first ASSERT FAIL
unit_one() { # exe arg want reason
  local exe=$1 arg=$2 want=$3 reason=$4 log rc res first
  log=$OUT/unit-$exe-$arg.txt
  "$B/test/rtl/decoder/$exe.exe" "$arg" > "$log" 2>&1
  rc=$?
  res=$(grep -E '^RESULT' "$log" | tail -n 1)
  first=$(grep -m1 '^ASSERT FAIL' "$log" | cut -c1-260)
  if [ "$want" = PASS ] && [ $rc -eq 0 ] && [[ "$res" == *" PASS" ]]; then
    good "$exe $arg: $res"
    grep -E '^   (tw|cover)' "$log" | head -n 80 | sed 's/^/      /'
  elif [ "$want" = FAIL ] && [ $rc -eq 1 ] && [[ "$res" == *" FAIL" ]] && [[ "$first" == *"$reason"* ]]; then
    good "$exe $arg (planted defect): red as required: $res; first: $first"
  else
    bad "$exe $arg: rc=$rc '$res' (required $want${reason:+ with '$reason'}); first: $first"
  fi
}

step_decoder() {
  unit_one test_decoder good PASS ""
  unit_one test_decoder mask_bit FAIL "illegal-detection"
  unit_one test_decoder slice FAIL "fields"
  unit_one test_decoder reserved_legal FAIL "illegal-detection"
  unit_one test_decoder cfgw07 FAIL "illegal-detection"
  unit_one test_decoder jmp4 FAIL "illegal-detection"
  "$B/test/rtl/decoder/test_decoder.exe" nope > "$OUT/unit-decoder-usage.txt" 2>&1
  local rc=$?
  if [ $rc -eq 2 ]; then good "test_decoder.exe with an unknown argument is a usage error (rc=2)"; else bad "test_decoder.exe nope rc=$rc (required 2)"; fi
}

step_nextaddr() {
  unit_one test_next_addr good PASS ""
  unit_one test_next_addr outb_row_mask FAIL "differ from isa 5.8"
}

steps=("$@")
[ ${#steps[@]} -gt 0 ] || steps=(build golden asm pred regen fw decoder nextaddr)
for s in "${steps[@]}"; do
  case $s in
    build|golden|asm|pred|regen|fw|decoder|nextaddr) note "== step $s"; "step_$s" ;;
    *) echo "unknown step $s" >&2; exit 2 ;;
  esac
done
echo "SUMMARY ok=$ok wrong=$wrong"
[ $wrong -eq 0 ]
