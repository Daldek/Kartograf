"""
Stitch rasters on one grid and crop to a bbox.

Consumers: assembling chunks of one area request (``transport/chunks.py`` - CZ
exportImage, GUGiK WCS; ADR-034) and caller-provided raster mosaics.
Nodata is propagated to the result - NEVER replaced with 0.
"""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.merge import merge
from rasterio.transform import Affine
from rasterio.windows import Window

from kartograf.core.bbox import BBox
from kartograf.exceptions import ValidationError
from kartograf.messages import Message, message
from kartograf.transform.raster import VRT_TYPES, vrt_xml

# Tolerance in pixels: matching grids and bboxes lying on a grid line
# within floating-point error must neither add a column nor
# split the sources into different grids. Floating-point noise of coordinates
# ~5e5..7e5 m is ~2e-11 px (5 m); real offsets between GUGiK sheets (headers
# with 2-3 decimal places) are >= 2e-3 px - 1e-6 lies 5 orders above the noise and 3
# below
# the smallest real offset.
_GRID_TOL_PX = 1e-6


@dataclass(frozen=True)
class OffGridSource:
    """A source off the reference grid.

    ``dx_px``/``dy_px``: offset of the source's grid lines relative to the
    reference grid lines, in pixels, in the range [-0.5, 0.5).
    """

    path: Path
    dx_px: float
    dy_px: float


@dataclass(frozen=True)
class SourceGrid:
    """Pixel grid of the mosaic sources (``check_source_grid``).

    ``reference``: transform of the reference source - the grid of the MAJORITY of
    sources (a tie is broken by input order). ``off_grid``: sources whose grid
    lines lie farther than ``_GRID_TOL_PX`` from the reference lines; empty = all
    sources on one grid.
    """

    reference: Affine
    off_grid: tuple[OffGridSource, ...]

    def describe_off_grid(self, total: int) -> Message:
        """Describe ``off_grid``: count, largest offset, up to 10 names."""
        worst = max(max(abs(s.dx_px), abs(s.dy_px)) for s in self.off_grid)
        names = ", ".join(s.path.name for s in self.off_grid[:10])
        more = " ..." if len(self.off_grid) > 10 else ""
        return message(
            "transport.off_grid_sources",
            off_grid_count=len(self.off_grid),
            total=total,
            worst=worst,
            names=names,
            more=more,
        )


def _phase_key(value: float, step: float) -> int:
    """Return the bucket of a grid line's phase (in tolerance units).

    Bucket of a grid line's phase (in tolerance units) - for choosing the majority grid;
    a phase just below 1 is the same grid as phase 0.
    """
    p = (value / step) % 1.0
    if p > 1.0 - _GRID_TOL_PX:
        p = 0.0
    return round(p / _GRID_TOL_PX)


def _shift_px(value: float, origin: float, step: float) -> float:
    """Return the offset of the grid line ``value`` from the grid, in pixels.

    Offset of the grid line ``value`` relative to the grid ``origin + k * step`` in
    pixels, in the range [-0.5, 0.5) - wrapping by 1 is done by the modulo.
    """
    return ((value - origin) / step + 0.5) % 1.0 - 0.5


def _source_grid(paths: list[Path], transforms: list[Affine]) -> SourceGrid:
    """``check_source_grid`` on ready-made transforms (without opening files).

    Vertical lines ``x0 + k * rx``, horizontal ``y0 + k * ry`` (``y0`` is the TOP
    edge, ``transform.f``). GUGiK sheets usually lie on one grid, but
    NOT on pixel multiples (1977 5 m sheets from the Hydrograf cache:
    corners at 5k + 2.5 m; 84 1 m sheets live 2026-09-29: k + 0.5 m) -
    hence the grid from transforms. Not always: 5 m sheets of the 2022 campaign near
    Krakow each have a different phase (19 sheets, 19 phases; S5). The majority grid is
    chosen by phase buckets (``_phase_key``), but the membership of EACH source is
    decided by the distance of its lines from the reference lines (``<= _GRID_TOL_PX``,
    with wrapping by 1) - two noise values on either side of a bucket boundary must not
    give a false hard error.
    """
    for path, t in zip(paths, transforms, strict=True):
        if t.b != 0 or t.d != 0:
            raise ValidationError(
                message("transport.rotated_source_grid", name=path.name)
            )
    res_set = {(t.a, -t.e) for t in transforms}
    if len(res_set) > 1:
        raise ValidationError(
            message("transport.source_resolution_mismatch", res_set=sorted(res_set))
        )
    rx, ry = transforms[0].a, -transforms[0].e
    keys = [(_phase_key(t.c, rx), _phase_key(t.f, ry)) for t in transforms]
    majority = Counter(keys).most_common(1)[0][0]
    ref = transforms[keys.index(majority)]
    off_grid = []
    for path, t in zip(paths, transforms, strict=True):
        dx, dy = _shift_px(t.c, ref.c, rx), _shift_px(t.f, ref.f, ry)
        if abs(dx) > _GRID_TOL_PX or abs(dy) > _GRID_TOL_PX:
            off_grid.append(OffGridSource(path, dx, dy))
    return SourceGrid(reference=ref, off_grid=tuple(off_grid))


