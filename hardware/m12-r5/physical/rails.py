"""Independent power-contact checks from DEF, hard macro LEF and GDS."""
from pathlib import Path
import re, json, gzip, collections, sys

P=Path(__file__).resolve().parent


def require(cond,why):
    if not cond: raise ValueError(why)


def pin_library(kit):
    import klayout.db as k
    pins={}
    for f in sorted(kit.glob("*512x*.lef")):
        txt=f.read_text()
        size=list(map(lambda x:round(float(x)*1000),re.search(r"SIZE (\S+) BY (\S+)",txt).groups()))
        geom={}
        abstract=k.Region()
        for pin in ("VDD!","VDDARRAY!","VSS!"):
            contents=txt.split("  PIN "+pin)[1].split("  END "+pin)[0]
            require(set(re.findall("LAYER (.*) ;",contents))=={"Metal4"},"terminal layer")
            shapes=geom[pin]=[]
            for r in re.findall("RECT (.*) ;",contents):
                box=[round(float(x)*1000) for x in r.split()]
                abstract.insert(k.Box(*box))
                shapes.append(box)
        l=k.Layout()
        l.read(str(f.with_suffix(".gds")))
        require(l.dbu==0.001 and l.top_cell().name==f.stem,"GDS master")
        metal=k.Region(l.top_cell().begin_shapes_rec(l.layer(50,0)))
        require((abstract^metal).is_empty(),"Metal4 differs from the declared power landing strips")
        pins[f.stem]=dict(size=size,pins=geom,gds_metal4_nm2=metal.area(),xor_nm2=0)
    require(len(pins)==2,"private array views")
    return pins


def check(text,lib):
    require("UNITS DISTANCE MICRONS 1000 ;" in text,"unexpected DEF units")
    placed=re.findall(r"- (\S+) (RM_IHPSG13_\S+) \+ FIXED \( (\d+) (\d+) \) (\S+) ;",text)
    require(len(placed)==16 and sorted(collections.Counter(p[1] for p in placed).values())==[8,8],"macro count")
    special=text.split("SPECIALNETS 2 ;")[1].split("END SPECIALNETS")[0]
    groups=re.split(r"\n\s*- (VDD|VSS) ",special)
    require(len(groups)==5,"two power nets")
    power=dict(zip(groups[1::2],groups[2::2]))
    require("( * VDDARRAY! )" in power["VDD"] and "( * VDD! )" in power["VDD"] and
            "( * VSS! )" in power["VSS"],"power pin associations")
    contacts=collections.defaultdict(list)
    total=0
    stripes={}
    for net,t in power.items():
        def coords(pattern):
            return [tuple(map(int,m)) for m in re.findall(pattern,t)]
        vertical=coords(r"TopMetal1 2200 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( \d+ (\d+) \)")
        five=coords(r"Metal5 1600 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) \d+ \)")
        via56=coords(r"Metal5 0 \+ SHAPE STRIPE \( (\d+) (\d+) \) via5_6_2200_1600_1_2_840_840")
        via45=coords(r"Metal4 0 \+ SHAPE STRIPE \( (\d+) (\d+) \) via4_5_2810_\d+_3_6_480_480")
        require(all((vertical,five,via56,via45)),"missing grid layer "+net)
        total+=len(via45)
        for x,y in via56:
            require(any(a==x and b<=y<=c for a,b,c in vertical),"M5 via misses vertical strap")
        for a,b,c in five:
            require(any(y==b and a<=x<=c for x,y in via56),"floating M5 stripe")
        for x,y in via45:
            require(any(abs(b-y)+575<=800 and a<=x-1295 and x+1295<=c for a,b,c in five),"missing Metal5 contact")
            contacts[x].append((y,net))
        stripes[net]=dict(metal5=len(five),vias_4_5=len(via45),vias_5_6=len(via56),top_metal_1=len(vertical))
    entries=[]
    used=set()
    for name,master,left,base,orient in placed:
        x,y=int(left),int(base)
        width,height=lib[master]["size"]
        require(orient in ("N","FS"),"unexpected transform")
        sides={}
        for pin,shapes in lib[master]["pins"].items():
            counts=[]
            for l,b,r,t in shapes:
                if orient=="FS": b,t=height-t,height-b
                net="VSS" if pin=="VSS!" else "VDD"
                # At this pitch every M4-M5 array has 3 rows of 6 cuts,
                # 190 nm cuts on 480 nm centres. Test its full outer extent.
                cx=x+(l+r)//2
                n=0
                for cy,rail in contacts[cx]:
                    if not y+b<=cy<=y+t:continue
                    require(rail==net,"wrong supply")
                    require(x+l<=cx-1295 and cx+1295<=x+r and y+b<=cy-575 and cy+575<=y+t,"cut outside macro pin")
                    require((cx,cy) not in used,"shared physical contact")
                    used.add((cx,cy))
                    n+=1
                require(n>0,f"unconnected strip {name} {pin} {l} {b}")
                counts.append(n)
            sides[pin]=dict(strips=len(counts),min_arrays=min(counts),max_arrays=max(counts),arrays=sum(counts))
        entries.append(dict(name=name.replace("\\",""),master=master,x=x,y=y,width=width,height=height,
                            orientation=orient,rails=sides))
    require(len(used)==total,"unassigned via array")
    return dict(macros=sorted(entries,key=lambda r:r["name"]),grid=stripes,via_arrays=total,via_cuts=total*18,
                strips=sum(a["strips"] for m in entries for a in m["rails"].values()))


if __name__=="__main__":
    if len(sys.argv)==4:
        kit,file,dest=map(Path,sys.argv[1:])
        lib=pin_library(kit)
        read=gzip.open if file.suffix==".gz" else open
        with read(file,"rt") as f: evidence=check(f.read(),lib)
        for name,obj in (("landing",lib),("connections",evidence)):
            (dest/(name+".json")).write_text(json.dumps(obj,indent=2,sort_keys=True)+"\n",encoding="utf-8",newline="\n")
        print(evidence["strips"],evidence["via_arrays"],evidence["grid"])
    else: raise SystemExit("Supply the platform directory, DEF[.gz] and output directory")
