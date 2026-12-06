"""Read-only file extents (``file_footprint``) and pinned CRS operations."""

import json
import os
import shutil
import sqlite3
import struct
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

import numpy as np
import pytest
import rasterio
import shapely
from pyogrio.raw import write as write_features
from rasterio.transform import from_origin
from shapely.geometry import shape

from kartograf import store_geometry
from kartograf.core.bbox import BBox
from kartograf.core.sheet_parser import SheetParser
from kartograf.exceptions import DownloadError
from kartograf.store import StoreEntry, read_sidecar
from kartograf.store_geometry import (
    Footprint,
    UnitExtent,
    file_footprint,
    pinned_transform,
)
from kartograf.transform.crs import TransformError, TransformUnavailableError
from tests.conftest import recorded_response

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _entry(
    root: Path,
    name: str,
    *,
    hierarchy: str = "bbox",
    request: dict | None = None,
    extra: dict | None = None,
    crs: str | None = "EPSG:2180",
    country: str = "PL",
    body: bytes | None = None,
    segment: str = "nmt/pl_1992",
) -> StoreEntry:
    path = root / "data" / segment / hierarchy / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if body is not None:
        path.write_bytes(body)
    meta = {
        "schema": "kartograf-meta/1",
        "dataset": "pl.gugik.nmt_1m",
        "country": country,
        "horizontal_crs": crs,
        "request": request or {},
    }
    if extra is not None:
        meta["extra"] = extra
    Path(f"{path}.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return StoreEntry(
        kind="link",
        segment=segment,
        hierarchy=hierarchy,
        name=name,
        path=path,
        version_path=None,
        label=None,
        sha8=None,
        sidecar=read_sidecar(path),
        problem=None,
    )


def _coords(bbox: BBox) -> tuple[float, float, float, float]:
    return bbox.min_x, bbox.min_y, bbox.max_x, bbox.max_y


def _gpkg_header(path: Path, extents: list[tuple[float, ...]]) -> None:
    """The metadata tables a GeoPackage header is read from (EPSG:2180 layers)."""
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE gpkg_spatial_ref_sys (srs_id INTEGER, organization TEXT,"
            " organization_coordsys_id INTEGER, definition TEXT)"
        )
        conn.execute("INSERT INTO gpkg_spatial_ref_sys VALUES (2180,'EPSG',2180,'')")
        conn.execute(
            "CREATE TABLE gpkg_contents (data_type TEXT, srs_id INTEGER,"
            " min_x REAL, min_y REAL, max_x REAL, max_y REAL)"
        )
        conn.executemany(
            "INSERT INTO gpkg_contents VALUES ('features',2180,?,?,?,?)", extents
        )
    conn.close()


def _ragged(x: float, y: float, radius: float, vertices: int, seed: int):
    """A round unit of ``vertices`` points with teeth of up to 3 m (planar CRS)."""
    rng = np.random.default_rng(seed)
    angles = np.linspace(0.0, 2 * np.pi, vertices, endpoint=False)
    radii = radius + rng.uniform(-3.0, 3.0, vertices)
    return shapely.Polygon(
        np.column_stack([x + radii * np.cos(angles), y + radii * np.sin(angles)])
    )


# The units of the boundary packages, drawn in their planar CRS: a county of
# 2,000 points (Warsaw, EPSG:2180), a far county (Krakow), the voivodeship of the
# first and a KU (Cesky Tesin, EPSG:5514).
_COUNTY = _ragged(637000, 487000, 10000, 2000, seed=1)
_FAR_COUNTY = _ragged(566000, 244000, 8000, 1000, seed=2)
_VOIVODESHIP = _ragged(637000, 487000, 60000, 400, seed=3)
_KU = _ragged(-447700, -1114400, 2000, 1000, seed=4)


def _moved(geometry, src: str, dst: str):
    pinned = pinned_transform(src, dst)
    return shapely.transform(
        geometry, lambda xy: np.column_stack(pinned.transform(xy[:, 0], xy[:, 1]))
    )


def _shapefile_zip(archive: Path, layers: dict) -> Path:
    """A ZIP of shapefiles, as GUGiK and CUZK publish whole-country boundaries.

    ``layers``: member -> (code field, CRS, {code: geometry in that CRS}).
    """
    work = archive.parent.parent / "members"
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
        for member, (field, crs, units) in layers.items():
            shp = work / member
            shp.parent.mkdir(parents=True, exist_ok=True)
            write_features(
                shp,
                geometry=np.array([shapely.to_wkb(g) for g in units.values()]),
                field_data=[np.array(list(units), dtype=object)],
                fields=[field],
                geometry_type="Polygon",
                crs=crs,
                driver="ESRI Shapefile",
            )
            for part in sorted(shp.parent.glob(f"{shp.stem}.*")):
                package.write(part, Path(member).with_suffix(part.suffix).as_posix())
    shutil.rmtree(work)
    return archive


def _prg_package(root: Path) -> Path:
    """``pl.zip`` of PRG: two counties and a voivodeship in EPSG:4258 (as published)."""
    counties = {"1465": _COUNTY, "1261": _FAR_COUNTY}
    return _shapefile_zip(
        root / "boundaries" / "pl_prg_shp" / "country" / "pl.zip",
        {
            "A01_Granice_wojewodztw.shp": (
                "JPT_KOD_JE",
                "EPSG:4258",
                {"14": _moved(_VOIVODESHIP, "EPSG:2180", "EPSG:4258")},
            ),
            "A02_Granice_powiatow.shp": (
                "JPT_KOD_JE",
                "EPSG:4258",
                {
                    code: _moved(county, "EPSG:2180", "EPSG:4258")
                    for code, county in counties.items()
                },
            ),
        },
    )


def _ruian_package(root: Path) -> Path:
    """``cz.zip`` of RUIAN: the KU layer ``1/KATUZE_P`` in EPSG:5514."""
    return _shapefile_zip(
        root / "boundaries" / "cz_ruian_shp" / "country" / "cz.zip",
        {
            "1/KATUZE_P.shp": (
                "KOD",
                "EPSG:5514",
                {"623164": _KU, "600121": _ragged(-451000, -1111000, 1500, 200, 5)},
            )
        },
    )


