"""
``kartograf store``: the read access to the store as text or documents.

The commands are the library functions ``describe_store``, ``list_store_entries`` and
``read_store_sidecar`` (ADR-045): nothing is written, no network is used and no data
file is opened. The text is rendered from their documents
(``kartograf-store-overview/1``, ``kartograf-store-entries/1``,
``kartograf-store-sidecar/1``); with ``--json`` the CLI prints the document. A store
directory that cannot be listed is the ``OSError`` of the library and a sidecar that
cannot be read its ``InvalidSidecarError``; ``main`` reports them.
"""

import argparse
import json

from kartograf.cli._args import store_dir
from kartograf.cli._json import command_id, emit_result, wants_json
from kartograf.cli._language import localized
from kartograf.cli.download_cmd import notice_printer, plan_line
from kartograf.envelope import exit_code_of
from kartograf.exceptions import ValidationError
from kartograf.marker import check_store, init_store
from kartograf.messages import message
from kartograf.store_documents import (
    StoreEntries,
    StoreOverview,
    StoreSidecar,
    describe_store,
    list_store_entries,
    read_store_sidecar,
)

_NONE = "-"
_OVERVIEW_HEADER = (
    "SEGMENT",
    message("cli.header_product"),
    message("cli.header_country"),
    message("cli.header_key"),
    message("cli.header_name"),
)


def format_overview(overview: StoreOverview) -> str:
    """Return the text of ``kartograf store overview`` from the document.

    A line per segment (the segment, its product, country, ``dataset`` key and name; a
    segment no source produces is marked), or the note that the store is empty.
    """
    if not overview.segments:
        return localized(message("cli.store_empty", root=overview.root))
    header = tuple(localized(cell) for cell in _OVERVIEW_HEADER)
    rows = [
        (
            info.segment,
            info.product or _NONE,
            info.country or _NONE,
            info.dataset_key or _NONE,
            localized(info.name)
            if info.known
            else localized(
                message(
                    "cli.segment_unknown_registry",
                    name=localized(info.name),
                )
            ),
        )
        for info in overview.segments
    ]
    widths = [max(len(row[i]) for row in (header, *rows)) for i in range(len(header))]
    lines = [
        localized(
            message(
                "cli.store_segments_header",
                root=overview.root,
                rows_count=len(rows),
            )
        ),
        *([localized(message("cli.store_replica"))] if overview.replica else []),
        "",
    ]
    for row in (header, *rows):
        cells = (cell.ljust(width) for cell, width in zip(row, widths, strict=True))
        lines.append("  " + "  ".join(cells).rstrip())
    return "\n".join(lines)


def format_entries(listed: StoreEntries) -> str:
    """Return the text of ``kartograf store list`` from the document.

    A header (the segment, the number of entries and whether more followed) and a line
    per entry: its kind, label, the first digits of its SHA-256 and its path; a problem
    names what is wrong with the file. The current version of each file is marked, and a
    link that holds another one.
    """
    more = localized(message("cli.more_entries_suffix")) if listed.truncated else ""
    lines = [
        localized(
            message(
                "cli.segment_entries_header",
                segment=listed.segment,
                entries_count=len(listed.entries),
                limit=listed.limit,
                more=more,
            )
        ),
        "",
    ]
    for entry in listed.entries:
        problem = f"  problem: {localized(entry.problem)}" if entry.problem else ""
        if entry.current:
            problem += localized(message("cli.entry_current"))
        elif entry.kind == "link" and entry.current is False:
            problem += localized(message("cli.entry_stale_link"))
        lines.append(
            f"  {entry.kind:<10} {entry.label or _NONE:<24} "
            f"{entry.sha8 or _NONE:<8}  {entry.path}{problem}"
        )
    return "\n".join(lines)


def format_sidecar(document: StoreSidecar) -> str:
    """Return the text of ``kartograf store sidecar`` from the document.

    The path that was read and the sidecar as it is stored (``raw``, indented).
    """
    raw = json.dumps(document.sidecar.raw, indent=2, ensure_ascii=False)
    return f"Sidecar: {document.path}\n{raw}"


def cmd_store_overview(args: argparse.Namespace) -> int:
    """Print the segments of the store of ``--root`` (``--json``: the document)."""
    overview = describe_store(store_dir(args))
    if wants_json(args):
        return emit_result(command_id(args), overview)
    show = notice_printer(args)
    if show is not None:
        for notice in overview.notices:
            show(notice)
    print(format_overview(overview))
    return 0


def cmd_store_list(args: argparse.Namespace) -> int:
    """Print the first ``--limit`` entries of a segment (``--json``: the document)."""
    listed = list_store_entries(
        store_dir(args), segment=args.segment, units=args.units, limit=args.limit
    )
    if wants_json(args):
        return emit_result(command_id(args), listed)
    print(format_entries(listed))
    return 0


def cmd_store_init(args: argparse.Namespace) -> int:
    """Write the marker of the store of ``--root``; ``--check`` plans it.

    ``--json`` prints the document: the marker, or with ``--check`` the plan.
    """
    if args.check:
        plan = check_store(args.root)
        if wants_json(args):
            return emit_result(command_id(args), plan, check=True)
        for item in plan.items:
            print(plan_line(item))
        return exit_code_of(plan)
    marker = init_store(args.root)
    if wants_json(args):
        return emit_result(command_id(args), marker)
    key = "store.init_written" if marker.created else "store.init_present"
    print(localized(message(key, marker=marker.marker)))
    return 0


def cmd_store_sidecar(args: argparse.Namespace) -> int:
    """Print the sidecar of ``--data-file`` (``--json``: the document)."""
    if not args.data_file:
        raise ValidationError(
            message("cli.data_file_required"),
            option="data_file",
            reason="missing_option",
        )
    document = read_store_sidecar(args.data_file)
    if wants_json(args):
        return emit_result(command_id(args), document)
    print(format_sidecar(document))
    return 0
