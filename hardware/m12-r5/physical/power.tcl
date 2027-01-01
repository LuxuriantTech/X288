# R5 memory rails. Common nominal VDD for array and support logic.
set_voltage_domain -name CORE -power VDD -ground VSS
define_pdn_grid -name core -voltage_domains CORE -pins {TopMetal1 TopMetal2}
add_pdn_ring -grid core -layers {TopMetal1 TopMetal2} -widths 5 -spacings 2 -core_offsets 4.5
add_pdn_stripe -grid core -layer Metal1 -width 0.44 -pitch 7.56 -offset 0 -followpins -extend_to_core_ring
foreach layer {TopMetal1 TopMetal2} {
    add_pdn_stripe -grid core -layer $layer -width 2.2 -pitch 75.6 -offset 13.6 -extend_to_core_ring
}
add_pdn_connect -grid core -layers {Metal1 TopMetal1}
add_pdn_connect -grid core -layers {TopMetal1 TopMetal2}
define_pdn_grid -name memory -macro -default -voltage_domains CORE -grid_over_boundary
add_pdn_stripe -grid memory -layer Metal5 -width 1.6 -pitch 21.84 -offset 5.04
add_pdn_connect -grid memory -layers {Metal4 Metal5}
add_pdn_connect -grid memory -layers {Metal5 TopMetal1}
pdngen -failed_via_report failed_vias.rpt
