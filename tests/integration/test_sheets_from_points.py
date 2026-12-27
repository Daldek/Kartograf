"""Sheets GUGiK published only as a list of points, written as ASC grids (ADR-079).

787 sheets of the NMT 5 m index (2018-2020, inventory 2026-12) have an ``ASCII XYZ
GRID`` record and no grid. The points here have the form of the real files: one
``.xyz`` in the ZIP, tabs, CRLF, centres of cells on multiples of 5 m, no line for a
cell without a height, no order.
"""

import hashlib
import io
import json
import random
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest
import rasterio
import requests

from kartograf.core.sheet_parser import SheetParser
from kartograf.download.data import DataReport, check_data, download_data
from kartograf.exceptions import DownloadError
from kartograf.notices import NEWER_AVAILABLE, SHEET_FROM_POINTS
from kartograf.store import read_sidecar
from kartograf.stored_command import command_for_file
from kartograf.transport.xyz_grid import write_asc_from_xyz
from tests.conftest import render_wfs_body, wfs_record, wfs_response

SESSION_FACTORY = "kartograf.transport.http.make_gugik_session"
SHEET = "N-34-130-D-d-2-4"
OPENDATA = "https://opendata.geoportal.gov.pl/NumDaneWys/NMT/73860"
XYZ_URL = f"{OPENDATA}/73860_1_NMT-N34130Dd24.xyz.zip"
ASC_URL = f"{OPENDATA}/73860_2_{SHEET}.asc"
CHOICE = {"product": "nmt", "resolution": "5m", "vertical_crs": "EVRF2007"}
STANDARD = Path("nmt/pl_1992_5m_evrf2007/N-34/130/D/d/2/4") / f"{SHEET}.asc"
FULL = Path("nmt/pl_1992_5m_evrf2007/full_sheet") / STANDARD.relative_to(
    "nmt/pl_1992_5m_evrf2007"
)

_frame = SheetParser(SHEET).get_bbox(crs="EPSG:2180")
WEST = round((_frame.min_x + _frame.max_x) / 2 / 5) * 5
SOUTH = round((_frame.min_y + _frame.max_y) / 2 / 5) * 5
# 4 columns x 3 rows, north first; None: a cell of which the file has no line
HEIGHTS: list[list[str | None]] = [
    ["101.25", "101.5", None, "-0.40"],
    ["99.10", "98.00", "97.123", "96"],
    [None, "95.5", "95.25", "95.00"],
]


def _points(cell: float = 5) -> list[tuple[float, float, str]]:
    return [
        (WEST + column * cell, SOUTH + (len(HEIGHTS) - 1 - row) * cell, height)
        for row, line in enumerate(HEIGHTS)
        for column, height in enumerate(line)
        if height is not None
    ]


