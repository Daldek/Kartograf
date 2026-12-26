"""Mosaicking tests (kartograf.transport.mosaic) on synthetic rasters."""

import math
import os
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import rasterio
from rasterio.merge import merge as rasterio_merge
from rasterio.transform import from_origin

from kartograf.core.sheet_parser import BBox
from kartograf.exceptions import ValidationError
from kartograf.transport import mosaic
from kartograf.transport.mosaic import (
    check_source_grid,
    coarse_share,
    mosaic_and_crop,
    void_gaps,
)


def _write_tile(
    path: Path,
    origin_x: float,
    origin_y: float,
    value: float,
    size: int = 10,
    res: float = 1.0,
    crs: str = "EPSG:2180",
    nodata: float | None = None,
) -> Path:
    data = np.full((size, size), value, dtype="float32")
    profile = {
        "driver": "GTiff",
        "height": size,
        "width": size,
        "count": 1,
        "dtype": "float32",
        "crs": crs,
        "transform": from_origin(origin_x, origin_y, res, res),
    }
    if nodata is not None:
        profile["nodata"] = nodata
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data, 1)
    return path


def _write_asc(path, xll, yll, ncols=4, nrows=4, cellsize=1.0, value=1.0):
    """Synthetic Arc/Info ASCII Grid (no CRS - like the GUGiK sheets)."""
    header = (
        f"ncols {ncols}\nnrows {nrows}\nxllcorner {xll}\nyllcorner {yll}\n"
        f"cellsize {cellsize}\nNODATA_value -9999\n"
    )
    rows = "\n".join(" ".join(str(value) for _ in range(ncols)) for _ in range(nrows))
    path.write_text(header + rows + "\n", encoding="ascii")
    return path


def _write_lattice_tile(path, col0, row0, cols, rows, *, x0=0.5, y_top=100.5, res=1.0):
    """A tile on a grid with corners at x0 + k*res - like the GUGiK sheets, whose
    corners lie half a pixel from integers (fact 1 of the plan).
    Value = 1000 * global_row + global_column: unambiguous, so any shift of
    the content shows up as a value mismatch."""
    transform = rasterio.transform.from_origin(
        x0 + col0 * res, y_top - row0 * res, res, res
    )
    r, c = np.meshgrid(np.arange(rows) + row0, np.arange(cols) + col0, indexing="ij")
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=rows,
        width=cols,
        count=1,
        dtype="float32",
        crs="EPSG:2180",
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write((1000.0 * r + c).astype("float32"), 1)
    return path


@pytest.fixture
def four_tiles(tmp_path):
    # 2x2 tiles (each 10x10 m, res 1 m): a common corner at (10, 10).
    return [
        _write_tile(tmp_path / "a.tif", 0, 20, 1.0),  # NW
        _write_tile(tmp_path / "b.tif", 10, 20, 2.0),  # NE
        _write_tile(tmp_path / "c.tif", 0, 10, 3.0),  # SW
        _write_tile(tmp_path / "d.tif", 10, 10, 4.0),  # SE
    ]


