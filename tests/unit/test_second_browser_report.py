"""What the second browser test found, each one reproduced: a token forgotten when read back, an
image named by its digest, one neighbour drawn twice, a summary nobody could read."""

from __future__ import annotations

import re
from itertools import pairwise

import pytest

from snowth_my_net.config.schema import DockerCfg
from snowth_my_net.export import synthesis
from snowth_my_net.i18n import Translator
from snowth_my_net.integrations import docker, proxy, store
from snowth_my_net.integrations.client import IntegrationError
from snowth_my_net.merge.topology import (
    DeviceIndex,
    DeviceKeys,
    NeighborObs,
    build_links,
    resolve_neighbors,
)
from snowth_my_net.services.identify import load as load_rules
from snowth_my_net.web import jobs, workloads
from snowth_my_net.web.reasons import say
from snowth_my_net.web.server import duration
from tests.unit import test_web_roles
from tests.unit.test_cov_views import build_state, make_loaded
from tests.unit.test_cov_web_auth import browser, sign_in
from tests.unit.test_integrations import CONTAINERS, DOCKER_INFO, Canned, loaded_at

FR = Translator("fr")
site_with_roles = test_web_roles.roles_site          # the fixture, under a name of its own


# --------------------------------------------------------------------------- 1. the token


def test_a_proxmox_integration_of_the_page_is_read_back_with_its_token(tmp_path):
    loaded = loaded_at(tmp_path)
    store.add(loaded, "proxmox", {"name": "pve-lab", "url": "https://192.0.2.50:8006",
                                  "fingerprint": "AB" * 32}, "u@pve!t=s")
    again = next(i for i in store.every(loaded) if i.name == "pve-lab")
    assert again.problems == [] and store.token_of(loaded, again) == "u@pve!t=s"


@pytest.mark.parametrize("token", ["", "   ", "no-shape"])
def test_a_proxmox_integration_without_a_token_is_refused_by_the_server(tmp_path, token):
    loaded = loaded_at(tmp_path)
    with pytest.raises(ValueError, match="user@realm"):
        store.add(loaded, "proxmox", {"name": "pve-lab", "url": "https://192.0.2.50:8006"}, token)
    assert [i.name for i in store.every(loaded)] == ["lab"]


# --------------------------------------------------------------------------- 2. the digest

DIGEST = "sha256:" + "e5" * 32
REBUILT = {**CONTAINERS[0], "Image": DIGEST}


def test_an_image_whose_tag_moved_is_named_from_the_container():
    inspected = {"Config": {"Image": "site-nginx:latest", "Env": ["PASSWORD=x"]}}
    client = Canned({"/info": DOCKER_INFO, "/containers/json": [dict(REBUILT)],
                     f"{'a' * 64}/json": inspected})
    found = docker.read(DockerCfg("lab"), client)[1]
    assert found.image == "site-nginx:latest"
    match = load_rules().identify({"port": 443, "proto": "tcp"}, image=found.image)
    assert (match.rule, match.confidence) == ("nginx", "certain")
    # The proxy does it on its own side: the name goes out, the environment never does.
    _status, items = proxy.answer_for("/v1.40/containers/json", "all=1", client)
    assert items[0]["Image"] == "site-nginx:latest" and "PASSWORD" not in str(items)


def test_an_image_nobody_can_name_is_a_short_digest():
    client = Canned({"/info": DOCKER_INFO, "/containers/json": [dict(REBUILT)],
                     f"{'a' * 64}/json": IntegrationError("refused (403)")})
    assert docker.read(DockerCfg("lab"), client)[1].image == "sha256:e5e5e5e5e5e5"


# --------------------------------------------------------------------------- 3. the neighbours


def seen(protocol, chassis="", name="", port="Port 16", ifindex=30):
    return NeighborObs(1, ifindex, protocol, f"{protocol}{chassis}{name}", chassis, name, port,
                       "", (), frozenset({"bridge"}), "", 1, 2)


def links_of(*neighbors, devices=None):
    devices = devices or {1: DeviceKeys(1, "sw1", "sw1")}

    def port_name(_device, ifindex):
        return str(ifindex)

    resolved = resolve_neighbors(list(neighbors), DeviceIndex(devices, {}, {}), port_name)
    return build_links(resolved, {i: d.name for i, d in devices.items()}, port_name)


def test_a_mac_given_as_a_cdp_name_is_the_neighbour_lldp_names():
    links = links_of(seen("cdp", name="60:22:32:e0:19:1b"),
                     seen("lldp", chassis="60:22:32:E0:19:1B", name="sw-demo"))
    assert [(lk.b_device, lk.protocol) for lk in links] == [("sw-demo", "LLDP+CDP")]


def test_a_mac_given_as_a_cdp_name_finds_the_polled_device():
    devices = {1: DeviceKeys(1, "sw1", "sw1"),
               2: DeviceKeys(2, "sw2", "sw2", macs={"60:22:32:e0:19:1b"})}
    links = links_of(seen("cdp", name="602232e0191b"), devices=devices)
    assert [lk.b_device for lk in links] == ["sw2"]


def test_two_neighbours_of_one_port_stay_two():
    # Same local port, same remote port name, but nothing says they are one device.
    links = links_of(seen("cdp", name="60:22:32:e0:19:1b", port="eth0"),
                     seen("lldp", chassis="60:22:32:00:00:01", name="ap-2", port="eth0"))
    assert len(links) == 2