def check_source_grid(paths: Sequence[Path]) -> SourceGrid:
    """Pixel grid of the sources: reference (majority) + sources off it.

    Detection only, no decisions - callers can inspect ``off_grid`` and
    reproject sources individually if needed. Sources are opened one at a time
    (metadata only). ``ValidationError``: no sources, a rotated grid
    (rotation/skew in the transform), differing resolutions.
    """
    if not paths:
        raise ValidationError(message("transport.check_grid_no_inputs"))
    resolved = [Path(p) for p in paths]
    transforms = []
    for path in resolved:
        with rasterio.open(path) as src:
            transforms.append(src.transform)
    return _source_grid(resolved, transforms)


def _snap_outward(
    bounds: tuple[float, float, float, float], ref: Affine
) -> tuple[float, float, float, float]:
    """Bounds expanded OUTWARD to the reference grid lines (< 1 px)."""
    rx, ry = ref.a, -ref.e
    x0, y0 = ref.c, ref.f
    min_x, min_y, max_x, max_y = bounds
    return (
        x0 + math.floor((min_x - x0) / rx + _GRID_TOL_PX) * rx,
        y0 + math.floor((min_y - y0) / ry + _GRID_TOL_PX) * ry,
        x0 + math.ceil((max_x - x0) / rx - _GRID_TOL_PX) * rx,
        y0 + math.ceil((max_y - y0) / ry - _GRID_TOL_PX) * ry,
    )


