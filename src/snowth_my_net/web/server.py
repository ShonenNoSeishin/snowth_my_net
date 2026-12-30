"""Web interface: a small HTTP server over the state, no dependency beyond Python.

Design, on purpose:

* **Nothing here can write to a device.** SNMP stays read-only everywhere; this server only
  reads the state, through a read-only connection opened for each request.
* **What it may change is small and named**: the names and descriptions given to a MAC (a file
  of their own, beside the state), the addresses polled and the credential chosen for each (behind
  the password asked again), the account passwords, and the commands its buttons start — which
  run as separate processes, the same ones a shell would run, so the state lock stays theirs.
* **No secret is ever rendered** — the state only holds credential names, never their values.
* **It binds to the loopback by default** (``web.bind``). With accounts it asks for a login;
  put a TLS reverse proxy in front of it if you expose it beyond the machine.
"""

from __future__ import annotations

import dataclasses
import hashlib
import html
import json
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse

from snowth_my_net import __version__
from snowth_my_net.clock import Clock, local_time, local_zone
from snowth_my_net.config import credential_store
from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.config.manual import ManualError, normalize_address
from snowth_my_net.config.schema import LOOPBACK, WEB_ROLES
from snowth_my_net.i18n import Translator, detect_language
from snowth_my_net.lock import LockBusy, StateLock
from snowth_my_net.logs import get_logger
from snowth_my_net.merge.view import build_view
from snowth_my_net.names import (
    MAX_IMPORT_BYTES,
    MAX_LENGTH,
    NameError_,
    clean_mac,
    import_log,
    import_names,
    plan_import,
    store_for,
)
from snowth_my_net.names import template as names_template
from snowth_my_net.snmp import audit
from snowth_my_net.snmp.target import split_host_port
from snowth_my_net.state.db import StateError, open_db
from snowth_my_net.state.repo import Repo
from snowth_my_net.web import (
    doctext,
    features,
    mapviews,
    nodeimport,
    pages,
    portpages,
    snmp,
    topology,
)
from snowth_my_net.web import scan as scanpage
from snowth_my_net.web.accounts import (
    MIN_LENGTH,
    STORE_NAME,
    Account,
    Store,
    initial_password,
    valid_name,
)
from snowth_my_net.web.auth import (
    COOKIE,
    DUMMY_HASH,
    SCHEME,
    SESSIONS_NAME,
    LoginLimiter,
    Sessions,
    hash_password,
    parse_cookie,
    parse_hash,
    same_cost,
    verify_password,
)
from snowth_my_net.web.jobs import ACTIONS, Runner
from snowth_my_net.web.pages import Cell, Editable
from snowth_my_net.web.reasons import say

LANGUAGES = ("en", "fr")
LANG_COOKIE = "snowth_lang"

log = get_logger("web")
ASSETS = {"style.css": "text/css; charset=utf-8", "app.js": "text/javascript; charset=utf-8",
          "topology.js": "text/javascript; charset=utf-8",
          "mapviews.js": "text/javascript; charset=utf-8", "icon.svg": "image/svg+xml"}


# Paths that only take a form, and the page each one belongs to.
POST_ONLY = {"/action": "/runs", "/services-run": "/services", "/services-settings": "/services",
             "/service-label": "/services", "/integrations": "/workloads", "/confirm": "/",
             "/dependencies": "/topology?view=apps", "/name": "/nodes"}
NEEDS_STATE = frozenset({"/", "/ports", "/nodes", "/node", "/links", "/topology", "/unreachable",
                         "/services", "/workloads", "/runs", "/files", "/report", "/scan",
                         "/topology.drawio"})


def _asset_bytes() -> dict[str, bytes]:
    return {name: resources.files("snowth_my_net.web.assets").joinpath(name).read_bytes()
            for name in ASSETS}


# Read once: they ship with the package. Their URLs carry a hash of their content, so that a
# browser keeps them for a year and still never runs an old script after an update.
ASSET_DATA = _asset_bytes()
ASSET_VERSION = hashlib.sha256(b"".join(ASSET_DATA[name] for name in sorted(ASSET_DATA))
                               ).hexdigest()[:12]
STATIC_CACHE = "public, max-age=31536000, immutable"
# The summary carries its own stylesheet, to open anywhere as one file: served here, it gets a
# policy that allows that one stylesheet (by its hash) and nothing else, no script at all.
REPORT_TYPE = "text/html; charset=utf-8; report"
CONTENT_TYPES = {".csv": "text/csv; charset=utf-8", ".json": "application/json; charset=utf-8",
                 ".html": "text/html; charset=utf-8", ".dot": "text/plain; charset=utf-8",
                 ".mmd": "text/plain; charset=utf-8"}
MAX_FORM_BYTES = 16384
LOCK_WAIT = 5.0                # seconds a change made in the browser waits for a running collect
IMPORT_PATH = "/import"
IMPORT_POSTS = (IMPORT_PATH, IMPORT_PATH + "/log")
TEMPLATE_PATH = "/import/template.csv"
JSON = "application/json; charset=utf-8"
DRAWIO_TYPE = "application/vnd.jgraph.mxfile"      # not a type a browser would display


@dataclass(frozen=True)
class Page:
    path: str
    label_key: str


NAV = (Page("/", "tab.devices"), Page("/ports", "tab.ports"), Page("/nodes", "tab.nodes"),
       Page("/links", "tab.links"), Page("/topology", "tab.topology"),
       Page("/unreachable", "web.tab.unreachable"), Page("/services", "web.tab.services"),
       Page("/workloads", "web.tab.workloads"),
       Page("/runs", "tab.runs"),
       Page("/files", "web.tab.files"), Page("/docs", "web.tab.docs"))
SNMP_PAGE = Page("/snmp", "web.snmp.tab")
FEATURES_PAGE = Page("/features", "feat.title")
ACCOUNTS_PAGE = Page("/accounts", "web.accounts.tab")
MISSION_PAGE = Page("/mission", "mission.tab")
APPLICATION_MAX = 64                       # an application label, as typed on the Services page
LOCKED_PAGES = ("/snmp", "/accounts", "/workloads", "/features")   # the password again first
FLASH_SECONDS = 300                        # a result not shown by then is dropped
WRITE_POSTS = ("/name", "/action", "/scan", "/service-label", "/dependencies", "/services-run",
               "/services-settings", "/integrations", "/mission",
               *IMPORT_POSTS)                                          # operator and up


