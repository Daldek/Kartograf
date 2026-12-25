"""Generate ``interface/``, the snapshot of Kartograf's public interfaces (AGI-4.5).

Nogat's conformance checker reads the committed snapshot at a candidate's commits
(AGI-4.7). This script reads every member from Kartograf itself, in this process,
with Nogat's reference module ``scripts/nogat_interface.py`` (a byte-for-byte copy,
DEV-15.6):

* ``catalog.json``: every command of ``kartograf commands schema --command``, unchanged;
* ``cli.json``: the trees of ``kartograf`` (with ``kartograf server``, parsed outside
  the catalog's parser) and ``kartograf-mcp``, with the old names of
  ``kartograf.renames``, which a line loses before it is parsed;
* ``mcp.json``: the tools an in-memory MCP client lists of the server with its
  defaults (no metadata cache);
* ``openapi.json`` and ``routes.json``: the OpenAPI document of ``kartograf server``
  and the routes of its app (``api``) and of ``kartograf gui serve`` (``gui``);
* ``library.json``: the signatures of ``kartograf.__all__`` and of the modules named
  public (`PUBLIC_MODULES`, AGI-7.1);
* ``config.json``: ``kartograf config show --json`` at its defaults, the default
  directories written ``<data_dir>``, ``<cache_dir>``, ``<state_dir>``, credentials
  without values;
* ``errors.json``: the codes of the error registry with their exit and HTTP codes.

``calls.json`` is absent: Kartograf stores no calls of other tools. While the
members are read no ``KARTOGRAF_*`` or ``NOGAT_*`` variable is set and
``NOGAT_CONFIG`` names an empty file, so the snapshot is the same on
every machine; the environment is restored afterwards.

Usage::

    uv run scripts/generate_interface.py            # write interface/
    uv run scripts/generate_interface.py --check    # fail when interface/ is stale
"""

import argparse
import contextlib
import copy
import filecmp
import importlib
import importlib.util
import io
import os
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DIRECTORY = ROOT / "interface"
COMMAND = "uv run scripts/generate_interface.py"
PUBLIC_MODULES = ("kartograf.testing",)
"""The modules public beside the top level, each with its ``__all__`` (AGI-7.1)."""
NO_CALLS = "Kartograf stores no calls of other tools"


