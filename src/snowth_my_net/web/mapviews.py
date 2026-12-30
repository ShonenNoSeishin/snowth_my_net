"""The other views of the Topology page: networks (L3), applications, hosts and their guests.

The page draws the links between devices (L2). These three draw boxes holding cards, as Scanopy
does: a network and the addresses in it, an application and its services, a host and what runs on
it. The server computes the drawing and writes it as SVG, so that it shows without a script;
the script only moves, zooms, searches and picks. The same drawing goes to draw.io.
"""

from __future__ import annotations

import html
import re
from collections import defaultdict
from dataclasses import dataclass
from ipaddress import ip_address, ip_network
from urllib.parse import quote

from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.export.run import exported_devices
from snowth_my_net.merge.boxes import CARD_H, CARD_W, Box, Card, Drawing, Edge, ends, place
from snowth_my_net.merge.view import build_view
from snowth_my_net.services import dependencies, report
from snowth_my_net.snmp.target import split_host_port
from snowth_my_net.state.repo import Repo

VIEWS = ("l3", "apps", "hosts")
NO_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
DEVICE_TYPES = ("switch", "router", "firewall", "wireless", "server", "printer", "facility",
                "other")


@dataclass
class View:
    name: str
    drawing: Drawing
    count: str                           # the line that says how much is drawn
    services: list                       # apps: what a dependency can be made of
    dependencies: list[dict]


def esc(value: object) -> str:
    return html.escape(NO_XML.sub("", str(value)), quote=True)


def build(loaded: LoadedConfig, repo: Repo, now: int, t, name: str) -> View:
    return {"l3": _networks, "apps": _applications, "hosts": _hosts}[name](loaded, repo, now, t)


# --------------------------------------------------------------------------- networks


def _useful(network) -> bool:
    return (not network.is_loopback and not network.is_link_local and not network.is_multicast
            and 0 < network.prefixlen < network.max_prefixlen)


MAX_NETWORKS = 200                       # boxes one drawing can still be read with


def _networks(loaded: LoadedConfig, repo: Repo, now: int, t) -> View:
    devices, names = exported_devices(loaded, repo, now)
    view = build_view(loaded, repo, now)
    kinds = {d["id"]: d["device_type"] or "" for d in devices}
    routes: dict = defaultdict(list)          # network -> who has a leg in it
    legs: list[tuple[str, int]] = []
    for row in repo.conn.execute("SELECT device_id, address, ifindex, prefix_len FROM "
                                 "device_addresses ORDER BY device_id, address"):
        if row["device_id"] not in kinds:
            continue
        try:
            ip = ip_address(row["address"])
            legs.append((str(ip), row["device_id"]))
            network = ip_network(f"{ip}/{row['prefix_len']}", strict=False) \
                if row["prefix_len"] else None
        except ValueError:
            continue
        if network is not None and _useful(network):
            port = view.port_name(row["device_id"], row["ifindex"]) if row["ifindex"] else ""
            routes[network].append(f"{names[row['device_id']]} {port}".strip())
    lengths: dict[int, list[int]] = defaultdict(list)       # IP version -> prefixes, longest first
    for version, length in sorted({(n.version, n.prefixlen) for n in routes}, reverse=True):
        lengths[version].append(length)
    boxes: dict = {}
    cards: dict[str, Card] = {}

    def add(address: str, label: str, sub: str, kind: str, href: str, weight: int) -> None:
        try:
            ip = ip_address(address)
        except ValueError:
            return
        if str(ip) in cards or ip.is_loopback or ip.is_link_local:
            return
        network = next((n for n in (ip_network((ip, length), strict=False)
                                    for length in lengths[ip.version]) if n in routes), None)
        assumed = network is None
        if assumed:
            if ip.version == 6:               # nobody told its prefix: a guess would be wrong
                return
            network = ip_network(f"{ip}/24", strict=False)
        if network not in boxes:
            told = (t("map.assumed") if assumed else
                    t("map.via", who=", ".join(routes[network][:2])
                      + (" …" if len(routes[network]) > 2 else "")))
            boxes[network] = Box(f"n{len(boxes)}", str(network), told, "assumed" * assumed)
        cards[str(ip)] = card = Card(f"ip:{ip}", label, sub, kind, href, weight)
        boxes[network].cards.append(card)

    ports_of = {d["id"]: "/ports?device=" + quote(names[d["id"]], safe="") for d in devices}
    for d in devices:
        legs.append((split_host_port(d["mgmt_address"])[0], d["id"]))
    for address, device_id in legs:
        kind = kinds[device_id] if kinds[device_id] in DEVICE_TYPES else "other"
        add(address, names[device_id], address, f"t-{kind}", ports_of[device_id], 2)
    for node in view.exported_nodes():
        if node.current_ip:
            ip = node.current_ip.ip
            label = view.hostname(node)[0]
            add(ip, label or ip, ip if label else view.vendor(node) or node.mac, "",
                "/node?mac=" + quote(node.mac, safe=":"), 1 if label else 0)
    for w in repo.workloads():
        if w["kind"] != "container":          # the bridge of an engine is not a network of ours
            for a in w["addresses"]:
                if a.get("ip"):
                    add(a["ip"], w["name"], a["ip"], "", "/workloads", 1)
    edges = []
    by_device: dict[int, list[str]] = defaultdict(list)
    for address, device_id in legs:
        card = cards.get(address)
        if card is not None and card.id not in by_device[device_id]:
            by_device[device_id].append(card.id)
    # A router may tell thousands of networks: the fullest are drawn, the others counted.
    drawn = sorted(boxes.values(), key=lambda b: -len(b.cards))[:MAX_NETWORKS]
    home = {c.id: b.id for b in drawn for c in b.cards}
    for device_id, found in by_device.items():
        found = [c for c in found if c in home]
        seen = {home[found[0]]} if found else set()
        for other in found[1:]:
            if home[other] not in seen:
                seen.add(home[other])
                edges.append(Edge(found[0], other, names[device_id], "route"))
    return View("l3", place(drawn if len(boxes) > MAX_NETWORKS else list(boxes.values()),
                            edges, t("map.more"), "/nodes"),
                t("map.count.l3", networks=len(boxes), hosts=len(cards))
                + (" · " + t("map.drawn", count=MAX_NETWORKS) if len(boxes) > MAX_NETWORKS
                   else ""), [], [])


