"""True areas of raster cells and their shares inside a request area (ADR-068).

The area of a cell is its area on the ellipsoid of the raster's CRS, in every
projection: the method of Hydrolog's ``soil hsg-stats`` (its ADR-0084), kept here
because Kartograf does not depend on Hydrolog and compared with its numbers by a test.
"""

import math
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from kartograf.exceptions import NoTrueAreaError
from kartograf.messages import message

if TYPE_CHECKING:
    from rasterio.io import DatasetReader

    from kartograf.core.bbox import BBox

# ``(first_row, last_row, first_col, last_col)``, the last ones not included.
Window = tuple[int, int, int, int]

# The areal scale of a projection is measured on squares of 1 km at nodes at most
# 10 km apart; bilinear between them it is within 1e-5 of the true one.
_SCALE_SQUARE_M = 1_000.0
_SCALE_STEP_M = 10_000.0
# Semi-major axis of an ellipsoid of the Earth: within 1 % of WGS 84's.
_EARTH_A_M = 6_378_137.0
_EARTH_TOLERANCE = 0.01
# Each cell is split into _SUBCELLS x _SUBCELLS parts to measure its share inside an
# area (precision 1 % of a cell), at most _MAX_BLOCK_SUBCELLS of them at a time.
_SUBCELLS = 10
_MAX_BLOCK_SUBCELLS = 50_000_000
# Points of one edge of the outline of an area.
_EDGE_POINTS = 64


def cell_areas(
    src: "DatasetReader", window: Window, path: Path
) -> Callable[[int, int], np.ndarray]:
    """Return ``areas(start, stop)``: the areas (m2) of the cells of rows of a window.

    The array broadcasts to the rows ``start:stop`` and the columns of ``window``: one
    area per row in a geographic CRS (the cells of a row are congruent), one per cell
    in a projected one.

    Raises
    ------
    NoTrueAreaError
        No CRS, one that does not place the raster on the Earth, a raster beyond the
        domain of its projection, or a rotated one in a geographic CRS.
    """
    import pyproj

    if src.crs is None:
        raise _no_area(path, message("hydrology.area_no_crs"))
    crs = pyproj.CRS.from_wkt(src.crs.to_wkt())
    geodetic = crs.geodetic_crs
    geod = None if geodetic is None else geodetic.get_geod()
    if geod is None or not (crs.is_projected or crs.is_geographic):
        raise _no_area(path, message("hydrology.area_not_placed", crs=crs.name))
    if abs(geod.a / _EARTH_A_M - 1) > _EARTH_TOLERANCE:
        raise _no_area(path, message("hydrology.area_not_earth", crs=crs.name))
    if crs.is_projected:
        return _projected_cell_areas(src.transform, crs, window, path)
    first_row = window[0]
    rows_m2 = _geographic_row_areas(src.transform, crs, geod, window, path)
    return lambda start, stop: rows_m2[start - first_row : stop - first_row]


def _no_area(path: Path, why: str) -> NoTrueAreaError:
    return NoTrueAreaError(
        message("hydrology.no_true_area", path=path, why=why), path=path
    )


def _geographic_row_areas(
    transform: Any, crs: Any, geod: Any, window: Window, path: Path
) -> np.ndarray:
    """Area on the ellipsoid (m2) of one cell of every row, as a column."""
    tolerance = 1e-9 * abs(transform.a)
    if abs(transform.b) > tolerance or abs(transform.d) > tolerance:
        raise _no_area(path, message("hydrology.area_rotated", crs=crs.name))
    degrees = math.degrees(crs.axis_info[0].unit_conversion_factor)
    first_row, last_row = window[:2]
    areas = np.empty((last_row - first_row, 1), dtype=np.float64)
    for index, row in enumerate(range(first_row, last_row)):
        west, north = (degrees * v for v in transform * (0, row))
        east, south = (degrees * v for v in transform * (1, row + 1))
        area, _ = geod.polygon_area_perimeter(
            [west, east, east, west], [south, south, north, north]
        )
        if not math.isfinite(area):  # a latitude beyond the poles
            raise _no_area(path, message("hydrology.area_outside_domain", crs=crs.name))
        areas[index] = abs(area)
    return areas


def _nodes(first: int, last: int, cell_m: float) -> np.ndarray:
    """Positions from the centre of the cell ``first`` to that of ``last - 1``.

    They include both centres and lie at most ``_SCALE_STEP_M`` apart.
    """
    steps = max(math.ceil((last - 1 - first) * cell_m / _SCALE_STEP_M), 0)
    return np.linspace(first + 0.5, last - 0.5, steps + 1)


