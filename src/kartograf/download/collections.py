"""
Collections on the versioned store (ADR-042 D2, D6-D10, D12; ADR-043).

One orchestrator for every channel with typed engine parameters
(``AccessChannel.params``): ``download_collection``/``check_collection`` are
the ``download`` commands of the collection groups (``boundaries``,
``cadastre``, ``models3d``, ``hydro`` and the groups of plan E).
``validate_collection_request`` checks the whole choice WITHOUT network
(exactly one selection, product, country, unit, channel, variant, level,
CRS) and is the only place of these rules. The kind of selection and the
option values (``format``, ``scale``, ``sheet_system``, ``network``, read
from the descriptor, K1) pick the channel: ``teryt`` -> the package of that
unit (``unit_package``); ``ku`` -> the package of a CZ cadastral area; an
area (``bbox``/``sheet``/``geometry``) -> one GeoPackage of the area in the
native CRS of the service (``feature_bbox``: WFS, ArcGIS REST, OGC API
Features), the files of its map sheets (PL-1992 series computed from the
extent, a layer of the CUZK sheet index), of its index tiles (WFS records)
or of its CZ cadastral areas (RUIAN), or - for a product without such a
channel - the package of every powiat of the area (PRG; a product with
voivodeship packages only: of every voivodeship); the units of an
area are listed in a ``UNIT_LIST`` notice. ``whole_country`` -> the
national file (one per theme; ``unit_package`` of the country or a file of
a CUZK ATOM feed, ``atom_files``: edition = signal ``metadata``) after a
``WHOLE_COUNTRY_SIZE`` notice (K7). A unit file over 100 MiB is announced
by ``DOWNLOAD_SIZE`` (``HEAD``) before its transfer (K9). An area whose files
to download number more than ``VOLUME_FILES`` or weigh more than
``VOLUME_BYTES`` (``HEAD``/feed lengths) is refused before the first transfer
(``ValidationError`` with the number, the size and the hint). The record of an
index (GetFeatureInfo, WFS) gives the URL of a sheet or tile file and the
label of its version: signal ``index`` compares that label with the local
version without a transfer. Every file goes through
``fetch_version``/``inspect_version`` of its slot (plan track
``collection``); a failing unit lands in ``failed``, the others still run.

An area of a product published as one national archive (PGW, ADR-059:
``ArchiveLayersParams``) runs two jobs: the archive of the national channel
(its local version, or one download into its slot; in a plain write a private
staging directory) and the GeoPackage of the area read from it - the version
written from the same archive ``sha256`` (``extra.source_files``) is reused,
otherwise ``transform.gpkg.write_archive_gpkg`` writes a new one labelled by
the archive's label. The archive is reported in ``inputs``.

The files of a release of a published data set (CAMELS-PL, ADR-062:
``ReleaseFilesParams``, ``whole_country`` with the release ``version``, the newest
the registry supports by default) are read out of the ZIP of the release by
``kartograf.download.releases`` (``run_release``, ``plan_release``) instead of unit
jobs: by HTTP range requests, checked against what the registry pins for the
release, a new version only when their bytes change.

``download_landcover`` (``LandCoverManager``) runs the BDOT10k archive
through the same unit jobs (``package_job``, ``run_job``, ``inspect_job``)
and ZABAGED, BDOO, Data50 and Data250 through
``landcover_request``/``run_request``/``plan_request`` on its own plan
track; the ``layers`` of BDOO keep the files of the chosen classes of each
package (``UnitPackageParams.class_pattern``).
"""

import contextlib
import functools
import heapq
import logging
import re
import shutil
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import requests

from kartograf.bounds import carried
from kartograf.cache.defaults import open_cache
from kartograf.cache.metadata import MetadataCache
from kartograf.config import resolve_root
from kartograf.core.bbox import BBox, bbox_coords, is_czech_crs, transform_bbox
from kartograf.core.sheet_parser import SheetParser, find_sheets_for_bbox, series_scale
from kartograf.download.area import (
    bbox_to_2180,
    emit_clipping_notices,
    emit_partial_success,
    geometry_envelope,
    parent_request_for,
    resolve_geometry_layer,
)
from kartograf.download.arguments import (
    require_bool,
    require_codes,
    require_int,
    require_str,
    require_workers,
)
from kartograf.download.countries import (
    countries_for_bbox,
    country_bbox,
    outside_country,
)
from kartograf.download.cutout import kept_parts
from kartograf.download.data import (
    DOWNLOAD_FILL,
    DOWNLOAD_KEYS,
    DOWNLOAD_SCHEMA,
    UnitFile,
    WriteTarget,
    attribution_files,
    failure_kind,
)
from kartograf.download.failure import UnitFailure
from kartograf.download.fetch import (
    FileSlot,
    UpdateMode,
    VersionedFile,
    discard_staging,
    emit_file_notices,
    fetch_version,
    has_local,
    inspect_version,
    link_version,
    local_file,
    local_only,
    local_version,
    new_staging,
    refreshes_cache,
    store_file,
    update_mode,
    validate_update,
)
from kartograf.download.manager import DownloadProgress
from kartograf.download.options import (
    COUNTRIES,
    COUNTRY_CHOICES,
    COUNTRY_KEYS,
    FILE_COUNTRY_KEYS,
    canonical_country,
    canonical_crs,
    canonical_format,
    check_layer,
    check_per_country,
    country_choices,
    country_value,
    validate_request_bbox,
)
from kartograf.download.plan import (
    Fetch,
    ItemStatus,
    PlanItem,
    Track,
    UpdatePlan,
    fetch_fields,
    new_plan,
    refusal_plan,
    require_store,
    select_planned,
    store_id,
)
from kartograf.download.plan_sizes import with_sizes
from kartograf.download.releases import (
    choose_release,
    plan_release,
    run_release,
    supported_releases,
)
from kartograf.download.storage import bbox_cutout_path, content_segment, unit_slot
from kartograf.download.versions import (
    ContentDigest,
    LocalVersion,
    VersionRef,
    list_versions,
    newest_version,
)
from kartograf.exceptions import (
    DownloadError,
    NoCoverageError,
    UnsupportedError,
    ValidationError,
)
from kartograf.interrupt import run_parallel
from kartograf.messages import message, reason
from kartograf.notices import (
    AREA_OMITTED,
    AUTO_NARROWED_TO_CZ,
    AUTO_NARROWED_TO_PL,
    CHECK_FAILED,
    CLASSES_ABSENT,
    DOWNLOAD_SIZE,
    LARGE_FILE_BYTES,
    SLOW_SOURCE,
    UNIT_LIST,
    WHOLE_COUNTRY_SIZE,
    Notice,
    NoticeSink,
    cli_flag,
    names_text,
    size_text,
)
from kartograf.output import (
    guard_store,
    plain_of,
    preflight,
    report_target,
    unit_of,
    writing,
)
from kartograf.providers.pl.bdot10k import WOJEWODZTWO_NAMES
from kartograf.providers.pl.prg import discover_teryts_for_bbox
from kartograf.serialization import Document
from kartograf.sources.descriptor import (
    FILE_SUFFIX,
    AccessChannel,
    ArchiveLayersParams,
    AtomFilesParams,
    ChannelParams,
    DatasetRelease,
    FeatureBBoxParams,
    FeatureLayer,
    PackageVariant,
    ReleaseFilesParams,
    SheetGrid,
    SignalKind,
    SourceDescriptor,
    UnitPackageParams,
    layer_groups_token,
)
from kartograf.sources.edition import Edition
from kartograf.sources.registry import (
    get_source,
    horizontal_crs_for_system,
    sources_for,
)
from kartograf.sources.sidecar import emit_sidecar
from kartograf.transport.atom import (
    AtomFile,
    atom_segment_tokens,
    cached_atom_file,
    check_atom_crs,
    fetch_atom_file,
    resolve_atom_file,
    single_dataset,
)
from kartograf.transport.http import SessionPerThread, head_signal
from kartograf.transport.index_records import IndexRecord, gfi_records, wfs_records
from kartograf.transport.parts import KeptParts
from kartograf.transport.unit_package import (
    choice_keys,
    fetch_package,
    index_url,
    package_url,
    select_variant,
)

logger = logging.getLogger(__name__)

# One WFS/REST request (pages of GUGiK services answer in seconds; a busy
# service gets the shared retry policy; a slower service declares its own
# ``FeatureBBoxParams.timeout``), one package transfer (as BDOT10k), a HEAD
# of a file and the PRG powiat query.
SERVICE_TIMEOUT = 60
PACKAGE_TIMEOUT = 120
PROBE_TIMEOUT = 30
# A HEAD asking for the size of a file: the GUGiK opendata server answers it
# after 0.2-90 s, about 3.5 s per GB (3D tree packages of 0.3-25 GB, measured
# 2026-10-16) - longer than a signal probe may wait.
SIZE_TIMEOUT = 120
# Volume of an area request (decision of 2026-10-15, ADR-043 errata 3): the
# files an area would download - more than VOLUME_FILES of them or more than
# VOLUME_BYTES - are refused before the first transfer; no option lifts it, a
# smaller area, a unit choice or a plan of fewer positions does. Above
# VOLUME_FILES the size in the message is estimated from VOLUME_SAMPLE files.
VOLUME_FILES = 100
VOLUME_BYTES = 10 * 10**9
VOLUME_SAMPLE = 5
# Parallel HEADs that ask the sizes of the packages of a whole country.
SIZE_WORKERS = 8

_TRACK: Track = "collection"
# Land cover products are ``download_landcover``'s (ADR-042 D10, ADR-044).
_LANDCOVER_GROUP = "landcover"
_TERYT = re.compile(r"[0-9]{2}(?:[0-9]{2})?")
_KU = re.compile(r"[0-9]{6}")
_MAPNOM = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")
_UNIT_TEXT = {
    "powiat": message("collections.unit_powiat"),
    "woj": message("collections.unit_woj"),
    "country": message("collections.unit_country"),
    "ku": message("collections.unit_ku"),
}
# Option values that select a channel or a published variant (ADR-043); the
# allowed values are read from the descriptors (K1).
_OPTION_NAMES = ("format", "scale", "sheet_system", "network")
# Options given per country (``--network pl=horizontal,cz=gnss``; UX-48), as
# ``--level``: the survey networks of PL and CZ differ.
_PER_COUNTRY_OPTIONS = ("network",)
# CRSs ``find_sheets_for_bbox`` accepts as they are (PL-1992, WGS84, PL-2000).
_PL_GRID_CRS = (
    "EPSG:2180",
    "EPSG:4326",
    "EPSG:2176",
    "EPSG:2177",
    "EPSG:2178",
    "EPSG:2179",
)
_SLOT_KEY = tuple[str, str, str]
# Sources whose objects lie outside their country (PRNG names of the world):
# the area of an explicit --country is not checked against its envelope.
_WORLD_EXTENT = ("pl.gugik.prng_world",)
# A constant content of more layers is named by their number in messages.
_LISTED_LAYERS = 5

_sessions = SessionPerThread()


def _session() -> requests.Session:
    """HTTP session of the current thread (one per worker)."""
    return _sessions.get()


# =============================================================================
# Products of the collection commands
# =============================================================================


def _is_collection(descriptor: SourceDescriptor) -> bool:
    """Describe a channel of a collection engine, a product of ``download_collection``.

    A product of ``download_collection``: a channel of a collection engine
    outside ``landcover`` - unit packages, features of an area, the files of the
    releases of a published data set (CAMELS-PL) or the national file of an ATOM
    feed of one dataset (QGZU); the ATOM feeds of sheets or voivodeships (CZ
    orthophoto, NMT 100 m) and the WCS cutout channels belong to products of
    ``download_data``.
    """
    return descriptor.storage_subdir.split("/", 1)[0] != _LANDCOVER_GROUP and any(
        isinstance(
            channel.params, UnitPackageParams | FeatureBBoxParams | ReleaseFilesParams
        )
        or (
            isinstance(channel.params, AtomFilesParams)
            and single_dataset(channel.params)
        )
        for channel in descriptor.channels
    )


def collection_products(group: str | None = None) -> tuple[str, ...]:
    """Return the products of ``download_collection`` in registry order.

    Products of ``download_collection`` in registry order; ``group`` = the CLI
    group (first element of the storage segment: ``boundaries``, ...).
    """
    products: list[str] = []
    for descriptor in sources_for():
        if not _is_collection(descriptor):
            continue
        if group is not None and not descriptor.storage_subdir.startswith(f"{group}/"):
            continue
        if descriptor.product not in products:
            products.append(descriptor.product)
    return tuple(products)


def collection_product_choices(products: Sequence[str] | None = None) -> str:
    """Return the products named in messages and ``--help``.

    ``admin (PRG - granice ..., PL), ...``: products named in messages and
    ``--help`` (a CLI group names only its own).
    """
    names = collection_products() if products is None else tuple(products)
    return message(
        "options.choices",
        items=[
            message(
                "options.choice_item",
                name=product,
                summary=collection_product_sources(product),
            )
            for product in names
        ],
    )


def collection_product_sources(product: str) -> str:
    """Return the sources of a collection product: ``PRG - granice ..., PL; ...``."""
    return message(
        "collections.product_sources",
        sources=[
            message("collections.source_label", name=d.name, country=d.country)
            for d in sources_for(product=product)
            if _is_collection(d)
        ],
    )


# Every ``--country`` value of a collection request: the countries of areas, the
# countries of national files only (ADR-066) and ``auto``.
_COLLECTION_COUNTRIES = (*COUNTRY_KEYS, *FILE_COUNTRY_KEYS, "auto")


def collection_countries(products: Sequence[str]) -> tuple[str, ...]:
    """Return the countries of the sources of collection ``products``.

    ``("pl", "cz")``: the countries (``--country`` values) of the sources of
    collection ``products``, in ``COUNTRY_KEYS`` and then ``FILE_COUNTRY_KEYS``
    order (``--help`` of a group offers only these, plus ``auto``).
    """
    found = {
        descriptor.country.lower()
        for product in products
        for descriptor in sources_for(product=product)
        if _is_collection(descriptor)
    }
    return tuple(code for code in (*COUNTRY_KEYS, *FILE_COUNTRY_KEYS) if code in found)


def _distinct(values: Iterable[str]) -> tuple[str, ...]:
    """Distinct values in their first order."""
    return tuple(dict.fromkeys(values))


def _channel_options(params: ChannelParams | None) -> dict[str, tuple[str, ...]]:
    """Return the option values a channel offers (ADR-043).

    Option values a channel offers (ADR-043): the variant choices of a unit
    package channel, the ``choice`` selecting a feature or ATOM channel, the
    layer codes chosen by ``selection_key`` and the releases ``release`` reads
    (ADR-062).
    """
    if isinstance(params, UnitPackageParams):
        return {
            key: _distinct(dict(variant.choice)[key] for variant in params.variants)
            for key in choice_keys(params)
        }
    if isinstance(params, ReleaseFilesParams):
        return {"release": tuple(r.version for r in supported_releases(params))}
    options: dict[str, tuple[str, ...]] = {}
    if isinstance(params, FeatureBBoxParams | AtomFilesParams):
        options = {key: (value,) for key, value in params.choice}
    if isinstance(params, FeatureBBoxParams) and params.selection == "level":
        options[params.selection_key] = _distinct(layer.code for layer in params.layers)
    return options


def collection_choice_values(product: str, key: str) -> dict[str, tuple[str, ...]]:
    """Return the values of the option ``key`` of a collection product per country.

    Values of the option ``key`` of a collection product per country, in
    registry order (``level``, ``lod``, ``year``, ``format``, ``scale``,
    ``sheet_system``, ``network``; ``--help`` and messages; empty: the
    product has no such option).
    """
    found: dict[str, list[str]] = {}
    for descriptor in sources_for(product=product):
        if not _is_collection(descriptor):
            continue
        for channel in descriptor.channels:
            for value in _channel_options(channel.params).get(key, ()):
                values = found.setdefault(descriptor.country, [])
                if value not in values:
                    values.append(value)
    return {country: tuple(values) for country, values in found.items()}


def collection_levels(product: str) -> dict[str, tuple[str, ...]]:
    """``--level`` values of a product per country (empty: no levels)."""
    return collection_choice_values(product, "level")


def collection_layers(descriptor_key: str) -> tuple[FeatureLayer, ...]:
    """Layers of the area channel of a source (``()``: no area channel)."""
    channel = _feature_channel(get_source(descriptor_key))
    if channel is None:
        return ()
    assert isinstance(channel.params, FeatureBBoxParams)
    return channel.params.layers


def collection_classes(descriptor_key: str) -> dict[str, tuple[str, ...]]:
    """Return the classes ``layers`` may keep from the packages of a source.

    Classes ``layers`` may keep from the packages of a source, per
    published variant (``"--year 2023"`` -> codes; ``{}``: no classes).
    """
    found: dict[str, tuple[str, ...]] = {}
    for channel in get_source(descriptor_key).channels:
        if isinstance(channel.params, UnitPackageParams):
            for variant in channel.params.variants:
                if variant.classes:
                    where = " ".join(
                        f"{cli_flag(key)} {value}" for key, value in variant.choice
                    )
                    found[where] = variant.classes
    return found


def require_collection_product(product: str | None, group: str) -> None:
    """Resolve the ``product`` of a collection group command.

    ``product`` of a collection group command (``boundaries download``,
    ...): one of the group's products; a missing one names only them.

    Raises
    ------
    ValidationError
        Missing product or a product of another group.
    """
    products = collection_products(group)
    if product is None:
        raise ValidationError(
            message(
                "collections.product_required",
                collection_product_choices=collection_product_choices(products),
            ),
            option="product",
            allowed=products,
            reason="missing_option",
        )
    if product not in products:
        raise ValidationError(
            message(
                "collections.product_unknown_value",
                product=product,
                collection_product_choices=collection_product_choices(products),
            ),
            option="product",
            allowed=products,
        )


def collection_level_choices(products: Sequence[str]) -> str:
    """Return the ``--level`` values of ``products`` per country.

    ``admin PL: wojewodztwo, powiat, ...``: ``--level`` values of
    ``products`` per country (``--help``).
    """
    return "; ".join(
        f"{product} {country}: {', '.join(codes)}"
        for product in products
        for country, codes in collection_levels(product).items()
    )


def collection_variant_choices(products: Sequence[str]) -> str:
    """Return the published package variants of ``products``.

    ``buildings: --lod 1 (--year 2019, 2021), --lod 2 (--year 2017)``: the
    published package variants of ``products`` (``--help`` of the variant
    flags; a channel with one variant needs no choice).
    """
    texts = []
    for product in products:
        for descriptor in sources_for(product=product):
            if not _is_collection(descriptor):
                continue
            for channel in descriptor.channels:
                params = channel.params
                if not isinstance(params, UnitPackageParams):
                    continue
                keys = choice_keys(params)
                if not keys:
                    continue
                first, rest = keys[0], keys[1:]
                groups: dict[str, list[dict[str, str]]] = {}
                for variant in params.variants:
                    choice = dict(variant.choice)
                    groups.setdefault(choice[first], []).append(choice)
                items = []
                for value, choices in groups.items():
                    others = "; ".join(
                        f"{cli_flag(key)} "
                        f"{', '.join(dict.fromkeys(c[key] for c in choices))}"
                        for key in rest
                    )
                    items.append(
                        f"{cli_flag(first)} {value}"
                        + (f" ({others})" if others else "")
                    )
                texts.append(f"{product}: {', '.join(items)}")
    return "; ".join(texts)


# =============================================================================
# Validated request (no network)
# =============================================================================


