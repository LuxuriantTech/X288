"""Build the offline chiplet browser from the archived geometry and DEF density bins."""
import csv
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT/name).read_bytes())


def rows(name):
    return list(csv.DictReader((ROOT/name).read_text(encoding="utf-8").splitlines()))


data=dict(stack=read("escape/results.json")["per_stack"], actual=read("physical/results.json"),
          map=read("physical/density.json"),package=rows("die/package.csv"),
          plan=[(r["name"],r["kind"],*[float(r[k]) for k in ("x","y","w","h")])
                for r in rows("die/floorplan.csv") if r["die"]=="Q2"],
          tiles=[r for r in rows("die/tiles.csv") if r["die"]=="Q2"],
          connections=rows("plan/links.csv"))
page="""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>X288 M12 R2 | Chiplet explorer</title>
<style>
*{box-sizing:border-box}body{font:15px/1.48 Arial,sans-serif;color:#131313;background:#f6f6f4;margin:0}main{max-width:1220px;margin:auto;padding:28px 4vw}button,input{font:inherit;cursor:pointer;accent-color:#111}
h1,h2,p{margin:0}h1{font-size:clamp(34px,5vw,63px);letter-spacing:-.05em;line-height:1.04;margin:26px 0 15px}h2{font-size:23px;line-height:1.14;letter-spacing:-.02em;margin:10px 0 16px}
small,.mono,dt{font:12px/1.55 ui-monospace,Consolas,monospace;text-transform:uppercase;letter-spacing:.045em}
header,footer,.row{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}header{border-bottom:2px solid;padding:0 0 14px}footer{border-top:1px solid;padding:14px 0;margin-top:24px;color:#444}
nav{display:flex;gap:8px;flex-wrap:wrap;margin:23px 0 16px}button{border:1px solid #bbb;padding:9px 16px;background:white;color:#111;font-weight:600}button[aria-pressed=true]{color:white;background:#171717;border-color:#171717}button:hover{box-shadow:0 0 0 1px #111}button:focus-visible,input:focus-visible{outline:2px dashed #555;outline-offset:3px}
section{display:grid;grid-template-columns:minmax(0,1.52fr) minmax(0,1fr);align-items:start;border:1px solid #bbb;background:white}figure{padding:18px;margin:0;align-self:stretch;border-right:1px solid #ccc;display:flex;flex-direction:column;justify-content:center;min-width:0}canvas{width:100%;aspect-ratio:1.09;max-height:68vh;object-fit:contain;display:block}
aside{padding:22px 26px;min-width:0}aside p,figcaption{font-size:14px;color:#444}figcaption{text-align:center;padding:11px 0 2px}
dl{margin:18px 0}dl div{display:flex;justify-content:space-between;border-top:1px solid #ddd;align-items:baseline;gap:5px;padding:8px 0}dd{font-weight:bold;font-variant-numeric:tabular-nums;margin:0;text-align:right}input{width:100%;margin:12px 0}.control{padding:16px;background:#eee}.control button{font-size:13px;padding:7px 10px}output{font-weight:bold}aside .warning{border-left:3px solid #222;padding-left:10px;color:#222;margin:19px 0 4px}select{font:inherit;padding:5px;background:white}
@media(max-width:820px){section{display:block}figure{border-right:none;border-bottom:1px solid #ccc}canvas{max-height:none}aside{padding:18px}nav button{flex:1 0 42%;padding:8px 4px}}@media(max-width:430px){main{padding-top:16px}small,.mono,dt{font-size:11px}dd{font-size:13px}figure{padding:6px}header{gap:4px}aside{padding:14px}.control{padding:10px}}
</style></head>
<body><main><header><b>/// &nbsp; ARDOISE &nbsp; / &nbsp; X288</b><span class="mono">M12 R2 &nbsp; / &nbsp; Engineering preview</span></header>
<h1>Chiplet explorer</h1><p>Inspect the package, vary PHY width and compare four routed test layouts.</p>
<nav aria-label="View" id="nav"></nav>
<section><figure><canvas id="view" width="1308" height="1200" aria-label="Model drawing"></canvas><figcaption id="caption"></figcaption></figure>
<aside><small id="kicker"></small><h2 id="title"></h2><p id="subtitle"></p>
<div id="extra" style="margin-top:20px"></div>
<dl id="details" aria-live="polite"></dl><p id="note" class="warning"></p></aside></section>
<footer><small>Research geometry &nbsp; / &nbsp; No production masks</small><small>Offline edition &nbsp; / &nbsp; 01 Jan 2027</small></footer></main>
<script>
const data=__DATA__, el=k=>document.getElementById(k), c=el('view').getContext('2d');
c.scale(2,2);
const modes=['Package','Q2 floorplan','INT8 · 1 ns','BF16 · 1 ns','INT8 · 3.5 ns','BF16 · Feedback'];let tab=0;
function rect(x,y,w,h,fill,line=0){c.fillStyle=fill;c.fillRect(x,y,w,h);if(line){c.lineWidth=line;c.strokeStyle='#111';c.strokeRect(x,y,w,h)}}
function txt(x,y,s,color='#111',size=14){c.fillStyle=color;c.font='bold '+size+'px Arial';c.textAlign='center';c.textBaseline='middle';c.fillText(s,x,y)}
function write(pairs){el('details').innerHTML=pairs.map(([k,v])=>'<div><dt>'+k+'</dt><dd>'+v+'</dd></div>').join('')}
function overview(){
 const key=el('stack').value, d=data.stack.find(a=>a.stack===key);
 for(const p of data.package){if(p.kind==='substrate')continue;
 let a=8,x=327+a*p.x,y=298-a*p.y,w=p.width*a,h=p.depth*a,hl=p.ref===d.die||p.ref===key;
 rect(x-w/2,y-h/2,w,h,hl?'#111':p.kind==='logic'?'#777':p.kind==='memory'?'#eee':'#fafafa',1);
 if(p.kind==='logic'||p.kind==='memory')txt(x,y,p.ref,p.kind==='logic'||hl?'white':'black',18)}
 for(const k of ['stack_window_um','logic_window_um']){const [a,b,x,y]=d[k].map(n=>n*.008);rect(327+a,298-y,x-a,y-b,'#aaa',1)}
 const r=d.example_DQ0_channel0_um;c.strokeStyle='#000';c.lineWidth=2;c.beginPath();for(const [x,y] of r)c.lineTo(327+x*.008,298-y*.008);c.stroke();
 write([['Stack / owner',key+' / '+d.die],['Local PHY',d.port],['Landing rim',d.memory_rim_um+' µm'],['Data + other','2,048 + 512'],['Planar lengths',d.min_length_um/1000+' to '+d.max_length_um/1000+' mm'],['Signal layers','4 × 640']])
}
function plan(){
 const a=28.7,l=11.3,t=12.8,move=el('move').checked,halo=+el('halo').value;
 rect(l,t,22*a,20*a,'#fafafa',1);
 const palette={tensor:'#999',RF:'#484848',L2:'#666',host:'#111',HBM:'#111',link:'#222',accum:'#333',controller:'#444',NoC_PDN:'#eee',routing:'#fff',margin:'#f8f8f8',feed:'#ccc'};
 for(let [n,k,x,y,w,h] of data.plan){
 const m=k==='HBM',q=+el('width').value;
 if(m){
 if(n==='H2'){y+=(h-q)/2-(move ? .15 : 0);h=q}
 else{x+=(w-q)/2+(move?(n==='H1' ? .2 : -.2):0);w=q}
 }
 const b=l+x*a,f=t+(20-y-h)*a;
 rect(b,f,w*a,h*a,palette[k]||'#bbb',m?.8:0);
 if(m&&halo>0){const d=halo*a,side=n==='H2';c.strokeStyle='#111';c.lineWidth=1.45;c.setLineDash([3,2]);c.strokeRect(b-(side?0:d),f-(side?d:0),w*a+(side?0:2*d),h*a+(side?2*d:0));c.setLineDash([])}
 if(m||k==='link'||k==='host')txt(b+w*a/2,f+h*a/2,n,'white',14)}
 for(const z of data.tiles){const x=l+z.x_mm*a,y=t+(20-z.y_mm)*a;if(!el('links').checked){rect(x-14,y-8,28,16,'#fff');txt(x,y,z.core,'#111',12)}}
 if(el('links').checked){for(const z of data.connections){
 const [x,y,u,v]=['left_nm','bottom_nm','right_nm','top_nm'].map(k=>z[k]/1e6);
 rect(l+x*a,t+(20-v)*a,(u-x)*a,(v-y)*a,'#202020')}}
 const q=+el('width').value,fmt=x=>Math.abs(x)<.001?'0.00 mm':x.toFixed(2)+' mm';
 el('reading').textContent=q.toFixed(2)+' mm';
 const eff=q+2*halo;
 el('space').textContent=halo.toFixed(2)+' mm';
 el('caption').textContent=(move?'Recentered frontages.':'Original centers.')+' Q2 has H2 on the left. The extra clearance applies along each edge only.';
 write([['Pair reserve if moved',fmt(20-2*eff)],['Fixed pair, each',fmt(9.6-eff)],['Fixed side PHY',fmt(9.4-eff)],['Fixed centers',eff>9.4001?'Outside limits':'Within bounds'],['All three recentered',eff>9.7001?'Outside limits':'Within bounds'],['Drawn width limit',fmt((move?9.7:9.4)-2*halo)]])
}
function cells(){
 const hotspots=!!el('hotspots')?.checked;
 el('registers').disabled=hotspots;
 if(tab===4)el('caption').textContent=hotspots?'Every bin counts router marker centers. Darker bins flag more conflicts.':'Revised placement with 12,693 additional cells.';
 const key=tab===2?'chiplet':tab===3?'lane':tab===4?'corrected':'feedback',regs=el('registers').checked,m=data.map[key+(hotspots?'_violations':regs?'_registers':'_occupancy')],a=data.actual[key],p=a.placement;
 const peak=Math.max(...m.flat());
 for(let y=0;y<64;y++)for(let x=0;x<64;x++){let shade=Math.round(255-245*(m[y][x]/peak)**.7);rect(39+x*9,12+(63-y)*9,9,9,'rgb('+[shade,shade,shade]+')')}
 c.strokeStyle='#111';c.lineWidth=1;c.strokeRect(39,12,576,576);
 const choice=el('sweep').value,res=choice==='0'?a.extracted:a.cell_delay_sensitivity[choice];
 write([['Cell count',p.components.toLocaleString('en-US')],['Registers',p.sequential.toLocaleString('en-US')],['Outline',p.width_um+' × '+p.height_um+' µm'],['Period',a.period_ps/1000+' ns'],['Setup slack',res.setup_ps+' ps'],['Hold slack',res.hold_ps+' ps'],['Timing',res.setup_ps<0||res.hold_ps<0?'Failed':choice==='0'?'Pass at TT only':'Pass in model'],['Router markers',a.drc_markers.toLocaleString('en-US')]]);
}
function draw(){c.clearRect(0,0,654,600);(tab===0?overview:tab===1?plan:cells)()}
function show(i){
 tab=i;[...el('nav').children].forEach((b,j)=>b.setAttribute('aria-pressed',j===i));
 const scale=['Package  /  74 × 70 mm interposer','Chiplet  /  22 × 20 mm','GT2N  /  INT8 test vehicle','GT2N  /  BF16 test vehicle','GT2N  /  Revised INT8 vehicle','GT2N  /  Feedback test vehicle'];
 el('kicker').textContent=scale[i];el('title').textContent=['Twelve local stacks','How much space is left?','The 1 ns trial fails','A narrow hold margin','A slower clock and buffered inputs','Four independent sums'][i];
 el('subtitle').textContent=['Choose a stack to locate its chiplet and landing window. Each stack targets 48 GB.','Change the common PHY width. Try a clearance at both ends or move the centers. A negative margin violates the frontage budget.','The reduced 64-engine design exercises three memory ports. The parity output limits setup time.','The isolated fused lane uses four pipeline stages. The single-corner trial leaves less than 2 ps of hold slack.','The revised trial keeps the same register count and implements the same transaction protocol. Its 3.5 ns clock is a constraint.','Four independent streams issue 1,024 operations in 1,024 input cycles. Using two streams halves that count.'][i];
 el('caption').textContent=['Dark blocks mark the selected stack and its owner. North is up.','Q2 arrangement. Long PHYs at the bottom, H2 at the left.','64 × 64 bins of cell origins. Darker bins hold more cells.','64 × 64 bins of cell origins. Each drawing uses its own maximum.','Revised placement with 12,693 additional cells.','The same BF16 lane now includes state, forwarding and a hazard check.'][i];
 el('note').textContent=['The proposed pinout and interposer layers need supplier verification. The diagram shows one example signal.','Only the original 9 mm blocks at their initial centers have a matching interposer study. These controls change frontage only. Recheck controllers, links and pads after any change.','The full 22 mm die has no cell-level implementation. The map shows a much smaller test circuit.','All 45,736 simulated results and flags matched. Sign-off requires more corners, silicon characterization and full design rules.','The revised trial has 6,638 violations, including 1,281 short markers. Timing is diagnostic only. The router also skipped enclosure rules on V1 to V8.','This trial has no output backpressure. Replicating all four sums at each slot would exceed the original state budget.'][i];
 if(i>=2)el('note').textContent+=' The test scales early and late cell delays. It does not model process corners.';
 el('extra').innerHTML='<div class="control">'+(i===0?'<label class="row">Memory stack <select id="stack">'+data.stack.map(z=>'<option>'+z.stack+'</option>').join('')+'</select></label>':i===1?'<label class="row" for="width">PHY width <output id="reading"></output></label><input id="width" type="range" min="8.5" max="10.1" step=".05" value="9"><label class="row" for="halo">Extra at each end <output id="space"></output></label><input id="halo" type="range" min="0" max=".4" step=".05" value="0"><label><input style="width:auto" id="move" type="checkbox"> Recenter the PHYs</label><br><label><input style="width:auto" id="links" type="checkbox"> Show link windows</label>':'<label><input type="checkbox" style="width:auto" id="registers"> Registers only</label><br><label style="display:inline-block;margin-top:8px">Cell delay test <select id="sweep"><option value="0">Nominal</option><option value="0.01">±1%</option><option value="0.03">±3%</option><option value="0.05">±5%</option></select></label>')+'</div>';
 if(i===4)el('extra').firstElementChild.insertAdjacentHTML('beforeend','<br><label><input id="hotspots" style="width:auto" type="checkbox"> Show routing violations</label>');
 el('extra').oninput=draw;el('extra').onchange=draw;draw()
}
modes.forEach((v,i)=>{const b=document.createElement('button');b.textContent=v;b.onclick=()=>show(i);el('nav').append(b)});show(0)
</script></body></html>
""".replace("__DATA__",json.dumps(data,separators=(",",":")))
path=ROOT/"Explore-M12-R2.html"
if "--check" in sys.argv:
    if path.read_bytes()!=page.encode():
        raise ValueError("viewer drift")
else:
    path.write_bytes(page.encode())

