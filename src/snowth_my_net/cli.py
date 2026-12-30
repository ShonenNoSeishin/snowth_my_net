"""Command-line interface.

Exit codes: 0 OK · 1 partial failure · 2 configuration or usage error ·
3 the state is locked by another run beyond the allowed wait · 130 interrupted.
Human-readable output on stdout (``--json`` for scripts), logs on stderr.
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import os
import sys
import tempfile
from importlib import resources
from pathlib import Path
from types import SimpleNamespace

from snowth_my_net import __version__
from snowth_my_net.clock import Clock, iso_z
from snowth_my_net.collect.check import check_devices, config_warnings, secret_warnings
from snowth_my_net.collect.discovery import PlannedTarget, plan_targets, resolve_seeds
from snowth_my_net.collect.engine import Collector, RunReport
from snowth_my_net.collect.identify import effective_type
from snowth_my_net.collect.probe import ProbeInputError
from snowth_my_net.config.effective import settings_for
from snowth_my_net.config.loader import LoadedConfig, find_config, load_config
from snowth_my_net.config.manual import ManualError, normalize_address
from snowth_my_net.config.validate import ConfigError, parse_network
from snowth_my_net.export.atomic import atomic_write
from snowth_my_net.export.naming import base_name
from snowth_my_net.export.run import export, exported_devices
from snowth_my_net.lock import LockBusy, StateLock
from snowth_my_net.logs import REDACTOR, get_logger, setup_logging
from snowth_my_net.snmp.target import AddressError, parse_target, split_host_port
from snowth_my_net.state.db import StateError, open_db
from snowth_my_net.state.repo import Repo

EXIT_OK, EXIT_PARTIAL, EXIT_CONFIG, EXIT_LOCKED, EXIT_INTERRUPTED = 0, 1, 2, 3, 130

log = get_logger("cli")


# --------------------------------------------------------------------------- output helpers


def out(text: str = "") -> None:
    sys.stdout.write(REDACTOR.redact(text) + "\n")


def out_json(data: object) -> None:
    out(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def table(headers: list[str], rows: list[list[object]]) -> str:
    cells = [[str(c) for c in row] for row in rows]
    widths = [max([len(h)] + [len(r[i]) for r in cells]) for i, h in enumerate(headers)]
    lines = ["  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip()]
    lines += ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip()
              for r in cells]
    return "\n".join(lines)


# --------------------------------------------------------------------------- common plumbing


def load(args: argparse.Namespace) -> LoadedConfig:
    loaded = load_config(find_config(args.config), state_dir=args.state_dir,
                         output_dir=args.output_dir)
    general = loaded.cfg.general
    setup_logging(args.log_level or general.log_level, args.log_file or general.log_file,
                  args.quiet)
    return loaded


class Locked:
    """Hold the state lock for the duration of a writing command."""

    def __init__(self, loaded: LoadedConfig, command: str, wait: float) -> None:
        self.lock = StateLock(loaded.paths.lock_file, command)
        self.wait = wait

    def __enter__(self) -> Locked:
        self.lock.acquire(self.wait)
        return self

    def __exit__(self, *exc: object) -> None:
        self.lock.release()


def resolved_credentials(loaded: LoadedConfig):
    creds, warnings = loaded.resolve_credentials()
    for warning in warnings:
        log.warning("%s", warning)
    return creds


# --------------------------------------------------------------------------- commands


def cmd_init(args: argparse.Namespace) -> int:
    dest = Path(args.output or args.config or "snowth_my_net.yml")
    if dest.exists() and not args.force:
        log.error("%s already exists (use --force to overwrite)", dest)
        return EXIT_CONFIG
    text = resources.files("snowth_my_net.config").joinpath("example.yml").read_text("utf-8")
    atomic_write(dest, text.encode("utf-8"), mode=0o640)
    out(f"Wrote {dest}.")
    out("Next steps:")
    out("  1. put each secret in its own file under general.secrets_dir, chmod 600")
    out("     (e.g. /etc/snowth_my_net/secrets/snmp_v3_auth), or use *_env variables;")
    out("  2. edit discovery.seeds / discovery.allowed;")
    out(f"  3. run: snowth_my_net --config {dest} check")
    return EXIT_OK


def _report_dict(report: RunReport) -> dict:
    devices = []
    for r in report.results:
        ident = r.ident
        if ident is not None:
            ident = dataclasses.replace(ident)
            ident.device_type, ident.type_rule, ident.type_reason = effective_type(
                ident.device_type, ident.type_rule, ident.type_reason, r.settings.type,
                r.settings.source("type"))
        devices.append({
            "address": str(r.target), "origin": r.origin, "status": r.status,
            "alias_of": str(r.alias_of.target) if r.alias_of else None,
            "credential": r.credential, "attempts": [list(a) for a in r.attempts],
            "error": r.error, "sys_name": r.system.name if r.system else None,
            "vendor": ident.vendor if ident else None, "model": ident.model if ident else None,
            "serial": ident.serial if ident else None,
            "os": ident.os_name if ident else None,
            "os_version": ident.os_version if ident else None,
            "device_type": ident.device_type if ident else None,
            "type_rule": ident.type_rule if ident else None,
            "type_reason": ident.type_reason if ident else None,
            "base_mac": r.system.base_mac if r.system else None,
            "duration_s": r.duration_s, "warnings": r.warnings,
            "functions": {name: {"status": o.status, "rows": o.rows, "ms": o.duration_ms,
                                 "detail": o.detail} for name, o in r.outcomes.items()},
        })
    return {"run_id": report.run_id, "command": report.command, "status": report.status,
            "exit_code": report.exit_code, "stats": report.stats, "errors": report.errors,
            "notes": report.notes, "devices": devices}


def _render_report(report: RunReport, loaded: LoadedConfig) -> str:
    rows = []
    for r in sorted(report.results, key=lambda x: x.target.sort_key()):
        name = base_name(r.system.name if r.system else "", r.target.host, r.settings.name,
                         loaded.cfg.general.device_name) if r.system else "-"
        ident = r.ident
        if ident is not None:
            ident = dataclasses.replace(ident, device_type=effective_type(
                ident.device_type, ident.type_rule, ident.type_reason, r.settings.type,
                r.settings.source("type"))[0])
        if r.alias_of is not None:
            status = f"alias of {r.alias_of.target}"
        else:
            status = r.status
            bad = [f"{o.function}:{o.status}" for o in r.outcomes.values()
                   if o.status not in ("ok", "absent", "skipped")]
            if bad:
                status += f" ({', '.join(bad)})"
        rows.append([name, str(r.target), status, r.credential or "-",
                     (ident.device_type or "-") if ident else "-",
                     (ident.vendor or "-") if ident else "-",
                     (ident.model or "-") if ident else "-", f"{r.duration_s:.1f}s"])
    lines = [table(["DEVICE", "ADDRESS", "STATUS", "CREDENTIAL", "TYPE", "VENDOR", "MODEL",
                    "TIME"], rows)] if rows else []
    for r in report.results:
        if r.error:
            lines.append(f"{r.target}: {r.error}")
    s = report.stats
    lines.append(f"{report.command} run {report.run_id or '(dry run)'}: {report.status} — "
                 f"{s.get('devices', 0)} device(s), {s.get('reachable', 0)} reachable, "
                 f"{s.get('failing', 0)} failing, {s.get('aliases', 0)} alias(es), "
                 f"{s.get('duration_s', 0)}s")
    lines += [f"note: {n}" for n in report.notes]
    lines += [f"note: {r.target}: {w}" for r in report.results for w in r.warnings]
    lines += [f"error: {e}" for e in report.errors]
    return "\n".join(lines)


def run_event_hooks(args: argparse.Namespace, loaded: LoadedConfig, event: str, status: str,
                    payload: dict, run_id: int | None = None,
                    extra: dict[str, str] | None = None) -> list:
    """Hooks of an event, unless --no-hooks; always called without the state lock."""
    if getattr(args, "no_hooks", False) or not loaded.cfg.hooks.events()[event]:
        return []
    from snowth_my_net.hooks import run_hooks

    return run_hooks(loaded, event, status, payload, run_id, extra)


def hooks_exit(code: int, results: list) -> int:
    return max(code, EXIT_PARTIAL) if any(not r.ok for r in results) else code


def print_hooks(results: list) -> None:
    for r in results:
        state = "skipped" if r.skipped else ("ok" if r.ok else "FAILED")
        out(f"hook {r.event}/{r.name}: {state}" + (f" — {r.detail}" if r.detail and not r.ok
                                                     else ""))


def status_of(code: int, something_done: bool) -> str:
    return "ok" if code == EXIT_OK else ("partial" if something_done else "failed")


def _switched_off(args: argparse.Namespace, loaded: LoadedConfig, what: str) -> bool:
    """True for what the scheduler starts when the Features page stopped it."""
    if not getattr(args, "scheduled", False) or what not in loaded.paused:
        return False
    log.debug("%s: switched off on the Features page", what)
    return True


def cmd_collect(args: argparse.Namespace, mode: str = "collect") -> int:
    loaded = load(args)
    if _switched_off(args, loaded, "collect"):
        return EXIT_OK
    cfg = loaded.cfg
    creds = resolved_credentials(loaded)
    only = set(args.device) if args.device else None
    wait = cfg.general.lock_wait.collect if mode == "collect" else cfg.general.lock_wait.default
    if getattr(args, "dry_run", False):
        report = asyncio.run(Collector(loaded, None, creds, Clock(), mode).run(only))
    else:
        with Locked(loaded, mode, wait):
            conn = open_db(loaded.paths.state_file)
            try:
                report = asyncio.run(Collector(loaded, Repo(conn), creds, Clock(), mode).run(only))
                if mode == "collect" and only is None:
                    _read_integrations(loaded, Repo(conn))   # same process: no extra wake-up
            finally:
                conn.close()
    hooks = []
    if mode == "collect" and not getattr(args, "dry_run", False):
        hooks = run_event_hooks(args, loaded, "after_collect", report.status,
                                {"collect": _report_dict(report)}, report.run_id)
    code = hooks_exit(report.exit_code, hooks)
    if args.json:
        payload = _report_dict(report)
        if hooks:
            payload |= {"hooks": [h.as_dict() for h in hooks], "exit_code": code}
        out_json(payload)
    else:
        out(_render_report(report, loaded))
        print_hooks(hooks)
    return code


def _read_integrations(loaded: LoadedConfig, repo: Repo, only: str | None = None) -> list:
    """Docker, Podman, Proxmox: each one that is on, after the SNMP collect. A failure is logged
    and leaves the collect's own status alone: the devices were polled either way."""
    from snowth_my_net.integrations import run as integrations_run
    from snowth_my_net.integrations import store

    if not any(i.enabled for i in store.every(loaded)):
        return []
    try:
        return integrations_run.run(loaded, repo, Clock().now(), only)
    except Exception:                     # an integration must never break the collect
        log.exception("integrations: unexpected failure")
        return []


def cmd_portable(args: argparse.Namespace) -> int:
    from snowth_my_net.portable import app

    # The terminal of someone on a site: the link and what goes wrong, not every request.
    setup_logging(args.log_level or "warning", args.log_file, args.quiet)
    return app.run(Path(args.dir), args.language, args.port, not args.no_browser)


def cmd_docker_proxy(args: argparse.Namespace) -> int:
    from snowth_my_net.integrations import proxy

    log.info("docker proxy on %s:%s for %s: GET /containers/json and /info only", args.listen,
             args.port, args.socket)
    return proxy.serve(args.listen, args.port, args.socket)


def cmd_integrations(args: argparse.Namespace) -> int:
    """List the integrations, or read them now (all, or the one named)."""
    from snowth_my_net.integrations import store

    loaded = load(args)
    if args.action == "list":
        rows = [{"name": i.name, "kind": i.kind, "origin": i.origin, "enabled": i.enabled,
                 "verified": i.verified, "url": i.cfg.url, "problems": i.problems}
                for i in store.every(loaded)]
        if args.json:
            out_json({"integrations": rows})
        else:
            for r in rows or [{"name": "-", "kind": "no integration configured", "origin": "",
                               "enabled": True, "verified": True, "url": "", "problems": []}]:
                state = "on" if r["enabled"] else "off"
                trust = "" if r["verified"] else "  (certificate NOT verified)"
                out(f"{r['name']:<16} {r['kind']:<8} {state:<4} {r['origin']:<13} "
                    f"{r['url']}{trust}")
        return EXIT_OK
    with Locked(loaded, "integrations", loaded.cfg.general.lock_wait.default):
        conn = open_db(loaded.paths.state_file)
        try:
            repo = Repo(conn)
            run_id = repo.start_run("integrations", Clock().now())
            results = _read_integrations(loaded, repo, args.name)
            failed = [r for r in results if r.error]
            status = "failed" if results and len(failed) == len(results) else (
                "partial" if failed else "ok")
            repo.finish_run(run_id, status, Clock().now(),
                            {"read": len(results), "failed": len(failed),
                             "workloads": sum(r.workloads for r in results)})
        finally:
            conn.close()
    payload = {"results": [dataclasses.asdict(r) for r in results]}
    if args.json:
        out_json(payload)
    else:
        if not results:
            out("no integration is on (integrations: in the configuration, or the page)")
        for r in results:
            out(f"{r.name}: " + (f"FAILED — {r.error}" if r.error else
                                 f"{r.workloads} workload(s), {r.services} service(s)"))
    return EXIT_PARTIAL if any(r.error for r in results) else EXIT_OK


