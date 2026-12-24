"""Where the passwords of the web interface live: one small file the tool writes itself.

A password must never travel through a clipboard. A 131-character hash pasted into an editor
over SSH is one line break away from being unreadable, and an unreadable hash looks exactly like
a wrong password. So the tool owns the file: ``web passwd`` writes it, the interface writes it
when it invents the first password, and nobody ever types a hash by hand.

The file sits beside the state (``web_accounts.json``, mode 0600) rather than in the secrets
directory, because Docker mounts secrets read-only: a password nobody can change is not a
password. It holds verifiers, never a password — losing it costs a new one, not a secret.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import stat
import threading
from dataclasses import dataclass
from pathlib import Path

from snowth_my_net.export.atomic import fresh_temp

try:
    import fcntl
except ImportError:                              # not on Windows: one process only there
    fcntl = None

STORE_NAME = "web_accounts.json"
FORMAT = 1
MIN_LENGTH = 8                                   # a password the interface will accept
ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"    # no l/1, no o/0: it is read from a log
GROUPS, GROUP_SIZE = 3, 4
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@-]{0,63}")   # an account name made in the browser


def valid_name(name: str) -> bool:
    """A name that reads the same in a log, a form and the config: no spaces, no markup."""
    return NAME.fullmatch(name) is not None


@dataclass(frozen=True)
class Account:
    """One account as the interface sees it, whatever the password came from."""

    name: str
    hash: str
    must_change: bool = False
    from_file: bool = False                      # password_file/password_env: read-only here
    role: str | None = None                      # set only for an account made on the Accounts
                                                 # page; a configured one takes its role from there


def initial_password() -> str:
    """A password that survives being read from a log and typed back: ``k7m3-qp9x-4tvr``."""
    return "-".join("".join(secrets.choice(ALPHABET) for _ in range(GROUP_SIZE))
                    for _ in range(GROUPS))


class Store:
    """The password file. Every write replaces it atomically; reads never raise."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._depth = 0

    @contextlib.contextmanager
    def locked(self):
        """Every read-modify-write holds this: a thread lock and, for the other processes (a
        second interface, ``web passwd`` in a shell), an exclusive lock on a sibling file.
        Re-entrant, so a caller may hold it around a check and the change it decides."""
        with self._lock:
            if self._depth:
                self._depth += 1
                try:
                    yield
                finally:
                    self._depth -= 1
                return
            handle = None
            if fcntl is not None:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    fd = os.open(self.path.with_name(self.path.name + ".lock"),
                                 os.O_WRONLY | os.O_CREAT, 0o600)
                    handle = os.fdopen(fd, "w")
                    fcntl.flock(handle, fcntl.LOCK_EX)
                except OSError:
                    if handle is not None:
                        handle.close()
                    handle = None                # a read-only directory: nothing is written
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
                if handle is not None:
                    with contextlib.suppress(OSError):
                        fcntl.flock(handle, fcntl.LOCK_UN)
                    handle.close()

    def read(self) -> dict[str, Account]:
        """What the file holds right now — it is re-read on every sign-in, so ``web passwd``
        reaches a running interface without a restart."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            users = data["users"]
        except (OSError, ValueError, KeyError, TypeError):
            return {}
        found = {}
        for name, entry in users.items() if isinstance(users, dict) else ():
            if isinstance(entry, dict) and isinstance(entry.get("hash"), str):
                role = entry.get("role")
                found[name] = Account(name, entry["hash"], bool(entry.get("must_change")),
                                      role=role if isinstance(role, str) else None)
        return found

    def set(self, name: str, password_hash: str, must_change: bool = False,
            role: str | None = None) -> None:
        """Set a password; ``role`` makes (or keeps) an account of the Accounts page."""
        with self.locked():
            users = self._entries()
            kept = users.get(name, {}).get("role")
            users[name] = {"hash": password_hash, "must_change": must_change}
            if role or kept:
                users[name]["role"] = role or kept
            self._write(users)

    def replace(self, name: str, expected_hash: str, password_hash: str) -> bool:
        """Set a password chosen by its owner, only if the stored one is still the one they
        proved: a reset made meanwhile (here, in another process, by ``web passwd``) wins."""
        with self.locked():
            current = self.read().get(name)
            if current is None or current.hash != expected_hash:
                return False
            self.set(name, password_hash, must_change=False)
            return True

    def set_role(self, name: str, role: str) -> None:
        with self.locked():
            users = self._entries()
            if name in users:
                users[name]["role"] = role
                self._write(users)

    def disown(self, names: set[str]) -> None:
        """The configuration declares these names: a role the Accounts page once gave them is
        dropped, so that removing one from the configuration later never revives it with that
        old role."""
        with self.locked():
            users = self._entries()
            stale = [n for n in names if "role" in users.get(n, {})]
            for n in stale:
                del users[n]["role"]
            if stale:
                self._write(users)

    def forget(self, name: str) -> None:
        with self.locked():
            self._write({n: e for n, e in self._entries().items() if n != name})

    def _entries(self) -> dict[str, dict]:
        entries = {}
        for n, a in self.read().items():
            entries[n] = {"hash": a.hash, "must_change": a.must_change}
            if a.role:
                entries[n]["role"] = a.role
        return entries

    def _write(self, users: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"version": FORMAT, "users": users}, indent=2, sort_keys=True) + "\n"
        fd, temp = fresh_temp(self.path, stat.S_IRUSR | stat.S_IWUSR)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                out.write(text)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temp, self.path)          # never a half-written password file
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
