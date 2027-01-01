set dir $::env(I)
set design $::env(DESIGN)
set full [expr {$design eq "octa"}]
set top [expr {$full ? "m12_dispatch" : "m12_sram"}]
read_lef -tech $dir/sg13g2_tech.lef
read_lef -library $dir/sg13g2_stdcell.lef
foreach f [lsort [glob $dir/*512x*.lef]] {read_lef -library $f}
foreach f [lsort [glob $dir/*typ_1p20V_25C.lib]] {read_liberty $f}
read_verilog mapped.v
link_design $top
source $dir/setRC.tcl
create_clock -name core_clk -period 40 [get_ports clk]
set_clock_uncertainty -setup .45 [get_clocks core_clk]
set_clock_uncertainty -hold .08 [get_clocks core_clk]
set_input_delay -min 0.4 -clock core_clk [all_inputs -no_clocks]
set_input_delay -max 2 -clock core_clk [all_inputs -no_clocks]
set_input_transition 0.10 [all_inputs -no_clocks]
set_output_delay -max 2 -clock core_clk [all_outputs]
set_output_delay -min -0.15 -clock core_clk [all_outputs]
set_load 0.025 [all_outputs]
if {$full} {
    set width 2920
    set height 2800
    set x0 191
    set dx 705
} else {
    set width 2040
    set height 1100
    set x0 78
    set dx 486
}
initialize_floorplan -die_area [list 0 0 $width $height] -core_area [list 25 25 [expr {$width-25}] [expr {$height-25}]] -site CoreSite
source $dir/make_tracks.tcl
set_routing_layers -signal Metal2-Metal5 -clock Metal3-Metal5
set_global_routing_layer_adjustment Metal2-Metal5 0.1
add_global_connection -net VDD -pin_pattern {^(VDD|VDD!|VDDARRAY!)$} -power
add_global_connection -net VSS -pin_pattern {^(VSS|VSS!)$} -ground
global_connect
set count 0
foreach inst [[ord::get_db_block] getInsts] {
    if {![[$inst getMaster] isBlock]} {continue}
    set name [$inst getName]
    if {![regexp {banks.*([0-7]).*u_(data|parity)$} $name unused b kind]} {error "Unknown macro $name"}
    set x [expr {$x0 + $dx*($b%4) + ($kind eq "data" ? 0 : 90)}]
    # The Metal2 signals on each reflected parity macro span y=165.32..165.58.
    # This includes the 394th 0.42 micron track at 165.48.
    set y [expr {$kind eq "data" ? 196 : 55.2}]
    if {[info exists ::env(R5_INITIAL)] && $kind eq "parity"} {set y 55}
    set orient MX
    if {$b>=4} {
        set orient R0
        set y [expr {$height-($kind eq "data" ? 388 : 166)}]
    }
    puts "MEMORY $name $x $y $orient"
    place_macro -macro_name $name -location [list $x $y] -orientation $orient -exact
    incr count
}
if {$count!=16} {error "Macro count"}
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
