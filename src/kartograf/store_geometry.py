"""Read-only extents of store files and pinned CRS operations (ADR-045).

``file_footprint`` takes the first trustworthy source of an extent - the
request bbox (of a file that IS that area), a computable sheet code, the
file header, a unit index (PRG, RUIAN, SM5) - and never invents one (a
national file has none). Envelopes are reprojected with densified edges
through ``pinned_transform``: an operation chosen once by Kartograf's
policy (no ballpark, no network grids), never pyproj's default; a source
whose envelope has no such operation is skipped, the next one decides.

A file of one TERYT unit or one KU also carries the boundary of its unit
(ADR-065): from the caller's cache, from the store's whole-country PRG or
RUIAN package (read once per process) or, with ``network``, from the unit
index; simplified with a 10 m tolerance and drawn only when it fits the file.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import sqlite3
import stat
import struct
import threading
from collections.abc import Callable, MutableMapping
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

import numpy as np
import shapely
from pyproj import CRS
from pyproj.exceptions import CRSError
from shapely.errors import ShapelyError
from shapely.geometry import shape

from kartograf.core.bbox import BBox, transform_bbox, validate_bbox
from kartograf.core.parser_registry import CZ_SM5_PATTERN, detect_system
from kartograf.core.parser_tm33 import ParserTM33
from kartograf.core.sheet_parser import SheetParser
from kartograf.exceptions import DownloadError, InvalidSidecarError, ValidationError
from kartograf.transform.crs import (
    PinnedTransform,
    TransformError,
    TransformPolicy,
    build_pinned_transform,
)

if TYPE_CHECKING:
    import xml.etree.ElementTree as ET

    from kartograf.store import Sidecar, StoreEntry

logger = logging.getLogger(__name__)

_WGS84 = "EPSG:4326"
_ENVELOPE_POLICY = TransformPolicy(min_accuracy_m=1.0, allow_network_grids=False)
_FES = "http://www.opengis.net/fes/2.0"
_GML = "{http://www.opengis.net/gml/3.2}"
_MS = "{http://mapserver.gis.umn.edu/mapserver}"
_WFS_MEMBER = "{http://www.opengis.net/wfs/2.0}member"
_TERYT = re.compile(r"(?:[0-9]{2}|[0-9]{4})")
_KU = re.compile(r"[0-9]{6}")
_ASC_KEYS = frozenset(
    {
        "ncols",
        "nrows",
        "xllcorner",
        "yllcorner",
        "xllcenter",
        "yllcenter",
        "cellsize",
        "dx",
        "dy",
        "nodata_value",
    }
)
# The planar CRS of the boundaries of a unit kind (``_unit_key``).
_UNIT_CRS = {"teryt": "EPSG:2180", "ku": "EPSG:5514"}
# An outline lies within this distance (m) of the unit's boundary.
_OUTLINE_TOLERANCE_M = 10.0
# Decimals of an outline: centimetres in the unit's CRS, about 1 cm in WGS84.
_PLANAR_DECIMALS = 2
_WGS84_DECIMALS = 7
# The sanity rule: the WGS84 envelopes of an outline and of its file overlap by at
# least this share of the smaller of the two, or the outline is not drawn.
_OUTLINE_OVERLAP = 0.5

# One build at a time: it switches PROJ's process-wide network flag.
_BUILD_LOCK = threading.Lock()
# Operations from a pyproj TransformerGroup are not thread-safe: one per thread.
_LOCAL = threading.local()


@dataclass(frozen=True)
class _BoundaryPackage:
    """A boundary layer of a whole-country package of the store (ARCHITECTURE 3.3).

    ``path`` is the package's standard path below the store root, ``member`` the
    layer's shapefile in the ZIP and ``field`` its attribute of the unit code.
    ``whole``: the layer is read at once (PRG: 380 counties in 35 MB, 0.25 s);
    otherwise its codes are read at once and each unit by its feature id (RUIAN:
    13,073 KUs in 119 MB, of which a store needs a few).
    """

    path: str
    member: str
    field: str
    whole: bool


_PRG_PACKAGE = "boundaries/pl_prg_shp/country/pl.zip"
_RUIAN_PACKAGE = "boundaries/cz_ruian_shp/country/cz.zip"
# ``(kind, length of the code)`` -> the layer of its boundaries.
_BOUNDARY_PACKAGES = {
    ("teryt", 2): _BoundaryPackage(
        _PRG_PACKAGE, "A01_Granice_wojewodztw.shp", "JPT_KOD_JE", whole=True
    ),
    ("teryt", 4): _BoundaryPackage(
        _PRG_PACKAGE, "A02_Granice_powiatow.shp", "JPT_KOD_JE", whole=True
    ),
    ("ku", 6): _BoundaryPackage(_RUIAN_PACKAGE, "1/KATUZE_P.shp", "KOD", whole=False),
}
# Directories between the segment and the hierarchy of an entry kind.
_BELOW_SEGMENT = {"link": 0, "full_sheet": 1, "version": 2}


@dataclass(frozen=True)
class UnitExtent:
    """The extent of a unit of a unit index (TERYT, KU, SM5).

    The value of ``file_footprint``'s ``cache``: one per ``(kind, code)``,
    from a unit index or from the store's boundary package.

    Attributes
    ----------
    bbox : BBox
        Envelope of the unit in its CRS: EPSG:2180 (TERYT), EPSG:5514 (KU,
        SM5).
    outline : dict or None
        GeoJSON ``Polygon`` or ``MultiPolygon`` of the unit's boundary in
        ``bbox.crs`` (plain lists, coordinates rounded to centimetres, exterior
        rings counter-clockwise), simplified with a tolerance of 10 m. ``None``
        for an SM5 sheet (its envelope is the sheet) and for a unit whose index
        gave an envelope without a usable boundary.
    """

    bbox: BBox
    outline: dict[str, Any] | None = None


@dataclass(frozen=True)
class Footprint:
    """Extent of a file: the same envelope natively and in WGS84.

    Attributes
    ----------
    native : BBox
        Envelope in the file's CRS (sheet, header) or the CRS of the source
        that gave it (request bbox, unit index).
    wgs84 : BBox
        Envelope in ``EPSG:4326`` (longitude, latitude).
    source : str
        Where the envelope came from: ``request`` (bbox of the request),
        ``sheet`` (computable sheet code PL-1992/PL-2000/TM33), ``header``
        (GeoTIFF, ASC, JPEG + world file, GPKG, LAS/LAZ) or ``unit`` (PRG,
        RUIAN or SM5 index, or the store's boundary package).
    unit : tuple of str or None
        ``(kind, code)`` of a file of one TERYT unit (``"teryt"``, a 2- or
        4-digit code) or one KU (``"ku"``, 6 digits), whatever gave the
        envelope; ``None`` for an SM5 sheet and every other file.
    outline : dict or None
        The boundary of ``unit`` as a GeoJSON ``Polygon`` or ``MultiPolygon``
        in ``EPSG:4326`` (longitude, latitude; plain lists, coordinates
        rounded to 7 decimals, exterior rings counter-clockwise like
        ``SheetOutline.outline``), simplified with a tolerance of 10 m. ``None``
        when ``unit`` is ``None``, its boundary is not known, or the boundary
        does not fit the file (the envelopes overlap by less than half of the
        smaller one).
    """

    native: BBox
    wgs84: BBox
    source: str
    unit: tuple[str, str] | None = None
    outline: dict[str, Any] | None = None


def pinned_transform(src_crs: str, dst_crs: str) -> PinnedTransform:
    """Return the pinned operation Kartograf uses for envelopes of this CRS pair.

    Chosen once per thread by ``transform.crs.build_pinned_transform``: an
    operation with a known accuracy of at most 1 m, without ballpark and
    without network grids, the Czech datum step for S-JTSK (ADR-024). No
    approximate fallback: S-JTSK with ballpark is about 100 m off.

    Thread-safe: may be called concurrently from any number of threads
    (e.g. a thread pool); each thread gets its own object, built one
    thread at a time. Do not pass the returned object to another thread.

    Parameters
    ----------
    src_crs, dst_crs : str
        CRS definitions accepted by pyproj, e.g. ``"EPSG:5514"``.

    Returns
    -------
    PinnedTransform
        ``transform(xs, ys)`` (always_xy order; scalars or numpy arrays;
        inf/NaN = ``TransformError``), ``description``, ``accuracy_m``,
        ``src_crs``, ``dst_crs``. The object is cached for the calling
        thread; call the function in every thread rather than sharing it.

    Raises
    ------
    TransformUnavailableError
        No operation satisfies the policy (with the rejected candidates).
    """
    cache: dict[tuple[str, str], PinnedTransform] | None = getattr(
        _LOCAL, "pinned", None
    )
    if cache is None:
        cache = _LOCAL.pinned = {}
    pinned = cache.get((src_crs, dst_crs))
    if pinned is None:
        with _BUILD_LOCK:
            pinned = build_pinned_transform(src_crs, dst_crs, _ENVELOPE_POLICY)
        cache[(src_crs, dst_crs)] = pinned
    return pinned


def _same_crs(first: str, second: str) -> bool:
    """Check whether two CRS are the same up to the axis order.

    ``OGC:CRS84`` and ``EPSG:4326`` are one WGS 84; the envelopes here are always
    x = longitude or easting, y = latitude or northing.
    """
    return first.strip().upper() == second.strip().upper() or (
        CRS.from_user_input(first).equals(
            CRS.from_user_input(second), ignore_axis_order=True
        )
    )


def _reproject(bbox: BBox, target: str) -> BBox:
    if _same_crs(bbox.crs, target):
        return bbox._replace(crs=target)
    return transform_bbox(bbox, target, transformer=pinned_transform(bbox.crs, target))


def _footprint(bbox: BBox, source: str) -> Footprint:
    return Footprint(bbox, _reproject(bbox, _WGS84), source)


def _valid_bbox(coords: Any, crs: Any) -> BBox | None:
    if not isinstance(crs, str) or not crs.strip():
        return None
    if not isinstance(coords, (tuple, list)) or len(coords) != 4:
        return None
    try:
        if any(isinstance(value, bool) for value in coords):
            return None
        min_x, min_y, max_x, max_y = (float(value) for value in coords)
        bbox = BBox(min_x, min_y, max_x, max_y, crs)
        validate_bbox(bbox)
        crs_info = CRS.from_user_input(crs)
        if crs_info.is_geographic and (
            bbox.min_x < -180 or bbox.max_x > 180 or bbox.min_y < -90 or bbox.max_y > 90
        ):
            return None
    except (TypeError, ValueError, ValidationError, CRSError):
        return None
    return bbox


def _stem(entry: StoreEntry) -> str:
    return entry.name.split(".", 1)[0]


def _is_tile(meta: Sidecar | None) -> bool:
    """Check whether the sidecar is of a LAZ tile (``extra.tile_sheet``).

    A tile is one part of the area or sheet it was selected for - ``request.bbox``
    is that area, not the extent of the file.
    """
    extra = meta.extra if meta is not None else None
    return extra is not None and isinstance(extra.get("tile_sheet"), str)


def _sheet_footprint(entry: StoreEntry, meta: Sidecar | None) -> Footprint | None:
    """Extent computed from a PL-1992, PL-2000 or TM33 sheet code (offline)."""
    request = meta.request if meta is not None else None
    sheet = request.get("sheet") if request is not None else None
    if not isinstance(sheet, str):
        sheet = entry.name.rsplit(".", 1)[0]
    sheet = sheet.strip()
    system = detect_system(sheet).id
    geographic: BBox | None = None
    try:
        if system == "cz_tm33":
            native = ParserTM33(sheet).get_bbox()
        elif system in ("pl1992", "pl2000"):
            if meta is not None and meta.country not in (None, "PL", "pl"):
                return None
            parser = SheetParser(sheet)
            if system == "pl1992":
                # A PL-1992 sheet is a longitude/latitude rectangle: exact in
                # WGS84, projected with the pinned operation (not the
                # parser's default transformer).
                geographic = parser.get_bbox(_WGS84)
                native = _reproject(geographic, "EPSG:2180")
            else:
                native = parser.get_bbox()
        else:
            return None  # SM5 is an indexed sheet, not a computable grid
    except ValidationError:  # incl. ParseError
        return None
    crs = meta.horizontal_crs if meta is not None else None
    try:
        if crs and not _same_crs(native.crs, crs):
            # E17: the file is published in another CRS than its code says.
            native = _reproject(native, crs)
            geographic = None
    except CRSError:
        return None
    if geographic is not None:
        return Footprint(native, geographic, "sheet")
    return _footprint(native, "sheet")


def _asc_bbox(path: Path, crs: str) -> BBox | None:
    header: dict[str, float] = {}
    try:
        with path.open("rb") as stream:
            for _ in range(12):
                line = stream.readline(256)
                if not line or len(line) >= 256:
                    break
                parts = line.decode("ascii").split()
                if len(parts) != 2 or parts[0].lower() not in _ASC_KEYS:
                    break
                header[parts[0].lower()] = float(parts[1])
        width, height = header["ncols"], header["nrows"]
        dx = header.get("dx", header.get("cellsize"))
        dy = header.get("dy", header.get("cellsize"))
        if dx is None or dy is None or min(width, height, dx, dy) <= 0:
            return None
        x0 = header.get("xllcorner", header.get("xllcenter", math.nan) - dx / 2)
        y0 = header.get("yllcorner", header.get("yllcenter", math.nan) - dy / 2)
        return _valid_bbox((x0, y0, x0 + width * dx, y0 + height * dy), crs)
    except (OSError, UnicodeError, ValueError, KeyError):
        return None


def _world_bbox(world: Path, width: int, height: int, crs: str) -> BBox | None:
    try:
        with world.open(encoding="ascii") as stream:
            values = [float(stream.readline()) for _ in range(6)]
            if stream.readline().strip():
                return None
        a, d, b, e, c, f = values
        # The world-file origin is the centre of the top-left pixel.
        points = [
            (c + a * (x - 0.5) + b * (y - 0.5), f + d * (x - 0.5) + e * (y - 0.5))
            for x, y in ((0, 0), (width, 0), (0, height), (width, height))
        ]
        return _valid_bbox(
            (
                min(x for x, _ in points),
                min(y for _, y in points),
                max(x for x, _ in points),
                max(y for _, y in points),
            ),
            crs,
        )
    except (OSError, UnicodeError, ValueError):
        return None


def _horizontal(crs: Any) -> str:
    """Return the CRS of a raster without its system of heights (``EPSG:2180+9651``)."""
    parts = CRS.from_user_input(crs).sub_crs_list
    if not parts:
        return str(crs.to_string())
    authority = parts[0].to_authority()
    return ":".join(authority) if authority else parts[0].to_wkt()


def _raster_bbox(path: Path, crs: str | None, world: Path | None = None) -> BBox | None:
    import rasterio

    try:
        # Sibling files are probed by name, never by listing the directory
        # (a bbox/ slot of a share may hold thousands of files).
        with (
            rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="TRUE"),
            rasterio.open(path, "r") as raster,
        ):
            if raster.width < 1 or raster.height < 1:
                return None
            if path.suffix.lower() in {".jpg", ".jpeg"}:
                world = world or path.with_suffix(".jgw")
                return (
                    _world_bbox(world, raster.width, raster.height, crs)
                    if crs
                    else None
                )
            file_crs = _horizontal(raster.crs) if raster.crs is not None else crs
            if file_crs is None or raster.transform.is_identity:
                return None
            b = raster.bounds
            return _valid_bbox((b.left, b.bottom, b.right, b.top), file_crs)
    except (OSError, rasterio.errors.RasterioError):
        return None


def _gpkg_bbox(path: Path) -> BBox | None:
    # SQLite's immutable URI neither creates a journal on a network share nor
    # writes -shm/-wal files. Do not open GPKGs in read/write mode.
    uri = f"file:{quote(os.fspath(path.absolute()), safe='/')}?mode=ro&immutable=1"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            rows = conn.execute(
                "SELECT c.min_x,c.min_y,c.max_x,c.max_y,s.organization,"
                "s.organization_coordsys_id,s.definition FROM gpkg_contents AS c "
                "JOIN gpkg_spatial_ref_sys AS s ON s.srs_id=c.srs_id "
                "WHERE c.data_type='features'"
            ).fetchall()
    except sqlite3.Error:
        return None
    if not rows:
        return None
    extents = []
    for min_x, min_y, max_x, max_y, authority, code, wkt in rows:
        crs = f"{authority}:{code}" if authority == "EPSG" else wkt
        box = _valid_bbox((min_x, min_y, max_x, max_y), crs)
        if box is None:
            return None  # a partial union would hide a layer of the file
        extents.append(box)
    target = extents[0].crs
    aligned = [_reproject(extent, target) for extent in extents]
    return BBox(
        min(b.min_x for b in aligned),
        min(b.min_y for b in aligned),
        max(b.max_x for b in aligned),
        max(b.max_y for b in aligned),
        target,
    )


def _las_bbox(path: Path, crs: str | None) -> BBox | None:
    if not crs:
        return None
    try:
        with path.open("rb") as stream:
            header = stream.read(255)
        if (
            len(header) < 227
            or header[:4] != b"LASF"
            or header[24] != 1
            or header[25] > 4
        ):
            return None
        size = struct.unpack_from("<H", header, 94)[0]
        if size < 227:
            return None
        # LAS 1.4 may store the point count in the extended 64-bit field.
        if struct.unpack_from("<I", header, 107)[0] == 0 and (
            header[25] != 4
            or size < 375
            or len(header) < 255
            or struct.unpack_from("<Q", header, 247)[0] == 0
        ):
            return None
        max_x, min_x, max_y, min_y = struct.unpack_from("<4d", header, 179)
        return _valid_bbox((min_x, min_y, max_x, max_y), crs)
    except (OSError, struct.error):
        return None


def _shp_bbox(path: Path, crs: str | None) -> BBox | None:
    if not crs:
        return None
    try:
        with path.open("rb") as stream:
            header = stream.read(100)
        if struct.unpack_from(">I", header)[0] != 9994:
            return None
        min_x, min_y, max_x, max_y = struct.unpack_from("<4d", header, 36)
        return _valid_bbox((min_x, min_y, max_x, max_y), crs)
    except (OSError, struct.error):
        return None


def _companion(entry: StoreEntry, name: str) -> Path | None:
    """``name`` next to the file.

    For a version, the single version of the same label that holds it (CZ orthophoto
    members are committed one by one: same edition, different content hashes and
    directories).
    """
    local = entry.path.with_name(name)
    if local.is_file():
        return local
    if entry.kind != "version" or not entry.label:
        return None
    # Never substitute the mutable current link for an older JPEG/world file.
    label_dir = entry.path.parent
    prefix = f"{entry.label}_"
    if not label_dir.name.startswith(prefix) or not re.fullmatch(
        r"[0-9a-f]{8}", label_dir.name[len(prefix) :]
    ):
        return None
    matches = []
    try:
        for sibling in label_dir.parent.iterdir():
            if sibling.name.startswith(prefix) and re.fullmatch(
                r"[0-9a-f]{8}", sibling.name[len(prefix) :]
            ):
                candidate = sibling / name
                if candidate.is_file():
                    matches.append(candidate)
    except OSError:
        return None
    return matches[0] if len(matches) == 1 else None


def _header_bbox(entry: StoreEntry, meta: Sidecar | None) -> BBox | None:
    crs = meta.horizontal_crs if meta is not None else None
    suffix = entry.path.suffix.lower()
    if suffix == ".asc" and crs:
        return _asc_bbox(entry.path, crs)
    if suffix in {".tif", ".tiff"}:
        return _raster_bbox(entry.path, crs)
    if suffix in {".jpg", ".jpeg"}:
        return _raster_bbox(
            entry.path, crs, _companion(entry, entry.path.with_suffix(".jgw").name)
        )
    if suffix == ".jgw" and crs:
        image = _companion(entry, _stem(entry) + ".jpg")
        return _raster_bbox(image, crs, entry.path) if image is not None else None
    if suffix == ".gpkg":
        return _gpkg_bbox(entry.path)
    if suffix == ".shp":
        return _shp_bbox(entry.path, crs)
    if suffix in {".las", ".laz"}:
        return _las_bbox(entry.path, crs)
    return None


def _teryt_extent(code: str) -> UnitExtent | None:
    from kartograf.providers.pl.prg import (
        POWIAT_LAYER,
        PRG_WFS_ENDPOINT,
        _feature_collection,
    )
    from kartograf.transport.http import get_with_retry, make_gugik_session

    layer = POWIAT_LAYER if len(code) == 4 else "ms:A01_Granice_wojewodztw"
    filter_xml = (
        f'<fes:Filter xmlns:fes="{_FES}"><fes:PropertyIsEqualTo>'
        f"<fes:ValueReference>JPT_KOD_JE</fes:ValueReference>"
        f"<fes:Literal>{code}</fes:Literal></fes:PropertyIsEqualTo></fes:Filter>"
    )
    with make_gugik_session() as session:
        response = get_with_retry(
            session,
            PRG_WFS_ENDPOINT,
            timeout=30,
            description="PRG unit extent",
            params={
                "SERVICE": "WFS",
                "VERSION": "2.0.0",
                "REQUEST": "GetFeature",
                "TYPENAMES": layer,
                "SRSNAME": "urn:ogc:def:crs:EPSG::2180",
                "FILTER": filter_xml,
                "COUNT": "2",
            },
        )
    root = _feature_collection(response.content)
    members = root.findall(_WFS_MEMBER)
    if (
        len(members) != 1
        or root.get("numberReturned") != "1"
        or root.get("numberMatched") not in ("1", "unknown")
    ):
        return None
    feature = members[0].find(f"{_MS}{layer.split(':', 1)[1]}")
    if feature is None or feature.findtext(f"{_MS}JPT_KOD_JE") != code:
        return None
    envelope = feature.find(f"{_GML}boundedBy/{_GML}Envelope")
    if envelope is None or envelope.get("srsName") != "urn:ogc:def:crs:EPSG::2180":
        return None
    lower = (envelope.findtext(f"{_GML}lowerCorner") or "").split()
    upper = (envelope.findtext(f"{_GML}upperCorner") or "").split()
    if len(lower) != 2 or len(upper) != 2:
        return None
    # WFS 2.0 EPSG:2180 axis order is northing, easting.
    bbox = _valid_bbox((lower[1], lower[0], upper[1], upper[0]), "EPSG:2180")
    return (
        None if bbox is None else UnitExtent(bbox, _gml_outline(feature, layer, code))
    )


def _gml_outline(feature: ET.Element, layer: str, code: str) -> dict[str, Any] | None:
    """Read the outline of a PRG WFS feature (GML 3.2, axes N,E), or ``None``."""
    from kartograf.providers.pl.prg import feature_geometry

    try:
        geometry = shape(feature_geometry(feature, layer))
    except (DownloadError, ValueError, ShapelyError) as error:
        logger.debug(
            "file_footprint: PRG unit %s has no usable boundary: %s", code, error
        )
        return None
    return _planar_outline(geometry, f"teryt {code}")


def _ku_extent(code: str) -> UnitExtent | None:
    from kartograf.providers.cuzk.client import CuzkClient
    from kartograf.providers.cuzk.sheets import _rings_envelope

    features = CuzkClient().query(
        "https://ags.cuzk.gov.cz/arcgis/rest/services/RUIAN/MapServer",
        7,
        where=f"kod={int(code)}",
        out_fields="kod",
        out_sr="EPSG:5514",
    )
    actual = (
        features[0].get("attributes", {}).get("kod") if len(features) == 1 else None
    )
    if isinstance(actual, bool) or not isinstance(actual, (int, str)):
        return None
    if not str(actual).isdigit() or int(actual) != int(code):
        return None
    feature = features[0]
    bbox = _rings_envelope(feature, "EPSG:5514")
    return UnitExtent(bbox, _esri_outline(feature, code))


def _esri_outline(feature: dict[str, Any], code: str) -> dict[str, Any] | None:
    """Read the outline of an ArcGIS polygon (exteriors clockwise), or ``None``."""
    import shapefile

    try:
        rings = [
            [(float(x), float(y)) for x, y, *_ in ring]
            for ring in feature["geometry"]["rings"]
        ]
        polygons = shapefile.organize_polygon_rings(rings)
        geometry = shape({"type": "MultiPolygon", "coordinates": polygons})
    except Exception as error:  # pyshp raises a plain Exception, shapely its own
        logger.debug("file_footprint: KU %s has no usable boundary: %s", code, error)
        return None
    return _planar_outline(geometry, f"ku {code}")


def _sm5_bbox(code: str) -> BBox | None:
    from kartograf.providers.cuzk.sheets import SheetIndex

    try:
        return SheetIndex().sm5_sheet(code).bbox
    except ValidationError:  # not in the index (like an unknown TERYT or KU)
        return None


def _index_extent(kind: str, code: str) -> UnitExtent | None:
    """Ask the unit index for the extent of a unit: PRG WFS, RUIAN or SM5 index."""
    if kind == "ku":
        return _ku_extent(code)
    if kind == "sm5":
        bbox = _sm5_bbox(code)
        return None if bbox is None else UnitExtent(bbox)
    return _teryt_extent(code)


def _unit_key(entry: StoreEntry, meta: Sidecar | None) -> tuple[str, str] | None:
    """``(kind, code)`` of the unit index entry for the file, if any."""
    request = (meta.request if meta is not None else None) or {}
    slot = entry.hierarchy.split("/", 1)[0]
    if slot == "teryt":
        code = str(request.get("teryt") or _stem(entry))
        return ("teryt", code) if _TERYT.fullmatch(code) else None
    if slot == "ku":
        code = str(request.get("ku") or _stem(entry))
        return ("ku", code) if _KU.fullmatch(code) else None
    if meta is not None and meta.country == "CZ":
        sheet = request.get("sheet")
        code = sheet if isinstance(sheet, str) else entry.name.rsplit(".", 1)[0]
        if CZ_SM5_PATTERN.fullmatch(code):
            return "sm5", code
    return None


def _polygonal(geometry: Any) -> Any:
    """Return the polygonal parts of a geometry as one (Multi)Polygon, or ``None``."""
    parts = shapely.get_parts(shapely.get_parts(geometry))  # a collection of multis
    polygons = [p for p in parts if isinstance(p, shapely.Polygon) and not p.is_empty]
    if not polygons:
        return None
    return polygons[0] if len(polygons) == 1 else shapely.MultiPolygon(polygons)


def _geojson(geometry: Any, move: Callable[[Any], Any]) -> tuple[dict[str, Any], Any]:
    """Return the GeoJSON of a polygonal geometry after ``move`` of its coordinates.

    Exterior rings counter-clockwise and holes clockwise (RFC 7946, as
    ``SheetOutline.outline``); the moved geometry comes along.
    """
    moved = shapely.orient_polygons(shapely.transform(geometry, move))
    outline: dict[str, Any] = json.loads(shapely.to_geojson(moved))
    return outline, moved


def _planar_outline(geometry: Any, unit: str) -> dict[str, Any] | None:
    """Return the outline of a unit's boundary given in its planar CRS, or ``None``.

    Simplified with the tolerance ``_OUTLINE_TOLERANCE_M``, its topology kept,
    made valid, its polygonal parts only, coordinates rounded to centimetres.
    """
    try:
        simple = shapely.simplify(
            geometry, _OUTLINE_TOLERANCE_M, preserve_topology=True
        )
        polygonal = _polygonal(shapely.make_valid(simple))
        if polygonal is not None:
            return _geojson(polygonal, lambda xy: np.round(xy, _PLANAR_DECIMALS))[0]
    except (ValueError, ShapelyError) as error:
        logger.debug("file_footprint: the boundary of %s is unusable: %s", unit, error)
        return None
    logger.debug("file_footprint: the boundary of %s has no area", unit)
    return None


def _moved(geometry: Any, source: str, target: str) -> Any:
    """Move ``geometry`` from CRS ``source`` to ``target`` by the pinned operation."""
    if _same_crs(source, target):
        return geometry
    pinned = pinned_transform(source, target)
    return shapely.transform(
        geometry, lambda xy: np.column_stack(pinned.transform(xy[:, 0], xy[:, 1]))
    )


def _wgs84_outline(
    extent: UnitExtent,
) -> tuple[dict[str, Any], tuple[float, float, float, float]] | None:
    """Return the outline of a unit in WGS84 with its envelope, or ``None``."""
    try:
        polygonal = _polygonal(shape(extent.outline))
        if polygonal is None:
            return None
        pinned = pinned_transform(extent.bbox.crs, _WGS84)
        outline, moved = _geojson(
            polygonal,
            lambda xy: np.round(
                np.column_stack(pinned.transform(xy[:, 0], xy[:, 1])), _WGS84_DECIMALS
            ),
        )
    except (
        AttributeError,
        IndexError,
        KeyError,
        TypeError,
        ValueError,
        CRSError,
        ShapelyError,
        TransformError,
    ) as error:
        logger.debug(
            "file_footprint: the outline of the unit %s is unusable: %s",
            extent.bbox,
            error,
        )
        return None
    min_x, min_y, max_x, max_y = (float(value) for value in moved.bounds)
    return outline, (min_x, min_y, max_x, max_y)


def _covers_half(bounds: tuple[float, float, float, float], envelope: BBox) -> bool:
    """Check whether two envelopes overlap by at least half of the smaller one."""
    min_x, min_y, max_x, max_y = bounds
    width = min(max_x, envelope.max_x) - max(min_x, envelope.min_x)
    height = min(max_y, envelope.max_y) - max(min_y, envelope.min_y)
    if width <= 0 or height <= 0:
        return False
    smaller = min(
        (max_x - min_x) * (max_y - min_y),
        (envelope.max_x - envelope.min_x) * (envelope.max_y - envelope.min_y),
    )
    return width * height >= _OUTLINE_OVERLAP * smaller


def _store_root(entry: StoreEntry) -> Path | None:
    """Return the store root of an entry, from the depth of its path (ARCHITECTURE 3.3).

    ``<root>/<segment>/[full_sheet/ or versions/]<hierarchy>/[<label>_<sha8>/]
    <name>``; ``None`` for a problem and for a path not below its segment.
    """
    below = _BELOW_SEGMENT.get(entry.kind)
    if below is None:
        return None
    depth = below + sum(1 for part in entry.hierarchy.split("/") if part)
    parents = entry.path.parents
    if depth + 2 >= len(parents):
        return None
    if parents[depth].parts[-2:] != tuple(entry.segment.split("/")):
        return None
    return parents[depth + 2]


class _BoundaryLayer:
    """The units of one layer of a boundary package, each read once per process.

    One object per package file and layer, replaced when the file's size or
    mtime changes (``_boundary_layer``). ``extent`` holds the lock while it
    reads, so concurrent calls read the package once and share the result.
    """

    def __init__(
        self, path: str, signature: tuple[int, int], package: _BoundaryPackage
    ) -> None:
        self.signature = signature
        self._package = package
        self._source = f"/vsizip/{path}/{package.member}"
        self._lock = threading.Lock()
        self._crs: str | None = None
        # code -> the WKB of its features (a whole layer) or their feature ids;
        # None until the codes are read, a code dropped once its unit is read
        self._units: dict[str, list[Any]] | None = None
        self._extents: dict[str, UnitExtent | None] = {}

    def extent(self, code: str, crs: str) -> UnitExtent | None:
        """Return the extent of unit ``code`` in its planar ``crs``, or ``None``."""
        with self._lock:
            if code not in self._extents:
                self._extents[code] = self._read(code, crs)
            return self._extents[code]

    def _read(self, code: str, crs: str) -> UnitExtent | None:
        import pyogrio.raw
        from pyogrio.errors import DataLayerError, DataSourceError

        try:
            if self._units is None:
                self._units = {}  # an unreadable layer stays empty
                self._units = self._index()
            found = self._units.pop(code, None)
            if found is None or self._crs is None:
                return None
            if not self._package.whole:
                found = list(pyogrio.raw.read(self._source, columns=[], fids=found)[2])
            parts = [
                g for g in shapely.from_wkb(found) if g is not None and not g.is_empty
            ]
            if not parts:
                return None
            geometry = parts[0] if len(parts) == 1 else shapely.union_all(parts)
            planar = _moved(geometry, self._crs, crs)
        except (
            OSError,
            IndexError,
            ValueError,
            CRSError,
            ShapelyError,
            TransformError,
            DataSourceError,
            DataLayerError,
        ) as error:
            logger.debug(
                "file_footprint: %s of %s unreadable: %s", code, self._source, error
            )
            return None
        bbox = _valid_bbox(shapely.bounds(planar).tolist(), crs)
        outline = _planar_outline(planar, code)
        return None if bbox is None or outline is None else UnitExtent(bbox, outline)

    def _index(self) -> dict[str, list[Any]]:
        """Read the codes of the layer with their WKB (whole layer) or feature ids."""
        import pyogrio.raw

        field = self._package.field
        if self._package.whole:
            meta, _, items, values = pyogrio.raw.read(self._source, columns=[field])
        else:
            meta, fids, _, values = pyogrio.raw.read(
                self._source, columns=[field], read_geometry=False, return_fids=True
            )
            items = [int(fid) for fid in fids]
        if not meta["crs"]:
            raise ValueError("the layer has no CRS")
        self._crs = meta["crs"]
        units: dict[str, list[Any]] = {}
        for value, item in zip(values[0], items, strict=True):
            if item is not None:
                units.setdefault(str(value).strip(), []).append(item)
        return units


# The layers of the boundary packages read by this process: (path, member) -> layer.
_LAYERS: dict[tuple[str, str], _BoundaryLayer] = {}
_LAYERS_LOCK = threading.Lock()


def _boundary_layer(path: Path, package: _BoundaryPackage) -> _BoundaryLayer | None:
    """Return the layer of a store's boundary package, or ``None`` without one.

    Memoised per process by the package's path and layer, renewed when its size
    or mtime changes (a new version at the standard path).
    """
    try:
        status = path.stat()
    except OSError:
        return None
    if not stat.S_ISREG(status.st_mode):
        return None
    key = (os.path.abspath(path), package.member)
    signature = (status.st_size, status.st_mtime_ns)
    with _LAYERS_LOCK:
        layer = _LAYERS.get(key)
        if layer is None or layer.signature != signature:
            layer = _LAYERS[key] = _BoundaryLayer(key[0], signature, package)
    return layer


def _stored_extent(entry: StoreEntry, kind: str, code: str) -> UnitExtent | None:
    """Read the extent of a unit from the boundary package of the entry's store."""
    package = _BOUNDARY_PACKAGES.get((kind, len(code)))
    root = _store_root(entry) if package is not None else None
    if package is None or root is None:
        return None
    layer = _boundary_layer(root / package.path, package)
    return None if layer is None else layer.extent(code, _UNIT_CRS[kind])


def _unit_extent(
    entry: StoreEntry,
    key: tuple[str, str],
    cache: MutableMapping[tuple[str, str], UnitExtent] | None,
    network: bool,
) -> UnitExtent | None:
    """Find the extent of a file's unit: the cache, the store's package, the index.

    An extent read from a package or an index goes into ``cache``; the index
    is asked only with ``network`` (its errors propagate).
    """
    if cache is not None:
        cached = cache.get(key)
        if cached is not None:
            return cached
    kind, code = key
    extent = _stored_extent(entry, kind, code)
    if extent is None and network:
        extent = _index_extent(kind, code)
    if extent is not None and cache is not None:
        cache[key] = extent
    return extent


def _sidecar_of(entry: StoreEntry) -> Sidecar | None:
    if entry.sidecar is not None or entry.kind == "problem":
        return entry.sidecar
    from kartograf.store import read_sidecar

    try:
        return read_sidecar(entry.path)  # e.g. a skipped version
    except InvalidSidecarError:
        return None


def _request_footprint(meta: Sidecar | None) -> Footprint | None:
    """Return the request bbox of a file that IS that area (not of a LAZ tile)."""
    request = meta.request if meta is not None else None
    if request is None or _is_tile(meta):
        return None
    bbox = _valid_bbox(request.get("bbox"), request.get("crs"))
    return None if bbox is None else _footprint(bbox, "request")


def _header_footprint(entry: StoreEntry, meta: Sidecar | None) -> Footprint | None:
    bbox = _header_bbox(entry, meta)
    return None if bbox is None else _footprint(bbox, "header")


def _unit_footprint(extent: UnitExtent | None) -> Footprint | None:
    return None if extent is None else _footprint(extent.bbox, "unit")


def _outlined(
    footprint: Footprint,
    key: tuple[str, str],
    extent: UnitExtent | None,
    path: Path,
) -> Footprint:
    """Add the unit, and the unit's outline if it fits, to a unit file's footprint."""
    drawn = None
    if extent is not None and extent.outline is not None:
        drawn = _wgs84_outline(extent)
    if drawn is not None and not _covers_half(drawn[1], footprint.wgs84):
        logger.debug(
            "file_footprint %s: the boundary of %s %s does not fit the file",
            path,
            *key,
        )
        drawn = None
    return replace(footprint, unit=key, outline=None if drawn is None else drawn[0])


def file_footprint(
    entry: StoreEntry,
    *,
    network: bool = False,
    cache: MutableMapping[tuple[str, str], UnitExtent] | None = None,
) -> Footprint | None:
    """Extent of a store file from the first trustworthy source, with its unit.

    Order: the request bbox (``request.bbox`` + ``crs``; not for a LAZ
    tile selected for an area - its ``request.bbox`` is that area and the
    extent of the tile is its header), a computable sheet code (PL-1992,
    PL-2000, TM33), the file header (GeoTIFF, ASC, JPEG + world file, GPKG,
    shapefile, LAS/LAZ), the unit (TERYT from PRG, KU from RUIAN, SM5 sheet from the
    CUZK index). A malformed source is skipped, and so is a source whose
    envelope has no safe operation to WGS84 (``TransformError``: none within
    the policy, or the envelope outside the area of the pinned operation) -
    the next source decides, never an approximated envelope. A file without
    any (a national package) has no footprint.

    A file of one TERYT unit or one KU (slot ``teryt/`` or ``ku/``) gets its
    ``unit`` whichever source gave the envelope, and its unit's boundary as
    ``outline`` when the boundary is known and fits the file: the WGS84
    envelopes of the two overlap by at least half of the smaller one (a
    sidecar's code that does not describe the file draws nothing). The
    extent of a unit - the envelope of the source ``unit`` and the boundary -
    comes from ``cache``, else from the store's whole-country package
    (``boundaries/pl_prg_shp/country/pl.zip``: counties
    ``A02_Granice_powiatow``, voivodeships ``A01_Granice_wojewodztw``;
    ``boundaries/cz_ruian_shp/country/cz.zip``: ``1/KATUZE_P``), else, with
    ``network``, from the unit index (PRG WFS, RUIAN layer 7; the SM5 index
    gives envelopes only). Boundaries are simplified in the unit's CRS
    (EPSG:2180, EPSG:5514) with a tolerance of 10 m (GEOS may exceed it next
    to the start of a ring: up to 15.2 m on the PRG counties of 2026-12); one
    that cannot be read, parsed or moved gives no outline.

    Parameters
    ----------
    entry : StoreEntry
        An entry of ``iter_store``; without ``sidecar`` (``skipped``) the
        sidecar is read first (one small file). Its path gives the store whose
        boundary packages are read.
    network : bool, default False
        Allow queries of the unit indexes (PRG WFS, RUIAN, CUZK SM5 index);
        without it no request leaves the process. With it the index is asked
        for a unit that neither ``cache`` nor the store knows also when
        another source gives the file's envelope (for the outline).
    cache : MutableMapping, optional
        The caller's memory of unit extents, ``(kind, code) -> UnitExtent``
        (kind ``teryt``, ``ku``, ``sm5``; the unit's CRS). Read also without
        ``network``; filled by index queries and by reads of the store's
        boundary packages.

    Returns
    -------
    Footprint or None
        Native and WGS84 envelopes with their ``source``, the ``unit`` and
        its ``outline``; ``None`` when no source gives a trustworthy extent
        that has a safe WGS84 operation.

    Raises
    ------
    DownloadError
        A unit index failed (only with ``network=True``).
    ParseError
        A KU feature of the index without geometry (only with
        ``network=True``).

    Notes
    -----
    ``OGC:CRS84`` (the CRS of the PRNG and special PRG GeoPackages and of
    their request bbox) and ``EPSG:4326`` are the same longitude/latitude
    WGS 84: the envelope is the same numbers, no operation is needed.

    Thread-safe: may be called concurrently from any number of threads
    (e.g. a thread pool over ``iter_store`` entries). The state shared
    between calls is ``cache`` - one plain ``dict`` may serve all threads;
    two threads missing the same unit may both query its index - and the
    process's memory of the boundary packages: a package layer is read once
    per process (by its path, size and mtime), under a lock that makes
    concurrent calls wait for that read.
    """
    meta = _sidecar_of(entry)
    key = _unit_key(entry, meta)
    found: list[UnitExtent | None] = []

    def unit() -> UnitExtent | None:
        # Looked up once per call: for the envelope and for the outline.
        if not found:
            found.append(
                None if key is None else _unit_extent(entry, key, cache, network)
            )
        return found[0]

    sources: tuple[tuple[str, Callable[[], Footprint | None]], ...] = (
        ("request", lambda: _request_footprint(meta)),
        ("sheet", lambda: _sheet_footprint(entry, meta)),
        ("header", lambda: _header_footprint(entry, meta)),
        ("unit", lambda: _unit_footprint(unit())),
    )
    for source, make in sources:
        try:
            footprint = make()
        except TransformError as error:
            logger.debug(
                "file_footprint %s: source %s skipped: %s", entry.path, source, error
            )
            continue
        if footprint is None:
            continue
        if key is None or key[0] not in _UNIT_CRS:
            return footprint
        return _outlined(footprint, key, unit(), entry.path)
    return None
