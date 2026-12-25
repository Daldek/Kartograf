"""
The old names of commands and options in their time after a renaming (AGI-3.20).

An old name does what the new one does and adds the notice ``deprecated``, which names
both and the release that removes the old one. This module is the one table of them:
the CLI rewrites a line with ``renamed_line`` before it is parsed, the calls by name
(``run_command``, an MCP tool, the server) read their options with ``renamed_options``
and the library functions take old keywords with ``old_keywords``. Lists, schemas and
documents show the new names only. When the time ends, the entry is deleted here.
"""

import functools
import warnings
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Final, Protocol, cast

from kartograf.exceptions import ValidationError
from kartograf.messages import message
from kartograf.notices import DEPRECATED, Notice, cli_flag, years_text

REMOVED_IN: Final = "0.18.0"
"""The release that takes the old names away."""

OLD_COMMANDS: Final[Mapping[str, str]] = {"store entries": "store list"}

_SAME_VALUE: Final[Mapping[str, str]] = {
    "bbox_crs": "crs",
    "min_density": "min_points_per_m2",
    "path": "data_file",
    "version": "release",
}
"""The options that got a new name only."""
_YEAR_BOUNDS: Final = ("min_year", "max_year")
"""The two options that ``years`` replaces."""
_OLD_CRS: Final = "EPSG:2180"
"""The CRS of a ``--bbox`` without ``--crs``."""
_PARSE: Final = "sheet parse"
"""The command that took its sheet code without a flag."""
_UPDATE: Final = "update"
_UPDATE_MODES: Final = ("upgrade", "force")
"""The values of ``update``: each is an option of its own now."""

_SHORT_FLAGS: Final[Mapping[str, tuple[str, tuple[str, ...]]]] = {
    "-r": ("resolution", ("elevation", "imagery")),
    "-f": ("format", ("landcover",)),
    "-d": ("depth", ("soil",)),
    "-p": ("property", ("soil",)),
    "-w": ("workers", ()),
}
"""The short flags that are gone, with their option and the groups that had them
(``()``: every one with the option)."""


