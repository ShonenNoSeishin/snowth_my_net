"""Docker and Podman: the containers of an engine, their networks, addresses and ports.

Two GETs (``/containers/json?all=1`` and ``/info``), the same on Docker and on Podman's
compatible API. Of the labels, only the Compose project and service are kept: the others hold
host paths and build details that a map does not need and a report should not carry.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from snowth_my_net.config.schema import DockerCfg
from snowth_my_net.integrations.client import Client, IntegrationError

COMPOSE_PROJECT = "com.docker.compose.project"
COMPOSE_SERVICE = "com.docker.compose.service"
API = "v1.40"                        # the oldest Docker this reads; Podman answers it too


@dataclass
class Workload:
    id: str
    kind: str
    name: str
    host: str = ""
    state: str = ""
    image: str = ""
    stack: str = ""
    addresses: list[dict] = field(default_factory=list)
    ports: list[dict] = field(default_factory=list)
    details: dict = field(default_factory=dict)


def client_for(cfg: DockerCfg, secrets_dir) -> Client:
    def secret(name: str | None) -> str | None:
        if not name:
            return None
        path = secrets_dir / name if not name.startswith("/") else name
        return str(path)

    cert = (secret(cfg.cert_file), secret(cfg.key_file)) if cfg.cert_file else None
    return Client(cfg.url, {}, ca_file=secret(cfg.ca_file), client_cert=cert)


def name_images(items: list, client: Client) -> None:
    """Replace, in place, an image given as ``sha256:…`` by the name the container was made
    from. The list says the digest once the tag has moved to a newer image (a rebuild); only
    the inspection still holds the name. Its answer also holds the environment: one field is
    read and the rest dropped here. An engine or a proxy that refuses it leaves a short digest.
    """
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not str(item.get("Image") or "").startswith("sha256:"):
            continue
        name = ""
        try:
            detail = client.get(f"/{API}/containers/{item.get('Id')}/json")
            name = str((detail.get("Config") or {}).get("Image") or "")
        except (IntegrationError, AttributeError):
            pass
        item["Image"] = name if name and not name.startswith("sha256:") else str(
            item["Image"])[:19]


def read(cfg: DockerCfg, client: Client) -> list[Workload]:
    """Every container of the engine, running or not, plus the engine itself as a node."""
    info = client.get(f"/{API}/info")
    containers = client.get(f"/{API}/containers/json", {"all": "1"})
    if not isinstance(info, dict) or not isinstance(containers, list):
        raise IntegrationError(f"docker {cfg.name}: an answer of an unexpected shape")
    name_images(containers, client)
    engine = str(info.get("Name") or cfg.name)
    found = [Workload(f"engine:{engine}", "node", engine, "", "running",
                      f"{info.get('OperatingSystem') or ''}".strip(), "",
                      [{"ip": cfg.host_address, "mac": "", "network": "host"}]
                      if cfg.host_address else [], [],
                      {"engine": "podman" if "podman" in str(info.get("ServerVersion", "")
                                                              ).lower() else "docker",
                       "version": str(info.get("ServerVersion") or ""),
                       "containers": int(info.get("Containers") or 0),
                       "cpus": int(info.get("NCPU") or 0),
                       "memory": int(info.get("MemTotal") or 0)})]
    for item in containers:
        if not isinstance(item, dict):
            continue
        names = [str(n).lstrip("/") for n in item.get("Names") or []]
        labels = item.get("Labels") or {}
        networks = ((item.get("NetworkSettings") or {}).get("Networks") or {})
        addresses = [{"ip": str(net.get("IPAddress") or ""),
                      "mac": str(net.get("MacAddress") or "").lower(), "network": str(name)}
                     for name, net in networks.items()
                     if isinstance(net, dict) and net.get("IPAddress")]
        ports, seen = [], set()
        for p in item.get("Ports") or []:
            if not isinstance(p, dict) or not p.get("PrivatePort"):
                continue
            key = (int(p["PrivatePort"]), str(p.get("Type") or "tcp"),
                   int(p.get("PublicPort") or 0))
            if key in seen:                      # published on 0.0.0.0 and :: : one port
                continue
            seen.add(key)
            ports.append({"port": key[0], "proto": key[1], "published": key[2]})
        found.append(Workload(
            str(item.get("Id") or "")[:12], "container", names[0] if names else "?", engine,
            str(item.get("State") or ""), str(item.get("Image") or ""),
            str(labels.get(COMPOSE_PROJECT) or ""), addresses, ports,
            {"service": str(labels.get(COMPOSE_SERVICE) or ""),
             "status": str(item.get("Status") or "")}))
    return found
