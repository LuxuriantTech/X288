# Clock-only sensitivity on the identical routed database and extracted RC network.
set dir $::env(I)
set variant $::env(CORNER)
foreach f [lsort [glob $dir/*_${variant}_*V_*C.lib]] {read_liberty $f}
read_db routed.odb
source $dir/setRC.tcl
read_spef routed.spef
set fd [open final.sdc r]
set original [read $fd]
close $fd
if {[regsub -all -- {-period 40\.0000 } $original {-period 41.0000 } revised]!=1} {
    error "unexpected clock definition"
}
set fd [open sensitivity.sdc w]
puts -nonewline $fd $revised
close $fd
read_sdc sensitivity.sdc
report_checks -path_delay min_max -digits 5 > check41-$variant.rpt
report_check_types -max_slew -max_capacitance -max_fanout -violators -digits 5 > rules41-$variant.rpt
foreach dir {max min} {
    report_worst_slack -$dir -digits 5
    puts "FAILURES $dir [llength [find_timing_paths -path_delay $dir -slack_max 0 -group_path_count 100000]]"
}
puts "COMPLETE $variant"
