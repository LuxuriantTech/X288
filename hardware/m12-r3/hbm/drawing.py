"""Monochrome comparison of H2 margins and H1 remapping."""
def figure(study):
    d = study["variants"]
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1180" height="628" viewBox="0 0 1180 628" role="img" aria-labelledby="title description">',
           '<title id="title">HBM clearance and column assignments</title>',
           '<desc id="description">Moving H2 by 150 micrometres balances its two ends. Moving H1 by 50 micrometres requires one new pin column step.</desc>',
           '<rect width="1180" height="628" fill="white"/>',
           '<g fill="#151515" font-family="Arial, Helvetica, sans-serif">']
    def label(x,y,t,size=17,weight=400,anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}">{t}</text>')
    def line(x,y,x2,y2,tone="#aaa"):
        svg.append(f'<path d="M{x} {y} L{x2} {y2}" stroke="{tone}"/>')
    def rect(x,y,w,h,tone):
        svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{tone}"/>')
    label(38,48,"HBM frontage and interposer assignments",30,700)
    label(38,81,"Q0 local dimensions in µm. The other three dies use the corresponding reflected positions.",18)
    line(38,106,1142,106,"#151515")
    label(38,145,"H2 clearance after the 200 µm reserve at each end",21,700)
    label(38,174,"Each bar shows the remaining space to BOOT and HOST, with the 9 mm active width omitted.")
    for x,txt in ((324,"BOOT"),(786,"HOST")):
        label(x,209,txt,15,700,"middle")
    for idx,(key,txt) in enumerate((("r2","R2 fixed"),("recentered","H2 moved"))):
        s = d[key]["margin_after_end_reserve_um"]
        y = 235+idx*46
        label(38,y+6,txt,18,700)
        for x,v,sign in ((462,s["H2_boot"],-1),(648,s["H2_host"],1)):
            rect(x-300 if sign<0 else x,y-9,300,18,"#eee")
            rect(x-v if sign<0 else x,y-9,v,18,"#262626")
            label(486 if sign<0 else 624,y+6,str(v),17,700,"middle")
        label(555,y+6,"H2",16,700,"middle")
        label(975,y+6,f'{d[key]["H2_residual_um"]} µm wider',18,700)
    line(38,324,1142,324,"#151515")
    label(38,360,"H1 assignment and common width headroom",21,700)
    for x,t in ((38,"Variant"),(309,"H1 shift"),(460,"Logic columns"),(657,"Stack rim"),(814,"Corridor gap"),(1014,"Headroom")):
        label(x,398,t,16,700)
    for i,(k,t) in enumerate((("r2","R2 fixed"),("side_only","H2 only"),("minimum_common","Minimum motion"),("recentered","Full recenter"))):
        y = 432+35*i
        p = d[k]
        s = p["stacks"][1]
        a = s["logic_first"]
        if i==2:
            rect(30,y-24,1112,33,"#ececec")
        for x,v in ((38,t),(309,p["q0_shift_um"][1]),(460,f"{a}–{a+159}"),(657,s["memory_rim_um"]),
                    (814,int(p["minimum_corridor_gap_um"])),(1014,p["common_residual_um"])):
            label(x,y,v,17,700 if i==2 else 400)
    line(38,560,1142,560)
    label(38,590,"H1 memory columns stay at 38–197. All four variants retain a longest planar path of 8,283 µm.",17)
    label(38,613,"Trial geometry with freely assignable sites. No supplier pinout or electrical qualification.",15)
    return "\n".join(svg+["</g></svg>"])+"\n"