def _county_file(
    root: Path, name: str = "1465.gpkg", county=_COUNTY, **kwargs
) -> StoreEntry:
    """A BDOT10k GeoPackage of a county whose header envelope is the county's."""
    entry = _entry(
        root, name, hierarchy="teryt", segment="landcover/pl_bdot10k_gpkg", **kwargs
    )
    _gpkg_header(entry.path, [county.bounds])
    return entry


def _recorded_request(answer: Path) -> tuple[str, dict[str, str]]:
    meta = json.loads(answer.with_name(f"{answer.name}.headers.json").read_text())
    parts = urlsplit(meta["url"])
    return f"{parts.scheme}://{parts.netloc}{parts.path}", dict(parse_qsl(parts.query))


def test_request_bbox_precedes_sheet_and_header(tmp_path):
    entry = _entry(
        tmp_path,
        "6.179.12.20.asc",
        hierarchy="6/179/12/20",
        request={
            "sheet": "6.179.12.20",
            "bbox": [18.9, 50.0, 19.0, 50.1],
            "bbox_crs": "EPSG:4326",
        },
        body=b"ncols 2\nnrows 2\nxllcorner 500000\nyllcorner 500000\ncellsize 1\n",
    )
    fp = file_footprint(entry)
    assert fp == Footprint(
        BBox(18.9, 50, 19, 50.1, "EPSG:4326"),
        BBox(18.9, 50, 19, 50.1, "EPSG:4326"),
        "request",
    )


@pytest.mark.parametrize(
    ("sheet", "country", "expected_crs"),
    [
        ("N-34-130-D-d-2-4", "PL", "EPSG:2180"),
        ("6.179.12.20", "PL", "EPSG:2177"),
        ("302_5550", "CZ", "EPSG:3045"),
    ],
)
def test_computable_sheet_extent_without_file_or_network(
    tmp_path, monkeypatch, sheet, country, expected_crs
):
    entry = _entry(
        tmp_path,
        sheet + ".zip",
        hierarchy="sheets",
        country=country,
        crs=expected_crs,
        request={"sheet": sheet},
    )
    monkeypatch.setattr(
        "kartograf.store_geometry._unit_extent",
        lambda *_: pytest.fail("sheet must not query unit index"),
    )
    fp = file_footprint(entry, network=True)
    assert fp.source == "sheet" and fp.native.crs == expected_crs
    assert fp.unit is None and fp.outline is None
    assert fp.native.min_x < fp.native.max_x
    assert fp.wgs84.crs == "EPSG:4326"
    assert -180 < fp.wgs84.min_x < fp.wgs84.max_x < 180
    assert -90 < fp.wgs84.min_y < fp.wgs84.max_y < 90


def test_pl1992_sheet_is_the_exact_geographic_rectangle_in_wgs84(tmp_path):
    sheet = "N-34-130-D-d-2-4"
    entry = _entry(
        tmp_path, f"{sheet}.asc", hierarchy="N-34/130/D/d/2/4", request={"sheet": sheet}
    )
    fp = file_footprint(entry)
    assert fp.source == "sheet"
    assert fp.wgs84 == SheetParser(sheet).get_bbox("EPSG:4326")
    assert fp.native.crs == "EPSG:2180"


def test_entry_without_sidecar_reads_it_before_choosing_a_source(tmp_path):
    """A skipped version carries no sidecar; its request bbox still counts."""
    entry = _entry(
        tmp_path,
        "cut.tif",
        request={"bbox": [500000, 300000, 501000, 301000], "bbox_crs": "EPSG:2180"},
    )
    skipped = replace(entry, kind="version", sidecar=None, skipped=True)
    assert file_footprint(skipped) == file_footprint(entry)
    assert file_footprint(skipped).source == "request"


def test_invalid_request_bbox_falls_back_to_header(tmp_path):
    entry = _entry(
        tmp_path,
        "tile.asc",
        request={"bbox": [1, 3, 2, 4]},
        body=b"ncols 2\nnrows 3\nxllcenter 500000.5\nyllcenter 300000.5\n"
        b"dx 2\ndy 4\nNODATA_value -9999\n1 2\n",
    )
    fp = file_footprint(entry)
    assert fp.source == "header"
    assert _coords(fp.native) == (499999.5, 299998.5, 500003.5, 300010.5)


def test_unknown_crs_and_impossible_longitude_skip_request(tmp_path):
    body = b"ncols 1\nnrows 1\nxllcorner 500000\nyllcorner 300000\ncellsize 10\n"
    entry = _entry(
        tmp_path,
        "tile.asc",
        request={"bbox": [0, 0, 2, 2], "bbox_crs": "EPSG:999999"},
        body=body,
    )
    assert file_footprint(entry).source == "header"
    invalid_longitude = _entry(
        tmp_path,
        "pl.zip",
        hierarchy="country",
        request={"bbox": [190, 50, 200, 51], "bbox_crs": "EPSG:4326"},
    )
    assert file_footprint(invalid_longitude) is None


@pytest.mark.parametrize(
    "bbox",
    [
        [4, 3, 1, 5],
        [0, 1, float("nan"), 2],
        [0, 1, True, 2],
        [1, 2, 3],
    ],
)
def test_untrustworthy_request_does_not_create_a_footprint(tmp_path, bbox):
    entry = _entry(
        tmp_path,
        "country.zip",
        hierarchy="country",
        request={"bbox": bbox, "bbox_crs": "EPSG:4326"},
    )
    assert file_footprint(entry) is None


def test_tiff_header_uses_embedded_crs_and_read_only(tmp_path):
    entry = _entry(tmp_path, "tile.tif", crs="EPSG:4326")
    with rasterio.open(
        entry.path,
        "w",
        driver="GTiff",
        height=3,
        width=2,
        count=1,
        dtype="uint8",
        crs="EPSG:2180",
        transform=from_origin(500000, 300000, 10, 20),
    ):
        pass
    before = entry.path.stat().st_mtime_ns
    fp = file_footprint(entry)
    assert fp.source == "header"
    assert fp.native == BBox(500000, 299940, 500020, 300000, "EPSG:2180")
    assert entry.path.stat().st_mtime_ns == before


# CZ orthophoto JPEGs carry no georeference: the world file is the extent.
_NO_GEOREFERENCE = pytest.mark.filterwarnings(
    "ignore::rasterio.errors.NotGeoreferencedWarning"
)


