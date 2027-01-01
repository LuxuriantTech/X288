"""Read-only admission and process checks. No process identities are written to evidence."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import threading
import time
import os

SAMPLES = 6
SPACING = 2.0
MAX_BUSY = 12
MIN_FREE = 8500
MAX_POWER = 65.0
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CRITERIA = dict(
    samples=SAMPLES, spacing_s=SPACING, max_gpu_pct=MAX_BUSY, min_free_mib=MIN_FREE, max_w=MAX_POWER
)


class Busy(RuntimeError):
    """The GPU cannot be used for an idle-start trial right now."""


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def command(args):
    return subprocess.run(
        args,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        check=True,
        timeout=12,
        creationflags=FLAGS,
    ).stdout.decode("utf-8", errors="replace")


def competing(name):
    if (
        os.name != "nt"
        or not name
        or Path(name).name != name
        or not name.isascii()
        or any(c in name for c in '*?/"\\')
    ):
        raise ValueError("Supply the competing Windows executable name only")
    output = command(["tasklist.exe", "/fi", "imagename eq " + name, "/fo", "csv", "/nh"])
    return any(row and row[0].lower() == name.lower() for row in csv.reader(output.splitlines()))


def read(name):
    values = (
        command(
            [
                "nvidia-smi",
                "--query-gpu=utilization.gpu,power.draw,memory.free,temperature.gpu",
                "--format=csv,noheader,nounits",
            ]
        )
        .strip()
        .splitlines()
    )
    if len(values) != 1:
        raise ValueError("This protocol requires one physical board")
    u, p, f, t = map(float, values[0].split(","))
    return dict(utc=stamp(), busy_pct=u, watts=p, free_mib=f, celsius=t, game=competing(name))


def acceptable(row):
    return (
        row["game"] is False
        and 0 <= row["busy_pct"] <= MAX_BUSY
        and 0 < row["watts"] <= MAX_POWER
        and (MIN_FREE <= row["free_mib"] < 2**31 and 0 < row["celsius"] < 100)
    )


def check(record):
    if record["criteria"] != CRITERIA or len(record["preflight"]) != SAMPLES:
        raise ValueError("Idle protocol mismatch")
    times = []
    for row in record["preflight"]:
        if not acceptable(row):
            raise ValueError("Busy preflight sample")
        times.append(datetime.fromisoformat(row["utc"]))
    if any(
        not SPACING - 0.1 <= (end - start).total_seconds() <= SPACING + 8
        for start, end in zip(times, times[1:])
    ):
        raise ValueError("Invalid idle window")
    if (
        record["interrupted"] is not False
        or record["checks"] < 2
        or record["detected"] is not False
    ):
        raise ValueError("Invalid process monitor")
    end = datetime.fromisoformat(record["finished"])
    start = datetime.fromisoformat(record["started"])
    if not times[-1] <= start < end or (start - times[-1]).total_seconds() > 5:
        raise ValueError("Invalid measurement interval")
    return True


def await_quiet(name, wait=False):
    rows = []
    while len(rows) < SAMPLES:
        row = read(name)
        if acceptable(row):
            rows.append(row)
        elif not wait:
            raise Busy("Busy GPU. No workload started.")
        else:
            rows.clear()
        if len(rows) < SAMPLES:
            time.sleep(SPACING if rows else 15)
    return rows


class Guard:
    def __init__(self, name, wait=False):
        self.name = name
        self.wait = wait
        self.checks = 0
        self.fault = threading.Event()
        self.stop = threading.Event()
        self.lock = threading.Lock()

    def sample(self):
        with self.lock:
            try:
                if competing(self.name):
                    self.fault.set()
            except Exception:
                self.fault.set()
                raise
            self.checks += 1
        self.poll()

    def poll(self):
        if self.fault.is_set():
            raise Busy("Competing process or monitor fault. Discard this campaign.")

    def watch(self):
        while not self.stop.wait(2.0):
            try:
                self.sample()
            except Exception:
                self.fault.set()
                return

    def __enter__(self):
        self.rows = await_quiet(self.name, self.wait)
        self.started = stamp()
        self.sample()
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, typ, value, tb):
        self.stop.set()
        self.thread.join()
        if typ is None:
            self.sample()
            self.record = dict(
                started=self.started,
                finished=stamp(),
                preflight=self.rows,
                criteria=CRITERIA,
                checks=self.checks,
                detected=False,
                interrupted=False,
            )
            check(self.record)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--monitor", required=True)
    p.add_argument("--wait", action="store_true")
    args = p.parse_args()
    print(json.dumps(await_quiet(args.monitor, args.wait)))