@dataclass(frozen=True)
class CollectionPart:
    """One country part of a validated request.

    ``variant`` (``unit_package``) or ``layers`` (``feature_bbox``) is the
    content; ``choice`` the content values of the sidecar ``request``
    (``year``, ``lod``, ``level``, ``format``, ``scale``, ``sheet_system``,
    ``network``, ``layers``); ``area`` the area of the part (native CRS of a
    ``feature_bbox`` channel; any CRS for the units of a package channel);
    ``sheet`` the requested sheet code of a sheet channel (the series sheets
    of its extent, or the CUZK sheet itself); ``year_filter`` the year of the
    index records of a ``tile``/``sheet`` channel (the newest record of a
    unit without it); ``parent`` the ``extra.parent_request`` of its files;
    ``extra`` more ``extra`` of their sidecars (``vertical_crs_note``);
    ``classes`` the classes kept from each package (``layers``, BDOO);
    ``release`` the release of a channel of release files (ADR-062).
    """

    country: str
    descriptor: SourceDescriptor
    channel: AccessChannel
    variant: PackageVariant | None
    layers: tuple[FeatureLayer, ...]
    segment: str
    ext: str
    choice: dict[str, Any]
    area: BBox | None = None
    parent: dict[str, Any] | None = None
    sheet: str | None = None
    year_filter: int | None = None
    extra: dict[str, Any] = field(default_factory=dict[str, Any])
    classes: tuple[str, ...] = ()
    release: DatasetRelease | None = None


@dataclass(frozen=True)
class CollectionRequest:
    """A request checked by ``validate_collection_request`` (no network)."""

    product: str
    root: Path
    teryt: str | None
    whole_country: bool
    parts: tuple[CollectionPart, ...]
    ku: str | None = None


@dataclass(frozen=True)
class CollectionReport(WriteTarget, Document):
    """Outcome of ``download_collection`` (``kartograf-download/1``).

    ``files``: one ``UnitFile`` per file (``unit`` = TERYT, bbox
    coordinates, the country code with its theme, the sheet code, the tile
    or the CZ cadastral area); ``inputs``: the national archive the area
    result of a product published as one archive was read from (PGW,
    ADR-059; empty otherwise and in a plain write); ``failed``: units that
    failed (``kind`` ``no_coverage`` - no data of the unit at the source - or
    ``download``), the others still ran; ``stale``: planned positions
    changed since the plan; ``ok`` = no failure and no stale position.
    """

    SCHEMA = DOWNLOAD_SCHEMA
    JSON_KEYS = DOWNLOAD_KEYS
    JSON_FILL = {
        key: DOWNLOAD_FILL[key]
        for key in ("raw", "skipped", "superseded", "summary", "area_method")
    }

    files: tuple[UnitFile, ...]
    failed: tuple[UnitFailure, ...]
    stale: tuple[PlanItem, ...]
    notices: tuple[Notice, ...]
    ok: bool
    root: Path | None = None
    output_dir: Path | None = None
    inputs: tuple[UnitFile, ...] = ()


def _str(value: object) -> str | None:
    return None if value is None else str(value)


def _descriptors(product: str | None) -> dict[str, SourceDescriptor]:
    """Return the collection descriptors of ``product`` by country code."""
    if product is None:
        raise ValidationError(
            message(
                "collections.product_required",
                collection_product_choices=collection_product_choices(),
            ),
            option="product",
            allowed=collection_products(),
            reason="missing_option",
        )
    found = {d.country: d for d in sources_for(product=product) if _is_collection(d)}
    if not found:
        raise ValidationError(
            message(
                "collections.unknown_product",
                product=product,
                collection_product_choices=collection_product_choices(),
            ),
            option="product",
            allowed=collection_products(),
        )
    return found


_AREA_UNITS = ("sheet", "tile", "ku")
_AREA_TEXT = {
    "sheet": message("collections.area_sheet"),
    "tile": message("collections.area_tile"),
    "ku": message("collections.area_ku"),
}


def _area_flags(descriptor: SourceDescriptor, channel: AccessChannel) -> str:
    """Return the area flags reaching ``channel``.

    The area flags reaching ``channel``: a sheet code is an area of PL
    (its extent) and of a channel of CUZK map sheets (the sheet itself); a CZ
    area of any other channel is ``--bbox``/``--geometry`` only.
    """
    params = channel.params
    cuzk_sheets = (
        isinstance(params, UnitPackageParams)
        and params.unit == "sheet"
        and any(
            variant.sheet_grid is not None and variant.sheet_grid.system == "cuzk"
            for variant in params.variants
        )
    )
    if descriptor.country == "PL" or cuzk_sheets:
        return "--bbox/--sheet/--geometry"
    return "--bbox/--geometry"


def _selections(
    descriptor: SourceDescriptor, channel: AccessChannel
) -> list[tuple[str, str]]:
    """Return the selections reaching ``channel`` of ``descriptor`` (CLI flags).

    Each one is a pair of the flags and what they select (``--teryt <4 digits>``,
    ``county package``).

    An area reaches the channels ``_channel_for`` gives it: the objects of
    the area (``feature_bbox``, or the layers of a national archive), its
    sheets, tiles or cadastral areas, and only without those the packages of
    its powiats (or of its voivodeships for a product without powiat packages).
    """
    params = channel.params
    area = _area_flags(descriptor, channel)
    if isinstance(params, FeatureBBoxParams | ArchiveLayersParams):
        return [(area, message("collections.what_area_features"))]
    if isinstance(params, AtomFilesParams):
        return [("--whole-country", message("collections.what_country_file"))]
    if isinstance(params, ReleaseFilesParams):
        return [("--whole-country", message("collections.what_release_files"))]
    if not isinstance(params, UnitPackageParams):
        return []
    if params.unit in _AREA_UNITS:
        own = (
            [
                (
                    message("collections.flags_ku"),
                    message("collections.what_ku_package"),
                )
            ]
            if params.unit == "ku"
            else []
        )
        return [*own, (area, _AREA_TEXT[params.unit])]
    texts: list[tuple[str, str]] = [
        {
            "powiat": (
                message("collections.unit_choice_powiat"),
                message("collections.what_powiat_package"),
            ),
            "woj": (
                message("collections.unit_choice_voivodeship"),
                message("collections.what_woj_package"),
            ),
            "country": (
                "--whole-country",
                message("collections.what_country_file"),
            ),
        }[params.unit]
    ]
    if not _area_channels(descriptor) and channel in _area_package_channels(descriptor):
        units = (
            message("collections.units_counties")
            if params.unit == "powiat"
            else message("collections.units_voivodeships")
        )
        texts.append((area, message("collections.what_area_packages", units=units)))
    return texts


def _distinguishing_keys(descriptor: SourceDescriptor) -> tuple[str, ...]:
    """Return the option keys whose values tell the channels of a product apart.

    Option keys whose values tell the channels of a product apart (two
    channels or more offer the key with different values: ``network`` of
    the survey control, ``format`` of the Geonames national files).
    """
    keys = []
    for key in _OPTION_NAMES:
        offered = {
            values
            for channel in descriptor.channels
            if (values := _channel_options(channel.params).get(key))
        }
        if len(offered) > 1:
            keys.append(key)
    return tuple(keys)


def _available(descriptor: SourceDescriptor) -> str:
    """Return the selections a product offers, for the hint of a missing one.

    Selections a product offers (hint of a selection it does not have),
    with the values of an option telling its channels apart:
    ``--teryt <4 cyfry> z --network horizontal|vertical (paczka powiatu)``.
    """
    keys = _distinguishing_keys(descriptor)
    found: dict[tuple[str, str], dict[str, list[str]]] = {}
    for channel in descriptor.channels:
        options = _channel_options(channel.params)
        for selection in _selections(descriptor, channel):
            values = found.setdefault(selection, {})
            for key in keys:
                for value in options.get(key, ()):
                    if value not in values.setdefault(key, []):
                        values[key].append(value)
    texts = []
    for (flags, what), values in found.items():
        chosen = " ".join(
            f"{cli_flag(key)} {'|'.join(items)}"
            for key, items in values.items()
            if items
        )
        texts.append(
            message("collections.selection_with", flags=flags, chosen=chosen, what=what)
            if chosen
            else message("collections.selection", flags=flags, what=what)
        )
    return message("notices.list", items=texts)


def selection_choices(descriptor_key: str) -> str:
    """Return the selections of a source as shown in messages.

    The selections of a source in messages (``--teryt <4 cyfry> (paczka
    powiatu), --bbox/--sheet/--geometry (paczki powiatow obszaru)``).
    """
    return _available(get_source(descriptor_key))


def _subject_flag(descriptor: SourceDescriptor) -> str:
    """Return the flag choosing a source in messages.

    The flag choosing a source in messages: ``--product admin`` (a
    collection product), ``--product zabaged`` (a land cover product).
    """
    return f"--product {descriptor.product}"


def _shown_descriptors(
    descriptors: Mapping[str, SourceDescriptor], country: object
) -> list[SourceDescriptor]:
    """Return the sources of the country of a request (each of them without one)."""
    return [
        descriptor
        for code, descriptor in descriptors.items()
        if country in (None, "auto") or code.lower() == country
    ] or list(descriptors.values())


# Arguments choosing each kind of selection (``_candidates``).
_SELECTION_ARGUMENTS = {
    "teryt": ("teryt",),
    "ku": ("ku",),
    "area": ("sheet", "bbox", "geometry"),
    "whole_country": ("whole_country",),
}


def _selection_error(text: str, kind: str) -> ValidationError:
    """Build the error of a selection the product does not have."""
    names = _SELECTION_ARGUMENTS[kind]
    if len(names) == 1:
        return ValidationError(text, option=names[0])
    return ValidationError(text, options=names)


def _selection_names(
    descriptors: Mapping[str, SourceDescriptor], country: object
) -> tuple[str, ...]:
    """Return the arguments choosing a selection the product offers in a country.

    Arguments choosing a selection the product offers in the country of a
    request, in the order of the CLI (``teryt``, ``ku``, area, whole country).
    """
    kinds: set[str] = set()
    for descriptor in _shown_descriptors(descriptors, country):
        if _package_channels(descriptor, "woj") or _package_channels(
            descriptor, "powiat"
        ):
            kinds.add("teryt")
        for kind in ("ku", "area", "whole_country"):
            if _candidates(descriptor, kind, None)[0]:
                kinds.add(kind)
    return tuple(
        name
        for kind, names in _SELECTION_ARGUMENTS.items()
        if kind in kinds
        for name in names
    )


def _require_whole_country(
    descriptors: Mapping[str, SourceDescriptor], country: object
) -> None:
    """Refuse ``whole_country`` of a product without a national file (ADR-071).

    Judged for the country of the request, or for every country of the product when the
    request names none of them.

    Raises
    ------
    UnsupportedError
        No national file; the text names the selections the product offers.
    """
    shown = _shown_descriptors(descriptors, country)
    if any(_candidates(d, "whole_country", None)[0] for d in shown):
        return
    texts = [
        message(
            "collections.selection_missing_available",
            missing=_candidates(d, "whole_country", None)[1],
            available=_available(d),
        )
        for d in shown
    ]
    raise UnsupportedError(
        texts[0] if len(texts) == 1 else message("notices.joined", items=texts),
        reason="no_whole_country",
        option="whole_country",
        options=_selection_names(descriptors, country),
    )


def whole_country_products(products: Sequence[str]) -> tuple[str, ...]:
    """Return the ``products`` with a national file in one of their countries."""
    return tuple(
        product
        for product in products
        if any(
            _candidates(d, "whole_country", None)[0]
            for d in _descriptors(product).values()
        )
    )


def _choice_text(descriptors: Mapping[str, SourceDescriptor], country: object) -> str:
    """Build the error of a request without exactly one selection.

    The error of a request without exactly one selection: the selections
    of the product in the country of the request (each country without one).
    """
    shown = _shown_descriptors(descriptors, country)
    first = shown[0]
    if len(shown) == 1:
        return message(
            "collections.choose_one_single",
            subject_flag=_subject_flag(first),
            country=first.country,
            available=_available(first),
        )
    per_country = [
        message(
            "collections.country_available", country=d.country, available=_available(d)
        )
        for d in shown
    ]
    return message(
        "collections.choose_one_multi",
        subject_flag=_subject_flag(first),
        per_country=per_country,
    )


def _package_channels(descriptor: SourceDescriptor, unit: str) -> list[AccessChannel]:
    return [
        channel
        for channel in descriptor.channels
        if isinstance(channel.params, UnitPackageParams) and channel.params.unit == unit
    ]


def _area_channels(descriptor: SourceDescriptor) -> list[AccessChannel]:
    """Channels of an area: features, archive layers, sheets, tiles, cadastral areas."""
    return [
        channel
        for channel in descriptor.channels
        if isinstance(channel.params, FeatureBBoxParams | ArchiveLayersParams)
        or (
            isinstance(channel.params, UnitPackageParams)
            and channel.params.unit in _AREA_UNITS
        )
    ]


def _national_channel(descriptor: SourceDescriptor) -> AccessChannel:
    """Return the channel of the national file of a source (exactly one; ADR-059).

    The archive an ``ArchiveLayersParams`` channel reads: the descriptor's only
    ``UnitPackageParams(unit="country")`` channel, of one variant (a registry test
    keeps both).
    """
    (channel,) = _package_channels(descriptor, "country")
    return channel


def _area_package_channels(descriptor: SourceDescriptor) -> list[AccessChannel]:
    """Return the TERYT packages of an area without an area channel.

    TERYT packages of an area without an area channel: the powiat
    packages, else the voivodeship packages (BDOO).
    """
    return _package_channels(descriptor, "powiat") or _package_channels(
        descriptor, "woj"
    )


def _feature_channel(descriptor: SourceDescriptor) -> AccessChannel | None:
    """Return the first ``feature_bbox`` channel (land cover sources have one)."""
    for channel in descriptor.channels:
        if isinstance(channel.params, FeatureBBoxParams):
            return channel
    return None


def _cuzk_sheet_channel(descriptor: SourceDescriptor) -> bool:
    """Whether a channel addresses the sheets of a CUZK sheet index layer."""
    return any(
        isinstance(channel.params, UnitPackageParams)
        and channel.params.unit == "sheet"
        and any(
            variant.sheet_grid is not None and variant.sheet_grid.system == "cuzk"
            for variant in channel.params.variants
        )
        for channel in descriptor.channels
    )


_SELECTION_TEXT = {
    "teryt": "--teryt",
    "ku": "--ku",
    "whole_country": "--whole-country",
    "area": message("collections.selection_text_area"),
}


def _candidates(
    descriptor: SourceDescriptor, kind: str, teryt: str | None
) -> tuple[list[AccessChannel], str]:
    """Return the channels of a kind of selection and the text of their absence.

    Channels of a kind of selection (ADR-042 D2, ADR-043) and the text of
    their absence.
    """
    product, country = descriptor.product, descriptor.country
    if kind == "teryt":
        assert teryt is not None
        unit = "woj" if len(teryt) == 2 else "powiat"
        missing = message(
            "collections.teryt_no_unit",
            teryt=teryt,
            product=product,
            unit_text=_UNIT_TEXT[unit],
        )
        if unit == "powiat" and _package_channels(descriptor, "woj"):
            missing = message(
                "collections.teryt_per_voivodeship",
                teryt=teryt,
                product=product,
                voivodeship_code=teryt[:2],
            )
        return _package_channels(descriptor, unit), missing
    if kind == "ku":
        missing = message(
            "collections.no_ku_units",
            product=product,
            country=country,
            unit_text_ku=_UNIT_TEXT["ku"],
        )
        return _package_channels(descriptor, "ku"), missing
    if kind == "whole_country":
        files = [
            c
            for c in descriptor.channels
            if isinstance(c.params, AtomFilesParams | ReleaseFilesParams)
        ]
        missing = message(
            "collections.no_country_file", product=product, country=country
        )
        return _package_channels(descriptor, "country") + files, missing
    channels = _area_channels(descriptor) or _area_package_channels(descriptor)
    return channels, message(
        "collections.no_area_data", product=product, country=country
    )


def _selecting_options(params: ChannelParams | None) -> dict[str, tuple[str, ...]]:
    """Return the option values that tell channels apart.

    Option values that tell channels apart: the variant choices of a unit
    package channel and the ``choice`` of a feature or ATOM channel (the
    layer codes of ``selection_key`` choose layers inside one channel).
    """
    options = _channel_options(params)
    if (
        isinstance(params, FeatureBBoxParams)
        and params.selection == "level"
        and params.selection_key not in dict(params.choice)
    ):
        options.pop(params.selection_key, None)
    return options


def _check_other_selection(
    descriptor: SourceDescriptor,
    candidates: list[AccessChannel],
    kind: str,
    options: Mapping[str, str | None],
) -> None:
    """Build the error of an option value that belongs to another selection.

    A given option value no channel of the selection offers, while another
    channel of the product does, belongs to another selection (ADR-043:
    ``--network gravity`` is a service of the objects of an area, not a
    package of ``--teryt``): the error names the selections of that value
    and the values of this selection.
    """
    others = [channel for channel in descriptor.channels if channel not in candidates]
    for key, value in options.items():
        if value is None:
            continue
        values = _distinct(
            v
            for channel in candidates
            for v in _channel_options(channel.params).get(key, ())
        )
        hosts = [c for c in others if value in _channel_options(c.params).get(key, ())]
        if value in values or not hosts:
            continue
        elsewhere = message(
            "notices.list",
            items=[
                message("collections.selection", flags=flags, what=what)
                for flags, what in dict.fromkeys(
                    pair for c in hosts for pair in _selections(descriptor, c)
                )
            ],
        )
        here = (
            message(
                "collections.other_selection_here",
                selection_text=_SELECTION_TEXT[kind],
                values=", ".join(values),
            )
            if values
            else ""
        )
        raise ValidationError(
            message(
                "collections.option_only_elsewhere",
                cli_flag=cli_flag(key),
                value=value,
                product=descriptor.product,
                country=descriptor.country,
                elsewhere=elsewhere,
                here=here,
            ),
            option=key,
            allowed=values or None,
        )


def _source_options(descriptor: SourceDescriptor) -> set[str]:
    """Option names any channel of a source offers (``format``, ``network``)."""
    return {
        key
        for channel in descriptor.channels
        for key in _channel_options(channel.params)
    }


def _country_options(
    options: Mapping[str, str | Mapping[str, str] | None],
    descriptor: SourceDescriptor,
    descriptors: Mapping[str, SourceDescriptor],
    *,
    auto: bool,
) -> dict[str, str | None]:
    """Return the option values of the part of ``descriptor``'s country.

    The option values of the part of ``descriptor``'s country: a value per
    country (``--network pl=...,cz=...``) of that country. An option only the
    source of another country has (``--sheet-system`` of the ZTM maps, CZ)
    applies to that country's part of an ``auto`` request; for this country
    alone it is an error naming the country with it (UX-15).

    Raises
    ------
    ValidationError
        An option of another country's source in a request of this one.
    """
    values: dict[str, str | None] = {}
    offered = _source_options(descriptor)
    for name, raw in options.items():
        value = country_value(raw, descriptor.country)
        others = [
            other
            for other in descriptors.values()
            if other is not descriptor and name in _source_options(other)
        ]
        if value is not None and name not in offered and others:
            if auto:
                value = None
            else:
                owner = others[0]
                allowed = collection_choice_values(owner.product, name)
                raise ValidationError(
                    message(
                        "collections.option_country_mismatch",
                        cli_flag=cli_flag(name),
                        subject_flag=_subject_flag(owner),
                        country=owner.country,
                        allowed=", ".join(allowed.get(owner.country, ())),
                        descriptor_country=descriptor.country,
                    ),
                    option=name,
                )
        values[name] = value
    return values


