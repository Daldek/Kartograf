"""Availability of the GUGiK packages of a county or a voivodeship (ADR-077).

``check_unit_availability`` = ``landcover availability`` (BDOT10k with its yearly
archive, BDOO) and ``models3d availability`` (3D buildings and trees). GUGiK has no
index of these packages: a package of a unit exists when a ``HEAD`` of its URL (the
template of the registry) answers, and 404 says there is none. So a request costs one
``HEAD`` per unit, release and format; more than ``MAX_REQUESTS`` of them are refused
before the first one.

The answer is the ``AvailabilityReport`` of the sheets (``kartograf-availability/1``):
the units (TERYT) with a package are ``sheets_full``, those without one
``sheets_missing``; ``full_m2``/``uncovered_m2`` are their parts of the asked area,
from the outlines of PRG; ``size_bytes`` and ``published`` come from the ``HEAD``
answers. The units of an area are asked of PRG as the download asks for them.
"""

import re
import shlex
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shapely.geometry import box, shape

from kartograf import _clock
from kartograf.bounds import carried
from kartograf.cache.defaults import open_cache
from kartograf.cache.metadata import MetadataCache
from kartograf.core.bbox import BBox, bbox_coords
from kartograf.core.sheet_parser import SheetParser
from kartograf.download.area import (
    bbox_to_2180,
    geometry_envelope,
    resolve_geometry_layer,
)
from kartograf.download.arguments import require_bool
from kartograf.download.availability import (
    _HEAD_WORKERS,
    AvailabilityArea,
    AvailabilityCombination,
    AvailabilityReport,
    _heads,
    _http_date,
    _span,
)
from kartograf.download.campaigns import in_year_range
from kartograf.download.collections import require_voivodeship
from kartograf.download.countries import outside_country
from kartograf.download.options import (
    canonical_bbox,
    check_layer,
    validate_area_choice,
    year_bounds,
)
from kartograf.download.storage import content_segment
from kartograf.exceptions import DownloadError, NoCoverageError, ValidationError
from kartograf.messages import message
from kartograf.notices import Notice, NoticeSink
from kartograf.providers.pl.bdot10k import Bdot10kProvider
from kartograf.providers.pl.prg import discover_teryts_for_bbox
from kartograf.serialization import utc_text
from kartograf.sources.descriptor import PackageVariant, UnitPackageParams
from kartograf.sources.registry import get_source
from kartograf.store_geometry import UnitExtent, _teryt_extent
from kartograf.transport.http import SessionPerThread
from kartograf.transport.unit_package import package_url

# Products of the two commands, with the registry source of each.
LANDCOVER_AVAILABILITY_PRODUCTS = ("bdot10k", "bdoo")
MODELS3D_AVAILABILITY_PRODUCTS = ("buildings", "trees")
UNIT_AVAILABILITY_PRODUCTS = (
    *LANDCOVER_AVAILABILITY_PRODUCTS,
    *MODELS3D_AVAILABILITY_PRODUCTS,
)
# The height systems of the 3D models, by the names of the elevation reports.
_HEIGHTS = {None: None, "EPSG:9650": "KRON86", "EPSG:9651": "EVRF2007"}
# At most this many HEAD requests per report (as the sizes of a plan).
MAX_REQUESTS = 100


@dataclass(frozen=True)
class _Release:
    """One published release of a product in one format: a combination of the report."""

    year: int | None
    format: str
    lod: str | None
    vertical_crs: str | None
    segment: str
    url: Callable[[str], str]
    flags: tuple[str, ...]


@dataclass(frozen=True)
class _Area:
    """The asked area: its unit (``teryt``) or its rectangle in EPSG:2180."""

    payload: dict[str, Any]
    teryt: str | None = None
    bbox: BBox | None = None


def unit_product_choices(products: Iterable[str]) -> str:
    """Return the products named in messages and ``--help``: name and source."""
    return message(
        "options.choices",
        items=[
            message(
                "options.choice_item",
                name=product,
                summary=get_source(f"pl.gugik.{product}").name,
            )
            for product in products
        ],
    )


