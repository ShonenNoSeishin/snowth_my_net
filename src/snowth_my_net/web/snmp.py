"""The SNMP connections page: which addresses are polled, with which credential, and why one
does not answer.

Two rules, both from the person this was built for:

* **A community is never rendered.** The page names credentials, it never shows their value —
  the state itself only holds their names, and this page reads nothing else.
* **The password is asked again** before the page opens, and again once the confirmation has
  aged: a session left open on a screen is enough to read the inventory, not to change what the
  tool talks to.

What can be changed here is what the terminal interface already changes: the addresses to poll,
and the per-address settings the state holds; and the credentials themselves, which an admin
makes or changes here without a restart (``config.credential_store``). What is typed is kept in
a private file and never sent back in a page.
"""

from __future__ import annotations

import html
from dataclasses import dataclass

from snowth_my_net.config import credential_store
from snowth_my_net.config.effective import settings_for
from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.config.manual import ManualError, normalize_address
from snowth_my_net.snmp.target import split_host_port
from snowth_my_net.state.repo import Repo

ACTIONS = ("add", "remove", "credential", "test", "forget", "audit", "cred-save", "cred-remove")


@dataclass(frozen=True)
class Connection:
    """One address the tool polls, as the page shows it."""

    address: str                 # as the state holds it (possibly with a port)
    host: str                    # the address alone, the key of every manual setting
    origin: str                  # seed | manual | neighbor | sweep | state
    credential: str              # the name chosen by hand, or "" for "whichever answers"
    credential_source: str       # manual | config | ""
    used: str                    # the name of the credential that last worked
    status: str                  # ok | failed | never
    error: str
    failures: int
    device_name: str
    last_attempt: int | None = None     # when it was last tried
    last_ok: int | None = None          # when it last answered


def connections(loaded: LoadedConfig, repo: Repo) -> list[Connection]:
    manual = repo.manual_settings()
    names = {device["id"]: device["sys_name"] or "" for device in repo.devices()}
    used = {device["id"]: device["credential"] or "" for device in repo.devices()}
    rows = []
    for target in repo.targets():
        if target["is_alias"]:
            continue
        host = split_host_port(target["address"])[0]
        settings = settings_for(loaded.cfg, host, manual)
        status = ("ok" if target["device_status"] == "ok"
                  else "failed" if target["last_error"] or target["device_status"]
                  else "never")
        rows.append(Connection(
            address=target["address"], host=host, origin=target["origin"],
            credential=settings.credential or "",
            credential_source=settings.source("credential") if settings.credential else "",
            used=used.get(target["device_id"], ""),
            status=status, error=target["last_error"] or "",
            failures=target["consecutive_failures"],
            device_name=names.get(target["device_id"], "") or "",
            last_attempt=target["last_attempt_at"], last_ok=target["last_ok_at"],
        ))
    rows.sort(key=lambda row: row.host)
    return rows


def credential_names(loaded: LoadedConfig) -> list[str]:
    """The names a reader may choose from — never a value, never a secret."""
    return [credential.name for credential in loaded.cfg.credentials]


def users_of(loaded: LoadedConfig, repo: Repo, name: str) -> int:
    """How many addresses are tied to this credential by name."""
    pinned = {host for host, values in repo.manual_settings().items()
              if values.get("credential") == name}
    return len(pinned) + sum(1 for d in loaded.cfg.devices if d.credential == name)


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def credentials_section(loaded: LoadedConfig, t) -> str:
    """The credentials, one line each, and the form that makes one. No value, ever."""
    lines = []
    for cred in loaded.cfg.credentials:
        origin = credential_store.origin(loaded, cred.name)
        where = ", ".join(map(str, cred.scope)) or t("cred.everywhere")
        kind = "SNMP v2c" if cred.version == "2c" else f"SNMP v3 · {cred.username}"
        editable = credential_store.NAME.fullmatch(cred.name)
        change = (f'<details><summary>{_esc(t("cred.change"))}</summary>'
                  f"{credential_form(t, cred)}</details>" if editable else "")
        remove = ""
        if origin != "configuration":
            back = origin == "changed"
            remove = (f'<form class="inline" method="post" action="/snmp" data-confirm="'
                      f'{_esc(t("cred.back_confirm" if back else "cred.remove_confirm", name=cred.name))}">'  # noqa: E501
                      f'<input type="hidden" name="do" value="cred-remove">'
                      f'<input type="hidden" name="name" value="{_esc(cred.name)}">'
                      f'<button type="submit">{_esc(t("cred.back" if back else "cred.remove"))}'
                      f"</button></form>")
        lines.append(f'<li class="integration"><span class="what"><b>{_esc(cred.name)}</b> '
                     f'{_esc(kind)}</span><span class="said">{_esc(where)}</span>'
                     f'<span class="badges">{_esc(t("cred.origin_" + origin))}</span>'
                     f"{remove}{change}</li>")
    return (f'<section class="credentials"><h2>{_esc(t("cred.title"))}</h2>'
            f'<p class="note">{_esc(t("cred.help"))}</p>'
            f'<ul class="integrations">{"".join(lines)}</ul>'
            f'<details class="wl-adder"><summary>{_esc(t("cred.add"))}</summary>'
            f"{credential_form(t, None)}</details></section>")


