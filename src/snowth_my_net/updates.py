"""Updates: a release is read, checked against the key in this program, then put in place.

A release is three files: ``manifest.json`` (version, size and SHA-256 of each archive),
``manifest.sig`` (its Ed25519 signature) and the archive of the edition. Nothing of an archive is
opened before the signature of the manifest and the hash of the archive are right, whether it
came from the network or from a folder; a version that is not newer is refused, so that an old
flaw cannot be brought back. What is replaced is moved aside, whole, for ``rollback``.

The work folder (``.portable/update`` or ``.update``) holds ``new/`` while it is prepared,
``previous/`` afterwards, and ``swapping`` for as long as the two are being exchanged: the start
scripts finish what a power cut stopped.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from snowth_my_net import __version__
from snowth_my_net.export.atomic import atomic_write
from snowth_my_net.logs import get_logger

log = get_logger("update")
# The public keys a release may be signed with (base64, 32 bytes), made by 'tools/release.py
# keygen'. Two at a time to change one. There is no setting for this: a program that lets its
# configuration name the key accepts anybody's update.
KEYS: tuple[str, ...] = ("xVchCvWcDYBErPMcc+dHP6LSbq9ww5Fxa3nc4TdwLso=",)
SOURCE = "https://github.com/ShonenNoSeishin/snowth_my_net/releases/latest/download"
CONTEXT = b"snowth_my_net release manifest v1\n"      # what else the key signs is not a release
MANIFEST, SIGNATURE = "manifest.json", "manifest.sig"
ARCHIVES = {"portable": "snowth-portable.zip", "server": "snowth-server.zip"}
COMMON = ("src", "pyproject.toml", "uv.lock", "README.md", "README.fr.md", "LICENSE", "NOTICE",
          "docs")
ENTRIES = {
    "portable": (*COMMON, "snowth-portable.cmd", "snowth-portable.ps1", "snowth-portable.sh"),
    "server": (*COMMON, "docker", "nginx", "examples", "compose.yml", "Dockerfile", "install.sh",
               ".env.example", ".dockerignore", "update.sh")}        # the last: it repairs
NEEDED = ("src", "pyproject.toml", "uv.lock")
VERSION = re.compile(r"(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})")
MAX_MANIFEST, MAX_ARCHIVE = 64 * 1024, 64 * 1024 * 1024
MAX_FILES, MAX_UNPACKED = 5000, 256 * 1024 * 1024
TIMEOUT = 30.0


class UpdateError(Exception):
    """``key`` names the message (``upd.err.<key>``), ``values`` fill it."""

    def __init__(self, key: str, **values: object) -> None:
        super().__init__(f"{key} {values}" if values else key)
        self.key, self.values = key, values


@dataclass(frozen=True)
class Release:
    version: str
    date: str
    size: int
    sha256: str


def number(version: str) -> tuple[int, int, int]:
    """``0.2.0`` as numbers. A development version comes before the release of that number."""
    found = VERSION.match(version)
    if not found:
        return (-1, 0, 0)
    major, minor, patch = (int(x) for x in found.groups())
    if found.end() != len(version):
        return (major, minor, patch - 1)
    return (major, minor, patch)


# --------------------------------------------------------------------------- reading a release


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlparse(newurl).scheme != "https":
            raise UpdateError("network", reason="redirected away from https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(name: str, limit: int) -> bytes:
    opener = urllib.request.build_opener(_HttpsOnly)
    request = urllib.request.Request(f"{SOURCE}/{name}",           # noqa: S310 - https, above
                                     headers={"User-Agent": "snowth_my_net"})
    try:
        with opener.open(request, timeout=TIMEOUT) as answer:
            data = answer.read(limit + 1)
    except urllib.error.HTTPError as exc:
        raise UpdateError("none" if exc.code == 404 else "network",
                          reason=f"HTTP {exc.code}") from None
    except (OSError, ValueError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise UpdateError("network", reason=str(reason)[:200]) from None
    if len(data) > limit:
        raise UpdateError("bad", reason=f"{name} is too big")
    return data


def _reader(folder: Path | None):
    """Reads one file of a release, from ``folder`` or from the network."""
    def from_folder(name: str, limit: int) -> bytes:
        try:
            with (folder / name).open("rb") as handle:
                data = handle.read(limit + 1)
        except OSError:
            raise UpdateError("file", name=name, folder=str(folder)) from None
        if len(data) > limit:
            raise UpdateError("bad", reason=f"{name} is too big")
        return data

    return _download if folder is None else from_folder


def verify(manifest: bytes, signature: bytes, keys: tuple[str, ...]) -> dict:
    """The manifest as data, only once one of the keys signed those very bytes."""
    if not keys:
        raise UpdateError("nokey")
    try:
        raw = base64.b64decode(signature.strip(), validate=True)
    except ValueError:
        raise UpdateError("signature") from None
    for key in keys:
        with contextlib.suppress(InvalidSignature, ValueError):
            Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(
                raw, CONTEXT + manifest)
            return json.loads(manifest)
    raise UpdateError("signature")


def latest(edition: str, folder: Path | None = None, keys: tuple[str, ...] | None = None
           ) -> Release:
    """The release there is, signature checked; nothing big is fetched."""
    keys = KEYS if keys is None else keys
    if not keys:                                     # before anything goes on the network
        raise UpdateError("nokey")
    read = _reader(folder)
    data = verify(read(MANIFEST, MAX_MANIFEST), read(SIGNATURE, 1024), keys)
    try:
        item = data["archives"][edition]
        release = Release(str(data["version"]), str(data["date"])[:10], int(item["size"]),
                          str(item["sha256"]))
    except (KeyError, TypeError, ValueError):
        raise UpdateError("bad", reason="manifest") from None
    if (data.get("product"), data.get("format")) != ("snowth_my_net", 1):
        raise UpdateError("bad", reason="manifest")
    if not VERSION.fullmatch(release.version) or not 0 < release.size <= MAX_ARCHIVE:
        raise UpdateError("bad", reason="manifest")
    return release


def is_newer(release: Release, current: str = __version__) -> bool:
    return number(release.version) > number(current)


# --------------------------------------------------------------------------- putting it in place


def work_folder(root: Path, edition: str) -> Path:
    return root / (".portable/update" if edition == "portable" else ".update")


def _unpack(archive: bytes, target: Path, edition: str) -> None:
    """The files of the archive, under names that are ours to replace and nowhere else."""
    import io

    total = 0
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        items = [i for i in source.infolist() if not i.is_dir()]
        if len(items) > MAX_FILES or sum(i.file_size for i in items) > MAX_UNPACKED:
            raise UpdateError("bad", reason="archive too big")
        for item in items:
            path = PurePosixPath(item.filename)
            parts = path.parts[1:]                  # the archive holds one folder
            mode = item.external_attr >> 16
            if (path.is_absolute() or not parts or parts[0] not in ENTRIES[edition]
                    or any(p in ("..", ".", "") or "\\" in p or ":" in p for p in path.parts)
                    or (stat.S_IFMT(mode) not in (0, stat.S_IFREG))):
                raise UpdateError("bad", reason=item.filename[:80])
            data = source.read(item)
            total += len(data)
            if total > MAX_UNPACKED:
                raise UpdateError("bad", reason="archive too big")
            where = target.joinpath(*parts)
            where.parent.mkdir(parents=True, exist_ok=True)
            where.write_bytes(data)
            if mode & 0o111 and os.name == "posix":
                where.chmod(0o755)
    if any(not (target / name).exists() for name in NEEDED):
        raise UpdateError("bad", reason="archive incomplete")


def prepare(root: Path, edition: str, folder: Path | None = None,
            keys: tuple[str, ...] | None = None, current: str = __version__) -> Release:
    """Fetch, check and unpack the release next to what runs. Nothing is replaced yet."""
    if (root / ".git").exists():
        raise UpdateError("clone")
    release = latest(edition, folder, keys)
    if not is_newer(release, current):
        raise UpdateError("old", version=release.version, current=current)
    archive = _reader(folder)(ARCHIVES[edition], release.size)
    if len(archive) != release.size or hashlib.sha256(archive).hexdigest() != release.sha256:
        raise UpdateError("bad", reason="SHA-256")
    work = work_folder(root, edition)
    if (work / "swapping").exists():
        raise UpdateError("unfinished")
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = work / "new"
    shutil.rmtree(new, ignore_errors=True)
    try:
        _unpack(archive, new, edition)
        if number(_version_in(new)) != number(release.version):
            raise UpdateError("bad", reason="version")
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        shutil.rmtree(new, ignore_errors=True)
        raise UpdateError("bad", reason=str(exc)[:120]) from None
    except UpdateError:
        shutil.rmtree(new, ignore_errors=True)
        raise
    return release


def _version_in(folder: Path) -> str:
    import tomllib

    try:
        text = (folder / "pyproject.toml").read_text("utf-8")
        return str(tomllib.loads(text)["project"]["version"])
    except (OSError, KeyError, ValueError, TypeError):
        return ""


def _move(source: Path, target: Path) -> None:
    """Rename; Windows refuses for a moment while an antivirus reads a file."""
    for attempt in range(20):
        try:
            source.rename(target)
            return
        except PermissionError:
            if attempt == 19 or os.name != "nt":
                raise
            time.sleep(0.25)


def swap(root: Path, edition: str) -> str:
    """Put ``new/`` in place, what was there in ``previous/``; the version now in place."""
    work = work_folder(root, edition)
    new, previous, mark = work / "new", work / "previous", work / "swapping"
    if not all((new / name).exists() for name in NEEDED):
        raise UpdateError("nothing")
    shutil.rmtree(previous, ignore_errors=True)
    if previous.exists():
        raise UpdateError("busy", reason=str(previous))
    previous.mkdir(parents=True)
    atomic_write(mark, b"new -> root, root -> previous\n", 0o600)
    try:
        for name in ENTRIES[edition]:
            if (new / name).exists():
                if (root / name).exists():
                    _move(root / name, previous / name)
                _move(new / name, root / name)
    except OSError as exc:
        restore(root, edition)
        raise UpdateError("busy", reason=str(exc)[:200]) from None
    mark.unlink()
    shutil.rmtree(new, ignore_errors=True)
    return _version_in(root)


def restore(root: Path, edition: str) -> None:
    """Undo a swap that was cut short: whatever reached ``previous/`` comes back."""
    work = work_folder(root, edition)
    previous = work / "previous"
    for name in ENTRIES[edition]:
        if (previous / name).exists():
            _remove(root / name)
            _move(previous / name, root / name)
    (work / "swapping").unlink(missing_ok=True)


def repair(root: Path, edition: str) -> str:
    """The version in place, once an exchange cut short is undone."""
    if (work_folder(root, edition) / "swapping").exists():
        restore(root, edition)
        shutil.rmtree(work_folder(root, edition) / "previous", ignore_errors=True)
    return _version_in(root)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def previous_version(root: Path, edition: str) -> str:
    """The version ``rollback`` would bring back, ``""`` when there is none."""
    work = work_folder(root, edition)
    return "" if (work / "swapping").exists() else _version_in(work / "previous")


def rollback(root: Path, edition: str) -> str:
    """Exchange the version in place with the previous one, which can be redone the same way."""
    if not previous_version(root, edition):
        raise UpdateError("noprevious")
    work = work_folder(root, edition)
    shutil.rmtree(work / "new", ignore_errors=True)
    _move(work / "previous", work / "new")
    return swap(root, edition)
