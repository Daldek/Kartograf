"""Declare the availability commands of the groups besides ``elevation`` (ADR-077).

``imagery availability`` calls ``check_availability`` (the index of the orthophotomap),
``landcover availability`` and ``models3d availability`` call
``check_unit_availability`` (the packages of a county or a voivodeship).
"""

from collections.abc import Sequence
from dataclasses import replace

from kartograf.catalog import shared
from kartograf.catalog.shared import PL_SHEETS, SELECTION_TITLE
from kartograf.catalog.spec import Command, Constraint, Example, Param
from kartograf.download.availability import IMAGERY_AVAILABILITY_PRODUCTS
from kartograf.download.options import product_choices
from kartograf.download.unit_availability import unit_product_choices
from kartograf.messages import message

_ERRORS = (
    "validation_error",
    "source_unavailable",
    "no_data",
    "store_unavailable",
    "io_error",
    "forbidden",
)


def _area(geometry: str) -> tuple[Param, ...]:
    return shared.area(
        sheet=message("catalog.availability_sheet_description"),
        accepts=PL_SHEETS,
        geometry=geometry,
    )


def _choices(year: str) -> tuple[Param, ...]:
    """Return the years and the output parameters of an availability command."""
    return (
        Param(
            "year",
            "int",
            year,
            metavar=message("catalog.metavar_year"),
            section=SELECTION_TITLE,
        ),
        Param(
            "years",
            "str",
            message("catalog_elevation.availability_years_description"),
            metavar=message("catalog.metavar_years"),
            section=SELECTION_TITLE,
            examples=("2018-2022",),
        ),
        replace(
            shared.VERBOSE,
            description=message("catalog.availability_verbose_description"),
        ),
        Param(
            "json",
            "flag",
            argument=None,
            description=message("catalog.availability_json_description"),
        ),
        Param(
            "force",
            "flag",
            message("catalog.availability_force_description"),
            default=False,
            section=message("catalog.section_result"),
        ),
    )


def _constraints(*areas: str) -> tuple[Constraint, ...]:
    return (
        Constraint("one_of", areas, message("catalog.rule_availability_one_area")),
        Constraint(
            "excludes",
            ("years",),
            message("catalog_elevation.rule_year_excludes_years"),
            "year",
        ),
    )


IMAGERY_AVAILABILITY = Command(
    "imagery availability",
    message("catalog_imagery.imagery_availability_summary"),
    "query",
    "check_availability",
    "kartograf-availability/1",
    (
        shared.product(lambda: IMAGERY_AVAILABILITY_PRODUCTS, product_choices),
        shared.country(
            lambda: ["pl"],
            message("catalog_imagery.availability_country_description"),
        ),
        *_area(message("catalog_imagery.availability_geometry_description")),
        *_choices(message("catalog_elevation.availability_year_description")),
    ),
    description=message("catalog_imagery.imagery_availability_description"),
    effects=("network",),
    constraints=_constraints("sheet", "bbox", "geometry"),
    examples=(
        Example(
            {
                "product": "orto",
                "country": "pl",
                "bbox": [566000, 243000, 566500, 243500],
                "crs": "EPSG:2180",
            },
            title=message("catalog_imagery.example_orto_availability_rectangle"),
        ),
        Example(
            {"product": "orto", "sheet": "N-34-130-D-d-2-4", "years": "2015-"},
            title=message("catalog_imagery.example_orto_availability_sheet"),
        ),
    ),
    rules=(message("catalog_imagery.imagery_availability_rule"),),
    errors=_ERRORS,
    family="availability",
)


def unit_availability(
    group: str, products: Sequence[str], examples: Sequence[Example]
) -> Command:
    """Return ``<group> availability`` of the packages of a county or a voivodeship."""
    return Command(
        f"{group} availability",
        message("catalog.unit_availability_summary", products=", ".join(products)),
        "query",
        "check_unit_availability",
        "kartograf-availability/1",
        (
            shared.product(lambda: products, unit_product_choices),
            Param(
                "teryt",
                "str",
                message("catalog.unit_availability_teryt_description"),
                metavar=message("catalog.metavar_code"),
                section=SELECTION_TITLE,
            ),
            *_area(message("catalog.unit_availability_geometry_description")),
            *_choices(message("catalog.unit_availability_year_description")),
        ),
        description=message("catalog.unit_availability_description"),
        effects=("network",),
        constraints=_constraints("teryt", "sheet", "bbox", "geometry"),
        examples=tuple(examples),
        rules=(message("catalog.unit_availability_rule"),),
        errors=_ERRORS,
        family="availability",
    )
