"""
The CLI parser built from the declarations of the catalog (spec 8.2, ADR-039).

``build_parser`` turns ``Command`` and ``Group`` declarations into the argparse
tree of ``kartograf``: one parser per group and per command, one flag per
parameter with a CLI form, sections and examples of ``--help`` from the
declarations. Flags are never ``required`` - the library reports a missing
value in its own words (rule Z1).

``usage_errors=True`` makes every parser raise ``UsageError`` instead of printing
``usage:`` and exiting with 2 (``parse_command``, the ``--json`` mode of the
CLI). The module needs only the standard library, the library's exceptions and
the declarations (and ``kartograf.error_report`` when a usage error ends the
process, which prints the error document). The texts of the parser are catalog
messages in the language of the line (``_text``).

``parsed_options`` is the way back: the flags of a parsed line, read by the
declarations, as the JSON form of the options (what ``parse_command`` returns and
what the handlers of the CLI convert to library arguments).
"""

import argparse
import re
import sys
from collections.abc import Callable, Iterable, Sequence
from typing import Any, NoReturn, cast

from kartograf._version import build_version
from kartograf.catalog.formatting import example_command_line
from kartograf.catalog.kinds import (
    layer_codes,
    parse_bbox_arg,
    parse_json_object,
    parse_per_country,
)
from kartograf.catalog.shared import GENERAL
from kartograf.catalog.spec import Command, Group, Param, resolve, sorted_groups
from kartograf.exceptions import UsageError, ValidationError
from kartograf.messages import DEFAULT_LANG, Lang, Message, localize, message, reason
from kartograf.renames import REMOVED_IN, old_names_of

_NORMALIZERS: dict[str, Callable[[str], str]] = {
    "lower": str.lower,
    "upper": str.upper,
    "strip": str.strip,
}


class _HelpFormatter(argparse.HelpFormatter):
    """Help text wrapped by paragraph (a line break starts a new one).

    Lines indented by two spaces - the commands of an ``epilog`` with examples - stay as
    written, so an example can be copied whole.
    """

    def _fill_text(self, text: str, width: int, indent: str) -> str:
        lines = []
        for line in text.split("\n"):
            if line.startswith("  "):
                lines.append(indent + line)
            else:
                lines.append(super()._fill_text(line, width, indent))
        return "\n".join(lines)

    lang: Lang = DEFAULT_LANG

    def add_usage(
        self, usage: Any, actions: Any, groups: Any, prefix: str | None = None
    ) -> None:
        if prefix is None:
            prefix = localize(message("catalog.usage_prefix"), self.lang) + " "
        super().add_usage(usage, actions, groups, prefix)


