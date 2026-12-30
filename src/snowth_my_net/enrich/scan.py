"""Port scans of a known address, to learn what a device is: nmap, run without privilege.

Everything here is a TCP connection from an unprivileged process: no raw packet, no operating
system guess, nothing the container would need a capability for. The tool decides what is asked
and of whom — only addresses ``discovery`` would query, never a name (so never an option) —
and keeps what nmap found, per address, so that the answer outlives the page that asked.
"""

from __future__ import annotations

import ipaddress
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from xml.etree import ElementTree

from snowth_my_net.collect.discovery import Scope

# profile -> (nmap arguments, seconds one host may take)
PROFILES: dict[str, tuple[tuple[str, ...], int]] = {
    "quick": (("--top-ports", "100"), 60),
    "common": (("--top-ports", "1000", "-sV", "--version-light"), 300),
    "all": (("-p-", "-sV", "--version-light"), 1800),
}
DEFAULT_PROFILE = "common"
SHARED_MIN = 5                                 # this many alike answers make a pattern, not luck
MAX_HOSTS = 1024                               # one command, one /22: a mistake costs minutes


class ScanError(Exception):
    pass


@dataclass
class Skipped:
    address: str
    reason: str


def addresses_of(targets: list[str]) -> list[str]:
    """Every host address the targets stand for, as written by ``ipaddress``.

    A network gives its hosts (all of a /31 or /32). Names are refused: they would be resolved
    behind the reader's back, and what starts with ``-`` would be an option.
    """
    found: dict[str, None] = {}
    for item in targets:
        text = item.strip()
        try:
            network = ipaddress.ip_network(text, strict=False)
        except ValueError:
            raise ScanError(f"{text!r} is not an IP address or a network (names are not "
                            "resolved here)") from None
        if network.num_addresses > MAX_HOSTS * 2:
            raise ScanError(f"{text} is larger than {MAX_HOSTS} hosts: scan it in parts")
        hosts = network.hosts() if network.num_addresses > 2 else iter(network)
        for host in hosts:
            found[str(host)] = None
            if len(found) > MAX_HOSTS:
                raise ScanError(f"more than {MAX_HOSTS} hosts: scan them in parts")
    return list(found)


def in_scope(cfg, addresses: list[str]) -> tuple[list[str], list[Skipped]]:
    """``(allowed, skipped)``: the rule that bounds discovery bounds this, and says what it left."""
    seeds = set()
    for seed in cfg.discovery.seeds:
        try:
            seeds.add(str(ipaddress.ip_address(seed)))
        except ValueError:
            continue
    scope = Scope(cfg.discovery.allowed, cfg.discovery.exclude, seeds)
    allowed, skipped = [], []
    for address in addresses:
        reason = scope.check(ipaddress.ip_address(address))
        (skipped.append(Skipped(address, reason)) if reason else allowed.append(address))
    return allowed, skipped


# Without privilege nmap looks for a host on ports 80 and 443 only: a Windows machine or a
# server whose firewall drops both would be "down". One of these is open or refused on most.
DISCOVERY = "-PS22,23,25,53,80,135,139,443,445,554,3389,5060,5900,8006,8080,8443,9100,62078"
HTTP_SCRIPTS = "http-title,http-server-header"   # two reads of a page nmap already opened
IDENTIFY_SECONDS = 600                           # one host, its open ports only