def mosaic_and_crop(
    inputs: list[Path],
    bbox: BBox,
    output_path: Path,
    *,
    nodata: float | None = None,
    dst_kwds: dict[str, Any] | None = None,
    dtype: str | None = None,
) -> Path:
    """Stitch the input rasters and crop to bbox; return output_path.

    ``dst_kwds`` overrides the output profile (e.g. driver/CRS when ASC sources
    lack them).

    Sources are opened ONE AT A TIME: metadata is read by a sequential loop (one
    descriptor at a time), while ``merge`` gets PATHS and opens the sources itself one
    at a time, per chunk of the result. A 75 x 75 km cutout is >1200 sheets, and the
    default descriptor limit is 1024 (Linux; macOS 256) - keeping all sources open at
    once ended in "Too many open files" only AFTER a multi-hour download (review max
    2026-08-30, finding 3).

    ``dtype`` (default ``None``): when given, each source is wrapped in a
    single-band 1:1 VRT in ``/vsimem/`` with its own CRS and nodata and the
    requested band type. An integer source before a floating-point source
    would otherwise truncate floating-point values when ``merge`` takes the
    first source's type. Wrapping rejects multiband sources and band types
    outside ``VRT_TYPES``; the default result driver is GTiff, without tiles
    unless explicitly enabled in ``dst_kwds``.

    Without ``dtype`` all sources must share one band type: ``merge`` would take the
    type of the FIRST source (e.g. float heights silently truncated to integers), so
    mixed types end in ``ValidationError`` asking for ``dtype=``.
    """
    if not inputs:
        raise ValidationError(message("transport.mosaic_no_inputs"))

    output_path = Path(output_path)
    paths = [Path(p) for p in inputs]
    wrap = dtype is not None

    res_set: set[tuple[float, float]] = set()
    metas: list[dict[str, Any]] = []
    for path in paths:
        with rasterio.open(path) as src:
            res_set.add(src.res)
            metas.append(
                {
                    "crs": src.crs,
                    "transform": src.transform,
                    "width": src.width,
                    "height": src.height,
                    "count": src.count,
                    "dtype": src.dtypes[0],
                    "nodata": src.nodata,
                }
            )

    crs_set = {str(m["crs"]) for m in metas}
    if len(crs_set) > 1:
        raise ValidationError(
            message("transport.mosaic_crs_mismatch", crs_set=sorted(crs_set))
        )
    if len(res_set) > 1:
        raise ValidationError(
            message("transport.mosaic_resolution_mismatch", res_set=sorted(res_set))
        )
    if dtype is None:
        dtype_set = {m["dtype"] for m in metas}
        if len(dtype_set) > 1:
            raise ValidationError(
                message(
                    "transport.mosaic_band_type_mismatch",
                    dtype_set=", ".join(sorted(dtype_set)),
                )
            )
    if wrap:
        for path, meta in zip(paths, metas, strict=True):
            if meta["count"] != 1:
                raise ValidationError(
                    message(
                        "transport.vrt_single_band_only",
                        name=path.name,
                        band_count=meta["count"],
                    )
                )
            band_type = dtype or meta["dtype"]
            if band_type not in VRT_TYPES:
                raise ValidationError(
                    message(
                        "transport.mosaic_band_type_unsupported",
                        band_type=band_type,
                        name=path.name,
                        vrt_types=sorted(VRT_TYPES),
                    )
                )

    bounds = (bbox.min_x, bbox.min_y, bbox.max_x, bbox.max_y)

    # merge opens the file for writing from dst_path itself (hence mkdir BEFORE
    # the call) and computes the result in chunks per mem_limit; without dst_path
    # the whole raster would load into one array in RAM - a peak of 2.63x
    # the data size, i.e. about 2.4 GB for a 30x30 km catchment at DMR 5G.
    # merge takes the output profile from the FIRST source.
    output_path.parent.mkdir(parents=True, exist_ok=True)
    kwds: dict[str, Any] = {}
    if nodata is not None:
        kwds["nodata"] = nodata
    if dst_kwds:
        kwds.update(dst_kwds)
    if wrap:
        # The first source is a VRT: without this, a result without dst_kwds would
        # be written with the VRT driver ("Writing through VRTSourcedRasterBand
        # is not supported").
        kwds.setdefault("driver", "GTiff")
        # ...and would inherit the VRT tiles min(128, w) x min(128, h) (tiled for
        # a source wider than 128 px): a height < 128 not divisible by 16
        # ended the GTiff write with RasterBlockError. Explicit tiles from dst_kwds
        # win (setdefault).
        kwds.setdefault("tiled", False)

    # VRTs in /vsimem/ hold no descriptors; merge opens each VRT (and its
    # source beneath) one at a time.
    memfiles: list[MemoryFile] = []
    try:
        if wrap:
            sources: list[Any] = []
            for path, meta in zip(paths, metas, strict=True):
                wkt = meta["crs"].to_wkt() if meta["crs"] else None
                xml = vrt_xml(
                    path,
                    meta,
                    crs_wkt=wkt,
                    dtype=dtype or meta["dtype"],
                    # NoDataValue = the source's OWN nodata, not the mosaic's:
                    # SimpleSource copies pixels 1:1, so a different value would
                    # unmask the source's nodata and, in a sheet overlap,
                    # cover valid data of the next source. The RESULT's nodata
                    # is set by merge (the nodata parameter), as without wrapping.
                    nodata=meta["nodata"],
                )
                memfile = MemoryFile(xml.encode(), ext=".vrt")
                memfiles.append(memfile)
                sources.append(memfile.name)
        else:
            sources = paths
        merge(
            sources,
            bounds=bounds,
            nodata=nodata,
            dst_path=str(output_path),
            dst_kwds=kwds or None,
        )
    finally:
        for memfile in memfiles:
            memfile.close()
    return output_path


def coarse_share(path: Path, nodata: float | None = None, cells: int = 5) -> float:
    """Return the share of a raster of heights that repeats a coarser grid.

    A coarser grid served on this one stands in squares of ``cells`` x ``cells`` equal
    cells, each with another value than the next. The place of the squares is that
    where most values change. A square counts when it and its neighbours in the row are
    of one value each and both neighbours differ from it: the squares of a lake have one
    value too, but the same one, and its shore has a neighbour of many. Level squares
    are left out of the share, and so is a square with ``nodata`` in it or beside it.
    """
    coarse = seen = 0
    with rasterio.open(path) as src:
        for row in range(0, src.height, _SQUARE_ROWS * cells):
            rows = min(_SQUARE_ROWS * cells, src.height - row)
            data = src.read(1, window=Window(0, row, src.width, rows))
            top, left = (_square_start(data, axis, cells) for axis in (0, 1))
            down, across = (rows - top) // cells, (src.width - left) // cells
            if down < 1 or across < 3:
                continue
            squares = data[top : top + down * cells, left : left + across * cells]
            squares = squares.reshape(down, cells, across, cells)
            first = squares[:, 0, :, 0]
            single = (squares == squares[:, :1, :, :1]).all(axis=(1, 3))
            known = np.ones(first.shape, dtype=bool)
            if nodata is not None:
                known = (squares != nodata).all(axis=(1, 3))
            known = known[:, :-2] & known[:, 1:-1] & known[:, 2:]
            single = single[:, :-2] & single[:, 1:-1] & single[:, 2:]
            differs = first[:, 1:] != first[:, :-1]
            west, east = differs[:, :-1], differs[:, 1:]
            coarse += int(np.count_nonzero(known & single & west & east))
            seen += int(np.count_nonzero(known & ~(single & ~west & ~east)))
    return coarse / seen if seen else 0.0


