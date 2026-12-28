#!/usr/bin/env bash
# Tests for env/harden/harden.sh, its local part only (--stage-only: no build machine) (W6-F1 item N4, 2026-12-01;
# written before the first run of the wrapper). The build-machine part is exercised by the N2 / N5 / N6 / N7 short runs
# (docs/plans/w6-f1/bm-runs.txt).
#   usage: tools/hostguard/hostguard.sh bash env/harden/test-harden.sh
#   HARDEN_UNDER_TEST=<path>  run the cases against another copy (red checks)
# Needs the generated P view of hw pin 7a004fa (design ID 0x3170A23F), tracked since 2026-12-01 at
# docs/plans/w6-f2/r0-input/P/protoemu_chip.v (README there; same bytes as the untracked w4-k/raw copy this test read
# before, which is deleted after the A3 round, ruling W6-12 (c)); its sha256 is checked against the constant below
# (= docs/plans/w4-k/raw/redo-gen-20261122102803/out/SHA256SUMS-all). The cases FAIL (not skip) without it.
# Prints PASS/FAIL per case and "HARDEN-TEST SUMMARY ok=N wrong=M"; exit 0 iff wrong=0.
set -uo pipefail
REPO=$(cd "$(dirname "$0")/../.." && pwd)
SUT=${HARDEN_UNDER_TEST:-$REPO/env/harden/harden.sh}
VIEW=$REPO/docs/plans/w6-f2/r0-input/P/protoemu_chip.v
VIEW_SHA=4a9fbcc44ecda235f15022bdd4d3d665b7d8477cd057c38f74f225f9792ceb5d
PIN=7a004fa
ID=0x3170A23F
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok=0 wrong=0
pass() { echo "PASS $1"; ok=$((ok + 1)); }
fail() { echo "FAIL $1: $2"; wrong=$((wrong + 1)); }
case_() { # NAME WANT_RC PATTERN -- ARGS
  local name=$1 want=$2 pat=$3; shift 4
  local out rc=0
  out=$(bash "$SUT" "$@" 2>&1) || rc=$?
  LAST=$out
  if [ "$rc" = "$want" ] && grep -qE -- "$pat" <<<"$out"; then pass "$name (rc=$rc)"
  else fail "$name" "rc=$rc want $want, pattern '$pat'; $(tail -n 2 <<<"$out" | tr '\n' ' ' | cut -c1-300)"; fi
}
[ -s "$VIEW" ] || { echo "FAIL setup: no P view at $VIEW"; echo "HARDEN-TEST SUMMARY ok=0 wrong=1"; exit 1; }
[ "$(sha256sum "$VIEW" | cut -c1-64)" = "$VIEW_SHA" ] || { echo "FAIL setup: P view sha256 is not $VIEW_SHA"; echo "HARDEN-TEST SUMMARY ok=0 wrong=1"; exit 1; }
echo netlist > "$T/nl.v"
# --stage-only with the run arguments every mode requires (W6-F1c item 4, 2026-12-02, ruling W6-30: the refusals of a
# missing --limit, a bad step name and a bad --name apply with --stage-only too, blind cases W6-E H15-H18)
SO=(--name test-harden --limit 60 --steps prep --stage-only)

case_ stage-ok 0 '^HARDEN STAGED \(stage only\)' -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/a" "${SO[@]}" \
  --add "$T/nl.v:nl/p.nl.v" --set HJ_GL_NETLIST=nl/p.nl.v --set HJ_DRV_CANDIDATES='base;m0:DESIGN_REPAIR_MAX_CAP_PCT=0'
