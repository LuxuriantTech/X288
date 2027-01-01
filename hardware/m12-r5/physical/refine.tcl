set dir $::env(I)
foreach f [lsort [glob $dir/*typ_1p20V_25C.lib]] {read_liberty $f}
read_db gr.odb
read_sdc final.sdc
source $dir/setRC.tcl
set_routing_layers -signal Metal2-Metal5 -clock Metal3-Metal5
set_global_routing_layer_adjustment Metal2-Metal5 0.1
set_dont_use {sg13g2_lgcp_1 sg13g2_sighold sg13g2_slgcp_1 sg13g2_dfrbp_2}
for {set r 1} {$r<=3} {incr r} {
    estimate_parasitics -global_routing
    global_route -start_incremental
    repair_design -max_wire_length 1180 -slew_margin 8 -cap_margin 15
    detailed_placement
    global_connect
    check_placement -verbose
    global_route -end_incremental -congestion_iterations 35 -guide_file guides -verbose
    estimate_parasitics -global_routing
    report_check_types -max_slew -max_capacitance -max_fanout -violators > electrical$r.rpt
    report_worst_slack -max
    report_worst_slack -min
    write_db eco$r.odb
    write_def eco$r.def
    write_verilog eco$r.v
    puts "REPAIR $r [file size electrical$r.rpt]"
    if {[file size electrical$r.rpt]==0} {break}
}