def test_a_mac_announced_under_two_names_is_not_decided():
    links = links_of(seen("cdp", name="60:22:32:e0:19:1b"),
                     seen("lldp", chassis="60:22:32:e0:19:1b", name="old"),
                     seen("lldp", chassis="60:22:32:e0:19:1b", name="new"))
    assert sorted(lk.b_device for lk in links) == ["60:22:32:e0:19:1b", "new", "old"]


# --------------------------------------------------------------------------- 4-6. the summary


class Drawn:
    def __init__(self, layers):
        self.data = {"nodes": [], "edges": []}
        for layer, count in enumerate(layers):
            for i in range(count):
                self.data["nodes"].append({
                    "id": f"{layer}-{i}", "label": f"switch-{layer}-{i}", "kind": "device",
                    "type": "switch", "ip": "192.0.2.1", "x": i * 210, "y": layer * 150,
                    "layer": layer, "network": 0})
                if layer:
                    self.data["edges"].append({"a": "0-0", "b": f"{layer}-{i}", "ap": "1",
                                               "bp": "2", "proto": "LLDP"})


@pytest.mark.parametrize("layers", [[1, 10, 9], [1, 1], [1, 40]])
def test_the_drawing_keeps_its_size_and_fits_a_page(layers):
    drawn = Drawn(layers)
    svg = synthesis._svg(drawn)
    width = int(re.search(r'<svg class="topology" width="(\d+)"', svg).group(1))
    assert width <= 1172 and f"0 {width} " not in svg          # what a 1300 px page holds
    assert re.search(rf'viewBox="-?\d+ -?\d+ {width} \d+"', svg)   # one to one: never shrunk
    at = synthesis._arrange({n["id"]: n for n in drawn.data["nodes"]})
    places = list(at.values())
    for i, a in enumerate(places):
        for b in places[i + 1:]:
            assert abs(a.x - b.x) >= synthesis.BOX_W or abs(a.y - b.y) >= synthesis.BOX_H


@pytest.mark.parametrize("ends", [("0-0", "1-9"), ("0-0", "1-0"), ("1-1", "2-8"),
                                  ("1-0", "1-2"), ("1-1", "1-13"), ("1-14", "2-3")])
def test_a_link_never_passes_behind_a_third_box(ends):
    # It would read as a cable to that box.
    drawn = Drawn([1, 16, 9])
    at = synthesis._arrange({n["id"]: n for n in drawn.data["nodes"]})
    points = synthesis._route(at[ends[0]], at[ends[1]], 0)
    others = [p for name, p in at.items() if name not in ends]
    for (x1, y1), (x2, y2) in pairwise(points):
        for step in range(101):
            x, y = x1 + (x2 - x1) * step / 100, y1 + (y2 - y1) * step / 100
            assert not any(abs(x - p.x) < synthesis.BOX_W / 2 and abs(y - p.y) < synthesis.BOX_H / 2
                           for p in others), (ends, x, y)


def test_the_summary_follows_a_dark_theme_and_prints_in_light():
    dark = synthesis.STYLE.index("@media screen and (prefers-color-scheme: dark)")
    assert "--card: #111920" in synthesis.STYLE[dark:]
    assert "svg rect { fill: var(--card)" in synthesis.STYLE


# --------------------------------------------------------------------------- the details


def test_a_service_on_a_docker_host_has_the_name_of_that_host(tmp_path):
    from snowth_my_net.services import report

    class NoView:
        nodes = ()

    repo = build_state(tmp_path)
    rules = load_rules()
    port = {"port": 443, "proto": "tcp"}
    repo.save_services({"192.0.2.93": [(port, rules.identify(port))]}, 1000)
    repo.save_workloads("docker:lab", [docker.Workload(
        "e", "node", "dockerhost", addresses=[{"ip": "192.0.2.93"}])], 1000)
    rows = report.rows(make_loaded(tmp_path), repo, NoView(), [], {}, 1000)
    assert rows[0].host == "dockerhost"
    repo.conn.close()


def test_the_words_left_in_english_or_out_of_place():
    assert say("capabilities station,telephone: a phone, a station or an endpoint is never "
               "polled", FR).startswith("capacités poste, téléphone :")
    assert duration(45) == "45 min" and duration(4733) == "79 h"
    assert FR("svc.name.https") == "Serveur web (TLS)"
    draft = {"kind": "docker", "url": "http://docker-proxy:2375"}
    assert 'placeholder="docker"' in workloads.add_form(FR, False, draft)


# --------------------------------------------------------------------------- the Runs page


@pytest.mark.parametrize("what", jobs.JOBS)
def test_the_runs_page_opens_whatever_ran_last(site_with_roles, what):
    # "Read now" on an integration, then Runs: an action without a name broke the page.
    base, site = site_with_roles
    site.loaded.cfg.web.actions = True
    admin, _jar = browser()
    with sign_in(admin, base, user="admin"):
        pass
    for code, outcome in ((0, ""), (1, ""), (1, "failed"), (2, "")):
        site.jobs.last = jobs.Job(what, "admin", 0.0, finished_at=3.0, exit_code=code,
                                  outcome=outcome)
        with admin.open(base + "/runs") as response:
            assert response.status == 200
    site.jobs.current = jobs.Job(what, "admin", 0.0)
    with admin.open(base + "/runs") as response:
        assert response.status == 200
    site.jobs.current = None
