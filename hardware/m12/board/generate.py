"""Rebuild an unfilled KiCad project from the M12 interface and layout model."""
import argparse
import csv
import json
from pathlib import Path
import uuid
import layout
import schematic


def uid(key):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "https://ardoise.invalid/x288/m12/board/"+key))


def v(x):
    if round(x,6)==0:
        return "0"
    return str(round(x, 6)).rstrip("0").rstrip(".") if "." in str(round(x, 6)) else str(int(x))


def xy(x,y):
    return v(110+x)+" "+v(145+y)


def layer(i):
    return "F.Cu" if i==0 else "B.Cu" if i==23 else f"In{i}.Cu"


def text(path, data):
    path.write_text(data,encoding="utf-8",newline="\n")


def block(name, title):
    return f'({name} "{title}")'


def head():
    out=['(kicad_pcb (version 20260206) (generator "ardoise") (generator_version "1.0")',
         '(general (thickness 3.2)) (paper "A3" portrait)',
         '(title_block (title "Ardoise X288 M12 / Carrier study") (rev "R1")',
         '(comment 1 "DESIGN STUDY ONLY - NO MANUFACTURE OR POWER"))','(layers']
    for i,desc in enumerate(layout.LAYERS):
        num=0 if not i else 2 if i==23 else 2*i+2
        out.append(f'({num} "{layer(i)}" signal "L{i+1:02d}_{desc}")')
    for num,name in [(1,"F.Mask"),(3,"B.Mask"),(5,"F.SilkS"),(7,"B.SilkS"),(9,"F.Adhes"),
                     (11,"B.Adhes"),(13,"F.Paste"),(15,"B.Paste"),(17,"Dwgs.User"),
                     (19,"Cmts.User"),(21,"Eco1.User"),(23,"Eco2.User"),(25,"Edge.Cuts"),
                     (27,"Margin"),(31,"F.CrtYd"),(29,"B.CrtYd"),(35,"F.Fab"),(33,"B.Fab")]:
        out.append(f'({num} "{name}" user)')
    out.extend([')','(setup (stackup','(layer "F.SilkS" (type "Top Silk Screen"))',
                '(layer "F.Paste" (type "Top Solder Paste"))',
                '(layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))'])
    for i in range(24):
        out.append(f'(layer "{layer(i)}" (type "copper") (thickness 0.035))')
        if i!=23:
            height=.09 if i in (0,22) else .16 if i==11 else .1
            kind="prepreg" if i%2==0 else "core"
            out.append(f'(layer "dielectric {i+1}" (type "{kind}") (thickness {height}) '
                       '(material "MODEL") (epsilon_r 3.6) (loss_tangent 0.006))')
    out.extend(['(layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))',
                '(layer "B.Paste" (type "Bottom Solder Paste"))',
                '(layer "B.SilkS" (type "Bottom Silk Screen")) (copper_finish "None")',
                '(dielectric_constraints no)) (pad_to_mask_clearance 0)',
                '(allow_soldermask_bridges_in_footprints no) (tenting (front yes) (back yes)))'])
    return out


