# SPDX-License-Identifier: Apache-2.0
# Recovery/removal STA for one corner (design v1 section 7 G-B: the author-written STA report step).
# Run by tools/gates/rr_sta.py inside the pinned LibreLane image:
#     sta -no_splash -exit rr_sta.tcl        with RR_VARS=<corner vars file written by rr_sta.py prepare>
# The vars file sets ::rr(corner) ::rr(libs) ::rr(nl) ::rr(top) ::rr(sdc) ::rr(spef) ::rr(async_file)
# ::rr(tie_cells) ::rr(inject_mode) ::rr(inject_ns) ::rr(max_paths).
# LibreLane 3.1.0.dev3 counts violations with find_timing_paths over every path group (corner.tcl
# L274/L309), so recovery/removal are already inside its setup/hold counts when OpenSTA checks
# them; it does not report them separately. This script turns the checks on explicitly, reports the
# "asynchronous" path group on its own for max (recovery) and min (removal), and lists every
# asynchronous pin of the netlist (from the liberty recovery arcs, rr_sta.py) so that the parser can
# prove that each one was timed. Output lines start with "RR-" markers; rr_sta.py parses them.
# Negative controls (inject_mode recovery|removal): add inject_ns of net delay on the reset net
# into the worst recovery endpoint, or on the clock net into the worst removal endpoint's clock pin
# (set_assigned_delay, STA only; the layout is not changed). A report made with an injection is
# marked as such and gate_b.py never accepts it.

source $::env(RR_VARS)
set c $::rr(corner)
set sta_recovery_removal_checks_enabled 1
puts "RR-META corner $c sta_version [sta::version] checks_enabled $sta_recovery_removal_checks_enabled"

define_corners $c
foreach lib $::rr(libs) {
    read_liberty -corner $c $lib
}
read_verilog $::rr(nl)
link_design $::rr(top)
read_sdc $::rr(sdc)
read_spef -corner $c $::rr(spef)

proc rr_driver {pin} {
    set net [get_nets -quiet -of_objects $pin]
    if {$net == ""} { return "" }
    foreach q [get_pins -quiet -of_objects $net] {
        if {[get_property $q direction] == "output"} { return $q }
    }
    return ""
}

# every asynchronous pin of the netlist (async_file lines: "<lib cell> <async pin> <its clock pin>"):
# signal-driven, driven by a tie cell (const), undriven, or missing from the instance
set fh [open $::rr(async_file) r]
set lines [split [string trim [read $fh]] "\n"]
close $fh
array set async {}
foreach line $lines {
    set f [regexp -all -inline {\S+} $line]
    if {[llength $f] == 3} { lappend async([lindex $f 0]) [list [lindex $f 1] [lindex $f 2]] }
}
set n_async 0
foreach inst [get_cells *] {
    set ref [get_property $inst ref_name]
    if {![info exists async($ref)]} { continue }
    foreach pc $async($ref) {
        set pname "[get_full_name $inst]/[lindex $pc 0]"
        set pin [get_pins -quiet $pname]
        if {$pin == ""} { puts "RR-ASYNC-PIN $pname missing"; incr n_async; continue }
        set d [rr_driver $pin]
        if {$d == ""} {
            set st undriven
        } elseif {[lsearch -exact $::rr(tie_cells) [get_property [get_cells -of_objects $d] ref_name]] >= 0} {
            set st const
        } else {
            set st signal
        }
        puts "RR-ASYNC-PIN $pname $st"
        incr n_async
    }
}
puts "RR-ASYNC-COUNT $n_async"

if {$::rr(inject_mode) != ""} {
    set kind [expr {$::rr(inject_mode) == "recovery" ? "max" : "min"}]
    set done 0
    foreach path [find_timing_paths -path_delay $kind -path_group asynchronous -sort_by_slack \
                      -group_path_count 1000 -unique_paths_to_endpoint] {
        set ep [get_property $path endpoint]
        if {$::rr(inject_mode) == "recovery"} {
            set to $ep
        } else {
            # the clock pin that the endpoint's removal arc is related to
            set inst [get_cells -of_objects $ep]
            set ref [get_property $inst ref_name]
            set to ""
            foreach pc $async($ref) {
                if {"[get_full_name $inst]/[lindex $pc 0]" == [get_full_name $ep]} {
                    set to [get_pins -quiet "[get_full_name $inst]/[lindex $pc 1]"]
                }
            }
            if {$to == ""} { continue }
        }
        set from [rr_driver $to]
        if {$from == ""} { continue }
        set_assigned_delay -net -from $from -to $to $::rr(inject_ns)
        puts "RR-INJECT $::rr(inject_mode) [get_full_name $from] -> [get_full_name $to] $::rr(inject_ns) endpoint [get_full_name $ep]"
        set done 1
        break
    }
    if {!$done} { puts "RR-INJECT $::rr(inject_mode) FAILED no endpoint with a driven net" }
}

puts "RR-SECTION recovery"
report_checks -path_delay max -path_group asynchronous -format end -corner $c \
    -group_path_count $::rr(max_paths) -endpoint_path_count 1 -digits 4
puts "RR-SECTION removal"
report_checks -path_delay min -path_group asynchronous -format end -corner $c \
    -group_path_count $::rr(max_paths) -endpoint_path_count 1 -digits 4
puts "RR-SECTION worst-recovery"
report_checks -path_delay max -path_group asynchronous -corner $c -group_path_count 1 -digits 4
puts "RR-SECTION worst-removal"
report_checks -path_delay min -path_group asynchronous -corner $c -group_path_count 1 -digits 4
# the same inputs must reproduce LibreLane's own setup/hold worst slack for this corner (metrics
# timing__setup__ws__corner / timing__hold__ws__corner): a check that libs, netlist, SDC and SPEF
# are the ones LibreLane used
puts "RR-SECTION crosscheck"
puts "RR-WS setup [format %.6f [worst_slack -corner $c -max]]"
puts "RR-WS hold [format %.6f [worst_slack -corner $c -min]]"
puts "RR-END"
