"""Small CUDA Driver + NVRTC wrapper for the standalone X288 experiment (64 bit)."""

import ctypes as C
from ctypes.util import find_library
from pathlib import Path
import os
import sys

import numpy as np

INT, U, Z, V, S, F = C.c_int, C.c_uint, C.c_size_t, C.c_void_p, C.c_char_p, C.c_float
P = C.POINTER
WINDOWS = sys.platform == "win32"


def nvrtc():
    override = os.environ.get("X288_NVRTC")
    candidates = []
    if override:
        candidates.append(Path(override).resolve(strict=True))
    else:
        for folder in sys.path:
            if folder:
                root = Path(folder) / "nvidia" / "cuda_nvrtc"
                candidates += list(
                    (root / "bin").glob("nvrtc64_*_0.dll")
                    if WINDOWS
                    else (root / "lib").glob("libnvrtc.so.*")
                )
        for var in ("CUDA_PATH", "CUDA_HOME"):
            if var in os.environ:
                root = Path(os.environ[var])
                candidates += list(
                    (root / "bin").glob("nvrtc64_*_0.dll")
                    if WINDOWS
                    else (root / "lib64").glob("libnvrtc.so.*")
                )
        if not WINDOWS and not candidates and find_library("nvrtc"):
            return C.CDLL(find_library("nvrtc"))
    if not candidates:
        raise RuntimeError("No NVRTC. Install the pinned wheel or set X288_NVRTC to the library.")
    lib = candidates[0].resolve()
    if WINDOWS:
        # NVRTC itself locates its builtins using the process DLL search path.
        os.environ["PATH"] = str(lib.parent) + os.pathsep + os.environ.get("PATH", "")
        handle = os.add_dll_directory(str(lib.parent))
        dll = C.WinDLL(str(lib))
        dll.directory_handle = handle
        return dll
    return C.CDLL(str(lib))


def bind(lib, name, *types):
    f = getattr(lib, name)
    f.argtypes, f.restype = list(types), INT
    return f


def compile_cuda(src, capability):
    rt = nvrtc()
    msg = rt.nvrtcGetErrorString
    msg.argtypes, msg.restype = [INT], S

    def check(code):
        if code:
            raise RuntimeError(msg(code).decode())

    a, b = INT(), INT()
    check(bind(rt, "nvrtcVersion", P(INT), P(INT))(C.byref(a), C.byref(b)))
    prog = V()
    check(
        bind(rt, "nvrtcCreateProgram", P(V), S, S, INT, P(S), P(S))(
            C.byref(prog), src, b"decode.cu", 0, None, None
        )
    )
    try:
        # A virtual ISA ceiling keeps this pinned wheel usable on newer devices.
        arch = min(capability, 89)
        opts = [f"--gpu-architecture=compute_{arch}".encode(), b"--std=c++17"]
        code = bind(rt, "nvrtcCompileProgram", V, INT, P(S))(
            prog, len(opts), (S * len(opts))(*opts)
        )
        n = Z()
        check(bind(rt, "nvrtcGetProgramLogSize", V, P(Z))(prog, C.byref(n)))
        log = C.create_string_buffer(n.value)
        check(bind(rt, "nvrtcGetProgramLog", V, V)(prog, log))
        if code:
            raise RuntimeError(log.value.decode(errors="replace"))
        check(bind(rt, "nvrtcGetPTXSize", V, P(Z))(prog, C.byref(n)))
        ptx = C.create_string_buffer(n.value)
        check(bind(rt, "nvrtcGetPTX", V, V)(prog, ptx))
        return ptx, dict(
            nvrtc=f"{a.value}.{b.value}",
            flags=[v.decode() for v in opts],
            compiler_log=log.value.decode(errors="replace").strip(),
        )
    finally:
        check(bind(rt, "nvrtcDestroyProgram", P(V))(C.byref(prog)))


