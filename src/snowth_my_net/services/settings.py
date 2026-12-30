"""When the service scan runs and how hard it knocks: the configuration, then the interface.

The configuration file is read-only for the interface (Docker mounts it so). What an admin
changes on the Services page is written next to the state, in ``services_settings.json``, and
wins over the file until "back to the configuration" removes it. The scheduler asks every half
hour whether a scan is due, so that a change made in the browser applies without a restart.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from snowth_my_net.config.loader import LoadedConfig
from snowth_my_net.export.atomic import fresh_temp, replace

SETTINGS_NAME = "services_settings.json"
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
EVERY = ("off", "daily", "weekly")
TIME = re.compile(r"([01][0-9]|2[0-3]):(00|30)")       # the scheduler looks every half hour


@dataclass(frozen=True)
class Intensity:
    """A preset of how the scan knocks; ``ports`` is per address."""

    name: str
    targets: str              # known | ranges
    profile: str              # quick | common | all
    rate: int                 # probes a second, the whole scan
    http_probe: bool
    ports: int


INTENSITIES = {
    "discreet": Intensity("discreet", "known", "quick", 50, False, 180),
    "normal": Intensity("normal", "known", "common", 500, True, 1050),
    "thorough": Intensity("thorough", "ranges", "common", 1000, True, 1050),
}
# The usual ports, and those the definitions name (sweep.ports_of): about this many.
PORTS = {"quick": 180, "common": 1050, "all": 65535}


@dataclass(frozen=True)
class Settings:
    every: str                # off | daily | weekly
    at: str                   # HH:MM, a half hour
    weekday: str              # for weekly
    intensity: str            # discreet | normal | thorough | custom (the configuration's own)
    targets: str
    profile: str
    rate: int
    http_probe: bool
    source: str               # "configuration" or "interface"

    @property
    def enabled(self) -> bool:
        return self.every != "off"


def path_of(loaded: LoadedConfig) -> Path:
    return loaded.paths.state_dir / SETTINGS_NAME


def _from_config(loaded: LoadedConfig) -> Settings:
    cfg = loaded.cfg.services
    intensity = next((i.name for i in INTENSITIES.values()
                      if (i.targets, i.profile, i.rate, i.http_probe)
                      == (cfg.targets, cfg.profile, cfg.rate, cfg.http_probe)), "custom")
    return Settings(cfg.every if cfg.enabled else "off", cfg.at, cfg.weekday, intensity,
                    cfg.targets, cfg.profile, cfg.rate, cfg.http_probe, "configuration")


def effective(loaded: LoadedConfig) -> Settings:
    """What applies now: the interface's choice when there is one, else the configuration."""
    base = _from_config(loaded)
    if not loaded.cfg.web.actions:
        return base          # web.actions off: the interface changes nothing, the file decides
    saved = _saved(loaded)
    if not saved:
        return base
    every = saved.get("every") if saved.get("every") in EVERY else base.every
    at = saved.get("at") if isinstance(saved.get("at"), str) and TIME.fullmatch(
        saved["at"]) else base.at
    weekday = saved.get("weekday") if saved.get("weekday") in WEEKDAYS else base.weekday
    preset = INTENSITIES.get(saved.get("intensity", ""))
    if preset is None:
        return dataclasses.replace(base, every=every, at=at, weekday=weekday,
                                   source="interface")
    return Settings(every, at, weekday, preset.name, preset.targets, preset.profile,
                    preset.rate, preset.http_probe, "interface")


def save(loaded: LoadedConfig, every: str, at: str, weekday: str, intensity: str) -> Settings:
    """Write the interface's choice; a value outside the lists is refused (ValueError)."""
    if every not in EVERY or not TIME.fullmatch(at) or weekday not in WEEKDAYS or (
            intensity not in INTENSITIES):
        raise ValueError("a setting outside its list")
    return _write(loaded, {"every": every, "at": at, "weekday": weekday, "intensity": intensity})


def switch(loaded: LoadedConfig, on: bool) -> Settings:
    """On or off and nothing else: when and how come back as they were."""
    now = effective(loaded)
    if on == now.enabled:
        return now
    kept = {"at": now.at, "weekday": now.weekday, "intensity": now.intensity}
    if not on:
        return _write(loaded, kept | {"every": "off", "was": now.every, "of": now.source})
    saved = _saved(loaded)
    if saved.get("of") == "configuration" and loaded.cfg.services.enabled:
        return forget(loaded)
    was = saved.get("was")
    return _write(loaded, kept | {"every": was if was in ("daily", "weekly") else "daily"})


def _saved(loaded: LoadedConfig) -> dict:
    try:
        saved = json.loads(path_of(loaded).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _write(loaded: LoadedConfig, data: dict) -> Settings:
    path = path_of(loaded)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = fresh_temp(path, 0o640)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(data, out)
        replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return effective(loaded)


def forget(loaded: LoadedConfig) -> Settings:
    """Back to the configuration file."""
    with contextlib.suppress(FileNotFoundError):
        path_of(loaded).unlink()
    return effective(loaded)


def apply(loaded: LoadedConfig, settings: Settings) -> LoadedConfig:
    """A copy of the configuration whose ``services`` says what the settings say."""
    services = dataclasses.replace(loaded.cfg.services, enabled=settings.enabled,
                                   targets=settings.targets, profile=settings.profile,
                                   rate=settings.rate, http_probe=settings.http_probe)
    cfg = dataclasses.replace(loaded.cfg, services=services)
    return dataclasses.replace(loaded, cfg=cfg)


def last_due(settings: Settings, now: datetime) -> datetime | None:
    """The most recent moment a scan should have started, at or before ``now`` (local)."""
    if not settings.enabled:
        return None
    hour, minute = (int(part) for part in settings.at.split(":"))
    moment = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if moment > now:
        moment -= timedelta(days=1)
    if settings.every == "weekly":
        target = WEEKDAYS.index(settings.weekday)
        while moment.weekday() != target:
            moment -= timedelta(days=1)
    return moment


def is_due(settings: Settings, now: datetime, last_started: datetime | None,
           window: timedelta = timedelta(hours=2)) -> bool:
    """True when the moment came within ``window`` and no scan started since it. A machine off
    at 02:00 does not scan at noon: a late scan in work hours is the noise this avoids."""
    moment = last_due(settings, now)
    if moment is None or now - moment > window:
        return False
    return last_started is None or last_started < moment


def next_run(settings: Settings, now: datetime) -> datetime | None:
    moment = last_due(settings, now)
    if moment is None:
        return None
    step = timedelta(days=7 if settings.every == "weekly" else 1)
    while moment <= now:
        moment += step
    return moment


@dataclass(frozen=True)
class Estimate:
    addresses: int
    connections: int
    minutes: int


def estimate(settings: Settings, known: int, ranges: int) -> Estimate:
    """How many connections a run opens and how long it takes, roughly: what the reader weighs
    before turning it on. ``known`` and ``ranges`` are the address counts of each choice."""
    addresses = known if settings.targets == "known" else ranges
    connections = addresses * PORTS.get(settings.profile, 1000)
    seconds = connections / max(settings.rate, 1)
    if settings.profile != "quick":
        seconds *= 1.3                      # the version probes of the ports that answer
    return Estimate(addresses, connections, max(1, round(seconds / 60)) if addresses else 0)
