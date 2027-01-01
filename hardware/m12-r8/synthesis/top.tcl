# Link the entire mapped shell with a placed, unrouted m12_core abstract.
set p $::env(IHP)
set ram RM_IHPSG13_1P_512x32_c2_bm_bist
read_lef $p/sg13g2_tech.lef
read_lef $p/sg13g2_stdcell.lef
read_lef $p/$ram.lef
read_lef core.lef
read_liberty cells.lib
read_liberty $p/${ram}_typ_1p20V_25C.lib
read_verilog shell.v
link_design m12_transformer
set block [ord::get_db_block]
initialize_floorplan -die_area {0 0 9100.8 8096.76} -core_area {57.6 56.7 9043.2 8040.06} -site CoreSite
source $p/make_tracks.tcl
set cores 0
set banks 0
foreach inst [$block getInsts] {
    if {! [[$inst getMaster] isBlock]} {continue}
    set name [$inst getName]
    set indices [regexp -all -inline {[0-9]+} $name]
    set master [[$inst getMaster] getName]
    if {$master eq "m12_core"} {
        lassign [lrange $indices end-1 end] island lane
        set col [expr {$island % 2 == 0 ? $lane : 17 - $lane}]
        set dx 23.04
        set dy 22.68
        incr cores
    } elseif {$master eq $ram} {
        set island [lindex $indices end]
        set col [expr {8 + $island % 2}]
        set dx 41.28
        set dy 154.98
        incr banks
    } else {error "Unexpected macro $name"}
    set row [expr {$island / 2}]
    set x [expr {57.6 + 499.2*$col + $dx}]
    set y [expr {56.7 + 498.96*$row + $dy}]
    place_macro -macro_name $name -location [list $x $y] -orientation R0 -exact
}
if {$cores != 256 || $banks != 32} {error "Incorrect macro count"}
puts "Placed $cores core tiles and $banks SRAMs"
cut_rows -halo_width_x 7.68 -halo_width_y 7.56
place_pins -hor_layers Metal3 -ver_layers Metal4
global_placement -density 0.35 -bin_grid_count 128
write_db global.odb
