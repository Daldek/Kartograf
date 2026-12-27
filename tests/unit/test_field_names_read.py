"""A stored file is read by the old and by the present names (DAT-1.1, DAT-10.1).

Each pair is one file: as Kartograf 0.17 wrote it, and as Kartograf writes it now. Both
give the same view, the same lines, the same command and the same order
of versions; the raw sidecar stays as it was written.
"""

import json
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from kartograf import command_for_file, read_sidecar
from kartograf.attribution import file_lines
from kartograf.download.plan import UpdatePlan
from kartograf.download.versions import LocalVersion, newest_version
from kartograf.hydrology.hsg import _request_area
from kartograf.sources.registry import all_sources
from kartograf.store_geometry import _raster_bbox
from kartograf.stored_names import _HEIGHTS, _PROVIDERS, moment, provider_id

ROOT = Path(__file__).parents[2]
SHEET = "N-34-130-D-d-2-4"
SHA256 = "ab" * 32

SHEET_OLD = {
    "schema": "kartograf-meta/1",
    "dataset": "pl.gugik.nmt_1m",
    "country": "PL",
    "product": "nmt",
    "provider": "GUGiK",
    "horizontal_crs": "EPSG:2180",
    "vertical_crs": "EPSG:9651",
    "request": {"sheet": SHEET},
    "license": {"id": "PL-PGiK-40a", "attribution": "an older text", "url": "u"},
    "downloaded_at": "2026-10-12T23:30:00.123456+00:00",
    "sha256": SHA256,
    "extra": {
        "campaign": {"date": "2025-04-27", "year": 2025},
        "source": {"acquisition_year": 2025},
    },
}
SHEET_NEW = {
    **SHEET_OLD,
    "provider": "GUGIK",
    "downloaded_at": "2026-10-12T23:30:00.123456Z",
}
RELEASE_OLD = {
    "schema": "kartograf-meta/1",
    "dataset": "pl.camels.camels",
    "country": "PL",
    "product": "camels",
    "provider": "CAMELS-PL",
    "request": {"whole_country": True, "version": "2.1.0"},
    "license": {"id": "CC-BY-4.0", "attribution": "line A\nline B\nterms C"},
    "downloaded_at": "2026-10-12T10:00:00+00:00",
    "extra": {},
}
RELEASE_NEW = {
    **RELEASE_OLD,
    "provider": "CAMELS",
    "request": {"whole_country": True, "release": "2.1.0"},
    "license": {"id": "CC-BY-4.0"},
    "attribution": ["line A", "line B"],
    "terms_notice": ["terms C"],
    "downloaded_at": "2026-10-12T10:00:00Z",
}
CUTOUT_OLD = {
    **SHEET_OLD,
    "request": {
        "bbox": [565000.0, 242000.0, 566000.0, 243000.0],
        "bbox_crs": "EPSG:2180",
    },
    "extra": {},
}
CUTOUT_NEW = {
    **CUTOUT_OLD,
    "provider": "GUGIK",
    "request": {
        "bbox": [565000.0, 242000.0, 566000.0, 243000.0],
        "crs": "EPSG:2180",
    },
}


def _read(directory: Path, meta: dict, name: str = "file.tif"):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.meta.json"
    path.write_text(json.dumps(meta), encoding="utf-8")
    return read_sidecar(path)


def _view(sidecar):
    view = dict(vars(sidecar))
    view.pop("raw")
    view["downloaded_at"] = moment(view["downloaded_at"])
    view["license"] = view["license"]["id"]  # its text is what the file has
    return view


@pytest.mark.parametrize(
    ("old", "new"),
    [(SHEET_OLD, SHEET_NEW), (RELEASE_OLD, RELEASE_NEW), (CUTOUT_OLD, CUTOUT_NEW)],
    ids=["sheet", "release", "cutout"],
)
def test_a_file_of_each_form_gives_one_view_and_one_command(tmp_path, old, new):
    given = deepcopy(new)
    before, after = _read(tmp_path / "old", old), _read(tmp_path / "new", new)

    assert _view(after) == _view(before)
    assert after.raw == given
    assert command_for_file(after) == command_for_file(before)


def test_where_both_names_stand_the_present_one_counts(tmp_path):
    both = {
        **CUTOUT_OLD,
        "request": {**CUTOUT_OLD["request"], "bbox_crs": "EPSG:4326"}
        | {"crs": "EPSG:2180", "version": "1", "release": "2"},
        "attribution": ["of the array"],
    }

    sidecar = _read(tmp_path, both)

    assert sidecar.request["bbox_crs"] == sidecar.request["crs"] == "EPSG:2180"
    assert sidecar.request["version"] == sidecar.request["release"] == "2"
    assert file_lines(both) == ("of the array",)