S=$T/a/stage
if [ -d "$S" ]; then
  (cd "$S" && sha256sum -c --quiet SHA256SUMS) >/dev/null 2>&1 && pass "stage-sums" || fail stage-sums "SHA256SUMS does not verify"
  cmp -s "$S/tt/src/protoemu_chip.v" "$VIEW" && pass stage-view || fail stage-view "tt/src/protoemu_chip.v is not the --view file"
  git -C "$REPO" show "$PIN:tt/src/tt_um_hgdfub_protoemu.v" | cmp -s - "$S/tt/src/tt_um_hgdfub_protoemu.v" && pass stage-wrapper-from-pin || fail stage-wrapper-from-pin "wrapper differs from $PIN"
  git -C "$REPO" show "HEAD:env/harden/harden-job.sh" | cmp -s - "$S/env/harden/harden-job.sh" && pass stage-job-committed || fail stage-job-committed "staged job is not HEAD's"
  [ "$(cat "$S/DESIGN_ID")" = $ID ] && [ "$(cat "$S/PIN")" = "$(git -C "$REPO" rev-parse $PIN)" ] && [ "$(cat "$S/PKG")" = "$(git -C "$REPO" rev-parse HEAD)" ] \
    && pass stage-ids || fail stage-ids "DESIGN_ID/PIN/PKG: $(cat "$S/DESIGN_ID" "$S/PIN" "$S/PKG" 2>&1 | tr '\n' ' ')"
  grep -qx "export HJ_GL_NETLIST='nl/p.nl.v'" "$S/hj.env" && grep -qx "export HJ_DRV_CANDIDATES='base;m0:DESIGN_REPAIR_MAX_CAP_PCT=0'" "$S/hj.env" \
    && cmp -s "$S/nl/p.nl.v" "$T/nl.v" && pass stage-set-add || fail stage-set-add "hj.env or --add content: $(cat "$S/hj.env" 2>&1 | tr '\n' ' ')"
  [ -f "$S/probe/sram/macros/PDK-2bbec755.sha256" ] && [ -f "$S/test/tt/gl/test_protoemu_gl.py" ] && [ -f "$S/tools/gates/gate_b.py" ] \
    && [ -f "$S/tools/synth/check_reset_tree.py" ] && [ -f "$S/tt/harden/protoemu_pdn.tcl" ] && pass stage-content || fail stage-content "a staged path is missing"
else
  for c in stage-sums stage-view stage-wrapper-from-pin stage-job-committed stage-ids stage-set-add stage-content; do fail $c "no stage dir"; done
fi
case_ wrong-id 2 'harden: the chip to harden does not carry design ID 0x3170A23E' -- --pin $PIN --view "$VIEW" --design-id 0x3170A23E --out "$T/b" "${SO[@]}"
case_ pin-chip-not-p 2 'harden: the chip to harden does not carry design ID 0x3170A23F' -- --pin $PIN --design-id $ID --out "$T/c" "${SO[@]}"
case_ view-without-id 2 'harden: --view needs --design-id' -- --pin $PIN --view "$VIEW" --out "$T/d" "${SO[@]}"
case_ bad-id-form 2 'harden: --design-id must be 0x' -- --pin $PIN --view "$VIEW" --design-id 3170A23F --out "$T/e" "${SO[@]}"
case_ bad-set-key 2 'harden: --set key must look like HJ_NAME' -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/f" "${SO[@]}" --set PATH=/x
case_ bad-set-quote 2 'harden: --set value must not contain quotes' -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/g" "${SO[@]}" --set "HJ_X=a'b"
case_ add-dotdot 2 "harden: --add REL must be a relative path without '..'" -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/h" "${SO[@]}" --add "$T/nl.v:../x"
case_ probe-sram-differs 2 'harden: probe/sram/\{src,macros,test/models\} differ' -- --pin $PIN --pkg df09c96c^ --view "$VIEW" --design-id $ID --out "$T/i" "${SO[@]}"
case_ no-limit 2 'harden: --limit SECONDS is required' -- --pin $PIN --name x --steps prep --view "$VIEW" --design-id $ID --out "$T/j"
case_ bad-step 2 "harden: bad step name 'prep;rm'" -- --pin $PIN --name x --limit 60 --steps 'prep;rm' --view "$VIEW" --design-id $ID --out "$T/k"
case_ bad-name 2 'harden: --name must match' -- --pin $PIN --name 'a b' --limit 60 --steps prep --view "$VIEW" --design-id $ID --out "$T/l"

