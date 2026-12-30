"""What the setup form asks, how it is checked, and the files it becomes.

The form is the only thing a person fills in. Everything else follows from it: the
configuration, one file per secret, the Compose ``.env``, the admin account. Nothing is
written until every field is valid, and the configuration is checked by the same parser the
tool itself uses, so a setup can never produce a file that the next start refuses.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field

import yaml

from snowth_my_net.config.loader import parse_config_text
from snowth_my_net.config.validate import ConfigError

MIN_ADMIN_PASSWORD = 12                       # longer than the interface's own minimum
MAX_CREDENTIALS = 6
AUTH_PROTOCOLS = ("sha", "sha224", "sha256", "sha384", "sha512", "md5")
PRIV_PROTOCOLS = ("aes128", "aes192", "aes256", "aes192c", "aes256c", "des", "3des")
COLLECT_MINUTES = (5, 10, 15, 30, 60)
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}")
ACCOUNT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@-]{0,63}")
HOSTNAME = re.compile(r"(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]{0,62}[A-Za-z0-9])?"
                      r"(\.[A-Za-z0-9]([A-Za-z0-9-]{0,62}[A-Za-z0-9])?)*")
TIMEZONE = re.compile(r"[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+){0,2}")


@dataclass
class Credential:
    name: str
    version: str                              # "2c" | "3"
    community: str = ""
    username: str = ""
    auth_protocol: str = ""
    auth_key: str = ""
    priv_protocol: str = ""
    priv_key: str = ""
    scope: list[str] = field(default_factory=list)

    @property
    def base(self) -> str:
        """Prefix of its secret files: ``snmp_<name>``, or the name when it already says snmp."""
        name = self.name.replace(".", "_")
        return name if name.lower().startswith("snmp") else "snmp_" + name

    def secret_files(self) -> dict[str, str]:
        """``{file name in secrets/: value}``; the configuration only names them."""
        base = self.base
        found = {}
        if self.version == "2c":
            found[f"{base}_community"] = self.community
        else:
            if self.auth_key:
                found[f"{base}_auth"] = self.auth_key
            if self.priv_key:
                found[f"{base}_priv"] = self.priv_key
        return found


@dataclass
class Plan:
    """A valid form: what will be written."""

    mode: str                                 # "server" | "portable"
    language: str
    seeds: list[str]
    allowed: list[str]
    exclude: list[str]
    credentials: list[Credential]
    admin: str
    admin_password: str
    collect_minutes: int = 10
    export_hours: list[int] = field(default_factory=lambda: [11, 18])
    https_port: int = 8443
    http_port: int = 8080
    bind: str = "0.0.0.0"                     # noqa: S104 - published by Compose, on purpose
    tls_hosts: list[str] = field(default_factory=lambda: ["localhost", "127.0.0.1"])
    timezone: str = "UTC"
    services: bool = False                    # the nightly service scan (off unless ticked)
    names: bool = False                       # NetBIOS, LLMNR, mDNS inside the ranges
    port_scan: bool = False                   # the scan page of one address
    mission: str = ""                         # portable: what the mission is called
    uid: int = 10001
    gid: int = 10001

    def config_text(self) -> str:
        """The configuration file, checked by the tool's own parser before it is returned."""
        credentials = []
        for cred in self.credentials:
            entry: dict = {"name": cred.name, "version": cred.version}
            files = cred.secret_files()
            base = cred.base
            if cred.version == "2c":
                entry["community_file"] = f"{base}_community"
            else:
                entry["username"] = cred.username
                if cred.auth_protocol:
                    entry["auth_protocol"] = cred.auth_protocol
                    entry["auth_key_file"] = f"{base}_auth"
                if cred.priv_protocol:
                    entry["priv_protocol"] = cred.priv_protocol
                    entry["priv_key_file"] = f"{base}_priv"
            # "Empty: every allowed range" is what the form says, so it is what is written: a
            # credential with no scope is never sent to an address a neighbour announced.
            scope = list(cred.scope) or [n for n in self.allowed if not n.endswith("/0")]
            if scope:
                entry["scope"] = scope
            assert set(files) <= {v for k, v in entry.items() if k.endswith("_file")}
            credentials.append(entry)
        hours = ",".join(str(h) for h in self.export_hours)
        collect = "0 * * * *" if self.collect_minutes == 60 else f"*/{self.collect_minutes} * * * *"
        data = {
            "version": 1,
            "general": {"language": self.language},
            "credentials": credentials,
            "discovery": {"seeds": list(self.seeds), "allowed": list(self.allowed),
                          "exclude": list(self.exclude)},
            "web": {"actions": True,
                    "auth": {"users": [{"name": self.admin, "role": "admin"}]}},
            "schedule": {"collect": collect, "export_push": f"0 {hours} * * *"},
        }
        if self.services:
            data["services"] = {"enabled": True}
        if self.names:
            data["names"] = {"probe": ["netbios", "llmnr", "mdns"],
                             "networks": list(self.allowed)}
        if self.port_scan:
            data["web"]["nmap"] = True
        header = ("# Written by 'snowth_my_net setup'. Secrets are not here: each one is a file\n"
                  "# in secrets/ (mode 600), named below. Run the setup again to change this,\n"
                  "# or edit it by hand: every key is described in docs/en/config.md.\n")
        text = header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
        parse_config_text(text, "setup")          # raises ConfigError: never a broken file
        return text

    def env_text(self) -> str:
        """The Compose ``.env``: ports, user, time zone, certificate names. No secret."""
        lines = [
            "# Written by 'snowth_my_net setup'. Run the setup again to change it.",
            f"SNOWTH_UID={self.uid}",
            f"SNOWTH_GID={self.gid}",
            f"TZ={self.timezone}",
            f"SNOWTH_HTTPS_PORT={self.https_port}",
            f"SNOWTH_HTTP_PORT={self.http_port}",
            f"SNOWTH_BIND={self.bind}",
            f"SNOWTH_TLS_HOSTS={','.join(self.tls_hosts)}",
        ]
        return "\n".join(lines) + "\n"

    def secrets(self) -> dict[str, str]:
        found: dict[str, str] = {}
        for cred in self.credentials:
            for name, value in cred.secret_files().items():
                if name.casefold() in {n.casefold() for n in found}:
                    raise ValueError(f"two credentials would share the secret file {name}")
                found[name] = value
        return found


