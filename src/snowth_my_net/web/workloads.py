"""The Workloads page: containers and virtual machines, and the integrations that list them.

Everyone reads the table. An admin (with web.actions) also sees the integrations, one line each:
on or off, read now, and the ones added here can be removed. Adding one is two steps for an
https server: the address first, whose certificate is shown to be compared with the server's
own; then the name, the token and the choice of trust. The token is typed once, in the second
step, and never sent back in a page.
"""

from __future__ import annotations

import html
from urllib.parse import quote

from snowth_my_net.clock import local_time
from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.integrations import store
from snowth_my_net.state.repo import Repo

KINDS = ("container", "vm", "lxc", "node")


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def table(loaded: LoadedConfig, repo: Repo, now: int, t, kind: str = "") -> object:
    from snowth_my_net.web.pages import Cell, Table, When, help_for

    found = repo.workloads()
    stale = now - 2 * 86400
    counts = {k: sum(1 for w in found if w["kind"] == k) for k in KINDS}
    rows = []
    for w in found:
        if kind and w["kind"] != kind:
            continue
        addresses = [a["ip"] for a in w["addresses"] if a.get("ip")]
        macs = [a["mac"] for a in w["addresses"] if a.get("mac") and not a.get("ip")]
        ports = ", ".join(f"{p['published']}→{p['port']}/{p['proto']}" if p.get("published")
                          else f"{p['port']}/{p['proto']}" for p in w["ports"][:8])
        state = w["state"] or "-"
        tone = "ok" if state == "running" else ("dim" if w["last_seen"] < stale else "")
        gone = w["last_seen"] < stale
        rows.append([
            Cell(t(f"wl.kind.{w['kind']}", default=w["kind"])), Cell(w["name"], title=w["id"]),
            w["host"], Cell(t(f"wl.state.{state}", default=state), tone=tone,
                            note=t("svc.gone") if gone else ""),
            Cell(addresses[0] if addresses else (macs[0] if macs else ""),
                 more=tuple(addresses[1:] + macs[1:]) if len(addresses) + len(macs) > 1 else ()),
            ports, Cell(w["image"], title=w["image"]), w["stack"],
            Cell(w["source"].split(":", 1)[1], title=w["source"]), When(w["last_seen"])])
    columns = [(t("col.kind"), "text"), (t("col.name"), "text"), (t("wl.col.host"), "text"),
               (t("col.state"), "text"), (t("col.ip"), "text"), (t("wl.col.ports"), "text"),
               (t("wl.col.image"), "text"), (t("wl.col.stack"), "text"),
               (t("wl.col.source"), "text"), (t("col.seen"), "text")]
    keys = ["kind", "name", "host", "state", "ip", "ports", "image", "stack", "source", "seen"]
    views = [(t("wl.view.all", count=len(found)), "/workloads", not kind)]
    views += [(t(f"wl.view.{k}", count=counts[k]), f"/workloads?kind={k}", kind == k)
              for k in KINDS if counts[k]]
    return Table(columns, rows, len(rows),
                 t("wl.unread" if store.every(loaded) else "wl.none"),
                 help_for(t, "workloads", columns, keys), keys, views)


def panel(loaded: LoadedConfig, t, admin: bool, busy: bool, message: str = "",
          tone: str = "ok", peeked=None, draft: dict | None = None,
          unlocked: bool = True) -> str:
    """The integrations, one line each; the add form folded away (open after a peek).

    Only an admin sees them (their addresses say where the hypervisors are), and manages them
    once the password was typed again.
    """
    notice = (f'<p class="state notice {esc(tone)}" role="status">{esc(message)}</p>'
              if message else "")
    if not admin:
        return notice
    if not unlocked:
        return (f'{notice}<p class="wl-manage"><a class="btn" href="/workloads?manage=1">'
                f'{esc(t("wl.manage"))}</a></p>')
    found = store.every(loaded)
    last = store.status(loaded)
    lines = []
    for i in found:
        state = last.get(i.name) or {}
        said = (t("wl.int.failed", error=state["error"].replace(
            "timed out", t("reason.word.timeout"))) if state.get("error") else
                t("wl.int.read", when=local_time(state["at"]), count=state.get("workloads", 0))
                if state.get("at") else t("wl.int.never"))
        badges = [t("wl.int.on") if i.enabled else t("wl.int.off"),
                  t(f"wl.int.origin.{i.origin}")]
        if not i.verified:
            badges.append(t("wl.int.insecure"))
        buttons = ""
        if admin:
            disabled = " disabled" if busy or not i.enabled else ""
            buttons = (
                f'<form class="inline" method="post" action="/integrations">'
                f'<input type="hidden" name="name" value="{esc(i.name)}">'
                f'<button type="submit" name="do" value="read"{disabled}>'
                f'{esc(t("wl.int.read_now"))}</button>'
                f'<button type="submit" name="do" value="{"off" if i.enabled else "on"}">'
                f'{esc(t("wl.int.switch_off" if i.enabled else "wl.int.switch_on"))}</button>'
                + (f'<button type="submit" name="do" value="remove" data-confirm="'
                   f'{esc(t("wl.int.remove_confirm", name=i.name))}">'
                   f'{esc(t("wl.int.remove"))}</button>' if i.origin == "interface" else "")
                + "</form>")
        warn = " bad" if not i.verified or state.get("error") else ""
        lines.append(f'<li class="integration{warn}"><span class="what"><b>{esc(i.name)}</b> '
                     f'{esc(t("wl.int.kind." + i.kind))} · <code>{esc(_shown_url(i.cfg.url))}'
                     f'</code></span><span class="badges">{esc(" · ".join(badges))}</span>'
                     f'<span class="said">{esc(said)}</span>{buttons}</li>')
    listing = (f'<ul class="integrations">{"".join(lines)}</ul>' if lines else
               f'<p class="note">{esc(t("wl.int.empty"))}</p>')
    add = add_form(t, peeked, draft or {}) if admin else ""
    return (f'<section class="wl-panel"><h2>{esc(t("wl.integrations"))}</h2>{notice}'
            f"{listing}{add}</section>")


