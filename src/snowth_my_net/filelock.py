"""Exclusive locks on an open file: ``flock`` on Unix, ``msvcrt.locking`` on Windows.

Both are dropped by the system when the process dies, so a crash never leaves one behind. On
Windows a lock covers bytes, and other processes cannot read those: one byte far past the end
of the file is locked, so that what the file says (who holds it) stays readable.
"""

from __future__ import annotations

import os
import time

try:
    import fcntl
except ImportError:                              # Windows
    fcntl = None
    import msvcrt

FAR = 1 << 30


def try_lock(fd: int) -> bool:
    """Take the lock, or say at once that someone else has it."""
    if fcntl is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True
    os.lseek(fd, FAR, os.SEEK_SET)
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError:
        return False
    return True


def lock(fd: int) -> None:
    """Take the lock, however long it takes."""
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return
    while not try_lock(fd):
        time.sleep(0.05)


def unlock(fd: int) -> None:
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return
    os.lseek(fd, FAR, os.SEEK_SET)
    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
