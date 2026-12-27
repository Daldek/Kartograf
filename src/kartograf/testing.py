"""Offline fixtures of the formats Kartograf writes and other projects read.

Projects that read a Kartograf store (``iter_store``, ``read_sidecar``, the
``kartograf-meta/1`` sidecars) test their readers against instances built here
instead of hand-written copies of the formats. Everything is produced by the REAL
writers of the library (``fetch_version`` / ``commit_version`` for the versions,
``ensure_link`` for the standard and ``full_sheet/`` paths, ``emit_sidecar`` for the
sidecars), so a fixture cannot drift from the format: a change of a format changes
the fixture, and the consumer's contract test sees it when it moves to the new
Kartograf version.

Nothing here touches the network and the output is deterministic: every
timestamp comes from the library clock seam (``kartograf._clock``), driven
by a fixed instant for the duration of a build, so two builds with the same
arguments give byte-identical files (the ``kartograf_version`` recorded in
the sidecars is that of the installed Kartograf).

The fixture store (variant ``complete``)::

    nmt/pl_1992_1m_evrf2007/                 PL NMT 1 m, ASC sheet N-34-130-D-d-2-4
        N-34/130/D/d/2/4/N-34-130-D-d-2-4.asc        standard path (hard link)
        full_sheet/N-34/130/D/d/2/4/N-34-130-D-d-2-4.asc
        versions/N-34/130/D/d/2/4/
            2022-05-10_83233_<sha8>/                 campaign 1, new content
            2025-01-30_84020_<sha8>/                 campaign 2, new content
            2025-06-02_84500_<sha8>/                 campaign 3, same bytes as 2
    nmt/cz_dmr4g_bpv/                        CZ DMR 4G, GeoTIFF sheet CTES96
        CTES/96/CTES96.tif, versions/CTES/96/<date>_<sha8>/CTES96.tif

Every data file has a ``<name>.meta.json`` sidecar next to it. The standard
path and ``full_sheet/`` path link (hard link) to the newest version, the
third PL version is a ``relabeled`` hard link of the second one (same
content, new label).

The PGW store (``build_pgw_store``, ADR-059)::

    hydro/pl_pgw_gdb/                        the national IIaPGW geodatabase archive
        country/pl.zip                               standard path (hard link)
        versions/country/2023-09-15_<sha8>/pl.zip    the edition 2023-09-15
    hydro/pl_pgw_pgw-wp/                     the GeoPackage of PGW_AREA, --layers PGW_WP
        bbox/380000_540000_390000_550000.gpkg        standard path (hard link)
        versions/bbox/2023-09-15_<sha8>/380000_540000_390000_550000.gpkg

Its archive (``build_pgw_archive``) is a tiny File Geodatabase in a ZIP with the
published structure of the real one: the geodatabase name of the edition, the
feature datasets ``PGW_WP``, ``JCWPd`` and ``SIG`` with their 25 spatial layers
(identifier and geometry columns, fields, the ESRI definition of the CS92 grid)
and the attribute table ``Charakterystyka_JCWP``, recorded from the archive of
2023-09-15 in ``_data/pgw_geodatabase.json`` (``scripts/build_pgw_geodatabase.py``).
Its features are fictional and lie around ``PGW_AREA``; the archive is stored by
the job of ``hydro download --whole-country`` itself, served from memory, and the
GeoPackage is what ``hydro download --bbox <PGW_AREA> --layers PGW_WP`` (the
request of Hydrograf) writes from that stored archive.

The CAMELS-PL store (``build_camels_store``, ADR-062)::

    hydro/pl_camels/                         the files of a CAMELS-PL release
        country/pl_catchments.gpkg                   standard path (hard link)
        country/pl_gauging-stations.gpkg             standard path (hard link)
        versions/country/2026-10-07_<sha8>/pl_catchments.gpkg
        versions/country/2026-10-07_<sha8>/pl_gauging-stations.gpkg

Its archives (``build_camels_archive``) have the layout of the published ZIPs of
releases 2.0.0 to 2.2.0 (the root ``CAMELS_PL_2.0/``, ``CAMELS_PL_2.1/`` or
``CAMELS_PL_2.2.0/``, the members the registry names, the ``.prj`` beside each
GeoPackage) and the same two tiny GeoPackages in each, as the published releases
hold the same bytes: the layers ``CAMELS_PL_catchments`` (GEOMETRY) and
``CAMELS_PL_gauging_stations`` (POINT) in EPSG:2180 with the fields ``gauge_id``
(INTEGER), ``gauge_name`` and ``water_body_name``, six gauges of 2.1.0 with their
codes, names and points as published and fictional catchments
(``_data/camels_fixture.json``). The store holds what ``hydro download --product
camels --country pl --whole-country`` writes: the release is read by the engine
itself through range requests answered from memory, its checks made against a
registry that pins the bytes of the fixture archive.

The CAMELS-CZ store (``build_camels_cz_store``, ADR-076) is the same for the shapefile
of ČHMÚ's CAMELS-CZ, five files that are one version::

    hydro/cz_camels_chmu/
        country/cz_catchments.shp  .shx .dbf .prj .cpg      standard paths (hard links)
        versions/country/2025-11-30_<sha8>/cz_catchments.shp  .shx .dbf .prj .cpg
"""

import contextlib
import functools
import hashlib
import io
import itertools
import json
import re
import tempfile
import threading
import zipfile
import zlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from importlib import resources
from pathlib import Path
from typing import Any, Literal, get_args

import requests
from requests.adapters import BaseAdapter
from requests.structures import CaseInsensitiveDict

from kartograf import _clock
from kartograf.core.bbox import BBox
from kartograf.core.parser_registry import path_parts
from kartograf.download.campaigns import FULL_SHEET_DIR, CampaignRef
from kartograf.download.collections import (
    download_collection,
    package_job,
    run_job,
    validate_collection_request,
)
from kartograf.download.fetch import FileSlot, FileStatus, fetch_version, local_version
from kartograf.download.links import ensure_link
from kartograf.download.releases import choose_release, release_params, run_release
from kartograf.download.storage import unit_slot
from kartograf.download.versions import (
    INCOMING_DIR,
    VERSIONS_DIR,
    CommitStatus,
    ContentDigest,
    LabelSource,
    VersionRef,
    version_key,
)
from kartograf.exceptions import ValidationError
from kartograf.marker import prepare_store
from kartograf.messages import message
from kartograf.notices import NoticeSink
from kartograf.providers.pl.skorowidz import SkorowidzRecord
from kartograf.sources.descriptor import (
    DatasetRelease,
    ReleaseFilesParams,
    ReleaseMember,
)
from kartograf.sources.registry import get_source
from kartograf.sources.sidecar import emit_sidecar

__all__ = [
    "PL_SEGMENT",
    "CZ_SEGMENT",
    "PL_SHEET",
    "CZ_SHEET",
    "PGW_DATASET",
    "PGW_ARCHIVE_SEGMENT",
    "PGW_AREA_SEGMENT",
    "PGW_AREA",
    "CAMELS_DATASET",
    "CAMELS_SEGMENT",
    "CAMELS_CZ_DATASET",
    "CAMELS_CZ_SEGMENT",
    "VARIANTS",
    "Variant",
    "FixtureFile",
    "FixtureStore",
    "FixtureVersion",
    "PgwFixture",
    "CamelsFixture",
    "CamelsCzFixture",
    "build_fixture_store",
    "build_pgw_archive",
    "build_pgw_store",
    "build_camels_archive",
    "build_camels_store",
    "build_camels_cz_archive",
    "build_camels_cz_store",
    "make_sidecar",
]

Variant = Literal[
    "complete",
    "unreadable_sidecar",
    "unknown_schema",
    "missing_sidecar",
    "unknown_segment",
]
VARIANTS: tuple[str, ...] = get_args(Variant)