class TestMosaicAndCrop:
    def test_merge_and_crop_to_bbox(self, four_tiles, tmp_path):
        out = mosaic_and_crop(
            four_tiles,
            BBox(5.0, 5.0, 15.0, 15.0, "EPSG:2180"),
            tmp_path / "out.tif",
        )
        with rasterio.open(out) as src:
            assert src.width == 10 and src.height == 10
            assert src.bounds == pytest.approx((5.0, 5.0, 15.0, 15.0))
            data = src.read(1)
        # The result quadrants come from 4 different tiles.
        assert data[0, 0] == 1.0 and data[0, -1] == 2.0
        assert data[-1, 0] == 3.0 and data[-1, -1] == 4.0

    def test_nodata_propagated_never_zeroed(self, tmp_path):
        tiles = [
            _write_tile(tmp_path / "a.tif", 0, 10, 1.0, nodata=-9999.0),
        ]
        out = mosaic_and_crop(
            tiles,
            BBox(0.0, 0.0, 20.0, 10.0, "EPSG:2180"),
            tmp_path / "out.tif",
            nodata=-9999.0,
        )
        with rasterio.open(out) as src:
            assert src.nodata == -9999.0
            data = src.read(1)
        # Area without coverage (x 10..20) = nodata, NOT 0.
        assert data[0, -1] == -9999.0

    def test_mosaic_passes_dst_path_to_merge(self, four_tiles, tmp_path):
        """merge must write the result itself (in chunks per mem_limit).

        Without dst_path rasterio keeps the whole result in a single array - peak
        RAM 2.63x the data size, i.e. ~2.4 GB for a 30x30 km catchment at
        DMR 5G (A3-4).
        """
        out_path = tmp_path / "out.tif"
        with patch(
            "kartograf.transport.mosaic.merge", wraps=rasterio_merge
        ) as merge_spy:
            mosaic_and_crop(
                four_tiles, BBox(5.0, 5.0, 15.0, 15.0, "EPSG:2180"), out_path
            )
        assert merge_spy.call_args.kwargs["dst_path"] == str(out_path)

    def test_empty_inputs_raise(self, tmp_path):
        with pytest.raises(ValidationError):
            mosaic_and_crop([], BBox(0, 0, 1, 1, "EPSG:2180"), tmp_path / "out.tif")

    def test_crs_mismatch_raises(self, tmp_path):
        tiles = [
            _write_tile(tmp_path / "a.tif", 0, 10, 1.0, crs="EPSG:2180"),
            _write_tile(tmp_path / "b.tif", 10, 10, 2.0, crs="EPSG:2177"),
        ]
        with pytest.raises(ValidationError):
            mosaic_and_crop(
                tiles, BBox(0, 0, 20, 10, "EPSG:2180"), tmp_path / "out.tif"
            )

    def test_resolution_mismatch_raises(self, tmp_path):
        tiles = [
            _write_tile(tmp_path / "a.tif", 0, 10, 1.0, res=1.0),
            _write_tile(tmp_path / "b.tif", 10, 10, 2.0, res=2.0),
        ]
        with pytest.raises(ValidationError):
            mosaic_and_crop(
                tiles, BBox(0, 0, 20, 10, "EPSG:2180"), tmp_path / "out.tif"
            )


def test_dst_kwds_forces_gtiff_and_crs(tmp_path):
    """ASC inputs (AAIGrid, no CRS) -> GTiff result with the CRS set."""
    a = _write_asc(tmp_path / "a.asc", 0, 0)
    b = _write_asc(tmp_path / "b.asc", 4, 0)
    out = tmp_path / "out.tif"

    mosaic_and_crop(
        [a, b],
        BBox(1, 1, 7, 3, "EPSG:2180"),
        out,
        nodata=-9999.0,
        dst_kwds={"driver": "GTiff", "crs": "EPSG:2180"},
    )

    with rasterio.open(out) as ds:
        assert ds.driver == "GTiff"
        assert ds.crs is not None and ds.crs.to_epsg() == 2180
        assert ds.nodata == -9999.0
        assert ds.bounds == (1.0, 1.0, 7.0, 3.0)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc/self/fd")
def test_many_inputs_do_not_exhaust_file_descriptors(tmp_path):
    """Finding 3 of review max: a 75 x 75 km cutout is >1200 sheets, while the
    descriptor limit is 1024 (Linux) / 256 (macOS). The mosaic must not keep
    all sources open at once."""
    import resource

    n = 300
    paths = [
        _write_tile(tmp_path / f"t{i:03d}.tif", 2 * i, 2, float(i), size=2)
        for i in range(n)
    ]
    # warm-up: the first raster open keeps proj.db open for good (+1 fd)
    with rasterio.open(paths[0]) as src:
        _ = src.crs
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    in_use = len(os.listdir("/proc/self/fd"))
    resource.setrlimit(resource.RLIMIT_NOFILE, (in_use + 64, hard))
    try:
        out = mosaic_and_crop(
            paths, BBox(0, 0, 2 * n, 2, "EPSG:2180"), tmp_path / "out.tif"
        )
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))

    with rasterio.open(out) as src:
        data = src.read(1)
    assert data.shape == (2, 2 * n)
    assert data[0, 0] == 0.0
    assert data[0, 2 * n - 1] == float(n - 1)


