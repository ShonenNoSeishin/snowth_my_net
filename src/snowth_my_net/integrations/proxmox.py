"""Proxmox VE: the nodes of a cluster, its virtual machines and LXC containers, with addresses.

Read with an API token (``Authorization: PVEAPIToken=user@realm!id=secret``); the PVEAuditor
role reads everything here. The addresses of a VM come from its guest agent, when it runs one
and the token may ask it; otherwise only the MACs of its configuration are known, which is
enough to find the VM in the ARP tables the switches give.
"""

from __future__ import annotations

import re

from snowth_my_net.config.schema import ProxmoxCfg
from snowth_my_net.integrations.client import Client, IntegrationError, normalize_fingerprint
from snowth_my_net.integrations.docker import Workload

NIC = re.compile(r"(?:^|,)(?:virtio|e1000e?|rtl8139|vmxnet3|hwaddr)=([0-9A-Fa-f:]{17})")
MAX_GUESTS = 2000


def client_for(cfg: ProxmoxCfg, token: str, secrets_dir) -> Client:
    if "!" not in token or "=" not in token:
        raise IntegrationError(f"proxmox {cfg.name}: the token must read user@realm!id=secret")
    ca = None
    if cfg.ca_file:
        ca = str(secrets_dir / cfg.ca_file) if not cfg.ca_file.startswith("/") else cfg.ca_file
    return Client(cfg.url.rstrip("/") + "/api2/json", {"Authorization": f"PVEAPIToken={token}"},
                  ca_file=ca,
                  fingerprint=normalize_fingerprint(cfg.fingerprint) if cfg.fingerprint else None)


def _data(answer) -> list | dict:
    if not isinstance(answer, dict) or "data" not in answer:
        raise IntegrationError("proxmox: an answer without 'data'")
    return answer["data"]


def read(cfg: ProxmoxCfg, client: Client) -> list[Workload]:
    found: list[Workload] = []
    nodes = _data(client.get("/nodes"))
    for node in nodes if isinstance(nodes, list) else []:
        if not isinstance(node, dict):
            continue
        name = str(node.get("node") or "")
        found.append(Workload(f"node:{name}", "node", name, "", str(node.get("status") or ""),
                              "Proxmox VE", "", [], [],
                              {"cpus": int(node.get("maxcpu") or 0),
                               "memory": int(node.get("maxmem") or 0)}))
    guests = _data(client.get("/cluster/resources", {"type": "vm"}))
    for guest in (guests if isinstance(guests, list) else [])[:MAX_GUESTS]:
        if not isinstance(guest, dict):
            continue
        kind = "lxc" if guest.get("type") == "lxc" else "vm"
        node, vmid = str(guest.get("node") or ""), str(guest.get("vmid") or "")
        if not node or not vmid.isdigit():
            continue
        running = guest.get("status") == "running"
        try:
            addresses = _addresses(client, kind, node, vmid, running)
        except (AttributeError, TypeError, ValueError):
            addresses = []                  # an odd answer for one guest leaves the others
        found.append(Workload(
            vmid, kind, str(guest.get("name") or f"{kind} {vmid}"), node,
            str(guest.get("status") or ""), "", str(guest.get("pool") or ""), addresses, [],
            {"cpus": int(guest.get("maxcpu") or 0), "memory": int(guest.get("maxmem") or 0),
             "template": bool(guest.get("template"))}))
    return found


def _addresses(client: Client, kind: str, node: str, vmid: str, running: bool) -> list[dict]:
    """The guest's addresses (agent or LXC interfaces), else the MACs of its configuration."""
    found: list[dict] = []
    path = "qemu" if kind == "vm" else "lxc"
    if running:
        try:
            if kind == "lxc":
                interfaces = _data(client.get(f"/nodes/{node}/lxc/{vmid}/interfaces"))
                for nic in interfaces if isinstance(interfaces, list) else []:
                    if not isinstance(nic, dict):
                        continue
                    for key in ("inet", "inet6"):
                        ip = str(nic.get(key) or "").split("/")[0]
                        if ip and nic.get("name") != "lo":
                            found.append({"ip": ip, "mac": str(nic.get("hwaddr") or "").lower(),
                                          "network": str(nic.get("name") or "")})
            else:
                answer = _data(client.get(f"/nodes/{node}/qemu/{vmid}/agent/"
                                          "network-get-interfaces"))
                for nic in (answer.get("result") or []) if isinstance(answer, dict) else []:
                    if not isinstance(nic, dict) or nic.get("name") == "lo":
                        continue
                    for address in nic.get("ip-addresses") or []:
                        if not isinstance(address, dict):
                            continue
                        ip = str(address.get("ip-address") or "")
                        if ip and not ip.startswith(("127.", "::1", "fe80")):
                            found.append({"ip": ip,
                                          "mac": str(nic.get("hardware-address") or "").lower(),
                                          "network": str(nic.get("name") or "")})
        except IntegrationError:
            pass                    # no agent, or the token may not ask it: the MACs below
    if found:
        return found
    try:
        config = _data(client.get(f"/nodes/{node}/{path}/{vmid}/config"))
    except IntegrationError:
        return []
    for key, value in (config.items() if isinstance(config, dict) else []):
        if re.fullmatch(r"net\d+", key):
            match = NIC.search(str(value))
            bridge = re.search(r"bridge=([\w.-]+)", str(value))
            if match:
                found.append({"ip": "", "mac": match.group(1).lower(),
                              "network": bridge.group(1) if bridge else key})
    return found
