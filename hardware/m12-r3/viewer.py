"""Build the standalone, offline R3 viewer. No external runtime assets."""
from pathlib import Path
import sys,json

root=Path(__file__).resolve().parent
def read(part):
    return json.loads((root/(part+".json")).read_bytes())


def build():
    body="""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>X288 M12 R3 · Layout and timing</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#141414;font:16px/1.49 system-ui,sans-serif}
main{width:min(1120px,94%);margin:auto;padding:20px 0 40px}header,.bar{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
header{border-bottom:3px solid;padding:4px 0 15px}header,.tag,dt,footer{font:600 12px/1.4 ui-monospace,monospace;letter-spacing:.04em}
h1,h2,p{margin:0}h1{font-size:clamp(29px,4vw,48px);line-height:1.04;letter-spacing:-.04em;margin:28px 0 14px}h2{font-size:22px;letter-spacing:-.02em}
p{color:#393939;max-width:76ch}p+div,.fields{margin-top:22px}select,button{padding:10px 12px;border:1px solid #444;font:inherit;color:#181818;background:#fff;border-radius:2px;max-width:100%;cursor:pointer}select:focus-visible,button:focus-visible{outline:3px double;outline-offset:3px}
.fields{display:flex;flex-wrap:wrap;gap:10px;align-items:end}label{display:flex;flex-direction:column;gap:6px;max-width:100%}label span{font-size:13px;font-weight:650}
button[aria-pressed=true],.badge{background:#151515;color:white}button:hover{box-shadow:inset 0 0 0 2px #999}.badge{display:inline-block;font:600 13px ui-monospace,monospace;padding:8px 11px}.failed{background:white;color:#181818;outline:2px solid currentColor}
.study{display:grid;grid-template-columns: minmax(0, .9fr) minmax(0,1.25fr);gap:clamp(18px,4.6vw,65px);margin:24px 0 38px}
section{border-top:1px solid #151515;padding-top:16px;min-width:0}canvas{width:100%;height:auto;display:block;border:1px solid #999;margin:16px 0 8px;image-rendering:pixelated}
.fine{font-size:13px;color:#444;margin:8px 0 18px}.nums{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:20px 0}dl,dd{margin:0}dt{text-transform:uppercase;color:#444}dd{font-variant-numeric:tabular-nums;font-size:clamp(18px,2.4vw,26px);font-weight:620;letter-spacing:-.04em}table{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}td,th{border-bottom:1px solid #ccc;padding:9px 3px;text-align:right}th{font-size:13px}td:first-child,th:first-child{text-align:left}tr.active{background:#e5e5e5;font-weight:bold}svg{width:100%;height:auto;max-width:930px;display:block;margin:20px auto}
#note{background:#f2f2f2;border-left:3px solid #282828;padding:14px;margin:16px 0;font-size:15px}footer{margin-top:28px;border-top:2px solid;padding-top:14px}
@media(max-width:740px){.study{grid-template-columns:1fr}.fields>label{flex:1 1 43%}select,button{font-size:14px;padding:8px 6px}table{font-size:13px;overflow-wrap:anywhere}th{font-size:12px}dt{font-size:11px}canvas{max-width:430px;margin:12px auto}h2{font-size:19px}}
</style></head>
<body><main><header><strong>/// &nbsp; ARDOISE &nbsp; / &nbsp; X288</strong><span>M12 R3 &nbsp; · &nbsp; RESEARCH PREVIEW</span></header>
<h1>Layout and timing</h1>
<p>Inspect four routed test blocks. Select a clock period from the extracted timing runs. The 5% test changes cell delays only. These simulations do not measure silicon speed.</p>
<div class="fields">
<label><span>Test block</span><select id="block"><option value="engine">R3 · 64 engines</option><option value="control">R2 · Reroute</option><option value="core">Mixed core</option><option value="tile">Ordered tile</option></select></label>
<label><span>Cell delays</span><select id="shift"><option value="">Nominal</option><option value="_5">±5% shift</option></select></label>
<label><span>Period in ps</span><select id="period"></select></label>
</div>
<div class="study"><section>
<div class="bar"><h2>Placement</h2><div><button id="all" aria-pressed="true">All cells</button> <button id="reg" aria-pressed="false">Registers</button></div></div>
<canvas id="map" width="640" height="640" role="img" aria-label="Placement density map"></canvas>
<p class="fine" id="legend"></p>
<dl class="nums" id="cells"></dl>
</section>
<section><div class="bar"><h2>Timing margins</h2><span class="badge" id="status" aria-live="polite"></span></div>
<dl class="nums" id="slack"></dl>
<table><thead><tr><th>Period<br>ps</th><th>Setup<br>ps</th><th>Hold<br>ps</th><th>Setup<br>failures</th><th>Hold<br>failures</th></tr></thead><tbody id="matrix"></tbody></table>
<p id="note"></p>
<p class="fine">A negative margin fails. All four final routes have zero supported markers. Some enclosure rules on V1–V8 were skipped. The kit is academic GT2N at 0.7 V and 25 °C.</p>
</section></div>
<section><div class="bar"><h2>Memory interface reserve</h2><label><span>Geometry</span><select id="variant">
<option value="minimum_common">Minimum motion</option><option value="r2">R2 reference</option><option value="side_only">Move H2 only</option><option value="recentered">Full recentering</option></select></label></div>
<dl class="nums" id="reserves" aria-live="polite"></dl>
<p>Common width is the extra width that all twelve 9 mm interfaces can accept after reserving 200 µm at each end. The figure compares fixed alternatives. The GDS represents minimum motion only.</p>
@FIGURE@
</section><footer>01 JAN 2027 &nbsp; / &nbsp; PLANNING EVIDENCE ONLY &nbsp; / &nbsp; NO PRODUCTION PDK OR WORKING GPU</footer>
</main><script>
"use strict";
const d=@DATA@, $=id=>document.getElementById(id), num=x=>x.toLocaleString("en-US"),
ps=x=>(x>=0?"+":"−")+Math.abs(x).toFixed(3);
function stats(where,values){$(where).innerHTML=values.map(pair=>"<div><dt>"+pair[0]+"</dt><dd>"+pair[1]+"</dd></div>").join("")}
let mode="occupancy";
function render(){
 const k=$("block").value, run=d.runs[k], p=run.placement, rows=d.points[k+$("shift").value],
 z=rows.find(r=>r.period_ps===Number($("period").value)), ok=z.setup_ps>=0 && z.hold_ps>=0;
 $("status").textContent=ok?"TIMING PASS":"TIMING FAIL";$("status").classList.toggle("failed",!ok);
 stats("slack",[["Setup · ps",ps(z.setup_ps)],["Hold · ps",ps(z.hold_ps)]]);
 $("matrix").innerHTML=rows.map(r=>'<tr class="'+(r===z?"active":"")+'">'+[num(r.period_ps),ps(r.setup_ps),ps(r.hold_ps),num(r.setup_failures),num(r.hold_failures)].map(x=>"<td>"+x+"</td>").join("")+"</tr>").join("");
 const why={engine:"The 64-engine INT8 design needs 407 cycles on the ideal eight-beat example. At the selected period, that would take "+(z.period_ps*407/1e6).toFixed(3)+" µs if timing holds.",control:"The previous logic still fails hold when the clock is slowed. More time between edges cannot fix an overly short path.",core:"Four contexts share one response queue. The 950 ps case has very little setup margin.",tile:"One active context serves ordered reads and a final store. The unused contexts can be removed in synthesis."};
 $("note").textContent=(!ok?"This point fails the timing test. ":"")+why[k];
 stats("cells",[["Cells",num(p.components)],["Sequential",num(p.sequential)],["Wire · mm",(run.wire_um/1000).toFixed(3)],["Vias",num(run.vias)]]);
 const g=d.maps[k+"_"+mode],ctx=$("map").getContext("2d"),mx=Math.max(...g.flat());
 g.forEach((row,j)=>row.forEach((v,i)=>{const a=255-Math.round(240*v/mx);ctx.fillStyle="rgb("+a+","+a+","+a+")";ctx.fillRect(10*i,10*(63-j),10,10)}));
 $("legend").textContent=p.width_um+" × "+p.height_um+" µm · Each bin counts "+(mode==="occupancy"?"cell":"register")+" origins. White = 0, black = "+mx+". Each view uses its own maximum.";
 $("map").setAttribute("aria-label",$("legend").textContent);
 $("all").setAttribute("aria-pressed",mode==="occupancy");$("reg").setAttribute("aria-pressed",mode==="registers")
}
function choose(){
 const k=$("block").value, shift=$("shift");shift.disabled=k!=="engine";if(shift.disabled)shift.value="";
 const rows=d.points[k+shift.value];
 $("period").innerHTML=rows.map(r=>"<option value='"+r.period_ps+"'>"+num(r.period_ps)+"</option>").join("");
 $("period").value=k==="engine"?2850:d.runs[k].period_ps;
 render()
}
function memory(){
 const f=d.mem[$("variant").value];stats("reserves",[["Common width · µm",num(f.common_residual_um)],["Minimum rim · µm",num(f.min_memory_rim_um)],["Side width · µm",num(f.H2_residual_um)],["Total PHY motion · µm",num(f.sum_abs_phy_moves_um)]])
}
$("reg").onclick=()=>{mode="registers";render()};$("all").onclick=()=>{mode="occupancy";render()};
$("block").onchange=$("shift").onchange=choose;$("period").onchange=render;$("variant").onchange=memory;
$("shift").value="_5";choose();memory()
</script></body></html>
"""
    mem=read("hbm/results")["variants"]
    data=dict(runs=read("physical/results"),maps=read("physical/density"),points=read("physical/periods"),
              mem={k:{i:v[i] for i in ("common_residual_um","min_memory_rim_um","H2_residual_um","sum_abs_phy_moves_um")} for k,v in mem.items()})
    return body.replace("@DATA@",json.dumps(data,separators=(",",":"))).replace(
        "@FIGURE@",(root/"hbm/comparison.svg").read_text(encoding="utf-8")).encode()


if __name__=="__main__":
    path=root/"Explore-M12-R3.html"
    raw=build()
    if sys.argv[1:]==["--check"]:
        if path.read_bytes()!=raw:raise SystemExit("Viewer differs")
    elif not sys.argv[1:]:
        path.write_bytes(raw)
    else:raise SystemExit("Use --check to verify")
    print("Offline viewer",len(raw),"bytes")