@_NO_GEOREFERENCE
def test_jpeg_world_file_uses_pixel_edges_and_rotation(tmp_path):
    entry = _entry(
        tmp_path,
        "CTES96.jpg",
        hierarchy="CTES/96",
        country="CZ",
        crs="EPSG:5514",
        request={"sheet": "CTES96"},
    )
    with rasterio.open(
        entry.path, "w", driver="JPEG", height=2, width=3, count=1, dtype="uint8"
    ) as image:
        image.write(np.zeros((1, 2, 3), dtype="uint8"))
    entry.path.with_suffix(".jgw").write_text("2\n1\n0.5\n-2\n-450000\n-1115000\n")
    fp = file_footprint(entry)
    assert fp.source == "header"
    assert _coords(fp.native) == pytest.approx(
        (-450001.25, -1115003.5, -449994.25, -1114996.5)
    )


@_NO_GEOREFERENCE
def test_tm33_world_file_itself_has_an_extent(tmp_path):
    entry = _entry(
        tmp_path,
        "CTES96.TM33N.jgw",
        hierarchy="CTES/96",
        country="CZ",
        crs="EPSG:3045",
        request={"sheet": "CTES96"},
        body=b"2\n0\n0\n-2\n302001\n5550003\n",
    )
    image = entry.path.with_name("CTES96.jpg")
    with rasterio.open(
        image, "w", driver="JPEG", height=2, width=2, count=1, dtype="uint8"
    ) as dataset:
        dataset.write(np.zeros((1, 2, 2), dtype="uint8"))
    fp = file_footprint(entry)
    assert fp.source == "header"
    assert fp.native == BBox(302000, 5550000, 302004, 5550004, "EPSG:3045")


@_NO_GEOREFERENCE
def test_versioned_jpeg_finds_world_file_in_same_edition_not_current_link(tmp_path):
    label = "2025_2026-02-24"
    versions = tmp_path / "data" / "orto" / "cz_sjtsk" / "versions" / "CTES" / "96"
    image = versions / f"{label}_aaaabbbb" / "CTES96.jpg"
    world = versions / f"{label}_bbbbcccc" / "CTES96.jgw"
    image.parent.mkdir(parents=True)
    world.parent.mkdir(parents=True)
    with rasterio.open(
        image, "w", driver="JPEG", height=2, width=2, count=1, dtype="uint8"
    ) as dataset:
        dataset.write(np.zeros((1, 2, 2), dtype="uint8"))
    world.write_text("2\n0\n0\n-2\n-450001\n-1114999\n")
    metadata = {
        "schema": "kartograf-meta/1",
        "country": "CZ",
        "horizontal_crs": "EPSG:5514",
        "request": {"sheet": "CTES96"},
    }
    for path in (image, world):
        Path(f"{path}.meta.json").write_text(json.dumps(metadata))

    def version_entry(path):
        return StoreEntry(
            kind="version",
            segment="orto/cz_sjtsk",
            hierarchy="CTES/96",
            name=path.name,
            path=path,
            version_path=None,
            label=label,
            sha8=path.parent.name[-8:],
            sidecar=read_sidecar(path),
            problem=None,
        )

    jpeg_fp = file_footprint(version_entry(image))
    assert jpeg_fp.source == "header"
    assert jpeg_fp.native == BBox(-450002, -1115002, -449998, -1114998, "EPSG:5514")
    assert file_footprint(version_entry(world)) == jpeg_fp
    duplicate = versions / f"{label}_ccccdddd" / world.name
    duplicate.parent.mkdir()
    duplicate.write_text("2\n0\n0\n-2\n-999999\n-999999\n")
    assert file_footprint(version_entry(image)) is None


def test_gpkg_union_of_layers_from_immutable_metadata(tmp_path, monkeypatch):
    entry = _entry(tmp_path, "unit.gpkg")
    _gpkg_header(
        entry.path, [(500000, 300000, 501000, 301000), (499000, 300500, 500500, 302000)]
    )

    connect = sqlite3.connect
    seen = []

    def read_only(location, **kwargs):
        assert "mode=ro&immutable=1" in location and kwargs["uri"] is True
        seen.append(location)
        return connect(location, **kwargs)

    # Record the actual mode without changing SQLite's file-reading behavior.
    monkeypatch.setattr(store_geometry.sqlite3, "connect", read_only)
    before = entry.path.stat().st_mtime_ns
    fp = file_footprint(entry)
    assert fp.source == "header" and seen
    assert fp.native == BBox(499000, 300000, 501000, 302000, "EPSG:2180")
    assert entry.path.stat().st_mtime_ns == before
    assert not list(entry.path.parent.glob("*.gpkg-*"))


@pytest.mark.parametrize("suffix", ["las", "laz"])
def test_las_laz_header_extent_without_point_data(tmp_path, suffix):
    header = bytearray(227)
    header[:4] = b"LASF"
    header[24:26] = bytes((1, 2))
    struct.pack_into("<H", header, 94, 227)
    struct.pack_into("<I", header, 107, 2)
    struct.pack_into("<4d", header, 179, 501000, 500000, 302000, 301000)
    entry = _entry(tmp_path, f"tile.{suffix}", body=header)
    fp = file_footprint(entry)
    assert fp.source == "header"
    assert fp.native == BBox(500000, 301000, 501000, 302000, "EPSG:2180")


def test_las_14_extended_point_count_and_empty_file(tmp_path):
    header = bytearray(375)
    header[:4] = b"LASF"
    header[24:26] = bytes((1, 4))
    struct.pack_into("<H", header, 94, 375)
    struct.pack_into("<4d", header, 179, 501000, 500000, 302000, 301000)
    entry = _entry(tmp_path, "tile.laz", body=header)
    assert file_footprint(entry) is None
    struct.pack_into("<Q", header, 247, 2)
    entry.path.write_bytes(header)
    assert file_footprint(entry).native == BBox(
        500000, 301000, 501000, 302000, "EPSG:2180"
    )


def test_missing_georeference_and_country_archive_have_no_guessed_extent(tmp_path):
    entry = _entry(tmp_path, "pl.zip", hierarchy="country", body=b"archive")
    assert file_footprint(entry) is None
    raw = _entry(
        tmp_path,
        "tile.asc",
        crs=None,
        body=b"ncols 2\nnrows 2\nxllcorner 0\nyllcorner 0\ncellsize 1\n",
    )
    assert file_footprint(raw) is None


