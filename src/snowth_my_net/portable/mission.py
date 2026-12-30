"""An open mission: its working folder, its web interface, its schedule, and its end.

What is typed in the form (communities, SNMPv3 keys) goes from the vault to the environment of
this process and of the commands it starts, never to a file. The state (SQLite needs one) lives
in a working folder: in memory on Linux, encrypted by Windows for this user where it can (EFS).
The vault is saved again whenever something changed, a minute apart at most, so that a crash
costs a minute; the folder a crash left behind is wiped at the next start.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

import yaml

from snowth_my_net.config import credential_store, features
from snowth_my_net.config.loader import LoadedConfig, load_config, parse_config_text
from snowth_my_net.config.validate import ConfigError
from snowth_my_net.export.atomic import atomic_write
from snowth_my_net.lock import LockBusy, StateLock
from snowth_my_net.logs import get_logger
from snowth_my_net.portable.vault import Vault, VaultError
from snowth_my_net.schedule.cron import parse_cron
from snowth_my_net.setup.plan import Plan
from snowth_my_net.web import scan

log = get_logger("portable")
SUFFIX = ".snowth"
ACCOUNT = "audit"                        # who the interface calls the reader of a mission
PASSWORD_ENV = "SNOWTH_MISSION_HASH"     # noqa: S105 - the name of a variable
MARKER = ".snowth-mission"               # what makes a folder one of ours to wipe
SAVE_EVERY = 60.0
TICK = 2.0
EXPORT_TIMEOUT = 600.0
NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 ._-]{0,46}[A-Za-z0-9])?")
RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?")
VARIABLE = re.compile(r"SNOWTH_MISSION_[0-9]{1,4}")
# What a mission is opened with. Not the accounts nor the sessions of the interface (they decide
# who gets in), nor the exported files (made again by the next export).
STATE_FILES = tuple(f"state/{name}" for name in (
    "state.sqlite", "node_names.json", "services_settings.json", "services_cursor.json",
    "weak_communities.json", "integrations_status.json", "oui.tsv.gz",
    credential_store.STORE_NAME, features.STORE_NAME))
LEFT_OUT = re.compile(r"(-wal|-shm|\.lock)$|^web_sessions\.json$|^\..*\.tmp-|^state\.sqlite$")


class MissionError(Exception):
    pass


def valid_name(name: str) -> bool:
    """A file name on Unix and on Windows, as it is typed."""
    return bool(NAME.fullmatch(name)) and not RESERVED.fullmatch(name)


def folder(root: Path) -> Path:
    return root / "missions"


def names(root: Path) -> list[str]:
    return sorted((p.stem for p in folder(root).glob("*" + SUFFIX)), key=str.casefold)


# --------------------------------------------------------------------------- the working folder


def make_workdir() -> tuple[Path, str]:
    """``(folder, protection)``: ``ram``, ``efs`` (encrypted by Windows) or ``disk``."""
    shm = Path("/dev/shm")                                    # noqa: S108 - memory, 0700 below
    if os.name == "posix" and shm.is_dir() and os.access(shm, os.W_OK):
        path, protection = Path(tempfile.mkdtemp(prefix="snowth-", dir=shm)), "ram"
    else:
        base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
        path, protection = Path(tempfile.mkdtemp(prefix="snowth-", dir=base)), "disk"
        if os.name == "nt" and _efs(path):
            protection = "efs"
    (path / MARKER).write_text(str(os.getpid()), encoding="ascii")
    return path, protection


def _efs(path: Path) -> bool:
    """Ask NTFS to encrypt what is written there with the key of this Windows account. Home
    editions and other file systems refuse: the page then says the folder is not protected."""
    try:
        import ctypes

        return bool(ctypes.windll.advapi32.EncryptFileW(str(path)))
    except (AttributeError, OSError):
        return False


def wipe(path: Path) -> bool:
    """Overwrite and delete one of our working folders; ``False`` when something is left."""
    if not (path / MARKER).is_file() or path.is_symlink():
        return not path.exists()
    for item in sorted(path.rglob("*"), reverse=True):
        if item.is_file() and not item.is_symlink():
            shred(item)
    shutil.rmtree(path, ignore_errors=True)
    return not path.exists()


def shred(path: Path) -> None:
    """Overwrite, then delete. An SSD may keep the old blocks: what really protects a vault is
    that its key is gone with the salt, and a working folder that it was in memory."""
    with contextlib.suppress(OSError):
        size = path.stat().st_size
        with path.open("r+b") as handle:
            for _ in range(0, size, 1 << 20):
                handle.write(os.urandom(min(1 << 20, size - handle.tell())))
            handle.flush()
            os.fsync(handle.fileno())
    with contextlib.suppress(OSError):
        path.unlink()


def sweep(root: Path) -> int:
    """Wipe what missions that were not closed left behind; those open elsewhere are kept."""
    done = 0
    for note in folder(root).glob("*.open"):
        lock = StateLock(note.with_suffix(".lock"), "sweep")
        try:
            lock.acquire(0)
        except (LockBusy, OSError):
            continue
        try:
            with contextlib.suppress(OSError):
                left = Path(note.read_text(encoding="utf-8").strip())
                if left.name.startswith("snowth-") and wipe(left):
                    note.unlink()
                    done += 1
        finally:
            lock.release()
    return done


# --------------------------------------------------------------------------- the mission


def _ours() -> dict:
    """The part of a mission's configuration that is never read from its file."""
    return {"general": {"state_dir": "state", "output_dir": "output", "secrets_dir": "none"},
            "web": {"actions": True, "nmap": scan.installed(), "auth": {"users": [
                {"name": ACCOUNT, "role": "admin", "password_env": PASSWORD_ENV}]}}}


