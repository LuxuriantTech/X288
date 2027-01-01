set dir $::env(I)
set top m12_bank
read_lef -tech $dir/sg13g2_tech.lef
read_lef -library $dir/sg13g2_stdcell.lef
read_lef -library $dir/RM_IHPSG13_1P_512x32_c2_bm_bist.lef
source libraries.tcl
bank_libs typ
read_verilog mapped.v
link_design $top
source $dir/setRC.tcl
create_clock -name core_clk -period 10 [get_ports clk]
set_clock_uncertainty -setup .25 [get_clocks core_clk]
set_clock_uncertainty -hold .08 [get_clocks core_clk]
set_input_delay -min 0.4 -clock core_clk [all_inputs -no_clocks]
set_input_delay -max 1.5 -clock core_clk [all_inputs -no_clocks]
set_input_transition 0.10 [all_inputs -no_clocks]
set_output_delay -max 1.5 -clock core_clk [all_outputs]
set_output_delay -min -0.15 -clock core_clk [all_outputs]
set_load 0.025 [all_outputs]
set width 540
set height 355
initialize_floorplan -die_area [list 0 0 $width $height] -core_area [list 25 25 [expr {$width-25}] [expr {$height-25}]] -site CoreSite
source $dir/make_tracks.tcl
set_routing_layers -signal Metal2-Metal5 -clock Metal3-Metal5
set_global_routing_layer_adjustment Metal2-Metal5 0.1
add_global_connection -net VDD -pin_pattern {^(VDD|VDD!|VDDARRAY!)$} -power
add_global_connection -net VSS -pin_pattern {^(VSS|VSS!)$} -ground
global_connect
place_macro -macro_name u_sram -location {61.44 112.44} -orientation R0 -exact
cut_rows -halo_width_x 10 -halo_width_y 10
repair_tie_fanout sg13g2_tiehi/L_HI
repair_tie_fanout sg13g2_tielo/L_LO
global_connect
source power.tcl
write_def floor.def
write_db floor.odb
write_sdc constraints.sdc
foreach net {VDD VSS} {check_power_grid -net $net -floorplanning -error_file floor_$net.rpt}
puts "GRID_COMPLETE"
