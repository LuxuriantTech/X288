set dir $::env(I)
set mode $::env(MODE)
set variant $::env(CORNER)
foreach f [lsort [glob $dir/*_${variant}_*V_*C.lib]] {read_liberty $f}
read_db $mode.odb
read_sdc final.sdc
source $dir/setRC.tcl
if {$mode eq "routed"} {
    if {$variant eq "typ"} {
        define_process_corner -ext_model_index 0 nominal
        extract_parasitics -ext_model_file $dir/IHP_rcx_patterns.rules -coupling_threshold 0.1
        write_spef routed.spef
    }
    read_spef routed.spef
    report_parasitic_annotation -report_unannotated
} else {
    estimate_parasitics -global_routing
}
check_setup -verbose
report_checks -path_delay min_max -fields {slew cap net fanout input_pins} -digits 5 > $mode-$variant.rpt
report_check_types -max_slew -max_capacitance -max_fanout -violators -digits 5 > rules-$mode-$variant.rpt
set ports [get_pins -hierarchical -filter {name =~ *A_DOUT*} *]
puts "SRAM_OUTS [llength $ports]"
report_checks -through $ports -path_delay min_max -digits 5 > sram-$mode-$variant.rpt
foreach dir {max min} {
    report_worst_slack -$dir -digits 5
    report_tns -$dir -digits 5
    puts "FAILURES $dir [llength [find_timing_paths -path_delay $dir -slack_max 0 -group_path_count 100000]]"
}
puts "COMPLETE $variant"