class Site:
    """Everything a request needs; one instance is shared by the server threads."""

    def __init__(self, loaded: LoadedConfig, clock: Clock | None = None) -> None:
        self.loaded = loaded
        self.clock = clock or Clock()
        self.t = Translator(detect_language(loaded.cfg.general.language))
        self.names = [user.name for user in loaded.cfg.web.auth.users]
        self.roles = {user.name: user.role for user in loaded.cfg.web.auth.users}
        # Who this thread is answering: set at the start of every request, so that each page
        # shows only what its reader may do. Outside a request (tests, the CLI) nobody is set,
        # which means the declared rights of the site, as before roles existed.
        self.request = threading.local()
        self.fixed = load_accounts(loaded)          # password_file / password_env accounts
        self.store = Store(loaded.paths.state_dir / STORE_NAME)
        self.labels = store_for(loaded.paths)      # MAC -> name given by hand
        self.jobs = Runner(str(loaded.paths.config_file), loaded.cfg.general.run_timeout)
        self.writing = threading.Lock()
        self.portable = None                       # the open mission, in the portable edition
        # What a change on the Accounts page has to say, kept for the page it redirects to: a
        # reload (F5) then shows the page again instead of sending the change twice. In memory
        # only, one entry per session, a few minutes at most: a one-time password included.
        self.flashes: dict[str, tuple[float, str, str, tuple[str, str] | None]] = {}
        auth_cfg = loaded.cfg.web.auth
        self.sessions = Sessions(lifetime=auth_cfg.session_hours * 3600,
                                 max_lifetime=auth_cfg.session_max_hours * 3600,
                                 path=loaded.paths.state_dir / SESSIONS_NAME)
        self.logins = LoginLimiter()
        self.proxies = list(loaded.cfg.web.trusted_proxies)
        self.bootstrap()
        self.sessions.binding_of = self.binding_of

    def binding_of(self, name: str) -> str | None:
        """What a session must still match to count: the password of its account, as it is now.
        ``web passwd`` in a shell, a removed account: the next request closes the session."""
        account = self.account_of(name)
        return Sessions.bind(account.hash) if account else None

    def log_refusal(self, token: str | None, path: str) -> None:
        """Say why a visitor with a cookie is sent to the login page (no cookie is just a visit)."""
        why = self.sessions.refusal(token)
        if why != "none":
            log.info("session refused on %s: %s", path, why)

    def caller(self, peer: str, forwarded: str | None) -> str:
        """The reader's address: the peer, unless a trusted proxy stated another one.

        Behind the bundled TLS front every request comes from the same container. Without this,
        one address would be logged for everybody and five wrong passwords would lock out
        everybody; with it, a header from anyone else is still ignored.
        """
        if not (self.proxies and forwarded and self.trusts(peer)):
            return peer
        hops = [part.strip() for part in forwarded.split(",") if part.strip()]
        if not hops:
            return peer
        # The entry the connected proxy wrote itself is the nearest one. Further left is
        # believed only past a proxy of a chain declared by its exact address: a range such as
        # 172.16/12 also holds readers (many LANs use it), and a reader there must not be
        # skipped as if it were a proxy, letting the address it invented on the left through.
        index = len(hops) - 1
        while index > 0 and self.is_chained_proxy(hops[index]):
            index -= 1
        return hops[index]

    def is_chained_proxy(self, address: str) -> bool:
        """A proxy of a chain: declared in trusted_proxies as one host (/32 or /128)."""
        try:
            parsed = ip_address(address)
        except ValueError:
            return False
        return any(network.prefixlen == network.max_prefixlen and parsed in network
                   for network in self.proxies if parsed.version == network.version)

    def trusts(self, address: str) -> bool:
        try:
            parsed = ip_address(address)
        except ValueError:
            return False
        return any(parsed in network for network in self.proxies
                   if parsed.version == network.version)

    @property
    def guarded(self) -> bool:
        """True when accounts are configured: every page then needs a session."""
        return bool(self.names)

    def serving(self, user: str | None) -> None:
        """Remember who the current request is for (see ``self.request``)."""
        self.request.user = user
        self.request.set = True
        self.request.query = {}

    def role(self) -> str:
        """The role of the reader of this request; ``admin`` outside a request."""
        if not getattr(self.request, "set", False):
            return "admin"
        user = self.request.user
        return self.role_of(user) if user else ""

    def role_of(self, name: str) -> str:
        """The configuration decides for its accounts; the Accounts page for its own."""
        if name in self.roles:
            return self.roles[name]
        account = self.made().get(name)
        return account.role if account and account.role in WEB_ROLES else ""

    def made(self) -> dict[str, Account]:
        """The accounts made on the Accounts page: in the store with a role, not configured.

        They count only while the configuration declares at least one account: without any,
        the site has no login at all, and a forgotten file must not change that silently.
        """
        if not self.names:
            return {}
        return {name: account for name, account in self.store.read().items()
                if account.role and name not in self.roles}

    def may(self, needed: str) -> bool:
        """True when the reader's role reaches ``needed`` (viewer < operator < admin)."""
        role = self.role()
        return role in WEB_ROLES and WEB_ROLES.index(role) >= WEB_ROLES.index(needed)

    @property
    def writable(self) -> bool:
        """Names, buttons and the import change things: they exist only for a signed-in account
        whose role is operator or admin.

        With no account anyone who reaches the port could use them, so the site is read-only.
        """
        return self.guarded and self.may("operator")

    @property
    def manageable(self) -> bool:
        """The SNMP page exists only with an admin account: it asks for that password again."""
        return self.guarded and self.loaded.cfg.web.actions and self.may("admin")

    @property
    def administrable(self) -> bool:
        """The Accounts page: an admin of a site that has a login."""
        return self.guarded and self.may("admin")

    @property
    def scannable(self) -> bool:
        """A port scan is a deliberate choice: an admin, buttons on, and ``web.nmap``."""
        return self.manageable and self.loaded.cfg.web.nmap

    def bootstrap(self) -> None:
        """Give every declared account without a password a first one, and log it.

        Logged, not written into the configuration: whoever reads the log already administers
        the machine, and this way nothing has to be pasted anywhere. It is asked for at the
        first sign-in and replaced there; 'web passwd' sets another one at any time.
        """
        with self.writing:
            self.store.disown(set(self.names))
        known = self.store.read()
        for name in self.names:
            if name in self.fixed or name in known:
                continue
            password = initial_password()
            with self.writing:
                self.store.set(name, hash_password(password), must_change=True)
            # Printed on the console of this process only: a log file, a log shipper or a
            # rotated backup must never hold a password that is valid until it is first used.
            print(f"web user {name!r} has no password yet - sign in once with: {password} "
                  "(the interface then asks you to choose your own)", file=sys.stderr, flush=True)
            log.warning("web user %r has no password yet: the one-time password was printed on "
                        "the console of this process, not in the log", name)

    def account_of(self, name: str) -> Account | None:
        """The account as it stands now; the store is re-read so that 'web passwd' in a
        shell reaches the running interface without a restart."""
        if name not in self.names:
            return self.made().get(name)
        if name in self.fixed:
            return Account(name, self.fixed[name], must_change=False, from_file=True)
        return self.store.read().get(name)

    def older_hash(self) -> str:
        """The hash of an account made with other settings than today's, if there is one."""
        stored = [*self.fixed.values(), *(a.hash for a in self.store.read().values())]
        return next((h for h in stored if not same_cost(h)), "")

    def set_password(self, name: str, password: str) -> None:
        with self.writing:
            self.store.set(name, hash_password(password), must_change=False)

    # ----------------------------------------------------------------- login

    def login_page(self, message: str = "", target: str = "/", t=None, user: str = "") -> bytes:
        t = t or self.t
        error = f'<p class="error" role="alert">{esc(message)}</p>' if message else ""
        # After a refusal the name stays typed and the password field takes the focus.
        kept = f' value="{esc(user[:64])}"' if user else " autofocus"
        body = (f'<form class="login" method="post" action="/login">'
                f'<input type="hidden" name="next" value="{esc(target)}">'
                f'<label for="user">{esc(t("web.user"))}</label>'
                f'<input id="user" name="user" autocomplete="username" required{kept}>'
                f'<label for="password">{esc(t("web.password"))}</label>'
                f'<input id="password" name="password" type="password" '
                f'autocomplete="current-password" required{" autofocus" if user else ""}>'
                f'{error}<button type="submit">{esc(t("web.sign_in"))}</button></form>')
        return self.shell("", t("web.sign_in"), body, logged_in=False, t=t)

    def sign_in(self, form: dict, address: str, t=None
                ) -> tuple[int, str, bytes, str | None]:
        """``(status, content type, body, new session token)`` for POST /login."""
        t = t or self.t
        target = safe_target((form.get("next") or ["/"])[0])
        waiting = self.logins.begin(address)
        if waiting > 0:
            log.warning("login refused for %s: too many failures", address)
            return (HTTPStatus.TOO_MANY_REQUESTS, "text/html; charset=utf-8",
                    self.login_page(t("web.too_many", seconds=int(waiting) + 1), target, t,
                                    (form.get("user") or [""])[0]),
                    None)
        user = (form.get("user") or [""])[0]
        password = (form.get("password") or [""])[0]
        account = self.account_of(user)
        if not verify_password(password, account.hash if account else DUMMY_HASH) or (
                account is None):
            reason = "no such account" if account is None else "wrong password"
            # A hash of an earlier version is quicker to check: the time of the answer would tell
            # which accounts exist. While there is one, every failure costs one check of each kind.
            if account is not None and not same_cost(account.hash):
                verify_password(password, DUMMY_HASH)
            elif older := self.older_hash():
                verify_password(password, older)
            log.warning("failed login for %r from %s: %s", user[:40], address, reason)
            return (HTTPStatus.UNAUTHORIZED, "text/html; charset=utf-8",
                    self.login_page(t("web.bad_login"), target, t, user), None)
        self.logins.succeeded(address)
        log.info("%s signed in from %s", user, address)
        where = "/password" if account.must_change else target
        proved = account.hash
        if not (same_cost(proved) or account.must_change or account.from_file):
            stronger = hash_password(password)
            if self.store.replace(user, proved, stronger):
                proved = stronger
        # Bound to the hash that was just verified, not to whatever the store holds by now: a
        # password changed in between must not turn a sign-in made with the old one into a
        # session of the new one.
        return (HTTPStatus.SEE_OTHER, where, b"",
                self.sessions.open(user, Sessions.bind(proved)))

    # ----------------------------------------------------------------- password

    def password_page(self, user: str, message: str = "", t=None) -> bytes:
        """Where a reader chooses their own password; the only form that writes anything."""
        t = t or self.t
        account = self.account_of(user)
        if account is not None and account.from_file:
            body = f'<p class="empty">{esc(t("web.password.from_file"))}</p>'
            return self.shell("", t("web.password.title"), body, t=t)
        forced = t("web.password.forced") if account is not None and account.must_change else ""
        error = f'<p class="error">{esc(message)}</p>' if message else ""
        body = (f'<form class="login" method="post" action="/password">'
                f'<label for="current">{esc(t("web.password.current"))}</label>'
                f'<input id="current" name="current" type="password" '
                f'autocomplete="current-password" autofocus required>'
                f'<label for="new">{esc(t("web.password.new"))}</label>'
                f'<input id="new" name="new" type="password" '
                f'autocomplete="new-password" required>'
                f'<label for="again">{esc(t("web.password.again"))}</label>'
                f'<input id="again" name="again" type="password" '
                f'autocomplete="new-password" required>'
                f'<p class="note">{esc(t("web.password.rule", min=MIN_LENGTH))}</p>'
                f'{error}<button type="submit">{esc(t("web.password.save"))}</button></form>')
        return self.shell("", t("web.password.title"), body, forced, t=t)

    def change_password(self, user: str, form: dict, t=None, address: str = "",
                        token: str | None = None) -> tuple[int, str, bytes]:
        """``(status, content type or target, body)`` for POST /password.

        The current password is asked for again: a session left open on an unlocked screen
        must not be enough to take the account over.
        """
        t = t or self.t
        account = self.account_of(user)
        if account is None or account.from_file:
            return (HTTPStatus.OK, "text/html; charset=utf-8",
                    self.password_page(user, t=t))
        waiting = self.logins.begin(address) if address else 0.0
        if waiting > 0:
            return (HTTPStatus.TOO_MANY_REQUESTS, "text/html; charset=utf-8",
                    self.password_page(user, t("web.too_many", seconds=int(waiting) + 1), t))
        current = (form.get("current") or [""])[0]
        if not verify_password(current, account.hash):
            log.warning("%s gave the wrong current password from %s", user, address or "?")
            return (HTTPStatus.BAD_REQUEST, "text/html; charset=utf-8",
                    self.password_page(user, t("web.password.wrong"), t))
        new = (form.get("new") or [""])[0]
        again = (form.get("again") or [""])[0]
        if len(new) < MIN_LENGTH:
            return (HTTPStatus.BAD_REQUEST, "text/html; charset=utf-8",
                    self.password_page(user, t("web.password.rule", min=MIN_LENGTH), t))
        if new != again:
            return (HTTPStatus.BAD_REQUEST, "text/html; charset=utf-8",
                    self.password_page(user, t("web.password.mismatch"), t))
        chosen = hash_password(new)                 # slow on purpose: outside every lock
        with self.sessions.exclusive(), self.writing:   # no request sees the new password, old
            # sessions; and a reset made meanwhile, here or in another process, wins
            if self.account_of(user) is None or not self.store.replace(user, account.hash,
                                                                         chosen):
                log.warning("%s: password changed meanwhile, the new one is not saved", user)
                return (HTTPStatus.CONFLICT, "text/html; charset=utf-8",
                        self.password_page(user, t("web.password.wrong"), t))
            closed = self.sessions.close_user(user, keep=token)    # a stolen session ends here
            if token:
                self.sessions.rebind(token, self.binding_of(user) or "")
        if address:
            self.logins.succeeded(address)
        log.info("%s changed their password (%d other session(s) closed)", user, closed)
        return HTTPStatus.SEE_OTHER, "/", b""

    def must_change(self, user: str | None) -> bool:
        account = self.account_of(user) if user else None
        return bool(account and account.must_change)

    def translator(self, lang: str | None) -> Translator:
        """The language of this request: the reader's choice, else the configured one."""
        return Translator(lang) if lang in LANGUAGES else self.t

    def state(self) -> Repo:
        """A fresh read-only connection: every page sees the state as it is now."""
        return Repo(open_db(self.loaded.paths.state_file, readonly=True))

    # ----------------------------------------------------------------- rendering

    def shell(self, active: str, title: str, body: str, subtitle: str = "",
              logged_in: bool = True, t=None, refresh: int = 0, script: str = "") -> bytes:
        t = t or self.t
        pages_shown = (*NAV, *((SNMP_PAGE, FEATURES_PAGE) if self.manageable else ()),
                       *((ACCOUNTS_PAGE,) if self.administrable and not self.portable else ()),
                       *((MISSION_PAGE,) if self.portable and self.administrable else ()))
        nav = "".join(
            '<a href="{}" class="{}">{}</a>'.format(
                page.path, "on" if page.path == active else "", esc(t(page.label_key)))
            for page in pages_shown) if logged_in else ""
        tools = (f'<button type="button" id="theme" class="icon" '
                 f'title="{esc(t("web.theme"))}" aria-label="{esc(t("web.theme"))}"></button>'
                 + "".join(
                     '<a class="lang{}" href="?{}">{}</a>'.format(
                         " on" if code == t.lang else "",
                         esc(urlencode({**getattr(self.request, "query", {}), "lang": code})),
                         code.upper())
                     for code in LANGUAGES))
        if logged_in and self.guarded:
            who = getattr(self.request, "user", None)
            if who:                               # who is signed in, and what that allows
                tools += (f'<span class="who" title="{esc(t("web.role." + self.role()))}">'
                          f'{esc(who)} · {esc(t("web.role." + self.role()))}</span>')
            tools += (f'<a class="lang" href="/password">{esc(t("web.password"))}</a>'
                      f'<form class="out" method="post" action="/logout">'
                      f'<button type="submit">{esc(t("web.sign_out"))}</button></form>')
        nav += f'<span class="tools">{tools}</span>'
        return f"""<!doctype html>
<html lang="{t.lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ""}
<title>{esc(title)} — snowth_my_net</title>
<link rel="icon" href="/static/icon.svg">
<link rel="stylesheet" href="/static/style.css?v={ASSET_VERSION}">
</head>
<body>
<header>
  <a class="brand" href="/">snowth_my_net</a>
  <nav>{nav}</nav>
</header>
<main>
  <h1>{esc(title)}</h1>
  <p class="subtitle">{esc(subtitle)}</p>
  {body}
</main>
<footer>{esc(t("web.read_only"))} · {esc(t("web.times", zone=local_zone()))}
 · snowth_my_net {esc(__version__)}</footer>
<script src="/static/app.js?v={ASSET_VERSION}"></script>
{f'<script src="/static/{script}?v={ASSET_VERSION}"></script>' if script else ""}
</body>
</html>
""".encode()

    def table_page(self, active: str, title: str, table: pages.Table, subtitle: str,
                   link_first: str = "", t=None, link_column: int = 0, before: str = "",
                   refresh: int = 0, disagreeing_only: bool = False,
                   extra: str = "") -> bytes:
        t = t or self.t
        if not table.rows:
            pills = "".join(
                '<a class="view{}" href="{}">{}</a>'.format(" on" if on else "", href, esc(label))
                for label, href, on in table.views)
            bar = f'<div class="bar"><span class="views">{pills}</span></div>' if pills else ""
            return self.shell(active, title,
                              before + bar + f'<p class="empty">{esc(table.empty)}</p>',
                              subtitle, t=t, refresh=refresh)
        keys = table.keys or [None] * len(table.columns)
        classes = [f"{kind} col-{key}" if key else kind
                   for (_label, kind), key in zip(table.columns, keys, strict=True)]
        head = "".join(f'<th class="{css}"><button type="button">{esc(label)}'
                       '<span class="arrow"></span></button></th>'
                       for (label, _kind), css in zip(table.columns, classes, strict=True))
        # Each cell names its column, for a phone where some tables stack their cells (CSS).
        labels = [f' data-label="{esc(label)}"' for label, _kind in table.columns]
        body = []
        for row in table.rows:
            cells = []
            for index, (value, kind) in enumerate(zip(row, classes, strict=True)):
                hint = ""
                if isinstance(value, Cell | Editable):
                    main, note = value.text, getattr(value, "note", "")
                    hint = getattr(value, "title", "")
                else:
                    main, note = str(value), ""
                if isinstance(value, Editable) and self.writable:
                    cells.append(f'<td class="{kind} write"{labels[index]}>'
                                 f'{self.name_field(value, t)}</td>')
                    continue
                text = esc(main)
                if getattr(value, "href", "") and main:
                    text = f'<a href="{esc(value.href)}">{text}</a>'
                elif index == link_column and link_first and main:
                    text = f'<a href="{link_first}{quote(main, safe=":")}">{text}</a>'
                if note:
                    text += f' <span class="note">{esc(note)}</span>'
                more = getattr(value, "more", ())
                if more:
                    items = "".join(f"<li>{esc(one)}</li>" for one in more)
                    text += (f'<details class="more"><summary>+{len(more)}</summary>'
                             f"<ul>{items}</ul></details>")
                hover = f' title="{esc(hint)}"' if hint else ""
                tone = f" {value.tone}" if getattr(value, "tone", "") else ""
                cells.append(f'<td class="{kind}{tone}"{labels[index]}{hover}>{text}</td>')
            body.append("<tr>" + "".join(cells) + "</tr>")
        shown = len(table.rows)
        count = t("web.count", total=table.total)
        if shown < table.total:
            count = (t("web.shown", shown=shown, total=table.total) + " · "
                     + t("web.truncated", limit=shown))
        hints = "".join(f"<dt>{esc(label)}</dt><dd>{esc(text)}</dd>"
                        for label, text in table.help)
        panel = (f'<details class="hint"><summary>{esc(t("web.how"))}</summary>'
                 f"<dl>{hints}</dl></details>") if table.help else ""
        warning = ""
        if table.disagreeing:
            where = "/nodes" if disagreeing_only else "/nodes?disagree=1"
            label = t("web.disagree.all") if disagreeing_only else t("web.disagree.show")
            warning = (f'<p class="disagree">{esc(t("web.disagree", count=table.disagreeing))} '
                       f'<a href="{where}">{esc(label)}</a></p>')
        views = "".join(
            '<a class="view{}" href="{}">{}</a>'.format(" on" if active else "", href,
                                                        esc(label))
            for label, href, active in table.views)
        # The chooser and the drag handles are the browser's work; the page only names them,
        # and stays whole without a script (hidden until one fills it).
        columns = (f'<details class="cols" id="cols" hidden>'
                   f'<summary>{esc(t("web.columns"))}</summary>'
                   f'<div class="pick"><button type="button" class="reset">'
                   f'{esc(t("web.columns.reset"))}</button></div>'
                   f"</details>")
        controls = (f'<div class="bar"><input type="search" id="q" '
                    f'placeholder="{esc(t("web.search"))}" aria-label="{esc(t("web.search"))}">'
                    f'<span class="count" id="count">{esc(count)}</span>'
                    f'{columns}<span class="views">{views}</span>{extra}</div>'
                    + (f'<p class="note">{esc(table.note)}</p>' if table.note else ""))
        stacked = {"/unreachable": ' class="stack"',
                   "/workloads": ' class="dense"'}.get(active, "")
        none = (f'<p class="empty" id="none" hidden role="status">{esc(t("web.search.none"))}</p>')
        table_html = (f'{none}<div class="wrap"><table id="rows"{stacked}>'
                      f'<thead><tr>{head}</tr></thead>'
                      f'<tbody>{"".join(body)}</tbody></table></div>')
        return self.shell(active, title, before + warning + panel + controls + table_html,
                          subtitle, t=t, refresh=refresh)

    def actions_panel(self, t, message: str = "") -> str:
        """The buttons above the runs, and what the last one did."""
        if not self.loaded.cfg.web.actions or not self.writable:
            return ""
        now = self.clock.now()
        current = self.jobs.current
        busy = "" if current is None else " disabled"
        buttons = "".join(
            f'<button type="submit" name="what" value="{what}"{busy}>'
            f'{esc(t(f"web.do.{what}"))}</button>'
            for what in self.offered())
        state = ""
        if current is not None:
            said = t("web.do.running", what=t(f"web.do.{current.what}"),
                     seconds=current.seconds(now))
            state = f'<p class="state running">{esc(said)}</p>'
        elif self.jobs.last is not None:
            last = self.jobs.last
            said = t("web.do.last", what=t(f"web.do.{last.what}"),
                     status=t(f"web.do.{last.status}"), seconds=last.seconds(now),
                     detail=last.text(t) or "-")
            state = f'<p class="state {esc(last.status)}">{esc(said)}</p>'
        error = f'<p class="error">{esc(message)}</p>' if message else ""
        return (f'<form class="actions" method="post" action="/action">'
                f'<span class="what">{esc(t("web.do.title"))}</span>{buttons}'
                f'<span class="note">{esc(t("web.do.hint"))}</span>{state}{error}</form>')

    def first_steps(self, t) -> str:
        """What to do on a site that has collected nothing yet: three steps, each marked done
        when it is, with the button or the page that does the next one."""
        cfg = self.loaded.cfg
        polled = 0
        if self.loaded.paths.state_file.exists():
            with closing(self.state()) as repo:
                polled = len(repo.targets())
        has_credential = bool(cfg.credentials)
        has_address = bool(cfg.discovery.seeds or cfg.discovery.sweep or polled)
        where = (f' <a href="/snmp">{esc(t("web.start.snmp_page"))}</a>'
                 if self.manageable else "")
        collect = ""
        if self.writable and cfg.web.actions and has_credential and has_address:
            busy = " disabled" if self.jobs.current is not None else ""
            collect = (f'<form class="actions" method="post" action="/action">'
                       f'<button type="submit" name="what" value="collect"{busy}>'
                       f'{esc(t("web.do.collect"))}</button></form>')
        steps = [
            (has_credential, esc(t("web.start.credential"))),
            (has_address, esc(t("web.start.address")) + where),
            (False, esc(t("web.start.collect")) + collect),
        ]
        items = "".join(f'<li class="{"done" if done else ""}">{text}</li>'
                        for done, text in steps)
        return (f'<section class="next-steps"><h2>{esc(t("web.start.title"))}</h2>'
                f"<ol>{items}</ol></section>")

    def read_only_banner(self, t) -> str:
        """Without an account nothing can be changed here: say why, and how to change that."""
        if self.guarded:
            return ""
        return (f'<p class="banner">{esc(t("web.readonly.why"))} '
                f'<code>web: {{auth: {{users: [{{name: alice}}]}}}}</code> '
                f'{esc(t("web.readonly.then"))}</p>')

    def offered(self) -> list[str]:
        """The buttons this configuration can use: push needs a target, names a protocol.
        Push sends the inventory out of this machine: an admin's decision, not an operator's."""
        cfg = self.loaded.cfg
        return [what for what in ACTIONS
                if (what != "push" or (cfg.push.targets and self.may("admin")
                                         and "push" not in self.loaded.paused))
                and (what != "names" or cfg.names.probe)]

    def start_job(self, what: str, user: str, t=None) -> tuple[int, str, bytes]:
        """``(status, target, body)`` for POST /action: start it, then show the runs."""
        t = t or self.t
        if not self.writable or not self.loaded.cfg.web.actions or what not in self.offered():
            return HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"not found\n"
        extra = ("--force",) if what == "names" else ()      # a button that does nothing because
        if self.jobs.start(what, user, extra=extra) is None:     # answers are fresh is a mystery
            return (HTTPStatus.CONFLICT, "text/html; charset=utf-8",
                    self.runs_page(t, t("web.do.busy")))
        return HTTPStatus.SEE_OTHER, "/runs", b""

    def services_page(self, query: dict, t, message: str = "", tone: str = "ok") -> bytes:
        view_name = (query.get("view") or [""])[0]
        view_name = view_name if view_name in pages.SERVICE_VIEWS else ""
        category = (query.get("category") or [""])[0][:32]
        with closing(self.state()) as repo:
            table = pages.services(self.loaded, repo, self.clock.now(), t, view_name, category,
                                   self.loaded.cfg.web.node_limit,
                                   (query.get("host") or [""])[0][:45])
            subtitle = pages.summary(self.loaded, repo, self.clock.now(), t)
            panel = self.services_panel(repo, t, message, tone)
        running = self.jobs.current is not None and self.jobs.current.what == "services"
        return self.table_page("/services", t("web.tab.services"), table, subtitle, "", t, 0,
                               before=panel, refresh=10 if running else 0)

    def services_panel(self, repo: Repo, t, message: str = "", tone: str = "ok") -> str:
        """One line of state, one button, and the settings folded away: the page stays a table.

        Only an admin starts a scan or changes when it runs: it is the one thing this interface
        does that other people on the network can notice.
        """
        from datetime import datetime

        from snowth_my_net.services import run as services_run
        from snowth_my_net.services import settings as service_settings

        chosen = service_settings.effective(self.loaded)
        now = datetime.now().astimezone()
        parts = []
        if chosen.enabled:
            when = (t("svc.when.daily", at=chosen.at) if chosen.every == "daily" else
                    t("svc.when.weekly", day=t("svc.day." + chosen.weekday), at=chosen.at))
            upcoming = service_settings.next_run(chosen, now)
            parts.append(f'{t("svc.state.on")} {when} · '
                         f'{t("svc.intensity." + chosen.intensity)}')
            if upcoming is not None:
                parts.append(t("svc.state.next", when=upcoming.strftime("%Y-%m-%d %H:%M")))
        else:
            parts.append(t("svc.state.off"))
        last = repo.conn.execute("SELECT * FROM runs WHERE command = 'services' "
                                 "ORDER BY id DESC LIMIT 1").fetchone()
        if last is not None:
            stats = json.loads(last["stats"] or "{}")
            parts.append(t("svc.state.last", when=local_time(last["started_at"]),
                           status=t("web.do." + (last["status"] or "running_now"),
                                    default=last["status"] or ""),
                           up=stats.get("up", "?"), scanned=stats.get("scanned", "?"),
                           named=stats.get("services", "?")))
            # What was not looked at is said: few services must not read as "nothing there".
            parts += [t("svc.left." + key, n=stats[key]) for key in
                      ("unclaimed", "silent", "suspect", "outside", "remaining")
                      if stats.get(key)]
        current = self.jobs.current
        running = current is not None and current.what == "services"
        if running:
            parts.append(t("svc.state.running", seconds=current.seconds(self.clock.now())))
        state = f'<p class="svc-state">{esc(" · ".join(parts))}</p>'
        notice = (f'<p class="state notice {esc(tone)}" role="status">{esc(message)}</p>'
                  if message else "")
        if not self.manageable:                  # web.actions off: the page only reads
            return f'<section class="svc-panel">{state}{notice}</section>'
        disabled = " disabled" if current is not None else ""
        launch = (f'<form class="inline" method="post" action="/services-run">'
                  f'<button type="submit" class="primary"{disabled}>'
                  f'{esc(t("svc.run_now"))}</button></form>')
        view = build_view(self.loaded, repo, self.clock.now())
        known = sorted({*(n.current_ip.ip for n in view.nodes if n.current_ip),
                        *(split_host_port(d["mgmt_address"])[0] for d in repo.devices())})
        known_count = len(services_run.targets(service_settings.apply(
            self.loaded, dataclasses.replace(chosen, targets="known")), known))
        nets = self.loaded.cfg.services.ranges or [
            n for n in self.loaded.cfg.discovery.allowed if n]
        ranges_count = min(services_run.MAX_TARGETS,
                           sum(max(n.num_addresses - 2, 1) for n in nets))
        cards = []
        for name, preset in service_settings.INTENSITIES.items():
            guess = service_settings.estimate(
                dataclasses.replace(chosen, targets=preset.targets, profile=preset.profile,
                                    rate=preset.rate), known_count, ranges_count)
            checked = " checked" if chosen.intensity == name else ""
            said = (t("svc.guess", addresses=guess.addresses,
                      connections=f"{guess.connections:,}".replace(",", " "),
                      duration=duration(guess.minutes)) if guess.addresses else t("svc.guess_none"))
            cards.append(
                f'<label class="card"><input type="radio" name="intensity" value="{name}"'
                f'{checked}><span class="title">{esc(t("svc.intensity." + name))}</span>'
                f'<span class="what">{esc(t("svc.does." + name))}</span>'
                f'<span class="guess">{esc(said)}</span>'
                f'<span class="risk">{esc(t("svc.risk." + name))}</span></label>')
        if chosen.intensity == "custom":
            cards.append(f'<p class="note">{esc(t("svc.custom"))}</p>')
        every = "".join(f'<option value="{v}"{" selected" if chosen.every == v else ""}>'
                        f'{esc(t("svc.every." + v))}</option>' for v in service_settings.EVERY)
        days = "".join(f'<option value="{d}"{" selected" if chosen.weekday == d else ""}>'
                       f'{esc(t("svc.day." + d))}</option>' for d in service_settings.WEEKDAYS)
        times = "".join(f'<option{" selected" if chosen.at == f"{h:02d}:{m:02d}" else ""}>'
                        f"{h:02d}:{m:02d}</option>" for h in range(24) for m in (0, 30))
        reset = (f'<button type="submit" name="reset" value="1" class="link">'
                 f'{esc(t("svc.reset"))}</button>' if chosen.source == "interface" else "")
        settings_form = (
            f'<details class="svc-settings"><summary>{esc(t("svc.settings"))}</summary>'
            f'<form method="post" action="/services-settings">'
            f'<div class="when"><label for="svc-every">{esc(t("svc.when"))}</label>'
            f'<select id="svc-every" name="every">{every}</select>'
            f'<select name="weekday" aria-label="{esc(t("svc.weekday"))}" data-weekly>{days}'
            f'</select><label for="svc-at">{esc(t("svc.at"))}</label>'
            f'<select id="svc-at" name="at">{times}</select></div>'
            f'<fieldset class="cards"><legend>{esc(t("svc.intensity"))}</legend>'
            f'{"".join(cards)}</fieldset>'
            f'<div class="svc-warning"><p>{esc(t("svc.before"))}</p><ul>'
            + "".join(f"<li>{esc(t('svc.warn.' + k))}</li>" for k in ("ids", "fragile", "where"))
            + f'</ul></div><p><button type="submit" class="primary">{esc(t("svc.save"))}</button>'
            f" {reset}</p></form></details>")
        return (f'<section class="svc-panel"><div class="svc-head">{state}{launch}</div>'
                f"{notice}{settings_form}</section>")

    def workloads_page(self, query: dict, t, message: str = "", tone: str = "ok",
                       peeked=None, draft: dict | None = None, status: int = 0,
                       unlocked: bool = True) -> bytes:
        from snowth_my_net.web import workloads

        kind = (query.get("kind") or [""])[0]
        kind = kind if kind in workloads.KINDS else ""
        with closing(self.state()) as repo:
            table = workloads.table(self.loaded, repo, self.clock.now(), t, kind)
            subtitle = pages.summary(self.loaded, repo, self.clock.now(), t)
        busy = self.jobs.current is not None
        panel = workloads.panel(self.loaded, t, self.manageable, busy, message, tone, peeked,
                                draft, unlocked)
        running = busy and self.jobs.current.what == "integrations"
        return self.table_page("/workloads", t("web.tab.workloads"), table, subtitle, "", t, 0,
                               before=panel, refresh=5 if running else 0)

    def integrations_post(self, form: dict, user: str, t, token: str | None = None
                          ) -> tuple[int, str, bytes]:
        """POST /integrations: read now, switch on or off, remove, or add in two steps."""
        from snowth_my_net.integrations import store
        from snowth_my_net.integrations.client import IntegrationError, peek_certificate

        html_type = "text/html; charset=utf-8"
        if not self.manageable:
            return HTTPStatus.FORBIDDEN, "text/plain; charset=utf-8", b"admin only\n"
        # A token, a server to trust, a request sent from this host: the password again first,
        # as for the SNMP page (fifteen minutes).
        if not self.sessions.confirmed(token):
            return HTTPStatus.OK, html_type, self.confirm_page(t, target="/workloads")
        what = (form.get("do") or [""])[0]
        name = (form.get("name") or [""])[0].strip()
        value = lambda key: (form.get(key) or [""])[0].strip()   # noqa: E731
        if what == "read":
            if not store.NAME.fullmatch(name):
                return HTTPStatus.BAD_REQUEST, "text/plain; charset=utf-8", b"bad name\n"
            if self.jobs.start("integrations", user, extra=(name,)) is None:
                return (HTTPStatus.CONFLICT, html_type,
                        self.workloads_page({}, t, t("web.do.busy"), "failed"))
            return HTTPStatus.SEE_OTHER, "/workloads", b""
        if what in ("on", "off"):
            with self.writing:
                store.switch(self.loaded, name, what == "on")
            log.info("integration %r switched %s by %r", name, what, user or "?")
            return HTTPStatus.SEE_OTHER, "/workloads", b""
        if what == "remove":
            with self.writing:
                store.remove(self.loaded, name)
            log.info("integration %r removed by %r", name, user or "?")
            return HTTPStatus.SEE_OTHER, "/workloads", b""
        kind, url = value("kind"), value("url")
        draft = {"kind": kind, "url": url, "name": name, "host_address": value("host_address")}
        if kind not in store.KINDS or not url.startswith(("https://", "http://", "unix:///")) or (
                kind == "proxmox" and not url.startswith("https://")) or not url.isprintable():
            draft["error"] = t("wl.add.bad_url")
            return HTTPStatus.BAD_REQUEST, html_type, self.workloads_page(
                {}, t, draft=draft)
        if what == "peek":
            peeked = False                            # no certificate to show (http, unix)
            if url.startswith("https://"):
                try:
                    peeked = peek_certificate(url)
                except IntegrationError as exc:
                    draft["error"] = t("wl.add.unreachable", error=str(exc))
                    return HTTPStatus.BAD_REQUEST, html_type, self.workloads_page(
                        {}, t, draft=draft)
            return HTTPStatus.OK, html_type, self.workloads_page({}, t, peeked=peeked,
                                                                draft=draft)
        if what != "add":
            return HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"not found\n"
        values = {"name": name, "url": url}
        trust = value("trust")
        if url.startswith("https://"):
            if trust == "pin":
                values["fingerprint"] = value("fingerprint")
            elif trust == "none":
                values["insecure"] = True
            elif trust != "system":
                draft["error"] = t("wl.add.bad_trust")
                return HTTPStatus.BAD_REQUEST, html_type, self.workloads_page({}, t, draft=draft)
        if kind == "docker" and value("host_address"):
            values["host_address"] = value("host_address")
        try:
            with self.writing:
                added = store.add(self.loaded, kind, values,
                                  (form.get("token") or [""])[0].strip())
        except (ValueError, TypeError) as exc:
            draft["error"] = str(exc)
            return HTTPStatus.BAD_REQUEST, html_type, self.workloads_page({}, t, draft=draft)
        log.info("integration %r (%s, %s) added by %r%s", added.name, kind, _shown(url),
                 user or "?", " WITHOUT certificate check" if not added.verified else "")
        self.jobs.start("integrations", user, extra=(added.name,))   # read it at once
        return HTTPStatus.SEE_OTHER, "/workloads", b""

    def services_post(self, path: str, form: dict, user: str, t) -> tuple[int, str, bytes]:
        """POST /services-run and /services-settings: an admin's, never anyone else's."""
        from snowth_my_net.services import settings as service_settings

        html_type = "text/html; charset=utf-8"
        if not self.manageable:                  # an admin, and web.actions on
            return HTTPStatus.FORBIDDEN, "text/plain; charset=utf-8", b"admin only\n"
        if path == "/services-run":
            if self.jobs.start("services", user, extra=("--force",)) is None:
                return (HTTPStatus.CONFLICT, html_type,
                        self.services_page({}, t, t("web.do.busy"), "failed"))
            log.info("service scan started from the web interface by %s", user or "?")
            return HTTPStatus.SEE_OTHER, "/services", b""
        if (form.get("reset") or [""])[0]:
            service_settings.forget(self.loaded)
            log.info("service scan settings back to the configuration, by %s", user or "?")
            return HTTPStatus.SEE_OTHER, "/services", b""
        values = {key: (form.get(key) or [""])[0] for key in
                  ("every", "at", "weekday", "intensity")}
        try:
            with self.writing:
                chosen = service_settings.save(self.loaded, **values)
        except ValueError:
            return (HTTPStatus.BAD_REQUEST, html_type,
                    self.services_page({}, t, t("svc.bad_settings"), "failed"))
        log.info("service scan settings by %s: %s at %s (%s), %s", user or "?", chosen.every,
                 chosen.at, chosen.weekday, chosen.intensity)
        return HTTPStatus.SEE_OTHER, "/services", b""

    def runs_page(self, t=None, message: str = "") -> bytes:
        t = t or self.t
        with closing(self.state()) as repo:
            table = pages.runs(repo, t)
            subtitle = pages.summary(self.loaded, repo, self.clock.now(), t)
        # While something runs, the page comes back on its own: no button to press to see it end.
        refresh = 5 if self.jobs.current is not None else 0
        return self.table_page("/runs", t("tab.runs"), table, subtitle, "", t, 0,
                               before=self.actions_panel(t, message), refresh=refresh)

    # ----------------------------------------------------------------- port scans

    def scan_page(self, address_text: str, t=None, message: str = "",
                  status: int = HTTPStatus.OK) -> tuple[int, str, bytes]:
        t = t or self.t
        address = scanpage.parse_address(address_text)
        if address is None:                    # nothing typed yet is a question, not an error
            typed = address_text.strip()
            message = t("web.scan.bad", text=typed[:60]) if typed else ""
            return (HTTPStatus.BAD_REQUEST if typed else HTTPStatus.OK, "text/html; charset=utf-8",
                    self.shell("/", t("web.scan.title.none"),
                               scanpage.address_form(t, typed[:60], message), t=t))
        reason = scanpage.refusal(self.loaded.cfg, address) if address else ""
        if reason:
            message = t("web.scan.refused", reason=reason)
        job = self.jobs.current or self.jobs.last
        if job is None or job.what != "scan" or job.extra[:1] != (address,):
            job = None
        with closing(self.state()) as repo:
            stored = repo.scans(address).get(address)
        body = scanpage.body(t, address, stored, job, message, not reason,
                             self.clock.now(), self.jobs.current is not None)
        refresh = 5 if job is not None and job.running else 0
        return (status, "text/html; charset=utf-8",
                self.shell("/", t("web.scan.title", address=address), body, t=t,
                           refresh=refresh))

    def start_scan(self, form: dict, user: str, t=None) -> tuple[int, str, bytes]:
        """POST /scan: start the scan of one address, then show the page that follows it."""
        t = t or self.t
        if not self.scannable:
            return HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"not found\n"
        text = (form.get("address") or [""])[0]
        profile = (form.get("profile") or [""])[0]
        address = scanpage.parse_address(text)
        if address is None or profile not in scanpage.PROFILES:
            return self.scan_page(text, t, "", HTTPStatus.BAD_REQUEST)
        if scanpage.refusal(self.loaded.cfg, address):
            return self.scan_page(address, t)
        if self.jobs.start("scan", user, extra=(address, "--profile", profile)) is None:
            return self.scan_page(address, t, t("web.do.busy"), HTTPStatus.CONFLICT)
        return HTTPStatus.SEE_OTHER, "/scan?address=" + quote(address, safe=":"), b""

    # ----------------------------------------------------------------- bulk names

    def import_page(self, t=None, message: str = "", status: int = HTTPStatus.OK
                    ) -> tuple[int, str, bytes]:
        t = t or self.t
        body = nodeimport.choose(t, TEMPLATE_PATH, len(self.known_nodes()), message,
                                 MAX_IMPORT_BYTES)
        return status, "text/html; charset=utf-8", self.shell(
            "/nodes", t("web.import.title"), self.crumb(t) + body, t=t)

    @staticmethod
    def crumb(t) -> str:
        return f'<p><a class="back" href="/nodes">← {esc(t("web.back"))}</a></p>'

    def known_nodes(self) -> list[tuple[str, str, str, str]]:
        """``(mac, name given, address, vendor)`` of the nodes the network has shown; none when
        there is no state to ask."""
        try:
            with closing(self.state()) as repo:
                view = build_view(self.loaded, repo, self.clock.now())
                return [(n.mac, view.given_name(n.mac),
                         n.current_ip.ip if n.current_ip else "", view.vendor(n))
                        for n in view.nodes]
        except StateError:
            return []

    def import_template(self) -> bytes:
        return names_template(self.known_nodes()).encode("utf-8")

    def import_check(self, content_type: str, data: bytes, t=None) -> tuple[int, str, bytes]:
        """POST /import with a file: what it would do, written nowhere."""
        t = t or self.t
        text = nodeimport.upload_text(content_type, data)
        if text is None:
            return self.import_page(t, t("web.import.nofile"), HTTPStatus.BAD_REQUEST)
        try:
            lines, _todo = plan_import(self.labels.read(), text,
                                       {n[0] for n in self.known_nodes()})
        except NameError_ as exc:
            return self.import_page(t, str(exc), HTTPStatus.BAD_REQUEST)
        return (HTTPStatus.OK, "text/html; charset=utf-8",
                self.shell("/nodes", t("web.import.title"),
                           self.crumb(t) + nodeimport.check(t, lines, text), t=t))

    def import_apply(self, form: dict, t=None) -> tuple[int, str, bytes]:
        """POST /import with the checked text: write it, and show what happened."""
        t = t or self.t
        text = (form.get("csv") or [""])[0]
        if not text.strip() or len(text.encode("utf-8")) > MAX_IMPORT_BYTES:
            return self.import_page(t, t("web.import.nofile"), HTTPStatus.BAD_REQUEST)
        known = {n[0] for n in self.known_nodes()}
        try:
            with self.writing:
                lines = import_names(self.labels, text, known)
        except NameError_ as exc:
            return self.import_page(t, str(exc), HTTPStatus.BAD_REQUEST)
        log.info("bulk names: %d line(s), %d error(s)", len(lines),
                 sum(1 for x in lines if x.result == "error"))
        return (HTTPStatus.OK, "text/html; charset=utf-8",
                self.shell("/nodes", t("web.import.title"),
                           self.crumb(t) + nodeimport.done(t, lines, import_log(lines)), t=t))

    # ----------------------------------------------------------------- SNMP connections

    def confirm_page(self, t, message: str = "", target: str = "/snmp") -> bytes:
        """The password again, before anything that changes what the tool talks to or who
        may sign in."""
        target = target if target in LOCKED_PAGES else "/snmp"
        title = {"/snmp": t("web.snmp.title"), "/accounts": t("web.accounts.title"),
                 "/workloads": t("web.tab.workloads"), "/features": t("feat.title")}[target]
        error = f'<p class="error">{esc(message)}</p>' if message else ""
        body = (f'<form class="login" method="post" action="/confirm">'
                f'<input type="hidden" name="next" value="{esc(target)}">'
                f'<p class="note">{esc(t("web.snmp.locked"))}</p>'
                f'<label for="password">{esc(t("web.password"))}</label>'
                f'<input id="password" name="password" type="password" '
                f'autocomplete="current-password" autofocus required>'
                f'{error}<button type="submit">{esc(t("web.snmp.open"))}</button></form>')
        return self.shell(target, title, body, t=t)

    def snmp_page(self, t=None, message: str = "", tone: str = "") -> bytes:
        t = t or self.t
        credential_store.apply(self.loaded)          # another process may have changed them
        names = snmp.credential_names(self.loaded)
        with closing(self.state()) as repo:
            rows = snmp.connections(self.loaded, repo)
        rows.sort(key=lambda row: address_order(row.host))   # 192.168.3.x before .254.x
        body = [f'<p class="intro">{esc(t("web.snmp.intro"))}</p>']
        if message:
            body.append(f'<p class="state notice {esc(tone or "ok")}" role="status">'
                        f'{esc(message)}</p>')
        body.append(
            f'<form class="actions" method="post" action="/snmp">'
            f'<input type="hidden" name="do" value="add">'
            f'<label class="what" for="snmp-address">{esc(t("web.snmp.add"))}</label>'
            f'<input id="snmp-address" name="address" placeholder="192.0.2.42, 192.0.2.0/28" '
            f'required aria-describedby="snmp-add-help">'
            f'<label class="check"><input type="checkbox" name="collect" value="1" checked>'
            f' {esc(t("web.snmp.collect_now"))}</label>'
            f'<button type="submit">{esc(t("web.snmp.add"))}</button>'
            f'<span class="note" id="snmp-add-help">{esc(t("web.snmp.add_help"))}</span>'
            f'<span class="note">{esc(t("web.snmp.credentials_from", count=len(names)))}</span>'
            f"</form>")
        head = "".join(f"<th>{esc(t(key)) if key else ''}</th>" for key in
                       ("col.address", "col.name", "col.origin", "col.credential",
                        "col.status", "col.failures", ""))
        lines = []
        for row in rows:
            chosen = "".join(
                f'<option value="{esc(name)}"{" selected" if name == row.credential else ""}>'
                f"{esc(name)}</option>" for name in names)
            tone_class = {"ok": "", "failed": " bad", "never": " bad"}[row.status]
            detail = (f' <span class="note" title="{esc(row.error)}">'
                      f'{esc(say(row.error, t))}</span>' if row.error else "")
            lines.append(
                f"<tr><td>{esc(row.host)}</td><td>{esc(row.device_name)}</td>"
                f"<td>{esc(t('origin.' + row.origin, default=row.origin))}</td>"
                f'<td><form class="inline" method="post" action="/snmp">'
                f'<input type="hidden" name="do" value="credential">'
                f'<input type="hidden" name="address" value="{esc(row.host)}">'
                f'<select name="credential">'
                f'<option value="">{esc(t("web.snmp.any"))}</option>{chosen}</select>'
                f'<button type="submit">{esc(t("web.snmp.save"))}</button></form></td>'
                f'<td class="text{tone_class}">{esc(t("st." + row.status))}{detail}</td>'
                f"<td>{row.failures}</td>"
                f'<td class="doing">'
                f'<form class="inline" method="post" action="/snmp">'
                f'<input type="hidden" name="do" value="test">'
                f'<input type="hidden" name="address" value="{esc(row.host)}">'
                f'<button type="submit">{esc(t("web.snmp.test"))}</button></form>'
                f'<form class="inline" method="post" action="/snmp" '
                f'data-confirm="{esc(t("web.snmp.remove_confirm", address=row.host))}">'
                f'<input type="hidden" name="do" value="remove">'
                f'<input type="hidden" name="address" value="{esc(row.host)}">'
                f'<button type="submit">{esc(t("web.snmp.remove"))}</button></form></td></tr>')
        body.append(f'<div class="wrap short"><table class="plain"><thead><tr>{head}</tr></thead>'
                    f'<tbody>{"".join(lines)}</tbody></table></div>')
        body.append(snmp.credentials_section(self.loaded, t))
        body.append(
            f'<details class="danger"><summary>{esc(t("web.snmp.forget"))}</summary>'
            f'<p class="note">{esc(t("web.snmp.forget_why"))}</p>'
            f'<form method="post" action="/snmp" '
            f'data-confirm="{esc(t("web.snmp.forget_confirm"))}">'
            f'<input type="hidden" name="do" value="forget">'
            f'<button type="submit">{esc(t("web.snmp.forget_do"))}</button></form></details>')
        body.append(self.audit_section(t))
        # A test or a collect started from here shows its result without a manual reload.
        refresh = 5 if self.jobs.current is not None else 0
        return self.shell("/snmp", t("web.snmp.title"), "".join(body), t=t, refresh=refresh)

    def audit_section(self, t) -> str:
        """The devices that answered to a well-known community at the last audit."""
        words = ", ".join(self.loaded.cfg.general.weak_communities)
        last = audit.load(self.loaded.paths.audit_file)
        running = self.jobs.current is not None and self.jobs.current.what == "audit"
        parts = [f'<h2>{esc(t("web.snmp.audit"))}</h2>',
                 f'<p class="note">{esc(t("web.snmp.audit_why", words=words))}</p>',
                 f'<form class="actions" method="post" action="/snmp">'
                 f'<input type="hidden" name="do" value="audit">'
                 f'<button type="submit"{" disabled" if running else ""}>'
                 f'{esc(t("web.snmp.audit_do"))}</button></form>']
        if running:
            parts.append(f'<p class="state">{esc(t("web.snmp.auditing"))}</p>')
        if last is None:
            parts.append(f'<p class="note">{esc(t("web.snmp.audit_none"))}</p>')
            return "".join(parts)
        exposed = last["exposed"]
        said = t("web.snmp.audit_last", when=local_time(last.get("at")),
                 exposed=len(exposed), checked=last.get("checked", 0),
                 words=", ".join(last.get("communities") or []))
        parts.append(f'<p class="state {"bad" if exposed else "ok"}">{esc(said)}</p>')
        if not exposed:
            parts.append(f'<p class="note">{esc(t("web.snmp.audit_clean"))}</p>')
            return "".join(parts)
        head = "".join(f"<th>{esc(t(k))}</th>" for k in
                       ("col.address", "col.name", "web.snmp.audit_answers"))
        lines = "".join(
            f"<tr><td>{esc(str(e.get('address', '')))}</td><td>{esc(str(e.get('name', '')))}</td>"
            f'<td class="text bad">{esc(", ".join(map(str, e.get("answers") or [])))}</td></tr>'
            for e in exposed)
        parts.append(f'<div class="wrap short"><table class="plain"><thead><tr>{head}</tr>'
                     f"</thead><tbody>{lines}</tbody></table></div>")
        return "".join(parts)

    def confirm(self, user: str, password: str, token: str | None, address: str, t=None,
                target: str = "/snmp") -> tuple[int, str, bytes]:
        """POST /confirm: the password again, counted by the same limiter as a login."""
        t = t or self.t
        target = target if target in LOCKED_PAGES else "/snmp"
        waiting = self.logins.begin(address)
        if waiting > 0:
            return (HTTPStatus.TOO_MANY_REQUESTS, "text/html; charset=utf-8",
                    self.confirm_page(t, t("web.too_many", seconds=int(waiting) + 1), target))
        account = self.account_of(user)
        if account is None or not verify_password(password, account.hash):
            log.warning("failed confirmation for %r from %s", user[:40], address)
            return (HTTPStatus.UNAUTHORIZED, "text/html; charset=utf-8",
                    self.confirm_page(t, t("web.bad_login"), target))
        self.logins.succeeded(address)
        self.sessions.confirm(token)
        log.info("%s opened %s from %s", user, target, address)
        return HTTPStatus.SEE_OTHER, target, b""

    # ----------------------------------------------------------------- accounts

    def accounts_page(self, t, me: str, message: str = "", tone: str = "ok",
                      secret: tuple[str, str] | None = None) -> bytes:
        """Who may sign in, with which role; an admin adds, resets and removes here."""
        made = self.made()
        stored = self.store.read()
        body = [f'<p class="intro">{esc(t("web.accounts.intro"))}</p>']
        if message:
            body.append(f'<p class="state notice {esc(tone)}" role="status">{esc(message)}</p>')
        if secret:
            name, password = secret
            body.append(
                f'<div class="secret" role="status"><p>{esc(t("web.accounts.secret", name=name))}'
                f'</p><code class="once">{esc(password)}</code>'
                f'<p class="note">{esc(t("web.accounts.secret_note"))}</p></div>')
        options = "".join(f'<option value="{r}"{" selected" if r == "viewer" else ""}>'
                          f'{esc(t("web.role." + r))}</option>' for r in WEB_ROLES)
        body.append(
            f'<form class="actions" method="post" action="/accounts">'
            f'<input type="hidden" name="do" value="add">'
            f'<label class="what" for="account-name">{esc(t("web.accounts.add"))}</label>'
            f'<input id="account-name" name="name" required maxlength="64" autocomplete="off" '
            f'placeholder="{esc(t("web.accounts.name_hint"))}" '
            f'aria-describedby="account-help">'
            f'<label class="check" for="account-role">{esc(t("web.accounts.role"))}</label>'
            f'<select id="account-role" name="role">{options}</select>'
            f'<button type="submit">{esc(t("web.accounts.create"))}</button>'
            f'<span class="note" id="account-help">{esc(t("web.accounts.add_help"))}</span>'
            f'</form>')
        head = "".join(f"<th>{esc(t(key)) if key else ''}</th>" for key in
                       ("web.user", "web.accounts.role", "web.accounts.where",
                        "web.accounts.state", ""))
        lines = []
        for name in [*self.names, *sorted(made)]:
            account = self.account_of(name)
            role = self.role_of(name)
            from_page = name in made
            if account is None:
                state = t("web.accounts.no_password")
            elif account.must_change:
                state = t("web.accounts.pending")
            else:
                state = t("web.accounts.ready")
            if from_page and name != me:
                chosen = "".join(f'<option value="{r}"{" selected" if r == role else ""}>'
                                 f'{esc(t("web.role." + r))}</option>' for r in WEB_ROLES)
                role_cell = (f'<form class="inline" method="post" action="/accounts">'
                             f'<input type="hidden" name="do" value="role">'
                             f'<input type="hidden" name="name" value="{esc(name)}">'
                             f'<select name="role" aria-label="{esc(t("web.accounts.role"))}">'
                             f'{chosen}</select><button type="submit">'
                             f'{esc(t("web.snmp.save"))}</button></form>')
            else:
                role_cell = esc(t("web.role." + role)) if role else "-"
            doing = []
            resettable = (name != me and (account is None or not account.from_file)
                          and (from_page or name in stored or account is None))
            if resettable:
                doing.append(
                    f'<form class="inline" method="post" action="/accounts" '
                    f'data-confirm="{esc(t("web.accounts.reset_confirm", name=name))}">'
                    f'<input type="hidden" name="do" value="reset">'
                    f'<input type="hidden" name="name" value="{esc(name)}">'
                    f'<button type="submit">{esc(t("web.accounts.reset"))}</button></form>')
            if from_page and name != me:
                doing.append(
                    f'<form class="inline" method="post" action="/accounts" '
                    f'data-confirm="{esc(t("web.accounts.remove_confirm", name=name))}">'
                    f'<input type="hidden" name="do" value="remove">'
                    f'<input type="hidden" name="name" value="{esc(name)}">'
                    f'<button type="submit">{esc(t("web.accounts.remove"))}</button></form>')
            if name == me:
                doing.append(f'<a href="/password">{esc(t("web.password.title"))}</a>')
            where = t("web.accounts.from_page") if from_page else (
                t("web.accounts.from_file") if account is not None and account.from_file
                else t("web.accounts.from_config"))
            you = f' <span class="note">{esc(t("web.accounts.you"))}</span>' if name == me else ""
            lines.append(f"<tr><td>{esc(name)}{you}"
                         f"</td><td>{role_cell}</td><td>{esc(where)}</td><td>{esc(state)}</td>"
                         f'<td class="doing">{"".join(doing)}</td></tr>')
        body.append(f'<div class="wrap short"><table class="plain"><thead><tr>{head}</tr>'
                    f'</thead><tbody>{"".join(lines)}</tbody></table></div>')
        body.append(f'<p class="note">{esc(t("web.accounts.config_note"))}</p>')
        return self.shell("/accounts", t("web.accounts.title"), "".join(body), t=t)

    def manage_accounts(self, form: dict, me: str, t=None, token: str | None = None
                        ) -> tuple[int, str, bytes]:
        """``(status, content type, body)`` for POST /accounts. A new or reset password is
        shown once, in this answer: never in a URL, a log or a file."""
        t = t or self.t
        html_type = "text/html; charset=utf-8"
        what = (form.get("do") or [""])[0]
        name = (form.get("name") or [""])[0].strip()
        role = (form.get("role") or [""])[0]

        def answer(key: str, status=HTTPStatus.BAD_REQUEST, tone="failed", secret=None, **kw):
            message = t(key, name=name, **kw)
            if status == HTTPStatus.OK and token:       # done: the page is reached by a GET
                now = time.monotonic()
                for key in [k for k, v in self.flashes.items() if now - v[0] > FLASH_SECONDS]:
                    del self.flashes[key]               # never read: their page was not opened
                self.flashes[Sessions.bind(token)] = (now, message, tone, secret)
                return HTTPStatus.SEE_OTHER, "/accounts", b""
            return status, html_type, self.accounts_page(t, me, message, tone, secret)

        if what not in ("add", "role", "reset", "remove"):
            return HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"not found\n"
        if what in ("add", "role") and role not in WEB_ROLES:
            return answer("web.accounts.bad_role")
        with self.sessions.exclusive(), self.writing, self.store.locked():
            # What allowed this request, checked again now that nothing can change it: the
            # session still open and unlocked (not closed by a reset, a removal, a sign-out),
            # and its account still an admin (not demoted while the request waited).
            if token is not None and (self.sessions.user_of(token) != me
                                      or not self.sessions.confirmed(token)):
                return HTTPStatus.FORBIDDEN, "text/plain; charset=utf-8", b"forbidden\n"
            if self.role_of(me) != "admin":
                return HTTPStatus.FORBIDDEN, "text/plain; charset=utf-8", b"forbidden\n"
            made = self.made()
            if what == "add":
                if not valid_name(name):
                    return answer("web.accounts.bad_name")
                if name in self.names or name in made:
                    return answer("web.accounts.exists")
                password = initial_password()
                self.store.set(name, hash_password(password), must_change=True, role=role)
                log.info("%s created the web account %r with the role %s", me, name, role)
                return answer("web.accounts.added", HTTPStatus.OK, "ok", (name, password),
                              role=t("web.role." + role))
            if name == me:
                return answer("web.accounts.not_yourself")
            known = name in self.names or name in made
            if not known:
                return answer("web.accounts.unknown", HTTPStatus.NOT_FOUND)
            if what == "reset":
                account = self.account_of(name)
                if account is not None and account.from_file:
                    return answer("web.accounts.from_file_note")
                password = initial_password()
                self.store.set(name, hash_password(password), must_change=True)
                closed = self.sessions.close_user(name)
                log.info("%s reset the password of %r (%d session(s) closed)", me, name, closed)
                return answer("web.accounts.reset_done", HTTPStatus.OK, "ok", (name, password))
            if name not in made:              # role and removal of a configured account
                return answer("web.accounts.configured")
            if what == "role":
                self.store.set_role(name, role)
                log.info("%s gave %r the role %s", me, name, role)
                return answer("web.accounts.role_saved", HTTPStatus.OK, "ok",
                              role=t("web.role." + role))
            self.store.forget(name)
            closed = self.sessions.close_user(name)
            log.info("%s removed the web account %r (%d session(s) closed)", me, name, closed)
            return answer("web.accounts.removed", HTTPStatus.OK, "ok")

    def manage_snmp(self, form: dict, user: str, t=None) -> tuple[int, str, bytes]:
        """``(status, target or content type, body)`` for POST /snmp."""
        t = t or self.t
        what = (form.get("do") or [""])[0]
        address = (form.get("address") or [""])[0]
        if what not in snmp.ACTIONS:
            return HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"not found\n"
        if what == "add":
            return self.add_targets(address, bool(form.get("collect")), user, t)
        if what in ("cred-save", "cred-remove"):
            return self.change_credential(what, form, user, t)
        if what in ("test", "credential", "remove"):
            try:
                snmp.expand_addresses(address, t)        # an IP, refused in the reader's words
            except ManualError as exc:
                return self._snmp_answer(t, str(exc), "failed")
        try:
            if what in ("test", "credential"):
                # A web account may aim the collector only where discovery may go: a stored
                # credential is never sent to an address the operator did not allow.
                wanted = normalize_address(address)
                reason = scanpage.refusal(self.loaded.cfg, wanted)
                if reason:
                    return self._snmp_answer(t, t("web.snmp.refused", address=wanted,
                                                  reason=say(reason, t)), "failed")
            if what == "audit":
                if self.jobs.start("audit", user) is None:
                    return self._snmp_answer(t, t("web.do.busy"), "failed")
                return self._snmp_answer(t, t("web.snmp.auditing"))
            if what == "test":
                host = normalize_address(address)
                if self.jobs.start("collect", user, extra=("--device", host)) is None:
                    return self._snmp_answer(t, t("web.do.busy"), "failed")
                return self._snmp_answer(t, t("web.snmp.testing", address=host))
            # The state lock is the commands' own: a collect in progress is not written over.
            with self._state_lock(what), closing(self.state_rw()) as repo:
                now = self.clock.now()
                if what == "remove":
                    host = snmp.remove_target(repo, address)
                    said = t("web.snmp.removed", address=host)
                elif what == "forget":
                    counts = repo.forget_nodes()
                    log.warning("the MAC and ARP memory was emptied from the web interface "
                                "by %s: %s + %s rows", user or "an anonymous reader",
                                counts["fdb"], counts["arp"])
                    said = t("web.snmp.forgotten", fdb=counts["fdb"], arp=counts["arp"])
                else:
                    name = (form.get("credential") or [""])[0]
                    chosen = snmp.set_credential(self.loaded, repo, address, name, now)
                    said = f"{normalize_address(address)}: {chosen or t('web.snmp.any')}"
        except ManualError as exc:
            return self._snmp_answer(t, str(exc), "failed")
        except LockBusy:
            return self._snmp_answer(t, t("web.do.busy"), "failed")
        log.info("snmp: %s %s by %s", what, address, user or "an anonymous reader")
        return self._snmp_answer(t, said)

    def change_credential(self, what: str, form: dict, user: str, t) -> tuple[int, str, bytes]:
        """POST /snmp do=cred-save or cred-remove: a credential made, changed or forgotten."""
        def value(key: str) -> str:
            return (form.get(key) or [""])[0]

        name = value("name").strip()
        try:
            with self.writing:
                if what == "cred-remove":
                    if credential_store.origin(self.loaded, name) == "interface":
                        with closing(self.state()) as repo:
                            tied = snmp.users_of(self.loaded, repo, name)
                        if tied:
                            raise credential_store.CredentialError("used", name=name, count=tied)
                    if not credential_store.remove(self.loaded, name):
                        raise credential_store.CredentialError("unknown", name=name[:32])
                    log.info("SNMP credential %r removed by %r", name, user or "?")
                    return self._snmp_answer(t, t("cred.removed", name=name))
                cred = credential_store.save(
                    self.loaded, bool(form.get("new")), name, value("version"), value("scope"),
                    {f: value(f) for f in ("community", "auth_key", "priv_key")},
                    value("username").strip(), value("auth_protocol"), value("priv_protocol"))
        except credential_store.CredentialError as exc:
            values = dict(exc.values)
            if "field" in values:
                values["field"] = t(f"setup.cred.{values['field']}")
            return self._snmp_answer(t, t(f"cred.err.{exc.key}", **values), "failed")
        log.info("SNMP credential %r (v%s) set by %r", cred.name, cred.version, user or "?")
        said = t("cred.saved", name=cred.name)
        if form.get("collect"):
            said += " " + (t("web.snmp.collecting") if self.jobs.start("collect", user)
                           else t("web.do.busy"))
        return self._snmp_answer(t, said)

    def add_targets(self, text: str, collect: bool, user: str, t) -> tuple[int, str, bytes]:
        """POST /snmp do=add: one address, several, or a small network; then, if asked, a
        collect of just those, so that an audit sees them without waiting for the schedule."""
        try:
            hosts = snmp.expand_addresses(text, t)
        except ManualError as exc:
            return self._snmp_answer(t, str(exc), "failed")
        refused = {}
        for host in hosts:
            reason = scanpage.refusal(self.loaded.cfg, host)
            if reason:
                refused[host] = say(reason, t)
        allowed = [host for host in hosts if host not in refused]
        if not allowed:
            host, reason = next(iter(refused.items()))
            return self._snmp_answer(t, t("web.snmp.refused", address=host, reason=reason),
                                     "failed")
        try:
            with self._state_lock("add"), closing(self.state_rw()) as repo:
                now = self.clock.now()
                for host in allowed:
                    snmp.add_target(repo, host, now)
        except LockBusy:
            return self._snmp_answer(t, t("web.do.busy"), "failed")
        log.info("snmp: add %s by %s", " ".join(allowed) if len(allowed) < 6
                 else f"{len(allowed)} addresses ({allowed[0]}…)", user or "an anonymous reader")
        said = (t("web.snmp.added", address=allowed[0]) if len(allowed) == 1
                else t("web.snmp.added_many", count=len(allowed)))
        if refused:
            said += " " + t("web.snmp.some_refused", count=len(refused),
                            first=next(iter(refused)), reason=next(iter(refused.values())))
        if collect:
            extra = tuple(word for host in allowed for word in ("--device", host))
            if self.jobs.start("collect", user, extra=extra) is None:
                said += " " + t("web.do.busy")
            else:
                said += " " + t("web.snmp.collecting")
        return self._snmp_answer(t, said, "warn" if refused else "ok")

    def _snmp_answer(self, t, message: str, tone: str = "ok") -> tuple[int, str, bytes]:
        status = HTTPStatus.OK if tone == "ok" else HTTPStatus.BAD_REQUEST
        return status, "text/html; charset=utf-8", self.snmp_page(t, message, tone)

    @contextmanager
    def _state_lock(self, what: str):
        lock = StateLock(self.loaded.paths.lock_file, f"web {what}")
        lock.acquire(LOCK_WAIT)
        try:
            yield
        finally:
            lock.release()

    def state_rw(self) -> Repo:
        """A writing connection, for the few things this page changes (never the inventory)."""
        return Repo(open_db(self.loaded.paths.state_file))

    def node_page(self, mac: str, t=None, message: str = "") -> bytes:
        t = t or self.t
        addresses: list[str] = []
        with closing(self.state()) as repo:
            lines = pages.explain_lines(self.loaded, repo, self.clock.now(), mac, t, addresses)
            found = [r for address in addresses[:1] for r in repo.services(address)]
        stale = self.clock.now() - self.loaded.cfg.services.stale_after
        services = ""
        gone = t("svc.gone")
        if found:
            items = "".join(
                f'<li><code>{r["port"]}/{esc(r["proto"])}</code> {esc(r["name"])}'
                f' <span class="note">{esc(t("svc.cat." + r["category"], default=r["category"]))}'
                f' · {esc(t("svc.conf." + r["confidence"], default=r["confidence"]))}'
                f'{" · " + esc(r["application"]) if r["application"] else ""}'
                f'{" · " + esc(gone) if r["last_seen"] < stale else ""}'
                f"</span></li>" for r in found)
            services = (f'<h2>{esc(t("web.tab.services"))}</h2><ul class="services">{items}</ul>')
        scan = ""
        if self.scannable and addresses and not scanpage.refusal(self.loaded.cfg, addresses[0]):
            scan = (f'<p><a href="/scan?address={quote(addresses[0], safe=":")}">'
                    f'{esc(t("web.scan.title", address=addresses[0]))}</a></p>')
        rendered = "\n".join(
            f'<span class="{kind}">{esc(text)}</span>' if text else "" for text, kind in lines)
        body = (f'<p><a class="back" href="/nodes">← {esc(t("web.back"))}</a></p>'
                f'{self.name_form(mac, t, message)}{scan}{services}'
                f'<pre class="explain">{rendered}</pre>')
        return self.shell("/nodes", t("web.node_title", mac=mac), body, t=t)

    def name_field(self, cell: Editable, t) -> str:
        """The same form as on the MAC's own page, in the cell: a name is one keystroke away.

        A real form, so that it works with no script at all; app.js sends it without reloading.
        """
        label = esc(t(f"web.{cell.field}.title"))
        action = "/service-label" if cell.field == "application" else "/name"
        size = APPLICATION_MAX if cell.field == "application" else MAX_LENGTH[cell.field]
        return (f'<form class="cell" method="post" action="{action}">'
                f'<input type="hidden" name="mac" value="{esc(cell.key)}">'
                f'<input type="hidden" name="field" value="{esc(cell.field)}">'
                f'<input name="name" value="{esc(cell.text)}" placeholder="＋" '
                f'maxlength="{size}" '
                f'aria-label="{label}" title="{label}" autocomplete="off"></form>')

    def name_form(self, mac: str, t, message: str = "") -> str:
        """Naming a MAC is the one thing a reader may write, and it is theirs, not collected."""
        error = f'<p class="error">{esc(message)}</p>' if message else ""
        if not self.writable:
            return error
        try:
            given = self.labels.get(clean_mac(mac))
        except NameError_:
            return error         # nothing to name here, but the reason must still be readable
        return (f'<form class="rename" method="post" action="/name">'
                f'<input type="hidden" name="mac" value="{esc(mac)}">'
                f'<label for="given">{esc(t("web.name.title"))}</label>'
                f'<input id="given" name="name" value="{esc(given)}" '
                f'maxlength="{MAX_LENGTH["name"]}" '
                f'placeholder="{esc(t("web.name.placeholder"))}">'
                f'<button type="submit">{esc(t("web.name.save"))}</button>'
                f'<span class="note">{esc(t("web.name.hint"))} '
                f'{esc(t("web.name.empty_clears"))}</span>{error}</form>')

    def set_name(self, mac: str, name: str, t=None, as_json: bool = False,
                 field: str = "name") -> tuple[int, str, bytes]:
        """``(status, content type or target, body)`` for POST /name.

        ``as_json`` answers the table's own script, which saves a cell without reloading the
        page; the plain form answer is a redirect, so the page works with no script at all.
        """
        t = t or self.t
        try:
            stored = clean_mac(mac)
            with self.writing:
                given = self.labels.set(stored, name, field)
        except NameError_ as exc:
            if as_json:
                return (HTTPStatus.BAD_REQUEST, JSON,
                        json.dumps({"error": str(exc)}).encode())
            return (HTTPStatus.BAD_REQUEST, "text/html; charset=utf-8",
                    self.node_page(mac, t, str(exc)))
        log.info("node %s: %s = %r", stored, field, given)
        if as_json:
            return HTTPStatus.OK, JSON, json.dumps({"mac": stored, "name": given,
                                                    "field": field}).encode()
        return HTTPStatus.SEE_OTHER, "/node?mac=" + quote(stored, safe=":"), b""

    def label_service(self, key: str, application: str, user: str, t=None,
                      as_json: bool = False) -> tuple[int, str, bytes]:
        """POST /service-label: the application a service belongs to, said by a person."""
        t = t or self.t
        address, _, rest = key.rpartition(":")
        port, _, proto = rest.partition("/")
        application = " ".join(application.split())[:APPLICATION_MAX]
        try:
            ip = ip_address(address)
            # A zone ("fe80::1%eth0") is free text: refused, as anything not printable, so
            # that the address logged and stored is the canonical one and nothing else.
            valid = (port.isdigit() and 0 < int(port) < 65536 and proto in ("tcp", "udp")
                     and not getattr(ip, "scope_id", None) and key.isprintable())
            address = str(ip)
        except ValueError:
            valid = False
        if not valid or not application.isprintable():
            if as_json:
                return HTTPStatus.BAD_REQUEST, JSON, json.dumps(
                    {"error": t("svc.bad_label")}).encode()
            return HTTPStatus.BAD_REQUEST, "text/plain; charset=utf-8", b"bad service\n"
        try:
            with self._state_lock("label"), closing(self.state_rw()) as repo:
                repo.label_service(address, int(port), proto, application)
        except LockBusy:
            if as_json:
                return HTTPStatus.CONFLICT, JSON, json.dumps({"error": t("web.do.busy")}).encode()
            return HTTPStatus.CONFLICT, "text/plain; charset=utf-8", b"busy\n"
        log.info("service %r labelled %r by %r", f"{address}:{int(port)}/{proto}", application,
                 user or "?")
        if as_json:
            return HTTPStatus.OK, JSON, json.dumps({"name": application}).encode()
        return HTTPStatus.SEE_OTHER, "/services", b""

    # ------------------------------------------------------------ ports and topology

    def device_chooser(self, names: list[str], chosen: str, t) -> str:
        """Jump from one device's ports to another's. A plain GET form: it works without a
        script, which only submits it as soon as a choice is made."""
        options = "".join(
            '<option value="{0}"{1}>{0}</option>'.format(
                esc(name), " selected" if name == chosen else "") for name in names)
        blank = ("" if chosen else
                 f'<option value="" selected>{esc(t("web.ports.choose"))}</option>')
        back = (f'<a class="back" href="/ports">← {esc(t("web.ports.all"))}</a>'
                if chosen else "")
        return (f'<form class="inline chooser" method="get" action="/ports">'
                f'<label for="device">{esc(t("web.ports.device"))}</label>'
                f'<select name="device" id="device">{blank}{options}</select>'
                f'<button type="submit">{esc(t("web.ports.go"))}</button>{back}</form>')

    def ports_page(self, query: dict, t) -> tuple[int, str, bytes]:
        name = (query.get("device") or [""])[0].strip()
        show = (query.get("show") or [""])[0]
        now = self.clock.now()
        html_type = "text/html; charset=utf-8"
        status = HTTPStatus.OK
        with closing(self.state()) as repo:
            names = portpages.device_names(self.loaded, repo, now)
            found = portpages.device_table(self.loaded, repo, now, t, name, show) if name else None
            subtitle = pages.summary(self.loaded, repo, now, t)
            if found is None:
                table = portpages.index(self.loaded, repo, now, t)
                title = t("tab.ports")
                before = ""
                if name:
                    status = HTTPStatus.NOT_FOUND
                    before = f'<p class="disagree">{esc(t("web.ports.unknown", device=name))}</p>'
                    name = ""
            else:
                table, title = found.table, t("web.ports.title", device=found.name)
                subtitle, before, name = found.subtitle, "", found.name
        before += self.device_chooser(names, name, t)
        return status, html_type, self.table_page(
            "/ports", title, table, subtitle, t=t, before=before)

    def map_views(self, chosen: str, t) -> str:
        """What the page can draw, and the same drawing as a draw.io file."""
        links = "".join(
            f'<a class="view{" on" if name == chosen else ""}" href="/topology'
            f'{"?view=" + name if name else ""}">{esc(t("map.view." + (name or "l2")))}</a>'
            for name in ("", *mapviews.VIEWS))
        return (f'<div class="bar mapviews"><span class="views">{links}</span>'
                f'<a class="btn right" href="/topology.drawio?view={chosen or "l2"}" download '
                f'title="{esc(t("map.drawio_help"))}">draw.io</a></div>')

    def drawio(self, query: dict, t) -> tuple[int, str, bytes]:
        name = (query.get("view") or [""])[0]
        now = self.clock.now()
        with closing(self.state()) as repo:
            if name in mapviews.VIEWS:
                data = mapviews.drawio(mapviews.build(self.loaded, repo, now, t, name).drawing,
                                       t(f"map.view.{name}"))
            else:
                data = mapviews.drawio_links(topology.build(self.loaded, repo, now, t).data,
                                             t("map.view.l2"))
        return HTTPStatus.OK, DRAWIO_TYPE, data

    def map_page(self, name: str, t, message: str = "", tone: str = "ok",
                 draft: dict | None = None) -> bytes:
        """Networks, applications, or hosts and their guests (``mapviews``)."""
        with closing(self.state()) as repo:
            view = mapviews.build(self.loaded, repo, self.clock.now(), t, name)
            subtitle = pages.summary(self.loaded, repo, self.clock.now(), t)
        notice = (f'<p class="state notice {esc(tone)}" role="status">{esc(message)}</p>'
                  if message else "")
        title = t(f"map.view.{name}")
        if view.drawing.boxes:
            body = (
                f'<div class="bar topobar"><input type="search" id="map-q" '
                f'placeholder="{esc(t("map.search"))}" aria-label="{esc(t("map.search"))}">'
                f'<span class="count">{esc(view.count)}</span></div>'
                f'<div class="topo mapview" id="map" tabindex="0">'
                f'<div class="topo-tools" id="map-tools" data-in="{esc(t("web.topology.zoom_in"))}"'
                f' data-out="{esc(t("web.topology.zoom_out"))}" '
                f'data-fit="{esc(t("web.topology.fit"))}"></div>'
                f'{mapviews.svg(view.drawing, title)}</div>'
                f'<p class="note">{esc(t("map.help." + name))}</p>')
        else:
            body = f'<p class="empty">{esc(t("map.empty." + name))}</p>'
        if name == "apps":
            body += mapviews.dependency_panel(view, t, self.writable, draft or {})
        return self.shell("/topology", f'{t("tab.topology")} — {title}',
                          self.map_views(name, t) + notice + body, subtitle, t=t,
                          script="mapviews.js")

    def change_dependency(self, form: dict, user: str, t) -> tuple[int, str, bytes]:
        """POST /dependencies: a person says which service calls which, or takes it back."""
        from snowth_my_net.services import dependencies

        html_type = "text/html; charset=utf-8"
        value = lambda key: (form.get(key) or [""])[0]   # noqa: E731
        kind, name, members = value("kind"), value("name"), form.get("member") or []
        try:
            with self._state_lock("dependency"), closing(self.state_rw()) as repo:
                if value("do") == "remove":
                    number = value("id")
                    if not (number.isascii() and number.isdigit() and len(number) < 12
                            and repo.remove_dependency(int(number))):
                        raise dependencies.DependencyError("unknown")
                    said = f"dependency #{number} removed"
                else:
                    kind, name, members = dependencies.check(kind, name, members,
                                                             len(repo.dependencies()))
                    number = repo.add_dependency(kind, name, members, self.clock.now())
                    said = f"dependency #{number} added"
        except dependencies.DependencyError as exc:
            return HTTPStatus.BAD_REQUEST, html_type, self.map_page(
                "apps", t, t(f"dep.err.{exc.key}", **exc.values), "failed",
                {"kind": kind, "name": name, "members": members})
        except LockBusy:
            return HTTPStatus.CONFLICT, html_type, self.map_page(
                "apps", t, t("web.do.busy"), "failed",
                {"kind": kind, "name": name, "members": members})
        log.info("%s by %r", said, user or "?")
        return HTTPStatus.SEE_OTHER, "/topology?view=apps", b""

    def topology_page(self, query: dict, t) -> bytes:
        name = (query.get("view") or [""])[0]
        if name in mapviews.VIEWS:
            return self.map_page(name, t)
        root = (query.get("root") or [""])[0].strip()
        endpoints = bool(query.get("endpoints"))
        with closing(self.state()) as repo:
            top = topology.build(self.loaded, repo, self.clock.now(), t, root, endpoints)
            subtitle = pages.summary(self.loaded, repo, self.clock.now(), t)
        if not top.data["nodes"]:
            return self.shell("/topology", t("tab.topology"),
                              self.map_views("", t)
                              + f'<p class="empty">{esc(t("web.no_topology"))}</p>', subtitle, t=t)
        auto = (f'<option value=""{"" if root else " selected"}>'
                f'{esc(t("web.topology.auto"))}</option>')
        options = auto + "".join(
            '<option value="{0}"{1}>{0}</option>'.format(
                esc(name), " selected" if name.casefold() == root.casefold() else "")
            for _id, name in top.devices)
        extra = "" if not endpoints else '<input type="hidden" name="endpoints" value="1">'
        shown = t("web.topology.endpoints") + (
            f" (+{top.hidden_endpoints})" if top.hidden_endpoints else "")
        toggle = (
            f'<a class="view{" on" if endpoints else ""}" '
            f'href="/topology?{"" if endpoints else "endpoints=1&amp;"}'
            f'{"root=" + quote(root, safe="") if root else ""}">'
            f'{esc(shown)}</a>'
            if top.hidden_endpoints or endpoints else "")
        counted = t("web.topology.count", links=top.links, devices=sum(
            1 for n in top.data["nodes"] if n["kind"] == "device"))
        bar = (
            f'<div class="bar topobar">'
            f'<input type="search" id="topo-q" placeholder="{esc(t("web.topology.search"))}" '
            f'aria-label="{esc(t("web.topology.search"))}">'
            f'<form class="inline" method="get" action="/topology">'
            f'<label for="root">{esc(t("web.topology.root"))}</label>'
            f'<select name="root" id="root">{options}</select>{extra}'
            f'<button type="submit">{esc(t("web.ports.go"))}</button></form>'
            f'<span class="count" id="topo-count">{esc(counted)}</span>'
            f'<span class="views">{toggle}</span></div>')
        canvas = (
            '<div class="topo" id="topo" tabindex="0" role="application" '
            f'aria-label="{esc(t("tab.topology"))}">'
            f'<svg id="topo-svg" role="img" aria-label="{esc(t("tab.topology"))}"></svg>'
            '<div class="topo-tools" id="topo-tools"></div>'
            '<aside class="topo-panel" id="topo-panel" hidden></aside>'
            '<div class="topo-legend" id="topo-legend"></div></div>'
            f'<noscript><p class="empty">{esc(t("web.topology.noscript"))} '
            f'<a href="/links">{esc(t("tab.links"))}</a></p></noscript>'
            f'<p class="note">{esc(t("web.topology.help"))}</p>'
            f'<script type="application/json" id="topo-data">{topology.render_data(top)}</script>')
        return self.shell("/topology", t("tab.topology"),
                          self.map_views("", t) + bar + canvas, subtitle, t=t,
                          script="topology.js")

    # ----------------------------------------------------------------- routing

    def respond(self, path: str, query: dict, token: str | None = None,
                lang: str | None = None) -> tuple[int, str, bytes]:
        """``(status, content type, body)`` for a GET; never touches the state otherwise."""
        t = self.translator(lang)
        now = self.clock.now()
        html_type = "text/html; charset=utf-8"
        if path.startswith("/static/"):
            return self.asset(path.removeprefix("/static/"))
        if path == "/healthz":
            return HTTPStatus.OK, "text/plain; charset=utf-8", b"ok\n"
        self.serving(self.sessions.user_of(token) if self.guarded else None)
        self.request.query = {k: v[0][:200] for k, v in query.items() if v}   # kept by EN / FR
        if self.guarded and self.request.user is None:
            self.log_refusal(token, path)
            if path == "/login":
                return HTTPStatus.OK, html_type, self.login_page(t=t)
            target = path + (("?" + urlencode([(k, v) for k, values in query.items()
                                               for v in values])) if query else "")
            return HTTPStatus.SEE_OTHER, "/login?next=" + quote(safe_target(target), safe=""), b""
        if path == "/login":
            return HTTPStatus.SEE_OTHER, "/", b""       # already signed in
        who = self.request.user
        if path in ("/snmp", "/features"):
            if not self.manageable:
                return self.refusal_page(t, self.guarded and self.loaded.cfg.web.actions)
            if not self.sessions.confirmed(token):
                return HTTPStatus.OK, html_type, self.confirm_page(t, target=path)
            if path == "/features":
                return HTTPStatus.OK, html_type, features.page(self, t)
            return HTTPStatus.OK, html_type, self.snmp_page(t)
        if path == "/mission" and self.portable is not None and self.administrable:
            from snowth_my_net.web import mission

            return HTTPStatus.OK, html_type, mission.page(self, t)
        if path == "/accounts":
            if not self.administrable:
                return self.refusal_page(t, self.guarded)
            if self.must_change(who):
                return HTTPStatus.SEE_OTHER, "/password", b""
            if not self.sessions.confirmed(token):
                return HTTPStatus.OK, html_type, self.confirm_page(t, target="/accounts")
            flash = self.flashes.pop(Sessions.bind(token or ""), None)
            if flash is not None and time.monotonic() - flash[0] < FLASH_SECONDS:
                _at, message, tone, secret = flash
                return HTTPStatus.OK, html_type, self.accounts_page(t, who, message, tone, secret)
            return HTTPStatus.OK, html_type, self.accounts_page(t, who)
        if path == "/password":
            if not self.guarded:
                return (HTTPStatus.NOT_FOUND, html_type,
                        self.shell("/", t("web.not_found"), "", t=t))
            return HTTPStatus.OK, html_type, self.password_page(who, t=t)
        if self.must_change(who):                       # nothing else until it is chosen
            return HTTPStatus.SEE_OTHER, "/password", b""
        if path in POST_ONLY:                 # reloaded, or its language changed, after a form
            return HTTPStatus.SEE_OTHER, POST_ONLY[path], b""
        if path.startswith("/download/"):
            return self.download(path.removeprefix("/download/"))
        if path in (IMPORT_PATH, TEMPLATE_PATH) and not self.writable:
            return self.refusal_page(t, self.guarded)
        if path == IMPORT_PATH:
            return self.import_page(t)
        if path == TEMPLATE_PATH:
            return HTTPStatus.OK, CONTENT_TYPES[".csv"], self.import_template()
        if path in NEEDS_STATE and not self.loaded.paths.state_file.exists():
            # Nothing collected yet, ever: every page says what to do, not "no state".
            running = self.jobs.current is not None
            label = next((page.label_key for page in NAV if page.path == path), "tab.devices")
            before = self.read_only_banner(t)
            if path == "/runs":
                before += self.actions_panel(t)
            return (HTTPStatus.OK, html_type,
                    self.shell(path, t(label), before + self.first_steps(t), t("status.never"),
                               t=t, refresh=5 if running else 0))
        if path == "/scan":
            if not self.scannable:
                return self.refusal_page(t, self.guarded and self.loaded.cfg.web.actions
                                         and self.loaded.cfg.web.nmap)
            return self.scan_page((query.get("address") or [""])[0], t)
        if path == "/node":
            mac = (query.get("mac") or [""])[0]
            return HTTPStatus.OK, html_type, self.node_page(mac, t)
        if path not in {page.path for page in NAV} | {"/report", "/topology.drawio"}:
            return (HTTPStatus.NOT_FOUND, html_type,
                    self.shell("/", t("web.not_found"), "", t=t))
        if path == "/docs":
            return (HTTPStatus.OK, html_type,
                    self.shell("/docs", t("web.tab.docs"), doctext.render(t.lang), t=t))
        if path == "/runs":
            return HTTPStatus.OK, html_type, self.runs_page(t)
        if path == "/services":
            return HTTPStatus.OK, html_type, self.services_page(query, t)
        if path == "/workloads":
            if query.get("manage") and self.manageable and not self.sessions.confirmed(token):
                return HTTPStatus.OK, html_type, self.confirm_page(t, target="/workloads")
            return HTTPStatus.OK, html_type, self.workloads_page(
                query, t, unlocked=self.sessions.confirmed(token))
        if path == "/report":                      # the summary, made now, in this language
            from snowth_my_net.export.synthesis import render

            with closing(self.state()) as repo:
                return HTTPStatus.OK, REPORT_TYPE, render(self.loaded, repo, now, t).encode()
        if path == "/ports":
            return self.ports_page(query, t)
        if path == "/topology.drawio":
            return self.drawio(query, t)
        if path == "/topology":
            return HTTPStatus.OK, html_type, self.topology_page(query, t)
        with closing(self.state()) as repo:
            subtitle = pages.summary(self.loaded, repo, now, t)
            if path == "/":
                table = pages.devices(self.loaded, repo, now, t)
                title = t("tab.devices")
            elif path == "/nodes":
                table = pages.nodes(self.loaded, repo, now, t, self.loaded.cfg.web.node_limit,
                                    live_only=bool(query.get("live")),
                                    disagreeing_only=bool(query.get("disagree")),
                                    local_macs=(query.get("local") or [""])[0],
                                    churn_only=bool(query.get("churn")),
                                    switch=(query.get("switch") or [""])[0],
                                    port=(query.get("port") or [""])[0])
                title = t("tab.nodes")
            elif path == "/links":
                table = pages.links(self.loaded, repo, now, t)
                title = t("tab.links")
            elif path == "/unreachable":
                table = pages.unreachable(self.loaded, repo, now, t,
                                          self.loaded.cfg.web.node_limit,
                                          (query.get("kind") or [""])[0])
                title = t("web.tab.unreachable")
            else:
                table = pages.files(self.loaded.paths.output_dir, t)
                title = t("web.tab.files")
        link = "/node?mac=" if path == "/nodes" else ("/download/" if path == "/files" else "")
        column = 4 if path == "/nodes" else 0    # the MAC: three hostnames and a description first
        if path == "/" and self.scannable:
            link, column = "/scan?address=", 1   # the address of a device opens its scan page
        extra = (f'<a class="btn right" href="{IMPORT_PATH}">{esc(t("web.import.link"))}</a>'
                 if path == "/nodes" and self.writable else "")
        if path == "/files":
            extra = (f'<a class="btn right" href="/report" target="_blank" rel="noopener">'
                     f'{esc(t("web.files.report"))}</a>')
            if table.rows:
                extra += (f'<a class="btn right" href="/download/{pages.BUNDLE}" download>'
                          f'{esc(t("web.files.bundle"))}</a>')
        before = ""
        if path == "/":
            before = self.read_only_banner(t) + ("" if table.rows else self.first_steps(t))
        return (HTTPStatus.OK, html_type,
                self.table_page(path, title, table, subtitle, link, t, column, extra=extra,
                                disagreeing_only=bool(query.get("disagree")), before=before))

    def refusal_page(self, t, exists: bool) -> tuple[int, str, bytes]:
        """404 for a page this site does not offer; 403, saying why, for one the reader's role
        does not reach (it exists for others, and hiding that would only puzzle the reader)."""
        html_type = "text/html; charset=utf-8"
        if not exists:
            return HTTPStatus.NOT_FOUND, html_type, self.shell("/", t("web.not_found"), "", t=t)
        role = t("web.role." + self.role()) if self.role() in WEB_ROLES else "-"
        body = f'<p class="note">{esc(t("web.role.refused", role=role))}</p>'
        return HTTPStatus.FORBIDDEN, html_type, self.shell("/", t("web.role.title"), body, t=t)

    def asset(self, name: str) -> tuple[int, str, bytes]:
        if name not in ASSETS:
            return HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"not found\n"
        return HTTPStatus.OK, ASSETS[name], ASSET_DATA[name]

    def bundle(self) -> bytes:
        """Every exported file there is, in one zip: what an audit hands over at the end."""
        import io
        import zipfile

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in pages.DOWNLOADS:
                path = self.loaded.paths.output_dir / name
                if path.is_file():
                    archive.write(path, name)
        return buffer.getvalue()

    def download(self, name: str) -> tuple[int, str, bytes]:
        """One of the exported files, by name only: no path is ever taken from the request."""
        if name == pages.BUNDLE:
            return HTTPStatus.OK, "application/zip", self.bundle()
        if name not in pages.DOWNLOADS:
            return HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"not found\n"
        path = self.loaded.paths.output_dir / name
        try:
            data = path.read_bytes()
        except OSError:
            return HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"not found\n"
        if name == "report.html":
            return HTTPStatus.OK, REPORT_TYPE, data
        return HTTPStatus.OK, CONTENT_TYPES.get(Path(name).suffix, "application/octet-stream"), data


