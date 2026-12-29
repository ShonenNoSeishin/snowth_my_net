"""Integrations: Docker, Podman and Proxmox read through a GET-only client whose TLS is checked."""

from __future__ import annotations

import datetime
import hashlib
import http.server
import json
import ssl
import threading
import urllib.error
import urllib.parse
from http import HTTPStatus

import pytest

from snowth_my_net.config.schema import DockerCfg, ProxmoxCfg
from snowth_my_net.integrations import docker, proxmox, store
from snowth_my_net.integrations import run as integrations_run
from snowth_my_net.integrations.client import (
    Client,
    IntegrationError,
    normalize_fingerprint,
    peek_certificate,
)
from snowth_my_net.services.identify import load as load_rules
from tests.unit import test_web_roles
from tests.unit.test_cov_views import build_state, make_loaded
from tests.unit.test_cov_web_auth import browser, sign_in

site_with_roles = test_web_roles.roles_site          # the fixture, under a name of its own


class Canned:
    """A client that answers from a dict ``{path: answer}``; an Exception answer is raised."""

    def __init__(self, answers):
        self.answers = answers
        self.asked = []

    def get(self, path, query=None):
        self.asked.append(path)
        for key, answer in self.answers.items():
            if path.endswith(key):
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise IntegrationError(f"{path} answered 404")


# --------------------------------------------------------------------------- Docker


DOCKER_INFO = {"Name": "host1", "ServerVersion": "29.0", "OperatingSystem": "Debian",
               "NCPU": 4, "MemTotal": 8 << 30, "Containers": 2}
CONTAINERS = [
    {"Id": "a" * 64, "Names": ["/grafana"], "Image": "grafana/grafana:11", "State": "running",
     "Status": "Up", "Labels": {"com.docker.compose.project": "monitoring",
                                "com.docker.compose.service": "grafana",
                                "com.docker.compose.project.working_dir": "/home/secret/path"},
     "Ports": [{"PrivatePort": 3000, "PublicPort": 3000, "Type": "tcp", "IP": "0.0.0.0"},
               {"PrivatePort": 3000, "PublicPort": 3000, "Type": "tcp", "IP": "::"}],
     "NetworkSettings": {"Networks": {"mon": {"IPAddress": "172.20.0.2",
                                              "MacAddress": "02:42:AC:14:00:02"}}}},
    {"Id": "b" * 64, "Names": ["/old"], "Image": "postgres:16", "State": "exited",
     "Labels": {}, "Ports": [], "NetworkSettings": {"Networks": {}}},
]


def test_docker_lists_the_engine_and_its_containers_without_their_paths():
    cfg = DockerCfg("lab", host_address="192.0.2.10")
    found = docker.read(cfg, Canned({"/info": DOCKER_INFO, "/containers/json": CONTAINERS}))
    engine, grafana, old = found
    assert engine.kind == "node" and engine.addresses[0]["ip"] == "192.0.2.10"
    assert (grafana.name, grafana.stack, grafana.details["service"]) == (
        "grafana", "monitoring", "grafana")
    assert grafana.ports == [{"port": 3000, "proto": "tcp", "published": 3000}]   # one, not two
    assert grafana.addresses[0] == {"ip": "172.20.0.2", "mac": "02:42:ac:14:00:02",
                                    "network": "mon"}
    assert "secret" not in json.dumps([w.__dict__ for w in found])          # no label kept
    assert old.state == "exited"


def test_a_container_image_names_its_services_with_certainty():
    cfg = DockerCfg("lab", host_address="192.0.2.10")
    found = docker.read(cfg, Canned({"/info": DOCKER_INFO, "/containers/json": CONTAINERS}))
    matches = integrations_run.container_services(
        store.Integration("docker", cfg, "configuration"), found, load_rules())
    assert set(matches) == {"192.0.2.10", "172.20.0.2"}           # published, and inside
    port, match = matches["192.0.2.10"][0]
    assert port["port"] == 3000 and match.rule == "grafana" and match.confidence == "certain"
    assert all(m.rule != "postgresql" for found in matches.values() for _p, m in found)  # exited


# --------------------------------------------------------------------------- Proxmox