PL_SEGMENT = "nmt/pl_1992_1m_evrf2007"
CZ_SEGMENT = "nmt/cz_dmr4g_bpv"
PL_SHEET = "N-34-130-D-d-2-4"
CZ_SHEET = "CTES96"
PGW_DATASET = "pl.pgw.pgw"
PGW_ARCHIVE_SEGMENT = "hydro/pl_pgw_gdb"
# The 10 x 10 km square of EPSG:2180 around which the features of the PGW
# archive lie (``build_pgw_archive``).
PGW_AREA = BBox(380000.0, 540000.0, 390000.0, 550000.0, "EPSG:2180")
# The segment of the GeoPackage of ``PGW_AREA`` with the layers of ``PGW_WP``.
PGW_AREA_SEGMENT = "hydro/pl_pgw_pgw-wp"
CAMELS_DATASET = "pl.camels.camels"
# The segment of the files of every CAMELS-PL release (``build_camels_store``).
CAMELS_SEGMENT = "hydro/pl_camels"
# The catchments of ČHMÚ's CAMELS-CZ (``build_camels_cz_store``).
CAMELS_CZ_DATASET = "cz.camelschmu.camels"
CAMELS_CZ_SEGMENT = "hydro/cz_camels_chmu"
# One span of a ``Range`` header: ``bytes=<first>-[<last>]`` or ``bytes=-<count>``.
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")

_PL_DATASET = "pl.gugik.nmt_1m"
_CZ_DATASET = "cz.cuzk.dmr4g"
# Second PL sheet of the defect variants: same segment, own slot.
_DEFECT_SHEET = "N-34-130-D-d-2-3"
_UNKNOWN_SEGMENT = "newproduct/pl_experimental"
_INDEX_URL = "https://example.invalid/wfs/nmt_1m"
_SOURCE_URL = "https://example.invalid/nmt/{id}_1744736_{sheet}.asc"
_CLOCK_START = datetime(2026, 10, 12, 8, 30, 45, 123456, tzinfo=UTC)
_CLOCK_STEP = timedelta(minutes=1)
# An empty ZIP archive (the end-of-central-directory record only).
_EMPTY_ZIP = b"PK\x05\x06" + bytes(18)

_clock_lock = threading.Lock()


@contextlib.contextmanager
def _fixed_clock(start: datetime = _CLOCK_START) -> Iterator[None]:
    """Run with the library clock (``kartograf._clock.now``) ticking from ``start``.

    Every call advances the instant by one minute, so the versions of one
    build are ordered by their ``downloaded_at``. The patch is process-wide
    and restored on exit; builds serialise on a lock.
    """
    ticks = itertools.count()
    original = _clock.now

    def now() -> datetime:
        return start + _CLOCK_STEP * next(ticks)

    with _clock_lock:
        _clock.now = now
        try:
            yield
        finally:
            _clock.now = original


# --- data ----------------------------------------------------------------------


def _asc(offset: float) -> bytes:
    """Build a 4x4 Arc/Info ASCII Grid inside PL-1992 sheet ``PL_SHEET``."""
    rows = [
        " ".join(
            "-9999" if (row, col) == (0, 0) else f"{200 + offset + row + col / 2:.2f}"
            for col in range(4)
        )
        for row in range(4)
    ]
    header = (
        "ncols 4\nnrows 4\nxllcorner 770000\nyllcorner 509000\ncellsize 1\n"
        "NODATA_value -9999\n"
    )
    return (header + "\n".join(rows) + "\n").encode("ascii")


def _geotiff() -> bytes:
    """Build a 4x4 float32 GeoTIFF in EPSG:5514 with heights in Bpv, 5 m cells."""
    import numpy as np  # lazy: heavy, and only the CZ sheet needs a raster
    from rasterio.io import MemoryFile
    from rasterio.transform import from_origin

    values = (300 + np.arange(16, dtype="float32")).reshape(4, 4)
    with MemoryFile() as memory:
        with memory.open(
            driver="GTiff",
            width=4,
            height=4,
            count=1,
            dtype="float32",
            crs="EPSG:5514+8357",
            transform=from_origin(-740000.0, -1040000.0, 5.0, 5.0),
            nodata=-9999.0,
        ) as dataset:
            dataset.write(values, 1)
        return bytes(memory.read())


# --- PGW data (ADR-059) --------------------------------------------------------

# The recorded structure of the published geodatabase (package data).
_PGW_STRUCTURE = "pgw_geodatabase.json"
# The date of every member of the archive: that of the published directory entry.
_PGW_MEMBER_DATE = (2023, 9, 15, 16, 37, 0)
# The headers of the published file besides its length (HEAD of 2026-11-06).
_PGW_HEADERS = {
    "Content-Type": "application/zip",
    "Content-Disposition": "attachment; filename=Geobaza_2aPGW_ver_20230915.gdb.zip",
}

# Fictional features of the archive around ``PGW_AREA`` (380000-390000 E,
# 540000-550000 N in EPSG:2180): per layer, the field values given and the
# geometry - ("box", min x, min y, max x, max y), ("line", (x, y), ...) or
# ("point", x, y). The other fields are null, ``Shape_Length`` and ``Shape_Area``
# are measured as the geodatabase does; a layer not named has no features.
_Feature = tuple[dict[str, Any], tuple[Any, ...]]
_PGW_FEATURES: dict[str, tuple[_Feature, ...]] = {
    # river catchments: inside, across the east edge, on the north edge, outside
    "Zlewnie_JCWP_rzecznych": (
        ({"MS_KOD": "RW600019000001"}, ("box", 381000, 541000, 386000, 549000)),
        ({"MS_KOD": "RW600019000002"}, ("box", 386000, 541000, 393000, 549000)),
        ({"MS_KOD": "RW600019000003"}, ("box", 381000, 550000, 393000, 556000)),
        ({"MS_KOD": "RW600019000004"}, ("box", 395000, 541000, 399000, 549000)),
    ),
    "Jednolite_Części_Wód_Powierzchniowych_Rzecznych": (
        (
            {"MS_KOD": "RW600019000001", "Nazwa_JCWP": "Stream 1"},
            ("line", (382000, 542000), (385000, 548000)),
        ),
        (
            {"MS_KOD": "RW600019000002", "Nazwa_JCWP": "Stream 2"},
            ("line", (387000, 542000), (392000, 548000)),
        ),
        (
            {"MS_KOD": "RW600019000004", "Nazwa_JCWP": "Stream 4"},
            ("line", (396000, 542000), (398000, 548000)),
        ),
    ),
    # a lake with its direct catchment inside, another catchment outside
    "Zlewnie_bezpośrednie_JCWP_jeziornych": (
        ({"MS_KOD": "LW10001"}, ("box", 382000, 545000, 384000, 547000)),
        ({"MS_KOD": "LW10002"}, ("box", 395500, 545000, 397000, 547000)),
    ),
    "Jednolite_Części_Wód_Powierzchniowych_Jeziornych": (
        (
            {"MS_KOD": "LW10001", "Nazwa_JCWP": "Lake 1"},
            ("box", 382500, 545500, 383500, 546500),
        ),
    ),
    # a remaining area across the south edge
    "Pozostale_obszary_JCWP": (
        ({"MS_KOD": "RW600019000005"}, ("box", 381000, 536000, 393000, 541000)),
    ),
    "Rzeki_glowne": (
        (
            {"NAZ_RZEKI": "River 1", "RZAD": 1},
            ("line", (379000, 545000), (391000, 546000)),
        ),
    ),
    # the units that cover the square (the authorities: FID ``OBJECTID_1``)
    "Regiony_wodne": (
        ({"RB_NAME": "Water region 1"}, ("box", 370000, 530000, 400000, 560000)),
    ),
    "Obszary_dorzeczy": (
        ({"RBD_NAME": "District 1"}, ("box", 360000, 520000, 410000, 570000)),
    ),
    "Ekoregiony": (
        ({"ECO_NAME": "Ecoregion 1"}, ("box", 360000, 520000, 410000, 570000)),
    ),
    "Regionalne_Zarządy_Gospodarki_Wodnej": (
        ({"RZGW_NAME": "Authority 1"}, ("box", 360000, 520000, 410000, 570000)),
    ),
    "Jednolite_części_wód_podziemnych": (
        (
            {"NR_JCWPD": 1, "kod_jcwpd": "GW600001"},
            ("box", 350000, 510000, 420000, 580000),
        ),
    ),
    # a protected area across the north-east corner, a monument inside and outside
    "Obszary_chronione_wodozależne": (
        (
            {"kodinspire": "PL.ZIPOP.1393.N2K.PLH990001.H"},
            ("box", 388000, 547000, 392000, 552000),
        ),
    ),
    "Obszary_chronione_wodozależne_pominiki_przyrody": (
        ({"kodinspire": "PL.ZIPOP.1393.PP.0000001"}, ("point", 383000, 546000)),
        ({"kodinspire": "PL.ZIPOP.1393.PP.0000002"}, ("point", 399000, 559000)),
    ),
}
# Rows of the attribute table, one per river water body of the archive.
_PGW_TABLE_ROWS: tuple[dict[str, Any], ...] = tuple(
    {"kod_jcwp": f"RW60001900000{n}", "nazwa_jcwp": f"Stream {n}"} for n in range(1, 6)
)