def _shown_url(url: str) -> str:
    """scheme://host:port only: nothing a path, a query or a mistake could hold."""
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.scheme == "unix":
        return url[:60]
    return f"{parsed.scheme}://{parsed.hostname}" + (f":{parsed.port}" if parsed.port else "")


def add_form(t, peeked, draft: dict) -> str:
    """Step one: the kind and the address. Step two, for https: the certificate as the server
    presents it, then the name, the token and the trust."""
    kind = draft.get("kind", "proxmox")
    url = draft.get("url", "")
    opened = " open" if peeked is not None or draft.get("error") else ""
    kinds = "".join(f'<option value="{k}"{" selected" if k == kind else ""}>'
                    f'{esc(t("wl.int.kind." + k))}</option>' for k in store.KINDS)
    first = (f'<form method="post" action="/integrations" class="wl-add">'
             f'<input type="hidden" name="do" value="peek">'
             f'<label>{esc(t("wl.add.kind"))} <select name="kind">{kinds}</select></label>'
             f'<label>{esc(t("wl.add.url"))} <input name="url" value="{esc(url)}" required '
             f'placeholder="https://192.0.2.50:8006" autocomplete="off"></label>'
             f'<button type="submit">{esc(t("wl.add.next"))}</button>'
             f'<p class="note">{esc(t("wl.add.url_help"))}</p></form>')
    second = ""
    if peeked is not None:
        cert = ""
        if peeked:
            cert = (f'<div class="cert"><p>{esc(t("wl.add.cert_intro"))}</p><dl>'
                    f'<dt>{esc(t("wl.add.fingerprint"))}</dt><dd><code>{esc(peeked.fingerprint)}'
                    f'</code></dd><dt>{esc(t("wl.add.subject"))}</dt><dd>{esc(peeked.subject)}</dd>'
                    f'<dt>{esc(t("wl.add.until"))}</dt><dd>{esc(peeked.not_after)}</dd></dl>'
                    f'<p class="note">{esc(t("wl.add.compare_" + kind))}</p></div>'
                    f'<input type="hidden" name="fingerprint" value="{esc(peeked.fingerprint)}">')
            trust = (f'<fieldset class="trust"><legend>{esc(t("wl.add.trust"))}</legend>'
                     f'<label><input type="radio" name="trust" value="pin" checked> '
                     f'{esc(t("wl.add.trust_pin"))}</label>'
                     f'<label><input type="radio" name="trust" value="system"> '
                     f'{esc(t("wl.add.trust_system"))}</label>'
                     f'<label class="danger"><input type="radio" name="trust" value="none"> '
                     f'{esc(t("wl.add.trust_none"))}</label></fieldset>')
        else:
            trust = ""
        token = ""
        if kind == "proxmox":
            token = (f'<label>{esc(t("wl.add.token"))} <input name="token" type="password" '
                     f'required autocomplete="off" placeholder="snowth@pve!snowth=…"></label>'
                     f'<p class="note">{esc(t("wl.add.token_help"))}</p>')
        host = ""
        if kind == "docker":
            host = (f'<label>{esc(t("wl.add.host_address"))} <input name="host_address" '
                    f'value="{esc(draft.get("host_address", ""))}" placeholder="192.0.2.10">'
                    f'</label><p class="note">{esc(t("wl.add.docker_help"))}</p>')
        second = (f'<form method="post" action="/integrations" class="wl-add">'
                  f'<input type="hidden" name="do" value="add">'
                  f'<input type="hidden" name="kind" value="{esc(kind)}">'
                  f'<input type="hidden" name="url" value="{esc(url)}">{cert}'
                  f'<label>{esc(t("wl.add.name"))} <input name="name" required maxlength="32" '
                  f'value="{esc(draft.get("name", ""))}" '
                  f'placeholder="{"pve" if kind == "proxmox" else "docker"}"></label>'
                  f'{token}{host}{trust}'
                  f'<button type="submit" class="primary">{esc(t("wl.add.save"))}</button>'
                  f"</form>")
    error = (f'<p class="state notice failed" role="alert">{esc(draft["error"])}</p>'
             if draft.get("error") else "")
    return (f'<details class="wl-adder"{opened}><summary>{esc(t("wl.add.title"))}</summary>'
            f"{error}{first}{second}</details>")


def link(kind: str) -> str:
    return f"/workloads?kind={quote(kind)}"
