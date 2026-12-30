"""Exercise the actual graph lifecycle and chat loop with a CPU stream simulator."""

import ctypes
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Private module objects prevent fake GPU imports from leaking into other tests.
with patch.dict(
    sys.modules,
    {
        "numpy": SimpleNamespace(int32=int),
        "native": SimpleNamespace(at=lambda p, offset: p + offset),
        "shape": SimpleNamespace(HEADS=8, FF=256, LAYERS=1),
        "engine": SimpleNamespace(
            ceil=lambda n, k: (n + k - 1) // k, require=require, WIDTHS={6: 1}
        ),
    },
):
    wide, live = load("wide"), load("live")


class Route(int):
    packed, kv, layout, splits = 12, "k16v8", 6, 4

    def cache_bytes(self, cap):
        return cap


class Stream:
    stream = 1

    def __init__(self):
        self.events = []
        self.pending = []
        self.graphs = set()

    def call(self, name, ptr, *args):
        if name == "cuMemHostAlloc":
            require(args == (32, 0), "status buffer size")
            self.buffer = (ctypes.c_int32 * 8)()
            ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(self.buffer)
        elif name == "cuMemcpyDtoHAsync_v2":
            ctl, size, stream = args
            require(
                ptr.value == ctypes.addressof(self.buffer) and (size, stream) == (32, 1), "copy"
            )
            self.pending.append(ctl[:])
            self.events.append("copy")
        else:
            require(name == "cuMemFreeHost" and not self.graphs and not self.pending, "unsafe free")
            self.events.append("free")

    def capture(self, seq, repeat):
        require(repeat == 1, "unexpected replay count")

        def run():
            if run not in self.graphs:
                raise AssertionError("launched a released graph")
            for op in seq:
                op()

        self.graphs.add(run)
        return run, lambda: self.graphs.remove(run)

    def sync(self):
        for snapshot in self.pending:
            self.buffer[:] = snapshot
        self.pending.clear()
        self.events.append("sync")

    def read(self, ctl, shape, dtype):
        self.events.append("read")
        return ctl[:]


class Engine:
    streams, cap, kv_stride = 1, 512, 512
    arenas, owner = (0,), None

    def __init__(self):
        self.gpu = Stream()
        self.ctl = [0] * 8

    def init(self, prefix, **kwargs):
        self.ctl[:] = [len(prefix), 0, 0, prefix[-1], 0, 0, 0, 0]

    def state(self):
        return self.ctl

    def operations(self, route, length, step):
        def op():
            self.gpu.events.append("decode" if step else "prefill")
            if step:
                self.ctl[0] += 1
                self.ctl[3] = 151645

        return [op]


class TestBank(unittest.TestCase):
    def setUp(self):
        self.e = Engine()
        self.bank = wide.DecodeBank(self.e)

    def program(self, n=16, route=1, **kwargs):
        return wide.Program(self.e, Route(route), n, bank=self.bank, **kwargs)

    def test_variant_and_prior_ownership(self):
        # The dense table belongs to the engine. A new bank must not allocate another.
        self.e.draft_table = object()
        with wide.DecodeBank(self.e, variant="vector") as bank:
            with wide.Program(self.e, Route(1), 16, bank=bank) as graph:
                with self.assertRaises(ValueError):
                    live.complete(graph, [42] * 16, 8, "prior")
                graph.finish = lambda count: [[42, 151645][:count]]
                result = live.complete(graph, [42] * 16, 2, "vector")
                self.assertEqual(result["ids"], [42, 151645])
                self.assertEqual(result["trace"], [[1, 1, 0]])
                with self.assertRaises(AttributeError):
                    bank.variant = "base"
        with self.assertRaises(ValueError):
            wide.DecodeBank(self.e, variant="unknown")

    def test_graph_ownership(self):
        with patch.object(wide, "kernel_list", side_effect=lambda *args: []), self.bank:
            with self.program(widths=(2,)) as a:
                scalar, pair = a.graphs[1], a.graphs[2]
                self.assertIsNot(scalar, pair)
                self.assertEqual(len(self.e.gpu.graphs), 3)
            self.assertEqual(self.e.gpu.graphs, {scalar, pair})
            with self.program(32, widths=(2,)) as b:
                self.assertIsNot(a.prefills[0], b.prefills[0])
                self.assertIs(scalar, b.graphs[1])
                self.assertIs(pair, b.graphs[2])
            with self.program(route=2) as c:
                self.assertIsNot(scalar, c.graphs[1])
        self.assertFalse(self.e.gpu.graphs)
        self.assertFalse(self.bank.cache)
        self.assertIsNone(self.bank.status)
        self.assertFalse(self.bank.host)
        self.assertEqual(self.e.gpu.events[-2:], ["sync", "free"])
        self.bank = wide.DecodeBank(self.e)
        with self.bank, self.program() as fresh:
            self.assertIsNot(scalar, fresh.graphs[1])

    def test_status_copy_and_early_stop(self):
        for pinned in (True, False):
            self.bank = wide.DecodeBank(self.e, pinned=pinned)
            with self.subTest(pinned=pinned), self.bank, self.program() as graph:
                self.assertEqual(self.e.gpu.events[-1], "prefill")  # warmup
                graph.finish = lambda count: [[42, 151645][:count]]
                self.e.gpu.events.clear()
                result = live.complete(graph, [42] * 16, 8, "scalar")
                self.assertEqual(result["ids"], [42, 151645])
                self.assertEqual(result["trace"], [[1, 1, 0]])
                wait = ["copy", "sync"] if pinned else ["read"]
                self.assertEqual(self.e.gpu.events, ["prefill", *wait, "decode", *wait])

    def test_released_bank_cannot_resume(self):
        # Break exit order without leaving a pinned buffer in a private prefill graph.
        self.bank = wide.DecodeBank(self.e, pinned=False)
        with self.bank:
            graph = self.program()
            self.addCleanup(graph.close)
            graph.begin([[42] * 16], 4)
        with self.assertRaises(ValueError):
            graph.decode(1)
        with self.assertRaises(ValueError):
            graph.begin([[42] * 16], 4)
        with self.assertRaises(ValueError):
            with self.bank:
                pass

    def test_reject_incompatible_bank(self):
        with self.assertRaises(ValueError):
            self.program()
        with self.bank:
            with self.assertRaises(ValueError):
                wide.Program(Engine(), Route(1), 16, bank=self.bank)
            with self.assertRaises(ValueError):
                self.program(parallel=True)
        with self.assertRaises(ValueError):
            self.bank.bind(Route(1), 1, lambda: [])
        self.e.streams = 2
        with self.assertRaises(ValueError):
            with wide.DecodeBank(self.e):
                pass