def _zip(*members: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for number, text in enumerate(members):
            archive.writestr(f"{number}.xyz", text)
    return buffer.getvalue()


def _archive(points: list[tuple[float, float, str]]) -> bytes:
    lines = [f"{x:.2f}\t{y:.2f}\t{z}\r\n" for x, y, z in points]
    random.Random(1).shuffle(lines)
    return _zip("".join(lines))


ARCHIVE = _archive(_points())
XYZ_RECORD = wfs_record(
    SHEET,
    resolution="5.00 m",
    akt_data="2020-03-27",
    url=XYZ_URL,
    format="ASCII XYZ GRID",
)
ASC_RECORD = wfs_record(SHEET, resolution="5.00 m", akt_data="2019-05-01", url=ASC_URL)
ASC = (
    f"ncols 2\nnrows 2\nxllcenter {WEST}\nyllcenter {SOUTH}\ncellsize 5.00\n"
    "nodata_value -9999\n1 2\n3 4\n"
).encode()


def _session(records: list[dict], files: dict[str, bytes]) -> Mock:
    """GUGiK: the index answers ``records``, OpenData has ``files``."""

    def get(url, **kwargs):
        if url in files:
            response = Mock(spec=requests.Response)
            response.status_code = 200
            response.raise_for_status = Mock()
            response.headers = {}
            response.iter_content = Mock(return_value=[files[url]])
            return response
        if parse_qs(urlparse(url).query).get("REQUEST") == ["GetFeature"]:
            return wfs_response(render_wfs_body(records))
        return wfs_response("", status=404)

    session = Mock(spec=requests.Session)
    session.get = Mock(side_effect=get)
    return session


def _transfers(session: Mock) -> list[str]:
    urls = [call.args[0] for call in session.get.call_args_list]
    return [url for url in urls if url.startswith(OPENDATA)]


def _download(session: Mock, target: Path, **options) -> DataReport:
    with patch(SESSION_FACTORY, return_value=session):
        return download_data(
            sheet=SHEET, cache=False, **{"root": target, **CHOICE, **options}
        )


def _meta(path: Path) -> dict:
    return json.loads(path.with_name(f"{path.name}.meta.json").read_text("utf-8"))


def test_the_grid_has_the_cells_and_heights_of_the_points(tmp_path):
    report = _download(_session([XYZ_RECORD], {XYZ_URL: ARCHIVE}), tmp_path)

    assert report.ok
    assert [n.code for n in report.notices] == [SHEET_FROM_POINTS]
    path = tmp_path / STANDARD
    with rasterio.open(path) as grid:
        assert (grid.res, grid.nodata) == ((5.0, 5.0), -9999)
        assert (grid.bounds.left, grid.bounds.bottom) == (WEST - 2.5, SOUTH - 2.5)
        assert grid.read(1) == pytest.approx(
            np.array([[-9999 if z is None else float(z) for z in r] for r in HEIGHTS])
        )
    # the digits of GUGiK, not a number written again
    assert path.read_text().splitlines()[-2:] == [
        "99.10 98.00 97.123 96",
        "-9999 95.5 95.25 95.00",
    ]
    assert (tmp_path / FULL).read_bytes() == path.read_bytes()


def test_the_sidecar_names_the_flight_the_archive_and_processed_data(tmp_path):
    _download(_session([XYZ_RECORD], {XYZ_URL: ARCHIVE}), tmp_path)

    meta = _meta(tmp_path / STANDARD)
    assert (meta["dataset"], meta["resolution"]) == ("pl.gugik.nmt_5m", "5m")
    assert meta["extra"]["version"]["label"] == "2020-03-27_73860"
    assert meta["extra"]["source"]["format"] == "ASCII XYZ GRID"
    assert meta["extra"]["derived"] == "asc_from_xyz"
    assert meta["extra"]["source_files"] == [
        {
            "name": "xyz",
            "file": XYZ_URL.rsplit("/", 1)[-1],
            "sha256": hashlib.sha256(ARCHIVE).hexdigest(),
            "label": "2020-03-27_73860",
        }
    ]
    (line,) = meta["attribution"]
    assert "wytworzono 2020" in line
    assert line.endswith("dane przetworzone")


def test_the_archive_of_the_store_is_used_and_the_sheet_built_once(tmp_path):
    session = _session([XYZ_RECORD], {XYZ_URL: ARCHIVE})
    _download(session, tmp_path, format="XYZ")
    assert _transfers(session) == [XYZ_URL]

    first = _download(session, tmp_path)
    again = _download(session, tmp_path)

    assert _transfers(session) == [XYZ_URL]
    assert [f.file.status for r in (first, again) for f in r.files] == ["new", "local"]
    (source,) = _meta(tmp_path / STANDARD)["extra"]["source_files"]
    assert (tmp_path / source["file"]).read_bytes() == ARCHIVE


def test_a_changed_archive_of_the_store_is_not_used(tmp_path):
    session = _session([XYZ_RECORD], {XYZ_URL: ARCHIVE})
    stored = _download(session, tmp_path, format="XYZ").files[0].file.version_path
    other = [(x, y, "1.0") for x, y, _ in _points()]
    stored.unlink()  # not through the hard link of the standard path
    stored.write_bytes(_archive(other))

    _download(session, tmp_path)

    assert _transfers(session) == [XYZ_URL, XYZ_URL]
    assert "101.25" in (tmp_path / STANDARD).read_text()


@pytest.mark.parametrize("asc_date", ["2019-05-01", "2020-03-27", "2023-06-01"])
def test_a_grid_of_gugik_is_taken_before_any_points(tmp_path, asc_date):
    grid = {**ASC_RECORD, "akt_data": asc_date, "akt_rok": asc_date[:4]}
    session = _session([XYZ_RECORD, grid], {XYZ_URL: ARCHIVE, ASC_URL: ASC})

    report = _download(session, tmp_path)

    assert report.notices == ()
    assert _transfers(session) == [ASC_URL]
    assert (tmp_path / STANDARD).read_bytes() == ASC


def test_a_grid_published_later_replaces_the_built_one(tmp_path):
    _download(_session([XYZ_RECORD], {XYZ_URL: ARCHIVE}), tmp_path)
    # the same flight and the same date of the national collection
    grid = {**ASC_RECORD, "akt_data": "2020-03-27", "dt_pzgik": "2020-03-27"}
    session = _session([XYZ_RECORD, grid], {ASC_URL: ASC})

    kept = _download(session, tmp_path)
    assert [f.file.status for f in kept.files] == ["local"]
    assert [n.code for n in kept.notices] == [NEWER_AVAILABLE]
    _download(session, tmp_path, upgrade=True)

    assert (tmp_path / STANDARD).read_bytes() == ASC


def test_other_grids_are_not_built_from_points(tmp_path):
    record = {**XYZ_RECORD, "char_przestrz": "1.00 m"}
    session = _session([record], {XYZ_URL: ARCHIVE})

    report = _download(session, tmp_path, resolution="1m")

    assert not report.ok
    assert _transfers(session) == []


def test_the_plan_has_no_url_whose_bytes_the_sheet_would_be(tmp_path):
    with patch(
        SESSION_FACTORY, return_value=_session([XYZ_RECORD], {XYZ_URL: ARCHIVE})
    ):
        plan = check_data(sheet=SHEET, root=tmp_path, cache=False, **CHOICE)

    (item,) = plan.items
    assert (item.name, item.status) == (STANDARD.name, "missing")
    assert (item.fetch, item.fetch_reason) == (None, "built")
    assert item.available_label == "2020-03-27_73860"


def test_a_plain_write_gives_the_grid_alone(tmp_path):
    report = _download(
        _session([XYZ_RECORD], {XYZ_URL: ARCHIVE}),
        tmp_path,
        root=None,
        output_dir=tmp_path,
    )

    assert [n.code for n in report.notices] == [SHEET_FROM_POINTS]
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "ATTRIBUTION.txt",
        STANDARD.name,
    ]
    text = (tmp_path / "ATTRIBUTION.txt").read_text("utf-8")
    assert "dane przetworzone" in text