class _Parser(argparse.ArgumentParser):
    """``ArgumentParser`` without prefix abbreviations of long flags.

    A command line keeps its meaning when a group gains a flag (``--out`` is never read
    as ``--root``, ``--lay`` is no ambiguous prefix). Every subparser of the CLI is of
    this class (``add_subparsers`` uses the class of its parser) and formats its help
    with ``_HelpFormatter`` (examples in ``epilog``).

    ``usage_errors``: an error raises ``UsageError`` (the argparse message, and the
    id of the command whose parser found it) instead of printing the usage and
    exiting with 2. Otherwise the usage and the message are printed as argparse does
    (a catalog message in ``lang``) and the compact error document
    ``kartograf-error/1``, in English, follows as the last line of stderr (AGI-3.3)
    before the exit.
    """

    def __init__(
        self,
        *args: Any,
        usage_errors: bool = False,
        given_only: bool = False,
        lang: Lang = DEFAULT_LANG,
        **kwargs: Any,
    ) -> None:
        kwargs.setdefault("allow_abbrev", False)
        kwargs.setdefault("formatter_class", _HelpFormatter)
        kwargs["add_help"] = False  # added below, in the language of the parser
        super().__init__(*args, **kwargs)
        self.usage_errors = usage_errors
        self.given_only = given_only
        self.lang = lang
        self._optionals.title = _text(message("catalog.section_options"), lang)
        self.general = self.add_argument_group(
            _text(message("catalog.section_general"), lang)
        )
        self.general.add_argument(
            "--help",
            "-h",
            action="help",
            default=argparse.SUPPRESS,
            help=_text(message("catalog.help_help"), lang),
        )
        self.general.add_argument(
            "--version",
            "-V",
            action=_LazyVersionAction,
            help=_text(message("catalog.version_help"), lang),
        )

    def _get_formatter(self, *args: Any, **kwargs: Any) -> argparse.HelpFormatter:
        formatter = super()._get_formatter(*args, **kwargs)
        if isinstance(formatter, _HelpFormatter):
            formatter.lang = self.lang
        return formatter

    def refuse_exit(self) -> None:
        """Refuse a flag that prints and exits in a line read as a call.

        Only the CLI may print and end the process: a server and the library read the
        lines of others (``given_only``).
        """
        if self.given_only:
            self.fail(
                UsageError(
                    message("commands.help_version_not_a_call"),
                    command=self.get_default("_command_id"),
                )
            )

    def print_help(self, file: Any = None) -> None:
        """Print the help, but not of a line read as a call (``refuse_exit``)."""
        self.refuse_exit()
        super().print_help(file)

    def _check_value(self, action: argparse.Action, value: Any) -> None:
        """Refuse a command or a value outside the choices, with its reason."""
        if action.choices is None or value in action.choices:
            return
        choices = [str(choice) for choice in action.choices]
        if isinstance(action, argparse._SubParsersAction):
            text = message(
                "catalog.unknown_command_line",
                command=f"{self.prog.partition(' ')[2]} {value}".strip(),
                commands=", ".join(choices),
            )
            self.fail(UsageError(text, reason="unknown_command"))
        flag = action.option_strings[0]
        self.fail(
            UsageError(
                message(
                    "catalog.value_not_allowed",
                    flag=flag,
                    value=value,
                    allowed=", ".join(choices),
                ),
                command=self.get_default("_command_id"),
                option=getattr(action, "option", None),
                flag=flag,
                allowed=choices,
                reason="not_allowed",
            )
        )

    def _get_value(self, action: argparse.Action, arg_string: str) -> Any:
        """Convert the text of a value; one of another type is a usage error."""
        try:
            return super()._get_value(action, arg_string)
        except argparse.ArgumentError:
            flag = action.option_strings[0]
            self.fail(
                UsageError(
                    message("catalog.value_not_integer", flag=flag, value=arg_string),
                    command=self.get_default("_command_id"),
                    option=getattr(action, "option", None),
                    flag=flag,
                    reason="wrong_type",
                )
            )

    def error(self, message: str) -> NoReturn:
        # only the parser of a command knows its id: a group or the root parser
        # has none, and the error is not about one command
        self.fail(_argparse_error(message, self.get_default("_command_id")))

    def fail(self, error: UsageError) -> NoReturn:
        """Raise ``error`` (``usage_errors``), else print it like argparse and exit 2.

        ``error`` is the usage error of this parser's line; the printed usage is this
        parser's and the error document ends stderr.
        """
        if self.usage_errors:
            raise error
        try:
            super().error(_text(reason(error), self.lang))
        except SystemExit:
            from kartograf.error_report import error_line, error_report

            print(error_line(error_report(error)), file=sys.stderr, flush=True)
            raise


_GIVEN = "_kartograf_given_flags"
"""Attribute of a parsed namespace with the flags the line wrote (``_Value``).

``parse_command_line`` removes it, as argparse removes its own bookkeeping."""


def _argparse_error(text: str, command: str | None) -> UsageError:
    """Return the usage error of a text argparse wrote, as a catalog message."""
    if found := re.fullmatch(r"argument (\S+): expected one argument", text):
        flag = found[1].partition("/")[0]
        return UsageError(
            message("catalog.value_missing", flag=flag), command=command, flag=flag
        )
    if found := re.fullmatch(r"argument (\S+): not allowed with argument (\S+)", text):
        flag, other = (name.partition("/")[0] for name in found.groups())
        return UsageError(
            message("catalog.flags_exclusive", flag=flag, other=other),
            command=command,
            flag=flag,
            reason="exclusive_options",
        )
    return UsageError(text, command=command)


