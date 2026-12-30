"""
Engine ``feature_bbox`` (ADR-042 D3/D4): features of an area from a service.

Engine ``feature_bbox`` (ADR-042 D3/D4): features of an area from WFS 2.0, an ArcGIS
REST layer or OGC API Features, saved page by page for ``transform.gpkg``.

Completeness comes from a number, never from links alone. Before the first
page the service metadata is fetched fresh (no metadata cache, D3): WFS
``GetCapabilities`` once per ``fetch_features`` (every layer exists as a
FeatureType whose DefaultCRS has the EPSG code of ``native_crs``, the
``CountDefault`` limit is not below ``page_size``) and ``DescribeFeatureType``
per layer (the XSD saved for GDAL); ArcGIS ``<layer>?f=json`` per layer (no
``error``, the layer CRS - ``latestWkid``/``wkid`` of ``extent``, else of
``sourceSpatialReference`` - has the native code, the id and order fields
exist, ``maxRecordCount`` is not below ``page_size``). N comes from WFS
``RESULTTYPE=hits`` (``numberMatched``; ``unknown`` = ``DownloadError``) or
ArcGIS ``returnCountOnly``. N = 0 in every layer is ``NoCoverageError``
without pages. Pages are requested by position - WFS ``STARTINDEX``/``COUNT``,
ArcGIS ``resultOffset``/``resultRecordCount`` with ``orderByFields`` - and
``next`` links are ignored (MapServer drops ``next`` from middle pages,
GeoServer puts it on the last page).

Page loop (measured live 2026-10-15): MapServer (GUGiK PRG, EGiB) repeats a
feature across a page boundary, so a stream of N features may have N+1 rows
and the last unique feature may sit past position N-1. PRG A06 in BBOX
N 244000-244400, E 566000-566400: hits 4, ``COUNT=2`` pages 0/2/4 give
2+2+1 = 5 rows (page 2 starts with the last feature of page 0, the 4th
unique feature comes at ``STARTINDEX=4``); PRG A03 in N 220000-270000,
E 550000-590000: hits 39, ``COUNT=13`` repeats row 25 as row 26 and the
39th unique feature comes at ``STARTINDEX=39``. Hence: pages from 0 in steps
of ``page_size``; stop as soon as the unique ids reach N; past the N planned
positions continue only while the previous page was full and added new ids.
A short page with fewer than N unique ids, a page past N without new ids or
more than N unique ids is a ``DownloadError`` (an incomplete or changing
answer). Without duplicates exactly the N planned positions are requested.
A WFS layer with N = 0 next to non-empty ones still gets its (empty) page
``STARTINDEX=0``: GDAL builds the layer schema from the XSD and a document.
An empty ArcGIS layer needs no page (schema = layer JSON).

OGC API Features (GUGiK ``ogcapi.geoportal.gov.pl``: GeoJSON in CRS84 only;
PRNG takes 73-95 s per ``items`` request whatever the ``limit``, PRG 3.5 s,
measured 2026-10-16) keeps the requests to a minimum: ``/collections?f=json``
once per ``fetch_features`` (every ``FeatureLayer.source`` is a collection
``id``), then per layer the first page ``/collections/<id>/items`` with
``f=json``, ``bbox`` and ``limit=page_size``, whose ``numberMatched`` is N
(no separate count request). Later pages come only from the ``rel="next"``
link (GeoJSON or untyped, one href), which must stay on the scheme and host
of the endpoint; every page has ``numberReturned`` = its number of features
and ``numberMatched`` = N (else the data changed). The stream stops at N
unique ids; no ``next`` before N, a page without a new id or more than N
unique ids is a ``DownloadError``. N = 0 in every layer is
``NoCoverageError`` after the first pages (no further request). The feature
id is the GeoJSON ``id`` for ``id_field="id"``, else the property
``id_field``.

BBOX: WFS ``BBOX=<a>,<b>,<c>,<d>,urn:ogc:def:crs:EPSG::<code>`` in the
channel ``axis_order`` (``yx`` = northing first: EPSG:2180 per EPSG; ``xy``:
EPSG:5514 X,Y; a swapped order silently gives another area or nothing),
``SRSNAME`` = the same URN; ArcGIS envelopes are always x,y; OGC API
``bbox=<minlon>,<minlat>,<maxlon>,<maxlat>`` in CRS84. Coordinates are
rounded OUTWARD to whole millimetres (CRS84: to 1e-7 degree, about 1 cm). An
HTML answer, XML whose root is not the expected document
(``ows:ExceptionReport``) or JSON with ``error`` at HTTP 200 is a
``DownloadError``; HTTP failures and retries come from
``transport.http.get_with_retry``. Every page is written to
``pages_dir/<layer.name>/<start>.gml|.json`` (OGC API: ``<k>.json``, k =
page number from 0) as it arrives (one page in memory at a time).

A large area is hundreds of pages, so the WFS and ArcGIS pages that came before a
failure are kept for the next run of the same request (``transport.parts``). A page is
known by its request and N: another N asks for all of them again. Pages that do not
agree with one another are not kept, and those of an earlier run are dropped then.
"""

import json
import logging
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeGuard
from urllib.parse import urlencode, urljoin, urlsplit

import requests

from kartograf.core.bbox import BBox
from kartograf.exceptions import DownloadError, NoCoverageError
from kartograf.messages import message, reason
from kartograf.sources.descriptor import FeatureBBoxParams, FeatureLayer
from kartograf.transport.http import get_with_retry
from kartograf.transport.parts import KeptParts

logger = logging.getLogger(__name__)

