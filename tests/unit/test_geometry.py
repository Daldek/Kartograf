"""
Unit tests for kartograf.core.geometry module.

Tests for reading SHP/GPKG geometry files, GPKG envelope parsing,
CRS transformation, and sheet lookup from geometry.
"""

import json
import math
import sqlite3
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pyogrio.raw
import pytest
import shapely
import shapely.affinity
from pyproj import CRS, Transformer

from kartograf.core import pl2000_zones
from kartograf.core.bbox import BBox
from kartograf.core.coverage import normalize_convex, polygon_area, rectangle
from kartograf.core.geometry import (
    _parse_gpkg_envelope,
    find_sheets_for_geometry,
    get_overall_bbox,
    read_feature_areas,
    read_feature_bboxes,
    read_source_crs,
    resolve_layer,
)
from kartograf.core.sheet_parser import (
    SheetParser,
    find_sheets_for_bbox,
    frames_meeting,
    shape_parts,
)
from kartograf.exceptions import NotFoundError, ValidationError  # noqa: I001


@pytest.mark.parametrize("name", ["none.shp", "none.gpkg", "none.geojson"])
@pytest.mark.parametrize(
    "read",
    [
        get_overall_bbox,
        read_feature_areas,
        read_source_crs,
        lambda path: find_sheets_for_geometry(path, "1:10000", sheet_system="1992"),
    ],
    ids=["bbox", "areas", "crs", "sheets"],
)
def test_a_file_that_does_not_exist_is_not_found_and_not_made(tmp_path, read, name):
    path = tmp_path / name

    with pytest.raises(NotFoundError) as caught:
        read(path)

    assert (caught.value.reason, caught.value.path) == ("path_missing", path)
    assert not list(tmp_path.iterdir())


# =========================================================================
# Fixtures — SHP
# =========================================================================


def _bbox_contains(bbox, x: float, y: float) -> bool:
    """True when the point (x, y) lies in the ``bbox`` envelope (edges included)."""
    return bbox.min_x <= x <= bbox.max_x and bbox.min_y <= y <= bbox.max_y


def _write_prj(path: Path, epsg: int = 2180):
    """Write a .prj file for the given EPSG code."""
    from pyproj import CRS

    crs = CRS.from_epsg(epsg)
    path.write_text(crs.to_wkt(), encoding="utf-8")


@pytest.fixture
def shp_epsg2180(tmp_path):
    """Create a shapefile with 2 polygon features in EPSG:2180."""
    import shapefile

    shp_path = tmp_path / "test_2180.shp"
    with shapefile.Writer(str(shp_path)) as w:
        w.field("name", "C", 40)
        # Feature 1: small polygon near Krakow
        w.poly(
            [
                [
                    (420000, 230000),
                    (421000, 230000),
                    (421000, 231000),
                    (420000, 231000),
                    (420000, 230000),
                ]
            ]
        )
        w.record("area1")
        # Feature 2: small polygon offset (different location)
        w.poly(
            [
                [
                    (500000, 300000),
                    (501000, 300000),
                    (501000, 301000),
                    (500000, 301000),
                    (500000, 300000),
                ]
            ]
        )
        w.record("area2")

    _write_prj(shp_path.with_suffix(".prj"), 2180)
    return shp_path


@pytest.fixture
def shp_epsg4326(tmp_path):
    """Create a shapefile with a polygon feature in EPSG:4326."""
    import shapefile

    shp_path = tmp_path / "test_4326.shp"
    with shapefile.Writer(str(shp_path)) as w:
        w.field("name", "C", 40)
        # Polygon in WGS84 (lon, lat) near Krakow
        w.poly(
            [
                [
                    (19.93, 50.05),
                    (19.95, 50.05),
                    (19.95, 50.07),
                    (19.93, 50.07),
                    (19.93, 50.05),
                ]
            ]
        )
        w.record("area_wgs84")

    _write_prj(shp_path.with_suffix(".prj"), 4326)
    return shp_path


@pytest.fixture
def shp_no_prj(tmp_path):
    """Create a shapefile without a .prj file."""
    import shapefile

    shp_path = tmp_path / "no_prj.shp"
    with shapefile.Writer(str(shp_path)) as w:
        w.field("name", "C", 40)
        w.poly(
            [
                [
                    (420000, 230000),
                    (421000, 230000),
                    (421000, 231000),
                    (420000, 231000),
                    (420000, 230000),
                ]
            ]
        )
        w.record("area1")

    # Explicitly remove .prj if it was auto-created
    prj = shp_path.with_suffix(".prj")
    if prj.exists():
        prj.unlink()
    return shp_path


@pytest.fixture
def shp_with_null(tmp_path):
    """Create a shapefile with a NULL geometry feature."""
    import shapefile

    shp_path = tmp_path / "with_null.shp"
    with shapefile.Writer(str(shp_path)) as w:
        w.field("name", "C", 40)
        # Normal polygon
        w.poly(
            [
                [
                    (420000, 230000),
                    (421000, 230000),
                    (421000, 231000),
                    (420000, 231000),
                    (420000, 230000),
                ]
            ]
        )
        w.record("area1")
        # NULL shape
        w.null()
        w.record("null_area")

    _write_prj(shp_path.with_suffix(".prj"), 2180)
    return shp_path


@pytest.fixture
def shp_points_epsg2180(tmp_path):
    """Create a shapefile with 2 POINT features in EPSG:2180."""
    import shapefile

    shp_path = tmp_path / "points_2180.shp"
    with shapefile.Writer(str(shp_path), shapeType=shapefile.POINT) as w:
        w.field("name", "C", 40)
        # Point 1: Warsaw (hydrological cross-section)
        w.point(637000, 487000)
        w.record("point1")
        # Point 2: another 1:10000 sheet
        w.point(605000, 495000)
        w.record("point2")

    _write_prj(shp_path.with_suffix(".prj"), 2180)
    return shp_path


@pytest.fixture
def shp_pointz_epsg2180(tmp_path):
    """Create a shapefile with a single POINTZ feature in EPSG:2180."""
    import shapefile

    shp_path = tmp_path / "pointz_2180.shp"
    with shapefile.Writer(str(shp_path), shapeType=shapefile.POINTZ) as w:
        w.field("name", "C", 40)
        w.pointz(637000, 487000, 110.5)
        w.record("outlet")

    _write_prj(shp_path.with_suffix(".prj"), 2180)
    return shp_path


# =========================================================================
# Fixtures — GPKG
# =========================================================================


def _make_gpkg_blob(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    srs_id: int = 2180,
    envelope_type: int = 1,
    byte_order: int = 1,
    wkb_type: int = 1,
    empty: bool = False,
) -> bytes:
    """Create a minimal GeoPackage binary geometry blob (WKB POINT by default)."""
    flags = (envelope_type << 1) | byte_order
    if empty:
        # Bit 4 = "empty geometry" per the GeoPackage specification; GDAL then
        # writes an empty POINT as WKB with NaN.
        flags |= 1 << 4
        min_x = min_y = float("nan")
    endian = "<" if byte_order == 1 else ">"

    header = b"GP"  # magic
    header += struct.pack("B", 0)  # version
    header += struct.pack("B", flags)  # flags
    header += struct.pack(f"{endian}i", srs_id)  # SRS ID

    if envelope_type > 0:
        # Envelope: minx, maxx, miny, maxy
        header += struct.pack(f"{endian}4d", min_x, max_x, min_y, max_y)

    # Add minimal WKB point after envelope (for completeness)
    header += struct.pack(f"{endian}Bi2d", byte_order, wkb_type, min_x, min_y)

    return header


