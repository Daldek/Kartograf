"""
Declarations of the commands: one module per group (spec 8.2).

Every public module of this package declares ``COMMANDS`` (a tuple of
``Command``) and, when it owns CLI groups, ``GROUPS`` (a tuple of ``Group``);
``declared`` finds the modules by name, so a new group is one new module - no
shared file to edit. Modules starting with ``_`` are helpers, not groups.
"""

import functools
from collections.abc import Mapping
from dataclasses import replace
from importlib import import_module
from pkgutil import iter_modules
from types import MappingProxyType
from typing import NamedTuple

from kartograf.catalog.shared import GENERAL
from kartograf.catalog.spec import Command, Group, check_declarations, sorted_groups

# Order of the modules - and so of the commands of the catalog: the data
# commands in the order of ``DATA_COMMANDS`` (elevation first), then the cache and
# the queries. A module that is not listed follows, by name.
MODULE_ORDER = (
    "elevation",
    "imagery",
    "landcover",
    "soil",
    "boundaries",
    "cadastre",
    "models3d",
    "hydro",
    "names",
    "maps",
    "geodesy",
    "sea",
    "script",
    "misc",
    "config",
    "gui",
)


class Declared(NamedTuple):
    """Every declared command (module order) and CLI group (``--help`` order)."""

    commands: tuple[Command, ...]
    groups: tuple[Group, ...]


def _module_names() -> list[str]:
    names = [m.name for m in iter_modules(__path__) if not m.name.startswith("_")]
    return sorted(
        names,
        key=lambda name: (
            MODULE_ORDER.index(name) if name in MODULE_ORDER else len(MODULE_ORDER),
            name,
        ),
    )


def _with_general(command: Command) -> Command:
    """Give a command the general flags it does not declare itself, as the last ones.

    A command that reads a file it is given has the error ``not_found`` too.
    """
    declared = {param.name: param for param in command.params}
    general = tuple(declared.pop(param.name, param) for param in GENERAL)
    errors = command.errors
    if any(p.kind == "plan" or p.path_role == "input" for p in command.params):
        errors = tuple(dict.fromkeys((*errors, "not_found")))
    return replace(command, params=(*declared.values(), *general), errors=errors)


@functools.cache
def declared() -> Declared:
    """Return the declarations of every module of this package.

    Raises
    ------
    ValueError
        A command id or a group name declared twice, a command of a CLI group
        nobody declares, or a group without commands.
    """
    commands: list[Command] = []
    groups: list[Group] = []
    for name in _module_names():
        module = import_module(f"{__name__}.{name}")
        commands.extend(_with_general(command) for command in module.COMMANDS)
        groups.extend(getattr(module, "GROUPS", ()))
    check_declarations(commands, groups)
    return Declared(tuple(commands), sorted_groups(groups))


@functools.cache
def declared_commands() -> Mapping[str, Command]:
    """Return the declared commands by id (``elevation download``).

    The order is that of ``declared().commands``.
    """
    return MappingProxyType({command.id: command for command in declared().commands})
