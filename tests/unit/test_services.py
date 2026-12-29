"""Services: naming an open port, scanning a little at a time, keeping and showing it."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
from http import HTTPStatus

import pytest

from snowth_my_net.enrich import scan
from snowth_my_net.i18n import Translator
from snowth_my_net.services import identify
from snowth_my_net.services import run as services_run
from snowth_my_net.services.identify import DefinitionError
from snowth_my_net.state.db import open_db
from snowth_my_net.state.repo import Repo
from tests.unit import test_web_roles
from tests.unit.test_cov_views import build_state, make_loaded
from tests.unit.test_cov_web_auth import browser, sign_in

site_with_roles = test_web_roles.roles_site          # the fixture, under a name of its own
RULES = identify.load()
EN = Translator("en")


def port(number, service="", method="probed", **more):
    return {"port": number, "proto": "tcp", "service": service, "method": method, **more}


# --------------------------------------------------------------------------- naming a port


def test_a_protocol_that_answered_is_certain():
    match = RULES.identify(port(22, "ssh", product="OpenSSH"))
    assert (match.rule, match.confidence, match.category) == ("ssh", "certain", "remote-access")


def test_the_page_title_names_the_application_behind_a_proxy():
    match = RULES.identify(port(443, "http", tunnel="ssl", product="nginx", http_title="Grafana"))
    assert match.rule == "grafana" and match.confidence == "high"
    assert "page title" in match.evidence


def test_the_product_names_the_server_when_no_title_does():
    assert RULES.identify(port(80, "http", product="nginx")).rule == "nginx"
    assert RULES.identify(port(8443, "http", tunnel="ssl")).rule == "https"


def test_the_mac_vendor_names_a_printer_on_its_port():
    match = RULES.identify(port(9100, "jetdirect", method="table"), "Brother Industries")
    assert (match.rule, match.confidence) == ("printer", "medium")
    assert RULES.identify(port(22, "ssh"), "Brother Industries").rule == "ssh"   # not its port


def test_a_guess_from_the_port_number_is_low():
    match = RULES.identify(port(3306, "mysql", method="table"))
    assert (match.rule, match.confidence) == ("mysql", "low")


def test_an_open_port_no_rule_names_is_kept_unclaimed():
    match = RULES.identify(port(4711, "", method="table"))
    assert (match.rule, match.category, match.confidence) == ("", "unknown", "none")
    assert match.name == "port 4711/tcp"


def test_every_shipped_rule_is_valid_and_ids_are_unique():
    assert len(RULES.rules) > 120
    text = (identify.resources.files("snowth_my_net.services") / "definitions.yml").read_text()
    ids = [line.split("id: ")[1].split(",")[0] for line in text.splitlines() if "{id: " in line]
    assert len(ids) == len(set(ids))


def test_a_file_of_ones_own_replaces_and_adds(tmp_path):
    (tmp_path / "mine.yml").write_text(
        "definitions:\n"
        "  - {id: ssh, name: Bastion SSH, category: remote-access, ports: [22], nmap: [ssh],"
        " protocol: true}\n"
        "  - {id: inventory, name: Inventory Manager, category: application,"
        " title: ['inventory manager']}\n")
    rules = identify.load(["mine.yml"], tmp_path)
    assert rules.identify(port(22, "ssh")).name == "Bastion SSH"
    assert rules.identify(port(7443, "http", http_title="Inventory Manager")).rule == "inventory"


@pytest.mark.parametrize("text, message", [
    ("definitions: {}", "expected a 'definitions:' list"),
    ("definitions: [{id: X!, name: a, category: web, ports: [1]}]", "id must be"),
    ("definitions: [{id: a, name: a, category: web, ports: [70000]}]", "bad port"),
    ("definitions: [{id: a, name: a, category: web, title: ['(']}]", "title"),
    ("definitions: [{id: a, name: a, category: web}]", "nothing to match on"),
    ("definitions: [{id: a, name: a, category: web, ports: [1], shell: x}]", "unknown key"),
    ("definitions: [", "invalid YAML"),
])
def test_a_bad_rule_file_is_refused_with_the_reason(tmp_path, text, message):
    (tmp_path / "bad.yml").write_text(text)
    with pytest.raises(DefinitionError, match=message):
        identify.load(["bad.yml"], tmp_path)


# --------------------------------------------------------------------------- nmap


def test_the_scan_asks_the_rate_and_the_page_reads():
    argv, allowed = scan.command(["192.0.2.1", "192.0.2.2"], "common", "nmap", rate=50, http=True)
    assert argv[argv.index("--max-rate") + 1] == "50"
    assert argv[argv.index("--script") + 1] == "http-title,http-server-header"
    assert allowed >= 2 * 1000 * 1.5 / 50
    argv, _allowed = scan.command(["192.0.2.1"], "quick", "nmap", http=True)
    assert "--script" not in argv                   # no version scan, no page to read


def test_the_report_keeps_how_nmap_knows_and_what_the_page_says():
    xml = """<nmaprun><host><status state="up"/><address addr="192.0.2.9" addrtype="ipv4"/>
