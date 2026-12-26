"""
The availability commands: flags -> the report (ADR-037, ADR-041, ADR-077).

``elevation availability`` and ``imagery availability`` = ``check_availability``;
``landcover availability`` and ``models3d availability`` =
``check_unit_availability``, a table of the releases by format.

The CLI only translates the flags (``--bbox`` text, ``--force``) and prints
the ``AvailabilityReport`` per country: PL - a table of the combinations
(newest year first) and the newest complete one; CZ - a table per model and
sheet system with the publication date and size of the files (CUZK publishes
no survey years) and the commands of the complete combinations (at most
``MAX_HINT_LINES`` each); ``--verbose`` lists the partial and missing sheets,
the uncovered area, PL the share of the land in full sheets, each campaign on
its own and the campaigns of the records to download (KD-1/KD-2), and every
command; ``--json`` prints the report as the one
document of stdout (its notices are in it). Notices go to stderr (``Info:``/
``Warning:``) when the library emits them; an error of a source is ``Error:``
with exit code 1, a report without data exits with 0 (it is an answer, not
a failure), a report with a part that could not be checked (``auto``,
``ok=False``) is printed and exits with 1.
"""

import argparse

from kartograf.cli._args import library_arguments
from kartograf.cli._json import command_id, emit_result
from kartograf.cli._language import localized
from kartograf.cli.download_cmd import notice_printer
from kartograf.download.availability import (
    AvailabilityArea,
    AvailabilityCombination,
    AvailabilityReport,
    check_availability,
)
from kartograf.download.data import MAX_HINT_LINES
from kartograf.download.unit_availability import check_unit_availability
from kartograf.envelope import exit_code_of
from kartograf.messages import message
from kartograf.sources.variants import CZ_MODELS, variants

_HEADER = (
    message("cli.header_year"),
    message("cli.header_flight"),
    message("cli.header_crs"),
    message("cli.header_resolution"),
    message("cli.header_heights"),
    "FORMAT",
    message("cli.header_sheets_yes_no"),
    message("cli.header_complete"),
)
_CZ_HEADER = (
    "MODEL",
    message("cli.header_crs"),
    message("cli.header_resolution"),
    message("cli.header_heights"),
    "FORMAT",
    message("cli.header_sheets_present"),
    message("cli.header_published"),
    message("cli.header_size"),
    message("cli.header_complete"),
)
_UNIT_HEADER = (
    message("cli.header_year"),
    "LOD",
    message("cli.header_heights"),
    "FORMAT",
    message("cli.header_units"),
    message("cli.header_published"),
    message("cli.header_size"),
    message("cli.header_complete"),
)
_CZ_DATES = message("cli.cz_dates_note")


def cmd_availability(args: argparse.Namespace) -> int:
    """Print the availability report of the flags (table or ``--json``)."""
    report = check_availability(
        **{"product": None, **library_arguments(args)}, on_notice=notice_printer(args)
    )
    if args.json:
        return emit_result(command_id(args), report)
    _print_tables(report)
    if args.verbose:
        _print_details(report)
    _print_footer(report)
    return exit_code_of(report)


def cmd_unit_availability(args: argparse.Namespace) -> int:
    """Print the report of the unit packages of the flags (table or ``--json``)."""
    report = check_unit_availability(
        **{"product": None, **library_arguments(args)}, on_notice=notice_printer(args)
    )
    if args.json:
        return emit_result(command_id(args), report)
    _print_units(report)
    if args.verbose:
        _print_unit_details(report)
    newest = next((c for c in report.combinations if c.complete), None)
    print()
    if newest is None:
        print(localized(message("cli.no_full_unit_combination")))
    else:
        _print_newest(newest)
    return exit_code_of(report)


def _print_units(report: AvailabilityReport) -> None:
    print(
        localized(
            message(
                "cli.unit_availability_header",
                name=str(report.request["product"]),
                area_text=area_text(report.areas[0].area_m2),
            )
        )
    )
    _print_rows(
        _UNIT_HEADER,
        [
            (
                _edition(c),
                c.lod or "-",
                c.vertical_crs or "-",
                c.format,
                f"{len(c.sheets_full)}/{len(c.sheets_missing)}",
                _span(c.published),
                size_text(c.size_bytes),
                localized(message("cli.yes")) if c.complete else _units_missing(c),
            )
            for c in report.combinations
        ],
    )


