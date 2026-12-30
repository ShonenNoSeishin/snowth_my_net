"""Two passes over a batch of addresses: find the open ports, then ask only those what they are.

The first pass is a plain TCP connection to every port a service of ours may use, short and at
a capped rate; it needs no privilege and no answer to a ping. The second is nmap, on the ports
found open. An address the tool already saw alive (SNMP, ARP) is taken at its word. One that
only comes from a range must say something in some protocol: a firewall that completes the
connection for every address of a network does not make hosts of them.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import ipaddress
import itertools
import socket
from collections.abc import Callable, Iterable

from snowth_my_net.enrich import scan
from snowth_my_net.services import udp, webpage

TIMEOUT = 0.8                      # seconds a port has to accept
TRIES = 2                          # a silent port is tried again once: a packet gets lost
PENDING = 400                      # connections waiting at once, at most
TOP = {"quick": 100, "common": 1000}


@functools.lru_cache(maxsize=8)
def ports_of(profile: str, more: frozenset[int] = frozenset()) -> tuple[int, ...]:
    """The usual ports of the profile, and every port a definition names."""
    if profile == "all":
        return tuple(range(1, 65536))
    return tuple(sorted(more | set(scan.top_ports(TOP[profile]))))


def seconds(addresses: int, ports: int, rate: int) -> int:
    """How long the first pass may take, when no port answers."""
    return int(addresses * ports * TRIES / max(rate, 1)) + 1


async def _sweep(addresses: list[str], ports: Iterable[int], rate: int,
                 connect: Callable) -> dict[str, tuple[set[int], int]]:
    found: dict[str, tuple[set[int], int]] = {a: (set(), 0) for a in addresses}
    loop = asyncio.get_running_loop()
    began, started = loop.time(), itertools.count()
    room = asyncio.Semaphore(PENDING)

    async def turn() -> None:
        """Wait for the next start the rate allows, retries included."""
        wait = began + next(started) / rate - loop.time()
        if wait > 0:
            await asyncio.sleep(wait)

    async def ask(address: str, port: int) -> None:
        try:
            for attempt in range(TRIES):
                if attempt:
                    await turn()
                try:
                    _reader, writer = await asyncio.wait_for(connect(address, port), TIMEOUT)
                except TimeoutError:
                    continue
                except ConnectionRefusedError:
                    opened, refused = found[address]
                    found[address] = (opened, refused + 1)
                    return
                except OSError:                       # no route, or filtered with an answer
                    return
                found[address][0].add(port)
                writer.transport.abort()              # nothing is sent: only "it is open"
                return
        finally:
            room.release()

    async with asyncio.TaskGroup() as group:
        for port in ports:                            # one port of each host in turn: the rate
            for address in addresses:                 # is spread over the batch
                await room.acquire()
                await turn()
                group.create_task(ask(address, port))
    return found


def sweep(addresses: list[str], ports: Iterable[int], rate: int,
          connect: Callable = asyncio.open_connection) -> dict[str, tuple[set[int], int]]:
    """``{address: (open ports, how many refused)}``: a refusal is a host that is there."""
    return asyncio.run(_sweep([str(ipaddress.ip_address(a)) for a in addresses], ports, rate,
                              connect))


def _usual_name(port: int) -> str:
    with contextlib.suppress(OSError):
        return socket.getservbyport(port, "tcp")
    return ""


def spoke(port: dict) -> bool:
    """True when something behind the port answered, beyond accepting the connection."""
    return bool(port.get("http_title") or port.get("http_server") or (
        port.get("method") == "probed" and port.get("service") != "tcpwrapped"))


def look(addresses: list[str], profile: str, rate: int, http: bool, ports: frozenset[int],
         known: set[str]) -> list[dict]:
    """One result per address, as ``scan.run`` gives them."""
    found = sweep(addresses, ports_of(profile, ports), rate)
    said = udp.sweep(addresses, rate)
    details: dict[str, dict[int, dict]] = {}
    some = [a for a in addresses if found[a][0]]
    if some and profile != "quick":
        union = sorted(set().union(*(found[a][0] for a in some)))
        for host in scan.identify(some, union, rate, http):
            details[host["address"]] = {p["port"]: p for p in host["ports"]}
        if http:
            webpage.complete([(address, p) for address, read in details.items()
                              for number, p in read.items() if number in found[address][0]
                              and p.get("method") != "probed"], rate)
    results = []
    for address in addresses:
        opened, refused = found[address]
        read = details.get(address, {})
        entries = [read.get(p) or {"port": p, "proto": "tcp", "state": "open",
                                   "service": _usual_name(p), "product": "", "version": "",
                                   "method": "table"} for p in sorted(opened)] + said[address]
        result = {"address": address, "profile": profile, "seconds": 0.0, "ports": entries,
                  "status": "ok" if entries or refused else "down",
                  "detail": "" if entries else "no port open" if refused else "no answer"}
        if entries and profile != "quick" and address not in known and not any(
                map(spoke, entries)):
            result |= {"status": "suspect", "detail": "it accepts connections and says nothing: "
                       "a firewall or proxy in the path probably answers for it"}
        results.append(result)
    scan.flag_shared(results, spoke)
    return results
