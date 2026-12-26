"""Availability report of elevation data per the GUGiK index and the CUZK files.

(spec 4, ADR-041; CZ and ``country="auto"``: plan B, decisions 9-10).

``check_availability`` answers, before any download, for which years, sheet
systems, resolutions, height systems and formats an area has a COMPLETE set
of full sheets: PL NMT/NMPT - the sheet variants of the registry
(``kartograf.sources.variants``: ASC grids and the archive formats
downloaded as source files), LAZ - tiles. It reads the same WFS indexes with
the same record parser as the sheet download
(``providers/pl/skorowidz_wfs.py``) and the PRG land mask
(``providers/pl/prg.py``); no data file is ever requested.

Combinations: NMT/NMPT (layer year, PL-1992|PL-2000, label K2, height system,
format) of a registered variant; LAZ (layer year, sheet system, height
system). Records Kartograf does not download (outside the registry, format
inconsistent with the file, sheet code outside ``SheetParser``, no https URL
or CRS) are no combination: one ``INDEX_UNSUPPORTED`` notice names them.

A record belongs to the area when its frame overlaps it by more than an edge
sliver (``overlaps_area`` - the rule of the archive sheet selection, so a
neighbour sharing an edge never counts). Completeness on a 1 m grid aligned to
whole metres of the EPSG:2180 envelope of the area, pixel centres, counted
without the pixels (``core.grid_spans``): ``target`` = area & land (PRG A00
minus W02/W03); a combination is ``complete`` when no target pixel lies
outside the frames of its full (``TAK``) records, ``uncovered_m2`` = target
pixels outside every frame of the combination. No threshold. ``full_m2``
(KD-2) = the land in the frames of the full records, also per campaign
(``campaign_coverage``, KD-1); ``sheet_records`` (KD-1) = the records the
download hint takes, chosen by the rules of the download (ADR-028/033 for
sheets, ``select_newest_cover`` for LAZ tiles).

CZ (CUZK) has no surveys or completeness flags: a combination is a variant
with a file channel in the native height system of its files (NMT: DMR 4G,
NMPT: DMP OK, LAZ: four models; SM5 sheets in S-JTSK/Bpv, TM33 tiles in
ETRS89/EVRF2007). Its sheets are those of the ``KladyMapovychListu`` index in
the CZ part of the area (``SheetIndex.file_sheets`` - the rule of the LAZ
download, in the CRS of the sheet system), each checked by one ``HEAD`` of its
file: 200 = a file (``Last-Modified`` = publication date, ``Content-Length``
= size), 404 = no file (``sheets_missing``; ``uncovered_m2`` = the part of the
reported area in their frames), anything else = ``DownloadError``.
``country="auto"`` reports the PL and CZ parts of the area (rectangular country
envelopes, ``split_bbox_by_country``) in one report.

The index answers, the feature types, the land mask, the CZ sheets and the
``HEAD`` answers go through the metadata cache (``index_area_cache``, TTL as
the index records): a repeated report asks no service; ``force=True`` asks
again and overwrites the entries. The index answers and the feature types
are the entries the sheet download reads too (``skorowidz_wfs.area_features``,
ADR-056), so a plan of a hint right after the report asks the index nothing.
"""

import functools
import math
import re
import shlex
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import numpy as np

from kartograf import _clock
from kartograf.bounds import carried
from kartograf.cache.defaults import open_cache
from kartograf.cache.metadata import MetadataCache
from kartograf.core.bbox import BBox, bbox_coords, is_czech_crs
from kartograf.core.coverage import (
    AREA_EPS,
    Polygon,
    clip_convex,
    expand_convex,
    normalize_convex,
    polygon_area,
    rectangle,
)
from kartograf.core.grid_spans import Grid, covered, edges_of
from kartograf.core.parser_tm33 import ParserTM33
from kartograf.core.sheet_parser import SheetParser, find_sheets_for_bbox
from kartograf.download.area import (
    bbox_to_2180,
    geometry_envelope,
    resolve_geometry_layer,
)
from kartograf.download.arguments import option_error, option_name, require_bool
from kartograf.download.campaigns import in_year_range, year_range_label
from kartograf.download.countries import (
    country_bbox,
    outside_country,
    split_bbox_by_country,
)
from kartograf.download.cutout import CUTOUT_PRODUCTS, wcs_variant
from kartograf.download.data import failure_kind
from kartograf.download.editions import Edition, coarser_edition, is_grid
from kartograf.download.failure import UnitFailure
from kartograf.download.options import (
    canonical_bbox,
    canonical_country,
    geometry_area_error,
    parse_sheet,
    product_choices,
    require_geometry_area,
    validate_area_choice,
    year_bounds,
)
from kartograf.exceptions import DownloadError, ParseError, ValidationError
from kartograf.messages import message, reason
from kartograf.notices import (
    AUTO_NARROWED_TO_PL,
    CHECK_FAILED,
    CZ_SERVICE_ONLY,
    INDEX_UNSUPPORTED,
    NO_LAND,
    Notice,
    NoticeSink,
    ascii_text,
)
from kartograf.providers.cuzk.client import wkid
from kartograf.providers.cuzk.raster import bbox_to_crs
from kartograf.providers.cuzk.sheets import SheetIndex
from kartograf.providers.pl.gugik_laz import (
    LazTile,
    laz_tile,
    select_newest_cover,
    uncovered_tiles,
)
from kartograf.providers.pl.prg import LandMask, fetch_land_mask
from kartograf.providers.pl.skorowidz import metres
from kartograf.providers.pl.skorowidz_wfs import (
    EDGE_TOLERANCE_M,
    WfsIndex,
    area_envelope,
    area_features,
    cached_feature_types,
    feature_footprint,
    feature_text,
    index_feature_issue,
    localname,
    overlaps_area,
    parse_index_feature,
    sheet_frame_2180,
    time_position,
    type_year,
)
from kartograf.serialization import Document, utc_text
from kartograf.sources.descriptor import TransportKind
from kartograf.sources.registry import (
    CZ_SYSTEM_CRS,
    ORTO_INDEX,
    channel_for,
    get_source,
    parse_pl_system,
    vertical_crs_code,
)
from kartograf.sources.variants import (
    CZ_MODELS,
    FORMATS,
    IndexRef,
    ProductVariant,
    cz_sheet_system,
    resolution_label,
    source_format,
    variants,
)
from kartograf.transform.crs import CONTENT_POLICY, build_pinned_transform
from kartograf.transport.http import MAX_RETRIES, SessionPerThread, head_signal

AVAILABILITY_SCHEMA = "kartograf-availability/1"
# Products of the report (the `elevation` group).
AVAILABILITY_PRODUCTS = ("nmt", "nmpt", "laz")
# Products of the report of the ``imagery`` group (PL only, ADR-077).
IMAGERY_AVAILABILITY_PRODUCTS = ("orto",)
_PRODUCTS = (*AVAILABILITY_PRODUCTS, *IMAGERY_AVAILABILITY_PRODUCTS)
# Colours of the orthophotomap index; ``imagery download`` fetches the first.
_COLORS = ("RGB", "CIR", "B/W")
_ORTO_KEY = "pl.gugik.orto"
# Countries of the report (`--country`; a sheet code names its country).
AVAILABILITY_COUNTRIES = {
    "pl": "pl (GUGiK)",
    "cz": "cz (CUZK)",
    "auto": message("availability.country_auto"),
}
COUNTRY_CHOICES = message(
    "options.choices", items=list(AVAILABILITY_COUNTRIES.values())
)

# Timeout (s) of every index and PRG request (as the sheet providers).
_TIMEOUT = 30
# Timeout (s) of the CUZK file HEADs (as the CUZK providers and their index
# client, ``CuzkClient``).
_CZ_TIMEOUT = 60
# Parallel HEAD requests of the CZ files (plan B, decision 9).
_HEAD_WORKERS = 8
# CRS of the CZ part of the report (``AvailabilityArea.crs``, ``auto`` split).
_CZ_CRS = "EPSG:5514"
_CZ_HORIZONTAL = {"sm5": "S-JTSK", "tm33": "ETRS89-TM33"}
# Year bounds choose GUGiK index layers; CUZK files carry a publication date.
_CZ_NO_YEARS = message("availability.cz_no_years")
# ``NO_LAND``: why every combination of a land-less area is complete.
_NO_LAND = message("availability.no_land")
# Entry of the polygons of the country in the cache (``_land_mask``).
_COUNTRY_KEY = "prg-country"
# Rows of the completeness grid measured at once: what bounds the memory.
_STRIP_ROWS = 4096
_HORIZONTAL = {"1992": "PL-1992", "2000": "PL-2000"}
_FORMAT_ORDER = {f.token: i for i, f in enumerate(FORMATS)}
# Why an index record is not downloadable (INDEX_UNSUPPORTED texts).
_REASONS = {
    "sheet": message("availability.reason_sheet"),
    "url": message("availability.reason_url"),
    "crs": message("availability.reason_crs"),
    "file": message("availability.reason_file"),
    "format": message("availability.reason_format"),
    "registry": message("availability.reason_registry"),
}


@dataclass(frozen=True)
class AvailabilityArea:
    """The area of a report in one country.

    ``bounds`` = envelope of the area in ``crs``; ``area_m2`` = the area itself, not
    its envelope, inside the country, ``land_m2`` = its land (PL: PRG A00 minus the sea
    W02/W03) - the part every combination is measured against. CZ: ``crs``
    EPSG:5514, ``area_m2`` = the rectangle of the CZ part (a sheet code: its
    frame), ``land_m2 = area_m2`` (no land mask).
    """

    country: str
    crs: str
    bounds: tuple[float, float, float, float]
    area_m2: float
    land_m2: float


@dataclass(frozen=True)
class AvailabilityRecord:
    """An index record a combination's ``download_hint`` downloads (KD-1).

    ``sheet`` = sheet code (LAZ: tile code), ``campaign`` = survey work id
    (``nr_zglosz``), ``acquisition_date``/``published`` = ``akt_data``/
    ``dt_pzgik``, ``full_sheet`` = ``czy_ark_wypelniony`` (``None``: not
    given; the name of the field in ``SkorowidzRecord``, ``LazTile`` and the
    sidecar), ``url`` = the file of the record (identifies it).
    """

    sheet: str
    campaign: str | None
    acquisition_date: str | None
    published: str | None
    full_sheet: bool | None
    url: str


