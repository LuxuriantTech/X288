"""Generate and inspect the hierarchical study GDS with KLayout 0.30.14."""
import argparse, json, re, hashlib, collections
from pathlib import Path
import klayout.db as k


def build(kit, source, out):
    kit=kit.resolve()
    layout=k.Layout()
    cfg=k.LEFDEFReaderConfiguration()
    cfg.lef_files=[str(kit/v) for v in ("sg13g2_tech.lef","sg13g2_stdcell.lef")]+[str(v) for v in sorted(kit.glob("*512x32*.lef"))]
    cfg.map_file=str(kit/"sg13g2.map")
    for option in ("produce_placement_blockages","produce_cell_outlines","produce_lef_labels","produce_lef_pins","produce_obstructions","produce_regions","produce_blockages","produce_labels","produce_fills","create_other_layers"):
        setattr(cfg,option,False)
    cfg.produce_via_geometry=True
    cfg.produce_special_routing=True
    cfg.produce_routing=True
    opt=k.LoadLayoutOptions()
    opt.lefdef_config=cfg
    layout.read(str(source),opt)
    top=layout.cell("m12_bank")
    assert top is not None and layout.dbu==0.001
    used=collections.Counter(obj.cell.name for obj in top.each_inst())
    libs=set()
    for path in [kit/"sg13g2_stdcell.gds",kit/"RM_IHPSG13_1P_512x32_c2_bm_bist.gds"]:
        ref=k.Layout()
        ref.read(str(path))
        assert ref.dbu==layout.dbu
        for primitive in ref.top_cells():
            name=primitive.name
            if name in used:
                dst=layout.cell(name)
                dst.clear()
                dst.copy_tree(primitive)
                libs.add(name)
    missing=[n for n in used if n.startswith(("RM_", "sg13g2_")) and n not in libs]
    if missing:raise ValueError(missing)
    opts=k.SaveLayoutOptions()
    opts.gds2_write_timestamps=False
    opts.gds2_max_cellname_length=128
    opts.select_cell(top.cell_index())
    layout.write(str(out),opts)
    print("Physical library masters",len(libs),"instances",sum(used[n] for n in libs))
    return inspect(out)


def inspect(path):
    a=k.Layout()
    a.read(str(path))
    t=a.top_cell()
    assert t.name == "m12_bank" and a.dbu==.001
    counts=collections.Counter(obj.cell.name for obj in t.each_inst())
    blocks=[obj for obj in t.each_inst() if obj.cell.name.startswith("RM_IHP")]
    assert len(blocks)==1 and all(not obj.cell.is_empty() and obj.cell.child_cells()>0 for obj in blocks)
    assert not any(i.cell.is_empty() for i in t.each_inst()),"empty physical master"
    via4=a.layer(66,0)
    stacks={n:c for n,c in counts.items() if n.startswith("VIA_via4_5_2810_")}
    assert stacks and all(a.cell(n).shapes(via4).size()==18 for n in stacks)
    data=dict(power_arrays=sum(stacks.values()),cells=a.cells(),instances=sum(counts.values()),top=t.name,dbu=a.dbu,
              macros=sorted([[obj.cell.name,str(obj.trans)] for obj in blocks]),
              standard_cells=sum(v for n,v in counts.items() if n.startswith("sg13g2_")),
              top_shapes={str(a.get_info(i)):t.shapes(i).size() for i in a.layer_indices() if not t.shapes(i).is_empty()})
    return data


if __name__=="__main__":
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument("platform",type=Path)
    arg.add_argument("source_def",type=Path)
    arg.add_argument("output_gds",type=Path)
    args=arg.parse_args()
    target=args.output_gds
    result=build(args.platform,args.source_def,target)
    target.with_suffix(".json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf-8",newline="\n")
    print("Macros",len(result["macros"]),"cells",result["standard_cells"])
