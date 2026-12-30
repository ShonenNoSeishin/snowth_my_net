"""SNMP credentials made or changed in the interface."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

import pytest

from snowth_my_net.config import credential_store as store
from snowth_my_net.web.auth import COOKIE
from tests.unit.test_cov_web_snmp import (  # noqa: F401
    COMMUNITY,
    confirmed,
    managed,
    running,
    signed_in,
)

NEW = "a-brand-new-community"


def post(site, **form):
    return site.manage_snmp({k: [v] for k, v in form.items()}, "alice", site.t)


def values(loaded) -> dict:
    return {c.name: c for c in loaded.resolve_credentials()[0]}


def test_a_changed_community_is_used_and_the_file_comes_back(tmp_path):
    loaded = managed(tmp_path).loaded
    store.save(loaded, False, "office", "2c", "192.0.2.7/24", {"community": NEW})
    found = values(loaded)
    assert found["office"].community.reveal() == NEW and list(found) == ["office", "legacy"]
    assert [str(n) for n in found["office"].cfg.scope] == ["192.0.2.0/24"]
    assert found["legacy"].community.reveal() == COMMUNITY
    assert store.origin(loaded, "office") == "changed"
    assert (loaded.paths.secrets_dir / "community_office").read_text() == COMMUNITY
    secret = loaded.paths.state_dir / store.SECRETS_DIR / "office.community"
    assert secret.stat().st_mode & 0o077 == 0
    assert NEW not in (loaded.paths.state_dir / store.STORE_NAME).read_text()
    assert store.remove(loaded, "office") and not secret.exists()
    assert values(loaded)["office"].community.reveal() == COMMUNITY


def test_an_empty_secret_keeps_the_one_there_is(tmp_path):
    loaded = managed(tmp_path).loaded
    store.save(loaded, False, "office", "2c", "192.0.2.0/24", {})
    assert values(loaded)["office"].community.reveal() == COMMUNITY
    store.save(loaded, False, "office", "2c", "", {"community": NEW})
    store.save(loaded, False, "office", "2c", "192.0.2.0/25", {"community": ""})
    assert values(loaded)["office"].community.reveal() == NEW


def test_a_v3_user_is_made_and_going_back_to_v2c_drops_its_keys(tmp_path):
    loaded = managed(tmp_path).loaded
    store.save(loaded, True, "v3", "3", "", {"auth_key": "auth-key-1", "priv_key": "priv-key-1"},
               "reader", "sha256", "aes128")
    cred = values(loaded)["v3"]
    assert cred.cfg.security_level == "authPriv" and cred.priv_key.reveal() == "priv-key-1"
    store.save(loaded, False, "v3", "2c", "", {"community": NEW})
    folder = loaded.paths.state_dir / store.SECRETS_DIR
    assert [p.name for p in folder.iterdir()] == ["v3.community"]


@pytest.mark.parametrize("key, new, name, version, scope, secrets, more", [
    ("name", True, "../x", "2c", "", {"community": NEW}, ()),
    ("exists", True, "Office", "2c", "", {"community": NEW}, ()),
    ("unknown", False, "nobody", "2c", "", {"community": NEW}, ()),
    ("protocol", True, "x", "1", "", {"community": NEW}, ()),
    ("network", True, "x", "2c", "here", {"community": NEW}, ()),
    ("missing", True, "x", "2c", "", {}, ()),
    ("secret", True, "x", "2c", "", {"community": "a\nb"}, ()),
    ("username", True, "x", "3", "", {"auth_key": "12345678"}, ("", "sha256", "")),
    ("priv", True, "x", "3", "", {"priv_key": "12345678"}, ("u", "", "aes128")),
    ("short", True, "x", "3", "", {"auth_key": "1234"}, ("u", "sha256", "")),
    ("protocol", True, "x", "3", "", {"auth_key": "12345678"}, ("u", "rot13", "")),
])
def test_a_refused_form_changes_nothing(tmp_path, key, new, name, version, scope, secrets, more):
    loaded = managed(tmp_path).loaded
    with pytest.raises(store.CredentialError) as caught:
        store.save(loaded, new, name, version, scope, secrets, *more)
    assert caught.value.key == key
    assert not (loaded.paths.state_dir / store.STORE_NAME).exists()
    assert not (loaded.paths.state_dir / store.SECRETS_DIR).exists()


def test_a_secret_goes_no_further_without_being_typed_again(tmp_path):
    import ipaddress

    loaded = managed(tmp_path).loaded
    loaded.cfg.credentials[0].scope = [ipaddress.ip_network("192.0.2.0/25")]
    store.save(loaded, False, "office", "2c", "192.0.2.0/26", {})
    for wide in ("10.0.0.0/8", ""):
        with pytest.raises(store.CredentialError, match="wider"):
            store.save(loaded, False, "office", "2c", wide, {})
    # a file edited by hand does not get around it either
    path = loaded.paths.state_dir / store.STORE_NAME
    path.write_text(path.read_text().replace("192.0.2.0/26", "10.0.0.0/8"))
    store.apply(loaded)
    assert [str(n) for n in values(loaded)["office"].cfg.scope] == ["192.0.2.0/25"]
    store.save(loaded, False, "office", "2c", "10.0.0.0/8", {"community": NEW})
    assert [str(n) for n in values(loaded)["office"].cfg.scope] == ["10.0.0.0/8"]


def test_turning_authentication_off_and_on_does_not_carry_the_key_further(tmp_path):
    loaded = managed(tmp_path).loaded
    keys = {"auth_key": "auth-key-1", "priv_key": "priv-key-1"}
    store.save(loaded, True, "v3", "3", "192.0.2.0/25", keys, "reader", "sha256", "aes128")
    store.save(loaded, False, "v3", "3", "192.0.2.0/25", {}, "reader", "", "")
    assert not list((loaded.paths.state_dir / store.SECRETS_DIR).iterdir())
    store.save(loaded, False, "v3", "3", "10.0.0.0/8", {}, "reader", "", "")    # no secret in it
    for scope in ("10.0.0.0/8", "192.0.2.0/25"):
        with pytest.raises(store.CredentialError, match="missing"):
            store.save(loaded, False, "v3", "3", scope, {}, "reader", "sha256", "")


def test_no_range_means_every_allowed_one_neighbours_included(tmp_path):
    import ipaddress

    from snowth_my_net.snmp.credentials import candidates_for

    loaded = managed(tmp_path).loaded
    store.save(loaded, True, "added", "2c", "", {"community": NEW})
    store.save(loaded, False, "added", "2c", "", {})             # saved again as it is
    creds = loaded.resolve_credentials()[0]
    inside, outside = (ipaddress.ip_address(a) for a in ("192.0.2.9", "203.0.113.9"))
    assert [c.name for c in candidates_for(inside, creds, scoped_only=True)] == ["added"]
    assert candidates_for(outside, creds, scoped_only=True) == []


def test_a_broken_entry_does_not_stop_the_others(tmp_path):
    loaded = managed(tmp_path).loaded
    (loaded.paths.state_dir / store.STORE_NAME).write_text(json.dumps({"credentials": [
        {"name": "lost", "version": "2c", "own": ["community"]}, "x",
        {"name": "../up", "version": "2c", "own": ["community"]}]}))
    store.apply(loaded)
    assert list(values(loaded)) == ["office", "legacy"]


def test_without_actions_only_the_file_counts(tmp_path):
    loaded = managed(tmp_path).loaded
    store.save(loaded, False, "office", "2c", "", {"community": NEW})
    loaded.cfg.web.actions = False
    store.apply(loaded)
    assert values(loaded)["office"].community.reveal() == COMMUNITY


def test_the_page_makes_one_and_never_shows_its_value(tmp_path):
    site = managed(tmp_path)
    status, _type, body = post(site, do="cred-save", new="1", name="added", version="2c",
                               community=NEW, scope="")
    page = body.decode()
    assert status == 200 and "added" in page and NEW not in page and COMMUNITY not in page
    status, _type, body = post(site, do="cred-save", new="1", name="added", version="2c",
                               community=NEW)
    assert status == 400 and NEW not in body.decode()
    assert post(site, do="cred-remove", name="added")[0] == 200
    assert "added" not in values(site.loaded)


def test_one_that_addresses_are_tied_to_is_not_removed(tmp_path):
    site = managed(tmp_path)
    post(site, do="cred-save", new="1", name="added", version="2c", community=NEW)
    post(site, do="credential", address="192.0.2.200", credential="added")
    assert post(site, do="cred-remove", name="added")[0] == 400
    assert "added" in values(site.loaded)


def test_the_password_is_asked_before_a_credential_changes(running):  # noqa: F811
    base, site = running
    form = urllib.parse.urlencode({"do": "cred-save", "new": "1", "name": "added",
                                   "version": "2c", "community": NEW}).encode()

    def send(token):
        request = urllib.request.Request(base + "/snmp", data=form, headers={
            "Cookie": f"{COOKIE}={token}", "Origin": base})
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.read().decode()

    assert 'type="password"' in send(signed_in(site)) and "added" not in values(site.loaded)
    assert NEW not in send(confirmed(site)) and "added" in values(site.loaded)
