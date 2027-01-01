# Controlled follow-up to the failed 1 ns trial. Reload its placed clock tree.
set gt $::env(GT)
read_liberty $gt/lib/gt2_6t_w31_lvt_tt_0p7v25c.lib
read_db cts.odb
set f [open cts.sdc r]
set original [read $f]
close $f
if {[regsub {create_clock -name core_clk -period 1000\.0000 } $original {create_clock -name core_clk -period 3500.0000 } adjusted] != 1} {error "clock mismatch"}
set out [open relaxed.sdc w]
puts -nonewline $out $adjusted
close $out
read_sdc relaxed.sdc
source $gt/setRC_fspdn.tcl
set_routing_layers -signal M1-M10 -clock M3-M10
set_global_routing_layer_adjustment M1-M10 0.30
buffer_ports -inputs
detailed_placement
estimate_parasitics -placement
report_worst_slack -max
report_worst_slack -min
repair_timing -hold -hold_margin 10 -max_buffer_percent 30
global_connect
detailed_placement
check_placement -verbose
write_db held.odb
global_route -congestion_iterations 35 -congestion_report_file congestion.rpt -guide_file guides -verbose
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

