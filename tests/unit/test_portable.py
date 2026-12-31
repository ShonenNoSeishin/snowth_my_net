"""The portable edition: the encrypted file, the open mission, the start page, the end."""

from __future__ import annotations

import http.client
import json
import os
import re
import threading
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import pytest

from snowth_my_net import filelock
from snowth_my_net.i18n import Translator
from snowth_my_net.portable import mission as missions
from snowth_my_net.portable import vault as vaults
from snowth_my_net.portable.app import Launcher, LauncherServer
from snowth_my_net.portable.vault import Vault, VaultError, WrongPassword
from snowth_my_net.setup import plan as planning
from snowth_my_net.setup.wizard import COOKIE as SETUP_COOKIE
from tests.unit.test_setup import good_form

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "correct horse battery"
SECRET = "s3cr3t-c0mmunity"


@pytest.fixture(autouse=True)
def quick_key(monkeypatch):
    monkeypatch.setattr(vaults, "LOG_N", 15)            # the format allows it; a test is short


def make(root: Path, name: str = "Site 42") -> missions.Mission:
    form = good_form(cred0_community=SECRET, admin_password=PASSWORD, admin_password2=PASSWORD)
    plan, errors = planning.read_form({**form, "mode": ["portable"]}, Translator("en"))
    assert errors == {}
    return missions.Mission.create(root, name, PASSWORD, plan)


def private(path: Path) -> bool:
    """For its owner only; Windows has no such mode, the folder of the account does it there."""
    return os.name == "nt" or path.stat().st_mode & 0o077 == 0


def holds(folder: Path, text: str) -> list[Path]:
    return [p for p in folder.rglob("*") if p.is_file() and text.encode() in p.read_bytes()]


# --------------------------------------------------------------------------- the file


def test_the_vault_gives_back_what_it_was_given_and_shows_nothing(tmp_path):
    vault = Vault.create(tmp_path / "m.snowth", PASSWORD)
    files = {"config.yml": b"a: 1", "state/db": os.urandom(5000), "é.txt": SECRET.encode()}
    vault.save(files)
    first = vault.path.read_bytes()
    assert SECRET.encode() not in first and b"config.yml" not in first
    assert private(vault.path)
    vault.save(files)
    assert vault.path.read_bytes() != first                       # a new nonce every time
    again, found = Vault.open(vault.path, PASSWORD)
    assert found == files and again.path == vault.path


def test_a_wrong_password_or_any_changed_byte_is_refused(tmp_path):
    vault = Vault.create(tmp_path / "m.snowth", PASSWORD)
    vault.save({"a": b"b"})
    with pytest.raises(WrongPassword):
        Vault.open(vault.path, PASSWORD + "x")
    good = vault.path.read_bytes()
    for i in (0, len(vaults.MAGIC), len(vaults.MAGIC) + 5, vaults.HEADER + 2, len(good) - 1):
        vault.path.write_bytes(good[:i] + bytes([good[i] ^ 1]) + good[i + 1:])
        with pytest.raises(VaultError):
            Vault.open(vault.path, PASSWORD)
    vault.path.write_bytes(good[:20])
    with pytest.raises(VaultError):
        Vault.open(vault.path, PASSWORD)


def test_a_vault_asks_for_a_long_password_and_never_overwrites(tmp_path):
    with pytest.raises(VaultError, match="12 characters"):
        Vault.create(tmp_path / "m.snowth", "short")
    Vault.create(tmp_path / "m.snowth", PASSWORD).save({})
    with pytest.raises(VaultError, match="exists"):
        Vault.create(tmp_path / "m.snowth", PASSWORD)


@pytest.mark.parametrize("name", ["../x", "/x", "a/../../x", "C:\\x", "c:x", "a\nb", ""])
def test_a_name_never_leaves_the_folder(name):
    assert not vaults.safe_name(name)


@pytest.mark.parametrize("name, good", [
    ("Site 42", True), ("a", True), ("client-7.b", True), ("", False), (" a", False),
    ("a.", False), ("../a", False), ("a/b", False), ("CON", False), ("nul.txt", False),
    ("é", False), ("x" * 49, False)])
def test_a_mission_name_is_a_file_name_everywhere(name, good):
    assert missions.valid_name(name) is good


# --------------------------------------------------------------------------- an open mission