def footprint(p,link=None):
    lib=link is None
    ref=p["ref"]
    name=p["footprint"].split(":")[-1] if lib else p["footprint"]
    key="lib/"+name if lib else "board/"+ref
    side="F" if lib else p["side"]
    sign=-1 if lib and p["side"]=="B" else 1
    out=[f'(footprint "{name}"']
    if lib:
        out.append('(version 20260206) (generator "ardoise")')
    out.append(f'(layer "{side}.Cu")')
    if not lib:
        out.append(f'(uuid "{uid(key)}") (at {xy(p["x"],p["y"])})')
    for i,(k,data) in enumerate([("Reference","REF**" if lib else ref),
                                 ("Value",name if lib else p["value"])]):
        out.append(f'(property "{k}" "{data}" (at 0 {i*sign}) (layer "{side}.Fab") '
                   f'(hide yes) (uuid "{uid(key+k)}") (effects (font (size 0.6 0.6) (thickness 0.1))'
                   +(' (justify mirror)' if side=="B" else '')+'))')
    if not lib:
        for field in ("path","sheetname","sheetfile"):
            out.append(block(field,link[field]))
    out.append('(attr smd)')
    for suffix,gap in [("Fab",0),("CrtYd",.10)]:
        a,b=v(p["w"]/2+gap),v(p["h"]/2+gap)
        out.append(f'(fp_rect (start -{a} -{b}) (end {a} {b}) (stroke (width 0.05) (type solid)) '
                   f'(fill no) (layer "{side}.{suffix}") (uuid "{uid(key+suffix)}"))')
    for num,n,x,y,sx,sy,shape in p["pads"]:
        a,b=v(x-p["x"]),v((y-p["y"])*sign)
        net='' if lib else f'(net "{n}") (pinfunction "{n}") (pintype "passive")'
        out.append(f'(pad "{num}" smd {shape} (at {a} {b}) (size {v(sx)} {v(sy)}) '
                   f'(layers "{side}.Cu" "{side}.Mask" "{side}.Paste") {net} '
                   f'(uuid "{uid(key+"/pad/"+num)}"))')
    return "\n".join(out+[')',""])


def pcb(d,links,folder):
    out=head()
    libs={}
    for part in d["components"]:
        name=part["footprint"].split(":")[-1]
        data=footprint(part)
        assert libs.setdefault(name,data)==data, ("inconsistent land pattern",part["ref"],name)
        out.append(footprint(part,links[part["ref"]]))
    path=folder/"M12.pretty"
    path.mkdir(exist_ok=True)
    for name,src in libs.items():
        text(path/(name+".kicad_mod"),src)
    out.append(f'(gr_rect (start {xy(-90,-120)}) (end {xy(90,120)}) '
               f'(stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{uid("edge")}"))')
    for i,(x,y,diameter) in enumerate(d["fixings"]):
        out.append(f'(gr_circle (center {xy(x,y)}) (end {xy(x+diameter/2,y)}) '
                   f'(stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") '
                   f'(uuid "{uid("hole"+str(i))}"))')
    labels=[(0,-116.6,1.3,"X288   /   M12   R1   /   ENGINEERING MODEL"),
            (0,116.5,1.45,"NO FABRICATION  /  DO NOT CONNECT POWER"),
            (-53,96,1.1,"J3   PEER  0"),(53,96,1.1,"J4   PEER  1"),
            (0,-62,1.5,"U1   /   M12   +   12  HBM4E   /   576 GB"),
            (-36,-74,1,"IBC   A"),(36,-74,1,"IBC   B"),
            (-54,109,1.1,"J2    PCIE   x16"),(54,109,1.1,"R1   /   STUDY")]
    for i,(x,y,size,label) in enumerate(labels):
        out.append(f'(gr_text "{label}" (at {xy(x,y)}) (layer "F.SilkS") '
                   f'(uuid "{uid("label"+str(i))}") (effects (font (size {size} {size}) (thickness 0.18))))')
    for i,(n,l,w,x,y,a,b) in enumerate(d["traces"]):
        out.append(f'(segment (start {xy(x,y)}) (end {xy(a,b)}) (width {w}) (layer "{layer(l)}") '
                   f'(net "{n}") (uuid "{uid("trace"+str(i))}"))')
    for i,(n,x,y) in enumerate(d["vias"]):
        out.append(f'(via (at {xy(x,y)}) (size 0.48) (drill 0.25) (layers "F.Cu" "B.Cu") '
                   f'(net "{n}") (uuid "{uid("via"+str(i))}"))')
    for i,(n,l,x,y,a,b) in enumerate(d["zones"]):
        clearance=.5 if n in ("VIN48","PROT48") else .15
        pts=" ".join("(xy "+xy(u,t)+")" for u,t in ((x,y),(a,y),(a,b),(x,b)))
        out.append(f'(zone (net "{n}") (layer "{layer(l)}") (uuid "{uid("zone"+str(i))}") '
                   f'(hatch edge 0.5) (connect_pads yes (clearance {clearance})) (min_thickness 0.14) '
                   '(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3) (island_removal_mode 0)) '
                   f'(polygon (pts {pts})))')
    return "\n".join(out+[')',""])