@pytest.fixture
def gpkg_epsg2180(tmp_path):
    """Create a minimal GPKG with 2 polygon features in EPSG:2180."""
    from pyproj import CRS

    gpkg_path = tmp_path / "test_2180.gpkg"
    conn = sqlite3.connect(str(gpkg_path))

    crs = CRS.from_epsg(2180)
    wkt = crs.to_wkt()

    # Create GeoPackage metadata tables
    conn.execute(
        "CREATE TABLE gpkg_spatial_ref_sys ("
        "srs_name TEXT, srs_id INTEGER PRIMARY KEY, "
        "organization TEXT, organization_coordsys_id INTEGER, "
        "definition TEXT, description TEXT)"
    )
    conn.execute(
        "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)",
        ("EPSG:2180", 2180, "EPSG", 2180, wkt, "PL-1992"),
    )

    conn.execute(
        "CREATE TABLE gpkg_contents ("
        "table_name TEXT PRIMARY KEY, data_type TEXT, "
        "identifier TEXT, description TEXT, "
        "last_change TEXT, min_x REAL, min_y REAL, max_x REAL, max_y REAL, "
        "srs_id INTEGER)"
    )
    conn.execute(
        "INSERT INTO gpkg_contents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "features",
            "features",
            "features",
            "",
            "",
            420000,
            230000,
            501000,
            301000,
            2180,
        ),
    )

    conn.execute(
        "CREATE TABLE gpkg_geometry_columns ("
        "table_name TEXT, column_name TEXT, "
        "geometry_type_name TEXT, srs_id INTEGER, z INTEGER, m INTEGER)"
    )
    conn.execute(
        "INSERT INTO gpkg_geometry_columns VALUES (?, ?, ?, ?, ?, ?)",
        ("features", "geom", "POLYGON", 2180, 0, 0),
    )

    # Create feature table with geometry blobs
    conn.execute(
        "CREATE TABLE features (fid INTEGER PRIMARY KEY, name TEXT, geom BLOB)"
    )

    blob1 = _make_gpkg_blob(420000, 230000, 421000, 231000)
    blob2 = _make_gpkg_blob(500000, 300000, 501000, 301000)

    conn.execute("INSERT INTO features (name, geom) VALUES (?, ?)", ("area1", blob1))
    conn.execute("INSERT INTO features (name, geom) VALUES (?, ?)", ("area2", blob2))

    conn.commit()
    conn.close()
    return gpkg_path


@pytest.fixture
def gpkg_multi_layer(tmp_path):
    """Create a GPKG with two feature layers."""
    from pyproj import CRS

    gpkg_path = tmp_path / "multi_layer.gpkg"
    conn = sqlite3.connect(str(gpkg_path))

    crs = CRS.from_epsg(2180)
    wkt = crs.to_wkt()

    conn.execute(
        "CREATE TABLE gpkg_spatial_ref_sys ("
        "srs_name TEXT, srs_id INTEGER PRIMARY KEY, "
        "organization TEXT, organization_coordsys_id INTEGER, "
        "definition TEXT, description TEXT)"
    )
    conn.execute(
        "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)",
        ("EPSG:2180", 2180, "EPSG", 2180, wkt, "PL-1992"),
    )

    conn.execute(
        "CREATE TABLE gpkg_contents ("
        "table_name TEXT PRIMARY KEY, data_type TEXT, "
        "identifier TEXT, description TEXT, "
        "last_change TEXT, min_x REAL, min_y REAL, max_x REAL, max_y REAL, "
        "srs_id INTEGER)"
    )
    conn.execute(
        "INSERT INTO gpkg_contents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "layer_a",
            "features",
            "layer_a",
            "",
            "",
            420000,
            230000,
            421000,
            231000,
            2180,
        ),
    )
    conn.execute(
        "INSERT INTO gpkg_contents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "layer_b",
            "features",
            "layer_b",
            "",
            "",
            500000,
            300000,
            501000,
            301000,
            2180,
        ),
    )

    conn.execute(
        "CREATE TABLE gpkg_geometry_columns ("
        "table_name TEXT, column_name TEXT, "
        "geometry_type_name TEXT, srs_id INTEGER, z INTEGER, m INTEGER)"
    )
    conn.execute(
        "INSERT INTO gpkg_geometry_columns VALUES (?, ?, ?, ?, ?, ?)",
        ("layer_a", "geom", "POLYGON", 2180, 0, 0),
    )
    conn.execute(
        "INSERT INTO gpkg_geometry_columns VALUES (?, ?, ?, ?, ?, ?)",
        ("layer_b", "geom", "POLYGON", 2180, 0, 0),
    )

    conn.execute("CREATE TABLE layer_a (fid INTEGER PRIMARY KEY, name TEXT, geom BLOB)")
    conn.execute("CREATE TABLE layer_b (fid INTEGER PRIMARY KEY, name TEXT, geom BLOB)")

    blob_a = _make_gpkg_blob(420000, 230000, 421000, 231000)
    blob_b = _make_gpkg_blob(500000, 300000, 501000, 301000)

    conn.execute("INSERT INTO layer_a (name, geom) VALUES (?, ?)", ("a1", blob_a))
    conn.execute("INSERT INTO layer_b (name, geom) VALUES (?, ?)", ("b1", blob_b))

    conn.commit()
    conn.close()
    return gpkg_path


@pytest.fixture
def gpkg_no_envelope(tmp_path):
    """Create a GPKG with envelope_type=0 (no envelope in blob)."""
    from pyproj import CRS

    gpkg_path = tmp_path / "no_env.gpkg"
    conn = sqlite3.connect(str(gpkg_path))

    crs = CRS.from_epsg(2180)
    wkt = crs.to_wkt()

    conn.execute(
        "CREATE TABLE gpkg_spatial_ref_sys ("
        "srs_name TEXT, srs_id INTEGER PRIMARY KEY, "
        "organization TEXT, organization_coordsys_id INTEGER, "
        "definition TEXT, description TEXT)"
    )
    conn.execute(
        "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)",
        ("EPSG:2180", 2180, "EPSG", 2180, wkt, "PL-1992"),
    )

    conn.execute(
        "CREATE TABLE gpkg_contents ("
        "table_name TEXT PRIMARY KEY, data_type TEXT, "
        "identifier TEXT, description TEXT, "
        "last_change TEXT, min_x REAL, min_y REAL, max_x REAL, max_y REAL, "
        "srs_id INTEGER)"
    )
    conn.execute(
        "INSERT INTO gpkg_contents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("features", "features", "features", "", "", 0, 0, 0, 0, 2180),
    )

    conn.execute(
        "CREATE TABLE gpkg_geometry_columns ("
        "table_name TEXT, column_name TEXT, "
        "geometry_type_name TEXT, srs_id INTEGER, z INTEGER, m INTEGER)"
    )
    conn.execute(
        "INSERT INTO gpkg_geometry_columns VALUES (?, ?, ?, ?, ?, ?)",
        ("features", "geom", "POLYGON", 2180, 0, 0),
    )

    conn.execute(
        "CREATE TABLE features (fid INTEGER PRIMARY KEY, name TEXT, geom BLOB)"
    )

    # Blob with envelope_type=0
    blob = _make_gpkg_blob(420000, 230000, 421000, 231000, envelope_type=0)
    conn.execute("INSERT INTO features (name, geom) VALUES (?, ?)", ("no_env", blob))

    conn.commit()
    conn.close()
    return gpkg_path


def _build_gpkg(gpkg_path: Path, blobs: list[bytes], geometry_type: str = "POLYGON"):
    """Build a minimal EPSG:2180 GeoPackage holding the given geometry blobs."""
    from pyproj import CRS

    conn = sqlite3.connect(str(gpkg_path))
    wkt = CRS.from_epsg(2180).to_wkt()

    conn.execute(
        "CREATE TABLE gpkg_spatial_ref_sys ("
        "srs_name TEXT, srs_id INTEGER PRIMARY KEY, "
        "organization TEXT, organization_coordsys_id INTEGER, "
        "definition TEXT, description TEXT)"
    )
    conn.execute(
        "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)",
        ("EPSG:2180", 2180, "EPSG", 2180, wkt, "PL-1992"),
    )

    conn.execute(
        "CREATE TABLE gpkg_contents ("
        "table_name TEXT PRIMARY KEY, data_type TEXT, "
        "identifier TEXT, description TEXT, "
        "last_change TEXT, min_x REAL, min_y REAL, max_x REAL, max_y REAL, "
        "srs_id INTEGER)"
    )
    conn.execute(
        "INSERT INTO gpkg_contents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("features", "features", "features", "", "", 0, 0, 0, 0, 2180),
    )

    conn.execute(
        "CREATE TABLE gpkg_geometry_columns ("
        "table_name TEXT, column_name TEXT, "
        "geometry_type_name TEXT, srs_id INTEGER, z INTEGER, m INTEGER)"
    )
    conn.execute(
        "INSERT INTO gpkg_geometry_columns VALUES (?, ?, ?, ?, ?, ?)",
        ("features", "geom", geometry_type, 2180, 0, 0),
    )

    conn.execute(
        "CREATE TABLE features (fid INTEGER PRIMARY KEY, name TEXT, geom BLOB)"
    )
    for i, blob in enumerate(blobs):
        conn.execute("INSERT INTO features (name, geom) VALUES (?, ?)", (f"f{i}", blob))

    conn.commit()
    conn.close()
    return gpkg_path


