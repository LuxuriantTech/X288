set dir $::env(I)
source libraries.tcl
bank_libs typ
read_db gr.odb
read_sdc final.sdc
source $dir/setRC.tcl
set_routing_layers -signal Metal2-Metal5 -clock Metal3-Metal5
detailed_route -output_drc route.drc -droute_end_iter 18 -verbose 1
write_db routed.odb
write_def routed.def
write_verilog routed.v
puts "ROUTED [design_is_routed -verbose]"
report_wire_length -detailed_route -summary

foreach rail {VDD VSS} {check_power_grid -net $rail -error_file route_$rail.rpt}
puts "ROUTER_MARKER_BYTES [file size route.drc]"
