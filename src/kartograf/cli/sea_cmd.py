"""``sea download``: flags -> ``download_sea``/``check_sea`` (ADR-037, ADR-067).

The CLI only translates: ``library_arguments`` turns the flags into library arguments
(from the declaration of the command in the catalog), ``cmd_sea_download`` runs the
plan file cycle and prints the status line of the file, as the collection groups do.
Every data decision is in ``kartograf.download.sea``.
"""

import argparse

from kartograf.cli._args import library_arguments, target_arguments
from kartograf.cli.collection_cmd import _print_collection
from kartograf.cli.download_cmd import (
    _plan_context,
    _present,
    _report_plan,
    _update_mode,
    notice_printer,
    run_with_plan_file,
)
from kartograf.download.sea import check_sea, download_sea


def cmd_sea_download(args: argparse.Namespace) -> int:
    """Run ``sea download``: the plan file cycle around one library call."""
    return run_with_plan_file(args, _sea_download)


def _sea_download(args: argparse.Namespace) -> int:
    arguments = {**library_arguments(args), **target_arguments(args)}
    on_notice = notice_printer(args)
    if args.check:
        return _report_plan(
            args,
            check_sea(
                **arguments, force=getattr(args, "force", False), on_notice=on_notice
            ),
        )
    update = _update_mode(args)
    report = download_sea(
        **arguments,
        upgrade=args.upgrade,
        force=args.force,
        plan=_plan_context(args).loaded,
        on_notice=on_notice,
    )
    return _present(args, report, lambda: _print_collection(args, report, None, update))