@pytest.fixture
def gpkg_no_envelope_polygon(tmp_path):
    """GPKG with envelope_type=0 and a non-point geometry (WKB POLYGON)."""
    blob = _make_gpkg_blob(420000, 230000, 421000, 231000, envelope_type=0, wkb_type=3)
    return _build_gpkg(tmp_path / "no_env_poly.gpkg", [blob])


@pytest.fixture
def gpkg_empty_and_point(tmp_path):
    """GPKG (envelope_type=0) with an empty geometry and a real point."""
    empty_blob = _make_gpkg_blob(0, 0, 0, 0, envelope_type=0, empty=True)
    point_blob = _make_gpkg_blob(420000, 230000, 420000, 230000, envelope_type=0)
    return _build_gpkg(
        tmp_path / "empty_and_point.gpkg",
        [empty_blob, point_blob],
        geometry_type="POINT",
    )


@pytest.fixture
def gpkg_no_features_geom(tmp_path):
    """A GPKG with a feature layer but without any row."""
    return _build_gpkg(tmp_path / "empty_layer.gpkg", [])


@pytest.fixture
def gpkg_no_features(tmp_path):
    """Create a GPKG with no feature tables."""
    gpkg_path = tmp_path / "no_features.gpkg"
    conn = sqlite3.connect(str(gpkg_path))

    conn.execute(
        "CREATE TABLE gpkg_spatial_ref_sys ("
        "srs_name TEXT, srs_id INTEGER PRIMARY KEY, "
        "organization TEXT, organization_coordsys_id INTEGER, "
        "definition TEXT, description TEXT)"
    )

    conn.execute(
        "CREATE TABLE gpkg_contents ("
        "table_name TEXT PRIMARY KEY, data_type TEXT, "
        "identifier TEXT, description TEXT, "
        "last_change TEXT, min_x REAL, min_y REAL, max_x REAL, max_y REAL, "
        "srs_id INTEGER)"
    )

    conn.commit()
    conn.close()
    return gpkg_path


# =========================================================================
# Tests — _parse_gpkg_envelope
# =========================================================================


class TestParseGpkgEnvelope:
    """Tests for GPKG binary envelope parsing."""

    def test_valid_2d_envelope_little_endian(self):
        """Parse valid 2D envelope with little-endian byte order."""
        blob = _make_gpkg_blob(100.0, 200.0, 300.0, 400.0, byte_order=1)
        result = _parse_gpkg_envelope(blob)
        assert result is not None
        min_x, min_y, max_x, max_y = result
        assert min_x == pytest.approx(100.0)
        assert min_y == pytest.approx(200.0)
        assert max_x == pytest.approx(300.0)
        assert max_y == pytest.approx(400.0)

    def test_valid_2d_envelope_big_endian(self):
        """Parse valid 2D envelope with big-endian byte order."""
        blob = _make_gpkg_blob(100.0, 200.0, 300.0, 400.0, byte_order=0)
        result = _parse_gpkg_envelope(blob)
        assert result is not None
        min_x, min_y, max_x, max_y = result
        assert min_x == pytest.approx(100.0)
        assert min_y == pytest.approx(200.0)
        assert max_x == pytest.approx(300.0)
        assert max_y == pytest.approx(400.0)

    def test_no_envelope_point_read_from_wkb(self):
        """Envelope type 0 + WKB POINT: coordinates come from the WKB itself."""
        blob = _make_gpkg_blob(100.0, 200.0, 300.0, 400.0, envelope_type=0)
        result = _parse_gpkg_envelope(blob)
        assert result == (100.0, 200.0, 100.0, 200.0)

    def test_no_envelope_pointz_ewkb_flag(self):
        """Envelope type 0 + EWKB POINT Z (0x80000000 flag) is read as a point."""
        header = b"GP" + struct.pack("B", 0) + struct.pack("B", 1)
        header += struct.pack("<i", 2180)
        blob = header + struct.pack("<BI2d", 1, 0x80000001, 5.0, 6.0)
        blob += struct.pack("<d", 123.0)  # Z

        assert _parse_gpkg_envelope(blob) == (5.0, 6.0, 5.0, 6.0)

    def test_no_envelope_non_point_raises(self):
        """Envelope type 0 + non-point WKB raises ValidationError."""
        blob = _make_gpkg_blob(100.0, 200.0, 300.0, 400.0, envelope_type=0, wkb_type=3)
        with pytest.raises(ValidationError, match="envelope"):
            _parse_gpkg_envelope(blob)

    def test_invalid_byte_order_of_a_point_raises(self):
        """Read as big-endian it gave coordinates of nothing."""
        header = b"GP" + struct.pack("<BBi", 0, 1, 2180)

        with pytest.raises(ValidationError, match="byte order 7"):
            _parse_gpkg_envelope(header + struct.pack("<BI2d", 7, 1, 5.0, 6.0))

    def test_empty_geometry_flag_returns_none(self):
        """Empty geometry (flags bit 4) is skipped, not read as a NaN point."""
        blob = _make_gpkg_blob(0, 0, 0, 0, envelope_type=0, empty=True)
        assert _parse_gpkg_envelope(blob) is None

    def test_no_envelope_ewkb_with_srid_skips_srid_field(self):
        """EWKB SRID flag (0x20000000) inserts 4 bytes before the coordinates."""
        header = b"GP" + struct.pack("B", 0) + struct.pack("B", 1)
        header += struct.pack("<i", 2180)
        blob = header + struct.pack("<BIi2d", 1, 0x20000001, 2180, 5.0, 6.0)

        assert _parse_gpkg_envelope(blob) == (5.0, 6.0, 5.0, 6.0)

    def test_no_envelope_truncated_srid_wkb_returns_none(self):
        """EWKB with SRID but truncated coordinates returns None."""
        header = b"GP" + struct.pack("B", 0) + struct.pack("B", 1)
        header += struct.pack("<i", 2180)
        blob = header + struct.pack("<BIid", 1, 0x20000001, 2180, 5.0)

        assert _parse_gpkg_envelope(blob) is None

    def test_no_envelope_truncated_wkb_returns_none(self):
        """Envelope type 0 with a truncated WKB returns None."""
        header = b"GP" + struct.pack("B", 0) + struct.pack("B", 1)
        header += struct.pack("<i", 2180)
        assert _parse_gpkg_envelope(header + b"\x01\x01\x00") is None

    def test_empty_blob(self):
        """Empty blob returns None."""
        assert _parse_gpkg_envelope(b"") is None
        assert _parse_gpkg_envelope(b"GP") is None

    def test_none_blob(self):
        """None blob returns None."""
        assert _parse_gpkg_envelope(None) is None

    def test_invalid_magic(self):
        """Invalid magic bytes return None."""
        blob = b"XX\x00\x02" + b"\x00" * 36
        assert _parse_gpkg_envelope(blob) is None

    def test_short_blob(self):
        """Blob too short for envelope returns None."""
        # Has envelope type but not enough bytes
        blob = b"GP\x00\x02" + b"\x00" * 10
        assert _parse_gpkg_envelope(blob) is None


# =========================================================================
# Tests — SHP reading
# =========================================================================


