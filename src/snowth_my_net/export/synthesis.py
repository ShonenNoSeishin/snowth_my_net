"""report.html: the whole network on one page, to read, send or print.

One self-contained file: no script, no font, no request anywhere — it opens from a mail, a
USB stick or a ticket, and prints to PDF as it is. The topology is drawn as SVG from the same
layout as the Topology page; the tables are the ones of the web pages, so that the report says
exactly what the interface says.
"""

from __future__ import annotations

import html
from collections import Counter
from dataclasses import dataclass

from snowth_my_net import __version__
from snowth_my_net.clock import local_time, local_zone
from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.i18n import Translator, detect_language
from snowth_my_net.state.repo import Repo

BOX_W, BOX_H = 170, 44
COLUMN = 190                         # from one box to the next on a row
ROW = BOX_H + 30                     # from one row of a layer to the next
LANE = 4                             # in a corridor, links leaving and arriving keep apart
PER_ROW = 6                          # boxes on a row: what fits a page at its natural size
MAX_ROWS = 2000                      # per table: a report stays a document, not a database dump


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _cell(value) -> str:
    """Text of a table cell of the web pages, with its note, as plain HTML."""
    from snowth_my_net.web.pages import Cell, Editable

    if isinstance(value, Cell | Editable):
        text, note = value.text, getattr(value, "note", "")
        more = getattr(value, "more", ())
        shown = esc(text)
        if note:
            shown += f' <span class="note">{esc(note)}</span>'
        if more:
            shown += f' <span class="note">(+{len(more)}: {esc(", ".join(more))})</span>'
        return shown
    return esc(value)


def _table(table, limit: int = MAX_ROWS) -> str:
    if not table.rows:
        return f'<p class="empty">{esc(table.empty)}</p>'
    keys = table.keys or [None] * len(table.columns)
    css = [f' class="c-{key}"' if key else "" for key in keys]
    head = "".join(f"<th{c}>{esc(label)}</th>" for (label, _kind), c in
                   zip(table.columns, css, strict=True))
    body = "".join("<tr>" + "".join(f"<td{c}>{_cell(v)}</td>" for v, c in
                                    zip(row, css, strict=True)) + "</tr>"
                   for row in table.rows[:limit])
    cut = (f'<p class="note">{len(table.rows) - limit} more row(s) in the CSV files.</p>'
           if len(table.rows) > limit else "")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{cut}"


@dataclass(frozen=True)
class Place:
    x: float
    y: float
    group: int                       # its layer on the page, from the top
    top: float                       # of the first row of that layer
    bottom: float                    # of its last row
    rows: int


