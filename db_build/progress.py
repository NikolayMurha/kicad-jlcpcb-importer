"""Live build diagnostics. Keep stdout available for workflow outputs."""

from contextlib import contextmanager
import os
import sys
from threading import Event, Thread
from time import monotonic


def report(message):
    if os.environ.get("CATALOG_PROGRESS") == "1":
        print(message, file=sys.stderr, flush=True)


@contextmanager
def stage(label, *, output=None, interval=30):
    """Report long SQL and ZIP operations even when no row count is available."""
    if os.environ.get("CATALOG_PROGRESS") != "1":
        yield
        return

    started = monotonic()
    done = Event()

    def heartbeat():
        while not done.wait(interval):
            size = ""
            if output is not None:
                try:
                    size = f", {output.stat().st_size / 2**20:,.1f} MiB written"
                except OSError:
                    pass
            report(f"Running | {label} | {monotonic() - started:.0f}s{size}")

    report(f"Start | {label}")
    worker = Thread(target=heartbeat, daemon=True)
    worker.start()
    status = "Failed"
    try:
        yield
        status = "Done"
    finally:
        done.set()
        worker.join()
        report(f"{status} | {label} | {monotonic() - started:.1f}s")
