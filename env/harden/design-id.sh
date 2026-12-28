# shellcheck shell=bash
# design_id_check VIEW ID: does the generated chip view VIEW carry the 32-bit design ID ID (0x + 8 hex digits) the way
# READ returns it? (W6-F1c item 2, 2026-12-02, ruling W6-30, blind case W6-E H03; W6-F1d item 1, 2026-12-02, ruling
# W6-33 (2), blind case W6-E part 3 I20; sourced by env/harden/harden.sh, the local check, and by
# env/harden/harden-job.sh's prep, the check on the build machine: one rule for both.)
# The rule, from the spec and the view's structure: isa:10685-10686 (at dfe9e29c and 14b22022) READ 0x38 ID_H =
# ID[31:16], 0x39 ID_L = ID[15:0]. Both parts must hold:
# (1) form (W6-F1c): the view holds a wire assigned the 16-bit constant of each half (`assign H = 16'b<ID[31:16]>;`,
#     `assign L = 16'b<ID[15:0]>;`) and EXACTLY ONE two-way mux between such wires, `assign Y = S ? L : H;`, whose select
#     S is a bit-0 slice (`assign S = X[0:0];`). In the P view of hw pin 7a004fa
#     (docs/plans/w6-f2/r0-input/P/protoemu_chip.v, lines 27666-27669) that is `_13292 = _13289 ? _13291 : _13290` with
#     _13289 = _4858[0:0], _4858 = u_host_if$hif_addr[7:0]. A half-swapped ID (both constants present, in the other
#     roles), a mux the other way round, a select other than bit 0, no such mux or more than one are refused.
# (2) READ by address (W6-F1d): the READ word of the host interface, the wire u_host_if$hif_rword, worked out from the
#     view's own assign statements with the READ address register u_host_if$hif_addr (a 16-bit reg) set to 0x0038 and
#     every other register, input and instance output unknown (x), must be exactly ID[31:16]; with 0x0039, ID[15:0].
#     So the ID halves must be what READ returns at those addresses, decided by the address alone: a select taken from
#     anything but the address (I20: `_13289 = _42[0:0]`, an internal bus), an ID mux that the READ word never reaches,
#     a decode of another address, a select inverted or on another bit are refused (READ 0x38 or 0x39 gives x bits or
#     another value). In the P view: hif_rword = _13070 ? _13330 : _13327 with _13070 = _4858[7:6][1:1], _13327 =
#     _13071 ? _13326 : _13293, _13293 = _13074 ? _13292 : _13288, _13074 = (_4858[5:1] == 5'b11100) (lines 28331-28338).
#     The evaluation knows the forms the generator writes: constants N'b..., names, slices X[h:l] / X[i], concatenations
#     { a, b, ... } (also across lines), ~ a, a ? b : c, a OP b with OP in & | ^ == != < > <= >= + -. A mux whose select
#     is x gives x; any other form, a name assigned more than once or in part, or a name without a declaration gives x or
#     a refusal (fail-closed). If a later view names the READ address register or the READ word otherwise, every chip is
#     refused with that reason until this file is changed (stage the view with harden.sh --stage-only first).
# Only this READ copy is read here; the O7 identity-walk copy of the ID (a separate tree of constant bits in the view)
# is checked by the job's gltest / glself steps, which run test/tt/gl with EXPECT_DESIGN_ID = the staged DESIGN_ID
# (docs/plans/w6-f1/README.md section 9).
# Prints one line: "design ID <ID>: READ 0x38 <H wire>, 0x39 <L wire>, mux <Y> = <S> ? <L> : <H>; READ word
# u_host_if$hif_rword: 0x0038 -> 0x<ID_H>, 0x0039 -> 0x<ID_L>" (return 0) or the reason (return 1). Needs only bash and
# POSIX awk (no recursion: mawk's evaluation stack holds about 60 nested calls).
design_id_check() {
  local view=$1 did=$2 id hi lo i form rd
  [[ $did =~ ^0x[0-9A-Fa-f]{8}$ ]] || { echo "design ID '$did' is not 0x followed by 8 hex digits"; return 1; }
  [ -r "$view" ] || { echo "cannot read $view"; return 1; }
  id=$((did)); hi="" lo=""
  for i in $(seq 31 -1 16); do hi+=$(( (id >> i) & 1 )); done
  for i in $(seq 15 -1 0); do lo+=$(( (id >> i) & 1 )); done
  form=$(awk -v H="16'b$hi" -v L="16'b$lo" -v ID="$did" '
    $1 == "assign" && $3 == "=" && NF == 4 {
      v = $4; sub(/;$/, "", v)
      if (v == H) { hw[$2] = 1; nh++ }
      if (v == L) { lw[$2] = 1; nl++ }
      if (v ~ /\[0:0\]$/) bit0[$2] = 1
      next
    }
    $1 == "assign" && $3 == "=" && NF == 8 && $5 == "?" && $7 == ":" {
      e = $8; sub(/;$/, "", e)
      n++; my[n] = $2; ms[n] = $4; mt[n] = $6; me[n] = e
    }
    END {
      if (!nh) { printf "no wire is assigned %s (ID[31:16], READ 0x38 ID_H)\n", H; exit 1 }
      if (!nl) { printf "no wire is assigned %s (ID[15:0], READ 0x39 ID_L)\n", L; exit 1 }
      k = 0
      for (j = 1; j <= n; j++)
        if ((mt[j] in hw || mt[j] in lw) && (me[j] in hw || me[j] in lw)) { k++; c = j }
      if (k != 1) { printf "%d two-way muxes select between the constants %s and %s, want exactly 1 (READ 0x38-0x39)\n", k, H, L; exit 1 }
      if (!(mt[c] in lw) || !(me[c] in hw)) {
        printf "READ returns the halves the other way round: %s = %s ? %s : %s (want %s ? <%s> : <%s>, isa 0x38 ID_H = ID[31:16])\n", my[c], ms[c], mt[c], me[c], ms[c], L, H
        exit 1
      }
      if (!(ms[c] in bit0)) { printf "the select %s of %s is not a bit-0 slice (READ address bit 0: 0x38 ID_H, 0x39 ID_L)\n", ms[c], my[c]; exit 1 }
      printf "design ID %s: READ 0x38 %s, 0x39 %s, mux %s = %s ? %s : %s\n", ID, me[c], mt[c], my[c], ms[c], mt[c], me[c]
    }' "$view") || { echo "$form"; return 1; }
  rd=$(design_id_read_word "$view" "$hi" "$lo") || { echo "$rd"; return 1; }
  echo "$form; $rd"
}

# design_id_read_word VIEW HI16 LO16: part (2) above. HI16 / LO16 are the 16 bits (MSB first) READ must give at 0x38 /
# 0x39. Prints "READ word u_host_if$hif_rword: 0x0038 -> 0x...., 0x0039 -> 0x...." (return 0) or the reason (return 1).
design_id_read_word() {
  awk -v HI="$2" -v LO="$3" '
    function rep(c, w,   s) { s = ""; while (w-- > 0) s = s c; return s }
    function lit(tok,   q, w, b) {            # N'"'"'b<bits> -> the bits, MSB first; "" if not a binary constant
      q = index(tok, "'"'"'b"); if (q < 2) return ""
      w = substr(tok, 1, q - 1); b = substr(tok, q + 2)
      if (w !~ /^[0-9]+$/ || b !~ /^[01xXzZ_]+$/) return ""
      gsub(/_/, "", b); gsub(/[XzZ]/, "x", b); w += 0
      while (length(b) < w) b = "0" b
      if (length(b) > w) b = substr(b, length(b) - w + 1)
      return b
    }
    function W(nm) { if (nm in width) return width[nm]; BAD = "no declaration (width) for " nm; return 0 }
    function val_of(nm) {                      # the value if known, else "" (NEED = nm when it is still to be worked out)
      if (nm == ADDR) return AV
      if (nm in val) return val[nm]
      if (!(nm in rhs) || (nm in multi) || (nm in part)) {   # a register, an input, an instance output: unknown
        if (W(nm) == 0) return ""
        val[nm] = rep("x", width[nm]); return val[nm]
      }
      NEED = nm; return ""
    }
    function get(tok,   p, base, rng, hl, h, l, s, w) {
      s = lit(tok); if (s != "") return s
      p = index(tok, "[")
      if (!p) return val_of(tok)
      base = substr(tok, 1, p - 1); rng = substr(tok, p + 1)
      if (rng ~ /^[0-9]+:[0-9]+\]$/) { split(substr(rng, 1, length(rng) - 1), hl, ":"); h = hl[1] + 0; l = hl[2] + 0 }
      else if (rng ~ /^[0-9]+\]$/) { h = l = substr(rng, 1, length(rng) - 1) + 0 }
      else { BAD = "unsupported select " tok; return "" }
      s = val_of(base); if (s == "") return ""
      w = length(s)
      if (h >= w || l > h) { BAD = "select " tok " outside the " w " bits of " base; return "" }
      return substr(s, w - h, h - l + 1)
    }
    function bnot(a,   i, r, x) { r = ""; for (i = 1; i <= length(a); i++) { x = substr(a, i, 1); r = r (x == "0" ? "1" : x == "1" ? "0" : "x") } return r }
    function bop(op, a, b,   i, r, x, y) {
      r = ""
      for (i = 1; i <= length(a); i++) {
        x = substr(a, i, 1); y = substr(b, i, 1)
        if (op == "&") r = r ((x == "0" || y == "0") ? "0" : (x == "1" && y == "1") ? "1" : "x")
        else if (op == "|") r = r ((x == "1" || y == "1") ? "1" : (x == "0" && y == "0") ? "0" : "x")
        else r = r ((x == "x" || y == "x") ? "x" : (x == y ? "0" : "1"))
      }
      return r
    }
    function beq(a, b,   i, x, y, u) {
      u = 0
      for (i = 1; i <= length(a); i++) { x = substr(a, i, 1); y = substr(b, i, 1); if (x == "x" || y == "x") u = 1; else if (x != y) return "0" }
      return u ? "x" : "1"
    }
    function badd(a, b, cin,   i, s, r) {
      if (index(a, "x") || index(b, "x")) return rep("x", length(a))
      r = ""
      for (i = length(a); i >= 1; i--) { s = substr(a, i, 1) + substr(b, i, 1) + cin; r = (s % 2) r; cin = int(s / 2) }
      return r
    }
    function compute(nm,   s, n, t, a, b, c, i, r, op) {  # the value of nm, or "" (NEED or BAD set)
      if (!(nm in rhs) || (nm in multi) || (nm in part)) return val_of(nm)   # driven otherwise or more than once: unknown
      s = rhs[nm]; gsub(/\{/, " { ", s); gsub(/\}/, " } ", s); gsub(/,/, " , ", s)
      n = split(s, t, " ")
      if (t[1] == "{") {
        if (t[n] != "}" || n < 3) { BAD = "malformed concatenation in the assign of " nm; return "" }
        r = ""
        for (i = 2; i < n; i += 2) {
          if (i + 1 < n && t[i + 1] != ",") { BAD = "malformed concatenation in the assign of " nm; return "" }
          a = get(t[i]); if (a == "") return ""
          r = r a
        }
        return r
      }
      if (n == 1) return get(t[1])
      if (n == 2 && t[1] == "~") { a = get(t[2]); return a == "" ? "" : bnot(a) }
      if (n == 5 && t[2] == "?" && t[4] == ":") {
        c = get(t[1]); if (c == "") return ""
        if (length(c) != 1) { BAD = "the select " t[1] " of " nm " is " length(c) " bits"; return "" }
        if (c == "1") return get(t[3])
        if (c == "0") return get(t[5])
        return W(nm) ? rep("x", width[nm]) : ""
      }
      if (n == 3) {
        op = t[2]
        if (op !~ /^(&|\||\^|==|!=|<|>|<=|>=|\+|-)$/) return W(nm) ? rep("x", width[nm]) : ""
        a = get(t[1]); if (a == "") return ""
        b = get(t[3]); if (b == "") return ""
        if (length(a) != length(b)) { BAD = "operands of " op " in the assign of " nm " differ in width"; return "" }
        if (op == "&" || op == "|" || op == "^") return bop(op, a, b)
        if (op == "==") return beq(a, b)
        if (op == "!=") { r = beq(a, b); return r == "x" ? "x" : (r == "1" ? "0" : "1") }
        if (op == "+") return badd(a, b, 0)
        if (op == "-") return badd(a, bnot(b), 1)
        if (index(a, "x") || index(b, "x")) return "x"
        a = "b" a; b = "b" b                         # string comparison of equal-length bit strings = unsigned order
        if (op == "<") return (a < b) ? "1" : "0"
        if (op == ">") return (a > b) ? "1" : "0"
        if (op == "<=") return (a <= b) ? "1" : "0"
        return (a >= b) ? "1" : "0"
      }
      return W(nm) ? rep("x", width[nm]) : ""       # any other form: unknown
    }
    function evaluate(target, addr,   sp, nm, r, steps, stk, onst) {   # demand-driven, explicit stack
      delete val; AV = addr; BAD = ""
      sp = 1; stk[1] = target; onst[target] = 1; steps = 0
      while (sp > 0) {
        if (++steps > 400000) { BAD = "more than 400000 evaluation steps"; return "" }
        nm = stk[sp]
        if (nm in val) { delete onst[nm]; sp--; continue }
        NEED = ""
        r = compute(nm)
        if (BAD != "") return ""
        if (r != "") {
          if ((nm in width) && length(r) != width[nm]) { BAD = sprintf("%s is declared %d bits, its assign gives %d", nm, width[nm], length(r)); return "" }
          val[nm] = r; delete onst[nm]; sp--; continue
        }
        if (NEED == "") { BAD = "cannot work out " nm; return "" }
        if (NEED in onst) { BAD = "the assigns loop through " NEED; return "" }
        stk[++sp] = NEED; onst[NEED] = 1
      }
      return val[target]
    }
    function hex(b,   i, v) { if (index(b, "x")) return "16'"'"'b" b; v = 0; for (i = 1; i <= length(b); i++) v = v * 2 + substr(b, i, 1); return sprintf("0x%04X", v) }
    BEGIN { ADDR = "u_host_if$hif_addr"; RW = "u_host_if$hif_rword" }
    inas { buf = buf " " $0; if ($0 ~ /;[ \t]*$/) take(); next }
    $1 == "assign" { buf = $0; if ($0 ~ /;[ \t]*$/) take(); else inas = 1; next }
    ($1 == "wire" || $1 == "reg" || $1 == "input" || $1 == "output") && NF >= 2 {
      if ($2 ~ /^\[[0-9]+:[0-9]+\]$/) { split(substr($2, 2, length($2) - 2), hl, ":"); w = hl[1] - hl[2] + 1; nm = $3 }
      else { w = 1; nm = $2 }
      sub(/[;,]$/, "", nm)
      if (nm != "" && w > 0) { width[nm] = w; kind[nm] = $1 }
      next
    }
    function take(   s, p, l) {
      inas = 0; s = buf; sub(/^[ \t]*assign[ \t]+/, "", s); sub(/;[ \t]*$/, "", s)
      p = index(s, " = "); if (!p) return
      l = substr(s, 1, p - 1); gsub(/[ \t]/, "", l)
      if (index(l, "[")) { part[substr(l, 1, index(l, "[") - 1)] = 1; return }
      if (l in rhs) multi[l] = 1
      rhs[l] = substr(s, p + 3)
    }
    END {
      if (!(ADDR in width) || kind[ADDR] != "reg" || width[ADDR] != 16) { printf "the view has no 16-bit register %s (the host interface READ address)\n", ADDR; exit 1 }
      if (!(RW in rhs) || !(RW in width) || width[RW] != 16) { printf "the view assigns no 16-bit wire %s (the host interface READ word)\n", RW; exit 1 }
      split("0000000000111000 0000000000111001", A, " "); split(HI " " LO, WANT, " "); split("0x38 0x39", AN, " "); split("ID[31:16] ID[15:0]", WN, " ")
      for (k = 1; k <= 2; k++) {
        got[k] = evaluate(RW, A[k])
        if (BAD != "") { printf "READ %s: %s with %s = 0x00%s cannot be worked out from the assigns: %s\n", AN[k], RW, ADDR, substr(AN[k], 3), BAD; exit 1 }
        if (got[k] != WANT[k]) {
          printf "READ %s returns %s (%s with %s = 0x00%s, every other register and input unknown), want %s = %s\n", AN[k], hex(got[k]), RW, ADDR, substr(AN[k], 3), WN[k], hex(WANT[k])
          exit 1
        }
      }
      printf "READ word %s: 0x0038 -> %s, 0x0039 -> %s\n", RW, hex(got[1]), hex(got[2])
    }' "$1"
}
