# Registered 64-engine INT8 test vehicle. All delays are ps.
set gt $::env(GT)
read_lef -tech $gt/techlib/gt2_fspdn_tech.lef
read_lef -library $gt/lef/gt2_6t_w31_lvt.lef
read_liberty $gt/lib/gt2_6t_w31_lvt_tt_0p7v25c.lib
read_verilog mapped.v
link_design m12_chiplet
report_units
create_clock -name core_clk -period 3500 [get_ports clk]
set data_inputs [all_inputs -no_clocks]
set_clock_uncertainty -setup 45 [get_clocks core_clk]
set_clock_uncertainty -hold 15 [get_clocks core_clk]
set_input_delay -max 150 -clock core_clk $data_inputs
set_input_delay -min 40 -clock core_clk $data_inputs
set_input_transition 20 $data_inputs
set_output_delay -max 150 -clock core_clk [all_outputs]
set_output_delay -min -20 -clock core_clk [all_outputs]
set_load 0.002 [all_outputs]
check_setup -verbose
initialize_floorplan -utilization 28 -aspect_ratio 1 -core_space 1.5 -site gt2_6t
source $gt/make_tracks_fspdn.tcl
source $gt/setRC_fspdn.tcl
set_routing_layers -signal M1-M10 -clock M3-M10
set_global_routing_layer_adjustment M1-M10 0.30
add_global_connection -net VDD -pin_pattern {^vdd$} -power
add_global_connection -net VSS -pin_pattern {^vss$} -ground
global_connect
repair_tie_fanout gt2_6t_tiehigh_w31_lvt/Y
repair_tie_fanout gt2_6t_tielow_w31_lvt/Y
place_pins -hor_layers M6 -ver_layers M7 -min_distance 3 -min_distance_in_tracks
report_design_area
write_db start.odb
global_placement -density 0.50 -pad_left 1 -pad_right 1
estimate_parasitics -placement
repair_design -max_wire_length 50
detailed_placement
check_placement -verbose
write_db placed.odb
report_design_area
estimate_parasitics -placement
report_worst_slack -max
report_worst_slack -min
clock_tree_synthesis -buf_list {gt2_6t_buf_x4_w31_lvt gt2_6t_buf_x8_w31_lvt gt2_6t_buf_x12_w31_lvt} -root_buf gt2_6t_buf_x12_w31_lvt -sink_clustering_enable -sink_clustering_size 20 -sink_clustering_max_diameter 10 -repair_clock_nets
set_propagated_clock [all_clocks]
detailed_placement
estimate_parasitics -placement
buffer_ports -inputs
detailed_placement
estimate_parasitics -placement
repair_timing -hold -hold_margin 11 -max_buffer_percent 35
set_placement_padding -instances [get_cells hold*] -left 1 -right 1
global_connect
detailed_placement
check_placement -verbose
write_db cts.odb
write_sdc cts.sdc
# Write the legal, buffered clock-tree checkpoint for the anchored flow.
