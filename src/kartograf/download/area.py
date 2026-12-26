"""Request areas shared by every track: CRS, countries, geometry envelopes.

One place for the rules the CLI used to apply on its own (Z1): a bbox in any
supported CRS reaches EPSG:2180 the same way in every track (Czech CRSs only
via the pinned operation), a ``geometry`` file gives its envelope after the
layer choice is announced as a ``Notice``, ``country="auto"`` clipping is
described by ``Notice``s and every area file carries ``parent_request``.
"""

import math
from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Any

from kartograf.core.bbox import BBox, bbox_coords, is_czech_crs, transform_bbox
from kartograf.core.coverage import Polygon, rectangle
from kartograf.exceptions import missing_file
from kartograf.messages import message
from kartograf.notices import (
    AUTO_AREA_OUTSIDE,
    AUTO_CLIPPED,
    AUTO_PARTIAL_SUCCESS,
    GEOMETRY_LAYER_DEFAULT,
    NoticeSink,
)


def bbox_to_2180(bbox: BBox) -> BBox:
    """Request in EPSG:2180: Czech CRSs via the pinned operation, the rest as before.

    PL/WGS84 CRSs — deliberately the default transformer, envelope from
    densified edges (``core.bbox.transform_bbox``; four corners lost a strip
    at 19E — up to ~480 m in the S for a 2 x 0.2 deg bbox). A Czech CRS
    (Krovak/UTM33N) is left ONLY via the pinned operation - an unpinned pyproj
    transformer (ballpark, unknown accuracy) would shift the selection on the
    border strip. The CRS label is compared case- and whitespace-insensitively
    (``is_czech_crs``).
    """
    if is_czech_crs(bbox.crs):
        from kartograf.providers.cuzk.raster import bbox_to_crs

        return bbox_to_crs(bbox, "EPSG:2180")
    return transform_bbox(bbox, "EPSG:2180")


def rectangle_areas(bbox: BBox) -> list[Polygon]:
    """Return a request rectangle as convex EPSG:2180 polygons, not its envelope.

    The area of the archive sheet selection. In a Czech CRS it is the envelope of
    ``bbox_to_2180``, which the selection of the grid sheets takes too.
    """
    if is_czech_crs(bbox.crs):
        return [rectangle(*bbox_to_2180(bbox)[:4])]
    from kartograf.core.geometry import bbox_areas

    return bbox_areas(bbox)


def resolve_geometry_layer(
    path: str | Path, layer: str | None, sink: NoticeSink
) -> str | None:
    """Return the layer of ``path`` read for the request (``None`` for a shapefile).

    A GPKG with several layers and no ``layer`` is read from its first layer
    only - the area of the request comes from it; ``GEOMETRY_LAYER_DEFAULT``
    names the choice and the other layers.

    Raises
    ------
    NotFoundError
        The file does not exist.
    ValidationError
        Unsupported format, no feature tables or unknown layer.
    """
    from kartograf.core.geometry import resolve_layer

    filepath = Path(path)
    if not filepath.exists():
        raise missing_file(filepath, "geometry")
    choice = resolve_layer(filepath, layer)
    if choice.defaulted and len(choice.available) > 1:
        sink.emit(
            "info",
            GEOMETRY_LAYER_DEFAULT,
            message(
                "download.geometry_layer_default",
                name=filepath.name,
                available_count=len(choice.available),
                choice_name=choice.name,
                other_layers=", ".join(choice.available[1:]),
            ),
        )
    return choice.name


def geometry_envelope_2180(
    path: str | Path, layer: str | None, sink: NoticeSink
) -> BBox:
    """EPSG:2180 envelope of every feature of the chosen layer of ``path``."""
    from kartograf.core.geometry import get_overall_bbox

    name = resolve_geometry_layer(path, layer, sink)
    return get_overall_bbox(Path(path), layer=name, target_crs="EPSG:2180")


def parent_request_for(bbox: BBox, countries: Sequence[str]) -> dict[str, Any]:
    """``extra.parent_request`` of an area request (ADR-023 (f).1).

    Groups the files of one bbox/geometry request (including those on both
    sides of the border): the ORIGINAL bbox before per-country clipping, its
    CRS and the countries QUERIED (attempted, not downloaded - ADR-023 point
    3). The returned dict must not be mutated later: sidecars hold it.
    """
    return {
        "bbox": bbox_coords(bbox),
        "crs": bbox.crs,
        "countries": list(countries),
    }