def _arrange(nodes: dict[str, dict]) -> dict[str, Place]:
    """Where each box goes: the layers of the Topology page, folded to the width of a page.

    A layer of ten switches on one line has to be shrunk until no name can be read. Here a layer
    takes as many rows as it needs, on one grid, so that the corridors between its columns line
    up and a link reaches a lower row without passing behind a box (see ``_route``).
    """
    layers: dict[tuple[int, int], list[dict]] = {}
    for n in nodes.values():
        alone = n["layer"] < 0
        layers.setdefault((1 << 30, 0) if alone else (n["network"], n["layer"]), []).append(n)
    placed: dict[str, Place] = {}
    y = 0.0
    for group, key in enumerate(sorted(layers)):
        members = sorted(layers[key], key=lambda n: (n["y"], n["x"]))
        rows = -(-len(members) // PER_ROW)
        middle = (min(len(members), PER_ROW) - 1) / 2
        last = y + (rows - 1) * ROW
        for i, n in enumerate(members):
            placed[n["id"]] = Place((i % PER_ROW - middle) * COLUMN, y + i // PER_ROW * ROW,
                                    group, y - BOX_H / 2, last + BOX_H / 2, rows)
        y = last + BOX_H + 70
    return placed


def _route(a: Place, b: Place, shift: float) -> list[tuple[float, float]]:
    """The points of a link, from the upper box to the lower one, through the corridors: a line
    that passed behind a third box would read as a cable to it."""
    if (a.y, a.x) > (b.y, b.x):
        a, b = b, a
    ax, bx = a.x + shift, b.x + shift
    under, over = a.y + BOX_H / 2, b.y - BOX_H / 2
    if a.y == b.y:                                       # side by side: under the row
        return [(ax, under), (ax, under + 9), (bx, under + 9), (bx, under)]
    points = [(ax, under)]
    if a.group != b.group and a.bottom > under:          # rows of its own layer to go past
        corridor = a.x + (COLUMN / 2 if b.x >= a.x else -COLUMN / 2) - LANE + shift
        points += [(corridor, under + 9), (corridor, a.bottom + 9)]
    first = b.top if a.group != b.group else under + ROW - BOX_H
    if over > first:                                     # rows above it in its layer
        corridor = b.x + (COLUMN / 2 if a.x >= b.x else -COLUMN / 2) + LANE + shift
        points += [(corridor, first - 9), (corridor, over - 9)]
    return [*points, (bx, over)]


def _svg(top) -> str:
    """The Topology page's drawing, as a static picture at its natural size: the names are read
    without zooming, and a narrow screen scrolls it rather than shrinking it."""
    nodes = {n["id"]: n for n in top.data["nodes"]}
    if not nodes:
        return ""
    at = _arrange(nodes)
    xs = [p.x for p in at.values()]
    ys = [p.y for p in at.values()]
    left, right = min(xs) - BOX_W / 2 - 24, max(xs) + BOX_W / 2 + 24
    upper, lower = min(ys) - BOX_H / 2 - 12, max(ys) + BOX_H / 2 + 12
    width, height = right - left, lower - upper
    lines = []
    for e in top.data["edges"]:
        if e["a"] not in at or e["b"] not in at:
            continue
        a, b = nodes[e["a"]], nodes[e["b"]]
        shift = (e.get("i", 0) - (e.get("n", 1) - 1) / 2) * 5
        title = f'{a["label"]} {e["ap"]} — {b["label"]} {e["bp"]} ({e["proto"]})'
        points = " ".join(f"{x:.0f},{y:.0f}" for x, y in _route(at[e["a"]], at[e["b"]], shift))
        lines.append(f'<polyline points="{points}"><title>{esc(title)}</title></polyline>')
    boxes = []
    for n in nodes.values():
        x, y = at[n["id"]].x, at[n["id"]].y
        kind = "device" if n["kind"] == "device" else "external"
        css = f'{kind} t-{esc(n["type"] or "other")}'
        label = n["label"] if len(n["label"]) <= 24 else n["label"][:23] + "…"
        sub = n.get("ip") or n.get("typeLabel") or ""
        boxes.append(
            f'<g class="{css}"><title>{esc(n["label"])} {esc(n.get("ip", ""))} '
            f'{esc(n.get("vendor", ""))} {esc(n.get("model", ""))}</title>'
            f'<rect x="{x - BOX_W / 2:.0f}" y="{y - BOX_H / 2:.0f}" width="{BOX_W}" '
            f'height="{BOX_H}" rx="6"/>'
            f'<text x="{x:.0f}" y="{y - 3 if sub else y + 4:.0f}">{esc(label)}</text>'
            + (f'<text class="sub" x="{x:.0f}" y="{y + 13:.0f}">{esc(sub)}</text>' if sub else "")
            + "</g>")
    return (f'<div class="drawing"><svg class="topology" width="{width:.0f}" '
            f'height="{height:.0f}" viewBox="{left:.0f} {upper:.0f} {width:.0f} {height:.0f}" '
            f'role="img" xmlns="http://www.w3.org/2000/svg">'
            f'<g class="links">{"".join(lines)}</g>{"".join(boxes)}</svg></div>')


def render(loaded: LoadedConfig, repo: Repo, now: int, t: Translator | None = None) -> str:
    """The report, as one HTML document."""
    from snowth_my_net.web import pages, topology

    t = t or Translator(detect_language(loaded.cfg.general.language))
    devices = pages.devices(loaded, repo, now, t)
    links = pages.links(loaded, repo, now, t)
    nodes = pages.nodes(loaded, repo, now, t, MAX_ROWS)
    unreachable = pages.unreachable(loaded, repo, now, t, MAX_ROWS)
    services = pages.services(loaded, repo, now, t, limit=MAX_ROWS)
    from snowth_my_net.web import workloads as workload_page

    machines = workload_page.table(loaded, repo, now, t)
    top = topology.build(loaded, repo, now, t)
    summary = pages.summary(loaded, repo, now, t)

    polled = [r for r in devices.rows if pages.text_of(r[1])]
    answering = sum(1 for r in devices.rows if pages.text_of(r[7]) in (t("st.ok"),
                                                                      t("st.partial")))
    rows_services = [r for r in services.rows]
    categories = Counter(pages.text_of(r[4]) for r in rows_services)
    unclaimed = sum(1 for r in rows_services if getattr(r[3], "tone", "") == "dim")
    vendors = Counter(pages.text_of(r[5]) for r in nodes.rows if pages.text_of(r[5]))
    figures = [
        (t("report.devices"), f"{answering}/{len(polled)}"),
        (t("report.nodes"), str(nodes.total)),
        (t("report.links"), str(links.total)),
        (t("report.services"), str(len(rows_services) - unclaimed)),
        (t("report.unclaimed"), str(unclaimed)),
        (t("report.unreachable"), str(unreachable.total)),
    ]
    tiles = "".join(f'<div class="tile"><span class="n">{esc(v)}</span>'
                    f'<span class="l">{esc(k)}</span></div>' for k, v in figures)
    by_category = "".join(f"<li>{esc(name)} <b>{count}</b></li>"
                          for name, count in categories.most_common())
    by_vendor = "".join(f"<li>{esc(name)} <b>{count}</b></li>"
                        for name, count in vendors.most_common(12))
    dependencies = repo.dependencies()
    deps = "".join(
        f'<li><b>{esc(d["name"] or t("report.dep_" + d["kind"]))}</b>: '
        f'{esc((" → " if d["kind"] == "path" else " ← ").join(d["members"]))}</li>'
        for d in dependencies)
    applications = Counter(pages.text_of(r[7]) for r in rows_services if pages.text_of(r[7]))
    apps = "".join(f"<li>{esc(name)} <b>{count}</b></li>"
                   for name, count in applications.most_common())
    svg = _svg(top) or f'<p class="empty">{esc(t("web.no_links"))}</p>'
    title = t("report.title")
    when = local_time(now)
    sections = [
        ("overview", t("report.overview"),
         f'<p class="sub">{esc(summary)}</p><div class="tiles">{tiles}</div>'),
        ("topology", t("tab.topology"),
         f'{svg}<p class="note">{esc(t("report.topology_note"))}</p>'),
        ("devices", t("tab.devices"), _table(devices)),
        ("services", t("web.tab.services"),
         (f'<div class="cols"><div><h3>{esc(t("report.by_category"))}</h3><ul>{by_category}'
          f"</ul></div>" + (f'<div><h3>{esc(t("report.applications"))}</h3><ul>{apps}</ul>'
                            "</div>" if apps else "")
          + (f'<div><h3>{esc(t("report.dependencies"))}</h3><ul>{deps}</ul></div>'
             if deps else "") + "</div>" if by_category else "")
         + _table(services)),
        *([("workloads", t("web.tab.workloads"), _table(machines))] if machines.rows else []),
        ("links", t("tab.links"), _table(links)),
        ("unreachable", t("web.tab.unreachable"), _table(unreachable)),
        ("nodes", t("tab.nodes"),
         (f'<h3>{esc(t("report.by_vendor"))}</h3><ul class="inline">{by_vendor}</ul>'
          if by_vendor else "") + f"<details><summary>{esc(t('report.all_nodes'))}"
         f"</summary>{_table(nodes)}</details>"),
    ]
    toc = "".join(f'<a href="#{key}">{esc(name)}</a>' for key, name, _body in sections)
    body = "".join(f'<section id="{key}"><h2>{esc(name)}</h2>{content}</section>'
                   for key, name, content in sections)
    return f"""<!doctype html>
<html lang="{t.lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="snowth_my_net {esc(__version__)}">
<title>{esc(title)} — {esc(when)}</title>
<style>{STYLE}</style>
</head>
<body>
<header><h1>{esc(title)}</h1>
<p class="sub">{esc(t("report.generated", when=when, zone=local_zone()))} · snowth_my_net
{esc(__version__)}</p><nav>{toc}</nav></header>
<main>{body}</main>
<footer>{esc(t("report.footer"))}</footer>
</body>
</html>
"""


STYLE = """
:root { --text: #16222d; --muted: #566676; --line: #d3d9df; --panel: #fbfcfd; --bg: #eceff2;
  --accent: #0b7285; --card: #fff; --stripe: #f4f6f8; --link: #8a99a8; --router: #6741d9;
  --firewall: #c92a2a; --wireless: #e67700; --server: #2b8a3e; color-scheme: light; }
@media screen and (prefers-color-scheme: dark) {
  :root { --text: #e2e8ee; --muted: #91a0af; --line: #26333e; --panel: #172029; --bg: #0f151b;
    --accent: #5cc4d6; --card: #111920; --stripe: #1a242d; --link: #61707e; --router: #b197fc;
    --firewall: #ff8787; --wireless: #ffc078; --server: #8ce99a; color-scheme: dark; }
}
* { box-sizing: border-box; }
body { margin: 0; font: 14px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  color: var(--text); background: var(--bg); }
header, main, footer { max-width: 1280px; margin: 0 auto; padding: 0 24px; }
header { padding-top: 28px; }
h1 { font-size: 24px; margin: 0 0 4px; }
h2 { font-size: 18px; margin: 0 0 12px; border-bottom: 2px solid var(--accent);
  padding-bottom: 4px; }
h3 { font-size: 13px; text-transform: uppercase; letter-spacing: .04em; color: var(--muted);
  margin: 0 0 6px; }
.sub, .note, footer { color: var(--muted); font-size: 12.5px; }
nav { display: flex; flex-wrap: wrap; gap: 6px 16px; margin: 12px 0 0; }
nav a { color: var(--accent); text-decoration: none; }
section { background: var(--panel); border: 1px solid var(--line); border-radius: 8px;
  padding: 18px 20px; margin: 18px 0; overflow-x: auto; break-inside: avoid-page; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }
.tile { border: 1px solid var(--line); border-radius: 8px; padding: 12px; background: var(--card); }
.tile .n { display: block; font-size: 26px; font-weight: 650; }
.tile .l { color: var(--muted); font-size: 12px; }
table { border-collapse: collapse; width: 100%; font-size: 12.5px; }
th { text-align: left; font-size: 11px; letter-spacing: .04em; color: var(--muted);
  text-transform: uppercase; border-bottom: 1px solid var(--line); padding: 6px 8px; }
td { border-bottom: 1px solid var(--line); padding: 5px 8px; vertical-align: top; }
tr:nth-child(even) td { background: var(--stripe); }
.c-seen, .c-first_seen, .c-ip, .c-mac, .c-port { white-space: nowrap; }
.c-status, .c-why { min-width: 17em; }
.c-image, .c-product { overflow-wrap: anywhere; min-width: 11em; }
.cols { display: flex; flex-wrap: wrap; gap: 24px; margin: 0 0 14px; }
ul { margin: 0; padding-left: 18px; }
ul.inline { display: flex; flex-wrap: wrap; gap: 4px 18px; list-style: none; padding: 0;
  margin: 0 0 10px; }
.empty { color: var(--muted); }
details summary { cursor: pointer; color: var(--accent); margin: 8px 0; }
.drawing { overflow-x: auto; background: var(--card); border: 1px solid var(--line);
  border-radius: 6px; padding: 8px; }
svg.topology { display: block; margin: 0 auto; }
svg .links polyline { fill: none; stroke: var(--link); stroke-width: 1.5; }
svg rect { fill: var(--card); stroke: var(--accent); stroke-width: 1.5; }
svg .external rect { stroke-dasharray: 5 4; stroke: var(--link); }
svg .t-router rect { stroke: var(--router); } svg .t-firewall rect { stroke: var(--firewall); }
svg .t-wireless rect { stroke: var(--wireless); } svg .t-server rect { stroke: var(--server); }
svg text { font: 12px system-ui, sans-serif; text-anchor: middle; fill: var(--text); }
svg text.sub { font-size: 11px; fill: var(--muted); }
footer { padding: 6px 24px 30px; }
@media print {
  body { background: #fff; } nav { display: none; }
  .drawing { overflow: visible; border: 0; padding: 0; }
  svg.topology { max-width: 100%; height: auto; }
  section { border: 0; padding: 0; margin: 0 0 18px; break-inside: auto; }
  details > summary { display: none; } details > * { display: block; }
}
"""
