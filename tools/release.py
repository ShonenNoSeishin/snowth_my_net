#!/usr/bin/env python3
"""Make a release: the two archives, their manifest, its signature.

    python tools/release.py keygen                 once: the signing key, and its public half
    python tools/release.py make                   from HEAD: dist/release-<version>/
    python tools/release.py make --publish         the same, then a GitHub release (gh)

The private key never enters the repository nor GitHub: it is one file, protected by a
passphrase, on the machine that makes the releases. Whoever has it can send code to every
installation; losing it means one update by hand everywhere. Keep a copy offline.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cryptography.hazmat.primitives import serialization as pem  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from snowth_my_net import updates  # noqa: E402

DEFAULT_KEY = Path("~/.config/snowth-release/key.pem").expanduser()


def public_of(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(pem.Encoding.Raw, pem.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def keygen(path: Path, passphrase: str) -> str:
    if len(passphrase) < 12:
        raise SystemExit("the passphrase needs 12 characters at least")
    if path.is_relative_to(ROOT):
        raise SystemExit("not inside the repository")
    key = Ed25519PrivateKey.generate()
    data = key.private_bytes(pem.Encoding.PEM, pem.PrivateFormat.PKCS8,
                             pem.BestAvailableEncryption(passphrase.encode()))
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)       # never over another
    with os.fdopen(fd, "wb") as out:
        out.write(data)
    return public_of(key)


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True,     # noqa: S603, S607
                          capture_output=True).stdout


def build(out: Path, key: Ed25519PrivateKey, version: str, commit: str = "HEAD") -> Path:
    out.mkdir(parents=True)
    tracked = set(git("ls-tree", "--name-only", commit).decode().split("\n"))
    archives = {}
    for edition, name in updates.ARCHIVES.items():
        entries = [e for e in updates.ENTRIES[edition] if e in tracked]
        missing = set(updates.ENTRIES[edition]) - set(entries)
        if missing:
            raise SystemExit(f"not in the commit: {', '.join(sorted(missing))}")
        folder = name.removesuffix(".zip")
        git("archive", "--format=zip", f"--prefix={folder}/", "-o", str((out / name).resolve()),
            commit, *entries)
        data = (out / name).read_bytes()
        archives[edition] = {"file": name, "size": len(data),
                             "sha256": hashlib.sha256(data).hexdigest()}
    manifest = json.dumps({"product": "snowth_my_net", "format": 1, "version": version,
                           "date": datetime.now(UTC).strftime("%Y-%m-%d"),
                           "commit": git("rev-parse", commit).decode().strip(),
                           "archives": archives}, indent=1, sort_keys=True).encode()
    (out / updates.MANIFEST).write_bytes(manifest)
    (out / updates.SIGNATURE).write_bytes(base64.b64encode(key.sign(updates.CONTEXT + manifest)))
    return out


def check(out: Path, version: str, keys: tuple[str, ...]) -> None:
    """Read it back the way an installation will, up to the unpacked files."""
    for edition in updates.ARCHIVES:
        with tempfile.TemporaryDirectory() as folder:
            found = updates.prepare(Path(folder), edition, out, keys, current="0.0.0")
            if found.version != version:
                raise SystemExit("the release does not read back")


def make(args: argparse.Namespace) -> None:
    if git("status", "--porcelain").strip():
        raise SystemExit("commit first: a release is made from a commit")
    version = updates._version_in(ROOT)
    if not updates.VERSION.fullmatch(version):
        raise SystemExit(f"pyproject.toml says {version!r}: a release is a number such as 0.2.0")
    key = pem.load_pem_private_key(Path(args.key).read_bytes(),
                                   getpass.getpass("Passphrase of the signing key: ").encode())
    if public_of(key) not in updates.KEYS:
        raise SystemExit("this key is not in KEYS (src/snowth_my_net/updates.py): "
                         "no installation would accept the release")
    out = build(ROOT / "dist" / f"release-{version}", key, version)
    check(out, version, updates.KEYS)
    print(f"{out}\nsigned and read back: version {version}")
    command = ["gh", "release", "create", f"v{version}", "--target",
               git("rev-parse", "HEAD").decode().strip(), "--title", f"snowth_my_net {version}",
               "--generate-notes", *map(str, sorted(out.iterdir()))]
    if args.publish:
        subprocess.run(command, check=True, cwd=ROOT)                       # noqa: S603
    else:
        print("to publish it:\n  " + " ".join(command))


def main() -> None:
    parser = argparse.ArgumentParser(description="make a signed release")
    parser.add_argument("action", choices=["keygen", "make"])
    parser.add_argument("--key", default=str(DEFAULT_KEY), help=f"default: {DEFAULT_KEY}")
    parser.add_argument("--publish", action="store_true", help="make: create the GitHub release")
    args = parser.parse_args()
    if args.action == "make":
        make(args)
        return
    first = getpass.getpass("Passphrase (12 characters at least): ")
    if first != getpass.getpass("Again: "):
        raise SystemExit("the two are different")
    public = keygen(Path(args.key).expanduser(), first)
    print(f"private key: {args.key} (keep a copy offline)\npublic key:  {public}\n"
          "Put the public key in KEYS, in src/snowth_my_net/updates.py, and commit it.")


if __name__ == "__main__":
    main()