# --------------------------------------------------------------------------- applications


def _applications(loaded: LoadedConfig, repo: Repo, now: int, t) -> View:
    devices, names = exported_devices(loaded, repo, now)
    rows = report.rows(loaded, repo, build_view(loaded, repo, now), devices, names, now)
    wanted = repo.dependencies()
    members = {m for d in wanted for m in d["members"]}
    stacks: dict[tuple[str, int], str] = {}   # what a compose project publishes is one app
    for w in repo.workloads():
        if w["stack"]:
            for a in w["addresses"]:
                for p in w["ports"]:
                    if a.get("ip") and p.get("port"):
                        stacks.setdefault((a["ip"], int(p["port"])), w["stack"])
    boxes: dict[str, Box] = {}
    drawn = 0
    for r in rows:
        key = f"{r.address}:{r.port}/{r.proto}"
        if not r.current or not (r.rule or r.application or key in members):
            continue                          # an open port nobody named is on the Services page
        app = r.application or stacks.get((r.address, r.port), "")
        box = boxes.get(app)
        if box is None:
            box = boxes[app] = Box(f"a{len(boxes)}", app or t("map.no_app"),
                                   "" if app else t("map.no_app_help"), "" if app else "assumed")
        drawn += 1
        box.cards.append(Card(key, t(f"svc.name.{r.rule}", default=r.name),
                              f"{r.host or r.address}:{r.port}", "", f"/services?host={r.address}",
                              1 if r.confidence == "certain" else 0))
    edges = [Edge(a, b, d["name"], d["kind"]) for d in wanted for a, b in dependencies.pairs(d)]
    choices = [r for r in rows if r.current]
    return View("apps", place(list(boxes.values()), edges, t("map.more"), "/services"),
                t("map.count.apps", apps=len(boxes) - ("" in boxes), services=drawn), choices,
                wanted)


# --------------------------------------------------------------------------- hosts and guests


def _hosts(loaded: LoadedConfig, repo: Repo, now: int, t) -> View:
    boxes: dict[tuple[str, str], Box] = {}
    count = 0
    for w in repo.workloads():
        if w["kind"] == "node":
            continue
        count += 1
        place_of = (w["source"], w["host"])
        if place_of not in boxes:
            boxes[place_of] = Box(f"h{len(boxes)}", w["host"] or w["source"].split(":", 1)[1],
                                  w["source"].split(":", 1)[0].capitalize())
        kind = t(f"wl.kind.{w['kind']}", default=w["kind"])
        address = next((a["ip"] for a in w["addresses"] if a.get("ip")), "")
        running = w["state"] == "running"
        boxes[place_of].cards.append(Card(
            f"{w['source']}/{w['host']}/{w['id']}", w["name"], address or w["stack"] or kind,
            "" if running else "off", "/workloads", 1 if running else 0))
    return View("hosts", place(list(boxes.values()), [], t("map.more"), "/workloads"),
                t("map.count.hosts", hosts=len(boxes), guests=count), [], [])


# --------------------------------------------------------------------------- SVG


