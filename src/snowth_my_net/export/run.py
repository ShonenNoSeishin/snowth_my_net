"""``export``: build every configured output from the state, atomically."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path

from snowth_my_net.clock import Clock, iso_z
from snowth_my_net.collect.identify import effective_type
from snowth_my_net.config.effective import settings_for
from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.export.atomic import atomic_write
from snowth_my_net.export.csvout import (
    LINKS_HEADER,
    EmptyExport,
    devices_csv,
    nodes_header,
    render_csv,
)
from snowth_my_net.export.naming import NameInput, assign_names
from snowth_my_net.export.portscsv import PORTS_HEADER, port_rows
from snowth_my_net.logs import get_logger
from snowth_my_net.snmp.target import split_host_port
from snowth_my_net.state.repo import DAY, Repo

log = get_logger("export")

# Outputs implemented so far; the others arrive with their phase.
IMPLEMENTED = {"devices", "nodes", "links", "ports", "snapshot", "map", "services", "report",
               "workloads"}
WORKLOADS_HEADER = ('Kind,Name,"Runs On",State,"IP Addresses","MAC Addresses",Ports,Image,Stack,'
                    'Source,"Last Seen"')


@dataclass
class ExportResult:
    written: list[Path] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        return 1 if self.failed else 0


def exported_devices(loaded: LoadedConfig, repo: Repo, now: int) -> tuple[list, dict[int, str]]:
    """Devices inside the retention window and their final names (the join key)."""
    cfg = loaded.cfg
    manual = repo.manual_settings()
    devices = []
    settings = {}
    for row in repo.devices(since=now - cfg.general.retention_days * DAY):
        d = dict(row)
        host = split_host_port(d["mgmt_address"])[0]
        s = settings[d["id"]] = settings_for(cfg, host, manual)
        d["detected_type"] = d["device_type"] or ""
        d["device_type"], d["type_rule"], d["type_reason"] = effective_type(
            d["device_type"] or "", d["type_rule"] or "", d["type_reason"] or "", s.type,
            s.source("type"))
        devices.append(d)
    names = assign_names(
        (NameInput(d["id"], d["sys_name"] or "", split_host_port(d["mgmt_address"])[0],
                   settings[d["id"]].name) for d in devices),
        cfg.general.device_name,
    )
    return devices, names


def refresh_dns(loaded: LoadedConfig, repo: Repo, ips: list[str], now: int,
                ptr_lookup=None) -> int:
    """Look up the PTR names missing from (or expired in) the cache. Returns the count."""
    import asyncio

    from snowth_my_net.enrich.dns import dnspython_ptr, resolve_ptrs

    dns_cfg = loaded.cfg.dns
    if not dns_cfg.enabled:
        return 0
    fresh = repo.dns_fresh(now)
    wanted = sorted({ip for ip in ips if ip and ip not in fresh})
    if not wanted:
        return 0
    lookup = ptr_lookup or dnspython_ptr(dns_cfg)
    results = asyncio.run(resolve_ptrs(wanted, dns_cfg, lookup, dns_cfg.budget))
    repo.save_dns(results, now, dns_cfg.cache_ttl, dns_cfg.negative_ttl)
    if len(results) < len(wanted):
        log.warning("DNS budget spent: %d of %d PTR lookups done, the rest at the next export",
                    len(results), len(wanted))
    return len(results)


def refresh_probes(loaded: LoadedConfig, repo: Repo, ips: list[str], now: int,
                   force: bool = False) -> int:
    """Ask the hosts their own names, for the protocols ``names.probe`` lists.

    One packet per address and per protocol, only inside ``names.networks``, cached like a PTR
    answer. Off unless asked for: this sends traffic to every node rather than to the devices
    being polled.
    """
    from snowth_my_net.enrich.probe import may_ask, probe_many

    cfg = loaded.cfg.names
    if not cfg.probe:
        return 0
    asked = 0
    for source in cfg.probe:
        fresh = set() if force else repo.probe_fresh(now, source)   # force: ask again anyway
        wanted = sorted({ip for ip in ips
                         if ip and ip not in fresh and may_ask(loaded.cfg, ip)})
        if not wanted:
            continue
        results = asyncio.run(probe_many(source, wanted, cfg.timeout, cfg.budget))
        repo.save_probes(source, results, now, cfg.cache_ttl, cfg.negative_ttl)
        asked += len(results)
        if len(results) < len(wanted):
            log.warning("%s budget spent: %d of %d asked, the rest at the next export",
                        source, len(results), len(wanted))
    return asked


class ViewCache:
    """Builds the node view (and refreshes DNS) once per export, only if an output needs it."""

    def __init__(self, loaded: LoadedConfig, repo: Repo, now: int, ptr_lookup=None) -> None:
        self.loaded, self.repo, self.now, self.ptr_lookup = loaded, repo, now, ptr_lookup
        self._view = None

    def get(self):
        if self._view is None:
            from snowth_my_net.merge.view import build_view

            view = build_view(self.loaded, self.repo, self.now)
            ips = [n.current_ip.ip for n in view.nodes if n.current_ip]
            if refresh_dns(self.loaded, self.repo, ips, self.now, self.ptr_lookup):
                view.dns = self.repo.dns_names(self.now)
            if self.loaded.cfg.names.at_export and refresh_probes(
                    self.loaded, self.repo, ips, self.now):
                view.load_probes(self.repo, self.now)
            self._view = view
        return self._view


def nodes_csv(loaded: LoadedConfig, repo: Repo, now: int, ptr_lookup=None,
              views: ViewCache | None = None) -> bytes:
    cfg = loaded.cfg
    view = (views or ViewCache(loaded, repo, now, ptr_lookup)).get()
    rows = view.rows()
    if not rows and "nodes" not in cfg.export.allow_empty:
        raise EmptyExport("nodes.csv would have no data row")
    header = nodes_header(cfg.export.nodes.include_name, cfg.export.nodes.include_description)
    return render_csv(header, rows, cfg.export.csv.line_terminator, cfg.export.csv.formula_safe)


def links_csv(loaded: LoadedConfig, views: ViewCache) -> bytes:
    cfg = loaded.cfg
    rows = views.get().link_rows()
    if not rows and "links" not in cfg.export.allow_empty:
        raise EmptyExport("links.csv would have no data row")
    return render_csv(LINKS_HEADER, rows, cfg.export.csv.line_terminator,
                      cfg.export.csv.formula_safe)


def ports_csv(loaded: LoadedConfig, repo: Repo, views: ViewCache, devices: list) -> bytes:
    cfg = loaded.cfg
    rows = port_rows(views.get(), repo, devices, cfg.export.links.include_endpoints)
    if not rows and "ports" not in cfg.export.allow_empty:
        raise EmptyExport("ports.csv would have no data row")
    return render_csv(PORTS_HEADER, rows, cfg.export.csv.line_terminator,
                      cfg.export.csv.formula_safe)


def services_csv(loaded: LoadedConfig, repo: Repo, views: ViewCache, devices: list,
                 names: dict, now: int) -> bytes:
    from snowth_my_net.services import report

    cfg = loaded.cfg
    rows = report.csv_rows(report.rows(loaded, repo, views.get(), devices, names, now))
    if not rows and "services" not in cfg.export.allow_empty:
        raise EmptyExport("services.csv would have no data row")
    return render_csv(report.SERVICES_HEADER, rows, cfg.export.csv.line_terminator,
                      cfg.export.csv.formula_safe)


def export(loaded: LoadedConfig, repo: Repo, clock: Clock,
           only: list[str] | None = None, ptr_lookup=None) -> ExportResult:
    from snowth_my_net.export import maps
    from snowth_my_net.export.snapshot import build_snapshot

    cfg = loaded.cfg
    out_dir = loaded.paths.output_dir
    result = ExportResult()
    now = clock.now()
    devices, names = exported_devices(loaded, repo, now)
    views = ViewCache(loaded, repo, now, ptr_lookup)
    wanted = list(only or cfg.export.files)
    # The service scan adds its file to the usual ones; the others never change shape for it.
    from snowth_my_net.services import settings

    # Turned on in the file or on the page, or run once by hand: what was found is exported.
    with_services = settings.effective(loaded).enabled or bool(repo.services())
    if only is None and with_services and "services" not in wanted:
        wanted.append("services")
    if only is None and "workloads" not in wanted and repo.workloads():
        wanted.append("workloads")           # only once an integration listed something
    if only is None and cfg.export.report and "report" not in wanted:
        wanted.append("report")              # last: it reads what the others are made of
    for name in wanted:
        if name not in IMPLEMENTED:
            result.pending.append(name)
            continue
        outputs: list[tuple[Path, bytes]] = []
        try:
            if name == "devices":
                outputs.append((out_dir / "devices.csv", devices_csv(
                    devices, names, cfg.export.devices.include_type,
                    cfg.export.csv.line_terminator,
                    allow_empty="devices" in cfg.export.allow_empty,
                    safe=cfg.export.csv.formula_safe)))
            elif name == "nodes":
                outputs.append((out_dir / "nodes.csv",
                                nodes_csv(loaded, repo, now, ptr_lookup, views)))
            elif name == "links":
                outputs.append((out_dir / "links.csv", links_csv(loaded, views)))
            elif name == "ports":
                outputs.append((out_dir / "ports.csv", ports_csv(loaded, repo, views, devices)))
            elif name == "workloads":
                rows = [[w["kind"], w["name"], w["host"], w["state"],
                         " ".join(a["ip"] for a in w["addresses"] if a.get("ip")),
                         " ".join(a["mac"] for a in w["addresses"] if a.get("mac")),
                         " ".join(f"{p['published']}:{p['port']}/{p['proto']}" if p.get(
                             "published") else f"{p['port']}/{p['proto']}" for p in w["ports"]),
                         w["image"], w["stack"], w["source"], iso_z(w["last_seen"])]
                        for w in repo.workloads()]
                outputs.append((out_dir / "workloads.csv", render_csv(
                    WORKLOADS_HEADER, rows, cfg.export.csv.line_terminator,
                    cfg.export.csv.formula_safe)))
            elif name == "report":
                from snowth_my_net.export.synthesis import render

                outputs.append((out_dir / "report.html", render(loaded, repo, now).encode()))
            elif name == "services":
                outputs.append((out_dir / "services.csv", services_csv(
                    loaded, repo, views, devices, names, now)))
            elif name == "snapshot":
                snapshot = build_snapshot(loaded, repo, views.get(), devices, now)
                if with_services:                          # absent otherwise: same shape as before
                    from snowth_my_net.services import report

                    snapshot.update(report.snapshot(
                        report.rows(loaded, repo, views.get(), devices, names, now),
                        repo.dependencies()))
                outputs.append((out_dir / "snapshot.json", (json.dumps(
                    snapshot, indent=2, ensure_ascii=False) + "\n").encode("utf-8")))
            elif name == "map":
                graph = maps.build_graph(views.get(), devices, cfg.export.map.endpoints)
                for fmt in cfg.export.map.formats:
                    if fmt == "dot":
                        text = maps.render_dot(graph)
                    elif fmt == "mmd":
                        text = maps.render_mermaid(graph)
                    else:
                        text = maps.render_html(graph, "snowth_my_net map", iso_z(now))
                    outputs.append((out_dir / f"map.{fmt}", text.encode("utf-8")))
        except EmptyExport as exc:
            log.error("%s; the previous file is kept and will not be pushed", exc)
            result.failed.append((name, str(exc)))
            continue
        for path, data in outputs:
            atomic_write(path, data)
            log.info("wrote %s (%d bytes)", path, len(data))
            result.written.append(path)
    if only is None and loaded.exporters:
        _python_exporters(loaded, repo, views, devices, now, result)
    if result.pending:
        log.info("not produced yet (later phases): %s", ", ".join(result.pending))
    return result


def _python_exporters(loaded: LoadedConfig, repo: Repo, views: ViewCache, devices: list,
                      now: int, result: ExportResult) -> None:
    """Files of Python extensions, built from the snapshot. One failure never stops the rest."""
    from snowth_my_net.export.snapshot import build_snapshot

    snapshot = build_snapshot(loaded, repo, views.get(), devices, now)
    for extension, exporter in loaded.exporters:
        label = f"py:{extension}:{exporter.filename}"
        try:
            data = exporter.func(snapshot)
            if isinstance(data, str):
                data = data.encode("utf-8")
            if not isinstance(data, bytes | bytearray):
                raise TypeError(f"an exporter returns bytes, not {type(data).__name__}")
            path = loaded.paths.output_dir / exporter.filename
            atomic_write(path, bytes(data))
        except Exception as exc:  # extension code: report and continue
            log.error("exporter %s failed: %s: %s", label, type(exc).__name__, exc)
            result.failed.append((label, f"{type(exc).__name__}: {exc}"))
            continue
        log.info("wrote %s (%d bytes, %s)", path, len(data), label)
        result.written.append(path)
