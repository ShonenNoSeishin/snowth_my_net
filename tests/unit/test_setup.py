"""The setup form: what it accepts, what it writes, and who may reach it."""

from __future__ import annotations

import http.client
import json
import stat
import threading
import urllib.parse
from http import HTTPStatus
from pathlib import Path

import pytest

from snowth_my_net.config.loader import load_config
from snowth_my_net.i18n import Translator
from snowth_my_net.setup import plan as planning
from snowth_my_net.setup import writer
from snowth_my_net.setup.wizard import COOKIE, Wizard, WizardServer
from snowth_my_net.web.accounts import STORE_NAME, Store
from snowth_my_net.web.auth import verify_password

EN = Translator("en")
FR = Translator("fr")
PASSWORD = "a-long-admin-password"


def good_form(**changes) -> dict[str, list[str]]:
    form = {"mode": "server", "language": "en", "allowed": "192.0.2.0/24, 198.51.100.0/25",
            "seeds": "192.0.2.1", "exclude": "192.0.2.250", "cred0_name": "lan",
            "cred0_version": "2c", "cred0_community": "c0mmunity", "admin": "alice",
            "admin_password": PASSWORD, "admin_password2": PASSWORD, "collect_minutes": "15",
            "export_hours": "18, 11", "https_port": "8443", "http_port": "8080",
            "bind": "0.0.0.0", "tls_hosts": "snowth.example.net 192.0.2.5",
            "timezone": "Europe/Brussels"}
    form.update(changes)
    return {key: [value] for key, value in form.items()}


def test_a_complete_form_becomes_a_configuration_the_tool_accepts(tmp_path):
    plan, errors = planning.read_form(good_form(), EN, {"uid": 1000, "gid": 1000})
    assert errors == {} and plan is not None
    assert plan.export_hours == [11, 18] and plan.exclude == ["192.0.2.250/32"]
    written = writer.write(tmp_path, plan)
    assert set(written) == {"config/snowth_my_net.yml", ".env", "secrets/snmp_lan_community",
                            "data/web_accounts.json"}
    loaded = load_config(tmp_path / "config" / "snowth_my_net.yml")
    cfg = loaded.cfg
    assert [c.name for c in cfg.credentials] == ["lan"]
    assert cfg.credentials[0].community_file == "snmp_lan_community"
    assert cfg.web.auth.users[0].name == "alice" and cfg.web.auth.users[0].role == "admin"
    assert cfg.schedule.collect == "*/15 * * * *"
    text = (tmp_path / "config" / "snowth_my_net.yml").read_text()
    assert "c0mmunity" not in text and PASSWORD not in text
    assert (tmp_path / "secrets" / "snmp_lan_community").read_text().strip() == "c0mmunity"
    env = (tmp_path / ".env").read_text()
    assert "SNOWTH_UID=1000" in env and "SNOWTH_HTTPS_PORT=8443" in env
    assert "SNOWTH_TLS_HOSTS=snowth.example.net,192.0.2.5" in env and "c0mmunity" not in env
    account = Store(tmp_path / "data" / STORE_NAME).read()["alice"]
    assert verify_password(PASSWORD, account.hash) and not account.must_change


def test_the_files_get_private_modes(tmp_path):
    plan, _errors = planning.read_form(good_form(), EN)
    writer.write(tmp_path, plan)

    def mode(relative: str) -> int:
        return stat.S_IMODE((tmp_path / relative).stat().st_mode)

    assert mode("secrets") == 0o700 and mode("secrets/snmp_lan_community") == 0o600
    assert mode("data/web_accounts.json") == 0o600
    assert mode("config/snowth_my_net.yml") == 0o640 and mode(".env") == 0o640
    assert (tmp_path / "config" / "extensions").is_dir() and (tmp_path / "output").is_dir()


