"""Fault controls for the stored memory-only route and structural netlist."""
import re
import unittest
from check import P, unzip
from signals import endpoints


class SignalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.netlist = unzip(P/"memory/routed.v.gz").decode()
        cls.design = unzip(P/"memory/routed.def.gz").decode()

    def test_swap_data(self):
        swapped = re.sub(r"\.u_data A_DOUT\[([01])\]", lambda m: ".u_data A_DOUT["+str(1-int(m[1]))+"]", self.design)
        with self.assertRaisesRegex(ValueError, "signal disagreement"):
            endpoints(self.netlist, swapped)

    def test_wrong_bist(self):
        high = re.search(r"\.A_DLY\((\w+)\)", self.netlist)[1]
        enabled = re.sub(r"\.A_BIST_EN\(\w+\)", ".A_BIST_EN("+high+")", self.netlist, count=1)
        with self.assertRaisesRegex(ValueError, "tie level"):
            endpoints(enabled, self.design)


if __name__ == "__main__":
    unittest.main()