def accept(files: dict[str, bytes]) -> dict[str, bytes]:
    """A mission may come from someone else, with its password. It holds data, never something
    to run: a hook, an extension, a path outside its folder or a variable of this computer are
    refused here, and what this program decides is written again rather than believed."""
    def refuse(what: str) -> MissionError:
        return MissionError(f"this file holds something a mission never does ({what}): "
                            "it was not opened")

    for name in files:
        if name not in ("config.yml", "secrets.json") and not name.startswith("state/"):
            raise refuse(name[:60])
    try:
        values = json.loads(files["secrets.json"])
        data = yaml.safe_load(files["config.yml"])
        language = data["general"].get("language", "fr")
        unknown = set(data) - {"version", "general", "credentials", "discovery", "web", "schedule",
                               "services", "names"}
        if unknown:
            raise refuse(", ".join(sorted(map(str, unknown)))[:60])
        for name, value in values.items():
            if not VARIABLE.fullmatch(name) or not isinstance(value, str):
                raise refuse("a variable")
        for entry in data["credentials"]:
            for key, value in entry.items():
                if key.endswith("_file") or (key.endswith("_env") and value not in values):
                    raise refuse(f"credentials: {key}"[:60])
            if not entry.get("scope"):            # a mission made before it was written
                ranges = [str(n) for n in data["discovery"].get("allowed") or []]
                entry["scope"] = [n for n in ranges if not n.endswith("/0")]
        data |= _ours()
        data["general"]["language"] = language if language in ("fr", "en") else "fr"
        data["schedule"] = {"collect": str(data["schedule"]["collect"]), "export_push": None}
        if "services" in data:                # two choices of the form, and nothing else of them:
            data["services"] = {"enabled": data["services"].get("enabled") is True}
        if "names" in data:                   # a definitions file is a path of this computer
            ranges = [str(n) for n in data["discovery"].get("allowed") or []]
            data["names"] = {"probe": [p for p in ("netbios", "llmnr", "mdns")      # no range:
                                       if ranges and p in (data["names"].get("probe") or [])],
                             "networks": ranges}               # would ask everywhere
        parse_config_text(yaml.safe_dump(data), "mission")
    except (KeyError, TypeError, AttributeError, ValueError, yaml.YAMLError, ConfigError) as exc:
        raise MissionError(f"its configuration cannot be read ({type(exc).__name__})") from None
    return {**{name: files[name] for name in STATE_FILES if name in files},
            **{name: data for name, data in files.items() if _is_snmp_secret(name)},
            **_integrations(files), "secrets.json": files["secrets.json"],
            "config.yml": yaml.safe_dump(data, sort_keys=False, allow_unicode=True).encode()}


def _is_snmp_secret(name: str) -> bool:
    folder, _, file = name.rpartition("/")
    return folder == f"state/{credential_store.SECRETS_DIR}" and bool(
        credential_store.SECRET_FILE.fullmatch(file))


