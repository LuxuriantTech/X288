"""M12 R1 carrier. Millimetres from board centre, X east, Y south, top view.
These contacts define a study interface, with no vendor pinout or power rating.
"""
from collections import Counter, defaultdict
from pathlib import Path
from math import hypot
import json

LAYERS = [
    "SERIAL", "GND", "CONTROL_V", "GND", "VBUS12", "GND", "VCORE", "GND",
    "VHBM", "VIO_AND_INPUT", "GND", "VBUS12", "VBUS12", "GND", "V3V3",
    "VHBM_AND_PROTECTED", "GND", "VCORE", "GND", "VBUS12", "GND", "CONTROL_H",
    "GND", "VERTICAL",
]
PLANE = {1:"GND", 3:"GND", 4:"VBUS12", 5:"GND", 6:"VCORE", 7:"GND", 8:"VHBM",
         10:"GND", 11:"VBUS12", 12:"VBUS12", 13:"GND", 14:"V3V3", 16:"GND",
         17:"VCORE", 18:"GND", 19:"VBUS12", 20:"GND", 22:"GND"}
ZONES = [(n,i,-89,-119,89,119) for i,n in PLANE.items()] + [
    ("VIN48",9,-88,-118,33,-95), ("VIO",9,-89,-94,89,119),
    ("PROT48",15,-88,-118,88,-76), ("VHBM",15,-89,-75,89,119)]
POWER = {z[0] for z in ZONES}
POLES = [-33.75,-11.25,11.25,33.75]
FIXINGS = [(x,y,4.2) for x in (-82,82) for y in (-112,112)]
FIXINGS += [(x,y,3.2) for x in (-64,64) for y in (-61,61)]
# Each independent control signal gets one horizontal trunk. Everything else
# connects with vertical taps. Distinct layer assignments avoid crossing shorts.
BUS = ["BOOT_CS_N","BOOT_CLK","BOOT_D0","BOOT_D1","JTAG_TCK","JTAG_TMS","JTAG_TDI",
       "VR_EN","VR_OK_N","VR_SCL","VR_SDA","MGT_RESET_N","GPU_THERM_N",
       "HOST_PERST_N","HOST_WAKE_N","HOST_CLKREQ_N","HOST_SCL","HOST_SDA",
       "GPU_ALERT_N","JTAG_TDO","ENABLE_12","OK_12_N","ENABLE_IN","FAULT_IN_N",
       "HOST_PRES_N","GPU_READY"]
CTRL_Y = {n: -50.8-.8*i-4.9*(i>=10) for i,n in enumerate(BUS)}


def f(v):
    return round(v, 5)