# ---- W6-F1c (2026-12-02, ruling W6-30; written before the change; blind cases W6-E H03, H11, H15-H18) ----
# item 2: the chip must carry the design ID as READ returns it (isa:10685-10686 at dfe9e29c: 0x38 ID_H = ID[31:16],
# 0x39 ID_L = ID[15:0]): one mux "S ? <ID[15:0] constant> : <ID[31:16] constant>" whose select S is a bit-0 slice
# (address bit 0: 1 = 0x39, 0 = 0x38). Derived views edit exactly one line of the P view (lines 27666-27669 there:
# "_13289 = _4858[0:0]" with _4858 = u_host_if$hif_addr[7:0], "_13292 = _13289 ? _13291 : _13290", _13291 = 0xA23F,
# _13290 = 0x3170).
derive() { # name from to -> $T/<name>.v, the P view with the one line FROM replaced by TO (setup FAIL otherwise)
  local n; n=$(grep -cxF -- "$2" "$VIEW")
  if [ "$n" != 1 ]; then fail "setup-$1" "line '$2' found $n times in the P view"; return 1; fi
  awk -v a="$2" -v b="$3" '$0 == a { print b; next } { print }' "$VIEW" > "$T/$1.v"
}
case_ swapped-halves 2 'harden: the chip to harden does not carry design ID 0xA23F3170' -- --pin $PIN --view "$VIEW" --design-id 0xA23F3170 --out "$T/m" "${SO[@]}"
if derive mux-swapped '    assign _13292 = _13289 ? _13291 : _13290;' '    assign _13292 = _13289 ? _13290 : _13291;'; then
  case_ mux-swapped 2 'harden: the chip to harden does not carry design ID 0x3170A23F' -- --pin $PIN --view "$T/mux-swapped.v" --design-id $ID --out "$T/n" "${SO[@]}"
  # control: that chip's READ returns 0xA23F at 0x38 and 0x3170 at 0x39, so its READ design ID is 0xA23F3170
  case_ mux-swapped-own-id 0 '^HARDEN STAGED \(stage only\)' -- --pin $PIN --view "$T/mux-swapped.v" --design-id 0xA23F3170 --out "$T/o" "${SO[@]}"
fi
if derive select-bit1 '    assign _13289 = _4858[0:0];' '    assign _13289 = _4858[1:1];'; then
  case_ select-bit1 2 'harden: the chip to harden does not carry design ID 0x3170A23F' -- --pin $PIN --view "$T/select-bit1.v" --design-id $ID --out "$T/p" "${SO[@]}"
fi
# item 3: both quote characters
case_ bad-set-dquote 2 'harden: --set value must not contain quotes' -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/q" "${SO[@]}" --set 'HJ_X=a"b'
# item 4: the run-argument refusals with --stage-only too (nothing staged)
case_ so-no-limit 2 'harden: --limit SECONDS is required' -- --pin $PIN --name x --steps prep --view "$VIEW" --design-id $ID --out "$T/r" --stage-only
case_ so-step-upper 2 "harden: bad step name 'Pdnpos'" -- --pin $PIN --name x --limit 60 --steps 'prep Pdnpos' --view "$VIEW" --design-id $ID --out "$T/s" --stage-only
case_ so-step-dash 2 "harden: bad step name 'pdn-pos'" -- --pin $PIN --name x --limit 60 --steps 'prep pdn-pos' --view "$VIEW" --design-id $ID --out "$T/t" --stage-only
case_ so-name-path 2 'harden: --name must match' -- --pin $PIN --name ../x --limit 60 --steps prep --view "$VIEW" --design-id $ID --out "$T/u" --stage-only
case_ so-no-name 2 'harden: --name must match' -- --pin $PIN --limit 60 --steps prep --view "$VIEW" --design-id $ID --out "$T/v" --stage-only
case_ so-no-steps 2 'harden: --steps is required' -- --pin $PIN --name x --limit 60 --view "$VIEW" --design-id $ID --out "$T/w" --stage-only
st=""; for d in r s t u v w; do [ -e "$T/$d/stage" ] && st+=" $d"; done
[ -z "$st" ] && pass so-nothing-staged || fail so-nothing-staged "a refused --stage-only run staged a tree in:$st"

