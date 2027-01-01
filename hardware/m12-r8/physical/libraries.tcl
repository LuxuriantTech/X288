proc bank_libs {corner} {
    set dir $::env(I)
    switch $corner {
        typ  {set logic typ_1p20V_25C;   set ram $logic}
        slow {set logic slow_1p08V_125C; set ram $logic}
        fast {set logic fast_1p32V_m40C; set ram fast_1p32V_m55C}
        default {error "Unknown library case"}
    }
    read_liberty $dir/RM_IHPSG13_1P_512x32_c2_bm_bist_${ram}.lib
    read_liberty $dir/sg13g2_stdcell_${logic}.lib
}
