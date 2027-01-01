set gt $::env(GT)
read_liberty $gt/lib/gt2_6t_w31_lvt_tt_0p7v25c.lib
read_db gr.odb
read_sdc global.sdc
source $gt/setRC_fspdn.tcl
estimate_parasitics -global_routing
check_setup -verbose
set i [all_inputs -no_clocks]
set r [all_registers]
set o [all_outputs]
report_worst_slack -max -digits 3
report_worst_slack -min -digits 3
foreach {name start end} [list reg_reg $r $r in_reg $i $r reg_out $r $o in_out $i $o] {
  puts "PAIR $name"
  report_checks -from $start -to $end -path_delay min_max -digits 3 -format summary
}
foreach dir {max min} {
  set xs [find_timing_paths -path_delay $dir -slack_max 0.0 -group_path_count 20000 -endpoint_path_count 1]
  puts "FAILING $dir [llength $xs]"
}

