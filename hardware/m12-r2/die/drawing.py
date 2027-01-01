"""Monochrome SVG generator using only the standard library."""
from html import escape

COLORS={'HBM':'#111','controller':'#aaa','host':'#555','link':'#333','adapter':'#aaa',
        'PDN':'#444','NoC_PDN':'#aaa','routing':'#f1f1f1','clock':'#ccc','uncore':'#ddd','DFT':'#ccc',
        'tensor':'#ccc','control':'#eee','vector':'#ddd','accum':'#272727','feed':'#888',
        'margin':'#fff','RF':'#555','L2':'#666','shared':'#aaa','Icache':'#aaa','tags':'#ccc',
        'panel':'#aaa','L1':'#ccc'}


def svg(layouts,blocks,package,result):
    buf=['<svg xmlns="http://www.w3.org/2000/svg" width="1720" height="1230" viewBox="0 0 1720 1230">',
         '<title>M12 R2 die and package reservations</title>',
         '<rect width="1720" height="1230" fill="#fff"/><g font-family="Arial, Helvetica, sans-serif">']
    def text(x,y,s,size=18,center=False,bold=False,white=False):
        buf.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" fill="{"white" if white else "#111"}" text-anchor="{"middle" if center else "start"}" font-weight="{700 if bold else 400}">{escape(s)}</text>')
    def rect(x,y,w,h,fill='#fff',line=1):
        buf.append(f'<rect x="{x:.4f}" y="{y:.4f}" width="{w:.4f}" height="{h:.4f}" fill="{fill}" stroke="#111" stroke-width="{line}"/>')
    def panel(x,y,s,w,h,rows,tile=False):
        rect(x,y,w*s,h*s,'#fff',2)
        if not tile:
            rect(x+.3*s,y+.3*s,21.4*s,19.4*s,'#f8f8f8')
        for r in rows:
            a,b,u,v=x+s*r.x,y+s*(h-r.h-r.y),r.w*s,r.h*s
            rect(a,b,u,v,COLORS[r.kind],.5)
            name,size='',14
            if tile:
                labels={'RF':'RF','M0':'Pipe 0   /   1,024 MACs','M1':'Pipe 1   /   1,024 MACs',
                        'CTL':'Core control','VEC':'128 vector lanes','shared':'Shared','L2':'L2','FREE':'Margin'}
                name=labels.get(r.name,'')
                size=16
            elif r.kind=='HBM':
                name,size='H0'+r.name[1],19
            elif r.kind in ('controller','host','uncore','link','adapter','clock','DFT','PDN'):
                name=r.name
                if r.name=='MC2' or r.kind=='PDN':
                    size=11
            elif r.name.endswith('_M0'):
                name,size=r.name[:3],12
            if name:
                text(a+u/2,b+v/2+.34*size,name,size,True,True,r.kind in ('RF','HBM','L2','host','link','PDN'))
    text(55,56,'X288     /     M12    R2',22,bold=True)
    text(55,116,'22 × 20 mm compute die',48,bold=True)
    text(1170,56,'GEOMETRY STUDY     /     PROVISIONAL',21,bold=True)
    text(55,159,'Q0    /    Mask A, 0°     •     North up     •     64 cores in eight clusters     •     Host disabled',21)
    panel(55,190,43,22,20,layouts[0])
    text(55,1090,'H00 and H01 share 22 mm of edge. Their gap is 2.0 mm, with 0.30 mm extra at each corner.',19)
    text(55,1124,'The gray cross reserves network and power space. Narrow gray lanes reserve local routing.',19)
    text(55,1158,'PG0 and PG1 are power reserves. The perimeter includes 0.30 mm of seal exclusion.',19)
    text(1056,158,'01    /    Tile with L2 slice',25,bold=True)
    panel(1056,190,214,1.83,1.58,blocks,True)
    p=result['base_core']
    for i,line in enumerate(['1.83 × 1.58 mm','190 SRAM banks','4 × 1 KiB partials','',f"{p['storage_mm2']:.3f} mm² SRAM",
                             f"{p['cell_demand_mm2']/p['util']:.3f} mm² logic",
                             f"{p['residual_mm2']:.3f} mm² margin",'','65% cell utilization','3 µm² per state bit']):
        text(1471,211+33*i,line,19,bold=i==0)
    text(1056,564,'Black bands hold two alternating accumulator sets per pipe.',18)
    text(1056,626,'02    /    Package, top view',25,bold=True)
    ox,oy,sc=1294,902,5.05
    for r in package:
        kind=r['kind']
        rect(ox+r['x_min']*sc,oy-r['y_max']*sc,r['width']*sc,r['depth']*sc,
             {'memory':'#333','logic':'#ccc','interposer':'#f6f6f6','substrate':'#fff'}[kind],1.2)
        if kind in ('logic','memory'):
            x,y=ox+r['x']*sc,oy-r['y']*sc
            text(x,y+5 if kind=='memory' else y-9,r['ref'],15 if kind=='memory' else 20,True,True,kind=='memory')
            if kind=='logic':
                text(x,y+12,f"{r['mask']}   {r['rotation_deg']}°",15,True)
                if r['ref']=='Q2':
                    text(x,y+34,'PCIe on',14,True,True)
    for i,line in enumerate(['Substrate','100 × 100','','Interposer','74 × 70','','Stacks','12 × 12','','Units in mm']):
        text(1564,719+i*38,line,17,bold=i in (0,3,6))
    text(1056,1194,'Separate A and B masks rotate 180° for Q3 and Q2 respectively.',18)
    return '\n'.join(buf+['</g></svg>',''])