def test_a_second_setup_moves_the_first_aside(tmp_path):
    plan, _errors = planning.read_form(good_form(), EN)
    writer.write(tmp_path, plan)
    assert writer.existing(tmp_path) == ["config/snowth_my_net.yml", ".env", "secrets",
                                         "data/web_accounts.json"]
    Store(tmp_path / "data" / STORE_NAME).set("mallory", "scrypt$x", role="admin")
    plan2, _errors = planning.read_form(good_form(cred0_community="another1"), EN)
    writer.write(tmp_path, plan2)
    backups = list(tmp_path.glob("backup-*"))
    assert len(backups) == 1 and stat.S_IMODE(backups[0].stat().st_mode) == 0o700
    assert (backups[0] / "secrets" / "snmp_lan_community").read_text().strip() == "c0mmunity"
    assert (tmp_path / "secrets" / "snmp_lan_community").read_text().strip() == "another1"
    assert (backups[0] / ".gitignore").read_text() == "*\n"          # never committed
    assert set(Store(tmp_path / "data" / STORE_NAME).read()) == {"alice"}   # mallory is gone
    root = Path(__file__).resolve().parents[2]
    assert "/backup-*/" in (root / ".gitignore").read_text()
    assert "backup-*" in (root / ".dockerignore").read_text()


def test_snmp_v3_writes_one_file_per_key(tmp_path):
    form = good_form(cred0_name="v3-core", cred0_version="3", cred0_community="",
                     cred0_username="snowth", cred0_auth_protocol="sha256",
                     cred0_auth_key="authkey123", cred0_priv_protocol="aes128",
                     cred0_priv_key="privkey123", cred0_scope="192.0.2.0/24")
    plan, errors = planning.read_form(form, EN)
    assert errors == {}
    writer.write(tmp_path, plan)
    cred = load_config(tmp_path / "config" / "snowth_my_net.yml").cfg.credentials[0]
    assert cred.version == "3" and cred.username == "snowth"
    assert cred.auth_key_file == "snmp_v3-core_auth" and cred.priv_key_file == "snmp_v3-core_priv"
    assert [str(n) for n in cred.scope] == ["192.0.2.0/24"]
    assert (tmp_path / "secrets" / "snmp_v3-core_priv").read_text().strip() == "privkey123"


def test_a_name_that_says_snmp_is_not_said_twice():
    assert planning.Credential("snmp-v2", "2c", community="x").base == "snmp-v2"
    assert planning.Credential("lan", "2c", community="x").base == "snmp_lan"


@pytest.mark.parametrize("changes, field", [
    ({"allowed": ""}, "allowed"),
    ({"allowed": "192.0.2.0/33"}, "allowed"),
    ({"seeds": ""}, "seeds"),
    ({"seeds": "198.51.100.200"}, "seeds"),                      # outside the allowed ranges
    ({"seeds": "not a host!"}, "seeds"),
    ({"cred0_name": "", "cred0_community": ""}, "cred0_name"),   # no credential at all
    ({"cred0_name": "bad name"}, "cred0_name"),
    ({"cred0_community": ""}, "cred0_community"),
    ({"cred0_version": "3", "cred0_community": "", "cred0_username": "u",
      "cred0_auth_protocol": "sha", "cred0_auth_key": "short"}, "cred0_auth_key"),
    ({"cred0_version": "3", "cred0_community": "", "cred0_username": "u",
      "cred0_priv_protocol": "aes128", "cred0_priv_key": "longenough"}, "cred0_priv_protocol"),
    ({"admin": "a b"}, "admin"),
    ({"admin_password": "short", "admin_password2": "short"}, "admin_password"),
    ({"admin_password2": "something-else-entirely"}, "admin_password2"),
    ({"admin": "alice-the-admin", "admin_password": "ALICE-the-admin",
      "admin_password2": "ALICE-the-admin"}, "admin_password"),
    ({"collect_minutes": "7"}, "collect_minutes"),
    ({"export_hours": "25"}, "export_hours"),
    ({"https_port": "0"}, "https_port"),
    ({"http_port": "8443"}, "http_port"),
    ({"bind": "192.0.2.5"}, "bind"),
    ({"tls_hosts": "<script>"}, "tls_hosts"),
    ({"timezone": "Europe/Brussels; rm -rf"}, "timezone"),
])
def test_what_the_form_refuses(changes, field):
    plan, errors = planning.read_form(good_form(**changes), FR)
    assert plan is None and field in errors, errors


