set p $::env(IHP)
read_lef $p/sg13g2_tech.lef
read_lef $p/sg13g2_stdcell.lef
read_liberty cells.lib
read_verilog mapped.v
link_design m12_core
initialize_floorplan -die_area {0 0 453.12 453.6} -core_area {10.56 15.12 442.56 438.48} -site CoreSite
source $p/make_tracks.tcl
place_pins -hor_layers Metal3 -ver_layers Metal4
global_placement -density 0.60
detailed_placement
check_placement -verbose
report_design_area
write_abstract_lef -bloat_occupied_layers core.lef
write_def core.def
