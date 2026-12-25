"""
``kartograf cache`` command group (stats, clear, path).

The commands are the library functions ``get_cache_info``, ``clear_cache`` and
``get_cache_path``: the text is rendered from their document
(``kartograf-cache/1``) and with ``--json`` the CLI prints that document. A cache
that cannot be used is the ``CacheError`` of the library (``main`` reports it,
exit code 1); ``path`` does not open the database, so it works then, too.
"""

import argparse
import sys

from kartograf.cache_info import (
    CacheEntries,
    CacheInfo,
    clear_cache,
    get_cache_info,
    get_cache_path,
)
from kartograf.cli._json import command_id, emit_result, wants_json
from kartograf.cli._language import localized
from kartograf.exceptions import ValidationError
from kartograf.messages import message


def _print_stats(info: CacheInfo) -> None:
    """Print the statistics of the cache.

    A database that does not exist yet has none.
    """
    entries = info.entries or CacheEntries(0, 0, 0, 0, 0, 0)
    print(localized(message("cli.stats_header")))
    print(localized(message("cli.stats_records", records=entries.records)))
    print(localized(message("cli.stats_campaigns", campaigns=entries.campaigns)))
    print(localized(message("cli.stats_teryt", teryt=entries.teryt)))
    print(localized(message("cli.stats_sheets", sheets=entries.sheets)))
    print(localized(message("cli.stats_index_areas", index_areas=entries.index_areas)))
    print(localized(message("cli.stats_atom_feeds", atom_feeds=entries.atom_feeds)))
    db_size_kb = (info.size_bytes or 0) / 1024
    if not info.exists:
        print(localized(message("cli.stats_size_no_file")))
    elif db_size_kb < 1024:
        print(localized(message("cli.stats_size_kb", db_size_kb=db_size_kb)))
    else:
        print(localized(message("cli.stats_size_mb", size_mb=db_size_kb / 1024)))
    print(localized(message("cli.stats_db_path", path=info.path)))


def _agreed(args: argparse.Namespace) -> bool:
    """Ask the person at the terminal; without one ``--yes`` is needed (AGI-3.6)."""
    if wants_json(args) or not sys.stdin.isatty():
        raise ValidationError(
            message("cli.clear_needs_yes"), option="yes", reason="missing_option"
        )
    question = message("cli.clear_question", path=get_cache_path().path)
    try:
        answer = input(f"{localized(question)} ")
    except EOFError:  # Ctrl-D: no answer is a no
        print()
        return False
    return answer.strip().lower() in ("y", "yes", "t", "tak")


def cmd_cache(args: argparse.Namespace, action: str) -> int:
    """
    Execute a cache management command.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed command-line arguments
    action : {"stats", "clear", "path"}
        The command: ``get_cache_info``, ``clear_cache`` or ``get_cache_path``.

    Returns
    -------
    int
        Exit code (0 for success; an unusable cache is the ``CacheError`` that
        ``main`` reports, except for ``path``, which never opens the database).
    """
    if action == "path":
        info = get_cache_path()
        if wants_json(args):
            return emit_result(command_id(args), info)
        print(info.path)
        return 0
    check = action == "clear" and args.check
    if action == "clear" and not check and not args.yes and not _agreed(args):
        return 0
    info = clear_cache() if action == "clear" and not check else get_cache_info()
    if wants_json(args):
        return emit_result(command_id(args), info, check=check)
    if check:
        records = 0 if info.entries is None else info.entries.records
        print(localized(message("cli.clear_check", records=records, path=info.path)))
        return 0
    if action == "clear":
        if info.removed_unreadable:
            print(localized(message("cli.clear_removed_unreadable", path=info.path)))
        elif not info.exists:
            print(localized(message("cli.clear_cache_empty", path=info.path)))
        else:
            print(localized(message("cli.clear_done")))
    else:
        _print_stats(info)
    return 0
