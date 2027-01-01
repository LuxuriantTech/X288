"""Hierarchical, non-production interposer planning stream for X288 M12 R3."""
import argparse
from collections import Counter
import hashlib
from itertools import product
import json
from pathlib import Path
import tempfile

import geometry as g
import routing as r

ROOT = Path(__file__).resolve().parent
GDS = ROOT/"X288-M12-R3-HBM.gds"
META = ROOT/"stream.json"
TOP = "X288_M12_R3_HBM_PLAN"
DBU = 0.001  # micrometres
LAYERS = {201:"Interposer",202:"Logic die",203:"Memory body",204:"Logic PHY",
          205:"Controller",206:"Memory landing field",207:"Route corridor",
          208:"PHY end reserves",209:"Controller end reserves",
          **{211+i:f"Trial signal {i+1}" for i in range(4)},
          221:"DQ",222:"AUX",223:"RETURN",224:"POWER",225:"SPARE",226:"EXCLUDED"}
SITE = {v:k for k,v in LAYERS.items() if k>=221}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def nm(v):
    g.require(v*1000==int(v*1000),"sub-nanometre coordinate")
    return int(v*1000)


def box_nm(rect):
    return tuple(nm(v) for v in rect)


def boxes(data,plan):
    yield 201,data[1]["INT"]
    for name in g.DIES:
        yield 202,data[1][name]
    for s in plan["stacks"]:
        yield 203,s["stack_um"]
        yield 204,s["phy_um"]
        yield 205,s["controller_um"]
        yield 206,r.field(s["memory_um"],s["axis"])
        yield 207,s["corridor_um"]
        for layer,key in ((208,"phy_um"),(209,"controller_um")):
            a = int(s["port"]=="H2")
            left = list(s[key])
            right = left.copy()
            left[a+2],right[a] = left[a],right[a+2]
            left[a] -= g.END
            right[a+2] += g.END
            yield layer,left
            yield layer,right


def pose(k,axis,normal,origin):
    # GDS reflects across X before the counter-clockwise quarter turns.
    turn = ((1,0),(0,1),(-1,0),(0,-1)).index(tuple(axis))
    reflected = axis[0]*normal[1]-axis[1]*normal[0] < 0
    return k.Trans(turn,reflected,nm(origin[0]),nm(origin[1]))


def array(k,top,cell,axis,normal,origin,n,pitch):
    step = k.Vector(nm(pitch*axis[0]),nm(pitch*axis[1]))
    other = k.Vector(nm(r.PITCH*normal[0]),nm(r.PITCH*normal[1]))
    top.insert(k.CellInstArray(cell.cell_index(),pose(k,axis,normal,origin),step,other,n,1))