class _Value(argparse.Action):
    """Store the one value of a flag; the flag given again is a usage error (AGI-3.12).

    argparse's ``store`` keeps the last value of a repeated flag and drops the others
    without a word: ``--sheet A --sheet B`` planned the sheet B alone and exited 0
    (scenario test of 2026-11-15, E5a-01). ``option`` is the name of the parameter,
    which the error names beside the flag.
    """

    def __init__(
        self,
        option_strings: Sequence[str],
        dest: str,
        *,
        option: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(option_strings, dest, **kwargs)
        self.option = option

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[Any] | None,
        option_string: str | None = None,
    ) -> None:
        given: frozenset[str] = getattr(namespace, _GIVEN, frozenset())
        if self.dest in given:
            flag = self.option_strings[0]
            cast(_Parser, parser).fail(
                UsageError(
                    message("catalog.repeated_option", flag=flag),
                    command=parser.get_default("_command_id"),
                    option=self.option,
                    flag=flag,
                    hint=message("catalog.repeated_option_hint", flag=flag),
                    reason="repeated_option",
                )
            )
        setattr(namespace, _GIVEN, given | {self.dest})
        setattr(namespace, self.dest, values)


class _List(_Value):
    """Collect the values of a flag: joined by commas, the flag again, or both."""

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[Any] | None,
        option_string: str | None = None,
    ) -> None:
        given: frozenset[str] = getattr(namespace, _GIVEN, frozenset())
        before = getattr(namespace, self.dest) if self.dest in given else []
        setattr(namespace, _GIVEN, given | {self.dest})
        setattr(namespace, self.dest, [*before, *(values or ())])


class _Switch(argparse.Action):
    """Turn a flag on, or off by its pair ``--no-x`` (AGI-3.11)."""

    def __init__(
        self, option_strings: Sequence[str], dest: str, *, on: str, **kwargs: Any
    ) -> None:
        super().__init__(option_strings, dest, nargs=0, **kwargs)
        self.on = on

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[Any] | None,
        option_string: str | None = None,
    ) -> None:
        setattr(namespace, self.dest, option_string in (self.on, self.on[1:3]))


# The flags without a ``--no-x``: they ask for another kind of run, or are those that
# every tool has (AGI-3.4, AGI-3.10).
_UNPAIRED: frozenset[str] = frozenset(
    {"check", "force", "json", "quiet", "verbose", "yes"}
)


class _LazyVersionAction(argparse.Action):
    """``--version`` resolving the build identifier only when requested."""

    def __init__(
        self,
        option_strings: Sequence[str],
        dest: str = argparse.SUPPRESS,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            option_strings, dest=dest, default=argparse.SUPPRESS, nargs=0, **kwargs
        )

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[Any] | None,
        option_string: str | None = None,
    ) -> NoReturn:
        cast(_Parser, parser).refuse_exit()
        sys.stdout.write(f"{parser.prog.partition(' ')[0]} {build_version()}\n")
        parser.exit()


# Commands removed in 0.8.0 (ADR-039): an input error naming the new command,
# never a working alias.
_REMOVED_COMMANDS = {
    "download": message("catalog.removed_download_replacement"),
    "soilgrids": message("catalog.removed_soilgrids_replacement"),
}


def _product_value(argv: Sequence[str]) -> str | None:
    """Return the ``--product`` value of a command line.

    Also the 0.7.x ``--source``/``-s`` value (``None`` if absent).
    """
    for i, arg in enumerate(argv):
        flag, eq, value = arg.partition("=")
        if eq and flag in ("--product", "--source"):
            return value
        if arg in ("--product", "--source", "-s") and i + 1 < len(argv):
            return argv[i + 1]
    return None