# --------------------------------------------------------------------------- reading the form


def _one(form: dict, key: str) -> str:
    return (form.get(key) or [""])[0].strip()


def _list(text: str) -> list[str]:
    return [item for item in re.split(r"[\s,;]+", text) if item]


def _networks(text: str, errors: dict, key: str, t, required: bool) -> list[str]:
    found = []
    for item in _list(text):
        try:
            found.append(str(ipaddress.ip_network(item, strict=False)))
        except ValueError:
            errors[key] = t("setup.err.network", item=item)
            return []
    if required and not found:
        errors[key] = t("setup.err.required")
    return found


def _port(text: str, errors: dict, key: str, t) -> int:
    if not text.isdigit() or not 1 <= int(text) <= 65535:
        errors[key] = t("setup.err.port")
        return 0
    return int(text)


def read_form(form: dict, t, defaults: dict | None = None) -> tuple[Plan | None, dict[str, str]]:
    """``(plan, {})`` for a valid form, ``(None, {field: message})`` otherwise."""
    defaults = defaults or {}
    errors: dict[str, str] = {}
    mode = _one(form, "mode") or "server"
    if mode not in ("server", "portable"):
        errors["mode"] = t("setup.err.required")
    language = _one(form, "language") or "fr"
    if language not in ("fr", "en"):
        language = "fr"

    allowed = _networks(_one(form, "allowed"), errors, "allowed", t, required=True)
    exclude = _networks(_one(form, "exclude"), errors, "exclude", t, required=False)
    seeds = []
    for item in _list(_one(form, "seeds")):
        try:
            seeds.append(str(ipaddress.ip_address(item)))
        except ValueError:
            if HOSTNAME.fullmatch(item):
                seeds.append(item)
            else:
                errors["seeds"] = t("setup.err.address", item=item)
    if not seeds and "seeds" not in errors:
        errors["seeds"] = t("setup.err.required")
    if allowed and seeds and "allowed" not in errors:
        nets = [ipaddress.ip_network(n) for n in allowed]
        for seed in seeds:
            try:
                ip = ipaddress.ip_address(seed)
            except ValueError:
                continue                       # a name: resolved, then checked, at collect
            if not any(ip.version == n.version and ip in n for n in nets):
                errors["seeds"] = t("setup.err.seed_outside", item=seed)
                break

    credentials = []
    files: set[str] = set()
    for index in range(MAX_CREDENTIALS):
        cred = _credential(form, index, errors, t)
        if cred is None:
            continue
        # Compared on the secret file it gets, case folded: "a.b" and "a_b", or "lan" and
        # "snmp_lan", would otherwise write the same file and one would use the other's key.
        if cred.base.casefold() in files:
            errors[f"cred{index}_name"] = t("setup.err.duplicate")
        files.add(cred.base.casefold())
        credentials.append(cred)
    if not credentials and not any(k.startswith("cred") for k in errors):
        errors["cred0_name"] = t("setup.err.one_credential")

    portable = mode == "portable"             # one reader, on this machine: no account to name
    admin = "audit" if portable else _one(form, "admin")
    if not ACCOUNT.fullmatch(admin):
        errors["admin"] = t("setup.err.account")
    password = (form.get("admin_password") or [""])[0]
    again = (form.get("admin_password2") or [""])[0]
    if len(password) < MIN_ADMIN_PASSWORD:
        errors["admin_password"] = t("setup.err.short", min=MIN_ADMIN_PASSWORD)
    elif password != again:
        errors["admin_password2"] = t("setup.err.mismatch")
    elif admin and password.casefold() == admin.casefold():
        errors["admin_password"] = t("setup.err.same_as_name")

    minutes_text = _one(form, "collect_minutes") or "10"
    minutes = int(minutes_text) if minutes_text.isdigit() else 0
    if minutes not in COLLECT_MINUTES:
        errors["collect_minutes"] = t("setup.err.required")
    hours = []
    for item in _list(_one(form, "export_hours") or "11,18"):
        if not item.isdigit() or not 0 <= int(item) <= 23:
            errors["export_hours"] = t("setup.err.hours")
            break
        hours.append(int(item))
    hours = sorted(set(hours))
    if not hours and "export_hours" not in errors:
        errors["export_hours"] = t("setup.err.hours")

    https_port = _port(_one(form, "https_port") or "8443", errors, "https_port", t)
    http_port = _port(_one(form, "http_port") or "8080", errors, "http_port", t)
    if https_port and https_port == http_port:
        errors["http_port"] = t("setup.err.same_port")
    bind = _one(form, "bind") or "0.0.0.0"           # noqa: S104
    if bind not in ("0.0.0.0", "127.0.0.1"):          # noqa: S104
        errors["bind"] = t("setup.err.required")
    tls_hosts = []
    for item in _list(_one(form, "tls_hosts")) or ["localhost", "127.0.0.1"]:
        try:
            tls_hosts.append(str(ipaddress.ip_address(item)))
        except ValueError:
            if not HOSTNAME.fullmatch(item):
                errors["tls_hosts"] = t("setup.err.address", item=item)
                break
            tls_hosts.append(item.lower())
    timezone = _one(form, "timezone") or "UTC"
    if not TIMEZONE.fullmatch(timezone):
        errors["timezone"] = t("setup.err.timezone")

    if errors:
        return None, errors
    plan = Plan(mode, language, seeds, allowed, exclude, credentials, admin, password,
                minutes, hours, https_port, http_port, bind, list(dict.fromkeys(tls_hosts)),
                timezone, _one(form, "services") == "on", _one(form, "names") == "on",
                _one(form, "port_scan") == "on", _one(form, "mission"),
                int(defaults.get("uid", 10001)), int(defaults.get("gid", 10001)))
    try:
        plan.config_text()
    except ConfigError as exc:                        # a rule the form did not foresee
        errors["config"] = "; ".join(exc.errors)
        return None, errors
    return plan, {}


