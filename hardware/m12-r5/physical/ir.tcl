# Static voltage drop sensitivity. Assumed macro powers, vectorless logic.
set dir $::env(I)
foreach f [lsort [glob $dir/*typ_1p20V_25C.lib]] {read_liberty $f}
set routed [expr {[info exists ::env(R5_EXTRACTED)] && $::env(R5_EXTRACTED) eq "1"}]
if {$routed} {
    read_db routed.odb
} else {
    read_db gr.odb
}
read_sdc final.sdc
if {$routed} {read_spef routed.spef}
# Convert tech LEF Ohms per square into kOhm per micron at nominal width.
set tech [ord::get_db_tech]
foreach {layer r} {Metal1 0.135 Metal2 0.103 Metal3 0.103 Metal4 0.103 Metal5 0.103 TopMetal1 0.021 TopMetal2 0.0145} {
    set width [[$tech findLayer $layer] getWidth]
    set_layer_rc -layer $layer -resistance [expr {$r/$width}]
    puts "SHEET $layer [[$tech findLayer $layer] getResistance] WIDTH_NM $width"
}
foreach {via r} {Via1 20 Via2 20 Via3 20 Via4 20 TopVia1 4 TopVia2 2.2} {
    set_layer_rc -via $via -resistance [expr {$r/1000.0}]
}
set_pdnsim_net_voltage -net VDD -voltage 1.20
set_pdnsim_net_voltage -net VSS -voltage 0.0
foreach rail {VDD VSS} {check_power_grid -net $rail -error_file connectivity_$rail.rpt}
set_pdnsim_source_settings -bump_dx 260 -bump_dy 260 -bump_size 80 -bump_interval 2
set_power_activity -global -activity 0.10 -duty 0.5
set scale $::env(LOAD_SCALE)
set count 0
foreach inst [[ord::get_db_block] getInsts] {
    if {![[$inst getMaster] isBlock]} {continue}
    set name [$inst getName]
    set p [expr {$scale*([string match "*u_data" $name]? 0.005:0.002)}]
    set_pdnsim_inst_power -inst $name -power $p
    puts "ASSUMED_MACRO_W $name $p"
    incr count
}
if {$count!=16} {error "missing macro loads"}
foreach rail {VDD VSS} {
    analyze_power_grid -net $rail -source_type BUMPS -voltage_file ${rail}_$scale.csv -error_file ${rail}_$scale.rpt
}