def build():
    parts, vias, traces, buses, pairs = {}, {}, [], defaultdict(list), []

    def component(ref, val, name, group, x, y, w, h, back=False):
        assert ref not in parts
        d = parts[ref] = dict(ref=ref, value=val, footprint="M12:"+name, group=group,
                              x=x, y=y, w=w, h=h, side="B" if back else "F", pins={}, pads=[])
        return d

    def via(n,x,y):
        key=(f(x),f(y))
        assert vias.setdefault(key,n)==n, (key,n,vias[key])

    def pad(p,n,x,y,size=.72,sy=None,shape="circle",escape=True):
        assert abs(x-p["x"])+size/2<=p["w"]/2+.0001, (p["ref"],n,x)
        assert abs(y-p["y"])+(sy or size)/2<=p["h"]/2+.0001, (p["ref"],n,y)
        num=str(len(p["pads"])+1)
        p["pins"][num]=n
        p["pads"].append([num,n,f(x),f(y),size,sy or size,shape])
        if escape:
            via(n,x,y)
            if n not in POWER:
                buses[n].append((x,y))

    def track(n,layer,width,*points):
        for (x,y),(a,b) in zip(points,points[1:]):
            if (x,y)!=(a,b):
                traces.append([n,layer,width,f(x),f(y),f(a),f(b)])

    u=component("U1","M12_GPU_576GB","M12_100mm","GPU package",0,0,100,100)
    # Interleaved returns. Every 13 x 13 POL field maps face to face to the
    # package through a single pad stack. The remainder of the back contacts
    # carry the 12 V feed, independent returns and supervision.
    for j,cy in enumerate(POLES):
        for i,cx in enumerate(POLES):
            q=4*j+i
            v=component("U"+str(20+q),"POL_3RAIL_MODEL","POL_21mm",
                        "Vertical conversion",cx,cy,21.38,21.38,True)
            k=0
            for b in range(13):
                for a in range(13):
                    x,y=cx+1.5*(a-6),cy+1.5*(b-6)
                    if (a+b)%2:
                        n="GND"
                    else:
                        r=(k*37)%85
                        n="VCORE" if r<52 else "VHBM" if r<76 else "VIO"
                        k+=1
                    pad(u,n,x,y)
                    pad(v,n,x,y)
            assert k==85
            for side in (-1,1):
                for k,dx in enumerate([-5.25,-3.75,-2.25,-.75,.75,2.25,3.75,5.25]):
                    pad(v,"GND" if (k+(side==1))%2 else "VBUS12",cx+dx+.60,cy+side*10.25)
            for dx,n in zip([-8.25,-6.75,6.75,8.25],BUS[7:11]):
                pad(v,n,cx+dx,cy-10.25)

    # Host contacts, peer reservations and high-speed traces.
    socket=component("J2","PCIE6_X16_MODEL","Host_70","Host connector",0,105,70,16)
    links=[component("J"+str(k+3),"LINK_X4_MODEL","Peer_34_"+("W" if sign<0 else "E"),"Peer connectors",
                     sign*49,84,34,14) for k,sign in enumerate((-1,1))]
    cap_id=0
    def capacitor(n1,n2,x,y,serial=False):
        nonlocal cap_id
        cap_id+=1
        if serial:
            p=component("C"+str(cap_id),"AC_VALUE_TBD","AC_0201V","Series coupling",
                        x,y,.40,.96)
            for n,dy in [(n1,-.28),(n2,.28)]:
                pad(p,n,x,y+dy,.32,.32,"rect",False)
        else:
            p=component("C"+str(cap_id),"BULK_TBD","Local_C","Rail bypass",
                        x,y,2.85,1.42)
            for n,dx in [(n1,-.85),(n2,.85)]:
                pad(p,n,x+dx,y,1,1.2,"rect")
        return p["ref"]

    def pair(x,y,plug,name,tx,ac_y):
        path=dict(pair=name,end=plug["ref"],center_mm=x,series=tx,legs=[])
        for sign,key in [(-1,"P"),(1,"N")]:
            a=name+"_"+key
            b=name+"_AC_"+key if tx else a
            face=x+sign*.37
            line=x+sign*.16
            pad(u,a,face,48,.46,escape=False)
            pad(plug,b,face,y,.46,escape=False)
            cut=len(traces)
            cap=None
            origin=(face,48)
            pre=(line,48.55)
            post=(line,y-.55)
            dest=(face,y)
            if tx:
                ac_face=x+sign*.45
                cap=capacitor(a,b,ac_face,ac_y,True)
                track(a,0,.13,origin,(face,48.34),pre,(line,ac_y-.91),
                      (ac_face,ac_y-.62),(ac_face,ac_y-.28))
                track(b,0,.13,(ac_face,ac_y+.28),(ac_face,ac_y+.62),(line,ac_y+.91),
                      post,(face,y-.34),dest)
            else:
                track(a,0,.13,origin,(face,48.34),pre,post,(face,y-.34),dest)
            length=sum(hypot(t[3]-t[5],t[4]-t[6]) for t in traces[cut:])
            path["legs"].append(dict(name=key,near=a,far=b,capacitor=cap,
                                     copper_mm=round(length,6),pad_gap_mm=.56 if tx else 0))
        pairs.append(path)

    for i in range(-16,17):
        n="PCIE_TX"+str(i+16) if i<0 else ("REFCLK" if not i else "PCIE_RX"+str(i-1))
        pair(2*i,99.75,socket,n,i<0,70)
    for x in range(-33,34,2):
        pad(u,"GND",x,48,.56)
        pad(socket,"GND",x,99.75,.56)
    for k,plug in enumerate(links):
        for i in range(8):
            x=(-1 if k==0 else 1)*(34+2*i)
            n="PEER"+str(k)+("_TX" if i<4 else "_RX")+str(i%4)
            pair(x,79.5,plug,n,i<4,64)
        for i in range(9):
            x=(-1 if k==0 else 1)*(33+2*i)
            if i:
                pad(u,"GND",x,48,.56)
            pad(plug,"GND",x,79.5,.56)
        for i in range(12):
            pad(plug,"GND" if i%2 else "V3V3",plug["x"]-11+2*i,87)
    for i,(dx,idx) in enumerate(zip([-24,-12,-6,0,6,12,24],[13,14,15,16,17,18,24])):
        pad(socket,BUS[idx],dx,110)
        pad(u,BUS[idx],dx,-47)
    for x in range(-31,32,2):
        pad(socket,"V3V3" if x%4==1 else "GND",x,106)
    for dx,idx in zip([-39,-37,-35,-33,-31,-29,-26.5,-25,9,10.5,13.5,15,16.5,21,22.5],
                      [0,1,2,3,4,5,6,19,7,8,9,10,11,12,25]):
        pad(u,BUS[idx],dx,-47)
    for k in range(10):
        pad(u,"GND" if k%2 else "V3V3",-22+1.5*k,-45.5)
    flash=component("U7","BOOT_STORE_MODEL","Boot_14","Boot and test",-78,-84,14,10)
    test=component("J5","DEBUG_MODEL","Test_14","Boot and test",-78,-70,14,9)
    for i in range(4):
        pad(flash,BUS[i],-84+2*i,-82)
        pad(test,BUS[[4,5,6,19][i]],-83+2*i,-68)
        pad(flash,"GND" if i%2 else "V3V3",-83+2*i,-87)
        pad(test,"GND" if i%2 else "V3V3",-76+i,-72)

    # Entry and all power functions are abstract multi-terminal modules.
    j=component("J1","48V_ENTRY_MODEL","Entry_50","Power entry",0,-106,50,16)
    protect=component("U2","FUSED_HOTSWAP_MODEL","Inrush_36","Power entry",-55,-104,36,17)
    for i in range(24):
        pad(j,"VIN48",-23+2*i,-109,1.30)
        pad(j,"GND",-23+2*i,-103,1.30)
        for y,n in [(-109,"VIN48"),(-105,"GND"),(-100,"PROT48")]:
            pad(protect,n,-66.5+i,y)
    for i in range(2):
        pad(protect,BUS[22+i],-62+i,-97)
    aux=component("U5","FUSED_AUX_3V3_MODEL","Aux_7","Power entry",29.5,-105,7,14)
    for i in range(4):
        for y,n in [(-109,"VIN48"),(-105,"GND"),(-101,"V3V3")]:
            pad(aux,n,27.5+i,y)
    for i,sign in enumerate((-1,1)):
        dc=component("U"+str(i+3),"IBC_12V_MODEL","IBC_64_"+("W" if sign<0 else "E"),"Intermediate bus",36*sign,-85,64,16)
        for k in range(60):
            x=dc["x"]+k-29.5
            pad(dc,"GND",x,-90)
            pad(dc,"VBUS12",x,-85)
            if k<30:
                pad(dc,"PROT48",sign*(6.5+1.8*(k%15)),-87.5+4*(k//15))
            pad(dc,"GND",x,-82)
        for k in range(2):
            pad(dc,BUS[20+k],sign*(48+k*2),-79)
    m=component("U6","SUPERVISOR_MODEL","MGT_34","Monitoring",51,-105,34,17)
    for x,idx in zip([35,36,37,38,39,43,44,45,46,47,51,52,53,54,55,56,57,58],
                     [7,8,9,10,11,12,13,16,17,18,20,21,22,23,24,25,14,15]):
        pad(m,BUS[idx],x,-100)
    for k in range(16):
        pad(m,"V3V3" if k%2 else "GND",36+2*k,-108)
    # Shared control pull-up reservations. Actual values and sequencing require IP data.
    for i,idx in enumerate((8,9,10,12,14,15,16,17,18,21,23)):
        x=69.6+i*1.68
        y=-98
        r=component("R"+str(i+1),"PULLUP_TBD","Pull","Monitoring",x,y,1.18,3)
        pad(r,BUS[idx],x,y+.8,.85,.85,"rect")
        pad(r,"V3V3",x,y-.8,.85,.85,"rect")
    for sign in (-1,1):
        for col,n in enumerate(("VCORE","VHBM","VIO","VBUS12")):
            for k in range(26):
                capacitor(n,"GND",sign*(69+col*4.4),-46+3.6*k)
    for sign in (-1,1):
        for k in range(18):
            capacitor("VBUS12","GND",sign*58,-43+5*k)
    # Convert the sideband graph into a two-layer comb. Each tap is a
    # plated-through interconnect, even at an internal track bend.
    assert set(buses)==set(BUS)
    for n,points in buses.items():
        y=CTRL_Y[n]
        columns=defaultdict(list)
        for a,b in points:
            columns[a].append(b)
        for x,ys in columns.items():
            via(n,x,y)
            heights=sorted(set(ys+[y]))
            track(n,2,.14,*[(x,t) for t in heights])
        track(n,21,.14,*[(x,y) for x in sorted(columns)])
    count=Counter(n for p in parts.values() for n in p["pins"].values())
    assert min(count.values())>=2, [n for n in count if count[n]==1]
    return dict(components=list(parts.values()),layers=LAYERS,
                vias=[[n,x,y] for (x,y),n in vias.items()],traces=traces,zones=ZONES,
                fixings=FIXINGS,pairs=pairs, net_counts=dict(sorted(count.items())))


if __name__=="__main__":
    import sys
    d=build()
    Path(sys.argv[1]).write_text(json.dumps(d,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(len(d["components"]),sum(d["net_counts"].values()),len(d["vias"]),len(d["traces"]))
