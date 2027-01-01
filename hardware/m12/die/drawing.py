"""Monochrome SVG floorplan generator."""
from html import escape

COLORS = {'HBM':'#111','controller':'#999','link':'#333','adapter':'#999',
          'host':'#555','uncore':'#ddd','RF':'#505050','shared':'#888',
          'L2':'#666','tags':'#b0b0b0','Icache':'#bbb','L1':'#ccc','panel':'#aaa',
          'tensor':'#c3c3c3','vector':'#ddd','control':'#eee','margin':'white',
          'routing':'#f2f2f2','NoC_PDN':'#aaa'}


def svg(layouts,blocks,result):
    buf = ['<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1140" viewBox="0 0 1600 1140">',
           '<title>X288 M12 / Die area and package orientation</title>',
           '<rect width="1600" height="1140" fill="white"/>',
           '<g font-family="Arial, Helvetica, sans-serif" fill="#111">']
    def label(x,y,s,size=18,middle=False,white=False,bold=False):
        buf.append(f'<text x="{x:.3f}" y="{y:.3f}" font-size="{size}" text-anchor="{"middle" if middle else "start"}" fill="{"white" if white else "#111"}" font-weight="{700 if bold else 400}">{escape(s)}</text>')
    def box(x,y,w,h,fill='white',sw=1):
        buf.append(f'<rect x="{x:.4f}" y="{y:.4f}" width="{w:.4f}" height="{h:.4f}" fill="{fill}" stroke="#111" stroke-width="{sw}"/>')
    def panel(x,y,s,rects,extent,mode,q=0):
        box(x,y,extent*s,extent*s,'white',2)
        if mode!='tile':
            box(x+.3*s,y+.3*s,19.4*s,19.4*s,'#f9f9f9',.7)
        for r in rects:
            a,b=x+s*r.x,y+s*(extent-r.h-r.y)
            u,v=r.w*s,r.h*s
            port=r.kind in ('HBM','link','host')
            if mode=='mini' and not port:
                continue
            box(a,b,u,v,COLORS[r.kind],.5 if mode!='mini' else .7)
            name,fs='',0
            if mode=='mini':
                name=(f'H{3*q+int(r.name[1]):02d}' if r.kind=='HBM' else
                      'P' if r.kind=='host' and q==2 else 'x' if r.kind=='host' else 'D')
                fs=8 if r.kind=='HBM' and r.w<r.h else 11
            if mode=='die':
                if r.kind=='HBM':
                    name,fs='H0'+r.name[1],19
                elif r.kind in ('controller','adapter','uncore','link','host'):
                    name,fs=r.name,11 if r.name=='MC2' else 15
                elif r.name.endswith('_M0'):
                    name,fs=r.name[:3],12
            if mode=='tile' and r.kind not in ('tags','Icache','L1','panel'):
                name={'RF':'RF','M0':'1,024 MAC slots','M1':'1,024 MAC slots',
                      'VEC':'128 vector lanes','CTL':'Core control','FREE':'Margin',
                      'shared':'Shared','L2':'L2'}[r.name]
                fs=14 if r.kind=='margin' else 16
            if name:
                label(a+u/2,b+v/2+.34*fs,name,fs,True,port or r.kind in ('RF','L2'),True)
    label(52,54,'X288   /   M12     +     DIE STUDY',20,bold=True)
    label(52,109,'Four 20 × 20 mm compute dies',43,bold=True)
    label(1128,54,'PROVISIONAL     /     GEOMETRY ONLY',20,bold=True)
    label(54,151,'Q0    /    Mask A, 0°     •     North up     •     Each row contains eight cores in one cluster.',20)
    panel(54,178,42,layouts[0],20,'die')
    label(55,1055,'Dark blocks mark HBM, die links and host I/O. Gray strips reserve routing and power.',19)
    label(55,1086,'MC and CX/CY reserve controller and adapter space. The outside ring is 0.30 mm.',19)
    label(948,150,'01    /    Core and adjacent L2 slice',23,bold=True)
    panel(948,178,210,blocks,1.58,'tile')
    p=result['base_core']
    for i,line in enumerate(['1.58 mm square', '2.4964 mm² per tile','',f"{p['storage_mm2']:.3f} mm² storage",
                             f"{p['cell_demand_mm2']/p['util']:.3f} mm² logic",
                             f"{p['residual_mm2']:.3f} mm² margin",'',
                             '65% cell utilization','190 SRAM banks','8 check bits per 64']):
        label(1310,205+30*i,line,19,bold=i==0)
    label(948,546,'The four narrow bands cover tags, instructions, L1 and panel data.',18)
    label(948,606,'02    /    Package orientation',23,bold=True)
    for q in range(4):
        x,y=948+213*(q%2),627+213*(q//2)
        panel(x,y,9.7,layouts[q],20,'mini',q)
        label(x+97,y+90,f'Q{q}',24,True,bold=True)
        label(x+97,y+119,'ABBA'[q]+('   180°' if q>=2 else '   0°'),18,True)
    for i,line in enumerate(['A, B    Die masks','D         Die link','P         Host on','x         Host off','','2 mm gap','between dies.','','HBM sites lie','outside these','four outlines.']):
        label(1384,659+i*32,line,17,bold=i==0)
    label(948,1086,'Only Q2 exposes PCIe. No manufactured die is reflected.',18)
    return '\n'.join(buf+['</g></svg>',''])
