"""Independent negative controls for the exported power grid."""
import re
import unittest
from check import P, read, unzip
import rails


class ContactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw=unzip(P/"aligned/global.def.gz").decode()
        # The checker uses only placements, units and the two special nets.
        core=raw.split("SPECIALNETS 2 ;")[1].split("END SPECIALNETS")[0]
        header="\n".join(line for line in raw.splitlines() if " + FIXED " in line and "RM_IHPSG13_" in line)
        cls.defn="UNITS DISTANCE MICRONS 1000 ;\n"+header+"\nSPECIALNETS 2 ;"+core+"END SPECIALNETS"
        cls.lib=read(P/"landing.json")
        cls.x=re.search(r"Metal4 0 \+ SHAPE STRIPE \( (\d+) \d+ \) via4_5_2810_",core)[1]
        cls.pattern=r"^.*Metal4 0 \+ SHAPE STRIPE \( "+cls.x+r" \d+ \) via4_5_2810_.*$"

    def test_reference(self):
        self.assertEqual(rails.check(self.defn,self.lib),read(P/"connections.json"))

    def test_detach_array(self):
        with self.assertRaisesRegex(ValueError,"associations"):
            rails.check(self.defn.replace("( * VDDARRAY! )",""),self.lib)

    def test_missing_contact(self):
        with self.assertRaisesRegex(ValueError,"unconnected strip"):
            rails.check(re.sub(self.pattern,"",self.defn,flags=re.M),self.lib)

    def test_crossed_rails(self):
        # Exchange routing ownership while preserving the explicit pin names.
        i=self.defn.index(" + USE POWER")
        j=self.defn.index("    - VSS ",i)
        k=self.defn.index(" + USE GROUND",j)
        m=self.defn.index("END SPECIALNETS")
        wrong=self.defn[:i]+self.defn[k:m]+self.defn[j:k]+self.defn[i:j]+self.defn[m:]
        with self.assertRaisesRegex(ValueError,"wrong supply"):
            rails.check(wrong,self.lib)

    def test_missing_top_straps(self):
        wrong=re.sub(r"^.*TopMetal1 2200 \+ SHAPE STRIPE.*$","",self.defn,flags=re.M)
        with self.assertRaisesRegex(ValueError,"missing grid layer"):
            rails.check(wrong,self.lib)


if __name__=="__main__":
    unittest.main()
