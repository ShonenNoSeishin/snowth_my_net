"""The Features page: switches and ranges set in the interface, over the configuration file."""

from __future__ import annotations

import json
from ipaddress import ip_address

import pytest

from snowth_my_net.cli import main
from snowth_my_net.config import credential_store, features
from snowth_my_net.config.loader import load_config
from snowth_my_net.schedule.planning import cron_lines
from snowth_my_net.snmp.credentials import candidates_for
from snowth_my_net.web import features as page
from snowth_my_net.web.server import Site
from tests.unit.test_cov_web_snmp import PASSWORD, FixedClock, build_state

CONFIG = """
general: {state_dir: state, output_dir: output, secrets_dir: secrets}
credentials: [{name: office, version: 2c, community_file: office, scope: [192.0.2.0/24]}]
discovery: {seeds: [192.0.2.1], allowed: [192.0.2.0/24, 10.1.50.0/24]}
web:
  auth: {users: [{name: alice, role: admin}]}
"""


def managed(tmp_path):
    """A site made from a real file: what the page sets has to survive the next command."""
    build_state(tmp_path / "state").conn.close()
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "office").write_text("the-office-community")
    (tmp_path / "c.yml").write_text(CONFIG)
    site = Site(load_config(tmp_path / "c.yml"), FixedClock())
    site.set_password("alice", PASSWORD)
    return site


def nets(loaded):
    return [str(n) for n in loaded.cfg.discovery.allowed]


def act(site, **form):
    status, _type, body = page.act(site, {k: [v] for k, v in form.items()}, "alice", site.t)
    return status, body.decode()


def test_every_switch_reaches_the_next_command_and_goes_back(tmp_path):
    loaded = managed(tmp_path).loaded
    for name in ("follow", "dns", "names", "port_scan"):
        before = features.is_on(loaded, name)
        features.switch(loaded, name, not before)
        again = load_config(loaded.paths.config_file)
        assert features.is_on(again, name) is not before
    assert again.cfg.names.networks == again.cfg.discovery.allowed   # never wider than that
    features.forget(loaded)
    again = load_config(loaded.paths.config_file)
    assert not features.changed(again) and again.cfg.names.probe == [] == again.cfg.names.networks
    assert loaded.cfg.discovery == again.cfg.discovery


def test_scheduled_work_that_is_off_leaves_at_once(tmp_path, monkeypatch, capsys):
    loaded = managed(tmp_path).loaded
    assert all("--scheduled" in line.command for line in cron_lines(loaded)
               if "collect" in line.command or "run" in line.command)
    features.switch(loaded, "collect", False)
    features.switch(loaded, "export", False)
    assert cron_lines(loaded)[0].command[-2:] == ["collect", "--scheduled"]   # turned on again,
    monkeypatch.setattr("snowth_my_net.cli.Collector", None)            # no restart is needed
    config = str(loaded.paths.config_file)
    assert main(["--config", config, "collect", "--scheduled"]) == 0
    assert main(["--config", config, "run", "--no-collect", "--scheduled"]) == 0
    assert not list(loaded.paths.output_dir.glob("*.csv"))
    capsys.readouterr()
    assert main(["--config", config, "--json", "health"]) == 0
    assert json.loads(capsys.readouterr().out)["paused"] is True


def test_what_the_configuration_does_not_have_cannot_be_switched(tmp_path):
    site = managed(tmp_path)
    assert act(site, do="switch", name="push", on="1")[0] == 400
    assert act(site, do="switch", name="hooks", on="1")[0] == 400
    assert act(site, do="erase")[0] == 400
    assert not features.path_of(site.loaded).exists()


def test_push_off_sends_nothing_even_when_asked(tmp_path, capsys):
    loaded = managed(tmp_path).loaded
    config = loaded.paths.config_file
    config.write_text(config.read_text() +
                      "\npush: {targets: [{name: t, url: 'https://x.example/'}]}\n")
    loaded = load_config(config)
    features.switch(loaded, "push", False)
    assert main(["--config", str(config), "push"]) != 0
    assert "Features page" in capsys.readouterr().err


@pytest.mark.parametrize("text, key", [
    ("", "empty"), ("nope", "network"), ("0.0.0.0/0", "wide"), ("::/0", "wide"),
    ("10.0.0.0/7", "wide"), (" ".join(f"10.0.{i}.0/24" for i in range(201)), "many")])
def test_ranges_that_are_refused(tmp_path, text, key):
    loaded = managed(tmp_path).loaded
    before = nets(loaded)
    with pytest.raises(features.FeatureError) as caught:
        features.set_allowed(loaded, text)
    assert caught.value.key == key and nets(loaded) == before


