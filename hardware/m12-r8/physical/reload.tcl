set dir $::env(I)
read_lef -tech $dir/sg13g2_tech.lef
read_lef -library $dir/sg13g2_stdcell.lef
read_lef -library $dir/RM_IHPSG13_1P_512x32_c2_bm_bist.lef
read_def routed.def
write_db routed.odb
check_antennas -report_file antenna.rpt
report_design_area