# ---- W6-F1d item 1 (2026-12-02, ruling W6-33 (2); written before the change; blind case W6-E part 3 I20) ----
# READ must return the ID halves by the READ address: with the host interface's READ address register
# u_host_if$hif_addr = 0x0038 the READ word u_host_if$hif_rword must be ID[31:16], with 0x0039 ID[15:0] (isa:10685-10686
# at 14b22022), worked out from the view's own assigns with every other register and input unknown. In the P view the
# word is `_13070 ? _13330 : _13327` (lines 28331-28338: _13069 = _4858[7:6], _13074 = _4858[5:1] == 5'b11100,
# _13293 = _13074 ? _13292 : _13288), so a select that is not the address bit, a mux that READ never reaches or a
# decode of another address is refused even though the one-mux form above still holds. One line edited per view.
DSEL='    assign _13289 = _4858[0:0];'
if derive select-otherbus "$DSEL" '    assign _13289 = _42[0:0];'; then   # I20's edit: bit 0 of a 1024-bit internal bus
  case_ select-otherbus 2 'harden: the chip to harden does not carry design ID 0x3170A23F .*READ 0x3[89]' -- --pin $PIN --view "$T/select-otherbus.v" --design-id $ID --out "$T/x1" "${SO[@]}"
fi
if derive decode-dead '    assign _13293 = _13074 ? _13292 : _13288;' '    assign _13293 = _13074 ? _13288 : _13288;'; then
  case_ decode-dead 2 'harden: the chip to harden does not carry design ID 0x3170A23F .*READ 0x38' -- --pin $PIN --view "$T/decode-dead.v" --design-id $ID --out "$T/x2" "${SO[@]}"
fi
if derive decode-other '    assign _13073 = 5'"'"'b11100;' '    assign _13073 = 5'"'"'b11101;'; then   # decodes 0x3A/0x3B instead
  case_ decode-other 2 'harden: the chip to harden does not carry design ID 0x3170A23F .*READ 0x38' -- --pin $PIN --view "$T/decode-other.v" --design-id $ID --out "$T/x3" "${SO[@]}"
fi
# a second assign of the READ word (two drivers: the view no longer says what READ returns) is refused
if derive rword-twice '    assign u_host_if$hif_rword = _13070 ? _13330 : _13327;' "$(printf '    assign u_host_if$hif_rword = _13070 ? _13330 : _13327;\n    assign u_host_if$hif_rword = _13070 ? _13330 : _13327;')"; then
  case_ rword-twice 2 'harden: the chip to harden does not carry design ID 0x3170A23F .*READ 0x38' -- --pin $PIN --view "$T/rword-twice.v" --design-id $ID --out "$T/x6" "${SO[@]}"
fi
# control: the select taken through another slice of the same address (_13298 = _4858[2:0], bit 0 = address bit 0)
if derive select-via-slice "$DSEL" '    assign _13289 = _13298[0:0];'; then
  case_ select-via-slice 0 '^HARDEN STAGED \(stage only\)' -- --pin $PIN --view "$T/select-via-slice.v" --design-id $ID --out "$T/x4" "${SO[@]}"
fi
# the rule's own line (printed by the job's prep as "HJ prep: <line>") names what READ returns on the P view
idl=$(. "$REPO/env/harden/design-id.sh" && design_id_check "$VIEW" $ID 2>&1); idrc=$?
if [ $idrc = 0 ] && grep -qE '^design ID 0x3170A23F: .*; READ word u_host_if\$hif_rword: 0x0038 -> 0x3170, 0x0039 -> 0xA23F$' <<<"$idl"; then pass read-words-named
else fail read-words-named "rc=$idrc line '$idl'"; fi

