"""The start page of the portable edition: open a mission, make one, delete one, leave.

It is the setup form's server (a link with a token, a cookie, the loopback only) with a few more
pages. One mission is open at a time; its interface is a second server on the same loopback.
"""

from __future__ import annotations

import contextlib
import hmac
import os
import secrets
import signal
import sys
import tempfile
import threading
import time
import webbrowser
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from snowth_my_net import __version__, updates
from snowth_my_net.export.atomic import atomic_write
from snowth_my_net.logs import get_logger
from snowth_my_net.portable import mission as missions
from snowth_my_net.portable.vault import MIN_PASSWORD, VaultError, WrongPassword
from snowth_my_net.setup import plan as planning
from snowth_my_net.setup.wizard import COOKIE, Handler, Wizard, WizardServer, esc

log = get_logger("portable")
MISTAKES = 5                                 # wrong passwords before a pause
PAUSE = 30.0


class Launcher(Wizard):
    def __init__(self, root: Path, language: str = "fr") -> None:
        super().__init__(root, {"language": language}, "portable")
        self.mission: missions.Mission | None = None
        self.address = ""
        self.found: updates.Release | None = None      # a newer version, once checked
        self.quit = threading.Event()
        self.code = secrets.token_urlsafe(32)    # opens the page once, for the browser started
        self.door: Path | None = None            # the private file that code is in
        self._busy = threading.Lock()
        self._mistakes = 0
        self._until = 0.0

    # ----------------------------------------------------------------- pages

    def home_page(self, t, message: str = "", tone: str = "failed") -> bytes:
        notice = (f'<p class="state notice {tone}" role="status">{esc(message)}</p>'
                  if message else "")
        token = f'<input type="hidden" name="token" value="{esc(self.token)}">'
        cards = []
        for i, name in enumerate(missions.names(self.root)):
            hidden = f'<input type="hidden" name="mission" value="{esc(name)}">'
            cards.append(
                f'<li class="mission"><b>{esc(name)}</b>'
                f'<form method="post" action="/open">{token}{hidden}'
                f'<label for="p{i}">{esc(t("setup.password"))}</label>'
                f'<input id="p{i}" type="password" name="password" required '
                f'autocomplete="off"><button class="primary">{esc(t("portable.open"))}</button>'
                f'</form><details><summary>{esc(t("portable.delete"))}</summary>'
                f'<form method="post" action="/delete">{token}{hidden}'
                f'<label for="d{i}">{esc(t("portable.delete_type"))}</label>'
                f'<input id="d{i}" name="typed" required autocomplete="off">'
                f'<button>{esc(t("portable.delete_do"))}</button></form></details></li>')
        listing = (f'<ul class="missions">{"".join(cards)}</ul>' if cards else
                   f'<p class="note">{esc(t("portable.none"))}</p>')
        foot = self.update_line(t, token)
        body = (f'{notice}<p class="intro">{esc(t("portable.home"))}</p>{listing}'
                f'<div class="portable-foot"><a class="btn primary" href="/new">'
                f'{esc(t("portable.new"))}</a><form method="post" action="/quit">{token}'
                f'<button>{esc(t("portable.quit"))}</button></form></div>{foot}')
        return self.page(t, t("portable.title"), body)

    # ----------------------------------------------------------------- updates

    def source(self) -> Path | None:
        """The files of a release copied in ``updates/`` come before the network."""
        folder = self.root / "updates"
        return folder if (folder / updates.MANIFEST).is_file() else None

    def update_line(self, t, token: str) -> str:
        """The version, and what can be done about it: only what would work is offered."""
        def button(do: str, label: str, css: str = "") -> str:
            return (f'<form method="post" action="/update">{token}'
                    f'<input type="hidden" name="do" value="{do}">'
                    f'<button class="{css}">{esc(label)}</button></form>')

        parts = []
        if self.found is not None:
            parts.append(button("install", t("upd.install", version=self.found.version),
                                "primary"))
        elif updates.KEYS and not (self.root / ".git").exists():
            parts.append(button("check", t("upd.check")))
        before = updates.previous_version(self.root, "portable")
        if before:
            parts.append(button("rollback", t("upd.rollback", version=before)))
        return (f'<div class="portable-foot update"><span class="note">'
                f'{esc(t("upd.version", version=__version__))}</span>{"".join(parts)}</div>')

    def _update(self, what: str, t) -> tuple[int, bytes, list[str]]:
        try:
            if what == "install":
                release = updates.prepare(self.root, "portable", self.source())
                version = updates.swap(self.root, "portable")
                log.info("updated to %s (%s)", version, release.sha256)
            elif what == "rollback":
                version = updates.rollback(self.root, "portable")
                log.info("back to %s", version)
            else:
                self.found = None
                found = updates.latest("portable", self.source())
                if not updates.is_newer(found):
                    return HTTPStatus.OK, self.home_page(
                        t, t("upd.latest", version=__version__), "ok"), []
                self.found = found
                return HTTPStatus.OK, self.home_page(
                    t, t("upd.found", version=found.version, date=found.date), "ok"), []
        except updates.UpdateError as exc:
            self.found = None
            return HTTPStatus.BAD_REQUEST, self.home_page(
                t, t(f"upd.err.{exc.key}", **exc.values)), []
        # This process still runs the files that were just moved aside: it leaves.
        self.quit.set()
        return HTTPStatus.OK, self.page(t, t("portable.title"), (
            f'<p class="state notice ok">{esc(t("upd.done", version=version))}</p>'
            f'<p>{esc(t("upd.restart"))}</p>')), []

    def open_page(self, t) -> bytes:
        """The mission is open: go to it (a link, and at once where scripts run)."""
        return self.page(t, t("portable.title"),
                         f'<p class="state notice ok">'
                         f'{esc(t("portable.is_open", name=self.mission.name))}</p>'
                         f'<p><a class="btn primary" data-go href="{esc(self.address)}">'
                         f'{esc(t("portable.go"))}</a></p>')

    # ----------------------------------------------------------------- the way in

    def make_door(self) -> Path:
        """Anyone on the computer can read the arguments of a process, the browser's included:
        it is given a file that leads to the page, never the link. The file is this user's
        alone, and what is in it works once."""
        text = (f'<!doctype html><meta charset="utf-8"><title>snowth_my_net</title>'
                f'<meta http-equiv="refresh" content="0;url={esc(self.home)}?once={self.code}">')
        door = missions.folder(self.root) / "start.html"
        if os.name == "posix":
            # An empty file first: on a USB stick no file is private, and the code must not
            # have been there even for a moment.
            atomic_write(door, b"", 0o600)
            if door.stat().st_mode & 0o077 == 0:
                atomic_write(door, text.encode(), 0o600)
                self.door = door
                return door
            door.unlink()
        base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
        self.door = Path(tempfile.mkdtemp(prefix="snowth-start-", dir=base)) / "start.html"
        atomic_write(self.door, text.encode(), 0o600)
        return self.door

    def use_code(self, given: str) -> bool:
        with self._busy:
            right = bool(self.code) and hmac.compare_digest(given.encode(), self.code.encode())
            if right:
                self.code = ""
                self.shut_door()
            return right

    def shut_door(self) -> None:
        if self.door is not None:
            self.door.unlink(missing_ok=True)
            if self.door.parent.name.startswith("snowth-start-"):
                with contextlib.suppress(OSError):
                    self.door.parent.rmdir()
            self.door = None

    # ----------------------------------------------------------------- actions

    def current(self) -> missions.Mission | None:
        if self.mission is not None and self.mission.is_over:
            self.mission = None
        return self.mission

    def _enter(self, mission: missions.Mission) -> str:
        """Start it; the cookie that signs its reader in."""
        mission.home = self.home
        try:
            self.address = mission.start()
        except BaseException:
            mission.close()
            raise
        self.mission = mission
        log.info("mission opened (%s)", mission.protection)
        return mission.session()

    home = ""

    def act(self, path: str, form: dict, t) -> tuple[int, bytes, list[str]]:
        """``(status, page, cookies)`` for a POST that passed every check."""
        def value(key: str) -> str:
            return (form.get(key) or [""])[0]

        with self._busy:
            if path == "/quit":
                self.quit.set()
                return HTTPStatus.OK, self.page(t, t("portable.title"),
                                                f'<p>{esc(t("portable.bye"))}</p>'), []
            if self.current() is not None:
                return HTTPStatus.OK, self.open_page(t), []
            if path == "/update":
                return self._update(value("do"), t)
            if path == "/new":
                return self._new(form, value("mission").strip(), t)
            name = value("mission")
            if name not in missions.names(self.root):
                return HTTPStatus.NOT_FOUND, self.home_page(t, t("portable.unknown")), []
            if path == "/delete":
                if value("typed").strip() != name:
                    return HTTPStatus.BAD_REQUEST, self.home_page(
                        t, t("portable.delete_mismatch")), []
                missions.delete(self.root, name)
                return HTTPStatus.OK, self.home_page(t, t("portable.deleted", name=name),
                                                     "ok"), []
            return self._open(name, value("password"), t)

    def _new(self, form: dict, name: str, t) -> tuple[int, bytes, list[str]]:
        plan, errors = planning.read_form({**form, "mode": ["portable"]}, t, self.defaults)
        if not missions.valid_name(name):
            errors["mission"] = t("portable.bad_name")
        elif name.casefold() in {n.casefold() for n in missions.names(self.root)}:
            errors["mission"] = t("portable.exists")
        if errors:
            return HTTPStatus.BAD_REQUEST, self.form_page(t, form, errors, "/new"), []
        mission = missions.Mission.create(self.root, name, plan.admin_password, plan)
        cookie = self._enter(mission)
        return HTTPStatus.OK, self.open_page(t), [cookie]

    def _open(self, name: str, password: str, t) -> tuple[int, bytes, list[str]]:
        waiting = self._until - time.monotonic()
        if waiting > 0:
            return HTTPStatus.TOO_MANY_REQUESTS, self.home_page(
                t, t("web.too_many", seconds=int(waiting) + 1)), []
        try:
            mission = missions.Mission.open(self.root, name, password)
        except (VaultError, missions.MissionError) as exc:
            self._mistakes += 1
            if self._mistakes >= MISTAKES:
                self._mistakes, self._until = 0, time.monotonic() + PAUSE
            log.warning("mission not opened: %s", exc)
            return HTTPStatus.BAD_REQUEST, self.home_page(
                t, t("portable.wrong") if isinstance(exc, WrongPassword)
                else t("portable.not_opened", reason=str(exc))), []
        self._mistakes = 0
        cookie = self._enter(mission)
        return HTTPStatus.OK, self.open_page(t), [cookie]


