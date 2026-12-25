"""
EMODnet's bathymetry and coastline of the European seas (``sea download``, ADR-067).

``download_sea`` gives one file per request, from a release the registry pins
(``kartograf.sources.sea``):

- ``bathymetry`` of an area (``bbox`` or ``geometry``): the cells of the DTM grid the
  area overlaps (1/16 arc minute, the area's envelope in EPSG:4326 snapped out to the
  cell edges), cut from the release's grid on EMODnet's ERDDAP (griddap) in one
  request: a NetCDF-3 file with every layer of the DTM, elevations relative to LAT,
  checked to hold those cells. An area outside the grid (36 W to 43 E, 15 N to 90 N)
  or of more than ``CUTOUT_CELLS`` cells is refused before any request.
- ``bathymetry`` of a ``tile``: the ZIP of a published tile of the European grid as
  published, in LAT (NetCDF, GeoTIFF, ESRI ASCII) or in MSL (ESRI ASCII, which
  EMODnet converted from LAT with Deltares' GTSM tide model).
- ``coastline`` of a ``region``: the shapefile ZIP of one vertical level (LAT, MSL,
  HAT), a stored member of the release's ZIP read out of it by HTTP range requests and
  checked against the length, size and CRC the registry pins; a ZIP that differs is a
  ``ReleaseLayoutError`` and nothing is written. A server that does not answer a range
  request with the range is a ``DownloadError`` (``RANGE_UNSUPPORTED``): the whole ZIP
  is never fetched for one member.

``version`` is the release, the newest the registry reads without it (as CAMELS-PL,
ADR-062); a release the registry refuses (the coastline 2024) is an error that says
why. A file of the store is labelled by the day its release was published: a version
of the slot read from the requested release is used without a request (``local``),
otherwise the file is read and becomes a version (``update="force"`` always reads it;
``"upgrade"`` is the default, the registry being the signal). The sidecar records the
vertical reference (``vertical_crs`` and ``extra.vertical_reference``), the release
with its DOI (``extra.release``), what was read (``extra.source``), the area of a
cutout's request (``extra.parent_request``) and the lines of the release (the citation
EMODnet asks for and its acknowledgement of data products) in ``license.attribution``
and ``extra.attribution``. A plain write (``output_dir``) writes the file under its
store name and merges the lines into ``ATTRIBUTION.txt``. ``check_sea`` judges the
same file without a transfer: the ``HEAD`` of a tile gives its size, nothing else is
asked.
"""

import math
import os
import zipfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import requests