def _package_release(key: str, variant: PackageVariant) -> _Release:
    choice = dict(variant.choice)

    def url(teryt: str) -> str:
        return package_url(variant, teryt=teryt)

    return _Release(
        year=int(choice["year"]),
        format=choice.get("format", "GML"),  # BDOO and the models: GML only
        lod=choice.get("lod"),
        vertical_crs=_HEIGHTS[variant.vertical_crs],
        segment=content_segment(key, variant.segment_tokens),
        url=url,
        flags=tuple(
            part for name, value in variant.choice for part in (f"--{name}", value)
        ),
    )


def _current_bdot10k(key: str) -> list[_Release]:
    """Return the current edition of BDOT10k, which has no year: one per format."""
    provider = Bdot10kProvider()

    def release(name: str) -> _Release:
        def url(teryt: str) -> str:
            return provider.package_url(teryt, name)

        return _Release(
            None,
            name,
            None,
            None,
            content_segment(key, (name.lower(),)),
            url,
            ("--format", name),
        )

    return [release(name) for name in provider.OPENDATA_PATTERNS]


def _releases(product: str) -> tuple[str, list[_Release]]:
    """Return the unit (``powiat``/``woj``) and the releases of ``product``.

    The current edition first, then newest year first, the registry order within one.
    """
    key = f"pl.gugik.{product}"
    params = next(
        c.params
        for c in get_source(key).channels
        if isinstance(c.params, UnitPackageParams)
    )
    found = [_package_release(key, variant) for variant in params.variants]
    found.sort(key=lambda release: -(release.year or 0))
    current = _current_bdot10k(key) if product == "bdot10k" else []
    return params.unit, current + found


def check_unit_availability(
    *,
    product: str | None,
    teryt: str | None = None,
    sheet: str | None = None,
    bbox: BBox | None = None,
    geometry: str | Path | None = None,
    layer: str | None = None,
    year: int | None = None,
    years: str | None = None,
    cache: MetadataCache | bool = True,
    force: bool = False,
    on_notice: Callable[[Notice], None] | None = None,
) -> AvailabilityReport:
    """Report which county or voivodeship packages GUGiK has - nothing is downloaded.

    Parameter names and values are the flags of ``landcover availability``
    (``product`` ``bdot10k``, ``bdoo``) and ``models3d availability`` (``buildings``,
    ``trees``): one area - ``teryt`` (4 digits of a county; 2 of a voivodeship for
    ``bdoo``), a PL ``sheet``, ``bbox`` or ``geometry`` (its envelope, as the download
    takes it) with ``layer`` - and the releases of ``year`` or ``years``. The current
    edition of BDOT10k has no year: ``2023-`` holds it, one year or a last year
    leaves it out. ``cache``
    and ``force`` as in ``check_availability``.

    A combination per release and format: ``sheets_full`` = the units with a package,
    ``sheets_missing`` = the units without one, ``vertical_crs`` = the heights of a 3D
    model (``None``: a map), ``lod`` its level of detail.

    Raises
    ------
    ValidationError
        An invalid or missing choice, a TERYT code PRG does not have, or more than
        ``MAX_REQUESTS`` packages to ask about.
    ParseError
        Malformed sheet code.
    NoCoverageError
        The area intersects no county.
    DownloadError
        PRG or the file server failed: 404 is a unit without a package, any other
        failure is this error - never "no package".
    """
    unit, releases, lo, hi = _validated_choice(product, year, years)
    require_bool(force, "--force")
    sink = NoticeSink(on_notice)
    area = _validated_area(unit, teryt, sheet, bbox, geometry, layer, sink)
    sessions = SessionPerThread(None)
    with open_cache(cache, force=force, on_notice=sink.add) as metadata:
        units = _units(area, unit, sessions, metadata)
        if len(units) * len(releases) > MAX_REQUESTS:
            raise ValidationError(
                message(
                    "availability.too_many_packages",
                    units=len(units),
                    releases=len(releases),
                    count=len(units) * len(releases),
                    limit=MAX_REQUESTS,
                ),
                options=("teryt", "bbox", "year"),
            )
        extents = _extents(units, metadata)
        parts = _parts_m2(area, extents)
        heads = _heads(
            [release.url(code) for release in releases for code in units],
            sessions,
            metadata,
        )
    combinations = []
    for release in releases:
        answers = {code: heads[release.url(code)] for code in units}
        full = tuple(code for code in units if answers[code].found)
        missing = tuple(code for code in units if not answers[code].found)
        sizes = [answers[code].content_length for code in full]
        known = [size for size in sizes if size is not None]
        combinations.append(
            AvailabilityCombination(
                country="PL",
                product=str(product),
                source=f"pl.gugik.{product}",
                year=release.year,
                acquisition_dates=None,
                published=_span(
                    [_http_date(answers[code].last_modified) or "" for code in full]
                ),
                campaigns=(),
                horizontal="PL-1992",
                resolution=None,
                vertical_crs=release.vertical_crs,
                format=release.format,
                densities=(),
                complete=not missing,
                sheets_full=full,
                sheets_partial=(),
                sheets_missing=missing,
                uncovered=bool(missing),
                uncovered_m2=sum(parts[code] for code in missing),
                size_bytes=sum(known) if full and len(known) == len(sizes) else None,
                download_hint=tuple(
                    _hint(str(product), code, release.flags) for code in full
                ),
                full_m2=sum(parts[code] for code in full),
                sheet_records=(),
                campaign_coverage=(),
                lod=release.lod,
                segment=release.segment,
            )
        )
    land = sum(parts.values())
    extent = area.bbox if area.bbox is not None else extents[units[0]].bbox
    west, south, east, north = map(float, extent[:4])
    return AvailabilityReport(
        request={
            "product": product,
            "country": "pl",
            **area.payload,
            "min_year": lo,
            "max_year": hi,
        },
        checked_at=utc_text(_clock.now()),
        areas=(
            AvailabilityArea(
                country="PL",
                crs="EPSG:2180",
                bounds=(west, south, east, north),
                area_m2=(
                    land if area.bbox is None else (east - west) * (north - south)
                ),
                land_m2=land,
            ),
        ),
        combinations=tuple(combinations),
        failed=(),
        notices=sink.notices,
        ok=True,
    )


