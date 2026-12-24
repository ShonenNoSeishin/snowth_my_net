"""The Accounts page: an admin makes, resets and removes web accounts without editing a file."""

from __future__ import annotations

import re
import urllib.error
import urllib.parse
from http import HTTPStatus

import pytest

from snowth_my_net.web.accounts import STORE_NAME, Store, valid_name
from tests.unit import test_web_roles
from tests.unit.test_cov_web_auth import PASSWORD, browser, sign_in
from tests.unit.test_web_roles import as_user, status_of

site_with_roles = test_web_roles.roles_site          # the fixture, under a name of its own
ONCE = re.compile(r'<code class="once">([^<]+)</code>')


def post(opener, url, data):
    try:
        with opener.open(url, urllib.parse.urlencode(data).encode()) as response:
            return response.status, response.read().decode(), response.url
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(), url


def unlocked_admin(base):
    admin = as_user(base, "admin")
    admin.open(base + "/?lang=en").read()                   # the messages below are English
    status, _page, url = post(admin, base + "/confirm",
                              {"password": PASSWORD, "next": "/accounts"})
    assert status == HTTPStatus.OK and url.endswith("/accounts")
    return admin


def create(admin, base, name, role="viewer"):
    status, page, _url = post(admin, base + "/accounts", {"do": "add", "name": name, "role": role})
    found = ONCE.search(page)
    return status, page, found.group(1) if found else None


def test_names_are_plain():
    assert valid_name("alice") and valid_name("j.doe@site") and valid_name("a-1_b")
    for bad in ("", " alice", "a b", "<b>", "-x", "x" * 65, "é"):
        assert not valid_name(bad), bad


def test_the_page_asks_for_the_password_again_and_is_admin_only(site_with_roles):
    base, _site = site_with_roles
    admin = as_user(base, "admin")
    with admin.open(base + "/accounts") as response:
        page = response.read().decode()
    assert 'name="next" value="/accounts"' in page and 'name="do"' not in page
    with admin.open(base + "/") as response:
        assert 'href="/accounts"' in response.read().decode()
    for role in ("viewer", "operator"):
        other = as_user(base, role)
        assert status_of(other, base + "/accounts") == HTTPStatus.FORBIDDEN
        assert status_of(other, base + "/accounts",
                         {"do": "add", "name": "x", "role": "admin"}) == HTTPStatus.FORBIDDEN
    # not unlocked yet: a change is sent back to the password prompt
    _status, page, _url = post(admin, base + "/accounts", {"do": "add", "name": "x",
                                                          "role": "admin"})
    assert 'action="/confirm"' in page
    assert "x" not in Store(_site.loaded.paths.state_dir / STORE_NAME).read()


def test_a_created_account_signs_in_once_then_chooses_its_password(site_with_roles):
    base, site = site_with_roles
    admin = unlocked_admin(base)
    status, page, once = create(admin, base, "bob", "operator")
    assert status == HTTPStatus.OK and once and "bob" in page
    stored = Store(site.loaded.paths.state_dir / STORE_NAME).read()["bob"]
    assert stored.role == "operator" and stored.must_change and once not in stored.hash
    bob, _jar = browser()
    with sign_in(bob, base, user="bob", password=once) as response:
        assert response.url.endswith("/password")
    status, _page, url = post(bob, base + "/password",
                              {"current": once, "new": "bob-a-choisi-1", "again": "bob-a-choisi-1"})
    assert url.endswith("/") and status == HTTPStatus.OK
    assert status_of(bob, base + "/import") == HTTPStatus.OK          # operator
    assert status_of(bob, base + "/snmp") == HTTPStatus.FORBIDDEN
    # the page shows the account, its role and that its password is chosen
    with admin.open(base + "/accounts") as response:
        page = response.read().decode()
    assert "bob" in page and "chosen by its owner" in page and once not in page