def _reference() -> ModuleType:
    """Import the copy of Nogat's ``nogat_interface.py`` beside this script."""
    spec = importlib.util.spec_from_file_location(
        "nogat_interface", Path(__file__).with_name("nogat_interface.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_VARIABLES = ("KARTOGRAF_", "NOGAT_", "CLMS_")


@contextlib.contextmanager
def _isolated() -> Iterator[None]:
    """Hide the settings of the environment and the configuration file."""
    saved = dict(os.environ)
    with tempfile.TemporaryDirectory(prefix="kartograf-interface-") as empty:
        for name in [n for n in os.environ if n.startswith(_VARIABLES)]:
            del os.environ[name]
        path = Path(empty) / "nogat.toml"
        path.write_text("", encoding="utf-8")
        os.environ["NOGAT_CONFIG"] = str(path)
        try:
            yield
        finally:
            os.environ.clear()
            os.environ.update(saved)


def _run(argv: list[str]) -> str:
    """Run ``kartograf <argv[1:]>`` in this process; return its stdout."""
    from kartograf.cli.commands import main

    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        status = main(argv[1:])
    if status != 0:
        raise RuntimeError(f"{' '.join(argv)} ended with {status}: {stderr.getvalue()}")
    return stdout.getvalue()


def _with_old_names(root: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Declare the old flags of each command for the reader, which marks them."""
    from kartograf.catalog.cliparser import _subparsers
    from kartograf.catalog.commands import declared_commands
    from kartograf.renames import OLD_COMMANDS, old_names_of

    for name, command in declared_commands().items():
        parser = root
        for word in name.split():
            parser = _subparsers(parser).choices[word]
        for old, new in old_names_of(command):
            if old in OLD_COMMANDS:
                continue
            action: Any = copy.copy(parser._option_string_actions[new])
            action.option_strings = [old]
            action.old_names = {old: new}
            parser._actions.append(action)
    return root


def _cli(reference: ModuleType) -> dict[str, Any]:
    """Read ``kartograf`` (with ``server`` and ``mcp``) and ``kartograf-mcp``."""
    from kartograf.cli._parser import create_parser
    from kartograf.cli.server_cmd import server_parser
    from kartograf.mcp_server import _parser as mcp_parser
    from kartograf.renames import OLD_COMMANDS, REMOVED_IN

    snapshot: dict[str, Any] = reference.read_cli(
        "kartograf",
        argparse_programs={
            "kartograf": _with_old_names(create_parser(lang="en")),
            "kartograf-mcp": mcp_parser(),
        },
        old_commands={"kartograf": OLD_COMMANDS},
        removed_in=REMOVED_IN,
    )
    kartograf = next(p for p in snapshot["programs"] if p["name"] == "kartograf")
    for name, parser in (("server", server_parser()), ("mcp", mcp_parser())):
        read = reference.read_argparse(parser, "kartograf", program="kartograf")
        options = read["programs"][0]["commands"][0]["options"]
        kartograf["commands"].append({"name": name, "options": options})
    kartograf["commands"].sort(key=lambda command: command["name"])
    return snapshot


def _mcp(reference: ModuleType) -> dict[str, Any]:
    """Read the tools an in-memory MCP client lists."""
    import anyio
    from mcp import Client

    from kartograf.mcp_server import create_server

    async def listing() -> list[Any]:
        async with Client(create_server(cache=False)) as client:
            return list((await client.list_tools()).tools)

    snapshot: dict[str, Any] = reference.read_mcp(anyio.run(listing), "kartograf")
    return snapshot


def _routes(reference: ModuleType) -> dict[str, Any]:
    """Read the routes of ``kartograf server`` and ``kartograf gui serve``."""
    from kartograf.gui.app import create_gui_app
    from kartograf.gui.site import GuiSite
    from kartograf.server.app import create_app
    from kartograf.server.settings import ServerSettings

    settings = ServerSettings.from_config()
    apps = {
        "api": create_app(settings),
        "gui": create_gui_app(settings, GuiSite.from_config()),
    }
    snapshot: dict[str, Any] = reference.read_routes(apps, "kartograf")
    return snapshot


def _config(reference: ModuleType) -> dict[str, Any]:
    """Read ``config show --json`` at its defaults, the directories as placeholders.

    A document writes a path with ``/`` on every system, so the directories are given
    in that form; ``str`` of a Windows path has backslashes and would match none.
    """
    from kartograf import config

    snapshot: dict[str, Any] = reference.read_config(
        _run(["kartograf", "config", "show", "--json"]),
        "kartograf",
        placeholders={
            "<data_dir>": config.default_data_dir().as_posix(),
            "<cache_dir>": config.default_cache_dir().as_posix(),
            "<state_dir>": config.default_state_dir().as_posix(),
        },
    )
    return snapshot


def _errors() -> dict[str, Any]:
    """Return the registry's codes with their exit and HTTP codes."""
    from kartograf._errors import CODES

    return {
        "schema": "kartograf-errors/1",
        "errors": [
            {"code": c.code, "exit_code": c.exit_code, "http_status": c.http_status}
            for c in sorted(CODES, key=lambda c: c.code)
        ],
    }


def snapshot() -> tuple[dict[str, Any], dict[str, str]]:
    """Read the members of ``interface/`` and the reasons of the absent ones."""
    import kartograf
    from kartograf.server.openapi import openapi_document

    reference = _reference()
    readers: dict[str, Callable[[], Any]] = {
        "catalog.json": lambda: reference.read_catalog(
            ["kartograf"], requires_command=True, run=_run
        ),
        "cli.json": lambda: _cli(reference),
        "mcp.json": lambda: _mcp(reference),
        "openapi.json": lambda: reference.read_openapi(
            dict(openapi_document(kartograf.__version__))
        ),
        "routes.json": lambda: _routes(reference),
        "library.json": lambda: reference.read_library(
            kartograf,
            "kartograf",
            modules=[importlib.import_module(name) for name in PUBLIC_MODULES],
        ),
        "config.json": lambda: _config(reference),
        "errors.json": _errors,
    }
    with _isolated():
        members = {name: read() for name, read in readers.items()}
    return members, {"calls.json": NO_CALLS}


def write(directory: Path) -> None:
    """Write ``interface/`` into ``directory``."""
    members, absent = snapshot()
    _reference().write_interface(directory, members, absent=absent)


def stale(directory: Path = DIRECTORY) -> list[str]:
    """Return the files of ``directory`` that differ from a fresh snapshot."""
    with tempfile.TemporaryDirectory(prefix="kartograf-interface-") as fresh:
        write(Path(fresh))
        expected = {p.name for p in Path(fresh).iterdir()}
        found = {p.name for p in directory.iterdir()} if directory.is_dir() else set()
        return sorted(
            name
            for name in expected | found
            if name not in expected
            or name not in found
            or not filecmp.cmp(Path(fresh) / name, directory / name, shallow=False)
        )


def main() -> int:
    """Write or check ``interface/``; 1 when ``--check`` finds a stale file."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="fail when stale")
    args = parser.parse_args()
    if not args.check:
        write(DIRECTORY)
        return 0
    differing = stale()
    if differing:
        print(
            f"interface/ is stale: {', '.join(differing)}; run `{COMMAND}`",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