@pytest.mark.parametrize(
    ("written", "key"),
    [
        ("EPSG:9651", "EPSG:9651"),
        ("PL-EVRF2007-NH", "EPSG:9651"),
        ("EVRF2007", "EPSG:9651"),
        ("KRON86", "EPSG:9650"),
        ("Bpv", "EPSG:8357"),
        ("LAT", "LAT"),
        ("EPSG:5861", "LAT"),
        ("EPSG:5714", "MSL"),
        ("EPSG:5872", "EPSG:5872"),
        ("EPSG:7837", "EPSG:7837"),
    ],
)
def test_a_system_of_heights_is_read_by_its_key_or_an_older_spelling(
    tmp_path, written, key
):
    assert _read(tmp_path, {**SHEET_OLD, "vertical_crs": written}).vertical_crs == key


def test_the_spellings_are_those_of_the_vocabulary():
    """Of its own systems the package knows every key and every older spelling."""
    systems = json.loads(
        (ROOT / "schemas" / "nogat" / "vocabulary.json").read_text(encoding="utf-8")
    )["height_systems"]
    ours = {
        key
        for source in all_sources()
        for channel in source.channels
        for key in channel.vertical_crs_options or ()
    }
    old = {name: s["key"] for s in systems for name in s["old"] if s["key"] in ours}

    assert ours - {s["key"] for s in systems} == {"EPSG:5872"}  # HAT, a height of EPSG
    assert dict(_HEIGHTS) == old | {"EPSG:5861": "LAT", "EPSG:5714": "MSL"}


def test_the_id_of_a_provider_is_that_of_its_datasets():
    ids = {source.provider_name: source.provider for source in all_sources()}

    assert {name: provider_id(name) for name in ids} == ids
    assert {name: i for name, i in ids.items() if name != i} == dict(_PROVIDERS)


def test_the_lines_come_from_the_arrays_else_from_the_dataset(tmp_path):
    (line,) = file_lines(SHEET_OLD)

    assert "2025" in line and "2026-10-12" in line  # never the text of the license
    assert file_lines(SHEET_NEW) == (line,)
    assert file_lines({**SHEET_NEW, "attribution": ["as stored"]}) == ("as stored",)
    assert file_lines(RELEASE_NEW) == file_lines(RELEASE_OLD)
    arrays = {"attribution": ["line A"], "terms_notice": ["terms C"]}
    assert file_lines({**RELEASE_OLD, "extra": arrays}) == ("line A", "terms C")


def test_versions_are_ordered_by_their_moments_not_their_texts(tmp_path):
    def version(text: str) -> LocalVersion:
        return LocalVersion(tmp_path, "x", "etag", text, {"downloaded_at": text})

    earlier = version("2026-10-12T10:00:05Z")
    later = version("2026-10-12T10:00:05.100000+00:00")
    abroad = version("2026-10-12T11:59:00+02:00")

    assert newest_version([later, abroad, earlier]) is later
    assert newest_version([abroad, earlier]) is earlier
    assert file_lines({**SHEET_OLD, "downloaded_at": "2026-10-13T01:00:00+02:00"}) == (
        file_lines(SHEET_OLD)
    )


@pytest.mark.parametrize("name", ["bbox_crs", "crs"])
def test_the_area_of_a_stored_hsg_raster_is_read_by_both_names(tmp_path, name):
    request = {"bbox": [1.0, 2.0, 3.0, 4.0], name: "EPSG:2180"}
    _read(tmp_path, {"schema": "kartograf-meta/1", "request": request}, "hsg.tif")

    area = _request_area(tmp_path / "hsg.tif")

    assert area is not None and (area.min_x, area.crs) == (1.0, "EPSG:2180")


def test_a_raster_with_both_systems_has_the_extent_in_its_horizontal_one(tmp_path):
    boxes = []
    for crs in ("EPSG:2180", "EPSG:2180+9651"):
        path = tmp_path / "heights.tif"
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            width=2,
            height=2,
            count=1,
            dtype="float32",
            crs=crs,
            transform=from_origin(500000, 300000, 1, 1),
        ) as raster:
            raster.write(np.ones((1, 2, 2), "float32"))
        boxes.append(_raster_bbox(path, None))

    assert boxes[0] is not None and boxes[0].crs == "EPSG:2180"
    assert boxes[1] == boxes[0]


@pytest.mark.parametrize("name", ["GUGIK", "GUGiK"])
def test_a_plan_names_a_provider_by_either_form(name):
    source = {
        "key": "pl.gugik.nmt_1m",
        "provider": name,
        "license": {"id": "PL-PGiK-40a", "attribution": "a", "url": "u"},
        "auth": "none",
    }
    plan = {
        "schema": "kartograf-plan/1",
        "checked_at": "2026-10-12T10:00:00Z",
        "kartograf_version": "0.17.0",
        "root": "/data",
        "items": [],
        "sources": [source],
    }

    (read,) = UpdatePlan.from_dict(plan).sources

    assert read.provider == "GUGIK"
