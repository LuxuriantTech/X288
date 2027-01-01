"""Small synthetic fixtures for the DEF and marker audit. No archived inputs needed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import audit


BUF = "gt2_6t_buf_x1_w31_lvt"
FF = "gt2_6t_dffasync_x1_w31_lvt"
HOLD = {"hold1", "hold2"}
CELLS = {"hold1": (BUF, 0, 0), "hold2": (BUF, 252, 0), "reg": (FF, 504, 0)}
PORTS = {"rsp_rdata[0]": "INPUT", "out": "OUTPUT"}
NETS = {
    "a": [("PIN", "rsp_rdata[0]"), ("hold1", "A")],
    "b": [("hold1", "Y"), ("hold2", "A")],
    "c": [("hold2", "Y"), ("reg", "D")],
    "q": [("reg", "Q"), ("PIN", "out")],
}
DRC = """violation type: Short
    srcs: net:b net:c
    bbox = (1.0000, 2.0000) - (1.1000, 2.1000) on Layer M2
"""
DEF = """DESIGN sample ;
UNITS DISTANCE MICRONS 2000 ;
DIEAREA ( 0 0 ) ( 20000 20000 ) ;
COMPONENTS 1 ;
    - hold1 gt2_6t_buf_x1_w31_lvt + PLACED ( 0 0 ) N ;
END COMPONENTS
PINS 2 ;
    - rsp_rdata[0] + NET a + DIRECTION INPUT + USE SIGNAL
    - out + NET b + DIRECTION OUTPUT + USE SIGNAL
END PINS
NETS 2 ;
    - a ( PIN rsp_rdata[0] )
      ( hold1 A ) + USE SIGNAL ;
    - b ( hold1 Y ) ( PIN out ) + USE SIGNAL ;
END NETS
END DESIGN
"""


def graph(nets=NETS):
    return audit.topology(CELLS, PORTS, nets, HOLD, HOLD)


class TestAudit(unittest.TestCase):
    def test_depth_and_register_boundary(self):
        _, reachable, stats = graph()
        self.assertIn(("hold2", "Y"), reachable)
        self.assertNotIn(("reg", "Q"), reachable)
        self.assertEqual(stats["all_holds"]["depth"], {"1": 1, "2": 1})
        direct = {"d": [("PIN", "rsp_rdata[0]"), ("reg", "D")], "q": NETS["q"]}
        _, _, other = audit.topology({"reg": CELLS["reg"]}, PORTS, direct, set(), set())
        self.assertEqual(stats["collapsed_sha256"], other["collapsed_sha256"])
        changed = dict(NETS, c=[("hold2", "Y"), ("reg", "RESETN")])
        self.assertNotEqual(stats["collapsed_sha256"], graph(changed)[2]["collapsed_sha256"])

    def test_buffer_loop(self):
        with self.assertRaisesRegex(ValueError, "buffer loop"):
            graph(dict(NETS, a=[NETS["a"][0], ("reg", "D")],
                       c=[("hold2", "Y"), ("hold1", "A")]))

    def test_bad_terminal(self):
        with self.assertRaisesRegex(ValueError, "unknown instance"):
            graph(dict(NETS, b=[("hold1", "Y"), ("gone", "A")]))

    def test_extra_driver(self):
        with self.assertRaisesRegex(ValueError, "expected one driver"):
            graph(dict(NETS, b=NETS["b"] + [("reg", "Q")]))
        with self.assertRaisesRegex(ValueError, "driver on multiple nets"):
            graph(dict(NETS, dup=[("reg", "Q")]))

    def test_placement(self):
        dims = {BUF: (252, 288), FF: (840, 576)}
        die = (0, 0, 20000, 20000)
        _, data = audit.placement(CELLS, dims, die, HOLD)
        self.assertEqual(data["abutting_hold_pairs"], 1)
        self.assertIsNone(data["reference_window"])
        with self.assertRaisesRegex(ValueError, "overlap"):
            audit.placement(dict(CELLS, bad=(BUF, 588, 288)), dims, die, HOLD)
        self.assertEqual(audit.area((2, 2, 6, 6), (0, 0, 3, 5)), 3)

    def test_markers(self):
        drivers, reachable, _ = graph()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "route.drc"

            def read(text):
                path.write_text(text, encoding="ascii")
                return audit.markers(path, CELLS, NETS, drivers, reachable, HOLD)

            self.assertEqual(read("")["total"], 0)
            data = read(DRC)
            self.assertEqual(data["source_flags"]["hold_to_hold_single_load"], 1)
            self.assertEqual(data["source_flags"]["hold_instance_or_net"], 1)
            self.assertEqual(data["bounds_um"], [1, 2, 1.1, 2.1])
            with self.assertRaisesRegex(ValueError, "unknown marker source"):
                read(DRC.replace("net:b", "net:missing"))
            with self.assertRaisesRegex(ValueError, "truncated"):
                read(DRC.split("    bbox")[0])

    def test_def(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.def"
            path.write_text(DEF, encoding="ascii")
            self.assertEqual(audit.parse_def(path)[-1]["a"], NETS["a"])
            for bad in (DEF.replace("2000 ;", "1000 ;"), DEF.replace("NETS 2", "NETS 3"),
                        DEF.split("END NETS")[0], DEF.split("END DESIGN")[0]):
                path.write_text(bad, encoding="ascii")
                with self.assertRaises(ValueError):
                    audit.parse_def(path)


if __name__ == "__main__":
    unittest.main()