def _channel_for(
    descriptor: SourceDescriptor,
    kind: str,
    teryt: str | None,
    options: Mapping[str, str | None],
    countries: tuple[str, ...] = (),
) -> AccessChannel:
    """Return the channel of a kind of selection (ADR-042 D2).

    The channel of a kind of selection (ADR-042 D2); of several, the one
    whose option values (``network``, ``format``, ...) admit the given ones
    (ADR-043: one WFS service per network, one ATOM feed per format); a value
    only another selection offers names that selection. A single candidate
    is returned as it is - its content checks name the allowed values
    (``_content``). ``countries``: the countries of an area request (the
    values of each in a message).
    """
    candidates, missing = _candidates(descriptor, kind, teryt)
    if not candidates:
        raise _selection_error(
            message(
                "collections.selection_missing_available",
                missing=missing,
                available=_available(descriptor),
            ),
            kind,
        )
    _check_other_selection(descriptor, candidates, kind, options)
    if len(candidates) == 1:
        return candidates[0]
    offered = [_selecting_options(channel.params) for channel in candidates]
    keys = _distinct(key for found in offered for key in found)
    given = {k: v for k, v in options.items() if v is not None and k in keys}
    where = message(
        "collections.where_selection",
        selection=_SELECTION_TEXT[kind],
        product=descriptor.product,
        country=descriptor.country,
    )

    def admits(found: dict[str, tuple[str, ...]], pairs: dict[str, str]) -> bool:
        return all(value in found.get(key, ()) for key, value in pairs.items())

    admitted = [
        c for c, found in zip(candidates, offered, strict=True) if admits(found, given)
    ]
    if not admitted:
        for key, value in given.items():
            if not any(admits(found, {key: value}) for found in offered):
                values = _distinct(v for found in offered for v in found.get(key, ()))
                raise ValidationError(
                    message(
                        "collections.option_value_unavailable",
                        cli_flag=cli_flag(key),
                        value=value,
                        where=where,
                        values=", ".join(values),
                        option_hint=_option_hint(descriptor, key, countries),
                    ),
                    option=key,
                    allowed=values,
                )
        chosen = " ".join(f"{cli_flag(key)} {value}" for key, value in given.items())
        raise ValidationError(
            message(
                "collections.options_unavailable_together", chosen=chosen, where=where
            ),
            options=tuple(given),
        )
    if len(admitted) > 1:
        found_admitted = [
            found
            for channel, found in zip(candidates, offered, strict=True)
            if channel in admitted
        ]
        for key in keys:
            if key in given:
                continue
            sets = {found.get(key, ()) for found in found_admitted}
            if len(sets) > 1:
                values = _distinct(
                    v for found in found_admitted for v in found.get(key, ())
                )
                raise ValidationError(
                    message(
                        "collections.option_required_for",
                        cli_flag=cli_flag(key),
                        where=where,
                        values=", ".join(values),
                        option_hint=_option_hint(descriptor, key, countries),
                    ),
                    option=key,
                    allowed=values,
                    reason="missing_option",
                )
    return admitted[0]


def _option_hint(
    descriptor: SourceDescriptor, key: str, countries: tuple[str, ...]
) -> str:
    """Build the hint of a request in PL and CZ.

    Hint of a request in PL and CZ (the message names the values of the
    country of ``descriptor``): the values of the other countries and those
    of all; an option given per country (``--network``) names that syntax,
    another one applies its one value to every country.
    """
    if len(countries) < 2:
        return ""
    values = collection_choice_values(descriptor.product, key)
    others = "; ".join(
        f"{code}: {', '.join(values.get(code, ()))}"
        for code in countries
        if code != descriptor.country
    )
    common = [
        value
        for value in values.get(countries[0], ())
        if all(value in values.get(code, ()) for code in countries[1:])
    ]
    if key in _PER_COUNTRY_OPTIONS:
        example = ",".join(f"{c}=..." for c in ("pl", "cz") if c.upper() in countries)
        how = message(
            "collections.hint_value_per_country",
            cli_flag=cli_flag(key),
            example=example,
        )
    else:
        how = message("collections.hint_single_value")
    return message(
        "collections.hint_pl_cz_task",
        how=how,
        others=others,
        common=", ".join(common) or message("cli.missing"),
    )


def _level_hint(level: str | Mapping[str, str] | None, product: str) -> str:
    """Build the hint of the per-country ``--level`` syntax.

    Hint of the per-country ``--level`` syntax for a request in PL and CZ
    given one plain value (the levels of the countries differ).
    """
    if not isinstance(level, str):
        return ""
    levels = collection_levels(product)
    if len(levels) < 2:
        return ""
    example = [
        message("collections.level_example_item", code=code.lower()) for code in levels
    ]
    return message("collections.level_hint_multi_country", example=example)


def _content(
    code: str,
    descriptor: SourceDescriptor,
    channel: AccessChannel,
    *,
    level: str | Mapping[str, str] | None,
    lod: int | None,
    year: int | None,
    options: Mapping[str, str | None],
    horizontal_crs: str | None,
    countries: tuple[str, ...] = (),
    classes: Sequence[str] | None = None,
    whole_country: bool = False,
    version: str | None = None,
) -> CollectionPart:
    """Describe the content of one country part.

    Content of one country part: variant, layers, ATOM file or release, segment
    and request values. ``options``: ``format``, ``scale``, ``sheet_system``,
    ``network`` (``None`` = not given). ``countries``: the countries of an
    area request (hint of the per-country ``--level`` syntax). ``classes``:
    the ``layers`` of a land cover source whose packages hold class files
    (BDOO) or of an area read from a national archive (the codes of its
    layer groups, PGW; ``None`` = not given). ``version``: the release of the
    files of a published data set (CAMELS-PL; ``None`` = the newest the registry
    supports), an error for any other content.
    """
    product = descriptor.product
    params = channel.params
    level_value = country_value(level, code)
    given = {key: value for key, value in options.items() if value is not None}
    if isinstance(params, ReleaseFilesParams):
        offered = {"level": level_value, "lod": lod, "year": year, **given}
        return _release_content(
            code,
            descriptor,
            channel,
            params,
            offered=offered,
            horizontal_crs=horizontal_crs,
            classes=classes,
            whole_country=whole_country,
            version=version,
        )
    if version is not None:
        raise ValidationError(
            message(
                "collections.version_not_applicable",
                product=product,
                country=descriptor.country,
            ),
            option="release",
        )
    variant: PackageVariant | None = None
    layers: tuple[FeatureLayer, ...] = ()
    year_filter: int | None = None
    kept: tuple[str, ...] = ()
    choice: dict[str, object]
    if isinstance(params, UnitPackageParams):
        if level_value is not None:
            raise ValidationError(
                message("collections.level_not_for_packages", product=product),
                option="level",
            )
        # the year of index records filters them when it is not a variant
        record_year = params.index is not None and "year" not in choice_keys(params)
        variant = select_variant(
            params,
            subject=f"{_subject_flag(descriptor)} ({descriptor.country})",
            lod=_str(lod),
            year=None if record_year else _str(year),
            **given,
        )
        if record_year:
            year_filter = year
        kept = _chosen_classes(variant, classes, product, whole_country=whole_country)
        tokens = (*variant.segment_tokens, *_class_tokens(kept))
        segment = content_segment(descriptor.key, tokens)
        ext = params.unpack or FILE_SUFFIX[variant.file_kind]
        choice = {
            key: value
            for key, value in (("lod", lod), ("year", year), *given.items())
            if value is not None
        }
        if kept:
            choice["layers"] = list(kept)
        crs = channel.horizontal_crs
    elif isinstance(params, AtomFilesParams):
        selecting = dict(params.choice)
        rest = [(k, v) for k, v in given.items() if k not in selecting]
        for name, value in (
            ("level", level_value),
            ("lod", lod),
            ("year", year),
            *rest,
        ):
            if value is not None:
                raise ValidationError(
                    message(
                        "collections.flag_not_for_national_file",
                        cli_flag=cli_flag(name),
                        product=product,
                        country=descriptor.country,
                    ),
                    option=name,
                )
        _check_selecting(
            selecting,
            given,
            message("collections.national_file_subject", product=product, code=code),
        )
        _chosen_classes(None, classes, product, whole_country=whole_country)
        check_atom_crs(params, horizontal_crs)
        segment = content_segment(
            descriptor.key, atom_segment_tokens(params, horizontal_crs)
        )
        ext = ".zip"
        choice = dict(given)
        crs = horizontal_crs or channel.horizontal_crs
    elif isinstance(params, ArchiveLayersParams):
        layers, tokens, choice = _archive_content(
            params, descriptor, level_value, lod, year, given, classes
        )
        segment = content_segment(descriptor.key, tokens)
        ext = ".gpkg"
        crs = params.native_crs
    else:
        assert isinstance(params, FeatureBBoxParams)
        layers, tokens, choice = _feature_content(
            params, descriptor, code, level, level_value, lod, year, given, countries
        )
        segment = content_segment(descriptor.key, tokens)
        _chosen_classes(None, classes, product)
        ext = ".gpkg"
        crs = params.native_crs
        if horizontal_crs is not None and horizontal_crs != crs:
            raise ValidationError(
                message(
                    "collections.hcrs_area_service_crs",
                    horizontal_crs=horizontal_crs,
                    product=product,
                    country=descriptor.country,
                    crs=crs,
                ),
                option="horizontal_crs",
                allowed=(crs,),
            )
    if horizontal_crs is not None and horizontal_crs != crs:
        raise ValidationError(
            message(
                "collections.hcrs_file_only_crs",
                horizontal_crs=horizontal_crs,
                product=product,
                country=descriptor.country,
                crs=crs,
            ),
            option="horizontal_crs",
            allowed=(crs,),
        )
    if horizontal_crs is not None:
        choice["horizontal_crs"] = horizontal_crs
    return CollectionPart(
        code,
        descriptor,
        channel,
        variant,
        layers,
        segment,
        ext,
        choice,
        year_filter=year_filter,
        classes=kept,
    )


def _release_content(
    code: str,
    descriptor: SourceDescriptor,
    channel: AccessChannel,
    params: ReleaseFilesParams,
    *,
    offered: Mapping[str, object],
    horizontal_crs: str | None,
    classes: Sequence[str] | None,
    whole_country: bool,
    version: str | None,
) -> CollectionPart:
    """Return the part of the files of a release of a published data set (ADR-062).

    The release of ``version`` (the newest the registry supports without it) and
    the segment of the descriptor; the sidecar ``request`` names the release.

    Raises
    ------
    ValidationError
        A content option of another kind of product (``offered``: ``level``,
        ``lod``, ``year``, ``format``, ...), ``layers``, a ``horizontal_crs`` other
        than the CRS of the files, or a release that is refused or unknown.
    """
    product = descriptor.product
    for name, value in offered.items():
        if value is not None:
            raise ValidationError(
                message(
                    "collections.flag_not_for_release_files",
                    cli_flag=cli_flag(name),
                    product=product,
                    country=descriptor.country,
                ),
                option=name,
            )
    _chosen_classes(None, classes, product, whole_country=whole_country)
    crs = channel.horizontal_crs
    if horizontal_crs is not None and horizontal_crs != crs:
        raise ValidationError(
            message(
                "collections.hcrs_file_only_crs",
                horizontal_crs=horizontal_crs,
                product=product,
                country=descriptor.country,
                crs=crs,
            ),
            option="horizontal_crs",
            allowed=(crs,),
        )
    release = choose_release(params, version, product=product)
    choice: dict[str, Any] = {"release": release.version}
    if horizontal_crs is not None:
        choice["horizontal_crs"] = horizontal_crs
    return CollectionPart(
        code,
        descriptor,
        channel,
        None,
        (),
        content_segment(descriptor.key, ()),
        descriptor.default_extension,
        choice,
        release=release,
    )


def _chosen_classes(
    variant: PackageVariant | None,
    classes: Sequence[str] | None,
    product: str,
    *,
    whole_country: bool = False,
) -> tuple[str, ...]:
    """Return the classes ``layers`` keeps from each package of ``variant``, sorted.

    The classes ``layers`` keeps from each package of ``variant``, sorted
    (``()``: not given). ``whole_country``: the content is the national file
    of ``whole_country`` (its refusal names both options).

    Raises
    ------
    ValidationError
        ``layers`` for content without classes (a national file, objects of
        an area, a package stored whole), an empty choice or a class the
        release does not publish (the text lists its classes).
    """
    if classes is None:
        return ()
    published = variant.classes if variant is not None else ()
    if variant is None or not published:
        if whole_country:
            raise ValidationError(
                message("collections.layers_not_for_national_file", product=product),
                options=("layers", "whole_country"),
            )
        raise ValidationError(
            message("collections.layers_not_applicable", product=product),
            option="layers",
        )
    wanted = tuple(sorted({code.strip().upper() for code in classes}))
    where = " ".join(f"{cli_flag(key)} {value}" for key, value in variant.choice)
    unknown = [code for code in wanted if code not in published]
    if not wanted or unknown:
        problem = (
            message(
                "collections.layers_unknown_classes",
                unknown=",".join(unknown),
                product=product,
                where=where,
            )
            if unknown
            else message(
                "collections.layers_need_one_class", product=product, where=where
            )
        )
        raise ValidationError(
            message(
                "collections.layers_problem_available",
                problem=problem,
                published=", ".join(published),
            ),
            option="layers",
            allowed=tuple(published),
        )
    return wanted


def _check_selecting(
    selecting: Mapping[str, str], given: Mapping[str, str], where: str
) -> None:
    """Check whether a given option value equals the channel's value."""
    for key, value in given.items():
        if key in selecting and selecting[key] != value:
            raise ValidationError(
                message(
                    "collections.selection_not_available",
                    cli_flag=cli_flag(key),
                    value=value,
                    where=where,
                    available=selecting[key],
                ),
                option=key,
                allowed=(selecting[key],),
            )


def _archive_content(
    params: ArchiveLayersParams,
    descriptor: SourceDescriptor,
    level_value: str | None,
    lod: int | None,
    year: int | None,
    given: Mapping[str, str],
    classes: Sequence[str] | None,
) -> tuple[tuple[FeatureLayer, ...], tuple[str, ...], dict[str, object]]:
    """Return the layers, segment tokens and request values of an archive area.

    ``classes``: the ``layers`` codes - the groups of the layers
    (``FeatureLayer.code``, the feature datasets of PGW) in any letter case;
    ``None``: every layer, no token. A choice is one token (ADR-059 decision 5):
    the codes sorted, lowercase, ``_`` written as ``-``, joined by ``-``; the
    request lists them as published.

    Raises
    ------
    ValidationError
        A content option of another kind of channel (``level``, ``lod``,
        ``year``, ``format``, ...), an empty choice or an unknown code.
    """
    product, country = descriptor.product, descriptor.country
    offered = {"level": level_value, "lod": lod, "year": year, **given}
    for name, value in offered.items():
        if value is not None:
            raise ValidationError(
                message(
                    "collections.flag_not_for_area_features",
                    cli_flag=cli_flag(name),
                    product=product,
                    country=country,
                ),
                option=name,
            )
    if classes is None:
        return params.layers, (), {}
    codes = _distinct(layer.code for layer in params.layers)
    spelled = {code.upper(): code for code in codes}
    wanted = [code.strip() for code in classes]
    unknown = [code for code in wanted if code.upper() not in spelled]
    if not wanted or unknown:
        problem = (
            message(
                "collections.layers_unknown_groups",
                unknown=",".join(unknown),
                product=product,
            )
            if unknown
            else message("collections.layers_need_one_group", product=product)
        )
        raise ValidationError(
            message(
                "collections.layers_problem_available",
                problem=problem,
                published=", ".join(codes),
            ),
            option="layers",
            allowed=codes,
        )
    chosen = {spelled[code.upper()] for code in wanted}
    published = [code for code in codes if code in chosen]
    token = layer_groups_token(published)
    layers = tuple(layer for layer in params.layers if layer.code in chosen)
    return layers, (token,), {"layers": published}


def _feature_content(
    params: FeatureBBoxParams,
    descriptor: SourceDescriptor,
    code: str,
    level: str | Mapping[str, str] | None,
    level_value: str | None,
    lod: int | None,
    year: int | None,
    given: Mapping[str, str],
    countries: tuple[str, ...],
) -> tuple[tuple[FeatureLayer, ...], tuple[str, ...], dict[str, object]]:
    """Return the layers, segment tokens and request values of a ``feature_bbox`` part.

    Layers, segment tokens and request values of a ``feature_bbox`` part:
    the values of the channel ``choice`` and of its ``selection_key``.
    """
    product = descriptor.product
    where = message(
        "collections.area_product_subject", product=product, country=descriptor.country
    )
    for name, number in (("lod", lod), ("year", year)):
        if number is not None:
            raise ValidationError(
                message(
                    "collections.flag_not_for_area_state",
                    cli_flag=cli_flag(name),
                    product=product,
                    country=descriptor.country,
                ),
                option=name,
            )
    selecting = dict(params.choice)
    selector = params.selection_key if params.selection == "level" else None
    for key in given:
        if key not in selecting and key != selector:
            raise ValidationError(
                message(
                    "collections.flag_not_for_area_features",
                    cli_flag=cli_flag(key),
                    product=product,
                    country=descriptor.country,
                ),
                option=key,
            )
    _check_selecting(selecting, given, where)
    choice: dict[str, object] = dict(selecting)
    tokens = tuple(selecting.values())
    codes = _distinct(layer.code for layer in params.layers)
    if selector is None:
        if level_value is not None:
            content = (
                ", ".join(codes)
                if len(codes) <= _LISTED_LAYERS
                else message("collections.layers_count", count=len(codes))
            )
            raise ValidationError(
                message(
                    "collections.level_not_for_fixed_content",
                    subject_flag=_subject_flag(descriptor),
                    content=content,
                ),
                option="level",
            )
        return params.layers, tokens, choice
    if selector == "level":
        value = level_value
        hint = _level_hint(level, descriptor.product) if len(countries) > 1 else ""
        unknown = message(
            "collections.unknown_level", product=product, country=descriptor.country
        )
    else:
        if level_value is not None:
            raise ValidationError(
                message(
                    "collections.level_not_applicable",
                    product=product,
                    selector=selector,
                    codes=", ".join(codes),
                ),
                option="level",
            )
        value, unknown = (
            given.get(selector),
            message("collections.unavailable_for_where", where=where),
        )
        hint = _option_hint(descriptor, selector, countries)
    if value is None:
        raise ValidationError(
            message(
                "collections.selector_required",
                cli_flag=cli_flag(selector),
                where=where,
                codes=", ".join(codes),
                hint=hint,
            ),
            option=selector,
            allowed=codes,
            reason="missing_option",
        )
    if value not in codes:
        raise ValidationError(
            message(
                "collections.selector_value_unknown",
                cli_flag=cli_flag(selector),
                value=value,
                unknown=unknown,
                codes=", ".join(codes),
                hint=hint,
            ),
            option=selector,
            allowed=codes,
        )
    layers = tuple(layer for layer in params.layers if layer.code == value)
    return layers, (*tokens, value), {**choice, selector: value}


def _selection_kind(
    args: dict[str, Any], descriptors: Mapping[str, SourceDescriptor]
) -> str:
    """Return the kind of the one selection of a request.

    The kind of the one selection of a request (``area`` for a sheet,
    bbox or geometry); ``layer`` only with ``geometry``.

    Raises
    ------
    ValidationError
        Not exactly one selection (the text names the selections of the
        product in the request's country) or ``layer`` without ``geometry``.
    """
    given = [
        name
        for name in ("teryt", "ku", "sheet", "bbox", "geometry")
        if args[name] is not None
    ] + (["whole_country"] if args["whole_country"] else [])
    if len(given) != 1:
        raise ValidationError(
            _choice_text(descriptors, args["country"]),
            options=tuple(given)
            if len(given) > 1
            else _selection_names(descriptors, args["country"]),
        )
    check_layer(args["layer"], args["geometry"], landcover=_is_landcover(descriptors))
    return {"sheet": "area", "bbox": "area", "geometry": "area"}.get(given[0], given[0])