def _pgw_structure() -> dict[str, Any]:
    """Return the recorded structure of the published geodatabase."""
    data = resources.files("kartograf").joinpath("_data", _PGW_STRUCTURE)
    document: dict[str, Any] = json.loads(data.read_text(encoding="utf-8"))
    return document


def _pgw_geometry(spec: tuple[Any, ...]) -> Any:
    """Return the shapely geometry of a feature of ``_PGW_FEATURES``."""
    import shapely  # lazy, as the other data builders

    kind, *values = spec
    if kind == "box":
        return shapely.MultiPolygon([shapely.box(*values)])
    if kind == "line":
        return shapely.MultiLineString([values])
    return shapely.MultiPoint([values])


def _pgw_columns(
    fields: Mapping[str, str], rows: Sequence[Mapping[str, Any]], shapes: Sequence[Any]
) -> tuple[list[Any], list[Any]]:
    """Return the field arrays and null masks of ``rows`` for the GDAL writer.

    A field a row does not name is null; ``Shape_Length`` and ``Shape_Area`` of a
    feature are its length and area, as the geodatabase computes them.
    """
    import numpy as np
    import shapely

    data: list[Any] = []
    masks: list[Any] = []
    for name, dtype in fields.items():
        values: list[Any] = []
        for row, shape in zip(rows, shapes, strict=True):
            if name in row:
                values.append(row[name])
            elif shape is not None and name.lower() == "shape_length":
                values.append(float(shapely.length(shape)))
            elif shape is not None and name.lower() == "shape_area":
                values.append(float(shapely.area(shape)))
            else:
                values.append(None)
        if dtype == "object":
            data.append(np.array(values, dtype=object))
            masks.append(None)
        else:
            filled = [0 if value is None else value for value in values]
            data.append(np.array(filled, dtype=dtype))
            masks.append(np.array([value is None for value in values], dtype=bool))
    return data, masks


def _write_pgw_geodatabase(directory: Path) -> Path:
    """Write the fixture geodatabase into ``directory`` and return its path."""
    import numpy as np
    import pyogrio.raw
    import shapely

    from kartograf.transform.gpkg import gdal_config

    structure = _pgw_structure()
    path = directory / str(structure["geodatabase"])
    created = False
    # GDAL draws the UUIDs of the system tables at random unless told otherwise
    with gdal_config({"OPENFILEGDB_REPRODUCIBLE_UUID": "YES"}):
        for layer in structure["layers"]:
            features = _PGW_FEATURES.get(layer["name"], ())
            shapes = [_pgw_geometry(spec) for _, spec in features]
            data, masks = _pgw_columns(
                layer["fields"], [row for row, _ in features], shapes
            )
            pyogrio.raw.write(
                path,
                np.array([shapely.to_wkb(shape) for shape in shapes], dtype=object),
                data,
                fields=list(layer["fields"]),
                field_mask=masks,
                layer=layer["name"],
                driver="OpenFileGDB",
                geometry_type=layer["geometry"],
                crs=structure["crs"],
                append=created,
                layer_options={
                    "FEATURE_DATASET": layer["dataset"],
                    "FID": layer["fid"],
                    "GEOMETRY_NAME": layer["geometry_column"],
                },
            )
            created = True
        table = structure["table"]
        data, masks = _pgw_columns(
            table["fields"], _PGW_TABLE_ROWS, [None] * len(_PGW_TABLE_ROWS)
        )
        pyogrio.raw.write(
            path,
            None,
            data,
            fields=list(table["fields"]),
            field_mask=masks,
            layer=table["name"],
            driver="OpenFileGDB",
            append=True,
            layer_options={"FID": table["fid"]},
        )
    return path


@functools.cache
def _pgw_archive_bytes() -> bytes:
    """Return the ZIP of the fixture geodatabase, built once per process.

    The bytes do not change within a process (reproducible UUIDs, fixed member
    dates), so every later fixture copies the first build.
    """
    buffer = io.BytesIO()
    with tempfile.TemporaryDirectory(prefix="kartograf-testing-") as tmp:
        gdb = _write_pgw_geodatabase(Path(tmp))
        with zipfile.ZipFile(buffer, "w") as archive:
            directory = zipfile.ZipInfo(f"{gdb.name}/", date_time=_PGW_MEMBER_DATE)
            archive.writestr(directory, b"")
            for file in sorted(gdb.iterdir()):
                member = zipfile.ZipInfo(
                    f"{gdb.name}/{file.name}", date_time=_PGW_MEMBER_DATE
                )
                member.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(member, file.read_bytes())
    return buffer.getvalue()


# --- CAMELS-PL data (ADR-062) ---------------------------------------------------

# The six gauges, the layers and the dates of the fixture files (package data).
_CAMELS_DATA = "camels_fixture.json"
_CAMELS_CZ_DATA = "camels_cz_fixture.json"


@functools.cache
def _camels_data() -> dict[str, Any]:
    """Return the fixture data of CAMELS-PL (``_data/camels_fixture.json``)."""
    text = (
        resources.files("kartograf")
        .joinpath("_data", _CAMELS_DATA)
        .read_text(encoding="utf-8")
    )
    data: dict[str, Any] = json.loads(text)
    return data


def _camels_params() -> ReleaseFilesParams:
    """Return the releases of CAMELS-PL as the registry knows them."""
    (channel,) = get_source(CAMELS_DATASET).channels
    return release_params(channel)


@functools.cache
def _camels_gpkg(theme: str) -> bytes:
    """Return the fixture GeoPackage of the file ``theme``, built once per process.

    ``catchments`` (layer ``CAMELS_PL_catchments``, GEOMETRY) or
    ``gauging-stations`` (``CAMELS_PL_gauging_stations``, POINT) of the six gauges.
    GDAL (``pyogrio``) records the last change of the published file
    (``OGR_CURRENT_DATE``), so one GDAL version gives the same bytes.
    """
    import numpy as np  # lazy: heavy, and only the fixtures of geodata need them
    import pyogrio.raw
    import shapely
    from shapely.geometry import shape

    from kartograf.transform.gpkg import gdal_config

    data = _camels_data()
    spec = data["files"][theme]
    gauges = data["gauges"]
    if theme == "catchments":
        shapes = [shape(gauge["catchment"]) for gauge in gauges]
    else:
        shapes = [shapely.Point(*gauge["point"]) for gauge in gauges]
    with tempfile.TemporaryDirectory(prefix="kartograf-testing-") as tmp:
        path = Path(tmp) / f"{spec['layer']}.gpkg"
        with gdal_config({"OGR_CURRENT_DATE": spec["last_change"]}):
            pyogrio.raw.write(
                path,
                np.array([shapely.to_wkb(item) for item in shapes], dtype=object),
                [
                    np.array([g["gauge_id"] for g in gauges], dtype=np.int64),
                    np.array([g["gauge_name"] for g in gauges], dtype=object),
                    np.array([g["water_body_name"] for g in gauges], dtype=object),
                ],
                ["gauge_id", "gauge_name", "water_body_name"],
                layer=spec["layer"],
                driver="GPKG",
                geometry_type=spec["geometry"],
                crs=data["crs"],
            )
        return path.read_bytes()