def test_proxmox_lists_nodes_vms_and_lxc_with_what_it_knows_of_their_addresses():
    answers = {
        "/nodes": {"data": [{"node": "pve1", "status": "online", "maxcpu": 16,
                             "maxmem": 64 << 30}]},
        "/cluster/resources": {"data": [
            {"type": "qemu", "vmid": 101, "node": "pve1", "name": "web", "status": "running",
             "pool": "prod"},
            {"type": "qemu", "vmid": 102, "node": "pve1", "name": "noagent",
             "status": "running"},
            {"type": "lxc", "vmid": 201, "node": "pve1", "name": "dns", "status": "running"}]},
        "/qemu/101/agent/network-get-interfaces": {"data": {"result": [
            {"name": "lo", "ip-addresses": [{"ip-address": "127.0.0.1"}]},
            {"name": "eth0", "hardware-address": "BC:24:11:00:00:01",
             "ip-addresses": [{"ip-address": "192.0.2.21"}, {"ip-address": "fe80::1"}]}]}},
        "/qemu/102/agent/network-get-interfaces": IntegrationError("500 no agent"),
        "/qemu/102/config": {"data": {"net0": "virtio=BC:24:11:00:00:02,bridge=vmbr0"}},
        "/lxc/201/interfaces": {"data": [{"name": "eth0", "hwaddr": "bc:24:11:00:00:03",
                                          "inet": "192.0.2.53/24"}]},
    }
    found = {w.name: w for w in proxmox.read(ProxmoxCfg("pve", "https://x:8006"),
                                             Canned(answers))}
    assert found["pve1"].kind == "node"
    assert found["web"].addresses == [{"ip": "192.0.2.21", "mac": "bc:24:11:00:00:01",
                                       "network": "eth0"}]
    assert found["web"].stack == "prod"
    assert found["noagent"].addresses == [{"ip": "", "mac": "bc:24:11:00:00:02",
                                           "network": "vmbr0"}]
    assert found["dns"].kind == "lxc" and found["dns"].addresses[0]["ip"] == "192.0.2.53"


def test_a_proxmox_token_must_have_its_shape():
    with pytest.raises(IntegrationError, match="user@realm!id=secret"):
        proxmox.client_for(ProxmoxCfg("pve", "https://x:8006"), "just-a-secret", None)
    client = proxmox.client_for(ProxmoxCfg("pve", "https://x:8006", fingerprint="AB" * 32),
                                "u@pve!t=s", None)
    assert client.headers["Authorization"] == "PVEAPIToken=u@pve!t=s"
    assert client.fingerprint == "ab" * 32


# --------------------------------------------------------------------------- TLS