<ports><port protocol="tcp" portid="443"><state state="open"/>
<service name="http" product="nginx" tunnel="ssl" method="probed" conf="10"/>
<script id="http-title" output="Devices \\xE2\\x80\\x94 snowth_my_net"/>
<script id="http-server-header" output="nginx"/></port></ports></host></nmaprun>"""
    entry = scan.parse(xml)[0]["ports"][0]
    assert entry["method"] == "probed" and entry["tunnel"] == "ssl"
    assert entry["http_title"] == "Devices — snowth_my_net" and entry["http_server"] == "nginx"


# --------------------------------------------------------------------------- a run


def loaded_with(tmp_path, **services):
    import ipaddress

    build_state(tmp_path).conn.close()
    loaded = make_loaded(tmp_path)
    loaded.cfg.discovery.allowed = [ipaddress.ip_network("192.0.2.0/24")]
    for key, value in services.items():
        setattr(loaded.cfg.services, key, value)
    return loaded


def fake_scanner(seen):
    def scanner(batch, profile, rate=None, http=False):
        seen.append(list(batch))
        return [{"address": a, "status": "ok", "ports": [port(22, "ssh")], "profile": profile}
                for a in batch]
    return scanner


def test_a_run_scans_in_batches_and_saves_each_one(tmp_path, monkeypatch):
    loaded = loaded_with(tmp_path, enabled=True)
    known = [f"192.0.2.{i}" for i in range(1, 101)]
    monkeypatch.setattr(services_run, "BATCH", 40)
    seen, saved = [], []
    outcome = services_run.run(loaded, known, {}, lambda r, m: saved.append(m),
                               scanner=fake_scanner(seen))
    assert [len(b) for b in seen] == [40, 40, 20] and len(saved) == 3
    assert outcome.scanned == 100 and outcome.services == 100 and outcome.remaining == 0


def test_a_run_out_of_time_goes_on_next_time_where_it_stopped(tmp_path, monkeypatch):
    loaded = loaded_with(tmp_path, enabled=True, max_duration=10)
    known = [f"192.0.2.{i}" for i in range(1, 101)]
    monkeypatch.setattr(services_run, "BATCH", 40)
    ticks = iter([0, 0, 5, 20, 0, 0, 5, 20, 0, 0, 5, 20])
    seen = []
    first = services_run.run(loaded, known, {}, lambda r, m: None, clock=lambda: next(ticks),
                             scanner=fake_scanner(seen))
    assert first.remaining == 20 and len(seen) == 2
    services_run.run(loaded, known, {}, lambda r, m: None, clock=lambda: next(ticks),
                     scanner=fake_scanner(seen))
    assert seen[2][0] == "192.0.2.81"                # the third batch starts after the second


def test_only_addresses_discovery_may_query_are_scanned(tmp_path):
    import ipaddress

    loaded = loaded_with(tmp_path, enabled=True)
    assert services_run.targets(loaded, ["192.0.2.5", "198.51.100.1", "not-ip"]) == ["192.0.2.5"]
    loaded.cfg.services.targets = "ranges"
    loaded.cfg.services.ranges = [ipaddress.ip_network("192.0.2.0/30")]
    assert services_run.targets(loaded, []) == ["192.0.2.1", "192.0.2.2"]


def test_a_device_answering_for_everyone_gives_no_service(tmp_path):
    loaded = loaded_with(tmp_path, enabled=True)
    saved = []

    def scanner(batch, profile, rate=None, http=False):
        return [{"address": a, "status": "suspect", "ports": [port(80, "http")]} for a in batch]

    outcome = services_run.run(loaded, ["192.0.2.1"], {}, lambda r, m: saved.append(m),
                               scanner=scanner)
    assert outcome.suspect == 1 and saved == [{}]


# --------------------------------------------------------------------------- the state


def test_a_service_keeps_when_it_appeared_and_its_label(tmp_path):
    repo = build_state(tmp_path)
    ssh = RULES.identify(port(22, "ssh"))
    repo.save_services({"192.0.2.1": [(port(22, "ssh"), ssh)]}, 1000)
    repo.label_service("192.0.2.1", 22, "tcp", "Bastion")
    repo.save_services({"192.0.2.1": [(port(22, "ssh"), ssh)]}, 2000)
    row = repo.services("192.0.2.1")[0]
    assert (row["first_seen"], row["last_seen"], row["application"]) == (1000, 2000, "Bastion")
    assert repo.forget_services(2001) == 1 and repo.services() == []
    repo.save_services({"192.0.2.1": [(port(22, "ssh"), ssh)]}, 3000)
    assert repo.services()[0]["application"] == "Bastion"     # the label outlives the row
    number = repo.add_dependency("path", "web", ["192.0.2.1:443/tcp", "192.0.2.2:5432/tcp"], 1)
    assert repo.dependencies()[0]["members"][1] == "192.0.2.2:5432/tcp"
    assert repo.remove_dependency(number) and repo.dependencies() == []
    repo.conn.close()


# --------------------------------------------------------------------------- exports


def test_services_csv_and_the_snapshot_only_with_the_scan_on(tmp_path):
    from snowth_my_net.clock import Clock
    from snowth_my_net.export.run import export

    repo = build_state(tmp_path)
    repo.save_services({"192.0.2.1": [(port(22, "ssh"), RULES.identify(port(22, "ssh")))]},
                       Clock().now())
    loaded = make_loaded(tmp_path)
    export(loaded, repo, Clock())
    out = loaded.paths.output_dir
    assert not (out / "services.csv").exists()
    assert "services" not in json.loads((out / "snapshot.json").read_text())
    loaded.cfg.services.enabled = True
    export(loaded, repo, Clock())
    text = (out / "services.csv").read_text()
    assert text.startswith('"IP Address","Host Name",Port,Protocol,Service,Category')
    assert "192.0.2.1" in text and "SSH" in text and "current" in text
    assert json.loads((out / "snapshot.json").read_text())["services"][0]["rule"] == "ssh"
    repo.conn.close()


def test_the_schedule_runs_the_scan_only_when_on(tmp_path):
    from snowth_my_net.schedule.planning import cron_lines as plan

    loaded = loaded_with(tmp_path)
    assert not any("services" in line.command for line in plan(loaded))
    loaded.cfg.services.enabled = True
    line = next(line for line in plan(loaded) if "services" in line.command)
    assert line.schedule == "0 2 * * *" and line.command[-2:] == ["services", "scan"]


def test_a_scan_by_hand_needs_the_scan_on_or_force(tmp_path, monkeypatch):
    from snowth_my_net.cli import main

    config = tmp_path / "c.yml"
    config.write_text(f"version: 1\ngeneral: {{state_dir: {tmp_path / 'state'}, output_dir: "
                      f"{tmp_path / 'out'}, secrets_dir: {tmp_path}}}\n"
                      "discovery: {seeds: [192.0.2.1], allowed: [192.0.2.0/24]}\n")
    assert main(["--config", str(config), "services", "scan"]) == 2      # off: refused
    monkeypatch.setattr(scan, "run", lambda batch, profile, rate=None, http=False: [
        {"address": a, "status": "ok", "ports": [port(22, "ssh")], "profile": profile,
         "seconds": 0.0} for a in batch])
    assert main(["--config", str(config), "services", "scan", "--force"]) == 0
    assert main(["--config", str(config), "services", "label", "192.0.2.1:22", "Bastion"]) == 0
    repo = Repo(open_db(tmp_path / "state" / "state.sqlite", readonly=True))
    runs = repo.recent_runs(1)
    repo.conn.close()
    assert runs[0]["command"] == "services" and runs[0]["status"] == "ok"


@pytest.mark.parametrize("text, expected", [
    ("192.0.2.10:443", ("192.0.2.10", 443, "tcp")),
    ("192.0.2.10:161/udp", ("192.0.2.10", 161, "udp")),
    ("[2001:db8::1]:22", ("2001:db8::1", 22, "tcp")),
])
def test_a_service_is_written_address_colon_port(text, expected):
    from snowth_my_net.cli import _service_key

    assert _service_key(text) == expected


@pytest.mark.parametrize("text", ["host:22", "192.0.2.1:0", "192.0.2.1:http", "192.0.2.1",
                                  "[fe80::1%eth0\nINFO forged]:22"])
def test_a_bad_service_key_is_refused(text):
    from snowth_my_net.cli import _service_key
    from snowth_my_net.config.manual import ManualError

    with pytest.raises(ManualError):
        _service_key(text)


# --------------------------------------------------------------------------- the page


def put_services(site):
    repo = Repo(open_db(site.loaded.paths.state_file))
    now = site.clock.now()
    repo.save_services({"192.0.2.50": [
        (port(443, "http", tunnel="ssl", http_title="Grafana"),
         RULES.identify(port(443, "http", tunnel="ssl", http_title="Grafana"))),
        (port(4711, method="table"), RULES.identify(port(4711, method="table")))]}, now)
    repo.conn.close()


def test_the_services_page_lists_names_and_filters(site_with_roles):
    base, site = site_with_roles
    site.loaded.cfg.services.enabled = True
    put_services(site)
    viewer, _jar = browser()
    with sign_in(viewer, base, user="viewer"):
        pass
    viewer.open(base + "/?lang=en").read()
    with viewer.open(base + "/services") as response:
        page = response.read().decode()
    assert "Grafana" in page and "port 4711/tcp" in page and "Identified (1)" in page
    assert 'action="/service-label"' not in page                 # a viewer writes nothing
    with viewer.open(base + "/services?view=unclaimed") as response:
        page = response.read().decode()
    assert "port 4711/tcp" in page and "Grafana" not in page
    with viewer.open(base + "/services?category=monitoring") as response:
        assert "Grafana" in response.read().decode()


def test_only_an_operator_labels_a_service(site_with_roles):
    base, site = site_with_roles
    put_services(site)
    form = urllib.parse.urlencode({"mac": "192.0.2.50:443/tcp", "field": "application",
                                   "name": "Supervision"}).encode()
    viewer, _jar = browser()
    with sign_in(viewer, base, user="viewer"):
        pass
    with pytest.raises(urllib.error.HTTPError) as refused:
        viewer.open(base + "/service-label", form)
    assert refused.value.code == HTTPStatus.FORBIDDEN
    operator, _jar = browser()
    with sign_in(operator, base, user="operator"):
        pass
    with operator.open(base + "/service-label", form) as response:
        assert response.url.endswith("/services")
    repo = Repo(open_db(site.loaded.paths.state_file, readonly=True))
    assert repo.services("192.0.2.50")[0]["application"] == "Supervision"
    repo.conn.close()
    for key in ("nope", "fe80::1%eth0\nINFO forged:22/tcp", "192.0.2.50:443/sctp"):
        bad = urllib.parse.urlencode({"mac": key, "name": "x"}).encode()
        with pytest.raises(urllib.error.HTTPError) as refused:
            operator.open(base + "/service-label", bad)
        assert refused.value.code == HTTPStatus.BAD_REQUEST


# --------------------------------------------------------------------------- the summary


def test_the_summary_is_one_file_with_no_script(tmp_path):
    from snowth_my_net.clock import Clock
    from snowth_my_net.export.run import export

    repo = build_state(tmp_path)
    repo.save_services({"192.0.2.1": [(port(22, "ssh"), RULES.identify(port(22, "ssh")))]},
                       Clock().now())
    repo.label_service("192.0.2.1", 22, "tcp", "Bastion")
    loaded = make_loaded(tmp_path)
    export(loaded, repo, Clock())
    page = (loaded.paths.output_dir / "report.html").read_text()
    assert "<script" not in page and "http://" not in page.replace("http://www.w3.org", "")
    assert "<svg" in page and "sw1" in page                    # the topology is drawn
    assert "Bastion" in page and "Editable(" not in page
    loaded.cfg.export.report = False
    (loaded.paths.output_dir / "report.html").unlink()
    export(loaded, repo, Clock())
    assert not (loaded.paths.output_dir / "report.html").exists()
    repo.conn.close()


def test_the_summary_page_allows_its_own_style_and_nothing_else(site_with_roles):
    base, _site = site_with_roles
    viewer, _jar = browser()
    with sign_in(viewer, base, user="viewer"):
        pass
    with viewer.open(base + "/report") as response:
        policy = response.headers["Content-Security-Policy"]
        page = response.read().decode()
    assert "style-src 'sha256-" in policy and "script" not in policy
    assert "default-src 'none'" in policy and ("<svg" in page or "<table" in page)
    with viewer.open(base + "/report?download=1") as response:
        assert "attachment" in response.headers["Content-Disposition"]
    with viewer.open(base + "/nodes") as response:         # the next page keeps the usual one
        assert "script-src 'self'" in response.headers["Content-Security-Policy"]