class TestReadShpBboxes:
    """Tests for reading bounding boxes from shapefiles."""

    def test_two_features(self, shp_epsg2180):
        """Two polygon features produce two bboxes in EPSG:2180."""
        bboxes = read_feature_bboxes(shp_epsg2180, target_crs="EPSG:2180")
        assert len(bboxes) == 2

        # Feature 1
        assert bboxes[0].min_x == pytest.approx(420000, abs=1)
        assert bboxes[0].min_y == pytest.approx(230000, abs=1)
        assert bboxes[0].max_x == pytest.approx(421000, abs=1)
        assert bboxes[0].max_y == pytest.approx(231000, abs=1)
        assert bboxes[0].crs == "EPSG:2180"

    def test_null_geometry_skipped(self, shp_with_null):
        """NULL geometry features are skipped."""
        bboxes = read_feature_bboxes(shp_with_null, target_crs="EPSG:2180")
        assert len(bboxes) == 1  # Only the non-null feature

    def test_crs_transformation(self, shp_epsg4326):
        """Features in EPSG:4326 are transformed to EPSG:2180."""
        bboxes = read_feature_bboxes(shp_epsg4326, target_crs="EPSG:2180")
        assert len(bboxes) == 1

        # Should be in PL-1992 coordinate range
        assert 100_000 < bboxes[0].min_x < 900_000
        assert 100_000 < bboxes[0].min_y < 900_000
        assert bboxes[0].crs == "EPSG:2180"

    def test_missing_prj_raises_error(self, shp_no_prj):
        """Brak pliku .prj file raises ValidationError."""
        with pytest.raises(ValidationError, match=".prj file of"):
            read_feature_bboxes(shp_no_prj, target_crs="EPSG:2180")

    def test_point_shapes_yield_degenerate_bboxes(self, shp_points_epsg2180):
        """POINT features produce degenerate bboxes (min == max)."""
        bboxes = read_feature_bboxes(shp_points_epsg2180, target_crs="EPSG:2180")
        assert len(bboxes) == 2

        assert bboxes[0].min_x == pytest.approx(637000)
        assert bboxes[0].max_x == pytest.approx(637000)
        assert bboxes[0].min_y == pytest.approx(487000)
        assert bboxes[0].max_y == pytest.approx(487000)
        assert bboxes[0].crs == "EPSG:2180"

        assert bboxes[1].min_x == pytest.approx(605000)
        assert bboxes[1].max_x == pytest.approx(605000)
        assert bboxes[1].min_y == pytest.approx(495000)
        assert bboxes[1].max_y == pytest.approx(495000)

    def test_pointz_shape_supported(self, shp_pointz_epsg2180):
        """POINTZ features are read like POINT (Z ignored)."""
        bboxes = read_feature_bboxes(shp_pointz_epsg2180, target_crs="EPSG:2180")
        assert len(bboxes) == 1
        assert bboxes[0].min_x == pytest.approx(637000)
        assert bboxes[0].max_x == pytest.approx(637000)
        assert bboxes[0].min_y == pytest.approx(487000)
        assert bboxes[0].max_y == pytest.approx(487000)


# =========================================================================
# Tests — GPKG reading
# =========================================================================


class TestReadGpkgBboxes:
    """Tests for reading bounding boxes from GeoPackages."""

    def test_two_features(self, gpkg_epsg2180):
        """Two features produce two bboxes."""
        bboxes = read_feature_bboxes(gpkg_epsg2180, target_crs="EPSG:2180")
        assert len(bboxes) == 2

        assert bboxes[0].min_x == pytest.approx(420000, abs=1)
        assert bboxes[0].min_y == pytest.approx(230000, abs=1)
        assert bboxes[0].crs == "EPSG:2180"

    def test_layer_selection(self, gpkg_multi_layer):
        """Specific layer can be selected."""
        bboxes_a = read_feature_bboxes(
            gpkg_multi_layer, layer="layer_a", target_crs="EPSG:2180"
        )
        assert len(bboxes_a) == 1
        assert bboxes_a[0].min_x == pytest.approx(420000, abs=1)

        bboxes_b = read_feature_bboxes(
            gpkg_multi_layer, layer="layer_b", target_crs="EPSG:2180"
        )
        assert len(bboxes_b) == 1
        assert bboxes_b[0].min_x == pytest.approx(500000, abs=1)

    def test_invalid_layer_raises_error(self, gpkg_multi_layer):
        """Requesting non-existent layer raises ValidationError."""
        with pytest.raises(ValidationError, match="No layer '"):
            read_feature_bboxes(
                gpkg_multi_layer, layer="nonexistent", target_crs="EPSG:2180"
            )

    def test_resolve_layer_defaults_to_first(self, gpkg_multi_layer, shp_epsg2180):
        from kartograf.core.geometry import resolve_layer

        default = resolve_layer(gpkg_multi_layer, None)
        assert default.name == "layer_a"
        assert default.available == ("layer_a", "layer_b")
        assert default.defaulted is True
        explicit = resolve_layer(gpkg_multi_layer, "layer_b")
        assert (explicit.name, explicit.defaulted) == ("layer_b", False)
        with pytest.raises(ValidationError, match="layer_a, layer_b"):
            resolve_layer(gpkg_multi_layer, "nonexistent")
        shp = resolve_layer(shp_epsg2180, None)
        assert (shp.name, shp.available, shp.defaulted) == (None, (), False)

    def test_multi_layer_default_logs_warning(self, gpkg_multi_layer, caplog):
        """The library names the default choice at WARNING (visible by default);
        an explicit layer is silent."""
        with caplog.at_level("WARNING", logger="kartograf.core.geometry"):
            bbox = get_overall_bbox(gpkg_multi_layer, target_crs="EPSG:2180")
        assert bbox.min_x == pytest.approx(420000, abs=1)  # first layer
        warnings = [r for r in caplog.records if r.levelname == "WARNING"]
        assert len(warnings) == 1
        assert "layer_a" in warnings[0].getMessage()
        assert "layer_b" in warnings[0].getMessage()

        caplog.clear()
        with caplog.at_level("WARNING", logger="kartograf.core.geometry"):
            get_overall_bbox(gpkg_multi_layer, layer="layer_a", target_crs="EPSG:2180")
        assert caplog.records == []

    def test_no_feature_tables_raises_error(self, gpkg_no_features):
        """GPKG without feature tables raises ValidationError."""
        with pytest.raises(ValidationError, match="feature tables"):
            read_feature_bboxes(gpkg_no_features, target_crs="EPSG:2180")

    def test_no_envelope_point_feature_is_read(self, gpkg_no_envelope):
        """Point features without envelope in header are read from WKB."""
        bboxes = read_feature_bboxes(gpkg_no_envelope, target_crs="EPSG:2180")
        assert len(bboxes) == 1
        assert bboxes[0].min_x == pytest.approx(420000)
        assert bboxes[0].max_x == pytest.approx(420000)
        assert bboxes[0].min_y == pytest.approx(230000)
        assert bboxes[0].max_y == pytest.approx(230000)

    def test_empty_point_feature_is_skipped(self, gpkg_empty_and_point):
        """Empty geometry is skipped; only the real point yields a bbox."""
        bboxes = read_feature_bboxes(gpkg_empty_and_point, target_crs="EPSG:2180")
        assert len(bboxes) == 1
        assert bboxes[0].min_x == pytest.approx(420000)
        assert bboxes[0].min_y == pytest.approx(230000)

    def test_read_gpkg_non_point_without_envelope_raises_validation_error(
        self, gpkg_no_envelope_polygon
    ):
        """Non-point geometry without envelope raises instead of being skipped."""
        with pytest.raises(ValidationError, match="envelope"):
            read_feature_bboxes(gpkg_no_envelope_polygon, target_crs="EPSG:2180")


# =========================================================================
# Tests — read_feature_bboxes dispatch
# =========================================================================


class TestReadFeatureBboxes:
    """Tests for read_feature_bboxes dispatch."""

    def test_shp_dispatch(self, shp_epsg2180):
        """SHP files are dispatched correctly."""
        bboxes = read_feature_bboxes(shp_epsg2180)
        assert len(bboxes) == 2

    def test_gpkg_dispatch(self, gpkg_epsg2180):
        """GPKG files are dispatched correctly."""
        bboxes = read_feature_bboxes(gpkg_epsg2180)
        assert len(bboxes) == 2

    def test_unsupported_format(self, tmp_path):
        """Nieobslugiwany format raises ValidationError."""
        kml = tmp_path / "test.kml"
        kml.write_text("<kml/>")
        with pytest.raises(ValidationError, match="Unsupported geometry format: '"):
            read_feature_bboxes(kml)


