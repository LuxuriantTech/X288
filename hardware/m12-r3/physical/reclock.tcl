# Static sensitivity only. Reuse an extracted design, change period alone.
set gt $::env(GT)
set period $::env(X288_PERIOD_PS)
if {![string is integer -strict $period] || $period < 100 || $period > 10000} {error "period in ps"}
read_lef -tech $gt/techlib/gt2_tech.lef
read_lef -library $gt/lef/gt2_6t_w31_lvt.lef
read_liberty $gt/lib/gt2_6t_w31_lvt_tt_0p7v25c.lib
read_def rcview.def
set src [open global.sdc r]
set raw [read $src]
close $src
if {[regsub -all {create_clock -name core_clk -period [0-9.]+ } $raw "create_clock -name core_clk -period $period " test]!=1} {
    error "clock definition not unique"
}
set file [open test-$period.sdc w]
puts -nonewline $file $test
close $file
read_sdc test-$period.sdc
read_spef detailed.spef
report_parasitic_annotation
puts "PERIOD_PS $period"
report_worst_slack -max -digits 3
report_worst_slack -min -digits 3
foreach dir {max min} {
    set xs [find_timing_paths -path_delay $dir -slack_max 0.0 -group_path_count 20000 -endpoint_path_count 1]
    puts "FAILING $dir [llength $xs]"
}