def _credential(form: dict, index: int, errors: dict, t) -> Credential | None:
    """Row ``index`` of the credentials table; ``None`` when the row is left empty."""
    p = f"cred{index}_"
    name = _one(form, p + "name")
    version = _one(form, p + "version") or "2c"
    secret_fields = ("community", "auth_key", "priv_key")
    values = {k: (form.get(p + k) or [""])[0].strip() for k in secret_fields}
    username = _one(form, p + "username")
    if not name and not username and not any(values.values()):
        return None                                   # an unused row
    if not NAME.fullmatch(name):
        errors[p + "name"] = t("setup.err.cred_name")
        return None
    scope_errors: dict = {}
    scope = _networks(_one(form, p + "scope"), scope_errors, p + "scope", t, required=False)
    errors.update(scope_errors)
    if version == "2c":
        if not values["community"]:
            errors[p + "community"] = t("setup.err.required")
            return None
        return Credential(name, "2c", community=values["community"], scope=scope)
    if version != "3":
        errors[p + "version"] = t("setup.err.required")
        return None
    auth = _one(form, p + "auth_protocol")
    priv = _one(form, p + "priv_protocol")
    if not username:
        errors[p + "username"] = t("setup.err.required")
    if auth and auth not in AUTH_PROTOCOLS:
        errors[p + "auth_protocol"] = t("setup.err.required")
    if priv and priv not in PRIV_PROTOCOLS:
        errors[p + "priv_protocol"] = t("setup.err.required")
    if auth and len(values["auth_key"]) < 8:
        errors[p + "auth_key"] = t("setup.err.v3_key")
    if priv and len(values["priv_key"]) < 8:
        errors[p + "priv_key"] = t("setup.err.v3_key")
    if priv and not auth:
        errors[p + "priv_protocol"] = t("setup.err.priv_without_auth")
    if any(k.startswith(p) for k in errors):
        return None
    return Credential(name, "3", username=username, auth_protocol=auth,
                      auth_key=values["auth_key"] if auth else "", priv_protocol=priv,
                      priv_key=values["priv_key"] if priv else "", scope=scope)