_WFS = "{http://www.opengis.net/wfs/2.0}"
_OWS = "{http://www.opengis.net/ows/1.1}"
_GML_ID_ATTRIBUTE = "{http://www.opengis.net/gml/3.2}id"
_XSD_SCHEMA = "{http://www.w3.org/2001/XMLSchema}schema"
_CAPABILITIES = f"{_WFS}WFS_Capabilities"
_COLLECTION = f"{_WFS}FeatureCollection"
_MEMBER = f"{_WFS}member"
_WFS_BASE = {"SERVICE": "WFS", "VERSION": "2.0.0"}
# GDAL exposes the gml:id attribute of a feature as the field "gml_id" (EGiB:
# "dzialki.<ID_DZIALKI>"); any other id field is a property element.
_GML_ID_FIELD = "gml_id"

_EPSG_FORMS = (
    re.compile(r"EPSG:(\d+)", re.IGNORECASE),
    re.compile(r"urn:ogc:def:crs:EPSG:[^:]*:(\d+)", re.IGNORECASE),
    re.compile(r"https?://www\.opengis\.net/def/crs/EPSG/[^/]+/(\d+)", re.IGNORECASE),
    re.compile(r"https?://www\.opengis\.net/gml/srs/epsg\.xml#(\d+)", re.IGNORECASE),
)
_DIGITS = re.compile(r"[0-9]+")
_CRS84_FORMS = (
    re.compile(r"OGC:CRS84", re.IGNORECASE),
    re.compile(r"urn:ogc:def:crs:OGC:[^:]*:CRS84", re.IGNORECASE),
    re.compile(r"https?://www\.opengis\.net/def/crs/OGC/[^/]+/CRS84", re.IGNORECASE),
)
# Decimals of the BBOX numbers: whole millimetres; CRS84 degrees: 1e-7 degree
# (about 1 cm).
_METRE_DIGITS = 3
_DEGREE_DIGITS = 7
# OGC API: the feature id field that means the GeoJSON ``id`` member.
_GEOJSON_ID = "id"
_JSON_MEDIA = {"application/geo+json", "application/json"}
_DEFAULT_PORTS = {"http": 80, "https": 443}

# One fetched page: its file, the number of rows and the ids of its features.
_Page = tuple[Path, int, list[Hashable]]
# One OGC API page: numberMatched, the ids of its features, its ``next`` href.
_OgcapiPage = tuple[int, list[Hashable], str | None]


class _Pages:
    """Where the pages of a request come from: an earlier run or the service."""

    def __init__(self, session: requests.Session, parts: KeptParts | None) -> None:
        self._session = session
        self._parts = parts
        self._finished: dict[str, Path] = {}

    def save(
        self,
        url: str,
        query: dict[str, str],
        total: int,
        target: Path,
        context: str,
        timeout: float,
    ) -> str:
        """Write the page of a request to ``target``; return its media type."""
        if self._parts is not None and self._parts.take(
            _page_key(url, query, total), target
        ):
            return ""
        response = get_with_retry(
            self._session, url, timeout=timeout, description=context, params=query
        )
        target.write_bytes(response.content)
        return _content_type(response)

    def finished(
        self, url: str, query: dict[str, str], total: int, target: Path
    ) -> None:
        """Note a page that was read without a fault."""
        self._finished[_page_key(url, query, total)] = target

    def keep(self) -> None:
        """Keep the pages read so far for the next run."""
        if self._parts is not None:
            self._parts.keep(self._finished)

    def drop(self) -> None:
        """Delete the pages this run took from an earlier one, and keep none."""
        self._finished.clear()
        if self._parts is not None:
            self._parts.done()


def _page_key(url: str, query: dict[str, str], total: int) -> str:
    return f"{url}?{urlencode(query)}#{total}"


@dataclass(frozen=True)
class LayerPages:
    """Saved answer of one source layer.

    ``matched`` = N from ``RESULTTYPE=hits`` / ``returnCountOnly`` / the
    ``numberMatched`` of the first OGC API page; ``pages`` = page files in
    ``STARTINDEX``/``resultOffset``/``next`` order (GML or GeoJSON; ``()``
    for an empty ArcGIS layer, the empty first page of an empty OGC API
    layer); ``schema`` = the saved service description of the layer: WFS
    ``DescribeFeatureType`` XSD, ArcGIS the layer JSON (``<layer>?f=json``;
    its ``geometryType`` types an empty layer), ``None`` for OGC API (the
    pages are the only description); ``fields`` = ArcGIS
    ``(name, esriFieldType)`` of that JSON, ``()`` for WFS and OGC API.
    """

    layer: FeatureLayer
    matched: int
    pages: tuple[Path, ...]
    schema: Path | None
    fields: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class FeaturePages:
    """Pages of every requested layer, in the order of the ``layers`` argument."""

    layers: tuple[LayerPages, ...]


def count_features(
    session: requests.Session,
    endpoint: str,
    params: FeatureBBoxParams,
    layer: FeatureLayer,
    bbox: BBox,
    *,
    timeout: float,
) -> int:
    """Count the features of ``layer`` intersecting ``bbox`` (``native_crs``).

    WFS ``RESULTTYPE=hits`` (``numberMatched``), ArcGIS ``returnCountOnly``,
    OGC API Features the ``numberMatched`` of one ``items`` page with
    ``limit=1`` - as slow as a full page at GUGiK (PRNG: 78 s, 2026-10-16),
    so ``fetch_features`` takes N from its first page instead.

    Raises
    ------
    DownloadError
        HTTP/network failure, an error document, ``numberMatched="unknown"``
        or no count in the answer.
    ValueError
        ``bbox`` not in ``params.native_crs`` or inconsistent channel
        parameters (programmer error).
    """
    code = _check_request(params, bbox)
    if params.protocol == "ogcapi":
        return _ogcapi_count(session, endpoint, layer, bbox, timeout)
    if params.protocol == "wfs":
        return _wfs_hits(session, endpoint, params, layer, bbox, code, timeout)
    return _arcgis_count(session, endpoint, layer, bbox, code, timeout)