def removed_command_error(argv: Sequence[str]) -> Message | None:
    """Error text for a command line of a command removed in 0.8.0.

    ``kartograf download``, ``kartograf soilgrids ...`` and ``kartograf
    landcover ... --product soilgrids`` (also the 0.7.x ``--source
    soilgrids``) name their replacement; ``None`` for every other command
    line (argparse handles it).
    """
    if not argv:
        return None
    command = argv[0]
    if command in _REMOVED_COMMANDS:
        return message(
            "catalog.removed_command",
            command=command,
            replacement=_REMOVED_COMMANDS[command],
        )
    if command == "landcover" and _product_value(argv[1:]) == "soilgrids":
        return message("catalog.soilgrids_moved")
    return None


# ``--bbox -447000,...``: argparse takes a value starting with "-" after a
# space for a flag; four comma-separated numbers are always a --bbox value.
_BBOX_VALUE = re.compile(r"-?[0-9]+(\.[0-9]+)?(,-?[0-9]+(\.[0-9]+)?){3}")
# Usual mix-ups of a command with a flag of another group (or a flag removed
# in 0.8.0): the hint replaces the list of the commands having the flag.
_LANDCOVER_PRODUCT_HINT = message("catalog.hint_landcover_product")
_UNKNOWN_HINTS = {
    **{
        (f"kartograf landcover {command}", flag): _LANDCOVER_PRODUCT_HINT
        for command in ("download", "list-layers")
        for flag in ("--source", "-s")
    },
    ("kartograf landcover download", "--country"): message(
        "catalog.hint_landcover_country"
    ),
    ("kartograf soil download", "--product"): message("catalog.hint_soil_product"),
    ("kartograf soil hsg", "--stats"): message("catalog.hint_hsg_stats"),
    ("kartograf hydro download", "--sheet"): message("catalog.hint_hydro_sheet"),
}


def _join_bbox_values(argv: Sequence[str]) -> list[str]:
    """Join ``--bbox -447000,...`` into ``--bbox=-447000,...``.

    This is for negative coordinates (e.g. S-JTSK) after a space.
    """
    joined: list[str] = []
    i = 0
    while i < len(argv):
        if (
            argv[i] == "--bbox"
            and i + 1 < len(argv)
            and _BBOX_VALUE.fullmatch(argv[i + 1])
        ):
            joined.append(f"--bbox={argv[i + 1]}")
            i += 2
            continue
        joined.append(argv[i])
        i += 1
    return joined


def _subparsers(
    parser: argparse.ArgumentParser,
) -> "argparse._SubParsersAction[argparse.ArgumentParser] | None":
    return next(
        (a for a in parser._actions if isinstance(a, argparse._SubParsersAction)),
        None,
    )


def _command_parser(
    root: argparse.ArgumentParser, parsed: argparse.Namespace
) -> argparse.ArgumentParser:
    """Return the parser of the command of a parsed line.

    For ``kartograf elevation download`` it is that command's parser; a line without a
    command gives the group or the root parser.
    """
    current = root
    group = getattr(parsed, "command", None)
    names = (group, getattr(parsed, f"{group}_command", None) if group else None)
    for name in names:
        action = _subparsers(current)
        if name is None or action is None or name not in action.choices:
            break
        current = action.choices[name]
    return current


def _flag_owners(root: argparse.ArgumentParser, flag: str) -> str:
    """Return the commands having ``flag``.

    The text is like ``boundaries, cadastre download; soil hsg``.
    """
    by_command: dict[str, list[str]] = {}
    top = _subparsers(root)
    assert top is not None
    for group, group_parser in top.choices.items():
        commands = _subparsers(group_parser)
        parsers = (
            commands.choices.items() if commands is not None else [("", group_parser)]
        )
        for command, command_parser in parsers:
            if flag in command_parser._option_string_actions:
                by_command.setdefault(command, []).append(group)
    return "; ".join(
        f"{', '.join(groups)} {command}".strip()
        for command, groups in by_command.items()
    )


