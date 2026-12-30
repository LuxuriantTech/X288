"""NVIDIA library bindings for resident inference."""

import ctypes
import os
from pathlib import Path
import sys


def load_cudnn():
    if os.name == "nt":
        ctypes.windll.kernel32.SetErrorMode(0x8003)
        os.environ.setdefault("CUDNN_FRONTEND_CUDART_LIB_NAME", "cudart64_12.dll")
        bins = [
            str(d.resolve())
            for p in sys.path
            if p
            for d in Path(p).glob("nvidia/*/bin")
            if d.is_dir()
        ]
        os.environ["PATH"] = os.pathsep.join(bins + [os.environ["PATH"]])
        load_cudnn.handles = [os.add_dll_directory(d) for d in bins]
    import cudnn

    return cudnn


from ctypes import c_int as I, c_void_p as P, c_float as F, byref, c_size_t


def at(p, offset):
    return P(p.value + offset)


class Libraries:
    """One CUDA stream for cuBLAS, cuDNN and project kernels."""

    def __init__(self, gpu):
        self.gpu = gpu
        self.c = load_cudnn()
        self.handle = self.c.create_handle()
        self.c.set_stream(self.handle, gpu.stream.value)
        self.blas = (
            ctypes.WinDLL("cublas64_12.dll") if os.name == "nt" else ctypes.CDLL("libcublas.so.12")
        )
        self.ctx = P()
        self.check(self.blas.cublasCreate_v2(byref(self.ctx)))
        self.check(self.blas.cublasSetStream_v2(self.ctx, gpu.stream))
        self.ws = gpu.alloc(16 << 20)
        self.check(self.blas.cublasSetWorkspace_v2(self.ctx, self.ws, c_size_t(16 << 20)))
        self.gemm_ex = self.blas.cublasGemmEx
        self.gemm_ex.argtypes = [P, I, I, I, I, I, P, P, I, I, P, I, I, P, P, I, I, I, I]
        version = I()
        self.check(self.blas.cublasGetVersion_v2(self.ctx, byref(version)))
        self.info = dict(cudnn=self.c.backend_version_string(), cublas=version.value)

    @staticmethod
    def check(code):
        if code:
            raise RuntimeError(f"cuBLAS error {code}")

    def projection(self, w, x, y, m, n, k, float_out=False):
        # C[n,m] = X[n,k] W[m,k]^T. cuBLAS sees column-major transposes.
        alpha, beta = F(1), F(0)

        def run():
            self.check(
                self.gemm_ex(
                    self.ctx,
                    1,
                    0,
                    m,
                    n,
                    k,
                    byref(alpha),
                    w,
                    2,
                    k,
                    x,
                    2,
                    k,
                    byref(beta),
                    y,
                    0 if float_out else 2,
                    m,
                    68,
                    -1,
                )
            )

        return run

    def attention(self, t, capacity, decode):
        return Attention(self, t, capacity, decode)

    def close(self):
        self.gpu.sync()
        self.c.destroy_handle(self.handle)
        self.check(self.blas.cublasDestroy_v2(self.ctx))

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class Attention:
    def __init__(self, lib, t, capacity, decode):
        self.lib = lib
        self.decode = decode
        c = lib.c
        graph = self.graph = c.pygraph(
            io_data_type=c.data_type.HALF,
            intermediate_data_type=c.data_type.FLOAT,
            compute_data_type=c.data_type.FLOAT,
            handle=lib.handle,
        )
        n = capacity if decode else t
        from shape import HEADS, Q

        qdim = [1, HEADS, t, 128]
        qs = [t * Q, 128, Q, 1]
        self.q = graph.tensor(dim=qdim, stride=qs, name="q")
        self.k, self.v = [
            graph.tensor(dim=[1, 8, n, 128], stride=[1024 * n, 128, 1024, 1], name=k)
            for k in ("k", "v")
        ]
        options = {}
        if decode:
            self.qlen, self.vlen = [
                graph.tensor(dim=[1, 1, 1, 1], stride=[1] * 4, data_type=c.data_type.INT32, name=nm)
                for nm in ("qlen", "kvlen")
            ]
            options = dict(use_padding_mask=True, seq_len_q=self.qlen, seq_len_kv=self.vlen)
        else:
            options = dict(use_causal_mask=True)
        self.out, _ = graph.sdpa(
            q=self.q,
            k=self.k,
            v=self.v,
            attn_scale=128**-0.5,
            generate_stats=False,
            name="sdpa",
            **options,
        )
        self.out.set_output(True).set_dim(qdim).set_stride(qs)
        graph.validate()
        graph.build_operation_graph()
        graph.create_execution_plans([c.heur_mode.A, c.heur_mode.B, c.heur_mode.FALLBACK])
        graph.check_support()
        graph.build_plans(c.build_plan_policy.ALL)
        self.plans = {}
        for i in range(graph.get_execution_plan_count()):
            tag = graph.get_plan_name_at_index(i)
            self.plans.setdefault(tag, i)
        if not self.plans:
            raise RuntimeError("No compatible cuDNN plan")
        self.workspace = max(graph.get_workspace_size_plan_at_index(i) for i in self.plans.values())
        self.index = 0
        self.calibration = {}

    def bind(self, q, k, v, out, ctl, work, idx=None):
        d = {self.q: q.value, self.k: k.value, self.v: v.value, self.out: out.value}
        if self.decode:
            d[self.qlen] = ctl.value + 32
            d[self.vlen] = ctl.value + 16
        index = self.index if idx is None else idx

        def run():
            self.graph.execute_plan_at_index(d, work.value, index, handle=self.lib.handle)

        return run

    def tune(self, *ptrs):
        from statistics import median

        gpu = self.lib.gpu
        scores = {}
        for tag, i in self.plans.items():
            f = self.bind(*ptrs, idx=i)
            f()
            gpu.sync()
            call, free = gpu.capture([f], 3)
            try:
                call()
                scores[tag] = median(gpu.time_us([call], 1) / 3 for _ in range(7))
            finally:
                gpu.sync()
                free()
        self.index = self.plans[min(scores, key=scores.get)]
        self.calibration = dict(
            medians_us=scores, selected=self.graph.get_plan_name_at_index(self.index)
        )
        return self.calibration