def duration(minutes: int) -> str:
    """``45 min``, ``3 h``: a figure to weigh, not to time."""
    if minutes < 120:
        return f"{minutes} min"
    hours = round(minutes / 60)
    return f"{hours} h"


def _shown(url: str) -> str:
    """An address for the log: scheme, host and port only."""
    parsed = urlparse(url)
    return url if parsed.scheme == "unix" else f"{parsed.scheme}://{parsed.hostname}:{parsed.port}"


def report_policy() -> str:
    import base64

    from snowth_my_net.export.synthesis import STYLE

    digest = base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
    return (f"default-src 'none'; style-src 'sha256-{digest}'; img-src data:; "
            "form-action 'none'; frame-ancestors 'none'; base-uri 'none'")


def now_for_name() -> int:
    return int(time.time())


def same_origin(origin: str, host_header: str) -> bool:
    """The page that sent a form is this site: same host and, when the Host header names a
    port, the same port (another service of the same machine is another site). Behind the TLS
    front, which forwards the host without its port, the host alone is compared."""
    try:
        parsed, own = urlparse(origin), urlparse("//" + host_header)
        if parsed.hostname is None or parsed.hostname != own.hostname:
            return False
        if own.port is None:
            return True
        default = {"http": 80, "https": 443}.get(parsed.scheme)
        return (parsed.port or default) == own.port
    except ValueError:                     # a port that is not a number
        return False