def clip(text: str, size: int) -> str:
    return text if len(text) <= size else text[:size - 1] + "…"


def svg(drawing: Drawing, label: str) -> str:
    """The drawing; the colours are the stylesheet's, so it follows the theme."""
    margin = 24
    size = f"{-margin} {-margin} {drawing.width + 2 * margin:.0f} {drawing.height + 2 * margin:.0f}"
    out = [f'<svg id="map-svg" role="group" viewBox="{size}" aria-label="{esc(label)}">'
           '<defs><marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" '
           'markerHeight="7" orient="auto"><path class="tip" d="M0,0 L8,4 L0,8 z"/></marker>'
           "</defs>"]
    for b in drawing.boxes:
        fits = int(b.w / 8.2)
        out.append(
            f'<g class="area {esc(b.kind)}"><rect x="{b.x:.0f}" y="{b.y:.0f}" '
            f'width="{b.w:.0f}" height="{b.h:.0f}" rx="10"/>'
            f'<text class="title" x="{b.x + 14:.0f}" y="{b.y + 20:.0f}">{esc(clip(b.title, fits))}'
            f'</text><text class="sub" x="{b.x + 14:.0f}" y="{b.y + 35:.0f}">'
            f"{esc(clip(b.sub, int(b.w / 6.4)))}</text><title>{esc(b.title)} · {esc(b.sub)}"
            "</title></g>")
    cards = {c.id: c for b in drawing.boxes for c in b.cards}
    for e in drawing.edges:
        x1, y1, x2, y2 = ends(cards[e.a], cards[e.b])
        arrow = "" if e.kind == "route" else ' marker-end="url(#arrow)"'
        out.append(f'<g class="line {esc(e.kind)}" data-a="{esc(e.a)}" data-b="{esc(e.b)}">'
                   f'<path d="M{x1:.0f},{y1:.0f} L{x2:.0f},{y2:.0f}"{arrow}/>'
                   f"<title>{esc(e.label)}</title></g>")
    for c in cards.values():
        out.append(
            f'<a class="card {esc(c.kind)}" href="{esc(c.href)}" data-id="{esc(c.id)}" '
            f'data-text="{esc((c.label + " " + c.sub).casefold())}">'
            f'<rect x="{c.x:.0f}" y="{c.y:.0f}" width="{CARD_W}" height="{CARD_H}" rx="6"/>'
            f'<rect class="band" x="{c.x:.0f}" y="{c.y:.0f}" width="5" height="{CARD_H}" rx="2"/>'
            f'<text class="name" x="{c.x + 13:.0f}" y="{c.y + 18:.0f}">{esc(clip(c.label, 20))}'
            f'</text><text class="sub" x="{c.x + 13:.0f}" y="{c.y + 33:.0f}">'
            f"{esc(clip(c.sub, 23))}</text><title>{esc(c.label)} · {esc(c.sub)}</title></a>")
    return "".join(out) + "</svg>"


# --------------------------------------------------------------------------- draw.io

BOX_STYLE = "rounded=1;arcSize=4;html=0;verticalAlign=top;fontStyle=1;fillColor=#f5f7fa;" \
            "strokeColor=#9aa5b1;container=1;collapsible=0;"
CARD_STYLE = "rounded=1;arcSize=12;html=0;whiteSpace=wrap;fontSize=11;fillColor=#ffffff;" \
             "strokeColor=#4c78a8;"
LINE_STYLE = "endArrow={arrow};html=0;strokeColor=#5b6875;fontSize=10;"


def _cell(cell_id: str, value: str, style: str, x: float, y: float, w: float, h: float,
          parent: str = "1") -> str:
    return (f'<mxCell id="{cell_id}" value="{esc(value)}" style="{style}" vertex="1" '
            f'parent="{parent}"><mxGeometry x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" '
            f'height="{h:.0f}" as="geometry"/></mxCell>')


def _line(cell_id: str, value: str, a: str, b: str, arrow: str) -> str:
    return (f'<mxCell id="{cell_id}" value="{esc(value)}" '
            f'style="{LINE_STYLE.format(arrow=arrow)}" edge="1" parent="1" source="{a}" '
            f'target="{b}"><mxGeometry relative="1" as="geometry"/></mxCell>')


def _file(name: str, cells: list[str]) -> bytes:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<mxfile host="snowth_my_net">'
            f'<diagram name="{esc(name)}"><mxGraphModel grid="1" page="0"><root>'
            '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells)
            + "</root></mxGraphModel></diagram></mxfile>\n").encode()


