"""The setup form, served once, to one person, on the loopback.

It is reached through a link printed in the terminal, holding a random token; the token becomes
a cookie and the link stops mattering. Every page needs that cookie, every POST also carries
the token and must come from the same origin, and the Host header must be a loopback name, so
neither another site in the same browser nor another machine on the network can read or send
the form. It answers nothing else, and stops once the files are written, or after half an hour.
"""

from __future__ import annotations

import hmac
import html
import secrets
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from snowth_my_net import __version__
from snowth_my_net.i18n import Translator
from snowth_my_net.setup import plan as planning
from snowth_my_net.setup import writer

COOKIE = "snowth_setup"
LANG_COOKIE = "snowth_setup_lang"
MAX_BODY = 64 * 1024
IDLE_SECONDS = 30 * 60
LOOPBACK_NAMES = ("127.0.0.1", "localhost", "[::1]")
NEVER_REFILLED = ("admin_password", "admin_password2")
EVERYWHERE = "0.0.0.0"          # noqa: S104 - what Compose publishes the interface on
ASSETS = {"style.css": ("snowth_my_net.web.assets", "text/css; charset=utf-8"),
          "icon.svg": ("snowth_my_net.web.assets", "image/svg+xml"),
          "setup.js": ("snowth_my_net.setup", "text/javascript; charset=utf-8")}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


