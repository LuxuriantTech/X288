"""Export named STEP solids, then import each to audit geometry. Install cadquery-ocp-novtk 7.9.3.1.1."""

from collections import Counter
import json
from OCP.STEPControl import STEPControl_Reader, STEPControl_Writer, STEPControl_AsIs
from OCP.StepBasic import StepBasic_Product
from OCP.TCollection import TCollection_HAsciiString
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.gp import gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from geometry import build, SPECS, test, HERE


def bbox(shape):
    bb = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, bb, False, False)
    return bb.Get()


def digest(bounds):
    return tuple(round(t, 5) for t in bounds)


def run(name):
    parts = build(name)
    test(name, parts)
    path = HERE / ("X288-" + name + "-Concept.step")
    w = STEPControl_Writer()
    for part in parts:
        u = part.bounds()
        shape = BRepPrimAPI_MakeBox(gp_Pnt(*u[:3]), *u_size(part)).Shape()
        assert BRepCheck_Analyzer(shape).IsValid()
        assert w.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone
    model = w.Model()
    products = [
        model.Value(i)
        for i in range(1, model.NbEntities() + 1)
        if isinstance(model.Value(i), StepBasic_Product)
    ]
    for prod, part in zip(products, parts, strict=True):
        ident = TCollection_HAsciiString(name + "_" + part.ref)
        prod.SetId(ident)
        prod.SetName(ident)
        prod.SetDescription(TCollection_HAsciiString(part.role))
    assert w.Write(str(path)) == IFSelect_RetDone
    # Redact automatically produced workstation metadata.
    txt = path.read_text(encoding="ascii")
    start = txt.index("FILE_NAME(")
    end = txt.index("FILE_SCHEMA(", start)
    txt = (
        txt[:start]
        + "FILE_NAME('"
        + path.name
        + "','2027-01-01T00:00:00',('X288'),('X288'),'OCCT','X288 mechanical study','NO FABRICATION');\n"
        + txt[end:]
    )
    path.write_text(txt, encoding="ascii", newline="\n")
    reader = STEPControl_Reader()
    assert reader.ReadFile(str(path)) == IFSelect_RetDone
    assert reader.TransferRoots() == len(parts)
    found = []
    for i, part in enumerate(parts, 1):
        shape = reader.Shape(i)
        assert BRepCheck_Analyzer(shape).IsValid()
        assert digest(bbox(shape)) == digest(part.bounds()), part.ref
        ex = TopExp_Explorer(shape, TopAbs_SOLID)
        while ex.More():
            found.append(digest(bbox(ex.Current())))
            ex.Next()
    assert Counter(found) == Counter(digest(p.bounds()) for p in parts)
    return dict(
        valid_solids=len(found),
        root_boxes_matching=len(parts),
        named_products=len(products),
        units="millimetres",
    )


def u_size(p):
    return (p.width, p.depth, p.height)


if __name__ == "__main__":
    result = {name: run(name) for name in SPECS}
    (HERE / "step-check.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="ascii", newline="\n"
    )
    print(result)
