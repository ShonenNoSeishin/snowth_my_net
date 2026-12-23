"""Roles of the web accounts: viewer reads, operator also writes names and runs, admin manages."""

from __future__ import annotations

import threading
import urllib.error
import urllib.parse
from http import HTTPStatus

import pytest

from snowth_my_net.config.loader import parse_config_text
from snowth_my_net.config.schema import WebUserCfg
from snowth_my_net.web import auth
from snowth_my_net.web.server import build
from tests.unit.test_cov_web import FixedClock
from tests.unit.test_cov_web_auth import PASSWORD, browser, guarded_config, sign_in

ROLES = ("viewer", "operator", "admin")


@pytest.fixture
def roles_site(tmp_path):
    loaded = guarded_config(tmp_path)
    secrets = loaded.paths.secrets_dir
    users = []
    for role in ROLES:
        (secrets / f"web_{role}").write_text(auth.hash_password(PASSWORD))
        users.append(WebUserCfg(role, password_file=f"web_{role}", role=role))
    loaded.cfg.web.auth.users = users
    loaded.cfg.web.actions = True
    loaded.cfg.web.nmap = True
    running = build(loaded, "127.0.0.1", 0, FixedClock())
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{running.server_address[1]}", running.site
    running.shutdown()
    running.server_close()


def status_of(opener, url, data: dict | None = None) -> int:
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    try:
        with opener.open(url, body) as response:
            response.read()
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def as_user(base, role):
    opener, _jar = browser()
    with sign_in(opener, base, user=role):
        pass
    return opener


def test_the_default_role_is_admin_and_an_unknown_one_is_refused():
    assert WebUserCfg("alice").role == "admin"
    assert WebUserCfg("alice", role="viewer").check() == []
    assert "role must be one of" in WebUserCfg("alice", role="root").check()[0]
    with pytest.raises(Exception, match="role must be one of"):
        parse_config_text("web: {auth: {users: [{name: a, role: boss}]}}")


def test_a_viewer_reads_every_page_but_writes_nothing(roles_site):
    base, _site = roles_site
    viewer = as_user(base, "viewer")
    for page in ("/", "/nodes", "/links", "/ports", "/topology", "/runs", "/files", "/docs"):
        assert status_of(viewer, base + page) == HTTPStatus.OK, page
    with viewer.open(base + "/nodes") as response:
        page = response.read().decode()
    assert 'href="/snmp"' not in page and "/import" not in page
    assert status_of(viewer, base + "/snmp") == HTTPStatus.FORBIDDEN
    assert status_of(viewer, base + "/import") == HTTPStatus.FORBIDDEN
    assert status_of(viewer, base + "/scan") == HTTPStatus.FORBIDDEN
    for path, form in (("/name", {"mac": "00:11:22:33:44:55", "name": "x"}),
                       ("/action", {"what": "collect"}), ("/scan", {"address": "192.0.2.1"}),
                       ("/snmp", {"do": "add", "address": "192.0.2.1"}),
                       ("/confirm", {"password": PASSWORD})):
        assert status_of(viewer, base + path, form) == HTTPStatus.FORBIDDEN, path


def test_an_operator_names_and_runs_but_does_not_manage(roles_site):
    base, _site = roles_site
    operator = as_user(base, "operator")
    assert status_of(operator, base + "/import") == HTTPStatus.OK
    with operator.open(base + "/runs") as response:
        page = response.read().decode()
    assert 'name="what"' in page                        # the buttons are there
    assert 'href="/snmp"' not in page
    assert status_of(operator, base + "/snmp") == HTTPStatus.FORBIDDEN
    assert status_of(operator, base + "/confirm", {"password": PASSWORD}) == HTTPStatus.FORBIDDEN
    assert status_of(operator, base + "/scan") == HTTPStatus.FORBIDDEN


def test_an_admin_reaches_the_snmp_page(roles_site):
    base, _site = roles_site
    admin = as_user(base, "admin")
    with admin.open(base + "/") as response:
        assert 'href="/snmp"' in response.read().decode()
    assert status_of(admin, base + "/snmp") == HTTPStatus.OK


def test_a_signed_out_write_still_goes_to_the_login(roles_site):
    base, _site = roles_site
    opener, _jar = browser()
    with opener.open(base + "/name", urllib.parse.urlencode({"mac": "x"}).encode()) as response:
        assert response.url.endswith("/login")


def test_push_is_offered_to_an_admin_only(roles_site):
    _base, site = roles_site
    site.loaded.cfg.push.targets = ["anything"]
    site.serving("operator")
    assert "push" not in site.offered()
    site.serving("admin")
    assert "push" in site.offered()


def test_the_origin_must_also_name_the_port_the_host_names():
    from snowth_my_net.web.server import same_origin
    assert same_origin("http://127.0.0.1:8080", "127.0.0.1:8080")
    assert not same_origin("http://127.0.0.1:3000", "127.0.0.1:8080")    # another service
    assert same_origin("https://snowth.example.net:8443", "snowth.example.net")  # behind nginx
    assert same_origin("https://snowth.example.net", "snowth.example.net:443")
    assert not same_origin("https://evil.example", "snowth.example.net")
    assert not same_origin("http://127.0.0.1:x", "127.0.0.1:8080")


def test_a_bad_content_length_is_a_bad_request(roles_site):
    import http.client
    base, _site = roles_site
    port = int(base.rsplit(":", 1)[1])
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.putrequest("POST", "/login")
    conn.putheader("Content-Length", "-5")
    conn.endheaders()
    assert conn.getresponse().status == HTTPStatus.BAD_REQUEST
    conn.close()


@pytest.mark.parametrize("headers", [
    [("Content-Length", "²")], [("Content-Length", "+5")],
    [("Content-Length", "3"), ("Content-Length", "3")], [("Transfer-Encoding", "chunked")]])
def test_an_ambiguous_body_is_refused_on_every_method(roles_site, headers):
    import http.client
    base, _site = roles_site
    port = int(base.rsplit(":", 1)[1])
    for method in ("GET", "POST"):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.putrequest(method, "/login", skip_accept_encoding=True)
        for name, value in headers:
            conn.putheader(name, value)
        conn.endheaders()
        response = conn.getresponse()
        assert response.status == HTTPStatus.BAD_REQUEST, (method, headers)
        assert response.getheader("Connection") == "close"
        conn.close()
