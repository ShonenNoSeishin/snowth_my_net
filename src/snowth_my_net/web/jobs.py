"""Running a collect (or a discovery, an export, a push) from the interface.

The interface does not do the work itself: it starts the same command anyone would type, as a
separate process, and watches it. Nothing is duplicated — the state lock, the hooks, the exit
codes and the report are the command's own — a crash cannot take the server down with it, and
the scheduler running at the same time simply waits for the lock like any other writer.

One job at a time: a second request is refused rather than queued, because two collects at once
would only fight over that lock.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

from snowth_my_net import proctree
from snowth_my_net.i18n import Translator
from snowth_my_net.logs import get_logger

log = get_logger("web")

ACTIONS = ("collect", "discover", "export", "push", "names")
JOBS = (*ACTIONS, "scan", "audit", "services", "integrations")   # asked on a page
GRACE = 30                                       # seconds added to the run timeout, to kill it


@dataclass
class Job:
    """What is running, or what ran last."""

    what: str
    by: str                                      # who asked, "" when there is no account
    started_at: float
    extra: tuple[str, ...] = ()                  # e.g. ("--device", "10.0.0.1"): one address
    finished_at: float | None = None
    exit_code: int | None = None
    summary: str = ""                            # in English, for the log
    said: tuple[str, dict] | None = None         # the same, as a key and its values, for a page
    outcome: str = ""                            # "failed" when the report says nothing worked

    @property
    def running(self) -> bool:
        return self.finished_at is None

    @property
    def status(self) -> str:
        """ok, partial or failed. The exit code says partial for "not everything answered",
        which is also "nothing answered": the report tells the two apart, as the Runs table
        does."""
        if self.running:
            return "running"
        if self.outcome:
            return self.outcome
        return {0: "ok", 1: "partial"}.get(self.exit_code or 0, "failed")

    def text(self, t) -> str:
        """What the command reported, in the reader's language."""
        if self.said is None:
            return self.summary
        key, values = self.said
        return t(key, **values)

    def seconds(self, now: float) -> int:
        return int((self.finished_at or now) - self.started_at)


@dataclass
class Runner:
    """Starts one job at a time and remembers the last one for the next page."""

    config_file: str
    timeout: float
    current: Job | None = None
    last: Job | None = None
    process: subprocess.Popen | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def start(self, what: str, by: str = "", clock=time.time,
              extra: tuple[str, ...] = ()) -> Job | None:
        """The job that was started, or ``None`` when one is already running."""
        if what not in JOBS:
            return None
        with self._lock:
            if self.current is not None:
                return None
            job = Job(what, by, clock(), tuple(extra))
            self.current = job
        log.info("%s%s started from the web interface by %s", what,
                 " " + " ".join(job.extra) if job.extra else "", by or "an anonymous reader")
        try:
            threading.Thread(target=self._run, args=(job, clock), daemon=True).start()
        except RuntimeError:                     # no thread to be had: nothing is running
            with self._lock:
                self.current = None
            log.exception("%s could not be started", what)
            return None
        return job

    def argv(self, what: str, extra: tuple[str, ...] = ()) -> list[str]:
        """The command line a reader would have typed, run without a shell."""
        # the commands that have an action word
        words = {"names": ["names", "ask"], "services": ["services", "scan"],
                 "integrations": ["integrations", "read"]}.get(what, [what])
        return [sys.executable, "-m", "snowth_my_net", "--config", self.config_file,
                "--json", *words, *extra]

    def _run(self, job: Job, clock) -> None:
        argv = self.argv(job.what, job.extra)
        try:
            done = self._command(argv)
            job.exit_code = done.returncode           # known before anything reads its output
            job.said, job.outcome = phrase(job.what, done), outcome(job.what, done)
            job.summary = (Translator("en")(job.said[0], **job.said[1]) if job.said
                           else summarize(job.what, done))
        except subprocess.TimeoutExpired:
            job.exit_code = 124
            job.said = ("job.stopped", {"seconds": int(self.timeout + GRACE)})
            job.summary = f"stopped after {int(self.timeout + GRACE)} s"
        except OSError as exc:                   # the command could not even be started
            job.exit_code, job.summary = 127, str(exc)
        finally:
            job.finished_at = clock()
            with self._lock:
                self.current, self.last = None, job
            log.info("%s from the web interface: %s (%s)", job.what, job.status, job.summary)


    def _command(self, argv: list[str]) -> subprocess.CompletedProcess:
        """Run it in a group of its own, so that ``stop`` ends it with what it started."""
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL,             # noqa: S603
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   encoding="utf-8", errors="replace", start_new_session=True)
        self.process = process
        try:
            stdout, stderr = process.communicate(timeout=self.timeout + GRACE)
        except subprocess.TimeoutExpired:
            proctree.stop(process)
            process.communicate()
            raise
        finally:
            self.process = None
        return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)

    def stop(self) -> None:
        """End the job that is running, if any, and wait until it is recorded as ended."""
        process = self.process
        if process is not None:
            proctree.stop(process)
        deadline = time.monotonic() + 10
        while self.current is not None and time.monotonic() < deadline:
            time.sleep(0.05)


