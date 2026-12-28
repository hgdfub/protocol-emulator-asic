#!/bin/bash
# tools/gd/tests/gen_vectors.sh - fixed-input test vectors for tools/gd/draw.py (W9-GD item 1), computed WITHOUT
# draw.py or drand_seed.py: bash, sha256sum and bc only, straight from the rule as written in
# docs/plans/w9/gd/DRAFT.md §1 (design v1:279 "抽签公式写成可执行脚本 ... 附固定输入的测试向量（输入格式、取模、
# 第二个从剩余中抽）"):
#
#   S   = SHA-256(commit id as 40 lowercase ASCII hex characters || randomness as 32 raw bytes)
#   B_j = SHA-256(S || j as 4-byte big-endian), j = 0, 1;  U_j = B_j as an unsigned big-endian integer
#   L   = the 10 candidates in the order of design v1:279 (parsed below from the design text itself)
#   i1  = U_0 mod 10, first = L[i1];  L' = L without L[i1], order kept;  i2 = U_1 mod 9, second = L'[i2]
#
# Vector 0 is the RS-1 vector of isa.md §8.16.2 (commit 84b3b25a..., quicknet round 32591601). Vectors 1..N-1 use
# commit = first 40 hex of SHA-256("protoemu-gd-vector commit k") and randomness = SHA-256("protoemu-gd-vector
# randomness k"). Output: TSV on stdout, one header line, then
#   k  commit  randomness  S  i1  first  i2  second_index_in_L  second
# Usage: gen_vectors.sh REPO_ROOT N > vectors.tsv
set -euo pipefail
[ $# -eq 2 ] || { echo "usage: $0 REPO_ROOT N" >&2; exit 2; }
repo=$1 n=$2
design="$repo/docs/specs/2026-09-28-protoemu-design-v1.md"

# candidate list from the design text: the parenthesis after 冻结时公布候选, items separated by 、
line=$(grep -F '冻结时公布候选（' "$design")
[ -n "$line" ] || { echo "candidate list not found in $design" >&2; exit 1; }
inner=${line#*冻结时公布候选（}
inner=${inner%%）*}
IFS='、' read -r -a L <<< "$inner"
[ "${#L[@]}" -eq 10 ] || { echo "expected 10 candidates, got ${#L[@]}: $inner" >&2; exit 1; }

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

printf 'k\tcommit\trandomness\tS\ti1\tfirst\ti2\tsecond_index\tsecond\n'
for ((k = 0; k < n; k++)); do
  if [ "$k" -eq 0 ]; then
    commit=84b3b25a83fdcb347aedbc059b0c59c1e1ff43eb
    rand=edd639aa2fe857674ccbd05a1e8f49e6ba2e69e143f53869ba8159e4ab97d1c5
  else
    commit=$(printf 'protoemu-gd-vector commit %d' "$k" | sha_hex | cut -c1-40)
    rand=$(printf 'protoemu-gd-vector randomness %d' "$k" | sha_hex)
  fi
  s=$( { printf '%s' "$commit"; hex_to_bin "$rand"; } | sha_hex)
  b0=$( { hex_to_bin "$s"; hex_to_bin 00000000; } | sha_hex)
  b1=$( { hex_to_bin "$s"; hex_to_bin 00000001; } | sha_hex)
  i1=$(mod "$b0" 10)
  i2=$(mod "$b1" 9)
  if [ "$i2" -lt "$i1" ]; then j=$i2; else j=$((i2 + 1)); fi
  printf '%d\t%s\t%s\t%s\t%d\t%s\t%d\t%d\t%s\n' "$k" "$commit" "$rand" "$s" "$i1" "${L[$i1]}" "$i2" "$j" "${L[$j]}"
done