def _unknown(
    root: argparse.ArgumentParser, command: argparse.ArgumentParser, extras: list[str]
) -> UsageError:
    """Return the input error of arguments a command does not have."""
    first = extras[0]
    flag = first.partition("=")[0]
    named = command.get_default("_command_id")
    if not flag.startswith("-"):
        return UsageError(
            message("catalog.unknown_argument", argument=first, prog=command.prog),
            command=named,
            flag=first,
            reason="unknown_option",
        )
    hint = _UNKNOWN_HINTS.get((command.prog, flag))
    if hint is None:
        owners = _flag_owners(root, flag)
        hint = message("catalog.hint_owners", owners=owners) if owners else None
    text = (
        message("catalog.unknown_option", flag=flag, prog=command.prog)
        if hint is None
        else message(
            "catalog.unknown_option_hint", flag=flag, hint=hint, prog=command.prog
        )
    )
    return UsageError(text, command=named, flag=flag, reason="unknown_option")


def _refuse_version_value(root: argparse.ArgumentParser, line: Sequence[str]) -> None:
    """Refuse a command with ``--version`` and a value: a release is ``--release``.

    ``--version`` alone would print the program's version and end with 0, as if the
    command had run.
    """
    for index, flag in enumerate(line[:-1]):
        if index < 2 or flag not in ("--version", "-V") or line[index + 1][:1] == "-":
            continue
        group, name = line[:2]
        place = argparse.Namespace(**{"command": group, f"{group}_command": name})
        command = cast(_Parser, _command_parser(root, place))
        if (named := command.get_default("_command_id")) is None:
            return  # no such command: the parser says so
        release = "--release" in command._option_string_actions
        hint = message("catalog.hint_release" if release else "catalog.hint_version")
        command.fail(
            UsageError(
                message(
                    "catalog.unknown_option_hint",
                    flag=f"{flag} {line[index + 1]}",
                    hint=hint,
                    prog=command.prog,
                ),
                command=named,
                flag=flag,
                reason="unknown_option",
            )
        )


def _general_last(argv: Sequence[str]) -> list[str]:
    """Move the flags before the command behind it: they work in both places.

    A command has every general flag (AGI-3.10), so ``--json sheet find`` is ``sheet
    find --json``. A line with another flag before its command stays as it is: what
    follows that flag may be its value, no command.
    """
    general = {"--help", "-h", "--version", "-V"}
    general.update(name for p in GENERAL for name in (p.cli_flag, p.short) if name)
    words: list[str] = []
    flags: list[str] = []
    rest = iter(argv)
    for token in rest:
        if not token.startswith("-"):
            words.append(token)
            if len(words) == 2:  # the group and the command
                break
            continue
        if token.partition("=")[0] not in general:
            return list(argv)
        flags.append(token)
        if token == "--lang" and (value := next(rest, None)) is not None:
            flags.append(value)
    return [*words, *flags, *rest]


def parse_command_line(
    parser: argparse.ArgumentParser, argv: Sequence[str]
) -> argparse.Namespace:
    """Run ``parser.parse_args(argv)`` with readable input errors.

    An error exits with code 2, or raises ``UsageError`` for a parser built with
    ``usage_errors``; ``reason`` says which mistake it is and ``flag`` names the flag
    (AGI-3.3).

    A general flag may stand before the group too. ``--bbox`` with negative
    coordinates after a space is joined with its
    value; an unknown flag is reported by the parser of the command (its
    usage) with the commands that have it, or a hint for the usual mix-ups
    (``landcover download --product``, ``soil download --product``, ...); a flag of
    one value given twice is refused with its parameter (``_Value``).
    """
    line = _general_last(argv)
    _refuse_version_value(parser, line)
    parsed, extras = parser.parse_known_args(_join_bbox_values(line))
    command = cast(_Parser, _command_parser(parser, parsed))
    if extras:
        command.fail(_unknown(parser, command, extras))
    vars(parsed).pop(_GIVEN, None)
    if getattr(parsed, "verbose", False) and getattr(parsed, "quiet", False):
        command.fail(
            UsageError(
                message("catalog.flags_exclusive", flag="--verbose", other="--quiet"),
                command=command.get_default("_command_id"),
                flag="--verbose",
                reason="exclusive_options",
            )
        )
    for action in command._actions:
        low, high = getattr(action, "bounds", (None, None))
        value = getattr(parsed, action.dest, None)
        if value is None or (low is None and high is None):
            continue
        if (low is not None and value < low) or (high is not None and value > high):
            _out_of_range(command, action, value, low, high)
    return parsed