def test_wgs84_envelope_densifies_non_linear_edge(tmp_path, monkeypatch):
    entry = _entry(
        tmp_path,
        "country.zip",
        hierarchy="country",
        request={"bbox": [0, 0, 2, 2], "bbox_crs": "EPSG:3857"},
    )

    class Curved:
        def transform(self, xs, ys):
            return xs, ys + ys * (2 - ys)

    monkeypatch.setattr(
        "kartograf.store_geometry.pinned_transform", lambda *_: Curved()
    )
    fp = file_footprint(entry)
    assert fp.wgs84.max_y > 2.2  # a four-corner envelope would stop at 2


def test_crs84_request_is_the_wgs84_envelope_without_an_operation(
    tmp_path, monkeypatch
):
    """E2E 0.8.0 N-P2-1: the files of PRNG and of the special PRG boundaries carry
    ``bbox_crs`` = ``OGC:CRS84``, the longitude/latitude WGS 84 of ``EPSG:4326``
    (the same numbers). PROJ 9.8.1 gives that axis swap an unknown accuracy, the
    policy rejected it and ``file_footprint`` raised for every such file."""
    asked = []

    def pinned(src, dst):
        asked.append((src, dst))
        raise TransformUnavailableError("jak PROJ 9.8.1 dla zamiany osi")

    monkeypatch.setattr("kartograf.store_geometry.pinned_transform", pinned)
    area = [19.93, 50.055, 19.945, 50.065]
    entry = _entry(
        tmp_path,
        "19.93_50.055_19.945_50.065.gpkg",
        crs="OGC:CRS84",
        request={"bbox": area, "bbox_crs": "OGC:CRS84"},
    )

    assert file_footprint(entry) == Footprint(
        BBox(*area, "OGC:CRS84"), BBox(*area, "EPSG:4326"), "request"
    )
    assert asked == []
    # another datum is no axis swap: ETRS89 still needs an operation of the policy
    etrs = _entry(
        tmp_path,
        "etrs.gpkg",
        request={"bbox": area, "bbox_crs": "EPSG:4258"},
    )
    assert file_footprint(etrs) is None
    assert asked == [("EPSG:4258", "EPSG:4326")]


def test_crs84_geopackage_header_is_the_wgs84_envelope(tmp_path):
    """The header of the same files: a GeoPackage in ``OGC:CRS84`` as GDAL writes
    it (its own SRS, ``NONE:100000`` with the CRS84 WKT)."""
    entry = _entry(tmp_path, "names.gpkg", crs="OGC:CRS84")
    points = [
        struct.pack("<BIdd", 1, 1, x, y) for x, y in ((19.93, 50.055), (19.94, 50.06))
    ]
    write_features(
        entry.path,
        geometry=np.array(points, dtype=object),
        field_data=[],
        fields=[],
        geometry_type="Point",
        crs="OGC:CRS84",
        driver="GPKG",
        layer="prng",
    )

    fp = file_footprint(entry)

    assert fp.source == "header"
    assert _coords(fp.wgs84) == pytest.approx((19.93, 50.055, 19.94, 50.06))
    assert fp.wgs84.crs == "EPSG:4326"


@pytest.mark.parametrize("failure", [TransformUnavailableError, TransformError])
def test_a_source_without_a_safe_operation_falls_through_to_the_next(
    tmp_path, monkeypatch, failure
):
    """E2E 0.8.0 N-P2-1: ``file_footprint`` took the first source and raised when
    its envelope could not be moved to WGS84; the header of the file was never
    read. A file with no source left has no footprint, not an exception."""
    real = pinned_transform

    def pinned(src, dst):
        if src == "EPSG:3857":
            raise failure("brak operacji")
        return real(src, dst)

    monkeypatch.setattr("kartograf.store_geometry.pinned_transform", pinned)
    request = {"bbox": [2000000, 6400000, 2001000, 6401000], "bbox_crs": "EPSG:3857"}
    tiff = _entry(tmp_path, "tile.tif", request=request)
    with rasterio.open(
        tiff.path,
        "w",
        driver="GTiff",
        height=3,
        width=2,
        count=1,
        dtype="uint8",
        crs="EPSG:2180",
        transform=from_origin(500000, 300000, 10, 20),
    ):
        pass

    fp = file_footprint(tiff)
    assert fp.source == "header" and fp.native == BBox(
        500000, 299940, 500020, 300000, "EPSG:2180"
    )

    assert file_footprint(_entry(tmp_path, "pl.zip", request=request)) is None


def test_pinned_transform_is_offline_and_rejects_unsafe_operations(monkeypatch):
    from kartograf.transform import crs as transforms

    constructor = transforms.TransformerGroup

    def checking(*args, **kwargs):
        assert kwargs["allow_ballpark"] is False and kwargs["always_xy"] is True
        assert transforms.network.is_network_enabled() is False
        return constructor(*args, **kwargs)

    monkeypatch.setattr(transforms, "TransformerGroup", checking)
    monkeypatch.setattr(store_geometry, "_LOCAL", threading.local())
    result = pinned_transform("EPSG:5514", "EPSG:4326")
    assert "S-JTSK to WGS 84 (1)" in result.description
    assert result.accuracy_m == 1.0
    x, y = result.transform(-598000, -1160000)
    assert 10 < x < 20 and 45 < y < 55
    monkeypatch.setattr(
        transforms,
        "TransformerGroup",
        lambda *args, **kwargs: SimpleNamespace(transformers=[]),
    )
    with pytest.raises(TransformUnavailableError):
        pinned_transform("EPSG:2180", "EPSG:4326")


def test_pinned_transform_is_built_once_per_thread(monkeypatch):
    """pyproj operations of a TransformerGroup are not thread-safe: every
    thread gets its own, reused on the next call in that thread."""
    monkeypatch.setattr(store_geometry, "_LOCAL", threading.local())
    here = pinned_transform("EPSG:2180", "EPSG:4326")
    assert pinned_transform("EPSG:2180", "EPSG:4326") is here
    elsewhere: list = []
    worker = threading.Thread(
        target=lambda: elsewhere.append(pinned_transform("EPSG:2180", "EPSG:4326"))
    )
    worker.start()
    worker.join()
    assert elsewhere[0] is not here
    assert elsewhere[0].description == here.description