def fetch_features(
    session: requests.Session,
    endpoint: str,
    params: FeatureBBoxParams,
    layers: Sequence[FeatureLayer],
    bbox: BBox,
    pages_dir: Path,
    *,
    timeout: float,
    parts: KeptParts | None = None,
) -> FeaturePages:
    """Fetch every feature of ``layers`` intersecting ``bbox`` into ``pages_dir``.

    Creates ``pages_dir/<layer.name>/`` with the pages and the schema; the
    caller owns (and removes) ``pages_dir``. ``parts`` gives the WFS and ArcGIS pages an
    earlier run left and takes those of a run that fails; OGC API pages are not kept.

    Raises
    ------
    NoCoverageError
        Valid answers with N = 0 in every layer (no page is fetched; OGC API:
        nothing after the first page of every layer).
    DownloadError
        A layer missing from the service, another DefaultCRS / layer CRS,
        a service page limit below ``page_size``, an error document, an
        unknown count, an incomplete or inconsistent page stream (OGC API:
        a ``next`` link off the service, ``numberReturned`` other than the
        features of the page, ``numberMatched`` changing between pages).
    ValueError
        No layers, repeated layer names, ``bbox`` not in ``native_crs`` or
        inconsistent channel parameters (programmer error).
    """
    code = _check_request(params, bbox)
    layers = tuple(layers)
    if not layers:
        raise ValueError("No layers to download")
    names = [layer.name for layer in layers]
    if len(set(names)) != len(names):
        raise ValueError(f"Duplicate layer names: {names}")
    if params.protocol == "ogcapi":
        return _ogcapi_features(
            session, endpoint, params, layers, bbox, Path(pages_dir), timeout
        )

    infos: list[bytes] = []
    if params.protocol == "wfs":
        _check_capabilities(session, endpoint, params, layers, code, timeout)
    else:
        infos = [
            _arcgis_layer(session, endpoint, params, layer, code, timeout)
            for layer in layers
        ]
    matched = [
        count_features(session, endpoint, params, layer, bbox, timeout=timeout)
        for layer in layers
    ]
    if not any(matched):
        raise _no_coverage(params, endpoint, layers)
    if parts is not None:
        parts.total = sum(math.ceil(total / params.page_size) for total in matched)
    source = _Pages(session, parts)
    result = []
    try:
        for index, (layer, total) in enumerate(zip(layers, matched, strict=True)):
            layer_dir = Path(pages_dir) / layer.name
            layer_dir.mkdir(parents=True, exist_ok=True)
            context = f"{_service(params, endpoint)} ({layer.source})"
            if params.protocol == "wfs":
                pages = _wfs_layer(
                    session,
                    source,
                    endpoint,
                    params,
                    layer,
                    total,
                    bbox,
                    code,
                    layer_dir,
                    timeout,
                )
            else:
                pages = _arcgis_layer_pages(
                    source,
                    endpoint,
                    params,
                    layer,
                    total,
                    infos[index],
                    bbox,
                    code,
                    layer_dir,
                    timeout,
                )
            logger.info(f"{context}: {total} features, {len(pages.pages)} pages")
            result.append(pages)
    except BaseException:  # also an interruption
        source.keep()
        raise
    source.drop()
    return FeaturePages(tuple(result))


def _wfs_layer(
    session: requests.Session,
    source: _Pages,
    endpoint: str,
    params: FeatureBBoxParams,
    layer: FeatureLayer,
    total: int,
    bbox: BBox,
    code: str,
    layer_dir: Path,
    timeout: float,
) -> LayerPages:
    """XSD and pages of one WFS layer (page 0 also when ``total`` is 0)."""
    schema = _wfs_schema(session, endpoint, layer, layer_dir, timeout)

    def fetch(start: int) -> _Page:
        return _wfs_page(
            source,
            endpoint,
            params,
            layer,
            total,
            bbox,
            code,
            start,
            layer_dir,
            timeout,
        )

    context = f"WFS {endpoint} ({layer.source})"
    pages = _page_loop(source, fetch, total, params.page_size, context)
    return LayerPages(layer, total, pages, schema, ())


def _arcgis_layer_pages(
    source: _Pages,
    endpoint: str,
    params: FeatureBBoxParams,
    layer: FeatureLayer,
    total: int,
    info: bytes,
    bbox: BBox,
    code: str,
    layer_dir: Path,
    timeout: float,
) -> LayerPages:
    """Layer JSON and pages of one ArcGIS layer (no page when ``total`` is 0)."""
    schema = layer_dir / "layer.json"
    schema.write_bytes(info)
    fields = tuple(
        (field["name"], field["type"]) for field in json.loads(info)["fields"]
    )

    def fetch(start: int) -> _Page:
        return _arcgis_page(
            source,
            endpoint,
            params,
            layer,
            total,
            bbox,
            code,
            start,
            layer_dir,
            timeout,
        )

    context = f"ArcGIS {_layer_url(endpoint, layer)}"
    pages = _page_loop(source, fetch, total, params.page_size, context) if total else ()
    return LayerPages(layer, total, pages, schema, fields)