# =========================================================================
# Tests — get_overall_bbox
# =========================================================================


class TestGetOverallBbox:
    """Tests for get_overall_bbox."""

    def test_two_scattered_features(self, shp_epsg2180):
        """Union of two scattered features."""
        bbox = get_overall_bbox(shp_epsg2180, target_crs="EPSG:2180")

        assert bbox.min_x == pytest.approx(420000, abs=1)
        assert bbox.min_y == pytest.approx(230000, abs=1)
        assert bbox.max_x == pytest.approx(501000, abs=1)
        assert bbox.max_y == pytest.approx(301000, abs=1)

    def test_single_feature(self, shp_epsg4326):
        """Single feature bbox equals feature bbox."""
        bbox = get_overall_bbox(shp_epsg4326, target_crs="EPSG:2180")
        bboxes = read_feature_bboxes(shp_epsg4326, target_crs="EPSG:2180")

        assert bbox.min_x == pytest.approx(bboxes[0].min_x)
        assert bbox.min_y == pytest.approx(bboxes[0].min_y)

    def test_no_features_raises_error(self, gpkg_no_features_geom):
        """Brak obiektow with geometry raises ValidationError."""
        with pytest.raises(ValidationError, match="No features"):
            get_overall_bbox(gpkg_no_features_geom)


# =========================================================================
# Tests — read_source_crs
# =========================================================================


class TestReadSourceCrs:
    """Tests for read_source_crs (the file's storage CRS, without transformation)."""

    def test_shp_crs(self, shp_epsg4326):
        """SHP: CRS z .prj."""
        from pyproj import CRS

        from kartograf.core.geometry import read_source_crs

        assert read_source_crs(shp_epsg4326) == CRS.from_epsg(4326)

    def test_shp_missing_prj_raises(self, shp_no_prj):
        from kartograf.core.geometry import read_source_crs

        with pytest.raises(ValidationError, match=".prj file of"):
            read_source_crs(shp_no_prj)

    def test_gpkg_crs(self, gpkg_epsg2180):
        """GPKG: CRS from gpkg_spatial_ref_sys of the first layer."""
        from pyproj import CRS

        from kartograf.core.geometry import read_source_crs

        assert read_source_crs(gpkg_epsg2180) == CRS.from_epsg(2180)

    def test_gpkg_layer_selection_matches_bboxes(self, gpkg_multi_layer):
        """Layer choice is the same as when reading features."""
        from kartograf.core.geometry import read_source_crs

        crs = read_source_crs(gpkg_multi_layer, layer="layer_b")
        assert crs.to_epsg() is not None

    def test_gpkg_unknown_layer_raises(self, gpkg_multi_layer):
        from kartograf.core.geometry import read_source_crs

        with pytest.raises(ValidationError, match="in the GeoPackage."):
            read_source_crs(gpkg_multi_layer, layer="nie_ma")

    def test_unsupported_format_raises(self, tmp_path):
        from kartograf.core.geometry import read_source_crs

        path = tmp_path / "area.kml"
        path.write_text("<kml/>", encoding="utf-8")
        with pytest.raises(ValidationError, match="Unsupported geometry format: '"):
            read_source_crs(path)


# =========================================================================
# Tests — find_sheets_for_geometry
# =========================================================================


class TestFindSheetsForGeometry:
    """Tests for find_sheets_for_geometry."""

    def test_find_sheets_for_geometry_with_points(self, shp_points_epsg2180):
        """Each point gives EXACTLY one 1:10000 sheet containing that point."""
        from kartograf.core.sheet_parser import SheetParser

        result = find_sheets_for_geometry(
            shp_points_epsg2180, target_scale="1:10000", sheet_system="1992"
        )

        assert len(result) == 2
        points = [(637000.0, 487000.0), (605000.0, 495000.0)]
        for x, y in points:
            containing = [
                sheet
                for sheet in result
                if _bbox_contains(SheetParser(sheet).get_bbox("EPSG:2180"), x, y)
            ]
            assert len(containing) == 1, (
                f"expected exactly one sheet in {result} for ({x}, {y}), "
                f"got {containing}"
            )

    def test_empty_point_feature_does_not_raise(self, gpkg_empty_and_point):
        """Empty geometry does not blow up sheet lookup (no NaN reaches int())."""
        result = find_sheets_for_geometry(
            gpkg_empty_and_point, target_scale="1:10000", sheet_system="1992"
        )
        assert len(result) == 1

    def test_no_features_returns_empty(self, gpkg_no_features_geom):
        """File with no valid features returns empty list."""
        result = find_sheets_for_geometry(
            gpkg_no_features_geom, target_scale="1:10000", sheet_system="1992"
        )
        assert result == []

    def test_gpkg_layer_param(self, gpkg_multi_layer):
        """Only the features of the chosen layer select sheets (the point of
        each layer's WKB: its own 1:10000 sheet)."""

        def sheets_of(layer):
            return find_sheets_for_geometry(
                gpkg_multi_layer,
                layer=layer,
                target_scale="1:10000",
                sheet_system="1992",
            )

        for layer, (x, y) in (
            ("layer_a", (420000, 230000)),
            ("layer_b", (500000, 300000)),
        ):
            point = BBox(x, y, x, y, "EPSG:2180")
            assert sheets_of(layer) == find_sheets_for_bbox(point, "1:10000", "1992")
        assert sheets_of("layer_a") != sheets_of("layer_b")


# =========================================================================
# Tests - readers through core.bbox.transform_bbox (parser review K4)
# =========================================================================


def _shp_with_rects(path: Path, rects, epsg: int = 2180) -> Path:
    import shapefile

    with shapefile.Writer(str(path)) as w:
        w.field("name", "C", 10)
        for i, (x0, y0, x1, y1) in enumerate(rects):
            w.poly([[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]])
            w.record(f"r{i}")
    _write_prj(path.with_suffix(".prj"), epsg)
    return path


class TestReadersUseCoreBBox:
    RECTS = [
        (420000, 230000, 421000, 231000),
        (500000, 300000, 501000, 301000),
        (600000, 400000, 601000, 401000),
    ]

    @pytest.fixture(autouse=True)
    def _fresh_cache(self):
        from kartograf.core import bbox as bbox_mod

        bbox_mod._transformer.cache_clear()
        bbox_mod._same_crs.cache_clear()

    def test_shp_one_transformer_per_layer(self, tmp_path):
        from pyproj import Transformer

        shp = _shp_with_rects(tmp_path / "three.shp", self.RECTS)
        with patch.object(Transformer, "from_crs", wraps=Transformer.from_crs) as made:
            bboxes = read_feature_bboxes(shp, target_crs="EPSG:4326")
        assert len(bboxes) == 3
        assert made.call_count == 1

    def test_gpkg_one_transformer_per_layer(self, tmp_path):
        from pyproj import Transformer

        gpkg = tmp_path / "three.gpkg"
        _build_gpkg(gpkg, [_make_gpkg_blob(*r) for r in self.RECTS])
        with patch.object(Transformer, "from_crs", wraps=Transformer.from_crs) as made:
            bboxes = read_feature_bboxes(gpkg, target_crs="EPSG:4326")
        assert len(bboxes) == 3
        assert made.call_count == 1

    def test_shp_feature_across_19e_keeps_northern_band(self, tmp_path):
        """A 50 km object through x=500000: 4 corners lost ~65 m in the north."""
        shp = _shp_with_rects(tmp_path / "wide.shp", [(475000, 600000, 525000, 610000)])
        (bbox,) = read_feature_bboxes(shp, target_crs="EPSG:4326")
        assert bbox.max_y == pytest.approx(53.3551052, abs=1e-7)
        assert bbox.crs == "EPSG:4326"

    def test_same_crs_keeps_coordinates_and_target_label(self, tmp_path):
        shp = _shp_with_rects(tmp_path / "same.shp", self.RECTS[:1])
        (bbox,) = read_feature_bboxes(shp, target_crs="EPSG:2180")
        assert tuple(bbox) == (420000, 230000, 421000, 231000, "EPSG:2180")


