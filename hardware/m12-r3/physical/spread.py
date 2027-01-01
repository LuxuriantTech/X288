"""Re-seat x1 hold buffers on legal GT2N sites without moving logic or clocks.

Input is an unrouted, fully placed DEF. Every screen uses 0.5 nm database
units. A row is 288 DBU high, one site is 84 DBU wide. Placement budgets
operate on occupied sites in 3.024 x 3.168 um bins, including double rows.
"""
from pathlib import Path
import collections, json, re, sys, statistics

S,H=84,288
DX,DY=72,22
P=Path(__file__).parent
PAT=re.compile(r"^    - (\S+) (\S+)(?: \+ SOURCE \w+)? \+ PLACED \( (\d+) (\d+) \) (\w+) ;$")


def place(src, dst, limit=52, guard=2):
    sizes=json.loads((P/"cells.json").read_bytes())
    lines=src.read_text(encoding="ascii").splitlines(True)
    rows=[]
    cells=[]
    pending=[]
    for i,line in enumerate(lines):
        if line.startswith("ROW "):
            z=line.split()
            rows.append((int(z[3]),int(z[4]),int(z[7]),z[5]))
        if line.startswith("COMPONENTS "):
            components=int(line.split()[1])
            break
    rows.sort(key=lambda t:t[1])
    x0,y0,nx,_=rows[0]
    ny=len(rows)
    assert all(t[:3]==(x0,y0+h*H,nx) for h,t in enumerate(rows))
    occ=[0]*ny
    fill=collections.Counter()
    count=0
    for i in range(i+1,i+components+1):
        m=PAT.match(lines[i])
        if not m:raise ValueError(lines[i][:100])
        name,kind,x,y,orientation=m.groups()
        w,h=sizes[kind]
        a,r=divmod(int(x)-x0,S)
        b,k=divmod(int(y)-y0,H)
        assert not r and not k and rows[b][3]==orientation
        if name.startswith("hold") and kind=="gt2_6t_buf_x1_w31_lvt":
            assert (w,h)==(3*S,H)
            pending.append((a,b,i))
        else:
            assert w%S==h%H==0
            width=w//S
            mask=((1<<width)-1)<<a
            for j in range(b,b+h//H):
                assert not occ[j]&mask
                occ[j]|=mask
                for bx in range(a//DX,(a+width-1)//DX+1):
                    fill[bx,j//DY]+=min((bx+1)*DX,a+width)-max(bx*DX,a)
        count+=1
    assert count==components and pending
    full=(1<<nx)-1
    def open_sites(b):
        free=full^occ[b]
        ok=free
        for offset in range(1,3+2*guard):
            ok&=free>>offset
        return ok<<guard
    candidates=list(map(open_sites,range(ny)))
    # Place complete buffers within one bin to make the capacity exact.
    for a in range(DX,nx,DX):
        full&=~(3<<(a-2))
    candidates=[v&full for v in candidates]
    def budget(bx,by):
        return min(DX,nx-DX*bx)*min(DY,ny-DY*by)*limit//100
    def disable(bx,by):
        keep=~(((1<<DX)-1)<<(DX*bx))
        for j in range(by*DY,min(ny,(by+1)*DY)):
            candidates[j]&=keep
    for (bx,by),v in fill.items():
        if v+3>budget(bx,by):disable(bx,by)
    # Start on the most crowded strips. All ties are deterministic.
    demand=collections.Counter((a//DX,b//DY) for a,b,i in pending)
    pending.sort(key=lambda t:(-demand[t[0]//DX,t[1]//DY],t[1],t[0],t[2]))
    distances=[]
    for a,b,i in pending:
        best=None
        for dy in range(max(ny-b,b+1)):
            if best and dy*H>best[0]:break
            for j in ([b] if not dy else [b-dy,b+dy]):
                if not 0<=j<ny:continue
                q=candidates[j]
                if not q:continue
                upper=q>>a
                left=(q&((1<<(a+1))-1)).bit_length()-1
                right=a+(upper&-upper).bit_length()-1 if upper else -1
                for k in (left,right):
                    if k<0:continue
                    score=(dy*H+abs(k-a)*S,dy,k,j)
                    if best is None or score<best:best=score
        if not best:raise ValueError("ran out of permitted hold slots")
        cost,_,k,j=best
        distances.append(cost/2000)
        candidates[j]&=~(((1<<(5+guard*2))-1)<<(max(0,k-2-guard)))
        mask=7<<k
        assert not occ[j]&mask
        occ[j]|=mask
        bx,by=k//DX,j//DY
        fill[bx,by]+=3
        assert fill[bx,by]<=budget(bx,by)
        if fill[bx,by]+3>budget(bx,by):disable(bx,by)
        lines[i]=lines[i].split("+ PLACED")[0]+f"+ PLACED ( {x0+S*k} {y0+H*j} ) {rows[j][3]} ;\n"
    dst.write_bytes("".join(lines).encode("ascii"))
    return dict(bin_limit_pct=limit,guard_sites=guard,considered=len(distances),
        displaced=sum(bool(d) for d in distances),peak_um=max(distances),
        median_um=statistics.median(distances),mean_um=round(statistics.mean(distances),6))


if __name__=="__main__":
    print(json.dumps(place(Path(sys.argv[1]),Path(sys.argv[2])),sort_keys=True))