def _integrations(files: dict[str, bytes]) -> dict[str, bytes]:
    """The integrations of a mission come back switched off: each one makes this computer talk
    to an address the file names, so its reader looks at that address and turns it on. A socket
    or a file of this computer is never one a mission may name."""
    from snowth_my_net.integrations.store import KINDS, NAME, SECRETS_DIR, STORE_NAME

    try:
        items = json.loads(files[f"state/{STORE_NAME}"])["items"]
    except (KeyError, TypeError, ValueError):
        return {}
    kept, found = [], {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or item.get("kind") not in KINDS or not NAME.fullmatch(
                str(item.get("name"))) or not str(item.get("url")).startswith(
                ("https://", "http://")):
            continue
        kept.append({k: item[k] for k in ("kind", "name", "url", "host_address", "fingerprint",
                                          "insecure") if k in item} | {"enabled": False})
        token = f"state/{SECRETS_DIR}/{item['name']}"
        if token in files:
            found[token] = files[token]
    found[f"state/{STORE_NAME}"] = json.dumps({"items": kept, "disabled": []}).encode()
    return found


def contents(plan: Plan) -> dict[str, bytes]:
    """What a new vault holds: the configuration, and the secrets it names as variables."""
    data = yaml.safe_load(plan.config_text())
    values = plan.secrets()
    variables = {name: f"SNOWTH_MISSION_{i}" for i, name in enumerate(values, 1)}
    for entry in data["credentials"]:
        for key in [k for k in entry if k.endswith("_file")]:
            entry[key.removesuffix("_file") + "_env"] = variables[entry.pop(key)]
    data |= {"web": _ours()["web"], "general": {**data["general"], **_ours()["general"]}}
    data["schedule"] = {"collect": data["schedule"]["collect"], "export_push": None}
    return {"config.yml": yaml.safe_dump(data, sort_keys=False, allow_unicode=True).encode(),
            "secrets.json": json.dumps({variables[n]: v for n, v in values.items()}).encode()}


class Mission:
    """One open mission. ``open`` or ``create``, then ``start``; then ``close`` or ``finish``."""

    def __init__(self, root: Path, name: str, vault: Vault, files: dict[str, bytes],
                 password: str, lock: StateLock) -> None:
        self.root, self.name, self.vault, self._lock = root, name, vault, lock
        self.variables: dict[str, str] = json.loads(files.pop("secrets.json", b"{}"))
        self.workdir, self.protection = make_workdir()
        self._note = folder(root) / (name + ".open")
        atomic_write(self._note, str(self.workdir).encode(), 0o600)
        for relative, data in files.items():
            path = self.workdir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (self.workdir / "state").mkdir(exist_ok=True)
        self._password_hash = self._hash(password)
        self.saved_at = time.time()
        self._saved = self._signature()
        self._saving = threading.Lock()
        self._over = threading.Event()               # closed: nothing of it runs any more
        self._paused = False                         # being closed: nothing new starts
        self._ending = threading.RLock()
        self.server = None
        self.home = ""                               # the start page, for the last link

    @staticmethod
    def _hash(password: str) -> str:
        from snowth_my_net.web.auth import hash_password

        return hash_password(password)

    @classmethod
    def _locked(cls, root: Path, name: str) -> StateLock:
        if not valid_name(name):
            raise MissionError("this name cannot be a mission")
        folder(root).mkdir(mode=0o700, parents=True, exist_ok=True)
        lock = StateLock(folder(root) / (name + ".lock"), "mission")
        try:
            lock.acquire(0)
        except LockBusy:
            raise MissionError("this mission is open already") from None
        return lock

    @classmethod
    def create(cls, root: Path, name: str, password: str, plan: Plan) -> Mission:
        lock = cls._locked(root, name)
        try:
            vault = Vault.create(folder(root) / (name + SUFFIX), password)
            files = contents(plan)
            vault.save(files)
            return cls(root, name, vault, files, password, lock)
        except BaseException:
            lock.release()
            raise

    @classmethod
    def open(cls, root: Path, name: str, password: str) -> Mission:
        lock = cls._locked(root, name)
        try:
            vault, files = Vault.open(folder(root) / (name + SUFFIX), password)
            return cls(root, name, vault, accept(files), password, lock)
        except BaseException:
            lock.release()
            raise

    # ----------------------------------------------------------------- running

    def start(self) -> str:
        """Serve the interface on the loopback; the address, once it answers."""
        from snowth_my_net.web.server import build

        # A variable of this computer (a server installed on it too) must not send the data of
        # the mission somewhere else than its folder.
        for variable in [v for v in os.environ if re.fullmatch(r"SNOWTH_\w+_DIR", v)]:
            log.warning("%s is ignored while a mission is open", variable)
            del os.environ[variable]
        os.environ.update(self.variables)
        os.environ[PASSWORD_ENV] = self._password_hash
        self.loaded: LoadedConfig = load_config(self.workdir / "config.yml")
        inside = self.workdir.resolve()
        for path in (self.loaded.paths.state_dir, self.loaded.paths.output_dir):
            if not path.resolve().is_relative_to(inside):
                raise MissionError(f"{path} is outside the mission's folder")
        self._abort_runs()                       # what a crash cut short does not run any more
        self.server = build(self.loaded, "127.0.0.1", 0)
        self.server.site.portable = self
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        threading.Thread(target=self._keep, daemon=True).start()
        return f"http://127.0.0.1:{self.server.server_address[1]}/"

    def session(self) -> str:
        """The cookie of a reader who just typed the mission password."""
        from snowth_my_net.web.auth import COOKIE

        site = self.server.site
        token = site.sessions.open(ACCOUNT, site.binding_of(ACCOUNT))
        return f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict"

    @property
    def is_over(self) -> bool:
        return self._over.is_set()

    def _keep(self) -> None:
        """Collect on schedule, scan when due, save when something changed."""
        expression = parse_cron(self.loaded.cfg.schedule.collect or "*/10 * * * *")
        last_minute = None
        first = True
        asked = False                            # the scan's half hour came, no job was free yet
        while not self._over.wait(TICK):
            if self._paused:
                continue
            try:
                now = datetime.now().astimezone()
                minute = now.replace(second=0, microsecond=0)
                if minute != last_minute and (first or expression.matches(minute)):
                    if "collect" not in self.loaded.paused:
                        self.server.site.jobs.start("collect", "schedule")
                    first = False
                asked = asked or (minute != last_minute and minute.minute % 30 == 0)
                if asked and self.server.site.jobs.current is None:
                    asked = False
                    self._scan_if_due(now)
                last_minute = minute
                if time.time() - self.saved_at >= SAVE_EVERY and self.changed():
                    self.save()
            except Exception:                    # the next tick tries again
                log.exception("mission: unexpected failure")

    def _scan_if_due(self, now: datetime) -> None:
        from snowth_my_net.services import settings
        from snowth_my_net.state.db import open_db

        if not self.loaded.paths.state_file.exists():
            return
        conn = open_db(self.loaded.paths.state_file, readonly=True)
        try:
            row = conn.execute("SELECT MAX(started_at) FROM runs WHERE command = 'services' "
                               "AND status IS NOT 'aborted'"
                               ).fetchone()
        finally:
            conn.close()
        last = datetime.fromtimestamp(row[0]).astimezone() if row and row[0] else None
        if settings.is_due(settings.effective(self.loaded), now, last):
            self.server.site.jobs.start("services", "schedule")

    def _stop_jobs(self) -> None:
        """End what runs, and say so: nothing else would ever write that it ended."""
        self.server.site.jobs.stop()
        self._abort_runs()

    def _abort_runs(self) -> None:
        path = self.workdir / "state" / "state.sqlite"
        if path.exists():
            with contextlib.suppress(sqlite3.Error), contextlib.closing(
                    sqlite3.connect(path, timeout=5)) as conn, conn:
                conn.execute("UPDATE runs SET finished_at = ?, status = 'aborted' "
                             "WHERE finished_at IS NULL", (int(time.time()),))

    # ----------------------------------------------------------------- saving

    def _files(self):
        for path in self.workdir.rglob("*"):
            if path.is_file() and path.name != MARKER:
                yield path

    def _signature(self) -> tuple:
        found = []
        for path in self._files():
            with contextlib.suppress(OSError):
                if not re.search(r"(-shm|\.lock)$|^web_sessions\.json$", path.name):
                    info = path.stat()
                    found.append((str(path), info.st_size, info.st_mtime_ns))
        return tuple(sorted(found))

    def changed(self) -> bool:
        return self._signature() != self._saved

    def save(self) -> None:
        """Seal what the working folder holds now, the database through a consistent copy."""
        with self._saving:
            signature = self._signature()
            files = {"secrets.json": json.dumps(self.variables).encode()}
            for path in self._files():
                if not LEFT_OUT.search(path.name) and path.parent.name != "output":
                    with contextlib.suppress(FileNotFoundError):
                        files[path.relative_to(self.workdir).as_posix()] = path.read_bytes()
            database = self.workdir / "state" / "state.sqlite"
            if database.exists():
                files["state/state.sqlite"] = self._copy_of(database)
            self.vault.save(files)
            self._saved, self.saved_at = signature, time.time()

    def _copy_of(self, database: Path) -> bytes:
        copy = self.workdir / f".{secrets.token_hex(4)}.tmp-copy"
        source, target = sqlite3.connect(database), sqlite3.connect(copy)
        try:
            source.backup(target)
        finally:
            source.close()
            target.close()
        try:
            return copy.read_bytes()
        finally:
            shred(copy)

    # ----------------------------------------------------------------- the end

    def export(self) -> Path:
        """Write every file now, and one zip of them in ``exports/``, read back before it is
        said to be there."""
        jobs = self.server.site.jobs
        self._stop_jobs()                        # one at a time: an unfinished scan ends here
        began = time.time() - 1
        job = jobs.start("export", ACCOUNT)
        deadline = time.monotonic() + EXPORT_TIMEOUT
        while job is None or job.running:
            if time.monotonic() > deadline:
                raise MissionError("the export did not end")
            time.sleep(0.1)
            job = job or jobs.start("export", ACCOUNT)
        report = self.loaded.paths.output_dir / "report.html"
        if not report.is_file() or report.stat().st_mtime < began:
            raise MissionError(f"the export failed: {job.summary or job.status}")
        target = self.root / "exports" / (
            f"{self.name}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip")
        target.parent.mkdir(mode=0o700, exist_ok=True)
        target.write_bytes(self.server.site.bundle())
        with zipfile.ZipFile(target) as archive:
            if archive.testzip() is not None or "report.html" not in archive.namelist():
                raise MissionError(f"{target} cannot be read back")
        return target

    def _end(self) -> bool:
        """Stop serving and wipe the working folder. ``False`` when something is left of it."""
        if self.server is not None:
            self.server.site.jobs.stop()
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        self._over.set()
        for name in (*self.variables, PASSWORD_ENV):
            os.environ.pop(name, None)
        clean = wipe(self.workdir)
        if clean:
            self._note.unlink(missing_ok=True)
        self._lock.release()
        (folder(self.root) / (self.name + ".lock")).unlink(missing_ok=True)
        return clean

    def close(self) -> bool:
        """Save, stop, wipe the working folder: the mission is its encrypted file again. When it
        cannot be saved (a full disk), this raises and the mission stays open, to try again."""
        with self._ending:
            if self.is_over:
                return not self.workdir.exists()
            self._paused = True
            try:
                if self.server is not None:
                    self._stop_jobs()
                self.save()
            except BaseException:
                self._paused = False
                raise
            return self._end()

    def finish(self) -> tuple[Path, bool]:
        """Export, then erase everything else. ``(zip, whether nothing is left)``. Nothing is
        erased unless the zip was written and read back."""
        with self._ending:
            if self.is_over:
                raise MissionError("the mission is closed already")
            self._paused = True
            try:
                target = self.export()
            except BaseException:
                self._paused = False
                raise
            clean = self._end()
            shred(self.vault.path)
            return target, clean and not self.vault.path.exists()


def delete(root: Path, name: str) -> None:
    """Erase a closed mission without opening it."""
    lock = Mission._locked(root, name)
    try:
        path = folder(root) / (name + SUFFIX)
        if not path.is_file():
            raise MissionError("no such mission")
        shred(path)
    finally:
        lock.release()
        (folder(root) / (name + ".lock")).unlink(missing_ok=True)


__all__ = ["Mission", "MissionError", "VaultError", "delete", "names", "sweep", "valid_name"]