def _out_of_range(
    command: _Parser,
    action: argparse.Action,
    value: int,
    low: int | None,
    high: int | None,
) -> NoReturn:
    """Refuse a whole number outside the bounds of its parameter."""
    flag = action.option_strings[0]
    text = (
        message("commands.value_at_least", name=flag, limit=low)
        if low is not None and value < low
        else message("commands.value_at_most", name=flag, limit=high)
    )
    command.fail(
        UsageError(
            text,
            command=command.get_default("_command_id"),
            option=getattr(action, "option", None),
            flag=flag,
            reason="out_of_range",
        )
    )


def _json_value(param: Param, value: object) -> object:
    """Return the JSON form of the text or number a flag was given."""
    if param.kind == "per_country":
        return parse_per_country(str(value), param.cli_flag or param.name)
    if param.kind == "str_list":
        return list(cast(Sequence[str], value))
    if param.kind in ("path", "plan"):
        return str(value)
    if param.kind == "json":
        return parse_json_object(str(value), param.name)
    return value


def parsed_options(
    command: Command, parsed: argparse.Namespace
) -> tuple[dict[str, object], dict[str, object]]:
    """Return the flags of a parsed command line as the JSON form of the options.

    Parameters
    ----------
    command : Command
        The declaration of the parsed command (``parsed._command_id``).
    parsed : argparse.Namespace
        The result of the parser of ``command``. A parameter counts when the
        namespace has a value for it that is not ``None`` and not ``False``: with
        the parser of ``given_only`` that is a flag the line wrote, with the parser
        of the CLI (which has defaults) a flag the line wrote or a default.

    Returns
    -------
    tuple of dict
        ``(options, run)``: the options of the call (``Command.call_options``) and
        the other flags (``--root``, ``--workers``,
        ``--quiet``, ...), by parameter name, in the JSON form: ``--bbox`` is four
        numbers with ``crs``, a per-country value a text or a ``{"pl": ..., "cz":
        ...}`` mapping, a path a text, a list of codes a list.

    Raises
    ------
    ValidationError
        A ``--bbox`` that is not four numbers, a per-country value that is not a
        text or ``pl=..,cz=..`` pairs, or one of ``--bbox`` and ``--crs`` without the
        other (``option="crs"``).
    """
    crs = next((param for param in command.params if param.kind == "crs"), None)
    given_crs = None if crs is None else getattr(parsed, crs.cli_dest, None)
    named = {param.name for param in command.call_options}
    options: dict[str, object] = {}
    run: dict[str, object] = {}
    for param in command.params:
        if param.kind == "crs" or param.cli_flag is None:
            continue
        attribute = param.cli_dest
        value = getattr(parsed, attribute, None)
        if value is None or value is False:
            continue
        if param.kind == "bbox":
            assert crs is not None, f"{command.id}: bbox without crs"
            if given_crs is None:
                raise ValidationError(
                    message(
                        "catalog.bbox_needs_crs", flag=crs.cli_flag, area=param.cli_flag
                    ),
                    option=crs.name,
                    options=(param.name, crs.name),
                )
            box = parse_bbox_arg(str(value), str(given_crs))
            options[param.name] = [box.min_x, box.min_y, box.max_x, box.max_y]
            options[crs.name] = box.crs
            continue
        target = options if param.name in named else run
        target[param.name] = _json_value(param, value)
    if crs is not None and given_crs is not None and crs.name not in options:
        area = next(param for param in command.params if param.kind == "bbox")
        raise ValidationError(
            message("catalog.crs_needs_bbox", flag=crs.cli_flag, area=area.cli_flag),
            option=crs.name,
            options=(area.name, crs.name),
        )
    order = [param.name for param in command.call_options]
    return {name: options[name] for name in order if name in options}, run


