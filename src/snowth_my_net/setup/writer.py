"""Write what the setup decided, in the layout of a Compose deployment.

    <root>/config/snowth_my_net.yml   0640  the configuration (names of secrets, no value)
    <root>/config/extensions/         0750  mounted by Compose: it must exist, or Docker creates
                                            it as root
    <root>/secrets/<name>             0600  one value per file
    <root>/.env                       0640  ports, user, time zone
    <root>/data/web_accounts.json     0600  the admin account (a scrypt hash)
    <root>/output/                    0750

A previous installation is moved aside first, into ``<root>/backup-<time>/`` (0700), so that a
setup run by mistake loses nothing. Every file is written to a private temporary name and
renamed into place: a crash leaves the old file or the new one, never half of one.
"""

from __future__ import annotations

import os
import shutil
import stat
import time
from pathlib import Path

from snowth_my_net.export.atomic import fresh_temp, replace
from snowth_my_net.setup.plan import Plan
from snowth_my_net.web.accounts import STORE_NAME, Store
from snowth_my_net.web.auth import hash_password

CONFIG = Path("config") / "snowth_my_net.yml"
ENV = Path(".env")
# Moved aside by a new setup. The accounts too: a setup decides who is admin, and an account
# made earlier on the Accounts page (an admin, perhaps) must not survive it unnoticed.
KEPT = (CONFIG, ENV, Path("secrets"), Path("data") / "web_accounts.json",
        Path("data") / "web_sessions.json")


def existing(root: Path) -> list[str]:
    """What a setup would move aside: shown on the form before anything happens."""
    return [str(path) for path in KEPT if (root / path).exists()]


def write(root: Path, plan: Plan) -> list[str]:
    """Write the deployment; return the paths written, relative to ``root``."""
    config = plan.config_text()                  # checked first: nothing written if it fails
    root = root.resolve()
    _backup(root)
    for folder, mode in (("config", 0o750), ("config/extensions", 0o750), ("secrets", 0o700),
                         ("data", 0o750), ("output", 0o750)):
        path = root / folder
        path.mkdir(parents=True, exist_ok=True)
        _chmod(path, mode)
    written = [_put(root, CONFIG, config, 0o640), _put(root, ENV, plan.env_text(), 0o640)]
    for name, value in plan.secrets().items():
        written.append(_put(root, Path("secrets") / name, value + "\n", 0o600))
    store = Store(root / "data" / STORE_NAME)
    store.set(plan.admin, hash_password(plan.admin_password), must_change=False)
    _chmod(root / "data" / STORE_NAME, 0o600)
    written.append(str(Path("data") / STORE_NAME))
    return written


def _backup(root: Path) -> None:
    found = [path for path in KEPT if (root / path).exists()]
    if not found:
        return
    target = root / time.strftime("backup-%Y%m%d-%H%M%S")
    target.mkdir(mode=0o700)
    # It holds secrets in clear: never committed by mistake (the repository ignores
    # backup-*/ as well), never sent to a Docker build (.dockerignore).
    (target / ".gitignore").write_text("*\n", encoding="utf-8")
    for path in found:
        destination = target / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(root / path), str(destination))


def _put(root: Path, relative: Path, text: str, mode: int) -> str:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = fresh_temp(path, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return str(relative)


def _chmod(path: Path, mode: int) -> None:
    try:
        path.chmod(mode)
    except OSError:                              # a file system without modes (a USB stick)
        pass
    else:
        if path.is_file() and path.stat().st_mode & stat.S_IRWXO:
            raise OSError(f"{path} is readable by everyone and its mode cannot be changed")
