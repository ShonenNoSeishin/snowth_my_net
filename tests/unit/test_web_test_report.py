"""What a browser test of the interface found: words left in English, a run said partial that
had failed, addresses sorted as text, a page that answered a reload by doing it again."""

from __future__ import annotations

import json
import subprocess
import urllib.parse
from http import HTTPStatus

import pytest

from snowth_my_net.config.manual import ManualError
from snowth_my_net.i18n import Translator
from snowth_my_net.snmp.credentials import NEIGHBOR_ONLY_SCOPED
from snowth_my_net.web import jobs, snmp
from snowth_my_net.web.reasons import say
from snowth_my_net.web.server import address_order
from tests.unit import test_web_roles
from tests.unit.test_cov_web_auth import PASSWORD, browser, sign_in
from tests.unit.test_cov_web_snmp import managed, writing
from tests.unit.test_web_accounts_page import ONCE, post, unlocked_admin

site_with_roles = test_web_roles.roles_site          # the fixture, under a name of its own
FR = Translator("fr")
EN = Translator("en")


@pytest.mark.parametrize("stored, expected", [
    (NEIGHBOR_ONLY_SCOPED, "adresse apprise d'un voisin"),
    ("no answer (public: timeout; v3user: timeout)",
     "pas de réponse (public: délai dépassé; v3user: délai dépassé)"),
    ("no answer (no credential in scope for this address)",
     "pas de réponse (aucun identifiant dont la portée couvre cette adresse)"),
    ("it announces no management address", "aucune adresse d'administration"),
    ("capabilities phone,station: a phone, a station or an endpoint is never polled",
     "capacités phone, poste : un téléphone"),
    ("outside discovery.allowed; excluded", "hors des plages autorisées; exclue"),
])
def test_the_reasons_read_in_french(stored, expected):
    assert expected in say(stored, FR)
    assert say(stored, EN) == stored                  # English is the stored text itself


def test_an_unknown_reason_is_shown_as_it_is():
    assert say("internal error: boom", FR) == "internal error: boom"
    assert say("", FR) == ""


def test_the_snmp_input_is_refused_in_the_readers_words():
    with pytest.raises(ManualError, match="n'est pas une adresse IP"):
        snmp.expand_addresses("abc", FR)
    with pytest.raises(ManualError, match="au plus 256 adresses"):
        snmp.expand_addresses("192.0.2.0/16", FR)
    with pytest.raises(ManualError, match="is not an IP address"):
        snmp.expand_addresses("abc")                  # the CLI and the tests: English


def test_the_snmp_page_refuses_in_french_and_sorts_addresses_as_numbers(tmp_path):
    site = managed(tmp_path)
    _status, _type, body = site.manage_snmp({"do": ["add"], "address": ["abc"]}, "alice", FR)
    assert "« abc » n&#x27;est pas une adresse IP" in body.decode()
    repo = writing(site)
    try:
        for host in ("192.168.254.157", "192.168.1.20", "192.168.3.4", "10.0.0.9"):
            repo.ensure_target(host, "manual", 0, 1_800_000_000)
    finally:
        repo.conn.close()
    page = site.snmp_page(FR).decode()
    order = [page.index(f"<td>{host}</td>") for host in
             ("10.0.0.9", "192.168.1.20", "192.168.3.4", "192.168.254.157")]
    assert order == sorted(order)
    assert address_order("192.168.3.4") < address_order("192.168.254.157")
    assert address_order("2001:db8::1") > address_order("192.168.1.1")


def done(payload: dict, code: int = 1) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, json.dumps(payload), "")


def test_a_collect_where_nothing_answered_is_failed_not_partial():
    report = done({"stats": {"devices": 2, "reachable": 0}, "errors": []})
    job = jobs.Job("collect", "alice", 0.0, finished_at=3.0, exit_code=1)
    job.said, job.outcome = jobs.phrase("collect", report), jobs.outcome("collect", report)
    assert job.status == "failed"
    assert job.text(FR) == "aucun des 2 équipement(s) n'a répondu"
    assert job.text(EN) == "none of the 2 device(s) answered"
    some = done({"stats": {"devices": 2, "reachable": 1}})
    assert jobs.outcome("collect", some) == "" and jobs.outcome("export", report) == ""


def test_the_runs_table_and_the_refusal_page_are_translated(site_with_roles):
    base, site = site_with_roles
    from snowth_my_net.web import pages

    repo = site.state()
    try:
        table = pages.runs(repo, FR)
    finally:
        repo.conn.close()
    shown = {row[4].text for row in table.rows}
    assert shown <= {"terminé", "partiel", "échec", "en cours"}
    viewer, _jar = browser()
    with sign_in(viewer, base, user="viewer"):
        pass
    try:
        viewer.open(base + "/import")
    except urllib.error.HTTPError as refused:
        page = refused.read().decode()
    assert "le rôle lecteur" in page and "le rôle viewer" not in page


def test_a_reload_after_a_new_password_shows_nothing_new(site_with_roles):
    base, site = site_with_roles
    admin = unlocked_admin(base)
    status, page, url = post(admin, base + "/accounts", {"do": "add", "name": "fred",
                                                         "role": "viewer"})
    assert status == HTTPStatus.OK and url.endswith("/accounts")    # through a redirect
    once = ONCE.search(page).group(1)
    with admin.open(base + "/accounts") as response:               # F5: a plain GET
        again = response.read().decode()
    assert once not in again and ONCE.search(again) is None
    assert len([n for n in site.store.read() if n == "fred"]) == 1


def test_a_refused_login_keeps_the_name_and_says_it_aloud(site_with_roles):
    base, _site = site_with_roles
    opener, _jar = browser()
    data = urllib.parse.urlencode({"user": "admin", "password": "nope", "next": "/"})
    try:
        opener.open(base + "/login", data.encode())
    except urllib.error.HTTPError as refused:
        page = refused.read().decode()
    assert 'value="admin"' in page and 'role="alert"' in page
    assert PASSWORD not in page


def test_the_stylesheet_and_scripts_are_kept_but_pages_never(site_with_roles):
    from snowth_my_net.web.server import ASSET_VERSION

    base, _site = site_with_roles
    opener, _jar = browser()
    with sign_in(opener, base, user="viewer") as response:
        page = response.read().decode()
        assert response.headers["Cache-Control"] == "no-store"
    assert f"/static/style.css?v={ASSET_VERSION}" in page
    assert f"/static/app.js?v={ASSET_VERSION}" in page
    with opener.open(f"{base}/static/style.css?v={ASSET_VERSION}") as response:
        assert "immutable" in response.headers["Cache-Control"]
    with opener.open(base + "/files") as response:
        assert response.headers["Cache-Control"] == "no-store"
