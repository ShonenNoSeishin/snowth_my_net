"""``check``: the first diagnostic to run. Read-only towards the devices and the state.

For every device: reachable? which credential? which standard MIBs answer, with how many
rows? what identity and type would be recorded, and why? Plus configuration-level warnings
(v2c credentials, secret permissions, factory sysNames…).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from snowth_my_net import drivers
from snowth_my_net.collect import custom, functions, identify
from snowth_my_net.collect.discovery import PlannedTarget
from snowth_my_net.collect.engine import run_function, snmp_params
from snowth_my_net.collect.model import DeviceResult, Identification
from snowth_my_net.collect.tables.system import (
    IDENTITY_ESSENTIAL,
    IDENTITY_OPTIONAL,
    parse_system,
)
from snowth_my_net.config.effective import settings_for
from snowth_my_net.config.loader import LoadedConfig, ResolvedCredential
from snowth_my_net.config.schema import LOOPBACK
from snowth_my_net.drivers.base import fill_identity
from snowth_my_net.snmp import oids
from snowth_my_net.snmp.client import EnginePool, SnmpClient, SnmpError
from snowth_my_net.snmp.credentials import candidates_for, no_candidate_message, probe
from snowth_my_net.snmp.values import Oid


def baseline_sources(cfg, host: str) -> dict[str, str]:
    """Where each non-default value comes from, ignoring manual settings."""
    return settings_for(cfg, host).sources


# (label, column walked to count rows, feature it serves)
CHECK_MIBS: tuple[tuple[str, Oid, str], ...] = (
    ("entity", oids.ENT_PHYSICAL_CLASS, "entity"),
    ("ifTable", oids.IF_DESCR, "interfaces"),
    ("ifXTable", oids.IF_NAME, "interfaces"),
    ("ipAddrTable", oids.IP_AD_ENT_IF_INDEX, "ipaddr"),
    ("ipAddressTable", oids.IP_ADDRESS_IF_INDEX, "ipaddr"),
    ("dot1qTpFdb", oids.DOT1Q_TP_FDB_PORT, "fdb"),
    ("dot1dTpFdb", oids.DOT1D_TP_FDB_PORT, "fdb"),
    ("vtpVlanState", oids.VTP_VLAN_STATE, "fdb"),
    ("ipNetToPhysical", oids.IP_NET_TO_PHYSICAL_PHYS_ADDRESS, "arp"),
    ("ipNetToMedia", oids.IP_NET_TO_MEDIA_PHYS_ADDRESS, "arp"),
    ("lldpRem", oids.LLDP_REM_ENTRY + (9,), "lldp"),
    ("cdpCache", oids.CDP_CACHE_ENTRY + (6,), "cdp"),
    ("printerMib", oids.PRT_GENERAL_ENTRY, ""),
    ("upsMib", oids.UPS_IDENT, ""),
)


@dataclass
class DeviceCheck:
    address: str
    reachable: bool = False
    credential: str | None = None
    attempts: list[tuple[str, str]] = field(default_factory=list)
    rtt_ms: int | None = None
    sys_name: str = ""
    sys_descr: str = ""
    object_id: str = ""
    ident: Identification | None = None
    mibs: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    tolerated: bool = False

    @property
    def failed(self) -> bool:
        return (not self.reachable or any(w.startswith("forced ") for w in self.warnings))


async def check_devices(loaded: LoadedConfig, credentials: list[ResolvedCredential],
                        targets: list[PlannedTarget], quick: bool,
                        manual: dict | None = None,
                        collectors: list | None = None) -> list[DeviceCheck]:
    cfg = loaded.cfg
    collectors = collectors if collectors is not None else loaded.collectors
    pool = EnginePool()
    gate = asyncio.Semaphore(cfg.general.snmp.concurrency)
    loop = asyncio.get_running_loop()

    async def one(p: PlannedTarget) -> DeviceCheck:
        settings = settings_for(cfg, p.target.host, manual)
        dc = DeviceCheck(str(p.target), tolerated=settings.tolerate_failure)
        async with gate:
            # The same rule as the collect: an address a neighbour announced never receives an
            # unscoped credential, a check is no exception.
            from_neighbor = p.origin == "neighbor"
            cands = candidates_for(p.target.ip, credentials, p.remembered_credential,
                                   settings.credential, scoped_only=from_neighbor,
                                   for_host=settings.credential_for_host)
            if not cands:
                dc.error = no_candidate_message(
                    credentials, from_neighbor and not (settings.credential
                                                        and settings.credential_for_host))
                return dc
            params = snmp_params(settings)
            start = loop.time()
            res = await probe(pool, p.target, cands, params, settings.snmp.probe_timeout,
                              IDENTITY_ESSENTIAL, IDENTITY_OPTIONAL)
            dc.attempts = res.attempts
            if not res.ok or res.credential is None:
                dc.error = f"no answer ({res.summary()})"
                return dc
            dc.rtt_ms = int((loop.time() - start) * 1000)
            dc.reachable, dc.credential = True, res.credential.name
            system = parse_system(res.values)
            dc.sys_name, dc.sys_descr, dc.object_id = system.name, system.descr, system.object_id
            client = SnmpClient(pool.get(res.credential.name), res.credential, p.target, params)
            r = DeviceResult(p.target, p.origin, p.depth, settings, system=system)
            deadline = loop.time() + settings.snmp.device_timeout
            await run_function(r, "entity", client, deadline, functions.entity)
            await run_function(r, "type_evidence", client, deadline, functions.type_evidence)
            dc.ident = identify.identify(system, r.chassis, r.evidence, settings.type,
                                         override_source=settings.source("type"))
            driver = drivers.select(settings.driver, system.object_id, loaded.drivers)
            if driver is not None:
                label = f"driver:{driver.name}"
                r.ident = dc.ident
                try:
                    async with asyncio.timeout(settings.snmp.table_timeout):
                        found = await driver.identify(client, r)
                    filled = fill_identity(dc.ident, found)
                    dc.mibs[label] = f"ok({', '.join(filled)})" if filled else (
                        "ok" if found or not driver.identity_requests() else "absent")
                except TimeoutError:
                    dc.mibs[label] = "timeout"
                except SnmpError as exc:
                    dc.mibs[label] = "timeout" if exc.kind == "timeout" else f"error: {exc}"
            for key, source in settings.sources.items():
                if source == "manual" and key in baseline_sources(cfg, p.target.host):
                    dc.warnings.append(f"manual setting '{key}' overrides config.yml")
            for label, base, _feature in CHECK_MIBS:
                try:
                    async with asyncio.timeout(settings.snmp.table_timeout):
                        if quick:
                            dc.mibs[label] = "ok" if await functions.has_rows(client, base) \
                                else "absent"
                        else:
                            n = await functions.count_rows(client, base)
                            dc.mibs[label] = f"ok({n})" if n else "absent"
                except TimeoutError:
                    dc.mibs[label] = "timeout"
                except SnmpError as exc:
                    dc.mibs[label] = "timeout" if exc.kind == "timeout" else f"error: {exc}"
            for feature in ("entity", "interfaces", "ipaddr", "fdb", "arp", "lldp", "cdp"):
                if settings.feature(feature) != "force":
                    continue
                answered = [lbl for lbl, _b, f in CHECK_MIBS
                            if f == feature and dc.mibs.get(lbl, "").startswith("ok")]
                if not answered:
                    dc.warnings.append(f"forced function '{feature}' has no data")
            facts = custom.DeviceFacts(p.target.host, dc.ident.vendor, dc.ident.device_type,
                                       system.object_id, system.name, dc.ident.model,
                                       dc.ident.os_name, dc.ident.os_version)
            for loaded_collector in collectors:
                collector = loaded_collector.cfg
                if not custom.applies(collector, facts):
                    continue
                result = custom.CustomResult()
                label = f"custom:{collector.name}"
                try:
                    async with asyncio.timeout(settings.snmp.table_timeout):
                        await custom.run_collector(client, collector, result, facts)
                    dc.mibs[label] = f"ok({len(result.rows)})" if result.rows else "absent"
                    if not result.rows and collector.mode == "force":
                        dc.warnings.append(f"forced collector '{collector.name}' has no data")
                except TimeoutError:
                    dc.mibs[label] = "timeout"
                except SnmpError as exc:
                    dc.mibs[label] = "timeout" if exc.kind == "timeout" else f"error: {exc}"
            reason = identify.factory_name_reason(system.name, dc.ident.model, system.descr)
            if reason:
                dc.warnings.append(f"{reason}; set a real hostname on the device")
        return dc

    try:
        results = list(await asyncio.gather(*(one(p) for p in targets)))
    finally:
        pool.close()
    names: dict[str, list[DeviceCheck]] = {}
    for dc in results:
        if dc.reachable and dc.sys_name:
            names.setdefault(dc.sys_name.casefold(), []).append(dc)
    for group in names.values():
        if len(group) > 1:
            for dc in group:
                others = ", ".join(o.address for o in group if o is not dc)
                dc.warnings.append(f"sysName {dc.sys_name!r} is also used by {others} "
                                   "(the outputs will add an IP suffix)")
    return results


WELL_KNOWN_COMMUNITIES = frozenset({"public", "private", "community", "snmp", "monitor"})


def secret_warnings(credentials: list[ResolvedCredential]) -> list[str]:
    """Weak secrets, and names that would be masked because they contain their own secret."""
    warnings = []
    for cred in credentials:
        if cred.community is not None:
            value = cred.community.reveal()
            if value.lower() in WELL_KNOWN_COMMUNITIES or len(value) < 8:
                warnings.append(f"credential '{cred.name}': the community is a well-known "
                                "default or shorter than 8 characters")
        for secret in (cred.community, cred.auth_key, cred.priv_key):
            if secret is not None and secret.reveal() in cred.name:
                warnings.append(f"credential '{cred.name}': its name contains its own secret; "
                                "the name will appear masked in logs and outputs")
    return warnings


def config_warnings(loaded: LoadedConfig) -> list[str]:
    cfg = loaded.cfg
    warnings = []
    for cred in cfg.credentials:
        if cred.version == "2c":
            warnings.append(f"credential '{cred.name}' uses SNMPv2c (community in clear text); "
                            "SNMPv3 authPriv is recommended")
        elif cred.security_level != "authPriv":
            warnings.append(f"credential '{cred.name}' is {cred.security_level}; "
                            "authPriv is recommended")
    for target in cfg.push.targets:
        if not target.tls_verify:
            warnings.append(f"push target '{target.name}': TLS verification is disabled")
        if target.url.startswith("http://"):
            warnings.append(f"push target '{target.name}': plain HTTP, the token travels "
                            "in clear text")
    if cfg.discovery.follow_neighbors and not cfg.discovery.allowed:
        warnings.append("discovery.allowed is empty: only the seeds will ever be polled")
    if cfg.discovery.follow_neighbors and any(n.prefixlen == 0 for n in cfg.discovery.allowed):
        warnings.append(
            "discovery.allowed is 'all': an address announced by a neighbour over LLDP or CDP "
            "is polled wherever it points, and receives the SNMP credentials tried against it "
            "(a v2c community travels in clear). Anyone who can announce an address on a polled "
            "port can choose where they are sent; list your networks, or keep discovery.exclude "
            "for what must never be reached")
    if cfg.names.probe and not cfg.names.networks:
        warnings.append("names.networks is empty: every node address is asked its name, "
                        "whichever network it is on; write 'all' to say so on purpose, or list "
                        "the networks the firewall allows")
    if cfg.schedule.names and not cfg.names.probe:
        warnings.append("schedule.names is set but names.probe is empty: nothing will be "
                        "scheduled; list netbios, llmnr or mdns")
    warnings += hook_warnings(loaded)
    web = cfg.web
    if not web.auth.users and web.bind not in LOOPBACK:
        warnings.append(f"web.bind is {web.bind} with no account in web.auth.users: anyone who "
                        "reaches that address sees the whole inventory")
    if web.nmap and not (web.auth.users and web.actions):
        warnings.append("web.nmap is on but the scan page needs an account in web.auth.users "
                        "and web.actions: it will not exist")
    warnings += web.auth.check()
    targets = {t.name for t in cfg.push.targets}
    collectors = {c.cfg.name for c in loaded.collectors}
    for report in loaded.reports:
        r = report.cfg
        for name in r.push:
            if name not in targets:
                warnings.append(f"report '{r.name}': unknown push target '{name}'")
        if r.dataset and r.dataset.startswith("custom:") and r.dataset[7:] not in collectors:
            warnings.append(f"report '{r.name}': dataset {r.dataset} needs the collector "
                            f"'{r.dataset[7:]}' (not in extension files; fine if it was "
                            "created in the TUI)")
    return warnings


def secret_env_names(loaded: LoadedConfig) -> set[str]:
    cfg = loaded.cfg
    names = {c.community_env for c in cfg.credentials} | {c.auth_key_env for c in cfg.credentials}
    names |= {c.priv_key_env for c in cfg.credentials}
    for target in cfg.push.targets:
        names.add(target.auth.bearer_token_env)
        if target.auth.basic is not None:
            names.add(target.auth.basic.password_env)
        names |= {ref.env for ref in target.headers.values()}
    return {n for n in names if n}


def hook_warnings(loaded: LoadedConfig) -> list[str]:
    import os
    import shutil

    from snowth_my_net.hooks import SAFE_PATH

    warnings = []
    secrets = secret_env_names(loaded)
    for event, hooks in loaded.cfg.hooks.events().items():
        for hook in hooks:
            who = f"hook {event}/{hook.name}"
            program = hook.command[0]
            if "{" in program:
                warnings.append(f"{who}: the program itself should not be a placeholder")
            elif os.path.isabs(program):
                if not os.access(program, os.X_OK):
                    warnings.append(f"{who}: {program} is not an executable file")
            elif shutil.which(program, path=SAFE_PATH) is None:
                warnings.append(f"{who}: {program} is not found in {SAFE_PATH} "
                                "(use an absolute path)")
            leaked = sorted(secrets & set(hook.pass_env))
            if leaked:
                warnings.append(f"{who}: pass_env hands a secret to the hook "
                                f"({', '.join(leaked)})")
    return warnings
