"""Four-layer HBM geometry. The R2 row-pair permutation is retained."""
import csv
from collections import Counter
from itertools import combinations, product
from pathlib import Path
from geometry import centre, gap, require, rim

PITCH, WIDTH, VIA, PAD, GAP = 45,3,10,24,3
OFFSETS = (-12,-19,12,19)


def select(offset, old, rim_rule=300, spare=2, fixed=False):
    # Signed offset is PHY centre minus stack centre along the local column axis.
    # A relative shift k displaces the memory field by -45*k from the PHY.
    legal = []
    for src,dst in product(range(spare,41-spare),repeat=2):
        k = dst-src
        clearance = 1500-abs(offset-PITCH*k)
        if clearance>=rim_rule and (not fixed or src==20):
            cost = (abs(src-20)+abs(dst-old), abs(dst-old), -clearance)
            legal.append((cost,src,dst))
    require(legal,"no permitted column assignment")
    cost,src,dst = min(legal)
    return dict(logic_first=src,memory_first=dst,relative_columns=dst-src,
                new_column_steps=cost[0],allowed_run_pairs=len(legal))


def project(point, vector):
    return point[0]*vector[0]+point[1]*vector[1]


def add(point, vector, amount):
    return point[0]+amount*vector[0], point[1]+amount*vector[1]


def field(mid, axis):
    w,h = (4500,900) if axis[0] else (900,4500)
    return (mid[0]-w,mid[1]-h,mid[0]+w,mid[1]+h)


def prepare(s, ref):
    q = int(s["die"][1:])
    sx,sy = (-1 if q&1 else 1),(-1 if q&2 else 1)
    axis,normal = ((0,sy),(-sx,0)) if s["port"]=="H2" else ((sx,0),(0,sy))
    logic,stack = centre(s["phy_um"]),centre(s["stack_um"])
    offset = project(logic,axis)-project(stack,axis)
    rise = project(stack,normal)-project(logic,normal)
    require(rise==8200,"normal distance")
    choice = select(offset,20+int(ref["memory_shift_columns"]))
    memory = add(add(logic,axis,-choice["relative_columns"]*PITCH),normal,rise)
    lm,mm = field(logic,axis),field(memory,axis)
    require(lm==s["phy_um"] and rim(mm,s["stack_um"])>=300,"landing footprint")
    box = (min(lm[0],mm[0]),min(lm[1],mm[1]),max(lm[2],mm[2]),max(lm[3],mm[3]))
    old = (int(ref["memory_grid_x_um"]),int(ref["memory_grid_y_um"]))
    return dict(**s,**choice,axis=axis,normal=normal,logic_um=logic,memory_um=memory,
                stack_offset_um=offset,stack_centre_L1_um=rise+abs(offset),
                memory_field_move_um=sum(abs(a-b) for a,b in zip(memory,old)),
                memory_rim_um=rim(mm,s["stack_um"]),corridor_um=box)


def pin(s, side, c, r):
    mid = s["memory_um"] if side else s["logic_um"]
    return add(add(mid,s["axis"],PITCH*(c-99.5)),s["normal"],PITCH*(r-19.5)*(1 if side else -1))


