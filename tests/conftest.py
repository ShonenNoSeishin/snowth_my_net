import pytest

from snowth_my_net.logs import REDACTOR


@pytest.fixture(autouse=True)
def _one_language(monkeypatch):
    """The language of the machine that runs the tests decides nothing."""
    for name in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", "fr_FR.UTF-8")


@pytest.fixture(autouse=True)
def _quick_hashes(monkeypatch):
    """The cost of a password hash is the point of it, and not what most tests are about."""
    monkeypatch.setattr("snowth_my_net.web.auth.COST", 2 ** 12)
    monkeypatch.setattr("snowth_my_net.web.auth.PARALLEL", 1)


@pytest.fixture(autouse=True)
def _forget_secrets():
    yield
    REDACTOR.clear()
