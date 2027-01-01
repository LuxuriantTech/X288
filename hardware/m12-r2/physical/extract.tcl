# Read the detailed routes on the full 21-metal view used by the RCX rule deck.
set gt $::env(GT)
read_lef -tech $gt/techlib/gt2_tech.lef
read_lef -library $gt/lef/gt2_6t_w31_lvt.lef
read_liberty $gt/lib/gt2_6t_w31_lvt_tt_0p7v25c.lib
# The signal router used a 15-metal view. The extraction view expects its clock
# routing rule on six additional, unused backside layers. Extend metadata only.
set in [open routed.def r]
set raw [read $in]
close $in
if {[regexp {(ROUTED|NEW) (BM[1-4]|BRDL|BPR) } $raw]} {error "unexpected backside wire"}
set compat {    - CTS_NDR_0
      + LAYER BRDL WIDTH 3200 SPACING 3200
      + LAYER BM4 WIDTH 720 SPACING 720
      + LAYER BM3 WIDTH 720 SPACING 720
      + LAYER BM2 WIDTH 112 SPACING 112
      + LAYER BM1 WIDTH 112 SPACING 112
      + LAYER BPR WIDTH 64 SPACING 224}
if {[regsub -all -line {^    - CTS_NDR_0$} $raw $compat text]!=1} {error "unrecognized NDR"}
set out [open rcview.def w]
puts -nonewline $out $text
close $out
unset raw text
read_def rcview.def
read_sdc global.sdc
check_setup -verbose
define_process_corner -ext_model_index 0 nominal
extract_parasitics -ext_model_file $gt/rcx_patterns.rules -coupling_threshold 0.1
write_spef detailed.spef
read_spef detailed.spef
report_parasitic_annotation -report_unannotated
report_worst_slack -max -digits 3
report_worst_slack -min -digits 3
report_tns -max
report_tns -min
report_checks -path_delay min_max -fields {slew cap net fanout input_pins} -digits 3 > extracted.rpt
report_check_types -max_slew -max_capacitance -max_fanout -violators > extracted_electrical.rpt
foreach dir {max min} {
  set xs [find_timing_paths -path_delay $dir -slack_max 0.0 -group_path_count 20000 -endpoint_path_count 1]
  puts "FAILING $dir [llength $xs]"
}