def test_check_source_grid_tolerates_float_noise(tmp_path):
    """Two tiles differing by 1e-9 px are ONE grid: the phase comparison is
    tolerance-based, not bucket equality (noise on both sides of a bucket
    boundary must not give a false hard error)."""
    a = _write_lattice_tile(tmp_path / "a.tif", 0, 0, 12, 10, x0=0.0)
    b = _write_lattice_tile(tmp_path / "b.tif", 10, 0, 12, 10, x0=1e-9)
    assert check_source_grid([a, b]).off_grid == ()


def test_check_source_grid_wraps_phase_through_one(tmp_path):
    """Phase 0.9999999 and phase 0 are the same grid (wrap-around by 1) -
    also when the reference source has phase 0."""
    a = _write_lattice_tile(tmp_path / "a.tif", 0, 0, 12, 10, x0=0.0)
    b = _write_lattice_tile(tmp_path / "b.tif", 10, 0, 12, 10, x0=-1e-8)
    c = _write_lattice_tile(tmp_path / "c.tif", 20, 0, 12, 10, x0=0.0)
    grid = check_source_grid([a, b, c])
    assert grid.off_grid == ()
    assert grid.reference.c == 0.0


def test_check_source_grid_reports_shift_of_every_off_grid_source(tmp_path):
    """Offsets in [-0,5; 0,5) relative to the MAJORITY grid, on both axes."""
    on1 = _write_lattice_tile(tmp_path / "on1.tif", 0, 0, 12, 10)
    on2 = _write_lattice_tile(tmp_path / "on2.tif", 10, 0, 12, 10)
    west = _write_lattice_tile(tmp_path / "west.tif", 20, 0, 4, 10, x0=0.5 - 0.3)
    south = _write_lattice_tile(tmp_path / "south.tif", 0, 10, 4, 4, y_top=100.5 + 0.4)
    grid = check_source_grid([west, on1, south, on2])
    assert grid.reference.c == 0.5
    shifts = {s.path.name: (s.dx_px, s.dy_px) for s in grid.off_grid}
    assert shifts.keys() == {"west.tif", "south.tif"}
    assert shifts["west.tif"] == pytest.approx((-0.3, 0.0))
    assert shifts["south.tif"] == pytest.approx((0.0, 0.4))
    assert math.isclose(max(max(abs(dx), abs(dy)) for dx, dy in shifts.values()), 0.4)


def test_check_source_grid_rejects_mixed_resolution(tmp_path):
    a = _write_lattice_tile(tmp_path / "a.tif", 0, 0, 12, 10)
    b = _write_lattice_tile(tmp_path / "b.tif", 0, 0, 12, 10, res=0.5)
    with pytest.raises(ValidationError, match="inconsistent source resolutions"):
        check_source_grid([a, b])


def test_check_source_grid_rejects_rotated_source(tmp_path):
    from affine import Affine

    path = tmp_path / "rot.tif"
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=4,
        width=4,
        count=1,
        dtype="float32",
        crs="EPSG:2180",
        transform=Affine(1.0, 0.1, 0.0, 0.1, -1.0, 4.0),
    ) as dst:
        dst.write(np.ones((4, 4), dtype="float32"), 1)
    with pytest.raises(ValidationError, match="rotated source grid"):
        check_source_grid([path])


def _write_asc_text(path, xll, yll, rows, *, cellsize=1.0, nodata_header="-9999"):
    """ASC like GUGiK's: header with `nodata_value -9999` WITHOUT a dot (fact 5)."""
    header = (
        f"ncols {len(rows[0])}\nnrows {len(rows)}\nxllcorner {xll}\n"
        f"yllcorner {yll}\ncellsize {cellsize}\nnodata_value {nodata_header}\n"
    )
    path.write_text(header + "\n".join(" ".join(r) for r in rows) + "\n")
    return path


