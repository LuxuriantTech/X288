"""M12 first-order screening calculations. No electrical or thermal qualification."""
from math import ceil, pi
from pathlib import Path
import argparse
import json

RACK_W, MODULES, OTHER_SHARE = 120000, 72, .25
LIMIT_W = RACK_W * (1 - OTHER_SHARE) / MODULES
BITS = 12 * 2048
# Assumptions only. No rating is inferred from a KiCad pad.
V = {"core": .75, "hbm": 1.1, "io": 1.8}
BLOCKS = 16
PINS = {"core": 52, "hbm": 24, "io": 9, "return": 84}
SHARE = 1.25
EFF = (.97, .90, .98)  # intermediate, load converters, aggregate distribution
HD = 3.2   # assumed finished board thickness, mm
BORE = .25 # hypothetical finished aperture before fill, mm
TRACE_MM = 51.75  # channel planning distance, not routed length


def minimum_count(amps, allowed_A, imbalance=SHARE):
    if amps < 0 or allowed_A <= 0 or imbalance < 1:
        raise ValueError("Check current, limit and sharing factor")
    return ceil(amps * imbalance / allowed_A)


def balance(core_W, speed_Gbps, activity, pJ, eff=EFF):
    if (core_W < 0 or speed_Gbps <= 0 or not 0 <= activity <= 1 or pJ < 0
            or len(eff) != 3 or not all(0 < x <= 1 for x in eff)):
        raise ValueError("Invalid scenario")
    bus, pol, dist = eff
    # GB/s and TB/s are decimal. Account for memory data motion only once.
    raw = BITS * speed_Gbps / 8000
    traffic = raw * activity
    dynamic = traffic * 8 * pJ
    loads = {"core": core_W, "hbm": 48 + dynamic, "io": 55.0}
    package = sum(loads.values())
    service = 10.0
    # U5 service branch takes VIN48 independently. Assign it the same combined
    # efficiency as the main path for now, without charging the 12 V bus.
    service_in = service / (bus * pol * dist)
    vout = package / dist
    mid = vout / pol
    pin = mid / bus + service_in
    budget = LIMIT_W * bus * pol * dist - core_W - 48 - 55 - service
    return dict(core_W=core_W, speed_Gbps=speed_Gbps, activity=activity,
                pJ_per_bit=pJ, efficiencies=eff, raw_TBps=raw, traffic_TBps=traffic,
                dynamic_W=dynamic, rails_W=loads, package_W=package, service_W=service,
                service_loss_W=service_in-service,
                distribution_loss_W=vout-package, converters_loss_W=mid-vout,
                intermediate_loss_W=mid/bus-mid, bus12_A=mid/12,
                entry_W=pin, margin_W=LIMIT_W-pin, input48_A=pin/48,
                rack_kW=(pin*MODULES + OTHER_SHARE*RACK_W)/1000,
                max_dynamic_W=budget, max_pJ_per_bit_at_activity=(
                    budget/(traffic*8) if traffic else None),
                rails_A={k: loads[k]/V[k] for k in loads})


def copper(T_C=80):
    """Approximate annealed copper resistivity in ohm mm."""
    return 1.7241e-5 * (1 + .00393 * (T_C - 20))


def lateral(amps, length_mm, width_mm=65, thickness_um=35, budget_mV=22.5):
    """Two symmetric islands. Ground modeled as exclusive to core, optimistically."""
    side = amps / 2
    r = copper() * length_mm / (width_mm * thickness_um / 1000)
    return dict(length_mm=length_mm, width_mm=width_mm, thickness_um=thickness_um,
                one_sheet_one_leg_mV=r*side*1e3, four_feed_six_return_mV=side*r*(1/4 + 1/6)*1e3,
                equal_sheets_per_leg=ceil(2*side*r*1e3/budget_mV),
                required_section_per_leg_per_side_mm2=2*copper()*length_mm*side*1e3/budget_mV)


def vertical(row, plating_um=20):
    """Uniform barrel only, equal sharing for I²R. No credit for conductive fill."""
    if plating_um <= 0:
        raise ValueError("Plating must be positive")
    wall = plating_um / 1000
    section = pi * wall * (BORE + wall)
    r = copper() * HD / section
    amps = row["rails_A"].copy()
    amps["return"] = sum(amps.values())
    average = {k: a / (BLOCKS*PINS[k]) for k, a in amps.items()}
    heat = sum(amps[k]*average[k]*r for k in amps)
    return dict(plating_um=plating_um, barrel_mOhm=r*1e3, barrel_area_mm2=section,
                average_pin_A=average, imbalanced_pin_A={k: a*SHARE for k,a in average.items()},
                equal_sharing_barrel_loss_W=heat,
                local_loop_drop_mV={k:(average[k]+average["return"])*r*1e3*SHARE for k in V},
                pins_per_block_at_1A_assumption={k: minimum_count(a/BLOCKS,1) for k,a in amps.items()},
                phase_equivalents_per_block_at_40A={k: minimum_count(amps[k]/BLOCKS,40) for k in V},
                module_output_W=row["package_W"]/BLOCKS,
                module_POL_heat_W=row["package_W"]*(1/row["efficiencies"][1]-1)/row["efficiencies"][2]/BLOCKS,
                module_12V_A=row["package_W"]/row["efficiencies"][2]/row["efficiencies"][1]/12/BLOCKS)


