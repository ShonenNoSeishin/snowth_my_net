"""Read every integration that is on, keep what each one lists, and the services it states.

Each integration is read on its own: one that fails (a token revoked, a host down) says why and
leaves the others alone. A container's ports become services at once: the image it runs from
names them with certainty, without a single packet sent to it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.integrations import docker, proxmox, store
from snowth_my_net.integrations.client import IntegrationError
from snowth_my_net.services.identify import Rules

log = logging.getLogger("snowth_my_net.integrations")
FORGET_AFTER = 30 * 86400            # a workload no source listed for a month is forgotten


@dataclass
class Result:
    name: str
    kind: str
    workloads: int = 0
    services: int = 0
    error: str = ""
    verified: bool = True


def read_one(loaded: LoadedConfig, integration: store.Integration) -> list[docker.Workload]:
    if integration.problems:
        raise IntegrationError("; ".join(integration.problems))
    if integration.kind == "docker":
        client = docker.client_for(integration.cfg, loaded.paths.secrets_dir)
        client.insecure = integration.cfg.insecure
        return docker.read(integration.cfg, client)
    from snowth_my_net.config.secrets import SecretError

    try:
        token = store.token_of(loaded, integration)
    except SecretError as exc:
        raise IntegrationError(str(exc)) from None
    client = proxmox.client_for(integration.cfg, token, loaded.paths.secrets_dir)
    client.insecure = integration.cfg.insecure
    return proxmox.read(integration.cfg, client)


def container_services(integration: store.Integration, found: list[docker.Workload],
                       rules: Rules) -> dict:
    """``{address: [(port dict, Match)]}`` for the ports of the containers."""
    matches: dict[str, list] = {}
    host = getattr(integration.cfg, "host_address", "")
    for w in found:
        if w.kind != "container" or w.state != "running":
            continue
        for p in w.ports:
            entry = {"port": p["published"] or p["port"], "proto": p["proto"], "service": "",
                     "product": w.image}
            match = rules.identify({**entry, "product": ""}, image=w.image)
            if p["published"] and host:
                matches.setdefault(host, []).append((entry, match))
            for address in w.addresses:
                if address.get("ip"):
                    inside = {**entry, "port": p["port"]}
                    matches.setdefault(address["ip"], []).append((inside, match))
    return matches


def run(loaded: LoadedConfig, repo, now: int, only: str | None = None) -> list[Result]:
    from snowth_my_net.services.run import rules_for

    rules = rules_for(loaded)
    results = []
    for integration in store.every(loaded):
        if not integration.enabled or (only and integration.name != only):
            continue
        result = Result(integration.name, integration.kind, verified=integration.verified)
        if not integration.verified:
            log.warning("integration %s: the server's certificate is NOT verified (insecure): "
                        "its token can be read by whoever sits in the path", integration.name)
        try:
            found = read_one(loaded, integration)
        except IntegrationError as exc:
            result.error = str(exc)
            log.warning("integration %s: %s", integration.name, exc)
            results.append(result)
            continue
        except Exception as exc:              # an answer of a shape nobody expected
            result.error = f"unexpected answer ({type(exc).__name__})"
            log.exception("integration %s: unexpected failure", integration.name)
            results.append(result)
            continue
        repo.save_workloads(integration.source, found, now)
        result.workloads = sum(1 for w in found if w.kind != "node")
        if integration.kind == "docker":
            matches = container_services(integration, found, rules)
            repo.save_container_services(matches, now)
            result.services = sum(len(v) for v in matches.values())
        log.info("integration %s: %d workload(s), %d service(s)", integration.name,
                 result.workloads, result.services)
        results.append(result)
    repo.forget_workloads(now - FORGET_AFTER)
    if results:
        store.save_status(loaded, {r.name: {"at": now, "error": r.error,
                                             "workloads": r.workloads, "services": r.services}
                                    for r in results})
    return results