class Wizard:
    """State shared by the request threads: the token, the defaults, the outcome."""

    def __init__(self, root: Path, defaults: dict, mode: str = "server") -> None:
        self.root = root
        self.defaults = defaults
        self.mode = mode
        self.token = secrets.token_urlsafe(32)
        self.written: list[str] | None = None
        self.done = threading.Event()
        self.last_seen = time.monotonic()
        self.writing = threading.Lock()

    # ----------------------------------------------------------------- checks

    def knows(self, cookie_header: str | None) -> bool:
        for part in (cookie_header or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and hmac.compare_digest(value, self.token):
                return True
        return False

    @staticmethod
    def loopback_host(host_header: str | None) -> bool:
        host = (host_header or "").strip().lower()
        if host.startswith("["):
            name = host[:host.find("]") + 1]
        else:
            name = host.rsplit(":", 1)[0] if ":" in host else host
        return name in LOOPBACK_NAMES

    # ----------------------------------------------------------------- pages

    def page(self, t, title: str, body: str, here: str = "/") -> bytes:
        langs = "".join(f'<a class="lang{" on" if code == t.lang else ""}" '
                        f'href="{here}?lang={code}">'
                        f"{code.upper()}</a>" for code in ("fr", "en"))
        footer = t("portable.title" if self.mode == "portable" else "setup.footer")
        return f"""<!doctype html>
<html lang="{t.lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} — snowth_my_net</title>
<link rel="icon" href="/static/icon.svg">
<link rel="stylesheet" href="/static/style.css">
</head>
<body>
<header>
  <span class="brand">snowth_my_net</span>
  <nav><span class="tools">{langs}</span></nav>
</header>
<main class="setup">
  <h1>{esc(title)}</h1>
  {body}
</main>
<footer>{esc(footer)} · {esc(__version__)}</footer>
<script src="/static/setup.js"></script>
</body>
</html>
""".encode()

    def form_page(self, t, form: dict | None = None, errors: dict | None = None,
                  action: str = "/") -> bytes:
        form = form or {}
        errors = errors or {}
        d = self.defaults

        def value(key: str, default: str = "") -> str:
            return (form.get(key) or [default])[0]

        def error(key: str) -> str:
            return (f'<span class="field-error" id="{key}-error">{esc(errors[key])}</span>'
                    if key in errors else "")

        def described(key: str) -> str:
            ids = [f"{key}-help"] + ([f"{key}-error"] if key in errors else [])
            invalid = ' aria-invalid="true"' if key in errors else ""
            return f' aria-describedby="{" ".join(ids)}"{invalid}'

        def text_field(key: str, label: str, help_key: str, default: str = "",
                       kind: str = "text", textarea: bool = False, extra: str = "") -> str:
            # The admin password is never sent back in a page: retyped after an error, like any
            # password form. The SNMP secrets are, so that one typo elsewhere costs nothing.
            shown = "" if key in NEVER_REFILLED else esc(value(key, default))
            if textarea:
                control = (f'<textarea id="{key}" name="{key}" rows="2"{described(key)}{extra}>'
                           f"{shown}</textarea>")
            else:
                control = (f'<input id="{key}" name="{key}" type="{kind}" value="{shown}"'
                           f"{described(key)}{extra}>")
            return (f'<div class="field"><label for="{key}">{esc(t(label))}</label>{control}'
                    f'<span class="help" id="{key}-help">{esc(t(help_key))}</span>'
                    f"{error(key)}</div>")

        def select(key: str, label: str, options: list[tuple[str, str]], default: str,
                   help_key: str = "") -> str:
            chosen = value(key, default)
            opts = "".join(f'<option value="{esc(v)}"{" selected" if v == chosen else ""}>'
                           f"{esc(text)}</option>" for v, text in options)
            help_html = (f'<span class="help" id="{key}-help">{esc(t(help_key))}</span>'
                         if help_key else f'<span class="help" id="{key}-help"></span>')
            return (f'<div class="field"><label for="{key}">{esc(t(label))}</label>'
                    f'<select id="{key}" name="{key}"{described(key)}>{opts}</select>'
                    f"{help_html}{error(key)}</div>")

        top = ""
        if "config" in errors:
            top = f'<p class="state notice failed" role="alert">{esc(errors["config"])}</p>'
        elif errors:
            top = (f'<p class="state notice failed" role="alert">'
                   f'{esc(t("setup.fix", count=len(errors)))}</p>')
        previous = [] if self.mode == "portable" else writer.existing(self.root)
        if previous:
            top += (f'<p class="banner">{esc(t("setup.existing", items=", ".join(previous)))}'
                    "</p>")

        creds = []
        for index in range(planning.MAX_CREDENTIALS):
            p = f"cred{index}_"
            used = index == 0 or any(value(p + k) for k in ("name", "community", "username"))
            version = value(p + "version", "2c")
            rows = [
                text_field(p + "name", "setup.cred.name", "setup.cred.name_help",
                           "snmp-v2" if index == 0 and not form else "",
                           extra=' autocomplete="off" maxlength="32"'),
                select(p + "version", "setup.cred.version",
                       [("2c", "SNMP v2c"), ("3", "SNMP v3")], version),
                f'<div class="v2c" data-for="{p}version">'
                + text_field(p + "community", "setup.cred.community", "setup.cred.community_help",
                             kind="password", extra=' autocomplete="off"') + "</div>",
                f'<div class="v3" data-for="{p}version">'
                + text_field(p + "username", "setup.cred.username", "setup.cred.username_help",
                             extra=' autocomplete="off"')
                + select(p + "auth_protocol", "setup.cred.auth",
                         [("", t("setup.cred.none"))] + [(a, a.upper())
                                                         for a in planning.AUTH_PROTOCOLS],
                         "sha256")
                + text_field(p + "auth_key", "setup.cred.auth_key", "setup.cred.key_help",
                             kind="password", extra=' autocomplete="off"')
                + select(p + "priv_protocol", "setup.cred.priv",
                         [("", t("setup.cred.none"))] + [(a, a.upper())
                                                         for a in planning.PRIV_PROTOCOLS],
                         "aes128")
                + text_field(p + "priv_key", "setup.cred.priv_key", "setup.cred.key_help",
                             kind="password", extra=' autocomplete="off"') + "</div>",
                text_field(p + "scope", "setup.cred.scope", "setup.cred.scope_help"),
            ]
            hidden = "" if used else ' data-unused="1"'   # hidden by the script only
            creds.append(f'<fieldset class="cred" data-index="{index}"{hidden}>'
                         f'<legend>{esc(t("setup.cred.legend", n=index + 1))}</legend>'
                         f'{"".join(rows)}</fieldset>')

        minutes = [(str(m), t("setup.every", minutes=m)) for m in planning.COLLECT_MINUTES]
        portable = self.mode == "portable"
        passwords = f"""{text_field("admin_password", "setup.password", "setup.password_help"
                         if not portable else "portable.password_help",
            kind="password", extra=' autocomplete="new-password"')}
{text_field("admin_password2", "setup.password2", "setup.password2_help",
            kind="password", extra=' autocomplete="new-password"')}"""
        services = select("services", "setup.services", [("off", t("setup.services_off")),
                                                         ("on", t("setup.services_on"))], "off",
                          "setup.services_help")
        choice = [("off", t("setup.services_off")), ("on", t("feat.on"))]
        services += select("names", "feat.names", choice, "off", "feat.does.names")
        services += select("port_scan", "feat.port_scan", choice, "off", "feat.does.port_scan")
        services += f'<p class="note">{esc(t("setup.later"))}</p>'
        collect = select("collect_minutes", "setup.collect", minutes, "10", "setup.collect_help")
        first = account = access = ""
        if portable:
            first = f"""<fieldset><legend>{esc(t("portable.mission"))}</legend>
{text_field("mission", "portable.name", "portable.name_help", extra=' maxlength="48"')}
{passwords}
</fieldset>"""
            schedule = collect
        else:
            account = f"""<fieldset><legend>{esc(t("setup.account"))}</legend>
{text_field("admin", "setup.admin", "setup.admin_help", "admin",
            extra=' autocomplete="username" maxlength="64"')}
{passwords}
</fieldset>"""
            schedule = f"""{collect}
{text_field("export_hours", "setup.export", "setup.export_help", "11,18")}
{text_field("timezone", "setup.timezone", "setup.timezone_help", d.get("timezone", "UTC"))}
{services}"""
            access = f"""<fieldset><legend>{esc(t("setup.access"))}</legend>
{text_field("https_port", "setup.https_port", "setup.https_port_help", "8443",
            extra=' inputmode="numeric"')}
{text_field("http_port", "setup.http_port", "setup.http_port_help", "8080",
            extra=' inputmode="numeric"')}
{select("bind", "setup.bind", [(EVERYWHERE, t("setup.bind_all")),
                                ("127.0.0.1", t("setup.bind_local"))], EVERYWHERE)}
{text_field("tls_hosts", "setup.tls_hosts", "setup.tls_hosts_help",
            ", ".join(d.get("hostnames") or ["localhost", "127.0.0.1"]))}
</fieldset>"""
        body = f"""
<p class="intro">{esc(t("portable.intro" if portable else "setup.intro"))}</p>
{top}
<form class="setup" method="post" action="{esc(action)}" novalidate>
<input type="hidden" name="token" value="{esc(self.token)}">
<input type="hidden" name="mode" value="{esc(self.mode)}">
{first}
<fieldset><legend>{esc(t("setup.network"))}</legend>
{text_field("allowed", "setup.allowed", "setup.allowed_help", textarea=True)}
{text_field("seeds", "setup.seeds", "setup.seeds_help", textarea=True)}
{text_field("exclude", "setup.exclude", "setup.exclude_help", textarea=True)}
</fieldset>
<fieldset><legend>{esc(t("setup.credentials"))}</legend>
<p class="note">{esc(t("portable.credentials_help" if portable else "setup.credentials_help"))}</p>
{"".join(creds)}
<button type="button" class="add-cred" hidden>{esc(t("setup.cred.add"))}</button>
</fieldset>
{account}
<fieldset><legend>{esc(t("setup.schedule"))}</legend>
{schedule}
</fieldset>
{access}
<input type="hidden" name="language" value="{esc(t.lang)}">
<p><button type="submit" class="primary">{esc(t("portable.create" if portable
                                                             else "setup.submit"))}</button></p>
</form>
"""
        return self.page(t, t("portable.new" if portable else "setup.title"), body, action)

    def done_page(self, t, written: list[str]) -> bytes:
        items = "".join(f"<li><code>{esc(path)}</code></li>" for path in written)
        body = (f'<p class="state notice ok" role="status">{esc(t("setup.done"))}</p>'
                f'<p>{esc(t("setup.done_" + self.mode))}</p>'
                f'<details><summary>{esc(t("setup.written"))}</summary><ul>{items}</ul>'
                f"</details>")
        return self.page(t, t("setup.done_title"), body)

    # ----------------------------------------------------------------- the form

    def submit(self, form: dict, t) -> tuple[int, bytes]:
        sent = (form.get("token") or [""])[0]
        if not hmac.compare_digest(sent, self.token):
            return HTTPStatus.FORBIDDEN, self.page(t, t("setup.title"),
                                                   f'<p>{esc(t("setup.forbidden"))}</p>')
        with self.writing:
            if self.written is not None:                  # sent twice: already done
                return HTTPStatus.OK, self.done_page(t, self.written)
            plan, errors = planning.read_form(form, t, self.defaults)
            if plan is None:
                return HTTPStatus.BAD_REQUEST, self.form_page(t, form, errors)
            self.written = writer.write(self.root, plan)
        self.done.set()
        return HTTPStatus.OK, self.done_page(t, self.written)


class Handler(BaseHTTPRequestHandler):
    server_version = "snowth-setup"
    sys_version = ""

    @property
    def wizard(self) -> Wizard:
        return self.server.wizard            # type: ignore[attr-defined]

    def translator(self) -> Translator:
        lang = self.wizard.defaults.get("language", "fr")
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == LANG_COOKIE and value in ("fr", "en"):
                lang = value
        return Translator(lang)

    def refuse_foreign(self) -> bool:
        """True (and answered) when the request is not for this wizard on the loopback."""
        if not Wizard.loopback_host(self.headers.get("Host")):
            self.answer(HTTPStatus.MISDIRECTED_REQUEST, b"wrong host\n", "text/plain")
            return True
        return False

    pages: tuple[str, ...] = ("/",)

    def do_GET(self) -> None:               # name imposed by BaseHTTPRequestHandler
        self.wizard.last_seen = time.monotonic()
        if self.refuse_foreign():
            return
        parsed = urlparse(self.path)
        if parsed.path.startswith("/static/"):
            name = parsed.path.removeprefix("/static/")
            if name not in ASSETS:
                self.answer(HTTPStatus.NOT_FOUND, b"not found\n", "text/plain")
                return
            package, kind = ASSETS[name]
            data = resources.files(package).joinpath(name).read_bytes()
            self.answer(HTTPStatus.OK, data, kind)
            return
        if parsed.path not in self.pages:
            self.answer(HTTPStatus.NOT_FOUND, b"not found\n", "text/plain")
            return
        query = parse_qs(parsed.query)
        given = (query.get("t") or [""])[0]
        lang = (query.get("lang") or [""])[0]
        if given and hmac.compare_digest(given, self.wizard.token):
            # The link from the terminal: from now on the cookie is the key, and the address
            # bar no longer holds it.
            self.answer(HTTPStatus.SEE_OTHER, b"", "text/plain", location="/",
                        cookies=[f"{COOKIE}={self.wizard.token}; Path=/; HttpOnly; "
                                 "SameSite=Strict"])
            return
        t = self.translator()
        if not self.wizard.knows(self.headers.get("Cookie")):
            self.answer(HTTPStatus.FORBIDDEN,
                        self.wizard.page(t, t("setup.title"),
                                         f'<p>{esc(t("setup.forbidden"))}</p>'))
            return
        if lang in ("fr", "en"):
            self.answer(HTTPStatus.SEE_OTHER, b"", "text/plain", location=parsed.path,
                        cookies=[f"{LANG_COOKIE}={lang}; Path=/; SameSite=Strict"])
            return
        if self.wizard.written is not None:
            self.answer(HTTPStatus.OK, self.wizard.done_page(t, self.wizard.written))
            return
        self.answer(HTTPStatus.OK, self.wizard.form_page(t))

    def do_POST(self) -> None:              # name imposed by BaseHTTPRequestHandler
        self.wizard.last_seen = time.monotonic()
        self.close_connection = True
        if self.refuse_foreign():
            return
        t = self.translator()
        origin = self.headers.get("Origin")
        if origin is not None and not Wizard.loopback_host(urlparse(origin).netloc):
            self.answer(HTTPStatus.FORBIDDEN, b"cross-origin\n", "text/plain")
            return
        if not self.wizard.knows(self.headers.get("Cookie")) or (
                urlparse(self.path).path not in self.posts):
            self.answer(HTTPStatus.FORBIDDEN,
                        self.wizard.page(t, t("setup.title"),
                                         f'<p>{esc(t("setup.forbidden"))}</p>'))
            return
        raw = self.headers.get("Content-Length") or ""
        if (self.headers.get("Transfer-Encoding") or not raw.isascii() or not raw.isdigit()
                or int(raw) > MAX_BODY):
            self.answer(HTTPStatus.BAD_REQUEST, b"bad request\n", "text/plain")
            return
        body = self.rfile.read(int(raw)).decode("utf-8", errors="replace")
        self.dispatch(parse_qs(body, keep_blank_values=True), t)

    posts = ("/",)                          # the forms this server takes

    def dispatch(self, form: dict, t) -> None:
        status, page = self.wizard.submit(form, t)
        self.answer(status, page)

    def answer(self, status: int, body: bytes, kind: str = "text/html; charset=utf-8",
               location: str = "", cookies: list[str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind if ";" in kind else kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if location:
            self.send_header("Location", location)
        for cookie in cookies or []:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")   # no-referrer makes Origin "null"
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; "
                         "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: object) -> None:
        return                               # the form holds secrets: no access log at all


class WizardServer(ThreadingHTTPServer):
    daemon_threads = True
    handler = Handler

    def __init__(self, address: tuple[str, int], wizard: Wizard) -> None:
        super().__init__(address, self.handler)
        self.wizard = wizard


def run(root: Path, defaults: dict, listen: str = "127.0.0.1", port: int = 0,
        public_port: int | None = None, mode: str = "server", out=sys.stdout) -> int:
    """Serve the form until it is sent (0) or the half hour is over (1)."""
    wizard = Wizard(root, defaults, mode)
    server = WizardServer((listen, port), wizard)
    shown_port = public_port or server.server_address[1]
    link = f"http://127.0.0.1:{shown_port}/?t={wizard.token}"
    print(f"Open this link in your browser:\n\n    {link}\n", file=out, flush=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        while not wizard.done.wait(1):
            if time.monotonic() - wizard.last_seen > IDLE_SECONDS:
                print("setup: no activity for 30 minutes, stopped; nothing was written",
                      file=out, flush=True)
                return 1
        time.sleep(1)                        # let the browser receive the last page
        print("The form was sent; written: " + ", ".join(wizard.written or []), file=out,
              flush=True)
        return 0
    finally:
        server.shutdown()
        server.server_close()