@functools.cache
def _camels_archive_bytes(version: str) -> bytes:
    """Return the fixture ZIP of the supported release ``version``, built once.

    The members the registry names for the release, each GeoPackage after the
    ``.prj`` beside it, under the directory entries of their paths; deflated, with
    the date of the published GeoPackages.
    """
    data = _camels_data()
    release = next(r for r in _camels_params().releases if r.version == version)
    year, month, day, hour, minute, second = data["member_date"]
    date = (year, month, day, hour, minute, second)
    prj = str(data["prj"]).encode("ascii")
    folders: set[str] = set()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for member in release.members:
            parts = member.path.split("/")[:-1]
            for depth in range(1, len(parts) + 1):
                folder = "/".join(parts[:depth]) + "/"
                if folder not in folders:
                    folders.add(folder)
                    archive.writestr(zipfile.ZipInfo(folder, date_time=date), b"")
            for name, body in (
                (member.path.removesuffix(".gpkg") + ".prj", prj),
                (member.path, _camels_gpkg(member.theme)),
            ):
                info = zipfile.ZipInfo(name, date_time=date)
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, body)
    return buffer.getvalue()


def _camels_release(release: DatasetRelease) -> DatasetRelease:
    """Return ``release`` as if it were published with the fixture files.

    A refused release stays as it is; a supported one gets the length of its
    fixture ZIP and the size, CRC and SHA-256 of the fixture GeoPackages.
    """
    if release.refusal is not None:
        return release
    members = []
    for member in release.members:
        body = _camels_gpkg(member.theme)
        members.append(
            replace(
                member,
                size=len(body),
                crc32=f"{zlib.crc32(body):08x}",
                sha256=hashlib.sha256(body).hexdigest(),
            )
        )
    return replace(
        release,
        size=len(_camels_archive_bytes(release.version)),
        members=tuple(members),
    )


@functools.cache
def _camels_cz_data() -> dict[str, Any]:
    """Return the fixture data of CAMELS-CZ (``_data/camels_cz_fixture.json``)."""
    text = (
        resources.files("kartograf")
        .joinpath("_data", _CAMELS_CZ_DATA)
        .read_text(encoding="utf-8")
    )
    data: dict[str, Any] = json.loads(text)
    return data


@functools.cache
def _camels_cz_shapefile() -> dict[str, bytes]:
    """Return the files of the fixture shapefile by extension, built once.

    The fields and the CRS are those of the published ``camelscz_basin_shapes``; the
    date GDAL writes into the ``.dbf`` is fixed, so one GDAL version gives the same
    bytes.
    """
    import numpy as np  # lazy: heavy, and only the fixtures of geodata need them
    import pyogrio.raw
    import shapely
    from shapely.geometry import shape

    data = _camels_cz_data()
    gauges = data["gauges"]
    text = ("gauge_id", "id", "ID_FEWS", "CHMI_Googl")
    fields = ("gauge_id", "id", "ID_FEWS", "BasinArea", "CHMI_Googl")
    with tempfile.TemporaryDirectory(prefix="kartograf-testing-") as tmp:
        path = Path(tmp) / "camelscz_basin_shapes.shp"
        pyogrio.raw.write(
            path,
            np.array(
                [shapely.to_wkb(shape(g["catchment"])) for g in gauges], dtype=object
            ),
            [
                np.array(
                    [g[name] for g in gauges],
                    dtype=object if name in text else np.int64,
                )
                for name in fields
            ],
            list(fields),
            driver="ESRI Shapefile",
            geometry_type="Polygon",
            crs=data["crs"],
            layer_options={
                "DBF_DATE_LAST_UPDATE": data["last_update"],
                "ENCODING": "UTF-8",
            },
        )
        return {file.suffix: file.read_bytes() for file in Path(tmp).iterdir()}


def _camels_cz_params() -> ReleaseFilesParams:
    """Return the releases of CAMELS-CZ as the registry knows them."""
    (channel,) = get_source(CAMELS_CZ_DATASET).channels
    return release_params(channel)


@functools.cache
def _camels_cz_archive_bytes(version: str) -> bytes:
    """Return the fixture ZIP of the supported release ``version``, built once."""
    release = next(r for r in _camels_cz_params().releases if r.version == version)
    year, month, day, hour, minute, second = _camels_cz_data()["member_date"]
    date = (year, month, day, hour, minute, second)
    (main,) = release.members
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for member in (main, *main.companions):
            info = zipfile.ZipInfo(member.path, date_time=date)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, _camels_cz_shapefile()[Path(member.path).suffix])
    return buffer.getvalue()


def _camels_cz_release(release: DatasetRelease) -> DatasetRelease:
    """Return ``release`` as if it were published with the fixture shapefile."""
    if release.refusal is not None:
        return release

    def pinned(member: ReleaseMember) -> ReleaseMember:
        body = _camels_cz_shapefile()[Path(member.path).suffix]
        return replace(
            member,
            size=len(body),
            crc32=f"{zlib.crc32(body):08x}",
            sha256=hashlib.sha256(body).hexdigest(),
            companions=tuple(pinned(other) for other in member.companions),
        )

    return replace(
        release,
        size=len(_camels_cz_archive_bytes(release.version)),
        members=tuple(pinned(member) for member in release.members),
    )


def _camels_session(
    params: ReleaseFilesParams, archive: Callable[[str], bytes]
) -> requests.Session:
    """Return a session that serves the fixture releases of ``params`` from memory.

    The ZIP of every supported release (``archive`` by its version), answering range
    requests, and the record of the concept DOI, which names the newest release as
    Zenodo does.
    """
    newest = params.releases[-1]
    record = {
        "id": int(newest.record),
        "doi": newest.doi,
        "metadata": {"version": newest.version, "publication_date": newest.published},
    }
    files: dict[str, tuple[bytes, Mapping[str, str]]] = {
        release.url: (
            archive(release.version),
            {"Content-Type": "application/octet-stream"},
        )
        for release in params.releases
        if release.refusal is None
    }
    files[params.concept] = (
        json.dumps(record).encode("utf-8"),
        {"Content-Type": "application/json"},
    )
    return _served(files, ranges=True)


class _ServedFiles(BaseAdapter):
    """Answer the requests of a session from files in memory: no network.

    ``files``: URL -> (body, headers); any other URL answers 404. With ``ranges``
    a ``Range`` of one span (``bytes=<first>-[<last>]`` or ``bytes=-<count>``) is
    answered with those bytes (206 and ``Content-Range``), as Zenodo answers it.
    """

    def __init__(
        self,
        files: Mapping[str, tuple[bytes, Mapping[str, str]]],
        *,
        ranges: bool = False,
    ) -> None:
        super().__init__()
        self._files = dict(files)
        self._ranges = ranges

    def send(
        self,
        request: requests.PreparedRequest,
        stream: bool = False,
        timeout: Any = None,
        verify: Any = True,
        cert: Any = None,
        proxies: Any = None,
    ) -> requests.Response:
        """Return the answer to ``request`` from memory."""
        found = self._files.get(request.url or "")
        body, headers = found if found is not None else (b"", {})
        response = requests.Response()
        response.request = request
        response.url = request.url or ""
        response.status_code = 200 if found is not None else 404
        response.reason = "OK" if found is not None else "Not Found"
        asked = request.headers.get("Range")
        if self._ranges and found is not None and isinstance(asked, str):
            span = _RANGE.fullmatch(asked)
            if span is not None and (span[1] or span[2]):
                total = len(body)
                first = int(span[1]) if span[1] else max(total - int(span[2]), 0)
                last = int(span[2]) if span[1] and span[2] else total - 1
                last = min(last, total - 1)
                if first <= last:
                    headers = {
                        **headers,
                        "Content-Range": f"bytes {first}-{last}/{total}",
                    }
                    body = body[first : last + 1]
                    response.status_code, response.reason = 206, "Partial Content"
        response.headers = CaseInsensitiveDict(
            {**headers, "Content-Length": str(len(body))}
        )
        response.raw = io.BytesIO(body if request.method == "GET" else b"")
        return response

    def close(self) -> None:
        """Release nothing: the files are in memory."""


def _served(
    files: Mapping[str, tuple[bytes, Mapping[str, str]]], *, ranges: bool = False
) -> requests.Session:
    """Return a session that answers from ``files`` and opens no socket."""
    session = requests.Session()
    adapter = _ServedFiles(files, ranges=ranges)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


# --- results -------------------------------------------------------------------