def drawio(drawing: Drawing, name: str) -> bytes:
    """The same drawing for diagrams.net, to be moved and completed by hand. ``html=0``: what a
    device calls itself is text there, never markup."""
    cells, ids = [], {}
    for i, b in enumerate(drawing.boxes):
        cells.append(_cell(f"b{i}", f"{b.title}\n{b.sub}".strip(), BOX_STYLE, b.x, b.y, b.w, b.h))
        for j, c in enumerate(b.cards):
            ids[c.id] = f"b{i}c{j}"
            cells.append(_cell(ids[c.id], f"{c.label}\n{c.sub}".strip(), CARD_STYLE,
                               c.x - b.x, c.y - b.y, CARD_W, CARD_H, f"b{i}"))
    for i, e in enumerate(drawing.edges):
        cells.append(_line(f"e{i}", "" if e.kind == "route" else e.label, ids[e.a], ids[e.b],
                           "none" if e.kind == "route" else "block"))
    return _file(name, cells)


def drawio_links(data: dict, name: str) -> bytes:
    """The physical view, from what the Topology page draws."""
    ids = {n["id"]: f"n{i}" for i, n in enumerate(data["nodes"])}
    cells = [_cell(ids[n["id"]], "\n".join(x for x in (n["label"], n["ip"]) if x),
                   CARD_STYLE + ("dashed=1;" if n["kind"] == "external" else ""),
                   n["x"] - 86, n["y"] - 25, 172, 50) for n in data["nodes"]]
    cells += [_line(f"e{i}", f"{e['ap']} — {e['bp']}", ids[e["a"]], ids[e["b"]], "none")
              for i, e in enumerate(data["edges"])]
    return _file(name, cells)


# --------------------------------------------------------------------------- dependencies


def dependency_panel(view: View, t, writable: bool, draft: dict) -> str:
    """What calls what, as a list, and the form that adds one. Without a script the services
    are typed or chosen in a list; with it, a click on the drawing fills the next field."""
    known = {f"{r.address}:{r.port}/{r.proto}": r for r in view.services}

    def said(key: str) -> str:
        r = known.get(key)
        return f"{t(f'svc.name.{r.rule}', default=r.name)} ({r.host or r.address}:{r.port})" \
            if r else f"{key} ({t('dep.gone')})"

    lines = []
    for d in view.dependencies:
        joiner = " → " if d["kind"] == "path" else " · "
        members = joiner.join(said(m) for m in d["members"])
        button = (f'<form class="inline" method="post" action="/dependencies" '
                  f'data-confirm="{esc(t("dep.remove_confirm"))}">'
                  f'<input type="hidden" name="do" value="remove">'
                  f'<input type="hidden" name="id" value="{d["id"]}">'
                  f'<button type="submit">{esc(t("dep.remove"))}</button></form>'
                  if writable else "")
        lines.append(f'<li><span class="dep-kind">{esc(t("dep.kind." + d["kind"]))}</span> '
                     f'<b>{esc(d["name"])}</b> <span>{esc(members)}</span>{button}</li>')
    listing = (f'<ul class="deps">{"".join(lines)}</ul>' if lines else
               f'<p class="note">{esc(t("dep.none"))}</p>')
    form = ""
    if writable and view.services:
        typed = [*draft.get("members", []), *[""] * dependencies.MAX_MEMBERS]
        fields = "".join(
            f'<input name="member" list="dep-services" value="{esc(typed[i])}" '
            f'aria-label="{esc(t("dep.member", n=i + 1))}" '
            f'placeholder="{esc(t("dep.member", n=i + 1))}" autocomplete="off" maxlength="60">'
            for i in range(dependencies.MAX_MEMBERS))
        options = "".join(f'<option value="{esc(key)}">{esc(said(key))}</option>'
                          for key in list(known)[:3000])
        kinds = "".join(
            f'<label class="check"><input type="radio" name="kind" value="{k}"'
            f'{" checked" if k == draft.get("kind", "path") else ""}> '
            f'<b>{esc(t("dep.kind." + k))}</b> <span class="note">'
            f'{esc(t("dep.help." + k))}</span></label>'
            for k in dependencies.KINDS)
        form = (
            f'<details class="dep-add" id="dep-add"{" open" if draft else ""}>'
            f'<summary>{esc(t("dep.add"))}</summary>'
            f'<form method="post" action="/dependencies"><p class="note">{esc(t("dep.how"))}</p>'
            f'<div class="kinds">{kinds}</div><div class="members">{fields}</div>'
            f'<datalist id="dep-services">{options}</datalist>'
            f'<label>{esc(t("dep.name"))} <input name="name" value="{esc(draft.get("name", ""))}" '
            f'maxlength="{dependencies.MAX_NAME}" autocomplete="off"></label> '
            f'<button type="submit" class="primary">{esc(t("dep.save"))}</button></form></details>')
    return (f'<section class="deps-panel"><h2>{esc(t("dep.title"))}</h2>{listing}{form}'
            "</section>")