class LauncherHandler(Handler):
    def do_GET(self) -> None:                # name imposed by BaseHTTPRequestHandler
        path = urlparse(self.path).path
        query = parse_qs(urlparse(self.path).query)
        once, given = ((query.get(key) or [""])[0] for key in ("once", "t"))
        if path == "/" and Wizard.loopback_host(self.headers.get("Host")) and (
                (given and hmac.compare_digest(given.encode(), self.wizard.token.encode()))
                or (once and self.wizard.use_code(once))):
            # A page rather than a redirect: coming from a file, a browser would not send a
            # Strict cookie along the redirect; from a page of this server, it does.
            self.answer(HTTPStatus.OK, b'<!doctype html><meta http-equiv="refresh" '
                                       b'content="0;url=/"><a href="/">snowth_my_net</a>',
                        cookies=[f"{COOKIE}={self.wizard.token}; Path=/; HttpOnly; "
                                 "SameSite=Strict"])
            return
        if path not in ("/", "/new") or urlparse(self.path).query or not self.wizard.knows(
                self.headers.get("Cookie")):
            super().do_GET()                 # the link, the language, the files, the refusals
            return
        if self.refuse_foreign():
            return
        launcher, t = self.wizard, self.translator()
        if launcher.current() is not None:
            self.answer(HTTPStatus.OK, launcher.open_page(t))
        elif path == "/new":
            self.answer(HTTPStatus.OK, launcher.form_page(t, action="/new"))
        else:
            self.answer(HTTPStatus.OK, launcher.home_page(t))

    def dispatch(self, form: dict, t) -> None:
        launcher, path = self.wizard, urlparse(self.path).path
        if not hmac.compare_digest((form.get("token") or [""])[0].encode(),
                                   launcher.token.encode()):
            self.answer(HTTPStatus.FORBIDDEN, launcher.home_page(t, t("setup.forbidden")))
            return
        try:
            status, page, cookies = launcher.act(path, form, t)
        except Exception as exc:             # shown, never a page that does not answer
            log.exception("start page: %s failed", path)
            status, cookies = HTTPStatus.INTERNAL_SERVER_ERROR, []
            page = launcher.home_page(t, t("portable.failed", reason=str(exc)))
        self.answer(status, page, cookies=cookies)

    pages = ("/", "/new")
    posts = ("/new", "/open", "/delete", "/quit", "/update")