def build(k,data,plan,target):
    layout = k.Layout()
    layout.dbu = DBU
    top = layout.create_cell(TOP)
    layers = {n:layout.layer(n,0) for n in LAYERS}
    for n,b in boxes(data,plan):
        top.shapes(layers[n]).insert(k.Box(*box_nm(b)))

    # Q0/H0 has identity basis. A single translated column contains all 16
    # paths, each with its own physical depth at both ends.
    col = layout.create_cell("TRIAL_COLUMN")
    first = plan["stacks"][0]
    g.require(tuple(first["axis"])==(1,0) and tuple(first["normal"])==(0,1),"column basis")
    x0 = r.pin(first,0,first["logic_first"],0)[0]
    y0 = first["logic_um"][1]
    for j in range(16):
        points = r.route(first,0,j)[2]
        vertices = [k.Point(nm(x-x0),nm(y-y0)) for x,y in points]
        col.shapes(layers[211+j//4]).insert(k.Path(vertices,nm(r.WIDTH),0,0))

    # Bounding squares represent nominal land diameters, not mask pads.
    columns = {}
    for kind in ("DQ","AUX","EXCLUDED"):
        cell = layout.create_cell("SITES_"+kind)
        columns[kind] = cell
        for row in range(40):
            if row%2:
                role = "RETURN" if row%4==1 else "POWER"
            elif kind!="EXCLUDED" and not 4<=row<=34:
                role = "SPARE"
            else:
                role = kind
            y = (19.5-row)*r.PITCH
            radius = r.PAD/2
            cell.shapes(layers[SITE[role]]).insert(k.Box(*box_nm((-radius,y-radius,radius,y+radius))))

    for s in plan["stacks"]:
        axis,normal = s["axis"],s["normal"]
        origin = r.add(s["logic_um"],axis,(s["logic_first"]-99.5)*r.PITCH)
        array(k,top,col,axis,normal,origin,160,r.PITCH)
        for side in range(2):
            mid = s["memory_um"] if side else s["logic_um"]
            direction = tuple(-n for n in normal) if side else normal
            start = s["memory_first"] if side else s["logic_first"]
            for i in range(5):
                origin = r.add(mid,axis,(start+i-99.5)*r.PITCH)
                array(k,top,columns["AUX" if i==4 else "DQ"],axis,direction,origin,32,5*r.PITCH)
            for i,n in ((0,start),(start+160,40-start)):
                origin = r.add(mid,axis,(i-99.5)*r.PITCH)
                array(k,top,columns["EXCLUDED"],axis,direction,origin,n,r.PITCH)
    options = k.SaveLayoutOptions()
    options.gds2_libname = "X288_R3_PLANNING"
    options.gds2_write_timestamps = False
    layout.write(str(target),options)


def read_shapes(layout,top,n):
    it = top.begin_shapes_rec(layout.find_layer(n,0))
    while not it.at_end():
        shape = it.shape()
        transform = it.itrans()
        g.require(transform.mag==1 and not transform.is_complex(),"non-unit placement")
        if n in range(211,215):
            g.require(shape.is_path(),"expected GDS PATH")
            path = shape.path.transformed(transform)
            g.require(path.width==nm(3) and path.bgn_ext==path.end_ext==0 and not path.is_round(),"path cross-section")
            yield tuple((p.x,p.y) for p in path.each_point())
        else:
            g.require(shape.is_box(),"expected rectangular boundary")
            box = shape.box.transformed(transform)
            yield (box.left,box.bottom,box.right,box.top)
        it.next()


def inspect(k,data,plan,source):
    layout = k.Layout()
    layout.read(str(source))
    g.require(layout.dbu==DBU and [c.name for c in layout.top_cells()]==[TOP],"GDS units or root")
    top = layout.cell(TOP)
    g.require({(v.layer,v.datatype) for v in layout.layer_infos()}=={(n,0) for n in LAYERS},"layer map")
    counts = Counter()
    for n in range(201,210):
        expected = Counter(box_nm(b) for layer,b in boxes(data,plan) if layer==n)
        actual = Counter(read_shapes(layout,top,n))
        g.require(expected==actual,f"placement mismatch {n}")
        counts[n] = sum(actual.values())

    # These maps are generated point by point, separately from the AREF
    # construction. The comparison includes class, centres and box extents.
    expected_sites = {}
    for s in plan["stacks"]:
        for side in (0,1):
            for (c,row),role in r.sites(s,side):
                xy = tuple(nm(v) for v in r.pin(s,side,c,row))
                g.require(xy not in expected_sites,"repeated site centre")
                expected_sites[xy] = SITE[role[1] if isinstance(role,tuple) else role]
    terminals = set()
    for n in SITE.values():
        for x,y,X,Y in read_shapes(layout,top,n):
            mid = ((X+x)//2,(Y+y)//2)
            g.require(X-x==Y-y==24000 and expected_sites.pop(mid,None)==n,f"site mismatch {n}")
            if n in (221,222):
                terminals.add(mid)
            counts[n]+=1
    g.require(not expected_sites and len(terminals)==61440,"missing landing")

    expected_paths = {}
    for s in plan["stacks"]:
        for i,j in product(range(160),range(16)):
            pts = r.route(s,i,j)[2]
            nm_points = tuple((nm(x),nm(y)) for x,y in pts)
            expected_paths[nm_points[0]] = (211+j//4,nm_points)
    histogram = Counter()
    for n in range(211,215):
        for vertices in read_shapes(layout,top,n):
            g.require(len(vertices)==4 and expected_paths.pop(vertices[0],None)==(n,vertices),f"path mismatch {n}")
            g.require(vertices[0] in terminals and vertices[3] in terminals,"missing signal terminal")
            terminals.remove(vertices[0])
            terminals.remove(vertices[3])
            length = sum(abs(x-X)+abs(y-Y) for (x,y),(X,Y) in zip(vertices,vertices[1:]))
            histogram[str(length)]+=1
            counts[n]+=1
    g.require(not expected_paths and not terminals,"unconnected signal terminal")
    g.require(histogram=={"8089000":15360,"8283000":15360},"route lengths")
    regions = []
    for n in range(211,215):
        copper = k.Region(top.begin_shapes_rec(layout.find_layer(n,0)))
        islands = copper.merged().size()
        thin = copper.width_check(3000).size()
        near = copper.space_check(4000).size()
        witness = copper.space_check(4001).size()
        g.require(islands==counts[n] and thin==near==0 and witness>0,f"trace region check {n}")
        regions.append(dict(layer=n,connected_regions=islands,width_below_3000_nm=thin,
                            spacing_below_4000_nm=near,spacing_below_4001_nm=witness))
    records = sum(c.shapes(i).size() for c in layout.each_cell() for i in layout.layer_indexes())
    arrays = list(top.each_inst())
    g.require(all(a.is_regular_array() for a in arrays) and len(arrays)==180,"array structure")
    return dict(file=GDS.name,sha256=digest(source),bytes=source.stat().st_size,
                top=TOP,variant="minimum_common",physical_signoff=False,dbu_um=layout.dbu,
                cells=layout.cells(),arrays=len(arrays),stored_shapes=records,expanded_shapes=sum(counts.values()),
                layers=[dict(layer=n,datatype=0,role=LAYERS[n],count=counts[n]) for n in sorted(LAYERS)],
                path_length_histogram_nm=dict(sorted(histogram.items())),
                matched_terminals=61440,matched_sites=sum(counts[n] for n in SITE.values()),
                matched_paths=sum(counts[n] for n in range(211,215)),segments=92160,
                trace_width_um=3,site_box_width_um=24,signal_regions=regions,
                checks="Recursive GDS boundary, class, coordinate, width, end style, vertex and terminal comparison")


def verify_digest(plan):
    m = json.loads(META.read_text(encoding="utf-8"))
    g.require(m["file"]==GDS.name and m["bytes"]==GDS.stat().st_size and m["sha256"]==digest(GDS),"GDS digest")
    g.require(m["variant"]=="minimum_common" and not m["physical_signoff"] and m["top"]==TOP and
              m["matched_paths"]==plan["planar_signals"] and m["matched_sites"]==plan["sites"] and
              m["matched_terminals"]==plan["signal_endpoints"] and m["segments"]==plan["segments"],"GDS summary")
    expected = {201:1,202:4,203:12,204:12,205:12,206:12,207:12,208:24,209:24}
    expected.update({210+int(i):n for i,n in plan["tracks"].items()})
    expected.update({SITE[k]:2*v for k,v in plan["signal_breakdown_per_side"].items()})
    g.require(m["layers"]==[dict(layer=n,datatype=0,role=LAYERS[n],count=expected[n]) for n in sorted(LAYERS)]
              and m["expanded_shapes"]==sum(expected.values()),"layer summary")
    checks = m["signal_regions"]
    g.require([v["layer"] for v in checks]==list(range(211,215)) and all(
        v["connected_regions"]==expected[v["layer"]] and v["width_below_3000_nm"]==0 and
        v["spacing_below_4000_nm"]==0 and v["spacing_below_4001_nm"]>0 for v in checks),"region summary")
    g.require(m["path_length_histogram_nm"]=={str(1000*int(length)):n for length,n in plan["length_histogram_um"].items()}
              and (m["dbu_um"],m["trace_width_um"],m["site_box_width_um"])==(DBU,r.WIDTH,r.PAD),"GDS dimensions")


def negative_checks(k,data,plan):
    # Corrupt copies only. Call the geometric reader before the separate hash
    # check, so a failed digest cannot substitute for detecting a wrong shape.
    cases = [(TOP,205,"placement mismatch"),("SITES_DQ",221,"site mismatch"),
             ("TRIAL_COLUMN",211,"path mismatch"),("TRIAL_COLUMN",214,"path cross-section")]
    with tempfile.TemporaryDirectory() as folder:
        for name,n,error in cases:
            layout = k.Layout()
            layout.read(str(GDS))
            shape = next(layout.cell(name).shapes(layout.find_layer(n,0)).each())
            if n==214:
                shape.path_width = 3001
            else:
                shape.transform(k.Trans(1,0))
            target = Path(folder)/f"fault-{n}.gds"
            layout.write(str(target))
            try:
                inspect(k,data,plan,target)
            except ValueError as exc:
                g.require(error in str(exc),f"unexpected failure {exc}")
            else:
                raise ValueError(f"undetected fault on layer {n}")
    print("Detected four independent 1 nm GDS perturbations")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--read-gds",action="store_true",help="Reopen and compare every shape to the R3 model")
    mode.add_argument("--write-gds",action="store_true",help="Regenerate GDS and JSON after successful readback")
    parser.add_argument("--negative-tests",action="store_true",help="Verify rejection of perturbed copies")
    args = parser.parse_args()
    import klayout.db as k
    data = g.load()
    plan = r.solve(g.layout(data,g.optimize()["minimum_common"]),data)
    if args.write_gds:
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            candidate = Path(folder)/GDS.name
            build(k,data,plan,candidate)
            report = inspect(k,data,plan,candidate)
            candidate.replace(GDS)
            META.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8",newline="\n")
    else:
        report = inspect(k,data,plan,GDS)
        g.require(report==json.loads(META.read_text(encoding="utf-8")),"GDS metadata mismatch")
    verify_digest(plan)
    if args.negative_tests:
        negative_checks(k,data,plan)
    print(f"KLayout {k.__version__} | {GDS.name} | {report['expanded_shapes']} shapes | {report['matched_paths']} matched paths | {report['bytes']} bytes")


if __name__=="__main__":
    main()