@pytest.fixture(scope="module")
def tls_server(tmp_path_factory):
    """A local https server with a self-signed certificate, answering JSON to every GET."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    folder = tmp_path_factory.mktemp("tls")
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "pve.test")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30)).sign(key, hashes.SHA256()))
    (folder / "c.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (folder / "k.pem").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.command, self.path, self.headers.get("Authorization")))
            body = json.dumps({"data": [{"node": "pve1"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "c.pem", folder / "k.pem")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fingerprint = hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    yield f"https://127.0.0.1:{server.server_address[1]}", fingerprint, seen
    server.shutdown()


def test_the_pinned_certificate_is_accepted_and_another_refused_before_sending(tls_server):
    url, fingerprint, seen = tls_server
    good = Client(url, {"Authorization": "PVEAPIToken=t"}, fingerprint=fingerprint)
    assert good.get("/nodes")["data"][0]["node"] == "pve1"
    assert seen[-1][0] == "GET"
    count = len(seen)
    bad = Client(url, {"Authorization": "PVEAPIToken=t"}, fingerprint="00" * 32)
    with pytest.raises(IntegrationError, match="not the pinned one"):
        bad.get("/nodes")
    assert len(seen) == count                                   # the token never left


def test_a_self_signed_certificate_is_refused_without_a_pin(tls_server):
    url, _fingerprint, _seen = tls_server
    with pytest.raises(IntegrationError, match=r"CERTIFICATE_VERIFY_FAILED|certificate"):
        Client(url, {}).get("/nodes")


def test_insecure_is_a_choice_that_works(tls_server):
    url, _fingerprint, _seen = tls_server
    assert Client(url, {}, insecure=True).get("/nodes")["data"]


def test_the_certificate_is_shown_as_the_server_shows_it(tls_server):
    url, fingerprint, seen = tls_server
    count = len(seen)
    peeked = peek_certificate(url)
    assert normalize_fingerprint(peeked.fingerprint) == fingerprint
    assert peeked.subject == "CN=pve.test" and peeked.self_signed
    assert len(seen) == count                                   # nothing was asked


def test_the_client_has_no_method_but_get():
    assert not any(hasattr(Client, m) for m in ("post", "put", "delete", "patch", "request"))


# --------------------------------------------------------------------------- the store


def loaded_at(tmp_path, actions=True):
    build_state(tmp_path).conn.close()
    loaded = make_loaded(tmp_path)
    loaded.cfg.web.actions = actions
    loaded.cfg.integrations.docker = [DockerCfg("lab")]
    return loaded


def test_an_integration_added_in_the_interface_keeps_its_token_private(tmp_path):
    loaded = loaded_at(tmp_path)
    added = store.add(loaded, "proxmox", {"name": "pve", "url": "https://192.0.2.50:8006",
                                          "fingerprint": "AB:" * 31 + "AB"}, "u@pve!t=s3cret")
    assert added.origin == "interface" and added.verified
    token_file = loaded.paths.state_dir / store.SECRETS_DIR / "pve"
    assert token_file.read_text() == "u@pve!t=s3cret" and token_file.stat().st_mode & 0o077 == 0
    assert "s3cret" not in (loaded.paths.state_dir / store.STORE_NAME).read_text()
    assert store.token_of(loaded, added) == "u@pve!t=s3cret"
    with pytest.raises(ValueError, match="exists already"):
        store.add(loaded, "docker", {"name": "lab", "url": "unix:///x"})
    with pytest.raises(ValueError, match="user@realm"):
        store.add(loaded, "proxmox", {"name": "pve2", "url": "https://h:8006"}, "nope")
    assert store.switch(loaded, "lab", False)
    assert not next(i for i in store.every(loaded) if i.name == "lab").enabled
    assert store.remove(loaded, "pve") and not token_file.exists()
    assert not store.remove(loaded, "lab")                      # configured: not removable here


def test_with_web_actions_off_only_the_configuration_counts(tmp_path):
    loaded = loaded_at(tmp_path)
    store.add(loaded, "docker", {"name": "extra", "url": "unix:///var/run/docker.sock"})
    store.switch(loaded, "lab", False)
    loaded.cfg.web.actions = False
    found = store.every(loaded)
    assert [i.name for i in found] == ["lab"] and found[0].enabled


def test_a_failing_integration_leaves_the_others_and_says_why(tmp_path, monkeypatch):
    loaded = loaded_at(tmp_path)
    loaded.cfg.integrations.docker = [DockerCfg("lab"), DockerCfg("down")]
    repo = build_state(tmp_path / "s2")

    def read_one(loaded, integration):
        if integration.name == "down":
            raise IntegrationError("connection refused")
        return [docker.Workload("x", "container", "web", "h", "running", "nginx:1")]

    monkeypatch.setattr(integrations_run, "read_one", read_one)
    results = {r.name: r for r in integrations_run.run(loaded, repo, 1000)}
    assert results["lab"].workloads == 1 and results["down"].error == "connection refused"
    assert repo.workloads()[0]["name"] == "web"
    assert store.status(loaded)["down"]["error"] == "connection refused"
    repo.conn.close()


# --------------------------------------------------------------------------- the page


def test_the_page_lists_workloads_and_only_an_admin_manages(site_with_roles, tls_server):
    base, site = site_with_roles
    site.loaded.cfg.web.actions = True
    viewer, _jar = browser()
    with sign_in(viewer, base, user="viewer"):
        pass
    with viewer.open(base + "/workloads") as response:
        assert 'action="/integrations"' not in response.read().decode()
    form = urllib.parse.urlencode({"do": "peek", "kind": "proxmox",
                                   "url": tls_server[0]}).encode()
    for role in ("viewer", "operator"):
        other, _jar = browser()
        with sign_in(other, base, user=role):
            pass
        with pytest.raises(urllib.error.HTTPError) as refused:
            other.open(base + "/integrations", form)
        assert refused.value.code == HTTPStatus.FORBIDDEN
    admin, _jar = browser()
    with sign_in(admin, base, user="admin"):
        pass
    with admin.open(base + "/workloads") as response:            # locked until confirmed
        page = response.read().decode()
    assert "manage=1" in page and tls_server[0] not in page and 'name="do"' not in page
    with admin.open(base + "/integrations", form) as response:
        assert 'action="/confirm"' in response.read().decode()   # nothing peeked yet
    with admin.open(base + "/confirm", urllib.parse.urlencode(
            {"password": test_web_roles.PASSWORD, "next": "/workloads"}).encode()) as response:
        assert response.url.endswith("/workloads")
    with admin.open(base + "/integrations", form) as response:
        page = response.read().decode()
    fingerprint = tls_server[1].upper()
    shown = ":".join(fingerprint[i:i + 2] for i in range(0, 64, 2))
    assert shown in page and 'name="token"' in page and 'value="pin" checked' in page
    add = urllib.parse.urlencode({"do": "add", "kind": "proxmox", "url": tls_server[0],
                                  "name": "pve", "token": "u@pve!t=x", "trust": "pin",
                                  "fingerprint": shown}).encode()
    with admin.open(base + "/integrations", add) as response:
        assert response.url.endswith("/workloads")
    added = next(i for i in store.every(site.loaded) if i.name == "pve")
    assert normalize_fingerprint(added.cfg.fingerprint) == tls_server[1]
    with admin.open(base + "/workloads") as response:
        page = response.read().decode()
    assert "u@pve!t=x" not in page                             # the token is never shown again


# --------------------------------------------------------------------------- the proxy


def test_the_docker_proxy_answers_two_reads_trimmed_and_refuses_the_rest():
    from snowth_my_net.integrations import proxy

    upstream = Canned({"/info": {**DOCKER_INFO, "HttpProxy": "http://u:p@proxy:3128",
                                 "RegistryConfig": {"x": 1}},
                       "/containers/json": [{**CONTAINERS[0], "Mounts": [{"Source": "/etc"}],
                                             "Command": "run --password=x"}]})
    status, info = proxy.answer_for("/v1.43/info", "", upstream)
    assert status == 200 and "HttpProxy" not in info and info["Name"] == "host1"
    status, items = proxy.answer_for("/v1.40/containers/json", "all=1", upstream)
    assert status == 200 and set(items[0]) == {"Id", "Names", "Image", "State", "Status",
                                               "Ports", "Labels", "NetworkSettings"}
    assert set(items[0]["Labels"]) == {"com.docker.compose.project",
                                       "com.docker.compose.service"}
    asked = list(upstream.asked)
    for path, query in (("/v1.40/containers/" + "a" * 64 + "/json", ""),     # inspect: env vars
                        ("/v1.40/containers/json", "all=1&filters=x"),
                        ("/v1.40/volumes", ""), ("/v1.40/images/json", ""),
                        ("/v1.40/networks", ""), ("/v1.40/../containers/json", "")):
        assert proxy.answer_for(path, query, upstream)[0] == 403, path
    assert upstream.asked == asked                              # the socket was never asked


def test_the_docker_proxy_refuses_every_method_but_get(tmp_path):
    import http.client

    from snowth_my_net.integrations import proxy

    server = proxy.ProxyServer(("127.0.0.1", 0), str(tmp_path / "no.sock"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for method in ("POST", "PUT", "DELETE"):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            conn.request(method, "/v1.40/containers/create", body=b"{}")
            assert conn.getresponse().status == 403, method
            conn.close()
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("url", ["https://user:pass@h:8006", "https://h:8006/?token=x",
                                 "https://h:8006#x", "https://:8006", "https://h:99999"])
def test_an_integration_address_holds_no_secret(url):
    assert any("scheme://host:port only" in e or "not a usable address" in e
               for e in ProxmoxCfg("pve", url, token_file="t").check())


def test_an_odd_proxmox_answer_is_that_integrations_error(tmp_path, monkeypatch):
    loaded = loaded_at(tmp_path)
    repo = build_state(tmp_path / "s3")

    def read_one(loaded, integration):
        raise KeyError("data")                                   # a shape nobody expected

    monkeypatch.setattr(integrations_run, "read_one", read_one)
    results = integrations_run.run(loaded, repo, 1000)
    assert results[0].error == "unexpected answer (KeyError)"
    weird = {"/nodes": {"data": ["not a dict", {"node": "pve1"}]},
             "/cluster/resources": {"data": [7, {"type": "lxc", "vmid": 9, "node": "pve1",
                                                 "status": "running"}]},
             "/lxc/9/interfaces": {"data": [None, {"name": "eth0", "inet": "192.0.2.9/24"}]}}
    found = proxmox.read(ProxmoxCfg("pve", "https://x:8006"), Canned(weird))
    assert [w.kind for w in found] == ["node", "lxc"] and found[1].addresses[0]["ip"] == "192.0.2.9"
    repo.conn.close()