def _page_loop(
    source: _Pages,
    fetch: Callable[[int], _Page],
    total: int,
    page_size: int,
    context: str,
) -> tuple[Path, ...]:
    """Pages from position 0 until the unique ids reach ``total`` (module doc).

    Pages that do not make the N features drop out of ``source``: the data changed.
    """
    pages: list[Path] = []
    seen: set[Hashable] = set()
    start = 0
    while True:
        path, rows, ids = fetch(start)
        pages.append(path)
        before = len(seen)
        seen.update(ids)
        if len(seen) > total:
            source.drop()
            raise DownloadError(
                message(
                    "transport.pages_count_mismatch",
                    context=context,
                    seen_count=len(seen),
                    total=total,
                )
            )
        if len(seen) == total:
            return tuple(pages)
        start += page_size
        if rows < page_size or (start >= total and len(seen) == before):
            source.drop()
            raise DownloadError(
                message(
                    "transport.incomplete_response",
                    context=context,
                    seen_count=len(seen),
                    total=total,
                    end_position=start - page_size + rows,
                )
            )


def _check_request(params: FeatureBBoxParams, bbox: BBox) -> str:
    """Return the native CRS of the call; programmer errors are ``ValueError``.

    Native CRS of the call - the EPSG code (``"2180"``) for WFS and ArcGIS, ``"CRS84"``
    for OGC API Features; programmer errors are ``ValueError``.
    """
    if params.page_size <= 0:
        raise ValueError(f"page_size must be positive: {params.page_size}")
    if params.protocol == "ogcapi":
        if not _is_crs84(params.native_crs):
            raise ValueError(
                f"The OGC API Features channel requires OGC:CRS84, not "
                f"{params.native_crs!r}"
            )
        if not _is_crs84(bbox.crs):
            raise ValueError(
                f"bbox in CRS {bbox.crs!r}, expected {params.native_crs!r}"
            )
        if params.axis_order != "xy":
            raise ValueError("The OGC API Features bbox always has lon,lat axis order")
        return "CRS84"
    code = _epsg_code(params.native_crs)
    if code is None:
        raise ValueError(f"Native CRS {params.native_crs!r} is not an EPSG code")
    if _epsg_code(bbox.crs) != code:
        raise ValueError(f"bbox in CRS {bbox.crs!r}, expected {params.native_crs!r}")
    if params.protocol == "arcgis":
        if not params.order_field:
            raise ValueError("The ArcGIS channel requires order_field (orderByFields)")
        if params.axis_order != "xy":
            raise ValueError("The ArcGIS envelope always has x,y axis order")
    elif params.protocol != "wfs":
        raise ValueError(f"Unknown protocol {params.protocol!r}")
    return code


def _epsg_code(crs: str) -> str | None:
    """Return the EPSG code of a CRS label, or ``None`` for any other label.

    EPSG code of a CRS label (``EPSG:2180``, ``urn:ogc:def:crs:EPSG::2180``,
    ``http://www.opengis.net/def/crs/EPSG/0/2180`` -> ``"2180"``); ``None`` for any
    other label.
    """
    text = crs.strip()
    for form in _EPSG_FORMS:
        match = form.fullmatch(text)
        if match:
            return str(int(match.group(1)))
    return None


def _is_crs84(crs: str) -> bool:
    """Whether a CRS label is OGC CRS84 (``OGC:CRS84``, its URN or URI)."""
    text = crs.strip()
    return any(form.fullmatch(text) for form in _CRS84_FORMS)


def _service(params: FeatureBBoxParams, endpoint: str) -> str:
    label = {"wfs": "WFS", "arcgis": "ArcGIS", "ogcapi": "OGC API"}[params.protocol]
    return f"{label} {endpoint}"


def _no_coverage(
    params: FeatureBBoxParams, endpoint: str, layers: tuple[FeatureLayer, ...]
) -> NoCoverageError:
    return NoCoverageError(
        message(
            "transport.no_features_in_area",
            service=_service(params, endpoint),
            sources=", ".join(layer.source for layer in layers),
        )
    )


def _outward(value: float, digits: int, rounding: Callable[[float], int]) -> str:
    """Round a coordinate outward to ``digits`` decimals.

    Coordinate rounded to ``digits`` decimals by ``math.floor``/``math.ceil`` (outward
    rounding never shrinks the area; trailing zeros dropped).
    """
    scale = 10**digits
    text = f"{rounding(round(value * scale, 6)) / scale:.{digits}f}"
    return text.rstrip("0").rstrip(".")


def _bbox_numbers(bbox: BBox, axis_order: str, digits: int = _METRE_DIGITS) -> str:
    """Return the four BBOX numbers in the service axis order, widened outward.

    The four BBOX numbers in the service axis order, widened outward to ``digits``
    decimals (default: whole millimetres).
    """
    min_x = _outward(bbox.min_x, digits, math.floor)
    min_y = _outward(bbox.min_y, digits, math.floor)
    max_x = _outward(bbox.max_x, digits, math.ceil)
    max_y = _outward(bbox.max_y, digits, math.ceil)
    if axis_order == "yx":
        return f"{min_y},{min_x},{max_y},{max_x}"
    return f"{min_x},{min_y},{max_x},{max_y}"


# --- WFS --------------------------------------------------------------------


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _content_type(response: requests.Response) -> str:
    return str(response.headers.get("Content-Type", ""))