def cmd_discover(args: argparse.Namespace) -> int:
    return cmd_collect(args, mode="discover")


def cmd_export(args: argparse.Namespace) -> int:
    loaded = load(args)
    only = [f.strip() for f in args.only.split(",")] if args.only else None
    with Locked(loaded, "export", loaded.cfg.general.lock_wait.default):
        conn = open_db(loaded.paths.state_file)
        try:
            result = export(loaded, Repo(conn), Clock(), only)
        finally:
            conn.close()
    payload = {"written": [str(p) for p in result.written], "failed": result.failed,
               "pending": result.pending}
    hooks = run_event_hooks(args, loaded, "after_export",
                            status_of(result.exit_code, bool(result.written)),
                            {"export": payload})
    code = hooks_exit(result.exit_code, hooks)
    if args.json:
        out_json({**payload, "exit_code": code}
                 | ({"hooks": [h.as_dict() for h in hooks]} if hooks else {}))
    else:
        for path in result.written:
            out(f"wrote {path}")
        for name, reason in result.failed:
            out(f"FAILED {name}: {reason}")
        print_hooks(hooks)
    return code


def _push_summary(outcomes, warnings, as_json: bool) -> int:
    failed = [o for o in outcomes if not o.ok]
    if as_json:
        return EXIT_PARTIAL if failed else EXIT_OK
    for warning in warnings:
        out(f"warning  {warning}")
    if outcomes:
        out(table(["TARGET", "FILE", "RESULT", "HTTP", "TIME", "DETAIL"],
                  [[o.target, o.file, "OK" if o.ok else "FAILED", o.status or "-",
                    f"{o.duration_ms} ms", (o.detail or "")[:90]] for o in outcomes]))
    else:
        out("no push target configured")
    return EXIT_PARTIAL if failed else EXIT_OK


def cmd_push(args: argparse.Namespace) -> int:
    from snowth_my_net.push.http import PushError, push_all

    loaded = load(args)
    if "push" in loaded.paused:
        raise ManualError("push is switched off on the Features page of the interface")
    with Locked(loaded, "push", loaded.cfg.general.lock_wait.default):
        try:
            outcomes, warnings = push_all(loaded, target_name=args.target, files=args.file,
                                          wait=args.wait, dry_run=args.dry_run)
        except PushError as exc:
            raise ManualError(str(exc)) from None
    for warning in warnings:
        log.warning("%s", warning)
    code = _push_summary(outcomes, warnings, args.json)
    hooks = [] if args.dry_run or not outcomes else run_event_hooks(
        args, loaded, "after_push", status_of(code, any(o.ok for o in outcomes)),
        {"push": [o.as_dict() for o in outcomes]})
    code = hooks_exit(code, hooks)
    if args.json:
        out_json({"results": [o.as_dict() for o in outcomes], "warnings": warnings,
                  "exit_code": code} | ({"hooks": [h.as_dict() for h in hooks]} if hooks else {}))
    else:
        print_hooks(hooks)
    return code


def cmd_run(args: argparse.Namespace) -> int:
    from snowth_my_net.push.http import push_all

    loaded = load(args)
    if _switched_off(args, loaded, "export"):
        return EXIT_OK
    cfg = loaded.cfg
    codes = []
    payload: dict = {}
    collected = None
    outcomes: list = []
    with Locked(loaded, "run", cfg.general.lock_wait.default):
        conn = open_db(loaded.paths.state_file)
        try:
            repo = Repo(conn)
            if not args.no_collect:
                creds = resolved_credentials(loaded)
                report = asyncio.run(Collector(loaded, repo, creds, Clock()).run())
                collected = report
                codes.append(report.exit_code)
                payload["collect"] = _report_dict(report)
                if not args.json:
                    out(_render_report(report, loaded))
            result = export(loaded, repo, Clock())
            codes.append(result.exit_code)
            payload["export"] = {"written": [str(p) for p in result.written],
                                 "failed": result.failed}
            if not args.json:
                for path in result.written:
                    out(f"wrote {path}")
                for name, reason in result.failed:
                    out(f"FAILED {name}: {reason}")
        finally:
            conn.close()
        if not args.no_push and cfg.push.targets and "push" not in loaded.paused:
            failed = {name: f"export failed in this run: {reason}"
                      for name, reason in result.failed}
            outcomes, warnings = push_all(loaded, wait=args.wait, available=failed)
            for warning in warnings:
                log.warning("%s", warning)
            codes.append(_push_summary(outcomes, warnings, args.json))
            payload["push"] = [o.as_dict() for o in outcomes]
    # Hooks run once the lock is released, in the order of the stages.
    hooks = []
    if collected is not None:
        hooks += run_event_hooks(args, loaded, "after_collect", collected.status,
                                 {"collect": payload["collect"]}, collected.run_id)
    hooks += run_event_hooks(args, loaded, "after_export",
                             status_of(result.exit_code, bool(result.written)),
                             {"export": payload["export"]})
    if outcomes:
        push_ok = all(o.ok for o in outcomes)
        hooks += run_event_hooks(args, loaded, "after_push",
                                 "ok" if push_ok else status_of(1, any(o.ok for o in outcomes)),
                                 {"push": payload["push"]})
    code = hooks_exit(max(codes) if codes else EXIT_OK, hooks)
    if args.json:
        out_json({**payload, "exit_code": code}
                 | ({"hooks": [h.as_dict() for h in hooks]} if hooks else {}))
    else:
        print_hooks(hooks)
    return code


def cmd_cron_print(args: argparse.Namespace) -> int:
    from snowth_my_net.reports.service import all_reports
    from snowth_my_net.schedule.planning import render_crontab

    loaded = load(args)
    repo = _state_readonly(loaded)
    try:
        reports, warnings = all_reports(loaded, repo.reports_stored() if repo else {})
    finally:
        if repo:
            repo.conn.close()
    for warning in warnings:
        log.warning("%s", warning)
    sys.stdout.write(render_crontab(loaded, args.format, args.user, args.binary,
                                    args.config_path, reports))
    return EXIT_OK


def cmd_health(args: argparse.Namespace) -> int:
    from snowth_my_net.config.validate import parse_duration
    from snowth_my_net.schedule.planning import max_collect_age

    loaded = load(args)
    if args.max_age:
        try:
            max_age, origin = parse_duration(args.max_age), "--max-age"
        except ValueError as exc:
            raise ManualError(str(exc)) from None
    else:
        max_age, origin = max_collect_age(loaded)
    now = Clock().now()
    last = None
    if loaded.paths.state_file.exists():
        conn = open_db(loaded.paths.state_file, readonly=True)
        try:
            last = Repo(conn).last_successful_collect()
        finally:
            conn.close()
    age = None if last is None else now - last["finished_at"]
    paused = "collect" in loaded.paused          # stopped on purpose: nothing is late
    healthy = paused or (age is not None and age <= max_age)
    if args.json:
        out_json({"healthy": healthy, "age_s": age, "max_age_s": max_age, "max_age_from": origin,
                  "paused": paused, "last_collect": None if last is None else {
                      "run_id": last["id"], "finished_at": iso_z(last["finished_at"]),
                      "status": last["status"]}})
    elif paused:
        out("OK: the automatic collect is switched off on the Features page")
    elif last is None:
        out(f"UNHEALTHY: no successful collect yet (max age {max_age}s, {origin})")
    else:
        state = "OK" if healthy else "UNHEALTHY"
        out(f"{state}: last successful collect {iso_z(last['finished_at'])} ({last['status']}), "
            f"{age}s ago, max {max_age}s ({origin})")
    return EXIT_OK if healthy else EXIT_PARTIAL


