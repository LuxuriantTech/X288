# Follow-up with the same period and routing budget as hold.tcl.
# Redistribute the hold buffers with the rest of the design.
set gt $::env(GT)
read_liberty $gt/lib/gt2_6t_w31_lvt_tt_0p7v25c.lib
read_db held.odb
read_sdc relaxed.sdc
source $gt/setRC_fspdn.tcl
set_routing_layers -signal M1-M10 -clock M3-M10
set_global_routing_layer_adjustment M1-M10 0.30
global_placement -incremental -density 0.51
detailed_placement
check_placement -verbose
global_route -congestion_iterations 20 -congestion_report_file congestion.rpt -guide_file guides -verbose
estimate_parasitics -global_routing
write_db gr.odb
write_sdc global.sdc
write_def global.def
write_verilog global.v
report_design_area
report_clock_skew
report_worst_slack -max
report_worst_slack -min
report_tns -max
report_tns -min
report_checks -path_delay min_max -fields {slew cap net fanout input_pins} -digits 3 > timing.rpt
report_check_types -max_slew -max_capacitance -max_fanout -violators > electrical.rpt
