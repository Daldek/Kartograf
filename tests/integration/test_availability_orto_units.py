"""Availability of the orthophotomap and of the packages of a unit (ADR-077).

The index answers are records of the shape GUGiK gives (``orto_wfs_body``) with the
recorded PRG land mask; the packages are ``HEAD`` answers by URL.
"""

import json
from unittest.mock import Mock, patch

import pytest

from kartograf import BBox, check_availability, check_unit_availability
from kartograf.cli.commands import main
from kartograf.exceptions import DownloadError, NoCoverageError, ValidationError
from kartograf.landcover.manager import check_landcover
from kartograf.sources.registry import ORTO_INDEX
from kartograf.store_geometry import UnitExtent
from tests.conftest import RecordedIndex, orto_wfs_body, wfs_response

SESSION = "kartograf.transport.http.make_gugik_session"
SHEET = "M-34-64-D-d-1-4"
AREA = BBox(566000, 243000, 566500, 243500, "EPSG:2180")
FILES = "https://opendata.geoportal.gov.pl/ortofotomapa"


def _record(number: int, date: str, pixel: str, color="RGB", sheet=SHEET, **fields):
    return {
        "url": f"{FILES}/{number}/{number}_1_{sheet}.tif",
        "godlo": sheet,
        "aktualnosc": date,
        "aktualnoscRok": date[:4],
        "wielkoscPiksela": pixel,
        "ukladWspolrzednych": "PL-1992" if "-" in sheet else "PL-2000:S7",
        "calyArkuszWypelnionyTrescia": "TAK",
        "kolor": color,
        "numerZgloszeniaPracy": f"GI.{number}",
        "dt_pzgik": date,
        **fields,
    }


class OrtoIndex(RecordedIndex):
    """The orthophoto index with ``records``; PRG as recorded."""

    def __init__(self, records: list[dict]) -> None:
        super().__init__()
        self._body = orto_wfs_body(records)

    def get(self, url, timeout=None, params=None, **kwargs):
        if url.startswith(ORTO_INDEX.endpoint):
            return wfs_response(self._body)
        return super().get(url, timeout=timeout, params=params, **kwargs)


def _orto(*records: dict, **area):
    choice = area or {"country": "pl", "bbox": AREA}
    with patch(SESSION, return_value=OrtoIndex(list(records))):
        return check_availability(product="orto", cache=False, **choice)


def test_orto_combinations_have_a_colour_and_a_pixel_and_no_heights():
    report = _orto(
        _record(1, "2025-04-28", "0.05"),
        _record(2, "2024-06-21", "0.25"),
        _record(3, "2024-06-21", "0.25", "CIR"),
    )

    assert [
        (c.year, c.resolution, c.color, c.vertical_crs, c.segment, c.complete)
        for c in report.combinations
    ] == [
        (2025, "0.05m", "RGB", None, "orto/pl_1992", True),
        (2024, "0.25m", "RGB", None, "orto/pl_1992", True),
        (2024, "0.25m", "CIR", None, "orto/pl_1992_cir", True),
    ]
    assert [c.download_hint for c in report.combinations] == [
        (
            "imagery download --product orto --country pl --bbox "
            "566000,243000,566500,243500 --crs EPSG:2180 --sheet-system 1992 "
            f"--year {year}",
        )
        if color == "RGB"
        else ()
        for year, color in ((2025, "RGB"), (2024, "RGB"), (2024, "CIR"))
    ]
    assert report.combinations[0].sheet_records[0].campaign == "GI.1"


def test_a_hint_names_only_files_the_download_takes():
    """Two pixels in one year: the download takes the newest record; a coarser
    PL-1992 sheet: the download asks for 1:10000 sheets."""
    report = _orto(
        _record(1, "2022-03-01", "0.5"),
        _record(2, "2022-06-03", "0.25"),
        _record(3, "1997-05-01", "0.75", sheet="M-34-64-D-d-1"),
    )

    found = report.combinations
    hints = {(c.year, c.resolution): bool(c.download_hint) for c in found}
    assert hints == {
        (2022, "0.25m"): True,
        (2022, "0.5m"): False,
        (1997, "0.75m"): False,
    }


def test_an_unknown_colour_is_named_not_dropped():
    report = _orto(
        _record(1, "2024-06-21", "0.25"), _record(2, "2024-06-21", "0.25", "RGBI")
    )

    assert [c.color for c in report.combinations] == ["RGB"]
    assert [n.code for n in report.notices] == ["index_unsupported"]