def _report(done: subprocess.CompletedProcess) -> dict | None:
    try:
        payload = json.loads(done.stdout)
    except (TypeError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def outcome(what: str, done: subprocess.CompletedProcess) -> str:
    """``failed`` when a collect polled devices and none answered; else ``""`` (the exit code
    decides)."""
    payload = _report(done)
    if what not in ("collect", "discover") or payload is None:
        return ""
    stats = payload.get("stats") or {}
    devices, reachable = stats.get("devices"), stats.get("reachable")
    if isinstance(devices, int) and devices > 0 and reachable == 0:
        return "failed"
    return ""


def phrase(what: str, done: subprocess.CompletedProcess) -> tuple[str, dict] | None:
    """What the command reports, as a translation key and its values; ``None`` when its
    output is not a report (then the summary's last line is shown as it is)."""
    payload = _report(done)
    if payload is None:
        return None
    try:
        if what in ("collect", "discover"):
            stats = payload.get("stats") or {}
            if stats.get("devices") and stats.get("reachable") == 0:
                return "job.collect_none", {"devices": stats["devices"]}
            return "job.collect", {"reachable": stats.get("reachable", "?"),
                                   "devices": stats.get("devices", "?"),
                                   "errors": max(len(payload.get("errors") or []),
                                                 int(stats.get("failing") or 0))}
        if what == "names":
            return "job.names", {"answered": payload.get("answered", "?"),
                                 "nodes": payload.get("nodes", "?")}
        if what == "scan":
            hosts = payload.get("hosts") or []
            if len(hosts) == 1:
                return "job.scan_one", {"ports": payload.get("open_ports", "?"),
                                        "address": hosts[0]["address"]}
            return "job.scan_many", {"ports": payload.get("open_ports", "?"),
                                     "count": len(hosts)}
        if what == "audit":
            return "job.audit", {"exposed": len(payload.get("exposed") or []),
                                 "checked": payload.get("checked", "?")}
        if what == "export":
            return "job.export", {"count": len(payload.get("written") or [])}
        if what == "integrations":
            results = payload.get("results") or []
            return "job.integrations", {"read": len(results),
                                        "failed": sum(1 for r in results if r.get("error")),
                                        "workloads": sum(r.get("workloads", 0) for r in results)}
        if what == "services":
            return "job.services", {"scanned": payload.get("scanned", "?"),
                                    "named": payload.get("services", "?"),
                                    "unclaimed": payload.get("unclaimed", "?"),
                                    "remaining": payload.get("remaining", 0)}
        if what == "push":
            results = payload.get("results") or []
            return "job.push", {"ok": sum(1 for r in results if r.get("ok")),
                                "count": len(results)}
    except (AttributeError, KeyError, IndexError, TypeError):
        return "job.odd", {}
    return None


def summarize(what: str, done: subprocess.CompletedProcess) -> str:
    """One line for a reader: what the command reports, never a dump of its output."""
    try:
        return _summary(what, done)
    except (AttributeError, KeyError, IndexError, TypeError):
        return "the command's report has an unexpected shape"


def _summary(what: str, done: subprocess.CompletedProcess) -> str:
    try:
        payload = json.loads(done.stdout)
    except ValueError:
        return (done.stderr or done.stdout or "").strip().splitlines()[-1][:200] if (
            done.stderr or done.stdout).strip() else ""
    if what in ("collect", "discover"):
        stats = payload.get("stats") or {}
        return (f"{stats.get('reachable', '?')}/{stats.get('devices', '?')} devices, "
                f"{len(payload.get('errors') or [])} error(s)")
    if what == "names":
        return (f"{payload.get('answered', '?')}/{payload.get('nodes', '?')} node(s) named by "
                "the host")
    if what == "scan":
        hosts = payload.get("hosts") or []
        return (f"{payload.get('open_ports', '?')} open port(s) on "
                f"{hosts[0]['address'] if len(hosts) == 1 else str(len(hosts)) + ' addresses'}")
    if what == "audit":
        return (f"{len(payload.get('exposed') or [])}/{payload.get('checked', '?')} "
                "device(s) answer to a well-known community")
    if what == "export":
        written = payload.get("written") or []
        return f"{len(written)} file(s) written"
    if what == "push":
        results = payload.get("results") or []
        ok = sum(1 for result in results if result.get("ok"))
        return f"{ok}/{len(results)} file(s) accepted"
    return ""