def _hint(product: str, teryt: str, flags: tuple[str, ...]) -> str:
    group = "landcover" if product in LANDCOVER_AVAILABILITY_PRODUCTS else "models3d"
    return shlex.join(
        [group, "download", "--product", product, "--teryt", teryt, *flags]
    )


def _validated_choice(
    product: str | None, year: int | None, years: str | None
) -> tuple[str, list[_Release], int | None, int | None]:
    """Return the unit and the releases of the product within the years."""
    if product is None or product not in UNIT_AVAILABILITY_PRODUCTS:
        choices = unit_product_choices(UNIT_AVAILABILITY_PRODUCTS)
        raise ValidationError(
            message("availability.product_required", choices=choices)
            if product is None
            else message(
                "availability.product_unknown", product=product, choices=choices
            ),
            option="product",
            allowed=UNIT_AVAILABILITY_PRODUCTS,
            reason="missing_option" if product is None else None,
        )
    lo, hi = year_bounds(year, years)
    unit, releases = _releases(product)
    if lo is None and hi is None:
        return unit, releases, lo, hi
    chosen = [
        release
        for release in releases
        # the current edition is newer than every year: "from 2024" holds it
        if (hi is None if release.year is None else in_year_range(release.year, lo, hi))
    ]
    if not chosen:
        published = tuple(
            map(str, sorted({r.year for r in releases if r.year is not None}))
        )
        raise ValidationError(
            message(
                "availability.no_release_in_years",
                product=product,
                available=", ".join(published),
            ),
            option="year" if year is not None else "years",
            allowed=published if year is not None else (),
        )
    return unit, chosen, lo, hi


