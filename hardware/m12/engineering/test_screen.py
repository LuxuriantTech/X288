"""Regression tests for the screening arithmetic. Standard library only."""
import math
import unittest
from collections import Counter
from pathlib import Path
import runpy

import screen as s


class Screen(unittest.TestCase):
    def setUp(self):
        self.data = s.report()
        self.stretch = self.data["cases"]["stretch"]

    def test_physical_traffic_and_units(self):
        self.assertEqual(s.BITS,24576)
        self.assertAlmostEqual(self.stretch["raw_TBps"],43.008)
        self.assertAlmostEqual(self.stretch["dynamic_W"],344.064)
        idle=s.balance(600,14,0,1)
        self.assertEqual(idle["rails_W"]["hbm"],48)
        self.assertIsNone(idle["max_pJ_per_bit_at_activity"])

    def test_energy_accounting(self):
        for case in self.data["cases"].values():
            terms=["package_W","distribution_loss_W","converters_loss_W",
                   "intermediate_loss_W","service_W","service_loss_W"]
            self.assertAlmostEqual(sum(case[k] for k in terms),case["entry_W"])
            self.assertAlmostEqual(case["entry_W"]*72/1000+30,case["rack_kW"])
            self.assertAlmostEqual(case["rails_A"]["core"]*.75,case["core_W"])
        self.assertAlmostEqual(self.stretch["entry_W"],1057.064/(.97*.90*.98))
        self.assertAlmostEqual(self.stretch["bus12_A"],1047.064/(.90*.98*12))

    def test_budget_boundary(self):
        limit=self.stretch["max_pJ_per_bit_at_activity"]
        self.assertAlmostEqual(s.balance(600,14,1,limit)["entry_W"],1250)
        self.assertLess(s.balance(600,14,1,limit+.001)["margin_W"],0)
        self.assertGreater(self.stretch["margin_W"],0)
        self.assertLess(self.data["cases"]["loss_corner"]["margin_W"],0)
        self.assertEqual((self.data["sweep"]["above_allowance"],self.data["sweep"]["total"]),(25,72))

    def test_contacts(self):
        self.assertEqual(sum(s.PINS.values()),169)
        self.assertEqual(s.minimum_count(1250/46,1.5),23)
        self.assertEqual(s.minimum_count(1250/40,1.5),27)
        self.assertEqual(s.vertical(self.stretch)["phase_equivalents_per_block_at_40A"]["core"],2)
        self.assertGreater(s.vertical(self.stretch)["imbalanced_pin_A"]["return"],1)

    def test_via_geometry_and_energy(self):
        v=s.vertical(self.stretch)
        self.assertAlmostEqual(v["barrel_area_mm2"],math.pi*(.29**2-.25**2)/4)
        self.assertAlmostEqual(v["average_pin_A"]["core"],800/832)
        self.assertLess(v["equal_sharing_barrel_loss_W"],s.vertical(self.stretch,15)["equal_sharing_barrel_loss_W"])
        self.assertAlmostEqual(v["module_12V_A"]*12*16*.90*.98,self.stretch["package_W"])
        self.assertGreater(s.lateral(800,18)["four_feed_six_return_mV"],22.5)

    def test_intermediate(self):
        full,half,narrow=self.data["intermediate_stretch"]
        self.assertAlmostEqual(full["loss_W"]*2,half["loss_W"])
        self.assertAlmostEqual(full["far_drop_mV"]*6,narrow["far_drop_mV"])
        self.assertLess(narrow["remaining_distribution_W"],0)

    def test_thermal(self):
        warm=s.thermal(self.stretch)
        poor=s.thermal(self.stretch,k=3)
        self.assertAlmostEqual(warm["logic"]["group_W"]+warm["stack"]["group_W"],self.stretch["package_W"])
        self.assertAlmostEqual(warm["bulk_rise_K"]*4180*3/60,1047.064)
        self.assertAlmostEqual(warm["logic"]["TIM_delta_K"]*2,poor["logic"]["TIM_delta_K"])
        self.assertLess(poor["logic"]["room_to_85C_after_outlet_and_TIM_K"],0)

    def test_host_budget(self):
        self.assertAlmostEqual(s.channel(25.4,1)["trace_dB"],1)
        self.assertAlmostEqual(s.channel(67.31,1)["pad_to_pad_dB"],32)
        self.assertLess(s.channel(s.TRACE_MM,1.5)["illustrative_8p5_dB_margin"],0)

    def test_reject_invalid_inputs(self):
        for case in ((600,14,1.1,1),(600,14,1,-1),(600,14,1,1,(1.1,.9,.98))):
            with self.assertRaises(ValueError):
                s.balance(*case)
        with self.assertRaises(ValueError):
            s.thermal(self.stretch,flow=0)
        with self.assertRaises(ValueError):
            s.vertical(self.stretch,0)


class BoardContract(unittest.TestCase):
    """Check declared geometry in the sibling generator, without running a CAD tool."""
    @classmethod
    def setUpClass(cls):
        layout=Path(__file__).resolve().parents[1]/"board"/"layout.py"
        cls.board=runpy.run_path(str(layout))["build"]()
        cls.parts={p["ref"]:p for p in cls.board["components"]}

    def test_supply_mapping(self):
        self.assertEqual(len(self.board["layers"]),24)
        self.assertEqual(self.board["layers"].count("VBUS12"),4)
        self.assertEqual(Counter(self.parts["J1"]["pins"].values()),{"VIN48":24,"GND":24})
        package={(x,y):net for _,net,x,y,*_ in self.parts["U1"]["pads"]}
        vias={(x,y):net for net,x,y in self.board["vias"]}
        blocks=[p for p in self.parts.values() if p["value"]=="POL_3RAIL_MODEL"]
        self.assertEqual(len(blocks),s.BLOCKS)
        expected=dict(zip(("VCORE","VHBM","VIO","GND"),[s.PINS[k] for k in ("core","hbm","io","return")]))
        for block in blocks:
            self.assertEqual(block["side"],"B")
            nets=Counter(block["pins"].values())
            self.assertEqual((nets["VBUS12"],nets["GND"]),(8,expected["GND"]+8))
            outputs=Counter()
            for _,net,x,y,*_ in block["pads"]:
                if abs(x-block["x"])<=9 and abs(y-block["y"])<=9:
                    self.assertEqual(package[x,y],net)
                    self.assertEqual(vias[x,y],net)
                    outputs[net]+=1
            self.assertEqual(outputs,expected)

    def test_host_geometry(self):
        pairs={p["pair"]:p for p in self.board["pairs"] if p["end"]=="J2"}
        self.assertEqual(set(pairs),{"REFCLK"}|{f"PCIE_{d}{i}" for d in ("TX","RX") for i in range(16)})
        for name,pair in pairs.items():
            self.assertEqual(pair["series"],name.startswith("PCIE_TX"))
            a,b=pair["legs"]
            self.assertAlmostEqual(a["copper_mm"],b["copper_mm"])
            for leg in pair["legs"]:
                self.assertLess(abs(leg["copper_mm"]+leg["pad_gap_mm"]-s.TRACE_MM),.5)


if __name__=="__main__":
    unittest.main()
