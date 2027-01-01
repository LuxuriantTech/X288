set dir $::env(I)
foreach f [lsort [glob $dir/*typ_1p20V_25C.lib]] {read_liberty $f}
read_db floor.odb
read_sdc constraints.sdc
source $dir/setRC.tcl
set_routing_layers -signal Metal2-Metal5 -clock Metal3-Metal5
set_global_routing_layer_adjustment Metal2-Metal5 0.1
set_dont_use {sg13g2_lgcp_1 sg13g2_sighold sg13g2_slgcp_1 sg13g2_dfrbp_2}
place_pins -hor_layers Metal3 -ver_layers Metal2 -min_distance 2 -min_distance_in_tracks
global_placement -density 0.46 -pad_left 1 -pad_right 1 -overflow 0.15
estimate_parasitics -placement
if {[info exists ::env(R5_INITIAL)]} {
    repair_design -max_wire_length 770
} else {
    repair_design -max_wire_length 1180 -slew_margin 5 -cap_margin 5
}
detailed_placement
check_placement -verbose
write_db placed.odb
write_def placed.def
write_verilog placed.v
clock_tree_synthesis -buf_list {sg13g2_buf_4 sg13g2_buf_8 sg13g2_buf_16} -root_buf sg13g2_buf_16 -sink_clustering_enable
set_propagated_clock [all_clocks]
detailed_placement
estimate_parasitics -placement
if {![info exists ::env(R5_INITIAL)]} {
    repair_design -max_wire_length 1180 -slew_margin 5 -cap_margin 5
    detailed_placement
    estimate_parasitics -placement
}
repair_timing -setup -setup_margin 0.45 -max_passes 5
repair_timing -hold -hold_margin 0.10 -max_buffer_percent 35
detailed_placement
global_connect
check_placement -verbose
check_power_grid -net VDD -error_file placed_VDD.rpt
check_power_grid -net VSS -error_file placed_VSS.rpt
write_db cts.odb
write_sdc final.sdc
write_def cts.def
write_verilog cts.v
report_cts
report_worst_slack -max
report_worst_slack -min
global_route -congestion_iterations 35 -guide_file guides -verbose
estimate_parasitics -global_routing
write_db gr.odb
write_def gr.def
write_verilog global.v
report_worst_slack -max
report_worst_slack -min
report_checks -path_delay min_max -fields {slew cap net fanout input_pins} -digits 4 > gr.rpt
report_check_types -max_slew -max_capacitance -max_fanout -violators > electrical.rpt
puts "GLOBAL_COMPLETE"
