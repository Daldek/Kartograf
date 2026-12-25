"""The command that installs an extra of Kartograf, exact to the tag.

Kartograf is installed from the release tags of its Git repository (Nogat REL-5.1); the
name ``kartograf`` on PyPI is another project's.
"""

from __future__ import annotations

from typing import Final

__all__ = ["REPOSITORY", "install_command", "requirement"]

REPOSITORY: Final = "https://github.com/Daldek/Kartograf.git"


def requirement(version: str, extra: str | None = None) -> str:
    """Return the requirement of a released ``version``, alone or with an ``extra``."""
    extras = "" if extra is None else f"[{extra}]"
    return f"kartograf{extras} @ git+{REPOSITORY}@v{version}"


def install_command(extra: str) -> str:
    """Return the ``uv add`` line of an ``extra`` at the version that runs."""
    from kartograf import __version__  # the package imports the errors, which use this

    return f'uv add "{requirement(__version__, extra)}"'
