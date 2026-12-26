"""The calls the download commands take, as data for a form.

They are on the page ``commands schema --form``.

The rules among the options (``requires``, ``applies_to``) say what goes with what,
not which values go together: that is in the registry of variants and in the choices of
the cutouts, and here it is read from them. A form that offers only these rows offers
no call the command refuses.
"""

from collections.abc import Iterable, Iterator, Sequence

from kartograf.catalog.model import Combination
from kartograf.download.cutout import CUTOUT_CRS, CUTOUT_PRODUCTS
from kartograf.download.cz_contours import contours_formats
from kartograf.download.options import IMAGERY_PRODUCTS, SCALES_2000
from kartograf.download.orto_cutout import ORTO_CUTOUT_CRS
from kartograf.providers.pl.gugik_orto import (
    image_source,
    sheet_index,
    wcs_cutout_channels,
)
from kartograf.sources.descriptor import WcsCutoutParams
from kartograf.sources.variants import ProductVariant, resolution_label, variants

_RECTANGLE = ("bbox", "geometry")
_YEARS = ("year", "years", "all_campaigns")


def _labels(found: Iterable[ProductVariant]) -> tuple[str, ...]:
    sizes = {v.resolution_m for v in found if v.resolution_m is not None}
    return tuple(resolution_label(size) for size in sorted(sizes))


def _heights(found: Iterable[ProductVariant]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(v.vertical_crs for v in found if v.vertical_crs))


def _given(**options: Sequence[object]) -> dict[str, tuple[object, ...]]:
    """Return the options that have values."""
    return {name: tuple(values) for name, values in options.items() if values}


def _pl_grids(product: str) -> Iterator[Combination]:
    found = variants(product=product, country="PL")
    sheets = [v for v in found if v.index_ref is not None]
    values: dict[tuple[str, str], list[ProductVariant]] = {}
    for variant in sheets:
        assert variant.vertical_crs is not None  # every sheet of the index has one
        key = (variant.format, variant.vertical_crs)
        values.setdefault(key, []).append(variant)
    for (name, height), group in values.items():
        systems = group[0].systems
        # a grid of PL-2000 sheets is chosen by its scale too, an archive is not
        for own in [(s,) for s in systems] if name == "ASC" else [systems]:
            yield Combination(
                product,
                "pl",
                (*_RECTANGLE, "sheet"),
                _given(
                    format=[name],
                    vertical_crs=[height],
                    resolution=_labels(group),
                    sheet_system=own,
                    scale=SCALES_2000 if name == "ASC" and own == ("2000",) else (),
                ),
                sheets=tuple(f"pl{system}" for system in own),
                optional=(*_YEARS, "full_sheet"),
            )
    if product in CUTOUT_PRODUCTS:
        yield Combination(
            product,
            "pl",
            _RECTANGLE,
            _given(
                cutout=[True],
                resolution=["1m"],
                vertical_crs=_heights(sheets),
                horizontal_crs=CUTOUT_CRS,
            ),
        )
    for variant in found:
        if variant.index_ref is None:  # a file of a voivodeship
            yield Combination(
                product,
                "pl",
                (*_RECTANGLE, "sheet"),
                _given(resolution=_labels([variant]), format=[variant.format]),
                sheets=tuple(f"pl{system}" for system in variant.systems),
            )


def _cz_grids(product: str) -> Iterator[Combination]:
    found = variants(product=product, country="CZ")
    yield Combination(
        product,
        "cz",
        _RECTANGLE,
        _given(
            cutout=[True],
            resolution=_labels(found),
            vertical_crs=_heights(found),
            horizontal_crs=CUTOUT_CRS,
        ),
    )
    for system in ("sm5", "tm33"):
        own = [v for v in found if system in v.systems]
        yield Combination(
            product,
            "cz",
            ("sheet",),
            _given(resolution=_labels(own), vertical_crs=_heights(own)),
            sheets=(f"cz_{system}",),
        )


def _clouds() -> Iterator[Combination]:
    found = variants(product="laz", country="PL")
    yield Combination(
        "laz",
        "pl",
        (*_RECTANGLE, "sheet"),
        _given(vertical_crs=_heights(found)),
        sheets=("pl1992", "pl2000"),
        optional=(*_YEARS, "min_points_per_m2"),
    )
    for system in ("sm5", "tm33"):
        own = [v for v in variants(product="laz", country="CZ") if system in v.systems]
        yield Combination(
            "laz",
            "cz",
            (*_RECTANGLE, "sheet"),
            _given(
                model=list(dict.fromkeys(v.model for v in own)),
                vertical_crs=_heights(own),
            ),
            sheets=(f"cz_{system}",),
        )


def elevation() -> tuple[Combination, ...]:
    """Return the calls of ``elevation download``."""
    return (
        *(row for product in ("nmt", "nmpt") for row in _pl_grids(product)),
        *(row for product in ("nmt", "nmpt") for row in _cz_grids(product)),
        *_clouds(),
        Combination(
            "contours",
            "cz",
            (*_RECTANGLE, "sheet"),
            _given(format=contours_formats()),
            sheets=("cz_sm5",),
        ),
    )


def imagery() -> tuple[Combination, ...]:
    """Return the calls of ``imagery download``."""
    rows = []
    for product in IMAGERY_PRODUCTS:
        source = image_source(product)
        if source is None:
            continue
        index = sheet_index(source.key)
        for system in index.systems:
            rows.append(
                Combination(
                    product,
                    "pl",
                    (*_RECTANGLE, "sheet"),
                    _given(
                        sheet_system=[system],
                        scale=SCALES_2000 if system == "2000" else (),
                    ),
                    sheets=(f"pl{system}",),
                    optional=(
                        *_YEARS,
                        *(("full_sheet",) if index.full_sheet else ()),
                        *(("direction",) if index.directions else ()),
                    ),
                )
            )
        channels = [
            channel.params
            for channel in wcs_cutout_channels(source.key)
            if isinstance(channel.params, WcsCutoutParams)
        ]
        for params in channels:
            rows.append(
                Combination(
                    product,
                    "pl",
                    _RECTANGLE,
                    _given(
                        cutout=[True],
                        coverage=[params.variant] if len(channels) > 1 else (),
                        resolution=[resolution_label(v) for v in params.resolutions],
                        horizontal_crs=[ORTO_CUTOUT_CRS],
                    ),
                )
            )
    rows.append(
        Combination("orto", "cz", (*_RECTANGLE, "sheet"), {}, sheets=("cz_sm5",))
    )
    return tuple(rows)