def _is_landcover(descriptors: Mapping[str, SourceDescriptor]) -> bool:
    """Check whether the descriptor is a land cover source rather than a product.

    A land cover source (``landcover download``) rather than a collection
    product.
    """
    return any(
        d.storage_subdir.split("/", 1)[0] == _LANDCOVER_GROUP
        for d in descriptors.values()
    )


def _to_crs(bbox: BBox, crs: str) -> BBox:
    """Return the area in the native CRS of a service."""
    if bbox.crs == crs:
        return bbox
    if crs == "EPSG:2180":
        return bbox_to_2180(bbox)
    if is_czech_crs(crs) or is_czech_crs(bbox.crs):
        from kartograf.providers.cuzk.raster import bbox_to_crs

        return bbox_to_crs(bbox, crs)
    return transform_bbox(bbox, crs)


def _codes_example(descriptors: Mapping[str, SourceDescriptor]) -> str:
    """Return the example of a ``layers`` list in a message: codes of the product."""
    for descriptor in descriptors.values():
        for channel in descriptor.channels:
            if isinstance(channel.params, ArchiveLayersParams):
                codes = _distinct(layer.code for layer in channel.params.layers)
                return repr(list(codes[:2]))
    return "['ADJA', 'PTWP']"


def validate_collection_request(
    *,
    product: str | None,
    root: str | Path | None = None,
    country: str | None = None,
    teryt: str | None = None,
    ku: str | None = None,
    sheet: str | None = None,
    bbox: BBox | None = None,
    geometry: str | Path | None = None,
    layer: str | None = None,
    whole_country: bool = False,
    level: str | Mapping[str, str] | None = None,
    lod: int | None = None,
    year: int | None = None,
    format: str | None = None,
    scale: str | None = None,
    sheet_system: str | None = None,
    network: str | Mapping[str, str] | None = None,
    horizontal_crs: str | None = None,
    layers: Sequence[str] | None = None,
    release: str | None = None,
) -> CollectionRequest:
    """Check a collection request without network (ADR-042 D2, ADR-043).

    The same rules as ``download_collection`` and ``check_collection``
    (they call it first): ``bbox`` coordinates, exactly one of ``teryt``
    (2 digits = voivodeship, 4 = powiat; PL), ``ku`` (CZ cadastral area,
    6 digits), ``sheet``, ``bbox``, ``geometry``, ``whole_country``;
    ``product`` of the registry; ``country`` (``pl``/``cz``/``auto``)
    required with an area and with ``whole_country`` (``auto`` not), from
    the code with ``sheet``, ``pl`` with ``teryt``, ``cz`` with ``ku``; a
    channel for the kind of selection and the option values (``format``,
    ``scale``, ``sheet_system``, ``network`` - the values of the
    descriptors; ``network`` also per country with ``auto``:
    ``{"pl": "horizontal", "cz": "gnss"}``); an option only the source of
    the other country has applies to that country's part of ``auto`` and is
    an error for this country alone; the variant (``lod``, ``year`` and those
    options) required when the source publishes several, a level (``level``,
    per country with ``auto``) for an area of a product with levels;
    ``horizontal_crs`` only equal to the CRS of the file; ``layers`` (an area
    of a product read from a national archive: the codes of its layer groups,
    any letter case; PGW ``PGW_WP``, ``JCWPd``, ``SIG``) not empty and known;
    ``release`` (the files of a published data set, ``camels``: a release the
    registry supports, the newest without it; a refused or unknown one is named).
    ``country``, ``format``, ``horizontal_crs`` and the ``bbox`` CRS are taken
    in any case (``PL``, ``shp``, ``epsg:5514``). Reads the geometry file (its
    envelope) - never the network.

    Raises
    ------
    ValidationError
        Any invalid or missing choice; the text names the CLI flags.
    """
    return _resolve(dict(locals()), NoticeSink(None))


def _resolve(
    args: dict[str, Any],
    sink: NoticeSink,
    descriptors: dict[str, SourceDescriptor] | None = None,
) -> CollectionRequest:
    """Validate a collection request and report the notices of the area choice.

    ``validate_collection_request`` with the notices of the area choice;
    ``descriptors``: the sources by country (default: the collection
    descriptors of ``product``; a land cover source passes its own).
    """
    if args["bbox"] is not None:  # the CLI parses --bbox first: the same first error
        args["bbox"] = validate_request_bbox(args["bbox"])
    # library calls only: the CLI parses its flags
    require_bool(args["whole_country"], "--whole-country")
    for name in ("lod", "year"):
        if args[name] is not None:
            require_int(args[name], cli_flag(name))
    for name in ("teryt", "ku", "sheet", "release", *_OPTION_NAMES):
        if name not in _PER_COUNTRY_OPTIONS and args[name] is not None:
            require_str(args[name], cli_flag(name))
    for name in _PER_COUNTRY_OPTIONS:
        check_per_country(args[name], cli_flag(name))
    # enumerated values in any case: the spelling of the registry (UX-11)
    args["country"] = canonical_country(args["country"])
    args["format"] = canonical_format(args["format"])
    args["horizontal_crs"] = canonical_crs(args["horizontal_crs"])
    product = args["product"]
    if descriptors is None:
        descriptors = _descriptors(product)
    # ``layers``: the classes of a land cover source (``landcover_request``) or
    # the layer groups of an area read from a national archive (PGW)
    classes = args["layers"]
    if classes is not None:
        require_codes(classes, "--layers", _codes_example(descriptors))
    kind = _selection_kind(args, descriptors)
    check_per_country(args["level"], "--level")
    country = args["country"]
    if country is not None and country not in _COLLECTION_COUNTRIES:
        raise ValidationError(
            message(
                "collections.unknown_country",
                country=country,
                country_choices=country_choices(_COLLECTION_COUNTRIES),
            ),
            option="country",
            allowed=_COLLECTION_COUNTRIES,
        )
    if country in FILE_COUNTRY_KEYS and kind != "whole_country":
        # the register of the country is read only as its national file (ADR-066)
        selection = next(
            name
            for name in ("teryt", "ku", "sheet", "bbox", "geometry")
            if args[name] is not None
        )
        raise ValidationError(
            message(
                "collections.national_file_country",
                country=country,
                cli_flag=cli_flag(selection),
            ),
            options=("country", selection),
        )
    auto = country == "auto"
    options = {name: args[name] for name in _OPTION_NAMES}
    content = {
        "level": args["level"],
        "lod": args["lod"],
        "year": args["year"],
        "options": options,
        "horizontal_crs": args["horizontal_crs"],
        "classes": classes,
        "version": args["release"],
    }
    teryt, ku = args["teryt"], args["ku"]
    root = resolve_root(args["root"])

    def part(
        code: str, area_kind: str, countries: tuple[str, ...] = ()
    ) -> CollectionPart:
        descriptor = descriptors.get(code)
        if descriptor is None:
            by_unit = area_kind in ("teryt", "ku")
            raise ValidationError(
                message(
                    "collections.product_limited_availability",
                    product=product,
                    descriptors=", ".join(sorted(descriptors)),
                ),
                option=area_kind if by_unit else "country",
                allowed=None
                if by_unit
                else tuple(sorted(code.lower() for code in descriptors)),
            )
        here = _country_options(options, descriptor, descriptors, auto=auto)
        channel = _channel_for(descriptor, area_kind, teryt, here, countries)
        return _content(
            code,
            descriptor,
            channel,
            countries=countries,
            whole_country=area_kind == "whole_country",
            **{**content, "options": here},
        )

    if kind == "teryt":
        assert teryt is not None
        if country not in (None, "pl"):
            raise ValidationError(
                message("collections.teryt_is_pl_code", country=country),
                options=("teryt", "country"),
            )
        if not _TERYT.fullmatch(teryt):
            raise ValidationError(
                message("collections.invalid_teryt_code", teryt=teryt),
                option="teryt",
            )
        require_voivodeship(teryt)
        return CollectionRequest(product, root, teryt, False, (part("PL", "teryt"),))
    if kind == "ku":
        assert ku is not None
        if country not in (None, "cz"):
            raise ValidationError(
                message("collections.ku_is_cz_code", country=country),
                options=("ku", "country"),
            )
        if not _KU.fullmatch(ku):
            raise ValidationError(
                message("collections.invalid_ku_code", ku=ku),
                option="ku",
            )
        return CollectionRequest(product, root, None, False, (part("CZ", "ku"),), ku=ku)
    if kind == "whole_country":
        _require_whole_country(descriptors, country)
        if country not in (*COUNTRY_KEYS, *FILE_COUNTRY_KEYS):
            # the countries of this product: hydro has CZ only, so no --country pl
            countries = tuple(
                c
                for c in (*COUNTRY_KEYS, *FILE_COUNTRY_KEYS)
                if c.upper() in descriptors
            )
            choices = [f"--country {c}" for c in countries]
            what = (
                message("collections.national_file_one_country")
                if len(countries) > 1
                else message("collections.national_file")
            )
            raise ValidationError(
                message(
                    "collections.whole_country_requires", choices=choices, what=what
                ),
                option="country",
                allowed=countries,
            )
        whole = part(country.upper(), "whole_country")
        return CollectionRequest(product, root, None, True, (whole,))
    if args["sheet"] is not None:
        return CollectionRequest(
            product,
            root,
            None,
            False,
            (_sheet_part(args, descriptors, part, options),),
        )
    if country is None:
        raise ValidationError(
            message(
                "collections.country_required_area", country_choices=COUNTRY_CHOICES
            ),
            option="country",
            allowed=COUNTRIES,
            reason="missing_option",
        )
    return CollectionRequest(
        product, root, None, False, _area_parts(args, descriptors, part, sink)
    )


def _is_pl_sheet(sheet: str) -> bool:
    try:
        SheetParser(sheet)
    except ValidationError:
        return False
    return True


def _sheet_part(
    args: dict[str, Any],
    descriptors: dict[str, SourceDescriptor],
    part: Callable[..., CollectionPart],
    options: dict[str, str | None],
) -> CollectionPart:
    """Return the part of a sheet code (ADR-039 D4, ADR-043).

    A PL sheet code is an area: its extent (EPSG:2180) for objects, powiats
    and tiles, the sheets of a series intersecting it (its geographic extent:
    the series sheet itself, its sub-sheets' parent or the sheets inside a
    coarser sheet) for a channel of PL map sheets. A code that is not a PL
    sheet code is the sheet itself of a product whose CZ channel addresses
    a CUZK sheet index layer (``MAPNOM``, checked against the layer when the
    units are built).
    """
    from kartograf.core.parser_registry import detect_system, ztm_sheet_system

    sheet, country = args["sheet"].strip(), args["country"]
    cz = descriptors.get("CZ")
    if (
        cz is not None
        and country in (None, "auto", "cz")
        and not _is_pl_sheet(sheet)
        and _cuzk_sheet_channel(cz)
    ):
        if cz.key == "cz.cuzk.ztm":
            inferred = ztm_sheet_system(sheet)
            selected = options["sheet_system"]
            if inferred is not None and selected is not None and selected != inferred:
                raise ValidationError(
                    message(
                        "collections.sheet_system_mismatch",
                        sheet=sheet,
                        inferred=inferred,
                        selected=selected,
                    ),
                    options=("sheet", "sheet_system"),
                )
            if inferred is not None:
                options["sheet_system"] = inferred
        base = part("CZ", "area")
        grid = base.variant.sheet_grid if base.variant is not None else None
        if grid is None or grid.system != "cuzk":
            raise ValidationError(
                message(
                    "collections.cz_no_sheets_variant", sheet=sheet, product=cz.product
                ),
                option="sheet",
            )
        if not _MAPNOM.fullmatch(sheet):
            raise ValidationError(
                message("collections.invalid_cuzk_sheet_code", sheet=sheet),
                option="sheet",
            )
        return replace(base, sheet=sheet, parent={"sheet": sheet, "countries": ["CZ"]})
    system = detect_system(sheet)
    if "PL" not in descriptors:  # a source of CZ only: a sheet code is no area
        only = next(iter(descriptors.values()))
        raise ValidationError(
            message(
                "collections.cz_sheet_no_area",
                subject_flag=_subject_flag(only),
                sheet=sheet,
            ),
            option="sheet",
        )
    if country not in (None, "auto") and country != system.country.lower():
        raise ValidationError(
            message(
                "collections.sheet_country_mismatch",
                sheet=sheet,
                name=system.name,
                country=system.country,
                country_2=country,
            ),
            options=("sheet", "country"),
        )
    if system.country != "PL":
        raise ValidationError(
            message("collections.sheet_needs_pl", sheet=sheet, name=system.name),
            option="sheet",
        )
    parser = SheetParser(sheet)
    parent = {"sheet": parser.sheet, "countries": ["PL"]}
    base = part("PL", "area")
    grid = base.variant.sheet_grid if base.variant is not None else None
    if grid is not None and grid.system == "1992":
        area = parser.get_bbox(crs="EPSG:4326")
        return replace(base, area=area, sheet=parser.sheet, parent=parent)
    extent = parser.get_bbox(crs="EPSG:2180")
    return replace(base, area=_part_area(base, extent), parent=parent)


def _part_area(base: CollectionPart, area: BBox) -> BBox:
    params = base.channel.params
    if isinstance(params, FeatureBBoxParams | ArchiveLayersParams):
        return _to_crs(area, params.native_crs)
    return area


def _area_parts(
    args: dict[str, Any],
    descriptors: dict[str, SourceDescriptor],
    part: Callable[..., CollectionPart],
    sink: NoticeSink,
) -> tuple[CollectionPart, ...]:
    """Country parts of a bbox/geometry area (``auto``: clipped, narrowed)."""
    product, country = args["product"], args["country"]
    geometry = args["geometry"]
    area_argument = "bbox" if geometry is None else "geometry"
    if geometry is not None:
        path = Path(geometry)
        layer = resolve_geometry_layer(path, args["layer"], sink)
        area = geometry_envelope(path, layer)
    else:
        area = args["bbox"]
    auto = country == "auto"
    if auto:
        found = countries_for_bbox(area)
        if not found:
            raise ValidationError(
                message("collections.area_no_country"),
                option=area_argument,
            )
        countries = tuple(code for code in found if code in descriptors)
        if not countries:
            raise ValidationError(
                message(
                    "collections.product_country_mismatch",
                    product=product,
                    descriptors=", ".join(sorted(descriptors)),
                    found=", ".join(found),
                ),
                options=("product", area_argument),
            )
        if countries != found:
            code = AUTO_NARROWED_TO_PL if countries == ("PL",) else AUTO_NARROWED_TO_CZ
            sink.emit(
                "info",
                code,
                message(
                    "collections.country_auto_product",
                    cs=", ".join(c.lower() for c in countries),
                    product=product,
                    descriptors=", ".join(sorted(descriptors)),
                ),
            )
    else:
        countries = (country.upper(),)
    bases = {code: part(code, "area", countries) for code in countries}
    if not auto and bases[countries[0]].descriptor.key not in _WORLD_EXTENT:
        flag = "--bbox" if geometry is None else "--geometry"
        error = outside_country(area, countries[0], flag=flag)
        if error is not None:
            raise ValidationError(error, option=area_argument)
    cz = bases.get("CZ")
    cz_params = cz.channel.params if cz is not None else None
    cz_crs = (
        cz_params.native_crs
        if isinstance(cz_params, FeatureBBoxParams)
        else "EPSG:5514"
    )
    pieces = {
        code: country_bbox(area, code, auto=auto, cz_crs=cz_crs) for code in countries
    }
    if auto:
        emit_clipping_notices(sink, area, countries, pieces)
    parent = parent_request_for(area, countries)
    parts = []
    for code in countries:
        base = bases[code]
        native = _part_area(base, pieces[code].bbox)
        derived = auto or geometry is not None or native != area
        packages = not isinstance(
            base.channel.params, FeatureBBoxParams | ArchiveLayersParams
        )
        parts.append(
            replace(base, area=native, parent=parent if derived or packages else None)
        )
    return tuple(parts)


# =============================================================================
# Unit jobs (one file each)
# =============================================================================


@dataclass(frozen=True)
class UnitJob:
    """One file of a collection request: its slot, request and source.

    ``url`` + ``variant``: a package (``whole_country`` = a national file,
    its size announced before the transfer); ``record``: the index record
    of a sheet or tile (URL, version label with signal ``index``, the
    sidecar ``extra.source``); ``layers`` + ``bbox``: the objects of an
    area; ``atom`` = a file of an ATOM feed: the dataset ``atom_key`` (a
    voivodeship TERYT code; ``""`` = the only dataset, the national file) in
    the CRS ``atom_crs`` (its URL and edition come from the feed at run
    time). ``request`` is the sidecar ``request`` (the user's choice in
    this unit), ``parent`` its ``extra.parent_request``, ``extra`` more
    ``extra`` of the sidecar, ``classes`` the classes kept from the package
    (``layers``; ``()`` = the package as published). ``sized``: the size of
    the file was asked before the transfer (the volume check of an area),
    ``size`` = its bytes (``None``: not known), ``atom_file`` = the file of
    the ATOM feed found then - the transfer asks for neither again.
    ``unchecked``: a sheet with a local version in the default mode - its
    index record was not asked (ADR-036 erratum 3), the local version is
    used as it is. ``archive``: the job of the national archive whose layers
    this area job reads (``ArchiveLayersParams``, ADR-059; it runs first, and
    the area has no file when it fails); ``None``: a file of its own source.
    """

    descriptor: SourceDescriptor
    channel: AccessChannel
    country: str
    unit: str
    slot: FileSlot
    request: dict[str, Any]
    parent: dict[str, Any] | None = None
    variant: PackageVariant | None = None
    url: str | None = None
    layers: tuple[FeatureLayer, ...] = ()
    bbox: BBox | None = None
    whole_country: bool = False
    atom: bool = False
    atom_crs: str | None = None
    atom_key: str = ""
    record: IndexRecord | None = None
    extra: dict[str, Any] = field(default_factory=dict[str, Any])
    classes: tuple[str, ...] = ()
    size: int | None = None
    sized: bool = False
    atom_file: AtomFile | None = None
    unchecked: bool = False
    archive: "UnitJob | None" = None

    @property
    def key(self) -> _SLOT_KEY:
        """Return the slot identity (segment, hierarchy, name)."""
        return (self.slot.segment, self.slot.hierarchy, self.slot.name)

    @property
    def signal(self) -> SignalKind:
        """Freshness signal of the job's channel (ADR-042 D6)."""
        return self.channel.update_signal


def _class_tokens(classes: Sequence[str]) -> tuple[str, ...]:
    """Return the segment token of the chosen classes.

    Segment token of the chosen classes (``kuik-skpp``; ``()``: none) -
    another content, another segment (ADR-042 D8, as BDOT10k ``--layers``).
    """
    return ("-".join(classes),) if classes else ()


def _related_roots(
    root: Path,
    descriptor: SourceDescriptor,
    params: UnitPackageParams,
    variant: PackageVariant,
    ext: str,
    *,
    teryt: str | None,
    country: str | None,
    classes: tuple[str, ...] = (),
) -> tuple[Path, ...]:
    """Version directories of the same unit in other editions (ADR-042 D7).

    Editions of one content: variants whose choice differs only in the
    values equal to the edition (``year``) - same format, same LoD, the
    same chosen classes. Only existing directories.
    """
    if variant.edition is None:
        return ()
    edition_keys = {key for key, value in variant.choice if value == variant.edition}
    if not edition_keys:
        return ()
    rest = {(k, v) for k, v in variant.choice if k not in edition_keys}
    roots = []
    for other in params.variants:
        if other.edition in (None, variant.edition):
            continue
        if {(k, v) for k, v in other.choice if k not in edition_keys} != rest:
            continue
        tokens = (*other.segment_tokens, *_class_tokens(classes))
        segment = content_segment(descriptor.key, tokens)
        other_slot = unit_slot(root, segment, ext, teryt=teryt, country=country)
        if other_slot.versions_root.is_dir():
            roots.append(other_slot.versions_root)
    return tuple(roots)