def _print_unit_details(report: AvailabilityReport) -> None:
    print()
    print(localized(message("cli.combination_details")))
    for combination in report.combinations:
        print(f"  {_label(combination)}")
        if combination.sheets_missing:
            print(
                localized(
                    message(
                        "cli.units_without_package",
                        count=len(combination.sheets_missing),
                        units=", ".join(combination.sheets_missing),
                    )
                )
            )
        for hint in combination.download_hint:
            print(f"    kartograf {hint}")


def _units_missing(combination: AvailabilityCombination) -> str:
    missing = message(
        "cli.units_missing_count",
        count=len(combination.sheets_missing),
        area_text=area_text(combination.uncovered_m2),
    )
    return localized(message("cli.complete_no_parts", parts=localized(missing)))


def _edition(combination: AvailabilityCombination) -> str:
    """Return the year of a release; the current edition of BDOT10k has none."""
    if combination.year is None:
        return localized(message("cli.current_edition"))
    return str(combination.year)


def _print_newest(newest: AvailabilityCombination) -> None:
    """Print the newest complete combination and its first download commands."""
    print(localized(message("cli.newest_complete_combination", label=_label(newest))))
    hints = newest.download_hint
    for hint in hints[:MAX_HINT_LINES]:
        print(localized(message("cli.download_hint_line", hint=hint)))
    rest = len(hints) - MAX_HINT_LINES
    if rest > 0:
        print(localized(message("cli.remaining_commands_pl", rest=rest)))


def area_text(value_m2: float) -> str:
    """``0,88 ha`` / ``16,00 km2`` - an area with a decimal comma."""
    if value_m2 >= 1_000_000:
        return f"{value_m2 / 1_000_000:.2f}".replace(".", ",") + " km2"
    return f"{value_m2 / 10_000:.2f}".replace(".", ",") + " ha"


def size_text(value: int | None) -> str:
    """``15,9 MB`` - a size with a decimal comma (``-``: unknown)."""
    if value is None:
        return "-"
    for unit, scale in (("GB", 10**9), ("MB", 10**6), ("kB", 10**3)):
        if value >= scale:
            return f"{value / scale:.1f}".replace(".", ",") + f" {unit}"
    return f"{value} B"


