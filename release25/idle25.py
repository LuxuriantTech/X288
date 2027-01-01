"""GPU admission with a private list of competing Windows applications."""

import csv
import os
from pathlib import Path
import threading
import time
import idle24 as base


def names(first, others):
    inputs = (first, *others)
    if any(
        not item
        or not item.isascii()
        or Path(item).name != item
        or not item.lower().endswith(".exe")
        or any(c in item for c in '*?/"\\')
        for item in inputs
    ):
        raise ValueError("List executable filenames without paths")
    return frozenset(item.lower() for item in inputs)


def occupied(watched):
    if os.name != "nt":
        raise RuntimeError("The live process monitor requires Windows")
    processes = base.command(["tasklist.exe", "/fo", "csv", "/nh"])
    return any(
        row and (row[0].lower() in watched or row[0].lower().endswith("-win64-shipping.exe"))
        for row in csv.reader(processes.splitlines())
    )


class Guard(base.Guard):
    def __init__(self, name, wait=False, others=()):
        super().__init__(name, wait)
        self.watched = names(name, others)

    def sample(self):
        with self.lock:
            try:
                if occupied(self.watched):
                    self.fault.set()
            except Exception:
                self.fault.set()
                raise
            self.checks += 1
        self.poll()

    def __enter__(self):
        # Never lower the thresholds or suspend an application to obtain admission.
        rows = []
        while len(rows) < base.SAMPLES:
            if occupied(self.watched):
                rows.clear()
                if not self.wait:
                    raise base.Busy("A monitored application is running")
            else:
                row = base.read(self.name)
                if base.acceptable(row):
                    rows.append(row)
                elif not self.wait:
                    raise base.Busy("Waiting for a quiet GPU")
                else:
                    rows.clear()
            if len(rows) < base.SAMPLES:
                time.sleep(base.SPACING if rows else 12)
        self.rows = rows
        self.started = base.stamp()
        self.sample()
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, typ, value, tb):
        super().__exit__(typ, value, tb)
        if typ is None:
            self.record["watch_count"] = len(self.watched)
            self.record["shipping_check"] = True
