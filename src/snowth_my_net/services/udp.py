"""The few UDP services that answer a harmless question: DNS, NTP, SNMP, SIP.

An open UDP port says nothing by itself, so each is asked one thing in its own protocol, and only
a reply that is right for that question counts. No secret is sent: the SNMP question is the
discovery every SNMPv3 agent answers before any user is known (RFC 3414, section 4).
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable

TIMEOUT = 1.0
TRIES = 2

# A get-request without user nor engine id: the agent answers with its own engine id.
SNMP = bytes.fromhex(
    "303e020103" "3011" "020400000000" "020300ffe3" "040104" "020103"
    "0410300e0400020100020100040004000400"
    "3014" "0400" "0400" "a00e" "020400000000" "020100" "020100" "3000")


def _dns(ident: bytes, _address: str) -> bytes:
    return ident[:2] + bytes.fromhex("0100000100000000000000" "00020001")     # NS of the root


def _ntp(ident: bytes, _address: str) -> bytes:
    return b"\x23" + bytes(39) + ident + ident                # version 4, client; our timestamp


def _snmp(ident: bytes, _address: str) -> bytes:
    return SNMP.replace(bytes(4), b"\x01" + ident[1:])


def _sip(ident: bytes, address: str) -> bytes:
    host, call = f"[{address}]" if ":" in address else address, ident.hex()
    return (f"OPTIONS sip:{host} SIP/2.0\r\nVia: SIP/2.0/UDP 0.0.0.0;rport;branch=z9hG4bK{call}\r\n"
            f"From: <sip:scan@invalid>;tag={call}\r\nTo: <sip:{host}>\r\nCall-ID: {call}\r\n"
            "CSeq: 1 OPTIONS\r\nMax-Forwards: 1\r\nContent-Length: 0\r\n\r\n").encode()


# port: (nmap's name for the service, the question, is this the answer to it?)
QUESTIONS: dict[int, tuple[str, Callable, Callable[[bytes, bytes], bool]]] = {
    53: ("domain", _dns, lambda i, r: len(r) >= 12 and r[:2] == i[:2] and r[2] & 0x80 != 0),
    123: ("ntp", _ntp, lambda i, r: len(r) >= 48 and r[0] & 7 == 4 and r[24:32] == i + i),
    161: ("snmp", _snmp, lambda i, r: r[:1] == b"\x30" and b"\x02\x04\x01" + i[1:] in r),
    5060: ("sip", _sip, lambda i, r: r.startswith(b"SIP/2.0 ") and i.hex().encode() in r),
}


class _Ask(asyncio.DatagramProtocol):
    def __init__(self, good: Callable[[bytes], bool]) -> None:
        self.good, self.done = good, asyncio.get_running_loop().create_future()

    def datagram_received(self, data: bytes, _addr) -> None:
        if not self.done.done() and self.good(data):
            self.done.set_result(True)

    def error_received(self, _exc: Exception) -> None:         # "port unreachable": not there
        if not self.done.done():
            self.done.set_result(False)


async def ask(address: str, port: int, target: int | None = None) -> dict | None:
    """The port as a scan result, when it gave the right answer."""
    name, question, good = QUESTIONS[port]
    ident = os.urandom(4)
    try:
        transport, waiting = await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: _Ask(lambda reply: good(ident, reply)), remote_addr=(address, target or port))
    except OSError:
        return None
    try:
        transport.sendto(question(ident, address))
        if not await asyncio.wait_for(waiting.done, TIMEOUT):
            return None
    except (OSError, TimeoutError):
        return None
    finally:
        transport.close()
    return {"port": port, "proto": "udp", "state": "open", "service": name, "product": "",
            "version": "", "method": "probed"}


async def _sweep(addresses: list[str], rate: int) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = {a: [] for a in addresses}
    room = asyncio.Semaphore(200)

    async def one(address: str, port: int) -> None:
        async with room:
            for _ in range(TRIES):
                entry = await ask(address, port)
                if entry:
                    found[address].append(entry)
                    return

    async with asyncio.TaskGroup() as group:
        for port in QUESTIONS:
            for address in addresses:
                group.create_task(one(address, port))
                await asyncio.sleep(1 / max(rate, 1))
    return {a: sorted(entries, key=lambda e: e["port"]) for a, entries in found.items()}


def sweep(addresses: list[str], rate: int) -> dict[str, list[dict]]:
    return asyncio.run(_sweep(addresses, rate))