def _text(text: str, lang: Lang) -> str:
    """Return a text of the parser in ``lang``, for the terminal."""
    return localize(text, lang)


def _help(text: str, lang: Lang) -> str:
    """Text of an argparse ``help`` in ``lang``: ``%`` starts a format of the parser."""
    return _text(text, lang).replace("%", "%%")


def _epilog(command: Command, lang: Lang) -> str:
    """Return the old names of the command, then ``Examples:`` with a line for each.

    The help formatter keeps the lines unwrapped, ready to copy.
    """
    blocks = []
    if old := old_names_of(command):
        lines = [message("renames.help_header", release=REMOVED_IN)]
        lines += [message("renames.help_line", old=a, new=b) for a, b in old]
        blocks.append("\n".join(_text(line, lang) for line in lines))
    examples = [example_command_line(command, e) for e in command.examples]
    blocks.append(_examples(examples or [f"kartograf {command.id}"], lang))
    return "\n\n".join(blocks)


def _examples(lines: Iterable[str], lang: Lang) -> str:
    """Return the last block of a help: the header and a command line each."""
    header = _text(message("catalog.examples_header"), lang)
    return "\n".join((header, *(f"  {line}" for line in lines)))


def _type(param: Param) -> Callable[[str], Any] | None:
    """Return the argparse ``type`` of a parameter.

    The text of a flag is converted here only when the conversion cannot fail; the rest
    is the library's.
    """
    if param.normalize is not None:
        return _NORMALIZERS[param.normalize]
    if param.kind == "int":
        return int
    if param.kind == "str_list":
        return layer_codes
    return None


def _argument_kwargs(param: Param, given_only: bool, lang: Lang) -> dict[str, Any]:
    """Return the keyword arguments of ``add_argument`` of a parameter.

    With ``given_only`` there is no default, so the namespace has the flags of the line
    only. A sheet flag takes its value once (``_Value``).
    """
    kwargs: dict[str, Any] = {
        "help": _help(resolve(param.description), lang),
        "dest": param.cli_dest,
    }
    if param.kind == "flag":
        kwargs.update(action=_Switch, on=param.cli_flag)
        kwargs["default"] = argparse.SUPPRESS if given_only else bool(param.default)
        return kwargs
    if param.metavar is not None:
        kwargs["metavar"] = _text(param.metavar, lang)
    if given_only:
        kwargs["default"] = argparse.SUPPRESS
    elif param.default is not None:
        kwargs["default"] = param.default
    converter = _type(param)
    if converter is not None:
        kwargs["type"] = converter
    if param.choices and param.allowed is not None:
        kwargs["choices"] = list(resolve(param.allowed))
    kwargs["action"] = _List if param.kind == "str_list" else _Value
    kwargs["option"] = param.name
    return kwargs


def _flags(param: Param, flag: str) -> list[str]:
    """Return the flags of a parameter: the long one, its ``--no-x`` and the short."""
    names = [flag] if param.short is None else [flag, param.short]
    if param.kind != "flag" or param.name in _UNPAIRED:
        return names
    if flag.startswith("--no-"):
        return [f"--{flag.removeprefix('--no-')}", *names]
    return [*names, f"--no-{flag[2:]}"]


def _add_params(
    parser: _Parser, command: Command, given_only: bool, lang: Lang
) -> None:
    """Add the flags of ``command`` in declaration order.

    The sections of ``--help`` in order of first use, the exclusive groups inside them,
    the flags of every command last.
    """
    general = {param.name for param in GENERAL}
    sections: dict[str, argparse._ArgumentGroup] = {}
    exclusive: dict[str, argparse._MutuallyExclusiveGroup] = {}
    for param in command.params:
        flag = param.cli_flag
        if flag is None:
            continue
        container: Any = parser.general if param.name in general else parser
        if param.section is not None:
            title = _text(param.section, lang)
            if title not in sections:
                sections[title] = parser.add_argument_group(title)
            container = sections[title]
        kwargs = _argument_kwargs(param, given_only, lang)
        if param.exclusive is not None:
            if param.exclusive not in exclusive:
                exclusive[param.exclusive] = container.add_mutually_exclusive_group()
            container = exclusive[param.exclusive]
        action = container.add_argument(*_flags(param, flag), **kwargs)
        action.bounds = (param.minimum, param.maximum)
        action.unit = param.unit  # what the snapshot of the CLI reads
    parser._action_groups.sort(key=lambda group: group is parser.general)


