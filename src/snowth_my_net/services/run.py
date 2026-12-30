"""One service scan: which addresses, in which order, how long, and what is kept.

A scan of a whole network takes long and is visible from afar; this one is meant to run at
night, a little at a time. The addresses are scanned in batches; a run stops at
``services.max_duration`` and remembers where it stopped, so that the next run starts from
there instead of scanning the first batches again and never the last ones.
"""

from __future__ import annotations

import contextlib
import hashlib
import ipaddress
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.enrich import scan
from snowth_my_net.services import settings, sweep
from snowth_my_net.services.identify import Match, Rules
from snowth_my_net.services.identify import load as load_rules

BATCH = 32                        # addresses at a time: a crash or a stop loses little
BATCH_SECONDS = 1800              # and what a batch may take when no port answers
MAX_TARGETS = 65536               # one /16 at most per run, whatever the ranges say
CURSOR_NAME = "services_cursor.json"


@dataclass
class Outcome:
    scanned: int = 0
    up: int = 0
    services: int = 0
    unclaimed: int = 0
    suspect: int = 0
    silent: int = 0                # no port of it answered, not even to refuse
    outside: int = 0               # known, but not where discovery may go: never scanned
    remaining: int = 0             # addresses left for the next run (stopped at max_duration)
    skipped: list[str] = field(default_factory=list)


def rules_for(loaded: LoadedConfig) -> Rules:
    return load_rules(loaded.cfg.services.definitions, loaded.paths.config_file.parent)


def targets(loaded: LoadedConfig, known: list[str]) -> list[str]:
    """The addresses to scan, sorted, each one inside what discovery may query."""
    cfg = loaded.cfg.services
    if cfg.targets == "known":
        wanted = sorted({a for a in known if _is_ip(a)}, key=_order)
    else:
        networks = cfg.ranges or [n for n in loaded.cfg.discovery.allowed if n]
        found: dict[str, None] = {}
        for network in networks:
            hosts = network.hosts() if network.num_addresses > 2 else iter(network)
            for host in hosts:
                found[str(host)] = None
                if len(found) >= MAX_TARGETS:
                    break
            if len(found) >= MAX_TARGETS:
                break
        wanted = list(found)
    allowed, _skipped = scan.in_scope(loaded.cfg, wanted)
    return allowed


def run(loaded: LoadedConfig, known: list[str], vendors: dict[str, str], save,
        clock=time.monotonic, scanner=None) -> Outcome:
    """Scan the next addresses until done or out of time; ``save(results, matches)`` keeps
    each batch as soon as it is done (a stopped run loses nothing it found)."""
    cfg = loaded.cfg.services
    rules = rules_for(loaded)
    wanted = targets(loaded, known)
    outcome = Outcome()
    if cfg.targets == "known":
        outcome.outside = len({a for a in known if _is_ip(a)}) - len(wanted)
    if not wanted:
        return outcome
    cursor_file = loaded.paths.state_dir / CURSOR_NAME
    key = hashlib.sha256("\n".join(wanted).encode()).hexdigest()[:16]
    start = _cursor(cursor_file, key)
    if start >= len(wanted):
        start = 0
    order = wanted[start:] + wanted[:start]          # go on where the last run stopped
    began = clock()
    done = 0
    scanner = scanner or sweep.look
    ports = rules.tcp_ports()
    size = batch_size(cfg.profile, cfg.rate)
    for index in range(0, len(order), size):
        if clock() - began > cfg.max_duration:
            break
        batch = order[index:index + size]
        results = scanner(batch, cfg.profile, rate=cfg.rate, http=cfg.http_probe, ports=ports,
                          known=set(known))
        matches: dict[str, list[tuple[dict, Match]]] = {}
        for host in results:
            outcome.scanned += 1
            if host["status"] == "suspect":
                outcome.suspect += 1                  # a device in the path answered for it
                continue
            if host["status"] != "ok":
                outcome.silent += 1
                continue
            outcome.up += 1
            found = [(port, rules.identify(port, vendors.get(host["address"], "")))
                     for port in host["ports"]]
            matches[host["address"]] = found
            outcome.services += sum(1 for _p, m in found if m.rule)
            outcome.unclaimed += sum(1 for _p, m in found if not m.rule)
        save(results, matches)
        done += len(batch)
        _write_cursor(cursor_file, key, (start + done) % len(wanted))
    outcome.remaining = len(wanted) - done
    if outcome.remaining == 0:
        _write_cursor(cursor_file, key, 0)
    return outcome


def batch_size(profile: str, rate: int) -> int:
    """Fewer addresses at a time when the rate is low or the ports many: a run looks at the
    clock between two batches only."""
    one = sweep.seconds(1, settings.PORTS[profile], rate)
    return max(1, min(BATCH, BATCH_SECONDS // one))


def _cursor(path: Path, key: str) -> int:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    return int(data.get("next", 0)) if data.get("key") == key else 0


def _write_cursor(path: Path, key: str, position: int) -> None:
    with contextlib.suppress(OSError):               # a read-only state: start over next time
        path.write_text(json.dumps({"key": key, "next": position}), encoding="utf-8")


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def _order(text: str) -> tuple[int, int]:
    ip = ipaddress.ip_address(text)
    return ip.version, int(ip)