def test_a_wider_range_never_takes_a_secret_along(tmp_path):
    """A session left open must not send a community to an address of its choice."""
    site = managed(tmp_path)
    loaded = site.loaded
    store = credential_store
    store.save(loaded, True, "mine", "2c", "", {"community": "typed-for-the-old-ranges"})
    old = nets(loaded)
    status, body = act(site, do="allowed", allowed="\n".join([*old, "198.51.100.0/24"]))
    assert status == 200 and "mine" in body
    for one in (loaded, load_config(loaded.paths.config_file)):
        assert nets(one) == [*old, "198.51.100.0/24"]
        mine = next(c for c in one.cfg.credentials if c.name == "mine")
        assert [str(n) for n in mine.scope] == old
    with pytest.raises(store.CredentialError, match="wider"):
        store.save(loaded, False, "mine", "2c", "", {})
    mine = store.save(loaded, False, "mine", "2c", "", {"community": "typed-again-for-all"})
    assert [str(n) for n in mine.scope] == nets(loaded)


def test_an_entry_made_before_keeps_the_ranges_of_the_file(tmp_path):
    loaded = managed(tmp_path).loaded
    old = nets(loaded)
    credential_store.save(loaded, True, "mine", "2c", "", {"community": "typed-long-ago"})
    path = loaded.paths.state_dir / credential_store.STORE_NAME
    data = json.loads(path.read_text())
    for item in data["credentials"]:
        item.pop("within")
    path.write_text(json.dumps(data))
    features.set_allowed(loaded, "198.51.100.0/24")
    credential_store.apply(loaded)
    mine = next(c for c in loaded.cfg.credentials if c.name == "mine")
    assert [str(n) for n in mine.scope] == old


@pytest.mark.parametrize("text", ["[]", "{", '{"allowed": ["0.0.0.0/0"], "follow": "no"}',
                                  '{"allowed": 3, "hooks": true}'])
def test_a_damaged_file_changes_nothing(tmp_path, text):
    loaded = managed(tmp_path).loaded
    features.path_of(loaded).write_text(text)
    assert not features.changed(load_config(loaded.paths.config_file))


def test_buttons_off_means_the_file_decides(tmp_path):
    loaded = managed(tmp_path).loaded
    features.switch(loaded, "follow", False)
    config = loaded.paths.config_file
    config.write_text(config.read_text().replace("web:", "web:\n  actions: false", 1))
    assert load_config(config).cfg.discovery.follow_neighbors is True


def test_the_page_says_what_is_on_and_what_was_set_here(tmp_path):
    site = managed(tmp_path)
    assert act(site, do="switch", name="services", on="1")[0] == 200
    status, body = act(site, do="switch", name="follow", on="0")
    assert status == 200 and body.count("feat-here") >= 2 and 'aria-checked="true"' in body
    assert "<script>" not in act(site, do="allowed", allowed="<script>")[1]
    status, body = act(site, do="reset")
    assert status == 200 and "feat-here" not in body


def rewritten(tmp_path, old, new):
    config = managed(tmp_path).loaded.paths.config_file
    config.write_text(config.read_text().replace(old, new))
    return load_config(config)


def tried(loaded, address, **how) -> list[str]:
    return [c.name for c in candidates_for(ip_address(address), loaded.resolve_credentials()[0],
                                           **how)]


@pytest.mark.parametrize("allowed, inside", [("[192.0.2.0/24]", ["office"]), ("[]", [])])
@pytest.mark.parametrize("override", [None, "", "198.51.100.0/24"])
def test_a_secret_of_the_file_without_a_scope_keeps_to_the_file(tmp_path, allowed, inside,
                                                                override):
    """Even through an entry of the interface that reuses it, saved before the ranges grew."""
    loaded = rewritten(tmp_path, ", scope: [192.0.2.0/24]", "")
    config = loaded.paths.config_file
    config.write_text(config.read_text().replace("[192.0.2.0/24, 10.1.50.0/24]", allowed)
                      + "devices: [{address: 203.0.113.9}, {address: 203.0.113.0/24}]\n")
    loaded = load_config(config)
    assert tried(loaded, "198.51.100.7") == ["office"]       # as the file says: anywhere
    if override is not None:
        credential_store.save(loaded, False, "office", "2c", override, {})
    features.set_allowed(loaded, "192.0.2.0/24 198.51.100.0/24")
    credential_store.apply(loaded)
    for one in (loaded, load_config(config)):
        assert tried(one, "198.51.100.7") == [] == tried(one, "203.0.113.10")
        assert tried(one, "198.51.100.7", forced="office", for_host=True) == []
        if not override:
            assert tried(one, "192.0.2.1") == ["office"] == tried(one, "203.0.113.9")
            assert tried(one, "192.0.2.77") == inside
            assert tried(one, "192.0.2.1", scoped_only=True) == []     # never for a neighbour
        assert page._waiting(one) == ["office"]
    credential_store.save(loaded, False, "office", "2c", "", {"community": "typed-again-now"})
    assert tried(load_config(config), "198.51.100.7") == ["office"]
    features.forget(loaded)
    assert load_config(config).credential_limits == {}


def test_narrowing_saving_then_widening_does_not_free_a_scoped_secret(tmp_path):
    """The scope the file gives its credential holds, whatever the ranges were at the time."""
    loaded = managed(tmp_path).loaded
    config = loaded.paths.config_file
    features.set_allowed(loaded, "192.0.2.0/25")
    credential_store.save(loaded, False, "office", "2c", "", {})
    features.set_allowed(loaded, "192.0.2.0/24 198.51.100.0/24")
    credential_store.apply(loaded)
    for one in (loaded, load_config(config)):
        assert "office" in tried(one, "192.0.2.1")
        assert "office" not in tried(one, "198.51.100.7")


