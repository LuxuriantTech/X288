# Read the corrected 3.5 ns trial. Reuse its saved guides.
set gt $::env(GT)
read_liberty $gt/lib/gt2_6t_w31_lvt_tt_0p7v25c.lib
read_db gr.odb
read_sdc global.sdc
source $gt/setRC_fspdn.tcl
set_routing_layers -signal M1-M10 -clock M3-M10
estimate_parasitics -global_routing
report_worst_slack -max
report_worst_slack -min
report_tns -max
report_tns -min
detailed_route -output_drc route.drc -output_maze route.maze -droute_end_iter 15 -verbose 1
write_db routed.odb
write_def routed.def
write_verilog routed.v
puts "ROUTED [design_is_routed -verbose]"
report_wire_length -detailed_route -summary

