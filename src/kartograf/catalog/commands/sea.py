"""``kartograf sea``: EMODnet's bathymetry and coastline of the European seas.

``sea download`` (``download_sea``/``check_sea``, ADR-067): the DTM of an area (a
cutout of the release's ERDDAP grid) or of a published tile, and the coastline of a
region at one vertical level; ``sea list-sources``. The allowed values come from the
registry of the releases (``kartograf.sources.sea``) through the library, which checks
each against the product and the selection, so the CLI offers no ``choices`` but the
products.
"""

from collections.abc import Callable
from dataclasses import replace

from kartograf.catalog import shared
from kartograf.catalog.shared import (
    BBOX_HELP,
    GEOMETRY_HELP,
    OUTPUT_TITLE,
    PRODUCT_TITLE,
    SELECTION_TITLE,
)
from kartograf.catalog.spec import Command, Constraint, Example, Group, Param
from kartograf.download.options import store_files
from kartograf.download.sea import (
    SEA_GROUP,
    sea_choice_values,
    sea_product_choices,
    sea_product_name,
    sea_products,
)
from kartograf.messages import message

_AREA_RESULT = message("catalog_sea.area_result_description")


def _values(key: str) -> Callable[[], tuple[str, ...]]:
    """Return the provider of the values of ``key`` (the registry, when asked)."""
    return lambda: sea_choice_values(key)


def _area_text(text: str) -> str:
    return message(
        "catalog.collection_area_description", text=text, result=_AREA_RESULT
    )


def _products() -> list[tuple[str, str]]:
    return [(product, sea_product_name(product)) for product in sea_products()]


_PARAMS = (
    shared.product(sea_products, sea_product_choices),
    *shared.area(
        sheet=None, bbox=_area_text(BBOX_HELP), geometry=_area_text(GEOMETRY_HELP)
    ),
    Param(
        "tile",
        "str",
        message("catalog_sea.tile_description"),
        metavar=message("catalog.metavar_code"),
        allowed=_values("tile"),
        section=SELECTION_TITLE,
    ),
    Param(
        "region",
        "str",
        message("catalog_sea.region_description"),
        metavar=message("catalog.metavar_name"),
        allowed=_values("region"),
        section=SELECTION_TITLE,
    ),
    shared.whole_country(),
    Param(
        "vertical_crs",
        "str",
        message("catalog_sea.vertical_crs_description"),
        metavar=message("catalog.metavar_crs"),
        allowed=_values("vertical_crs"),
        required=True,
        section=PRODUCT_TITLE,
    ),
    Param(
        "format",
        "str",
        message("catalog_sea.format_description"),
        metavar="FORMAT",
        allowed=_values("format"),
        section=PRODUCT_TITLE,
    ),
    Param(
        "version",
        "str",
        message("catalog_sea.version_description"),
        metavar=message("catalog.metavar_version"),
        allowed=_values("version"),
        section=PRODUCT_TITLE,
    ),
    *shared.target(lambda: store_files([SEA_GROUP])),
    *shared.update_params(
        check=message("catalog_sea.check_description"),
        upgrade=message("catalog_sea.upgrade_description"),
        force=message("catalog_sea.force_description"),
        plan=message("catalog_sea.plan_description", common=shared.PLAN_HELP),
    ),
    shared.QUIET,
    replace(shared.JSON, section=OUTPUT_TITLE),
)

_ONLY_BATHYMETRY = {"product": ["bathymetry"]}

COMMANDS = (
    Command(
        "sea download",
        message("catalog_sea.download_summary"),
        "data",
        "download_sea",
        "kartograf-download/1",
        _PARAMS,
        description=message(
            "catalog.with_plain_note",
            text=message("catalog_sea.download_description"),
            note=shared.PLAIN_NOTE,
        ),
        effects=("network", "store_write"),
        check_function="check_sea",
        check_result_schema="kartograf-plan/1",
        constraints=(
            Constraint(
                "one_of",
                ("bbox", "geometry", "tile", "region"),
                message("catalog_sea.rule_one_of"),
            ),
            Constraint(
                "applies_to",
                (),
                message("catalog_sea.rule_area_applies_only_bathymetry"),
                "bbox",
                _ONLY_BATHYMETRY,
            ),
            Constraint(
                "applies_to",
                (),
                message("catalog_sea.rule_area_applies_only_bathymetry"),
                "geometry",
                _ONLY_BATHYMETRY,
            ),
            Constraint(
                "applies_to",
                (),
                message("catalog_sea.rule_tile_applies_only_bathymetry"),
                "tile",
                _ONLY_BATHYMETRY,
            ),
            Constraint(
                "applies_to",
                (),
                message("catalog_sea.rule_region_applies_only_coastline"),
                "region",
                {"product": ["coastline"]},
            ),
            Constraint(
                "applies_to",
                (),
                message("catalog_sea.rule_format_applies_only_bathymetry"),
                "format",
                _ONLY_BATHYMETRY,
            ),
            Constraint(
                "required_when",
                (),
                message("catalog_sea.rule_format_required_tile_lat"),
                "format",
                {"tile": True, "vertical_crs": ["LAT"]},
            ),
            *shared.target_constraints(),
        ),
        examples=(
            Example(
                {
                    "product": "bathymetry",
                    "bbox": [12.55, 55.45, 12.85, 55.65],
                    "bbox_crs": "EPSG:4326",
                    "vertical_crs": "LAT",
                },
                title=message("catalog_sea.example_drogden_cutout"),
            ),
            Example(
                {
                    "product": "bathymetry",
                    "bbox": [13.9, 53.6, 14.8, 54.0],
                    "bbox_crs": "EPSG:4326",
                    "vertical_crs": "LAT",
                },
                title=message("catalog_sea.example_szczecin_lagoon_cutout"),
            ),
            Example(
                {
                    "product": "bathymetry",
                    "tile": "D5",
                    "vertical_crs": "LAT",
                    "format": "NETCDF",
                    "version": "2024",
                },
                title=message("catalog_sea.example_tile_netcdf"),
            ),
            Example(
                {
                    "product": "bathymetry",
                    "tile": "D6",
                    "vertical_crs": "MSL",
                    "format": "ASC",
                },
                title=message("catalog_sea.example_tile_msl"),
            ),
            Example(
                {"product": "coastline", "region": "europe", "vertical_crs": "MSL"},
                title=message("catalog_sea.example_coastline_msl"),
            ),
        ),
        rules=(message("catalog_sea.download_rule"),),
        # a coastline release whose ZIP differs from the registry (ADR-067)
        errors=(*shared.DATA_ERRORS, "data_error"),
        family="data",
    ),
    shared.list_sources_command(SEA_GROUP, sea_products),
)

GROUPS = (
    Group(
        SEA_GROUP,
        message("catalog_sea.group_summary"),
        message("catalog_sea.group_description"),
        products=_products,
    ),
)
