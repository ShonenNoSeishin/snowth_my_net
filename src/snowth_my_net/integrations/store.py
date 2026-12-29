"""Integrations as the interface sees them: the configured ones, and the ones added there.

The configuration and the secrets folder are read-only for the interface (Docker mounts them
so). An integration added in the browser lives in the state directory instead: its settings
in ``integrations.json``, its token alone in ``integration_secrets/<name>`` (mode 600). A
configured integration can be switched off there too, which the next read obeys.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.config.schema import DockerCfg, ProxmoxCfg
from snowth_my_net.config.secrets import SecretError, resolve_secret
from snowth_my_net.export.atomic import fresh_temp, replace

STORE_NAME = "integrations.json"
SECRETS_DIR = "integration_secrets"
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
KINDS = ("docker", "proxmox")


@dataclass
class Integration:
    kind: str                       # docker | proxmox
    cfg: DockerCfg | ProxmoxCfg
    origin: str                     # "configuration" or "interface"
    enabled: bool = True
    problems: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.cfg.name

    @property
    def source(self) -> str:        # the key of its workloads in the state
        return f"{self.kind}:{self.cfg.name}"

    @property
    def verified(self) -> bool:
        return not getattr(self.cfg, "insecure", False)


def _path(loaded: LoadedConfig) -> Path:
    return loaded.paths.state_dir / STORE_NAME


def _read(loaded: LoadedConfig) -> dict:
    try:
        data = json.loads(_path(loaded).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"items": [], "disabled": []}
    if not isinstance(data, dict):
        return {"items": [], "disabled": []}
    return {"items": [i for i in data.get("items") or [] if isinstance(i, dict)],
            "disabled": [str(n) for n in data.get("disabled") or []]}


def _write(loaded: LoadedConfig, data: dict) -> None:
    path = _path(loaded)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = fresh_temp(path, 0o640)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(data, out, indent=1, sort_keys=True)
        replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _build(kind: str, values: dict) -> DockerCfg | ProxmoxCfg:
    """The settings of an integration of the interface, when it is added as when it is read
    back. Its token is a file of its own (``token_of``): the marker says there is one, or the
    check of a Proxmox integration would ask for the configuration's ``token_file``."""
    if kind == "docker":
        return DockerCfg(**values)
    return ProxmoxCfg(**{**values, "token_file": "(interface)"})


def every(loaded: LoadedConfig) -> list[Integration]:
    """All integrations, configured first, each with whether it is on."""
    data = _read(loaded)
    found = [Integration("docker", c, "configuration") for c in loaded.cfg.integrations.docker]
    found += [Integration("proxmox", c, "configuration")
              for c in loaded.cfg.integrations.proxmox]
    taken = {i.name for i in found}
    for item in data["items"]:
        kind, name = item.get("kind"), str(item.get("name") or "")
        if kind not in KINDS or not NAME.fullmatch(name) or name in taken:
            continue
        values = {k: v for k, v in item.items() if k not in ("kind", "enabled")}
        try:
            cfg = _build(kind, values)
        except TypeError:
            continue
        found.append(Integration(kind, cfg, "interface", bool(item.get("enabled", True)),
                                 cfg.check()))
        taken.add(name)
    for integration in found:
        if integration.origin == "configuration":
            integration.enabled = integration.name not in data["disabled"]
    if not loaded.cfg.web.actions:            # the interface changes nothing: the file decides
        found = [i for i in found if i.origin == "configuration"]
        for i in found:
            i.enabled = True
    return found


def token_of(loaded: LoadedConfig, integration: Integration) -> str:
    """The Proxmox token: the configuration's file or variable, or the interface's file."""
    cfg = integration.cfg
    if integration.origin == "interface":
        path = loaded.paths.state_dir / SECRETS_DIR / cfg.name
        try:
            return path.read_text(encoding="utf-8").strip()
        except OSError:
            raise SecretError(f"the token of {cfg.name} is missing ({path})") from None
    secret, _warnings = resolve_secret(cfg.token_file, cfg.token_env, loaded.paths.secrets_dir,
                                       f"integration {cfg.name} token")
    return secret.reveal()


def add(loaded: LoadedConfig, kind: str, values: dict, token: str = "") -> Integration:
    """Record an integration made in the interface; ValueError says what is wrong."""
    name = str(values.get("name") or "")
    if kind not in KINDS or not NAME.fullmatch(name):
        raise ValueError("name: lower case letters, digits, _ -")
    if name in {i.name for i in every(loaded)}:
        raise ValueError(f"an integration named {name} exists already")
    cfg = _build(kind, values)
    problems = cfg.check()
    if problems:
        raise ValueError("; ".join(problems))
    if kind == "proxmox":
        if "!" not in token or "=" not in token or not token.isprintable():
            raise ValueError("the token reads user@realm!id=secret")
        secrets = loaded.paths.state_dir / SECRETS_DIR
        secrets.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, temp = fresh_temp(secrets / name, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(token)
        replace(temp, secrets / name)
    data = _read(loaded)
    stored = {k: v for k, v in values.items() if v not in (None, "")}
    data["items"].append({"kind": kind, "enabled": True, **stored})
    _write(loaded, data)
    return next(i for i in every(loaded) if i.name == name)


STATUS_NAME = "integrations_status.json"


def status(loaded: LoadedConfig) -> dict:
    """``{name: {at, error, workloads, services}}``: how each one went the last time."""
    try:
        data = json.loads((loaded.paths.state_dir / STATUS_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_status(loaded: LoadedConfig, results: dict) -> None:
    merged = {**status(loaded), **results}
    path = loaded.paths.state_dir / STATUS_NAME
    with contextlib.suppress(OSError):
        fd, temp = fresh_temp(path, 0o640)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(merged, out)
        replace(temp, path)


def remove(loaded: LoadedConfig, name: str) -> bool:
    """Forget an integration made in the interface, and its token."""
    data = _read(loaded)
    kept = [i for i in data["items"] if i.get("name") != name]
    if len(kept) == len(data["items"]):
        return False
    data["items"] = kept
    _write(loaded, data)
    with contextlib.suppress(FileNotFoundError):
        (loaded.paths.state_dir / SECRETS_DIR / name).unlink()
    return True


def switch(loaded: LoadedConfig, name: str, enabled: bool) -> bool:
    data = _read(loaded)
    target = next((i for i in every(loaded) if i.name == name), None)
    if target is None:
        return False
    if target.origin == "interface":
        for item in data["items"]:
            if item.get("name") == name:
                item["enabled"] = enabled
    else:
        disabled = set(data["disabled"])
        (disabled.discard if enabled else disabled.add)(name)
        data["disabled"] = sorted(disabled)
    _write(loaded, data)
    return True