def test_dtype_float32_keeps_decimals_when_first_source_is_integer(tmp_path):
    """Fact 5: an ASC with integers only is read by GDAL as Int32,
    and merge takes the dtype from the FIRST source - the elevations of other
    sheets would be truncated."""
    a = _write_asc_text(tmp_path / "a.asc", 0.5, 0.5, [["100"] * 4] * 4)
    b = _write_asc_text(tmp_path / "b.asc", 4.5, 0.5, [["100.25"] * 4] * 4)
    with rasterio.open(a) as sa:
        assert sa.dtypes[0] == "int32"  # test sanity check
    out = mosaic_and_crop(
        [a, b],
        BBox(0.5, 0.5, 8.5, 4.5, "EPSG:2180"),
        tmp_path / "o.tif",
        dtype="float32",
    )
    with rasterio.open(out) as src:
        data = src.read(1)
        assert src.dtypes[0] == "float32"
    assert data[0, -1] == pytest.approx(100.25)


def test_mixed_source_dtypes_without_dtype_raises(tmp_path):
    """Without dtype= merge would give the result the FIRST source's type
    (int32 here) and truncate 100.25 - mixed types are an error instead."""
    a = _write_asc_text(tmp_path / "a.asc", 0.5, 0.5, [["100"] * 4] * 4)
    b = _write_asc_text(tmp_path / "b.asc", 4.5, 0.5, [["100.25"] * 4] * 4)
    out = tmp_path / "o.tif"
    with pytest.raises(ValidationError, match="dtype=") as exc:
        mosaic_and_crop([a, b], BBox(0.5, 0.5, 8.5, 4.5, "EPSG:2180"), out)
    assert "float32" in str(exc.value) and "int32" in str(exc.value)
    assert not out.exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc/self/fd")
def test_vrt_wrapping_does_not_exhaust_file_descriptors(tmp_path):
    """Wrapping in VRT must not keep all sources open either."""
    import resource

    n = 300
    paths = [
        _write_tile(tmp_path / f"t{i:03d}.tif", 2 * i, 2, float(i), size=2)
        for i in range(n)
    ]
    with rasterio.open(paths[0]) as src:
        _ = src.crs
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    in_use = len(os.listdir("/proc/self/fd"))
    # correct code needs < 6 descriptors; the GDAL pool
    # (GDAL_MAX_DATASET_POOL_SIZE, 100 by default) would mask "all VRTs at once"
    # with headroom > ~110 (P-05, measured in pre-flight 2026-09-28: the mutation
    # passes at 160, fails at 64)
    resource.setrlimit(resource.RLIMIT_NOFILE, (in_use + 64, hard))
    try:
        out = mosaic_and_crop(
            paths,
            BBox(0, 0, 2 * n, 2, "EPSG:2180"),
            tmp_path / "out.tif",
            dtype="float32",
        )
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
    with rasterio.open(out) as src:
        assert src.read(1)[0, 2 * n - 1] == float(n - 1)


def test_wrapping_rejects_multiband_source(tmp_path):
    """VRT wraps only band 1 - a multi-band source is an error, not a silent
    loss of the remaining bands."""
    path = tmp_path / "rgb.tif"
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=4,
        width=4,
        count=2,
        dtype="float32",
        crs="EPSG:2180",
        transform=from_origin(0, 4, 1, 1),
    ) as dst:
        dst.write(np.ones((2, 4, 4), dtype="float32"))
    with pytest.raises(ValidationError, match="bands"):
        mosaic_and_crop(
            [path], BBox(0, 0, 4, 4, "EPSG:2180"), tmp_path / "o.tif", dtype="float32"
        )