@dataclass(frozen=True)
class FixtureVersion:
    """One version of a fixture file as the store holds it.

    Attributes
    ----------
    label : str
        Version label (the directory name without ``_<sha8>``).
    sha256 : str
        SHA-256 of the data.
    size_bytes : int
        Size of the data.
    path : Path
        The version data file; ``<path>.meta.json`` is its sidecar.
    status : str
        What the writer did: ``new`` (new content) or ``relabeled`` (the
        content of an earlier version under a new label, hard linked).
    """

    label: str
    sha256: str
    size_bytes: int
    path: Path
    status: CommitStatus


@dataclass(frozen=True)
class FixtureFile:
    """One file of a fixture store with its versions.

    Attributes
    ----------
    segment : str
        ``<product>/<variant>`` directory below the store root.
    unit : str
        Unit of the file: its sheet code, or the country code of a national file.
    dataset : str
        Descriptor key recorded in the sidecars.
    path : Path
        The standard path (hard link to the newest version).
    full_sheet_path : Path or None
        The ``full_sheet/`` link, when the file has one.
    versions : tuple of FixtureVersion
        Oldest first; the last one is the one ``path`` links to. Empty for a
        file outside the version layout (variant ``unknown_segment``).
    """

    segment: str
    unit: str
    dataset: str
    path: Path
    full_sheet_path: Path | None
    versions: tuple[FixtureVersion, ...]


@dataclass(frozen=True)
class FixtureStore:
    """A fixture store built by ``build_fixture_store``.

    Attributes
    ----------
    root : Path
        The store root (``root`` of the read API).
    variant : str
        The variant that was built.
    files : tuple of FixtureFile
        The intact files, the same in every variant.
    defective : FixtureFile or None
        The file the variant damaged, ``None`` for ``complete``.
    """

    root: Path
    variant: str
    files: tuple[FixtureFile, ...]
    defective: FixtureFile | None = None

    def file(self, segment: str) -> FixtureFile:
        """Return the intact file of ``segment``.

        Raises
        ------
        KeyError
            The store has no intact file in that segment.
        """
        for item in self.files:
            if item.segment == segment:
                return item
        raise KeyError(segment)


@dataclass(frozen=True)
class PgwFixture:
    """The PGW store built by ``build_pgw_store``.

    Attributes
    ----------
    root : Path
        The store root (``root`` of the read API and of ``download_collection``).
    archive : FixtureFile
        The national archive: segment ``PGW_ARCHIVE_SEGMENT``, unit ``pl``, one
        version labelled by the edition ``2023-09-15``.
    area : FixtureFile
        The GeoPackage of ``PGW_AREA`` with the 16 layers of ``PGW_WP``: segment
        ``PGW_AREA_SEGMENT``, unit ``380000_540000_390000_550000``, one version
        labelled by the edition of the archive, whose sidecar names that archive
        version (``extra.source_files``).
    """

    root: Path
    archive: FixtureFile
    area: FixtureFile


@dataclass(frozen=True)
class CamelsFixture:
    """The CAMELS-PL store built by ``build_camels_store``.

    Attributes
    ----------
    root : Path
        The store root (``root`` of the read API and of ``download_collection``).
    release : str
        The release whose files were read (``2.2.0``).
    catchments : FixtureFile
        The catchments: segment ``CAMELS_SEGMENT``, unit ``pl_catchments``, one
        version labelled ``2026-10-07``, the date of the first release with these
        bytes (2.0.0).
    gauging_stations : FixtureFile
        The gauging stations: the same segment and label, unit
        ``pl_gauging-stations``.
    """

    root: Path
    release: str
    catchments: FixtureFile
    gauging_stations: FixtureFile


@dataclass(frozen=True)
class CamelsCzFixture:
    """The CAMELS-CZ store built by ``build_camels_cz_store``.

    Attributes
    ----------
    root : Path
        The store root.
    release : str
        The release whose files were read (``17769325``, its Zenodo record).
    catchments : FixtureFile
        The ``.shp`` of the catchments: segment ``CAMELS_CZ_SEGMENT``, unit
        ``cz_catchments``, one version labelled ``2025-11-30``. Its ``.shx``, ``.dbf``,
        ``.prj`` and ``.cpg`` stand beside it at both paths; the sidecar names them.
    """

    root: Path
    release: str
    catchments: FixtureFile


# --- writers -------------------------------------------------------------------


def _published(dataset: str, request: Mapping[str, Any]) -> bool:
    """Say whether Kartograf stores the file as published: a sheet of GUGiK."""
    return dataset.startswith("pl.gugik.") and "sheet" in request


def _write_version(
    slot: FileSlot,
    body: bytes,
    ref: VersionRef,
    *,
    dataset: str,
    request: dict[str, Any],
    vertical_crs: str,
    extra: dict[str, Any] | None = None,
) -> FixtureVersion:
    """Commit ``body`` as a new version of ``slot`` through ``fetch_version``."""

    def fetch(staged: Path) -> dict[str, Any] | None:
        staged.write_bytes(body)
        return None

    def write_sidecar(
        data: Path, version: VersionRef, digest: ContentDigest, _http: Any
    ) -> None:
        emit_sidecar(
            dataset,
            data,
            request=request,
            vertical_crs=vertical_crs,
            extra=extra,
            digest=(digest.sha256, digest.size_bytes),
            version=version.to_extra(),
            exclusive=True,
            published=_published(dataset, request),
        )

    result = fetch_version(
        slot,
        "force",
        signal="none",
        fetch=fetch,
        write_sidecar=write_sidecar,
        version=ref,
    )
    status = _commit_status(result.status)
    return FixtureVersion(
        result.label, result.sha256, len(body), result.version_path, status
    )


def _commit_status(status: FileStatus) -> CommitStatus:
    if status not in ("new", "unchanged", "relabeled"):
        raise AssertionError(f"unexpected status of a forced download: {status}")
    return status


def _campaign(
    sheet: str, campaign: str, acquired: str, work: str, *, full: bool
) -> tuple[VersionRef, dict[str, Any]]:
    """Build the version label and ``extra`` of a campaign file.

    As the sheet flow writes them: from an index record through
    ``CampaignRef`` and ``to_source``.
    """
    record = SkorowidzRecord(
        url=_SOURCE_URL.format(id=campaign, sheet=sheet),
        sheet=sheet,
        aktualnosc=acquired,
        dt_pzgik=acquired[:4] + "-12-31",
        layer="nmt_1m",
        system="1992",
        zone=None,
        resolution_m=1.0,
        full_sheet=full,
        raw={
            "format": "ARC/INFO ASCII GRID",
            "zrDanych": "lotnicze skanowanie laserowe",
            "numerZgloszeniaPracy": work,
            "ukladWspolrzednychPoziomych": "PL-1992",
            "ukladWspolrzednychPionowych": "PL-EVRF2007-NH",
        },
    )
    ref = CampaignRef.from_record(record)
    extra = {"source": record.to_source(_INDEX_URL), "campaign": ref.to_extra()}
    return VersionRef(ref.dirname, "campaign"), extra


def _pl_file(
    root: Path, sheet: str, campaigns: Sequence[tuple[str, str, str, bytes]]
) -> FixtureFile:
    """Write a PL NMT sheet with one version per campaign.

    Campaigns are ``(campaign id, date, survey work, body)``; the standard
    path and the ``full_sheet/`` link end on the newest version.
    """
    slot = unit_slot(root, PL_SEGMENT, ".asc", sheet=sheet)
    request = {"sheet": sheet, "campaigns": "all", "full_sheet": True}
    versions = []
    for campaign, date, work, body in campaigns:
        ref, extra = _campaign(sheet, campaign, date, work, full=True)
        versions.append(
            _write_version(
                slot,
                body,
                ref,
                dataset=_PL_DATASET,
                request=request,
                vertical_crs="EVRF2007",
                extra=extra,
            )
        )
    newest = local_version(slot)
    assert newest is not None
    full_sheet = root.joinpath(
        PL_SEGMENT, FULL_SHEET_DIR, *path_parts(sheet), slot.name
    )
    ensure_link(full_sheet, newest.path, version_key(newest))
    return FixtureFile(
        PL_SEGMENT, sheet, _PL_DATASET, slot.std, full_sheet, tuple(versions)
    )


