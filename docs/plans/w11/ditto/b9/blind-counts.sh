#!/usr/bin/env bash
# blind-counts.sh (W11-DITTO, last text round, 2026-12-23): the counts of the three blind rounds on the
# demonstration checkers, counted again from the rounds' own result tables (docs/plans/w11/blind-demo*/raw/table.tsv).
# Reads only; prints to stdout. Run from the repository root:
#   bash docs/plans/w11/ditto/b9/blind-counts.sh > docs/plans/w11/ditto/b9/raw/last-text/blind-counts.txt
# docs/public/demo-run.md takes two numbers from that record (the open probes of round 3 with exchanged labels,
# commands or links, and how many of them passed: no line of the round's STATUS.txt gives them as numbers); its
# other numbers of the rounds are bound to the STATUS.txt files directly (run/page-bind.txt), and the lines
# printed here only show that the tables give the same.
set -euo pipefail
B=docs/plans/w11
for f in "$B/blind-demo/raw/table.tsv" "$B/blind-demo-r2/raw/table.tsv" "$B/blind-demo-r3/raw/table.tsv"; do
  [ -f "$f" ] || { echo "blind-counts: no $f" >&2; exit 2; }
done
echo "source r1: $B/blind-demo/raw/table.tsv (git blob $(git hash-object "$B/blind-demo/raw/table.tsv"))"
echo "source r2: $B/blind-demo-r2/raw/table.tsv (git blob $(git hash-object "$B/blind-demo-r2/raw/table.tsv"))"
echo "source r3: $B/blind-demo-r3/raw/table.tsv (git blob $(git hash-object "$B/blind-demo-r3/raw/table.tsv"))"
# round 1: id, checker, expected, got, rc, -, verdict, last line (no header line)
awk -F'\t' '
  { n++; if ($3 == "red") { er++; if ($4 != "red") { miss++; ids = ids " " $1 } }
         if ($3 == "green") { eg++; if ($4 != "green") fr++ } }
  END { printf "r1 cases: %d\nr1 expected red: %d\nr1 expected red and not red: %d\nr1 those ids:%s\n", n, er, miss, ids
        printf "r1 expected green: %d\nr1 expected green and not green: %d\n", eg, fr }' "$B/blind-demo/raw/table.tsv"
# round 2: header line; id, checker, expected, got, ...
awk -F'\t' '
  NR == 1 { next }
  { n++; if ($3 == "red") { er++; if ($4 != "red") { miss++; ids = ids " " $1 } }
         if ($3 == "green") { eg++; if ($4 != "green") fr++ } }
  END { printf "r2 cases: %d\nr2 expected red: %d\nr2 expected red and not red: %d\nr2 those ids:%s\n", n, er, miss, ids
        printf "r2 expected green: %d\nr2 expected green and not green: %d\n", eg, fr }' "$B/blind-demo-r2/raw/table.tsv"
# round 3: batch, id, checker, expected (red, green, open), got, ...; where an id was run again the later line holds
awk -F'\t' '
  { if (!($2 in seen)) order[++k] = $2; seen[$2] = 1; chk[$2] = $3; ex[$2] = $4; got[$2] = $5 }
  END {
    for (i = 1; i <= k; i++) { id = order[i]; n++
      if (ex[id] == "red") { er++; cer[chk[id]]++; if (got[id] != "red") { miss++; cm[chk[id]]++; ids = ids " " id "(" chk[id] ")" } }
      if (ex[id] == "green") { eg++; if (got[id] != "green") fr++ }
      if (ex[id] == "open") { op++
        if (id ~ /^(RP|OV|D3)-x[0-9]+$/) { xo++; xids = xids " " id; if (got[id] == "green") { xg++; xgids = xgids " " id } } } }
    printf "r3 cases: %d\nr3 expected red: %d\nr3 expected red and not red: %d\nr3 those ids:%s\n", n, er, miss, ids
    printf "r3 expected green: %d\nr3 expected green and not green: %d\nr3 open (no set expectation): %d\n", eg, fr, op
    new["runpage"] = 1; new["ovpage"] = 1
    for (c in cer) if (!(c in new) && c != "demos") { oe += cer[c]; om += cm[c]; list = list " " c "=" (cer[c] - cm[c]) "/" cer[c] }
    printf "r3 expected red on the scripts that were in the earlier rounds:%s\n", list
    printf "r3 those, expected red: %d\nr3 those, expected red and red: %d\n", oe, oe - om
    printf "r3 expected red on the two checkers new in round 3 (runpage, ovpage): %d, not red: %d\n", cer["runpage"] + cer["ovpage"], cm["runpage"] + cm["ovpage"]
    printf "r3 open probes with exchanged labels, commands or links (ids RP-x, OV-x, D3-x; expectation open):%s\n", xids
    printf "r3 open probes of that kind: %d\nr3 open probes of that kind that passed: %d\nr3 those ids:%s\n", xo, xg, xgids
  }' "$B/blind-demo-r3/raw/table.tsv"
# the lines of the rounds' own STATUS.txt that give the same numbers (for the reader of this record; not counted here)
grep -n -E '^2\. Results \(raw/table\.tsv: [0-9]+ lines;' "$B/blind-demo/STATUS.txt" | sed 's/^/status r1, line /'
grep -n -E '^ +all +[0-9]+ +[0-9]+ of [0-9]+ +[0-9]+ of [0-9]+$' "$B/blind-demo-r2/STATUS.txt" | sed 's/^/status r2, line /'
grep -n -E '^Case set cases/CASES\.md \([0-9]+ cases in the table|^ +total +red [0-9]+/[0-9]+, green' "$B/blind-demo-r3/STATUS.txt" | cut -c1-120 | sed 's/^/status r3, line /'
