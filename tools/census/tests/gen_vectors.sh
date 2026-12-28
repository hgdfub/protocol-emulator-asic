#!/bin/bash
# tools/census/tests/gen_vectors.sh - fixed-input test vectors for tools/census/order.py (W11-TIERD-CENSUS item 5),
# computed WITHOUT order.py or drand_seed.py: bash, sha256sum and bc only, straight from the rule as written in
# docs/plans/w11/tierd/PLAN.md "Order" and DISPATCH-census.md item 5:
#
#   S   = SHA-256(commit id as 40 lowercase ASCII hex characters || randomness as 32 raw bytes)
#   B_i = SHA-256(S || i as 4-byte big-endian), i = 0, 1, ...;  U_i = B_i as an unsigned 256-bit big-endian integer
#   L   = the list in its committed order, n entries (index 0 .. n-1)
#   for i = 0 .. n-2 in this order:  j = i + (U_i mod (n - i));  swap L[i] and L[j]
#   list digest = SHA-256 of the entries, each followed by one line feed, in the committed order
#
# Vector 0 uses the RS-1 commit and randomness (isa.md 8.16.2; tools/gd/tests/vectors.tsv vector 0). Vector k > 0 uses
# commit = first 40 hex of SHA-256("protoemu-census-vector commit k") and randomness =
# SHA-256("protoemu-census-vector randomness k"). The list of vector k has N_k entries (table SIZES below) named
# <letter>NN, already in byte order; the letter changes with k so that the lists differ.
# Output: TSV on stdout, one header line, then
#   k  commit  randomness  n  list(comma-joined)  S  list_sha256  order(comma-joined)
# Usage: gen_vectors.sh N > vectors.tsv      (N <= number of entries of SIZES)
set -euo pipefail
[ $# -eq 1 ] || { echo "usage: $0 N" >&2; exit 2; }
count=$1
SIZES=(27 1 2 2 2 2 2 2 3 3 4 5 6 7 8 9 10 12 14 16 18 20 22 24 26 30 40 3)
[ "$count" -le "${#SIZES[@]}" ] || { echo "at most ${#SIZES[@]} vectors" >&2; exit 2; }
LETTERS=(a b c d e f g h i j k l m n o p q r s t u v w x y z)

sha_hex() { sha256sum | cut -c1-64; }
hex_to_bin() {  # print the raw bytes of an even-length hex string
  local h=$1 f
  f=$(printf '%s' "$h" | sed 's/../\\x&/g')
  printf "$f"
}
mod() {  # mod HEX M: unsigned big-endian HEX modulo decimal M
  local r
  r=$(printf 'ibase=16\n%s %% %X\n' "${1^^}" "$2" | BC_LINE_LENGTH=0 bc)
  [[ $r =~ ^[0-9]+$ ]] || { echo "bc failed: $r" >&2; exit 1; }
  printf '%s' "$r"
}
join_comma() { local IFS=,; printf '%s' "$*"; }

printf 'k\tcommit\trandomness\tn\tlist\tS\tlist_sha256\torder\n'
for ((k = 0; k < count; k++)); do
  if [ "$k" -eq 0 ]; then
    commit=84b3b25a83fdcb347aedbc059b0c59c1e1ff43eb
    rand=edd639aa2fe857674ccbd05a1e8f49e6ba2e69e143f53869ba8159e4ab97d1c5
  else
    commit=$(printf 'protoemu-census-vector commit %d' "$k" | sha_hex | cut -c1-40)
    rand=$(printf 'protoemu-census-vector randomness %d' "$k" | sha_hex)
  fi
  n=${SIZES[$k]}
  letter=${LETTERS[$((k % 26))]}
  L=()
  for ((i = 0; i < n; i++)); do L+=("$(printf '%s%02d' "$letter" "$i")"); done
  list=$(join_comma "${L[@]}")
  lsha=$(printf '%s\n' "${L[@]}" | sha_hex)
  s=$( { printf '%s' "$commit"; hex_to_bin "$rand"; } | sha_hex)
  for ((i = 0; i + 1 < n; i++)); do
    b=$( { hex_to_bin "$s"; hex_to_bin "$(printf '%08x' "$i")"; } | sha_hex)
    r=$(mod "$b" $((n - i)))
    j=$((i + r))
    t=${L[$i]}; L[$i]=${L[$j]}; L[$j]=$t
  done
  printf '%d\t%s\t%s\t%d\t%s\t%s\t%s\t%s\n' "$k" "$commit" "$rand" "$n" "$list" "$s" "$lsha" "$(join_comma "${L[@]}")"
done