def _cz_file(root: Path) -> FixtureFile:
    """Write the CZ sheet: one version labelled by its download date."""
    parts = path_parts(CZ_SHEET)
    base = root / CZ_SEGMENT / VERSIONS_DIR
    slot = FileSlot(
        root=root,
        std=root.joinpath(CZ_SEGMENT, *parts, f"{CZ_SHEET}.tif"),
        versions_base=base,
        versions_root=base.joinpath(*parts),
        ext=".tif",
    )
    version = _write_version(
        slot,
        _geotiff(),
        VersionRef.downloaded(),
        dataset=_CZ_DATASET,
        request={"sheet": CZ_SHEET},
        vertical_crs="Bpv",
        extra={"all_nodata": False},
    )
    return FixtureFile(CZ_SEGMENT, CZ_SHEET, _CZ_DATASET, slot.std, None, (version,))


def _meta_path(data: Path) -> Path:
    return data.with_name(data.name + ".meta.json")


def _defective(root: Path, variant: Variant) -> FixtureFile:
    """Write the file ``variant`` damages.

    A second PL sheet written like the first, then spoiled the way a store
    gets spoiled (never by a Kartograf writer); ``unknown_segment`` is a file
    in a segment no descriptor produces.
    """
    if variant == "unknown_segment":
        data = root / _UNKNOWN_SEGMENT / "teryt" / "12.zip"
        data.parent.mkdir(parents=True)
        data.write_bytes(_EMPTY_ZIP)
        emit_sidecar("pl.gugik.bdot10k", data, request={"teryt": "12"})
        return FixtureFile(_UNKNOWN_SEGMENT, "12", "pl.gugik.bdot10k", data, None, ())
    file = _pl_file(
        root, _DEFECT_SHEET, [("83900", "2023-06-15", "P.83900", _asc(3.0))]
    )
    sidecar = _meta_path(file.versions[-1].path)
    if variant == "unreadable_sidecar":
        sidecar.write_text("{bad", encoding="utf-8")
    elif variant == "unknown_schema":
        text = sidecar.read_text(encoding="utf-8")
        old, new = '"kartograf-meta/1"', '"kartograf-meta/2"'
        assert old in text
        sidecar.write_text(text.replace(old, new), encoding="utf-8")
    else:
        sidecar.unlink()
    return file


def _new_root(root: str | Path) -> Path:
    """Return ``root`` as an empty directory, created when missing.

    Raises
    ------
    ValidationError
        ``root`` exists and is not an empty directory.
    """
    base = Path(root)
    if base.exists() and (not base.is_dir() or any(base.iterdir())):
        raise ValidationError(
            message("testing.empty_directory_needed", base=base),
            option="root",
        )
    base.mkdir(parents=True, exist_ok=True)
    return base


def _remove_staging(base: Path) -> None:
    """Remove the staging directories the writers of the downloads leave empty."""
    for staging in base.glob(f"*/*/{VERSIONS_DIR}/{INCOMING_DIR}"):
        with contextlib.suppress(OSError):
            staging.rmdir()


def _pgw_archive_file(root: Path, body: bytes) -> FixtureFile:
    """Store ``body`` by the job of ``hydro download --product pgw --whole-country``.

    The request is resolved as the command resolves it and the job runs as the
    command runs it; only its requests are answered from memory.
    """
    request = validate_collection_request(
        product="pgw", country="pl", whole_country=True, root=root
    )
    (part,) = request.parts
    assert part.variant is not None
    job = package_job(
        root,
        part.descriptor,
        part.channel,
        part.variant,
        country=part.country,
        teryt=None,
        request={"whole_country": True, **part.choice},
    )
    stored = run_job(
        job,
        "force",
        sink=NoticeSink(None),
        session=_served({job.url or "": (body, _PGW_HEADERS)}),
    )
    assert stored is not None
    version = FixtureVersion(
        stored.label,
        stored.sha256,
        stored.size_bytes,
        stored.version_path,
        _commit_status(stored.status),
    )
    return FixtureFile(
        PGW_ARCHIVE_SEGMENT, job.unit, PGW_DATASET, stored.path, None, (version,)
    )


def _pgw_area_file(root: Path) -> FixtureFile:
    """Write the GeoPackage of ``PGW_AREA`` by ``hydro download --layers PGW_WP``.

    The command itself reads the archive already stored in ``root``: no request.
    """
    report = download_collection(
        product="pgw",
        country="pl",
        bbox=PGW_AREA,
        layers=["PGW_WP"],
        root=root,
        cache=False,
    )
    assert report.ok and len(report.files) == 1
    (area,) = report.files
    stored = area.file
    version = FixtureVersion(
        stored.label,
        stored.sha256,
        stored.size_bytes,
        stored.version_path,
        _commit_status(stored.status),
    )
    return FixtureFile(
        PGW_AREA_SEGMENT, area.unit, PGW_DATASET, stored.path, None, (version,)
    )


def _camels_files(
    root: Path,
    country: str,
    version: str | None,
    fixture_release: Callable[[DatasetRelease], DatasetRelease],
    archive: Callable[[str], bytes],
) -> tuple[str, list[FixtureFile]]:
    """Store the files of a CAMELS release as ``hydro download`` stores them.

    The request is resolved as ``--product camels --whole-country`` resolves it and the
    release is read by the engine of the command (``run_release``), its range requests
    answered from memory; the only change is that the registry pins the bytes of the
    fixture archives (``fixture_release``, ``archive``), not the published ones. Returns
    the release read and the files in the order of the registry.
    """
    request = validate_collection_request(
        product="camels",
        country=country,
        whole_country=True,
        release=version,
        root=root,
    )
    (part,) = request.parts
    assert part.release is not None
    params = release_params(part.channel)
    fixture = replace(
        params, releases=tuple(fixture_release(r) for r in params.releases)
    )
    release = choose_release(fixture, part.release.version, product="camels")
    stored, _ = run_release(
        root,
        part.descriptor,
        replace(part.channel, params=fixture),
        release,
        segment=part.segment,
        ext=part.ext,
        request={"whole_country": True, **part.choice},
        update=None,
        plan=None,
        sink=NoticeSink(None),
        track="collection",
        session=_camels_session(fixture, archive),
    )
    files = []
    for item in stored:
        version_ = FixtureVersion(
            item.file.label,
            item.file.sha256,
            item.file.size_bytes,
            item.file.version_path,
            _commit_status(item.file.status),
        )
        files.append(
            FixtureFile(
                part.segment,
                item.unit,
                part.descriptor.key,
                item.file.path,
                None,
                (version_,),
            )
        )
    return release.version, files


# --- public API ----------------------------------------------------------------