def test_the_snmp_secrets_are_never_written_in_clear(tmp_path):
    mission = make(tmp_path)
    try:
        mission.start()
        mission.save()
        assert holds(tmp_path, SECRET) == [] and holds(mission.workdir, SECRET) == []
        assert "community_env" in (mission.workdir / "config.yml").read_text()
        name = next(iter(mission.variables))
        assert os.environ[name] == SECRET                          # for the commands it starts
        assert private(mission.workdir)
    finally:
        mission.close()
    assert name not in os.environ and missions.PASSWORD_ENV not in os.environ


def test_closing_keeps_the_work_and_erases_the_folder(tmp_path):
    mission = make(tmp_path)
    mission.start()
    assert mission.server.server_address[0] == "127.0.0.1"
    (mission.workdir / "state" / "node_names.json").write_text('{"kept": true}')
    assert mission.changed()
    workdir = mission.workdir
    assert mission.close() and not workdir.exists()
    assert [p.name for p in (tmp_path / "missions").iterdir()] == ["Site 42.snowth"]
    again = missions.Mission.open(tmp_path, "Site 42", PASSWORD)
    try:
        kept = (again.workdir / "state" / "node_names.json").read_text()
        assert json.loads(kept) == {"kept": True}
        with pytest.raises(missions.MissionError, match="open already"):
            missions.Mission.open(tmp_path, "Site 42", PASSWORD)
    finally:
        again.close()


def test_what_a_crash_left_is_wiped_at_the_next_start(tmp_path):
    mission = make(tmp_path)
    assert missions.sweep(tmp_path) == 0 and mission.workdir.exists()   # still open: kept
    mission._lock.release()                                             # as a crash does
    assert missions.sweep(tmp_path) == 1 and not mission.workdir.exists()
    assert missions.names(tmp_path) == ["Site 42"]


def test_the_sweep_only_wipes_our_own_folders(tmp_path):
    (tmp_path / "missions").mkdir()
    precious = tmp_path / "snowth-photos"
    precious.mkdir()
    (precious / "a.jpg").write_text("x")
    (tmp_path / "missions" / "x.open").write_text(str(precious))
    missions.sweep(tmp_path)
    assert (precious / "a.jpg").exists()                       # no marker: not ours


def test_finishing_exports_then_erases(tmp_path):
    mission = make(tmp_path)
    mission.start()
    workdir = mission.workdir
    target, clean = mission.finish()
    assert clean and not workdir.exists()
    assert list((tmp_path / "missions").iterdir()) == []
    with zipfile.ZipFile(target) as archive:
        assert "report.html" in archive.namelist()
    assert target.parent == tmp_path / "exports" and holds(tmp_path, SECRET) == []


def test_nothing_is_erased_when_the_export_fails(tmp_path, monkeypatch):
    mission = make(tmp_path)
    mission.start()
    try:
        monkeypatch.setattr(mission.server.site.jobs, "argv",
                            lambda what, extra=(): [os.path.realpath("/bin/false")])
        with pytest.raises(missions.MissionError, match="export failed"):
            mission.finish()
        assert mission.vault.path.exists() and mission.workdir.exists() and not mission.is_over
    finally:
        mission.close()


def test_a_mission_that_cannot_be_saved_stays_open(tmp_path, monkeypatch):
    mission = make(tmp_path)
    mission.start()
    save = mission.save
    monkeypatch.setattr(mission, "save", lambda: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError, match="disk full"):
        mission.close()
    assert not mission.is_over and mission.workdir.exists() and not mission._paused
    monkeypatch.setattr(mission, "save", save)
    assert mission.close() and not mission.workdir.exists()


