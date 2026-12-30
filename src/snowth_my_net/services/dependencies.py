"""Which service calls which: typed by a person, never guessed.

Two kinds, the same as Scanopy's: a path (each service calls the next one) and a hub (the first
one serves all the others). The members are services by address, port and protocol, so that a
dependency survives a scan that did not find one of them.
"""

from __future__ import annotations

import re
from ipaddress import ip_address
from itertools import pairwise

KINDS = ("path", "hub")
MAX_MEMBERS, MAX_DEPENDENCIES, MAX_NAME = 12, 500, 64
KEY = re.compile(r"\[?([0-9A-Fa-f:.]{2,45})\]?:([0-9]{1,5})(?:/(tcp|udp))?")


class DependencyError(ValueError):
    """``args[0]`` names the message (``dep.err.<key>``)."""

    def __init__(self, key: str, **values: object) -> None:
        super().__init__(key)
        self.key, self.values = key, values


def parse_key(text: str) -> str:
    """``192.0.2.10:443`` -> ``192.0.2.10:443/tcp``, as services and members are written."""
    found = KEY.fullmatch(text.strip())
    try:
        address = str(ip_address(found[1])) if found else ""
    except ValueError:
        address = ""
    if not address or not 0 < int(found[2]) < 65536:
        raise DependencyError("member", item=text.strip()[:60])
    return f"{address}:{int(found[2])}/{found[3] or 'tcp'}"


def check(kind: str, name: str, members: list[str], count: int) -> tuple[str, str, list[str]]:
    """What ``repo.add_dependency`` takes, or DependencyError. ``count``: how many there are."""
    name = " ".join(name.split())
    if kind not in KINDS:
        raise DependencyError("kind")
    if len(name) > MAX_NAME or not name.isprintable():
        raise DependencyError("name", max=MAX_NAME)
    keys = [parse_key(m) for m in members if m.strip()]
    if len(keys) < 2 or len(keys) > MAX_MEMBERS:
        raise DependencyError("few", max=MAX_MEMBERS)
    if len(set(keys)) != len(keys):
        raise DependencyError("twice")
    if count >= MAX_DEPENDENCIES:
        raise DependencyError("many", max=MAX_DEPENDENCIES)
    return kind, name, keys


def pairs(dependency: dict) -> list[tuple[str, str]]:
    """The lines to draw: who calls whom."""
    members = dependency["members"]
    if dependency["kind"] == "hub":                  # the others call the first one
        return [(other, members[0]) for other in members[1:]]
    return list(pairwise(members))
