"""What the interface switched on or off: the Features page, on top of the configuration.

The configuration file is read-only for the interface (Docker mounts it so). What an admin
chooses on the Features page is written next to the state, in ``features.json``, and wins over
the file until "back to the configuration" removes it. Every command reads it, so that a change
applies from the next collect, export or scan, without a restart: the scheduled commands still
start, and leave at once when their switch is off.
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import re
from pathlib import Path

from snowth_my_net.export.atomic import fresh_temp, replace
from snowth_my_net.logs import get_logger

log = get_logger("features")
STORE_NAME = "features.json"
SWITCHES = ("collect", "export", "push", "follow", "names", "dns", "port_scan")
PROTOCOLS = ["netbios", "llmnr", "mdns"]
MAX_NETWORKS = 200
# The interface never opens more than this at once: a typing mistake must not become a scan of
# the Internet. The configuration file has no such limit.
WIDEST = {4: 8, 6: 32}


class FeatureError(ValueError):
    """``key`` names the message (``feat.err.<key>``), ``values`` fill it."""

    def __init__(self, key: str, **values: object) -> None:
        super().__init__(key)
        self.key, self.values = key, values


def path_of(loaded) -> Path:
    return loaded.paths.state_dir / STORE_NAME


def _read(loaded) -> dict:
    try:
        data = json.loads(path_of(loaded).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    found = {k: v for k, v in data.items() if k in SWITCHES and isinstance(v, bool)}
    if isinstance(data.get("allowed"), list):
        with contextlib.suppress(FeatureError):
            found["allowed"] = [str(n) for n in networks(" ".join(map(str, data["allowed"])))]
    return found


def _write(loaded, data: dict) -> None:
    path = path_of(loaded)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = fresh_temp(path, 0o640)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(data, out, indent=1, sort_keys=True)
        replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def networks(text: str) -> list:
    """The ranges typed in the page; FeatureError for one that is not, or is far too wide."""
    found = []
    for word in re.split(r"[\s,;]+", text.strip()):
        if not word:
            continue
        try:
            network = ipaddress.ip_network(word, strict=False)
        except ValueError:
            raise FeatureError("network", item=word[:60]) from None
        if network.prefixlen < WIDEST[network.version]:
            raise FeatureError("wide", item=str(network), widest=WIDEST[network.version])
        if network not in found:
            found.append(network)
    if not found:
        raise FeatureError("empty")
    if len(found) > MAX_NETWORKS:
        raise FeatureError("many", max=MAX_NETWORKS)
    return found


def base_of(loaded) -> dict:
    """What the configuration file says, as it was before ``apply``."""
    if loaded.base_features is None:
        cfg = loaded.cfg
        loaded.base_features = {
            "follow": cfg.discovery.follow_neighbors, "allowed": list(cfg.discovery.allowed),
            "sweep": list(cfg.discovery.sweep), "names": list(cfg.names.probe),
            "names_networks": list(cfg.names.networks), "dns": cfg.dns.enabled,
            "port_scan": cfg.web.nmap}
    return loaded.base_features


def apply(loaded) -> None:
    """Make the configuration in memory what the file and the interface say together."""
    base = base_of(loaded)
    # web.actions off: the interface changes nothing, the file decides
    data = _read(loaded) if loaded.cfg.web.actions else {}
    cfg = loaded.cfg
    loaded.paused = frozenset(k for k in ("collect", "export", "push") if data.get(k) is False)
    cfg.discovery.follow_neighbors = data.get("follow", base["follow"])
    cfg.dns.enabled = data.get("dns", base["dns"])
    cfg.web.nmap = data.get("port_scan", base["port_scan"])
    cfg.discovery.allowed = ([ipaddress.ip_network(n) for n in data["allowed"]]
                             if "allowed" in data else list(base["allowed"]))
    cfg.discovery.sweep = [n for n in base["sweep"] if "allowed" not in data or any(
        n.version == a.version and n.subnet_of(a) for a in cfg.discovery.allowed)]
    asked = data.get("names", bool(base["names"]))
    cfg.names.probe = (list(base["names"]) or list(PROTOCOLS)) if asked else []
    cfg.names.networks = list(base["names_networks"])
    if "allowed" in data and asked:
        # The ranges of the page hold here too. A list that was just the allowed ranges (the
        # setup form writes that) follows them; one of its own only keeps what is inside.
        kept = [n for n in cfg.names.networks if n]
        if not kept or set(kept) == {n for n in base["allowed"] if n}:
            cfg.names.networks = list(cfg.discovery.allowed)
        else:
            cfg.names.networks = [n if n.subnet_of(a) else a for n in kept
                                  for a in cfg.discovery.allowed
                                  if n.version == a.version and n.overlaps(a)]
            if not cfg.names.networks:        # an empty list would mean "everywhere"
                cfg.names.probe = []
    if asked and not base["names"] and not cfg.names.networks:
        # Turned on here, the question stays where the tool was allowed to go.
        cfg.names.networks = [n for n in cfg.discovery.allowed if n]
        if not cfg.names.networks:            # an empty list would mean "everywhere"
            cfg.names.probe = []


def is_on(loaded, name: str) -> bool:
    cfg = loaded.cfg
    return {"collect": bool(cfg.schedule.collect) and "collect" not in loaded.paused,
            "export": bool(cfg.schedule.export_push) and "export" not in loaded.paused,
            "push": bool(cfg.push.targets) and "push" not in loaded.paused,
            "follow": cfg.discovery.follow_neighbors, "names": bool(cfg.names.probe),
            "dns": cfg.dns.enabled, "port_scan": cfg.web.nmap}[name]


def missing(loaded, name: str) -> bool:
    """True when there is nothing to switch: no schedule, no target in the configuration."""
    cfg = loaded.cfg
    return {"collect": not cfg.schedule.collect, "export": not cfg.schedule.export_push,
            "push": not cfg.push.targets}.get(name, False)


def changed(loaded) -> set[str]:
    """What the interface decided, whatever the file says."""
    return set(_read(loaded)) if loaded.cfg.web.actions else set()


def switch(loaded, name: str, on: bool) -> None:
    if name not in SWITCHES or missing(loaded, name):
        raise FeatureError("unknown")
    if name == "names" and on and not base_of(loaded)["names"] and not (
            loaded.cfg.discovery.allowed or loaded.cfg.names.networks):
        raise FeatureError("ranges")
    _write(loaded, _read(loaded) | {name: on})
    apply(loaded)


def set_allowed(loaded, text: str) -> list:
    found = networks(text)
    _write(loaded, _read(loaded) | {"allowed": [str(n) for n in found]})
    apply(loaded)
    return found


def forget(loaded) -> None:
    """Back to the configuration file."""
    path_of(loaded).unlink(missing_ok=True)
    apply(loaded)
