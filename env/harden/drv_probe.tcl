# SPDX-License-Identifier: Apache-2.0
# W6-F3 round 2 part 2 (role 辛, 2026-12-05): read-only probe of a drv candidate's newest database (env PROBE_ODB), run by
# env/harden/harden-job.sh step drv with HJ_DRV_PROBE=env/harden/drv_probe.tcl as `openroad -no_init -exit` in the pinned
# LibreLane image. It answers which cell drives every signal input of the hard macros (the SRAM pins whose max_transition
# is 0.5952 ns at the slow corner) and from how far, after a candidate's repairs; it reads only the database (no liberty,
# no parasitics: a report of structure, not of slew). Nothing is written. Lines:
#   PROBE pin=<macro inst>/<pin> driver=<inst>/<pin>(<master>)|port:<name>|none dist_um=<x>|- sinks=<n> net=<net>
#       every signal input (INPUT, not POWER/GROUND) of every block instance; dist_um = Manhattan distance between the
#       driver pin's and this pin's average shape centres
#   PROBE far <the same fields>            the pins with dist_um > PROBE_FAR_UM (default 60)
#   PROBE drv inst=<i>(<master>) net=<n> sinks=<n> hpwl_um=<x> max_dist_um=<x> sink_masters=<master>:<n>,...
#       the output net of each instance named in env PROBE_DRIVERS (space separated); "PROBE drv inst=<i> notfound"
#   PROBE summary pins=<n> dist_gt60=<n> dist_gt100=<n> dist_gt200=<n> far_masters=<master>:<n>,... errors=<n>
#   PROBE error <text>                     a pin or instance the probe could not read (counted in errors)
#   PROBE END pins=<n>                     last line; absent if the script stopped (the drv step then fails)
read_db $::env(PROBE_ODB)
set block [ord::get_db_block]
set dbu [$block getDefUnits]
set far 60.0
if {[info exists ::env(PROBE_FAR_UM)] && $::env(PROBE_FAR_UM) ne ""} { set far $::env(PROBE_FAR_UM) }
proc um {v} { return [format %.1f [expr {double($v) / $::dbu}]] }
proc pxy {t} { set a [$t getAvgXY]; return [list [lindex $a 1] [lindex $a 2]] }
proc isnull {o} { return [expr {$o eq "NULL" || $o eq ""}] }
proc cnt_add {arr key} { upvar $arr a; if {![info exists a($key)]} { set a($key) 0 }; incr a($key) }
proc cnt_str {arr} {
  upvar $arr a
  set l {}
  foreach k [lsort [array names a]] { lappend l "$k:$a($k)" }
  if {[llength $l] == 0} { return "-" }
  return [join $l ,]
}
set n 0; set g60 0; set g100 0; set g200 0; set errors 0
array set fm {}
# one macro pin: prints its line(s), updates the counters; returns without output for a non-input or supply pin
# (a proc, so that nothing inside a catch uses continue: catch would report it as code 4)
proc probe_pin {inst it} {
  global n g60 g100 g200 far fm
  set mt [$it getMTerm]
  set st [$mt getSigType]
  if {$st eq "POWER" || $st eq "GROUND" || [$mt getIoType] ne "INPUT"} { return }
  incr n
  set pin "[$inst getName]/[$mt getName]"
  set net [$it getNet]
  if {[isnull $net]} { puts "PROBE pin=$pin driver=none dist_um=- sinks=0 net=none"; return }
  set drv ""; set sinks 0; set port ""
  foreach t [$net getITerms] { if {[$t isOutputSignal]} { set drv $t } else { incr sinks } }
  foreach b [$net getBTerms] { if {[$b getIoType] eq "INPUT"} { set port [$b getName] } else { incr sinks } }
  set dist "-"
  if {$drv ne ""} {
    lassign [pxy $drv] dx dy
    lassign [pxy $it] px py
    set dist [um [expr {abs($dx - $px) + abs($dy - $py)}]]
    set dm [[[$drv getInst] getMaster] getName]
    set dname "[[$drv getInst] getName]/[[$drv getMTerm] getName]($dm)"
  } elseif {$port ne ""} {
    set dname "port:$port"
  } else {
    set dname "none"
  }
  set line "pin=$pin driver=$dname dist_um=$dist sinks=$sinks net=[$net getName]"
  puts "PROBE $line"
  if {$dist ne "-"} {
    if {$dist > 60} { incr g60 }
    if {$dist > 100} { incr g100 }
    if {$dist > 200} { incr g200 }
    if {$dist > $far} { puts "PROBE far $line"; cnt_add fm $dm }
  }
}
# one named driver instance: its output net(s)
proc probe_drv {name} {
  set block [ord::get_db_block]
  set inst [$block findInst $name]
  if {[isnull $inst]} { puts "PROBE drv inst=$name notfound"; return }
  set master [[$inst getMaster] getName]
  foreach t [$inst getITerms] {
    if {![$t isOutputSignal]} continue
    set net [$t getNet]
    if {[isnull $net]} { puts "PROBE drv inst=${name}($master) net=none"; continue }
    lassign [pxy $t] dx dy
    set xs [list $dx]; set ys [list $dy]; set ns 0; set md 0
    array set sm {}
    foreach s [$net getITerms] {
      if {[$s isOutputSignal]} continue
      incr ns
      lassign [pxy $s] sx sy
      lappend xs $sx; lappend ys $sy
      set d [expr {abs($dx - $sx) + abs($dy - $sy)}]
      if {$d > $md} { set md $d }
      cnt_add sm [[[$s getInst] getMaster] getName]
    }
    set hp [expr {([tcl::mathfunc::max {*}$xs] - [tcl::mathfunc::min {*}$xs]) + ([tcl::mathfunc::max {*}$ys] - [tcl::mathfunc::min {*}$ys])}]
    puts "PROBE drv inst=${name}($master) net=[$net getName] sinks=$ns hpwl_um=[um $hp] max_dist_um=[um $md] sink_masters=[cnt_str sm]"
  }
}
foreach inst [$block getInsts] {
  if {![[$inst getMaster] isBlock]} continue
  foreach it [$inst getITerms] {
    if {[catch {probe_pin $inst $it} e]} { incr errors; puts "PROBE error pin [$inst getName]: $e" }
  }
}
if {[info exists ::env(PROBE_DRIVERS)]} {
  foreach name [split [string trim $::env(PROBE_DRIVERS)]] {
    if {$name eq ""} continue
    if {[catch {probe_drv $name} e]} { incr errors; puts "PROBE error drv $name: $e" }
  }
}
puts "PROBE summary pins=$n dist_gt60=$g60 dist_gt100=$g100 dist_gt200=$g200 far_masters=[cnt_str fm] errors=$errors"
puts "PROBE END pins=$n"