def test_footprints_and_transforms_are_safe_from_a_thread_pool(tmp_path, monkeypatch):
    """Archiwista calls ``file_footprint`` and ``pinned_transform`` from a
    thread pool with one shared ``cache`` dict: every thread gets the same
    results as a sequential run and its own transform object, and the store's
    boundary package is read once for all of them."""
    import pyogrio.raw

    monkeypatch.setattr(store_geometry, "_LOCAL", threading.local())
    reads: list[str] = []
    read = pyogrio.raw.read

    def counted(source, **kwargs):
        reads.append(source)
        return read(source, **kwargs)

    monkeypatch.setattr(pyogrio.raw, "read", counted)
    _prg_package(tmp_path / "data")
    tiff = _entry(tmp_path, "tile.tif")
    with rasterio.open(
        tiff.path,
        "w",
        driver="GTiff",
        height=3,
        width=2,
        count=1,
        dtype="uint8",
        crs="EPSG:2180",
        transform=from_origin(500000, 300000, 10, 20),
    ):
        pass
    entries = [
        _entry(
            tmp_path,
            "18.9_50_19_50.1.tif",
            request={"bbox": [18.9, 50.0, 19.0, 50.1], "bbox_crs": "EPSG:4326"},
        ),
        _entry(
            tmp_path,
            "N-34-130-D-d-2-4.asc",
            hierarchy="N-34/130/D/d/2/4",
            request={"sheet": "N-34-130-D-d-2-4"},
        ),
        _entry(
            tmp_path,
            "6.179.12.20.asc",
            hierarchy="6/179/12/20",
            crs="EPSG:2177",
            request={"sheet": "6.179.12.20"},
        ),
        _entry(
            tmp_path,
            "302_5550.zip",
            hierarchy="sheets",
            country="CZ",
            crs="EPSG:3045",
            request={"sheet": "302_5550"},
        ),
        tiff,
        _entry(tmp_path, "1465.zip", hierarchy="teryt", request={"teryt": "1465"}),
        _county_file(tmp_path, "1261.gpkg", _FAR_COUNTY),
    ]
    square = [[630000, 480000], [660000, 480000], [660000, 500000], [630000, 500000]]
    square.append(square[0])
    cache = {
        ("teryt", "1465"): UnitExtent(
            BBox(630000, 480000, 660000, 500000, "EPSG:2180"),
            {"type": "Polygon", "coordinates": [square]},
        )
    }
    # (src, dst, lon, lat) inside the area of each operation (PL, CZ)
    pairs = [
        (
            "EPSG:4326",
            "EPSG:2180",
            np.linspace(14.2, 24.1, 50),
            np.linspace(49, 54.8, 50),
        ),
        (
            "EPSG:4326",
            "EPSG:5514",
            np.linspace(12.2, 18.8, 50),
            np.linspace(48.6, 51, 50),
        ),
    ]

    def run() -> tuple[list, list]:
        footprints = [file_footprint(entry, cache=cache) for entry in entries]
        points = [pinned_transform(s, d).transform(x, y) for s, d, x, y in pairs]
        return footprints, points

    expected: list = []
    reference = threading.Thread(target=lambda: expected.append(run()))
    reference.start()
    reference.join()
    footprints, points = expected[0]
    assert [fp.source for fp in footprints] == [
        "request",
        "sheet",
        "sheet",
        "sheet",
        "header",
        "unit",
        "header",
    ]
    assert [fp.unit for fp in footprints[-2:]] == [("teryt", "1465"), ("teryt", "1261")]
    assert all(fp.outline is not None for fp in footprints[-2:])

    workers = 8
    start = threading.Barrier(workers)
    objects: dict[int, object] = {}
    lock = threading.Lock()

    def job(_: int) -> tuple[list, list]:
        start.wait()  # the first builds of every thread overlap
        result = [run() for _ in range(5)]
        with lock:
            objects[threading.get_ident()] = pinned_transform("EPSG:4326", "EPSG:2180")
        return result[-1]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(job, range(workers)))

    for got_footprints, got_points in results:
        assert got_footprints == footprints
        for got, want in zip(got_points, points, strict=True):
            np.testing.assert_array_equal(got, want)
    assert len({id(obj) for obj in objects.values()}) == len(objects) == workers
    assert set(cache) == {("teryt", "1465"), ("teryt", "1261")}
    assert len(reads) == 1


def test_unit_indexes_are_opt_in_and_cached_in_memory(tmp_path, monkeypatch):
    from kartograf.providers.cuzk import client, sheets

    calls = {"prg": 0, "ruian": 0, "sm5": 0}

    def prg(code):
        assert code == "1465"
        calls["prg"] += 1
        return UnitExtent(BBox(500000, 300000, 501000, 301000, "EPSG:2180"))

    def query(self, endpoint, layer, **kwargs):
        calls["ruian"] += 1
        assert endpoint.endswith("RUIAN/MapServer") and layer == 7
        assert kwargs["where"] == "kod=623164" and kwargs["out_sr"] == "EPSG:5514"
        return [
            {
                "attributes": {"kod": 623164},
                "geometry": {
                    "rings": [
                        [
                            [-450000, -1110000],
                            [-449000, -1110000],
                            [-449000, -1109000],
                            [-450000, -1110000],
                        ]
                    ]
                },
            }
        ]

    def sm5(self, code):
        calls["sm5"] += 1
        assert code == "CTES96"
        return SimpleNamespace(
            bbox=BBox(-455000, -1115000, -450000, -1110000, "EPSG:5514")
        )

    monkeypatch.setattr(store_geometry, "_teryt_extent", prg)
    monkeypatch.setattr(client.CuzkClient, "query", query)
    monkeypatch.setattr(sheets.SheetIndex, "sm5_sheet", sm5)
    cases = [
        (
            _entry(tmp_path, "1465.zip", hierarchy="teryt", request={"teryt": "1465"}),
            "teryt",
            "prg",
        ),
        (
            _entry(
                tmp_path,
                "623164.zip",
                hierarchy="ku",
                country="CZ",
                request={"ku": "623164"},
            ),
            "ku",
            "ruian",
        ),
        (
            _entry(
                tmp_path,
                "CTES96.zip",
                hierarchy="CTES/96",
                country="CZ",
                request={"sheet": "CTES96"},
            ),
            "sm5",
            "sm5",
        ),
    ]
    memory: dict[tuple[str, str], UnitExtent] = {}
    for entry, kind, method in cases:
        assert file_footprint(entry, cache=memory) is None
        assert calls[method] == 0
        first = file_footprint(entry, network=True, cache=memory)
        assert first.source == "unit"
        assert first.native == memory[(kind, entry.path.stem)].bbox
        assert first.wgs84.crs == "EPSG:4326"
        assert file_footprint(entry, network=True, cache=memory) == first
        # A known unit needs no network: offline scans keep the extent.
        assert file_footprint(entry, cache=memory) == first
        assert calls[method] == 1
    # The SM5 sheet is no unit with a boundary; the KU's rings are its outline.
    assert memory[("sm5", "CTES96")].outline is None
    assert memory[("ku", "623164")].outline["type"] == "Polygon"


