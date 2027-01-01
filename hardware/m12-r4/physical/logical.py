"""Replay both networks on an optimized Yosys design with inferred RAM."""
from pathlib import Path
import json,re,subprocess as sp,sys,tempfile
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/"tests"))
import campaign as c


def functional(f):
    script="read_verilog *.v; hierarchy -check -top m12_dispatch; proc; opt -full; memory -nomap; opt -full; check -assert; stat; write_json topo.json; write_verilog -noattr optimized.v"
    for src in c.device_sources():(f/src.name).write_bytes(src.read_bytes())
    with (f/"yosys.log").open("wb") as fd:
        sp.run(["yosys","-p",script],stdout=fd,stderr=sp.STDOUT,cwd=f,check=True,timeout=120)
    top=json.loads((f/"topo.json").read_bytes())["modules"]
    count={}
    arrays=[]
    def visit(name):
        module=top[name]
        key=next(x for x in ("m12_dispatch","m12_cluster","m12_quad","m12_core","m12_bf16_mac","m12_sram") if x in name)
        count[key]=count.get(key,0)+1
        for cell in module["cells"].values():
            ty=cell["type"]
            if ty in top:visit(ty)
            elif ty=="$mem_v2" and key=="m12_sram":
                params=cell["parameters"]
                fields={k:int(params[k],2) for k in ("WIDTH","SIZE","RD_PORTS","WR_PORTS","RD_CLK_ENABLE","WR_CLK_ENABLE")}
                c.need(list(fields.values())==[33,1024,1,1,1,1],"unexpected RAM")
                arrays.append(fields)
    visit("m12_dispatch")
    c.need(len(arrays)==4 and count==dict(m12_dispatch=1,m12_cluster=1,m12_quad=4,
           m12_core=4,m12_bf16_mac=4,m12_sram=1),"cluster hierarchy")
    d=c.program.build()
    (f/"drive.txt").write_bytes(c.drive(d))
    c.compile_rtl(f,0,[f/"optimized.v"],("CELL_NETLIST","HW_DRIVER"))
    data={}
    for m,label in ((2,"serial"),(6,"parallel")):
        actual=c.simulate(f,m)
        sample=c.gzip.decompress((c.P/"traces"/f"hw0_{label}.txt.gz").read_bytes())
        expected=b"".join(x for x in sample.splitlines(keepends=True) if x.startswith((b"Z ",b"H ")))
        c.need(expected==actual,"RTL and optimized design differ")
        data[label]=dict(cycles=int(actual.splitlines()[0][2:]),readback=len(actual.splitlines())-1,sha256=c.digest(actual))
    return dict(instances=count,storage=arrays,outputs=data)


def validate(result):
    c.need(result["instances"]==dict(m12_dispatch=1,m12_cluster=1,m12_quad=4,m12_core=4,
           m12_bf16_mac=4,m12_sram=1),"cluster hierarchy")
    expect=dict(WIDTH=33,SIZE=1024,RD_PORTS=1,WR_PORTS=1,RD_CLK_ENABLE=1,WR_CLK_ENABLE=1)
    c.need(result["storage"]==[expect]*4,"RAM coverage")
    for label in ("serial","parallel"):
        sample=c.gzip.decompress((c.P/"traces"/f"hw0_{label}.txt.gz").read_bytes())
        z=b"".join(x for x in sample.splitlines(keepends=True) if x.startswith((b"Z ",b"H ")))
        c.need(result["outputs"][label]==dict(cycles=int(z.splitlines()[0][2:]),
               readback=859,sha256=c.digest(z)),"synthesis evidence")


if __name__=="__main__":
    path=P/"logical.json"
    if sys.argv[1:] in (["--synth"],["--write"]):
        with tempfile.TemporaryDirectory() as tmp:
            evidence=functional(Path(tmp))
            validate(evidence)
            if "--write" in sys.argv:path.write_bytes((json.dumps(evidence,indent=2,sort_keys=True)+"\n").encode())
            else:c.need(evidence==json.loads(path.read_bytes()),"Yosys drift")
    validate(json.loads(path.read_bytes()))
    print("RTL and Yosys evidence agree on both cycle counts and all 859 readbacks per run.")
