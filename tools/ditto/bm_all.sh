#!/bin/bash
# In-container entry for the WP8a receipts (run through env/remote/bm-run.sh, image protoemu-judge:w3) from a tree
# staged with
#   git archive <commit> dune-project model/dune-project model/src tools/modelrun tools/ditto tools/asm hw/isa \
#     fw/usb test/judges test/vendor/valentyusb test/usb_model
# usage: bash tools/ditto/bm_all.sh COMMIT OUT STEP...   (steps run in the order given)
#   tests     tools/ditto/test/run_tests.sh                    -> OUT/tests.txt
#   runs      tools/ditto/runs.py (all programs, red cases)    -> OUT/runs/ (table.txt, runs.json, per run)
#   mutants   tools/ditto/test/mutants.py                      -> OUT/mutants.txt
#   apigrep   the Reg/lookup part of the installed hardcaml Cyclesim interface (read-only)
#   probe     build and run tools/ditto/probe_cyclesim (optional item: direct register write)  -> OUT/probe.txt
# OUT/keep/ collects the small files for --fetch (tables, logs, red-case logs; no traces or tapes).
set -u
commit=$1 out=$2; shift 2
export PYTHONDONTWRITEBYTECODE=1 DITTO_COMMIT=$commit
mkdir -p "$out/keep"
echo "commit $commit (tree staged by git archive)"
echo "utc $(date -u +%FT%TZ)"
dune build tools/ditto/ditto_cli.exe tools/asm/pasm.exe 2>&1 | grep -v -E "Cache directories|disabling|^cache$|Hint: Make sure"
echo "build ditto_cli.exe pasm.exe exit=${PIPESTATUS[0]}"
rc=0
for step in "$@"; do
  case $step in
    tests)
      echo "== tests ($(date -u +%FT%TZ))"
      bash tools/ditto/test/run_tests.sh > "$out/tests.txt" 2>&1; r=$?
      grep -v '^PASS' "$out/tests.txt"; echo "tests rc=$r"; cp "$out/tests.txt" "$out/keep/" ;;
    runs)
      echo "== runs ($(date -u +%FT%TZ))"
      python3 tools/ditto/runs.py --out "$out/runs" > "$out/runs.log" 2>&1; r=$?
      tail -n 60 "$out/runs.log"; echo "runs rc=$r ($(date -u +%FT%TZ))"; [ $r = 0 ] || rc=1
      cp "$out/runs.log" "$out/runs/table.txt" "$out/runs/runs.json" "$out/runs/registry.txt" "$out/keep/" 2>/dev/null
      mkdir -p "$out/keep/red"
      for f in "$out"/runs/*/*/red.txt; do [ -f "$f" ] && cp "$f" "$out/keep/red/$(basename "$(dirname "$f")").red.txt"; done
      for n in drive20 turnaround stress_seed8 U-03_p20_r+0.0; do
        f=$(ls -d "$out"/runs/*/"$n" 2>/dev/null | head -1); [ -n "$f" ] && cp "$f/log.txt" "$out/keep/$n.log.txt"
      done ;;
    mutants)
      echo "== mutants ($(date -u +%FT%TZ))"
      python3 tools/ditto/test/mutants.py > "$out/mutants.txt" 2>&1; r=$?
      cat "$out/mutants.txt"; echo "mutants rc=$r ($(date -u +%FT%TZ))"; [ $r = 0 ] || rc=1
      cp "$out/mutants.txt" "$out/keep/" ;;
    apigrep)
      d=$(ocamlfind query hardcaml)
      echo "== hardcaml at $d: $(grep -m1 '^version' "$d/META")"
      grep -n -E "module Reg|val (to_bits|of_bits|to_int|of_int|width|data_in_bytes)|lookup_reg" "$d/cyclesim0_intf.ml" "$d/cyclesim0.mli" "$d/cyclesim.mli" 2>/dev/null | head -40 ;;
    probe)
      echo "== probe: direct register write in Cyclesim (tools/ditto/probe_cyclesim, tape.md 16 item 8) ($(date -u +%FT%TZ))"
      d=$(ocamlfind query hardcaml)
      grep -n -A14 "module Reg" "$d/cyclesim_lookup_intf.ml" 2>/dev/null | head -30
      dune build tools/ditto/probe_cyclesim/probe_reg.exe 2>&1 | grep -v -E "Cache directories|disabling|^cache$|Hint: Make sure"
      echo "probe build exit=${PIPESTATUS[0]}"
      ./_build/default/tools/ditto/probe_cyclesim/probe_reg.exe > "$out/probe.txt" 2>&1; r=$?
      cat "$out/probe.txt"; echo "probe exit=$r"; cp "$out/probe.txt" "$out/keep/" ;;
    *) echo "unknown step $step"; exit 2 ;;
  esac
done
echo "== end $(date -u +%FT%TZ) rc=$rc"
exit $rc