def cmd_show(args: argparse.Namespace) -> int:
    loaded = load(args)
    conn = open_db(loaded.paths.state_file, readonly=True)
    try:
        repo = Repo(conn)
        if args.what == "devices":
            devices, names = exported_devices(loaded, repo, Clock().now())
            data = [{
                "name": names[d["id"]], "ip": split_host_port(d["mgmt_address"])[0],
                "address": d["mgmt_address"], "vendor": d["vendor"], "model": d["model"],
                "serial": d["serial"], "os": d["os_name"], "os_version": d["os_version"],
                "device_type": d["device_type"], "type_rule": d["type_rule"],
                "type_reason": d["type_reason"], "base_mac": d["base_mac"],
                "location": d["sys_location"], "credential": d["credential"],
                "last_seen": iso_z(d["last_seen"]), "last_collect": d["last_collect_status"],
            } for d in devices]
            data.sort(key=lambda x: x["name"].casefold())
            if args.json:
                out_json(data)
            else:
                out(table(["NAME", "IP", "VENDOR", "MODEL", "OS", "TYPE", "TYPE RULE", "STATUS",
                           "LAST SEEN"],
                          [[x["name"], x["ip"], x["vendor"] or "", x["model"] or "",
                            f"{x['os'] or ''} {x['os_version'] or ''}".strip(),
                            x["device_type"] or "", x["type_rule"] or "",
                            x["last_collect"] or "", x["last_seen"]] for x in data]))
        elif args.what == "tables":
            last = repo.last_successful_collect()
            if last is None:
                out("no collect yet")
                return EXIT_OK
            names = {d["id"]: (d["sys_name"] or d["mgmt_address"])
                     for d in repo.devices()}
            rows = [{"device": names.get(st["device_id"], f"#{st['device_id']}"),
                     "table": st["function"], "status": st["status"], "rows": st["rows"] or 0,
                     "ms": st["duration_ms"] or 0, "detail": st["detail"] or ""}
                    for st in repo.statuses(last["id"])]
            if args.filter:
                needle = args.filter.casefold()
                rows = [r for r in rows
                        if needle in f"{r['device']} {r['table']} {r['status']}".casefold()]
            rows.sort(key=lambda r: (r["status"] == "ok", r["device"], r["table"]))
            if args.json:
                out_json(rows)
            else:
                out(table(["DEVICE", "TABLE", "STATUS", "ROWS", "MS", "DETAIL"],
                          [[r["device"], r["table"], r["status"], str(r["rows"]), str(r["ms"]),
                            r["detail"][:60]] for r in rows]))
                out(f"collect #{last['id']} of {iso_z(last['started_at'])}. "
                    "A MAC table that answered 'empty', or with far fewer rows than the switch "
                    "shows, is why a node has no port: see devices[].vlan_indexing for a Cisco "
                    "that keeps one bridge instance per VLAN.")
        elif args.what == "scans":
            scans = repo.scans()
            rows = [{"address": a, **scan} for a, scan in scans.items()
                    if not args.filter or args.filter.casefold() in (
                        a + " " + " ".join(f"{p['port']} {p['service']} {p['product']}"
                                           for p in scan["ports"])).casefold()]
            if args.json:
                out_json(rows)
            else:
                out(table(["ADDRESS", "PROFILE", "STATUS", "OPEN", "WHEN", "PORTS"],
                          [[r["address"], r["profile"], r["status"], str(len(r["ports"])),
                            iso_z(r["scanned_at"]), _port_line(r["ports"]) or r["detail"] or ""]
                           for r in rows]))
        elif args.what == "excluded":
            import collections

            from snowth_my_net.merge.view import build_view

            rows = build_view(loaded, repo, Clock().now()).left_out()
            if args.filter:
                needle = args.filter.casefold()
                rows = [r for r in rows if needle in f"{r['mac']} {r['reason']} "
                        f"{r['vendor']} {' '.join(r['seen_by'])}".casefold()]
            if args.json:
                out_json(rows)
            else:
                by_reason = collections.Counter(r["reason"] for r in rows)
                out(table(["LEFT OUT BECAUSE", "MACS", "EXAMPLE"],
                          [[reason, str(count),
                            next(r["mac"] for r in rows if r["reason"] == reason)]
                           for reason, count in by_reason.most_common()]))
                ghosts = [r for r in rows if r["reason"] == "link_local_only"]
                if ghosts:
                    out("")
                    families = collections.Counter(r["mac"][:8] for r in ghosts)
                    out(table(["MAKER PREFIX", "LEFT OUT", "ON A PORT", "VENDOR", "SEEN BY"],
                              [[prefix, str(count),
                                str(next(r["siblings"] for r in ghosts
                                         if r["mac"].startswith(prefix))),
                                next(r["vendor"] for r in ghosts
                                     if r["mac"].startswith(prefix))[:28],
                                ", ".join(sorted({d for r in ghosts
                                                  if r["mac"].startswith(prefix)
                                                  for d in r["seen_by"]}))[:40]]
                               for prefix, count in families.most_common()]))
                    out("ON A PORT counts the MACs of the same maker prefix that a MAC table "
                        "does see: more than zero means the same hardware is known on both "
                        "sides (a second interface of equipment you already have); zero means "
                        "nothing was ever seen on a wire.")
        elif args.what == "uplinks":
            from snowth_my_net.merge.view import build_view

            view = build_view(loaded, repo, Clock().now())
            rows = view.uplink_ports()
            if args.filter:
                needle = args.filter.casefold()
                rows = [r for r in rows
                        if needle in f"{r['device']} {r['port']} {r['why']}".casefold()]
            if args.json:
                out_json(rows)
            else:
                out(table(["DEVICE", "PORT", "MACS", "EVIDENCE", "ORPHANS", "WHY"],
                          [[r["device"], r["port"], str(r["macs"]), r["evidence"],
                            str(r["orphans"]), r["why"][:70]] for r in rows]))
                guesses = [r for r in rows if r["evidence"] == "guess"]
                out(f"{len(rows)} uplink port(s); {len(guesses)} held by the MAC count alone, "
                    f"costing {sum(r['orphans'] for r in guesses)} MAC(s) their position.")
                if guesses:
                    out("A port with many orphans and no LLDP may be an access point or a "
                        "hypervisor: raise uplink_mac_threshold for that device, or list the "
                        "port in access_ports.")
                recoverable = view.behind_soft_uplinks()
                if recoverable:
                    out(f"{recoverable} MAC(s) would get a position with "
                        "nodes.uplink_fallback: true — the port they were learned on, marked "
                        "'behind that port, not necessarily on it'. That is what a tool "
                        "reporting the learning port gives you, and the shape of an unmanaged "
                        "switch.")
        elif args.what == "links":
            from snowth_my_net.merge.view import build_view

            rows = build_view(loaded, repo, Clock().now()).link_rows()
            if args.filter:
                needle = args.filter.casefold()
                rows = [r for r in rows if any(needle in c.casefold() for c in r)]
            if args.json:
                keys = ["local_device", "local_port", "remote_device", "remote_port", "protocol",
                        "last_seen"]
                out_json([dict(zip(keys, r, strict=True)) for r in rows])
            else:
                out(table(["LOCAL DEVICE", "LOCAL PORT", "REMOTE DEVICE", "REMOTE PORT",
                           "PROTOCOL", "LAST SEEN"], rows))
                out(f"{len(rows)} link(s)")
        elif args.what == "nodes":
            from snowth_my_net.merge.view import build_view

            headers = ["MAC", "VENDOR", "IP", "DNS", "SWITCH", "PORT", "VLAN", "LAST SEEN"]
            rows = build_view(loaded, repo, Clock().now()).rows()
            if args.filter:
                needle = args.filter.casefold()
                rows = [r for r in rows if any(needle in c.casefold() for c in r)]
            if args.limit:
                rows = rows[:args.limit]
            if args.json:
                keys = ["mac", "vendor", "ip", "dns_name", "switch", "port", "vlan", "last_seen"]
                out_json([dict(zip(keys, r, strict=True)) for r in rows])
            else:
                out(table(headers, rows))
                out(f"{len(rows)} row(s)")
        else:
            runs = [dict(r) for r in repo.recent_runs(args.limit or 20)]
            if args.json:
                out_json(runs)
            else:
                out(table(["ID", "COMMAND", "STARTED", "FINISHED", "STATUS"],
                          [[r["id"], r["command"], iso_z(r["started_at"]),
                            iso_z(r["finished_at"]), r["status"] or "running"] for r in runs]))
    finally:
        conn.close()
    return EXIT_OK


def cmd_check(args: argparse.Namespace) -> int:
    loaded = load(args)
    cfg, paths = loaded.cfg, loaded.paths
    creds = resolved_credentials(loaded)
    warnings = config_warnings(loaded) + secret_warnings(creds)

    known = []
    state_line = f"no state yet at {paths.state_file}"
    if paths.state_file.exists():
        try:
            conn = open_db(paths.state_file, readonly=True)
            repo = Repo(conn)
            known = repo.targets()
            last = repo.last_successful_collect()
            state_line = (f"{paths.state_file}: last successful collect "
                          f"{iso_z(last['finished_at'])} ({last['status']})" if last
                          else f"{paths.state_file}: no successful collect yet")
            conn.close()
        except StateError as exc:
            state_line = f"{paths.state_file}: {exc}"
    try:
        paths.output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=paths.output_dir, prefix=".check-"):
            pass
        output_line = f"{paths.output_dir}: writable"
    except OSError as exc:
        output_line = f"{paths.output_dir}: NOT writable ({exc.strerror})"
        warnings.append(f"output directory {paths.output_dir} is not writable")

    seeds = asyncio.run(resolve_seeds(cfg))
    only = set(args.addresses) if args.addresses else None
    planned, notes = plan_targets(cfg, seeds.targets, known, only)
    if only:
        listed = {str(p.target) for p in planned}
        for address in args.addresses:
            target = parse_target(address, cfg.general.snmp.port)
            if str(target) not in listed:
                planned.append(PlannedTarget(target, "cli"))
    state_repo = _state_readonly(loaded)
    try:
        collectors = _collectors(loaded, state_repo)
    finally:
        if state_repo:
            state_repo.conn.close()
    results = asyncio.run(check_devices(loaded, creds, planned, args.quick,
                                        collectors=collectors))

    if args.save:
        with Locked(loaded, "check", cfg.general.lock_wait.default):
            conn = open_db(paths.state_file)
            try:
                repo = Repo(conn)
                now = Clock().now()
                for dc in results:
                    if dc.reachable:
                        repo.remember_credential(dc.address, dc.credential, now)
            finally:
                conn.close()

    failed = [dc for dc in results if dc.failed and not dc.tolerated]
    if args.json:
        out_json({
            "config": str(paths.config_file), "state": state_line, "output": output_line,
            "warnings": warnings, "seed_errors": seeds.errors, "notes": notes,
            "devices": [{
                "address": dc.address, "reachable": dc.reachable, "credential": dc.credential,
                "attempts": [list(a) for a in dc.attempts], "rtt_ms": dc.rtt_ms,
                "sys_name": dc.sys_name, "sys_object_id": dc.object_id,
                "vendor": dc.ident.vendor if dc.ident else None,
                "model": dc.ident.model if dc.ident else None,
                "os": dc.ident.os_name if dc.ident else None,
                "os_version": dc.ident.os_version if dc.ident else None,
                "device_type": dc.ident.device_type if dc.ident else None,
                "type_rule": dc.ident.type_rule if dc.ident else None,
                "type_reason": dc.ident.type_reason if dc.ident else None,
                "mibs": dc.mibs, "warnings": dc.warnings, "error": dc.error,
            } for dc in results],
            "exit_code": EXIT_PARTIAL if failed or seeds.errors else EXIT_OK,
        })
    else:
        out(f"config   {paths.config_file}: OK ({len(cfg.credentials)} credential(s), "
            f"{len(cfg.discovery.seeds)} seed(s))")
        out(f"state    {state_line}")
        out(f"output   {output_line}")
        for w in warnings:
            out(f"warning  {w}")
        for e in seeds.errors:
            out(f"error    {e}")
        for n in notes:
            out(f"note     {n}")
        for dc in sorted(results, key=lambda d: d.address):
            out("")
            if not dc.reachable:
                out(f"{dc.address}  UNREACHABLE — {dc.error}"
                    + ("  (tolerate_failure)" if dc.tolerated else ""))
                continue
            ident = dc.ident
            out(f"{dc.address}  {dc.sys_name or '(no sysName)'}  credential {dc.credential}  "
                f"{dc.rtt_ms} ms")
            if ident:
                typ = (f"{ident.device_type} ({ident.type_rule}: {ident.type_reason})"
                       if ident.device_type else "(empty: no sure evidence)")
                out(f"  identity  {ident.vendor or '?'} {ident.model or '?'}  "
                    f"{ident.os_name or '?'} {ident.os_version or ''}".rstrip())
                out(f"  type      {typ}")
            out("  mibs      " + "  ".join(f"{k} {v}" for k, v in dc.mibs.items()))
            for w in dc.warnings:
                out(f"  warning   {w}")
    return EXIT_PARTIAL if failed or seeds.errors else EXIT_OK


def _state_readonly(loaded: LoadedConfig) -> Repo | None:
    if not loaded.paths.state_file.exists():
        return None
    try:
        return Repo(open_db(loaded.paths.state_file, readonly=True))
    except StateError as exc:
        log.warning("state: %s", exc)
        return None


def _state_facts(repo: Repo | None, target) -> tuple[dict, str | None, dict | None]:
    """(manual settings, remembered credential, stored device row) for one address."""
    if repo is None:
        return {}, None, None
    manual = repo.manual_settings()
    row = repo.conn.execute("SELECT credential, device_id FROM targets WHERE address = ?",
                            (str(target),)).fetchone()
    device = repo.find_device(str(target))
    if row is None and device is not None:
        row = repo.conn.execute("SELECT credential, device_id FROM targets WHERE device_id = ? "
                                "AND is_alias = 0", (device["id"],)).fetchone()
    return manual, row["credential"] if row else None, dict(device) if device else None


def cmd_probe(args: argparse.Namespace) -> int:
    from snowth_my_net.collect.identify import identify
    from snowth_my_net.collect.model import TypeEvidence
    from snowth_my_net.collect.presets import get_preset, suggestions
    from snowth_my_net.collect.probe import connect, parse_oid_input, run_oid, run_preset
    from snowth_my_net.snmp.client import EnginePool

    loaded = load(args)
    creds = resolved_credentials(loaded)
    target = parse_target(args.address, loaded.cfg.general.snmp.port)
    repo = _state_readonly(loaded)
    manual, remembered, stored = _state_facts(repo, target)
    if repo:
        repo.conn.close()
    items = []
    for item in args.items:
        preset = get_preset(item)
        items.append(preset if preset else parse_oid_input(item))
    if args.limit < 1:
        raise ProbeInputError("--limit must be at least 1")

    async def go():
        pool = EnginePool()
        try:
            conn = await connect(loaded, creds, target, pool, manual, remembered)
            if not conn.ok:
                return conn, None, "", []
            ident = identify(conn.system, [], TypeEvidence(), conn.settings.type,
                             override_source=conn.settings.source("type"))
            device_type, rule = ident.device_type, ident.type_rule
            if not device_type and stored and stored["device_type"]:
                device_type, rule = stored["device_type"], stored["type_rule"]
            timeout = float(conn.settings.snmp.table_timeout)
            pen = conn.system.pen
            results = []
            if not items:
                for preset, suggested in suggestions(device_type):
                    if suggested or args.all:
                        table = await run_preset(conn.client, preset, "en", 1, pen, timeout)
                        results.append((preset, suggested, table))
            else:
                for item in items:
                    if isinstance(item, tuple):
                        table = await run_oid(conn.client, item, args.mode, args.limit, timeout)
                    else:
                        table = await run_preset(conn.client, item, "en", args.limit, pen,
                                                 timeout)
                    results.append((item, None, table))
            return conn, device_type, rule, results
        finally:
            pool.close()

    conn, device_type, rule, results = asyncio.run(go())
    if not conn.ok:
        if args.json:
            out_json({"address": str(target), "reachable": False, "error": conn.error,
                      "attempts": [list(a) for a in conn.attempts]})
        else:
            out(f"{target}: UNREACHABLE — {conn.error}")
        return EXIT_PARTIAL
    failed = any(t.status in ("error", "timeout") for _i, _s, t in results) if items else False
    header = (f"{target}  {conn.system.name or '(no sysName)'} — type "
              f"{device_type or '(empty)'}{f' ({rule})' if rule else ''} — credential "
              f"{conn.credential} — {conn.rtt_ms} ms")
    if args.json:
        payload = {"address": str(target), "reachable": True, "sys_name": conn.system.name,
                   "credential": conn.credential, "device_type": device_type or "",
                   "type_rule": rule}
        if items:
            payload["results"] = [t.as_dict() for _i, _s, t in results]
        else:
            payload["presets"] = [{"name": p.name, "suggested": s, "status": t.status,
                                   "title": p.title_en, "detail": t.detail}
                                  for p, s, t in results]
        out_json(payload)
        return EXIT_PARTIAL if failed else EXIT_OK
    out(header)
    if not items:
        out("")
        out(table(["PRESET", "", "STATUS", "DESCRIPTION"],
                  [[p.name, "*" if s else "", t.status, p.title_en] for p, s, t in results]))
        out("")
        hidden = "" if args.all else "; --all also tries the presets not suggested for this type"
        out(f"* suggested for the type. Run: snowth_my_net probe {target} PRESET{hidden}")
        return EXIT_OK
    for _item, _s, t in results:
        out("")
        out(f"{t.title} — {t.status}, {len(t.rows)} row(s), {t.requests} request(s), "
            f"{t.duration_ms} ms" + (f" — {t.detail}" if t.detail else ""))
        if t.rows:
            out(table(t.headers, t.rows))
        if t.truncated:
            out(f"(stopped at {args.limit} rows per column; use --limit)")
    return EXIT_PARTIAL if failed else EXIT_OK


