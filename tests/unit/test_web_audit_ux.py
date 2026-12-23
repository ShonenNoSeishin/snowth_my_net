"""What makes an on-site audit quick from the browser: many addresses at once, one zip at the
end, a first page that says what to do, statuses in the reader's language."""

from __future__ import annotations

import io
import zipfile
from http import HTTPStatus

import pytest

from snowth_my_net.config.manual import ManualError
from snowth_my_net.i18n import Translator
from snowth_my_net.web import snmp
from snowth_my_net.web.server import Site
from tests.unit.test_cov_views import make_loaded
from tests.unit.test_cov_web import FixedClock
from tests.unit.test_cov_web_jobs import FakeRunner
from tests.unit.test_cov_web_snmp import managed, writing

FR = Translator("fr")
EN = Translator("en")


class Recording(FakeRunner):
    def __init__(self) -> None:
        super().__init__()
        self.started = []

    def start(self, what, by="", clock=None, extra=()):
        self.started.append((what, by, tuple(extra)))
        return object()


def test_addresses_typed_together_are_split_and_a_network_stands_for_its_hosts():
    assert snmp.expand_addresses("192.0.2.1, 192.0.2.2 192.0.2.1\n192.0.2.3") == [
        "192.0.2.1", "192.0.2.2", "192.0.2.3"]
    hosts = snmp.expand_addresses("192.0.2.0/29")
    assert hosts[0] == "192.0.2.1" and hosts[-1] == "192.0.2.6" and len(hosts) == 6
    assert snmp.expand_addresses("192.0.2.9/32") == ["192.0.2.9"]
    assert len(snmp.expand_addresses("10.1.50.0/24")) == 254
    with pytest.raises(ManualError, match="at most 256"):
        snmp.expand_addresses("10.0.0.0/23")
    with pytest.raises(ManualError, match="not an IP address"):
        snmp.expand_addresses("10.0.0.0/33")
    with pytest.raises(ManualError, match="no address"):
        snmp.expand_addresses(" , ")


def test_a_network_is_added_where_discovery_may_go_and_the_rest_is_named(tmp_path):
    site = managed(tmp_path)
    site.jobs = Recording()
    status, _type, body = site.manage_snmp(
        {"do": ["add"], "address": ["10.1.50.0/30, 198.51.100.7"], "collect": ["1"]},
        "alice", FR)
    page = body.decode()
    assert status == HTTPStatus.BAD_REQUEST                  # some refused: not a plain success
    assert "2 adresses seront interrogées" in page and "198.51.100.7" in page
    repo = writing(site)
    try:
        addresses = {row["address"] for row in repo.targets()}
    finally:
        repo.conn.close()
    assert {"10.1.50.1", "10.1.50.2"} <= addresses and "198.51.100.7" not in addresses
    assert site.jobs.started[-1][0] == "collect"
    assert site.jobs.started[-1][2] == ("--device", "10.1.50.1", "--device", "10.1.50.2")


def test_one_address_still_reads_as_before(tmp_path):
    site = managed(tmp_path)
    status, _type, body = site.manage_snmp({"do": ["add"], "address": ["10.1.50.9"]}, "alice",
                                             EN)
    assert status == HTTPStatus.OK and "10.1.50.9 will be polled" in body.decode()


def test_the_snmp_page_asks_before_removing_and_translates_its_words(tmp_path):
    site = managed(tmp_path)
    repo = writing(site)
    try:
        repo.ensure_target("10.1.50.77", "manual", 0, 1_800_000_000)
    finally:
        repo.conn.close()
    page = site.snmp_page(FR).decode()
    assert 'data-confirm="Ne plus interroger 10.1.50.77' in page
    assert "à la main" in page and "jamais interrogé" in page
    assert 'for="snmp-address"' in page and 'name="collect"' in page


def test_every_export_comes_in_one_zip(tmp_path):
    site = Site(make_loaded(tmp_path), FixedClock())
    out = site.loaded.paths.output_dir
    out.mkdir(parents=True, exist_ok=True)
    (out / "nodes.csv").write_text("mac\n")
    (out / "ports.csv").write_text("device\n")
    (out / "secret.txt").write_text("never")
    status, kind, body = site.download("snowth-export.zip")
    assert status == HTTPStatus.OK and kind == "application/zip"
    assert sorted(zipfile.ZipFile(io.BytesIO(body)).namelist()) == ["nodes.csv", "ports.csv"]
    assert site.download("ports.csv")[0] == HTTPStatus.OK
    assert site.download("secret.txt")[0] == HTTPStatus.NOT_FOUND


def test_an_empty_site_says_what_to_do_first(tmp_path):
    site = Site(make_loaded(tmp_path), FixedClock())
    page = site.respond("/", {}, lang="en")[2].decode()
    assert "First steps" in page and "credential" in page
    assert "Read-only" in page and "web: {auth: {users:" in page