def geometry_envelope(path: Path, layer: str | None) -> BBox:
    """Envelope of a geometry for country dispatch (``auto``/``pl``).

    A file in a Czech CRS (EPSG:5514/3045): the envelope IN THE FILE'S CRS
    labelled with the EPSG code - the jump to EPSG:2180 is done later by the
    pinned operation (country split). Other CRSs: straight to EPSG:2180.
    """
    from kartograf.core.geometry import get_overall_bbox, read_source_crs

    source_crs = read_source_crs(path, layer=layer)
    epsg = source_crs.to_epsg()
    if epsg is not None and is_czech_crs(f"EPSG:{epsg}"):
        env = get_overall_bbox(path, layer=layer, target_crs=source_crs.to_wkt())
        return BBox(env.min_x, env.min_y, env.max_x, env.max_y, f"EPSG:{epsg}")
    return get_overall_bbox(path, layer=layer, target_crs="EPSG:2180")


def cz_geometry_bbox(path: Path, layer: str | None, image_crs: str) -> BBox:
    """Envelope of a geometry in the CZ request CRS (explicit ``country="cz"``).

    Computed IN THE FILE'S CRS and moved to ``image_crs`` by ``bbox_to_crs``
    (pinned operation + edge sampling), never by the default transformer.
    """
    from pyproj import CRS

    from kartograf.core.geometry import get_overall_bbox, read_source_crs
    from kartograf.providers.cuzk.raster import bbox_to_crs

    source_crs = read_source_crs(path, layer=layer)
    bbox = get_overall_bbox(path, layer=layer, target_crs=source_crs.to_wkt())
    if source_crs == CRS.from_user_input(image_crs):
        return BBox(bbox.min_x, bbox.min_y, bbox.max_x, bbox.max_y, image_crs)
    return bbox_to_crs(bbox, image_crs)


def pl_only_flags(
    product: str,
    vertical_crs: object,
    resolution: object,
    format: object = None,
    coverage: object = None,
    *,
    year: int | None = None,
    years: str | None = None,
    all_campaigns: bool = False,
    min_points_per_m2: int | None = None,
) -> list[str]:
    """Choices without a CZ counterpart resolve ``country="auto"`` to PL.

    ADR-023 point 5; per-country values name both countries, ``sheet_system``
    is required for every PL sheet area, ``cutout`` and campaign options work
    with both countries. PL-only is read from the registries: a height system
    or resolution without a CZ source of the product, ``--format`` (PL files
    only) and the orthophotomap cutout - ``--coverage`` and its pixel
    (``--resolution`` of orto: the WCS cutout of GUGiK; whether CZ has an
    orthophotomap does not matter, its sheets have no pixel choice). LAZ
    flight and density choices are published only by GUGiK and narrow an
    area to PL. A product of one country narrows ``auto`` before (``download_data``).
    """
    from kartograf.sources.registry import sources_for
    from kartograf.sources.variants import variants

    cz = sources_for(country="CZ", product=product)
    cz_variants = variants(country="CZ", product=product)
    cz_labels = {d.resolution for d in cz} | {v.label for v in cz_variants}
    cz_vertical = {v.vertical_crs for v in cz_variants}
    flags: list[str] = []
    if isinstance(vertical_crs, str) and vertical_crs not in cz_vertical:
        flags.append(f"--vertical-crs {vertical_crs}")
    if isinstance(resolution, str) and (
        product == "orto" or (cz and resolution not in cz_labels and product != "laz")
    ):
        flags.append(f"--resolution {resolution}")
    if isinstance(format, str):
        flags.append(f"--format {format}")
    if product == "laz":
        if year is not None:
            flags.append("--year")
        elif years is not None:
            flags.append("--years")
        if all_campaigns:
            flags.append("--all-campaigns")
        if min_points_per_m2 is not None:
            flags.append("--min-points-per-m2")
    if isinstance(coverage, str):
        flags.append(f"--coverage {coverage}")
    return flags


def _deg(value: float, unit: str) -> str:
    """Degrees of a bound: ``54.90 deg N`` (Polish: ``54,90 st.N``)."""
    return message("download.degrees", value=value, hemisphere=unit)


