set dir $::env(I)
foreach f [lsort [glob $dir/*typ_1p20V_25C.lib]] {read_liberty $f}
read_db gr.odb
read_sdc final.sdc
set_routing_layers -signal Metal2-Metal5 -clock Metal3-Metal5
pin_access -verbose 1
puts "PIN_CHECK_COMPLETE"