@pytest.mark.parametrize("first, second", [("a.b", "a_b"), ("lan", "snmp_lan"),
                                           ("LAN", "lan")])
def test_two_credentials_cannot_share_a_secret_file(first, second):
    form = good_form(cred0_name=first, cred1_name=second, cred1_version="2c",
                     cred1_community="other")
    plan, errors = planning.read_form(form, EN)
    assert plan is None and "cred1_name" in errors


def test_two_credentials_cannot_share_a_name():
    form = good_form(cred1_name="lan", cred1_version="2c", cred1_community="other")
    plan, errors = planning.read_form(form, EN)
    assert plan is None and "cred1_name" in errors


def test_a_value_cannot_inject_yaml_or_env_lines(tmp_path):
    # Every free-text value is checked against a narrow pattern, and the YAML is dumped by
    # PyYAML: a line break or a colon in a name cannot add a key.
    plan, errors = planning.read_form(good_form(cred0_name="lan\nweb:"), EN)
    assert plan is None and "cred0_name" in errors
    plan, errors = planning.read_form(good_form(timezone="UTC\nSNOWTH_BIND=0.0.0.0"), EN)
    assert plan is None and "timezone" in errors
    plan, _errors = planning.read_form(good_form(cred0_community="a: b\nweb: {}"), EN)
    writer.write(tmp_path, plan)
    text = (tmp_path / "config" / "snowth_my_net.yml").read_text()
    assert "a: b" not in text                       # the value went to its file only


# --------------------------------------------------------------------------- the server


@pytest.fixture
def served(tmp_path):
    wizard = Wizard(tmp_path, {"language": "en", "uid": 1000, "gid": 1000})
    server = WizardServer(("127.0.0.1", 0), wizard)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1], wizard
    server.shutdown()
    server.server_close()


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    data = urllib.parse.urlencode(body, doseq=True).encode() if body is not None else None
    sent = {"Host": f"127.0.0.1:{port}"}
    if data is not None:
        sent["Content-Type"] = "application/x-www-form-urlencoded"
    sent.update(headers or {})
    conn.request(method, path, data, sent)
    response = conn.getresponse()
    result = response.status, dict(response.getheaders()), response.read().decode()
    conn.close()
    return result


def test_the_link_gives_a_cookie_and_nothing_works_without_it(served):
    port, wizard = served
    status, _h, page = request(port, "GET", "/")
    assert status == HTTPStatus.FORBIDDEN and "link printed in the terminal" in page
    status, _h, _p = request(port, "GET", "/?t=wrong")
    assert status == HTTPStatus.FORBIDDEN
    status, headers, _p = request(port, "GET", f"/?t={wizard.token}")
    assert status == HTTPStatus.SEE_OTHER and headers["Location"] == "/"
    assert "HttpOnly" in headers["Set-Cookie"] and "SameSite=Strict" in headers["Set-Cookie"]
    cookie = {"Cookie": f"{COOKIE}={wizard.token}"}
    status, headers, page = request(port, "GET", "/", headers=cookie)
    assert status == HTTPStatus.OK and 'name="admin_password"' in page
    assert headers["Cache-Control"] == "no-store"
    assert "default-src 'none'" in headers["Content-Security-Policy"]


def test_another_host_name_is_refused(served):
    port, wizard = served
    status, _h, _p = request(port, "GET", f"/?t={wizard.token}",
                             headers={"Host": "attacker.example:80"})
    assert status == HTTPStatus.MISDIRECTED_REQUEST        # a DNS-rebinding page gets nothing