def credential_form(t, cred) -> str:
    def options(values: tuple, chosen: str) -> str:
        return "".join(f'<option value="{v}"{" selected" if v == chosen else ""}>'
                       f'{_esc(v.upper() or t("setup.cred.none"))}</option>' for v in values)

    def field(name: str, label: str, value: str = "", secret: bool = False,
              more: str = "") -> str:
        blank = f' placeholder="{_esc(t("cred.unchanged"))}"' if secret and cred else ""
        return (f'<label>{_esc(t(label))} <input name="{name}" value="{_esc(value)}" '
                f'type="{"password" if secret else "text"}" autocomplete="off"{blank}{more}>'
                "</label>")

    version = cred.version if cred else "2c"
    who = (f'<input type="hidden" name="name" value="{_esc(cred.name)}">' if cred else
           '<input type="hidden" name="new" value="1">'
           + field("name", "setup.cred.name", more=' required maxlength="32"'))
    return (
        f'<form class="wl-add cred-form" method="post" action="/snmp">'
        f'<input type="hidden" name="do" value="cred-save">{who}'
        f'<label>{_esc(t("setup.cred.version"))} <select name="version" data-version>'
        f'<option value="2c"{" selected" if version == "2c" else ""}>SNMP v2c</option>'
        f'<option value="3"{" selected" if version == "3" else ""}>SNMP v3</option></select>'
        f'</label><span class="v2c">{field("community", "setup.cred.community", secret=True)}'
        f'</span><span class="v3">'
        f'{field("username", "setup.cred.username", (cred.username or "") if cred else "")}'
        f'<label>{_esc(t("setup.cred.auth"))} <select name="auth_protocol">'
        + options(("", *credential_store.AUTH_PROTOCOLS),
                  (cred.auth_protocol or "") if cred and version == "3" else "sha256")
        + f'</select></label>{field("auth_key", "setup.cred.auth_key", secret=True)}'
        f'<label>{_esc(t("setup.cred.priv"))} <select name="priv_protocol">'
        + options(("", *credential_store.PRIV_PROTOCOLS),
                  (cred.priv_protocol or "") if cred and version == "3" else "aes128")
        + f'</select></label>{field("priv_key", "setup.cred.priv_key", secret=True)}</span>'
        + field("scope", "setup.cred.scope",
                ", ".join(map(str, cred.scope)) if cred else "", more=' size="28"')
        + f'<label class="check"><input type="checkbox" name="collect" value="1" checked> '
        f'{_esc(t("cred.try"))}</label>'
        f'<button type="submit" class="primary">{_esc(t("cred.save"))}</button></form>')


MAX_ADDED = 256                     # one form at a time: a /24, or a list of that many


def expand_addresses(text: str, t=None) -> list[str]:
    """The addresses a reader typed: one, several (commas, spaces or lines between them), or
    a network such as 192.0.2.0/24, which stands for its hosts. Order kept, duplicates gone.
    ``t`` words the refusals in the reader's language (English without it)."""
    import ipaddress

    def refuse(key: str, english: str, **values) -> ManualError:
        return ManualError(t(key, **values) if t is not None else english.format(**values))

    found: list[str] = []
    for item in text.replace(",", " ").split():
        if "/" in item:
            try:
                network = ipaddress.ip_network(item, strict=False)
            except ValueError:
                raise refuse("web.snmp.bad_network", "'{item}' is not an IP address or a "
                             "network", item=item) from None
            if network.num_addresses > MAX_ADDED:
                raise refuse("web.snmp.too_big", "{item}: at most {max} addresses at once "
                             "(a /24)", item=item, max=MAX_ADDED)
            found += [str(host) for host in (network.hosts() if network.num_addresses > 2
                                             else network)]
        else:
            try:
                found.append(normalize_address(item))
            except ManualError:
                raise refuse("web.snmp.bad_address", "'{item}' is not an IP address",
                             item=item) from None
        if len(found) > MAX_ADDED:
            raise refuse("web.snmp.too_many", "at most {max} addresses at once", max=MAX_ADDED)
    if not found:
        raise refuse("web.snmp.no_address", "no address given")
    return list(dict.fromkeys(found))


def add_target(repo: Repo, address: str, now: int) -> str:
    """Poll this address from now on. Returns the address as it was stored."""
    host = normalize_address(address)
    repo.ensure_target(host, "manual", 0, now)
    return host


def remove_target(repo: Repo, address: str) -> str:
    host = normalize_address(address)
    repo.remove_target(host)
    return host


def set_credential(loaded: LoadedConfig, repo: Repo, address: str, name: str, now: int) -> str:
    """Pin an address to a credential by name, or let the tool try them all again."""
    host = normalize_address(address)
    if not name:
        repo.unset_manual(host, ["credential"])
        return ""
    if name not in credential_names(loaded):
        raise ManualError(f"no credential named '{name}' in the configuration")
    repo.set_manual(host, {"credential": name}, now)
    return name