def test_wrapping_rejects_type_without_vrt_name(tmp_path):
    """A type outside the VRT type map: ValidationError, not KeyError."""
    source_dtype, dtype = "float32", "float16"
    path = tmp_path / "t.tif"
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=4,
        width=4,
        count=1,
        dtype=source_dtype,
        crs="EPSG:2180",
        transform=from_origin(0, 4, 1, 1),
    ) as dst:
        dst.write(np.ones((1, 4, 4), dtype=source_dtype))
    with rasterio.open(path) as src:
        assert src.dtypes[0] == source_dtype  # test sanity check
    with pytest.raises(ValidationError, match="band type"):
        mosaic_and_crop(
            [path],
            BBox(0, 0, 4, 4, "EPSG:2180"),
            tmp_path / "o.tif",
            dtype=dtype,
        )


def test_wrapping_keeps_each_source_own_nodata(tmp_path):
    """VRT is a 1:1 view - NoDataValue = the SOURCE nodata, not the mosaic's.

    SimpleSource copies pixels literally: with a mosaic nodata different from
    the source nodata, -9999 of the first sheet would no longer be masked and in
    the overlap (neighbouring GUGiK sheets overlap, fact 1) would cover valid
    data of the second. Wrapping must not change the result relative to a mosaic
    without wrapping.
    """
    a = _write_asc_text(
        tmp_path / "a.asc", 0.5, 0.5, [["1.5", "1.5", "-9999", "-9999"]] * 4
    )
    b = _write_asc_text(tmp_path / "b.asc", 2.5, 0.5, [["2.5"] * 4] * 4)
    bbox = BBox(0.5, 0.5, 6.5, 4.5, "EPSG:2180")
    kwargs = {"nodata": -32768.0, "dst_kwds": {"driver": "GTiff"}}
    plain = mosaic_and_crop([a, b], bbox, tmp_path / "p.tif", **kwargs)
    wrapped = mosaic_and_crop(
        [a, b], bbox, tmp_path / "w.tif", dtype="float32", **kwargs
    )
    with rasterio.open(plain) as p, rasterio.open(wrapped) as w:
        expected = p.read(1)
        data = w.read(1)
        assert w.nodata == -32768.0  # the RESULT nodata is still set by merge
    assert expected[0].tolist() == [1.5, 1.5, 2.5, 2.5, 2.5, 2.5]
    np.testing.assert_array_equal(data, expected)


@pytest.mark.parametrize(("cols", "rows"), [(200, 100), (460, 50)])
def test_wrapping_writes_short_wide_first_source(tmp_path, cols, rows):
    """The ``merge`` result profile is taken from the FIRST source, i.e. the VRT:
    blocks of min(128, width) x min(128, height), tiled for a source wider than
    128 px. A height < 128 not divisible by 16 ended the GTiff write with
    ``RasterBlockError`` - e.g. a sheet cut at a border or coast (we do not know
    the shapes of 1 m and border sheets offline)."""
    a = _write_asc_text(tmp_path / "a.asc", 0.5, 0.5, [["1.5"] * cols] * rows)
    out = mosaic_and_crop(
        [a],
        BBox(0.5, 0.5, cols + 0.5, rows + 0.5, "EPSG:2180"),
        tmp_path / "o.tif",
        nodata=-9999.0,
        dtype="float32",
    )
    with rasterio.open(out) as src:
        assert src.shape == (rows, cols)
        assert (src.read(1) == 1.5).all()


def test_wrapping_keeps_explicit_tiling_from_dst_kwds(tmp_path):
    """Default write without tiles keeps the caller's explicit tiles."""
    a = _write_asc_text(tmp_path / "a.asc", 0.5, 0.5, [["1.5"] * 200] * 100)
    out = mosaic_and_crop(
        [a],
        BBox(0.5, 0.5, 200.5, 100.5, "EPSG:2180"),
        tmp_path / "o.tif",
        dst_kwds={"tiled": True, "blockxsize": 512, "blockysize": 512},
        dtype="float32",
    )
    with rasterio.open(out) as src:
        assert src.block_shapes == [(512, 512)]