def _country_unit(country: str, theme: str | None) -> str:
    """Return the unit of a national file.

    Unit of a national file: the country code, with the theme of a
    national product of several files after ``_`` (``pl_obiekty-fizjograficzne``,
    ADR-044 D7).
    """
    code = country.lower()
    return code if theme is None else f"{code}_{theme.lower().replace('_', '-')}"


def package_job(
    root: Path,
    descriptor: SourceDescriptor,
    channel: AccessChannel,
    variant: PackageVariant,
    *,
    country: str,
    teryt: str | None,
    request: dict[str, Any],
    parent: dict[str, Any] | None = None,
    theme: str | None = None,
    classes: tuple[str, ...] = (),
) -> UnitJob:
    """Return the package of one unit or the national file.

    The package of one unit (``teryt``) or the national file (``teryt=None``;
    ``theme``: one file of a national product of several themes; ``classes``:
    only the members of these classes are stored).
    """
    params = channel.params
    assert isinstance(params, UnitPackageParams)
    tokens = (*variant.segment_tokens, *_class_tokens(classes))
    segment = content_segment(descriptor.key, tokens)
    ext = params.unpack or FILE_SUFFIX[variant.file_kind]
    code = None if teryt is not None else _country_unit(country, theme)
    related = _related_roots(
        root,
        descriptor,
        params,
        variant,
        ext,
        teryt=teryt,
        country=code,
        classes=classes,
    )
    slot = unit_slot(
        root, segment, ext, teryt=teryt, country=code, related_roots=related
    )
    return UnitJob(
        descriptor=descriptor,
        channel=channel,
        country=country,
        unit=teryt if teryt is not None else str(code),
        slot=slot,
        request=request,
        parent=parent,
        variant=variant,
        url=package_url(variant, teryt=teryt, theme=theme),
        whole_country=teryt is None,
        classes=classes,
    )


def _feature_job(root: Path, part: CollectionPart) -> UnitJob:
    assert part.area is not None
    slot = unit_slot(root, part.segment, part.ext, bbox=part.area)
    return UnitJob(
        descriptor=part.descriptor,
        channel=part.channel,
        country=part.country,
        unit=bbox_cutout_path(".", "", part.area, "").name,
        slot=slot,
        request={
            "bbox": bbox_coords(part.area),
            "crs": part.area.crs,
            **part.choice,
        },
        parent=part.parent,
        layers=part.layers,
        bbox=part.area,
    )


def _archive_jobs(root: Path, part: CollectionPart) -> list[UnitJob]:
    """Return the national archive and the GeoPackage of an archive area (ADR-059).

    The archive is the file of the descriptor's national channel with the request
    of that file and the area request as ``extra.parent_request`` (an area that
    downloads it created that version); its size is announced as a unit file's
    (``DOWNLOAD_SIZE``). The GeoPackage reads it (``UnitJob.archive``).
    """
    assert part.area is not None
    channel = _national_channel(part.descriptor)
    params = channel.params
    assert isinstance(params, UnitPackageParams)
    (variant,) = params.variants
    archive = package_job(
        root,
        part.descriptor,
        channel,
        variant,
        country=part.country,
        teryt=None,
        request={"whole_country": True},
        parent=part.parent or parent_request_for(part.area, [part.country]),
    )
    archive = replace(archive, whole_country=False)
    return [archive, replace(_feature_job(root, part), archive=archive)]


def _atom_job(root: Path, part: CollectionPart) -> UnitJob:
    """Return the national file of an ATOM channel (``whole_country``)."""
    code = part.country.lower()
    crs = part.choice.get("horizontal_crs")
    return UnitJob(
        descriptor=part.descriptor,
        channel=part.channel,
        country=part.country,
        unit=code,
        slot=unit_slot(root, part.segment, part.ext, country=code),
        request={"whole_country": True, **part.choice},
        whole_country=True,
        atom=True,
        atom_crs=crs if isinstance(crs, str) else None,
    )


def _area_voivodeships(
    part: CollectionPart, sink: NoticeSink, metadata: MetadataCache | None
) -> list[str]:
    """Return the voivodeships of the area of ``part``.

    The voivodeships of the area of ``part``: the first two digits of its
    PRG powiats, sorted and listed in a ``UNIT_LIST`` notice.

    Raises
    ------
    NoCoverageError
        The area intersects no powiat.
    DownloadError
        The PRG query failed.
    """
    assert part.area is not None
    what = part.descriptor.product
    teryts = discover_teryts_for_bbox(
        part.area, session=_session(), cache=metadata, timeout=PROBE_TIMEOUT
    )
    codes = sorted({teryt[:2] for teryt in teryts})
    if not codes:
        raise NoCoverageError(message("collections.area_no_voivodeship", what=what))
    named = ", ".join(f"{code} ({WOJEWODZTWO_NAMES.get(code, '?')})" for code in codes)
    sink.emit(
        "info",
        UNIT_LIST,
        message(
            "collections.area_voivodeships_list",
            what=what,
            codes_count=len(codes),
            named=named,
        ),
    )
    return codes


def _voivodeship_jobs(
    out: Path,
    part: CollectionPart,
    sink: NoticeSink,
    metadata: MetadataCache | None,
) -> list[UnitJob]:
    """Return the files of the voivodeships of an area from an ATOM feed.

    The files of the voivodeships of an area from an ATOM feed keyed by
    ``woj`` (the first two digits of the powiats of the area, PRG).
    """
    params = part.channel.params
    assert isinstance(params, AtomFilesParams) and part.area is not None
    if "woj" not in re.compile(params.entry_pattern).groupindex:
        raise ValueError(
            f"{part.descriptor.key}: ATOM channel area requires a woj group"
        )
    codes = _area_voivodeships(part, sink, metadata)
    return [
        UnitJob(
            descriptor=part.descriptor,
            channel=part.channel,
            country=part.country,
            unit=code,
            slot=unit_slot(out, part.segment, part.ext, teryt=code),
            request={"teryt": code, **part.choice},
            parent=part.parent,
            atom=True,
            atom_key=code,
            extra=part.extra,
        )
        for code in codes
    ]


def atom_area_request(
    descriptor_key: str,
    *,
    product: str,
    root: Path,
    area: BBox,
    parent: dict[str, Any] | None,
    choice: dict[str, Any],
    extra: dict[str, Any],
) -> CollectionRequest:
    """Build the request of the voivodeship files of an area from an ATOM channel.

    The request of the voivodeship files of an area from the ATOM channel
    of ``descriptor_key`` (``download_data``: NMT 100 m, plan E1; no network).

    ``area`` in any supported CRS, ``parent`` = ``extra.parent_request`` of
    the files, ``choice`` = the content values of their sidecar ``request``,
    ``extra`` = more ``extra`` of their sidecars. The files land in
    ``<storage_subdir>/teryt/<woj><ext>`` (track ``collection``).
    """
    descriptor = get_source(descriptor_key)
    channel = next(
        c for c in descriptor.channels if isinstance(c.params, AtomFilesParams)
    )
    assert isinstance(channel.params, AtomFilesParams)
    part = CollectionPart(
        country=descriptor.country,
        descriptor=descriptor,
        channel=channel,
        variant=None,
        layers=(),
        segment=content_segment(
            descriptor_key, atom_segment_tokens(channel.params, None)
        ),
        ext=".zip",
        choice=dict(choice),
        area=area,
        parent=parent,
        extra=dict(extra),
    )
    return CollectionRequest(product, Path(root), None, False, (part,))


def _record_job(
    part: CollectionPart,
    *,
    unit: str,
    slot: FileSlot,
    tokens: dict[str, str],
    request: dict[str, Any],
    record: IndexRecord | None = None,
) -> UnitJob:
    """Return the file of one sheet, tile or cadastral area.

    The file of one sheet, tile or cadastral area: the URL from the
    template (``tokens``) or from the unit's index record.
    """
    variant = part.variant
    assert variant is not None
    if variant.url_template is not None:
        url = package_url(variant, **tokens)
    elif record is not None:
        url = index_url(variant, record.urls, unit=unit)
    else:
        raise ValueError(
            f"{part.descriptor.key}: variant without a URL template requires a "
            f"record index"
        )
    return UnitJob(
        descriptor=part.descriptor,
        channel=part.channel,
        country=part.country,
        unit=unit,
        slot=slot,
        request=request,
        parent=part.parent,
        variant=variant,
        url=url,
        record=record,
    )


def _newest(records: Iterable[IndexRecord]) -> IndexRecord | None:
    """Return the newest record of a unit (year, then the label: date first)."""
    return max(records, key=lambda r: (r.year or 0, r.label), default=None)


def _series_sheets(grid: SheetGrid, area: BBox) -> list[str]:
    """Return the PL-1992 sheets of a series intersecting ``area``.

    PL-1992 sheets of a series (``grid.parts`` members) intersecting
    ``area`` with a positive area (``find_sheets_for_bbox``; the series is
    mapped by its number of members, never by a scale label, plan E).
    """
    label = series_scale(grid.parts or 0)
    if area.crs.strip().upper() not in _PL_GRID_CRS:
        area = _to_crs(area, "EPSG:4326")
    return find_sheets_for_bbox(area, label, "1992")


def _cuzk_sheets(
    part: CollectionPart, grid: SheetGrid, metadata: MetadataCache | None
) -> list[str]:
    """Return the ``MAPNOM`` of the CUZK sheet index layer of the part.

    ``MAPNOM`` of the CUZK sheet index layer of the part: the requested
    sheet (checked in the layer) or the sheets of its area.
    """
    from kartograf.providers.cuzk.sheets import SheetIndex

    if grid.layer is None or grid.crs is None:
        raise ValueError("The CUZK sheet grid requires a layer and a CRS (layer, crs)")
    index = SheetIndex(session=_session(), cache=metadata)
    if part.sheet is not None:
        return [index.sheet(grid.layer, part.sheet, crs=grid.crs).sheet]
    assert part.area is not None
    area = _to_crs(part.area, grid.crs)
    return [info.sheet for info in index.sheets_for_bbox(grid.layer, area)]


def _sheet_record(
    params: UnitPackageParams, variant: PackageVariant, sheet: str, year: int | None
) -> IndexRecord | None:
    """Return the newest index record of a PL sheet.

    The newest index record of a PL sheet (GetFeatureInfo at its centre or
    the WFS records of its extent); ``None``: the index has none.
    """
    index = params.index
    assert index is not None
    if variant.index_layer is None:
        raise ValueError("A variant with a record index requires index_layer")
    if index.kind == "wms_gfi":
        found = gfi_records(
            _session(), index, variant.index_layer, sheet, timeout=SERVICE_TIMEOUT
        )
    else:
        extent = SheetParser(sheet).get_bbox(crs="EPSG:2180")
        found = wfs_records(
            _session, index, variant.index_layer, extent, timeout=SERVICE_TIMEOUT
        )
    return _newest(
        r for r in found if r.unit == sheet and (year is None or r.year == year)
    )


def _sheet_jobs(
    out: Path,
    part: CollectionPart,
    product: str,
    sink: NoticeSink,
    metadata: MetadataCache | None,
    skip_local: bool = False,
) -> list[UnitJob]:
    """Return the files of the map sheets of an area or of a sheet (ADR-043).

    ``skip_local`` (the default download mode): a sheet with a local version
    is not asked for its index record (one GetFeatureInfo per sheet) - the
    job uses the local version (``UnitJob.unchecked``).
    """
    params, variant = part.channel.params, part.variant
    assert isinstance(params, UnitPackageParams) and variant is not None
    grid = variant.sheet_grid
    if grid is None:
        raise ValueError(f"{part.descriptor.key}: sheet variant without SheetGrid")
    cuzk = grid.system == "cuzk"
    if cuzk:
        sheets = _cuzk_sheets(part, grid, metadata)
    else:
        assert part.area is not None
        sheets = _series_sheets(grid, part.area)
    if not sheets:
        raise NoCoverageError(message("collections.area_no_sheet", product=product))
    slots = {
        sheet: unit_slot(
            out,
            part.segment,
            part.ext,
            mapnom=sheet if cuzk else None,
            sheet=None if cuzk else sheet,
        )
        for sheet in sheets
    }
    local = (
        {s for s in sheets if has_local(slots[s])}
        if skip_local and params.index is not None
        else set()
    )
    records: dict[str, IndexRecord] = {}
    if params.index is not None:
        for sheet in sheets:
            if sheet in local:
                continue
            record = _sheet_record(params, variant, sheet, part.year_filter)
            if record is not None:
                records[sheet] = record
        missing = [s for s in sheets if s not in records and s not in local]
        sheets = [s for s in sheets if s in records or s in local]
    else:
        missing = []
    if missing:
        text = message(
            "collections.sheets_list_missing",
            product=product,
            sheets_count=len(sheets),
            names_text=names_text(sheets) or "-",
            missing_count=len(missing),
            missing_names=names_text(missing),
        )
    else:
        text = message(
            "collections.sheets_list",
            product=product,
            sheets_count=len(sheets),
            names_text=names_text(sheets) or "-",
        )
    sink.emit("info", UNIT_LIST, text)
    if not sheets:
        year = (
            message("collections.from_year", year_filter=part.year_filter)
            if part.year_filter is not None
            else ""
        )
        raise NoCoverageError(
            message(
                "collections.index_no_records",
                product=product,
                year=year,
                names_text=names_text(missing),
            )
        )
    jobs = []
    for sheet in sheets:
        request = {"sheet": sheet, **part.choice}
        if sheet in local:
            jobs.append(
                UnitJob(
                    descriptor=part.descriptor,
                    channel=part.channel,
                    country=part.country,
                    unit=sheet,
                    slot=slots[sheet],
                    request=request,
                    parent=part.parent,
                    variant=variant,
                    unchecked=True,
                )
            )
            continue
        jobs.append(
            _record_job(
                part,
                unit=sheet,
                slot=slots[sheet],
                tokens={"sheet": sheet},
                request=request,
                record=records.get(sheet),
            )
        )
    return jobs


def _tile_jobs(
    out: Path,
    part: CollectionPart,
    product: str,
    sink: NoticeSink,
    metadata: MetadataCache | None,
) -> list[UnitJob]:
    """Return the files of the index tiles of an area.

    The files of the index tiles of an area: the newest record of each tile,
    or the record of the requested year (ADR-028, ADR-043). The records of
    the area come from the metadata cache when it has them (a repeated run
    works offline, as the PL sheet indexes).
    """
    params, variant = part.channel.params, part.variant
    assert isinstance(params, UnitPackageParams) and variant is not None
    index = params.index
    if index is None or index.kind != "wfs" or variant.index_layer is None:
        raise ValueError(f"{part.descriptor.key}: tiles require a WFS index")
    assert part.area is not None
    area = _to_crs(part.area, "EPSG:2180")
    found = wfs_records(
        _session,
        index,
        variant.index_layer,
        area,
        timeout=SERVICE_TIMEOUT,
        cache=metadata,
    )
    if not found:
        raise NoCoverageError(
            message(
                "collections.no_tiles_in_area", product=product, endpoint=index.endpoint
            )
        )
    by_tile: dict[tuple[str | None, str], list[IndexRecord]] = {}
    for record in found:
        by_tile.setdefault((record.zone, record.unit), []).append(record)
    year = part.year_filter
    chosen: dict[tuple[str | None, str], IndexRecord] = {}
    for key, records in sorted(
        by_tile.items(), key=lambda item: (item[0][0] or "", item[0][1])
    ):
        newest = _newest(r for r in records if year is None or r.year == year)
        if newest is not None:
            chosen[key] = newest
    if not chosen:
        years = sorted({r.year for r in found if r.year is not None})
        raise NoCoverageError(
            message(
                "collections.no_tiles_for_year",
                product=product,
                year=year,
                map=", ".join(map(str, years)) or "-",
            )
        )
    names = {key: f"{key[0]}/{key[1]}" if key[0] else key[1] for key in chosen}
    sink.emit(
        "info",
        UNIT_LIST,
        message(
            "collections.area_tiles_list",
            product=product,
            chosen_count=len(chosen),
            names_text=names_text(list(names.values())),
        ),
    )
    return [
        _record_job(
            part,
            unit=names[key],
            slot=unit_slot(out, part.segment, part.ext, tile=key[1], zone=key[0]),
            tokens={},
            request={"tile": names[key], **part.choice},
            record=record,
        )
        for key, record in chosen.items()
    ]


def _ku_jobs(
    out: Path,
    part: CollectionPart,
    request: CollectionRequest,
    sink: NoticeSink,
    metadata: MetadataCache | None,
) -> list[UnitJob]:
    """Return the packages of a CZ cadastral area or of the areas of an area.

    The packages of a CZ cadastral area or of the areas of an area (RUIAN;
    the answer for an area is kept in the metadata cache).
    """
    params = part.channel.params
    assert isinstance(params, UnitPackageParams)
    if request.ku is not None:
        codes = [request.ku]
    else:
        from kartograf.providers.cuzk.client import CuzkClient
        from kartograf.providers.cuzk.ruian import cadastral_areas_for_bbox

        if params.ku_layer is None:
            raise ValueError(f"{part.descriptor.key}: ku units require ku_layer")
        assert part.area is not None
        client = CuzkClient(session=_session(), timeout=SERVICE_TIMEOUT)
        areas = cadastral_areas_for_bbox(
            client,
            params.ku_layer,
            _to_crs(part.area, "EPSG:5514"),
            cache=metadata,
        )
        if not areas:
            raise NoCoverageError(
                message("collections.no_cadastral_territory", product=request.product)
            )
        codes = [area.code for area in areas]
        sink.emit(
            "info",
            UNIT_LIST,
            message(
                "collections.ruian_territories_list",
                product=request.product,
                codes_count=len(codes),
                names_text=names_text(codes),
            ),
        )
    return [
        _record_job(
            part,
            unit=code,
            slot=unit_slot(out, part.segment, part.ext, ku=code),
            tokens={"ku": code},
            request={"ku": code, **part.choice},
        )
        for code in codes
    ]


def _part_jobs(
    request: CollectionRequest,
    part: CollectionPart,
    sink: NoticeSink,
    metadata: MetadataCache | None,
    skip_local: bool,
) -> list[UnitJob]:
    """Return the unit jobs of one country part of a request (``_jobs``)."""
    out = request.root
    params = part.channel.params
    if part.layers:
        if (
            isinstance(params, FeatureBBoxParams | ArchiveLayersParams)
            and params.area_omitted
        ):
            sink.emit(
                "info",
                AREA_OMITTED,
                f"{part.descriptor.product}: {params.area_omitted}",
            )
        if isinstance(params, ArchiveLayersParams):
            return _archive_jobs(out, part)
        return [_feature_job(out, part)]
    if isinstance(params, AtomFilesParams):
        if request.whole_country:
            return [_atom_job(out, part)]
        return _voivodeship_jobs(out, part, sink, metadata)
    assert isinstance(params, UnitPackageParams) and part.variant is not None
    if params.unit == "sheet":
        return _sheet_jobs(out, part, request.product, sink, metadata, skip_local)
    if params.unit == "tile":
        return _tile_jobs(out, part, request.product, sink, metadata)
    if params.unit == "ku":
        return _ku_jobs(out, part, request, sink, metadata)
    if request.teryt is not None or request.whole_country:
        selection = (
            {"teryt": request.teryt}
            if request.teryt is not None
            else {"whole_country": True}
        )
        return [
            package_job(
                out,
                part.descriptor,
                part.channel,
                part.variant,
                country=part.country,
                teryt=request.teryt,
                request={**selection, **part.choice},
                theme=theme,
                classes=part.classes,
            )
            for theme in params.themes or (None,)
        ]
    assert part.area is not None
    if params.unit == "woj":
        units = _area_voivodeships(part, sink, metadata)
    else:
        units = discover_teryts_for_bbox(
            part.area, session=_session(), cache=metadata, timeout=PROBE_TIMEOUT
        )
        if not units:
            raise NoCoverageError(
                message("collections.no_county_in_area", product=request.product)
            )
        sink.emit(
            "info",
            UNIT_LIST,
            message(
                "collections.prg_counties_list",
                product=request.product,
                units_count=len(units),
                names_text=names_text(units),
            ),
        )
    return [
        package_job(
            out,
            part.descriptor,
            part.channel,
            part.variant,
            country=part.country,
            teryt=teryt,
            request={"teryt": teryt, **part.choice},
            parent=part.parent,
            classes=part.classes,
        )
        for teryt in units
    ]