def _group_epilog(commands: Sequence[Command], group: Group, lang: Lang) -> str:
    """Return the end of the help of a group: an example of each of its commands."""
    return _examples(
        (
            example_command_line(command, command.examples[0])
            if command.examples
            else f"kartograf {command.id}"
            for command in commands
            if command.group == group.name
        ),
        lang,
    )


def _add_general(parser: _Parser, lang: Lang) -> None:
    """Give a parser above the commands the flags that every command has."""
    for param in GENERAL:
        assert param.cli_flag is not None
        kwargs = _argument_kwargs(param, True, lang)
        parser.general.add_argument(*_flags(param, param.cli_flag), **kwargs)


def _add_command(
    subparsers: "argparse._SubParsersAction[Any]",
    command: Command,
    usage_errors: bool,
    given_only: bool,
    lang: Lang,
) -> None:
    parser = subparsers.add_parser(
        command.name,
        help=_help(command.summary, lang),
        description=_text(resolve(command.description), lang) or None,
        epilog=_epilog(command, lang),
        usage_errors=usage_errors,
        given_only=given_only,
        lang=lang,
    )
    parser.set_defaults(_command_id=command.id)
    _add_params(parser, command, given_only, lang)


def build_parser(
    commands: Sequence[Command],
    groups: Sequence[Group],
    *,
    prog: str = "kartograf",
    usage_errors: bool = False,
    given_only: bool = False,
    lang: Lang = DEFAULT_LANG,
) -> argparse.ArgumentParser:
    """Return the parser of ``kartograf`` for the declared commands.

    Every command belongs to a group, so the root parser holds the groups, by position
    and name. A parsed
    line carries ``_command_id`` (the id of the command parser) or, for a bare group,
    ``_group_parser`` (the group's parser, whose help the caller prints).

    Parameters
    ----------
    commands, groups : sequence
        The declarations (``declared()`` or synthetic ones).
    prog : str
        The program name of the usage lines.
    usage_errors : bool
        Raise ``UsageError`` instead of printing ``usage:`` and exiting.
    given_only : bool
        The flags have no defaults: a parsed line has an attribute for each flag
        that was written and for no other (``parse_command`` tells a flag given
        with its default value from one that was not given). The line is a call:
        ``--help`` and ``--version`` are a usage error, never printed.
    lang : {"en", "pl"}
        The language of the help and of the usage errors a parser prints (the
        error document stays English); English for the API.
    """
    parser = _Parser(
        prog=prog,
        description=_text(message("catalog.parser_description"), lang),
        epilog=_text(message("catalog.parser_epilog"), lang),
        usage_errors=usage_errors,
        given_only=given_only,
        lang=lang,
    )
    _add_general(parser, lang)
    subparsers = parser.add_subparsers(
        dest="command", help=_text(message("catalog.commands_help"), lang)
    )
    for group in sorted_groups(groups):
        group_parser = subparsers.add_parser(
            group.name,
            help=_help(group.summary, lang),
            description=_text(group.description, lang),
            epilog=_group_epilog(commands, group, lang),
            usage_errors=usage_errors,
            given_only=given_only,
            lang=lang,
        )
        _add_general(group_parser, lang)
        group_parser.set_defaults(_group_parser=group_parser)
        group_commands = group_parser.add_subparsers(
            dest=f"{group.name}_command",
            title=_text(message("catalog.commands_title"), lang),
            metavar=_text(message("catalog.metavar_command"), lang),
        )
        for command in commands:
            if command.group == group.name:
                _add_command(group_commands, command, usage_errors, given_only, lang)
    return parser