# =========================================================================
# Tests - the sheets of the feature geometry, not of its envelope (ADR-058)
# =========================================================================


def _strip(x0: float, y0: float, x1: float, y1: float, width: float) -> shapely.Polygon:
    """A ``width`` wide strip from ``(x0, y0)`` to ``(x1, y1)``."""
    length = math.hypot(x1 - x0, y1 - y0)
    nx, ny = -(y1 - y0) / length * width / 2, (x1 - x0) / length * width / 2
    return shapely.Polygon(
        [
            (x0 + nx, y0 + ny),
            (x1 + nx, y1 + ny),
            (x1 - nx, y1 - ny),
            (x0 - nx, y0 - ny),
        ]
    )


# 300 m wide, 11 km long diagonal across Krakow (EPSG:2180): the shape of the area
# Archiwista measured (its envelope 200 PL-2000 sheets 1:1000, the strip 32).
STRIP = _strip(560000, 240000, 567800, 247800, 300)
# An L of two 1 km wide, 6 km long arms (EPSG:2180)
ELL = shapely.Polygon(
    [
        (560000, 240000),
        (566000, 240000),
        (566000, 241000),
        (561000, 241000),
        (561000, 246000),
        (560000, 246000),
    ]
)
# A 4 km square with a 2 km hole (EPSG:2180)
RING = shapely.Polygon(
    [(560000, 240000), (564000, 240000), (564000, 244000), (560000, 244000)],
    [[(561000, 241000), (563000, 241000), (563000, 243000), (561000, 243000)]],
)


def _gpkg(path: Path, shapes, crs: str = "EPSG:2180") -> Path:
    """A GeoPackage written by GDAL (pyogrio): one feature per geometry."""
    pyogrio.raw.write(
        str(path),
        geometry=np.array([shapely.to_wkb(shape) for shape in shapes], dtype=object),
        field_data=[],
        fields=[],
        crs=crs,
        driver="GPKG",
        geometry_type="Unknown",
        layer="area",
    )
    return path


def _envelope_sheets(shape, scale: str, system: str) -> list[str]:
    """The sheets of the EPSG:2180 envelope of ``shape``: the former selection."""
    min_x, min_y, max_x, max_y = shape.bounds
    envelope = BBox(min_x, min_y, max_x, max_y, "EPSG:2180")
    return find_sheets_for_bbox(envelope, scale, system)


def _densified(shape, source: str, target: str):
    """``shape`` moved by pyproj, its edges split at 10 m (1e-4 deg) first."""
    step = 1e-4 if CRS.from_user_input(source).is_geographic else 10.0
    move = Transformer.from_crs(source, target, always_xy=True).transform
    return shapely.transform(shapely.segmentize(shape, step), move, interleaved=False)


def _met(shape, crs: str, sheets, system: str, *, zones: bool = False) -> list[str]:
    """The sheets of ``sheets`` whose frame ``shape`` (in ``crs``) meets.

    Computed apart from Kartograf: the geometry moved by pyproj to the CRS of the
    frame (PL-1992: WGS84, PL-2000: the zone CRS) and intersected with the frame
    rectangle by shapely; a polygon counts with a positive area, a line with a
    positive length. ``zones``: a PL-2000 frame counts only by its part inside
    the area of its zone (ADR-055), compared in WGS84.
    """
    found = []
    for sheet in sheets:
        frame = SheetParser(sheet).get_bbox("EPSG:4326" if system == "1992" else None)
        box = shapely.box(frame.min_x, frame.min_y, frame.max_x, frame.max_y)
        common = shapely.intersection(box, _densified(shape, crs, frame.crs))
        if zones and not common.is_empty:
            box = _densified(box, frame.crs, "EPSG:4326")
            west, south, east, north = box.bounds
            window = (west - 0.01, south - 0.01, east + 0.01, north + 0.01)
            zone = pl2000_zones.zone_area(int(sheet.split(".")[0]), window)
            common = shapely.intersection(
                _densified(common, frame.crs, "EPSG:4326"), zone
            )
        share = common.area / box.area if shape.area else common.length / box.length
        if share > 1e-6:
            found.append(sheet)
    return sorted(found)