@pytest.mark.parametrize(
    ("value", "nodata", "expected"),
    [
        (-9999.0, -9999.0, False),
        (np.nan, -9999.0, False),
        (np.nan, np.nan, False),
        (np.inf, None, False),
        (np.nan, None, False),
        (0.0, None, True),
        (-9999.0, None, True),
    ],
)
def test_has_valid_pixels_distinguishes_nodata_and_nonfinite(
    tmp_path, value, nodata, expected
):
    from kartograf.transport.mosaic import has_valid_pixels

    path = _write_tile(tmp_path / "data.tif", 0, 32, value, size=32, nodata=nodata)
    assert has_valid_pixels(path, nodata) is expected


def test_has_valid_pixels_finds_only_valid_pixel_in_last_block(tmp_path):
    from kartograf.transport.mosaic import has_valid_pixels

    path = tmp_path / "last-block.tif"
    data = np.full((32, 32), -9999.0, dtype="float32")
    data[0, 0] = np.nan
    data[-1, -1] = 0.0
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        count=1,
        width=32,
        height=32,
        dtype="float32",
        crs="EPSG:2180",
        transform=from_origin(0, 32, 1, 1),
        nodata=-9999.0,
        tiled=True,
        blockxsize=16,
        blockysize=16,
    ) as dst:
        dst.write(data, 1)
    assert has_valid_pixels(path, -9999.0) is True


def _write_heights(path, values):
    height, width = values.shape
    with rasterio.open(
        path, "w", driver="GTiff", width=width, height=height, count=1,
        dtype="float32", nodata=-9999.0, transform=from_origin(0.5, 99.5, 1, 1),
    ) as target:  # fmt: skip
        target.write(values.astype("float32"), 1)
    return path


@pytest.mark.parametrize("rows", [1, 3, 100])
def test_void_gaps_takes_zeros_between_high_ground_alone(tmp_path, monkeypatch, rows):
    """A slanted seam and a hole go; zeros by low ground or by nothing stay."""
    values = np.full((12, 16), 262.0)
    for row in range(12):  # two cells wide, a step to the east every four rows
        values[row, 3 + row // 4 : 5 + row // 4] = 0.0
    values[2:5, 12:15] = 0.0  # a hole
    values[7:11, 9:15] = 0.0  # a hollow with one low neighbour in each of its rows
    values[7:11, 15] = 0.4
    values[0, 8] = -9999.0
    monkeypatch.setattr(mosaic, "_GAP_STRIP_PX", rows * 16)
    path = _write_heights(tmp_path / "heights.tif", values)

    assert void_gaps(path, -9999.0) == 24 + 9

    expected = np.where(values == 0.0, -9999.0, values)
    expected[7:11, 9:15] = 0.0
    with rasterio.open(path) as source:
        np.testing.assert_array_equal(source.read(1), expected.astype("float32"))
    only_zeros = _write_heights(tmp_path / "zeros.tif", np.zeros((4, 4)))
    assert void_gaps(only_zeros, -9999.0) == 0


def test_coarse_share_tells_a_repeated_grid_from_lakes_and_finer_heights(tmp_path):
    rows, cols = np.mgrid[0:60, 0:80]
    fine = 100 + rows / 7 + cols / 9
    squares = 100 + (rows + 2) // 5 + (cols + 3) // 5 / 100
    lakes = np.where(cols < 30, 98.5, np.where(cols < 60, 97.0, fine))
    half = np.where(cols < 40, squares, fine)

    def share(values):
        return coarse_share(_write_heights(tmp_path / "a.tif", values), -9999.0)

    assert share(squares) == 1.0
    assert share(fine) == share(lakes) == share(np.full((60, 80), 5.0)) == 0.0
    assert 0.3 < share(half) < 0.5


def test_nodata_does_not_dilute_the_coarse_share(tmp_path):
    rows, cols = np.mgrid[0:60, 0:300]
    squares = 100 + rows // 5 + cols // 5 / 100
    masked = np.where(cols < 60, squares, -9999.0)

    path = _write_heights(tmp_path / "a.tif", masked)

    assert coarse_share(path, -9999.0) == 1.0
