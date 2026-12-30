"""What the first test of the portable edition on Windows found."""

from __future__ import annotations

from pathlib import Path

import yaml

from snowth_my_net.i18n import Translator
from snowth_my_net.merge.topology import NeighborObs, cdp_twins
from snowth_my_net.setup import plan as planning
from tests.unit.test_setup import good_form

ASSETS = Path(__file__).resolve().parents[2] / "src/snowth_my_net/web/assets"


def neighbor(protocol, name, port="ether1", addresses=(), ifindex=1):
    return NeighborObs(1, ifindex, protocol, name, "", name, port, "", addresses, frozenset(),
                       "", 0, 0)


def test_a_credential_without_ranges_is_written_with_the_allowed_ones():
    plan, errors = planning.read_form(good_form(cred0_scope=""), Translator("en"))
    assert errors == {}
    data = yaml.safe_load(plan.config_text())
    assert data["credentials"][0]["scope"] == data["discovery"]["allowed"] != []


def test_a_router_cdp_calls_by_its_maker_is_the_one_lldp_names():
    real = neighbor("lldp", "edge-1", addresses=("192.0.2.1",))
    by_address = neighbor("cdp", "MikroTik", "other", ("192.0.2.1", "192.0.2.2"))
    assert cdp_twins([real, by_address]) == {id(by_address): real}
    beside = neighbor("lldp", "ap-1", "eth0")
    assert cdp_twins([beside, real, by_address]) == {id(by_address): real}
    silent = neighbor("lldp", "edge-1", ifindex=2)
    by_port = neighbor("cdp", "MikroTik", ifindex=2)
    assert cdp_twins([silent, by_port]) == {id(by_port): silent}


def test_two_neighbours_of_one_port_stay_two():
    phone, pc = neighbor("lldp", "phone"), neighbor("lldp", "pc", "eth0")
    assert cdp_twins([phone, pc, neighbor("cdp", "phone-cdp")]) == {}
    assert cdp_twins([phone, neighbor("cdp", "switch", "gi0/1", ("192.0.2.9",))]) == {}


def test_macs_sort_in_base_16_and_the_theme_follows_the_port():
    code = (ASSETS / "app.js").read_text(encoding="utf-8")
    assert "MAC.test(x) && MAC.test(y)" in code and "snowth_theme=" in code