def build_fixture_store(
    root: str | Path, *, variant: Variant = "complete"
) -> FixtureStore:
    """Build a small versioned store under ``root``, offline.

    The store is written by the real writers of Kartograf and holds two
    products: a PL NMT 1 m ASC sheet with three versions (two contents and a
    ``relabeled`` third one, standard and ``full_sheet/`` link on the newest)
    and one CZ DMR 4G GeoTIFF sheet with one version - see the module
    docstring for the layout. The read API sees 2 segments, 4 versions and
    3 links (the PL standard path, its ``full_sheet/`` link, the CZ path)
    with no problem.

    Parameters
    ----------
    root : str or Path
        Store directory; it must not exist or must be empty.
    variant : str, default "complete"
        One of ``VARIANTS``. ``complete`` is the store above. Every other
        variant adds ONE damaged file to it (``FixtureStore.defective``)
        that exercises an error path of the read API; the intact files read
        as in ``complete``. For the three sidecar variants the sheet is a
        second PL sheet ``N-34-130-D-d-2-3`` (one version, standard and
        ``full_sheet/`` link, whose own sidecars stay readable) and only the
        sidecar of that version is damaged:

        * ``unreadable_sidecar`` - the version sidecar is not JSON:
          ``iter_store`` reports the version as an ``invalid_sidecar``
          problem, ``read_sidecar`` raises ``InvalidSidecarError``.
        * ``unknown_schema`` - the version sidecar has the
          schema ``kartograf-meta/2``: ``invalid_sidecar``,
          ``InvalidSidecarError`` ("Nieznany schemat").
        * ``missing_sidecar`` - the version sidecar is
          deleted: ``missing_sidecar``, ``read_sidecar`` raises
          ``InvalidSidecarError``.
        * ``unknown_segment`` - a file in ``newproduct/pl_experimental`` that
          no descriptor produces: ``unknown_segment`` problem,
          ``describe_segment(...).known`` is false.

    Returns
    -------
    FixtureStore
        ``root``, the intact files with their versions and the damaged file.

    Raises
    ------
    ValidationError
        Unknown ``variant`` or a ``root`` that exists and is not an empty
        directory.

    Examples
    --------
    >>> import tempfile
    >>> from pathlib import Path
    >>> from kartograf import iter_store, list_segments
    >>> from kartograf.testing import build_fixture_store
    >>> with tempfile.TemporaryDirectory() as tmp:
    ...     store = build_fixture_store(Path(tmp) / "data")
    ...     print(list_segments(store.root))
    ['nmt/cz_dmr4g_bpv', 'nmt/pl_1992_1m_evrf2007']
    """
    if variant not in VARIANTS:
        raise ValidationError(
            message(
                "testing.unknown_variant", variant=variant, variants=", ".join(VARIANTS)
            ),
            option="variant",
            allowed=VARIANTS,
        )
    base = _new_root(root)
    with _fixed_clock():
        prepare_store(base)  # the marker, as the first write into a root writes it
        pl = _pl_file(
            base,
            PL_SHEET,
            [
                ("83233", "2022-05-10", "P.83233", _asc(0.0)),
                ("84020", "2025-01-30", "P.84020", _asc(1.25)),
                ("84500", "2025-06-02", "P.84500", _asc(1.25)),
            ],
        )
        cz = _cz_file(base)
        damaged = None if variant == "complete" else _defective(base, variant)
    _remove_staging(base)
    return FixtureStore(base, variant, (pl, cz), damaged)


