"""A Docker socket proxy that answers two questions and nothing else.

The Docker socket is root on its host. A general-purpose proxy that allows "containers" still
lets through ``GET /containers/<id>/json``, whose answer holds every environment variable of a
container — passwords, tokens. This one forwards exactly ``GET /containers/json?all=1`` and
``GET /info`` (any API version prefix), and trims both answers to the fields snowth reads before
they leave: no environment, no mount, no label but the Compose project and service, no registry
or proxy setting of the engine. Anything else is refused with 403, without reaching the socket.

    snowth_my_net docker-proxy --listen 0.0.0.0 --port 2375 --socket /var/run/docker.sock
"""

from __future__ import annotations

import json
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from snowth_my_net.integrations.client import Client, IntegrationError
from snowth_my_net.integrations.docker import name_images

VERSION = re.compile(r"^/v\d+\.\d+(/.*)$")
INFO_FIELDS = ("Name", "ServerVersion", "OperatingSystem", "NCPU", "MemTotal", "Containers")
CONTAINER_FIELDS = ("Id", "Names", "Image", "State", "Status", "Ports")
KEPT_LABELS = ("com.docker.compose.project", "com.docker.compose.service")


def trim_info(info: dict) -> dict:
    return {key: info.get(key) for key in INFO_FIELDS if key in info}


def trim_containers(items: list) -> list:
    kept = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        entry = {key: item.get(key) for key in CONTAINER_FIELDS if key in item}
        labels = item.get("Labels") or {}
        entry["Labels"] = {k: labels[k] for k in KEPT_LABELS if isinstance(labels, dict)
                           and k in labels}
        networks = ((item.get("NetworkSettings") or {}).get("Networks") or {})
        entry["NetworkSettings"] = {"Networks": {
            str(name): {"IPAddress": net.get("IPAddress"), "MacAddress": net.get("MacAddress")}
            for name, net in networks.items() if isinstance(net, dict)}}
        kept.append(entry)
    return kept


def answer_for(path: str, query: str, upstream: Client) -> tuple[int, object]:
    """``(status, JSON body)`` for one request line; the socket is asked only when allowed."""
    match = VERSION.match(path)
    route = match.group(1) if match else path
    if route == "/info" and not query:
        return HTTPStatus.OK, trim_info(upstream.get("/v1.40/info"))
    if route == "/containers/json" and parse_qs(query) in ({}, {"all": ["1"]}):
        items = upstream.get("/v1.40/containers/json", {"all": "1"})
        name_images(items, upstream)       # inspected on this side: only the name goes out
        return HTTPStatus.OK, trim_containers(items)
    return HTTPStatus.FORBIDDEN, {"message": "refused by the snowth_my_net docker proxy"}


class Handler(BaseHTTPRequestHandler):
    server_version = "snowth-docker-proxy"
    sys_version = ""

    def do_GET(self) -> None:              # name imposed by BaseHTTPRequestHandler
        parsed = urlparse(self.path)
        try:
            status, body = answer_for(parsed.path, parsed.query, self.server.upstream)
        except IntegrationError as exc:
            status, body = HTTPStatus.BAD_GATEWAY, {"message": str(exc)}
        self.reply(status, body)

    def refuse(self) -> None:
        self.reply(HTTPStatus.FORBIDDEN, {"message": "only GET is answered"})

    do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = refuse

    def reply(self, status: int, body: object) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args: object) -> None:
        return


class ProxyServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], socket_path: str) -> None:
        super().__init__(address, Handler)
        self.upstream = Client(f"unix://{socket_path}", {})


def serve(listen: str, port: int, socket_path: str) -> int:
    server = ProxyServer((listen, port), socket_path)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