def _xml_root(response: requests.Response, context: str) -> ET.Element:
    try:
        return ET.fromstring(response.content)
    except ET.ParseError as e:
        raise DownloadError(
            message(
                "transport.response_not_xml",
                context=context,
                content_type=_content_type(response),
                error=reason(e),
            )
        ) from e


def _service_error(root: ET.Element, context: str) -> DownloadError:
    """Error of an unexpected document (``ows:ExceptionReport``, XHTML page)."""
    text = " ".join(t.strip() for t in root.itertext() if t.strip())[:300]
    return DownloadError(
        message(
            "transport.service_error_tag",
            context=context,
            tag=_local(root.tag),
            message=text,
        )
    )


def _check_capabilities(
    session: requests.Session,
    endpoint: str,
    params: FeatureBBoxParams,
    layers: tuple[FeatureLayer, ...],
    code: str,
    timeout: float,
) -> None:
    """Check whether every layer is a FeatureType admitted by the service limits.

    Every layer is a FeatureType of the service with DefaultCRS ``code`` and the service
    page limit (``CountDefault``) admits ``page_size``.
    """
    context = f"WFS {endpoint} (GetCapabilities)"
    response = get_with_retry(
        session,
        endpoint,
        timeout=timeout,
        description=context,
        params={**_WFS_BASE, "REQUEST": "GetCapabilities"},
    )
    root = _xml_root(response, context)
    if root.tag != _CAPABILITIES:
        raise _service_error(root, context)
    default_crs = {
        (feature_type.findtext(f"{_WFS}Name") or "").strip(): (
            feature_type.findtext(f"{_WFS}DefaultCRS") or ""
        ).strip()
        for feature_type in root.iter(f"{_WFS}FeatureType")
    }
    for layer in layers:
        if layer.source not in default_crs:
            raise DownloadError(
                message(
                    "transport.feature_type_not_published",
                    context=context,
                    source=layer.source,
                )
            )
        declared = default_crs[layer.source]
        if _epsg_code(declared) != code:
            raise DownloadError(
                message(
                    "transport.default_crs_mismatch",
                    context=context,
                    source=layer.source,
                    declared=declared,
                    native_crs=params.native_crs,
                )
            )
    limits = []
    for constraint in root.iter(f"{_OWS}Constraint"):
        value = (constraint.findtext(f"{_OWS}DefaultValue") or "").strip()
        if constraint.get("name") == "CountDefault" and _DIGITS.fullmatch(value):
            limits.append(int(value))
    if limits and params.page_size > min(limits):
        raise DownloadError(
            message(
                "transport.page_size_over_limit",
                context=context,
                min_limits=min(limits),
                page_size=params.page_size,
            )
        )


def _wfs_schema(
    session: requests.Session,
    endpoint: str,
    layer: FeatureLayer,
    layer_dir: Path,
    timeout: float,
) -> Path:
    """``DescribeFeatureType`` of the layer saved as ``schema.xsd``."""
    context = f"WFS {endpoint} (DescribeFeatureType {layer.source})"
    response = get_with_retry(
        session,
        endpoint,
        timeout=timeout,
        description=context,
        params={
            **_WFS_BASE,
            "REQUEST": "DescribeFeatureType",
            "TYPENAMES": layer.source,
        },
    )
    root = _xml_root(response, context)
    if root.tag != _XSD_SCHEMA:
        raise _service_error(root, context)
    target = layer_dir / "schema.xsd"
    target.write_bytes(response.content)
    return target


def _wfs_query(
    params: FeatureBBoxParams, layer: FeatureLayer, bbox: BBox, code: str
) -> dict[str, str]:
    urn = f"urn:ogc:def:crs:EPSG::{code}"
    return {
        **_WFS_BASE,
        "REQUEST": "GetFeature",
        "TYPENAMES": layer.source,
        "SRSNAME": urn,
        "BBOX": f"{_bbox_numbers(bbox, params.axis_order)},{urn}",
    }


def _wfs_hits(
    session: requests.Session,
    endpoint: str,
    params: FeatureBBoxParams,
    layer: FeatureLayer,
    bbox: BBox,
    code: str,
    timeout: float,
) -> int:
    context = f"WFS {endpoint} ({layer.source}, RESULTTYPE=hits)"
    response = get_with_retry(
        session,
        endpoint,
        timeout=timeout,
        description=context,
        params={**_wfs_query(params, layer, bbox, code), "RESULTTYPE": "hits"},
    )
    root = _xml_root(response, context)
    if root.tag != _COLLECTION:
        raise _service_error(root, context)
    matched = root.get("numberMatched", "")
    if not _DIGITS.fullmatch(matched):
        raise DownloadError(
            message("transport.wfs_hits_missing", context=context, matched=matched)
        )
    return int(matched)


def _wfs_page(
    source: _Pages,
    endpoint: str,
    params: FeatureBBoxParams,
    layer: FeatureLayer,
    total: int,
    bbox: BBox,
    code: str,
    start: int,
    layer_dir: Path,
    timeout: float,
) -> _Page:
    context = f"WFS {endpoint} ({layer.source}, STARTINDEX={start})"
    query = {
        **_wfs_query(params, layer, bbox, code),
        "COUNT": str(params.page_size),
        "STARTINDEX": str(start),
    }
    target = layer_dir / f"{start}.gml"
    media = source.save(endpoint, query, total, target, context, timeout)
    rows, ids = _scan_page(target, layer.id_field, context, media)
    source.finished(endpoint, query, total, target)
    return target, rows, ids