@dataclass(frozen=True)
class AvailabilityCampaign:
    """One campaign of a combination on its own (KD-1).

    ``complete`` = its full records alone cover the land of the area, ``full_m2`` =
    the land in their frames (the measure of ``AvailabilityCombination.full_m2``).
    """

    campaign: str
    complete: bool
    full_m2: float


@dataclass(frozen=True)
class AvailabilityCombination:
    """One downloadable combination of the area (spec 4.1).

    ``source`` = descriptor key (sidecar ``dataset``); ``year`` = year of the
    index layer; ``acquisition_dates``/``published`` = min/max ``akt_data``/
    ``dt_pzgik`` of its records; ``campaigns`` = survey work ids
    (``nr_zglosz``). ``complete``: the land of the area lies entirely in its
    full sheets (``sheets_full``: a full record; ``sheets_partial``: only
    partial records). ``uncovered_m2``: land outside every sheet of the
    combination. ``download_hint``: commands to paste after ``kartograf ``
    (without ``--root``).
    ``sheets_missing`` and ``size_bytes`` are CZ fields (PL: empty/``None``).

    ``full_m2`` (KD-2): land in the frames of the full records, measured as
    ``complete`` (PL: ``complete`` <=> ``full_m2 == land_m2`` of the area;
    not in CZ, below).
    ``vertical_crs`` is ``None`` for data without heights (the orthophotomap, units of
    a map). ``color`` (``RGB``, ``CIR``, ``B/W``): the orthophotomap, else ``None``;
    ``lod``: the level of detail of 3D models. ``segment``: the store segment a
    download writes into (``nmt/pl_1992_1m_evrf2007``), so a store knows its files of
    the combination. ``download_hint`` is empty when no command downloads exactly it:
    a colour other than RGB, a PL-1992 sheet of a coarser cut,
    or a pixel for which the same year has a newer record of the sheet with another
    one; or when a download of the year is refused: LAZ with ``sheets_other_years``.
    ``sheet_records`` (KD-1): the records the hint downloads, by sheet,
    newest first - NMT/NMPT the newest record of each sheet and, when it is
    not full while a full one exists (``--full-sheet``), the newest full one;
    LAZ the tiles kept by the coverage selection of the download
    (``select_newest_cover``) among the tiles of the combination only. LAZ
    limitation: the hint has no sheet system, so its download selects among
    the tiles of both systems of the year at once - when a year has tiles in
    PL-1992 and PL-2000, the records of a combination may differ from what
    its hint stores (e.g. Krakow 2023: the PL-2000 hint downloads the
    PL-1992 tiles).
    ``campaign_coverage`` (KD-1): each campaign of ``campaigns`` on its own.
    ``sheets_other_years``: the sheets of the area that other years have and this
    combination does not, over the sea and abroad too, where ``complete`` asks for
    none. A download of the year alone refuses them, except of an archive, which takes
    the sheets of the year. NMT, NMPT, orthophotomap: the
    sheets of the other years asked for in the same system, height system, format and
    resolution (colour), of any scale; LAZ: the tiles of the newest cover of the area
    that the full tiles of the year, of both sheet systems, do not cover.

    ``cutout_refused``: one image of the area (``--cutout``) in the product and height
    system of the row is expected to be refused, whatever the year of the row: it is
    given of the newest flight, whose grid is coarser than its 1 m
    (``editions.coarser_edition``). ``False``: the index does not show it. ``None``:
    there is no such image (LAZ, orthophotomap, CZ, a sheet request), or the years
    asked for leave out newer ones, or older ones when theirs do not show it.

    CZ: ``year``/``acquisition_dates`` ``None``, ``campaigns`` empty,
    ``published`` = min/max ``Last-Modified`` of the files (``YYYY-MM-DD``),
    ``sheets_full`` = index sheets with a file, ``sheets_missing`` = without
    one (HTTP 404), ``complete`` = no sheet without a file,
    ``uncovered_m2``/``full_m2`` = the area in the frames of
    ``sheets_missing``/``sheets_full`` (``full_m2 < land_m2`` is possible
    for a complete combination: an area reaching outside the index sheets),
    ``size_bytes`` = sum of ``Content-Length`` (``None``: a file without it),
    ``sheet_records`` and ``campaign_coverage`` empty.
    """

    country: str
    product: str
    source: str
    year: int | None
    acquisition_dates: tuple[str, str] | None
    published: tuple[str, str] | None
    campaigns: tuple[str, ...]
    horizontal: str
    resolution: str | None
    vertical_crs: str | None
    format: str
    densities: tuple[int, ...]
    complete: bool
    sheets_full: tuple[str, ...]
    sheets_partial: tuple[str, ...]
    sheets_missing: tuple[str, ...]
    uncovered: bool
    uncovered_m2: float
    size_bytes: int | None
    download_hint: tuple[str, ...]
    full_m2: float
    sheet_records: tuple[AvailabilityRecord, ...]
    campaign_coverage: tuple[AvailabilityCampaign, ...]
    color: str | None = None
    lod: str | None = None
    segment: str | None = None
    sheets_other_years: tuple[str, ...] = ()
    cutout_refused: bool | None = None


@dataclass(frozen=True)
class AvailabilityReport(Document):
    """Outcome of ``check_availability``.

    ``kartograf-availability/1``; the CLI ``--json`` prints exactly ``to_json()``.

    ``areas`` and ``combinations`` per country (``areas`` order); PL
    combinations newest year first, then sheet system, resolution, height
    system and format; CZ in registry order (model, then S-JTSK before
    ETRS89-TM33). ``ok`` is ``False`` only when a part of the request could
    not be checked (``country="auto"``: its ``CHECK_FAILED`` notice); ``failed``
    names those parts (``UnitFailure``: the country and the error).
    """

    SCHEMA = AVAILABILITY_SCHEMA
    JSON_KEYS = (
        "request",
        "checked_at",
        "areas",
        "combinations",
        "failed",
        "notices",
        "ok",
    )

    request: dict[str, Any]
    checked_at: str
    areas: tuple[AvailabilityArea, ...]
    combinations: tuple[AvailabilityCombination, ...]
    failed: tuple[UnitFailure, ...]
    notices: tuple[Notice, ...]
    ok: bool


@dataclass(frozen=True)
class _Entry:
    """One feature of an index answer.

    ``sheet`` is the canonical code (as published when ``issue`` is set),
    ``year`` the year of the feature type, ``footprint`` the (E, N) frame in
    EPSG:2180; ``issue`` (``_REASONS`` key) marks a record Kartograf does not
    download for a reason found while parsing.
    """

    layer: str
    year: int
    sheet: str
    system: str | None
    resolution_m: float | None
    format: str | None
    url: str
    full: bool | None
    date: str
    published: str | None
    campaign: str | None
    density: int | None
    footprint: tuple[tuple[float, float], ...] | None
    issue: str | None
    color: str | None = None


@dataclass(frozen=True)
class _Service:
    """A WFS index service of the product and its height system (``None``: images)."""

    vertical_crs: str | None
    ref: IndexRef


@dataclass(frozen=True)
class _Request:
    product: str
    country: str  # "pl" | "cz" | "auto"; with a sheet code: its country
    sheet: SheetParser | None  # PL sheet code
    cz_sheet: str | None  # CZ sheet code (SM5 sheet or TM33 tile)
    bbox: BBox | None
    geometry: Path | None
    layer: str | None
    min_year: int | None
    max_year: int | None
    years: tuple[str, ...]  # the year flags as given ("--year 2025"), PL only


@dataclass(frozen=True)
class _CzPart:
    """The CZ part of a request.

    The area as given (``bbox`` in its CRS: the request bbox or the geometry
    envelope; ``clip``: ``auto`` clips it to the CZ envelope) or a CZ sheet code
    (``bbox=None``).
    """

    bbox: BBox | None
    sheet: str | None = None
    clip: bool = False


@dataclass(frozen=True)
class _PlPart:
    """The PL area: convex (E, N) polygons in EPSG:2180 and their envelope.

    The index and the land mask are asked by the envelope; it is that of the rectangle
    asked for, by which a cutout of it finds the kept answer. The coverage is measured
    on ``measured``: the areas, but a sheet, and a rectangle that is not in EPSG:2180,
    without a rim of ``EDGE_TOLERANCE_M``. Their edges often lie on an edge of the
    sheets (51 N, a round kilometre of PL-2000), whose frames in the index are rounded
    to centimetres: a hair along the edge would be no sheet's.
    """

    areas: list[Polygon]
    envelope: BBox
    measured: list[Polygon]


@dataclass(frozen=True)
class _Parts:
    """Countries of a request in report order and the area of each part.

    PL - ``_PlPart``, CZ - ``_CzPart``.
    """

    countries: tuple[str, ...]
    pl: _PlPart | None
    cz: _CzPart | None


@dataclass(frozen=True)
class _CzFile:
    """A file channel of a CZ variant in the native height system of its files.

    (``vertical_crs``); ``endpoint`` = openzu ``.../{sheet}.zip``.
    """

    variant: ProductVariant
    system: str  # "sm5" | "tm33"
    endpoint: str
    vertical_crs: str

    def url(self, sheet: str) -> str:
        return self.endpoint.format(sheet=sheet)


@dataclass(frozen=True)
class _CzSheet:
    """An index sheet of a CZ file channel (cached as JSON).

    ``frame`` in the CRS of its sheet system.
    """

    sheet: str
    frame: tuple[float, float, float, float]


@dataclass
class _Group:
    """Records of one combination."""

    year: int
    system: str
    vertical_crs: str | None
    variant: ProductVariant
    color: str | None = None
    entries: list[_Entry] = field(default_factory=list)


@dataclass
class _Missing:
    """Target pixels of a group outside the frames of its full records.

    (``full``), of all its records (``any``) and of the full records of each
    campaign alone (``campaigns``) - counters of ``_measure``.
    """

    full: int
    any: int
    campaigns: dict[str, int]