def test_a_variable_of_the_computer_does_not_move_the_data(tmp_path, monkeypatch):
    monkeypatch.setenv("SNOWTH_STATE_DIR", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("SNOWTH_OUTPUT_DIR", str(tmp_path / "elsewhere"))
    mission = make(tmp_path)
    try:
        mission.start()
        assert mission.loaded.paths.state_dir.is_relative_to(mission.workdir)
        assert "SNOWTH_STATE_DIR" not in os.environ and not (tmp_path / "elsewhere").exists()
    finally:
        mission.close()


@pytest.mark.parametrize("change, what", [
    (lambda c, v, f: c.update(hooks={"after_collect": [{"command": ["sh"]}]}), "hooks"),
    (lambda c, v, f: c.update(push={"targets": []}), "push"),
    (lambda c, v, f: c["credentials"][0].update(community_file="/etc/shadow"), "community_file"),
    (lambda c, v, f: c["credentials"][0].update(community_env="AWS_SECRET"), "community_env"),
    (lambda c, v, f: v.update(PYTHONPATH="/tmp/evil"), "variable"),
    (lambda c, v, f: f.update({"extensions/x.py": b"import os"}), "extensions"),
])
def test_a_mission_made_by_someone_else_runs_nothing(tmp_path, change, what):
    import yaml

    make(tmp_path).close()
    path = tmp_path / "missions" / "Site 42.snowth"
    vault, files = Vault.open(path, PASSWORD)
    config, variables = yaml.safe_load(files["config.yml"]), json.loads(files["secrets.json"])
    change(config, variables, files)
    vault.save({**files, "config.yml": yaml.safe_dump(config).encode(),
                "secrets.json": json.dumps(variables).encode()})
    with pytest.raises(missions.MissionError, match=what):
        missions.Mission.open(tmp_path, "Site 42", PASSWORD)
    assert not list((tmp_path / "missions").glob("*.open"))     # nothing was unpacked


def test_the_door_is_elsewhere_when_the_folder_keeps_nothing_private(tmp_path, monkeypatch):
    from snowth_my_net.portable import app

    write = app.atomic_write

    def like_a_usb_stick(path, data, mode):
        assert data == b"" or not path.is_relative_to(tmp_path)       # the code never went there
        write(path, data, 0o644 if path.is_relative_to(tmp_path) else mode)

    monkeypatch.setattr(app, "atomic_write", like_a_usb_stick)
    launcher = Launcher(tmp_path)
    missions.folder(tmp_path).mkdir()
    door = launcher.make_door()
    assert not door.is_relative_to(tmp_path / "missions") and private(door)
    assert not list(missions.folder(tmp_path).iterdir())
    launcher.shut_door()
    assert not door.parent.exists()


def test_a_mission_opens_with_its_integrations_off_and_no_account_but_ours(tmp_path):
    from snowth_my_net.integrations import store
    from snowth_my_net.web.auth import hash_password

    make(tmp_path).close()
    vault, files = Vault.open(tmp_path / "missions" / "Site 42.snowth", PASSWORD)
    items = [{"kind": "proxmox", "name": "pve", "url": "https://192.0.2.50:8006",
              "fingerprint": "AB" * 32, "enabled": True},
             {"kind": "docker", "name": "sock", "url": "unix:///var/run/docker.sock"},
             {"kind": "docker", "name": "file", "url": "https://h:1", "ca_file": "/etc/passwd"}]
    vault.save({**files,
                "state/integrations.json": json.dumps({"items": items, "disabled": []}).encode(),
                "state/integration_secrets/pve": b"u@pve!t=s", "state/other": b"x",
                "state/web_accounts.json": json.dumps({"users": {"eve": {
                    "hash": hash_password("x" * 12), "role": "admin"}}}).encode()})
    mission = missions.Mission.open(tmp_path, "Site 42", PASSWORD)
    try:
        mission.start()
        found = {i.name: i for i in store.every(mission.loaded)}
        assert set(found) == {"pve", "file"} and not any(i.enabled for i in found.values())
        assert store.token_of(mission.loaded, found["pve"]) == "u@pve!t=s"
        assert found["file"].cfg.ca_file is None
        assert mission.server.site.account_of("eve") is None
        assert not (mission.workdir / "state" / "other").exists()
    finally:
        mission.close()


def test_a_credential_made_in_a_mission_comes_back_with_it(tmp_path):
    from snowth_my_net.config import credential_store

    mission = make(tmp_path)
    mission.start()
    credential_store.save(mission.loaded, True, "added", "2c", "", {"community": "typed-later"})
    mission.close()
    assert not holds(tmp_path, "typed-later")
    again = missions.Mission.open(tmp_path, "Site 42", PASSWORD)
    try:
        again.start()
        found = {c.name: c for c in again.loaded.resolve_credentials()[0]}
        assert found["added"].community.reveal() == "typed-later"
    finally:
        again.close()


def test_what_this_program_decides_is_not_read_from_the_file(tmp_path):
    import yaml

    make(tmp_path).close()
    vault, files = Vault.open(tmp_path / "missions" / "Site 42.snowth", PASSWORD)
    config = yaml.safe_load(files["config.yml"])
    config["general"] |= {"python_extensions": ["evil"], "extensions_dir": "/x",
                          "log_file": "/tmp/x", "state_dir": "/x"}
    config["web"] = {"bind": "0.0.0.0", "auth": {"users": []}}
    vault.save({**files, "config.yml": yaml.safe_dump(config).encode()})
    mission = missions.Mission.open(tmp_path, "Site 42", PASSWORD)
    try:
        kept = yaml.safe_load((mission.workdir / "config.yml").read_text())
        assert set(kept["general"]) == {"language", "state_dir", "output_dir", "secrets_dir"}
        assert kept["general"]["state_dir"] == "state" and "bind" not in kept["web"]
        assert kept["web"]["auth"]["users"][0]["name"] == "audit"
    finally:
        mission.close()


# --------------------------------------------------------------------------- the pages


def test_the_token_is_not_an_argument_of_the_browser(tmp_path, monkeypatch):
    import io

    from snowth_my_net.portable import app

    opened, out = [], io.StringIO()

    def browser(address):
        opened.append(address)
        door = Path(urllib.request.url2pathname(urllib.parse.urlparse(address).path))
        assert private(door) and out.getvalue().split("?t=")[1][:20] not in (
            door.read_text())
        link = re.search(r"url=(http://[^\"]+)", door.read_text()).group(1)
        parsed = urllib.parse.urlparse(link)
        status, cookie, page = ask(parsed.port, "GET", "/?" + parsed.query)
        assert status == 200 and "SameSite=Strict" in cookie and 'content="0;url=/"' in page
        assert not door.exists()
        assert ask(parsed.port, "GET", "/?" + parsed.query)[0] == 403          # it worked once
        assert ask(parsed.port, "GET", "/", cookie.split(";")[0])[0] == 200
        ask(parsed.port, "POST", "/quit", cookie.split(";")[0],
            token=cookie.split(";")[0].split("=", 1)[1])

    monkeypatch.setattr(app.webbrowser, "open", browser)
    monkeypatch.setattr(app.signal, "signal", lambda *a: None)
    assert app.run(tmp_path, "en", out=out) == 0
    assert opened[0].startswith("file://") and "t=" not in opened[0]
    assert not list((tmp_path / "missions").iterdir())


@pytest.fixture
def started(tmp_path):
    launcher = Launcher(tmp_path, "en")
    server = LauncherServer(("127.0.0.1", 0), launcher)
    launcher.home = f"http://127.0.0.1:{server.server_address[1]}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield launcher, server.server_address[1]
    if launcher.current() is not None:
        launcher.mission.close()
    server.shutdown()
    server.server_close()


def ask(port, method, path, cookie="", host="127.0.0.1", **form):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    body = urllib.parse.urlencode(form) if method == "POST" else None
    connection.request(method, path, body, {
        "Host": f"{host}:{port}", "Cookie": cookie,
        "Content-Type": "application/x-www-form-urlencoded"})
    response = connection.getresponse()
    page = response.read().decode()
    connection.close()
    return response.status, response.getheader("Set-Cookie") or "", page


def test_a_whole_audit_from_the_pages(started):
    launcher, port = started
    mine = {"token": launcher.token}
    cookie = f"{SETUP_COOKIE}={launcher.token}"
    form = {k: v[0] for k, v in good_form(cred0_community=SECRET, admin_password=PASSWORD,
                                          admin_password2=PASSWORD).items()}
    status, _c, page = ask(port, "POST", "/new", cookie, **mine, **form, mission="../x")
    assert status == 400 and PASSWORD not in page and not missions.names(launcher.root)
    status, session, page = ask(port, "POST", "/new", cookie, **mine, **form, mission="M1")
    assert status == 200 and "HttpOnly" in session and "SameSite=Strict" in session
    inside = int(re.search(r'data-go href="http://127\.0\.0\.1:(\d+)/"', page).group(1))
    session = session.split(";")[0]
    # The interface: closed without the session, and the Mission tab with it.
    assert ask(inside, "GET", "/mission")[0] == 303
    assert ask(inside, "POST", "/mission", do="finish", password=PASSWORD)[0] == 303
    status, _c, page = ask(inside, "GET", "/mission", session)
    assert status == 200 and "Finish the audit" in page and 'href="/accounts"' not in page
    status, _c, page = ask(inside, "POST", "/mission", session, do="finish", password="wrong")
    assert status == 401 and "nothing was erased" in page and missions.names(launcher.root)
    status, _c, page = ask(inside, "POST", "/mission", session, do="close")
    assert status == 200 and launcher.home in page
    # Back on the start page: a wrong password, then the end.
    status, _c, page = ask(port, "POST", "/open", cookie, **mine, mission="M1", password="no")
    assert status == 400 and "Wrong password" in page
    status, session, page = ask(port, "POST", "/open", cookie, **mine, mission="M1",
                                password=PASSWORD)
    inside = int(re.search(r'data-go href="http://127\.0\.0\.1:(\d+)/"', page).group(1))
    status, _c, page = ask(inside, "POST", "/mission", session.split(";")[0], do="finish",
                           password=PASSWORD)
    assert status == 200 and "erased from this computer" in page
    assert missions.names(launcher.root) == [] and list((launcher.root / "exports").iterdir())
    assert launcher.current() is None


def test_the_start_page_answers_only_its_own_reader(started):
    launcher, port = started
    make(launcher.root, "M1").close()
    cookie = f"{SETUP_COOKIE}={launcher.token}"
    assert ask(port, "GET", "/")[0] == 403                      # no cookie
    assert ask(port, "GET", "/", cookie, host="evil.example")[0] == 421
    for path in ("/open", "/delete", "/quit", "/new"):
        assert ask(port, "POST", path, mission="M1", typed="M1")[0] == 403
        assert ask(port, "POST", path, cookie, token="x", mission="M1", typed="M1")[0] == 403
    assert missions.names(launcher.root) == ["M1"] and not launcher.quit.is_set()
    status, _c, page = ask(port, "GET", "/", cookie)
    assert status == 200 and "M1" in page


def test_deleting_asks_for_the_name_and_guessing_is_slowed(started):
    launcher, port = started
    make(launcher.root, "M1").close()
    mine = {"token": launcher.token, "mission": "M1"}
    cookie = f"{SETUP_COOKIE}={launcher.token}"
    assert ask(port, "POST", "/delete", cookie, **mine, typed="m1")[0] == 400
    for _ in range(5):
        assert ask(port, "POST", "/open", cookie, **mine, password="guess")[0] == 400
    assert ask(port, "POST", "/open", cookie, **mine, password=PASSWORD)[0] == 429
    assert ask(port, "POST", "/delete", cookie, **mine, typed="M1")[0] == 200
    assert missions.names(launcher.root) == []


def test_the_mission_page_exists_only_in_the_portable_edition(tmp_path):
    from snowth_my_net.web.server import Site
    from tests.unit.test_cov_views import build_state, make_loaded

    build_state(tmp_path).conn.close()
    assert Site(make_loaded(tmp_path)).respond("/mission", {})[0] == 404


# --------------------------------------------------------------------------- Windows, the scripts


def test_the_windows_lock_covers_a_byte_nobody_reads(tmp_path, monkeypatch):
    calls = []

    class Msvcrt:
        LK_NBLCK, LK_UNLCK = 2, 0

        @staticmethod
        def locking(fd, mode, size):
            calls.append((mode, os.lseek(fd, 0, os.SEEK_CUR), size))
            if mode == 2 and len(calls) == 3:
                raise OSError("taken")

    monkeypatch.setattr(filelock, "fcntl", None)
    monkeypatch.setattr(filelock, "msvcrt", Msvcrt, raising=False)
    fd = os.open(tmp_path / "x", os.O_RDWR | os.O_CREAT)
    assert filelock.try_lock(fd)
    filelock.unlock(fd)
    assert not filelock.try_lock(fd)
    os.close(fd)
    assert {(at, size) for _mode, at, size in calls} == {(filelock.FAR, 1)}


def test_the_launchers_check_what_they_download():
    shell = (ROOT / "snowth-portable.sh").read_text()
    power = (ROOT / "snowth-portable.ps1").read_text()
    assert re.search(r"UV_VERSION=(\S+)", shell).group(1) == re.search(
        r"\$UvVersion = '([^']+)'", power).group(1)
    for text in (shell, power):
        assert len(set(re.findall(r"\b[0-9a-f]{64}\b", text))) == 2
        assert "--frozen" in text and "--no-install-project" in text and "http://" not in text
    assert shell.index("sha256sum -c") < shell.index("tar -xzf")
    assert power.index("Get-FileHash") < power.index("Expand-Archive")
    assert power.isascii()                       # Windows PowerShell reads it as ANSI


def test_the_lock_file_pins_every_library_by_hash():
    import tomllib

    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    for package in lock["package"]:
        if "registry" in package["source"]:
            files = [*package.get("wheels", []), *filter(None, [package.get("sdist")])]
            assert files and all(f["hash"].startswith("sha256:") for f in files)


@pytest.mark.parametrize("option", ["services", "names", "port_scan", "follow"])
def test_a_mission_opens_again_whatever_was_chosen_in_the_form(tmp_path, option):
    form = good_form(cred0_community=SECRET, admin_password=PASSWORD, admin_password2=PASSWORD)
    plan, errors = planning.read_form({**form, "mode": ["portable"], option: ["on"]},
                                      Translator("en"))
    assert errors == {}
    missions.Mission.create(tmp_path, "M", PASSWORD, plan).close()
    again = missions.Mission.open(tmp_path, "M", PASSWORD)
    text = (again.workdir / "config.yml").read_text()
    again.close()
    if option in ("services", "names"):
        assert f"{option}:" in text


def test_a_mission_brings_only_the_two_choices_of_the_form(tmp_path):
    import yaml

    plan, _ = planning.read_form({**good_form(cred0_community=SECRET, admin_password=PASSWORD,
                                              admin_password2=PASSWORD), "mode": ["portable"]},
                                 Translator("en"))
    files = missions.contents(plan)
    data = yaml.safe_load(files["config.yml"])
    data["services"] = {"enabled": True, "definitions": ["/etc/passwd"], "rate": 99999}
    data["names"] = {"probe": ["mdns", "evil"], "networks": ["0.0.0.0/0"]}
    files["config.yml"] = yaml.safe_dump(data).encode()
    kept = yaml.safe_load(missions.accept(files)["config.yml"])
    assert kept["services"] == {"enabled": True}
    assert kept["names"] == {"probe": ["mdns"], "networks": kept["discovery"]["allowed"]}
    data["discovery"]["allowed"] = []                       # no range is not "everywhere"
    files["config.yml"] = yaml.safe_dump(data).encode()
    assert yaml.safe_load(missions.accept(files)["config.yml"])["names"]["probe"] == []


def test_the_scan_of_a_mission_starts_though_a_collect_does_at_the_same_minute(tmp_path,
                                                                               monkeypatch):
    from datetime import datetime, timedelta

    mission = make(tmp_path)
    started, minute = [], [datetime(2027, 1, 4, 14, 28).astimezone()]

    class Jobs:
        current = None

        def start(self, what, by):
            started.append((what, minute[0].minute))
            self.current = what

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return minute[0]

    class Over:
        turns = 0

        def wait(self, _seconds):
            self.turns += 1
            if self.turns % 2:
                minute[0] += timedelta(minutes=1)
            else:
                mission.server.site.jobs.current = None          # the collect is over
            return self.turns > 16

        is_set = set = lambda self: True

    class Holder:
        pass

    mission.loaded = Holder()
    mission.loaded.paused = frozenset()
    mission.loaded.cfg = Holder()
    mission.loaded.cfg.schedule = Holder()
    mission.loaded.cfg.schedule.collect = "*/10 * * * *"
    mission.server = Holder()
    mission.server.site = Holder()
    mission.server.site.jobs = Jobs()
    monkeypatch.setattr(missions, "datetime", Clock)
    monkeypatch.setattr(mission, "_scan_if_due",
                        lambda now: mission.server.site.jobs.start("services", "schedule"))
    monkeypatch.setattr(mission, "changed", lambda: False)
    over, mission._over = mission._over, Over()
    mission._keep()
    mission._over, mission.server = over, None
    mission.close()
    assert ("collect", 30) in started and ("services", 30) in started, started


def test_an_export_never_ends_what_runs_and_a_stopped_run_says_so(tmp_path):
    import sqlite3
    from types import SimpleNamespace

    from snowth_my_net.web import mission as page

    mission = make(tmp_path)
    try:
        mission.start()
        site = mission.server.site
        site.jobs.stop()
        site.jobs.current = SimpleNamespace(what="services", running=True)
        said = page.act(site, {"do": ["export"]}, "127.0.0.1", Translator("en"))
        site.jobs.current = None
        assert said[0] == 409 and b"already running" in said[2]
        path = mission.workdir / "state" / "state.sqlite"
        from snowth_my_net.state.db import open_db

        conn = open_db(path)
        with conn:
            conn.execute("INSERT INTO runs(command, started_at) VALUES ('services', 1)")
        conn.close()
        mission._stop_jobs()
        with sqlite3.connect(path) as conn:
            assert conn.execute("SELECT status FROM runs WHERE command = 'services'"
                                ).fetchall() == [("aborted",)]
    finally:
        mission.close()
