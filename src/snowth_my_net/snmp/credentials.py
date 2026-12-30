"""Credential selection and probing.

Order of attempts for an address: the credential forced by ``devices[].credential`` (and only
that one), else the credential remembered in the state for this address, then every credential
whose ``scope`` contains the address, in configuration order. An address that only a
neighbour announced (``scoped_only``) is tried with the credentials that name a scope, never
with the unscoped ones: a device cannot make us send a secret where nobody chose to. A
credential pinned to this one address (``forced`` with ``for_host``: by hand, or a ``devices``
entry for a single host) is a choice made by a person, so it lifts that rule for an unscoped
credential. A pin on a whole network does not: a neighbour can announce any address in it.
A scoped credential still never leaves its networks.
A wrong SNMPv3 user or key is reported immediately by the agent; a wrong v2c community is
silence, i.e. a timeout — hence the short ``probe_timeout`` and the value of narrow scopes.
"""

from __future__ import annotations

import dataclasses
import ipaddress
from dataclasses import dataclass, field

from snowth_my_net.config.loader import ResolvedCredential
from snowth_my_net.logs import get_logger
from snowth_my_net.snmp.client import EnginePool, SnmpClient, SnmpError, SnmpParams, Value
from snowth_my_net.snmp.target import Target
from snowth_my_net.snmp.values import Oid, oid_str

log = get_logger("snmp")


def candidates_for(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    credentials: list[ResolvedCredential],
    remembered: str | None = None,
    forced: str | None = None,
    scoped_only: bool = False,
    for_host: bool = False,
) -> list[ResolvedCredential]:
    if ip.version == 6 and ip.ipv4_mapped is not None:      # the same host, the same scope rules
        ip = ip.ipv4_mapped
    def inside(networks: list) -> bool:
        return any(n and ip.version == n.version and ip in n for n in networks)

    def covers(c: ResolvedCredential) -> bool:
        if c.limits is not None and not inside(c.limits):
            return False
        if not c.cfg.scope:
            return not scoped_only or bool(forced and for_host)
        return inside(c.cfg.scope)

    in_scope = [c for c in credentials if covers(c)]
    if forced:
        # Pinned by hand, but still only where its scope says it may be sent: a credential that
        # the configuration confines to some networks never leaves them, whoever pinned it.
        return [c for c in in_scope if c.name == forced]
    ordered = [c for c in in_scope if c.name == remembered]
    ordered += [c for c in in_scope if c.name != remembered]
    return ordered


NO_CREDENTIAL = "no credential in scope for this address"
NEIGHBOR_ONLY_SCOPED = (
    "address learned from a neighbour: only credentials with a scope are tried; add its network "
    "to a credential's scope, declare the device, or pin a credential to it by hand")


def no_candidate_message(credentials: list[ResolvedCredential], scoped_only: bool) -> str:
    """Why nothing was tried: say so when the unscoped credentials were held back on purpose."""
    if scoped_only and any(not c.cfg.scope for c in credentials):
        return NEIGHBOR_ONLY_SCOPED
    return NO_CREDENTIAL


@dataclass
class ProbeResult:
    credential: ResolvedCredential | None = None
    values: dict[Oid, Value] = field(default_factory=dict)
    attempts: list[tuple[str, str]] = field(default_factory=list)  # (credential, outcome)
    optional_failed: list[tuple[str, str]] = field(default_factory=list)   # (oid, outcome)

    @property
    def ok(self) -> bool:
        return self.credential is not None

    def summary(self) -> str:
        if not self.attempts:
            return "no credential in scope for this address"
        return "; ".join(f"{name}: {outcome}" for name, outcome in self.attempts)


async def probe(
    pool: EnginePool,
    target: Target,
    candidates: list[ResolvedCredential],
    params: SnmpParams,
    probe_timeout: float,
    oids: tuple[Oid, ...],
    optional: tuple[Oid, ...] = (),
) -> ProbeResult:
    """Try each candidate with one GET of ``oids``; stop at the first one that answers.

    ``optional`` are asked afterwards, with the credential that answered: they never decide
    whether the device answers. A group that is not answered is retried one OID at a time, and
    each one that still is not is left out of ``values`` and named in ``optional_failed``.
    """
    result = ProbeResult()
    probe_params = dataclasses.replace(params, timeout=probe_timeout, retries=0)
    for cred in candidates:
        client = SnmpClient(pool.get(cred.name), cred, target, probe_params)
        try:
            values = await client.get(list(oids))
        except SnmpError as exc:
            result.attempts.append((cred.name, exc.kind if exc.kind == "timeout" else str(exc)))
            continue
        result.attempts.append((cred.name, "ok"))
        result.credential = cred
        result.values = values
        if optional:
            await _ask_optional(client, target, optional, result)
        return result
    return result


async def _ask_optional(client: SnmpClient, target: Target, optional: tuple[Oid, ...],
                        result: ProbeResult) -> None:
    try:
        result.values.update(await client.get(list(optional)))
        return
    except SnmpError:
        pass                                    # which of them does the agent not answer?
    for oid in optional:
        try:
            result.values.update(await client.get([oid]))
        except SnmpError as exc:
            outcome = exc.kind if exc.kind == "timeout" else str(exc)
            result.optional_failed.append((oid_str(oid), outcome))
            log.warning("%s: optional OID %s not answered (%s); the device is identified "
                        "without it", target, oid_str(oid), outcome)
