"""SNMP credentials made or changed in the interface.

The configuration and the secrets folder are read-only for the interface (Docker mounts them
so). What an admin sets on the SNMP page lives in the state directory: the settings in
``snmp_credentials.json``, each secret alone in ``snmp_secrets/<name>.<field>`` (mode 600). An
entry with the name of a configured credential replaces it, until it is removed; a secret left
blank there stays the one the configuration names. Every command reads the result, so that a
change applies from the next collect, without a restart.
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import re
from pathlib import Path

from snowth_my_net.config.schema import CredentialCfg
from snowth_my_net.export.atomic import fresh_temp, replace
from snowth_my_net.logs import REDACTOR, get_logger

log = get_logger("credentials")
STORE_NAME = "snmp_credentials.json"
SECRETS_DIR = "snmp_secrets"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}")
FIELDS = {"2c": ("community",), "3": ("auth_key", "priv_key")}
SECRET_FILE = re.compile(NAME.pattern + r"\.(community|auth_key|priv_key)")
AUTH_PROTOCOLS = ("sha256", "sha384", "sha512", "sha224", "sha", "md5")
PRIV_PROTOCOLS = ("aes128", "aes192", "aes256", "aes192c", "aes256c", "3des", "des")
MAX_CREDENTIALS = 50


class CredentialError(ValueError):
    """``key`` names the message (``cred.err.<key>``), ``values`` fill it."""

    def __init__(self, key: str, **values: object) -> None:
        super().__init__(key)
        self.key, self.values = key, values


def _read(state_dir: Path) -> list[dict]:
    try:
        data = json.loads((state_dir / STORE_NAME).read_text(encoding="utf-8"))
        items = data["credentials"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [i for i in items if isinstance(i, dict) and i.get("version") in FIELDS
            and NAME.fullmatch(str(i.get("name")))] if isinstance(items, list) else []


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temp = fresh_temp(path, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _store(state_dir: Path, items: list[dict]) -> None:
    _write(state_dir / STORE_NAME, json.dumps({"credentials": items}, indent=1).encode())


def _secret(state_dir: Path, name: str, field: str) -> Path:
    return state_dir / SECRETS_DIR / f"{name}.{field}"


def within(scope: list, limits: list) -> bool:
    """True when every address of ``scope`` (empty: any) is one ``limits`` allows."""
    return not limits or (bool(scope) and all(
        any(n.version == m.version and n.subnet_of(m) for m in limits) for n in scope))


def ranges_of(loaded) -> list:
    """The allowed ranges of the configuration file, whatever the Features page made of them."""
    from snowth_my_net.config import features

    return features.base_of(loaded)["allowed"]


def _named(loaded) -> list:
    """The addresses the configuration file names one by one: seeds and declared devices."""
    found = []
    devices = [d.address for d in loaded.cfg.devices if d.address.num_addresses == 1]
    for one in [*loaded.cfg.discovery.seeds, *devices]:
        with contextlib.suppress(ValueError):          # a name has no address to write here
            found.append(ipaddress.ip_network(str(one), strict=False))
    return found


def _limits(loaded, base: CredentialCfg | None, cred: CredentialCfg, item: dict) -> list | None:
    """Where a secret of the file may go once the Features page added ranges; ``None``: no limit.

    A credential the file gives no scope may go wherever the file lets the tool go. Ranges added
    in the interface are not the file's: its secret keeps to the file's own, and to the addresses
    the file names, whatever scope the interface gave it since. This is not a scope: such a
    credential is still never tried on a neighbour.
    """
    if set(needed(cred)) <= set(item.get("own") or []) or base is None:
        if cred.scope or item.get("within") != []:
            return None                      # typed here: limited by its own scope
        limits = []                          # typed when no range was allowed
    elif base.scope:
        return None                          # never wider than the file's scope (_build)
    else:
        limits = [n for n in ranges_of(loaded) if n]
    if all(limits and within([n], limits) for n in loaded.cfg.discovery.allowed if n):
        return None
    return limits + _named(loaded)


def _build(state_dir: Path, item: dict, base: CredentialCfg | None,
           allowed: list | None = None) -> CredentialCfg:
    """The credential an entry stands for; CredentialError when a secret of it is nowhere."""
    name, version = item["name"], item["version"]
    try:
        scope = [ipaddress.ip_network(n) for n in item.get("scope") or []]
    except (ValueError, TypeError):
        raise CredentialError("scope") from None
    cred = CredentialCfg(name, version, scope)
    if version == "3":
        cred.username = str(item.get("username") or "") or None
        cred.auth_protocol = item.get("auth_protocol") or None
        cred.priv_protocol = item.get("priv_protocol") or None
        if cred.auth_protocol not in (None, *AUTH_PROTOCOLS) or cred.priv_protocol not in (
                None, *PRIV_PROTOCOLS):
            raise CredentialError("protocol")
    for field in needed(cred):
        if field in (item.get("own") or []):
            path = _secret(state_dir, name, field)
            if not path.is_file():
                raise CredentialError("missing", field=field)
            setattr(cred, f"{field}_file", str(path.resolve()))
        elif base is not None and base.version == version and (
                getattr(base, f"{field}_file") or getattr(base, f"{field}_env")):
            cred.scope = cred.scope or list(base.scope)
            if not within(cred.scope, base.scope):    # a secret goes where its owner said
                raise CredentialError("wider")
            setattr(cred, f"{field}_file", getattr(base, f"{field}_file"))
            setattr(cred, f"{field}_env", getattr(base, f"{field}_env"))
        else:
            raise CredentialError("missing", field=field)
    if not cred.scope and set(needed(cred)) <= set(item.get("own") or []):
        # "Every allowed range", said by the person who typed it: a scope like another, so that
        # a device a neighbour announced inside those ranges is asked too. The ranges of that
        # day: widened since on the Features page, they wait for the secret to be typed again.
        try:
            then = [ipaddress.ip_network(n) for n in item["within"]]
        except (KeyError, TypeError, ValueError):
            then = allowed or []
        cred.scope = [n for n in then if n and n.prefixlen]
    problems = cred.check()
    if problems:
        raise CredentialError("invalid", reason="; ".join(problems))
    return cred


def needed(cred: CredentialCfg) -> list[str]:
    if cred.version == "2c":
        return ["community"]
    return [f for f, used in (("auth_key", cred.auth_protocol), ("priv_key", cred.priv_protocol))
            if used]


def base_of(loaded) -> list[CredentialCfg]:
    """The credentials of the configuration file, as they were before ``apply``."""
    if loaded.base_credentials is None:
        loaded.base_credentials = list(loaded.cfg.credentials)
    return loaded.base_credentials


def apply(loaded) -> None:
    """Make ``loaded.cfg.credentials`` what the file and the interface say together."""
    base = base_of(loaded)
    if not loaded.cfg.web.actions:           # the interface changes nothing: the file decides
        loaded.cfg.credentials, loaded.credential_limits = list(base), {}
        return
    known = {c.name: c for c in base}
    merged, used = dict(known), {}
    for item in _read(loaded.paths.state_dir):
        try:
            merged[item["name"]] = _build(loaded.paths.state_dir, item, known.get(item["name"]),
                                          ranges_of(loaded))
            used[item["name"]] = item
        except CredentialError as exc:       # one that is broken never stops the others
            log.warning("SNMP credential %r of the interface is ignored (%s)", item["name"], exc)
    limits = {name: _limits(loaded, known.get(name), cred, used.get(name, {}))
              for name, cred in merged.items()}
    loaded.credential_limits = {name: nets for name, nets in limits.items() if nets is not None}
    loaded.cfg.credentials = list(merged.values())


def origin(loaded, name: str) -> str:
    """``configuration``, ``interface``, or ``changed`` (configured, then set there)."""
    base = name in {c.name for c in base_of(loaded)}
    if loaded.cfg.web.actions and name in {i["name"] for i in _read(loaded.paths.state_dir)}:
        return "changed" if base else "interface"
    return "configuration"


def save(loaded, new: bool, name: str, version: str, scope: str, secrets: dict[str, str],
         username: str = "", auth_protocol: str = "", priv_protocol: str = "") -> CredentialCfg:
    """Create one (``new``) or change one. A blank secret keeps the one there is."""
    state_dir = loaded.paths.state_dir
    base = {c.name: c for c in base_of(loaded)}
    items = _read(state_dir)
    names = {*base, *(i["name"] for i in items)}
    if not NAME.fullmatch(name):
        raise CredentialError("name")
    if new and name.casefold() in {n.casefold() for n in names}:
        raise CredentialError("exists", name=name)
    if not new and name not in names:
        raise CredentialError("unknown", name=name)
    if new and len(names) >= MAX_CREDENTIALS:
        raise CredentialError("many", max=MAX_CREDENTIALS)
    if version not in FIELDS:
        raise CredentialError("protocol")
    networks = []
    for word in re.split(r"[\s,;]+", scope.strip()):
        if word:
            try:
                networks.append(str(ipaddress.ip_network(word, strict=False)))
            except ValueError:
                raise CredentialError("network", item=word[:60]) from None
    if version == "3" and (not username or not username.isprintable() or len(username) > 64):
        raise CredentialError("username")
    if version == "3" and priv_protocol and not auth_protocol:
        raise CredentialError("priv")
    previous = next((i for i in items if i["name"] == name), {})
    own = set(previous.get("own") or []) if previous.get("version") == version else set()
    written = {}
    for field in FIELDS[version]:
        value = secrets.get(field, "")
        if not value:
            continue
        if value != value.strip() or not value.isprintable() or len(value) > 255:
            raise CredentialError("secret")
        if version == "3" and len(value) < 8:
            raise CredentialError("short")
        written[field] = value
    # A key that no longer serves is forgotten: turned on again, it is typed again.
    used = needed(CredentialCfg(name, version, auth_protocol=auth_protocol or None,
                                priv_protocol=priv_protocol or None))
    written = {field: value for field, value in written.items() if field in used}
    item = {"name": name, "version": version, "scope": networks,
            "own": sorted((own | set(written)) & set(used))}
    if version == "3":
        item |= {"username": username, "auth_protocol": auth_protocol,
                 "priv_protocol": priv_protocol}
    # Everything is checked on paper first: a refused form changes no file.
    for field in used:
        kept = base.get(name)
        there = field in item["own"] or (kept is not None and kept.version == version and (
            getattr(kept, f"{field}_file") or getattr(kept, f"{field}_env")))
        if not there:
            raise CredentialError("missing", field=field)
    if auth_protocol not in ("", *AUTH_PROTOCOLS) or priv_protocol not in ("", *PRIV_PROTOCOLS):
        raise CredentialError("protocol")
    # Sending a secret to more addresses takes knowing it: a session left open is not enough.
    now = next((c for c in loaded.cfg.credentials if c.name == name), None)
    kept_secret = now is not None and set(used) - set(written)
    asked = [ipaddress.ip_network(n) for n in networks]
    allowed = [n for n in loaded.cfg.discovery.allowed if n]
    if kept_secret and now.version == version and not within(asked, now.scope) and not (
            not asked and within(allowed, now.scope)):
        raise CredentialError("wider")
    # Typed when no range was allowed, and kept: it still only goes to the addresses named then.
    nowhere = bool(kept_secret and own and not previous.get("scope")
                   and previous.get("within") == [])
    if nowhere and asked and not ((named := _named(loaded)) and within(asked, named)):
        raise CredentialError("wider")
    if not asked:
        item["within"] = [] if nowhere else [str(n) for n in allowed]
    for field, value in written.items():
        REDACTOR.add(value)
        _write(_secret(state_dir, name, field), value.encode())
    cred = _build(state_dir, item, base.get(name), allowed)
    _store(state_dir, [i for i in items if i["name"] != name] + [item])
    _tidy(state_dir)
    apply(loaded)
    return cred


def remove(loaded, name: str) -> bool:
    """Forget what the interface set: a configured credential is the file's again."""
    state_dir = loaded.paths.state_dir
    items = _read(state_dir)
    kept = [i for i in items if i["name"] != name]
    if len(kept) == len(items):
        return False
    _store(state_dir, kept)
    _tidy(state_dir)
    apply(loaded)
    return True


def _tidy(state_dir: Path) -> None:
    """Delete the secret files no entry uses any more."""
    used = {f"{i['name']}.{field}" for i in _read(state_dir) for field in i.get("own") or []}
    folder = state_dir / SECRETS_DIR
    for path in folder.iterdir() if folder.is_dir() else ():
        if SECRET_FILE.fullmatch(path.name) and path.name not in used:
            path.unlink(missing_ok=True)