class TestSheetsOfTheFeatures:
    """A feature selects the sheets its geometry meets, not every sheet of its
    envelope; the envelope only pre-selects (ADR-058)."""

    @pytest.mark.parametrize(
        ("system", "scale"),
        [("1992", "1:10000"), ("2000", "1:5000"), ("2000", "1:1000")],
    )
    @pytest.mark.parametrize("area", [STRIP, ELL], ids=["diagonal", "L"])
    def test_polygon_selects_the_sheets_it_overlaps(
        self, tmp_path, area, system, scale
    ):
        path = _gpkg(tmp_path / "area.gpkg", [area])
        envelope = _envelope_sheets(area, scale, system)

        sheets = find_sheets_for_geometry(path, scale, sheet_system=system)

        assert sheets == _met(area, "EPSG:2180", envelope, system)
        assert len(sheets) < len(envelope)

    def test_sheets_inside_a_hole_are_not_selected(self, tmp_path):
        path = _gpkg(tmp_path / "ring.gpkg", [RING])
        shell = shapely.Polygon(RING.exterior)
        envelope = _envelope_sheets(RING, "1:1000", "2000")

        sheets = find_sheets_for_geometry(path, "1:1000", sheet_system="2000")

        assert sheets == _met(RING, "EPSG:2180", envelope, "2000")
        assert set(_met(shell, "EPSG:2180", envelope, "2000")) - set(sheets)

    @pytest.mark.parametrize(
        ("system", "scale"), [("1992", "1:10000"), ("2000", "1:1000")]
    )
    def test_polygon_of_a_sheet_frame_selects_only_that_sheet(
        self, tmp_path, system, scale
    ):
        """The neighbours share only an edge or a corner with the polygon; its
        EPSG:2180 envelope took them all."""
        point = BBox(566500, 243500, 566500, 243500, "EPSG:2180")
        (sheet,) = find_sheets_for_bbox(point, scale, system)
        frame = SheetParser(sheet).get_bbox("EPSG:4326" if system == "1992" else None)
        polygon = shapely.box(frame.min_x, frame.min_y, frame.max_x, frame.max_y)
        path = _gpkg(tmp_path / "sheet.gpkg", [polygon], crs=frame.crs)
        (envelope,) = read_feature_bboxes(path)

        assert find_sheets_for_geometry(path, scale, sheet_system=system) == [sheet]
        assert len(find_sheets_for_bbox(envelope, scale, system)) > 1

    def test_wgs84_rectangle_on_grid_lines_takes_its_sheets_only(self, tmp_path):
        """A WGS84 rectangle on PL-1992 grid lines, 1 deg wide, takes the 6 x 32
        sheets of 1.25' x 1.875' inside it (the 7-part codes Kartograf labels
        1:10000): the rows and columns along its edges only touch it."""
        rectangle_wgs84 = shapely.box(19.25, 50.0, 20.25, 50.125)
        path = _gpkg(tmp_path / "rectangle.gpkg", [rectangle_wgs84], crs="EPSG:4326")
        (envelope,) = read_feature_bboxes(path)
        candidates = find_sheets_for_bbox(envelope, "1:10000", "1992")

        sheets = find_sheets_for_geometry(path, "1:10000", sheet_system="1992")

        assert sheets == _met(rectangle_wgs84, "EPSG:4326", candidates, "1992")
        assert len(sheets) == 6 * 32 < len(candidates)

    def test_straight_edge_follows_its_curve_in_wgs84(self, tmp_path):
        """A 50 km EPSG:2180 strip across 19 E: its straight top edge is a curve
        in WGS84, 26 m north of the grid parallel 50.125 N on 19 E and 32 m south
        of it at both ends (it crosses the parallel mid-column, 16.8 km from
        19 E). The edges are densified before they move, so the sheets north of
        the parallel near 19 E count, as for the dense oracle."""
        to_2180 = Transformer.from_crs("EPSG:4326", "EPSG:2180", always_xy=True)
        _x, y = to_2180.transform(19.0, 50.125)
        strip = shapely.box(475000, y - 270, 525000, y + 26.3)
        path = _gpkg(tmp_path / "strip.gpkg", [strip])
        envelope = _envelope_sheets(strip, "1:10000", "1992")

        sheets = find_sheets_for_geometry(path, "1:10000", sheet_system="1992")

        assert sheets == _met(strip, "EPSG:2180", envelope, "1992")
        north = [
            s for s in sheets if SheetParser(s).get_bbox("EPSG:4326").min_y > 50.12
        ]
        assert north

    def test_shapefile_polygon(self, tmp_path):
        import shapefile

        path = tmp_path / "strip.shp"
        with shapefile.Writer(str(path)) as writer:
            writer.field("name", "C", 10)
            writer.poly([list(STRIP.exterior.coords)])
            writer.record("strip")
        _write_prj(path.with_suffix(".prj"), 2180)
        envelope = _envelope_sheets(STRIP, "1:1000", "2000")

        sheets = find_sheets_for_geometry(path, "1:1000", sheet_system="2000")

        assert sheets == _met(STRIP, "EPSG:2180", envelope, "2000")

    def test_line_selects_the_sheets_it_runs_through(self, tmp_path):
        line = shapely.LineString([(560000, 240000), (567800, 247800)])
        path = _gpkg(tmp_path / "line.gpkg", [line])
        envelope = _envelope_sheets(line, "1:1000", "2000")

        sheets = find_sheets_for_geometry(path, "1:1000", sheet_system="2000")

        assert sheets == _met(line, "EPSG:2180", envelope, "2000")
        assert len(sheets) < len(envelope)

    def test_points_of_one_feature_select_their_own_sheets(self, tmp_path):
        """A multipoint: the one sheet of each point, not those between them."""
        points = [(560000.0, 240000.0), (567800.0, 247800.0)]
        path = _gpkg(tmp_path / "points.gpkg", [shapely.MultiPoint(points)])
        own = {
            sheet
            for x, y in points
            for sheet in find_sheets_for_bbox(
                BBox(x, y, x, y, "EPSG:2180"), "1:10000", "1992"
            )
        }

        sheets = find_sheets_for_geometry(path, "1:10000", sheet_system="1992")

        assert sheets == sorted(own)
        assert len(sheets) == 2

    def test_every_feature_of_the_layer_counts_once(self, tmp_path):
        """The strip, an L over part of it and a point: the sorted union of the
        sheets each one meets."""
        ell = shapely.affinity.translate(ELL, 3000, 3000)
        point = (570000.0, 250000.0)
        path = _gpkg(tmp_path / "areas.gpkg", [STRIP, ell, shapely.Point(point)])
        on_strip = _met(
            STRIP, "EPSG:2180", _envelope_sheets(STRIP, "1:5000", "2000"), "2000"
        )
        on_ell = _met(ell, "EPSG:2180", _envelope_sheets(ell, "1:5000", "2000"), "2000")
        on_point = find_sheets_for_bbox(
            BBox(*point, *point, "EPSG:2180"), "1:5000", "2000"
        )

        sheets = find_sheets_for_geometry(path, "1:5000", sheet_system="2000")

        assert set(on_strip) & set(on_ell)
        assert sheets == sorted({*on_strip, *on_ell, *on_point})

    def test_sheet_counts_only_inside_its_zone(self, tmp_path):
        """A strip across the boundary of zones 6 and 7 (the powiats cut by
        19.5 E, ADR-055): a sheet whose frame reaches the strip only inside the
        other zone is not selected."""
        to_2180 = Transformer.from_crs("EPSG:4326", "EPSG:2180", always_xy=True)
        (x0, x1), (y0, y1) = to_2180.transform([19.40, 19.62], [50.20, 50.23])
        strip = _strip(x0, y0, x1, y1, 200)
        path = _gpkg(tmp_path / "strip.gpkg", [strip])
        envelope = _envelope_sheets(strip, "1:2000", "2000")

        sheets = find_sheets_for_geometry(path, "1:2000", sheet_system="2000")

        assert sheets == _met(strip, "EPSG:2180", envelope, "2000", zones=True)
        assert {s.split(".")[0] for s in sheets} == {"6", "7"}
        assert set(_met(strip, "EPSG:2180", envelope, "2000")) - set(sheets)

    def test_unreadable_geometry_names_the_feature(self, tmp_path):
        """A WKB of an unknown geometry type behind a valid GeoPackage header."""
        blob = _make_gpkg_blob(420000, 230000, 421000, 231000, wkb_type=99)
        path = _build_gpkg(tmp_path / "unknown.gpkg", [blob])
        with pytest.raises(ValidationError, match="geometry of feature 1 of"):
            find_sheets_for_geometry(path, "1:10000", sheet_system="1992")


@pytest.mark.parametrize("dimension", [1, 2], ids=["line", "polygon"])
def test_a_long_outline_meets_the_frames_it_meets_one_by_one(dimension):
    """An outline of thousands of vertices is measured in parts (``frames_meeting``);
    each frame gets the answer of the whole outline, also where a vertex or an edge
    lies on the line between two frames."""
    angle = np.linspace(0, 2 * np.pi, 4000, endpoint=False)
    radius = 9 + 2 * np.sin(37 * angle)
    ring = np.c_[12 + radius * np.cos(angle), 12 + radius * np.sin(angle)]
    ring[::2] = np.round(ring[::2])
    shape = shapely.make_valid(
        shapely.Polygon(ring) if dimension == 2 else shapely.LineString(ring)
    )
    shape = shape_parts(shape)[dimension]
    x, y = (axis.ravel() for axis in np.meshgrid(np.arange(24.0), np.arange(24.0)))

    found = frames_meeting(np.c_[x, y, x + 1, y + 1], shape)

    frames = [shapely.box(a, b, a + 1, b + 1) for a, b in zip(x, y, strict=True)]
    common = [frame.intersection(shape) for frame in frames]
    expected = [
        (part.area if dimension == 2 else part.length) > 1e-9 for part in common
    ]
    assert found.tolist() == expected
    assert 0 < sum(expected) < len(expected)