class GPU:
    """One retained primary context and one nonblocking stream. Use as a context manager."""

    def __init__(self):
        if C.sizeof(V) != 8:
            raise RuntimeError("64-bit Python required")
        d = self.d = C.WinDLL("nvcuda.dll") if WINDOWS else C.CDLL("libcuda.so.1")
        self.allocations = []
        self.sizes = {}
        self.ctx, self.dev, self.stream, self.module = V(), INT(), V(), V()
        self.start, self.stop = V(), V()
        self.kernels = {}
        self.sigs = {}
        for name, args in {
            "cuInit": [U],
            "cuDeviceGet": [P(INT), INT],
            "cuDeviceGetName": [V, INT, INT],
            "cuDeviceGetAttribute": [P(INT), INT, INT],
            "cuDriverGetVersion": [P(INT)],
            "cuDevicePrimaryCtxRetain": [P(V), INT],
            "cuDevicePrimaryCtxRelease_v2": [INT],
            "cuCtxPushCurrent_v2": [V],
            "cuCtxPopCurrent_v2": [P(V)],
            "cuModuleLoadData": [P(V), V],
            "cuModuleUnload": [V],
            "cuModuleGetFunction": [P(V), V, S],
            "cuStreamCreate": [P(V), U],
            "cuStreamSynchronize": [V],
            "cuStreamDestroy_v2": [V],
            "cuMemAlloc_v2": [P(V), Z],
            "cuMemGetInfo_v2": [P(Z), P(Z)],
            "cuMemFree_v2": [V],
            "cuMemcpyHtoD_v2": [V, V, Z],
            "cuMemcpyDtoH_v2": [V, V, Z],
            "cuMemHostAlloc": [P(V), Z, U],
            "cuMemFreeHost": [V],
            "cuMemcpyDtoHAsync_v2": [V, V, Z, V],
            "cuMemsetD8Async": [V, C.c_ubyte, Z, V],
            "cuLaunchKernel": [V, U, U, U, U, U, U, U, V, V, V],
            "cuEventCreate": [P(V), U],
            "cuEventRecord": [V, V],
            "cuEventSynchronize": [V],
            "cuEventElapsedTime": [P(F), V, V],
            "cuEventDestroy_v2": [V],
            "cuGetErrorString": [INT, P(S)],
            "cuStreamBeginCapture_v2": [V, INT],
            "cuStreamEndCapture": [V, P(V)],
            "cuGraphInstantiateWithFlags": [P(V), V, C.c_ulonglong],
            "cuGraphLaunch": [V, V],
            "cuGraphDestroy": [V],
            "cuGraphExecDestroy": [V],
        }.items():
            self.sigs[name] = bind(d, name, *args)

    def call(self, name, *args):
        e = self.sigs[name](*args)
        if e:
            s = S()
            self.sigs["cuGetErrorString"](e, C.byref(s))
            raise RuntimeError(f"{name}: {e} {(s.value or b'unknown').decode()}")

    def __enter__(self):
        self.call("cuInit", 0)
        self.call("cuDeviceGet", C.byref(self.dev), 0)
        name, ver = C.create_string_buffer(256), INT()
        self.call("cuDeviceGetName", name, 256, self.dev)
        self.call("cuDriverGetVersion", C.byref(ver))

        def attr(n):
            x = INT()
            self.call("cuDeviceGetAttribute", C.byref(x), n, self.dev)
            return x.value

        cc = 10 * attr(75) + attr(76)
        if cc < 75:
            raise RuntimeError("This test targets compute capability 7.5 or later")
        code = b"\n".join(
            Path(__file__).with_name(f).read_bytes()
            for f in (
                "decode.cu",
                "resident.cu",
                "reuse.cu",
                "verify22.cu",
                "project23.cu",
                "verify23.cu",
            )
        )
        from shape import CUDA_DEFINES

        ptx, compiler = compile_cuda(CUDA_DEFINES + code, cc)
        self.info = dict(
            device=name.value.decode(),
            capability=cc,
            driver_api=ver.value,
            sms=attr(16),
            l2_bytes=attr(38),
            **compiler,
        )
        self.call("cuDevicePrimaryCtxRetain", C.byref(self.ctx), self.dev)
        self.call("cuCtxPushCurrent_v2", self.ctx)
        try:
            self.call("cuStreamCreate", C.byref(self.stream), 1)
            for ev in (self.start, self.stop):
                self.call("cuEventCreate", C.byref(ev), 0)
            self.call("cuModuleLoadData", C.byref(self.module), ptx)
        except BaseException:
            self.close()
            raise
        return self

    def alloc(self, size):
        if not 0 < size <= 1 << 30:
            raise ValueError("Invalid buffer size")
        ptr = V()
        self.call("cuMemAlloc_v2", C.byref(ptr), size)
        self.allocations.append(ptr)
        self.sizes[ptr.value] = size
        return ptr

    def upload(self, x):
        assert x.flags.c_contiguous
        ptr = self.alloc(x.nbytes)
        self.write(ptr, x)
        return ptr

    def write(self, ptr, x):
        if not x.flags.c_contiguous or x.nbytes > self.sizes[ptr.value] or x.dtype.hasobject:
            raise ValueError("Invalid host buffer")
        self.sync()
        self.call("cuMemcpyHtoD_v2", ptr, x.ctypes.data, x.nbytes)
        # A pageable HtoD call may return after staging on the default stream.
        # Wait before issuing kernels on the independent nonblocking stream.
        self.call("cuStreamSynchronize", None)

    def read(self, ptr, shape, dtype=np.float32):
        self.sync()
        x = np.empty(shape, dtype=dtype)
        if x.nbytes > self.sizes[ptr.value] or x.dtype.hasobject:
            raise ValueError("Invalid read size")
        self.call("cuMemcpyDtoH_v2", x.ctypes.data, ptr, x.nbytes)
        return x

    def poison(self, ptr, size):
        if not 0 <= size <= self.sizes[ptr.value]:
            raise ValueError("Invalid fill size")
        self.call("cuMemsetD8Async", ptr, 255, size, self.stream)

    def launch(self, name, blocks, threads, *args, rows=1):
        if name not in self.kernels:
            f = V()
            self.call("cuModuleGetFunction", C.byref(f), self.module, name.encode())
            self.kernels[name] = f
        f = self.kernels[name]
        scalars = [arg if isinstance(arg, V) else INT(arg) for arg in args]
        params = (V * len(args))(*(C.addressof(arg) for arg in scalars))

        # Capture scalars as well as addresses. Their lifetimes must span all enqueues.
        def invoke(keepalive=scalars):
            self.call(
                "cuLaunchKernel", f, blocks, rows, 1, threads, 1, 1, 0, self.stream, params, None
            )

        return invoke

    def sync(self):
        self.call("cuStreamSynchronize", self.stream)

    def time_us(self, sequence, repeat):
        ms = F()
        self.call("cuEventRecord", self.start, self.stream)
        for _ in range(repeat):
            for op in sequence:
                op()
        self.call("cuEventRecord", self.stop, self.stream)
        self.call("cuEventSynchronize", self.stop)
        self.call("cuEventElapsedTime", C.byref(ms), self.start, self.stop)
        if not 0 < ms.value < 60_000:
            raise RuntimeError("Unexpected event duration")
        return ms.value * 1000 / repeat

    def capture(self, sequence, repeat):
        graph, executable = V(), V()
        self.call("cuStreamBeginCapture_v2", self.stream, 1)
        try:
            for _ in range(repeat):
                for op in sequence:
                    op()
        finally:
            self.call("cuStreamEndCapture", self.stream, C.byref(graph))
        try:
            self.call("cuGraphInstantiateWithFlags", C.byref(executable), graph, 0)
        finally:
            self.call("cuGraphDestroy", graph)

        def run():
            self.call("cuGraphLaunch", executable, self.stream)

        def destroy():
            self.call("cuGraphExecDestroy", executable)

        return run, destroy

    def free_all(self):
        self.sync()
        while self.allocations:
            ptr = self.allocations.pop()
            self.call("cuMemFree_v2", ptr)
            del self.sizes[ptr.value]

    def close(self):
        try:
            if self.stream:
                self.free_all()
        finally:
            for h, action in [
                (self.start, "cuEventDestroy_v2"),
                (self.stop, "cuEventDestroy_v2"),
                (self.stream, "cuStreamDestroy_v2"),
                (self.module, "cuModuleUnload"),
            ]:
                if h:
                    self.call(action, h)
            self.call("cuCtxPopCurrent_v2", C.byref(self.ctx))
            self.call("cuDevicePrimaryCtxRelease_v2", self.dev)

    def __exit__(self, *exc):
        self.close()
