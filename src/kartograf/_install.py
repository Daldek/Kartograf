"""The command that installs an extra of Kartograf, exact to a commit or a tag.

Kartograf is installed from the release tags of its Git repository (Nogat REL-5.1), a
development version from a commit; the name ``kartograf`` on PyPI is another project's.
"""

from __future__ import annotations

import json
import re
from typing import Final

__all__ = [
    "REPOSITORY",
    "install_command",
    "installed_reference",
    "is_release",
    "requirement",
]

_RELEASE: Final = re.compile(r"\d+\.\d+\.\d+")
REPOSITORY: Final = "https://github.com/Daldek/Kartograf.git"


def requirement(reference: str, extra: str | None = None) -> str:
    """Return the requirement of a tag or a commit, alone or with an ``extra``."""
    extras = "" if extra is None else f"[{extra}]"
    return f"kartograf{extras} @ git+{REPOSITORY}@{reference}"


def is_release() -> bool:
    """Say whether the running version is a release, which has a tag."""
    from kartograf import __version__  # the package imports the errors, which use this

    return _RELEASE.fullmatch(__version__) is not None


def installed_reference() -> str | None:
    """Return the commit installed, else the tag of a release; None in a checkout.

    The commit is the one the installer recorded for the package (PEP 610). It names the
    code that runs, while a tag may be moved to another. A release whose commit is not
    known (a checkout of it) has its tag, a development version nothing.
    """
    from importlib.metadata import distribution

    from kartograf import __version__

    origin = json.loads(distribution("kartograf").read_text("direct_url.json") or "{}")
    commit: str | None = origin.get("vcs_info", {}).get("commit_id")
    return commit or (f"v{__version__}" if is_release() else None)


def install_command(extra: str) -> str:
    """Return the command that adds an ``extra`` to the version that runs."""
    reference = installed_reference()
    if reference is None:
        return "uv sync --all-extras"
    return f'uv add "{requirement(reference, extra)}"'
