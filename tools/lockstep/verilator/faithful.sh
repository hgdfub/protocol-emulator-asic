#!/usr/bin/env bash
# tools/lockstep/verilator/faithful.sh BOUNDARY.v CHIP.v (W4-J, role 乙, 2026-11-22; docs/plans/w4-j/README.md 2 (a)):
# the set of (register, width) of the generated boundary (scan.sh "reg" lines) must equal the set of the chip's
# registers named u_boundary$<name>, with the prefix removed. Prints the counts, up to 10 differences of each kind
# ("only-boundary NAME W", "only-chip NAME W", "width NAME boundary=W1 chip=W2") and the last line
#   VL-FAITHFUL OK regs=N chip_other_regs=M
#   VL-FAITHFUL DIFF only_boundary=a only_chip=b width=c
# Exit 0 on OK, 1 on DIFF, 2 on a usage or read error.
set -u
export LC_ALL=C
[ $# -eq 2 ] && [ -r "$1" ] && [ -r "$2" ] || { echo "usage: faithful.sh BOUNDARY.v CHIP.v" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
t=$(mktemp -d) || exit 2
trap 'rm -rf "$t"' EXIT
bash "$here/scan.sh" "$1" > "$t/b.scan" || exit 2
bash "$here/scan.sh" "$2" > "$t/c.scan" || exit 2
awk '$1 == "reg" { print $2, $3 }' "$t/b.scan" | sort -u > "$t/b"
awk '$1 == "reg" && index($2, "u_boundary$") == 1 { print substr($2, 12), $3 }' "$t/c.scan" | sort -u > "$t/c"
other=$(awk '$1 == "reg" && index($2, "u_boundary$") != 1' "$t/c.scan" | wc -l)
cut -d' ' -f1 "$t/b" | sort -u > "$t/bn"
cut -d' ' -f1 "$t/c" | sort -u > "$t/cn"
comm -23 "$t/bn" "$t/cn" > "$t/ob"
comm -13 "$t/bn" "$t/cn" > "$t/oc"
join "$t/b" "$t/c" | awk '$2 != $3 { print "width " $1 " boundary=" $2 " chip=" $3 }' > "$t/wd"
nb=$(grep -c . "$t/ob") nc=$(grep -c . "$t/oc") nw=$(grep -c . "$t/wd")
echo "VL-FAITHFUL boundary_regs=$(grep -c . "$t/b") chip_u_boundary_regs=$(grep -c . "$t/c") chip_other_regs=$other"
join "$t/ob" "$t/b" | head -n 10 | sed 's/^/only-boundary /'
join "$t/oc" "$t/c" | head -n 10 | sed 's/^/only-chip /'
head -n 10 "$t/wd"
if [ "$nb" = 0 ] && [ "$nc" = 0 ] && [ "$nw" = 0 ] && [ -s "$t/b" ]; then
  echo "VL-FAITHFUL OK regs=$(grep -c . "$t/b") chip_other_regs=$other"; exit 0
fi
echo "VL-FAITHFUL DIFF only_boundary=$nb only_chip=$nc width=$nw"
exit 1
