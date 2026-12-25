"""The command that installs an extra of Kartograf, exact to a tag or a commit.

Kartograf is installed from the release tags of its Git repository (Nogat REL-5.1), a
development version from a commit; the name ``kartograf`` on PyPI is another project's.
"""

from __future__ import annotations

import json
import re
from typing import Final

__all__ = ["REPOSITORY", "install_command", "installed_reference", "requirement"]

_RELEASE: Final = re.compile(r"\d+\.\d+\.\d+")
REPOSITORY: Final = "https://github.com/Daldek/Kartograf.git"


def requirement(reference: str, extra: str | None = None) -> str:
    """Return the requirement of a tag or a commit, alone or with an ``extra``."""
    extras = "" if extra is None else f"[{extra}]"
    return f"kartograf{extras} @ git+{REPOSITORY}@{reference}"


def installed_reference() -> str | None:
    """Return the tag of a release, else the commit installed; None in a checkout.

    A development version has no tag. The commit is the one the installer recorded for
    the package (PEP 610).
    """
    from kartograf import __version__  # the package imports the errors, which use this

    if _RELEASE.fullmatch(__version__):
        return f"v{__version__}"
    from importlib.metadata import distribution

    origin = json.loads(distribution("kartograf").read_text("direct_url.json") or "{}")
    commit: str | None = origin.get("vcs_info", {}).get("commit_id")
    return commit


def install_command(extra: str) -> str:
    """Return the command that adds an ``extra`` to the version that runs."""
    reference = installed_reference()
    if reference is None:
        return "uv sync --all-extras"
    return f'uv add "{requirement(reference, extra)}"'