def test_a_narrower_range_leaves_a_credential_alone(tmp_path):
    loaded = rewritten(tmp_path, ", scope: [192.0.2.0/24]", "")
    features.set_allowed(loaded, "192.0.2.0/25")
    assert load_config(loaded.paths.config_file).credential_limits == {}


def test_names_are_never_asked_everywhere(tmp_path):
    loaded = rewritten(tmp_path, "[192.0.2.0/24, 10.1.50.0/24]", "[]")
    with pytest.raises(features.FeatureError) as caught:
        features.switch(loaded, "names", True)
    assert caught.value.key == "ranges"
    features.path_of(loaded).write_text('{"names": true}')
    assert load_config(loaded.paths.config_file).cfg.names.probe == []


def test_a_secret_typed_while_no_range_was_allowed_does_not_follow_later_ones(tmp_path):
    loaded = rewritten(tmp_path, "[192.0.2.0/24, 10.1.50.0/24]", "[]")
    credential_store.save(loaded, True, "typed", "2c", "", {"community": "typed-just-now"})
    assert "typed" in tried(load_config(loaded.paths.config_file), "192.0.2.1")
    features.set_allowed(loaded, "203.0.113.0/24")
    again = load_config(loaded.paths.config_file)
    assert "typed" not in tried(again, "203.0.113.66") and "typed" in page._waiting(again)
    seed = str(again.cfg.discovery.seeds[0])
    assert "typed" in tried(again, seed)
    # Saved again without typing it: neither before nor after the ranges, blank or not.
    for first in (True, False):
        features.forget(loaded)
        if not first:
            features.set_allowed(loaded, "203.0.113.0/24")
        credential_store.save(loaded, False, "typed", "2c", "", {})
        with pytest.raises(credential_store.CredentialError, match="wider"):
            credential_store.save(loaded, False, "typed", "2c", "203.0.113.0/24", {})
        features.set_allowed(loaded, "203.0.113.0/24")
        assert "typed" not in tried(load_config(loaded.paths.config_file), "203.0.113.66")
    credential_store.save(loaded, False, "typed", "2c", "", {"community": "typed-once-more"})
    assert "typed" in tried(load_config(loaded.paths.config_file), "203.0.113.66")


def test_names_follow_the_ranges_of_the_page_and_spare_the_excluded(tmp_path):
    from ipaddress import ip_network

    from snowth_my_net.enrich.probe import may_ask

    def names(networks, ranges):
        loaded = managed(tmp_path / str(len(list(tmp_path.iterdir())))).loaded
        cfg = loaded.cfg
        loaded.base_features = None
        cfg.names.probe, cfg.names.networks = ["mdns"], [ip_network(n) for n in networks]
        features.set_allowed(loaded, ranges)
        return loaded, [str(n) for n in cfg.names.networks]

    allowed = [str(n) for n in managed(tmp_path / "x").loaded.cfg.discovery.allowed]
    assert names(allowed, "198.51.100.0/24")[1] == ["198.51.100.0/24"]        # the form's list
    assert names([], "198.51.100.0/24")[1] == ["198.51.100.0/24"]
    assert names(["192.0.2.0/25"], "192.0.2.0/24")[1] == ["192.0.2.0/25"]     # one of its own
    loaded, kept = names(["192.0.2.0/25"], "198.51.100.0/24")
    assert kept == [] and loaded.cfg.names.probe == []                        # not "everywhere"
    loaded, _ = names(allowed, "192.0.2.0/24")
    loaded.cfg.discovery.exclude = [ip_network("192.0.2.51/32")]
    assert may_ask(loaded.cfg, "192.0.2.50") and not may_ask(loaded.cfg, "192.0.2.51")
    assert not may_ask(loaded.cfg, "198.51.100.1")


@pytest.mark.parametrize("file, first, expected", [
    ("services: {enabled: true, every: weekly, at: '03:30', profile: quick, rate: 20}", None,
     ("weekly", "03:30", "custom", "configuration")),
    ("", ("weekly", "04:00", "mon", "discreet"), ("weekly", "04:00", "discreet", "interface")),
    ("", None, ("daily", "02:00", "normal", "interface"))])
def test_the_scan_switch_brings_back_the_same_scan(tmp_path, file, first, expected):
    from snowth_my_net.services import settings

    loaded = managed(tmp_path).loaded
    config = loaded.paths.config_file
    config.write_text(config.read_text() + "\n" + file + "\n")
    loaded = load_config(config)
    if first:
        settings.save(loaded, *first)
    if first or file:
        assert not settings.switch(loaded, False).enabled
        assert not settings.switch(loaded, False).enabled             # twice changes nothing
    now = settings.switch(loaded, True)
    assert (now.every, now.at, now.intensity, now.source) == expected
