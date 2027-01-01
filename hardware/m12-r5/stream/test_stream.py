"""Negative controls for the host refills and tile evidence."""
import gzip
import unittest
import run


class CheckStream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = run.program()
        cls.lines = gzip.decompress((run.P/"low.txt.gz").read_bytes()).splitlines()

    def reject(self, name, edit):
        lines = list(self.lines)
        index = next(i for i, row in enumerate(lines) if row.startswith(name.encode()+b" "))
        message = edit(lines[index].split())
        lines[index] = b" ".join(message)
        with self.assertRaises((AssertionError, ValueError)):
            run.validate(*self.fixture, b"\n".join(lines)+b"\n", 0)

    def test_bad_weight_tile_write(self):
        self.reject("W", lambda v: v[:-1]+[b"7fc00000"])

    def test_unaccounted_transfer(self):
        self.reject("T", lambda v: v[:2]+[b"3524"]+v[3:])

    def test_missing_clock(self):
        self.reject("Z", lambda v: [v[0], str(int(v[1])-1).encode()])

    def test_readback(self):
        self.reject("H", lambda v: [v[0], v[1], b"7fc00000"])


if __name__ == "__main__":
    unittest.main()
