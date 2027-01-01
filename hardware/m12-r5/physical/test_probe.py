"""Corrupt private copies of the smaller GDS to test the independent supply probe."""
from pathlib import Path
import tempfile
import unittest
import klayout.db as k
from probe import P, probe


class MetalTests(unittest.TestCase):
    def reject(self, reason, change):
        design = k.Layout()
        design.read(str(P/"memory/M12-R5-memory.gds.gz"))
        change(design, design.top_cell())
        with tempfile.TemporaryDirectory() as work:
            source = Path(work)/"fault.gds"
            design.write(str(source))
            with self.assertRaisesRegex(ValueError, reason):
                probe(source)

    def test_short(self):
        def join(layout, top):
            pins = [s.text for s in top.shapes(layout.layer(126, 25)).each()]
            a, b = sorted((t.x for t in pins))
            y = pins[0].y
            top.shapes(layout.layer(126, 0)).insert(k.Box(a, y - 100, b, y + 100))
        self.reject("short", join)

    def test_floating_upper_rail(self):
        def lift(layout, top):
            layer = layout.layer(133, 0)
            for cell in layout.each_cell():
                cell.shapes(layer).clear()
            top.shapes(layer).insert(k.Box(0, 0, 10, 10))
        self.reject("upper layers disagree", lift)


if __name__ == "__main__":
    unittest.main()
