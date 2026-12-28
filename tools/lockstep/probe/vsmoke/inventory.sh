#!/usr/bin/env bash
# W4-A2 task 1 (u09 1.1 "First W4 infrastructure step"): what C/C++ toolchain does the image have?
# Read-only; prints facts and never fails on a missing tool (the verdict is vsmoke/run.sh's).
set -u
echo "== inventory $(date -u +%Y-%m-%dT%H:%M:%SZ) user=$(id -un) uid=$(id -u)"
echo "== os"; sed -n 's/^\(PRETTY_NAME\|VERSION_CODENAME\)=//p' /etc/os-release
echo "== command -v"
for t in g++ c++ gcc cc clang++ clang make perl python3 ccache verilator verilator_bin; do
  p=$(command -v "$t" 2>/dev/null) && echo "  $t: $p" || echo "  $t: MISSING"
done
echo "== versions"
for t in g++ c++ gcc cc clang++ make; do
  command -v "$t" >/dev/null 2>&1 && echo "  $t: $("$t" --version 2>&1 | head -1)"
done
verilator --version 2>&1 | sed 's/^/  /'
echo "== verilator root and its build defaults"
vr=$(verilator --getenv VERILATOR_ROOT 2>/dev/null); echo "  VERILATOR_ROOT=$vr"
for k in CXX LINK AR PERL PYTHON3 CFG_CXXFLAGS_STD CFG_CXXFLAGS_STD_NEWEST; do
  echo "  getenv $k=$(verilator --getenv "$k" 2>/dev/null)"
done
[ -f "$vr/include/verilated.mk" ] && grep -nE '^(CXX|LINK|AR|PYTHON3|CFG_[A-Z_]*) *[:?]?=' "$vr/include/verilated.mk" | sed 's/^/  verilated.mk:/'
echo "== dpkg: compilers and C++ runtime"
dpkg-query -W -f='  ${Package} ${Version} ${Status}\n' 'g++*' 'gcc*' 'cpp*' 'libstdc++*' 'build-essential' 'clang*' 'libc6-dev' 'binutils' 2>/dev/null \
  | grep -v 'not-installed' || echo "  (none matched)"
echo "== apt sources (snapshot pin?)"
for f in /etc/apt/sources.list /etc/apt/sources.list.d/*; do
  [ -f "$f" ] && { echo "  -- $f"; grep -vE '^\s*(#|$)' "$f" | sed 's/^/     /'; }
done
grep -rhs 'snapshot' /etc/apt/apt.conf.d/ /etc/apt/sources.list.d/ /etc/apt/sources.list | sed 's/^/  snapshot-line: /' || true
echo "== end inventory"