def rank(j):
    return 14-2*(j//2)+j%2


def net(i,j):
    channel,part = divmod(i,5)
    return (channel,"AUX",j) if part==4 else (channel,"DQ",16*part+j)


def sites(s,side):
    start = s["memory_first"] if side else s["logic_first"]
    for c,r in product(range(200),range(40)):
        if r%2:
            role = "RETURN" if r%4==1 else "POWER"
        elif not start<=c<start+160:
            role = "EXCLUDED"
        elif not 4<=r<=34:
            role = "SPARE"
        else:
            j = (r-4)//2
            role = net(c-start,rank(j) if side else j)
        yield (c,r),role


def route(s,i,j,offsets=OFFSETS):
    src = (s["logic_first"]+i,4+2*j)
    dst = (s["memory_first"]+i,4+2*rank(j))
    a,d = pin(s,0,*src),pin(s,1,*dst)
    delta = offsets[j%4]
    b,c = add(a,s["axis"],delta),add(d,s["axis"],delta)
    return src,dst,(a,b,c,d)


def segments(vertices):
    for (x,y),(X,Y) in zip(vertices,vertices[1:]):
        require((x==X) != (y==Y),"invalid segment")
        yield min(x,X),min(y,Y),max(x,X),max(y,Y)


def spacing(group):
    return min(gap(a,b) for left,right in combinations(group,2) for a in left for b in right)


def check_stack(s,offsets=OFFSETS,via=VIA,layers=4):
    lhs,rhs = (dict(sites(s,side)) for side in range(2))
    census = Counter(t[1] if isinstance(t,tuple) else t for t in lhs.values())
    require(census==dict(RETURN=2000,POWER=2000,SPARE=640,EXCLUDED=800,DQ=2048,AUX=512)
            and Counter(lhs.values())==Counter(rhs.values()),"site coverage")
    lengths,used,signals = Counter(),Counter(),set()
    pair_gap = float("inf")
    pairs = 0
    peak = 0
    via_bound = float("inf")
    for col in range(160):
        for layer in range(4):
            group = []
            for j in range(4*layer,4*layer+4):
                src,dst,points = route(s,col,j,offsets)
                label = net(col,j)
                require(lhs.pop(src,None)==label==rhs.pop(dst,None) and label not in signals,"signal pairing")
                signals.add(label)
                a,b,c,d = points
                require(project(a,s["axis"])==project(d,s["axis"]) and
                        project(b,s["axis"])==project(c,s["axis"]),"trunk alignment")
                parts = tuple(segments(points))
                require(all(rim(piece,s["corridor_um"])>=WIDTH/2 for piece in parts),"outside corridor")
                lengths[sum(X-x+Y-y for x,y,X,Y in parts)]+=1
                used[layer+1]+=1
                group.append(parts)
                delta = abs(project(b,s["axis"])-project(a,s["axis"]))
                peak = max(peak,delta)
                via_bound = min(via_bound,delta,PITCH-delta)
            pair_gap = min(pair_gap,spacing(group))
            pairs += 6
    require(len(signals)==2560 and used=={i+1:640 for i in range(layers)},"layer allocation")
    trace_gap = min(pair_gap,PITCH-2*peak)-WIDTH
    via_gap = via_bound-(via+WIDTH)/2
    require(min(trace_gap,via_gap,PITCH-PAD,PITCH-via)>=GAP,"spacing")
    return dict(sites_per_end=dict(census),nets=len(signals),layers=dict(used),local_pairs=pairs,
                length_histogram_um={int(k):v for k,v in sorted(lengths.items())},max_length_um=max(lengths),
                intra_column_centres_um=pair_gap,adjacent_column_bound_um=PITCH-2*peak,
                min_trace_gap_um=trace_gap,min_trace_via_bound_um=via_gap,pad_gap_um=PITCH-PAD)


def check_corridors(stacks,package):
    boxes = [s["corridor_um"] for s in stacks]
    require(all(rim(b,package["INT"])>=0 for b in boxes),"interposer boundary")
    gaps = [gap(a,b) for a,b in combinations(boxes,2)]
    require(len(gaps)==66 and min(gaps)>=GAP,"corridor collision")
    return min(gaps)


def solve(plan, data, baseline=False):
    reference = data[3]
    stacks = [prepare(s,reference[s["stack"]]) for s in plan["stacks"]]
    minimum = check_corridors(stacks,data[1])
    other_gaps = [gap(s["corridor_um"],body) for s in stacks for name,body in data[1].items()
                  if name not in ("SUB","INT",s["die"],s["stack"])]
    require(min(other_gaps)>0,"foreign body in corridor")
    totals,tracks,roles = Counter(),Counter(),Counter()
    changed = 0
    for s in stacks:
        ref = reference[s["stack"]]
        stats = check_stack(s)
        if baseline:
            for field_name,key in (("logic_um","logic"),("memory_um","memory_grid"),("stack_um","stack")):
                point = centre(s[field_name]) if key=="stack" else s[field_name]
                require(point==tuple(int(ref[f"{key}_{axis}_um"]) for axis in "xy"),"R2 centre")
            require((s["die"],s["port"])==(ref["die"],ref["port"]) and
                    s["memory_rim_um"]==int(ref["rim_um"]) and stats["nets"]==int(ref["nets"]) and
                    min(stats["length_histogram_um"])==float(ref["min_length_um"]) and
                    stats["max_length_um"]==float(ref["max_length_um"]) and
                    stats["min_trace_gap_um"]==float(ref["min_trace_gap_um"]) and
                    stats["min_trace_via_bound_um"]==float(ref["via_gap_bound_um"]),"R2 result")
        totals.update(stats["length_histogram_um"])
        tracks.update(stats["layers"])
        roles.update(stats["sites_per_end"])
        changed += stats["nets"]*((s["logic_first"]!=20)+(s["memory_first"]!=20+int(ref["memory_shift_columns"])))
        s["metrics"] = stats
    plan["stacks"] = stacks
    n = sum(totals.values())
    plan.update(corridor_to_interposer_rim_um=min(rim(s["corridor_um"],data[1]["INT"]) for s in stacks),
                foreign_body_checks=len(other_gaps),min_foreign_body_gap_um=min(other_gaps),corridor_pairs=66,corridor_collisions=0,minimum_corridor_gap_um=minimum,
                min_memory_rim_um=min(s["memory_rim_um"] for s in stacks),
                max_centre_L1_um=max(s["stack_centre_L1_um"] for s in stacks),
                peak_memory_field_move_um=max(s["memory_field_move_um"] for s in stacks),
                sum_memory_field_moves_um=sum(s["memory_field_move_um"] for s in stacks),
                changed_signal_pin_indices=changed,changed_signal_column_steps=2560*sum(s["new_column_steps"] for s in stacks),
                planar_signals=n,segments=3*n,signal_endpoints=2*n,sites=2*sum(roles.values()),tracks=dict(tracks),
                signal_breakdown_per_side=dict(roles),length_histogram_um=dict(totals),
                max_route_um=max(totals),spread_um=max(totals)-min(totals),
                local_pairs=sum(s["metrics"]["local_pairs"] for s in stacks),
                min_trace_gap_um=min(s["metrics"]["min_trace_gap_um"] for s in stacks),
                min_trace_via_bound_um=min(s["metrics"]["min_trace_via_bound_um"] for s in stacks))
    return plan


def expand(plan, directory):
    path = Path(directory)
    path.mkdir()
    with (path/"routes.csv").open("w",encoding="utf-8",newline="") as a, (path/"sites.csv").open("w",encoding="utf-8",newline="") as b:
        routes,landings = csv.writer(a,lineterminator="\n"),csv.writer(b,lineterminator="\n")
        routes.writerow("stack channel class lane layer logic_col logic_row stack_col stack_row x0_um y0_um x1_um y1_um x2_um y2_um x3_um y3_um length_um".split())
        landings.writerow("stack side col row x_um y_um channel class lane".split())
        for s in plan["stacks"]:
            for i,j in product(range(160),range(16)):
                src,dst,pts = route(s,i,j)
                length = sum(X-x+Y-y for x,y,X,Y in segments(pts))
                routes.writerow([s["stack"],*net(i,j),1+j//4,*src,*dst,*(u for pt in pts for u in pt),length])
            for side in (0,1):
                for (c,r),role in sites(s,side):
                    label = role if isinstance(role,tuple) else ("",role,"")
                    landings.writerow([s["stack"],("logic","memory")[side],c,r,*pin(s,side,c,r),*label])
