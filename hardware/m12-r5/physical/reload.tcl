set dir $::env(I)
read_lef -tech $dir/sg13g2_tech.lef
read_lef -library $dir/sg13g2_stdcell.lef
foreach f [lsort [glob $dir/*512x*.lef]] {read_lef -library $f}
read_def routed.def
write_db routed.odb
