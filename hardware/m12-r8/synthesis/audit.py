"""Offline cross-checks of the archived Yosys netlist and two OpenROAD placements."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRAM = "RM_IHPSG13_1P_512x32_c2_bm_bist"
CORE = "m12_core"
TOP = "m12_transformer"
EXPECTED = {TOP: 1, CORE: 256, "m12_bf16_mac": 256, "m12_bank": 32,
            "m12_quant": 64, "m12_array": 1, "m12_math": 8, "m12_dma": 1}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sources():
    return [ROOT / s for s in (
        "reference/m12_bf16_mac.v", "reference/m12_core.v", "reference/m12_array.sv",
        f"memory/models/{SRAM}.v", "memory/m12_bank.v", "math/m12_math.sv",
        "rtl/m12_quant.sv", "rtl/m12_dma.sv", "rtl/m12_transformer.sv",
        "synthesis/map.ys", "synthesis/core.tcl", "synthesis/top.tcl",
        "synthesis/legal.tcl", "synthesis/check.tcl")]


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def dump(p, data):
    p.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read(p):
    return json.loads(p.read_bytes())


def mapping(out, sizes, units=8):
    stats = read(out / "counts.json")
    mods = {k.lstrip("\\"): v for k, v in stats["modules"].items()}
    require(set(mods) == set(EXPECTED), "unexpected modules")
    verilog = gzip.decompress((out / "mapped.v.gz").read_bytes()).decode()
    bodies = re.findall(r"(?ms)^module (\w+)\(.*?;\n(.*?)^endmodule", verilog)
    require(Counter(k for k, _ in bodies) == Counter(mods.keys()), "missing or duplicate netlist module")
    library = {k: Decimal(v) for k, v in sizes["liberty_um2"].items()}
    require(all(k.startswith("sg13g2_") for k in library), "non-standard cell")
    for module, body in bodies:
        inst = Counter(re.findall(r"(?m)^  (\w+) +\S+ +\($", body))
        m = mods[module]
        require(inst == m["num_cells_by_type"] and sum(inst.values()) == m["num_cells"], module + " netlist count")
        require(m["num_memories"] == m["num_processes"] == 0, module + " incomplete mapping")
        require(set(inst) <= set(mods) | set(library) | {SRAM}, module + " unknown leaf")
        area = sum(library[k]*n for k,n in inst.items() if k in library)
        require(area == Decimal(str(m["area"])), module + " local area")
    def expand(start, stop=None):
        instances, leaves = Counter(), Counter()
        def visit(key, mult, stack):
            if key == stop or key not in mods:
                leaves[key] += mult
                return
            require(key not in stack, "recursive hierarchy")
            instances[key] += mult
            for child, count in mods[key]["num_cells_by_type"].items():
                visit(child, mult*count, stack | {key})
        visit(start, 1, set())
        return instances, leaves
    modules, flat = expand(TOP)
    require(modules == dict(EXPECTED, m12_math=units) and flat[SRAM] == 32, "integrated design multiplicities")
    design = stats["design"]
    require(flat == design["num_cells_by_type"] and sum(flat.values()) == design["num_cells"], "flat totals")
    area = sum(library[k]*n for k,n in flat.items() if k != SRAM)
    require(area == Decimal(str(design["area"])), "total Liberty area")
    return flat, area, expand(CORE)[1], expand(TOP, CORE)[1]


def single_script():
    base = (HERE / "map.ys").read_text().split("blackbox m12_core")[0]
    return base.replace("hierarchy -check -top m12_transformer\n",
                        "hierarchy -check -top m12_transformer -chparam PARALLEL 0\n")


def compare(out, single, summary):
    require((single/"single.ys").read_text() == single_script(), "single-unit parameterization")
    require(read(single/"inputs.json") == read(out/"inputs.json"), "comparison uses different input files")
    sizes = read(single/"areas.json")
    shared = read(out/"areas.json")["liberty_um2"]
    require(all(shared[k] == v for k,v in sizes["liberty_um2"].items() if k in shared), "library mismatch")
    flat, area, _, _ = mapping(single, sizes, units=1)
    one = {"sram_macros": flat[SRAM], "stdcells": sum(flat.values()) - flat[SRAM],
           "flipflops": flat["sg13g2_dfrbpq_1"], "stdcell_liberty_um2": float(area),
           "stdcell_plus_sram_um2": float(area + Decimal(str(summary["sram_lef_um2"])))}
    eight = {k:summary[k] for k in one}
    delta = {k:round(eight[k]-one[k], 4) for k in one}
    return {"PARALLEL_0":one, "PARALLEL_1":eight, "eight_minus_one":delta}


def placement(out, tag, expect, sizes):
    text = gzip.decompress((out / (tag + ".def.gz")).read_bytes()).decode()
    die = [int(x) for x in re.search(r"DIEAREA \( 0 0 \) \( (\d+) (\d+) \)", text).groups()]
    tile = tag == "core"
    name, pins = (CORE, 84) if tile else (TOP, 75)
    require("DESIGN " + name + " ;" in text and "UNITS DISTANCE MICRONS 1000 ;" in text, tag + " header")
    require(die == ([453120,453600] if tile else [9100800,8096760]), tag + " die")
    require(f"PINS {pins} ;" in text and text.endswith("END DESIGN\n"), tag + " pins")
    rows = defaultdict(list)
    for x,y,orient,n in re.findall(r"(?m)^ROW \S+ CoreSite (\d+) (\d+) (N|FS) DO (\d+) BY 1 STEP 480 0 ;", text):
        rows[int(y)].append((int(x), int(x)+int(n)*480, orient))
    occupied, shapes, names, actual = defaultdict(list), [], set(), Counter()
    count, body = re.search(r"(?s)\nCOMPONENTS (\d+) ;\n(.*?)END COMPONENTS", text).groups()
    require(int(count) == sum(expect.values()), tag + " component count")
    for line in body.splitlines():
        _, inst, typ, _, state, _, xx, yy, _, orient, _ = line.split()
        require(inst not in names, "duplicate DEF component")
        names.add(inst)
        actual[typ] += 1
        x,y = int(xx),int(yy)
        w,h = sizes[typ]
        require(x >= 0 and y >= 0 and x+w <= die[0] and y+h <= die[1], inst + " outside die")
        if typ in (CORE,SRAM):
            require(state == "FIXED" and orient == "N", inst + " macro status")
            i = list(map(int,re.findall(r"\d+",inst)))
            if typ == CORE:
                island,lane = i
                col = lane if island%2 == 0 else 17-lane
                dx,dy = 23040,22680
            else:
                island, = i
                col,dx,dy = 8+island%2,41280,154980
            require((x,y) == (57600 + col*499200 + dx, 56700 + island//2*498960 + dy), inst + " grid")
            for row in range(y-7560, y+h+7560, 3780):
                occupied[row].append((x-7680,x+w+7680))
        else:
            require(state=="PLACED" and h==3780 and w%480==0 and x%480==0, inst + " site")
            require(any(a<=x and x+w<=b and orient in (o, "FN" if o=="N" else "S")
                        for a,b,o in rows[y]), inst + " cut-row bounds")
            occupied[y].append((x,x+w))
        shapes.append((typ, x, y, w, h))
    require(actual == expect, tag + " DEF/netlist mismatch")
    for spans in occupied.values():
        spans.sort()
        require(all(a[1] <= b[0] for a,b in zip(spans, spans[1:])), tag + " overlap or macro halo violation")
    return {"die_um": [x/1000 for x in die], "pins": pins, "components": len(names),
            "movable": len(names)-actual[CORE]-actual[SRAM], "rows": sum(map(len,rows.values())),
            "occupied_um2": sum(w*h for _,_,_,w,h in shapes)/1e6}, shapes


def inspect(out):
    require(read(out/"inputs.json") == {p.relative_to(ROOT).as_posix():digest(p) for p in sources()},
            "source or flow fingerprint mismatch")
    report = (out/"flow.txt").read_text()
    for line in ["Found and reported 0 problems.", "Placed 256 core tiles and 32 SRAMs", "Top placement checked"]:
        require(line in report,line)
    require("[ERROR" not in report and re.search(r"Total Placement Failures:\s+0\b", report), "failed placement")
    sizes = read(out/"areas.json")
    flat, area, core, shell = mapping(out,sizes)
    dims = sizes["size_nm"]
    require(dims[SRAM] == [416640,191340], "SRAM geometry")
    lef = (out/"core.lef").read_text()
    require("MACRO m12_core" in lef and "SIZE 453.12 BY 453.6 ;" in lef and lef.count("  PIN ")==84, "core abstract")
    dims[CORE] = [453120,453600]
    tile,_ = placement(out,"core",core,dims)
    top,shapes = placement(out,"top",shell,dims)
    ram = Decimal(dims[SRAM][0]*dims[SRAM][1]*flat[SRAM])/1000000
    return {"modules": EXPECTED, "leaf_instances": sum(flat.values()), "sram_macros": flat[SRAM],
            "stdcells": sum(flat.values())-flat[SRAM], "flipflops": flat["sg13g2_dfrbpq_1"],
            "stdcell_liberty_um2": float(area), "sram_lef_um2": float(ram),
            "stdcell_plus_sram_um2": float(area+ram), "core_master": tile, "top": top}, shapes


def draw(summary, shapes):
    """Project DEF rectangles and aggregate non-macro centres into 20-micron bins."""
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1040 1000" width="1040" height="1000">',
           '<title>R8 hierarchical placement, 256 core tiles and 32 SRAMs</title>',
           '<rect width="1040" height="1000" fill="white"/>',
           '<g fill="#111" font-family="Arial, Helvetica, sans-serif">',
           '<text x="64" y="39" font-size="24" font-weight="bold">X288 M12 R8    /    Transformer placement</text>',
           '<text x="64" y="66" font-size="15">9.1008 × 8.09676 mm outline    /    OpenROAD detailed placement    /    Unrouted</text>',
           '<g transform="translate(64 901) scale(0.1 -0.1)">',
           '<rect width="9100.8" height="8096.76" fill="white" stroke="#111" stroke-width="12"/>']
    bins = Counter()
    for typ,x,y,w,h in shapes:
        if typ in (SRAM,CORE):
            style = 'fill="#111"' if typ == SRAM else 'fill="#ddd" stroke="#666" stroke-width="5"'
            svg.append(f'<rect x="{x/1000:g}" y="{y/1000:g}" width="{w/1000:g}" height="{h/1000:g}" {style}/>')
        else:
            bins[((x+w//2)//20000,(y+h//2)//20000)] += 1
    for level, shade in enumerate(("#a4a4a4","#787878","#4a4a4a","#222")):
        path = "".join(f"M{x*20} {y*20}h20v20h-20z" for (x,y),n in sorted(bins.items())
                       if min(3,(n-1)//4)==level)
        if path:
            svg.append(f'<path fill="{shade}" d="{path}"/>')
    svg.extend(['</g>', '<g font-size="16">',
                '<rect x="64" y="926" width="18" height="18" fill="#ddd" stroke="#666"/>',
                '<text x="93" y="941">256 placed core abstracts</text>',
                '<rect x="326" y="926" width="24" height="12" fill="#111"/>',
                '<text x="361" y="941">32 SRAMs</text>',
                f'<text x="495" y="941">{summary["top"]["movable"]:,} shell cells, shaded by count per 20 µm bin</text>',
                '<text x="64" y="977" font-size="14">Tile outlines use actual DEF coordinates. Darker bins contain more cell centres. Internal tile placement is in core.def.gz.</text>',
                '</g></g></svg>'])
    return "\n".join(svg)+"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", nargs="?", type=Path, default=HERE / "results")
    out = parser.parse_args().results
    hashes = read(out/"hashes.json")
    require(set(hashes) == {"mapped.v.gz","top.def.gz","core.def.gz","counts.json","areas.json","core.lef",
                             "summary.json","inputs.json","flow.txt","floorplan.svg"}, "incomplete manifest")
    for name,value in hashes.items():
        require(digest(out/name) == value, name + " fingerprint mismatch")
    summary, shapes = inspect(out)
    require(summary == read(out/"summary.json"), "summary mismatch")
    require(draw(summary, shapes).encode() == (out/"floorplan.svg").read_bytes(), "diagram mismatch")
    single = out.parent / "comparison"
    if out.resolve() == HERE/"results" or single.is_dir():
        manifest = read(single/"hashes.json")
        require(set(manifest) == {"inputs.json", "areas.json", "single.ys", "counts.json",
                                  "mapped.v.gz", "summary.json"}, "single manifest")
        require(all(digest(single/k) == v for k,v in manifest.items()), "single artifact mismatch")
        require(compare(out,single,summary) == read(single/"summary.json"), "comparison mismatch")
    print(f'PASS R8 mapping and placement: {summary["stdcells"]:,} standard cells, 32 SRAMs, '
          f'{summary["top"]["movable"]:,} shell cells, 256 placed core abstracts.')


if __name__ == "__main__":
    main()