def _scan_page(
    path: Path, id_field: str, context: str, content_type: str
) -> tuple[int, list[Hashable]]:
    """Rows and feature ids of a saved ``GetFeature`` page in one streaming pass.

    The root must be ``wfs:FeatureCollection`` whose ``numberReturned`` equals
    the number of ``wfs:member`` elements, each with one identified feature.
    """
    ids: list[Hashable] = []
    members = 0
    try:
        with open(path, "rb") as handle:
            events = ET.iterparse(handle, events=("start", "end"))
            _, root = next(events)
            if root.tag != _COLLECTION:
                raise _service_error(ET.parse(path).getroot(), context)
            depth = 1
            in_member = False
            for event, element in events:
                if event == "start":
                    depth += 1
                    if depth == 2:
                        in_member = element.tag == _MEMBER
                    continue
                if depth == 3 and in_member:
                    ids.append(_feature_id(element, id_field, context))
                elif depth == 2 and in_member:
                    members += 1
                    root.remove(element)  # bounded memory: drop parsed members
                depth -= 1
    except ET.ParseError as e:
        raise DownloadError(
            message(
                "transport.response_not_xml",
                context=context,
                content_type=content_type,
                error=reason(e),
            )
        ) from e
    returned = root.get("numberReturned", "")
    if not _DIGITS.fullmatch(returned) or int(returned) != members:
        raise DownloadError(
            message(
                "transport.incomplete_page",
                context=context,
                returned=returned,
                members=members,
            )
        )
    if len(ids) != members:
        raise DownloadError(
            message("transport.member_without_feature", context=context)
        )
    return members, ids


def _feature_id(feature: ET.Element, id_field: str, context: str) -> str:
    if id_field == _GML_ID_FIELD:
        value = feature.get(_GML_ID_ATTRIBUTE)
    else:
        value = next(
            (child.text for child in feature if _local(child.tag) == id_field), None
        )
    value = (value or "").strip()
    if not value:
        raise DownloadError(
            message(
                "transport.feature_without_id",
                context=context,
                local=_local(feature.tag),
                id_field=id_field,
            )
        )
    return value


# --- ArcGIS REST ------------------------------------------------------------


def _layer_url(endpoint: str, layer: FeatureLayer) -> str:
    return f"{endpoint.rstrip('/')}/{layer.source}"


def _service_json(
    response: requests.Response, context: str, service: str
) -> dict[str, Any]:
    """Return the JSON object of an ArcGIS or OGC API answer (`_json_object`)."""
    return _json_object(response.content, _content_type(response), context, service)


def _json_object(
    content: bytes, content_type: str, context: str, service: str
) -> dict[str, Any]:
    """Return the JSON object in ``content``.

    ``error`` (also at HTTP 200; both services put a ``message`` in it) or anything that
    is not a JSON object is a ``DownloadError``.
    """
    try:
        payload = json.loads(content)
    except (ValueError, UnicodeDecodeError) as e:
        raise DownloadError(
            message(
                "transport.response_not_json",
                context=context,
                content_type=content_type,
                error=reason(e),
            )
        ) from e
    if not isinstance(payload, dict):
        raise DownloadError(
            message("transport.response_not_json_object", context=context)
        )
    error = payload.get("error")
    if error is not None:
        detail = error.get("message") if isinstance(error, dict) else error
        details = error.get("details") if isinstance(error, dict) else None
        raise DownloadError(
            message(
                "transport.service_error",
                context=context,
                service=service,
                message=detail,
                details=details or "",
            )
        )
    return payload


def _layer_wkid(info: dict[str, Any]) -> str | None:
    """EPSG code of the layer: ``extent`` first, else ``sourceSpatialReference``."""
    extent = info.get("extent")
    holders = (
        extent.get("spatialReference") if isinstance(extent, dict) else None,
        info.get("sourceSpatialReference"),
    )
    for holder in holders:
        if isinstance(holder, dict):
            for key in ("latestWkid", "wkid"):
                value = holder.get(key)
                if isinstance(value, int) and not isinstance(value, bool):
                    return str(value)
    return None


def _arcgis_layer(
    session: requests.Session,
    endpoint: str,
    params: FeatureBBoxParams,
    layer: FeatureLayer,
    code: str,
    timeout: float,
) -> bytes:
    """Layer JSON (``?f=json``) checked against the channel; its raw bytes."""
    url = _layer_url(endpoint, layer)
    context = f"ArcGIS {url}"
    response = get_with_retry(
        session, url, timeout=timeout, description=context, params={"f": "json"}
    )
    info = _service_json(response, context, "ArcGIS")
    fields = info.get("fields")
    if not isinstance(fields, list) or not all(
        isinstance(field, dict)
        and isinstance(field.get("name"), str)
        and isinstance(field.get("type"), str)
        for field in fields
    ):
        raise DownloadError(message("transport.layer_no_fields", context=context))
    names = {field["name"] for field in fields}
    for required in (layer.id_field, params.order_field):
        if required not in names:
            raise DownloadError(
                message(
                    "transport.layer_missing_field", context=context, required=required
                )
            )
    wkid = _layer_wkid(info)
    if wkid != code:
        raise DownloadError(
            message(
                "transport.layer_crs_mismatch",
                context=context,
                wkid=wkid,
                native_crs=params.native_crs,
            )
        )
    limit = info.get("maxRecordCount")
    if isinstance(limit, int) and params.page_size > limit:
        raise DownloadError(
            message(
                "transport.arcgis_page_over_limit",
                context=context,
                limit=limit,
                page_size=params.page_size,
            )
        )
    return response.content


def _arcgis_filter(bbox: BBox, code: str) -> dict[str, str]:
    return {
        "geometry": _bbox_numbers(bbox, "xy"),
        "geometryType": "esriGeometryEnvelope",
        "inSR": code,
        "spatialRel": "esriSpatialRelIntersects",
    }


