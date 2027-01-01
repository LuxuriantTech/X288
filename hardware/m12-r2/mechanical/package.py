"""M12 R2 package placement and thermal contact study in millimetres. No fabrication."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import dataclass, astuple, replace
from hashlib import sha256
import io
from itertools import combinations
import json
from math import hypot, isclose
from pathlib import Path

HERE=Path(__file__).resolve().parent
STEP=HERE/"M12-R2-package.step"
COLORS={"Mounting":"999999","Substrate":"656565","Interposer":"a8a8a8",
        "Compute":"303030","HBM":"787878","TIM":"cccccc","Plate":"e4e4e4"}


def require(test,reason):
    if not test:
        raise ValueError(reason)


@dataclass(frozen=True)
class Body:
    ref:str
    group:str
    x_mm:float
    y_mm:float
    z_min_mm:float
    width_mm:float
    depth_mm:float
    height_mm:float

    def bounds(self):
        return (self.x_mm-self.width_mm/2,self.y_mm-self.depth_mm/2,self.z_min_mm,
                self.x_mm+self.width_mm/2,self.y_mm+self.depth_mm/2,self.z_min_mm+self.height_mm)

    @property
    def area(self):
        return self.width_mm*self.depth_mm


def build():
    with (HERE.parent/"die"/"package.csv").open(encoding="utf-8-sig",newline="") as stream:
        rows=list(csv.DictReader(stream))
    specs={"substrate":("Substrate",4.1,2.6),"interposer":("Interposer",6.9,.5),
           "logic":("Compute",7.4,1.),"memory":("HBM",7.4,1.)}
    parts={}
    for row in rows:
        key=row["ref"]
        require(key not in parts,"Duplicate package reference")
        group,z,h=specs[row["kind"]]
        x,y,w,d=(float(row[k]) for k in ("x","y","width","depth"))
        part=Body(key,group,x,y,z,w,d,h)
        require(tuple(part.bounds()[i] for i in (0,1,3,4))==
                tuple(float(row[k]) for k in ("x_min","y_min","x_max","y_max")),"Inconsistent source bounds")
        parts[key]=part
    require(len(parts)==18,"Unexpected geometry file")
    parts["BGA"]=replace(parts["SUB"],ref="BGA",group="Mounting",z_min_mm=3.2,height_mm=.9)
    parts["JOIN"]=replace(parts["INT"],ref="JOIN",group="Mounting",z_min_mm=6.7,height_mm=.2)
    for part in list(parts.values()):
        if part.group in ("Compute","HBM"):
            key="TIM_"+part.ref
            parts[key]=replace(part,ref=key,group="TIM",z_min_mm=8.4,height_mm=.3)
    parts["PLATE"]=Body("PLATE","Plate",0,0,8.7,108,108,8)
    return list(parts.values())


def separation(a,b):
    u,v=a.bounds(),b.bounds()
    return tuple(max(u[i]-v[i+3],v[i]-u[i+3]) for i in range(3))


def overlap(a,b):
    u,v=a.bounds(),b.bounds()
    return max(0,min(u[3],v[3])-max(u[0],v[0]))*max(0,min(u[4],v[4])-max(u[1],v[1]))


def rim(inner,outer):
    a,b=inner.bounds(),outer.bounds()
    return min(a[0]-b[0],a[1]-b[1],b[3]-a[3],b[4]-a[4])


def prior():
    # R1 top interface rectangles. Retained independently of R2 to measure lost overlap.
    out={}
    for q in range(4):
        sx=1 if q&1 else -1
        sy=-1 if q&2 else 1
        out[f"Q{q}"]=Body("TQ"+str(q),"TIM",sx*11,sy*11,8.4,20,20,.3)
        for i,(x,y) in enumerate(((6.5,28),(19.5,28),(28,8))):
            key=f"H{3*q+i:02d}"
            out[key]=Body("T"+key,"TIM",sx*x,sy*y,8.4,12,12,.3)
    # Where the earlier assembly is present check all 16 contact outlines against it.
    for directory in ("X288-M12","m12"):
        source=HERE.parent.parent/directory/"mechanical"/"envelopes.csv"
        if source.is_file():
            with source.open(encoding="utf-8-sig",newline="") as stream:
                records={r["ref"]:r for r in csv.DictReader(stream)}
            for old in out.values():
                r=records["U1_"+old.ref]
                dims=tuple(float(r[k]) for k in ("x_mm","y_mm","z_min_mm","width_mm","depth_mm","height_mm"))
                require(dims==astuple(old)[2:],"R1 contact baseline changed")
    return out


def audit(parts):
    by={p.ref:p for p in parts}
    require(len(by)==len(parts)==37,"Incorrect body count")
    for p in parts:
        require(min(p.width_mm,p.depth_mm,p.height_mm)>0,"Empty solid")
    for key,expected in (("SUB",(0,0,100,100)),("INT",(0,0,74,70)),("PLATE",(0,0,108,108))):
        p=by[key]
        require((p.x_mm,p.y_mm,p.width_mm,p.depth_mm)==expected,"Envelope mismatch "+key)
    for a,b in combinations(parts,2):
        require(max(separation(a,b))>=-1e-8,"Collision "+a.ref+" "+b.ref)
    contacts=[]
    def face(lo,hi):
        a,b=by[lo],by[hi]
        require(abs(a.bounds()[5]-b.z_min_mm)<1e-8,"Broken vertical contact "+lo+" "+hi)
        require(overlap(a,b)==min(a.area,b.area),"Partial face contact "+lo+" "+hi)
        contacts.append((lo,hi))
    face("BGA","SUB")
    face("SUB","JOIN")
    face("JOIN","INT")
    dies=[p for p in parts if p.group in ("Compute","HBM")]
    require(Counter(p.group for p in dies)=={"Compute":4,"HBM":12},"Die count")
    old=prior()
    old_int=Body("INT","Interposer",0,0,6.9,70,70,.5)
    results=[]
    for p in dies:
        q=p.ref
        t=by["TIM_"+q]
        dim=(22,20) if p.group=="Compute" else (12,12)
        require((p.width_mm,p.depth_mm)==dim,"Die envelope "+q)
        require(t.area==p.area,"TIM area mismatch "+q)
        face("INT",q)
        face(q,t.ref)
        face(t.ref,"PLATE")
        results.append(dict(ref=q,r1_x_mm=old[q].x_mm,r1_y_mm=old[q].y_mm,
            r2_x_mm=p.x_mm,r2_y_mm=p.y_mm,r2_width_mm=p.width_mm,r2_depth_mm=p.depth_mm,
            r1_contact_overlap_mm2=overlap(p,old[q]),r2_contact_overlap_mm2=overlap(p,t),
            r1_uncovered_mm2=p.area-overlap(p,old[q]),r1_interposer_rim_mm=rim(p,old_int),
            r2_interposer_rim_mm=rim(p,by["INT"]),plate_rim_mm=rim(t,by["PLATE"])))
    sites=min(hypot(*(max(0,g) for g in separation(a,b)[:2])) for a,b in combinations(dies,2))
    min_rim=min(row["r2_interposer_rim_mm"] for row in results)
    require(min(sites,min_rim)>=1,"Interposer clearance below geometric target")
    old_area=sum(row["r1_contact_overlap_mm2"] for row in results)
    total=sum(p.area for p in dies)
    return dict(status="Package concept only. No PCB, manufacturing release or electrical qualification.",
                solids=len(parts),pairs_checked=len(parts)*(len(parts)-1)//2,intersections=0,
                verified_face_contacts=len(contacts),groups=dict(sorted(Counter(p.group for p in parts).items())),
                z_min_mm=3.2,z_max_mm=16.7,overall_mm=[108,108,13.5],minimum_die_gap_mm=sites,
                minimum_interposer_rim_mm=min_rim,minimum_plate_rim_mm=min(r["plate_rim_mm"] for r in results),
                r1_contact_overlap_mm2=old_area,r1_uncovered_mm2=total-old_area,
                r1_coverage_percent=round(100*old_area/total,5),r2_contact_area_mm2=total,
                r1_interposer_overhang_sites=[r["ref"] for r in results if r["r1_interposer_rim_mm"]<0],
                updated_TIM_sites=[r["ref"] for r in results if r["r1_uncovered_mm2"]>0],
                per_site=results)


def export(parts):
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorType
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TopLoc import TopLoc_Location
    from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    doc=TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    tool=XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    colors=XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    def name(label,title):
        TDataStd_Name.Set_s(label,TCollection_ExtendedString(title))
        return label
    root=name(tool.NewShape(),"X288_M12_R2_package")
    groups={}
    for p in parts:
        if p.group not in groups:
            leaf=name(tool.NewShape(),p.group)
            groups[p.group]=leaf
            name(tool.AddComponent(root,leaf,TopLoc_Location()),p.group)
        shape=BRepPrimAPI_MakeBox(gp_Pnt(*p.bounds()[:3]),p.width_mm,p.depth_mm,p.height_mm).Shape()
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
    raw=raw[:start]+("FILE_NAME('M12-R2-package.step','2027-01-01T00:00:00',('X288'),"
                     "('X288'),'OCCT','X288 M12 R2 package concept','NO FABRICATION');\n")+raw[end:]
    STEP.write_text(raw,encoding="ascii",newline="\n")


def imported(parts):
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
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
    while solids.More():
        shape=solids.Current()
        require(BRepCheck_Analyzer(shape).IsValid(),"Invalid imported solid")
        box=Bnd_Box()
        BRepBndLib.AddOptimal_s(shape,box,False,False)
        p=expected.pop(key(box.Get()))
        measures=GProp_GProps()
        BRepGProp.VolumeProperties_s(shape,measures)
        target=p.width_mm*p.depth_mm*p.height_mm
        require(isclose(measures.Mass(),target,abs_tol=1e-5,rel_tol=1e-8),"Volume mismatch "+p.ref)
        solids.Next()
    require(not expected,"Lost STEP solids")
    return dict(roots=1,subassemblies=len(COLORS),solid_names=len(parts),valid_solids=len(parts),
                matching_bounds_and_volumes=len(parts),
                step_sha256_lf=step_hash())


def step_hash():
    return sha256(STEP.read_bytes().replace(b"\r\n",b"\n")).hexdigest()


def table(rows):
    buf=io.StringIO()
    w=csv.writer(buf,lineterminator="\n")
    w.writerows(rows)
    return buf.getvalue()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check",action="store_true",help="Standard-library geometry and saved STEP digest check")
    mode.add_argument("--read-step",action="store_true",help="Use OCP to reread all solids and compare")
    mode.add_argument("--build",action="store_true",help="Create STEP and reports after live validation with OCP")
    args=parser.parse_args()
    parts=build()
    data=audit(parts)
    if args.build:
        export(parts)
    if args.check:
        # A digest verifies the distributed file against the prior validation record.
        # It cannot independently establish that a body in a new STEP is valid.
        record=json.loads((HERE/"results.json").read_text(encoding="utf-8"))["readback"]
        require(record["step_sha256_lf"]==step_hash(),"Saved STEP digest mismatch")
        require(record["valid_solids"]==record["matching_bounds_and_volumes"]==len(parts),"Body count mismatch")
        data["readback"]=record
    else:
        data["readback"]=imported(parts)
    compare=data["per_site"]
    files={"results.json":json.dumps(data,indent=2)+"\n",
           "bodies.csv":table([Body.__annotations__.keys(),*[astuple(p) for p in parts]]),
           "coverage.csv":table([compare[0].keys(),*[r.values() for r in compare]])}
    for name,value in files.items():
        path=HERE/name
        if args.build:
            path.write_text(value,encoding="utf-8",newline="\n")
        else:
            require(path.read_text(encoding="utf-8")==value,"Stale "+name)
    print("Geometry and saved digest verified" if args.check else "STEP bodies independently imported and verified")
    print(f"{len(parts)} bodies, {data['pairs_checked']} pairs, {data['verified_face_contacts']} contacts")


if __name__=="__main__":
    main()