def content_length(headers) -> int | None:
    """The declared body size, or None when it is not one plain ASCII integer: several
    Content-Length headers, a Transfer-Encoding (never decoded here), "²" or "+5" are all
    refused, so that this server and a proxy in front can never read the body differently."""
    if headers.get("Transfer-Encoding") is not None:
        return None
    values = headers.get_all("Content-Length") or ["0"]
    text = values[0].strip()
    if len(values) > 1 or not (text.isascii() and text.isdigit()) or len(text) > 12:
        return None
    return int(text)


def address_order(text: str) -> tuple:
    """Addresses in numeric order (IPv4 first), anything else after them, as text."""
    try:
        parsed = ip_address(text)
    except ValueError:
        return (2, 0, text)
    return (0 if parsed.version == 4 else 1, int(parsed), text)


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def safe_target(target: str) -> str:
    """Only a path of this site: never redirect a browser somewhere else after a login."""
    if (not target.startswith("/") or target.startswith("//") or "\\" in target
            or not target.isprintable()):
        return "/"
    return target


def load_accounts(loaded: LoadedConfig) -> dict[str, str]:
    """``{user: password hash}`` for the accounts whose password comes from a file or the
    environment; an unreadable one is refused, not silently skipped. Every other account keeps
    its password in the store, where the tool itself writes it."""
    from snowth_my_net.config.secrets import SecretError, resolve_secret
    from snowth_my_net.config.validate import ConfigError

    accounts, errors = {}, []
    for user in loaded.cfg.web.auth.users:
        if not (user.password_file or user.password_env):
            continue                     # its password lives in the store, written by the tool
        try:
            secret, warnings = resolve_secret(user.password_file, user.password_env,
                                              loaded.paths.secrets_dir,
                                              f"web user '{user.name}' password")
        except SecretError as exc:
            errors.append(str(exc))
            continue
        for warning in warnings:
            log.warning("%s", warning)
        value = secret.reveal()
        if parse_hash(value) is None:
            errors.append(f"web user '{user.name}': the password source does not hold a hash "
                          "produced by 'snowth_my_net web --hash-password' (one line starting "
                          f"with '{SCHEME}$', nothing else)")
            continue
        accounts[user.name] = value
    if errors:
        raise ConfigError(errors)
    return accounts


