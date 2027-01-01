# Sensitivity only, no characterization of process variation.
source extract.tcl
foreach shift {0.01 0.03 0.05} {
    set_timing_derate -early -cell_delay [expr {1.0-$shift}]
    set_timing_derate -late -cell_delay [expr {1.0+$shift}]
    puts "SENSITIVITY $shift"
    report_worst_slack -max -digits 3
    report_worst_slack -min -digits 3
    report_tns -max
    report_tns -min
}