@pytest.mark.parametrize(
    "choice", [{"country": "cz", "bbox": AREA}, {"country": "auto", "bbox": AREA}]
)
def test_orto_is_pl_only(choice):
    with pytest.raises(ValidationError, match="PL only") as error:
        check_availability(product="orto", cache=False, **choice)
    assert error.value.allowed == ("pl",)


def test_the_table_proposes_a_combination_with_a_command(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    records = [
        _record(1, "2024-06-21", "0.25", "CIR"),
        _record(2, "2022-06-03", "0.25"),
    ]
    argv = ["imagery", "availability", "--product", "orto", "--sheet", SHEET]
    with patch(SESSION, return_value=OrtoIndex(records)):
        assert main([*argv, "--force", "--lang", "en"]) == 0

    out = capsys.readouterr().out
    assert "COLOUR" in out and "HEIGHTS" not in out
    assert "Newest complete combination: 2022 PL-1992 0.25m RGB TIFF" in out
    assert f"imagery download --product orto --sheet {SHEET} --year 2022" in out


# -- packages of a unit ------------------------------------------------------

SQUARE = {"0201": (300000, 300000), "0202": (310000, 300000)}


def _extent(code: str) -> UnitExtent | None:
    if code not in SQUARE:
        return None
    x, y = SQUARE[code]
    ring = [[x, y], [x + 10000, y], [x + 10000, y + 10000], [x, y + 10000], [x, y]]
    box = BBox(x, y, x + 10000, y + 10000, "EPSG:2180")
    return UnitExtent(box, {"type": "Polygon", "coordinates": [ring]})


@pytest.fixture
def packages(monkeypatch):
    """The packages of the file server (part of the URL -> size or HTTP status)."""
    answers: dict[str, int] = {}
    asked: list[str] = []
    module = "kartograf.download.unit_availability"
    monkeypatch.setattr(f"{module}._teryt_extent", _extent)
    monkeypatch.setattr(
        f"{module}.discover_teryts_for_bbox", lambda *a, **k: sorted(SQUARE)
    )

    def head(url, **kwargs):
        import requests

        asked.append(url)
        size = next((n for part, n in answers.items() if part in url), 404)
        response = Mock(spec=requests.Response)
        response.status_code = size if size in (404, 503) else 200
        response.headers = {
            "Content-Length": str(size),
            "Last-Modified": "Mon, 14 Apr 2025 10:00:00 GMT",
        }
        if response.status_code != 200:
            response.raise_for_status.side_effect = requests.HTTPError(
                str(size), response=response
            )
        return response

    monkeypatch.setattr(SESSION, lambda *a, **k: Mock(head=head))
    monkeypatch.setattr("time.sleep", lambda *_: None)
    answers["asked"] = 0
    return answers, asked


BOTH = BBox(305000, 300000, 315000, 302000, "EPSG:2180")


def test_units_with_and_without_a_package(packages):
    answers, _ = packages
    answers.update({"LOD1/2024/02/0201": 1000, "LOD1/2024/02/0202": 500})
    answers.update({"LOD1/2022/02/0201": 900})

    report = check_unit_availability(product="buildings", bbox=BOTH, cache=False)

    new, old, *none = report.combinations
    assert (new.year, new.lod, new.vertical_crs, new.format) == (
        2024,
        "1",
        "EVRF2007",
        "GML",
    )
    assert (new.complete, new.sheets_full, new.size_bytes) == (
        True,
        ("0201", "0202"),
        1500,
    )
    assert new.published == ("2025-04-14", "2025-04-14")
    assert new.segment == "models3d/pl_buildings_lod1_2024"
    assert new.download_hint == tuple(
        f"models3d download --product buildings --teryt {code} --lod 1 --year 2024"
        for code in ("0201", "0202")
    )
    assert (old.complete, old.sheets_full, old.sheets_missing) == (
        False,
        ("0201",),
        ("0202",),
    )
    assert (old.full_m2, old.uncovered_m2) == (5000 * 2000, 5000 * 2000)
    assert all(not c.sheets_full and c.size_bytes is None for c in none)
    assert report.areas[0].area_m2 == report.areas[0].land_m2 == 10000 * 2000


def test_a_failed_request_is_an_error_not_a_missing_package(packages):
    packages[0]["0201"] = 503

    with pytest.raises(DownloadError):
        check_unit_availability(product="trees", teryt="0201", cache=False)


def test_the_current_bdot10k_has_no_year_and_a_year_leaves_it_out(packages):
    packages[0]["0201"] = 10

    every = check_unit_availability(product="bdot10k", teryt="0201", cache=False)
    one = check_unit_availability(
        product="bdot10k", teryt="0201", year=2024, cache=False
    )

    recent = check_unit_availability(
        product="bdot10k", teryt="0201", years="2025-", cache=False
    )

    assert [(c.year, c.format) for c in recent.combinations] == [
        (None, "GPKG"),
        (None, "SHP"),
        (2025, "GML"),
        (2025, "SHP"),
    ]
    assert [(c.year, c.format) for c in every.combinations[:3]] == [
        (None, "GPKG"),
        (None, "SHP"),
        (2025, "GML"),
    ]
    assert every.combinations[0].download_hint == (
        "landcover download --product bdot10k --teryt 0201 --format GPKG",
    )
    assert every.combinations[0].segment == "landcover/pl_bdot10k_gpkg"
    assert [(c.year, c.format) for c in one.combinations] == [
        (2024, "GML"),
        (2024, "SHP"),
    ]


def test_too_many_packages_are_refused_before_the_first_request(packages, monkeypatch):
    codes = [f"02{n:02d}" for n in range(1, 26)]
    monkeypatch.setattr(
        "kartograf.download.unit_availability.discover_teryts_for_bbox",
        lambda *a, **k: codes,
    )

    with pytest.raises(ValidationError, match="125 packages") as error:
        check_unit_availability(product="buildings", bbox=BOTH, cache=False)

    assert "year" in error.value.options
    assert packages[1] == []


@pytest.mark.parametrize(
    ("choice", "match"),
    [
        ({"product": "bdoo", "teryt": "0201"}, "2 digits"),
        ({"product": "trees", "teryt": "02"}, "4 digits"),
        ({"product": "trees", "teryt": "0299"}, "no such unit"),
        ({"product": "trees", "teryt": "0201", "year": 1999}, "it has: 2023"),
        ({"product": "trees"}, "exactly one area"),
        ({"product": "trees", "teryt": "0201", "bbox": BOTH}, "exactly one area"),
        ({"product": "nmt", "teryt": "0201"}, "unknown value"),
    ],
)
def test_a_wrong_choice_says_what_is_right(packages, choice, match):
    with pytest.raises(ValidationError, match=match):
        check_unit_availability(cache=False, **choice)
    assert packages[1] == []


def test_an_area_without_a_county_is_no_coverage(packages, monkeypatch):
    monkeypatch.setattr(
        "kartograf.download.unit_availability.discover_teryts_for_bbox",
        lambda *a, **k: [],
    )
    with pytest.raises(NoCoverageError):
        check_unit_availability(product="trees", bbox=BOTH, cache=False)


def test_the_unit_table(packages, capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    packages[0].update({"SHP/02/0201": 16_000_000, "2025": 5, "2024": 5})
    argv = ["landcover", "availability", "--product", "bdot10k", "--teryt", "0201"]

    assert main([*argv, "--years", "2023-", "--lang", "en", "--verbose"]) == 0
    out = capsys.readouterr().out
    assert "2023 - - GML 0/1" in " ".join(out.split())
    assert "no: 1 without a package (100,00 km2)" in out
    assert "Newest complete combination: current PL-1992 SHP" in out

    assert main([*argv, "--json"]) == 0
    document = json.loads(capsys.readouterr().out)["result"]
    assert document["combinations"][1]["size_bytes"] == 16_000_000
    assert document["request"] == {
        "product": "bdot10k",
        "country": "pl",
        "teryt": "0201",
        "min_year": None,
        "max_year": None,
    }


def test_a_plan_of_bdot10k_has_the_size_of_its_zip(
    tmp_path, plan_file_sizes, monkeypatch
):
    monkeypatch.setattr("kartograf.landcover.manager.head_signal", lambda *a, **k: None)
    url = "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/SHP/14/1465_SHP.zip"
    plan_file_sizes[url] = 88_000_000

    plan = check_landcover(
        product="bdot10k", teryt="1465", format="SHP", root=tmp_path / "store"
    )

    (item,) = plan.items
    assert (item.fetch.url, item.fetch.size_bytes) == (url, 88_000_000)
