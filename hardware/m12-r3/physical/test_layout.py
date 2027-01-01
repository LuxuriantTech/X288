"""Negative controls for the DEF coverage audit."""
import gzip
from pathlib import Path
import tempfile
import unittest
import check


class Integrity(unittest.TestCase):
    def setUp(self):
        self.home=tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.file=Path(self.home.name)/"small.def.gz"
        self.defn="""UNITS DISTANCE MICRONS 2000 ;
DIEAREA ( 0 0 ) ( 1680 1152 ) ;
ROW ROW_0 gt2_6t 0 0 N DO 20 BY 1 STEP 84 0 ;
ROW ROW_1 gt2_6t 0 288 FS DO 20 BY 1 STEP 84 0 ;
COMPONENTS 2 ;
    - a wide + PLACED ( 0 0 ) N ;
    - b unit + PLACED ( 252 288 ) FS ;
END COMPONENTS
PINS 0 ;
END PINS
NETS 1 ;
    - data ( a Y ) ( b A ) + USE SIGNAL
      + ROUTED M1 ( 0 0 ) ( * 288 ) ;
END NETS
"""

    def parse(self,*pair):
        d=self.defn.replace(*pair) if pair else self.defn
        self.file.write_bytes(gzip.compress(d.encode()))
        return check.layout(self.file,{"wide":[252,576],"unit":[84,288]})[0]

    def test_tall_cell(self):
        self.assertEqual(self.parse()["occupied_cell_area_um2"],.042336)

    def test_second_row_overlap(self):
        with self.assertRaisesRegex(ValueError,"overlap"):
            self.parse("252 288","168 288")

    def test_wrong_grid(self):
        with self.assertRaisesRegex(ValueError,"illegal"):
            self.parse("252 288","261 288")

    def test_drop_wire(self):
        with self.assertRaisesRegex(ValueError,"census"):
            self.parse("+ ROUTED","+ OMITTED")

    def test_output_falsely_reported_as_unloaded(self):
        with self.assertRaisesRegex(ValueError,"multi-terminal"):
            self.parse("+ USE SIGNAL\n      + ROUTED M1 ( 0 0 ) ( * 288 ) ;","+ USE SIGNAL ;")

    def test_missing_component(self):
        with self.assertRaisesRegex(ValueError,"missing placement"):
            self.parse("COMPONENTS 2","COMPONENTS 3")

    def test_row_polarity(self):
        with self.assertRaisesRegex(ValueError,"illegal"):
            self.parse("252 288 ) FS","252 288 ) N")

    def test_missing_sensitivity(self):
        with self.assertRaisesRegex(ValueError,"derating"):
            check.timing("worst slack min 4")

    def test_changed_gate_trace(self):
        with self.assertRaisesRegex(ValueError,"gate results"):
            check.check_gate("engine",["PASS id=0"])


if __name__=="__main__":
    unittest.main()
