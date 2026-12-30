"""Name the service behind an open port, from what nmap read and what the MAC says.

The rules (``definitions.yml``) are data: the shipped ones, then the files named in
``services.definitions``, a later rule replacing an earlier one with the same id. Each match
says how sure it is and why, in words, so that a reader can disagree with it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

import yaml

CONFIDENCE = ("none", "low", "medium", "high", "certain")      # weakest to strongest
FIELDS = {"id", "name", "category", "ports", "nmap", "protocol", "product", "title", "server",
          "vendor", "image"}
RULE_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,47}")
CATEGORY = re.compile(r"[a-z][a-z0-9-]{0,31}")


class DefinitionError(Exception):
    pass


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    category: str
    ports: frozenset[tuple[int, str]] = frozenset()
    nmap: frozenset[str] = frozenset()
    protocol: bool = False
    product: tuple[re.Pattern[str], ...] = ()
    title: tuple[re.Pattern[str], ...] = ()
    server: tuple[re.Pattern[str], ...] = ()
    vendor: tuple[re.Pattern[str], ...] = ()
    image: tuple[re.Pattern[str], ...] = ()      # the container image it runs from


@dataclass(frozen=True)
class Match:
    rule: str                 # "" when no rule claims the port
    name: str
    category: str
    confidence: str
    evidence: str


@dataclass
class Rules:
    rules: dict[str, Rule] = field(default_factory=dict)

    def tcp_ports(self) -> frozenset[int]:
        """Every TCP port a rule names: what a scan must not miss."""
        return frozenset(n for rule in self.rules.values() for n, proto in rule.ports
                         if proto == "tcp")

    def identify(self, port: dict, vendor: str = "", image: str = "") -> Match:
        """The best rule for one open port (a dict from ``enrich.scan.parse``)."""
        number, proto = int(port.get("port", 0)), port.get("proto") or "tcp"
        nmap_name = (port.get("service") or "").lower()
        tunnel = (port.get("tunnel") or "").lower()
        # In TLS, the protocol is "ssl/<name>": plain "http" would make it the clear web server.
        names = {f"{tunnel}/{nmap_name}"} if tunnel else {nmap_name}
        if tunnel == "ssl" and nmap_name == "http":
            names.add("https")
        probed = port.get("method") == "probed"
        texts = {"product": port.get("product") or "", "title": port.get("http_title") or "",
                 "server": port.get("http_server") or ""}
        best: tuple[int, int, str] | None = None
        chosen: Match | None = None
        for rule in self.rules.values():
            found = self._match(rule, number, proto, names, probed, texts, vendor, image)
            if found is None:
                continue
            kind, confidence, evidence = found
            key = (kind, CONFIDENCE.index(confidence), rule.id)
            if best is None or key[:2] > best[:2]:
                best = key
                chosen = Match(rule.id, rule.name, rule.category, confidence, evidence)
        if chosen is not None:
            return chosen
        label = port.get("product") or nmap_name or f"port {number}/{proto}"
        return Match("", label, "unknown", "none",
                     "open, but no rule names it" + (f" (nmap says {nmap_name})"
                                                     if nmap_name else ""))

    @staticmethod
    def _match(rule: Rule, number: int, proto: str, names: set[str], probed: bool,
               texts: dict[str, str], vendor: str, image: str = "") -> tuple[int, str, str] | None:
        """``(kind, confidence, evidence)``: kind ranks how specific the evidence is.

        The page title ranks first: behind a reverse proxy the product and the Server header
        name the proxy (nginx), while the title names the application (Grafana).
        """
        # The image a container runs from is the runtime's own word for what it is.
        if image:
            for pattern in rule.image:
                if pattern.search(image):
                    return 5, "certain", f"the container runs the image {image[:80]!r}"
        kinds = {"title": 4, "product": 3, "server": 3}
        for key in ("title", "product", "server"):
            text = texts[key]
            for pattern in getattr(rule, key):
                if text and pattern.search(text):
                    where = {"product": "the product", "title": "the page title",
                             "server": "the Server header"}[key]
                    confidence = "certain" if key == "product" and probed else "high"
                    return kinds[key], confidence, f"{where} is {text[:80]!r}"
        on_port = (number, proto) in rule.ports
        if vendor and on_port:
            for pattern in rule.vendor:
                if pattern.search(vendor):
                    return 2, "medium", f"the MAC vendor is {vendor} and port {number} is open"
        named = bool(rule.nmap & names)
        if named and probed and rule.protocol:
            return 1, "certain", f"port {number} answered as {sorted(rule.nmap & names)[0]}"
        if named:
            return 1, "low", f"nmap guesses {sorted(rule.nmap & names)[0]} from the port number"
        if on_port and not (rule.product or rule.title or rule.server or rule.vendor):
            return 0, "low", f"port {number}/{proto} is where it usually listens"
        return None


def load(extra: list[str] | None = None, base: Path | None = None) -> Rules:
    """The shipped rules, then each extra file (relative to ``base``), later ones winning."""
    text = resources.files("snowth_my_net.services").joinpath("definitions.yml").read_text(
        encoding="utf-8")
    rules = Rules()
    _add(rules, text, "definitions.yml (shipped)")
    for name in extra or []:
        path = Path(name).expanduser()
        if not path.is_absolute() and base is not None:
            path = base / path
        try:
            _add(rules, path.read_text(encoding="utf-8"), str(path))
        except OSError as exc:
            raise DefinitionError(f"cannot read {path}: {exc.strerror}") from None
    return rules


def _add(rules: Rules, text: str, origin: str) -> None:
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise DefinitionError(f"{origin}: invalid YAML: {exc}") from None
    entries = data.get("definitions") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise DefinitionError(f"{origin}: expected a 'definitions:' list")
    for index, entry in enumerate(entries):
        rule = _rule(entry, f"{origin}: definitions[{index}]")
        rules.rules[rule.id] = rule


def _rule(entry: object, where: str) -> Rule:
    if not isinstance(entry, dict):
        raise DefinitionError(f"{where}: a mapping is expected")
    unknown = set(entry) - FIELDS
    if unknown:
        raise DefinitionError(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
    rule_id = str(entry.get("id") or "")
    if not RULE_ID.fullmatch(rule_id):
        raise DefinitionError(f"{where}: id must be lower case letters, digits, . _ -")
    name, category = str(entry.get("name") or ""), str(entry.get("category") or "")
    if not name or len(name) > 80:
        raise DefinitionError(f"{where} ({rule_id}): a name of 1 to 80 characters is needed")
    if not CATEGORY.fullmatch(category):
        raise DefinitionError(f"{where} ({rule_id}): category must be a lower case word")
    ports = set()
    for item in entry.get("ports") or []:
        text = str(item)
        proto, _, number = text.rpartition("/") if "/" in text else ("tcp", "", text)
        if proto not in ("tcp", "udp") or not number.isdigit() or not 0 < int(number) < 65536:
            raise DefinitionError(f"{where} ({rule_id}): bad port {item!r}")
        ports.add((int(number), proto))

    def patterns(key: str) -> tuple[re.Pattern[str], ...]:
        compiled = []
        for text in entry.get(key) or []:
            if not isinstance(text, str) or len(text) > 200:
                raise DefinitionError(f"{where} ({rule_id}): {key} needs short strings")
            try:
                compiled.append(re.compile(text, re.IGNORECASE))
            except re.error as exc:
                raise DefinitionError(f"{where} ({rule_id}): {key} {text!r}: {exc}") from None
        return tuple(compiled)

    nmap = frozenset(str(n).lower() for n in entry.get("nmap") or [])
    rule = Rule(rule_id, name, category, frozenset(ports), nmap, bool(entry.get("protocol")),
                patterns("product"), patterns("title"), patterns("server"), patterns("vendor"),
                patterns("image"))
    if not (rule.ports or rule.nmap or rule.product or rule.title or rule.server or rule.image):
        raise DefinitionError(f"{where} ({rule_id}): nothing to match on")
    return rule