def test_role_reset_and_removal_take_effect_at_once(site_with_roles):
    base, _site = site_with_roles
    admin = unlocked_admin(base)
    _status, _page, once = create(admin, base, "carol", "viewer")
    carol, _jar = browser()
    with sign_in(carol, base, user="carol", password=once):
        pass
    post(carol, base + "/password", {"current": once, "new": "carol-pass-1", "again":
                                     "carol-pass-1"})
    assert status_of(carol, base + "/import") == HTTPStatus.FORBIDDEN
    status, page, _url = post(admin, base + "/accounts",
                              {"do": "role", "name": "carol", "role": "operator"})
    assert status == HTTPStatus.OK and "operator" in page
    assert status_of(carol, base + "/import") == HTTPStatus.OK         # no new sign-in needed
    status, page, _url = post(admin, base + "/accounts", {"do": "reset", "name": "carol"})
    again = ONCE.search(page).group(1)
    assert status == HTTPStatus.OK and again != once
    with carol.open(base + "/nodes") as response:                       # session closed
        assert "/login" in response.url
    with sign_in(carol, base, user="carol", password=again) as response:
        assert response.url.endswith("/password")
    status, _page, _url = post(admin, base + "/accounts", {"do": "remove", "name": "carol"})
    assert status == HTTPStatus.OK
    with carol.open(base + "/nodes") as response:
        assert "/login" in response.url
    with pytest.raises(urllib.error.HTTPError) as refused:              # gone
        sign_in(carol, base, user="carol", password=again)
    assert refused.value.code == HTTPStatus.UNAUTHORIZED


@pytest.mark.parametrize("form, expected", [
    ({"do": "add", "name": "a b", "role": "viewer"}, "not a usable name"),
    ({"do": "add", "name": "<script>", "role": "viewer"}, "not a usable name"),
    ({"do": "add", "name": "eve", "role": "root"}, "Unknown role"),
    ({"do": "add", "name": "viewer", "role": "admin"}, "already exists"),   # a configured one
    ({"do": "remove", "name": "viewer"}, "declared in the configuration"),
    ({"do": "role", "name": "viewer", "role": "admin"}, "declared in the configuration"),
    ({"do": "remove", "name": "admin"}, "Not on your own account"),
    ({"do": "reset", "name": "admin"}, "Not on your own account"),
    ({"do": "remove", "name": "ghost"}, "No account named"),
    ({"do": "reset", "name": "operator"}, "hash file"),            # password_file account
])
def test_what_the_page_refuses(site_with_roles, form, expected):
    base, site = site_with_roles
    admin = unlocked_admin(base)
    status, page, _url = post(admin, base + "/accounts", form)
    assert status in (HTTPStatus.BAD_REQUEST, HTTPStatus.NOT_FOUND)
    assert expected in page
    assert "&lt;script&gt;" in page or "<script>" not in page.split("</header>", 1)[1]
    assert set(Store(site.loaded.paths.state_dir / STORE_NAME).read()) <= {"admin"}


def test_a_page_account_is_ignored_once_the_configuration_has_none(site_with_roles):
    base, site = site_with_roles
    admin = unlocked_admin(base)
    create(admin, base, "dave", "admin")
    assert "dave" in site.made()
    site.names, site.roles = [], {}
    assert site.made() == {} and site.account_of("dave") is None and not site.guarded


def test_web_passwd_reaches_a_page_account(site_with_roles, monkeypatch):
    from snowth_my_net import cli
    from snowth_my_net.web.auth import verify_password

    base, site = site_with_roles
    admin = unlocked_admin(base)
    create(admin, base, "erin", "viewer")
    monkeypatch.setattr(cli, "_ask_password", lambda: "erin-new-pass")
    assert cli._set_web_password(site.loaded, "erin") == 0
    account = Store(site.loaded.paths.state_dir / STORE_NAME).read()["erin"]
    assert verify_password("erin-new-pass", account.hash) and account.role == "viewer"
    assert not account.must_change
