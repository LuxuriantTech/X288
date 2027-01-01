# Reconnect a spread placement from the R2 control or R3 engine. All delays are ps.
set gt $::env(GT)
read_lef -tech $gt/techlib/gt2_fspdn_tech.lef
read_lef -library $gt/lef/gt2_6t_w31_lvt.lef
read_liberty $gt/lib/gt2_6t_w31_lvt_tt_0p7v25c.lib
read_def input.def
read_sdc input.sdc
report_units
source $gt/setRC_fspdn.tcl
set_routing_layers -signal M1-M10 -clock M3-M10
set_global_routing_layer_adjustment M1-M10 0.30
add_global_connection -net VDD -pin_pattern {^vdd$} -power
add_global_connection -net VSS -pin_pattern {^vss$} -ground
global_connect
# Keep the clock and its sinks in place while spreading combinational logic.
set frozen {}
foreach inst [[ord::get_db_block] getInsts] {
    if {[string match "*dff*" [[$inst getMaster] getName]] ||
        [string match "clk*" [$inst getName]]} {
        $inst setPlacementStatus FIRM
        lappend frozen $inst
    }
}
puts "ANCHORS [llength $frozen]"
global_placement -skip_initial_place -density 0.53 -pad_left 1 -pad_right 1
detailed_placement -use_diamond_legalizer
foreach inst $frozen { $inst setPlacementStatus PLACED }
check_placement -verbose
estimate_parasitics -placement
report_worst_slack -max
report_worst_slack -min
write_db spread.odb
global_route -congestion_iterations 20 -congestion_report_file congestion.rpt -guide_file guides -verbose
estimate_parasitics -global_routing -spef_file trial.spef
global_route -start_incremental
repair_timing -hold -hold_margin 17 -max_buffer_percent 22

global_connect
detailed_placement -incremental -use_diamond_legalizer
check_placement -verbose
global_route -end_incremental -congestion_iterations 20 -guide_file guides -verbose
estimate_parasitics -global_routing
write_db gr.odb
write_def global.def
write_verilog global.v
write_sdc global.sdc
report_design_area
report_clock_skew
report_worst_slack -max
report_worst_slack -min
report_tns -max
report_tns -min
report_checks -path_delay min_max -fields {slew cap net fanout input_pins} -digits 3 > timing.rpt
report_check_types -max_slew -max_capacitance -max_fanout -violators > electrical.rpt
report_checks -unconstrained -path_delay max > unconstrained.rpt
report_wire_length -global_route -summary
if {[info exists ::env(X288_STOP_GLOBAL)]} { exit }
detailed_route -output_drc route.drc -output_maze route.maze -droute_end_iter 10 -verbose 1
write_db routed.odb
write_def routed.def
write_verilog routed.v
puts "ROUTED [design_is_routed -verbose]"
report_wire_length -detailed_route -summary