class _Param(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def kind(self) -> str: ...


class _Command(Protocol):
    """What the names of a command are read from (``catalog.spec.Command``)."""

    @property
    def id(self) -> str: ...
    @property
    def group(self) -> str: ...
    @property
    def params(self) -> Sequence[_Param]: ...


def old_name(old: str, new: str) -> Notice:
    """Return the notice of an old name that was used."""
    return Notice(
        "warning",
        DEPRECATED,
        message("renames.old_name", old=old, new=new, release=REMOVED_IN),
    )


def new_command(name: str) -> tuple[str, tuple[Notice, ...]]:
    """Return the name of a command now, and the notice when ``name`` is an old one.

    ``name`` is an id (``store entries``) or an ``operation_id``
    (``kartograf_store_entries``); the answer has the same form.
    """
    for old, new in OLD_COMMANDS.items():
        if name == old:
            return new, (old_name(old, new),)
        if name == _operation_id(old):
            return _operation_id(new), (old_name(name, _operation_id(new)),)
    return name, ()


def _operation_id(command: str) -> str:
    return "kartograf_" + command.replace(" ", "_").replace("-", "_")


def old_options(names: frozenset[str]) -> dict[str, tuple[str, ...]]:
    """Return the old names of the options ``names``, each with what replaces it."""
    old: dict[str, tuple[str, ...]] = {
        before: (after,)
        for before, after in _SAME_VALUE.items()
        if after in names and before not in names
    }
    if "years" in names:
        old |= dict.fromkeys(_YEAR_BOUNDS, ("years",))
    if names.issuperset(_UPDATE_MODES):
        old[_UPDATE] = _UPDATE_MODES
    return old


@functools.cache
def _old_options_of(command: str, names: frozenset[str]) -> dict[str, tuple[str, ...]]:
    return old_options(names)


def _renamed(
    old: Mapping[str, tuple[str, ...]], given: Mapping[str, Any]
) -> tuple[dict[str, Any], tuple[Notice, ...]]:
    """Return ``given`` by the new names, with a notice for each old one.

    A name with ``None``, or a new one with ``False``, is not given: it neither
    excludes the other name nor takes the place of its value, in either order.
    """
    named: dict[str, Any] = {}
    notices: list[Notice] = []
    bounds: dict[str, object] = {}
    for name, value in given.items():
        if name not in old:
            if value is None or value is False:
                named.setdefault(name, value)
            else:
                named[name] = value
            continue
        new = old[name]
        notices.append(old_name(name, " / ".join(new)))
        if value is None:
            continue
        for other in new:
            beside = given.get(other)
            if beside is not None and beside is not False:
                raise ValidationError(
                    message("renames.both_names", old=name, new=other),
                    options=(name, other),
                    reason="exclusive_options",
                )
        if name in _YEAR_BOUNDS:
            bounds[name] = value
        elif name != _UPDATE:
            named[new[0]] = value
        elif value in _UPDATE_MODES:
            named[value] = True
        else:
            raise ValidationError(
                message(
                    "commands.value_not_allowed",
                    name=name,
                    value=value,
                    allowed=", ".join(_UPDATE_MODES),
                ),
                option=name,
                allowed=list(_UPDATE_MODES),
            )
    if bounds:
        named["years"] = years_text(*(bounds.get(name) for name in _YEAR_BOUNDS))
    return named, tuple(notices)


def renamed_options(
    command: _Command, options: Mapping[str, Any]
) -> tuple[Mapping[str, Any], tuple[Notice, ...]]:
    """Return the options of a call by their names now, and the notices of old ones.

    Parameters
    ----------
    command : Command
        The declaration of the command.
    options : Mapping
        The options by name, in the JSON form; anything else is returned as it is (the
        check of the call refuses it).

    Raises
    ------
    ValidationError
        An old name beside the one that replaces it (``exclusive_options``), or a value
        of ``update`` that is no mode.
    """
    if not isinstance(options, Mapping):
        return options, ()
    old = _old_options_of(command.id, frozenset(p.name for p in command.params))
    if old.keys().isdisjoint(options):
        return options, ()
    return _renamed(old, options)


def old_keywords[F: Callable[..., Any]](*names: str) -> Callable[[F], F]:
    """Let a library function take the old names of the options ``names``.

    A call with one works as with the new name and warns with ``DeprecationWarning``.
    """
    old = old_options(frozenset(names))

    def decorate(function: F) -> F:
        @functools.wraps(function)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if not old.keys().isdisjoint(kwargs):
                kwargs, notices = _renamed(old, kwargs)
                for notice in notices:
                    warnings.warn(notice.message, DeprecationWarning, stacklevel=2)
            return function(*args, **kwargs)

        return cast(F, wrapper)

    return decorate


# --- the command line ----------------------------------------------------------------


def _old_flags(command: _Command) -> dict[str, tuple[str, ...]]:
    """Return the old flags of a command, each with the flags that replace it."""
    names = frozenset(param.name for param in command.params)
    flags = {
        cli_flag(old): tuple(cli_flag(name) for name in new)
        for old, new in _old_options_of(command.id, names).items()
        if old != _UPDATE  # it never had a flag
    }
    if command.id == "elevation availability":
        flags["--details"] = ("--verbose",)
    for short, (name, groups) in _SHORT_FLAGS.items():
        if name in names and (not groups or command.group in groups):
            flags[short] = (cli_flag(name),)
    return flags


def old_names_of(command: _Command) -> tuple[tuple[str, str], ...]:
    """Return the old names a command still takes, each with the new one, as typed."""
    commands = [(old, new) for old, new in OLD_COMMANDS.items() if new == command.id]
    return (
        *commands,
        *((old, new[0]) for old, new in _old_flags(command).items()),
    )


def _command_at(
    argv: Sequence[str], commands: Mapping[str, _Command]
) -> tuple[int, str, tuple[Notice, ...]] | None:
    """Return where a line names its command, its id now and the notice of an old id."""
    for index in range(len(argv) - 1):
        name, notices = new_command(f"{argv[index]} {argv[index + 1]}")
        if name in commands:
            return index, name, notices
    return None


def _split(token: str, flags: Mapping[str, Any]) -> tuple[str, str | None]:
    """Split ``--flag=value``, ``-f=value`` and ``-fvalue``; the value may follow."""
    flag, joined, value = token.partition("=")
    if joined and flag in flags:
        return flag, value
    if token[:2] in flags and len(token) > 2:
        return token[:2], token[2:]
    return token, None


def renamed_line(
    argv: Sequence[str], commands: Mapping[str, _Command]
) -> tuple[list[str], tuple[Notice, ...]]:
    """Return the words of a command line by the names now, and the notices.

    ``commands`` are the declared commands by id. A line that names none of them, and
    a word that is no old name, stay as they are. A ``--bbox`` without ``--crs`` and the
    sheet code of ``sheet parse`` without ``--sheet`` are old forms too: the line gets
    the flag, for the same time.
    """
    found = _command_at(argv, commands)
    if found is None:
        return list(argv), ()
    index, name, renamed = found
    command = commands[name]
    names = {param.name for param in command.params}
    flags = _old_flags(command)
    line = [*argv[:index], *name.split()]
    notices = dict.fromkeys(renamed)
    bounds: dict[str, str] = {}
    years_at = 0
    words = list(reversed(argv[index + 2 :]))
    while words:
        word = words.pop()
        flag, value = _split(word, flags)
        version = flag == "--version" and value is None  # it may ask for the program's
        if flag not in flags or (version and (not words or words[-1][:1] == "-")):
            line.append(word)
            continue
        new = flags[flag][0]
        notices[old_name(flag, new)] = None
        if new != "--years":
            line.append(new if value is None else f"{new}={value}")
            continue
        value = (words.pop() if words else None) if value is None else value
        if value is None:
            line.append(new)  # the parser says that a value is missing
            continue
        if not bounds:
            years_at = len(line)
        bounds[flag] = value
    if bounds:
        low, high = (bounds.get(cli_flag(bound)) for bound in _YEAR_BOUNDS)
        line.insert(years_at, f"--years={years_text(low, high)}")
    if name == _PARSE and not _has(line, "--sheet"):
        kinds = {cli_flag(param.name): param.kind for param in command.params}
        at = _bare_word(line, index + 2, kinds)
        if at is not None:
            line.insert(at, "--sheet")
            notices[
                Notice(
                    "warning",
                    DEPRECATED,
                    message("renames.sheet_without_flag", release=REMOVED_IN),
                )
            ] = None
    if "crs" in names and _has(line, "--bbox") and not _has(line, "--crs"):
        line.append(f"--crs={_OLD_CRS}")
        notices[
            Notice(
                "warning",
                DEPRECATED,
                message("renames.bbox_without_crs", crs=_OLD_CRS, release=REMOVED_IN),
            )
        ] = None
    return line, tuple(notices)


def _bare_word(line: Sequence[str], start: int, kinds: Mapping[str, str]) -> int | None:
    """Return where the first word that is no flag and no value of one stands."""
    value = False
    for index in range(start, len(line)):
        word = line[index]
        if value:
            value = False
        elif word.startswith("-"):
            value = "=" not in word and kinds.get(word, "flag") != "flag"
        else:
            return index
    return None


def _has(line: Sequence[str], flag: str) -> bool:
    return any(word == flag or word.startswith(f"{flag}=") for word in line)