def _settings_rows(loaded: LoadedConfig, host: str, manual: dict) -> list[list[str]]:
    from snowth_my_net.config.manual import MANUAL_KEYS

    effective = settings_for(loaded.cfg, host, manual)
    rows = []
    for key in MANUAL_KEYS:
        value = effective.get(key)
        shown = ",".join(value) if isinstance(value, list) else ("" if value is None else value)
        rows.append([key, str(shown), effective.source(key)])
    return rows


def cmd_device_show(args: argparse.Namespace) -> int:
    loaded = load(args)
    host = normalize_address(args.address)
    repo = _state_readonly(loaded)
    manual, _cred, stored = _state_facts(
        repo, parse_target(args.address, loaded.cfg.general.snmp.port))
    if repo:
        repo.conn.close()
    rows = _settings_rows(loaded, host, manual)
    if args.json:
        out_json({"address": host, "settings": [dict(zip(("key", "value", "source"), r,
                                                         strict=True)) for r in rows],
                  "detected_type": stored["device_type"] if stored else None,
                  "detected_rule": stored["type_rule"] if stored else None})
        return EXIT_OK
    if stored:
        out(f"{host}  {stored['sys_name'] or ''} — detected type "
            f"{stored['device_type'] or '(empty)'} ({stored['type_rule'] or 'no evidence'})")
    else:
        out(f"{host}  (never collected)")
    out(table(["SETTING", "VALUE", "SOURCE"], rows))
    out("Sources: manual = set by hand (wins), config = config.yml, default = built-in.")
    return EXIT_OK


def _state_rw(loaded: LoadedConfig) -> Repo:
    return Repo(open_db(loaded.paths.state_file))


def cmd_device_set(args: argparse.Namespace) -> int:
    from snowth_my_net.config.manual import parse_assignment

    loaded = load(args)
    host = normalize_address(args.address)
    values = dict(parse_assignment(a, loaded.cfg) for a in args.assignments)
    repo = _state_rw(loaded)
    try:
        repo.set_manual(host, values, Clock().now())
        manual = repo.manual_settings()
    finally:
        repo.conn.close()
    if args.json:
        out_json({"address": host, "set": values})
    else:
        for key, value in values.items():
            out(f"{host}: {key} = {value}  (manual)")
        if "type" in values:
            out("The type is a label: it never prevents a collection (ARP, MAC tables, LLDP "
                "and CDP are always attempted unless a feature is set to off).")
    del manual
    return EXIT_OK


def cmd_device_unset(args: argparse.Namespace) -> int:
    from snowth_my_net.config.manual import check_key

    loaded = load(args)
    host = normalize_address(args.address)
    if not args.keys and not args.all:
        raise ManualError("give the keys to remove, or --all")
    keys = None if args.all else [check_key(k) for k in args.keys]
    repo = _state_rw(loaded)
    try:
        removed = repo.unset_manual(host, keys)
    finally:
        repo.conn.close()
    out(f"{host}: {removed} manual value(s) removed")
    return EXIT_OK


def cmd_device_add(args: argparse.Namespace) -> int:
    loaded = load(args)
    target = parse_target(args.address, loaded.cfg.general.snmp.port)
    excluded = [n for n in loaded.cfg.discovery.exclude
                if n and n.version == target.ip.version and target.ip in n]
    if excluded:
        raise ManualError(f"{target} is inside discovery.exclude ({excluded[0]}); "
                          "remove it from the exclusions first")
    repo = _state_rw(loaded)
    try:
        repo.ensure_target(str(target), "manual", 0, Clock().now())
    finally:
        repo.conn.close()
    out(f"{target} added; it will be polled by the next collect "
        f"(try now: snowth_my_net check {target})")
    return EXIT_OK


def cmd_device_remove(args: argparse.Namespace) -> int:
    loaded = load(args)
    target = parse_target(args.address, loaded.cfg.general.snmp.port)
    repo = _state_rw(loaded)
    try:
        repo.remove_target(str(target))
    finally:
        repo.conn.close()
    out(f"{target} forgotten (device, history and manual settings)")
    seeds = asyncio.run(resolve_seeds(loaded.cfg)).targets
    if any(str(t) == str(target) for t, _ in seeds):
        out("Note: it is a seed in config.yml, so the next collect will find it again. "
            "To stop polling it, use: snowth_my_net device set "
            f"{target.host} disabled=true")
    return EXIT_OK


def cmd_device_export(args: argparse.Namespace) -> int:
    import yaml

    from snowth_my_net.config.manual import to_override_entries

    loaded = load(args)
    repo = _state_readonly(loaded)
    manual = repo.manual_settings() if repo else {}
    if repo:
        repo.conn.close()
    entries = to_override_entries(manual)
    if args.json:
        out_json({"devices": entries})
    else:
        out("# Manual settings exported by snowth_my_net; paste under devices: in config.yml")
        out(yaml.safe_dump({"devices": entries}, sort_keys=False, allow_unicode=True).rstrip())
    return EXIT_OK