class LauncherServer(WizardServer):
    handler = LauncherHandler


def run(root: Path, language: str = "fr", port: int = 0, browse: bool = True,
        out=sys.stdout) -> int:
    """Serve until the reader leaves; an open mission is then saved and closed."""
    root = root.resolve()
    missions.folder(root).mkdir(mode=0o700, parents=True, exist_ok=True)
    left = missions.sweep(root)
    if left:
        print(f"wiped {left} working folder(s) a previous session had not closed", file=out)
    launcher = Launcher(root, language)
    server = LauncherServer(("127.0.0.1", port), launcher)
    launcher.home = f"http://127.0.0.1:{server.server_address[1]}/"
    link = f"{launcher.home}?t={launcher.token}"
    print(f"snowth_my_net portable\n\n    {link}\n\nOpen this link if the browser does not. "
          f"Ctrl+C closes everything and keeps the missions encrypted.\n"
          f"(mission passwords: {MIN_PASSWORD} characters at least)", file=out, flush=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # Ctrl+C, a closed terminal, a shutdown: each only asks to leave. None may raise, or a
    # second one, arriving while the mission is being saved and wiped, would cut that short.
    for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK"):
        if hasattr(signal, name) and threading.current_thread() is threading.main_thread():
            signal.signal(getattr(signal, name), lambda *_: launcher.quit.set())
    if browse:
        webbrowser.open(launcher.make_door().as_uri())
    code = 0
    try:
        while not launcher.quit.wait(0.5):
            pass
        time.sleep(0.5)                      # the last page reaches the browser
    finally:
        mission = launcher.current()
        if mission is not None:
            print("saving the mission…", file=out, flush=True)
            try:
                left = "" if mission.close() else "something could not be erased"
            except Exception as exc:             # a full disk, a USB stick pulled out
                left = f"NOT SAVED ({exc}); its data is still, unencrypted, in"
            if left:
                print(f"{left}: {mission.workdir}", file=out, flush=True)
                code = 1
        launcher.shut_door()
        server.shutdown()
        server.server_close()
    return code