def _validated_area(
    unit: str,
    teryt: str | None,
    sheet: str | None,
    bbox: BBox | None,
    geometry: str | Path | None,
    layer: str | None,
    sink: NoticeSink,
) -> _Area:
    """Check the one area of the request, without network."""
    bbox = canonical_bbox(bbox)
    if teryt is not None:
        others = {"sheet": sheet, "bbox": bbox, "geometry": geometry}
        given = tuple(name for name, value in others.items() if value is not None)
        if given:
            raise ValidationError(
                message("availability.one_unit_area"),
                options=("teryt", *given),
                reason="exclusive_options",
            )
        check_layer(layer, geometry)
        digits = 2 if unit == "woj" else 4
        if not re.fullmatch(rf"[0-9]{{{digits}}}", teryt):
            raise ValidationError(
                message("availability.teryt_digits", teryt=teryt, digits=digits),
                option="teryt",
            )
        require_voivodeship(teryt)
        return _Area({"teryt": teryt}, teryt=teryt)
    if sheet is None and bbox is None and geometry is None:
        raise ValidationError(
            message("availability.one_unit_area"),
            options=("teryt", "sheet", "bbox", "geometry"),
            reason="missing_option",
        )
    validate_area_choice(sheet, bbox, geometry, layer)
    if sheet is not None:
        parser = SheetParser(sheet)
        return _Area({"sheet": parser.sheet}, bbox=parser.get_bbox(crs="EPSG:2180"))
    if bbox is not None:
        option, extent = "bbox", bbox
        payload: dict[str, Any] = {"bbox": bbox_coords(bbox), "crs": bbox.crs}
    else:
        assert geometry is not None
        name = resolve_geometry_layer(geometry, layer, sink)
        option, extent = "geometry", geometry_envelope(Path(geometry), name)
        payload = {"geometry": str(geometry), "layer": name}
    error = outside_country(extent, "PL", flag=f"--{option}")
    if error is not None:
        raise ValidationError(error, option=option)
    return _Area(payload, bbox=bbox_to_2180(extent))


def _units(
    area: _Area,
    unit: str,
    sessions: SessionPerThread,
    metadata: MetadataCache | None,
) -> list[str]:
    """Return the TERYT codes of the units of the area, sorted."""
    if area.teryt is not None:
        return [area.teryt]
    assert area.bbox is not None
    codes = discover_teryts_for_bbox(area.bbox, session=sessions.get(), cache=metadata)
    if not codes:
        raise NoCoverageError(message("availability.no_county"))
    return sorted({code[:2] for code in codes}) if unit == "woj" else codes


def _extents(units: list[str], metadata: MetadataCache | None) -> dict[str, UnitExtent]:
    """Return the envelope and outline of every unit."""

    def one(code: str) -> UnitExtent:
        return _extent(code, metadata)

    with ThreadPoolExecutor(max_workers=_HEAD_WORKERS) as pool:
        return dict(zip(units, pool.map(carried(one), units), strict=True))


def _parts_m2(area: _Area, extents: dict[str, UnitExtent]) -> dict[str, float]:
    """Return the part of the area in each unit, m2 (the whole unit for a TERYT)."""
    outlines = {code: shape(extent.outline) for code, extent in extents.items()}
    if area.bbox is None:
        return {code: outline.area for code, outline in outlines.items()}
    b = area.bbox
    frame = box(b.min_x, b.min_y, b.max_x, b.max_y)
    return {code: frame.intersection(o).area for code, o in outlines.items()}


def _extent(code: str, metadata: MetadataCache | None) -> UnitExtent:
    """Return the envelope and outline of a unit from the cache or from PRG."""
    key = f"prg-unit|{code}"
    if metadata is not None:
        kept = metadata.get_index_area(key)
        if isinstance(kept, dict):
            return UnitExtent(BBox(*kept["bbox"]), kept["outline"])
    found = _teryt_extent(code)
    if found is None:
        raise ValidationError(
            message("availability.unit_unknown", teryt=code), option="teryt"
        )
    if found.outline is None:
        raise DownloadError(message("availability.unit_no_outline", teryt=code))
    if metadata is not None:
        metadata.set_index_area(
            key, {"bbox": list(found.bbox), "outline": found.outline}
        )
    return found