def cmd_device_import(args: argparse.Namespace) -> int:
    import yaml

    from snowth_my_net.config.manual import from_override_entries

    loaded = load(args)
    try:
        data = yaml.safe_load(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ManualError(f"cannot read {args.file}: {exc}") from None
    if isinstance(data, dict):
        data = data.get("devices")
    settings = from_override_entries(data, loaded.cfg)
    repo = _state_rw(loaded)
    now = Clock().now()
    try:
        for address, values in settings.items():
            if args.replace:
                repo.unset_manual(address)
            if values:
                repo.set_manual(address, values, now)
    finally:
        repo.conn.close()
    out(f"imported manual settings for {len(settings)} address(es)")
    return EXIT_OK


def cmd_explain(args: argparse.Namespace) -> int:
    from snowth_my_net.merge.explain import explain, node_json
    from snowth_my_net.merge.view import build_view

    loaded = load(args)
    conn = open_db(loaded.paths.state_file, readonly=True)
    try:
        view = build_view(loaded, Repo(conn), Clock().now())
        nodes = view.find(args.query)
        if args.json:
            out_json({"query": args.query, "nodes": [node_json(view, n) for n in nodes]})
        else:
            for text, _kind in explain(view, args.query):
                out(text)
    finally:
        conn.close()
    return EXIT_OK if nodes else EXIT_PARTIAL


def cmd_oui_update(args: argparse.Namespace) -> int:
    from snowth_my_net.enrich.oui import update_database

    loaded = load(args)
    source = Path(args.from_file) if args.from_file else None
    try:
        count = update_database(loaded.paths.oui_file, loaded.cfg.oui.urls, source)
    except (OSError, ValueError) as exc:
        log.error("oui-update failed: %s (the current database is kept)", exc)
        return EXIT_PARTIAL
    out(f"{loaded.paths.oui_file}: {count} vendor prefixes")
    return EXIT_OK


def _collectors(loaded: LoadedConfig, repo: Repo | None):
    from snowth_my_net.collect.custom import all_collectors

    collectors, warnings = all_collectors(loaded.collectors, repo.custom_stored() if repo else {})
    for warning in warnings:
        log.warning("%s", warning)
    return collectors


def _scope_text(collector) -> str:
    scope = collector.applies_to
    parts = [f"vendors={','.join(scope.vendors)}" if scope.vendors else "",
             f"types={','.join(scope.types)}" if scope.types else "",
             f"addresses={','.join(map(str, scope.addresses))}" if scope.addresses else "",
             f"sys_object_ids={','.join(scope.sys_object_ids)}" if scope.sys_object_ids else ""]
    return " ".join(p for p in parts if p) or "all devices"


def cmd_custom_list(args: argparse.Namespace) -> int:
    loaded = load(args)
    repo = _state_readonly(loaded)
    collectors = _collectors(loaded, repo)
    if repo:
        repo.conn.close()
    rows = [[c.cfg.name, c.cfg.kind, _scope_text(c.cfg), c.origin, c.cfg.description]
            for c in collectors]
    if args.json:
        out_json([dict(zip(("name", "kind", "applies_to", "origin", "description"), r,
                           strict=True)) for r in rows])
    else:
        out(table(["NAME", "KIND", "APPLIES TO", "ORIGIN", "DESCRIPTION"], rows)
            if rows else "no custom collector (see extensions/*.yml or the TUI OID tester)")
    return EXIT_OK


def cmd_custom_show(args: argparse.Namespace) -> int:
    loaded = load(args)
    repo = _state_readonly(loaded)
    if repo is None:
        raise StateError("no state yet (run collect first)")
    try:
        device = repo.find_device(args.address)
        if device is None:
            raise ManualError(f"{args.address}: unknown device")
        current = repo.custom_current(device["id"])
    finally:
        repo.conn.close()
    if args.json:
        out_json({"device": device["sys_name"], "collectors": {
            name: {**{k: v for k, v in entry.items() if k != "table"},
                   "run_at": iso_z(entry["run_at"]),
                   "table": [list(row) for row in entry["table"]]}
            for name, entry in current.items()}})
        return EXIT_OK
    if not current:
        out(f"{args.address}: no custom value yet")
    for name, entry in sorted(current.items()):
        out(f"{name} — {entry['status']} at {iso_z(entry['run_at'])}"
            + (f" — {entry['detail']}" if entry["detail"] else ""))
        rows = [["", k, v] for k, v in entry["values"].items()] + [list(r) for r in entry["table"]]
        if rows:
            out(table(["INDEX", "COLUMN", "VALUE"], rows))
    return EXIT_OK


def cmd_custom_test(args: argparse.Namespace) -> int:
    from snowth_my_net.collect.custom import CustomResult, DeviceFacts, run_collector
    from snowth_my_net.collect.probe import connect
    from snowth_my_net.snmp.client import EnginePool, SnmpError

    loaded = load(args)
    creds = resolved_credentials(loaded)
    repo = _state_readonly(loaded)
    collectors = {c.cfg.name: c.cfg for c in _collectors(loaded, repo)}
    target = parse_target(args.address, loaded.cfg.general.snmp.port)
    manual, remembered, stored = _state_facts(repo, target)
    if repo:
        repo.conn.close()
    if args.name not in collectors:
        raise ManualError(f"unknown collector {args.name!r} ({', '.join(collectors) or 'none'})")
    collector = collectors[args.name]

    async def go():
        pool = EnginePool()
        try:
            conn = await connect(loaded, creds, target, pool, manual, remembered)
            if not conn.ok:
                return conn, None, None
            result = CustomResult()
            try:
                system = conn.system
                device = stored or {}
                facts = DeviceFacts(target.host, device.get("vendor") or "",
                                    device.get("device_type") or "",
                                    system.object_id if system else "",
                                    system.name if system else "", device.get("model") or "",
                                    device.get("os_name") or "", device.get("os_version") or "")
                await run_collector(conn.client, collector, result, facts)
            except SnmpError as exc:
                return conn, result, str(exc)
            return conn, result, None
        finally:
            pool.close()

    conn, result, error = asyncio.run(go())
    if not conn.ok:
        out(f"{target}: UNREACHABLE — {conn.error}")
        return EXIT_PARTIAL
    rows = [list(r[:3]) for r in result.rows]
    if args.json:
        out_json({"collector": collector.name, "address": str(target), "error": error,
                  "rows": rows, "truncated": result.truncated})
    else:
        out(f"{collector.name} on {target}: {len(rows)} value(s)"
            + (f" — {error}" if error else "") + (" (truncated)" if result.truncated else ""))
        if rows:
            out(table(["INDEX", "COLUMN", "VALUE"], rows))
    return EXIT_PARTIAL if error or not rows else EXIT_OK


def cmd_custom_export(args: argparse.Namespace) -> int:
    import yaml

    loaded = load(args)
    repo = _state_readonly(loaded)
    stored = repo.custom_stored() if repo else {}
    if repo:
        repo.conn.close()
    out("# Custom collectors created in the TUI; can be saved as extensions/<name>.yml")
    out(yaml.safe_dump({"version": 1, "collectors": list(stored.values())}, sort_keys=False,
                       allow_unicode=True).rstrip())
    return EXIT_OK


def cmd_custom_import(args: argparse.Namespace) -> int:
    import yaml

    from snowth_my_net.config.extensions import parse_collector

    loaded = load(args)
    try:
        data = yaml.safe_load(Path(args.file).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ManualError(f"cannot read {args.file}: {exc}") from None
    items = data.get("collectors", []) if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ManualError("expected a collectors: list")
    parsed = [(parse_collector(item), item) for item in items]
    repo = _state_rw(loaded)
    try:
        for collector, item in parsed:
            repo.save_custom_collector(collector.name, item, Clock().now())
    finally:
        repo.conn.close()
    out(f"imported {len(parsed)} collector(s)")
    return EXIT_OK


def cmd_custom_delete(args: argparse.Namespace) -> int:
    loaded = load(args)
    if any(c.cfg.name == args.name for c in loaded.collectors):
        raise ManualError(f"{args.name!r} comes from an extension file; delete it there")
    repo = _state_rw(loaded)
    try:
        deleted = repo.delete_custom_collector(args.name)
    finally:
        repo.conn.close()
    out(f"{args.name}: {'deleted' if deleted else 'not found'}")
    return EXIT_OK if deleted else EXIT_PARTIAL


def cmd_hooks_list(args: argparse.Namespace) -> int:
    import shlex

    loaded = load(args)
    rows = [[event, h.name, shlex.join(h.command), f"{h.timeout}s", h.when]
            for event, hooks in loaded.cfg.hooks.events().items() for h in hooks]
    if args.json:
        out_json([dict(zip(("event", "name", "command", "timeout", "when"), r, strict=True))
                  for r in rows])
    else:
        out(table(["EVENT", "NAME", "COMMAND", "TIMEOUT", "WHEN"], rows)
            if rows else "no hook configured (hooks: in the configuration)")
    return EXIT_OK


def cmd_hooks_test(args: argparse.Namespace) -> int:
    from snowth_my_net.hooks import run_hooks

    loaded = load(args)
    hooks = loaded.cfg.hooks.events()[args.event]
    if args.name and args.name not in {h.name for h in hooks}:
        raise ManualError(f"no hook {args.name!r} in hooks.{args.event} "
                          f"({', '.join(h.name for h in hooks) or 'none'})")
    extra = ({"report": "test-report", "report_file": str(
        loaded.paths.output_dir / "reports" / "test-report.csv")}
        if args.event == "after_report" else None)
    results = run_hooks(loaded, args.event, args.status, {"test": True}, None, extra,
                        only=args.name, dry_run=args.dry_run)
    if args.json:
        out_json([r.as_dict() for r in results])
    elif not results:
        out(f"no hook in hooks.{args.event}")
    else:
        out(table(["HOOK", "RESULT", "EXIT", "TIME", "DETAIL"],
                  [[r.name, "skipped" if r.skipped else ("OK" if r.ok else "FAILED"),
                    "-" if r.returncode is None else r.returncode, f"{r.duration_ms} ms",
                    r.detail[:100]] for r in results]))
    return hooks_exit(EXIT_OK, results)


def cmd_update(args: argparse.Namespace) -> int:
    """Check, prepare, put in place or take back a release (update.sh and the portable edition
    run it; nothing here restarts anything)."""
    from snowth_my_net import updates
    from snowth_my_net.i18n import Translator, detect_language

    if args.do == "state":
        loaded = load(args)
        with Locked(loaded, "update", 60):
            open_db(loaded.paths.state_file).close()
        return EXIT_OK
    root, source = Path(args.dir).resolve(), Path(args.source) if args.source else None
    try:
        if args.do == "rollback":
            out(f"version {updates.rollback(root, args.edition)} is back in place")
        elif args.do == "repair":
            out(f"version {updates.repair(root, args.edition)} is in place")
        elif args.do == "swap":
            out(f"version {updates.swap(root, args.edition)} is in place")
        elif args.do == "prepare":
            found = updates.prepare(root, args.edition, source)
            out(f"version {found.version} ({found.date}): signature and SHA-256 verified")
        else:
            found = updates.latest(args.edition, source)
            newer = updates.is_newer(found)
            out(f"installed: {__version__}\navailable: {found.version} ({found.date})"
                + ("" if newer else " - nothing to do"))
    except updates.UpdateError as exc:
        t = Translator(detect_language("auto"))
        raise ManualError(t(f"upd.err.{exc.key}", **exc.values)) from None
    return EXIT_OK


def cmd_setup(args: argparse.Namespace) -> int:
    """Serve the installation form; exit 0 once it wrote the deployment, 1 if abandoned."""
    from snowth_my_net.setup import wizard

    getuid = getattr(os, "getuid", lambda: 10001)
    getgid = getattr(os, "getgid", lambda: 10001)
    hostnames = [h.strip() for h in args.hostnames.split(",") if h.strip()]
    defaults = {"hostnames": list(dict.fromkeys([*hostnames, "localhost", "127.0.0.1"])),
                "timezone": args.timezone or _local_timezone(),
                "uid": args.uid if args.uid is not None else getuid(),
                "gid": args.gid if args.gid is not None else getgid(),
                "language": args.language}
    if args.open:
        import webbrowser

        class Opener:
            def write(self, text: str) -> None:
                sys.stdout.write(text)
                for word in text.split():
                    if word.startswith("http://127.0.0.1:"):
                        webbrowser.open(word)

            def flush(self) -> None:
                sys.stdout.flush()

        return wizard.run(Path(args.dir), defaults, args.listen, args.port, args.public_port,
                          args.mode, out=Opener())
    return wizard.run(Path(args.dir), defaults, args.listen, args.port, args.public_port,
                      args.mode)


def _local_timezone() -> str:
    """The host's zone name (Europe/Brussels), or UTC when it cannot be told."""
    zone = os.environ.get("TZ", "")
    if zone and "/" in zone:
        return zone
    try:
        return Path("/etc/timezone").read_text(encoding="utf-8").strip() or "UTC"
    except OSError:
        pass
    try:
        target = os.readlink("/etc/localtime")
    except OSError:
        return "UTC"
    return target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else "UTC"


def cmd_web(args: argparse.Namespace) -> int:
    from snowth_my_net.web.server import serve

    if args.hash_password:
        return _hash_web_password()
    loaded = load(args)
    if args.action == "passwd":
        return _set_web_password(loaded, args.user)
    if args.trusted_proxy:
        loaded.cfg.web.trusted_proxies = [parse_network(value) for value in args.trusted_proxy]
    return serve(loaded, args.bind, args.port)


def _ask_password() -> str:
    """The same password twice, never echoed, never through a clipboard."""
    import getpass

    from snowth_my_net.web.accounts import MIN_LENGTH

    password = getpass.getpass("Password: ")
    if len(password) < MIN_LENGTH:
        raise ManualError(f"the password must be at least {MIN_LENGTH} characters")
    if password != getpass.getpass("Password (again): "):
        raise ManualError("the two passwords differ")
    return password


def _hash_web_password() -> int:
    """Print the hash of a password, for a declarative web.auth.users[].password_file."""
    from snowth_my_net.web.auth import hash_password

    out(hash_password(_ask_password()))
    return EXIT_OK


def _set_web_password(loaded: LoadedConfig, name: str | None) -> int:
    """Set the password of a web account, in place: no file to edit, no hash to paste."""
    from snowth_my_net.web.accounts import STORE_NAME, Store
    from snowth_my_net.web.auth import hash_password

    users = {user.name: user for user in loaded.cfg.web.auth.users}
    if not users:
        raise ManualError("no account yet: add one under web.auth.users in "
                          f"{loaded.paths.config_file} (docs/en/web.md)")
    store = Store(loaded.paths.state_dir / STORE_NAME)
    # Accounts made on the Accounts page of the interface: in the store, with a role.
    made = {n for n, account in store.read().items() if account.role and n not in users}
    every = sorted({*users, *made})
    if name is None:
        if len(every) > 1:
            raise ManualError("several accounts: name the one to change (" + ", ".join(every)
                              + ")")
        name = every[0]
    if name not in users and name not in made:
        raise ManualError(f"no account named '{name}' (" + ", ".join(every) + ")")
    chosen = users.get(name)
    if chosen is not None and (chosen.password_file or chosen.password_env):
        source = chosen.password_file or f"${chosen.password_env}"
        raise ManualError(f"the password of '{name}' comes from {source}: change it there, or "
                          "drop password_file/password_env to manage it with this command")
    store.set(name, hash_password(_ask_password()), must_change=False)
    out(f"password set for '{name}'")
    log.info("password set for web user '%s'", name)
    return EXIT_OK


def cmd_dns(args: argparse.Namespace) -> int:
    loaded = load(args)
    if args.action == "check":
        return _dns_check(loaded, args)
    if args.action == "probe":
        return _dns_probe(loaded, args)
    with Locked(loaded, "dns flush", loaded.cfg.general.lock_wait.default):
        conn = open_db(loaded.paths.state_file)
        try:
            repo = Repo(conn)
            dropped = repo.forget_dns(only_misses=args.misses_only)
            dropped += repo.forget_probes(only_misses=args.misses_only)
        finally:
            conn.close()
    kind = "unresolved address(es)" if args.misses_only else "cached answer(s)"
    log.info("dns flush: %s %s forgotten", dropped, kind)
    if args.json:
        out_json({"forgotten": dropped, "misses_only": args.misses_only})
    else:
        out(f"forgotten: {dropped} {kind}. The next export asks the resolver again.")
    return EXIT_OK


def _dns_check(loaded: LoadedConfig, args: argparse.Namespace) -> int:
    """Ask the configured resolvers for these addresses, and say what came back.

    The same code path as an export, with the configuration as it stands: it answers "is my
    resolver the one I think, and does it hold a reverse zone for this address?" without
    waiting for an export or reading a cache.
    """
    import dns.exception
    import dns.resolver

    from snowth_my_net.enrich.dns import make_resolver

    cfg = loaded.cfg.dns
    resolver = make_resolver(cfg)
    resolvers = [str(r) for r in resolver.nameservers]

    async def one(host: str) -> dict:
        """The same call an export makes, plus which server answered: a list of resolvers
        hides that, and attributing an answer to the wrong one sends you looking in the
        wrong place."""
        try:
            answer = await resolver.resolve_address(host)
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return {"address": host, "name": None, "status": "nxdomain", "server": ""}
        except dns.exception.Timeout:
            return {"address": host, "name": None, "status": "timeout", "server": ""}
        except dns.exception.DNSException as exc:
            return {"address": host, "name": None, "status": "error",
                    "server": "", "detail": type(exc).__name__}
        name = next((r.to_text().rstrip(".") for r in answer), None)
        return {"address": host, "name": name, "status": "ok" if name else "nxdomain",
                "server": str(getattr(answer, "nameserver", ""))}

    rows = [asyncio.run(one(normalize_address(address))) for address in args.addresses]
    if args.json:
        out_json({"resolvers": resolvers, "enabled": cfg.enabled, "results": rows})
        return EXIT_OK
    out(f"resolvers: {', '.join(resolvers) or '(none)'}"
        + ("" if cfg.enabled else "   dns.enabled is false: an export resolves nothing"))
    out(table(["ADDRESS", "NAME", "ANSWER", "ANSWERED BY"],
              [[r["address"], r["name"] or "-", r["status"], r["server"]] for r in rows]))
    meaning = {
        "ok": "a name was found: the DNS Name column will carry it",
        "nxdomain": "the resolver answered 'no such name': either no reverse zone for this "
                    "subnet, or nothing registered a PTR for this address",
        "timeout": "no resolver answered at all: unreachable (port 53 open both UDP and TCP, "
                   "from the host's address since the container is NATed?) or slower than "
                   "dns.timeout. Every resolver in the list was tried",
        "error": "the resolver refused or failed: check it serves this client",
    }
    for status in dict.fromkeys(r["status"] for r in rows):
        out(f"{status}: {meaning[status]}")
    return EXIT_OK


def cmd_services(args: argparse.Namespace) -> int:
    """Find, show and describe the services the hosts run (see services/run.py)."""
    loaded = load(args)
    if args.action == "scan":
        return _services_scan(loaded, args)
    if args.action in ("label", "depend", "undepend"):
        return _services_edit(loaded, args)
    now = Clock().now()
    conn = open_db(loaded.paths.state_file, readonly=True)
    try:
        repo = Repo(conn)
        rows = [r for r in repo.services() if (not args.items or r["address"] in args.items)
                and (not args.category or r["category"] == args.category)]
        dependencies = repo.dependencies()
    finally:
        conn.close()
    stale = now - loaded.cfg.services.stale_after
    if args.json:
        out_json({"services": [{**dict(r), "stale": r["last_seen"] < stale} for r in rows],
                  "dependencies": dependencies})
        return EXIT_OK
    if not rows:
        out("no service known yet: run 'services scan' (services.enabled for a schedule)")
    for r in rows:
        what = " ".join(x for x in (r["product"], r["version"]) if x)
        gone = "  (not seen lately)" if r["last_seen"] < stale else ""
        app = f"  [{r['application']}]" if r["application"] else ""
        out(f"{r['address']:<16} {r['port']:>5}/{r['proto']:<3} {r['name']:<28} "
            f"{r['category']:<18} {r['confidence']:<8} {what}{app}{gone}")
    for d in dependencies:
        joiner = " -> " if d["kind"] == "path" else " <- "
        out(f"dependency #{d['id']} {d['name'] or d['kind']}: {joiner.join(d['members'])}")
    return EXIT_OK


def _service_key(text: str) -> tuple[str, int, str]:
    """``192.0.2.10:443`` or ``192.0.2.10:161/udp`` -> (address, port, proto)."""
    import ipaddress

    proto = "tcp"
    if text.endswith(("/tcp", "/udp")):
        text, proto = text[:-4], text[-3:]
    address, _, port = text.rpartition(":")
    try:
        ip = ipaddress.ip_address(address.strip("[]"))
    except ValueError:
        raise ManualError(f"{text!r}: expected ADDRESS:PORT, e.g. 192.0.2.10:443") from None
    if getattr(ip, "scope_id", None):
        raise ManualError(f"{text!r}: an address with a zone (%…) is not a service address")
    address = str(ip)
    if not port.isdigit() or not 0 < int(port) < 65536:
        raise ManualError(f"{text!r}: the port must be 1 to 65535")
    return address, int(port), proto


def _services_edit(loaded: LoadedConfig, args: argparse.Namespace) -> int:
    now = Clock().now()
    with Locked(loaded, f"services {args.action}", loaded.cfg.general.lock_wait.default):
        conn = open_db(loaded.paths.state_file)
        try:
            repo = Repo(conn)
            if args.action == "label":
                if len(args.items) != 2:
                    raise ManualError("label needs ADDRESS:PORT and an application name")
                address, port, proto = _service_key(args.items[0])
                application = args.items[1].strip()
                if len(application) > 64 or not application.isprintable():
                    raise ManualError("an application name is 64 printable characters at most")
                repo.label_service(address, port, proto, application)
                out(f"{address}:{port}/{proto}: " + (application or "no application"))
            elif args.action == "depend":
                if len(args.items) < 2:
                    raise ManualError("a dependency needs two services at least")
                members = []
                for item in args.items:
                    address, port, proto = _service_key(item)
                    members.append(f"{address}:{port}/{proto}")
                number = repo.add_dependency(args.kind, args.name.strip()[:64], members, now)
                out(f"dependency #{number} recorded")
            else:
                if len(args.items) != 1 or not args.items[0].isdigit():
                    raise ManualError("undepend needs the number shown by 'services show'")
                if not repo.remove_dependency(int(args.items[0])):
                    raise ManualError(f"no dependency #{args.items[0]}")
                out(f"dependency #{args.items[0]} removed")
        finally:
            conn.close()
    return EXIT_OK


def _services_scan(loaded: LoadedConfig, args: argparse.Namespace) -> int:
    """Scan, a batch at a time; the state lock is held only to read and to write a batch."""
    from datetime import datetime

    from snowth_my_net.enrich import scan
    from snowth_my_net.merge.view import build_view
    from snowth_my_net.services import run as services_run
    from snowth_my_net.services import settings as service_settings
    from snowth_my_net.services.identify import DefinitionError

    chosen = service_settings.effective(loaded)
    if args.scheduled:
        last = None
        if loaded.paths.state_file.exists():
            conn = open_db(loaded.paths.state_file, readonly=True)
            try:
                row = conn.execute("SELECT MAX(started_at) FROM runs WHERE command = 'services'"
                                   ).fetchone()
            finally:
                conn.close()
            if row and row[0]:
                last = datetime.fromtimestamp(row[0]).astimezone()
        if not service_settings.is_due(chosen, datetime.now().astimezone(), last):
            log.debug("services scan: not due (%s at %s)", chosen.every, chosen.at)
            return EXIT_OK
    elif not chosen.enabled and not args.force:
        raise ManualError("the service scan is off (services.enabled, or the Services page): "
                          "it opens connections to many ports of every host. Turn it on, or "
                          "add --force for one run.")
    loaded = service_settings.apply(loaded, chosen)
    cfg = loaded.cfg.services
    now = Clock().now()
    with Locked(loaded, "services scan", loaded.cfg.general.lock_wait.default):
        conn = open_db(loaded.paths.state_file)
        try:
            repo = Repo(conn)
            view = build_view(loaded, repo, now)
            vendors = {n.current_ip.ip: view.vendor(n) for n in view.nodes
                       if n.current_ip and view.vendor(n)}
            known = sorted({*vendors, *(n.current_ip.ip for n in view.nodes if n.current_ip),
                            *(split_host_port(d["mgmt_address"])[0] for d in repo.devices())})
            run_id = repo.start_run("services", now)
        finally:
            conn.close()

    def save(results: list[dict], matches: dict) -> None:
        with Locked(loaded, "services scan", loaded.cfg.general.lock_wait.default):
            batch = open_db(loaded.paths.state_file)
            try:
                writer = Repo(batch)
                stamp = Clock().now()
                writer.save_scans(results, stamp)
                writer.save_services(matches, stamp)
            finally:
                batch.close()

    try:
        outcome = services_run.run(loaded, known, vendors, save)
        status = "ok" if outcome.remaining == 0 else "partial"
    except (scan.ScanError, DefinitionError) as exc:
        outcome, status = services_run.Outcome(), "failed"
        error = str(exc)
    else:
        error = ""
    with Locked(loaded, "services scan", loaded.cfg.general.lock_wait.default):
        conn = open_db(loaded.paths.state_file)
        try:
            repo = Repo(conn)
            end = Clock().now()
            forgotten = repo.forget_services(end - cfg.forget_after)
            stats = {**dataclasses.asdict(outcome), "forgotten": forgotten}
            if error:
                stats["error"] = error
            repo.finish_run(run_id, status, end, stats)
        finally:
            conn.close()
    if error:
        raise ManualError(error)
    payload = {**dataclasses.asdict(outcome), "forgotten": forgotten, "status": status}
    log.info("services scan: %s address(es) scanned, %s up, %s service(s) named, %s unclaimed "
             "port(s)%s", outcome.scanned, outcome.up, outcome.services, outcome.unclaimed,
             f", {outcome.remaining} left for the next run" if outcome.remaining else "")
    if args.json:
        out_json(payload)
    else:
        out(f"{outcome.scanned} address(es) scanned, {outcome.up} answered: "
            f"{outcome.services} service(s) named, {outcome.unclaimed} open port(s) unclaimed"
            + (f"; {outcome.remaining} address(es) left for the next run" if outcome.remaining
               else "") + ".")
    return EXIT_OK if status == "ok" else EXIT_PARTIAL


def cmd_names(args: argparse.Namespace) -> int:
    """Ask every node its own name now, for the protocols ``names.probe`` lists.

    The same questions an export asks, on their own: scheduled, or from a button, they keep the
    export fast. Answers are cached for ``names.cache_ttl``; ``--force`` asks again regardless.
    """
    from snowth_my_net.export.run import refresh_probes
    from snowth_my_net.merge.view import build_view

    loaded = load(args)
    cfg = loaded.cfg.names
    if not cfg.probe:
        if getattr(args, "scheduled", False):
            return EXIT_OK
        raise ManualError("names.probe is empty: nothing to ask (list netbios, llmnr or mdns)")
    now = Clock().now()
    with Locked(loaded, "names ask", loaded.cfg.general.lock_wait.default):
        conn = open_db(loaded.paths.state_file)
        try:
            repo = Repo(conn)
            view = build_view(loaded, repo, now)
            ips = sorted({n.current_ip.ip for n in view.nodes if n.current_ip})
            asked = refresh_probes(loaded, repo, ips, now, force=args.force)
            outcomes = repo.probe_outcomes(now)
        finally:
            conn.close()
    answered = {ip for ip in ips if any(status == "ok"
                                        for status, _mac, _at in outcomes.get(ip, {}).values())}
    result = {"nodes": len(ips), "asked": asked, "answered": len(answered),
              "silent": len(ips) - len(answered), "protocols": list(cfg.probe)}
    log.info("names ask: %s question(s), %s of %s node(s) have a name stated by the host",
             asked, len(answered), len(ips))
    if args.json:
        out_json(result)
    else:
        out(f"{asked} question(s) sent; {len(answered)} of {len(ips)} node(s) have a name stated "
            f"by the host ({', '.join(cfg.probe)}).")
        if len(answered) < len(ips):
            out("The others are listed, with the reason, on the Unreachable page of the web "
                "interface.")
    return EXIT_OK


def _port_line(ports: list[dict]) -> str:
    """``22/ssh, 80/http (nginx 1.24)`` — the open ports of a scan on one line."""
    return ", ".join(
        f"{p['port']}/{p['service'] or p['proto']}" + (
            f" ({' '.join(x for x in (p['product'], p['version']) if x)})"
            if p["product"] or p["version"] else "") for p in ports)


def cmd_audit(args: argparse.Namespace) -> int:
    """List the devices that still answer to a well-known SNMP community ("public").

    Asked of every polled address that ``discovery`` allows, whatever credential collects it:
    the point is to tell the manager which devices to change. The communities are
    ``general.weak_communities``; they are never used to collect. Exit 1 when some answer.
    """
    from snowth_my_net.collect.engine import snmp_params
    from snowth_my_net.collect.tables.system import IDENTITY_ESSENTIAL
    from snowth_my_net.enrich import scan
    from snowth_my_net.snmp import audit

    loaded = load(args)
    communities = list(dict.fromkeys(c.strip() for c in loaded.cfg.general.weak_communities))
    if not communities:
        raise ManualError("general.weak_communities is empty: nothing to try")
    repo = _state_readonly(loaded)
    rows = [r for r in (repo.targets() if repo else []) if not r["is_alias"]]
    names = {d["id"]: d["sys_name"] or "" for d in repo.devices()} if repo else {}
    if repo:
        repo.conn.close()
    port = loaded.cfg.general.snmp.port
    wanted: dict[str, tuple] = {}
    for r in rows:
        target = parse_target(r["address"], port)
        wanted.setdefault(str(target), (target, names.get(r["device_id"], "")))
    allowed, _skipped = scan.in_scope(loaded.cfg, [t.host for t, _n in wanted.values()])
    chosen = [(t, n) for t, n in wanted.values() if t.host in set(allowed)]
    snmp = loaded.cfg.general.snmp
    params = snmp_params(SimpleNamespace(snmp=snmp))   # type: ignore[arg-type]
    found = asyncio.run(audit.audit([t for t, _n in chosen], communities, params,
                                    snmp.probe_timeout, IDENTITY_ESSENTIAL, snmp.concurrency))
    name_of = {str(t): n for t, n in chosen}
    exposed = [{"address": f.address, "name": name_of.get(f.address, ""),
                "answers": list(f.answers)} for f in found if f.answers]
    exposed.sort(key=lambda e: e["address"])
    payload = {"checked": len(found), "communities": communities, "exposed": exposed,
               "at": Clock().now()}
    audit.save(loaded.paths.audit_file, payload)
    if args.json:
        out_json(payload)
    else:
        for e in exposed:
            out(f"{e['address']}  {e['name'] or '-'}  answers to: {', '.join(e['answers'])}")
        out(f"{len(exposed)}/{len(found)} device(s) answer to a well-known community "
            f"({', '.join(communities)}); change it on them.")
    return EXIT_PARTIAL if exposed else EXIT_OK


def cmd_scan(args: argparse.Namespace) -> int:
    """Scan addresses with nmap, without privilege, and keep what was found for each.

    One address from the web interface, a whole network from here. Only what ``discovery``
    would query is scanned: the rest is named and left alone. The state lock is taken after
    the scan, to write: a scan that takes minutes must not hold every other command.
    """
    from snowth_my_net.enrich import scan

    loaded = load(args)
    try:
        wanted = scan.addresses_of(args.targets)
        allowed, skipped = scan.in_scope(loaded.cfg, wanted)
        if not allowed:
            raise ManualError(
                f"nothing to scan: {skipped[0].address} is {skipped[0].reason}"
                + (f" (and {len(skipped) - 1} more)" if len(skipped) > 1 else ""))
        log.info("scan: %d address(es), profile %s%s", len(allowed), args.profile,
                 f", {len(skipped)} left alone" if skipped else "")
        results = scan.run(allowed, args.profile)
    except scan.ScanError as exc:
        raise ManualError(str(exc)) from None
    with Locked(loaded, "scan", loaded.cfg.general.lock_wait.default):
        conn = open_db(loaded.paths.state_file)
        try:
            Repo(conn).save_scans(results, Clock().now())
        finally:
            conn.close()
    open_ports = sum(len(r["ports"]) for r in results if r["status"] != "suspect")
    suspect = sum(r["status"] == "suspect" for r in results)
    payload = {"scanned": len(results), "up": sum(r["status"] == "ok" for r in results),
               "suspect": suspect, "open_ports": open_ports, "profile": args.profile,
               "skipped": [{"address": s.address, "reason": s.reason} for s in skipped],
               "hosts": results}
    if args.json:
        out_json(payload)
        return EXIT_OK
    for r in results:
        shown = "-" if r["status"] == "suspect" else _port_line(r["ports"]) or r["detail"] or "-"
        out(f"{r['address']}  {r['status']}  {shown}")
    if suspect:
        out(f"WARNING: {suspect} address(es) answer with the same open ports, so a firewall or "
            "proxy on the way probably answers for them; they are marked 'suspect', not 'ok'. "
            "Scan from the same network segment, or check the device in between.")
    out(f"{len(results)} address(es) scanned, {open_ports} open port(s) found"
        + (f"; {len(skipped)} left alone ({skipped[0].reason})" if skipped else "") + ".")
    return EXIT_OK


def _dns_probe(loaded: LoadedConfig, args: argparse.Namespace) -> int:
    """Ask a host its own name, the three ways, and show what each one answers.

    A reverse zone is declared by whoever runs the DNS; NetBIOS and mDNS ask the host itself,
    which is what 'ping -a', 'nbtstat -A' and a scanner do. This measures which of them answers
    on a given network before anything is wired into a collect.
    """
    from snowth_my_net.enrich.dns import dnspython_ptr
    from snowth_my_net.enrich.probe import Answer, ask_all

    cfg = loaded.cfg.dns
    ptr = dnspython_ptr(cfg)

    async def ask(host: str) -> list[Answer]:
        name, status = await ptr(host)
        return [Answer("ptr", name=name or "", detail="" if name else status),
                *await ask_all(host, cfg.timeout)]

    rows = []
    for address in args.addresses:
        host = normalize_address(address)
        for answer in asyncio.run(ask(host)):
            rows.append({"address": host, "source": answer.source, "name": answer.name,
                         "detail": answer.detail, "mac": answer.mac})
    if args.json:
        out_json(rows)
        return EXIT_OK
    out(table(["ADDRESS", "ASKED", "NAME", "WHY NOT", "MAC"],
              [[r["address"], r["source"], r["name"] or "-", r["detail"], r["mac"]]
               for r in rows]))
    out("ptr: what the network says about the host (a reverse zone someone maintains).")
    out("netbios, mdns: what the host says about itself, like 'nbtstat -A' and a scanner. "
        "Useful, and weaker evidence: tell me which of them answers on your network and I "
        "wire it into the collect.")
    return EXIT_OK


def cmd_node(args: argparse.Namespace) -> int:
    """Name a MAC by hand, or list the names. The name outlives every collect."""
    from snowth_my_net.names import NameError_, clean_mac, store_for

    loaded = load(args)
    if args.action == "reset":
        return _forget_nodes(loaded, args)
    names = store_for(loaded.paths)
    field = "description" if args.action == "describe" else "name"
    if args.mac is None:
        stored = names.read()
        if args.json:
            out_json({"names": stored})
        elif not stored:
            out('no name given yet: snowth_my_net node name <MAC> "a name"')
        else:
            out(table(["MAC", "NAME", "DESCRIPTION"],
                      [[mac, entry.get("name", ""), entry.get("description", "")]
                       for mac, entry in sorted(stored.items())]))
        return EXIT_OK
    try:
        mac = clean_mac(args.mac)
        given = names.set(mac, " ".join(args.name), field)
    except NameError_ as exc:
        raise ManualError(str(exc)) from None
    if args.json:
        out_json({"mac": mac, "field": field, "value": given or None})
    else:
        out(f"{mac}: {field} = {given}" if given else f"{mac}: {field} forgotten")
    return EXIT_OK


def _forget_nodes(loaded: LoadedConfig, args: argparse.Namespace) -> int:
    """Empty the MAC and ARP memory; the next collect fills it from today's network."""
    if not args.yes:
        raise ManualError("this deletes every MAC and ARP observation (the devices, the links "
                          "and the names stay); add --yes to confirm")
    with Locked(loaded, "node reset", loaded.cfg.general.lock_wait.default):
        conn = open_db(loaded.paths.state_file)
        try:
            counts = Repo(conn).forget_nodes()
        finally:
            conn.close()
    log.info("node reset: %s MAC and %s ARP observation(s) forgotten",
             counts["fdb"], counts["arp"])
    if args.json:
        out_json(counts)
    else:
        out(f"forgotten: {counts['fdb']} MAC observation(s), {counts['arp']} ARP entry(ies). "
            "Run a collect to fill them again.")
    return EXIT_OK


def cmd_tui(args: argparse.Namespace) -> int:
    loaded = load(args)
    general = loaded.cfg.general
    setup_logging(args.log_level or general.log_level, args.log_file or general.log_file,
                  args.quiet, stderr_output=False)
    from snowth_my_net.tui.app import run_tui

    return run_tui(loaded)


def cmd_version(args: argparse.Namespace) -> int:
    out(f"snowth_my_net {__version__}")
    return EXIT_OK


# --------------------------------------------------------------------------- parser


def _common(parser: argparse.ArgumentParser, suppress: bool) -> None:
    d = (lambda value: argparse.SUPPRESS) if suppress else (lambda value: value)
    parser.add_argument("-c", "--config", default=d(None),
                        help="configuration file (default: $SNOWTH_CONFIG, ./snowth_my_net.yml, "
                             "/etc/snowth_my_net/config.yml)")
    parser.add_argument("--state-dir", default=d(None), help="override general.state_dir")
    parser.add_argument("--output-dir", default=d(None), help="override general.output_dir")
    parser.add_argument("--json", action="store_true", default=d(False),
                        help="machine-readable output on stdout")
    parser.add_argument("--log-level", choices=["debug", "info", "warning", "error"],
                        default=d(None))
    parser.add_argument("--log-file", default=d(None), help="also log to this file")
    parser.add_argument("-q", "--quiet", action="store_true", default=d(False),
                        help="only warnings and errors on stderr")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="snowth_my_net",
        description="Lightweight, read-only SNMP network mapper.",
        epilog="Exit codes: 0 OK, 1 partial failure, 2 configuration error, 3 state locked.",
    )
    _common(parser, suppress=False)
    common = argparse.ArgumentParser(add_help=False)
    _common(common, suppress=True)
    sub = parser.add_subparsers(title="commands", metavar="COMMAND")

    p = sub.add_parser("init", parents=[common], help="write a commented example configuration")
    p.add_argument("--output", "-o", help="destination file")
    p.add_argument("--force", action="store_true", help="overwrite an existing file")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("check", parents=[common],
                       help="diagnose configuration, credentials and MIB support per device")
    p.add_argument("addresses", nargs="*", help="only these addresses (default: every target)")
    p.add_argument("--quick", action="store_true", help="one request per MIB instead of counting")
    p.add_argument("--save", action="store_true", help="remember working credentials")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("discover", parents=[common],
                       help="identify devices (seeds, sweep) without collecting tables")
    p.add_argument("--device", action="append", metavar="ADDR", help="only this address")
    p.add_argument("--dry-run", action="store_true", help="do not write the state")
    p.set_defaults(func=cmd_discover)

    p = sub.add_parser("collect", parents=[common], help="poll every device and update the state")
    p.add_argument("--device", action="append", metavar="ADDR", help="only this address")
    p.add_argument("--no-hooks", action="store_true", help="do not run hooks.after_collect")
    p.add_argument("--scheduled", action="store_true",
                   help="exit at once if the Features page switched the automatic collect off")
    p.set_defaults(func=cmd_collect)

    p = sub.add_parser("export", parents=[common], help="write CSV/JSON/map outputs")
    p.add_argument("--only", help="comma-separated subset: devices,nodes,links,snapshot,map")
    p.add_argument("--no-hooks", action="store_true", help="do not run hooks.after_export")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("push", parents=[common], help="send exported files to the push targets")
    p.add_argument("--target", help="only this target")
    p.add_argument("--file", action="append",
                   choices=["devices", "nodes", "links", "ports", "snapshot"],
                   help="only this file (repeatable)")
    p.add_argument("--wait", action="store_true", default=None,
                   help="wait for 202 jobs to finish (poll:)")
    p.add_argument("--dry-run", action="store_true", help="show what would be sent")
    p.add_argument("--no-hooks", action="store_true", help="do not run hooks.after_push")
    p.set_defaults(func=cmd_push)

    p = sub.add_parser("run", parents=[common], help="collect, export and push in one go")
    p.add_argument("--no-collect", action="store_true", help="skip the collect")
    p.add_argument("--no-push", action="store_true", help="skip the push")
    p.add_argument("--wait", action="store_true", default=None,
                   help="wait for 202 jobs to finish (poll:)")
    p.add_argument("--no-hooks", action="store_true", help="do not run any hook")
    p.add_argument("--scheduled", action="store_true",
                   help="exit at once if the Features page switched the automatic export off")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("cron", parents=[common], help="scheduling helpers")
    cron_sub = p.add_subparsers(title="cron commands", metavar="ACTION", required=True)
    c = cron_sub.add_parser("print", parents=[common],
                            help="print crontab lines generated from schedule:")
    c.add_argument("--format", choices=["crontab", "cron.d", "supercronic"], default="crontab")
    c.add_argument("--user", default="snowth", help="user column for --format cron.d")
    c.add_argument("--binary", help="path of the snowth_my_net command in the lines")
    c.add_argument("--config-path", help="configuration path written in the lines")
    c.set_defaults(func=cmd_cron_print)

    p = sub.add_parser("health", parents=[common],
                       help="fail when the last successful collect is too old")
    p.add_argument("--max-age", help="override the allowed age (e.g. 30m, 2h)")
    p.set_defaults(func=cmd_health)

    p = sub.add_parser("show", parents=[common], help="print what the state knows")
    p.add_argument("what", choices=["devices", "nodes", "links", "runs", "uplinks",
                                    "excluded", "tables", "scans"])
    p.add_argument("--limit", type=int, default=0,
                   help="maximum rows (default: 20 runs, every device and node)")
    p.add_argument("--filter", help="only rows containing this text (any column)")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("probe", parents=[common],
                       help="test OIDs by hand on one device (presets or numeric OIDs)")
    p.add_argument("address", help="device address (IP or IP:port)")
    p.add_argument("items", nargs="*", metavar="PRESET|OID",
                   help="preset names or numeric OIDs; none = list suggested presets")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--get", dest="mode", action="store_const", const="get",
                      help="GET only (numeric OIDs)")
    mode.add_argument("--walk", dest="mode", action="store_const", const="walk",
                      help="walk (numeric OIDs)")
    p.add_argument("--limit", type=int, default=50, help="maximum rows per column (default 50)")
    p.add_argument("--all", action="store_true",
                   help="with no item: also try the presets not suggested for the type")
    p.set_defaults(func=cmd_probe, mode="auto")

    p = sub.add_parser("device", parents=[common],
                       help="manual per-device settings, add or remove a device")
    dsub = p.add_subparsers(title="device commands", metavar="ACTION", required=True)
    d = dsub.add_parser("show", parents=[common], help="effective settings and their source")
    d.add_argument("address")
    d.set_defaults(func=cmd_device_show)
    d = dsub.add_parser("set", parents=[common], help="set values by hand: key=value …")
    d.add_argument("address")
    d.add_argument("assignments", nargs="+", metavar="KEY=VALUE")
    d.set_defaults(func=cmd_device_set)
    d = dsub.add_parser("unset", parents=[common], help="remove manual values")
    d.add_argument("address")
    d.add_argument("keys", nargs="*", metavar="KEY")
    d.add_argument("--all", action="store_true", help="remove every manual value")
    d.set_defaults(func=cmd_device_unset)
    d = dsub.add_parser("add", parents=[common], help="add a device to poll")
    d.add_argument("address")
    d.set_defaults(func=cmd_device_add)
    d = dsub.add_parser("remove", parents=[common], help="forget a device and its settings")
    d.add_argument("address")
    d.set_defaults(func=cmd_device_remove)
    d = dsub.add_parser("export-settings", parents=[common],
                        help="print manual settings as config.yml devices: entries")
    d.set_defaults(func=cmd_device_export)
    d = dsub.add_parser("import-settings", parents=[common],
                        help="load manual settings from a YAML devices: list")
    d.add_argument("file")
    d.add_argument("--replace", action="store_true",
                   help="drop existing manual values of the listed addresses first")
    d.set_defaults(func=cmd_device_import)

    p = sub.add_parser("custom", parents=[common],
                       help="custom collectors: extra OIDs from extensions/*.yml or the TUI")
    csub = p.add_subparsers(title="custom commands", metavar="ACTION", required=True)
    c = csub.add_parser("list", parents=[common], help="collectors and where they come from")
    c.set_defaults(func=cmd_custom_list)
    c = csub.add_parser("show", parents=[common], help="values read on a device")
    c.add_argument("address")
    c.set_defaults(func=cmd_custom_show)
    c = csub.add_parser("test", parents=[common], help="run one collector on one device now")
    c.add_argument("name")
    c.add_argument("address")
    c.set_defaults(func=cmd_custom_test)
    c = csub.add_parser("export", parents=[common],
                        help="print the collectors created in the TUI as YAML")
    c.set_defaults(func=cmd_custom_export)
    c = csub.add_parser("import", parents=[common], help="store collectors from a YAML file")
    c.add_argument("file")
    c.set_defaults(func=cmd_custom_import)
    c = csub.add_parser("delete", parents=[common], help="delete a collector created in the TUI")
    c.add_argument("name")
    c.set_defaults(func=cmd_custom_delete)

    from snowth_my_net.reports.commands import add_parser as add_report_parser

    add_report_parser(sub, common)

    p = sub.add_parser("hooks", parents=[common],
                       help="external programs run after collect, export, push, report")
    hsub = p.add_subparsers(title="hooks commands", metavar="ACTION", required=True)
    h = hsub.add_parser("list", parents=[common], help="configured hooks")
    h.set_defaults(func=cmd_hooks_list)
    h = hsub.add_parser("test", parents=[common],
                        help="run the hooks of an event now, with a test summary")
    h.add_argument("event", choices=["after_collect", "after_export", "after_push",
                                     "after_report"])
    h.add_argument("name", nargs="?", help="only this hook")
    h.add_argument("--status", choices=["ok", "partial", "failed"], default="ok",
                   help="status passed to the hooks (default ok)")
    h.add_argument("--dry-run", action="store_true", help="print the commands only")
    h.set_defaults(func=cmd_hooks_test)

    p = sub.add_parser("update", parents=[common],
                       help="check, prepare or take back a signed release (update.sh and the "
                            "portable edition run it)")
    p.add_argument("--dir", default=".", help="the deployment folder (default: here)")
    p.add_argument("--edition", choices=["server", "portable"], default="server")
    p.add_argument("--from", dest="source", metavar="FOLDER",
                   help="the files of a release copied there, instead of the network")
    action = p.add_mutually_exclusive_group()
    for name, text in (("check", "say which version there is (the default)"),
                       ("prepare", "fetch it, check its signature, unpack it aside"),
                       ("swap", "put the prepared version in place, keep the previous one"),
                       ("rollback", "put the previous version back"),
                       ("repair", "undo an exchange of versions that was cut short"),
                       ("state", "bring the database to the format of this version")):
        action.add_argument(f"--{name}", dest="do", action="store_const", const=name, help=text)
    p.set_defaults(func=cmd_update)

    p = sub.add_parser("setup", parents=[common],
                       help="the installation form: writes config, secrets, .env and the admin "
                            "account (served once, on the loopback)")
    p.add_argument("--dir", default=".", help="the deployment folder (default: here)")
    p.add_argument("--mode", choices=["server", "portable"], default="server")
    p.add_argument("--listen", default="127.0.0.1",
                   help="address the form listens on (0.0.0.0 only inside a container whose "
                        "port is published on 127.0.0.1)")
    p.add_argument("--port", type=int, default=0, help="port of the form (default: any free)")
    p.add_argument("--public-port", type=int, help="the port the browser uses, when published")
    p.add_argument("--hostnames", default="",
                   help="comma-separated names and addresses proposed for the certificate")
    p.add_argument("--timezone", default="", help="proposed time zone")
    p.add_argument("--uid", type=int, help="user the containers run as (default: this one)")
    p.add_argument("--gid", type=int, help="group the containers run as (default: this one)")
    p.add_argument("--language", choices=["fr", "en"], default="fr")
    p.add_argument("--open", action="store_true", help="open the form in the browser")
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("web", parents=[common],
                       help="serve the web interface (web: in the configuration); "
                            "'web passwd' sets a password")
    p.add_argument("--bind", help="address to listen on (default web.bind: 127.0.0.1)")
    p.add_argument("--port", type=int, help="port to listen on (default web.port: 8080)")
    p.add_argument("--trusted-proxy", action="append", metavar="CIDR", dest="trusted_proxy",
                   help="a reverse proxy allowed to state the reader's address in "
                        "X-Forwarded-For (repeatable; default web.trusted_proxies)")
    p.add_argument("action", nargs="?", choices=["passwd"],
                   help="passwd: set the password of an account, in place")
    p.add_argument("user", nargs="?", help="the account of 'passwd' (default: the only one)")
    p.add_argument("--hash-password", action="store_true",
                   help="print the hash of a password, for web.auth.users[].password_file")
    p.set_defaults(func=cmd_web)

    p = sub.add_parser("dns", parents=[common],
                       help="check a reverse lookup, or forget the cached PTR answers")
    p.add_argument("action", choices=["flush", "check", "probe"])
    p.add_argument("addresses", nargs="*", metavar="IP",
                   help="addresses for 'check' (reverse DNS) or 'probe' (and NetBIOS, mDNS)")
    p.add_argument("--misses-only", action="store_true",
                   help="flush: keep the names already found, ask again only for the rest")
    p.set_defaults(func=cmd_dns)

    p = sub.add_parser("services", parents=[common],
                       help="the services the hosts run: scan (services.enabled), show, "
                            "label, depend")
    p.add_argument("action", choices=["scan", "show", "label", "depend", "undepend"])
    p.add_argument("items", nargs="*",
                   help="show: addresses; label: ADDRESS:PORT[/udp] APPLICATION ('' removes); "
                        "depend: ADDRESS:PORT… (in order); undepend: the dependency number")
    p.add_argument("--category", help="show: only this category (web, database, printer…)")
    p.add_argument("--kind", choices=["path", "hub"], default="path",
                   help="depend: path (each calls the next) or hub (the first serves the "
                        "others)")
    p.add_argument("--name", default="", help="depend: what the dependency is called")
    p.add_argument("--force", action="store_true",
                   help="scan: even when services.enabled is false (one run, by hand)")
    p.add_argument("--scheduled", action="store_true",
                   help="scan: only if its time has come (services.every, services.at, or the "
                        "Services page); otherwise exit at once — what the scheduler runs")
    p.set_defaults(func=cmd_services)

    p = sub.add_parser("portable", parents=[common],
                       help="the portable edition: a start page on this machine, one encrypted "
                            "file per mission, no Docker (snowth-portable runs it for you)")
    p.add_argument("--dir", default=".", help="where missions/ and exports/ are (default: here)")
    p.add_argument("--port", type=int, default=0, help="port of the start page (default: any free)")
    p.add_argument("--language", choices=["fr", "en"], default="fr")
    p.add_argument("--no-browser", action="store_true", help="only print the link")
    p.set_defaults(func=cmd_portable)

    p = sub.add_parser("docker-proxy", parents=[common],
                       help="serve the two Docker reads snowth needs (containers, info), "
                            "trimmed, and refuse everything else (for docker-inventory)")
    p.add_argument("--listen", default="127.0.0.1")
    p.add_argument("--port", type=int, default=2375)
    p.add_argument("--socket", default="/var/run/docker.sock")
    p.set_defaults(func=cmd_docker_proxy)

    p = sub.add_parser("integrations", parents=[common],
                       help="Docker, Podman, Proxmox VE: list them, or read them now (each "
                            "collect also reads the ones that are on)")
    p.add_argument("action", choices=["list", "read"])
    p.add_argument("name", nargs="?", help="read: only this one")
    p.set_defaults(func=cmd_integrations)

    p = sub.add_parser("names", parents=[common],
                       help="ask every node its own name (NetBIOS, LLMNR, mDNS: names.probe)")
    p.add_argument("action", choices=["ask"])
    p.add_argument("--force", action="store_true",
                   help="ask again even where an answer is still cached")
    p.add_argument("--scheduled", action="store_true",
                   help="exit at once if the Features page switched the names off")
    p.set_defaults(func=cmd_names)

    p = sub.add_parser("scan", parents=[common],
                       help="scan addresses with nmap (no privilege) and keep what is open")
    p.add_argument("targets", nargs="+", metavar="TARGET",
                   help="an IP address or a network, at most 1024 hosts; only what "
                        "discovery.allowed permits is scanned")
    p.add_argument("--profile", choices=["quick", "common", "all"], default="common",
                   help="quick: 100 ports; common: 1000 ports and versions; all: 65535 ports")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("audit", parents=[common],
                       help="list the devices that answer to a well-known SNMP community "
                            "(general.weak_communities, \"public\" by default)")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("node", parents=[common],
                       help="name a MAC address by hand (kept across collects), or list names")
    p.add_argument("action", nargs="?", choices=["name", "describe", "reset"],
                   help="name or describe a MAC, or reset: forget every MAC and ARP "
                        "observation (omit everything to list what was given)")
    p.add_argument("mac", nargs="?", metavar="MAC")
    p.add_argument("name", nargs="*", metavar="TEXT", help="empty: forget that field")
    p.add_argument("--yes", action="store_true", help="confirm 'node reset'")
    p.set_defaults(func=cmd_node)

    p = sub.add_parser("tui", parents=[common], help="open the terminal management interface")
    p.set_defaults(func=cmd_tui)

    p = sub.add_parser("explain", parents=[common],
                       help="why a MAC (or the MACs of an IP) is where it is")
    p.add_argument("query", metavar="MAC|IP")
    p.set_defaults(func=cmd_explain)

    p = sub.add_parser("oui-update", parents=[common],
                       help="refresh the MAC vendor database from the IEEE")
    p.add_argument("--from-file", metavar="DIR",
                   help="use oui.csv, mam.csv and oui36.csv downloaded beforehand")
    p.set_defaults(func=cmd_oui_update)

    p = sub.add_parser("version", parents=[common], help="print the version")
    p.set_defaults(func=cmd_version)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        if sys.stdin.isatty() and sys.stdout.isatty():
            args.func = cmd_tui
        else:
            parser.print_help(sys.stderr)
            return EXIT_CONFIG
    setup_logging(args.log_level or "info", args.log_file, args.quiet)
    try:
        return args.func(args)
    except ConfigError as exc:
        for error in exc.errors:
            log.error("configuration: %s", error)
        return EXIT_CONFIG
    except LockBusy as exc:
        log.error("%s", exc)
        return EXIT_LOCKED
    except StateError as exc:
        log.error("state: %s", exc)
        return EXIT_PARTIAL
    except (ManualError, AddressError, ProbeInputError) as exc:
        log.error("%s", exc)
        return EXIT_CONFIG
    except KeyboardInterrupt:
        log.warning("interrupted; results already committed are kept")
        return EXIT_INTERRUPTED


def entry() -> None:
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
