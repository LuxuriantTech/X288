"""Recompute the four HBM placements, check every artifact and run the test suite."""
import argparse
import json
from pathlib import Path
import unittest
import geometry as g
import routing as r
from drawing import figure

ROOT = Path(__file__).resolve().parent


def evaluate():
    data = g.load()
    variants = {k:r.solve(g.layout(data,m),data,k=="r2") for k,m in g.optimize().items()}
    reference = variants["r2"]
    for p in variants.values():
        p["delta_from_r2_um"] = {key:p[key]-reference[key] for key in
            ("max_route_um","max_centre_L1_um","minimum_corridor_gap_um","min_memory_rim_um",
             "H2_residual_um","common_residual_um")}
        offset = p["stacks"][1]["stack_offset_um"]
        p["H1_options"] = dict(rim_with_original_assignment_um=1500-abs(offset-18*r.PITCH),
                              best_rim_fixed_logic_no_spare_um=1500-abs(offset-20*r.PITCH),
                              minimum_relative_columns=(offset-1200+r.PITCH-1)//r.PITCH)
    return dict(study="X288 M12 R3 HBM planar geometry",units="um",physical_signoff=False,
                reference="M12 R2",primary="minimum_common",
                blockers=["Supplier pin mapping and lane permutations", "Production PHY, controller and IO halos",
                          "Pad, via and interposer process rules", "Power, ground and return planes",
                          "Signal integrity, timing and coupled package analysis", "Qualified layout and manufacturing checks"],
                assumptions=dict(extra_end_um=g.END,phy_width_um=9000,controller_depth_um=600,
                                 stack_rim_um=300,spare_columns_per_end=2,grid=[200,40],pitch_um=r.PITCH,
                                 trace_um=r.WIDTH,via_um=r.VIA,pad_um=r.PAD,required_space_um=r.GAP,
                                 offsets_um=r.OFFSETS,signal_layers=4),
                variants=variants)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write",action="store_true",help="Regenerate compact results before testing")
    parser.add_argument("--expand",type=Path,help="Create this new directory with all routes and sites")
    parser.add_argument("--variant",choices=g.optimize().keys(),default="minimum_common")
    args = parser.parse_args()
    study = evaluate()
    for name,value in (("results.json",json.dumps(study,indent=2)+"\n"),("comparison.svg",figure(study))):
        target = ROOT/name
        if args.write:
            target.write_text(value,encoding="utf-8",newline="\n")
        g.require(target.read_text(encoding="utf-8")==value, "Stale artifact "+name)
    from stream import verify_digest
    verify_digest(study['variants']['minimum_common'])
    import test_hbm
    suite = unittest.defaultTestLoader.loadTestsFromModule(test_hbm)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit(1)
    if args.expand:
        r.expand(study["variants"][args.variant],args.expand)
    print("HBM geometry and GDS digest OK | 4 variants | 12 stacks, 30,720 paths each | no sign-off")


if __name__=="__main__":
    main()
