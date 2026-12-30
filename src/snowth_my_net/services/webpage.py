"""Read the first page of an open port nmap could not name: its title and its Server header.

nmap runs its web scripts only on a port it took for a web server, and misses some. One plain
``GET /`` settles it, over TLS or not. The certificate is not checked: nothing secret is sent, and
the answer only names a service. A redirection is not followed: it could lead to another host.
A printer's raw port is never touched: it prints what it gets.
"""

from __future__ import annotations

import asyncio
import contextlib
import html
import re
import ssl

TIMEOUT = 3.0
MAX_PAGE = 64 * 1024
AT_ONCE = 50
PER_HOST = 40                       # pages read on one host, at most
# JetDirect and its kin, LPD, Zebra: whatever is sent there may come out on paper.
NEVER = frozenset({515, 6101, *range(9100, 9110), 9220, 9290, 9291, 9292})
TITLE = re.compile(rb"<title[^<>]{0,200}>([^<]{0,300})</title", re.IGNORECASE | re.DOTALL)
SERVER = re.compile(rb"^server:[ \t]*([^\r\n]{1,200})", re.IGNORECASE | re.MULTILINE)


def _any_certificate() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with contextlib.suppress(ssl.SSLError):          # old equipment: named, not trusted
        context.set_ciphers("DEFAULT:@SECLEVEL=0")
    context.minimum_version = ssl.TLSVersion.TLSv1
    return context


def _text(raw: bytes) -> str:
    text = html.unescape(raw.decode("utf-8", "replace"))
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:300]


async def read(address: str, port: int, context: ssl.SSLContext | None) -> dict | None:
    """What the page says, or ``None`` when no web server answered."""
    host = f"[{address}]" if ":" in address else address
    writer, data = None, b""
    try:
        async with asyncio.timeout(TIMEOUT):
            reader, writer = await asyncio.open_connection(address, port, ssl=context)
            writer.write(f"GET / HTTP/1.1\r\nHost: {host}:{port}\r\nAccept: text/html\r\n"
                         "Connection: close\r\n\r\n".encode())
            while len(data) < MAX_PAGE and b"</title" not in data.lower():
                piece = await reader.read(8192)
                if not piece:
                    break
                data += piece
    except (OSError, TimeoutError, ValueError):       # what was read before is still an answer
        pass
    finally:
        if writer is not None:
            writer.transport.abort()
    if not re.match(rb"HTTP/1\.[01] \d{3}", data):
        return None
    head, _, body = data.partition(b"\r\n\r\n")
    found = {"service": "http", "method": "probed"} | ({"tunnel": "ssl"} if context else {})
    for key, match in (("http_server", SERVER.search(head)), ("http_title", TITLE.search(body))):
        if match and _text(match[1]):
            found[key] = _text(match[1])
    return found


async def _complete(entries: list[tuple[str, dict]], rate: int) -> None:
    room, context = asyncio.Semaphore(AT_ONCE), _any_certificate()

    async def one(address: str, entry: dict) -> None:
        async with room:
            tries = [context] if entry.get("tunnel") == "ssl" else [None, context]
            for how in tries:
                found = await read(address, entry["port"], how)
                # "400: plain HTTP sent to an HTTPS port" is an answer, of the wrong door.
                if found and how is None and (again := await read(address, entry["port"],
                                                                  context)):
                    found = again
                if found:
                    entry.update(found)
                    return

    async with asyncio.TaskGroup() as group:
        asked: dict[str, int] = {}
        for address, entry in entries:
            asked[address] = asked.get(address, 0) + 1
            if entry["port"] in NEVER or asked[address] > PER_HOST:
                continue
            group.create_task(one(address, entry))
            await asyncio.sleep(1 / max(rate, 1))


def complete(entries: list[tuple[str, dict]], rate: int) -> None:
    """Fill in, in place, the ports nmap named from their number only."""
    if entries:
        asyncio.run(_complete(entries, rate))