def command(addresses: list[str], profile: str, binary: str = "nmap") -> tuple[list[str], int]:
    """``(argv, seconds allowed)``; the argv is for ``subprocess`` with no shell."""
    arguments, per_host = PROFILES[profile]
    argv = [binary, "--unprivileged", "-sT", "-n", "--max-retries", "2",
            "--host-timeout", f"{per_host}s", *arguments]
    # one known address: ask it, even if it ignores the discovery
    argv.append("-Pn" if len(addresses) == 1 else DISCOVERY)
    argv += ["-oX", "-", *addresses]
    return argv, per_host * (len(addresses) // 32 + 1) + 60


def identify_command(addresses: list[str], ports: list[int], rate: int, http: bool,
                     binary: str = "nmap") -> tuple[list[str], int]:
    """Ask ports already found open what they run; ``http`` reads the title and the Server
    header of the web pages."""
    needed = IDENTIFY_SECONDS + int(len(addresses) * len(ports) * 3 / max(rate, 1))
    argv = [binary, "--unprivileged", "-sT", "-n", "-Pn", "--max-retries", "2",
            "--host-timeout", f"{needed}s", "--max-rate", str(int(rate)),
            "-sV", "--version-light", "-p", ",".join(str(int(p)) for p in ports)]
    if http:
        argv += ["--script", HTTP_SCRIPTS]
    argv += ["-oX", "-", *addresses]
    return argv, needed * (len(addresses) // 32 + 1) + 60


def parse(xml: str) -> list[dict]:
    """The hosts of an nmap XML report: ``address, status, detail, ports``."""
    if "<!ENTITY" in xml:                     # nmap writes none; refuse a document that defines any
        raise ScanError("the scanner's report defines entities; refused")
    try:
        root = ElementTree.fromstring(xml)  # noqa: S314 - no entity is ever defined (checked above)
    except ElementTree.ParseError as exc:
        raise ScanError(f"the scanner's report cannot be read: {exc}") from None
    hosts = []
    for host in root.findall("host"):
        address = next((a.get("addr") for a in host.findall("address")
                        if a.get("addrtype") in ("ipv4", "ipv6")), "")
        if not address:
            continue
        up = (host.find("status") is None) or host.find("status").get("state") == "up"
        ports = []
        for port in host.findall("./ports/port"):
            state = port.find("state")
            if state is None or state.get("state") != "open":
                continue
            service = port.find("service")
            attributes = service.attrib if service is not None else {}
            version = " ".join(part for part in (attributes.get("version", ""),
                                                 attributes.get("extrainfo", "")) if part)
            entry = {"port": int(port.get("portid", 0)), "proto": port.get("protocol", ""),
                     "state": "open", "service": attributes.get("name", ""),
                     "product": attributes.get("product", ""), "version": version}
            # How nmap knows: "probed" (the port answered in that protocol) or "table" (only
            # the number says so); "tunnel" is ssl for a protocol wrapped in TLS.
            for key in ("method", "conf", "tunnel"):
                if attributes.get(key):
                    entry[key] = attributes[key]
            for script in port.findall("script"):
                text = _unescape(script.get("output") or "").strip()[:300]
                if script.get("id") == "http-title" and text:
                    entry["http_title"] = text
                elif script.get("id") == "http-server-header" and text:
                    entry["http_server"] = text
            ports.append(entry)
        if host.get("timedout") == "true":       # nmap gives up on it, and says none of its ports
            hosts.append({"address": address, "status": "down", "ports": [],
                          "detail": "it answers, but its scan did not finish in the time allowed"})
            continue
        hidden = [f"{e.get('count')} {e.get('state')}" for e in host.findall("./ports/extraports")]
        hosts.append({"address": address, "status": "ok" if up else "down",
                      "detail": ", ".join(hidden) if not ports else "", "ports": ports})
    return hosts


def _unescape(text: str) -> str:
    """nmap writes the bytes of a script output it will not print as ``\\xHH``: a page title
    in UTF-8 comes back as ``\\xE2\\x80\\x94``. Turn those back into the characters."""
    if "\\x" not in text:
        return text
    raw = re.sub(r"\\x([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), text)
    try:
        return raw.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def flag_shared(results: list[dict], spoke=lambda port: False) -> int:
    """Mark the hosts whose answer is the same as that of most of the others: ``suspect``.

    Without privilege, nmap decides that a host is up by connecting to ports 80 and 443. A
    firewall or a transparent proxy that answers for every address makes every address "up"
    with exactly those ports open, which is not what the hosts have. A real fleet differs from
    host to host, so one identical set of open ports over at least ``SHARED_MIN`` addresses and
    half of those that answered is read as a device in the path, never as ports of the hosts.
    The ports stay recorded, but the status no longer says the host has them. ``spoke(port)``
    clears a host: twenty phones of one model look alike, and answer. Returns the number of
    hosts marked.
    """
    def key(host: dict) -> tuple:
        return tuple(sorted((p["port"], p["proto"], p["service"], p["product"], p["version"])
                            for p in host["ports"]))

    answered = [h for h in results if h["status"] == "ok" and h["ports"]]
    groups: dict[tuple, list[dict]] = {}
    for host in answered:
        groups.setdefault(key(host), []).append(host)
    marked = 0
    for group in groups.values():
        if len(group) < SHARED_MIN or len(group) * 2 < len(answered):
            continue
        ports = ", ".join(f"{p['port']}/{p['proto']}" for p in group[0]["ports"])
        for host in group:
            if any(map(spoke, host["ports"])):
                continue
            host["status"] = "suspect"
            host["detail"] = (f"{len(group)} addresses answer with the same open ports ({ports}): "
                              "a firewall or proxy in the path probably answers for them")
            marked += 1
    return marked


def _binary(binary: str | None = None) -> str:
    exe = binary or shutil.which("nmap")
    if not exe:
        raise ScanError("nmap is not installed here (the Docker image includes it; "
                        "outside Docker, install the nmap package)")
    return exe


def _nmap(argv: list[str], allowed: int) -> str:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=allowed,  # noqa: S603
                              check=False)
    except subprocess.TimeoutExpired:
        raise ScanError(f"nmap did not finish in {allowed} s") from None
    except OSError as exc:
        raise ScanError(f"nmap cannot be started: {exc}") from None
    if done.returncode != 0 and not done.stdout.strip():
        lines = (done.stderr or "").strip().splitlines()
        raise ScanError(f"nmap failed: {lines[-1] if lines else 'exit ' + str(done.returncode)}")
    return done.stdout


def top_ports(count: int) -> list[int]:
    """The ``count`` TCP ports nmap knows to be open most often (nothing is scanned)."""
    text = _nmap([_binary(), "-v", "-oG", "-", "--top-ports", str(int(count))], 30)
    listed = re.search(r"TCP\(\d+;([0-9,-]+)\)", text)
    if listed is None:
        raise ScanError("nmap does not say which ports are the usual ones")
    ports = []
    for part in listed.group(1).split(","):
        first, _, last = part.partition("-")
        ports += range(int(first), int(last or first) + 1)
    return ports


def identify(addresses: list[str], ports: list[int], rate: int, http: bool) -> list[dict]:
    """What the given open ports say of themselves, per address."""
    argv, allowed = identify_command(addresses, ports, rate, http, _binary())
    return parse(_nmap(argv, allowed))


def run(addresses: list[str], profile: str, binary: str | None = None) -> list[dict]:
    """Scan, and return one result per address asked — one nmap did not report is ``down``."""
    argv, allowed = command(addresses, profile, _binary(binary))
    started = time.monotonic()
    output = _nmap(argv, allowed)
    seconds = round(time.monotonic() - started, 1)
    reported = {host["address"]: host for host in parse(output)}
    results = []
    for address in addresses:
        host = reported.get(address) or {"address": address, "status": "down",
                                         "detail": "no answer to the host discovery", "ports": []}
        results.append({**host, "profile": profile,
                        "seconds": seconds if len(addresses) == 1 else 0.0})   # a share is no time
    flag_shared(results)
    return results