def test_prg_wfs_unit_query_uses_filtered_real_protocol(tmp_path, monkeypatch):
    from kartograf.transport import http

    entry = _entry(tmp_path, "1465.zip", hierarchy="teryt", request={"teryt": "1465"})
    response = b"""<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"
      xmlns:ms="http://mapserver.gis.umn.edu/mapserver"
      xmlns:gml="http://www.opengis.net/gml/3.2" numberMatched="1" numberReturned="1">
      <wfs:member><ms:A02_Granice_powiatow><ms:JPT_KOD_JE>1465</ms:JPT_KOD_JE>
      <gml:boundedBy><gml:Envelope srsName="urn:ogc:def:crs:EPSG::2180">
      <gml:lowerCorner>300000 500000</gml:lowerCorner>
      <gml:upperCorner>301000 501000</gml:upperCorner>
      </gml:Envelope></gml:boundedBy></ms:A02_Granice_powiatow></wfs:member>
      </wfs:FeatureCollection>"""

    def request(session, url, *, params, **kwargs):
        assert "PRG/WFS/AdministrativeBoundaries" in url
        assert params["TYPENAMES"] == "ms:A02_Granice_powiatow"
        assert "JPT_KOD_JE" in params["FILTER"] and "1465" in params["FILTER"]
        return SimpleNamespace(content=response)

    monkeypatch.setattr(http, "get_with_retry", request)
    fp = file_footprint(entry, network=True)
    assert fp.source == "unit"
    assert fp.native == BBox(500000, 300000, 501000, 301000, "EPSG:2180")
    # An answer without geometry keeps its envelope and draws no outline.
    assert fp.unit == ("teryt", "1465") and fp.outline is None


def test_broken_network_source_does_not_invent_extent(tmp_path, monkeypatch):
    from kartograf.providers.cuzk import client

    entry = _entry(tmp_path, "623164.zip", hierarchy="ku", country="CZ")
    monkeypatch.setattr(client.CuzkClient, "query", lambda *_a, **_kw: [])
    assert file_footprint(entry, network=True) is None

    def unavailable(*args, **kwargs):
        raise DownloadError("unavailable")

    monkeypatch.setattr(client.CuzkClient, "query", unavailable)
    with pytest.raises(DownloadError, match="unavailable"):
        file_footprint(entry, network=True)


def test_sm5_sheet_unknown_to_the_index_has_no_extent(tmp_path, monkeypatch):
    """Like an unknown TERYT or KU: no footprint, not an error."""
    from kartograf.providers.cuzk import client

    entry = _entry(
        tmp_path,
        "CTES96.zip",
        hierarchy="CTES/96",
        country="CZ",
        request={"sheet": "CTES96"},
    )
    monkeypatch.setattr(client.CuzkClient, "query", lambda *_a, **_kw: [])
    assert file_footprint(entry, network=True) is None


def test_prg_unit_query_identifies_itself_as_kartograf(tmp_path, monkeypatch):
    from kartograf import __version__
    from kartograf.transport import http

    entry = _entry(tmp_path, "1465.zip", hierarchy="teryt", request={"teryt": "1465"})
    seen = []

    def request(session, url, **kwargs):
        seen.append(session.headers["User-Agent"])
        return SimpleNamespace(
            content=b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"'
            b' numberMatched="0" numberReturned="0"/>'
        )

    monkeypatch.setattr(http, "get_with_retry", request)
    assert file_footprint(entry, network=True) is None
    assert seen == [f"kartograf/{__version__}"]


def _las_header(min_x, min_y, max_x, max_y) -> bytes:
    header = bytearray(227)
    header[:4] = b"LASF"
    header[24:26] = bytes((1, 2))
    struct.pack_into("<H", header, 94, 227)
    struct.pack_into("<I", header, 107, 2)
    struct.pack_into("<4d", header, 179, max_x, min_x, max_y, min_y)
    return bytes(header)


_TILE_REQUEST = {  # the AREA a tile was selected for (100 x 100 m), not the tile
    "bbox": [566000, 243000, 566100, 243100],
    "bbox_crs": "EPSG:2180",
    "year": 2025,
}


@pytest.mark.parametrize("key", ["tile_sheet", "godlo_kafla"])
def test_laz_tile_extent_is_its_header_not_the_area_of_the_request(tmp_path, key):
    """E2E 0.8.0 P2-2: ``request.bbox`` of a LAZ tile is the area it was selected
    for; ``godlo_kafla`` is the key of sidecars written before ADR-031."""
    entry = _entry(
        tmp_path,
        "83134_1728146_M-34-64-D-d-1-4-4-1.laz",
        hierarchy="M-34/64/D/d/1/4/4/1",
        request=_TILE_REQUEST,
        extra={key: "M-34-64-D-d-1-4-4-1"},
        body=_las_header(565977.27, 242585.65, 566542.61, 243171.5),
    )
    fp = file_footprint(entry)
    assert fp.source == "header"
    assert _coords(fp.native) == (565977.27, 242585.65, 566542.61, 243171.5)
    assert 19.92 < fp.wgs84.min_x < fp.wgs84.max_x < 19.93


def test_laz_tile_without_a_readable_header_has_no_extent_not_its_area(tmp_path):
    entry = _entry(
        tmp_path,
        "83134_1728146_M-34-64-D-d-1-4-4-1.laz",
        hierarchy="M-34/64/D/d/1/4/4/1",
        request=_TILE_REQUEST,
        extra={"tile_sheet": "M-34-64-D-d-1-4-4-1"},
        body=b"LASF",
    )
    assert file_footprint(entry) is None


# --- the boundaries of unit files (ADR-065) ---------------------------------------