def _arcgis_count(
    session: requests.Session,
    endpoint: str,
    layer: FeatureLayer,
    bbox: BBox,
    code: str,
    timeout: float,
) -> int:
    url = f"{_layer_url(endpoint, layer)}/query"
    context = f"ArcGIS {url} (returnCountOnly)"
    response = get_with_retry(
        session,
        url,
        timeout=timeout,
        description=context,
        params={**_arcgis_filter(bbox, code), "returnCountOnly": "true", "f": "json"},
    )
    count = _service_json(response, context, "ArcGIS").get("count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise DownloadError(
            message("transport.arcgis_count_missing", context=context, count=count)
        )
    return count


def _arcgis_page(
    source: _Pages,
    endpoint: str,
    params: FeatureBBoxParams,
    layer: FeatureLayer,
    total: int,
    bbox: BBox,
    code: str,
    start: int,
    layer_dir: Path,
    timeout: float,
) -> _Page:
    url = f"{_layer_url(endpoint, layer)}/query"
    context = f"ArcGIS {url} (resultOffset={start})"
    query = {
        **_arcgis_filter(bbox, code),
        "outSR": code,
        "outFields": "*",
        "orderByFields": str(params.order_field),
        "resultOffset": str(start),
        "resultRecordCount": str(params.page_size),
        "returnGeometry": "true",
        "f": "geojson",
    }
    target = layer_dir / f"{start}.json"
    media = source.save(url, query, total, target, context, timeout)
    payload = _json_object(target.read_bytes(), media, context, "ArcGIS")
    features = payload.get("features")
    if payload.get("type") != "FeatureCollection" or not isinstance(features, list):
        raise DownloadError(message("transport.response_not_geojson", context=context))
    ids: list[Hashable] = []
    for feature in features:
        properties = feature.get("properties") if isinstance(feature, dict) else None
        value = properties.get(layer.id_field) if isinstance(properties, dict) else None
        if isinstance(value, bool) or not isinstance(value, str | int | float):
            raise DownloadError(
                message(
                    "transport.feature_no_identifier",
                    context=context,
                    id_field=layer.id_field,
                    value=value,
                )
            )
        ids.append(value)
    source.finished(url, query, total, target)
    return target, len(features), ids


# --- OGC API Features -------------------------------------------------------


def _items_url(endpoint: str, layer: FeatureLayer) -> str:
    return f"{endpoint.rstrip('/')}/collections/{layer.source}/items"


def _ogcapi_query(bbox: BBox, limit: int) -> dict[str, str]:
    return {
        "f": "json",
        "bbox": _bbox_numbers(bbox, "xy", _DEGREE_DIGITS),
        "limit": str(limit),
    }


def _ogcapi_features(
    session: requests.Session,
    endpoint: str,
    params: FeatureBBoxParams,
    layers: tuple[FeatureLayer, ...],
    bbox: BBox,
    pages_dir: Path,
    timeout: float,
) -> FeaturePages:
    """Read ``/collections`` once, then the pages of every layer (module doc)."""
    _check_collections(session, endpoint, layers, timeout)
    result = []
    for layer in layers:
        layer_dir = pages_dir / layer.name
        layer_dir.mkdir(parents=True, exist_ok=True)
        pages = _ogcapi_layer(
            session, endpoint, params, layer, bbox, layer_dir, timeout
        )
        logger.info(
            f"{_service(params, endpoint)} ({layer.source}): {pages.matched} "
            f"features, {len(pages.pages)} pages",
        )
        result.append(pages)
    if not any(layer_pages.matched for layer_pages in result):
        raise _no_coverage(params, endpoint, layers)
    return FeaturePages(tuple(result))


def _check_collections(
    session: requests.Session,
    endpoint: str,
    layers: tuple[FeatureLayer, ...],
    timeout: float,
) -> None:
    """Every layer is a collection ``id`` of ``/collections?f=json``."""
    url = f"{endpoint.rstrip('/')}/collections"
    context = f"OGC API {url}"
    response = get_with_retry(
        session, url, timeout=timeout, description=context, params={"f": "json"}
    )
    collections = _service_json(response, context, "OGC API").get("collections")
    if not isinstance(collections, list):
        raise DownloadError(message("transport.no_collections_list", context=context))
    published = {item.get("id") for item in collections if isinstance(item, dict)}
    missing = [layer.source for layer in layers if layer.source not in published]
    if missing:
        raise DownloadError(
            message(
                "transport.collections_not_published",
                context=context,
                missing=", ".join(missing),
            )
        )