def _jobs(
    request: CollectionRequest,
    sink: NoticeSink,
    metadata: MetadataCache | None,
    skip_local: bool = False,
) -> tuple[list[UnitJob], list[UnitFailure]]:
    """Return the unit jobs of a request and the countries without found units.

    Unit jobs of a request and the countries whose units could not be
    found; the units of an area come from PRG (powiats, voivodeships of an
    ATOM feed or of a product with voivodeship packages only), the sheet
    grid or index, the tile index or RUIAN. ``skip_local``: the default
    download mode - a map sheet with a local version is not asked for its
    index record (``_sheet_jobs``).

    A request of one country (an explicit ``--country``, one unit, one area
    narrowed by ``auto``) raises what its unit query raised. In PL and CZ
    (``auto``) the area of a country without units (``NoCoverageError``: a
    CZ cadastral area query of a PL-only area inside the rectangular
    envelope of CZ) or with a failed unit query (``DownloadError``) is that
    country's failure (``UnitFailure`` of the country): the other country
    still runs.

    Raises
    ------
    NoCoverageError, DownloadError
        The units of the only country, or of every country of the request,
        could not be found.
    """
    jobs: list[UnitJob] = []
    failures: list[UnitFailure] = []
    errors: list[DownloadError] = []
    for part in request.parts:
        try:
            jobs.extend(_part_jobs(request, part, sink, metadata, skip_local))
        except DownloadError as e:
            if len(request.parts) < 2:
                raise
            failures.append(
                UnitFailure(part.country, part.country, reason(e), failure_kind(e))
            )
            errors.append(e)
    if failures and not jobs:
        raise _no_units(errors)
    return jobs, failures


def _no_units(errors: Sequence[DownloadError]) -> DownloadError:
    """Build the error of a request of several countries none of which has units.

    The error of a request of several countries none of which has units:
    the only one, or one error with every text (no data in all of them is
    ``NoCoverageError``).
    """
    if len(errors) == 1:
        return errors[0]
    text = message("notices.joined", items=[reason(error) for error in errors])
    if all(isinstance(error, NoCoverageError) for error in errors):
        return NoCoverageError(text)
    return DownloadError(text)


def _capability(descriptor: SourceDescriptor, channel: AccessChannel) -> str:
    """Return the capability that names ``channel`` in the sidecar.

    The capability that names ``channel`` in the sidecar: one no other
    channel of the descriptor has, else its first one (several channels of
    one kind - one WFS service per network - share it and declare the same
    CRSs, which the sidecar reads from the first of them).
    """
    others = [c for c in descriptor.channels if c is not channel]
    own = sorted(channel.capabilities)
    unique = [cap for cap in own if all(cap not in o.capabilities for o in others)]
    return (unique or own)[0]


def _http(session: requests.Session | None) -> requests.Session:
    """Return the caller's session, else the current thread's session of this module."""
    return session if session is not None else _session()


def _probe(
    job: UnitJob, session: requests.Session | None
) -> Callable[[], dict[str, Any]] | None:
    """``HEAD`` of the file for a channel with the ``http`` signal."""
    if job.signal != "http" or job.url is None:
        return None
    url = job.url
    return lambda: head_signal(_http(session), url, timeout=PROBE_TIMEOUT)


def _atom_file(
    job: UnitJob,
    session: requests.Session | None,
    cache: MetadataCache | None,
    refresh: bool,
) -> Callable[[], AtomFile]:
    """Return the file of an ATOM job from its feeds, asked at most once.

    The file of an ATOM job from its feeds, asked at most once (the
    edition and the URL of one run come from the same answer); the file
    found by the volume check of an area (``job.atom_file``) as it is.
    """
    known = job.atom_file
    if known is not None:
        return lambda: known
    params = job.channel.params
    assert isinstance(params, AtomFilesParams)
    return functools.cache(
        lambda: resolve_atom_file(
            _http(session),
            params,
            key=job.atom_key,
            crs=job.atom_crs,
            cache=cache,
            refresh=refresh,
        )
    )


def _atom_edition(file: Callable[[], AtomFile]) -> Callable[[], Edition]:
    def edition() -> Edition:
        found = file()
        return Edition(id=found.edition, url=found.dataset_feed)

    return edition


def _record_edition(job: UnitJob) -> Callable[[], Edition] | None:
    """Return the label of the job's index record as the edition of signal ``index``.

    The label of the job's index record as the edition of signal ``index``
    (ADR-043; ``None``: no record or another signal).
    """
    record, params = job.record, job.channel.params
    if job.signal != "index" or record is None:
        return None
    assert isinstance(params, UnitPackageParams) and params.index is not None
    url = params.index.endpoint
    return lambda: Edition(id=record.label, url=url)


def _job_fetch(job: UnitJob) -> Fetch | None:
    """Return what a plan says of the URL whose bytes the file of ``job`` is.

    ``None`` for a file built rather than fetched (ADR-063 decision 3): the objects of
    an area written into a GeoPackage (``feature_bbox``, the layers of an archive), the
    member unpacked from a package (``UnitPackageParams.unpack``) or the ZIP of the
    members of the chosen classes. Any other package (a URL template or the record of
    an index) and a file of an ATOM feed are stored as published: their URL, with the
    size a volume check read; the URL of a feed file is the feed's, unknown here.
    """
    params = job.channel.params
    if job.layers:
        return None
    if isinstance(params, UnitPackageParams) and (
        job.classes
        or (
            job.variant is not None
            and job.variant.file_kind == "zip"
            and params.unpack is not None
        )
    ):
        return None
    if job.atom:
        found = job.atom_file
        return Fetch(None) if found is None else Fetch(found.url, found.length)
    return Fetch(job.url, job.size)


def _cached_fetch(job: UnitJob, cache: MetadataCache | None) -> Fetch:
    """Return the ``fetch`` of the file of an ATOM job in a plain plan, no request.

    A plain plan asks no feed: the URL and the length are those of the file the cache
    holds from the last read of its dataset feed (ADR-063 erratum 2); without it the
    URL is not known.
    """
    params = job.channel.params
    assert isinstance(params, AtomFilesParams)
    found = cached_atom_file(params, key=job.atom_key, crs=job.atom_crs, cache=cache)
    return Fetch(None) if found is None else Fetch(found.url, found.length)


def inspect_job(
    job: UnitJob,
    *,
    track: Track = _TRACK,
    session: requests.Session | None = None,
    cache: MetadataCache | None = None,
) -> PlanItem:
    """Plan position of a unit job WITHOUT downloading its data.

    ``track``: the plan track of the calling command (``landcover`` for the
    BDOT10k archive and ZABAGED); ``session``: HTTP session of a ``HEAD`` or
    of the ATOM feeds (``None``: one per thread of this module); ``cache``:
    the metadata cache of the ATOM feed index (revalidated: a check must see
    a new edition). A file of an index record is compared by the record's
    label (signal ``index``), never downloaded. The ``fetch`` of the position
    (`_job_fetch`) takes the URL and the length of a feed file from the answer the
    edition read, never from a request of its own. A plain plan reads no feed: the
    file of an ATOM feed has the URL and the length of the file the cache holds
    (`_cached_fetch`), else a ``fetch`` without URL and ``fetch_reason``
    ``feed_not_cached`` (ADR-063 erratum 2).
    """
    edition: Callable[[], Edition] | None
    found: list[AtomFile] = []
    if job.atom:
        lookup = _atom_file(job, session, cache, refresh=True)

        def atom() -> AtomFile:
            file = lookup()
            found.append(file)
            return file

        edition = _atom_edition(atom)
    else:
        edition = _record_edition(job)
    available: tuple[str | None, dict[str, Any] | None] = (None, None)
    if job.record is not None and edition is not None:
        available = (job.record.label, {"url": job.url, **job.record.raw})
    fetch = _job_fetch(job)
    plain_atom = job.atom and plain_of(job.slot.root) is not None
    if plain_atom and fetch is not None and fetch.url is None:
        fetch = _cached_fetch(job, cache)
    item = inspect_version(
        job.slot,
        track=track,
        unit=job.unit,
        signal=job.signal,
        source=job.descriptor.key,
        fetch=fetch,
        probe=_probe(job, session),
        edition=edition,
        available=available,
    )
    if found and item.fetch is not None:
        item = replace(item, fetch=Fetch(found[-1].url, found[-1].length))
    elif plain_atom and item.fetch is not None and item.fetch.url is None:
        item = replace(item, fetch_reason="feed_not_cached")
    return item


def _input_keys(jobs: Sequence[UnitJob]) -> set[_SLOT_KEY]:
    """Return the slots of the archives other jobs read (``UnitJob.archive``)."""
    return {job.archive.key for job in jobs if job.archive is not None}


def _inspect_jobs(
    jobs: Sequence[UnitJob], *, track: Track, cache: MetadataCache | None
) -> list[PlanItem]:
    """Return the plan positions of the jobs of a request, in their order.

    ``inspect_job`` of each job; the GeoPackage of an archive area is judged
    from the position of its archive (``_layers_item``), and in a plain write
    the archive is no position: it is not kept.
    """
    inputs = _input_keys(jobs)
    found: dict[_SLOT_KEY, PlanItem] = {}
    items: list[PlanItem] = []
    for job in jobs:
        if job.archive is not None:
            item = _layers_item(job, found.get(job.archive.key), track)
        elif job.key in inputs and plain_of(job.slot.root) is not None:
            continue
        else:
            item = inspect_job(job, track=track, cache=cache)
        found[job.key] = item
        items.append(item)
    return items


def _layers_version(slot: FileSlot, archive_sha256: str) -> LocalVersion | None:
    """Return the newest version of ``slot`` written from the archive of this sha256.

    The archive a version was written from is its ``extra.source_files`` (as the
    inputs of HSG).
    """

    def written_from(version: LocalVersion) -> tuple[str, ...]:
        extra = version.meta.get("extra") or {}
        files = extra.get("source_files") or []
        return tuple(str(f.get("sha256")) for f in files if isinstance(f, dict))

    return newest_version(
        version
        for version in list_versions(slot.versions_root, slot.name)
        if written_from(version) == (archive_sha256,)
    )


def _layers_item(job: UnitJob, archive: PlanItem | None, track: Track) -> PlanItem:
    """Return the plan position of the GeoPackage of an archive area (ADR-059).

    ``current`` when a version written from the local archive exists,
    ``missing`` otherwise or without a local archive, ``check_failed`` (with its
    error) when the archive could not be checked; the label is the edition of
    the archive. In a plain write: the position of its target. The GeoPackage is
    written from the layers of the archive (``fetch_reason`` ``built``).
    """
    assert job.archive is not None
    source = job.descriptor.key
    if plain_of(job.slot.root) is not None:
        return inspect_version(
            job.slot,
            track=track,
            unit=job.unit,
            signal=job.signal,
            source=source,
            fetch=None,
        )
    local = local_version(job.slot)
    written_by = local_version(job.archive.slot)
    written = (
        _layers_version(job.slot, written_by.sha256) if written_by is not None else None
    )
    status: ItemStatus
    error: str | None = None
    if archive is not None and archive.status == "check_failed":
        status, error = "check_failed", archive.error
    elif written is not None:
        status = "current"
    else:
        status = "missing"
    variant = job.archive.variant
    fetch, why = fetch_fields(source, None)
    return PlanItem(
        track=track,
        segment=job.slot.segment,
        hierarchy=job.slot.hierarchy,
        name=job.slot.name,
        unit=job.unit,
        local_label=local.label if local is not None else None,
        local_sha256=local.sha256 if local is not None else None,
        available_label=variant.edition if variant is not None else None,
        available_signal=None,
        status=status,
        error=error,
        source=source,
        fetch=fetch,
        fetch_reason=why,
    )


@dataclass
class _Source:
    """``extra.source`` of the file being downloaded (set by the fetch)."""

    value: dict[str, Any] = field(default_factory=dict[str, Any])


def _head_length(session: requests.Session, url: str) -> int | None:
    """Return the length of the file at ``url`` from a ``HEAD``.

    The ``Content-Length`` of a ``HEAD`` asking for the file without a content
    coding (a server that gzips its answers counts the coded bytes otherwise);
    ``None``: not given or the request failed (the transfer itself reports a
    failure).
    """
    try:
        length: int | None = head_signal(
            session, url, timeout=SIZE_TIMEOUT, identity=True
        )["content_length"]
        return length
    except DownloadError as e:
        logger.debug("HEAD %s: %s", url, e)
        return None


def _announce_size(job: UnitJob, sink: NoticeSink, session: requests.Session) -> None:
    """Return the size of a package from ``HEAD`` before its transfer.

    The size of a package from ``HEAD`` before its transfer: always for a
    national file (``WHOLE_COUNTRY_SIZE``, K7), above ``LARGE_FILE_BYTES``
    for a unit file (``DOWNLOAD_SIZE``, K9; the GUGiK opendata server ignores
    ``Range``: the file comes whole). A size asked by the volume check of an
    area (``job.sized``) is not asked again.
    """
    assert job.url is not None
    length = job.size if job.sized else _head_length(session, job.url)
    what = job.descriptor.product
    if job.whole_country:
        sink.emit(
            "warning",
            WHOLE_COUNTRY_SIZE,
            message(
                "collections.nationwide_file_size",
                what=what,
                country=job.country,
                url=job.url,
                size_text=size_text(length),
            ),
        )
    elif length is not None and length > LARGE_FILE_BYTES:
        sink.emit(
            "warning",
            DOWNLOAD_SIZE,
            message(
                "collections.large_file_size",
                what=what,
                country=job.country,
                unit=job.unit,
                url=job.url,
                size_text=size_text(length),
            ),
        )


def _fetch_package(
    job: UnitJob,
    staged: Path,
    source: _Source,
    sink: NoticeSink,
    session: requests.Session,
    timeout: int,
) -> dict[str, Any]:
    """Stage a package (or the members of its chosen classes) into ``staged``.

    A package (or the members of its chosen classes) into ``staged``; the
    chosen classes the unit has no file of are reported (``CLASSES_ABSENT``).
    """
    assert job.url is not None and job.variant is not None
    params = job.channel.params
    assert isinstance(params, UnitPackageParams)
    _announce_size(job, sink, session)
    package = fetch_package(
        session,
        job.url,
        staged,
        params=params,
        variant=job.variant,
        timeout=timeout,
        classes=job.classes,
    )
    value: dict[str, Any] = {"url": job.url}
    if job.variant.edition is not None:
        value["edition"] = job.variant.edition
    if package.member is not None:
        value["member"] = package.member
    if job.classes:
        value["classes"] = list(package.classes)
        absent = [code for code in job.classes if code not in package.classes]
        if absent:
            sink.emit(
                "info",
                CLASSES_ABSENT,
                message(
                    "collections.package_classes_absent",
                    product=job.descriptor.product,
                    country=job.country,
                    unit=job.unit,
                    absent=", ".join(absent),
                    classes=", ".join(package.classes),
                ),
            )
    if job.record is not None:
        assert params.index is not None
        value["index"] = params.index.endpoint
        if job.variant.index_layer is not None:
            value["layer"] = job.variant.index_layer
        value["record"] = dict(job.record.raw)
    source.value = value
    return package.http


def _fetch_atom(
    job: UnitJob,
    staged: Path,
    source: _Source,
    sink: NoticeSink,
    file: AtomFile,
    session: requests.Session,
    timeout: int,
) -> dict[str, Any]:
    """Stage a file of an ATOM feed, the ZIP 1:1.

    A file of an ATOM feed, the ZIP 1:1: the size from the feed before
    the transfer - always for the national file (``WHOLE_COUNTRY_SIZE``,
    K7), above ``LARGE_FILE_BYTES`` for a voivodeship file
    (``DOWNLOAD_SIZE``, K9).
    """
    what = job.descriptor.product
    if job.whole_country:
        sink.emit(
            "warning",
            WHOLE_COUNTRY_SIZE,
            message(
                "collections.nationwide_file_size",
                what=what,
                country=job.country,
                url=file.url,
                size_text=size_text(file.length),
            ),
        )
    elif file.length is not None and file.length > LARGE_FILE_BYTES:
        sink.emit(
            "warning",
            DOWNLOAD_SIZE,
            message(
                "collections.large_file_size",
                what=what,
                country=job.country,
                unit=job.unit,
                url=file.url,
                size_text=size_text(file.length),
            ),
        )
    http = fetch_atom_file(session, file, staged, timeout=timeout)
    params = job.channel.params
    assert isinstance(params, AtomFilesParams)
    value: dict[str, Any] = {
        "url": file.url,
        "service_feed": params.service_feed,
        "dataset_feed": file.dataset_feed,
    }
    if job.atom_key:
        value["dataset"] = job.atom_key
    value.update(edition=file.edition, updated=file.updated, length=file.length)
    source.value = value
    return http


def _fetch_features(
    job: UnitJob,
    staged: Path,
    source: _Source,
    session: requests.Session,
    timeout: int,
    parts: KeptParts,
) -> None:
    # lazy: GDAL vector (pyogrio) only for area results
    from kartograf.transform.gpkg import write_gpkg
    from kartograf.transport.feature_bbox import fetch_features

    params = job.channel.params
    assert isinstance(params, FeatureBBoxParams) and job.bbox is not None
    work = Path(tempfile.mkdtemp(prefix="kartograf-features-"))
    try:
        pages = fetch_features(
            session,
            job.channel.endpoint,
            params,
            job.layers,
            job.bbox,
            work,
            timeout=timeout,
            parts=parts,
        )
        result = work / "result.gpkg"
        summary = write_gpkg(result, pages, params=params)
        shutil.move(str(result), staged)
    except NoCoverageError as e:
        parent = job.parent or {}
        if "sheet" in parent:
            requested = f"--sheet {parent['sheet']}"
        elif "bbox" in parent:
            coords = ",".join(str(value) for value in parent["bbox"])
            requested = f"{coords} w {parent['crs']}"
        else:  # the unit is the requested bbox itself
            raise
        raise NoCoverageError(
            message(
                "collections.no_coverage_task_area",
                error=reason(e),
                requested=requested,
            )
        ) from e
    finally:
        shutil.rmtree(work, ignore_errors=True)
    value: dict[str, Any] = {
        "service": job.channel.endpoint,
        "protocol": params.protocol,
        "layers": [
            {
                "code": layer.code,
                "source": layer.source,
                "name": layer.name,
                "features": summary.features.get(layer.name, 0),
            }
            for layer in job.layers
        ],
    }
    if summary.dropped:
        value["dropped_fields"] = {
            name: list(values) for name, values in sorted(summary.dropped.items())
        }
    source.value = value


