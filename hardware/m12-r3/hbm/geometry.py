"""Rectangular reservations and minimum-displacement frontage, in micrometres."""
from itertools import combinations
from math import hypot
from pathlib import Path
from extract_r2 import read

BASE = Path(__file__).resolve().parent / "r2"
END = 200
PHY = ("H0", "H1", "H2")
PAIR = ("MC0", "MC1", "MC2")
DIES = ("Q0", "Q1", "Q2", "Q3")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def mm(row, keys):
    return tuple(round(float(row[k]) * 1000) for k in keys.split())


def centre(box):
    a,b,c,d = box
    return ((a+c)//2, (b+d)//2)


def rim(inner, outer):
    return min(inner[0]-outer[0], inner[1]-outer[1], outer[2]-inner[2], outer[3]-inner[3])


def gap(a, b):
    return hypot(max(0,a[0]-b[2],b[0]-a[2]), max(0,a[1]-b[3],b[1]-a[3]))


def separate(boxes, frame):
    active = []
    for key, rect in sorted(boxes.items(), key=lambda item:item[1][0]):
        x,y,X,Y = rect
        require(rim(rect,frame) >= 0 and X>x and Y>y, f"bounds {key}")
        active = [(k,b) for k,b in active if b[2]>x]
        for k,b in active:
            if min(Y,b[3]) > max(y,b[1]):
                raise ValueError(f"overlap {key} {k}")
        active.append((key, rect))


def load():
    template = {}
    for row in read(BASE/"template.csv"):
        bounds = [int(row[k]) for k in ("x0_nm","y0_nm","x1_nm","y1_nm")]
        template[row["name"]] = tuple(n//1000 if n%1000==0 else n/1000 for n in bounds)
    package = {r["ref"]: mm(r,"x_min y_min x_max y_max") for r in read(BASE/"package.csv")}
    ports = {(r["die"],r["port"]): r for r in read(BASE/"interfaces.csv")}
    reference = {r["stack"]:r for r in read(BASE/"stacks.csv")}
    require((len(template),len(package),len(ports),len(reference))==(1170,18,24,12), "R2 inventory")
    require(package["INT"]==(-37000,-35000,37000,35000) and package["SUB"]==(-50000,-50000,50000,50000), "package bounds")
    return template,package,ports,reference


def optimize():
    # Q0 shift along each edge. Constraints independently bound all three
    # movements, then the joint check below tests their shared central gap.
    choices = []
    for x in range(-2000,2001):
        outer = 1000+x-700-END
        side = min(200+x,500-x)-END
        choices.append((x,outer,side))
    side_move = max(choices,key=lambda a:a[2])
    goal = side_move[2]
    pair_move = min((x for x,v,_ in choices if v>=goal),key=abs)
    require(2000-2*pair_move >= 600+2*(END+goal),"shared gap at optimum")
    return {"r2":(0,0,0), "side_only":(0,0,side_move[0]),
            "minimum_common":(-pair_move,pair_move,side_move[0]), "recentered":(-200,200,150)}


def orient(box, q, package):
    x,y,X,Y = box
    if q & 1:
        x,X = 22000-X,22000-x
    if q & 2:
        y,Y = 20000-Y,20000-y
    dx,dy,_,_ = package[DIES[q]]
    return (x+dx,y+dy,X+dx,Y+dy)


def revise(template, move, expand=0):
    plan = template.copy()
    for i,delta in enumerate(move):
        for name in (PHY[i],PAIR[i]):
            bounds = list(template[name])
            a = int(i==2)
            bounds[a] += delta-expand
            bounds[a+2] += delta+expand
            plan[name] = tuple(bounds)
    return plan


def allowance(plan):
    h0,h1,h2 = (plan[n] for n in PHY)
    slack = {"H1_outer":h1[0]-700-END, "H0_outer":21300-h0[2]-END,
             "pair_half_gap":(h0[0]-h1[2]-600)/2-END,
             "H2_boot":h2[1]-plan["BOOT"][3]-END,"H2_host":plan["HOST"][1]-h2[3]-END}
    require(min(slack.values())>=0, "end clearance")
    return slack


def layout(data, move):
    template,package,ports,reference = data
    modules = {n:b for n,b in package.items() if n not in ("SUB","INT")}
    separate(modules,package["INT"])
    package_gap = min(gap(a,b) for a,b in combinations(modules.values(),2))
    pkg_rim = min(rim(b,package["INT"]) for b in modules.values())
    require(min(package_gap,pkg_rim)>=1000,"package keepout")
    plan = revise(template,move)
    slack = allowance(plan)
    residual = int(2*min(slack.values()))
    envelopes = revise(template,move,END+residual/2)
    raw,guarded,links,stacks,hosts = {},{},set(),[],[]
    for q,die in enumerate(DIES):
        frame = package[die]
        require(frame[2]-frame[0]==22000 and frame[3]-frame[1]==20000,"die size")
        protected = (frame[0]+300,frame[1]+300,frame[2]-300,frame[3]-300)
        raw[die] = {n:orient(b,q,package) for n,b in plan.items()}
        guarded[die] = {n:orient(b,q,package) for n,b in envelopes.items()}
        separate(raw[die],protected)
        separate(guarded[die],protected)
        for name in (*PHY,"DX","DY","HOST"):
            r = ports[die,name]
            require(mm(r,"x_mm y_mm")==centre(orient(template[name],q,package)), "baseline placement")
            dest = r["destination"]
            active = r["active"]=="True"
            if name=="HOST":
                if active:
                    hosts.append(die)
                continue
            require(active, "inactive link")
            if name in ("DX","DY"):
                expected = DIES[q ^ (1 if name=="DX" else 2)]
                partner = ports[dest,name]
                require(dest==expected and partner["destination"]==die and int(r["wires"])==1240 and
                        mm(r,"target_x_mm target_y_mm")==mm(partner,"x_mm y_mm"),"link reciprocity")
                links.add(tuple(sorted((dest,die))))
                continue
            i = PHY.index(name)
            logic,mc = raw[die][name],raw[die][PAIR[i]]
            a = int(i==2)
            require(logic[a::2]==mc[a::2] and logic[a+2]-logic[a]==9000 and
                    logic[3-a]-logic[1-a]==1800 and mc[3-a]-mc[1-a]==600 and gap(logic,mc)==0,
                    "controller match")
            stack = package[dest]
            require(dest==f"H{q*3+i:02}" and mm(r,"target_x_mm target_y_mm")==centre(stack)
                    and (stack[2]-stack[0],stack[3]-stack[1])==(12000,12000)
                    and int(r["wires"])==2560 and int(r["bump_sites"])==8000,"stack link")
            stacks.append(dict(die=die,port=name,stack=dest,phy_um=logic,controller_um=mc,stack_um=stack))
    require(len(links)==4 and hosts==["Q2"] and len(stacks)==12,"inventory")
    return dict(q0_shift_um=move,margin_after_end_reserve_um=slack,common_residual_um=residual,
                H2_residual_um=2*min(slack["H2_boot"],slack["H2_host"]),
                sum_abs_phy_moves_um=4*sum(map(abs,move)),moved_phy_controller_pairs=4*sum(v!=0 for v in move),
                reservations_checked=sum(map(len,raw.values())),guarded_reservations_checked=sum(map(len,guarded.values())),
                overlaps=0,package_pairs=120,minimum_package_gap_um=package_gap,interposer_rim_um=pkg_rim,
                reserved_ports=len(ports),active_ports=sum(p["active"]=="True" for p in ports.values()),
                die_links=sorted(links),host=hosts[0],matched_controllers=len(stacks),stacks=stacks)
