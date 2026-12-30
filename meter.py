"""Read-only energy counter. One visible NVIDIA board is required to attribute a run."""

import ctypes as C
import os


class Meter:
    def __init__(self):
        api = C.WinDLL("nvml.dll") if os.name == "nt" else C.CDLL("libnvidia-ml.so.1")
        self.lib = api
        self.check(api.nvmlInit_v2())
        count = C.c_uint()
        self.check(api.nvmlDeviceGetCount_v2(C.byref(count)))
        if count.value != 1:
            api.nvmlShutdown()
            raise ValueError("This energy test requires one physical GPU")
        self.dev = C.c_void_p()
        self.check(api.nvmlDeviceGetHandleByIndex_v2(0, C.byref(self.dev)))
        label = C.create_string_buffer(100)
        self.check(api.nvmlSystemGetDriverVersion(label, 100))
        self.driver = label.value.decode()

    def check(self, status):
        if status:
            raise RuntimeError(f"NVML status {status}")

    def mj(self):
        value = C.c_ulonglong()
        self.check(self.lib.nvmlDeviceGetTotalEnergyConsumption(self.dev, C.byref(value)))
        return value.value

    def temperature(self):
        value = C.c_uint()
        self.check(self.lib.nvmlDeviceGetTemperature(self.dev, 0, C.byref(value)))
        return value.value

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.lib.nvmlShutdown()