def intermediate(row, width_mm, layers=4, pitch_mm=22.5):
    """Uniform 12 V feed and return bars with four taps. No credit for parallel paths."""
    amps = vertical(row)["module_12V_A"] * BLOCKS
    loop_per_mm = 2*copper() / (width_mm * .035 * layers)
    segments = (85-1.5*pitch_mm, pitch_mm, pitch_mm, pitch_mm)
    currents = [amps*(4-i)/4 for i in range(4)]
    drop = sum(a*l*loop_per_mm for a,l in zip(currents,segments))
    heat = sum(a*a*l*loop_per_mm for a,l in zip(currents,segments))
    barrel = vertical(row)["equal_sharing_barrel_loss_W"]
    return dict(width_mm=width_mm, sheets_each_way=layers,
                load_A=amps, far_drop_mV=drop*1000, loss_W=heat,
                remaining_distribution_W=row["distribution_loss_W"]-heat-barrel)


def thermal(row, k=6, inlet=35, flow=3, hot=1.25, phy_fraction=.25):
    """Single package loop, hottest tile sensitivity, no board heat in the fluid."""
    if min(k,flow,hot) <= 0 or not 0 <= phy_fraction <= 1:
        raise ValueError("Check thermal assumptions")
    rise = row["package_W"] / (4180 * flow/60)
    # Thermal partition is separate from the deliberately lumped rail allocation.
    logic = row["core_W"] + 55 + phy_fraction*row["dynamic_W"]
    dram = row["package_W"] - logic
    out = dict(k_W_mK=k, inlet_C=inlet, flow_L_min=flow, hot_factor=hot,
               logic_fraction_dynamic=phy_fraction, bulk_rise_K=rise,
               flow_at_5K_L_min=row["package_W"]*60/(4180*5),
               heat_outside_package_W=row["entry_W"] - row["package_W"])
    for name, total, count, area in [("logic",logic,4,400),("stack",dram,12,144)]:
        flux = total*hot/count/area
        delta = flux*300/k  # W/mm² × 1e6 × 0.0003 m
        out[name] = dict(group_W=total, peak_site_W_per_mm2=flux, TIM_delta_K=delta,
                         room_to_85C_after_outlet_and_TIM_K=85-inlet-rise-delta)
    return out


def channel(length_mm, loss_per_inch, pkg_dB=4.6, local_dB=1.25):
    # Positive insertion loss magnitudes at 16 GHz. Reference split, not compliance.
    pcb = length_mm / 25.4 * loss_per_inch
    card = pcb + pkg_dB + local_dB
    return dict(length_mm=length_mm, loss_dB_per_in=loss_per_inch, package_dB=pkg_dB,
                local_discontinuities_dB=local_dB, trace_dB=pcb, card_dB=card,
                illustrative_8p5_dB_margin=8.5-card, pad_to_pad_dB=8+15.5+card,
                max_trace_mm=(8.5-pkg_dB-local_dB)*25.4/loss_per_inch)


def report():
    cases = {
        "reduced":balance(400,12.8,.50,1),
        "study":balance(600,12.8,.75,1),
        "stretch":balance(600,14,1,1),
        "loss_corner":balance(600,14,1,1,(.95,.86,.96)),
        "energy_corner":balance(600,14,1,2),
        "compute_corner":balance(750,12.8,.75,1)}
    sweep = [balance(core,speed,duty,pj)
             for core in (400,600,750) for speed in (12.8,14)
             for duty in (.5,.75,1) for pj in (.5,1,1.5,2)]
    lines = []
    for vin in (40,46,48,52):
        a = LIMIT_W/vin
        lines.append(dict(volts=vin, input_A=a, avg_A_per_24=a/24,
                          imbalanced_A_per_24=SHARE*a/24,
                          contacts_per_polarity_at_1p5A=minimum_count(a,1.5),
                          contacts_per_polarity_at_2A=minimum_count(a,2)))
    return dict(disposition="Concept only. Do not fabricate, connect or energize.",
                rack_allowance_W=LIMIT_W, cases=cases, entry_at_rack_limit=lines,
                sweep=dict(total=len(sweep), above_allowance=sum(c["margin_W"]<0 for c in sweep),
                    rows=[[c[k] for k in ("core_W","speed_Gbps","activity","pJ_per_bit","entry_W")] for c in sweep],
                    columns=["core_W","speed_Gbps","activity","pJ_per_bit","entry_W"]),
                lateral_rejected=[lateral(800,d) for d in (18,40)],
                intermediate_stretch=[intermediate(cases["stretch"],w) for w in (90,45,15)],
                vertical={name:[vertical(cases[name],p) for p in (15,20,25)]
                          for name in ("study","stretch","energy_corner")},
                thermal={name:[thermal(cases[name]),thermal(cases[name],k=3),
                               thermal(cases[name],inlet=45,flow=1.5)]
                         for name in ("study","stretch","energy_corner")},
                channel=[channel(length,loss) for length in (TRACE_MM,70)
                         for loss in (.7,1,1.5)] + [channel(TRACE_MM,1,pkg_dB=6.5)])


def canonical(obj):
    if isinstance(obj,dict):
        return {k:canonical(v) for k,v in obj.items()}
    if isinstance(obj,(list,tuple)):
        return [canonical(v) for v in obj]
    return round(obj,6) if isinstance(obj,float) else obj


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare saved results without changing them")
    args = parser.parse_args()
    path = Path(__file__).with_name("screen.json")
    data = canonical(report())
    if args.check:
        if data != json.loads(path.read_text(encoding="utf-8")):
            raise SystemExit("screen.json differs from recalculated results")
        print("Reproduced screen.json")
    else:
        path.write_text(json.dumps(data,indent=2,allow_nan=False)+"\n", encoding="utf-8",newline="\n")
    for title,case in data["cases"].items():
        print(f"{title:16} {case['entry_W']:8.2f} W at entry, {case['margin_W']:+8.2f} W margin")