def build_pgw_archive(path: str | Path) -> Path:
    """Write a tiny IIaPGW geodatabase archive to ``path``, offline.

    The ZIP holds one File Geodatabase with the published structure of the archive
    of 2023-09-15 (module docstring): its name, the 25 spatial layers of the
    feature datasets ``PGW_WP``, ``JCWPd`` and ``SIG`` with their identifier and
    geometry columns, fields and ESRI definition of the CS92 grid, and the
    attribute table ``Charakterystyka_JCWP``. Fictional features lie around
    ``PGW_AREA``: four river catchments (inside the square, across its east edge,
    on its north edge, outside), their rivers, two lake catchments and a lake, a
    remaining area across the south edge, the units that cover the square, a
    groundwater body, a protected area and two monuments; the other layers are
    empty. GDAL (``pyogrio``) writes it with reproducible UUIDs and the members
    have fixed dates, so one GDAL version gives the same bytes; they are built once
    per process (about 3 s) and only copied by the next call.

    Parameters
    ----------
    path : str or Path
        The ZIP to write; its directory is created, an existing file replaced.

    Returns
    -------
    Path
        ``path``.

    Examples
    --------
    >>> import tempfile, zipfile
    >>> from pathlib import Path
    >>> from kartograf.testing import build_pgw_archive
    >>> with tempfile.TemporaryDirectory() as tmp:
    ...     archive = build_pgw_archive(Path(tmp) / "pl.zip")
    ...     print(zipfile.ZipFile(archive).namelist()[0])
    Geobaza_2aPGW_ver_20230915.gdb/
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(_pgw_archive_bytes())
    return target


def build_pgw_store(root: str | Path) -> PgwFixture:
    """Build a store with the national PGW archive and an area of it, offline.

    The archive of ``build_pgw_archive`` is stored by the job of ``hydro download
    --product pgw --country pl --whole-country`` with its requests answered from
    memory: the version ``2023-09-15_<sha8>`` of ``hydro/pl_pgw_gdb/country/pl.zip``
    with the sidecar that command writes (``request`` ``{"whole_country": true}``,
    ``extra.source``, ``extra.http``, ``extra.version``) and the standard path
    linked to it. Then ``hydro download --product pgw --country pl --bbox
    380000,540000,390000,550000 --crs EPSG:2180 --layers PGW_WP`` writes the
    GeoPackage of ``PGW_AREA`` from that archive: the version ``2023-09-15_<sha8>``
    of ``hydro/pl_pgw_pgw-wp/bbox/380000_540000_390000_550000.gpkg`` (EPSG:2180,
    the 16 layers of ``PGW_WP``, three river catchments) with its sidecar
    (``request`` with ``layers``, ``extra.source`` with the layers and their
    features, ``extra.source_files`` naming the archive version) and the standard
    path linked to it. The same request on the store reuses that version.

    Parameters
    ----------
    root : str or Path
        Store directory; it must not exist or must be empty.

    Returns
    -------
    PgwFixture
        ``root``, the archive and the GeoPackage with their versions.

    Raises
    ------
    ValidationError
        A ``root`` that exists and is not an empty directory.

    Examples
    --------
    >>> import tempfile
    >>> from pathlib import Path
    >>> from kartograf import list_segments
    >>> from kartograf.testing import build_pgw_store
    >>> with tempfile.TemporaryDirectory() as tmp:
    ...     store = build_pgw_store(Path(tmp) / "data")
    ...     print(list_segments(store.root), store.area.versions[0].label)
    ['hydro/pl_pgw_gdb', 'hydro/pl_pgw_pgw-wp'] 2023-09-15
    """
    base = _new_root(root)
    with _fixed_clock():
        prepare_store(base)  # the marker, as the first write into a root writes it
        archive = _pgw_archive_file(base, _pgw_archive_bytes())
        area = _pgw_area_file(base)
    _remove_staging(base)
    return PgwFixture(base, archive, area)


def build_camels_archive(path: str | Path, *, version: str | None = None) -> Path:
    """Write a tiny ZIP of a CAMELS-PL release in its published layout, offline.

    The ZIP has the root directory of the release (``CAMELS_PL_2.2.0/`` for 2.2.0,
    ``CAMELS_PL_2.0/`` for 2.0.0), the members the registry names for it -
    ``CAMELS_PL_catchment_boundaries/catchments/CAMELS_PL_catchments.gpkg`` and
    ``CAMELS_PL_catchment_boundaries/gauging_stations/CAMELS_PL_gauging_stations.gpkg``
    - each beside its ``.prj``, under their directory entries, deflated. The
    releases hold the same two GeoPackages, as the published ones do (module
    docstring): six gauges of 2.1.0 as published (``gauge_id``, ``gauge_name``,
    ``water_body_name``, the points) and fictional catchments in EPSG:2180, nested
    as published (Wisla in Ustron-Oblaziec in Skoczow, Gorki Wielkie in Skoczow),
    one a MultiPolygon of two parts (Wampierzow) and one with a ring
    self-intersection (Okuninka). The bytes are built once per process; one GDAL
    version gives the same ones.

    Parameters
    ----------
    path : str or Path
        The ZIP to write; its directory is created, an existing file replaced.
    version : str, optional
        A release the registry supports (``2.0.0``, ``2.1.0``,
        ``2.2.0``); the newest without it, as ``hydro download --product camels``.

    Returns
    -------
    Path
        ``path``.

    Raises
    ------
    ValidationError
        ``version`` is a release the registry refuses or does not know.

    Examples
    --------
    >>> import tempfile, zipfile
    >>> from pathlib import Path
    >>> from kartograf.testing import build_camels_archive
    >>> with tempfile.TemporaryDirectory() as tmp:
    ...     archive = build_camels_archive(Path(tmp) / "CAMELS_PL_2.2.0.zip")
    ...     print(zipfile.ZipFile(archive).namelist()[0])
    CAMELS_PL_2.2.0/
    """
    release = choose_release(_camels_params(), version, product="camels")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(_camels_archive_bytes(release.version))
    return target


def build_camels_store(
    root: str | Path, *, version: str | None = None
) -> CamelsFixture:
    """Build a store with the files of a CAMELS-PL release, offline.

    ``hydro download --product camels --country pl --whole-country [--release]``
    reads the archive of ``build_camels_archive`` by range requests answered from
    memory, checks it against a registry that pins the fixture bytes and stores
    both GeoPackages as published: the version ``2026-10-07_<sha8>`` (the date of
    2.0.0, the first release with these bytes) of
    ``hydro/pl_camels/country/pl_catchments.gpkg`` and of
    ``pl_gauging-stations.gpkg``, the standard paths linked to them, each with the
    sidecar that command writes: ``request`` ``{"whole_country": true, "version":
    ...}``, ``license.attribution`` the provider lines S, P and L of the release and
    the terms line RD, one per line, ``extra.release`` (``version``, ``record``,
    ``doi``, ``published``), ``extra.releases`` (2.0.0, 2.1.0 and 2.2.0, which hold
    these bytes), ``extra.attribution`` (S, P and L as a list), ``extra.terms_notice``
    (``[RD]``), ``extra.source`` (``url``, ``member``, ``crc32``, ``read``
    ``range``) and ``extra.version``.

    Parameters
    ----------
    root : str or Path
        Store directory; it must not exist or must be empty.
    version : str, optional
        The release to read (``2.0.0``, ``2.1.0``, ``2.2.0``); the newest without it.

    Returns
    -------
    CamelsFixture
        ``root``, the release read and the two files with their versions.

    Raises
    ------
    ValidationError
        A ``root`` that exists and is not an empty directory, or a ``version`` the
        registry refuses or does not know.

    Examples
    --------
    >>> import tempfile
    >>> from pathlib import Path
    >>> from kartograf import list_segments, read_sidecar
    >>> from kartograf.testing import build_camels_store
    >>> with tempfile.TemporaryDirectory() as tmp:
    ...     store = build_camels_store(Path(tmp) / "data")
    ...     meta = read_sidecar(store.catchments.path)
    ...     print(list_segments(store.root), store.catchments.versions[0].label)
    ...     print([r["version"] for r in meta.raw["extra"]["releases"]])
    ['hydro/pl_camels'] 2026-10-07
    ['2.0.0', '2.1.0', '2.2.0']
    """
    base = _new_root(root)
    with _fixed_clock():
        prepare_store(base)  # the marker, as the first write into a root writes it
        release, (catchments, gauges) = _camels_files(
            base, "pl", version, _camels_release, _camels_archive_bytes
        )
    _remove_staging(base)
    return CamelsFixture(base, release, catchments, gauges)


def build_camels_cz_archive(path: str | Path) -> Path:
    """Write a tiny ZIP of ČHMÚ's CAMELS-CZ in its published layout, offline.

    The five files of the shapefile
    ``CAMELS-CZ/shapefiles/camelscz/camelscz_basin_shapes``, deflated, with the
    published fields (``gauge_id``, ``id``, ``ID_FEWS``, ``BasinArea``, ``CHMI_Googl``)
    and CRS (WGS 84): five gauges with their codes, two of which have the number of one
    station, as published, and fictional catchments, one inside another
    (``_data/camels_cz_fixture.json``). One GDAL version gives the same bytes.

    Parameters
    ----------
    path : str or Path
        The ZIP to write; its directory is created, an existing file replaced.

    Returns
    -------
    Path
        ``path``.
    """
    release = choose_release(_camels_cz_params(), None, product="camels")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(_camels_cz_archive_bytes(release.version))
    return target


def build_camels_cz_store(root: str | Path) -> CamelsCzFixture:
    """Build a store with the catchments of ČHMÚ's CAMELS-CZ, offline.

    ``hydro download --product camels --country cz --whole-country`` reads the archive
    of ``build_camels_cz_archive`` by range requests answered from memory and stores the
    shapefile: the version ``2025-11-30_<sha8>`` of
    ``hydro/cz_camels_chmu/country/cz_catchments.shp`` with its four companions, named
    in ``extra.companions`` of the sidecar, and the standard paths linked to them
    (ADR-076).

    Parameters
    ----------
    root : str or Path
        Store directory; it must not exist or must be empty.

    Returns
    -------
    CamelsCzFixture
        ``root``, the release read and the catchments with their version.

    Raises
    ------
    ValidationError
        A ``root`` that exists and is not an empty directory.

    Examples
    --------
    >>> import tempfile
    >>> from pathlib import Path
    >>> from kartograf import read_sidecar
    >>> from kartograf.testing import build_camels_cz_store
    >>> with tempfile.TemporaryDirectory() as tmp:
    ...     store = build_camels_cz_store(Path(tmp) / "data")
    ...     meta = read_sidecar(store.catchments.path)
    ...     print([item["name"] for item in meta.extra["companions"]][:2])
    ['cz_catchments.shx', 'cz_catchments.dbf']
    """
    base = _new_root(root)
    with _fixed_clock():
        prepare_store(base)  # the marker, as the first write into a root writes it
        release, (catchments,) = _camels_files(
            base, "cz", None, _camels_cz_release, _camels_cz_archive_bytes
        )
    _remove_staging(base)
    return CamelsCzFixture(base, release, catchments)


def make_sidecar(
    dataset: str = _PL_DATASET,
    *,
    request: Mapping[str, Any] | None = None,
    name: str | None = None,
    data: bytes | None = None,
    label: str = "2025-01-30",
    label_source: LabelSource = "edition",
    extra: Mapping[str, Any] | None = None,
    vertical_crs: str | None = None,
) -> dict[str, Any]:
    """Build a valid ``kartograf-meta/1`` document with the real emitter.

    For consumers that only need a sidecar dictionary (no store). The
    document is what ``emit_sidecar`` writes for a version of ``data`` of
    the registered source ``dataset``: schema, dataset, CRSs, license,
    ``sha256`` and ``size_bytes`` of ``data``, a fixed ``downloaded_at`` and
    ``extra.version``. The data are written to a temporary directory only
    to be measured.

    Parameters
    ----------
    dataset : str, default "pl.gugik.nmt_1m"
        Key of a registered source (``kartograf.list_sources``).
    request : mapping, optional
        The ``request`` of the sidecar; default: the PL sheet ``N-34-130-D-d-2-4``.
    name : str, optional
        File name of the data (its extension tells the writer how to read
        nodata and the CRS); default ``<sheet>.asc``.
    data : bytes, optional
        Content of the data file; default: a 4x4 ASC grid of that sheet.
    label, label_source : str
        ``extra.version`` of the sidecar.
    extra : mapping, optional
        Added to ``extra`` next to ``version``.
    vertical_crs : str, optional
        The height system the writer records (``EVRF2007``, ``KRON86``, ``Bpv``:
        its EPSG code in the sidecar); default ``EVRF2007`` for
        ``pl.gugik.nmt_1m``, none for any other dataset.

    Returns
    -------
    dict
        The parsed sidecar JSON.

    Raises
    ------
    kartograf.exceptions.DownloadError
        ``dataset`` is not a registered source.

    Examples
    --------
    >>> from kartograf.testing import make_sidecar
    >>> meta = make_sidecar()
    >>> meta["schema"], meta["dataset"], meta["extra"]["version"]["label"]
    ('kartograf-meta/1', 'pl.gugik.nmt_1m', '2025-01-30')
    """
    sheet_request = {"sheet": PL_SHEET} if request is None else dict(request)
    file_name = (
        name if name is not None else f"{sheet_request.get('sheet', PL_SHEET)}.asc"
    )
    body = data if data is not None else _asc(1.25)
    digest = hashlib.sha256(body).hexdigest()
    with tempfile.TemporaryDirectory(prefix="kartograf-testing-") as tmp:
        path = Path(tmp) / file_name
        path.write_bytes(body)
        with _fixed_clock():
            written = emit_sidecar(
                dataset,
                path,
                request=sheet_request,
                vertical_crs=(
                    vertical_crs
                    if vertical_crs is not None
                    else "EVRF2007"
                    if dataset == _PL_DATASET
                    else None
                ),
                extra=None if extra is None else dict(extra),
                digest=(digest, len(body)),
                version=VersionRef(label, label_source).to_extra(),
                exclusive=True,
                published=_published(dataset, sheet_request),
            )
        assert written is not None
        document: dict[str, Any] = json.loads(written.read_text(encoding="utf-8"))
    return document