def _ogcapi_layer(
    session: requests.Session,
    endpoint: str,
    params: FeatureBBoxParams,
    layer: FeatureLayer,
    bbox: BBox,
    layer_dir: Path,
    timeout: float,
) -> LayerPages:
    """Yield the pages of one collection (module doc).

    Pages of one collection: the first by ``bbox`` and ``limit``, the next ones only by
    ``rel="next"``, until N unique ids (module doc).
    """
    url = _items_url(endpoint, layer)
    context = f"OGC API {url}"
    pages: list[Path] = []

    def fetch(page_url: str, query: dict[str, str] | None) -> _OgcapiPage:
        description = message(
            "transport.ogcapi_page_description", context=context, pages_count=len(pages)
        )
        response = get_with_retry(
            session, page_url, timeout=timeout, description=description, params=query
        )
        target = layer_dir / f"{len(pages)}.json"
        target.write_bytes(response.content)
        pages.append(target)
        return _ogcapi_page(response, layer, description)

    total, ids, link = fetch(url, _ogcapi_query(bbox, params.page_size))
    seen: set[Hashable] = set()
    while True:
        before = len(seen)
        seen.update(ids)
        if len(seen) > total:
            raise DownloadError(
                message(
                    "transport.ogcapi_count_mismatch",
                    context=context,
                    seen_count=len(seen),
                    total=total,
                )
            )
        if len(seen) == total:
            return LayerPages(layer, total, tuple(pages), None, ())
        if len(seen) == before or link is None:
            reason = (
                message("transport.reason_no_new_features")
                if len(seen) == before
                else message("transport.no_next_link")
            )
            raise DownloadError(
                message(
                    "transport.ogcapi_incomplete_response",
                    context=context,
                    seen_count=len(seen),
                    total=total,
                    page_index=len(pages) - 1,
                    reason=reason,
                )
            )
        url = _next_url(url, link, endpoint, context)
        matched, ids, link = fetch(url, None)
        if matched != total:
            raise DownloadError(
                message(
                    "transport.ogcapi_matched_changed",
                    context=context,
                    page_index=len(pages) - 1,
                    matched=matched,
                    total=total,
                )
            )


def _ogcapi_count(
    session: requests.Session,
    endpoint: str,
    layer: FeatureLayer,
    bbox: BBox,
    timeout: float,
) -> int:
    url = _items_url(endpoint, layer)
    context = f"OGC API {url} (limit=1)"
    response = get_with_retry(
        session,
        url,
        timeout=timeout,
        description=context,
        params=_ogcapi_query(bbox, 1),
    )
    matched, _, _ = _ogcapi_page(response, layer, context)
    return matched


def _ogcapi_page(
    response: requests.Response, layer: FeatureLayer, context: str
) -> _OgcapiPage:
    """Return ``numberMatched``, the feature ids and the ``next`` href of a page.

    ``numberMatched``, the feature ids and the ``next`` href of a page: a GeoJSON
    FeatureCollection whose ``numberReturned`` equals its features.
    """
    payload = _service_json(response, context, "OGC API")
    features = payload.get("features")
    if payload.get("type") != "FeatureCollection" or not isinstance(features, list):
        raise DownloadError(message("transport.response_not_geojson", context=context))
    matched = payload.get("numberMatched")
    if not _is_count(matched):
        raise DownloadError(
            message("transport.wfs_hits_missing", context=context, matched=matched)
        )
    returned = payload.get("numberReturned")
    if not _is_count(returned) or returned != len(features):
        raise DownloadError(
            message(
                "transport.ogcapi_incomplete_page",
                context=context,
                returned=returned,
                features_count=len(features),
            )
        )
    ids = [_ogcapi_id(feature, layer.id_field, context) for feature in features]
    return matched, ids, _next_link(payload, context)


def _is_count(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _ogcapi_id(feature: object, id_field: str, context: str) -> Hashable:
    """Return the GeoJSON ``id`` (``id_field="id"``) or the property ``id_field``."""
    value: object = None
    if isinstance(feature, dict):
        if id_field == _GEOJSON_ID:
            value = feature.get("id")
        else:
            properties = feature.get("properties")
            value = properties.get(id_field) if isinstance(properties, dict) else None
    if (
        isinstance(value, bool)
        or not isinstance(value, str | int | float)
        or (isinstance(value, str) and not value.strip())
    ):
        raise DownloadError(
            message(
                "transport.feature_no_identifier",
                context=context,
                id_field=id_field,
                value=value,
            )
        )
    return value


def _next_link(payload: dict[str, Any], context: str) -> str | None:
    """Return the ``href`` of the ``rel="next"`` link of a page.

    ``href`` of the ``rel="next"`` link of a page (GeoJSON or untyped; ``None`` without
    one); two different hrefs are a ``DownloadError``.
    """
    links = payload.get("links")
    if links is None:
        return None
    if not isinstance(links, list):
        raise DownloadError(message("transport.links_not_list", context=context))
    hrefs = {
        link["href"]
        for link in links
        if isinstance(link, dict)
        and link.get("rel") == "next"
        and isinstance(link.get("href"), str)
        and _json_media(link.get("type"))
    }
    if len(hrefs) > 1:
        raise DownloadError(
            message(
                "transport.multiple_next_links",
                context=context,
                hrefs=", ".join(sorted(hrefs)),
            )
        )
    return hrefs.pop() if hrefs else None


def _json_media(media: object) -> bool:
    """Whether a link ``type`` is GeoJSON/JSON or absent."""
    if media is None:
        return True
    return isinstance(media, str) and media.split(";")[0].strip().lower() in _JSON_MEDIA


def _next_url(current: str, href: str, endpoint: str, context: str) -> str:
    """Return the absolute ``next`` URL of a page.

    Absolute ``next`` URL; off the scheme and host of ``endpoint`` it is a
    ``DownloadError`` (the request would leave the service).
    """
    url = urljoin(current, href)
    if _origin(url) != _origin(endpoint):
        raise DownloadError(
            message(
                "transport.next_link_foreign_origin",
                context=context,
                endpoint=endpoint,
                url=url,
            )
        )
    return url


def _origin(url: str) -> tuple[str, str | None, int | None]:
    """Scheme, host and port (the default of the scheme when absent) of a URL."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    try:
        port = parts.port
    except ValueError:  # not a number or out of range: matches no endpoint
        return scheme, None, None
    return scheme, parts.hostname, port or _DEFAULT_PORTS.get(scheme)
