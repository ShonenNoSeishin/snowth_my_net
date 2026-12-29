"""snowth_my_net — lightweight, read-only SNMP network mapper."""

from importlib.metadata import PackageNotFoundError, version


def _from_source() -> str:
    """Run from its folder without being installed (the portable edition): as pyproject says."""
    import tomllib
    from pathlib import Path

    try:
        text = (Path(__file__).resolve().parents[2] / "pyproject.toml").read_text("utf-8")
        return str(tomllib.loads(text)["project"]["version"])
    except (OSError, KeyError, ValueError):
        return "0.0.0+unknown"


try:
    __version__ = version("snowth-my-net")
except PackageNotFoundError:
    __version__ = _from_source()