# ---- W6-F1d item 2 (2026-12-02, ruling W6-33 (2); written before the change; blind cases W6-E part 3 K02-K05) ----
# --add may not put a file where harden.sh stages or checks something (the top-level folders of the staged tree env/,
# tt/, tools/, test/, probe/; DESIGN_ID, PKG, PIN, hj.env, SHA256SUMS) nor into the job's out/, nor onto a path that
# already exists, nor through '.' or empty components: exit 2, one line `harden: --add ...`. K02-K04 staged a
# half-swapped DESIGN_ID, a malformed one and another chip over the checked ones, exit 0, the stage line still showing
# the checked ID. Test inputs keep their own folders (nl/, inputs/: stage-ok above, add-inputs-ok below).
printf '0xA23F3170\n' > "$T/badid.txt"; printf '0x3170A23\n' > "$T/malformed.txt"
ADDRX="harden: --add destination '%s' is inside what harden.sh stages or checks"
add_case() { # name REL [more harden.sh args]: refused on the destination
  local name=$1 rel=$2; shift 2
  case_ "$name" 2 "$(printf "$ADDRX" "$rel" | sed 's/[.]/[.]/g')" -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/$name" "${SO[@]}" "$@" --add "$T/nl.v:$rel"
}
case_ add-design-id 2 "$(printf "$ADDRX" DESIGN_ID)" -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/y1" "${SO[@]}" --add "$T/badid.txt:DESIGN_ID"
case_ add-design-id-malformed 2 "$(printf "$ADDRX" DESIGN_ID)" -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/y2" "${SO[@]}" --add "$T/malformed.txt:DESIGN_ID"
if [ -s "$T/mux-swapped.v" ]; then
  case_ add-chip 2 "$(printf "$ADDRX" tt/src/protoemu_chip.v | sed 's/[.]/[.]/g')" -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/y3" "${SO[@]}" --add "$T/mux-swapped.v:tt/src/protoemu_chip.v"
else fail add-chip "no derived view mux-swapped.v"; fi
add_case add-hj-env hj.env
add_case add-sums SHA256SUMS
add_case add-pkg PKG
add_case add-pin PIN
add_case add-wrapper tt/src/tt_um_hgdfub_protoemu.v
add_case add-tt-src-new tt/src/extra.v
add_case add-gates-module tools/gates/json.py
add_case add-job env/harden/harden-job.sh
add_case add-pdn tt/harden/protoemu_pdn.tcl
add_case add-gl-test test/tt/gl/test_protoemu_gl.py
add_case add-probe probe/sram/src/config.json
add_case add-out out/summary.txt
case_ add-dot 2 "harden: --add REL must be a relative path of plain names" -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/y4" "${SO[@]}" --add "$T/badid.txt:./DESIGN_ID"
case_ add-empty-component 2 "harden: --add REL must be a relative path of plain names" -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/y5" "${SO[@]}" --add "$T/nl.v:tt//src/protoemu_chip.v"
case_ add-trailing-slash 2 "harden: --add REL must be a relative path of plain names" -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/y6" "${SO[@]}" --add "$T/nl.v:nl/"
case_ add-twice 2 "harden: --add destination 'nl/a[.]v' already exists" -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/y7" "${SO[@]}" --add "$T/nl.v:nl/a.v" --add "$T/badid.txt:nl/a.v"
case_ add-onto-folder 2 "harden: --add destination 'nl' already exists" -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/y8" "${SO[@]}" --add "$T/nl.v:nl/a.v" --add "$T/badid.txt:nl"
# controls: a test input in its own folder is staged; the stage line names the staged DESIGN_ID
case_ add-inputs-ok 0 '^HARDEN STAGED \(stage only\)' -- --pin $PIN --view "$VIEW" --design-id $ID --out "$T/y9" "${SO[@]}" --add "$T/nl.v:inputs/row2d-limits.json"
if cmp -s "$T/y9/stage/inputs/row2d-limits.json" "$T/nl.v" && [ "$(cat "$T/y9/stage/DESIGN_ID" 2>/dev/null)" = $ID ] \
   && grep -q "^HARDEN stage .* design ID $ID chip $(cut -c1-16 <<<"$VIEW_SHA") " <<<"$LAST"; then pass add-inputs-staged
else fail add-inputs-staged "staged input, DESIGN_ID or stage line differ: $(grep '^HARDEN stage' <<<"$LAST" | cut -c1-300)"; fi
echo "HARDEN-TEST SUMMARY ok=$ok wrong=$wrong"
[ $wrong = 0 ]
