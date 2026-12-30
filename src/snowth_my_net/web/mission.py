"""The Mission page of the portable edition: how it is protected, save, close, finish."""

from __future__ import annotations

import html
from http import HTTPStatus

from snowth_my_net.clock import local_time
from snowth_my_net.logs import get_logger
from snowth_my_net.web.auth import verify_password

log = get_logger("web")
HTML = "text/html; charset=utf-8"


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def page(site, t, message: str = "", tone: str = "ok") -> bytes:
    mission = site.portable
    notice = (f'<p class="state notice {tone}" role="status">{esc(message)}</p>'
              if message else "")
    shield = (f'<p class="{"banner" if mission.protection == "disk" else "note"}">'
              f'{esc(t("mission.shield_" + mission.protection))}</p>')

    def form(do: str, body: str = "", button: str = "", css: str = "") -> str:
        return (f'<form class="mission-act" method="post" action="/mission">'
                f'<input type="hidden" name="do" value="{do}">{body}'
                f'<button type="submit" class="{css}">{esc(t(button))}</button></form>')

    password = (f'<label for="mission-password">{esc(t("mission.password"))}</label>'
                f'<input id="mission-password" name="password" type="password" required '
                f'autocomplete="off">')
    body = (
        f'{notice}<section class="mission-card"><h2>{esc(t("mission.keep"))}</h2>'
        f'<p>{esc(t("mission.keep_help", when=local_time(int(mission.saved_at))))}</p>{shield}'
        f'<div class="mission-row">{form("export", "", "mission.export_do")}'
        f'{form("save", "", "mission.save_do")}'
        f'{form("close", "", "mission.close_do", "primary")}</div></section>'
        f'<section class="mission-card end"><h2>{esc(t("mission.finish"))}</h2>'
        f'<p>{esc(t("mission.finish_help"))}</p>'
        f'{form("finish", password, "mission.finish_do", "danger")}</section>')
    return site.shell("/mission", t("mission.title", name=mission.name), body, t=t)


def last_page(site, t, text: str, tone: str = "ok", path: str = "") -> bytes:
    shown = f'<p>{esc(t("mission.zip"))} <code>{esc(path)}</code></p>' if path else ""
    body = (f'<p class="state notice {tone}" role="status">{esc(text)}</p>{shown}'
            f'<p><a class="btn" href="{esc(site.portable.home)}">{esc(t("mission.home"))}</a></p>')
    return site.shell("", t("mission.title", name=site.portable.name), body, logged_in=False, t=t)


def act(site, form: dict, address: str, t) -> tuple[int, str, bytes]:
    """POST /mission, for the admin a mission has. Finishing asks for the password again."""
    from snowth_my_net.portable.mission import MissionError
    from snowth_my_net.portable.vault import VaultError

    mission = site.portable
    what = (form.get("do") or [""])[0]
    try:
        if what == "save":
            mission.save()
            return HTTPStatus.OK, HTML, page(site, t, t("mission.saved"))
        if what == "export":
            if site.jobs.current is not None:     # it would be ended, and the zip half empty
                return HTTPStatus.CONFLICT, HTML, page(site, t, t("web.do.busy"), "failed")
            target = mission.export()
            return HTTPStatus.OK, HTML, page(site, t, t("mission.exported", path=target))
        if what == "close":
            clean = mission.close()
            text = t("mission.closed") if clean else t("mission.left", path=mission.workdir)
            return HTTPStatus.OK, HTML, last_page(site, t, text, "ok" if clean else "failed")
        if what == "finish":
            waiting = site.logins.begin(address)
            if waiting > 0:
                return HTTPStatus.TOO_MANY_REQUESTS, HTML, page(
                    site, t, t("web.too_many", seconds=int(waiting) + 1), "failed")
            account = site.account_of(site.request.user)
            if account is None or not verify_password((form.get("password") or [""])[0],
                                                      account.hash):
                return HTTPStatus.UNAUTHORIZED, HTML, page(site, t, t("mission.wrong"), "failed")
            site.logins.succeeded(address)
            target, clean = mission.finish()
            text = t("mission.finished") if clean else t("mission.left", path=mission.workdir)
            return HTTPStatus.OK, HTML, last_page(site, t, text, "ok" if clean else "failed",
                                                  str(target))
    except (MissionError, VaultError, OSError) as exc:
        log.exception("mission: %s failed", what)
        return HTTPStatus.INTERNAL_SERVER_ERROR, HTML, page(
            site, t, t("mission.failed", reason=str(exc)), "failed")
    return HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"not found\n"
