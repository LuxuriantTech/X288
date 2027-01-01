"""Mutations of the device trace, separate from the HDL mutation suites."""
import unittest
from campaign import analyze,program,gzip,P


class TraceDefense(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d=program.build()
        cls.lines=gzip.decompress((P/"traces/hw0_parallel.txt.gz").read_bytes()).splitlines()

    def corrupt(self,event,edit,why):
        lines=self.lines.copy()
        k=next(i for i,v in enumerate(lines) if v.startswith(event.encode()+b" "))
        edit(lines,k)
        with self.assertRaisesRegex(ValueError,why):
            analyze(self.d,b"\n".join(lines)+b"\n",0,6,True)

    def test_bad_store(self):
        def flip(lines,k):
            a,v=lines[k].rsplit(b" ",1)
            lines[k]=a+b" "+f"{int(v,16)^1:08x}".encode()
        self.corrupt("W",flip,"wrong output")

    def test_wrong_address(self):
        def move(lines,k):
            a,v=lines[k].rsplit(b" ",1)
            lines[k]=a+b" "+str(int(v)^2048).encode()
        self.corrupt("R",move,"isolation")

    def test_wrong_context(self):
        self.corrupt("C",lambda x,i:x.insert(i,x[i]),"launch")

    def test_missing_issue(self):
        self.corrupt("A",lambda x,i:x.pop(i),"core issue")

    def test_port_reused(self):
        self.corrupt("R",lambda x,i:x.insert(i,x[i]),"port")

    def test_drop_readback(self):
        self.corrupt("H",lambda x,i:x.pop(i),"incomplete trace")

    def test_time_reversal(self):
        self.corrupt("W",lambda x,i:x.__setitem__(i,b"W 0 0 1 0"),"out-of-order")


if __name__=="__main__":
    unittest.main()