def _geojson(path: Path, shapes, *, crs_name: str | None = None) -> Path:
    """A GeoJSON FeatureCollection, one feature per geometry; ``crs_name``: the
    legacy ``crs`` member of GeoJSON 2008."""
    document: dict = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {},
                "geometry": json.loads(shapely.to_geojson(shape)),
            }
            for shape in shapes
        ],
    }
    if crs_name is not None:
        document["crs"] = {"type": "name", "properties": {"name": crs_name}}
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class TestGeoJsonFiles:
    """A GeoJSON area file: RFC 7946 (WGS84 longitude, latitude), read by GDAL;
    ``.geojson``, or ``.json`` holding a FeatureCollection, a Feature or a
    geometry."""

    @pytest.mark.parametrize(
        "read",
        [
            get_overall_bbox,
            read_feature_areas,
            lambda path: find_sheets_for_geometry(path, "1:10000", sheet_system="1992"),
        ],
        ids=["envelope", "areas", "sheets"],
    )
    def test_metres_without_a_crs_are_refused(self, tmp_path, read):
        """Metres read as degrees gave an area of ``inf`` that a plan accepted."""
        metres = shapely.box(500000, 300000, 501000, 301000)
        path = _geojson(tmp_path / "a.geojson", [metres])

        with pytest.raises(ValidationError, match="outside its coordinate system") as e:
            read(path)

        assert e.value.option == "geometry"

    @pytest.mark.parametrize(
        ("system", "scale"), [("1992", "1:10000"), ("2000", "1:1000")]
    )
    @pytest.mark.parametrize("area", [STRIP, ELL], ids=["diagonal", "L"])
    def test_same_sheets_as_the_geopackage(self, tmp_path, area, system, scale):
        """The polygon in WGS84 (its EPSG:2180 edges densified to 10 m)."""
        gpkg = _gpkg(tmp_path / "area.gpkg", [area])
        wgs84 = _densified(area, "EPSG:2180", "EPSG:4326")
        geojson = _geojson(tmp_path / "area.geojson", [wgs84])

        sheets = find_sheets_for_geometry(geojson, scale, sheet_system=system)

        assert sheets == find_sheets_for_geometry(gpkg, scale, sheet_system=system)
        assert len(sheets) < len(_envelope_sheets(area, scale, system))

    def test_json_with_a_feature_or_a_geometry(self, tmp_path):
        wgs84 = json.loads(
            shapely.to_geojson(_densified(STRIP, "EPSG:2180", "EPSG:4326"))
        )
        feature = tmp_path / "feature.json"
        feature.write_text(
            json.dumps({"type": "Feature", "properties": {}, "geometry": wgs84}),
            encoding="utf-8",
        )
        geometry = tmp_path / "geometry.json"
        geometry.write_text(json.dumps(wgs84), encoding="utf-8")
        expected = find_sheets_for_geometry(
            _gpkg(tmp_path / "strip.gpkg", [STRIP]), "1:5000", sheet_system="2000"
        )

        for path in (feature, geometry):
            assert (
                find_sheets_for_geometry(path, "1:5000", sheet_system="2000")
                == expected
            )

    def test_legacy_crs_member_names_the_crs(self, tmp_path):
        """GDAL honours the ``crs`` member of GeoJSON 2008 (a QGIS export)."""
        path = _geojson(
            tmp_path / "puwg.geojson", [ELL], crs_name="urn:ogc:def:crs:EPSG::2180"
        )
        gpkg = _gpkg(tmp_path / "ell.gpkg", [ELL])

        assert read_source_crs(path) == CRS.from_epsg(2180)
        assert find_sheets_for_geometry(
            path, "1:2000", sheet_system="2000"
        ) == find_sheets_for_geometry(gpkg, "1:2000", sheet_system="2000")

    def test_one_layer_and_wgs84(self, tmp_path):
        """RFC 7946 coordinates are WGS84; a layer does not apply (as for SHP)."""
        path = _geojson(tmp_path / "area.geojson", [shapely.Point(19.9, 50.05)])

        assert read_source_crs(path) == CRS.from_epsg(4326)
        choice = resolve_layer(path, "area")
        assert (choice.name, choice.available, choice.defaulted) == (None, (), False)
        (bbox,) = read_feature_bboxes(path, target_crs="EPSG:4326")
        assert bbox == BBox(19.9, 50.05, 19.9, 50.05, "EPSG:4326")

    @pytest.mark.parametrize(
        ("name", "content", "match"),
        [
            (
                "esri.json",
                {
                    "geometryType": "esriGeometryPoint",
                    "spatialReference": {"wkid": 4326},
                    "features": [{"attributes": {}, "geometry": {"x": 19.9, "y": 50}}],
                },
                "Not a GeoJSON FeatureCollection",
            ),
            ("plain.json", {"area": 1}, "Not a GeoJSON FeatureCollection"),
            ("empty.geojson", {}, "Not a GeoJSON FeatureCollection"),
        ],
    )
    def test_other_json_is_refused(self, tmp_path, name, content, match):
        path = tmp_path / name
        path.write_text(json.dumps(content), encoding="utf-8")

        with pytest.raises(ValidationError, match=match):
            read_feature_bboxes(path)
        with pytest.raises(ValidationError, match=match):
            find_sheets_for_geometry(path, "1:10000", sheet_system="1992")

    @pytest.mark.parametrize(
        "content",
        [
            "<OGRVRTDataSource><OGRVRTLayer name='a'><SrcDataSource>/vsicurl/{url}"
            "</SrcDataSource></OGRVRTLayer></OGRVRTDataSource>",
            '{{"type": "gdal_streamed_alg", "command_line": "gdal vector pipeline ! '
            'read /vsicurl/{url} ! write --output-format stream streamed_dataset"}}',
        ],
        ids=["virtual_dataset", "pipeline"],
    )
    def test_a_file_that_names_an_address_makes_gdal_ask_for_nothing(
        self, tmp_path, content
    ):
        """Other formats of GDAL under the name of a GeoJSON file, one of them JSON:
        they are refused before anything they name is opened."""
        asked = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.path)
                self.send_error(404)

            do_HEAD = do_GET

            def log_message(self, *arguments):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            path = tmp_path / "area.geojson"
            path.write_text(
                content.format(url=f"http://127.0.0.1:{server.server_port}/a.csv"),
                encoding="utf-8",
            )
            with pytest.raises(ValidationError, match="Not a GeoJSON"):
                read_feature_bboxes(path)
            server.shutdown()

        assert asked == []

    def test_without_features_is_refused_like_an_empty_layer(
        self, tmp_path, gpkg_no_features_geom
    ):
        path = _geojson(tmp_path / "empty.geojson", [])

        for empty in (path, gpkg_no_features_geom):
            assert find_sheets_for_geometry(empty, "1:10000", sheet_system="1992") == []
            with pytest.raises(ValidationError, match="No features with geometry in"):
                get_overall_bbox(empty)


class TestReadFeatureAreas:
    """The area of the availability report and of the archive sheets: the
    polygons of the features in convex pieces (ADR-058)."""

    @pytest.mark.parametrize("area", [ELL, RING, STRIP], ids=["L", "hole", "diagonal"])
    def test_polygon_is_its_convex_pieces(self, tmp_path, area):
        path = _gpkg(tmp_path / "area.gpkg", [area])

        pieces = read_feature_areas(path)

        assert all(normalize_convex(piece) == piece for piece in pieces)
        assert sum(polygon_area(piece) for piece in pieces) == pytest.approx(area.area)
        union = shapely.union_all([shapely.Polygon(piece) for piece in pieces])
        assert union.symmetric_difference(area).area == pytest.approx(0, abs=1e-3)

    def test_feature_without_an_area_keeps_its_envelope(self, tmp_path):
        line = shapely.LineString([(560000, 240000), (567800, 247800)])
        point = shapely.Point(570000, 250000)
        path = _gpkg(tmp_path / "features.gpkg", [line, point])

        assert read_feature_areas(path) == [
            rectangle(560000, 240000, 567800, 247800),
            rectangle(570000, 250000, 570000, 250000),
        ]


def test_a_prj_in_capitals_belongs_to_its_shp(shp_epsg2180):
    for suffix in (".shp", ".shx", ".dbf", ".prj"):
        path = shp_epsg2180.with_suffix(suffix)
        path.rename(path.with_suffix(suffix.upper()))

    found = read_feature_bboxes(shp_epsg2180.with_suffix(".SHP"))

    assert len(found) == 2


@pytest.mark.parametrize("wkt2", [False, True])
def test_the_crs_of_a_gpkg_comes_from_its_organization_or_its_wkt2(tmp_path, wkt2):
    """``srs_id`` is a key of the file: 1 here is EPSG:2180."""
    path = _build_gpkg(tmp_path / "a.gpkg", [])
    with sqlite3.connect(path) as conn:
        conn.execute(
            "UPDATE gpkg_spatial_ref_sys SET srs_id = 1, definition = 'undefined'"
        )
        conn.execute("UPDATE gpkg_geometry_columns SET srs_id = 1")
        if wkt2:
            conn.execute("UPDATE gpkg_spatial_ref_sys SET organization = 'NONE'")
            conn.execute(
                "ALTER TABLE gpkg_spatial_ref_sys ADD COLUMN definition_12_063 TEXT"
            )
            conn.execute(
                "UPDATE gpkg_spatial_ref_sys SET definition_12_063 = ?",
                (CRS.from_epsg(2180).to_wkt("WKT2_2019"),),
            )

    assert read_source_crs(path).to_epsg() == 2180


def test_a_file_that_is_no_geopackage_is_refused(tmp_path):
    text, other = tmp_path / "text.gpkg", tmp_path / "other.gpkg"
    text.write_text("no database" * 100, encoding="utf-8")
    with sqlite3.connect(other) as conn:
        conn.execute("CREATE TABLE a (b)")

    for path in (text, other):
        with pytest.raises(ValidationError, match=path.name):
            read_feature_bboxes(path)