def share_text(part_m2: float, whole_m2: float) -> str:
    """Format a share as ``58%``, rounded down.

    An incomplete combination never reads 100%; ``<1%`` is for a non-zero share below
    one per cent.
    """
    if whole_m2 <= 0:
        return "-"
    percent = int(part_m2 * 100 // whole_m2)
    if percent == 0 and part_m2 > 0:
        return "<1%"
    return f"{percent}%"


def _span(dates: tuple[str, str] | None) -> str:
    if dates is None:
        return "-"
    return dates[0] if dates[0] == dates[1] else f"{dates[0]}..{dates[1]}"


def _resolution(combination: AvailabilityCombination) -> str:
    if combination.densities:
        return localized(
            message(
                "cli.points_per_m2",
                densities=", ".join(map(str, combination.densities)),
            )
        )
    return combination.resolution or "-"


def _model(combination: AvailabilityCombination) -> str:
    """``DMP OK``: the CUZK model of a CZ combination (registry variant)."""
    model = next(
        (v.model for v in variants(country="CZ") if v.source == combination.source),
        None,
    )
    if model is not None and model in CZ_MODELS:
        return CZ_MODELS[model][0]
    return combination.source


def _complete(combination: AvailabilityCombination, land_m2: float) -> str:
    """Return the answer of the column, with the tiles a download would refuse."""
    complete = _coverage(combination, land_m2)
    # sheets of heights and images: the hint asks for the sheets the year has
    if combination.product != "laz" or not combination.sheets_other_years:
        return complete
    return localized(
        message(
            "cli.other_years_count",
            complete=complete,
            count=len(combination.sheets_other_years),
        )
    )


def _coverage(combination: AvailabilityCombination, land_m2: float) -> str:
    if combination.complete:
        # no land to cover: "yes" would promise data the area does not need
        return (
            localized(message("cli.yes"))
            if land_m2 > 0
            else localized(message("cli.complete_no_land"))
        )
    parts = []
    if combination.sheets_partial:
        parts.append(
            localized(
                message(
                    "cli.sheets_incomplete_count",
                    count=len(combination.sheets_partial),
                )
            )
        )
    if combination.sheets_missing:
        parts.append(
            localized(
                message(
                    "cli.sheets_missing_file",
                    sheets_missing_count=len(combination.sheets_missing),
                    area_text=area_text(combination.uncovered_m2),
                )
            )
        )
    elif combination.uncovered:
        parts.append(
            localized(
                message(
                    "cli.no_sheets_for_area",
                    area_text=area_text(combination.uncovered_m2),
                )
            )
        )
    return localized(message("cli.complete_no_parts", parts=", ".join(parts)))


def _label(combination: AvailabilityCombination) -> str:
    """Return a combination in one line.

    The text is like ``2025 PL-1992 1m EVRF2007 ASC`` / ``DMP OK S-JTSK 0.5m Bpv TIFF``.
    """
    first = (
        _model(combination) if combination.country == "CZ" else _edition(combination)
    )
    return " ".join(
        part
        for part in (
            first,
            combination.horizontal,
            combination.resolution,
            f"LOD{combination.lod}" if combination.lod is not None else None,
            combination.vertical_crs,
            combination.color,
            combination.format,
        )
        if part
    )


def _of(report: AvailabilityReport, country: str) -> list[AvailabilityCombination]:
    return [c for c in report.combinations if c.country == country]


def _print_rows(header: tuple[str, ...], rows: list[tuple[str, ...]]) -> None:
    header = tuple(localized(cell) for cell in header)
    widths = [max(len(row[i]) for row in (header, *rows)) for i in range(len(header))]
    print()
    for row in (header, *rows):
        cells = (cell.ljust(width) for cell, width in zip(row, widths, strict=True))
        print("  " + "  ".join(cells).rstrip())


def _print_tables(report: AvailabilityReport) -> None:
    for number, area in enumerate(report.areas):
        if number:
            print()
        if area.country == "CZ":
            _print_cz(report, area)
        else:
            _print_pl(report, area)


def _print_pl(report: AvailabilityReport, area: AvailabilityArea) -> None:
    product = str(report.request["product"])
    name = product.upper()
    print(
        localized(
            message(
                "cli.pl_availability_header",
                name=name,
                area_text=area_text(area.area_m2),
                land_text=area_text(area.land_m2),
            )
        )
    )
    found = _of(report, "PL")
    if not found:
        unit = (
            localized(message("cli.unit_tiles"))
            if product == "laz"
            else localized(message("cli.unit_sheets"))
        )
        print(localized(message("cli.pl_no_sheets_found", unit=unit, name=name)))
        return
    images = found[0].color is not None
    _print_rows(
        (*_HEADER[:4], message("cli.header_color"), *_HEADER[5:])
        if images
        else _HEADER,
        [
            (
                str(c.year),
                _span(c.acquisition_dates),
                c.horizontal,
                _resolution(c),
                str(c.color if images else c.vertical_crs),
                c.format,
                f"{len(c.sheets_full)}/{len(c.sheets_partial)}",
                _complete(c, area.land_m2),
            )
            for c in found
        ],
    )


def _print_cz(report: AvailabilityReport, area: AvailabilityArea) -> None:
    name = str(report.request["product"]).upper()
    print(
        localized(
            message(
                "cli.cz_availability_header",
                name=name,
                area_text=area_text(area.area_m2),
            )
        )
    )
    print(localized(_CZ_DATES))
    found = _of(report, "CZ")
    if not found:
        print(localized(message("cli.cz_no_sheets_found", name=name)))
        return
    _print_rows(
        _CZ_HEADER,
        [
            (
                _model(c),
                c.horizontal,
                _resolution(c),
                c.vertical_crs or "-",
                c.format,
                f"{len(c.sheets_full)}/{len(c.sheets_missing)}",
                _span(c.published),
                size_text(c.size_bytes),
                _complete(c, area.land_m2),
            )
            for c in found
        ],
    )


def _print_details(report: AvailabilityReport) -> None:
    if not report.combinations:
        return
    land = {area.country: area.land_m2 for area in report.areas}
    print()
    print(localized(message("cli.combination_details")))
    for combination in report.combinations:
        complete = _complete(combination, land[combination.country])
        print(f"  {_label(combination)}: {complete}")
        if combination.sheets_partial:
            print(
                localized(
                    message(
                        "cli.sheets_partial_list",
                        sheets_partial_count=len(combination.sheets_partial),
                        sheets_partial=", ".join(combination.sheets_partial),
                    )
                )
            )
        if combination.sheets_other_years:
            print(
                localized(
                    message(
                        "cli.sheets_other_years",
                        count=len(combination.sheets_other_years),
                        sheets=", ".join(combination.sheets_other_years),
                    )
                )
            )
        if combination.sheets_missing:
            print(
                localized(
                    message(
                        "cli.sheets_without_file",
                        sheets_missing_count=len(combination.sheets_missing),
                        sheets_missing=", ".join(combination.sheets_missing),
                    )
                )
            )
        elif combination.uncovered:
            print(
                localized(
                    message(
                        "cli.uncovered_land_area",
                        area_text=area_text(combination.uncovered_m2),
                    )
                )
            )
        if combination.country == "PL":
            _print_campaigns(combination, land[combination.country])
        for hint in combination.download_hint:
            print(f"    kartograf {hint}")


def _print_campaigns(combination: AvailabilityCombination, land_m2: float) -> None:
    """KD-1/KD-2 of a PL combination.

    The land in full sheets (incomplete only), each campaign on its own and the
    campaigns of the records the hint downloads.
    """
    if not combination.complete:
        print(
            localized(
                message(
                    "cli.land_in_full_sheets",
                    share_text=share_text(combination.full_m2, land_m2),
                    area_text=area_text(combination.full_m2),
                )
            )
        )
    if combination.campaign_coverage:
        done = localized(message("cli.campaign_complete"))
        coverage = ", ".join(
            f"{c.campaign} ({done if c.complete else share_text(c.full_m2, land_m2)})"
            for c in combination.campaign_coverage
        )
        print(localized(message("cli.campaigns_coverage", coverage=coverage)))
    if combination.sheet_records:
        counts: dict[str, int] = {}
        for record in combination.sheet_records:
            name = record.campaign or localized(message("cli.campaign_no_number"))
            counts[name] = counts.get(name, 0) + 1
        sheets = len({record.sheet for record in combination.sheet_records})
        unit = (
            localized(message("cli.unit_tiles"))
            if combination.product == "laz"
            else localized(message("cli.unit_sheets_short"))
        )
        print(
            localized(
                message(
                    "cli.records_to_download",
                    sheets=sheets,
                    unit=unit,
                    texts=", ".join(
                        f"{name} ({count})" for name, count in sorted(counts.items())
                    ),
                )
            )
        )


def _print_footer(report: AvailabilityReport) -> None:
    if _of(report, "PL"):
        land = next(a.land_m2 for a in report.areas if a.country == "PL")
        _print_pl_footer(_of(report, "PL"), land)
    if _of(report, "CZ"):
        _print_cz_footer(_of(report, "CZ"))


def _print_pl_footer(found: list[AvailabilityCombination], land_m2: float) -> None:
    # what no command downloads (a colour of images, a refused year) is not proposed
    complete = [c for c in found if c.complete]
    newest = next((c for c in complete if c.download_hint), None)
    print()
    if land_m2 <= 0:
        # every combination is complete for lack of land: nothing is proposed
        print(localized(message("cli.no_pl_land")))
        return
    if newest is None:
        if not complete:
            text = "cli.no_full_combination"
        elif complete[0].color is None:
            text = "cli.no_year_of_complete"
        else:
            text = "cli.no_download_of_complete"
        print(localized(message(text)))
        return
    _print_newest(newest)


def _print_cz_footer(found: list[AvailabilityCombination]) -> None:
    complete = [c for c in found if c.complete]
    print()
    if not complete:
        print(localized(message("cli.no_complete_cz_combination")))
        return
    print(localized(message("cli.complete_cz_combinations")))
    for combination in complete:
        print(f"  {_label(combination)}")
        hints = combination.download_hint
        for hint in hints[:MAX_HINT_LINES]:
            print(f"    kartograf {hint}")
        rest = len(hints) - MAX_HINT_LINES
        if rest > 0:
            print(localized(message("cli.remaining_commands_cz", rest=rest)))