_PRG_ANSWER = FIXTURES / "gugik_prg" / "real_2026_12_06" / "prg_a02_2262.xml"
_RUIAN_ANSWER = FIXTURES / "cuzk" / "real_2026_12_06" / "ruian_7_where_623164.json"
# An outline is simplified with a 10 m tolerance, which GEOS may exceed next to the
# start of a ring (10.8 m on ``_COUNTY``, up to 15.2 m on the PRG counties of
# 2026-12): a drawn unit lies within 20 m of its boundary.
_NEAR_M = 20.0


def _distance_m(outline: dict, unit, crs: str) -> float:
    """Hausdorff distance (m) of a WGS84 outline from a unit given in ``crs``."""
    drawn = _moved(shape(outline), "EPSG:4326", crs)
    return float(shapely.hausdorff_distance(drawn.boundary, unit.boundary))


def _ku_file(root: Path, code: str) -> StoreEntry:
    return _entry(
        root,
        f"{code}.zip",
        hierarchy="ku",
        country="CZ",
        crs="EPSG:5514",
        request={"ku": code},
        segment="cadastre/cz_cadastral-map_shp",
    )


def _counted_reads(monkeypatch) -> list[dict]:
    """Record the arguments of every GDAL vector read (``pyogrio.raw.read``)."""
    import pyogrio.raw

    reads: list[dict] = []
    read = pyogrio.raw.read

    def counted(source, **kwargs):
        reads.append({"source": source, **kwargs})
        return read(source, **kwargs)

    monkeypatch.setattr(pyogrio.raw, "read", counted)
    return reads


def test_unit_file_keeps_its_envelope_and_gets_its_county_from_the_store(tmp_path):
    """A BDOT10k GeoPackage of a county: the envelope stays that of its header, the
    outline is the county of the store's PRG package simplified with a 10 m
    tolerance, and the cache keeps the county for the next scan."""
    _prg_package(tmp_path / "data")
    cache: dict[tuple[str, str], UnitExtent] = {}

    fp = file_footprint(_county_file(tmp_path), cache=cache)

    alone = file_footprint(_county_file(tmp_path / "no-package"))
    assert (fp.native, fp.wgs84, fp.source) == (alone.native, alone.wgs84, "header")
    assert fp.unit == alone.unit == ("teryt", "1465")
    assert alone.outline is None  # no package, cache or network: no boundary known
    assert fp.outline["type"] == "Polygon"
    exterior = fp.outline["coordinates"][0]
    assert 20 < len(exterior) < 500  # the 2,000 points simplified
    assert shapely.LinearRing(exterior).is_ccw
    assert all(round(value, 7) == value for point in exterior for value in point)
    assert json.loads(json.dumps(fp.outline)) == fp.outline
    assert _distance_m(fp.outline, _COUNTY, "EPSG:2180") <= _NEAR_M
    unit = cache[("teryt", "1465")]
    assert unit.bbox.crs == "EPSG:2180"
    assert _coords(unit.bbox) == pytest.approx(_COUNTY.bounds, abs=0.01)
    planar = shape(unit.outline)
    assert shapely.hausdorff_distance(planar.boundary, _COUNTY.boundary) <= _NEAR_M


def test_a_boundary_package_is_read_once_per_process(tmp_path, monkeypatch):
    """The next file of the same or another county reads nothing; a new version of
    the package at its standard path is read again. Nothing is extracted."""
    package = _prg_package(tmp_path / "data")
    reads = _counted_reads(monkeypatch)
    county = _county_file(tmp_path)
    far = _entry(
        tmp_path, "1261.zip", hierarchy="teryt", segment="landcover/pl_bdot10k_shp"
    )
    files = sorted(tmp_path.rglob("*"))

    first = file_footprint(county)

    assert [read["source"] for read in reads] == [
        f"/vsizip/{package}/A02_Granice_powiatow.shp"
    ]
    assert file_footprint(county) == first
    other = file_footprint(far)
    assert other.source == "unit" and other.outline is not None
    assert _coords(other.native) == pytest.approx(_FAR_COUNTY.bounds, abs=0.01)
    assert len(reads) == 1
    assert sorted(tmp_path.rglob("*")) == files
    os.utime(package, ns=(0, 0))  # another version at the standard path
    assert file_footprint(county) == first
    assert len(reads) == 2


def test_threads_share_one_read_of_a_boundary_package(tmp_path, monkeypatch):
    """Eight threads ask at once for the counties of a package nobody has read:
    one read, and every thread gets the footprint a single call gets."""
    _prg_package(tmp_path / "data")
    reads = _counted_reads(monkeypatch)
    files = [_county_file(tmp_path), _county_file(tmp_path, "1261.gpkg", _FAR_COUNTY)]
    workers = 8
    start = threading.Barrier(workers)

    def job(index: int) -> Footprint | None:
        start.wait()
        return file_footprint(files[index % 2])

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(job, range(workers)))

    assert len(reads) == 1
    assert results[0::2] == [results[0]] * 4 and results[1::2] == [results[1]] * 4
    assert results[:2] == [file_footprint(entry) for entry in files]
    assert all(fp is not None and fp.outline is not None for fp in results)


def test_a_cached_unit_is_outlined_without_its_package(tmp_path):
    _prg_package(tmp_path / "data")
    cache: dict[tuple[str, str], UnitExtent] = {}
    first = file_footprint(_county_file(tmp_path), cache=cache)

    again = file_footprint(_county_file(tmp_path / "no-package"), cache=cache)

    assert again == first and again.outline is not None


def test_a_sidecar_code_of_a_far_county_draws_no_outline(tmp_path):
    """The sidecar names a county far from the file: the file keeps its envelope
    and its unit, and that county's boundary is not drawn on it."""
    _prg_package(tmp_path / "data")
    cache: dict[tuple[str, str], UnitExtent] = {}

    fp = file_footprint(_county_file(tmp_path, request={"teryt": "1261"}), cache=cache)

    assert fp.source == "header" and fp.unit == ("teryt", "1261")
    assert fp.outline is None
    assert cache[("teryt", "1261")].outline is not None


@pytest.mark.parametrize(("shift", "drawn"), [(0.3, True), (0.6, False)])
def test_an_outline_is_drawn_when_it_covers_half_of_the_smaller_envelope(
    tmp_path, shift, drawn
):
    """The file's envelope moved east by a share of its width: 70 % of the county's
    envelope still overlaps it, 40 % does not."""
    _prg_package(tmp_path / "data")
    min_x, _, max_x, _ = _COUNTY.bounds
    offset = np.array([shift * (max_x - min_x), 0.0])
    entry = _county_file(
        tmp_path, county=shapely.transform(_COUNTY, lambda xy: xy + offset)
    )

    fp = file_footprint(entry)

    assert fp.unit == ("teryt", "1465")
    assert (fp.outline is not None) is drawn


