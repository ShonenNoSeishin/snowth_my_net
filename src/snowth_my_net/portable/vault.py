"""One mission in one encrypted file.

    magic (8) | log2 N, r, p (3) | salt (16) | nonce (12) | AES-256-GCM of a zip

The key comes from the mission password through scrypt; everything before the ciphertext is
authenticated with it, so a file changed anywhere is refused as a wrong password is. The
content is a zip in memory: names and bytes, nothing of the disk it came from.
"""

from __future__ import annotations

import hashlib
import io
import os
import secrets
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from snowth_my_net.export.atomic import fresh_temp, replace

MAGIC = b"SNOWTHv1"
LOG_N, BLOCK, PARALLEL = 17, 8, 1             # 128 MiB, about half a second: OWASP's advice
LOG_N_RANGE = range(15, 21)                   # what a file may ask of this machine
SALT, NONCE = 16, 12
HEADER = len(MAGIC) + 3 + SALT
MAX_CONTENT = 2 << 30
MIN_PASSWORD = 12


class VaultError(Exception):
    pass


class WrongPassword(VaultError):
    """Or a file changed on the way: the two cannot be told apart, on purpose."""


def _key(password: str, salt: bytes, log_n: int, block: int, parallel: int) -> bytes:
    text = unicodedata.normalize("NFKC", password).encode()     # é typed on any keyboard
    return hashlib.scrypt(text, salt=salt, n=1 << log_n, r=block, p=parallel, dklen=32,
                          maxmem=(128 * block << log_n) + (64 << 20))


class Vault:
    """An open vault: the file and its key, so that saving again needs no password."""

    def __init__(self, path: Path, header: bytes, key: bytes) -> None:
        self.path = path
        self._header = header
        self._aead = AESGCM(key)

    @classmethod
    def create(cls, path: Path, password: str) -> Vault:
        if len(password) < MIN_PASSWORD:
            raise VaultError(f"at least {MIN_PASSWORD} characters")
        if path.exists():
            raise VaultError(f"{path.name} exists already")
        salt = secrets.token_bytes(SALT)
        header = MAGIC + bytes((LOG_N, BLOCK, PARALLEL)) + salt
        return cls(path, header, _key(password, salt, LOG_N, BLOCK, PARALLEL))

    @classmethod
    def open(cls, path: Path, password: str) -> tuple[Vault, dict[str, bytes]]:
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise VaultError(f"cannot read {path.name}: {exc.strerror}") from None
        header, nonce = data[:HEADER], data[HEADER:HEADER + NONCE]
        if not header.startswith(MAGIC) or len(nonce) < NONCE:
            raise VaultError(f"{path.name} is not a mission file")
        log_n, block, parallel = header[len(MAGIC):len(MAGIC) + 3]
        if log_n not in LOG_N_RANGE or block != BLOCK or parallel != PARALLEL:
            raise VaultError(f"{path.name} asks for a key this version does not make")
        vault = cls(path, header, _key(password, header[-SALT:], log_n, block, parallel))
        try:
            content = vault._aead.decrypt(nonce, data[HEADER + NONCE:], header)
        except InvalidTag:
            raise WrongPassword("wrong password, or a damaged file") from None
        return vault, _unpack(content)

    def save(self, files: dict[str, bytes]) -> None:
        """Replace the file by these contents: the old one, or the new one, never half."""
        content = _pack(files)
        nonce = secrets.token_bytes(NONCE)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = fresh_temp(self.path, 0o600)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(self._header + nonce + self._aead.encrypt(nonce, content, self._header))
                out.flush()
                os.fsync(out.fileno())
            replace(temp, self.path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise


def _pack(files: dict[str, bytes]) -> bytes:
    if sum(map(len, files.values())) > MAX_CONTENT:
        raise VaultError("the mission is larger than 2 GiB")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            archive.writestr(zipfile.ZipInfo(name), files[name], zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def _unpack(content: bytes) -> dict[str, bytes]:
    files = {}
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_CONTENT:
                raise VaultError("the mission is larger than 2 GiB")
            for info in archive.infolist():
                if not safe_name(info.filename):
                    raise VaultError("the file holds a name that leaves its folder")
                files[info.filename] = archive.read(info)
    except (zipfile.BadZipFile, OSError) as exc:
        raise VaultError(f"damaged content: {exc}") from None
    return files


def safe_name(name: str) -> bool:
    """A relative path that stays where it is put, on Unix and on Windows."""
    path = PurePosixPath(name)
    return bool(name) and not path.is_absolute() and ".." not in path.parts and not (
        set(name) & set('\\:*?"<>|')) and name.isprintable()
