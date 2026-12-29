"""Stopping a command and what it started: a scan is a Python process with nmap under it, and
ending the first alone would leave the second knocking on a network the reader just left."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess

GRACE = 5.0


def stop(process: subprocess.Popen) -> None:
    """End a process started with ``start_new_session=True``, and its children."""
    if process.poll() is not None:
        return
    if os.name != "posix":
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],  # noqa: S603, S607
                           capture_output=True, timeout=30, check=False)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=GRACE)
        return
    for sig, wait in ((signal.SIGTERM, GRACE), (signal.SIGKILL, None)):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, sig)
        try:
            process.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            continue