def test_a_voivodeship_file_takes_the_voivodeship_layer(tmp_path):
    """A 2-digit TERYT code is a voivodeship: ``A01_Granice_wojewodztw``."""
    _prg_package(tmp_path / "data")
    cache: dict[tuple[str, str], UnitExtent] = {}
    entry = _entry(
        tmp_path,
        "14.zip",
        hierarchy="teryt",
        request={"teryt": "14"},
        segment="landcover/pl_bdoo_2023",
    )

    fp = file_footprint(entry, cache=cache)

    assert fp.source == "unit" and fp.unit == ("teryt", "14")
    assert fp.native == cache[("teryt", "14")].bbox
    assert _coords(fp.native) == pytest.approx(_VOIVODESHIP.bounds, abs=0.01)
    assert _distance_m(fp.outline, _VOIVODESHIP, "EPSG:2180") <= _NEAR_M


def test_a_ku_file_reads_only_its_territory_of_the_ruian_package(tmp_path, monkeypatch):
    """``KATUZE_P`` holds 13,073 KUs: its codes are read once without geometry,
    then the feature of the one KU; a KU it does not hold has no extent."""
    _ruian_package(tmp_path / "data")
    reads = _counted_reads(monkeypatch)

    fp = file_footprint(_ku_file(tmp_path, "623164"))

    assert fp.source == "unit" and fp.unit == ("ku", "623164")
    assert fp.native.crs == "EPSG:5514"
    assert _coords(fp.native) == pytest.approx(_KU.bounds, abs=0.01)
    assert _distance_m(fp.outline, _KU, "EPSG:5514") <= _NEAR_M
    assert [read.get("read_geometry", True) for read in reads] == [False, True]
    assert reads[1]["fids"] == [0]
    assert file_footprint(_ku_file(tmp_path, "999999")) is None
    assert len(reads) == 2


def test_an_unusable_boundary_gives_no_outline_and_no_error(tmp_path):
    """A damaged package or a damaged outline in the cache: the file keeps its
    envelope and its unit, without an outline."""
    package = tmp_path / "data" / "boundaries" / "pl_prg_shp" / "country" / "pl.zip"
    package.parent.mkdir(parents=True)
    package.write_bytes(b"PK\x03\x04 damaged")
    damaged = UnitExtent(
        BBox(*_COUNTY.bounds, "EPSG:2180"),
        {"type": "Polygon", "coordinates": [[[0, 0]]]},
    )

    from_package = file_footprint(_county_file(tmp_path))
    from_cache = file_footprint(
        _county_file(tmp_path / "cached"), cache={("teryt", "1465"): damaged}
    )

    for fp in (from_package, from_cache):
        assert fp.source == "header" and fp.unit == ("teryt", "1465")
        assert fp.outline is None


def test_prg_index_answer_gives_the_county_boundary(tmp_path, monkeypatch):
    """The recorded GetFeature of Gdynia (a MultiSurface of two polygons): the
    county's envelope and boundary go into the cache; a GeoPackage of the county
    keeps its header and asks the index for its outline."""
    from kartograf.providers.pl.prg import _feature_collection, feature_geometry
    from kartograf.transport import http

    url, recorded = _recorded_request(_PRG_ANSWER)
    asked: list[str] = []

    def replay(session, address, *, params, **kwargs):
        assert (address, params) == (url, recorded)
        asked.append(address)
        return recorded_response(_PRG_ANSWER)

    monkeypatch.setattr(http, "get_with_retry", replay)
    answer = _feature_collection(_PRG_ANSWER.read_bytes())
    member = answer.find("{http://www.opengis.net/wfs/2.0}member")
    county = shape(feature_geometry(member[0], "ms:A02_Granice_powiatow"))
    package = _entry(
        tmp_path,
        "2262.zip",
        hierarchy="teryt",
        request={"teryt": "2262"},
        segment="landcover/pl_bdot10k_shp",
    )
    cache: dict[tuple[str, str], UnitExtent] = {}

    fp = file_footprint(package, network=True, cache=cache)

    assert fp.source == "unit" and fp.unit == ("teryt", "2262")
    assert fp.native == BBox(
        458427.754663, 728860.48821, 494188.34613, 751216.680583, "EPSG:2180"
    )
    assert cache[("teryt", "2262")].bbox == fp.native
    assert fp.outline["type"] == "MultiPolygon"
    assert len(fp.outline["coordinates"]) == 2
    assert _distance_m(fp.outline, county, "EPSG:2180") <= _NEAR_M
    gpkg = file_footprint(
        _county_file(tmp_path / "other", "2262.gpkg", county), network=True
    )
    assert gpkg.source == "header" and gpkg.outline == fp.outline
    assert len(asked) == 2


def test_ruian_index_answer_gives_the_ku_boundary(tmp_path, monkeypatch):
    """The recorded layer-7 answer of KU 623164: its ring (an ArcGIS exterior,
    clockwise) becomes a counter-clockwise outline, the envelope that of the
    ring."""
    from kartograf.providers.cuzk import client

    url, recorded = _recorded_request(_RUIAN_ANSWER)

    def replay(session, address, *, params, **kwargs):
        assert (address, params) == (url, recorded)
        response = recorded_response(_RUIAN_ANSWER)
        response.json.return_value = json.loads(response.content)
        return response

    monkeypatch.setattr(client, "get_with_retry", replay)
    ring = json.loads(_RUIAN_ANSWER.read_bytes())["features"][0]["geometry"]["rings"][0]
    cache: dict[tuple[str, str], UnitExtent] = {}

    fp = file_footprint(_ku_file(tmp_path, "623164"), network=True, cache=cache)

    assert fp.source == "unit" and fp.unit == ("ku", "623164")
    assert _coords(fp.native) == shapely.Polygon(ring).bounds
    assert cache[("ku", "623164")].bbox == fp.native
    assert not shapely.LinearRing(ring).is_ccw
    assert fp.outline["type"] == "Polygon"
    assert shapely.LinearRing(fp.outline["coordinates"][0]).is_ccw
    assert _distance_m(fp.outline, shapely.Polygon(ring), "EPSG:5514") <= _NEAR_M
