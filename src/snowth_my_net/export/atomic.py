"""Atomic file replacement: temporary file in the same directory, fsync, rename, fsync dir."""

from __future__ import annotations

import contextlib
import os
import tempfile
import time
from pathlib import Path


def fresh_temp(path: Path, mode: int = 0o600) -> tuple[int, Path]:
    """A new temporary file beside ``path``, with ``mode``: created exclusively under a random
    name, so that neither a stale file (and its old mode) nor a planted link is ever reused."""
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.tmp-", dir=path.parent)
    if os.name == "posix":              # elsewhere the folder's own access list applies
        os.fchmod(fd, mode)
    return fd, Path(tmp)


def replace(source: str | Path, target: Path) -> None:
    """``os.replace``, tried again for a moment on Windows, where a file that a reader has open
    cannot be replaced until it is closed."""
    for attempt in range(20):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name == "posix" or attempt == 19:
                raise
            time.sleep(0.05)


def atomic_write(path: Path, data: bytes, mode: int = 0o644) -> None:
    """Replace ``path`` with ``data``; readers see either the old or the new file, never half."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise
    if os.name != "posix":
        return                          # a folder cannot be opened, nor needs it
    dir_fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)
