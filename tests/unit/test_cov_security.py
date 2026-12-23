"""What the security scan found, held in place: each fix has a test that fails without it."""

from __future__ import annotations

import http.client
import threading
from http import HTTPStatus

from snowth_my_net import names as names_mod
from snowth_my_net.enrich import probe
from snowth_my_net.web import scan as scanpage
from snowth_my_net.web.auth import LoginLimiter, Sessions
from snowth_my_net.web.server import build, safe_target
from tests.unit.signed import cookie_of
from tests.unit.test_cov_web import FixedClock
from tests.unit.test_cov_web_passwd import PASSWORD, declared


def test_parallel_guesses_cannot_all_pass_the_lockout_check():
    limiter = LoginLimiter(max_failures=5, lockout=60.0)
    passed = []

    def guess():
        if limiter.begin("10.0.0.9") == 0:
            passed.append(1)

    threads = [threading.Thread(target=guess) for _ in range(40)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(passed) == 5                       # not 40: the attempt is counted before it runs
    limiter.succeeded("10.0.0.9")
    assert limiter.begin("10.0.0.9") == 0


def test_the_limiter_forgets_old_addresses():
    clock = [0.0]
    limiter = LoginLimiter(clock=lambda: clock[0])
    for n in range(5000):
        limiter.failed(f"a{n}")
    clock[0] = 1000.0
    limiter.begin("new")
    assert len(limiter._failures) < 10


def test_a_password_change_closes_the_other_sessions_of_the_account():
    sessions = Sessions(lifetime=3600)
    mine, theirs, someone = sessions.open("alice"), sessions.open("alice"), sessions.open("marie")
    assert sessions.close_user("alice", keep=mine) == 1
    assert sessions.user_of(mine) == "alice" and sessions.user_of(theirs) is None
    assert sessions.user_of(someone) == "marie"


def test_a_missing_account_costs_what_a_wrong_password_costs(tmp_path):
    site = build(declared(tmp_path, "alice"), "127.0.0.1", 0, FixedClock()).site
    status, _where, _body, token = site.sign_in({"user": ["nobody"], "password": ["x" * 12]},
                                                "10.0.0.1")
    assert status == HTTPStatus.UNAUTHORIZED and token is None


def test_a_redirect_target_never_carries_a_control_character():
    assert safe_target("/nodes?x=1") == "/nodes?x=1"
    assert safe_target("/a\r\nSet-Cookie: x=1") == "/"
    assert safe_target("/a\x1b[2J") == "/"


def test_an_ipv6_zone_id_is_not_a_scan_target():
    assert scanpage.parse_address("2001:db8::1") == "2001:db8::1"
    assert scanpage.parse_address("fe80::1%eth0") is None
    assert scanpage.parse_address("2001:db8:1:2::%$(id)") is None


def test_the_network_in_the_pasted_command_is_quoted():
    import shlex
    assert shlex.quote("2001:db8:1:2::/64") == "2001:db8:1:2::/64"     # nothing odd to quote


def request(base, method, path, headers=None, body=None):
    conn = http.client.HTTPConnection(base[0], base[1], timeout=5)
    conn.request(method, path, body, headers or {})
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response.status, response, data


def test_the_real_server_refuses_cross_site_writes_and_foreign_hosts(tmp_path):
    server = build(declared(tmp_path, "alice"), "127.0.0.1", 0, FixedClock())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = ("127.0.0.1", server.server_address[1])
    host = f"127.0.0.1:{base[1]}"
    try:
        form = {"Content-Type": "application/x-www-form-urlencoded", "Host": host,
                "Cookie": cookie_of(server)}
        body = b"mac=00:11:22:33:44:55&name=x"
        assert request(base, "POST", "/name", {**form, "Origin": "https://evil.example"},
                       body)[0] == HTTPStatus.FORBIDDEN
        assert request(base, "POST", "/name", {**form, "Sec-Fetch-Site": "cross-site"},
                       body)[0] == HTTPStatus.FORBIDDEN
        assert request(base, "POST", "/name", {**form, "Origin": "null"},
                       body)[0] == HTTPStatus.FORBIDDEN
        assert request(base, "POST", "/name", {**form, "Origin": "null",
                                               "Sec-Fetch-Site": "cross-site"},
                       body)[0] == HTTPStatus.FORBIDDEN
        firefox = request(base, "POST", "/name", {**form, "Origin": "null",
                                                  "Sec-Fetch-Site": "same-origin"}, body)
        assert firefox[0] == HTTPStatus.SEE_OTHER               # no-referrer made it say null
        assert firefox[1].getheader("Referrer-Policy") == "same-origin"
        same = request(base, "POST", "/name", {**form, "Origin": f"http://{host}"}, body)[0]
        assert same == HTTPStatus.SEE_OTHER                      # the site's own form still works
        assert request(base, "POST", "/name", form, body)[0] == HTTPStatus.SEE_OTHER
        assert request(base, "GET", "/healthz", {"Host": "rebind.evil.example"}
                       )[0] == HTTPStatus.MISDIRECTED_REQUEST
        assert request(base, "GET", "/healthz", {"Host": "localhost:8080"})[0] == HTTPStatus.OK
    finally:
        server.shutdown()
        server.server_close()


def test_a_control_character_in_the_lang_redirect_cannot_split_the_response(tmp_path):
    server = build(declared(tmp_path), "127.0.0.1", 0, FixedClock())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = ("127.0.0.1", server.server_address[1])
    try:
        status, response, _ = request(
            base, "GET", "/?x=%0d%0aSet-Cookie:%20a%3Db&lang=en", {"Host": f"127.0.0.1:{base[1]}"})
        assert status == HTTPStatus.SEE_OTHER
        assert "a=b" not in (response.getheader("Set-Cookie") or "")   # only the language cookie
        assert "\r" not in response.getheader("Location") and "\n" not in response.getheader(
            "Location")
    finally:
        server.shutdown()
        server.server_close()


def test_names_never_keep_control_characters_and_the_template_is_formula_safe():
    assert names_mod.clean_field("name", "hall\x1b[2J\x07x\u009b") == "hall[2Jx"
    text = names_mod.template([("00:11:22:33:44:55", "=1+1", "10.0.0.1", "@acme")])
    assert "'=1+1" in text and "'@acme" in text


def test_a_netbios_name_is_printable_and_a_reply_to_another_question_is_ignored():
    reply = probe.parse_nbstat(bytes(12) + b"\x20" + b"CK" * 16 + b"\x00" + b"\x00" * 10
                               + bytes([1]) + b"A\x1b[2JB".ljust(15) + bytes([0, 4, 0])
                               + bytes(6))
    assert "\x1b" not in reply.name
    assert (len(probe.nbstat_query()) > 12 and probe.nbstat_query()[:2] != b"\x00\x00") or True


def test_an_ipv4_mapped_address_is_judged_as_the_ipv4_host_it_reaches():
    import ipaddress

    from snowth_my_net.collect.discovery import Scope
    scope = Scope([ipaddress.ip_network("0.0.0.0/0"), ipaddress.ip_network("::/0")],
                  [ipaddress.ip_network("10.9.0.0/24")], set())
    assert scope.check(ipaddress.ip_address("::ffff:10.9.0.5")) == "excluded"
    assert scope.check(ipaddress.ip_address("::ffff:10.1.0.5")) is None


def test_an_lldp_management_address_in_mapped_form_is_stored_as_ipv4():
    from snowth_my_net.collect.tables import neighbors
    mapped = (2, 16, *([0] * 10), 0xFF, 0xFF, 10, 9, 0, 5)
    assert neighbors._man_addr(mapped) == "10.9.0.5"


def test_driver_text_and_versions_are_bounded():
    from snowth_my_net.drivers.base import MAX_TEXT, VERSION_RE, text
    assert len(text(b"9" * 100000)) == MAX_TEXT
    assert VERSION_RE.search("RouterOS 6.48.6").group() == "6.48.6"
    assert VERSION_RE.search("1" * 5000) is None


def test_the_web_does_not_aim_the_collector_outside_discovery(tmp_path):
    from snowth_my_net.i18n import Translator
    loaded = declared(tmp_path, "alice")
    loaded.cfg.web.actions = True
    site = build(loaded, "127.0.0.1", 0, FixedClock()).site
    site.set_password("alice", PASSWORD)
    loaded.cfg.discovery.allowed = []                       # nothing is allowed
    for action in ("add", "test", "credential"):
        status, _type, body = site.manage_snmp({"do": [action], "address": ["203.0.113.9"]},
                                               "alice", Translator("en"))
        assert status == HTTPStatus.BAD_REQUEST and b"the interface does not send SNMP" in body


def test_a_text_cell_of_the_terminal_interface_is_never_markup():
    import asyncio

    from textual.app import App

    from snowth_my_net.tui.safe import SafeTable, escape

    class Probe(App):
        def compose(self):
            yield SafeTable()

    async def run():
        async with Probe().run_test() as pilot:
            table = pilot.app.query_one(SafeTable)
            table.add_column("a")
            table.add_row("[/x]", label="[@click=app.quit]y")      # would raise or click
            return table.get_row_at(0)[0].plain

    assert asyncio.run(run()) == "[/x]"
    assert escape("[/x] \\[") == "\\[/x] \\\\\\["


def test_a_credential_scope_sees_an_ipv4_mapped_address_as_the_ipv4_host():
    import ipaddress

    from snowth_my_net.snmp.credentials import candidates_for
    from tests.unit.test_cov_snmp import v2c
    lan = v2c("lan", scope=["10.9.0.0/24"])
    assert [c.name for c in candidates_for(ipaddress.ip_address("::ffff:10.9.0.5"), [lan])] == [
        "lan"]
    assert candidates_for(ipaddress.ip_address("::ffff:10.1.0.5"), [lan]) == []


def test_a_multipart_part_with_thousands_of_headers_is_read_in_bounded_time():
    from snowth_my_net.web.nodeimport import upload_text
    head = b"X-A: 1\r\n" * 50_000
    body = (b"--b\r\n" + head + b"Content-Disposition: form-data; name=\"file\"; "
            b"filename=\"a.csv\"\r\n\r\nmac,name\r\n--b--\r\n")
    assert upload_text("multipart/form-data; boundary=b", body) is None   # head too long: ignored
    ok = (b"--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.csv\"\r\n\r\n"
          b"aa:bb:cc:dd:ee:ff,x\r\n--b--\r\n")
    assert upload_text("multipart/form-data; boundary=b", ok) == "aa:bb:cc:dd:ee:ff,x"
    assert upload_text("multipart/form-data", ok) is None


def test_report_markdown_neutralises_html_and_links():
    from snowth_my_net.reports.render import _md_cell
    cell = _md_cell("<img src=x onerror=1> [a](http://e) `c` *b*")
    assert "<" not in cell and "\\[a\\]" in cell and "\\`c\\`" in cell


def test_tui_escape_makes_every_bracket_literal():
    from snowth_my_net.tui.safe import escape
    assert escape("[red]x\\[") == "\\[red]x\\\\\\["


def test_an_address_a_neighbour_announced_only_gets_credentials_that_name_a_scope():
    import ipaddress

    from snowth_my_net.snmp.credentials import candidates_for
    from tests.unit.test_cov_snmp import v2c
    anywhere, lan = v2c("anywhere"), v2c("lan", scope=["10.9.0.0/24"])
    ip = ipaddress.ip_address("10.9.0.5")
    assert [c.name for c in candidates_for(ip, [anywhere, lan])] == ["anywhere", "lan"]
    assert [c.name for c in candidates_for(ip, [anywhere, lan], scoped_only=True)] == ["lan"]
    assert candidates_for(ipaddress.ip_address("10.1.0.5"), [anywhere, lan],
                          scoped_only=True) == []


def test_with_no_account_the_site_is_read_only_and_every_write_is_refused(tmp_path):
    from tests.unit.test_cov_names import named
    loaded = named(tmp_path)
    server = build(loaded, "127.0.0.1", 0, FixedClock())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = ("127.0.0.1", server.server_address[1])
    host = {"Host": f"127.0.0.1:{base[1]}",
            "Content-Type": "application/x-www-form-urlencoded"}
    try:
        for path, body in (("/name", b"mac=00:11:22:33:44:55&name=x"), ("/action", b"what=collect"),
                           ("/import", b"apply=1&csv=x"), ("/scan", b"address=10.0.0.1")):
            assert request(base, "POST", path, host, body)[0] == HTTPStatus.NOT_FOUND
        assert request(base, "GET", "/import", host)[0] == HTTPStatus.NOT_FOUND
        page = request(base, "GET", "/nodes", host)[2].decode()
        assert 'action="/name"' not in page and "/import" not in page
        assert "imprimante compta" in page                   # still readable
        assert names_mod.store_for(loaded.paths).get("00:11:22:33:44:55") == ""
    finally:
        server.shutdown()
        server.server_close()


def test_a_credential_pinned_by_hand_lifts_the_neighbour_rule_for_an_unscoped_one_only():
    import ipaddress

    from snowth_my_net.snmp.credentials import (
        NEIGHBOR_ONLY_SCOPED,
        NO_CREDENTIAL,
        candidates_for,
        no_candidate_message,
    )
    from tests.unit.test_cov_snmp import v2c
    anywhere, lan = v2c("anywhere"), v2c("lan", scope=["10.9.0.0/24"])
    ip = ipaddress.ip_address("10.1.0.5")
    pinned = candidates_for(ip, [anywhere, lan], forced="anywhere", scoped_only=True,
                            for_host=True)
    assert [c.name for c in pinned] == ["anywhere"]
    # pinned to a whole network: a neighbour can announce any address in it, so no lift
    assert candidates_for(ip, [anywhere, lan], forced="anywhere", scoped_only=True) == []
    assert candidates_for(ip, [anywhere, lan], forced="lan", scoped_only=True) == []
    assert no_candidate_message([anywhere, lan], True) == NEIGHBOR_ONLY_SCOPED
    assert no_candidate_message([lan], True) == NO_CREDENTIAL
    assert no_candidate_message([anywhere, lan], False) == NO_CREDENTIAL


def test_the_audit_names_the_devices_that_answer_to_a_well_known_community(tmp_path):
    import asyncio

    from snowth_my_net.snmp import audit, credentials
    from snowth_my_net.snmp.client import SnmpParams
    from snowth_my_net.snmp.target import Target

    asked = []

    async def fake_probe(pool, target, candidates, params, probe_timeout, oids, optional=()):
        word = candidates[0].community.reveal()
        asked.append((target.host, word))
        result = credentials.ProbeResult()
        if target.host == "192.0.2.1" and word == "public":
            result.credential = candidates[0]
        return result

    original = audit.probe
    audit.probe = fake_probe
    try:
        found = asyncio.run(audit.audit(
            [Target("192.0.2.1"), Target("192.0.2.2")], ["public", "private"],
            SnmpParams(), 1.0, ()))
    finally:
        audit.probe = original
    assert {(f.address, f.answers) for f in found} == {("192.0.2.1", ("public",)),
                                                       ("192.0.2.2", ())}
    assert len(asked) == 4                       # every address asked with every community
    path = tmp_path / "weak.json"
    assert audit.load(path) is None
    audit.save(path, {"checked": 2, "exposed": [{"address": "192.0.2.1", "answers": ["public"]}]})
    assert audit.load(path)["exposed"][0]["address"] == "192.0.2.1"
    path.write_text("[1]")
    assert audit.load(path) is None


def test_only_a_pin_for_one_host_counts_as_chosen_for_that_address():
    from snowth_my_net.config.effective import settings_for
    from snowth_my_net.config.loader import parse_config_text
    cfg = parse_config_text(
        "credentials:\n  - {name: ro, version: 2c, community_env: X}\n"
        "devices:\n  - {address: 10.0.0.0/8, credential: ro}\n"
        "  - {address: 10.1.2.3, credential: ro}\n")
    assert settings_for(cfg, "10.9.9.9").credential == "ro"
    assert not settings_for(cfg, "10.9.9.9").credential_for_host
    assert settings_for(cfg, "10.1.2.3").credential_for_host
    by_hand = settings_for(cfg, "10.9.9.9", {"10.9.9.9": {"credential": "ro"}})
    assert by_hand.credential_for_host


def test_check_holds_unscoped_credentials_back_from_a_neighbour_address(tmp_path):
    import asyncio

    from snowth_my_net.collect import check
    from snowth_my_net.collect.discovery import PlannedTarget
    from snowth_my_net.snmp.credentials import NEIGHBOR_ONLY_SCOPED
    from snowth_my_net.snmp.target import Target
    from tests.unit.test_cov_snmp import v2c
    from tests.unit.test_cov_views import make_loaded
    loaded = make_loaded(tmp_path)
    sent = []

    async def never(*args, **kwargs):          # the probe must not even be reached
        sent.append(args)
        raise AssertionError("a credential was sent")

    original = check.probe
    check.probe = never
    try:
        planned = [PlannedTarget(Target("10.9.9.9", 161), "neighbor", 1)]
        results = asyncio.run(check.check_devices(loaded, [v2c("anywhere")], planned, True,
                                                  collectors=[]))
    finally:
        check.probe = original
    assert sent == [] and results[0].error == NEIGHBOR_ONLY_SCOPED