def run_job(
    job: UnitJob,
    update: UpdateMode | None,
    *,
    sink: NoticeSink,
    planned: set[_SLOT_KEY] | None = None,
    session: requests.Session | None = None,
    on_download: Callable[[], None] | None = None,
    cache: MetadataCache | None = None,
) -> VersionedFile | None:
    """Local version or download of one unit job (spec 4.2, ADR-042 D6).

    Out of the plan (``planned`` given, the job not in it): the local
    version or ``None``. Otherwise ``fetch_version``: a package labelled by
    its edition (``label_source="edition"``), by the label of its index
    record (signal ``index``, ADR-043) or the download date, a file of an
    ATOM feed by the edition of the feed (signal ``metadata``), an area
    result by the download date; the sidecar names the channel by its
    capability and carries ``extra.source``
    (``url``/``edition``/``member``/``index``/``layer``/``record``,
    ``url``/``service_feed``/``dataset_feed``/``dataset``/``edition``/
    ``updated``/``length`` or ``service``/``layers``/``dropped_fields``),
    ``extra.http`` of a file, ``extra.parent_request`` and the job's
    ``extra``; a tile record declaring its CRS (``uklad_xy``)
    names it as the CRS of the file. ``session``: HTTP session of the
    requests (``LandCoverManager``: its provider's; ``None``: one per thread
    of this module); ``on_download`` is called right before the transfer
    starts (never for a local version); ``cache``: the metadata cache of the
    ATOM feed index (revalidated with ``update="upgrade"``).

    Raises
    ------
    NoCoverageError
        No data of the unit at the source.
    DownloadError
        Download, response, edition, version or link failure.
    """
    if planned is not None and job.key not in planned:
        return local_only(job.slot)
    if job.unchecked:
        found = local_only(job.slot, unverified="unchecked")
        if found is None:
            raise DownloadError(
                message("collections.local_version_removed", unit=job.unit)
            )
        return found
    source = _Source()
    atom = _atom_file(job, session, cache, update == "upgrade") if job.atom else None

    def fetch(staged: Path) -> dict[str, Any] | None:
        if on_download is not None:
            on_download()
        if job.layers:
            params = job.channel.params
            assert isinstance(params, FeatureBBoxParams)
            if params.response_note is not None:
                sink.emit(
                    "info",
                    SLOW_SOURCE,
                    f"{job.descriptor.product}: {params.response_note}",
                )
            pages = params.timeout or SERVICE_TIMEOUT
            with kept_parts(update, sink) as parts:
                _fetch_features(job, staged, source, _http(session), pages, parts)
            return None
        if atom is not None:
            return _fetch_atom(
                job,
                staged,
                source,
                sink,
                atom(),
                _http(session),
                PACKAGE_TIMEOUT,
            )
        return _fetch_package(
            job, staged, source, sink, _http(session), PACKAGE_TIMEOUT
        )

    def write(
        data: Path, ref: VersionRef, digest: ContentDigest, http: dict[str, Any] | None
    ) -> None:
        extra: dict[str, Any] = {"source": source.value, **job.extra}
        if http:
            extra["http"] = http
        if job.parent:
            extra["parent_request"] = job.parent
        params = job.channel.params
        if isinstance(params, FeatureBBoxParams):
            crs = params.native_crs
        else:
            grid = job.variant.sheet_grid if job.variant is not None else None
            crs = (
                job.atom_crs
                or _record_crs(job)
                or (grid.crs if grid is not None else None)
                or job.channel.horizontal_crs
            )
        emit_sidecar(
            job.descriptor.key,
            data,
            request=job.request,
            horizontal_crs=crs,
            vertical_crs=job.variant.vertical_crs if job.variant is not None else None,
            capability=_capability(job.descriptor, job.channel),
            extra=extra,
            digest=(digest.sha256, digest.size_bytes),
            version=ref.to_extra(),
            exclusive=True,
            # a package, a member of it or a file of a feed; built: the objects of an
            # area and the ZIP of chosen classes
            published=not job.layers and not job.classes,
        )

    if atom is not None:
        return fetch_version(
            job.slot,
            update,
            signal=job.signal,
            fetch=fetch,
            write_sidecar=write,
            edition=_atom_edition(atom),
        )
    record_edition = _record_edition(job)
    if record_edition is not None:
        return fetch_version(
            job.slot,
            update,
            signal=job.signal,
            fetch=fetch,
            write_sidecar=write,
            edition=record_edition,
        )
    edition = job.variant.edition if job.variant is not None else None
    version = VersionRef(edition, "edition") if edition else VersionRef.downloaded()
    return fetch_version(
        job.slot,
        update,
        signal=job.signal,
        fetch=fetch,
        write_sidecar=write,
        version=version,
        probe=_probe(job, session),
    )


def run_layers_job(
    job: UnitJob,
    archive: VersionedFile,
    *,
    planned: set[_SLOT_KEY] | None = None,
) -> VersionedFile | None:
    """Return the GeoPackage of an archive area, reused or written (ADR-059).

    ``job``: an area job with ``archive``; ``archive``: the outcome of that
    archive job (its local version, a download, or a plain file of a private
    write). Out of the plan (``planned`` given, the job not in it): the local
    version or ``None``. In the store the version written from an archive of
    the same sha256 is reused (status ``reused``, nothing read; also with
    ``--force``, as HSG); otherwise ``write_archive_gpkg`` writes the layers
    of the area in a local temporary directory and the file becomes a version
    labelled by the archive's label, whose sidecar names the archive
    (``extra.source_files``) and the layers (``extra.source``). In a plain
    write the file goes to the output directory.

    Raises
    ------
    NoCoverageError
        No feature of the chosen layers intersects the area.
    DownloadError
        The archive is not a readable geodatabase of the declared layers and
        CRS, or the version, sidecar or link failed.
    """
    if planned is not None and job.key not in planned:
        return local_only(job.slot)
    assert job.archive is not None and job.bbox is not None
    params = job.channel.params
    assert isinstance(params, ArchiveLayersParams)
    stored = plain_of(job.slot.root) is None
    if stored:
        match = _layers_version(job.slot, archive.sha256)
        if match is not None:
            link_version(job.slot.std, match, refresh=True)
            logger.info("%s: version %s reused", job.slot.std, match.label)
            return local_file(job.slot.std, match, status="reused")
    # lazy: GDAL vector (pyogrio) only for area results
    from kartograf.transform.gpkg import write_archive_gpkg

    staged = new_staging(job.slot)
    work = Path(tempfile.mkdtemp(prefix="kartograf-layers-"))
    try:
        result = work / "result.gpkg"
        summary = write_archive_gpkg(
            result,
            archive.version_path,
            params=params,
            layers=job.layers,
            area=job.bbox,
        )
        shutil.move(str(result), staged)
    except BaseException:
        discard_staging(staged, job.slot)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    variant = job.archive.variant
    source = {
        "url": job.archive.url,
        "edition": variant.edition if variant is not None else None,
        "member": summary.member,
        "layers": [
            {
                "code": layer.code,
                "source": layer.source,
                "name": layer.name,
                "features": summary.features.get(layer.name, 0),
            }
            for layer in job.layers
        ],
    }

    def write(
        data: Path, ref: VersionRef, digest: ContentDigest, http: dict[str, Any] | None
    ) -> None:
        extra: dict[str, Any] = {"source": source}
        if stored:  # a plain file has no sidecar to name the archive of the store in
            extra["source_files"] = [
                {
                    "name": "archive",
                    "file": archive.version_path.relative_to(job.slot.root).as_posix(),
                    "sha256": archive.sha256,
                    "label": archive.label,
                }
            ]
        extra.update(job.extra)
        if job.parent:
            extra["parent_request"] = job.parent
        emit_sidecar(
            job.descriptor.key,
            data,
            request=job.request,
            horizontal_crs=params.native_crs,
            vertical_crs=None,
            capability=_capability(job.descriptor, job.channel),
            extra=extra,
            digest=(digest.sha256, digest.size_bytes),
            version=ref.to_extra(),
            exclusive=True,
        )

    return store_file(
        job.slot,
        staged,
        version=VersionRef(archive.label, "edition") if stored else None,
        write_sidecar=write,
        http=None,
        signal=job.signal,
    )


def _record_crs(job: UnitJob) -> str | None:
    """Return the CRS of the file declared by its index record.

    CRS of the file declared by its index record (``zone_field``: GUGiK
    ``PL-2000:S7`` -> ``EPSG:2178``); ``None``: not declared.
    """
    params = job.channel.params
    if job.record is None or not isinstance(params, UnitPackageParams):
        return None
    index = params.index
    if index is None or index.zone_field is None:
        return None
    return horizontal_crs_for_system(job.record.raw.get(index.zone_field))


# =============================================================================
# Commands
# =============================================================================


def _choices(values: dict[str, Any]) -> dict[str, Any]:
    return {name: values[name] for name in _CHOICE_NAMES}


_CHOICE_NAMES = (
    "product",
    "root",
    "country",
    "teryt",
    "ku",
    "sheet",
    "bbox",
    "geometry",
    "layer",
    "whole_country",
    "level",
    "lod",
    "year",
    "format",
    "scale",
    "sheet_system",
    "network",
    "horizontal_crs",
    "layers",
    "release",
)


def download_collection(
    *,
    product: str | None,
    root: str | Path | None = None,
    output_dir: str | Path | None = None,
    country: str | None = None,
    teryt: str | None = None,
    ku: str | None = None,
    sheet: str | None = None,
    bbox: BBox | None = None,
    geometry: str | Path | None = None,
    layer: str | None = None,
    whole_country: bool = False,
    level: str | Mapping[str, str] | None = None,
    lod: int | None = None,
    year: int | None = None,
    format: str | None = None,
    scale: str | None = None,
    sheet_system: str | None = None,
    network: str | Mapping[str, str] | None = None,
    horizontal_crs: str | None = None,
    layers: Sequence[str] | None = None,
    release: str | None = None,
    upgrade: bool = False,
    force: bool = False,
    plan: UpdatePlan | None = None,
    workers: int = 1,
    cache: MetadataCache | bool = True,
    on_progress: Callable[[DownloadProgress], None] | None = None,
    on_notice: Callable[[Notice], None] | None = None,
) -> CollectionReport:
    """Download a collection product into the version store of ``root``.

    Download a collection product (``download`` of the collection groups)
    into the version store of ``root``.

    Choices as in ``validate_collection_request`` (called first, no network):
    ``product`` (``admin`` PRG and RUIAN, ``map`` EGiB, ``buildings`` 3D
    models, ``network`` HY-NET, ``pgw`` the IIaPGW geodatabase, ``camels`` the
    catchments and gauges of CAMELS-PL, the products
    of plan E), one selection (``teryt``, ``ku``, ``sheet``, ``bbox``,
    ``geometry`` or ``whole_country``), ``country`` (``pl``/``cz``/``auto``),
    ``level`` (``admin`` of an area: PL ``wojewodztwo``, ``powiat``,
    ``gmina``, ``jednostka-ewidencyjna``, ``obreb``; CZ ``kraj``, ``okres``,
    ``obec``, ``katastralni-uzemi``; per country with ``auto``: ``{"pl":
    "gmina", "cz": "obec"}``), ``lod`` and ``year`` (``buildings``: LoD1
    2019, 2021, 2022, 2024; LoD2 2017; the year of the index records of a
    tile product, whose newest record is taken without it), ``format``,
    ``scale``, ``sheet_system``, ``network`` (values of the descriptor of the
    product: a channel or a published variant), ``horizontal_crs`` (a
    national file published in several CRSs), ``layers`` (an area of
    ``pgw``: the layer groups ``PGW_WP``, ``JCWPd``, ``SIG``; every spatial
    layer without it), ``release`` (``camels``; the newest the
    registry supports without it). An area of ``pgw`` is read from the national
    archive in the store (downloaded once when missing, reported in ``inputs``;
    ADR-059). The files of a CAMELS-PL release are read out of its ZIP by range
    requests, a store version only when their bytes change (ADR-062). A plain write
    merges the provider lines of its files into ``ATTRIBUTION.txt`` of the directory,
    listed last in ``files`` when the write changed it (DEV-20.5, ADR-064). Files:
    ``<grupa>/<kraj>_<zrodlo>[_<tokeny>]/{teryt/<T>|bbox/<coords>|country/<kod>[-<temat>]|ku/<kod>|<arkusz>|<strefa>/<kafel>}``
    with versions in ``versions/`` (ADR-042 D8, ADR-043). ``upgrade``, ``force``
    and ``plan`` as in every store command (``plan`` from ``check_collection`` with
    ``upgrade``); ``output_dir`` writes the unit files as plain files
    (``<unit><ext>`` in one directory, named as in the store: no sidecar, no version,
    no link; ``force`` replaces existing files, a conflict stops before the
    first byte; it excludes ``root``, ``upgrade`` and ``plan``);
    ``workers`` = units downloaded in parallel;
    ``cache`` = metadata cache of the PRG powiat query, of the CUZK sheet
    index and of the ATOM feed index (``True``: default file in the current
    directory, ``False``: none); ``on_progress`` receives the progress of
    the units of a request with several units as for a sheet list
    (``downloading`` right before a transfer with ``workers=1``, then
    ``completed``, ``skipped``, ``failed`` or ``no_coverage`` of each
    unit); ``on_notice`` receives each notice when
    emitted (``UNIT_LIST``, ``WHOLE_COUNTRY_SIZE`` before a national
    transfer, ``DOWNLOAD_SIZE`` before a unit file over 100 MiB, clipping
    notices of ``auto``).

    ``ok`` = no failure and no stale plan position, except ``auto`` in PL
    and CZ: one country without data (``no_coverage``) while the other one
    has no failure is a success (``AUTO_PARTIAL_SUCCESS``, as
    ``download_data``); the failures stay in ``failed``. A country whose units
    could not be found (no cadastral area, powiat, sheet or tile in the part of
    the area in that country) is such a failure; a failure of any kind does not
    stop the other country.

    Raises
    ------
    ValidationError
        Invalid or missing choice (before any request), a plan of another
        store or without ``upgrade``; a CUZK sheet code missing
        from its sheet index layer (after the index query); an area over the
        volume limits - more than ``VOLUME_FILES`` files or ``VOLUME_BYTES``
        to download (after the unit query and the ``HEAD`` of its files,
        before any transfer).
    NoCoverageError
        An area without any unit (powiat, sheet with an index record, tile,
        cadastral area) in the only country or in every country of the
        request.
    DownloadError
        The query of the units failed (PRG, sheet index, tile index, RUIAN)
        in the only country or in every country of the request (unit
        failures land in ``failed``).
    """
    sink = NoticeSink(on_notice)
    update = update_mode(upgrade, force)
    with writing(
        output_dir=output_dir, root=root, update=update, plan=plan, guard=False
    ) as store:
        request = _resolve({**_choices(locals()), "root": store}, sink)
        guard_store(store)  # the request is judged first, then nothing is asked
        files, inputs, failed, stale = run_request(
            request,
            update=update,
            plan=plan,
            workers=workers,
            cache=cache,
            sink=sink,
            on_progress=on_progress,
        )
        files = (*files, *attribution_files(request.root, files))
        stored, plain = report_target(request.root)
    ok = not stale and (not failed or _auto_partial_success(request, failed, sink))
    return CollectionReport(
        files=files,
        failed=failed,
        stale=stale,
        notices=sink.notices,
        ok=ok,
        root=stored,
        output_dir=plain,
        inputs=inputs,
    )


def landcover_request(
    descriptor_key: str,
    *,
    root: str | Path | None = None,
    teryt: str | None,
    sheet: str | None,
    bbox: BBox | None,
    geometry: str | Path | None,
    layer: str | None,
    whole_country: bool,
    year: int | None,
    layers: Sequence[str] | None,
    horizontal_crs: str | None,
    sink: NoticeSink,
) -> CollectionRequest:
    """Build the request of a land cover source on the collection engines.

    The request of a land cover source on the collection engines
    (``LandCoverManager``: ZABAGED, ADR-042 D10/D15; BDOO, Data50 and
    Data250, ADR-043): its one country, ``teryt`` (a voivodeship of BDOO), an
    area or ``whole_country``, the release ``year`` and the classes
    ``layers`` kept from each package; the same rules as
    ``validate_collection_request`` (no network).
    """
    descriptor = get_source(descriptor_key)
    args = {
        "product": descriptor.product,
        "root": root,
        "country": descriptor.country.lower(),
        "teryt": teryt,
        "ku": None,
        "sheet": sheet,
        "bbox": bbox,
        "geometry": geometry,
        "layer": layer,
        "whole_country": whole_country,
        "level": None,
        "lod": None,
        "year": year,
        "format": None,
        "scale": None,
        "sheet_system": None,
        "network": None,
        "horizontal_crs": horizontal_crs,
        "layers": layers,
        "release": None,
    }
    return _resolve(args, sink, {descriptor.country: descriptor})


def _is_area(request: CollectionRequest) -> bool:
    """Check whether the request is an area whose files come from the area.

    A request of an area (``bbox``, ``sheet``, ``geometry``) whose files come
    from the area; a unit choice (``teryt``, ``ku``) or ``whole_country``
    names its files itself.
    """
    return request.teryt is None and request.ku is None and not request.whole_country


def _transfers(
    jobs: Sequence[UnitJob], update: UpdateMode | None, planned: set[_SLOT_KEY] | None
) -> list[UnitJob]:
    """Return the jobs that would transfer their file.

    The jobs that would transfer their file: the positions of a plan to
    execute, every job with ``update="force"``, otherwise the jobs without a
    local version (a local version is used as it is; ``"upgrade"`` downloads
    it again only when the signal of its channel shows newer content).
    """
    if planned is not None:
        return [job for job in jobs if job.key in planned]
    if update == "force":
        return list(jobs)
    return [job for job in jobs if not has_local(job.slot)]


def _spread(jobs: Sequence[UnitJob], count: int) -> list[UnitJob]:
    """``count`` jobs evenly spread over ``jobs`` (the first and the last)."""
    if len(jobs) <= count:
        return list(jobs)
    step = (len(jobs) - 1) / (count - 1)
    return [jobs[round(i * step)] for i in range(count)]


def _sized(
    job: UnitJob,
    cache: MetadataCache | None,
    refresh: bool,
    sessions: Callable[[], requests.Session] | None = None,
) -> UnitJob:
    """Return the job with the bytes of its file asked before the transfer.

    The job with the bytes of its file asked before the transfer: the
    ``length`` of a file of an ATOM feed (the resolved file is kept for the
    transfer), the ``Content-Length`` of a ``HEAD`` of a package (by the
    session of ``sessions``, the one of the thread of this module without
    it); ``None``: not known (the objects of an area, no length, a failed
    request - the transfer itself reports a failure).
    """
    if job.atom:
        try:
            found = _atom_file(job, None, cache, refresh)()
        except DownloadError as e:
            logger.debug("%s %s: %s", job.descriptor.key, job.unit, e)
            return replace(job, sized=True)
        return replace(job, size=found.length, sized=True, atom_file=found)
    if job.url is None:
        return replace(job, sized=True)
    session = (sessions or _session)()
    return replace(job, size=_head_length(session, job.url), sized=True)


def _bytes_text(length: int) -> str:
    """Size in a message: ``approx. 5.7 GB`` from 1 GB up, else ``approx. 46 MB``."""
    if length >= 10**9:
        return message("notices.approx_gigabytes", gigabytes=round(length / 10**8) / 10)
    return message("notices.approx_megabytes", megabytes=length / 1e6)


# A unit choice of a product (hint of a request over the volume limits).
_UNIT_CHOICE = {
    "powiat": message("collections.unit_choice_powiat"),
    "woj": message("collections.unit_choice_voivodeship"),
    "ku": message("collections.unit_choice_ku"),
}


def unit_choices(descriptors: Iterable[SourceDescriptor]) -> tuple[str, ...]:
    """Return the flags that choose ONE unit of the packages of ``descriptors``.

    The flags that choose ONE unit of the packages of ``descriptors``
    (``--teryt <4 cyfry>``): what makes a request over the volume limits
    smaller.
    """
    return _distinct(
        _UNIT_CHOICE[channel.params.unit]
        for descriptor in descriptors
        for channel in descriptor.channels
        if isinstance(channel.params, UnitPackageParams)
        and channel.params.unit in _UNIT_CHOICE
    )


