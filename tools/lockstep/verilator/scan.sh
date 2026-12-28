#!/usr/bin/env bash
# tools/lockstep/verilator/scan.sh FILE.v (W4-J, role 乙, 2026-11-22; contract tools/lockstep/README.md H.11 and
# docs/plans/w4-j/README.md 3): lists what the Verilator side needs to know of a flat Verilog module written by
# Hardcaml (`Rtl.output ... Verilog`) or by yosys write_verilog. One declaration per line is assumed (both writers do
# that); escaped identifiers (\name followed by a blank) are unescaped. Output, one fact per line:
#   in NAME WIDTH | out NAME WIDTH       the module's ports
#   decl NAME                            a declared name that does not start with "_" or "$" (marked public)
#   reg NAME WIDTH                       a register or memory: the left side of a non-blocking assignment
#                                        (memories: the word width); outside "assign" statements only
#   alias A R                            "assign A = R;" with R a plain name
# Exit 0, or 2 if FILE cannot be read.
set -u
[ $# -eq 1 ] && [ -r "$1" ] || { echo "usage: scan.sh FILE.v" >&2; exit 2; }
awk '
function unesc(s) { if (substr(s, 1, 1) == "\\") { s = substr(s, 2); sub(/[ \t].*$/, "", s) } return s }
function plainname(s,   n) {
  if (substr(s, 1, 1) == "\\") return unesc(s)
  n = s; sub(/[ \t;,\[=)].*$/, "", n); return n
}
function strip_if(s,   pre, i, k) {
  # "if (COND) REST": REST (the last ")" before the "<=" ends COND)
  pre = substr(s, 1, index(s, "<=") - 1); k = 0
  for (i = 1; i <= length(pre); i++) if (substr(pre, i, 1) == ")") k = i
  s = substr(s, k + 1); sub(/^[ \t]+/, "", s); return s
}
{
  l = $0
  sub(/\/\/.*$/, "", l)
  s = l; sub(/^[ \t]+/, "", s)
  if (s ~ /^(input|output|inout|wire|reg)[ \t]/) {
    kind = s; sub(/[ \t].*$/, "", kind)
    sub(/^[a-z]+[ \t]+/, "", s)
    if (s ~ /^(wire|reg)[ \t]/) sub(/^[a-z]+[ \t]+/, "", s)
    if (s ~ /^signed[ \t]/) sub(/^signed[ \t]+/, "", s)
    w = 1
    if (s ~ /^\[[0-9]+:[0-9]+\]/) {
      r = s; sub(/\].*$/, "", r); sub(/^\[/, "", r)
      split(r, p, ":"); w = p[1] - p[2]; if (w < 0) w = -w; w = w + 1
      sub(/^\[[0-9]+:[0-9]+\][ \t]*/, "", s)
    }
    nm = plainname(s)
    if (nm != "") {
      if (!(nm in width)) width[nm] = w
      if (kind == "input" && !(nm in port)) { port[nm] = 1; print "in " nm " " w }
      if (kind == "output" && !(nm in port)) { port[nm] = 1; print "out " nm " " w }
      if (!(nm in decl) && nm !~ /^[_$]/) { decl[nm] = 1; print "decl " nm }
    }
    next
  }
  if (s ~ /^assign[ \t]/) {
    t = s; sub(/^assign[ \t]+/, "", t)
    a = plainname(t)
    rhs = t; sub(/^[^=]*=[ \t]*/, "", rhs); sub(/[ \t]*;[ \t]*$/, "", rhs)
    if (substr(rhs, 1, 1) == "\\") rhs = unesc(rhs)
    if (a != "" && rhs ~ /^[A-Za-z_][A-Za-z0-9_$]*$/) print "alias " a " " rhs
    next
  }
  if (index(s, "<=") > 0) {
    if (s ~ /^if[ \t]*\(/) s = strip_if(s)
    if (s ~ /^else[ \t]/) { sub(/^else[ \t]+/, "", s); if (s ~ /^if[ \t]*\(/) s = strip_if(s) }
    lhs = substr(s, 1, index(s, "<=") - 1)
    sub(/[ \t]+$/, "", lhs)
    if (substr(lhs, 1, 1) == "\\") nm = unesc(lhs " ")
    else { nm = lhs; sub(/\[.*$/, "", nm); sub(/[ \t]+$/, "", nm) }
    if (nm ~ /^[A-Za-z_$][A-Za-z0-9_$.:]*$/ && !(nm in isreg)) { isreg[nm] = 1; order[++nreg] = nm }
  }
}
END { for (i = 1; i <= nreg; i++) { n = order[i]; print "reg " n " " ((n in width) ? width[n] : 0) } }
' "$1"
