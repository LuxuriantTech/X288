"""Package contact and collision controls. No CAD bindings required."""
import re
import unittest
from dataclasses import replace

import package as p


class Package(unittest.TestCase):
    def setUp(self):
        self.parts=p.build()

    def test_complete_geometry(self):
        report=p.audit(self.parts)
        self.assertEqual((report["solids"],report["pairs_checked"],report["verified_face_contacts"]),(37,666,51))
        self.assertEqual(report["minimum_die_gap_mm"],1)
        self.assertEqual(report["minimum_interposer_rim_mm"],1)
        self.assertEqual(report["minimum_plate_rim_mm"],18)

    def test_r1_deficits(self):
        report=p.audit(self.parts)
        self.assertEqual(report["r2_contact_area_mm2"],4*440+12*144)
        self.assertEqual(report["r1_uncovered_mm2"],4*(440-400)+4*(144-120))
        self.assertEqual(report["r1_interposer_overhang_sites"],["H02","H05","H08","H11"])
        self.assertEqual(len(report["updated_TIM_sites"]),8)

    def test_old_interface_no_longer_valid(self):
        parts=[replace(b,width_mm=20,x_mm=-11) if b.ref=="TIM_Q0" else b for b in self.parts]
        with self.assertRaisesRegex(ValueError,"TIM area mismatch"):
            p.audit(parts)

    def test_overlap_rejected(self):
        parts=[replace(b,z_min_mm=8.65) if b.ref=="PLATE" else b for b in self.parts]
        with self.assertRaisesRegex(ValueError,"Collision"):
            p.audit(parts)

    def test_assembly_gap_rejected(self):
        parts=[replace(b,z_min_mm=8.8) if b.ref=="PLATE" else b for b in self.parts]
        with self.assertRaisesRegex(ValueError,"Broken vertical contact"):
            p.audit(parts)

    def test_monochrome_step(self):
        rgb=re.findall(r"COLOUR_RGB\('',([^,]+),([^,]+),([^)]+)\)",p.STEP.read_text(encoding="ascii"))
        self.assertTrue(rgb)
        self.assertTrue(all(float(r)==float(g)==float(b) for r,g,b in rgb))


if __name__=="__main__":
    unittest.main()
