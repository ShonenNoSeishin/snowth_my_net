"""Signed updates: what is refused, what is replaced, and the way back."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import urllib.error
import zipfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from snowth_my_net import updates
from snowth_my_net.i18n import STRINGS
from snowth_my_net.portable.app import Launcher

KEY, OTHER = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
ROOT = Path(__file__).resolve().parents[2]


def public(key) -> str:
    return base64.b64encode(key.public_key().public_bytes_raw()).decode()


KEYS = (public(KEY),)


def files(version: str) -> dict[str, str]:
    return {"src/snowth_my_net/__init__.py": f"# {version}", "uv.lock": f"lock {version}",
            "pyproject.toml": f'[project]\nversion = "{version}"\n',
            "snowth-portable.sh": "#!/bin/sh\n", "docs/en/web.md": version}


def archive(content: dict[str, str], extra=()) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as out:
        for name, text in content.items():
            out.writestr(f"snowth-portable/{name}", text)
        for item, text in extra:
            out.writestr(item, text)
    return buffer.getvalue()


def release(folder: Path, version="0.2.0", data=None, key=KEY, **changes) -> Path:
    data = archive(files(version)) if data is None else data
    item = {"file": "x", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    manifest = {"product": "snowth_my_net", "format": 1, "version": version,
                "date": "2027-01-02", "archives": {"portable": item, "server": item}} | changes
    text = json.dumps(manifest).encode()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / updates.MANIFEST).write_bytes(text)
    (folder / updates.SIGNATURE).write_bytes(base64.b64encode(key.sign(updates.CONTEXT + text)))
    for name in updates.ARCHIVES.values():
        (folder / name).write_bytes(data)
    return folder


@pytest.fixture
def place(tmp_path):
    """An installation in version 0.1.0, with what belongs to its user."""
    root = tmp_path / "here"
    for name, text in files("0.1.0").items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    (root / "missions").mkdir()
    (root / "missions" / "a.snowth").write_text("mission")
    return root


def everything(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def refused(place, folder, key, current="0.1.0", keys=KEYS):
    before = everything(place)
    with pytest.raises(updates.UpdateError) as caught:
        updates.prepare(place, "portable", folder, keys, current)
    assert caught.value.key == key, caught.value
    assert f"upd.err.{key}" in STRINGS
    assert everything(place) == before
    return caught.value


def test_an_update_and_the_way_back_and_forth(place, tmp_path):
    before = everything(place)
    found = updates.prepare(place, "portable", release(tmp_path / "r"), KEYS, "0.1.0")
    assert found.version == "0.2.0" and updates.previous_version(place, "portable") == ""
    assert {k: v for k, v in everything(place).items() if "update" not in k} == before
    assert updates.swap(place, "portable") == "0.2.0"
    assert (place / "uv.lock").read_text() == "lock 0.2.0"
    assert (place / "missions" / "a.snowth").read_text() == "mission"
    assert updates.previous_version(place, "portable") == "0.1.0"
    assert updates.rollback(place, "portable") == "0.1.0"
    assert {k: v for k, v in everything(place).items() if "update" not in k} == before
    assert updates.rollback(place, "portable") == "0.2.0"          # and forth


def test_what_is_not_signed_by_our_key_is_refused(place, tmp_path):
    folder = release(tmp_path / "r", key=OTHER)
    refused(place, folder, "signature")
    refused(place, release(folder), "nokey", keys=())
    (folder / updates.SIGNATURE).write_bytes(b"not base64 !")
    refused(place, folder, "signature")
    release(folder)
    text = (folder / updates.MANIFEST).read_bytes()
    (folder / updates.MANIFEST).write_bytes(text.replace(b"0.2.0", b"0.3.0"))
    refused(place, folder, "signature")
    # the same key signed these bytes for something else than a release
    (folder / updates.MANIFEST).write_bytes(text)
    (folder / updates.SIGNATURE).write_bytes(base64.b64encode(KEY.sign(text)))
    refused(place, folder, "signature")


def test_two_keys_are_accepted_while_one_replaces_the_other(place, tmp_path):
    folder = release(tmp_path / "r", key=OTHER)
    assert updates.latest("portable", folder, (*KEYS, public(OTHER))).version == "0.2.0"


def test_another_archive_than_the_signed_one_is_refused(place, tmp_path):
    folder = release(tmp_path / "r")
    good = (folder / "snowth-portable.zip").read_bytes()
    for bad in (good[:-1], good + b"x", b"\0" * len(good), b""):
        (folder / "snowth-portable.zip").write_bytes(bad)
        refused(place, folder, "bad")
    (folder / "snowth-portable.zip").unlink()
    refused(place, folder, "file")


@pytest.mark.parametrize("current", ["0.2.0", "0.2.1", "1.0.0", "0.10.0"])
def test_an_older_version_is_never_installed(place, tmp_path, current):
    refused(place, release(tmp_path / "r"), "old", current)


def test_versions_are_numbers():
    assert updates.number("0.10.0") > updates.number("0.9.9")
    assert updates.number("0.1.0.dev0") < updates.number("0.1.0")
    assert updates.number("nonsense") < updates.number("0.0.0")


def link():
    item = zipfile.ZipInfo("snowth-portable/src/link")
    item.external_attr = (stat.S_IFLNK | 0o777) << 16
    return item


@pytest.mark.parametrize("name", [
    "snowth-portable/../../evil", "/etc/evil", "snowth-portable/src/../../../evil",
    "snowth-portable/missions/a.snowth", "snowth-portable/.portable/x", "alone",
    "snowth-portable/src\\..\\..\\evil", "snowth-portable/src/C:evil", link()])
def test_a_signed_archive_still_writes_nowhere_else(place, tmp_path, name):
    data = archive(files("0.2.0"), [(name, "evil")])
    refused(place, release(tmp_path / "r", data=data), "bad")
    assert not list(tmp_path.rglob("evil"))


def test_an_archive_that_is_not_what_it_says(place, tmp_path, monkeypatch):
    for data in (archive(files("0.1.9")), archive({"src/x": "", "uv.lock": ""}), b"no zip"):
        refused(place, release(tmp_path / "r", data=data), "bad")
    for changes in ({"product": "other"}, {"format": 2}, {"archives": {}}, {"version": "2"}):
        refused(place, release(tmp_path / "r", **changes), "bad")
    monkeypatch.setattr(updates, "MAX_UNPACKED", 10)
    refused(place, release(tmp_path / "r"), "bad")


def test_a_git_clone_is_left_to_git(place, tmp_path):
    (place / ".git").mkdir()
    refused(place, release(tmp_path / "r"), "clone")


@pytest.mark.parametrize("fail_at", range(1, 11))
def test_a_file_in_use_brings_everything_back(place, tmp_path, monkeypatch, fail_at):
    before = everything(place)
    updates.prepare(place, "portable", release(tmp_path / "r"), KEYS, "0.1.0")
    real, calls = updates._move, []

    def move(source, target):
        calls.append(source)
        if len(calls) == fail_at:
            raise PermissionError("in use")
        real(source, target)

    monkeypatch.setattr(updates, "_move", move)
    with pytest.raises(updates.UpdateError, match="busy"):
        updates.swap(place, "portable")
    after = {k: v for k, v in everything(place).items() if "update" not in k}
    assert after == before


@pytest.mark.skipif(os.name == "nt", reason="needs a POSIX system")
@pytest.mark.parametrize("cut_at", range(1, 11))
def test_the_start_script_repairs_an_exchange_cut_short(place, tmp_path, monkeypatch, cut_at):
    script = (ROOT / "snowth-portable.sh").read_text()
    head = script[:script.index('UV="$BOX/uv-')] + "echo started\n"      # nothing is downloaded
    (place / "snowth-portable.sh").write_text(head)
    (place / "snowth-portable.sh").chmod(0o755)
    before = everything(place)
    content = files("0.2.0") | {"snowth-portable.sh": head}
    updates.prepare(place, "portable", release(tmp_path / "r", data=archive(content)), KEYS,
                    "0.1.0")
    real, calls = updates._move, []

    def cut(source, target):
        calls.append(source)
        if len(calls) == cut_at:
            raise KeyboardInterrupt                                       # the power goes
        real(source, target)

    monkeypatch.setattr(updates, "_move", cut)
    with pytest.raises(KeyboardInterrupt):
        updates.swap(place, "portable")
    # The script is there but in the two moments it is exchanged itself: run it from outside.
    where = place / "snowth-portable.sh"
    if not where.exists():
        where.write_text(head)
        where.chmod(0o755)
    done = subprocess.run([str(where)], capture_output=True, text=True, timeout=20)
    assert done.returncode == 0 and "started" in done.stdout, done.stderr
    after = {k: v for k, v in everything(place).items() if ".portable" not in k}
    assert after == before


@pytest.mark.skipif(os.name == "nt", reason="needs a POSIX system")
def test_the_start_script_goes_back_when_asked(place, tmp_path):
    script = (ROOT / "snowth-portable.sh").read_text()
    head = script[:script.index('UV="$BOX/uv-')] + "echo started\n"
    where = place / "snowth-portable.sh"
    where.write_text(head)
    where.chmod(0o755)
    run = [str(where), "--rollback"]
    assert subprocess.run(run, capture_output=True, timeout=20).returncode == 1
    updates.prepare(place, "portable", release(tmp_path / "r"), KEYS, "0.1.0")
    updates.swap(place, "portable")
    shutil.copy(place / ".portable/update/previous/snowth-portable.sh", where)
    assert subprocess.run(run, capture_output=True, timeout=20).returncode == 0
    assert (place / "uv.lock").read_text() == "lock 0.1.0"


def test_the_network_is_https_only_and_its_failures_are_said(monkeypatch):
    assert updates.SOURCE.startswith("https://")
    handler = updates._HttpsOnly()
    with pytest.raises(updates.UpdateError, match="network"):
        handler.redirect_request(None, None, 302, "", {}, "http://evil.example/x")

    class Opener:
        def __init__(self, answer):
            self.answer = answer

        def open(self, _request, timeout):
            if isinstance(self.answer, Exception):
                raise self.answer
            return io.BytesIO(self.answer)

    for answer, key in ((urllib.error.HTTPError("u", 404, "", {}, None), "none"),
                        (urllib.error.HTTPError("u", 500, "", {}, None), "network"),
                        (urllib.error.URLError("no route"), "network"), (b"x" * 11, "bad")):
        monkeypatch.setattr(updates.urllib.request, "build_opener",
                            lambda _h, answer=answer: Opener(answer))
        with pytest.raises(updates.UpdateError) as caught:
            updates._download("manifest.json", 10)
        assert caught.value.key == key


def test_without_a_key_nothing_goes_on_the_network(monkeypatch):
    monkeypatch.setattr(updates, "_download", lambda *_: pytest.fail("network"))
    with pytest.raises(updates.UpdateError, match="nokey"):
        updates.latest("portable", None, ())


def test_the_start_page_checks_installs_and_leaves(place, tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "KEYS", KEYS)
    monkeypatch.setattr("snowth_my_net.portable.app.__version__", "0.1.0")
    monkeypatch.setattr(updates, "is_newer", lambda r, c="0.1.0": updates.number(r.version)
                        > updates.number(c))
    launcher = Launcher(place)
    t = launcher.translator("en") if hasattr(launcher, "translator") else None
    if t is None:
        from snowth_my_net.i18n import Translator

        t = Translator("en")
    release(place / "updates")
    assert "Look for an update" in launcher.home_page(t).decode()
    status, page, _ = launcher.act("/update", {"do": ["check"]}, t)
    assert status == 200 and b"Install version 0.2.0" in page and not launcher.quit.is_set()
    monkeypatch.setattr(updates.prepare, "__defaults__", (None, None, "0.1.0"))
    status, page, _ = launcher.act("/update", {"do": ["install"]}, t)
    assert status == 200 and launcher.quit.is_set() and b"0.2.0 is in place" in page
    again = Launcher(place)
    assert "Back to version 0.1.0" in again.home_page(t).decode()
    assert again.act("/update", {"do": ["rollback"]}, t)[0] == 200 and again.quit.is_set()
    release(place / "updates", key=OTHER)
    status, page, _ = Launcher(place).act("/update", {"do": ["check"]}, t)
    assert status == 400 and b"signature is not right" in page


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="needs the repository")
def test_the_release_tool_makes_what_an_installation_accepts(tmp_path, monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("release_tool", ROOT / "tools" / "release.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    monkeypatch.setattr(updates, "number", lambda v: (0, 0, 0) if v == "0.0.0" else (0, 1, 0))
    out = tool.build(tmp_path / "out", KEY, "0.1.0")
    tool.check(out, "0.1.0", KEYS)
    with zipfile.ZipFile(out / "snowth-server.zip") as server:
        names = [n.split("/", 1)[1] for n in server.namelist()]
    assert "compose.yml" in names and not [n for n in names if n.startswith(("tests", ".claude"))]
    path = tmp_path / "keys" / "key.pem"
    first = tool.keygen(path, "a long passphrase")
    assert len(base64.b64decode(first)) == 32 and (
        os.name == "nt" or path.stat().st_mode & 0o077 == 0)
    assert b"ENCRYPTED" in path.read_bytes()
    with pytest.raises(FileExistsError):
        tool.keygen(path, "a long passphrase")
    with pytest.raises(SystemExit):
        tool.keygen(ROOT / "key.pem", "a long passphrase")


@pytest.mark.parametrize("cut_at", range(1, 11))
def test_a_server_update_cut_short_is_repaired(place, tmp_path, monkeypatch, cut_at):
    (place / "update.sh").write_text("old")
    before = everything(place)
    content = files("0.2.0") | {"update.sh": "new"}
    content.pop("snowth-portable.sh")
    updates.prepare(place, "server", release(tmp_path / "r", data=archive(content)), KEYS,
                    "0.1.0")
    real, calls = updates._move, []

    def cut(source, target):
        calls.append(source)
        if len(calls) == cut_at:
            raise KeyboardInterrupt
        real(source, target)

    monkeypatch.setattr(updates, "_move", cut)
    with pytest.raises(KeyboardInterrupt):
        updates.swap(place, "server")
    assert (place / "update.sh").exists() or cut_at == 10
    monkeypatch.setattr(updates, "_move", real)
    assert updates.repair(place, "server") == "0.1.0"
    after = {k: v for k, v in everything(place).items() if ".update" not in k}
    assert after == before and updates.previous_version(place, "server") == ""


@pytest.mark.skipif(os.name == "nt", reason="needs a POSIX system")
def test_the_server_script_uses_the_tag_compose_uses(tmp_path):
    """Going back must put the image that runs under the name Compose starts."""
    (tmp_path / "update.sh").write_text((ROOT / "update.sh").read_text())
    (tmp_path / "bin").mkdir()
    docker = tmp_path / "bin" / "docker"
    docker.write_text('#!/bin/sh\necho "$@" >> "$LOG"\n')
    docker.chmod(0o755)
    for line, shell, tag in (("", "", "latest"), ("SNOWTH_VERSION=0.1.0", "", "0.1.0"),
                             ("SNOWTH_VERSION='0.1.0'", "", "0.1.0"),
                             ("SNOWTH_VERSION=0.1.0", "0.9", "0.9")):
        log = tmp_path / "log"
        log.unlink(missing_ok=True)
        (tmp_path / ".env").write_text(f"SNOWTH_UID={os.getuid()}\nSNOWTH_GID=1\n{line}\n")
        done = subprocess.run(["sh", "update.sh", "--check"], cwd=tmp_path, capture_output=True,
                              text=True, timeout=20, env={
                                  "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "LOG": str(log),
                                  "SNOWTH_VERSION": shell})
        assert done.returncode == 0, done.stderr
        assert f"image inspect snowth_my_net:{tag}\n" in log.read_text()
