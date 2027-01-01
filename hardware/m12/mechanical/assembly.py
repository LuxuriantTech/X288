"""Build and independently read back the M12 carrier concept. No production geometry."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import dataclass, astuple
from hashlib import sha256
import io
from itertools import combinations
import json
from math import hypot, pi, isclose
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
STEP = HERE / "M12-integrated.step"
EPS = 1e-6
# Allocation heights measured outwards from the component-side board face.
HEIGHT = {
    "POL_3RAIL_MODEL": 6, "BULK_TBD": 2, "AC_VALUE_TBD": .4, "PULLUP_TBD": .8,
    "LINK_X4_MODEL": 9, "IBC_12V_MODEL": 10, "PCIE6_X16_MODEL": 9,
    "BOOT_STORE_MODEL": 2, "DEBUG_MODEL": 7, "48V_ENTRY_MODEL": 10,
    "FUSED_HOTSWAP_MODEL": 8, "FUSED_AUX_3V3_MODEL": 6, "SUPERVISOR_MODEL": 6,
}
# Display colours only. Each part belongs to one named STEP subassembly.
COLORS = {
    "Carrier":"215850", "Package":"444751", "Logic":"4E92B9", "HBM":"C59F58",
    "Thermal":"A6B4BF", "Interface":"8C9AA5", "Rear_POL":"40566B",
    "Connectors":"91754A", "Control":"354358", "Power":"48526A", "Passives":"AA9D87",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Body:
    ref: str
    group: str
    x_mm: float
    y_mm: float
    z_min_mm: float
    width_mm: float
    depth_mm: float
    height_mm: float
    description: str

    def bounds(self):
        return (self.x_mm-self.width_mm/2, self.y_mm-self.depth_mm/2, self.z_min_mm,
                self.x_mm+self.width_mm/2, self.y_mm+self.depth_mm/2, self.z_min_mm+self.height_mm)


def dimensions():
    board = runpy.run_path(str(BASE/"board"/"layout.py"))["build"]()
    # The die study distributes an exact copy of the original M12 package reservations.
    csv_file = BASE/"die"/"M12-zones.csv"
    with csv_file.open(encoding="utf-8-sig", newline="") as stream:
        zones = {r["ref"]: r for r in csv.DictReader(stream)}
    for reference in (BASE/"memory", BASE.parent/"memory", BASE.parent/"X288-Memory"):
        source = reference/"mechanical"/"M12-zones.csv"
        if source.exists():
            with source.open(encoding="utf-8-sig", newline="") as stream:
                require(zones == {r["ref"]:r for r in csv.DictReader(stream)}, "Package source mismatch")
    pcb = zones["PCB"]
    w,d,t = (float(pcb[k]) for k in ("width","depth","height"))
    require((w,d,t)==(180,240,3.2), "Reconcile carrier outline with KiCad")
    parts = [Body("PCB","Carrier",0,0,0,w,d,t,"Board with eight mounting cut-outs")]
    package_groups = {"mount":"Package","substrate":"Package","interposer":"Package",
                      "logic":"Logic","memory":"HBM","interface":"Interface","cooler":"Thermal"}
    for r in zones.values():
        if r["kind"] in package_groups:
            dims = [float(r[k]) for k in ("x","y","bottom","width","depth","height")]
            parts.append(Body("U1_"+r["ref"],package_groups[r["kind"]],*dims,r["role"]))
    group = {"Rail bypass":"Passives", "Series coupling":"Passives",
             "Vertical conversion":"Rear_POL", "Host connector":"Connectors",
             "Peer connectors":"Connectors", "Boot and test":"Control",
             "Power entry":"Power", "Intermediate bus":"Power", "Monitoring":"Control"}
    refs = {}
    for c in board["components"]:
        ref = c["ref"]
        require(ref not in refs, "Duplicate component "+ref)
        refs[ref] = c
        x,y = c["x"],-c["y"]  # board source has +Y south, part file has +Y north
        if ref=="U1":
            sub = next(p for p in parts if p.ref=="U1_SUB")
            require((x,y,c["w"],c["h"],c["side"]) == (sub.x_mm,sub.y_mm,sub.width_mm,sub.depth_mm,"F"),
                    "U1 mismatch")
            continue
        rear = c["side"]=="B"
        require(rear == (c["value"]=="POL_3RAIL_MODEL"), "Unexpected back face")
        h = HEIGHT[c["value"]]
        g = "Passives" if c["value"]=="PULLUP_TBD" else group[c["group"]]
        parts.append(Body(ref,g,x,y,-h if rear else t,c["w"],c["h"],h,c["value"]))
        if rear:
            parts.append(Body("TIM_"+ref,"Interface",x,y,-h-.4,c["w"],c["h"],.4,"Rear interface allocation"))
    parts.append(Body("REAR_PLATE","Thermal",0,0,-12.4,96,96,6,"Backside cooling envelope only"))
    holes = [(x,-y,diam) for x,y,diam in board["fixings"]]
    require(len(holes)==8 and len(set(holes))==8, "Unexpected mounting pattern")
    return parts,holes,refs


def gaps(a,b):
    u,v = a.bounds(),b.bounds()
    return tuple(max(u[i]-v[i+3],v[i]-u[i+3]) for i in range(3))


def plane_gap(a,b):
    x,y,_ = gaps(a,b)
    return hypot(max(x,0), max(y,0))


def audit(parts,holes,refs):
    by = {p.ref:p for p in parts}
    require(len(by)==len(parts),"Duplicate solid names")
    pcb = by["PCB"]
    xmin,ymin,_,xmax,ymax,top = pcb.bounds()
    for p in parts:
        a,b,_,c,d,_ = p.bounds()
        require(min(p.width_mm,p.depth_mm,p.height_mm)>0,"Empty part "+p.ref)
        require(a>=xmin and b>=ymin and c<=xmax and d<=ymax,"Overhang "+p.ref)
    for a,b in combinations(parts,2):
        require(max(gaps(a,b))>=-EPS, f"Solid intersection {a.ref} {b.ref}")

    # Confirm the complete chain of assumed face contacts, avoiding any floating plates.
    contacts = []
    def contact(lo,hi):
        a,b=by[lo],by[hi]
        gx,gy,_=gaps(a,b)
        require(abs(a.bounds()[5]-b.z_min_mm)<EPS and max(gx,gy)<-EPS, f"Wrong contact {lo} {hi}")
        require(abs(a.x_mm-b.x_mm)<=abs(a.width_mm-b.width_mm)/2+EPS and
                abs(a.y_mm-b.y_mm)<=abs(a.depth_mm-b.depth_mm)/2+EPS, f"Partial contact {lo} {hi}")
        contacts.append((lo,hi))
    chain=["PCB","U1_BGA","U1_SUB","U1_JOIN","U1_INT"]
    for a,b in zip(chain,chain[1:]):
        contact(a,b)
    dies = [p for p in parts if p.group in ("Logic","HBM")]
    require(Counter(p.group for p in dies)=={"Logic":4,"HBM":12},"Incorrect die count")
    for p in dies:
        pad = "U1_T"+p.ref[3:]
        contact("U1_INT",p.ref)
        contact(p.ref,pad)
        contact(pad,"U1_PLATE")
    front=[by[r] for r,c in refs.items() if c["side"]=="F" and r!="U1"]
    rear=[by[r] for r,c in refs.items() if c["side"]=="B"]
    require(len(rear)==16,"Incorrect POL count")
    for p in front:
        contact("PCB",p.ref)
    for p in rear:
        contact(p.ref,"PCB")
        contact("TIM_"+p.ref,p.ref)
        contact("REAR_PLATE","TIM_"+p.ref)
    # Clearance cylinders run the full height. Keep-outs are not additional solid material.
    hole_checks=[]
    for x,y,diam in holes:
        axis_edge=min(x-xmin,xmax-x,y-ymin,ymax-y)
        near,name=min((hypot(max(abs(p.x_mm-x)-p.width_mm/2,0),max(abs(p.y_mm-y)-p.depth_mm/2,0)),
                       p.ref) for p in parts if p.ref!="PCB")
        require(min(axis_edge,near)>=5 and 0<diam<10,"Mounting reserve conflict")
        hole_checks.append(dict(x_mm=x,y_mm=y,bore_mm=diam,bore_edge_to_outline_mm=axis_edge-diam/2,
                                nearest=name,axis_to_nearest_mm=round(near,5),
                                clearance_from_10mm_keepout_mm=round(near-5,5)))
    for a,b in combinations(holes,2):
        require(hypot(a[0]-b[0],a[1]-b[1])>=10,"Mounting reserves collide")
    def nearest(pairs):
        g,a,b=min((plane_gap(a,b),a.ref,b.ref) for a,b in pairs)
        return {"gap_mm":round(g,5),"refs":[a,b]}
    component_pairs=list(combinations(front+[by["U1_BGA"]],2))+list(combinations(rear,2))
    def conflicts(pairs):
        return [[a.ref,b.ref] for a,b in pairs if max(gaps(a,b)[:2])<.4-EPS]
    inflated=conflicts(component_pairs)
    with (HERE/"initial-spacing.csv").open(encoding="utf-8-sig",newline="") as stream:
        rows=list(csv.reader(stream))[1:]
    first=[Body(r[0],r[1],*map(float,r[2:8]),r[8]) for r in rows]
    original=conflicts(combinations(first,2))
    require(len(first)==59 and len(original)==34,"Initial review sample mismatch")
    changes={}
    for kind in ("AC_VALUE_TBD","PULLUP_TBD"):
        old=[p for p in first if p.description==kind]
        new=[by[p.ref] for p in old]
        changes[kind]=dict(count=len(old),initial_gap_mm=nearest(combinations(old,2))["gap_mm"],
                           revised_gap_mm=nearest(combinations(new,2))["gap_mm"],
                           initial_conflicts=len(conflicts(combinations(old,2))),
                           revised_conflicts=len(conflicts(combinations(new,2))))
    zmin,zmax=min(p.z_min_mm for p in parts),max(p.bounds()[5] for p in parts)
    data=json.loads((BASE/"engineering"/"screen.json").read_text(encoding="utf-8-sig"))
    case=data["cases"]["stretch"]
    return dict(status="Concept geometry only. Do not manufacture, connect or energize.",
                electrical_references=len(refs),front_references=len(front)+1,rear_references=len(rear),
                solid_count=len(parts),groups=dict(sorted(Counter(p.group for p in parts).items())),
                pair_checks=len(parts)*(len(parts)-1)//2,positive_volume_intersections=0,
                verified_face_contacts=len(contacts),mounting_checks=hole_checks,
                min_component_gap=nearest(component_pairs),min_rear_gap=nearest(combinations(rear,2)),
                min_die_gap=nearest(combinations(dies,2)),
                top_plate_to_other_front_parts=nearest((by["U1_PLATE"],p) for p in front),
                min_rear_plate_overhang_mm=round(min(min(48-abs(p.x_mm)-p.width_mm/2,
                                                          48-abs(p.y_mm)-p.depth_mm/2) for p in rear),5),
                z_min_mm=zmin,z_max_mm=zmax,overall_mm=[180,240,round(zmax-zmin,5)],
                nominal_face_to_face_PCB_mm=top,
                rear_space_shortfall_at_10mm_allowance_mm=round(-zmin-10,5),
                spacing_comparison=changes,initial_affected_pairs=original,
                pairs_in_conflict_with_0p20mm_per_edge_growth=inflated,
                thermal_stretch_W={"package":case["package_W"],"backside_conversion":case["converters_loss_W"],
                    "remaining_nonpackage_load":round(case["entry_W"]-case["package_W"]-case["converters_loss_W"],6)},
                board_volume_mm3=round(pcb.width_mm*pcb.depth_mm*top-
                                       sum(pi*(d/2)**2*top for x,y,d in holes),6))

def export(parts,holes):
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorType
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TopLoc import TopLoc_Location
    from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.gp import gp_Pnt, gp_Dir, gp_Ax2

    doc=TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    tool=XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    colors=XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    def name(label,title):
        TDataStd_Name.Set_s(label,TCollection_ExtendedString(title))
        return label
    root=name(tool.NewShape(),"X288_M12_concept")
    groups={}
    for p in parts:
        if p.group not in groups:
            leaf=name(tool.NewShape(),p.group)
            groups[p.group]=leaf
            name(tool.AddComponent(root,leaf,TopLoc_Location()),p.group)
        shape=BRepPrimAPI_MakeBox(gp_Pnt(*p.bounds()[:3]),p.width_mm,p.depth_mm,p.height_mm).Shape()
        if p.ref=="PCB":
            for x,y,d in holes:
                bore=BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x,y,-1),gp_Dir(0,0,1)),d/2,p.height_mm+2)
                cut=BRepAlgoAPI_Cut(shape,bore.Shape())
                require(cut.IsDone(),"Unable to cut mounting bore")
                shape=cut.Shape()
        label=name(tool.AddShape(shape,False),p.ref)
        rgb=tuple(b/255. for b in bytes.fromhex(COLORS[p.group]))
        colors.SetColor(label,Quantity_Color(*rgb,Quantity_TOC_sRGB),XCAFDoc_ColorType.XCAFDoc_ColorGen)
        name(tool.AddComponent(groups[p.group],label,TopLoc_Location()),p.ref)
    tool.UpdateAssemblies()
    writer=STEPCAFControl_Writer()
    writer.SetColorMode(True)
    writer.SetNameMode(True)
    require(writer.Transfer(doc),"STEP export failed")
    require(writer.Write(str(STEP))==IFSelect_RetDone,"STEP save failed")
    raw=STEP.read_text(encoding="ascii")
    # Use a fixed archival header for repeatable output and remove workstation metadata.
    start,end=raw.index("FILE_NAME("),raw.index("FILE_SCHEMA(")
    raw=raw[:start]+("FILE_NAME('M12-integrated.step','2027-01-01T00:00:00',('X288'),"
                     "('X288'),'OCCT','X288 M12 mechanical concept','NO FABRICATION');\n")+raw[end:]
    STEP.write_text(raw,encoding="ascii",newline="\n")


def imported(parts,holes,volume):
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TopAbs import TopAbs_SOLID,TopAbs_FACE
    from OCP.TopoDS import TopoDS
    from OCP.TopExp import TopExp_Explorer
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.StepBasic import StepBasic_Product

    def key(bounds):
        return tuple(round(v,5) for v in bounds)

    expected={key(p.bounds()):p for p in parts}
    require(len(expected)==len(parts),"Repeated part bounds")
    reader=STEPControl_Reader()
    require(reader.ReadFile(str(STEP))==IFSelect_RetDone,"Unable to read STEP")
    require(reader.TransferRoots()==1,"Expected a single assembly root")
    model=reader.StepModel()
    names=Counter()
    for i in range(1,model.NbEntities()+1):
        obj=model.Value(i)
        if isinstance(obj,StepBasic_Product):
            names[obj.Name().ToCString()]+=1
    require(all(names[p.ref]==1 for p in parts),"Missing or duplicate product name")
    require(all(names[group]==1 for group in COLORS),"Missing group name")
    solids=TopExp_Explorer(reader.OneShape(),TopAbs_SOLID)
    bores=[]
    while solids.More():
        shape=solids.Current()
        require(BRepCheck_Analyzer(shape).IsValid(),"Invalid imported solid")
        box=Bnd_Box()
        BRepBndLib.AddOptimal_s(shape,box,False,False)
        p=expected.pop(key(box.Get()))
        measures=GProp_GProps()
        BRepGProp.VolumeProperties_s(shape,measures)
        target=volume if p.ref=="PCB" else p.width_mm*p.depth_mm*p.height_mm
        require(isclose(measures.Mass(),target,abs_tol=1e-5,rel_tol=1e-8),"Volume mismatch "+p.ref)
        if p.ref=="PCB":
            faces=TopExp_Explorer(shape,TopAbs_FACE)
            while faces.More():
                surface=BRepAdaptor_Surface(TopoDS.Face_s(faces.Current()))
                if surface.GetType()==GeomAbs_Cylinder:
                    cylinder=surface.Cylinder()
                    centre=cylinder.Location()
                    require(abs(abs(cylinder.Axis().Direction().Z())-1)<EPS,"Bore tilted")
                    bores.append(key((centre.X(),centre.Y(),cylinder.Radius()*2)))
                faces.Next()
        solids.Next()
    require(not expected,"Lost STEP solids")
    require(Counter(bores)==Counter(key(h) for h in holes),"Cut-out mismatch")
    return dict(roots=1,subassemblies=len(COLORS),solid_names=len(parts),valid_solids=len(parts),
                matching_bounds_and_volumes=len(parts),matching_vertical_bores=len(bores),
                step_sha256=sha256(STEP.read_bytes()).hexdigest())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="Recompute and read the STEP without writing files")
    args=parser.parse_args()
    parts,holes,refs=dimensions()
    report=audit(parts,holes,refs)
    buf=io.StringIO()
    rows=csv.writer(buf,lineterminator="\n")
    rows.writerow(Body.__annotations__.keys())
    rows.writerows(astuple(p) for p in parts)
    if not args.check:
        export(parts,holes)
    report["step_readback"]=imported(parts,holes,report["board_volume_mm3"])
    outputs={"assembly.json":json.dumps(report,indent=2)+"\n","envelopes.csv":buf.getvalue()}
    for filename,content in outputs.items():
        path=HERE/filename
        if args.check:
            require(path.read_text(encoding="utf-8")==content,"Stale "+filename)
        else:
            path.write_text(content,encoding="utf-8",newline="\n")
    print(json.dumps(report["step_readback"],indent=2))


if __name__=="__main__":
    main()