def _projected_cell_areas(
    transform: Any, crs: Any, window: Window, path: Path
) -> Callable[[int, int], np.ndarray]:
    """Areas on the ellipsoid of the cells of a raster in a projected CRS.

    The plane area of a cell divided by the areal scale of the projection there: at
    each node the area on the ellipsoid of a square of the plane over the area of the
    square, bilinear between the nodes.
    """
    import pyproj

    geodetic = crs.geodetic_crs
    degrees = math.degrees(geodetic.axis_info[0].unit_conversion_factor)
    geod = geodetic.get_geod()
    unit_m = float(crs.axis_info[0].unit_conversion_factor)
    first_row, last_row, first_col, last_col = window
    rows = _nodes(first_row, last_row, math.hypot(transform.b, transform.e) * unit_m)
    cols = _nodes(first_col, last_col, math.hypot(transform.a, transform.d) * unit_m)
    x, y = transform * (np.tile(cols, len(rows)), np.repeat(rows, len(cols)))
    half = _SCALE_SQUARE_M / 2 / unit_m
    lon, lat = pyproj.Transformer.from_crs(crs, geodetic, always_xy=True).transform(
        x[:, np.newaxis] + half * np.array([-1, 1, 1, -1]),
        y[:, np.newaxis] + half * np.array([-1, -1, 1, 1]),
    )
    if not (np.isfinite(lon).all() and np.isfinite(lat).all()):
        raise _no_area(path, message("hydrology.area_outside_domain", crs=crs.name))
    true_m2 = [
        abs(geod.polygon_area_perimeter(degrees * node_lon, degrees * node_lat)[0])
        for node_lon, node_lat in zip(lon, lat, strict=True)
    ]
    plane_m2 = abs(transform.determinant) * unit_m**2
    nodes_m2 = (
        np.reshape(true_m2, (len(rows), len(cols))) * plane_m2 / _SCALE_SQUARE_M**2
    )
    centres = np.arange(first_col, last_col) + 0.5
    left = np.clip(np.searchsorted(cols, centres) - 1, 0, max(len(cols) - 2, 0))
    right = np.minimum(left + 1, len(cols) - 1)
    part = (centres - cols[left]) / np.where(right > left, cols[right] - cols[left], 1)

    def areas(start: int, stop: int) -> np.ndarray:
        at = np.arange(start, stop) + 0.5
        by_node = np.column_stack(
            [np.interp(at, rows, nodes_m2[:, j]) for j in range(len(cols))]
        )
        west = by_node[:, left]
        cells: np.ndarray = west + (by_node[:, right] - west) * part
        return cells

    return areas


def area_shares(
    src: "DatasetReader", area: "BBox", path: Path
) -> tuple[Window, np.ndarray]:
    """Return the window of the raster ``area`` can touch and its cells' shares (0-1).

    The area outline (densified edges) is transformed to the raster CRS and
    rasterized on a grid ``_SUBCELLS`` times finer, in blocks of rows; a cell's share
    is the part of its subcells inside. Cells outside the window have none.
    """
    from rasterio.features import geometry_mask
    from rasterio.transform import Affine

    from kartograf.core.bbox import _transformer

    if src.crs is None:
        raise _no_area(path, message("hydrology.area_no_crs"))
    steps = np.linspace(0.0, 1.0, _EDGE_POINTS, endpoint=False)
    dx, dy = area.max_x - area.min_x, area.max_y - area.min_y
    xs = np.concatenate(
        [
            area.min_x + steps * dx,
            np.full(steps.size, area.max_x),
            area.max_x - steps * dx,
            np.full(steps.size, area.min_x),
        ]
    )
    ys = np.concatenate(
        [
            np.full(steps.size, area.min_y),
            area.min_y + steps * dy,
            np.full(steps.size, area.max_y),
            area.max_y - steps * dy,
        ]
    )
    to_raster = _transformer(area.crs, src.crs.to_wkt())
    rx, ry = to_raster.transform(xs, ys)
    if not (np.isfinite(rx).all() and np.isfinite(ry).all()):
        raise _no_area(
            path, message("hydrology.area_outside_domain", crs=src.crs.to_string())
        )
    cols, rows = ~src.transform * (rx, ry)
    first_col = max(math.floor(float(cols.min())), 0)
    last_col = min(math.ceil(float(cols.max())), src.width)
    first_row = max(math.floor(float(rows.min())), 0)
    last_row = min(math.ceil(float(rows.max())), src.height)
    if first_col >= last_col or first_row >= last_row:
        return (0, 0, 0, 0), np.zeros((0, 0))
    n_cols = last_col - first_col
    ring = [(float(x), float(y)) for x, y in zip(rx, ry, strict=True)]
    outline = {"type": "Polygon", "coordinates": [[*ring, ring[0]]]}
    block_rows = max(1, _MAX_BLOCK_SUBCELLS // (n_cols * _SUBCELLS**2))
    shares = np.empty((last_row - first_row, n_cols), dtype=np.float64)
    for start in range(first_row, last_row, block_rows):
        stop = min(start + block_rows, last_row)
        inside = geometry_mask(
            [outline],
            out_shape=((stop - start) * _SUBCELLS, n_cols * _SUBCELLS),
            transform=src.transform
            * Affine.translation(first_col, start)
            * Affine.scale(1 / _SUBCELLS),
            invert=True,
        )
        shares[start - first_row : stop - first_row] = inside.reshape(
            stop - start, _SUBCELLS, n_cols, _SUBCELLS
        ).mean(axis=(1, 3))
    return (first_row, last_row, first_col, last_col), shares