class closing:
    """``contextlib.closing`` for a Repo, which closes its connection."""

    def __init__(self, repo: Repo) -> None:
        self.repo = repo

    def __enter__(self) -> Repo:
        return self.repo

    def __exit__(self, *exc: object) -> None:
        self.repo.conn.close()


class Handler(BaseHTTPRequestHandler):
    server_version = f"snowth_my_net/{__version__}"
    sys_version = ""                       # do not advertise the Python version
    protocol_version = "HTTP/1.1"
    timeout = 30                           # a client that stalls does not hold a thread forever

    def refused(self, writing: bool) -> bool:
        """Answer 421 or 403 and return True when the request must not be served.

        Two cheap checks against a page in the reader's own browser: on a loopback listener the
        Host must be a loopback name (a DNS-rebinding page arrives under its own name), and a
        write must come from this site (``Origin`` and ``Sec-Fetch-Site``), because without an
        account there is no cookie to make a cross-site form fail.
        """
        host = urlparse("//" + (self.headers.get("Host") or "")).hostname or ""
        bound = str(self.server.server_address[0])
        if bound in LOOPBACK and host not in ("localhost", "127.0.0.1", "::1"):
            self.send_error(HTTPStatus.MISDIRECTED_REQUEST, "unexpected Host")
            return True
        if writing:
            origin = self.headers.get("Origin")
            site = self.headers.get("Sec-Fetch-Site")
            # ``Origin: null`` is what a browser sends under ``Referrer-Policy: no-referrer``,
            # even for the site's own form (Firefox does): believed only when the browser itself
            # states, with a header a page cannot forge, that the request is same-origin.
            own_null = origin == "null" and site == "same-origin"
            if (site and site not in ("same-origin", "none")) or (
                    origin is not None and not own_null
                    and not same_origin(origin, self.headers.get("Host") or "")):
                self.send_error(HTTPStatus.FORBIDDEN, "cross-site request refused")
                return True
        return False

    def do_GET(self) -> None:              # name imposed by BaseHTTPRequestHandler
        self.csp = ""                      # a keep-alive connection serves several requests
        # A GET body is never read: left on the socket it would be parsed as the next request.
        if content_length(self.headers) != 0:
            self.close_connection = True
            if content_length(self.headers) is None:
                self.send_error(HTTPStatus.BAD_REQUEST, "bad Content-Length")
                return
        if self.refused(False):
            return
        parsed = urlparse(self.path)
        cookies = self.headers.get("Cookie")
        token = parse_cookie(cookies)
        query = parse_qs(parsed.query)
        chosen = (query.pop("lang", [""]) or [""])[0]
        if chosen in LANGUAGES:            # the reader picked a language: remember it
            rest = urlencode({k: v[0] for k, v in query.items()})   # never the raw bytes back
            self.finish_response(HTTPStatus.SEE_OTHER,
                                 safe_target(parsed.path) + (f"?{rest}" if rest else ""), b"",
                                 lang_cookie=chosen)
            return
        try:
            status, content_type, body = self.server.site.respond(
                parsed.path, query, token, parse_cookie(cookies, LANG_COOKIE))
        except StateError as exc:
            status, content_type = HTTPStatus.SERVICE_UNAVAILABLE, "text/plain; charset=utf-8"
            body = f"{exc}\n".encode()
        except Exception:                  # a bug must not kill the server thread
            log.exception("%s failed", parsed.path)
            status, content_type = HTTPStatus.INTERNAL_SERVER_ERROR, "text/plain; charset=utf-8"
            body = b"internal error; see the logs\n"
        filename = ""
        if status == HTTPStatus.OK and parsed.path == TEMPLATE_PATH:
            filename = "names-template.csv"
        elif status == HTTPStatus.OK and parsed.path == "/download/" + pages.BUNDLE:
            stamp = self.server.site.clock.now()
            filename = f"snowth-export-{local_time(stamp).replace(' ', '_').replace(':', '')}.zip"
        cache = STATIC_CACHE if (status == HTTPStatus.OK
                                 and parsed.path.startswith("/static/")) else ""
        if content_type == REPORT_TYPE:
            content_type, self.csp = "text/html; charset=utf-8", report_policy()
            if parsed.path == "/report" and query.get("download"):
                filename = f"snowth-report-{local_time(now_for_name()).replace(' ', '_')}.html"
                filename = filename.replace(":", "")
        self.finish_response(status, content_type, body, filename=filename, cache=cache)

    def do_POST(self) -> None:             # name imposed by BaseHTTPRequestHandler
        self.csp = ""
        """Only the login and logout forms; every page itself stays a GET. A failure answers
        the reader instead of killing the thread and leaving the connection empty."""
        try:
            self.post()
        except StateError as exc:
            self.finish_response(HTTPStatus.SERVICE_UNAVAILABLE, "text/plain; charset=utf-8",
                                 f"{exc}\n".encode())
        except Exception:                  # a bug must not kill the server thread
            log.exception("POST %s failed", urlparse(self.path).path)
            self.finish_response(HTTPStatus.INTERNAL_SERVER_ERROR, "text/plain; charset=utf-8",
                                 b"internal error; see the logs\n")

    def post(self) -> None:
        if content_length(self.headers) is None:
            self.close_connection = True
            self.send_error(HTTPStatus.BAD_REQUEST, "bad Content-Length")
            return
        # An answer given before the body is read (a refusal, a redirect) leaves that body on
        # the socket, where it would be read as the next request: such a connection is closed.
        self.close_connection = bool(content_length(self.headers))
        if self.refused(True):
            return
        site = self.server.site
        parsed = urlparse(self.path)
        token = parse_cookie(self.headers.get("Cookie"))
        site.serving(site.sessions.user_of(token) if site.guarded else None)
        if parsed.path not in ("/login", "/logout", "/password", "/name", "/action",
                               "/snmp", "/confirm", "/accounts", "/features", "/scan",
                               "/service-label", "/dependencies", "/services-run",
                               "/services-settings", "/integrations",
                               "/mission", *IMPORT_POSTS):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if parsed.path in ("/snmp", "/confirm", "/accounts", "/features"):
            self.manage(parsed.path, token)
            return
        if not site.guarded:                   # no account: read-only, nothing is accepted
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if parsed.path in WRITE_POSTS and (
                site.sessions.user_of(token) is None):
            site.log_refusal(token, parsed.path)
            if "application/json" in (self.headers.get("Accept") or ""):
                self.finish_response(HTTPStatus.UNAUTHORIZED, JSON,
                                     json.dumps({"error": "sign in again"}).encode())
                return
            self.finish_response(HTTPStatus.SEE_OTHER, "/login", b"")
            return
        if parsed.path in WRITE_POSTS and site.must_change(
                site.sessions.user_of(token)):
            self.finish_response(HTTPStatus.SEE_OTHER, "/password", b"")   # as the pages do
            return
        if parsed.path in WRITE_POSTS and not site.writable:
            log.warning("refused %s to %r: role %s", parsed.path,
                        site.sessions.user_of(token), site.role() or "none")
            self.send_error(HTTPStatus.FORBIDDEN, "your role does not allow this")
            return
        if parsed.path in IMPORT_POSTS:
            self.import_upload(site, parsed.path)
            return
        form = self.read_form()
        if parsed.path == "/logout":
            site.sessions.close(token)
            self.finish_response(HTTPStatus.SEE_OTHER, "/login", b"", clear_cookie=True)
            return
        lang = site.translator(parse_cookie(self.headers.get("Cookie"), LANG_COOKIE))
        if parsed.path == "/action":
            status, where, body = site.start_job((form.get("what") or [""])[0],
                                                 site.sessions.user_of(token) or "", lang)
            self.finish_response(status, where, body)
            return
        if parsed.path == "/scan":
            status, where, body = site.start_scan(form, site.sessions.user_of(token) or "", lang)
            self.finish_response(status, where, body)
            return
        if parsed.path == "/mission":
            if site.portable is None or not site.administrable:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            from snowth_my_net.web import mission

            self.finish_response(*mission.act(site, form, self.caller(), lang))
            return
        if parsed.path == "/integrations":
            status, where, body = site.integrations_post(form, site.sessions.user_of(token) or "",
                                                         lang, token)
            self.finish_response(status, where, body)
            return
        if parsed.path in ("/services-run", "/services-settings"):
            status, where, body = site.services_post(parsed.path, form,
                                                     site.sessions.user_of(token) or "", lang)
            self.finish_response(status, where, body)
            return
        if parsed.path == "/dependencies":
            status, where, body = site.change_dependency(form, site.sessions.user_of(token) or "",
                                                         lang)
            self.finish_response(status, where, body)
            return
        if parsed.path == "/service-label":
            wants_json = "application/json" in (self.headers.get("Accept") or "")
            status, where, body = site.label_service((form.get("mac") or [""])[0],
                                                     (form.get("name") or [""])[0],
                                                     site.sessions.user_of(token) or "", lang,
                                                     wants_json)
            self.finish_response(status, where, body)
            return
        if parsed.path == "/name":
            wants_json = "application/json" in (self.headers.get("Accept") or "")
            status, where, body = site.set_name((form.get("mac") or [""])[0],
                                                (form.get("name") or [""])[0], lang, wants_json,
                                                (form.get("field") or ["name"])[0])
            self.finish_response(status, where, body)
            return
        if parsed.path == "/password":
            user = site.sessions.user_of(token)
            if user is None:
                self.finish_response(HTTPStatus.SEE_OTHER, "/login", b"")
                return
            status, where, body = site.change_password(user, form, lang, self.caller(), token)
            self.finish_response(status, where, body)
            return
        status, where, body, new_token = site.sign_in(form, self.caller(), lang)
        self.finish_response(status, where, body, set_cookie=new_token)

    def manage(self, path: str, token: str | None) -> None:
        """POST /confirm, /snmp, /features and /accounts: an admin, their password again, then
        the change."""
        site = self.server.site
        lang = site.translator(parse_cookie(self.headers.get("Cookie"), LANG_COOKIE))
        user = site.sessions.user_of(token)
        settings = path in ("/snmp", "/features")
        exists = site.guarded and (not settings or site.loaded.cfg.web.actions)
        if not exists:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if user is None:
            self.finish_response(HTTPStatus.SEE_OTHER, "/login", b"")
            return
        allowed = site.manageable if settings else site.administrable
        if not allowed:
            log.warning("refused %s to %r: role %s", path, user, site.role() or "none")
            self.send_error(HTTPStatus.FORBIDDEN, "your role does not allow this")
            return
        if site.must_change(user):
            self.finish_response(HTTPStatus.SEE_OTHER, "/password", b"")
            return
        form = self.read_form()
        if path == "/confirm":
            status, where, body = site.confirm(user, (form.get("password") or [""])[0],
                                               token, self.caller(), lang,
                                               (form.get("next") or ["/snmp"])[0])
            self.finish_response(status, where, body)
            return
        if not site.sessions.confirmed(token):
            self.finish_response(HTTPStatus.SEE_OTHER, path, b"")   # ask again first
            return
        if path == "/accounts":
            status, where, body = site.manage_accounts(form, user, lang, token)
        elif path == "/features":
            status, where, body = features.act(site, form, user, lang)
        else:
            status, where, body = site.manage_snmp(form, user, lang)
        self.finish_response(status, where, body)

    def import_upload(self, site, path: str) -> None:
        """POST /import and /import/log: a file is too big for the small form reader, so these
        have their own limit (a file travelling back in a field is a little bigger than itself)."""
        lang = site.translator(parse_cookie(self.headers.get("Cookie"), LANG_COOKIE))
        length = content_length(self.headers) or 0
        if length > 3 * MAX_IMPORT_BYTES + 8192:
            self.close_connection = True        # the body is not read: do not keep the socket
            self.finish_response(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "text/plain; charset=utf-8",
                                 b"file too large\n")
            return
        data = self.rfile.read(max(length, 0))
        content_type = self.headers.get("Content-Type") or ""
        if content_type.lower().startswith("multipart/form-data"):
            self.finish_response(*site.import_check(content_type, data, lang))
            return
        form = parse_qs(data.decode("utf-8", errors="replace"))
        if path.endswith("/log"):
            log_text = (form.get("log") or [""])[0]
            self.finish_response(HTTPStatus.OK, CONTENT_TYPES[".csv"], log_text.encode("utf-8"),
                                 filename=f"names-import-{site.clock.now()}.csv")
            return
        self.finish_response(*site.import_apply(form, lang))

    def read_form(self) -> dict:
        declared = content_length(self.headers) or 0
        if declared > MAX_FORM_BYTES:          # what is left unread must not become a request
            self.close_connection = True
            return {}                          # nor half a form (a range cut short) a whole one
        length = declared
        if length <= 0:
            return {}
        return parse_qs(self.rfile.read(length).decode("utf-8", errors="replace"))

    def finish_response(self, status: int, content_type: str, body: bytes,
                        set_cookie: str | None = None, clear_cookie: bool = False,
                        lang_cookie: str | None = None, filename: str = "",
                        cache: str = "") -> None:
        """A 303 puts the target in ``content_type``; anything else is a normal answer."""
        self.send_response(status)
        if status == HTTPStatus.SEE_OTHER:
            if not content_type.isprintable():       # CR, LF or any control character
                content_type = "/"
            self.send_header("Location", content_type)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
        else:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        if set_cookie or clear_cookie:
            flags = "Path=/; HttpOnly; SameSite=Strict"
            if self.secure_request():
                flags += "; Secure"        # behind a TLS proxy the cookie never leaves it
            age = self.server.site.sessions.cookie_age
            value = f"{COOKIE}={set_cookie}; Max-Age={age}; {flags}" if set_cookie else (
                f"{COOKIE}=; Max-Age=0; {flags}")
            self.send_header("Set-Cookie", value)
        if lang_cookie:
            self.send_header("Set-Cookie", f"{LANG_COOKIE}={lang_cookie}; Path=/; Max-Age=31536000"
                                           "; SameSite=Lax")
        self.send_security_headers(cache)
        self.end_headers()
        self.wfile.write(body)

    def send_security_headers(self, cache: str = "") -> None:
        """``cache`` only for the packaged stylesheet and scripts: every page, every file and
        every answer that depends on a session stays ``no-store``."""
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", cache or "no-store")
        policy = getattr(self, "csp", "")
        if policy:
            self.send_header("Content-Security-Policy", policy)
            return
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'self'; script-src 'self'; "
                         "img-src 'self' data:; connect-src 'self'; form-action 'self'; "
                         "frame-ancestors 'none'")

    def caller(self) -> str:
        site = self.server.site
        headers = getattr(self, "headers", None)       # absent when the request line was refused
        return site.caller(self.address_string(),
                           headers.get("X-Forwarded-For") if headers is not None else None)

    def secure_request(self) -> bool:
        """True when the reader's own connection was TLS, as a trusted proxy states it."""
        site = self.server.site
        return (self.headers.get("X-Forwarded-Proto") == "https"
                and site.trusts(self.address_string()))

    def log_message(self, fmt: str, *args: object) -> None:
        text = fmt % args
        log.info("%s %s", self.caller(), "".join(c if c.isprintable() else f"\\x{ord(c):02x}"
                                                 for c in text))


class WebServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], site: Site) -> None:
        super().__init__(address, Handler)
        self.site = site


def build(loaded: LoadedConfig, bind: str | None = None, port: int | None = None,
          clock: Clock | None = None) -> WebServer:
    cfg = loaded.cfg.web
    return WebServer((bind or cfg.bind, port if port is not None else cfg.port),
                     Site(loaded, clock))


def serve(loaded: LoadedConfig, bind: str | None = None, port: int | None = None) -> int:
    """Serve until interrupted. Returns the exit code."""
    server = build(loaded, bind, port)
    host, listening = server.server_address[:2]
    log.info("web interface on http://%s:%s (read-only; Ctrl+C to stop)", host, listening)
    if not server.site.guarded and str(host) not in LOOPBACK:
        log.warning("listening on %s with no account in web.auth.users: everyone who reaches "
                    "this address reads the whole inventory (read-only: names, buttons and "
                    "import need an account)", host)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        thread.join()
    except KeyboardInterrupt:
        log.info("stopping")
    finally:
        server.shutdown()
        server.server_close()
    return 0