def write_csv(p,rows):
    with p.open("w",encoding="utf-8",newline="") as stream:
        writer=csv.writer(stream,lineterminator="\n")
        writer.writerows(rows)


def project(folder):
    rules={"min_clearance":.12,"min_track_width":.10,"min_via_annular_width":.10,
           "min_via_diameter":.45,"min_through_hole_diameter":.20,"min_hole_clearance":.18,
           "min_copper_edge_clearance":.50,"min_hole_to_hole":.25}
    cls={"name":"Default","clearance":.12,"track_width":.14,"diff_pair_width":.13,
         "diff_pair_gap":.19,"diff_pair_via_gap":.38,"via_diameter":.48,"via_drill":.25}
    enable = {name:"warning" for name in ("missing_courtyard","track_not_centered_on_via",
              "tuning_profile_track_geometries","footprint_filters_mismatch","footprint_type_mismatch")}
    pro={"board":{"design_settings":{"rules":rules,"rule_severities":enable,"drc_exclusions":[]}},
         "erc":{"rule_severities":{"single_global_label":"warning","four_way_junction":"warning",
                 "footprint_filter":"warning"}},
         "meta":{"filename":"M12.kicad_pro","version":1},
         "net_settings":{"classes":[cls],"meta":{"version":3}}}
    text(folder/"M12.kicad_pro",json.dumps(pro,indent=2)+"\n")
    text(folder/"fp-lib-table",'(fp_lib_table (version 7) (lib (name "M12") (type "KiCad") '
         '(uri "${KIPRJMOD}/M12.pretty") (options "") (descr "M12 study land patterns")))\n')
    text(folder/"M12.kicad_dru", '(version 1)\n(rule "Top serial traces"\n'
         '  (condition "A.Type == \'Track\' && A.NetName == \'PCIE_*\'")\n'
         '  (constraint track_width (min 0.13mm) (max 0.13mm)))\n'
         '(rule "Input rail separation trial"\n'
         '  (condition "A.NetName == \'VIN48\' || A.NetName == \'PROT48\'")\n'
         '  (constraint clearance (min 0.50mm)))\n')


def generate(folder):
    d=layout.build()
    folder.mkdir(exist_ok=True,parents=True)
    project(folder)
    links=schematic.generate(d,folder)
    text(folder/"M12.kicad_pcb",pcb(d,links,folder))
    write_csv(folder/"components.csv",[["reference","function","library_id","group","side","x_mm",
              "y_mm","width_mm","depth_mm","contacts"]]+[
              [p["ref"],p["value"],p["footprint"],p["group"],p["side"],p["x"],p["y"],
               p["w"],p["h"],len(p["pads"])] for p in d["components"]])
    write_csv(folder/"pins.csv",[["reference","pad","net","x_mm","y_mm"]]+[
              [p["ref"],*row[:4]] for p in d["components"] for row in p["pads"]])
    write_csv(folder/"paths.csv",[["pair","end","leg","near","far","ac_cap",
               "copper_mm","pad_center_gap_mm"]]+[
               [item["pair"],item["end"],r["name"],r["near"],r["far"],r["capacitor"],
                r["copper_mm"],r["pad_gap_mm"]] for item in d["pairs"] for r in item["legs"]])
    print("M12",len(d["components"]),"components,",len(d["net_counts"]),"nets,",
          sum(d["net_counts"].values()),"terminals,",len(d["vias"]),"vias,",
          len(d["traces"]),"segments,",len(d["zones"]),"planes.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination",type=Path)
    generate(parser.parse_args().destination)