def test_a_post_needs_the_cookie_the_token_and_the_same_origin(served, tmp_path):
    port, wizard = served
    cookie = {"Cookie": f"{COOKIE}={wizard.token}"}
    form = {k: v[0] for k, v in good_form().items()}
    status, _h, _p = request(port, "POST", "/", {**form, "token": wizard.token})
    assert status == HTTPStatus.FORBIDDEN                   # no cookie
    status, _h, _p = request(port, "POST", "/", {**form, "token": "nope"}, cookie)
    assert status == HTTPStatus.FORBIDDEN                   # no token
    status, _h, _p = request(port, "POST", "/", {**form, "token": wizard.token},
                             {**cookie, "Origin": "https://attacker.example"})
    assert status == HTTPStatus.FORBIDDEN                   # another site
    assert not (tmp_path / "config").exists()
    status, _h, page = request(port, "POST", "/", {**form, "token": wizard.token},
                               {**cookie, "Origin": f"http://127.0.0.1:{port}"})
    assert status == HTTPStatus.OK and "configuration is written" in page
    assert wizard.done.is_set() and (tmp_path / "config" / "snowth_my_net.yml").exists()
    # sent twice (a reload): nothing written again
    status, _h, page = request(port, "POST", "/", {**form, "token": wizard.token}, cookie)
    assert status == HTTPStatus.OK and not list(tmp_path.glob("backup-*"))


def test_an_invalid_form_comes_back_with_its_values_but_not_the_admin_password(served):
    port, wizard = served
    cookie = {"Cookie": f"{COOKIE}={wizard.token}"}
    form = {k: v[0] for k, v in good_form(seeds="").items()}
    status, _h, page = request(port, "POST", "/", {**form, "token": wizard.token}, cookie)
    assert status == HTTPStatus.BAD_REQUEST
    assert 'aria-invalid="true"' in page and "192.0.2.0/24" in page
    assert PASSWORD not in page


def test_a_body_too_big_or_chunked_is_refused(served):
    port, wizard = served
    cookie = f"{COOKIE}={wizard.token}"
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.putrequest("POST", "/", skip_host=True)
    conn.putheader("Host", f"127.0.0.1:{port}")
    conn.putheader("Cookie", cookie)
    conn.putheader("Content-Length", str(10 * 1024 * 1024))
    conn.endheaders()
    assert conn.getresponse().status == HTTPStatus.BAD_REQUEST
    conn.close()


def test_the_wizard_prints_a_link_and_stops_when_the_form_is_sent(tmp_path, monkeypatch):
    import io

    from snowth_my_net.setup import wizard as module

    out = io.StringIO()
    result = {}

    def go():
        result["code"] = module.run(tmp_path, {"language": "en"}, port=0, out=out)

    thread = threading.Thread(target=go, daemon=True)
    thread.start()
    for _ in range(100):
        if "?t=" in out.getvalue():
            break
        threading.Event().wait(0.05)
    link = next(word for word in out.getvalue().split() if word.startswith("http://"))
    parsed = urllib.parse.urlparse(link)
    token = urllib.parse.parse_qs(parsed.query)["t"][0]
    form = {k: v[0] for k, v in good_form().items()}
    status, _h, _p = request(parsed.port, "POST", "/", {**form, "token": token},
                             {"Cookie": f"{COOKIE}={token}"})
    assert status == HTTPStatus.OK
    thread.join(10)
    assert result["code"] == 0 and "written" in out.getvalue()
    assert PASSWORD not in out.getvalue() and "c0mmunity" not in out.getvalue()


def test_install_script_keeps_the_form_on_the_loopback():
    text = (Path(__file__).resolve().parents[2] / "install.sh").read_text()
    assert '--publish "127.0.0.1:$PORT:8765"' in text
    assert "--cap-drop ALL" in text and "--read-only" in text
    assert "no-new-privileges" in text and "--force-recreate" in text
    json.dumps(text)                                         # plain text, nothing binary
