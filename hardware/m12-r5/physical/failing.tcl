# Diagnose the original 40 ns case, keeping the external reset timed.
set dir $::env(I)
foreach f [lsort [glob $dir/*_slow_*V_*C.lib]] {read_liberty $f}
read_db routed.odb
read_sdc final.sdc
source $dir/setRC.tcl
read_spef routed.spef
report_checks -path_delay max -slack_max 0 -group_path_count 100 -digits 5 > slow-failures.rpt
puts "ENDPOINTS [llength [find_timing_paths -path_delay max -slack_max 0 -group_path_count 100000]]"
