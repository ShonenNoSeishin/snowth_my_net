"""The networks, applications and hosts views of the Topology page, and their dependencies."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from contextlib import closing as closing_connection

import pytest

from snowth_my_net.config.schema import WebUserCfg
from snowth_my_net.integrations.docker import Workload
from snowth_my_net.merge.boxes import Box, Card, Edge, place
from snowth_my_net.services import dependencies as deps
from snowth_my_net.services.identify import Match
from snowth_my_net.state.db import open_db
from snowth_my_net.state.repo import Repo
from snowth_my_net.web import mapviews
from snowth_my_net.web.server import Site, closing
from tests.unit.test_cov_views import NOW, build_state, make_loaded
from tests.unit.test_cov_web import FixedClock

EVIL = '"><script>alert(1)</script>&\x07'
PASSWORD = "un-mot-de-passe-qui-va-bien"


def match(name, category="web", rule="x"):
    return Match(rule, name, category, "certain", "test")


def add_services(repo):
    def port(number):
        return {"port": number, "proto": "tcp"}

    repo.save_services({"192.0.2.50": [(port(443), match("Shop")), (port(9), match("?", rule=""))],
                        "192.0.2.51": [(port(5432), match("PostgreSQL", "database"))],
                        "192.0.2.52": [(port(80), match(EVIL))]}, NOW)
    repo.label_service("192.0.2.50", 443, "tcp", "Store")
    repo.save_workloads("docker:lab", [
        Workload("1", "container", "db", "srv1", "running", "postgres", "backoffice",
                 [{"ip": "192.0.2.51"}], [{"port": 5432, "proto": "tcp"}]),
        Workload("2", "container", EVIL, "srv1", "exited", "x", "", [{"ip": "172.17.0.2"}], [])],
        NOW)


@pytest.fixture
def site(tmp_path):
    with closing_connection(build_state(tmp_path).conn) as conn:
        repo = Repo(conn)
        add_services(repo)
        router = conn.execute("SELECT id FROM devices ORDER BY id LIMIT 1").fetchone()[0]
        conn.executemany("INSERT INTO device_addresses(device_id, address, prefix_len, last_seen)"
                         " VALUES (?, ?, ?, ?)", [(router, "10.9.0.1", 24, NOW),
                                                  (router, "127.0.0.1", 8, NOW),
                                                  (router, "169.254.1.1", 16, NOW)])
        conn.commit()
    loaded = make_loaded(tmp_path)
    loaded.cfg.web.auth.users = [WebUserCfg("alice")]
    made = Site(loaded, FixedClock())
    made.set_password("alice", PASSWORD)
    return made


def view(site, name):
    with closing(site.state()) as repo:
        return mapviews.build(site.loaded, repo, NOW, site.t, name)


def page(site, path, query):
    token = site.sessions.open("alice")
    status, _type, body = site.respond(path, query, token)
    return status, body.decode()


def test_networks_come_from_the_interfaces_and_a_router_joins_them(site):
    drawn = view(site, "l3").drawing
    titles = {b.title: b for b in drawn.boxes}
    assert "10.9.0.0/24" in titles and "assumed" not in titles["10.9.0.0/24"].kind
    assert titles["192.0.2.0/24"].kind == "assumed"         # nobody stated its mask
    assert not [t for t in titles if t.startswith(("127.", "169.254.", "172.17."))]
    assert [e.kind for e in drawn.edges] == ["route"]
    assert {drawn.edges[0].a, drawn.edges[0].b} >= {"ip:10.9.0.1"}


def test_an_application_is_the_label_else_the_compose_project(site):
    boxes = {b.title: [c.label for c in b.cards] for b in view(site, "apps").drawing.boxes}
    assert boxes["Store"] == ["Shop"] and boxes["backoffice"] == ["PostgreSQL"]
    assert sum(len(cards) for cards in boxes.values()) == 3   # the unnamed port is not drawn


def test_a_dependency_is_drawn_from_who_calls_to_who_answers(site):
    members = ["192.0.2.50:443", "192.0.2.51:5432/tcp"]
    status, where, _ = site.change_dependency({"kind": ["path"], "name": ["orders"],
                                               "member": [*members, ""]}, "alice", site.t)
    assert (status, where) == (303, "/topology?view=apps")
    (edge,) = view(site, "apps").drawing.edges
    assert (edge.a, edge.b, edge.kind) == ("192.0.2.50:443/tcp", "192.0.2.51:5432/tcp", "path")
    assert deps.pairs({"kind": "hub", "members": ["a", "b", "c"]}) == [("b", "a"), ("c", "a")]
    _status, body = page(site, "/topology", {"view": ["apps"]})
    assert "orders" in body and 'marker-end="url(#arrow)"' in body
    assert site.change_dependency({"do": ["remove"], "id": ["1"]}, "alice", site.t)[0] == 303
    for bad in ("1", "x", "", "²", "-1", "9" * 40):
        assert site.change_dependency({"do": ["remove"], "id": [bad]}, "a", site.t)[0] == 400


@pytest.mark.parametrize("kind, name, members, key", [
    ("star", "", ["192.0.2.1:1", "192.0.2.1:2"], "kind"),
    ("path", "x" * 65, ["192.0.2.1:1", "192.0.2.1:2"], "name"),
    ("path", "a\x00b", ["192.0.2.1:1", "192.0.2.1:2"], "name"),
    ("path", "", ["192.0.2.1:1"], "few"), ("path", "", ["192.0.2.1:1"] * 13, "few"),
    ("path", "", ["192.0.2.1:1", "192.0.2.1:1/tcp"], "twice"),
    ("path", "", ["192.0.2.1:0", "192.0.2.1:2"], "member"),
    ("path", "", ["fe80::1%eth0:1", "192.0.2.1:2"], "member"),
    ("path", "", [EVIL, "192.0.2.1:2"], "member")])
def test_a_dependency_that_is_refused(site, kind, name, members, key):
    with pytest.raises(deps.DependencyError) as caught:
        deps.check(kind, name, members, 0)
    assert caught.value.key == key
    status, _type, body = site.change_dependency({"kind": [kind], "name": [name],
                                                  "member": members}, "alice", site.t)
    assert status == 400 and b"<script>alert" not in body
    with pytest.raises(deps.DependencyError, match="many"):
        deps.check("path", "", ["192.0.2.1:1", "192.0.2.1:2"], deps.MAX_DEPENDENCIES)


@pytest.mark.parametrize("name", ["", *mapviews.VIEWS])
def test_each_view_is_a_page_and_a_draw_io_file_and_nothing_escapes(site, name):
    status, body = page(site, "/topology", {"view": [name]} if name else {})
    assert status == 200 and "<script>alert" not in body and "\x07" not in body
    assert f"/topology.drawio?view={name or 'l2'}" in body
    if name:
        ET.fromstring(body[body.index("<svg"):body.index("</svg>") + 6])
    status, content_type, data = site.respond("/topology.drawio", {"view": [name]},
                                              site.sessions.open("alice"))
    assert status == 200 and content_type.startswith("application/")
    root = ET.fromstring(data)
    cells = {c.get("id") for c in root.iter("mxCell")}
    assert len(cells) > 3
    for line in root.iter("mxCell"):
        if line.get("edge"):
            assert {line.get("source"), line.get("target")} <= cells
        assert "html=1" not in (line.get("style") or "")


def test_a_reader_sees_the_views_but_changes_nothing(site):
    site.request.user, site.request.set = "alice", True
    site.roles["alice"] = "viewer"
    body = site.map_page("apps", site.t).decode()
    assert 'action="/dependencies"' not in body and "Shop" in body


def test_an_empty_state_says_what_to_do(tmp_path):
    open_db(tmp_path / "state" / "state.sqlite").close()
    empty = Site(make_loaded(tmp_path), FixedClock())
    for name in mapviews.VIEWS:
        assert 'class="empty"' in empty.map_page(name, empty.t).decode()


def test_a_box_keeps_what_matters_and_nothing_overlaps():
    big = Box("b", "big", cards=[Card(f"c{i}", f"host {i:03d}") for i in range(500)])
    other = Box("o", "other", cards=[Card("z", "z")])
    drawing = place([big, other, Box("e", "empty")], [Edge("c499", "z"), Edge("c1", "gone")])
    assert len(big.cards) == 60 and big.cards[0].id == "c499" and big.cards[-1].label == "+441"
    assert [(e.a, e.b) for e in drawing.edges] == [("c499", "z")]
    for a in drawing.boxes:
        for b in drawing.boxes:
            assert a is b or a.x + a.w <= b.x or b.x + b.w <= a.x or a.y + a.h <= b.y \
                or b.y + b.h <= a.y
        for card in a.cards:
            assert a.x < card.x and card.x + 156 < a.x + a.w and card.y + 42 < a.y + a.h


def test_a_router_with_thousands_of_networks_does_not_hold_the_page(site):
    import time
    from ipaddress import ip_address as ip

    with closing(site.state()) as repo:
        path = repo.conn.execute("PRAGMA database_list").fetchone()[2]
        device = repo.conn.execute("SELECT id FROM devices LIMIT 1").fetchone()[0]
    import sqlite3

    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO device_addresses(device_id, address, prefix_len) "
                         "VALUES (?, ?, 30)",
                         [(device, str(ip("100.64.0.1") + 4 * i)) for i in range(5000)])
    began = time.monotonic()
    found = view(site, "l3")
    assert time.monotonic() - began < 3 and len(found.drawing.boxes) == mapviews.MAX_NETWORKS