def _volume_error(
    product: str,
    units: Sequence[str],
    count: int,
    total: int | None,
    asked: int,
    known: int,
) -> ValidationError:
    """Build the refusal of an area over the volume limits.

    The refusal of an area over the volume limits: the number of files, the
    size (a sum, a lower bound or an estimate from ``asked`` files) and what
    makes the request smaller (``units``: the flags choosing one unit).
    """
    if total is None:
        size = message("notices.size_unknown")
    elif asked < count:
        size = message(
            "collections.size_estimated",
            bytes_text=_bytes_text(total),
            known=known,
            count=count,
        )
    elif known < count:
        size = message(
            "collections.size_at_least",
            bytes_text=_bytes_text(total),
            known=known,
            count=count,
        )
    else:
        size = message("collections.size_total_head", bytes_text=_bytes_text(total))
    unit = message("collections.choose_unit_hint", units=list(units)) if units else ""
    return ValidationError(
        message(
            "collections.volume_limit_exceeded",
            product=product,
            count=count,
            size=size,
            max_files=VOLUME_FILES,
            max_gb=VOLUME_BYTES // 10**9,
            unit=unit,
        ),
        options=("sheet", "bbox", "geometry"),
    )


def _measured(
    jobs: Sequence[UnitJob],
    *,
    workers: int,
    cache: MetadataCache | None = None,
    refresh: bool = False,
    sessions: Callable[[], requests.Session] | None = None,
) -> list[UnitJob]:
    """Return the jobs with the size of each file asked (`_sized`), in their order."""
    size = functools.partial(_sized, cache=cache, refresh=refresh, sessions=sessions)
    if workers > 1 and len(jobs) > 1:
        return run_parallel(carried(size), jobs, workers=workers)
    return [size(job) for job in jobs]


def require_voivodeship(teryt: str) -> None:
    """Refuse a TERYT code that starts with the code of no voivodeship.

    Raises
    ------
    ValidationError
        The first two digits name no voivodeship.
    """
    if teryt[:2] in WOJEWODZTWO_NAMES:
        return
    raise ValidationError(
        message(
            "collections.teryt_unknown_voivodeship",
            teryt=teryt,
            voivodeship_code=teryt[:2],
            of_powiat=(
                message("collections.county_code_prefix") if len(teryt) == 4 else ""
            ),
            known=", ".join(f"{c} ({n})" for c, n in WOJEWODZTWO_NAMES.items()),
        ),
        option="teryt",
    )


def announce_country(
    product: str,
    jobs: list[UnitJob],
    *,
    update: UpdateMode | None,
    planned: set[_SLOT_KEY] | None,
    sink: NoticeSink,
    growth: float,
    at_most: bool = False,
    target: Path | None = None,
    scratch: float = 0.0,
    workers: int = 1,
    sessions: Callable[[], requests.Session] | None = None,
) -> list[UnitJob]:
    """Announce a whole country made of unit packages (ADR-071).

    The packages the request would transfer (``_transfers``) have no limit of number
    or size: each is asked for its size (``HEAD``) and one ``WHOLE_COUNTRY_SIZE``
    warning gives their number, their bytes and the disk space of the files.
    ``growth``: the bytes of the files written per byte of the packages; ``at_most``:
    that is an upper bound (only chosen layers are kept). The jobs are returned with
    the sizes asked. ``target``: the directory a run writes into, whose free space is
    compared with the need before the first transfer; ``None``: a plan. A package
    without a known size counts as the mean of the others. ``scratch``: the bytes in
    the temporary directory per byte of a package while it is merged; the largest
    packages of ``workers`` threads must fit there at one time.

    Raises
    ------
    ValidationError
        Less free space at ``target`` than the files need, or in the temporary
        directory than the merges need (not with ``at_most``).
    """
    todo = _transfers(jobs, update, planned)
    if not todo:
        return jobs
    sized = _measured(todo, workers=SIZE_WORKERS, sessions=sessions)
    by_key = {job.key: job for job in sized}
    jobs = [by_key.get(job.key, job) for job in jobs]
    known = [job.size for job in sized if job.size is not None]
    count = len(todo)
    if not known:
        sink.emit(
            "warning",
            WHOLE_COUNTRY_SIZE,
            message(
                "collections.country_packages",
                product=product,
                count=count,
                size=message("notices.size_unknown"),
            ),
        )
        return jobs
    total = sum(known)
    need = round(total * count / len(known) * growth)
    size = (
        message("collections.size_total_head", bytes_text=_bytes_text(total))
        if len(known) == count
        else message(
            "collections.size_at_least",
            bytes_text=_bytes_text(total),
            known=len(known),
            count=count,
        )
    )
    sink.emit(
        "warning",
        WHOLE_COUNTRY_SIZE,
        message(
            "collections.country_packages_disk_at_most"
            if at_most
            else "collections.country_packages_disk",
            product=product,
            count=count,
            size=size,
            disk=_bytes_text(need),
        ),
    )
    if target is None or at_most:
        return jobs
    probe = target
    while not probe.exists():
        probe = probe.parent
    merging = round(sum(heapq.nlargest(workers, known)) * scratch)
    for text, place, size_bytes in (
        ("collections.country_disk_space_low", probe, need),
        ("collections.country_scratch_space_low", Path(tempfile.gettempdir()), merging),
    ):
        free = shutil.disk_usage(place).free
        if free < size_bytes:
            raise ValidationError(
                message(
                    text,
                    product=product,
                    disk=_bytes_text(size_bytes),
                    free=_bytes_text(free),
                    probe=place,
                )
            )
    return jobs


def within_volume(
    product: str,
    units: Sequence[str],
    jobs: list[UnitJob],
    *,
    update: UpdateMode | None,
    planned: set[_SLOT_KEY] | None,
    cache: MetadataCache | None,
    workers: int,
    sessions: Callable[[], requests.Session] | None = None,
) -> list[UnitJob]:
    """Return the jobs of an area within the volume limits (ADR-043 errata 3).

    The jobs of an area within the volume limits (ADR-043 errata 3; the
    collections and the BDOT10k powiat packages of ``LandCoverManager``).

    Counted are the files the request would transfer (``_transfers``). Up to
    ``VOLUME_FILES`` of them EVERY file is asked (the ``HEAD``/feed length, by
    the session of ``sessions``), so the ``VOLUME_BYTES`` check is exact; above
    it the count alone refuses the request and the size in the message is only
    indicative: the mean of ``VOLUME_SAMPLE`` evenly spread files times their
    number. A file whose size was asked keeps it for the size notice of its
    transfer (no second ``HEAD``). ``product`` and ``units``
    (``unit_choices``) only word the refusal.

    Raises
    ------
    ValidationError
        More than ``VOLUME_FILES`` files or more than ``VOLUME_BYTES``.
    """
    todo = _transfers(jobs, update, planned)
    count = len(todo)
    if not count:
        return jobs
    asked = todo if count <= VOLUME_FILES else _spread(todo, VOLUME_SAMPLE)
    sized = _measured(
        asked,
        workers=workers,
        cache=cache,
        refresh=update == "upgrade",
        sessions=sessions,
    )
    known = [job.size for job in sized if job.size is not None]
    total: int | None = None
    if known:
        total = sum(known)
        if count > VOLUME_FILES:  # the mean of the sample for every file
            total = total * count // len(known)
    if count > VOLUME_FILES or (total is not None and total > VOLUME_BYTES):
        raise _volume_error(product, units, count, total, len(asked), len(known))
    by_key = {job.key: job for job in sized}
    return [by_key.get(job.key, job) for job in jobs]


def _progress_status(outcome: VersionedFile | UnitFailure | None) -> str:
    """Return the progress status of a finished unit.

    Progress status of a finished unit, as for a sheet list: ``failed``
    (``no_coverage`` without a file at the source), ``skipped`` (no
    transfer: a local version or a unit outside the plan) or ``completed``.
    """
    if isinstance(outcome, UnitFailure):
        return "no_coverage" if outcome.kind == "no_coverage" else "failed"
    if outcome is None or outcome.status == "local":
        return "skipped"
    return "completed"


def _auto_partial_success(
    request: CollectionRequest,
    failed: Sequence[UnitFailure],
    sink: NoticeSink,
    *,
    check: bool = False,
) -> bool:
    """Check whether ``failed`` still leaves the request a success.

    Whether ``failed`` still leaves the request a success: the rule of
    ``download_data`` for ``country="auto"`` (ADR-023 points 4-5, SCOPE 3.2).

    A request in PL and CZ whose failures are all in one country while the
    other one has none gets ``AUTO_PARTIAL_SUCCESS``; it is a success (code 0)
    when that country merely has no data (``no_coverage``), else its result is
    partial (code 10). The failures stay in ``failed``. An explicit country, a
    request of one country (also ``auto`` narrowed to one) and the failure of
    every country are failures. ``check``: the notice of a plan.
    """
    countries = [part.country for part in request.parts]
    failing = [c for c in countries if any(f.country == c for f in failed)]
    working = [c for c in countries if c not in failing]
    if len(countries) < 2 or not failing or not working:
        return False
    kinds = {f.kind for f in failed}
    return emit_partial_success(sink, failing, working, kinds=kinds, check=check)


def run_request(
    request: CollectionRequest,
    *,
    update: UpdateMode | None,
    plan: UpdatePlan | None,
    workers: int,
    cache: MetadataCache | bool,
    sink: NoticeSink,
    track: Track = _TRACK,
    on_progress: Callable[[DownloadProgress], None] | None = None,
) -> tuple[
    tuple[UnitFile, ...],
    tuple[UnitFile, ...],
    tuple[UnitFailure, ...],
    tuple[PlanItem, ...],
]:
    """Return the files, inputs, unit failures and stale plan positions of a request.

    Files, inputs, unit failures and stale plan positions of a validated
    request (``download_collection``; ``LandCoverManager`` on the track
    ``landcover``).

    ``on_progress``: with more than one unit, one ``DownloadProgress`` per
    unit (its ``sheet`` = the unit) - ``downloading`` right before a
    transfer (``workers=1``), then ``completed``/``skipped``/``failed``/
    ``no_coverage`` in completion order. One unit has its status line and
    the size notices (``DOWNLOAD_SIZE``, ``WHOLE_COUNTRY_SIZE``) instead.

    A country of an area in PL and CZ (``auto``) whose units could not be
    found is a failure of that country (``UnitFailure``, its code as the
    unit) before the units of the other one run (``_jobs``).

    An area read from a national archive (ADR-059) runs the archive, then its
    GeoPackage (``run_layers_job``), one after the other whatever ``workers``;
    an area whose archive failed has no GeoPackage. The archive is an input:
    in ``inputs``, not in ``files`` - in a plain write it goes to a private
    directory of the staging directory and is removed with it (no input, no
    target).

    The files of a release of a published data set (``ReleaseFilesParams``,
    ADR-062) are read by ``run_release`` instead of unit jobs: one ZIP, its
    members checked against the registry before any of them is written.

    Raises
    ------
    ValidationError
        A plan of another store or without ``update="upgrade"``, bad workers;
        an area whose files to download exceed ``VOLUME_FILES`` or
        ``VOLUME_BYTES`` (``within_volume``; before any transfer).
    NoCoverageError
        An area of a package product without any unit (powiat, sheet, tile,
        cadastral area) in the only country or in every country of the request.
    DownloadError
        The query of the units failed (PRG, indexes, RUIAN) in the only
        country or in every country of the request (unit failures land in
        the result); a request of the files of a release that failed
        (``ReleaseLayoutError`` when its ZIP differs from the registry).
    """
    validate_update(update)
    if plan is not None:
        if update != "upgrade":
            raise ValidationError(
                message("hydrology.plan_requires_upgrade"), options=("plan", "upgrade")
            )
        require_store(plan, store_id(request.root))
    require_workers(workers, "--workers")
    release = _release_part(request)
    if release is not None:
        assert release.release is not None
        release_files, release_stale = run_release(
            request.root,
            release.descriptor,
            release.channel,
            release.release,
            segment=release.segment,
            ext=release.ext,
            request={"whole_country": True, **release.choice},
            update=update,
            plan=plan,
            sink=sink,
            track=track,
            session=_session(),
            on_progress=on_progress,
        )
        return release_files, (), (), release_stale
    write = plain_of(request.root)
    with (
        open_cache(
            cache, force=refreshes_cache(update), on_notice=sink.add
        ) as metadata,
        contextlib.ExitStack() as scratch,
    ):
        jobs, unlisted = _jobs(request, sink, metadata, update is None and plan is None)
        inputs = _input_keys(jobs)
        preflight(
            request.root, [job.slot.name for job in jobs if job.key not in inputs]
        )
        planned: set[_SLOT_KEY] | None = None
        stale: tuple[PlanItem, ...] = ()
        if plan is not None:
            current = _inspect_jobs(jobs, track=track, cache=metadata)
            todo, stale_items = select_planned(plan, current, track)
            planned = {(i.segment, i.hierarchy, i.name) for i in todo}
            stale = tuple(stale_items)
        if _is_area(request):
            jobs = within_volume(
                request.product,
                unit_choices(part.descriptor for part in request.parts),
                jobs,
                update=update,
                planned=planned,
                cache=metadata,
                workers=workers,
            )
        if write is not None and inputs:  # an input of a plain write is not kept
            handle = scratch.enter_context(write.scratch()).handle
            jobs = [
                replace(
                    job,
                    slot=unit_slot(
                        handle, job.slot.segment, job.slot.ext, country=job.unit
                    ),
                )
                if job.key in inputs
                else job
                for job in jobs
            ]
        done: dict[_SLOT_KEY, VersionedFile | UnitFailure | None] = {}

        def one(job: UnitJob) -> VersionedFile | UnitFailure | None:
            try:
                if job.archive is None:
                    return run_job(
                        job,
                        update,
                        sink=sink,
                        planned=planned,
                        cache=metadata,
                    )
                archive = done.get(job.archive.key)
                if not isinstance(archive, VersionedFile):
                    return None  # the archive failed or is out of the plan
                return run_layers_job(job, archive, planned=planned)
            except DownloadError as e:
                logger.debug("%s %s: %s", request.product, job.unit, e)
                return UnitFailure(job.unit, job.country, reason(e), failure_kind(e))

        total = len(jobs)
        # one unit: no bar (its size notice announces a large transfer)
        report = on_progress if total > 1 else None

        def progress(current: int, job: UnitJob, status: str) -> None:
            if report is not None:
                report(DownloadProgress(current, total, job.unit, status))

        outcomes: list[VersionedFile | UnitFailure | None]
        if workers > 1 and len(jobs) > 1 and not inputs:
            outcomes = run_parallel(
                one,
                jobs,
                workers=workers,
                on_done=lambda ended, job, outcome: progress(
                    ended, job, _progress_status(outcome)
                ),
            )
        else:
            transfers = (
                {job.key for job in _transfers(jobs, update, planned)}
                if report is not None
                else set()
            )
            outcomes = []
            for position, job in enumerate(jobs, 1):
                if job.key in transfers:
                    progress(position, job, "downloading")
                outcomes.append(one(job))
                done[job.key] = outcomes[-1]
                progress(position, job, _progress_status(outcomes[-1]))
    files: list[UnitFile] = []
    kept: list[UnitFile] = []
    failed: list[UnitFailure] = list(unlisted)
    for job, outcome in zip(jobs, outcomes, strict=True):
        if isinstance(outcome, UnitFailure):
            failed.append(outcome)
        elif outcome is not None and not (job.key in inputs and write is not None):
            (kept if job.key in inputs else files).append(
                UnitFile(job.unit, job.country, outcome)
            )
            unit = unit_of(outcome.path, request.root)
            emit_file_notices(sink, unit, outcome, update)
    return tuple(files), tuple(kept), tuple(failed), stale


def _release_part(request: CollectionRequest) -> CollectionPart | None:
    """Return the part of a request of the files of a release (ADR-062), or None."""
    for part in request.parts:
        if isinstance(part.channel.params, ReleaseFilesParams):
            return part
    return None


def plan_request(
    request: CollectionRequest,
    *,
    cache: MetadataCache | bool,
    sink: NoticeSink,
    track: Track = _TRACK,
) -> UpdatePlan:
    """Build the update plan of a validated request (no data downloaded).

    Update plan of a validated request (no data downloaded). The source is
    always asked: the metadata cache (PRG units, indexes, feeds) is
    refreshed, never read (``--check``). A country of an area in PL
    and CZ (``auto``) whose units could not be found is a ``CHECK_FAILED``
    warning, and the plan of the other one an ``AUTO_PARTIAL_SUCCESS`` one.
    An area read from a national archive has the position of the archive and
    of its GeoPackage (``_inspect_jobs``; in a plain write the GeoPackage only).
    The files of a release of a published data set are judged by ``plan_release``
    without a transfer (the registry pins their bytes).
    """
    release = _release_part(request)
    if release is not None:
        assert release.release is not None
        return plan_release(
            request.root,
            release.descriptor,
            release.channel,
            release.release,
            segment=release.segment,
            ext=release.ext,
            country=release.country,
            sink=sink,
            track=track,
            session=_session(),
        )
    with open_cache(cache, force=True, on_notice=sink.add) as metadata:
        jobs, unlisted = _jobs(request, sink, metadata)
        items = _inspect_jobs(jobs, track=track, cache=metadata)
    for failure in unlisted:
        sink.emit("warning", CHECK_FAILED, f"{failure.unit}: {failure.error}")
    _auto_partial_success(request, unlisted, sink, check=True)
    return replace(new_plan(request.root, with_sizes(items)), failed=tuple(unlisted))


def check_collection(
    *,
    product: str | None,
    root: str | Path | None = None,
    output_dir: str | Path | None = None,
    country: str | None = None,
    teryt: str | None = None,
    ku: str | None = None,
    sheet: str | None = None,
    bbox: BBox | None = None,
    geometry: str | Path | None = None,
    layer: str | None = None,
    whole_country: bool = False,
    level: str | Mapping[str, str] | None = None,
    lod: int | None = None,
    year: int | None = None,
    format: str | None = None,
    scale: str | None = None,
    sheet_system: str | None = None,
    network: str | Mapping[str, str] | None = None,
    horizontal_crs: str | None = None,
    layers: Sequence[str] | None = None,
    release: str | None = None,
    force: bool = False,
    cache: MetadataCache | bool = True,
    on_notice: Callable[[Notice], None] | None = None,
) -> UpdatePlan:
    """Build the update plan of ``download_collection`` with the same choice.

    Update plan of ``download_collection`` with the same choice; no data
    is downloaded (``kartograf-plan/1``, track ``collection``).

    Packages and area results of GUGiK have no cheap freshness signal: a
    local version is ``unverifiable``, a missing one ``missing``; files
    with ``ETag`` (``http``) are compared by ``HEAD``, files of an ATOM feed
    by the edition of the feed, files of an index record (signal ``index``)
    by the record's label. The units of an area are asked as for a download
    (PRG powiats, sheet grid or index, tile index, RUIAN). The GeoPackage of
    an area read from a national archive (PGW) is ``current`` when a version
    written from the local archive exists, else ``missing``, after the
    position of the archive. The files of a CAMELS-PL release are ``current``
    when a version holds the bytes the registry pins for the release, ``newer``
    when the store holds other bytes only, else ``missing``; the record of its
    concept DOI is asked for a newer release (``NEWER_RELEASE``). With
    ``output_dir`` the positions are the targets of a plain write (``action``,
    ``path``, ``reason``; ``force`` makes an existing file ``replace``) and
    nothing is asked of the source but that record.
    """
    sink = NoticeSink(on_notice)
    with writing(output_dir=output_dir, root=root, force=force, guard=False) as store:
        request = _resolve({**_choices(locals()), "root": store}, sink)
        plan = refusal_plan(store)
        if plan is None:
            plan = plan_request(request, cache=cache, sink=sink)
    return replace(plan, notices=sink.notices)
