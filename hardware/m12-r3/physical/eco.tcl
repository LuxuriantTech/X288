set gt $::env(GT)
read_liberty $gt/lib/gt2_6t_w31_lvt_tt_0p7v25c.lib
read_db $::env(X288_INPUT)/routed.odb
read_sdc $::env(X288_INPUT)/global.sdc
source $gt/setRC_fspdn.tcl
set_routing_layers -signal M1-M10 -clock M3-M10
set_global_routing_layer_adjustment M1-M10 0.30
read_spef $::env(X288_INPUT)/detailed.spef
report_worst_slack -min -digits 3
report_checks -path_delay min -group_path_count 80 -format end -digits 3 > old.rpt
set frozen [[ord::get_db_block] getInsts]
foreach inst $frozen { $inst setPlacementStatus FIRM }
global_route -start_incremental
set pass $::env(X288_PASS)
if {$pass eq "hold"} {
    repair_timing -hold -hold_margin 5 -max_buffer_percent 22
} elseif {$pass eq "stress"} {
    set_timing_derate -early -cell_delay 0.95
    set_timing_derate -late -cell_delay 1.05
    repair_timing -hold -hold_margin 6 -max_buffer_percent 22
} elseif {$pass ne "control"} {
    error "unknown repair pass"
}
global_connect
if {$pass ne "control"} { detailed_placement -incremental -use_diamond_legalizer }
foreach inst $frozen { $inst setPlacementStatus PLACED }
# This experiment has equal-height rows. Keep lower left and align rails explicitly.
set changed 0
set dirty {}
foreach inst [[ord::get_db_block] getInsts] {
    lassign [$inst getLocation] x y
    set want [expr {(($y-3168)/288)%2 ? "MX" : "R0"}]
    if {[$inst getOrient] ne $want} {
        if {![string match "hold*" [$inst getName]]} {error "Unexpected row polarity at [$inst getName]"}
        $inst setOrient $want
        $inst setLocation $x $y
        foreach term [$inst getITerms] {
            set net [$term getNet]
            if {$net ne "NULL" && ![$net isSpecial]} {dict set dirty [$net getName] $net}
        }
        incr changed
    }
}
# Remove prior access stubs from the three affected rows before rerouting.
foreach inst [[ord::get_db_block] getInsts] {
    if {[lindex [$inst getLocation] 1] ni {58752 129312 199872}} {continue}
    foreach term [$inst getITerms] {
        set net [$term getNet]
        if {$net ne "NULL" && ![$net isSpecial]} {dict set dirty [$net getName] $net}
    }
}
puts "REALIGNED $changed, clearing [dict size $dirty] signal wires"
dict for {name net} $dirty {
    if {[$net getWire] ne "NULL"} {odb::dbWire_destroy [$net getWire]}
}
check_placement -verbose
report_worst_slack -min -digits 3
global_route -end_incremental -congestion_iterations 20 -guide_file guides -verbose
write_db gr.odb
write_verilog global.v
write_def global.def
write_sdc global.sdc
report_worst_slack -min
report_checks -path_delay min_max -fields {slew cap net fanout input_pins} -digits 3 > timing.rpt
detailed_route -output_drc route.drc -droute_end_iter 10 -verbose 1
write_db routed.odb
write_def routed.def
write_verilog routed.v
puts "ROUTED [design_is_routed -verbose]"
report_wire_length -detailed_route -summary
