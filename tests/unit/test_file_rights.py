"""Files the tool writes for itself keep their modes, whatever was there before."""

from __future__ import annotations

import os
import stat

from snowth_my_net.config.python_ext import loose_permissions
from snowth_my_net.export.atomic import fresh_temp
from snowth_my_net.state.db import open_db
from snowth_my_net.web.accounts import Store


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_a_stale_world_readable_temp_file_is_not_reused(tmp_path):
    target = tmp_path / "web_accounts.json"
    stale = tmp_path / "web_accounts.json.new"       # the old fixed name, left 0644
    stale.write_text("old")
    stale.chmod(0o644)
    Store(target).set("alice", "scrypt$x")
    assert mode(target) == 0o600
    assert stale.read_text() == "old"                  # never written through


def test_a_fresh_temp_has_the_mode_asked_for(tmp_path):
    fd, path = fresh_temp(tmp_path / "x.json", 0o640)
    os.close(fd)
    assert mode(path) == 0o640 and path.parent == tmp_path


def test_a_new_state_database_is_not_world_readable(tmp_path):
    old = os.umask(0o022)
    try:
        open_db(tmp_path / "state.sqlite").close()
    finally:
        os.umask(old)
    assert mode(tmp_path / "state.sqlite") & 0o007 == 0


def test_an_extension_anyone_may_change_is_named(tmp_path):
    ext = tmp_path / "mine.py"
    ext.write_text("extension = None\n")
    tmp_path.chmod(0o755)
    ext.chmod(0o644)
    assert loose_permissions(ext) is None
    ext.chmod(0o666)
    assert "writable by its group or by anyone" in loose_permissions(ext)
