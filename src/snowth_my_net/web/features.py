"""The Features page: every switch in one place, and the ranges the tool may talk to.

One line per feature: what it does, what other people on the network can notice of it, and one
button. What is set here wins over the configuration file (``config.features``) and is taken up
by the next collect, export or scan, without a restart.
"""

from __future__ import annotations

import html
from http import HTTPStatus

from snowth_my_net import __version__
from snowth_my_net.config import credential_store, features
from snowth_my_net.integrations import store as integrations
from snowth_my_net.logs import get_logger
from snowth_my_net.services import settings as service_settings
from snowth_my_net.web import scan

log = get_logger("web")
HTML = "text/html; charset=utf-8"
GROUPS = (("auto", ("collect", "export", "push")),
          ("find", ("follow", "dns", "names")),
          ("scan", ("services", "port_scan")))
DETAILS = {"collect": "/runs", "export": "/files", "services": "/services"}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _reload(site) -> None:
    """Another process may have changed them; the credentials follow the ranges."""
    features.apply(site.loaded)
    credential_store.apply(site.loaded)


def _is_on(site, name: str) -> bool:
    if name == "services":
        return service_settings.effective(site.loaded).enabled
    return features.is_on(site.loaded, name)


def _unavailable(site, name: str, t) -> str:
    """Why there is no button, or ``""``."""
    if name != "services" and features.missing(site.loaded, name):
        return t(f"feat.missing.{name}")
    if name == "port_scan" and not scan.installed():
        return t("feat.missing.nmap")
    return ""


def _line(site, name: str, t, chosen: set[str]) -> str:
    why = _unavailable(site, name, t)
    on = _is_on(site, name) and not why
    if why:
        button = f'<span class="feat-state">{esc(why)}</span>'
    else:
        button = (f'<form method="post" action="/features"><input type="hidden" name="do" '
                  f'value="switch"><input type="hidden" name="name" value="{name}">'
                  f'<button type="submit" role="switch" aria-checked="{"true" if on else "false"}"'
                  f' name="on" value="{"0" if on else "1"}" class="switch{" on" if on else ""}" '
                  f'aria-label="{esc(t("feat." + name))}">'
                  f'<span>{esc(t("feat.on" if on else "feat.off"))}</span></button></form>')
    more = (f' <a href="{DETAILS[name]}">{esc(t("feat.see"))}</a>' if name in DETAILS else "")
    here = f'<span class="feat-here">{esc(t("feat.here"))}</span>' if name in chosen else ""
    return (f'<li class="feat"><div><b>{esc(t("feat." + name))}</b>{here}'
            f'<p>{esc(t("feat.does." + name))}{more}</p></div>{button}</li>')