from kartograf.attribution import split_terms
from kartograf.core.bbox import BBox, bbox_coords, transform_bbox
from kartograf.download.area import resolve_geometry_layer
from kartograf.download.arguments import require_str
from kartograf.download.collections import CollectionReport
from kartograf.download.data import UnitFile, attribution_files
from kartograf.download.fetch import (
    FileSlot,
    UpdateMode,
    VersionedFile,
    WriteSidecar,
    discard_staging,
    emit_file_notices,
    link_version,
    local_file,
    local_only,
    new_staging,
    store_file,
    update_mode,
)
from kartograf.download.options import (
    check_layer,
    refuse_whole_country,
    validate_request_bbox,
)
from kartograf.download.plan import (
    Fetch,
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
from kartograf.download.storage import bbox_cutout_path, token_segment, unit_slot
from kartograf.download.versions import (
    ContentDigest,
    LocalVersion,
    VersionRef,
    list_versions,
    newest_version,
    require_whole,
)
from kartograf.exceptions import DownloadError, ReleaseLayoutError, ValidationError
from kartograf.marker import lenient_store
from kartograf.messages import message
from kartograf.notices import (
    CUTOUT_SIZE,
    DOWNLOAD_SIZE,
    LARGE_FILE_BYTES,
    Notice,
    NoticeSink,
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
from kartograf.renames import old_keywords
from kartograf.sources.descriptor import AccessChannel, SourceDescriptor
from kartograf.sources.registry import sources_for
from kartograf.sources.sea import (
    COASTLINE_RELEASES,
    DTM_RELEASES,
    CoastlineMember,
    CoastlineRelease,
    DtmCells,
    DtmFile,
    DtmRelease,
    dtm_cells,
    dtm_tiles_of,
    read_releases,
    within_extent,
)
from kartograf.sources.sidecar import emit_sidecar
from kartograf.transport.http import SessionPerThread, download_to, head_signal
from kartograf.transport.zip_range import READ_METHODS, fetch_member, read_directory

SEA_GROUP = "sea"
# The answer of ERDDAP (it builds a cutout before its first byte), the transfer of a
# tile or of a member, the ranges of the directory of a ZIP and the HEAD of a tile
# (read timeouts, seconds).
CUTOUT_TIMEOUT = 300
TRANSFER_TIMEOUT = 120
RANGE_TIMEOUT = 60
SIZE_TIMEOUT = 30
# The largest cutout of an area: 10 million cells, about 250 MB of NetCDF with the
# seven layers of the DTM (25 bytes a cell; the NetCDF of a whole tile is 240-260
# MB). A larger area is downloaded as its tiles.
CUTOUT_CELLS = 10_000_000
_CELL_BYTES = 25
_ENCRYPTED_FLAG = 0x0001
_TRACK: Track = "collection"
# The selections each capability of a sea channel takes.
_CAPABILITY_SELECTIONS = {
    "bbox_raster": ("bbox", "geometry"),
    "sheet_files": ("tile",),
    "region_files": ("region",),
}
_SELECTIONS = ("bbox", "geometry", "tile", "region")
# The vertical reference of the release's ERDDAP grid: "Elevation relative to Lowest
# Astronomical Tide datum" (the ``long_name`` of ``elevation`` in its DAS).
_CUTOUT_VERTICAL = "LAT"
# The name of the data set of each product in messages.
_DATASETS = {
    "bathymetry": "sea.dataset_bathymetry",
    "coastline": "sea.dataset_coastline",
}
# The signatures of a NetCDF-3 file (classic and 64-bit offset) and of a ZIP.
_NETCDF3 = (b"CDF\x01", b"CDF\x02")
_ZIP = b"PK\x03\x04"
_NC_DIMENSION = 10
# The sidecar note of each vertical reference of a file (``extra.vertical_reference``).
_REFERENCE_NOTES = {
    ("bathymetry", "LAT"): "sea.reference_bathymetry_lat",
    ("bathymetry", "MSL"): "sea.reference_bathymetry_msl",
    ("coastline", "LAT"): "sea.reference_coastline_lat",
    ("coastline", "MSL"): "sea.reference_coastline_msl",
    ("coastline", "HAT"): "sea.reference_coastline_hat",
}

_sessions = SessionPerThread()

Kind = Literal["cutout", "tile", "member"]
Release = DtmRelease | CoastlineRelease


# =============================================================================
# The products and their options
# =============================================================================


def _sea_descriptors() -> dict[str, SourceDescriptor]:
    """Return the sources of ``sea download`` by product, in registry order."""
    return {
        d.product: d
        for d in sources_for()
        if d.storage_subdir.startswith(f"{SEA_GROUP}/")
    }


def sea_products() -> tuple[str, ...]:
    """Return the products of ``sea download`` in registry order."""
    return tuple(_sea_descriptors())


def _releases(product: str) -> tuple[Release, ...]:
    """Return every release the registry knows of ``product``, oldest first."""
    found: tuple[Release, ...] = (
        DTM_RELEASES if product == "bathymetry" else COASTLINE_RELEASES
    )
    return found


def _read(product: str) -> tuple[Release, ...]:
    return read_releases(_releases(product))


def _distinct(values: Iterable[str]) -> tuple[str, ...]:
    """Return the values each once, in their first order."""
    return tuple(dict.fromkeys(values))


def _product_values(product: str, key: str) -> tuple[str, ...]:
    """Return the values of the option ``key`` of ``product`` (none: no such option)."""
    releases = _read(product)
    if key == "release":
        return tuple(release.version for release in releases)
    if product == "bathymetry":
        dtm = [r for r in releases if isinstance(r, DtmRelease)]
        if key == "vertical_crs":
            return _distinct(f.vertical_crs for r in dtm for f in r.files)
        if key == "format":
            return _distinct(f.format for r in dtm for f in r.files)
        if key == "tile":
            return _distinct(tile for r in dtm for tile in r.tiles)
        return ()
    coast = [r for r in releases if isinstance(r, CoastlineRelease)]
    if key == "vertical_crs":
        return _distinct(m.vertical_crs for r in coast for m in r.members)
    if key == "region":
        return _distinct(region for r in coast for region in r.regions)
    return ()


def sea_choice_values(key: str) -> tuple[str, ...]:
    """Return the values of the option ``key`` over the products, each once.

    ``vertical_crs``, ``format``, ``tile``, ``region`` and ``version`` of the releases
    the registry reads (the catalog's allowed values; the library checks each
    against the product and the selection).
    """
    return _distinct(
        value for product in sea_products() for value in _product_values(product, key)
    )


def sea_product_choices(products: Sequence[str] | None = None) -> str:
    """Return the products of ``sea download`` named in messages and ``--help``."""
    descriptors = _sea_descriptors()
    names = tuple(descriptors) if products is None else tuple(products)
    return message(
        "options.choices",
        items=[
            message(
                "options.choice_item",
                name=product,
                summary=descriptors[product].name,
            )
            for product in names
            if product in descriptors
        ],
    )


def sea_product_name(product: str) -> str:
    """Return the name of the source of a sea product (``--help`` of the group)."""
    return _sea_descriptors()[product].name


def _selections(descriptor: SourceDescriptor) -> tuple[str, ...]:
    """Return the selections a sea product takes, in the order of the flags."""
    given = {
        name
        for channel in descriptor.channels
        for capability in channel.capabilities
        for name in _CAPABILITY_SELECTIONS.get(capability, ())
    }
    return tuple(name for name in _SELECTIONS if name in given)


def _channel(descriptor: SourceDescriptor, selection: str) -> AccessChannel:
    """Return the channel of the descriptor that serves ``selection``."""
    for channel in descriptor.channels:
        for capability in channel.capabilities:
            if selection in _CAPABILITY_SELECTIONS.get(capability, ()):
                return channel
    raise AssertionError(f"{descriptor.key}: no channel of {selection}")


def _flags(names: tuple[str, ...]) -> str:
    return ", ".join("--" + name.replace("_", "-") for name in names)


# =============================================================================
# The validated request: one file (no network)
# =============================================================================


@dataclass(frozen=True)
class SeaFile:
    """The one file of a request of ``sea download``, checked without network.

    ``kind`` is ``cutout`` (the cells ``cells`` of the release's ERDDAP grid,
    ``parent`` the area of the request), ``tile`` (``file`` of the tile ``tile``) or
    ``member`` (``member`` of the release's ZIP, the coastline of ``region``).
    ``request`` is the sidecar ``request``: the selection and the content choices that
    select the file again (``kartograf.stored_command``).
    """

    kind: Kind
    product: str
    descriptor: SourceDescriptor
    channel: AccessChannel
    release: Release
    vertical_crs: str
    slot: FileSlot
    unit: str
    url: str
    request: dict[str, Any]
    capability: str
    cells: DtmCells | None = None
    parent: dict[str, Any] | None = None
    file: DtmFile | None = None
    member: CoastlineMember | None = None

    @property
    def key(self) -> tuple[str, str, str]:
        """Return the slot identity (segment, hierarchy, name)."""
        return (self.slot.segment, self.slot.hierarchy, self.slot.name)

    @property
    def label(self) -> str:
        """Return the version label of the file: the day its release was published."""
        return self.release.published

    @property
    def signal(self) -> dict[str, str]:
        """Return the signal of the file: the release the registry pins."""
        return {"version": self.release.version, "doi": self.release.doi}


def _product(product: object) -> SourceDescriptor:
    """Return the source of ``product``; a missing or unknown one is refused."""
    descriptors = _sea_descriptors()
    products = tuple(descriptors)
    if product is None:
        raise ValidationError(
            message("sea.product_required", choices=sea_product_choices(products)),
            option="product",
            allowed=products,
            reason="missing_option",
        )
    require_str(product, "--product")
    assert isinstance(product, str)
    if product not in descriptors:
        raise ValidationError(
            message(
                "sea.unknown_product",
                product=product,
                choices=sea_product_choices(products),
            ),
            option="product",
            allowed=products,
        )
    return descriptors[product]


def _selection(args: dict[str, Any], descriptor: SourceDescriptor) -> str:
    """Return the one selection of a request, checked against the product."""
    offered = _selections(descriptor)
    given = tuple(name for name in _SELECTIONS if args.get(name) is not None)
    if len(given) != 1:
        raise ValidationError(
            message(
                "sea.one_selection",
                flags=_flags(offered),
                product=descriptor.product,
            ),
            options=given if given else offered,
        )
    (selection,) = given
    if selection not in offered:
        raise ValidationError(
            message(
                "sea.selection_not_for_product",
                flag=_flags((selection,)),
                product=descriptor.product,
                flags=_flags(offered),
            ),
            option=selection,
            allowed=offered,
        )
    return selection


def _choice(value: object, name: str) -> str | None:
    """Return a text option as given (``None``: not given); other types are refused."""
    if value is None:
        return None
    require_str(value, "--" + name.replace("_", "-"))
    assert isinstance(value, str)
    return value


def _release(product: str, version: object) -> Release:
    """Return the release of ``version``, the newest the registry reads without it.

    Raises
    ------
    ValidationError
        ``option="release"``: a version the registry does not know, or one it
        refuses (the text says why), with the versions it reads in ``allowed``.
    """
    text = _choice(version, "release")
    read = _read(product)
    versions = tuple(release.version for release in read)
    if text is None:
        return read[-1]
    dataset = message(_DATASETS[product])
    found = next((r for r in _releases(product) if r.version == text), None)
    if found is None:
        raise ValidationError(
            message(
                "sea.unknown_version",
                version=text,
                dataset=dataset,
                product=product,
                versions=", ".join(versions),
            ),
            option="release",
            allowed=versions,
        )
    if found.refusal is not None:
        raise ValidationError(
            message(
                "sea.refused_version",
                version=text,
                dataset=dataset,
                doi=found.doi,
                refusal=found.refusal,
                versions=", ".join(versions),
            ),
            option="release",
            allowed=versions,
        )
    return found


def _vertical(product: str, value: object, offered: tuple[str, ...]) -> str:
    """Return the vertical reference asked for (any letter case), one of ``offered``."""
    text = _choice(value, "vertical_crs")
    if text is None:
        raise ValidationError(
            message(
                "sea.vertical_crs_required",
                product=product,
                values=", ".join(offered),
            ),
            option="vertical_crs",
            allowed=offered,
            reason="missing_option",
        )
    upper = text.upper()
    if upper not in offered:
        raise ValidationError(
            message(
                "sea.unknown_vertical_crs",
                value=text,
                product=product,
                values=", ".join(offered),
            ),
            option="vertical_crs",
            allowed=offered,
        )
    return upper


def _cutout_area(
    args: dict[str, Any], sink: NoticeSink
) -> tuple[tuple[float, float, float, float], dict[str, Any]]:
    """Return the area of a cutout in EPSG:4326 and its ``extra.parent_request``.

    A ``bbox`` in any supported CRS (its envelope in EPSG:4326), the envelope of the
    features of a ``geometry`` (its ``layer``) in EPSG:4326; the parent request is the
    area as asked.
    """
    geometry = args.get("geometry")
    if geometry is not None:
        if not isinstance(geometry, str | os.PathLike):
            raise ValidationError(
                message("sea.geometry_type", kind=type(geometry).__name__),
                option="geometry",
            )
        from kartograf.core.geometry import get_overall_bbox  # GDAL only for a file

        path = Path(geometry)
        name = resolve_geometry_layer(path, args.get("layer"), sink)
        asked = get_overall_bbox(path, layer=name, target_crs="EPSG:4326")
        area = asked
    else:
        bbox = args["bbox"]
        if not isinstance(bbox, BBox):
            raise ValidationError(
                message("sea.bbox_type", kind=type(bbox).__name__), option="bbox"
            )
        asked = validate_request_bbox(bbox)
        area = asked if asked.crs == "EPSG:4326" else transform_bbox(asked, "EPSG:4326")
    parent = {"bbox": bbox_coords(asked), "bbox_crs": asked.crs, "countries": ["EU"]}
    return (area.min_x, area.min_y, area.max_x, area.max_y), parent


def _cutout(
    args: dict[str, Any],
    descriptor: SourceDescriptor,
    release: DtmRelease,
    root: Path,
    sink: NoticeSink,
) -> SeaFile:
    """Return the cutout of an area (``bbox`` or ``geometry``) of the DTM grid."""
    channel = _channel(descriptor, "bbox")
    vertical = _vertical(
        "bathymetry",
        args.get("vertical_crs"),
        _product_values("bathymetry", "vertical_crs"),
    )
    if vertical != _CUTOUT_VERTICAL:
        raise ValidationError(
            message("sea.cutout_lat_only", value=vertical),
            option="vertical_crs",
            allowed=(_CUTOUT_VERTICAL,),
        )
    fmt = _choice(args.get("format"), "format")
    if fmt is not None and fmt.upper() != "NETCDF":
        raise ValidationError(
            message("sea.cutout_format", value=fmt),
            option="format",
            allowed=("NETCDF",),
        )
    area, parent = _cutout_area(args, sink)
    if not within_extent(area):
        west, south, east, north = area
        raise ValidationError(
            message(
                "sea.outside_extent",
                west=f"{west:.4f}",
                south=f"{south:.4f}",
                east=f"{east:.4f}",
                north=f"{north:.4f}",
            ),
            option="geometry" if args.get("geometry") is not None else "bbox",
        )
    cells = dtm_cells(area)
    if cells.count > CUTOUT_CELLS:
        raise ValidationError(
            message(
                "sea.cutout_too_large",
                cells=cells.count,
                size_text=size_text(cells.count * _CELL_BYTES),
                limit=CUTOUT_CELLS,
                tiles=", ".join(dtm_tiles_of(release, area)),
            ),
            option="geometry" if args.get("geometry") is not None else "bbox",
        )
    extent = BBox(*cells.extent, "EPSG:4326")
    segment = token_segment(descriptor.storage_subdir, ("lat", "netcdf"))
    west, south, east, north = cells.centres
    lat = f"[({south:.9f}):1:({north:.9f})]"
    lon = f"[({west:.9f}):1:({east:.9f})]"
    query = ",".join(f"{layer}{lat}{lon}" for layer in release.layers)
    return SeaFile(
        kind="cutout",
        product="bathymetry",
        descriptor=descriptor,
        channel=channel,
        release=release,
        vertical_crs=vertical,
        slot=unit_slot(root, segment, ".nc", bbox=extent),
        unit=bbox_cutout_path(".", "", extent, "").name,
        url=f"{channel.endpoint}/{release.erddap}.nc?{quote(query, safe=',')}",
        request={
            "bbox": bbox_coords(extent),
            "bbox_crs": extent.crs,
            "vertical_crs": vertical,
            "format": "NETCDF",
            "version": release.version,
        },
        capability="bbox_raster",
        cells=cells,
        parent=parent,
    )


def _tile(
    args: dict[str, Any],
    descriptor: SourceDescriptor,
    release: DtmRelease,
    root: Path,
) -> SeaFile:
    """Return the published ZIP of a tile in a vertical reference and a format."""
    channel = _channel(descriptor, "tile")
    raw = _choice(args.get("tile"), "tile")
    assert raw is not None  # the selection
    code = next((t for t in release.tiles if t.lower() == raw.lower()), None)
    if code is None:
        raise ValidationError(
            message(
                "sea.unknown_tile",
                value=raw,
                version=release.version,
                tiles=", ".join(release.tiles),
            ),
            option="tile",
            allowed=release.tiles,
        )
    vertical = _vertical(
        "bathymetry",
        args.get("vertical_crs"),
        _distinct(f.vertical_crs for f in release.files),
    )
    formats = release.formats(vertical)
    fmt = _choice(args.get("format"), "format")
    if fmt is None and len(formats) > 1:
        raise ValidationError(
            message(
                "sea.tile_format_required",
                vertical_crs=vertical,
                formats=", ".join(formats),
            ),
            option="format",
            allowed=formats,
            reason="missing_option",
        )
    chosen = formats[0] if fmt is None else fmt.upper()
    file = release.file(vertical, chosen)
    if file is None:
        raise ValidationError(
            message(
                "sea.unknown_format",
                value=fmt,
                vertical_crs=vertical,
                formats=", ".join(formats),
            ),
            option="format",
            allowed=formats,
        )
    segment = token_segment(
        descriptor.storage_subdir, (vertical.lower(), file.format.lower())
    )
    return SeaFile(
        kind="tile",
        product="bathymetry",
        descriptor=descriptor,
        channel=channel,
        release=release,
        vertical_crs=vertical,
        slot=unit_slot(root, segment, ".zip", tile=code),
        unit=code,
        url=release.tile_address(code, file),
        request={
            "tile": code,
            "vertical_crs": vertical,
            "format": file.format,
            "version": release.version,
        },
        capability="sheet_files",
        file=file,
    )


def _coastline(
    args: dict[str, Any],
    descriptor: SourceDescriptor,
    release: CoastlineRelease,
    root: Path,
) -> SeaFile:
    """Return the archive of one vertical level of the coastline of a region."""
    channel = _channel(descriptor, "region")
    raw = _choice(args.get("region"), "region")
    assert raw is not None  # the selection
    region = raw.lower()
    if region not in release.regions:
        raise ValidationError(
            message(
                "sea.unknown_region",
                value=raw,
                version=release.version,
                regions=", ".join(release.regions),
            ),
            option="region",
            allowed=release.regions,
        )
    vertical = _vertical(
        "coastline",
        args.get("vertical_crs"),
        tuple(member.vertical_crs for member in release.members),
    )
    member = release.member(vertical)
    assert member is not None  # one of the members' levels
    segment = token_segment(descriptor.storage_subdir, (vertical.lower(),))
    return SeaFile(
        kind="member",
        product="coastline",
        descriptor=descriptor,
        channel=channel,
        release=release,
        vertical_crs=vertical,
        slot=unit_slot(root, segment, ".zip", region=region),
        unit=region,
        url=release.url,
        request={
            "region": region,
            "vertical_crs": vertical,
            "version": release.version,
        },
        capability="region_files",
        member=member,
    )


def _resolve(args: dict[str, Any], sink: NoticeSink) -> SeaFile:
    """Validate a request of ``sea download`` and return its file (no network)."""
    descriptor = _product(args.get("product"))
    product = descriptor.product
    refuse_whole_country(args["whole_country"], product, _selections(descriptor))
    selection = _selection(args, descriptor)
    check_layer(args.get("layer"), args.get("geometry"))
    fmt = args.get("format")
    if fmt is not None and "format" not in _offered_options(product):
        raise ValidationError(
            message("sea.format_not_for_product", product=product),
            option="format",
        )
    release = _release(product, args.get("release"))
    root = Path(args["root"]) if args.get("root") is not None else Path()
    if isinstance(release, CoastlineRelease):
        return _coastline(args, descriptor, release, root)
    if selection == "tile":
        return _tile(args, descriptor, release, root)
    return _cutout(args, descriptor, release, root, sink)


def _offered_options(product: str) -> tuple[str, ...]:
    """Return the content options of a product (``format`` is the DTM's only)."""
    return tuple(
        key for key in ("vertical_crs", "format") if _product_values(product, key)
    )


@old_keywords("release")
def validate_sea_request(
    *,
    product: str | None,
    root: str | Path | None = None,
    bbox: BBox | None = None,
    geometry: str | Path | None = None,
    layer: str | None = None,
    tile: str | None = None,
    region: str | None = None,
    whole_country: bool = False,
    vertical_crs: str | None = None,
    format: str | None = None,
    release: str | None = None,
) -> SeaFile:
    """Check a request of ``sea download`` without network (ADR-067).

    The rules of ``download_sea`` and ``check_sea`` (they call it first): ``product``
    of the group (``bathymetry``, ``coastline``); exactly one selection the product
    takes - ``bbox`` (any supported CRS) or ``geometry`` (the envelope of its features,
    ``layer`` of a GeoPackage) for a cutout of the DTM, ``tile`` for a published tile
    of the DTM, ``region`` for the coastline (``whole_country`` is refused: a sea is no
    country); ``vertical_crs`` required (any letter
    case): ``LAT`` for a cutout, ``LAT`` or ``MSL`` for a tile, ``LAT``, ``MSL`` or
    ``HAT`` for the coastline; ``format`` for a tile in LAT (``NETCDF``, ``TIFF``,
    ``ASC``; omitted where one format is published: a cutout is ``NETCDF``, a tile in
    MSL ``ASC``) and for no coastline; ``release`` one the registry reads, the
    newest without it. An area must lie within the grid of the DTM and hold at most
    ``CUTOUT_CELLS`` cells. Reads the geometry file (its envelope) - never the network.

    Returns
    -------
    SeaFile
        The file of the request.

    Raises
    ------
    ValidationError
        Any invalid or missing choice; ``option`` names the argument.
    UnsupportedError
        ``whole_country``.
    """
    return _resolve(dict(locals()), NoticeSink(None))


# =============================================================================
# Reading the file
# =============================================================================


def _session() -> requests.Session:
    """Return the HTTP session of the current thread."""
    return _sessions.get()


def _netcdf_answer(response: requests.Response) -> None:
    """``download_to`` validator: ERDDAP answers a cutout with NetCDF, not a text."""
    content_type = response.headers.get("Content-Type", "")
    if "netcdf" not in content_type.lower():
        raise DownloadError(
            message(
                "sea.erddap_not_netcdf",
                url=response.url,
                content_type=content_type or "-",
                text=response.text[:300],
            )
        )


def _netcdf_dimensions(path: Path) -> dict[str, int] | None:
    """Return the dimensions of a NetCDF-3 file from its header; None: not NetCDF-3.

    The classic and the 64-bit offset format: the magic, the number of records and
    the list of dimensions (``NC_DIMENSION``, then each name padded to four bytes
    and its length), all big-endian.
    """
    with path.open("rb") as stream:
        head = stream.read(1 << 16)
    if head[:4] not in _NETCDF3:
        return None

    def number(offset: int) -> int:
        return int.from_bytes(head[offset : offset + 4], "big")

    dimensions: dict[str, int] = {}
    if number(8) != _NC_DIMENSION:
        return dimensions
    count, offset = number(12), 16
    for _ in range(count):
        length = number(offset)
        name = head[offset + 4 : offset + 4 + length].decode("utf-8", "replace")
        offset += 4 + 4 * math.ceil(length / 4)
        dimensions[name] = number(offset)
        offset += 4
    return dimensions


def _check_cutout(path: Path, job: SeaFile) -> None:
    """Check that the answer of ERDDAP is a NetCDF-3 file of the requested cells."""
    assert job.cells is not None
    dimensions = _netcdf_dimensions(path)
    if dimensions is None:
        raise DownloadError(message("sea.not_netcdf", url=job.url))
    columns, rows = dimensions.get("longitude"), dimensions.get("latitude")
    if (columns, rows) != (job.cells.columns, job.cells.rows):
        raise DownloadError(
            message(
                "sea.cutout_grid",
                url=job.url,
                columns=columns if columns is not None else "?",
                rows=rows if rows is not None else "?",
                expected_columns=job.cells.columns,
                expected_rows=job.cells.rows,
            )
        )


def _check_tile(path: Path, job: SeaFile) -> None:
    """Check that a tile is a ZIP holding its file (the extension of its format)."""
    assert job.file is not None
    with path.open("rb") as stream:
        magic = stream.read(4)
    extension = "." + ("asc" if job.file.suffix == "msl" else job.file.suffix)
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile as e:
        raise DownloadError(message("sea.not_zip", url=job.url)) from e
    if magic != _ZIP or not any(name.lower().endswith(extension) for name in names):
        raise DownloadError(
            message(
                "sea.tile_member",
                url=job.url,
                extension=extension,
                members=", ".join(names) or "-",
            )
        )


def _tile_size(session: requests.Session, url: str) -> int | None:
    """Return the ``Content-Length`` of a ``HEAD`` of a tile without a coding.

    Raises
    ------
    DownloadError
        The request failed.
    """
    length: int | None = head_signal(session, url, timeout=SIZE_TIMEOUT, identity=True)[
        "content_length"
    ]
    return length


def _layout_error(text: str, job: SeaFile, member: str | None) -> ReleaseLayoutError:
    return ReleaseLayoutError(
        text,
        version=job.release.version,
        record=job.release.record,
        url=job.url,
        member=member,
        hint=message("sea.layout_hint", doi=job.release.doi),
    )


def _read_member(
    job: SeaFile, staged: Path, sink: NoticeSink, session: requests.Session
) -> dict[str, Any]:
    """Read the member of a coastline level out of the release's ZIP by ranges.

    The central directory first: the length of the ZIP and the size, CRC and method
    of the member must be those the registry pins (``ReleaseLayoutError`` otherwise),
    then the member, whose bytes ``fetch_member`` checks against the directory.
    """
    release, member = job.release, job.member
    assert isinstance(release, CoastlineRelease) and member is not None
    entries, length = read_directory(session, release.url, timeout=RANGE_TIMEOUT)
    if length != release.size:
        raise _layout_error(
            message(
                "sea.zip_length",
                version=release.version,
                url=release.url,
                length=length,
                expected=release.size,
            ),
            job,
            None,
        )
    found = [entry for entry in entries if entry.name == member.path]
    if len(found) != 1:
        raise _layout_error(
            message(
                "sea.member_missing",
                version=release.version,
                member=member.path,
                count=len(found),
            ),
            job,
            member.path,
        )
    (entry,) = found
    crc32 = f"{entry.crc32:08x}"
    if (entry.size, crc32) != (member.size, member.crc32):
        raise _layout_error(
            message(
                "sea.member_differs",
                version=release.version,
                member=member.path,
                size=entry.size,
                crc32=crc32,
                expected_size=member.size,
                expected_crc32=member.crc32,
            ),
            job,
            member.path,
        )
    if entry.method not in READ_METHODS or entry.flags & _ENCRYPTED_FLAG:
        raise _layout_error(
            message(
                "sea.member_method",
                version=release.version,
                member=member.path,
                method=entry.method,
            ),
            job,
            member.path,
        )
    sink.emit(
        "warning",
        DOWNLOAD_SIZE,
        message(
            "sea.member_size",
            version=release.version,
            vertical_crs=job.vertical_crs,
            member=member.path,
            size_text=size_text(member.size),
            transfer=size_text(entry.compressed_size),
            zip_size=size_text(release.size),
            url=release.url,
        ),
    )
    fetch_member(session, release.url, entry, staged, timeout=TRANSFER_TIMEOUT)
    return {"url": release.url, "member": member.path, "crc32": crc32, "read": "range"}


def _transfer(
    job: SeaFile, staged: Path, sink: NoticeSink, session: requests.Session
) -> dict[str, Any]:
    """Write the file of ``job`` to ``staged``; return its ``extra.source``."""
    if job.kind == "member":
        return _read_member(job, staged, sink, session)
    if job.kind == "tile":
        assert job.file is not None
        length = _tile_size(session, job.url)
        if length is None or length > LARGE_FILE_BYTES:
            sink.emit(
                "warning",
                DOWNLOAD_SIZE,
                message(
                    "sea.tile_size",
                    version=job.release.version,
                    tile=job.unit,
                    format=job.file.format,
                    vertical_crs=job.vertical_crs,
                    size_text=size_text(length),
                    url=job.url,
                ),
            )
        download_to(
            session,
            job.url,
            staged,
            timeout=TRANSFER_TIMEOUT,
            headers={"Accept-Encoding": "identity"},
        )
        _check_tile(staged, job)
        return {"url": job.url}
    release = job.release
    assert isinstance(release, DtmRelease) and job.cells is not None
    sink.emit("info", CUTOUT_SIZE, _cutout_notice(job))
    download_to(
        session,
        job.url,
        staged,
        timeout=CUTOUT_TIMEOUT,
        validate=_netcdf_answer,
    )
    _check_cutout(staged, job)
    return {
        "url": job.url,
        "erddap": release.erddap,
        "layers": list(release.layers),
        "columns": job.cells.columns,
        "rows": job.cells.rows,
    }


def _cutout_notice(job: SeaFile) -> str:
    """Return the notice of the size of a cutout, before its request."""
    release, cells = job.release, job.cells
    assert isinstance(release, DtmRelease) and cells is not None
    return message(
        "sea.cutout_size",
        version=release.version,
        columns=cells.columns,
        rows=cells.rows,
        size_text=size_text(cells.count * _CELL_BYTES),
        erddap=release.erddap,
    )


def _release_document(release: Release) -> dict[str, str]:
    """Return the release as the sidecar names it."""
    return {
        "version": release.version,
        "record": release.record,
        "doi": release.doi,
        "published": release.published,
    }


def _sidecar(job: SeaFile, source: dict[str, Any]) -> WriteSidecar:
    """Return the sidecar writer of the file of ``job`` (module docstring)."""
    lines = job.release.lines
    attribution, terms = split_terms(lines)
    extra: dict[str, Any] = {
        "source": source,
        "release": _release_document(job.release),
        "vertical_reference": {
            "name": job.vertical_crs,
            "note": message(_REFERENCE_NOTES[(job.product, job.vertical_crs)]),
        },
        "attribution": list(attribution),
        "terms_notice": list(terms),
    }
    if job.parent is not None:
        extra["parent_request"] = job.parent

    def write(
        data: Path, ref: VersionRef, digest: ContentDigest, http: dict[str, Any] | None
    ) -> None:
        emit_sidecar(
            job.descriptor.key,
            data,
            request=job.request,
            vertical_crs=job.vertical_crs,
            horizontal_crs=job.channel.horizontal_crs,
            capability=job.capability,
            extra=extra,
            digest=(digest.sha256, digest.size_bytes),
            version=ref.to_extra(),
            exclusive=True,
            attribution="\n".join(lines),
        )

    return write


def _stored(job: SeaFile) -> LocalVersion | None:
    """Return the newest version of the slot read from the release of ``job``."""

    def release_of(version: LocalVersion) -> object:
        extra = version.meta.get("extra")
        found = extra.get("release") if isinstance(extra, dict) else None
        return found.get("version") if isinstance(found, dict) else None

    return newest_version(
        version
        for version in list_versions(job.slot.versions_root, job.slot.name)
        if release_of(version) == job.release.version
    )


def _fetch(job: SeaFile, sink: NoticeSink, session: requests.Session) -> VersionedFile:
    """Read the file of ``job`` into staging and store it (or write it plain)."""
    staged = new_staging(job.slot)
    try:
        source = _transfer(job, staged, sink, session)
    except BaseException:
        discard_staging(staged, job.slot)
        raise
    return store_file(
        job.slot,
        staged,
        version=VersionRef(job.label, "edition"),
        write_sidecar=_sidecar(job, source),
        http=None,
        signal=job.channel.update_signal,
    )


def run_sea(
    job: SeaFile,
    *,
    update: UpdateMode | None,
    plan: UpdatePlan | None,
    sink: NoticeSink,
    session: requests.Session,
    track: Track = _TRACK,
) -> tuple[tuple[UnitFile, ...], tuple[PlanItem, ...]]:
    """Return the file of ``job`` and the stale positions of ``plan``.

    ``job.slot.root`` is the store or the handle root of a plain write. Out of a
    ``plan``: the local version of the file or nothing. The rules are the module's.

    Raises
    ------
    ValidationError
        A plan without ``update="upgrade"`` or of another store.
    ReleaseLayoutError
        The ZIP of a coastline release differs from the registry; nothing written.
    DownloadError
        A request failed, or the answer is not the file asked for; nothing written.
    ConflictError
        The target of a plain write exists (without ``force``).
    """
    root = job.slot.root
    write = plain_of(root)
    if plan is not None:
        if update != "upgrade":
            raise ValidationError(
                message("hydrology.plan_requires_upgrade"), options=("plan", "upgrade")
            )
        require_store(plan, store_id(root))
    if write is not None:
        preflight(root, [job.slot.name])
    stale: tuple[PlanItem, ...] = ()
    planned = True
    if plan is not None:
        todo, stale_items = select_planned(plan, [_item(job, track)], track)
        planned = any(
            (item.segment, item.hierarchy, item.name) == job.key for item in todo
        )
        stale = tuple(stale_items)
    outcome: VersionedFile | None
    if not planned:
        outcome = local_only(job.slot)
    elif (
        write is None
        and update != "force"
        and (stored := _stored(job))
        and (stored.whole or update is None)
    ):
        require_whole(stored)
        link_version(job.slot.std, stored, refresh=False)
        outcome = local_file(job.slot.std, stored)
    else:
        outcome = _fetch(job, sink, session)
    if outcome is None:
        return (), stale
    emit_file_notices(sink, unit_of(outcome.path, root), outcome, update)
    return (UnitFile(job.unit, job.descriptor.country, outcome),), stale


# =============================================================================
# The plan
# =============================================================================


def _item(
    job: SeaFile,
    track: Track,
    *,
    size: int | None = None,
    error: str | None = None,
) -> PlanItem:
    """Return the plan position of the file of ``job``, without a request.

    In the store: ``current`` when a version was read from the release of ``job``,
    ``newer`` when the slot holds versions of other releases only, ``missing`` without
    a version, ``check_failed`` with ``error``; the available label is the day the
    release was published and the signal names the release and its DOI. In a plain
    write: the position of its target. A tile is the bytes of its URL (``fetch``, its
    size from a ``HEAD``); a cutout and a member read out of a ZIP are built.
    """
    fetch, why = fetch_fields(
        job.descriptor.key, Fetch(job.url, size) if job.kind == "tile" else None
    )
    plain = plain_of(job.slot.root)
    if plain is not None:  # the position of a plain target: judged by `new_plan`
        return PlanItem(
            track=track,
            segment="",
            hierarchy="",
            name=job.slot.name,
            unit=job.unit,
            local_label=None,
            local_sha256=None,
            available_label=None,
            available_signal=job.signal,
            status="missing",
            action="write",
            path=plain.target(job.slot.name),
            source=job.descriptor.key,
            fetch=fetch,
            fetch_reason=why,
        )
    lenient_store(job.slot.root)
    stored = _stored(job)
    local = stored or newest_version(
        list_versions(job.slot.versions_root, job.slot.name)
    )
    if local is not None:
        require_whole(local)
    return PlanItem(
        track=track,
        segment=job.slot.segment,
        hierarchy=job.slot.hierarchy,
        name=job.slot.name,
        unit=job.unit,
        local_label=local.label if local is not None else None,
        local_sha256=local.sha256 if local is not None else None,
        available_label=job.label,
        available_signal=job.signal,
        status=(
            "check_failed"
            if error is not None
            else "current"
            if stored
            else "newer"
            if local
            else "missing"
        ),
        error=error,
        source=job.descriptor.key,
        fetch=fetch,
        fetch_reason=why,
    )


def plan_sea(
    job: SeaFile,
    *,
    sink: NoticeSink,
    session: requests.Session,
    track: Track = _TRACK,
) -> UpdatePlan:
    """Return the update plan of the file of ``job`` (``--check``, no transfer).

    The position of ``_item``; a tile of the store gets its size from a ``HEAD`` (a
    failed one is ``check_failed``), a cutout its size in a notice; in a plain write
    `new_plan` adds the position of ``ATTRIBUTION.txt``.
    """
    root = job.slot.root
    size: int | None = None
    error: str | None = None
    if job.kind == "cutout":
        sink.emit("info", CUTOUT_SIZE, _cutout_notice(job))
    elif job.kind == "tile" and plain_of(root) is None:
        try:
            size = _tile_size(session, job.url)
        except DownloadError as e:
            error = str(e)
    return new_plan(root, [_item(job, track, size=size, error=error)])


# =============================================================================
# Commands
# =============================================================================


@old_keywords("release", "upgrade", "force")
def download_sea(
    *,
    product: str | None,
    root: str | Path | None = None,
    output_dir: str | Path | None = None,
    bbox: BBox | None = None,
    geometry: str | Path | None = None,
    layer: str | None = None,
    tile: str | None = None,
    region: str | None = None,
    whole_country: bool = False,
    vertical_crs: str | None = None,
    format: str | None = None,
    release: str | None = None,
    upgrade: bool = False,
    force: bool = False,
    plan: UpdatePlan | None = None,
    on_notice: Callable[[Notice], None] | None = None,
) -> CollectionReport:
    """Download EMODnet's bathymetry or coastline into the store of ``root``.

    This is ``sea download`` (ADR-067); the choices are those of
    ``validate_sea_request`` (called first, no network): ``product`` ``bathymetry``
    (EMODnet's DTM of the European seas) with an area (``bbox``, ``geometry`` with
    ``layer``) - a NetCDF cutout of the release's ERDDAP grid in LAT - or a ``tile`` -
    the published ZIP in LAT (``format`` ``NETCDF``, ``TIFF``, ``ASC``) or MSL
    (``ASC``); ``product`` ``coastline`` with ``region`` ``europe`` - the shapefile ZIP
    of one level (``vertical_crs`` ``LAT``, ``MSL``, ``HAT``) read out of the release's
    ZIP by range requests. ``release``: the newest the registry reads
    without it. Files: ``sea/eu_bathymetry_<vertical>_<format>/{bbox/<coords>.nc|
    tile/<tile>.zip}`` and ``sea/eu_coastline_<vertical>/region/<region>.zip`` with
    versions in ``versions/`` labelled by the day the release was published. The
    sidecar names the vertical reference, the release and its DOI and the lines of the
    release. ``upgrade``, ``force`` and ``plan`` as in every store command (``plan``
    from ``check_sea``, with ``upgrade``); ``output_dir`` writes a plain file under its
    store name (no sidecar, no version; the lines go into ``ATTRIBUTION.txt``);
    ``on_notice`` receives each notice when emitted (the size of a cutout, of a tile
    or of a member before its transfer).

    Returns
    -------
    CollectionReport
        ``files`` (the file, then ``ATTRIBUTION.txt`` of a plain write it changed),
        ``stale``, ``notices``, ``ok``; ``failed`` stays empty: a failed request is
        the error of the command.

    Raises
    ------
    ValidationError
        Invalid or missing choice (before any request), a plan of another store or
        without ``upgrade``.
    ReleaseLayoutError
        The ZIP of a coastline release is not the one the registry pins.
    DownloadError
        A request failed or answered something else than the file asked for.

    Examples
    --------
    >>> report = download_sea(  # doctest: +SKIP
    ...     product="bathymetry",
    ...     bbox=BBox(12.55, 55.45, 12.85, 55.65, "EPSG:4326"),
    ...     vertical_crs="LAT",
    ...     root="/srv/data/kartograf",
    ... )
    >>> report.files[0].file.label  # doctest: +SKIP
    '2024-12-31'
    """
    sink = NoticeSink(on_notice)
    update = update_mode(upgrade, force)
    with writing(
        output_dir=output_dir, root=root, update=update, plan=plan, guard=False
    ) as store:
        job = _resolve({**_choices(locals()), "root": store}, sink)
        guard_store(store)  # the request is judged first, then nothing is asked
        files, stale = run_sea(
            job, update=update, plan=plan, sink=sink, session=_session()
        )
        files = (*files, *attribution_files(store, files))
        stored, plain = report_target(store)
    return CollectionReport(
        files=files,
        failed=(),
        stale=stale,
        notices=sink.notices,
        ok=not stale,
        root=stored,
        output_dir=plain,
    )


@old_keywords("release")
def check_sea(
    *,
    product: str | None,
    root: str | Path | None = None,
    output_dir: str | Path | None = None,
    bbox: BBox | None = None,
    geometry: str | Path | None = None,
    layer: str | None = None,
    tile: str | None = None,
    region: str | None = None,
    whole_country: bool = False,
    vertical_crs: str | None = None,
    format: str | None = None,
    release: str | None = None,
    force: bool = False,
    on_notice: Callable[[Notice], None] | None = None,
) -> UpdatePlan:
    """Build the update plan of ``download_sea`` with the same choice.

    No data is downloaded (``kartograf-plan/1``, track ``collection``). The file is
    ``current`` when the store holds a version read from the requested release,
    ``newer`` when it holds versions of other releases only, else ``missing``; the
    registry is the signal. A tile of the store is asked for its size (``HEAD``; a
    failure is ``check_failed``); nothing else is asked. With ``output_dir`` the
    position is the target of a plain write (``action``, ``path``, ``reason``;
    ``force`` makes an existing file ``replace``).
    """
    sink = NoticeSink(on_notice)
    with writing(output_dir=output_dir, root=root, force=force, guard=False) as store:
        job = _resolve({**_choices(locals()), "root": store}, sink)
        plan = refusal_plan(store)
        if plan is None:
            plan = plan_sea(job, sink=sink, session=_session())
    return replace(plan, notices=sink.notices)


_CHOICE_NAMES = (
    "product",
    "root",
    "bbox",
    "geometry",
    "layer",
    "tile",
    "region",
    "whole_country",
    "vertical_crs",
    "format",
    "release",
)


def _choices(values: dict[str, Any]) -> dict[str, Any]:
    return {name: values[name] for name in _CHOICE_NAMES}