def check_availability(
    *,
    product: str | None,
    country: str | None = None,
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
    """Report which data the sources have for an area - nothing is downloaded.

    Parameter names and values are the flags of ``elevation availability`` and
    ``imagery availability`` in ``snake_case``: ``product`` (``nmt``, ``nmpt``,
    ``laz``; ``orto``, only in PL), one area choice
    (``sheet`` - a PL or CZ sheet code, ``bbox`` in any supported CRS,
    ``geometry`` SHP/GPKG with ``layer``), ``country`` (``pl``, ``cz`` or
    ``auto``; required with ``bbox``/``geometry``, a sheet code names its
    country), ``year`` or ``years`` as in ``download_data`` (the index layers
    outside them are not queried). ``cache``:
    ``True`` = default metadata cache in the current directory, a
    ``MetadataCache`` = that cache, ``False`` = none; ``force`` asks the
    services again (and overwrites the cache). ``on_notice`` receives each
    notice when it is emitted.

    ``country="auto"`` reports the PL and CZ parts of the area (rectangular
    country envelopes, ``split_bbox_by_country``; a geometry: PL its
    features, CZ the part of its envelope); a part that cannot be checked
    while the other one was is a ``CHECK_FAILED`` warning and ``ok=False``.
    Year bounds are PL-only (CUZK publishes no survey years): with ``cz`` or
    a CZ sheet code they are a ``ValidationError``; with ``auto`` they narrow
    the request to PL (``AUTO_NARROWED_TO_PL``) or, for an area only in CZ,
    are a ``ValidationError`` - as the PL-only choices of ``download_data``.

    Raises
    ------
    ValidationError
        Invalid or missing choice (before the network; texts name the CLI
        flags as in ``download_data``), year bounds without a layer in the
        index (after GetCapabilities), or an SM5 code missing in the index.
    ParseError
        Malformed sheet code.
    DownloadError
        An index, PRG or CUZK request failed (``auto``: of every country) -
        never an empty report. A CZ file answering 404 is a sheet without a
        file, any other failure is this error.
    """
    request = _validated(product, country, sheet, bbox, geometry, layer, year, years)
    require_bool(force, "--force")  # library calls only
    sink = NoticeSink(on_notice)
    layer_name = (
        resolve_geometry_layer(request.geometry, layer, sink)
        if request.geometry is not None
        else None
    )
    parts = _parts(request, layer_name, sink)
    sessions = SessionPerThread(None)
    areas: list[AvailabilityArea] = []
    combinations: list[AvailabilityCombination] = []
    failed: list[tuple[str, DownloadError]] = []
    with open_cache(cache, force=force, on_notice=sink.add) as metadata:
        for code in parts.countries:
            try:
                if code == "CZ":
                    assert parts.cz is not None
                    area, found = _check_cz(request, parts.cz, sessions, metadata, sink)
                else:
                    assert parts.pl is not None
                    area, found = _check_pl(request, parts.pl, sessions, metadata, sink)
            except DownloadError as error:
                if len(parts.countries) == 1:
                    raise
                failed.append((code, error))
                continue
            areas.append(area)
            combinations.extend(found)
    if failed and len(failed) == len(parts.countries):
        raise failed[0][1]
    for code, failure in failed:
        text = message(
            "availability.auto_part_failed",
            code=code,
            failure=reason(failure),
            countries=", ".join(a.country for a in areas),
        )
        sink.emit("warning", CHECK_FAILED, ascii_text(text))
    return AvailabilityReport(
        request=_request_payload(request, layer_name),
        checked_at=utc_text(_clock.now()),
        areas=tuple(areas),
        combinations=tuple(combinations),
        failed=tuple(
            UnitFailure(
                code,
                code,
                ascii_text(reason(error)),
                failure_kind(error, "country"),
            )
            for code, error in failed
        ),
        notices=sink.notices,
        ok=not failed,
    )


def _check_pl(
    request: _Request,
    part: _PlPart,
    sessions: SessionPerThread,
    metadata: MetadataCache | None,
    sink: NoticeSink,
) -> tuple[AvailabilityArea, list[AvailabilityCombination]]:
    """Check the PL part: GUGiK WFS indexes of the product and the PRG land mask."""
    areas, envelope = part.areas, part.envelope
    services = _services(request.product)
    typed = [
        (service, _feature_types(service, sessions, metadata)) for service in services
    ]
    selected = [
        (
            service,
            [
                name
                for name in types
                if in_year_range(type_year(name), request.min_year, request.max_year)
            ],
        )
        for service, types in typed
    ]
    if not any(chosen for _, chosen in selected):
        raise _no_layer_error(request, typed)
    answers = [
        (service, _index_entries(service, chosen, envelope, sessions, metadata))
        for service, chosen in selected
        if chosen
    ]
    refused = _cutouts_refused(request, typed, answers, envelope)
    mask = _land_mask(envelope, sessions, metadata)
    groups, unsupported = _group(request.product, answers, areas)
    known = groups
    if request.product == "laz" and groups:
        # The download judges a year by the newest cover of all years.
        unasked = [
            (service, [name for name in types if name not in chosen])
            for (service, types), (_, chosen) in zip(typed, selected, strict=True)
        ]
        rest = [
            (service, _index_entries(service, names, envelope, sessions, metadata))
            for service, names in unasked
            if names
        ]
        if rest:
            known, _ = _group(request.product, [*answers, *rest], areas)
    area_px, land_px, target_px, measured = _measure(
        areas,
        envelope,
        mask,
        groups,
        inner=part.measured,
    )
    if unsupported:
        sink.emit("info", INDEX_UNSUPPORTED, _unsupported_text(unsupported))
    area = AvailabilityArea(
        country="PL",
        crs="EPSG:2180",
        bounds=(
            float(envelope.min_x),
            float(envelope.min_y),
            float(envelope.max_x),
            float(envelope.max_y),
        ),
        area_m2=float(area_px),
        land_m2=float(land_px),
    )
    # one grid selection per sheet system and scale for all the hints
    select = functools.cache(functools.partial(_selected_sheets, request))
    found = [
        _combination(
            request,
            group,
            (land_px, target_px),
            measure,
            areas,
            select,
            chosen=_chosen(group, groups),
            other_years=others,
            cutout_refused=refused.get(group.vertical_crs),
        )
        for group, measure, others in zip(
            groups,
            measured,
            _other_years(request.product, groups, areas, known),
            strict=True,
        )
    ]
    if found and land_px == 0:
        sink.emit("info", NO_LAND, _NO_LAND)
    return area, found


# =============================================================================
# Request
# =============================================================================


def _validated(
    product: str | None,
    country: str | None,
    sheet: str | None,
    bbox: BBox | None,
    geometry: str | Path | None,
    layer: str | None,
    year: int | None,
    years: str | None,
) -> _Request:
    """Run the checks before the network, with the texts of ``download_data``.

    Year bounds are PL-only: with ``cz`` (or a CZ sheet code) they are a
    ``ValidationError``; ``auto`` resolves them in ``_parts`` once the
    countries of the area are known.
    """
    from kartograf.core.parser_registry import detect_system

    country = canonical_country(country)
    bbox = canonical_bbox(bbox)
    validate_area_choice(sheet, bbox, geometry, layer)
    choices = product_choices(_PRODUCTS)
    if product is None:
        raise ValidationError(
            message("availability.product_required", choices=choices),
            option="product",
            allowed=_PRODUCTS,
            reason="missing_option",
        )
    if product not in _PRODUCTS:
        raise ValidationError(
            message("availability.product_unknown", product=product, choices=choices),
            option="product",
            allowed=_PRODUCTS,
        )
    if sheet is None and country is None:
        raise ValidationError(
            message(
                "availability.country_required_area", country_choices=COUNTRY_CHOICES
            ),
            option="country",
            allowed=tuple(AVAILABILITY_COUNTRIES),
            reason="missing_option",
        )
    if country is not None and country not in AVAILABILITY_COUNTRIES:
        raise ValidationError(
            message(
                "availability.country_unsupported",
                country=country,
                country_choices=COUNTRY_CHOICES,
            ),
            option="country",
            allowed=tuple(AVAILABILITY_COUNTRIES),
        )
    parsed = cz_sheet = None
    if sheet is not None:
        # the registry ends with the pl1992 fallback (always matches)
        system = detect_system(sheet)
        if country not in (None, "auto") and country != system.country.lower():
            raise ValidationError(
                message(
                    "availability.sheet_country_mismatch",
                    sheet=sheet,
                    name=system.name,
                    country=system.country,
                    country_2=country,
                ),
                options=("sheet", "country"),
            )
        country = system.country.lower()
        if country == "pl":
            parsed = parse_sheet(sheet)
        else:
            cz_sheet = sheet.strip()
            if cz_sheet_system(cz_sheet) == "tm33":
                try:
                    ParserTM33(cz_sheet)  # ParseError: odd kilometres
                except ParseError as e:
                    e.option = "sheet"
                    raise
    assert country is not None
    if product in IMAGERY_AVAILABILITY_PRODUCTS and country != "pl":
        raise ValidationError(
            message("availability.orto_pl_only", country=country),
            option="country" if sheet is None else "sheet",
            allowed=("pl",) if sheet is None else (),
        )
    lo, hi = year_bounds(year, years)
    year_args = (
        ("year", "--year", year),
        ("years", "--years", years),
    )
    given_years = tuple(
        f"{flag} {value}" for _, flag, value in year_args if value is not None
    )
    if country == "cz" and given_years:
        raise option_error(
            _CZ_NO_YEARS, *(name for name, _, value in year_args if value is not None)
        )
    return _Request(
        product=product,
        country=country,
        sheet=parsed,
        cz_sheet=cz_sheet,
        bbox=bbox,
        geometry=Path(geometry) if geometry is not None else None,
        layer=layer,
        min_year=lo,
        max_year=hi,
        years=given_years,
    )


def _request_payload(request: _Request, layer_name: str | None) -> dict[str, Any]:
    """Build the ``AvailabilityReport.request`` payload.

    Product, country (a sheet code: its country), area (as the sidecar ``request``),
    year bounds.
    """
    payload: dict[str, Any] = {"product": request.product, "country": request.country}
    if request.sheet is not None:
        payload["sheet"] = request.sheet.sheet
    elif request.cz_sheet is not None:
        payload["sheet"] = request.cz_sheet
    elif request.bbox is not None:
        payload["bbox"] = bbox_coords(request.bbox)
        payload["crs"] = request.bbox.crs
    else:
        payload["geometry"] = str(request.geometry)
        payload["layer"] = layer_name
    payload["min_year"] = request.min_year
    payload["max_year"] = request.max_year
    return payload


def _explicit_area(request: _Request, layer_name: str | None) -> BBox | None:
    """Return the area of a request for ONE country (``pl``/``cz``).

    The bbox or the envelope of the geometry, which must reach the envelope of that
    country (``outside_country``, the check of ``download_data``) - numbers in
    another CRS than ``--crs`` says or swapped axes would otherwise reach the
    index and come back as an empty report. ``None``: a PL sheet code (its frame is
    in PL) or ``auto`` (``_parts`` splits the area by the countries).
    """
    if request.country not in ("pl", "cz") or request.sheet is not None:
        return None
    option = "bbox" if request.geometry is None else "geometry"
    if request.bbox is not None:
        area = request.bbox
    else:
        assert request.geometry is not None
        area = geometry_envelope(request.geometry, layer_name)
        if request.country == "cz":  # PL keeps the area of each feature
            require_geometry_area(area, message("availability.availability_report"))
    error = outside_country(area, request.country.upper(), flag=f"--{option}")
    if error is not None:
        raise ValidationError(error, option=option)
    return area


def _parts(request: _Request, layer_name: str | None, sink: NoticeSink) -> _Parts:
    """Return the countries of the request and the area of each part.

    Before the network; a ``TransformError`` fails the request.

    ``auto`` splits the bbox (a geometry: its envelope) by the rectangular
    country envelopes as ``download_data`` does (``split_bbox_by_country``);
    the PL part of a geometry stays its features, the CZ part is clipped per
    sheet system in ``_cz_area``. ``cz`` takes the bbox or the geometry
    envelope as given (the LAZ download of an area).
    Year bounds narrow an area reaching both countries to PL
    (``AUTO_NARROWED_TO_PL``, as the PL-only LAZ flags of ``download_data``).
    """
    if request.cz_sheet is not None:
        return _Parts(("CZ",), None, _CzPart(None, request.cz_sheet))
    explicit = _explicit_area(request, layer_name)
    if request.country == "pl":
        return _Parts(("PL",), _pl_part(request, layer_name), None)
    if request.country == "cz":
        assert explicit is not None
        return _Parts(("CZ",), None, _CzPart(explicit))
    if request.geometry is not None:
        area = geometry_envelope(request.geometry, layer_name)
    else:
        assert request.bbox is not None
        area = request.bbox
    split = split_bbox_by_country(area, cz_crs=_CZ_CRS)
    countries = tuple(code for code in ("PL", "CZ") if code in split)
    if request.geometry is not None and "CZ" in countries:
        require_geometry_area(area, message("availability.availability_report"))
    if not countries:
        raise ValidationError(
            message("availability.area_no_country"),
            option="bbox" if request.geometry is None else "geometry",
        )
    if request.years and "CZ" in countries:
        if "PL" not in countries:
            raise option_error(
                _CZ_NO_YEARS, *(option_name(text.split()[0]) for text in request.years)
            )
        sink.emit(
            "info",
            AUTO_NARROWED_TO_PL,
            message("availability.auto_narrowed_to_pl", years=", ".join(request.years)),
        )
        countries = ("PL",)
    pl = None
    if "PL" in countries:
        part = None if request.geometry is not None else split["PL"].bbox
        pl = _pl_part(request, layer_name, part)
    cz = _CzPart(area, clip=True) if "CZ" in countries else None
    return _Parts(countries, pl, cz)


def _pl_part(
    request: _Request, layer_name: str | None, bbox: BBox | None = None
) -> _PlPart:
    """Return the PL area as convex (E, N) polygons in EPSG:2180.

    The area a download of the same choice covers: the sheet frame (LAZ too: tiles
    of the frame, not of its envelope), the rectangle as it was given
    (``rectangle_areas``; ``bbox``: the PL part of ``auto``), NMT/NMPT the features of
    the geometry file - a polygon its own convex pieces, a point or a line its envelope
    (``read_feature_areas``: the sheets the features meet, ADR-058) -, LAZ the envelope
    of the rectangle or of the whole geometry (tiles of one bbox).
    """

    def alone(areas: list[Polygon]) -> _PlPart:
        return _PlPart(areas, area_envelope(areas), areas)

    from kartograf.core.geometry import (
        bbox_areas,
        get_overall_bbox,
        read_feature_areas,
        read_feature_bboxes,
    )

    laz = request.product == "laz"
    if request.sheet is not None:
        frame = sheet_frame_2180(request.sheet.sheet)
        inner = _inner(frame)
        measured = [] if inner is None else [inner]
        return _PlPart([frame], area_envelope([frame]), measured)
    area = bbox if bbox is not None else request.bbox
    if area is not None:
        b = bbox_to_2180(area)
        if laz or area.crs == "EPSG:2180" or is_czech_crs(area.crs):
            return _PlPart([rectangle(*b[:4])], b, [rectangle(*b[:4])])
        areas = bbox_areas(area)
        return _PlPart(areas, b, bbox_areas(area, rim_m=EDGE_TOLERANCE_M) or areas)
    assert request.geometry is not None
    boxes = read_feature_bboxes(request.geometry, layer_name, "EPSG:2180")
    if not boxes:
        raise ValidationError(
            message("availability.layer_no_features", name=request.geometry.name),
            option="geometry",
        )
    if laz:
        b = get_overall_bbox(request.geometry, layer=layer_name, target_crs="EPSG:2180")
        require_geometry_area(b, message("availability.availability_report"))
        return alone([rectangle(b.min_x, b.min_y, b.max_x, b.max_y)])
    if not any(b.min_x < b.max_x and b.min_y < b.max_y for b in boxes):
        # sheets per feature: points and axis-parallel lines add no area
        overall = get_overall_bbox(
            request.geometry, layer=layer_name, target_crs="EPSG:2180"
        )
        raise geometry_area_error(overall, message("availability.availability_report"))
    return alone(read_feature_areas(request.geometry, layer_name))


# =============================================================================
# Index and land mask (network or cache)
# =============================================================================


def _services(product: str) -> list[_Service]:
    """WFS index services of the product (registry order, one per endpoint)."""
    if product == "orto":
        return [_Service(None, ORTO_INDEX)]
    found: dict[str, _Service] = {}
    for variant in variants(product=product, country="PL"):
        if variant.index_ref is not None and variant.vertical_crs is not None:
            found.setdefault(
                variant.index_ref.endpoint,
                _Service(variant.vertical_crs, variant.index_ref),
            )
    return list(found.values())


def _index(service: _Service, sessions: SessionPerThread) -> WfsIndex:
    return WfsIndex(
        sessions.get,
        service.ref.endpoint,
        service.ref.layer_prefix,
        timeout=_TIMEOUT,
        retries=MAX_RETRIES,
    )


def _feature_types(
    service: _Service, sessions: SessionPerThread, cache: MetadataCache | None
) -> list[str]:
    """Yearly feature types of the service (GetCapabilities or the cache)."""
    return cached_feature_types(_index(service, sessions), cache)


def _no_layer_error(
    request: _Request, typed: list[tuple[_Service, list[str]]]
) -> ValidationError:
    """Year bounds outside every layer of the product's services."""
    name = request.product.upper()
    available = "; ".join(
        (f"{service.vertical_crs}: " if service.vertical_crs is not None else "")
        + ", ".join(str(y) for y in sorted({type_year(t) for t in types}, reverse=True))
        for service, types in typed
    )
    return option_error(
        message(
            "availability.index_no_vintage",
            flags=", ".join(request.years),
            name=name,
            year_range_label=year_range_label(request.min_year, request.max_year),
            available=available,
        ),
        *(option_name(text.split()[0]) for text in request.years),
    )


def _mm(bbox: BBox) -> str:
    """Cache key part: the envelope in whole millimetres."""
    return ",".join(
        str(round(value * 1000))
        for value in (bbox.min_x, bbox.min_y, bbox.max_x, bbox.max_y)
    )


def _index_entries(
    service: _Service,
    types: list[str],
    envelope: BBox,
    sessions: SessionPerThread,
    cache: MetadataCache | None,
) -> list[_Entry]:
    """Every record of ``types`` in the envelope (one GetFeature, all pages).

    The answer goes through the cache as the index gave it
    (``area_features``), the entry the sheet download reads too (ADR-056).
    """
    parse = _sheet_entry
    if service.ref == ORTO_INDEX:
        parse = _orto_entry
    elif service.ref.layer_prefix.endswith("LIDAR"):
        parse = _laz_entry
    return [
        parse(feature)
        for feature in area_features(_index(service, sessions), envelope, types, cache)
    ]


def _sheet_entry(feature: ET.Element) -> _Entry:
    """Entry of an NMT/NMPT feature (the record parser of the sheet download)."""
    layer = localname(feature.tag)
    footprint = feature_footprint(feature)
    record = parse_index_feature(feature)
    if record is None:
        issue = index_feature_issue(feature) or "url"
        crs = parse_pl_system(feature_text(feature, "uklad_xy"))
        return _Entry(
            layer=layer,
            year=type_year(layer),
            sheet=feature_text(feature, "godlo") or "-",
            system=crs[0] if crs else None,
            resolution_m=metres(feature_text(feature, "char_przestrz")),
            format=feature_text(feature, "format"),
            url=feature_text(feature, "url_do_pobrania") or "",
            full=None,
            date=time_position(feature, "akt_data") or "",
            published=time_position(feature, "dt_pzgik"),
            campaign=feature_text(feature, "nr_zglosz"),
            density=None,
            footprint=footprint,
            issue=issue,
        )
    return _Entry(
        layer=layer,
        year=type_year(layer),
        sheet=record.sheet,
        system=record.system,
        resolution_m=record.resolution_m,
        format=record.file_format,
        url=record.url,
        full=record.full_sheet,
        date=record.aktualnosc,
        published=record.dt_pzgik,
        campaign=record.raw.get("numerZgloszeniaPracy"),
        density=None,
        footprint=footprint or sheet_frame_2180(record.sheet),
        issue=None if record.system is not None else "crs",
    )


def _orto_entry(feature: ET.Element) -> _Entry:
    """Entry of an orthophotomap feature: ``piksel`` (m) and ``kolor`` of its own."""
    return replace(
        _sheet_entry(feature),
        resolution_m=metres(feature_text(feature, "piksel")),
        format="TIFF",
        color=feature_text(feature, "kolor"),
    )


def _laz_entry(feature: ET.Element) -> _Entry:
    """Entry of a LAZ feature (the tile parser of the LAZ download)."""
    layer = localname(feature.tag)
    tile = laz_tile(feature)
    url = tile.url if tile is not None else feature_text(feature, "url_do_pobrania")
    footprint = feature_footprint(feature)
    if (
        tile is not None
        and footprint is None
        and not any(
            math.isnan(v) for v in (tile.min_x, tile.min_y, tile.max_x, tile.max_y)
        )
    ):
        footprint = rectangle(tile.min_x, tile.min_y, tile.max_x, tile.max_y)
    if tile is None:
        issue: str | None = "url" if not (url or "").startswith("https://") else "crs"
    else:
        issue = None if tile.url.startswith("https://") else "url"
    return _Entry(
        layer=layer,
        year=type_year(layer),
        sheet=tile.sheet if tile is not None else feature_text(feature, "godlo") or "-",
        system=tile.system if tile is not None else None,
        resolution_m=None,
        format=feature_text(feature, "format") or "LAZ",
        url=url or "",
        full=tile.full_sheet if tile is not None else None,
        date=time_position(feature, "akt_data") or "",
        published=time_position(feature, "dt_pzgik"),
        campaign=feature_text(feature, "nr_zglosz"),
        density=tile.density if tile is not None else None,
        footprint=footprint,
        issue=issue,
    )


def _land_mask(
    envelope: BBox, sessions: SessionPerThread, cache: MetadataCache | None
) -> LandMask:
    """PRG land mask of the envelope (PRG WFS or the cache).

    The country is one entry for every envelope, its sea one for each.
    """
    if cache is None:
        return fetch_land_mask(envelope, session=sessions.get(), timeout=_TIMEOUT)
    key = f"prg-sea|{_mm(envelope)}"
    country, sea = cache.get_index_area(_COUNTRY_KEY), cache.get_index_area(key)
    known = tuple(country) if isinstance(country, list) else ()
    if known and isinstance(sea, list):
        return LandMask(country=known, water=tuple(sea))
    mask = fetch_land_mask(
        envelope, session=sessions.get(), timeout=_TIMEOUT, country=known
    )
    if not known:
        cache.set_index_area(_COUNTRY_KEY, mask.country)
    cache.set_index_area(key, mask.water)
    return mask


# =============================================================================
# Combinations
# =============================================================================


def _member(entry: _Entry, areas: Sequence[Polygon]) -> bool:
    """Check whether the record's frame overlaps the area by more than an edge sliver.

    A record without a frame counts: the server matched it to the envelope.
    """
    if entry.footprint is None:
        return entry.issue is not None
    return any(overlaps_area(entry.footprint, area) for area in areas)


def _label(resolution_m: float | None) -> str | None:
    return (
        None if resolution_m is None else resolution_label(Decimal(repr(resolution_m)))
    )


def _group(
    product: str,
    answers: list[tuple[_Service, list[_Entry]]],
    areas: Sequence[Polygon],
) -> tuple[list[_Group], dict[tuple[Any, ...], dict[str, Any]]]:
    """Group the records of the area into combinations; the rest by reason."""
    groups: dict[tuple[Any, ...], _Group] = {}
    unsupported: dict[tuple[Any, ...], dict[str, Any]] = {}
    found: dict[tuple[Any, ...], ProductVariant | None] = {}
    for service, entries in answers:
        for entry in entries:
            if not _member(entry, areas):
                continue
            reason, variant = _variant(product, service.vertical_crs, entry, found)
            if variant is None or entry.system is None:
                label = _label(entry.resolution_m)
                name = (entry.format or message("providers.no_format")).strip()
                if reason == "file":
                    suffix = entry.url.rsplit("/", 1)[-1].rsplit(".", 1)[-1]
                    name = message(
                        "availability.name_file_suffix", name=name, suffix=suffix
                    )
                slot = unsupported.setdefault(
                    (service.vertical_crs or "", name, label or "", reason or "crs"),
                    {"years": set(), "sheets": set()},
                )
                slot["years"].add(entry.year)
                slot["sheets"].add(entry.sheet)
                continue
            key = (
                entry.year,
                entry.system,
                variant.source,
                service.vertical_crs,
                entry.color,
                variant.resolution_m if entry.color is not None else None,
            )
            group = groups.get(key)
            if group is None:
                group = groups[key] = _Group(
                    entry.year,
                    entry.system,
                    service.vertical_crs,
                    variant,
                    entry.color,
                )
            group.entries.append(entry)
    ordered = sorted(groups.values(), key=_group_order)
    return ordered, unsupported


def _orto_variant(entry: _Entry) -> tuple[str | None, ProductVariant | None]:
    """Return the variant of an orthophotomap record: a GeoTIFF of its own pixel."""
    if not entry.url.lower().endswith(".tif"):
        return "file", None
    if entry.color not in _COLORS or entry.resolution_m is None:
        return "registry", None
    return None, ProductVariant(
        source=_ORTO_KEY,
        product="orto",
        country="PL",
        resolution_m=Decimal(repr(entry.resolution_m)),
        vertical_crs=None,
        format="TIFF",
        systems=("1992", "2000"),
        channel=TransportKind.WFS,
        index_ref=ORTO_INDEX,
    )


def _variant(
    product: str,
    vertical_crs: str | None,
    entry: _Entry,
    found: dict[tuple[Any, ...], ProductVariant | None],
) -> tuple[str | None, ProductVariant | None]:
    """``(reason, variant)``: the registered variant of a record, else why not."""
    if entry.issue is not None:
        return entry.issue, None
    if product == "orto":
        return _orto_variant(entry)
    if product == "laz":
        laz = variants(product="laz", country="PL", vertical_crs=vertical_crs)
        return (None, laz[0]) if laz else ("registry", None)
    token = source_format(entry.format, entry.url)
    if token is None:
        known = {f.index_name for f in FORMATS}
        return ("file" if (entry.format or "").strip() in known else "format"), None
    label = _label(entry.resolution_m)
    key = (product, vertical_crs, token, label)
    if key not in found:
        found[key] = next(
            (
                v
                for v in variants(
                    product=product,
                    country="PL",
                    vertical_crs=vertical_crs,
                    format=token,
                )
                if v.label == label
            ),
            None,
        )
    variant = found[key]
    return (None, variant) if variant is not None else ("registry", None)


def _group_order(group: _Group) -> tuple[Any, ...]:
    """Year descending, then sheet system, resolution, height system, format."""
    value = group.variant.resolution_m
    return (
        -group.year,
        group.system,
        value is None,
        value if value is not None else Decimal(0),
        group.vertical_crs or "",
        _COLORS.index(group.color) if group.color is not None else 0,
        _FORMAT_ORDER.get(group.variant.format, len(_FORMAT_ORDER)),
    )


def _inner(area: Polygon) -> Polygon | None:
    """Return the area without its ``EDGE_TOLERANCE_M`` rim (``None``: narrower).

    Used for a sheet request: its area is the sheet frame computed here,
    while the index records carry the GUGiK frame of the same sheet - the
    two differ by centimetres (sampled curved edges), which must not turn
    into uncovered pixels along the frame. Frames are compared up to the
    tolerance of the record membership.
    """
    ox, oy = area[0]
    local = normalize_convex((x - ox, y - oy) for x, y in area)
    if local is None or polygon_area(local) <= AREA_EPS:
        return None
    inner = expand_convex(local, -EDGE_TOLERANCE_M)
    if polygon_area(inner) <= AREA_EPS:
        return None
    return tuple((x + ox, y + oy) for x, y in inner)


def _measure(
    areas: Sequence[Polygon],
    envelope: BBox,
    mask: LandMask,
    groups: list[_Group],
    *,
    inner: Sequence[Polygon],
) -> tuple[int, int, int, list[_Missing]]:
    """Measure the area, its land and the target on the 1 m grid.

    Return ``(area_px, land_px, target_px, [missing per group])`` on the 1 m grid of
    the envelope (pixel = 1 m2), without its pixels (``grid_spans``), in strips of
    ``_STRIP_ROWS`` rows.

    ``area_px``/``land_px`` measure the whole area; the coverage of the
    combinations is measured on ``target``, the land of ``inner`` (the areas, or
    without their rim: ``_PlPart.measured``).

    The combinations and their campaigns share most frames and often all of them,
    so a frame is laid on the grid once and each set of frames is counted once.
    """
    x0, x1 = math.floor(envelope.min_x), math.ceil(envelope.max_x)
    y0, y1 = math.floor(envelope.min_y), math.ceil(envelope.max_y)
    width, height = max(1, x1 - x0), max(1, y1 - y0)
    outline = edges_of([area] for area in areas)
    inside_rim = outline if inner is areas else edges_of([area] for area in inner)
    country, water = edges_of(mask.country_rings()), edges_of(mask.water_rings())

    numbers: dict[Polygon, int] = {}
    missing: dict[frozenset[int], int] = {}

    def frames(entries: Iterable[_Entry]) -> frozenset[int]:
        """Give the frames of ``entries`` their numbers and note the set."""
        found = frozenset(
            numbers.setdefault(e.footprint, len(numbers))
            for e in entries
            if e.footprint is not None
        )
        missing[found] = 0
        return found

    sets = []
    for group in groups:
        full = [e for e in group.entries if e.full is True]
        campaigns = {
            campaign: frames(e for e in full if e.campaign == campaign)
            for campaign in _campaigns(group)
        }
        sets.append((frames(full), frames(group.entries), campaigns))
    edges = edges_of([frame] for frame in numbers)
    of_set = {found: np.isin(np.arange(len(numbers)), list(found)) for found in missing}

    area_px = land_px = target_px = 0
    for top in range(0, height, _STRIP_ROWS):
        grid = Grid(x0, y1 - top, width, min(_STRIP_ROWS, height - top))
        inside = grid.union(outline)
        poland, sea = grid.union(country), grid.union(water)
        land = inside.also(poland).also(sea, held=False)
        area_px += land.count() + inside.also(sea).count()
        land_px += land.count()
        target = land
        if inside_rim is not outline:
            target = land.also(grid.union(inside_rim))
        target_px += target.count()
        frame, start, end = grid.spans(edges)
        order = np.argsort(start)
        frame = frame[order]
        # counted along the pixels of the target alone, a span is what it covers
        start, end = target.before(start[order]), target.before(end[order])
        for found, among in of_set.items():
            chosen = among[frame]
            missing[found] += target.count() - covered(start[chosen], end[chosen])
    return (
        area_px,
        land_px,
        target_px,
        [
            _Missing(
                missing[full],
                missing[every],
                {campaign: missing[found] for campaign, found in campaigns.items()},
            )
            for full, every, campaigns in sets
        ],
    )


def _campaigns(group: _Group) -> tuple[str, ...]:
    """Survey work ids of the records of a group (sorted)."""
    return tuple(sorted({e.campaign for e in group.entries if e.campaign}))


def _full_m2(land_px: int, target_px: int, missing: int) -> float:
    """Return the land in the frames of full records.

    The covered share of ``target`` applied to the land, rounded down - ``land_px``
    exactly when nothing is missing, 0 when nothing is covered (``target`` may be
    without the rim of the area, which belongs to the land).
    """
    if missing == 0:
        return float(land_px)
    return float(land_px * (target_px - missing) // target_px)


def _span(values: list[str]) -> tuple[str, str] | None:
    present = sorted(v for v in values if v)
    return (present[0], present[-1]) if present else None


def _segment(
    source: str, system: str, vertical_crs: str | None, color: str | None = None
) -> str:
    """Return the store segment a download of a combination writes into."""
    segment = get_source(source).storage_subdir.replace("{system}", system)
    if vertical_crs is not None:
        segment = segment.replace("{vcrs}", vertical_crs.lower())
    if color not in (None, _COLORS[0]):  # as ``storage_variant`` of the provider
        segment += "_" + re.sub(r"[^a-z0-9]", "", str(color).lower())
    return segment


def _chosen(group: _Group, groups: Sequence[_Group]) -> bool:
    """Whether ``imagery download`` takes the records of ``group``.

    It fetches RGB, PL-1992 only in 1:10000 sheets (a coarser code means those of
    its area) and has no choice of the pixel: of a year it takes the newest record
    of a sheet, whatever its pixel. Always true of the other products.
    """
    if group.color is None:
        return True
    if group.color != _COLORS[0]:
        return False
    if group.system == "1992" and any(
        SheetParser(e.sheet).scale != "1:10000" for e in group.entries
    ):
        return False
    rivals = [
        g
        for g in groups
        if (g.year, g.system, g.color) == (group.year, group.system, group.color)
    ]
    if len(rivals) == 1:
        return True
    own = {id(e) for e in group.entries}
    every: dict[str, list[_Entry]] = {}
    for entry in (e for g in rivals for e in g.entries):
        every.setdefault(entry.sheet, []).append(entry)
    return all(
        id(record) in own
        for sheet in {e.sheet for e in group.entries}
        for record in _sheet_records(every[sheet])
    )


def _combination(
    request: _Request,
    group: _Group,
    land: tuple[int, int],
    missing: _Missing,
    areas: Sequence[Polygon],
    select: Callable[[str, str], frozenset[str]],
    *,
    chosen: bool = True,
    other_years: tuple[str, ...] = (),
    cutout_refused: bool | None = None,
) -> AvailabilityCombination:
    """Build the combination of a group of records, its sheets and download hint.

    The records the hint downloads are carried too; ``land`` = ``(land_px,
    target_px)``. Not ``chosen``: no command downloads the group (`_chosen`).
    """
    by_sheet: dict[str, list[_Entry]] = {}
    for entry in group.entries:
        by_sheet.setdefault(entry.sheet, []).append(entry)
    full = sorted(
        s for s, rows in by_sheet.items() if any(r.full is True for r in rows)
    )
    partial = sorted(s for s in by_sheet if s not in full)
    variant = group.variant
    land_px, target_px = land
    if request.product == "laz":
        (area,) = areas  # LAZ: one area, as the tile selection of the download
        records = _laz_records(group.entries, area)
    else:
        records = [e for s in sorted(by_sheet) for e in _sheet_records(by_sheet[s])]
    return AvailabilityCombination(
        country="PL",
        product=request.product,
        source=variant.source,
        year=group.year,
        acquisition_dates=_span([e.date for e in group.entries]),
        published=_span([e.published or "" for e in group.entries]),
        campaigns=_campaigns(group),
        horizontal=_HORIZONTAL[group.system],
        resolution=variant.label,
        vertical_crs=group.vertical_crs,
        format=variant.format,
        densities=tuple(
            sorted({e.density for e in group.entries if e.density is not None})
        ),
        complete=missing.full == 0,
        sheets_full=tuple(full),
        sheets_partial=tuple(partial),
        sheets_missing=(),
        uncovered=missing.any > 0,
        uncovered_m2=float(missing.any),
        size_bytes=None,
        download_hint=(
            _download_hint(request, group, by_sheet, select)
            if chosen and not (request.product == "laz" and other_years)
            else ()
        ),
        full_m2=_full_m2(land_px, target_px, missing.full),
        sheet_records=tuple(_record(e) for e in records),
        campaign_coverage=tuple(
            AvailabilityCampaign(
                campaign=campaign,
                complete=count == 0,
                full_m2=_full_m2(land_px, target_px, count),
            )
            for campaign, count in missing.campaigns.items()
        ),
        color=group.color,
        segment=_segment(variant.source, group.system, group.vertical_crs, group.color),
        sheets_other_years=other_years,
        cutout_refused=cutout_refused,
    )


def _cutouts_refused(
    request: _Request,
    typed: Sequence[tuple[_Service, list[str]]],
    answers: Sequence[tuple[_Service, list[_Entry]]],
    envelope: BBox,
) -> dict[str | None, bool | None]:
    """Return ``cutout_refused`` by height system, for those with an image."""
    if request.product not in CUTOUT_PRODUCTS or request.sheet is not None:
        return {}
    last = request.max_year
    newest = {
        service.vertical_crs
        for service, types in typed
        if last is None or all(type_year(name) <= last for name in types)
    }
    first = request.min_year
    older = {
        service.vertical_crs
        for service, types in typed
        if first is not None and any(type_year(name) < first for name in types)
    }
    # An older coarse grid may be the newest one of a part: not asked, not known.
    return {
        service.vertical_crs: coarser_edition(
            (
                Edition(e.date, e.resolution_m, e.full, e.footprint)
                for e in entries
                if e.resolution_m is not None
                and e.footprint is not None
                and is_grid(e.format, e.url)
            ),
            envelope,
        )
        is not None
        or (None if service.vertical_crs in older else False)
        for service, entries in answers
        if service.vertical_crs in newest
        and service.vertical_crs is not None
        and wcs_variant(request.product, service.vertical_crs) is not None
    }


def _other_years(
    product: str,
    groups: Sequence[_Group],
    areas: Sequence[Polygon],
    known: Sequence[_Group],
) -> list[tuple[str, ...]]:
    """Return ``sheets_other_years`` of each group (LAZ: among ``known``)."""
    if product == "laz":
        (area,) = areas  # LAZ: one area, as the tile selection of the download
        return _other_years_of_tiles(groups, area, known)
    kinds = [
        # the orthophotomap has no choice of the pixel
        (g.system, g.color) if product == "orto" else (g.system, g.variant)
        for g in groups
    ]
    sheets = [{entry.sheet for entry in group.entries} for group in groups]
    every: dict[tuple[Any, ...], set[str]] = {}
    of_year: dict[tuple[Any, ...], set[str]] = {}
    for group, kind, own in zip(groups, kinds, sheets, strict=True):
        every.setdefault(kind, set()).update(own)
        of_year.setdefault((group.year, *kind), set()).update(own)
    return [
        tuple(sorted(every[kind] - of_year[(group.year, *kind)]))
        for group, kind in zip(groups, kinds, strict=True)
    ]


def _other_years_of_tiles(
    groups: Sequence[_Group], area: Polygon, known: Sequence[_Group]
) -> list[tuple[str, ...]]:
    """Return ``sheets_other_years`` of the LAZ groups; ``known``: those of all years.

    By the rule of the download: it selects the tiles of a year in one height system,
    of both sheet systems, and refuses the year when they leave a part of the newest
    cover of all years uncovered.
    """
    tiles: dict[str | None, list[LazTile]] = {}
    for group in known:
        found = tiles.setdefault(group.vertical_crs, [])
        found.extend(_laz_tile_of(entry) for entry in group.entries)
    newest = {
        system: select_newest_cover(found, area) for system, found in tiles.items()
    }
    lacking: dict[tuple[str | None, int], tuple[str, ...]] = {}
    for system, year in {(g.vertical_crs, g.year) for g in groups}:
        own = select_newest_cover([t for t in tiles[system] if t.year == year], area)
        lacking[system, year] = tuple(
            sorted(
                {
                    tile.sheet
                    for tile, _ in uncovered_tiles(newest[system], own, area)
                    if tile.year != year
                }
            )
        )
    return [lacking[group.vertical_crs, group.year] for group in groups]


def _record(entry: _Entry) -> AvailabilityRecord:
    return AvailabilityRecord(
        sheet=entry.sheet,
        campaign=entry.campaign,
        acquisition_date=entry.date or None,
        published=entry.published,
        full_sheet=entry.full,
        url=entry.url,
    )


def _sheet_records(rows: list[_Entry]) -> list[_Entry]:
    """Return the records of one sheet that a download of the year takes.

    (ADR-028 order, newest first): the newest one and, when it is not full while a
    full one exists, the newest full one (``--full-sheet``, ADR-033).
    """
    ordered = sorted(rows, key=lambda r: (r.date, r.published or "", r.url))
    newest = ordered[-1]
    if newest.full is True:
        return [newest]
    full = [r for r in ordered if r.full is True]
    return [newest, full[-1]] if full else [newest]


def _laz_tile_of(entry: _Entry) -> LazTile:
    """Return the tile of a LAZ record, as the coverage selection reads it."""
    xs = [x for x, _ in entry.footprint] if entry.footprint else [math.nan]
    ys = [y for _, y in entry.footprint] if entry.footprint else [math.nan]
    return LazTile(
        sheet=entry.sheet,
        url=entry.url,
        year=entry.year,
        density=entry.density,
        crs=None,
        min_x=min(xs),
        min_y=min(ys),
        max_x=max(xs),
        max_y=max(ys),
        footprint=entry.footprint,
        date=entry.date or None,
        full_sheet=entry.full,
    )


def _laz_records(entries: list[_Entry], area: Polygon) -> list[_Entry]:
    """Return the tiles of a LAZ group that the coverage selection keeps.

    (``select_newest_cover``, ADR-029), by sheet, newest first.
    """
    tiles: dict[int, tuple[LazTile, _Entry]] = {}
    for entry in entries:
        tile = _laz_tile_of(entry)
        tiles[id(tile)] = (tile, entry)
    selection = select_newest_cover([tile for tile, _ in tiles.values()], area)
    kept = [tiles[id(tile)][1] for tile in selection.tiles]
    kept.sort(key=lambda e: (e.date, e.density or 0, e.url), reverse=True)
    kept.sort(key=lambda e: e.sheet)
    return kept


def _unsupported_text(unsupported: dict[tuple[Any, ...], dict[str, Any]]) -> str:
    """``INDEX_UNSUPPORTED``: the records of the area Kartograf does not download."""
    parts = []
    for vertical_crs, name, label, why in sorted(unsupported):
        slot = unsupported[(vertical_crs, name, label, why)]
        years = ", ".join(str(y) for y in sorted(slot["years"], reverse=True))
        shown = f"{name} {label}" if label else name
        parts.append(
            message(
                "availability.unsupported_slot_summary",
                shown=shown,
                vertical_crs=vertical_crs,
                years=years,
                slot_sheets_count=len(slot["sheets"]),
                reason_text=_REASONS[why],
            )
        )
    return ascii_text(message("availability.unsupported_records_notice", parts=parts))


# =============================================================================
# CZ: CUZK index sheets and files (plan B, decision 9)
# =============================================================================


@dataclass(frozen=True)
class _Head:
    """Result of the ``HEAD`` of a CZ file (cached as JSON).

    ``found`` = HTTP 200 (``False``: 404 - the index sheet has no file),
    ``Last-Modified``, ``Content-Length``.
    """

    found: bool
    last_modified: str | None
    content_length: int | None


def _check_cz(
    request: _Request,
    part: _CzPart,
    sessions: SessionPerThread,
    metadata: MetadataCache | None,
    sink: NoticeSink,
) -> tuple[AvailabilityArea, list[AvailabilityCombination]]:
    """Check the CZ part: index sheets of every file channel and one ``HEAD`` per file.

    (in parallel) - nothing is downloaded.

    The sheets of a sheet system are those of the area in the CRS of the
    system (``_cz_area``; ``SheetIndex.file_sheets``, the rule of the LAZ
    download of an area); a sheet code is its own only sheet in its system.
    """
    files = _cz_files(request.product)
    index = SheetIndex(session=sessions.get(), cache=metadata)
    own: str | None = None
    own_sheets: tuple[_CzSheet, ...] = ()
    if part.sheet is not None:
        own = cz_sheet_system(part.sheet)
        area, own_sheets = _cz_code_sheets(index, part.sheet, own)
    else:
        assert part.bbox is not None
        area = part.bbox
    bounds = _cz_area(part, area, _CZ_CRS)
    # a sheet code: its frame; an area: the rectangle of the CZ part
    reported = area if part.sheet is not None else bounds
    sheets: dict[str, tuple[_CzSheet, ...]] = {}
    for system in dict.fromkeys(file.system for file in files):
        sheets[system] = (
            own_sheets
            if system == own
            else _cz_index_sheets(
                index, system, _cz_area(part, area, CZ_SYSTEM_CRS[system]), metadata
            )
        )
    heads = _heads(
        [file.url(s.sheet) for file in files for s in sheets[file.system]],
        sessions,
        metadata,
    )
    combinations = [
        _cz_combination(request, file, sheets[file.system], heads, reported)
        for file in files
        if sheets[file.system]
    ]
    service_only = _cz_service_only(request.product)
    # an ``auto`` part without any CUZK sheet (an area in PL inside the CZ
    # envelope) has no CZ data at all: nothing to say about the models
    if service_only is not None and any(sheets.values()):
        sink.emit("info", CZ_SERVICE_ONLY, service_only)
    area_cz = AvailabilityArea(
        country="CZ",
        crs=_CZ_CRS,
        bounds=(
            float(bounds.min_x),
            float(bounds.min_y),
            float(bounds.max_x),
            float(bounds.max_y),
        ),
        area_m2=_rect_area(reported),
        land_m2=_rect_area(reported),
    )
    return area_cz, combinations


def _cz_files(product: str) -> list[_CzFile]:
    """Return the file channels of the CZ variants of ``product``.

    The channels carry the native height system of their files (registry order) -
    the combinations of the report: NMT DMR 4G, NMPT DMP OK (S-JTSK/Bpv and
    ETRS89-TM33/EVRF2007), LAZ every model in both pairs.
    """
    found = []
    for variant in variants(product=product, country="CZ"):
        vertical_crs = variant.vertical_crs
        if variant.channel != TransportKind.DIRECT_FILES or vertical_crs is None:
            continue
        (system,) = variant.systems
        channel = channel_for(
            variant.source, TransportKind.DIRECT_FILES, CZ_SYSTEM_CRS[system]
        )
        native = vertical_crs_code(vertical_crs) in channel.vertical_crs_options
        if native and channel.endpoint is not None:
            found.append(_CzFile(variant, system, channel.endpoint, vertical_crs))
    return found


def _cz_service_only(product: str) -> str | None:
    """Build the ``CZ_SERVICE_ONLY`` notice.

    The CZ models of ``product`` without sheet files (DMR 5G, DMP 1G) - outside the
    report, still downloadable; ``None`` when every model has files (LAZ).
    """
    rows: dict[str, list[ProductVariant]] = {}
    for variant in variants(product=product, country="CZ"):
        if variant.model is not None:
            rows.setdefault(variant.model, []).append(variant)
    service = [
        (model, found)
        for model, found in rows.items()
        if all(v.channel != TransportKind.DIRECT_FILES for v in found)
    ]
    if not service:
        return None
    names = message(
        "availability.cz_models_list",
        models=[
            f"{CZ_MODELS[model][0]} ({found[0].label})" for model, found in service
        ],
    )
    have, are = (
        (
            message("availability.cz_have_singular"),
            message("availability.cz_are_singular"),
        )
        if len(service) == 1
        else (
            message("availability.cz_have_plural"),
            message("availability.cz_are_plural"),
        )
    )
    models = ", ".join(model for model, _ in service)
    return message(
        "availability.cz_service_only", names=names, have=have, are=are, models=models
    )


def _cz_area(part: _CzPart, area: BBox, crs: str) -> BBox:
    """Return the CZ part in ``crs`` as the LAZ download selects sheets.

    An ``auto`` area clipped to the CZ envelope straight into ``crs``
    (``country_bbox``), else the area (a sheet code: its frame) moved by
    ``_in_crs``.
    """
    if part.clip:
        return country_bbox(area, "CZ", auto=True, cz_crs=crs).bbox
    return _in_crs(area, crs)


def _in_crs(bbox: BBox, crs: str) -> BBox:
    """Move ``bbox`` to ``crs``.

    The same rectangle, or its envelope through the pinned operation
    (``bbox_to_crs``, as the LAZ download of an area).
    """
    if wkid(bbox.crs) == wkid(crs):
        return BBox(bbox.min_x, bbox.min_y, bbox.max_x, bbox.max_y, crs)
    return bbox_to_crs(bbox, crs)


def _rect_area(bbox: BBox) -> float:
    """Area of a rectangle in whole square metres."""
    return float(round((bbox.max_x - bbox.min_x) * (bbox.max_y - bbox.min_y)))


def _cz_sheet(sheet: str, frame: BBox) -> _CzSheet:
    return _CzSheet(sheet, (frame.min_x, frame.min_y, frame.max_x, frame.max_y))


def _cz_code_sheets(
    index: SheetIndex, code: str, system: str
) -> tuple[BBox, tuple[_CzSheet, ...]]:
    """Return the frame of a CZ sheet code and its file sheet.

    An SM5 sheet from the index (``ValidationError``: a code missing in it; no file
    sheet with ``PODIL`` 0), a TM33 tile computed from the code.
    """
    if system == "sm5":
        info = index.sm5_sheet(code)
        files = info.podil is None or info.podil > 0
        return info.bbox, ((_cz_sheet(info.sheet, info.bbox),) if files else ())
    frame = ParserTM33(code).get_bbox()
    return frame, (_cz_sheet(code, frame),)


def _cz_index_sheets(
    index: SheetIndex, system: str, area: BBox, cache: MetadataCache | None
) -> tuple[_CzSheet, ...]:
    """Return the file sheets of a sheet system in ``area`` (its CRS).

    The index or the cache (``cz-sheets|<system>|<area in mm>``).
    """
    key = f"cz-sheets|{system}|{_mm(area)}"
    if cache is not None:
        restored = _restore_cz_sheets(cache.get_index_area(key))
        if restored is not None:
            return restored
    found = tuple(
        _cz_sheet(info.sheet, info.bbox) for info in index.file_sheets(system, area)
    )
    if cache is not None:
        cache.set_index_area(key, [asdict(sheet) for sheet in found])
    return found


def _restore_cz_sheets(payload: object) -> tuple[_CzSheet, ...] | None:
    """Sheets of a cache payload; ``None`` (a miss) for an unreadable one."""
    if not isinstance(payload, list):
        return None
    found = []
    try:
        for item in payload:
            x0, y0, x1, y1 = (float(v) for v in item["frame"])
            found.append(_CzSheet(str(item["sheet"]), (x0, y0, x1, y1)))
    except (KeyError, TypeError, ValueError):
        return None
    return tuple(found)


def _heads(
    urls: list[str], sessions: SessionPerThread, cache: MetadataCache | None
) -> dict[str, _Head]:
    """Run the ``HEAD`` of every file in parallel (``_HEAD_WORKERS``).

    The first failure is raised after the running requests end (queued ones are
    cancelled).
    """

    def one(url: str) -> _Head:
        return _head(url, sessions, cache)

    if len(urls) <= 1:
        return {url: one(url) for url in urls}
    pool = ThreadPoolExecutor(max_workers=_HEAD_WORKERS)
    try:
        found = list(pool.map(carried(one), urls))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    return dict(zip(urls, found, strict=True))


def _head(url: str, sessions: SessionPerThread, cache: MetadataCache | None) -> _Head:
    """Return the ``HEAD`` result of one file.

    The cache (``head|<url>``) or one ``HEAD`` (retry policy of ``head_signal``)
    asking for the file without a content coding, so the size is the length of
    the file. 404 = no file; any other failure (5xx, timeout, other 4xx) =
    ``DownloadError`` - never "no file".
    """
    key = f"head|{url}"
    if cache is not None:
        restored = _restore_head(cache.get_index_area(key))
        if restored is not None:
            return restored
    try:
        signal = head_signal(sessions.get(), url, timeout=_CZ_TIMEOUT, identity=True)
    except DownloadError as error:
        if error.status_code != 404:
            raise
        found = _Head(False, None, None)
    else:
        found = _Head(True, signal["last_modified"], signal["content_length"])
    if cache is not None:
        cache.set_index_area(key, asdict(found))
    return found


def _restore_head(payload: object) -> _Head | None:
    """``_Head`` of a cache payload; ``None`` (a miss) for an unreadable one."""
    if not isinstance(payload, dict):
        return None
    found = payload.get("found")
    modified = payload.get("last_modified")
    length = payload.get("content_length")
    if (
        not isinstance(found, bool)
        or not (modified is None or isinstance(modified, str))
        or not (length is None or (isinstance(length, int) and length >= 0))
    ):
        return None
    return _Head(found, modified, length)


def _http_date(value: str | None) -> str | None:
    """Return ``YYYY-MM-DD`` of an HTTP date (``Last-Modified``, GMT).

    ``None`` when absent or unreadable.
    """
    if value is None:
        return None
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError):
        return None


def _frames_m2(sheets: list[_CzSheet], system_crs: str, area: BBox) -> float:
    """Return the area of ``area`` in the frames of ``sheets``.

    (the sheets of one system do not overlap), measured in the CRS of ``area``: a
    frame of another CRS (a TM33 tile against the S-JTSK rectangle of an area) is
    moved there corner by corner through the pinned operation - its envelope would
    be larger than the frame, and the measured area larger than the area itself.
    """
    if not sheets:
        return 0.0
    move = None
    if wkid(system_crs) != wkid(area.crs):
        x0, y0, x1, y1 = sheets[0].frame
        probe = replace(CONTENT_POLICY, probe_point=((x0 + x1) / 2, (y0 + y1) / 2))
        move = build_pinned_transform(system_crs, area.crs, probe)
    # local coordinates: 10^5-10^6 m would eat the precision of the area
    ox, oy = area.min_x, area.min_y
    clip = rectangle(0.0, 0.0, area.max_x - ox, area.max_y - oy)
    total = 0.0
    for sheet in sheets:
        x0, y0, x1, y1 = sheet.frame
        xs, ys = np.array([x0, x1, x1, x0]), np.array([y0, y0, y1, y1])
        if move is not None:
            xs, ys = move.transform(xs, ys)
        frame: Polygon = tuple(
            (float(x) - ox, float(y) - oy) for x, y in zip(xs, ys, strict=True)
        )
        if polygon_area(frame) < 0:
            frame = frame[::-1]
        total += polygon_area(clip_convex(frame, clip))
    return float(round(total))


def _cz_combination(
    request: _Request,
    file: _CzFile,
    sheets: tuple[_CzSheet, ...],
    heads: dict[str, _Head],
    area: BBox,
) -> AvailabilityCombination:
    """Build a CZ combination of index sheets with and without a file.

    Fields: index sheets with (``sheets_full``) and without (``sheets_missing``) a
    file, publication dates and size of the files, ``uncovered_m2``/``full_m2`` =
    the part of ``area`` (the reported rectangle) in the frames of the sheets
    without/with a file.
    """
    found = [(sheet, heads[file.url(sheet.sheet)]) for sheet in sheets]
    with_file = [sheet for sheet, head in found if head.found]
    full = [sheet.sheet for sheet in with_file]
    missing = [sheet for sheet, head in found if not head.found]
    present = [head for _, head in found if head.found]
    sizes = [head.content_length for head in present]
    known = [size for size in sizes if size is not None]
    variant = file.variant
    system_crs = CZ_SYSTEM_CRS[file.system]
    return AvailabilityCombination(
        country="CZ",
        product=request.product,
        source=variant.source,
        year=None,
        acquisition_dates=None,
        published=_span([_http_date(head.last_modified) or "" for head in present]),
        campaigns=(),
        horizontal=_CZ_HORIZONTAL[file.system],
        resolution=variant.label,
        vertical_crs=file.vertical_crs,
        format=variant.format,
        densities=(),
        complete=not missing,
        sheets_full=tuple(full),
        sheets_partial=(),
        sheets_missing=tuple(sheet.sheet for sheet in missing),
        uncovered=bool(missing),
        uncovered_m2=_frames_m2(missing, system_crs, area),
        size_bytes=sum(known) if present and len(known) == len(sizes) else None,
        download_hint=_cz_hint(request, file, full),
        full_m2=_frames_m2(with_file, system_crs, area),
        sheet_records=(),
        campaign_coverage=(),
        segment=_segment(variant.source, file.system, file.vertical_crs),
    )


# =============================================================================
# Download hint (decision 8 of plan A; CZ: decision 10 of plan B)
# =============================================================================


def _scale_order(scale: str) -> int:
    """``1:5000`` before ``1:2000`` (coarser first)."""
    return -int(scale.split(":")[1])


def _number(value: float) -> str:
    return format(float(value), ".15g")


def _area_flags(request: _Request, country: str) -> list[str]:
    """Return the ``--country`` and area flags of the combination.

    (``pl``/``cz``: an ``auto`` request gives commands per country) and the
    bbox/geometry of the request.
    """
    if request.bbox is not None:
        b = request.bbox
        coords = ",".join(_number(v) for v in (b.min_x, b.min_y, b.max_x, b.max_y))
        bbox = [f"--bbox={coords}"] if coords.startswith("-") else ["--bbox", coords]
        return ["--country", country, *bbox, "--crs", b.crs]
    assert request.geometry is not None
    layer = ["--layer", request.layer] if request.layer is not None else []
    return ["--country", country, "--geometry", str(request.geometry), *layer]


def _selected_sheets(request: _Request, system: str, scale: str) -> frozenset[str]:
    """Return the sheets a PL download of the request plans at ``scale``.

    (``download/data.py``): the grid of the area (``--country pl``: the whole bbox,
    unclipped) or the descendants of the sheet code - with the grid sheets that have
    no GUGiK record, e.g. abroad at the border.
    """
    if request.sheet is not None:
        code = request.sheet
        if code.scale == scale:
            return frozenset((code.sheet,))
        return frozenset(d.sheet for d in code.get_all_descendants(scale))
    if request.bbox is not None:
        area = country_bbox(request.bbox, "PL", auto=False).bbox
        return frozenset(find_sheets_for_bbox(area, scale, sheet_system=system))
    from kartograf.core.geometry import find_sheets_for_geometry

    assert request.geometry is not None
    return frozenset(
        find_sheets_for_geometry(
            request.geometry, scale, request.layer, sheet_system=system
        )
    )


def _grid_areas(
    system: str,
    sheets: list[str],
    select: Callable[[str, str], frozenset[str]],
    command: Callable[[str], list[str]],
) -> list[list[str]]:
    """Return the selection flags of a grid combination.

    Per scale (PL-1992: 1:10000) ``command(scale)`` when its download plans only
    sheets with a record of the combination, else one ``--sheet`` per sheet - a hint
    never plans a sheet without a GUGiK record (it would end with "Brak danych",
    exit 1).
    """
    if system == "2000":
        scales = sorted({SheetParser(s).scale for s in sheets}, key=_scale_order)
        parts = [(s, [x for x in sheets if SheetParser(x).scale == s]) for s in scales]
    else:
        parts = [("1:10000", sheets)]
    areas: list[list[str]] = []
    for scale, own in parts:
        if select(system, scale) <= set(own):
            areas.append(command(scale))
        else:
            areas.extend(["--sheet", sheet] for sheet in own)
    return areas


def _sheet_area(
    request: _Request,
    group: _Group,
    sheets: list[str],
    select: Callable[[str, str], frozenset[str]],
) -> list[list[str]]:
    """Return the area flags of a sheet request.

    The code itself when a download of it plans exactly sheets of the combination,
    else one command per sheet.
    """
    code = request.sheet
    assert code is not None
    if request.product == "laz":
        return [["--sheet", code.sheet]]
    if group.system == code.sheet_system:
        if group.variant.source_file:
            return [["--sheet", code.sheet]]
        if group.system == "1992":
            return _grid_areas(
                "1992", sheets, select, lambda _: ["--sheet", code.sheet]
            )
        if all(s == code.sheet or s.startswith(code.sheet + ".") for s in sheets):
            return _grid_areas(
                "2000",
                sheets,
                select,
                lambda scale: (
                    ["--sheet", code.sheet]
                    + ([] if scale == code.scale else ["--scale", scale])
                ),
            )
    return [["--sheet", sheet] for sheet in sheets]


def _download_hint(
    request: _Request,
    group: _Group,
    by_sheet: dict[str, list[_Entry]],
    select: Callable[[str, str], frozenset[str]],
) -> tuple[str, ...]:
    """Return the commands downloading the combination.

    The area of the request, the sheet system and scale (PL-2000 grids: one command
    per scale), the variant, ``--year`` and ``--full-sheet`` when a sheet's newest
    record of the year is partial while a full one exists. A grid area or sheet code
    whose download would plan a sheet without a record of the combination
    (decided 2026-10-16) gives one ``--sheet`` command per sheet
    instead.
    """
    sheets = sorted(by_sheet)
    if request.sheet is not None:
        areas = _sheet_area(request, group, sheets, select)
    elif request.product == "laz":
        areas = [_area_flags(request, "pl")]
    else:
        base = [*_area_flags(request, "pl"), "--sheet-system", group.system]
        if group.variant.source_file:
            areas = [base]
        else:
            areas = _grid_areas(
                group.system,
                sheets,
                select,
                lambda scale: (
                    [*base, "--scale", scale] if group.system == "2000" else base
                ),
            )
    variant = group.variant
    flags: list[str] = []
    if request.product not in ("laz", "orto"):
        if variant.source_file:
            flags += ["--format", variant.format]
        if variant.label is not None:
            flags += ["--resolution", variant.label]
    if group.vertical_crs is not None:
        flags += ["--vertical-crs", group.vertical_crs]
    flags += ["--year", str(group.year)]
    if request.product != "laz" and any(
        _needs_full_sheet(rows) for rows in by_sheet.values()
    ):
        flags.append("--full-sheet")
    section = "imagery" if request.product == "orto" else "elevation"
    return tuple(
        shlex.join([section, "download", "--product", request.product, *area, *flags])
        for area in areas
    )


def _needs_full_sheet(rows: list[_Entry]) -> bool:
    """Check whether the newest record of a sheet is partial and a full one exists."""
    return len(_sheet_records(rows)) > 1


def _cz_hint(request: _Request, file: _CzFile, sheets: list[str]) -> tuple[str, ...]:
    """Return the commands downloading the files ``sheets`` of a CZ combination.

    (after ``kartograf ``, without ``--root``): a raster - one command per sheet
    (``--sheet``, label, native height system); LAZ - one command for the area of
    the request (``--country cz``, ``--model``), a sheet request - one per sheet (a
    code reaches only its own sheet system).
    """
    if not sheets:
        return ()
    variant = file.variant
    product = request.product
    if product == "laz":
        assert variant.model is not None
        flags = ["--model", variant.model, "--vertical-crs", file.vertical_crs]
        areas = (
            [["--sheet", sheet] for sheet in sheets]
            if request.cz_sheet is not None
            else [_area_flags(request, "cz")]
        )
    else:
        assert variant.label is not None
        flags = ["--resolution", variant.label, "--vertical-crs", file.vertical_crs]
        areas = [["--sheet", sheet] for sheet in sheets]
    return tuple(
        shlex.join(["elevation", "download", "--product", product, *area, *flags])
        for area in areas
    )