def test_the_command_of_the_stored_sheet_selects_it_again(tmp_path):
    session = _session([XYZ_RECORD], {XYZ_URL: ARCHIVE})
    _download(session, tmp_path)

    call = command_for_file(read_sidecar(tmp_path / STANDARD))

    assert call.command == "elevation download"
    with patch(SESSION_FACTORY, return_value=session):
        report = download_data(cache=False, **{**call.options, "root": tmp_path})
    assert [f.file.status for f in report.files] == ["local"]


def test_points_of_another_grid_fail_as_a_grid_does(tmp_path):
    """1 m points under a 5 m record: the state of a grid with that cell size."""
    session = _session([XYZ_RECORD], {XYZ_URL: _archive(_points(cell=1))})

    report = _download(session, tmp_path)

    assert [f.reason for f in report.failed] == ["resolution_mismatch"]
    assert not (tmp_path / STANDARD).exists()


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        (b"no zip", "not a readable list of points"),
        (_zip("1 2 3", "4 5 6"), "holds 2 files"),
        (_zip(""), "the lines are not X Y Z"),
        (_zip("0 0 1\n5 0 1\n0 5"), "the lines are not X Y Z"),
        (_zip("0 0 1\n5 0 brak\n0 5 1"), "not a readable list of points"),
        (_zip("0 0 1\n5 0 nan\n0 5 1"), "not a finite number"),
        (_zip("0 0 1"), "do not lie on one square grid"),
        (_zip("0 0 1\n5 0 1\n0 5 1\n12 5 1"), "do not lie on one square grid"),
        (_zip("0 0 1\n5 0 1\n0 5 1\n900000 5 1"), "do not lie on one square grid"),
        (_zip("0 0 1\n5 0 1\n0 5 1\n0 0 2"), "one cell different heights"),
    ],
    ids=[
        "damaged",
        "two files",
        "empty",
        "two columns",
        "text",
        "nan",
        "one point",
        "off the grid",
        "far point",
        "two heights",
    ],
)
def test_points_that_are_no_grid_are_refused(tmp_path, body, problem):
    archive, target = tmp_path / "a.zip", tmp_path / "a.asc"
    archive.write_bytes(body)

    with pytest.raises(DownloadError, match=problem):
        write_asc_from_xyz(archive, target)

    assert not target.exists()


def test_a_point_written_twice_is_one_cell(tmp_path):
    archive, target = tmp_path / "a.zip", tmp_path / "a.asc"
    archive.write_bytes(_archive([*_points(), _points()[0]]))

    write_asc_from_xyz(archive, target)

    assert "101.25 101.5 -9999 -0.40" in target.read_text()