def area_outside_extents(
    wgs: BBox, extents: Sequence[BBox]
) -> tuple[BBox | None, float]:
    """Part of the WGS84 bbox outside ALL ``extents`` rectangles (S3).

    The rectangle edges cut the bbox into cells; a cell whose center is not
    covered by any rectangle is lost. Returns the envelope of the lost cells
    (``None`` when fully covered) and their share of the bbox area (cells
    weighted by ``cos(latitude)``).
    """
    xs = sorted(
        {wgs.min_x, wgs.max_x}
        | {v for e in extents for v in (e.min_x, e.max_x) if wgs.min_x < v < wgs.max_x}
    )
    ys = sorted(
        {wgs.min_y, wgs.max_y}
        | {v for e in extents for v in (e.min_y, e.max_y) if wgs.min_y < v < wgs.max_y}
    )
    total = 0.0
    lost_area = 0.0
    lost: list[tuple[float, float, float, float]] = []
    for x0, x1 in zip(xs, xs[1:], strict=False):
        for y0, y1 in zip(ys, ys[1:], strict=False):
            area = (x1 - x0) * (y1 - y0) * math.cos(math.radians((y0 + y1) / 2))
            total += area
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if not any(
                e.min_x <= cx <= e.max_x and e.min_y <= cy <= e.max_y for e in extents
            ):
                lost.append((x0, y0, x1, y1))
                lost_area += area
    if not lost or total <= 0:
        return None, 0.0
    envelope = BBox(
        min(c[0] for c in lost),
        min(c[1] for c in lost),
        max(c[2] for c in lost),
        max(c[3] for c in lost),
        "EPSG:4326",
    )
    return envelope, lost_area / total


def emit_clipping_notices(
    sink: NoticeSink,
    bbox: BBox,
    countries: tuple[str, ...],
    parts: dict[str, Any],
    *,
    pl_geometry_sheets: bool = False,
    pl_sheet_list: bool = False,
    sheet_files: bool = False,
) -> None:
    """``AUTO_CLIPPED``/``AUTO_AREA_OUTSIDE`` for ``country="auto"`` (S3).

    PL by geometry without a cutout downloads sheets of the whole geometry,
    so clipping its auxiliary bbox does not limit the PL download.
    """
    from kartograf.download.countries import EDGES, bbox_to_wgs84
    from kartograf.sources.registry import get_country

    for code in countries:
        if code == "PL" and pl_geometry_sheets:
            continue
        part = parts[code]
        if not part.clipped:
            continue
        extent = get_country(code).extent_wgs84
        edges = [
            message(
                "download.clip_edge",
                edge=edge,
                degrees=_deg(getattr(extent, attr), unit),
            )
            for edge, attr, _is_min, unit in EDGES
            if edge in part.clipped
        ]
        if code == "PL" and pl_sheet_list and not sheet_files:
            result = message("download.clip_sheets_sidecar")
        elif sheet_files:
            result = message("download.clip_sheets_tiles")
        else:
            result = message("download.clip_file_bbox")
        sink.emit(
            "info",
            AUTO_CLIPPED,
            message(
                "download.auto_part_clipped", code=code, edges=edges, result=result
            ),
        )
    if not any(parts[code].clipped for code in countries):
        return
    if pl_geometry_sheets and "PL" in countries:
        return  # PL reads the WHOLE geometry, also outside the rectangles
    lost, share = area_outside_extents(
        bbox_to_wgs84(bbox), [get_country(c).extent_wgs84 for c in countries]
    )
    if lost is None:
        return
    explicit = "pl" if "PL" in countries else countries[0].lower()
    sink.emit(
        "info",
        AUTO_AREA_OUTSIDE,
        message(
            "download.auto_area_outside",
            min_x=_deg(lost.min_x, "E"),
            max_x=_deg(lost.max_x, "E"),
            min_y=_deg(lost.min_y, "N"),
            max_y=_deg(lost.max_y, "N"),
            percent=share * 100,
            explicit=explicit,
        ),
    )


def emit_partial_success(
    sink: NoticeSink,
    failed: Sequence[str],
    succeeded: Sequence[str],
    *,
    kinds: Collection[str],
    check: bool = False,
) -> bool:
    """Emit the ``AUTO_PARTIAL_SUCCESS`` notice of a partly failed ``auto`` request.

    Under ``country="auto"`` the countries ``failed`` failed, with failures of
    ``kinds`` (``UnitFailure.kind``), and the countries ``succeeded`` did not.
    Returns whether the request is still a success (ADR-023 points 4-5 and erratum
    3): it is when the failed countries merely have no data there (``no_coverage``),
    because the countries come from RECTANGULAR envelopes, so an area deep inside one
    country routinely reaches the other one. Any other failure (a refused grid, a
    service that does not answer) leaves the result partial (code 10). ``check``: the
    plan of the failed countries could not be made (``--check``).
    """
    no_data = set(kinds) == {"no_coverage"}
    if check:
        text = message(
            "download.partial_check_failed" if no_data else "download.partial_plan",
            failed=", ".join(failed),
            succeeded=", ".join(succeeded),
        )
    else:
        text = message(
            "download.partial_download_failed"
            if no_data
            else "download.partial_result",
            failed=", ".join(failed),
            succeeded=", ".join(succeeded),
        )
    sink.emit("warning", AUTO_PARTIAL_SUCCESS, text)
    return no_data