def page(site, t, message: str = "", tone: str = "ok", typed: str | None = None) -> bytes:
    _reload(site)
    loaded = site.loaded
    chosen = features.changed(loaded)
    if service_settings.effective(loaded).source == "interface":
        chosen.add("services")
    notice = (f'<p class="state notice {esc(tone)}" role="status">{esc(message)}</p>'
              if message else "")
    groups = []
    for group, names in GROUPS:
        if site.portable:                  # a mission exports on demand and pushes nothing
            names = [n for n in names if n not in ("export", "push")]
        extra = ""
        if group == "scan":
            found = integrations.every(loaded)
            count = t("feat.integrations_state", on=sum(1 for i in found if i.enabled),
                      count=len(found))
            extra = (f'<li class="feat"><div><b>{esc(t("feat.integrations"))}</b>'
                     f'<p>{esc(t("feat.does.integrations"))}</p></div><a class="btn" '
                     f'href="/workloads?manage=1">{esc(count)}</a></li>')
        groups.append(f'<section class="feats"><h2>{esc(t("feat.group." + group))}</h2><ul>'
                      + "".join(_line(site, n, t, chosen) for n in names) + f"{extra}</ul>"
                      "</section>")
    allowed = typed if typed is not None else "\n".join(
        str(n) for n in loaded.cfg.discovery.allowed if n)
    here = (f'<span class="feat-here">{esc(t("feat.here"))}</span>' if "allowed" in chosen else "")
    ranges = (f'<section class="feats"><h2>{esc(t("feat.ranges"))}</h2>'
              f'<form class="feat-ranges" method="post" action="/features">'
              f'<input type="hidden" name="do" value="allowed">'
              f'<label for="feat-allowed">{esc(t("feat.allowed"))}</label>{here}'
              f'<textarea id="feat-allowed" name="allowed" rows="4" spellcheck="false" '
              f'maxlength="3000">{esc(allowed)}</textarea>'
              f'<p>{esc(t("feat.does.allowed"))} <a href="/snmp">{esc(t("feat.to_snmp"))}</a></p>'
              f'<button type="submit">{esc(t("feat.save"))}</button></form></section>')
    reset = (f'<form class="feat-reset" method="post" action="/features" '
             f'data-confirm="{esc(t("feat.reset_confirm"))}">'
             f'<input type="hidden" name="do" value="reset"><button type="submit" class="link">'
             f'{esc(t("feat.reset"))}</button></form>' if chosen else "")
    if not site.portable:                  # a mission is updated from the start page, closed
        reset += (f'<p class="note">{esc(t("upd.version", version=__version__))} '
                  f'{esc(t("upd.server"))} <code>./update.sh</code></p>')
    body = (f'<p class="intro">{esc(t("feat.intro"))}</p>{notice}{"".join(groups)}{ranges}{reset}')
    return site.shell("/features", t("feat.title"), body, t=t)


def act(site, form: dict, user: str, t) -> tuple[int, str, bytes]:
    """POST /features, for an admin whose password was just typed again."""
    def value(key: str) -> str:
        return (form.get(key) or [""])[0]

    what, name, on = value("do"), value("name"), value("on") == "1"
    loaded = site.loaded
    try:
        with site.writing:
            if what == "reset":
                features.forget(loaded)
                service_settings.forget(loaded)
                said = t("feat.done.reset")
            elif what == "allowed":
                found = features.set_allowed(loaded, value("allowed"))
                said = t("feat.done.allowed", count=len(found))
                waiting = _waiting(loaded)
                if waiting:
                    said += " " + t("feat.waiting", names=", ".join(waiting))
            elif what == "switch" and value("on") in ("0", "1"):
                if on and _unavailable(site, name, t):
                    raise features.FeatureError("unknown")
                if name == "services":
                    _switch_services(loaded, on)
                else:
                    features.switch(loaded, name, on)
                said = t("feat.done.on" if on else "feat.done.off", name=t(f"feat.{name}"))
            else:
                raise features.FeatureError("unknown")
            credential_store.apply(loaded)
    except features.FeatureError as exc:
        return HTTPStatus.BAD_REQUEST, HTML, page(
            site, t, t(f"feat.err.{exc.key}", **exc.values), "failed",
            value("allowed") if what == "allowed" else None)
    log.info("features: %s %s by %r", what, f"{name}={on}" if what == "switch" else "",
             user or "?")
    return HTTPStatus.OK, HTML, page(site, t, said)


def _waiting(loaded) -> list[str]:
    """The credentials that do not follow the ranges: their secret was typed for fewer."""
    credential_store.apply(loaded)
    allowed = [n for n in loaded.cfg.discovery.allowed if n]
    return [c.name for c in loaded.cfg.credentials
            if c.name in loaded.credential_limits
            or (c.scope and not credential_store.within(allowed, c.scope))]


def _switch_services(loaded, on: bool) -> None:
    now = service_settings.effective(loaded)
    intensity = now.intensity if now.intensity in service_settings.INTENSITIES else "normal"
    service_settings.save(loaded, "daily" if on else "off", now.at, now.weekday, intensity)
