"""The services as rows: for the Services page, ``services.csv`` and the snapshot.

The host of a service is named the way the rest of the tool names it: a polled device by its
device name, any other address by the host name the nodes table elects for it.
"""

from __future__ import annotations

from dataclasses import dataclass

from snowth_my_net.clock import iso_z
from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.snmp.target import split_host_port
from snowth_my_net.state.repo import Repo

SERVICES_HEADER = ('"IP Address","Host Name",Port,Protocol,Service,Category,Confidence,Product,'
                   'Version,Application,"First Seen","Last Seen",Status')


@dataclass(frozen=True)
class ServiceRow:
    address: str
    host: str
    mac: str
    port: int
    proto: str
    rule: str
    name: str
    category: str
    confidence: str
    product: str
    version: str
    application: str
    evidence: str
    first_seen: int
    last_seen: int
    current: bool                    # seen within services.stale_after


def host_names(view, devices: list, names: dict) -> tuple[dict[str, str], dict[str, str]]:
    """``({address: host name}, {address: MAC})`` for every address the tool knows."""
    found: dict[str, str] = {}
    macs: dict[str, str] = {}
    for node in view.nodes:
        if node.current_ip:
            found.setdefault(node.current_ip.ip, view.hostname(node)[0] or "")
            macs.setdefault(node.current_ip.ip, node.mac)
    for device in devices:
        address = split_host_port(device["mgmt_address"])[0]
        found[address] = names.get(device["id"], "") or found.get(address, "")
    return found, macs


def rows(loaded: LoadedConfig, repo: Repo, view, devices: list, names: dict,
         now: int) -> list[ServiceRow]:
    hosts, macs = host_names(view, devices, names)
    # An address only an integration knows (a container, a VM, a Docker host) has its name there.
    for w in repo.workloads():
        for address in w["addresses"]:
            if address.get("ip") and not hosts.get(address["ip"]):
                hosts[address["ip"]] = w["name"]
    stale = now - loaded.cfg.services.stale_after
    return [ServiceRow(r["address"], hosts.get(r["address"], ""), macs.get(r["address"], ""),
                       r["port"], r["proto"], r["definition"], r["name"], r["category"],
                       r["confidence"], r["product"], r["version"], r["application"],
                       r["evidence"], r["first_seen"], r["last_seen"], r["last_seen"] >= stale)
            for r in repo.services()]


def csv_rows(found: list[ServiceRow]) -> list[list[object]]:
    return [[r.address, r.host, r.port, r.proto, r.name, r.category, r.confidence, r.product,
             r.version, r.application, iso_z(r.first_seen), iso_z(r.last_seen),
             "current" if r.current else "stale"] for r in found]


def snapshot(found: list[ServiceRow], dependencies: list[dict]) -> dict:
    return {"services": [{"address": r.address, "host": r.host, "port": r.port,
                          "proto": r.proto, "rule": r.rule, "name": r.name,
                          "category": r.category, "confidence": r.confidence,
                          "product": r.product, "version": r.version,
                          "application": r.application, "evidence": r.evidence,
                          "first_seen": iso_z(r.first_seen), "last_seen": iso_z(r.last_seen),
                          "current": r.current} for r in found],
            "dependencies": [{"id": d["id"], "kind": d["kind"], "name": d["name"],
                              "members": d["members"]} for d in dependencies]}