# Rows of squares ``coarse_share`` reads at a time.
_SQUARE_ROWS = 100


def _square_start(data: np.ndarray, axis: int, cells: int) -> int:
    """Row (axis 0) or column (axis 1) of the first edge of the squares."""
    changes = np.count_nonzero(np.diff(data, axis=axis), axis=1 - axis)
    return max(range(cells), key=lambda k: int(changes[(k - 1) % cells :: cells].sum()))


def void_gaps(path: Path, nodata: float, limit_m: float = 10.0) -> int:
    """Set the gaps a service filled with 0.0 to ``nodata``, in place; count them.

    0.0 is a height too (the polders of Żuławy), so a cell of 0.0 is a gap only when
    the first other height to its left, right, up and down is over ``limit_m`` wherever
    there is one before nodata or the edge of the raster, and there is one at least. The
    rows are read in strips, down and then up, and the candidates between the two are
    kept as bits.
    """
    found = 0
    kept: list[tuple[Window, np.ndarray, np.ndarray]] = []
    with rasterio.open(path, "r+") as raster:
        rows = max(1, _GAP_STRIP_PX // raster.width)
        windows = [
            Window(0, row, raster.width, min(rows, raster.height - row))
            for row in range(0, raster.height, rows)
        ]
        above = np.full(raster.width, np.nan, dtype=np.float32)
        for window in windows:
            data = _heights(raster, window, nodata)
            up = _last_height(np.vstack([above, data]), 0)
            above = up[-1]
            left = _last_height(data, 1)
            right = _last_height(data[:, ::-1], 1)[:, ::-1]
            low, known = _beside((left, right, up[1:]), limit_m)
            candidate = (data == 0) & ~low
            kept.append((window, np.packbits(candidate), np.packbits(known)))
        below = np.full(raster.width, np.nan, dtype=np.float32)
        for window, candidates, sides in reversed(kept):
            data = _heights(raster, window, nodata)
            down = _last_height(np.vstack([data, below])[::-1], 0)[::-1]
            below = down[0]
            low, known = _beside((down[:-1],), limit_m)
            known |= _bits(sides, data.shape)
            gap = _bits(candidates, data.shape) & ~low & known
            if gap.any():
                found += int(np.count_nonzero(gap))
                values = raster.read(1, window=window)
                values[gap] = nodata
                raster.write(values, 1, window=window)
    return found


# Cells ``void_gaps`` reads at a time.
_GAP_STRIP_PX = 4_000_000


def _heights(raster: Any, window: Window, nodata: float) -> np.ndarray:
    """Return the heights of a window, ``nodata`` as NaN."""
    data: np.ndarray = raster.read(1, window=window).astype(np.float32, copy=False)
    data[data == nodata] = np.nan
    return data


def _last_height(data: np.ndarray, axis: int) -> np.ndarray:
    """Return the last value other than 0.0 up to each cell; NaN for none or nodata."""
    along = np.arange(data.shape[axis], dtype=np.int32)
    index = along[:, None] if axis == 0 else along[None, :]
    last = np.maximum.accumulate(np.where(data != 0, index, 0), axis=axis)
    values = np.take_along_axis(data, last, axis=axis)
    return np.where(values == 0, np.nan, values)


def _beside(
    sides: Sequence[np.ndarray], limit_m: float
) -> tuple[np.ndarray, np.ndarray]:
    """Whether a side has a height up to ``limit_m``, and whether any has a height."""
    low = np.logical_or.reduce([side <= limit_m for side in sides])
    known = np.logical_or.reduce([~np.isnan(side) for side in sides])
    return low, known


def _bits(packed: np.ndarray, shape: tuple[int, ...]) -> np.ndarray:
    """Return the cells ``np.packbits`` packed."""
    count = shape[0] * shape[1]
    return np.unpackbits(packed, count=count).reshape(shape).astype(bool)


def has_valid_pixels(path: Path, nodata: float | None) -> bool:
    """Whether the raster has at least one pixel other than nodata/NaN (early exit)."""
    with rasterio.open(path) as src:
        for _, window in src.block_windows(1):
            data = src.read(1, window=window)
            mask = np.isfinite(data)
            if nodata is not None:
                mask &= data != nodata
            if mask.any():
                return True
    return False
